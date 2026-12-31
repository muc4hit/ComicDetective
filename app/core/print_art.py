"""
print_art.py — "Basılı çizgi roman" temasının çizim araçları (yalnızca Pillow kullanır).

Eski çizgi romanlar dört mürekkeple (mavi, pembe, sarı, siyah) ucuz kâğıda basılırdı. Ara tonlar küçük
noktalarla elde edilir, renk kalıpları çoğu zaman tam oturmazdı. Bu modül o izleri üretir:

    dots()        : Köşeden ya da kenardan seyrelen baskı noktaları (yarım ton)
    print_photo() : Bir portreyi veya kapağı az renkli, noktalı baskıya çevirir
    burst()       : Arka plandaki ışın patlaması
    lettering()   : Kalın mürekkep konturlu, kalıbı hafif kaymış başlık yazısı
    caption()     : Panoya yapıştırılmış yazı şeridi
    strokes()     : Kalem çizgileri (dururken kenarları pürüzsüz)
    fit(), wrap() : Yazıyı verilen genişliğe sığdırır / satırlara böler

Hiçbir görsel internetten alınmaz; her şey programla çizilir.
"""

import math
import os
from functools import lru_cache, wraps

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from app import config
from app.core import courtesy

INK = (23, 19, 15)               # Siyah mürekkep (saf siyah değil)
PAPER = (250, 244, 227)          # Panel kâğıdı
YELLOW = (255, 206, 31)
RED = (217, 36, 28)
CYAN = (0, 152, 201)
BLUE = (15, 76, 156)
MAGENTA = (212, 20, 106)
WHITE = (255, 255, 255)

_fonts = {}
_screens = {}


def shared(limit=256):
    """[VERİ YAPISI: DICTIONARY] Aynı yazı, boy ve renkle tekrar istenen küçük çizimler bir kez yapılır; sonraki
    istekler sözlükten gelir. Dönen resim ORTAKTIR: üstüne bir şey çizilecekse önce .copy() alınmalıdır."""
    def wrap(function):
        @wraps(function)
        def draw(*args, **options):
            courtesy.give_way()
            image = function(*args, **options)
            image.shared = True                  # Tk resmi de bir kez yapılsın (bkz. office.stock_photo)
            return image
        return wraps(function)(lru_cache(maxsize=limit)(draw))
    return wrap


def rgb(color):
    """"#RRGGBB" ya da (r, g, b) -> (r, g, b)"""
    return tuple(color) if not isinstance(color, str) else tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    a, b = rgb(a), rgb(b)
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


# Yazı tiplerimizde bulunmayan işaretler: çokgenlerin köşeleri (yazı boyuna oranla; y taban çizgisinden yukarı doğru artar)
SIGNS = {"▲": [(.08, 0), (.84, 0), (.46, .68)],
         "→": [(.06, .24), (.52, .24), (.52, .06), (.90, .31), (.52, .56), (.52, .38), (.06, .38)],
         "✦": [(.46, .80), (.56, .42), (.94, .32), (.56, .22), (.46, -.16), (.36, .22), (-.02, .32), (.36, .42)]}


class Face(ImageFont.FreeTypeFont):
    """Harflerini saklayan yazı tipi. Pillow her yazıda her harfi baştan çizer: 40 harflik satır ~1,7 ms. Burada
    [VERİ YAPISI: DICTIONARY] harf -> hazır resmi tutulur ve satır bu resimlerden dizilir: ~0,07 ms. Sonuç piksel piksel
    aynıdır. (Yazı tiplerimizde harf çiftine göre değişen aralık, "kerning", yoktur; genişlik harflerin toplamıdır.)"""

    def __init__(self, path, size):
        super().__init__(path, size, layout_engine=ImageFont.Layout.BASIC)
        self.glyphs, self.levels = {}, {}

    def _glyph(self, letter):
        """(genişlik, resim, taban çizgisine göre x, y, en, boy)"""
        if letter in SIGNS:
            return self._sign(letter)
        picture, (x, y) = super().getmask2(letter, "L", anchor="ls")
        x0, y0, x1, y1 = picture.getbbox() or (0, 0, 0, 0)            # boşluk karakterinin resmi yoktur
        glyph = (super().getlength(letter), picture.crop((x0, y0, x1, y1)) if x1 else None, x + x0, y + y0, x1 - x0, y1 - y0)
        self.glyphs[letter] = glyph
        return glyph

    def _sign(self, letter):
        k, size = 4, int(self.size)
        big = Image.new("L", (size * k, size * k))
        ImageDraw.Draw(big).polygon([(x * size * k, (.82 - y) * size * k) for x, y in SIGNS[letter]], fill=255)
        small = big.reduce(k)
        x0, y0, x1, y1 = small.getbbox()
        glyph = float(round(size * .94)), small.crop((x0, y0, x1, y1)).im, x0, y0 - round(size * .82), x1 - x0, y1 - y0
        self.glyphs[letter] = glyph
        return glyph

    def _row(self, text):
        return [self.glyphs.get(letter) or self._glyph(letter) for letter in text]

    def _level(self, anchor):
        """Dikey çapanın (a: üst, m: orta, s: taban) taban çizgisine uzaklığı."""
        if anchor not in self.levels:
            top, base = (super(Face, self).getmask2("H", "L", anchor="l" + kind)[1][1] for kind in (anchor, "s"))
            self.levels[anchor] = top - base
        return self.levels[anchor]

    def getlength(self, text, *options, **more):
        return float(sum([glyph[0] for glyph in self._row(text)]))

    def getmask2(self, text, mode="", direction=None, features=None, language=None, stroke_width=0, anchor=None, ink=0, start=None, **options):
        courtesy.give_way()
        side, level = anchor or "la"
        if mode != "L" or stroke_width or side not in "lmr" or level not in "ams":
            return super().getmask2(text, mode, direction, features, language, stroke_width, anchor, ink, start, **options)
        dx, dy = (math.floor(part * 64 + .5) for part in start or (0, 0))                  # FreeType'ın ölçüsü: 1/64 piksel
        pen = shift = int(dx >= 32)
        places = []
        for step, picture, x, y, w, h in self._row(text):
            if picture:
                places.append((picture, pen + x, y, pen + x + w, y + h))
            pen += int(step)
        if not places:
            return Image.new("L", (1, 1)).im, (0, 0)
        left, top = min([p[1] for p in places]), min([p[2] for p in places])
        line = Image.new("L", (max([p[3] for p in places]) - left, max([p[4] for p in places]) - top)).im
        for picture, x0, y0, x1, y1 in places:
            line.paste(255, (x0 - left, y0 - top, x1 - left, y1 - top), picture)
        width = pen - shift
        return line, (left - {"l": 0, "m": (width + 1) // 2, "r": width}[side], top + self._level(level) + int(dy > 32))


def font(kind, size):
    """kind: "harf" (başlık), "balon" (konuşma), "govde", "kalin". Dosya yoksa Pillow'un kendi yazı tipi."""
    key = (kind, int(size))
    if key not in _fonts:
        try:
            _fonts[key] = Face(os.path.join(config.FONTS_DIR, config.FONT_FILES[kind]), max(6, int(size)))
        except OSError:
            _fonts[key] = ImageFont.load_default(size=max(6, int(size)))
    return _fonts[key]


# =====================================================================
# BASKI NOKTALARI
# =====================================================================
def _screen(size, cell):
    """45 derece dönük nokta tramı: her hücrenin ortası 255, kenarı 0. Döşenerek büyütülür (hızlı)."""
    cell = max(4, int(cell))
    if cell not in _screens:
        n = cell * 2
        tile = Image.new("L", (n, n))
        reach = cell / math.sqrt(2) * 1.42
        values = []
        for y in range(n):
            for x in range(n):
                nearest = min(math.hypot(x + 0.5 - cx, y + 0.5 - cy) for cx, cy in
                              ((0, 0), (n, 0), (0, n), (n, n), (cell, cell)))
                values.append(int(255 * max(0.0, 1 - nearest / reach)))
        tile.putdata(values)
        big = Image.new("L", (n * 8, n * 8))
        for i in range(64):
            big.paste(tile, (i % 8 * n, i // 8 * n))
        _screens[cell] = big
    tile, (w, h) = _screens[cell], size
    out = Image.new("L", size)
    for y in range(0, h, tile.height):
        for x in range(0, w, tile.width):
            out.paste(tile, (x, y))
    return out


def dot_mask(tone, cell):
    """Gri tonu (L; 255 = tam mürekkep) noktalara çevirir: koyu yerde iri, açık yerde küçük nokta."""
    total = ImageChops.add(tone, _screen(tone.size, cell), scale=1, offset=-255)
    return total.point(lambda v: min(255, v * 7))


def ramp(size, direction="right", power=1.0, peak=1.0):
    """direction yönünde koyulaşan geçiş: right / left / down / up."""
    base = Image.linear_gradient("L")
    turned = {"down": base, "up": base.rotate(180), "right": base.rotate(90), "left": base.rotate(-90)}[direction]
    return turned.point(lambda v: int(255 * peak * (v / 255) ** power)).resize(size, Image.BILINEAR)


def dots(img, color, direction="right", cell=8, power=1.3, peak=0.8):
    """Resmin üstüne kenardan seyrelen baskı noktaları koyar (yerinde değiştirir) ve resmi döndürür."""
    img.paste(Image.new("RGB", img.size, rgb(color)), (0, 0), dot_mask(ramp(img.size, direction, power, peak), cell))
    return img


_prints = {}                     # (kaynak, boy, …) -> (kaynak, baskı): gazete her açılışta baştan basılmasın


def print_photo(source, size, tint=None, cell=5, centering=(0.5, 0.2), strength=1.0):
    """Görseli baskıya benzetir: az sayıda düz renk + gölgelerde siyah nokta. tint verilirse iki renkli basılır.
    Son basılanlar saklanır (kaynak aynı resimse yeniden basılmaz); dönen resmin üstüne çizilmemelidir."""
    key = (id(source), int(size[0]), int(size[1]), tint, cell, centering, strength)
    kept = _prints.get(key)
    if kept is None or kept[0] is not source:
        if len(_prints) >= 48:
            _prints.pop(next(iter(_prints)), None)
        kept = _prints[key] = (source, _print(source, size, tint, cell, centering, strength))
    return kept[1]


def _print(source, size, tint, cell, centering, strength):
    img = ImageOps.fit(source.convert("RGB"), (max(1, int(size[0])), max(1, int(size[1]))), Image.LANCZOS,
                       centering=centering)
    gray = ImageOps.autocontrast(ImageOps.grayscale(img), cutoff=1)
    if tint is None:
        color = ImageEnhance.Color(img.filter(ImageFilter.BoxBlur(1))).enhance(1.45)     # (medyan süzgeci ~20 kat yavaş, sonuç aynı)
        color = ImageEnhance.Brightness(ImageOps.posterize(color, 3)).enhance(1.16)
        color = Image.blend(color, Image.new("RGB", img.size, (255, 238, 196)), 0.10)      # sararmış kâğıt
    else:
        color = ImageOps.colorize(gray, INK, PAPER, mid=rgb(tint), blackpoint=10, midpoint=118, whitepoint=215)
    shadow = gray.point(lambda v: int(max(0, 150 - v) * 1.25 * strength))
    color.paste(Image.new("RGB", img.size, INK), (0, 0), dot_mask(shadow, cell))
    return color


def burst(size, center, color_a, color_b, rays=22, twist=4.0):
    """Merkezden dışa ışınlar (iki düz renk). center 0..1 oranındadır."""
    return _burst(max(1, int(size[0])), max(1, int(size[1])), tuple(center), rgb(color_a), rgb(color_b), rays, twist).copy()


@lru_cache(maxsize=12)
def _burst(w, h, center, color_a, color_b, rays, twist):
    img = Image.new("RGB", (w * 2, h * 2), rgb(color_a))
    draw = ImageDraw.Draw(img)
    cx, cy, r = center[0] * w * 2, center[1] * h * 2, (w + h) * 3
    step = 360 / rays
    for i in range(rays):
        a, b = math.radians(twist + i * step), math.radians(twist + (i + 0.5) * step)
        draw.polygon([(cx, cy), (cx + r * math.cos(a), cy + r * math.sin(a)),
                      (cx + r * math.cos(b), cy + r * math.sin(b))], fill=rgb(color_b))
    return img.resize((w, h), Image.LANCZOS)


# =====================================================================
# YAZI VE BALON
# =====================================================================
def fit(text, measure, width):
    """Yazıyı genişliğe sığdırır; sığmazsa "…" ile keser. Kesilecek yer ikili aramayla bulunur (uzun yazıda hızlı)."""
    if measure(text) <= width:
        return text
    low, high = 1, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(text[:middle] + "…") <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip(" ,.·—-:") + "…"


def wrap(text, face, width):
    lines, line = [], ""
    for word in str(text).split():
        trial = f"{line} {word}".strip()
        if line and face.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


def _letter(text, size, fill=YELLOW, ink=INK, plate=None, angle=0.0, stroke=None, spacing=0.92):
    """Çizgi roman harflemesi (RGBA): kalın mürekkep kontur; plate verilirse kontur dışına kaymış renk kalıbı."""
    face, scale = font("harf", size * 2), 2
    lines = text.split("\n")
    edge = int((stroke if stroke is not None else max(2, size * 0.075)) * scale)
    shift = int(size * 0.07) * scale if plate else 0
    pad, step = edge + shift + int(size * 0.16) * scale, int(size * spacing) * scale
    width = int(max(face.getlength(line) for line in lines)) + pad * 2
    height = step * (len(lines) - 1) + int(size * 1.25) * scale + pad * 2
    img = Image.new("RGBA", (width, height), rgb(ink) + (0,))
    draw = ImageDraw.Draw(img)
    layers = ([(shift, rgb(plate), edge)] if plate else []) + [(0, rgb(ink), edge), (0, rgb(fill), 0)]
    for offset, color, outline in layers:
        for i, line in enumerate(lines):
            draw.text((pad + offset, pad + i * step + offset), line, font=face, fill=color + (255,),
                      stroke_width=outline, stroke_fill=color + (255,))
    if angle:
        img = img.rotate(angle, Image.BICUBIC, expand=True)
    img = img.resize((img.width // scale, img.height // scale), Image.LANCZOS)
    return img.crop(img.getbbox())


lettering = shared(128)(_letter)


@shared(160)
def fit_lettering(text, size, width, smallest=14, **options):
    """Genişliğe sığana kadar küçülen harfleme."""
    image = _letter(text, size, **options)
    while image.width > width and size > smallest:
        size = max(smallest, min(size - 1, int(size * width / image.width)))
        image = _letter(text, size, **options)
    return image


@shared()
def caption(text, size, fill=YELLOW, color=INK, kind="kalin", line=2, pad=(0.75, 0.38), edge=INK):
    """Anlatıcı kutusu: düz zemin, ince mürekkep çerçeve (RGBA)."""
    face = font(kind, size)
    ascent, descent = face.getmetrics()
    w, h = int(face.getlength(text) + size * pad[0] * 2), int(ascent + descent + size * pad[1] * 2)
    img = Image.new("RGBA", (w, h), rgb(fill) + (255,))
    draw = ImageDraw.Draw(img)
    if line:
        draw.rectangle((0, 0, w - 1, h - 1), outline=rgb(edge) + (255,), width=int(line))
    draw.text((size * pad[0], size * pad[1]), text, font=face, fill=rgb(color) + (255,))
    return img


@shared(32)
def starburst(size, fill=YELLOW, points=14, depth=0.72, line=3, seed=0):
    """Patlama rozeti (RGBA): sivri uçlu yıldız."""
    k, n = 2, int(size)
    img = Image.new("RGBA", (n * k, n * k), INK + (0,))
    c, outer = n * k / 2, n * k / 2 - line * k
    shape = []
    for i in range(points * 2):
        r = outer * ((1 - 0.10 * ((i * 7 + seed) % 3)) if i % 2 == 0 else depth)
        a = math.pi * i / points + 0.2
        shape.append((c + r * math.cos(a), c + r * math.sin(a)))
    draw = ImageDraw.Draw(img)
    draw.polygon(shape, fill=rgb(fill) + (255,))
    draw.line(shape + shape[:2], fill=INK + (255,), width=int(line * k), joint="curve")
    return img.resize((n, n), Image.LANCZOS)


@shared(64)
def dot(size, fill=YELLOW, color=INK, line=1.5):
    """Mürekkep çerçeveli küçük yuvarlak (RGBA)."""
    k, n = 4, max(3, int(size))
    img = Image.new("RGBA", (n * k, n * k), rgb(color) + (0,))
    ImageDraw.Draw(img).ellipse((0, 0, n * k - 1, n * k - 1), fill=rgb(fill) + (255,), outline=rgb(color) + (255,), width=round(line * k))
    return img.resize((n, n), Image.BOX)


# =====================================================================
# KALEM ÇİZGİLERİ
# =====================================================================
def strokes(picture, lines, smooth=True):
    """Resmin üstüne çizgiler çeker: [(noktalar, (r, g, b), kalınlık)]. smooth: iki kat büyük çizilip küçültülür, kenarlar
    pürüzsüz olur; hareket sürerken buna gerek yoktur (göz fark etmez, kare iki kat çabuk çizilir)."""
    if not lines:
        return
    if not smooth:
        _draw_strokes(picture, lines, 1, 0, 0)
        return
    reach = max(width for _points, _color, width in lines) + 2
    xs, ys = [x for line in lines for x, _y in line[0]], [y for line in lines for _x, y in line[0]]
    x0, y0 = max(0, int(min(xs) - reach)), max(0, int(min(ys) - reach))
    x1, y1 = min(picture.width, int(max(xs) + reach)), min(picture.height, int(max(ys) + reach))
    if x1 > x0 and y1 > y0:
        big = picture.crop((x0, y0, x1, y1)).resize(((x1 - x0) * 2, (y1 - y0) * 2), Image.NEAREST)
        _draw_strokes(big, lines, 2, x0, y0)
        picture.paste(big.reduce(2), (x0, y0))


def _draw_strokes(picture, lines, k, x0, y0):
    draw = ImageDraw.Draw(picture)
    for points, color, width in lines:
        if k != 1:
            points = [((x - x0) * k, (y - y0) * k) for x, y in points]
        thick = max(1, round(width * k))
        draw.line(points, fill=color, width=thick, joint="curve" if width > 3.5 else None)
        if width > 3.5:                          # yuvarlak uçlar
            for x, y in (points[0], points[-1]):
                draw.ellipse((x - thick / 2, y - thick / 2, x + thick / 2, y + thick / 2), fill=color)
