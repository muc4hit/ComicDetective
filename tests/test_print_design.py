"""
test_print_design.py — Ofis tasarımının testleri: her bölümün renk takımı var mı, yazı tiplerinde Türkçe
harfler tam mı, dosya eksikse program yine açılır mı, Doom sayfası bu tasarımın dışında mı?
"""

import os
import unittest
from unittest import mock

import testenv  # noqa: F401  (geçici veri klasörü; app'ten önce)
from PIL import ImageFont

from app import config
from app.core import images, print_art
from app.ui import print_ui, widgets
from app.ui.main_window import GLITCH_KEY, PAGES, ROOM
from app.ui.office import ROOM_TAGS

TURKISH = "çÇğĞıİöÖşŞüÜ"


class PrintDesignTests(unittest.TestCase):

    def setUp(self):
        square = mock.patch.object(images, "SQUARE", True)       # Önceki bir test Doom sayfasını açık bırakmış olabilir
        square.start()
        self.addCleanup(square.stop)
        palette = dict(config.COLORS)
        self.addCleanup(lambda: config.COLORS.update(palette))

    def test_every_section_is_an_object_in_the_room(self):
        for key, page in PAGES.items():
            if key != ROOM:
                self.assertIn(key, ROOM_TAGS, key)              # Her bölüme odadaki bir eşyadan girilir
                if key != GLITCH_KEY:
                    self.assertIn(getattr(page, "PALETTE", "kagit"), config.PALETTES)

    def test_palette_changes_the_shared_colors_in_place(self):
        colors = config.COLORS
        print_ui.set_palette("atari")
        self.assertIs(config.COLORS, colors)                     # Aynı sözlük: modüllerdeki C = COLORS bozulmaz
        self.assertEqual(colors["bg"], config.PALETTES["atari"]["bg"])
        print_ui.set_palette("kagit")
        self.assertEqual(colors["bg"], config.PALETTES["kagit"]["bg"])

    def test_fonts_exist_and_contain_turkish_letters(self):
        for name in config.FONT_FILES.values():
            path = os.path.join(config.FONTS_DIR, name)
            self.assertTrue(os.path.isfile(path), path)
            face = ImageFont.truetype(path, 40)
            missing = bytes(face.getmask("\uFFFE"))      # Yazı tipinde olmayan harfin yerine çizilen kutu
            for letter in TURKISH:
                self.assertNotEqual(bytes(face.getmask(letter)), missing, f"{name}: {letter}")

    def test_missing_font_falls_back_to_windows_font(self):
        with mock.patch.object(config, "FONTS_DIR", "olmayan-klasor"), mock.patch.object(widgets, "_families", None):
            self.assertEqual(widgets.font(12)[0], config.FONT_FALLBACKS["FONT"])
            self.assertEqual(widgets.title_font(12)[0], config.FONT_FALLBACKS["FONT_TITLE"])

    def test_headline_keeps_turkish_and_english_i_apart(self):
        self.assertEqual(widgets.headline("Amazing Fantasy #15", {"builtin": True}), "AMAZING FANTASY #15")
        self.assertEqual(widgets.headline("Gizli İşler", {"builtin": False}), "Gizli İşler")   # Yazı tipi i -> İ çizer

    def test_lettering_fits_the_given_width(self):
        for width in (120, 300, 700):
            art = print_art.fit_lettering("MYSTERY INVESTIGATION", 60, width)
            self.assertLessEqual(art.width, width + 2)

    def test_fit_and_wrap(self):
        face = print_art.font("govde", 16)
        long = "Bağlantı Zinciri vakası: Professor X ile Venom arasındaki yolu bul"
        short = print_art.fit(long, face.getlength, 120)
        self.assertLessEqual(face.getlength(short), 120)
        self.assertTrue(short.endswith("…"))
        self.assertEqual(print_art.fit("Kısa", face.getlength, 300), "Kısa")
        rows = print_art.wrap(long, face, 160)
        self.assertGreater(len(rows), 1)
        self.assertEqual(" ".join(rows), long)
        self.assertTrue(all(face.getlength(row) <= 160 for row in rows))

    def test_doom_keeps_its_own_look(self):
        self.assertNotIn("PALETTE", vars(PAGES[GLITCH_KEY]))
        self.assertNotIn(config.DOOM_COLORS["bg"], [p["bg"] for p in config.PALETTES.values()])
        self.assertEqual(config.DOOM_COLORS["bg"], "#060B08")
        with mock.patch.object(images, "SQUARE", False):                     # Doom açıkken eski yazı tipleri
            self.assertEqual(widgets.font(12)[0], config.CLASSIC_FONT)


if __name__ == "__main__":
    unittest.main()
