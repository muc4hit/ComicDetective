"""
office.py — Uygulamanın iskeleti: 3B dedektif ofisi.

Menü, üst bar ve kart ızgarası YOKTUR. Pencerenin tamamı bir odadır; her bölüm odadaki bir eşyadır:

    InkCanvas   : Üstündeki herhangi bir şekli tıklanabilir yapan tuval (resim düğmeler, etiketler)
    SceneView   : Zemini bir 3B kare olan tam pencere tuval; bölümler bunun üstüne kurulur
    DryView     : SceneView'in ekransız dublörü; bölümler arka planda buna prova yapar (bkz. warmup.py)
    RoomPage    : Ana ekran. Fareyle sağa sola bakılır, eşyaya tıklanınca oraya gidilir
    Flight      : Kameranın eşyaya uçuşu (hazır kareler; fare eşyanın üstüne gelince açılmaya başlar, bkz. film)
    Finder      : Büyüteç — her yerden karakter, çizgi roman ve olay arama (Ctrl+F)

Kareler assets/ofis klasöründedir; tools/ofis3d ile üretilmiştir. Bir eşyanın ekrandaki yeri, karenin kamerası
bilindiği için 3B köşelerinden hesaplanır (bkz. app/core/art3d.py).
"""

import ctypes
import os
import random
import sys
import threading
import time
import tkinter as tk
from contextlib import contextmanager
from functools import lru_cache

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageTk

from app import config
from app.core import art3d, courtesy, doom_lore, images, print_art
from app.data_structures.queue import Queue
from app.ui import animation, warmup
from app.ui.widgets import BasePage, canvas_font, fitted, measure, ui_scale

if sys.platform == "win32":
    from PIL import ImageWin

    _user32, _gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    _user32.GetDC.argtypes, _user32.GetDC.restype = [ctypes.c_void_p], ctypes.c_void_p
    _user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _gdi32.ExcludeClipRect.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 4
else:
    ImageWin = None

C = config.COLORS
INK, PAPER, YELLOW, RED, WHITE = print_art.INK, print_art.PAPER, print_art.YELLOW, print_art.RED, print_art.WHITE
_scenery = None


def scenery():
    global _scenery
    if _scenery is None:
        _scenery = art3d.Scenery()
    return _scenery


# =====================================================================
# EKRANA RESİM BASMAK
# =====================================================================
# Tk bir resmi ekrana ilk verişte nokta nokta dönüştürür: 1440x880'de ~18 ms. Bu yüzden
#   • değişmeyen küçük resimlerin (düğme, etiket, yazı) Tk karşılığı bir kez yapılır       -> stock_photo
#   • zeminin yalnızca değişen parçası Tk'ye gönderilir                                    -> Floor
#   • hareket sırasında resim Tk'ye uğramadan doğrudan pencereye basılır (~3 ms)           -> Painter
def stock_photo(widget, image):
    """[VERİ YAPISI: DICTIONARY] Ortak (değişmeyen) PIL resminin Tk karşılığı: bir kez yapılır, hep o kullanılır."""
    root = widget._root()
    stock = root.__dict__.setdefault("_photo_stock", {})
    entry = stock.get(id(image))
    if entry is None:
        if len(stock) >= 700:                    # en eskiler bırakılır; ekrandakileri tuval kendisi de tutar (photos)
            for key in list(stock)[:200]:
                del stock[key]
        entry = stock[id(image)] = (image, ImageTk.PhotoImage(image, master=root))
    return entry[1]


class Painter:
    """Resmi Tk'yi beklemeden parçanın penceresine basar (Windows GDI). Yalnızca hareket sürerken kullanılır: tuvaldeki
    öğeler bundan habersizdir, hareket bitince aynı kare bir kez de Tk ile çizilir."""

    available = ImageWin is not None

    def __init__(self, widget):
        self.widget, self.dib, self.place = widget, None, (0, 0, ())

    def show(self, image, x=0, y=0, holes=()):
        """holes: üstünde yazı veya düğme olan, dokunulmayacak dikdörtgenler (parçanın kendi pikselleri)."""
        if not animation.held():                 # (uçuş sırasında hazırlık beklemez: gidilen bölüm tam o sırada hazırlanır)
            courtesy.moving()
        if self.dib is None or self.dib.size != image.size:
            self.dib = ImageWin.Dib("RGB", image.size)
        self.dib.paste(image)
        self.place = (int(x), int(y), [tuple(int(v) for v in hole) for hole in holes])
        self.again()

    def again(self):
        """Son kareyi yeniden basar (pencerenin üstü açılınca)."""
        if self.dib is None or not self.widget.winfo_exists():
            return
        (x, y, holes), (w, h), window = self.place, self.dib.size, self.widget.winfo_id()
        canvas = _user32.GetDC(window)
        try:
            for hole in holes:                   # delikler boyanacak bölgeden çıkarılır ve resim tek seferde basılır
                _gdi32.ExcludeClipRect(canvas, *hole)            # (çevrelerini parça parça basmak ~8 kat yavaştır)
            self.dib.draw(ImageWin.HDC(canvas), (x, y, x + w, y + h))
        finally:
            _user32.ReleaseDC(window, canvas)


class Floor:
    """Bir tuvalin en altındaki resim. Yeni resim ekrandakiyle karşılaştırılır; Tk'ye yalnızca değişen dikdörtgenler gönderilir."""

    def __init__(self, canvas):
        self.canvas, self.photo, self.shown = canvas, None, None      # shown: ekrandaki resim (PIL)

    def show(self, picture):
        old, self.shown = self.shown, picture
        if old is picture:                       # Bölüm aynı hazır resmi verdi: ekrandaki zaten o
            pass
        elif self.photo is None or old is None or old.size != picture.size:
            self.canvas.delete("zemin")
            self.photo = ImageTk.PhotoImage(picture, master=self.canvas)
            self.canvas.create_image(0, 0, anchor="nw", image=self.photo, tags="zemin")
        else:
            boxes = art3d.changes(old, picture)
            if sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in boxes) > .7 * picture.width * picture.height:
                self.photo.paste(picture)
            else:
                for box in boxes:
                    part = ImageTk.PhotoImage(picture.crop(box), master=self.canvas)
                    self.canvas.tk.call(self.photo, "copy", part, "-to", box[0], box[1], "-compositingrule", "set")
        self.canvas.tag_lower("zemin")

    def repaint(self):
        """Tk zemini baştan boyar: üstüne Painter ile basılmış kareden iz kalmaz."""
        self.canvas.itemconfigure("zemin", image=self.photo)


# =====================================================================
# TIKLANABİLİR TUVAL
# =====================================================================
def _wheel_heard(event):
    """Tekerlek döndü: farenin altındaki tuval tekerleği kullanıyorsa ona söylenir (bkz. InkCanvas.on_wheel)."""
    try:
        under = event.widget.winfo_containing(event.x_root, event.y_root)
    except (tk.TclError, KeyError, AttributeError):      # fare, tkinter'ın tanımadığı bir parçanın (ör. açılır liste) üstünde
        return
    if isinstance(under, InkCanvas) and under.wheel:
        under.wheel(event.delta)


class InkCanvas(tk.Canvas):
    """Üstündeki resimlerin ve şekillerin her biri tıklanabilir olan tuval."""

    wheel = None                                 # tekerlek dönünce çağrılacak işlev (bkz. on_wheel)

    def __init__(self, master, **options):
        super().__init__(master, highlightthickness=0, bd=0, **options)
        self.spots, self.hot, self.photos = [], None, {}
        self.bind("<Motion>", self._move, add="+")
        self.bind("<Leave>", lambda _e: self._set_hot(None), add="+")
        self.bind("<Button-1>", self._click, add="+")

    def tk_image(self, image):
        """PIL resminin Tk karşılığı (ortak resimlerde hep aynı nesne)."""
        return stock_photo(self, image) if getattr(image, "shared", False) else ImageTk.PhotoImage(image, master=self)

    def photo(self, name, image):
        """Resmi PhotoImage'a çevirip saklar (saklanmazsa Tk resmi siler)."""
        self.photos[name] = self.tk_image(image)
        return self.photos[name]

    def picture(self, x, y, image, anchor="nw", tags=(), name=None):
        photo = self.photo(name or f"p{len(self.photos)}", image)
        return self.create_image(int(x), int(y), anchor=anchor, image=photo, tags=tags)

    def spot(self, shape, command, hover=None, tag="", right=None):
        """Tıklanabilir alan. shape: (x0, y0, x1, y1) ya da çokgen. Son eklenen en üsttedir."""
        if len(shape) == 4 and not isinstance(shape[0], (tuple, list)):
            x0, y0, x1, y1 = shape
            shape = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        self.spots.append({"shape": shape, "command": command, "hover": hover, "tag": tag, "right": right})
        return self.spots[-1]

    def clear_spots(self, tag=None):
        """Tıklama alanlarını siler (tag verilirse yalnızca o türdekileri)."""
        if self.hot is not None and (tag is None or self.hot["tag"] == tag):
            self.hot = None
            self.configure(cursor="")
        self.spots = [] if tag is None else [s for s in self.spots if s["tag"] != tag]

    def lower_spots(self, tag):
        """Bu türdeki tıklama alanlarını en alta alır: sonradan yerleşen eşyalar, üstlerinde çizili düğmelerin önüne geçmesin."""
        self.spots.sort(key=lambda spot: spot["tag"] != tag)

    def spot_at(self, x, y):
        for spot in reversed(self.spots):
            if art3d.inside(x, y, spot["shape"]):
                return spot
        return None

    def _move(self, event):
        self._set_hot(self.spot_at(event.x, event.y))

    def _set_hot(self, spot):
        if spot is self.hot:
            return
        old, self.hot = self.hot, spot
        self.configure(cursor="hand2" if spot and spot["command"] else "")
        if old and old["hover"] and old in self.spots:
            old["hover"](False)
        if spot and spot["hover"]:
            spot["hover"](True)

    def _click(self, event):
        spot = self.spot_at(event.x, event.y)
        if spot and spot["command"]:
            spot["command"]()

    def on_wheel(self, callback):
        """Fare bu tuvalin üstündeyken tekerlek dönünce callback(yön) çağrılır (Tk tekerleği odaktaki parçaya yollar).
        Bütün programı dinleyen işlevi Tk hiç bırakmaz: tuval başına bir tane bağlansaydı silinen sayfalar bellekte kalır, her
        tekerlek hareketi biraz daha yavaşlardı. Bu yüzden pencerede tek dinleyici vardır; farenin altındaki tuvale haber verir."""
        self.wheel = callback
        root = self._root()
        if not getattr(root, "_canvas_wheel", False):
            root._canvas_wheel = True
            root.bind_all("<MouseWheel>", _wheel_heard, add="+")

    # ---- Resim düğmeler
    def label_button(self, x, y, text, command, kind="red", size=15, anchor="nw", tags=(), tag=""):
        """Eğik kenarlı, harflemeli düğme. (genişlik, yükseklik) döndürür."""
        looks = button_looks(text, kind, size * ui_scale(self))
        w, h = looks[0].size
        x -= {"n": w / 2, "s": w / 2, "c": w / 2, "ne": w, "e": w, "se": w}.get(anchor, 0)
        y -= {"s": h, "sw": h, "se": h, "e": h / 2, "w": h / 2, "c": h / 2}.get(anchor, 0)
        key = f"b{text}{int(x)}{int(y)}"
        photos = [self.photo(key + str(i), look) for i, look in enumerate(looks)]
        item = self.create_image(int(x), int(y), anchor="nw", image=photos[0], tags=tags)
        self.spot((x, y, x + w, y + h), command, lambda on: self.itemconfigure(item, image=photos[1 if on else 0]), tag)
        return w, h

    def clipped(self, x, y, text, width, font, fill, anchor="w", tags=()):
        """Genişliğe sığmazsa "…" ile kısalan tek satır yazı."""
        item = self.create_text(x, y, text=text, font=font, fill=fill, anchor=anchor, tags=tags)
        short = print_art.fit(text, measure(self, font), width)
        if short != text:
            self.itemconfigure(item, text=short)
        return item

    def paragraph(self, x, y, text, width, room, font, fill="#17130F", tags=()):
        """Çok satırlı yazı; room yüksekliğini aşarsa "…" ile kesilir. Kesilecek yer ikili aramayla bulunur."""
        item = self.create_text(x, y, anchor="nw", width=width, text=text, fill=fill, font=font, tags=tags)
        low, high = 0, len(text)                 # text[:low] sığar, text[:high] sığmaz
        if self.bbox(item)[3] - y <= room:
            return item
        while high - low > 1:
            middle = (low + high) // 2
            self.itemconfigure(item, text=text[:middle].rstrip(" .,…") + "…")
            low, high = (middle, high) if self.bbox(item)[3] - y <= room else (low, middle)
        self.itemconfigure(item, text=text[:low].rstrip(" .,…") + "…")
        return item


def button_looks(text, kind, size):
    """Düğmenin iki hâli: [duran, fare üstündeyken]. size: piksel."""
    fills = {"red": (RED, WHITE), "white": (PAPER, INK), "yellow": (YELLOW, INK), "ink": (INK, YELLOW),
             "blue": (print_art.BLUE, WHITE), "green": ((27, 127, 67), WHITE)}
    return [button_image(text, size, *fills[look]) for look in (kind, "yellow" if kind == "ink" else "ink")]


@print_art.shared(400)
def button_image(text, size, fill, color):
    k = 2
    face = print_art.font("harf", size * k)
    pad, lean, line = size * .95 * k, size * .42 * k, max(2, int(size * .14)) * k
    w, h = int(face.getlength(text) + pad * 2 + lean), int(size * 2.1 * k)
    img = Image.new("RGBA", (w, h), INK + (0,))
    draw = ImageDraw.Draw(img)
    draw.polygon([(lean, 0), (w - 1, 0), (w - 1 - lean, h - 1), (0, h - 1)], fill=INK + (255,))
    draw.polygon([(lean + line, line), (w - 1 - line * 1.4, line), (w - 1 - lean - line, h - 1 - line), (line * 1.4, h - 1 - line)],
                 fill=fill + (255,))
    box = draw.textbbox((0, 0), text, font=face)
    draw.text(((w - box[2] - box[0]) / 2, (h - box[3] - box[1]) / 2), text, font=face, fill=color + (255,))
    return img.resize((w // k, h // k), Image.LANCZOS)


@print_art.shared(80)
def hang_tag(text, size, fill=PAPER, hint="", color=INK):
    """İpe asılı karton etiket (RGBA): sol ucu kesik, delikli."""
    k = 2
    face, small = print_art.font("harf", size * k), print_art.font("kalin", size * .72 * k)
    extra = small.getlength(hint) + size * .7 * k if hint else 0
    h = int(size * 1.95 * k)
    cut = h * .42
    w = int(cut + size * 1.1 * k + face.getlength(text) + extra + size * .8 * k)
    img = Image.new("RGBA", (w, h), INK + (0,))
    draw = ImageDraw.Draw(img)
    shape = [(cut, 0), (w - 1, 0), (w - 1, h - 1), (cut, h - 1), (0, h * .70), (0, h * .30)]
    draw.polygon(shape, fill=INK + (255,))
    t = max(2, int(size * .12)) * k
    draw.polygon([(cut + t * .4, t), (w - 1 - t, t), (w - 1 - t, h - 1 - t), (cut + t * .4, h - 1 - t), (t, h * .68), (t, h * .32)],
                 fill=fill + (255,))
    r = size * .20 * k
    draw.ellipse((cut * .62 - r, h / 2 - r, cut * .62 + r, h / 2 + r), fill=INK + (255,))
    box = draw.textbbox((0, 0), text, font=face)
    x = cut + size * .55 * k
    draw.text((x, (h - box[3] - box[1]) / 2), text, font=face, fill=color + (255,))
    if hint:
        b = draw.textbbox((0, 0), hint, font=small)
        draw.text((x + face.getlength(text) + size * .7 * k, (h - b[3] - b[1]) / 2 + k), hint, font=small, fill=print_art.mix(color, fill, .35) + (255,))
    return img.resize((w // k, h // k), Image.LANCZOS)


@print_art.shared(200)
def tab_image(text, size, fill, color=INK):
    """Dosya kulakçığı (RGBA)."""
    k = 2
    face = print_art.font("harf", size * k)
    w, h, r = int(face.getlength(text) + size * 2.6 * k), int(size * 1.95 * k), size * .55 * k
    img = Image.new("RGBA", (w, h), INK + (0,))
    draw = ImageDraw.Draw(img)
    shape = [(0, h), (r * .9, r * .5), (r * 1.7, 0), (w - r * 1.7, 0), (w - r * .9, r * .5), (w, h)]
    draw.polygon(shape, fill=fill + (255,))
    draw.line(shape, fill=INK + (255,), width=max(2, int(size * .12)) * k, joint="curve")
    box = draw.textbbox((0, 0), text, font=face)
    draw.text(((w - box[2] - box[0]) / 2, (h - box[3] - box[1]) / 2 + k), text, font=face, fill=color + (255,))
    return img.resize((w // k, h // k), Image.LANCZOS)


@print_art.shared(60)
def plaque(text, size, sub=""):
    """Pirinç isim levhası (RGBA)."""
    k = 2
    face, small = print_art.font("harf", size * k), print_art.font("kalin", size * .62 * k)
    w = int(max(face.getlength(text), small.getlength(sub)) + size * 2.2 * k)
    h = int(size * (2.0 if not sub else 2.75) * k)
    ramp = Image.linear_gradient("L").resize((w, h))
    img = Image.composite(Image.new("RGB", (w, h), (150, 104, 42)), Image.new("RGB", (w, h), (236, 198, 110)), ramp).convert("RGBA")
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, w - 1, h - 1), outline=(58, 34, 10, 255), width=2 * k)
    draw.rectangle((3 * k, 3 * k, w - 1 - 3 * k, h - 1 - 3 * k), outline=(255, 232, 170, 255), width=k // 2 or 1)
    for x in (size * .5 * k, w - size * .5 * k):
        r = size * .13 * k
        draw.ellipse((x - r, h / 2 - r, x + r, h / 2 + r), fill=(78, 48, 14, 255))
    box = draw.textbbox((0, 0), text, font=face)
    y = (h - box[3] - box[1]) / 2 - (size * .36 * k if sub else 0)
    for dy, color in ((k, (255, 236, 180)), (0, (48, 26, 8))):
        draw.text(((w - box[2] - box[0]) / 2, y + dy), text, font=face, fill=color + (255,))
    if sub:
        draw.text(((w - small.getlength(sub)) / 2, h - size * 1.12 * k), sub, font=small, fill=(60, 34, 10, 255))
    return img.resize((w // k, h // k), Image.LANCZOS)


# =====================================================================
# 3B ZEMİNLİ GÖRÜNÜM
# =====================================================================
class SceneView(InkCanvas):
    """Bir bölümün görünümü: tam pencere tuval, zemini 3B kare.

    draw(view) pencere boyu değişince ve redraw() denince çağrılır; her şeyi baştan çizer. Çizim sırasında
        view.base       : zemin (PIL) — üstüne kâğıt, gölge gibi şeyler bırakılabilir
        view.w, view.h  : pencere boyu (piksel),  view.s : arayüz ölçeği
        view.at(nokta)  : 3B nokta -> piksel
        view.window()   : Tk parçası yerleştirir (parçalar silinmez, yerleri güncellenir)"""

    def __init__(self, master, app, plate, draw, back=None, back_text="Odaya dön"):
        super().__init__(master, bg="#1B1310")
        self.app, self.plate, self.draw = app, plate, draw
        self.back, self.back_text = back, back_text
        self.w = self.h = 0
        self.s, self.base, self._job, self._windows = 1.0, None, None, {}
        self.floor = Floor(self)
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event):
        if (event.width, event.height) == (self.w, self.h) or event.width < 60 or event.height < 60:
            return
        first = not self.w
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        if first:
            self.redraw(event.width, event.height)
        else:
            self._job = self.after(90, self.redraw)

    def settle(self):
        """Bekleyen yeniden çizim varsa hemen yapar."""
        if self._job:
            self.after_cancel(self._job)
            self.redraw()

    def focus_set(self):
        """Klavyeyi alır; ekrandakinin arkasında kurulan bir bölüm ise almaz."""
        if not warmup.building(self.app):
            super().focus_set()

    def redraw(self, width=None, height=None):
        self._job = None
        self.w, self.h = width or self.winfo_width(), height or self.winfo_height()
        if self.w < 60 or self.h < 60:
            self.w = self.h = 0
            return
        self.s = ui_scale(self)
        self.clear_spots()
        self.delete("!parca&&!zemin")            # Tk parçaları silinmez; zeminin yalnızca değişen yerleri yenilenir
        self.photos = {}
        self.base = scenery().plate(self.plate, (self.w, self.h)).copy()
        self.itemconfigure("parca", state="hidden")
        self.draw(self)
        self.show_floor()
        self._draw_back()

    def show_floor(self):
        """Zemini ekrana verir (bkz. Floor)."""
        self.floor.show(self.base)

    def _draw_back(self):
        """Sol üstte asılı "Odaya dön" etiketi (Esc aynı işi yapar)."""
        if not self.back:
            return
        s = self.s
        looks = [hang_tag(self.back_text, 15 * s, hint="Esc"), hang_tag(self.back_text, 15 * s, YELLOW, hint="Esc")]
        photos = [self.photo(f"geri{i}", look) for i, look in enumerate(looks)]
        x, y = int(14 * s), int(12 * s)
        item = self.create_image(x, y, anchor="nw", image=photos[0], tags="geri")
        self.back_size = looks[0].size
        self.spot((x, y, x + looks[0].width, y + looks[0].height), self.back,
                  lambda on: self.itemconfigure(item, image=photos[1 if on else 0]), "geri")

    def raise_back(self):
        self.tag_raise("geri")
        back = [s for s in self.spots if s["tag"] == "geri"]
        self.spots = [s for s in self.spots if s["tag"] != "geri"] + back

    def at(self, point):
        return scenery().project(self.plate, point, (self.w, self.h))

    def surface(self, name):
        return scenery().surface(self.plate, name, (self.w, self.h))

    def window(self, name, widget, x, y, width=None, height=None, anchor="nw"):
        options = {"state": "normal", "anchor": anchor}
        if width:
            options["width"] = max(1, int(width))
        if height:
            options["height"] = max(1, int(height))
        if name in self._windows:
            self.coords(self._windows[name], int(x), int(y))
            self.itemconfigure(self._windows[name], **options)
        else:
            widget = getattr(widget, "_parent_frame", widget)          # CTkScrollableFrame'in dış çerçevesi
            self._windows[name] = self.create_window(int(x), int(y), window=widget, tags="parca", **options)
        return self._windows[name]

    def sheet(self, x, y, w, h, color=PAPER, angle=0.0, pins=0, blur=12, strength=130):
        """Zemine gölgeli bir kâğıt bırakır (yalnızca draw içinde)."""
        s = self.s
        art3d.lay_paper(self.base, (w, h), print_art.rgb(color), x, y, angle, blur * s, strength, (5 * s, 8 * s))
        if pins:
            head = art3d.pin(int(8 * s))
            for i in range(pins):
                px = x + w * ((i + .5) / pins if pins > 1 else .5)
                self.base.paste(head, (int(px - head.width / 2), int(y - head.height * .25)), head)

    # ---- Bölümlerin ortak parçaları (hepsi draw() içinde çağrılır)
    def ink(self, x, y, text, size, kind="govde", color=INK, width=None, lines=1, anchor="l", leading=1.24):
        """Zemine mürekkeple yazı basar: genişliğe göre satırlara böler, fazlasını "…" ile keser. Bittiği y'yi döndürür."""
        face, rows = print_art.font(kind, size * self.s), str(text or "").split("\n")
        if width:
            rows = [row for part in rows for row in (print_art.wrap(part, face, width) or [""])]
        if len(rows) > lines:
            rows = rows[:lines]
            rows[-1] += "…"
        if width:
            rows[-1] = print_art.fit(rows[-1], face.getlength, width)
        draw, step = ImageDraw.Draw(self.base), size * self.s * leading
        for row in rows:
            draw.text((x, y), row, font=face, fill=print_art.rgb(color), anchor={"l": "la", "c": "ma", "r": "ra"}[anchor])
            y += step
        return y

    def link(self, shape, command, tag="", color="#E5332A", right=None):
        """Tıklanabilir alan; fare üstündeyken çevresine kırmızı kalemle çizgi çekilir."""
        if len(shape) == 4 and not isinstance(shape[0], (tuple, list)):
            x0, y0, x1, y1 = shape
            shape = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

        def hover(on):
            self.delete("kalem")
            if on:
                self.create_polygon([v for p in shape for v in p], fill="", outline=color, width=max(2, int(3 * self.s)), tags="kalem")
        return self.spot(shape, command, hover, tag, right)

    def search_slip(self, entry, x, y, width, hint=""):
        """Arama fişi: masaya bırakılmış küçük kâğıt ve içindeki yazı alanı."""
        s = self.s
        self.sheet(x, y, width, 38 * s, WHITE, blur=6)
        icon = images.icon_pil("search", int(17 * s), "#574C3D")
        self.base.paste(icon, (int(x + 11 * s), int(y + 19 * s - icon.height / 2)), icon)
        entry.configure(font=canvas_font(self, 14))
        self.window("ara", entry, x + 36 * s, y + 6 * s, width - 46 * s, 26 * s)
        if hint:
            entry.hint(hint)
        return x + width

    def tab_row(self, names, current, command, x, bottom, size=14, width=None, tag=""):
        """Yan yana kartoteks kulakçıkları; seçili olan sarıdır. Bittiği x'i döndürür. tag: yalnızca bu sırayı silebilmek için."""
        s = self.s
        while size > 9 and width and sum(tab_image(n, size * s, PAPER).width + 3 * s for n in names) > width:
            size -= 1
        for name in names:
            look = tab_image(name, size * s, YELLOW if name == current else PAPER)
            item = self.picture(x, bottom - look.height, look, tags=("ustte", tag) if tag else "ustte", name=f"sekme{name}")
            bright = self.photo(f"sekme{name}*", tab_image(name, size * s, YELLOW if name == current else (255, 232, 150)))
            plain = self.photos[f"sekme{name}"]
            self.spot((x, bottom - look.height, x + look.width, bottom), lambda n=name: command(n),
                      lambda on, i=item, a=bright, b=plain: self.itemconfigure(i, image=a if on else b), tag)
            x += look.width + 3 * s
        return x


class Mute:
    """Tk parçasının sessiz dublörü: her çağrıyı yutar, hiçbir şey yapmaz. get() boş bir yazı alanı gibi davranır."""

    def get(self, *_args):
        return ""

    def current(self):
        return None

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *_args, **_options: None


class DryView(Mute):
    """SceneView'in ekransız dublörü. Bir bölüm yan iş parçacığında buna çizilince ekranda hiçbir şey olmaz; ama harfler,
    kâğıtlar, kapaklar, düğmeler hazırlanıp önbelleklere girer: bölüme tıklanınca asıl çizim hepsini hazır bulur."""

    at, surface, sheet, ink = SceneView.at, SceneView.surface, SceneView.sheet, SceneView.ink
    tab_row, search_slip = SceneView.tab_row, SceneView.search_slip

    def __init__(self, view, size, s):
        self.master, self.plate, self.app = view, view.plate, view.app
        (self.w, self.h), self.s, self.photos = size, s, {}
        self.base = scenery().plate(view.plate, size).copy()

    def __getattribute__(self, name):
        courtesy.give_way()                      # çizim sahneye sürekli başvurur: arayüze yol vermek için uygun anlar
        return super().__getattribute__(name)

    def tk_image(self, image):
        return image

    def photo(self, name, image):
        self.photos[name] = image
        return image

    def picture(self, _x, _y, image, anchor="nw", tags=(), name=None):
        self.photo(name or "adsiz", image)

    def label_button(self, _x, _y, text, _command, kind="red", size=15, anchor="nw", tags=(), tag=""):
        return button_looks(text, kind, size * self.s)[0].size

    def bbox(self, *_items):
        return 0, 0, 1, 1

    def winfo_exists(self):
        return True

    def after(self, _ms, work, *args):
        work(*args)                              # prova beklemez


def stand_in(value, view):
    """Provada bir sayfa değişkeninin yerine geçecek şey: Tk parçalarının dublörü, geri kalan her şeyin kendisi."""
    if hasattr(type(value), "understudy"):       # Tk parçası taşıyan yardımcı nesneler (raf, kartotek, küre) dublörünü kendisi verir
        return value.understudy(view)
    if isinstance(value, tk.Misc):
        return Mute()
    if isinstance(value, list) and value and hasattr(type(value[0]), "understudy"):
        return [item.understudy(view) for item in value]
    return value


def slim_scrollbar(frame, color="#CDBF9F"):
    """CTkScrollableFrame'in kaydırma çubuğunu inceltir; içerik zaten sığıyorsa çubuk kâğıdın rengine bürünüp kaybolur."""
    bar, canvas, back = frame._scrollbar, frame._parent_canvas, C["panel"]
    bar.configure(width=12, fg_color=back, button_color=back, button_hover_color=back)
    shown = [False]

    def moved(first, last):
        bar.set(first, last)
        need = float(first) > 0 or float(last) < 1
        if need != shown[0]:
            shown[0] = need
            bar.configure(button_color=color if need else back, button_hover_color=C["faint"] if need else back)
    canvas.configure(yscrollcommand=moved)


class Slip(tk.Entry):
    """Kâğıdın üstündeki yazı alanı: çerçevesiz, boşken soluk bir ipucu gösterir. get() ipucunu asla döndürmez."""

    def __init__(self, master, on_type=None, bg="#FFFFFF", fg="#17130F"):
        super().__init__(master, relief="flat", bd=0, highlightthickness=0, bg=bg, fg=fg, insertbackground=fg)
        self.fg, self.text, self.showing = fg, "", False
        self.bind("<FocusIn>", lambda _e: self._clear(), add="+")
        self.bind("<FocusOut>", lambda _e: self._show(), add="+")
        if on_type:
            self.bind("<KeyRelease>", lambda _e: on_type(), add="+")

    def hint(self, text):
        if text != self.text:
            self._clear()
            self.text = text
        if self.focus_get() is not self:
            self._show()

    def _show(self):
        if self.text and not self.showing and not super().get():
            self.showing = True
            super().insert(0, self.text)
            self.configure(fg="#8A7C66")

    def _clear(self):
        if self.showing:
            self.showing = False
            super().delete(0, "end")
            self.configure(fg=self.fg)

    def get(self):
        return "" if self.showing else super().get()

    def insert(self, index, text):
        self._clear()
        super().insert(index, text)

    def delete(self, first, last=None):
        self._clear()
        super().delete(first, last)
        if self.focus_get() is not self:
            self._show()


class ScenePage(BasePage):
    """Zemini 3B olan bölüm. Alt sınıf self.list_view / self.detail_view gibi SceneView'ler kurar."""

    PALETTE = "kagit"
    FIRST_VIEW = "view"                          # bölüm açılınca görünen SceneView'in adı

    def prepare(self):
        """Çizimden önce gereken verileri okur. Tk'ye dokunmaz: provada yan iş parçacığında da çağrılır."""

    def double(self, size, s, name=None):
        """Sayfanın provadaki kopyası ve ekransız sahnesi (bkz. DryView). Tk parçalarının yerinde dublörleri durur; kopya
        ne yaparsa yapsın kullanıcının o sırada gördüğü hiçbir şey değişmez. name: provası yapılacak görünümün adı."""
        actor, view = object.__new__(type(self)), getattr(self, name or self.FIRST_VIEW)
        stage = DryView(view, size, s)
        for name, value in dict(vars(self)).items():
            actor.__dict__[name] = value if name in ("app", "data", "master") else stage if value is view else stand_in(value, stage)
        return actor, stage

    def rehearse(self, size, s):
        """[yan iş parçacığı] Bölümün ilk görünümünü ekransız bir kez çizer."""
        actor, stage = self.double(size, s)
        actor.prepare()
        getattr(self, self.FIRST_VIEW).draw.__func__(actor, stage)

    def encore(self):
        """Bölümün ilk görünümü dışındaki uzun hazırlıkları (varsa) arka planda başlatır. Bütün bölümler kurulunca çağrılır."""

    def _size(self):
        """Bölümün penceredeki boyu (daha ekrana gelmediyse: geldiğinde olacağı boy)."""
        return self.app.page_container.winfo_width(), self.app.page_container.winfo_height()

    def settle(self):
        for child in self.winfo_children():
            if isinstance(child, SceneView):
                child.settle()

    def show_view(self, view):
        for child in self.winfo_children():
            if isinstance(child, SceneView) and child is not view:
                child.place_forget()
        if not view.winfo_manager():
            view.place(x=0, y=0, relwidth=1, relheight=1)

    @contextmanager
    def beneath(self, view):
        """Bölümün daha açılmamış bir görünümü, ekrandakinin altında (görünmeden) yerine konur. Blokta çizilenler, görünüm ilk kez
        açıldığında hazırdır (bkz. warmup.behind)."""
        opened = view.winfo_manager()
        with warmup.behind(self.app, self):
            if not opened:
                view.place(x=0, y=0, relwidth=1, relheight=1)
                tk.Misc.lower(view)
            yield
        if not opened:
            view.place_forget()

    def escape(self):
        """Esc: bölümün içinde geri gidilecek yer varsa gider ve True döndürür."""
        return False


# =====================================================================
# ANA EKRAN: ODA
# =====================================================================
# eşya -> (etiket, etiketin eşyaya göre yatay yeri 0..1, dikey yeri 0..1, yazının gittiği yön)
ROOM_TAGS = {
    "investigation": ("Gizem panosu", .50, .02), "data_structures": ("Veri yapıları", .50, .02),
    "library": ("Çizgi romanlar", .46, .05), "collection": ("Koleksiyonum", .50, -.04),
    "events": ("Olay dosyaları", .34, .99), "settings": ("Ayarlar", .50, 1.06), "arcade": ("Oyun salonu", .52, -.03),
    "doom": ("", .42, 1.05), "comicverse": ("Karakterler", .55, 1.10), "relationship_map": ("İlişki küresi", .40, .02),
    "history": ("Okuma günlüğü", .56, 1.30), "dashboard": ("Gece Postası", .46, 1.30), "search": ("Ara", .42, 1.55),
}
ROOM_HINTS = {
    "investigation": "Dosya aç, kanıt iğnele, vaka çöz", "data_structures": "Graph, Dictionary, Stack, Queue canlı gösterim",
    "library": "Yükle, oku, kaldığın yerden devam et", "collection": "Favoriler, okuma listesi, puanlar, notlar",
    "events": "Büyük olaylar, yıllara göre", "settings": "Görünüm, yedekleme, sıfırlama", "arcade": "Üç oyun: kartlar, Ben Kimim?, savunma",
    "doom": "", "comicverse": "Karakter kartotekini çevir", "relationship_map": "Küreyi döndür, iki karakteri bağla",
    "history": "Ne okudun, nerede kaldın", "dashboard": "Bugünün haberleri ve sayılar", "search": "Karakter, çizgi roman veya olay bul (Ctrl+F)",
}


class RoomPage(BasePage):
    """Fareyi sağa sola götürdükçe kamera yana kayar (13 hazır kare); böylece oda gerçekten derin görünür."""

    TITLE, SUBTITLE = "Ofis", ""
    PALETTE = "kagit"
    BANDS = 2                                    # kare Tk'ye iki yatay parça hâlinde verilir: bir kez ~25 ms yerine iki kez ~12 ms
    early = None                                 # program açılırken hazırlanan ilk kare: (boy, Future)

    @classmethod
    def look_ahead(cls, scale):
        """Program açılırken: arayüzün geri kalanı yüklenir ve Tk pencereyi kurarken ortadaki kare ile etiketler yan iş
        parçacığında hazırlanır. Pencerenin boyu burada TAHMİN edilir; tutmazsa (ör. ikinci ekranın ölçeği farklıysa) zararı
        yoktur, oda karesini kendisi hazırlar."""
        try:
            ctk.ScalingTracker.activate_high_dpi_awareness()
            dpi, screen = _user32.GetDpiForSystem() / 96, (_user32.GetSystemMetrics(0), _user32.GetSystemMetrics(1))
        except (NameError, AttributeError, OSError):
            return                               # Windows değil ya da çok eski
        w, h = fitted(*config.WINDOW_SIZE, scale * dpi, dpi, screen)
        size, middle = (round(w * dpi), round(h * dpi)), max(0, scenery().pan_frames - 1) // 2

        def make():
            frame = cls._make_frame(middle, size, Image.LANCZOS)
            cls._tag_looks(size[0], scale * dpi)                 # (hang_tag sonuçları saklar: _make_tags hazır bulur)
            return frame
        cls.early = size, courtesy.pool("ucus", 4).submit(make)

    def __init__(self, master, app):
        super().__init__(master, app)
        self.canvas = InkCanvas(self, bg="#1B1310")
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.size, self.frames, self.photos = (0, 0), {}, {}
        self.shapes, self.lights, self._last_tick = {}, {}, 0.0      # kare -> eşyaların dış hatları; (kare, eşya) -> ışığı açık hâli
        self.pan = self.target = float(max(0, scenery().pan_frames - 1) // 2)
        self.shown, self.hover, self._job, self._token, self._glitch_job, self._soon = None, None, None, 0, None, None
        self.rng = random.Random()
        self.glitch = doom_lore.glitch_text(self.rng)
        self.tags, self.ready = {}, Queue()      # [VERİ YAPISI: QUEUE] iş parçacığının hazırladığı kareler
        self.lock = threading.Lock()             # (kareler iki iş parçacığında birden hazırlanır)
        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<Motion>", self._on_motion, add="+")

    # ---- Kareler
    def _on_configure(self, event):
        if (event.width, event.height) != self.size and event.width > 60:
            if self._job:
                self.after_cancel(self._job)
            if self.size == (0, 0):
                self._prepare(event.width, event.height)
            else:
                self._job = self.after(120, self._prepare, event.width, event.height)

    def _prepare(self, width, height):
        """Ortadaki kare hemen, diğerleri arka planda hazırlanır."""
        self._job = None
        self.size, self.frames, self.photos, self.shown = (width, height), {}, {}, None
        self.shapes, self.lights = {}, {}
        self.canvas.delete("all")
        self._token += 1
        with self.lock:
            self.ready.clear()
        middle, (early, RoomPage.early) = int(round(self.pan)), (RoomPage.early, None)
        made = early[1].result() if early and early[0] == self.size else self._make_frame(middle, self.size, Image.LANCZOS)
        self.frames[middle], self.shapes[middle] = made
        self._make_tags()
        self._show_frame(middle)
        for index in sorted(range(scenery().pan_frames), key=lambda i: abs(i - middle))[1:]:
            courtesy.pool("oda", 2).submit(self._load_frame, self._token, self.size, index)
        self._collect(self._token)

    def _complete(self, index):
        return len(self.photos.get(index, ())) == self.BANDS

    def loading(self):
        """Odanın kareleri hâlâ hazırlanıyor mu? (Daha ekrana hiç gelmediyse hazırlık başlamamıştır.)"""
        return self.size != (0, 0) and (len(self.frames) < scenery().pan_frames or not all(self._complete(index) for index in self.frames))

    def _load_frame(self, token, size, index):
        """[yan iş parçacığı]"""
        if token == self._token:
            made = self._make_frame(index, size)
            with self.lock:
                self.ready.enqueue((token, index, made))

    @staticmethod
    def _make_frame(index, size, resample=Image.BICUBIC):
        """Kare ve o karedeki her eşyanın dış hattı (Tk'ye dokunmaz: yan iş parçacığında da çalışır)."""
        name = f"oda:{index}"
        picture = scenery().load(scenery().path(name), size, resample)
        return picture, {key: art3d.hull([scenery().project(name, p, size) for corners in groups for p in corners])
                         for key, groups in scenery().info["objects"].items()}

    def _collect(self, token):
        """Hazır kareleri kuyruktan alır, her seferinde bir parçasını Tk'ye verir (Tk yalnızca ana iş parçacığında kullanılabilir)."""
        if token != self._token or not self.winfo_exists():
            return
        with self.lock:
            while not self.ready.is_empty():
                made = self.ready.dequeue()
                if made[0] == token:
                    self.frames[made[1]], self.shapes[made[1]] = made[2]
        waiting = [index for index in self.frames if not self._complete(index)]
        if waiting:
            self._band(min(waiting, key=lambda index: abs(index - self.pan)))         # önce kameranın baktığı yere yakın olan
        if self.loading():
            self.after(8, self._collect, token)

    def _band(self, index):
        """Karenin sıradaki yatay parçasını Tk'ye verir. Her parçanın kendi (gizli) öğesi vardır: Tk ekrana hazır hâlini
        böylece atmaz, kare değişimi ~12 ms yerine ~1 ms sürer."""
        done, (w, h) = self.photos.setdefault(index, []), self.size
        y0, y1 = h * len(done) // self.BANDS, h * (len(done) + 1) // self.BANDS
        done.append(ImageTk.PhotoImage(self.frames[index].crop((0, y0, w, y1)), master=self.canvas))
        self.canvas.create_image(0, y0, anchor="nw", image=done[-1], state="hidden", tags=("oda", f"oda{index}"))
        self.canvas.tag_lower(f"oda{index}")

    def _show_frame(self, index):
        if index == self.shown or index not in self.frames:
            return
        while not self._complete(index):
            self._band(index)
        if self.shown is not None:
            self.canvas.itemconfigure(f"oda{self.shown}", state="hidden")
        self.canvas.itemconfigure(f"oda{index}", state="normal")
        self.shown = index
        self._place_objects()

    # ---- Eşyalar ve etiketler
    @staticmethod
    def _tag_looks(width, s):
        """(yazı boyu, {(eşya, fare üstünde mi): etiketin resmi})"""
        size = max(11, min(15, width / 100)) * s
        return size, {(key, hot): hang_tag(text, size * (1.12 if hot else 1), YELLOW if hot else PAPER)
                      for key, (text, _x, _y) in ROOM_TAGS.items() if text for hot in (False, True)}

    def _make_tags(self):
        self.tag_size, looks = self._tag_looks(self.size[0], ui_scale(self))
        self.tags = {name: (ImageTk.PhotoImage(look, master=self.canvas), look.size) for name, look in looks.items()}

    def _place_objects(self):
        """Etiketleri ve tıklama alanlarını eşyaların bu karedeki yerine taşır."""
        canvas = self.canvas
        canvas.spots, self.outlines = [], self.shapes[self.shown]
        for key, points in self.outlines.items():
            spot = canvas.spot(points, lambda k=key: self._open(k), lambda on, k=key: self._hover(k if on else None), key)
            if self.hover == key:
                canvas.hot = spot
            _text, fx, fy = ROOM_TAGS[key]
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            x, y = min(xs) + (max(xs) - min(xs)) * fx, min(ys) + (max(ys) - min(ys)) * fy
            if key == "doom":
                self._place_glitch(x, y)
                continue
            photo, (w, h) = self.tags[(key, self.hover == key)]
            x, y = min(max(x, w / 2 + 6), self.size[0] - w / 2 - 6), min(max(y, h / 2 + 6), self.size[1] - h / 2 - 6)
            if canvas.find_withtag(f"etiket_{key}"):
                canvas.coords(f"etiket_{key}", x, y)
                canvas.itemconfigure(f"etiket_{key}", image=photo)
            else:
                canvas.create_image(x, y, image=photo, tags=("etiket", f"etiket_{key}"))
            canvas.spot((x - w / 2, y - h / 2, x + w / 2, y + h / 2), lambda k=key: self._open(k),
                        lambda on, k=key: self._hover(k if on else None), key)
        self._light_up()

    def _place_glitch(self, x, y):
        """Televizyonun altındaki adı okunmayan yazı (gizli giriş)."""
        canvas = self.canvas
        face = (config.FONT_MONO, -int(self.tag_size * 1.15), "bold")
        if not canvas.find_withtag("bozuk"):
            canvas.create_rectangle(0, 0, 1, 1, fill="#04100A", outline="#1F8A4C", tags=("bozuk", "bozuk_zemin"))
            canvas.create_text(x, y, text=self.glitch, fill="#4BE38D", font=face, tags=("bozuk", "bozuk_yazi"))
        canvas.itemconfigure("bozuk_yazi", font=face)
        canvas.coords("bozuk_yazi", x, y)
        box = canvas.bbox("bozuk_yazi")
        canvas.coords("bozuk_zemin", box[0] - 8, box[1] - 4, box[2] + 8, box[3] + 4)

    def _hover(self, key):
        if key == self.hover:
            return
        old, self.hover = self.hover, key
        if self._soon:
            self.after_cancel(self._soon)
        self._soon = self.after(110, self._foresee) if key else None
        for name in (old, key):
            if name and name != "doom":
                self.canvas.itemconfigure(f"etiket_{name}", image=self.tags[(name, name == key)][0])
        self._light_up()
        self.canvas.delete("ipucu")
        if key and ROOM_HINTS.get(key):
            s, w, h = ui_scale(self), *self.size
            note = self.canvas.picture(w / 2, h - 16 * s, print_art.caption(ROOM_HINTS[key], int(15 * s), fill=YELLOW,
                                       line=max(1, int(2 * s))), anchor="s", tags="ipucu", name="ipucu")
            self.canvas.tag_raise(note)

    def _foresee(self):
        """Fare bir eşyanın üstünde durdu, birazdan tıklanabilir: uçuşun kareleri açılmaya, bölümün provası başlar."""
        self._soon, key = None, self.hover
        if key and self.loading():               # program daha yeni açıldı: önce odanın kendi kareleri
            self._soon = self.after(60, self._foresee)
        elif key and self.app.current_key == "room" and self.app._flight is None and animation.enabled(self.app):
            if Flight.available(key):
                film(key, self.size)
            if self.app.backstage:
                self.app.backstage.hurry(key)

    def _light_up(self):
        """Fare bir eşyanın üstündeyken o eşyanın ışığı açılır."""
        canvas, key = self.canvas, self.hover
        canvas.delete("isik")
        if not key or key not in self.outlines or self.shown not in self.frames:
            return
        if (self.shown, key) not in self.lights:
            if len(self.lights) > 60:
                self.lights.clear()
            self.lights[(self.shown, key)] = self._light(self.outlines[key])
        photo, x, y = self.lights[(self.shown, key)]
        if photo:
            canvas.create_image(x, y, anchor="nw", image=photo, tags="isik")
            canvas.tag_raise("isik", f"oda{self.shown}")

    def _light(self, points):
        """Eşyanın aydınlık hâli: (Tk resmi, x, y). Aynı karede ikinci kez istenince yeniden çizilmez."""
        w, h = self.size
        x0, y0 = max(0, int(min(p[0] for p in points)) - 8), max(0, int(min(p[1] for p in points)) - 8)
        x1, y1 = min(w, int(max(p[0] for p in points)) + 8), min(h, int(max(p[1] for p in points)) + 8)
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None, 0, 0
        part = self.frames[self.shown].crop((x0, y0, x1, y1))
        mask = Image.new("L", part.size, 0)
        ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in points], fill=255)
        part.paste(ImageEnhance.Brightness(part).enhance(1.42), (0, 0), mask.filter(ImageFilter.BoxBlur(5)))
        return ImageTk.PhotoImage(part, master=self.canvas), x0, y0

    # ---- Hareket
    def _on_motion(self, event):
        frames = scenery().pan_frames
        if frames and self.size[0] and animation.enabled(self.app):
            self.target = min(frames - 1.0, max(0.0, event.x / self.size[0] * (frames - 1)))

    def _tick(self):
        """Kamera farenin gösterdiği yere yumuşakça kayar; televizyondaki yazı bozulmaya devam eder."""
        self._glitch_job = None
        if self.app.current_key != "room" or not self.winfo_exists():
            return
        if animation.held():                     # kamera uçuyor: oda uçuşun altında, görünmüyor
            self._glitch_job = self.after(50, self._tick)
            return
        now = time.perf_counter()
        gap, self._last_tick = min(.06, now - self._last_tick), now
        moving = abs(self.target - self.pan) > .04
        if moving:
            self.pan += (self.target - self.pan) * (1 - .8 ** (gap / .027))      # kare hızı ne olursa olsun aynı sürede kayar
            index = int(round(self.pan))
            if self._complete(index):
                self._show_frame(index)
        if now > getattr(self, "_next_glitch", 0) and animation.enabled(self.app) and self.winfo_viewable():
            self._next_glitch = now + self.rng.choice((.07, .09, .12))
            self.glitch = doom_lore.glitch_text(self.rng, ghost_chance=.5) if self.rng.random() < .12 else \
                doom_lore.mutate_text(self.glitch, self.rng, self.rng.randint(1, 3))
            self.canvas.itemconfigure("bozuk_yazi", text=self.glitch, fill=config.DOOM_COLORS["glow"] if self.rng.random() > .1 else "#E5332A")
        self._glitch_job = self.after(12 if moving else 45, self._tick)

    def _open(self, key):
        if key == "search":
            self.app.open_finder()
        elif key == "doom":
            self.app.open_doom()
        else:
            self.app.show_page(key)

    def on_show(self, **_kwargs):
        if self._glitch_job is None:
            self._tick()

    def on_hide(self):
        if self._glitch_job:
            self.after_cancel(self._glitch_job)
            self._glitch_job = None
        self.canvas._set_hot(None)


# =====================================================================
# KAMERA UÇUŞU
# =====================================================================
_films = {}


def film(key, size):
    """Eşyaya uçuşun kareleri: [Future], sonuncusu bölümün boş zemini. [VERİ YAPISI: DICTIONARY] Son uçuşunkiler saklanır:
    fare eşyanın üstüne gelince açılmaya başlarlar, tıklanınca uçuş beklemez; odaya dönerken aynı kareler tersten oynar."""
    name = (key, int(size[0]), int(size[1]))
    if name not in _films:
        for frames in _films.values():
            for frame in frames:
                frame.cancel()                   # vazgeçilen eşya: sırası gelmemiş kareler açılmaz
        _films.clear()
        pool, count = courtesy.pool("ucus", 4), scenery().info["flight"]
        _films[name] = [pool.submit(scenery().flight, key, i, size) for i in range(1, count + 1)] + [pool.submit(scenery().plate, key, size)]
    return _films[name]


class Flight:
    """Odadan eşyaya (veya geri) uçuş: hazır kareler pencerenin üstünde oynatılır. Ardışık iki karenin arasına karışımları
    konur: 12 hazır kareyle saniyede ~60. Uçuş sürerken altındaki her şey bekler (bkz. animation.hold)."""

    STEP = .0185                                 # iki kare arası (saniye)

    def __init__(self, app, key, on_done, reverse=False):
        self.app, self.on_done, self.finished = app, on_done, False
        self.size = (max(60, app.winfo_width()), max(60, app.winfo_height()))
        self.frames = film(key, self.size)       # Son kare: boş panoya / rafa yumuşak geçiş; dönüşte gerekmez
        if reverse:
            self.frames = self.frames[-3::-1]
        self.blends = {}                         # [VERİ YAPISI: DICTIONARY] sıra -> iki karenin karışımı (Future)
        self.last = 2 * len(self.frames) - 2
        self.cover = tk.Frame(app, bg="")        # Zeminsiz çerçeve: Tk üstüne hiçbir şey boyamaz, kareleri Painter basar
        self.painter = Painter(self.cover)
        self.cover.bind("<Expose>", lambda _e: self.painter.again())
        self.index, self.start, self.asked = -1, None, time.perf_counter()
        animation.hold(True)
        self._step()

    @staticmethod
    def available(key):
        return Painter.available and os.path.isfile(os.path.join(art3d.FOLDER, "ucus", f"{key}_01.jpg"))

    @staticmethod
    def _blend(before, after):
        """İki karenin yarı yarıya karışımı. (Image.blend aynı işi Python'u bekleterek yapar, animasyon tekler.)"""
        out = before.copy()
        out.paste(after, (0, 0), _half(out.size))
        return out

    def _picture(self, index):
        """Uçuşun o andaki resmi; hazır değilse None. Çiftler hazır kare, tekler iki karenin karışımıdır."""
        pair = self.frames[index // 2:index // 2 + 1 + index % 2]
        if not all(frame.done() and frame.result() for frame in pair):
            return None
        if index % 2 == 0:
            return pair[0].result()
        if index not in self.blends:
            self.blends[index] = courtesy.pool("ucus", 4).submit(self._blend, *(frame.result() for frame in pair))
        return self.blends[index].result() if self.blends[index].done() else None

    def _step(self):
        if self.finished:
            return
        try:
            now = time.perf_counter()
            if self.start is None and self.frames[0].done():
                self.start = now                 # Süre ilk kare hazır olunca başlar
            due = -1 if self.start is None else min(self.last, int((now - self.start) / self.STEP))
            picture = None
            while due > self.index and picture is None:
                picture = self._picture(due)
                due -= picture is None           # geciken kare atlanır
            if picture is not None:
                if self.index < 0:
                    self.cover.place(x=0, y=0, relwidth=1, relheight=1)
                    tk.Misc.tkraise(self.cover)
                    self.cover.update_idletasks()
                self.painter.show(picture)
                self.blends.pop(due, None)
                self.index = due
                self._picture(min(self.last, due + 1 + due % 2))         # sıradaki karışım şimdiden hazırlanır
            if self.index >= self.last or now - self.asked > 2.5:
                self.finish()
            else:
                self.app.after(3, self._step)
        except tk.TclError:
            self.finished = True
            animation.hold(False)

    def finish(self):
        """Bölümü uçuşun altında kurar, sonra uçuşu kaldırır."""
        if self.finished:
            return
        self.finished = True
        animation.hold(False)
        try:
            self.on_done()
            self.app.update_idletasks()
        finally:
            self.cover.destroy()


@lru_cache(maxsize=1)
def _half(size):
    return Image.new("L", size, 128)


# =====================================================================
# BÜYÜTEÇ: HER YERDEN ARAMA
# =====================================================================
class Finder(InkCanvas):
    """Masadaki büyüteç. [VERİ YAPISI: DICTIONARY] Karakterler CharacterDictionary.search() ile bulunur."""

    ROWS = 8

    def __init__(self, app, on_close):
        self.s = ui_scale(app)
        w, h = int(min(560 * self.s, app.winfo_width() - 40)), int(min(520 * self.s, app.winfo_height() - 40))
        super().__init__(app, width=w, height=h, bg=C["panel"])
        self.app, self.on_close, self.w, self.h, self.rows, self.index = app, on_close, w, h, [], 0
        base = art3d.paper((w, h), PAPER)
        print_art.dots(base, YELLOW, "up", cell=int(12 * self.s), power=2.4, peak=.8)
        title = print_art.lettering("BÜYÜTEÇ", int(34 * self.s), fill=WHITE, plate=RED)
        base.paste(title, (int(16 * self.s), int(8 * self.s)), title)
        ImageDraw.Draw(base).rectangle((0, 0, w - 1, h - 1), outline=INK, width=max(2, int(4 * self.s)))
        self.picture(0, 0, base, name="zemin")
        s = self.s
        self.create_rectangle(22 * s, 66 * s, w - 22 * s, 106 * s, fill="#FFFFFF", outline=C["border"], width=2 * s)
        self.entry = tk.Entry(self, font=canvas_font(self, 17), relief="flat", bd=0, bg="#FFFFFF", fg="#17130F",
                              insertbackground="#17130F", highlightthickness=0)
        self.create_window(34 * s, 86 * s, window=self.entry, anchor="w", width=w - 70 * s)
        self.create_text(w - 22 * s, 30 * s, anchor="e", text="Enter: aç    Esc: kapat", fill="#574C3D", font=canvas_font(self, 12))
        self.entry.bind("<KeyRelease>", self._on_key)
        self.entry.bind("<Return>", lambda _e: self.open(self.index))
        self.entry.bind("<Escape>", lambda _e: self.close())
        self.entry.bind("<Down>", lambda _e: self._select(self.index + 1))
        self.entry.bind("<Up>", lambda _e: self._select(self.index - 1))
        self.place(relx=.5, rely=.46, anchor="center")
        tk.Misc.tkraise(self)
        self.entry.focus_set()
        self.search()

    def _on_key(self, event):
        if event.keysym not in ("Up", "Down", "Return", "Escape"):
            self.search()

    def search(self):
        data, query = self.app.data, self.entry.get().strip()
        rows = []
        if query:
            rows += [("Karakter", c["name"], c.get("real_name") or c.get("universe", ""),
                      lambda i=c["id"]: self.app.show_page("comicverse", character_id=i)) for c in data.search_characters(query, None)[:5]]
            rows += [("Çizgi roman", data.comic_display_title(c), str(c.get("year") or ""),
                      lambda i=c["id"]: self.app.show_page("library", comic_id=i)) for c in data.search_comics(query)[:4]]
            rows += [("Olay", e["title"], data.event_period(e),
                      lambda i=e["id"]: self.app.show_page("events", event_id=i)) for e in data.search_events(query)[:4]]
        self.rows, self.index = rows[:self.ROWS], 0
        self._render(query)

    def _render(self, query):
        s = self.s
        self.delete("sonuc")
        self.clear_spots()
        if not self.rows:
            text = "Aramanla eşleşen bir kayıt yok." if query else "Bir karakterin, çizgi romanın veya olayın adını yaz."
            self.create_text(34 * s, 140 * s, anchor="w", text=text, fill="#574C3D", font=canvas_font(self, 15), tags="sonuc")
            return
        for i, (kind, name, extra, _command) in enumerate(self.rows):
            y = 134 * s + i * 45 * s
            if i == self.index:
                self.create_polygon(22 * s, y - 20 * s, self.w - 14 * s, y - 20 * s, self.w - 26 * s, y + 20 * s, 22 * s, y + 20 * s,
                                    fill="#17130F", tags="sonuc")
            color, soft = ("#FFCE1F", "#EFE4CA") if i == self.index else ("#17130F", "#574C3D")
            self.create_text(34 * s, y, anchor="w", text=kind, fill=soft, font=canvas_font(self, 12), tags="sonuc")
            self.create_text(self.w - 38 * s, y, anchor="e", text=extra[:26], fill=soft, font=canvas_font(self, 12), tags="sonuc")
            self.clipped(118 * s, y, name, self.w - 300 * s, canvas_font(self, 16, "bold"), color, tags="sonuc")
            self.spot((22 * s, y - 20 * s, self.w - 22 * s, y + 20 * s), lambda k=i: self.open(k),
                      lambda on, k=i: on and self.index != k and self.after_idle(self._select, k))

    def _select(self, index):
        if self.rows and self.winfo_exists():
            self.index = index % len(self.rows)
            self._render(self.entry.get().strip())

    def open(self, index):
        if 0 <= index < len(self.rows):
            command = self.rows[index][3]
            self.close()
            command()

    def close(self):
        self.on_close()
        self.destroy()
