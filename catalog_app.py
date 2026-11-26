import sys
from pathlib import Path

import app_info
from cli.facade import CLI
from cli.presenter import Presenter
from cli.strategies import CatalogStrategy
from core.catalog import CharacterCatalog, default_profiles
from gui.viewmodel import CatalogViewModel
from infra.app_dirs import default_storage_path
from infra.catalog_storage import CatalogStorage
from infra.display import ConsoleDisplayer
from infra.image_cache import ImageCache
from infra.image_fetcher import HttpImageFetcher


def load_catalog(storage):
    # Повертає пару (каталог, попередження або None)
    warning = None
    try:
        data = storage.load()
        if data is not None:
            catalog = CharacterCatalog()
            catalog.load_from_data(data)
            return catalog, None
    except (OSError, ValueError) as error:
        warning = f"Не вдалося прочитати файл каталогу ({error}). Завантажено стандартний набір."
    catalog = CharacterCatalog(default_profiles())
    if warning is None:
        # Перший запуск: створюємо файл зі стандартним набором
        try:
            storage.save(catalog.get_all_data())
        except OSError:
            pass
    return catalog, warning


def build_parts(storage_path, fetcher, images_dir):
    # Спільне для консолі й вікна: файл каталогу, каталог у пам'яті та кеш портретів.
    # Портрети за замовчуванням лежать у папці portraits поруч із файлом каталогу,
    # тому обидва інтерфейси працюють з однаковими даними.
    storage = CatalogStorage(storage_path)
    catalog, warning = load_catalog(storage)
    images = ImageCache(
        images_dir or Path(storage_path).resolve().parent / "portraits",
        fetcher or HttpImageFetcher(),
    )
    return storage, catalog, images, warning


def build_cli(presenter, storage_path="catalog.json", fetcher=None, images_dir=None):
    # Консольний інтерфейс: дані -> логіка -> CLI
    storage, catalog, images, warning = build_parts(storage_path, fetcher, images_dir)
    cli = CLI(presenter)
    cli.use_strategy(CatalogStrategy(catalog, storage, images))
    if warning:
        cli.error(warning)
    return cli


def build_view_model(storage_path="catalog.json", fetcher=None, images_dir=None):
    # Графічний інтерфейс: дані -> логіка -> ViewModel (вікно підключається окремо)
    storage, catalog, images, warning = build_parts(storage_path, fetcher, images_dir)
    return CatalogViewModel(catalog, storage, images, status=warning or "")


def main(storage_path=None):
    # Шлях за замовчуванням залежить від того, як запущено програму (див. infra/app_dirs.py)
    cli = build_cli(Presenter(ConsoleDisplayer()), storage_path or default_storage_path())
    cli.show("Каталог персонажів. Введіть help, щоб побачити команди.")
    cli.run()


def run(argv=None):
    # Розбір командного рядка: python3 catalog_app.py [--version] [файл_каталогу.json]
    args = sys.argv[1:] if argv is None else argv
    args = [a for a in args if not a.startswith("-psn")]  # так macOS передає аргумент при запуску з Finder
    if "--version" in args:
        print(f"{app_info.APP_NAME} {app_info.VERSION}")
        return 0
    main(args[0] if args else None)
    return 0


if __name__ == "__main__":
    sys.exit(run())
