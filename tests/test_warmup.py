"""
Boş zaman işlerinin testleri (warmup.py): durgun anların kuyruğu, ekrandakinin arkasında kurulan bölümler, oyunların ve dosya
görünümünün önceden hazırlanması, portreler; hazırlık sürerken boyut, ölçek ya da veri değişirse ne olduğu ve kapanış.
"""

import time
import tkinter as tk
import unittest
from concurrent.futures import Future
from unittest import mock

from hidden_app import HiddenAppTests   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
import customtkinter as ctk  # noqa: E402

from app import config  # noqa: E402
from app.core import images  # noqa: E402
from app.ui import animation, warmup  # noqa: E402


class CalmAppTests(HiddenAppTests):
    """Kamera uçuşu ve giriş animasyonları kapalıdır: istenen bölüm hemen açılır."""

    def setUp(self):
        super().setUp()
        self.app.data.user["settings"].update(animations="off", character_intro="off", ui_scale=1.0)
        self.app.last_input = 0.0


class QuietTests(CalmAppTests):

    def test_jobs_run_one_by_one(self):
        """[QUEUE] İşler sırayla yapılır; aralarında arayüz kendi işine döner."""
        times = {}
        for name in "abc":
            warmup.when_quiet(self.app, lambda n=name: times.update({n: time.perf_counter()}))
        self.pump(lambda: len(times) == 3)
        self.assertEqual(list(times), ["a", "b", "c"])
        self.assertGreater(times["b"] - times["a"], .05)
        self.assertGreater(times["c"] - times["b"], .05)

    def test_a_failing_job_does_not_stop_the_others(self):
        done = []
        warmup.when_quiet(self.app, lambda: 1 / 0)
        warmup.when_quiet(self.app, lambda: done.append(True))
        self.pump(lambda: done)
        self.assertIsInstance(self.errors.pop(), ZeroDivisionError)

    def test_job_waits_for_its_preparation(self):
        done, preparation = [], Future()
        warmup.when_quiet(self.app, lambda: done.append(True), preparation)
        self.wait(.3)
        self.assertEqual(done, [])
        preparation.set_result(None)
        self.pump(lambda: done)

    def test_user_and_animations_come_first(self):
        self.pump(lambda: warmup.quiet(self.app))
        warmup.touched(self.app)                                         # Fare oynadı
        self.assertFalse(warmup.quiet(self.app))
        self.app.last_input = 0.0
        self.assertTrue(warmup.quiet(self.app))
        tween = animation.tween(self.app, .2, lambda _t: None)
        self.assertFalse(warmup.quiet(self.app))
        tween.cancel()
        for name in ("_flight", "intro", "playing", "finder", "chore"):
            with mock.patch.object(self.app, name, 1, create=True):
                self.assertFalse(warmup.quiet(self.app))

    def test_failed_preparation_is_harmless(self):
        warmup.background(lambda: 1 / 0).result(5)


class BehindTests(CalmAppTests):
    def setUp(self):
        super().setUp()
        self.app.show_page("dashboard")
        self.app.update()

    def test_page_is_drawn_unseen(self):
        app = self.app
        page = app.page("arcade")
        with warmup.behind(app, page):
            self.assertTrue(warmup.building(app))
            self.assertEqual(config.COLORS["text"], config.PALETTES["atari"]["text"])
            page.on_show()
        self.assertFalse(warmup.building(app))
        self.assertEqual(config.COLORS, config.PALETTES["kagit"])        # Ekrandaki bölümün renkleri geri geldi
        self.assertFalse(page.winfo_ismapped())
        self.assertEqual(app.current_key, "dashboard")
        self.assertEqual((page.menu_view.w, page.menu_view.h), (app.page_container.winfo_width(), app.page_container.winfo_height()))
        with mock.patch.object(page.menu_view, "draw", wraps=page.menu_view.draw) as draw:
            app.show_page("arcade")                                      # Yalnızca öne gelir
            app.update()
            self.assertEqual(draw.call_count, 0)
            self.assertTrue(page.menu_view.winfo_ismapped())

    def test_keyboard_stays_with_the_visible_section(self):
        app = self.app
        app.focus_set()
        app.update()
        for key in ("comicverse", "events", "library", "history"):
            page = app.page(key)
            with warmup.behind(app, page):
                page.on_show()
            self.assertIs(app.focus_lastfor(), app, key)
        app.show_page("comicverse")
        app.update()
        self.assertIs(app.focus_lastfor(), app.pages["comicverse"].list_view)
        app.show_page("settings")                                        # Tuşlar artık görünmeyen sayfaya gitmez
        self.assertIs(app.focus_lastfor(), app)

    def test_doom_page_keeps_its_own_look(self):
        app = self.app
        page = app.page("doom")
        self.assertTrue(images.SQUARE)
        with warmup.behind(app, page):
            self.assertFalse(images.SQUARE)
            page.on_show()
        self.assertTrue(images.SQUARE)
        self.assertEqual((app.theme["name"], len(app.theme_stack)), ("default", 0))     # Tema ancak bölüme girilince değişir

    def test_everything_is_restored_after_an_error(self):
        with self.assertRaises(ZeroDivisionError), warmup.behind(self.app, self.app.page("data_structures")):
            1 / 0
        self.assertFalse(warmup.building(self.app))
        self.assertEqual(config.COLORS, config.PALETTES["kagit"])
        self.app.show_page("data_structures")
        self.app.update()

    def test_second_view_is_prepared_beneath_the_first(self):
        self.app.show_page("arcade")
        self.app.update()
        page = self.app.pages["arcade"]
        with page.beneath(page.card_area):
            self.assertTrue(page.card_area.winfo_manager())
        self.assertFalse(page.card_area.winfo_manager())
        self.assertEqual((page.card_area.w, page.card_area.h), page._size())
        self.assertTrue(page.menu_view.winfo_ismapped())


class BackstageTests(CalmAppTests):
    """Kulis: odaya bakılırken bölümlerin hazırlanması. Testler çabuk bitsin diye yalnızca birkaç bölüm hazırlatılır."""

    def setUp(self):
        super().setUp()
        self.app.show_page("room")
        self.addCleanup(self.stop)

    def stop(self):
        backstage, self.app.backstage = self.app.backstage, None
        if backstage and backstage._job:
            self.app.after_cancel(backstage._job)

    def start(self, *sections, wait=True):
        patch = mock.patch.object(warmup.Backstage, "ORDER", sections)
        patch.start()
        self.addCleanup(patch.stop)
        self.app.rebuild_pages("room")
        backstage = self.app.backstage = warmup.Backstage(self.app)
        backstage.restart()
        if wait:
            self.finish()
        return backstage

    def finish(self):
        """Kulisin işleri ve ardından gelen durgun an işleri bitene kadar bekler."""
        def ready():
            self.app.last_input = 0.0
            return self.app.backstage.finished and not len(self.app.__dict__.get("quiet_line", ()))
        self.pump(ready, 40)

    def test_sections_wait_behind_the_room(self):
        app = self.app
        self.start("events", "settings", "doom")
        self.assertEqual((app.current_key, images.SQUARE, app.theme["name"], len(app.theme_stack)), ("room", True, "default", 0))
        self.assertEqual(config.COLORS["text"], config.PALETTES["kagit"]["text"])
        self.assertEqual([key for key, page in app.pages.items() if page.winfo_ismapped()], ["room"])
        view = app.pages["events"].list_view
        with mock.patch.object(view, "draw", wraps=view.draw) as draw:
            app.show_page("events")
            app.update()
            self.assertEqual(draw.call_count, 0)
        self.assertTrue(view.winfo_ismapped())
        app.open_doom(intro=False)
        self.assertEqual((app.theme["name"], images.SQUARE), ("doom", False))
        app.show_page("room")
        self.assertEqual((app.theme["name"], images.SQUARE), ("default", True))

    def test_section_the_user_wants_comes_first(self):
        order, build = [], warmup.Backstage._build
        with mock.patch.object(warmup.Backstage, "_build", lambda backstage, key: (order.append(key), build(backstage, key))):
            self.start("events", "history", "settings", wait=False).hurry("settings")
            self.finish()
        self.assertEqual(order[0], "settings")
        self.assertEqual(sorted(order), ["events", "history", "settings"])

    def test_new_window_size(self):
        app, backstage = self.app, self.start("settings")
        width, height = backstage.size
        backstage._resized(mock.Mock(width=width, height=height))        # Tk aynı boy için de haber verir
        self.assertTrue(backstage.finished)
        self.addCleanup(app.geometry, "1440x880+-30000+-30000")
        app.geometry("1300x800+-30000+-30000")
        self.pump(lambda: not backstage.finished)
        self.finish()
        view = app.pages["settings"].view
        self.assertEqual((view.w, view.h), (1300, 800))
        self.assertFalse(app.pages["settings"].winfo_ismapped())

    def test_scale_changes_while_preparing(self):
        app, backstage = self.app, self.start("events", "settings", "doom", wait=False)
        self.addCleanup(app.apply_ui_scale, 1.0)
        self.pump(lambda: "events" in backstage.built, 20)
        app.apply_ui_scale(1.1)
        self.finish()
        self.assertEqual(app.pages["events"].list_view.s, 1.1)
        self.assertEqual(sorted(app.pages), ["doom", "events", "room", "settings"])
        app.show_page("events")
        app.update()

    def test_data_is_reloaded_while_preparing(self):
        app, backstage = self.app, self.start("events", "settings", wait=False)
        self.pump(lambda: "events" in backstage.built, 20)
        old = app.data
        app.reload_data("room")
        self.assertIsNot(app.data, old)
        app.data.user["settings"].update(animations="off", character_intro="off")
        self.finish()
        self.assertTrue(all(page.data is app.data for page in app.pages.values()))

    def test_doom_is_opened_while_preparing(self):
        app, backstage = self.app, self.start("events", "settings", wait=False)
        self.pump(lambda: "events" in backstage.built, 20)
        app.open_doom(intro=False)
        self.assertEqual(app.theme["name"], "doom")
        app.last_input = 0.0
        self.wait(.4)
        self.assertNotIn("settings", app.pages)                          # Gizli sayfa açıkken hazırlık bekler
        app.show_page("room")
        self.finish()
        self.assertIn("settings", app.pages)

    def games(self, played):
        """Oyun Salonu, kullanıcı o sırada kâğıt renkli bir bölümdeyken hazırlanır."""
        for name in ("whoami", "defense"):
            self.app.data.user["games"][name]["played"] = played
        self.start("arcade", wait=False)
        self.app.show_page("dashboard")
        self.finish()
        page = self.app.pages["arcade"]
        self.assertEqual((sorted(page.panels), page.current_game), (["defense", "whoami"], None))
        for key in ("cards", "whoami", "defense"):
            self.assertEqual((page._view(key).w, page._view(key).h), page._size(), key)
        self.assertEqual((page.defense.game.time, page.defense._frame_job), (0, None))
        return page

    def test_games_are_ready_but_do_not_run(self):
        page = self.games(played=3)
        canvas, defense = page.whoami.canvas, page.defense
        tones = {canvas.itemcget(item, "fill") for item in canvas.find_all() if canvas.type(item) == "text"}
        self.assertIn(config.PALETTES["atari"]["text"], tones)
        self.assertNotIn(config.PALETTES["kagit"]["text"], tones)
        self.app.show_page("arcade", game="defense")
        self.pump(lambda: defense.game.time > 0)                         # Saat, oyuncu gelince işler
        page.open_menu()
        self.assertFalse(defense.running)

    def test_first_time_player_sees_the_rules(self):
        page = self.games(played=0)
        defense = page.defense
        self.assertEqual((defense.view, page.whoami.view, defense.running), ("rules", "rules", False))
        self.app.show_page("arcade", game="defense")
        self.wait(.1)
        self.assertEqual(defense.game.time, 0)                           # Kurallar okunurken oyun durur
        defense._toggle_rules()
        self.pump(lambda: defense.game.time > 0)
        page.open_menu()

    def test_case_view_is_ready(self):
        app, data = self.app, self.app.data
        case = data.create_case("zincir", "kolay")
        self.start("investigation")
        page = app.pages["investigation"]
        self.assertEqual((page.case_view.w, page.case_view.h), page._size())
        self.assertFalse(page.case_view.winfo_manager())
        app.show_page("investigation")
        with mock.patch.object(page.case_view, "draw", wraps=page.case_view.draw) as draw, \
                mock.patch.object(page.list_view, "draw", wraps=page.list_view.draw) as listing:
            page.select(case["id"])
            app.update()
            self.assertEqual(draw.call_count, 0)
            self.assertTrue(page.escape())
            app.update()
            self.assertEqual(listing.call_count, 0)                      # Veri değişmedi: liste olduğu gibi duruyor
        self.assertTrue(page.list_view.winfo_ismapped())

    def test_every_section_prepares_without_errors(self):
        """Bütün bölümlerin provası ve ikinci görünümlerinin hazırlığı (rehearse, encore) hatasız biter."""
        failures = []
        with mock.patch.object(warmup.log, "warning", lambda *args, **_options: failures.append(args)):
            backstage = self.start(*warmup.Backstage.ORDER)
            self.assertEqual(backstage.built, set(warmup.Backstage.ORDER))
        self.assertEqual(failures, [])
        self.assertEqual([key for key, page in self.app.pages.items() if page.winfo_ismapped()], ["room"])


class PortraitTests(HiddenAppTests):
    def test_ordered_and_delivered(self):
        images.clear_cache()
        portraits = warmup.Portraits(self.app.data)
        self.assertIsNone(portraits.get("batman", 48, "#FFFFFF", 2))     # Yüzü daha açılmadı: sipariş edildi
        self.assertIsNone(portraits.get("olmayan-biri", 48))
        ready = []
        self.pump(lambda: ready.extend(portraits.arrived()) or len(ready) == 2)
        self.assertEqual(portraits.get("batman", 48, "#FFFFFF", 2).size, (48, 48))
        self.assertIsNone(portraits.get("olmayan-biri", 48))             # Yer tutucu kalır, yeniden denenmez
        self.assertEqual(portraits.waiting, {})
        self.assertIsNotNone(portraits.get("batman", 30))                # Yüz artık bellekte: beklemeden yapılır
        images.forget_character("batman")                                # Kullanıcı portreyi değiştirdi
        self.assertIsNone(portraits.get("batman", 48, "#FFFFFF", 2))
        self.pump(portraits.arrived)


class ClosingTests(CalmAppTests):
    def test_last_words_are_saved_when_the_page_goes(self):
        app = self.app
        case = app.data.create_investigation({"title": "Son sözler"})
        app.show_page("investigation", investigation_id=case["id"])
        page = app.pages["investigation"]
        page.conclusion_box.insert("1.0", "Suçlu uşaktı")
        page._schedule_autosave()
        app.rebuild_pages("room")                                        # Kaydetme süresi dolmadan sayfa silindi
        self.assertEqual(app.data.get_investigation(case["id"])["conclusion"], "Suçlu uşaktı")

    def test_whole_tree_leaves_nothing_behind(self):
        app = self.app
        frame = tk.Frame(app)
        inner = ctk.CTkFrame(frame)
        inner.pack()
        parts = [ctk.CTkButton(inner, text="Düğme", command=lambda: None), ctk.CTkLabel(inner, text="Yazı"), tk.Canvas(inner)]
        for part in parts:
            part.pack()
        app.update_idletasks()
        paths = [str(part) for part in [frame, inner, *parts]]
        known = ctk.ScalingTracker.window_widgets_dict[app]
        count = len(known)
        frame.destroy()
        self.assertNotIn(frame, app.children.values())
        self.assertEqual((inner.children, frame.children), ({}, {}))
        self.assertFalse(any(int(app.tk.call("winfo", "exists", path)) for path in paths))
        self.assertLess(len(known), count)                               # CustomTkinter'in ölçek listesinden de çıktılar


if __name__ == "__main__":
    unittest.main()
