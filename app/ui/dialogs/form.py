"""
form.py — Formların (karakter, çizgi roman, olay, araştırma dosyası) ortak iskeleti ve alanları.

    FormDialog : Başlık, hata satırı, alt alta dizilen alanlar (kaydırılır), en altta "Vazgeç" ve "Kaydet"
    Segments   : Yan yana seçenekler (ör. evren); seçili olan sarıdır
    CheckList  : Kaydırılabilen onay listesi (ör. olayla ilgili çizgi romanlar)

HIZ
    • Her alan tek bir Tk parçasıdır. (CustomTkinter'da bir yazı 3, bir seçim kutusu 14 parçadır ve görünen bir pencerede
      her parça ~1 ms sürer: 218 parçalık olay formu 270 ms'de açılıyordu.)
    • Pencere gizliyken kurulur, bitince bir kerede görünür. Kapanırken önce kaybolur, parçaları sonra silinir.
"""

import contextlib
import logging
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk

from app import config
from app.ui.office import slim_scrollbar
from app.ui.widgets import canvas_font, font, measure, on_paper, set_caption_color, size_window, ui_scale

log = logging.getLogger(__name__)
C = config.COLORS


class FormDialog(ctk.CTkToplevel):
    """Alt sınıf kendi değişkenlerini kurup burayı çağırır; build() alanları dizer, save() kaydeder ve finish() ile bitirir."""

    NAMES = 160                                  # alan adlarının sütunu
    _deactivate_windows_window_header_manipulation = True        # CTk pencereyi başlık çubuğu için bir kez gösterip gizlemesin

    def __init__(self, app, title, size, smallest, on_saved=None):
        super().__init__(app, fg_color=C["panel"])
        self.withdraw()
        self._iconbitmap_method_called = True    # (CTk 200 ms sonra kendi simgesini yüklemesin: bu pencerede görünmez)
        self.app, self.data, self.on_saved, self.s = app, app.data, on_saved, ui_scale(self)
        self.fields, self.row, self.first = {}, 0, self          # [VERİ YAPISI: DICTIONARY] alanın adı -> Tk parçası
        self.title(title)
        size_window(self, *size, *smallest, parent=app)          # arayüz boyutuna göre, ekrana sığar
        self.transient(app)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        with on_paper():
            self.build()
        self.attributes("-alpha", 0.0)           # yerleşip çizilene kadar saydam
        self.deiconify()
        self.update_idletasks()
        set_caption_color(self, C["panel"], C["text"])
        self.attributes("-alpha", 1.0)
        self._take_over()

    def _take_over(self):
        """Klavye ilk alana geçer; form kapanana kadar ana pencere tıklanamaz."""
        if self.winfo_viewable():
            self.lift()
            self.first.focus_force()
            self.grab_set()
        else:
            self.after(20, self._take_over)

    # ---- Alt sınıfın yazdıkları
    def build(self):
        raise NotImplementedError

    def save(self):
        raise NotImplementedError

    # ---- Bitiş
    def attempt(self, action):
        """Kaydetmeyi dener. Hatalı girişte ya da dosya yazılamazsa form açık kalır, neden üstte kırmızı yazar ve None döner."""
        try:
            return action()
        except (ValueError, PermissionError) as error:
            self.problem(error)
        except OSError as error:
            log.exception("Form kaydedilemedi")
            self.problem(f"Dosya kaydedilemedi: {error}")
        return None

    def finish(self, *result):
        """Kaydedildi: form kapanır, sonra çağıran sayfa sonucu gösterir."""
        self.destroy()
        if self.on_saved:
            self.on_saved(*result)

    def cancel(self):
        self.destroy()

    def destroy(self):
        with contextlib.suppress(tk.TclError):
            self.grab_release()
            self.withdraw()
        super().destroy()

    def problem(self, text=""):
        self.error_label.configure(text=str(text))

    # ---- İskelet
    def frame(self, title, note, save_text="Kaydet"):
        """Başlık, hata satırı, alanların duracağı self.body ve alttaki düğmeler."""
        s, side = self.s, int(24 * self.s)
        self._text(self, title, 22, family="title", color="text").pack(fill="x", padx=side + int(4 * s), pady=(int(20 * s), 0))
        self._wrapped(self._text(self, note, 12)).pack(fill="x", padx=side, pady=(int(4 * s), 0))
        self.error_label = self._wrapped(self._text(self, "", 12, "bold", color="red"))
        self.error_label.pack(fill="x", padx=side, pady=(int(4 * s), 0))
        footer = tk.Frame(self, bg=C["panel"])
        footer.pack(side="bottom", fill="x", padx=side, pady=(int(6 * s), int(18 * s)))
        self.save_button = ctk.CTkButton(footer, text=save_text, command=self.save, height=40, width=140, fg_color=C["red"],
                                         hover_color=C["red_hover"], font=font(14, "bold"))
        self.save_button.pack(side="right")
        ctk.CTkButton(footer, text="Vazgeç", command=self.cancel, height=40, width=110, fg_color=C["input"], hover_color=C["card_hover"],
                      font=font(13)).pack(side="right", padx=10)
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        slim_scrollbar(self.body)
        self.body.pack(fill="both", expand=True, padx=14, pady=4)
        self.body.grid_columnconfigure(0, minsize=int((self.NAMES + 20) * s))
        self.body.grid_columnconfigure(1, weight=1)

    def _text(self, parent, text, size, weight="normal", family=None, color="muted"):
        return tk.Label(parent, text=text, font=canvas_font(self, size, weight, family), fg=C[color], bg=tk.Misc.cget(parent, "bg"),
                        anchor="w", justify="left", bd=0, padx=0, pady=0)

    @staticmethod
    def _wrapped(label):
        """Uzun yazı, bulunduğu yerin genişliğine göre satırlara bölünür."""
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(60, event.width)))
        return label

    # ---- Alanlar
    def add(self, name, part, sticky="ew", high=36, below=5, **options):
        """Yeni satır: solda alanın adı (high boyundaki alanın ortasına hizalı), sağda alanın kendisi."""
        s, label = self.s, self._text(self.body, name, 12, "bold")
        label.grid(row=self.row, column=0, sticky="nw", padx=(int(10 * s), 0),
                   pady=(int(5 * s + max(0, high * s - label.winfo_reqheight()) / 2), 0))
        tk.Grid.grid_configure(part, row=self.row, column=1, sticky=sticky, padx=(0, int(10 * s)), pady=(int(5 * s), int(below * s)), **options)
        self.row += 1
        return part

    def hint(self, text):
        """Üstteki alanın küçük açıklaması."""
        label = self._wrapped(self._text(self.body, text, 11, color="faint"))
        label.grid(row=self.row, column=1, sticky="ew", padx=(0, int(10 * self.s)), pady=(int(3 * self.s), int(4 * self.s)))
        self.row += 1
        return label

    def _box(self):
        """Yazı kutularının ortak görünümü: beyaz zemin, mürekkep çerçeve."""
        return dict(font=canvas_font(self, 13), bg=C["input"], fg=C["text"], insertbackground=C["text"], selectbackground=C["maroon"],
                    selectforeground=C["text"], relief="flat", highlightthickness=max(1, round(2 * self.s)), highlightbackground=C["border"],
                    highlightcolor=C["border"])

    def entry(self, key, name, value="", hint=""):
        """Tek satırlık yazı kutusu."""
        box = self.fields[key] = tk.Entry(self.body, bd=int(5 * self.s), **self._box())
        box.insert(0, str(value or ""))
        self.add(name, box, below=0 if hint else 5, ipady=max(0, int((36 * self.s - box.winfo_reqheight()) / 2)))
        if hint:
            self.hint(hint)
        return box

    def textbox(self, key, name, value="", high=110):
        """Çok satırlı yazı kutusu. Tab sonraki alana geçer."""
        box = self.fields[key] = tk.Text(self.body, width=10, wrap="word", bd=0, padx=int(5 * self.s), pady=int(6 * self.s), undo=True, **self._box())
        box.configure(height=max(2, round((high - 16) * self.s / tkfont.Font(box, font=box.cget("font")).metrics("linespace"))))
        box.insert("1.0", value or "")
        box.edit_reset()
        box.bind("<Tab>", lambda _e: box.tk_focusNext().focus_set() or "break")
        _own_wheel(box, lambda delta: box.yview_scroll(int(-delta / 3), "pixels"))
        return self.add(name, box)

    def choice(self, key, name, values, value=None, command=None):
        """Yan yana seçenekler (bkz. Segments)."""
        self.fields[key] = Segments(self.body, values, value, command)
        return self.add(name, self.fields[key], "w", 28)

    def picture(self, name, size, look, buttons, note):
        """Görsel satırı: önizleme, yanında düğmeler [(yazı, komut)] ve açıklama. look(): şu an gösterilecek resim (CTkImage ya da PIL)."""
        self.look, self.look_size = look, size
        line = self.add(name, tk.Frame(self.body, bg=C["panel"]), "w")
        self.preview = ctk.CTkLabel(line, text="", width=size[0], height=size[1])
        self.preview.pack(side="left")
        side = tk.Frame(line, bg=C["panel"])
        side.pack(side="left", padx=int(14 * self.s))
        for i, (text, command) in enumerate(buttons):
            ctk.CTkButton(side, text=text, command=command, fg_color="transparent" if i else C["input"], hover_color=C["card_hover"],
                          text_color=C["muted"] if i else C["text"], font=font(12)).pack(anchor="w", pady=3)
        self._text(side, note, 11, color="faint").pack(anchor="w", pady=(int(4 * self.s), 0))
        self.show_picture()

    def show_picture(self):
        with on_paper():
            image = self.look()
        if not isinstance(image, ctk.CTkImage):
            image = ctk.CTkImage(light_image=image, dark_image=image, size=self.look_size)
        self.preview.configure(image=image)

    def values(self):
        """Bütün alanların şu anki değeri."""
        return {key: part.get("1.0", "end").strip() if isinstance(part, tk.Text) else part.get() for key, part in self.fields.items()}


def _own_wheel(part, scroll):
    """Tekerlek önce farenin altındaki kutuyu kaydırır; kutu sona gelince form kayar."""
    def wheel(event):
        first, last = part.yview()
        more = first > 0 if event.delta > 0 else last < 1
        if more:
            scroll(event.delta)
            return "break"
        return None
    part.bind("<MouseWheel>", wheel)


class Segments(tk.Canvas):
    """Yan yana seçenekler, tek tuvalde. Kullanıcı seçince command(seçilen) çağrılır; set() yalnızca değeri değiştirir."""

    def __init__(self, master, values, value=None, command=None):
        s, face = ui_scale(master), canvas_font(master, 12, "bold")
        self.options, self.command, self.enabled, self.hot = list(values), command, True, None
        self.value = value if value in self.options else self.options[0]
        width, line, high = measure(master, face), max(1, round(2 * s)), round(28 * s)
        self.edges = [0]                         # seçeneklerin arasındaki çizgilerin x'leri
        for option in self.options:
            self.edges.append(self.edges[-1] + line + width(option) + round(20 * s))
        super().__init__(master, width=self.edges[-1] + line, height=high, bg=C["border"], highlightthickness=0, bd=0, cursor="hand2")
        for i, option in enumerate(self.options):
            x0, x1 = self.edges[i] + line, self.edges[i + 1]
            self.create_rectangle(x0, line, x1, high - line, width=0, tags=f"kutu{i}")
            self.create_text((x0 + x1) / 2, high / 2, text=option, font=face, tags="yazi")
        self.bind("<Motion>", lambda event: self._hover(self._at(event.x)))
        self.bind("<Leave>", lambda _e: self._hover(None))
        self.bind("<Button-1>", self._clicked)
        self._paint()

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        self._paint()

    def enable(self, on):
        self.enabled = on
        self.configure(cursor="hand2" if on else "")
        self._paint()

    def _at(self, x):
        return next((i for i in range(len(self.options)) if self.edges[i] <= x < self.edges[i + 1]), None)

    def _hover(self, index):
        if index != self.hot:
            self.hot = index
            self._paint()

    def _paint(self):
        for i, option in enumerate(self.options):
            hot = i == self.hot and self.enabled
            self.itemconfigure(f"kutu{i}", fill=C["maroon"] if option == self.value else C["card_hover"] if hot else C["panel"])
        self.itemconfigure("yazi", fill=C["text"] if self.enabled else C["faint"])

    def _clicked(self, event):
        index = self._at(event.x)
        if self.enabled and index is not None and self.options[index] != self.value:
            self.set(self.options[index])
            if self.command:
                self.command(self.value)


class CheckList(tk.Frame):
    """Onay kutulu liste, tek tuvalde. items: [(anahtar, yazı)]. get(): işaretli anahtarlar."""

    ROW, SHOWN = 28, 7

    def __init__(self, master, items, checked=()):
        s = ui_scale(master)
        super().__init__(master, bg=C["input"], highlightthickness=max(1, round(2 * s)), highlightbackground=C["border"],
                         highlightcolor=C["border"])
        self.items, self.checked, self.high = list(items), set(checked), round(self.ROW * s)
        self.canvas = canvas = tk.Canvas(self, bg=C["input"], width=10, height=self.high * self.SHOWN, highlightthickness=0, bd=0,
                                         yscrollincrement=1, scrollregion=(0, 0, 1, max(1, self.high * len(self.items))))
        bar = ctk.CTkScrollbar(self, command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        if len(self.items) > self.SHOWN:
            bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        face, box, line = canvas_font(self, 12), round(18 * s), max(1, round(3 * s))
        for i, (_key, text) in enumerate(self.items):
            y = i * self.high + self.high / 2
            canvas.create_rectangle(6 * s + line / 2, y - box / 2 + line / 2, 6 * s + box - line / 2, y + box / 2 - line / 2, width=line,
                                    outline=C["border"], tags=f"kutu{i}")
            canvas.create_line(*(v for px, py in ((.26, .02), (.44, .20), (.76, -.18)) for v in (6 * s + box * px, y + box * py)),
                               fill="#FFFFFF", width=max(2, round(2.4 * s)), capstyle="round", joinstyle="round", tags=f"tik{i}")
            canvas.create_text(6 * s + box + 8 * s, y, anchor="w", text=text, font=face, fill=C["text"])
            self._paint(i)
        canvas.bind("<Button-1>", self._clicked)
        canvas.bind("<Motion>", lambda event: canvas.configure(cursor="hand2" if self._at(event) is not None else ""))
        _own_wheel(canvas, lambda delta: canvas.yview_scroll(int(-delta / 120 * self.high), "units"))

    def get(self):
        return [key for key, _text in self.items if key in self.checked]

    def _at(self, event):
        index = int(self.canvas.canvasy(event.y)) // self.high
        return index if 0 <= index < len(self.items) else None

    def _paint(self, index):
        on = self.items[index][0] in self.checked
        self.canvas.itemconfigure(f"kutu{index}", fill=C["red"] if on else C["input"])
        self.canvas.itemconfigure(f"tik{index}", state="normal" if on else "hidden")

    def _clicked(self, event):
        index = self._at(event)
        if index is not None:
            self.checked ^= {self.items[index][0]}
            self._paint(index)
