"""
Okuma bölümlerinin işlem testleri: vitrin (Koleksiyonum), okuma günlüğü ve gazete (Dashboard). Kulakçıklar, kaydırma, sayfa çevirme,
yıldızlar, notlar; kayıtlardaki düğmeler ve gazetedeki bağlantılar.
"""

import unittest
from unittest import mock

from hidden_app import HiddenAppTests, areas, buttons, mouse, press, tap  # Önce gelmeli (geçici veri klasörü)
from test_collection import make_test_comic  # noqa: E402
from app.ui.pages import reading_history  # noqa: E402


class ShelfTests(HiddenAppTests):
    PAGE = None

    def setUp(self):
        super().setUp()
        data = self.app.data
        for comic_id, _record in [(comic["id"], record) for comic, record in data.reading_list()]:
            data.set_reading_status(comic_id, None)
        for name in ("favorite_comics", "favorite_characters"):
            data.user[name].clear()
        for name in ("ratings", "notes"):
            data.user[name].clear()
        data.clear_research_queue()
        for comic in data.search_comics(only_mine=True):
            data.delete_comic(comic["id"])
        self.ids = [comic["id"] for comic in data.search_comics(sort="title")]
        self.data = data

    def show(self, **options):
        page = self.open(self.PAGE, **options)
        self.view = page.view
        return page

    def reader(self):
        """Okuyucu açılmasın; hangi çizgi romanla çağrıldığına bakılsın."""
        return mock.patch.object(self.app, "open_reader")

    def answering(self, page, yes):
        return mock.patch(f"app.ui.pages.{page}.messagebox.askyesno", return_value=yes)


# =====================================================================
# VİTRİN
# =====================================================================
class CollectionPageTests(ShelfTests):
    PAGE = "collection"

    def test_shelves_slide(self):
        for comic_id in self.ids[:12]:
            self.data.toggle_favorite_comic(comic_id)
        self.data.toggle_favorite_character("batman")
        page = self.show(tab="Favoriler")
        view = self.view
        self.assertTrue(buttons(view, "Favoriler  13"))
        end = page.ends[0]
        self.assertTrue(0 < end < 12)
        press(view, "Sonraki")
        self.assertGreater(page.offsets[0], 0)
        press(view, "Önceki")
        self.assertEqual((page.offsets[0], buttons(view, "Önceki")), (0, []))
        page._remember_row(mouse(view.w / 2, 10))                        # Tekerlek, farenin altındaki rafı kaydırır
        page._wheel(-120)
        self.assertEqual(page.offsets, {0: 1, 1: 0})
        for _notch in range(15):
            page._wheel(-120)
        self.assertEqual((page.offsets[0], buttons(view, "Sonraki")), (end, []))
        with mock.patch.object(view, "redraw") as redraw:                # Sonunda ya da kaydırılacak bir şey yokken çizilmez
            page._wheel(-120)
            page._remember_row(mouse(view.w / 2, view.h - 5))
            page._wheel(-120)
            page._wheel(120)
        redraw.assert_not_called()

    def test_book_and_card_open_their_files(self):
        self.data.toggle_favorite_comic("civil-war-1")
        self.data.toggle_favorite_character("batman")
        page = self.show(tab="Favoriler")
        for shelf in page.shelves:
            shelf.finish()
        commands = [next(spot["command"] for spot in self.view.spots if spot["tag"] == shelf.tag) for shelf in page.shelves]
        commands[0]()
        self.assertEqual((self.app.current_key, self.app.pages["library"].current_id), ("library", "civil-war-1"))
        commands[1]()
        self.assertEqual((self.app.current_key, self.app.pages["comicverse"].current_id), ("comicverse", "batman"))

    def test_reading_list(self):
        mine = make_test_comic(self.data, "Vitrin Sırası")
        self.data.set_reading_status("civil-war-1", "okunacak")
        self.data.set_reading_status(mine, "okunacak")
        self.show(tab="okuma listem")
        view = self.view
        self.assertTrue(buttons(view, "Okuma listem  2"))
        with self.reader() as reader:
            press(view, "Sıradakini oku")                                # Dosyası olan ilk kitap
            press(view, "Oku")
        self.assertEqual(reader.call_args_list, [mock.call(mine, from_start=True)] * 2)
        press(view, "Çıkar")                                             # Sıranın başındaki: ilk eklenen
        self.assertEqual([comic["id"] for comic, _record in self.data.reading_queue()], [mine])
        self.data.update_reading_progress(mine, 2, 3)
        self.show()
        with self.reader() as reader:
            press(view, "Devam: s. 2")
        reader.assert_called_once_with(mine)
        self.assertEqual(buttons(view, "Sıradakini oku"), [])

    def test_stars_on_the_shelf(self):
        self.data.set_reading_status("civil-war-1", "okundu")
        page = self.show(tab="Puanlarım")
        view = self.view

        def star(number, full):
            look = str(view.photos[f"yildiz{full}"])
            tap(view, [item for item in view.find_all() if view.type(item) == "image" and view.itemcget(item, "image") == look][number])
        star(3, False)                                                   # Alt raf: puan bekleyen kitabın dördüncü yıldızı
        self.assertEqual(self.data.rating("civil-war-1"), 4)
        self.assertEqual(page.ends, {0: 0, 1: 0})
        star(1, True)
        self.assertEqual(self.data.rating("civil-war-1"), 2)
        star(1, True)                                                    # Seçili yıldıza yine tıklandı: puan kalkar
        self.assertEqual(self.data.rating("civil-war-1"), 0)

    def test_notes_on_velvet(self):
        for comic_id in self.ids[:7]:
            self.data.set_personal_note("comic", comic_id, f"not {comic_id}")
        self.data.set_personal_note("character", "batman", "Yarasa üstüne bir not")
        page = self.show(tab="Notlarım")
        view = self.view
        self.assertEqual(len(buttons(view, "Notu sil")), 6)
        press(view, "Sonraki")
        self.assertEqual((page.offsets[0], len(buttons(view, "Notu sil"))), (3, 5))
        page._wheel(-120)                                                # Son satırdayız
        self.assertEqual(page.offsets[0], 3)
        page._wheel(120)
        self.assertEqual((page.offsets[0], buttons(view, "Önceki")), (0, []))
        page.notes_search.insert(0, "yarasa")
        page._schedule_notes()
        page._schedule_notes()
        self.pump(lambda: page._search_job is None)
        self.assertEqual(len(buttons(view, "Notu sil")), 1)
        with self.answering("collection", False):
            press(view, "Notu sil")
        self.assertTrue(self.data.personal_note("character", "batman"))
        press(view, "Dosyasını aç")
        self.assertEqual((self.app.current_key, self.app.pages["comicverse"].current_id), ("comicverse", "batman"))
        self.show()
        with self.answering("collection", True):
            press(view, "Notu sil")
        self.assertEqual((len(self.data.personal_notes()), buttons(view, "Notu sil")), (7, []))
        page.notes_search.delete(0, "end")
        page._fill_notes()
        self.assertEqual(len(buttons(view, "Notu sil")), 6)

    def test_empty_tabs(self):
        page = self.show(tab="Favoriler")
        for tab in ("Okuma listem", "Puanlarım", "Notlarım", "Favoriler"):
            press(self.view, tab)
            self.assertEqual((page.tab, buttons(self.view, "Sonraki")), (tab, []))
        page.on_show(tab="yok")                                          # Bilinmeyen kulakçık: olduğu yerde kalır
        self.assertEqual(page.tab, "Favoriler")


# =====================================================================
# OKUMA GÜNLÜĞÜ
# =====================================================================
class HistoryPageTests(ShelfTests):
    PAGE = "history"

    def test_filters(self):
        for number, comic_id in enumerate(self.ids[:9]):
            self.data.set_reading_status(comic_id, ("okundu", "okunacak", "okunuyor")[number % 3])
        page = self.show(status_filter="Tümü")
        self.assertEqual((len(page.items), page.leaves()), (9, 2))
        areas(self.view, "Okunacak")[1]["command"]()                     # Özetteki "… tanesi sırada bekliyor" satırı
        self.assertEqual((page.filter, len(page.items)), ("Okunacak", 3))
        press(self.view, "Okundu")
        self.assertEqual({record["status"] for _comic, record in page.items}, {"okundu"})
        press(self.view, "Tümü")
        page.on_show(status_filter="Okunuyor")                           # Gazeteden gelince de süzülür
        self.assertEqual((page.filter, len(page.items)), ("Okunuyor", 3))

    def test_leaves_turn(self):
        for comic_id in self.ids[:14]:
            self.data.set_reading_status(comic_id, "okundu")
        page = self.show(status_filter="Tümü")
        self.assertEqual(page.leaves(), 3)                               # 4 + 8 + 2 kayıt
        press(self.view, "Yaprağı çevir")
        page.turn(9)
        self.assertEqual((page.leaf, buttons(self.view, "Yaprağı çevir")), (2, []))
        press(self.view, "Önceki yaprak")
        self.assertEqual(page.leaf, 1)
        with mock.patch.object(self.view, "winfo_viewable", return_value=True):
            self.settings(animations="on")
            for step in (-1, 1):
                page.turn(step)
                turning, leaf = page._turning, page.leaf
                self.assertIsNotNone(turning)
                page.turn(step)                                          # Yaprak dönerken ikincisi sayılmaz
                self.assertEqual((page._turning, page.leaf), (turning, leaf))
                self.pump(lambda: page._turning is None)
        self.assertEqual(self.view.find_withtag("donen"), ())
        for comic_id in self.ids[2:14]:
            self.data.set_reading_status(comic_id, None)
        page = self.show()                                               # Kayıtlar azaldı: olmayan yaprakta kalınmaz
        self.assertEqual((page.leaf, page.leaves()), (0, 1))

    def test_entry_buttons(self):
        mine = make_test_comic(self.data, "Günlük Kaydı")
        self.data.update_reading_progress(mine, 1, 3)
        page, view = self.show(status_filter="Tümü"), self.view
        with self.reader() as reader:
            press(view, "Oku")
            areas(view, mine)[0]["command"]()                            # Deftere bantlanmış kapak
            self.data.update_reading_progress(mine, 2, 3)
            page.on_show()
            press(view, "Devam et")
            areas(view, "Okundu")[-1]["command"]()                       # Durum yazısına tıklandı
            self.assertEqual(self.data.reading_record(mine)["status"], "okundu")
            self.data.update_reading_progress(mine, 3, 3)
            page.on_show()
            press(view, "Tekrar oku")
        self.assertEqual(reader.call_args_list, [mock.call(mine)] * 4)
        with self.answering("reading_history", False):
            press(view, "Sil")
        self.assertTrue(self.data.reading_record(mine))
        press(view, "Dosyası")
        self.assertEqual((self.app.current_key, self.app.pages["library"].current_id), ("library", mine))
        self.show()
        with self.answering("reading_history", True):
            press(view, "Sil")
        self.assertIsNone(self.data.reading_record(mine))
        press(view, "Kitaplığa git")                                     # Defter boş kaldı
        self.assertEqual(self.app.current_key, "library")

    def test_entry_without_a_file(self):
        self.data.set_reading_status("civil-war-1", "okunuyor")
        page = self.show(status_filter="Tümü")
        self.assertEqual([buttons(self.view, text) for text in ("Oku", "Devam et", "Tekrar oku")], [[], [], []])
        with self.reader() as reader:
            page._continue("civil-war-1")
        reader.assert_not_called()
        self.assertEqual((self.app.current_key, self.app.pages["library"].current_id), ("library", "civil-war-1"))

    def test_covers_are_taped_the_same_way_every_day(self):
        self.data.set_reading_status("civil-war-1", "okundu")
        with mock.patch.object(reading_history, "hash", side_effect=AssertionError("Python her açılışta başka karma üretir"), create=True):
            page = self.show(status_filter="Tümü")
            page.view.redraw()


# =====================================================================
# GAZETE
# =====================================================================
class DashboardPageTests(ShelfTests):
    PAGE = "dashboard"

    def test_headline_and_cast(self):
        page = self.show()
        press(self.view, "Dosyasını aç")
        self.assertEqual((self.app.current_key, self.app.pages["comicverse"].current_id), ("comicverse", page.hero["id"]))
        other = page.cast[0]["id"]
        self.show()
        areas(self.view, other)[0]["command"]()
        self.assertEqual(self.app.pages["comicverse"].current_id, other)
        self.show()
        press(self.view, "Kitaplık")
        self.assertEqual(self.app.current_key, "library")

    def test_research_note(self):
        self.show()
        press(self.view, "Karakter seç")
        self.assertEqual(self.app.current_key, "comicverse")
        for char_id in ("batman", "joker"):
            self.data.enqueue_research(char_id)
        page = self.show()
        self.assertEqual(buttons(self.view, "Karakter seç"), [])
        press(self.view, "Sıradakini aç")                                # DEQUEUE: ilk eklenen
        investigation = self.data.get_investigation(self.app.pages["investigation"].current_id)
        self.assertEqual((self.app.current_key, investigation["subject_id"]), ("investigation", "batman"))
        self.assertEqual([item["id"] for item in self.data.research_queue], ["joker"])
        self.data.clear_research_queue()
        with mock.patch.object(self.app, "toast") as toast:
            page._investigate_next()                                     # Eski düğmeye geç basıldı: sıra boş
        toast.assert_called_once_with("Araştırma sırası boş")

    def test_comic_on_the_desk(self):
        self.show()
        press(self.view, "Yükle")
        self.assertEqual((self.app.current_key, len(self.dialogs())), ("library", 1))
        self.dialogs()[0].cancel()
        mine = make_test_comic(self.data, "Masadaki")
        self.data.set_reading_status(mine, "okunacak")
        with self.reader() as reader:
            self.show()
            press(self.view, "Oku")
            self.data.update_reading_progress(mine, 2, 3)
            self.show()
            press(self.view, "Devam et")
        self.assertEqual(reader.call_args_list, [mock.call(mine, from_start=True), mock.call(mine, from_start=False)])

    def test_every_link_works(self):
        """Gazetedeki her bağlantı bir bölümü ya da kaydı açar."""
        self.data.set_rating("civil-war-1", 5)
        mine = make_test_comic(self.data, "Bağlantı")
        self.data.update_reading_progress(mine, 2, 3)
        self.data.create_investigation({"title": "Bağlantı dosyası", "subject_kind": "character", "subject_id": "batman"})
        self.show()
        count, opened = len(self.view.spots), set()
        with self.reader():
            for index in range(count):
                self.show()
                self.view.spots[index]["command"]()
                opened.add(self.app.current_key)
        self.assertGreater(count, 25)
        self.assertLessEqual({"comicverse", "relationship_map", "library", "events", "history", "investigation", "collection"}, opened)


if __name__ == "__main__":
    unittest.main()
