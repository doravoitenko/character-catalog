import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from infra.files import write_atomic
from infra.image_fetcher import ImageError

# Розширення файлу за типом вмісту, який повідомив сервер
EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/svg+xml": "svg",
}
UNKNOWN_EXTENSION = "img"

# Так виглядають імена файлів, які створює кеш (16 символів хешу й розширення).
# За цим шаблоном кеш відрізняє свої файли від чужих, тому очищення нічого стороннього не зачепить.
CACHE_FILE = re.compile(r"^[0-9a-f]{16}\.(png|jpg|gif|webp|svg|img)$")


# Результат запиту до кешу: де лежить файл і звідки він узявся
@dataclass(frozen=True)
class CachedImage:
    path: Path
    from_cache: bool


# Лічильники й розмір кешу
@dataclass(frozen=True)
class CacheStats:
    files: int
    total_bytes: int
    hits: int
    downloads: int
    failures: int


# Дисковий кеш картинок (буферизація). Працює за схемою "прочитай через кеш":
#   1. є файл для цієї адреси - віддаємо його, до сервера не звертаємось;
#   2. немає - завантажуємо, записуємо у файл і віддаємо шлях до нього.
# Ім'я файлу береться з хешу адреси, тому воно завжди безпечне для файлової системи.
# Кеш нічого не знає про персонажів і мережу: адресу він отримує ззовні,
# а завантажує через підключений fetcher.
class ImageCache:

    def __init__(self, directory, fetcher):
        self.directory = Path(directory)
        self.fetcher = fetcher
        # Лічильники роботи в поточному запуску (на диск не зберігаються)
        self.hits = 0
        self.downloads = 0
        self.failures = 0

    @staticmethod
    def key_for(url):
        return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]

    def find(self, url):
        # Повертає шлях до файлу в кеші або None. Порожній файл не рахується
        # (це залишок невдалого запису), тому його буде завантажено заново.
        if not self.directory.is_dir():
            return None
        for path in self.directory.glob(self.key_for(url) + ".*"):
            if CACHE_FILE.match(path.name) and path.is_file() and path.stat().st_size > 0:
                return path
        return None

    def is_cached(self, url):
        return self.find(url) is not None

    def get(self, url, refresh=False):
        # Повертає CachedImage. Кидає ImageError, якщо картинки немає ні в кеші, ні на сервері.
        # refresh=True ігнорує кеш і завантажує заново (картинка на сервері могла змінитись).
        cached = None if refresh else self.find(url)
        if cached is not None:
            self.hits += 1
            return CachedImage(cached, True)
        try:
            image = self.fetcher.fetch(url)
        except ImageError:
            self.failures += 1
            raise
        extension = EXTENSIONS.get(image.content_type.split(";")[0].strip().lower(), UNKNOWN_EXTENSION)
        target = self.directory / f"{self.key_for(url)}.{extension}"
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            write_atomic(target, image.data)
        except OSError as error:
            self.failures += 1
            raise ImageError(f"не вдалося записати файл кешу ({error.strerror or error})")
        # Якщо раніше цей файл мав інший тип (інше розширення), старий прибираємо
        for path in self.directory.glob(self.key_for(url) + ".*"):
            if path != target and CACHE_FILE.match(path.name):
                path.unlink()
        self.downloads += 1
        return CachedImage(target, False)

    def clear(self):
        # Видаляє лише файли кешу, повертає їх кількість
        removed = 0
        for path in self._files():
            path.unlink()
            removed += 1
        return removed

    def stats(self):
        files = self._files()
        return CacheStats(
            files=len(files),
            total_bytes=sum(path.stat().st_size for path in files),
            hits=self.hits,
            downloads=self.downloads,
            failures=self.failures,
        )

    def _files(self):
        if not self.directory.is_dir():
            return []
        return [p for p in self.directory.iterdir() if p.is_file() and CACHE_FILE.match(p.name)]
