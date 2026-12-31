"""
Görsel yönetimi ve tasarım görselleri testleri:
  • Karakter portresi ekleme / kaldırma (hazır karakterde kayıt DEĞİŞMEZ, ayrı dosya kullanılır)
  • Çizgi roman kapağı değiştirme / sıfırlama (hazır kayıtta kişisel kapak, yüklemede kendi kapağı)
  • Yedeğe kişisel kapakların da girmesi
  • Yer tutucu kapakların ve araştırma panosu kartlarının üretilmesi
Geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import os
import unittest
import zipfile

from testenv import TEMP_DIR, fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app import config  # noqa: E402
from app.core import backup, images  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402
from PIL import Image  # noqa: E402


def make_image(name, color, size=(120, 180)):
    """Testler için düz renkli bir PNG oluşturur; yolunu döndürür."""
    folder = os.path.join(TEMP_DIR, "gorseller")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    Image.new("RGB", size, color).save(path)
    return path


class CharacterPortraitTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()
        images.clear_cache()

    def test_builtin_character_portrait(self):
        batman = self.dm.get_character("batman")
        before = dict(batman)
        self.dm.set_character_portrait("batman", make_image("b.png", (200, 30, 30)))
        path = images.character_image_path(self.dm.get_character("batman"))
        self.assertTrue(path and os.path.isfile(path))
        self.assertTrue(path.startswith(config.CHARACTER_IMG_DIR))
        # Hazır kayıt değişmedi (salt okunur); görsel ayrı dosyada
        self.assertEqual(self.dm.get_character("batman").get("image", ""), before.get("image", ""))
        # Portrenin kendisi yer tutucu değil, yüklenen görsel
        pixel = images.character_pil(self.dm.get_character("batman"), (60, 80)).convert("RGB").getpixel((30, 40))
        self.assertGreater(pixel[0], 150)
        # Program yeniden açıldığında da görsel duruyor
        self.assertIsNotNone(images.character_image_path(DataManager().get_character("batman")))
        self.assertTrue(self.dm.remove_character_portrait("batman"))
        self.assertIsNone(images.character_image_path(self.dm.get_character("batman")))

    def test_user_character_portrait_is_saved_in_record(self):
        character = self.dm.add_character({"name": "Test Dedektifi", "universe": "Diğer"})
        self.dm.set_character_portrait(character["id"], make_image("t.png", (20, 200, 20)))
        reloaded = DataManager().get_character(character["id"])
        self.assertTrue(reloaded["image"])
        self.dm.remove_character_portrait(character["id"])
        self.assertEqual(DataManager().get_character(character["id"])["image"], "")

    def test_invalid_image_is_rejected(self):
        bad = os.path.join(TEMP_DIR, "bozuk.png")
        with open(bad, "w", encoding="utf-8") as file:
            file.write("bu bir resim değil")
        with self.assertRaises(ValueError):
            self.dm.set_character_portrait("batman", bad)
        with self.assertRaises(ValueError):
            self.dm.set_character_portrait("olmayan-karakter", make_image("x.png", (1, 2, 3)))


class ComicCoverTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()
        images.clear_cache()

    def test_builtin_comic_cover_override(self):
        comic = self.dm.get_comic("civil-war-1")
        self.assertFalse(self.dm.has_custom_cover(comic))
        self.dm.set_comic_cover("civil-war-1", make_image("c.png", (10, 220, 10)))
        self.assertTrue(os.path.isfile(self.dm.cover_override_path("civil-war-1")))
        self.assertTrue(self.dm.has_custom_cover(comic))
        self.assertEqual(self.dm.get_comic("civil-war-1").get("cover", ""), comic.get("cover", ""))  # kayıt aynı
        pixel = images.comic_cover_pil(comic, (40, 60)).convert("RGB").getpixel((20, 30))
        self.assertGreater(pixel[1], 150)                       # yeşil kapak kullanılıyor
        self.assertTrue(self.dm.remove_comic_cover("civil-war-1"))
        self.assertFalse(self.dm.has_custom_cover(comic))
        self.assertFalse(self.dm.remove_comic_cover("civil-war-1"))   # kaldırılacak bir şey kalmadı

    def test_uploaded_comic_cover_change_and_reset(self):
        pages = [make_image(f"s{i}.png", (30 * i, 0, 0), (60, 90)) for i in range(1, 4)]
        comic, _ = self.dm.add_comic({"title": "Kapak Testi"}, pages)
        old_cover = comic["cover"]
        self.dm.set_comic_cover(comic["id"], make_image("yeni.png", (0, 0, 230)))
        changed = self.dm.get_comic(comic["id"])
        self.assertTrue(os.path.isfile(config.to_absolute(changed["cover"])))
        self.assertFalse(os.path.isfile(self.dm.cover_override_path(comic["id"])))   # kendi klasöründe değişti
        self.assertTrue(self.dm.remove_comic_cover(comic["id"]))                     # 1. sayfadan yeniden üretilir
        self.assertTrue(os.path.isfile(config.to_absolute(self.dm.get_comic(comic["id"])["cover"])))
        self.assertTrue(old_cover)

    def test_backup_contains_custom_covers(self):
        self.dm.set_comic_cover("civil-war-1", make_image("k.png", (200, 200, 0)))
        self.dm.set_character_portrait("joker", make_image("j.png", (0, 200, 0)))
        target = os.path.join(TEMP_DIR, "yedek.zip")
        backup.create_backup(target)
        with zipfile.ZipFile(target) as archive:
            names = archive.namelist()
        self.assertIn("images/covers/civil-war-1.png", names)
        self.assertIn("images/characters/joker.png", names)


class DesignImageTests(unittest.TestCase):
    def test_placeholders_and_board_cards(self):
        image = images.make_placeholder("Gizemli Kahraman", "Marvel", (90, 120))
        self.assertEqual(image.size, (90, 120))
        cover = images.make_comic_placeholder({"id": "x", "title": "Deneme", "universe": "DC", "year": 1990},
                                              (100, 150))
        self.assertEqual(cover.size, (100, 150))
        card, pin = images.board_card("character:test", (112, 144), "Test", "Alt başlık", image,
                                      ("ŞÜPHELİ", "#D7263D"))
        self.assertEqual(card.mode, "RGBA")
        self.assertGreater(card.size[0], 112)                  # gölge ve eğiklik için kenar payı
        self.assertLess(pin[1], 0)                             # raptiye kartın üst kısmında
        note, _pin = images.board_card("event:test", (132, 96), "Olay", "1988", note=True)
        self.assertEqual(note.mode, "RGBA")


if __name__ == "__main__":
    unittest.main()
