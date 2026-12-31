"""
Karton dosya testleri: karakter, çizgi roman ve olay dosyaları (dossier.py) ile sağ yaprağın parçaları (leaf.py).
"""

import unittest
from unittest import mock

from hidden_app import HiddenAppTests   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from app import config  # noqa: E402
from app.core import images  # noqa: E402
from app.ui.office import InkCanvas  # noqa: E402


class DossierTests(HiddenAppTests):
    def setUp(self):
        super().setUp()
        self.app.data.user["settings"].update(animations="off", character_intro="off")

    def open(self, key, **record):
        """Bölümü kaydın dosyasıyla açar: (sayfa, sağ yaprak)."""
        self.app.show_page(key, **record)
        page = self.app.pages[key]
        self.pump(lambda: page.detail_view.w > 60 and page.detail_view.winfo_ismapped())
        return page, page.detail_view.body

    @staticmethod
    def texts(leaf):
        return [leaf.itemcget(item, "text") for item in leaf.find_all() if leaf.type(item) == "text"]

    @staticmethod
    def spot(leaf, text):
        """Üstünde bu yazı duran tıklama alanı."""
        item = next(i for i in leaf.find_all() if leaf.type(i) == "text" and leaf.itemcget(i, "text") == text)
        x0, y0, x1, y1 = leaf.bbox(item)
        return InkCanvas.spot_at(leaf, (x0 + x1) / 2, (y0 + y1) / 2)

    def test_character_leaves(self):
        page, leaf = self.open("comicverse", character_id="batman")
        page.detail_view.select("Dosya")
        batman = self.app.data.get_character("batman")
        self.assertIn(batman["description"], self.texts(leaf))
        self.assertTrue(set(batman["powers"]) <= set(self.texts(leaf)))
        page.detail_view.select("Bağlantılar")
        self.assertNotIn(batman["description"], self.texts(leaf))
        self.assertIn("Dost", self.texts(leaf))                          # İlişki ağı türlerine göre
        self.spot(leaf, "Joker")["command"]()                            # [STACK] ekrandaki karakter PUSH edilir
        self.assertEqual((page.current_id, self.app.data.navigation_stack.to_list()), ("joker", ["batman"]))
        self.assertTrue(page.escape())                                   # POP
        self.assertEqual(page.current_id, "batman")
        page.detail_view.select("Arşiv")
        event = self.app.data.events_for_character("batman")[0]
        self.spot(leaf, event["title"])["command"]()
        self.assertEqual((self.app.current_key, self.app.pages["events"].current_id), ("events", event["id"]))
        self.assertLessEqual(len(leaf.winfo_children()), 2)              # Bütün yapraklar tek tuval: not kutusu ve kaydırma çubuğu

    def test_covers_turn_page_by_page(self):
        page, leaf = self.open("comicverse", character_id="batman")
        page.detail_view.select("Arşiv")
        comics = self.app.data.comics_for_character("batman")
        count = next(text for text in self.texts(leaf) if text.endswith(f" / {len(comics)}"))
        self.assertTrue(count.startswith("1–"))
        first = self.app.data.comic_display_title(comics[0])[:10]
        self.assertTrue(any(text.startswith(first) for text in self.texts(leaf)))
        arrows = [spot for spot in leaf.spots if spot["tag"] == "kapak" and spot["shape"][0][1] < leaf.row + 40 * leaf.s]
        arrows[0]["command"]()                                           # Sağ ok
        self.assertFalse(any(text.startswith(first) for text in self.texts(leaf)))
        moved = leaf.shown[1]
        self.assertGreater(moved, 0)
        self.app.data.toggle_favorite_character("batman")                # Veri değişti, yaprak yeniden yazıldı: aynı yerde durur
        page.show_detail()
        self.assertEqual(leaf.shown[1], moved)
        cover = [spot for spot in leaf.spots if spot["tag"] == "kapak"][-1]
        self.pump(leaf.waiting.is_empty)
        cover["hover"](True)
        cover["hover"](False)
        cover["command"]()
        self.assertEqual(self.app.current_key, "library")

    def test_note_stays_until_saved(self):
        page, leaf = self.open("comicverse", character_id="superman")
        leaf.box.insert("1.0", "Yarım kalan not")
        page.detail_view.select("Arşiv")
        page.detail_view.select("Dosya")
        self.assertEqual(leaf.box.get("1.0", "end").strip(), "Yarım kalan not")
        self.assertEqual(self.app.data.personal_note("character", "superman"), "")
        leaf._save_note(self.app)
        self.assertEqual(self.app.data.personal_note("character", "superman"), "Yarım kalan not")
        self.assertTrue(any(text.startswith("son düzenleme") for text in self.texts(leaf)))
        page.open_from_grid("thor")                                      # Başka karakterin notu ayrıdır
        self.assertEqual(leaf.box.get("1.0", "end").strip(), "")
        page.open_from_grid("superman")
        self.assertEqual(leaf.box.get("1.0", "end").strip(), "Yarım kalan not")
        leaf._clear_note(self.app)
        self.assertEqual(self.app.data.personal_note("character", "superman"), "")

    def test_too_long_note_is_not_lost(self):
        page, leaf = self.open("comicverse", character_id="hulk")
        text = "x" * (config.MAX_NOTE + 1)
        leaf.box.insert("1.0", text)
        with mock.patch.object(self.app, "toast") as toast:
            leaf._save_note(self.app)
        self.assertEqual(toast.call_args.args[1], "error")
        self.assertIn(f"en fazla {config.MAX_NOTE}", toast.call_args.args[0])
        self.assertEqual((self.app.data.personal_note("character", "hulk"), leaf.box.get("1.0", "end").strip()), ("", text))
        leaf.box.delete("1.0", "end")

    def test_reading_leaf(self):
        page, leaf = self.open("library", comic_id="the-killing-joke")
        page.detail_view.select("Okuma")
        self.spot(leaf, "Okunacak")["command"]()
        self.assertEqual(self.app.data.reading_record("the-killing-joke")["status"], "okunacak")
        self.assertIsNone(self.spot(leaf, "Okunacak")["command"])        # Zaten seçili
        stars = leaf.spots[-7:-2]                                        # Son iki alan not düğmeleri
        stars[3]["command"]()
        self.assertEqual(self.app.data.rating("the-killing-joke"), 4)
        stars[3]["command"]()                                            # Aynı yıldız: puan kalkar
        self.assertEqual(self.app.data.rating("the-killing-joke"), 0)
        page.detail_view.select("Künye")
        self.assertIn("Sayfa sayısı", self.texts(leaf))

    def test_leaf_is_written_only_when_needed(self):
        page, leaf = self.open("events", event_id="the-killing-joke")
        with mock.patch.object(page, "_fill_story", wraps=page._fill_story) as write:
            page.show_detail()                                           # Kayıt ve veri aynı
            self.assertEqual(write.call_count, 0)
            self.app.data.store.version += 1
            page.show_detail()
            self.assertEqual(write.call_count, 1)
            page.detail_view.select("Kimler vardı?")
            page.detail_view.select("Ne oldu?")
            self.assertEqual(write.call_count, 2)
        library, _leaf = self.open("library", comic_id="batman-1")
        with mock.patch.object(library, "_fill_story", wraps=library._fill_story) as write:
            library._toggle_favorite("batman-1")                         # Yalnızca sol yapraktaki düğme değişir
            self.assertEqual(write.call_count, 0)

    def test_scrolling(self):
        page, leaf = self.open("comicverse", character_id="batman")
        page.detail_view.select("Bağlantılar")
        self.pump(lambda: leaf.yview()[1] < 1)
        leaf._scroll(1)
        leaf._scroll(1)
        self.assertGreater(leaf.yview()[0], 0)
        self.assertAlmostEqual(leaf.yview()[0], leaf.roll.goal, places=2)
        with mock.patch("app.ui.animation.enabled", lambda _app: True):  # Kısa bir kayma: art arda adımlar birikir
            start = leaf.yview()[0]
            leaf._scroll(-1)
            leaf._scroll(-1)
            goal = leaf.roll.goal
            self.assertLess(goal, start)
            self.pump(lambda: not leaf.roll.motion.running)
            self.assertAlmostEqual(leaf.yview()[0], goal, places=2)
        leaf._grab(mock.Mock(y=0))
        leaf._drag(mock.Mock(y_root=leaf.winfo_rooty() + leaf.winfo_height()))                # Çubuk en alta sürüklendi
        self.assertEqual(leaf.yview()[1], 1.0)
        page.detail_view.select("Dosya")
        self.assertEqual(leaf.yview()[0], 0.0)                           # Yeni yaprak baştan başlar

    def test_wheel_over_the_note(self):
        """Not kutusuna sığıyorsa tekerlek kâğıdı, sığmıyorsa notu kaydırır."""
        _page, leaf = self.open("comicverse", character_id="iron-man")
        with mock.patch.object(leaf, "_scroll") as scroll:
            leaf.box.insert("1.0", "Kısa not")
            self.app.update()
            leaf.box.event_generate("<MouseWheel>", delta=-120)
            scroll.assert_called_once_with(1)
            leaf.box.insert("1.0", "Satır\n" * 40)
            leaf.box.yview_moveto(0)
            self.app.update()
            leaf.box.event_generate("<MouseWheel>", delta=-120)
            self.assertEqual(scroll.call_count, 1)
            self.assertGreater(leaf.box.yview()[0], 0)
        leaf.box.delete("1.0", "end")

    def test_changed_portrait_is_drawn_again(self):
        page, leaf = self.open("comicverse", character_id="batman")
        page.detail_view.select("Bağlantılar")
        self.pump(leaf.waiting.is_empty)
        faces = leaf.faces
        self.assertTrue(faces)
        images.forget_character("joker")
        page.detail_view.select("Dosya")
        page.detail_view.select("Bağlantılar")
        self.assertIsNot(leaf.faces, faces)

    def test_removed_cover_and_portrait_renew_the_pages(self):
        before = self.app.data.version
        self.app.data.remove_character_portrait("batman")
        self.assertGreater(self.app.data.version, before)

    def test_rehearsal_touches_nothing_on_screen(self):
        from app.ui.office import scenery
        for key, record in (("comicverse", {"character_id": "thor"}), ("library", {"comic_id": "batman-1"}), ("events", {"event_id": "siege"})):
            with self.subTest(page=key):
                page, leaf = self.open(key, **record)
                page.escape()
                self.app.update()
                items, record = page.detail_view.find_all(), page.detail_view.state
                with mock.patch("app.ui.warmup.background", lambda work, *args: work(*args)):
                    page.encore()                                        # Hata olursa burada görünür
                self.assertEqual((page.detail_view.find_all(), page.detail_view.state), (items, record))
                self.assertIsNone(page.current_id)
                size = page.winfo_width(), page.winfo_height()
                self.assertIs(scenery().plate("dossier", size), scenery().plate("dossier", size))


if __name__ == "__main__":
    unittest.main()
