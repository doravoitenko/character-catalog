import os
from pathlib import Path


def write_atomic(path, data):
    # Безпечний запис: спершу пишемо у тимчасовий файл поруч, а тоді підміняємо
    # ним справжній одним кроком. Якщо щось піде не так посередині (збій, повний
    # диск), старий файл лишається цілим, а не стає наполовину записаним.
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
