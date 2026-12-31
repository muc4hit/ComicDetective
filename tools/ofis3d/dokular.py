"""
dokular.py — 3B ofisteki eşyaların üstündeki resimler (Pillow ile çizilir, internetten hiçbir görsel alınmaz).

Her fonksiyon bir PIL görseli döndürür; Atlas sınıfı hepsini tek büyük dokuda birleştirir.
Gerçek bir çizgi roman karakteri çizilmez: figürler isimsiz siluetlerdir.
"""

import math
import os
import random
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from app.core import print_art, world_map  # noqa: E402

INK, PAPER, RED, YELLOW, CYAN = print_art.INK, print_art.PAPER, print_art.RED, print_art.YELLOW, print_art.CYAN


class Atlas:
    """Dokuları soldan sağa, raf raf dizer. put() dokunun atlas içindeki yerini (u0, v0, u1, v1) verir."""

    def __init__(self, size=8192):
        self.image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        self.x = self.y = self.row = 0
        self.size = size

    def put(self, picture):
        picture = picture.convert("RGBA")
        w, h = picture.size
        if self.x + w + 4 > self.size:
            self.x, self.y, self.row = 0, self.y + self.row + 4, 0
        self.image.paste(picture, (self.x, self.y))
        rect = ((self.x + 1) / self.size, (self.y + 1) / self.size, (self.x + w - 1) / self.size, (self.y + h - 1) / self.size)
        self.x += w + 4
        self.row = max(self.row, h)
        return rect


def center_text(draw, box, text, face, fill):
    b = draw.textbbox((0, 0), text, font=face)
    draw.text(((box[0] + box[2] - b[2] - b[0]) / 2, (box[1] + box[3] - b[3] - b[1]) / 2), text, font=face, fill=fill)


def figure(draw, cx, base, h, fill, cape=None, hat=False):
    """Ayakta duran isimsiz siluet."""
    if cape:
        draw.polygon([(cx - h * .10, base - h * .80), (cx + h * .10, base - h * .80), (cx + h * .34, base - h * .06),
                      (cx + h * .10, base - h * .16), (cx - h * .06, base - h * .04), (cx - h * .26, base - h * .14)], fill=cape)
    draw.polygon([(cx - h * .15, base - h * .80), (cx + h * .15, base - h * .80), (cx + h * .08, base - h * .46),
                  (cx - h * .08, base - h * .46)], fill=fill)
    for side in (-1, 1):
        draw.polygon([(cx, base - h * .50), (cx + side * h * .09, base - h * .48), (cx + side * h * .13, base),
                      (cx + side * h * .05, base)], fill=fill)
        draw.line([(cx + side * h * .13, base - h * .77), (cx + side * h * .22, base - h * .60), (cx + side * h * .10, base - h * .48)],
                  fill=fill, width=int(h * .065), joint="curve")
    r = h * .085
    draw.ellipse((cx - r, base - h * .80 - r * 2, cx + r, base - h * .80), fill=fill)
    if hat:
        draw.rectangle((cx - r * 2.0, base - h * .80 - r * 1.75, cx + r * 2.0, base - h * .80 - r * 1.45), fill=fill)
        draw.rectangle((cx - r * 1.1, base - h * .80 - r * 2.7, cx + r * 1.1, base - h * .80 - r * 1.5), fill=fill)


def city():
    """Pencereden görünen gece şehri."""
    w, h = 1600, 1000
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        draw.line((0, y, w, y), fill=print_art.mix((18, 30, 84), (206, 92, 120), (y / h) ** 2.1))
    print_art.dots(img, (12, 18, 54), "up", cell=14, power=1.2, peak=.75)
    draw.ellipse((1010, 110, 1270, 370), fill=(255, 240, 196))
    for x, y, r in ((1085, 190, 26), (1170, 270, 38), (1190, 170, 16)):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(238, 214, 160))
    rng = random.Random(7)
    for layer, (color, light, low, high) in enumerate((((70, 52, 110), (255, 196, 120), 420, 640), ((36, 34, 78), (255, 214, 110), 300, 560),
                                                       ((14, 16, 40), (255, 224, 130), 140, 400))):
        x = -30
        while x < w:
            bw, bh = rng.randint(80, 190), rng.randint(low, high) if layer < 2 else rng.randint(low, high)
            top = h - bh
            draw.rectangle((x, top, x + bw, h), fill=color)
            if rng.random() < .35:
                draw.polygon([(x + bw * .2, top), (x + bw * .5, top - 90), (x + bw * .8, top)], fill=color)
            elif rng.random() < .4:
                draw.rectangle((x + bw * .45, top - 70, x + bw * .52, top), fill=color)
            for wy in range(top + 18, h, 30):
                for wx in range(int(x) + 12, int(x + bw) - 12, 24):
                    if rng.random() < .30:
                        draw.rectangle((wx, wy, wx + 11, wy + 16), fill=light)
            x += bw + rng.randint(-6, 14)
    return img


def cork(details=True):
    """Mantar pano. details=False: bölüm açıkken kullanılan boş pano."""
    w, h = 1900, 1150
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if not details:
        return img
    rng = random.Random(11)
    pins = []

    def stick(picture, x, y, angle):
        shadow = Image.new("RGBA", picture.size, (40, 20, 5, 120)).rotate(angle, Image.BICUBIC, expand=True)
        img.alpha_composite(shadow, (x + 8, y + 12))
        turned = picture.rotate(angle, Image.BICUBIC, expand=True)
        img.alpha_composite(turned, (x, y))
        pins.append((x + turned.width // 2, y + 26))

    def photo(kind, tint):
        pic = Image.new("RGBA", (230, 270), (250, 246, 232, 255))
        inner = print_art.burst((202, 200), (.5, .7), tint, print_art.mix(tint, (255, 255, 255), .35), rays=16)
        draw = ImageDraw.Draw(inner)
        figure(draw, 101, 260 if kind != "full" else 196, 250 if kind != "full" else 178, INK, print_art.mix(tint, (0, 0, 0), .45), kind == "hat")
        pic.paste(inner, (14, 14))
        ImageDraw.Draw(pic).text((40, 224), rng.choice(("ŞÜPHELİ ?", "TANIK", "KİM BU?", "KAYIP")), font=print_art.font("balon", 28), fill=INK)
        return pic

    def note(text, color, size=36):
        pic = Image.new("RGBA", (250, 190), color + (255,))
        draw = ImageDraw.Draw(pic)
        for i, line in enumerate(text.split("\n")):
            draw.text((18, 16 + i * size * 1.25), line, font=print_art.font("balon", size), fill=INK)
        return pic
    paper = Image.new("RGBA", (330, 420), (244, 234, 208, 255))
    draw = ImageDraw.Draw(paper)
    draw.text((22, 14), "GECE POSTASI", font=print_art.font("harf", 52), fill=INK)
    draw.rectangle((22, 84, 308, 90), fill=INK)
    draw.rectangle((22, 104, 308, 260), fill=(90, 84, 74))
    figure(draw, 165, 262, 150, INK, (50, 46, 40))
    for y in range(280, 400, 16):
        draw.rectangle((22, y, 150 if y < 370 else 110, y + 6), fill=(120, 110, 94))
        draw.rectangle((172, y, 300, y + 6), fill=(120, 110, 94))
    stick(paper, 90, 110, 4)
    stick(photo("full", CYAN), 560, 80, -5)
    stick(photo("hat", RED), 900, 330, 3)
    stick(photo("full", (120, 70, 160)), 1290, 90, 6)
    stick(photo("", (30, 140, 80)), 1560, 560, -4)
    stick(photo("full", (230, 120, 20)), 520, 720, 5)
    stick(note("İPUCU 1:\nkırmızı pelerin", YELLOW, 32), 170, 690, -6)
    stick(note("gece yarısı\nneredeydi?", (255, 170, 190), 36), 1180, 790, 4)
    stick(note("A - B - C", (170, 226, 240), 44), 1570, 250, -3)
    draw = ImageDraw.Draw(img)
    order = [0, 1, 2, 3, 8, 4, 7, 2, 5, 6]
    for a, b in zip(order, order[1:]):
        draw.line((pins[a][0] + 5, pins[a][1] + 9, pins[b][0] + 5, pins[b][1] + 9), fill=(40, 16, 8, 110), width=8)
    for a, b in zip(order, order[1:]):
        draw.line((*pins[a], *pins[b]), fill=(206, 20, 24, 255), width=7)
    for x, y in pins:
        draw.ellipse((x - 15, y - 15, x + 15, y + 15), fill=(150, 12, 16, 255))
        draw.ellipse((x - 11, y - 13, x + 7, y + 4), fill=(255, 92, 80, 255))
    return img


def chalk(details=True):
    """Kara tahta: dört veri yapısının tebeşir çizimi."""
    w, h = 1500, 960
    img = Image.new("RGB", (w, h), (28, 66, 54))
    rng = random.Random(3)
    smear = Image.new("L", (w // 12, h // 12))
    smear.putdata([rng.randint(0, 255) for _ in range(smear.width * smear.height)])
    smear = smear.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(22)).point(lambda v: max(0, v - 112) * 2)
    img.paste((74, 112, 98), (0, 0), smear.point(lambda v: min(120, v)))
    if not details:
        return img
    layer = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(layer)
    face = print_art.font("balon", 54)
    nodes = [(170, 220), (360, 130), (330, 360), (540, 260), (620, 430)]
    for a, b in ((0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (2, 4)):
        draw.line((*nodes[a], *nodes[b]), fill=210, width=7)
    for i, (x, y) in enumerate(nodes):
        draw.ellipse((x - 46, y - 46, x + 46, y + 46), fill=0, outline=255, width=8)
        center_text(draw, (x - 46, y - 46, x + 46, y + 46), "ABCDE"[i], face, 255)
    draw.text((150, 480), "GRAPH", font=face, fill=235)
    for i in range(4):
        draw.rectangle((900, 400 - i * 78, 1160, 462 - i * 78), outline=255, width=7)
        draw.text((1000, 390 - i * 78), str(i + 1), font=print_art.font("balon", 46), fill=230)
    draw.line([(1200, 120), (1290, 70), (1330, 150)], fill=255, width=7)
    draw.text((930, 480), "STACK", font=face, fill=235)
    for i in range(5):
        draw.rectangle((130 + i * 110, 690, 226 + i * 110, 780), outline=255, width=7)
    draw.line((60, 735, 120, 735), fill=255, width=7)
    draw.line([(690, 735), (790, 735), (764, 712)], fill=255, width=7)
    draw.text((250, 800), "QUEUE", font=face, fill=235)
    for i, (k, v) in enumerate((("batman", "kart"), ("thor", "kart"), ("storm", "kart"))):
        draw.text((890, 640 + i * 66), f"{k}  :  {v}", font=print_art.font("balon", 50), fill=240)
    draw.text((960, 850), "DICTIONARY", font=face, fill=235)
    grain = Image.new("L", (w, h))
    grain.putdata([rng.randint(120, 255) for _ in range(w * h)])
    layer = ImageChops.multiply(layer, grain)
    img.paste((242, 240, 222), (0, 0), layer)
    return img


def arcade_screen():
    w, h = 960, 600
    img = print_art.burst((w, h), (.5, .55), (28, 10, 66), (58, 16, 110), rays=26)
    draw = ImageDraw.Draw(img)
    title = print_art.lettering("OYUN\nSALONU", 150, fill=YELLOW, plate=RED, angle=3, spacing=.9)
    img.paste(title, ((w - title.width) // 2, 60), title)
    center_text(draw, (0, 470, w, 560), "BAŞLAMAK İÇİN TIKLA", print_art.font("harf", 52), (120, 240, 255))
    for y in range(0, h, 5):
        draw.line((0, y, w, y), fill=(10, 4, 24))
    return img


def marquee():
    img = print_art.burst((900, 210), (.5, .5), RED, (255, 120, 30), rays=30)
    title = print_art.lettering("ATARİ", 150, fill=YELLOW, plate=(20, 90, 190))
    img.paste(title, ((900 - title.width) // 2, (210 - title.height) // 2), title)
    return img


def cabinet_side():
    img = Image.new("RGB", (500, 1100), (16, 70, 150))
    draw = ImageDraw.Draw(img)
    draw.polygon([(0, 800), (500, 420), (500, 640), (0, 1020)], fill=YELLOW)
    draw.polygon([(0, 860), (500, 480), (500, 560), (0, 940)], fill=RED)
    star = print_art.starburst(330, fill=RED, line=8)
    img.paste(star, (90, 180), star)
    print_art.dots(img, INK, "down", cell=16, power=1.6, peak=.7)
    return img


def tv_screen():
    """Yayını bozuk televizyon: karıncalanma içinde maskeye benzeyen yeşil bir yüz."""
    w, h = 640, 480
    rng = random.Random(99)
    small = Image.new("L", (w // 4, h // 4))
    small.putdata([rng.randint(10, 150) for _ in range(small.width * small.height)])
    img = Image.merge("RGB", [small.resize((w, h), Image.NEAREST).point(lambda v, k=k: int(v * k)) for k in (.45, 1.0, .62)])
    draw = ImageDraw.Draw(img)
    draw.polygon([(210, 90), (430, 90), (450, 250), (390, 390), (250, 390), (190, 250)], fill=(40, 190, 110))
    for x in (245, 345):
        draw.polygon([(x, 190), (x + 55, 200), (x + 50, 232), (x + 5, 226)], fill=(2, 20, 10))
    for i in range(6):
        draw.rectangle((262 + i * 21, 316, 272 + i * 21, 356), fill=(2, 20, 10))
    for y in range(0, h, 6):
        draw.rectangle((0, y, w, y + 2), fill=(4, 26, 14))
    for _ in range(7):                             # kaymış satırlar
        y, t, dx = rng.randint(0, h - 40), rng.randint(8, 30), rng.randint(-70, 70)
        strip = img.crop((0, y, w, y + t))
        img.paste(ImageChops.offset(strip, dx, 0), (0, y))
    return img


def tv_dark():
    return Image.new("RGB", (64, 48), (6, 20, 12))


def newspaper():
    w, h = 620, 860
    img = Image.new("RGB", (w, h), (240, 230, 204))
    draw = ImageDraw.Draw(img)
    center_text(draw, (0, 20, w, 110), "COMIC DETECTIVE", print_art.font("harf", 82), INK)
    draw.rectangle((30, 122, w - 30, 128), fill=INK)
    center_text(draw, (0, 134, w, 170), "GECE BASKISI", print_art.font("kalin", 28), INK)
    draw.rectangle((30, 176, w - 30, 179), fill=INK)
    photo = print_art.burst((w - 60, 300), (.5, .8), (80, 74, 66), (130, 120, 104), rays=24)
    figure(ImageDraw.Draw(photo), 280, 300, 270, INK, (40, 36, 30))
    img.paste(photo, (30, 196))
    draw.text((30, 508), "KİM BU GİZEMLİ KAHRAMAN?", font=print_art.font("harf", 50), fill=INK)
    for col in range(3):
        for y in range(580, 830, 17):
            draw.rectangle((30 + col * 190, y, 30 + col * 190 + 170, y + 7), fill=(138, 128, 110))
    return img


def diary(details=True):
    """Açık günlük: iki sayfa, ortada dikiş gölgesi."""
    w, h = 1700, 1150
    img = Image.new("RGB", (w, h), (247, 238, 214))
    draw = ImageDraw.Draw(img)
    for y in range(150, h - 60, 46):
        draw.line((70, y, w - 70, y), fill=(206, 214, 222), width=3)
    for x in (150, w // 2 + 90):
        draw.line((x, 60, x, h - 50), fill=(232, 150, 146), width=4)
    if details:
        face = print_art.font("balon", 42)
        for i, text in enumerate(("OKUMA GÜNLÜĞÜ", "", "Pzt  · sayfa 12'de kaldım", "Sal  · bitti! 5 yıldız", "Çar  · yeni sayı geldi",
                                  "", "sıradaki: ?")):
            draw.text((180, 88 + i * 92), text, font=face if i else print_art.font("harf", 64), fill=(34, 40, 92) if i else INK)
        for i in range(8):
            draw.rectangle((w // 2 + 130, 190 + i * 92, w // 2 + 130 + (520 - i * 37 % 170), 204 + i * 92), fill=(84, 92, 150))
    shade = Image.linear_gradient("L").rotate(90).resize((170, h))
    dark = Image.new("RGB", (170, h), (96, 74, 48))
    img.paste(dark, (w // 2 - 170, 0), shade.point(lambda v: int(v * .62)))
    img.paste(dark, (w // 2, 0), shade.transpose(Image.FLIP_LEFT_RIGHT).point(lambda v: int(v * .62)))
    return img


def index_card(tint, name):
    img = Image.new("RGB", (420, 300), (250, 244, 227))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, 420, 54), fill=tint)
    draw.text((16, 6), name, font=print_art.font("harf", 40), fill=(255, 255, 255))
    pic = print_art.burst((150, 200), (.5, .7), tint, print_art.mix(tint, (255, 255, 255), .4), rays=14)
    figure(ImageDraw.Draw(pic), 75, 198, 170, INK, print_art.mix(tint, (0, 0, 0), .5))
    img.paste(pic, (16, 74))
    for y in range(84, 270, 24):
        draw.rectangle((190, y, 390 - (y * 7) % 70, y + 8), fill=(150, 138, 116))
    return img


def comic_cover(tint, title, seed=0):
    img = print_art.burst((420, 620), (.5, .62), tint, print_art.mix(tint, (255, 255, 255), .30), rays=18, twist=seed * 5)
    draw = ImageDraw.Draw(img)
    figure(draw, 210, 600, 420, INK, RED if tint != RED else YELLOW)
    logo = print_art.fit_lettering(title, 110, 400, fill=YELLOW if tint != YELLOW else RED, plate=INK)
    img.paste(logo, ((420 - logo.width) // 2, 18), logo)
    print_art.dots(img, INK, "down", cell=12, power=2.2, peak=.7)
    return img


def poster(kind):
    w, h = 560, 800
    if kind == "kayip":
        img = Image.new("RGB", (w, h), (236, 222, 186))
        draw = ImageDraw.Draw(img)
        center_text(draw, (0, 20, w, 150), "ARANIYOR", print_art.font("harf", 130), INK)
        pic = print_art.burst((440, 440), (.5, .7), (150, 130, 96), (190, 170, 128), rays=20)
        figure(ImageDraw.Draw(pic), 220, 560, 520, INK, None, True)
        img.paste(pic, (60, 180))
        center_text(draw, (0, 640, w, 770), "GİZLİ ŞÜPHELİ", print_art.font("harf", 88), RED)
        return img
    img = print_art.burst((w, h), (.5, .75), (14, 60, 140), (30, 110, 190), rays=22)
    draw = ImageDraw.Draw(img)
    figure(draw, 280, 770, 520, INK, RED)
    logo = print_art.fit_lettering("GECE\nNÖBETİ", 150, 520, fill=YELLOW, plate=RED, spacing=.9, angle=3)
    img.paste(logo, ((w - logo.width) // 2, 24), logo)
    return img


def globe_map(w=2048, h=1024):
    """Küre için dünya haritası (enlem/boylam düz açılımı). Uygulamadaki canlı küre de bunu kullanır."""
    import json
    from app import config
    k = 2
    sea, land, line = (24, 92, 138), (226, 190, 112), (120, 78, 34)
    img = Image.new("RGB", (w * k, h * k), sea)
    draw = ImageDraw.Draw(img)
    for lon in range(-180, 181, 15):
        x = (lon + 180) / 360 * w * k
        draw.line((x, 0, x, h * k), fill=(48, 122, 166), width=3)
    for lat in range(-75, 90, 15):
        y = (90 - lat) / 180 * h * k
        draw.line((0, y, w * k, y), fill=(48, 122, 166) if lat else (214, 90, 60), width=3 if lat else 5)
    with open(os.path.join(config.SEED_DIR, "world_map.json"), encoding="utf-8") as handle:
        countries = json.load(handle)["countries"]
    tones = [land, (212, 170, 92), (236, 206, 140), (200, 158, 96), (188, 176, 104)]
    for index, record in enumerate(countries):
        for flat in record["rings"]:
            ring = [((flat[i] + 180) / 360 * w * k, (90 - flat[i + 1]) / 180 * h * k) for i in range(0, len(flat) - 1, 2)]
            if len(ring) >= 3:
                draw.polygon(ring, fill=tones[index * 7 % 5])
                draw.line(ring + ring[:1], fill=line, width=4)
    draw.rectangle((0, int(h * k * .955), w * k, h * k), fill=(236, 232, 216))          # Antarktika
    return img.resize((w, h), Image.LANCZOS)


def drawer_label(text):
    img = Image.new("RGB", (420, 130), (246, 238, 214))
    draw = ImageDraw.Draw(img)
    draw.rectangle((4, 4, 415, 125), outline=INK, width=5)
    center_text(draw, (0, 0, 420, 130), text, print_art.font("harf", 72), INK)
    return img


def dial():
    img = Image.new("RGB", (400, 400), (244, 236, 210))
    draw = ImageDraw.Draw(img)
    draw.ellipse((10, 10, 390, 390), outline=INK, width=10)
    for i in range(11):
        a = math.radians(200 + i * 14)
        draw.line((200 + 170 * math.cos(a), 220 + 170 * math.sin(a), 200 + 140 * math.cos(a), 220 + 140 * math.sin(a)), fill=INK, width=7)
    draw.line((200, 240, 290, 110), fill=RED, width=10)
    center_text(draw, (0, 270, 400, 340), "AYAR", print_art.font("harf", 66), INK)
    return img


def rug():
    w, h = 1000, 700
    img = Image.new("RGB", (w, h), (138, 28, 30))
    draw = ImageDraw.Draw(img)
    for inset, color in ((24, (238, 196, 92)), (40, (30, 26, 48)), (96, (238, 196, 92)), (108, (150, 34, 34))):
        draw.rectangle((inset, inset, w - inset, h - inset), fill=color)
    star = print_art.starburst(430, fill=(238, 196, 92), line=10)
    img.paste(star, ((w - 430) // 2, (h - 430) // 2), star)
    star = print_art.starburst(260, fill=(30, 26, 48), line=6)
    img.paste(star, ((w - 260) // 2, (h - 260) // 2), star)
    for x in range(64, w - 60, 48):
        for y in (68, h - 68):
            draw.polygon([(x - 16, y), (x, y - 16), (x + 16, y), (x, y + 16)], fill=(200, 60, 44))
    return img


def glass_label(text):
    img = Image.new("RGB", (900, 120), (30, 22, 14))
    center_text(ImageDraw.Draw(img), (0, 0, 900, 120), text, print_art.font("harf", 84), (244, 204, 96))
    return img


def neon():
    """Pencerenin üstündeki neon tabela: uygulamanın adı."""
    w, h = 1960, 310
    img = Image.new("RGB", (w, h), (8, 6, 14))
    face = print_art.font("harf", 250)
    total = face.getlength("COMIC DETECTIVE")
    x = (w - total) / 2
    for text, color in (("COMIC ", (255, 60, 48)), ("DETECTIVE", (70, 200, 255))):
        layer = Image.new("L", (w, h), 0)
        ImageDraw.Draw(layer).text((x, 8), text, font=face, fill=0, stroke_width=9, stroke_fill=255)
        inner = Image.new("L", (w, h), 0)
        ImageDraw.Draw(inner).text((x, 8), text, font=face, fill=0, stroke_width=3, stroke_fill=255)
        glow = layer.filter(ImageFilter.GaussianBlur(20)).point(lambda v: int(v * .55))
        img.paste(color, (0, 0), glow)
        img.paste(color, (0, 0), layer)
        img.paste(print_art.mix(color, (255, 255, 255), .75), (0, 0), inner)
        x += face.getlength(text)
    return img
