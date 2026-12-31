"""
main_window.py — Ana pencere. Menü çubuğu yoktur: pencerenin tamamı 3B bir dedektif ofisidir (office.py).

    Oda  --(eşyaya tıkla: kamera uçar)-->  Bölüm  --(Esc ya da "Odaya dön")-->  Oda

Sayfalar ilk açıldıklarında bir kez oluşturulur ve önbellekte tutulur. Her bölüm kendi eşyasının renk
takımıyla (kâğıt, atari, kara tahta, metal) açılır; gizli Doom sayfası bütün pencerenin temasını değiştirir.
"""

import logging
import tkinter as tk
import traceback
from tkinter import messagebox

import customtkinter as ctk

from app import config
from app.core import courtesy, images, page_press
from app.core.comic_reader import ComicDocument, ComicOpenError
from app.core.data_manager import DataManager
from app.data_structures.stack import Stack
from app.ui import animation, performance, print_ui, warmup
from app.ui.doom_intro import DoomIntro
from app.ui.office import Finder, Flight, RoomPage, film, hang_tag
from app.ui.pages.arcade import ArcadePage
from app.ui.pages.collection import CollectionPage
from app.ui.pages.comicverse import ComicVersePage
from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.data_structures_page import DataStructuresPage
from app.ui.pages.doom_page import DoomPage
from app.ui.pages.event_files import EventFilesPage
from app.ui.pages.investigation import InvestigationPage
from app.ui.pages.library import LibraryPage
from app.ui.pages.reading_history import ReadingHistoryPage
from app.ui.pages.relationship_map import RelationshipMapPage
from app.ui.pages.settings import SettingsPage
from app.ui.reader_window import ReaderWindow
from app.ui.widgets import canvas_font, font, look, set_caption_color, size_window, ui_scale

log = logging.getLogger(__name__)
C = config.COLORS
ROOM, GLITCH_KEY = "room", "doom"

# [VERİ YAPISI: DICTIONARY] bölüm anahtarı -> sayfa sınıfı. Anahtarlar odadaki eşyalarla aynıdır
# (bkz. office.ROOM_TAGS ve tools/ofis3d/uret.py OBJECTS).
PAGES = {
    ROOM: RoomPage, "dashboard": DashboardPage, "comicverse": ComicVersePage, "library": LibraryPage,
    "investigation": InvestigationPage, "relationship_map": RelationshipMapPage, "events": EventFilesPage,
    "history": ReadingHistoryPage, "collection": CollectionPage, "arcade": ArcadePage,
    "data_structures": DataStructuresPage, "settings": SettingsPage,
    GLITCH_KEY: DoomPage,                # Gizli giriş (easter egg): odadaki yayını bozuk televizyon
}

# Varsayılan tema (Doom sayfası kendi temasını push_theme ile uygular)
DEFAULT_THEME = {
    "name": "default", "bg": "#1B1310", "accent": "#FFCE1F", "title": "#FAF4E3", "text": "#FAF4E3", "muted": "#B9AC93",
    "faint": "#8A7C66", "window_title": f"{config.APP_NAME} — Dedektif Ofisi",
    "caption": "#1B1310", "caption_text": "#FAF4E3",          # Windows 11 başlık çubuğu: odanın karanlığı
}


class DoomBar(tk.Canvas):
    """Yalnızca Doom sayfasında görünen üst şerit: çıkış etiketi ve sayfanın adı."""

    def __init__(self, master, app):
        self.app, self.photos = app, []
        super().__init__(master, height=int(64 * ui_scale(app)), highlightthickness=0, bd=0)
        self.bind("<Configure>", lambda _e: self.redraw())

    def redraw(self):
        s, theme = ui_scale(self.app), self.app.theme
        self.delete("all")
        self.configure(bg=theme["bg"], height=int(64 * s))
        from PIL import ImageTk
        tag = ImageTk.PhotoImage(hang_tag("Odaya dön", 14 * s, (18, 53, 34), hint="Esc", color=(230, 239, 232)), master=self)
        self.photos = [tag]
        item = self.create_image(16 * s, 32 * s, anchor="w", image=tag)
        self.tag_bind(item, "<Button-1>", lambda _e: self.app.go_room())
        self.tag_bind(item, "<Enter>", lambda _e: self.configure(cursor="hand2"))
        self.tag_bind(item, "<Leave>", lambda _e: self.configure(cursor=""))
        x = 34 * s + tag.width()
        self.create_text(x, 24 * s, anchor="w", text=DoomPage.TITLE, fill=theme["title"], font=canvas_font(self, 24, "bold", "title"))
        self.create_text(x, 48 * s, anchor="w", text=DoomPage.SUBTITLE, fill=theme["muted"], font=canvas_font(self, 11))


class MainWindow(ctk.CTk):
    def __init__(self, data, defer_page=False):
        """defer_page=True: pencere hemen görünür, açılış sayfası ardından kurulur (program böyle başlar)."""
        performance.enable()
        images.SQUARE = True
        images.new_window()
        print_ui.enable()                        # Keskin köşeler ve baskı paleti
        print_ui.set_palette("kagit")
        # Settings > Arayüz boyutu. Pencereden ÖNCE verilir: sonra verilirse CTk pencereyi bir saniye boyunca küçük boyda kilitler
        ctk.set_widget_scaling(data.setting("ui_scale"))
        super().__init__(fg_color=DEFAULT_THEME["bg"])
        self.data = data
        self.title(DEFAULT_THEME["window_title"])
        icon = images.ensure_app_icon()          # Pencere ve görev çubuğu simgesi
        if icon:
            try:
                self.iconbitmap(icon)
            except tk.TclError:
                pass                             # Simge yüklenemezse varsayılan simge kalır
        size_window(self, *config.WINDOW_SIZE, *config.WINDOW_MIN)

        self.pages = {}            # anahtar -> oluşturulmuş sayfa (önbellek)
        self.page_classes = dict(PAGES)
        self.current_key = None
        self._toast_job = None
        self._toast_anim = None    # Bildirimin kayma animasyonu (Tween)
        self._wipe_anim = None     # Bölümden bölüme geçiş perdesi (Tween)
        self._flight = None        # Süren kamera uçuşu
        self.finder = None         # Açık arama kutusu (büyüteç)
        self.chore = None          # Süren uzun dosya işi (kopyalama, yedekleme; bkz. chore.py)
        self.reader = None         # Açık okuyucu penceresi (aynı anda bir tane)
        self.intro = None          # Oynayan Doom introsu (DoomIntro)
        self.theme = DEFAULT_THEME
        # [VERİ YAPISI: STACK] Tema yığını: bir sayfa kendi temasını uygularken eski tema
        # PUSH edilir; sayfadan çıkınca POP edilip geri yüklenir (bkz. push_theme / pop_theme).
        self.theme_stack = Stack()

        # Not: Burada bilerek sade tk.Frame kullanılır. Bir CTkFrame'in rengi değişince içindeki BÜTÜN
        # sayfaların bütün parçaları yeniden boyanır (saniyeler sürer); tk.Frame'de yalnızca kendisi boyanır.
        self.page_container = tk.Frame(self, bg=DEFAULT_THEME["bg"], bd=0, highlightthickness=0)
        self.page_container.place(x=0, y=0, relwidth=1, relheight=1)
        self.page_container.grid_columnconfigure(0, weight=1)
        self.page_container.grid_rowconfigure(1, weight=1)
        self.doom_bar = DoomBar(self.page_container, self)
        self._apply_theme(DEFAULT_THEME)
        self.after(50, lambda: set_caption_color(self, self.theme["caption"], self.theme["caption_text"]))

        warmup.watch(self)
        self.backstage = None      # Bölümleri arka planda hazırlayan kulis (yalnızca program gerçekten çalışırken)
        self.building = False      # Şu anda görünmeden kurulan bir bölüm var mı? (bkz. warmup.behind)
        self.bind("<Alt-Left>", lambda _e: self._shortcut_back())
        self.bind("<Escape>", lambda _e: self._escape())
        self.bind("<Control-f>", lambda _e: self.open_finder())
        if defer_page:
            self.after(1, lambda: self.current_key or self.show_page(self.data.setting("start_page")))
            self.backstage = warmup.Backstage(self)
        else:
            self.show_page(self.data.setting("start_page"))  # Settings > Açılış sayfası
        self._show_warnings(600)

    def _show_warnings(self, delay):
        """Veri dosyalarında onarılan bir sorun varsa kullanıcıya bildirir."""
        if self.data.warnings:
            self.after(delay, lambda: messagebox.showwarning(
                "Veri uyarısı", "\n\n".join(self.data.warnings), parent=self))

    # =================================================================
    # ODA İLE BÖLÜMLER ARASINDA GEÇİŞ
    # =================================================================
    def show_page(self, key, **kwargs):
        """İstenen bölümü gösterir. kwargs sayfanın on_show metoduna iletilir
        (ör. show_page("comicverse", character_id="batman")). Odadan çıkarken ve odaya dönerken kamera uçar."""
        if key not in self.page_classes:
            return
        if self._flight is not None:               # Uçuş sürerken yeni bir istek: öncekini hemen bitir
            self._flight.finish()
        leaving, entering = self.current_key == ROOM and key != ROOM, key == ROOM and self.current_key not in (None, ROOM)
        target = key if leaving else self.current_key
        can_fly = (leaving or entering) and self.winfo_viewable() and animation.enabled(self) and Flight.available(target)
        if can_fly:
            if leaving and self.backstage:
                self.backstage.hurry(key)
            self._flight = Flight(self, target, lambda: self._arrive(key, kwargs), reverse=entering)
        else:
            self._switch(key, kwargs)
            if not leaving and not entering and self._changed:
                self._page_wipe()

    def _arrive(self, key, kwargs):
        self._flight = None
        self._switch(key, kwargs)

    def _switch(self, key, kwargs):
        self._changed = bool(self.current_key) and self.current_key != key
        if self._changed:
            old = self.pages[self.current_key]
            old.grid_remove()
            self.focus_set()                         # basılan tuşlar artık görünmeyen sayfaya gitmesin
            if hasattr(old, "on_hide"):              # Ör. Doom sayfası kendi temasını geri alır
                old.on_hide()
        images.SQUARE = key != GLITCH_KEY            # Keskin köşeler Doom sayfasında kapalı (kendi görünümü var)
        page = self.page(key)
        print_ui.set_palette(getattr(page, "PALETTE", "kagit"))
        if key == GLITCH_KEY:
            self.doom_bar.grid(row=0, column=0, sticky="ew")
        else:
            self.doom_bar.grid_remove()
        page.grid()
        page.tkraise()
        self.current_key = key
        page.on_show(**kwargs)                       # (Doom sayfası burada temasını uygular)
        warmup.touched(self)
        if self.backstage:
            self.backstage.done(key)                 # kullanıcı bölümü kendisi açtı: arkada kurulması gerekmez
        if key != ROOM:
            self.after(500, self._ready_return, key)

    def _ready_return(self, key):
        """Odaya dönüş uçuşunun kareleri, bölüm gösterildikten biraz sonra açılır (buraya uçarak gelindiyse zaten hazırdır)."""
        if self.current_key == key and self._flight is None and animation.enabled(self) and Flight.available(key):
            film(key, (self.winfo_width(), self.winfo_height()))

    def page(self, key):
        """Bölümün sayfası. İlk istenişte kurulur ve yeri ayrılır; ekrana _switch getirir."""
        if key not in self.pages:
            page_class = self.page_classes[key]
            print_ui.set_palette(getattr(page_class, "PALETTE", "kagit"))
            with look(key != GLITCH_KEY):            # (Doom sayfası, odaya bakılırken de kurulabilir: bkz. warmup.Backstage)
                page = self.pages[key] = page_class(self.page_container, self)
            page.grid(row=1, column=0, sticky="nsew")
            page.grid_remove()
            print_ui.set_palette(self.current_palette())
        return self.pages[key]

    def current_palette(self):
        return getattr(self.page_classes.get(self.current_key), "PALETTE", "kagit")

    def go_room(self):
        self.show_page(ROOM)

    def _escape(self):
        """Esc: önce açık arama, sonra bölümün içindeki ayrıntı, en sonda oda."""
        if self.finder is not None:
            self.finder.close()
        elif self.intro is None and self._flight is None and self.current_key not in (None, ROOM):
            page = self.pages[self.current_key]
            if not (hasattr(page, "escape") and page.escape()):
                self.go_room()

    def _shortcut_back(self):
        page = self.pages.get(self.current_key)
        if isinstance(page, ComicVersePage):
            page.go_back()

    def open_finder(self):
        """Büyüteç: karakter, çizgi roman ve olay arama."""
        if self.finder is None and self.intro is None:
            print_ui.set_palette("kagit")
            self.finder = Finder(self, self._finder_closed)

    def _finder_closed(self):
        self.finder = None
        print_ui.set_palette(self.current_palette())

    def refresh_footer(self):
        """Veri değişti. (Eski tasarımda menünün altındaki sayılar vardı; odada gösterilen sayılar sayfalar
        açılırken okunduğu için burada yapılacak iş yok. Sayfalar bu adı çağırmaya devam eder.)"""

    # =================================================================
    # TEMA (Doom sayfası) — [VERİ YAPISI: STACK]
    # =================================================================
    def push_theme(self, theme):
        """Yeni temayı uygular; eski tema yığına PUSH edilir."""
        self.theme_stack.push(self.theme)
        self._apply_theme(theme)

    def pop_theme(self):
        """Yığının üstündeki (bir önceki) temayı POP edip geri yükler."""
        if not self.theme_stack.is_empty():
            self._apply_theme(self.theme_stack.pop())

    def _apply_theme(self, theme):
        self.theme = theme
        try:
            tk.Frame.configure(self.page_container, bg=theme["bg"])
            if theme["name"] != "default":
                self.doom_bar.redraw()
            self.title(theme["window_title"])
        except tk.TclError:
            return
        set_caption_color(self, theme.get("caption"), theme.get("caption_text"))

    # =================================================================
    # GİZLİ GİRİŞ: INTRO
    # =================================================================
    def open_doom(self, intro=True):
        """Bozuk televizyona tıklanınca: kamera ekrana uçar, intro oynar, sayfa arkada (perde altında) kurulur,
        intro bitince teması değişmiş pencere ortaya çıkar."""
        if self.intro is not None:
            return
        if not intro:
            self.show_page(GLITCH_KEY)
            return
        if self.current_key == ROOM and self.winfo_viewable() and animation.enabled(self) and Flight.available(GLITCH_KEY) \
                and self._flight is None:
            if self.backstage:
                self.backstage.hurry(GLITCH_KEY)
            self._flight = Flight(self, GLITCH_KEY, self._start_intro)
        else:
            self._start_intro()

    def _start_intro(self):
        self._flight = None
        self.intro = DoomIntro(self, on_done=self._intro_done)
        self._switch(GLITCH_KEY, {})               # İntronun arkasında kurulsun
        if self.intro is not None:
            self.intro.lift()
            self.intro.begin()                     # Sayfa hazır: intro şimdi başlasın

    def _intro_done(self):
        self.intro = None
        if self.current_key != GLITCH_KEY:
            self.show_page(GLITCH_KEY)

    def _page_wipe(self):
        """Bir bölümden diğerine doğrudan geçilince: karanlık bir perde sağa kayarak çekilir (~0,2 sn).
        Perde, sayfa ilk kez kurulurken oluşan yerleşim titremesini de gizler. Ayarlardan kapatılabilir."""
        if not animation.enabled(self):
            return
        if self._wipe_anim:
            self._wipe_anim.cancel(finish=True)
        curtain = tk.Canvas(self.page_container, bg=self.theme["bg"], highlightthickness=0, bd=0)
        curtain.place(relx=0, rely=0, relwidth=1, relheight=1)
        tk.Misc.tkraise(curtain)
        curtain.create_rectangle(0, 0, 6, 4000, fill=self.theme["accent"], width=0)
        self.update_idletasks()                    # Yeni sayfanın yerleşimi perdenin arkasında bitsin

        def done():
            curtain.destroy()
            self._wipe_anim = None
        self._wipe_anim = animation.tween(curtain, 0.22, lambda t: curtain.place_configure(relx=1.02 * t), done,
                                          animation.ease_in_out_cubic)

    # =================================================================
    # OKUYUCU
    # =================================================================
    def open_reader(self, comic_id, from_start=False):
        """Çizgi romanı okuyucu penceresinde açar. Varsayılan olarak kaldığı
        sayfadan devam eder; from_start=True ise 1. sayfadan başlar."""
        comic = self.data.get_comic(comic_id)
        path = self.data.comic_file_path(comic)
        if path is None:
            messagebox.showinfo("Okunabilir dosya yok",
                                "Bu kayıt bir yer tutucudur veya dosyası bulunamadı; okuyucuda açılamaz.",
                                parent=self)
            return
        try:
            document = ComicDocument(path)
        except ComicOpenError as error:
            messagebox.showerror("Çizgi roman açılamadı", str(error), parent=self)
            return
        if self.reader is not None and self.reader.winfo_exists():
            self.reader.close()
        start = 0 if from_start else self.data.resume_page(comic_id) - 1
        self.reader = ReaderWindow(self, comic, document, start, on_close=self._on_reader_closed)

    def _on_reader_closed(self):
        """Okuyucu kapanınca ilerleme bilgisi gösteren sayfayı tazele."""
        self.reader = None
        if self.current_key in ("library", "history", "dashboard", "collection"):
            self.pages[self.current_key].on_show()

    def close_reader(self, comic_id=None):
        """Açık okuyucuyu kapatır (geri yükleme, sıfırlama, silme öncesi: dosya serbest kalsın). comic_id verilirse yalnızca o
        çizgi roman okunuyorsa kapatır."""
        if self.reader is not None and comic_id in (None, self.reader.comic["id"]):
            if self.reader.winfo_exists():
                self.reader.close()
            self.reader = None
        page_press.release(wait=True)

    def expect_reader(self, comic_id):
        """Çizgi romanın dosyasına bakılıyor, birazdan okunabilir: ilk gösterilecek sayfanın resmi matbaada şimdiden açılır."""
        path = self.data.comic_file_path(self.data.get_comic(comic_id))
        if path and self.reader is None and page_press.ready():
            page_press.order(path, self.data.resume_page(comic_id) - 1, 1)
            self.after(60_000, lambda: self.reader is None and page_press.release())     # okunmadıysa dosya açık kalmasın

    # =================================================================
    # AYARLAR: ARAYÜZ BOYUTU VE VERİLERİ YENİDEN YÜKLEME
    # =================================================================
    def rebuild_pages(self, key=None, scale=None):
        """Önbellekteki bütün sayfaları silip istenen sayfayı yeniden kurar.
        scale verilirse arayüz boyutu da değişir (sayfalar silindikten sonra:
        böylece ölçek değişimi az sayıda widget'ı etkiler ve hızlı olur)."""
        key = key or self.current_key or ROOM
        if self._flight is not None:
            self._flight.finish()
        current = self.pages.get(self.current_key)
        if current is not None and hasattr(current, "on_hide"):
            current.on_hide()                        # Ör. Doom teması geri alınsın
        for page in self.pages.values():
            page.destroy()
        self.pages.clear()
        for name in ("configure", "config"):         # CTk her sayfada bunları yeniden sarar: zincir, silinen sayfaları bellekte tutar
            vars(self.page_container).pop(name, None)
        self.current_key = None
        if scale is not None:
            ctk.set_widget_scaling(scale)
            self.update_idletasks()
        self.show_page(key)
        if self.backstage:
            self.backstage.restart()

    def apply_ui_scale(self, value):
        """Settings > Arayüz boyutu."""
        self.rebuild_pages(scale=value)

    def reload_data(self, key=None, data=None):
        """Yedekten geri yükleme veya sıfırlamadan sonra: veriler diskten yeniden
        okunur (dört veri yapısı yeniden kurulur) ve bütün sayfalar yenilenir.
        data: yan iş parçacığında okunduysa yeni DataManager."""
        self.close_reader()
        self.data = data or DataManager()
        images.clear_cache()
        self.rebuild_pages(key, scale=self.data.setting("ui_scale"))   # yedekteki ayar da gelir
        self._show_warnings(300)

    def destroy(self):
        page_press.stop()
        courtesy.stop()
        if self.intro is not None:                   # Doom introsu oynarken kapatıldı: videonun sesi sürmesin
            self.intro.on_done = None
            self.intro.finish()
        for job in self.tk.splitlist(self.tk.call("after", "info")):
            self.tk.call("after", "cancel", job)     # Bekleyen zamanlayıcılar silinmiş parçaları çağırmasın
        for page in self.pages.values():
            page.destroy()                           # (bölümler kendi işlerini Tk parçaları dururken bitirir)
        super().destroy()

    # =================================================================
    # BİLDİRİM (TOAST) VE HATA YÖNETİMİ
    # =================================================================
    def toast(self, message, kind="info"):
        """Sağ altta 2.5 saniyeliğine küçük bir bildirim gösterir."""
        paper = config.PALETTES["kagit"]
        styles = {"info": ("#FAF4E3", "info", paper["muted"]), "success": ("#CFEBD3", "check", paper["green"]),
                  "error": (paper["maroon"], "warning", paper["red"])}
        color, icon_name, icon_color = styles.get(kind, styles["info"])
        if getattr(self, "_toast", None) is None:
            self._toast = ctk.CTkLabel(self, text="", font=font(13, "bold"), corner_radius=0, height=44, compound="left")
            tk.Frame.configure(self._toast, highlightthickness=2, highlightbackground=paper["border"])
        self._toast.configure(text=f"  {message}    ", fg_color=color, text_color=paper["text"], bg_color=color,
                              image=images.icon(icon_name, 16, icon_color))
        self._toast.lift()
        if self._toast_anim:
            self._toast_anim.cancel()
        if self._toast_job:
            self.after_cancel(self._toast_job)
        if animation.enabled(self):
            # Alttan hafif bir yaylanmayla kayarak gelir
            self._toast_anim = animation.tween(
                self._toast, 0.35, lambda t: self._toast.place(relx=0.985, rely=1.08 - 0.105 * t, anchor="se"),
                easing=lambda t: animation.ease_out_back(t, 1.4))
        else:
            self._toast.place(relx=0.985, rely=0.975, anchor="se")
        self._toast_job = self.after(2600, self._hide_toast)

    def _hide_toast(self):
        """Bildirimi aşağı kaydırarak gizler."""
        self._toast_job = None
        if not animation.enabled(self):
            self._toast.place_forget()
            return
        self._toast_anim = animation.tween(
            self._toast, 0.25, lambda t: self._toast.place(relx=0.985, rely=0.975 + 0.105 * t, anchor="se"),
            self._toast.place_forget, animation.ease_in_cubic)

    def report_callback_exception(self, exc_type, exc_value, exc_tb):
        """Arayüzde beklenmeyen bir hata olursa program kapanmaz; hata günlüğe
        yazılır ve kullanıcıya anlaşılır bir mesaj gösterilir."""
        log.error("Beklenmeyen hata:\n%s", "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
        try:
            messagebox.showerror(
                "Beklenmeyen hata",
                f"Bir işlem tamamlanamadı:\n{exc_value}\n\nProgram çalışmaya devam ediyor. "
                f"Ayrıntılar data/logs/app.log dosyasına yazıldı.", parent=self)
        except tk.TclError:
            pass
