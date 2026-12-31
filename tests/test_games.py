"""
Oyun Salonu'nun üç oyunu ve karakterin giriş animasyonu ekranda, oyuncunun eliyle oynanır: fare, duraklatma, her efekt, oyun sonu.
Kuralların testleri test_city_defense.py, test_card_game.py ve test_who_am_i.py dosyalarındadır.
"""

import random
import time
import unittest
from contextlib import nullcontext
from unittest import mock

import testenv  # noqa: F401  (önce gelmeli: veri klasörünü geçici klasöre yönlendirir)
from hidden_app import HiddenAppTests, buttons, mouse, press, written
from PIL import ImageChops


def differs(old, new):
    """İki resim arasında görünen bir fark var mı?"""
    return ImageChops.difference(old, new).getbbox() is not None


class DefenseTests(HiddenAppTests):
    """Şehir Savunması. Oyunun saatini test çevirir: her adım 0,1 oyun saniyesidir."""

    def setUp(self):
        super().setUp()
        self.panel = self.open("arcade", game="defense").defense
        if self.panel.view == "rules":
            self.panel._toggle_rules()
            self.app.update()
        patch = mock.patch.object(self.panel, "winfo_viewable", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.halt)
        self.game = self.start([[(2, "joker")]], ["batman", "captain-america", "spider-man", "iron-man", "doctor-strange"])

    def start(self, waves=None, roster=None, level="kolay"):
        from app.core.city_defense import CityDefenseGame
        self.game = CityDefenseGame(self.app.data, level, random.Random(4), waves, roster)
        with mock.patch("app.ui.pages.city_defense_panel.CityDefenseGame", return_value=self.game):
            self.panel.new_game()
        self.halt()
        return self.game

    def halt(self):
        """Sıradaki kareyi iptal eder: oyun kendi kendine ilerlemesin."""
        if self.panel._frame_job:
            self.panel.after_cancel(self.panel._frame_job)
            self.panel._frame_job = None

    def turn(self, seconds=.1, draw=True):
        """Oyun döngüsünü çevirir. draw: kareler çizilsin mi?"""
        for _step in range(round(seconds * 10)):
            self.halt()
            self.panel._last = time.perf_counter() - .1
            with nullcontext() if draw else mock.patch.object(self.panel, "_draw_dynamic"):
                self.panel._frame()
            self.halt()

    def spot(self, kind, *at):
        """("kart", kahraman), ("kare", şerit, sütun), ("kure", küre) ya da ("kotu", birim) ekranda nerede?"""
        panel, lay = self.panel, self.panel.layout
        if kind == "kart":
            return lay["hand_x"] + (self.game.roster.index(at[0]) + .5) * lay["card_w"], lay["hand_top"] + 40
        if kind == "kare":
            return panel._px(at[1] + .5), panel._lane_y(at[0])
        return panel._orb_pos(at[0]) if kind == "kure" else (panel._px(at[0]["x"] + .4), panel._lane_y(at[0]["lane"]))

    def click(self, *what):
        self.panel._on_click(mouse(*self.spot(*what)))

    def point(self, *what):
        """Fareyi üstüne getirir; bilgi satırındaki yazıyı döndürür."""
        self.panel._on_motion(mouse(*self.spot(*what)))
        return self.panel._info_line()[0]

    def said(self):
        return self.panel.message[0]

    def villain(self, lane=2, x=5.0, name="joker", **more):
        """Şeride istenen yere bir kötü koyar."""
        self.game._enter(lane, name, [], **more)
        unit = self.game.lanes[lane].to_list()[-1]
        unit["x"] = x
        return unit

    def picture(self):
        self.panel._draw_dynamic()
        return self.panel.slate.picture

    def test_a_whole_game(self):
        """Küreler toplanır, kahramanlar yerleştirilir ve güçlendirilir, süper güçler kullanılır; skor kaydedilir."""
        game, panel, supers = self.start(), self.panel, set()
        won = self.app.data.defense_stats()["won"]
        for step in range(3000):
            for orb in list(game.orbs):
                self.click("kure", orb)
            for cell, hero in list(game.grid.items()):
                if hero["power"] >= 1 and game.lanes[cell[0]]:
                    supers.add(hero["role"])
                    self.click("kare", *cell)
            for hero in game.roster:
                if game.hero_cell(hero) is None and panel._hero_ready(hero)[0]:
                    lane = min(range(5), key=lambda row: (sum(cell[0] == row for cell in game.grid), -len(game.lanes[row])))
                    if panel.selected != hero:
                        self.click("kart", hero)
                    self.click("kare", lane, next(col for col in (1, 0, 2, 3, 4) if (lane, col) not in game.grid))
                elif len(game.grid) >= 5 and (game.upgrade_cost(hero) or 999) <= game.energy:
                    self.click("kart", hero)
            self.turn(draw=step % 12 == 0)
            if game.finished:
                break
        self.assertTrue(game.won)
        self.assertGreaterEqual(len(supers), 3)
        self.assertGreater(game.bosses_defeated, 0)
        self.assertEqual(self.app.data.defense_stats()["won"], won + 1)
        self.picture()
        self.assertTrue(panel.canvas.find_withtag("dugme"))          # "Yeni Oyun" düğmesi
        self.assertIsNone(panel._target_at(*self.spot("kare", 2, 2)))
        panel.canvas_button.invoke()
        self.halt()
        self.assertIsNot(panel.game, game)
        self.assertFalse(panel.canvas.find_withtag("dugme"))

    def test_the_city_falls(self):
        self.game.lives = 1
        self.villain(x=-.2)
        self.turn(.5)
        self.assertTrue(self.game.finished)
        self.assertFalse(self.game.won)
        self.assertFalse(self.panel.running)
        self.assertIn("şehre ulaştı", self.said())
        self.assertTrue(self.panel.canvas.find_withtag("dugme"))

    def test_every_effect_is_visible(self):
        """Her efekt başında, ortasında ve sonuna doğru çizilir ve ekranda gerçekten bir şey değiştirir."""
        from app.core.city_defense import HERO_ROLES
        at = {"lane": 2, "x": 4.0, "color": "#C8424F", "col": 2}
        effects = [{"kind": "kivilcim", "bonus": True}, {"kind": "sayi", "bonus": False, "text": "-12", "jitter": .1},
                   {"kind": "patlama", "big": True, "parts": [(1, 2, "#FFFFFF")]}, {"kind": "alan", "reach": 2.5},
                   {"kind": "sehir"}, {"kind": "dalga", "wave": 2, "sub": "Dalganın lideri: Joker"},
                   {"kind": "toplandi", "px": 300, "py": 300, "value": 25}]
        effects += [{"kind": kind} for kind in ("sifa", "duman", "toz", "halka", "guclendi")]
        effects += [{"kind": "super", "role": role, "seed": .5} for role in HERO_ROLES]
        plain = self.picture()
        for effect in effects:
            for part in (.1, .5, .9):
                with self.subTest(effect=effect["kind"], role=effect.get("role"), part=part):
                    self.panel.effects = [{**at, **effect, "dur": 1, "t0": self.game.time - part}]
                    self.assertTrue(differs(plain, self.picture()))

    def test_units_show_their_state(self):
        """Kahramanın ve kötünün her hâli (kalkan, süper güç, seviye, sersemleme, yavaşlama, atlama…) resimden anlaşılır."""
        game, now = self.game, self.game.time
        game.energy = 500
        hero, unit = game.place("batman", 2, 1), self.villain()
        hero.update(placed=-9, power=0)
        plain = self.picture()
        for name, state in (("güç", {"power": .5}), ("süper", {"power": 1}), ("kalkan", {"shield": 3}), ("vuruldu", {"hit": now}),
                            ("güçlendi", {"upgraded": now - .2}), ("seviye", {"level": 2}), ("saldırı", {"acted": now - .1}),
                            ("iniş", {"placed": now - .1}), ("can", {"hp": 1})):
            with self.subTest(hero=name), mock.patch.dict(hero, state):
                self.assertTrue(differs(plain, self.picture()))
        for name, state in (("sersem", {"stun": 1}), ("yavaş", {"slow": 1}), ("atlama", {"jump": (6, now - .2)}), ("lider", {"boss": True}),
                            ("vuruldu", {"hit": now}), ("çağırma", {"acted": now - .1}), ("can", {"hp": 1}), ("yardakçı", {"id": "yardakci"})):
            with self.subTest(villain=name), mock.patch.dict(unit, state):
                self.assertTrue(differs(plain, self.picture()))
        for shot in ({"team": "kahraman", "role": "nisanci"}, {"team": "kotu", "kind": "nisanci"}):
            with self.subTest(shot=shot["team"]):
                game.shots = [{"lane": 2, "x": 3.5, **shot}]
                self.assertTrue(differs(plain, self.picture()))
        game.shots = []
        self.villain(x=8.8)                      # geçitte bekleyen
        self.assertTrue(differs(plain, self.picture()))

    def test_the_mouse_explains_what_it_points_at(self):
        game, panel = self.game, self.panel
        game.energy = 500
        self.assertIn("NİŞANCI", self.point("kart", "iron-man"))
        self.assertIn("×2 şerit: 3", self.point("kart", "batman"))   # Joker 3. şeritten gelecek
        self.assertEqual(panel.canvas.cget("cursor"), "hand2")
        self.click("kart", "batman")
        self.assertEqual(panel.selected, "batman")
        self.assertIn("Batman seçili", (self.point("kare", 1, 3), setattr(game, "wave", 1), panel._info_line()[0])[2])
        self.assertEqual(panel.canvas.cget("cursor"), "hand2")
        self.click("kare", 1, 3)
        self.assertIn("süper güç %0", self.point("kare", 1, 3))
        self.assertIn("tıkla: güçlendir", self.point("kart", "batman"))
        unit = self.villain(lane=1, boss=True)
        self.assertIn("LİDER (BOSS)", self.point("kotu", unit))
        self.assertIn("Yardakçı", self.point("kotu", self.villain(lane=3, name="yardakci")))
        game.grid[(1, 3)]["power"] = 1
        self.assertIn("SÜPER GÜÇ HAZIR", self.point("kare", 1, 3))
        self.turn(.1)
        orb = game._add_orb(5.5, 4, 25, "gok", [])
        self.point("kure", orb)
        self.assertEqual((panel.hover, panel.canvas.cget("cursor")), (("kure", orb["id"]), "hand2"))
        panel._set_hover(None)
        self.assertEqual(panel.canvas.cget("cursor"), "")
        self.assertIsNone(panel._target_at(2, panel.layout["hand_top"] + 5))
        self.assertIsNone(panel._target_at(400, 5))

    def test_clicks_that_cannot_be_done_say_why(self):
        game, panel = self.game, self.panel
        self.click("kare", 0, 0)
        self.assertIn("Önce alttaki kadrodan", self.said())
        self.click("kotu", self.villain())
        self.assertIn("önlerine kahraman yerleştir", self.said())
        game.energy = 0
        self.click("kart", "batman")
        self.assertIn("Yetersiz enerji", self.said())
        self.click("kare", 0, 0)
        self.assertIn("Yetersiz enerji", self.said())
        panel._select(None)                      # sağ tık
        game.energy = 1000
        self.click("kart", "batman")
        self.click("kare", 0, 0)
        self.click("kare", 0, 0)
        self.assertIn("halka dolunca tıkla", self.said())
        self.click("kart", "iron-man")
        self.click("kare", 0, 0)
        self.assertIn("Bu kare dolu", self.said())
        with mock.patch.object(game, "energy", 0):
            self.click("kart", "batman")
        self.assertIn("güçlendirmek için", self.said())
        for _level in range(3):
            self.click("kart", "batman")
        self.assertIn("en yüksek seviyede", self.said())
        self.assertEqual(game.hero_unit("batman")["level"], 3)
        game.energy = 0
        self.click("kart", "iron-man")
        game.recharge["iron-man"] = 5
        self.assertIn("toparlanıyor", panel._hero_ready("iron-man")[1])
        panel.toggle_pause()
        self.click("kare", 3, 3)
        self.assertIn("Oyun duraklatıldı", self.said())
        panel.toggle_pause()
        self.halt()
        panel._undo()
        self.assertIn("Geri alındı: Batman", self.said())
        panel._undo()
        self.assertIn("Geri alınacak yerleştirme yok", self.said())

    def test_a_beaten_hero_needs_a_rest(self):
        game, panel = self.game, self.panel
        game.energy = 500
        hero, unit = game.place("batman", 2, 1), self.villain(x=2.3, name="yardakci")
        hero.update(hp=1, power=0)
        unit.update(hp=9999)
        for _step in range(60):
            self.turn(.1)
            if not game.hero_cell("batman"):
                break
        self.assertIn("yeniden yerleştirilebilir", self.said())
        self.assertGreater(game.recharge["batman"], 0)
        self.assertIn("toparlanıyor", panel._hero_ready("batman")[1])

    def test_the_info_line_suggests_the_next_move(self):
        game, panel = self.game, self.panel
        panel._set_hover(None)
        panel.message, game.wave, game.energy = None, 1, 500
        game.orbs.clear()
        self.assertIn("Kadrodan kahraman seç", panel._info_line()[0])
        game._add_orb(5.5, 4, 25, "gok", [])
        self.assertIn("Altın küreye tıkla", panel._info_line()[0])
        game.place("batman", 2, 1)["power"] = 1
        self.assertIn("Süper güç hazır", panel._info_line()[0])
        with mock.patch.object(game, "finished", True):
            self.assertEqual(panel._info_line()[0], "")

    def test_level_rules_and_leaving(self):
        panel, page = self.panel, self.app.pages["arcade"]
        panel._change_level("Zor")               # daha başlamadı: hemen değişir
        self.halt()
        self.assertEqual(panel.game.level, "zor")
        self.game = panel.game
        self.turn(2, draw=False)
        with mock.patch.object(self.app, "toast") as toast:
            panel._change_level("Kolay")
        self.assertIn("bir sonraki oyunda", toast.call_args.args[0])
        self.assertIs(panel.game, self.game)
        panel._toggle_rules()
        self.assertFalse(panel.running)
        panel._toggle_rules()
        self.assertTrue(panel.running)
        self.assertTrue(page.escape())           # Esc: seçim ekranına
        self.assertFalse(panel.running)
        page._switch_game("Savunma")
        self.assertFalse(panel.running)          # dönünce "DURAKLATILDI" yazar
        panel._change_level("Normal")

    def test_the_real_clock_runs_and_stops_when_hidden(self):
        panel = self.panel
        panel._start_loop()
        self.pump(lambda: panel.game.time > .3)
        self.assertTrue(panel.painted)           # oyun akarken kareler doğrudan pencereye basılır
        panel.winfo_viewable.return_value = False
        self.pump(lambda: not panel.running)
        self.assertIsNone(panel._frame_job)


class CardTests(HiddenAppTests):
    """Kahraman Kartları."""

    def setUp(self):
        super().setUp()
        self.page = self.open("arcade", game="cards")
        self.page.size_seg.set(next(label for label in self.sizes() if label.startswith("Kısa")))
        self.page.size_key = "kisa"
        self.page.new_game()

    @staticmethod
    def sizes():
        from app.ui.pages.arcade import SIZE_LABELS
        return SIZE_LABELS

    def test_a_whole_game(self):
        from app.core.card_game import STATS
        page, played = self.page, self.app.data.card_game_stats()["played"]
        for _turn in range(120):
            if page.state == "over":
                break
            if page.state == "choose":
                stats = page.game.stats[page.game.top_cards()[0]]
                page._choose(max(STATS, key=lambda stat: stats[stat][0]))
            else:
                self.assertTrue(buttons(page.card_area, "Sonraki el"))
                page._next_round()
        self.assertEqual(page.state, "over")
        self.assertEqual(self.app.data.card_game_stats()["played"], played + 1)
        self.assertTrue(any("el oynandı" in text for text in written(page.card_area)))
        page._next_round()                       # "Yeni oyun"
        self.assertEqual((page.state, page.game.round), ("choose", 0))

    def test_the_end_tells_everything(self):
        """El sınırında biten ve rekor kıran oyun: bütün satırlar yazılır, hiçbiri düğmenin altında kalmaz."""
        page, view = self.page, self.page.card_area
        page._choose("olay")
        game = page.game
        game.finished, game.winner, game.round = True, "player", game.max_rounds
        page.state, page.record = "over", True
        page._render()
        lines = page._messages()[3]
        self.assertIn(f"El sınırı ({game.max_rounds}) doldu.", lines)
        self.assertIn("YENİ REKOR: en az elde kazanılan oyun!", lines)
        text = next(item for item in view.find_withtag("el") if view.type(item) == "text" and view.itemcget(item, "text") == "\n".join(lines))
        button = next(item for item in buttons(view, "Yeni oyun") if "el" in view.gettags(item))
        self.assertLessEqual(view.bbox(text)[3], view.bbox(button)[1] + 4)

    def test_a_tie_waits_in_the_pot(self):
        page = self.page
        mine, rival = page.game.top_cards()
        with mock.patch.dict(page.game.stats[mine], olay=(50, "a")), mock.patch.dict(page.game.stats[rival], olay=(50, "b")), \
                mock.patch.object(page.game, "rivalry", return_value=False):
            page._choose("olay")
            self.assertTrue(any("yığında bekliyor" in text for text in written(page.card_area)))
            self.assertIn("YIĞIN · STACK  2", written(page.card_area))
        page._next_round()
        if page.state == "choose":
            page._choose("sohret")
        self.assertIn(len(page.game.pot), (0, 4))

    def test_cards_clash_and_the_rival_thinks(self):
        """Kartlar çarpışıp yerlerine döner; sıra rakipteyken kısa bir bekleyişten sonra o oynar."""
        page = self.page
        self.settings(animations="on")
        with mock.patch.object(page.card_area, "winfo_viewable", return_value=True):
            places, clash = [], page._clash

            def begin():                         # yerleri, ilk kare kartları oynatmadan önce ölçülür
                places.extend(page.card_area.coords(f"kart_{side}") for side in ("player", "computer"))
                clash()
            with mock.patch.object(page, "_clash", begin):
                page._choose("baglanti")
            self.pump(lambda: page.card_area.coords("kart_player") != places[0])
            self.wait(.7)
            for side, place in zip(("player", "computer"), places):
                for old, new in zip(place, page.card_area.coords(f"kart_{side}")):
                    self.assertAlmostEqual(old, new, delta=.6)
            page.state, page.game.turn = "reveal", "computer"
            rounds = page.game.round
            page._next_round()
            self.assertEqual(page.state, "thinking")
            self.assertIn("RAKİP DÜŞÜNÜYOR…", written(page.card_area))
            self.pump(lambda: page.state != "thinking")
            self.assertEqual(page.game.round, rounds + 1)

    def test_settings_wait_for_the_next_game(self):
        page, sizes = self.page, self.sizes()
        page.size_seg.set(next(label for label, key in sizes.items() if key == "uzun"))
        page._change_setting()
        self.assertEqual(sum(page.game.counts().values()), int(page.size_seg.get().split(" · ")[1]))
        page._choose("olay")
        game = page.game
        page.size_seg.set(next(label for label, key in sizes.items() if key == "kisa"))
        with mock.patch.object(self.app, "toast") as toast:
            page._change_setting()
        self.assertIn("bir sonraki oyunda", toast.call_args.args[0])
        self.assertIs(page.game, game)

    def test_escape_closes_the_manual_then_the_game(self):
        page = self.page
        page._toggle_rules()
        self.app.update()
        self.assertTrue(page.manual.winfo_ismapped())
        self.assertTrue(page.escape())
        self.app.update()
        self.assertFalse(page.manual.winfo_ismapped())
        self.assertTrue(page.escape())
        self.assertIsNone(page.current_game)
        self.assertFalse(page.escape())          # seçim ekranı: odaya dönülür


class WhoAmITests(HiddenAppTests):
    """Ben Kimim?"""

    def setUp(self):
        super().setUp()
        self.panel = self.open("arcade", game="whoami").whoami
        if self.panel.view == "rules":
            self.panel._toggle_rules()
        self.panel._change_level(next(label for label, key in self.panel.level_labels.items() if key == "kolay"))
        self.panel.new_game()
        self.app.update()

    def line(self, index):
        """Listedeki sorunun üstünde bir fare olayı."""
        text = self.panel.question_text
        text.see(f"{index + 1}.0")
        text.update_idletasks()
        x, y, w, h = text.bbox(f"{index + 1}.2")
        return mouse(x + w / 2, y + h / 2)

    def face(self, char_id):
        """Adayın portresinin üstünde bir fare olayı."""
        self.panel.settle()
        return mouse(*self.panel._cells[char_id][:2])

    def test_questions_with_the_mouse(self):
        panel, text = self.panel, self.panel.question_text
        panel._on_list_motion(self.line(1))
        self.assertEqual(str(text.tag_ranges("hover")[0]), "2.0")
        panel._on_list_click(self.line(1))
        self.assertEqual(panel.selected, panel.question_ids[1])
        self.assertTrue(text.tag_ranges("chosen"))
        everyone = len(panel.game.candidates)
        panel._on_list_double(self.line(0))
        self.assertLess(len(panel.game.candidates), everyone)
        self.assertEqual(panel.last["kind"], "soru")
        press(panel.log_canvas, "GERİ AL")
        self.assertEqual(len(panel.game.candidates), everyone)

    def test_candidates_with_the_mouse(self):
        panel, game = self.panel, self.panel.game
        card = game.deck.peek()
        wrong = next(char_id for char_id in sorted(game.candidates) if char_id != card)
        panel._on_canvas_motion(self.face(wrong))
        self.assertEqual((panel._hovered, panel.canvas.cget("cursor")), (wrong, "hand2"))
        self.assertTrue(any("olduğunu tahmin et" in text for text in written(panel.canvas)))
        panel._on_canvas_motion(mouse(1, 1))
        self.assertEqual((panel._hovered, panel.canvas.cget("cursor")), (None, ""))
        panel._on_canvas_click(self.face(wrong))
        self.assertNotIn(wrong, game.candidates)
        self.assertIn("YANLIŞ", written(panel.log_canvas))
        place = self.face(card)
        panel._on_canvas_click(place)
        self.assertEqual(panel.state, "reveal")
        self.assertIn("DOĞRU BİLDİN!", written(panel.canvas))
        self.assertIsNone(panel._candidate_at(place.x, place.y))
        panel.canvas_button.invoke()
        self.assertEqual((panel.state, game.card_number()), ("ask", 2))

    def test_smart_questions_solve_the_card(self):
        """Her kategoride soru listelenir; akıllı sorularla kart bulunur; soru kalmayınca tahmin istenir."""
        from app.ui.pages.who_am_i_panel import CATEGORY_LABELS
        panel, game = self.panel, self.panel.game
        for label in CATEGORY_LABELS:
            panel._change_category(label)
            self.assertTrue(panel.question_ids, label)
        card = game.deck.peek()
        with mock.patch.object(self.app, "toast") as toast:
            for _question in range(30):
                panel._smart()
                if panel.selected is None:
                    break
                panel._ask()
            self.assertIn("Soracak soru kalmadı", toast.call_args.args[0])
        self.assertIn("Bu kategoride adayları bölen soru kalmadı", panel.question_text.get("1.0", "end"))
        self.assertIn(card, game.candidates)
        self.assertLessEqual(len(panel.game.recent(5)), 5)
        panel.settle()

    def test_pass_give_up_and_the_end(self):
        panel, game = self.panel, self.panel.game
        first, played = game.deck.peek(), self.app.data.whoami_stats()["played"]
        press(panel.deck_canvas, f"Pas ({game.passes_left})")
        self.assertNotEqual(game.deck.peek(), first)
        self.assertEqual(game.deck.to_list()[-1], first)
        for number in range(game.total_cards):
            press(panel.deck_canvas, "Pes et")
            self.assertIn("PES ETTİN", written(panel.canvas))
            panel._pass()                        # kart açıkken bir şey yapmaz
            panel._smart()
            panel._ask("x")
            panel._guess(first)
            panel.canvas_button.invoke()
        self.assertEqual(panel.state, "over")
        self.assertIn("OYUN BİTTİ", written(panel.canvas))
        self.assertEqual(self.app.data.whoami_stats()["played"], played + 1)
        panel.canvas_button.invoke()
        self.assertEqual((panel.state, panel.game.score), ("ask", 0))
        self.assertIsNot(panel.game, game)

    def test_level_waits_for_the_next_game(self):
        panel = self.panel
        panel._smart()
        panel._ask()
        game, label = panel.game, next(label for label, key in panel.level_labels.items() if key == "zor")
        with mock.patch.object(self.app, "toast") as toast:
            panel._change_level(label)
        self.assertIn("bir sonraki oyunda", toast.call_args.args[0])
        self.assertIs(panel.game, game)
        panel.new_game()
        self.assertEqual(panel.game.level, "zor")

    def test_portraits_replace_the_initials(self):
        """Portresi daha okunmamış adayların yerinde baş harfleri durur; portreler gelince yerlerine geçer."""
        from app.ui import warmup
        panel = self.panel
        panel.portraits = warmup.Portraits(self.app.data)
        panel._canvas_photos.clear()
        with mock.patch.object(panel, "_arrive"), mock.patch("app.core.images.face_loaded", return_value=False):
            panel._redraw()
        waiting = [item for item in panel.canvas.find_all() if any(tag.startswith("ph:") for tag in panel.canvas.gettags(item))]
        panel._arrive()
        self.pump(lambda: not panel.portraits.waiting)
        self.pump(lambda: not [item for item in panel.canvas.find_all()
                               if any(tag.startswith("ph:") for tag in panel.canvas.gettags(item))])
        self.assertTrue(waiting)


class IntroTests(HiddenAppTests):
    """Karakterin giriş animasyonu."""

    def intro(self, character="batman", duration=.8, **changes):
        from app.ui.intro import CharacterIntro
        self.page, self.done = mock.Mock(), mock.Mock()
        character = {**self.app.data.get_character(character), **changes}
        return CharacterIntro(self.app, self.app.data, character, duration, self.page, self.done)

    def test_every_scene_plays_once(self):
        for character, word in (("batman", "DC!"), ("spider-man", "MARVEL!")):
            intro = self.intro(character)
            self.assertEqual(self.app.playing, 1)
            words = []
            with mock.patch.object(intro, "_setup_stats", side_effect=intro._setup_stats) as stats, \
                    mock.patch.object(intro, "destroy", side_effect=lambda: (words.extend(written(intro)), type(intro).destroy(intro))):
                scenes = [scene for scene in intro.pending]
                scenes[7].setup = stats
                intro.start()
                self.pump(lambda: self.done.called)
            stats.assert_called_once()
            self.page.assert_called_once()
            self.done.assert_called_once()
            self.assertIn(word, words)
            self.assertIn(self.app.data.get_character(character)["name"].upper(), words)
            self.assertEqual(self.app.playing, 0)

    def test_a_character_with_empty_fields(self):
        intro = self.intro(real_name="", first_appearance=None, universe="Diğer", team=None, description="", powers=None)
        intro.start()
        self.pump(lambda: self.done.called)
        self.page.assert_called_once()

    def test_a_click_skips_it(self):
        intro = self.intro(duration=5)
        intro.start()
        self.wait(.1)
        intro.skip()
        intro.skip()                             # ikinci tıklama bir şey bozmaz
        self.page.assert_called_once()
        self.pump(lambda: self.done.called, 2)
        self.done.assert_called_once()
        self.assertFalse(intro.winfo_exists())

    def test_a_broken_picture_does_not_stop_the_page(self):
        with mock.patch("app.ui.intro.CharacterIntro._portrait", side_effect=OSError), mock.patch("app.ui.intro.log"):
            intro = self.intro()
            intro.start()
            self.pump(lambda: self.done.called)
        self.page.assert_called_once()


if __name__ == "__main__":
    unittest.main()
