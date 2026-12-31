"""
uret.py — Uygulamanın kullandığı bütün kareleri ve konum bilgilerini üretir (bkz. render.py).

    assets/ofis/oda_00..12.jpg        : ana ekran; fareyle sağa sola bakarken gösterilen kareler
    assets/ofis/ucus/<bölüm>_01..jpg  : kameranın eşyaya uçuşu
    assets/ofis/<bölüm>.jpg           : bölümün zemini (yakın çekim)
    assets/ofis/sahne.json            : kameralar ve eşyaların 3B köşeleri (tıklama alanları bunlardan hesaplanır)
"""

import json
import os

import numpy as np
from PIL import Image

import dokular
import sahne
from render import grade, ink_lines

WIDE, SMALL = (1920, 1200), (1200, 750)
PAN_FRAMES, PAN_REACH = 13, .30                   # ana ekran kareleri ve kameranın sağa sola gidebildiği uzaklık (m)
FLIGHT_FRAMES = 12
OBJECTS = {                                       # tıklanan eşya -> sahnedeki parça grupları
    "investigation": ["pano"], "data_structures": ["tahta"], "library": ["kitaplik"], "collection": ["vitrin"],
    "events": ["dolap"], "settings": ["ayar"], "arcade": ["atari"], "doom": ["tv"], "comicverse": ["kartotek"],
    "relationship_map": ["kure"], "history": ["gunluk"], "dashboard": ["gazete"], "search": ["buyutec"],
}


def pan_camera(index):
    k = (index / (PAN_FRAMES - 1) * 2 - 1) * PAN_REACH
    hub = sahne.HUB
    return dict(eye=(hub["eye"][0] + k, hub["eye"][1], hub["eye"][2] - abs(k) * .12),
                look=(hub["look"][0] - k * .10, hub["look"][1], hub["look"][2]), fov=hub["fov"])


def flight_camera(view, t):
    """t: 0 ana ekran, 1 bölümün yakın çekimi. Yavaş başlar, hızlanır, yavaşça durur."""
    t = min(1, max(0, t))
    e = t * t * t * (t * (t * 6 - 15) + 10)
    hub = sahne.HUB
    lerp = lambda a, b, k: tuple(np.array(a, float) * (1 - k) + np.array(b, float) * k)
    look = lerp(hub["look"], view["look"], min(1, e * 1.25))             # önce bakış döner, sonra kamera varır
    return dict(eye=lerp(hub["eye"], view["eye"], e), look=look, fov=hub["fov"] * (1 - e) + view["fov"] * e)


def save(renderer, path, variant, cam0, cam1, size, samples, quality):
    color, info = renderer.shoot(variant, cam0, cam1, *size, samples)
    _c, fine = renderer.shoot(variant, dict(cam0, aperture=0), dict(cam1, aperture=0), size[0] * 2, size[1] * 2, 0)
    if cam1.get("aperture"):                      # bulanık arka planda keskin mürekkep çizgisi olmasın
        fine[..., 2] = np.where(fine[..., 2] > cam1["focus"] * 1.5, 60, fine[..., 2])
        fine[fine[..., 2] >= 60] = (0, 0, 60, -1)
    edge = ink_lines(fine, .9)
    edge = edge.reshape(size[1], 2, size[0], 2).mean(axis=(1, 3))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    grade(color, edge=edge).save(path, quality=quality, subsampling=0 if quality > 88 else 2, optimize=True)
    print("yazildi", os.path.basename(path), flush=True)


def everything(renderer, out, only=None):
    view_of = sahne.VIEWS
    wanted = lambda name: only is None or name in only
    write_info(renderer, out)
    if wanted("doku"):
        dokular.globe_map().save(os.path.join(out, "dunya.jpg"), quality=90)
    for name, view in view_of.items():
        if wanted(name):
            save(renderer, os.path.join(out, f"{name}.jpg"), name, view, view, WIDE, 150, 90)
    if wanted("oda"):
        for i in range(PAN_FRAMES):
            cam = pan_camera(i)
            save(renderer, os.path.join(out, f"oda_{i:02d}.jpg"), "oda", cam, cam, WIDE, 130, 90)
    for name in OBJECTS:
        if name in view_of and wanted("ucus") or only and "ucus_" + name in only:
            for i in range(1, FLIGHT_FRAMES + 1):
                t, d = i / FLIGHT_FRAMES, .30 / FLIGHT_FRAMES
                save(renderer, os.path.join(out, "ucus", f"{name}_{i:02d}.jpg"), "oda", flight_camera(view_of[name], t - d),
                     flight_camera(view_of[name], t + d if i < FLIGHT_FRAMES else t), SMALL, 56, 82)


def write_info(renderer, out):
    model = renderer.scene("oda")[0]
    corners = {name: [model.corners[g] for g in groups] for name, groups in OBJECTS.items()}
    cams = {"hub": [pan_camera(i) for i in range(PAN_FRAMES)], "views": sahne.VIEWS}
    surface = {name: sahne.SURFACES[name] for name in sahne.SURFACES}
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "sahne.json"), "w", encoding="utf-8") as handle:
        json.dump({"objects": corners, "cameras": cams, "surfaces": surface, "flight": FLIGHT_FRAMES}, handle,
                  default=lambda v: [round(float(x), 4) for x in v], indent=1)
