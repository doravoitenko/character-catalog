import sys

import app_info
import catalog_app
from infra.app_dirs import default_storage_path


def main(storage_path=None):
    # PyQt імпортуємо тут, щоб цей файл можна було завантажити й без нього
    from PyQt6.QtWidgets import QApplication

    from gui.window import MainWindow

    app = QApplication(sys.argv)
    window = MainWindow(catalog_app.build_view_model(storage_path or default_storage_path()))
    window.show()
    return app.exec()


def run(argv=None):
    # Розбір командного рядка: python3 gui_app.py [--version] [файл_каталогу.json]
    args = sys.argv[1:] if argv is None else argv
    args = [a for a in args if not a.startswith("-psn")]  # так macOS передає аргумент при запуску з Finder
    if "--version" in args:
        print(f"{app_info.APP_NAME} {app_info.VERSION}")
        return 0
    return main(args[0] if args else None)


if __name__ == "__main__":
    try:
        sys.exit(run())
    except ModuleNotFoundError as error:
        if not (error.name or "").startswith("PyQt6"):
            raise
        print("Потрібна бібліотека PyQt6. Встановіть: python3 -m pip install PyQt6")
        sys.exit(1)
