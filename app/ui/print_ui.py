"""
print_ui.py — Bütün CustomTkinter parçalarının ortak çizgi roman görünümü (köşeler keskin, çerçeve mürekkep).

    enable()      : Pencere kurulmadan önce bir kez çağrılır
    set_palette() : Bölüm değişince renk takımını değiştirir (kâğıt, atari, kara tahta, metal)

Gizli Doom sayfası kendi görünümünü korur: o açıkken images.SQUARE False olur; yuvarlak köşeler ve eski yazı
tipleri yalnızca orada kullanılır. Pencerenin iskeleti (3B oda) app/ui/office.py dosyasındadır.
"""

import tkinter as tk

import customtkinter as ctk
from customtkinter.windows.widgets.core_rendering import DrawEngine

from app import config
from app.core import images

C = config.COLORS
_enabled = False
_palette = "kagit"


def enable():
    """Pencere kurulmadan önce bir kez çağrılır."""
    global _enabled
    _apply_ctk_defaults()
    if _enabled:
        return
    _enabled = True
    for widget_class in (ctk.CTkFrame, ctk.CTkLabel, ctk.CTkButton, ctk.CTkEntry, ctk.CTkOptionMenu, ctk.CTkComboBox,
                         ctk.CTkProgressBar, ctk.CTkScrollbar):
        widget_class.__init__ = _square(widget_class.__init__, widget_class)
    _patch_padding()
    DrawEngine.draw_dropdown_arrow = _arrow


def set_palette(name):
    """Bölümün renk takımına geçer; değiştiyse CTk'nin varsayılan renkleri de yenilenir."""
    global _palette
    if name != _palette:
        _palette = name
        config.use_palette(name)
        _apply_ctk_defaults()


def _square(original, widget_class):
    def init(self, *args, **kwargs):
        if images.SQUARE:
            _ink_style(widget_class, kwargs)
        original(self, *args, **kwargs)
        if images.SQUARE and widget_class in (ctk.CTkOptionMenu, ctk.CTkComboBox):     # CTk'nin çizdiği kenarlık sarı düğmeyi kuşatmaz
            tk.Frame.configure(self, highlightthickness=2, highlightbackground=C["border"], highlightcolor=C["border"])
    return init


def _ink_style(kind, options):
    """Bütün pencerelerin ortak baskı kuralları tek yerde: köşeler keskin; paneller, giriş ve seçim kutuları
    mürekkep çerçeveli. "Panel" = pencerenin köşelerini yuvarlatmak istediği kutu."""
    radius = options.get("corner_radius") or 0
    options["corner_radius"] = 0
    if kind is ctk.CTkScrollbar:
        options.update({"height" if options.get("orientation") == "horizontal" else "width": 11})
        options.update(button_color=C["faint"], button_hover_color=C["red"])
    elif kind in (ctk.CTkOptionMenu, ctk.CTkComboBox):
        options.update(fg_color=C["input"], button_color=C["maroon"], button_hover_color=C["maroon_hover"])
        if kind is ctk.CTkComboBox:
            options["border_width"] = 0
    elif kind is ctk.CTkEntry:
        if radius >= 8:                            # Kendi başına duran kutu (arama kutusunun içindeki değil)
            options.update(border_width=2, border_color=C["border"], fg_color=C["input"])
    elif kind is ctk.CTkFrame:
        if radius >= 10 and options.get("fg_color") in (C["panel"], C["card"]) and not options.get("border_width"):
            options.update(border_width=2 if options["fg_color"] == C["panel"] else 1, border_color=C["border"])
    elif kind is ctk.CTkButton:
        face = options.get("fg_color")
        if face in (C["input"], C["panel"], C["card"], C["card_hover"], C["maroon"], "transparent"):
            options.setdefault("text_color", C["text"])            # CTk'nin varsayılanı beyazdır: açık zeminde okunmaz
        if face not in (None, "transparent") and options.get("border_width") is None:
            options.update(border_width=2 if (options.get("height") or 32) >= 32 else 1, border_color=C["border"])
    elif kind is ctk.CTkLabel:
        face = options.get("font")
        if isinstance(face, tuple) and face[0] == config.FONT_TITLE:
            options.setdefault("padx", 4)          # Harfler sağa yatık: son harfin ucu kesilmesin


def _patch_padding():
    """CTk iç boşluğu köşe yarıçapından hesaplar; yarıçap 0 olunca yazı kenara yapışırdı."""
    button_grid, menu_grid = ctk.CTkButton._create_grid, ctk.CTkOptionMenu._create_grid

    def pad_button(self):
        button_grid(self)
        if self._corner_radius == 0 and self._text:
            pad = self._apply_widget_scaling(10)
            self.grid_columnconfigure(0, minsize=pad)
            self.grid_columnconfigure(4, minsize=pad)

    def pad_menu(self):
        menu_grid(self)
        if self._corner_radius == 0:
            right = self._apply_widget_scaling(self._current_height + 3)
            self._text_label.grid_configure(padx=(self._apply_widget_scaling(9), right))

    ctk.CTkButton._create_grid, ctk.CTkOptionMenu._create_grid = pad_button, pad_menu


def _arrow(engine, x, y, size):
    """Açılır kutunun oku: dolu bir üçgen. (CTk oku bir yazı tipinin harfiyle çizer; kenarları tırtıklı görünüyordu.)"""
    canvas, half = engine._canvas, max(3, round(size * .45))
    new = not canvas.find_withtag("dropdown_arrow")
    if new:
        canvas.create_polygon(0, 0, 0, 0, 0, 0, tags="dropdown_arrow")
    x, top = round(x), round(y - half / 2)
    canvas.coords("dropdown_arrow", x - half, top, x + half, top, x, top + half)
    return new


def _apply_ctk_defaults():
    """Rengi ayrıca verilmemiş CTk parçaları da (kaydırma çubuğu, giriş kutusu…) paletin renklerini kullansın."""
    theme = ctk.ThemeManager.theme
    ink, paper = C["border"], C["panel"]
    changes = {
        "CTk": {"fg_color": C["bg"]},
        "CTkToplevel": {"fg_color": C["bg"]},
        "CTkFrame": {"fg_color": paper, "top_fg_color": C["card"], "border_color": ink},
        "CTkLabel": {"text_color": C["text"]},
        "CTkButton": {"fg_color": C["red"], "hover_color": C["red_hover"], "text_color": "#FFFFFF",
                      "text_color_disabled": C["faint"], "border_color": ink},
        "CTkEntry": {"fg_color": C["input"], "border_color": ink, "text_color": C["text"],
                     "placeholder_text_color": C["faint"]},
        "CTkProgressBar": {"fg_color": C["input"], "progress_color": C["red"], "border_color": ink},
        "CTkSlider": {"fg_color": C["faint"], "progress_color": C["red"], "button_color": ink,
                      "button_hover_color": C["red"]},
        "CTkOptionMenu": {"fg_color": C["input"], "button_color": C["maroon"], "button_hover_color": C["maroon_hover"],
                          "text_color": C["text"]},
        "CTkComboBox": {"fg_color": C["input"], "border_color": ink, "button_color": C["maroon"],
                        "button_hover_color": C["maroon_hover"], "text_color": C["text"]},
        "CTkScrollbar": {"fg_color": "transparent", "button_color": C["faint"], "button_hover_color": C["red"]},
        "CTkScrollableFrame": {"label_fg_color": C["card"]},
        "DropdownMenu": {"fg_color": C["input"], "hover_color": C["card_hover"], "text_color": C["text"]},
    }
    for widget, colors in changes.items():
        if widget in theme:
            theme[widget].update({key: value for key, value in colors.items() if key in theme[widget]})
