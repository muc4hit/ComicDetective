"""
test_performance.py — Hızlandırma testleri: önbellekler doğru sonucu veriyor mu, veri değişince
sayfalar yenileniyor mu?
"""

import gc
import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

import testenv
import customtkinter as ctk
from PIL import Image, ImageTk

from app import config
from app.core import images
from app.core.data_manager import DataManager
from app.ui import performance
from app.ui.performance import CallbackSet
from app.ui.widgets import BasePage


class CallbackSetTests(unittest.TestCase):

    def test_behaves_like_the_list_it_replaces(self):
        items = CallbackSet(["a", "b"])
        items.append("c")
        items.remove("b")
        self.assertEqual(list(items), ["a", "c"])            # Ekleme sırası korunur
        with self.assertRaises(ValueError):                  # list.remove ile aynı hata
            items.remove("yok")

    def test_items_may_be_removed_while_looping(self):
        items = CallbackSet(range(5))
        for item in items:
            items.remove(item)
        self.assertEqual(list(items), [])


class DestroyTests(unittest.TestCase):

    def test_timers_of_removed_parts_are_cancelled(self):
        performance.enable()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        box = tk.Frame(root)
        inner = tk.Frame(box)
        kept = root.after(60_000, print)
        for part in (box, inner):
            part.after(60_000, print)
            part.after_idle(print)
        box.destroy()
        self.assertEqual(root.tk.splitlist(root.tk.call("after", "info")), (kept,))


class FinalizerTests(unittest.TestCase):

    def test_pictures_dropped_in_the_background_wait_for_the_window(self):
        """Python'un temizliği yan iş parçacığına denk gelirse iş parçacığı Tk'yi beklemez; resimleri arayüz siler."""
        performance.enable()
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()

        def names():
            return set(root.tk.splitlist(root.tk.call("image", "names")))
        before = names()
        gc.collect()
        gc.disable()
        self.addCleanup(gc.enable)
        for _number in range(3):                             # Kendini gösteren nesne: yalnızca gc temizler
            page = [ImageTk.PhotoImage(Image.new("RGB", (4, 4)), master=root)]
            page.append(page)
        del page
        self.assertEqual(len(names() - before), 3)
        began = time.perf_counter()
        cleaner = threading.Thread(target=gc.collect)
        cleaner.start()
        cleaner.join()
        self.assertLess(time.perf_counter() - began, .9)
        self.assertEqual(len(names() - before), 3)           # Sırada bekliyorlar
        last = ImageTk.PhotoImage(Image.new("RGB", (4, 4)), master=root)
        del last                                             # Arayüz bir resim bırakınca sıradakileri de siler
        self.assertEqual(names(), before)


class FlatPartTests(unittest.TestCase):
    """Köşesiz parçaların arkasındaki tuval gizlenir; köşe geri istenirse geri gelir."""

    @classmethod
    def setUpClass(cls):
        performance.enable()
        cls.root = ctk.CTk()
        cls.root.attributes("-alpha", 0.0)
        cls.root.attributes("-toolwindow", True)
        cls.root.geometry("300x200+-30000+-30000")
        cls.root.deiconify()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def test_canvas_comes_back_with_round_corners(self):
        for kind in (ctk.CTkFrame, ctk.CTkLabel):
            with self.subTest(kind.__name__):
                part = kind(self.root, corner_radius=0, fg_color="#102030", width=80, height=40)
                part.pack()
                self.root.update()
                self.assertFalse(part._canvas.winfo_ismapped())
                self.assertEqual(tk.Misc.cget(part, "bg"), "#102030")
                self.assertEqual((part.winfo_width(), part.winfo_height()), (80, 40))
                part.configure(corner_radius=10)
                self.root.update()
                self.assertTrue(part._canvas.winfo_ismapped())
                self.assertTrue(part._canvas.find_all())
                part.configure(corner_radius=0)
                self.root.update()
                self.assertFalse(part._canvas.winfo_ismapped())
                part.destroy()

    def test_hidden_canvas_loses_no_clicks(self):
        heard = []
        frame = ctk.CTkFrame(self.root, corner_radius=0, width=80, height=40)
        label = ctk.CTkLabel(self.root, corner_radius=0, text="Etiket", fg_color="#102030")
        for part in (frame, label):
            part.pack()
            part.bind("<Button-1>", lambda _e, p=part: heard.append(p))
        self.root.update()
        label.configure(font=ctk.CTkFont(size=20))                       # Yazı tipi değişince tuval geri gelmez
        self.root.update()
        self.assertFalse(label._canvas.winfo_ismapped())
        for part in (frame, label):
            part.event_generate("<Button-1>", x=2, y=2)
        self.assertEqual(heard, [frame, label])
        with self.assertRaises(ValueError):
            frame.bind("<Button-1>", print, add=False)
        frame.destroy()
        label.destroy()


class DiskCacheTests(unittest.TestCase):

    def setUp(self):
        self.calls = 0
        patcher = mock.patch.dict(images._pil_cache, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.key = ("test", self.id())
        self.path = images._disk_path(self.key)
        self.addCleanup(lambda: os.path.exists(self.path) and os.remove(self.path))

    def make(self):
        self.calls += 1
        return Image.new("RGB", (20, 30), (200, 40, 40))

    def test_cache_lives_in_the_data_folder(self):
        self.assertTrue(self.path.startswith(os.path.abspath(testenv.TEMP_DIR)) or
                        self.path.startswith(testenv.TEMP_DIR))
        self.assertTrue(self.path.startswith(config.CACHE_DIR))

    def test_second_launch_reads_the_small_copy(self):
        images.disk_cached(self.key, self.make)
        images._pil_cache.clear()                            # Program yeniden açılmış gibi
        again = images.disk_cached(self.key, self.make)
        self.assertEqual(self.calls, 1)
        self.assertEqual(again.size, (20, 30))

    def test_broken_copy_is_rebuilt(self):
        os.makedirs(config.CACHE_DIR, exist_ok=True)
        with open(self.path, "wb") as broken:
            broken.write(b"bozuk")
        self.assertEqual(images.disk_cached(self.key, self.make).size, (20, 30))
        self.assertEqual(self.calls, 1)

    def test_only_the_newest_copies_are_kept(self):
        with tempfile.TemporaryDirectory(dir=testenv.TEMP_DIR) as folder, mock.patch.object(config, "CACHE_DIR", folder):
            os.mkdir(os.path.join(folder, "klasor"))
            for number in range(805):
                path = os.path.join(folder, f"{number}.jpg")
                open(path, "wb").close()
                os.utime(path, (1000 + number, 1000 + number))
            images._prune_cache()
            self.assertEqual(set(os.listdir(folder)), {"klasor", *(f"{number}.jpg" for number in range(5, 805))})

    def test_portraits_are_prepared_beside_the_window(self):
        """İlk açılış: portrelerin küçük kopyaları yan iş parçacığında hazırlanır; bozuk bir kayıt ötekileri durdurmaz."""
        people = [{"id": "ilk", "name": "İlk", "universe": "DC"}, {"id": "bozuk"}, {"id": "son", "name": "Son", "universe": "Marvel"}]
        with tempfile.TemporaryDirectory(dir=testenv.TEMP_DIR) as folder, mock.patch.object(config, "CACHE_DIR", folder):
            images.warm_up(people).join(30)
            for person in (people[0], people[2]):
                self.assertTrue(os.path.isfile(images._disk_path(images._face_key(person, None, 0))))
            count = len(os.listdir(folder))
            images._pil_cache.clear()
            with mock.patch.object(images, "_avatar_face") as draw:      # İkinci açılış: hepsi hazır
                images.warm_up([people[0], people[2]]).join(30)
            draw.assert_not_called()
            self.assertEqual(len(os.listdir(folder)), count)

    def test_unreadable_source_is_not_stored(self):
        self.assertIsNone(images.disk_cached(self.key, lambda: None))
        self.assertFalse(os.path.exists(self.path))
        self.assertNotIn(self.key, images._pil_cache)


class VersionTests(unittest.TestCase):

    def setUp(self):
        testenv.fresh_db()
        self.data = DataManager()

    def test_version_changes_only_when_data_changes(self):
        before = self.data.version
        self.data.get_character("batman")
        self.data.search_characters("man") if hasattr(self.data, "search_characters") else None
        self.assertEqual(self.data.version, before)
        self.data.toggle_favorite_character("batman")
        self.assertNotEqual(self.data.version, before)

    def test_page_is_rebuilt_after_a_change(self):
        page = BasePage.__new__(BasePage)                    # Pencere gerekmez: yalnızca sürüm karşılaştırması
        page.data, page._shown_state = self.data, None
        self.assertFalse(page.is_current("filtre"))
        page.mark_current("filtre")
        self.assertTrue(page.is_current("filtre"))
        self.assertFalse(page.is_current("başka filtre"))
        self.data.toggle_favorite_character("batman")
        self.assertFalse(page.is_current("filtre"))


if __name__ == "__main__":
    unittest.main()