"""
Veri yapılarının birim testleri.

Çalıştırmak için proje klasöründe:
    python -m unittest discover tests -v
"""

import unittest

import testenv  # noqa: F401  (proje klasörünü yola ekler, veriyi geçici klasöre yönlendirir)
from app.data_structures import CharacterDictionary, Queue, RelationshipGraph, Stack  # noqa: E402


class StackTests(unittest.TestCase):
    def test_lifo_order(self):
        s = Stack()
        for name in ("Batman", "Joker", "Harley Quinn"):
            s.push(name)
        self.assertEqual(s.peek(), "Harley Quinn")
        self.assertEqual(s.pop(), "Harley Quinn")   # Son giren ilk çıkar
        self.assertEqual(s.pop(), "Joker")
        self.assertEqual(s.size(), 1)

    def test_pop_empty_raises(self):
        s = Stack()
        self.assertTrue(s.is_empty())
        self.assertIsNone(s.peek())
        with self.assertRaises(IndexError):
            s.pop()

    def test_capacity_drops_oldest(self):
        s = Stack(capacity=3)
        for i in range(5):
            s.push(i)
        self.assertEqual(s.to_list(), [2, 3, 4])


class QueueTests(unittest.TestCase):
    def test_fifo_order(self):
        q = Queue()
        for name in ("Batman", "Joker", "Harley Quinn"):
            q.enqueue(name)
        self.assertEqual(q.peek(), "Batman")
        self.assertEqual(q.dequeue(), "Batman")     # İlk giren ilk çıkar
        self.assertEqual(q.to_list(), ["Joker", "Harley Quinn"])
        self.assertEqual(len(q), 2)

    def test_empty_then_reuse(self):
        q = Queue()
        q.enqueue(1)
        q.dequeue()
        self.assertTrue(q.is_empty())
        with self.assertRaises(IndexError):
            q.dequeue()
        q.enqueue(2)                                # Boşaldıktan sonra tekrar çalışmalı
        q.enqueue(3)
        self.assertEqual(q.to_list(), [2, 3])


class DictionaryTests(unittest.TestCase):
    def setUp(self):
        self.d = CharacterDictionary()
        self.d.add({"id": "batman", "name": "Batman", "universe": "DC", "powers": ["Dedektiflik"]})
        self.d.add({"id": "iron-man", "name": "Iron Man", "universe": "Marvel", "powers": ["Zırh"]})

    def test_get_and_name_index(self):
        self.assertEqual(self.d.get("batman")["name"], "Batman")
        self.assertEqual(self.d.get_by_name("İRON man")["id"], "iron-man")   # Türkçe İ desteği
        self.assertIsNone(self.d.get("yok"))

    def test_duplicates_rejected(self):
        with self.assertRaises(KeyError):
            self.d.add({"id": "batman", "name": "Başka"})
        with self.assertRaises(ValueError):
            self.d.add({"id": "batman-2", "name": "batman"})

    def test_update_moves_indexes(self):
        self.d.update("batman", {"name": "Dark Knight", "universe": "Diğer"})
        self.assertIsNone(self.d.get_by_name("Batman"))
        self.assertEqual(self.d.get_by_name("dark knight")["id"], "batman")
        self.assertEqual(self.d.ids_in_universe("Diğer"), {"batman"})
        self.assertEqual(self.d.ids_in_universe("DC"), set())

    def test_search_and_remove(self):
        self.assertEqual([c["id"] for c in self.d.search("zırh")], ["iron-man"])
        self.assertEqual([c["id"] for c in self.d.search("", "DC")], ["batman"])
        self.d.remove("batman")
        self.assertNotIn("batman", self.d)
        self.assertEqual(self.d.count_by_universe(), {"Marvel": 1})

    def test_unique_id(self):
        self.assertEqual(self.d.make_unique_id("Batman"), "batman-2")
        self.assertEqual(self.d.make_unique_id("Kara Şövalye"), "kara-sovalye")


class GraphTests(unittest.TestCase):
    def setUp(self):
        g = RelationshipGraph()
        g.add_edge("batman", "joker", "dusman")
        g.add_edge("batman", "superman", "dost")
        g.add_edge("joker", "harley", "ortak")
        g.add_edge("superman", "spider-man", "dost")
        g.add_node("spawn")                        # Bağlantısız düğüm
        self.g = g

    def test_undirected_edges(self):
        self.assertTrue(self.g.has_edge("joker", "batman"))
        self.assertEqual(self.g.degree("batman"), 2)
        self.assertEqual(self.g.edge_count(), 4)
        self.assertFalse(self.g.add_edge("joker", "batman", "dost"))   # Tekrar eklenemez

    def test_shortest_path_bfs(self):
        self.assertEqual(self.g.find_path("harley", "spider-man"),
                         ["harley", "joker", "batman", "superman", "spider-man"])
        self.assertIsNone(self.g.find_path("batman", "spawn"))
        self.assertEqual(self.g.find_path("batman", "batman"), ["batman"])

    def test_path_with_type_filter(self):
        self.assertIsNone(self.g.find_path("harley", "spider-man", allowed_types={"dost"}))
        self.assertEqual(self.g.find_path("batman", "spider-man", {"dost"}),
                         ["batman", "superman", "spider-man"])

    def test_remove_node_removes_edges(self):
        self.g.remove_node("batman")
        self.assertFalse(self.g.has_edge("joker", "batman"))
        self.assertEqual(self.g.edge_count(), 2)

    def test_path_through_allowed_nodes_only(self):
        # Bağlantı Vakası: yalnızca panodaki (izin verilen) düğümlerden geçilebilir
        self.assertIsNone(self.g.find_path("joker", "spider-man", allowed_nodes={"batman"}))
        self.assertEqual(self.g.find_path("joker", "spider-man", allowed_nodes={"batman", "superman"}),
                         ["joker", "batman", "superman", "spider-man"])
        self.assertEqual(self.g.reachable("joker", {"batman", "harley"}), {"joker", "batman", "harley"})

    def test_multi_source_bfs(self):
        # Çok kaynaklı BFS: {harley, joker} grubundan {spider-man} grubuna en kısa yol
        self.assertEqual(self.g.find_path_between({"harley", "joker"}, {"spider-man"}),
                         ["joker", "batman", "superman", "spider-man"])
        self.assertIsNone(self.g.find_path_between({"spawn"}, {"batman"}))

    def test_bfs_levels(self):
        levels = dict(self.g.bfs_order("batman"))
        self.assertEqual(levels["batman"], 0)
        self.assertEqual(levels["joker"], 1)
        self.assertEqual(levels["harley"], 2)
        self.assertNotIn("spawn", levels)


if __name__ == "__main__":
    unittest.main()
