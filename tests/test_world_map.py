"""
Dünya haritası testleri (app/core/world_map.py): yer verileri, izdüşüm, karakterlerin
konumları, iğne etrafına dağıtma (yerleşim), zemin çizimi ve formdaki konum doğrulaması.
Geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import math
import unittest

from testenv import fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app.core import world_map  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402


def point_in_ring(x, y, ring):
    """Işın atma yöntemi: nokta çokgenin içinde mi?"""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


class WorldMapDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fresh_db()
        cls.dm = DataManager()
        cls.places = world_map.load_places()

    def test_every_seed_character_has_a_valid_home(self):
        for character in self.dm.characters.all():
            place = self.places.get(character.get("home"))
            self.assertIsNotNone(place, character["id"])
            # Kurgusal yerler yalnızca kendi evreninin karakterlerine verilir (Gotham'da Marvel karakteri olmaz)
            self.assertIn(place["universe"], ("", character["universe"]), character["id"])

    def test_famous_homes(self):
        expected = {"wolverine": "kanada", "doctor-doom": "latveria", "black-panther": "wakanda",
                    "thor": "norvec", "batman": "gotham", "superman": "metropolis", "wonder-woman": "themyscira",
                    "flash": "central-city", "darkseid": "apokolips", "thanos": "titan"}
        for char_id, place_id in expected.items():
            self.assertEqual(world_map.home_of(self.dm.get_character(char_id))["id"], place_id)

    def test_country_pins_are_inside_their_country(self):
        for place in self.places.values():
            if not place.get("country"):
                continue
            item = world_map.country(place["country"])
            self.assertIsNotNone(item, place["id"])
            x, y = place["point"]
            self.assertTrue(any(point_in_ring(x, y, ring) for ring in item["rings"]), place["id"])

    def test_projection_orientation(self):
        canada = self.places["kanada"]["point"]
        kenya = self.places["kenya"]["point"]
        latveria = self.places["latveria"]["point"]
        self.assertLess(canada[1], kenya[1])          # Kuzey yukarıda
        self.assertLess(canada[0], latveria[0])       # Batı solda
        for place in self.places.values():
            x, y = place["point"]
            self.assertTrue(0 <= x <= 1 and 0 <= y <= world_map.WORLD_H, place["id"])
            # Gezegenler üstteki uzay şeridinde, Dünya'daki yerler şeridin altında
            self.assertEqual(place["kind"] == "space", y < world_map.SPACE_H, place["id"])

    def test_unknown_home_goes_to_placeholder(self):
        self.assertEqual(world_map.home_of({"home": "yok-boyle-bir-yer"})["kind"], "unknown")
        self.assertEqual(world_map.home_of({})["kind"], "unknown")

    def test_countries_loaded(self):
        countries = world_map.load_countries()
        self.assertGreater(len(countries), 150)
        self.assertNotIn("ATA", [c["id"] for c in countries])      # Antarktika çizilmez


class SpreadLayoutTests(unittest.TestCase):
    def test_nodes_do_not_overlap_and_stay_near_their_pin(self):
        groups = {"a": ((0.30, 0.20), [f"a{i}" for i in range(11)]),     # Gotham gibi kalabalık bir yer
                  "b": ((0.302, 0.201), ["b0", "b1"]),                   # Hemen yanında başka bir yer
                  "c": ((0.70, 0.30), ["c0"])}
        scale, min_dist = 1500, 30
        positions = world_map.spread_layout(groups, scale, min_dist)
        self.assertEqual(len(positions), 14)
        points = [(x * scale, y * scale) for x, y in positions.values()]
        closest = min(math.dist(p, q) for i, p in enumerate(points) for q in points[i + 1:])
        self.assertGreater(closest, min_dist * 0.9)
        x, y = positions["c0"]                     # Tek başına olan karakter iğnesinin hemen yanında
        self.assertLess(math.dist((x * scale, y * scale), (0.70 * scale, 0.30 * scale)), min_dist * 1.5)
        self.assertEqual(positions, world_map.spread_layout(groups, scale, min_dist))   # Hep aynı sonuç

    def test_render_view_size(self):
        image = world_map.render_view(320, 200, 900, (0.5, 0.3), "DC")
        self.assertEqual(image.size, (320, 200))


class HomeValidationTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def test_home_is_validated_and_saved(self):
        with self.assertRaises(ValueError):
            self.dm.add_character({"name": "Kayıp Kahraman", "universe": "DC", "home": "olmayan-yer"})
        with self.assertRaises(ValueError):                      # Latveria Marvel'a ait
            self.dm.add_character({"name": "Yanlış Evren", "universe": "DC", "home": "latveria"})
        hero = self.dm.add_character({"name": "Gotham Bekçisi", "universe": "DC", "home": "gotham"})
        self.assertEqual(DataManager().get_character(hero["id"])["home"], "gotham")
        free = self.dm.add_character({"name": "Gezgin", "universe": "Marvel"})       # Konum zorunlu değil
        self.assertEqual(world_map.home_of(free)["kind"], "unknown")


if __name__ == "__main__":
    unittest.main()
