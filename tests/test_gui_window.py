import os
from pathlib import Path

import pytest

# Ці тести потребують PyQt6 і без нього пропускаються.
# Вікно створюється "за лаштунками" (offscreen), тому на екрані нічого не з'являється.
pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import catalog_app
from core.catalog import default_profiles
from tests.fakeapi import running_api
from tests.fakes import FakeFetcher

from PyQt6.QtWidgets import QApplication, QSizePolicy

from gui.window import AddCharacterDialog, MainWindow

# QApplication має жити весь час, поки існують вікна. Якщо його не зберегти у змінній,
# Python одразу видалить його, і Qt аварійно завершить програму при створенні вікна.
APP = QApplication.instance() or QApplication([])

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
KNIGHT_PNG = (SAMPLES / "portraits" / "knight.png").read_bytes()


def make_window(tmp_path, images=None):
    fetcher = FakeFetcher(images)
    vm = catalog_app.build_view_model(str(tmp_path / "catalog.json"), fetcher=fetcher)
    return MainWindow(vm), vm


def card_names(window):
    return [widget.card.name for widget in window.card_widgets]


def test_window_shows_one_card_per_character(tmp_path):
    window, _ = make_window(tmp_path)

    assert card_names(window) == ["Amber", "Arlecchino", "Diluc", "Keqing"]
    assert window.windowTitle() == "Каталог персонажів"


def test_typing_in_search_box_filters_cards(tmp_path):
    window, _ = make_window(tmp_path)

    window.search_edit.setText("amber")

    assert card_names(window) == ["Amber"]
    assert window.summary_label.text() == "Показано 1 з 4"


def test_search_without_matches_shows_message(tmp_path):
    window, _ = make_window(tmp_path)

    window.search_edit.setText("zzzzzz")

    assert card_names(window) == []
    assert not window.empty_label.isHidden()


def test_filter_box_filters_cards(tmp_path):
    window, _ = make_window(tmp_path)
    box = window.filter_boxes["nation"]

    box.setCurrentIndex(box.findData("Mondstadt"))

    assert card_names(window) == ["Amber", "Diluc"]


def test_sort_box_changes_order(tmp_path):
    window, _ = make_window(tmp_path)

    window.sort_box.setCurrentIndex(window.sort_box.findData("nation"))

    assert card_names(window) == ["Keqing", "Amber", "Diluc", "Arlecchino"]


def test_filter_boxes_list_values_from_catalog(tmp_path):
    window, _ = make_window(tmp_path)
    box = window.filter_boxes["vision"]

    values = [box.itemData(i) for i in range(box.count())]

    assert values == ["", "Electro", "Pyro"]
    assert box.itemText(0) == "Усі стихії"


def test_adding_a_character_updates_cards_and_filters(tmp_path):
    window, vm = make_window(tmp_path)

    vm.add_character({"name": "Хтось", "vision": "Geo"})

    assert "Хтось" in card_names(window)
    box = window.filter_boxes["vision"]
    assert "Geo" in [box.itemData(i) for i in range(box.count())]


def test_status_bar_shows_view_model_status(tmp_path):
    window, vm = make_window(tmp_path)

    vm.add_character({"name": "Хтось"})

    assert window.statusBar().currentMessage() == "Додано персонажа «Хтось»"


def test_card_without_portrait_shows_placeholder(tmp_path):
    window, _ = make_window(tmp_path)

    assert window.card_widgets[0].portrait.text().startswith("Немає")


def test_card_shows_real_portrait_after_download(tmp_path):
    images = {p.image_url: (KNIGHT_PNG, "image/png") for p in default_profiles()}
    window, vm = make_window(tmp_path, images)

    vm.download_portraits()

    assert all(widget.portrait.text() == "" for widget in window.card_widgets)


def test_download_button_flow_through_window_method(tmp_path):
    images = {p.image_url: (KNIGHT_PNG, "image/png") for p in default_profiles()}
    window, vm = make_window(tmp_path, images)

    window.download_portraits()

    assert vm.status.startswith("Портрети: завантажено 4")
    assert window.statusBar().currentMessage() == vm.status


def test_add_dialog_collects_values(tmp_path):
    dialog = AddCharacterDialog()

    dialog.edits["name"].setText("Хтось")
    dialog.edits["nation"].setText("Liyue")

    values = dialog.values()
    assert values["name"] == "Хтось"
    assert values["nation"] == "Liyue"
    assert values["title"] == ""
    assert set(values) == {"name", "title", "vision", "weapon", "nation", "image_url"}


def test_cards_do_not_stretch_to_the_height_of_the_window(tmp_path):
    window, _ = make_window(tmp_path)

    window.search_edit.setText("amber")  # одна картка

    assert len(window.card_widgets) == 1
    policy = window.card_widgets[0].sizePolicy()
    assert policy.verticalPolicy() == QSizePolicy.Policy.Maximum


def test_sync_button_flow_adds_cards(tmp_path):
    window, vm = make_window(tmp_path)

    with running_api() as (base, _requests):
        window._ask_server_url = lambda: (base, True)  # замість справжнього діалогу
        window.sync_from_server()

    assert "Hu Tao" in card_names(window)
    assert window.statusBar().currentMessage().startswith("З сервера: додано 7")


def test_sync_button_does_nothing_when_the_dialog_is_cancelled_or_empty(tmp_path):
    window, vm = make_window(tmp_path)

    window._ask_server_url = lambda: ("http://127.0.0.1:1", False)
    window.sync_from_server()
    window._ask_server_url = lambda: ("   ", True)
    window.sync_from_server()

    assert len(card_names(window)) == 4
    assert vm.status == ""
