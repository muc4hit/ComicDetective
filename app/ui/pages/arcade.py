"""
arcade.py — OYUN SALONU. Kamera atari dolabının ekranına uçar; her şey o ekranın içinde oynanır.

  Seçim ekranı : 3B ızgara zeminin üstünde duran üç oyun afişi (tıkla ve oyna)
  1) Kahraman Kartları : kart düellosu (bu dosya)
  2) Ben Kimim?        : evet/hayır sorularıyla gizli karakteri bulma (who_am_i_panel.py)
  3) Şehir Savunması   : şeritlerden gelen kötülere karşı kahraman yerleştirme (city_defense_panel.py)
Esc oyundan seçim ekranına, seçim ekranından odaya döner. Oyunlar, odaya bakılırken görünmeden kurulur (bkz. encore).

Kahraman Kartları'nın kuralları ve veri yapısı işleri app/core/card_game.py dosyasındadır; bu sayfa oyunu çizer:
  • Solda senin kartın, sağda rakibinki; ikisi de masaya doğru dönük (gerçek perspektif)
  • Altta desteler (QUEUE: öndeki kart en yakındaki) ve ortada biriken yığın (STACK)
  • En altta son eller (STACK: en yeni el en solda)
Zemin yalnızca pencere boyu değişince çizilir; her elde sadece "el" etiketli parçalar yenilenir. Sıradaki elin kartları
oyuncu düşünürken arka planda çizilir (bkz. _look_ahead).
"""

import math
import random
from importlib import import_module

from PIL import Image, ImageDraw, ImageFilter

from app import config
from app.core import art3d, courtesy, images, print_art
from app.core.card_game import COMPUTER, DECK_SIZES, ENEMY_BONUS, OPPONENTS, PLAYER, STATS, CardGame
from app.ui import animation, warmup
from app.ui.office import SceneView, ScenePage
from app.ui.screen import NEON, Choice, Manual, ScreenBar, block_title, floor_grid, floor_rows, scanlines, \
    screen_rect, upper
from app.ui.widgets import canvas_font, headline, truncate, ui_scale

C = config.COLORS
HISTORY_ROWS = 5                  # Altta gösterilen son el sayısı
DECK_ROWS = 9                     # Destelerin görünen kart sayısı
SIZE_LABELS = {f"{name} · {count}": key for key, (name, count, _limit) in DECK_SIZES.items()}
OPPONENT_LABELS = {name.replace(" Rakip", ""): key for key, (name, _desc) in OPPONENTS.items()}
THINK_MS = 650                    # Rakibin "düşünme" süresi (animasyonlar kapalıysa beklemez)
WIN, LOSE, TIE = NEON["yesil"], "#FF5468", NEON["sari"]
STAT_TONES = {"baglanti": NEON["mavi"], "olay": NEON["pembe"], "deneyim": "#FF9A3D", "sohret": NEON["mor"]}
EDGE = print_art.rgb(config.PALETTES["atari"]["border"])          # (C, ekrandaki bölümün renkleridir; masa ise arka planda çizilir)

RULES = [
    "Kartlar karıştırılır; sen ve rakip eşit sayıda kart alırsınız. İki taraf da destesinin EN ÖNÜNDEKİ "
    "kartı oynar. Rakibinin KİM olduğunu görürsün ama PUANLARI gizlidir.",
    "Sıra sendeyse rakibin hangi özellikte zayıf olabileceğini tahmin et ve kartındaki dört özellikten birine "
    "tıkla (ör. yeni bir karaktere karşı Deneyim, az bilinen birine karşı Şöhret). Rakibin puanları açılır; o "
    "özellikte puanı YÜKSEK olan eli kazanır. (Klavyede 1–4 özellik seçer, Boşluk sonraki ele geçer.)",
    "Eli kazanan iki kartı da destesinin SONUNA ekler ve bir sonraki özelliği o seçer. Rakip kazanırsa "
    "sıradaki eli o seçer; 'Sonraki El' ile devam et.",
    "EZELİ DÜŞMAN: İki kart ilişki ağında birbirinin düşmanıysa (ör. Batman ve Joker) özelliği SEÇEN taraf "
    "+10 puan alır. Ekranda 'Ezeli düşmanlar!' yazınca sıranın kimde olduğuna dikkat et.",
    "BERABERLİK: Kartlar ortadaki yığında kalır; sonraki eli kazanan yığındaki bütün kartları alır.",
    "Bütün kartları toplayan oyunu kazanır. El sınırına gelinirse (Kısa 30, Normal 40, Uzun 60 el) "
    "kartı çok olan kazanır.",
]
STAT_HELP = [
    ("Bağlantı", "İlişki ağındaki bağlantı sayısı"),
    ("Olay", "Yer aldığı büyük olay sayısı (olay dosyaları)"),
    ("Deneyim", "İlk göründüğü yıldan bu yana geçen süre"),
    ("Şöhret", "Popülerlik sırası (1. en ünlü)"),
]
STRUCTURE_HELP = [
    ("QUEUE", "Desten bir kuyruktur: oynanan kart ÖNDEN çekilir (dequeue), kazandığın kartlar SONA eklenir "
              "(enqueue)."),
    ("STACK", "Ortadaki yığın: açılan kartlar üst üste konur (push), eli kazanan üstten alır (pop). "
              "'Son Eller' listesi de bir yığındır."),
    ("DICTIONARY", "Kart id'si → karakter ve kart id'si → puanlar; her kart O(1) bulunur."),
    ("GRAPH", "Bağlantı puanı düğümün derecesidir; ezeli düşman bonusu 'düşman' kenarına bakar."),
]

# [VERİ YAPISI: DICTIONARY] oyunun adı -> anahtarı
GAMES = {"Kartlar": "cards", "Ben Kimim?": "whoami", "Savunma": "defense"}
# Kendi paneli olan oyunlar: (dosyası, sınıfı). Dosyalar gerekince yüklenir
PANELS = {"whoami": ("app.ui.pages.who_am_i_panel", "WhoAmIPanel"), "defense": ("app.ui.pages.city_defense_panel", "CityDefensePanel")}
# Seçim ekranındaki afişler: (anahtar, ad, açıklama, renk, dönüş açısı)
POSTERS = [("whoami", "BEN KİMİM?", "Evet/hayır sorularıyla gizli karakteri bul", NEON["mavi"], -30),
           ("cards", "KAHRAMAN\nKARTLARI", "Dört özellik, tek kazanan: kart düellosu", NEON["sari"], 0),
           ("defense", "ŞEHİR\nSAVUNMASI", "Kahramanlarını yerleştir, şehri koru", NEON["pembe"], 30)]
POSTER_CAST = {"whoami": ("spider-man",), "cards": ("joker", "superman", "batman"),
               "defense": ("captain-america", "wonder-woman", "iron-man", "thanos", "joker", "loki")}


class ArcadePage(ScenePage):
    TITLE = "Oyun Salonu"
    SUBTITLE = ""
    PALETTE = "atari"
    FIRST_VIEW = "menu_view"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.game = None
        self.result = None            # Son oynanan elin sonucu (kartlar açıkken gösterilir)
        self.state = "idle"           # choose (sıra sende) / thinking (rakip seçiyor) / reveal / over
        self.record = False           # Biten oyun yeni rekor mu?
        self._job = None              # Rakibin hamlesi için zamanlayıcı
        self._tween = self._loop = None
        self.size_key, self.opponent_key = "normal", "usta"
        self.current_game = None      # Ekrandaki oyun: cards / whoami / defense (None: seçim ekranı)
        self.panels = {}              # [VERİ YAPISI: DICTIONARY] oyun anahtarı -> panel (ilk seçimde kurulur)
        self.views = {}               # [VERİ YAPISI: DICTIONARY] oyun anahtarı -> ekran görünümü
        self.sprites = {}             # [VERİ YAPISI: DICTIONARY] (tür, boy, kart, yön…) -> perspektifli kartın Tk resmi ve yeri
        self.looks = {}               # [VERİ YAPISI: DICTIONARY] aynı anahtar -> arka planda hazırlanmış, daha gösterilmemiş hâli
        self.wave, self.seed = 0, random.random()        # son hazırlığın sırası; sıradaki oyunun karışımı
        self.staged, self.drawn = None, images.changes   # oyunların hazırlandığı pencere boyu; kartların ait olduğu görseller
        self.posters = {}             # [VERİ YAPISI: DICTIONARY] oyun anahtarı -> hazır afişler (bkz. _poster_looks); "zemin", "masa"
        self.menu_state = None        # seçim ekranında yazan skorlar
        self.manual = None

        self.game_seg = Choice(GAMES, self._switch_game)
        self.size_seg = Choice(SIZE_LABELS, lambda _v: self._change_setting(),
                               next(label for label, key in SIZE_LABELS.items() if key == self.size_key))
        self.opponent_seg = Choice(OPPONENT_LABELS, lambda _v: self._change_setting(),
                                   next(label for label, key in OPPONENT_LABELS.items() if key == self.opponent_key))
        self.menu_view = SceneView(self, app, "arcade", self._compose_menu, app.go_room)
        self.card_area = SceneView(self, app, "arcade", self._compose_table, self.open_menu, "Oyunlar")
        self.bar = ScreenBar(self.card_area, self._bar_items())
        for key in "1234":
            self.card_area.bind(key, lambda _e, i=int(key) - 1: self._choose(list(STATS)[i]))
        for key in ("<space>", "<Return>"):
            self.card_area.bind(key, lambda _e: self._next_round())
        self.show_view(self.menu_view)

    # =================================================================
    # OYUNLAR ARASINDA GEÇİŞ
    # =================================================================
    @property
    def whoami(self):
        """Ben Kimim? paneli (henüz kurulmadıysa None)."""
        return self.panels.get("whoami")

    @property
    def defense(self):
        """Şehir Savunması paneli (henüz kurulmadıysa None)."""
        return self.panels.get("defense")

    def _panel(self, key):
        """Ben Kimim? / Şehir Savunması paneli (bir kez kurulur, sonra hep aynısı kullanılır)."""
        if key not in self.panels:
            module, name = PANELS[key]
            view = self.views[key] = SceneView(self, self.app, "arcade", lambda v, k=key: self._compose_panel(v, k), self.open_menu, "Oyunlar")
            self.panels[key] = getattr(import_module(module), name)(view, self.app)
        return self.panels[key]

    def _compose_panel(self, view, key):
        rect = screen_rect(view)
        scanlines(view.base, rect)
        panel, top = self.panels[key], self._bar_place(view, self.panels[key].bar, rect)
        view.window("oyun", panel, rect[0], top, rect[2] - rect[0], rect[3] - top)

    def _bar_place(self, view, bar, rect):
        """Üst satırı "Oyunlar" etiketinin sağına koyar; altındaki boş alanın başladığı y'yi döndürür."""
        s = view.s
        x = 14 * s + 178 * s
        y = max(12 * s, rect[1] - 2 * s)
        view.window("satir", bar, x, y, rect[2] - x, 32 * s)
        return y + 40 * s

    def _switch_game(self, label):
        key = GAMES[label]
        if key == self.current_game:
            return
        self._leave()
        self.current_game = key
        self.game_seg.set(label)
        if key == "cards":
            if self.game is None:
                self.new_game()
            self.show_view(self.card_area)
            self.card_area.focus_set()
            self._render()
            return
        panel = self._panel(key)
        self.show_view(self.views[key])
        panel.on_show()

    def _leave(self):
        """Ekrandan kalkan şey durur: seçim ekranının zemini, Şehir Savunması'nın saati."""
        if self._loop:
            self._loop.cancel()
            self._loop = None
        panel = self.panels.get(self.current_game)
        if panel is not None and hasattr(panel, "on_hide"):
            panel.on_hide()

    def open_menu(self):
        self._leave()
        self.current_game = None
        self.show_view(self.menu_view)
        if self.menu_view.w and self.menu_state != self._menu_state():      # skor ya da bir karakterin görseli değişti
            self.menu_view.redraw()
        self._start_floor()
        if not warmup.building(self.app):
            self.after(60, self.encore)          # (kulis buraya gelemeden açıldıysa)

    def on_show(self, game=None, **_kwargs):
        if self.game is None:
            self.new_game()
        if game:
            self._switch_game(next(label for label, key in GAMES.items() if key == game))
        elif self.current_game is None:
            self.open_menu()
        elif self.current_game != "cards":
            self.panels[self.current_game].on_show()

    def on_hide(self):
        self._leave()

    def encore(self):
        """Oyunlar da görünmeden hazırlanır: bir afişe ilk tıklamada beklenmez. Masanın kartları arka planda çizilir, öteki iki
        oyunun kodu arka planda yüklenir; sonra her oyun, durgun bir anda, seçim ekranının altında bir kez kurulur."""
        size = self._size()
        if self.game is None or min(size) < 60 or size == self.staged:
            return
        self.staged, s = size, ui_scale(self.app)
        work = {key: warmup.background(import_module, module) for key, (module, _name) in PANELS.items()}
        if (self.card_area.w, self.card_area.h) != size:
            work["cards"] = warmup.background(self._rehearse_table, size, s)
        for key, job in work.items():
            warmup.when_quiet(self.app, lambda k=key: self._set_up(k, size), job)

    def _untouched(self, key, size):
        """Oyunu kullanıcı kendisi açmadıysa ve pencerenin boyu hâlâ aynıysa True."""
        return self.winfo_exists() and key != self.current_game and size == self._size()

    def _set_up(self, key, size):
        """Oyunu seçim ekranının altında kısa adımlarla kurar: zemini, parçalarının yeri, oyun alanı, kullanma kılavuzu."""
        fresh = key not in self.panels

        def floor():
            if self._untouched(key, size):
                with warmup.behind(self.app, self):
                    view = self._view(key)
                    if (view.w, view.h) != size:
                        view.redraw(*size)

        def place():                             # (oyun daha başlamadı: parçalar yalnızca boylarını alır)
            if self._untouched(key, size):
                with self.beneath(self._view(key)):
                    pass

        def field():
            if self._untouched(key, size):
                with self.beneath(self._view(key)):
                    self.panels[key].on_show()

        def manual():
            if self._untouched(key, size):
                with self.beneath(self._view(key)):
                    for _side in range(2):       # açılır ve kapanır (ilk kez oynayana açık gelir: kapanır ve açılır)
                        (self if key == "cards" else self.panels[key])._toggle_rules()
                        self.app.update_idletasks()
        for step in [floor, place] + [field] * (key in PANELS) + [manual] * fresh:
            warmup.when_quiet(self.app, step)

    def _view(self, key):
        return self.card_area if key == "cards" else self._panel(key) and self.views[key]

    def settle(self):
        super().settle()
        if self.whoami is not None:
            self.whoami.settle()

    def _rehearse_table(self, size, s):
        """[yan iş parçacığı]"""
        actor, stage = self.double(size, s, "card_area")
        actor._look_ahead = lambda: None
        actor._compose_table(stage)
        self.looks.update(actor.sprites)         # (dublörün "Tk resimleri" PIL resimleridir)

    def _floor(self, view, name, paint):
        """Değişmeyen zemin (name: "zemin", "masa") pencere boyu başına bir kez çizilir."""
        size, kept = (view.w, view.h, view.s), self.posters.get(name)
        if kept is None or kept[0] != size:
            paint(view.base)
            kept = self.posters[name] = size, view.base
        view.base = kept[1]

    def escape(self):
        if self.current_game == "cards" and self.manual is not None and self.manual.winfo_ismapped():
            self._toggle_rules()
        elif self.current_game is not None:
            self.open_menu()
        else:
            return False
        return True

    # =================================================================
    # SEÇİM EKRANI
    # =================================================================
    def _score_lines(self):
        cards, who, city = self.data.card_game_stats(), self.data.whoami_stats(), self.data.defense_stats()
        best = max((v or 0) for v in who["best"].values()), max((v or 0) for v in city["best"].values())
        return {"cards": f"{cards['won']} galibiyet" + (f"  ·  rekor {cards['best']} el" if cards["best"] else "") if cards["played"] else "Henüz oynanmadı",
                "whoami": f"{who['solved']}/{who['cards']} kart  ·  rekor {best[0]}" if who["played"] else "Henüz oynanmadı",
                "defense": f"{city['won']} zafer  ·  rekor {best[1]}" if city["played"] else "Henüz oynanmadı"}

    def _menu_state(self):
        return self._score_lines(), self.data.version

    def _compose_menu(self, view):
        rect = x0, y0, x1, y1 = screen_rect(view)
        u = min((x1 - x0) / 1080, (y1 - y0) / 640)
        self.menu_rect, self.horizon, self.menu_state = rect, y0 + (y1 - y0) * .60, self._menu_state()

        def paint(floor):
            floor_grid(floor, rect, self.horizon, rows=False)
            title = block_title("OYUN SALONU", int(64 * u), NEON["sari"])
            floor.paste(title, (int(view.w / 2 - title.width / 2), int(y0 + 14 * u)), title)
            scanlines(floor, rect)
        self._floor(view, "zemin", paint)
        # Üç afiş: yandakiler ortaya doğru dönük
        h, w = 356 * u, 252 * u
        base = y0 + 500 * u
        scores = self._score_lines()
        for i, (key, name, about, color, angle) in enumerate(POSTERS):
            cx, depth = view.w / 2 + (i - 1) * 322 * u, abs(angle) / 30 * .10
            quad = art3d.card_quad(cx, base - h / 2, w, h, angle, depth)
            looks, px, py = self._poster_looks(key, name, color, quad, w, h, int(16 * u))
            photos = [view.photo(f"afis{key}{lit}", look) for lit, look in enumerate(looks)]
            item = view.create_image(px, py, anchor="nw", image=photos[0], tags="afis")
            view.create_text(cx, base + 44 * u, text=about, width=290 * u, justify="center", fill=C["text"],
                             font=canvas_font(view, 13.5 * u / view.s, "bold"), tags="ustyazi")
            view.create_text(cx, base + 84 * u, text=scores[key], fill=color, font=canvas_font(view, 16 * u / view.s, family="title"), tags="ustyazi")
            label = next(text for text, value in GAMES.items() if value == key)
            view.spot(quad, lambda n=label: self._switch_game(n), lambda on, i=item, p=photos: view.itemconfigure(i, image=p[1 if on else 0]))
        view.create_text(view.w / 2, y1 - 12 * u, text="BİR AFİŞE TIKLA VE OYNA", fill=NEON["sari"],
                         font=canvas_font(view, 17 * u / view.s, family="title"), tags=("ustyazi", "jeton"))
        for y in floor_rows(self.horizon, y1, 0):
            view.create_line(x0, y, x1, y, fill=C["border"], tags="zeminsatir")
        view.tag_lower("zeminsatir")

    def _poster_looks(self, key, name, color, quad, w, h, pad):
        """Afişin sönük ve parlak hâli: perspektif, zemindeki yansıma, neon ışık. ([sönük, parlak], x, y).
        Pencere boyu ve karakterlerin görselleri değişmediği sürece hazır resimler kullanılır."""
        cast = [images.character_master(c) if c else None for c in (self.data.get_character(i) for i in POSTER_CAST[key])]
        kept = self.posters.get(key)
        if kept and kept[0] == quad and all(old is new for old, new in zip(kept[1], cast)):
            return kept[2]
        face, looks = self._poster(key, name, color, (int(w), int(h))), []
        for lit in (False, True):
            look, px, py = art3d.warp(face if lit else art3d.shade(face, .16), quad)
            mirror, mx, my = art3d.warp(face.transpose(Image.FLIP_TOP_BOTTOM).crop((0, 0, face.width, face.height // 5)),
                                        [quad[3], quad[2], (quad[2][0], quad[2][1] + h * .2), (quad[3][0], quad[3][1] + h * .2)])
            fade = Image.linear_gradient("L").resize(mirror.size).point(lambda v: int((255 - v) * .30))
            mirror.putalpha(Image.composite(fade, Image.new("L", mirror.size, 0), mirror.getchannel("A")))
            out = Image.new("RGBA", (look.width + pad * 2, int(my + mirror.height - py) + pad), (0, 0, 0, 0))
            glow = Image.new("L", out.size, 0)
            glow.paste(look.getchannel("A"), (pad, pad))
            glow = glow.filter(ImageFilter.BoxBlur(pad // 2)).point(lambda v, k=.95 if lit else .42: int(v * k))
            out.paste(Image.new("RGBA", out.size, print_art.rgb(color) + (255,)), (0, 0), glow)
            out.alpha_composite(mirror, (max(0, mx - px + pad), max(0, my - py + pad)))
            out.alpha_composite(look, (pad, pad))
            out.shared = True                    # Tk karşılığı da bir kez yapılsın (bkz. office.stock_photo)
            looks.append(out)
        self.posters[key] = (quad, cast, (looks, px - pad, py - pad))
        return self.posters[key][2]

    def _poster(self, key, name, color, size):
        """Oyunun afişi: uygulamadaki karakterlerden kurulan sahne + harfleme."""
        w, h = size
        tone = print_art.rgb(color)
        img = print_art.burst((w, h), (.5, .52), print_art.mix(tone, (10, 8, 30), .82), print_art.mix(tone, (10, 8, 30), .62), 18)
        print_art.dots(img, print_art.mix(tone, (10, 8, 30), .30), "down", cell=max(5, w // 34), power=2.2, peak=.55)

        def person(char_id, box):
            character = self.data.get_character(char_id)
            return images.character_pil(character, box) if character else Image.new("RGB", box, tone)
        cast = POSTER_CAST[key]
        if key == "cards":                       # Yelpaze gibi açılmış üç kart
            cw, ch = int(w * .44), int(h * .40)
            for char_id, angle, dx in zip(cast, (13, -13, 0), (.02, .50, .28)):
                card = Image.new("RGB", (cw + 8, ch + 8), print_art.PAPER)
                card.paste(person(char_id, (cw, ch)), (4, 4))
                turned = card.convert("RGBA").rotate(angle, Image.BICUBIC, expand=True)
                img.paste(turned, (int(w * dx), int(h * (.36 if angle else .31))), turned)
        elif key == "whoami":                    # Gölge içinde biri: kim?
            box = (int(w * .80), int(h * .56))
            shadow = person(cast[0], box).convert("L").point(lambda v: 18 + v // 7)
            img.paste(Image.merge("RGB", (shadow, shadow, shadow.point(lambda v: min(255, v + 26)))), (int(w * .10), int(h * .26)))
            ImageDraw.Draw(img).rectangle((int(w * .10), int(h * .26), int(w * .90), int(h * .82)), outline=tone, width=3)
            mark = print_art.lettering("?", int(h * .42), fill=print_art.YELLOW, ink=(12, 8, 30))
            img.paste(mark, (int(w * .52 - mark.width / 2), int(h * .33)), mark)
        else:                                    # Solda kahramanlar, sağda kötüler, arada surlar
            cell, gap = int(h * .185), int(h * .012)
            for side, ids in ((0, cast[:3]), (1, cast[3:])):
                for i, char_id in enumerate(ids):
                    face = person(char_id, (int(w * .40), cell))
                    x, y = int(w * (.07 if side == 0 else .53)), int(h * .25) + i * (cell + gap)
                    img.paste(face, (x, y))
                    ImageDraw.Draw(img).rectangle((x, y, x + face.width, y + cell), outline=print_art.rgb(NEON["mavi"] if side == 0 else LOSE), width=3)
            versus = print_art.lettering("X", int(h * .16), fill=print_art.WHITE, ink=(12, 8, 30))
            img.paste(versus, (int(w / 2 - versus.width / 2), int(h * .46)), versus)
        art = print_art.fit_lettering(name, int(h * .115), int(w * .90), fill=print_art.WHITE, ink=(12, 8, 30), plate=tone)
        img.paste(art, (int(w / 2 - art.width / 2), int(h * (.055 if "\n" not in name else .02))), art)
        strip = int(h * .105)
        draw = ImageDraw.Draw(img)
        draw.rectangle((0, h - strip, w, h), fill=tone)
        face = print_art.font("harf", strip * .62)
        draw.text((w / 2, h - strip / 2), "1 OYUNCU", font=face, fill=(12, 8, 30), anchor="mm")
        draw.rectangle((0, 0, w - 1, h - 1), outline=tone, width=max(3, w // 60))
        return img

    def _start_floor(self):
        """Izgara zemin yavaşça bize doğru akar, alttaki yazı yanıp söner."""
        if self._loop or not animation.enabled(self.app):
            return

        def tick(seconds):
            view = self.menu_view
            if self.current_game is not None or self.app.current_key != "arcade":
                self._loop = None
                return False
            rows = view.find_withtag("zeminsatir")
            if rows:
                x0, _y0, x1, y1 = self.menu_rect
                for item, y in zip(rows, floor_rows(self.horizon, y1, seconds * .55 % 1)):
                    view.coords(item, x0, y, x1, y)
                view.itemconfigure("jeton", fill=NEON["sari"] if seconds % 1.2 < .8 else C["panel"])
            return True
        self._loop = animation.Loop(self, tick, 40)

    # =================================================================
    # KAHRAMAN KARTLARI: MASA
    # =================================================================
    def _bar_items(self):
        return [("sec", "Deste", self.size_seg), ("sec", "Rakip", self.opponent_seg), ("komut", "Yeni oyun", self.new_game),
                ("komut", "Nasıl oynanır?", self._toggle_rules)]

    def _compose_table(self, view):
        """Sabit zemin (pencere boyu değişince). Üstündeki her şeyi _render çizer."""
        rect = screen_rect(view)
        top = self._bar_place(view, self.bar, rect)
        x0, _y, x1, y1 = rect
        u = self.u = min((x1 - x0) / 1078, (y1 - top) / 636)
        mid = (x0 + x1) / 2
        self.table = {"x0": x0, "x1": x1, "top": top, "bottom": y1, "mid": mid, "half": min((x1 - x0) / 2, 620 * u)}
        self.sprites = {}

        def paint(floor):
            floor_grid(floor, (x0, top, x1, y1), top + 356 * u, color=(91, 79, 214), strength=110)
            scanlines(floor, rect)
            versus = block_title("VS", int(74 * u), NEON["sari"])
            floor.paste(versus, (int(mid - versus.width / 2), int(top + 46 * u)), versus)
            strip = top + 518 * u                # son eller şeridi
            band = floor.crop((int(x0), int(strip), int(x1), int(y1)))
            floor.paste(Image.blend(band, Image.new("RGB", band.size, (10, 8, 26)), .55), (int(x0), int(strip)))
            ImageDraw.Draw(floor).line((x0, strip, x1, strip), fill=EDGE, width=max(1, int(2 * u)))
        self._floor(view, "masa", paint)
        if self.manual is not None and self.manual.winfo_manager():
            self._place_manual()
        if self.game is not None:
            self._render()

    def _font(self, size, weight="normal", family=None):
        return canvas_font(self.card_area, size * self.u / self.card_area.s, weight, family)

    def _toggle_rules(self):
        if self.manual is None:
            self.manual = Manual(self.card_area, [
                ("giris", "Amaç: Bütün kahraman kartlarını toplamak. Puanlar uygulamanın kendi verisinden (ilişki ağı, olaylar, "
                          "popülerlik) hesaplanır."),
                ("kurallar", RULES), ("baslik", "Özellikler (puan 10–99: karakterler arasındaki sırası)", STAT_HELP),
                ("baslik", "Rakipler", list(OPPONENTS.values())), ("baslik", "Bu oyundaki veri yapıları", STRUCTURE_HELP)])
        if self.manual.winfo_manager():
            self.manual.place_forget()
        else:
            self._place_manual()

    def _place_manual(self):
        t = self.table
        w = min(t["x1"] - t["x0"] - 40, 820 * self.u)
        self.manual.place(x=t["mid"] - w / 2, y=t["top"] + 6, width=w, height=t["bottom"] - t["top"] - 16)
        self.manual.lift()

    # =================================================================
    # KAHRAMAN KARTLARI: OYUN AKIŞI
    # =================================================================
    def _change_setting(self):
        """Deste/rakip seçimi: oyun başlamadıysa ya da bittiyse hemen yeni oyun açılır."""
        self.size_key = SIZE_LABELS[self.size_seg.get()]
        self.opponent_key = OPPONENT_LABELS[self.opponent_seg.get()]
        if self.game is None or self.game.round == 0 or self.game.finished:
            self.new_game()
        else:
            self.app.toast("Yeni ayar bir sonraki oyunda geçerli olacak: 'Yeni oyun'a tıkla.")

    def new_game(self):
        self._cancel_job()
        self.game = CardGame(self.data, self.size_key, self.opponent_key, random.Random(self.seed))
        self.seed = random.random()      # Sonraki oyunun kartları şimdiden bellidir (deste boyutu değişse de baştakiler aynıdır)
        self.result = None
        self.record = False
        self.state = "choose"            # İlk eli her zaman oyuncu seçer
        self._render()

    def _choose(self, stat):
        """Oyuncu kartındaki bir özelliğe tıkladı."""
        if self.state != "choose":
            return
        self._after_play(self.game.play(stat))

    def _next_round(self):
        if self.state == "over":
            self.new_game()
            return
        if self.state != "reveal":
            return
        if self.game.turn == PLAYER:
            self.state = "choose"
            self._render()
            return
        self.state = "thinking"          # Sıra rakipte: kısa bir "düşünme" sonra seçer
        self._render()
        if animation.enabled(self.app):
            self._job = self.after(THINK_MS, self._computer_move)
        else:
            self._computer_move()

    def _computer_move(self):
        self._cancel_job()
        if self.state == "thinking" and not self.game.finished:
            self._after_play(self.game.play(self.game.computer_choice()))

    def _after_play(self, result):
        self.result = result
        if self.game.finished:
            self.state = "over"
            self.record = self.data.record_card_game(self.game.winner, self.game.round)
            messages = {PLAYER: ("Tebrikler, oyunu kazandın!", "success"),
                        COMPUTER: ("Rakip oyunu kazandı. Bir daha dene!", "info"),
                        None: ("Oyun berabere bitti.", "info")}
            self.app.toast(*messages[self.game.winner])
        else:
            self.state = "reveal"
        self._render()
        self._clash()

    def _cancel_job(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None

    def destroy(self):
        self._cancel_job()
        self._leave()
        super().destroy()

    # =================================================================
    # KAHRAMAN KARTLARI: ÇİZİM ("el" etiketli parçalar)
    # =================================================================
    def _card_name(self, card):
        character = self.game.character(card)
        return character["name"] if character else card

    def _large(self, u, card, side, glow):
        """Masaya doğru dönük büyük kart. Dönüş: (PIL resmi, dx, dy) — kartın ortasına göre sol üst köşe."""
        w, h = 214 * u, 300 * u
        character = self.game.character(card)
        face = Image.new("RGB", (int(w * 1.2), int(h * 1.2)), print_art.PAPER)
        m, foot = int(face.width * .035), int(face.height * .15)
        face.paste(images.character_pil(character, (face.width - m * 2, face.height - foot - m)), (m, m))
        draw = ImageDraw.Draw(face)
        accent = print_art.rgb(character.get("color") or config.PALETTES["kagit"]["red"])
        draw.rectangle((m, face.height - foot, face.width - m, face.height - m), fill=print_art.INK)
        name = print_art.fit_lettering(headline(character["name"], character), int(foot * .52), face.width - m * 4, fill=print_art.WHITE, stroke=0, smallest=8)
        face.paste(name, (int(face.width / 2 - name.width / 2), int(face.height - foot / 2 - m / 2 - name.height / 2)), name)
        draw.rectangle((0, 0, face.width - 1, face.height - 1), outline=print_art.INK, width=max(2, m // 3))
        draw.line((m, face.height - foot, face.width - m, face.height - foot), fill=accent, width=max(2, m // 2))
        look, x, y = art3d.warp(face, art3d.card_quad(0, 0, w, h, -20 if side == PLAYER else 20, .02))
        pad = int(18 * u)
        out = Image.new("RGBA", (look.width + pad * 2, look.height + pad * 2), (0, 0, 0, 0))
        alpha = Image.new("L", out.size, 0)
        alpha.paste(look.getchannel("A"), (pad, pad))
        alpha = alpha.filter(ImageFilter.BoxBlur(pad // 2))
        tone = print_art.rgb(glow) if glow else (4, 2, 14)
        out.paste(Image.new("RGBA", out.size, tone + (255,)), (0, 0 if glow else pad // 3), alpha if glow else alpha.point(lambda v: int(v * .7)))
        out.alpha_composite(look, (pad, pad))
        return out, x - pad, y - pad

    def _small(self, size, card, side, depth):
        """Destedeki küçük kart; arkadakiler daha koyu. card None ise kartın arkası görünür. Dönüş: _large gibi."""
        w, h = int(size * .72), int(size)
        if card is None:
            face = print_art.burst((w, h), (.5, .5), (74, 22, 120), (106, 40, 201), 14)
        else:
            face = images.character_pil(self.game.character(card), (w, h)).convert("RGB")
        ImageDraw.Draw(face).rectangle((0, 0, w - 1, h - 1), outline=print_art.PAPER, width=max(2, w // 22))
        return art3d.warp(art3d.shade(face, min(.6, depth * .075)), art3d.card_quad(0, 0, w, h, 26 if side == PLAYER else -26))

    @staticmethod
    def _deck_key(u, card, side, depth):
        return "deste", int(96 * u * (1 - depth * .055)), card, side, depth

    def _look(self, key):
        """Anahtarı verilen kartı çizer (Tk'ye dokunmaz: yan iş parçacığında da çalışır)."""
        return (self._large if key[0] == "kart" else self._small)(*key[1:])

    def _sprite(self, key):
        """Kartın Tk resmi ve yeri. Arka planda hazırlandıysa yalnızca Tk'ye verilir (bir kart ~10-20 ms yerine ~1 ms)."""
        if key not in self.sprites:
            look, x, y = self.looks.pop(key, None) or self._look(key)
            self.sprites[key] = self.card_area.tk_image(look), x, y
        return self.sprites[key]

    def _look_ahead(self):
        """Birazdan görünebilecek kartlar arka planda çizilir: eli kazanan ya da berabere kalan kartın ışıklı hâli, sonraki el ve
        "Yeni oyun"un ilk eli. Tıklanınca hepsi hazırdır."""
        game, u, wanted = self.game, self.u, []
        mine, rival = game.player.to_list(), game.computer.to_list()                # [VERİ YAPISI: QUEUE] önden arkaya
        if self.state in ("choose", "thinking"):
            played = [rival[0], mine[0]]
            for glow in (WIN, TIE):
                wanted += [("kart", u, mine[0], PLAYER, glow), ("kart", u, rival[0], COMPUTER, glow)]
            wanted += [("deste", int(84 * u), card, PLAYER, 0) for card in played]
            taken = played + game.pot.to_list()[::-1]                               # kazanan bunları destesinin sonuna ekler
            mine, rival = mine[1:] + taken, rival[1:] + taken
        if self.state != "over":
            wanted += self._on_table(u, mine, rival)
        self.wave += 1
        warmup.background(self._draw_ahead, self.wave, u, wanted, self.seed)

    def _on_table(self, u, mine, rival):
        """Elin başında masada açık duran kartların anahtarları."""
        return [("kart", u, mine[0], PLAYER, None), ("kart", u, rival[0], COMPUTER, None)] + \
            [self._deck_key(u, card, PLAYER, i) for i, card in enumerate(mine[:DECK_ROWS])]

    def _draw_ahead(self, wave, u, wanted, seed):
        """[yan iş parçacığı]"""
        fresh = CardGame(self.data, "uzun", rng=random.Random(seed))
        wanted = wanted + self._on_table(u, fresh.player.to_list(), fresh.computer.to_list())
        for key in wanted:
            courtesy.give_way()
            if wave != self.wave:                # oyun ilerledi: yenisi hazırlanıyor
                return
            if key not in self.sprites and key not in self.looks:
                self.looks[key] = self._look(key)
        for key in set(self.looks) - set(wanted):
            self.looks.pop(key, None)

    def _render(self):
        view = self.card_area
        if not view.w or not hasattr(self, "table"):
            return
        if self._tween:
            self._tween.cancel()
            self._tween = None
        view.delete("el")
        view.clear_spots("el")
        if len(self.sprites) > 70 or self.drawn != images.changes:       # (ekranda kart yokken: Tk, bırakılan resmi hemen siler)
            if self.drawn != images.changes:     # bir karakterin görseli değişti
                self.looks.clear()
            self.sprites, self.drawn = {}, images.changes
        game, result = self.game, self.result
        revealed = self.state in ("reveal", "over")
        if revealed:
            cards = {PLAYER: result["player_card"], COMPUTER: result["computer_card"]}
        else:
            player_card, computer_card = game.top_cards()
            cards = {PLAYER: player_card, COMPUTER: computer_card}
        for side, card in cards.items():
            self._render_side(side, card, revealed or side == PLAYER)
        self._render_center()
        self._render_decks()
        self._render_history()
        view.raise_back()
        self._look_ahead()

    def _render_side(self, side, card, shown):
        """Büyük kart ve yanındaki dört özellik. Rakibin karakteri görünür, PUANLARI el oynanınca açılır."""
        view, u, t = self.card_area, self.u, self.table
        sign = -1 if side == PLAYER else 1
        revealed = self.state in ("reveal", "over")
        winner = self.result["winner"] if revealed else None
        chosen = self.result["stat"] if revealed else None
        glow = None
        if revealed:
            glow = TIE if winner is None else (WIN if winner == side else None)
        photo, dx, dy = self._sprite(("kart", u, card, side, glow))
        cx, cy = t["mid"] + sign * (t["half"] - 122 * u), t["top"] + 176 * u
        view.create_image(cx + dx, cy + dy, anchor="nw", image=photo, tags=("el", f"kart_{side}"))
        title = "SENİN KARTIN" if side == PLAYER else "RAKİBİN KARTI"
        view.create_text(cx, t["top"] + 2 * u, anchor="n", text=title, fill=C["muted"], font=self._font(13, family="title"), tags="el")
        # Özellikler: kartın iç yanında dört satır
        w, h = 172 * u, 66 * u
        x0 = cx + 124 * u if side == PLAYER else cx - 124 * u - w
        self.bars = getattr(self, "bars", {})
        for i, (stat, (name, _desc)) in enumerate(STATS.items()):
            y0, tone = t["top"] + 36 * u + i * 73 * u, STAT_TONES[stat]
            score, raw = self.game.stats[card][stat] if shown else ("?", "gizli puan")
            if stat == chosen:
                tone = TIE if winner is None else (WIN if winner == side else LOSE)
                if self.result[f"{side}_bonus"]:
                    raw = f"+{self.result[f'{side}_bonus']} ezeli düşman!"
            live = side == PLAYER and self.state == "choose"
            dim = revealed and stat != chosen
            edge = tone if (live or stat == chosen) else C["border"]
            box = view.create_rectangle(x0, y0, x0 + w, y0 + h, fill=C["card"] if not dim else C["panel"], outline=edge,
                                        width=max(1, int((3 if stat == chosen else 2) * u)), tags="el")
            text = C["faint"] if dim else C["text"]
            number = f"{i + 1}  " if live else ""
            view.create_text(x0 + 10 * u, y0 + 17 * u, anchor="w", text=number + upper(name), fill=tone if not dim else C["faint"],
                             font=self._font(14, family="title"), tags="el")
            view.create_text(x0 + w - 10 * u, y0 + 21 * u, anchor="e", text=str(score), fill=text, font=self._font(24, family="title"), tags="el")
            view.clipped(x0 + 10 * u, y0 + 39 * u, raw, w - 20 * u, self._font(11), C["muted"] if not dim else C["faint"], tags="el")
            bx, by, bw = x0 + 10 * u, y0 + h - 12 * u, w - 20 * u
            view.create_rectangle(bx, by, bx + bw, by + 5 * u, fill=C["input"], width=0, tags="el")
            if shown:
                bar = view.create_rectangle(bx, by, bx + bw * score / 99, by + 5 * u, fill=tone if not dim else C["border"], width=0, tags="el")
                self.bars[(side, stat)] = (bar, bx, by, bw * score / 99, 5 * u)
            if live:
                view.spot((x0, y0, x0 + w, y0 + h), lambda k=stat: self._choose(k),
                          lambda on, b=box, c=tone: view.itemconfigure(b, fill=C["card_hover"] if on else C["card"]), "el")

    def _render_center(self):
        view, u, t = self.card_area, self.u, self.table
        status, head, color, lines, action = self._messages()
        x, w = t["mid"], 2 * (t["half"] - 122 * u - 124 * u - 172 * u) - 24 * u
        view.create_text(x, t["top"] + 22 * u, text=upper(status), fill=C["muted"], font=self._font(13, family="title"), tags="el")
        item = view.create_text(x, t["top"] + 148 * u, anchor="n", text=upper(head), width=w, justify="center", fill=color,
                                font=self._font(23, family="title"), tags="el")
        y = view.bbox(item)[3] + 8 * u
        rival = self.game.rivalry() and self.state in ("choose", "thinking")
        if rival:
            mine = self.state == "choose"
            item = view.create_text(x, y, anchor="n", width=w, justify="center", fill=WIN if mine else LOSE, font=self._font(13, "bold"), tags="el",
                                    text=f"EZELİ DÜŞMANLAR! Seçen {'sensin' if mine else 'rakip'}: +{ENEMY_BONUS} puan.")
            y = view.bbox(item)[3] + 6 * u
        view.create_text(x, y, anchor="n", text="\n".join(lines), width=w, justify="center", fill=C["muted"], font=self._font(12.5), tags="el")
        if action:
            view.label_button(x, t["top"] + 330 * u, action, self._next_round, "red" if self.state != "over" else "yellow",
                              17 * u / view.s, anchor="s", tags="el", tag="el")

    def _messages(self):
        """Ortadaki yazılar: (üst satır, başlık, renk, açıklama satırları, düğme)."""
        game, result = self.game, self.result
        turn = game.round + 1
        if self.state == "choose":
            rival = self._card_name(game.computer.peek())
            return f"El {turn} · Sıra sende", "Bir özellik seç", C["text"], [f"{rival} hangi özellikte zayıf olabilir?"], None
        if self.state == "thinking":
            name, about = OPPONENTS[game.opponent]
            return f"El {turn} · Sıra rakipte", "Rakip düşünüyor…", NEON["mavi"], [f"{name}: {about.lower()}."], None
        stat_name, winner = STATS[result["stat"]][0], result["winner"]
        score = f"{stat_name}: {result['player_score']} – {result['computer_score']}"
        if self.state == "over":
            counts = game.counts()
            head, color = {PLAYER: ("Oyunu kazandın!", WIN), COMPUTER: ("Oyunu kaybettin", LOSE), None: ("Oyun berabere", TIE)}[game.winner]
            lines = [f"{game.round} el oynandı. Sen {counts['player']} – Rakip {counts['computer']} kart."]
            if game.round >= game.max_rounds and counts["player"] and counts["computer"]:
                lines.insert(0, f"El sınırı ({game.max_rounds}) doldu.")
            if self.record:
                lines.append("YENİ REKOR: en az elde kazanılan oyun!")
            return "Oyun bitti", head, color, [f"Son el · {score}"] + lines, "Yeni oyun"
        head, color = {PLAYER: ("Eli kazandın!", WIN), COMPUTER: ("Eli rakip aldı", LOSE), None: ("Berabere", TIE)}[winner]
        lines = [f"Rakip '{stat_name}' seçti."] if result["chooser"] == COMPUTER else []
        lines.append(score)
        if winner is None:
            lines.append(f"Kartlar yığında bekliyor ({result['pot']} kart).")
        else:
            lines.append(f"{len(result['taken'])} kart {'destenin' if winner == PLAYER else 'rakibin destesinin'} sonuna eklendi.")
        return f"El {result['round']} · {stat_name}", head, color, lines, "Sonraki el"

    def _render_decks(self):
        """Altta iki deste ve ortadaki yığın; kartlar 3B zeminde ufka doğru dizilir."""
        view, u, t, game = self.card_area, self.u, self.table, self.game
        counts = game.counts()
        base = t["top"] + 486 * u
        for side, deck in ((PLAYER, game.player.to_list()), (COMPUTER, game.computer.to_list())):   # [VERİ YAPISI: QUEUE] önden arkaya
            sign = -1 if side == PLAYER else 1
            for i in reversed(range(min(DECK_ROWS, len(deck)))):
                key = self._deck_key(u, deck[i] if side == PLAYER else None, side, i)
                photo, dx, dy = self._sprite(key)
                x = t["mid"] + sign * (150 * u + i * 44 * u * (1 - i * .028))
                view.create_image(x + dx, base - key[1] / 2 - i * 4.2 * u + dy, anchor="nw", image=photo, tags="el")
            x = t["mid"] + sign * 112 * u
            who, color = ("DESTEN", NEON["yesil"]) if side == PLAYER else ("RAKİP", LOSE)
            anchor = "nw" if side == PLAYER else "ne"
            edge = t["mid"] + sign * t["half"]
            view.create_text(edge, t["top"] + 344 * u, anchor=anchor, text=f"{who}  {counts[side]} KART", fill=color, font=self._font(18, family="title"), tags="el")
            view.create_text(edge, t["top"] + 367 * u, anchor=anchor, text="QUEUE · öndeki kart ortada", fill=C["faint"], font=self._font(11, "bold"), tags="el")
        pot = game.pot.to_list()                 # [VERİ YAPISI: STACK] alttan üste
        x, y = t["mid"], t["top"] + 500 * u
        view.create_text(x, y, text=f"YIĞIN · STACK  {len(pot)}" if pot else "YIĞIN · STACK  boş", fill=NEON["sari"] if pot else C["faint"],
                         font=self._font(12, "bold"), tags="el")
        for i, card in enumerate(pot[-6:]):
            size = int(84 * u)
            photo, dx, dy = self._sprite(("deste", size, card, PLAYER, 0))
            view.create_image(x + dx + (i % 2) * 7 * u, y - 14 * u - size / 2 - i * 9 * u + dy, anchor="nw", image=photo, tags="el")

    def _render_history(self):
        """Son eller: history yığınının üstünden alta (en yeni el en solda)."""
        view, u, t = self.card_area, self.u, self.table
        recent = self.game.recent(HISTORY_ROWS)                  # [VERİ YAPISI: STACK] üstten alta: en yeni önce
        top, left, w = t["top"] + 524 * u, t["x0"] + 14 * u, (t["x1"] - t["x0"] - 28 * u)
        stats = self.data.card_game_stats()
        best = f"  ·  rekor {stats['best']} el" if stats["best"] else ""
        view.create_text(left, top + 10 * u, anchor="w", text="SON ELLER · STACK", fill=NEON["mavi"], font=self._font(13, family="title"), tags="el")
        view.create_text(left + w, top + 10 * u, anchor="e", fill=C["muted"], font=self._font(12, "bold"), tags="el",
                         text=f"{stats['played']} oyun  ·  {stats['won']} galibiyet  ·  {stats['lost']} mağlubiyet{best}")
        if not recent:
            view.create_text(left, top + 48 * u, anchor="w", text="Henüz el oynanmadı. Oynadığın her el buraya üstten eklenir.", fill=C["faint"], font=self._font(13), tags="el")
            return
        cell = w / HISTORY_ROWS
        for i, item in enumerate(recent):
            color = TIE if item["winner"] is None else (WIN if item["winner"] == PLAYER else LOSE)
            x = left + i * cell
            view.create_rectangle(x, top + 28 * u, x + 4 * u, top + 84 * u, fill=color, width=0, tags="el")
            fade = C["text"] if i == 0 else C["muted"]
            view.clipped(x + 13 * u, top + 38 * u, f"El {item['round']} · {STATS[item['stat']][0]}", cell - 90 * u, self._font(12, "bold"), C["faint"], tags="el")
            view.create_text(x + cell - 16 * u, top + 38 * u, anchor="e", text=f"{item['player_score']}–{item['computer_score']}", fill=color,
                             font=self._font(16, family="title"), tags="el")
            for k, side in enumerate((PLAYER, COMPUTER)):
                view.clipped(x + 13 * u, top + (57 + k * 17) * u, truncate(self._card_name(item[f"{side}_card"]), 26), cell - 30 * u,
                             self._font(12.5, "bold" if item["winner"] == side else "normal"), fade if item["winner"] in (side, None) else C["faint"], tags="el")

    def _clash(self):
        """El oynanınca iki kart ortada çarpışır gibi ileri atılır, puan çubukları dolar."""
        view = self.card_area
        if not animation.enabled(self.app) or not view.winfo_viewable():
            return
        stat, moved = self.result["stat"], [0.0]
        bars = [self.bars[(side, stat)] for side in (PLAYER, COMPUTER)]

        def update(t):
            push = math.sin(min(1, t * 1.6) * math.pi) * 30 * self.u
            step, moved[0] = push - moved[0], push
            view.move(f"kart_{PLAYER}", step, 0)
            view.move(f"kart_{COMPUTER}", -step, 0)
            for item, x, y, width, height in bars:
                view.coords(item, x, y, x + width * t, y + height)
        self._tween = animation.tween(self, .42, update)
