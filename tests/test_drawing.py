"""
test_drawing.py — Hızlandırılmış çizim araçlarının testleri: sonuç, yavaş yolla çizilenle aynı mı?

    • strips  : dilimlere bölünen resim, Pillow'un tek parça çizdiğiyle aynı
    • Face    : harfleri saklayan yazı tipi, Pillow'un kendi yazısıyla piksel piksel aynı
    • courtesy: arka plandaki iş, ekranda hareket varken bekliyor; program kapanınca bırakılıyor
    • changes : iki resmin farkı, değişen her noktayı kapsıyor
    • Slate   : oyunların çizildiği resim; slab: Doom sayfasının yuvarlak köşeleri
"""

import threading
import time
import unittest
from unittest import mock

import testenv  # noqa: F401  (geçici veri klasörü; app'ten önce)
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

from app import config
from app.core import art3d, courtesy, print_art, strips
from app.ui import animation
from app.ui.slab import pill
from app.ui.slate import Slate


def picture(size=(420, 300), mode="RGB"):
    """Renk geçişli, çizgili deneme resmi."""
    w, h = size
    image = Image.merge("RGB", [Image.linear_gradient("L").rotate(turn).resize(size) for turn in (0, 90, 180)])
    draw = ImageDraw.Draw(image)
    for x in range(0, w, 23):
        draw.line((x, 0, w - x, h), fill=(255, 206, 31), width=3)
    if mode == "RGBA":
        image.putalpha(Image.radial_gradient("L").resize(size))
    return image


def gap(a, b):
    """İki resmin gri zeminde görünen farkı: (bir noktadaki en büyüğü, ortalaması)."""
    a, b = (Image.alpha_composite(Image.new("RGBA", image.size, (128, 128, 128, 255)), image.convert("RGBA")) for image in (a, b))
    stat = ImageStat.Stat(ImageChops.difference(a, b))
    return max(high for _low, high in stat.extrema), max(stat.mean)


class StripTests(unittest.TestCase):

    def test_resize_matches_pillow(self):
        for mode in ("RGB", "RGBA"):
            source = picture(mode=mode)
            for size, resample, box, most in (((300, 240), Image.LANCZOS, None, 2), ((640, 400), Image.BILINEAR, (30.5, 20, 210, 180.25), 2),
                                              ((700, 520), Image.BICUBIC, None, 40)):    # (büyütürken yalnızca keskin kenarlarda)
                fast, slow = strips.resize(source, size, resample, box), source.resize(size, resample, box)
                self.assertEqual((fast.size, fast.mode), (slow.size, slow.mode))
                largest, mean = gap(fast, slow)
                self.assertLessEqual(largest, most, (mode, size))
                self.assertLess(mean, .2, (mode, size))

    def test_rotate_and_transform_match_pillow(self):
        source = picture()
        for angle in (90, 7.5, -32):
            self.assertLessEqual(gap(strips.rotate(source, angle), source.rotate(angle, Image.BICUBIC, expand=True))[0], 2, angle)
        data = (1.1, .1, -20, .05, .95, 8, .0002, .0001)
        self.assertLessEqual(gap(strips.transform(source, (400, 300), Image.PERSPECTIVE, data),
                                 source.transform((400, 300), Image.PERSPECTIVE, data, Image.BICUBIC))[0], 2)


class FaceTests(unittest.TestCase):

    def test_text_is_the_same_as_pillows(self):
        path = f"{config.FONTS_DIR}/{config.FONT_FILES['kalin']}"
        plain, kept = ImageFont.truetype(path, 21, layout_engine=ImageFont.Layout.BASIC), print_art.font("kalin", 21)
        text = "Şüpheli İĞNELENDİ, 3. dosya: çöz!"
        self.assertEqual(kept.getlength(text), plain.getlength(text))
        for anchor in ("la", "mm", "rs"):
            pair = []
            for face in (plain, kept):
                pair.append(Image.new("RGB", (460, 60), (250, 244, 227)))
                ImageDraw.Draw(pair[-1]).text((230, 30), text, fill=(23, 19, 15), font=face, anchor=anchor)
            self.assertEqual(pair[0].tobytes(), pair[1].tobytes(), anchor)

    def test_signs_missing_from_the_fonts_are_drawn(self):
        face = print_art.font("govde", 24)
        for sign in print_art.SIGNS:
            self.assertGreater(face.getlength(sign), 10)
            self.assertNotEqual(face.getmask(sign).getbbox(), None)

    def test_shared_drawings_are_made_once(self):
        first = print_art.caption("AYNI YAZI", 14)
        self.assertIs(print_art.caption("AYNI YAZI", 14), first)
        self.assertTrue(first.shared)                        # Tk karşılığı da bir kez yapılır (office.stock_photo)
        self.assertIsNot(print_art.caption("AYNI YAZI", 15), first)


class CourtesyTests(unittest.TestCase):
    """give_way(): arayüz çalışırken hazırlık bekler."""

    def setUp(self):
        courtesy.closing(False)
        self.addCleanup(courtesy.closing, False)
        self.steps = []

    def work(self, count=3):
        courtesy.polite()
        try:
            for step in range(count):
                courtesy.give_way()
                self.steps.append(step)
        except courtesy.Closing:
            self.steps.append("kapandı")

    def test_window_itself_never_waits(self):
        courtesy.moving()
        start = time.perf_counter()
        for _ in range(50):
            courtesy.give_way()
        self.assertLess(time.perf_counter() - start, .03)

    def test_background_waits_while_something_moves(self):
        worker = threading.Thread(target=self.work)
        with mock.patch.object(courtesy, "MOTION", .5):          # (bilgisayar meşgulken iki kare arası uzayabilir)
            end = time.perf_counter() + .2
            courtesy.moving()
            worker.start()
            while time.perf_counter() < end:                     # ekrana kareler basılıyor
                courtesy.moving()
                threading.Event().wait(.005)
            self.assertEqual(self.steps, [])
            worker.join(5)                                       # hareket durdu: iş sürer
        self.assertEqual(self.steps, [0, 1, 2])

    def test_closing_drops_the_work(self):
        courtesy.closing()
        worker = threading.Thread(target=self.work)
        worker.start()
        worker.join(5)
        self.assertEqual(self.steps, ["kapandı"])


class PictureTests(unittest.TestCase):

    def test_changes_cover_every_changed_pixel(self):
        old = picture()
        self.assertEqual(art3d.changes(old, old.copy()), [])
        new = old.copy()
        ImageDraw.Draw(new).ellipse((60, 40, 90, 75), fill=(0, 0, 0))
        new.putpixel((400, 280), (1, 2, 3))
        boxes = art3d.changes(old, new)
        self.assertLess(sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in boxes), old.width * old.height / 20)
        patched = old.copy()
        for box in boxes:
            patched.paste(new.crop(box), box[:2])
        self.assertEqual(patched.tobytes(), new.tobytes())

    def test_ready_table_gives_the_same_colors(self):
        source, table = picture().convert("L"), [255 - v // 2 for v in range(256)]
        self.assertEqual(source.point(art3d.Table(table)).tobytes(), source.point(table).tobytes())

    def test_shadow_over_the_globe_equals_the_shadow_on_the_floor(self):
        paper, base = Image.new("RGB", (120, 90), (244, 236, 214)), Image.new("RGB", (300, 200), (120, 140, 160))
        apart = base.copy()
        art3d.lay(base, paper, 140, 50, blur=8)
        dark, x, y = art3d.cast((140, 200), paper.size, 140, 50, blur=8)       # kâğıdın soluna düşen gölge
        apart.paste((10, 5, 2), (x, y), dark)
        left = (0, 0, 140, 200)
        self.assertEqual(apart.crop(left).tobytes(), base.crop(left).tobytes())

    def test_strokes_stay_on_the_line(self):
        for smooth in (False, True):
            board = Image.new("RGB", (200, 120), (255, 255, 255))
            print_art.strokes(board, [([(20, 60), (180, 60)], (200, 30, 30), 5)], smooth)
            self.assertEqual(board.getpixel((100, 60)), (200, 30, 30))
            self.assertEqual(board.getpixel((100, 50)), (255, 255, 255))

    def test_path_grows_from_its_start(self):
        points = [(0, 0), (10, 0), (10, 10)]
        self.assertEqual(animation.trace(points, 0), [(0, 0), (0, 0)])
        self.assertEqual(animation.trace(points, .75), [(0, 0), (10, 0), (10, 5)])
        self.assertEqual(animation.trace(points, 1), points)


class SlateTests(unittest.TestCase):

    def setUp(self):
        self.board = Image.new("RGB", (200, 120), (20, 20, 40))
        self.slate = Slate(self.board, shift=(10, 0))

    def test_shapes_land_where_a_canvas_would_draw_them(self):
        self.slate.create_rectangle(20, 20, 60, 60, fill="#FF0000")
        self.assertEqual(self.board.getpixel((31, 21)), (255, 0, 0))            # kayma eklenmiş
        self.assertEqual(self.board.getpixel((25, 40)), (20, 20, 40))
        self.slate.create_oval(100, 30, 140, 70, fill="#00FF00")
        self.assertEqual(self.board.getpixel((130, 50)), (0, 255, 0))
        self.assertEqual(self.board.getpixel((111, 31)), (20, 20, 40))          # köşesi boş

    def test_text_reports_its_place(self):
        box = self.slate.create_text(80, 60, "Dalga 3", "#FFFFFF", (config.FONT, -20, "bold"))
        self.assertAlmostEqual((box[0] + box[2]) / 2, 80, delta=1)
        self.assertAlmostEqual((box[1] + box[3]) / 2, 60, delta=1)
        self.assertEqual(self.slate.bbox(box), box)
        inked = ImageChops.difference(self.board, Image.new("RGB", self.board.size, (20, 20, 40))).getbbox()
        self.assertGreaterEqual(inked[0], box[0] + 9)
        self.assertLessEqual(inked[2], box[2] + 11)

    def test_doom_shapes_have_round_corners(self):
        look = pill(80, 40, 12, "#1F6B3A", "#C8B26A", 2)
        self.assertEqual(look.getpixel((0, 0))[3], 0)
        self.assertEqual(look.getpixel((40, 20)), (31, 107, 58, 255))
        self.assertEqual(look.getpixel((40, 0)), (200, 178, 106, 255))          # kenar çizgisi


if __name__ == "__main__":
    unittest.main()
