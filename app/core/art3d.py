"""
art3d.py — Uygulama çalışırken yapılan 3B çizimler. Yalnızca Pillow kullanır (ek paket gerekmez).

    Scenery     : assets/ofis içindeki hazır ofis kareleri ve o karelerin kamerası. 3B bir noktanın ekranda
                  nereye düştüğünü hesaplar; böylece kartlar, kitaplar ve dosyalar eşyaların tam üstüne oturur.
    warp()      : Bir resmi perspektifle dört köşeye yapıştırır
    card_quad() : Dönen bir kartın/kitap yüzünün ekrandaki dört köşesi
    book()      : Sırtı ve kapağı olan 3B kitap
    Globe       : Döndürülebilen dünya küresi (harita küreye gerçekten giydirilir)
    drop_shadow(), paper() : gölge ve kâğıt

Ofis kareleri tools/ofis3d ile bir kez üretilmiştir; burada yalnızca okunur.
"""

import json
import math
import os
import threading
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app import config
from app.core import strips

FOLDER = os.path.join(config.BASE_DIR, "assets", "ofis")
BASE = (1920, 1200)                              # Karelerin üretildiği boy


# =====================================================================
# HAZIR KARELER VE KAMERA
# =====================================================================
class Scenery:
    """Ofisin kareleri. Pencerenin oranı farklıysa kare ortalanıp taşan kenarı kesilir (cover)."""

    def __init__(self):
        self.info = {"objects": {}, "cameras": {"hub": [], "views": {}}, "surfaces": {}, "flight": 12}
        try:
            with open(os.path.join(FOLDER, "sahne.json"), encoding="utf-8") as handle:
                self.info = json.load(handle)
        except (OSError, ValueError):
            pass                                 # Kareler silinmişse düz zeminle çalışılır
        self._cache = {}                         # [VERİ YAPISI: DICTIONARY] (kare, boy) -> hazır görsel
        self._lock = threading.Lock()            # zeminler arka planda da hazırlanır (bkz. app/ui/warmup.py)

    @property
    def pan_frames(self):
        return len(self.info["cameras"]["hub"])

    def camera(self, name):
        kind, _, index = name.partition(":")
        return self.info["cameras"]["hub"][int(index)] if kind == "oda" else self.info["cameras"]["views"].get(kind)

    def path(self, name):
        kind, _, index = name.partition(":")
        return os.path.join(FOLDER, f"oda_{int(index):02d}.jpg" if kind == "oda" else f"{name}.jpg")

    def load(self, path, size, resample=Image.LANCZOS, resize=Image.Image.resize):
        w, h = max(2, int(size[0])), max(2, int(size[1]))
        try:
            with Image.open(path) as handle:
                image = handle.convert("RGB")
        except OSError:
            return Image.new("RGB", (w, h), (34, 26, 22))
        k = max(w / image.width, h / image.height)
        cw, ch = w / k, h / k
        x, y = (image.width - cw) / 2, (image.height - ch) / 2
        return resize(image, (w, h), resample, (x, y, x + cw, y + ch))

    def plate(self, name, size):
        """Bölümün zemini (PIL). Şimdiki pencere boyundakiler saklanır; bir zemin ~25 ms'de açılıp küçülür."""
        key = (name, int(size[0]), int(size[1]))
        image = self._cache.get(key)
        if image is None:
            image = self.load(self.path(name), size, resize=strips.resize)
            with self._lock:
                for old in [k for k in self._cache if k[1:] != key[1:]]:
                    del self._cache[old]         # pencere boyu değişti: eski boydakiler artık gerekmez
                image = self._cache.setdefault(key, image)
        return image

    def flight(self, name, index, size):
        path = os.path.join(FOLDER, "ucus", f"{name}_{index:02d}.jpg")
        return self.load(path, size, Image.BILINEAR) if os.path.isfile(path) else None

    def project(self, name, point, size):
        """3B nokta (metre) -> ekrandaki piksel."""
        cam = self.camera(name)
        if not cam:
            return size[0] / 2, size[1] / 2
        return place(project(cam, point), size)

    def surface(self, plate, name, size):
        return [self.project(plate, p, size) for p in self.info["surfaces"].get(name, [])]


def place(uv, size):
    """Karedeki oran (0..1) -> pencere pikseli (cover kırpması hesaba katılır)."""
    k = max(size[0] / BASE[0], size[1] / BASE[1])
    return (uv[0] * BASE[0] * k - (BASE[0] * k - size[0]) / 2, uv[1] * BASE[1] * k - (BASE[1] * k - size[1]) / 2)


def _sub(a, b):
    return [x - y for x, y in zip(a, b)]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _unit(a):
    n = math.sqrt(_dot(a, a)) or 1.0
    return [x / n for x in a]


def project(cam, point):
    f = _unit(_sub(cam["look"], cam["eye"]))
    r = _unit(_cross(f, [0, 0, -1] if abs(f[1]) > .999 else [0, 1, 0]))
    u, d = _cross(r, f), _sub(point, cam["eye"])
    k, z = math.tan(math.radians(cam["fov"]) / 2), max(1e-3, _dot(d, f))
    return (_dot(d, r) / z / k + 1) / 2, (-_dot(d, u) / z / k * BASE[0] / BASE[1] + 1) / 2


def hull(points):
    """Noktaları çevreleyen en dar çokgen (tıklama alanı)."""
    points = sorted(set((round(x, 2), round(y, 2)) for x, y in points))
    if len(points) < 3:
        return points

    def half(items):
        out = []
        for p in items:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    return half(points) + half(points[::-1])


def inside(x, y, points):
    """Nokta çokgenin içinde mi? (ışın yöntemi)"""
    result, j = False, len(points) - 1
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            result = not result
        j = i
    return result


# =====================================================================
# PERSPEKTİF
# =====================================================================
def _solve(rows):
    """Küçük doğrusal denklem sistemi (Gauss yöntemi)."""
    n = len(rows)
    for i in range(n):
        pivot = max(range(i, n), key=lambda r: abs(rows[r][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        p = rows[i][i] or 1e-9
        rows[i] = [v / p for v in rows[i]]
        for r in range(n):
            if r != i and rows[r][i]:
                f = rows[r][i]
                rows[r] = [a - f * b for a, b in zip(rows[r], rows[i])]
    return [row[-1] for row in rows]


def warp(picture, quad, resample=Image.BICUBIC):
    """Resmi dört köşeye (sol üst, sağ üst, sağ alt, sol alt) perspektifle yapıştırır.
    Dönüş: (RGBA resim, x, y) — resmin sol üst köşesinin yeri."""
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    x0, y0 = math.floor(min(xs)) - 1, math.floor(min(ys)) - 1
    w, h = max(2, math.ceil(max(xs)) - x0 + 2), max(2, math.ceil(max(ys)) - y0 + 2)
    # Kaynak, hedeften çok büyükse önce küçültülür (kırçıllanmasın)
    reach = max(math.dist(quad[0], quad[1]), math.dist(quad[3], quad[2])), max(math.dist(quad[0], quad[3]), math.dist(quad[1], quad[2]))
    k = min(1.0, max(reach[0] / picture.width, reach[1] / picture.height) * 1.25)
    if k < .75:
        picture = picture.resize((max(2, int(picture.width * k)), max(2, int(picture.height * k))), Image.BOX)
    sw, sh = picture.size
    framed = Image.new("RGBA", (sw + 2, sh + 2), (0, 0, 0, 0))       # saydam kenar: pürüzsüz dış çizgi
    framed.paste(picture.convert("RGBA"), (1, 1))
    source = [(1, 1), (sw + 1, 1), (sw + 1, sh + 1), (1, sh + 1)]
    rows = []
    for (x, y), (u, v) in zip(quad, source):
        x, y = x - x0, y - y0
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    return strips.transform(framed, (w, h), Image.PERSPECTIVE, _solve(rows), resample), x0, y0


def warp_strips(picture, quad, left, right, resample, limit=60_000):
    """warp()'ın hareket sırasındaki hâli: resmin left..right arasında görünen kısmı dikey dilimlere bölünür, her dilim ayrı
    bir iş parçacığında çizilebilir (bkz. warp_strip). picture, kenarında bir piksel saydam boşluk olan "RGBa" resimdir."""
    right_u, low_v, rows = picture.width - 1, picture.height - 1, []
    for (x, y), (u, v) in zip(quad, [(1, 1), (right_u, 1), (right_u, low_v), (1, low_v)]):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    a, b, c, d, e, f, g, h = _solve(rows)
    xs, ys = [p[0] for p in quad], [p[1] for p in quad]
    x0, x1 = max(math.floor(min(xs)) - 1, int(left)), min(math.ceil(max(xs)) + 1, int(right))
    y0, y1 = math.floor(min(ys)) - 1, math.ceil(max(ys)) + 1
    if x1 <= x0 or y1 <= y0:
        return []
    count, strips = max(1, round((x1 - x0) * (y1 - y0) / limit)), []
    for n in range(count):
        sx, ex = x0 + (x1 - x0) * n // count, x0 + (x1 - x0) * (n + 1) // count
        k = g * sx + h * y0 + 1                  # dönüşümün başlangıcı dilimin sol üst köşesine taşınır
        data = (a / k, b / k, (a * sx + b * y0 + c) / k, d / k, e / k, (d * sx + e * y0 + f) / k, g / k, h / k)
        strips.append((picture, (ex - sx, y1 - y0), data, resample, sx, y0))
    return strips


def warp_strip(strip, dark=0.0):
    """Tek dilimi çizer: (resim, x, y)."""
    picture, size, data, resample, x, y = strip
    return shade(picture.transform(size, Image.PERSPECTIVE, data, resample), dark), x, y


def card_quad(cx, cy, w, h, angle, depth=0.0, lens=3.0):
    """Dikey ekseni etrafında angle derece dönmüş, depth kadar (kart boyu cinsinden) geride duran kart."""
    a, d = math.radians(angle), lens * h
    quad = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, z = sx * w / 2 * math.cos(a), sx * w / 2 * math.sin(a) + depth * h
        k = d / (d + z)
        quad.append((cx + x * k, cy + sy * h / 2 * k))
    return quad


class Table(Image.ImagePointHandler):
    """Hazır renk tablosu. Image.point() listeyi her çağrıda sayı sayı yuvarlar (kare başına ~5 ms); bu sınıf onu atlar."""

    def __init__(self, table):
        self.table = table

    def point(self, picture):
        return picture._new(picture.im.point(self.table, None))


@lru_cache(maxsize=256)
def _shade_table(level, alpha):
    table = [int(v * (1 - level / 200)) for v in range(256)]     # her renk aynı oranda koyulaşır (blend'den hızlı)
    return Table(table * 3 + (list(range(256)) if alpha else []))


def shade(picture, amount):
    """Işıktan dönen yüz koyulaşır (amount 0..1)."""
    if amount <= .01:
        return picture
    return picture.point(_shade_table(round(amount * 200), picture.mode in ("RGBA", "RGBa")))


@lru_cache(maxsize=32)
def _shadow(w, h, blur, strength):
    """Yumuşak dikdörtgen gölgenin koyuluğu (L); çevresinde blur*2 boşluk vardır."""
    pad = int(blur * 2)
    small = 4                                    # küçük çizip büyütmek hızlıdır; bulanıklık zaten detayı siler
    mask = Image.new("L", ((w + pad * 2) // small + 1, (h + pad * 2) // small + 1), 0)
    ImageDraw.Draw(mask).rectangle((pad / small, pad / small, (w + pad) / small, (h + pad) / small), fill=strength)
    return mask.filter(ImageFilter.GaussianBlur(blur / small)).resize((w + pad * 2, h + pad * 2), Image.BILINEAR)


@lru_cache(maxsize=32)
def _shadow_parts(w, h, blur, strength, dx, dy, angle, solid):
    """Kâğıdın gölgesinden görünen parçalar: [(koyuluk, x, y)]. solid: düz duran, saydam yeri olmayan kâğıt; altında
    kalan orta kısım hiç boyanmaz (büyük bir kâğıtta işin onda dokuzudur)."""
    mask = _shadow(w, h, blur, strength)
    if not solid:
        width, height = w, h
        if angle:
            mask = strips.rotate(mask, angle)
            width, height = strips.rotation((w, h), angle)[0]
        return [(mask, (width - mask.width) / 2 + dx, (height - mask.height) / 2 + dy)]
    left, top = int((w - mask.width) / 2 + dx), int((h - mask.height) / 2 + dy)
    x0, y0, x1, y1 = -left + 2, -top + 2, -left + w - 2, -top + h - 2          # kâğıdın gölge resmindeki yeri
    boxes = [(0, 0, mask.width, y0), (0, y1, mask.width, mask.height), (0, y0, x0, y1), (x1, y0, mask.width, y1)]
    return [(mask.crop(box), left + box[0], top + box[1]) for box in boxes if box[2] > box[0] and box[3] > box[1]]


@lru_cache(maxsize=24)
def drop_shadow(size, blur, strength=110, color=(10, 5, 2)):
    """Yumuşak dikdörtgen gölge (RGBA, ortak: değiştirilmez); resmin çevresinde blur*2 boşluk vardır."""
    mask = _shadow(max(1, int(size[0])), max(1, int(size[1])), blur, strength)
    out = Image.new("RGBA", mask.size, color + (0,))
    out.putalpha(mask)
    return out


def book(cover, spine, cx, base, h, angle, thickness=.10, lift=0.0):
    """Rafta duran 3B kitap: kapak ve sırt. angle 0: kapak tam karşıda, 60: neredeyse yan dönük.
    cx/base: kitabın alt orta noktası. Dönüş: (RGBA, x, y, kapağın köşeleri)."""
    w, t, a, lens = h * cover.width / cover.height, h * thickness, math.radians(angle), 3.4 * h
    ca, sa = math.cos(a), math.sin(a)

    def corner(x, z, top):                       # kitabın kendi ekseni -> ekran
        rx, rz = x * ca - z * sa, x * sa + z * ca - lift * h
        k = lens / (lens + rz)
        return cx + rx * k, base - (h if top else 0) * k + (1 - k) * h * -.35
    front = [corner(-w / 2, 0, 1), corner(w / 2, 0, 1), corner(w / 2, 0, 0), corner(-w / 2, 0, 0)]
    side = [corner(-w / 2, t, 1), corner(-w / 2, 0, 1), corner(-w / 2, 0, 0), corner(-w / 2, t, 0)]
    pieces = []
    if angle > 2:
        pieces.append(warp(shade(spine, .30 - .22 * sa), side))
    pieces.append(warp(shade(cover, .42 * (1 - ca)), front))
    x0, y0 = min(p[1] for p in pieces), min(p[2] for p in pieces)
    x1, y1 = max(p[1] + p[0].width for p in pieces), max(p[2] + p[0].height for p in pieces)
    out = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    for picture, x, y in pieces:
        out.alpha_composite(picture, (x - x0, y - y0))
    edge = ImageDraw.Draw(out)                   # mürekkep dış çizgi
    for quad in ([side] if angle > 2 else []) + [front]:
        edge.line([(x - x0, y - y0) for x, y in quad + quad[:1]], fill=(23, 19, 15, 255), width=max(1, round(h / 130)))
    return out, x0, y0, front


# =====================================================================
# KÂĞIT
# =====================================================================
@lru_cache(maxsize=2)
def _grain(w, h):
    """Kâğıt dokusu: çok hafif lif ve leke. Bir kez, büyükçe üretilir; her kâğıt ondan bir parça keser."""
    noise = Image.effect_noise((w // 3, h // 3), 26).resize((w, h), Image.BILINEAR)
    stain = Image.effect_noise((w // 90, h // 90), 46).resize((w, h), Image.BICUBIC)
    grain = Image.blend(noise, stain, .5).point([max(0, min(255, 248 + (v - 128) // 8)) for v in range(256)])
    return Image.merge("RGB", (grain, grain, grain))


@lru_cache(maxsize=12)
def _paper(w, h, color, edge):
    grain = _grain(max(1920, w), max(1200, h)).crop((0, 0, w, h))
    out = grain.point([c * v // 255 for c in color for v in range(256)])         # doku gridir: çarpma yerine renk tablosu
    if edge:
        ImageDraw.Draw(out).rectangle((0, 0, w - 1, h - 1), outline=tuple(int(c * .72) for c in color))
    return out


def paper(size, color, edge=True):
    """Dokulu kâğıt (RGB). Aynı boy ve renkteki kâğıt bir kez üretilir, sonra kopyası verilir."""
    return _paper(max(2, int(size[0])), max(2, int(size[1])), tuple(color), edge).copy()


@lru_cache(maxsize=12)
def _turned_paper(w, h, color, edge, angle):
    """Eğik duran kâğıt (RGBA)."""
    return strips.rotate(_paper(w, h, color, edge).convert("RGBA"), angle)


def lay_paper(base, size, color, x, y, angle=0.0, blur=10, strength=120, drop=(4, 7), edge=True):
    """Boş bir kâğıdı gölgesiyle zemine bırakır: lay(paper(...)) ile aynıdır, hazır kâğıdı kullandığı için hızlıdır."""
    key = max(2, int(size[0])), max(2, int(size[1])), tuple(color), edge
    return lay(base, _paper(*key), x, y, angle, blur, strength, drop, _turned_paper(*key, angle) if angle else None)


def lay(base, picture, x, y, angle=0.0, blur=10, strength=120, drop=(4, 7), turned=None):
    """Bir kâğıdı/fotoğrafı gölgesiyle zeminin üstüne bırakır (base yerinde değişir). turned: varsa döndürülmüş hâli."""
    parts = _shadow_parts(*picture.size, blur, strength, *drop, angle, solid=not angle and picture.mode != "RGBA")
    if angle:
        picture = turned or strips.rotate(picture.convert("RGBA"), angle)
    for mask, dx, dy in parts:
        base.paste((10, 5, 2), (int(x + dx), int(y + dy)), mask)
    base.paste(picture, (int(x), int(y)), picture if picture.mode == "RGBA" else None)
    return int(x), int(y), picture.width, picture.height


def cast(area, size, x, y, blur=10, strength=120, drop=(4, 7)):
    """x, y'ye bırakılan düz bir kâğıdın, soluna düşen gölgesi: (koyuluk (L), x, y). area: gölgenin göründüğü yerin boyu.
    lay() bu gölgeyi kâğıtla birlikte çizer; kâğıdın altından bir şey geçiyorsa (dönen küre) gölge onun üstüne ayrıca düşer."""
    out = Image.new("L", (max(1, int(area[0])), max(1, int(area[1]))), 0)
    for mask, dx, dy in _shadow_parts(max(2, int(size[0])), max(2, int(size[1])), blur, strength, *drop, 0.0, True):
        out.paste(mask, (int(x + dx), int(y + dy)))
    box = out.getbbox() or (0, 0, 1, 1)
    return out.crop(box), box[0], box[1]


def changes(old, new, columns=4, rows=3):
    """Eş boydaki iki resmin farklı olduğu dikdörtgenler. (Boş liste: resimler aynı.)"""
    difference = ImageChops.difference(old, new)
    if difference.getbbox() is None:
        return []
    w, h, boxes = new.width, new.height, []
    for j in range(rows):
        for i in range(columns):
            x, y = w * i // columns, h * j // rows
            box = difference.crop((x, y, w * (i + 1) // columns, h * (j + 1) // rows)).getbbox()
            if box:
                boxes.append((x + box[0], y + box[1], x + box[2], y + box[3]))
    return boxes


@lru_cache(maxsize=16)
def pin(radius, color=(206, 24, 24)):
    """Raptiye (RGBA, ortak: değiştirilmez)."""
    k, r = 4, radius * 4
    img = Image.new("RGBA", (int(r * 2.6), int(r * 2.8)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    c = r * 1.2
    draw.ellipse((c - r * .7, c - r * .4, c + r * 1.25, c + r * 1.45), fill=(20, 8, 2, 90))
    draw.ellipse((c - r, c - r, c + r, c + r), fill=tuple(int(v * .62) for v in color) + (255,))
    draw.ellipse((c - r * .86, c - r * .92, c + r * .70, c + r * .62), fill=color + (255,))
    draw.ellipse((c - r * .50, c - r * .62, c - r * .02, c - r * .16), fill=(255, 232, 220, 235))
    return img.resize((img.width // k, img.height // k), Image.LANCZOS)


@lru_cache(maxsize=8)
def paperclip(h):
    """Ataş (RGBA, ortak: değiştirilmez)."""
    k = 4
    w, hh = int(h * .36 * k), int(h * k)
    img = Image.new("RGBA", (w, hh), (0, 0, 0, 0))
    for color, off in (((30, 24, 20, 110), k), ((206, 212, 220, 255), 0)):
        draw, t = ImageDraw.Draw(img), int(h * .045 * k)
        for inset, top, bottom in ((.06, .02, .94), (.24, .16, .82)):
            draw.rounded_rectangle((w * inset + off, hh * top + off, w * (1 - inset) - t + off, hh * bottom - t + off), w * .3,
                                   outline=color, width=t)
    return img.resize((w // k, hh // k), Image.LANCZOS)


# =====================================================================
# KÜRE
# =====================================================================
@lru_cache(maxsize=1)
def _sphere_light(n=160):
    """Kürenin üstüne düşen ışık ve parlama (n×n). Her boydaki küre için bir kez hesaplanır, sonra büyütülür.
    Dönüş: (haritanın ne kadarının göründüğü (L), üstüne binen ışığın rengi (RGB))."""
    shows, glows, steps = [], [], [(i + .5) / n * 2 - 1 for i in range(n)]
    for y in steps:
        for x in steps:
            z = math.sqrt(max(0.0, 1 - x * x - y * y))
            light = min(1.0, .30 + .86 * max(0.0, x * .46 - y * .52 + z * .72))
            shine = .588 * max(0.0, x * .36 - y * .46 + z * .81) ** 26 + .18 * (1 - z) ** 3
            show = light * (1 - shine)
            shows.append(int(255 * show))
            glows.append(int(255 * shine / (1.001 - show)))
    light, glow = Image.new("L", (n, n)), Image.new("L", (n, n))
    light.putdata(shows)
    glow.putdata(glows)
    return light, Image.merge("RGB", [glow.point([v * tone // 255 for v in range(256)]) for tone in (255, 250, 235)])


class Globe:
    """Döndürülebilen dünya küresi: harita, küreye gerçekten giydirilir.

    Küre ~20 piksellik karelere bölünür. Karelerin köşelerinin küre üstündeki yeri, boy değişmedikçe hep aynıdır ve bir kez
    hesaplanır. Dönerken yalnızca köşelerin gösterdiği enlem/boylam yeniden bulunur ve haritanın o parçası kareye gerilir:
    600 piksellik küre ~6 milisaniyede döner. Işık, parlama ve kenar küreyle dönmez; hazır maskelerle üstüne biner."""

    DETAIL = 420                                 # bundan büyük yarıçapta harita yeni ayrıntı göstermez

    def __init__(self):
        path = os.path.join(FOLDER, "dunya.jpg")
        try:
            with Image.open(path) as handle:
                world = handle.convert("RGB")
        except OSError:
            world = Image.new("RGB", (2048, 1024), (24, 92, 138))
        self.lon, self.lat = 10.0, 22.0          # Ekranın ortasına bakan nokta
        self.width = world.width
        self.world = Image.new("RGB", (world.width * 2, world.height))         # haritanın iki kopyası yan yana: 180. boylamı
        self.world.paste(world, (0, 0))                                        # geçen kareler kesilmez
        self.world.paste(world, (world.width, 0))
        self._kept = {}                          # [VERİ YAPISI: DICTIONARY] (iş, boy, görünen parça) -> kareler, ışık, kenar
        self._whole = None, None                 # yakınlaşırken gerilen küre: (açısı ve boyu, resmi)

    def _angles(self):
        la, lo = math.radians(self.lat), math.radians(self.lon)
        return math.sin(la), math.cos(la), lo

    def to_screen(self, lat, lon, radius, height=0.0):
        """Enlem/boylam -> küre merkezine göre (x, y, z). z > 0 ise nokta bize bakan yüzdedir."""
        sla, cla, lo0 = self._angles()
        la, lo = math.radians(lat), math.radians(lon) - lo0
        x, y, z = math.cos(la) * math.sin(lo), math.sin(la), math.cos(la) * math.cos(lo)
        r = radius * (1 + height)
        return x * r, -(y * cla - z * sla) * r, (y * sla + z * cla) * (1 + height)

    def to_place(self, x, y, radius):
        """Ekrandaki nokta -> (enlem, boylam); kürenin dışındaysa en yakın kenar noktası."""
        px, py, z = self._on_sphere(x / radius, -y / radius)
        sla, cla, lo0 = self._angles()
        yy, zz = py * cla + z * sla, z * cla - py * sla
        return math.degrees(math.asin(max(-1, min(1, yy)))), math.degrees(math.atan2(px, zz) + lo0)

    @staticmethod
    def _on_sphere(px, py):
        """Ekrandaki nokta (merkeze göre, yarıçap 1) -> kürenin bize bakan yüzündeki yeri."""
        d = math.hypot(px, py)
        if d > .9995:
            px, py = px / d * .9995, py / d * .9995
        return px, py, math.sqrt(max(0.0, 1 - px * px - py * py))

    def _keep(self, make, *key):
        """Boy ve görünen parça değişmedikçe aynı kalan şeyler bir kez hazırlanır."""
        key = (make.__name__, *key)
        if key not in self._kept:
            if len(self._kept) > 24:
                self._kept.clear()
            self._kept[key] = make(*key[1:])
        return self._kept[key]

    def _grid(self, radius, box, cell):
        """Kürenin kareleri: (köşelerin küre üstündeki yerleri, [(kare, sol üst, sol alt, sağ alt, sağ üst köşenin sırası)])."""
        x0, y0, x1, y1 = box
        columns, rows = max(1, round((x1 - x0) / cell)), max(1, round((y1 - y0) / cell))
        xs = [(x1 - x0) * i // columns for i in range(columns + 1)]
        ys = [(y1 - y0) * j // rows for j in range(rows + 1)]
        points = [self._on_sphere((x + x0) / radius, -(y + y0) / radius) for y in ys for x in xs]
        cells = []
        for j in range(rows):
            for i in range(columns):
                nearest = math.hypot(max(xs[i] + x0, -xs[i + 1] - x0, 0), max(ys[j] + y0, -ys[j + 1] - y0, 0))
                if nearest < radius + 1:
                    n = j * (columns + 1) + i
                    cells.append(((xs[i], ys[j], xs[i + 1], ys[j + 1]), n, n + columns + 1, n + columns + 2, n + 1))
        return points, cells

    def _light(self, radius, box):
        """Kürenin o parçasına düşen ışık: (haritanın görünme oranı (L), üstüne binen parlama (RGB))."""
        show, glow = _sphere_light()
        k = show.width / (2 * radius)
        part, size = [max(0.0, min(float(show.width), (v + radius) * k)) for v in box], (box[2] - box[0], box[3] - box[1])
        return show.resize(size, Image.BICUBIC, box=part), glow.resize(size, Image.BICUBIC, box=part)

    def _edge(self, radius, box):
        """Kürenin pürüzsüz kenarı (L maske)."""
        edge = Image.new("L", ((box[2] - box[0]) * 2, (box[3] - box[1]) * 2), 0)
        ImageDraw.Draw(edge).ellipse([(c * radius - box[i % 2]) * 2 + (.5, .5, -1.5, -1.5)[i] for i, c in enumerate((-1, -1, 1, 1))], fill=255)
        return edge.reduce(2)

    def _map(self, radius, box, smooth):
        """Haritanın küreye giydirilmiş hâli (RGB), ışıksız."""
        points, cells = self._keep(self._grid, radius, box, 20 if smooth else 26)
        sla, cla, lo0 = self._angles()
        width, k, half = self.width, self.width / (2 * math.pi), self.world.height / 2
        lo0, limit = (lo0 + math.pi) % (2 * math.pi), width / 2
        us = [(math.atan2(px, z * cla - py * sla) + lo0) * k for px, py, z in points]                     # boylam -> haritada x
        vs = [half - math.asin(max(-1.0, min(1.0, py * cla + z * sla))) * k for _px, py, z in points]     # enlem -> haritada y
        out, source = Image.new("RGB", (box[2] - box[0], box[3] - box[1])), self.world.im
        draw, resample = out.im.transform, Image.BILINEAR if smooth else Image.NEAREST
        for cell, nw, sw, se, ne in cells:
            u0, u1, u2, u3 = us[nw], us[sw], us[se], us[ne]
            u1 += width if u0 - u1 > limit else -width if u1 - u0 > limit else 0      # 180. boylamı geçerken sıçramasın
            u2 += width if u0 - u2 > limit else -width if u2 - u0 > limit else 0
            u3 += width if u0 - u3 > limit else -width if u3 - u0 > limit else 0
            low = min(u0, u1, u2, u3)
            shift = width if low < 0 else -width if low >= width else 0
            v0, v1, v2, v3, w, h = vs[nw], vs[sw], vs[se], vs[ne], cell[2] - cell[0], cell[3] - cell[1]
            draw(cell, source, Image.Transform.QUAD,
                 (u0 + shift, (u3 - u0) / w, (u1 - u0) / h, (u2 - u1 - u3 + u0) / (w * h),
                  v0, (v3 - v0) / w, (v1 - v0) / h, (v2 - v1 - v3 + v0) / (w * h)), resample, 1)
        return out

    def growing(self, radius, box, detail):
        """picture()'ın, küre dönmeden boyu her karede değişirken (yakınlaşırken) kullanılan hâli: küre detail yarıçapında bir
        kez çizilir, kareler ondan gerilir. Dönüş: (o boydaki kürenin tamamı, içinden gerilecek parça, düzeltilmemiş kenar)."""
        k, size, pose = detail / radius, (box[2] - box[0], box[3] - box[1]), (self.lat, self.lon, detail)
        if self._whole[0] != pose:
            self._whole = pose, self.picture(detail, (-detail, -detail, detail, detail))[0]
        edge = Image.new("L", size, 0)
        ImageDraw.Draw(edge).ellipse((-radius - box[0], -radius - box[1], radius - box[0] - 1, radius - box[1] - 1), fill=255)
        return self._whole[1], [max(0.0, min(2.0 * detail, v * k + detail)) for v in box], edge

    def picture(self, radius, box, smooth=True):
        """Kürenin o anki görünüşü: (ışıklı resim (RGB), kenar maskesi (L)). box: istenen parça, küre merkezine göre tam sayı
        (x0, y0, x1, y1). smooth=False: dönerken kullanılan çabuk süzgeç."""
        if radius <= self.DETAIL:
            show, glow = self._keep(self._light, radius, box)
            lit = glow.copy()
            lit.paste(self._map(radius, box, smooth), (0, 0), show)
        else:                                    # yakından bakılıyor: harita zaten bu kadar ayrıntılı, küçük çizilip büyütülür
            k = self.DETAIL / radius
            small = tuple(math.floor(v * k) for v in box[:2]) + tuple(math.ceil(v * k) for v in box[2:])
            lit = self.picture(self.DETAIL, small, smooth)[0]
            lit = lit.resize((box[2] - box[0], box[3] - box[1]), Image.BICUBIC if smooth else Image.BILINEAR,
                             box=[v * k - small[i % 2] for i, v in enumerate(box)])
        return lit, self._keep(self._edge, radius, box)
