"""
performance.py — Arayüzü hızlandıran düzeltmeler (CustomTkinter'ın üstüne uygulanır).

CustomTkinter güzel görünür ama binlerce parçalı sayfalarda yavaştır. Ölçerek bulunan nedenler:

  1) Her çerçeve ve yazının arkasında, düz renkli ya da saydam olsa bile ayrı bir tuval (Canvas) çizilir.
     -> Yuvarlak köşesi ve kenarlığı olmayan parçalarda tuval gizlenir; zemini Tk'nin kendisi boyar.
  2) Kaydırma çubuğu her çiziminde bütün yerleşimi baştan hesaplatır (update_idletasks).
     -> Bu çağrı kaldırıldı.
  3) Parçalar bir LİSTEDE tutulur; biri silinirken bütün liste taranır: n parçayı silmek O(n²).
     -> [VERİ YAPISI: DICTIONARY] Listenin yerine sözlük kullanılır; silme O(1) olur.
  4) Önbellekteki resimler, silinmiş parçaları hatırlamaya devam eder (bellek sızıntısı).
     -> Parça silinirken resimdeki kaydı da silinir.
  5) Yuvarlak köşeler iki kez çizilir: önce parça oluşurken tahmini boyutta, sonra gerçek boyutta.
     -> İlk çizim, parça ekrana yerleşip gerçek boyutu belli olana kadar ertelenir; boyutu değişmeyen
        şekil yeniden çizilmez.
  6) Sistem teması saniyede 33, ekran ölçeği 10 kez denetlenir.
     -> Aralıklar seyrekleştirildi (tema zaten sabittir).
  7) Windows'un zamanlayıcısı 15,6 ms'lik adımlarla çalışır: "8 ms sonra çağır" en erken 15,6 ms sonra olur ve
     animasyonlar tekler.
     -> Program açıkken zamanlayıcı 1 ms'ye ayarlanır (Windows bunu simge durumundaki pencerede kendisi kapatır).
  8) Görünen bir pencereye konan HER parçayı Windows ayrı ayrı ekrana yerleştirir (parça başına ~1 ms; silmek de öyle).
     -> Çok parçalı yerler tek tuvale çizilir (sheet.py, leaf.py, form.py); formlar gizliyken kurulup bir kerede gösterilir.
  9) Tk, saydam resimlerin görünen yerlerinin haritasını çıkarır; tram gibi delikli desenlerde bu çok uzar (600x600: 190 ms).
     -> Tam saydam noktalar "255'te 1" görünür yapılır: göz fark etmez, harita çıkarılmaz (2 ms).
 10) Arka planda iş yapan iş parçacığı, Python'un kilidini isteyen arayüzü her seferinde 5 ms bekletebilir.
     -> Bekleme en çok 0,5 ms'ye indirilir. Ayrıca hazırlık işleri arayüz çalışırken durur (courtesy.py), büyük resimler parça
        parça işlenir (strips.py), çizgi roman sayfaları ikinci bir işlemde çizilir (page_press.py).
 11) Her kaydırılan alan ve her yeni pencere, bütün programı dinleyen işlevler bağlar (tekerlek, Shift, tıklama) ve kapanırken
     bunları bırakmaz: açılıp kapanan her form, sonraki her tıklamayı biraz daha yavaşlatır, kendisi de bellekte kalır.
     -> Programda tek bir tekerlek dinleyicisi vardır; farenin altındaki alanı kaydırır.
 12) tkinter bir pencereyi silerken içindeki parçaları Windows'a teker teker sildirir (86 parçalı okuyucu: 50 ms).
     -> Önce pencere, içindekilerle birlikte tek komutla silinir (18 ms); sonra Python'daki kayıtlar temizlenir.
 13) Python, kullanılmayan nesneleri o sırada çalışan iş parçacığında temizler. Silinen bir sayfanın resimleri arka planda
     temizlenirse Tk her resim için arayüzü 1 saniyeye kadar bekler; program kapanırken bu, resim sayısı kadar saniye demektir.
     -> [VERİ YAPISI: QUEUE] Arka planda sahipsiz kalan Tk nesneleri sıraya girer; arayüz onları kendi temizliği sırasında siler.

Hepsi enable() ile, ana pencere kurulmadan önce bir kez uygulanır. Kütüphanenin dosyalarına dokunulmaz.
"""

import sys
import tkinter as tk
import tkinter.font
from collections import deque

import customtkinter as ctk
from customtkinter.windows.widgets.appearance_mode import AppearanceModeTracker
from customtkinter.windows.widgets.core_rendering import DrawEngine
from customtkinter.windows.widgets.core_widget_classes import CTkBaseClass
from PIL import ImageTk

from app.core import courtesy
from app.core.art3d import Table

_enabled = False


class CallbackSet(dict):
    """[VERİ YAPISI: DICTIONARY] Liste gibi kullanılan (append / remove / for) ama silmesi O(1) olan
    kayıt defteri. Python sözlükleri ekleme sırasını koruduğu için sıra da bozulmaz."""

    def __init__(self, items=()):
        super().__init__((item, None) for item in items)

    def append(self, item):
        self[item] = None

    def remove(self, item):
        try:
            del self[item]
        except KeyError:
            raise ValueError("kayıt yok") from None      # list.remove ile aynı hata

    def __iter__(self):
        return iter(list(self.keys()))                   # Gezerken parça silinebilir: kopya üzerinden


class _WindowRegistry(dict):
    """Pencere -> parçaları. CTk buraya liste koyar; hızlı deftere çevrilerek saklanır."""

    def __setitem__(self, window, callbacks):
        super().__setitem__(window, callbacks if isinstance(callbacks, CallbackSet) else CallbackSet(callbacks))


def _flat_color(widget):
    """Parça düz bir dikdörtgense zemin rengi; yuvarlak köşe / kenarlık gerekiyorsa None."""
    if getattr(widget, "_background_corner_colors", None) is not None:
        return None
    if widget._border_width and not (widget._corner_radius == 0 and isinstance(widget, ctk.CTkFrame)):
        return None                                      # Köşeli çerçevenin kenarlığını Tk çizer (_set_border)
    if widget._fg_color == "transparent":
        return widget._apply_appearance_mode(widget._bg_color)
    if widget._corner_radius == 0:
        return widget._apply_appearance_mode(widget._fg_color)
    return None


def _set_background(widget, color):
    if getattr(widget, "_flat_bg", None) != color:
        widget._flat_bg = color
        # Tk, renk değişince bile boyut isteğini ilk değerine döndürür ve yerleşimi baştan yaptırır.
        # Şimdiki boyutu birlikte vermek bunu önler.
        tk.Frame.configure(widget, bg=color, width=widget.winfo_reqwidth(), height=widget.winfo_reqheight())


def _set_border(widget, width, color):
    """Köşeli çerçevenin düz kenarlığı: tuval yerine tk.Frame'in kendi kenar çizgisi kullanılır."""
    if getattr(widget, "_flat_border", (0, None)) != (width, color):
        widget._flat_border = (width, color)
        tk.Frame.configure(widget, highlightthickness=width, highlightbackground=color, highlightcolor=color)


def _patch_frame():
    original_draw = ctk.CTkFrame._draw

    def draw(self, no_color_updates=False):
        color = _flat_color(self)
        if color is None:
            if getattr(self, "_canvas_hidden", False):   # Artık yuvarlak: tuval geri gelsin
                self._canvas_hidden = False
                _set_border(self, 0, None)
                self._canvas.place(x=0, y=0, relwidth=1, relheight=1)
                no_color_updates = False
            original_draw(self, no_color_updates)
            return
        if not getattr(self, "_canvas_hidden", False):
            self._canvas_hidden = True
            self._canvas.place_forget()
            self._canvas.delete("all")
            self._canvas._shape_drawn = None
        _set_background(self, color)
        width = int(round(self._apply_widget_scaling(self._border_width))) if self._border_width else 0
        _set_border(self, width, self._apply_appearance_mode(self._border_color) if width else None)

    def bind(self, sequence=None, command=None, add=True):
        # Tuval gizli olabilir: olaylar çerçevenin kendisine de bağlanır
        if not (add == "+" or add is True):
            raise ValueError("'add' yalnızca '+' veya True olabilir")
        if sequence != "<Configure>":
            self._canvas.bind(sequence, command, add=True)
        tk.Misc.bind(self, sequence, command, add="+")

    ctk.CTkFrame._draw, ctk.CTkFrame.bind = draw, bind


def _patch_label():
    original_draw, original_font = ctk.CTkLabel._draw, ctk.CTkLabel._update_font
    original_bind = ctk.CTkLabel.bind

    def draw(self, no_color_updates=False):
        color = _flat_color(self)
        hidden = getattr(self, "_canvas_hidden", False)
        if color is None:
            if hidden:
                self._canvas_hidden = False
                self.grid_rowconfigure(0, minsize=0)
                self.grid_columnconfigure(0, minsize=0)
                self._canvas.grid(row=0, column=0, sticky="nswe")
                no_color_updates = False
            original_draw(self, no_color_updates)
            return
        if no_color_updates and hidden:                  # Yalnızca boyut değişti: çizilecek bir şey yok
            size = (self._desired_width, self._desired_height, self._get_widget_scaling())
            if size == self._flat_size:
                return
        if not hidden:
            self._canvas_hidden = True
            self._canvas.grid_remove()
            self._canvas.delete("all")
            self._canvas._shape_drawn = None
        # Tuval en küçük boyutu da belirliyordu; onun yerine ızgaranın en küçük boyutu
        self._flat_size = (self._desired_width, self._desired_height, self._get_widget_scaling())
        self.grid_rowconfigure(0, minsize=int(self._apply_widget_scaling(self._desired_height)))
        self.grid_columnconfigure(0, minsize=int(self._apply_widget_scaling(self._desired_width)))
        _set_background(self, color)
        self._label.configure(fg=self._apply_appearance_mode(self._text_color), bg=color,
                              disabledforeground=self._apply_appearance_mode(self._text_color_disabled))

    def update_font(self):
        original_font(self)
        if getattr(self, "_canvas_hidden", False):       # Asıl metot tuvali geri yerleştirir
            self._canvas.grid_remove()

    def bind(self, sequence=None, command=None, add=True):
        original_bind(self, sequence, command, add)
        if sequence != "<Configure>":
            tk.Misc.bind(self, sequence, command, add="+")

    ctk.CTkLabel._draw, ctk.CTkLabel._update_font, ctk.CTkLabel.bind = draw, update_font, bind


def _patch_shapes():
    """Yuvarlak köşeli şekiller: ilk çizim parça yerleşince yapılır, aynı boyutta tekrar çizilmez."""
    original_shape = DrawEngine.draw_rounded_rect_with_border

    def draw_shape(self, width, height, corner_radius, border_width, overwrite_preferred_drawing_method=None):
        if getattr(self._canvas, "_shape_waiting", False):
            return False                                 # Henüz yerleşmedi: bkz. dimensions
        shape = (width, height, corner_radius, border_width, overwrite_preferred_drawing_method)
        if getattr(self._canvas, "_shape_drawn", None) == shape:
            return False
        self._canvas._shape_drawn = shape
        return original_shape(self, *shape)

    DrawEngine.draw_rounded_rect_with_border = draw_shape

    def waiting_init(original):
        def init(self, *args, **kwargs):
            self._waiting = True                         # _draw bunu görüp şekli erteler
            original(self, *args, **kwargs)
        return init

    def waiting_draw(original):
        def draw(self, no_color_updates=False):
            self._canvas._shape_waiting = getattr(self, "_waiting", False)
            original(self, no_color_updates)
        return draw

    original_dimensions = CTkBaseClass._update_dimensions_event

    def dimensions(self, event):
        if getattr(self, "_waiting", False):             # İlk yerleşim: gerçek boyut belli, şimdi çiz
            self._waiting = False
            self._current_width = self._reverse_widget_scaling(event.width)
            self._current_height = self._reverse_widget_scaling(event.height)
            self._draw(no_color_updates=False)
            return
        original_dimensions(self, event)

    CTkBaseClass._update_dimensions_event = dimensions
    for widget_class in (ctk.CTkFrame, ctk.CTkLabel, ctk.CTkButton):
        widget_class.__init__ = waiting_init(widget_class.__init__)
        widget_class._draw = waiting_draw(widget_class._draw)


def _patch_image_leak():
    """Silinen yazı ve butonların, önbellekte yaşamaya devam eden resimlerdeki kayıtlarını temizler."""
    def without_leak(original):
        def destroy(self):
            image = getattr(self, "_image", None)
            if isinstance(image, ctk.CTkImage):
                try:
                    image.remove_configure_callback(self._update_image)
                except ValueError:
                    pass
            original(self)
        return destroy

    for widget_class in (ctk.CTkLabel, ctk.CTkButton):
        widget_class.destroy = without_leak(widget_class.destroy)
    original_init = ctk.CTkImage.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._configure_callback_list = CallbackSet()    # Aynı ikonu yüzlerce buton kullanır

    ctk.CTkImage.__init__ = init


def _patch_destroy():
    """Tcl, bir parçayı silerken içindekileri de siler; Windows o zaman yalnızca en dıştakiyle uğraşır. (İçteki parçaların
    destroy() metotları, Tk parçaları silindikten sonra çalışır: orada yalnızca zamanlayıcı ve kayıt temizlenebilir.)
    Silinenlerin sırada bekleyen işleri (after) da iptal edilir; yoksa Tk, zamanı gelince artık olmayan komutları arar."""
    original, depth = tk.BaseWidget.destroy, 0

    def sweep(tcl):
        for job in tcl.splitlist(tcl.call("after", "info")):
            command = str(tcl.splitlist(tcl.call("after", "info", job))[0])
            if command[:1].isdigit() and not tcl.call("info", "commands", command):      # (tkinter'ın komutları sayıyla başlar)
                tcl.call("after", "cancel", job)

    def destroy(self):
        nonlocal depth
        depth += 1
        try:
            self.tk.call("destroy", self._w)
            original(self)
        finally:
            depth -= 1
        if not depth:                                    # en dıştaki parça: içindekilerin hepsi silindi
            sweep(self.tk)

    tk.BaseWidget.destroy = destroy


def _patch_scrollbars():
    """CTk kaydırma çubuğu ve açılır menü her çizimde update_idletasks() çağırır. Uzun listelerde bu, "çubuğu
    çiz -> yerleşimi baştan hesapla -> yine çiz" zincirine döner (Event Files'ta 45 sn ölçüldü)."""
    def without_refresh(original):
        def draw(self, no_color_updates=False):
            self._canvas.update_idletasks = lambda: None
            original(self, no_color_updates)
        return draw

    for widget_class in (ctk.CTkScrollbar, ctk.CTkOptionMenu):
        widget_class._draw = without_refresh(widget_class._draw)


def _patch_listeners():
    area = ctk.CTkScrollableFrame

    def wheel(event):
        """Farenin altındaki parçadan yukarı çıkılır; ilk rastlanan kaydırılan alan kayar (kendi kaydıran parçada durulur)."""
        part = event.widget
        while isinstance(part, tk.Misc) and not isinstance(part, (ctk.CTkScrollbar, ctk.CTkSlider, ctk.CTkTextbox)):
            found = part if isinstance(part, area) else next((c for c in part.children.values() if isinstance(c, area)), None)
            if found is not None:
                found._mouse_wheel_all(event)
                break
            part = part.master

    def listen(self, sequence=None, func=None, add=None):
        root = self._root()
        if sequence == "<MouseWheel>" and not getattr(root, "_wheel_heard", False):
            root._wheel_heard = True
            tk.Misc.bind_all(root, sequence, wheel, add="+")

    area.bind_all = listen
    ctk.CTkToplevel.bind_all = lambda self, *_args, **_options: None         # ana pencere bütün tıklamaları zaten dinler


def _patch_trackers():
    tracker = ctk.ScalingTracker
    registry = _WindowRegistry()
    for window, callbacks in tracker.window_widgets_dict.items():
        registry[window] = callbacks
    tracker.window_widgets_dict = registry
    tracker.update_loop_interval = 1000                  # Pencere başka ekrana taşınınca en geç 1 sn'de uyum sağlar
    AppearanceModeTracker.callback_list = CallbackSet(AppearanceModeTracker.callback_list)
    AppearanceModeTracker.update_loop_interval = 5000


def _patch_window():
    """CTk başlık çubuğunu iki kez boyar: pencere kurulurken ve ilk gösterilirken. Kurulurken pencere zaten görünmez; o
    boyama (ve içindeki update) atlanır, pencere yalnızca gizlenir."""
    original = ctk.CTk._windows_set_titlebar_color

    def color(self, mode):
        if getattr(self, "_titlebar_seen", False):
            original(self, mode)
        else:
            self._titlebar_seen = True
            tk.Tk.withdraw(self)
    ctk.CTk._windows_set_titlebar_color = color


def _patch_photos():
    original, faint = ImageTk.PhotoImage.paste, Table([1] + list(range(1, 256)))

    def paste(self, im):
        if im.mode == "RGBA" and im.width * im.height < 500_000:     # çok büyük ve boş katmanlarda harita işe yarar
            im = im.copy()
            im.putalpha(im.getchannel("A").point(faint))
        original(self, im)

    ImageTk.PhotoImage.paste = paste


def _patch_finalizers():
    """Tk'ye bağlı nesneleri (resim, yazı tipi, değişken) yalnızca arayüzün kendisi siler."""
    orphans = deque()                                    # (birkaç iş parçacığı aynı anda ekleyebilir: deque bölünmez işlemle ekler)

    def on_front(original):
        def drop(self):
            if not courtesy.front():
                orphans.append((original, self))         # (sırada durduğu için şimdilik silinmez)
                return
            original(self)
            while orphans:
                finish, orphan = orphans.popleft()
                finish(orphan)
        return drop

    for kind in (tk.Image, ImageTk.PhotoImage, tk.Variable, tkinter.font.Font):
        kind.__del__ = on_front(kind.__del__)


def _patch_timer():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.winmm.timeBeginPeriod(1)       # Program kapanınca Windows eski hâline döndürür
        except (AttributeError, OSError):
            pass


def enable():
    """Bütün hızlandırmaları açar (birden çok kez çağrılabilir; yalnızca ilki etkilidir)."""
    global _enabled
    if _enabled:
        return
    _enabled = True
    sys.setswitchinterval(.0005)
    _patch_trackers()
    _patch_frame()
    _patch_label()
    _patch_shapes()
    _patch_image_leak()
    _patch_destroy()
    _patch_scrollbars()
    _patch_listeners()
    _patch_window()
    _patch_photos()
    _patch_finalizers()
    _patch_timer()
