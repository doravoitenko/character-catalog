import http.client
import json
import urllib.error
import urllib.request

import pytest

from core.api_parser import slugify as parser_slugify
from core.catalog import CharacterCatalog, default_profiles
from infra.api_sync import ApiError, fetch_all_characters
from infra.image_cache import ImageCache
from infra.image_fetcher import HttpImageFetcher
from infra.webapi import DEFAULT_BASE_URL, WebApiClient
from services.sync import sync_catalog
from tests.fakeapi import dead_url, running_api
from tools import fake_api

SAMPLE_IDS = ["amber", "diluc", "hu-tao", "ganyu", "raiden-shogun", "zhongli", "venti", "xiao", "traveler"]


def default_catalog():
    return CharacterCatalog(default_profiles())


def fetch(url, path):
    with urllib.request.urlopen(url + path) as response:
        return response.status, response.headers.get("Content-Type"), response.read()


class FakeClient:
    # Підроблений клієнт: відповіді задаються заздалегідь, помилки теж
    def __init__(self, ids, responses=None, failing=()):
        self.ids, self.responses, self.failing = ids, responses or {}, set(failing)
        self.asked = []

    def get_character_names(self):
        if isinstance(self.ids, Exception):
            raise self.ids
        return self.ids

    def get_character(self, name):
        self.asked.append(name)
        if name in self.failing:
            raise OSError("збій")
        return self.responses.get(name, {"name": name})


# ---------- Імітація сервісу ----------

def test_fake_api_slugify_matches_the_parser():
    for name in ("Hu Tao", "Raiden Shogun", "Аліса", "A  b", "Amber"):
        assert fake_api.slugify(name) == parser_slugify(name)


def test_fake_png_is_a_png_and_depends_on_the_seed():
    first = fake_api.make_png("amber")

    assert first.startswith(b"\x89PNG\r\n\x1a\n")
    assert first == fake_api.make_png("amber")
    assert first != fake_api.make_png("diluc")


def test_fake_api_serves_list_character_and_picture():
    with running_api() as (base, requests):
        status, kind, body = fetch(base, "/characters")
        assert (status, kind) == (200, "application/json")
        assert json.loads(body) == SAMPLE_IDS

        assert json.loads(fetch(base, "/characters/hu-tao")[2])["name"] == "Hu Tao"

        status, kind, body = fetch(base, "/characters/hu-tao/card")
        assert (status, kind) == (200, "image/png")
        assert body.startswith(b"\x89PNG")

    assert requests == ["/characters", "/characters/hu-tao", "/characters/hu-tao/card"]


def test_fake_api_errors():
    with running_api(broken=("amber",)) as (base, _):
        for path, code in (("/characters/amber", 500), ("/characters/unknown", 404),
                           ("/characters/unknown/card", 404), ("/something", 404)):
            try:
                fetch(base, path)
            except urllib.error.HTTPError as error:
                assert error.code == code
            else:
                raise AssertionError(f"очікувалась помилка {code} для {path}")


def test_fake_api_gives_ids_to_odd_items():
    odd = [{"name": "A"}, {"title": "без імені"}]

    with running_api(odd) as (base, _):
        assert json.loads(fetch(base, "/characters")[2]) == ["a", "item-1"]


# ---------- fetch_all_characters ----------

def test_fetch_all_gets_every_character():
    with running_api() as (base, requests):
        result = fetch_all_characters(WebApiClient(base))

    assert result.total == 9
    assert len(result.items) == 9
    assert result.errors == ()
    assert result.stopped is False
    assert len(requests) == 10  # список і по запиту на кожного


def test_fetch_all_dead_server_raises_api_error():
    with pytest.raises(ApiError):
        fetch_all_characters(WebApiClient(dead_url()))


def test_fetch_all_rejects_unexpected_list_format():
    for bad in ({"a": 1}, [1, 2], "рядок", None):
        with pytest.raises(ApiError):
            fetch_all_characters(FakeClient(bad))


def test_fetch_all_list_errors_become_api_error():
    for error in (OSError("x"), ValueError("y"), http.client.IncompleteRead(b"")):
        with pytest.raises(ApiError):
            fetch_all_characters(FakeClient(error))


def test_fetch_all_one_failure_does_not_stop_the_rest():
    with running_api(broken=("hu-tao",)) as (base, _):
        result = fetch_all_characters(WebApiClient(base))

    assert len(result.items) == 8
    assert [name for name, _ in result.errors] == ["hu-tao"]
    assert result.stopped is False


def test_fetch_all_gives_up_after_three_failures_in_a_row():
    with running_api(broken=("amber", "diluc", "hu-tao")) as (base, requests):
        result = fetch_all_characters(WebApiClient(base))

    assert result.stopped is True
    assert len(result.errors) == 3
    assert result.items == ()
    assert len(requests) == 4  # список і лише три спроби


def test_fetch_all_success_resets_the_failure_counter():
    client = FakeClient(["a", "b", "c", "d", "e"], failing=["a", "b", "d", "e"])

    result = fetch_all_characters(client)

    assert result.stopped is False
    assert len(result.items) == 1 and len(result.errors) == 4


def test_fetch_all_custom_failure_limit():
    client = FakeClient(["a", "b", "c"], failing=["a", "b", "c"])

    result = fetch_all_characters(client, max_failures=1)

    assert result.stopped is True and client.asked == ["a"]


def test_fetch_all_encodes_ids_in_requests():
    client = FakeClient(["a b/c", "ok"])

    fetch_all_characters(client)

    assert client.asked == ["a%20b%2Fc", "ok"]


def test_fetch_all_handles_http_exceptions_per_character():
    class Flaky(FakeClient):
        def get_character(self, name):
            raise http.client.IncompleteRead(b"")

    result = fetch_all_characters(Flaky(["a"]))

    assert len(result.errors) == 1


def test_fetch_all_empty_list():
    result = fetch_all_characters(FakeClient([]))

    assert (result.total, result.items, result.errors, result.stopped) == (0, (), (), False)


# ---------- sync_catalog ----------

def test_sync_adds_new_characters_and_skips_existing():
    catalog = default_catalog()
    with running_api() as (base, _):
        report = sync_catalog(catalog, base)

    assert (report.total, len(report.added), report.skipped) == (9, 7, 2)
    assert report.errors == () and report.stopped is False
    assert len(catalog) == 11 and catalog.dirty is True


def test_sync_builds_image_links_from_the_server_address():
    catalog = CharacterCatalog()
    with running_api() as (base, _):
        sync_catalog(catalog, base)

    assert catalog.find("Hu Tao").image_url == f"{base}/characters/hu-tao/card"


def test_sync_twice_adds_nothing_new():
    catalog = default_catalog()
    with running_api() as (base, _):
        sync_catalog(catalog, base)
        report = sync_catalog(catalog, base)

    assert (len(report.added), report.skipped) == (0, 9)


def test_sync_accepts_spaces_and_trailing_slash_in_the_address():
    catalog = CharacterCatalog()
    with running_api() as (base, _):
        report = sync_catalog(catalog, f"  {base}/  ")

    assert len(report.added) == 9
    assert catalog.find("Amber").image_url == f"{base}/characters/amber/card"


def test_sync_rejects_addresses_that_are_not_http():
    for url in ("ftp://x", "localhost:8001", "", "file:///etc/passwd"):
        with pytest.raises(ApiError):
            sync_catalog(CharacterCatalog(), url)


def test_sync_dead_server_raises_and_changes_nothing():
    catalog = default_catalog()

    with pytest.raises(ApiError):
        sync_catalog(catalog, dead_url())

    assert len(catalog) == 4 and catalog.dirty is False


def test_sync_reports_fetch_and_parse_problems_together():
    odd = [{"name": "A"}, {"title": "без імені"}, {"name": "B"}]
    with running_api(odd, broken=("b",)) as (base, _):
        report = sync_catalog(CharacterCatalog(), base)

    assert [p.name for p in report.added] == ["A"]
    assert len(report.errors) == 2
    assert any(e.startswith("b:") for e in report.errors)
    assert any("немає поля name" in e for e in report.errors)


def test_sync_reports_when_the_server_stopped_answering():
    with running_api(broken=("amber", "diluc", "hu-tao")) as (base, _):
        report = sync_catalog(CharacterCatalog(), base)

    assert report.stopped is True and report.added == ()


def test_sync_uses_a_given_client():
    client = FakeClient(["amber"], {"amber": {"name": "Amber", "vision": "Pyro"}})

    report = sync_catalog(CharacterCatalog(), "https://example.com", client)

    assert [p.vision for p in report.added] == ["Pyro"]


def test_default_server_address_is_the_known_service():
    assert DEFAULT_BASE_URL == "https://genshin.jmp.blue"
    assert WebApiClient().base_url == DEFAULT_BASE_URL


# ---------- Увесь шлях: сервер -> каталог -> кеш портретів ----------

def test_synced_characters_portraits_are_downloaded_once(tmp_path):
    catalog = CharacterCatalog()
    cache = ImageCache(tmp_path / "portraits", HttpImageFetcher())
    with running_api() as (base, requests):
        sync_catalog(catalog, base)
        url = catalog.find("Hu Tao").image_url

        first = cache.get(url)
        second = cache.get(url)

    assert (first.from_cache, second.from_cache) == (False, True)
    assert first.path.read_bytes().startswith(b"\x89PNG")
    assert requests.count("/characters/hu-tao/card") == 1
