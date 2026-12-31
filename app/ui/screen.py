"""
screen.py — Atari salonundaki tüplü ekranın parçaları (Oyun Salonu bunları kullanır).

    Choice     : Birkaç seçenekten biri (ör. zorluk). Yalnızca değeri tutar; ekranda ScreenBar gösterir
    ScreenBar  : Ekranın üst satırı: seçenekler ve komutlar — düğme değil, parlayan yazılar
    Manual     : Oyunun kullanma kılavuzu (kaydırılabilen salt okunur yazı)
    floor_grid(), scanlines() : 3B ızgara zemin, ekran çizgileri
"""

import math
import tkinter as tk

from PIL import Image, ImageDraw, ImageFilter

from app import config
from app.core import art3d, print_art
from app.core.text_utils import upper
from app.ui.office import InkCanvas
from app.ui.widgets import canvas_font, measure, ui_scale

C = config.COLORS
NEON = {"pembe": "#FF4F9A", "mavi": "#35C8FF", "sari": "#FFCE1F", "yesil": "#39D98A", "mor": "#8B6CFF"}


class Choice:
    """Birkaç seçenekten biri. set() yalnızca değeri değiştirir; kullanıcı tıklayınca command(değer) da çağrılır."""

    def __init__(self, names, command=None, value=None):
        self.names, self.command = list(names), command
        self.value = value if value is not None else self.names[0]
        self.changed = None                      # ScreenBar kendini yenilemek için buraya bağlanır

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        if self.changed:
            self.changed()

    def pick(self, value):
        self.set(value)
        if self.command:
            self.command(value)


class ScreenBar(InkCanvas):
    """Ekranın üst satırı. items: ("sec", başlık, Choice) ya da ("komut", yazı, işlev, açık mı)."""

    def __init__(self, master, items=(), size=14, align="right", bg=None):
        super().__init__(master, bg=bg or C["panel"], height=int(32 * ui_scale(master)))
        self.items, self.size, self.align = [], size, align
        self.bind("<Configure>", lambda _e: self.redraw())
        self.show(items)

    def show(self, items):
        if items == self.items:
            return
        self.items = list(items)
        for item in items:
            if item[0] == "sec":
                item[2].changed = self.redraw
        self.redraw()

    def _measure(self, size):
        """Her parçanın yeri: [(tür, yazı, x, işlev, seçili/açık)] ve toplam genişlik."""
        s, wide = ui_scale(self), measure(self, canvas_font(self, size, family="title"))
        small = measure(self, canvas_font(self, size - 3, "bold"))
        out, x = [], 0
        for item in self.items:
            if item[0] == "sec":
                if item[1]:
                    out.append(("etiket", upper(item[1]), x, None, False, small(upper(item[1]))))
                    x += out[-1][-1] + 8 * s
                for name in item[2].names:
                    w = wide(upper(name)) + 14 * s
                    out.append(("sec", upper(name), x, lambda c=item[2], n=name: c.pick(n), name == item[2].value, w))
                    x += w + 2 * s
                x += 16 * s
            else:
                w = wide(upper(item[1])) + 20 * s
                out.append(("komut", upper(item[1]), x, item[2], item[3] if len(item) > 3 else True, w))
                x += w + 6 * s
        return out, x

    def redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 40 or not self.items:
            return
        self.delete("all")
        self.clear_spots()
        s, size = ui_scale(self), self.size
        parts, total = self._measure(size)
        while total > w and size > 9:            # Dar ekranda yazılar küçülür, hiçbiri kesilmez
            size -= 1
            parts, total = self._measure(size)
        left = w - total if self.align == "right" else 0
        face, small = canvas_font(self, size, family="title"), canvas_font(self, size - 3, "bold")
        for kind, text, x, command, on, width in parts:
            x += left
            if kind == "etiket":
                self.create_text(x, h / 2, text=text, anchor="w", font=small, fill=C["faint"])
                continue
            box = None
            if kind == "sec":
                fill, color = (NEON["sari"], C["ink"]) if on else (C["panel"], C["muted"])
                box = self.create_rectangle(x, h * .12, x + width, h * .88, fill=fill, width=0)
            else:
                color = NEON["mavi"] if on else C["border"]
                box = self.create_rectangle(x, h * .12, x + width, h * .88, fill=C["panel"], outline=color, width=max(1, int(1.6 * s)))
            item = self.create_text(x + width / 2, h / 2, text=text, font=face, fill=color)
            if kind == "komut" and not on:
                continue

            def hover(inside, i=item, c=color, lit=kind == "sec" and on):
                if not lit:
                    self.itemconfigure(i, fill=NEON["pembe"] if inside else c)
            self.spot((x, 0, x + width, h), command, hover)


class Manual(tk.Frame):
    """Kullanma kılavuzu. parts: ("giris", yazı) / ("kurallar", [yazı]) / ("baslik", yazı, [(ad, açıklama[, renk])])."""

    def __init__(self, master, parts, bg=None):
        bg = bg or C["panel"]
        super().__init__(master, bg=bg, highlightthickness=max(1, int(2 * ui_scale(master))), highlightbackground=NEON["mor"])
        s = ui_scale(self)
        text = tk.Text(self, height=6, width=20, wrap="word", bg=bg, fg=C["text"], relief="flat", bd=0, highlightthickness=0,
                       font=canvas_font(self, 13), cursor="arrow", padx=int(26 * s), pady=int(16 * s), spacing1=int(2 * s),
                       spacing2=int(2 * s), spacing3=int(4 * s), selectbackground=C["maroon"])
        bar = tk.Canvas(self, width=int(10 * s), bg=bg, highlightthickness=0)
        bar.pack(side="right", fill="y", padx=int(4 * s), pady=int(8 * s))
        text.pack(side="left", fill="both", expand=True)

        def moved(first, last):                  # ince kaydırma çizgisi
            bar.delete("all")
            h = bar.winfo_height()
            if float(last) - float(first) < 1:
                bar.create_rectangle(2, float(first) * h, 10 * s, float(last) * h, fill=C["border"], width=0)
        text.configure(yscrollcommand=moved)
        bar.bind("<Configure>", lambda _e: moved(*text.yview()))
        for name in ("<Button-1>", "<B1-Motion>"):
            bar.bind(name, lambda e: text.yview_moveto(max(0, e.y / max(1, bar.winfo_height()) - .1)))
        indent = int(34 * s)
        text.tag_configure("giris", foreground=C["muted"], spacing3=int(10 * s))
        text.tag_configure("kural", lmargin2=indent, spacing3=int(7 * s))
        text.tag_configure("no", foreground=NEON["sari"], font=canvas_font(self, 16, family="title"))
        text.tag_configure("baslik", foreground=NEON["mavi"], font=canvas_font(self, 17, family="title"), spacing1=int(14 * s))
        text.tag_configure("ad", foreground=C["text"], font=canvas_font(self, 13, "bold"))
        text.tag_configure("soluk", foreground=C["muted"], lmargin2=int(14 * s))
        for part in parts:
            if part[0] == "giris":
                text.insert("end", part[1] + "\n", "giris")
            elif part[0] == "kurallar":
                for number, rule in enumerate(part[1], 1):
                    text.insert("end", f"{number:>2} ", ("no", "kural"))
                    text.insert("end", f"  {rule}\n", "kural")
            else:
                text.insert("end", upper(part[1]) + "\n", "baslik")
                for row in part[2]:
                    tags = ("ad", "soluk")
                    if len(row) > 2:
                        text.tag_configure(row[2], foreground=row[2], font=canvas_font(self, 13, "bold"))
                        tags = (row[2], "soluk")
                    text.insert("end", row[0], tags)
                    text.insert("end", f"  —  {row[1]}\n", "soluk")
        text.configure(state="disabled")
        self.text = text

    def set_tail(self, line):
        """En alttaki satır (skor) her gösterimde yenilenir."""
        text = self.text
        text.configure(state="normal")
        ranges = text.tag_ranges("skor")
        if ranges:
            text.delete(ranges[0], ranges[-1])
        text.insert("end", line, ("soluk", "skor"))
        text.configure(state="disabled")


# =====================================================================
# EKRAN ÇİZİMLERİ
# =====================================================================
def screen_rect(view):
    """Tüplü ekranın iç kenarı (piksel): x0, y0, x1, y1."""
    size = (view.w, view.h)
    x0, y0 = art3d.place((.045, .044), size)
    x1, y1 = art3d.place((.955, .956), size)
    m = 8 * view.s
    return max(m, x0), max(m, y0), min(view.w - m, x1), min(view.h - m, y1)


def scanlines(base, rect):
    """Tüplü ekranın yatay çizgileri (zemine, yerinde)."""
    x0, y0, x1, y1 = (int(v) for v in rect)
    part = base.crop((x0, y0, x1, y1))
    mask = Image.new("L", part.size, 0)
    draw = ImageDraw.Draw(mask)
    for y in range(0, part.height, 4):
        draw.line((0, y, part.width, y), fill=46)
    part.paste((0, 0, 0), (0, 0), mask)
    base.paste(part, (x0, y0))


def floor_rows(horizon, bottom, phase, count=13):
    """Ufka giden ızgaranın yatay çizgileri (y). phase 0..1: zemin bize doğru akar."""
    return [horizon + (bottom - horizon) / (1 + (i + 1 - phase) * .62) for i in range(count)]


def floor_grid(base, rect, horizon, color=(139, 108, 255), rows=True, strength=150):
    """Ufka doğru uzanan 3B neon ızgara (zemine, yerinde)."""
    x0, y0, x1, y1 = (int(v) for v in rect)
    w, h, hy = x1 - x0, y1 - y0, horizon - y0
    layer = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(layer)
    for i in range(-16, 17):
        draw.line((w / 2 + i * w * .022, hy, w / 2 + i * w * .16, h), fill=255, width=2)
    if rows:
        for y in floor_rows(hy, h, 0):
            draw.line((0, y, w, y), fill=255, width=2)
    fade = Image.linear_gradient("L").resize((w, max(1, int(h - hy)))).point(lambda v: int(v * strength / 255) + 12)
    mask = Image.new("L", (w, h), 0)
    mask.paste(fade, (0, int(hy)))
    glow = layer.filter(ImageFilter.BoxBlur(3))
    layer = Image.composite(Image.blend(layer, glow, .5), Image.new("L", (w, h), 0), mask)
    # Ufukta yumuşak bir parıltı
    haze = Image.new("L", (w // 8, h // 8), 0)
    ImageDraw.Draw(haze).ellipse((w // 8 * .12, hy / 8 - h // 8 * .05, w // 8 * .88, hy / 8 + h // 8 * .05), fill=120)
    haze = haze.filter(ImageFilter.GaussianBlur(max(2, h / 8 * .05))).resize((w, h), Image.BILINEAR)
    part = base.crop((x0, y0, x1, y1))
    part.paste(print_art.rgb(NEON["pembe"]), (0, 0), haze)
    part.paste(color, (0, 0), layer)
    base.paste(part, (x0, y0))


def block_title(text, size, color, deep=(74, 16, 92), depth=.16):
    """Arkaya doğru derinliği olan 3B neon başlık (RGBA)."""
    face = print_art.lettering(text, size, fill=color, ink=(12, 8, 30), stroke=max(2, size * .05))
    n = max(3, int(size * depth))
    out = Image.new("RGBA", (face.width + n, face.height + n), (0, 0, 0, 0))
    alpha = face.getchannel("A")
    for i in range(n, 0, -1):
        tone = print_art.mix(deep, NEON["pembe"], 1 - i / n)
        out.paste(Image.new("RGBA", face.size, tone + (255,)), (int(i * .55), i), alpha)
    out.alpha_composite(face, (0, 0))
    return out


def heart(cx, cy, r):
    """Kalp çokgeni."""
    return [v for i in range(24) for t in (i * math.pi / 12,)
            for v in (cx + 16 * math.sin(t) ** 3 / 17 * r,
                      cy - (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17 * r)]
