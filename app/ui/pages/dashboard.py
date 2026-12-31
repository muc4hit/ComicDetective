"""
dashboard.py — Gece Postası: masanın üstünde duran gazete. Bütün sayılar ve isimler
DataManager.dashboard_stats() ile GERÇEK verilerden gelir (sabit/yazılı sayı yoktur).

Masanın solunda
  • Sarı not kâğıdı : araştırma sırası (QUEUE); "Sıradakini aç" baştaki kaydı çeker (DEQUEUE)
  • Çizgi roman     : yarım kalan okuma; yoksa sıradaki; o da yoksa yükleme daveti
Gazetede
  • Manşet : günün karakteri (favoriler ve GRAPH'ta en çok bağlantısı olanlar arasından, her gün başkası)
  • Kadro  : aynı listeden portreler,  Rafta yeni : öne çıkan çizgi romanlar
  • Sağ sütun : rakamlar, son dosyalar, son okunanlar, en sevilenler
"""

from datetime import date, datetime

from PIL import Image, ImageDraw

from app import config
from app.core import art3d, images, print_art
from app.ui.office import SceneView, ScenePage
from app.ui.widgets import headline

INK, RED, YELLOW = print_art.INK, print_art.RED, print_art.YELLOW
NEWSPRINT, SOFT = (253, 245, 222), (96, 86, 70)
MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def greeting():
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return "Günaydın, dedektif."
    if 12 <= hour < 18:
        return "İyi günler, dedektif."
    if 18 <= hour < 23:
        return "İyi akşamlar, dedektif."
    return "Gece yarısı, dedektif."


class DashboardPage(ScenePage):
    TITLE = "Gece Postası"
    SUBTITLE = "Bugünün haberleri"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.stats, self.cast, self.hero = None, [], None
        self.view = SceneView(self, app, "dashboard", self._compose, back=app.go_room)

    def on_show(self, **_kwargs):
        if self.is_current(greeting(), date.today()):    # Veri değişmedi: gazete olduğu gibi gösterilir
            return
        self.mark_current(greeting(), date.today())
        self.prepare()
        self.show_view(self.view)
        if self.view.w:
            self.view.redraw()

    def prepare(self):
        self.stats = self.data.dashboard_stats()
        self.cast = self._pick_cast()
        # Her gün kadrodan başka biri manşete çıkar; alttaki portrelerde tekrar görünmez
        self.hero = self.cast.pop(date.today().toordinal() % min(7, len(self.cast))) if len(self.cast) > 1 else None

    def _pick_cast(self):
        """Kadro: önce favoriler, sonra [VERİ YAPISI: GRAPH] en çok bağlantısı olan karakterler."""
        cast = list(self.stats["favorites"])
        for char_id, _degree in self.data.graph.most_connected(16):
            character = self.data.get_character(char_id)
            if character and character not in cast:
                cast.append(character)
        return cast

    def _featured_comics(self):
        """Öne çıkanlar: kendi yüklemeleriniz (en yeni önce), favoriler, puanlılar, sonra diğerleri."""
        ordered, seen = [], set()
        groups = [self.data.search_comics(only_mine=True, sort="recent"), self.data.favorite_comics(),
                  [c for c, _s in self.data.rated_comics()], self.data.search_comics(sort="year")]
        for group in groups:
            for comic in group:
                if comic["id"] not in seen:
                    seen.add(comic["id"])
                    ordered.append(comic)
        return ordered

    # =================================================================
    # ÇİZİM
    # =================================================================
    def _compose(self, view):
        if self.stats is None:
            return
        s, w, h = view.s, view.w, view.h
        left = 250 * s
        x, y, pw, ph = left, 16 * s, w - left - 26 * s, h - 34 * s
        self.u = min(pw / 900, ph / 684) / s          # gazetenin kendi ölçüsü: büyük pencerede punto da büyür
        # Alttaki gazeteler hafif dönük: üst üste duran bir deste
        for angle, shift in ((-2.4, 6), (1.5, -2)):
            art3d.lay_paper(view.base, (pw * .98, ph * .97), (226, 218, 196), x + shift * s, y + 2 * s, angle, 12 * s, 120, (5 * s, 9 * s))
        view.sheet(x, y, pw, ph, NEWSPRINT, blur=10)
        self._draw_paper(view, x, y, pw, ph)
        self._draw_queue_note(view, 20 * s, 64 * s, left - 46 * s)
        self._draw_comic_on_desk(view, 20 * s, h * .46, left - 46 * s, h * .54 - 18 * s)

    def _draw_paper(self, view, x, y, pw, ph):
        u = self.u * view.s                           # 1 birim = kaç piksel
        size = lambda n: n * self.u                   # view.ink ölçeği kendisi çarpar
        draw = ImageDraw.Draw(view.base)
        m = 26 * u
        x0, x1 = x + m, x + pw - m

        # ---- Künye
        today = date.today()
        name = print_art.lettering("GECE POSTASI", int(50 * u), fill=INK, stroke=0)
        view.base.paste(name, (int((x0 + x1) / 2 - name.width / 2), int(y + 15 * u)), name)
        side = (x1 - x0 - name.width) / 2 - 14 * u
        view.ink(x0, y + 22 * u, greeting(), size(15), "kalin", width=side, lines=2)
        view.ink(x1, y + 22 * u, f"{today.day} {MONTHS[today.month - 1]} {today.year}", size(15), "kalin", anchor="r", width=side)
        view.ink(x1, y + 41 * u, DAYS[today.weekday()], size(14), color=SOFT, anchor="r")
        top = y + 76 * u
        for dy, t in ((0, 3), (6, 1)):
            draw.rectangle((x0, top + dy * u, x1, top + (dy + t) * u), fill=INK)
        top += 18 * u
        foot = y + ph - 168 * u                       # alt şerit: raf
        split = x0 + (x1 - x0) * .63
        draw.rectangle((split + 13 * u, top, split + 14 * u, foot - 10 * u), fill=SOFT)

        # ---- Manşet
        if self.hero:
            self._draw_story(view, x0, top, split - x0, foot - top - 10 * u, u, size)
        self._draw_column(view, split + 28 * u, top, x1 - split - 28 * u, foot - top - 10 * u, u, size)
        self._draw_shelf(view, x0, foot, x1 - x0, y + ph - foot - 14 * u, u, size)

    def _draw_story(self, view, x, y, w, h, u, size):
        hero, data = self.hero, self.data
        accent = print_art.rgb(config.universe_color(hero.get("universe")))
        title = print_art.fit_lettering(headline(hero["name"], hero), int(56 * u), w, fill=INK, stroke=0)
        view.base.paste(title, (int(x), int(y)), title)
        top = y + title.height + 8 * u
        degree = data.graph.degree(hero["id"])        # [VERİ YAPISI: GRAPH] kaç bağlantısı var
        view.ink(x, top, f"Ağda {degree} bağlantı: bugünün dosyası açık", size(18), "kalin", width=w)
        top += 28 * u
        cast_h = 104 * u
        ph = y + h - cast_h - top - 14 * u
        pw = min(w * .46, ph * .95)
        photo = print_art.print_photo(images.character_master(hero), (pw, ph), cell=max(4, int(4.5 * u)), centering=(.5, .12))
        view.base.paste(photo, (int(x), int(top)))
        ImageDraw.Draw(view.base).rectangle((x, top, x + pw, top + ph), outline=INK, width=max(1, int(2 * u)))
        tx, tw = x + pw + 14 * u, w - pw - 14 * u
        view.ink(tx, top - 3 * u, hero.get("real_name") or hero.get("team") or "", size(14), "kalin", accent, width=tw)
        low = view.ink(tx, top + 18 * u, hero.get("description") or "", size(15), width=tw, lines=max(3, int((ph * .5) / (19 * u))))
        for label, names in (("Güçleri", hero.get("powers")), ("Dostları", hero.get("allies")), ("Düşmanları", hero.get("enemies"))):
            if names and low + 46 * u < top + ph - 36 * u:
                low = view.ink(tx, low + 7 * u, label, size(12.5), "kalin", RED)
                low = view.ink(tx, low - 2 * u, ", ".join(names), size(14), width=tw, lines=2)
        view.link((x, y, x + w, top + ph), lambda: self._open_character(hero["id"]))
        view.label_button(tx, top + ph - 33 * u, "Dosyasını aç", lambda: self._open_character(hero["id"]), "red", size(14))
        # Kadro: sığdığı kadar portre
        cy = y + h - cast_h
        count = max(1, min(len(self.cast), int(w / (78 * u))))
        step = w / count
        for i, character in enumerate(self.cast[:count]):
            cx, cw = x + i * step, step - 8 * u
            face = print_art.print_photo(images.character_master(character), (cw, cast_h - 24 * u), cell=max(3, int(3.4 * u)), centering=(.5, .1))
            view.base.paste(face, (int(cx), int(cy)))
            view.ink(cx + cw / 2, cy + cast_h - 21 * u, character["name"], size(12.5), "kalin", anchor="c", width=cw + 6 * u)
            view.link((cx, cy, cx + cw, cy + cast_h - 4 * u), lambda c=character["id"]: self._open_character(c))

    def _draw_column(self, view, x, y, w, h, u, size):
        stats, show, draw = self.stats, self.app.show_page, ImageDraw.Draw(view.base)
        cells = [("karakter", stats["characters"], lambda: show("comicverse")),
                 ("ilişki", stats["relationships"], lambda: show("relationship_map")),
                 ("çizgi roman", stats["comics"], lambda: show("library")),
                 ("olay", stats["events"], lambda: show("events")),
                 ("okunan", stats["read"], lambda: show("history", status_filter="Okundu")),
                 ("açık dosya", stats["investigations"]["acik"], lambda: show("investigation"))]
        for i, (label, value, command) in enumerate(cells):
            cx, cy = x + (i % 3 + .5) * w / 3, y + i // 3 * 54 * u
            view.ink(cx, cy - 4 * u, str(value), size(30), "harf", RED if i % 2 else INK, anchor="c")
            view.ink(cx, cy + 31 * u, label, size(12.5), color=SOFT, anchor="c")
            view.link((cx - w / 6 + 2, cy - 3 * u, cx + w / 6 - 2, cy + 48 * u), command)
        title_of = self.data.comic_display_title
        lists = [("Son dosyalar", [(item.get("title") or "Adsız dosya",
                                    config.INVESTIGATION_STATUSES.get(item.get("status"), "Açık").lower(),
                                    lambda i=item["id"]: show("investigation", investigation_id=i))
                                   for item in stats["recent_investigations"]], "Henüz dosya açmadın.", lambda: show("investigation")),
                 ("Son okunanlar", [(title_of(comic), f"%{round(self.data.reading_progress(comic['id']) * 100)}",
                                     lambda c=comic["id"]: show("library", comic_id=c)) for comic, _r in stats["recent_reads"]],
                  "Henüz bir şey okumadın.", lambda: show("history")),
                 ("En sevdiklerin", [(title_of(comic), f"{stars} / {config.MAX_RATING}", lambda c=comic["id"]: show("library", comic_id=c))
                                     for comic, stars in stats["top_rated"]], "Henüz puan vermedin.",
                  lambda: show("collection", tab="Puanlarım"))]
        top, step = y + 112 * u, (h - 112 * u) / 3
        for i, (title, rows, empty, more) in enumerate(lists):
            ly = top + i * step
            draw.rectangle((x, ly, x + w, ly + 2 * u), fill=INK)
            view.ink(x, ly + 5 * u, title, size(17), "harf", width=w)
            view.link((x, ly + 4 * u, x + w, ly + 26 * u), more)
            if not rows:
                view.ink(x, ly + 30 * u, empty, size(14), color=SOFT, width=w, lines=2)
            for k, (name, value, command) in enumerate(rows[:max(1, int((step - 32 * u) / (19 * u)))]):
                ry = ly + (30 + k * 19) * u
                view.ink(x + w, ry, value, size(13.5), color=SOFT, anchor="r")
                view.ink(x, ry, name, size(14), "kalin", width=w - 66 * u)
                view.link((x - 3 * u, ry - 1 * u, x + w + 3 * u, ry + 18 * u), command)

    def _draw_shelf(self, view, x, y, w, h, u, size):
        """Alt şerit: rafa yeni gelen çizgi romanlar."""
        draw = ImageDraw.Draw(view.base)
        draw.rectangle((x, y, x + w, y + 3 * u), fill=INK)
        label = print_art.lettering("RAFTA\nYENİ", int(30 * u), fill=YELLOW, plate=RED, spacing=1.0)
        view.base.paste(label, (int(x), int(y + 16 * u)), label)
        view.label_button(x, y + h - 34 * u, "Kitaplık", lambda: self.app.show_page("library"), "white", size(13))
        left, ch = x + max(label.width, 92 * u) + 18 * u, h - 14 * u
        cw, gap = ch * 2 / 3, 12 * u
        comics = self._featured_comics()
        text_w = 92 * u
        count = max(1, min(len(comics), int((x + w - left + gap) / (cw + text_w + gap))))
        step = (x + w - left + gap) / count
        for i, comic in enumerate(comics[:count]):
            cx = left + i * step
            cover = images.comic_cover_pil(comic, (int(cw), int(ch))).convert("RGB")
            view.base.paste(cover, (int(cx), int(y + 12 * u)))
            draw.rectangle((cx, y + 12 * u, cx + cw, y + 12 * u + ch), outline=INK, width=max(1, int(2 * u)))
            tx, tw = cx + cw + 8 * u, step - cw - gap - 8 * u
            bottom = view.ink(tx, y + 12 * u, self.data.comic_display_title(comic), size(14), "kalin", width=tw, lines=4)
            view.ink(tx, bottom + 2 * u, f"{comic.get('year') or ''}", size(13), color=SOFT, width=tw)
            view.link((cx - 2, y + 10 * u, cx + step - gap, y + 13 * u + ch), lambda c=comic["id"]: self.app.show_page("library", comic_id=c))

    def _draw_queue_note(self, view, x, y, w):
        """[VERİ YAPISI: QUEUE] Araştırma sırası: ilk giren en üstte; düğme baştaki kaydı çeker (DEQUEUE)."""
        s, queue = view.s, self.stats["queue"]
        h = view.h * .46 - y - 18 * s
        art3d.lay_paper(view.base, (w, h), (255, 222, 92), x, y, 0, 10 * s, 120, (4 * s, 8 * s), edge=False)
        view.base.paste((236, 198, 62), (int(x), int(y), int(x + w), int(y + 16 * s)))      # yapışkan kenar
        view.ink(x + 14 * s, y + 22 * s, "Araştırma sırası", 18, "harf", width=w - 24 * s)
        top, step = y + 52 * s, 25 * s
        if not queue:
            view.ink(x + 14 * s, top, "Sıra boş. Bir karakterin dosyasında 'Sıraya ekle' de.", 16, "balon", width=w - 28 * s, lines=4)
            view.label_button(x + 12 * s, y + h - 42 * s, "Karakter seç", lambda: self.app.show_page("comicverse"), "red", 14)
            return
        room = max(1, int((h - 100 * s) / step))
        for i, item in enumerate(queue[:room]):
            name = self.data.ref_name(item.get("kind"), item["id"])
            if i == room - 1 and len(queue) > room:
                name = f"ve {len(queue) - room + 1} kayıt daha"
            view.ink(x + 14 * s, top + i * step, f"{i + 1}. {name}", 17, "balon", RED if i == 0 else INK, width=w - 26 * s)
        view.label_button(x + 12 * s, y + h - 42 * s, "Sıradakini aç", self._investigate_next, "red", 14)

    def _draw_comic_on_desk(self, view, x, y, w, h):
        """Masada duran çizgi roman: yarım kalan; yoksa sıradaki; o da yoksa yükleme daveti."""
        s, stats = view.s, self.stats
        if stats["continue"]:
            comic, record = stats["continue"]
            page, total = record.get("page") or 1, record.get("total_pages") or comic.get("page_count") or 0
            note, label, from_start = (f"Sayfa {page} / {total}" if total else "Okunuyor"), "Devam et", False
        elif stats["next_to_read"]:
            comic, note, label, from_start = stats["next_to_read"], "Sıradaki sayı", "Oku", True
        else:
            art3d.lay_paper(view.base, (w, h * .74), (252, 250, 243), x, y + 8 * s, 2.2, 10 * s, 120, (4 * s, 8 * s))
            bottom = view.ink(x + 22 * s, y + 34 * s, "Kendi çizgi romanını ekle", 19, "harf", width=w - 36 * s, lines=3)
            view.ink(x + 22 * s, bottom + 8 * s, "PDF veya sayfa görseli yükle; kaldığın sayfa burada, masanın üstünde bekler.",
                     15, width=w - 40 * s, lines=6)
            view.label_button(x + 22 * s, y + h * .74 - 34 * s, "Yükle", self._upload, "yellow", 15)
            return
        ch = min(h - 58 * s, w * 1.36)
        cover = images.comic_cover_pil(comic, (int(ch * 2 / 3), int(ch))).convert("RGB")
        ImageDraw.Draw(cover).rectangle((0, 0, cover.width - 1, cover.height - 1), outline=INK, width=max(2, int(2 * s)))
        pages = Image.new("RGB", cover.size, (236, 226, 200))          # alttan görünen sayfalar: kalınlık
        art3d.lay(view.base, pages, x + 15 * s, y + 7 * s, -4, 10 * s, 150, (5 * s, 9 * s))
        box = art3d.lay(view.base, cover, x + 9 * s, y, -4, 2 * s, 60, (1 * s, 2 * s))
        view.link((box[0], box[1], box[0] + box[2], box[1] + box[3]), lambda: self.app.show_page("library", comic_id=comic["id"]), color="#FFCE1F")
        tag = print_art.caption(note, int(15 * s), line=max(1, int(2 * s)))
        by = min(y + h - 40 * s, box[1] + box[3] + 2 * s)
        view.base.paste(tag, (int(x + 6 * s), int(by - tag.height * .55)), tag)
        view.label_button(x + w, by - 2 * s, label, lambda: self.app.open_reader(comic["id"], from_start=from_start), "red", 15, "ne")

    # =================================================================
    # İŞLEMLER
    # =================================================================
    def _upload(self):
        self.app.show_page("library")
        self.app.pages["library"]._upload()

    def _investigate_next(self):
        """[VERİ YAPISI: QUEUE] Sıradakini çeker (DEQUEUE) ve araştırma dosyasını açar."""
        investigation, created, item = self.data.investigate_next_in_queue()
        if investigation is None:
            self.app.toast("Araştırma sırası boş")
            return
        self.app.toast(f"Sıradan çekildi: {self.data.ref_name(item['kind'], item['id'])}", "success")
        self.app.show_page("investigation", investigation_id=investigation["id"])

    def _open_character(self, char_id):
        self.app.show_page("comicverse", character_id=char_id)
