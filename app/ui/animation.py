"""
animation.py — Küçük animasyon motoru (ek paket gerektirmez).

Tkinter'da hazır animasyon sistemi yoktur. Burada widget.after() zamanlayıcısıyla
saniyede ~60 kez çağrılan bir döngü kurulur. Her karede "ne kadar zaman geçti"
ölçülür ve 0..1 arasında bir ilerleme (t) hesaplanır; böylece bilgisayar yavaş
olsa bile animasyon aynı sürede biter (sadece bazı kareler atlanır).

Yumuşatma (easing) fonksiyonları t'yi şekillendirir: ease_out_cubic hızlı başlar
yavaş biter, ease_out_back hedefi biraz geçip geri döner ("yaylanma") vb.

Kullanım:
    tween(widget, 0.4, lambda t: kutu.place(x=int(300 * t)), easing=ease_out_cubic)

Settings > "Animasyonlar: Kapalı" seçildiyse enabled(app) False döner; sayfalar
animasyonu atlayıp son hâli doğrudan çizer.
"""

import math
import time
import tkinter as tk

from app.core import courtesy

FRAME_MS = 16          # ~60 kare/saniye
_held, _last = False, 0.0        # animasyonlar bekletiliyor mu; son animasyon karesinin zamanı


# =====================================================================
# YUMUŞATMA FONKSİYONLARI  (girdi ve çıktı 0..1; ease_out_back biraz taşar)
# =====================================================================
def linear(t):
    return t


def ease_out_cubic(t):
    return 1 - (1 - t) ** 3


def ease_in_cubic(t):
    return t ** 3


def ease_in_out_cubic(t):
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out_back(t, overshoot=1.70158):
    """Hedefi biraz geçip geri döner (yaylanma)."""
    c3 = overshoot + 1
    return 1 + c3 * (t - 1) ** 3 + overshoot * (t - 1) ** 2


def ease_out_elastic(t):
    if t in (0, 1):
        return t
    return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi) / 3) + 1


def clamp01(value):
    return 0.0 if value < 0 else 1.0 if value > 1 else value


def segment(t, start, end):
    """Genel ilerleme t'yi [start, end] aralığına göre yeniden 0..1 yapar.
    Örn. segment(0.5, 0.4, 0.6) = 0.5 → bir animasyonun belli bir bölümünü zamanlamak için."""
    if end <= start:
        return 1.0 if t >= end else 0.0
    return clamp01((t - start) / (end - start))


def lerp(a, b, t):
    return a + (b - a) * t


def trace(points, portion):
    """Çizginin baştan portion (0..1) kadarı: adım adım çizilen yollar için."""
    if portion >= 1:
        return points
    exact = portion * (len(points) - 1)
    whole = int(exact)
    (x1, y1), (x2, y2) = points[whole], points[min(whole + 1, len(points) - 1)]
    return points[:whole + 1] + [(lerp(x1, x2, exact - whole), lerp(y1, y2, exact - whole))]


def mix_color(color_a, color_b, t):
    """İki hex rengi t oranında karıştırır (0 = a, 1 = b)."""
    t = clamp01(t)
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(a, b))


# =====================================================================
# AYAR
# =====================================================================
def enabled(app):
    """Settings > Animasyonlar açık mı? (app: MainWindow)"""
    try:
        return app.data.setting("animations") == "on"
    except AttributeError:
        return True


def wait(began, interval=FRAME_MS):
    """Sonraki kareye kadar beklenecek milisaniye: karenin çizimine giden süre düşülür (yoksa her kare o kadar geç gelir)."""
    return max(1, int(interval - (time.perf_counter() - began) * 1000))


def hold(on):
    """Kamera uçarken bütün animasyonlar bekler: uçuşun altında kalan bölüm görünmez, onu çizmek yalnızca uçuşu yavaşlatır."""
    global _held
    _held = on


def held():
    return _held


def busy():
    """Şu an ekranda bir animasyon oynuyor mu? (Süresiz dönen küçük ışıklar sayılmaz.)"""
    return time.perf_counter() - _last < .1


# =====================================================================
# TWEEN — belirli sürede 0'dan 1'e giden animasyon
# =====================================================================
class Tween:
    """Süre boyunca her karede update(t) çağırır (t: yumuşatılmış 0..1), sonunda done().
    cancel() ile durdurulabilir. Widget yok edilirse sessizce durur."""

    def __init__(self, widget, duration, update, done=None, easing=ease_out_cubic):
        self.widget, self.duration, self.update, self.done, self.easing = widget, max(0.001, duration), update, \
            done, easing
        self.start = time.perf_counter()
        self.job = None
        self.running = True
        self._step()

    def _step(self):
        global _last
        self.job = None
        if not self.running:
            return
        try:
            if not self.widget.winfo_exists():
                self.running = False
                return
            now = _last = time.perf_counter()
            if _held:
                self.job = self.widget.after(20, self._step)
                return
            courtesy.moving()
            raw = clamp01((now - self.start) / self.duration)
            self.update(self.easing(raw))
            if raw >= 1:
                self.running = False
                if self.done:
                    self.done()
                return
            if self.running:                     # update() animasyonu durdurmuş olabilir
                self.job = self.widget.after(wait(now), self._step)
        except tk.TclError:          # Pencere kapanırken: animasyonu bırak
            self.running = False

    def cancel(self, finish=False):
        """Animasyonu durdurur. finish=True ise son kare (t=1) çizilir ve done() çağrılır."""
        if not self.running:
            return
        self.running = False
        if self.job:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
        if finish:
            try:
                self.update(1.0)
                if self.done:
                    self.done()
            except tk.TclError:
                pass


def tween(widget, duration, update, done=None, easing=ease_out_cubic):
    return Tween(widget, duration, update, done, easing)


class Roll:
    """Tekerlekle kaydırılan tuval: her adımda yeni yerine kısa sürede kayar, art arda gelen adımlar birikir."""

    def __init__(self, canvas):
        self.canvas, self.goal, self.motion = canvas, 0.0, None

    def stop(self):
        """Süren kaymayı durdurur; kayıyor muydu?"""
        motion, self.motion = self.motion, None
        if motion is None or not motion.running:
            return False
        motion.cancel()
        return True

    def step(self, share):
        """Görünen yüksekliğin share katı kadar kaydırır (eksi: yukarı). Kaydıracak bir şey yoksa False döndürür."""
        top, bottom = self.canvas.yview()
        if bottom - top >= 1:
            return False
        start = self.goal if self.stop() else top
        self.goal = goal = max(0.0, min(1 - (bottom - top), start + share * (bottom - top)))
        if enabled(self.canvas.winfo_toplevel()):
            self.motion = tween(self.canvas, .13, lambda t: self.canvas.yview_moveto(lerp(top, goal, t)))
        else:
            self.canvas.yview_moveto(goal)
        return True


class Loop:
    """Sürekli tekrar eden animasyon (ör. nabız atan halka). tick(saniye) her karede çağrılır;
    tick False döndürürse döngü durur."""

    def __init__(self, widget, tick, interval_ms=33):
        self.widget, self.tick, self.interval = widget, tick, interval_ms
        self.start = time.perf_counter()
        self.job = None
        self.running = True
        self._step()

    def _step(self):
        self.job = None
        if not self.running:
            return
        try:
            now = time.perf_counter()
            if _held:
                self.job = self.widget.after(50, self._step)
                return
            if not self.widget.winfo_exists() or self.tick(now - self.start) is False:
                self.running = False
                return
            if self.running:                     # tick() döngüyü durdurmuş olabilir
                self.job = self.widget.after(wait(now, self.interval), self._step)
        except tk.TclError:
            self.running = False

    def cancel(self):
        self.running = False
        if self.job:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
