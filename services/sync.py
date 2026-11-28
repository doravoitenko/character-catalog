from dataclasses import dataclass

from core.api_parser import CharacterApiParser
from infra.api_sync import ApiError, fetch_all_characters
from infra.webapi import WebApiClient


# Підсумок синхронізації
@dataclass(frozen=True)
class SyncReport:
    total: int        # скільки персонажів вказав сервер
    added: tuple      # нові персонажі (CharacterProfile), додані до каталогу
    skipped: int      # скільки вже були в каталозі
    errors: tuple     # тексти помилок (не вдалося отримати або розібрати)
    stopped: bool     # чи зупинилися через недоступність сервера


# Сценарій "оновити список персонажів із сервера". Його використовують і консоль, і вікно,
# тому він живе окремо від обох. Сам нічого не показує, лише поєднує три шари:
#   infra: отримує відповіді сервера  ->  core: розбирає їх у картки  ->  core: додає в каталог
# Кидає ApiError, якщо сервер недоступний або адреса некоректна.
def sync_catalog(catalog, base_url, client=None):
    base_url = base_url.strip().rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        raise ApiError("адреса сервера має починатися з http:// або https://")
    fetched = fetch_all_characters(client or WebApiClient(base_url))
    # Посилання на картинки будуємо від адреси того самого сервера
    parser = CharacterApiParser(image_base=f"{base_url}/characters")
    parsed = parser.parse(list(fetched.items))
    added, skipped = catalog.merge(parsed.profiles)
    errors = tuple(f"{name}: {reason}" for name, reason in fetched.errors) + tuple(parsed.errors)
    return SyncReport(fetched.total, tuple(added), len(skipped), errors, fetched.stopped)
