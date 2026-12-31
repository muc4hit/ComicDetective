"""
Oda, büyüteç ve ana pencerenin testleri: eşyaların üstünde gezinme ve tıklama, kameranın kayması, uçuş, her yerden arama,
geri kısayolu ve beklenmeyen hatalar.
"""

import gc
import unittest
import weakref
from unittest import mock

from hidden_app import HiddenAppTests, mouse, press, written   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from app.ui import main_window, office  # noqa: E402


class RoomTests(HiddenAppTests):
    def setUp(self):
        super().setUp()
        self.room = self.open("room")
        self.canvas = self.room.canvas
        self.pump(lambda: not self.room.loading())
        self.canvas._set_hot(None)

    def point_at(self, key):
        """Fareyi eşyanın etiketinin üstüne götürür."""
        x0, y0, x1, y1 = self.canvas.bbox(f"etiket_{key}")
        event = mouse((x0 + x1) / 2, (y0 + y1) / 2)
        self.canvas._move(event)
        return event

    def test_object_under_the_mouse_lights_up(self):
        room, canvas, keys = self.room, self.canvas, [key for key in office.ROOM_TAGS if key != "doom"]
        for key in keys:
            with self.subTest(key=key):
                self.point_at(key)
                self.assertEqual((room.hover, canvas["cursor"]), (key, "hand2"))
                self.assertEqual(canvas.itemcget(f"etiket_{key}", "image"), str(room.tags[(key, True)][0]))
                self.assertTrue(canvas.find_withtag("isik") and canvas.find_withtag("ipucu"))
        canvas.event_generate("<Leave>")
        self.assertEqual((room.hover, canvas["cursor"]), (None, ""))
        self.assertEqual(canvas.find_withtag("isik") + canvas.find_withtag("ipucu"), ())
        for key in keys:
            self.assertEqual(canvas.itemcget(f"etiket_{key}", "image"), str(room.tags[(key, False)][0]))

    def test_click_opens_the_section(self):
        for key in ("library", "settings"):
            self.canvas._click(self.point_at(key))
            self.assertEqual(self.app.current_key, key)
            self.assertIsNone(self.room.hover)                           # Oda gizlenince ışık söner
            self.app._escape()
            self.assertEqual(self.app.current_key, "room")
        self.canvas._click(self.point_at("search"))
        self.assertIsNotNone(self.app.finder)
        self.app._escape()                                               # Esc önce büyüteci kapatır
        self.assertEqual((self.app.finder, self.app.current_key), (None, "room"))

    def test_camera_follows_the_mouse(self):
        room, middle = self.room, self.room.shown
        room._on_motion(mouse(5, 300))                                   # Animasyonlar kapalı: oda yerinde durur
        self.assertEqual(room.target, float(middle))
        self.settings(animations="on")
        self.point_at("library")
        place = self.canvas.coords("etiket_library")
        room._on_motion(mouse(5, 300))
        self.pump(lambda: room.shown == 0)
        self.assertNotEqual(self.canvas.coords("etiket_library"), place)
        self.assertEqual((room.hover, self.canvas.hot["tag"]), ("library", "library"))       # Işık eşyayla birlikte kayar
        self.assertEqual(len([item for item in self.canvas.find_withtag("oda") if self.canvas.itemcget(item, "state") == "normal"]), room.BANDS)
        room._on_motion(mouse(room.size[0] / 2, 300))
        self.pump(lambda: room.shown == middle)

    def test_pointing_prepares_the_flight(self):
        self.settings(animations="on")
        self.app.backstage = mock.Mock()
        self.addCleanup(setattr, self.app, "backstage", None)
        office._films.clear()
        event = self.point_at("events")
        self.assertEqual(office._films, {})                              # Geçerken değil, üstünde durunca
        self.pump(lambda: self.app.backstage.hurry.called)
        self.app.backstage.hurry.assert_called_with("events")
        self.assertEqual(list(office._films), [("events", *self.room.size)])
        self.canvas._click(event)
        self.assertIsNotNone(self.app._flight)
        self.pump(lambda: self.app._flight is None)
        self.assertEqual(self.app.current_key, "events")
        self.app._escape()
        self.pump(lambda: self.app._flight is None)
        self.assertEqual(self.app.current_key, "room")

    def test_first_frame_is_drawn_while_the_program_loads(self):
        self.addCleanup(setattr, office.RoomPage, "early", None)
        office.RoomPage.look_ahead(1.0)
        size, job = office.RoomPage.early
        picture, shapes = job.result(20)
        self.assertEqual((picture.size, set(shapes)), (size, set(office.ROOM_TAGS)))
        now = self.room.size
        self.room._prepare(*size)                                        # Pencere tahmin edilen boyda açıldı: hazır kare kullanılır
        self.assertIs(self.room.frames[self.room.shown], picture)
        self.room._prepare(*now)
        self.pump(lambda: not self.room.loading())


class FinderTests(HiddenAppTests):
    def find(self, text):
        """Büyüteci açar ve yazar."""
        if self.app.finder is None:
            self.app.open_finder()
        finder = self.app.finder
        finder.entry.delete(0, "end")
        finder.entry.insert(0, text)
        finder._on_key(mouse(keysym=text[-1:]))
        return finder

    def test_results_lead_to_their_sections(self):
        self.open("room")
        data = self.app.data
        for text, kind, key in (("batman", "Karakter", "comicverse"), ("civil war", "Çizgi roman", "library"), ("civil war", "Olay", "events")):
            with self.subTest(kind=kind):
                finder = self.find(text)
                index = next(i for i, row in enumerate(finder.rows) if row[0] == kind)
                self.assertTrue({"Karakter", "Çizgi roman", "Olay"} >= {row[0] for row in finder.rows})
                press(finder, finder.rows[index][1]) if kind == "Karakter" else finder.open(index)
                self.assertEqual((self.app.finder, self.app.current_key), (None, key))
        self.assertEqual(self.app.pages["comicverse"].current_id, "batman")
        self.assertIn(data.get_comic(self.app.pages["library"].current_id)["title"][:9], "Civil War")
        self.assertEqual(self.app.pages["events"].current_id, "civil-war")

    def test_keyboard_moves_the_mark(self):
        finder = self.find("bat")
        count = len(finder.rows)
        self.assertGreater(count, 2)
        finder._select(finder.index + 1)
        finder._on_key(mouse(keysym="Down"))                             # Ok tuşu yeniden arama yapmaz
        self.assertEqual(finder.index, 1)
        finder._select(finder.index - 2)                                 # İlk satırdan yukarı: son satır
        self.assertEqual(finder.index, count - 1)
        x0, y0, x1, y1 = finder.bbox(next(item for item in finder.find_withtag("sonuc") if finder.itemcget(item, "text") == finder.rows[0][1]))
        finder._move(mouse((x0 + x1) / 2, (y0 + y1) / 2))                # Fare de işareti götürür
        self.app.update()
        self.assertEqual(finder.index, 0)
        finder.open(99)                                                  # Olmayan satır: bir şey olmaz
        self.assertIs(self.app.finder, finder)
        self.app._escape()
        self.assertIsNone(self.app.finder)

    def test_nothing_found(self):
        self.assertIn("Bir karakterin, çizgi romanın veya olayın adını yaz.", written(self.find("")))
        finder = self.find("qwxzq")
        self.assertIn("Aramanla eşleşen bir kayıt yok.", written(finder))
        finder._select(3)
        finder.open(finder.index)
        self.assertIs(self.app.finder, finder)
        finder.close()


class WindowTests(HiddenAppTests):
    def test_back_shortcut(self):
        page = self.open("comicverse", character_id="batman")
        page.related_clicked("joker")
        self.assertEqual((page.current_id, len(self.app.data.navigation_stack)), ("joker", 1))
        self.app._shortcut_back()
        self.assertEqual(page.current_id, "batman")
        self.app._shortcut_back()
        self.assertIsNone(page.current_id)                               # Yığın boş: kartoteğe dönülür
        self.open("library")
        self.app._shortcut_back()                                        # Başka bölümde etkisizdir
        self.assertEqual(self.app.current_key, "library")

    def test_unexpected_error_is_reported(self):
        error = RuntimeError("deneme")
        with mock.patch.object(main_window.messagebox, "showerror") as show, mock.patch.object(main_window, "log") as log:
            main_window.MainWindow.report_callback_exception(self.app, RuntimeError, error, None)
        self.assertIn("deneme", show.call_args.args[1])
        self.assertIn("deneme", log.error.call_args.args[1])

    def test_problems_in_the_files_are_told(self):
        with mock.patch.object(main_window.messagebox, "showwarning") as show, \
                mock.patch.object(self.app.data.store, "warnings", ["Birinci sorun", "İkinci sorun"]):
            self.app._show_warnings(1)
            self.pump(lambda: show.called)
        self.assertEqual(show.call_args.args[1], "Birinci sorun\n\nİkinci sorun")
        with mock.patch.object(self.app, "after") as after:              # Sorun yok: pencere açılmaz
            self.app._show_warnings(1)
        after.assert_not_called()

    def test_new_request_during_a_flight(self):
        """Kamera uçarken başka bir bölüm istenirse uçuş hemen biter, son istenen bölüm açılır."""
        self.open("room")
        self.settings(animations="on")
        self.app.show_page("events")
        flight = self.app._flight
        self.assertIsNotNone(flight)
        self.app.show_page("olmayan-bolum")                              # Böyle bir bölüm yok: uçuş sürer
        self.assertIs(self.app._flight, flight)
        self.app.show_page("library")
        self.assertEqual((self.app._flight, self.app.current_key), (None, "library"))
        self.pump(lambda: self.app._wipe_anim is None)
        self.assertTrue(self.app.pages["library"].winfo_ismapped())
        self.assertFalse(self.app.pages["events"].winfo_ismapped())

    def test_rebuilt_pages_are_forgotten(self):
        """Arayüz boyutu değişince sayfalar yeniden kurulur: eskileri bellekte kalmaz, tekerleği dinleyenler çoğalmaz."""
        sections = "comicverse", "library", "events", "investigation", "collection"

        def listeners():
            return self.app.tk.call("bind", "all", "<MouseWheel>")
        for key in sections:
            self.open(key)
        old, heard = [weakref.ref(self.app.pages[key]) for key in sections], listeners()
        self.app.rebuild_pages("dashboard")
        for key in sections:
            self.open(key)
        self.assertEqual(listeners(), heard)
        self.pump(lambda: gc.collect() is not None and not any(page() for page in old))

    def test_toast_shows_the_last_message(self):
        self.settings(animations="on")
        self.app.toast("Birinci")
        self.app.toast("İkinci", "error")
        self.assertIn("İkinci", self.app._toast.cget("text"))
        self.pump(lambda: not self.app._toast_anim.running)
        self.assertTrue(self.app._toast.winfo_ismapped())
        self.app._hide_toast()
        self.pump(lambda: not self.app._toast_anim.running)
        self.assertFalse(self.app._toast.winfo_manager())

    def test_section_changes_behind_a_curtain(self):
        self.open("library")
        self.settings(animations="on")
        self.app.show_page("events")
        self.assertIsNotNone(self.app._wipe_anim)
        self.app.show_page("history")                                    # Perde çekilirken yeni bölüm
        self.pump(lambda: self.app._wipe_anim is None)
        self.assertEqual(self.app.current_key, "history")


if __name__ == "__main__":
    unittest.main()
