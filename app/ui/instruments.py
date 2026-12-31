"""
instruments.py — Ayar panosunun (elektrik kutusu) parçaları: döner düğme, kol, ikaz lambası, basmalı düğme.

Hepsi Pillow ile çizilir (4 kat büyük çizilip küçültülür: kenarlar pürüzsüz olur). Resimler saklanır; düğme
dönerken yalnızca açısı değişen resim yeniden çizilir.
"""

import math
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app.core import print_art, strips

K = 3                                            # çizim büyütmesi


def _ramp(size, top, bottom):
    mask = Image.linear_gradient("L").resize(size)
    return Image.composite(Image.new("RGB", size, bottom), Image.new("RGB", size, top), mask).convert("RGBA")


def _disc(n, r, top, bottom):
    """Yukarıdan ışık alan daire (n×n RGBA)."""
    face, mask = _ramp((n, n), top, bottom), Image.new("L", (n, n), 0)
    c = n / 2
    ImageDraw.Draw(mask).ellipse((c - r, c - r, c + r, c + r), fill=255)
    face.putalpha(mask)
    return face


@lru_cache(maxsize=8)
def _knob_parts(size):
    n = size * K
    c, r = n / 2, n * .40
    base = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    shadow = Image.new("L", (n, n), 0)
    ImageDraw.Draw(shadow).ellipse((c - r * .96 + n * .03, c - r * .92 + n * .06, c + r * 1.06 + n * .03, c + r * 1.06 + n * .06), fill=170)
    base.paste((16, 12, 6, 255), (0, 0), shadow.filter(ImageFilter.GaussianBlur(n * .025)))
    base.alpha_composite(_disc(n, r * 1.09, (196, 184, 152), (84, 74, 54)))        # pirinç bilezik
    grip = Image.new("RGBA", (n, n), (0, 0, 0, 0))                                  # tırtıklı gövde (döner)
    draw = ImageDraw.Draw(grip)
    teeth = []
    for i in range(120):
        a, rr = i / 120 * 2 * math.pi, r * (1.0 if i % 10 < 6 else .955)
        teeth.append((c + rr * math.cos(a), c + rr * math.sin(a)))
    draw.polygon(teeth, fill=(34, 31, 28, 255))
    top = _disc(n, r * .80, (86, 80, 74), (26, 24, 22))
    top.alpha_composite(_disc(n, r * .74, (44, 41, 38), (58, 54, 50)))
    mark = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(mark).rounded_rectangle((c - n * .020, c - r * .97, c + n * .020, c - r * .22), n * .02, fill=(255, 206, 31, 255),
                                           outline=(60, 40, 0, 255), width=K)
    return base, grip, top, mark


@lru_cache(maxsize=24)
def knob(size, angle):
    """Döner düğme (RGBA, ortak: değiştirilmez). angle: 0 yukarı, saat yönünde derece."""
    base, grip, top, mark = _knob_parts(int(size))
    out = base.copy()
    out.alpha_composite(strips.rotate(grip, -angle, expand=False))
    out.alpha_composite(top)
    out.alpha_composite(strips.rotate(mark, -angle, expand=False))
    return out.resize((int(size), int(size)), Image.LANCZOS)


@lru_cache(maxsize=16)
def lever(w, h, t):
    """Devre kolu (RGBA, ortak: değiştirilmez). t: 0 yukarıda, 1 aşağıda (arası: dönerken)."""
    n, m = int(w * K), int(h * K)
    out = Image.new("RGBA", (n, m), (0, 0, 0, 0))
    draw = ImageDraw.Draw(out)
    draw.rounded_rectangle((0, 0, n - 1, m - 1), n * .12, fill=(58, 52, 42, 255))
    plate = _ramp((int(n * .92), int(m * .95)), (200, 188, 156), (132, 120, 92))
    out.paste(plate, (int(n * .04), int(m * .022)))
    for y in (m * .07, m * .93):
        r = n * .05
        draw.ellipse((n / 2 - r, y - r, n / 2 + r, y + r), fill=(70, 62, 48, 255))
        draw.line((n / 2 - r * .7, y, n / 2 + r * .7, y), fill=(24, 20, 14, 255), width=K)
    draw.rounded_rectangle((n * .34, m * .20, n * .66, m * .80), n * .06, fill=(18, 14, 10, 255))
    y = m * (.28 + .44 * t)                          # kolun ucu
    r = n * .25
    shadow = Image.new("L", (n, m), 0)
    ImageDraw.Draw(shadow).ellipse((n / 2 - r + n * .05, y - r + n * .10, n / 2 + r + n * .05, y + r + n * .10), fill=150)
    out.paste((10, 6, 2, 255), (0, 0), ImageChops.multiply(shadow.filter(ImageFilter.GaussianBlur(n * .05)), out.getchannel("A")))
    draw = ImageDraw.Draw(out)
    draw.line((n / 2, m / 2, n / 2, y), fill=(206, 200, 186, 255), width=int(n * .15))
    draw.line((n / 2 - n * .035, m / 2, n / 2 - n * .035, y), fill=(250, 246, 236, 255), width=int(n * .03))
    ball = _disc(int(r * 2), r * .98, (236, 52, 40), (122, 10, 6))
    out.alpha_composite(ball, (int(n / 2 - r), int(y - r)))
    draw.ellipse((n / 2 - r * .5, y - r * .66, n / 2 + r * .05, y - r * .25), fill=(255, 190, 176, 255))
    return out.resize((int(w), int(h)), Image.LANCZOS)


@lru_cache(maxsize=32)
def lamp(size, on, color=(255, 196, 40)):
    """İkaz lambası (RGBA); yanınca çevresine ışık verir."""
    n = int(size) * K
    out = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    c, r = n / 2, n * .22
    if on:
        glow = Image.new("L", (n, n), 0)
        ImageDraw.Draw(glow).ellipse((c - r * 1.5, c - r * 1.5, c + r * 1.5, c + r * 1.5), fill=170)
        out.paste(color + (255,), (0, 0), glow.filter(ImageFilter.GaussianBlur(n * .09)))
    draw = ImageDraw.Draw(out)
    draw.ellipse((c - r * 1.25, c - r * 1.25, c + r * 1.25, c + r * 1.25), fill=(48, 42, 32, 255))
    inner = print_art.mix(color, (255, 255, 255), .55) if on else print_art.mix(color, (30, 24, 14), .78)
    draw.ellipse((c - r, c - r, c + r, c + r), fill=(color if on else print_art.mix(color, (20, 16, 10), .68)) + (255,))
    draw.ellipse((c - r * .6, c - r * .65, c + r * .2, c + r * .1), fill=inner + (255,))
    return out.resize((int(size), int(size)), Image.LANCZOS)


@lru_cache(maxsize=48)
def push_button(w, h, text, size, color=(198, 34, 26), ink=(255, 255, 255), down=False):
    """Kalın plastik basmalı düğme (RGBA); down: fare üstündeyken / basılıyken içeri göçer."""
    n, m = int(w * K), int(h * K)
    rise = int(m * (.04 if down else .12))
    out = Image.new("RGBA", (n, m), (0, 0, 0, 0))
    draw = ImageDraw.Draw(out)
    r = int(m * .14)
    draw.rounded_rectangle((0, 0, n - 1, m - 1), r, fill=(28, 24, 18, 255))
    draw.rounded_rectangle((m * .05, m * .17, n - m * .05, m * .95), r, fill=print_art.mix(color, (0, 0, 0), .55) + (255,))
    top = _ramp((int(n - m * .10), int(m * .78)), print_art.mix(color, (255, 255, 255), .16 if not down else .05), print_art.mix(color, (0, 0, 0), .14))
    mask = Image.new("L", top.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, top.width - 1, top.height - 1), r, fill=255)
    y = int(m * .17) - rise
    out.paste(top, (int(m * .05), y), mask)
    face = print_art.font("harf", size * K)
    while size > 8 and face.getlength(text) > n - m * .5:
        size -= 1
        face = print_art.font("harf", size * K)
    draw = ImageDraw.Draw(out)
    draw.text((n / 2, y + top.height / 2 + K), text, font=face, fill=print_art.mix(color, (0, 0, 0), .6) + (255,), anchor="mm")
    draw.text((n / 2, y + top.height / 2), text, font=face, fill=ink + (255,), anchor="mm")
    return out.resize((int(w), int(h)), Image.LANCZOS)


@lru_cache(maxsize=8)
def hazard(w, h):
    """Sarı-siyah tehlike şeridi."""
    n, m = int(w * K), int(h * K)
    out = Image.new("RGB", (n, m), print_art.YELLOW)
    draw = ImageDraw.Draw(out)
    for x in range(-m, n + m, int(m * 1.6)):
        draw.polygon([(x, m), (x + m * .8, m), (x + m * 1.8, 0), (x + m, 0)], fill=print_art.INK)
    return out.resize((int(w), int(h)), Image.LANCZOS)


def recess(base, x, y, w, h, s, depth=70):
    """Panelin yüzünde içeri çökük bir bölme (base yerinde değişir)."""
    x, y, w, h = int(x), int(y), int(w), int(h)
    part = base.crop((x, y, x + w, y + h))
    base.paste(Image.blend(part, Image.new("RGB", part.size, (46, 38, 24)), depth / 255), (x, y))
    draw, t = ImageDraw.Draw(base), max(1, int(2 * s))
    draw.line([(x, y + h), (x, y), (x + w, y)], fill=(52, 44, 30), width=t)
    draw.line([(x, y + h), (x + w, y + h), (x + w, y)], fill=(188, 174, 136), width=t)


def engrave(base, x, y, text, size, anchor="ma", kind="harf", color=(250, 242, 218), shadow=(40, 32, 18)):
    """Metale kazınıp krem boyayla doldurulmuş yazı."""
    draw, face = ImageDraw.Draw(base), print_art.font(kind, size)
    draw.text((x + 1, y + max(1, size * .07)), text, font=face, fill=shadow, anchor=anchor)
    draw.text((x, y), text, font=face, fill=color, anchor=anchor)
