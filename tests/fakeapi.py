import contextlib
import os
import threading
from unittest.mock import patch

from tools.fake_api import make_server


# Запускає імітацію сервісу з персонажами на вільному порту й віддає її адресу та список
# запитів, які до неї надходили. Запити до локального сервера не йдуть через системний проксі.
@contextlib.contextmanager
def running_api(characters=None, broken=()):
    server = make_server(characters, broken)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with patch.dict(os.environ, {"no_proxy": "127.0.0.1,localhost", "NO_PROXY": "127.0.0.1,localhost"}):
        try:
            yield f"http://127.0.0.1:{server.server_address[1]}", server.requests
        finally:
            server.shutdown()
            server.server_close()


def dead_url():
    # Адреса, на якій уже ніхто не слухає
    with running_api() as (base, _):
        pass
    return base
