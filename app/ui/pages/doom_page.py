"""
doom_page.py — Gizli sayfa (easter egg): LATVERIA · Doctor Doom'un arşivi.

Odadaki bozuk televizyonda adı hiç okunamayan, harfleri sürekli bozulan (glitch) bir giriş
vardır. Tıklanınca intro oynar (bkz. doom_intro.py) ve bu sayfa açılır. Sayfa
açıkken bütün pencere "Doom kalesi" temasına geçer; sayfadan çıkınca eski
tema geri gelir.
    [VERİ YAPISI: STACK] Tema değişimi MainWindow.push_theme / pop_theme ile
    yapılır: eski tema yığına PUSH edilir, sayfadan çıkınca POP edilip geri yüklenir.

Sekmeler
  • Victor von Doom : Doom dosyası, kökeni, okuma rehberi ve
                      Doom'un ilişki ağı           [VERİ YAPISI: GRAPH]
  • Doomsday 2026   : Avengers: Doomsday filminin kısa künyesi, takımlar, oyuncular
  • Zaman Çizelgesi : 1962'den 2026'ya Doom        [VERİ YAPISI: DICTIONARY]
  • Doom Arşivi     : Kullanıcının KENDİ yüklediği Doom çizgi romanları. Yalnızca
                      kullanıcının yüklediklerini düzenleyip silebilir.

Üst afişteki maske ve kale alanları kullanıcının KENDİ eklediği Doom
görsellerini gösterir (data/doom_gorseller/maske.* ve kale.*; alana tıklayarak
da seçilebilir). Görsel yoksa tuvalde programın çizdiği maske/kale gösterilir
(doom_art.py). Program internetten telifli görsel indirmez.
"""

import math
import os
import random
import time
import tkinter as tk
from functools import lru_cache
from tkinter import filedialog, messagebox

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk

from app import config
from app.core import doom_lore, images
from app.core.comic_reader import PICTURE_ERRORS
from app.ui import animation, doom_art, warmup
from app.ui.dialogs.comic_form import ComicFormDialog
from app.ui.office import InkCanvas
from app.ui.sheet import COVER, Sheet
from app.ui.slab import Panel, Slab, TabBar, knob, pill, plate
from app.ui.widgets import BasePage, canvas_font, truncate, ui_scale

D = config.DOOM_COLORS

# Sayfa açıkken ana pencereye uygulanan tema (MainWindow._apply_theme okur)
DOOM_THEME = {
    "name": "doom",
    "bg": D["bg"], "sidebar": D["sidebar"], "panel": D["panel"], "input": D["card"],
    "active_nav": D["active_nav"], "hover": D["card"], "accent": D["glow"],
    "title": D["brass"], "text": D["text"], "muted": D["muted"], "faint": D["faint"],
    "badge": D["green"], "badge_icon": D["brass"], "badge_icon_name": "shield",
    "logo_top": ("LATVERIA", D["glow"]), "logo_bottom": ("ARŞİVİ", D["text"]),
    "tagline": "DOOM'UN GİZLİ DOSYALARI",
    "window_title": "LATVERIA — Doctor Doom'un Gizli Arşivi",
    "caption": D["sidebar"], "caption_text": D["brass"],
}

TABS = ("Victor von Doom", "Doomsday 2026", "Zaman Çizelgesi", "Doom Arşivi")


# =====================================================================
# KALE BANNER'I (animasyonlu)
# =====================================================================
@lru_cache(maxsize=8)
def slot_picture(slot, path, _stamp, size, s):
    """Kullanıcının görseli, afişteki yuvasına göre hazırlanmış (Pillow):
      • kale  : alanı doldurur; sol kenarı gece göğüne, alt kenarı karanlığa doğru yumuşakça erir
      • maske : köşeleri yuvarlatılmış, yeşil çerçeveli portre
    Açılamazsa None (çizilmiş sahne kullanılır). _stamp: dosyanın tarihi (dosya değişince yeniden hazırlanır)."""
    w, h = max(2, size[0]), max(2, size[1])
    try:
        with Image.open(path) as img:
            pil = ImageOps.fit(img.convert("RGB"), (w, h), Image.LANCZOS,
                               centering=(0.5, 0.0 if slot == "maske" else 0.4))   # Portrede yüz üstte kalır
    except PICTURE_ERRORS:
        return None
    if slot == "kale":
        # Arka plan: gökyüzüyle aynı dikey degrade
        column = Image.new("RGB", (1, 2))
        column.putpixel((0, 0), (2, 6, 4))
        column.putpixel((0, 1), (13, 33, 22))
        back = column.resize((w, h), Image.BILINEAR)
        # Görünürlük maskesi (255 = görsel, 0 = gökyüzü):
        #   sol %38: soldan sağa 0 -> 255 (görsel gökyüzünün içinden belirir)
        #   alt %25: yukarıdan aşağı 255 -> ~100 (taş duvara doğru kararır)
        fade_w = max(1, int(w * 0.38))
        mask = Image.new("L", (w, h), 255)
        mask.paste(Image.linear_gradient("L").rotate(90).resize((fade_w, h)), (0, 0))
        bottom_h = max(1, int(h * 0.25))
        bottom = Image.new("L", (w, h), 255)
        bottom.paste(Image.linear_gradient("L").resize((w, bottom_h)).point(lambda v: 255 - int(v * 0.6)), (0, h - bottom_h))
        return Image.composite(pil, back, ImageChops.multiply(mask, bottom))
    k, radius = 3, int(14 * s)                             # Pürüzsüz köşe için büyük çizip küçült
    round_mask = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(round_mask).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius * k, fill=255)
    back = Image.new("RGB", (w, h), (4, 10, 6))
    back.paste(pil, (0, 0), round_mask.resize((w, h), Image.LANCZOS))
    border = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius * k, outline=D["green"], width=int(3 * s * k))
    border = border.resize((w, h), Image.LANCZOS)
    back.paste(border, (0, 0), border)
    return back


class CastleBanner(tk.Canvas):
    """Sayfanın üstündeki sahne: gece göğü, yeşil ay, şimşek, Latveria kalesi,
    meşaleler, kıvılcımlar; solda maske ve titreyen DOOMSDAY başlığı."""

    HEIGHT = 178

    def __init__(self, master, app, on_change=None):
        self.s = ui_scale(master)
        super().__init__(master, height=int(self.HEIGHT * self.s), bg=D["bg"], highlightthickness=0, bd=0)
        self.app = app
        self.on_change = on_change             # Görsel eklenince / kaldırılınca çağrılır
        self.rng = random.Random()
        self.loop = None
        self.width_drawn = 0
        self.sparks = []                       # [x, y, vx, vy, yaşam, id]
        self.next_bolt = 2.5
        self.bolt_until = 0
        self.law_index = 0
        self.law_start = 0
        self.t = 0.0                           # Animasyonun son zamanı (saniye)
        self.hover_slot = None
        self.bind("<Configure>", self._on_configure)
        # Görsel yuvaları: tıkla = görsel seç, sağ tık = kaldır (tek geometrik isabet testi)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _e: self._on_motion(type("E", (), {"x": -1, "y": -1})()))
        self.bind("<Button-1>", self._on_click)
        self.bind("<Button-3>", self._on_right_click)

    def _on_configure(self, event):
        if abs(event.width - self.width_drawn) > 2 or event.height != getattr(self, "height_drawn", 0):
            self.width_drawn = event.width
            self.height_drawn = event.height
            self._draw_static(event.width, event.height)

    def set_compact(self, compact):
        """Kısa pencerelerde (ör. 1180x720) banner alçalır; içeriğe yer kalsın."""
        height = int((128 if compact else self.HEIGHT) * self.s)
        if int(self.cget("height")) != height:
            self.configure(height=height)

    # ------------------------------------------------------------------ statik sahne
    def _draw_static(self, w, h):
        self.delete("all")
        self.sparks.clear()
        s = self.s
        # Gece göğü: üstten alta koyulaşan yeşil-siyah bantlar
        self.sky = []
        bands = 14
        for i in range(bands):
            color = animation.mix_color("#020604", "#0D2116", i / (bands - 1))
            self.sky.append((self.create_rectangle(0, h * i / bands, w, h * (i + 1) / bands + 1, fill=color,
                                                   outline=""), color))
        self.written = {}                      # (öğe, özellik) -> son yazılan değer (bkz. _set)
        self.photos = []
        self.hover_slot = None
        self.slots = {}                        # yuva -> (x0, y0, x1, y1, görsel var mı)
        places, looks = self.places(w, h, s), self.pictures(self.app.data, w, h, s)
        self.windows, self.torches, self.eyes = [], [], []
        # ---- SAĞ YUVA: kullanıcının Doom / kale görseli; yoksa çizilmiş kale sahnesi
        if looks["kale"]:
            self._photo(places["kale"], looks["kale"])
            doom_art.draw_stone_wall(self, 0, h * 0.84, places["kale"][0] + 2, h, 34 * s)
        else:
            self._draw_castle_scene(w, h)
        # ---- SOL YUVA: kullanıcının Doom portresi; yoksa çizilmiş demir maske
        mx0, my0, mx1, my1 = places["maske"]
        if looks["maske"]:
            self._photo(places["maske"], looks["maske"])
        else:
            self.eyes = doom_art.draw_mask(self, (mx0 + mx1) / 2, h * 0.48, (my1 - my0) * 0.97)
        self.slots = {slot: (*place, bool(looks[slot])) for slot, place in places.items()}
        # Boş yuvalarda küçük "görsel ekle" etiketi; doluysa üstüne gelince "değiştir" ipucu
        self.hints = {}
        for slot, (x0, y0, x1, y1, filled) in self.slots.items():
            if filled and not doom_lore.banner_image(slot):
                text = "Farklı görsel seç: tıkla"       # ComicVerse portresi gösteriliyor; buradan kaldırılamaz
            elif filled:
                text = "Değiştir: tıkla  ·  Kaldır: sağ tık"
            else:
                text = "＋ Görsel ekle" if slot == "maske" else "＋ Doom görseli ekle (tıkla)"
            cx = (x0 + x1) / 2 if slot == "maske" else x1 - 12 * s
            anchor = "s" if slot == "maske" else "se"
            label = self.create_text(cx, y1 - 6 * s, anchor=anchor, text=text,
                                     font=canvas_font(self, 9 if slot == "maske" else 10, "bold"), fill=D["text"],
                                     width=(x1 - x0) - 8 * s)
            box = self.bbox(label)
            back = self.create_rectangle(box[0] - 6 * s, box[1] - 3 * s, box[2] + 6 * s, box[3] + 3 * s,
                                         fill="#0A1A10", outline=D["green"])
            self.tag_raise(label)
            state = "hidden" if filled else "normal"
            self.itemconfigure(label, state=state)
            self.itemconfigure(back, state=state)
            self.hints[slot] = (label, back, filled)
        # Yazılar
        tx = mx1 + 22 * s
        self.create_text(tx, h * 0.17, anchor="w", text="GİZLİ DOSYA  ·  LATVERIA  ·  ERİŞİM: VICTOR",
                         font=canvas_font(self, 10, "bold", config.FONT_MONO), fill=D["green"])
        size = 48 if h > 150 * s else 38
        ty = h * 0.43
        self.title_layers = [self.create_text(tx, ty, anchor="w", text="DOOMSDAY", fill=color,
                                              font=canvas_font(self, size, "bold", "title"))
                             for color in ("#7A1616", "#127A66", D["iron"])]
        self.create_text(tx + 2, h * 0.64, anchor="w", text="Victor von Doom  ·  Latveria'nın demir maskeli hükümdarı",
                         font=canvas_font(self, 13, "bold"), fill=D["text"])
        self.law = self.create_text(tx + 2, h * 0.76, anchor="w", text="", font=canvas_font(self, 11, "normal",
                                                                                            config.FONT_MONO),
                                    fill=D["muted"])
        self.bolt = self.create_line(0, 0, 0, 0, fill="#E9FFF1", width=max(2, int(2 * s)), state="hidden")
        self.bolt_glow = self.create_line(0, 0, 0, 0, fill=D["glow"], width=max(4, int(6 * s)), state="hidden")
        self.tag_raise(self.bolt)
        self.slices = [self.create_rectangle(0, 0, 0, 0, fill=D["bg"], outline="", state="hidden") for _ in range(3)]
        self.tx, self.ty = tx, ty
        self._tick(self.t)

    def _draw_castle_scene(self, w, h):
        """Sağ yuva boşken: programın çizdiği ay, dağlar, kale, taş duvar ve meşaleler."""
        s = self.s
        mx, my, mr = w * 0.86, h * 0.3, h * 0.17
        for k, factor in enumerate((2.3, 1.75, 1.35)):
            r = mr * factor
            self.create_oval(mx - r, my - r, mx + r, my + r, outline="",
                             fill=animation.mix_color("#0D2116", "#2E5A3E", 0.25 + k * 0.2))
        self.create_oval(mx - mr, my - mr, mx + mr, my + mr, fill="#B9D7B2", outline="")
        self.create_oval(mx - mr * 0.45, my - mr * 0.3, mx - mr * 0.1, my + mr * 0.05, fill="#A5C79E", outline="")
        self.create_oval(mx + mr * 0.15, my + mr * 0.2, mx + mr * 0.45, my + mr * 0.5, fill="#A5C79E", outline="")
        pts, x = [0, h], 0
        rng = random.Random(3)
        while x <= w:
            pts += [x, h * (0.62 + rng.uniform(-0.1, 0.08))]
            x += 60 * s
        pts += [w, h * 0.66, w, h]
        self.create_polygon(pts, fill="#061009", outline="")
        self.windows = doom_art.draw_castle(self, w * 0.70, h * 0.84, h * 0.098)
        doom_art.draw_stone_wall(self, 0, h * 0.84, w, h, 34 * s)
        for i, tx in enumerate((w * 0.60, w * 0.95)):
            ty = h * 0.84 - 4 * s
            self.create_rectangle(tx - 2 * s, ty, tx + 2 * s, ty + 14 * s, fill=D["iron_dark"], outline="")
            outer = self.create_polygon(0, 0, 0, 0, fill=D["ember"], outline="")
            inner = self.create_polygon(0, 0, 0, 0, fill="#FFD27A", outline="")
            self.torches.append((tx, ty, outer, inner, i * 2.1))

    @staticmethod
    def places(w, h, s):
        """Görsel yuvalarının yerleri: ad -> (x0, y0, x1, y1)."""
        high = h * 0.80
        top = (h - high) / 2
        return {"kale": (w * 0.46, 0, w, h), "maske": (22 * s, top, 22 * s + high * 0.84, top + high)}

    @staticmethod
    def pictures(data, w, h, s):
        """Yuvalara konacak resimler: ad -> resim; yuva boşsa None. (Kulis bunları önceden, arka planda hazırlatır.)"""
        looks = {}
        for slot, (x0, y0, x1, y1) in CastleBanner.places(w, h, s).items():
            path = doom_lore.banner_image(slot, data)
            looks[slot] = path and slot_picture(slot, path, os.path.getmtime(path), (int(x1 - x0 + .01), int(y1 - y0 + .01)), s)
        return looks

    def _photo(self, place, picture):
        self.photos.append(ImageTk.PhotoImage(picture, master=self))
        self.create_image(place[0], place[1], anchor="nw", image=self.photos[-1])

    # ------------------------------------------------------------------ görsel yuvaları (fare)
    def _slot_at(self, x, y):
        for slot, (x0, y0, x1, y1, _filled) in getattr(self, "slots", {}).items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return slot
        return None

    def _on_motion(self, event):
        slot = self._slot_at(event.x, event.y)
        if slot == getattr(self, "hover_slot", None):
            return
        self.hover_slot = slot
        self.configure(cursor="hand2" if slot else "")
        for name, (label, back, filled) in getattr(self, "hints", {}).items():
            state = "normal" if (not filled or name == slot) else "hidden"
            self.itemconfigure(label, state=state)
            self.itemconfigure(back, state=state)

    def _on_click(self, event):
        slot = self._slot_at(event.x, event.y)
        if not slot:
            return
        path = filedialog.askopenfilename(parent=self.app, title=f"Doom görseli seç — {doom_lore.BANNER_SLOTS[slot]}",
                                          filetypes=[("Görseller", "*.jpg *.jpeg *.png *.webp")])
        if not path:
            return
        try:
            doom_lore.set_banner_image(slot, path)
        except (ValueError, OSError) as error:
            messagebox.showerror("Görsel eklenemedi", str(error), parent=self.app)
            return
        self.redraw()
        self.app.toast("Doom görseli eklendi", "success")

    def _on_right_click(self, event):
        slot = self._slot_at(event.x, event.y)
        # Yalnızca kullanıcının bu yuvaya koyduğu dosya kaldırılır (ComicVerse portresine dokunulmaz)
        if not slot or not doom_lore.banner_image(slot):
            return
        if messagebox.askyesno("Görseli kaldır", "Bu alandaki görsel kaldırılsın mı?", parent=self.app):
            doom_lore.remove_banner_image(slot)
            self.redraw()

    def redraw(self):
        """Yuvalar değişince sahneyi yeniden çizer."""
        if self.width_drawn:
            self._draw_static(self.winfo_width(), self.winfo_height())
        if self.on_change:
            self.on_change()                   # "Doom'un Ağı"ndaki Doom da aynı görseli kullanır

    # ------------------------------------------------------------------ animasyon
    def start(self):
        if self.loop is None and animation.enabled(self.app):
            self.loop = animation.Loop(self, self._tick, 40)

    def stop(self):
        if self.loop:
            self.loop.cancel()
            self.loop = None

    def _set(self, item, **options):
        """Yalnızca DEĞİŞEN özellikleri yazar. Tk, aynı değer yazılsa bile o bölgeyi yeniden çizer;
        eskiden bu yüzden bütün afiş (fotoğraflarla birlikte) saniyede 25 kez boyanıyordu."""
        changed = {k: v for k, v in options.items() if self.written.get((item, k)) != v}
        if changed:
            self.written.update(((item, k), v) for k, v in changed.items())
            self.itemconfigure(item, **changed)

    def _tick(self, t):
        self.t = t
        if not self.width_drawn or getattr(self.app, "intro", None) is not None:
            return True                        # Intro oynarken arkada boşuna çizme (video akıcı kalsın)
        try:
            if not self.winfo_viewable():
                return True
        except tk.TclError:
            return False
        w, h = self.winfo_width(), self.winfo_height()
        s = self.s
        # 1) Şimşek: birkaç saniyede bir gök aydınlanır
        if t >= self.next_bolt:
            self.next_bolt = t + self.rng.uniform(3.5, 7.5)
            self.bolt_until = t + 0.22
            x = self.rng.uniform(w * 0.6, w * 0.8)
            pts, y = [x, 0], 0
            while y < h * 0.45:
                y += self.rng.uniform(8, 18) * s
                x += self.rng.uniform(-14, 14) * s
                pts += [x, y]
            self.coords(self.bolt, *pts)
            self.coords(self.bolt_glow, *pts)
        flash = self.bolt_until > t
        k = 0.35 if flash and self.rng.random() < 0.7 else 0.0
        for item, color in self.sky:
            self._set(item, fill=animation.mix_color(color, "#3E6E52", k) if k else color)
        for item in (self.bolt, self.bolt_glow):
            self._set(item, state="normal" if flash else "hidden")
        # 2) Pencere ışıkları titrer
        if self.windows and self.rng.random() < 0.35:
            item = self.rng.choice(self.windows)
            self.itemconfigure(item, fill=self.rng.choice((D["green"], D["glow"], "#0E3A22", D["green"])))
        # 3) Meşale alevleri ve kıvılcımlar
        for tx, ty, outer, inner, seed in self.torches:
            self.coords(outer, *doom_art.flame_points(tx, ty, 11 * s, t, seed))
            self.coords(inner, *doom_art.flame_points(tx, ty, 6 * s, t * 1.3, seed + 1))
            if len(self.sparks) < 18 and self.rng.random() < 0.35:
                r = 1.3 * s
                item = self.create_oval(tx - r, ty - r, tx + r, ty + r, fill=D["ember"], outline="")
                self.sparks.append([tx, ty - 8 * s, self.rng.uniform(-6, 6) * s, -self.rng.uniform(18, 34) * s,
                                    1.0, item])
        for spark in list(self.sparks):
            spark[0] += spark[2] * 0.04
            spark[1] += spark[3] * 0.04
            spark[4] -= 0.04 / 1.1
            if spark[4] <= 0:
                self.delete(spark[5])
                self.sparks.remove(spark)
                continue
            r = 1.3 * s
            self.coords(spark[5], spark[0] - r, spark[1] - r, spark[0] + r, spark[1] + r)
            self.itemconfigure(spark[5], fill=animation.mix_color("#06100A", D["ember"], spark[4]))
        # 4) Maskenin gözleri nabız gibi parlar
        glow = 0.45 + 0.4 * math.sin(t * 2.4) + (0.15 if flash else 0)
        for eye in self.eyes:
            self.itemconfigure(eye, fill=animation.mix_color("#040705", D["glow"], glow))
        # 5) Başlıkta kısa sinyal bozulmaları (renk kayması + kesik şeritler)
        glitch = (t % 3.2) < 0.16 or (flash and self.rng.random() < 0.5)
        dx = self.rng.randint(-5, 5) * s if glitch else 0
        text = doom_lore.mutate_text("DOOMSDAY", self.rng, 2) if glitch and self.rng.random() < 0.5 else "DOOMSDAY"
        for i, item in enumerate(self.title_layers):
            off = (-dx, dx, 0)[i]
            if self.written.get((item, "x")) != off:
                self.written[(item, "x")] = off
                self.coords(item, self.tx + off, self.ty)
            self._set(item, text=text)
        for bar in self.slices:
            if glitch and self.rng.random() < 0.6:
                y = self.ty + self.rng.uniform(-26, 22) * s
                self.coords(bar, self.tx - 4, y, self.tx + 330 * s, y + self.rng.uniform(2, 5) * s)
                self._set(bar, state="normal")
            else:
                self._set(bar, state="hidden")
        # 6) Latveria kanunları: daktilo efektiyle sırayla
        laws = doom_lore.DOOM_LAWS
        if t - self.law_start > 6.5:
            self.law_start = t
            self.law_index = (self.law_index + 1) % len(laws)
        line = "» " + laws[self.law_index]
        n = int(len(line) * animation.clamp01((t - self.law_start) / 1.4))
        cursor = "▌" if int(t * 3) % 2 else " "
        self._set(self.law, text=line[:n] + cursor)
        return True


# =====================================================================
# DOOM'UN AĞI (Graph komşuları)
# =====================================================================
@lru_cache(maxsize=4)
def doom_face(path, _stamp, d, line):
    """Ağın ortasındaki Doom: afişteki maske alanıyla AYNI görsel, yeşil halkalı daire. Açılamazsa None (maske çizilir)."""
    try:
        with Image.open(path) as img:
            face = img.convert("RGB")
    except PICTURE_ERRORS:
        return None
    side = max(1, int(min(face.size) * 0.82))    # Daire küçük olduğu için yüze yaklaşılır: üst-orta karenin %82'si
    x = (face.width - side) // 2
    look = pill(d + 2 * line, d + 2 * line, d // 2 + line, D["green"]).copy()
    look.paste(face.resize((d, d), Image.LANCZOS, (x, 0, x + side, side)), (line, line), pill(d, d, d // 2, D["green"]))
    return look


class Network:
    """Doom ortada, ilişki grafındaki komşuları çevresinde; "Doom'un Ağı" kartının içine çizilir. Bir karaktere tıklanınca
    ComicVerse'te açılır. [VERİ YAPISI: GRAPH] doom_lore.doom_network() komşu listesini verir."""

    HEIGHT, RADIUS = 320, 24
    HINT = "Bir karakterin üstüne gelin: ilişkinin kanondaki dayanağı burada görünür. Tıklayınca ComicVerse'te açılır."

    def __init__(self, app):
        self.app, self.view, self.box = app, None, None
        self.nodes, self.photos = [], []         # karakter kimlikleri; portreler (varsa Doom'unki de)

    def draw(self, slab):
        """Kartın içine, soldaki kartın bittiği yere kadar uzanır."""
        self.view, self.box = slab, (slab.pad, slab.y, slab.room, max(self.HEIGHT * slab.s, slab.reach - slab.y))
        slab.y += self.box[3]
        self.render()

    def faces(self, s):
        """Ağdaki resimler: (Doom ya da None, [komşular]). Kulis bunları önceden, arka planda hazırlatır."""
        data, r = self.app.data, int(self.RADIUS * s)
        path = doom_lore.banner_image("maske", data)
        doom = path and doom_face(path, os.path.getmtime(path), 2 * int(r * 1.3), max(2, int(2 * s)))
        return doom, [images.avatar_pil(data.get_character(char_id), 2 * r) for char_id, _kind, _note in doom_lore.doom_network(data)]

    def render(self):
        """Ağı (yeniden) çizer: levha yazılırken ya da Doom görseli değişince."""
        if self.view is None:
            return
        view, s, (left, top, w, h) = self.view, self.view.s, self.box
        view.delete("ag")
        view.clear_spots("ag")
        self.nodes, self.photos = [], []
        network, (doom, faces) = doom_lore.doom_network(self.app.data), self.faces(s)
        r, line, info_h = int(self.RADIUS * s), max(2, int(2 * s)), 34 * s       # info_h: alttaki bilgi yazısının yeri
        cx, cy = left + w / 2, top + (h - info_h) / 2
        radius_y = (h - info_h) / 2 - r - 30 * s                                 # Etiketler de sığsın
        radius_x = min(w / 2 - r - 46 * s, radius_y * 1.6)
        self.info = view.create_text(left + 12 * s, top + h - 4 * s, anchor="sw", width=w - 24 * s, fill=D["muted"], tags="ag",
                                     font=canvas_font(view, 10), text=self.HINT if network else
                                     "İlişki grafında Doom'un bağlantısı bulunamadı.")
        for (char_id, kind, note), face in zip(network, faces):
            # Yarım adım döndürülür: tam altta düğüm olmaz, Doom'un adı serbest kalır
            angle = -math.pi / 2 + math.pi * (2 * len(self.nodes) + 1) / len(network)
            self._node(cx, cy, cx + math.cos(angle) * radius_x, cy + math.sin(angle) * radius_y, r, line, char_id, kind, note, face)
            self.nodes.append(char_id)
        for k, factor in enumerate((1.9, 1.5)):                                  # Ortada Doom
            glow = pill(2 * int(r * factor), 2 * int(r * factor), int(r * factor),
                        animation.mix_color(D["panel"], D["green"], 0.18 + 0.14 * k))
            view.create_image(cx, cy, image=view.photo(f"ag_ay{k}", glow), tags="ag")
        if doom:
            self._picture(cx, cy, doom)
        else:
            doom_art.draw_mask(view, cx, cy, r * 2.5, tags="ag")
        view.create_text(cx, cy + r * 1.75, text="DOCTOR DOOM", font=canvas_font(view, 11, "bold", "title"), fill=D["brass"], tags="ag")

    def _picture(self, x, y, picture):
        self.photos.append(ImageTk.PhotoImage(picture, master=self.view))
        self.view.create_image(x, y, image=self.photos[-1], tags="ag")

    def _node(self, cx, cy, x, y, r, line, char_id, kind, note, face):
        """Komşu: Doom'a giden kenar (ilişki türünün rengiyle), halkalı portre, ad ve ilişkinin adı."""
        view, s = self.view, self.view.s
        label, color = config.RELATION_TYPES.get(kind, (kind, D["iron"]))
        name, dull = self.app.data.character_name(char_id), animation.mix_color(D["panel"], color, 0.55)
        edge = view.create_line(cx, cy, x, y, fill=dull, width=max(1, int(2 * s)), tags="ag")
        size = 2 * (r + 2 + line)
        rings = [view.photo(("ag_halka", tone), pill(size, size, size // 2, D["panel"], tone, line)) for tone in (color, D["glow"])]
        ring = view.create_image(x, y, image=rings[0], tags="ag")
        self._picture(x, y, face)
        view.create_text(x, y + r + 12 * s, text=name, font=canvas_font(view, 10, "bold"), fill=D["text"], tags="ag")
        view.create_text(x, y + r + 25 * s, text=label, font=canvas_font(view, 9), fill=color, tags="ag")

        def hover(on):
            view.itemconfigure(ring, image=rings[1 if on else 0])
            view.itemconfigure(edge, fill=D["glow"] if on else dull)
            view.itemconfigure(self.info, fill=D["text" if on else "muted"],
                               text=f"Doom ↔ {name} · {label}" + (f" — {note}" if note else "") if on else self.HINT)
        reach = r + 4
        view.spot([(x + reach * math.cos(a * math.pi / 8), y + reach * math.sin(a * math.pi / 8)) for a in range(16)],
                  lambda: self.app.show_page("comicverse", character_id=char_id), hover, "ag")


# =====================================================================
# ZAMAN ÇİZELGESİ
# =====================================================================
class TimelineCanvas(tk.Canvas):
    """1962'den 2026'ya Doom. Düğüme tıklayınca (veya ← → tuşlarıyla) ayrıntı altta açılır.
    [VERİ YAPISI: DICTIONARY] Ayrıntı, yıla göre doom_lore.TIMELINE sözlüğünden O(1) ile okunur."""

    def __init__(self, master, app):
        self.s = ui_scale(master)
        super().__init__(master, bg=D["panel"], highlightthickness=0, bd=0)
        self.app = app
        self.years = doom_lore.timeline_years()
        self.selected = self.years[-1]
        self.hover = None
        self.points = {}               # yıl -> (x, y)
        self.loop = None
        self.select_time = 0
        self.width_drawn = (0, 0)
        self.bind("<Configure>", self._on_configure)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Left>", lambda _e: self.step(-1))
        self.bind("<Right>", lambda _e: self.step(1))

    def _on_configure(self, event):
        if (event.width, event.height) != self.width_drawn:
            self.width_drawn = (event.width, event.height)
            self.render()

    def start(self):
        if self.loop is None and animation.enabled(self.app):
            self.loop = animation.Loop(self, self._tick, 40)

    def stop(self):
        if self.loop:
            self.loop.cancel()
            self.loop = None

    def render(self):
        self.delete("all")
        w, h = max(300, self.winfo_width()), max(240, self.winfo_height())
        s = self.s
        margin = 56 * s
        line_y = 104 * s
        self.create_text(22 * s, 22 * s, anchor="nw", text="1962 → 2026  ·  DOOM'UN 64 YILI",
                         font=canvas_font(self, 16, "bold", "title"), fill=D["brass"])
        legend = self.create_text(w - 22 * s, 24 * s, anchor="ne", text="◆ sinema / duyuru",
                                  font=canvas_font(self, 10, "bold"), fill=D["glow"])
        left = self.bbox(legend)[0]
        self.create_text(left - 16 * s, 24 * s, anchor="ne", text="◆ çizgi roman", font=canvas_font(self, 10, "bold"),
                         fill=D["brass"])
        # Ana çizgi: demir zincir gibi kalın çizgi + ince parlak iç çizgi
        self.create_line(margin, line_y, w - margin, line_y, fill=D["iron_dark"], width=max(4, int(6 * s)))
        self.create_line(margin, line_y, w - margin, line_y, fill=D["stone_light"], width=max(1, int(2 * s)))
        self.progress = self.create_line(margin, line_y, margin, line_y, fill=D["glow"], width=max(2, int(3 * s)))
        n = len(self.years)
        self.points.clear()
        for i, year in enumerate(self.years):
            x = margin + (w - 2 * margin) * i / max(1, n - 1)
            self.points[year] = (x, line_y)
            title, _desc, kind = doom_lore.timeline_entry(year)
            color = D["glow"] if kind == "film" else D["brass"]
            above = i % 2 == 0
            self.create_text(x, line_y - 32 * s, text=str(year), font=canvas_font(self, 11, "bold", config.FONT_MONO),
                             fill=color, tags=("year", f"y{year}"))
            self.create_text(x, line_y + (30 if above else 48) * s, text=truncate(title, 20),
                             font=canvas_font(self, 10), fill=D["muted"], tags=("label", f"l{year}"))
        self.pulse = self.create_oval(0, 0, 0, 0, outline=D["glow"], width=max(1, int(2 * s)))
        self.diamonds = {}
        for year, (x, y) in self.points.items():
            kind = doom_lore.timeline_entry(year)[2]
            self.diamonds[year] = self.create_polygon(0, 0, 0, 0, fill=D["glow"] if kind == "film" else D["brass"],
                                                      outline=D["bg"], width=max(1, int(2 * s)))
        # Ayrıntı kutusu
        top = line_y + 80 * s
        self.box = (22 * s, top, w - 22 * s, h - 18 * s)
        x0, y0, x1, y1 = self.box
        self.create_rectangle(x0, y0, x1, y1, fill=D["card"], outline=D["stone_light"])
        self.create_rectangle(x0, y0, x0 + 5 * s, y1, fill=D["green"], outline="")
        # Kutunun sağ altında soluk, büyük "DOOM" filigranı
        self.create_text(x1 - 18 * s, y1 - 8 * s, anchor="se", text="DOOM", fill=animation.mix_color(D["card"],
                         D["green"], 0.22), font=canvas_font(self, 96, "bold", "title"))
        self.d_year = self.create_text(x0 + 26 * s, y0 + 18 * s, anchor="nw", text="",
                                       font=canvas_font(self, 44, "bold", "title"), fill=D["brass"])
        self.d_kind = self.create_text(x0 + 210 * s, y0 + 22 * s, anchor="nw", text="",
                                       font=canvas_font(self, 10, "bold", config.FONT_MONO), fill=D["glow"])
        self.d_title = self.create_text(x0 + 210 * s, y0 + 40 * s, anchor="nw", text="",
                                        font=canvas_font(self, 22, "bold", "title"), fill=D["text"])
        self.d_desc = self.create_text(x0 + 210 * s, y0 + 78 * s, anchor="nw", text="",
                                       width=min(x1 - x0 - 240 * s, 760 * s), font=canvas_font(self, 14),
                                       fill=D["text"])
        self.d_age = self.create_text(x0 + 26 * s, y0 + 78 * s, anchor="nw", text="",
                                      font=canvas_font(self, 10, "bold", config.FONT_MONO), fill=D["muted"])
        self.d_read = self.create_text(x0 + 210 * s, y0 + 150 * s, anchor="nw", text="",
                                       width=min(x1 - x0 - 240 * s, 760 * s), font=canvas_font(self, 12, "bold"),
                                       fill=D["glow"])
        self.d_hint = self.create_text(x1 - 14 * s, y1 - 10 * s, anchor="se", text="← →  ile gezin",
                                       font=canvas_font(self, 10), fill=D["faint"])
        self._show_selected()
        self._tick(time.perf_counter())

    def _show_selected(self):
        title, desc, kind = doom_lore.timeline_entry(self.selected)
        self.itemconfigure(self.d_year, text=str(self.selected))
        self.itemconfigure(self.d_kind, text="SİNEMA / DUYURU" if kind == "film" else "ÇİZGİ ROMAN")
        self.itemconfigure(self.d_title, text=title)
        self.itemconfigure(self.d_desc, text=desc)
        self.itemconfigure(self.d_age, text=f"YAYIN HAYATINDA {self.selected - 1962}. YIL" if self.selected > 1962
                           else "DOĞUŞ YILI")
        suggestion = doom_lore.reading_for(self.selected)
        self.itemconfigure(self.d_read, text=f"▸ Okuma önerisi: {suggestion}" if suggestion else "")
        # Açıklama kaç satır tuttuysa öneriyi onun hemen altına yerleştir
        box = self.bbox(self.d_desc)
        if box:
            self.coords(self.d_read, self.coords(self.d_desc)[0], box[3] + 14 * self.s)
        for year in self.years:
            self.itemconfigure(f"l{year}", fill=D["text"] if year == self.selected else D["muted"])
        self.select_time = time.perf_counter()

    def _tick(self, _t):
        if not self.points or getattr(self.app, "intro", None) is not None:
            return True
        now = time.perf_counter()
        s = self.s
        x_sel, y = self.points[self.selected]
        # Parlak ilerleme çizgisi seçilen yıla doğru akar
        k = animation.ease_out_cubic(animation.clamp01((now - self.select_time) / 0.45))
        x0 = self.points[self.years[0]][0]
        cur = self.coords(self.progress)
        start_x = cur[2] if len(cur) == 4 else x0
        self.coords(self.progress, x0, y, start_x + (x_sel - start_x) * k, y)
        for year, (x, yy) in self.points.items():
            big = year == self.selected or year == self.hover
            r = (11 if year == self.selected else 9 if big else 7) * s
            self.coords(self.diamonds[year], x, yy - r, x + r, yy, x, yy + r, x - r, yy)
        pulse = (now * 0.9) % 1
        pr = (12 + 11 * pulse) * s
        self.coords(self.pulse, x_sel - pr, y - pr, x_sel + pr, y + pr)
        self.itemconfigure(self.pulse, outline=animation.mix_color(D["glow"], D["panel"], pulse))
        return True

    def _hit(self, x, y):
        for year, (px, py) in self.points.items():
            if abs(x - px) < 24 * self.s and abs(y - py) < 40 * self.s:
                return year
        return None

    def _on_motion(self, event):
        year = self._hit(event.x, event.y)
        if year != self.hover:
            self.hover = year
            self.configure(cursor="hand2" if year else "")
            if not self.loop:
                self._tick(0)

    def _on_click(self, event):
        self.focus_set()
        year = self._hit(event.x, event.y)
        if year:
            self.select(year)

    def select(self, year):
        if year in self.points or year in doom_lore.TIMELINE:
            self.selected = year
            self._show_selected()
            if not self.loop:
                self._tick(0)

    def step(self, delta):
        i = self.years.index(self.selected)
        self.select(self.years[max(0, min(len(self.years) - 1, i + delta))])


# =====================================================================
# DOOM ARŞİVİ
# =====================================================================
class ArchiveHead(InkCanvas):
    """Arşivin üst kartı: ad, sayılar, açıklama ve yükleme düğmesi."""

    TEXT = ("Kendi Doctor Doom çizgi romanlarınızı (tek PDF veya sayfa görselleri) yükleyin; Comic Library'de de görünürler. Yalnızca "
            "sizin yükledikleriniz düzenlenip silinebilir. Sadece sahibi olduğunuz veya kullanma hakkınız olan dosyaları yükleyin.")

    def __init__(self, master, upload):
        super().__init__(master, bg=D["bg"], width=1, height=int(72 * ui_scale(master)))
        self.upload, self.note = upload, ""
        self.bind("<Configure>", lambda _e: self.draw())

    def tell(self, note):
        if note != self.note:
            self.note = note
            self.draw()

    def draw(self):
        self.delete("all")
        self.clear_spots()
        s, w = ui_scale(self), self.winfo_width()
        title = self.create_text(16 * s, 23 * s, anchor="w", text="DOOM ARŞİVİ", fill=D["brass"], font=canvas_font(self, 18, family="title"))
        self.create_text(self.bbox(title)[2] + 12 * s, 22 * s, anchor="w", text=self.note, fill=D["glow"], font=canvas_font(self, 11, "bold"))
        note = self.create_text(16 * s, 35 * s, anchor="nw", text=self.TEXT, width=max(120, w - 266 * s), fill=D["muted"], font=canvas_font(self, 11))
        h = int(max(60 * s, self.bbox(note)[3] + 11 * s))
        knob(self, w - 16 * s, h / 2 - 20 * s, "Doom Çizgi Romanı Yükle", "upload", self.upload, D["green"], D["green_hover"], high=40,
             right=True, wide=212, size=13)
        plate(self, 0, 0, w, h)
        if h != int(self.cget("height")):
            self.configure(height=h)


class Archive(Sheet):
    """Arşivdeki kapaklar, sığdığı kadar sütunla. command(kimlik): kapağa tıklanınca."""

    BAR, TAIL, COLORS = 4, 8, {**D, "gold": D["brass"]}
    EMPTY = "ARŞİV BOŞ\n\nLatveria'nın kasaları henüz boş.\nSağ üstteki düğmeyle ilk Doom çizgi romanınızı yükleyin."

    def __init__(self, master, data, command):
        super().__init__(master, bg=D["panel"])
        self.data, self.command, self.comics, self.width_px = data, command, [], 0
        self.thumb.configure(bg=D["card_hover"])
        self.bind("<Configure>", lambda e: self.fill(self.comics, e.width) if e.width != self.width_px else None, add="+")

    def fill(self, comics, width=None):
        self.comics = comics
        if not (width or self.width_px):         # daha ekrana gelmedi: eni belli olunca yazılır
            return
        self.begin(width)
        s, step = self.s, (COVER[0] + 16) * self.s
        columns = max(1, int((self.width_px - 10 * s) // step))
        for i, comic in enumerate(comics):
            self.y = (8 + i // columns * (COVER[1] + 60)) * s
            self.cover(comic, 8 * s + i % columns * step, self.y, self.data, self.command, self.COLORS)
        if comics:
            self.y += (COVER[1] + 44) * s
        else:
            self.create_text(self.width_px / 2, 100 * s, text=self.EMPTY, justify="center", fill=D["muted"], font=canvas_font(self, 13))
        self.end()


# =====================================================================
# SAYFA
# =====================================================================
class DoomPage(BasePage):
    TITLE = "LATVERIA"
    SUBTITLE = "Doctor Doom'un gizli arşivi  ·  Latveria kayıtları"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.configure(fg_color=D["bg"])       # Kendi zemini (içindeki parçalar bu rengi görür)
        self.themed = False
        self.tabs = {}
        self.current_tab = None
        self.selected_comic = None
        self.cards = []                        # Arşivde görünen çizgi romanların kimlikleri
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self.network = Network(app)
        self.banner = CastleBanner(self, app, on_change=self.network.render)     # "Doom'un Ağı"ndaki Doom da aynı görseli kullanır
        self.banner.grid(row=0, column=0, sticky="ew")
        tk.Misc.bind(self, "<Configure>",
                     lambda e: e.widget is self and self.banner.set_compact(e.height < 660 * ui_scale(self)), add="+")
        s = ui_scale(self)
        self.tab_bar = TabBar(self, TABS, self.select_tab, (
            ("İntroyu Oynat", "play", lambda: self.app.open_doom(intro=True), D["card"], D["card_hover"], D["text"]),
            ("Intro Klasörü", "folder_open", self._open_intro_folder, "", D["card"], D["muted"])))
        self.tab_bar.grid(row=1, column=0, sticky="ew", pady=(int(10 * s), int(8 * s)))
        self.tab_area = tk.Frame(self, bg=D["bg"])
        self.tab_area.grid(row=2, column=0, sticky="nsew")
        self.tab_area.grid_columnconfigure(0, weight=1)
        self.tab_area.grid_rowconfigure(0, weight=1)
        self.select_tab(TABS[0])

    # ------------------------------------------------------------------ yaşam döngüsü
    def rehearse(self, size, s):
        """[yan iş parçacığı] Kulis: afişin ve ağın resimleri ile video oynatıcı, sayfa açılmadan hazırlanır (bkz. warmup.py)."""
        CastleBanner.pictures(self.data, size[0], int(CastleBanner.HEIGHT * s), s)
        self.network.faces(s)
        doom_lore.video_support()

    def settle(self):
        """Kulis sayfayı kurdu: bekleyen çizim yok."""

    def on_show(self, tab=None, **kwargs):
        self._refresh_intro_label()
        if TABS[3] in self.tabs:
            self.refresh_archive()
        if warmup.building(self.app):                # Odanın arkasında hazırlanıyor: tema ve animasyon beklesin
            return
        if not self.themed:
            self.app.push_theme(DOOM_THEME)          # [STACK] PUSH: eski tema yığına
            self.themed = True
        self.banner.start()
        if tab in TABS:
            self.select_tab(tab)
        if self.current_tab == TABS[2]:
            self.tabs[TABS[2]].start()

    def on_hide(self):
        self.banner.stop()
        if TABS[2] in self.tabs:
            self.tabs[TABS[2]].stop()
        if self.themed:
            self.app.pop_theme()                     # [STACK] POP: eski temaya dön
            self.themed = False

    def _refresh_intro_label(self):
        count = len(doom_lore.video_files())
        if not doom_lore.video_support():
            text = "Video oynatıcı kurulu değil"
        elif count:
            text = f"Intro: {count} video"
        else:
            text = "Intro videosu yok"
        self.tab_bar.tell(text)

    def _open_intro_folder(self):
        os.makedirs(config.DOOM_INTRO_DIR, exist_ok=True)
        try:
            os.startfile(config.DOOM_INTRO_DIR)      # Windows Gezgini'nde açar
        except (AttributeError, OSError):
            messagebox.showinfo("Intro klasörü", config.DOOM_INTRO_DIR, parent=self.app)

    # ------------------------------------------------------------------ sekmeler
    def select_tab(self, name):
        if name not in TABS:
            return
        self.tab_bar.set(name)
        if name not in self.tabs:                    # Sekme ilk açıldığında kurulur (hızlı açılış)
            builder = {TABS[0]: lambda: Slab(self.tab_area, self._write_doom), TABS[1]: lambda: Slab(self.tab_area, self._write_film),
                       TABS[2]: self._build_timeline, TABS[3]: self._build_archive}[name]
            self.tabs[name] = builder()
            self.tabs[name].grid(row=0, column=0, sticky="nsew")
        if self.current_tab and self.current_tab != name:
            self.tabs[self.current_tab].grid_remove()
        if self.current_tab == TABS[2] and name != TABS[2]:
            self.tabs[TABS[2]].stop()
        self.tabs[name].grid()
        self.current_tab = name
        if name == TABS[2]:
            self.tabs[name].start()
        if name == TABS[3]:
            self.refresh_archive()

    # ---- 1) Victor von Doom
    def _write_doom(self, slab):
        slab.cards(("DOOM DOSYASI", "Marvel Comics · 1962'den beri", lambda: self._write_file(slab)),
                   ("DOOM'UN AĞI", "İlişki grafındaki kanon bağlantıları (Graph komşuları)", lambda: self.network.draw(slab)))
        slab.cards(("KÖKEN", "", lambda: slab.text(doom_lore.DOOM_ORIGIN, 13, color=D["text"], gap=0)))
        slab.cards(("OKUMA REHBERİ", "Doom'u tanımak için en çok önerilen hikâyeler", lambda: self._write_guide(slab)))

    def _write_file(self, slab):
        slab.facts(doom_lore.DOOM_FILE, 96)
        slab.space(10)
        slab.badges(doom_lore.DOOM_TRAITS)
        slab.space(10)
        knob(slab, slab.pad, int(slab.y), "ComicVerse'te Aç", "people",
             lambda: self.app.show_page("comicverse", character_id=doom_lore.DOOM_ID), D["green"], D["green_hover"])
        slab.space(32)

    def _write_guide(self, slab):
        s = slab.s
        for title, year, team, why in doom_lore.READING_GUIDE:
            look, middle = slab.photo("yil", pill(int(48 * s), int(22 * s), int(6 * s), D["card"])), slab.y + 14 * s
            slab.create_image(slab.pad, int(slab.y + 3 * s), anchor="nw", image=look)
            slab.create_text(slab.pad + 24 * s, middle, text=year, fill=D["glow"], font=canvas_font(slab, 11, "bold", config.FONT_MONO))
            slab.create_text(slab.pad + 58 * s, middle, anchor="w", text=title, fill=D["text"], font=canvas_font(slab, 12, "bold"))
            slab.beside(258, f"{why}  ·  {team}", 28, D["muted"], canvas_font(slab, 11))

    # ---- 2) Doomsday 2026
    def _write_film(self, slab):
        slab.cards(("KÜNYE", "Doom'un sinemadaki büyük dönüşü", lambda: slab.facts(doom_lore.FILM_INFO, 104, ("Doctor Doom",))),
                   ("BİR ARAYA GELENLER", "Fragmanlarda gösterilen ekipler", lambda: self._write_teams(slab)))
        slab.cards(("OYUNCULAR", "Resmî olarak duyurulanlardan seçmeler", lambda: self._write_cast(slab)))

    def _write_teams(self, slab):
        s = slab.s
        for name, (color, note) in doom_lore.FILM_TEAMS.items():
            slab.create_image(slab.pad, int(slab.y + 3 * s), anchor="nw",
                              image=slab.photo(color, pill(int(4 * s), int(34 * s), int(2 * s), color)))
            slab.pair(slab.pad + 14 * s, slab.y + 2 * s, name, note)
            slab.y += 40 * s

    def _write_cast(self, slab):
        s, columns = slab.s, 3
        for i, (actor, role) in enumerate(doom_lore.FILM_CAST.items()):
            slab.pair(slab.pad + i % columns * slab.room / columns, slab.y + i // columns * 36 * s, actor, role, D["text" if i else "glow"])
        slab.y += -(-len(doom_lore.FILM_CAST) // columns) * 36 * s

    # ---- 3) Zaman çizelgesi
    def _build_timeline(self):
        panel = Panel(self.tab_area)
        self.timeline = TimelineCanvas(panel, self.app)
        panel.hold(self.timeline, 6, 6)
        panel.start, panel.stop = self.timeline.start, self.timeline.stop
        return panel

    # ---- 4) Doom Arşivi
    def _build_archive(self):
        s, frame = ui_scale(self), tk.Frame(self.tab_area, bg=D["bg"])
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)
        self.archive_head = ArchiveHead(frame, self._upload)
        self.archive_head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, int(10 * s)))
        listed, chosen = Panel(frame, edge="", width=1, height=1), Panel(frame, width=int(270 * s), height=1)
        listed.grid(row=1, column=0, sticky="nsew")
        chosen.grid(row=1, column=1, sticky="nsew", padx=(int(10 * s), 0))
        self.archive = Archive(listed, self.data, self.select_comic)
        listed.hold(self.archive, 8, 8)
        self.detail = Sheet(chosen, bg=D["panel"])           # seçili çizgi roman (kısa pencerede kaydırılır; düğmeler hiç kesilmez)
        self.detail.thumb.configure(bg=D["card_hover"])
        chosen.hold(self.detail, 6, 8)
        return frame

    def refresh_archive(self):
        """Arşivi kütüphaneden yeniden okur: Doom'un geçtiği bütün çizgi romanlar. Değişen bir şey yoksa olduğu gibi kalır."""
        if TABS[3] not in self.tabs or self.is_current(images.changes):
            return
        self.mark_current(images.changes)
        comics = doom_lore.doom_comics(self.data)
        self.cards = [comic["id"] for comic in comics]
        mine = sum(self.data.can_edit_comic(comic_id) for comic_id in self.cards)
        self.archive_head.tell(f"{len(comics)} çizgi roman  ·  {mine} tanesini siz yüklediniz")
        self.archive.fill(comics)
        if self.selected_comic not in self.cards:
            self.selected_comic = self.cards[0] if comics else None
        self._write_detail()

    def select_comic(self, comic_id):
        self.selected_comic = comic_id
        self._write_detail()

    def _write_detail(self):
        """Sağdaki kart: seçili çizgi romanın kapağı, künyesi ve düğmeleri."""
        sheet, s, comic = self.detail, self.detail.s, self.data.get_comic(self.selected_comic) if self.selected_comic else None
        sheet.begin(int(258 * s))
        middle = 124 * s

        def line(text, high, color, face):
            item = sheet.create_text(middle, sheet.y, anchor="n", text=text, width=220 * s, justify="center", fill=color, font=face)
            box = sheet.bbox(item)
            sheet.move(item, 0, max(0, high * s - box[3] + box[1]) / 2)
            sheet.y += max(high * s, box[3] - box[1])
        if comic is None:
            sheet.y = 32 * s
            line("Bir çizgi roman seçin", 28, D["faint"], canvas_font(sheet, 12))
            sheet.end(keep=False)
            return
        cover = images.comic_ctk_image(comic, (104, 156), 10, D["panel"]).create_scaled_photo_image(s, "dark")
        sheet.photos["kapak"] = cover
        sheet.create_image(middle, 10 * s, anchor="n", image=cover)
        sheet.y = 174 * s
        line(self.data.comic_display_title(comic), 28, D["text"], canvas_font(sheet, 17, family="title"))
        line(" · ".join(str(x) for x in (comic.get("year"), comic.get("writer"), comic.get("publisher")) if x) or "—", 28, D["muted"],
             canvas_font(sheet, 11))
        mine = self.data.can_edit_comic(comic["id"])
        line("SİZİN YÜKLEDİĞİNİZ" if mine else "ÖRNEK KAYIT · SİLİNEMEZ", 36, D["glow" if mine else "faint"], canvas_font(sheet, 10, "bold"))
        actions = [("Kütüphanede Aç", "library", lambda: self.app.show_page("library", comic_id=comic["id"]), D["card"], D["card_hover"])]
        if self.data.comic_file_path(comic) is not None:
            actions.insert(0, ("Oku", "read", lambda: self.app.open_reader(comic["id"]), D["green"], D["green_hover"]))
        if mine:
            actions += [("Düzenle", "edit", lambda: self._edit(comic["id"]), D["card"], D["card_hover"]),
                        ("Sil", "delete", lambda: self._delete(comic["id"]), "#5E1B16", "#471410")]
        sheet.y += 7 * s
        for text, icon, command, fill, hover in actions:
            knob(sheet, 14 * s, sheet.y, text, icon, command, fill, hover, wide=220)
            sheet.y += 38 * s
        sheet.end(keep=False)

    # ------------------------------------------------------------------ yükleme / düzenleme / silme
    def _upload(self):
        def saved(comic, unknown):
            self.app.toast("Doom arşivine eklendi", "success")
            self.selected_comic = comic["id"]
            self.refresh_archive()
            if doom_lore.DOOM_ID not in comic.get("characters", []):
                messagebox.showinfo("Arşivde görünmüyor", "Karakterlerden Doctor Doom çıkarıldığı için bu çizgi roman "
                                    "Doom Arşivi'nde değil, Comic Library'de görünür.", parent=self.app)
        ComicFormDialog(self.app, None, saved, preset=doom_lore.UPLOAD_PRESET)

    def _edit(self, comic_id):
        if not self.data.can_edit_comic(comic_id):
            return
        def saved(comic, unknown):
            self.app.toast("Değişiklikler kaydedildi", "success")
            self.refresh_archive()
        ComicFormDialog(self.app, self.data.get_comic(comic_id), saved)

    def _delete(self, comic_id):
        comic = self.data.get_comic(comic_id)
        if not comic or not self.data.can_edit_comic(comic_id):
            return
        if not messagebox.askyesno("Çizgi romanı sil", f"'{comic['title']}' ve yüklediğiniz dosyaları kalıcı olarak "
                                   "silinsin mi?\nOkuma geçmişindeki kaydı da silinecek.", parent=self.app):
            return
        self.app.close_reader(comic_id)
        try:
            self.data.delete_comic(comic_id)
        except PermissionError as error:
            messagebox.showerror("Silinemedi", str(error), parent=self.app)
            return
        images.forget_comic(comic_id)
        self.app.toast("Çizgi roman silindi", "success")
        self.refresh_archive()
