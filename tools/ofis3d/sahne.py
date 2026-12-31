"""
sahne.py — Dedektif ofisinin 3B modeli. Birim metredir: x sağa, y yukarı, z izleyene doğru; arka duvar z = 0.

Her eşya birkaç basit parçadan (kutu, küre, silindir/koni) kurulur. build(variant) sahneyi döndürür:
    variant="oda"        : odanın tamamı (ana ekran ve kamera uçuşları)
    variant=<bölüm adı>  : o bölümün yakın çekimi (pano boş, raflar boş… içini uygulama canlı doldurur)
"""

import math
import random

import numpy as np

import dokular

PLAIN, WOOD, CORK, WALL, FLOOR, CLOTH, PAINT, METAL, PAPER, SPINE, GLASS = range(11)
BOX, SPHERE, CONE, OPEN_CONE = range(4)
DARK_WOOD, RED_WOOD, DESK_WOOD = (.105, .048, .024), (.23, .075, .035), (.36, .155, .055)
BRASS, STEEL = (.86, .62, .26), (.62, .65, .70)


def rot(x=0.0, y=0.0, z=0.0):
    """Derece cinsinden dönüş (önce z, sonra x, sonra y)."""
    ax, ay, az = (math.radians(v) for v in (x, y, z))
    cx, sx, cy, sy, cz, sz = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
    return (np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
            @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]))


class Scene:
    def __init__(self, atlas):
        self.atlas, self.rects = atlas, {}
        self.prims, self.groups, self.lights, self.boxes = [], [], [], {}
        self.current, self.ident, self.corners = None, 0, {}

    def tex(self, name, make):
        if name not in self.rects:
            self.rects[name] = self.atlas.put(make())
        return self.rects[name]

    def group(self, name, at=(0, 0, 0), turn=None):
        """Bundan sonra eklenen parçalar bu eşyaya aittir; eşyanın kutusu sonra tıklama alanı olur."""
        self.current = [name, np.array(at, float), np.eye(3) if turn is None else turn, len(self.prims)]
        self.groups.append(self.current)

    def add(self, kind, at, size, color, rough=.6, mat=PLAIN, emit=(0, 0, 0), turn=None, tex=None, face=1, bevel=0.0,
            obj=None, light=False):
        _name, origin, basis, _first = self.current
        r = basis if turn is None else basis @ turn
        c = origin + basis @ np.array(at, float)
        self.ident += 1
        row = np.zeros((8, 4), np.float32)
        row[0, :3], row[1, :3], row[2, :3] = r[:, 0], r[:, 1], r[:, 2]
        row[0, 3], row[1, 3], row[2, 3] = c
        row[3] = (*size, kind)
        row[4] = (*color, rough)
        row[5] = (*emit, mat)
        row[6] = tex or (0, 0, 0, 0)
        row[7] = (face if tex else 0, bevel, self.ident if obj is None else 10000 + obj, 1 if light else 0)
        self.prims.append(row)
        return c

    def box(self, at, full, color, **options):
        return self.add(BOX, at, [v / 2 for v in full], color, **options)

    def ball(self, at, radius, color, **options):
        return self.add(SPHERE, at, (radius, radius, radius), color, **options)

    def rod(self, at, radius, height, color, top=None, open_=False, **options):
        return self.add(OPEN_CONE if open_ else CONE, at, (radius, height / 2, radius if top is None else top), color, **options)

    def lamp(self, at, radius, power, visible=True):
        """Işık kaynağı: hem görünen küre hem de her yüzeyin doğrudan baktığı ışık."""
        c = self.ball(at, radius, (1, 1, 1), emit=power, light=True) if visible else self.current[1] + self.current[2] @ np.array(at, float)
        self.lights.append(((*c, radius), (*power, 0)))

    def finish(self):
        prims, bounds = np.array(self.prims, np.float32), []
        starts = [g[3] for g in self.groups] + [len(self.prims)]
        for g, (a, b) in zip(self.groups, zip(starts, starts[1:])):
            if a == b:
                continue
            lo, hi = np.full(3, 1e9), np.full(3, -1e9)
            llo, lhi, (origin, basis) = np.full(3, 1e9), np.full(3, -1e9), g[1:3]       # eşyanın kendi eksenlerinde kutusu
            for row in prims[a:b]:
                r = np.array([row[0, :3], row[1, :3], row[2, :3]]).T
                half = row[3, :3].copy()
                if row[3, 3] >= CONE:
                    half = np.array([max(row[3, 0], row[3, 2]), row[3, 1], max(row[3, 0], row[3, 2])])
                reach, c = np.abs(r) @ half, row[:3, 3]
                lo, hi = np.minimum(lo, c - reach), np.maximum(hi, c + reach)
                mid, part = basis.T @ (c - origin), np.abs(basis.T @ r) @ half
                llo, lhi = np.minimum(llo, mid - part), np.maximum(lhi, mid + part)
                bounds.append((c - reach - 1e-4, c + reach + 1e-4))
            self.boxes[g[0]] = (lo, hi)
            self.corners[g[0]] = [origin + basis @ np.where([k & 1, k & 2, k & 4], lhi, llo) for k in range(8)]
        lights = [v for pair in self.lights for v in pair]
        return prims, np.array(bvh(bounds), np.float32), np.array(lights, np.float32)


def bvh(bounds):
    """Parçaları iç içe kutulara ayırır: ışın, içine girmediği kutudaki yüzlerce parçayı hiç denemez (O(log n)).
    Ağaç derinlik öncelikli sırayla düz bir listeye yazılır; her düğüm "atlanırsa nereye" bilgisini tutar."""
    nodes = []

    def walk(items):
        index = len(nodes)
        lo = np.min([bounds[i][0] for i in items], axis=0)
        hi = np.max([bounds[i][1] for i in items], axis=0)
        nodes.append(None)
        if len(items) > 1:
            centers = np.array([bounds[i][0] + bounds[i][1] for i in items])
            axis = int(np.argmax(centers.max(axis=0) - centers.min(axis=0)))
            items = [items[k] for k in np.argsort(centers[:, axis], kind="stable")]
            best, cut = 1e18, 1                                                      # en küçük toplam yüzeyi veren bölme
            area = lambda part: (lambda e: e[0] * e[1] + e[1] * e[2] + e[0] * e[2])(
                np.max([bounds[i][1] for i in part], axis=0) - np.min([bounds[i][0] for i in part], axis=0))
            for k in range(1, len(items), max(1, len(items) // 24)):
                cost = area(items[:k]) * k + area(items[k:]) * (len(items) - k)
                if cost < best:
                    best, cut = cost, k
            walk(items[:cut])
            walk(items[cut:])
        nodes[index] = [(*lo, len(nodes)), (*hi, items[0] if len(items) == 1 else -1)]
    walk(list(range(len(bounds))))
    return nodes


# =====================================================================
# EŞYALAR
# =====================================================================
def room(s, variant):
    s.group("duvar")
    teal = (.050, .150, .170)
    wx0, wx1, wy0, wy1 = -.74, .74, 1.12, 2.50                                       # pencere boşluğu
    wall = dict(rough=.85, mat=WALL, obj=1)
    for x0, x1, y0, y1 in ((-4.3, wx0, .95, 3.2), (wx1, 4.3, .95, 3.2), (wx0, wx1, .95, wy0), (wx0, wx1, wy1, 3.2)):
        s.box(((x0 + x1) / 2, (y0 + y1) / 2, -.06), (x1 - x0, y1 - y0, .12), teal, **wall)
    for side in (-1, 1):
        s.box((side * 4.3, 2.05, 3.8), (.12, 2.3, 7.8), teal, rough=.85, mat=WALL, obj=2 + side)
        s.box((side * 4.28, .47, 3.8), (.12, .96, 7.8), RED_WOOD, rough=.45, mat=WOOD, obj=5 + side)
    s.box((0, .47, -.04), (8.6, .96, .12), RED_WOOD, rough=.45, mat=WOOD, obj=8)
    s.box((0, 1.6, 7.7), (8.8, 3.4, .12), (.05, .10, .11), rough=.9)
    s.box((0, 3.26, 3.8), (8.8, .12, 8), (.07, .085, .10), rough=.9)
    s.box((0, -.05, 3.8), (8.8, .1, 8), (.34, .165, .075), rough=.34, mat=FLOOR)
    s.group("lambri")
    s.box((0, .965, .035), (8.6, .05, .07), DARK_WOOD, rough=.35, mat=WOOD, bevel=.012)
    s.box((0, .08, .03), (8.6, .16, .05), DARK_WOOD, rough=.4, mat=WOOD, bevel=.01)
    s.box((0, 3.12, .05), (8.6, .12, .1), DARK_WOOD, rough=.4, mat=WOOD, bevel=.02)
    for i in range(22):
        x = -4.1 + i * .39
        s.box((x, .52, .022), (.30, .66, .02), RED_WOOD, rough=.4, mat=WOOD, bevel=.018)
    s.group("hali")
    s.box((.1, .012, 3.35), (3.9, .02, 2.7), (1, 1, 1), rough=.95, mat=CLOTH, tex=s.tex("hali", dokular.rug), face=2)

    s.group("pencere")
    s.box((-.05, 1.86, -.95), (3.1, 1.94, .02), (0, 0, 0), emit=(1.05, 1.0, .95), tex=s.tex("sehir", dokular.city))
    frame = dict(rough=.4, mat=WOOD, bevel=.012)
    for x in (wx0 - .04, wx1 + .04):
        s.box((x, 1.81, .02), (.10, 1.56, .10), DARK_WOOD, **frame)
    for y in (wy0 - .04, wy1 + .04):
        s.box((0, y, .02), (1.66, .10, .12), DARK_WOOD, **frame)
    s.box((0, wy0 - .1, .09), (1.76, .05, .24), DARK_WOOD, **frame)
    s.box((0, 1.81, -.02), (.045, 1.4, .05), DARK_WOOD, **frame)
    s.box((0, 1.95, -.02), (1.5, .045, .05), DARK_WOOD, **frame)
    for i in range(9):                                                                # jaluzi: yarıya kadar inik
        s.box((0, 2.46 - i * .055, .03), (1.46, .004, .046), (.80, .74, .60), rough=.6, turn=rot(x=24))
    for x in (-.5, .5):
        s.rod((x, 2.22, .03), .003, .56, (.8, .75, .6))
    s.lamp((3.0, 5.4, -4.6), .42, (70, 92, 130), visible=False)                        # ay ışığı

    s.group("tavan_lambasi")
    s.rod((.1, 2.98, 2.3), .008, .5, (.03, .03, .03))
    s.rod((.1, 2.70, 2.3), .30, .17, (.06, .30, .26), top=.07, open_=True, rough=.3, mat=PAINT)
    s.lamp((.1, 2.66, 2.3), .055, (560, 400, 240))
    s.lamp((-1.6, 2.9, 5.6), .50, (4.6, 4.3, 4.6), visible=False)                    # izleyenin arkasındaki yumuşak ışık
    s.lamp((2.6, 2.9, 3.4), .30, (6.5, 5.4, 4.4), visible=False)
    s.group("tabela", (0, 2.80, .05))
    s.box((0, 0, 0), (2.02, .36, .05), (.02, .02, .03), rough=.4, bevel=.015)
    s.box((0, 0, .028), (1.96, .31, .004), (0, 0, 0), emit=(3.4, 3.4, 3.4), tex=s.tex("neon", dokular.neon))


def board(s, variant):
    s.group("pano", (-2.1, 1.86, .035))
    w, h = 1.75, 1.09
    s.box((0, 0, 0), (w, h, .03), (.56, .34, .17), rough=.95, mat=CORK, bevel=0,
          tex=s.tex("pano_bos" if variant == "investigation" else "pano", lambda: dokular.cork(variant != "investigation")))
    f = .055
    for y in (-1, 1):
        s.box((0, y * (h / 2 + f / 2 - .008), .015), (w + f * 2 - .016, f, .06), DESK_WOOD, rough=.35, mat=WOOD, bevel=.014)
    for x in (-1, 1):
        s.box((x * (w / 2 + f / 2 - .008), 0, .015), (f, h, .06), DESK_WOOD, rough=.35, mat=WOOD, bevel=.014)


def chalkboard(s, variant):
    s.group("tahta", (1.50, 1.90, .035))
    w, h = 1.24, .80
    s.box((0, 0, 0), (w, h, .03), (.03, .06, .05), rough=.75,
          tex=s.tex("tahta_bos" if variant == "data_structures" else "tahta", lambda: dokular.chalk(variant != "data_structures")))
    f = .045
    for y in (-1, 1):
        s.box((0, y * (h / 2 + f / 2 - .006), .012), (w + f * 2 - .012, f, .05), DESK_WOOD, rough=.35, mat=WOOD, bevel=.012)
    for x in (-1, 1):
        s.box((x * (w / 2 + f / 2 - .006), 0, .012), (f, h, .05), DESK_WOOD, rough=.35, mat=WOOD, bevel=.012)
    s.box((0, -h / 2 - .035, .06), (w * .8, .015, .07), DESK_WOOD, rough=.4, mat=WOOD)
    for x, c in ((-.2, (.9, .9, .86)), (-.1, (.95, .8, .3)), (.05, (.9, .4, .4))):
        s.rod((x, -h / 2 - .022, .065), .007, .07, c, turn=rot(z=90))
    s.box((.3, -h / 2 - .012, .065), (.12, .03, .045), (.5, .36, .2), rough=.8)


def showcase(s, variant):
    """Koleksiyon vitrini."""
    s.group("vitrin", (1.50, 0, .30))
    w, h, d = 1.24, 1.16, .44
    s.box((0, .13, 0), (w, .26, d), DARK_WOOD, rough=.35, mat=WOOD, bevel=.015)
    s.box((0, h, 0), (w + .04, .04, d + .04), DARK_WOOD, rough=.35, mat=WOOD, bevel=.012)
    s.box((0, .70, -d / 2 + .01), (w, .9, .02), (.17, .022, .032), rough=.9, mat=CLOTH)
    for x in (-1, 1):
        for z in (-1, 1):
            s.box((x * (w / 2 - .015), .70, z * (d / 2 - .015)), (.03, .9, .03), BRASS, rough=.25, mat=METAL)
    s.box((0, .70, 0), (w - .04, .012, d - .04), (.62, .82, .80), rough=.05, mat=GLASS)
    s.box((0, .268, 0), (w - .04, .012, d - .04), (.17, .022, .032), rough=.9, mat=CLOTH)
    s.box((0, 1.10, .12), (w - .2, .02, .04), (0, 0, 0), emit=(5, 3.7, 2.2))
    s.box((0, .13, d / 2 + .004), (.62, .085, .006), (1, 1, 1), rough=.4, tex=s.tex("vitrin_yazi", lambda: dokular.glass_label("KOLEKSİYON")))
    if variant != "collection":
        s.box((0, .70, d / 2 - .004), (w - .06, .88, .006), (.95, .97, .97), rough=.02, mat=GLASS)
        for x, y, kind in ((-.40, .706, 0), (0, .706, 1), (.40, .706, 0), (-.42, .274, 2), (-.12, .274, 0), (.16, .274, 2), (.44, .274, 1)):
            if kind == 0:                                                             # kupa
                s.rod((x, y + .02, 0), .055, .04, DARK_WOOD, rough=.3, mat=WOOD)
                s.rod((x, y + .07, 0), .012, .07, BRASS, rough=.2, mat=METAL)
                s.rod((x, y + .15, 0), .022, .10, BRASS, top=.062, rough=.2, mat=METAL)
            elif kind == 1:                                                           # cam fanusta yıldız
                s.rod((x, y + .02, 0), .09, .04, DARK_WOOD, rough=.3, mat=WOOD)
                s.box((x, y + .14, 0), (.10, .10, .03), YELLOW_LIN, rough=.3, turn=rot(z=45), bevel=.01)
                s.box((x, y + .14, 0), (.10, .10, .03), YELLOW_LIN, rough=.3, bevel=.01)
            else:
                s.box((x, y + .15, -.04), (.19, .28, .012), (1, 1, 1), rough=.3, turn=rot(x=-9),
                      tex=s.tex(f"kapak{int(x * 10)}", lambda: dokular.comic_cover((20, 110, 170) if x < 0 else (190, 40, 110), "NO. 1", 3)))
    s.lamp((0, 1.04, .13), .03, (34, 25, 15), visible=False)
    if variant == "collection":
        s.lamp((.2, .62, .95), .08, (26, 20, 14), visible=False)


YELLOW_LIN = (.95, .62, .04)
BOOK_COLORS = [(.45, .03, .03), (.03, .11, .33), (.60, .33, .03), (.04, .22, .12), (.22, .05, .22), (.55, .50, .38),
               (.05, .05, .07), (.02, .24, .30), (.50, .12, .02)]


def shelf(s, variant):
    s.group("kitaplik", (3.22, 0, .22))
    w, h, d, t = 1.80, 2.80, .40, .035
    for x in (-1, 1):
        s.box((x * (w / 2 - t / 2), h / 2, 0), (t, h, d), RED_WOOD, rough=.35, mat=WOOD, bevel=.008)
    s.box((0, h / 2, -d / 2 + .01), (w, h, .02), DARK_WOOD, rough=.6, mat=WOOD)
    s.box((0, h + .02, 0), (w + .08, .06, d + .06), RED_WOOD, rough=.35, mat=WOOD, bevel=.018)
    levels = [.10, .46, .82, 1.18, 1.54, 1.90, 2.26, 2.62]
    for y in levels:
        s.box((0, y, 0), (w - t * 2, .028, d - .01), RED_WOOD, rough=.35, mat=WOOD, bevel=.006)
    if variant == "library":
        s.lamp((-.55, 1.62, 1.15), .12, (15, 12, 8.4), visible=False)
        s.lamp((.6, 1.05, 1.15), .12, (12, 9.6, 6.8), visible=False)
        return
    rng = random.Random(21)
    for row, y in enumerate(levels[:-1]):
        s.group(f"kitaplar{row}", (3.22, 0, .22))
        x = -w / 2 + t + .015
        while x < w / 2 - t - .05:
            roll = rng.random()
            if roll < .10 and x < w / 2 - .30:                                        # kapağı görünen çizgi roman
                tint = rng.choice(((200, 36, 28), (20, 100, 180), (240, 150, 20), (30, 130, 90), (130, 50, 150)))
                title = rng.choice(("GECE", "NO. 7", "ŞİMŞEK", "GİZEM", "KAHRAMAN"))
                s.box((x + .10, y + .145, .10), (.185, .262, .012), (1, 1, 1), rough=.3, turn=rot(x=-10),
                      tex=s.tex(f"kapak_{tint}_{title}", lambda: dokular.comic_cover(tint, title, row)))
                x += .22
                continue
            if roll < .16:
                x += rng.uniform(.04, .10)
                continue
            bw, bh = rng.uniform(.018, .048), rng.uniform(.22, .305)
            lean = rot(z=rng.choice((0, 0, 0, 0, 0, 0, -7)))
            s.box((x + bw / 2, y + .014 + bh / 2, .06 + rng.uniform(-.02, .02)), (bw, bh, .21), rng.choice(BOOK_COLORS),
                  rough=.45, mat=SPINE, bevel=.004, turn=lean)
            x += bw + .002 + (.02 if lean[0, 1] else 0)


def cabinet(s, variant):
    """Olay dosyalarının dolabı."""
    opened = variant == "events"
    s.group("dolap", (-2.28, 0, .34))
    w, h, d = 1.24, .98, .56
    green = (.085, .175, .120)
    if opened:                                                                        # üstü açık: çekmecenin içi görünür
        for x in (-1, 1):
            s.box((x * (w / 2 - .01), h / 2, 0), (.02, h, d), green, rough=.4, mat=PAINT)
        s.box((0, h / 2, -d / 2 + .01), (w, h, .02), green, rough=.4, mat=PAINT)
    else:
        s.box((0, h / 2, 0), (w, h, d), green, rough=.4, mat=PAINT, bevel=.012)
    names = ("OLAYLAR", "1938 - 1989", "1990 - ...")
    for i, name in enumerate(names):
        y, out = h - .18 - i * .315, .46 if opened and i == 0 else 0
        s.box((0, y, d / 2 + .012 + out), (w - .05, .29, .025), (.10, .205, .14), rough=.35, mat=PAINT, bevel=.012)
        s.box((0, y + .035, d / 2 + .028 + out), (.30, .085, .008), BRASS, rough=.3, mat=METAL)
        s.box((0, y + .035, d / 2 + .034 + out), (.26, .065, .004), (1, 1, 1), rough=.6, tex=s.tex("etiket" + name, lambda: dokular.drawer_label(name)))
        s.box((0, y - .055, d / 2 + .045 + out), (.18, .018, .03), BRASS, rough=.22, mat=METAL, bevel=.006)
        if out:
            for x in (-1, 1):
                s.box((x * (w / 2 - .045), y - .02, d / 2 - .02), (.012, .22, .94), (.07, .14, .10), rough=.5, mat=PAINT)
            s.box((0, y - .13, d / 2 - .02), (w - .09, .012, .94), (.05, .10, .07), rough=.7, mat=PAINT)
    if opened:
        s.lamp((-.3, 2.1, 1.2), .12, (22, 17, 12), visible=False)
        s.lamp((.4, 1.9, 1.3), .12, (16, 13, 10), visible=False)
        return
    s.group("dolap_ustu", (-2.28, .98, .34))                                          # üstünde dosya yığını ve kutu
    for i, c in enumerate(((.75, .55, .28), (.70, .50, .25), (.78, .60, .33), (.16, .25, .50), (.76, .56, .30))):
        s.box((-.36, .012 + i * .02, 0), (.34, .016, .25), c, rough=.8, mat=PAPER, turn=rot(y=(i * 37) % 13 - 6))
    s.rod((.28, .010, 0), .20, .016, (.26, .17, .10), rough=.8, mat=CLOTH)            # dedektif şapkası
    s.rod((.28, .085, 0), .115, .14, (.28, .185, .11), top=.092, rough=.8, mat=CLOTH)
    s.rod((.28, .036, 0), .1175, .036, (.04, .02, .02), top=.113, rough=.6)


def fuse_box(s, variant):
    """Ayar kutusu."""
    s.group("ayar", (-.99, 1.80, .05))
    w, h = .31, .46
    s.box((0, 0, 0), (w, h, .09), (.40, .42, .40), rough=.38, mat=PAINT, bevel=.012)
    if variant == "settings":
        s.box((0, 0, .046), (w - .03, h - .03, .004), (.30, .33, .32), rough=.5, mat=PAINT)
        for x in (-1, 1):
            for y in (-1, 1):
                s.ball((x * (w / 2 - .008), y * (.093), .046), .0035, STEEL, rough=.3, mat=METAL)
        return
    s.box((0, .105, .048), (.17, .17, .006), (1, 1, 1), rough=.5, tex=s.tex("kadran", dokular.dial))
    for i, x in enumerate((-.09, -.03, .03, .09)):
        s.box((x, -.045, .05), (.032, .07, .014), (.04, .04, .04), rough=.4)
        s.box((x, -.035 if i % 2 else -.058, .066), (.016, .03, .02), (.75, .06, .03) if i % 2 else (.85, .80, .7), rough=.35, bevel=.004)
    for x, c in ((-.07, (.1, 5, 1.2)), (0, (6, 2.4, .1)), (.07, (6, .3, .15))):
        s.ball((x, -.15, .052), .015, c, emit=c)
    s.rod((0, .55, -.01), .012, .64, STEEL, rough=.3, mat=METAL)


def arcade(s, variant):
    s.group("atari", (-3.46, 0, .86), rot(y=22))
    w = .80
    side = s.tex("atari_yan", dokular.cabinet_side)
    for x in (-1, 1):
        s.box((x * w / 2, .46, 0), (.035, .92, .80), (.02, .08, .30), rough=.35, tex=side, face=4, bevel=.006)
        s.box((x * w / 2, 1.38, -.09), (.035, .94, .60), (.02, .08, .30), rough=.35, tex=side, face=4, bevel=.006)
    s.box((0, .44, -.04), (w - .03, .88, .68), (.015, .015, .025), rough=.45)
    s.box((0, 1.36, -.24), (w - .03, .92, .30), (.012, .012, .02), rough=.5)
    s.box((0, 1.86, -.09), (w + .03, .03, .62), (.02, .02, .03), rough=.4, bevel=.01)
    tilt = rot(x=-11)
    s.box((0, 1.27, -.035), (w - .04, .56, .04), (.012, .012, .016), rough=.3, turn=tilt, bevel=.01)
    if variant == "arcade":
        s.box((0, 1.27, -.012), (.68, .425, .01), (.010, .012, .022), rough=.12, turn=tilt, bevel=.03)
        s.lamp((-.2, 1.9, .9), .06, (120, 84, 104), visible=False)
        s.lamp((.3, 1.2, 1.1), .06, (46, 50, 92), visible=False)
    else:
        s.box((0, 1.27, -.012), (.68, .425, .01), (0, 0, 0), rough=.1, turn=tilt, emit=(2.6, 2.6, 2.9), tex=s.tex("atari", dokular.arcade_screen))
    s.box((0, 1.70, .12), (w - .03, .20, .10), (0, 0, 0), emit=(4.2, 4.2, 4.2), tex=s.tex("tabela", dokular.marquee))
    s.box((0, .93, .27), (w - .03, .05, .34), (.02, .02, .03), rough=.3, turn=rot(x=12), bevel=.015)
    s.rod((-.22, 1.00, .27), .008, .12, STEEL, rough=.25, mat=METAL)
    s.ball((-.22, 1.07, .27), .028, (.8, .03, .02), rough=.15)
    for i, c in enumerate(((.95, .62, .04), (.02, .35, .8), (.1, .6, .2), (.85, .05, .04), (.9, .9, .85), (.7, .1, .5))):
        s.rod((.04 + i % 3 * .10, .966 - (i // 3) * .016, .22 + (i // 3) * .09), .027, .022, c, rough=.2, turn=rot(x=12))
    s.box((0, .42, .305), (.34, .36, .012), (.05, .05, .06), rough=.35, bevel=.01)
    for x in (-.07, .07):
        s.box((x, .48, .315), (.05, .07, .01), (.5, .03, .02), rough=.3, emit=(1.2, .1, .05))


def television(s, variant):
    s.group("sehpa", (2.72, 0, 2.15), rot(y=-24))
    s.box((0, .50, 0), (.78, .04, .52), DARK_WOOD, rough=.35, mat=WOOD, bevel=.01)
    for x in (-1, 1):
        for z in (-1, 1):
            s.rod((x * .34, .24, z * .21), .016, .48, DARK_WOOD, top=.024, rough=.4, mat=WOOD)
    s.group("tv", (2.72, .52, 2.15), rot(y=-24))
    s.box((0, .28, -.02), (.70, .52, .40), (.33, .12, .045), rough=.3, mat=WOOD, bevel=.03)
    s.box((-.075, .28, .185), (.50, .42, .02), (.02, .02, .02), rough=.25, bevel=.02)
    s.box((-.075, .285, .198), (.45, .35, .006), (0, 0, 0), emit=(1.9, 1.9, 1.9) if variant != "doom" else (.5, .5, .5),
          rough=.08, tex=s.tex("tv", dokular.tv_screen))
    for y in (.40, .29):
        s.rod((.26, y, .19), .032, .03, BRASS, rough=.25, mat=METAL, turn=rot(x=90))
    for i in range(5):
        s.box((.26, .13 + i * .02, .184), (.09, .008, .006), (.02, .02, .02))
    for side in (-1, 1):
        s.rod((side * .11, .74, -.04), .004, .46, STEEL, rough=.2, mat=METAL, turn=rot(z=-side * 27))
        s.ball((side * .215, .945, -.04), .011, STEEL, rough=.2, mat=METAL)
    s.ball((0, .55, -.04), .05, (.02, .02, .02), rough=.3)


DESK_Y = .785


def desk(s, variant):
    s.group("masa", (.10, 0, 2.95))
    s.box((0, .76, 0), (2.50, .05, 1.06), DESK_WOOD, rough=.28, mat=WOOD, bevel=.014)
    s.box((0, .36, -.40), (2.2, .70, .03), RED_WOOD, rough=.4, mat=WOOD)
    for x in (-.94, .94):
        s.box((x, .365, 0), (.50, .73, .92), RED_WOOD, rough=.35, mat=WOOD, bevel=.012)
        for i in range(3):
            s.box((x, .60 - i * .22, .465), (.44, .195, .02), DESK_WOOD, rough=.32, mat=WOOD, bevel=.012)
            s.rod((x, .60 - i * .22, .485), .016, .03, BRASS, rough=.2, mat=METAL, turn=rot(x=90))


def globe(s, variant):
    s.group("kure", (-.74, DESK_Y, 2.80))
    r, cy = .215, .36
    s.rod((0, .015, 0), .13, .03, DARK_WOOD, rough=.3, mat=WOOD)
    s.rod((0, .07, 0), .022, .10, BRASS, rough=.2, mat=METAL)
    tilt = rot(z=-18)
    n = 40
    for i in range(n):                                                                # pirinç yay
        a = math.radians(96 + i / (n - 1) * 168)
        s.box(tuple(np.array([0, cy, 0]) + tilt @ np.array([math.cos(a), math.sin(a), 0]) * (r + .024)), (.030, .012, .020), BRASS,
              rough=.22, mat=METAL, turn=rot(z=-18 + math.degrees(a) + 90), obj=900)
    for side in (-1, 1):
        s.rod(tuple(np.array([0, cy, 0]) + tilt @ np.array([0, side * (r + .02), 0])), .010, .05, BRASS, rough=.2, mat=METAL, turn=tilt)
    if variant == "relationship_map":
        s.lamp((.75, .95, .75), .10, (13, 9.5, 6), visible=False)
    else:
        s.ball((0, cy, 0), r, (1, 1, 1), rough=.22, tex=s.tex("dunya", dokular.globe_map), turn=rot(z=-18) @ rot(y=-25))


def desk_lamp(s, variant):
    s.group("lamba", (1.08, DESK_Y, 2.66))
    green = (.02, .26, .14)
    s.rod((0, .012, 0), .085, .024, BRASS, top=.075, rough=.25, mat=METAL)
    s.rod((0, .19, 0), .009, .36, BRASS, rough=.2, mat=METAL)
    s.rod((-.03, .41, .02), .135, .11, green, top=.045, open_=True, rough=.12, turn=rot(z=-8))
    s.lamp((-.03, .395, .02), .028, (330, 225, 118))


def diary_book(s, variant):
    big = variant == "history"
    s.group("gunluk", (.16 if not big else .10, DESK_Y, 3.10 if not big else 2.95), None if big else rot(y=4))
    w, d = (.52, .35) if not big else (.80, .54)
    s.box((0, .008, 0), (w + .03, .014, d + .025), (.28, .035, .03), rough=.5, bevel=.004)
    s.box((0, .022, 0), (w, .014, d), (1, 1, 1), rough=.7, mat=PAPER, tex=s.tex("gunluk_bos" if big else "gunluk", lambda: dokular.diary(not big)), face=2)
    if not big:
        s.box((w * .03, .030, d * .40), (.012, .003, d * .5), (.7, .02, .02), rough=.6)
        s.rod((w / 2 + .05, .010, .02), .006, .17, (.04, .05, .10), rough=.2, turn=rot(x=90) @ rot(z=14))


def dossier(s, variant):
    """Açık karton dosya (karakter, çizgi roman ve olay ayrıntıları bunun üstünde gösterilir)."""
    s.group("dosya", (.10, DESK_Y, 2.95))
    card = (.64, .43, .19)
    for side in (-1, 1):
        s.box((side * .216, .006 + (.002 if side > 0 else 0), 0), (.43, .006, .56), card, rough=.85, mat=PAPER, bevel=.003)
    s.box((.30, .006, -.288), (.16, .006, .03), card, rough=.85, mat=PAPER, bevel=.003)
    s.box((0, .012, 0), (.006, .004, .56), (.40, .25, .10), rough=.9)
    s.rod((-.50, .012, .16), .006, .17, (.04, .05, .10), rough=.2, turn=rot(x=90) @ rot(z=-12))


def card_box(s, variant):
    """Karakter kartotek kutusu."""
    s.group("kartotek", (.72, DESK_Y, 3.00), rot(y=-12))
    w, d = .34, .25
    for x in (-1, 1):
        s.box((x * w / 2, .07, 0), (.012, .14, d), DESK_WOOD, rough=.35, mat=WOOD, bevel=.003)
    s.box((0, .06, d / 2), (w + .012, .12, .012), DESK_WOOD, rough=.35, mat=WOOD, bevel=.003)
    s.box((0, .09, -d / 2), (w + .012, .18, .012), DESK_WOOD, rough=.35, mat=WOOD, bevel=.003)
    s.box((0, .005, 0), (w, .01, d), DARK_WOOD)
    s.box((0, .06, d / 2 + .008), (.13, .04, .004), BRASS, rough=.3, mat=METAL)
    tints = ((200, 36, 28), (20, 100, 180), (120, 60, 160), (30, 130, 90), (230, 140, 20), (200, 36, 28), (20, 100, 180))
    names = ("KAHRAMAN", "DEDEKTİF", "GİZEM", "GÖLGE", "ŞİMŞEK", "KAPTAN", "GEZGİN")
    for i, (tint, name) in enumerate(zip(tints, names)):
        s.box((.0, .115 + (6 - i) * .010, .085 - i * .030), (.30, .205, .003), (1, 1, 1), rough=.5, turn=rot(x=-13),
              tex=s.tex("kart" + name, lambda: dokular.index_card(tint, name)))


def desk_things(s, variant):
    s.group("kahve", (-.28, DESK_Y, 2.68))
    s.rod((0, .045, 0), .038, .09, (.80, .10, .05), top=.042, rough=.18)
    s.rod((0, .0885, 0), .036, .004, (.05, .02, .01), rough=.1)
    s.group("gazete", (-.36, DESK_Y, 3.20), rot(y=15))
    s.box((0, .006, 0), (.26, .010, .36), (1, 1, 1), rough=.85, mat=PAPER, tex=s.tex("gazete", dokular.newspaper), face=2)
    s.group("buyutec", (-.06, DESK_Y, 3.33), rot(y=52))
    s.rod((0, .030, 0), .062, .014, BRASS, open_=True, rough=.2, mat=METAL)
    s.rod((0, .030, 0), .056, .014, BRASS, open_=True, rough=.2, mat=METAL)
    s.rod((0, .030, 0), .056, .004, (.86, .96, .97), rough=.02, mat=GLASS)
    s.rod((.125, .022, 0), .011, .13, (.30, .03, .02), rough=.2, turn=rot(z=90))
    s.group("yigin", (-1.02, DESK_Y, 3.22), rot(y=9))
    for i, c in enumerate(((20, 100, 180), (240, 150, 20), (30, 130, 90), (200, 36, 28))):
        s.box((0, .006 + i * .011, 0), (.185, .010, .27), (1, 1, 1), rough=.35, turn=rot(y=(i * 53) % 17 - 8),
              tex=s.tex(f"yigin{i}", lambda: dokular.comic_cover(c, ("GİZEM", "GECE", "NO. 7", "KAHRAMAN")[i], i)), face=2)


def decor(s, variant):
    s.group("afis_sag", (4.225, 1.95, 2.6), rot(y=-90))
    s.box((0, 0, 0), (.80, 1.14, .02), (1, 1, 1), rough=.5, tex=s.tex("afis", lambda: dokular.poster("nobet")))
    for x, y, w, h in ((0, .59, .88, .05), (0, -.59, .88, .05), (-.42, 0, .05, 1.2), (.42, 0, .05, 1.2)):
        s.box((x, y, .01), (w, h, .04), DARK_WOOD, rough=.3, mat=WOOD, bevel=.01)
    s.group("afis_sol", (-4.225, 1.9, 2.75), rot(y=90))
    s.box((0, 0, 0), (.72, 1.02, .01), (1, 1, 1), rough=.6, tex=s.tex("kayip", lambda: dokular.poster("kayip")))
    s.group("yer", (2.05, 0, 3.55), rot(y=-18))                                       # yerdeki kutu ve çizgi romanlar
    s.box((0, .15, 0), (.46, .30, .34), (.46, .30, .15), rough=.9, mat=PAPER, bevel=.004)
    for i in range(9):
        s.box((-.18 + i * .045, .32, .0), (.012, .22, .28), BOOK_COLORS[i % 9], rough=.4, turn=rot(z=(i * 31) % 9 - 4))


# =====================================================================
# SAHNE VE KAMERALAR
# =====================================================================
HUB = dict(eye=(.0, 1.74, 6.72), look=(.0, 1.36, 1.0), fov=67.5)
# Bölüm -> kameranın uçup duracağı yer (focus: netlik uzaklığı, aperture: arka plan bulanıklığı)
VIEWS = {
    "investigation": dict(eye=(-2.1, 1.86, 1.62), look=(-2.1, 1.86, 0), fov=60),
    "data_structures": dict(eye=(1.50, 1.90, 1.20), look=(1.50, 1.90, 0), fov=58),
    "library": dict(eye=(3.22, 1.37, 1.97), look=(3.22, 1.37, 0), fov=62),
    "collection": dict(eye=(1.50, .75, 1.64), look=(1.50, .70, 0), fov=52),
    "events": dict(eye=(-2.28, 1.92, 2.02), look=(-2.28, .84, .62), fov=48),
    "settings": dict(eye=(-.99, 1.80, .50), look=(-.99, 1.80, 0), fov=52),
    "arcade": dict(eye=None, look=None, fov=50),
    "doom": dict(eye=None, look=None, fov=46),
    "comicverse": dict(eye=(.10, 1.09, 3.78), look=(.10, .90, 2.6), fov=58, aperture=.012, focus=.80),
    "relationship_map": dict(eye=(-.74, 1.19, 3.72), look=(-.74, 1.145, 2.80), fov=56, aperture=.010, focus=.90),
    "history": dict(eye=(.10, 1.70, 2.975), look=(.10, .78, 2.95), fov=52),
    "dashboard": dict(eye=(.10, 1.62, 2.975), look=(.10, .78, 2.95), fov=55),
    "dossier": dict(eye=(.10, 1.70, 2.975), look=(.10, .78, 2.95), fov=55),
}


def facing(origin, turn, at, distance, tilt=0.0):
    """Dönük bir eşyanın yüzeyine dik bakan kamera."""
    basis = turn @ rot(x=tilt)
    target = np.array(origin, float) + turn @ np.array(at, float)
    return tuple(target + basis @ np.array([0, 0, distance])), tuple(target)


VIEWS["arcade"]["eye"], VIEWS["arcade"]["look"] = facing((-3.46, 0, .86), rot(y=22), (0, 1.27, -.01), .80, -11)
VIEWS["doom"]["eye"], VIEWS["doom"]["look"] = facing((2.72, .52, 2.15), rot(y=-24), (-.075, .285, .2), .55)


# Yakın çekimde içeriğin çizileceği düz yüzeyler: dört köşe (sol üst, sağ üst, sağ alt, sol alt), metre
SURFACES = {
    "investigation": [(-2.965, 2.395, .06), (-1.235, 2.395, .06), (-1.235, 1.325, .06), (-2.965, 1.325, .06)],
    "data_structures": [(.885, 2.295, .06), (2.115, 2.295, .06), (2.115, 1.505, .06), (.885, 1.505, .06)],
    "library": [[(2.355, y, .40), (4.085, y, .40)] for y in (1.554, 1.194, .834)],        # rafların ön kenarı
    "shelf_back": [[(2.355, y, .04), (4.085, y, .04)] for y in (1.554, 1.194, .834)],
    "collection": [[(.90, .708, .42), (2.10, .708, .42)], [(.90, .276, .42), (2.10, .276, .42)]],
    "globe": [(-.74, 1.145, 2.80), .215],
    "drawer": [(-2.855, .955, .12), (-1.705, .955, .12), (-1.705, .955, 1.06), (-2.855, .955, 1.06)],
    "history": [(-.30, .815, 2.68), (.50, .815, 2.68), (.50, .815, 3.22), (-.30, .815, 3.22)],
    "dossier": [(-.331, .795, 2.67), (.531, .795, 2.67), (.531, .795, 3.23), (-.331, .795, 3.23)],
    "tv": [[2.72, .52, 2.15], -24, [-.075, .285, .203], [.45, .35]],
    "arcade": [[-3.46, 0, .86], 22, [0, 1.27, -.006], [.68, .425]],
}


def build(variant="oda", atlas=None):
    s = Scene(atlas or dokular.Atlas())
    room(s, variant)
    board(s, variant)
    chalkboard(s, variant)
    showcase(s, variant)
    shelf(s, variant)
    cabinet(s, variant)
    fuse_box(s, variant)
    arcade(s, variant)
    desk(s, variant)
    television(s, variant)
    decor(s, variant)
    clear_desk = variant in ("comicverse", "history", "dossier", "dashboard")
    if variant not in ("events", "library", "collection", "comicverse", "history", "dossier", "dashboard"):
        globe(s, variant)
    if variant not in ("collection",):
        desk_lamp(s, variant)
    if variant == "history":
        diary_book(s, variant)
    elif variant == "dossier":
        dossier(s, variant)
    elif not clear_desk and variant != "relationship_map":
        diary_book(s, variant)
        card_box(s, variant)
        desk_things(s, variant)
    return s
