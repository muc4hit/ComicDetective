"""
carousel.py — Masanın üstünde ayakta duran kartlar: 3B kartotek.

Ortadaki kart bize bakar, yanlardakiler masanın arkasına doğru dönerek uzaklaşır. Tekerlek, ok tuşları, sürükleme
ya da yandaki bir karta tıklamak kartoteği çevirir. Kartların yeri gerçek perspektifle hesaplanır: masanın
ufuk çizgisi 3B karedekiyle aynıdır.

HIZ (her karede 11 kartın perspektif çizimi pahalıdır):
    • Bütün kartlar, saydam olmayan TEK bir şerit resmine çizilir.
    • Dönerken yalnızca kartların görünen kısmı, dört iş parçacığında aynı anda çizilir ve şerit doğrudan pencereye
      basılır (office.Painter). Kartoteğin yeri geçen süreden hesaplanır: yavaş bilgisayarda da aynı sürede durur.
    • Dönüş başlar başlamaz, duracağı yerdeki kartların keskin hâli hazırlanır; durunca o şerit bir kez Tk'ye verilir.
    • Kart yüzleri arka planda okunur; yetişmeyen kart bir an düz kâğıt görünür. Hazır olanlar ana iş parçacığına
      [VERİ YAPISI: QUEUE] ile geçer.
"""

import logging
import math
import threading
import time

from PIL import Image, ImageDraw, ImageTk

from app.core import art3d, courtesy
from app.data_structures.queue import Queue
from app.ui import animation, warmup
from app.ui.office import Mute, Painter

log = logging.getLogger(__name__)
EASE = .060                                      # dönüşün yumuşaklığı (saniye): bir kart ~0,25 sn'de yerine oturur
FOOT = 5                                         # kartın masadaki yansıması: boyunun beşte biri
NEAR, FAR = 16, 130                              # saklanan büyük / küçük kart yüzü sayısı (bellek sınırı)


class CardCarousel:
    """SceneView'in üstünde çalışır. face(kayıt, boy) -> PIL kart yüzü (yan iş parçacığında çağrılır, sonucu saklanır)."""

    SIDE = 5                                     # her yanda görünen kart sayısı

    def __init__(self, view, face, on_open, on_change):
        self.view, self.face, self.on_open, self.on_change = view, face, on_open, on_change
        self.items, self.pos, self.target, self.side = [], 0.0, 0, 0
        # [VERİ YAPISI: DICTIONARY] hazır resimler:
        #   big, small : kart id -> yüz ve altındaki yansıması (ortadaki kart için büyük, yandakiler için küçük)
        #   sharp      : (kart id, uzaklık) -> duran kartın keskin hâli (resim, x, y)
        self.big, self.small, self.sharp = {}, {}, {}
        self.photo, self.painter = None, Painter(view)          # duran şeridin Tk resmi; dönerken basan
        self.holes = []                          # şeridin üstünde duran, dönerken boyanmayacak yerler (sayfa verir)
        self.top, self.bottom, self._job, self._drag = 0, 0, None, None
        self.ready, self.lock = Queue(), threading.Lock()       # yan iş parçacığından gelen hazır resimler
        self.asked, self._stale, self._drawn = set(), False, 0.0      # yolda olan istekler; yeni resim geldi mi, son çizim
        self._token, self._poll, self._last, self.state = 0, None, 0.0, None
        view.bind("<ButtonPress-1>", self._press, add="+")
        view.bind("<B1-Motion>", self._dragging, add="+")
        view.bind("<ButtonRelease-1>", self._release, add="+")

    def understudy(self, _view):
        """Provada kartotek sessizdir: kartlarını zaten kendi iş parçacıklarında hazırlar."""
        return Mute()

    # ---- Veri
    def set_items(self, items, keep=None, show=True):
        """keep: ortada kalması istenen kaydın id'si. show=False: çizmez (birazdan sahnenin tamamı çizilecek)."""
        self.items = items
        self.side = min(self.SIDE, max(0, (len(items) - 1) // 2)) if items else 0      # aynı kart iki yanda birden görünmesin
        ids = [item["id"] for item in items]
        self.target = ids.index(keep) if keep in ids else 0
        self.pos = float(self.target)
        if show:
            self.draw()
            self.on_change(self.current())

    def current(self):
        return self.items[self.target % len(self.items)] if self.items else None

    @property
    def index(self):
        """Ortadaki kartın listedeki sırası. Kartotek halka gibidir: son karttan sonra ilk kart gelir."""
        return self.target % len(self.items) if self.items else 0

    def forget(self, item_id=None):
        """Görseli veya adı değişen kartın resimlerini siler (None: hepsi)."""
        self._token += 1                         # yolda olan eski resimler kabul edilmesin
        self.asked = set()
        if item_id is None:
            self.big, self.small, self.sharp = {}, {}, {}
        else:
            self.big.pop(item_id, None)
            self.small.pop(item_id, None)
            self.sharp = {key: look for key, look in self.sharp.items() if key[0] != item_id}

    # ---- Geometri
    def layout(self, horizon, base, height, width_ratio=.71):
        """horizon: masanın ufuk çizgisi (y), base: ön kartın alt kenarı (y), height: ön kartın boyu."""
        state = (int(horizon), int(base), int(height), self.view.w)
        if self.state is not None and self.state != state:
            self.forget()
        self.state = state
        self.horizon, self.base, self.height, self.width = horizon, base, height, height * width_ratio
        self.lens = height * 2.6
        # Şeridin dikey sınırları: en uzak kartın tepesinden ön kartın yansımasının altına
        self.top = max(0, int(min(y for o in range(-self.SIDE - 1, self.SIDE + 2) for _x, y in self._quad(o)) - 2))
        self.bottom = min(self.view.h, int(base + height / FOOT + 4))

    def _quad(self, offset, foot=0.0):
        """Ortadan offset kart uzaktaki kartın ekrandaki dört köşesi. foot: alt kenar bu kadar aşağı uzar (yansıma)."""
        near, side = min(1.0, abs(offset)), 1 if offset >= 0 else -1
        smooth = near * near * (3 - 2 * near)
        a = math.radians(-side * 58 * smooth)
        x = side * self.width * (.86 * smooth + .46 * max(0.0, abs(offset) - 1))
        z = self.height * (.62 * smooth + .10 * max(0.0, abs(offset) - 1))
        ground = self.base - self.horizon
        quad = []
        for sx, y in ((-1, ground - self.height), (1, ground - self.height), (1, ground + foot), (-1, ground + foot)):
            px, pz = x + sx * self.width / 2 * math.cos(a), z + sx * self.width / 2 * math.sin(a)
            k = self.lens / (self.lens + pz)
            quad.append((self.view.w / 2 + px * k, self.horizon + y * k))
        return quad

    @staticmethod
    def _darkness(offset):
        """Işıktan dönen kart koyulaşır."""
        return min(.52, .20 * min(1, abs(offset)) + .07 * abs(offset))

    # ---- Kart resimleri (yan iş parçacıklarında çalışır: Tk'ye dokunmaz)
    @staticmethod
    def _texture(face):
        """Kart yüzü ve hemen altında cilalı masadaki yansıması. Kenarı bir piksel saydamdır: dış çizgi pürüzsüz olur.
        "RGBa": renkler saydamlıkla önceden çarpılmıştır; Pillow aksi hâlde bunu her karede, her kart için baştan yapar."""
        w, h = face.size
        foot = h // FOOT
        mirror = face.crop((0, h - foot, w, h)).transpose(Image.FLIP_TOP_BOTTOM).convert("RGBA")
        mirror.putalpha(Image.linear_gradient("L").resize((w, foot)).point([int((255 - v) * .26) for v in range(256)]))
        out = Image.new("RGBA", (w + 2, h + foot + 2), (0, 0, 0, 0))
        out.paste(face, (1, 1))
        out.paste(mirror, (1, h + 1))
        return out.convert("RGBa")

    def _make_face(self, item, size):
        full = self.face(item, size)
        return self._texture(full), self._texture(full.resize((full.width * 5 // 8, full.height * 5 // 8), Image.LANCZOS))

    def _picture(self, card_id, offset):
        """Kartın bu uzaklıkta kullanılacak yüzü; henüz okunmadıysa düz kâğıt."""
        big, small = self.big.get(card_id), self.small.get(card_id)
        if abs(offset) <= .6 and big is not None:
            return big
        if small is None:
            small = self.small.get("")
            if small is None:
                w, h = int(self.width * 1.25 * 5 / 8), int(self.height * 1.25 * 5 / 8)
                blank = Image.new("RGB", (w, h), (238, 229, 205))
                ImageDraw.Draw(blank).rectangle((0, 0, w - 1, h - 1), outline=(23, 19, 15), width=max(2, w // 90))
                small = self.small[""] = self._texture(blank)
        return small

    def _turned(self, pos, fast):
        """Dönüş karesindeki bütün kartlar: [(resim, x, y)]. Kartın, önündeki karttan taşan kısmı çizilir (kart kenarları
        ekranda dik çizgidir). fast: kartlar hızla kayıyor, hepsi çabuk süzgeçle çizilir; yavaşlayınca öndeki yumuşak."""
        edges, strips = {}, []
        order = self._visible(pos)
        for _far, i in order:
            xs = [p[0] for p in self._quad(i - pos)]
            edges[i] = (min(xs), max(xs))
        middle = order[-1][1]
        for _far, i in order:
            offset, left, right = i - pos, 0, self.view.w
            if i > middle:
                left = edges[i - 1][1] - 2
            elif i < middle:
                right = edges[i + 1][0] + 2
            resample = Image.BILINEAR if i == middle and not fast else Image.NEAREST
            picture = self._picture(self.items[i % len(self.items)]["id"], offset)
            strips += [(strip, self._darkness(offset)) for strip in
                       art3d.warp_strips(picture, self._quad(offset, self.height / FOOT), left, right, resample)]
        return list(courtesy.pool("kare", 4).map(lambda job: art3d.warp_strip(*job), strips))

    def _make_sharp(self, picture, offset):
        """Duran kart: yavaş ama keskin süzgeçle."""
        look, x, y = art3d.warp(picture, self._quad(offset, self.height / FOOT))
        return art3d.shade(look, self._darkness(offset)), x, y

    # ---- Hazırlık: istekler yan iş parçacığına, sonuçlar kuyrukla geri
    def _ask(self, key, make, *args, urgent=False):
        """key ("yuz", id) ya da ("keskin", id, uzaklık). Aynı istek yoldayken yinelenmez."""
        if key in self.asked:
            return
        self.asked.add(key)
        token = self._token

        def work():
            if token != self._token:             # kartotek değişti: eski iş bırakılır
                return
            (courtesy.hurry if urgent else courtesy.polite)()          # görünen kart, dönüş sürerken de hazırlanır
            try:
                result = make(*args)
            except Exception:                    # bozuk bir görsel kartoteği durdurmasın: kart düz kâğıt kalır
                log.exception("Kart hazırlanamadı: %s", key)
                return
            with self.lock:
                self.ready.enqueue((token, key, result))
        courtesy.pool("kart-yuz", 2, initializer=courtesy.polite).submit(work)
        if self._poll is None:
            self._poll = self.view.after(8, self._collect)

    def _collect(self):
        """Hazır resimleri kuyruktan alır (ENQUEUE yan iş parçacığında, DEQUEUE burada)."""
        self._poll = None
        if not self.view.winfo_exists():
            return
        shown, hidden = self._shown(), not self.view.winfo_viewable()
        while True:
            with self.lock:
                entry = None if self.ready.is_empty() else self.ready.dequeue()
            if entry is None:
                break
            token, key, result = entry
            if token != self._token:
                continue
            self.asked.discard(key)
            if key[0] == "yuz":
                self.big[key[1]], self.small[key[1]] = result
                self._trim(self.big, NEAR)
                self._trim(self.small, FAR)
            else:
                self.sharp[key[1:]] = result
                self._trim(self.sharp, 40)
            self._stale = self._stale or key[1] in shown         # sonraki dönüşler için okunan yüz ekranı değiştirmez
        if self._stale:
            if self._job is not None or hidden:
                self._prepare()                  # dönüş sürüyor ya da sayfa görünmüyor: yeni gelen yüzlerin keskin hâli istensin
            waiting = any(key[1] in shown for key in self.asked)
            if self._job is None and (not waiting and warmup.quiet(self.view.app) if hidden else
                                      not waiting or time.perf_counter() - self._drawn > .06):
                self.draw()                      # hepsi geldi, ya da kullanıcı bakıyor: gelenler sırayla yerini alır
        if (self.asked or self._stale) and self._poll is None:
            self._poll = self.view.after(40 if hidden else 8, self._collect)

    @staticmethod
    def _trim(store, limit):
        """Bellek sınırı: en eski resimler atılır (sözlük ekleme sırasını korur)."""
        while len(store) > limit:
            del store[next(iter(store))]

    def _shown(self):
        """Kartotek durunca görünen kartların id'leri."""
        return {self.items[i % len(self.items)]["id"] for _far, i in self._visible(float(self.target))}

    def _prepare(self):
        """Kartoteğin duracağı yerde görünecek kartların yüzünü ve keskin hâlini hazırlatır."""
        size, seen = (int(self.width), int(self.height)), bool(self.view.winfo_viewable()) and not warmup.building(self.view.app)
        for _far, i in reversed(self._visible(float(self.target))):          # öndeki kart önce
            item, offset = self.items[i % len(self.items)], i - self.target
            card_id = item["id"]
            if card_id not in self.small or (offset == 0 and card_id not in self.big):
                self._ask(("yuz", card_id), self._make_face, item, size, urgent=seen)
            elif (card_id, offset) not in self.sharp:
                self._ask(("keskin", card_id, offset), self._make_sharp, self._picture(card_id, offset), offset, urgent=seen)

    def _prepare_next(self):
        """Kartotek duruyor: bir sonraki dönüşlerde ortaya çıkacak kartların yüzü şimdiden okunur."""
        size, n = (int(self.width), int(self.height)), len(self.items)
        for step in range(1, min(n, self.side + 7)):
            for i in (self.target + step, self.target - step):
                item = self.items[i % n]
                if item["id"] not in self.small or (step == 1 and item["id"] not in self.big):
                    self._ask(("yuz", item["id"]), self._make_face, item, size)

    # ---- Çizim
    def _visible(self, pos):
        """[(uzaklık, sıra)] — uzaktaki kart önce çizilir, öndeki üste gelir."""
        if not self.items:
            return []
        middle = int(round(pos))
        return sorted(((abs(i - pos), i) for i in range(middle - self.side, middle + self.side + 1)), reverse=True)

    def _compose(self, fast=False):
        """Kartların şeridi (PIL) ve tıklama alanları. Duran kartların hepsi keskinleştiyse onlar kullanılır."""
        view, order = self.view, self._visible(self.pos)
        view.clear_spots("kart")
        for _far, i in order:
            view.spot(self._quad(i - self.pos), lambda k=i: self._clicked(k), None, "kart")
        view.lower_spots("kart")                 # düğmeler kartların önündedir
        band = view.base.crop((0, self.top, view.w, self.bottom))            # kartların arkasındaki zemin
        if order:
            looks = [self.sharp.get((self.items[i % len(self.items)]["id"], i - self.pos)) for _far, i in order]
            for look, x, y in looks if all(looks) else self._turned(self.pos, fast):
                band.paste(look, (x, y - self.top), look)
        return band

    def draw(self):
        """Duran kartoteği çizer (Tk ile). Keskin kart hazır değilse dönüşteki hâli görünür, birazdan keskinleşir."""
        view = self.view
        if not view.w or view.base is None:
            return
        self._prepare()
        self._stale = bool(self.asked) and warmup.building(view.app)
        if self._stale:                          # sayfa odanın arkasında kuruluyor: kartlar hazır olunca bir kez çizilir
            return
        self._drawn = time.perf_counter()
        band = self._compose()
        if self.photo is not None and (self.photo.width(), self.photo.height()) == band.size and view.find_withtag("kartlar"):
            self.photo.paste(band)               # aynı Tk resminin içi değişir: tuvalde yeni öğe yok
        else:
            view.delete("kartlar")
            self.photo = ImageTk.PhotoImage(band, master=view)
            item = view.create_image(0, self.top, anchor="nw", image=self.photo, tags=("kart", "kartlar"))
            under = view.find_withtag("zemin")    # şerit zeminin hemen üstünde, bütün yazı ve düğmelerin altında
            if under:
                view.tag_raise(item, under[0])
            else:
                view.tag_lower(item)
        if not self.asked:
            self._prepare_next()

    def _clicked(self, index):
        if self._drag and self._drag[2]:          # sürükleme bitti: tıklama sayılmaz
            return
        if index == self.target and abs(self.pos - self.target) < .2:
            self.on_open(self.current())
        else:
            self.go(index)

    # ---- Hareket
    def go_to(self, index):
        """Listedeki sırası verilen karta halkanın kısa yönünden gider."""
        if self.items:
            n = len(self.items)
            self.go(self.target + (index - self.target + n // 2) % n - n // 2)

    def go(self, index):
        if not self.items:
            return
        if index != self.target:
            self.target = index
            self.on_change(self.current())
        if not animation.enabled(self.view.app) or not self.view.winfo_viewable() or not Painter.available:
            self.pos = float(index)
            self.draw()
            return
        self._prepare()
        if self._job is None and self.pos != self.target:
            self.view.update_idletasks()         # alttaki yazı değişti: önce Tk çizsin, sonra kareler basılsın
            self._last = time.perf_counter() - .012
            self._tick()

    def turn(self, delta):
        self.go(self.target + delta)

    def _tick(self):
        """Bir dönüş karesi: kartotek hedefe, kalan yolla orantılı hızda yaklaşır."""
        self._job = None
        if not self.view.winfo_exists():
            return
        now = time.perf_counter()
        gap, self._last = min(.05, now - self._last), now
        far = self.target - self.pos
        if abs(far) > self.SIDE + 2:              # çok uzaktaki karta yakınından başlayarak gidilir
            self.pos = self.target - math.copysign(self.SIDE + 1, far)
            far = self.target - self.pos
        if abs(far) < .012 or not self.view.winfo_viewable():
            self.pos = float(self.target)
            self.draw()
            return
        self.pos += far * (1 - math.exp(-gap / EASE))
        self.painter.show(self._compose(fast=abs(far) > .25), 0, self.top, self.holes)
        self._job = self.view.after(2, self._tick)

    def _press(self, event):
        self._drag = (event.x, self.target, False)

    def _dragging(self, event):
        if self._drag and self.items and event.y > self.view.h * .2:
            moved = event.x - self._drag[0]
            if abs(moved) > 14 * self.view.s:
                self._drag = (self._drag[0], self._drag[1], True)
                self.go(self._drag[1] - round(moved / (self.width * .42)))

    def _release(self, _event):
        self.view.after(1, lambda: setattr(self, "_drag", None))


def card_face(portrait, size, name, sub, accent, star=False):
    """Kartotek kartının yüzü: renkli başlık çizgisi, portre, altta ad."""
    from app.core import print_art
    k = 1.25                                     # biraz büyük çizilir: dönerken net kalır
    w, h = int(size[0] * k), int(size[1] * k)
    img = art3d.paper((w, h), print_art.PAPER, edge=False)
    draw = ImageDraw.Draw(img)
    m, foot = int(w * .045), int(h * .205)
    photo = portrait((w - m * 2, h - foot - m * 2))
    img.paste(photo, (m, m * 2))
    draw.rectangle((m, m * 2, w - m - 1, h - foot - 1), outline=print_art.INK, width=max(2, int(w * .009)))
    draw.rectangle((0, 0, w, m), fill=print_art.rgb(accent))
    art = print_art.fit_lettering(name, int(h * .082), w - m * 2, fill=print_art.INK, stroke=0)
    img.paste(art, (m, int(h - foot + m * .7)), art)
    face = print_art.font("govde", h * .040)
    text = sub
    while len(text) > 3 and face.getlength(text) > w - m * 2:
        text = text[:-2].rstrip() + "…"
    draw.text((m, h - m - h * .050), text, font=face, fill=(87, 76, 61))
    if star:
        badge = print_art.starburst(int(w * .20), fill=print_art.YELLOW, points=10, depth=.62, line=3)
        img.paste(badge, (w - badge.width - m // 2, m // 2), badge)
    draw.rectangle((0, 0, w - 1, h - 1), outline=print_art.INK, width=max(2, int(w * .011)))
    return img
