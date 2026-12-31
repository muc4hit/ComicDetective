"""
collection.py — Koleksiyonum: kadife kaplı, camlı vitrin.

DÖRT BÖLME (üstteki kulakçıklar)
  • Favoriler     : üst rafta favori çizgi romanlar, alt rafta favori karakterler
  • Okuma listem  : üst rafta şu an okunanlar, alt rafta sıradakiler. Sıra bir QUEUE'dur: listeye ilk eklenen en başta
  • Puanlarım     : puan verilenler (yıldızlar rafta değiştirilebilir), ortalama ve dağılım, puan bekleyenler
  • Notlarım      : çizgi roman ve karakterlere yazılan notlar, kadifeye iğnelenmiş kâğıtlar (aramalı)

Veriler data/db/user.json içinde saklanır: favorite_comics, favorite_characters,
reading, ratings, notes.
"""

from tkinter import messagebox

from PIL import ImageDraw

from app.core import art3d, images, print_art
from app.ui.office import SceneView, ScenePage, Slip, plaque, scenery
from app.ui.props import Shelf

TABS = ["Favoriler", "Okuma listem", "Puanlarım", "Notlarım"]
INK, RED, YELLOW = print_art.INK, print_art.RED, print_art.YELLOW
NOTE_TINTS = ((255, 240, 168), (250, 244, 227), (200, 228, 238), (250, 214, 206))


class CollectionPage(ScenePage):
    TITLE = "Koleksiyonum"
    SUBTITLE = "Favoriler, okuma listesi, puanlar ve notlar"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.tab, self.offsets, self.ends = TABS[0], {}, {}          # raf -> soldaki eşyanın sırası; en çok kaç olabileceği
        self._search_job = self._rate_job = None
        self.view = SceneView(self, app, "collection", self._compose, back=app.go_room)
        self.shelves = [Shelf(self.view, "vitrin0"), Shelf(self.view, "vitrin1")]
        self.notes_search = Slip(self.view, self._schedule_notes)
        self.view.bind("<Motion>", self._remember_row, add="+")
        self.view.on_wheel(self._wheel)
        self._row_under = 0

    def on_show(self, tab=None, **_kwargs):
        match = [name for name in TABS if tab and name.lower() == tab.lower()]
        if match and match[0] != self.tab:           # (raflar yeni bölmede baştan başlar)
            self.tab, self.offsets = match[0], {}
        if not self.is_current(self.tab):            # Veri değişmediyse vitrin zaten hazır
            self.refresh()

    def _set_tab(self, tab):
        self.tab, self.offsets = tab, {}
        self.refresh()

    def refresh(self):
        self._rate_job = None
        self.mark_current(self.tab)
        self.show_view(self.view)
        if self.view.w:
            self.view.redraw()

    # =================================================================
    # VİTRİN
    # =================================================================
    def _geometry(self, row):
        """(sol, sağ, eşyaların bastığı y, en büyük boy, rafın ön kenarının y'si)"""
        view = self.view
        (x0, y, z), (x1, _y, _z) = scenery().info["surfaces"].get("collection", [[[0, 0, 0], [1, 0, 0]]] * 2)[row]
        z -= .16
        left, base = view.at((x0 + .06, y, z))
        right, height = view.at((x1 - .06, y, z))[0], base - view.at((x0, y + .30, z))[1]
        edge = view.at((x0, y, z + .12))[1]
        if row:                                      # Alt rafın adları ve levhası pencerenin içinde kalsın
            base = min(base, view.h - 66 * view.s)
            edge = base + 14 * view.s
            height = min(height, base - self._geometry(0)[4] - 70 * view.s)
        return max(20 * view.s, left), min(view.w - 20 * view.s, right), base, height, edge

    def _compose(self, view):
        s = view.s
        stats = self.data.collection_stats()
        counts = {"Favoriler": stats["favorite_comics"] + stats["favorite_characters"], "Okuma listem": stats["reading_list"],
                  "Puanlarım": len(self.data.rated_comics()), "Notlarım": stats["notes"]}
        names = [f"{name}  {counts[name]}" if counts[name] else name for name in TABS]
        current = names[TABS.index(self.tab)]
        self.tab_end = view.tab_row(names, current, lambda n: self._set_tab(TABS[names.index(n)]), 190 * s, 52 * s, 16)
        {"Favoriler": self._draw_favorites, "Okuma listem": self._draw_reading_list,
         "Puanlarım": self._draw_ratings, "Notlarım": self._draw_notes}[self.tab](view)
        view.tag_raise("ustte")

    def _row(self, row, title, items, empty, name_of, after=None, left_pad=0):
        """Bir rafı doldurur: eşyalar, altlarında pirinç adlar, taşarsa kaydırma düğmeleri."""
        view, s = self.view, self.view.s
        left, right, base, height, edge = self._geometry(row)
        left += left_pad
        kind = "character" if items and "character" in items[0] else "comic"
        height = height * (.94 if row else .90)
        step = max(self.shelves[row].footprint(kind, height) * 1.12, 128 * s)
        room = max(1, int((right - left) / step))
        self.ends[row] = max(0, len(items) - room)
        offset = self.offsets[row] = min(self.offsets.get(row, 0), self.ends[row])
        shown = items[offset:offset + room]
        view.picture(left, edge + 20 * s, plaque(title, 14 * s), tags="ustte", name=f"levha{row}")
        if not items:
            self.shelves[row].clear()
            view.ink((left + right) / 2, base - height * .55, empty, 18, "balon", (255, 226, 196), width=min(620 * s, right - left), lines=4,
                     anchor="c", leading=1.5)
            return
        xs = [left + (i + .5) * (step if len(items) < room else (right - left) / room) for i in range(len(shown))]
        self.shelves[row].fill(shown, xs, base, height)
        for x, item in zip(xs, shown):
            look = print_art.caption(self._short(name_of(item), step - 26 * s, 12.5 * s), int(12.5 * s), fill=(236, 206, 134), line=max(1, int(1.5 * s)))
            view.picture(x, base + 5 * s, look, "n", "ustte", f"ad{row}{item['key']}")
            if after:
                after(item, x, base, height)
        bx = right
        for text, delta, on in (("Sonraki", room, offset + room < len(items)), ("Önceki", -room, offset > 0)):
            if on:
                bx -= view.label_button(bx, edge + 20 * s, text, lambda d=delta: self._slide(row, d), "white", 12, "ne", "ustte")[0] + 4 * s

    @staticmethod
    def _short(text, width, size):
        face = print_art.font("kalin", size)
        while len(text) > 4 and face.getlength(text) > width:
            text = text[:-2].rstrip("… ") + "…"
        return text

    def _slide(self, row, delta):
        self.offsets[row] = max(0, self.offsets.get(row, 0) + delta)
        self.view.redraw()

    def _remember_row(self, event):
        self._row_under = 0 if event.y < self._geometry(0)[4] + 20 else 1

    def _wheel(self, delta):
        row, step = (0, 3) if self.tab == "Notlarım" else (self._row_under, 1)
        now = self.offsets.get(row, 0)
        self.offsets[row] = max(0, min(now + (-step if delta > 0 else step), self.ends.get(row, 0)))
        if self.offsets[row] != now:                 # (kaydırılacak bir şey yoksa vitrin boşuna çizilmez)
            self.view.redraw()

    def _comic_item(self, comic):
        return {"key": comic["id"], "comic": comic, "title": self.data.comic_display_title(comic),
                "record": self.data.reading_record(comic["id"]), "progress": self.data.reading_progress(comic["id"]),
                "command": lambda: self.app.show_page("library", comic_id=comic["id"])}

    # ---- Favoriler
    def _draw_favorites(self, _view):
        comics = [self._comic_item(c) for c in self.data.favorite_comics()]
        self._row(0, "Favori çizgi romanlar", comics, "Henüz favori çizgi romanın yok. Kitaplıkta bir dosyayı aç, 'Favorilere ekle' de.",
                  lambda item: item["title"])
        characters = [{"key": c["id"], "character": c, "command": lambda i=c["id"]: self.app.show_page("comicverse", character_id=i)}
                      for c in self.data.favorite_characters()]
        self._row(1, "Favori karakterler", characters, "Henüz favori karakterin yok. Kartotekte bir kartı 'Favoriye ekle' ile buraya taşı.",
                  lambda item: item["character"]["name"])

    # ---- Okuma listem
    def _draw_reading_list(self, view):
        s = view.s
        reading = [self._comic_item(c) for c, _r in self.data.reading_list("okunuyor")]

        def resume(item, x, base, _height):
            if self.data.comic_file_path(item["comic"]):
                view.label_button(x, base - 30 * s, f"Devam: s. {self.data.resume_page(item['key'])}",
                                  lambda c=item["key"]: self.app.open_reader(c), "red", 12, "n", "ustte")
        self._row(0, "Şu an okuduklarım", reading, "Şu an okuduğun çizgi roman yok.", lambda item: item["title"], resume)
        queue = [self._comic_item(c) for c, _r in self.data.reading_queue()]       # [VERİ YAPISI: QUEUE] ilk eklenen en başta
        order = {item["key"]: number for number, item in enumerate(queue, start=1)}

        def number(item, x, base, height):
            badge = print_art.starburst(int(44 * s), fill=YELLOW, points=12, depth=.8, line=2)
            view.picture(x - height * .30, base - height - 4 * s, badge, "c", "ustte", f"sira{item['key']}")
            from app.ui.widgets import canvas_font
            view.create_text(x - height * .30, base - height - 4 * s, text=str(order[item["key"]]), fill="#17130F",
                             font=canvas_font(view, 17, "bold"), tags="ustte")
            bw = 0
            if self.data.comic_file_path(item["comic"]):
                bw = view.label_button(x - 26 * s, base - 30 * s, "Oku", lambda c=item["key"]: self.app.open_reader(c, from_start=True), "red", 12, "n", "ustte")[0]
            view.label_button(x + (24 * s if bw else 0), base - 30 * s, "Çıkar", lambda c=item["key"]: self._remove_from_list(c), "white", 12, "n", "ustte")
        self._row(1, "Sıradakiler (QUEUE)", queue, "Okuma sıran boş. Bir çizgi romanın dosyasında okuma durumunu 'Okunacak' yap; sona eklenir.",
                  lambda item: item["title"], number)
        upcoming = self.data.next_to_read()
        if upcoming:
            view.label_button(view.w - 14 * s, 18 * s, "Sıradakini oku", lambda: self.app.open_reader(upcoming["id"], from_start=True), "red", 15, "ne", "ustte")

    def _remove_from_list(self, comic_id):
        self.data.set_reading_status(comic_id, None)
        self.app.toast("Okuma listesinden çıkarıldı", "success")
        self.refresh()

    # ---- Puanlarım
    def _draw_ratings(self, view):
        s = view.s
        rated = [dict(self._comic_item(c), stars=stars, record=None) for c, stars in self.data.rated_comics()]
        self._row(0, "Puan verdiklerim", rated, "Henüz puan vermedin. Aşağıdaki kitaplara ya da bir dosyadaki yıldızlara tıkla.",
                  lambda item: item["title"], self._stars)
        # Alt raf: solda ortalama ve dağılım tabelası, sağda puan bekleyenler
        left, right, base, height, _edge = self._geometry(1)
        average, distribution = self.data.average_rating(), self.data.rating_distribution()
        w, h = 250 * s, height * .84
        x, y = left + 4 * s, base - h
        art3d.lay_paper(view.base, (w, h), print_art.PAPER, x, y, 0, 10 * s, 150, (5 * s, 8 * s))
        head = max(44, min(76, h / s - 91))          # alçak pencerede başlık küçülür: beş satır yine sığar
        view.ink(x + 16 * s, y + head * .13 * s, f"{average:.1f}" if average else "—", 50 * head / 76, "harf", RED)
        if head > 60:
            view.ink(x + w - 16 * s, y + head * .29 * s, "ortalama", 15, anchor="r")
            view.ink(x + w - 16 * s, y + head * .53 * s, f"{len(rated)} çizgi roman", 15, "kalin", anchor="r")
        else:
            view.ink(x + w - 16 * s, y + head * .3 * s, f"ortalama  ·  {len(rated)} çizgi roman", 14, anchor="r")
        top, draw = max(distribution.values()) or 1, ImageDraw.Draw(view.base)
        step = min(24 * s, (h - (head + 6) * s) / max(1, len(distribution)))
        for i, (stars, count) in enumerate(distribution.items()):
            by = y + head * s + i * step
            view.ink(x + 16 * s, by - 2 * s, f"{stars} yıldız", 13)
            draw.rectangle((x + 76 * s, by + 3 * s, x + 76 * s + (w - 120 * s) * count / top, by + max(4 * s, step - 7 * s)), fill=YELLOW, outline=INK if count else None)
            view.ink(x + w - 14 * s, by - 2 * s, str(count), 13, "kalin", anchor="r")
        waiting = [self._comic_item(c) for c, _r in self.data.reading_list("okundu") if not self.data.rating(c["id"])]
        self._row(1, "Okudun, puan bekliyor", waiting, "Puan bekleyen çizgi roman yok.", lambda item: item["title"], self._stars, 280 * s)

    def _stars(self, item, x, base, height):
        """Kitabın önünde beş yıldız: tıklayınca puan değişir, seçili yıldıza tekrar tıklamak puanı kaldırır."""
        view, s = self.view, self.view.s
        size, value, y = 21 * s, item.get("stars", 0), base - 14 * s
        strip = view.create_rectangle(x - size * 2.6, y - size * .62, x + size * 2.6, y + size * .62, fill="#17130F", width=0, tags="ustte")
        for star in range(1, 6):
            cx = x + (star - 3) * size
            look = view.photos.get(f"yildiz{star <= value}") or view.photo(
                f"yildiz{star <= value}", print_art.starburst(int(size), fill=YELLOW if star <= value else (96, 84, 66), points=5, depth=.48, line=1))
            view.create_image(cx, y, image=look, tags="ustte")
            view.spot((cx - size / 2, y - size / 2, cx + size / 2, y + size / 2), lambda v=star, c=item["key"]: self._rate(c, 0 if v == value else v),
                      lambda on, i=strip: view.itemconfigure(i, fill="#8C1C14" if on else "#17130F"))

    def _rate(self, comic_id, stars):
        self.data.set_rating(comic_id, stars)
        self.app.toast(f"Puan: {stars} yıldız" if stars else "Puan kaldırıldı", "success")
        self.refresh()

    # ---- Notlarım
    def _schedule_notes(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(220, self._fill_notes)

    def _fill_notes(self):
        self._search_job = None
        self.offsets = {}
        self.view.redraw()
        self.notes_search.focus_set()

    def _draw_notes(self, view):
        s = view.s
        for shelf in self.shelves:
            shelf.clear()
        view.search_slip(self.notes_search, view.w - 290 * s, 14 * s, 270 * s, "Notlarda ara")
        notes, columns = self.data.personal_notes(self.notes_search.get()), 3
        self.ends[0] = max(0, (len(notes) - 1) // columns * columns - columns)
        left, right, _b, _h, _e = self._geometry(0)
        if not notes:
            view.ink((left + right) / 2, view.h * .30, "Not bulunamadı." if self.notes_search.get().strip() else
                     "Henüz not yazmadın. Bir karakterin ya da çizgi romanın dosyasındaki 'Kişisel notum' alanına yazdıkların buraya iğnelenir.",
                     20, "balon", (255, 226, 196), width=min(640 * s, right - left), lines=5, anchor="c", leading=1.5)
            return
        offset = self.offsets[0] = min(self.offsets.get(0, 0), self.ends[0]) // columns * columns
        step_x = (right - left) / columns
        rows = [(74 * s, self._geometry(0)[2] - 6 * s), (self._geometry(0)[4] + 34 * s, self._geometry(1)[2])]
        for i, note in enumerate(notes[offset:offset + columns * 2]):
            top, bottom = rows[i // columns]
            self._draw_note(view, note, left + (i % columns) * step_x + 8 * s, top + 8 * s, step_x - 22 * s, bottom - top - 14 * s, offset + i)
        for text, delta, on, dx in (("Sonraki", 3, offset + 6 < len(notes), 0), ("Önceki", -3, offset > 0, 92 * s)):
            if on:
                view.label_button(right - dx, view.h - 10 * s, text, lambda d=delta: self._slide(0, d), "yellow", 13, "se", "ustte")

    def _draw_note(self, view, note, x, y, w, h, index):
        s = view.s
        art3d.lay_paper(view.base, (w, h), NOTE_TINTS[index % 4], x, y, (-1.2, .8, 1.6, -.6)[index % 4], 9 * s, 140, (4 * s, 8 * s))
        head = art3d.pin(int(8 * s))
        view.base.paste(head, (int(x + w / 2 - head.width / 2), int(y - head.height * .2)), head)
        if note["kind"] == "character" and self.data.get_character(note["id"]):
            photo, opener = images.character_pil(self.data.get_character(note["id"]), (int(50 * s), int(66 * s))), \
                lambda: self.app.show_page("comicverse", character_id=note["id"])
        elif note["kind"] != "character" and self.data.get_comic(note["id"]):
            photo, opener = images.comic_cover_pil(self.data.get_comic(note["id"]), (int(46 * s), int(69 * s))), \
                lambda: self.app.show_page("library", comic_id=note["id"])
        else:
            photo, opener = None, None
        tx = x + 18 * s
        if photo:
            view.base.paste(photo.convert("RGB"), (int(tx), int(y + 20 * s)))
            ImageDraw.Draw(view.base).rectangle((tx, y + 20 * s, tx + photo.width, y + 20 * s + photo.height), outline=INK, width=max(1, int(2 * s)))
            tx += photo.width + 12 * s
        room = x + w - 16 * s - tx
        view.ink(tx, y + 20 * s, note["name"], 18, "harf", width=room)
        view.ink(tx, y + 46 * s, f"{'Karakter' if note['kind'] == 'character' else 'Çizgi roman'}, {note['updated_at']}", 13, color=(96, 86, 70), width=room)
        top = y + 98 * s
        view.ink(x + 18 * s, top, note["text"], 17, "balon", (28, 52, 120), width=w - 36 * s, lines=max(1, int((h - 98 * s - 44 * s) / (17 * 1.36 * s))), leading=1.36)
        bx = x + 14 * s
        if opener:
            bx += view.label_button(bx, y + h - 38 * s, "Dosyasını aç", opener, "white", 12)[0] + 4 * s
        view.label_button(bx, y + h - 38 * s, "Notu sil", lambda: self._delete_note(note), "white", 12)

    def _delete_note(self, note):
        if messagebox.askyesno("Notu sil", f"'{note['name']}' için yazdığınız not silinsin mi?", parent=self.app):
            self.data.set_personal_note(note["kind"], note["id"], "")
            self.app.toast("Not silindi", "success")
            self.refresh()
