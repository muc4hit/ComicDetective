"""
test_office.py — 3B dedektif ofisinin testleri.

    • Hazır kareler: odadaki her eşyanın bir bölümü, zemini ve kamera uçuşu kareleri var mı?
    • 3B hesaplar: kameranın önündeki nokta ekranın içine düşüyor mu, eşyanın tıklama alanı (hull) doğru mu?
    • Perspektif (warp), dönen kart (card_quad), kâğıt ve gölge doğru boyda mı?
    • Oyun ekranının seçicisi (Choice), Türkçe büyük harf, kara tahta tebeşiri
    • Gizem Panosu'nun kâğıdı (Sheet): yazı kutuları yeniden çizimde kaybolmuyor mu, satıra tıklanıyor mu?
Geçici bir klasörde çalışır; kendi verilerinize dokunmaz.
"""

import os
import tkinter as tk
import unittest

import testenv  # noqa: F401  (geçici veri klasörü; app'ten önce)
from PIL import Image

from app.core import art3d
from app.ui.chalk import Chalk
from app.ui.screen import Choice, upper


def tk_available():
    try:
        root = tk.Tk()
        root.destroy()
        return True
    except tk.TclError:
        return False


class SceneryTests(unittest.TestCase):
    """assets/ofis içindeki hazır kareler (tools/ofis3d ile bir kez üretildi)."""

    @classmethod
    def setUpClass(cls):
        from app.ui.office import ROOM_TAGS
        cls.scenery, cls.keys = art3d.Scenery(), list(ROOM_TAGS)

    def test_every_object_has_an_outline_and_a_room_frame_exists(self):
        self.assertGreater(self.scenery.pan_frames, 1)
        for index in range(self.scenery.pan_frames):
            self.assertTrue(os.path.isfile(self.scenery.path(f"oda:{index}")), index)
        for key in self.keys:
            self.assertIn(key, self.scenery.info["objects"], key)

    def test_every_section_has_a_plate_and_flight_frames(self):
        count = self.scenery.info["flight"]
        for key in self.keys:
            if key == "search":                          # Büyüteç bir bölüm açmaz, arama kutusu açar
                continue
            for index in (1, count):
                self.assertIsNotNone(self.scenery.flight(key, index, (320, 200)), f"{key} {index}")

    def test_points_in_front_of_the_camera_land_on_the_screen(self):
        size = (1180, 720)
        name = f"oda:{self.scenery.pan_frames // 2}"
        for key, groups in self.scenery.info["objects"].items():
            points = [self.scenery.project(name, p, size) for corners in groups for p in corners]
            cx, cy = sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)
            self.assertTrue(-50 < cx < size[0] + 50 and -50 < cy < size[1] + 50, f"{key}: {cx:.0f},{cy:.0f}")

    def test_cover_crop_keeps_the_middle(self):
        self.assertEqual(art3d.place((.5, .5), (1180, 720)), (590.0, 360.0))
        wide = art3d.place((0, .5), (2400, 900))            # Geniş pencere: kenar taşmaz, üst/alt kesilir
        self.assertAlmostEqual(wide[0], 0.0)

    def test_missing_picture_gives_a_plain_floor(self):
        plain = self.scenery.load("olmayan.jpg", (40, 30))
        self.assertEqual(plain.size, (40, 30))


class GeometryTests(unittest.TestCase):

    def test_hull_wraps_the_points_and_inside_works(self):
        points = [(0, 0), (10, 0), (10, 10), (0, 10), (5, 5), (3, 7)]
        shape = art3d.hull(points)
        self.assertEqual(len(shape), 4)                       # İçteki noktalar elenir
        self.assertTrue(art3d.inside(5, 5, shape))
        self.assertFalse(art3d.inside(11, 5, shape))
        self.assertFalse(art3d.inside(-1, -1, shape))

    def test_warp_fills_the_given_corners(self):
        picture = Image.new("RGB", (100, 140), (200, 30, 30))
        quad = [(10, 20), (110, 30), (105, 160), (15, 150)]
        out, x, y = art3d.warp(picture, quad)
        self.assertEqual(out.mode, "RGBA")
        self.assertLessEqual(x, 10)
        self.assertLessEqual(y, 20)
        self.assertGreaterEqual(x + out.width, 110)
        self.assertGreaterEqual(y + out.height, 160)
        middle = out.getpixel((int(60 - x), int(90 - y)))
        self.assertEqual(middle[:3], (200, 30, 30))           # Ortası resmin kendisi
        self.assertEqual(out.getpixel((0, out.height - 1))[3], 0)   # Dışı saydam

    def test_turning_card_gets_narrower(self):
        flat = art3d.card_quad(100, 100, 80, 120, 0)
        turned = art3d.card_quad(100, 100, 80, 120, 60)
        self.assertAlmostEqual(flat[1][0] - flat[0][0], 80)
        self.assertLess(turned[1][0] - turned[0][0], 80)

    def test_paper_shadow_pin_and_clip_sizes(self):
        self.assertEqual(art3d.paper((120, 80), (250, 244, 227)).size, (120, 80))
        self.assertEqual(art3d.pin(8).mode, "RGBA")
        self.assertGreater(art3d.paperclip(30).height, 0)

    def test_globe_turns_a_point_back_into_a_place(self):
        globe = art3d.Globe()
        globe.lat, globe.lon = 35.0, 25.0                   # İstanbul bize bakan yüzde olsun
        x, y, front = globe.to_screen(41.0, 29.0, 200)       # İstanbul
        self.assertGreater(front, 0)
        lat, lon = globe.to_place(x, y, 200)
        self.assertAlmostEqual(lat, 41.0, delta=0.5)
        self.assertAlmostEqual(lon, 29.0, delta=0.5)


class ScreenAndChalkTests(unittest.TestCase):

    def test_choice_set_does_not_run_the_command_but_pick_does(self):
        calls = []
        choice = Choice(["Kartlar", "Ben Kimim?"], calls.append)
        self.assertEqual(choice.get(), "Kartlar")
        choice.set("Ben Kimim?")
        self.assertEqual((choice.get(), calls), ("Ben Kimim?", []))
        choice.pick("Kartlar")
        self.assertEqual(calls, ["Kartlar"])

    def test_turkish_upper_case(self):
        self.assertEqual(upper("şehir savunması"), "ŞEHİR SAVUNMASI")
        self.assertEqual(upper("ılık"), "ILIK")

    def test_chalk_draws_on_a_transparent_layer(self):
        chalk = Chalk((200, 120))
        chalk.rect(10, 10, 190, 110)
        chalk.text(20, 40, "Graph", 18)
        base = Image.new("RGB", (200, 120), (30, 60, 45))
        chalk.commit(base)
        self.assertNotEqual(base.getpixel((10, 60)), (30, 60, 45))    # Çizgi tahtada
        self.assertEqual(base.getpixel((100, 100)), (30, 60, 45))     # Boş yer boş kaldı


@unittest.skipUnless(tk_available(), "Ekran (Tk) yok; kâğıt testi atlandı")
class SheetTests(unittest.TestCase):

    def setUp(self):
        import customtkinter as ctk
        self.root = ctk.CTk()                                # Gizli pencere: saydam ve ekranın dışında
        self.root.attributes("-alpha", 0.0)
        self.root.geometry("400x320+-30000+-30000")
        self.root.update()
        from app.ui.sheet import Sheet, note_field
        self.sheet = Sheet(self.root)
        self.sheet.place(x=0, y=0, width=360, height=300)
        self.box = note_field(self.sheet)
        self.root.update_idletasks()

    def tearDown(self):
        # CustomTkinter'in bu pencereye kurduğu zamanlayıcılar iptal edilir (bkz. test_animation.py);
        # bu pencereye bağlı resimler de önbellekten çıkarılır, yoksa sonraki testte "pyimage yok" hatası çıkar.
        import customtkinter as ctk
        from app.core import images
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        tracker = ctk.AppearanceModeTracker
        if self.root in tracker.app_list:
            tracker.app_list.remove(self.root)
        tracker.update_loop_running = False
        ctk.ScalingTracker.update_loop_running = False
        self.root.destroy()
        images._ctk_cache.clear()
        images.clear_cache()

    def write(self, clicks):
        sheet = self.sheet
        sheet.begin(360)
        sheet.heading("Şüpheliler", "Graph komşuları")
        sheet.rows([{"title": "Batman", "sub": "Dost", "command": lambda: clicks.append("batman")}])
        sheet.widget("not", self.box, 80)
        sheet.end()

    def test_text_box_survives_a_rewrite(self):
        clicks = []
        self.write(clicks)
        self.box.insert("1.0", "Yarım kalan not")
        self.write(clicks)                                   # Kâğıt yeniden yazıldı
        self.assertEqual(self.box.get("1.0", "end").strip(), "Yarım kalan not")
        self.assertEqual(len(self.sheet.find_withtag("all")) > 0, True)

    def test_row_click_runs_its_command(self):
        clicks = []
        self.write(clicks)
        self.root.update_idletasks()
        row = next(spot for spot in self.sheet.spots if spot["command"])
        x = sum(p[0] for p in row["shape"]) / 4
        y = sum(p[1] for p in row["shape"]) / 4
        self.assertIs(self.sheet.spot_at(x, y), row)          # Satırın ortası satırın alanında
        row["command"]()
        self.assertEqual(clicks, ["batman"])


if __name__ == "__main__":
    unittest.main()
