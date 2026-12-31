"""
render.py — Ofisin bütün karelerini ekran kartında üretir ve assets/ofis klasörüne yazar.

    python render.py deneme oda 960 48          -> tek kare (deneme)
    python render.py hepsi                       -> ana ekran, bölüm yakın çekimleri, kamera uçuşları, konum bilgileri

Yalnızca tasarımı değiştirmek isteyen çalıştırır ve "moderngl" paketini ister:  pip install moderngl numpy pillow
Uygulamanın kendisi bu dosyayı kullanmaz; hazır üretilmiş karelerle çalışır.
"""

import json
import math
import os
import sys
import time

import moderngl
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dokular  # noqa: E402
import sahne  # noqa: E402

OUT = os.path.abspath(os.path.join(HERE, "..", "..", "assets", "ofis"))


class Renderer:
    def __init__(self):
        self.ctx = moderngl.create_standalone_context(require=430)
        with open(os.path.join(HERE, "isin.glsl"), encoding="utf-8") as handle:
            self.shader = self.ctx.compute_shader(handle.read())
        self.scenes, self.targets = {}, {}

    def scene(self, variant):
        if variant not in self.scenes:
            atlas = dokular.Atlas()
            model = sahne.build(variant, atlas)
            prims, groups, lights = model.finish()
            used = atlas.y + atlas.row + 4
            size = 1 << math.ceil(math.log2(used))
            picture = atlas.image.crop((0, 0, atlas.size, size)).transpose(Image.Transpose.FLIP_TOP_BOTTOM) if False else atlas.image.crop((0, 0, atlas.size, size))
            prims[:, 6, 1] *= atlas.size / size
            prims[:, 6, 3] *= atlas.size / size
            texture = self.ctx.texture(picture.size, 4, picture.tobytes())
            texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.scenes[variant] = (model, self.ctx.buffer(prims.tobytes()), self.ctx.buffer(groups.tobytes()),
                                    self.ctx.buffer(lights.tobytes()), texture, len(groups), len(lights) // 2)
        return self.scenes[variant]

    def set(self, name, value):
        if name in self.shader:
            self.shader[name] = value

    def shoot(self, variant, cam0, cam1, width, height, samples):
        """cam0 -> cam1 arası kameranın hareketidir (aynıysa kare nettir, farklıysa hareket bulanıklığı olur)."""
        _model, prims, groups, lights, texture, ngroups, nlights = self.scene(variant)
        size = (width, height)
        if size not in self.targets:
            self.targets[size] = (self.ctx.texture(size, 4, dtype="f4"), self.ctx.texture(size, 4, dtype="f4"))
        accum, gbuf = self.targets[size]
        prims.bind_to_storage_buffer(0)
        groups.bind_to_storage_buffer(1)
        lights.bind_to_storage_buffer(2)
        accum.bind_to_image(0, read=True, write=True)
        gbuf.bind_to_image(1, read=True, write=True)
        texture.use(0)
        self.set("atlas", 0)
        self.set("ngroups", ngroups)
        self.set("nlights", nlights)
        self.set("res", (width, height))
        for i, cam in enumerate((cam0, cam1)):
            self.set(f"eye{i}", tuple(map(float, cam["eye"])))
            self.set(f"look{i}", tuple(map(float, cam["look"])))
            self.set(f"fov{i}", float(cam["fov"]))
        self.set("aperture", float(cam1.get("aperture", 0)))
        self.set("focus", float(cam1.get("focus", 1)))
        groups_x, groups_y = (width + 7) // 8, (height + 7) // 8
        self.set("pass_kind", 1)
        self.shader.run(groups_x, groups_y)
        self.set("pass_kind", 0)
        step = 2
        self.set("spp", step)
        for frame in range(samples // step):
            self.set("frame", frame)
            self.shader.run(groups_x, groups_y)
            self.ctx.finish()
        if not samples:
            return None, np.frombuffer(gbuf.read(), np.float32).reshape(height, width, 4).copy()
        raw = np.frombuffer(accum.read(), np.float32).reshape(height, width, 4)
        info = np.frombuffer(gbuf.read(), np.float32).reshape(height, width, 4).copy()
        return despeckle(raw[..., :3] / raw[..., 3:4]), info


# =====================================================================
# GÖRÜNTÜ İŞLEME: ton eşleme + mürekkep çizgileri
# =====================================================================
def despeckle(c):
    """Tek tük kalan parlak noktaları (az örnekli ışınlar) komşularının düzeyine indirir."""
    light = c.max(axis=2)
    p = np.pad(light, 1, mode="edge")
    around = np.stack([p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx])
    limit = np.partition(around, 5, axis=0)[5] * 1.15 + .004
    return c * np.minimum(1, limit / np.maximum(light, 1e-5))[..., None]


def blur(a, sigma):
    r = max(1, int(sigma * 2.5))
    k = np.exp(-np.arange(-r, r + 1) ** 2 / (2 * sigma * sigma)).astype(np.float32)
    k /= k.sum()
    for axis in (0, 1):
        pad = [(r, r) if i == axis else (0, 0) for i in range(a.ndim)]
        b = np.pad(a, pad, mode="edge")
        out = np.zeros_like(a)
        n = a.shape[axis]
        for i, w in enumerate(k):
            out += w * (b[i:i + n] if axis == 0 else b[:, i:i + n])
        a = out
    return a


def ink_lines(info, strength=1.0):
    """Nesnelerin kenarlarına çizgi roman mürekkebi: yüzey yönü, derinlik veya nesne değişen yerler."""
    nx, nz, depth, obj = (info[..., i] for i in range(4))
    edge = np.zeros(depth.shape, np.float32)
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        a = (slice(0, -1) if dy else slice(None), slice(0, -1) if dx == 1 else slice(1, None) if dx == -1 else slice(None))
        b = (slice(1, None) if dy else slice(None), slice(1, None) if dx == 1 else slice(0, -1) if dx == -1 else slice(None))
        da, db = depth[a], depth[b]
        near = np.minimum(da, db)
        jump = np.clip((np.abs(da - db) / near - .02) * 28, 0, 1)
        turn = np.clip((np.abs(nx[a] - nx[b]) + np.abs(nz[a] - nz[b]) - .45) * 2.4, 0, 1) * np.clip(1.6 - near / 7.5, .25, 1)
        other = (obj[a] != obj[b]) * .0
        e = np.maximum(np.maximum(jump, turn * .75), other)
        edge[a] = np.maximum(edge[a], e)
        edge[b] = np.maximum(edge[b], e * .8)
    return np.clip(edge * strength, 0, 1)


def grade(color, info=None, exposure=1.9, lines=1.0, edge=None):
    glow = blur(np.clip(color - 1.0, 0, 6), max(2, color.shape[1] / 160))               # parlak yerlerin ışıması
    c = (color + glow * .22) * exposure
    c = c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14)                              # film tonu (ACES)
    c = np.clip(c, 0, 1) ** (1 / 2.2)
    gray = c.mean(axis=2, keepdims=True)
    c = gray + (c - gray) * 1.22                                                         # baskı renkleri gibi doygun
    c = c * .97 + np.array([.016, .014, .030])
    if info is not None and lines:
        edge = ink_lines(info, lines)
    if edge is not None:
        e = edge[..., None]
        c = c * (1 - e * .86) + np.array([.035, .025, .03]) * e * .86
    h, w = c.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    vignette = 1 - .34 * np.clip(((x / w - .5) ** 2 * 1.5 + (y / h - .5) ** 2 * 1.5) * 1.5, 0, 1)[..., None]
    return Image.fromarray((np.clip(c * vignette, 0, 1) * 255 + .5).astype(np.uint8))


def project(cam, point, width=1.0, height=1 / 1.6):
    """3B noktanın karedeki yeri (genişliğe göre oran)."""
    eye, look = np.array(cam["eye"], float), np.array(cam["look"], float)
    f = (look - eye) / np.linalg.norm(look - eye)
    up = np.array([0, 0, -1.0]) if abs(f[1]) > .999 else np.array([0, 1.0, 0])
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    d = np.array(point, float) - eye
    k = math.tan(math.radians(cam["fov"]) / 2)
    z = d @ f
    return (d @ r / z / k + 1) / 2, ((-(d @ u) / z / k) / (height / width) + 1) / 2


if __name__ == "__main__":
    start = time.time()
    if sys.argv[1] == "deneme":
        variant, width, samples = sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
        r = Renderer()
        cam = sahne.HUB if variant == "oda" else sahne.VIEWS[variant]
        color, info = r.shoot(variant, cam, cam, width * 2, int(width / 1.6) * 2, samples)
        picture = grade(color, info, lines=.9).resize((width, int(width / 1.6)), Image.LANCZOS)
        picture.save(sys.argv[5])
        print("sure", round(time.time() - start, 1), "parca", len(r.scenes[variant][0].prims))
    else:
        import uret
        uret.everything(Renderer(), OUT, sys.argv[2].split(",") if len(sys.argv) > 2 else None)
        print("toplam", round(time.time() - start), "sn")
