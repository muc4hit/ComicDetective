"""
globe_view.py — Masadaki ilişki küresi (relationship_map.py'nin 3B görünümü).

Her kare TEK bir resimdir: sahne, küre (bkz. art3d.Globe), çizgiler, portreler ve yazılar Pillow ile üst üste basılır.
    • Küre dönerken resim doğrudan pencereye gider (office.Painter): saniyede ~60 kare
    • Durunca çizgilerin kenarı pürüzsüzleşir ve resim bölümün zeminine işlenir (SceneView.show_floor)

Kürenin üstündekiler:
    • Yer      : o yerin en tanınmış karakteri ve "kaç kişi" rozeti; tıklayınca oradakiler yelpaze gibi açılır
    • Seçim    : seçili karakterin komşuları memleketlerinde belirir, ilişkiler kürenin üstünden yay çizer.
                 Kürenin arkasında kalan komşular kenarda bekler
    • BFS yolu : küre adım adım döner, zincir halka halka çizilir

Sürükle: döndür (bırakınca yavaşlayarak durur). Tekerlek: yakınlaştır. Tıkla: seç. Çift tıkla: dosyasını aç.
"""

import copy
import math
import time
from functools import lru_cache

from PIL import Image

from app import config
from app.core import art3d, print_art, strips
from app.ui import animation
from app.ui.office import Painter, scenery
from app.ui.widgets import TEXT_GROW

GOLD, DARK, PAPER = "#FFCE1F", (23, 19, 15), "#FAF4E3"
OCEAN = "#0F3E63"                                # ağın çizgileri bu renge doğru soluklaşır
FRAME = 13                                       # sürüklerken iki kare arası (ms)


@lru_cache(maxsize=512)
def _vector(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return math.cos(la) * math.sin(lo), math.sin(la), math.cos(la) * math.cos(lo)


@lru_cache(maxsize=2048)
def _bow(a, b, steps, lift=.22):
    """İki yer (enlem, boylam) arasında kürenin üstünden geçen yayın noktaları: küre merkezine göre, yarıçap 1.
    Küre dönerken yay değişmez, yalnızca döndürülür; bu yüzden bir kez hesaplanır."""
    va, vb = _vector(*a), _vector(*b)
    w = math.acos(max(-1.0, min(1.0, sum(p * q for p, q in zip(va, vb)))))
    points = []
    for i in range(steps + 1 if w >= 1e-3 else 0):
        t = i / steps
        h = (1 + lift * min(1.0, w) * math.sin(math.pi * t)) / math.sin(w)
        ka, kb = math.sin((1 - t) * w) * h, math.sin(t * w) * h
        points.append(tuple(p * ka + q * kb for p, q in zip(va, vb)))
    return tuple(points)


def _between(start, goal, t):
    """Portrelerin yeri start ile goal arasında; start'ta olmayan portre iğnesinden çıkıp açılır."""
    middle = {}
    for node, (x, y) in goal.items():
        x0, y0 = start.get(node, (0.0, 0.0))
        middle[node] = (x0 + (x - x0) * t, y0 + (y - y0) * t)
    return middle


class GlobeView:
    def __init__(self, page, view):
        self.page, self.view, self.globe, self.painter = page, view, art3d.Globe(), Painter(view)
        self.zoom, self.place = 1.0, None            # yakınlık (varılacak olan) ve açılmış yer
        self.hits, self.hover = [], None             # [(x, y, yarıçap, tür, id)]: tıklanabilir portreler; farenin altındaki (tür, id)
        self.mouse, self.struck = (-1, -1), None     # farenin son yeri; son tıklamanın isabet ettiği portre (tür, id)
        self.offsets = {}                            # [VERİ YAPISI: DICTIONARY] karakter -> yelpazede yerinin iğneye uzaklığı
        self.strokes, self.stickers = [], []         # bu karenin çizgileri ve hazır resimleri [(resim, x, y)]
        self.scene, self.holes = None, None          # kürenin arkası; hareket ederken boyanmayacak yerler (None: küre duruyor)
        self._drag, self._job, self._spin, self._tween, self._began = None, None, None, None, 0.0
        self._net, self._net_key = [], None
        self.cx = self.cy = 0
        self.radius = self.fit = 1.0
        self.detail = None                           # yakınlaşırken kürenin çizildiği sabit boy (bkz. art3d.Globe.growing)
        for sequence, handler in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._move), ("<ButtonRelease-1>", self._release),
                                  ("<Double-Button-1>", self._double), ("<Motion>", self._point), ("<Leave>", self._point)):
            view.bind(sequence, handler, add="+")
        view.on_wheel(self._wheel)

    def understudy(self, stage):
        """Provadaki dublör: açısı kendine aittir; hazırladığı her şeyi (ışık, kareler) asıl küreyle paylaşır."""
        twin = object.__new__(GlobeView)
        twin.__dict__.update(self.__dict__, view=stage, globe=copy.copy(self.globe), offsets={})
        return twin

    # =================================================================
    # GEOMETRİ
    # =================================================================
    def layout(self, scene, shadow):
        """Kürenin ekrandaki yeri: 3B karedeki ayağın tam içi. scene: kürenin arkası (sağdaki kâğıda kadar),
        shadow: kâğıdın kürenin üstüne düşen gölgesi (bkz. art3d.cast)."""
        center, r = scenery().info["surfaces"].get("globe", [[0, 0, 0], 1])
        x, y = self.view.at(center)
        edge = self.view.at((center[0] + r, center[1], center[2]))
        self.cx, self.cy, self.fit = round(x), round(y), max(40.0, abs(edge[0] - x))
        self.scene, self.shadow = scene, shadow
        self._zoomed()

    def _zoomed(self, radius=None):
        """Yarıçap değişti: kürenin sahnede görünen parçası yeniden bulunur."""
        self.radius, (w, h) = radius or self.fit * self.zoom, self.scene.size
        x0, y0 = max(0, int(self.cx - self.radius)), max(0, int(self.cy - self.radius))
        x1, y1 = min(w, math.ceil(self.cx + self.radius)), min(h, math.ceil(self.cy + self.radius))
        self.corner = (x0, y0)
        self.box = (x0 - self.cx, y0 - self.cy, max(x1, x0 + 1) - self.cx, max(y1, y0 + 1) - self.cy)

    def _turned(self, v):
        """Birim vektör -> döndürülmüş küredeki (x, y, z); z > 0 bize bakan yüz."""
        sla, cla, lo0 = self.globe._angles()
        x = v[0] * math.cos(lo0) - v[2] * math.sin(lo0)
        z = v[0] * math.sin(lo0) + v[2] * math.cos(lo0)
        return x, v[1] * cla - z * sla, v[1] * sla + z * cla

    def _space(self, place_id):
        """Gezegenlerin küre üstünde yeri yoktur: sol üstte, yörüngede sıralanırlar."""
        ids = sorted(i for i, p in self.page.places.items() if p["kind"] == "space")
        angle = math.radians(-114 - 15 * ids.index(place_id))
        r = self.fit * 1.20
        return self.cx + r * math.cos(angle), self.cy + r * math.sin(angle), 1.0

    def _orbit(self):
        """Gezegenlerin yörüngesi: kesik çizgi."""
        r, dash, gap = self.fit * 1.20, 3 * self.view.s, 6 * self.view.s
        for i in range(int(math.radians(112) * r / (dash + gap))):
            ends = [math.radians(-108) - (i * (dash + gap) + d) / r for d in (0, dash)]
            self._line([(self.cx + r * math.cos(a), self.cy + r * math.sin(a)) for a in ends], (255, 233, 168), 1.6 * self.view.s)

    def pin(self, place_id):
        """Yerin ekrandaki noktası ve görünürlüğü. Arkada kalan yer kürenin kenarına taşınır."""
        place = self.page.places[place_id]
        if place["kind"] == "space":
            return self._space(place_id)
        x, y, z = self._turned(_vector(place["lat"], place["lon"]))
        if z < 0:
            n = math.hypot(x, y) or 1
            x, y = x / n * 1.04, y / n * 1.04
        return self.cx + x * self.radius, self.cy - y * self.radius, z

    def _arc(self, a, b, steps=22):
        """İki yer arasında kürenin üstünden geçen yay: görünen parçaların listesi (piksel)."""
        pa, pb = self.page.places[a], self.page.places[b]
        if "space" in (pa["kind"], pb["kind"]):
            (x0, y0, _z0), (x1, y1, _z1) = self.pin(a), self.pin(b)
            mx, my = (x0 + x1) / 2 + (y1 - y0) * .18, (y0 + y1) / 2 - abs(x1 - x0) * .18
            return [[((1 - t) ** 2 * x0 + 2 * (1 - t) * t * mx + t * t * x1, (1 - t) ** 2 * y0 + 2 * (1 - t) * t * my + t * t * y1)
                     for t in (i / steps for i in range(steps + 1))]]
        sla, cla, lo0 = self.globe._angles()
        turn_x, turn_z, cx, cy, r = math.cos(lo0), math.sin(lo0), self.cx, self.cy, self.radius
        pieces, piece = [], []
        for vx, vy, vz in _bow((pa["lat"], pa["lon"]), (pb["lat"], pb["lon"]), steps):
            x, z = vx * turn_x - vz * turn_z, vx * turn_z + vz * turn_x
            y = vy * cla - z * sla
            if vy * sla + z * cla > 0 or x * x + y * y > 1:
                piece.append((cx + x * r, cy - y * r))
            elif piece:
                pieces.append(piece)
                piece = []
        return [p for p in pieces + [piece] if len(p) > 1]

    # =================================================================
    # ÇİZİM
    # =================================================================
    def draw(self, moving=False):
        """moving: küre dönüyor; kare Tk'ye uğramadan basılır, çabuk süzgeçle çizilir. Durunca bir kez moving=False çağrılır."""
        view = self.view
        if not view.w or self.page.mode != "kure" or self.scene is None:
            return
        if moving and Painter.available and view.winfo_viewable():
            if self.holes is None:                   # hareket başlıyor: önce Tk bekleyen işini bitirsin, sonra kareler basılsın
                view.delete("yer")
                view.update_idletasks()
                edge = int(4 * view.s)               # düğmelerin çevresine çizilen kırmızı kalem de korunur
                self.holes = [(a - edge, b - edge, c + edge, d + edge)
                              for a, b, c, d in (view.bbox(item) for item in view.find_withtag("ustte||geri"))]
            self.painter.show(self._picture(False), 0, 0, self.holes)
            return
        moved, self.offsets, self.holes = self.holes is not None, self._fan_out(), None
        base = view.base.copy()
        base.paste(self._picture(True), (0, 0))
        view.base = base
        view.show_floor()
        if moved:
            view.floor.repaint()
        self._aim()
        self._draw_hover()

    def settle(self):
        """Yarıda kalan bir dönüş varsa son hâli zemine işlenir (yoksa Tk ekranı yenileyince eski kare görünürdü)."""
        if self.holes is not None:
            self.draw()

    def _picture(self, smooth):
        """Sahnenin, sağdaki kâğıda kadar olan kısmı: küre ve üstündeki her şey."""
        page, r = self.page, 17 * self.view.s
        picture = self.scene.copy()
        if self.detail and not smooth:
            ball, part, edge = self.globe.growing(self.radius, self.box, self.detail)
            ball = strips.resize(ball, edge.size, Image.BILINEAR, part)
        else:
            ball, edge = self.globe.picture(self.radius, self.box, smooth)
        picture.paste(ball, self.corner, edge)
        self.hits, self.strokes, self.stickers = [], [], []
        if any(p["kind"] == "space" for p in page.places.values()):
            self._orbit()
        if page.path:
            self._draw_path(r)
        elif page.selected in page.node_place:
            self._draw_selected(r)
        else:
            self._draw_places(r)
        print_art.strokes(picture, self.strokes, smooth)
        for look, x, y in self.stickers:
            picture.paste(look, (x, y), look)
        dark, x, y = self.shadow
        picture.paste((10, 5, 2), (x, y), dark)
        return picture

    def _line(self, points, color, width):
        self.strokes.append((points, color, width))

    def _stick(self, look, x, y, hang=False):
        """Hazır resmi noktaya ortalar (hang: noktanın altına asar)."""
        self.stickers.append((look, round(x - look.width / 2), round(y if hang else y - look.height / 2)))

    def _face(self, node, x, y, r, ring, width=3, dim=False):
        self._stick(self.page.portrait(node, max(16, int(r * 2) // 2 * 2), ring, max(2, int(width * self.view.s)), dim), x, y)
        self.hits.append((x, y, r, "kisi", node))

    def _badge(self, x, y, text):
        self._stick(self._caption(text, 11, True), x, y)

    def _label(self, x, y, text, strong=False):
        self._stick(self._caption(text, 12, strong), x, y, hang=True)

    def _caption(self, text, size, strong):
        s = self.view.s
        return print_art.caption(text, round(size * TEXT_GROW * s), GOLD if strong else PAPER, DARK, line=max(1, int(1.5 * s)), pad=(.40, .08))

    # ---- Seçim yokken: bütün yerler ve ağ
    def _network(self):
        """Bütün ağ, yerden yere: aynı iki yer arasına tek çizgi. [(yer, yer, renk)]"""
        page = self.page
        enabled = page.enabled_types()
        key = (page.data.version, page.universe_filter.get(), tuple(sorted(enabled)))
        if key != self._net_key:
            pairs = {}
            for edge in page.data.graph.edges():     # [VERİ YAPISI: GRAPH] kenarlar
                a, b = page.node_place.get(edge["source"]), page.node_place.get(edge["target"])
                if a and b and a["id"] != b["id"] and edge["type"] in enabled:
                    pairs.setdefault(tuple(sorted((a["id"], b["id"]))), edge["type"])
            colors = {kind: print_art.mix(config.relation_color(kind), OCEAN, .35) for kind in set(pairs.values())}
            self._net, self._net_key = [(a, b, colors[kind]) for (a, b), kind in pairs.items()], key
        return self._net

    def _draw_places(self, r):
        page, s = self.page, self.view.s
        if self.place is None:
            for a, b, color in self._network():
                for piece in self._arc(a, b, steps=12):
                    self._line(piece, color, 1.4 * s)
        taken = []
        order = sorted(page.groups.items(), key=lambda item: (item[0] != self.place, -len(item[1][1])))
        for place_id, (_point, members) in order:
            x, y, z = self.pin(place_id)
            if z < .04:
                continue
            if place_id == self.place:
                self._draw_fan(place_id, members, x, y, r, taken)
                continue
            clear = all(math.hypot(x - a, y - b) > c + r for a, b, c in taken)
            if not clear or (self.place and self.place in page.groups):
                dot = 4.5 * s
                self._stick(print_art.dot(round(dot * 2) + 1, GOLD, line=1.5 * s), x, y)
                self.hits.append((x, y, dot * 1.8, "yer", place_id))
                continue
            leader = members[0]
            self._face(leader, x, y, r, config.universe_color(page.data.get_character(leader).get("universe")))
            if len(members) > 1:
                self.hits[-1] = (x, y, r, "yer", place_id)
                self._badge(x + r * .85, y - r * .75, str(len(members)))
            taken.append((x, y, r + 4 * s))

    def _draw_fan(self, place_id, members, x, y, r, taken):
        """Bir yerdeki karakterler iğnenin çevresinde halkalar hâlinde açılır."""
        for node in members:
            dx, dy = self.offsets.get(node, (0, 0))
            self._line([(x, y), (x + dx, y + dy)], print_art.rgb(GOLD), 1.6 * self.view.s)
        for node in members:
            dx, dy = self.offsets.get(node, (0, 0))
            self._face(node, x + dx, y + dy, r, config.universe_color(self.page.data.get_character(node).get("universe")))
            taken.append((x + dx, y + dy, r))
        self._label(x, y + 8 * self.view.s, f"{self.page.places[place_id]['name']}  ({len(members)})", True)

    # ---- Yelpaze: portreler iğnelerinin çevresine dağılır
    def _fan_out(self, lat=None, lon=None):
        """Portrelerin iğnelerine uzaklığı. lat, lon: kürenin varacağı açı (verilmezse şimdiki açısı)."""
        angle = self.globe.lat, self.globe.lon
        if lat is not None:
            self.globe.lat, self.globe.lon = lat, lon
        groups, size = self._fans()
        offsets = self._spread(groups, 17 * self.view.s * size)
        self.globe.lat, self.globe.lon = angle
        return offsets

    def _fans(self):
        """Yelpaze gibi açılan yerler: ([(yer, karakterler)], portre boyu çarpanı)."""
        page, groups = self.page, {}
        if page.path:
            for node in page.path:
                groups.setdefault(page.node_place[node]["id"], []).append(node)
            return list(groups.items()), 1.25
        if page.selected in page.node_place:
            for node in [page.selected] + [n for n, _kind in self._links()]:
                groups.setdefault(page.node_place[node]["id"], []).append(node)
        elif self.place in page.groups:
            groups[self.place] = page.groups[self.place][1]
        return list(groups.items()), 1.0

    def _links(self):
        """Seçili karakterin açık türdeki bağlantıları: [(komşu, tür)]"""
        page = self.page
        enabled = page.enabled_types()
        return [(n, e["type"]) for n, e in page.data.graph.neighbors(page.selected)                     # [VERİ YAPISI: GRAPH]
                if n in page.node_place and e["type"] in enabled]

    def _spread(self, groups, r):
        """Portreler üst üste binmesin: her biri iğnesinden başlayıp boş yer bulana dek halka halka uzaklaşır."""
        s, taken, offsets, gap = self.view.s, [], {}, 2 * r + 5 * self.view.s
        limit_x, limit_y, top = self.scene.width - r, self.view.h - 60 * s - r, 64 * s + r
        near = gap * gap * .92
        for place_id, nodes in groups:
            px, py, _z = self.pin(place_id)
            for node in nodes:
                found = None
                for ring in range(0 if len(nodes) == 1 else 1, 12):       # kalabalık yerde iğnenin üstü boş kalır
                    count = max(1, ring * 6)
                    for k in range(count):
                        a = 2 * math.pi * k / count - math.pi / 2 + ring * .4
                        x, y = px + ring * gap * .92 * math.cos(a), py + ring * gap * .92 * math.sin(a)
                        if r < x < limit_x and top < y < limit_y and all((x - a0) ** 2 + (y - b0) ** 2 >= near for a0, b0 in taken):
                            found = (x, y)
                            break
                    if found:
                        break
                x, y = found or (px, py)
                taken.append((x, y))
                offsets[node] = (x - px, y - py)
        return offsets

    # ---- Seçili karakter ve komşuları
    def _draw_selected(self, r):
        page, s, links = self.page, self.view.s, self._links()
        center, home = page.selected, page.node_place[page.selected]["id"]
        groups = {home: [center]}
        for node, _kind in links:
            groups.setdefault(page.node_place[node]["id"], []).append(node)
        spots, pins = {}, {place_id: self.pin(place_id) for place_id in groups}
        for place_id, nodes in groups.items():
            x, y, z = pins[place_id]
            for node in nodes:
                dx, dy = self.offsets.get(node, (0, 0))
                spots[node] = (x + dx, y + dy, z)
        kinds, colors = dict(links), {kind: print_art.rgb(config.relation_color(kind)) for _node, kind in links}
        for place_id, nodes in groups.items():
            members = [n for n in nodes if n != center]
            if place_id != home and members:
                for kind in sorted({kinds[n] for n in members}):
                    for piece in self._arc(home, place_id):
                        self._line(piece, DARK, 5.5 * s)
                        self._line(piece, colors[kind], 3 * s)
            for node in members:
                line = [spots[center][:2] if place_id == home else pins[place_id][:2], spots[node][:2]]
                self._line(line, DARK, 4 * s)
                self._line(line, colors[kinds[node]], 2.2 * s)
        for node, kind in links:
            x, y, z = spots[node]
            self._face(node, x, y, r, config.relation_color(kind), dim=z < 0)
        x, y, _z = spots[center]
        self._face(center, x, y, r * 1.5, GOLD, 4)
        self._label(x, y + r * 1.5 + 4 * s, page.data.character_name(center), True)

    # ---- BFS yolu
    def _draw_path(self, r):
        page, s = self.page, self.view.s
        path, progress = page.path, page.path_reveal * max(1, len(page.path) - 1)
        spots = {}
        for node in path:
            x, y, z = self.pin(page.node_place[node]["id"])
            dx, dy = self.offsets.get(node, (0, 0))
            spots[node] = (x + dx, y + dy, z)
        for i, (a, b) in enumerate(zip(path, path[1:])):
            portion = animation.clamp01(progress - i)
            if portion <= 0:
                break
            edge = page.data.graph.get_edge(a, b)
            color = print_art.rgb(config.relation_color(edge["type"]) if edge else GOLD)
            pa, pb = page.node_place[a]["id"], page.node_place[b]["id"]
            pieces = self._arc(pa, pb) if pa != pb else []
            chain = animation.trace([spots[a][:2]] + [p for piece in pieces for p in piece] + [spots[b][:2]], portion)
            self._line(chain, DARK, 9 * s)
            self._line(chain, color, 5 * s)
        for i, node in enumerate(path):
            x, y, _z = spots[node]
            reached = i <= progress + 1e-6
            self._face(node, x, y, r * 1.25, GOLD if reached else "#8A7C66", 4, dim=not reached)
            if reached:
                self._badge(x + r, y - r, str(i + 1))
                self._label(x, y + r * 1.25 + 4 * s, page.data.character_name(node), i in (0, len(path) - 1))

    def _draw_hover(self):
        """Fare bir portrenin üstündeyken altında adı yazar (kare yeniden çizilmez)."""
        view, page = self.view, self.page
        view.delete("yer")
        for x, y, r, kind, key in self.hits if self.hover else ():
            if (kind, key) == self.hover:
                if kind == "kisi":
                    text = f"{page.data.character_name(key)}, {page.data.graph.degree(key)} bağlantı"
                else:
                    count = len(page.groups[key][1])
                    text = page.places[key]["name"] + (f", {count} karakter" if count > 1 else f", {page.data.character_name(page.groups[key][1][0])}")
                look = self._caption(text, 12, True)
                view.picture(x - look.width / 2, y + r + 4 * view.s, look, tags="yer", name="yer_adi")
                return

    # =================================================================
    # HAREKET
    # =================================================================
    def stop(self):
        self.detail = None
        for anim in (self._spin, self._tween):
            if anim:
                anim.cancel()
        self._spin = self._tween = None

    @property
    def busy(self):
        """Küre şu an kendiliğinden ya da elle dönüyor mu?"""
        return self._drag is not None or any(anim and anim.running for anim in (self._spin, self._tween))

    def _animated(self):
        return animation.enabled(self.page.app) and self.view.winfo_viewable()

    def rotate_to(self, place_id, duration=.8, done=None):
        """Küreyi, yer ortaya gelecek biçimde çevirir; portreler bu sırada yelpazedeki yerlerine açılır."""
        place = self.page.places.get(place_id)
        self.stop()
        if not place or place["kind"] == "space":
            self.rearrange()
            return
        lat, lon = max(-55, min(55, place["lat"] * .8)), place["lon"]
        start = (self.globe.lat, self.globe.lon)
        delta = (lon - start[1] + 180) % 360 - 180
        if self.scene is None or not self._animated():
            self.globe.lat, self.globe.lon = lat, lon
            self.draw()
            return
        if abs(delta) + abs(lat - start[0]) < 1:     # zaten orada: yalnızca portreler yerlerine kayar
            self.rearrange()
            return
        before, after = self.offsets, self._fan_out(lat, lon)

        def update(t):
            self.globe.lat, self.globe.lon = animation.lerp(start[0], lat, t), start[1] + delta * t
            self.offsets = _between(before, after, t)
            self.draw(moving=t < 1)
        self._tween = animation.tween(self.view, duration, update, done, animation.ease_in_out_cubic)

    def play_path(self):
        """BFS yolu: küre, zincirin o anki halkasını izleyerek döner."""
        page = self.page
        self.stop()
        stops, points = [page.node_place[n] for n in page.path], [(self.globe.lat, self.globe.lon)]
        for place in stops:                          # gezegenlerde küre olduğu yerde kalır
            points.append((max(-55, min(55, place["lat"] * .8)), place["lon"]) if place["kind"] != "space" else points[-1])
        last = self._middle_of([p for p in stops if p["kind"] != "space"])
        if last:                                     # sonunda küre zincirin tamamını gösterecek açıya döner
            points.append(last)
        for i in range(1, len(points)):              # hep kısa yönden dönsün
            points[i] = (points[i][0], points[i - 1][1] + (points[i][1] - points[i - 1][1] + 180) % 360 - 180)
        if self.scene is None or not self._animated():
            page.path_reveal, (self.globe.lat, self.globe.lon) = 1.0, points[-1]
            self.draw()
            return
        fans = [self._fan_out(*point) for point in points]

        def update(t):
            exact = t * (len(points) - 1)
            i = min(int(exact), len(points) - 2)
            f = animation.ease_in_out_cubic(exact - i)
            self.globe.lat = animation.lerp(points[i][0], points[i + 1][0], f)
            self.globe.lon = animation.lerp(points[i][1], points[i + 1][1], f)
            self.offsets = _between(fans[i], fans[i + 1], f)
            page.path_reveal = animation.clamp01((exact - 1 + 1e-9) / max(1, len(stops) - 1))
            self.draw(moving=t < 1)
        self._tween = animation.tween(self.view, .5 + .75 * (len(points) - 1), update, None, animation.linear)

    @staticmethod
    def _middle_of(places):
        """Yerlerin ortasına bakan (enlem, boylam)."""
        total = [sum(axis) for axis in zip(*(_vector(p["lat"], p["lon"]) for p in places))]
        if len(places) < 2 or math.hypot(*total) < .2:
            return None
        n = math.hypot(*total)
        return math.degrees(math.asin(total[1] / n)) * .8, math.degrees(math.atan2(total[0], total[2]))

    def rearrange(self, duration=.22):
        """Küre durdu ya da görünenler değişti: portreler yelpazedeki yeni yerlerine kayar."""
        self.stop()
        if self.scene is None:
            return
        before, after = self.offsets, self._fan_out()
        if not self._animated() or _between(before, after, 0) == after:
            self.draw()
            return

        def update(t):
            self.offsets = _between(before, after, t)
            self.draw(moving=t < 1)
        self._tween = animation.tween(self.view, duration, update)

    # =================================================================
    # FARE
    # =================================================================
    def _on_globe(self, x, y, reach=1.0):
        return self.page.mode == "kure" and math.hypot(x - self.cx, y - self.cy) <= self.radius * reach and x < self.page.sheet_x

    def _hit(self, x, y):
        best = None
        for hx, hy, r, kind, key in self.hits:
            if math.hypot(hx - x, hy - y) <= r + 2:
                best = (kind, key)                   # sonra çizilen üsttedir
        return best

    def _press(self, event):
        self.struck = None
        if self.page.mode != "kure" or self.view.spot_at(event.x, event.y) or event.x > self.page.sheet_x:
            return
        self.stop()
        self._drag = {"x": event.x, "y": event.y, "lat": self.globe.lat, "lon": self.globe.lon, "moved": False,
                      "turn": self._on_globe(event.x, event.y, 1.05), "trail": [(time.perf_counter(), event.x, event.y)]}

    def _move(self, event):
        drag = self._drag
        if not drag or not drag["turn"]:
            return
        dx, dy = event.x - drag["x"], event.y - drag["y"]
        if abs(dx) + abs(dy) > 5:
            drag["moved"] = True
        if drag["moved"]:
            drag["trail"] = drag["trail"][-5:] + [(time.perf_counter(), event.x, event.y)]
            k = 57.3 / self.radius
            self.globe.lon, self.globe.lat = drag["lon"] - dx * k, max(-75, min(75, drag["lat"] + dy * k))
            if self._job is None:                    # birikmiş fare olayları tek karede toplanır
                self._job = self.view.after(animation.wait(self._began, FRAME), self._follow)

    def _follow(self):
        """Sürüklenen kürenin bir karesi."""
        self._job, self._began = None, time.perf_counter()
        if self._drag:
            self.draw(moving=True)

    def _release(self, event):
        drag, self._drag = self._drag, None
        if not drag:
            return
        if not drag["moved"]:
            self.settle()
            self._clicked(self._hit(event.x, event.y))
            return
        t0, x0, y0 = drag["trail"][0]
        seconds = max(.02, time.perf_counter() - t0)
        speed = [-(event.x - x0) / seconds * 57.3 / self.radius, (event.y - y0) / seconds * 57.3 / self.radius]
        if not animation.enabled(self.page.app) or math.hypot(*speed) < 12:
            self.rearrange()
            return
        last = [0.0]

        def tick(now):                               # sürtünmeyle yavaşlar
            dt, last[0] = now - last[0], now
            self.globe.lon += speed[0] * dt
            self.globe.lat = max(-75, min(75, self.globe.lat + speed[1] * dt))
            for i in (0, 1):
                speed[i] *= .04 ** dt
            if math.hypot(*speed) < 6:
                self.rearrange()
                return False
            self.draw(moving=True)
            return True
        self._spin = animation.Loop(self.view, tick, animation.FRAME_MS)

    def _clicked(self, hit):
        page, self.struck = self.page, hit
        if hit is None:
            self.place = None
            if page.selected or page.path:
                page._clear_selection()
            else:
                page.refresh_side(top=True)
                self.rearrange()
        elif len(self._people(hit)) > 1:
            self.place = hit[1]
            page.refresh_side(top=True)
            self.rotate_to(hit[1], .5)
        else:
            page._select(*self._people(hit))

    def _people(self, hit):
        """Tıklanan portredeki karakterler (kalabalık yerlerde birden çok)."""
        kind, key = hit
        return [key] if kind == "kisi" else self.page.groups[key][1]

    def _double(self, event):
        """Çabuk gelen ikinci basış (Tk bunu ayrı bir olay sayar, _press çağrılmaz). İlk tık karakteri seçti ve küre dönmeye başladı:
        ikinci tık başka yere denk gelse de o karakter açılır. İlk tık portreye değmediyse bu da öteki basışlar gibidir."""
        if self.view.spot_at(event.x, event.y):
            self.view._click(event)
        elif self.struck is None:
            self._press(event)
        elif self.page.mode == "kure" and len(self._people(self.struck)) == 1:
            self.page.app.show_page("comicverse", character_id=self._people(self.struck)[0])

    def _point(self, event):
        self.mouse = event.x, event.y
        if self.page.mode == "kure" and not self._drag and self._aim() and self.holes is None:       # küre dönerken ad yazılmaz, durunca yazılır
            self._draw_hover()

    def _aim(self):
        """Farenin altındaki portreyi bulur; değiştiyse True (fare durur, küre dönerken de değişir)."""
        before, self.hover = self.hover, self._hit(*self.mouse)
        if self.hover != before:
            self.view.configure(cursor="hand2" if self.hover else "fleur" if self._on_globe(*self.mouse) else "")
        return self.hover != before

    def _wheel(self, delta):
        if self.page.mode == "kure":
            self.set_zoom(self.zoom * (1.12 if delta > 0 else 1 / 1.12))

    def set_zoom(self, zoom):
        """Yakınlaştırır: küre yeni boyuna kayarak büyür. Art arda dönen tekerlek birikir."""
        self.zoom = max(1.0, min(2.4, zoom))
        if self.scene is None:
            return
        self.stop()
        start, goal = self.radius, self.fit * self.zoom
        if not self._animated() or abs(goal - start) < 1:
            self._zoomed()
            self.draw()
            return

        self.detail = min(self.globe.DETAIL, math.ceil(max(start, goal) / 60) * 60)

        def update(t):
            self._zoomed(self.fit * self.zoom if t >= 1 else start * (goal / start) ** t)
            self.draw(moving=t < 1)
        self._tween = animation.tween(self.view, .18, update, None, animation.ease_out_cubic)
