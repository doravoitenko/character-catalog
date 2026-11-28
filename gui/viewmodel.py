from dataclasses import dataclass

from core.api_parser import CharacterApiParser
from core.catalog import FILTER_FIELDS, SORT_KEYS, CatalogFilter
from core.profile import CharacterProfile
from infra.api_sync import ApiError
from infra.image_batch import download_all
from infra.json_source import JsonFileSource
from infra.webapi import DEFAULT_BASE_URL
from services.sync import sync_catalog


# Усе, що потрібно вікну, щоб намалювати одну картку персонажа.
# Це готові до показу дані: вікно нічого не обчислює, лише розставляє їх на екрані.
@dataclass(frozen=True)
class CardViewModel:
    name: str
    subtitle: str          # титул
    badges: tuple          # стихія, зброя, країна (лише непорожні)
    portrait_path: str     # шлях до локального файлу або "", якщо портрета ще немає


# VIEWMODEL з патерну MVVM (Model-View-ViewModel).
#   Model     - CharacterCatalog, CharacterProfile, ImageCache (ядро й дані).
#   ViewModel - цей клас: тримає стан екрана (пошук, фільтри, сортування, повідомлення)
#               і виконує дії користувача. Нічого не знає про віджети й навіть не імпортує
#               PyQt, тому його можна повністю перевірити тестами без вікна.
#   View      - gui/window.py: підписується на зміни й перемальовує екран.
# Зв'язок ViewModel -> View зроблено патерном OBSERVER: після кожної зміни стану
# ViewModel викликає всіх підписаних слухачів (subscribe).
class CatalogViewModel:

    # Варіанти сортування для списку у вікні: (ключ ядра, підпис)
    SORT_OPTIONS = (
        ("name", "За іменем"),
        ("vision", "За стихією"),
        ("weapon", "За зброєю"),
        ("nation", "За країною"),
    )

    def __init__(self, catalog, storage, images, parser=None, source=None, status=""):
        self.catalog = catalog
        self.storage = storage
        self.images = images
        self.parser = parser or CharacterApiParser()
        self.source = source or JsonFileSource()
        self.search_text = ""
        self.filters = {field: "" for field in FILTER_FIELDS}
        self.sort_by = "name"
        # Остання використана адреса сервера для синхронізації
        self.server_url = DEFAULT_BASE_URL
        # Повідомлення для рядка стану
        self.status = status
        self._listeners = []

    # ---------- Observer ----------

    def subscribe(self, listener):
        self._listeners.append(listener)

    def _changed(self):
        for listener in list(self._listeners):
            listener()

    # ---------- Дані для екрана ----------

    def cards(self):
        # Картки, що відповідають пошуку й фільтрам. Портрет береться лише з кешу:
        # малювання екрана ніколи не звертається до мережі.
        criteria = CatalogFilter(
            text=self.search_text,
            vision=self.filters["vision"],
            weapon=self.filters["weapon"],
            nation=self.filters["nation"],
            sort_by=self.sort_by,
        )
        result = []
        for profile in self.catalog.query(criteria):
            cached = self.images.find(profile.image_url) if profile.image_url else None
            result.append(CardViewModel(
                name=profile.name,
                subtitle=profile.title,
                badges=tuple(v for v in (profile.vision, profile.weapon, profile.nation) if v),
                portrait_path=str(cached) if cached else "",
            ))
        return result

    def filter_options(self, field):
        # Значення для випадного списку фільтра (без пункту "усі")
        return self.catalog.values_of(field)

    @property
    def summary(self):
        return f"Показано {len(self.cards())} з {len(self.catalog)}"

    @property
    def has_unsaved_changes(self):
        return self.catalog.dirty

    # ---------- Дії користувача: пошук, фільтри, сортування ----------

    def set_search(self, text):
        self.search_text = text
        self._changed()

    def set_filter(self, field, value):
        if field not in self.filters:
            raise ValueError("доступні фільтри: " + ", ".join(self.filters))
        self.filters[field] = value
        self._changed()

    def set_sort(self, key):
        if key not in SORT_KEYS:
            raise ValueError("сортувати можна за: " + ", ".join(SORT_KEYS))
        self.sort_by = key
        self._changed()

    # ---------- Дії користувача: дані ----------

    def download_portraits(self):
        items = [(p.name, p.image_url) for p in self.catalog.all()]
        result = download_all(self.images, items)
        self.status = (
            f"Портрети: завантажено {result.downloaded}, із кешу {result.from_cache}, "
            f"помилок {result.failed}, пропущено {result.skipped}, без посилання {result.no_link}"
        )
        self._changed()
        return result

    def import_file(self, path):
        try:
            result = self.parser.parse(self.source.read(path))
        except FileNotFoundError:
            self.status = f"Файл не знайдено: {path}"
        except (OSError, ValueError) as error:
            self.status = f"Не вдалося імпортувати: {getattr(error, 'strerror', None) or error}"
        else:
            added, skipped = self.catalog.merge(result.profiles)
            self._drop_obsolete_filters()
            self.status = (
                f"Імпорт: додано {len(added)}, уже були {len(skipped)}, "
                f"з помилками {len(result.errors)}"
            )
        self._changed()

    def sync(self, base_url=None):
        url = (base_url or self.server_url).strip()
        self.server_url = url
        try:
            report = sync_catalog(self.catalog, url)
        except ApiError as error:
            self.status = f"Не вдалося синхронізувати: {error}"
        else:
            self._drop_obsolete_filters()
            self.status = (
                f"З сервера: додано {len(report.added)}, уже були {report.skipped}, "
                f"помилок {len(report.errors)}"
                + ("; сервер перестав відповідати" if report.stopped else "")
            )
        self._changed()

    def add_character(self, values):
        # Повертає текст помилки або None, якщо персонажа додано
        try:
            profile = CharacterProfile(**values)
            self.catalog.add(profile)
        except ValueError as error:
            self.status = f"Не вдалося додати: {error}"
            self._changed()
            return str(error)
        self._drop_obsolete_filters()
        self.status = f"Додано персонажа «{profile.name}»"
        self._changed()
        return None

    def save(self):
        try:
            self.storage.save(self.catalog.get_all_data())
        except OSError as error:
            self.status = f"Не вдалося зберегти: {error.strerror or error}"
        else:
            self.catalog.mark_saved()
            self.status = f"Збережено персонажів: {len(self.catalog)}"
        self._changed()

    def reload(self):
        try:
            data = self.storage.load()
            if data is None:
                self.status = "Файл каталогу не знайдено, список не змінено"
                self._changed()
                return
            self.catalog.load_from_data(data)
        except (OSError, ValueError) as error:
            self.status = f"Не вдалося оновити: {error}"
        else:
            self._drop_obsolete_filters()
            self.status = f"Каталог оновлено, персонажів: {len(self.catalog)}"
        self._changed()

    def _drop_obsolete_filters(self):
        # Якщо після зміни даних вибраного значення фільтра більше немає в каталозі,
        # скидаємо цей фільтр, щоб список не виглядав порожнім без причини
        for field, value in self.filters.items():
            if value and value not in self.filter_options(field):
                self.filters[field] = ""
