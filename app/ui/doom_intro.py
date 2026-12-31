"""
doom_intro.py — Gizli Doom sayfasının intro oynatıcısı.

Bütün pencerenin üstüne siyah bir tuval (Canvas) açılır:
  1) data/doom_intro klasöründe video varsa, ffpyplayer ile SESİYLE birlikte
     oynatılır. Birden çok video varsa dosya adı sırasıyla art arda oynar.
       [VERİ YAPISI: QUEUE] Videolar kuyruğa konur (doom_lore.intro_queue);
       biri bitince baştaki DEQUEUE edilip oynatılır.
  2) Video yoksa (veya ffpyplayer kurulu değilse) programın çizdiği ~2,6 sn'lik
     bir "sinyal bozulması" geçişi gösterilir: tarama çizgileri, titreyen DOOM
     yazısı, renk kayması ve parlayan maske gözleri.
ESC, boşluk, Enter veya tıklama introyu geçer. Bitince on_done() çağrılır.
Video kareleri Tk'ye uğramadan doğrudan pencereye basılır (office.Painter); intro sürerken arkadaki sayfanın
animasyonları ve arka plan hazırlıkları bekler.

Neden ffpyplayer? Tkinter tek başına video çözemez. ffpyplayer, FFmpeg'i içinde
getirir; ek program (VLC vb.) kurmadan görüntü ve sesi birlikte oynatır.
"""

import logging
import math
import random
import threading
import time
import tkinter as tk

from PIL import Image, ImageTk

from app import config
from app.core import courtesy, doom_lore
from app.ui import animation, doom_art
from app.ui.office import Painter
from app.ui.widgets import canvas_font, ui_scale

log = logging.getLogger(__name__)
D = config.DOOM_COLORS

GLITCH_SECONDS = 2.6      # Video yokken gösterilen çizim introsunun süresi
OUTRO_SECONDS = 0.45      # Videodan sayfaya geçişteki kısa bozulma
STALL_SECONDS = 6.0       # Bu kadar süre hiç kare gelmezse video atlanır (desteklenmeyen kodek)


class DoomIntro:
    closing = None                     # Kapanmakta olan oynatıcının iş parçacığı (bkz. _close_player)

    def __init__(self, app, on_done=None, folder=None, allow_video=True):
        self.app = app
        self.on_done = on_done
        self.player = None
        self.job = None
        self.finished = False
        self.frame = self.photo = None  # Ekrandaki video karesi; son karenin Tk karşılığı
        self.target = None             # Videonun tuvale sığdırılmış boyutu
        self.rng = random.Random()
        # [VERİ YAPISI: QUEUE] Oynatma sırası
        self.queue = doom_lore.intro_queue(folder)
        self.video_count = len(self.queue)
        self.has_player = allow_video and doom_lore.video_support()
        self.mode = "video" if (self.has_player and self.video_count) else "glitch"

        self.canvas = tk.Canvas(app, bg="#000000", highlightthickness=0, bd=0, cursor="none")
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lift(self.canvas)
        self.painter = Painter(self.canvas)
        for seq in ("<Escape>", "<space>", "<Return>", "<Button-1>"):
            self.canvas.bind(seq, lambda _e: self.skip())
        self.canvas.bind("<Configure>", lambda _e: self._on_resize())
        self.canvas.focus_set()
        # begin() çağrılana kadar siyah ekranda "bağlantı kuruluyor" yazar: Doom sayfası bu
        # sırada arkada kurulur (ilk açılışta ~1 sn sürebilir); intro süresinden yemesin.
        self.started = False
        self.app.update_idletasks()
        w, h = self._size()
        self.canvas.create_text(w / 2, h / 2, text="▓▒░  LATVERIA AĞINA BAĞLANILIYOR  ░▒▓",
                                font=canvas_font(self.canvas, 12, "bold", config.FONT_MONO), fill=D["green"],
                                tags="loading")
        self.app.update_idletasks()    # Yalnızca çizim: kullanıcı olayları burada işlenmez

    def begin(self):
        """İntroyu başlatır (MainWindow.open_doom, sayfa kurulduktan sonra çağırır)."""
        if self.started or self.finished:
            return
        self.started = True
        animation.hold(True)           # Arkadaki sayfanın ışıkları introdan süre çalmasın
        self.canvas.delete("loading")
        self.start = time.perf_counter()
        if self.mode == "video":
            self._next_video()
        else:
            self._glitch_setup()
            self._glitch_step()

    # ------------------------------------------------------------------ yardımcılar
    def _size(self):
        return max(2, self.canvas.winfo_width()), max(2, self.canvas.winfo_height())

    def _on_resize(self):
        self.target = None             # Bir sonraki karede yeni boyuta göre ölçeklenir
        if self.mode == "glitch" and self.started and not self.finished:
            self._glitch_setup()

    def _schedule(self, ms, func):
        if not self.finished:
            courtesy.moving()          # Arka plandaki hazırlıklar beklesin
            self.job = self.canvas.after(max(1, int(ms)), func)

    def lift(self):
        """Sayfa arkada kurulurken intro üstte kalsın."""
        try:
            tk.Misc.lift(self.canvas)
            self.canvas.focus_set()
        except tk.TclError:
            pass

    # ================================================================== VİDEO
    def _next_video(self):
        self.job = None
        self._settle()
        self._close_player()
        if self.queue.is_empty():                     # Kuyruk bitti: sayfaya geç
            self._outro()
            return
        if DoomIntro.closing and DoomIntro.closing.is_alive():     # Ses aygıtını önce bir önceki oynatıcı bıraksın
            self._schedule(20, self._next_video)
            return
        path = self.queue.dequeue()                   # [QUEUE] DEQUEUE: sıradaki video
        try:
            from ffpyplayer.player import MediaPlayer
            self.player = MediaPlayer(path, ff_opts={"out_fmt": "rgb24"})
        except Exception as error:                    # Bozuk dosya: sıradakine geç
            log.warning("Intro videosu açılamadı (%s): %s", path, error)
            self.player = None
            self._next_video()
            return
        self.video_start = time.perf_counter()
        self.last_frame = self.video_start
        self.canvas.delete("all")
        self.target = None
        w, h = self._size()
        self.hint = self.canvas.create_text(w - 24, h - 20, anchor="se", text="ESC · GEÇ",
                                            font=canvas_font(self.canvas, 10, "bold"), fill="#3A4A40")
        self._pump()

    def _pump(self):
        """ffpyplayer'dan sıradaki kareyi alır ve tuvale çizer. Ses, oynatıcının kendi
        iş parçacığında çalar; kareler sese göre zamanlanır."""
        self.job = None
        if self.finished or self.player is None:
            return
        try:
            frame, val = self.player.get_frame()
        except Exception as error:
            log.warning("Video karesi okunamadı: %s", error)
            self._next_video()
            return
        if val == "eof":
            self._next_video()
            return
        now = time.perf_counter()
        if frame is None:
            if now - self.last_frame > STALL_SECONDS:  # Hiç kare gelmiyor: desteklenmeyen kodek
                log.warning("Intro videosu oynatılamadı (kare gelmedi), atlanıyor.")
                self._next_video()
                return
            self._schedule(8, self._pump)
            return
        self.last_frame = now
        self._show_frame(frame[0])
        wait = val if isinstance(val, (int, float)) else 0.01
        self._schedule(min(40, max(1, wait * 1000)), self._pump)

    def _show_frame(self, img):
        (w, h), size = self._size(), img.get_size()
        if self.target is None:
            scale = min(w / size[0], h / size[1])      # Siyah şeritli sığdırma (kırpma yok)
            self.target = tuple(max(2, int(side * scale) // 2 * 2) for side in size)
            try:
                self.player.set_size(*self.target)     # Ölçeklemeyi FFmpeg yapsın (daha hızlı)
            except Exception:
                pass
            self.canvas.coords(self.hint, w - 24, h - 20)
        self.frame = Image.frombuffer("RGB", size, img.to_bytearray()[0], "raw", "RGB", 0, 1)
        if size != self.target:                        # İlk birkaç kare henüz eski boyutta gelebilir
            self.frame = self.frame.resize(self.target, Image.BILINEAR)
        hint = self.canvas.bbox(self.hint)             # (gizliyse None)
        if hint and time.perf_counter() - self.video_start > 3:     # İpucu 3 sn sonra kaybolur
            self.canvas.itemconfigure(self.hint, state="hidden")
            hint = None
        if Painter.available:
            self.painter.show(self.frame, *self._corner(), [hint] if hint else ())
        else:
            self._settle()

    def _corner(self):
        """Karenin sol üst köşesi: video tuvalin ortasındadır."""
        return tuple((room - side) // 2 for room, side in zip(self._size(), self.frame.size))

    def _settle(self):
        """Son kare Tk'ye de verilir: doğrudan pencereye basılan karelerden tuvalin haberi yoktur, üstlerine çizince silinirler."""
        if self.frame is not None:
            self.photo = ImageTk.PhotoImage(self.frame, master=self.canvas)
            self.canvas.delete("kare")
            self.canvas.tag_lower(self.canvas.create_image(*self._corner(), anchor="nw", image=self.photo, tags="kare"))
            self.frame = None

    def _close_player(self):
        """Oynatıcının ses aygıtını bırakması ~0,5 sn sürer: ekran donmasın diye yan iş parçacığında kapanır."""
        player, self.player = self.player, None

        def close():
            try:
                player.set_pause(True)                 # Ses hemen kesilsin
                player.close_player()
            except Exception as error:
                log.warning("Video oynatıcı kapatılamadı: %s", error)
        if player is not None:
            DoomIntro.closing = threading.Thread(target=close)
            DoomIntro.closing.start()

    # ================================================================== ÇİZİM İNTROSU
    def _glitch_setup(self):
        """Statik katman: tarama çizgileri ve ortadaki maske."""
        c = self.canvas
        c.delete("all")
        w, h = self._size()
        for y in range(0, h, 4):
            c.create_line(0, y, w, y, fill="#030604")
        self.eyes = doom_art.draw_mask(c, w / 2, h * 0.36, h * 0.34, tags=("mask",))
        c.itemconfigure("mask", state="hidden")
        size = max(28, int(h * 0.13))                 # Gerçek piksel; canvas_font arayüz ölçeğiyle çarpar
        self.title_font = canvas_font(c, size / ui_scale(c), "bold", family="title")
        cy = h * 0.68
        self.title_red = c.create_text(w / 2, cy, text="DOOM", font=self.title_font, fill="#8E1B1B")
        self.title_cyan = c.create_text(w / 2, cy, text="DOOM", font=self.title_font, fill="#1B8E7A")
        self.title_main = c.create_text(w / 2, cy, text="DOOM", font=self.title_font, fill=D["iron"])
        self.sub = c.create_text(w / 2, cy + size * 0.85, text="", font=canvas_font(c, 13, "bold"), fill=D["brass"])
        if not self.video_count:
            note = f"Intro videosu bulunamadı · {config.DOOM_INTRO_DIR} klasörüne bir video koyun"
        elif not self.has_player:
            note = "Video oynatıcı (ffpyplayer) kurulu değil · pip install ffpyplayer"
        else:
            note = ""
        self.note = c.create_text(w / 2, h - 26, text=note, font=canvas_font(c, 10), fill="#3A4A40")
        self.bars = [c.create_rectangle(0, 0, 0, 0, fill="#000000", outline="") for _ in range(5)]
        self.flash = c.create_rectangle(0, 0, w, h, fill="#000000", outline="", state="hidden")

    def _glitch_step(self):
        """Çizim introsunun bir karesi (~30 FPS)."""
        self.job = None
        if self.finished:
            return
        t = time.perf_counter() - self.start
        if t >= GLITCH_SECONDS:
            self.finish()
            return
        c = self.canvas
        w, h = self._size()
        cy = h * 0.68
        # 0.0-0.5 sn: karanlıkta parazit · 0.5-2.0: maske ve yazı · 2.0-2.6: yeşil parlama ve kararma
        burst = self.rng.random() < (0.55 if t < 0.6 else 0.18)
        show = t > 0.35
        c.itemconfigure("mask", state="normal" if show and (t > 0.6 or burst) else "hidden")
        glow = animation.clamp01((t - 0.6) / 0.9)
        pulse = 0.5 + 0.5 * math.sin(t * 9)
        for eye in self.eyes:
            c.itemconfigure(eye, fill=animation.mix_color("#040705", D["glow"], glow * (0.6 + 0.4 * pulse)))
        letters = "DOOM" if t > 1.2 and not burst else doom_lore.mutate_text("DOOM", self.rng, 2)
        dx = self.rng.randint(-9, 9) if burst else self.rng.randint(-2, 2)
        for item, off in ((self.title_red, -dx), (self.title_cyan, dx)):
            c.itemconfigure(item, text=letters, state="normal" if show else "hidden")
            c.coords(item, w / 2 + off, cy)
        c.itemconfigure(self.title_main, text=letters, state="normal" if show else "hidden",
                        fill=animation.mix_color(D["iron"], D["glow"], 0.25 * pulse))
        c.coords(self.title_main, w / 2, cy)
        typed = "L A T V E R I A   ·   D O O M S D A Y"
        n = int(len(typed) * animation.clamp01((t - 1.0) / 0.9))
        c.itemconfigure(self.sub, text=typed[:n] + ("▌" if n < len(typed) and int(t * 8) % 2 else ""))
        # Yatay bozulma şeritleri: rastgele yükseklikte siyah / yeşil bantlar
        for bar in self.bars:
            if burst and self.rng.random() < 0.7:
                y = self.rng.uniform(0, h)
                bh = self.rng.uniform(2, h * 0.04)
                c.coords(bar, 0, y, w, y + bh)
                c.itemconfigure(bar, fill=self.rng.choice(("#000000", "#06140C", D["green_hover"])), state="normal")
            else:
                c.itemconfigure(bar, state="hidden")
        if t > 2.0:                                   # Son: yeşil parlama ve kararma
            k = (t - 2.0) / (GLITCH_SECONDS - 2.0)
            color = animation.mix_color(D["glow"], D["bg"], min(1, k * 1.6))
            c.itemconfigure(self.flash, state="normal", fill=color)
            c.tag_raise(self.flash)
        self._schedule(33, self._glitch_step)

    def _outro(self):
        """Video bitince: birkaç karelik bozulma ve Doom sayfasının renginde kararma."""
        self.mode = "outro"
        c = self.canvas
        w, h = self._size()
        start = time.perf_counter()
        bars = [c.create_rectangle(0, 0, 0, 0, fill="#000000", outline="") for _ in range(6)]
        cover = c.create_rectangle(0, 0, w, h, fill="#000000", outline="", state="hidden")

        def step():
            self.job = None
            if self.finished:
                return
            k = (time.perf_counter() - start) / OUTRO_SECONDS
            if k >= 1:
                self.finish()
                return
            for bar in bars:
                y = self.rng.uniform(0, h)
                c.coords(bar, 0, y, w, y + self.rng.uniform(2, h * 0.06))
                c.itemconfigure(bar, fill=self.rng.choice(("#000000", D["green"], D["glow"])))
            c.itemconfigure(cover, state="normal" if k > 0.4 else "hidden",
                            fill=animation.mix_color("#000000", D["bg"], k))
            c.tag_raise(cover)
            self._schedule(33, step)
        step()

    # ================================================================== BİTİŞ
    def skip(self):
        """Kullanıcı introyu geçti."""
        self.finish()

    def finish(self):
        if self.finished:
            return
        self.finished = True
        animation.hold(False)
        if self.job:
            try:
                self.canvas.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        self._close_player()
        try:
            self.canvas.destroy()
        except tk.TclError:
            pass
        if self.on_done:
            self.on_done()
