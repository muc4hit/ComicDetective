"""
Oyun Salonu — Ben Kimim? testleri (app/core/who_am_i.py).
Soru kataloğu = DICTIONARY (ters dizin), ilişki soruları = GRAPH, gizli kartlar = QUEUE, sorular = STACK.
"""

import math
import random
import unittest

from testenv import fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app.core import who_am_i  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402
from app.core.who_am_i import WRONG_GUESS_COST, WhoAmIGame  # noqa: E402


class WhoAmITests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def test_levels_use_popularity_pools(self):
        self.assertEqual(len(who_am_i.character_pool(self.dm, "kolay")), 24)
        self.assertEqual(len(who_am_i.character_pool(self.dm, "normal")), 48)
        self.assertEqual(set(who_am_i.character_pool(self.dm, "zor")), {c["id"] for c in self.dm.characters.all()})
        self.assertIn("batman", who_am_i.character_pool(self.dm, "kolay"))       # En ünlüler kolay havuzda
        with self.assertRaises(ValueError):
            WhoAmIGame(self.dm, "efsane")
        with self.assertRaises(ValueError):
            WhoAmIGame(self.dm, "kolay", secrets=["hellboy"])                   # Hellboy kolay havuzda değil

    def test_question_catalog_is_an_inverted_index_from_canon_data(self):
        game = WhoAmIGame(self.dm, "normal", rng=random.Random(1))
        pool = set(game.pool)
        for question in game.questions.values():                                 # Her soru havuzu gerçekten böler
            self.assertTrue(question["yes"] <= pool)
            self.assertTrue(0 < len(question["yes"]) < len(pool))
            self.assertIn(question["category"], who_am_i.CATEGORIES)
        dc = {c for c in pool if self.dm.get_character(c)["universe"] == "DC"}
        self.assertEqual(game.questions["evren:DC"]["yes"], dc)
        self.assertIn("batman", game.questions["yil:once:1945"]["yes"])          # Batman: 1939
        self.assertNotIn("spider-man", game.questions["yil:once:1960"]["yes"])   # Spider-Man: 1962
        self.assertIn("wolverine", game.questions["takim:X-Men"]["yes"])
        self.assertIn("batman", game.questions["mekan:gotham"]["yes"])
        # [GRAPH] "X ile bağlantın var mı?" = X'in havuzdaki komşuları; düşman sorusu kenar türüne bakar
        neighbors = {other for other, _edge in self.dm.graph.neighbors("batman") if other in pool}
        self.assertEqual(game.questions["iliski:bag:batman"]["yes"], neighbors)
        self.assertIn("joker", game.questions["iliski:dusman:batman"]["yes"])
        self.assertNotIn("superman", game.questions["iliski:dusman:batman"]["yes"])   # Dost, düşman değil
        many = {c for c in pool if self.dm.graph.degree(c) >= 20}
        self.assertEqual(game.questions["iliski:derece:20"]["yes"], many)

    def test_answers_filter_candidates_and_go_on_a_stack(self):
        game = WhoAmIGame(self.dm, "normal", secrets=["batman"])
        pool = set(game.pool)
        entry = game.ask("evren:DC")                                             # Batman DC -> EVET
        self.assertTrue(entry["answer"])
        self.assertEqual(game.candidates, game.questions["evren:DC"]["yes"])     # EVET: kesişim (∩)
        avengers = game.questions["takim:Avengers"]["yes"]
        self.assertNotIn("takim:Avengers", dict(game.available_questions()))     # DC adaylarını bölmüyor
        entry = game.ask("mekan:gotham")                                         # EVET
        self.assertEqual(entry["after"], len(game.candidates))
        self.assertTrue(game.candidates <= game.questions["mekan:gotham"]["yes"])
        entry = game.ask("iliski:dusman:batman")                                 # Batman kendi düşmanı değil -> HAYIR
        self.assertFalse(entry["answer"])
        self.assertTrue(game.candidates.isdisjoint(game.questions["iliski:dusman:batman"]["yes"]))   # HAYIR: fark (−)
        self.assertIn("batman", game.candidates)
        self.assertTrue(avengers.isdisjoint(game.candidates))
        self.assertTrue(game.candidates < pool)
        # [STACK] en son soru üstte
        self.assertEqual([e["qid"] for e in game.recent()],
                         ["iliski:dusman:batman", "mekan:gotham", "evren:DC"])
        self.assertEqual(game.questions_used, 3)
        self.assertNotIn("evren:DC", dict(game.available_questions()))           # Sorulan soru tekrar listelenmez
        with self.assertRaises(ValueError):
            game.ask("yok-boyle-soru")

    def test_undo_pops_the_stack_and_restores_candidates(self):
        game = WhoAmIGame(self.dm, "normal", secrets=["batman"])
        game.ask("evren:DC")
        before = set(game.candidates)
        game.ask("mekan:gotham")
        undone = game.undo()                                                     # [STACK] POP
        self.assertEqual(undone["qid"], "mekan:gotham")
        self.assertEqual(game.candidates, before)
        self.assertEqual(game.questions_used, 2)                                 # Soru hakkı geri gelmez
        self.assertIn("mekan:gotham", dict(game.available_questions("mekan")))   # Yeniden sorulabilir
        wrong = next(c for c in game.candidates if c != "batman")
        game.guess(wrong)
        self.assertFalse(game.can_undo())                                        # Yanlış tahmin geri alınamaz
        self.assertIsNone(game.undo())

    def test_guess_points_and_next_card(self):
        game = WhoAmIGame(self.dm, "kolay", secrets=["joker", "spider-man"])
        start = who_am_i.LEVELS["kolay"][2]
        game.ask("evren:DC")
        result = game.guess("batman")                                            # Yanlış tahmin
        self.assertFalse(result["correct"])
        self.assertNotIn("batman", game.candidates)
        self.assertEqual(game.card_points(), start - 1 - WRONG_GUESS_COST)
        self.assertEqual(game.recent(1)[0]["kind"], "tahmin")
        with self.assertRaises(ValueError):
            game.guess("batman")                                                 # Elenen aday tahmin edilemez
        result = game.guess("joker")                                             # Doğru
        self.assertEqual((result["correct"], result["points"], result["questions"], result["wrong"]),
                         (True, start - 3, 1, 1))
        self.assertEqual(game.secret, "spider-man")                              # [QUEUE] sıradaki kart öne geçti
        self.assertEqual((game.questions_used, len(game.asked), game.candidates), (0, 0, set(game.pool)))
        self.assertEqual(game.give_up()["points"], 0)                            # Pes: 0 puan
        self.assertTrue(game.finished)
        self.assertEqual((game.score, game.solved_count(), game.max_score()), (start - 3, 1, start * 2))
        with self.assertRaises(ValueError):
            game.ask("evren:DC")

    def test_pass_sends_card_to_back_of_queue(self):
        game = WhoAmIGame(self.dm, "kolay", secrets=["batman", "joker", "thor"])
        game.ask("evren:DC")
        self.assertEqual(game.pass_card(), "batman")                             # DEQUEUE + ENQUEUE
        self.assertEqual(game.deck.to_list(), ["joker", "thor", "batman"])
        self.assertEqual((game.secret, game.passes_left, game.questions_used), ("joker", 1, 0))
        self.assertEqual(game.candidates, set(game.pool))                        # Yeni kart en baştan
        game.pass_card()
        self.assertFalse(game.can_pass())                                        # Pas hakkı bitti
        with self.assertRaises(ValueError):
            game.pass_card()
        self.assertEqual(game.passed, {"batman", "joker"})

    def test_smart_question_is_a_binary_search(self):
        game = WhoAmIGame(self.dm, "kolay", rng=random.Random(2))
        qid = game.best_question()
        n = len(game.candidates)
        best_gap = abs(2 * len(game.questions[qid]["yes"]) - n)
        for other, _text in game.available_questions():                          # En eşit bölen soru
            self.assertLessEqual(best_gap, abs(2 * len(game.questions[other]["yes"]) - n))
        # Akıllı sorularla her karakter en fazla ⌈log2(24)⌉ + 1 = 6 soruda bulunur
        limit = math.ceil(math.log2(len(game.pool))) + 1
        for secret in game.pool:
            trial = WhoAmIGame(self.dm, "kolay", secrets=[secret])
            while len(trial.candidates) > 1 and trial.best_question():
                trial.ask(trial.best_question())
            self.assertEqual(trial.candidates, {secret})
            self.assertLessEqual(trial.questions_used, limit)

    def test_scores_are_saved(self):
        self.assertEqual(self.dm.whoami_stats(),
                         {"played": 0, "solved": 0, "cards": 0, "best": {"kolay": 0, "normal": 0, "zor": 0}})
        self.assertTrue(self.dm.record_whoami("normal", 30, 4, 5))               # İlk oyun = rekor
        self.assertFalse(self.dm.record_whoami("normal", 25, 5, 5))
        self.assertTrue(self.dm.record_whoami("zor", 12, 2, 5))
        with self.assertRaises(ValueError):
            self.dm.record_whoami("efsane", 10, 1, 5)
        self.assertEqual(DataManager().whoami_stats(),
                         {"played": 3, "solved": 11, "cards": 15, "best": {"kolay": 0, "normal": 30, "zor": 12}})


if __name__ == "__main__":
    unittest.main()
