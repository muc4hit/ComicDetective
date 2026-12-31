"""
Arayüz testlerinin ortak tabanı: ana pencere gerçekten kurulur ama görünmez (saydam, ekranın dışında, görev çubuğunda yok) ve
kullanıcının klavyesini almaz. Geçici bir klasörde çalışır; gerçek verilerinize dokunmaz.
"""

import re
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

from testenv import fresh_db   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from app.core.data_manager import DataManager  # noqa: E402


def hidden_size(window, *_args, **_kwargs):
    window.attributes("-toolwindow", True)
    window.geometry("760x800+-30000+-30000")


# ---- Kullanıcının eli: fare olayları ve tuvaldeki düğmelere tıklama
def mouse(x=0, y=0, **more):
    """Fare olayı: doğrudan çağrılan işleyicilere verilir."""
    return mock.Mock(x=round(x), y=round(y), x_root=round(x), y_root=round(y), **{"delta": 0, "state": 0, "keysym": "", **more})


def tap(view, item):
    """Tuvaldeki öğenin (ya da etiketinin) ortasına tıklar. Üstünde başka bir tıklama alanı varsa kullanıcı gibi ona denk gelir."""
    from app.ui.office import InkCanvas
    x0, y0, x1, y1 = view.bbox(item)
    InkCanvas.spot_at(view, (x0 + x1) / 2, (y0 + y1) / 2)["command"]()


def buttons(view, text):
    """Tuvalde üstünde bu yazı olan düğmeler, kulakçıklar ve tıklanabilir satırlar."""
    button = re.compile(rf"b{re.escape(text)}-?\d+-?\d+|sekme{re.escape(text)}\*?")
    looks = {str(photo) for name, photo in view.photos.items() if button.fullmatch(name)}
    return [item for item in view.find_all() if view.itemcget(item, "state") != "hidden" and
            (view.type(item) == "text" and view.itemcget(item, "text") == text or
             view.type(item) == "image" and view.itemcget(item, "image") in looks)]


def press(view, text, nth=0):
    """Üstünde bu yazı olan düğmeye tıklar."""
    found = buttons(view, text)
    if not found:
        raise AssertionError(f"'{text}' düğmesi yok")
    tap(view, found[nth])


def areas(view, value):
    """Komutu bu değerle çağrılacak tıklama alanları (üstünde ayrı bir öğe olmayan, zemine yazılmış bağlantılar için)."""
    return [spot for spot in view.spots if spot["command"] and value in (getattr(spot["command"], "__defaults__", None) or ())]


def written(view):
    """Tuvaldeki bütün yazılar."""
    return [view.itemcget(item, "text") for item in view.find_all() if view.type(item) == "text"]


class HiddenAppTests(unittest.TestCase):
    """Sınıftaki bütün testler aynı pencereyi kullanır. Arayüzde beklenmeyen bir hata olursa test başarısız sayılır."""

    @classmethod
    def setUpClass(cls):
        fresh_db()
        from app.ui import main_window
        cls.errors = []
        cls.app = main_window.MainWindow(DataManager())
        cls.app.report_callback_exception = lambda *exc: cls.errors.append(exc[1])
        cls.app.tk.createcommand("bgerror", cls.errors.append)       # yok edilmiş bir parçaya kalan "after" işleri de hata sayılır
        cls.app.attributes("-alpha", 0.0)
        cls.app.attributes("-toolwindow", True)
        cls.app.geometry("1440x880+-30000+-30000")
        cls.app.update()

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def setUp(self):
        from app.ui.dialogs import form
        window = form.FormDialog
        for target, name, value in ((form, "size_window", hidden_size), (window, "deiconify", lambda self: self.wm_state("normal")),
                                    (window, "lift", lambda self: None), (window, "grab_set", lambda self: None),
                                    (tk.Misc, "focus_force", lambda self: None)):      # Kullanıcının klavyesi alınmasın
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        self.finish_chore()
        for window in self.dialogs():
            window.destroy()
        self.assertEqual(self.errors, [])

    def dialogs(self):
        from app.ui.dialogs.form import FormDialog
        return [w for w in self.app.winfo_children() if isinstance(w, FormDialog)]

    def settings(self, **values):
        """Ayarları kaydetmeden değiştirir (yalnızca bu pencere için)."""
        self.app.data.user["settings"].update(values)

    def open(self, key, **record):
        """Bölümü uçuşsuz açar ve döndürür."""
        self.settings(animations="off", character_intro="off")
        self.app.show_page(key, **record)
        self.app.update()
        return self.app.pages[key]

    def pump(self, until, seconds=10):
        """Koşul sağlanana kadar arayüz olaylarını işler."""
        end, pause = time.time() + seconds, threading.Event()
        while not (done := until()) and time.time() < end:
            self.app.update()
            pause.wait(.005)                     # (Event.wait: arka plan işleri arayüzü boşta sayar, bkz. courtesy.IDLE)
        self.assertTrue(done)

    def wait(self, seconds):
        """Verilen süre boyunca arayüz olaylarını işler."""
        end = time.time() + seconds
        self.pump(lambda: time.time() >= end, seconds + 5)

    def finish_chore(self):
        self.pump(lambda: self.app.chore is None)
