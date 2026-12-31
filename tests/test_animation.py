"""
Animasyon sistemi testleri: yumuşatma (easing) fonksiyonları, zaman dilimi
yardımcıları, animasyon ayarlarının doğrulanması ve karakter girişindeki
sahne kuyruğunun (QUEUE / FIFO) doğru sırada çalışması.
Geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import time
import unittest

from testenv import fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app import config  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402
from app.ui import animation  # noqa: E402


class EasingTests(unittest.TestCase):
    EASINGS = (animation.linear, animation.ease_out_cubic, animation.ease_in_cubic,
               animation.ease_in_out_cubic, animation.ease_out_back, animation.ease_out_elastic)

    def test_easings_start_at_0_and_end_at_1(self):
        for easing in self.EASINGS:
            self.assertAlmostEqual(easing(0.0), 0.0, places=6, msg=easing.__name__)
            self.assertAlmostEqual(easing(1.0), 1.0, places=6, msg=easing.__name__)

    def test_monotonic_easings_stay_in_range(self):
        # "back" ve "elastic" bilerek 1'i aşar (yaylanma); diğerleri 0..1 içinde ve artan olmalı
        for easing in (animation.linear, animation.ease_out_cubic, animation.ease_in_cubic,
                       animation.ease_in_out_cubic):
            values = [easing(i / 50) for i in range(51)]
            self.assertTrue(all(0.0 <= v <= 1.0 for v in values), easing.__name__)
            self.assertEqual(values, sorted(values), easing.__name__)
        self.assertGreater(max(animation.ease_out_back(i / 50) for i in range(51)), 1.0)

    def test_segment_and_helpers(self):
        self.assertEqual(animation.segment(0.1, 0.2, 0.6), 0.0)      # Daha başlamadı
        self.assertAlmostEqual(animation.segment(0.4, 0.2, 0.6), 0.5)
        self.assertEqual(animation.segment(0.9, 0.2, 0.6), 1.0)      # Bitti
        self.assertEqual(animation.clamp01(-3), 0.0)
        self.assertEqual(animation.clamp01(7), 1.0)
        self.assertEqual(animation.lerp(10, 20, 0.25), 12.5)
        self.assertEqual(animation.mix_color("#000000", "#FFFFFF", 0.0).upper(), "#000000")
        self.assertEqual(animation.mix_color("#000000", "#FFFFFF", 1.0).upper(), "#FFFFFF")


class AnimationSettingTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def test_defaults_and_choices(self):
        self.assertEqual(self.dm.setting("animations"), "on")
        self.assertEqual(self.dm.setting("character_intro"), "long")
        for mode, seconds in config.INTRO_DURATIONS.items():
            self.assertIn(mode, config.INTRO_CHOICES)
            self.assertTrue(0 <= seconds <= 5)      # İstek: en fazla 4-5 saniyelik giriş
        self.assertGreaterEqual(config.INTRO_DURATIONS["long"], 4)

    def test_invalid_values_rejected_and_saved_values_kept(self):
        for bad in (True, False, "yes", 1, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.dm.set_setting("animations", bad)
        with self.assertRaises(ValueError):
            self.dm.set_setting("character_intro", "10sn")
        self.dm.set_setting("animations", "off")
        self.dm.set_setting("character_intro", "short")
        reloaded = DataManager()
        self.assertEqual((reloaded.setting("animations"), reloaded.setting("character_intro")), ("off", "short"))


try:
    import tkinter as tk
    _root = tk.Tk()
    _root.destroy()
    TK_OK = True
except Exception:          # Ekran yoksa (ör. sunucu) arayüz testleri atlanır
    TK_OK = False


@unittest.skipUnless(TK_OK, "Ekran (Tk) yok; giriş animasyonu testi atlandı")
class IntroQueueTests(unittest.TestCase):
    def setUp(self):
        import customtkinter as ctk
        fresh_db()
        self.dm = DataManager()
        self.root = ctk.CTk()            # Gizli pencere: tamamen saydam ve ekranın dışında
        self.root.attributes("-alpha", 0.0)
        self.root.geometry("1200x760+-30000+-30000")
        self.root.update()

    def tearDown(self):
        # CustomTkinter, ilk açılan pencereye tekrarlanan bir zamanlayıcı (tema kontrolü) kurar.
        # Pencere kapanınca bu zamanlayıcı öksüz kalır ve sonraki arayüz testinde
        # "invalid command name" uyarısı basar: kapatmadan önce iptal edip izleyiciyi sıfırlıyoruz.
        import customtkinter as ctk
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        tracker = ctk.AppearanceModeTracker
        if self.root in tracker.app_list:
            tracker.app_list.remove(self.root)
        tracker.update_loop_running = False
        ctk.ScalingTracker.update_loop_running = False
        self.root.destroy()

    def test_scenes_leave_queue_in_start_order(self):
        from app.ui.intro import CharacterIntro
        opened = []
        intro = CharacterIntro(self.root, self.dm, self.dm.get_character("supergirl"), 4.2,
                               prepare_page=lambda: opened.append("supergirl"))
        starts, names = [], []
        while not intro.pending.is_empty():          # DEQUEUE: ilk eklenen ilk çıkar
            scene = intro.pending.dequeue()
            starts.append(scene.start)
            names.append(scene.name)
        self.assertEqual(starts, sorted(starts))     # Sahneler başlama zamanına göre sıralı
        self.assertEqual(names[0], "şeritler")
        self.assertEqual(names[-1], "çıkış")
        self.assertTrue(all(0 <= s <= 1 for s in starts))
        # Başladıktan sonra atlanınca profil sayfası bir kez kurulur ve perde kendini kaldırır
        intro.start()
        intro.skip()
        intro.skip()                                 # İkinci tıklama bir şey değiştirmez
        end = time.time() + 1.5
        while intro.winfo_exists() and time.time() < end:
            self.root.update()
        self.assertEqual(opened, ["supergirl"])
        self.assertFalse(intro.winfo_exists())


if __name__ == "__main__":
    unittest.main()
