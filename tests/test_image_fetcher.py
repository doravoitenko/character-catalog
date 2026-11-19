import contextlib
import http.server
import os
import threading
from unittest.mock import patch

import pytest

import catalog_app
from core.profile import CharacterProfile
from infra.image_fetcher import FetchedImage, HttpImageFetcher, ImageError
from tests.fakes import ScriptedPresenter

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20

ROUTES = {
    "/ok.png": (200, "image/png", PNG),
    "/page.png": (200, "text/html", b"<html>521</html>"),
    "/empty.png": (200, "image/png", b""),
    "/big.png": (200, "image/png", b"x" * 100),
    "/notype": (200, None, PNG),
}


# Справжній (але локальний) HTTP-сервер для тестів: так перевіряється реальний код
# завантаження, а інтернет не потрібен. Усі запити до нього записуються в requests.
@contextlib.contextmanager
def running_server():
    requests = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            status, content_type, body = ROUTES.get(self.path, (404, "text/plain", b"nope"))
            self.send_response(status)
            if content_type:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass  # не засмічуємо вивід тестів

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Запити до локального сервера не мають іти через системний проксі
    with patch.dict(os.environ, {"no_proxy": "127.0.0.1,localhost", "NO_PROXY": "127.0.0.1,localhost"}):
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}", requests
        finally:
            server.shutdown()
            server.server_close()


# ---------- HttpImageFetcher ----------

def test_fetch_returns_bytes_and_content_type():
    with running_server() as (base, _):
        image = HttpImageFetcher().fetch(base + "/ok.png")

    assert image == FetchedImage(PNG, "image/png")


def test_fetch_accepts_response_without_content_type():
    with running_server() as (base, _):
        assert HttpImageFetcher().fetch(base + "/notype").data == PNG


def test_fetch_rejects_html_page():
    with running_server() as (base, _):
        with pytest.raises(ImageError):
            HttpImageFetcher().fetch(base + "/page.png")


def test_fetch_reports_http_error():
    with running_server() as (base, _):
        with pytest.raises(ImageError):
            HttpImageFetcher().fetch(base + "/немає.png")


def test_fetch_rejects_empty_body():
    with running_server() as (base, _):
        with pytest.raises(ImageError):
            HttpImageFetcher().fetch(base + "/empty.png")


def test_fetch_rejects_too_large_file():
    with running_server() as (base, _):
        with pytest.raises(ImageError):
            HttpImageFetcher(max_bytes=10).fetch(base + "/big.png")


def test_fetch_accepts_file_exactly_at_the_limit():
    with running_server() as (base, _):
        assert HttpImageFetcher(max_bytes=100).fetch(base + "/big.png").data == b"x" * 100


def test_fetch_rejects_non_http_addresses_without_touching_network():
    for url in ("file:///etc/passwd", "ftp://example.com/a.png", "javascript:alert(1)", ""):
        with pytest.raises(ImageError):
            HttpImageFetcher().fetch(url)


def test_fetch_reports_unreachable_server():
    with running_server() as (base, _):
        pass  # сервер зупинено: на цій адресі вже ніхто не слухає

    with pytest.raises(ImageError):
        HttpImageFetcher(timeout=1).fetch(base + "/ok.png")


def test_fetch_reports_invalid_address():
    with pytest.raises(ImageError):
        HttpImageFetcher(timeout=1).fetch("http://")


# ---------- Наскрізний тест: команда -> кеш -> HTTP -> файл ----------

def test_portrait_command_asks_server_only_once(tmp_path):
    with running_server() as (base, requests):
        presenter = ScriptedPresenter(["portrait Хтось", "portrait Хтось", "cache"])
        cli = catalog_app.build_cli(presenter, str(tmp_path / "catalog.json"))
        cli.strategy.catalog.add(CharacterProfile("Хтось", image_url=base + "/ok.png"))

        cli.run()

    assert requests == ["/ok.png"]  # два запити користувача, а сервер бачив лише один
    assert "завантажено з сервера" in presenter.output
    assert "уже в кеші" in presenter.output
    assert "із кешу 1, завантажено 1" in presenter.output
    saved = list((tmp_path / "portraits").iterdir())
    assert len(saved) == 1 and saved[0].read_bytes() == PNG
