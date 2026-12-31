"""
intro.py — ComicVerse karakter giriş animasyonu ("geçiş videosu").

ComicVerse'te bir karaktere tıklayınca, profil sayfası açılmadan önce yaklaşık
4 saniyelik çizgi roman tarzı bir giriş oynatılır:

    1) Sinema şeritleri iner, evren renginde ışık hüzmeleri dönmeye başlar
    2) İki çizgi roman paneli ekrana "çarpar" (sarsıntı + flaş + MARVEL!/DC! patlaması)
    3) Karakterin adı daktilo gibi yazılır, künye bilgileri belirir
    4) İstatistik çubukları dolar (bağlantı, güç, çizgi roman sayısı)
    5) Perde yukarı kalkar ve arkasında hazırlanan profil sayfası görünür

Bu bir VİDEO DOSYASI DEĞİLDİR: her kare Tkinter Canvas üzerinde anlık çizilir.
Bu yüzden ek paket ve telifli görüntü gerekmez; her karakter için kendi
portresi, rengi ve gerçek verisiyle otomatik üretilir.

Ekrana tıklamak, Esc, Boşluk veya Enter animasyonu atlar.
Süre Settings > "Karakter giriş animasyonu" ayarından seçilir (Uzun / Kısa / Kapalı).

[VERİ YAPISI: QUEUE] Sahneler başlangıç sırasıyla bir kuyruğa (FIFO) eklenir.
Her karede, başlama zamanı gelen sahne kuyruğun BAŞINDAN çıkarılır (dequeue)
ve oynatılmaya başlanır. Önce eklenen sahne önce oynar.
"""

import logging
import math
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from app import config
from app.core import images
from app.data_structures.queue import Queue
from app.ui import animation as anim
from app.ui.widgets import canvas_font, headline, ui_scale

C = config.COLORS
N = config.NIGHT_COLORS           # Koyu zeminli tuvalin renkleri
log = logging.getLogger(__name__)
INK = "#17130F"
PAPER = "#F1E9D6"


class Scene:
    """Zaman çizelgesindeki bir sahne. start/end: toplam sürenin oranı (0..1).
    setup() sahne başlarken bir kez, update(yerel_t) her karede çağrılır."""

    def __init__(self, name, start, end, setup=None, update=None):
        self.name, self.start, self.end, self.setup, self.update = name, start, end, setup, update


class CharacterIntro(tk.Canvas):
    """Bütün pencereyi kaplayan animasyon tuvali. Kullanım:
        intro = CharacterIntro(app, data, karakter, süre)   # siyah perde hemen görünür
        ...profil sayfasını arkada hazırla...
        intro.start()                                       # animasyon başlar
    """

    HOLD = 0.86          # Bu andan sonra sahne durgundur: profil sayfası perdenin arkasında kurulur

    def __init__(self, app, data, character, duration, prepare_page=None, on_done=None):
        super().__init__(app, bg=INK, highlightthickness=0, bd=0, cursor="hand2")
        self.app, self.data, self.character = app, data, character
        self.duration, self.on_done = max(0.8, duration), on_done
        self.prepare_page = prepare_page        # Profil sayfasını kuran fonksiyon (bir kez çağrılır)
        app.playing = getattr(app, "playing", 0) + 1       # boş zaman işleri animasyon bitene kadar beklesin
        self.bind("<Destroy>", lambda _e: setattr(app, "playing", app.playing - 1))
        self.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.tkraise(self)                   # (Canvas.lift tuval öğesi yükseltir; burada pencereyi öne alıyoruz)
        self.update_idletasks()                 # Siyah perde anında görünsün
        self.W = max(400, app.winfo_width())
        self.H = max(300, app.winfo_height())
        self.s = ui_scale(self)
        self.accent = config.universe_color(character.get("universe"))
        self.items = {}                         # ad -> tuval öğesi
        self.photos = []                        # PhotoImage'lar çöp toplayıcıya gitmesin
        self.active = []                        # Oynayan sahneler
        self.pending = Queue()                  # [VERİ YAPISI: QUEUE] Sıradaki sahneler
        self.finished = False
        self.exiting = False
        self.job = None
        self.t0 = None
        self.shake = (0.0, 0.0)
        self.flash_id = None

        for sequence in ("<Button-1>", "<Escape>", "<space>", "<Return>"):
            self.bind(sequence, lambda _e: self.skip())
        self.focus_set()
        try:
            self._prepare()
        except Exception:                       # Görsel hazırlanamazsa animasyonsuz devam et
            log.exception("Giriş animasyonu hazırlanamadı")
            self.finished = True

    # =================================================================
    # HAZIRLIK — ağır görseller bir kez üretilir
    # =================================================================
    def _prepare(self):
        W, H, s, ch = self.W, self.H, self.s, self.character
        degree = self.data.graph.degree(ch["id"])
        max_degree = max([self.data.graph.degree(n) for n in self.data.graph.nodes()] + [1])
        comic_counts = {}                       # Karakter -> çizgi roman sayısı (tek geçişte)
        for comic in self.data.comics.values():
            for char_id in comic.get("characters", []):
                comic_counts[char_id] = comic_counts.get(char_id, 0) + 1
        comics = comic_counts.get(ch["id"], 0)
        max_comics = max(list(comic_counts.values()) + [1])
        powers = len(ch.get("powers") or [])
        rank = config.CHARACTER_POPULARITY.index(ch["id"]) + 1 if ch["id"] in config.CHARACTER_POPULARITY else None
        self.stats = [("BAĞLANTI", degree, degree / max_degree),
                      ("GÜÇ VE YETENEK", powers, min(1.0, powers / 5)),
                      ("ÇİZGİ ROMAN", comics, comics / max_comics)]
        self.rank = rank

        # Yerleşim (oranlar ekran boyutuna göre)
        self.ph = int(H * 0.60)
        self.pw = int(self.ph * 0.75)
        self.left_panel = [(W * 0.06, H * 0.14), (W * 0.06 + self.pw + 90 * s, H * 0.12),
                           (W * 0.06 + self.pw + 60 * s, H * 0.88), (W * 0.06, H * 0.86)]
        lx = self.left_panel[1][0] + 30 * s
        self.right_panel = [(lx, H * 0.20), (W * 0.94, H * 0.18), (W * 0.94, H * 0.82), (lx - 26 * s, H * 0.80)]
        self.text_x = lx + 30 * s
        self.text_w = W * 0.94 - self.text_x - 40 * s
        self.portrait_center = (W * 0.06 + (self.pw + 75 * s) / 2, H * 0.5)
        self.ray_center = self.portrait_center

        # Ağır resimler yan iş parçacığında çizilir: ilk iki sahne onlara ihtiyaç duymaz, animasyon hemen başlar
        pool = ThreadPoolExecutor(2)
        self.art = {name: pool.submit(draw) for name, draw in (("zemin", self._background), ("portre", self._portrait),
                                                              ("tram", lambda: self._halftone(int(self.ph * 1.15))))}
        pool.shutdown(wait=False)

        # Sahneler: başlangıç sırasıyla kuyruğa (FIFO)
        for scene in (
                Scene("şeritler", 0.00, 0.08, self._setup_letterbox, self._update_letterbox),
                Scene("hüzmeler", 0.02, 0.20, self._setup_rays, self._update_rays_grow),
                Scene("zemin", 0.06, 0.07, self._setup_background, None),
                Scene("paneller", 0.16, 0.40, self._setup_panels, self._update_panels),
                Scene("çarpma", 0.40, 0.52, self._setup_impact, self._update_impact),
                Scene("isim", 0.44, 0.64, self._setup_name, self._update_name),
                Scene("künye", 0.54, 0.70, self._setup_details, self._update_details),
                Scene("istatistik", 0.60, 0.84, self._setup_stats, self._update_stats),
                Scene("çıkış", 0.88, 1.00, self._setup_exit, self._update_exit)):
            self.pending.enqueue(scene)                                   # ENQUEUE

    def _photo(self, name):
        """Hazırlanan resmin Tk karşılığı (sahnesi başlarken istenir)."""
        photo = ImageTk.PhotoImage(self.art[name].result(), master=self)
        self.photos.append(photo)
        return photo

    def _background(self):
        """Evren renginde parlayan zemin + yarım ton (halftone) noktalar + kenar kararması."""
        W, H = self.W, self.H
        small = (max(1, W // 3), max(1, H // 3))
        r, g, b = [int(self.accent[i:i + 2], 16) for i in (1, 3, 5)]
        base = Image.new("RGB", small, (10, 8, 30))
        glow = Image.new("L", small, 0)
        cx, cy = self.portrait_center[0] / 3, small[1] / 2
        ImageDraw.Draw(glow).ellipse((cx - small[0] * 0.45, cy - small[1] * 0.7, cx + small[0] * 0.75,
                                      cy + small[1] * 0.7), fill=200)
        glow = glow.filter(ImageFilter.GaussianBlur(small[0] * 0.12))
        tint = Image.new("RGB", small, (int(r * 0.45), int(g * 0.45), int(b * 0.45)))
        base = Image.composite(tint, base, glow)
        image = base.resize((W, H), Image.BILINEAR)
        draw = ImageDraw.Draw(image)
        step = max(14, int(18 * self.s))
        dot = (min(255, int(r * 0.5) + 20), min(255, int(g * 0.5) + 20), min(255, int(b * 0.5) + 20))
        for y in range(0, H, step):
            for x in range((y // step % 2) * step // 2, W, step):
                d = 1 + 2.2 * max(0.0, 1 - math.hypot(x - W * 0.75, y - H * 0.45) / (W * 0.55))
                draw.ellipse((x - d, y - d, x + d, y + d), fill=dot)
        return image

    def _portrait(self):
        """Çizgi roman paneli içindeki portre: kâğıt rengi çerçeve + mürekkep kontur."""
        pw, ph = self.pw, self.ph
        border = max(4, int(6 * self.s))
        frame = Image.new("RGBA", (pw + 2 * border + 4, ph + 2 * border + 4), (0, 0, 0, 0))
        draw = ImageDraw.Draw(frame)
        draw.rectangle([0, 0, frame.width - 1, frame.height - 1], fill=INK)
        draw.rectangle([2, 2, frame.width - 3, frame.height - 3], fill=PAPER)
        frame.paste(images.character_pil(self.character, (pw, ph)), (border + 2, border + 2))
        return frame

    def _halftone(self, size):
        """Portrenin arkasındaki yuvarlak yarım ton nokta deseni (saydam PNG)."""
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        r, g, b = [int(self.accent[i:i + 2], 16) for i in (1, 3, 5)]
        step = max(10, size // 34)
        center = size / 2
        for y in range(0, size, step):
            for x in range(0, size, step):
                dist = math.hypot(x - center, y - center) / center
                if dist < 1:
                    d = step * 0.42 * (1 - dist)
                    draw.ellipse((x - d, y - d, x + d, y + d), fill=(r, g, b, int(200 * (1 - dist * 0.6))))
        return image

    # =================================================================
    # ZAMAN ÇİZELGESİ
    # =================================================================
    def start(self):
        if self.finished:
            self._build_page()
            self._finish()
            return
        self.t0 = time.perf_counter()
        self._frame()

    def _build_page(self):
        """Profil sayfasını perdenin arkasında kurar. Sahne durgunken çağrılır: ekranda hareket eden bir şey olmadığı için
        takılma fark edilmez."""
        builder, self.prepare_page = self.prepare_page, None
        if builder is None:
            return
        try:
            if self.winfo_exists():
                self.update_idletasks()         # Durgun kare ekranda kalsın
        except tk.TclError:
            pass
        started = time.perf_counter()
        try:
            builder()
        finally:
            if self.t0 is not None:             # Geçen süre animasyon saatinden düşülür (çıkış atlamasın)
                self.t0 += time.perf_counter() - started

    def _frame(self):
        self.job = None
        if self.finished or not self.winfo_exists():
            return
        try:
            elapsed = time.perf_counter() - self.t0
            t = anim.clamp01(elapsed / self.duration)
            if t >= self.HOLD and self.prepare_page is not None:
                self._build_page()
                elapsed = time.perf_counter() - self.t0
                t = anim.clamp01(elapsed / self.duration)
            # Zamanı gelen sahneleri kuyruğun başından al (FIFO)
            while not self.pending.is_empty() and self.pending.peek().start <= t:
                scene = self.pending.dequeue()                         # DEQUEUE
                if scene.setup:
                    scene.setup()
                self.active.append(scene)
            for scene in list(self.active):
                local = anim.segment(t, scene.start, scene.end)
                if scene.update:
                    scene.update(local)
                if local >= 1:
                    self.active.remove(scene)
            self._spin_rays(elapsed)
            if self.flash_id is not None:                              # Flaş yalnızca bir kare sürer
                self.delete(self.flash_id)
                self.flash_id = None
            if t >= 1 and not self.active:
                self._finish()
                return
            self.job = self.after(anim.FRAME_MS, self._frame)
        except tk.TclError:
            self._finish()
        except Exception:
            log.exception("Giriş animasyonu hatası")
            self._build_page()
            self._finish()

    def skip(self):
        """Tıklama / Esc: kalan sahneleri atla, perdeyi hemen kaldır."""
        if self.finished or self.exiting or self.t0 is None:
            return
        if self.job:                                                   # Ana döngüyü durdur
            self.after_cancel(self.job)
            self.job = None
        self.pending.clear()
        self.active = []
        self._build_page()                                             # Profil henüz kurulmadıysa
        exit_scene = Scene("çıkış", 0, 1, self._setup_exit, self._update_exit)
        exit_scene.setup()
        anim.tween(self, 0.35, exit_scene.update, done=self._finish, easing=anim.linear)

    def _finish(self):
        if self.finished and not self.winfo_exists():
            return
        self.finished = True
        if self.job:
            try:
                self.after_cancel(self.job)
            except tk.TclError:
                pass
        callback, self.on_done = self.on_done, None
        try:
            self.destroy()
        except tk.TclError:
            pass
        if callback:
            callback()

    # =================================================================
    # SAHNELER
    # =================================================================
    # ---- 1) Sinema şeritleri
    def _setup_letterbox(self):
        bar = self.H * 0.075
        self.items["bar_top"] = self.create_rectangle(0, -bar, self.W, 0, fill=INK, outline="")
        self.items["bar_bottom"] = self.create_rectangle(0, self.H, self.W, self.H + bar, fill=INK, outline="")
        self.items["caption"] = self.create_text(
            28 * self.s, self.H - bar / 2, anchor="w", fill=N["faint"], text="COMICDETECTIVE  ·  KARAKTER DOSYASI",
            font=canvas_font(self, 10, "bold"))
        self.items["hint"] = self.create_text(
            self.W - 28 * self.s, self.H - bar / 2, anchor="e", fill=N["faint"], text="Geçmek için tıklayın  ▸",
            font=canvas_font(self, 10, "bold"))

    def _update_letterbox(self, t):
        e, bar = anim.ease_out_cubic(t), self.H * 0.075
        self.coords(self.items["bar_top"], 0, -bar + bar * e, self.W, bar * e)
        self.coords(self.items["bar_bottom"], 0, self.H - bar * e, self.W, self.H + bar - bar * e)
        self._raise_top()

    def _raise_top(self):
        for name in ("bar_top", "bar_bottom", "caption", "hint"):
            if name in self.items:
                self.tag_raise(self.items[name])

    # ---- 2) Dönen ışık hüzmeleri
    def _setup_rays(self):
        self.ray_ids = []
        for i in range(18):
            color = anim.mix_color(self.accent, INK, 0.72 if i % 2 else 0.82)
            self.ray_ids.append(self.create_polygon(0, 0, 0, 0, 0, 0, fill=color, outline=""))
        self.ray_length = 0.0
        self._raise_top()

    def _update_rays_grow(self, t):
        self.ray_length = math.hypot(self.W, self.H) * anim.ease_out_cubic(t)

    def _spin_rays(self, elapsed):
        if not getattr(self, "ray_ids", None):
            return
        cx, cy = self.ray_center
        cx, cy = cx + self.shake[0], cy + self.shake[1]
        # Hüzmeler giderek yavaşlar ve sahne durgunlaşınca (HOLD) tamamen durur
        hold = self.duration * self.HOLD
        base = 0.32 * hold * anim.ease_out_cubic(anim.clamp01(elapsed / hold))      # Toplam dönüş (radyan)
        width = math.pi / 18 * 0.55
        for i, ray in enumerate(self.ray_ids):
            angle = base + i * 2 * math.pi / 18
            x1, y1 = cx + math.cos(angle - width) * self.ray_length, cy + math.sin(angle - width) * self.ray_length
            x2, y2 = cx + math.cos(angle + width) * self.ray_length, cy + math.sin(angle + width) * self.ray_length
            self.coords(ray, cx, cy, x1, y1, x2, y2)

    # ---- 3) Zemin (beyaz flaşla belirir)
    def _setup_background(self):
        self.items["bg"] = self.create_image(0, 0, image=self._photo("zemin"), anchor="nw")
        self.tag_lower(self.items["bg"])
        self._flash("#FFFFFF")

    def _flash(self, color):
        self.flash_id = self.create_rectangle(0, 0, self.W, self.H, fill=color, outline="")

    # ---- 4) Paneller ekrana çarpar
    def _setup_panels(self):
        s = self.s
        shadow = 10 * s
        self.items["halftone"] = self.create_image(-2000, 0, image=self._photo("tram"))
        self.items["lp_shadow"] = self.create_polygon(self._flat(self.left_panel, shadow, shadow), fill="#000000",
                                                      outline="")
        self.items["lp"] = self.create_polygon(self._flat(self.left_panel), fill=anim.mix_color(self.accent, INK, 0.86),
                                               outline=PAPER, width=max(3, int(5 * s)))
        self.items["portrait"] = self.create_image(-2000, 0, image=self._photo("portre"))
        self.items["rp_shadow"] = self.create_polygon(self._flat(self.right_panel, shadow, shadow), fill="#000000",
                                                      outline="")
        self.items["rp"] = self.create_polygon(self._flat(self.right_panel), fill="#121C33", outline=PAPER,
                                               width=max(3, int(5 * s)))
        self._raise_top()

    def _update_panels(self, t):
        e = anim.ease_out_back(t, 1.2)
        dx_left = -self.W * 0.6 * (1 - e)
        dx_right = self.W * 0.7 * (1 - e)
        shadow = 10 * self.s
        self.coords(self.items["lp_shadow"], *self._flat(self.left_panel, dx_left + shadow, shadow))
        self.coords(self.items["lp"], *self._flat(self.left_panel, dx_left))
        px, py = self.portrait_center
        self.coords(self.items["halftone"], px + dx_left + 30 * self.s, py - 20 * self.s)
        self.coords(self.items["portrait"], px + dx_left, py)
        self.coords(self.items["rp_shadow"], *self._flat(self.right_panel, dx_right + shadow, shadow))
        self.coords(self.items["rp"], *self._flat(self.right_panel, dx_right))

    @staticmethod
    def _flat(points, dx=0.0, dy=0.0):
        return [v for x, y in points for v in (x + dx, y + dy)]

    # ---- 5) Çarpma: sarsıntı + flaş + MARVEL! patlaması
    def _setup_impact(self):
        self._flash(PAPER)
        s = self.s
        bx, by = self.right_panel[0][0] + 6 * s, self.right_panel[0][1] - 10 * s    # İki panelin birleştiği köşe
        self.burst_center = (bx, by)
        self.items["burst"] = self.create_polygon(0, 0, 0, 0, 0, 0, fill=N["gold"], outline=INK,
                                                  width=max(2, int(3 * s)))
        universe = (self.character.get("universe") or "Diğer").upper()
        word = {"MARVEL": "MARVEL!", "DC": "DC!"}.get(universe, "BAM!")
        self.burst_size = 34 if len(word) <= 4 else 26
        self.burst_wide = max(1.35, len(word) * 0.29)       # Uzun kelimede yıldız yatayda genişler
        self.items["burst_shadow"] = self.create_text(bx + 3 * s, by + 3 * s, text=word, fill=INK,
                                                      font=canvas_font(self, self.burst_size, "bold", family="title"))
        self.items["burst_text"] = self.create_text(bx, by, text=word, fill=N["red"] if universe != "DC" else "#0B4FB8",
                                                    font=canvas_font(self, self.burst_size, "bold", family="title"))
        self._raise_top()

    def _update_impact(self, t):
        # Sarsıntı: sönümlenen titreşim; bütün öğeler birlikte kayar. İsim yazılmaya
        # başlamadan önce (çarpmanın ilk %30'unda) biter ve her şey yerine döner.
        st = anim.segment(t, 0, 0.3)
        amount = 14 * self.s * (1 - st) ** 2
        new_shake = (math.sin(st * 18) * amount, math.cos(st * 14) * amount * 0.6)
        self.move("all", new_shake[0] - self.shake[0], new_shake[1] - self.shake[1])
        self.shake = new_shake
        # Patlama yıldızı yaylanarak büyür
        k = anim.ease_out_back(anim.segment(t, 0, 0.7), 2.2)
        bx, by = self.burst_center
        bx, by = bx + self.shake[0], by + self.shake[1]
        points = []
        for i in range(24):
            radius = (62 if i % 2 == 0 else 38) * self.s * k
            angle = i * math.pi / 12 + 0.1
            points += [bx + math.cos(angle) * radius * self.burst_wide, by + math.sin(angle) * radius]
        self.coords(self.items["burst"], *points)
        size = max(6, int(self.burst_size * k))
        for name in ("burst_shadow", "burst_text"):
            self.itemconfigure(self.items[name], font=canvas_font(self, size, "bold", family="title"))

    # ---- 6) İsim daktilo gibi yazılır
    def _setup_name(self):
        name = headline(self.character["name"], self.character)
        size = 64
        while size > 26 and len(name) * size * 0.56 * self.s > self.text_w:      # Uzun isim küçülür
            size -= 2
        self.name_text = name
        y = self.right_panel[0][1] + 66 * self.s
        self.items["name_shadow"] = self.create_text(self.text_x + 4 * self.s, y + 4 * self.s, anchor="nw", text="",
                                                     fill=self.accent, font=canvas_font(self, size, "bold", "title"))
        self.items["name"] = self.create_text(self.text_x, y, anchor="nw", text="", fill=N["text"],
                                              font=canvas_font(self, size, "bold", "title"))
        self.name_bottom = y + size * 1.25 * self.s
        self._raise_top()

    def _update_name(self, t):
        count = int(round(len(self.name_text) * anim.ease_out_cubic(t)))
        text = self.name_text[:count]
        cursor = "▌" if t < 1 else ""
        self.itemconfigure(self.items["name"], text=text + cursor)
        self.itemconfigure(self.items["name_shadow"], text=text)

    # ---- 7) Künye satırları kayarak belirir
    def _setup_details(self):
        ch, s = self.character, self.s
        facts = [ch.get("real_name") or "Gerçek adı bilinmiyor",
                 f"İlk görünüm: {ch.get('first_appearance') or '—'}",
                 "   ·   ".join(x for x in (ch.get("team"), (ch.get("universe") or "") + " evreni") if x)]
        self.detail_ids = []
        y = self.name_bottom + 6 * s
        for i, text in enumerate(facts):
            item = self.create_text(self.text_x + 60 * s, y, anchor="nw", text=text, width=self.text_w,
                                    fill=INK, font=canvas_font(self, 16 if i == 0 else 12, "bold" if i else "normal"))
            self.detail_ids.append((item, self.text_x, y, N["muted"] if i == 0 else N["gold"]))
            y += (30 if i == 0 else 22) * s
        description = " ".join((ch.get("description") or "").split())
        if description:                                   # Biyografiden kısa bir alıntı
            if len(description) > 190:
                description = description[:190].rsplit(" ", 1)[0] + "…"
            y += 12 * s
            item = self.create_text(self.text_x + 60 * s, y, anchor="nw", text=f"“{description}”",
                                    width=min(self.text_w, 560 * s), fill=INK,
                                    font=canvas_font(self, 13, "normal"))
            self.detail_ids.append((item, self.text_x, y, N["text"]))
            box = self.bbox(item)
            y = (box[3] if box else y + 60 * s) + 4 * s
        if self.rank:
            item = self.create_text(self.W * 0.94 - 30 * s, self.right_panel[1][1] + 30 * s, anchor="ne",
                                    text=f"POPÜLERLİK  #{self.rank}", fill=INK, font=canvas_font(self, 12, "bold"))
            self.detail_ids.append((item, None, None, N["gold"]))
        self.details_bottom = y
        self._raise_top()

    def _update_details(self, t):
        count = max(1, len(self.detail_ids) - 1)
        for i, (item, x, y, color) in enumerate(self.detail_ids):
            delay = i * 0.45 / count                                   # Son satır tam t=1'de yerine oturur
            local = anim.ease_out_cubic(anim.segment(t, delay, delay + 0.55))
            self.itemconfigure(item, fill=anim.mix_color("#121C33", color, local))
            if x is not None:
                self.coords(item, x + 60 * self.s * (1 - local), y)

    # ---- 8) İstatistik çubukları dolar
    def _setup_stats(self):
        s = self.s
        self.stat_ids = []
        y = max(self.details_bottom + 18 * s, self.right_panel[3][1] - 150 * s)
        x0, x1 = self.text_x, self.text_x + min(self.text_w, 520 * s)
        for label, value, ratio in self.stats:
            self.create_text(x0, y, anchor="w", text=label, fill=N["muted"], font=canvas_font(self, 10, "bold"))
            number = self.create_text(x1, y, anchor="e", text="0", fill=N["text"], font=canvas_font(self, 12, "bold"))
            self.create_rectangle(x0, y + 12 * s, x1, y + 20 * s, fill="#24365F", outline="")
            bar = self.create_rectangle(x0, y + 12 * s, x0, y + 20 * s, fill=self.accent, outline="")
            self.stat_ids.append((number, bar, x0, x1, y, value, ratio))
            y += 44 * s
        self._raise_top()

    def _update_stats(self, t):
        for i, (number, bar, x0, x1, y, value, ratio) in enumerate(self.stat_ids):
            local = anim.ease_out_cubic(anim.segment(t, i * 0.12, 0.7 + i * 0.12))
            self.coords(bar, x0, y + 12 * self.s, x0 + (x1 - x0) * max(0.02, ratio) * local, y + 20 * self.s)
            self.itemconfigure(number, text=str(int(round(value * local))))
            if local >= 1:
                self.itemconfigure(bar, fill=N["gold"] if ratio >= 0.5 else self.accent)

    # ---- 9) Çıkış: perde yukarı kalkar (arkadaki profil sayfası görünür)
    def _setup_exit(self):
        self.exiting = True
        self.configure(cursor="")

    def _update_exit(self, t):
        offset = -self.H * anim.ease_in_cubic(t)
        self.place_configure(y=int(offset))
