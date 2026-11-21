from infra.image_batch import BatchResult, download_all
from infra.image_cache import ImageCache
from tests.fakes import FakeFetcher

PNG = b"png"


def make(tmp_path, urls_on_server=()):
    fetcher = FakeFetcher({url: (PNG, "image/png") for url in urls_on_server})
    return ImageCache(tmp_path / "cache", fetcher), fetcher


def test_empty_list_gives_zero_result(tmp_path):
    cache, _ = make(tmp_path)

    assert download_all(cache, []) == BatchResult()


def test_downloads_first_then_uses_cache(tmp_path):
    urls = ["http://h1/a.png", "http://h1/b.png"]
    cache, fetcher = make(tmp_path, urls)
    items = [("A", urls[0]), ("B", urls[1])]

    first = download_all(cache, items)
    second = download_all(cache, items)

    assert (first.downloaded, first.from_cache) == (2, 0)
    assert (second.downloaded, second.from_cache) == (0, 2)
    assert len(fetcher.calls) == 2


def test_items_without_link_are_counted_not_requested(tmp_path):
    cache, fetcher = make(tmp_path)

    result = download_all(cache, [("A", ""), ("B", "")])

    assert result.no_link == 2
    assert fetcher.calls == []


def test_failure_is_recorded_with_label_and_reason(tmp_path):
    cache, _ = make(tmp_path)

    result = download_all(cache, [("Amber", "http://h1/a.png")])

    assert result.failed == 1
    assert result.errors == (("Amber", "немає на сервері"),)
    assert result.dead_hosts == ()


def test_dead_host_is_given_up_after_three_failures_in_a_row(tmp_path):
    cache, fetcher = make(tmp_path)
    items = [(str(n), f"http://h1/{n}.png") for n in range(5)]

    result = download_all(cache, items)

    assert (result.failed, result.skipped) == (3, 2)
    assert result.dead_hosts == ("h1",)
    assert len(fetcher.calls) == 3


def test_other_hosts_are_still_processed(tmp_path):
    cache, _ = make(tmp_path, ["http://h2/ok.png"])
    items = [(str(n), f"http://h1/{n}.png") for n in range(4)] + [("OK", "http://h2/ok.png")]

    result = download_all(cache, items)

    assert result.downloaded == 1
    assert result.skipped == 1
    assert result.dead_hosts == ("h1",)


def test_success_resets_the_failure_counter(tmp_path):
    cache, _ = make(tmp_path, ["http://h1/2.png"])
    items = [(str(n), f"http://h1/{n}.png") for n in range(5)]  # неудача, неудача, успіх, неудача, неудача

    result = download_all(cache, items)

    assert (result.downloaded, result.failed, result.skipped) == (1, 4, 0)
    assert result.dead_hosts == ()


def test_custom_failure_limit(tmp_path):
    cache, fetcher = make(tmp_path)
    items = [(str(n), f"http://h1/{n}.png") for n in range(3)]

    result = download_all(cache, items, max_failures=1)

    assert (result.failed, result.skipped) == (1, 2)
    assert len(fetcher.calls) == 1
