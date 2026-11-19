import json

from infra.files import write_atomic


# Шар постійності: читає й записує каталог у JSON-файл.
# Працює зі списком словників і нічого не знає про класи логіки.
class CatalogStorage:

    def __init__(self, filename="catalog.json"):
        self.filename = filename

    def save(self, data_list):
        # Може кинути OSError, якщо файл не можна записати.
        # Запис безпечний: при збої попередня версія файлу лишається цілою.
        text = json.dumps({"characters": data_list}, ensure_ascii=False, indent=4)
        write_atomic(self.filename, text.encode("utf-8"))

    def load(self):
        # Повертає список словників або None, якщо файлу ще немає.
        # Пошкоджений файл дає ValueError, недоступний - OSError.
        try:
            with open(self.filename, "r", encoding="utf-8") as f:
                content = json.load(f)
        except FileNotFoundError:
            return None
        except json.JSONDecodeError:
            raise ValueError("файл не є коректним JSON")
        if not isinstance(content, dict) or not isinstance(content.get("characters"), list):
            raise ValueError("у файлі немає списку characters")
        return content["characters"]
