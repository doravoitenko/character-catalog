from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCursor, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

PORTRAIT_SIZE = 96

# Текст першого пункту кожного фільтра ("нічого не вибрано")
FILTER_TITLES = {"vision": "Усі стихії", "weapon": "Уся зброя", "nation": "Усі країни"}

# Поля форми нового персонажа: (поле моделі, підпис)
FORM_FIELDS = (
    ("name", "Ім'я *"),
    ("title", "Титул"),
    ("vision", "Стихія"),
    ("weapon", "Зброя"),
    ("nation", "Країна"),
    ("image_url", "Посилання на картинку"),
)


# Діалог "Новий персонаж": лише збирає введені значення, перевіряє їх ViewModel
class AddCharacterDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Новий персонаж")
        self.setMinimumWidth(420)
        self.edits = {}
        form = QFormLayout()
        for field, label in FORM_FIELDS:
            edit = QLineEdit()
            self.edits[field] = edit
            form.addRow(label, edit)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def values(self):
        return {field: edit.text() for field, edit in self.edits.items()}


# VIEW з патерну MVVM. Вікно нічого не вирішує саме: воно показує те, що дає
# CatalogViewModel, і передає йому дії користувача. Модель подій - event-driven:
# на кожну подію віджета (текст змінився, натиснуто кнопку) підписано метод.
#
# Структура вікна (дерево віджетів):
#   MainWindow
#   ├── рядок інструментів: поле пошуку, три фільтри, вибір сортування
#   ├── QScrollArea (прокручування) -> контейнер -> картки персонажів
#   │       картка: портрет | ім'я, титул, стихія · зброя · країна
#   ├── рядок кнопок: Завантажити портрети, Імпорт, З сервера, Додати, Оновити, Зберегти
#   └── рядок стану: повідомлення зліва, "Показано N з M" справа
class MainWindow(QMainWindow):

    def __init__(self, view_model):
        super().__init__()
        self.vm = view_model
        self.card_widgets = []
        self.setWindowTitle("Каталог персонажів")
        self.resize(900, 640)
        self._build_ui()
        # Observer: ViewModel сам скаже, коли треба перемалювати екран
        self.vm.subscribe(self.refresh)
        self.refresh()

    # ---------- Побудова вікна ----------

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        bar = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Пошук за іменем, титулом, стихією, зброєю, країною")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.vm.set_search)
        bar.addWidget(self.search_edit, 1)

        self.filter_boxes = {}
        for field in FILTER_TITLES:
            box = QComboBox()
            box.currentIndexChanged.connect(lambda _index, f=field: self._on_filter_changed(f))
            self.filter_boxes[field] = box
            bar.addWidget(box)

        self.sort_box = QComboBox()
        for key, title in self.vm.SORT_OPTIONS:
            self.sort_box.addItem(title, key)
        self.sort_box.currentIndexChanged.connect(self._on_sort_changed)
        bar.addWidget(self.sort_box)
        root.addLayout(bar)

        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.empty_label = QLabel("Нічого не знайдено.")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cards_layout.addWidget(self.empty_label)
        # Картки лежать у власному вертикальному списку, а вільне місце внизу займає
        # "пружина". Без неї кілька карток (або одна) розтягувались би на всю висоту вікна.
        self.cards_box = QVBoxLayout()
        self.cards_layout.addLayout(self.cards_box)
        self.cards_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.cards_container)
        root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        for text, handler in (
            ("Завантажити портрети", self.download_portraits),
            ("Імпорт…", self.import_file),
            ("З сервера…", self.sync_from_server),
            ("Додати персонажа…", self.add_character),
            ("Оновити з файлу", self.reload),
            ("Зберегти", self.vm.save),
        ):
            button = QPushButton(text)
            # Сигнал clicked передає ще й прапорець; нам він не потрібен
            button.clicked.connect(lambda _checked=False, action=handler: action())
            buttons.addWidget(button)
        root.addLayout(buttons)

        self.summary_label = QLabel()
        self.statusBar().addPermanentWidget(self.summary_label)

    # ---------- Перемальовування за станом ViewModel ----------

    def refresh(self):
        self._update_filter_boxes()
        self._rebuild_cards()
        self.summary_label.setText(self.vm.summary)
        self.statusBar().showMessage(self.vm.status)

    def _update_filter_boxes(self):
        for field, box in self.filter_boxes.items():
            wanted = [""] + self.vm.filter_options(field)
            current = [box.itemData(i) for i in range(box.count())]
            box.blockSignals(True)
            if current != wanted:
                box.clear()
                for value in wanted:
                    box.addItem(value or FILTER_TITLES[field], value)
            chosen = self.vm.filters[field]
            box.setCurrentIndex(box.findData(chosen) if chosen else 0)
            box.blockSignals(False)

    def _rebuild_cards(self):
        for widget in self.card_widgets:
            widget.setParent(None)
            widget.deleteLater()
        self.card_widgets = []
        cards = self.vm.cards()
        self.empty_label.setVisible(not cards)
        for card in cards:
            widget = self._make_card(card)
            self.cards_box.addWidget(widget)
            self.card_widgets.append(widget)

    def _make_card(self, card):
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        # Картка не вище, ніж їй потрібно для вмісту
        frame.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        layout = QHBoxLayout(frame)

        frame.portrait = self._make_portrait(card.portrait_path)
        layout.addWidget(frame.portrait)

        text = QVBoxLayout()
        name = QLabel(card.name)
        font = name.font()
        font.setBold(True)
        if font.pointSize() > 0:
            font.setPointSize(font.pointSize() + 4)
        name.setFont(font)
        text.addWidget(name)
        if card.subtitle:
            subtitle = QLabel(card.subtitle)
            subtitle.setStyleSheet("color: gray;")
            text.addWidget(subtitle)
        if card.badges:
            text.addWidget(QLabel("  ·  ".join(card.badges)))
        text.addStretch(1)
        layout.addLayout(text, 1)

        frame.card = card
        return frame

    @staticmethod
    def _make_portrait(path):
        label = QLabel()
        label.setFixedSize(PORTRAIT_SIZE, PORTRAIT_SIZE)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(path) if path else QPixmap()
        if pixmap.isNull():
            # Портрета ще немає в кеші: показуємо сіру заглушку
            label.setText("Немає\nпортрета")
            label.setStyleSheet("background: #d0d0d0; color: #555555; border-radius: 6px;")
        else:
            label.setPixmap(pixmap.scaled(
                PORTRAIT_SIZE, PORTRAIT_SIZE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        return label

    # ---------- Обробники подій ----------

    def _on_filter_changed(self, field):
        self.vm.set_filter(field, self.filter_boxes[field].currentData() or "")

    def _on_sort_changed(self):
        self.vm.set_sort(self.sort_box.currentData())

    def download_portraits(self):
        # Завантаження виконується в цьому ж потоці, тому вікно на мить "замирає"
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            self.vm.download_portraits()
        finally:
            QApplication.restoreOverrideCursor()

    def import_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Імпорт персонажів", "", "JSON (*.json);;Усі файли (*)"
        )
        if path:
            self.vm.import_file(path)

    def _ask_server_url(self):
        # Повертає (адреса, чи натиснуто ОК)
        return QInputDialog.getText(
            self, "Синхронізація з сервером", "Адреса сервера:", text=self.vm.server_url
        )

    def sync_from_server(self):
        url, accepted = self._ask_server_url()
        if not accepted or not url.strip():
            return
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            self.vm.sync(url)
        finally:
            QApplication.restoreOverrideCursor()

    def add_character(self):
        dialog = AddCharacterDialog(self)
        # Поки дані некоректні, показуємо причину й лишаємо форму відкритою
        while dialog.exec():
            error = self.vm.add_character(dialog.values())
            if error is None:
                return
            QMessageBox.warning(self, "Не вдалося додати", error)

    def reload(self):
        if self.vm.has_unsaved_changes and not self._confirm(
            "Незбережені зміни буде втрачено. Продовжити?"
        ):
            return
        self.vm.reload()

    def _confirm(self, text):
        answer = QMessageBox.question(self, "Підтвердження", text)
        return answer == QMessageBox.StandardButton.Yes

    def closeEvent(self, event):
        # Не даємо випадково втратити незбережені зміни
        if not self.vm.has_unsaved_changes:
            event.accept()
            return
        buttons = (
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        answer = QMessageBox.question(
            self, "Незбережені зміни", "Зберегти зміни перед виходом?", buttons
        )
        if answer == QMessageBox.StandardButton.Save:
            self.vm.save()
            if self.vm.has_unsaved_changes:  # зберегти не вдалося
                event.ignore()
                return
            event.accept()
        elif answer == QMessageBox.StandardButton.Discard:
            event.accept()
        else:
            event.ignore()
