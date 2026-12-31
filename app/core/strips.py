"""
strips.py — Büyük resimler dört iş parçacığında çizilir: resim yatay dilimlere bölünür, dilimler aynı anda hesaplanır.

Pillow bir resmi boyutlandırırken, döndürürken ya da perspektife oturturken Python'un kilidini bırakır; dilimler işlemcinin
ayrı çekirdeklerinde gerçekten aynı anda çizilir (büyük bir kâğıdı döndürmek ~2,5 kat hızlanır). İşlevler Pillow'daki
adaşlarının yerine geçer: döndürmenin sonucu aynıdır, büyütürken keskin kenarlarda birkaç ton oynayabilir (göz fark etmez).
Küçük resimlerde bölmeye değmez: onlar doğrudan Pillow'a verilir.
"""

import math

from PIL import Image

from app.core import courtesy

PIECES = 4
SMALL = 40_000                                   # bundan az pikseli olan resim bölünmez


def _draw(mode, size, strip):
    """strip(üst, alt) -> resmin o satırlar arasındaki dilimi. Dilimler aynı anda çizilip alt alta dizilir."""
    courtesy.give_way()
    edges, out = [size[1] * n // PIECES for n in range(PIECES + 1)], Image.new(mode, size)
    pool = courtesy.pool("kare" if courtesy.front() else "dilim", PIECES)        # arka plan, ekran karelerinin sırasına girmesin
    for top, part in zip(edges, pool.map(strip, edges[:-1], edges[1:])):
        out.paste(part, (0, top))
    return out


def resize(picture, size, resample=Image.BICUBIC, box=None):
    """picture.resize(size, resample, box)"""
    (w, h), (x0, y0, x1, y1) = size, box or (0, 0, *picture.size)
    if w * h < SMALL or h < PIECES * 10:
        return picture.resize(size, resample, (x0, y0, x1, y1))
    if picture.mode == "RGBA":                   # renkler önce saydamlıkla çarpılır (Pillow da böyle yapar)
        return resize(picture.convert("RGBa"), size, resample, box).convert("RGBA")
    row = (y1 - y0) / h
    return _draw(picture.mode, size, lambda top, end: picture.resize((w, end - top), resample,
                                                                     (x0, y0 + row * top, x1, min(y1, y0 + row * end))))


def transform(picture, size, method, data, resample=Image.BICUBIC):
    """picture.transform(size, method, data, resample). method: AFFINE ya da PERSPECTIVE."""
    w, h = size
    if w * h < SMALL or h < PIECES * 10:
        return picture.transform(size, method, data, resample)
    if picture.mode == "RGBA":
        return transform(picture.convert("RGBa"), size, method, data, resample).convert("RGBA")
    a, b, c, d, e, f, g, i = (*data, 0, 0)[:8]

    def strip(top, end):                         # dönüşümün başlangıcı dilimin ilk satırına taşınır
        k = i * top + 1
        moved = [v / k for v in (a, b, b * top + c, d, e, e * top + f, g, i)]
        return picture.transform((w, end - top), method, moved[:len(data)], resample)
    return _draw(picture.mode, size, strip)


def rotation(size, angle, expand=True):
    """angle derece dönen resmin (boyu, dönüşümü). expand: köşeler kesilmesin diye boy büyür."""
    (w, h), turn = size, -math.radians(angle % 360)
    cos, sin = round(math.cos(turn), 15), round(math.sin(turn), 15)
    c, f = -cos * w / 2 - sin * h / 2 + w / 2, sin * w / 2 - cos * h / 2 + h / 2
    if expand:
        xs, ys = zip(*((cos * x + sin * y + c, -sin * x + cos * y + f) for x in (0, w) for y in (0, h)))
        wide, high = math.ceil(max(xs)) - math.floor(min(xs)), math.ceil(max(ys)) - math.floor(min(ys))
        dx, dy = (w - wide) / 2, (h - high) / 2
        c, f, w, h = cos * dx + sin * dy + c, -sin * dx + cos * dy + f, wide, high
    return (w, h), (cos, sin, c, -sin, cos, f)


def rotate(picture, angle, expand=True):
    """picture.rotate(angle, BICUBIC, expand)"""
    if angle % 90 == 0:
        return picture.rotate(angle, expand=expand)
    size, data = rotation(picture.size, angle, expand)
    return transform(picture, size, Image.AFFINE, data)
