"""
dossier.py — Masanın üstünde açık duran karton dosya. Karakter, çizgi roman ve olay ayrıntıları burada gösterilir.

    Sol yaprak : ataşla tutturulmuş fotoğraf, ad, daktiloyla yazılmış künye ve işlem düğmeleri
    Sağ yaprak : dosya kulakçıkları (sekmeler) ve seçili kulakçığın kâğıdı (kaydırılabilir, bkz. leaf.py)

Sayfa, show(kayıt anahtarı, left=..., tabs=[(ad, yazan işlev)], strip=...) çağırır.

HIZ
    • İki yaprak da tek tuvaldir: dosyayı açmak ~50 ms, kulakçık değiştirmek ~10 ms sürer.
    • Kulakçık değişince sayfa baştan çizilmez, yalnızca kulakçıkların şeridi ve sağ yaprak yenilenir.
    • Kayıt ve veri değişmediyse sağ yaprak yeniden yazılmaz.
    • Dosya ilk kez açılmadan önce karton, kâğıtlar ve düğmeler arka planda hazırlanır (rehearse).
"""

from PIL import Image, ImageDraw

from app import config
from app.core import art3d, print_art
from app.ui import warmup
from app.ui.leaf import Leaf
from app.ui.office import DryView, SceneView, tab_image
from app.ui.widgets import ui_scale

C = config.COLORS
INK, PAPER = print_art.INK, print_art.PAPER
TYPE = config.FONT_MONO


class Dossier(SceneView):
    def __init__(self, page, app, back, back_text):
        super().__init__(page, app, "dossier", lambda _v: self._compose(), back, back_text)
        self.page, self.state = page, None
        self.left, self.tabs, self.strip, self.tab = None, [], None, None
        self.body, self.body_width = Leaf(self), 0
        self.written = None                      # sağ yaprakta ne yazılı: (kaydın durumu, kulakçık, yaprağın eni)
        self._under_tabs = None                  # kulakçıkların altındaki zemin: (resim, x, y)

    def show(self, state, left, tabs, strip=None, same_tabs=False):
        """state: kaydın kimliği + veri sürümü. left(view, x, y, w, h): sol yaprağı çizer. tabs: [(ad, sağ yaprağı yazan işlev)].
        same_tabs: yalnızca sol yaprak değişti (ör. favori işareti); sağdaki olduğu gibi kalır."""
        names = [name for name, _write in tabs]
        same_record = self.state is not None and self.state[0] == state[0]
        if same_tabs and same_record and self.written and self.written[0] == self.state:
            self.written = (state, *self.written[1:])
        self.left, self.tabs, self.strip = left, tabs, strip
        self.tab = self.tab if same_record and self.tab in names else names[0]
        self.state = state
        self.redraw(self.page.winfo_width(), self.page.winfo_height())       # ekrana gelmeden önce: boş tuval hiç görünmez
        self.page.show_view(self)

    def select(self, name):
        if name == self.tab:
            return
        self.tab = name
        if self.w:                               # yalnızca kulakçıkların şeridi ve sağ yaprak değişir
            self.base = self.base.copy()
            self._draw_tabs()
            self.show_floor()
            self._write()

    def _write(self):
        """Seçili kulakçığın yaprağını yazar; üstünde zaten o yazıyorsa dokunmaz."""
        wanted = (self.state, self.tab, self.body_width)
        if self.written == wanted:
            return
        same = self.written is not None and (self.written[0][0], self.written[1]) == (self.state[0], self.tab)
        self.written = wanted
        self.body.begin(self.body_width)
        dict(self.tabs)[self.tab](self.body)
        self.body.end(keep=same)

    def rehearse(self, left):
        """Yan iş parçacığında, ekransız bir kez çizilir: karton zemin, kâğıtlar ve düğmeler önbelleğe girer. left: bkz. show."""
        size, s = self.page._size(), ui_scale(self)

        def work():
            stage = DryDossier(self, size, s)
            left(stage, *stage.lay_leaves()[0])
        if min(size) > 300:                      # (pencere daha ekrana gelmediyse boyu belli değildir)
            warmup.background(work)

    # ---- Çizim
    def lay_leaves(self):
        """Kartonun üstüne iki boş yaprağı koyar; yerlerini (x, y, en, boy) döndürür."""
        s = self.s
        a, b, c, _d = self.surface("dossier")
        x0, y0, x1, y1 = max(12 * s, a[0]), max(8 * s, a[1]), min(self.w - 12 * s, b[0]), min(self.h - 10 * s, c[1])
        middle, head = (x0 + x1) / 2, 62 * s     # head: üstte solda "geri" etiketi, sağda kulakçıklar
        left = x0 + 22 * s, y0 + head, middle - x0 - 44 * s, y1 - y0 - head - 22 * s
        right = middle + 14 * s, y0 + head, x1 - middle - 30 * s, y1 - y0 - head - 22 * s
        self.sheet(*left, (244, 236, 214), angle=0, blur=8)
        self.sheet(*right, print_art.rgb(C["panel"]), blur=8)
        return left, right

    def _compose(self):
        s, (left, (rx, ry, rw, rh)) = self.s, self.lay_leaves()
        top = max(0, int(ry - 40 * s))
        self._under_tabs = (self.base.crop((int(rx), top, self.w, int(ry))), int(rx), top)
        self._place_tabs(rx + 10 * s, ry, rw)
        self._draw_tabs()
        foot = 0
        if self.strip:
            foot = 40 * s
            self.strip(self, rx + 14 * s, ry + rh - foot, rw - 28 * s, foot)
        self.body_width = int(rw - 20 * s)
        self.window("govde", self.body, rx + 12 * s, ry + 12 * s, self.body_width, rh - 20 * s - foot)
        self.left(self, *left)
        self._write()

    def _place_tabs(self, x, bottom, width):
        """Kulakçıkların yeri ve tıklama alanları. Sığmazlarsa yazı küçülür."""
        s, size = self.s, 15 * self.s
        total = sum(tab_image(name, size, PAPER).width for name, _b in self.tabs)
        if total > width - 20 * s:
            size *= (width - 20 * s) / total
        self._tab_places = []
        for i, (name, _b) in enumerate(self.tabs):
            wide, high = tab_image(name, size, PAPER).size
            self._tab_places.append((name, size, x, bottom))
            self.spot((x, bottom - high, x + wide, bottom), lambda n=name: self.select(n))
            x += wide + 2 * s

    def _draw_tabs(self):
        """Kulakçıklar: seçili olan kâğıdın renginde ve biraz daha yüksektir; altları kâğıdın arkasında kalır."""
        tints = [(255, 206, 31), (143, 205, 228), (240, 160, 140), (170, 214, 160)]
        ground, gx, gy = self._under_tabs
        self.base.paste(ground, (gx, gy))
        for i, (name, size, x, bottom) in enumerate(self._tab_places):
            look = tab_image(name, size, print_art.rgb(C["panel"]) if name == self.tab else tints[i % 4])
            y = int(bottom - look.height + (3 if name == self.tab else 1) * self.s)
            look = look.crop((0, 0, look.width, int(bottom) - y))
            self.base.paste(look, (int(x), y), look)

    # ---- Sol yaprakta kullanılan parçalar
    def photograph(self, picture, x, y, angle=-2.5, clip=True):
        """Beyaz kenarlı fotoğraf ve ataş. picture: PIL."""
        s = self.s
        border = int(9 * s)
        card = Image.new("RGB", (picture.width + border * 2, picture.height + border * 2), (252, 250, 243))
        card.paste(picture.convert("RGB"), (border, border))
        ImageDraw.Draw(card).rectangle((0, 0, card.width - 1, card.height - 1), outline=(196, 186, 160))
        box = art3d.lay(self.base, card, x, y, angle, 9 * s, 130, (4 * s, 7 * s))
        if clip:
            look = art3d.paperclip(int(74 * s)).rotate(8, Image.BICUBIC, expand=True)
            self.base.paste(look, (int(x + box[2] * .16), int(y - look.height * .34)), look)
        return box

    def typed(self, x, y, width, rows, size=12, step=23):
        """Daktiloyla yazılmış künye satırları: BAŞLIK ......... değer. Bittiği y'yi döndürür."""
        s = self.s
        face, bold = (TYPE, -int(size * s)), (TYPE, -int(size * s), "bold")
        for label, value in rows:
            left = self.create_text(x, y, anchor="nw", text=label, fill=C["muted"], font=face)
            right = self.bbox(left)[2] + 10 * s
            item = self.create_text(max(x + width * .36, right), y, anchor="nw", text=str(value or "—"), fill=C["text"], font=bold,
                                    width=width - max(width * .36, right - x))
            y = max(y + step * s, self.bbox(item)[3] + 5 * s)
        return y

    def stamps(self, actions, x, y, width, size=13):
        """İşlem düğmeleri: sığmayan alt satıra geçer. actions: (yazı, ikon, komut, stil). Bittiği y'yi döndürür."""
        s, bx, row = self.s, x, 0
        looks = {"primary": "red", "danger": "yellow", "gold": "blue"}
        for text, _icon, command, kind in actions:
            w = print_art.font("harf", size * s * 2).getlength(text) / 2 + size * s * 2.32
            if bx > x and bx + w > x + width:
                bx, y = x, y + row + 6 * s
            w, row = self.label_button(bx, y, text, command, looks.get(kind, "white"), size)
            bx += w + 3 * s
        return y + row

    def stamps_height(self, actions, width, size=13):
        """Düğmelerin kaplayacağı yükseklik (alta yaslamak için)."""
        s, bx, rows = self.s, 0, 1
        for text, *_rest in actions:
            w = print_art.font("harf", size * s * 2).getlength(text) / 2 + size * s * 2.32
            if bx and bx + w > width:
                bx, rows = 0, rows + 1
            bx += w + 3 * s
        return rows * (int(size * s * 2.1) + 6 * s)

    def heading(self, text, x, y, width, size=40, fill=(255, 255, 255), plate=print_art.RED, lines=2):
        """Sığmazsa iki satıra bölünen, sonra küçülen harfleme. Bittiği y'yi döndürür."""
        s = self.s
        words = text.split()
        if lines > 1 and len(words) > 1 and print_art.font("harf", size * s).getlength(text) > width * .95:
            cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
            text = " ".join(words[:cut]) + "\n" + " ".join(words[cut:])
        art = print_art.fit_lettering(text, int(size * s), width, fill=fill, plate=plate, spacing=1.04)
        self.base.paste(art, (int(x - 4 * s), int(y)), art)
        return y + art.height + 4 * s


class DryDossier(DryView):
    """Dosyanın ekransız dublörü (bkz. office.DryView)."""

    lay_leaves, photograph, typed = Dossier.lay_leaves, Dossier.photograph, Dossier.typed
    stamps, stamps_height, heading = Dossier.stamps, Dossier.stamps_height, Dossier.heading
