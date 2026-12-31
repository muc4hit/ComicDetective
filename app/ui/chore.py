"""
chore.py — Uzun dosya işleri (çizgi roman kopyalama, yedek alma, geri yükleme) pencereyi dondurmaz.

    Chore(pencere, "Yedek alınıyor…", iş, bitince)

İş yan iş parçacığında çalışır (Tk'ye dokunmaz). Pencere bu sırada tıklanamaz ve kapatılamaz ama yaşamaya devam eder; iş kısa
sürmezse ortada küçük bir not ve akan bir film şeridi görünür. İş bitince bitince(Future), arayüzün iş parçacığında çağrılır.
"""

import tkinter as tk

from app import config
from app.core import courtesy
from app.ui import animation
from app.ui.widgets import canvas_font, measure, on_paper, ui_scale

C = config.COLORS
LATE = 160                                       # iş bu kadar milisaniyede biterse not hiç görünmez (yanıp sönmesin)


class Chore(tk.Canvas):
    def __init__(self, window, text, work, done):
        """window: ana pencere ya da bir form."""
        super().__init__(window, bg=C["panel"], highlightthickness=0, bd=0, cursor="watch")
        self.window, self.app, self.done = window, getattr(window, "app", window), done
        self.text = text
        self.bindtags((str(self), "all"))        # Esc ve öteki kısayollar bu sırada çalışmasın
        self.before = (window.focus_get(), window.grab_current(), window.protocol("WM_DELETE_WINDOW"))
        window.protocol("WM_DELETE_WINDOW", lambda: None)
        self.place(x=0, y=0, width=1, height=1)
        self.update_idletasks()
        self.focus_set()
        if self.winfo_viewable():
            self.grab_set()
        self.app.chore = self
        self.job = courtesy.pool("uzun-is", 1).submit(work)
        self.after(LATE, self._appear)
        self._watch()

    def _appear(self):
        """İş uzadı: notu göster."""
        self.s = s = ui_scale(self.window)
        with on_paper():
            face = canvas_font(self, 16, family="title")
        self.wide, high = int(measure(self, face)(self.text) + 64 * s), int(84 * s)
        self.configure(highlightthickness=max(2, round(3 * s)), highlightbackground=C["border"], highlightcolor=C["border"])
        self.create_text(self.wide / 2, 27 * s, text=self.text, font=face, fill=C["text"])
        self.create_rectangle(0, 48 * s, self.wide, 76 * s, fill=C["text"], width=0)
        self._film(0)
        self.place(relx=.5, rely=.46, x=0, y=0, anchor="center", width=self.wide, height=high)
        tk.Misc.tkraise(self)
        if animation.enabled(self.app):
            animation.Loop(self, self._film, 16)

    def _film(self, seconds):
        """Notun altında soldan sağa akan film şeridi."""
        s, step = self.s, 26 * self.s
        self.delete("kare")
        x = seconds * 70 * s % step - step
        while x < self.wide:
            self.create_rectangle(x + 3 * s, 53 * s, x + step - 3 * s, 71 * s, fill=C["maroon"], width=0, tags="kare")
            x += step

    def _watch(self):
        if not self.job.done():
            self.after(10, self._watch)
            return
        focus, grab, close = self.before         # klavye, tıklamalar ve kapatma düğmesi eski hâline döner
        self.app.chore = None
        self.grab_release()
        self.window.protocol("WM_DELETE_WINDOW", close)
        if grab is not None and grab.winfo_exists():
            grab.grab_set()
        if focus is not None and focus.winfo_exists():
            focus.focus_set()
        self.destroy()
        self.done(self.job)
