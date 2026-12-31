"""
widgets.py — TASARIM SİSTEMİ: sayfalarda tekrar tekrar kullanılan arayüz parçaları.

    font(), title_font()               : Yazı tipi kısayolları (gövde / başlık)
    button()                           : Tek tip buton stilleri (primary, secondary, ghost, gold, danger)
    option_menu()                      : Açılır seçim kutusu
    size_window(), set_caption_color() : Pencerenin boyu ve başlık çubuğunun rengi
    BasePage                           : Bütün sayfaların temel sınıfı
    poster_state(), comic_details()    : Kapakların üstüne ve altına yazılanlar

Bölümlerin kendisi 3B ofisin içinde, tuvallere çizilir (app/ui/office.py, sheet.py, leaf.py). Tasarım kuralları ("basılı çizgi
roman"): köşeler keskin, bölümler siyah mürekkep çizgisiyle ayrılır, gölge ve renk geçişi yok (ara ton baskı noktalarıyla
verilir), başlıklar çizgi roman harflemesidir. Çizim araçları: app/core/print_art.py, pencere parçaları: app/ui/print_ui.py.
"""

import os
import sys
import tkinter as tk
from contextlib import contextmanager

import customtkinter as ctk

from app import config
from app.core import images

C = config.COLORS
_families = None                 # Yazı tipleri yüklendi mi? (bkz. load_fonts)
TEXT_GROW = 1.08                 # Cabin Condensed dar olduğu için yazılar biraz büyütülür
TITLE_GROW = 1.18                # Harfleme yazı tipi de öyle


# =====================================================================
# YAZI TİPLERİ
# =====================================================================
def load_fonts():
    """assets/fonts içindeki yazı tiplerini YALNIZCA bu program için yükler (Windows'a kurmaz).
    Dosya eksikse o ad için Windows'un kendi yazı tipi kullanılır; program yine çalışır."""
    global _families
    if _families is None:
        needed = {"FONT": ("govde", "kalin"), "FONT_TITLE": ("harf",), "FONT_BALLOON": ("balon",)}
        _families = {}
        for name, kinds in needed.items():
            paths = [os.path.join(config.FONTS_DIR, config.FONT_FILES[kind]) for kind in kinds]
            loaded = [os.path.isfile(path) and ctk.FontManager.load_font(path) for path in paths]
            _families[name] = getattr(config, name) if all(loaded) else config.FONT_FALLBACKS[name]
    return _families


def font(size=13, weight="normal"):
    if not images.SQUARE:                        # Doom sayfası eski yazı tiplerini korur
        return (config.CLASSIC_FONT, size, weight)
    if C.get("font") == "balon":                 # Kara tahta: el yazısı
        return (load_fonts()["FONT_BALLOON"], int(round(size)), "normal")
    return (load_fonts()["FONT"], int(round(size * TEXT_GROW)), weight)


def title_family():
    return load_fonts()["FONT_TITLE"] if images.SQUARE else config.CLASSIC_TITLE


def title_font(size=24):
    """Çizgi roman harflemesi (bütün harfler büyük görünür)."""
    return (title_family(), int(round(size * (TITLE_GROW if images.SQUARE else 1.12))))


def ui_scale(widget):
    """Widget'ın toplam ölçeği (Settings'teki arayüz boyutu × Windows ekran ölçeği)."""
    return ctk.ScalingTracker.get_widget_scaling(widget)


def canvas_font(widget, size, weight="normal", family=None):
    """tk.Canvas yazıları için piksel cinsinden yazı tipi (CTk yazılarıyla aynı boyutta görünür)."""
    if not images.SQUARE:
        family, size = (config.CLASSIC_TITLE, size * 1.12) if family == "title" else (family or config.CLASSIC_FONT, size)
    elif family is None:
        family, size = load_fonts()["FONT"], size * TEXT_GROW
    elif family == "title":
        family, size, weight = title_family(), size * TITLE_GROW, "normal"
    elif family == "balloon":
        family, weight = load_fonts()["FONT_BALLOON"], "normal"
    return (family, -max(6, int(round(size * ui_scale(widget)))), weight)


def measure(widget, font):
    """Yazının enini (piksel) veren işlev. Yazı tipi bir tuvalde kullanılıyorsa ~15 µs sürer (tkfont.Font ile ~100 µs)."""
    ask = widget.tk.call
    return lambda text: ask("font", "measure", font, text)


@contextmanager
def look(square):
    """Burada kurulan parçaların görünümü: basılı (keskin köşe, basılı harf) ya da gizli Doom sayfasınınki (yuvarlak köşe)."""
    before, images.SQUARE = images.SQUARE, square
    try:
        yield
    finally:
        images.SQUARE = before


def on_paper():
    """Doom sayfası açıkken bile kâğıdın görünümü (form, not)."""
    return look(True)


def headline(text, record=None):
    """Harfleme yazı tipiyle yazılacak ad. O yazı tipinde küçük i, İ diye çizilir: Türkçe için doğru, hazır
    kayıtların İngilizce adları (Amazing, Phoenix) için yanlıştır; onlar önceden büyük harfe çevrilir."""
    return str(text or "") if record is not None and not record.get("builtin") else str(text or "").upper()


def truncate(text, limit):
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def fitted(width, height, scale, dpi, screen):
    """Pencerenin CTk birimindeki boyu: arayüz boyutuyla büyür; ekrana sığmıyorsa (görev ve başlık çubuğunun payıyla) küçülür."""
    return int(min(width * scale, (screen[0] - 40) / dpi)), int(min(height * scale, (screen[1] - 100) / dpi))


def size_window(win, width, height, min_width, min_height, parent=None):
    """Pencereyi (ana pencere, form veya okuyucu) boyutlandırır ve ortalar:
      • Settings'teki arayüz boyutuna göre büyür/küçülür (%125'te form da %25 büyür),
      • ekrandan büyükse ekrana sığdırılır (ör. 1366x768 laptop ekranında taşmaz),
      • parent verilirse onun ortasına, verilmezse ekranın ortasına konur."""
    win.update_idletasks()
    scale = ctk.ScalingTracker.get_widget_scaling(win)
    # CTk, geometry()'deki genişlik/yüksekliği Windows'un ekran ölçeğiyle (DPI) tekrar
    # çarpar (konumu çarpmaz). Bu yüzden boyutlar "ölçeksiz", konum gerçek piksel hesaplanır.
    dpi = ctk.ScalingTracker.get_window_scaling(win)
    screen_w, screen_h = win.winfo_screenwidth(), win.winfo_screenheight()        # gerçek piksel
    w, h = fitted(width, height, scale, dpi, (screen_w, screen_h))
    real_w, real_h = w * dpi, h * dpi
    if parent is not None and parent.winfo_ismapped():
        x = parent.winfo_rootx() + (parent.winfo_width() - real_w) / 2
        y = parent.winfo_rooty() + (parent.winfo_height() - real_h) / 2 - 20
    else:
        x, y = (screen_w - real_w) / 2, (screen_h - real_h) / 2 - 30
    x = int(max(0, min(x, screen_w - real_w)))
    y = int(max(0, min(y, screen_h - real_h - 60)))
    win.geometry(f"{w}x{h}+{x}+{y}")
    win.minsize(min(int(min_width * scale), w), min(int(min_height * scale), h))


def set_caption_color(window, color, text_color=None):
    """Windows 11'de pencerenin başlık çubuğunu boyar (DwmSetWindowAttribute).
    color=None varsayılan renge döndürür. Windows 10 veya başka sistemlerde sessizce bir şey yapmaz."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        default = 0xFFFFFFFF                    # DWMWA_COLOR_DEFAULT

        def colorref(hex_color):                # "#RRGGBB" -> 0x00BBGGRR
            if not hex_color:
                return default
            r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
            return b << 16 | g << 8 | r
        for attribute, value in ((35, colorref(color)), (36, colorref(text_color)), (34, colorref(color))):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(ctypes.c_uint(value)), 4)
    except Exception:
        pass


# =====================================================================
# BUTONLAR — bütün uygulamada aynı beş stil
# =====================================================================
def button_style(kind):
    """(zemin, fare üstündeyken, yazı) — bölümün renk takımından okunur."""
    return {
        "primary": (C["red"], C["red_hover"], "#FFFFFF"),                       # Ana işlem (Oku, Araştır, Yükle)
        "secondary": (C["card"], C["card_hover"], C["text"]),                   # Normal işlem
        "ghost": ("transparent", C["card"], C["muted"]),                        # İkincil / bağlantı gibi
        "gold": (C["gold"], C["gold_hover"], config.ink_on(C["gold"])),         # Tamamla, öne çıkan
        "danger": (C["maroon"], C["maroon_hover"], config.ink_on(C["maroon"])), # Dikkat isteyen işlem (sarı)
    }[kind]


def button(parent, text="", icon_name=None, command=None, kind="secondary", height=36, width=10,
           icon_size=15, font_size=12, text_color=None, **kwargs):
    fg, hover, tc = button_style(kind)
    tc = text_color or tc
    label = f" {text}" if text and icon_name else text
    if kind != "ghost":                          # Mürekkep çerçeve; "ghost" bağlantı gibi çizgisizdir
        kwargs.setdefault("border_width", 2)
        kwargs.setdefault("border_color", C["border"])
    b = ctk.CTkButton(parent, text=label, image=images.icon(icon_name, icon_size, tc) if icon_name else None,
                      command=command, fg_color=fg, hover_color=hover, text_color=tc, height=height, width=width,
                      corner_radius=kwargs.pop("corner_radius", 10), font=font(font_size, "bold"), **kwargs)
    if command:
        b.configure(cursor="hand2")
    return b


def option_menu(parent, values, command=None, width=140, height=34, **kwargs):
    """Açılır seçim kutusu (tek tip görünüm)."""
    return ctk.CTkOptionMenu(parent, values=list(values), command=command, width=width, height=height,
                             corner_radius=10, font=font(12), dropdown_font=font(12), fg_color=C["card"],
                             button_color=C["card_hover"], button_hover_color=C["border"], text_color=C["text"],
                             **kwargs)


# =====================================================================
# SAYFA VE BÖLÜMLER
# =====================================================================
class BasePage(ctk.CTkFrame):
    """Bütün sayfaların temeli. self.app ana pencere, self.data DataManager'dır."""

    TITLE = ""
    SUBTITLE = ""

    def __init__(self, master, app):
        super().__init__(master, fg_color=C["bg"], corner_radius=0)
        self.app = app
        self.data = app.data
        self._shown_state = None                 # Ekrandaki içeriğin hangi veriye ait olduğu

    def on_show(self, **kwargs):
        """Sayfa her görüntülendiğinde çağrılır; veriler burada tazelenir."""

    def is_current(self, *extra):
        """Ekrandaki içerik hâlâ güncel mi? Güncelse sayfa yeniden KURULMAZ, olduğu gibi gösterilir (anında).
        DataManager.version her kayıtta artar; extra, sayfanın kendi durumudur (açık kayıt, filtre…)."""
        return self._shown_state == (self.data.version, *extra)

    def mark_current(self, *extra):
        """İçerik yeni kuruldu: şu anki veriye ait olduğunu not et."""
        self._shown_state = (self.data.version, *extra)


# =====================================================================
# KAPAKLARDA YAZANLAR
# =====================================================================
def comic_details(comic):
    """Kapağın altındaki küçük yazı: yıl · yazar."""
    return " · ".join(str(x) for x in (comic.get("year"), comic.get("writer")) if x) or "—" if comic.get("file") else \
        " · ".join(str(x) for x in ("Yer tutucu", comic.get("year")) if x)


def poster_state(comic, record, progress=0.0):
    """Kapağın üstüne basılacaklar (bkz. images.comic_poster): okuma durumu, ilerleme çubuğu, köken rozeti."""
    return {"status": comic_status(record, progress), "badge": comic_badge(comic),
            "progress": round(progress, 3) if record and record.get("status") == "okunuyor" else None}


def comic_badge(comic):
    """Kapağın sağ altındaki köken rozeti: (yazı, zemin, yazı rengi) ya da None."""
    if comic.get("_missing"):
        return ("DOSYA YOK", C["maroon"], C["text"])
    if comic.get("file") and not comic.get("builtin"):
        return ("BENİM", C["maroon"], C["gold"])
    return None


def comic_status(record, progress=0.0):
    """Kapağın sol altındaki okuma durumu rozeti: (yazı, renk) ya da None."""
    if not record:
        return None
    status = record.get("status", "")
    label = config.READING_STATUSES.get(status, status)
    if status == "okunuyor" and progress:
        label += f" %{int(progress * 100)}"
    return (label, config.STATUS_COLORS.get(status, C["card"]))
