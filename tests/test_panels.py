"""
Kara tahta (Veri Yapıları) ve kumanda paneli (Ayarlar) testleri: gösterimler doğru sonucu yazıyor mu, animasyon sürerken başka bir şeye
geçilince iz kalıyor mu, ayarlar kaydediliyor mu, yedek alınıp geri yüklenebiliyor mu?
"""

import os
import unittest
from unittest import mock

from testenv import TEMP_DIR   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from hidden_app import HiddenAppTests, areas, buttons, press, tap  # noqa: E402
from app import config  # noqa: E402
from app.core import backup  # noqa: E402
from app.ui.widgets import ui_scale  # noqa: E402


# =====================================================================
# KARA TAHTA
# =====================================================================
class BlackboardTests(HiddenAppTests):
    def setUp(self):
        super().setUp()
        self.page = page = self.open("data_structures")
        self.view, self.data = page.view, self.app.data
        page.sandbox_stack.clear()
        page.sandbox_queue.clear()
        page.logs = {"Stack": "", "Queue": ""}
        self.data.clear_research_queue()
        page.open(None)

    def shown(self):
        """Pencere görünürmüş gibi: animasyonlar oynar."""
        self.settings(animations="on")
        return mock.patch.object(self.view, "winfo_viewable", return_value=True)

    def test_topics(self):
        page = self.page
        for name in ("Graph", "Dictionary", "Stack", "Queue"):
            areas(self.view, name)[0]["command"]()                       # Genel tahtadaki çizim
            self.assertEqual(page.topic, name)
            self.assertTrue(page.escape())
        self.assertIsNone(page.topic)
        self.assertFalse(page.escape())                                  # Sonraki Esc odaya döner
        page.on_show(tab="Stack")
        areas(self.view, "Queue")[0]["command"]()                        # Bir konudan ötekine
        self.assertEqual(page.topic, "Queue")

    def test_lecture_notes_have_pages(self):
        page = self.page
        page.open("Queue")
        areas(self.view, 1)[0]["command"]()
        self.assertEqual(page.note_page, 1)
        areas(self.view, -1)[0]["command"]()
        self.assertEqual((page.note_page, areas(self.view, -1)), (0, []))

    def test_bfs_step_by_step(self):
        page = self.page
        page.character_menu.set("Thor")
        page.open("Graph")
        self.assertEqual((page.bfs_start, page.step), ("thor", 0))
        for _step in range(2):
            press(self.view, "Bir adım")
        (first, new, waiting), graph = page.steps[0], self.data.graph
        self.assertEqual((page.step, first, set(new)), (2, "thor", {other for other, _edge in graph.neighbors("thor")}))
        self.assertEqual(waiting, new)
        self.assertEqual({node: level for node, level in page.levels.items()}, dict(graph.bfs_order("thor")))
        press(self.view, "Baştan")
        self.assertEqual(page.step, 0)
        page.character_menu.set("Batman")
        page._menu_changed("Batman")
        self.assertEqual(page.bfs_start, "batman")
        press(self.view, "Oynat")                                        # Animasyonlar kapalı: doğrudan sonuç
        self.assertEqual((page.step, page._advance()), (len(page.steps), False))

    def test_bfs_plays_by_itself_and_stops(self):
        page = self.page
        page.open("Graph")
        self.settings(animations="on")
        after = page.after
        with mock.patch.object(page, "after", side_effect=lambda _ms, work: after(60, work)):
            press(self.view, "Oynat")
            self.assertEqual(page.step, 1)
            self.pump(lambda: page.step >= 4)
            press(self.view, "Bir adım")                                 # Elle ilerletince oynatma durur
            step = page.step
            self.wait(.1)
            self.assertEqual((page.step, page._play_job), (step, None))
            press(self.view, "Oynat")
            page.open("Stack")                                           # Konu değişti: arkada yürümesin
            self.assertIsNone(page._play_job)
            page.open("Graph")
            press(self.view, "Oynat")
            self.app.show_page("dashboard")
            self.assertIsNone(page._play_job)

    def test_bfs_starts_again_at_the_end(self):
        page = self.page
        page.open("Graph")
        page.step = len(page.steps)
        self.settings(animations="on")
        press(self.view, "Oynat")
        self.assertEqual(page.step, 1)
        page._stop()

    def test_dictionary_lookup(self):
        page = self.page
        page.open("Dictionary")
        for button, text, key in (("get(id)", "joker", "joker"), ("get_by_name(isim)", "harley quinn", "harley-quinn"), ("get(id)", "", "batman")):
            page.entry.delete(0, "end")
            page.entry.insert(0, text)
            press(self.view, button)
            self.assertEqual(page.lookup["record"], self.data.get_character(key))
        page.entry.insert(0, "olmayan-biri")
        page._enter()                                                    # Enter: get(id)
        self.assertEqual((page.lookup["record"], page.lookup["key"]), (None, "olmayan-biri"))
        page._dict_lookup("name")
        self.assertEqual((page.lookup["record"], page.lookup["key"]), (None, ""))

    def test_last_in_first_out(self):
        page = self.page
        page.open("Stack")
        press(self.view, "pop")
        self.assertEqual(page.logs["Stack"], "pop(): yığın boş")
        for name in ("Thor", "Hulk"):
            page.entry.insert(0, name)
            page._enter()
        press(self.view, "push")                                         # Boş kutu: kendisi bir ad verir
        self.assertEqual(page.sandbox_stack.size(), 3)
        press(self.view, "pop")
        press(self.view, "peek")
        self.assertIn("Hulk", page.logs["Stack"])
        press(self.view, "pop")
        self.assertEqual((page.sandbox_stack.peek(), page.logs["Stack"]), ("Thor", "pop() → 'Hulk' (son giren)"))
        press(self.view, "sil")
        press(self.view, "peek")
        self.assertEqual(page.logs["Stack"], "peek() → None")

    def test_tall_stack_and_long_queue(self):
        """Tahtaya sığmayan yığının altta kalanları ve kuyruğun sonu sayıyla yazılır; üstteki / öndeki hep görünür."""
        from app.ui.pages import data_structures_page
        page = self.page
        for topic, box, add, rest in (("Stack", page.sandbox_stack, "push", "altta"), ("Queue", page.sandbox_queue, "enqueue", "+")):
            with self.subTest(topic=topic):
                page.open(topic)
                for number in range(1, 40):
                    (box.push if topic == "Stack" else box.enqueue)(f"Deneme {number}")
                chalk = data_structures_page.Chalk
                with mock.patch.object(chalk, "text", autospec=True, side_effect=chalk.text) as text:
                    press(self.view, add, -1)
                words = [str(call.args[3]) for call in text.call_args_list]
                self.assertTrue(any(word.startswith(rest) for word in words), words)
                self.assertIn("Karakter" if topic == "Stack" else "Deneme 1", " ".join(words))

    def test_first_in_first_out(self):
        page = self.page
        page.open("Queue")
        press(self.view, "dequeue")
        self.assertEqual(page.logs["Queue"], "dequeue(): kuyruk boş")
        for name in ("Thor", "Hulk"):
            page.entry.insert(0, name)
            page._enter()
        press(self.view, "peek")
        self.assertIn("Thor", page.logs["Queue"])
        press(self.view, "dequeue")
        self.assertEqual((page.sandbox_queue.to_list(), "Thor" in page.logs["Queue"]), (["Hulk"], True))

    def test_real_queue(self):
        page, data = self.page, self.data
        page.open("Queue")
        with mock.patch.object(self.app, "toast") as toast:
            press(self.view, "dequeue, dosyasını aç")
            for name in ("Thor", "Hulk", "Thor"):
                page.character_menu.set(name)
                page._real_enqueue()
        self.assertEqual([call.args[0] for call in toast.call_args_list],
                         ["Araştırma sırası boş", "Thor sıranın sonuna eklendi", "Hulk sıranın sonuna eklendi", "Bu karakter zaten sırada"])
        press(self.view, "dequeue, dosyasını aç")
        investigation = data.get_investigation(self.app.pages["investigation"].current_id)
        self.assertEqual((self.app.current_key, investigation["subject_id"]), ("investigation", "thor"))
        self.app.show_page("data_structures")
        press(self.view, "boşalt")
        self.assertTrue(data.research_queue.is_empty())

    def test_falling_box_leaves_nothing_behind(self):
        """push'tan hemen sonra konu değişirse kutu öbür konunun üstüne düşmez."""
        page, view = self.page, self.view
        with self.shown():
            for topic, button, tag in (("Stack", "push", "yigin"), ("Queue", "enqueue", "deneme")):
                page.open(topic)
                press(view, button, -1)
                falling = page._falling
                self.assertTrue(falling.running)
                page.open("Dictionary")
                self.assertEqual((falling.running, page._falling, view.find_withtag(tag)), (False, None, ()))
                self.wait(.05)
                self.assertEqual(view.find_withtag(tag), ())
            page.open("Stack")
            for _push in range(3):
                press(view, "push")                                      # Art arda: önceki kutu yerine oturur
            falling = page._falling
            press(view, "pop")
            self.assertFalse(falling.running)
            press(view, "push")
            self.pump(lambda: not page._falling.running)
        self.assertEqual(len(view.find_withtag("yigin")), 1)


# =====================================================================
# KUMANDA PANELİ
# =====================================================================
class SettingsPageTests(HiddenAppTests):
    def setUp(self):
        super().setUp()
        for key, value in config.SETTINGS_DEFAULTS.items():
            self.app.data.set_setting(key, value)
        self.app.data.clear_collection()
        self.app.data.clear_reading_history()
        self.page = self.open("settings")
        self.page.rebuild()
        self.view, self.data = self.page.view, self.app.data

    def answering(self, *answers):
        return mock.patch("app.ui.pages.settings.messagebox.askyesno", side_effect=answers)

    def test_knobs_and_levers(self):
        view, data, choices = self.view, self.data, config.SETTING_CHOICES
        for key in ("start_page", "character_intro"):
            values = choices[key]
            data.set_setting(key, values[0])
            self.page.rebuild()
            for value in [*values[1:], values[0]]:                       # Her tıklamada sıradaki; sonuncudan sonra yine ilki
                tap(view, f"dugme_{key}")
                self.assertEqual(data.setting(key), value)
        for key in ("reader_fit", "animations"):
            first, second = choices[key]
            data.set_setting(key, first)
            self.page.rebuild()
            with mock.patch.object(view, "winfo_viewable", return_value=False):
                for value in (second, first):
                    tap(view, f"kol_{key}")
                    self.assertEqual(data.setting(key), value)
        self.assertEqual(self.app.data.setting("animations"), "on")

    def test_label_is_a_button_too(self):
        text = next(item for item in self.view.find_all() if self.view.type(item) == "text" and self.view.itemcget(item, "text") == "Kısa")
        tap(self.view, text)
        self.assertEqual(self.data.setting("character_intro"), list(config.INTRO_CHOICES)[1])

    def test_knob_turns_before_it_saves(self):
        page, view = self.page, self.view
        self.settings(animations="on")
        with mock.patch.object(view, "winfo_viewable", return_value=True):
            for name, tag in (("character_intro", "dugme_character_intro"), ("reader_fit", "kol_reader_fit")):
                before = self.data.setting(name)
                tap(view, tag)
                turning = page.tween
                self.assertEqual((self.data.setting(name), turning.running), (before, True))
                tap(view, tag)                                           # Dönerken ikinci tıklama sayılmaz
                tap(view, "kol_animations")
                self.assertIs(page.tween, turning)
                self.pump(lambda: page.tween is None)
                self.assertNotEqual(self.data.setting(name), before)
        self.assertEqual(self.data.setting("animations"), "on")

    def test_scale(self):
        for value in (1.1, 1.0):
            old = self.app.pages["settings"]
            old._scale_turned(value)
            self.pump(lambda: self.app.pages["settings"] is not old)
            self.assertEqual((self.data.setting("ui_scale"), ui_scale(self.app)), (value, value))
            self.assertEqual(self.app.current_key, "settings")
        page = self.app.pages["settings"]
        page._scale_turned(1.0)                                          # Zaten bu boyda: sayfalar baştan kurulmaz
        self.wait(.08)
        self.assertIs(self.app.pages["settings"], page)

    def test_cleaning_asks_first(self):
        page, data = self.page, self.data
        data.set_reading_status("civil-war-1", "okunuyor")
        data.toggle_favorite_character("batman")
        with self.answering(False, False):
            page._clear_history()
            page._clear_collection()
        self.assertTrue(data.reading_record("civil-war-1") and data.is_favorite_character("batman"))
        with self.answering(True, True):
            page._clear_history()
            page._clear_collection()
        self.assertFalse(data.reading_record("civil-war-1") or data.is_favorite_character("batman"))

    def test_backup_and_restore(self):
        path = os.path.join(TEMP_DIR, "yedek.zip")
        self.data.toggle_favorite_character("batman")
        with mock.patch("tkinter.filedialog.asksaveasfilename", return_value=path), mock.patch("tkinter.messagebox.showinfo") as info:
            self.page._create_backup()
            self.finish_chore()
        self.assertIn(path, info.call_args.args[1])
        self.data.toggle_favorite_character("batman")
        for answer in (False, True):
            with mock.patch("tkinter.filedialog.askopenfilename", return_value=path), self.answering(answer), \
                    mock.patch("tkinter.messagebox.showinfo"):
                self.app.pages["settings"]._restore(None)
                self.pump(lambda: self.app.chore is None)
                self.finish_chore()
            self.assertEqual(self.app.data.is_favorite_character("batman"), answer)
        self.assertIsNot(self.app.pages["settings"], self.page)          # Bütün sayfalar yeni verilerle kuruldu
        self.assertTrue(areas(self.app.pages["settings"].view, os.path.join(config.BACKUP_DIR, os.listdir(config.BACKUP_DIR)[0])))

    def test_reset(self):
        self.data.toggle_favorite_character("batman")
        with self.answering(True, False):                                # İkinci onayda vazgeçti
            self.page._reset_all()
        self.assertIsNone(self.app.chore)
        with self.answering(True, True), mock.patch("tkinter.messagebox.showinfo") as info:
            self.page._reset_all()
            self.finish_chore()
        self.assertIn("silindi", info.call_args.args[1])
        self.assertFalse(self.app.data.is_favorite_character("batman"))

    def test_half_done_work_is_told(self):
        """Dosyaların bir kısmı silinemez ya da yerine konamazsa nedeni yazar; ekrandaki veriler diskten yeniden okunur."""
        path = os.path.join(TEMP_DIR, "yarim.zip")
        self.data.toggle_favorite_character("batman")
        backup.create_backup(path)
        for name, problem, start, title, kept in (
                ("rmtree", "dosya kullanımda", lambda page: page._reset_all(), "Sıfırlama tamamlanamadı", True),
                ("move", "disk dolu", lambda page: page._restore(path), "Geri yüklenemedi", False)):
            with self.subTest(name), self.answering(True, True), mock.patch("tkinter.messagebox.showerror") as error, \
                    mock.patch(f"app.core.backup.shutil.{name}", side_effect=OSError(problem)):
                before = self.app.data
                start(self.app.pages["settings"])
                self.pump(lambda: error.called)
                self.finish_chore()
                self.assertEqual(error.call_args.args[0], title)
                self.assertIn(problem, error.call_args.args[1])
                self.assertIsNot(self.app.data, before)
                self.assertEqual(self.app.data.is_favorite_character("batman"), kept)
                self.assertEqual(self.app.current_key, "settings")
        self.assertIn("geri-yukleme-oncesi", error.call_args.args[1])    # Önceki verilerin nerede olduğu yazılır

    def test_bad_backup_and_missing_folder(self):
        bad = os.path.join(TEMP_DIR, "bozuk.zip")
        with open(bad, "wb") as handle:
            handle.write(b"zip degil")
        with mock.patch("tkinter.messagebox.showerror") as error:
            self.page._restore(bad)
            self.finish_chore()
            self.assertEqual(error.call_args.args[0], "Yedek açılamadı")
            with mock.patch("os.startfile", side_effect=OSError("yok"), create=True):
                self.page._open_folder(TEMP_DIR)
            self.assertEqual(error.call_args.args[0], "Klasör açılamadı")
        with mock.patch("os.startfile", create=True) as start:
            self.page._open_folder(TEMP_DIR)
        start.assert_called_once_with(TEMP_DIR)


if __name__ == "__main__":
    unittest.main()
