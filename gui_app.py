import sys

import catalog_app


def main(storage_path="catalog.json"):
    # PyQt імпортуємо тут, щоб цей файл можна було завантажити й без нього
    from PyQt6.QtWidgets import QApplication

    from gui.window import MainWindow

    app = QApplication(sys.argv)
    window = MainWindow(catalog_app.build_view_model(storage_path))
    window.show()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ModuleNotFoundError as error:
        if not (error.name or "").startswith("PyQt6"):
            raise
        print("Потрібна бібліотека PyQt6. Встановіть: python3 -m pip install PyQt6")
        sys.exit(1)
