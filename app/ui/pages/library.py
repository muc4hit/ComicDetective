"""
library.py (sayfa) — Çizgi romanlar: ofisteki kitaplık.

İKİ GÖRÜNÜM
  1) Kitaplık : üç raf; her rafta bir kategori (Okumaya devam et, Okuma listem, Son eklenenler, Yüklediklerim,
                Marvel, DC, Diğer yayınevleri, Okunanlar). Kitaplar 3B durur, fareyle üstüne gelince öne çıkıp
                kapağını döner (bkz. app/ui/props.py). Tekerlek rafları, oklar kitapları kaydırır. Arama yazılınca
                veya süzgeç seçilince raflar sonuçlarla dolar.
  2) Dosya    : açık karton dosya (bkz. app/ui/dossier.py). Sol yaprakta kapak, künye, Oku / Devam et ve diğer
                işlemler; sağda "Hikâye", "Okuma" ve "Künye" kulakçıkları.
                Düzenle ve sil yalnızca kendi yüklemelerinizde görünür.

Kapaklar: yüklemede kapak seçilmezse PDF'nin / ilk görselin 1. sayfasından otomatik
üretilir. Okuma işlemi app/ui/reader_window.py içindeki okuyucu penceresinde yapılır.
"""

from tkinter import filedialog, messagebox

from app import config
from app.core import images, print_art
from app.ui.chore import Chore
from app.ui.dialogs.comic_form import ComicFormDialog
from app.ui.dossier import Dossier
from app.ui.office import SceneView, ScenePage, Slip, plaque, scenery
from app.ui.props import Shelf
from app.ui.widgets import canvas_font, headline

C = config.COLORS
FILTER_ALL = "Tümü"
SORTS = {"Ada göre": "title", "Yıla göre": "year", "Yeniden eskiye": "recent"}
STATUS_CHOICES = ["Listede değil"] + list(config.READING_STATUSES.values())
LABEL_TO_STATUS = {label: key for key, label in config.READING_STATUSES.items()}
IMAGE_TYPES = [("Görseller", "*.jpg *.jpeg *.png *.webp"), ("Bütün dosyalar", "*.*")]
ROWS = 3                                         # kitaplıkta görünen raf sayısı


class LibraryPage(ScenePage):
    TITLE = "Çizgi romanlar"
    SUBTITLE = "Kitaplık: yükle, seç ve uygulama içinde oku"
    FIRST_VIEW = "list_view"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.current_id = None
        self.universe, self.only_mine, self.sort = FILTER_ALL, False, "Ada göre"
        self.results = []                           # Süzgeç sonucu (süzgeç yoksa bütün kayıtlar)
        self.rows, self.top, self.offsets = [], 0, {}
        self._search_job = None
        self._grid_state = None
        self.list_view = SceneView(self, app, "library", self._draw_shelves, back=app.go_room)
        self.shelves = [Shelf(self.list_view, f"raf{i}") for i in range(ROWS)]
        self.search_entry = Slip(self.list_view, self._schedule_refresh)
        self.detail_view = Dossier(self, app, self.show_list, "Kitaplığa dön")
        self.list_view.on_wheel(lambda delta: self._scroll(-1 if delta > 0 else 1))
        for key, step in (("<Up>", -1), ("<Down>", 1), ("<Prior>", -ROWS), ("<Next>", ROWS)):
            self.list_view.bind(key, lambda _e, d=step: self._scroll(d))

    # =================================================================
    # 1) KİTAPLIK
    # =================================================================
    def _schedule_refresh(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(180, self.refresh_grid)

    def _filters_active(self):
        return bool(self.search_entry.get().strip() or self.universe != FILTER_ALL or self.only_mine or self.sort != "Ada göre")

    def refresh_grid(self, show=True):
        """Süzgeç varsa rafları sonuçlarla, yoksa kategorilerle doldurur (show=False: çizmeden)."""
        self._search_job = None
        state = (self.data.version, images.changes, self.search_entry.get(), self.universe, self.only_mine, self.sort)
        if state == self._grid_state:
            return
        if self._grid_state and self._grid_state[2:] != state[2:]:
            self.top, self.offsets = 0, {}
        self._grid_state = state
        self.prepare()
        if show and self.list_view.w:
            self._fill_shelves()

    def prepare(self):
        self.results = self.data.search_comics(self.search_entry.get(), None if self.universe == FILTER_ALL else self.universe,
                                               only_mine=self.only_mine, sort=SORTS[self.sort])

    def _shelves(self):
        """(başlık, çizgi romanlar) listesi — boş kategoriler gösterilmez."""
        def by_status(status):
            return [c for c, _r in self.data.reading_list(status)]
        by_year = self.data.search_comics(sort="year")
        mine = self.data.search_comics(only_mine=True, sort="recent")
        shelves = [
            ("Okumaya devam et", by_status("okunuyor")), ("Okuma listem", by_status("okunacak")),
            *([("Yüklediklerim", mine)] if mine else []), ("Son eklenenler", self.data.search_comics(sort="recent")[:12]),
            *([] if mine else [("Yüklediklerim", [])]),
            ("Marvel", [c for c in by_year if c.get("universe") == "Marvel"]),
            ("DC", [c for c in by_year if c.get("universe") == "DC"]),
            ("Diğer yayınevleri", [c for c in by_year if c.get("universe") not in ("Marvel", "DC")]),
            ("Okunanlar", by_status("okundu")),
        ]
        return [s for s in shelves if s[1] or s[0] == "Yüklediklerim"]

    def _geometry(self, row):
        """Rafın ekrandaki yeri: (sol, sağ, kitapların bastığı y, kitap boyu, rafın ön kenarının y'si)."""
        view = self.list_view
        (x0, y, z), (x1, _y, _z) = scenery().info["surfaces"].get("library", [[[0, 0, 0], [1, 0, 0]]] * ROWS)[row]
        left, base = view.at((x0 + .03, y, z - .09))
        right = view.at((x1 - .03, y, z - .09))[0]
        height = base - view.at((x0, y + .282, z - .09))[1]
        return max(16 * view.s, left), min(view.w - 16 * view.s, right), base, height, view.at((x0, y, z))[1]

    def _draw_shelves(self, view):
        s, w, y = view.s, view.w, 14 * view.s
        x = view.search_slip(self.search_entry, 190 * s, y, min(236 * s, w * .19), "Ad, seri, yazar, yıl")
        x = view.tab_row([FILTER_ALL] + config.UNIVERSES, self.universe, lambda n: self._set(universe=n), x + 14 * s, y + 38 * s) + 8 * s
        bw, _h = view.label_button(x, y + 5 * s, "Yüklediklerim", lambda: self._set(only_mine=not self.only_mine),
                                   "yellow" if self.only_mine else "white", 13, tags="ustte")
        names = list(SORTS)
        view.label_button(x + bw + 2 * s, y + 5 * s, self.sort, lambda: self._set(sort=names[(names.index(self.sort) + 1) % len(names)]),
                          "white" if self.sort == names[0] else "yellow", 13, tags="ustte")
        view.label_button(w - 12 * s, y + 5 * s, "Yükle", self._upload, "red", 14, "ne", "ustte")
        self._fill_shelves()

    def _set(self, **options):
        """Süzgeç düğmeleri: değeri değiştirir; raflar ve üst sıra birlikte, bir kez çizilir."""
        for name, value in options.items():
            setattr(self, name, value)
        self.refresh_grid(show=False)
        self.list_view.redraw()

    def _item(self, comic):
        title = self.data.comic_display_title(comic)
        return {"key": comic["id"], "comic": comic, "title": title, "command": lambda: self.open_detail(comic["id"]),
                "record": self.data.reading_record(comic["id"]), "progress": self.data.reading_progress(comic["id"])}

    def _fill_shelves(self):
        view = self.list_view
        s = view.s
        view.delete("raf")
        view.clear_spots("raf")
        left, right, _base, height, _edge = self._geometry(0)
        step = self.shelves[0].footprint("comic", height)
        room = max(1, int((right - left) / step))
        if self._filters_active():
            count = len(self.results)
            self.rows = [(f"Sonuçlar: {count} çizgi roman" if i == 0 else "", self.results[i:i + room]) for i in range(0, count, room)]
        else:
            self.rows = self._shelves()
        self.top = max(0, min(self.top, len(self.rows) - ROWS))
        for i, shelf in enumerate(self.shelves):
            if self.top + i < len(self.rows):
                self._fill_row(shelf, i, *self.rows[self.top + i], room)
            else:
                shelf.clear()
        if not self.rows:
            view.picture(view.w / 2, view.h * .46, print_art.caption("Aramanıza uygun çizgi roman bulunamadı.", int(18 * s)), "c", "raf", "bos")
        if len(self.rows) > ROWS:                    # Sağ alt: rafları kaydırma
            y = view.h - 16 * s
            for text, step_, on in (("Aşağı", 1, self.top + ROWS < len(self.rows)), ("Yukarı", -1, self.top > 0)):
                if on:
                    y -= view.label_button(view.w - 10 * s, y, text, lambda d=step_: self._scroll(d), "yellow", 13, "se", "raf", "raf")[1] + 4 * s
        view.tag_raise("raf")
        view.tag_raise("ustte")
        view.raise_back()

    def _fill_row(self, shelf, index, title, comics, room):
        view = self.list_view
        s = view.s
        left, right, base, height, edge = self._geometry(index)
        offset = max(0, min(self.offsets.get(title, 0), len(comics) - room))
        shown = comics[offset:offset + room]
        step = (right - left) / room if len(comics) > room - 2 else shelf.footprint("comic", height) * 1.06
        shelf.fill([self._item(c) for c in shown], [left + (k + .5) * step for k in range(len(shown))], base, height)
        if title:
            text = title if title.startswith("Sonuçlar") else f"{title}  ·  {len(comics)}"
            view.picture(left + 8 * s, edge + 1 * s, plaque(text, 13 * s), tags="raf", name=f"levha{index}")
        if not comics:                               # Yalnızca "Yüklediklerim" boşken görünür: davet kâğıdı
            card = print_art.caption("Kendi PDF'ini ya da sayfa görsellerini yükle; kitabın bu rafta durur.", int(15 * s), fill=print_art.PAPER)
            view.picture(left + 10 * s, base - height * .55, card, tags="raf", name="davet")
            view.label_button(left + 10 * s, base - height * .55 + card.height + 8 * s, "Çizgi roman yükle", self._upload, "red", 15, tags="raf", tag="raf")
        x = right - 70 * s
        for text, delta, on in (("Sonraki", room, offset + room < len(comics)), ("Önceki", -room, offset > 0)):
            if on:
                x -= view.label_button(x, edge - 4 * s, text, lambda d=delta: self._slide(title, offset + d), "white", 12, "ne", "raf", "raf")[0] + 4 * s

    def _slide(self, title, offset):
        self.offsets[title] = offset
        self._fill_shelves()

    def _scroll(self, delta):
        top = max(0, min(self.top + delta, len(self.rows) - ROWS))
        if top != self.top:
            self.top = top
            self._fill_shelves()

    def encore(self):
        comic = next((comic for _title, comics in self.rows for comic in comics), None)
        if comic:
            self.detail_view.rehearse(lambda view, *box: self._draw_cover(view, comic, *box))

    def _read_actions(self, comic):
        """Oku / Devam Et / Baştan Oku butonları (dosyası olan çizgi romanlar için)."""
        comic_id = comic["id"]
        if not self.data.comic_file_path(comic):
            return []
        resume = self.data.resume_page(comic_id)
        record = self.data.reading_record(comic_id)
        if resume > 1:
            return [(f"Devam Et (s. {resume})", "play", lambda: self.app.open_reader(comic_id), "primary"),
                    ("Baştan Oku", "read", lambda: self.app.open_reader(comic_id, from_start=True), "secondary")]
        finished = record and record.get("status") == "okundu"
        return [("Tekrar Oku" if finished else "Oku", "play", lambda: self.app.open_reader(comic_id), "primary")]

    # =================================================================
    # SAYFA GÖSTERİMİ
    # =================================================================
    def on_show(self, comic_id=None, **kwargs):
        if comic_id and comic_id in self.data.comics:
            self.open_detail(comic_id)
        elif self.current_id in self.data.comics:
            self.show_detail()
        else:
            self.show_list()

    def show_list(self):
        self.current_id = None
        self.show_view(self.list_view)
        self.list_view.focus_set()
        self.refresh_grid()

    def escape(self):
        if self.current_id is None:
            return False
        self.show_list()
        return True

    def open_detail(self, comic_id):
        self.current_id = comic_id
        self.show_detail()
        self.app.expect_reader(comic_id)

    # =================================================================
    # 2) KARTON DOSYA
    # =================================================================
    def show_detail(self, same_tabs=False):
        """same_tabs: yalnızca sol yapraktaki düğmeler değişti (favori); sağdaki yapraklar yeniden kurulmaz."""
        comic = self.data.get_comic(self.current_id)
        if comic is None:
            self.show_list()
            return
        self.detail_view.show((self.current_id, self.data.version), lambda view, *box: self._draw_cover(view, comic, *box),
                              [("Hikâye", lambda leaf: self._fill_story(leaf, comic)),
                               ("Okuma", lambda leaf: self._fill_reading(leaf, comic)),
                               ("Künye", lambda leaf: self._fill_facts(leaf, comic))], same_tabs=same_tabs)

    def _detail_actions(self, comic):
        comic_id = comic["id"]
        favorite = self.data.is_favorite_comic(comic_id)
        actions = self._read_actions(comic)
        actions.append(("Favoride" if favorite else "Favorilere ekle", "star", lambda: self._toggle_favorite(comic_id),
                        "danger" if favorite else "secondary"))
        actions.append(("Kapağı değiştir", "image", lambda: self._set_cover(comic_id), "secondary"))
        if self.data.has_custom_cover(comic) and (comic.get("builtin") or self.data.comic_file_path(comic)):
            actions.append(("Kapağı sıfırla", "refresh", lambda: self._reset_cover(comic_id), "secondary"))
        if self.data.can_edit_comic(comic_id):
            actions.append(("Düzenle", "edit", lambda: self._edit(comic_id), "secondary"))
            actions.append(("Sil", "delete", lambda: self._delete(comic_id), "danger"))
        return actions

    def _draw_cover(self, view, comic, x, y, w, h):
        """Sol yaprak: ataşlı kapak, harflenmiş ad, künye satırları ve düğmeler."""
        s, pad = view.s, 22 * view.s
        actions = self._detail_actions(comic)
        foot = view.stamps_height(actions, w - pad * 2)
        ph = int(min(h * .54, (w * .50) * 1.5, h - foot - 4 * 24 * s - 74 * s))   # 4 künye satırına yer kalsın
        box = view.photograph(images.comic_cover_pil(comic, (int(ph * 2 / 3), ph)), x + pad, y + 20 * s)
        tx = x + pad + box[2] + 14 * s
        room = x + w - tx - 14 * s
        accent = print_art.rgb(config.universe_color(comic.get("universe")))
        bottom = view.heading(headline(self.data.comic_display_title(comic), comic), tx, y + 26 * s, room, 34, plate=accent)
        for text, size, weight, color in ((comic.get("series") and f"Seri: {comic['series']}", 14, "normal", C["muted"]),
                                          (comic.get("year"), 22, "bold", C["text"])):
            if text:
                item = view.create_text(tx, bottom + 4 * s, anchor="nw", width=room, text=str(text), fill=color,
                                        font=canvas_font(view, size, weight))
                bottom = view.bbox(item)[3] + 2 * s
        rows = [("YAZAR", comic.get("writer")), ("ÇİZER", comic.get("artist")), ("YAYINEVİ", comic.get("publisher")),
                ("KAYIT", "Hazır kayıt, salt okunur" if comic.get("builtin") else "Senin yüklemen")]
        view.typed(x + pad, max(y + 20 * s + box[3], bottom) + 14 * s, w - pad * 2, rows)
        view.stamps(actions, x + pad, y + h - foot - 8 * s, w - pad * 2)

    def _fill_actions(self, _comic=None):
        """Düğmeleri yeniler: sol yaprak yeniden çizilir."""
        if self.current_id:
            self.show_detail(same_tabs=True)

    def _fill_story(self, leaf, comic):
        leaf.section("Hikâye")
        leaf.text(comic.get("description") or "Açıklama eklenmemiş.", 15, gap=9)
        leaf.section("Karakterler")
        people = [self.data.get_character(i) for i in comic.get("characters", []) if i in self.data.characters]
        leaf.chips([{"text": character["name"], "character": character, "color": config.universe_color(character.get("universe")),
                     "command": lambda c=character["id"]: self.app.show_page("comicverse", character_id=c)} for character in people],
                   38, 8, bold=True, empty="Bu çizgi romana karakter bağlanmamış.")
        events = self.data.events_for_comic(comic["id"])
        if events:
            leaf.section("Yer aldığı olaylar")
            leaf.links([{"text": event["title"], "icon": "calendar", "right": self.data.event_period(event),
                         "command": lambda i=event["id"]: self.app.show_page("events", event_id=i)} for event in events], 42, 13)

    def _fill_reading(self, leaf, comic):
        comic_id, total = comic["id"], comic.get("page_count") or 0
        record, progress = self.data.reading_record(comic_id), self.data.reading_progress(comic_id)
        leaf.section("Okuma durumu")
        leaf.choices(STATUS_CHOICES, config.READING_STATUSES.get(record["status"]) if record else STATUS_CHOICES[0],
                     lambda label: self._set_status(comic_id, label))
        leaf.bar(progress)
        if record and total:
            text = f"Sayfa {record.get('page', 0)} / {total}   (%{int(progress * 100)})"
            if record.get("last_opened"):
                text += f"   ·   son okuma: {record['last_opened']}"
        elif total:
            text = f"{total} sayfa, henüz okunmadı."
        else:
            text = "Bu kayıt bir yer tutucudur; okunabilir dosyası yok. Durumunu yine de takip edebilirsin."
            if comic.get("builtin"):
                text += (f" Kendi dosyanı eklemek için PDF veya görsel sayfaları data/library/builtin/{comic_id}/ klasörüne "
                         "koyup programı yeniden aç.")
        leaf.text(text, 13, color=C["muted"], gap=9)
        leaf.section("Puanım", "Aynı yıldıza tekrar tıklamak puanı kaldırır.")
        leaf.stars(self.data.rating(comic_id), lambda stars: self._rate(comic_id, stars))
        leaf.note(self.app, "comic", comic_id)

    def _fill_facts(self, leaf, comic):
        leaf.section("Künye")
        file_text = {"pdf": "PDF", "images": "Görsel sayfalar", "": "Yok (yer tutucu)"}.get(comic.get("file_type", ""), comic.get("file_type", ""))
        if comic.get("_missing"):
            file_text = "Dosya bulunamadı veya bozuk"
        cover_text = ("Senin kapağın" if self.data.has_custom_cover(comic) and comic.get("builtin") else
                      "Yüklemeden (ilk sayfa veya seçilen kapak)" if comic.get("file") else "Tasarım kapak")
        leaf.facts([("Yazar", comic.get("writer")), ("Çizer", comic.get("artist")), ("Yayınevi", comic.get("publisher")),
                    ("Yayın yılı", comic.get("year")), ("Sayı", f"#{comic['issue']}" if comic.get("issue") else ""),
                    ("Sayfa sayısı", comic.get("page_count") or ""), ("Dosya türü", file_text), ("Kapak", cover_text),
                    ("Konum", comic.get("file") and f"data/{comic['file']}")])

    # =================================================================
    # İŞLEMLER
    # =================================================================
    def _set_status(self, comic_id, label):
        self.data.set_reading_status(comic_id, LABEL_TO_STATUS.get(label))
        self.app.toast(f"Okuma durumu: {label}", "success")
        self.show_detail()

    def _rate(self, comic_id, stars):
        self.data.set_rating(comic_id, stars)
        self.app.toast(f"Puanınız: {stars} yıldız" if stars else "Puan kaldırıldı", "success")

    def _toggle_favorite(self, comic_id):
        added = self.data.toggle_favorite_comic(comic_id)
        self.app.toast("Favori çizgi romanlara eklendi" if added else "Favorilerden çıkarıldı", "success")
        self._fill_actions(self.data.get_comic(comic_id))

    def _set_cover(self, comic_id):
        """[GÖRSEL YÖNETİMİ] Çizgi romana kullanıcının kendi kapağını verir."""
        path = filedialog.askopenfilename(parent=self.app, title="Kapak görseli seçin", filetypes=IMAGE_TYPES)
        if not path:
            return

        def done(job):
            try:
                job.result()
            except (ValueError, OSError) as error:
                messagebox.showerror("Kapak değiştirilemedi", str(error), parent=self.app)
                return
            self._cover_changed(comic_id, "Kapak kaydedildi")
        Chore(self.app, "Kapak kaydediliyor…", lambda: self.data.set_comic_cover(comic_id, path), done)

    def _reset_cover(self, comic_id):
        try:
            self.data.remove_comic_cover(comic_id)
        except (ValueError, OSError) as error:
            messagebox.showerror("Kapak sıfırlanamadı", str(error), parent=self.app)
            return
        self._cover_changed(comic_id, "Kapak sıfırlandı")

    def _cover_changed(self, comic_id, message):
        images.forget_comic(comic_id)
        self.app.toast(message, "success")
        self.show_detail()

    def _upload(self):
        def saved(comic, unknown):
            message = f"'{comic['title']}' kütüphaneye eklendi ({comic['page_count']} sayfa)"
            self.app.toast(message, "success")
            if unknown:
                messagebox.showinfo("Bazı karakterler bulunamadı",
                                    "Şu adlar ansiklopedide olmadığı için bağlanmadı:\n" + ", ".join(unknown)
                                    + "\n\nÖnce Karakterler bölümünde bu karakterleri ekleyebilirsiniz.", parent=self.app)
            self.open_detail(comic["id"])
        ComicFormDialog(self.app, None, saved)

    def _edit(self, comic_id):
        def saved(comic, unknown):
            self.app.toast("Değişiklikler kaydedildi", "success")
            if unknown:
                messagebox.showinfo("Bazı karakterler bulunamadı",
                                    "Şu adlar ansiklopedide olmadığı için bağlanmadı:\n" + ", ".join(unknown),
                                    parent=self.app)
            self.show_detail()
        ComicFormDialog(self.app, self.data.get_comic(comic_id), saved)

    def _delete(self, comic_id):
        comic = self.data.get_comic(comic_id)
        if not messagebox.askyesno("Çizgi romanı sil",
                                   f"'{comic['title']}' ve yüklediğiniz dosyaları kalıcı olarak silinsin mi?\n"
                                   "Okuma geçmişindeki kaydı da silinecek.", parent=self.app):
            return
        self.app.close_reader(comic_id)
        try:
            self.data.delete_comic(comic_id)
        except PermissionError as error:
            messagebox.showerror("Silinemedi", str(error), parent=self.app)
            return
        images.forget_comic(comic_id)
        self.app.toast("Çizgi roman silindi", "success")
        self.show_list()
