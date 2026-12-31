"""
slab.py — Gizli Doom sayfasının taş levhaları (o sayfanın köşeleri yuvarlaktır, renkleri ve yazı tipleri kendinindir).

    pill()  : küçük yuvarlak köşeli şekil (etiket, düğme, seçili sekme)
    plate() : kart zemini
    knob()  : simgeli düğme
    Slab    : bir sekmenin kaydırılabilen içeriği; kartlar yan yana ya da alt alta aynı tuvale yazılır (bkz. sheet.py)
    Panel   : içinde tek bir parça (kaydırılan liste, zaman çizelgesi) duran kart
    TabBar  : sekmeler ve sağdaki düğmeler

HIZ: Eskiden her kart, satır ve etiket ayrı bir pencere parçasıydı (sekme başına ~100 parça); sayfa ilk açılırken program
~0,7 saniye donuyordu. Şimdi bir sekme ~15 ms'de yazılır.
"""

from PIL import Image, ImageDraw

from app import config
from app.core import images, print_art
from app.ui.office import InkCanvas
from app.ui.sheet import Sheet
from app.ui.widgets import canvas_font, measure, ui_scale

D = config.DOOM_COLORS


def _shape(w, h, r, inset=0):
    """Yuvarlak köşeli dikdörtgenin maskesi (kenarı pürüzsüz olsun diye 4 kat büyük çizilip küçültülür)."""
    k = 4
    big = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(big).rounded_rectangle((inset * k, inset * k, (w - inset) * k - 1, (h - inset) * k - 1), (r - inset) * k, fill=255)
    return big.reduce(k)


@print_art.shared(160)
def pill(w, h, r, fill, edge="", line=1):
    """Yuvarlak köşeli küçük şekil (RGBA). edge: kenar çizgisinin rengi."""
    img = Image.new("RGB", (w, h), edge or fill)
    if edge:
        img.paste(fill, (0, 0), _shape(w, h, r, line))
    img.putalpha(_shape(w, h, r))
    return img


@print_art.shared(80)
def _corner(r, fill, edge, line, turn):
    """Kartın bir köşesi. turn: sol üstten başlayıp saat yönünde kaçıncı."""
    x, y = ((0, 0), (r, 0), (r, r), (0, r))[turn]
    return pill(2 * r, 2 * r, r, fill, edge, line).crop((x, y, x + r, y + r))


def plate(canvas, x0, y0, x1, y1, tag="levha", fill=D["panel"], edge=D["stone_light"]):
    """Kart zemini: dolgu, dört kenar çizgisi (edge="" ise yok) ve dört köşe resmi. Tuvalde yazılı olanların altına girer."""
    s = ui_scale(canvas)
    r, line = int(14 * s), max(1, int(s))
    for *box, color in ((x0 + r, y0, x1 - r, y1, fill), (x0, y0 + r, x1, y1 - r, fill), (x0 + r, y0, x1 - r, y0 + line, edge),
                        (x0 + r, y1 - line, x1 - r, y1, edge), (x0, y0 + r, x0 + line, y1 - r, edge), (x1 - line, y0 + r, x1, y1 - r, edge)):
        if color:
            canvas.create_rectangle(*box, fill=color, width=0, tags=tag)
    for turn, (x, y) in enumerate(((x0, y0), (x1 - r, y0), (x1 - r, y1 - r), (x0, y1 - r))):
        look = _corner(r, fill, edge, line, turn)
        canvas.create_image(x, y, anchor="nw", image=canvas.photo(id(look), look), tags=tag)
    canvas.tag_lower(tag)


def knob(canvas, x, y, text, icon, command, fill, hover, color=D["text"], high=32, right=False, wide=0, size=12):
    """Simgeli düğme. x: sol kenarı (right=True ise sağ kenarı); wide: sabit en (verilmezse yazı kadar). Diğer kenarını döndürür."""
    s, face, glyph = ui_scale(canvas), canvas_font(canvas, size, "bold"), size + 2
    needed, h = measure(canvas, face)(text) + int((35 + glyph) * s), int(high * s)
    w = int(wide * s) or needed
    x, y = int(x - w if right else x), int(y)
    left = x + (w - needed) / 2
    looks = [canvas.photo((text, tone), pill(w, h, int(10 * s), tone)) if tone else "" for tone in (fill, hover)]
    back = canvas.create_image(x, y, anchor="nw", image=looks[0])
    canvas.create_image(left + (12 + glyph / 2) * s, y + h / 2, image=canvas.photo((text, icon), images.icon_pil(icon, int(glyph * s), color)))
    canvas.create_text(left + (24 + glyph) * s, y + h / 2, anchor="w", text=text, fill=color, font=face)
    canvas.spot((x, y, x + w, y + h), command, lambda on: canvas.itemconfigure(back, image=looks[1 if on else 0]))
    return x if right else x + w


class Slab(Sheet):
    """write(levha): kartları yazan işlev; levhanın eni değişince yeniden çağrılır."""

    BAR, TAIL = 4, 0

    def __init__(self, master, write):
        super().__init__(master, bg=D["bg"])
        self.write, self.inner, self.reach, self.wide = write, 0, 0, 0
        self.thumb.configure(bg=D["card_hover"])
        self.bind("<Configure>", self._resized, add="+")

    def _resized(self, event):
        if event.width != self.wide:
            self.wide = event.width
            self.begin(event.width - int(10 * self.s))           # sağda kaydırma çubuğunun payı
            self.y = 0
            self.write(self)
            self.end()

    @property
    def room(self):
        """Yazılan kartın iç genişliği."""
        return self.inner

    def cards(self, *cards):
        """Yan yana, eşit genişlikte kartlar; hepsi en uzunu kadar uzar. card: (başlık, küçük yazı, içeriğini yazan işlev)"""
        s, top, gap = self.s, int(self.y), int(16 * self.s)
        wide, self.reach = (self.width_px - gap * (len(cards) - 1)) // len(cards), 0
        for i, (title, note, write) in enumerate(cards):
            self.pad, self.inner = i * (wide + gap) + int(16 * s), wide - int(32 * s)
            self.create_text(self.pad, top + 24 * s, anchor="w", text=title, fill=D["brass"], font=canvas_font(self, 17, family="title"))
            self.create_text(self.pad, top + 50 * s, anchor="w", text=note, fill=D["muted"], font=canvas_font(self, 11))
            self.y = top + (70 if note else 42) * s
            write()
            self.reach = max(self.reach, self.y)                 # satırdaki kartların en uzunu
        bottom = int(self.reach + 14 * s)
        for i in range(len(cards)):
            plate(self, i * (wide + gap), top, i * (wide + gap) + wide, bottom)
        self.y = bottom + int(14 * s)

    # ---- Kartların içindekiler
    def facts(self, mapping, left, highlight=()):
        """[VERİ YAPISI: DICTIONARY] 'ad -> değer' sözlüğünü satır satır yazar. left: değerlerin soldan uzaklığı."""
        for name, value in mapping.items():
            glow = name in highlight
            self.create_text(self.pad, self.y + 17 * self.s, anchor="w", text=name, fill=D["muted"], font=canvas_font(self, 11, "bold"))
            self.beside(left, value, 34, D["glow" if glow else "text"], canvas_font(self, 12, "bold" if glow else "normal"))

    def beside(self, left, text, least, color, face):
        """Satırın sağındaki yazı: sığmazsa alt satıra geçer ve satır uzar, tek satırsa ortada durur. least: satırın en az boyu."""
        s = self.s
        item = self.create_text(self.pad + left * s, self.y, anchor="nw", text=text, width=max(60, self.room - left * s), fill=color, font=face)
        box = self.bbox(item)
        high = max(least * s, box[3] - box[1] + 6 * s)
        self.move(item, 0, (high - box[3] + box[1]) / 2)
        self.y += high

    def pair(self, x, y, title, note, color=D["text"]):
        """Kalın ad ve altında küçük açıklaması."""
        self.create_text(x, y + 11 * self.s, anchor="w", text=title, fill=color, font=canvas_font(self, 12, "bold"))
        self.create_text(x, y + 27 * self.s, anchor="w", text=note, fill=D["muted"], font=canvas_font(self, 11))

    def badges(self, names, columns=3):
        """Küçük etiketler: aynı sütundakiler alt alta hizalanır."""
        s, face = self.s, canvas_font(self, 11, "bold")
        width, x, high = measure(self, face), self.pad, int(24 * s)
        for column in range(columns):
            widths = []
            for row, name in enumerate(names[column::columns]):
                widths.append(width(f" {name} ") + int(16 * s))
                y = int(self.y + (3 + 30 * row) * s)
                self.create_image(x, y, anchor="nw", image=self.photo(name, pill(widths[-1], high, int(8 * s), D["card"])))
                self.create_text(x + widths[-1] / 2, y + high / 2, text=name, fill=D["brass"], font=face)
            x += max(widths, default=0) + int(6 * s)
        self.y += 30 * s * -(-len(names) // columns)


class Panel(InkCanvas):
    """hold(parça): parçayı kartın içine, kenarlardan (x, y) kadar içeride yerleştirir."""

    def __init__(self, master, edge=D["stone_light"], **options):
        super().__init__(master, bg=D["bg"], **options)
        self.edge = edge
        self.bind("<Configure>", self._resized)

    def _resized(self, event):
        self.delete("levha")
        plate(self, 0, 0, event.width, event.height, edge=self.edge)

    def hold(self, child, x, y):
        x, y = int(x * ui_scale(self)), int(y * ui_scale(self))
        child.place(x=x, y=y, relwidth=1, relheight=1, width=-2 * x, height=-2 * y)


class TabBar(InkCanvas):
    """actions: sağdaki düğmeler, sağdan sola: (yazı, simge, işlev, zemin, fare üstündeyken, yazı rengi). select(ad): sekmeye
    tıklanınca çağrılır."""

    def __init__(self, master, names, select, actions):
        self.s = ui_scale(master)
        super().__init__(master, bg=D["bg"], width=1, height=int(34 * self.s))
        self.names, self.select, self.actions, self.current, self.note = names, select, actions, names[0], ""
        self.bind("<Configure>", lambda _e: self.draw())

    def set(self, name):
        if name != self.current:
            self.current = name
            self.draw()

    def tell(self, note):
        """Düğmelerin solundaki soluk yazı."""
        if note != self.note:
            self.note = note
            self.draw()

    def draw(self):
        self.delete("all")
        self.clear_spots()
        s, h, x, face = self.s, int(34 * self.s), 0, canvas_font(self, 12, "bold")
        width = measure(self, face)
        for name in self.names:
            w, side, rise, on = width(name) + int(36 * s), int(2 * s), int(3 * s), name == self.current
            looks = [self.photo((name, tone), pill(w - 2 * side, h - 2 * rise, h // 2 - rise, tone))
                     for tone in (D["green" if on else "card"], D["green_hover" if on else "card_hover"])]
            back = self.create_image(x + side, rise, anchor="nw", image=looks[0])
            self.create_text(x + w / 2, h / 2, text=name, fill=D["text"], font=face)
            self.spot((x, 0, x + w, h), None if on else lambda n=name: self.select(n),
                      lambda inside, b=back, p=looks: self.itemconfigure(b, image=p[1 if inside else 0]))
            x += w
        self.tag_lower(self.create_image(0, 0, anchor="nw", image=self.photo("çubuk", pill(x, h, h // 2, D["card"]))))
        right = self.winfo_width()
        for text, icon, command, fill, hover, color in self.actions:
            right = knob(self, right, 0, text, icon, command, fill, hover, color, 34, right=True) - int(6 * s)
        self.create_text(right - 6 * s, h / 2, anchor="e", text=self.note, fill=D["faint"], font=canvas_font(self, 11))
