import pytest

from infra.image_cache import CACHE_FILE, ImageCache
from infra.image_fetcher import ImageError
from tests.fakes import FakeFetcher

URL = "https://example.com/characters/amber/card"
PNG = b"\x89PNG\r\n\x1a\n" + b"amber"


def make_cache(tmp_path, images=None):
    fetcher = FakeFetcher({URL: (PNG, "image/png")} if images is None else images)
    return ImageCache(tmp_path / "cache", fetcher), fetcher


# ---------- Основна схема: завантажити один раз, далі брати з диска ----------

def test_first_get_downloads_and_saves_file(tmp_path):
    cache, fetcher = make_cache(tmp_path)

    result = cache.get(URL)

    assert result.from_cache is False
    assert result.path.read_bytes() == PNG
    assert result.path.parent == tmp_path / "cache"
    assert result.path.suffix == ".png"
    assert CACHE_FILE.match(result.path.name)
    assert fetcher.calls == [URL]


def test_second_get_comes_from_cache_without_network(tmp_path):
    cache, fetcher = make_cache(tmp_path)
    first = cache.get(URL)

    second = cache.get(URL)

    assert second.from_cache is True
    assert second.path == first.path
    assert fetcher.calls == [URL]  # сервер запитано лише один раз


def test_cache_survives_restart(tmp_path):
    make_cache(tmp_path)[0].get(URL)

    new_cache, new_fetcher = make_cache(tmp_path, images={})  # "новий запуск", сервера вже немає
    result = new_cache.get(URL)

    assert result.from_cache is True
    assert new_fetcher.calls == []


def test_get_creates_missing_folder(tmp_path):
    cache, _ = make_cache(tmp_path)
    assert not (tmp_path / "cache").exists()

    cache.get(URL)

    assert (tmp_path / "cache").is_dir()


def test_different_urls_get_different_files(tmp_path):
    other = "https://example.com/characters/diluc/card"
    cache, _ = make_cache(tmp_path, {URL: (PNG, "image/png"), other: (b"diluc", "image/png")})

    assert cache.get(URL).path != cache.get(other).path
    assert cache.get(other).path.read_bytes() == b"diluc"


def test_key_is_stable_and_safe():
    key = ImageCache.key_for("https://example.com/a?x=1&y=../../etc")

    assert key == ImageCache.key_for("https://example.com/a?x=1&y=../../etc")
    assert len(key) == 16 and all(c in "0123456789abcdef" for c in key)


def test_unicode_url_is_supported(tmp_path):
    url = "http://example.com/портрет/Аліса.png"
    cache, _ = make_cache(tmp_path, {url: (PNG, "image/png")})

    assert cache.get(url).path.read_bytes() == PNG


# ---------- Розширення файлу ----------

def test_extension_follows_content_type(tmp_path):
    cases = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "image/svg+xml": ".svg",
        "image/png; charset=binary": ".png",
        "IMAGE/PNG": ".png",
        "image/x-icon": ".img",
        "": ".img",
    }
    for content_type, extension in cases.items():
        cache, _ = make_cache(tmp_path / extension.strip(".") / str(len(content_type)),
                              {URL: (PNG, content_type)})
        assert cache.get(URL).path.suffix == extension


# ---------- find / is_cached ----------

def test_is_cached_before_and_after(tmp_path):
    cache, _ = make_cache(tmp_path)
    assert cache.is_cached(URL) is False
    assert cache.find(URL) is None

    cache.get(URL)

    assert cache.is_cached(URL) is True
    assert cache.find(URL).read_bytes() == PNG


def test_empty_cache_file_is_ignored_and_downloaded_again(tmp_path):
    cache, fetcher = make_cache(tmp_path)
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / f"{ImageCache.key_for(URL)}.png").write_bytes(b"")

    result = cache.get(URL)

    assert result.from_cache is False
    assert result.path.read_bytes() == PNG
    assert fetcher.calls == [URL]


def test_foreign_file_with_similar_name_is_ignored(tmp_path):
    cache, _ = make_cache(tmp_path)
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / f"{ImageCache.key_for(URL)}.txt").write_text("чужий", encoding="utf-8")

    assert cache.find(URL) is None


# ---------- Помилки ----------

def test_download_failure_raises_and_stores_nothing(tmp_path):
    cache, _ = make_cache(tmp_path, images={})

    with pytest.raises(ImageError):
        cache.get(URL)

    assert cache.is_cached(URL) is False
    assert cache.stats().files == 0
    assert cache.failures == 1


def test_failure_is_not_cached_next_try_asks_server_again(tmp_path):
    fetcher = FakeFetcher({URL: ImageError("тимчасова помилка")})
    cache = ImageCache(tmp_path / "cache", fetcher)
    with pytest.raises(ImageError):
        cache.get(URL)

    fetcher.images[URL] = (PNG, "image/png")

    assert cache.get(URL).from_cache is False
    assert fetcher.calls == [URL, URL]


def test_unwritable_cache_folder_is_reported_as_image_error(tmp_path):
    (tmp_path / "cache").write_text("це файл, а не папка", encoding="utf-8")
    cache, _ = make_cache(tmp_path)

    with pytest.raises(ImageError):
        cache.get(URL)

    assert cache.failures == 1


# ---------- refresh ----------

def test_refresh_downloads_again_and_replaces_file(tmp_path):
    cache, fetcher = make_cache(tmp_path)
    cache.get(URL)
    fetcher.images[URL] = (b"updated", "image/png")

    result = cache.get(URL, refresh=True)

    assert result.from_cache is False
    assert result.path.read_bytes() == b"updated"
    assert fetcher.calls == [URL, URL]
    assert cache.downloads == 2


def test_refresh_with_other_type_leaves_only_new_file(tmp_path):
    cache, fetcher = make_cache(tmp_path)
    cache.get(URL)
    fetcher.images[URL] = (b"jpeg-data", "image/jpeg")

    cache.get(URL, refresh=True)

    assert sorted(p.suffix for p in (tmp_path / "cache").iterdir()) == [".jpg"]


def test_failed_refresh_keeps_old_file(tmp_path):
    cache, fetcher = make_cache(tmp_path)
    old = cache.get(URL).path
    fetcher.images[URL] = ImageError("сервер впав")

    with pytest.raises(ImageError):
        cache.get(URL, refresh=True)

    assert old.read_bytes() == PNG


# ---------- clear і stats ----------

def test_clear_removes_only_cache_files(tmp_path):
    other = "https://example.com/b"
    cache, _ = make_cache(tmp_path, {URL: (PNG, "image/png"), other: (b"b", "image/png")})
    cache.get(URL)
    cache.get(other)
    (tmp_path / "cache" / "notes.txt").write_text("мої нотатки", encoding="utf-8")

    removed = cache.clear()

    assert removed == 2
    assert [p.name for p in (tmp_path / "cache").iterdir()] == ["notes.txt"]
    assert cache.is_cached(URL) is False


def test_clear_when_folder_does_not_exist(tmp_path):
    assert make_cache(tmp_path)[0].clear() == 0


def test_stats_count_files_bytes_and_requests(tmp_path):
    cache, _ = make_cache(tmp_path)
    cache.get(URL)
    cache.get(URL)
    cache.get(URL)

    stats = cache.stats()

    assert stats.files == 1
    assert stats.total_bytes == len(PNG)
    assert stats.hits == 2
    assert stats.downloads == 1
    assert stats.failures == 0


def test_stats_when_folder_does_not_exist(tmp_path):
    stats = make_cache(tmp_path)[0].stats()

    assert (stats.files, stats.total_bytes) == (0, 0)
