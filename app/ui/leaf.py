"""
leaf.py — Karton dosyanın sağ yaprağı: karakter, çizgi roman ve olay dosyalarının kulakçıklarında yazanlar.

Kaydırılan kâğıda (bkz. sheet.py) dosyalara özgü parçaları ekler:
    section()                 : bölüm başlığı
    chips()                   : etiketler (güçler, takımlar, portreli karakterler)
    links()                   : tıklanabilir satırlar (dostlar, olaylar, zaman çizgisi)
    covers()                  : yan yana çizgi roman kapakları; sığmayanlara oklarla geçilir
    facts()                   : künye satırları
    choices(), bar(), stars() : okuma durumu, ilerleme çubuğu, puan
    note()                    : kişisel not

HIZ: Eskiden her etiket, satır ve başlık ayrı bir pencere parçasıydı (yaprak başına ~60 parça, ~100 ms). Şimdi yaprağın
tamamı tek tuvaldir ve ~10 ms'de yazılır.
"""

import tkinter as tk

from PIL import ImageTk

from app import config
from app.core import images
from app.ui.sheet import COVER, Sheet
from app.ui.widgets import canvas_font, measure

C = config.COLORS


class Leaf(Sheet):
    BAR = 11

    def __init__(self, master):
        super().__init__(master, bg=C["panel"])
        self.pad, self.fresh = int(4 * self.s), True         # fresh: kâğıda daha bir şey yazılmadı
        self.box, self.noted, self.info = None, None, None   # not kutusu; içinde kimin hangi notu var; altındaki bilgi yazısı
        self.shown = ((), 0)                                 # kapaklar: (kayıtlar, soldaki kapağın sırası)

    def begin(self, width=None):
        super().begin(int(width - 13 * self.s) if width else None)       # sağda kaydırma çubuğunun payı
        self.y, self.fresh = int(8 * self.s), True

    # ---- Yazılar
    def section(self, title, note=""):
        """Bölüm başlığı. note: altındaki küçük açıklama."""
        self.heading(title, top=0 if self.fresh else 24)
        self.fresh = False
        if note:
            self.text(note, 11, color=C["muted"], gap=9)

    def empty(self, text):
        self.text(text, 12, color=C["faint"], gap=8)

    def facts(self, rows, left=130):
        """Künye: solda ad, sağda değer (uzunsa alt satıra geçer)."""
        s, x = self.s, self.pad
        names, values = canvas_font(self, 13), canvas_font(self, 14, "bold")
        for name, value in rows:
            self.create_text(x, self.y + 5 * s, anchor="nw", text=name, fill=C["muted"], font=names)
            item = self.create_text(x + left * s, self.y + 4 * s, anchor="nw", text=str(value) if value not in ("", None) else "—",
                                    width=self.room - left * s, fill=C["text"], font=values)
            self.y = max(self.y + 34 * s, self.bbox(item)[3] + 8 * s)

    # ---- Etiketler ve satırlar
    def chips(self, items, height=34, gap=6, bold=False, label=None, empty=""):
        """Yan yana etiketler; sığmayan alt satıra geçer. items: [{text, character, color, command}]. label: (yazı, noktanın
        rengi, yazının rengi) solda durur, etiketler onun sağından başlar."""
        if not items:
            self.empty(empty)
            return
        s, h, start = self.s, int(height * self.s), self.pad
        if label:
            middle, start = self.y + h / 2, self.pad + int(110 * s)
            self.create_image(self.pad, middle, anchor="w", image=self._dot(label[1], 9))
            self.create_text(self.pad + 13 * s, middle, anchor="w", text=label[0], fill=label[2], font=canvas_font(self, 12, "bold"))
        x, face, d = start, canvas_font(self, 12, "bold" if bold else "normal"), h - int(10 * s)
        width = measure(self, face)
        for item in items:
            picture = d + 7 * s if item.get("character") else 0
            w = int(width(item["text"]) + picture + 24 * s)
            w += -w % 8
            if x > start and x + w > self.pad + self.room:
                x, self.y = start, self.y + h + int(gap * s)
            back = self.create_rectangle(x, self.y, x + w - 1, self.y + h - 1, fill=C["card"], outline=C["border"], width=max(1, round(1.4 * s)))
            if picture:
                self._face(item["character"], x + 10 * s + d / 2, self.y + h / 2, d, item.get("color"))
            self.create_text(x + (w + picture) / 2, self.y + h / 2, text=item["text"], fill=C["text"], font=face)
            if item.get("command"):
                self._button((x, self.y, x + w, self.y + h), back, item["command"])
            x += w + int(gap * s)
        self.y += h + 9 * s

    def links(self, rows, height=40, size=12, gap=4, empty=""):
        """Alt alta satırlar. row: {text, command, right (sağdaki bilgi), soldaki resim: character + color | icon | dot (renk, boy)}"""
        if not rows:
            self.empty(empty)
            return
        s, h, x, end = self.s, height * self.s, self.pad, self.pad + self.room
        for row in rows:
            command, middle, right = row.get("command"), self.y + h / 2, end - 12 * s
            back = self.create_rectangle(x, self.y, end, self.y + h, fill=C["card"], width=0)
            if row.get("character"):
                self._face(row["character"], x + 25 * s, middle, int(30 * s), row.get("color"))
            else:
                look = self._icon(row["icon"], int(14 * s), C["gold"]) if row.get("icon") else self._dot(*row["dot"])
                self.create_image(x + 10 * s, middle, anchor="w", image=look)
            if row.get("right"):
                note = self.create_text(right, middle, anchor="e", text=row["right"], fill=C["muted"], font=canvas_font(self, 11))
                right = self.bbox(note)[0] - 10 * s
            elif command:
                self.create_image(right, middle, anchor="e", image=self._icon("chevron_right", int(11 * s), C["faint"]))
                right -= 18 * s
            left, known = x + 49 * s, bool(command or row.get("right"))
            self.clipped(left, middle, row["text"], right - left, canvas_font(self, size, "bold" if known else "normal"),
                         C["text"] if known else C["muted"])
            if command:
                self._button((x, self.y, end, self.y + h), back, command)
            self.y += h + gap * s
        self.y += 6 * s

    def _button(self, box, back, command):
        self.spot(box, command, lambda on: self.itemconfigure(back, fill=C["card_hover" if on else "card"]))

    def _dot(self, color, size):
        """Küçük renkli daire."""
        size = max(3, int(size * self.s))
        key = ("nokta", color, size)
        if key not in self.faces:
            self.faces[key] = ImageTk.PhotoImage(images.dot_pil(color, size), master=self)
        return self.faces[key]

    # ---- Okuma durumu
    def choices(self, options, current, command, height=36):
        """Yan yana seçenekler: mürekkep çerçeve, seçili olan baskı sarısı."""
        s, x, y, h, line = self.s, self.pad + 1, self.y + 1, height * self.s, max(1, round(2 * self.s))
        face = canvas_font(self, 12, "bold")
        width = measure(self, face)
        for option in options:
            w, on = width(option) + 22 * s, option == current
            back = self.create_rectangle(x, y, x + w, y + h, fill=C["maroon"] if on else C["panel"], outline=C["border"], width=line)
            self.create_text(x + w / 2, y + h / 2, text=option, fill=C["text"], font=face)
            self.spot((x, y, x + w, y + h), None if on else lambda o=option: command(o),
                      None if on else lambda inside, b=back: self.itemconfigure(b, fill=C["card_hover" if inside else "panel"]))
            x += w
        self.y += h + 14 * s

    def bar(self, portion, height=14):
        """İlerleme çubuğu (0..1)."""
        s, x, y, w, h, line = self.s, self.pad, self.y, self.room, height * self.s, max(1, round(2 * self.s))
        self.create_rectangle(x, y, x + w, y + h, fill=C["card"], width=0)
        if portion > 0:
            self.create_rectangle(x, y, x + w * min(1, portion), y + h, fill=C["red"], width=0)
        self.create_rectangle(x + line / 2, y + line / 2, x + w - line / 2, y + h - line / 2, outline=C["border"], width=line)
        self.y += h + 9 * s

    def stars(self, value, command, size=29):
        """Puan: bir yıldıza tıklamak o puanı verir, seçili yıldıza yeniden tıklamak kaldırır (0)."""
        s, step, looks = self.s, 34 * self.s, [self._icon("star", int(size * self.s), C["faint"]),
                                               self._icon("star_filled", int(size * self.s), C["gold"])]
        items = [self.create_image(self.pad + (i + .5) * step, self.y + 17 * s, image=looks[i < value]) for i in range(config.MAX_RATING)]

        def click(stars):
            nonlocal value
            value = 0 if stars == value else stars
            for i, item in enumerate(items):
                self.itemconfigure(item, image=looks[i < value])
            command(value)
        for i in range(len(items)):
            self.spot((self.pad + i * step, self.y, self.pad + (i + 1) * step, self.y + 34 * s), lambda k=i + 1: click(k))
        self.y += 40 * s

    # ---- Kapaklar
    def covers(self, title, comics, data, command, empty):
        """Çizgi roman kapakları yan yana, sığdığı kadar. command(kimlik): kapağa tıklanınca."""
        s, x = self.s, self.pad
        self.y += (0 if self.fresh else 14) * s
        self.create_rectangle(x + 1, self.y + 1, x + 13 * s, self.y + 23 * s, fill=C["gold"], outline=C["border"], width=max(1, round(2 * s)))
        self.create_text(x + 30 * s, self.y + 12 * s, anchor="w", text=title, fill=C["text"], font=canvas_font(self, 19, family="title"))
        self.fresh, self.row = False, self.y
        self.y += 40 * s
        if not comics:
            self.empty(empty)
            return
        keys = tuple(comic["id"] for comic in comics)
        self.shown = (keys, self.shown[1] if self.shown[0] == keys else 0)       # aynı kapaklar: kalınan yerde dur
        self._lay_covers(comics, data, command)
        self.y += (COVER[1] + 44) * s

    def _lay_covers(self, comics, data, command):
        """Görünen kapakları ve okları çizer (oklara basınca yalnızca burası yenilenir)."""
        s, step, right, y = self.s, (COVER[0] + 14) * self.s, self.pad + self.room, self.row + 12 * self.s
        self.delete("kapak")
        self.clear_spots("kapak")
        fit = max(1, int((self.room + 14 * s) // step))
        first = max(0, min(self.shown[1], len(comics) - fit))
        self.shown, shown = (self.shown[0], first), comics[first:first + fit]
        if len(comics) > fit:
            for icon, target, on in (("chevron_right", first + fit, first + fit < len(comics)), ("chevron_left", first - fit, first > 0)):
                box = (right - 29 * s, y - 15 * s, right, y + 15 * s)
                back = self.create_rectangle(*box, fill=C["card"], outline=C["border"], width=max(1, round(2 * s)), tags="kapak")
                self.create_image((box[0] + box[2]) / 2, y, image=self._icon(icon, int(12 * s), C["text"] if on else C["faint"]), tags="kapak")
                if on:
                    self.spot(box, lambda t=target: self._turn_covers(t, comics, data, command),
                              lambda inside, b=back: self.itemconfigure(b, fill=C["card_hover" if inside else "card"]), "kapak")
                right -= 36 * s
        count = f"{first + 1}–{first + len(shown)} / {len(comics)}" if len(comics) > fit else str(len(comics))
        self.create_text(right - 4 * s, y, anchor="e", text=count, fill=C["faint"], font=canvas_font(self, 11), tags="kapak")
        for i, comic in enumerate(shown):
            self.cover(comic, self.pad + i * step, self.row + 40 * s, data, command)

    def _turn_covers(self, first, comics, data, command):
        self.shown = (self.shown[0], first)
        self._lay_covers(comics, data, command)

    # ---- Kişisel not
    def note(self, app, kind, ref_id):
        """Not kutusu (My Collection › Notlarım'da da listelenir). Kaydedilmemiş yazı, kulakçık değişince kaybolmaz."""
        s, data = self.s, app.data
        self.y += 20 * s
        x, top, line = self.pad, self.y, max(1, round(2 * s))
        if self.box is None:
            self.box = tk.Text(self, height=4, width=10, font=canvas_font(self, 13), bg=C["input"], fg=C["text"], insertbackground=C["text"],
                               selectbackground=C["maroon"], relief="flat", bd=0, highlightthickness=0, wrap="word", padx=int(9 * s),
                               pady=int(7 * s), undo=True)
            self.box.bind("<MouseWheel>", self._wheel_on_note)
        saved = data.personal_note(kind, ref_id)
        if self.noted != (kind, ref_id, saved):
            self.noted = kind, ref_id, saved
            self.box.delete("1.0", "end")
            self.box.insert("1.0", saved)
            self.box.edit_reset()
        self.create_image(x + 18 * s, top + 27 * s, anchor="w", image=self._icon("note", int(13 * s), C["gold"]))
        self.create_text(x + 35 * s, top + 28 * s, anchor="w", text="KİŞİSEL NOTUM", fill=C["muted"], font=canvas_font(self, 10, "bold"))
        self.info = self.create_text(x + self.room - 18 * s, top + 28 * s, anchor="e", fill=C["faint"], font=canvas_font(self, 10))
        self._tell_note(data)
        pad, self.y, self.pad = self.pad, top + 47 * s, self.pad + int(18 * s)
        self.widget("not", self.box, 100, gap=8)
        for text, kind_, command in (("Notu kaydet", "yellow", self._save_note), ("Notu sil", "white", self._clear_note)):
            x += self.label_button(x + 17 * s, self.y, text, lambda c=command: c(app), kind_, 13)[0] + 6 * s
        self.pad, self.y = pad, self.y + 41 * s
        self.create_rectangle(pad + line / 2, top + line / 2, pad + self.room - line / 2, self.y, outline=C["border"], width=line)
        self.y += 10 * s

    def _tell_note(self, data):
        note = data.user["notes"].get("{}:{}".format(*self.noted))
        self.itemconfigure(self.info, text=f"son düzenleme: {note['updated_at']}" if isinstance(note, dict) else
                           f"en fazla {config.MAX_NOTE} karakter")

    def _save_note(self, app):
        kind, ref_id, _saved = self.noted
        try:
            saved = app.data.set_personal_note(kind, ref_id, self.box.get("1.0", "end"))
        except ValueError as error:
            app.toast(str(error), "error")
            return
        self.noted = kind, ref_id, app.data.personal_note(kind, ref_id)
        app.toast("Kişisel not kaydedildi" if saved else "Not boş olduğu için silindi", "success")
        self._tell_note(app.data)

    def _clear_note(self, app):
        self.box.delete("1.0", "end")
        self._save_note(app)

    def _wheel_on_note(self, event):
        """Not kutusuna sığıyorsa tekerlek, altındaki kâğıdı kaydırır."""
        if self.box.yview() == (0.0, 1.0):
            self._scroll(-1 if event.delta > 0 else 1)
            return "break"
