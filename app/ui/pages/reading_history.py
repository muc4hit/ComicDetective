"""
reading_history.py — Okuma günlüğü: masada açık duran defter.

  • İlk sayfada sayılar (Okunuyor / Okunacak / Okundu, okunan toplam sayfa) ve deftere bantlanmış son okunanlar
  • Sonraki sayfalarda günlük kayıtları: kapak, elle çizilmiş ilerleme çubuğu, durum (yazıya tıklayınca değişir),
    Devam et, Dosyası, Sil
  • Sağ üstteki ayraçlar duruma göre süzer; alttaki köşeler (ya da tekerlek) yaprağı çevirir

Veriler data/db/user.json içindeki "reading" bölümünden okunur; okuyucu her
sayfa değişiminde bu bölümü günceller (bkz. DataManager.update_reading_progress).
"""

import random
from functools import lru_cache
from tkinter import messagebox

from PIL import Image, ImageDraw

from app import config
from app.core import art3d, images, print_art
from app.ui import animation
from app.ui.office import SceneView, ScenePage

FILTERS = {"Tümü": None, "Okunuyor": "okunuyor", "Okunacak": "okunacak", "Okundu": "okundu"}
LABEL_TO_STATUS = {label: key for key, label in config.READING_STATUSES.items()}
INK, PEN, RED, SOFT = print_art.INK, (28, 52, 120), print_art.RED, (110, 98, 80)
PER_PAGE = 4


@lru_cache(maxsize=4)
def tape_strip(s):
    """Yapışkan bant parçası (RGBA, ortak: değiştirilmez)."""
    return Image.new("RGBA", (int(54 * s), int(19 * s)), (238, 222, 160, 190)).rotate(-5, Image.BICUBIC, expand=True)


class ReadingHistoryPage(ScenePage):
    TITLE = "Okuma günlüğü"
    SUBTITLE = "Okunuyor, okunacak ve okunan çizgi romanlar"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.filter, self.leaf, self.items = "Tümü", 0, []
        self._turning = None
        self.view = SceneView(self, app, "history", self._compose, back=app.go_room)
        self.view.on_wheel(lambda delta: self.turn(-1 if delta > 0 else 1))
        for key, step in (("<Left>", -1), ("<Right>", 1), ("<Prior>", -1), ("<Next>", 1)):
            self.view.bind(key, lambda _e, d=step: self.turn(d))

    def on_show(self, status_filter=None, **_kwargs):
        if status_filter in FILTERS:
            self.filter, self.leaf = status_filter, 0
        self.view.focus_set()
        if not self.is_current(self.filter):         # Veri değişmediyse defter zaten hazır
            self.rebuild()

    def rebuild(self):
        self.mark_current(self.filter)
        self.prepare()
        self.show_view(self.view)
        if self.view.w:
            self.view.redraw()

    def prepare(self):
        self.items = self.data.reading_list(FILTERS[self.filter])
        self.leaf = max(0, min(self.leaf, self.leaves() - 1))

    def leaves(self):
        """Yaprak sayısı: ilk yaprağın solunda özet, sağında ilk kayıtlar vardır."""
        return 1 + max(0, -(-(len(self.items) - PER_PAGE) // (PER_PAGE * 2)))

    def turn(self, delta):
        """Yaprağı çevirir: sayfa ortadaki cilt çizgisine doğru katlanır, ardından yeni yaprak açılır."""
        leaf = max(0, min(self.leaf + delta, self.leaves() - 1))
        if leaf == self.leaf or self._turning:
            return
        view, old = self.view, self.view.base
        self.leaf = leaf
        if not animation.enabled(self.app) or old is None or not view.winfo_viewable():
            view.redraw()
            return
        view.redraw()
        middle, top, bottom = self._middle, 0, view.h
        side = (middle, view.w) if delta > 0 else (0, middle)                 # dönen yarı
        sheet = old.crop((int(side[0]), top, int(side[1]), bottom))
        other = view.base.crop((0, top, int(middle), bottom)) if delta > 0 else view.base.crop((int(middle), top, view.w, bottom))
        cover = view.create_image(0, 0, anchor="nw")
        still = view.create_image(0 if delta > 0 else int(middle), 0, anchor="nw",
                                  image=view.photo("duran", old.crop((0, 0, int(middle), bottom)) if delta > 0 else old.crop((int(middle), 0, view.w, bottom))))

        def frame(t):
            first = t < .5
            k = max(.02, abs(1 - 2 * t))
            picture = sheet if first else other
            small = art3d.shade(picture.resize((max(1, int(picture.width * k)), picture.height), Image.BILINEAR), .30 * (1 - k))
            right_half = (delta > 0) == first
            view.itemconfigure(cover, image=view.photo("donen", small))
            view.coords(cover, int(middle) if right_half else int(middle - small.width), 0)
            view.tag_raise(still)
            view.tag_raise(cover)

        def done():
            self._turning = None
            view.delete(cover, still)
            view.raise_back()
        self._turning = animation.tween(view, .34, frame, done, animation.ease_in_out_cubic)

    # =================================================================
    # ÇİZİM
    # =================================================================
    def _compose(self, view):
        s = view.s
        a, b, c, _d = view.surface("history")
        width = b[0] - a[0]
        self._middle = (a[0] + b[0]) / 2
        left = (a[0] + width * .095, self._middle - width * .055)             # sol sayfanın yazı alanı
        right = (self._middle + width * .06, b[0] - width * .045)
        top, bottom = 62 * s, view.h - 22 * s
        view.tab_row(list(FILTERS), self.filter, self._set_filter, right[0], 48 * s, 14, right[1] - right[0])
        start = 0 if self.leaf == 0 else PER_PAGE + (self.leaf - 1) * PER_PAGE * 2
        if self.leaf == 0:
            self._draw_summary(view, left[0], top, left[1] - left[0], bottom - top)
            pages = [(right, self.items[:PER_PAGE])]
        else:
            pages = [(left, self.items[start:start + PER_PAGE]), (right, self.items[start + PER_PAGE:start + PER_PAGE * 2])]
        step = (bottom - 34 * s - top) / PER_PAGE
        for (x0, x1), items in pages:
            for i, (comic, record) in enumerate(items):
                self._draw_entry(view, comic, record, x0, top + i * step, x1 - x0, step)
        if not self.items:
            view.ink(right[0], top + 30 * s, "Bu sayfada kayıt yok. Kitaplıkta bir çizgi romanı aç ya da dosyasından okuma durumunu seç; "
                                             "buraya kendiliğinden yazılır.", 19, "balon", PEN, width=right[1] - right[0], lines=6, leading=1.5)
            view.label_button(right[0], top + 190 * s, "Kitaplığa git", lambda: self.app.show_page("library"), "red", 15)
        if self.leaves() > 1:
            view.ink(self._middle, bottom - 4 * s, f"{self.leaf + 1} / {self.leaves()}", 14, "balon", SOFT, anchor="c")
            if self.leaf < self.leaves() - 1:
                view.label_button(right[1], bottom + 8 * s, "Yaprağı çevir", lambda: self.turn(1), "white", 13, "se")
            if self.leaf > 0:
                view.label_button(left[0], bottom + 8 * s, "Önceki yaprak", lambda: self.turn(-1), "white", 13, "sw")

    def _draw_summary(self, view, x, y, w, h):
        s, counts = view.s, self.data.reading_counts()
        pages = sum(r.get("page", 0) or 0 for _c, r in self.data.reading_list())
        y = view.ink(x, y, "Okuma günlüğüm", 34, "harf", INK, width=w) + 8 * s
        for label, value, target in ((f"Şu an {counts['okunuyor']} çizgi roman okuyorum", counts["okunuyor"], "Okunuyor"),
                                     (f"{counts['okunacak']} tanesi sırada bekliyor", counts["okunacak"], "Okunacak"),
                                     (f"{counts['okundu']} tanesini bitirdim", counts["okundu"], "Okundu"),
                                     (f"Toplam {pages} sayfa çevirdim", pages, None)):
            bottom = view.ink(x, y, label, 21, "balon", PEN if value else SOFT, width=w, leading=1.5)
            if target:
                view.link((x - 6 * s, y - 2 * s, x + w * .86, bottom - 3 * s), lambda t=target: self._set_filter(t))
            y = bottom
        recent = self.data.recent_reads(6)
        y = view.ink(x, y + 14 * s, "Son okuduklarım", 22, "harf", INK, width=w) + 6 * s
        if not recent:
            view.ink(x, y, "Okuyucuda açtığın çizgi romanların kapakları buraya yapışır.", 18, "balon", SOFT, width=w, lines=3, leading=1.4)
            return
        rng = random.Random(7)                       # her açılışta aynı eğiklik
        rows = 2 if len(recent) > 3 else 1
        ch = min((view.h - 30 * s - y) / rows - 34 * s, (w / 3 - 18 * s) * 1.5)
        for i, (comic, _record) in enumerate(recent):
            cx, cy = x + (i % 3) * w / 3, y + (i // 3) * (ch + 34 * s)
            cover = images.comic_cover_pil(comic, (int(ch * 2 / 3), int(ch))).convert("RGB")
            box = art3d.lay(view.base, cover, cx, cy + 8 * s, rng.uniform(-4, 4), 6 * s, 110, (2 * s, 4 * s))
            self._tape(view, box[0] + box[2] / 2, cy + 8 * s)
            view.ink(box[0] + box[2] / 2, cy + ch + 13 * s, f"%{round(self.data.reading_progress(comic['id']) * 100)}", 16, "balon", PEN, anchor="c")
            view.link((box[0], box[1], box[0] + box[2], box[1] + box[3]), lambda c=comic["id"]: self._continue(c))

    @staticmethod
    def _tape(view, x, y):
        strip = tape_strip(view.s)
        view.base.paste(strip, (int(x - strip.width / 2), int(y - strip.height / 2)), strip)

    def _draw_entry(self, view, comic, record, x, y, w, h):
        s, comic_id = view.s, comic["id"]
        draw = ImageDraw.Draw(view.base)
        ch = h - 26 * s
        cover = images.comic_cover_pil(comic, (int(ch * 2 / 3), int(ch))).convert("RGB")
        tilt = (-1.6, 1.4, -1.0, 2.0)[sum(map(ord, comic_id)) % 4]               # her açılışta aynı eğiklik
        box = art3d.lay(view.base, cover, x, y + 8 * s, tilt, 6 * s, 110, (2 * s, 4 * s))
        self._tape(view, box[0] + box[2] / 2, y + 8 * s)
        view.link((box[0], box[1], box[0] + box[2], box[1] + box[3]), lambda: self._continue(comic_id))
        tx = x + ch * 2 / 3 + 20 * s
        tw = x + w - tx
        when = record.get("last_opened") or record.get("updated_at") or ""
        view.ink(x + w, y + 6 * s, when[:16], 13, "balon", SOFT, anchor="r")
        low = view.ink(tx, y + 4 * s, self.data.comic_display_title(comic), 21, "balon", INK, width=tw - 112 * s, leading=1.35)
        # İlerleme: elle çizilmiş çubuk
        progress = self.data.reading_progress(comic_id)
        total = record.get("total_pages") or comic.get("page_count") or 0
        bw, by = min(tw * .52, 210 * s), low + 5 * s
        rng = random.Random(comic_id)
        wobble = lambda: rng.uniform(-1.2, 1.2) * s
        line = max(1, int(2 * s))
        draw.line([(tx + wobble(), by + wobble()), (tx + bw + wobble(), by + wobble()), (tx + bw + wobble(), by + 13 * s + wobble()),
                   (tx + wobble(), by + 13 * s + wobble()), (tx + wobble(), by + wobble())], fill=PEN, width=line)
        hatch = tx + 3 * s
        while hatch < tx + bw * progress - 2 * s:    # dolu kısım kalemle taranır
            draw.line([(hatch, by + 11 * s), (min(hatch + 6 * s, tx + bw), by + 2 * s)], fill=RED, width=line)
            hatch += 4.5 * s
        view.ink(tx + bw + 10 * s, by - 5 * s, f"sayfa {record.get('page', 0)} / {total}" if total else "dosyasız kayıt", 15, "balon", PEN,
                 width=tw - bw - 10 * s)
        # Durum: yazıya tıklayınca değişir; şu anki, kalemle halka içine alınmıştır
        sx, sy = tx, by + 20 * s
        for label in config.READING_STATUSES.values():
            face = print_art.font("balon", 16 * s)
            lw = face.getlength(label)
            current = config.READING_STATUSES.get(record.get("status")) == label
            view.ink(sx + 6 * s, sy, label, 16, "balon", INK if current else SOFT)
            if current:
                draw.ellipse((sx - 1 * s, sy - 1 * s, sx + lw + 13 * s, sy + 25 * s), outline=RED, width=line)
            else:
                view.link((sx, sy, sx + lw + 12 * s, sy + 24 * s), lambda lab=label: self._change_status(comic_id, lab))
            sx += lw + 20 * s
        bx, by = tx, min(y + h - 40 * s, sy + 32 * s)
        if self.data.comic_file_path(comic):
            text = "Devam et" if self.data.resume_page(comic_id) > 1 else "Tekrar oku" if record.get("status") == "okundu" else "Oku"
            bx += view.label_button(bx, by, text, lambda: self.app.open_reader(comic_id), "red", 13)[0] + 4 * s
        bx += view.label_button(bx, by, "Dosyası", lambda: self.app.show_page("library", comic_id=comic_id), "white", 13)[0] + 4 * s
        view.label_button(bx, by, "Sil", lambda: self._remove(comic_id), "white", 13)
        draw.line([(x, y + h - 2 * s), (x + w, y + h - 2 * s)], fill=(196, 178, 140), width=1)

    # =================================================================
    # İŞLEMLER
    # =================================================================
    def _set_filter(self, label):
        self.filter, self.leaf = label, 0
        self.rebuild()

    def _continue(self, comic_id):
        if self.data.comic_file_path(self.data.get_comic(comic_id)):
            self.app.open_reader(comic_id)
        else:
            self.app.show_page("library", comic_id=comic_id)

    def _change_status(self, comic_id, label):
        self.data.set_reading_status(comic_id, LABEL_TO_STATUS[label])
        self.app.toast(f"Durum güncellendi: {label}", "success")
        self.rebuild()

    def _remove(self, comic_id):
        title = self.data.get_comic(comic_id)["title"]
        if messagebox.askyesno("Günlükten sil", f"'{title}' okuma günlüğünden silinsin mi?\n"
                                                "(Çizgi roman kitaplıkta kalır.)", parent=self.app):
            self.data.set_reading_status(comic_id, None)
            self.rebuild()
