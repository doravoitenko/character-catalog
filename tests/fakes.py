from cli.presenter import Presenter
from infra.display import Displayer
from infra.image_fetcher import FetchedImage, ImageError


# Дисплеєр для тестів: нічого не друкує, а запам'ятовує повідомлення
class RecordingDisplayer(Displayer):

    def __init__(self):
        self.messages = []

    def display(self, message):
        self.messages.append(message)


# Презентер для тестів: замість клавіатури бере заздалегідь задані відповіді.
# Коли відповіді закінчуються, поводиться як кінець вводу (Ctrl+D).
class ScriptedPresenter(Presenter):

    def __init__(self, inputs=()):
        super().__init__(RecordingDisplayer())
        self.inputs = list(inputs)
        self.prompts = []

    def get_input(self, prompt):
        self.prompts.append(prompt)
        if not self.inputs:
            raise EOFError
        return self.inputs.pop(0)

    @property
    def output(self):
        return "\n".join(self.displayer.messages)


# Підроблений завантажувач картинок: віддає заздалегідь задані картинки й запам'ятовує,
# до яких адрес зверталися. Значення в словнику: (байти, тип вмісту) або об'єкт-виняток.
class FakeFetcher:

    def __init__(self, images=None):
        self.images = dict(images or {})
        self.calls = []

    def fetch(self, url):
        self.calls.append(url)
        if url not in self.images:
            raise ImageError("немає на сервері")
        value = self.images[url]
        if isinstance(value, Exception):
            raise value
        data, content_type = value
        return FetchedImage(data, content_type)
