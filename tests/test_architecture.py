import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def imported_modules(folder):
    # Повертає пари (файл, модуль) для всіх імпортів у .py-файлах папки
    result = []
    for path in sorted((ROOT / folder).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                result += [(path.name, alias.name) for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                result.append((path.name, node.module))
    return result


def violations(folder, forbidden):
    return [
        f"{folder}/{file} імпортує {module}"
        for file, module in imported_modules(folder)
        if module.split(".")[0] in forbidden
    ]


# Правило багатошарової архітектури: ядро (бізнес-логіка) не залежить від
# інтерфейсу й від шару даних, тому його можна використати і в консолі, і в GUI.
def test_core_does_not_depend_on_cli_or_infra():
    assert violations("core", {"cli", "infra", "gui", "services"}) == []


def test_infra_does_not_depend_on_cli_or_core():
    assert violations("infra", {"cli", "core", "gui", "services"}) == []


def test_architecture_check_really_sees_imports():
    # Захист від пустої перевірки: у cli/ імпорти ядра точно є
    assert any(module.startswith("core") for _, module in imported_modules("cli"))


# ViewModel не має імпортувати жодної бібліотеки вікон: саме тому його можна
# перевірити тестами без екрана (вікно gui/window.py, навпаки, на PyQt будується)
def test_viewmodel_does_not_import_a_gui_toolkit():
    toolkits = {"PyQt6", "PyQt5", "PySide6", "PySide2", "tkinter"}

    found = [module for file, module in imported_modules("gui")
             if file == "viewmodel.py" and module.split(".")[0] in toolkits]

    assert found == []


def test_window_is_the_only_module_that_imports_pyqt():
    modules = {file for file, module in imported_modules("gui") if module.startswith("PyQt6")}

    assert modules == {"window.py"}


# Спільні сценарії (services) стоять над ядром і даними, але під інтерфейсами
def test_services_do_not_depend_on_the_interfaces():
    assert violations("services", {"cli", "gui"}) == []
