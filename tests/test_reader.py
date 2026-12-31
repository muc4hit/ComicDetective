"""
Okuyucu testleri: sayfaları ayrı bir süreçte çizen matbaa (page_press) ve okuyucu penceresinin hazır sayfaları.
Pencere görünmez açılır (saydam, ekran dışında); geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import os
import shutil
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

from PIL import Image, ImageChops, ImageDraw

from testenv import fresh_db   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from hidden_app import mouse  # noqa: E402
from app import config  # noqa: E402
from app.core import page_press  # noqa: E402
from app.core.comic_reader import ComicDocument, ComicOpenError  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402


def draw_page(number, size=(600, 900)):
    page = Image.new("RGB", size, (250, 240, 220))
    draw = ImageDraw.Draw(page)
    draw.rectangle([40, 40, size[0] - 40, 60 + 90 * number], fill=(200, 40 * number, 90))
    draw.ellipse([100, 300, 500, 700], outline=(10, 20, 120), width=12)
    return page


def same(a, b):
    return a.size == b.size and ImageChops.difference(a, b).getbbox() is None


class ReaderFiles(unittest.TestCase):
    """İki küçük çizgi roman: biri PDF, biri görsel klasörü (5'er sayfa)."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix="comicdetective-okuyucu-")
        cls.pages = [draw_page(n) for n in range(5)]
        cls.pdf = os.path.join(cls.folder, "deneme.pdf")
        cls.pages[0].save(cls.pdf, "PDF", save_all=True, append_images=cls.pages[1:])
        cls.images = os.path.join(cls.folder, "sayfalar")
        os.makedirs(cls.images)
        for number, page in enumerate(cls.pages, 1):
            page.save(os.path.join(cls.images, f"{number}.png"))

    @classmethod
    def tearDownClass(cls):
        page_press.stop()
        shutil.rmtree(cls.folder, ignore_errors=True)

    def open_press(self):
        page_press.start()
        end = time.time() + 20
        while not page_press.ready() and time.time() < end:
            time.sleep(.01)
        self.assertTrue(page_press.ready(), "Matbaa açılmadı")


class PagePressTests(ReaderFiles):
    def test_drawn_size_is_known_before_drawing(self):
        for path in (self.pdf, self.images):
            with ComicDocument(path) as document:
                for scale in (.05, .333, .7351, 1, 2.25, 99):               # 99: üst sınıra takılır
                    self.assertEqual(document.render(1, scale).size, document.drawn_size(1, scale), (path, scale))

    def test_press_draws_the_same_pages(self):
        self.open_press()
        for path in (self.pdf, self.images):
            with ComicDocument(path) as document:
                jobs = [(page, scale, page_press.order(path, page, scale)) for page, scale in ((0, .5), (3, .5), (3, 1.4))]
                for page, scale, job in jobs:
                    self.assertTrue(same(job.result(10), document.render(page, scale)), (path, page, scale))

    def test_broken_page_does_not_stop_the_press(self):
        self.open_press()
        with self.assertRaises(ComicOpenError):
            page_press.order(self.pdf, 99, 1).result(10)
        with self.assertRaises(ComicOpenError):
            page_press.order(os.path.join(self.folder, "yok.pdf"), 0, 1).result(10)
        self.assertEqual(page_press.order(self.pdf, 0, 1).result(10).size, (600, 900))

    def test_released_file_can_be_deleted(self):
        self.open_press()
        copy = shutil.copy(self.pdf, os.path.join(self.folder, "silinecek.pdf"))
        page_press.order(copy, 0, .3).result(10)
        page_press.release(wait=True)
        os.remove(copy)                                                      # Windows açık dosyayı sildirmez
        self.assertFalse(os.path.exists(copy))

    def test_stopped_press_can_start_again(self):
        self.open_press()
        page_press.stop()
        self.assertFalse(page_press.ready())
        page_press.release(wait=True)                                        # Kapalıyken yapacak işi yok
        self.open_press()
        self.assertIsNotNone(page_press.order(self.pdf, 0, .2).result(10))


class ReaderWindowTests(ReaderFiles):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        fresh_db()
        from app.ui import main_window, reader_window
        cls.errors = []
        cls.reader_window = reader_window
        cls.app = main_window.MainWindow(DataManager())
        cls.app.report_callback_exception = lambda *exc: cls.errors.append(exc[1])
        cls.app.attributes("-alpha", 0.0)
        cls.app.attributes("-toolwindow", True)
        cls.app.geometry("1440x880+-30000+-30000")

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()
        super().tearDownClass()

    def setUp(self):
        patches = [mock.patch.object(self.reader_window, "size_window", self.hidden_size),
                   mock.patch.object(self.reader_window.ReaderWindow, "focus_force", lambda window: None)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        comic, _ = self.app.data.add_comic({"title": "Matbaa Denemesi"}, [self.pdf])
        self.comic_id = comic["id"]

    def tearDown(self):
        self.app.close_reader()
        page_press.stop()
        self.assertEqual(self.errors, [])

    @staticmethod
    def hidden_size(window, *_args, **_kwargs):
        window.attributes("-alpha", 0.0)
        window.attributes("-toolwindow", True)
        window.geometry("1120x900+-30000+-30000")

    def pump(self, until, seconds=10):
        end = time.time() + seconds
        while not until() and time.time() < end:
            self.app.update()
            time.sleep(.005)
        self.assertTrue(until())

    def shows(self, reader, page):
        """Ekrandaki resim gerçekten o sayfa mı (ve sayfanın istenen ölçekteki tam hâli mi)?"""
        return reader.shown is not None and reader.shown[0] == page and reader._render_job is None \
            and same(reader.shown[1], reader.doc.render(page, reader._scale(page)))

    def open_reader(self):
        self.app.open_reader(self.comic_id, from_start=True)
        self.pump(lambda: self.shows(self.app.reader, 0))
        return self.app.reader

    def test_neighbours_are_ready_before_they_are_needed(self):
        self.open_press()
        reader = self.open_reader()
        self.pump(lambda: all(job.done() for job in reader.sheets.values()))
        self.assertEqual(sorted(page for page, _scale in reader.sheets), [0, 1, 2])
        reader.next_page()
        self.assertTrue(self.shows(reader, 1))                               # Beklemeden, aynı anda
        reader.go_to(4, jump=True)
        self.pump(lambda: self.shows(reader, 4))
        self.assertEqual(sorted(page for page, _scale in reader.sheets), [3, 4])       # Uzakta kalanlar bırakıldı

    def test_zoom_shows_a_preview_and_then_the_exact_page(self):
        self.open_press()
        reader = self.open_reader()
        with mock.patch.object(self.reader_window, "PATIENCE", (.001, .001)):
            reader.zoom_in()
            self.assertEqual((reader._photo.width(), reader._photo.height()), reader.doc.drawn_size(0, reader._scale(0)))
            self.pump(lambda: self.shows(reader, 0))
        reader.set_fit("width")
        self.pump(lambda: self.shows(reader, 0))
        self.assertTrue(reader.vbar.winfo_manager())                         # Sayfa pencereden uzun: kaydırılır
        self.assertEqual(reader.canvas.yview()[0], 0.0)
        reader.set_fit("page")
        self.pump(lambda: self.shows(reader, 0))
        self.assertFalse(reader.vbar.winfo_manager())

    def test_reader_draws_the_pages_itself_without_the_press(self):
        with mock.patch.object(page_press, "start", lambda: None):
            reader = self.open_reader()
            reader.next_page()
            self.assertTrue(self.shows(reader, 1))
            self.assertEqual(reader.sheets, {})
        self.open_press()
        reader.next_page()
        self.pump(lambda: self.shows(reader, 2) and all(job.done() for job in reader.sheets.values()))
        page_press._process.kill()                                           # Matbaa çökerse
        page_press._process.wait(5)
        reader.go_to(0)
        self.pump(lambda: self.shows(reader, 0))

    def test_deleting_the_open_comic_closes_the_reader(self):
        self.open_press()
        reader = self.open_reader()
        folder = os.path.dirname(reader.doc.path)
        self.app.close_reader("baska-bir-kayit")                             # Başka çizgi roman: okuyucu açık kalır
        self.assertTrue(reader.winfo_exists())
        self.app.close_reader(self.comic_id)
        self.assertIsNone(self.app.reader)
        self.app.data.delete_comic(self.comic_id)
        self.assertFalse(os.path.exists(folder))

    def test_toolbar_fits_into_a_narrow_window(self):
        reader = self.open_reader()
        for width, narrow in ((1500, False), (900, True), (1120, False)):
            reader.geometry(f"{width}x700+-30000+-30000")
            self.pump(lambda: reader.toolbar.winfo_width() == width)
            self.app.update()
            self.assertEqual(reader.fit_page_button.cget("text") == "", narrow)
            right_edge = reader.center_group.winfo_x() + reader.center_group.winfo_width()
            self.assertLessEqual(right_edge, reader.tools.winfo_x())
            self.assertGreaterEqual(reader.center_group.winfo_width(), reader.center_group.winfo_reqwidth())

    # ---- Kullanıcının eli: klavye, fare, tekerlek
    def says(self, reader):
        return reader.status_label.cget("text")

    def click(self, reader, x, times=1):
        """Gerçek fare olayları: hızlı art arda tıklanınca Tk ikinci basışı çift tık sayar."""
        for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>") * times:
            reader.canvas.event_generate(sequence, x=round(x), y=300)
        self.app.update()

    def test_keyboard(self):
        reader, keys = self.open_reader(), {}
        with mock.patch.object(reader, "bind", keys.__setitem__):
            reader._bind_keys()

        def press(*sequences, widget=reader.canvas):
            for sequence in sequences:
                keys[sequence](mock.Mock(widget=widget, keysym=sequence.strip("<>")))
            return reader.page
        self.assertEqual(press("<Left>"), 0)
        self.assertEqual(self.says(reader), "İlk sayfadasınız.")
        self.assertEqual(press("<Right>", "<space>", "<Next>", "<Prior>"), 2)
        self.assertEqual(press("<End>"), 4)                                  # Atlama: bulunulan sayfa yığına konur
        self.assertIn("tamamlandı", self.says(reader))
        self.assertEqual(press("<Right>"), 4)
        self.assertEqual((self.says(reader), reader.status_label.cget("text_color")), ("Son sayfadasınız.", config.PALETTES["kagit"]["muted"]))
        self.assertEqual(press("<BackSpace>"), 2)
        self.assertEqual(press("<BackSpace>"), 2)
        self.assertIn("Geri dönülecek sayfa yok", self.says(reader))
        self.assertEqual(press("<Home>"), 0)
        press("<plus>")
        self.assertEqual((reader.zoom, reader.zoom_label.cget("text")), (1.25, "%125"))
        press("<minus>", "<minus>")
        self.assertEqual(reader.zoom, .8)
        press("<Key-0>")
        self.assertEqual(reader.zoom, 1.0)
        for _press in range(12):
            press("<minus>")
        self.assertEqual(reader.zoom, .5)                                    # En küçüğü
        box = reader.page_entry._entry
        self.assertEqual(press("<Right>", "<End>", "<space>", widget=box), 0)          # Sayfa numarası yazılırken tuşlar sayfayı çevirmez
        self.assertEqual(press("<Next>", widget=box), 1)

    def test_page_box_and_slider(self):
        reader = self.open_reader()
        with mock.patch.object(reader, "bell") as bell:
            for text, page in (("4", 3), ("0", 3), ("6", 3), ("üç", 3), ("²", 3), ("", 3), (" 2 ", 1)):
                reader.page_entry.delete(0, "end")
                reader.page_entry.insert(0, text)
                reader._on_page_entry()
                self.assertEqual((reader.page, reader.page_entry.get()), (page, str(page + 1)))
        self.assertEqual(bell.call_count, 5)
        self.assertEqual(reader.jumps.to_list(), [0, 3])                     # En üstte (sonda) son atlanılan yer
        reader._on_slider(3.2)
        reader._on_slider(4.9)                                               # Çubuk hâlâ sürükleniyor: yalnızca son yer sayılır
        self.pump(lambda: reader.page == 4)
        self.assertEqual(reader.jumps.to_list(), [0, 3, 1])
        reader.go_back()
        self.assertEqual((reader.page, self.says(reader)), (1, "Geri dönüldü: sayfa 2  ·  geçmişte 2 atlama kaldı"))

    def test_clicking_the_page(self):
        reader = self.open_reader()
        self.app.update()
        width = reader.canvas.winfo_width()
        self.click(reader, width - 10)
        self.assertEqual(reader.page, 1)
        self.click(reader, 10)
        self.assertEqual(reader.page, 0)
        reader._on_press(mouse(width - 10, 300))                             # Kenardan tutup sürüklemek sayfa çevirmez
        reader._on_drag(mouse(width - 60, 300))
        reader._on_release(mouse(width - 60, 300))
        self.assertEqual(reader.page, 0)
        self.click(reader, width - 10, times=3)                              # Hızlı tıklamak sayfa çevirmeye devam eder
        self.assertEqual((reader.page, reader.fit_mode), (3, "page"))
        self.click(reader, width / 2, times=2)                               # Ortaya çift tıklamak: genişliğe sığdır
        self.assertEqual((reader.page, reader.fit_mode), (3, "width"))
        self.pump(lambda: self.shows(reader, 3))
        self.click(reader, width / 2 + 9, times=2)
        self.assertEqual(reader.fit_mode, "page")

    def test_arrows_follow_the_mouse(self):
        reader, paper = self.open_reader(), config.PALETTES["kagit"]
        self.app.update()

        def looks():
            return reader.canvas.cget("cursor"), reader.prev_arrow.cget("fg_color") == paper["maroon"], reader.next_arrow.cget("fg_color") == paper["maroon"]

        def move(x):
            reader.canvas.event_generate("<Motion>", x=round(x), y=300)
            return looks()
        right = reader.canvas.winfo_width() - 10
        self.assertEqual(move(right), ("hand2", False, True))
        with mock.patch.object(reader.next_arrow, "configure") as configure:
            move(right - 5)
        configure.assert_not_called()                                        # Değişen bir şey yok: yeniden çizilmez
        self.assertEqual(move(right / 2), ("", False, False))
        self.assertEqual(move(10), ("hand2", False, False))                  # İlk sayfanın öncesi yok
        reader.go_to(4)
        self.assertEqual(move(12), ("hand2", True, False))
        reader.canvas.event_generate("<Leave>", x=12, y=-3)
        self.assertEqual(looks(), ("", False, False))
        reader.set_fit("width")
        self.assertEqual(move(right / 2), ("fleur", False, False))

    def test_wheel(self):
        reader = self.open_reader()
        self.app.update()
        down, up, turning = mouse(500, 300, delta=-120), mouse(500, 300, delta=120), mouse(500, 300, delta=120, state=4)
        reader._on_wheel(down)
        reader._on_wheel(down)                                               # Tek bir çevirişte sayfalar akıp gitmesin
        self.assertEqual(reader.page, 1)
        reader._last_wheel_turn = 0
        reader._on_wheel(up)
        self.assertEqual(reader.page, 0)
        reader._on_wheel(turning)                                            # Ctrl basılı: yakınlaştırır
        self.assertEqual(reader.zoom, 1.25)
        for animations in ("on", "off"):
            with self.subTest(animations):
                self.app.data.user["settings"]["animations"] = animations
                reader.set_fit("page")
                reader.set_fit("width")                                      # Uzun sayfa: tekerlek kaydırır, adımlar birikir
                self.pump(lambda: self.shows(reader, 0))
                top, bottom = reader.canvas.yview()
                self.assertEqual(top, 0)
                reader._on_wheel(down)
                reader._on_wheel(down)
                self.pump(lambda: not (reader.roll.motion and reader.roll.motion.running))
                self.assertAlmostEqual(reader.canvas.yview()[0], 2 * self.reader_window.WHEEL * bottom, places=2)
                self.assertEqual(reader.page, 0)
                reader._on_wheel(down)
                reader.next_page()                                           # Yeni sayfa baştan başlar, süren kayma onu itmez
                self.pump(lambda: self.shows(reader, 1))
                self.assertEqual(reader.canvas.yview()[0], 0)
                reader.prev_page()

    def test_fullscreen_and_escape(self):
        reader = self.open_reader()
        with mock.patch.object(reader, "attributes") as attributes:          # (gerçek tam ekran test sırasında ekranı kaplardı)
            reader.toggle_fullscreen()
            self.assertEqual([reader.toolbar.winfo_manager(), reader.bottom.winfo_manager()], ["", ""])
            self.assertIn("çıkmak için Esc", reader.page_pill.cget("text"))  # Çubuklar gizli: ipucu sayfanın altında yazar
            reader._on_escape()
            self.assertEqual([call.args for call in attributes.call_args_list], [("-fullscreen", True), ("-fullscreen", False)])
        self.app.update()
        self.assertEqual([reader.toolbar.winfo_manager(), reader.bottom.winfo_manager()], ["pack", "pack"])
        self.assertLess(reader.toolbar.winfo_y(), reader.area.winfo_y())
        self.assertLess(reader.area.winfo_y(), reader.bottom.winfo_y())
        self.assertEqual(reader.page_pill.cget("text").strip(), "1 / 5")
        reader._on_escape()                                                  # Tam ekranda değilken Esc okuyucuyu kapatır
        self.assertIsNone(self.app.reader)

    def message(self, reader):
        """Bozuk sayfanın yerindeki yazı; pencerenin görünen kısmında olmalı."""
        self.app.update()
        self.pump(lambda: reader._render_job is None)
        canvas = reader.canvas
        item = next(item for item in canvas.find_all() if canvas.type(item) == "text")
        left, top, right, bottom = canvas.bbox(item)
        self.assertGreaterEqual(min(left - canvas.canvasx(0), top - canvas.canvasy(0)), 0)
        self.assertLessEqual(bottom - canvas.canvasy(0), canvas.winfo_height())
        self.assertLessEqual(right - canvas.canvasx(0), canvas.winfo_width())
        return canvas.itemcget(item, "text")

    def test_broken_page_says_why(self):
        """Bozuk sayfanın yerinde nedeni yazar (önceki sayfa aşağı kaydırılmış olsa bile); okumaya sonraki sayfadan devam edilir."""
        comic, _ = self.app.data.add_comic({"title": "Bozuk Sayfalı"}, [os.path.join(self.images, f"{n}.png") for n in range(1, 6)])
        self.comic_id, folder = comic["id"], self.app.data.comic_file_path(comic)
        with open(os.path.join(folder, "002.png"), "wb") as handle:
            handle.write(b"resim degil")
        with open(os.path.join(folder, "004.png"), "r+b") as handle:         # Başı sağlam, sonu yok
            handle.truncate(os.path.getsize(handle.name) // 2)
        for press in (False, True):
            with self.subTest(press=press):
                if press:
                    self.open_press()
                with mock.patch.object(page_press, "start", lambda: None):
                    reader = self.open_reader()
                self.app.update()                                            # Pencere ekrana geldi
                reader.set_fit("width")
                self.pump(lambda: self.shows(reader, 0))
                reader.canvas.yview_moveto(1)
                self.assertGreater(reader.canvas.canvasy(0), 100)
                reader.next_page()
                self.assertIn("2. sayfa okunamadı", self.message(reader))
                self.assertFalse(reader.vbar.winfo_manager())
                reader.next_page()
                self.pump(lambda: self.shows(reader, 2))
                self.assertEqual((reader.canvas.yview()[0], reader.vbar.winfo_manager()), (0, "grid"))
                reader.next_page()
                self.assertIn("4. sayfa okunamadı", self.message(reader))
                reader.set_fit("page")
                self.assertIn("4. sayfa okunamadı", self.message(reader))
                self.assertTrue(reader.next_arrow.winfo_manager())
                reader.next_page()
                self.pump(lambda: self.shows(reader, 4))
                self.assertEqual(self.app.data.reading_record(self.comic_id)["status"], "okundu")

    def test_single_page_comic(self):
        comic, _ = self.app.data.add_comic({"title": "Tek Sayfa"}, [os.path.join(self.images, "1.png")])
        self.comic_id = comic["id"]
        reader = self.open_reader()
        self.assertIsNone(reader.slider)
        self.pump(lambda: "tamamlandı" in self.says(reader))                 # Açılır açılmaz son sayfadadır
        self.assertEqual(self.app.data.reading_record(self.comic_id)["status"], "okundu")
        reader.next_page()
        self.assertEqual(self.says(reader), "Son sayfadasınız.")
        reader.prev_page()
        self.assertEqual(self.says(reader), "İlk sayfadasınız.")

    def test_comic_that_cannot_be_opened(self):
        with mock.patch("app.ui.main_window.messagebox") as box:
            self.app.open_reader("batman-1")                                 # Hazır kayıt: dosyası yok
            box.showinfo.assert_called_once()
            with open(self.app.data.comic_file_path(self.app.data.get_comic(self.comic_id)), "wb") as handle:
                handle.write(b"pdf degil")
            self.app.open_reader(self.comic_id)
            self.assertIn("bozuk", box.showerror.call_args.args[1])
        self.assertIsNone(self.app.reader)

    def test_looking_at_a_comic_prepares_its_page(self):
        path = self.app.data.comic_file_path(self.app.data.get_comic(self.comic_id))
        self.app.data.update_reading_progress(self.comic_id, 3, 5)
        with mock.patch.object(page_press, "order", wraps=page_press.order) as order:
            self.app.expect_reader(self.comic_id)                            # Matbaa kapalı: bir şey ısmarlanmaz
            order.assert_not_called()
            self.open_press()
            self.app.expect_reader("batman-1")
            order.assert_not_called()
            self.app.expect_reader(self.comic_id)
            order.assert_called_once_with(path, 2, 1)                        # Kaldığı sayfa

    def test_colors_stay_while_the_main_window_moves_on(self):
        """Bölümlerin renk takımı ortak sözlüğü değiştirir; açık okuyucu bundan etkilenmemeli."""
        reader, paper = self.open_reader(), config.PALETTES["kagit"]
        self.app.data.user["settings"]["animations"] = "off"
        self.app.show_page("arcade")
        try:
            self.assertNotEqual(config.COLORS["panel"], paper["panel"])
            reader.next_page()
            reader._point_at("next")
            self.assertEqual(reader.fit_page_button.cget("fg_color"), paper["panel"])
            self.assertEqual((reader.prev_arrow.cget("fg_color"), reader.next_arrow.cget("fg_color")), (paper["panel"], paper["maroon"]))
            self.assertEqual(reader.status_label.cget("text_color"), paper["muted"])
        finally:
            self.app.show_page("dashboard")


def load_tests(loader, tests, _pattern):
    """Ekran (Tk) yoksa pencere testleri atlanır; ReaderFiles yalnızca ortak hazırlıktır."""
    try:
        tk.Tk().destroy()
        cases = (PagePressTests, ReaderWindowTests)
    except tk.TclError:
        cases = (PagePressTests,)
    return unittest.TestSuite(loader.loadTestsFromTestCase(case) for case in cases)


if __name__ == "__main__":
    unittest.main()
