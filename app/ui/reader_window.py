"""
reader_window.py — Çizgi roman OKUYUCU penceresi.

Görünüm
  • Koyu, dikkat dağıtmayan zemin; sayfa ortada, gölgeli ve büyük
  • Üstte sade araç çubuğu (kapak, başlık, sayfa gezinme, yakınlaştırma, tam ekran)
  • Sayfanın iki yanında yarı saydam önceki/sonraki okları; sayfa kenarına tıklamak da sayfa çevirir
  • Altta sayfa numarası, okuma ilerleme çubuğu ve sayfa kaydırıcısı
  • Tam ekranda araç çubukları gizlenir, yalnızca sayfa kalır

Özellikler
  • Önceki / sonraki sayfa, sayfa numarası kutusu (yazıp Enter), sayfa kaydırıcısı
  • Yakınlaştır / uzaklaştır, "Sayfaya sığdır", "Genişliğe sığdır"
  • Tam ekran (F11), çıkış (Esc)
  • Okuma konumu HER sayfa değişiminde kaydedilir; son sayfaya gelince
    çizgi roman otomatik "Okundu" olur. Tekrar açıldığında kaldığı yerden devam eder.
  • [VERİ YAPISI: STACK] SAYFA GEÇMİŞİ: sayfa numarası yazarak, kaydırıcıyla veya Home/End ile bir sayfaya
    ATLANINCA bulunduğun sayfa yığına PUSH edilir. Sol üstteki "Geri" (veya Backspace) POP yapar ve atlamadan
    önceki sayfaya döner; düğmede dönülecek sayfa PEEK ile yazar. Ok tuşlarıyla tek tek sayfa çevirmek
    atlama sayılmaz (yoksa yığın her sayfayla dolardı).
  • [VERİ YAPISI: QUEUE] OKUMA SIRASI: son sayfaya gelince sağ üstte okuma sırasındaki (Okunacak) ilk
    çizgi roman "Sıradaki: …" olarak önerilir; tıklayınca o açılır ve okuma sırasından çıkar.
  • [VERİ YAPISI: DICTIONARY] HAZIR SAYFALAR: (sayfa, ölçek) -> resim. Sayfaları ayrı bir süreç çizer (bkz. core/page_press.py);
    görünen sayfanın komşuları önceden ısmarlanır, çevrilince beklenmez.

Klavye: ←/→ veya PageUp/PageDown sayfa, Home/End ilk/son sayfa, Backspace geri (atlamadan önceki sayfa), + / - yakınlaştırma,
0 sayfaya sığdır, F11 tam ekran, Esc tam ekrandan çık / kapat.
Fare: tekerlek kaydırır (sayfa ekrana sığıyorsa sayfa çevirir), Ctrl+tekerlek
yakınlaştırır, sürükleyerek büyütülmüş sayfa gezilir, sayfanın sol/sağ kenarına tıklamak sayfa çevirir, ortasına
çift tıklamak sığdırma biçimini değiştirir.
"""

import time
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageTk

from app import config
from app.core import images, page_press, strips
from app.core.comic_reader import ComicOpenError
from app.data_structures import Stack
from app.ui import animation
from app.ui.widgets import canvas_font, font, headline, measure, size_window, title_font, truncate, ui_scale

C = config.PALETTES["kagit"]     # (COLORS değil: okuyucu açıkken ana pencerede başka renkli bir bölüme geçilebilir)
ZOOM_STEPS = [0.5, 0.67, 0.8, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0]
READER_BG = "#1D2B49"       # Okuma masası: baskı laciverti
BAR_BG = C["sidebar"]
EDGE_ZONE = 0.22        # Pencerenin sol/sağ %22'lik kısmına tıklamak sayfa çevirir
WHEEL = .15             # Tekerleğin bir adımı, uzun sayfayı pencere boyunun bu kadarı kaydırır
JUMP_HISTORY = 50       # Sayfa geçmişi yığınının kapasitesi (dolunca en eski atlama unutulur)
PATIENCE = .045, .012   # Neredeyse hazır bir resim en çok bu kadar (saniye) beklenir: çevrilen sayfa, boyu değişen sayfa
AHEAD_LIMIT = 6_000_000 # Çok yakınlaştırılmış (bu kadar pikselden büyük) sayfaların komşuları önceden çizdirilmez


class ReaderWindow(ctk.CTkToplevel):
    def __init__(self, app, comic, document, start_page=0, on_close=None):
        super().__init__(app, fg_color=READER_BG)
        self.app = app
        self.data = app.data
        self.comic = comic
        self.doc = document
        self.on_close = on_close
        self.page = max(0, min(start_page, document.page_count - 1))
        self.zoom = 1.0                 # 1.0 = seçili sığdırma modunda tam boy
        # "page" (sayfaya sığdır) veya "width" (genişliğe sığdır) — varsayılanı Settings'ten gelir
        self.fit_mode = app.data.setting("reader_fit")
        self.fullscreen = False
        self.sheets = {}                # [VERİ YAPISI: DICTIONARY] (sayfa, ölçek) -> matbaaya verilen iş (Future)
        self.shown = None               # Ekrandaki sayfa: (numarası, resmi)
        self._photo = self._layout = None         # Tuvaldeki resim ve yerleşimi
        self._middle = 0                # Sayfanın yatayda ortalandığı kaydırma konumu
        self._to_top = self._to_center = False    # Sıradaki resim gösterilince sayfanın başına / ortasına gidilecek mi?
        self._render_job = None
        self._slider_job = None
        self._last_wheel_turn = self._last_turn = 0.0
        self._last_size = None
        self._press = self._pointed = None        # Basılan yer; farenin gösterdiği (imleç, yanan ok)
        # [VERİ YAPISI: STACK] Atlamadan önceki sayfalar (en üstte en son atlanılan yerin sayfası)
        self.jumps = Stack(capacity=JUMP_HISTORY)
        self.next_comic = None          # Son sayfada önerilen, okuma sırasındaki (QUEUE) sıradaki çizgi roman

        self.title(f"Okuyucu — {app.data.comic_display_title(comic)}")
        size_window(self, 1120, 900, 900, 600)   # arayüz boyutuna göre, ekrana sığar
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._bind_keys()
        self.update_idletasks()         # çubukların boyu belli olsun: ilk sayfa, pencere daha ekrana gelmeden ısmarlanır
        self._update_controls()
        self._render(patience=0)
        page_press.start()
        self.after(80, self._first_show)

    # =================================================================
    # ARAYÜZ
    # =================================================================
    @staticmethod
    def _tool(parent, icon_name, command, text="", width=36):
        """Araç çubuğu düğmesi: zeminle bütün, üzerine gelince belirginleşir."""
        b = ctk.CTkButton(parent, text=text, image=images.icon(icon_name, 16, C["text"]), width=width, height=34,
                          corner_radius=10, fg_color="transparent", hover_color=C["card_hover"],
                          font=font(12, "bold"), text_color=C["text"], command=command)
        b.pack(side="left", padx=1)
        return b

    def _build(self):
        # ---- Üst araç çubuğu ----------------------------------------------
        self.toolbar = ctk.CTkFrame(self, fg_color=BAR_BG, corner_radius=0, height=64)
        self.toolbar.pack(fill="x")
        bar = self.toolbar
        left = ctk.CTkFrame(bar, fg_color="transparent")
        left.pack(side="left", padx=(12, 8), pady=10)
        self._tool(left, "back", self.close, " Kitaplık", 96)
        ctk.CTkLabel(left, text="", image=images.comic_ctk_image(self.comic, (30, 44), 4)).pack(side="left",
                                                                                               padx=(10, 10))
        titles = ctk.CTkFrame(left, fg_color="transparent")
        titles.pack(side="left")
        self.title_label = ctk.CTkLabel(titles, text="", font=title_font(17), anchor="w", height=22)
        self.title_label.pack(fill="x")
        self.subtitle_label = ctk.CTkLabel(titles, text="", font=font(11), text_color=C["muted"], anchor="w",
                                           height=16)
        self.subtitle_label.pack(fill="x")

        self.tools = right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right", padx=12)
        self._tool(right, "zoom_out", self.zoom_out)
        self.zoom_label = ctk.CTkLabel(right, text="%100", font=font(12, "bold"), width=48, text_color=C["muted"])
        self.zoom_label.pack(side="left")
        self._tool(right, "zoom_in", self.zoom_in)
        ctk.CTkFrame(right, width=1, height=24, fg_color=C["border"]).pack(side="left", padx=8)
        self.fit_page_button = self._tool(right, "fit", lambda: self.set_fit("page"), " Sayfa", 80)
        self.fit_width_button = self._tool(right, "fit_width", lambda: self.set_fit("width"), " Genişlik", 94)
        ctk.CTkFrame(right, width=1, height=24, fg_color=C["border"]).pack(side="left", padx=8)
        self.fullscreen_button = self._tool(right, "fullscreen", self.toggle_fullscreen, " Tam Ekran", 110)

        # Sayfa gezinme: başlık ile yakınlaştırma düğmeleri arasında kalan yerin ortasında
        center = ctk.CTkFrame(bar, fg_color=C["card"], corner_radius=12)
        center.pack(side="left", expand=True)
        self.center_group = center
        self._tool(center, "prev", self.prev_page)
        self.page_entry = ctk.CTkEntry(center, width=50, height=34, justify="center", font=font(13, "bold"),
                                       fg_color=C["input"], border_width=0, corner_radius=8)
        self.page_entry.pack(side="left", padx=(4, 2), pady=3)
        self.page_entry.bind("<Return>", self._on_page_entry)
        self.page_total = ctk.CTkLabel(center, text=f"/ {self.doc.page_count}", font=font(13), width=44,
                                       text_color=C["muted"])
        self.page_total.pack(side="left", padx=(2, 4))
        self._tool(center, "next_page", self.next_page)
        self.narrow = False
        tk.Misc.bind(bar, "<Configure>", self._fit_bar, add="+")

        # ---- Sayfa alanı ----------------------------------------------------
        self.area = tk.Frame(self, bg=READER_BG)
        self.area.pack(fill="both", expand=True)
        area = self.area
        area.grid_columnconfigure(0, weight=1)
        area.grid_rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(area, bg=READER_BG, highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.roll = animation.Roll(self.canvas)
        self.vbar = ctk.CTkScrollbar(area, orientation="vertical", command=self.canvas.yview,
                                     button_color=C["card"], button_hover_color=C["card_hover"], fg_color=READER_BG)
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.hbar = ctk.CTkScrollbar(area, orientation="horizontal", command=self.canvas.xview,
                                     button_color=C["card"], button_hover_color=C["card_hover"], fg_color=READER_BG)
        self.hbar.grid(row=1, column=0, sticky="ew")
        self.vbar.grid_remove()                          # yalnızca gerçekten kaydırılacak bir şey varsa görünürler (bkz. _show)
        self.hbar.grid_remove()
        self.canvas.configure(yscrollcommand=self.vbar.set, xscrollcommand=self.hbar.set)

        # Sayfanın iki yanındaki yuvarlak oklar (tuvalin üstünde)
        arrow = dict(text="", width=46, height=46, corner_radius=23, fg_color=C["panel"], hover_color=C["maroon"],
                     bg_color=READER_BG, border_width=2, border_color=C["border"])
        self.prev_arrow = ctk.CTkButton(area, image=images.icon("chevron_left", 18, C["text"]), command=self.prev_page,
                                        **arrow)
        self.next_arrow = ctk.CTkButton(area, image=images.icon("chevron_right", 18, C["text"]),
                                        command=self.next_page, **arrow)
        # Sol üst: "Geri: sayfa N" (sayfa geçmişi yığını boş değilse görünür)
        self.back_button = ctk.CTkButton(area, text="", image=images.icon("back", 14, C["text"]), height=32,
                                         corner_radius=16, fg_color=C["panel"], hover_color=C["maroon"],
                                         bg_color=READER_BG, border_width=2, border_color=C["border"],
                                         font=font(12, "bold"), text_color=C["text"], command=self.go_back)
        # Sağ üst: son sayfada "Sıradaki: …" (okuma sırası kuyruğundan)
        self.next_comic_button = ctk.CTkButton(area, text="", image=images.icon("play", 14, C["text"]), height=32,
                                               corner_radius=16, fg_color=C["maroon"], hover_color=C["maroon_hover"],
                                               bg_color=READER_BG, font=font(12, "bold"), text_color=C["text"],
                                               compound="left", command=self.open_next_comic)
        # Sayfa numarası hapı (altta ortada). Oklar ve hap _place_overlays ile yerleştirilir.
        self.page_pill = ctk.CTkLabel(area, text="", font=font(12, "bold"), fg_color=C["maroon"], corner_radius=14,
                                      height=28, text_color=C["text"], bg_color=READER_BG)

        # ---- Alt çubuk: ilerleme, durum, kaydırıcı ----------------------------
        self.bottom = ctk.CTkFrame(self, fg_color=BAR_BG, corner_radius=0, height=52)
        self.bottom.pack(fill="x")
        self.progress = ctk.CTkProgressBar(self.bottom, height=3, corner_radius=0, fg_color=C["panel"],
                                           progress_color=C["red"])
        self.progress.pack(fill="x", side="top")
        self.status_label = ctk.CTkLabel(self.bottom, text="", font=font(11), text_color=C["muted"], anchor="w")
        self.status_label.pack(side="left", padx=16, pady=10)
        if self.doc.page_count > 1:
            self.slider = ctk.CTkSlider(self.bottom, from_=1, to=self.doc.page_count,
                                        number_of_steps=self.doc.page_count - 1, width=320, height=16,
                                        button_color=C["gold"], button_hover_color=C["gold_hover"],
                                        progress_color=C["red"], fg_color=C["panel"], command=self._on_slider)
            self.slider.pack(side="right", padx=16)
        else:
            self.slider = None
        self.key_hint = ctk.CTkLabel(self.bottom, text="← → sayfa  ·  Backspace geri  ·  +/- yakınlaştır  ·  F11 tam ekran  ·  "
                                                       "Esc çıkış", font=font(10), text_color=C["faint"])
        self.key_hint.pack(side="right", padx=10)
        for part in (self.bottom, self.status_label):
            tk.Misc.bind(part, "<Configure>", self._fit_hint, add="+")

        self.area.bind("<Configure>", self._on_resize)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", lambda event: self._point_at(self._zone(event.x)))
        self.canvas.bind("<Leave>", lambda _e: self._point_at(None))
        self.canvas.bind("<Double-Button-1>", self._on_double)

    def _fit_bar(self, event):
        """Üst çubuk pencereye sığar: dar pencerede sağdaki düğmelerin yalnızca simgesi kalır, başlık gerektiği kadar kısalır."""
        s = ui_scale(self)
        narrow = event.width < 1060 * s
        if narrow != self.narrow:
            self.narrow = narrow
            for button, text, width in ((self.fit_page_button, " Sayfa", 80), (self.fit_width_button, " Genişlik", 94),
                                        (self.fullscreen_button, " Tam Ekran", 110)):
                button.configure(text="" if narrow else text, width=36 if narrow else width)
            self.update_idletasks()
        room = event.width - self.tools.winfo_reqwidth() - self.center_group.winfo_reqwidth() - 210 * s
        width = measure(self, self.title_label._label.cget("font"))
        title = headline(self.data.comic_display_title(self.comic), self.comic)
        limit = len(title)
        while limit > 8 and width(truncate(title, limit)) > room:
            limit -= 1
        self.title_label.configure(text=truncate(title, limit))

    def _fit_hint(self, _event):
        """Tuş ipuçları, durum yazısı uzayıp yer kalmayınca yarım görünmektense gizlenir."""
        slider = self.slider.winfo_reqwidth() + 32 if self.slider is not None else 0
        room = self.bottom.winfo_width() - self.status_label.winfo_reqwidth() - slider - 32
        fits = room >= self.key_hint.winfo_reqwidth() + 20
        if fits != bool(self.key_hint.winfo_manager()):
            self.key_hint.pack(side="right", padx=10) if fits else self.key_hint.pack_forget()

    def _bind_keys(self):
        keys = {
            "<Left>": self.prev_page, "<Prior>": self.prev_page,
            "<Right>": self.next_page, "<Next>": self.next_page, "<space>": self.next_page,
            "<Home>": lambda: self.go_to(0, jump=True), "<End>": lambda: self.go_to(self.doc.page_count - 1, jump=True),
            "<BackSpace>": self.go_back,
            "<plus>": self.zoom_in, "<KP_Add>": self.zoom_in, "<equal>": self.zoom_in,
            "<minus>": self.zoom_out, "<KP_Subtract>": self.zoom_out,
            "<Key-0>": lambda: self.set_fit("page"), "<F11>": self.toggle_fullscreen, "<Escape>": self._on_escape,
        }
        for sequence, action in keys.items():
            self.bind(sequence, lambda event, a=action: self._key(event, a))

    def _key(self, event, action):
        """Sayfa numarası kutusuna yazı yazılırken ok/rakam tuşları sayfayı değiştirmesin."""
        if isinstance(event.widget, tk.Entry) and event.keysym not in ("Escape", "F11", "Prior", "Next"):
            return
        action()

    def _say(self, text, color=C["muted"]):
        """Alt çubuktaki durum yazısı."""
        self.status_label.configure(text=text, text_color=color)

    def _first_show(self):
        self._save_progress()
        if self.page > 0:
            self._say(f"Kaldığınız yerden devam ediyorsunuz: sayfa {self.page + 1}")
        try:
            self.lift()
            self.focus_force()
        except tk.TclError:
            pass

    # =================================================================
    # ÇİZİM
    # =================================================================
    def _space(self):
        """Sayfanın sığdırılacağı alan (kaydırma çubukları görünse de görünmese de aynıdır) ve kenarlarda bırakılan boşluklar."""
        width, height = self.area.winfo_width(), self.area.winfo_height()
        if width <= 1:                   # Pencere daha ekrana gelmedi: geldiğinde olacağı boy
            width = self._apply_window_scaling(self._current_width)
            height = self._apply_window_scaling(self._current_height) - self.toolbar.winfo_reqheight() - self.bottom.winfo_reqheight()
        # Kenarlarda oklar, altta sayfa numarası hapı için boşluk; tam ekranda sayfa olabildiğince büyük
        return max(width, 100), max(height, 100), 40 if self.fullscreen else 120, 70

    def _scale(self, page):
        """Sayfanın çizileceği ölçek: sığdırma biçimi × yakınlaştırma."""
        width, height, pad_x, pad_y = self._space()
        pw, ph = self.doc.page_size(page)
        fit_scale = (width - 2 * pad_x) / pw
        if self.fit_mode != "width":
            fit_scale = min(fit_scale, (height - pad_y) / ph)
        return max(0.05, fit_scale) * self.zoom

    def _render(self, top=False, center=False, patience=None):
        """Sayfayı gösterir (top: sayfanın başından, center: yatayda ortadan). Resmi daha çizilmediyse arayüz beklemez, resim
        gelince gösterilir. O ana kadar yakınlaştırılan sayfanın eldeki resmi gerilir; çevrilen sayfanın yerinde öncekisi durur."""
        if self._render_job:
            self.after_cancel(self._render_job)
            self._render_job = None
        self._to_top, self._to_center = self._to_top or top, self._to_center or top or center
        self._last_size = width, height = self._space()[:2]
        same_page = self.shown is not None and self.shown[0] == self.page
        if patience is None:
            patience = PATIENCE[same_page]
        try:
            scale = self._scale(self.page)
            image = self._sheet(self.page, scale, patience)
        except ComicOpenError as error:
            self._show_problem(str(error), width, height)
            return
        if image is not None:
            self.shown = (self.page, image)
            self._show(image)
            self._order_ahead()
            return
        if patience and same_page:
            self._show(strips.resize(self.shown[1], self.doc.drawn_size(self.page, scale), Image.BILINEAR))
        self._render_job = self.after(8, lambda: self._render(patience=0))

    def _show_problem(self, text, width, height):
        """Bozuk sayfanın yerinde nedeni yazar. (Önceki sayfa aşağı kaydırılmış olabilir: görünüm başa alınır.)"""
        self.shown = self._layout = None
        self.roll.stop()
        self.vbar.grid_remove()
        self.hbar.grid_remove()
        self.canvas.delete("all")
        self.canvas.configure(scrollregion=(0, 0, width, height))
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.canvas.create_text(width / 2, height / 2, text=text, fill=C["maroon"], font=canvas_font(self, 14, "bold"))
        self._place_overlays(width, height)
        self._order_ahead()

    def _sheet(self, page, scale, patience):
        """Sayfanın resmi; matbaa daha bitirmediyse None. Matbaa çalışmıyorsa sayfa burada çizilir."""
        key = (page, scale)
        if key not in self.sheets:
            if not page_press.ready():
                return self.doc.render(page, scale)
            for waiting in [other for other, job in self.sheets.items() if job.cancel()]:
                del self.sheets[waiting]         # önceden ısmarlanıp sırası gelmemiş sayfalar, görünecek sayfayı bekletmesin
            self.sheets[key] = page_press.order(self.doc.path, page, scale)
        try:
            return self.sheets[key].result(patience)
        except TimeoutError:
            return None
        except (OSError, EOFError):      # Matbaa beklenmedik biçimde kapandı
            del self.sheets[key]
            return self.doc.render(page, scale)

    def _order_ahead(self):
        """Sonraki iki ve önceki sayfa şimdiden ısmarlanır; artık gerekmeyen sayfalar sıradan ve bellekten çıkar."""
        wanted = {}
        for page in (self.page, self.page + 1, self.page - 1, self.page + 2):
            if 0 <= page < self.doc.page_count:
                try:
                    scale = self._scale(page)
                    width, height = self.doc.drawn_size(page, scale)
                except ComicOpenError:   # Bozuk sayfa: hatası, sayfaya gelince gösterilir
                    continue
                if page == self.page or width * height < AHEAD_LIMIT:
                    wanted[page, scale] = None
        for key in [key for key in self.sheets if key not in wanted]:
            self.sheets.pop(key).cancel()
        if page_press.ready():
            for page, scale in wanted:
                if (page, scale) not in self.sheets:
                    self.sheets[page, scale] = page_press.order(self.doc.path, page, scale)

    def _show(self, image):
        layout = self._space() + image.size
        if layout == self._layout:       # Aynı boyda bir sayfa aynı yere gelecek: yalnızca resmin içi değişir
            self._photo.paste(image)
        else:
            self._photo, self._layout = ImageTk.PhotoImage(image, master=self), layout
            self._lay_out(*layout)
        if self._to_top:
            self.roll.stop()
            self.canvas.yview_moveto(0)
        if self._to_center:              # Sayfa pencereden genişse soldan değil ortadan görünsün
            self.canvas.xview_moveto(self._middle)
        self._to_top = self._to_center = False

    def _lay_out(self, cw, ch, pad_x, pad_y, iw, ih):
        """Sayfa, gölgesi, kaydırma çubukları ve sayfanın yanındaki düğmeler."""
        canvas = self.canvas
        canvas.delete("all")
        # Kaydırma çubukları yalnızca gerçekten kaydırılacak bir şey varsa görünür; tuval o kadar küçülür
        wide, tall = iw > cw - 2 * pad_x + 2, ih > ch - pad_y + 2
        for bar, needed in ((self.hbar, wide), (self.vbar, tall)):
            if needed != bool(bar.winfo_manager()):
                bar.grid() if needed else bar.grid_remove()
        cw, ch = cw - tall * self.vbar.winfo_reqwidth(), ch - wide * self.hbar.winfo_reqheight()
        region_w, region_h = iw + 2 * pad_x if wide else cw, ih + pad_y if tall else ch
        x, y = region_w / 2, region_h / 2
        # Sayfanın arkasında baskıdaki gibi düz, kaydırılmış gölge
        canvas.create_rectangle(x - iw / 2 + 10, y - ih / 2 + 10, x + iw / 2 + 10, y + ih / 2 + 10, fill=C["border"],
                                outline="")
        canvas.create_image(x, y, image=self._photo, anchor="center")
        canvas.configure(scrollregion=(0, 0, region_w, region_h))
        self._middle = (region_w - cw) / 2 / region_w
        self._place_overlays((cw - iw) / 2, (ch - ih) / 2)

    def _place_overlays(self, side_gap, bottom_gap):
        """Oklar ve sayfa numarası yalnızca sayfanın ÜSTÜNE binmiyorlarsa gösterilir
        (genişliğe sığdır / yakınlaştırma modunda sayfa kenarlara kadar uzanır; o zaman
        kenara tıklamak ve araç çubuğu kullanılır)."""
        s = ui_scale(self)                       # CTk düğmeleri arayüz ölçeğiyle büyür
        if side_gap >= 82 * s:
            self.prev_arrow.place(relx=0.0, rely=0.5, x=22, anchor="w")
            self.next_arrow.place(relx=1.0, rely=0.5, x=-36, anchor="e")
        else:
            self.prev_arrow.place_forget()
            self.next_arrow.place_forget()
        if bottom_gap >= 32 * s:
            self.page_pill.place(relx=0.5, rely=1.0, y=-6, anchor="s")
        else:
            self.page_pill.place_forget()

    def _schedule_render(self, delay):
        """Pencerenin boyu değişti: sayfa biraz sonra yeni boyunda gösterilir (köşeden çekilirken her adımda çizilmesin)."""
        if self._render_job:
            self.after_cancel(self._render_job)
        self._render_job = self.after(delay, lambda: self._render(patience=PATIENCE[True]))

    def _on_resize(self, event):
        if self._last_size != (event.width, event.height):
            self._schedule_render(30)

    def _update_controls(self):
        total = self.doc.page_count
        self.page_entry.delete(0, "end")
        self.page_entry.insert(0, str(self.page + 1))
        self.zoom_label.configure(text=f"%{int(round(self.zoom * 100))}")
        self._number()
        self.subtitle_label.configure(text=f"Sayfa {self.page + 1} / {total}  ·  %{int((self.page + 1) / total * 100)} "
                                           "okundu")
        self.progress.set((self.page + 1) / total)
        if self.slider is not None:
            self.slider.set(self.page + 1)
        for mode, b in (("page", self.fit_page_button), ("width", self.fit_width_button)):
            b.configure(fg_color=C["panel"] if self.fit_mode == mode else "transparent")
        # İlk/son sayfada ilgili ok soluklaşır
        self.prev_arrow.configure(state="disabled" if self.page == 0 else "normal")
        self.next_arrow.configure(state="disabled" if self.page >= total - 1 else "normal")
        self._update_corner_buttons()

    def _number(self):
        self.page_pill.configure(text=f"  {self.page + 1} / {self.doc.page_count}  ")

    def _update_corner_buttons(self):
        """Sol üst "Geri" ve sağ üst "Sıradaki" düğmelerini gösterir/gizler."""
        if self.jumps.is_empty():
            self.back_button.place_forget()
        else:
            target = self.jumps.peek() + 1                       # [STACK] PEEK: POP yapınca gidilecek sayfa
            self.back_button.configure(text=f" Geri: sayfa {target}  ({len(self.jumps)})")
            self.back_button.place(x=16, y=12, anchor="nw")
        last_page = self.page >= self.doc.page_count - 1
        self.next_comic = self.data.next_to_read(exclude=self.comic["id"]) if last_page else None   # [QUEUE]
        if self.next_comic:
            self.next_comic_button.configure(
                text=f" Sıradaki: {truncate(self.data.comic_display_title(self.next_comic), 28)}")
            self.next_comic_button.place(relx=1.0, x=-16, y=12, anchor="ne")
        else:
            self.next_comic_button.place_forget()

    # =================================================================
    # SAYFA GEZİNME
    # =================================================================
    def go_to(self, index, jump=False):
        """index sayfasına gider. jump=True: bu bir ATLAMA (sayfa numarası, kaydırıcı, Home/End);
        bulunduğun sayfa geçmiş yığınına PUSH edilir, "Geri" ile buraya dönülebilir."""
        index = max(0, min(index, self.doc.page_count - 1))
        if index == self.page:
            self._update_controls()
            return
        if jump and self.jumps.peek() != self.page:
            self.jumps.push(self.page)                           # [STACK] PUSH: atlamadan önceki sayfa
        self.page = index
        self._update_controls()
        hasty, self._last_turn = time.time() - self._last_turn < .15, time.time()        # tuş basılı: sayfalar hızla geçiyor
        self._render(top=True, patience=0 if hasty else None)
        self._save_progress()

    def next_page(self):
        if self.page >= self.doc.page_count - 1:
            self._say("Son sayfadasınız.")
            return
        self.go_to(self.page + 1)

    def prev_page(self):
        if self.page == 0:
            self._say("İlk sayfadasınız.")
            return
        self.go_to(self.page - 1)

    def go_back(self):
        """Sayfa geçmişinde geri: yığının üstündeki sayfaya döner (POP). Geri dönüş yeni bir atlama sayılmaz."""
        if self.jumps.is_empty():
            self._say("Geri dönülecek sayfa yok (önce bir sayfaya atlayın).")
            return
        target = self.jumps.pop()                                # [STACK] POP: en son atlamadan önceki sayfa
        self.go_to(target)
        self._say(f"Geri dönüldü: sayfa {target + 1}  ·  geçmişte {len(self.jumps)} atlama kaldı")

    def open_next_comic(self):
        """Okuma sırasındaki (QUEUE) sıradaki çizgi romanı açar. Okumaya başlanınca o kayıt sıradan çıkar."""
        if not self.next_comic:
            return
        comic_id, app = self.next_comic["id"], self.app
        # Bu pencere kapanacağı için açma işi ana pencereye bırakılır (düğmenin kendi olayı bitsin)
        app.after(10, lambda: app.open_reader(comic_id))

    def _on_page_entry(self, _event=None):
        text = self.page_entry.get().strip()
        if text.isdecimal() and 1 <= int(text) <= self.doc.page_count:
            self.go_to(int(text) - 1, jump=True)
            self.canvas.focus_set()
        else:
            self.bell()
            self._say(f"Geçerli bir sayfa numarası girin (1 - {self.doc.page_count}).")
            self._update_controls()

    def _on_slider(self, value):
        if self._slider_job:
            self.after_cancel(self._slider_job)
        self._slider_job = self.after(150, lambda: self.go_to(int(round(value)) - 1, jump=True))

    # ---- Fare: sürükleyerek gez, kenara tıklayarak sayfa çevir -------------
    def _zone(self, x):
        width = max(1, self.canvas.winfo_width())
        if x < width * EDGE_ZONE:
            return "prev"
        if x > width * (1 - EDGE_ZONE):
            return "next"
        return None

    def _on_press(self, event):
        self.roll.stop()
        self._press = (event.x, event.y, False)
        self.canvas.scan_mark(event.x, event.y)

    def _on_drag(self, event):
        if self._press and abs(event.x - self._press[0]) + abs(event.y - self._press[1]) > 4:
            self._press = (self._press[0], self._press[1], True)
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_release(self, event):
        press, self._press = self._press, None
        if press and not press[2]:                    # Sürüklemeden tıklandıysa: kenar bölgesi sayfa çevirir
            zone = self._zone(event.x)
            if zone == "prev":
                self.prev_page()
            elif zone == "next":
                self.next_page()

    def _on_double(self, event):
        """Sayfanın ortasına çift tıklamak sığdırma biçimini değiştirir; kenarına art arda tıklamak sayfa çevirmeyi sürdürür."""
        if self._zone(event.x):
            self._on_press(event)
        else:
            self.set_fit("width" if self.fit_mode == "page" else "page")

    def _point_at(self, zone):
        """İmleç ve oklar, tıklanınca ne olacağını gösterir. Fare durmadan kıpırdar: yalnızca değişen yenilenir."""
        cursor = "hand2" if zone else "fleur" if self.zoom > 1 or self.fit_mode == "width" else ""
        lit = zone if self.page != {"prev": 0, "next": self.doc.page_count - 1}.get(zone) else None
        if (cursor, lit) != self._pointed:
            self._pointed = cursor, lit
            self.canvas.configure(cursor=cursor)
            for arrow, side in ((self.prev_arrow, "prev"), (self.next_arrow, "next")):
                arrow.configure(fg_color=C["maroon"] if side == lit else C["panel"])

    def _on_wheel(self, event):
        if event.state & 0x0004:                              # Ctrl basılıysa yakınlaştır
            self.zoom_in() if event.delta > 0 else self.zoom_out()
            return
        top, bottom = self.canvas.yview()
        if top <= 0.0 and bottom >= 1.0:                     # Sayfa ekrana sığıyor: sayfa çevir
            if time.time() - self._last_wheel_turn > 0.35:
                self._last_wheel_turn = time.time()
                self.next_page() if event.delta < 0 else self.prev_page()
            return
        self.roll.step(-WHEEL if event.delta > 0 else WHEEL)

    def _save_progress(self):
        """Okuma konumunu kaydeder: [Okuma Geçmişi] data/db/user.json"""
        try:
            finished = self.data.update_reading_progress(self.comic["id"], self.page + 1, self.doc.page_count)
        except (ValueError, OSError) as error:
            self._say(f"Konum kaydedilemedi: {error}")
            return
        if finished:
            text = "Tebrikler! Çizgi roman tamamlandı ve 'Okundu' olarak işaretlendi."
            upcoming = self.data.next_to_read(exclude=self.comic["id"])                     # [QUEUE]
            if upcoming:
                text += f"  Okuma sıranda sıradaki: {self.data.comic_display_title(upcoming)}"
            self._say(text, C["green"])
        else:
            self._say(f"Sayfa {self.page + 1} / {self.doc.page_count}  ·  konum kaydedildi")

    # =================================================================
    # YAKINLAŞTIRMA VE TAM EKRAN
    # =================================================================
    def zoom_in(self):
        bigger = [z for z in ZOOM_STEPS if z > self.zoom + 0.001]
        if bigger:
            self.zoom = bigger[0]
            self._update_controls()
            self._render(center=True)

    def zoom_out(self):
        smaller = [z for z in ZOOM_STEPS if z < self.zoom - 0.001]
        if smaller:
            self.zoom = smaller[-1]
            self._update_controls()
            self._render(center=True)

    def set_fit(self, mode):
        self.fit_mode = mode
        self.zoom = 1.0
        self._update_controls()
        self._render(top=True)

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        self.attributes("-fullscreen", self.fullscreen)
        if self.fullscreen:                           # Tam ekranda yalnızca sayfa kalsın
            self.toolbar.pack_forget()
            self.bottom.pack_forget()
            self.page_pill.configure(text="  Tam ekran: çıkmak için Esc ya da F11  ")
            self.after(2600, self._number)            # ipucu kalkar, sayfa numarası geri gelir
        else:
            self.toolbar.pack(fill="x", before=self.area)
            self.bottom.pack(fill="x", after=self.area)
            self._number()
        self._schedule_render(60)

    def _on_escape(self):
        if self.fullscreen:
            self.toggle_fullscreen()
        else:
            self.close()

    def close(self):
        self.withdraw()                               # Pencere hemen kaybolur; parçaları görünmeden silinir
        for job in (self._render_job, self._slider_job):
            if job:
                self.after_cancel(job)
        for job in self.sheets.values():
            job.cancel()
        page_press.release()
        self.doc.close()
        callback = self.on_close
        self.destroy()
        if callback:
            callback()
