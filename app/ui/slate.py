"""
slate.py — Hareketli ekranların tuvali. tk.Canvas'ın create_* komutlarını aynı adlarla anlar ama Tk öğesi kurmaz: şekilleri
doğrudan bir PIL resmine çizer.

Tk, içinde bir şey kımıldayan tuvali her karede baştan boyar: kalabalık bir oyun karesi (~570 öğe) ~32 ms sürer, oyun saniyede
24 kareye düşer. Aynı kareyi resme çizip doğrudan pencereye basmak (bkz. office.Painter) ~7 ms sürer: saniyede 60 kare.
"""

import math
from functools import lru_cache

from PIL import Image, ImageDraw

from app import config
from app.core import print_art

# Satırın taban çizgisinin üstü ve altı, yazı boyuna oranla (Windows'un Tk'ye verdiği ölçüler): yazılar Tk'dekiyle aynı yere düşer
LEVELS = {"harf": (1.03, .22), "govde": (1.14, .31), "kalin": (1.14, .31), "balon": (1.10, .50)}


@lru_cache(maxsize=None)
def _face(font):
    """Tk yazı tipi (aile, -piksel, kalınlık) -> (PIL yazı tipi, tabanın üstü, altı)."""
    family, size, weight = font
    kind = {config.FONT_TITLE: "harf", config.FONT_BALLOON: "balon"}.get(family, "kalin" if weight == "bold" else "govde")
    above, below = LEVELS[kind]
    return print_art.font(kind, -size), round(above * -size), round(below * -size)


@lru_cache(maxsize=1024)
def oval(size, fill, outline, width):
    """Kenarları pürüzsüz daire (RGBA)."""
    k = 4
    big = Image.new("RGBA", (size[0] * k, size[1] * k), print_art.rgb(outline or fill) + (0,))
    ImageDraw.Draw(big).ellipse((0, 0, big.width - 1, big.height - 1), fill, outline, width * k)
    return big.reduce(k)


@lru_cache(maxsize=256)
def _dashed_ring(size, dash, turn, color, width):
    """Kesikli halka (RGBA). turn: çizgilerin halka boyunca kayması (piksel)."""
    k = 3
    degree = 360 / (math.pi * max(1, size[0]))                       # halka üstünde bir piksellik yolun açısı
    count = max(1, round(360 / (sum(dash) * degree)))                # aralık halkaya tam bölünsün: ek yeri belli olmaz
    step = 360 / count
    big = Image.new("RGBA", (size[0] * k, size[1] * k), print_art.rgb(color) + (0,))
    draw = ImageDraw.Draw(big)
    for n in range(count):
        start = n * step - turn * degree
        draw.arc((0, 0, big.width - 1, big.height - 1), start, start + step * dash[0] / sum(dash), color, width * k)
    return big.reduce(k)


class Slate:
    """picture: üstüne çizilecek resim. shift: bütün şekillere eklenen kayma (ör. sarsıntı, resmin tuvaldeki yeri)."""

    SMOOTH = 4000                                # bu kadar piksele kadar olan daireler pürüzsüz basılır (büyüklerde pahalı olurdu)

    def __init__(self, picture, shift=(0, 0)):
        self.picture, self.ink, (self.dx, self.dy) = picture, ImageDraw.Draw(picture), shift

    def _points(self, points):
        """(x, y, x, y…) ya da [(x, y)…] -> kaydırılmış noktalar"""
        if len(points) == 1:
            points = points[0]
        if not isinstance(points[0], (tuple, list)):
            points = list(zip(points[::2], points[1::2]))
        return [(x + self.dx, y + self.dy) for x, y in points]

    def _box(self, x0, y0, x1, y1, outline, width):
        """Şeklin kapladığı pikseller. Tk çizgiyi kenarın ortasına, Pillow içine çeker: kutu yarım çizgi büyütülür."""
        grow, inner = (width / 2, 0) if outline else (0, 1)
        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        left, top = round(x0 + self.dx - grow), round(y0 + self.dy - grow)
        return left, top, max(left, round(x1 + self.dx + grow) - inner), max(top, round(y1 + self.dy + grow) - inner)

    def create_rectangle(self, x0, y0, x1, y1, fill=None, outline=None, width=1, dash=None, veil=None):
        """veil (0..1): zemini o oranda kapatan tül."""
        box = self._box(x0, y0, x1, y1, outline, width)
        if veil:
            size = box[2] - box[0] + 1, box[3] - box[1] + 1
            self.picture.paste(fill, box[:2] + (box[0] + size[0], box[1] + size[1]), Image.new("L", size, int(255 * veil)))
        elif dash:
            for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
                self._dashes(a, b, dash, outline, width)
        else:
            self.ink.rectangle(box, fill, outline, max(1, round(width)))

    def round_rectangle(self, x0, y0, x1, y1, radius, fill=None, outline=None, width=1):
        self.ink.rounded_rectangle(self._box(x0, y0, x1, y1, outline, width), radius, fill, outline, max(1, round(width)))

    def _dashes(self, a, b, dash, color, width):
        (x0, y0), (x1, y1) = self._points((a, b))
        length, step = math.dist((x0, y0), (x1, y1)) or 1, sum(dash)
        for n in range(math.ceil(length / step)):
            t0, t1 = n * step / length, min(1, (n * step + dash[0]) / length)
            self.ink.line((x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0, x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1), color, round(width))

    def create_oval(self, x0, y0, x1, y1, fill=None, outline=None, width=1, dash=None, dashoffset=0):
        grow, thick = (width / 2 if outline else 0), max(1, round(width))
        w, h = max(1, round(x1 - x0 + 2 * grow)), max(1, round(y1 - y0 + 2 * grow))      # (önce boy: yuvarlama daireyi basıklaştırmasın)
        x, y = round(x0 + self.dx - grow), round(y0 + self.dy - grow)
        if dash:                                 # (onlarca yay demektir: hazır resmi basılır)
            look = _dashed_ring((w, h), dash, dashoffset, outline, thick)
        elif w * h <= self.SMOOTH:
            look = oval((w, h), fill, outline, thick)
        else:
            return self.ink.ellipse((x, y, x + w - 1, y + h - 1), fill, outline, thick)
        self.picture.paste(look, (x, y), look)

    def create_arc(self, x0, y0, x1, y1, start, extent, outline, width=1):
        """Yay. Tk açıları saatin tersine, Pillow saat yönünde sayar."""
        first, last = sorted((-start, -start - extent))
        self.ink.arc(self._box(x0, y0, x1, y1, outline, width), first, last, outline, max(1, round(width)))

    def create_line(self, *points, fill, width=1, round_ends=False):
        points, thick = self._points(points), max(1, round(width))
        self.ink.line(points, fill, thick)
        if round_ends and thick > 2:
            for x, y in (points[0], points[-1]):
                self.ink.ellipse((x - thick / 2, y - thick / 2, x + thick / 2 - 1, y + thick / 2 - 1), fill)

    def create_polygon(self, *points, fill=None, outline=None, width=1):
        self.ink.polygon(self._points(points), fill, outline, max(1, round(width)))

    def create_text(self, x, y, text, fill, font, anchor="center"):
        """Yazının kapladığı yeri (x0, y0, x1, y1) döndürür: Tk'deki öğe numarası gibi bbox()'a verilebilir."""
        face, above, below = _face(font)
        width = face.getlength(text)
        left = x + self.dx - (0 if "w" in anchor else width if "e" in anchor and anchor != "center" else width / 2)
        top = y + self.dy - (0 if anchor[0] == "n" else above + below if anchor[0] == "s" else (above + below) / 2)
        self.ink.text((left, round(top) + above), text, fill, face, anchor="ls")
        return left - self.dx, top - self.dy, left - self.dx + width, top - self.dy + above + below

    @staticmethod
    def bbox(item):
        return item

    def create_image(self, x, y, image):
        """Ortası (x, y)'ye gelen resim."""
        self.picture.paste(image, (round(x + self.dx - image.width / 2), round(y + self.dy - image.height / 2)),
                           image if image.mode == "RGBA" else None)
