from pathlib import Path
from unittest.mock import patch

import pytest

import catalog_app
from cli.args import ArgParser, Args
from cli.facade import CLI
from cli.graphic import CLIGraphic
from cli.renderers import CommandListRenderer, ProfileListRenderer, ProfileRenderer, Renderer
from cli.strategies import CatalogStrategy, CommandStrategy
from core.catalog import CharacterCatalog, default_profiles
from core.profile import CharacterProfile
from infra.catalog_storage import CatalogStorage
from infra.image_fetcher import ImageError
from tests.fakeapi import dead_url, running_api
from tests.fakes import FakeFetcher, ScriptedPresenter


def make_cli(tmp_path, inputs=(), fetcher=None):
    # Збирає застосунок так само, як catalog_app, але з підробленою консоллю
    # (і, за потреби, з підробленим завантажувачем картинок)
    presenter = ScriptedPresenter(inputs)
    cli = catalog_app.build_cli(presenter, str(tmp_path / "catalog.json"), fetcher=fetcher)
    return cli, presenter


def run(tmp_path, inputs, fetcher=None):
    cli, presenter = make_cli(tmp_path, inputs, fetcher)
    cli.run()
    return cli, presenter


# ---------- ArgParser ----------

def test_parser_splits_command_and_rest():
    assert ArgParser().parse_args("show Hu Tao") == Args("show", "Hu Tao")


def test_parser_lowercases_command_only():
    assert ArgParser().parse_args("  SHOW   Hu Tao  ") == Args("show", "Hu Tao")


def test_parser_without_arguments():
    assert ArgParser().parse_args("list") == Args("list", "")


def test_parser_empty_line():
    assert ArgParser().parse_args("   ") == Args("", "")


# ---------- CLIGraphic ----------

def test_graphic_messages():
    assert CLIGraphic.success("ок") == "[Успіх] ок"
    assert CLIGraphic.error("збій") == "[Помилка] збій"


def test_graphic_box_has_equal_line_widths():
    box = CLIGraphic.box("Назва", [("Поле", "значення"), ("Довге поле", "x")])

    assert len({len(line) for line in box.splitlines()}) == 1
    assert box.splitlines()[0].startswith("┌─ Назва ")
    assert "Довге поле : x" in box


def test_graphic_box_wider_for_long_title():
    box = CLIGraphic.box("Дуже-дуже довга назва", [("a", "b")])

    assert "Дуже-дуже довга назва" in box.splitlines()[0]
    assert len({len(line) for line in box.splitlines()}) == 1


def test_graphic_box_without_rows():
    assert len(CLIGraphic.box("Порожньо", []).splitlines()) == 2


def test_graphic_table_aligns_columns():
    table = CLIGraphic.table(["№", "Ім'я"], [("1", "Амбер"), ("10", "Ян")])
    lines = table.splitlines()

    assert lines[0] == "№  │ Ім'я"
    assert lines[1] == "───┼──────"
    assert lines[2] == "1  │ Амбер"
    assert lines[3] == "10 │ Ян"


def test_graphic_table_without_rows():
    assert len(CLIGraphic.table(["А", "Б"], []).splitlines()) == 2


# ---------- Renderers ----------

def test_renderer_is_abstract():
    with pytest.raises(TypeError):
        Renderer()


def test_profile_renderer_shows_all_fields_and_link():
    profile = CharacterProfile("Amber", "Outrider", "Pyro", "Bow", "Mondstadt", "https://x/a.png")

    text = ProfileRenderer().render(profile)

    for part in ("Amber", "Outrider", "Pyro", "Bow", "Mondstadt", "https://x/a.png"):
        assert part in text


def test_profile_renderer_marks_empty_fields():
    assert "Титул    : —" in ProfileRenderer().render(CharacterProfile("Amber"))


def test_profile_list_renderer_numbers_rows():
    text = ProfileListRenderer().render([CharacterProfile("Amber"), CharacterProfile("Diluc")])

    assert "1 │ Amber" in text
    assert "2 │ Diluc" in text


def test_profile_list_renderer_empty():
    assert ProfileListRenderer().render([]) == "Каталог порожній."


def test_command_list_renderer():
    text = CommandListRenderer().render([("list", "list", "показати")])

    assert "Команда" in text and "показати" in text


# ---------- CLI facade ----------

def test_cli_without_strategy_reports_error():
    presenter = ScriptedPresenter()
    cli = CLI(presenter)

    cli.exec_command("list")

    assert "Набір команд не підключено" in presenter.output


def test_cli_ignores_empty_line(tmp_path):
    cli, presenter = make_cli(tmp_path)

    cli.exec_command("   ")

    assert presenter.output == ""


def test_cli_unknown_command(tmp_path):
    cli, presenter = make_cli(tmp_path)

    cli.exec_command("abracadabra")

    assert "Невідома команда: abracadabra" in presenter.output


def test_cli_display_uses_given_renderer(tmp_path):
    cli, presenter = make_cli(tmp_path)

    class Shout(Renderer):
        def render(self, obj):
            return obj.upper()

    cli.display("привіт", Shout())

    assert presenter.output == "ПРИВІТ"


def test_cli_accepts_custom_parser():
    class DashParser:
        def parse_args(self, raw):
            return Args(raw.replace("-", ""), "")

    presenter = ScriptedPresenter()
    cli = CLI(presenter, DashParser())
    cli.use_strategy(CatalogStrategy(CharacterCatalog(), CatalogStorage("x")))

    cli.exec_command("li-st")

    assert "Каталог порожній." in presenter.output


def test_cli_run_stops_when_input_ends(tmp_path):
    cli, _ = run(tmp_path, ["list"])

    assert cli.running is True  # завершилось через кінець вводу, а не через exit


def test_cli_run_stops_on_ctrl_c(tmp_path):
    cli, presenter = make_cli(tmp_path)

    def interrupt(prompt):
        raise KeyboardInterrupt

    presenter.get_input = interrupt
    cli.run()  # не має впасти


# ---------- Strategy ----------

def test_strategy_is_abstract():
    with pytest.raises(TypeError):
        CommandStrategy()


def test_strategy_lists_registered_commands():
    strategy = CatalogStrategy(CharacterCatalog(), CatalogStorage("x"))

    assert strategy.get_command_selectors() == [
        "list", "show", "search", "portrait", "portraits", "cache",
        "create", "import", "sync", "update", "save", "help", "exit",
    ]


def test_strategy_can_register_new_command():
    strategy = CatalogStrategy(CharacterCatalog(), CatalogStorage("x"))
    calls = []

    class Ping:
        usage = "ping"
        description = "тест"

        def __init__(self, cli, catalog, storage, args, images=None):
            calls.append(args.command)

        def execute(self):
            calls.append("executed")

    strategy.register_command("ping", Ping)

    assert strategy.exec_command(None, Args("ping")) is True
    assert calls == ["ping", "executed"]
    assert ("ping", "ping", "тест") in strategy.describe()


def test_strategy_returns_false_for_unknown_command():
    strategy = CatalogStrategy(CharacterCatalog(), CatalogStorage("x"))

    assert strategy.exec_command(None, Args("nope")) is False


# ---------- Команди каталогу ----------

def test_help_lists_all_commands(tmp_path):
    _, presenter = run(tmp_path, ["help"])

    for name in ("list", "show", "search", "portrait", "portraits", "cache",
                 "create", "import", "sync", "update", "save", "help", "exit"):
        assert name in presenter.output


def test_list_shows_default_characters(tmp_path):
    _, presenter = run(tmp_path, ["list"])

    assert "Amber" in presenter.output
    assert "Arlecchino" in presenter.output


def test_show_by_name_prints_card_with_image_link(tmp_path):
    _, presenter = run(tmp_path, ["show amber"])

    assert "Outrider" in presenter.output
    assert "https://genshin.jmp.blue/characters/amber/card" in presenter.output


def test_show_by_number(tmp_path):
    _, presenter = run(tmp_path, ["show 2"])

    assert "Dark Side of Dawn" in presenter.output


def test_show_without_argument(tmp_path):
    _, presenter = run(tmp_path, ["show"])

    assert "Вкажіть ім'я або номер" in presenter.output


def test_show_unknown_name_and_number(tmp_path):
    _, presenter = run(tmp_path, ["show нема", "show 99"])

    assert "Персонажа «нема» не знайдено" in presenter.output
    assert "Персонажа «99» не знайдено" in presenter.output


def test_create_adds_character(tmp_path):
    cli, presenter = run(tmp_path, [
        "create", "Hu Tao", "Butterfly Cleanser", "Pyro", "Polearm", "Liyue",
        "https://example.com/hutao.png", "list",
    ])

    assert "Персонажа «Hu Tao» створено" in presenter.output
    assert "5 │ Hu Tao" in presenter.output
    assert cli.strategy.catalog.dirty is True


def test_create_asks_questions_in_order(tmp_path):
    _, presenter = run(tmp_path, ["create", "Новий", "", "", "", "", ""])

    assert presenter.prompts[1:4] == ["Ім'я: ", "Титул: ", "Стихія: "]


def test_interrupted_dialog_cancels_only_that_command(tmp_path):
    cli, presenter = run(tmp_path, ["create", "Хтось"])  # ввід обривається посеред діалогу

    assert "Команду перервано." in presenter.output
    assert len(cli.strategy.catalog) == 4
    assert cli.strategy.catalog.dirty is False


def test_create_rejects_empty_name_without_more_questions(tmp_path):
    cli, presenter = run(tmp_path, ["create", "   "])

    assert "ім'я не може бути порожнім" in presenter.output
    assert len(presenter.prompts) == 3  # catalog>, Ім'я, catalog>


def test_create_rejects_existing_name_without_more_questions(tmp_path):
    cli, presenter = run(tmp_path, ["create", "amber"])

    assert "уже є в каталозі" in presenter.output
    assert len(cli.strategy.catalog) == 4


def test_create_rejects_bad_link(tmp_path):
    cli, presenter = run(tmp_path, [
        "create", "Хтось", "", "", "", "", "не-посилання",
    ])

    assert "посилання має починатися" in presenter.output
    assert len(cli.strategy.catalog) == 4


def test_create_allows_empty_optional_fields(tmp_path):
    cli, _ = run(tmp_path, ["create", "Хтось", "", "", "", "", ""])

    assert cli.strategy.catalog.find("Хтось") is not None


def test_save_writes_file_and_clears_dirty(tmp_path):
    cli, presenter = run(tmp_path, [
        "create", "Хтось", "", "", "", "", "", "save",
    ])

    assert "Збережено персонажів: 5" in presenter.output
    assert cli.strategy.catalog.dirty is False
    assert "Хтось" in (tmp_path / "catalog.json").read_text(encoding="utf-8")


def test_save_reports_write_error(tmp_path):
    cli, presenter = make_cli(tmp_path, ["save"])
    cli.strategy.storage = CatalogStorage(str(tmp_path / "немає_папки" / "c.json"))

    cli.run()

    assert "Не вдалося зберегти" in presenter.output


def test_update_reloads_file_and_shows_list(tmp_path):
    cli, presenter = make_cli(tmp_path, ["update"])
    CatalogStorage(str(tmp_path / "catalog.json")).save([{"name": "Зі файлу"}])

    cli.run()

    assert "Каталог оновлено, персонажів: 1" in presenter.output
    assert "1 │ Зі файлу" in presenter.output


def test_update_when_file_is_missing(tmp_path):
    cli, presenter = make_cli(tmp_path, ["update"])
    (tmp_path / "catalog.json").unlink()

    cli.run()

    assert "Файл каталогу не знайдено" in presenter.output
    assert len(cli.strategy.catalog) == 4


def test_update_with_broken_file_keeps_catalog(tmp_path):
    cli, presenter = make_cli(tmp_path, ["update"])
    (tmp_path / "catalog.json").write_text("{ зламано", encoding="utf-8")

    cli.run()

    assert "Не вдалося оновити каталог" in presenter.output
    assert len(cli.strategy.catalog) == 4


def test_update_asks_confirmation_when_there_are_unsaved_changes(tmp_path):
    cli, presenter = run(tmp_path, [
        "create", "Хтось", "", "", "", "", "", "update", "n",
    ])

    assert "Оновлення скасовано" in presenter.output
    assert cli.strategy.catalog.find("Хтось") is not None


def test_update_after_confirmation_discards_unsaved_changes(tmp_path):
    cli, _ = run(tmp_path, [
        "create", "Хтось", "", "", "", "", "", "update", "y",
    ])

    assert cli.strategy.catalog.find("Хтось") is None
    assert cli.strategy.catalog.dirty is False


# ---------- Вихід ----------

def test_exit_without_changes_stops_immediately(tmp_path):
    cli, presenter = run(tmp_path, ["exit"])

    assert cli.running is False
    assert "До побачення!" in presenter.output
    assert len(presenter.prompts) == 1


def test_exit_with_unsaved_changes_and_save(tmp_path):
    cli, _ = run(tmp_path, ["create", "Хтось", "", "", "", "", "", "exit", "y"])

    assert cli.running is False
    assert "Хтось" in (tmp_path / "catalog.json").read_text(encoding="utf-8")


def test_exit_with_unsaved_changes_and_discard(tmp_path):
    cli, _ = run(tmp_path, ["create", "Хтось", "", "", "", "", "", "exit", "n"])

    assert cli.running is False
    assert "Хтось" not in (tmp_path / "catalog.json").read_text(encoding="utf-8")


def test_exit_can_be_cancelled(tmp_path):
    cli, presenter = run(tmp_path, ["create", "Хтось", "", "", "", "", "", "exit", ""])

    assert cli.running is True
    assert "Вихід скасовано" in presenter.output


def test_exit_stays_if_saving_fails(tmp_path):
    cli, presenter = make_cli(tmp_path, [
        "create", "Хтось", "", "", "", "", "", "exit", "y",
    ])
    cli.strategy.storage = CatalogStorage(str(tmp_path / "немає_папки" / "c.json"))

    cli.run()

    assert cli.running is True
    assert "Не вдалося зберегти" in presenter.output


# ---------- Збирання застосунку (catalog_app) ----------

def test_first_run_creates_file_with_defaults(tmp_path):
    make_cli(tmp_path)

    assert (tmp_path / "catalog.json").exists()
    assert len(CatalogStorage(str(tmp_path / "catalog.json")).load()) == 4


def test_data_survives_restart(tmp_path):
    run(tmp_path, ["create", "Хтось", "", "", "", "", "", "save", "exit"])

    _, presenter = run(tmp_path, ["list"])  # "новий запуск"

    assert "5 │ Хтось" in presenter.output


def test_broken_file_gives_warning_and_defaults(tmp_path):
    (tmp_path / "catalog.json").write_text("{ зламано", encoding="utf-8")

    cli, presenter = make_cli(tmp_path)

    assert "Не вдалося прочитати файл каталогу" in presenter.output
    assert len(cli.strategy.catalog) == 4
    # пошкоджений файл не перезаписується
    assert (tmp_path / "catalog.json").read_text(encoding="utf-8") == "{ зламано"


def test_unwritable_location_does_not_crash(tmp_path):
    presenter = ScriptedPresenter()

    cli = catalog_app.build_cli(presenter, str(tmp_path / "немає_папки" / "c.json"))

    assert len(cli.strategy.catalog) == 4


def test_main_runs_and_exits(tmp_path, monkeypatch, capsys):
    answers = iter(["help", "exit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))

    catalog_app.main(str(tmp_path / "catalog.json"))

    output = capsys.readouterr().out
    assert "Каталог персонажів" in output
    assert "До побачення!" in output


# ---------- Рендерер без нумерації ----------

def test_profile_list_renderer_without_numbers():
    text = ProfileListRenderer(numbered=False).render([CharacterProfile("Amber")])

    assert "№" not in text
    assert "Amber" in text


# ---------- search ----------

def test_search_by_text(tmp_path):
    _, presenter = run(tmp_path, ["search pyro"])

    assert "Знайдено: 3" in presenter.output
    assert "Amber" in presenter.output and "Keqing" not in presenter.output


def test_search_results_have_no_numbers(tmp_path):
    _, presenter = run(tmp_path, ["search amber"])

    assert "№" not in presenter.output


def test_search_with_filters_and_sort(tmp_path):
    _, presenter = run(tmp_path, ["search vision=pyro nation=mondstadt sort=name"])

    assert "Знайдено: 2" in presenter.output
    assert "Arlecchino" not in presenter.output


def test_search_text_and_filter_together(tmp_path):
    _, presenter = run(tmp_path, ["search dil vision=pyro"])

    assert "Знайдено: 1" in presenter.output
    assert "Diluc" in presenter.output


def test_search_nothing_found(tmp_path):
    _, presenter = run(tmp_path, ["search нічого"])

    assert "Нічого не знайдено." in presenter.output


def test_search_requires_text_or_criteria(tmp_path):
    _, presenter = run(tmp_path, ["search"])

    assert "Вкажіть текст або умови" in presenter.output


def test_search_unknown_criterion(tmp_path):
    _, presenter = run(tmp_path, ["search color=red"])

    assert "Невідома умова: color" in presenter.output


def test_search_unknown_sort_key(tmp_path):
    _, presenter = run(tmp_path, ["search amber sort=rarity"])

    assert "сортувати можна за" in presenter.output


# ---------- import ----------

def write_json(tmp_path, text, name="api.json"):
    file = tmp_path / name
    file.write_text(text, encoding="utf-8")
    return str(file)


def test_import_adds_new_characters_and_skips_existing(tmp_path):
    path = write_json(tmp_path, '[{"name": "Hu Tao", "vision": "Pyro"}, {"name": "Amber"}]')

    cli, presenter = run(tmp_path, [f"import {path}"])

    assert "Додано: 1, уже були в каталозі: 1, з помилками: 0." in presenter.output
    assert cli.strategy.catalog.find("Hu Tao") is not None
    assert cli.strategy.catalog.dirty is True
    assert "введіть save" in presenter.output


def test_import_reports_errors_but_keeps_good_items(tmp_path):
    path = write_json(tmp_path, '[{"name": "Хтось"}, {"title": "без імені"}, 7]')

    cli, presenter = run(tmp_path, [f"import {path}"])

    assert "Додано: 1, уже були в каталозі: 0, з помилками: 2." in presenter.output
    assert "елемент 2:" in presenter.output
    assert cli.strategy.catalog.find("Хтось") is not None


def test_import_shows_only_first_errors(tmp_path):
    path = write_json(tmp_path, "[" + ",".join(["7"] * 9) + "]")

    _, presenter = run(tmp_path, [f"import {path}"])

    assert "з помилками: 9" in presenter.output
    assert presenter.output.count("  - елемент") == 5


def test_import_nothing_added_shows_no_save_hint(tmp_path):
    path = write_json(tmp_path, '[{"name": "Amber"}]')

    _, presenter = run(tmp_path, [f"import {path}"])

    assert "Додано: 0" in presenter.output
    assert "введіть save" not in presenter.output


def test_import_requires_file_name(tmp_path):
    _, presenter = run(tmp_path, ["import"])

    assert "Вкажіть файл" in presenter.output


def test_import_missing_file(tmp_path):
    _, presenter = run(tmp_path, ["import немає.json"])

    assert "Файл не знайдено: немає.json" in presenter.output


def test_import_broken_json(tmp_path):
    path = write_json(tmp_path, "{ зламано")

    _, presenter = run(tmp_path, [f"import {path}"])

    assert "Не вдалося імпортувати: файл не є коректним JSON" in presenter.output


def test_import_wrong_top_level_type(tmp_path):
    path = write_json(tmp_path, '"просто рядок"')

    _, presenter = run(tmp_path, [f"import {path}"])

    assert "Не вдалося імпортувати" in presenter.output


def test_import_directory_reports_os_error(tmp_path):
    _, presenter = run(tmp_path, [f"import {tmp_path}"])

    assert "Не вдалося імпортувати" in presenter.output


def test_import_then_save_survives_restart(tmp_path):
    path = write_json(tmp_path, '[{"name": "Hu Tao", "vision": "Pyro"}]')
    run(tmp_path, [f"import {path}", "save", "exit"])

    _, presenter = run(tmp_path, ["list"])

    assert "Hu Tao" in presenter.output


def test_sample_file_from_repository_can_be_imported(tmp_path):
    sample = str(Path(__file__).resolve().parent.parent / "samples" / "characters_api.json")

    cli, presenter = run(tmp_path, [f"import {sample}"])

    assert "з помилками: 0" in presenter.output
    assert len(cli.strategy.catalog) == 4 + 7  # 9 у файлі, 2 з них уже є в стартовому наборі


# ---------- Портрети та кеш ----------

AMBER = "https://genshin.jmp.blue/characters/amber/card"
PNG = b"\x89PNG\r\n\x1a\n" + b"img"


def all_default_images():
    # Підроблений сервер, на якому є портрети всіх стартових персонажів
    return {p.image_url: (PNG + p.name.encode(), "image/png") for p in default_profiles()}


def test_portrait_downloads_then_uses_cache(tmp_path):
    fetcher = FakeFetcher(all_default_images())

    _, presenter = run(tmp_path, ["portrait amber", "portrait amber"], fetcher)

    assert "завантажено з сервера й збережено" in presenter.output
    assert "уже в кеші, запит до сервера не потрібен" in presenter.output
    assert fetcher.calls == [AMBER]


def test_portrait_by_number(tmp_path):
    fetcher = FakeFetcher(all_default_images())

    _, presenter = run(tmp_path, ["portrait 1"], fetcher)

    assert "Портрет «Amber» завантажено" in presenter.output


def test_portrait_file_is_saved_next_to_catalog(tmp_path):
    run(tmp_path, ["portrait amber"], FakeFetcher(all_default_images()))

    files = list((tmp_path / "portraits").iterdir())

    assert len(files) == 1 and files[0].suffix == ".png"


def test_portrait_refresh_asks_server_again(tmp_path):
    fetcher = FakeFetcher(all_default_images())

    _, presenter = run(tmp_path, ["portrait amber", "portrait amber --refresh"], fetcher)

    assert fetcher.calls == [AMBER, AMBER]
    assert presenter.output.count("завантажено з сервера") == 2


def test_portrait_refresh_without_name(tmp_path):
    _, presenter = run(tmp_path, ["portrait --refresh"], FakeFetcher())

    assert "Вкажіть ім'я або номер" in presenter.output


def test_portrait_without_argument(tmp_path):
    _, presenter = run(tmp_path, ["portrait"], FakeFetcher())

    assert "Вкажіть ім'я або номер" in presenter.output


def test_portrait_unknown_character(tmp_path):
    _, presenter = run(tmp_path, ["portrait нема", "portrait 99"], FakeFetcher())

    assert "Персонажа «нема» не знайдено" in presenter.output
    assert "Персонажа «99» не знайдено" in presenter.output


def test_portrait_character_without_link(tmp_path):
    cli, presenter = make_cli(tmp_path, ["portrait Хтось"], FakeFetcher())
    cli.strategy.catalog.add(CharacterProfile("Хтось"))

    cli.run()

    assert "немає посилання на картинку" in presenter.output


def test_portrait_download_failure(tmp_path):
    _, presenter = run(tmp_path, ["portrait amber"], FakeFetcher())  # на "сервері" нічого немає

    assert "Не вдалося отримати портрет «Amber»: немає на сервері" in presenter.output


def test_portraits_downloads_everything_then_uses_cache(tmp_path):
    fetcher = FakeFetcher(all_default_images())

    _, presenter = run(tmp_path, ["portraits", "portraits"], fetcher)

    assert "Завантажено: 4, уже були в кеші: 0, помилок: 0" in presenter.output
    assert "Завантажено: 0, уже були в кеші: 4, помилок: 0" in presenter.output
    assert len(fetcher.calls) == 4  # другий виклик нічого не завантажував


def test_portraits_counts_characters_without_link(tmp_path):
    cli, presenter = make_cli(tmp_path, ["portraits"], FakeFetcher(all_default_images()))
    cli.strategy.catalog.add(CharacterProfile("Без картинки"))

    cli.run()

    assert "без посилання: 1" in presenter.output


def test_portraits_continues_after_single_failure(tmp_path):
    images = all_default_images()
    del images[AMBER]

    _, presenter = run(tmp_path, ["portraits"], FakeFetcher(images))

    assert "Amber: немає на сервері" in presenter.output
    assert "Завантажено: 3, уже були в кеші: 0, помилок: 1" in presenter.output


def test_portraits_gives_up_on_a_dead_server_but_not_on_others(tmp_path):
    # Усі стартові персонажі лежать на одному сервері, і він "не працює"
    cli, presenter = make_cli(tmp_path, ["portraits"], FakeFetcher(
        {"http://localhost:8000/ok.png": (PNG, "image/png")}
    ))
    cli.strategy.catalog.add(CharacterProfile("Локальний", image_url="http://localhost:8000/ok.png"))
    fetcher = cli.strategy.images.fetcher

    cli.run()

    assert "Сервер genshin.jmp.blue недоступний, решту його персонажів пропущено." in presenter.output
    assert "Завантажено: 1, уже були в кеші: 0, помилок: 3, пропущено (сервер недоступний): 1" in presenter.output
    assert len(fetcher.calls) == 4  # 3 невдалі спроби + 1 локальний; четвертого з мертвого сервера немає


def test_portraits_counter_resets_after_success(tmp_path):
    # Невдачі, що чергуються з успіхами, не вважаються "сервер недоступний"
    images = all_default_images()
    names = [p.name for p in default_profiles()]
    for p in default_profiles():
        if p.name in (names[0], names[2]):
            del images[p.image_url]

    _, presenter = run(tmp_path, ["portraits"], FakeFetcher(images))

    assert "помилок: 2, пропущено (сервер недоступний): 0" in presenter.output


def test_cache_command_shows_folder_files_and_counters(tmp_path):
    fetcher = FakeFetcher(all_default_images())

    _, presenter = run(tmp_path, ["portrait amber", "portrait amber", "cache"], fetcher)

    assert f"Папка кешу: {(tmp_path / 'portraits').resolve()}" in presenter.output
    assert "У кеші: 1 файлів" in presenter.output
    assert "із кешу 1, завантажено 1, помилок 0" in presenter.output


def test_cache_clear_with_confirmation(tmp_path):
    fetcher = FakeFetcher(all_default_images())

    _, presenter = run(tmp_path, ["portrait amber", "cache clear", "y", "cache"], fetcher)

    assert "Видалено файлів: 1." in presenter.output
    assert "У кеші: 0 файлів" in presenter.output


def test_cache_clear_can_be_declined(tmp_path):
    fetcher = FakeFetcher(all_default_images())

    _, presenter = run(tmp_path, ["portrait amber", "cache clear", "n", "cache"], fetcher)

    assert "Очищення скасовано." in presenter.output
    assert "У кеші: 1 файлів" in presenter.output


def test_cache_unknown_action(tmp_path):
    _, presenter = run(tmp_path, ["cache wipe"], FakeFetcher())

    assert "Невідома дія" in presenter.output


def test_commands_report_missing_cache(tmp_path):
    presenter = ScriptedPresenter(["portrait amber", "portraits", "cache"])
    cli = CLI(presenter)
    cli.use_strategy(CatalogStrategy(CharacterCatalog(), CatalogStorage(str(tmp_path / "c.json"))))

    cli.run()

    assert presenter.output.count("Кеш портретів не налаштовано.") == 3


def test_default_portraits_folder_is_next_to_catalog_file(tmp_path):
    cli, _ = make_cli(tmp_path)

    assert cli.strategy.images.directory == (tmp_path / "portraits").resolve()


def test_cache_and_catalog_are_independent(tmp_path):
    # Каталог зберігається окремо від портретів, і навпаки
    run(tmp_path, ["portrait amber", "create", "Хтось", "", "", "", "", "", "save", "exit"],
        FakeFetcher(all_default_images()))

    _, presenter = run(tmp_path, ["list", "portrait amber"], FakeFetcher())  # "новий запуск", сервера немає

    assert "Хтось" in presenter.output
    assert "уже в кеші" in presenter.output


def test_local_sample_file_has_explicit_portrait_links(tmp_path):
    sample = str(Path(__file__).resolve().parent.parent / "samples" / "characters_local.json")

    cli, presenter = run(tmp_path, [f"import {sample}"])

    assert "Додано: 4" in presenter.output
    assert cli.strategy.catalog.find("Local Knight").image_url == "http://localhost:8000/knight.png"


def test_sample_portrait_files_are_real_png_images():
    folder = Path(__file__).resolve().parent.parent / "samples" / "portraits"

    for name in ("knight.png", "mage.png", "archer.png"):
        assert (folder / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


# ---------- Розмір у зручному вигляді ----------

def test_human_size_units():
    from cli.catalog_commands import human_size

    assert human_size(0) == "0 Б"
    assert human_size(1023) == "1023 Б"
    assert human_size(1536) == "1.5 КБ"
    assert human_size(3 * 1024 ** 2) == "3.0 МБ"
    assert human_size(5 * 1024 ** 3) == "5.0 ГБ"


# ---------- sync: синхронізація із сервером ----------

def empty_catalog(tmp_path):
    # Каталог без стартових персонажів: так у тестах не виникає звернень до справжнього інтернету
    CatalogStorage(str(tmp_path / "catalog.json")).save([])


def test_sync_adds_characters_from_the_server(tmp_path):
    with running_api() as (base, _):
        cli, presenter = run(tmp_path, [f"sync {base}", "list"])

    assert ("Сервер повідомив про персонажів: 9, додано: 7, "
            "уже були в каталозі: 2, помилок: 0.") in presenter.output
    assert "Hu Tao" in presenter.output
    assert "введіть save" in presenter.output
    assert cli.strategy.catalog.dirty is True


def test_sync_twice_adds_nothing_the_second_time(tmp_path):
    with running_api() as (base, _):
        _, presenter = run(tmp_path, [f"sync {base}", f"sync {base}"])

    assert "додано: 0, уже були в каталозі: 9" in presenter.output


def test_sync_then_portraits_downloads_each_picture_once(tmp_path):
    empty_catalog(tmp_path)
    with running_api() as (base, requests):
        _, presenter = run(tmp_path, [f"sync {base}", "portraits", "portraits"])

    assert "Завантажено: 9, уже були в кеші: 0, помилок: 0" in presenter.output
    assert "Завантажено: 0, уже були в кеші: 9, помилок: 0" in presenter.output
    assert len([r for r in requests if r.endswith("/card")]) == 9


def test_sync_with_unreachable_server(tmp_path):
    url = dead_url()

    cli, presenter = run(tmp_path, [f"sync {url}"])

    assert f"Не вдалося синхронізувати з {url}" in presenter.output
    assert len(cli.strategy.catalog) == 4


def test_sync_rejects_a_bad_address(tmp_path):
    _, presenter = run(tmp_path, ["sync ftp://сервер"])

    assert "адреса сервера має починатися з http://" in presenter.output


def test_sync_shows_problems_with_single_characters(tmp_path):
    with running_api(broken=("hu-tao",)) as (base, _):
        _, presenter = run(tmp_path, [f"sync {base}"])

    assert "помилок: 1" in presenter.output
    assert "  - hu-tao:" in presenter.output


def test_sync_reports_a_server_that_stopped_answering(tmp_path):
    with running_api(broken=("amber", "diluc", "hu-tao")) as (base, _):
        _, presenter = run(tmp_path, [f"sync {base}"])

    assert "Сервер перестав відповідати, синхронізацію зупинено." in presenter.output


def test_sync_without_new_characters_does_not_suggest_saving(tmp_path):
    empty_catalog(tmp_path)
    with running_api([]) as (base, _):
        _, presenter = run(tmp_path, [f"sync {base}"])

    assert "додано: 0" in presenter.output
    assert "введіть save" not in presenter.output


def test_sync_without_argument_uses_the_default_server(tmp_path):
    from infra.webapi import DEFAULT_BASE_URL
    from services.sync import SyncReport

    with patch("cli.catalog_commands.sync_catalog", return_value=SyncReport(0, (), 0, (), False)) as fake:
        run(tmp_path, ["sync"])

    assert fake.call_args[0][1] == DEFAULT_BASE_URL


def test_synced_characters_survive_save_and_restart(tmp_path):
    with running_api() as (base, _):
        run(tmp_path, [f"sync {base}", "save", "exit"])

    _, presenter = run(tmp_path, ["list"])

    assert "Zhongli" in presenter.output
