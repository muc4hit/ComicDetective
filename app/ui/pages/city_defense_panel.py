"""
city_defense_panel.py — OYUN SALONU: "Şehir Savunması" oyununun ekranı (Oyun Salonu sayfasının üçüncü oyunu).

Oyunun kuralları ve veri yapısı işleri app/core/city_defense.py dosyasındadır; bu panel yalnızca oyunu
ekranda gösterir ve canlandırır:
  • Savaş alanı — tek bir tk.Canvas: üstte durum satırı (canlar, enerji, dalga, skor), ortada 5 şerit,
          altta kahraman kadrosu. Kart seç → kareye tıkla → yerleştir; altın küreye tıkla → enerji topla;
          halkası dolan kahramana tıkla → süper güç; sahadaki kahramanın kartına tıkla → güçlendir.
  • Radar — sağdaki dar ekran: dalga sırasının başı (QUEUE) ve her şeridin kuyruğu, portrelerle.

ANİMASYONLAR (hepsi tuvalde, ek paket yok)
  Yürüme sekmesi, saldırı hamlesi, vurulunca parlama, uçan mermiler ve izleri, alan dalgası, kıvılcımlar,
  yükselen hasar sayıları, yenilince patlama parçacıkları, düşen ve parlayan enerji küreleri, toplanan kürenin
  enerji sayacına uçması, Uçan kötünün kavisli atlayışı, süper güç efektleri (ışın, şok dalgası, şimşek),
  dalga afişi ve şehir vurulunca sarsıntı. Animasyon saati oyunun kendi saatidir (game.time): oyun
  duraklayınca her şey olduğu yerde donar.

PERFORMANS
  • Kareler Tk öğeleriyle değil bir PIL resmine çizilir (bkz. app/ui/slate.py) ve oyun akarken doğrudan pencereye basılır
    (office.Painter): saniyede ~60 kare. Oyun durunca son kare Tk'ye verilir (office.Floor).
  • Sabit zemin yalnızca boyut değişince, durum çubuğu ve kadro yalnızca içerikleri değişince çizilir (bkz. _strip).
  • Fare olayları tuvalin tamamına bağlıdır; hedef konumdan hesaplanır.
  • Portreler arka planda hazırlanır, gelene kadar yerlerinde baş harfler durur (warmup.Portraits).
  • Sayfa/oyun gizlenince oyun kendiliğinden duraklar, döngü durur (arka planda işlemci harcamaz).
"""

import math
import random
import time
import tkinter as tk
from functools import lru_cache

from PIL import Image, ImageDraw

from app import config
from app.core import print_art
from app.core.city_defense import (BOUNTY, COLS, ENEMY_MULTIPLIER, HENCHMAN, HENCHMAN_INFO, HERO_ROLES, LANES,
                                   LEVELS, MAX_LEVEL, ORB_LIFE, ORB_VALUE, RECHARGE, SKY_ORB_EVERY, SPAWN_X,
                                   START_LIVES, SUPER_TIME, VILLAIN_KINDS, CityDefenseGame)
from app.core.text_utils import initials, upper
from app.ui import animation, warmup
from app.ui.office import Floor, Painter, stock_photo
from app.ui.screen import NEON, Choice, Manual, ScreenBar, heart
from app.ui.slate import Slate, oval
from app.ui.widgets import button, canvas_font, truncate, ui_scale

C = config.COLORS
N = config.NIGHT_COLORS           # Koyu zeminli tuvalin renkleri
HERO_RING, VILLAIN_RING = "#7FB2FF", C["red"]
LEVEL_LABELS = {name: key for key, (name, *_rest) in LEVELS.items()}
UPCOMING_ROWS = 6                 # Radarda gösterilen sıradaki kötü sayısı
GROUND = ("#1B2A4A", "#21335A")   # Satranç tahtası gibi kareler
SKY_BLUE, ORB_GOLD, ORB_LIGHT = "#7FD4FF", "#F2C14E", "#FFF1C2"

# [VERİ YAPISI: DICTIONARY] rol/tip -> (renk, rozet harfi)
ROLE_STYLE = {"nisanci": ("#4C8DF6", "N"), "muhafiz": ("#3FB950", "M"), "dovuscu": ("#F07B3F", "D"),
              "buyucu": ("#A970FF", "B"), "stratejist": ("#FFB840", "S")}
KIND_STYLE = {"piyade": ("#C8424F", "P"), "kosucu": ("#FF8A3D", "K"), "dev": ("#9C5B3B", "D"),
              "ucan": ("#C77DFF", "U"), "nisanci": ("#FF4D6D", "N"), "buyucu": ("#45C486", "B"),
              "lider": ("#FFB000", "L"), "yardakci": ("#6B6B78", "Y")}

RULES = [
    "Kötüler dalgalar halinde SAĞDAKİ geçitlerden gelir ve sola, ŞEHRE doğru yürür. Şehre ulaşan her kötü 1 can "
    f"götürür; {START_LIVES} can bitince şehir düşer.",
    f"ENERJİ: Şehrin üstüne her {SKY_ORB_EVERY:.0f} sn'de altın bir küre düşer; Stratejist kahramanlar küre üretir, "
    f"yenilen kötüler küre bırakır. Küreye TIKLA, toplanır (+{ORB_VALUE}). Toplanmayan küre {ORB_LIFE:.0f} sn sonra söner.",
    "Alttaki kadrodan bir kahramana tıkla, sonra şeritte boş bir kareye tıkla: kahraman oraya iner. Kartın "
    "altındaki sayı enerji maliyetidir (sağ tık seçimi bırakır). Her kahramandan sahada bir tane olabilir.",
    "ROLLER: Her kahramanın kanonik güçlerinden bir rolü vardır (kartın üstündeki renkli harf): Nişancı uzaktan "
    "ateş eder, Muhafız duvar gibi dayanır, Dövüşçü yakından hızlı vurur, Büyücü alana vurup yavaşlatır, "
    "Stratejist küre üretir.",
    "KÖTÜ TİPLERİ: Koşucu çok hızlıdır, Dev zırhlıdır, Uçan ilk kahramanın üstünden atlar, Nişancı uzaktan ateş "
    "eder, Büyücü yanındakileri iyileştirir, Lider yardakçılarını çağırır. Her dalganın sonunda taçlı bir LİDER gelir.",
    f"SÜPER GÜÇ: Sahadaki kahramanın çevresindeki halka {SUPER_TIME:.0f} sn'de dolar. Halka parlayınca kahramana "
    "tıkla: rolüne göre süper güç (ör. Nişancı: bütün şeride ateş, Muhafız: kalkan ve itme).",
    f"GÜÇLENDİR: Sahadaki bir kahramanın KARTINA tıkla: enerji karşılığında bir seviye yükselir (en çok {MAX_LEVEL}): "
    "daha çok hasar, daha çok can.",
    f"EZELİ DÜŞMAN: Kahraman vurduğu kötünün ilişki ağındaki düşmanıysa (ör. Batman–Joker) {ENEMY_MULTIPLIER} kat "
    "hasar verir. Bir kahraman seçince ezeli düşmanlarının geldiği şeritler altın renkle parlar.",
    f"Kötü bir kahramana dayanınca durur ve ona saldırır; yenilen kahraman {RECHARGE:.0f} sn sonra yeniden "
    "yerleştirilebilir. 'Geri Al' son yerleştirdiğin kahramanı kaldırır, enerjinin yarısı geri döner.",
    "Skor: yenilen kötü × 10 + yardakçı × 3 + lider × 40; şehri kurtarırsan kalan can × 30.",
]
STRUCTURE_HELP = [
    ("QUEUE", "Dalga sırası bir kuyruktur: zamanı gelen kötü BAŞTAN çıkar (dequeue) ve şeridine girer. Her şerit "
              "de bir kuyruktur: kötüler birbirini geçemez, yeni gelen (yardakçılar da) sona eklenir (enqueue); "
              "kahraman kuyruğu baştan gezip önündeki ilk kötüye vurur. Aynı anda birkaç kötü yenilirse kuyruk "
              "bir tur döndürülür (dequeue + enqueue): sıra bozulmadan yenilenler çıkar."),
    ("GRAPH", "Karakterlerin tarafı (kahraman/kötü) takımdan ve ilişki ağından çıkarılır; kadro gelecek "
              "kötülerin ezeli düşmanlarından seçilir; 'düşman' kenarı 2 kat hasar demektir."),
    ("DICTIONARY", "Savaş alanı bir sözlüktür: (şerit, kare) → kahraman; bir karenin dolu olup olmadığı O(1) "
                   "bulunur. Karakter id → hasar, can, rol, tip; rol/tip adı → katsayılar."),
    ("STACK", "Yerleştirmeler bir yığındadır: 'Geri Al' en son yerleştirileni kaldırır (pop)."),
]
SUPER_BANNERS = {role: upper(spec["super"]) + "!" for role, spec in HERO_ROLES.items()}


def _mix(color_a, color_b, t):
    """İki rengin arası (t=0 → a, t=1 → b). Tk'de saydamlık olmadığı için solma efekti böyle yapılır."""
    t = max(0.0, min(1.0, t))
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _ease_out(p):
    return 1 - (1 - max(0.0, min(1.0, p))) ** 3


@lru_cache(maxsize=16)
def _heart(r, alive):
    """Can göstergesi: dolu ya da sönmüş kalp (RGBA)."""
    k, n, fill = 4, int(r * 2.4) + 2, print_art.rgb(N["red"] if alive else "#2C2430")
    big = Image.new("RGBA", (n * k, n * k), fill + (0,))
    ImageDraw.Draw(big).polygon(heart(n * k / 2, n * k / 2, r * k), fill, None if alive else "#5C4A58", k)
    return big.reduce(k)


@lru_cache(maxsize=128)
def _badge(r, color, letter, font):
    """Rol / tip rozeti: renkli daire içinde bir harf (RGBA)."""
    look = oval((round(r * 2) + 1,) * 2, color, "#0C1220", 1).copy()
    Slate(look).create_text(look.width / 2, look.height / 2, letter, "#0C1220", font)
    return look


class CityDefensePanel(tk.Frame):
    """Şehir Savunması oyun alanı. bar: ekranın üst satırı (Oyun Salonu sayfası yerleştirir)."""

    def __init__(self, master, app):
        super().__init__(master, bg=C["panel"])
        self.app, self.data = app, app.data
        self.level = "normal"
        self.game = None
        self.running = False          # Zaman akıyor mu? (duraklatma, kurallar ekranı, gizlenme durdurur)
        self.selected = None          # Seçili kahraman (kadrodan)
        self.hover = None             # ("kart", id) / ("kure", id) / ("birim", şerit, kare) / ("kotu", uid) / ("kare", ş, k)
        self.view = "board"
        self.record = False
        self.effects = []             # Kısa ömürlü efektler (oyun saatine göre): kıvılcım, sayı, patlama…
        self.message = None           # (yazı, renk, bitiş zamanı) — durum çubuğundaki bilgi
        self.layout = None            # Tuvaldeki ölçüler (_on_resize hesaplar)
        self.fonts = {}
        self._frame_job = None
        self._last = 0.0
        self.portraits = warmup.Portraits(self.data)
        self.ground = self.film = None                   # Sabit zemin; oyun akarken üstüne çizilen resim (PIL)
        self.slate = None             # O an üstüne çizilen resim (bkz. slate.py)
        self.strips = {}              # [VERİ YAPISI: DICTIONARY] durum çubuğu / kadro -> (içeriğinin imzası, hazır resmi)
        self._panel_signature = None
        self._side_drawn = 0.0
        self._shake_until = 0.0
        self._energy_anchor = (60, 15)
        self._cursor = ""
        self._fx = random.Random()    # Yalnızca görsel rastgelelik (parçacık yönleri)

        self.level_seg = Choice(LEVEL_LABELS, self._change_level, LEVELS[self.level][0])
        self.bar = ScreenBar(master)
        self._build(ui_scale(self))
        self._render_buttons()
        if self.data.defense_stats()["played"] == 0:       # İlk kez oynayana önce kuralları göster
            self._toggle_rules()

    # =================================================================
    # KURULUM (bir kez)
    # =================================================================
    def _build(self, s):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, bg=N["panel"], highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", lambda _e: self._set_hover(None))
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Button-3>", lambda _e: self._select(None))
        self.floor, self.painter, self.painted = Floor(self.canvas), Painter(self.canvas), False
        self.canvas.bind("<Expose>", lambda _e: self.painted and self.after_idle(self.painter.again))      # (üstünden bildirim kalktı)
        self.canvas_button = button(self.canvas, "Yeni Oyun", "refresh", self.new_game, kind="gold", height=38)
        self.radar = tk.Canvas(self, bg=C["panel"], width=int(212 * s), highlightthickness=0, bd=0)
        self.radar.grid(row=0, column=1, sticky="ns", padx=(int(14 * s), 0))
        self.radar.bind("<Configure>", self._on_radar_resize)
        self.manual = Manual(self, [
            ("giris", "Amaç: Uygulamadaki kahramanlarla şehri, dalgalar halinde gelen kötülere karşı korumak. Kim kahraman, kim "
                      "kötü, kim kimin düşmanı, kimin hangi rolde olduğu: hepsi uygulamanın kendi verisinden (takımlar, güçler "
                      "ve ilişki ağı) gelir."),
            ("kurallar", RULES),
            ("baslik", "Kahraman rolleri (güçlerden)", [
                (f"{ROLE_STYLE[role][1]} {spec['name']}", f"{spec['desc']} Süper: {spec['super']} ({spec['super_desc']}).", ROLE_STYLE[role][0])
                for role, spec in HERO_ROLES.items()]),
            ("baslik", "Kötü tipleri (güçlerden)", [(f"{KIND_STYLE[kind][1]} {spec['name']}", spec["desc"], KIND_STYLE[kind][0])
                                                     for kind, spec in VILLAIN_KINDS.items()]),
            ("baslik", "Bu oyundaki veri yapıları", STRUCTURE_HELP), ("baslik", "Skorun", [])])

    def _on_radar_resize(self, _event):
        self._panel_signature = None
        if self.game is not None:
            self._render_side()

    # =================================================================
    # OYUN AKIŞI
    # =================================================================
    def on_show(self):
        if self.game is None:
            self.new_game()
        elif not warmup.building(self.app):
            if self.portraits.arrived():
                self.strips.clear()
            self._render_side()
            self._draw_dynamic()                         # Duraklatıldıysa "DURAKLATILDI" görünür
            if self.running:                             # Kulisin hazırladığı oyun, oyuncu gelince başlar (bkz. _start_loop)
                self._start_loop()
        self._render_rules_score()

    def on_hide(self):
        """Başka oyuna/sayfaya geçilince oyun durur (döngü arka planda çalışmaz); dönünce "DURAKLATILDI" yazar."""
        if self.running:
            self.running = False
            self._render_buttons()

    def new_game(self):
        self.game = CityDefenseGame(self.data, self.level)
        self.selected = None
        self.hover = None
        self.record = False
        self.effects = []
        self.message = None
        self._panel_signature = None
        self.running = self.view == "board"
        if self.layout:
            self._compute_layout(self.layout["w"], self.layout["h"])   # Kadro boyu değişmiş olabilir
        self._queue_portraits()
        self._render_side()
        self._render_buttons()
        self._redraw()
        self._start_loop()

    def _change_level(self, label):
        self.level = LEVEL_LABELS[label]
        game = self.game
        if game is None or game.finished or (game.time < 1 and not game.grid):
            self.new_game()
        else:
            self.app.toast("Yeni zorluk bir sonraki oyunda geçerli olacak: 'Yeni Oyun'a bas.")

    def toggle_pause(self):
        if self.game is None or self.game.finished:
            return
        if self.running:
            self.pause()
        else:
            self.resume()

    def pause(self):
        self.running = False
        self._render_buttons()
        self._draw_dynamic()

    def resume(self):
        if self.game is None or self.game.finished or self.view != "board":
            return
        self.running = True
        self._render_buttons()
        self._start_loop()

    def _toggle_rules(self):
        """Savaş alanı <-> Nasıl Oynanır? (kurallar okunurken oyun durur)."""
        if self.view == "board":
            self.view = "rules"
            self.pause()
            self.manual.grid(row=0, column=0, columnspan=2, sticky="nsew")
            self.canvas.grid_remove()
            self.radar.grid_remove()
            self._render_rules_score()
        else:
            self.view = "board"
            self.manual.grid_remove()
            self.canvas.grid()
            self.radar.grid()
            self.resume()
        self._render_buttons()

    def _select(self, hero):
        self.selected = hero
        if hero:
            ok, reason = self._hero_ready(hero)
            if not ok:
                self._say(reason, N["red"])
        self._refresh()

    def _hero_ready(self, hero):
        game = self.game
        if game.hero_cell(hero):
            return False, f"{self.data.character_name(hero)} zaten sahada (her kahramandan bir tane)."
        if game.recharge.get(hero, 0) > 0:
            return False, f"{self.data.character_name(hero)} toparlanıyor: {game.recharge[hero]:.0f} sn."
        if game.energy < game.cost(hero):
            return False, f"Yetersiz enerji: {game.cost(hero)} gerekli, {game.energy} var. Altın küreleri topla!"
        return True, ""

    def _card_clicked(self, hero):
        """Sahadaki kahramanın kartı → güçlendir; değilse seç / seçimi bırak."""
        game = self.game
        if game.hero_cell(hero):
            price = game.upgrade_cost(hero)
            name = self.data.character_name(hero)
            if price is None:
                self._say(f"{name} en yüksek seviyede (Sv.{MAX_LEVEL}).", N["muted"])
            elif game.energy < price:
                self._say(f"{name} güçlendirmek için {price} enerji gerekli ({game.energy} var).", N["red"])
            else:
                unit = game.upgrade(hero)
                self._effect("guclendi", lane=unit["lane"], x=unit["col"] + 0.5, dur=0.9)
                self._say(f"{name} güçlendi: Sv.{unit['level']} — hasar {unit['damage']}, can {unit['max_hp']}.",
                          N["green"])
            self.selected = None
            self._refresh()
            return
        self._select(None if self.selected == hero else hero)

    def _place(self, lane, col):
        hero, game = self.selected, self.game
        ok, reason = game.can_place(hero, lane, col)
        if not ok:
            self._say(reason, N["red"])
            self._refresh()
            return
        game.place(hero, lane, col)
        self._effect("toz", lane=lane, x=col + 0.5, dur=0.45)
        bonus = lane in game.enemy_lanes(hero)
        role = HERO_ROLES[game.role(hero)]["name"]
        text = f"{self.data.character_name(hero)} ({role}) {lane + 1}. şeride indi"
        self._say(text + (" — ezeli düşmanı bu şeritte: 2 kat hasar!" if bonus else "."),
                  N["gold"] if bonus else N["green"])
        self.selected = None
        self._render_buttons()
        self._refresh()

    def _collect(self, orb_id):
        orb = self.game.collect(orb_id)
        if orb:
            x, y = self._orb_pos(orb)
            self._effect("toplandi", px=x, py=y, value=orb["value"], dur=0.5)

    def _use_super(self, lane, col):
        game = self.game
        hero = game.grid.get((lane, col))
        if game.finished or hero is None or hero["power"] < 1:
            return
        for kind, info in game.use_super(lane, col):
            self._on_event(kind, info)
        self._say(f"{self.data.character_name(hero['id'])}: {HERO_ROLES[hero['role']]['super']}!",
                  ROLE_STYLE[hero["role"]][0])
        if game.finished:
            self._finish()
        self._refresh()

    def _undo(self):
        if self.game is None or self.game.finished:
            return
        hero = self.game.undo()                          # [VERİ YAPISI: STACK] POP
        if hero:
            self._say(f"Geri alındı: {self.data.character_name(hero)} (enerjinin yarısı iade edildi).", N["muted"])
        else:
            self._say("Geri alınacak yerleştirme yok.", N["faint"])
        self._render_buttons()
        self._refresh()

    def _say(self, text, color, seconds=3.0):
        self.message = (text, color, time.perf_counter() + seconds)

    def _finish(self):
        """Oyun bitti: skor hemen kaydedilir."""
        game = self.game
        self.running = False
        self.selected = None
        self.hover = None
        self.record = self.data.record_defense(game.level, game.won, game.score(), game.defeated)
        messages = {True: ("Şehir kurtuldu!", "success"), False: ("Şehir düştü. Bir daha dene!", "info")}
        self.app.toast(*messages[game.won])
        self._render_buttons()
        self._draw_dynamic()

    # =================================================================
    # OYUN DÖNGÜSÜ (~60 kare/sn)
    # =================================================================
    def _start_loop(self):
        if self._frame_job is None and self.winfo_exists() and not warmup.building(self.app):
            self._last = self._loop_start = time.perf_counter()
            self._was_visible = False
            self._frame_job = self.after(animation.FRAME_MS, self._frame)

    def _frame(self):
        self._frame_job = None
        now = time.perf_counter()
        if not self.winfo_viewable():
            if not self._was_visible and now - self._loop_start < 5:
                # Sayfa henüz ekrana yerleşmedi (yavaş bilgisayar): oyunu duraklatma, biraz bekle
                self._last = now
                self._frame_job = self.after(animation.FRAME_MS, self._frame)
                return
            self.on_hide()                               # Sayfa ya da oyun gizlendi: dur
            return
        self._was_visible = True
        dt = min(0.1, now - self._last)                  # Bilgisayar takılırsa oyun ışınlanmasın, yavaşlasın
        self._last = now
        game = self.game
        if self.running:
            if not game.finished:
                for kind, info in game.update(dt):
                    self._on_event(kind, info)
            if game.finished:
                self._finish()                           # running=False olur: bir kez çağrılır
        self.effects = [e for e in self.effects if game.time - e["t0"] < e["dur"]]
        if self.portraits.arrived():
            self.strips.clear()                          # Kadroda yer tutucu varsa gerçek portreyle yenilensin
        if now - self._side_drawn > .2 or not self.running:
            self._side_drawn = now
            self._render_side()                          # Sağ sütun ~5 kez/sn (değişmediyse dokunulmaz)
        self._draw_dynamic(moving=self.running and Painter.available)
        if (self.running or self.portraits.waiting) and self._frame_job is None:
            self._frame_job = self.after(animation.wait(now), self._frame)

    def _refresh(self):
        """Bir şey değişti: oyun akıyorsa sıradaki kare gösterir, duruyorsa hemen çizilir."""
        if not (self.running and self._frame_job):
            self._draw_dynamic()

    def _effect(self, kind, dur, **info):
        if len(self.effects) < 220:                      # Çok kalabalık anlarda tuval yorulmasın
            self.effects.append({"kind": kind, "t0": self.game.time, "dur": dur, **info})

    def _on_event(self, kind, info):
        """Oyun mantığından gelen olaylar → efektler ve mesajlar."""
        game, name = self.game, self.game.unit_name
        if kind == "vurus":
            self._effect("kivilcim", dur=0.2, lane=info["lane"], x=info["x"] + 0.4, bonus=info["bonus"],
                         color=ROLE_STYLE.get(info.get("role"), (N["text"],))[0])
            self._effect("sayi", dur=0.75, lane=info["lane"], x=info["x"] + 0.4, bonus=info["bonus"],
                         text=(f"×2  -{info['damage']}" if info["bonus"] else f"-{info['damage']}"),
                         jitter=self._fx.uniform(-0.18, 0.18))
        elif kind == "yendi":
            color = KIND_STYLE[info["kind"]][0]
            parts = [(self._fx.uniform(0, 2 * math.pi), self._fx.uniform(1.2, 3.2),
                      self._fx.choice((color, color, "#FFFFFF", N["gold"]))) for _ in range(14 if info["boss"] else 9)]
            self._effect("patlama", dur=0.65, lane=info["lane"], x=info["x"] + 0.4, parts=parts, color=color,
                         big=info["boss"])
            if info["boss"]:
                self._say(f"Lider yenildi: {name(info)}! +{BOUNTY * 3} enerjilik küre bıraktı.", N["gold"])
        elif kind == "dalga":
            boss = next((e for e in game.wave_queue if e["wave"] == info and e.get("boss")), None)
            self._effect("dalga", dur=2.4, wave=info,
                         sub=f"Dalganın lideri: {name(boss['villain'])}" if boss else "")
        elif kind == "geldi":
            if info.get("boss"):
                self._say(f"LİDER GELDİ: {name(info)} · {info['lane'] + 1}. şerit!", N["red"])
        elif kind == "sehir":
            self._effect("sehir", dur=0.6, lane=info["lane"])
            self._shake_until = game.time + 0.35
            self._say(f"{name(info)} şehre ulaştı! −1 can", N["red"])
        elif kind == "yenildi":
            parts = [(self._fx.uniform(0, 2 * math.pi), self._fx.uniform(0.8, 2.0), "#8A8A96") for _ in range(8)]
            self._effect("patlama", dur=0.6, lane=info["lane"], x=info["col"] + 0.5, parts=parts, color="#8A8A96",
                         big=False)
            self._say(f"{name(info)} yenildi; {RECHARGE:.0f} sn sonra yeniden yerleştirilebilir.", N["red"])
        elif kind == "alan":
            self._effect("alan", dur=0.35, lane=info["lane"], col=info["col"], reach=info["reach"])
        elif kind == "sifa":
            self._effect("sifa", dur=0.8, lane=info["lane"], x=info["x"] + 0.4)
        elif kind == "cagir":
            self._effect("duman", dur=0.7, lane=info["lane"], x=min(SPAWN_X, info["x"] + 1.2))
            self._say(f"{name(info['id'])} yardakçılarını çağırdı!", KIND_STYLE["lider"][0])
        elif kind == "sicra":
            self._effect("toz", dur=0.4, lane=info["lane"], x=info["jump"][0] + 0.4)
        elif kind == "super":
            self._effect("super", dur=0.9, role=info["role"], lane=info["lane"], col=info["col"],
                         seed=self._fx.random())
        elif kind == "kure" and info["source"] == "kahraman":
            self._effect("halka", dur=0.4, lane=info["row"], x=info["x"], color=ORB_GOLD)

    # =================================================================
    # FARE
    # =================================================================
    def _target_at(self, x, y):
        """(x, y) noktasında ne var? Öncelik: kart > küre > süper gücü hazır kahraman > kötü > kahraman > kare."""
        lay, game = self.layout, self.game
        if not lay or game is None or game.finished:
            return None
        if y >= lay["hand_top"]:
            index = int((x - lay["hand_x"]) // lay["card_w"])
            if 0 <= index < len(game.roster) and x >= lay["hand_x"]:
                return ("kart", game.roster[index])
            return None
        for orb in reversed(game.orbs):                  # En son düşen en üsttedir
            ox, oy = self._orb_pos(orb)
            if (x - ox) ** 2 + (y - oy) ** 2 <= (lay["orb_r"] * 1.6) ** 2:
                return ("kure", orb["id"])
        if not (lay["field_top"] <= y < lay["field_bottom"]):
            return None
        lane = int((y - lay["field_top"]) // lay["lane_h"])
        if not 0 <= lane < LANES:
            return None
        if lay["grid_x"] <= x < self._px(COLS):
            col = int((x - lay["grid_x"]) // lay["cw"])
            hero = game.grid.get((lane, col))
            if hero is not None and hero["power"] >= 1:
                return ("birim", lane, col)
        r = lay["d"] * 0.5
        for unit in game.lanes[lane]:                    # [VERİ YAPISI: QUEUE] şeridin kötüleri
            if unit["x"] <= SPAWN_X + 0.05 and abs(x - self._px(unit["x"] + 0.4)) <= r:
                return ("kotu", unit["uid"])
        if lay["grid_x"] <= x < self._px(COLS):
            col = int((x - lay["grid_x"]) // lay["cw"])
            if (lane, col) in game.grid and not self.selected:
                return ("birim", lane, col)
            return ("kare", lane, col)
        return None

    def _on_motion(self, event):
        target = self._target_at(event.x, event.y)
        if target != self.hover:                          # Yalnızca değişince
            self._set_hover(target)

    def _set_hover(self, target):
        self.hover = target
        clickable = target is not None and (target[0] in ("kart", "kure") or
                                            (target[0] == "birim" and self._super_ready(target)) or
                                            (target[0] == "kare" and self.selected))
        cursor = "hand2" if clickable else ""
        if cursor != self._cursor:
            self._cursor = cursor
            self.canvas.configure(cursor=cursor)
        self._refresh()

    def _super_ready(self, target):
        hero = self.game.grid.get((target[1], target[2])) if self.game else None
        return hero is not None and hero["power"] >= 1

    def _on_click(self, event):
        target = self._target_at(event.x, event.y)
        game = self.game
        if target is None:
            return
        if target[0] == "kart":
            self._card_clicked(target[1])
            return
        if not self.running:
            self._say("Oyun duraklatıldı: devam etmek için üstteki 'Devam'a tıkla.", N["muted"])
            self._refresh()
            return
        if target[0] == "kure":
            self._collect(target[1])
        elif target[0] == "birim":
            if self._super_ready(target):
                self._use_super(target[1], target[2])
            else:
                hero = game.grid[(target[1], target[2])]
                self._say(f"{self.data.character_name(hero['id'])}: süper güç %{hero['power'] * 100:.0f} — halka "
                          "dolunca tıkla. Kartına tıklarsan güçlenir.", N["muted"])
        elif target[0] == "kotu":
            self._say("Kötülere kahramanlar saldırır: önlerine kahraman yerleştir.", N["muted"])
        elif self.selected:
            self._place(target[1], target[2])
        else:
            self._say("Önce alttaki kadrodan bir kahraman seç.", N["muted"])
        self._refresh()

    # =================================================================
    # ÜST SATIR VE RADAR
    # =================================================================
    def _render_buttons(self):
        game = self.game
        playing = game is not None and not game.finished and self.view == "board"
        self.bar.show([("sec", "Zorluk", self.level_seg), ("komut", "Yeni oyun", self.new_game),
                       ("komut", "Geri al", self._undo, playing and not game.placements.is_empty()),
                       ("komut", "Duraklat" if self.running else "Devam", self.toggle_pause, playing),
                       ("komut", "Oyuna dön" if self.view == "rules" else "Nasıl oynanır?", self._toggle_rules)])

    def _render_side(self):
        """Radar: dalga sırasının başı ve şerit kuyrukları. Yalnızca içerik değişince çizilir."""
        game, radar, s = self.game, self.radar, ui_scale(self)
        w, h = radar.winfo_width() - int(6 * s), radar.winfo_height()
        if w < 60 or h < 60:
            return
        upcoming = game.upcoming(UPCOMING_ROWS)                                   # [VERİ YAPISI: QUEUE] baştan
        lanes = [[unit["id"] for unit in game.lanes[lane]] for lane in range(LANES)]   # [VERİ YAPISI: QUEUE]
        signature = ([(e["villain"], e["lane"], int(max(0, e["time"] - game.time))) for e in upcoming], lanes,
                     tuple(game.roster), len(self.portraits.ready))
        if signature == self._panel_signature:
            return
        self._panel_signature = signature
        radar.delete("all")
        name, title, small = game.unit_name, canvas_font(self, 15, family="title"), canvas_font(self, 11)
        radar.create_text(0, 12 * s, anchor="w", text="SIRADAKİLER · QUEUE", fill=NEON["mavi"], font=title)
        lanes_h = (LANES * 27 + 34) * s
        step = min(58 * s, (h - lanes_h - 34 * s) / UPCOMING_ROWS)
        d = int(min(46 * s, step - 6 * s))
        radar.create_line(d / 2, 32 * s, d / 2, 30 * s + step * max(1, len(upcoming)), fill=C["border"], width=max(1, int(2 * s)))
        if not upcoming:
            radar.create_text(0, 46 * s, anchor="w", text="Dalga sırası boş.", fill=C["faint"], font=small)
        for index, entry in enumerate(upcoming):
            y, boss, villain = 30 * s + step * (index + .5), entry.get("boss"), entry["villain"]
            rivals = [hero for hero in game.roster if game.is_enemy(hero, villain)]
            size = d if index == 0 else int(d * .84)
            ring = NEON["sari"] if boss else VILLAIN_RING
            photo = self._radar_photo(villain, size, ring)
            if photo is not None:
                radar.create_image(d / 2, y, image=photo)
            else:
                radar.create_oval(d / 2 - size / 2, y - size / 2, d / 2 + size / 2, y + size / 2, fill=C["card"], outline=ring, width=2)
            x = d + 10 * s
            radar.create_text(x, y - 9 * s, anchor="w", text=truncate(name(villain), 17), fill=NEON["sari"] if boss else C["text"],
                              font=canvas_font(self, 13, "bold"))
            info = f"{entry['lane'] + 1}. şerit · {'LİDER' if boss else VILLAIN_KINDS[game.kind(villain)]['name']}"
            if rivals:
                info = f"{entry['lane'] + 1}. şerit · düşmanı {truncate(name(rivals[0]), 9)}"
            radar.create_text(x, y + 8 * s, anchor="w", text=info, fill=NEON["yesil"] if rivals else C["muted"], font=small)
            radar.create_text(w, y - 9 * s, anchor="e", text=f"{max(0, entry['time'] - game.time):.0f} sn", fill=C["faint"], font=small)
        top = h - lanes_h
        radar.create_text(0, top + 12 * s, anchor="w", text="ŞERİTLER · QUEUE", fill=NEON["mavi"], font=title)
        radar.create_text(w, top + 12 * s, anchor="e", text="baştaki önde", fill=C["faint"], font=small)
        size = int(22 * s)
        for lane, ids in enumerate(lanes):
            y = top + (42 + lane * 27) * s
            radar.create_text(0, y, anchor="w", text=str(lane + 1), fill=NEON["sari"], font=title)
            radar.create_line(20 * s, y + 12 * s, w, y + 12 * s, fill=C["border"])
            if not ids:
                radar.create_text(24 * s, y, anchor="w", text="boş", fill=C["faint"], font=small)
            for i, villain in enumerate(ids[:6]):
                photo = self._radar_photo(villain, size, VILLAIN_RING) if villain != HENCHMAN else None
                x = 34 * s + i * 27 * s
                if photo is not None:
                    radar.create_image(x, y, image=photo)
                else:
                    radar.create_oval(x - size / 2, y - size / 2, x + size / 2, y + size / 2, fill=C["card"], outline=VILLAIN_RING)
            if len(ids) > 6:
                radar.create_text(w, y, anchor="e", text=f"+{len(ids) - 6}", fill=C["muted"], font=small)

    def _radar_photo(self, char_id, d, ring):
        look = self._portrait(char_id, d, ring)
        return stock_photo(self.radar, look) if look is not None else None

    def _render_rules_score(self):
        stats = self.data.defense_stats()
        best = "  ·  ".join(f"{LEVELS[level][0]} {score or '–'}" for level, score in stats["best"].items())
        self.manual.set_tail(f"{stats['played']} oyun  ·  {stats['won']} zafer  ·  {stats['defeated']} kötü yenildi\nEn yüksek skor:  {best}")

    # =================================================================
    # TUVAL: ölçüler, sabit zemin
    # =================================================================
    def _on_resize(self, event):
        self._compute_layout(event.width, event.height)
        if self.game is not None:
            self._queue_portraits()
        self._redraw()

    def _compute_layout(self, w, h):
        s = ui_scale(self)
        hud_h, hand_h = int(50 * s), int(100 * s)            # Durum çubuğu iki satır: değerler + bilgi yazısı
        field_top, field_bottom = hud_h + int(4 * s), h - hand_h - int(6 * s)
        city_w = int(44 * s)
        cw = (w - city_w - 4 * s) / (COLS + 0.9)          # Sağda geçitler için ~1 karelik yer
        lane_h = (field_bottom - field_top) / LANES
        roster = len(self.game.roster) if self.game else 8
        card_w = min(92 * s, (w - 8 * s) / max(1, roster))
        d = int(max(16, min(cw, lane_h) * 0.74))
        self.layout = {"w": w, "h": h, "s": s, "hud_h": hud_h, "field_top": field_top,
                       "field_bottom": field_bottom, "lane_h": lane_h, "grid_x": city_w, "cw": cw, "d": d,
                       "boss_d": int(d * 1.25), "orb_r": max(7, d * 0.24), "hand_top": h - hand_h,
                       "card_w": card_w, "hand_x": (w - card_w * roster) / 2,
                       "hand_d": int(min(42 * s, card_w * 0.48))}
        self.fonts = {"hud": canvas_font(self, 12, "bold"), "info": canvas_font(self, 10),
                      "small": canvas_font(self, 8, "bold"), "badge": canvas_font(self, max(6, d / s / 6.5), "bold"),
                      "dmg": canvas_font(self, 10, "bold"), "dmg_big": canvas_font(self, 13, "bold"),
                      "card": canvas_font(self, 9, "bold"), "cost": canvas_font(self, 10, "bold"),
                      "banner": canvas_font(self, 30, family="title"), "sub": canvas_font(self, 12, "bold"),
                      "super": canvas_font(self, 14, family="title"), "title": canvas_font(self, 26, family="title"),
                      "orb": canvas_font(self, max(6, d / s / 6), "bold"), "lane": canvas_font(self, 9, "bold"),
                      "pause": canvas_font(self, 20, family="title"), "body": canvas_font(self, 11, "bold")}

    def _px(self, x):
        return self.layout["grid_x"] + x * self.layout["cw"]

    def _lane_y(self, lane):
        lay = self.layout
        return lay["field_top"] + (lane + 0.5) * lay["lane_h"]

    def _redraw(self):
        """Sabit zemin (şehir, kareler, geçitler), sonra o anki kare."""
        if not self.layout or self.game is None or self.layout["w"] < 80:
            return
        lay = self.layout
        s, w = lay["s"], lay["w"]
        self.strips.clear()
        self.ground = Image.new("RGB", (w, lay["h"]), N["panel"])
        canvas = Slate(self.ground)
        top, bottom = lay["field_top"], lay["field_bottom"]
        # Kareler (satranç tahtası) ve şerit numaraları
        for lane in range(LANES):
            y0 = top + lane * lay["lane_h"]
            for col in range(COLS):
                canvas.create_rectangle(self._px(col), y0, self._px(col + 1), y0 + lay["lane_h"], fill=GROUND[(lane + col) % 2])
            canvas.create_line(lay["grid_x"], y0, self._px(COLS), y0, fill="#121C33")
            canvas.create_text(self._px(0) + 4 * s, y0 + 3 * s, text=f"{lane + 1}", fill=N["faint"], anchor="nw",
                               font=self.fonts["lane"])
        # Kötülerin geçitleri (sağ kenar): koyu kırmızı sis + her şeritte bir geçit
        x_gate = self._px(COLS)
        for band in range(6):
            canvas.create_rectangle(x_gate + band * (w - x_gate) / 6, top, w, bottom, fill=_mix("#17233F", "#6A1A1C", (band + 1) / 6))
        for lane in range(LANES):
            cx, cy = self._px(COLS + 0.45), self._lane_y(lane)
            rx, ry = lay["cw"] * 0.26, lay["lane_h"] * 0.36
            canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, fill="#12060A", outline="#C0301F", width=2)
        # Şehir (sol kenar): her şeridin ucunda ışıkları yanan bir bina, önünde altın bir sur
        rng = random.Random(7)                        # Her çizimde aynı binalar
        for lane in range(LANES):
            y0, y1 = top + lane * lay["lane_h"], top + (lane + 1) * lay["lane_h"]
            x = 2 * s
            while x < lay["grid_x"] - 8 * s:
                bw = rng.uniform(9, 15) * s
                bh = rng.uniform(0.45, 0.92) * (y1 - y0)
                x1 = min(x + bw, lay["grid_x"] - 6 * s)
                canvas.create_rectangle(x, y1 - bh, x1, y1 - 1, fill=rng.choice(("#101A30", "#0D1528", "#141F38")))
                wy = y1 - bh + 4 * s
                while wy < y1 - 6 * s:
                    for wx in (x + 2.5 * s, x1 - 5 * s):
                        if wx + 2.5 * s <= x1 and rng.random() < 0.55:
                            canvas.create_rectangle(wx, wy, wx + 2.5 * s, wy + 3 * s, fill=rng.choice(("#FFB840", "#8C6A2C", "#6B5420")))
                    wy += 7 * s
                x = x1 + 1.5 * s
        canvas.create_rectangle(lay["grid_x"] - 5 * s, top, lay["grid_x"] - 1 * s, bottom, fill=N["gold"])
        for lane in range(LANES + 1):
            y = top + lane * lay["lane_h"]
            canvas.create_rectangle(lay["grid_x"] - 7 * s, y - 3 * s, lay["grid_x"] + 1 * s, y + 3 * s,
                                    fill="#C99332")
        self.film = self.ground.copy()
        self._draw_dynamic()

    # =================================================================
    # PORTRELER
    # =================================================================
    def _portrait(self, char_id, d, ring, dim=False):
        """Portre (PIL); daha hazır değilse None: arka planda hazırlanır, gelince ekran kendiliğinden yenilenir."""
        look = self.portraits.get(char_id, d, ring, max(2, d // 16) if ring else 0, dim)
        if look is None and self.portraits.waiting:
            self._start_loop()                           # Döngü duruyorsa (duraklatıldı) geleni göstermek için başlat
        return look

    def _queue_portraits(self):
        """Yeni oyunda gerekecek portreleri baştan sıraya koy (kadro + gelecek kötüler)."""
        if not self.layout:
            return
        d, hand_d, order = self.layout["d"], self.layout["hand_d"], self.portraits.order
        for dim in (False, True):                        # Kart (normal + soluk), sahadaki hali ve yerleştirme önizlemesi
            for hero in self.game.roster:
                order(hero, hand_d, None, 0, dim)
                order(hero, d, HERO_RING, max(2, d // 16), dim)
        for entry in self.game.upcoming(len(self.game.wave_queue)):
            size = self.layout["boss_d"] if entry.get("boss") else d
            order(entry["villain"], size, VILLAIN_RING, max(2, size // 16), False)

    def _draw_avatar(self, char_id, x, y, d, ring, dim=False):
        look = self._portrait(char_id, d, ring, dim)
        if look is not None:
            self.slate.create_image(x, y, look)
        else:                                            # Yer tutucu: halkalı daire + baş harfler
            r = d / 2
            self.slate.create_oval(x - r, y - r, x + r, y + r, fill=N["card_hover"], outline=ring or N["border"], width=2)
            self.slate.create_text(x, y, text=initials(self.data.character_name(char_id)), fill=N["muted"],
                                   font=canvas_font(self, max(7, int(d / self.layout["s"] / 3)), "bold"))

    # =================================================================
    # TUVAL: hareketli katman (her kare)
    # =================================================================
    def _hp_bar(self, x, y, width, ratio, color):
        canvas, s = self.slate, self.layout["s"]
        h = max(3, int(4 * s))
        canvas.create_rectangle(x - width / 2 - 1, y - 1, x + width / 2 + 1, y + h + 1, fill="#0C1220")
        canvas.create_rectangle(x - width / 2, y, x - width / 2 + width * max(0, min(1, ratio)), y + h,
                                fill=color)

    def _shadow(self, x, y, d):
        self.slate.create_oval(x - d * 0.38, y - d * 0.08, x + d * 0.38, y + d * 0.08, fill="#0C1220")

    def _orb_pos(self, orb):
        """Kürenin ekrandaki yeri: gökten düşen küre ilk 0,8 sn'de yukarıdan iner, diğerleri sekerek çıkar."""
        lay, game = self.layout, self.game
        x = self._px(orb["x"])
        y = lay["field_top"] + (orb["row"] + 0.5) * lay["lane_h"]
        age = game.time - orb["born"]
        if orb["source"] == "gok" and age < 0.8:
            y = lay["field_top"] - lay["orb_r"] + (y - lay["field_top"] + lay["orb_r"]) * _ease_out(age / 0.8)
        elif orb["source"] != "gok" and age < 0.5:
            y -= math.sin(age / 0.5 * math.pi) * lay["lane_h"] * 0.45
            x += lay["cw"] * 0.3 * (age / 0.5)
        elif orb["source"] != "gok":
            x += lay["cw"] * 0.3
        return x, y

    def _draw_dynamic(self, moving=False):
        """O anki kareyi çizip gösterir. moving: kare doğrudan pencereye basılır (sıradaki ~16 ms sonra gelecek)."""
        if not self.layout or self.game is None or self.ground is None:
            return
        if moving:                                       # (her karede yeni bir resim açmaktan hızlı)
            picture = self.film
            picture.paste(self.ground)
        else:
            picture = self.ground.copy()
        game, lay = self.game, self.layout
        s, d, t = lay["s"], lay["d"], game.time
        shake = t < self._shake_until and self.running   # Şehir vuruldu: kısa sarsıntı
        canvas = self.slate = Slate(picture, (round(self._fx.uniform(-3, 3) * s), round(self._fx.uniform(-2, 2) * s)) if shake else (0, 0))

        self._draw_hud()                                 # (altta: ilk şeritteki liderin can çubuğu üstüne taşabilir)
        # Geçitlerin nabzı
        for lane in range(LANES):
            cx, cy = self._px(COLS + 0.45), self._lane_y(lane)
            pulse = 1 + 0.08 * math.sin(t * 4 + lane)
            rx, ry = lay["cw"] * 0.3 * pulse, lay["lane_h"] * 0.4 * pulse
            canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, outline=_mix("#C0301F", N["red"], .5 + .5 * math.sin(t * 3 + lane)), width=2)
        # Seçili kahramanın ezeli düşmanlarının şeritleri (altın çerçeve) — [VERİ YAPISI: GRAPH]
        if self.selected:
            for lane in game.enemy_lanes(self.selected):
                y0 = lay["field_top"] + lane * lay["lane_h"]
                canvas.create_rectangle(lay["grid_x"], y0 + 1, self._px(COLS), y0 + lay["lane_h"] - 1,
                                        outline=N["gold"], width=2)
        # Fare bir karenin üstünde ve kahraman seçiliyse: yerleştirme önizlemesi
        if self.hover and self.hover[0] == "kare" and self.selected:
            _kind, lane, col = self.hover
            ok, _reason = game.can_place(self.selected, lane, col)
            y0 = lay["field_top"] + lane * lay["lane_h"]
            canvas.create_rectangle(self._px(col) + 2, y0 + 2, self._px(col + 1) - 2, y0 + lay["lane_h"] - 2,
                                    outline=N["green"] if ok else N["red"], width=2, dash=(6, 3))
            if ok:
                self._draw_avatar(self.selected, self._px(col + 0.5), self._lane_y(lane) - 3 * s, d, HERO_RING,
                                  dim=True)

        self._draw_heroes(t)
        self._draw_villains(t)
        self._draw_shots()
        self._draw_effects(t, layer="field")
        self._draw_orbs(t)
        self._draw_hand()
        self._draw_effects(t, layer="top")
        self._draw_overlay()
        (self.painter if moving else self.floor).show(picture)
        if self.painted and not moving:
            self.floor.repaint()
        self.painted = moving

    def _strip(self, name, signature, top, bottom, color, draw):
        """Durum çubuğu ve kadro: içeriği (signature) değişince çizilir, sonraki karelerde hazır resmi yapıştırılır."""
        frame, kept = self.slate, self.strips.get(name)
        if kept is None or kept[0] != signature:
            self.slate = Slate(Image.new("RGB", (self.layout["w"], bottom - top), color), (0, -top))
            draw()
            kept, self.slate = (signature, self.slate.picture), frame
            if not self.portraits.waiting:
                self.strips[name] = kept                 # (eksik portre varken saklanmaz)
        frame.picture.paste(kept[1], (0, top))

    def _draw_heroes(self, t):
        canvas, game, lay = self.slate, self.game, self.layout
        s, d = lay["s"], lay["d"]
        for (lane, col), hero in game.grid.items():      # [VERİ YAPISI: DICTIONARY] (şerit, kare) -> kahraman
            color, letter = ROLE_STYLE[hero["role"]]
            x, y = self._px(col + 0.5), self._lane_y(lane) - 3 * s
            self._shadow(x, y + d * 0.5, d)
            y += math.sin(t * 2.6 + col * 1.3 + lane) * 1.5 * s          # Nefes alma
            drop = t - hero["placed"]
            if drop < 0.25:                                              # Yukarıdan iniş
                y -= (1 - drop / 0.25) ** 2 * lay["lane_h"] * 0.9
            act = (t - hero["acted"]) / 0.22
            if 0 <= act < 1:                                             # Saldırı hamlesi / geri tepme
                melee = hero["role"] in ("muhafiz", "dovuscu")
                x += math.sin(act * math.pi) * (10 if melee else -4) * s
                if hero["role"] == "buyucu":
                    r = d * (0.5 + act * 0.35)
                    canvas.create_oval(x - r, y - r, x + r, y + r, outline=_mix(color, GROUND[0], act), width=2)
            r = d / 2 + 3 * s
            if hero["power"] >= 1:                                       # Süper güç hazır: dönen parlak halka
                glow = 0.5 + 0.5 * math.sin(t * 6)
                canvas.create_oval(x - r - 3 * s, y - r - 3 * s, x + r + 3 * s, y + r + 3 * s,
                                   outline=_mix(N["gold"], "#FFFFFF", glow), width=3)
                canvas.create_arc(x - r - 3 * s, y - r - 3 * s, x + r + 3 * s, y + r + 3 * s,
                                  start=(t * 240) % 360, extent=70, outline="#FFFFFF", width=3)
            elif hero["power"] > 0.02:
                canvas.create_oval(x - r, y - r, x + r, y + r, outline="#3D5486", width=2)
                canvas.create_arc(x - r, y - r, x + r, y + r, start=90, extent=-359.9 * hero["power"],
                                  outline=N["gold"], width=2)
            self._draw_avatar(hero["id"], x, y, d, HERO_RING)
            if hero["shield"] > 0:                                       # Kalkan Duvarı
                rr = d / 2 + 6 * s
                canvas.create_oval(x - rr, y - rr, x + rr, y + rr, outline=SKY_BLUE, width=3, dash=(8, 4),
                                   dashoffset=int(t * 40) % 12)
            if t - hero["hit"] < 0.12:                                   # Vurulunca kırmızı parlama
                canvas.create_oval(x - d / 2, y - d / 2, x + d / 2, y + d / 2, outline="#FF5A5A", width=3)
            if t - hero["upgraded"] < 0.6:
                rr = d / 2 + (t - hero["upgraded"]) * 30 * s
                canvas.create_oval(x - rr, y - rr, x + rr, y + rr, outline=N["green"], width=2)
            canvas.create_image(x + d * 0.36, y + d * 0.34, _badge(max(5, d * 0.17), color, letter, self.fonts["badge"]))
            if hero["level"] > 1:
                canvas.create_text(x - d * 0.42, y - d * 0.42, text="▲" * (hero["level"] - 1), fill=N["green"],
                                   font=self.fonts["small"])
            if hero["power"] >= 1 and not game.finished:
                canvas.create_text(x, y - d / 2 - 9 * s, text="SÜPER!", fill=N["gold"], font=self.fonts["small"])
            self._hp_bar(x, y + d / 2 + 3 * s, d * 0.9, hero["hp"] / hero["max_hp"], N["green"])

    def _draw_henchman(self, x, y, d, color):
        """Yardakçı: portresi olmayan isimsiz birim — kapüşonlu basit bir siluet (yer tutucu çizim)."""
        canvas, r = self.slate, d * 0.42
        canvas.create_polygon(x - r * 0.85, y + r * 1.05, x + r * 0.85, y + r * 1.05, x + r * 0.55, y + r * 0.05,
                              x - r * 0.55, y + r * 0.05, fill="#24365F", outline=color, width=1)
        canvas.create_oval(x - r * 0.6, y - r * 0.95, x + r * 0.6, y + r * 0.3, fill="#2E4474", outline=color,
                           width=1)
        for side in (-1, 1):
            canvas.create_rectangle(x + side * r * 0.12, y - r * 0.38, x + side * r * 0.38, y - r * 0.24,
                                    fill="#FF4D4D")

    def _draw_villains(self, t):
        canvas, game, lay = self.slate, self.game, self.layout
        s = lay["s"]
        for lane in range(LANES):
            waiting = 0
            for index, unit in enumerate(game.lanes[lane]):   # [VERİ YAPISI: QUEUE] baştan sona
                if unit["x"] > SPAWN_X + 0.05:           # Şeride girdi ama öndekiler yüzünden geçitte bekliyor
                    waiting += 1
                    continue
                d = lay["boss_d"] if unit["boss"] else (int(lay["d"] * 0.8) if unit["id"] == HENCHMAN else lay["d"])
                color, letter = KIND_STYLE[unit["kind"]]
                ux = unit["x"]
                lift = 0.0
                if unit["jump"] and t - unit["jump"][1] < 0.55:          # Uçan: kavisli atlayış
                    p = (t - unit["jump"][1]) / 0.55
                    ux = unit["jump"][0] + (unit["x"] - unit["jump"][0]) * p
                    lift = math.sin(p * math.pi) * lay["lane_h"] * 0.8
                x = self._px(ux + 0.4)
                y = self._lane_y(lane) - 3 * s
                self._shadow(x, y + d * 0.5, d * (1 - lift / (lay["lane_h"] * 2)))
                y -= lift
                if unit["stun"] > 0:
                    pass
                elif unit["target"] is not None and not unit["ammo"]:             # Saldırıyor: vuruş hareketi
                    x -= abs(math.sin(t * 9 + unit["uid"])) * 4 * s
                elif lift == 0:                                                   # Yürüyor: sekme
                    step = 7 if unit["slow"] <= 0 else 3.5
                    y -= abs(math.sin(t * step * (0.6 + unit["speed"]) + unit["uid"])) * 3.5 * s
                act = (t - unit["acted"]) / 0.3
                if 0 <= act < 1 and unit["kind"] in ("buyucu", "lider", "nisanci"):  # Büyü/çağırma/atış parıltısı
                    r = d * (0.5 + 0.3 * act)
                    canvas.create_oval(x - r, y - r, x + r, y + r, outline=_mix(color, GROUND[0], act), width=2)
                if unit["id"] == HENCHMAN:
                    self._draw_henchman(x, y, d, color)
                else:
                    self._draw_avatar(unit["id"], x, y, d, VILLAIN_RING)
                if unit["slow"] > 0:                                     # Yavaşladı: buz mavisi halka
                    canvas.create_oval(x - d / 2 - 2, y - d / 2 - 2, x + d / 2 + 2, y + d / 2 + 2, outline=SKY_BLUE,
                                       width=2, dash=(3, 3))
                if t - unit["hit"] < 0.1:                                # Vurulunca beyaz parlama
                    canvas.create_oval(x - d / 2, y - d / 2, x + d / 2, y + d / 2, outline="#FFFFFF", width=3)
                if unit["stun"] > 0:                                     # Sersemledi: başında dönen yıldızlar
                    for k in range(3):
                        a = t * 6 + k * 2.094
                        sx, sy = x + math.cos(a) * d * 0.35, y - d * 0.55 + math.sin(a) * d * 0.1
                        canvas.create_oval(sx - 2.5 * s, sy - 2.5 * s, sx + 2.5 * s, sy + 2.5 * s, fill=N["gold"])
                if unit["id"] != HENCHMAN:
                    canvas.create_image(x - d * 0.36, y + d * 0.34, _badge(max(5, d * 0.17), color, letter, self.fonts["badge"]))
                bar_y = y - d / 2 - 7 * s
                if unit["boss"]:                                         # Lider: başında taç
                    cy = y - d / 2 + 4 * s
                    w2 = d * 0.28
                    canvas.create_polygon(x - w2, cy, x - w2, cy - 9 * s, x - w2 / 2, cy - 4 * s, x, cy - 11 * s,
                                          x + w2 / 2, cy - 4 * s, x + w2, cy - 9 * s, x + w2, cy, fill=N["gold"],
                                          outline="#7A5A12")
                    bar_y = cy - 16 * s
                self._hp_bar(x, bar_y, d * 0.9, unit["hp"] / unit["max_hp"],
                             "#FF7A1A" if unit["boss"] else N["red"])
                if index == 0:                                           # Kuyruğun başı: küçük altın ok
                    ty = bar_y - 3 * s
                    canvas.create_polygon(x - 4 * s, ty - 6 * s, x + 4 * s, ty - 6 * s, x, ty, fill=N["gold"])
            if waiting:                                  # Geçitte bekleyenler: "+2"
                canvas.create_text(self._px(COLS + 0.45), self._lane_y(lane), text=f"+{waiting}", fill="#FFB3BD", font=self.fonts["body"])

    def _draw_shots(self):
        canvas, game, lay = self.slate, self.game, self.layout
        s, cw = lay["s"], lay["cw"]
        for shot in game.shots:
            y = self._lane_y(shot["lane"]) - 3 * s
            x = self._px(shot["x"])
            if shot["team"] == "kahraman":
                color = ROLE_STYLE[shot["role"]][0]
                canvas.create_line(x - cw * 0.45, y, x, y, fill=_mix(color, GROUND[0], 0.55), width=max(2, 4 * s),
                                   round_ends=True)
                r = 4.5 * s
                canvas.create_oval(x - r, y - r, x + r, y + r, fill="#FFFFFF", outline=color, width=2)
            else:
                color = KIND_STYLE[shot["kind"]][0]
                canvas.create_line(x, y, x + cw * 0.35, y, fill=_mix(color, GROUND[0], 0.5), width=max(2, 3 * s))
                r = 5 * s
                canvas.create_polygon(x - r, y, x, y - r * 0.7, x + r, y, x, y + r * 0.7, fill=color,
                                      outline="#FFFFFF")

    def _draw_orbs(self, t):
        canvas, game, lay = self.slate, self.game, self.layout
        for orb in game.orbs:
            left = ORB_LIFE - (t - orb["born"])
            if left < 2.5 and int(left * 7) % 2 == 0:    # Sönmek üzere: yanıp söner
                continue
            x, y = self._orb_pos(orb)
            hovered = self.hover == ("kure", orb["id"])
            r = lay["orb_r"] * (1 + 0.08 * math.sin(t * 5 + orb["id"])) * (1.15 if hovered else 1)
            canvas.create_oval(x - r * 1.5, y - r * 1.5, x + r * 1.5, y + r * 1.5, fill="#3A2E12")
            canvas.create_oval(x - r, y - r, x + r, y + r, fill=ORB_GOLD, outline=ORB_LIGHT if hovered else "#B8862B",
                               width=2)
            canvas.create_oval(x - r * 0.55, y - r * 0.6, x - r * 0.05, y - r * 0.15, fill=ORB_LIGHT)
            canvas.create_text(x, y + r * 0.2, text=str(orb["value"]), fill="#3A2A08", font=self.fonts["orb"])

    def _draw_effects(self, t, layer):
        """Efektler. layer="field": savaş alanındakiler; "top": kadronun ve durum çubuğunun da üstündekiler."""
        canvas, lay = self.slate, self.layout
        s, d, cw = lay["s"], lay["d"], lay["cw"]
        for e in self.effects:
            kind = e["kind"]
            p = (t - e["t0"]) / e["dur"]
            if p < 0 or p > 1:
                continue
            top_layer = kind in ("dalga", "toplandi")
            if top_layer != (layer == "top"):
                continue
            if kind == "kivilcim":                                       # Vuruş kıvılcımları
                x, y = self._px(e["x"]), self._lane_y(e["lane"]) - 3 * s
                color = N["gold"] if e["bonus"] else "#FFFFFF"
                for k in range(5):
                    a = k * 1.2566 + e["x"]
                    r0, r1 = d * 0.2 + p * d * 0.3, d * 0.3 + p * d * 0.55
                    canvas.create_line(x + math.cos(a) * r0, y + math.sin(a) * r0, x + math.cos(a) * r1,
                                       y + math.sin(a) * r1, fill=_mix(color, GROUND[0], p), width=2)
            elif kind == "sayi":                                         # Yükselen hasar sayısı
                x = self._px(e["x"] + e["jitter"])
                y = self._lane_y(e["lane"]) - d * 0.6 - _ease_out(p) * 26 * s
                color = N["gold"] if e["bonus"] else "#FFFFFF"
                canvas.create_text(x, y, text=e["text"], fill=_mix(color, GROUND[0], max(0, p - 0.5) * 2),
                                   font=self.fonts["dmg_big" if e["bonus"] else "dmg"])
            elif kind == "patlama":                                      # Yenilince parçacıklar + halka
                x, y = self._px(e["x"]), self._lane_y(e["lane"]) - 3 * s
                rr = d * (0.3 + p * (1.3 if e["big"] else 0.8))
                canvas.create_oval(x - rr, y - rr, x + rr, y + rr, outline=_mix(e["color"], GROUND[0], p), width=3)
                for angle, speed, color in e["parts"]:
                    dist = speed * d * 0.45 * _ease_out(p)
                    px, py = x + math.cos(angle) * dist, y + math.sin(angle) * dist + p * p * d * 0.6
                    r = max(1.5, 4 * s * (1 - p))
                    canvas.create_oval(px - r, py - r, px + r, py + r, fill=_mix(color, GROUND[0], p * 0.8))
            elif kind == "alan":                                         # Büyücü dalgası
                x0 = self._px(e["col"] + 1)
                y = self._lane_y(e["lane"])
                rx = cw * e["reach"] * _ease_out(p)
                ry = lay["lane_h"] * 0.42
                canvas.create_arc(x0 - rx, y - ry, x0 + rx, y + ry, start=-70, extent=140,
                                  outline=_mix(ROLE_STYLE["buyucu"][0], GROUND[0], p), width=4)
            elif kind == "sifa":                                         # Kötü büyücü iyileştiriyor
                x, y = self._px(e["x"]), self._lane_y(e["lane"])
                for k in range(4):
                    px = x + (k - 1.5) * d * 0.3
                    py = y - d * 0.2 - p * d * 0.8 - (k % 2) * d * 0.15
                    canvas.create_text(px, py, text="+", fill=_mix("#45C486", GROUND[0], p), font=self.fonts["dmg_big"])
            elif kind in ("duman", "toz"):                               # Çağırma dumanı / iniş tozu
                x, y = self._px(e["x"]), self._lane_y(e["lane"]) + d * 0.35
                base = "#8A8A96" if kind == "duman" else "#6B6B78"
                for k in range(5):
                    a = k * 1.2566
                    dist = d * (0.2 + 0.5 * _ease_out(p))
                    r = d * (0.12 + 0.1 * p)
                    px, py = x + math.cos(a) * dist, y + math.sin(a) * dist * 0.35 - (p * d * 0.3 if kind == "duman" else 0)
                    canvas.create_oval(px - r, py - r, px + r, py + r, fill=_mix(base, GROUND[0], p))
            elif kind == "halka":
                x, y = self._px(e["x"]), self._lane_y(e["lane"]) - 3 * s
                rr = d * (0.4 + 0.5 * p)
                canvas.create_oval(x - rr, y - rr, x + rr, y + rr, outline=_mix(e["color"], GROUND[0], p), width=2)
            elif kind == "guclendi":                                     # Güçlenme: yükselen yeşil oklar
                x, y = self._px(e["x"]), self._lane_y(e["lane"])
                for k in range(3):
                    py = y + d * 0.3 - _ease_out(p) * d * (0.9 + 0.2 * k)
                    canvas.create_text(x + (k - 1) * d * 0.35, py, text="▲", fill=_mix(N["green"], GROUND[0], p),
                                       font=self.fonts["dmg_big"])
            elif kind == "sehir":                                        # Şehir vuruldu: şerit kırmızı yanar
                y0 = lay["field_top"] + e["lane"] * lay["lane_h"]
                canvas.create_rectangle(0, y0, lay["grid_x"], y0 + lay["lane_h"], fill=_mix(N["red"], "#101A30", p))
            elif kind == "super":
                self._draw_super(e, p)
            elif kind == "dalga":                                        # Dalga afişi: sağdan gelir, sola çıkar
                w = lay["w"]
                if p < 0.18:
                    cx = w + 200 * s - (w / 2 + 200 * s) * _ease_out(p / 0.18)
                elif p > 0.85:
                    cx = w / 2 - (w / 2 + 200 * s) * ((p - 0.85) / 0.15) ** 2
                else:
                    cx = w / 2
                cy = (lay["field_top"] + lay["field_bottom"]) / 2
                canvas.create_rectangle(0, cy - 34 * s, w, cy + 34 * s, fill="#17130F", outline=N["maroon"], width=2)
                canvas.create_text(cx + 3 * s, cy - 6 * s + 3 * s, text=f"{e['wave']}. DALGA", fill="#000000",
                                   font=self.fonts["banner"])
                canvas.create_text(cx, cy - 6 * s, text=f"{e['wave']}. DALGA", fill=N["gold"],
                                   font=self.fonts["banner"])
                if e["sub"]:
                    canvas.create_text(cx, cy + 22 * s, text=e["sub"], fill="#FFB3BD", font=self.fonts["sub"])
            elif kind == "toplandi":                                     # Toplanan küre enerji sayacına uçar
                ax, ay = self._energy_anchor
                q = _ease_out(p) if p < 0.7 else 1
                x, y = e["px"] + (ax - e["px"]) * q, e["py"] + (ay - e["py"]) * q
                if p < 0.7:
                    r = lay["orb_r"] * (1 - 0.4 * q)
                    canvas.create_oval(x - r, y - r, x + r, y + r, fill=ORB_GOLD, outline=ORB_LIGHT, width=2)
                else:
                    canvas.create_text(ax + 18 * s, ay - (p - 0.7) * 40 * s, text=f"+{e['value']}", fill=ORB_LIGHT,
                                       font=self.fonts["dmg_big"], anchor="w")

    def _draw_super(self, e, p):
        """Süper güç efektleri: Nişancı ışını, Muhafız şok dalgası, Dövüşçü çarpı kesiği, Büyücü şimşekleri,
        Stratejist altın parıltısı. Üstünde gücün adı yükselir."""
        canvas, lay = self.slate, self.layout
        s, d, cw = lay["s"], lay["d"], lay["cw"]
        role, color = e["role"], ROLE_STYLE[e["role"]][0]
        x, y = self._px(e["col"] + 0.5), self._lane_y(e["lane"]) - 3 * s
        fade = _mix(color, GROUND[0], p)
        if role == "nisanci":
            h = lay["lane_h"] * 0.32 * (1 - p)
            canvas.create_rectangle(x, y - h, self._px(COLS), y + h, fill=fade)
            canvas.create_line(x, y, self._px(COLS), y, fill=_mix("#FFFFFF", GROUND[0], p), width=max(2, 4 * s * (1 - p)))
        elif role == "muhafiz":
            rr = d * 0.5 + cw * 2 * _ease_out(p)
            canvas.create_oval(x - rr, y - rr * 0.6, x + rr, y + rr * 0.6, outline=fade, width=5)
        elif role == "dovuscu":
            tx = x + cw * 1.2
            k = d * 0.6 * _ease_out(min(1, p * 2))
            for sign in (-1, 1):
                canvas.create_line(tx - k, y - k * sign, tx + k, y + k * sign, fill=_mix("#FFFFFF", color, p), width=4)
        elif role == "buyucu":
            rng = random.Random(int(e["seed"] * 1000) + int(p * 12))    # Titreyen şimşek
            for row in (e["lane"] - 1, e["lane"], e["lane"] + 1):
                if not 0 <= row < LANES:
                    continue
                yy = self._lane_y(row)
                pts = []
                for k in range(9):
                    pts += [x + k * cw * 0.55, yy + rng.uniform(-0.25, 0.25) * lay["lane_h"]]
                canvas.create_line(*pts, fill=_mix("#E9D8FF", GROUND[0], p), width=3)
                canvas.create_line(*pts, fill=fade, width=7)
        else:
            for k in range(10):
                a = k * 0.628 + p * 2
                rr = d * (0.4 + p * 1.2)
                px, py = x + math.cos(a) * rr, y + math.sin(a) * rr * 0.7 - p * d * 0.5
                canvas.create_text(px, py, text="✦", fill=_mix(N["gold"], GROUND[0], p), font=self.fonts["dmg"])
        # Gücün adı yükselir (tuvalin kenarına ve durum çubuğuna taşmasın)
        tx = min(max(x, lay["grid_x"] + 70 * s), lay["w"] - 70 * s)
        ty = max(lay["field_top"] + 12 * s, y - d * 0.8 - p * 24 * s)
        canvas.create_text(tx, ty, text=SUPER_BANNERS[role], fill=_mix(color, "#FFFFFF", 0.3),
                           font=self.fonts["super"])

    def _draw_hud(self):
        """Üst durum çubuğu."""
        game = self.game
        left = len(game.wave_queue) + sum(1 for lane in game.lanes for unit in lane if unit["id"] != HENCHMAN)
        info = self._info_line()
        self._strip("durum", (game.lives, game.energy, game.wave, left, game.score(), info), 0, self.layout["hud_h"], N["card"],
                    lambda: self._paint_hud(left, *info))

    def _paint_hud(self, left, info, color):
        """Kalpler, enerji, dalga, kalan, skor ve bilgi yazısı."""
        canvas, game, lay = self.slate, self.game, self.layout
        s, w = lay["s"], lay["w"]
        y = 16 * s
        x = 12 * s
        hs = 7.5 * s
        for index in range(START_LIVES):                 # Canlar: kalpler
            canvas.create_image(x, y, _heart(hs, index < game.lives))
            x += hs * 2.3
        x += 10 * s
        r = 7 * s                                        # Enerji: küre ve sayı
        canvas.create_oval(x - r + r, y - r, x + r + r, y + r, fill=ORB_GOLD, outline="#B8862B", width=2)
        canvas.create_oval(x + r * 0.5, y - r * 0.6, x + r * 0.95, y - r * 0.15, fill=ORB_LIGHT)
        self._energy_anchor = (x + r, y)
        item = canvas.create_text(x + 2 * r + 6 * s, y, text=str(game.energy), fill=N["gold"], anchor="w",
                                  font=self.fonts["hud"])
        x = canvas.bbox(item)[2] + 18 * s
        # Dalga ilerlemesi
        item = canvas.create_text(x, y, text=f"DALGA {max(1, game.wave)}/{game.total_waves}", fill=N["text"],
                                  anchor="w", font=self.fonts["hud"])
        x = canvas.bbox(item)[2] + 8 * s
        bar_w = 60 * s
        done = 1 - left / max(1, game.total_villains)   # Yenilen ya da şehre ulaşan kötülerin oranı
        canvas.create_rectangle(x, y - 3 * s, x + bar_w, y + 3 * s, fill="#3D5486")
        canvas.create_rectangle(x, y - 3 * s, x + bar_w * max(0, min(1, done)), y + 3 * s, fill=N["red"])
        canvas.create_text(w - 12 * s, y, text=f"SKOR {game.score()}", fill=N["green"], anchor="e",
                           font=self.fonts["hud"])
        if info:                                         # İkinci satır
            room = max(10, int((w - 20 * s) / (5.6 * s)))
            canvas.create_text(12 * s, 38 * s, text=truncate(info, room), fill=color, anchor="w",
                               font=self.fonts["info"])

    def _info_line(self):
        """Durum çubuğunun ikinci satırı: fare neyin üstündeyse onun bilgisi, yoksa son mesaj / ipucu."""
        game, hover, now = self.game, self.hover, time.perf_counter()
        name = self.data.character_name
        if hover and hover[0] == "kart":
            hero = hover[1]
            spec = HERO_ROLES[game.role(hero)]
            unit = game.hero_unit(hero)
            if unit:
                price = game.upgrade_cost(hero)
                more = f"tıkla: güçlendir ({price} enerji)" if price else f"en yüksek seviye (Sv.{MAX_LEVEL})"
                info = f"{name(hero)} · Sv.{unit['level']} · hasar {unit['damage']} · can {unit['hp']:.0f}/{unit['max_hp']} · {more}"
                return info, N["green"]
            stats = game.stats[hero]
            rivals = sorted(game.enemy_lanes(hero))
            info = (f"{name(hero)} · {upper(spec['name'])}: {spec['desc']} · hasar "
                    f"{round(stats['damage'] * spec['damage'])} · Süper: {spec['super']}")
            if rivals:
                return info + f" · ×2 şerit: {', '.join(str(lane + 1) for lane in rivals)}", N["gold"]
            return info, N["muted"]
        if hover and hover[0] == "kotu":
            for lane in game.lanes:
                for unit in lane:
                    if unit["uid"] == hover[1]:
                        spec = HENCHMAN_INFO if unit["id"] == HENCHMAN else VILLAIN_KINDS[unit["kind"]]
                        lead = " · LİDER (BOSS)" if unit["boss"] else ""
                        return (f"{game.unit_name(unit)}{lead} · {upper(spec['name'])}: {spec['desc']} · can "
                                f"{max(0, unit['hp']):.0f}/{unit['max_hp']}", KIND_STYLE[unit["kind"]][0])
        if hover and hover[0] == "birim" and (hover[1], hover[2]) in game.grid:
            hero = game.grid[(hover[1], hover[2])]
            spec = HERO_ROLES[hero["role"]]
            if hero["power"] >= 1:
                return f"{name(hero['id'])} · SÜPER GÜÇ HAZIR: tıkla → {spec['super']} ({spec['super_desc']})", N["gold"]
            return (f"{name(hero['id'])} · {spec['name']} · Sv.{hero['level']} · süper güç %{hero['power'] * 100:.0f}",
                    N["muted"])
        if self.message and self.message[2] > now:
            return self.message[0], self.message[1]
        if game.finished:
            return "", N["muted"]
        if game.wave == 0:
            first = game.upcoming(1)
            if first:
                return (f"İlk kötü {max(0, first[0]['time'] - game.time):.0f} sn sonra geliyor: altın küreleri topla, "
                        "kahramanlarını yerleştir!", N["gold"])
        if self.selected:
            return f"{name(self.selected)} seçili: şeritte boş bir kareye tıkla (sağ tık: bırak).", N["text"]
        if any(hero["power"] >= 1 for hero in game.grid.values()):
            return "Süper güç hazır: parlayan halkalı kahramana tıkla!", N["gold"]
        if game.orbs:
            return "Altın küreye tıkla: enerji topla!", ORB_GOLD
        return "Kadrodan kahraman seç → boş kareye tıkla. Sahadaki kahramanın kartı onu güçlendirir.", N["faint"]

    def _draw_hand(self):
        """Alttaki kadro kartları."""
        game, lay = self.game, self.layout
        signature = (self.selected, self.hover if self.hover and self.hover[0] == "kart" else None, game.energy,
                     tuple((h, self._hero_ready(h)[0], game.hero_cell(h) is not None, int(game.recharge.get(h, 0) * 4),
                            (game.hero_unit(h) or {}).get("level")) for h in game.roster), game.finished)
        self._strip("kadro", signature, int(lay["hand_top"] - 2 * lay["s"]), lay["h"], "#121C33", self._paint_hand)

    def _paint_hand(self):
        canvas, game, lay = self.slate, self.game, self.layout
        s = lay["s"]
        top, cw, hd = lay["hand_top"], lay["card_w"], lay["hand_d"]
        for index, hero in enumerate(game.roster):
            x0 = lay["hand_x"] + index * cw + 3 * s
            x1 = x0 + cw - 6 * s
            selected = hero == self.selected
            hovered = self.hover == ("kart", hero)
            ready, _reason = self._hero_ready(hero)
            unit = game.hero_unit(hero)
            role = game.role(hero)
            color, letter = ROLE_STYLE[role]
            lift = 6 * s if selected else (3 * s if hovered else 0)
            y0, y1 = top + 4 * s - lift, lay["h"] - 4 * s - lift
            fill = N["maroon"] if selected else (N["card_hover"] if hovered else N["card"])
            canvas.round_rectangle(x0, y0, x1, y1, 6 * s, fill, N["gold"] if selected else "#3D5486", 2 if selected else 1)
            canvas.create_rectangle(x0 + 6 * s, y0 + 1, x1 - 6 * s, y0 + 3 * s, fill=color)
            cx = (x0 + x1) / 2
            self._draw_avatar(hero, cx, y0 + 8 * s + hd / 2, hd, None, dim=not ready and not unit)
            canvas.create_image(x0 + 9 * s, y0 + 11 * s, _badge(7 * s, color, letter, self.fonts["small"]))
            canvas.create_text(cx, y0 + 12 * s + hd, text=truncate(self.data.character_name(hero),
                                                                  max(6, int(cw / (6 * s)))),
                               fill=N["text"] if ready or unit else N["faint"], anchor="n",
                               font=self.fonts["card"])
            if unit:                                                     # Sahada: güçlendirme bedeli
                price = game.upgrade_cost(hero)
                text = f"▲ {price}" if price else "MAKS"
                tint = (N["green"] if game.energy >= price else N["faint"]) if price else N["blue"]
                canvas.create_text(cx, y1 - 6 * s, text=text, fill=tint, anchor="s",
                                   font=self.fonts["cost"])
                canvas.create_text(x1 - 5 * s, y0 + 7 * s, text=f"Sv.{unit['level']}", fill=N["blue"], anchor="ne", font=self.fonts["small"])
            else:
                rest = game.recharge.get(hero, 0)
                if rest > 0:                                             # Toparlanma: karartma perdesi iner
                    cover = (y1 - y0) * min(1, rest / RECHARGE)
                    canvas.create_rectangle(x0 + 1, y0 + 1, x1 - 1, y0 + cover, fill="#000000", veil=.5)
                    canvas.create_text(cx, y1 - 6 * s, text=f"{rest:.0f} sn", fill=N["red"], anchor="s",
                                       font=self.fonts["cost"])
                else:
                    price = game.cost(hero)
                    tint = N["gold"] if game.energy >= price else N["red"]
                    r = 4.5 * s
                    tx = cx - 9 * s
                    canvas.create_oval(tx - r, y1 - 12 * s - r, tx + r, y1 - 12 * s + r, fill=ORB_GOLD)
                    canvas.create_text(tx + 7 * s, y1 - 6 * s, text=str(price), fill=tint, anchor="sw",
                                       font=self.fonts["cost"])
            if selected and game.enemy_lanes(hero):
                canvas.create_text(x1 - 5 * s, y0 + 7 * s, text="×2", fill=N["gold"], anchor="ne",
                                   font=self.fonts["card"])

    def _draw_overlay(self):
        """Duraklatıldı / oyun bitti perdesi."""
        canvas, game, lay = self.slate, self.game, self.layout
        s, w = lay["s"], lay["w"]
        cy = (lay["field_top"] + lay["field_bottom"]) / 2
        self.canvas.delete("dugme")
        if game.finished:
            canvas.round_rectangle(w * 0.1, cy - 96 * s, w * 0.9, cy + 96 * s, 10 * s, N["bg"], N["border"])
            headline, color = ("ŞEHİR KURTULDU!", N["green"]) if game.won else ("ŞEHİR DÜŞTÜ", N["red"])
            canvas.create_text(w / 2, cy - 62 * s, text=headline, fill=color, font=self.fonts["title"])
            summary = (f"{game.defeated}/{game.total_villains} kötü  ·  {game.henchmen_defeated} yardakçı  ·  "
                       f"{game.bosses_defeated} lider  ·  {game.lives} can")
            canvas.create_text(w / 2, cy - 28 * s, text=summary, fill=N["text"], font=self.fonts["body"])
            canvas.create_text(w / 2, cy - 8 * s, text=f"Skor {game.score()}  ·  {LEVELS[game.level][0]}",
                               fill=N["gold"], font=self.fonts["body"])
            if self.record:
                canvas.create_text(w / 2, cy + 12 * s, text=f"YENİ REKOR ({LEVELS[game.level][0]})!", fill=N["gold"], font=self.fonts["body"])
            self.canvas.create_window(w / 2, cy + 32 * s, anchor="n", window=self.canvas_button, tags="dugme")
        elif not self.running and self.view == "board":
            canvas.round_rectangle(w * 0.25, cy - 40 * s, w * 0.75, cy + 40 * s, 9 * s, N["bg"], N["border"])
            canvas.create_text(w / 2, cy - 12 * s, text="DURAKLATILDI", fill=N["gold"],
                               font=self.fonts["pause"])
            canvas.create_text(w / 2, cy + 18 * s, text="Sürdürmek için üstteki 'Devam'a tıkla.",
                               fill=N["muted"], font=self.fonts["info"])

    def destroy(self):
        if self._frame_job:
            self.after_cancel(self._frame_job)
            self._frame_job = None
        super().destroy()
