import urllib.request
from dataclasses import dataclass


# Єдина помилка, яку бачить решта програми, коли картинку отримати не вдалося
# (немає мережі, сервер відповів помилкою, це не зображення, файл завеликий...).
class ImageError(Exception):
    pass


# Завантажена картинка: байти й тип вмісту, який повідомив сервер
@dataclass(frozen=True)
class FetchedImage:
    data: bytes
    content_type: str = ""


# Завантажує картинку за адресою. Це єдине місце, де портрети торкаються мережі,
# тому в тестах його легко підмінити (патерн STRATEGY: кеш працює з будь-яким
# об'єктом, який має метод fetch(url), і не знає, що там усередині).
class HttpImageFetcher:

    def __init__(self, timeout=5, max_bytes=5 * 1024 * 1024):
        self.timeout = timeout
        self.max_bytes = max_bytes

    def fetch(self, url):
        # Дозволяємо лише http(s), щоб адреса на кшталт file:// не відкрила локальні файли
        if not url.startswith(("http://", "https://")):
            raise ImageError("підтримуються лише http:// і https:// адреси")
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                content_type = response.headers.get("Content-Type", "") or ""
                if content_type and not content_type.lower().startswith("image/"):
                    raise ImageError("сервер повернув не зображення")
                data = response.read(self.max_bytes + 1)
        except ImageError:
            raise
        except (OSError, ValueError) as error:
            raise ImageError(f"не вдалося завантажити ({error})")
        if not data:
            raise ImageError("сервер повернув порожню відповідь")
        if len(data) > self.max_bytes:
            raise ImageError("файл завеликий")
        return FetchedImage(data, content_type)
