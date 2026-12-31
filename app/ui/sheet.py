"""
sheet.py — Kaydırılabilen kâğıt: üstüne yukarıdan aşağı yazı, satır ve düğme yazılan tuval.

Kullanımı:
    sheet.begin()                      # kâğıdı siler (içine gömülü yazı kutuları silinmez)
    sheet.heading("Şüpheliler")
    sheet.text("…")                    # her çağrı bir öncekinin altına yazar
    sheet.rows([...], columns=2)
    sheet.end()                        # kaydırma alanını ayarlar, kullanılmayan kutuları gizler

Yüzlerce küçük parça (widget) yerine tek tuval kullanıldığı için kâğıt birkaç milisaniyede yeniden yazılır.
Portre ve kapaklar diskten okunabildiği için yazılar göründükten sonra, küçük parçalar hâlinde konur.  [VERİ YAPISI: QUEUE]
"""

import time
import tkinter as tk

from PIL import ImageTk

from app import config
from app.core import courtesy, images, print_art
from app.data_structures.queue import Queue
from app.ui import animation
from app.ui.office import InkCanvas, Mute
from app.ui.widgets import canvas_font, comic_details, poster_state, truncate, ui_scale

C = config.COLORS
MARKER = "#FFE27A"                               # işaret kalemi
COVER = (128, 192)                               # kâğıttaki kapakların boyu


def _ringed(d, color):
    """Satırdaki portrenin ölçüleri: çapı, halkasının rengi ve kalınlığı (bkz. images.avatar_pil)."""
    return d, color, max(2, d // 18) if color else 0


class Sheet(InkCanvas):
    BAR, TAIL = 5, 20                            # kaydırma çubuğunun eni; en alttaki boşluk

    def __init__(self, master, bg="#FAF4E3"):
        super().__init__(master, bg=bg)
        self.s, self.paper = ui_scale(self), bg
        self.width_px, self.y, self.pad = 300, 0, int(16 * self.s)
        self.faces, self._changes = {}, images.changes       # [VERİ YAPISI: DICTIONARY] (karakter, boy) -> hazır portre
        self.waiting, self._job = Queue(), None
        self._windows, self._used, self._marks = {}, set(), 0
        self.roll, self._grip = animation.Roll(self), 0
        self.thumb = tk.Frame(self, bg="#CDBF9F")
        self.thumb.bind("<Button-1>", self._grab)
        self.thumb.bind("<B1-Motion>", self._drag)
        self.configure(yscrollcommand=self._scrolled)
        self.on_wheel(lambda delta: self._scroll(-1 if delta > 0 else 1))

    # ---- Kaydırma
    def _scroll(self, step):
        """Tekerleğin bir adımı."""
        if self.roll.step(step * .22):
            self._set_hot(None)

    def _scrolled(self, first, last):
        first, last = float(first), float(last)
        if last - first >= .999:
            self.thumb.place_forget()
        else:
            self.thumb.place(relx=1, x=-2, rely=first, relheight=last - first, width=max(4, int(self.BAR * self.s)), anchor="ne")

    def _grab(self, event):
        self.roll.stop()
        self._grip = event.y                     # çubuğun neresinden tutuldu

    def _drag(self, event):
        self.yview_moveto((event.y_root - self.winfo_rooty() - self._grip) / max(1, self.winfo_height()))

    def spot_at(self, x, y):
        return super().spot_at(self.canvasx(x), self.canvasy(y))          # alanlar kâğıdın kendi ölçüsündedir

    # ---- Baştan yazma
    def begin(self, width=None):
        self.roll.stop()
        self.width_px = width or self.width_px
        self.position = self.yview()[0]
        if self._changes != images.changes:      # bir görsel değişti: portreler yeniden hazırlanır
            self.faces, self._changes = {}, images.changes
        self.clear_spots()
        self.waiting.clear()
        for item in self.find_all():
            if self.type(item) != "window":
                self.delete(item)
        self.photos, self._used, self._marks = {}, set(), 0
        self.y = int(14 * self.s)

    def end(self, keep=True):
        for name, item in self._windows.items():
            if name not in self._used:
                if str(self.tk.call("focus")) == self.itemcget(item, "window"):
                    self.focus_set()             # görünmeyen kutuya yazı yazılmasın
                self.itemconfigure(item, state="hidden")
        self.configure(scrollregion=(0, 0, self.width_px, max(self.y + self.TAIL * self.s, 1)))
        self.yview_moveto(self.position if keep else 0.0)

    def later(self, work):
        """Kâğıt göründükten sonra yapılacak iş (portre, kapak): yazılar resimleri beklemez."""
        self.waiting.enqueue(work)
        if self._job is None:
            self._job = self.after(1, self._catch_up)

    def _catch_up(self):
        self._job = None
        end = time.perf_counter() + .012
        while not self.waiting.is_empty() and time.perf_counter() < end:
            self.waiting.dequeue()()
        if not self.waiting.is_empty():
            self._job = self.after(4, self._catch_up)

    @property
    def room(self):
        """Yazı alanının genişliği."""
        return self.width_px - 2 * self.pad

    # ---- Parçalar
    def space(self, amount):
        self.y += amount * self.s

    def text(self, text, size=13, weight="normal", color=None, family=None, indent=0, gap=5, command=None, anchor="nw"):
        """Satırlara bölünen yazı; command verilirse tıklanabilir."""
        x = self.pad + indent * self.s
        item = self.create_text(x, self.y, anchor=anchor, text=text, width=self.room - indent * self.s, justify="left",
                                fill=color or C["text"], font=canvas_font(self, size, weight, family))
        box = self.bbox(item)
        if command:
            self.spot(box, command, lambda on: self.itemconfigure(item, fill=C["red"] if on else color or C["text"]))
        self.y = box[3] + gap * self.s
        return item

    def heading(self, text, note="", top=12):
        """Bölüm başlığı: harfleme ve altında kalem çizgisi."""
        s = self.s
        self.y += top * s
        item = self.create_text(self.pad, self.y, anchor="nw", text=text, fill=C["text"], font=canvas_font(self, 17, family="title"))
        box = self.bbox(item)
        if note:
            self.create_text(self.pad + self.room, box[3] - 2 * s, anchor="se", text=note, fill=C["faint"], font=canvas_font(self, 11))
        self.create_line(self.pad, box[3] + 1 * s, self.pad + self.room, box[3] + 1 * s, fill=C["text"], width=max(1, int(2 * s)))
        self.y = box[3] + 9 * s

    def words(self, options, command, size=12.5):
        """Yan yana seçenekler: [(yazı, değer, seçili mi)]. Seçili olanın üstünden işaret kalemi geçilmiştir."""
        s, x, high = self.s, self.pad, 23 * self.s
        for label, value, on in options:
            item = self.create_text(x + 6 * s, self.y + high / 2, anchor="w", text=label, fill=C["text"] if on else C["muted"],
                                    font=canvas_font(self, size, "bold"))
            x0, _y0, x1, _y1 = self.bbox(item)
            if x1 + 6 * s > self.pad + self.room and x > self.pad:
                self.y += high + 3 * s
                x = self.pad
                self.coords(item, x + 6 * s, self.y + high / 2)
                x0, _y0, x1, _y1 = self.bbox(item)
            if on:
                mark = self.create_polygon(x0 - 6 * s, self.y + 3 * s, x1 + 7 * s, self.y + 1 * s, x1 + 4 * s, self.y + high - 2 * s,
                                           x0 - 4 * s, self.y + high, fill=MARKER, outline="")
                self.tag_lower(mark, item)
            self.spot((x0 - 6 * s, self.y, x1 + 6 * s, self.y + high), lambda v=value: command(v),
                      None if on else lambda inside, i=item: self.itemconfigure(i, fill=C["red"] if inside else C["muted"]))
            x = x1 + 10 * s
        self.y += high + 8 * s

    def buttons(self, items, size=13):
        """Yan yana düğmeler: [(yazı, tür, işlev)]; sığmayan alt satıra geçer."""
        s, x, high = self.s, self.pad, 0
        for text, kind, command in items:
            count = len(self.spots)
            w, h = self.label_button(x, self.y, text, command, kind, size)
            if x + w > self.pad + self.room and x > self.pad:
                del self.spots[count:]
                self.delete(self.find_all()[-1])
                x, self.y = self.pad, self.y + h + 6 * s
                w, h = self.label_button(x, self.y, text, command, kind, size)
            x, high = x + w + 6 * s, h
        self.y += high + 9 * s

    def check(self, text, on, command, size=13, gap=12):
        """Onay kutusu."""
        s, x, y, side = self.s, self.pad, self.y, 19 * self.s
        self.create_rectangle(x, y, x + side, y + side, fill=C["red"] if on else "#FFFFFF", outline=C["text"], width=max(1, int(2 * s)))
        if on:
            self.create_image(x + side / 2, y + side / 2, image=self._icon("check", int(12 * s), "#FFFFFF"))
        item = self.create_text(x + side + 9 * s, y + side / 2, anchor="w", text=text, fill=C["text"], font=canvas_font(self, size))
        self.spot((x, y, self.bbox(item)[2], y + side), command, lambda inside: self.itemconfigure(item, fill=C["red"] if inside else C["text"]))
        self.y += side + gap * s

    def profile(self, photo, tag, tone, name, note):
        """Kimlik: solda fotoğraf; sağında renkli etiket, harflemeyle ad ve küçük bir not."""
        s, x, top = self.s, self.pad, self.y
        self.picture(x, top, photo, name="kimlik")
        self.create_rectangle(x, top, x + photo.width, top + photo.height, outline=C["text"], width=max(1, int(2 * s)))
        left, y = x + photo.width + 13 * s, top
        if tag:
            look = print_art.caption(tag, int(12 * s), tone, config.ink_on(tone), line=max(1, int(1.5 * s)), pad=(.6, .16))
            self.picture(left, y, look, name="kimlik_etiketi")
            y += look.height + 5 * s
        title = self.create_text(left, y, anchor="nw", text=name, width=x + self.room - left, fill=C["text"], font=canvas_font(self, 20, family="title"))
        note = self.create_text(left, self.bbox(title)[3] + 1 * s, anchor="nw", text=note, fill=C["muted"], font=canvas_font(self, 12))
        self.y = max(top + photo.height, self.bbox(note)[3]) + 11 * s

    def fact(self, icon, title, text=""):
        """Simgeli bilgi kutusu."""
        s, x, top = self.s, self.pad, self.y
        self.create_image(x + 17 * s, top + 16 * s, image=self._icon(icon, int(14 * s), C["gold"]))
        self.clipped(x + 30 * s, top + 16 * s, title, self.room - 40 * s, canvas_font(self, 13, "bold"), C["gold"])
        self.y = top + 28 * s
        if text:
            item = self.create_text(x + 10 * s, self.y, anchor="nw", text=text, width=self.room - 20 * s, fill=C["muted"], font=canvas_font(self, 12))
            self.y = self.bbox(item)[3] + 8 * s
        self.tag_lower(self.create_rectangle(x, top, x + self.room, self.y, fill=C["card"], outline=""))
        self.y += 11 * s

    def bond(self, text, color, tone, height=44):
        """Alt alta iki satırın arasındaki bağ: portreden portreye inen renkli çizgi ve bağın adı."""
        s, x = self.s, self.pad + 4 * self.s + int(height * self.s * .84) / 2
        self.create_line(x, self.y - 7 * s, x, self.y + 17 * s, fill=color, width=max(2, int(4 * s)))
        self.create_text(x + 14 * s, self.y + 5 * s, anchor="w", text=text, fill=tone, font=canvas_font(self, 12, "bold"))
        self.y += 18 * s

    def rows(self, entries, columns=1, height=44):
        """Portreli satırlar. entry: {title, sub, color, character | icon, marked, command, right: [(simge, işlev)]}"""
        s = self.s
        cell, high = self.room / columns, height * s
        for index, entry in enumerate(entries):
            column = index % columns
            if index and column == 0:
                self.y += high + 3 * s
            self._row(entry, self.pad + column * cell, self.y, cell - (6 * s if columns > 1 else 0), high)
        if entries:
            self.y += high + 8 * s

    def _row(self, entry, x, y, w, h):
        s, d, command = self.s, int(h * .84), entry.get("command")
        back = self.create_rectangle(x, y, x + w, y + h, fill=MARKER if entry.get("marked") else self.paper, outline="", width=0)
        self.create_line(x, y + h + 1, x + w, y + h + 1, fill="#D9CBAA")
        if entry.get("character"):
            self._face(entry["character"], x + 4 * s + d / 2, y + h / 2, d, entry.get("color"))
        elif entry.get("icon"):
            self.create_image(x + 4 * s + d / 2, y + h / 2, image=self._icon(entry["icon"], int(d * .5), C["muted"]))
        left, right = x + d + 12 * s, x + w - 4 * s
        if command:                              # satırın alanı önce, üstündeki küçük düğmeler sonra eklenir
            self.spot((x, y, x + w, y + h), command, lambda on: self.itemconfigure(back, outline=C["red"] if on else "", width=2 * s if on else 0))
        for name, action in entry.get("right", []):
            photo = [self._icon(name, int(14 * s), C["muted"]), self._icon(name, int(14 * s), C["red"])]
            item = self.create_image(right - 10 * s, y + h / 2, image=photo[0])
            self.spot((right - 21 * s, y, right + 1 * s, y + h), action, lambda on, i=item, p=photo: self.itemconfigure(i, image=p[1 if on else 0]))
            right -= 24 * s
        if entry.get("marked"):                  # raptiye
            r = 4 * s
            self.create_oval(right - 2 * r - 2 * s, y + 5 * s, right - 2 * s, y + 5 * s + 2 * r, fill=C["red"], outline=C["text"])
        middle = y + h * (.33 if entry.get("sub") else .5)
        self.clipped(left, middle, entry["title"], right - left - (12 * s if entry.get("marked") else 0), canvas_font(self, 13, "bold"), C["text"])
        if entry.get("sub"):
            self.clipped(left, y + h * .73, entry["sub"], right - left, canvas_font(self, 11), entry.get("tone") or C["muted"])

    def _icon(self, name, size, color):
        key = (name, size, color)
        if key not in self.faces:
            self.faces[key] = ImageTk.PhotoImage(images.icon_pil(name, size, color), master=self)
        return self.faces[key]

    def _face(self, character, x, y, d, ring):
        """Portre hazırsa hemen, değilse sırası gelince konur."""
        key = (character["id"], d, ring)
        if key in self.faces:
            self.create_image(x, y, image=self.faces[key])
            return
        r = d / 2
        circle = self.create_oval(x - r, y - r, x + r, y + r, fill=C["card"], outline=ring or C["border"])

        def place():
            self.delete(circle)
            if key not in self.faces:
                self.faces[key] = ImageTk.PhotoImage(images.avatar_pil(character, *_ringed(d, ring)), master=self)
            self.create_image(x, y, image=self.faces[key])
        self.later(place)

    def cover(self, comic, x, y, data, command, colors=C):
        """Kapak, altında ad ve yıl · yazar. Fare üstüne gelince kapak koyulaşır, ortasında oynat simgesi belirir."""
        s, (w, h), key = self.s, COVER, comic["id"]
        state = poster_state(comic, data.reading_record(key), data.reading_progress(key))
        back = self.create_rectangle(x, y, x + w * s, y + h * s, fill=colors["card"], width=0, tags="kapak")
        picture = self.create_image(x, y, anchor="nw", tags="kapak")
        name = self.create_text(x, y + (h + 18) * s, anchor="w", text=truncate(data.comic_display_title(comic), 17), fill=colors["text"],
                                font=canvas_font(self, 12, "bold"), tags="kapak")
        self.create_text(x, y + (h + 36) * s, anchor="w", text=truncate(comic_details(comic), 21), fill=colors["muted"],
                         font=canvas_font(self, 11), tags="kapak")

        def paint(on=False):
            self.photos[f"kapak{key}"] = photo = images.comic_poster(comic, COVER, hover=on, **state).create_scaled_photo_image(s, "dark")
            self.itemconfigure(picture, image=photo)
            self.itemconfigure(back, fill="")

        def hover(on):
            paint(on)
            self.itemconfigure(name, fill=colors["gold"] if on else colors["text"])
        self.later(paint)
        self.spot((x, y, x + w * s, y + (h + 44) * s), lambda: command(key), hover, "kapak")

    def widget(self, name, widget, height, gap=8):
        """Yazı kutusu gibi gerçek bir parça. Kâğıt yeniden yazılınca silinmez, yalnızca yeri güncellenir (yazı ve imleç kalır)."""
        self._used.add(name)
        options = {"width": int(self.room), "height": int(height * self.s), "state": "normal"}
        if name in self._windows:
            self.coords(self._windows[name], self.pad, int(self.y))
            self.itemconfigure(self._windows[name], **options)
        else:
            self._windows[name] = self.create_window(self.pad, int(self.y), anchor="nw", window=widget, **options)
        self.y += (height + gap) * self.s

    def show(self, name):
        """Adı verilen yazı kutusu görünene kadar kâğıdı kaydırır."""
        if name in self._windows:
            total = max(1, float(self.cget("scrollregion").split()[3]))
            self.yview_moveto(max(0.0, (self.coords(self._windows[name])[1] - 60 * self.s) / total))

    def understudy(self, view):
        return DrySheet(view.s)

    def destroy(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        super().destroy()


class DrySheet(Mute):
    """Kâğıdın ekransız dublörü (bkz. office.DryView): satırların portrelerini önbelleğe çizer, gerisini yutar."""

    def __init__(self, s):
        self.s = s

    def rows(self, entries, columns=1, height=44):
        for entry in entries:
            if entry.get("character"):
                courtesy.give_way()
                images.avatar_pil(entry["character"], *_ringed(int(height * self.s * .84), entry.get("color")))


def note_field(master, height=3):
    """Kâğıdın üstündeki çok satırlı yazı kutusu."""
    s = ui_scale(master)
    return tk.Text(master, height=height, width=10, wrap="word", bg="#FFFFFF", fg="#17130F", insertbackground="#17130F", relief="flat",
                   bd=0, highlightthickness=max(1, int(1.5 * s)), highlightbackground="#17130F", highlightcolor="#D9241C",
                   font=canvas_font(master, 13.5), padx=int(9 * s), pady=int(7 * s), undo=True)
