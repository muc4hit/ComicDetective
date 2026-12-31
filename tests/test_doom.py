"""
Gizli Doom sayfası (easter egg) testleri.

  • Glitch yazısı: televizyondaki ad hiçbir zaman okunamaz, uzunluk sabit kalır
  • Intro kuyruğu (QUEUE): videolar doğal dosya adı sırasıyla, yalnızca video dosyaları
  • Doom'un ağı (GRAPH) ve bilgi sözlükleri (DICTIONARY)
  • Afiş yuvaları: kullanıcının kendi maske / kale görseli (geçersiz dosya reddedilir)
  • Arayüz: intro → Doom teması (STACK push), başka sayfaya geçince eski tema (pop),
    arşive yükleme ve yalnızca kullanıcının yüklediğini silme
  • Intro videosu sahte bir oynatıcıyla (ses çalmadan): sıra, bozuk dosyalar, geçme, program kapanırken susma
  • Fare: afişteki görsel yuvaları, zaman çizelgesi
"""

import os
import random
import shutil
import sys
import time
import tkinter as tk
import unittest
from tkinter import messagebox
from unittest import mock

from testenv import TEMP_DIR, fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app import config  # noqa: E402
from app.core import doom_lore  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402
from hidden_app import HiddenAppTests, mouse, written  # noqa: E402
from test_collection import make_test_comic  # noqa: E402


class GlitchTextTests(unittest.TestCase):
    def test_name_is_never_readable(self):
        rng = random.Random(1)
        text = doom_lore.glitch_text(rng)
        for _ in range(2000):
            if rng.random() < 0.2:
                text = doom_lore.glitch_text(rng, ghost_chance=1.0)
            else:
                text = doom_lore.mutate_text(text, rng, 3)
            self.assertEqual(len(text), doom_lore.GLITCH_LENGTH)       # Menü genişliği titremesin
            self.assertNotIn("DOOM", text)
            self.assertLessEqual(text.count("O"), 1)                  # En fazla tek "hayalet" harf

    def test_ghost_letter_appears_alone(self):
        rng = random.Random(5)
        texts = [doom_lore.glitch_text(rng, ghost_chance=1.0) for _ in range(200)]
        self.assertTrue(any("O" in t for t in texts))                 # Ara sıra bir harf belirir


class IntroQueueTests(unittest.TestCase):
    def setUp(self):
        self.folder = os.path.join(TEMP_DIR, "intro_test")
        shutil.rmtree(self.folder, ignore_errors=True)
        os.makedirs(self.folder)
        for name in ("10_son.mp4", "2_kale.MP4", "1_giris.mkv", "notlar.txt", "kapak.png"):
            with open(os.path.join(self.folder, name), "wb") as handle:
                handle.write(b"x")

    def test_fifo_in_natural_order(self):
        queue = doom_lore.intro_queue(self.folder)
        order = []
        while not queue.is_empty():
            order.append(os.path.basename(queue.dequeue()))             # [QUEUE] ilk eklenen ilk çıkar
        self.assertEqual(order, ["1_giris.mkv", "2_kale.MP4", "10_son.mp4"])

    def test_missing_folder_is_empty(self):
        self.assertTrue(doom_lore.intro_queue(os.path.join(self.folder, "yok")).is_empty())

    def test_folder_is_created_empty(self):
        shutil.rmtree(config.DOOM_INTRO_DIR, ignore_errors=True)
        config.ensure_folders()
        self.assertEqual(os.listdir(config.DOOM_INTRO_DIR), [])


class DoomLoreTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def test_network_from_graph(self):
        network = doom_lore.doom_network(self.dm)
        ids = [char_id for char_id, _rel, _note in network]
        self.assertIn("iron-man", ids)
        self.assertIn("doctor-strange", ids)
        self.assertEqual(len(ids), self.dm.graph.degree(doom_lore.DOOM_ID))
        for char_id, rel, _note in network:
            self.assertIsNotNone(self.dm.get_character(char_id))
            self.assertIn(rel, config.RELATION_TYPES)
        kinds = [rel for _c, rel, _n in network]
        self.assertEqual(kinds, sorted(kinds, key=lambda r: {"dusman": 0, "rakip": 1, "ortak": 2}.get(r, 3)))

    def test_timeline_dictionary(self):
        years = doom_lore.timeline_years()
        self.assertEqual(years, sorted(years))
        self.assertEqual((years[0], years[-1]), (1962, 2026))
        for year in years:
            title, desc, kind = doom_lore.timeline_entry(year)
            self.assertTrue(title and desc)
            self.assertIn(kind, ("cizgi", "film"))
            self.assertTrue(doom_lore.reading_for(year))
        self.assertIsNone(doom_lore.timeline_entry(1900))

    def test_film_facts(self):
        self.assertEqual(doom_lore.FILM_INFO["Doctor Doom"], "Robert Downey Jr.")
        self.assertIn("2026", doom_lore.FILM_INFO["Vizyon"])
        self.assertEqual(doom_lore.FILM_CAST["Robert Downey Jr."], "Victor von Doom")
        self.assertIn("1962", doom_lore.DOOM_FILE["İlk görünüş"])

    def test_archive_lists_uploaded_doom_comics(self):
        self.assertEqual(doom_lore.doom_comics(self.dm), [])
        comic_id = make_test_comic(self.dm, "Latveria Notları")
        self.dm.update_comic(comic_id, {"title": "Latveria Notları", "characters": "Doctor Doom",
                                        "universe": "Marvel"})
        self.assertEqual([c["id"] for c in doom_lore.doom_comics(self.dm)], [comic_id])
        self.assertTrue(self.dm.can_edit_comic(comic_id))


def make_png(path, color=(30, 120, 70), size=(64, 48)):
    """Test için düz renkli küçük bir görsel üretir (internetten görsel indirilmez)."""
    from PIL import Image
    Image.new("RGB", size, color).save(path)
    return path


class BannerImageTests(unittest.TestCase):
    """Üst afişteki maske / kale yuvalarına kullanıcının kendi görselini koyması."""

    def setUp(self):
        fresh_db()
        self.dm = DataManager()
        shutil.rmtree(config.DOOM_IMAGES_DIR, ignore_errors=True)
        self.src = os.path.join(TEMP_DIR, "banner_src")
        shutil.rmtree(self.src, ignore_errors=True)
        os.makedirs(self.src)

    def test_folder_is_created_empty(self):
        config.ensure_folders()
        self.assertEqual(os.listdir(config.DOOM_IMAGES_DIR), [])

    def test_set_replace_and_remove(self):
        self.assertIsNone(doom_lore.banner_image("kale"))
        png = make_png(os.path.join(self.src, "sahne.png"))
        target = doom_lore.set_banner_image("kale", png)
        self.assertEqual(os.path.basename(target), "kale.png")
        self.assertEqual(doom_lore.banner_image("kale"), target)
        self.assertTrue(os.path.isfile(png))                       # Kaynak dosyaya dokunulmaz
        # Farklı uzantıyla değiştirince eski dosya silinir (yuvada tek görsel kalır)
        jpg = make_png(os.path.join(self.src, "yeni.jpg"), color=(10, 10, 10))
        doom_lore.set_banner_image("kale", jpg)
        self.assertEqual(os.path.basename(doom_lore.banner_image("kale")), "kale.jpg")
        self.assertFalse(os.path.exists(os.path.join(config.DOOM_IMAGES_DIR, "kale.png")))
        doom_lore.remove_banner_image("kale")
        self.assertIsNone(doom_lore.banner_image("kale"))

    def test_invalid_files_rejected(self):
        broken = os.path.join(self.src, "bozuk.png")
        with open(broken, "wb") as handle:
            handle.write(b"bu bir resim degil")
        with self.assertRaises(ValueError):
            doom_lore.set_banner_image("maske", broken)
        with self.assertRaises(ValueError):
            doom_lore.set_banner_image("maske", os.path.join(self.src, "yok.png"))
        with self.assertRaises(ValueError):
            doom_lore.set_banner_image("tavan", make_png(os.path.join(self.src, "a.png")))
        self.assertIsNone(doom_lore.banner_image("maske"))

    def test_mask_falls_back_to_doom_portrait(self):
        self.assertIsNone(doom_lore.banner_image("maske", self.dm))   # Portre yok -> çizilmiş maske
        os.makedirs(config.CHARACTER_IMG_DIR, exist_ok=True)
        portrait = make_png(os.path.join(config.CHARACTER_IMG_DIR, doom_lore.DOOM_ID + ".png"))
        try:
            self.assertEqual(doom_lore.banner_image("maske", self.dm), portrait)
            self.assertIsNone(doom_lore.banner_image("maske"))         # data verilmezse yalnızca yuva
            doom_lore.remove_banner_image("maske")                    # Portreye dokunmaz
            self.assertTrue(os.path.isfile(portrait))
        finally:
            os.remove(portrait)


def tk_available():
    try:
        root = tk.Tk()
        root.destroy()
        return True
    except tk.TclError:
        return False


@unittest.skipUnless(tk_available(), "Ekran (Tk) yok; arayüz testi atlandı")
class DoomPageUITest(unittest.TestCase):
    def setUp(self):
        fresh_db()
        shutil.rmtree(config.DOOM_IMAGES_DIR, ignore_errors=True)
        self.errors = []
        self._askyesno = messagebox.askyesno
        messagebox.askyesno = lambda *a, **k: True
        from app.ui.main_window import MainWindow
        self.app = MainWindow(DataManager())
        self.app.report_callback_exception = lambda *exc: self.errors.append(exc[1])
        self.app.attributes("-alpha", 0.0)
        if sys.platform == "win32":
            self.app.attributes("-toolwindow", True)
        self.app.geometry("1440x880+-30000+-30000")
        self.app.update()

    def tearDown(self):
        messagebox.askyesno = self._askyesno
        self.app.destroy()
        # Görsel önbelleğindeki resimler bu pencerenin Tk yorumlayıcısına bağlıdır; sonraki
        # testler yeni bir pencere açtığında eski resimler geçersiz olur ("pyimage doesn't exist").
        from app.core import images
        images._ctk_cache.clear()
        images.clear_cache()

    def pump(self, seconds=0.3):
        end = time.time() + seconds
        while time.time() < end:
            self.app.update()
            time.sleep(0.01)

    def wait_flight(self):
        """Odadan bölüme kamera uçuşu bitene kadar bekler."""
        end = time.time() + 8
        while self.app._flight is not None and time.time() < end:
            self.pump(0.05)

    def test_secret_entry_intro_theme_and_archive(self):
        app = self.app
        self.assertEqual(app.current_key, "room")
        room = app.pages["room"]
        # 1) Bozuk televizyonun altındaki ad okunmaz ve sürekli değişir
        seen = set()
        for _ in range(8):
            self.pump(0.12)
            text = room.canvas.itemcget("bozuk_yazi", "text").strip()
            self.assertNotIn("DOOM", text)
            seen.add(text)
        self.assertGreater(len(seen), 3)

        # 2) Tıklama: intro (video yok -> çizim introsu), sayfa arkada kurulur
        # (Süre uzatılır: bilgisayar meşgulken intro, biz geçmeden kendiliğinden bitmesin)
        patcher = mock.patch("app.ui.doom_intro.GLITCH_SECONDS", 60)
        patcher.start()
        self.addCleanup(patcher.stop)
        room._open("doom")                                 # Kamera televizyona uçar, ardından intro başlar
        self.wait_flight()
        self.assertIsNotNone(app.intro)
        self.assertEqual(app.intro.mode, "glitch")
        self.assertEqual(app.current_key, "doom")
        self.pump(0.3)
        app.intro.skip()                                   # ESC / tıklama
        self.pump(0.2)
        self.assertIsNone(app.intro)

        # 3) Doom teması uygulandı; eski tema yığında (STACK)
        self.assertEqual(app.theme["name"], "doom")
        self.assertEqual(len(app.theme_stack), 1)
        self.assertEqual(app.theme_stack.peek()["name"], "default")
        self.assertEqual(str(app.page_container.cget("bg")), config.DOOM_COLORS["bg"])
        self.assertTrue(app.doom_bar.winfo_manager())       # Çıkış etiketi olan üst şerit
        self.assertIn("LATVERIA", app.title())

        page = app.pages["doom"]
        for tab in ("Victor von Doom", "Zaman Çizelgesi", "Doom Arşivi", "Doomsday 2026"):
            page.select_tab(tab)
            self.pump(0.2)
        self.assertEqual(len(page.network.nodes), app.data.graph.degree("doctor-doom"))
        page.timeline.select(1962)
        page.timeline.step(1)
        self.assertEqual(page.timeline.selected, 1964)

        # 4) Arşiv: kullanıcının yüklediği Doom çizgi romanı görünür ve silinebilir
        comic_id = make_test_comic(app.data, "Doom Defteri")
        app.data.update_comic(comic_id, {"title": "Doom Defteri", "characters": "Doctor Doom", "universe": "Marvel"})
        page.select_tab("Doom Arşivi")
        self.pump(0.2)
        self.assertIn(comic_id, page.cards)
        self.assertEqual(page.selected_comic, comic_id)
        page._delete(comic_id)
        self.pump(0.2)
        self.assertNotIn(comic_id, app.data.comics)
        self.assertNotIn(comic_id, page.cards)

        # 5) Başka sayfaya geçince eski tema geri gelir (POP)
        app.show_page("dashboard")
        self.pump(0.2)
        self.assertFalse(app.doom_bar.winfo_manager())
        self.assertEqual(app.theme["name"], "default")
        self.assertEqual(len(app.theme_stack), 0)
        self.assertNotEqual(str(app.page_container.cget("bg")), config.DOOM_COLORS["bg"])

        # 6) Doom sayfasında arayüz boyutu değişirse tema yığını şişmez
        app.open_doom(intro=False)
        self.pump(0.2)
        app.rebuild_pages()
        self.pump(0.2)
        self.assertEqual(app.theme["name"], "doom")
        self.assertEqual(len(app.theme_stack), 1)
        # 7) Afiş yuvaları: kullanıcının görseli eklenince sahne yeniden çizilir
        banner = app.pages["doom"].banner
        self.assertFalse(banner.slots["kale"][4])
        shutil.rmtree(config.DOOM_IMAGES_DIR, ignore_errors=True)
        doom_lore.set_banner_image("kale", make_png(os.path.join(TEMP_DIR, "ui_kale.png")))
        doom_lore.set_banner_image("maske", make_png(os.path.join(TEMP_DIR, "ui_maske.png")))
        banner.redraw()
        self.pump(0.2)
        self.assertTrue(banner.slots["kale"][4])
        self.assertTrue(banner.slots["maske"][4])
        network = app.pages["doom"].network                # Ağın ortasındaki Doom da aynı görseli kullanır
        self.assertEqual(len(network.photos), len(network.nodes) + 1)
        doom_lore.remove_banner_image("kale")
        doom_lore.remove_banner_image("maske")
        banner.redraw()
        self.pump(0.1)
        self.assertFalse(banner.slots["kale"][4])
        self.assertEqual(len(network.photos), len(network.nodes))   # Görsel kalkınca çizilmiş maske
        self.assertEqual(self.errors, [])


class FakePlayer:
    """Sessiz oynatıcı. Dosyanın adına göre davranır: "bozuk" açılmaz, "hatali" kare vermez, "takilan" hep bekletir,
    ötekiler birkaç kare gösterip biter. Kapanması, gerçeği gibi zaman alır."""

    log, frames, closing_takes = [], 3, .1

    def __init__(self, path, ff_opts=None):
        self.name, self.size, self.shown = os.path.basename(path).split(".")[0], (160, 90), 0
        if "bozuk" in self.name:
            raise OSError("açılmıyor")
        self.log.append(("aç", self.name))

    def get_frame(self):
        if "hatali" in self.name:
            raise RuntimeError("çözülemedi")
        if "takilan" in self.name:
            return None, 0.0
        self.shown += 1
        if self.shown > self.frames:
            return None, "eof"
        return (mock.Mock(get_size=lambda size=self.size: size, to_bytearray=lambda size=self.size: [b"\x40" * size[0] * size[1] * 3]), 0), .01

    def set_size(self, width, height):
        self.size = width, height

    def set_pause(self, _on):
        self.log.append(("sus", self.name))

    def close_player(self):
        time.sleep(self.closing_takes)
        self.log.append(("kapan", self.name))


class IntroVideoTests(HiddenAppTests):
    """Intro videosu: kareler pencereye basılır, biri bitince sıradaki başlar, sonunda sayfa açılır."""

    def setUp(self):
        super().setUp()
        from app.ui import doom_intro
        self.module, self.folder, self.done = doom_intro, os.path.join(TEMP_DIR, "intro_video"), mock.Mock()
        shutil.rmtree(self.folder, ignore_errors=True)
        os.makedirs(self.folder)
        for target, name, value in ((FakePlayer, "log", []), (doom_intro, "OUTRO_SECONDS", .05), (doom_intro, "STALL_SECONDS", .1),
                                    (doom_lore, "video_support", lambda: True)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.dict(sys.modules, {"ffpyplayer": mock.Mock(), "ffpyplayer.player": mock.Mock(MediaPlayer=FakePlayer)})
        patch.start()
        self.addCleanup(patch.stop)

    def play(self, *names):
        for name in names:
            with open(os.path.join(self.folder, name + ".mp4"), "wb") as handle:
                handle.write(b"x")
        intro = self.module.DoomIntro(self.app, self.done, self.folder)
        self.addCleanup(intro.finish)
        self.app.update()
        intro.begin()
        return intro

    def closed(self):
        self.module.DoomIntro.closing.join(5)
        return FakePlayer.log

    def test_videos_play_one_after_another(self):
        from app.ui import animation
        intro = self.play("1_giris", "2_kale")
        self.assertTrue(animation.held())        # arkadaki sayfanın ışıkları bekler
        self.pump(lambda: self.done.called)
        self.done.assert_called_once()
        self.assertFalse(animation.held())
        self.assertFalse(intro.canvas.winfo_exists())
        self.assertEqual(self.closed(), [(what, name) for name in ("1_giris", "2_kale") for what in ("aç", "sus", "kapan")])

    def test_unplayable_videos_are_skipped(self):
        with mock.patch.object(self.module, "log") as log:
            self.play("1_bozuk", "2_hatali", "3_takilan", "4_son")
            self.pump(lambda: self.done.called)
        self.assertEqual(log.warning.call_count, 3)
        self.assertEqual([name for what, name in self.closed() if what == "aç"], ["2_hatali", "3_takilan", "4_son"])

    def test_the_picture_fits_the_window(self):
        with mock.patch.object(FakePlayer, "frames", 10 ** 6):
            intro = self.play("1_giris")
            self.pump(lambda: intro.player and intro.player.shown > 3)
            w, h = intro._size()
            self.assertEqual(intro.target, (w // 2 * 2, w * 9 // 16 // 2 * 2) if w * 9 < h * 16 else (h * 16 // 9 // 2 * 2, h // 2 * 2))
            self.assertEqual(intro.frame.size, intro.target)
            left, top = intro._corner()
            self.assertTrue(left == 0 or top == 0)
            self.assertEqual(intro.canvas.itemcget(intro.hint, "text"), "ESC · GEÇ")
            intro.video_start -= 4               # ipucu birkaç saniye sonra kaybolur
            self.pump(lambda: intro.canvas.itemcget(intro.hint, "state") == "hidden")
            intro._on_resize()
            self.assertIsNone(intro.target)
            self.pump(lambda: intro.target)
            intro._settle()                      # üstüne bir şey çizilecekse son kare Tk'ye verilir
            self.assertTrue(intro.canvas.find_withtag("kare"))
            with mock.patch.object(self.module.Painter, "available", False):
                intro.canvas.delete("kare")
                self.pump(lambda: intro.canvas.find_withtag("kare"))

    def test_skipping_does_not_wait_for_the_player(self):
        with mock.patch.object(FakePlayer, "frames", 10 ** 6), mock.patch.object(FakePlayer, "closing_takes", .5):
            intro = self.play("1_giris")
            self.pump(lambda: intro.player and intro.player.shown > 1)
            started = time.perf_counter()
            intro.skip()
            self.assertLess(time.perf_counter() - started, .25)
            self.done.assert_called_once()
            self.assertNotIn(("kapan", "1_giris"), FakePlayer.log)
            self.assertIn(("kapan", "1_giris"), self.closed())
            intro.skip()                         # ikinci kez basmak bir şey yapmaz
            self.done.assert_called_once()

    def test_without_a_video_the_drawn_intro_plays(self):
        with mock.patch.object(self.module, "GLITCH_SECONDS", 2.2):
            intro = self.play()
            self.assertEqual(intro.mode, "glitch")
            self.assertTrue(any("Intro videosu bulunamadı" in text for text in written(intro.canvas)))
            intro._on_resize()
            for second in (.5, 1.3, 2.1):        # karanlıkta parazit, maske ve yazı, yeşil parlama
                intro.start = time.perf_counter() - second
                intro.canvas.after_cancel(intro.job)
                intro._glitch_step()
            self.assertEqual(intro.canvas.itemcget(intro.flash, "state"), "normal")
            self.pump(lambda: self.done.called)


class IntroClosingTests(HiddenAppTests):
    @classmethod
    def tearDownClass(cls):
        """Pencereyi testin kendisi kapatır."""

    def test_the_sound_stops_when_the_program_closes(self):
        from app.ui.doom_intro import DoomIntro
        done, player = mock.Mock(), mock.Mock()
        self.app.intro = DoomIntro(self.app, done, TEMP_DIR)
        self.app.intro.player = player
        self.app.destroy()
        DoomIntro.closing.join(5)
        player.close_player.assert_called_once()
        done.assert_not_called()                 # sayfa artık yok

    def tearDown(self):
        self.assertEqual(self.errors, [])


class DoomMouseTests(HiddenAppTests):
    """Doom sayfasında fare: afişteki görsel yuvaları, zaman çizelgesi, arşivin pencereleri."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(config.DOOM_IMAGES_DIR, ignore_errors=True)
        self.settings(animations="off")
        self.app.open_doom(intro=False)
        self.app.update()
        self.page = self.app.pages["doom"]
        self.page.banner.redraw()

    def slot(self, name):
        x0, y0, x1, y1, _filled = self.page.banner.slots[name]
        return mouse((x0 + x1) / 2, (y0 + y1) / 2)

    def test_pictures_of_the_banner(self):
        banner, png = self.page.banner, make_png(os.path.join(TEMP_DIR, "fare_kale.png"))
        banner._on_motion(self.slot("kale"))
        self.assertEqual(banner.cget("cursor"), "hand2")
        banner._on_motion(mouse(-1, -1))
        self.assertEqual(banner.cget("cursor"), "")
        module = "app.ui.pages.doom_page."
        with mock.patch(module + "filedialog.askopenfilename", side_effect=["", os.path.join(TEMP_DIR, "yok.png"), png]), \
                mock.patch(module + "messagebox.showerror") as error:
            banner._on_click(mouse(-1, -1))      # yuvaların dışı
            banner._on_click(self.slot("kale"))  # vazgeçti
            self.assertFalse(banner.slots["kale"][4] or error.called)
            banner._on_click(self.slot("kale"))  # açılmayan dosya
            error.assert_called_once()
            banner._on_click(self.slot("kale"))
        self.assertTrue(banner.slots["kale"][4])
        label = banner.hints["kale"][0]
        self.assertEqual(banner.itemcget(label, "state"), "hidden")
        banner._on_motion(self.slot("kale"))     # üstüne gelince "Değiştir · Kaldır"
        self.assertEqual(banner.itemcget(label, "state"), "normal")
        with mock.patch(module + "messagebox.askyesno", side_effect=[False, True]):
            banner._on_right_click(self.slot("maske"))       # boş yuva: sorulmaz
            banner._on_right_click(self.slot("kale"))
            self.assertTrue(banner.slots["kale"][4])
            banner._on_right_click(self.slot("kale"))
        self.assertFalse(banner.slots["kale"][4])

    def test_lightning_and_the_laws(self):
        """Afişin saati elle ilerletilir: şimşek çakar ve söner, kanunlar sırayla yazılır."""
        banner = self.page.banner

        def look(item, option):
            return banner.itemcget(item, option)
        with mock.patch.object(banner, "winfo_viewable", return_value=True):
            for _storm in range(3):
                banner._tick(banner.next_bolt)
                self.assertEqual((look(banner.bolt, "state"), look(banner.bolt_glow, "state")), ("normal", "normal"))
                self.assertGreater(len(banner.coords(banner.bolt)), 8)
                banner._tick(banner.bolt_until)
                self.assertEqual((look(banner.bolt, "state"), look(banner.bolt_glow, "state")), ("hidden", "hidden"))
            seen = []
            for _law in range(len(doom_lore.DOOM_LAWS) + 1):
                banner._tick(banner.law_start + 6.6)                         # Yeni kanun: harf harf yazılmaya başlar
                self.assertLessEqual(len(look(banner.law, "text")), 1)
                banner._tick(banner.law_start + 1.5)
                seen.append(look(banner.law, "text")[2:-1])
            self.assertEqual((set(seen), seen[0]), (set(doom_lore.DOOM_LAWS), seen[-1]))     # Hepsi yazıldı, başa dönüldü

    def test_the_timeline(self):
        self.page.select_tab("Zaman Çizelgesi")
        self.app.update()
        line = self.page.timeline
        first, last = line.years[0], line.years[-1]
        line._on_motion(mouse(*line.points[first]))
        self.assertEqual((line.hover, line.cget("cursor")), (first, "hand2"))
        line._on_motion(mouse(1, 1))
        self.assertEqual((line.hover, line.cget("cursor")), (None, ""))
        line._on_click(mouse(1, 1))
        self.assertEqual(line.selected, last)
        line._on_click(mouse(*line.points[first]))
        self.assertEqual((line.selected, line.itemcget(line.d_year, "text")), (first, str(first)))
        line.step(-1)                            # en baştaki yıldan geriye gidilmez
        self.assertEqual(line.selected, first)

    def test_upload_and_edit(self):
        page, data = self.page, self.app.data
        page.select_tab("Doom Arşivi")
        ids = [make_test_comic(data, title) for title in ("Fare Doom", "Fare Başka")]
        data.update_comic(ids[0], {"title": "Fare Doom", "characters": "Doctor Doom", "universe": "Marvel"})
        with mock.patch("app.ui.pages.doom_page.ComicFormDialog") as form, mock.patch("app.ui.pages.doom_page.messagebox.showinfo") as told:
            page._upload()
            saved = form.call_args.args[2]
            saved(data.get_comic(ids[0]), [])
            self.assertEqual(page.selected_comic, ids[0])
            told.assert_not_called()
            saved(data.get_comic(ids[1]), [])    # Doom çıkarılmış: arşivde görünmez, nerede olduğu söylenir
            told.assert_called_once()
            page._edit("civil-war-1")            # hazır kayıt düzenlenemez
            self.assertEqual(form.call_count, 1)
            page._edit(ids[0])
            data.update_comic(ids[0], {"title": "Fare Doom 2", "characters": "Doctor Doom", "universe": "Marvel"})
            form.call_args.args[2](data.get_comic(ids[0]), [])
        page.select_comic(ids[0])
        self.assertTrue(any("Fare Doom 2" in text for text in written(page.detail)))
        for comic_id in ids:
            data.delete_comic(comic_id)

    def test_intro_folder(self):
        with mock.patch("os.startfile", create=True, side_effect=[None, OSError]) as start, \
                mock.patch("app.ui.pages.doom_page.messagebox.showinfo") as told:
            self.page._open_intro_folder()
            told.assert_not_called()
            self.page._open_intro_folder()       # Gezgin açılamadı: klasörün yeri yazılır
        self.assertEqual(start.call_count, 2)
        told.assert_called_once()


if __name__ == "__main__":
    unittest.main()
