import re
import shutil
import subprocess
from pathlib import Path

import app_info
import catalog_app
import gui_app
from infra.app_dirs import APP_DIR_NAME, HOME_ENV, default_storage_path, user_data_dir

ROOT = Path(__file__).resolve().parent.parent
HOME = Path("/home/dora")


# ---------- user_data_dir: стандартні папки систем ----------

def test_macos_data_folder():
    path = user_data_dir("darwin", {}, HOME)

    assert path == HOME / "Library" / "Application Support" / APP_DIR_NAME


def test_windows_data_folder_uses_appdata():
    path = user_data_dir("win32", {"APPDATA": "/appdata"}, HOME)

    assert path == Path("/appdata") / APP_DIR_NAME


def test_windows_data_folder_without_appdata():
    assert user_data_dir("win32", {}, HOME) == HOME / "AppData" / "Roaming" / APP_DIR_NAME


def test_linux_data_folder():
    assert user_data_dir("linux", {}, HOME) == HOME / ".local" / "share" / APP_DIR_NAME


def test_linux_data_folder_respects_xdg():
    assert user_data_dir("linux", {"XDG_DATA_HOME": "/xdg"}, HOME) == Path("/xdg") / APP_DIR_NAME


def test_custom_folder_wins_on_every_system():
    env = {HOME_ENV: "/my/data"}

    for platform in ("darwin", "win32", "linux"):
        assert user_data_dir(platform, env, HOME) == Path("/my/data")


def test_data_folder_defaults_to_real_system_values():
    assert user_data_dir(env={}).name == APP_DIR_NAME


# ---------- default_storage_path: розробка проти встановленого застосунку ----------

def test_running_from_source_keeps_catalog_in_current_folder():
    assert default_storage_path(frozen=False, env={}) == "catalog.json"


def test_installed_app_uses_user_data_folder_and_creates_it(tmp_path):
    path = default_storage_path(frozen=True, platform="darwin", env={}, home=tmp_path)

    expected = tmp_path / "Library" / "Application Support" / APP_DIR_NAME
    assert Path(path) == expected / "catalog.json"
    assert expected.is_dir()


def test_custom_folder_switches_even_when_running_from_source(tmp_path):
    path = default_storage_path(frozen=False, env={HOME_ENV: str(tmp_path / "data")})

    assert Path(path) == tmp_path / "data" / "catalog.json"
    assert (tmp_path / "data").is_dir()


def test_frozen_flag_of_python_is_detected_automatically():
    # Звичайний запуск тестів не є "заморожений" застосунок
    assert default_storage_path(env={}) == "catalog.json"


# ---------- Точки входу ----------

def test_version_flag_of_console_tool(capsys):
    assert catalog_app.run(["--version"]) == 0

    assert capsys.readouterr().out == f"{app_info.APP_NAME} {app_info.VERSION}\n"


def test_version_flag_of_window_does_not_need_pyqt(capsys):
    assert gui_app.run(["--version"]) == 0

    assert app_info.VERSION in capsys.readouterr().out


def test_console_tool_takes_catalog_path_from_arguments(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "exit")
    file = tmp_path / "my.json"

    assert catalog_app.run([str(file)]) == 0

    assert file.exists()  # перший запуск створив файл за вказаним шляхом


def test_console_tool_ignores_finder_argument(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "exit")
    file = tmp_path / "my.json"

    catalog_app.run(["-psn_0_12345", str(file)])

    assert file.exists()


def test_console_tool_uses_custom_data_folder_from_environment(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "exit")
    monkeypatch.setattr("os.environ", {HOME_ENV: str(tmp_path / "home")})

    catalog_app.run([])

    assert (tmp_path / "home" / "catalog.json").exists()


# ---------- Версія ----------

def test_version_looks_like_semantic_version():
    assert re.fullmatch(r"\d+\.\d+\.\d+", app_info.VERSION)
    assert app_info.APP_NAME == "Character Catalog"


# ---------- Файли розгортання ----------

def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def test_build_script_has_valid_bash_syntax():
    bash = shutil.which("bash")
    if bash is None:
        return  # на цій машині немає bash, перевірка неможлива
    result = subprocess.run([bash, "-n", str(ROOT / "packaging" / "build_mac.sh")], capture_output=True)

    assert result.returncode == 0, result.stderr.decode()


def test_build_script_contains_all_stages():
    script = read("packaging/build_mac.sh")

    assert script.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in script
    for part in ("PyInstaller", "--windowed", "--onefile", "pytest", "hdiutil create",
                 "shasum -a 256", "CHARACTER_CATALOG_HOME", "gui_app.py", "catalog_app.py"):
        assert part in script


def test_install_text_explains_first_launch_and_data_location():
    text = read("packaging/INSTALL.txt")

    for part in ("Applications", "Open", "xattr", "Application Support/CharacterCatalog"):
        assert part in text


def test_build_requirements_and_gitignore():
    assert "pyinstaller" in read("requirements-build.txt").lower()
    ignored = read(".gitignore").split()
    for item in ("build/", "dist/", "*.spec"):
        assert item in ignored
