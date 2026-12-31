"""
Oyun Salonu — Şehir Savunması testleri (app/core/city_defense.py).
Dalga sırası ve şeritler = QUEUE, savaş alanı = DICTIONARY, taraflar/kadro/2 kat hasar = GRAPH,
"Geri Al" = STACK. Roller/tipler kanonik güçlerden; küreler, süper güçler ve güçlendirme.
"""

import random
import unittest

from testenv import fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app.core import city_defense  # noqa: E402
from app.core.city_defense import (BOUNTY, COLS, ENEMY_MULTIPLIER, FIRST_WAVE_AT, HENCHMAN, HERO,  # noqa: E402
                                   MAX_LEVEL, ORB_LIFE, ORB_VALUE, RECHARGE, ROSTER_SIZE, SKY_ORB_EVERY, SPACING,
                                   START_LIVES, VILLAIN, VILLAIN_RANGE, CityDefenseGame)
from app.core.data_manager import DataManager  # noqa: E402


class CityDefenseTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def make(self, waves, roster=("batman", "superman"), level="normal"):
        return CityDefenseGame(self.dm, level, rng=random.Random(1), waves=waves, roster=list(roster))

    @staticmethod
    def run_until(game, done, seconds=300, dt=0.1):
        """Oyunu koşul sağlanana kadar ilerletir; bütün olayları döndürür."""
        events = []
        for _ in range(int(seconds / dt)):
            events += game.update(dt)
            if done(events):
                break
        return events

    @staticmethod
    def arrive(game, lane=0):
        """İlk kötü sahaya girene kadar oyunu küçük adımlarla ilerletir ve o kötüyü döndürür."""
        while game.lanes[lane].is_empty():
            game.update(0.1)
        return game.lanes[lane].peek()

    # ---- Veri: taraflar, değerler, roller ---------------------------------------------------
    def test_sides_come_from_teams_and_relationship_graph(self):
        sides = city_defense.character_sides(self.dm)
        self.assertEqual(set(sides), {c["id"] for c in self.dm.characters.all()})    # Herkesin tarafı var
        for hero in ("batman", "superman", "hulk"):                                  # Kahraman takımları
            self.assertEqual(sides[hero], HERO)
        for villain in ("joker", "magneto", "thanos", "catwoman"):                  # Kötü takımları
            self.assertEqual(sides[villain], VILLAIN)
        self.assertEqual(sides["bane"], VILLAIN)      # Takımsız; ilişki ağında Batman'in düşmanı
        self.assertEqual(sides["deadpool"], HERO)     # Takımsız; yalnızca kötülerle düşman
        self.assertGreater(list(sides.values()).count(HERO), 20)
        self.assertGreater(list(sides.values()).count(VILLAIN), 20)

    def test_unit_stats_are_derived_from_card_scores(self):
        stats = city_defense.unit_stats(self.dm)
        self.assertEqual(len(stats), len(self.dm.characters.all()))
        for values in stats.values():
            self.assertTrue(18 <= values["damage"] <= 43)
            self.assertTrue(135 <= values["hero_hp"] <= 270)
            self.assertIn(values["cost"], (50, 75, 100, 125))
            self.assertTrue(0.22 <= values["speed"] <= 0.36)
            self.assertGreater(values["villain_hp"], 0)
            self.assertIn(values["role"], city_defense.HERO_ROLES)
            self.assertIn(values["kind"], city_defense.VILLAIN_KINDS)
        self.assertGreater(stats["batman"]["damage"], stats["bane"]["damage"])     # Daha çok bağlantı = daha çok hasar

    def test_roles_and_kinds_come_from_canonical_powers(self):
        game = self.make([])
        roles = {"iron-man": "nisanci", "hawkeye": "nisanci", "superman": "muhafiz", "hulk": "muhafiz",
                 "captain-america": "muhafiz", "wolverine": "dovuscu", "black-widow": "dovuscu",
                 "doctor-strange": "buyucu", "thor": "buyucu", "batman": "stratejist",
                 "ant-man": "stratejist"}       # "Küçülme ve büyüme" bir büyü değildir
        for hero, role in roles.items():
            self.assertEqual(game.role(hero), role, hero)
        kinds = {"joker": "lider", "thanos": "lider", "cheetah": "kosucu", "juggernaut": "dev",
                 "green-goblin": "ucan", "deathstroke": "nisanci", "loki": "buyucu"}
        for villain, kind in kinds.items():
            self.assertEqual(game.kind(villain), kind, villain)
        self.assertEqual(city_defense.hero_role({"powers": []}), "dovuscu")             # Gücü yazılmamışsa
        self.assertEqual(city_defense.villain_kind({"powers": ["Işınlanma"]}), "ucan")  # Türkçe büyük I
        self.assertEqual(game.cost("ant-man"), 50)                                     # Stratejist ucuzdur

    # ---- QUEUE: dalga sırası ve şeritler ---------------------------------------------------
    def test_wave_queue_releases_villains_in_time_order(self):
        game = self.make([[(0, "cheetah"), (1, "juggernaut")], [(2, "cheetah")]])
        upcoming = game.upcoming(10)
        self.assertEqual([(e["lane"], e["villain"], e["wave"]) for e in upcoming],
                         [(0, "cheetah", 1), (1, "juggernaut", 1), (2, "cheetah", 2)])
        self.assertEqual(upcoming[0]["time"], FIRST_WAVE_AT)
        self.assertEqual([e["time"] for e in upcoming], sorted(e["time"] for e in upcoming))
        self.assertEqual((game.total_villains, game.total_waves, game.remaining()), (3, 2, 3))

        events = game.update(FIRST_WAVE_AT)                  # İlk kötünün zamanı geldi: DEQUEUE -> ENQUEUE
        self.assertIn(("dalga", 1), events)
        self.assertEqual([unit["id"] for unit in game.lanes[0]], ["cheetah"])
        self.assertEqual(len(game.wave_queue), 2)
        self.assertEqual(game.upcoming(1)[0]["villain"], "juggernaut")
        events = self.run_until(game, lambda ev: ("dalga", 2) in ev)
        self.assertIn(("dalga", 2), events)

    def test_generated_waves_end_with_a_boss(self):
        game = CityDefenseGame(self.dm, "normal", rng=random.Random(4))
        entries = game.upcoming(100)
        bosses = [entry for entry in entries if entry["boss"]]
        self.assertEqual(len(bosses), game.total_waves)                          # Her dalganın sonunda bir lider
        for number in range(1, game.total_waves + 1):
            self.assertTrue([e for e in entries if e["wave"] == number][-1]["boss"])
        self.assertTrue(entries[-1]["final"])
        lane, villain = entries[0]["lane"], entries[0]["villain"]
        normal_hp = game._enter(lane, villain, [])["max_hp"]
        self.assertEqual(game._enter(lane, villain, [], boss=True)["max_hp"], round(normal_hp * 2))

    def test_lane_is_fifo_villains_never_overtake(self):
        # Yavaş Dev önde, hızlı Koşucular arkada: hızlılar öndekini geçemez, sırada bekler
        game = self.make([[(0, "juggernaut"), (0, "cheetah"), (0, "harley-quinn")]], roster=["batman"])
        order = None
        breaches = []
        for _ in range(3000):
            for kind, info in game.update(0.1):
                if kind == "sehir":
                    breaches.append(info["id"])
            units = game.lanes[0].to_list()
            for front, back in zip(units, units[1:]):      # Arkadaki hep öndekinin en az SPACING gerisinde
                self.assertGreaterEqual(back["x"], front["x"] + SPACING - 1e-9)
            if len(units) == 3 and order is None:
                order = [unit["id"] for unit in units]
            if game.finished:
                break
        self.assertEqual(order, ["juggernaut", "cheetah", "harley-quinn"])
        self.assertEqual(breaches, ["juggernaut", "cheetah", "harley-quinn"])   # Şehre de geliş sırasıyla
        self.assertEqual(game.lives, START_LIVES - 3)
        self.assertTrue(game.finished)

    def test_removing_defeated_villains_keeps_queue_order(self):
        game = self.make([[(0, "cheetah"), (0, "juggernaut"), (0, "harley-quinn")]], roster=["batman"])
        self.run_until(game, lambda ev: len(game.lanes[0]) == 3)
        middle = game.lanes[0].to_list()[1]
        middle["hp"] = 0                                     # Ortadaki yenildi (ör. Büyücü alan saldırısı)
        events = []
        game._remove_dead(0, events)                         # Kuyruk bir tur döndürülür
        self.assertEqual([unit["id"] for unit in game.lanes[0]], ["cheetah", "harley-quinn"])
        self.assertEqual([kind for kind, _ in events].count("yendi"), 1)
        self.assertEqual(game.defeated, 1)

    # ---- Saldırı: kuyruğun başı, ezeli düşman (GRAPH), mermiler ------------------------------
    def test_hero_hits_front_villain_and_enemy_gets_double_damage(self):
        self.assertTrue(self.make([]).is_enemy("batman", "joker"))
        for hero, bonus in (("batman", True), ("superman", False)):
            game = self.make([[(0, "joker"), (0, "bane")]], roster=[hero])
            if not bonus:
                self.assertFalse(game.is_enemy(hero, "joker"))
            unit = game.place(hero, 0, 0)
            events = self.run_until(game, lambda ev: any(kind == "vurus" for kind, _ in ev))
            hit = next(info for kind, info in events if kind == "vurus")
            front = game.lanes[0].peek()
            self.assertEqual(front["id"], "joker")                 # Baştaki (önde olan) vurulur
            self.assertEqual(hit["uid"], front["uid"])
            self.assertEqual(hit["bonus"], bonus)
            damage = unit["damage"] * (ENEMY_MULTIPLIER if bonus else 1)
            self.assertEqual(hit["damage"], damage)
            self.assertEqual(front["hp"], front["max_hp"] - damage)

    def test_ranged_hero_fires_a_projectile_melee_hero_waits(self):
        game = self.make([[(0, "cheetah")]], roster=["iron-man", "superman"])
        game.energy = 1000
        game.place("iron-man", 0, 0)                               # Nişancı: şeridin sonuna kadar
        game.place("superman", 1, 0)                               # Muhafız (başka şeritte; işe yaramaz)
        cheetah = self.arrive(game)
        cheetah["x"] = 6.0
        game.grid[(0, 0)]["cooldown"] = 0
        self.assertNotIn("vurus", [kind for kind, _ in game.update(0.01)])   # Önce mermi çıkar, hasar yok
        self.assertEqual(len(game.shots), 1)
        events = self.run_until(game, lambda ev: any(kind == "vurus" for kind, _ in ev), dt=0.05)
        self.assertTrue(any(kind == "vurus" for kind, _ in events))   # Mermi kötüye ulaşınca hasar
        self.assertLess(cheetah["hp"], cheetah["max_hp"])
        self.assertEqual(game.shots, [])

        melee = self.make([[(0, "cheetah")]], roster=["superman"])
        melee.place("superman", 0, 0)
        cheetah = self.arrive(melee)
        cheetah["x"] = 3.0
        self.assertFalse(any(kind == "vurus" for kind, _ in melee.update(0.05)))   # Uzak: vuramaz
        self.run_until(melee, lambda ev: any(kind == "vurus" for kind, _ in ev))
        self.assertLessEqual(cheetah["x"], 1 + 0.35 + 1e-6)                        # Yanına gelince vurur

    def test_mage_hits_everyone_in_range_and_slows(self):
        game = self.make([[(0, "cheetah"), (0, "harley-quinn")]], roster=["thor"])
        game.place("thor", 0, 0)
        self.run_until(game, lambda ev: len(game.lanes[0]) == 2)
        first, second = game.lanes[0].to_list()
        first["x"], second["x"] = 1.5, 2.6
        game.grid[(0, 0)]["cooldown"] = 0
        events = game.update(0.01)
        hit = {info["uid"] for kind, info in events if kind == "vurus"}
        self.assertEqual(hit, {first["uid"], second["uid"]})       # İkisine birden
        self.assertIn("alan", [kind for kind, _ in events])
        self.assertTrue(first["slow"] > 0 and second["slow"] > 0)

    def test_defeated_villain_drops_orb_and_city_is_saved(self):
        game = self.make([[(0, "cheetah")]], roster=["iron-man"])
        game.place("iron-man", 0, 0)
        events = self.run_until(game, lambda ev: any(kind == "bitti" for kind, _ in ev))
        self.assertIn("yendi", [kind for kind, _ in events])
        self.assertTrue(game.lanes[0].is_empty())                  # DEQUEUE
        self.assertEqual(game.defeated, 1)
        self.assertTrue(game.finished and game.won)
        self.assertEqual(game.lives, START_LIVES)
        self.assertEqual(game.score(), 10 + START_LIVES * 30)
        drops = [info for kind, info in events if kind == "kure" and info["source"] == "kotu"]
        self.assertEqual([orb["value"] for orb in drops], [BOUNTY])

    def test_villain_stops_at_hero_and_can_defeat_it(self):
        game = self.make([[(0, "cheetah")]], roster=["batman"])
        game.place("batman", 0, 5)
        self.arrive(game)["hp"] = 10 ** 6                          # Yenilmez kötü: kahramana dayanıp saldırsın
        events = []
        while not any(kind == "yenildi" for kind, _ in events):
            events += game.update(0.1)
            if game.grid:
                self.assertGreaterEqual(game.lanes[0].peek()["x"], 6 - 1e-9)   # Kahramanın önünde durur
        self.assertEqual(game.grid, {})
        self.assertAlmostEqual(game.recharge["batman"], RECHARGE, delta=0.11)
        game.energy = 1000
        ok, reason = game.can_place("batman", 1, 0)
        self.assertFalse(ok)
        self.assertIn("toparlanıyor", reason)
        self.run_until(game, lambda ev: "batman" not in game.recharge, seconds=RECHARGE + 1)
        self.assertTrue(game.can_place("batman", 1, 0)[0])

    # ---- Kötü tipleri ------------------------------------------------------------------------
    def test_ranged_villain_stops_at_range_and_runs_out_of_ammo(self):
        game = self.make([[(0, "deathstroke")]], roster=["superman"])
        hero = game.place("superman", 0, 2)
        villain = self.arrive(game)
        villain["hp"] = 10 ** 6
        self.run_until(game, lambda ev: villain["target"] is not None)
        self.assertAlmostEqual(villain["x"], 3 + VILLAIN_RANGE, delta=0.05)   # Menzilde durur
        self.run_until(game, lambda ev: villain["ammo"] == 0, seconds=30)
        self.assertLess(hero["hp"], hero["max_hp"])                          # Mermileri kahramana çarptı
        self.run_until(game, lambda ev: villain["x"] <= 3 + 1e-6, seconds=30)
        self.assertAlmostEqual(villain["x"], 3, delta=1e-6)                   # Mermisi bitti: yakına geldi

    def test_flying_villain_jumps_over_the_first_hero(self):
        game = self.make([[(0, "green-goblin")]], roster=["superman", "batman"])
        game.energy = 1000
        wall = game.place("superman", 0, 5)
        game.place("batman", 0, 1)
        goblin = self.arrive(game)
        goblin["hp"] = 10 ** 6
        events = self.run_until(game, lambda ev: any(kind == "sicra" for kind, _ in ev))
        self.assertIn("sicra", [kind for kind, _ in events])
        self.assertEqual((goblin["x"], goblin["jumps"]), (5, 0))             # Muhafızın hemen soluna kondu
        self.run_until(game, lambda ev: goblin["target"] is not None)
        self.assertEqual(goblin["target"], (0, 1))                          # Sıradaki kahramanda durdu: bir kez atlar
        self.assertIsNone(game._first_ahead(0, 5))                          # Muhafız artık ona vuramaz (arkasında)
        self.assertEqual(wall["hp"], wall["max_hp"])

    def test_leader_summons_henchmen_to_the_end_of_the_lane(self):
        game = self.make([[(0, "joker")]], roster=["batman"])
        joker = self.arrive(game)
        events = self.run_until(game, lambda ev: any(kind == "cagir" for kind, _ in ev))
        self.assertIn("cagir", [kind for kind, _ in events])
        ids = [unit["id"] for unit in game.lanes[0]]
        self.assertEqual(ids, ["joker", HENCHMAN, HENCHMAN])                 # ENQUEUE: sıranın sonuna
        self.assertEqual(joker["summons"], 1)
        self.assertFalse(game.is_enemy("batman", HENCHMAN))
        self.assertEqual(game.unit_name(game.lanes[0].to_list()[1]), "Yardakçı")
        self.assertEqual(game.total_villains, 1)                             # Yardakçılar dalga sayısına girmez

    # ---- Enerji küreleri, süper güç, güçlendirme ---------------------------------------------
    def test_orbs_fall_must_be_collected_and_fade(self):
        game = self.make([[(0, "joker")]], roster=["batman"])
        events = self.run_until(game, lambda ev: any(kind == "kure" for kind, _ in ev))
        orb = next(info for kind, info in events if kind == "kure")
        self.assertEqual((orb["source"], orb["value"]), ("gok", ORB_VALUE))
        self.assertAlmostEqual(game.time, 2.0, delta=0.11)                    # İlk küre oyunun 2. saniyesinde
        energy = game.energy
        self.assertIs(game.collect(orb["id"]), orb)
        self.assertEqual(game.energy, energy + ORB_VALUE)
        self.assertIsNone(game.collect(orb["id"]))                            # Bir kez toplanır
        events = self.run_until(game, lambda ev: any(kind == "sondu" for kind, _ in ev),
                                seconds=SKY_ORB_EVERY + ORB_LIFE + 1)
        faded = next(info for kind, info in events if kind == "sondu")
        self.assertAlmostEqual(game.time - faded["born"], ORB_LIFE, delta=0.11)   # Toplanmayan söner

    def test_strategist_produces_orbs(self):
        game = self.make([[(4, "cheetah")]], roster=["batman"])
        game.place("batman", 2, 0)
        events = self.run_until(game, lambda ev: any(kind == "kure" and info["source"] == "kahraman"
                                                     for kind, info in ev), seconds=10)
        orb = next(info for kind, info in events if kind == "kure" and info["source"] == "kahraman")
        self.assertEqual((orb["row"], orb["x"]), (2, 0.5))

    def test_super_powers(self):
        game = self.make([[(0, "cheetah"), (0, "harley-quinn")], [(3, "juggernaut")]],
                         roster=["iron-man", "superman", "batman"])
        game.energy = 1000
        self.run_until(game, lambda ev: len(game.lanes[0]) == 2)
        shooter = game.place("iron-man", 0, 0)
        with self.assertRaises(ValueError):                                  # Halka dolmadan olmaz
            game.use_super(0, 0)
        for unit in game.lanes[0]:
            unit["x"] = 5.0 if unit["id"] == "cheetah" else 6.0
            unit["hp"] = unit["max_hp"] = 10 ** 4                            # Bu testte yenilmesinler
        shooter["power"] = 1.0
        events = game.use_super(0, 0)                                        # Yaylım Ateşi: bütün şerit
        self.assertEqual(events[0], ("super", {"role": "nisanci", "lane": 0, "col": 0, "id": "iron-man"}))
        self.assertEqual(len([kind for kind, _ in events if kind == "vurus"]), 2)
        self.assertEqual(shooter["power"], 0)

        wall = game.place("superman", 0, 3)                                  # Kalkan Duvarı
        wall["hp"], wall["power"] = 10, 1.0
        front = game.lanes[0].peek()
        front["x"] = 4.0
        game.use_super(0, 3)
        self.assertEqual(wall["hp"], wall["max_hp"])
        self.assertGreater(wall["shield"], 0)
        self.assertGreater(front["x"], 4.0)                                  # Geri itildi
        units = game.lanes[0].to_list()
        for a, b in zip(units, units[1:]):
            self.assertGreaterEqual(b["x"], a["x"] + SPACING - 1e-9)         # Sıra bozulmadı

        planner = game.place("batman", 1, 0)                                 # Usta Plan
        game.recharge["superman"] = 5
        planner["power"], energy = 1.0, game.energy
        game.use_super(1, 0)
        self.assertEqual(game.energy, energy + 100)
        self.assertEqual(game.recharge, {})

    def test_upgrade_raises_level_and_stats(self):
        game = self.make([], roster=["iron-man", "batman"])
        with self.assertRaises(ValueError):
            game.upgrade("iron-man")                                         # Sahada değil
        game.energy = 1000
        unit = game.place("iron-man", 0, 0)
        price = game.upgrade_cost("iron-man")
        self.assertEqual(price, 100)                                         # 125 × 0,8
        damage, max_hp, energy = unit["damage"], unit["max_hp"], game.energy
        unit["hp"] = 1
        game.upgrade("iron-man")
        self.assertEqual((unit["level"], unit["damage"], unit["max_hp"], unit["hp"]),
                         (2, round(damage * 1.35), round(max_hp * 1.25), round(max_hp * 1.25)))
        self.assertEqual(game.energy, energy - price)
        game.upgrade("iron-man")
        self.assertEqual(unit["level"], MAX_LEVEL)
        self.assertIsNone(game.upgrade_cost("iron-man"))
        with self.assertRaises(ValueError):
            game.upgrade("iron-man")
        self.assertIsNone(game.upgrade_cost("batman"))                       # Sahada değil

    # ---- DICTIONARY + STACK: yerleştirme ve Geri Al ----------------------------------------
    def test_can_place_reasons_and_undo_stack(self):
        game = self.make([[(2, "joker")]], roster=["batman", "superman"])
        self.assertIn("kadronda", game.can_place("joker", 0, 0)[1])
        self.assertIn("dışı", game.can_place("batman", 7, 0)[1])
        game.energy = 1000
        game.place("batman", 0, 0)
        self.assertEqual(game.grid[(0, 0)]["id"], "batman")       # (şerit, kare) -> kahraman
        self.assertEqual(game.hero_cell("batman"), (0, 0))
        self.assertIn("dolu", game.can_place("superman", 0, 0)[1])
        self.assertIn("zaten sahada", game.can_place("batman", 1, 0)[1])
        with self.assertRaises(ValueError):
            game.place("batman", 1, 0)
        game.place("superman", 1, 0)
        energy = game.energy
        self.assertEqual(game.undo(), "superman")                  # LIFO: son yerleştirilen önce
        self.assertEqual(game.energy, energy + game.cost("superman") // 2)
        self.assertEqual(game.undo(), "batman")
        self.assertIsNone(game.undo())
        self.assertEqual(game.grid, {})

        game.place("batman", 0, 0)                                  # Yenilen kahramanın kaydı atlanır
        del game.grid[(0, 0)]
        self.assertIsNone(game.undo())
        game.energy = 0
        self.assertIn("enerji", game.can_place("batman", 0, 0)[1])

    def test_cannot_place_on_a_villain(self):
        game = self.make([[(0, "joker")]], roster=["batman"])
        self.arrive(game)["x"] = 4.5                                # Kötü 4,5–5,3 arasını kaplar
        game.energy = 1000
        self.assertFalse(game.can_place("batman", 0, 4)[0])
        self.assertIn("kötü var", game.can_place("batman", 0, 5)[1])
        self.assertTrue(game.can_place("batman", 0, 6)[0])          # Kötünün arkası (geçtiği yer) serbest
        self.assertTrue(game.can_place("batman", 0, 2)[0])
        self.assertTrue(game.can_place("batman", 0, COLS - 1)[0])

    # ---- GRAPH: kadro, zorluk ---------------------------------------------------------------
    def test_roster_prefers_enemies_of_incoming_villains(self):
        game = CityDefenseGame(self.dm, "normal", rng=random.Random(3), waves=[[(0, "joker"), (1, "joker")]])
        self.assertEqual(game.roster[0], "batman")                 # Joker'in ezeli düşmanı en başta
        self.assertEqual(len(game.roster), ROSTER_SIZE)
        self.assertEqual(len(set(game.roster)), ROSTER_SIZE)
        self.assertTrue(all(game.sides[hero] == HERO for hero in game.roster))
        self.assertEqual(game.enemy_lanes("batman"), {0, 1})
        roles = {game.role(hero) for hero in game.roster}
        self.assertTrue({"stratejist", "muhafiz", "nisanci"} <= roles)   # Enerji üreten ve duvar olan biri var

        game = CityDefenseGame(self.dm, "zor", rng=random.Random(5))
        incoming = [entry["villain"] for entry in game.wave_queue]
        self.assertTrue(any(game.is_enemy(game.roster[0], villain) for villain in incoming))
        self.assertTrue(all(game.sides[v] == VILLAIN for v in incoming))
        self.assertEqual(game.total_waves, len(city_defense.LEVELS["zor"][1]))

    def test_levels_and_saved_scores(self):
        with self.assertRaises(ValueError):
            CityDefenseGame(self.dm, "efsane")
        easy = CityDefenseGame(self.dm, "kolay", rng=random.Random(1))
        self.assertEqual(len(easy.villain_pool), city_defense.LEVELS["kolay"][3])
        self.assertEqual(easy.total_villains, sum(city_defense.LEVELS["kolay"][1]))

        self.assertTrue(self.dm.record_defense("normal", True, 300, 24))     # İlk skor rekordur
        self.assertFalse(self.dm.record_defense("normal", False, 120, 12))
        with self.assertRaises(ValueError):
            self.dm.record_defense("efsane", True, 10, 1)
        stats = DataManager().defense_stats()                               # Diske yazıldı mı?
        self.assertEqual((stats["played"], stats["won"], stats["defeated"]), (2, 1, 36))
        self.assertEqual(stats["best"], {"kolay": 0, "normal": 300, "zor": 0})

    def test_passive_player_loses_active_player_can_win(self):
        """Kahramanları yerleştirip beklemek yetmez: küre toplamayan, süper güç kullanmayan oyuncu kaybeder."""
        def play(active):
            game = CityDefenseGame(self.dm, "kolay", rng=random.Random(2))
            columns = {"stratejist": 0, "nisanci": 1, "buyucu": 3, "dovuscu": 4, "muhafiz": 5}
            for _ in range(6000):
                if game.finished:
                    break
                game.update(0.1)
                if game.finished:
                    break
                if active:
                    for orb in list(game.orbs):
                        game.collect(orb["id"])
                    for (lane, col), hero in list(game.grid.items()):
                        if hero["power"] >= 1 and not game.finished:
                            game.use_super(lane, col)
                for hero in game.roster:                     # İki oyuncu da kahramanları aynı yere koyar
                    lanes = sorted(range(5), key=lambda l: (sum(1 for c in game.grid if c[0] == l),
                                                            min([e["time"] for e in game.wave_queue
                                                                 if e["lane"] == l] or [999])))
                    for lane in lanes:
                        col = columns[game.role(hero)]
                        if game.can_place(hero, lane, col)[0]:
                            game.place(hero, lane, col)
                            break
            return game
        self.assertFalse(play(active=False).won)
        self.assertTrue(play(active=True).won)


if __name__ == "__main__":
    unittest.main()
