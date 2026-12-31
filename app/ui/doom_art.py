"""
doom_art.py — Gizli Doom sayfasının tuval (Canvas) çizimleri.

Hiçbir dış görsel kullanılmaz: demir maske, kapüşon, kale kuleleri, bayraklar ve
taş duvar; çokgen (polygon), çizgi ve dikdörtgenlerle programın kendisi tarafından
çizilir. Böylece telifli bir afiş veya çizim kopyalanmamış olur.
"""

import random

from app import config
from app.ui import animation

D = config.DOOM_COLORS


def _pts(cx, cy, scale, points):
    """(-50..50) aralığındaki göreli noktaları tuval koordinatlarına çevirir."""
    out = []
    for x, y in points:
        out += [cx + x * scale, cy + y * scale]
    return out


def draw_mask(canvas, cx, cy, height, tags=(), hood=True):
    """Kapüşonlu demir maske çizer. Gözlerin kimliklerini döndürür (parlama animasyonu için).

    height: maskenin (kapüşon dahil) piksel yüksekliği. Çizim 100 birimlik bir
    kare içinde tasarlandı; scale = height / 120.
    """
    s = height / 120
    if hood:
        # Kapüşon: yumuşatılmış (smooth) çokgen, pelerin yeşili
        canvas.create_polygon(_pts(cx, cy, s, [(-48, 44), (-54, -6), (-42, -44), (-16, -60), (16, -60), (42, -44),
                                               (54, -6), (48, 44), (30, 60), (0, 52), (-30, 60)]),
                              smooth=True, fill=D["green_hover"], outline=D["green"], width=max(1, int(2 * s)),
                              tags=tags)
        canvas.create_polygon(_pts(cx, cy, s, [(-38, 36), (-42, -6), (-32, -36), (-12, -48), (12, -48), (32, -36),
                                               (42, -6), (38, 36), (0, 50)]),
                              smooth=True, fill="#04100A", outline="", tags=tags)
    # Yüz plakası: köşeli demir
    canvas.create_polygon(_pts(cx, cy, s, [(-30, -40), (30, -40), (34, -10), (30, 22), (20, 40), (0, 46), (-20, 40),
                                           (-30, 22), (-34, -10)]),
                          fill=D["iron"], outline=D["iron_dark"], width=max(1, int(2 * s)), tags=tags)
    # Işık: plakanın sol yarısı biraz daha açık (hacim hissi)
    canvas.create_polygon(_pts(cx, cy, s, [(-30, -40), (0, -40), (0, 46), (-20, 40), (-30, 22), (-34, -10)]),
                          fill=animation.mix_color(D["iron"], "#FFFFFF", 0.12), outline="", tags=tags)
    canvas.create_line(_pts(cx, cy, s, [(-31, -17), (31, -17)]), fill=D["iron_dark"], width=max(1, int(2 * s)),
                       tags=tags)
    # Göz yarıkları
    eyes = [canvas.create_polygon(_pts(cx, cy, s, pts), fill="#040705", outline="", tags=tags)
            for pts in ([(-25, -12), (-6, -12), (-8, -3), (-23, -5)], [(25, -12), (6, -12), (8, -3), (23, -5)])]
    # Burun sırtı, yanak çizgileri
    canvas.create_line(_pts(cx, cy, s, [(0, -15), (0, 12)]), fill=D["iron_dark"], width=max(1, int(2 * s)), tags=tags)
    for side in (-1, 1):
        canvas.create_line(_pts(cx, cy, s, [(30 * side, 0), (17 * side, 15)]), fill=D["iron_dark"],
                           width=max(1, int(1.5 * s)), tags=tags)
    # Ağız ızgarası
    canvas.create_rectangle(*_pts(cx, cy, s, [(-14, 20), (14, 30)]), fill="#0B0F0D", outline=D["iron_dark"],
                            tags=tags)
    for x in (-8, -3, 3, 8):
        canvas.create_line(_pts(cx, cy, s, [(x, 20), (x, 30)]), fill=D["iron_dark"], width=max(1, int(1.4 * s)),
                           tags=tags)
    # Perçinler (pirinç)
    r = max(1.2, 1.8 * s)
    for x, y in ((-26, -33), (26, -33), (-28, 13), (28, 13)):
        px, py = cx + x * s, cy + y * s
        canvas.create_oval(px - r, py - r, px + r, py + r, fill=D["brass"], outline="", tags=tags)
    return eyes


def draw_castle(canvas, cx, base_y, u, tags=(), color="#0A140E", edge="#14251A", rng=None):
    """Latveria kalesinin silueti. u: birim (kule genişliği ~1.4u). Pencerelerin
    kimliklerini döndürür (titreşen ışıklar için).

    Kuleler: (sol kenarın cx'e göre konumu, genişlik, yükseklik, sivri çatı mı)."""
    rng = rng or random.Random(7)            # Sabit tohum: kale her çizimde aynı görünür
    towers = [(-5.4, 1.3, 4.8, False), (-3.6, 1.8, 6.6, True), (-1.0, 2.0, 8.4, True), (1.5, 1.8, 6.8, True),
              (3.8, 1.3, 4.6, False)]
    # Kuleleri bağlayan sur
    canvas.create_rectangle(cx - 5.0 * u, base_y - 3.2 * u, cx + 4.8 * u, base_y, fill=color, outline="", tags=tags)
    _merlons(canvas, cx - 5.0 * u, cx + 4.8 * u, base_y - 3.2 * u, u * 0.36, color, tags)
    windows = []
    for left, width, height, spire in towers:
        x0, x1 = cx + left * u, cx + (left + width) * u
        top = base_y - height * u
        canvas.create_rectangle(x0, top, x1, base_y, fill=color, outline="", tags=tags)
        canvas.create_line(x0, top, x0, base_y, fill=edge, width=max(1, int(u * 0.08)), tags=tags)
        if spire:     # Sivri külah çatı + bayrak direği
            canvas.create_polygon(x0 - 0.18 * u, top, (x0 + x1) / 2, top - 1.6 * u, x1 + 0.18 * u, top,
                                  fill=color, outline="", tags=tags)
            tip = top - 1.6 * u
            canvas.create_line((x0 + x1) / 2, tip, (x0 + x1) / 2, tip - 0.8 * u, fill=D["iron_dark"],
                               width=max(1, int(u * 0.07)), tags=tags)
        else:
            _merlons(canvas, x0, x1, top, u * 0.3, color, tags)
        # Pencereler: kulenin ortasında dikey sıra
        rows = int(height / 1.6)
        for i in range(rows):
            if rng.random() < 0.35:
                continue
            wy = top + (0.9 + i * 1.5) * u
            wx = (x0 + x1) / 2
            windows.append(canvas.create_rectangle(wx - 0.11 * u, wy, wx + 0.11 * u, wy + 0.42 * u,
                                                   fill=D["green"], outline="", tags=tags))
    # Büyük kapı (sivri kemer)
    gate_w = 0.9 * u
    canvas.create_polygon(cx + 0.0 * u - gate_w, base_y, cx - gate_w, base_y - 1.4 * u, cx, base_y - 2.1 * u,
                          cx + gate_w, base_y - 1.4 * u, cx + gate_w, base_y, fill="#030705", outline=edge,
                          tags=tags)
    # Bayraklar (zümrüt yeşili, ucu V kesik) — 2. ve 4. kulelerin önünde
    for left, width, height, _spire in (towers[1], towers[3]):
        bx = cx + (left + width / 2) * u
        top = base_y - height * u + 0.7 * u
        bw = 0.42 * u
        canvas.create_polygon(bx - bw, top, bx + bw, top, bx + bw, top + 2.6 * u, bx, top + 2.1 * u,
                              bx - bw, top + 2.6 * u, fill=D["green"], outline="", tags=tags)
        r = bw * 0.55
        canvas.create_oval(bx - r, top + 0.8 * u - r, bx + r, top + 0.8 * u + r, outline=D["brass"],
                           width=max(1, int(u * 0.07)), tags=tags)
    return windows


def _merlons(canvas, x0, x1, top, size, color, tags):
    """Mazgallı (dişli) sur üstü."""
    x = x0
    while x + size <= x1 + 0.5:
        canvas.create_rectangle(x, top - size, x + size, top, fill=color, outline="", tags=tags)
        x += size * 2


def draw_stone_wall(canvas, x0, y0, x1, y1, brick, tags=()):
    """Ön plandaki eski taş duvar (tuğla deseni)."""
    canvas.create_rectangle(x0, y0, x1, y1, fill=D["stone"], outline="", tags=tags)
    canvas.create_line(x0, y0, x1, y0, fill=D["stone_light"], width=2, tags=tags)
    row_h = brick * 0.5
    y, row = y0 + row_h, 0
    while y < y1:
        canvas.create_line(x0, y, x1, y, fill="#141A16", tags=tags)
        y += row_h
    y, row = y0, 0
    while y < y1:
        x = x0 + (brick / 2 if row % 2 else 0)
        while x < x1:
            canvas.create_line(x, y, x, min(y + row_h, y1), fill="#141A16", tags=tags)
            x += brick
        y += row_h
        row += 1


def flame_points(x, y, size, t, seed):
    """Titreyen meşale alevi için çokgen noktaları (t: saniye)."""
    import math
    wobble = math.sin(t * 13 + seed) * 0.18 + math.sin(t * 7.3 + seed * 2) * 0.12
    h = size * (1.0 + 0.25 * math.sin(t * 9.1 + seed))
    return [x - size * 0.42, y, x - size * 0.3, y - h * 0.45, x + wobble * size, y - h,
            x + size * 0.3, y - h * 0.45, x + size * 0.42, y]
