"""
Aşama 4 testleri: My Collection (favoriler, okuma listesi, puanlar, kişisel notlar),
Settings (ayarlar) ve yedekleme / geri yükleme / sıfırlama.
Geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import os
import unittest
import zipfile

from testenv import TEMP_DIR, fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app import config  # noqa: E402
from app.core import backup  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402
from PIL import Image  # noqa: E402


def make_test_comic(dm, title, pages=3):
    """Testler için düz renkli sayfalardan oluşan geçici bir çizgi roman yükler; id döndürür."""
    folder = os.path.join(TEMP_DIR, "kaynak")
    os.makedirs(folder, exist_ok=True)
    files = []
    for i in range(1, pages + 1):
        path = os.path.join(folder, f"{title}-{i}.png")
        Image.new("RGB", (60, 90), (i * 30, 10, 10)).save(path)
        files.append(path)
    return dm.add_comic({"title": title}, files)[0]["id"]


class CollectionTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def test_ratings(self):
        for bad in (6, -1, "5", 2.5, True):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.dm.set_rating("civil-war-1", bad)
        with self.assertRaises(ValueError):
            self.dm.set_rating("olmayan", 3)
        self.dm.set_rating("civil-war-1", 5)
        self.dm.set_rating("flashpoint-1", 3)
        reloaded = DataManager()
        self.assertEqual(reloaded.rating("civil-war-1"), 5)
        self.assertEqual([c["id"] for c, _s in reloaded.rated_comics()], ["civil-war-1", "flashpoint-1"])
        self.assertEqual(reloaded.average_rating(), 4.0)
        self.assertEqual(reloaded.rating_distribution()[5], 1)
        reloaded.set_rating("civil-war-1", 0)                 # Puanı kaldır
        self.assertEqual(DataManager().rating("civil-war-1"), 0)

    def test_personal_notes(self):
        self.assertTrue(self.dm.set_personal_note("character", "batman", "  En sevdiğim dedektif.  "))
        self.dm.set_personal_note("comic", "the-killing-joke", "Tekrar oku.")
        with self.assertRaises(ValueError):
            self.dm.set_personal_note("character", "olmayan", "x")
        with self.assertRaises(ValueError):
            self.dm.set_personal_note("comic", "the-killing-joke", "x" * (config.MAX_NOTE + 1))
        reloaded = DataManager()
        self.assertEqual(reloaded.personal_note("character", "batman"), "En sevdiğim dedektif.")
        self.assertEqual(len(reloaded.personal_notes()), 2)
        self.assertEqual([n["id"] for n in reloaded.personal_notes("dedektif")], ["batman"])
        self.assertFalse(reloaded.set_personal_note("character", "batman", "   "))   # Boş = sil
        self.assertEqual(DataManager().personal_note("character", "batman"), "")

    def test_deleting_cleans_notes(self):
        char = self.dm.add_character({"name": "Notlu Kahraman"})
        self.dm.set_personal_note("character", char["id"], "Not")
        self.dm.delete_character(char["id"])
        self.assertEqual(DataManager().personal_notes(), [])

    def test_favorites_and_reading_queue(self):
        self.dm.toggle_favorite_comic("civil-war-1")
        self.assertEqual([c["id"] for c in self.dm.favorite_comics()], ["civil-war-1"])
        self.dm.set_reading_status("action-comics-1", "okunacak")       # Yer tutucu (dosyasız)
        readable = make_test_comic(self.dm, "Kuyruk Testi")
        self.dm.set_reading_status(readable, "okunacak")
        self.dm.user["reading"]["action-comics-1"]["updated_at"] = "2000-01-01 00:00"   # Önce eklenmiş gibi
        queue = [c["id"] for c, _r in self.dm.reading_queue()]
        self.assertEqual(queue, ["action-comics-1", readable])
        self.assertEqual(self.dm.next_to_read()["id"], readable)        # İlk OKUNABİLİR olan
        stats = self.dm.collection_stats()
        self.assertEqual((stats["favorite_comics"], stats["reading_list"]), (1, 2))

    def test_reading_order_is_a_queue(self):
        """Okuma sırası gerçek bir QUEUE: 'Okunacak' = ENQUEUE (sona), okumaya başlanınca / listeden çıkınca
        sıradan çıkar (baştaysa DEQUEUE, ortadaysa kuyruk bir tur döner). Sıra program kapanıp açılınca korunur."""
        placeholder = "action-comics-1"                                    # Dosyasız yer tutucu
        first = make_test_comic(self.dm, "Sira Bir")
        second = make_test_comic(self.dm, "Sira Iki")
        for comic_id in (placeholder, first, second):
            self.dm.set_reading_status(comic_id, "okunacak")
        self.dm.set_reading_status(first, "okunacak")                      # Zaten sırada: iki kez girmez
        self.assertEqual(self.dm.reading_order.to_list(), [placeholder, first, second])
        self.assertEqual([c["id"] for c, _r in self.dm.reading_queue()], [placeholder, first, second])
        self.assertEqual(self.dm.next_to_read()["id"], first)              # Yer tutucu atlanır
        self.assertEqual(self.dm.next_to_read(exclude=first)["id"], second)

        self.dm.update_reading_progress(first, 1, 3)                       # Okumaya başlandı (ortadaydı)
        self.assertEqual(self.dm.reading_order.to_list(), [placeholder, second])
        self.dm.set_reading_status(placeholder, None)                      # Baştaki listeden çıktı -> DEQUEUE
        self.assertEqual(self.dm.reading_order.to_list(), [second])
        self.dm.set_reading_status(first, "okunacak")                      # Tekrar eklenen SONA girer
        self.assertEqual(self.dm.reading_order.to_list(), [second, first])
        self.assertEqual(DataManager().reading_order.to_list(), [second, first])   # Kalıcı

        self.dm.delete_comic(second)                                       # Silinen kayıt sıradan da çıkar
        self.assertEqual(self.dm.reading_order.to_list(), [first])
        self.dm.clear_reading_history()
        self.assertTrue(DataManager().reading_order.is_empty())

    def test_reading_order_migrates_old_data(self):
        """Eski sürümün user.json'unda 'reading_order' yoktu: 'Okunacak' kayıtlar eklenme zamanına göre sıraya girer."""
        self.dm.set_reading_status("civil-war-1", "okunacak")
        self.dm.set_reading_status("action-comics-1", "okunacak")
        self.dm.user["reading"]["action-comics-1"]["updated_at"] = "2000-01-01 00:00"     # Daha önce eklenmiş
        del self.dm.user["reading_order"]
        self.dm.store.save_db("user", self.dm.user)                        # save_user sırayı yazardı; eski biçim
        self.assertEqual(DataManager().reading_order.to_list(), ["action-comics-1", "civil-war-1"])

    def test_continue_reading(self):
        """Dashboard 'Kaldığın Yerden Devam Et' kartı: yarım kalmış ve okunabilir son çizgi roman."""
        self.assertIsNone(self.dm.continue_reading())
        self.dm.set_reading_status("action-comics-1", "okunuyor")        # Yer tutucu: atlanmalı
        self.assertIsNone(self.dm.continue_reading())
        cid = make_test_comic(self.dm, "Devam Testi", pages=6)
        self.dm.update_reading_progress(cid, 2, 6)
        comic, record = self.dm.continue_reading()
        self.assertEqual((comic["id"], record["page"]), (cid, 2))
        self.dm.update_reading_progress(cid, 6, 6)                        # Bitti -> artık 'devam' yok
        self.assertIsNone(self.dm.continue_reading())

    def test_clear_functions(self):
        self.dm.toggle_favorite_comic("civil-war-1")
        self.dm.set_rating("civil-war-1", 4)
        self.dm.set_reading_status("civil-war-1", "okundu")
        self.dm.clear_collection()
        self.dm.clear_reading_history()
        reloaded = DataManager()
        self.assertEqual((reloaded.favorite_comics(), reloaded.rated_comics(), reloaded.reading_list()), ([], [], []))

    def test_settings(self):
        self.assertEqual(self.dm.setting("ui_scale"), 1.0)
        for key, bad in (("ui_scale", 3.0), ("ui_scale", True), ("start_page", "yok"), ("bilinmeyen", 1)):
            with self.assertRaises(ValueError):
                self.dm.set_setting(key, bad)
        self.dm.set_setting("start_page", "collection")
        self.dm.set_setting("reader_fit", "width")
        reloaded = DataManager()
        self.assertEqual((reloaded.setting("start_page"), reloaded.setting("reader_fit")), ("collection", "width"))
        reloaded.user["settings"]["ui_scale"] = "bozuk"                 # Elle bozulmuş ayar
        self.assertEqual(reloaded.setting("ui_scale"), 1.0)


class BackupTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()
        self.target = os.path.join(TEMP_DIR, "testyedek.zip")

    def test_backup_and_restore_roundtrip(self):
        char = self.dm.add_character({"name": "Yedekli Kahraman", "allies": "Batman"})
        self.dm.set_rating("civil-war-1", 5)
        count = backup.create_backup(self.target)
        self.assertGreaterEqual(count, 3)
        self.assertEqual(backup.inspect_backup(self.target)["app"], "ComicDetective")

        self.dm.delete_character(char["id"])                    # Yedekten sonra veri değişti
        self.dm.set_rating("civil-war-1", 1)
        manifest, safety = backup.restore_backup(self.target)
        self.assertTrue(os.path.isfile(safety))                 # Önce güvenlik yedeği alındı
        restored = DataManager()
        self.assertIn(char["id"], restored.characters)
        self.assertTrue(restored.graph.has_edge(char["id"], "batman"))
        self.assertEqual(restored.rating("civil-war-1"), 5)

    def test_invalid_backups_rejected(self):
        not_zip = os.path.join(TEMP_DIR, "sahte.zip")
        with open(not_zip, "w", encoding="utf-8") as f:
            f.write("zip degil")
        no_manifest = os.path.join(TEMP_DIR, "manifestsiz.zip")
        with zipfile.ZipFile(no_manifest, "w") as z:
            z.writestr("db/user.json", "{}")
        evil = os.path.join(TEMP_DIR, "tehlikeli.zip")
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("manifest.json", '{"app": "ComicDetective"}')
            z.writestr("db/../../disari.txt", "kotu")
        broken_json = os.path.join(TEMP_DIR, "bozukjson.zip")
        with zipfile.ZipFile(broken_json, "w") as z:
            z.writestr("manifest.json", '{"app": "ComicDetective"}')
            z.writestr("db/user.json", "{bozuk")
        for path in (not_zip, no_manifest, evil, broken_json, os.path.join(TEMP_DIR, "yok.zip")):
            with self.assertRaises(backup.BackupError, msg=path):
                backup.restore_backup(path)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(TEMP_DIR), "disari.txt")))

    def test_reset_user_data(self):
        self.dm.add_character({"name": "Silinecek"})
        self.dm.toggle_favorite_character("batman")
        safety = backup.reset_user_data()
        self.assertTrue(os.path.isfile(safety))
        fresh = DataManager()
        self.assertNotIn("silinecek", fresh.characters)
        self.assertEqual(fresh.user["favorite_characters"], [])
        self.assertEqual(len(fresh.characters), 81)              # Hazır veriler duruyor

    def test_auto_backups_are_pruned(self):
        for _ in range(config.AUTO_BACKUP_KEEP + 2):
            backup.auto_backup("test")
        self.assertLessEqual(len(backup.list_backups()), config.AUTO_BACKUP_KEEP)


if __name__ == "__main__":
    unittest.main()
