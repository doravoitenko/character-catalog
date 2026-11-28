from pathlib import Path

import catalog_app
from core.catalog import default_profiles
from infra.catalog_storage import CatalogStorage
from tests.fakeapi import dead_url, running_api
from tests.fakes import FakeFetcher, ScriptedPresenter

PNG = b"\x89PNG\r\n\x1a\n" + b"img"


def server_images():
    # Підроблений сервер із портретами всіх стартових персонажів
    return {p.image_url: (PNG, "image/png") for p in default_profiles()}


def make_vm(tmp_path, images=None):
    fetcher = FakeFetcher(images)
    vm = catalog_app.build_view_model(str(tmp_path / "catalog.json"), fetcher=fetcher)
    return vm, fetcher


def names(vm):
    return [card.name for card in vm.cards()]


def write_json(tmp_path, text, name="data.json"):
    file = tmp_path / name
    file.write_text(text, encoding="utf-8")
    return str(file)


# ---------- Картки ----------

def test_cards_show_everyone_sorted_by_name(tmp_path):
    vm, _ = make_vm(tmp_path)

    assert names(vm) == ["Amber", "Arlecchino", "Diluc", "Keqing"]


def test_card_contains_ready_to_show_data(tmp_path):
    card = make_vm(tmp_path)[0].cards()[0]

    assert card.name == "Amber"
    assert card.subtitle == "Outrider"
    assert card.badges == ("Pyro", "Bow", "Mondstadt")
    assert card.portrait_path == ""


def test_card_badges_skip_empty_fields(tmp_path):
    vm, _ = make_vm(tmp_path)

    vm.add_character({"name": "Хтось", "vision": "Geo"})
    card = [c for c in vm.cards() if c.name == "Хтось"][0]

    assert card.badges == ("Geo",)
    assert card.subtitle == ""


def test_drawing_cards_never_touches_the_network(tmp_path):
    vm, fetcher = make_vm(tmp_path, server_images())

    vm.cards()
    vm.summary

    assert fetcher.calls == []


def test_card_gets_portrait_path_once_it_is_cached(tmp_path):
    vm, _ = make_vm(tmp_path, server_images())
    amber = vm.catalog.find("Amber")

    vm.images.get(amber.image_url)
    card = vm.cards()[0]

    assert Path(card.portrait_path).read_bytes() == PNG


# ---------- Пошук, фільтри, сортування ----------

def test_search_filters_cards_and_updates_summary(tmp_path):
    vm, _ = make_vm(tmp_path)

    vm.set_search("amb")

    assert names(vm) == ["Amber"]
    assert vm.summary == "Показано 1 з 4"


def test_filter_by_field(tmp_path):
    vm, _ = make_vm(tmp_path)

    vm.set_filter("nation", "Mondstadt")

    assert names(vm) == ["Amber", "Diluc"]


def test_search_and_filter_work_together(tmp_path):
    vm, _ = make_vm(tmp_path)

    vm.set_filter("vision", "Pyro")
    vm.set_search("dil")

    assert names(vm) == ["Diluc"]


def test_sort_order(tmp_path):
    vm, _ = make_vm(tmp_path)

    vm.set_sort("nation")

    assert names(vm) == ["Keqing", "Amber", "Diluc", "Arlecchino"]


def test_unknown_filter_or_sort_is_rejected(tmp_path):
    vm, _ = make_vm(tmp_path)

    for action in (lambda: vm.set_filter("color", "red"), lambda: vm.set_sort("rarity")):
        try:
            action()
        except ValueError:
            continue
        raise AssertionError("очікувалась ValueError")


def test_filter_options(tmp_path):
    vm, _ = make_vm(tmp_path)

    assert vm.filter_options("vision") == ["Electro", "Pyro"]
    assert vm.filter_options("nation") == ["Liyue", "Mondstadt", "Snezhnaya"]


def test_sort_options_match_core_sort_keys(tmp_path):
    from core.catalog import SORT_KEYS
    vm, _ = make_vm(tmp_path)

    assert [key for key, _title in vm.SORT_OPTIONS] == list(SORT_KEYS)


# ---------- Observer ----------

def test_every_user_action_notifies_listeners(tmp_path):
    vm, _ = make_vm(tmp_path, server_images())
    calls = []
    vm.subscribe(lambda: calls.append(1))
    vm.subscribe(lambda: calls.append(2))

    vm.set_search("a")
    vm.set_filter("vision", "Pyro")
    vm.set_sort("weapon")
    vm.download_portraits()
    vm.add_character({"name": "Хтось"})
    vm.save()

    assert calls == [1, 2] * 6


def test_failed_actions_notify_too_so_the_status_is_shown(tmp_path):
    vm, _ = make_vm(tmp_path)
    calls = []
    vm.subscribe(lambda: calls.append(1))

    vm.add_character({"name": ""})
    vm.import_file(str(tmp_path / "немає.json"))

    assert len(calls) == 2


# ---------- Портрети ----------

def test_download_portraits_fills_cards_and_reports(tmp_path):
    vm, _ = make_vm(tmp_path, server_images())

    result = vm.download_portraits()

    assert result.downloaded == 4
    assert vm.status.startswith("Портрети: завантажено 4, із кешу 0, помилок 0")
    assert all(card.portrait_path for card in vm.cards())


def test_second_download_uses_cache(tmp_path):
    vm, fetcher = make_vm(tmp_path, server_images())
    vm.download_portraits()

    vm.download_portraits()

    assert "завантажено 0, із кешу 4" in vm.status
    assert len(fetcher.calls) == 4


def test_download_portraits_with_dead_server(tmp_path):
    vm, _ = make_vm(tmp_path)  # на "сервері" нічого немає

    vm.download_portraits()

    assert "помилок 3, пропущено 1" in vm.status
    assert not any(card.portrait_path for card in vm.cards())


# ---------- Імпорт ----------

def test_import_adds_characters_and_reports(tmp_path):
    vm, _ = make_vm(tmp_path)
    path = write_json(tmp_path, '[{"name": "Hu Tao", "vision": "Pyro"}, {"name": "Amber"}]')

    vm.import_file(path)

    assert "Hu Tao" in names(vm)
    assert vm.status == "Імпорт: додано 1, уже були 1, з помилками 0"
    assert vm.has_unsaved_changes is True


def test_import_of_repository_sample(tmp_path):
    vm, _ = make_vm(tmp_path)
    sample = str(Path(__file__).resolve().parent.parent / "samples" / "characters_api.json")

    vm.import_file(sample)

    assert len(vm.catalog) == 4 + 7


def test_import_updates_filter_options(tmp_path):
    vm, _ = make_vm(tmp_path)
    sample = str(Path(__file__).resolve().parent.parent / "samples" / "characters_api.json")

    vm.import_file(sample)

    assert "Cryo" in vm.filter_options("vision")


def test_import_problems_are_reported_in_status(tmp_path):
    vm, _ = make_vm(tmp_path)

    vm.import_file(str(tmp_path / "немає.json"))
    assert vm.status.startswith("Файл не знайдено")

    vm.import_file(write_json(tmp_path, "{ зламано"))
    assert "файл не є коректним JSON" in vm.status

    vm.import_file(write_json(tmp_path, '"рядок"', "x.json"))
    assert vm.status.startswith("Не вдалося імпортувати")

    vm.import_file(str(tmp_path))  # це папка
    assert vm.status.startswith("Не вдалося імпортувати")
    assert len(vm.catalog) == 4


# ---------- Додавання ----------

def test_add_character_returns_none_and_shows_card(tmp_path):
    vm, _ = make_vm(tmp_path)

    error = vm.add_character({"name": "  Хтось ", "title": "Герой", "image_url": "https://x/a.png"})

    assert error is None
    assert "Хтось" in names(vm)
    assert vm.status == "Додано персонажа «Хтось»"
    assert vm.has_unsaved_changes is True


def test_add_character_rejects_bad_data_with_readable_reason(tmp_path):
    vm, _ = make_vm(tmp_path)

    cases = [
        ({"name": "   "}, "ім'я не може бути порожнім"),
        ({"name": "amber"}, "уже є в каталозі"),
        ({"name": "Хтось", "image_url": "ftp://x"}, "http://"),
    ]
    for values, reason in cases:
        error = vm.add_character(values)
        assert reason in error
        assert vm.status.startswith("Не вдалося додати")

    assert len(vm.catalog) == 4
    assert vm.has_unsaved_changes is False


# ---------- Збереження й оновлення ----------

def test_save_writes_file_and_clears_flag(tmp_path):
    vm, _ = make_vm(tmp_path)
    vm.add_character({"name": "Хтось"})

    vm.save()

    assert vm.has_unsaved_changes is False
    assert vm.status == "Збережено персонажів: 5"
    assert "Хтось" in (tmp_path / "catalog.json").read_text(encoding="utf-8")


def test_failed_save_keeps_flag_and_reports(tmp_path):
    vm, _ = make_vm(tmp_path)
    vm.add_character({"name": "Хтось"})
    vm.storage = CatalogStorage(str(tmp_path / "немає_папки" / "c.json"))

    vm.save()

    assert vm.has_unsaved_changes is True
    assert vm.status.startswith("Не вдалося зберегти")


def test_reload_takes_data_from_file_and_drops_unsaved_changes(tmp_path):
    vm, _ = make_vm(tmp_path)
    vm.add_character({"name": "Хтось"})
    CatalogStorage(str(tmp_path / "catalog.json")).save([{"name": "Зі файлу"}])

    vm.reload()

    assert names(vm) == ["Зі файлу"]
    assert vm.has_unsaved_changes is False
    assert vm.status == "Каталог оновлено, персонажів: 1"


def test_reload_problems_keep_the_catalog(tmp_path):
    vm, _ = make_vm(tmp_path)

    (tmp_path / "catalog.json").write_text("{ зламано", encoding="utf-8")
    vm.reload()
    assert vm.status.startswith("Не вдалося оновити")

    (tmp_path / "catalog.json").unlink()
    vm.reload()
    assert vm.status.startswith("Файл каталогу не знайдено")
    assert len(vm.catalog) == 4


def test_filter_is_reset_when_its_value_disappears(tmp_path):
    vm, _ = make_vm(tmp_path)
    vm.set_filter("vision", "Pyro")
    CatalogStorage(str(tmp_path / "catalog.json")).save([{"name": "Крижаний", "vision": "Cryo"}])

    vm.reload()

    assert vm.filters["vision"] == ""
    assert names(vm) == ["Крижаний"]


def test_filter_stays_when_its_value_still_exists(tmp_path):
    vm, _ = make_vm(tmp_path)
    vm.set_filter("vision", "Pyro")

    vm.add_character({"name": "Хтось", "vision": "Geo"})

    assert vm.filters["vision"] == "Pyro"


def test_damaged_catalog_file_becomes_initial_status(tmp_path):
    (tmp_path / "catalog.json").write_text("{ зламано", encoding="utf-8")

    vm, _ = make_vm(tmp_path)

    assert "Не вдалося прочитати файл каталогу" in vm.status
    assert len(vm.catalog) == 4


# ---------- Консоль і вікно працюють з одними даними ----------

def test_both_interfaces_share_files_and_portrait_folder(tmp_path):
    vm, _ = make_vm(tmp_path)
    cli = catalog_app.build_cli(ScriptedPresenter(), str(tmp_path / "catalog.json"))

    assert vm.images.directory == cli.strategy.images.directory == (tmp_path / "portraits").resolve()


def test_character_created_in_console_is_visible_in_window(tmp_path):
    presenter = ScriptedPresenter(["create", "Консольний", "", "", "", "", "", "save", "exit"])
    catalog_app.build_cli(presenter, str(tmp_path / "catalog.json")).run()

    vm, _ = make_vm(tmp_path)

    assert "Консольний" in names(vm)


def test_character_created_in_window_is_visible_in_console(tmp_path):
    vm, _ = make_vm(tmp_path)
    vm.add_character({"name": "Віконний"})
    vm.save()

    presenter = ScriptedPresenter(["list"])
    catalog_app.build_cli(presenter, str(tmp_path / "catalog.json")).run()

    assert "Віконний" in presenter.output


# ---------- Синхронізація із сервером ----------

def test_sync_adds_cards_and_reports_in_status(tmp_path):
    vm, _ = make_vm(tmp_path)

    with running_api() as (base, _requests):
        vm.sync(base)

    assert len(vm.catalog) == 11
    assert "Hu Tao" in names(vm)
    assert vm.status == "З сервера: додано 7, уже були 2, помилок 0"
    assert vm.has_unsaved_changes is True


def test_sync_remembers_the_server_address(tmp_path):
    from infra.webapi import DEFAULT_BASE_URL
    vm, _ = make_vm(tmp_path)
    assert vm.server_url == DEFAULT_BASE_URL

    with running_api() as (base, _requests):
        vm.sync(f"  {base} ")
        assert vm.server_url == base
        vm.sync()  # без адреси використовується остання

    assert "додано 0, уже були 9" in vm.status


def test_sync_updates_filter_options(tmp_path):
    vm, _ = make_vm(tmp_path)

    with running_api() as (base, _requests):
        vm.sync(base)

    assert "Cryo" in vm.filter_options("vision")


def test_sync_failure_is_shown_in_status_and_changes_nothing(tmp_path):
    vm, _ = make_vm(tmp_path)
    calls = []
    vm.subscribe(lambda: calls.append(1))

    vm.sync(dead_url())

    assert vm.status.startswith("Не вдалося синхронізувати")
    assert len(vm.catalog) == 4
    assert calls == [1]


def test_sync_reports_a_server_that_stopped_answering(tmp_path):
    vm, _ = make_vm(tmp_path)

    with running_api(broken=("amber", "diluc", "hu-tao")) as (base, _requests):
        vm.sync(base)

    assert vm.status.endswith("сервер перестав відповідати")


def test_sync_rejects_a_bad_address(tmp_path):
    vm, _ = make_vm(tmp_path)

    vm.sync("ftp://x")

    assert "http://" in vm.status


def test_synced_characters_get_real_portraits_from_the_same_server(tmp_path):
    (tmp_path / "catalog.json").write_text('{"characters": []}', encoding="utf-8")
    vm = catalog_app.build_view_model(str(tmp_path / "catalog.json"))  # справжній завантажувач

    with running_api() as (base, requests):
        vm.sync(base)
        vm.download_portraits()
        vm.download_portraits()

    assert all(Path(card.portrait_path).read_bytes().startswith(b"\x89PNG") for card in vm.cards())
    assert len([r for r in requests if r.endswith("/card")]) == 9
    assert "із кешу 9" in vm.status
