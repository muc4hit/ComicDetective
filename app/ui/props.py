"""
props.py — Raflarda ve vitrinde duran eşyalar: 3B kitaplar ve ayakta duran karakter kartları.

Shelf bir rafın üstüne eşya dizer:
    • Eşyalar teker teker yerine konur (çizimi sırası gelince yapılır; pencere donmaz)  [VERİ YAPISI: QUEUE]
    • Fare bir kitabın üstüne gelince kitap kapağını bize döner ve öne çıkar
    • Çizilmiş kitap bir daha çizilmez  [VERİ YAPISI: DICTIONARY]
"""

import copy
import math
import time

from PIL import Image, ImageDraw

from app import config
from app.core import art3d, images, print_art
from app.data_structures.queue import Queue

INK = print_art.INK
REST, HOT = 34, 5                                # kitabın durduğu ve fareye döndüğü açı


def spine_image(comic, title, w, h):
    """Kitabın sırtı: evrenin renginde, adı yukarıdan aşağı yazılı."""
    color = print_art.rgb(config.universe_color(comic.get("universe")))
    strip = Image.new("RGB", (max(8, int(h)), max(6, int(w))), color)
    draw = ImageDraw.Draw(strip)
    draw.rectangle((0, 0, h * .06, w), fill=print_art.YELLOW)
    draw.rectangle((h * .94, 0, h, w), fill=INK)
    face = print_art.font("harf", max(7, w * .62))
    text = title
    while len(text) > 3 and face.getlength(text) > h * .80:
        text = text[:-2].rstrip() + "…"
    draw.text((h * .10, w / 2), text, font=face, fill=(255, 255, 255), anchor="lm")
    return strip.rotate(-90, expand=True)


def mark_cover(cover, record, progress):
    """Okuma durumu kapağın üstünde bir ayraç olarak durur."""
    status = record.get("status") if record else None
    if status not in config.READING_STATUSES:
        return cover
    text = {"okunuyor": f"%{round(progress * 100)}" if progress else "Okunuyor", "okunacak": "Sırada", "okundu": "Okundu"}[status]
    fill = {"okunuyor": print_art.YELLOW, "okunacak": (143, 205, 228), "okundu": (150, 214, 150)}[status]
    tag = print_art.caption(text, max(9, cover.height // 15), fill=fill, line=max(1, cover.height // 160))
    cover.paste(tag, (0, int(cover.height * .97) - tag.height), tag)
    return cover


class Shelf:
    """Bir SceneView'in üstündeki bir raf sırası. items: [{"key", "comic"|"character", "command", ...}]"""

    _sprites = {}                                # (kayıt, görsellerin sürümü, boy, açı…) -> (RGBA, x, y, ön yüz)

    def __init__(self, view, tag):
        self.view, self.tag = view, tag
        self.pending, self._job, self.photos = Queue(), None, {}

    def understudy(self, view):
        """Provadaki eşi (bkz. office.DryView): eşyaları çizip saklar, ekrana bir şey koymaz."""
        twin = copy.copy(self)
        twin.view, twin.pending, twin._job, twin.photos = view, Queue(), None, {}
        return twin

    # ---- Çizimler
    def _sprite(self, item, height, hot):
        record, progress = item.get("record"), item.get("progress", 0.0)
        kind = "comic" if "comic" in item else "character"
        entry = item[kind]
        key = (kind, entry["id"], images.changes, int(height), hot, item.get("mark"), record and record.get("status"), round(progress, 2))
        look = self._sprites.get(key)
        if look is None:
            if len(self._sprites) > 260:
                self._sprites.clear()
            if kind == "comic":
                size = (int(height * 2 / 3 * 1.1), int(height * 1.1))
                cover = mark_cover(images.comic_cover_pil(entry, size).convert("RGB"), record, progress)
                spine = spine_image(entry, item.get("title") or entry.get("title", ""), height * .10, height * 1.1)
                look = art3d.book(cover, spine, 0, 0, height, HOT if hot else REST, lift=.16 if hot else 0)
            else:
                from app.ui.carousel import card_face
                from app.ui.widgets import headline
                face = card_face(lambda box: images.character_pil(entry, box), (height * .71, height), headline(entry["name"], entry),
                                 entry.get("real_name") or "", config.universe_color(entry.get("universe")), bool(item.get("star")))
                angle, depth = (0, -.14) if hot else (-26, 0)
                quad = art3d.card_quad(0, -height / 2, height * .71, height, angle, depth)
                low = max(p[1] for p in quad)                       # kartın alt kenarı rafa değsin
                quad = [(x, y - low) for x, y in quad]
                look = (*art3d.warp(face if hot else art3d.shade(face, .12), quad), quad)
            look[0].shared = True                    # Tk karşılığı da bir kez yapılır (bkz. office.stock_photo)
            self._sprites[key] = look
        return look

    def footprint(self, kind, height):
        """Bir eşyanın rafta kapladığı genişlik."""
        a = math.radians(REST)
        return height * (2 / 3 * math.cos(a) + .10 * math.sin(a)) + height * .10 if kind == "comic" else height * .71 * .9 + height * .12

    # ---- Dizme
    def clear(self):
        self.pending.clear()
        self.photos = {}
        self.view.delete(self.tag)
        self.view.clear_spots(self.tag)

    def fill(self, items, xs, base, height):
        """items[i], alt ortası (xs[i], base) olacak şekilde durur."""
        self.clear()
        for item, x in zip(items, xs):
            self.pending.enqueue((item, x, base, height))           # [VERİ YAPISI: QUEUE]
        if self._job is None:
            self._work()

    def _work(self):
        """Her turda ~14 ms'lik iş yapılır: raf dolarken pencere akıcı kalır."""
        self._job = None
        if not self.view.winfo_exists():
            return
        end = time.perf_counter() + .014
        while not self.pending.is_empty():
            self._put(*self.pending.dequeue())
            if time.perf_counter() > end:
                break
        self._front()
        if not self.pending.is_empty():
            self._job = self.view.after(4, self._work)

    def finish(self):
        """Bekleyen eşyaların hepsini hemen yerine koyar (testler ve ekran görüntüsü için)."""
        while not self.pending.is_empty():
            self._put(*self.pending.dequeue())
        self._front()

    def _front(self):
        """Levhalar, adlar, yıldızlar ve düğmeler eşyaların önünde kalır (tıklamada da)."""
        for tag in ("raf", "ustte"):
            self.view.tag_raise(tag)
        self.view.lower_spots(self.tag)
        self.view.raise_back()

    def _put(self, item, x, base, height):
        view, name = self.view, f"{self.tag}_{item['key']}"
        look, dx, dy, quad = self._sprite(item, height, False)
        shadow = view.photos.get("golge") or view.photo("golge", art3d.drop_shadow((height * .60, height * .03), height * .035, 150))
        view.create_image(int(x), int(base - height * .01), image=shadow, tags=(self.tag, name + "_golge"))
        self.photos[name] = view.tk_image(look)
        image = view.create_image(int(x + dx), int(base + dy), anchor="nw", image=self.photos[name], tags=(self.tag, name))

        def hover(on):
            if not view.find_withtag(name):
                return
            picture, hx, hy, _quad = self._sprite(item, height, on)
            self.photos[name + "*"] = view.tk_image(picture)
            view.itemconfigure(image, image=self.photos[name + "*"])
            view.coords(image, int(x + hx), int(base + hy))
            if on:
                view.tag_raise(name)
                view.tag_raise("ustte")
        view.spot([(x + px, base + py) for px, py in quad] if quad else (x + dx, base + dy, x + dx + look.width, base + dy + look.height),
                  item["command"], hover, self.tag)
