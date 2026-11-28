import http.client
from dataclasses import dataclass
from urllib.parse import quote

# Після стількох невдач поспіль вважаємо, що сервер перестав відповідати
MAX_FAILURES_IN_A_ROW = 3

# Усе, що може піти не так під час запиту: немає мережі, помилка сервера, не JSON
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException)


# Сервер не віддав навіть список персонажів (або віддав щось неочікуване)
class ApiError(Exception):
    pass


# Що вдалося отримати з сервера
@dataclass(frozen=True)
class FetchResult:
    total: int       # скільки персонажів сервер вказав у списку
    items: tuple     # відповіді сервера по кожному персонажу (розібраний JSON, без обробки)
    errors: tuple    # пари (id, причина) для тих, кого отримати не вдалося
    stopped: bool    # чи зупинилися через кілька невдач поспіль


def fetch_all_characters(client, max_failures=MAX_FAILURES_IN_A_ROW):
    # Бере список id із сервера, а тоді по одному запиту на кожного персонажа.
    # Тут лише мережа: розбором відповідей займається ядро (core/api_parser.py).
    # Одна невдача не зупиняє решту, але після max_failures поспіль ми здаємося,
    # щоб не чекати відповіді від сервера, який не працює.
    try:
        ids = client.get_character_names()
    except NETWORK_ERRORS as error:
        raise ApiError(f"сервер не віддав список персонажів ({error})")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise ApiError("сервер повернув несподіваний список персонажів")
    items, errors = [], []
    in_a_row = 0
    stopped = False
    for character_id in ids:
        try:
            # id кодуємо, щоб він не міг змінити шлях запиту
            items.append(client.get_character(quote(character_id, safe="")))
        except NETWORK_ERRORS as error:
            errors.append((character_id, str(error)))
            in_a_row += 1
            if in_a_row >= max_failures:
                stopped = True
                break
            continue
        in_a_row = 0
    return FetchResult(len(ids), tuple(items), tuple(errors), stopped)
