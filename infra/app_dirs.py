import os
import sys
from pathlib import Path

# Назва папки з даними користувача
APP_DIR_NAME = "CharacterCatalog"

# Змінна середовища, якою можна вказати власну папку з даними
HOME_ENV = "CHARACTER_CATALOG_HOME"


def user_data_dir(platform=None, env=None, home=None):
    # Де встановлений застосунок зберігає дані користувача (каталог і портрети).
    # Це стандартні папки операційних систем, які радить матеріал практичної 15.
    #   macOS:   ~/Library/Application Support/CharacterCatalog
    #   Windows: %APPDATA%\CharacterCatalog
    #   Linux:   $XDG_DATA_HOME/CharacterCatalog або ~/.local/share/CharacterCatalog
    # Параметри потрібні лише тестам, у програмі всі вони беруться з системи.
    platform = platform or sys.platform
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    custom = env.get(HOME_ENV)
    if custom:
        return Path(custom).expanduser()
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP_DIR_NAME
    if platform.startswith("win"):
        base = env.get("APPDATA")
        return (Path(base) if base else home / "AppData" / "Roaming") / APP_DIR_NAME
    base = env.get("XDG_DATA_HOME")
    return (Path(base) if base else home / ".local" / "share") / APP_DIR_NAME


def default_storage_path(frozen=None, platform=None, env=None, home=None):
    # Де лежить файл каталогу, якщо користувач не вказав шлях сам.
    #   Встановлений (зібраний) застосунок або заданий CHARACTER_CATALOG_HOME:
    #       папка даних користувача. Так має бути, бо застосунок, запущений подвійним
    #       кліком, не має права писати в "поточну папку".
    #   Запуск із вихідного коду (python3 catalog_app.py): catalog.json у поточній папці, як і раніше.
    env_map = os.environ if env is None else env
    if frozen is None:
        frozen = getattr(sys, "frozen", False)
    if not (frozen or env_map.get(HOME_ENV)):
        return "catalog.json"
    folder = user_data_dir(platform, env_map, home)
    folder.mkdir(parents=True, exist_ok=True)
    return str(folder / "catalog.json")
