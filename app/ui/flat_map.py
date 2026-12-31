"""
flat_map.py — İlişki ağının düz haritası: masaya serilmiş dünya haritası (relationship_map.py'nin ikinci görünümü).

Harita, çizgiler, portreler ve yazılar tek bir resimde birleştirilir (Pillow). Hareket sürerken resim doğrudan pencereye
basılır (office.Painter); durunca Tk'ye yalnızca değişen yerleri gider (office.Floor).

    Zemin   : ülkeler (app/core/world_map.py). Tam çizimi uzun sürdüğü için yan iş parçacığında ve ekrandan büyük yapılır:
              kaydırırken içinden kesilir, yakınlaştırırken gerilir, yenisi hazır olunca yerini alır (bkz. Ground)
    Ağ      : yer iğneleri, ilişki yayları, haleler
    Kişiler : aynı yerdeki karakterler o yerin iğnesinin çevresine dizilir; yakınlaştırınca kümeler açılır

Nabız halkası ve çizgilerde akan ışık noktaları tuval öğesidir: harita yeniden çizilmeden kıpırdarlar.
Tekerlek: yakınlaştır, sürükle: kaydır, tıkla: seç, çift tıkla: dosyasını aç.
"""

import math
import threading
import time
from functools import lru_cache

from PIL import Image, ImageDraw

from app import config
from app.core import courtesy, images, print_art, strips, world_map
from app.ui import animation, warmup
from app.ui.office import Floor, InkCanvas, Mute, Painter
from app.ui.widgets import TEXT_GROW, TITLE_GROW

N = config.NIGHT_COLORS
GOLD = print_art.rgb(N["gold"])
WHITE, BLACK, LABEL, LABEL_EDGE = (255, 255, 255), (0, 0, 0), "#17233F", "#3D5486"
LABEL_ZOOM = 3.2           # Bu yakınlığın (tüm dünyaya göre) üstünde bütün isimler görünür
HUB_DEGREE = 8             # Bu kadar veya daha fazla bağlantısı olanların ismi hep görünür
ZOOM_STEP = 1.12           # Tekerleğin bir adımı
MIN_ZOOM, MAX_ZOOM = 0.9, 10.0
NODE_R = 12
FRAME = 13                 # kaydırırken iki kare arası (ms)
CURVE = [((1 - t) ** 2, 2 * (1 - t) * t, t * t) for t in (i / 14 for i in range(15))]          # Bézier yayının 15 noktası


# =====================================================================
# HAZIR PARÇALAR (aynı boy ve renktekiler bir kez çizilir)
# =====================================================================
@lru_cache(maxsize=1)
def _glow_mask(size=128):
    mask = Image.new("L", (size, size), 0)
    mask.putdata([int(255 * max(0.0, 1 - math.hypot(x - size / 2 + .5, y - size / 2 + .5) / (size / 2)) ** 2.2)
                  for y in range(size) for x in range(size)])
    return mask


@lru_cache(maxsize=400)
def halo(color, diameter, strength):
    """Portrenin arkasındaki yumuşak ışık halesi (ortası parlak, kenarı saydam RGBA)."""
    image = Image.new("RGBA", (diameter, diameter), color)
    image.putalpha(_glow_mask().resize((diameter, diameter), Image.BILINEAR).point([v * strength // 255 for v in range(256)]))
    return image


@lru_cache(maxsize=60)
def pin(planet, color, ocean, glow, s):
    """Yer iğnesi; uzaydaki yerler küçük bir gezegendir."""
    k, n = 4, int(24 * s) + 1
    img, c = Image.new("RGBA", (n * k, n * k), color + (0,)), n * k / 2
    draw = ImageDraw.Draw(img)

    def oval(rx, ry, fill, line):
        draw.ellipse((c - rx * s * k, c - ry * s * k, c + rx * s * k, c + ry * s * k), fill=fill, outline=color + (255,) if line else None,
                     width=round(line * s * k))
    if planet:
        oval(6.7, 6.7, print_art.mix(glow, ocean, .35) + (255,), 1.5)
        oval(11.6, 3.6, None, 1.2)
    else:
        oval(5.5, 5.5, ocean + (255,), 2)
        oval(1.5, 1.5, color + (255,), 0)
    return img.resize((n, n), Image.BOX)


@lru_cache(maxsize=60)
def number(value, s):
    """Yoldaki sıra numarası: altın yuvarlak."""
    img = print_art.dot(18 * s, GOLD, LABEL, line=2 * s).copy()
    ImageDraw.Draw(img).text((img.width / 2, img.height / 2), str(value), font=print_art.font("kalin", 9 * TEXT_GROW * s + .5), fill=BLACK, anchor="mm")
    return img


@lru_cache(maxsize=20)
def tool(icon, on, s):
    """Sağ üstteki yakınlaştırma düğmesi."""
    paper = config.PALETTES["kagit"]             # (C değil: ekranda başka bir bölüm varken de çizilebilir ve saklanır)
    img = Image.new("RGB", (int(44 * s), int(41 * s)), paper["card_hover" if on else "card"])
    look = images.icon_pil(icon, int(17 * s), paper["text"])
    img.paste(look, ((img.width - look.width) // 2, (img.height - look.height) // 2), look)
    return img


def curve(x1, y1, x2, y2):
    """İki nokta arasında yukarı (kuzeye) kıvrılan yay: dünya haritasındaki uçuş rotaları gibi görünür."""
    dx, dy = x2 - x1, y2 - y1
    side = -.2 if dx > 0 else .2
    cx, cy = (x1 + x2) / 2 - dy * side, (y1 + y2) / 2 + dx * side
    return [(a * x1 + b * cx + c * x2, a * y1 + b * cy + c * y2) for a, b, c in CURVE]


def _overlaps(box, boxes):
    x0, y0, x1, y1 = box
    return any(x0 < b[2] and x1 > b[0] and y0 < b[3] and y1 > b[1] for b in boxes)


# =====================================================================
# ZEMİN
# =====================================================================
class Ground:
    """Haritanın zemini. Son çizilenler saklanır; istenen görünüm onlardan kesilir ya da (yaklaşık olarak) gerilir."""

    MARGIN, SPARE = 170, 90                      # ekranın çevresinde fazladan çizilen pay; bundan azı kalınca yenisi istenir

    def __init__(self):
        self.kept = {}                           # [VERİ YAPISI: DICTIONARY] tema -> son çizilenler [(ölçek, sol, üst, resim)]
        self.world = {}                          # tema -> bütün dünya (uzaklaşırken kenarlar boş kalmasın)
        self.asked, self.busy, self.fresh = None, False, False       # fresh: istenen zemin çizildi, daha ekrana konmadı
        self.needed = False                      # kaydırma sürüyor: istenen zemin hemen gerekli
        self.lock = threading.Lock()

    @staticmethod
    def _render(size, scale, center, theme, margin):
        w, h = size[0] + margin * 2, size[1] + margin * 2
        return scale, center[0] * scale - w / 2, center[1] * scale - h / 2, world_map.render_view(w, h, scale, center, theme)

    def render(self, size, scale, center, theme, margin=MARGIN):
        """Zemini çizer ve saklar (her temanın son üç görünümü tutulur)."""
        entry = self._render(size, scale, center, theme, margin)
        self.kept[theme] = [entry] + self.kept.get(theme, [])[:2]

    def render_world(self, size, scale, theme):
        if theme not in self.world:
            self.world[theme] = self._render(size, scale, (.5, world_map.WORLD_H / 2), theme, 0)

    def ask(self, *view, needed=False):
        """Görünümü (boy, ölçek, merkez, tema) yan iş parçacığında çizdirir. Araya yeni istek girerse yalnızca sonuncusu çizilir.
        needed: hareket sürerken de gerekli; değilse çizim hareketin bitmesini bekler."""
        self.needed, found = needed, self._find(*view)
        if found and found[3] >= self.SPARE:
            return
        with self.lock:
            self.asked = view
            if self.busy:
                return
            self.busy = True
        warmup.background(self._work)

    def _work(self):
        try:
            while True:
                if self.needed:
                    courtesy.hurry()
                courtesy.give_way()
                view = self.asked
                self.render(*view)
                self.fresh = True
                with self.lock:
                    if self.asked == view:
                        self.busy = False
                        return
        except Exception:
            self.busy = False
            raise

    def _find(self, size, scale, center, theme):
        """Tam bu ölçekte çizilmiş ve görünümü kapsayan zemin: (resim, x, y, çevresinde kalan pay) ya da None."""
        for kept_scale, x0, y0, picture in self.kept.get(theme, ()):
            if abs(kept_scale / scale - 1) < 1e-6:
                x, y = round(center[0] * scale - size[0] / 2 - x0), round(center[1] * scale - size[1] / 2 - y0)
                spare = min(x, y, picture.width - size[0] - x, picture.height - size[1] - y)
                if spare >= 0:
                    return picture, x, y, spare
        return None

    def view(self, size, scale, center, theme):
        """(resim, tam mı). Tam değilse eldekilerden gerilmiştir; tam çizim istenmelidir (bkz. ask)."""
        self.fresh = False
        if not self.kept.get(theme):             # bu tema ilk kez görünüyor: çizilmesi beklenir
            self.render(size, scale, center, theme, 0)
        found = self._find(size, scale, center, theme)
        if found:
            picture, x, y, _spare = found
            return picture.crop((x, y, x + size[0], y + size[1])), True
        return self._stretched(size, scale, center, theme), False

    def _stretched(self, size, scale, center, theme):
        """Başka yakınlıkta çizilmiş zeminler gerilir: ekranı kaplayan en yakını; o yoksa bütün dünyanın üstüne en yakını."""
        left, top, places = center[0] * scale - size[0] / 2, center[1] * scale - size[1] / 2, []
        for entry in sorted(self.kept[theme], key=lambda e: abs(math.log(e[0] / scale))):
            k, picture = scale / entry[0], entry[3]
            box = entry[1] * k - left, entry[2] * k - top, (entry[1] + picture.width) * k - left, (entry[2] + picture.height) * k - top
            places.append((entry, k, box))
        full = [place for place in places if place[2][0] <= 0 and place[2][1] <= 0 and place[2][2] >= size[0] and place[2][3] >= size[1]]
        if full:
            layers = full[:1]
        else:
            layers = places[:1]
            if theme in self.world:
                entry = self.world[theme]
                k, picture = scale / entry[0], entry[3]
                layers = [(entry, k, (entry[1] * k - left, entry[2] * k - top, (entry[1] + picture.width) * k - left,
                                      (entry[2] + picture.height) * k - top))] + layers
        out = Image.new("RGB", size, world_map.theme(theme)["ocean"])
        for (_scale, _x, _y, picture), k, (x0, y0, x1, y1) in layers:
            ax, ay, bx, by = max(0, math.ceil(x0)), max(0, math.ceil(y0)), min(size[0], int(x1)), min(size[1], int(y1))     # ekrandaki yeri
            if bx > ax and by > ay:
                part = [max(0.0, min(v, limit)) for v, limit in zip(((ax - x0) / k, (ay - y0) / k, (bx - x0) / k, (by - y0) / k), picture.size * 2)]
                out.paste(strips.resize(picture, (bx - ax, by - ay), Image.BILINEAR, part), (ax, ay))
        return out


# =====================================================================
# HARİTA
# =====================================================================
class FlatMap:
    """Verileri (yerler, seçim, BFS yolu, açık ilişki türleri) sayfadan okur: page.groups, page.selected, page.path …"""

    def __init__(self, page, master):
        self.page = page
        self.canvas = InkCanvas(master, bg="#16284C")
        self.floor, self.painter, self.ground = Floor(self.canvas), Painter(self.canvas), Ground()
        self.size, self.s = (0, 0), 1.0
        self.layouts = {}            # [VERİ YAPISI: DICTIONARY] (evren, yakınlık basamağı) -> {karakter: (x, y)}
        self.positions = {}          # karakter -> (x, y) dünya koordinatı
        self.scale, self.center = None, (.5, world_map.WORLD_H / 2)      # 1 dünya birimi kaç piksel; ekranın ortasındaki nokta
        self.goal = None             # süren yakınlaşmanın varacağı (ölçek, merkez)
        self.fresh = True            # gösterilince karakterlere sığdırılacak
        self.hover, self.nodes, self.under = None, [], None       # under: portreler konmadan önceki harita (fare gezinirken)
        self.mouse, self.person = (-1, -1), None                  # farenin son yeri; son tıklanan karakter
        self.holes, self._drag, self._anim = None, None, None     # holes None ise harita duruyor
        self._job, self._poll_job, self._began, self._loop = None, None, 0.0, None
        self.foreseen, self.rough, self.polish = [], [], None     # yakın boylar için hazırlıklar; gerilmiş portreler ve asıllarını çizen iş
        self.pulse, self.sparks = None, []
        for sequence, handler in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._move), ("<ButtonRelease-1>", self._release),
                                  ("<Double-Button-1>", self._double), ("<Motion>", self._point), ("<Leave>", self._point),
                                  ("<MouseWheel>", self._wheel)):
            self.canvas.bind(sequence, handler, add="+")

    def understudy(self, _stage):
        """Provadaki dublör: ekrana dokunmaz; hazırladığı zemin, yerleşim ve portreler asıl haritaya kalır."""
        twin = object.__new__(FlatMap)
        twin.__dict__.update(self.__dict__, canvas=Mute(), floor=Mute(), painter=None, fresh=True)
        return twin

    def rehearse(self):
        """[yan iş parçacığı] Dublörde çağrılır: karakterlere sığdırılmış harita ekransız bir kez çizilir."""
        self.scale, self.center = self._fitted([point for point, _members in self.page.groups.values()])
        self.ground.render(self.size, self.scale, self.center, self.theme)
        self.ground.render_world(self.size, self._world_scale(), self.theme)
        self.positions = self._layout(self.scale)
        self.draw()

    def close(self):
        """Sayfa siliniyor: bekleyen işler bırakılır."""
        for job in (self._job, self._poll_job):
            if job:
                self.canvas.after_cancel(job)
        self._job = self._poll_job = None

    @property
    def theme(self):
        return self.page.universe_filter.get()

    # =================================================================
    # GÖSTERİM
    # =================================================================
    def resize(self, w, h):
        """Tuvalin boyu (sayfa her çizildiğinde söyler)."""
        if (int(w), int(h)) != self.size:
            self.size, self.s = (int(w), int(h)), self.page.view.s
            self._place_tools()
            if not self.fresh:
                self.scale = self._clamped(self.scale)
                self.draw()

    def forget(self):
        """Karakterler, yerler ya da ilişkiler değişti: yerleşimler yeniden hesaplanacak."""
        self.layouts, self.fresh = {}, True

    def show(self):
        """Haritayı günceller; yeni açılıyorsa karakterlere sığdırır ve portreler iğnelerinden çıkıp yerlerine açılır."""
        if not self.fresh:
            self.draw()
            return
        self.stop()
        self.fresh = False
        self.scale, self.center = self._fitted([point for point, _members in self.page.groups.values()])
        goal, places = self._layout(self.scale), self.page.node_place
        self.canvas.configure(bg="#%02x%02x%02x" % world_map.theme(self.theme)["ocean"])
        if not self._animated():
            self.positions = goal
            self.draw()
        else:
            start = {node: places[node]["point"] for node in goal}

            def update(t):
                self.positions = self._blend(start, goal, t)
                self.draw(moving=t != 1)             # (yaylanırken t kısa süre 1'i geçer)
            self._anim = animation.tween(self.canvas, .8, update, easing=lambda t: animation.ease_out_back(t, 1.2))
        warmup.background(self.ground.render_world, self.size, self._world_scale(), self.theme)
        self._foresee()

    def stop(self):
        """Süren hareketi bitirir: harita bulunduğu yerde kalır, portreler yerlerine oturur, yol tamamlanır."""
        if self._anim and self._anim.running:
            self._anim.cancel()
            self.positions, self.page.path_reveal = self._layout(self.scale), 1.0
        self._anim = self.goal = None

    def settle(self):
        """Yarıda kalan hareketin son hâli zemine işlenir (yoksa Tk ekranı yenileyince eski kare görünürdü)."""
        if self.holes is not None:
            self.draw()

    def _animated(self):
        return animation.enabled(self.page.app) and bool(self.canvas.winfo_viewable())

    @staticmethod
    def _blend(start, goal, t):
        if t == 1:
            return goal
        middle = {}
        for node, (x, y) in goal.items():
            x0, y0 = start.get(node, (x, y))
            middle[node] = x0 + (x - x0) * t, y0 + (y - y0) * t
        return middle

    # =================================================================
    # GÖRÜNÜM: ölçek (yakınlık) ve merkez
    # =================================================================
    def _world_scale(self):
        """Bütün dünyanın sığdığı ölçek."""
        return min(self.size[0] / world_map.WORLD_W, self.size[1] / world_map.WORLD_H)

    @property
    def zoom(self):
        return self.scale / self._world_scale()

    def _clamped(self, scale):
        fit = self._world_scale()
        return min(fit * MAX_ZOOM, max(fit * MIN_ZOOM, scale))

    def _fitted(self, points):
        """Verilen iğneleri kapsayan (ölçek, merkez)."""
        (w, h), s = self.size, self.s
        if not points:
            return self._world_scale(), (.5, world_map.WORLD_H / 2)
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        pad, tools = 80 * s, 56 * s                  # kümelerin iğne çevresine açılması ve sağ üstteki düğmeler için pay
        scale = min((w - 2 * pad - tools) / max(max(xs) - min(xs), 1e-3), (h - 2 * pad) / max(max(ys) - min(ys), 1e-3))
        scale = self._clamped(min(scale, self._world_scale() * 4.5))       # tek bir şehir için aşırı yakınlaşma olmasın
        return scale, ((max(xs) + min(xs)) / 2 + tools / 2 / scale, (max(ys) + min(ys)) / 2)

    def _radius(self, scale):
        """Portrenin yarıçapı: yakınlaştırınca büyür ama ölçüsüzce değil."""
        return NODE_R * self.s * min(2.0, max(.8, (scale / (1100 * self.s)) ** .5))

    @staticmethod
    def _level(scale):
        """Ölçeğin yakınlık basamağı: yerleşim her piksel için değil, her basamak için bir kez hesaplanır."""
        return round(math.log(scale) / math.log(ZOOM_STEP))

    def _layout(self, scale):
        return self._arranged(self.layouts, self.theme, self.page.groups, self._level(scale))

    def _arranged(self, layouts, theme, groups, level):
        """Karakterlerin o yakınlıktaki yerleri (bkz. world_map.spread_layout)."""
        courtesy.give_way()
        if (theme, level) not in layouts:
            step = ZOOM_STEP ** level
            layouts[theme, level] = world_map.spread_layout(groups, step, 2 * self._radius(step) + 7 * self.s)
        return layouts[theme, level]

    def _foresee(self):
        """Tekerleğin birazdan götürebileceği yakınlıklar arka planda hazırlanır: yerleşimleri ve o boydaki portreler."""
        layouts, theme, groups, level = self.layouts, self.theme, self.page.groups, self._level(self.scale)
        for job in self.foreseen:                    # önceki yakınlık için sırada bekleyenler
            job.cancel()
        self.foreseen = []
        for near in (level + step for step in (1, -1, 2, -2, 3, -3)):
            k = self._radius(ZOOM_STEP ** near) / self._radius(self.scale)
            looks = [(node, self._across(r * k), ring, width, dim) for node, _x, _y, r, ring, width, _bright, dim in self.nodes]
            if (theme, near) not in layouts:
                self.foreseen.append(warmup.background(self._arranged, layouts, theme, groups, near))
            self.foreseen.append(warmup.background(self._portraits, looks))

    def _portraits(self, looks):
        """[yan iş parçacığı] looks: [(karakter, çap, halka rengi, halka kalınlığı, soluk mu)]. Çizilenleri sayfa saklar."""
        for look in looks:
            courtesy.give_way()
            self.page.portrait(*look)

    def _portrait(self, roughly, node, across, *ring):
        """roughly: portrenin bu boyu daha çizilmediyse yakın boydaki bir hazırdan gerilir, aslı arkadan gelir (bkz. _show_people)."""
        ready = self.page.portraits
        if roughly and (node, across, *ring) not in ready:
            for step in (4, -4, 8, -8, 12, -12):
                near = ready.get((node, across + step, *ring))
                if near is not None:
                    self.rough.append((node, across, *ring))
                    return near.resize((across, across), Image.BILINEAR)
        return self.page.portrait(node, across, *ring)

    @staticmethod
    def _across(r):
        """Portrenin çapı, 4 piksellik basamaklarla: yakınlaşırken her kare için yeni resim gerekmez."""
        return max(16, round(r / 2) * 4)

    def fit(self):
        """Görünen bütün karakterlere sığdırır."""
        self._glide(*self._fitted([point for point, _members in self.page.groups.values()]))

    def show_world(self):
        self._glide(self._world_scale(), (.5, world_map.WORLD_H / 2))

    def zoom_by(self, factor, x=None, y=None):
        """Yakınlaştırır; ekranın (x, y) noktası yerinde kalır (verilmezse ortası)."""
        if self.scale is None:
            return
        w, h = self.size
        dx, dy = (w / 2 if x is None else x) - w / 2, (h / 2 if y is None else y) - h / 2
        world = self.center[0] + dx / self.scale, self.center[1] + dy / self.scale
        scale = self._clamped((self.goal[0] if self.goal else self.scale) * factor)       # art arda dönen tekerlek birikir
        self._glide(scale, (world[0] - dx / scale, world[1] - dy / scale), .2, animation.ease_out_cubic)

    def ensure_visible(self, nodes):
        """Karakterler ekranın dışındaysa haritayı onları gösterecek kadar kaydırır ya da uzaklaştırır."""
        if self.scale is None or not self.size[0]:
            return
        margin, (w, h) = 30 * self.s, self.size
        spots = [self._at(*self.positions[n]) for n in nodes if n in self.positions]
        if all(margin < x < w - margin and margin < y < h - margin for x, y in spots):
            return
        points = [self.page.node_place[n]["point"] for n in nodes if n in self.page.node_place]
        if len(points) == 1:                         # tek karakter: yakınlık aynı kalır, harita ona kayar
            self._glide(self.scale, points[0])
        else:                                        # birden çok karakter: hepsini göster ama yakınlaşma
            scale, center = self._fitted(points)
            self._glide(min(scale, self.scale), center)

    def _glide(self, scale, center, duration=.45, easing=animation.ease_in_out_cubic):
        """Görünümü akıcı biçimde değiştirir; bu sırada kümeler yeni yakınlığa göre toplanır ya da açılır."""
        if not self.size[0] or self.scale is None:
            return
        if self._anim:                               # süren hareket kaldığı yerden yeni hedefe yönelir, çizilmekte olan yol tamamlanır
            self._anim.cancel()
            self.page.path_reveal = 1.0
        self._anim = self.goal = None
        goal = self._layout(scale)
        if not self._animated():
            self.scale, self.center, self.positions = scale, center, goal
            self.draw()
            return
        self.goal = scale, center
        s0, (x0, y0), start = self.scale, self.center, self.positions
        still = abs(scale / s0 - 1) < 1e-6
        if not still:                                # iki görünümde de ekranın aynı yerinde duran nokta
            fx, fy = (x0 * s0 - center[0] * scale) / (s0 - scale), (y0 * s0 - center[1] * scale) / (s0 - scale)

        def update(t):
            if t >= 1:
                self.scale, self.center, self.goal = scale, center, None
            elif still:
                self.center = animation.lerp(x0, center[0], t), animation.lerp(y0, center[1], t)
            else:
                self.scale = s0 * (scale / s0) ** t
                self.center = fx - (fx - x0) * s0 / self.scale, fy - (fy - y0) * s0 / self.scale
            self.positions = self._blend(start, goal, t)
            self.draw(moving=t < 1)
        self._anim = animation.tween(self.canvas, duration, update, self._foresee, easing)

    def _at(self, x, y):
        """Dünya koordinatı -> ekran pikseli."""
        return (x - self.center[0]) * self.scale + self.size[0] / 2, (y - self.center[1]) * self.scale + self.size[1] / 2

    # =================================================================
    # ÇİZİM
    # =================================================================
    def draw(self, moving=False):
        """moving: hareket sürüyor; kare Tk'ye uğramadan basılır, çizgilerin kenarı düzeltilmez."""
        if self.scale is None or self.size[0] < 50:
            return
        canvas = self.canvas
        if moving and Painter.available and canvas.winfo_viewable():
            if self.holes is None:                   # hareket başlıyor: önce Tk bekleyen işini bitirsin
                canvas.delete("isilti")
                canvas.update_idletasks()
                self.holes = [canvas.bbox(item) for item in canvas.find_withtag("ustte")]
            picture = self._network(False)
            self._people(picture, True)
            self.painter.show(picture, 0, 0, self.holes)
            return
        moved, self.holes = self.holes is not None, None
        self.under = self._network(True)
        self._aim()
        self._show_people(self.painter is not None)
        if moved:
            self.floor.repaint()
        self._place_lights()

    def _show_people(self, roughly=False):
        picture, self.rough = self.under.copy(), []
        self._people(picture, roughly)
        self.floor.show(picture)
        if self.rough:                               # gerilmiş portrelerin aslı hazır olunca harita yenilenir (bkz. _poll)
            self.polish = warmup.background(self._portraits, self.rough)
            self._watch()

    def _ground(self):
        """O anki görünümün zemini. Tam çizilmişi yoksa istenir; gelene kadar eldekiler gerilerek gösterilir."""
        picture, exact = self.ground.view(self.size, self.scale, self.center, self.theme)
        self.ground.ask(self.size, *(self.goal or (self.scale, self.center)), self.theme, needed=bool(self._drag))
        if not exact:
            self._watch()
        return picture

    def _watch(self):
        if self._poll_job is None:
            self._poll_job = self.canvas.after(15, self._poll)

    def _poll(self):
        """Yan iş parçacığında çizilen zemin ve portreler hazır olunca harita yenilenir."""
        self._poll_job = None
        if self.holes is not None or self.ground.busy or (self.polish and not self.polish.done()):
            self._watch()                            # (hareket sürerken yeni zemini sonraki kare alır)
        elif self.ground.fresh or self.polish:
            self.polish = None
            self.draw()

    def _network(self, smooth):
        """Haritanın portrelere kadar olan kısmı: ülkeler, yer iğneleri, ilişki çizgileri ve haleler."""
        page, s, theme = self.page, self.s, world_map.theme(self.theme)
        data, graph, ocean, glow, scale = page.data, page.data.graph, theme["ocean"], theme["glow"], self.scale
        mix, rgb = print_art.mix, print_art.rgb
        picture, (w, h) = self._ground(), self.size
        ox, oy = w / 2 - self.center[0] * scale, h / 2 - self.center[1] * scale
        spots = self.spots = {n: (x * scale + ox, y * scale + oy) for n, (x, y) in self.positions.items()}
        pins = self.pins = {i: (point[0] * scale + ox, point[1] * scale + oy) for i, (point, _members) in page.groups.items()}

        enabled = page.enabled_types()
        chosen = page.selected if page.selected in spots and not page.path else None
        neighbors = {n: e["type"] for n, e in graph.neighbors(chosen)} if chosen else {}
        progress = page.path_reveal * max(1, len(page.path) - 1)
        reached = self.reached = {n: i for i, n in enumerate(page.path) if i <= progress + 1e-6}      # yolda ulaşılan karakter -> sırası
        focus = bool(page.path or chosen)
        lit = set(reached) | ({chosen} if chosen else set())
        self.lit_places = {page.node_place[n]["id"] for n in lit if n in page.node_place}
        thick = s * min(1.5, max(.85, (scale / (1100 * s)) ** .35))
        lines, stickers, lights = [], [], []

        # 1) Seçilen karakterin ülkesi (altın kenarlık) ve kurgusal ülkelerin sınırı (kesik çizgili daire)
        for place_id in sorted(self.lit_places):
            item = world_map.country(page.places[place_id].get("country")) if page.places[place_id].get("country") else None
            for ring in (item["rings"] if item else []):
                border = [(x * scale + ox, y * scale + oy) for x, y in ring + ring[:1]]
                lines += [(border, mix(GOLD, ocean, .6), 5 * s), (border, GOLD, 1.6 * s)]
        for place_id, (x, y) in pins.items():
            if page.places[place_id]["kind"] == "fictional":
                r, color = max(18 * s, .009 * scale), GOLD if place_id in self.lit_places else mix(glow, ocean, .35)
                count = max(8, int(2 * math.pi * r / (9 * s)))
                for i in range(count):
                    turns = [2 * math.pi * (i + part) / count for part in (0, .28, .55)]
                    lines.append(([(x + r * math.cos(a), y + r * math.sin(a)) for a in turns], color, 1.5 * s))

        # 2) Karakterden yerinin iğnesine giden ince çizgiler
        accents = {n: config.universe_color(data.get_character(n).get("universe")) for n in spots}
        faded = {accent: mix(accent, ocean, .8 if focus else .45) for accent in set(accents.values())}
        for place_id, (_point, members) in page.groups.items():
            for node in members:
                if node in spots and math.dist(spots[node], pins[place_id]) >= 3:
                    lines.append(([pins[place_id], spots[node]], *((GOLD, 1.6 * s) if node in lit else (faded[accents[node]], s))))

        # 3) İlişki çizgileri. Seçilinin bağlantıları ve BFS yolu en üsttedir
        tones = {kind: rgb(config.relation_color(kind)) for kind in config.RELATION_TYPES}
        quiet = {kind: mix(WHITE, ocean, .9) if focus else mix(tone, ocean, .5) for kind, tone in tones.items()}
        path_pairs = {frozenset(pair) for pair in zip(page.path, page.path[1:])}
        self.edge_count = sum(1 for a, b in zip(page.path, page.path[1:]) if a in spots and b in spots)
        near = []
        for edge in graph.edges():                   # [VERİ YAPISI: GRAPH] kenarlar
            a, b, kind = edge["source"], edge["target"], edge["type"]
            if a not in spots or b not in spots or kind not in enabled or frozenset((a, b)) in path_pairs:
                continue
            self.edge_count += 1
            if chosen in (a, b):
                near.append((b if a == chosen else a, kind))
            else:
                lines.append((curve(*spots[a], *spots[b]), quiet.get(kind) or mix("#888888", ocean, .5), 1.1 * thick))
        for other, kind in near:
            tone, points = tones.get(kind, (136, 136, 136)), curve(*spots[chosen], *spots[other])
            lines += [(points, mix(tone, BLACK, .6), 6 * thick), (points, tone, 2.4 * thick)]
            lights.append((points, mix(tone, WHITE, .55), [chosen, other]))
        chain = []
        for i, (a, b) in enumerate(zip(page.path, page.path[1:])):
            portion = animation.clamp01(progress - i)
            if portion <= 0 or a not in spots or b not in spots:
                break
            points, edge = animation.trace(curve(*spots[a], *spots[b]), portion), graph.get_edge(a, b)
            lines += [(points, (74, 58, 18), 11 * thick), (points, tones.get(edge["type"], GOLD) if edge else GOLD, 4 * thick)]
            chain += points if not chain else points[1:]
        if page.path and page.path_reveal >= 1 and len(chain) > 1:
            lights.append((chain, (255, 233, 168), page.path))              # yol boyunca dolaşan altın kuyrukluyıldız
        self.lights = lights

        # 4) Yer iğneleri ve portrelerin arkasındaki haleler
        for place_id, (x, y) in pins.items():
            color = GOLD if place_id in self.lit_places else mix(glow, WHITE, .25)
            stickers.append((pin(page.places[place_id]["kind"] == "space", color, ocean, glow, s), x, y))
        self.nodes, radius, reach = [], self._radius(scale), 4 * self._radius(scale)
        for node in sorted(spots, key=lambda n: (n in reached or n in page.path or n == chosen, n in neighbors)):      # öne çıkanlar en son
            x, y = spots[node]
            if not (-reach < x < w + reach and -reach < y < h + reach):
                continue                             # ekranın dışında
            strong = node == chosen or node in reached
            bright = strong or node in neighbors
            ring = N["gold"] if strong else config.relation_color(neighbors[node]) if node in neighbors else accents[node]
            r = radius * 1.25 if strong else radius
            self.nodes.append((node, x, y, r, ring if bright or not focus else "#2B3B62", max(3, int(3.5 * s)) if strong else max(2, int(2.5 * s)),
                               bright, focus and not bright))
            if bright or not focus:
                size, strength = (3.4, 150) if strong else (2.8, 95) if bright else (2.6, 45)
                stickers.append((halo(rgb(ring), int(r * size) // 2 * 2, strength), x, y))
        print_art.strokes(picture, lines, smooth)
        for look, x, y in stickers:
            picture.paste(look, (round(x - look.width / 2), round(y - look.height / 2)), look)
        return picture

    def _people(self, picture, roughly):
        """Portreler ve bütün yazılar. Fare gezinirken yalnızca bu kısım yenilenir."""
        page, s, (w, h) = self.page, self.s, self.size
        theme, graph, mix = world_map.theme(self.theme), page.data.graph, print_art.mix
        ocean, glow, every = theme["ocean"], theme["glow"], self.zoom >= LABEL_ZOOM
        focus, main, near, rest = any(node[7] for node in self.nodes), [], [], []         # adı yazılacaklar, önem sırasıyla
        for node, x, y, r, ring, ring_width, bright, dim in sorted(self.nodes, key=lambda entry: entry[0] == self.hover):
            hovered = node == self.hover
            if hovered and not dim:
                r *= 1.12
            look = self._portrait(roughly, node, self._across(r), ring, ring_width, dim)
            picture.paste(look, (round(x - look.width / 2), round(y - look.height / 2)), look)
            if node in self.reached:
                look = number(self.reached[node] + 1, s)
                picture.paste(look, (round(x + r * .72 - look.width / 2), round(y - r * .72 - look.height / 2)), look)
            if node == page.selected or node in self.reached or (hovered and not dim):
                main.append((node, x, y, r))
            elif bright:
                near.append((node, x, y, r))
            elif not dim and (every or (graph.degree(node) >= HUB_DEGREE and not focus)):
                rest.append((node, x, y, r))

        # Yazılar önem sırasıyla yerleşir, boş yer bulamayan yazılmaz: seçilenler, komşuları, yer adları, tanınmış karakterler
        labels, taken = [], [(x - r, y - r, x + r, y + r) for _node, x, y, r in main]

        def put(text, size, x, tops, color, fill, edge, kind="kalin", must=False):
            """Yazıyı noktanın altına, orası doluysa üstüne koyar. tops: (altta üst kenarı, üstte alt kenarı)"""
            look = print_art.caption(text, round(size * TEXT_GROW * s), fill, color, kind, 1, (.42, .12), edge)
            for y in (tops[0], tops[1] - look.height):
                box = x - look.width / 2, y, x + look.width / 2, y + look.height
                if must or not _overlaps(box, taken):
                    taken.append(box)
                    labels.append((look, round(box[0]), round(y)))
                    return

        def put_place(place_id):
            (x, y), place, count, lit = self.pins[place_id], page.places[place_id], len(page.groups[place_id][1]), place_id in self.lit_places
            if -60 < x < w + 60 and -20 < y < h + 20:
                text = place["name"].upper() if place["kind"] in ("fictional", "space") else place["name"]
                put(f"{text}  ({count})" if count > 1 else text, 9, x, (y + 7 * s, y - 7 * s), GOLD if lit else mix(glow, WHITE, .55),
                    mix(BLACK, ocean, .35), GOLD if lit else mix(glow, ocean, .55), must=lit)

        for node, x, y, r in main:
            name = page.data.character_name(node)
            if node == self.hover:                   # üzerine gelince bağlantı sayısı ve yeri de görünür
                name = f"{name}  ·  {graph.degree(node)} bağlantı  ·  {page.node_place[node]['name']}"
            put(name, 10, x, (y + r + 2 * s, y - r), GOLD if node == page.selected else N["text"], LABEL, N["gold"], must=True)
        crowd = sorted(page.groups, key=lambda i: -len(page.groups[i][1]))
        for place_id in crowd:
            if place_id in self.lit_places:
                put_place(place_id)
        for node, x, y, r in near:
            put(page.data.character_name(node), 10, x, (y + r + 2 * s, y - r - 2 * s), N["text"], LABEL, LABEL_EDGE)
        for place_id in crowd:
            if place_id not in self.lit_places:
                put_place(place_id)
        for node, x, y, r in rest:
            put(page.data.character_name(node), 9, x, (y + r + 2 * s, y - r - 2 * s), N["text"], LABEL, LABEL_EDGE, "govde")
        for look, x, y in reversed(labels):          # önemliler en üstte
            picture.paste(look, (x, y), look)

        # Haritanın adı (sol alt köşe) ve sayılar (sağ alt köşe)
        title = print_art.caption(theme["title"], round(11 * TITLE_GROW * s), mix(BLACK, ocean, .3), mix(glow, WHITE, .45), "harf", 1, (.62, .32), glow)
        picture.paste(title, (int(6 * s), int(h - 8 * s - title.height)), title)
        draw, face = ImageDraw.Draw(picture), print_art.font("kalin", 12 * TEXT_GROW * s + .5)
        draw.text((w - 12 * s, h - 16 * s), f"{len(self.positions)} karakter, {len(page.groups)} konum, {self.edge_count} kenar", font=face,
                  fill=mix(glow, WHITE, .45), anchor="rs")
        if not self.positions:
            draw.text((w / 2, h / 2), "Bu filtrede gösterilecek karakter yok.", font=face, fill=N["faint"], anchor="mm")

    # =================================================================
    # KIPIRDAYAN IŞIKLAR: nabız halkası ve çizgilerde akan noktalar
    # =================================================================
    def _place_lights(self):
        """Işıkların tuval öğelerini kurar; döngü (_tick) yalnızca yerlerini değiştirir."""
        canvas, page, s = self.canvas, self.page, self.s
        canvas.delete("isilti")
        self.pulse, self.sparks = None, []
        if not animation.enabled(page.app):
            return
        circles = {node: (x, y, r) for node, x, y, r, *_rest in self.nodes}
        center = page.path[-1] if page.path else page.selected
        if center in circles:
            self.pulse = canvas.create_oval(-9, -9, -8, -8, outline=N["gold"], width=2 * s, tags="isilti"), *circles[center]
        for index, (points, color, nodes) in enumerate(self.lights):
            lengths = [0.0]
            for a, b in zip(points, points[1:]):
                lengths.append(lengths[-1] + math.dist(a, b))
            size = (5 if page.path else 3.2) * s
            for k in range(0 if lengths[-1] < 4 else 2 if page.path else 1):
                item = canvas.create_oval(-20, -20, -20 + size, -20 + size, fill="#%02x%02x%02x" % color, outline="", tags="isilti")
                self.sparks.append((item, points, lengths, index * .37 + k * .5, size, [circles[n] for n in nodes if n in circles]))
        canvas.tag_raise("ustte")
        self.resume()

    def resume(self):
        """Işık döngüsü durduysa yeniden başlatır (bölüme geri dönülünce de çağrılır)."""
        if (self.pulse or self.sparks) and not (self._loop and self._loop.running):
            self._loop = animation.Loop(self.canvas, self._tick, 33)

    def _tick(self, elapsed):
        """~30 kare/sn: nabız halkası büyüyüp söner, ışık noktaları çizgiler boyunca akar."""
        canvas, s = self.canvas, self.s
        if not canvas.winfo_viewable() or not (self.pulse or self.sparks):
            return False
        if self.holes is not None:                   # harita kayıyor: ışıklar durunca geri gelir
            return True
        if self.pulse:
            item, x, y, r = self.pulse
            phase = elapsed % 1.6 / 1.6
            radius = r + (4 + 20 * animation.ease_out_cubic(phase)) * s
            canvas.coords(item, x - radius, y - radius, x + radius, y + radius)
            canvas.itemconfigure(item, outline="#%02x%02x%02x" % print_art.mix(GOLD, world_map.theme(self.theme)["ocean"], phase),
                                 width=max(1.0, 3 * s * (1 - phase)))
        for item, points, lengths, offset, size, hidden in self.sparks:
            distance, i = (elapsed * 150 * s / lengths[-1] + offset) % 1.0 * lengths[-1], 1
            while i < len(lengths) - 1 and lengths[i] < distance:
                i += 1
            f = (distance - lengths[i - 1]) / ((lengths[i] - lengths[i - 1]) or 1.0)
            x, y = animation.lerp(points[i - 1][0], points[i][0], f), animation.lerp(points[i - 1][1], points[i][1], f)
            if any((x - cx) ** 2 + (y - cy) ** 2 < r * r for cx, cy, r in hidden):
                x = y = -20                          # portrenin arkasından geçiyor
            canvas.coords(item, x - size, y - size, x + size, y + size)
        return True

    # =================================================================
    # BFS YOLU
    # =================================================================
    def play_path(self):
        """BFS yolu, keşif sırasıyla adım adım çizilir (her adım ~0,35 sn)."""
        page = self.page
        if not self._animated() or len(page.path) < 2:
            page.path_reveal = 1.0
            self.draw()
            return
        page.path_reveal = 0.0
        if self._anim and self._anim.running:        # harita yola doğru kayıyor: önce o bitsin
            self._anim.done = self.play_path
            return

        def update(t):
            page.path_reveal = t
            self.draw(moving=t < 1)
        self._anim = animation.tween(self.canvas, .2 + .35 * (len(page.path) - 1), update, easing=animation.linear)

    # =================================================================
    # FARE
    # =================================================================
    def _place_tools(self):
        """Sağ üstteki düğmeler: yakınlaştır, uzaklaştır, karakterlere sığdır, bütün dünya."""
        canvas, s = self.canvas, self.s
        canvas.delete("ustte")
        canvas.clear_spots()
        y = int(12 * s)
        for icon, command in (("zoom_in", lambda: self.zoom_by(1.25)), ("zoom_out", lambda: self.zoom_by(1 / 1.25)), ("fit", self.fit),
                              ("globe", self.show_world)):
            looks = [tool(icon, on, s) for on in (False, True)]
            x = int(self.size[0] - 12 * s - looks[0].width)
            photos = [canvas.photo(icon + str(i), look) for i, look in enumerate(looks)]
            item = canvas.create_image(x, y, anchor="nw", image=photos[0], tags="ustte")
            canvas.spot((x, y, x + looks[0].width, y + looks[0].height), command,
                        lambda on, i=item, p=photos: canvas.itemconfigure(i, image=p[1 if on else 0]))
            y += looks[0].height

    def _node_at(self, x, y):
        best, nearest = None, None
        for node, nx, ny, r, *_rest in self.nodes:
            distance = math.hypot(nx - x, ny - y)
            if distance < r + 6 and (nearest is None or distance < nearest):
                best, nearest = node, distance
        return best

    def _press(self, event):
        self.person = None
        if self.canvas.spot_at(event.x, event.y) or self.scale is None:
            return
        self.stop()
        self._drag = {"node": self._node_at(event.x, event.y), "x": event.x, "y": event.y, "center": self.center, "moved": False}

    def _move(self, event):
        """Sürükleme haritayı kaydırır; birikmiş fare olayları tek karede toplanır."""
        drag = self._drag
        if not drag:
            return
        dx, dy = event.x - drag["x"], event.y - drag["y"]
        if abs(dx) + abs(dy) > 3:
            drag["moved"] = True
        if drag["moved"]:
            self.center = drag["center"][0] - dx / self.scale, drag["center"][1] - dy / self.scale
            if self._job is None:
                self._job = self.canvas.after(animation.wait(self._began, FRAME), self._follow)

    def _follow(self):
        self._job, self._began = None, time.perf_counter()
        if self._drag:
            self.draw(moving=True)

    def _release(self, _event):
        drag, self._drag = self._drag, None
        if not drag:
            return
        if drag["moved"]:
            self.draw()
            return
        self.settle()
        if drag["node"]:
            self.person = drag["node"]
            self.page._select(self.person)
        elif self.page.selected or self.page.path:
            self.page._clear_selection()

    def _double(self, event):
        """Çabuk gelen ikinci basış: ilk tıkta seçilen karakterin dosyasını açar; öteki yerlerde ve düğmelerde bilinen basıştır
        (bkz. GlobeView._double)."""
        if self.canvas.spot_at(event.x, event.y):
            self.canvas._click(event)
        elif self.person:
            self.page.app.show_page("comicverse", character_id=self.person)
        else:
            self._press(event)

    def _point(self, event):
        self.mouse = event.x, event.y
        if not self._drag and self._aim() and self.holes is None and self.under is not None:         # ağ aynı: yalnızca portreler ve yazılar yenilenir
            self._show_people()

    def _aim(self):
        """Farenin altındaki karakteri bulur; değiştiyse True (fare durur, harita kayarken de değişir)."""
        before, self.hover = self.hover, None if self.canvas.spot_at(*self.mouse) else self._node_at(*self.mouse)
        if self.hover != before:
            self.canvas.configure(cursor="hand2" if self.hover else "")
        return self.hover != before

    def _wheel(self, event):
        self.zoom_by(ZOOM_STEP if event.delta > 0 else 1 / ZOOM_STEP, event.x, event.y)      # imlecin altındaki nokta yerinde kalır
