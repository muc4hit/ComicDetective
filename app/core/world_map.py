"""
world_map.py — İlişki haritasının DÜNYA HARİTASI zemini ve karakterlerin haritadaki yerleri.

Veriler:
  • data/seed/world_map.json : Ülke sınırları — Natural Earth 1:110m (kamu malı / public domain).
  • data/seed/places.json    : Karakterlerin memleketi / üssü olan yerler (gerçek şehir ve ülkeler,
                               Latveria, Wakanda, Gotham, Metropolis gibi kurgusal yerler ve uzay).
  • Her karakterin "home" alanı bir yerin id'sidir (ör. Wolverine -> "kanada").

Koordinatlar:
  Dünya, Miller silindirik izdüşümüyle (Mercator'a benzer ama kutuplarda daha az şişer) düz bir
  dikdörtgene açılır. "Dünya birimi": genişlik 1.0; yükseklik de aynı ölçekle hesaplanır. Haritanın
  üstünde gezegenler için ince bir "UZAY" şeridi vardır (Titan, Apokolips, Krypton…).

Yerleşim (spread_layout):
  Aynı yerdeki karakterler iğnenin (pin) etrafına halkalar hâlinde dizilir, sonra birbirine ve
  iğnelere çarpmayacak şekilde itilir; her karakter kendi iğnesine zayıf bir yayla bağlıdır.
  Hesap ekran pikselinde yapılır, yani yakınlaştırınca kalabalık şehirler (New York, Gotham)
  kendi yerlerine doğru toplanır. Yakın düğümler yalnızca komşu ızgara hücrelerinde aranır
  ([VERİ YAPISI: DICTIONARY] hücre -> düğümler), böylece her arama O(n²) değil ~O(n) olur; arama
  da her adımda değil birkaç adımda bir yinelenir (81 karakter ~6 ms).
"""

import json
import logging
import math
import os
import random
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app import config
from app.core import courtesy

log = logging.getLogger(__name__)

LAT_MAX, LAT_MIN = 84.0, -57.0          # Antarktika gösterilmez
SPACE_H = 0.075                          # Uzay şeridinin yüksekliği (dünya birimi)


def _miller(lat):
    return 1.25 * math.log(math.tan(math.pi / 4 + 0.4 * math.radians(lat)))


_Y_TOP, _Y_BOTTOM = _miller(LAT_MAX), _miller(LAT_MIN)
EARTH_H = (_Y_TOP - _Y_BOTTOM) / (2 * math.pi)
WORLD_W, WORLD_H = 1.0, SPACE_H + EARTH_H

PLACE_KINDS = ("city", "country", "fictional", "space")
# "home" alanı boş veya bilinmeyen karakterler buraya (Güney Pasifik) konur
UNKNOWN_PLACE = {"id": "", "name": "Konumu belirtilmemiş", "kind": "unknown", "universe": "", "lat": -40.0,
                 "lon": -135.0, "note": "Haritada yeri seçilmemiş karakterler (formdan konum seçilebilir)."}


def project(lat, lon):
    """Enlem/boylam -> dünya koordinatı (x: 0..1 batıdan doğuya, y: yukarıdan aşağıya)."""
    lat = max(LAT_MIN, min(LAT_MAX, float(lat)))
    return (float(lon) + 180.0) / 360.0, SPACE_H + (_Y_TOP - _miller(lat)) / (2 * math.pi)


def place_point(place):
    """Bir yerin dünya koordinatı. Uzaydaki yerler üst şeritte (x, y: şerit içindeki oran)."""
    if place.get("kind") == "space":
        return float(place["x"]), float(place["y"]) * SPACE_H
    return project(place["lat"], place["lon"])


# =====================================================================
# VERİLERİN YÜKLENMESİ (bir kez okunur, sonra önbellekten gelir)
# =====================================================================
@lru_cache(maxsize=None)
def load_places():
    """id -> yer sözlüğü. Hatalı kayıtlar atlanır (program çökmez)."""
    path = os.path.join(config.SEED_DIR, "places.json")
    places = {}
    try:
        with open(path, encoding="utf-8") as f:
            records = json.load(f)
    except (OSError, ValueError) as error:
        log.error("Harita yerleri okunamadı: %s", error)
        return places
    for record in records:
        try:
            if not record.get("id") or record.get("kind") not in PLACE_KINDS:
                raise ValueError("id/kind eksik")
            place = dict(record, universe=record.get("universe", ""), note=record.get("note", ""))
            place["point"] = place_point(place)
            places[place["id"]] = place
        except (KeyError, TypeError, ValueError) as error:
            log.warning("Harita yeri atlandı (%s): %s", record.get("id"), error)
    return places


def unknown_place():
    return dict(UNKNOWN_PLACE, point=place_point(UNKNOWN_PLACE))


def get_place(place_id):
    return load_places().get(place_id or "")


def home_of(character):
    """Karakterin haritadaki yeri; konumu yoksa 'Konumu belirtilmemiş'."""
    return get_place((character or {}).get("home")) or unknown_place()


def places_for_universe(universe):
    """Formdaki konum listesi: gerçek yerler + o evrenin kurgusal yerleri (ada göre sıralı)."""
    result = [p for p in load_places().values() if p["universe"] in ("", universe)]
    return sorted(result, key=lambda p: p["name"].lower())


@lru_cache(maxsize=None)
def load_countries():
    """Ülke sınırları, dünya koordinatına çevrilmiş olarak:
    [{"id": "CAN", "name": "Kanada", "rings": [[(x, y), ...], ...], "bbox": (x0, y0, x1, y1)}]"""
    path = os.path.join(config.SEED_DIR, "world_map.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as error:
        log.error("Dünya haritası okunamadı: %s", error)
        return ()
    countries = []
    for record in data.get("countries", []):
        rings = []
        for flat in record.get("rings", []):
            ring = [project(flat[i + 1], flat[i]) for i in range(0, len(flat) - 1, 2)]
            if len(ring) >= 3:
                rings.append(ring)
        if not rings:
            continue
        xs = [x for ring in rings for x, _y in ring]
        ys = [y for ring in rings for _x, y in ring]
        countries.append({"id": record.get("id", ""), "name": record.get("name", ""), "rings": rings,
                          "bbox": (min(xs), min(ys), max(xs), max(ys))})
    return tuple(countries)


def country(country_id):
    for item in load_countries():
        if item["id"] == country_id:
            return item
    return None


# =====================================================================
# YERLEŞİM: aynı yerdeki karakterleri iğnenin etrafına dağıt
# =====================================================================
STEPS, SEARCH_EVERY = 36, 6              # İtme adımı sayısı; yakın olanlar kaç adımda bir yeniden aranır


def spread_layout(groups, scale, min_dist, pin_dist=None):
    """groups : {yer_id: ((x, y) dünya koordinatı, [düğüm id'leri, önemliden önemsize])}
    scale    : 1 dünya birimi kaç piksel (yakınlaştırma)
    min_dist : iki düğüm merkezi arasındaki en küçük mesafe (piksel)
    Dönüş    : {düğüm: (x, y) dünya koordinatı}"""
    pin_dist = min_dist * 0.75 if pin_dist is None else pin_dist
    nodes, anchors, xs, ys, pins = [], [], [], [], []
    for _place_id, ((ax, ay), members) in sorted(groups.items()):
        px, py = ax * scale, ay * scale
        pins.append((px, py))
        placed, ring = 0, 1
        while placed < len(members):
            radius = min_dist * 0.95 * ring
            count = min(max(1, int(2 * math.pi * radius / min_dist)), len(members) - placed)
            for k in range(count):
                angle = -math.pi / 2 + 2 * math.pi * k / count + (ring - 1) * 0.5     # İlk düğüm iğnenin üstünde
                nodes.append(members[placed + k])
                anchors.append((px, py))
                xs.append(px + math.cos(angle) * radius)
                ys.append(py + math.sin(angle) * radius)
            placed += count
            ring += 1

    for step in range(STEPS):
        courtesy.give_way()                                  # (komşu yakınlıklar yan iş parçacığında hesaplanır: arayüz beklemesin)
        if step % SEARCH_EVERY == 0:
            pairs, blocked = _close_ones(xs, ys, pins, min_dist, pin_dist)
        if step < STEPS - 12:                                # Kendi iğnesine doğru yay; son adımlarda yalnızca çakışmalar çözülür
            for i, (px, py) in enumerate(anchors):
                xs[i] += (px - xs[i]) * 0.06
                ys[i] += (py - ys[i]) * 0.06
        for i, px, py in blocked:                            # İğnelerin (ve isimlerinin) üstüne binme
            dx, dy = xs[i] - px, ys[i] - py
            dist = math.hypot(dx, dy)
            if dist < pin_dist:
                if dist < 1e-6:
                    dx, dy, dist = 0.0, -1.0, 1.0
                push = (pin_dist - dist) / dist
                xs[i] += dx * push
                ys[i] += dy * push
        for i, j in pairs:                                   # Birbirine değenler yarı yarıya itilir, sonraki çift yeni yerleri görür
            dx, dy = xs[j] - xs[i], ys[j] - ys[i]
            dist = math.hypot(dx, dy)
            if dist < min_dist:
                if dist < 1e-6:                              # Tam üst üste: sabit bir yöne it
                    dx, dy, dist = math.cos(i * 2.399), math.sin(i * 2.399), 1.0
                push = (min_dist - dist) / 2 / dist
                xs[i] -= dx * push
                ys[i] -= dy * push
                xs[j] += dx * push
                ys[j] += dy * push
    return {node: (x / scale, y / scale) for node, x, y in zip(nodes, xs, ys)}


def _close_ones(xs, ys, pins, min_dist, pin_dist):
    """Birbirine değebilecek kadar yakın düğüm çiftleri [(i, j)] ve düğüm-iğne ikilileri [(i, x, y)].
    [VERİ YAPISI: DICTIONARY] ızgara hücresi -> düğümler: her düğüm yalnızca komşu hücrelerdekilerle karşılaştırılır."""
    spare = min_dist * 0.6                                   # sonraki aramaya kadar yaklaşabilecekler de listeye girer
    cell, near, near_pin = max(min_dist, pin_dist) + spare, (min_dist + spare) ** 2, (pin_dist + spare) ** 2
    around, grid, pairs, blocked = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)], {}, [], []
    for i, (x, y) in enumerate(zip(xs, ys)):
        grid.setdefault((int(x // cell), int(y // cell)), []).append(i)
    for (gx, gy), members in grid.items():
        for dx, dy in around:
            others = grid.get((gx + dx, gy + dy))
            if others:
                pairs += [(i, j) for i in members for j in others if j > i and (xs[j] - xs[i]) ** 2 + (ys[j] - ys[i]) ** 2 < near]
    for px, py in pins:
        gx, gy = int(px // cell), int(py // cell)
        for dx, dy in around:
            blocked += [(i, px, py) for i in grid.get((gx + dx, gy + dy), ()) if (px - xs[i]) ** 2 + (py - ys[i]) ** 2 < near_pin]
    return pairs, blocked


# =====================================================================
# ZEMİN ÇİZİMİ (Pillow): okyanus, uzay şeridi, enlem/boylam ağı, kıtalar
# =====================================================================
# Her evrenin kendi dünya haritası teması
THEMES = {
    "Tümü": {"title": "ORTAK DÜNYA · MARVEL + DC", "ocean": (22, 40, 76), "ocean_dot": (32, 56, 102),
             "land": (40, 98, 142), "land_dot": (54, 122, 170), "border": (18, 44, 78), "glow": (255, 206, 31),
             "grid": (32, 54, 96), "space": (14, 18, 30)},
    "Marvel": {"title": "MARVEL DÜNYASI · EARTH-616", "ocean": (58, 18, 20), "ocean_dot": (82, 26, 26),
               "land": (164, 40, 32), "land_dot": (192, 58, 44), "border": (84, 18, 16), "glow": (255, 206, 31),
               "grid": (80, 28, 28), "space": (24, 12, 14)},
    "DC": {"title": "DC DÜNYASI · PRIME EARTH", "ocean": (12, 30, 66), "ocean_dot": (18, 44, 92),
           "land": (16, 84, 160), "land_dot": (28, 106, 190), "border": (8, 36, 80), "glow": (96, 206, 240),
           "grid": (20, 46, 92), "space": (8, 14, 28)},
    "Diğer": {"title": "DİĞER EVRENLER", "ocean": (18, 48, 44), "ocean_dot": (26, 66, 60),
              "land": (34, 112, 92), "land_dot": (48, 136, 112), "border": (12, 52, 44), "glow": (255, 206, 31),
              "grid": (28, 66, 60), "space": (10, 22, 22)},
}
DOT_STEP = 7                             # Yarım ton (halftone) nokta aralığı, piksel


def theme(key):
    return THEMES.get(key, THEMES["Tümü"])


@lru_cache(maxsize=8)
def _dot_texture(width, height, base, dot):
    """Çizgi roman baskısındaki gibi düzenli nokta deseni (bir adım büyük üretilir; kaydırınca desen haritayla
    birlikte kayar). Desen iki sırada bir yinelenir: o iki sıra bir kez yazılır, gerisi çoğaltılır."""
    width, height, base, dot = width + DOT_STEP, height + DOT_STEP * 2, bytes(base), bytes(dot)
    plain, block = base * width, []
    for shift in (0, DOT_STEP // 2):
        dotted = b"".join(dot if 0 <= x - shift < 2 else base for x in range(DOT_STEP))
        block += [(dotted * (width // DOT_STEP + 1))[:width * 3]] * 2 + [plain] * (DOT_STEP - 2)
    return Image.frombytes("RGB", (width, height), b"".join(block[y % len(block)] for y in range(height)))


@lru_cache(maxsize=1)
def _stars():
    rng = random.Random(616)                 # Hep aynı yıldızlar
    return tuple((rng.random(), rng.random() * SPACE_H * 0.92, rng.choice((1, 1, 1, 2)), rng.randint(90, 230))
                 for _ in range(420))


def render_view(width, height, scale, center, theme_key):
    """Ekranda görünen bölgenin harita zeminini çizer (PIL RGB görüntüsü).
    scale : 1 dünya birimi kaç piksel;  center : ekranın ortasına gelen dünya noktası."""
    t = theme(theme_key)
    cx, cy = center
    ox, oy = width / 2 - cx * scale, height / 2 - cy * scale          # Dünya (0, 0) noktasının ekrandaki yeri

    def to_screen(x, y):
        return x * scale + ox, y * scale + oy

    sx, sy = math.floor(-ox) % DOT_STEP, math.floor(-oy) % (DOT_STEP * 2)
    image = _dot_texture(width, height, t["ocean"], t["ocean_dot"]).crop((sx, sy, sx + width, sy + height))
    draw = ImageDraw.Draw(image)

    # Uzay şeridi: koyu gökyüzü + yıldızlar, altında ince "atmosfer" çizgisi
    left, top = to_screen(0, 0)
    right, bottom = to_screen(1, SPACE_H)
    if bottom > 0:
        draw.rectangle((0, 0, width, bottom), fill=t["space"])         # Dünyanın üstü hep uzay
        for x, y, size, light in _stars():
            px, py = (int(v) for v in to_screen(x, y))
            if 0 <= px < width and 0 <= py < height:
                color = tuple(min(255, int(c * 0.25 + light * 0.75)) for c in (200, 205, 235))
                draw.rectangle((px, py, px + size - 1, py + size - 1), fill=color)
        glow = t["glow"]
        for i, alpha in enumerate((0.55, 0.28, 0.12)):
            color = tuple(int(g * alpha + o * (1 - alpha)) for g, o in zip(glow, t["ocean"]))
            draw.line((0, bottom + i, width, bottom + i), fill=color)

    # Enlem / boylam ağı (30°'de bir); ekvator biraz daha belirgin
    earth_top, earth_bottom = to_screen(0, SPACE_H)[1], to_screen(0, WORLD_H)[1]
    for lon in range(-180, 181, 30):
        x = to_screen((lon + 180) / 360, 0)[0]
        if 0 <= x <= width:
            draw.line((x, max(0, earth_top), x, min(height, earth_bottom)), fill=t["grid"])
    for lat in (-30, 0, 30, 60):
        y = to_screen(0, project(lat, 0)[1])[1]
        if 0 <= y <= height:
            color = tuple(min(255, c + 10) for c in t["grid"]) if lat == 0 else t["grid"]
            draw.line((max(0, left), y, min(width, right), y), fill=color)

    # Kıtalar: 2 kat büyük maskeye çizilip küçültülür (kenarlar yumuşak olur)
    ss = 2
    land = Image.new("L", (width * ss, height * ss), 0)
    borders = Image.new("L", (width * ss, height * ss), 0)
    land_draw, border_draw = ImageDraw.Draw(land), ImageDraw.Draw(borders)
    view = ((0 - ox) / scale, (0 - oy) / scale, (width - ox) / scale, (height - oy) / scale)
    for item in load_countries():
        courtesy.give_way()                                 # (yan iş parçacığında çizilirken arayüz beklemesin)
        x0, y0, x1, y1 = item["bbox"]
        if x1 < view[0] or x0 > view[2] or y1 < view[1] or y0 > view[3]:
            continue                                        # Görünmeyen ülke çizilmez
        for ring in item["rings"]:
            points = [((x * scale + ox) * ss, (y * scale + oy) * ss) for x, y in ring]
            land_draw.polygon(points, fill=255)
            border_draw.line(points + [points[0]], fill=255, width=ss)
    land, borders = land.reduce(ss), borders.reduce(ss)

    # Kıtaların çevresinde kalın mürekkep çizgisi
    # (Bulanıklaştırıp eşiklemek kıyıyı dışarı doğru genişletir; MaxFilter'dan ~5 kat hızlı)
    coast = land.filter(ImageFilter.GaussianBlur(2.5)).point(lambda v: min(255, max(0, v - 16) * 6))
    image.paste((12, 14, 20), (0, 0), ImageChops.subtract(coast, land))
    land_texture = _dot_texture(width, height, t["land"], t["land_dot"]).crop((sx, sy, sx + width, sy + height))
    image.paste(land_texture, (0, 0), land)
    image.paste(t["border"], (0, 0), borders.point(lambda v: v * 0.8))
    return image
