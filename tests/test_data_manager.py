"""
DataManager testleri: geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import os
import unittest

from PIL import Image

from testenv import TEMP_DIR, fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app.core.data_manager import DataManager  # noqa: E402


class DataManagerTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def test_seed_loaded(self):
        self.assertGreaterEqual(len(self.dm.characters), 16)
        self.assertTrue(self.dm.graph.has_edge("batman", "joker"))
        self.assertEqual(self.dm.find_connection("joker", "green-goblin"),
                         ["joker", "batman", "superman", "spider-man", "green-goblin"])

    def test_add_character_persists_and_links(self):
        self.dm.add_character({"name": "Kara Şövalye", "universe": "Diğer",
                               "allies": "Batman", "enemies": "Joker, Bilinmeyen Kişi"})
        self.assertTrue(self.dm.graph.has_edge("kara-sovalye", "batman"))
        self.assertEqual(self.dm.graph.get_edge("kara-sovalye", "joker")["type"], "dusman")

        reloaded = DataManager()                       # Program yeniden açılmış gibi
        self.assertIn("kara-sovalye", reloaded.characters)
        self.assertTrue(reloaded.graph.has_edge("kara-sovalye", "batman"))
        self.assertFalse(reloaded.get_character("kara-sovalye")["builtin"])

    def test_validation_errors(self):
        with self.assertRaises(ValueError):
            self.dm.add_character({"name": "   "})
        with self.assertRaises(ValueError):
            self.dm.add_character({"name": "batman"})         # Aynı isim
        with self.assertRaises(ValueError):
            self.dm.add_character({"name": "X", "allies": "Joker", "enemies": "joker"})

    def test_comicverse_popularity_order(self):
        """ComicVerse popülerlik sırasıyla listeler; Supergirl ve Wonder Woman en baştadır,
        listede olmayan (kullanıcının eklediği) karakterler en sondadır."""
        self.dm.add_character({"name": "Aaa Kahraman", "universe": "DC"})
        names = [c["name"] for c in self.dm.search_characters()]
        self.assertEqual(names[:4], ["Supergirl", "Wonder Woman", "Spider-Man", "Batman"])
        self.assertEqual(names[-1], "Aaa Kahraman")
        dc = [c["id"] for c in self.dm.search_characters(universe="DC")]
        self.assertEqual(dc[:3], ["supergirl", "wonder-woman", "batman"])          # Filtre sırayı bozmaz
        self.assertEqual([c["id"] for c in self.dm.search_characters("kara zor")], ["supergirl"])

    def test_builtin_protected(self):
        with self.assertRaises(PermissionError):
            self.dm.delete_character("batman")
        with self.assertRaises(PermissionError):
            self.dm.remove_relationship("batman", "joker")

    def test_bad_image_rejected(self):
        bad = os.path.join(TEMP_DIR, "bozuk.png")
        with open(bad, "wb") as f:
            f.write(b"bu bir resim degil")
        with self.assertRaises(ValueError):
            self.dm.add_character({"name": "Resimli"}, image_path=bad)

    def test_good_image_stored(self):
        good = os.path.join(TEMP_DIR, "iyi.webp")
        Image.new("RGB", (40, 60), "red").save(good)
        char = self.dm.add_character({"name": "Resimli"}, image_path=good)
        self.assertTrue(os.path.isfile(os.path.join(TEMP_DIR, char["image"])))
        self.dm.delete_character(char["id"])
        self.assertFalse(os.path.isfile(os.path.join(TEMP_DIR, char["image"])))

    def test_research_queue_fifo_and_persisted(self):
        self.assertTrue(self.dm.enqueue_research("thor"))
        self.assertTrue(self.dm.enqueue_research("loki"))
        self.assertFalse(self.dm.enqueue_research("thor"))     # Zaten sırada
        reloaded = DataManager()
        self.assertEqual([i["id"] for i in reloaded.research_queue.to_list()], ["thor", "loki"])
        self.assertEqual(reloaded.dequeue_research()["id"], "thor")

    def test_teammates_are_connected(self):
        # Aynı takımdaki (karakter kaydındaki 'team' alanı) her iki hazır karakter ilişki ağında doğrudan bağlı
        # olmalı (ör. X-Men'den Beast ve Rogue). Tek kişilik takımlar karşılaştırılacak çift üretmez.
        teams = {}
        for character in self.dm.characters.all():
            if character.get("team"):
                teams.setdefault(character["team"], []).append(character["id"])
        # Karakter kaydında tek takım yazar; ikinci (kanon) üyelikler burada ayrıca kontrol edilir
        teams.update({
            "Bat-ailesi": ["batman", "robin", "nightwing", "red-hood", "batgirl"],
            "Avengers+": teams["Avengers"] + ["beast", "wolverine", "doctor-strange"],
            "Justice League+": teams["Justice League"] + ["green-lantern", "cyborg", "black-canary"],
            "Legion of Doom": ["lex-luthor", "joker", "sinestro", "black-manta", "cheetah"],
            "Brotherhood": ["magneto", "mystique", "sabretooth"],
        })
        missing = [(a, b) for ids in teams.values() for i, a in enumerate(ids) for b in ids[i + 1:]
                   if not self.dm.graph.has_edge(a, b)]
        self.assertEqual(missing, [])
        self.assertEqual(self.dm.graph.get_edge("beast", "rogue")["type"], "ortak")
        self.assertEqual(self.dm.graph.get_edge("batgirl", "red-hood")["type"], "dost")

    def test_user_relationship_add_remove(self):
        self.dm.add_relationship("spawn", "hellboy", "dost", "Test")
        self.assertIsNotNone(DataManager().graph.get_edge("hellboy", "spawn"))
        with self.assertRaises(ValueError):
            self.dm.add_relationship("spawn", "hellboy", "dusman")
        self.dm.remove_relationship("hellboy", "spawn")
        reloaded = DataManager()
        self.assertIsNone(reloaded.graph.get_edge("spawn", "hellboy"))
        # Doğrudan kenar silindi; ikisi artık yalnızca kanon crossover ortağı Batman üzerinden bağlı
        self.assertEqual(reloaded.find_connection("spawn", "hellboy"), ["spawn", "batman", "hellboy"])

    def test_corrupt_file_does_not_crash(self):
        with open(os.path.join(TEMP_DIR, "db", "user.json"), "w", encoding="utf-8") as f:
            f.write("{bozuk json")
        dm = DataManager()
        self.assertEqual(dm.user["favorite_characters"], [])
        self.assertTrue(dm.warnings)


if __name__ == "__main__":
    unittest.main()
