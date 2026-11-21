from dataclasses import dataclass
from urllib.parse import urlparse

from infra.image_fetcher import ImageError

# Після стількох невдач поспіль сервер вважається недоступним
MAX_FAILURES_IN_A_ROW = 3


# Підсумок пакетного завантаження портретів
@dataclass(frozen=True)
class BatchResult:
    downloaded: int = 0
    from_cache: int = 0
    failed: int = 0
    skipped: int = 0       # пропущено, бо сервер недоступний
    no_link: int = 0       # у персонажа немає посилання на картинку
    errors: tuple = ()     # пари (позначка, текст помилки)
    dead_hosts: tuple = () # сервери, які перестали відповідати


def download_all(cache, items, max_failures=MAX_FAILURES_IN_A_ROW):
    # Завантажує (або бере з кешу) картинки для пар (позначка, адреса).
    # Спільна логіка для консолі й вікна. Недоступним вважається конкретний сервер:
    # після max_failures невдач поспіль решту його адрес пропускаємо, а інші сервери
    # опрацьовуємо як звичайно.
    downloaded = from_cache = failed = skipped = no_link = 0
    errors, dead_hosts = [], []
    failures_by_host = {}
    for label, url in items:
        if not url:
            no_link += 1
            continue
        host = urlparse(url).netloc
        if failures_by_host.get(host, 0) >= max_failures:
            skipped += 1
            continue
        try:
            result = cache.get(url)
        except ImageError as error:
            failed += 1
            failures_by_host[host] = failures_by_host.get(host, 0) + 1
            errors.append((label, str(error)))
            if failures_by_host[host] == max_failures:
                dead_hosts.append(host)
            continue
        failures_by_host[host] = 0
        if result.from_cache:
            from_cache += 1
        else:
            downloaded += 1
    return BatchResult(downloaded, from_cache, failed, skipped, no_link, tuple(errors), tuple(dead_hosts))
