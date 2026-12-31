"""
chalk.py — Kara tahtaya tebeşirle çizim (Pillow).

Chalk bir çizim katmanıdır: çizgi, kutu, daire, ok ve yazı alır; commit() ile tozlu tebeşir dokusu verilip
zemine aktarılır. Çizgiler elle çizilmiş gibi hafifçe titrer; titreme hep aynıdır (aynı çizim tekrar
çizilince kıpırdamaz).

İki resim tutulur: biri neyin nerede olduğunu (maske), diğeri rengini söyler. Doku yalnızca maskeye uygulanır.
"""

import math
import random
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app.core import print_art

WHITE, YELLOW, PINK, BLUE, GREEN, DIM = (244, 242, 228), (250, 214, 92), (246, 160, 178), (150, 208, 236), (150, 222, 160), (150, 172, 156)
SIGNS = str.maketrans({"→": "»", "∩": "&", "−": "-", "›": ">", "²": "2"})      # el yazısı yazı tipinde olmayan işaretler


@lru_cache(maxsize=6)
def _dust(w, h):
    """Tebeşir dokusu: tahtanın pürüzüne takılan toz."""
    noise = Image.effect_noise((w // 2 + 1, h // 2 + 1), 70).resize((w, h), Image.BILINEAR)
    return noise.point(lambda v: max(120, min(255, 205 + (v - 128))))


class Chalk:
    def __init__(self, size, scale=1.0, seed=1):
        self.w, self.h, self.s, self.seed, self.count = max(2, int(size[0])), max(2, int(size[1])), scale, seed, 0
        self.mask, self.color = Image.new("L", (self.w, self.h), 0), Image.new("RGB", (self.w, self.h), WHITE)
        self.pen, self.paint = ImageDraw.Draw(self.mask), ImageDraw.Draw(self.color)

    def _wobble(self, points, amount):
        """Uzun çizgileri böler ve hafifçe titretir."""
        self.count += 1
        rng, out = random.Random(self.seed * 1000 + self.count), []
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / (26 * self.s)))
            for i in range(n):
                out.append((x0 + (x1 - x0) * i / n + rng.uniform(-amount, amount), y0 + (y1 - y0) * i / n + rng.uniform(-amount, amount)))
        return out + [points[-1]]

    def line(self, points, color=WHITE, width=2.4, alpha=235, shake=.8):
        points, width = self._wobble(points, shake * self.s), max(1, int(width * self.s))
        self.pen.line(points, fill=alpha, width=width, joint="curve")
        self.paint.line(points, fill=color, width=width + 1, joint="curve")

    def rect(self, x0, y0, x1, y1, color=WHITE, width=2.4, fill=0):
        if fill:
            self.pen.rectangle((x0, y0, x1, y1), fill=fill)
            self.paint.rectangle((x0, y0, x1, y1), fill=color)
        self.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], color, width)

    def circle(self, x, y, r, color=WHITE, width=2.4, fill=0):
        box = (x - r, y - r, x + r, y + r)
        self.pen.ellipse(box, fill=fill, outline=235, width=max(1, int(width * self.s)))
        self.paint.ellipse((x - r - 1, y - r - 1, x + r + 1, y + r + 1), fill=color)

    def arrow(self, x0, y0, x1, y1, color=WHITE, width=2.4, head=9):
        self.line([(x0, y0), (x1, y1)], color, width)
        a, n = math.atan2(y1 - y0, x1 - x0), head * self.s
        for turn in (2.6, -2.6):
            self.line([(x1, y1), (x1 + n * math.cos(a + turn), y1 + n * math.sin(a + turn))], color, width)

    def text(self, x, y, text, size=16, color=WHITE, anchor="la", kind="balon", width=None):
        """Tek satır; width verilirse sığmayan yazı "…" ile kesilir. Yazının genişliğini döndürür."""
        face = print_art.font(kind, size * self.s)
        text = str(text).translate(SIGNS)
        if width:
            text = print_art.fit(text, face.getlength, width)
        box = self.pen.textbbox((x, y), text, font=face, anchor=anchor)
        self.paint.rectangle(box, fill=color)                     # renk kutu kadar sürülür, biçimi maske verir
        self.pen.text((x, y), text, font=face, fill=245, anchor=anchor)
        return face.getlength(text)

    def paragraph(self, x, y, text, size, width, color=WHITE, lines=99, leading=1.34):
        face = print_art.font("balon", size * self.s)
        for row in print_art.wrap(str(text).translate(SIGNS), face, width)[:lines]:
            self.text(x, y, row, size, color)
            y += size * self.s * leading
        return y

    def commit(self, base, x=0, y=0):
        """Tebeşiri zeminin (x, y) noktasına çizer (base yerinde değişir)."""
        soft = self.mask.filter(ImageFilter.BoxBlur(max(1, int(self.s * 2)))).point(lambda v: v // 7)      # çevresindeki ince toz
        base.paste(self.color, (int(x), int(y)), ImageChops.lighter(ImageChops.multiply(self.mask, _dust(self.w, self.h)), soft))
        return base
