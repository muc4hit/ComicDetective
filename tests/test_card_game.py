"""
Oyun Salonu — Kahraman Kartları testleri (app/core/card_game.py).
Deste = QUEUE, ortadaki yığın ve son eller = STACK, kart bilgisi = DICTIONARY, ezeli düşman = GRAPH.
"""

import random
import unittest

from testenv import fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app.core import card_game  # noqa: E402
from app.core.card_game import CardGame, COMPUTER, PLAYER, STATS  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402


class CardGameTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def test_scores_come_from_app_data(self):
        stats = card_game.card_stats(self.dm, year=2026)
        self.assertEqual(set(stats), {c["id"] for c in self.dm.characters.all()})
        for values in stats.values():
            self.assertEqual(set(values), set(STATS))
            self.assertTrue(all(10 <= score <= 99 for score, _text in values.values()))
        # Batman: en çok bağlantı ve olay, 1939'dan beri var -> üç özellikte de en üstte
        self.assertEqual(stats["batman"]["baglanti"][0], 99)
        self.assertEqual(stats["batman"]["deneyim"][1], "87 yıl (ilk: 1939)")
        self.assertEqual(stats["batman"]["baglanti"][1], f"{self.dm.graph.degree('batman')} bağlantı")
        # Ham değeri eşit olan kartlar eşit puan alır (Hellboy ve Spawn: tek bağlantı)
        self.assertEqual(stats["hellboy"]["baglanti"][0], stats["spawn"]["baglanti"][0])
        self.assertEqual(stats["supergirl"]["sohret"][0], 99)               # Popülerlikte 1. sırada

    def test_deal_uses_two_queues(self):
        game = CardGame(self.dm, "kisa", rng=random.Random(1))
        self.assertEqual((len(game.player), len(game.computer)), (5, 5))
        cards = game.player.to_list() + game.computer.to_list()
        self.assertEqual(len(set(cards)), 10)                                 # Aynı kart iki kez dağıtılmaz
        self.assertEqual(game.top_cards(), (game.player.peek(), game.computer.peek()))
        with self.assertRaises(ValueError):
            CardGame(self.dm, "dev")
        with self.assertRaises(ValueError):
            game.play("guc")

    def test_winner_takes_both_cards_to_back_of_queue(self):
        game = CardGame(self.dm, "kisa", rng=random.Random(2))
        player_card, computer_card = game.top_cards()
        stat = max(STATS, key=lambda s: game.stats[player_card][s][0] - game.stats[computer_card][s][0])
        player_before, computer_before = game.player.to_list(), game.computer.to_list()
        result = game.play(stat)
        self.assertEqual(result["round"], 1)
        self.assertEqual((result["player_card"], result["computer_card"]), (player_card, computer_card))
        if result["winner"] == PLAYER:
            # Öndeki kart çekildi (DEQUEUE), yığın üstten boşaltıldı (POP) ve destenin SONUNA eklendi (ENQUEUE)
            self.assertEqual(game.player.to_list(), player_before[1:] + [computer_card, player_card])
            self.assertEqual(game.computer.to_list(), computer_before[1:])
            self.assertEqual(game.turn, PLAYER)
        self.assertTrue(game.pot.is_empty())
        self.assertEqual(game.recent()[0], result)                           # Son eller yığınının üstünde

    def test_tie_keeps_cards_in_pot_for_next_winner(self):
        game = CardGame(self.dm, "kisa", rng=random.Random(3))
        player_card, computer_card = game.top_cards()
        stat = "baglanti"
        # Beraberliği zorla: iki kartın puanını eşitle (ezeli düşman bonusu olmayan çiftte)
        game.stats[player_card] = dict(game.stats[player_card], baglanti=(50, "test"))
        game.stats[computer_card] = dict(game.stats[computer_card], baglanti=(50, "test"))
        game.is_enemy = lambda card, other: False
        result = game.play(stat)
        self.assertIsNone(result["winner"])
        self.assertEqual(game.pot.to_list(), [player_card, computer_card])    # Kartlar ortadaki yığında
        self.assertEqual(game.counts()["pot"], 2)
        turn = game.turn                                                       # Beraberlikte sıra değişmez
        self.assertEqual(turn, PLAYER)
        # Sonraki eli kazanan ortadaki iki kartı da alır (toplam 4 kart)
        next_player, next_computer = game.top_cards()
        best = max(STATS, key=lambda s: game.stats[next_player][s][0] - game.stats[next_computer][s][0])
        result = game.play(best)
        if result["winner"]:
            self.assertEqual(len(result["taken"]), 4)
            self.assertTrue(game.pot.is_empty())

    def test_enemy_bonus_uses_graph_and_goes_to_chooser(self):
        game = CardGame(self.dm, "kisa", rng=random.Random(4))
        self.assertTrue(game.is_enemy("batman", "joker"))
        self.assertFalse(game.is_enemy("batman", "robin"))
        joker_score = game.stats["joker"]["olay"][0]
        # Graf yönsüz: kenar iki taraf için aynı. Bonus yalnızca özelliği SEÇENE verilir, yoksa iki taraf da
        # +10 alır ve kural sonucu hiç değiştirmezdi.
        self.assertEqual(game.score("joker", "batman", "olay", chooser=True),
                         (joker_score + card_game.ENEMY_BONUS, card_game.ENEMY_BONUS))
        self.assertEqual(game.score("joker", "batman", "olay"), (joker_score, 0))
        self.assertEqual(game.score("robin", "batman", "olay", chooser=True)[1], 0)
        # Oyunda: Batman (oyuncu) Joker'e (rakip) karşı ve seçen oyuncu -> yalnızca oyuncu bonus alır
        game.player.clear(); game.computer.clear()
        game.player.enqueue("batman"); game.computer.enqueue("joker")
        self.assertTrue(game.rivalry())
        result = game.play("olay")
        self.assertEqual((result["player_bonus"], result["computer_bonus"]), (card_game.ENEMY_BONUS, 0))

    def test_computer_choice(self):
        game = CardGame(self.dm, "kisa", "usta", rng=random.Random(5))
        card = game.computer.peek()
        self.assertEqual(game.stats[card][game.computer_choice()][0], max(v[0] for v in game.stats[card].values()))
        self.assertIn(CardGame(self.dm, "kisa", "caylak", rng=random.Random(5)).computer_choice(), STATS)

    def test_full_game_ends_and_card_count_is_kept(self):
        for seed in range(20):
            game = CardGame(self.dm, "kisa", "usta", rng=random.Random(seed))
            while not game.finished:
                stat = game.computer_choice() if game.turn == COMPUTER else random.Random(seed).choice(list(STATS))
                game.play(stat)
                counts = game.counts()
                self.assertEqual(counts["player"] + counts["computer"] + counts["pot"], 10)   # Kart kaybolmaz
            self.assertLessEqual(game.round, game.max_rounds)
            self.assertEqual(game.top_cards(), (None, None))
            if game.winner:
                loser = game.computer if game.winner == PLAYER else game.player
                winner = game.player if game.winner == PLAYER else game.computer
                self.assertGreater(len(winner), len(loser))
            with self.assertRaises(ValueError):
                game.play("olay")

    def test_scores_are_saved(self):
        self.assertEqual(self.dm.card_game_stats(), {"played": 0, "won": 0, "lost": 0, "drawn": 0, "best": 0})
        self.assertTrue(self.dm.record_card_game(PLAYER, 12))                  # İlk galibiyet = rekor
        self.assertFalse(self.dm.record_card_game(PLAYER, 20))
        self.assertTrue(self.dm.record_card_game(PLAYER, 9))
        self.dm.record_card_game(COMPUTER, 15)
        self.dm.record_card_game(None, 30)
        self.assertEqual(DataManager().card_game_stats(),
                         {"played": 5, "won": 3, "lost": 1, "drawn": 1, "best": 9})


if __name__ == "__main__":
    unittest.main()
