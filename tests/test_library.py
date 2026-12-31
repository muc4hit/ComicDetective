"""
Comic Library, okuma motoru ve okuma geçmişi testleri (Aşama 2).
Geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import os
import tempfile
import unittest

from PIL import Image

from testenv import fresh_db   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from app import config  # noqa: E402
from app.core.comic_reader import ComicDocument, ComicOpenError, natural_key  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402

SOURCE_DIR = tempfile.mkdtemp(prefix="comicdetective-src-")


def make_png(name, color, size=(60, 90)):
    path = os.path.join(SOURCE_DIR, name)
    Image.new("RGB", size, color).save(path)
    return path


def make_pdf(name, pages=3):
    path = os.path.join(SOURCE_DIR, name)
    images = [Image.new("RGB", (200, 300), (i * 60, 20, 20)) for i in range(pages)]
    images[0].save(path, "PDF", save_all=True, append_images=images[1:])
    return path


class LibraryTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    # ------------------------------------------------------- hazır kayıtlar
    def test_seed_comics_are_placeholders_only(self):
        """Programla birlikte hiçbir çizgi roman DOSYASI gelmez; hazır kayıtlar yer tutucudur."""
        seed = [c for c in self.dm.comics.values() if c.get("builtin")]
        self.assertEqual(len(seed), 22)
        self.assertEqual(sum(c["universe"] == "Marvel" for c in seed), 10)
        self.assertEqual(sum(c["universe"] == "DC" for c in seed), 12)
        for comic in seed:
            self.assertIsNone(self.dm.comic_file_path(comic), comic["id"])
            self.assertTrue(os.path.isdir(os.path.join(config.BUILTIN_DIR, comic["id"])))   # kendi klasörü

    def test_builtin_record_folder_links_user_files(self):
        """data/library/builtin/<id>/ içine konan PDF veya görsel sayfalar hazır kayda bağlanır."""
        pdf_dir = os.path.join(config.BUILTIN_DIR, "batman-1")
        img_dir = os.path.join(config.BUILTIN_DIR, "showcase-4")
        Image.new("RGB", (200, 300), "white").save(os.path.join(pdf_dir, "batman 1.pdf"), "PDF",
                                                    save_all=True, append_images=[Image.new("RGB", (200, 300))])
        Image.new("RGB", (60, 90), "green").save(os.path.join(pdf_dir, "kapak.png"))
        for name, color in (("10.png", "blue"), ("2.png", "red"), ("1.png", "yellow"), ("cover.jpg", "black")):
            Image.new("RGB", (60, 90), color).save(os.path.join(img_dir, name))
        try:
            dm = DataManager()
            pdf_comic, img_comic = dm.get_comic("batman-1"), dm.get_comic("showcase-4")
            self.assertEqual((pdf_comic["file_type"], pdf_comic["page_count"]), ("pdf", 2))
            self.assertTrue(pdf_comic["cover"].endswith("batman-1/kapak.png"))
            self.assertEqual((img_comic["file_type"], img_comic["page_count"]), ("images", 3))   # kapak sayfa değil
            with ComicDocument(dm.comic_file_path(img_comic)) as doc:                          # 1, 2, 10 sırası
                self.assertEqual(doc.render(0, 1).getpixel((5, 5)), (255, 255, 0))
            self.assertTrue(pdf_comic["builtin"])                                               # hâlâ korumalı
            with self.assertRaises(PermissionError):
                dm.delete_comic("batman-1")
            self.assertNotIn("builtin-showcase-4", dm.comics)                                   # ayrı kayıt açılmadı
            self.assertIsNone(dm.comic_file_path(dm.get_comic("superman-75")))                  # boş klasör
        finally:
            for folder in (pdf_dir, img_dir):
                for name in os.listdir(folder):
                    os.remove(os.path.join(folder, name))

    def test_reader_renders_pdf_and_images(self):
        pages, _ = self.dm.add_comic({"title": "Görsel Test"}, [make_png("r1.png", "red"), make_png("r2.png", "blue")])
        pdf, _ = self.dm.add_comic({"title": "PDF Test"}, [make_pdf("r.pdf", 2)])
        for comic in (pages, pdf):
            with ComicDocument(self.dm.comic_file_path(comic)) as doc:
                page = doc.render_fit(1, (300, 450))
                self.assertLessEqual(page.width, 301)
                self.assertLessEqual(page.height, 451)
        with self.assertRaises(ComicOpenError):
            ComicDocument(os.path.join(SOURCE_DIR, "yok.pdf"))

    # ------------------------------------------------------------- yükleme
    def test_upload_images_natural_order_and_persist(self):
        files = [make_png("p10.png", (0, 0, 255)), make_png("p1.png", (255, 0, 0)), make_png("p2.png", (0, 255, 0))]
        comic, unknown = self.dm.add_comic(
            {"title": "Test Sayısı", "issue": "#3", "year": "2020", "universe": "DC",
             "characters": "Batman, Olmayan Kişi"}, files)
        self.assertEqual(unknown, ["Olmayan Kişi"])
        self.assertEqual(comic["characters"], ["batman"])
        self.assertEqual(comic["page_count"], 3)
        self.assertEqual(comic["issue"], "3")
        with ComicDocument(self.dm.comic_file_path(comic)) as doc:      # p1, p2, p10 sırası
            self.assertEqual(doc.render(0, 1).getpixel((5, 5)), (255, 0, 0))
            self.assertEqual(doc.render(2, 1).getpixel((5, 5)), (0, 0, 255))
        self.assertTrue(os.path.isfile(config.to_absolute(comic["cover"])))

        reloaded = DataManager()
        again = reloaded.get_comic(comic["id"])
        self.assertFalse(again["builtin"])
        self.assertEqual(again["page_count"], 3)
        self.assertIn(again, reloaded.comics_for_character("batman"))

    def test_upload_pdf_and_delete(self):
        comic, _ = self.dm.add_comic({"title": "PDF Testi", "universe": "Marvel"}, [make_pdf("t.pdf", 4)])
        self.assertEqual((comic["file_type"], comic["page_count"]), ("pdf", 4))
        folder = os.path.join(config.UPLOAD_DIR, comic["id"])
        self.assertTrue(os.path.isdir(folder))
        self.dm.update_reading_progress(comic["id"], 2, 4)
        self.dm.delete_comic(comic["id"])
        self.assertFalse(os.path.isdir(folder))
        self.assertIsNone(self.dm.reading_record(comic["id"]))
        self.assertNotIn(comic["id"], DataManager().comics)

    def test_upload_validation(self):
        bad_pdf = os.path.join(SOURCE_DIR, "bozuk.pdf")
        with open(bad_pdf, "wb") as f:
            f.write(b"%PDF-1.4 bu bozuk bir dosya")
        txt = os.path.join(SOURCE_DIR, "not.txt")
        with open(txt, "w") as f:
            f.write("x")
        cases = [
            ({"title": "A"}, []),                                             # dosya yok
            ({"title": "A"}, [bad_pdf]),                                      # bozuk PDF
            ({"title": "A"}, [make_pdf("m.pdf"), make_png("m.png", "red")]),  # karışık
            ({"title": "A"}, [txt]),                                          # desteklenmeyen tür
            ({"title": ""}, [make_png("e.png", "red")]),                      # boş başlık
            ({"title": "A", "year": "19x"}, [make_png("y.png", "red")]),      # hatalı yıl
            ({"title": "A", "year": "1800"}, [make_png("y2.png", "red")]),    # aralık dışı yıl
        ]
        for form, files in cases:
            with self.subTest(form=form, files=[os.path.basename(f) for f in files]):
                with self.assertRaises(ValueError):
                    self.dm.add_comic(form, files)
        self.assertEqual(os.listdir(config.UPLOAD_DIR), [])               # yarım klasör kalmadı

    def test_enormous_picture_is_refused(self):
        """Dosyası küçük ama 178 milyon pikselden büyük görsel: Pillow açmaz; kullanıcı nedenini görür."""
        path = os.path.join(SOURCE_DIR, "dev.png")
        Image.new("1", (14000, 13000)).save(path)
        with self.assertRaisesRegex(ValueError, "çok büyük"):
            self.dm.add_comic({"title": "Dev"}, [path])
        with ComicDocument(path) as doc:
            for work in (lambda: doc.page_size(0), lambda: doc.render(0, 1)):
                with self.assertRaisesRegex(ComicOpenError, "1. sayfa okunamadı"):
                    work()

    def test_odd_digits_are_not_numbers(self):
        """"²" bir rakam sayılır ama sayıya çevrilemez: yıl kutusunda anlaşılır bir hata, dosya adında sıradan bir harf."""
        with self.assertRaisesRegex(ValueError, "yalnızca rakamlardan"):
            self.dm.add_comic({"title": "A", "year": "19²0"}, [make_png("us.png", "red")])
        self.assertEqual(sorted(["2.png", "1²2.png", "10.png", "1.png"], key=natural_key), ["1.png", "1²2.png", "2.png", "10.png"])

    def test_builtin_comics_protected(self):
        with self.assertRaises(PermissionError):
            self.dm.delete_comic("action-comics-1")
        with self.assertRaises(PermissionError):
            self.dm.update_comic("action-comics-1", {"title": "Değişti"})

    def test_update_comic_metadata(self):
        comic, _ = self.dm.add_comic({"title": "Eski Ad"}, [make_png("u.png", "red")])
        self.dm.update_comic(comic["id"], {"title": "Yeni Ad", "characters": "Joker", "year": "1999"},
                             reset_cover=True)
        again = DataManager().get_comic(comic["id"])
        self.assertEqual((again["title"], again["year"], again["characters"]), ("Yeni Ad", 1999, ["joker"]))

    # ------------------------------------------------------- okuma geçmişi
    def test_reading_progress_flow(self):
        files = [make_png(f"okuma{i}.png", (i * 40, 0, 0)) for i in range(1, 7)]
        cid = self.dm.add_comic({"title": "Okuma Testi"}, files)[0]["id"]      # 6 sayfalık test çizgi romanı
        self.assertFalse(self.dm.update_reading_progress(cid, 1, 6))
        self.assertEqual(self.dm.reading_record(cid)["status"], "okunuyor")
        self.dm.update_reading_progress(cid, 4, 6)
        self.assertEqual(DataManager().resume_page(cid), 4)                 # kaldığı yer kalıcı
        self.assertTrue(self.dm.update_reading_progress(cid, 6, 6))         # son sayfa -> okundu
        self.assertEqual(self.dm.reading_record(cid)["status"], "okundu")
        self.assertEqual(self.dm.resume_page(cid), 1)                       # bitmişse baştan
        self.assertEqual(self.dm.reading_counts()["okundu"], 1)
        self.assertEqual(self.dm.recent_reads()[0][0]["id"], cid)
        self.assertEqual(self.dm.dashboard_stats()["read"], 1)

    def test_manual_status(self):
        self.dm.set_reading_status("action-comics-1", "okunacak")           # dosyasız kayıt da listelenebilir
        self.assertEqual(self.dm.dashboard_stats()["to_read"], 1)
        self.dm.set_reading_status("action-comics-1", "okundu")
        self.assertEqual(self.dm.reading_progress("action-comics-1"), 1.0)
        self.dm.set_reading_status("action-comics-1", None)
        self.assertIsNone(self.dm.reading_record("action-comics-1"))
        with self.assertRaises(ValueError):
            self.dm.set_reading_status("action-comics-1", "yanlis")

    # --------------------------------------------- builtin klasörü keşfi
    def test_builtin_folder_discovery_and_broken_file(self):
        extra = os.path.join(config.BUILTIN_DIR, "benim_ornegim.pdf")
        broken = os.path.join(config.BUILTIN_DIR, "bozuk-ornek.pdf")
        Image.new("RGB", (100, 150), "white").save(extra, "PDF")
        with open(broken, "wb") as f:
            f.write(b"bozuk")
        try:
            dm = DataManager()
            comic = dm.get_comic("builtin-benim-ornegim")
            self.assertTrue(comic["builtin"])
            self.assertEqual(comic["title"], "Benim Ornegim")
            self.assertEqual(comic["page_count"], 1)
            self.assertIsNone(dm.comic_file_path(dm.get_comic("builtin-bozuk-ornek")))   # çökmez
        finally:
            os.remove(extra)
            os.remove(broken)


if __name__ == "__main__":
    unittest.main()
