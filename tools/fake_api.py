import hashlib
import http.server
import json
import re
import struct
import sys
import threading
import zlib
from pathlib import Path

# Імітація сервісу з персонажами для демонстрації й тестів, коли справжній сервер недоступний.
# Віддає ті самі адреси, що й справжній:
#   /characters              список id
#   /characters/<id>         JSON одного персонажа
#   /characters/<id>/card    картинка (PNG), різна для кожного персонажа
# Запуск:  python3 tools/fake_api.py [порт]      (порт за замовчуванням 8001)

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "characters_api.json"


def slugify(name):
    # Те саме правило, що й у core/api_parser.py: "Hu Tao" -> "hu-tao"
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def make_png(seed, size=96):
    # Проста кольорова картинка з рамкою; колір залежить від seed (id персонажа)
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    base = tuple(40 + digest[i] % 160 for i in range(3))

    def pixel(x, y):
        if min(x, y) < 4 or max(x, y) > size - 5:
            return (255, 255, 255)
        shade = 30 + (x + y) % 70
        return tuple(min(255, c + shade) for c in base)

    raw = b"".join(
        b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(size)) for y in range(size)
    )

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


def make_server(characters=None, broken=(), host="127.0.0.1", port=0):
    # Створює (але не запускає) HTTP-сервер. characters: список словників як у відповіді API;
    # broken: id, на які сервер відповідатиме помилкою 500. Усі запити записуються в server.requests.
    if characters is None:
        characters = json.loads(SAMPLE.read_text(encoding="utf-8"))
    by_id = {}
    for index, item in enumerate(characters):
        name = item.get("name", "") if isinstance(item, dict) else ""
        by_id[slugify(str(name)) or f"item-{index}"] = item
    requests = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            parts = [p for p in self.path.split("/") if p]
            if parts == ["characters"]:
                self.reply(200, "application/json", json.dumps(list(by_id)).encode("utf-8"))
            elif len(parts) == 2 and parts[0] == "characters" and parts[1] in broken:
                self.reply(500, "text/plain", b"server error")
            elif len(parts) == 2 and parts[0] == "characters" and parts[1] in by_id:
                self.reply(200, "application/json", json.dumps(by_id[parts[1]]).encode("utf-8"))
            elif len(parts) == 3 and parts[0] == "characters" and parts[1] in by_id and parts[2] == "card":
                self.reply(200, "image/png", make_png(parts[1]))
            else:
                self.reply(404, "text/plain", b"not found")

        def reply(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            if server.verbose:
                super().log_message(*args)

    server = http.server.HTTPServer((host, port), Handler)
    server.requests = requests
    server.verbose = False
    return server


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    port = int(args[0]) if args else 8001
    server = make_server(host="127.0.0.1", port=port)
    server.verbose = True
    print(f"Імітація сервісу працює: http://localhost:{port}/characters")
    print(f"У каталозі введіть:  sync http://localhost:{port}")
    print("Щоб зупинити, натисніть Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
