"""
Uçtan uca arayüz testi: programın ana penceresi GİZLİ olarak açılır (tamamen saydam,
ekranın dışında; ekranda hiçbir pencere görünmez) ve dört aşamanın temel akışları butonların çağırdığı metotlarla
denenir. Mesaj kutuları ve dosya seçme pencereleri taklit edilir (cevap otomatik).

Her adımda hem veri katmanının doğru sonucu verdiği hem de arayüzde beklenmeyen bir
hata (callback exception) oluşmadığı kontrol edilir.
Geçici bir klasörde çalışır; kendi verilerinize dokunmaz.
"""

import ctypes
import os
import sys
import time
import tkinter as tk
import unittest
from tkinter import filedialog, messagebox

from testenv import TEMP_DIR, fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app.core import backup  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402
from test_collection import make_test_comic  # noqa: E402


def tk_available():
    try:
        root = tk.Tk()
        root.destroy()
        return True
    except tk.TclError:
        return False


@unittest.skipUnless(tk_available(), "Ekran (Tk) yok; arayüz testi atlandı")
class UISmokeTest(unittest.TestCase):
    """Tek bir uzun senaryo: adımlar birbirinin sonucunu kullanır (gerçek kullanıcı gibi)."""

    def setUp(self):
        fresh_db()
        self.dialogs = []          # gösterilen mesaj kutuları: (tür, başlık)
        self.errors = []           # arayüzde oluşan beklenmeyen hatalar
        self._patch_dialogs()
        from app.ui.main_window import MainWindow
        self.app = MainWindow(DataManager())
        self.app.report_callback_exception = lambda *exc: self.errors.append(exc[1])
        self._hide_window()

    def _hide_window(self):
        """Pencere gerçekten oluşturulur (boyutlar doğru hesaplansın) ama görünmez:
        tamamen saydam, ekranın çok dışında ve görev çubuğunda yok. Klavye odağı da
        testten önce hangi pencerede ise ona geri verilir."""
        self.app.attributes("-alpha", 0.0)
        if sys.platform != "win32":
            self.app.withdraw()
            return
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        previous = user32.GetForegroundWindow()
        self.app.attributes("-toolwindow", True)
        self.app.geometry("1440x880+-30000+-30000")
        self.app.update()
        if previous:
            user32.SetForegroundWindow(previous)

    def tearDown(self):
        self.app.destroy()
        for name, original in self._originals.items():
            module, attr = name
            setattr(module, attr, original)

    # ---- yardımcılar ------------------------------------------------------
    def _patch_dialogs(self):
        self._originals = {}
        backup_file = os.path.join(TEMP_DIR, "ui-test-yedek.zip")

        def patch(module, attr, value):
            self._originals[(module, attr)] = getattr(module, attr)
            setattr(module, attr, value)
        for kind in ("showinfo", "showwarning", "showerror"):
            patch(messagebox, kind, lambda title="", message="", _k=kind, **kw: self.dialogs.append((_k, title)))
        patch(messagebox, "askyesno", lambda title="", message="", **kw: self.dialogs.append(("ask", title)) or True)
        patch(filedialog, "asksaveasfilename", lambda **kw: backup_file)
        patch(filedialog, "askopenfilename", lambda **kw: backup_file)

    def _hide_readers(self):
        """Okuyucu penceresi de görünmez açılsın: saydam, ekran dışı ve klavye odağını çalmadan."""
        import app.ui.main_window as main_window
        import app.ui.reader_window as reader_window

        def hidden_size(win, *_args, **_kwargs):      # Pencere daha ilk çizimde saydam ve ekran dışında olsun
            win.attributes("-alpha", 0.0)
            win.attributes("-toolwindow", True)
            win.geometry("1120x900+-30000+-30000")

        self._originals[(reader_window, "size_window")] = reader_window.size_window
        reader_window.size_window = hidden_size
        original = main_window.ReaderWindow

        class HiddenReader(original):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.attributes("-alpha", 0.0)
                self.attributes("-toolwindow", True)
                self.geometry("+-30000+-30000")

            def focus_force(self):          # Test kullanıcının çalıştığı pencereden odağı almasın
                pass

            def lift(self, *args):
                pass

        self._originals[(main_window, "ReaderWindow")] = original
        main_window.ReaderWindow = HiddenReader

    def pump(self, seconds=0.3):
        """Arayüz olaylarını işler (after() ile zamanlanmış işler dahil)."""
        end = time.time() + seconds
        while time.time() < end:
            self.app.update()
            time.sleep(0.01)

    def wait_flight(self):
        """Odadan bölüme kamera uçuşu bitene kadar bekler."""
        end = time.time() + 8
        while self.app._flight is not None and time.time() < end:
            self.pump(0.05)

    def wait_chore(self):
        """Yan iş parçacığında süren dosya işleri (yedekleme, geri yükleme) bitene kadar bekler."""
        end = time.time() + 20
        while self.app.chore is not None and time.time() < end:
            self.pump(0.05)

    def show(self, key, **kwargs):
        self.app.show_page(key, **kwargs)
        self.wait_flight()
        self.pump(0.15)
        return self.app.pages[key]

    # ---- senaryo ---------------------------------------------------------
    def test_back_from_detail_opened_directly(self):
        """Dosya büyüteçten (Ctrl+F) doğrudan açılınca liste görünümü daha hiç çizilmemiştir (boyu 0).
        Geri dönünce hata olmamalı ve olaylarda son bakılan dosya çekili kalmalı."""
        self.pump(0.3)
        event_id = self.app.data.search_events(sort="year")[-1]["id"]      # İlk sıradaki olmasın: çekmece ona gitmeli
        for key, kwargs in (("events", {"event_id": event_id}), ("library", {"comic_id": "the-killing-joke"}),
                            ("comicverse", {"character_id": "batman"})):
            with self.subTest(page=key):
                page = self.show(key, **kwargs)
                self.assertEqual(page.list_view.w, 0)                      # Liste gerçekten çizilmemiş
                self.assertTrue(page.escape())
                self.pump(0.3)
                self.assertGreater(page.list_view.w, 0)
        events = self.app.pages["events"]
        self.assertEqual(events.selected()["id"], event_id)
        self.assertTrue(events.list_view.find_withtag("dosya"))
        self.assertEqual(self.errors, [], f"Arayüz hataları: {self.errors}")

    def test_full_user_journey(self):
        app = self.app
        self.pump(0.3)

        # 1) Odadaki her eşyanın bölümü açılabiliyor (kamera uçuşuyla) ve odaya dönülebiliyor
        for key in app.page_classes:
            self.show(key)
        self.assertEqual(len(app.pages), len(app.page_classes))
        app._escape()                                            # Esc: önce odaya döner
        self.wait_flight()
        self.assertEqual(app.current_key, "room")

        # 2) ComicVerse: sıraya ekle (QUEUE) ve araştır
        comicverse = self.show("comicverse", character_id="batman")
        comicverse._enqueue("batman")
        self.assertTrue(app.data.is_in_research_queue("batman", "character"))
        # Karakter kartına tıklama: giriş animasyonu oynar, tıklayınca geçilir ve profil açılır
        comicverse.card_clicked("supergirl")
        intro = [w for w in app.winfo_children() if type(w).__name__ == "CharacterIntro"]
        self.assertEqual(len(intro), 1)
        self.pump(0.2)
        intro[0].skip()
        self.pump(0.8)
        self.assertEqual(comicverse.current_id, "supergirl")
        self.assertFalse(any(type(w).__name__ == "CharacterIntro" for w in app.winfo_children()))
        comicverse._investigate("joker")
        self.pump()
        self.assertEqual(app.current_key, "investigation")

        # 3) Mystery Investigation: kanıt (GRAPH/BFS), not, tamamla (STACK push) ve geri aç (pop)
        page = app.pages["investigation"]
        inv_id = page.current_id
        page._toggle_evidence("character", "green-goblin")
        path = [i for i in app.data.evidence_items(app.data.get_investigation(inv_id)) if i["path"]]
        self.assertEqual(path[0]["path"][-1], "Green Goblin")
        page._pin_many([("character", "batman"), ("character", "harley-quinn")])     # toplu iğneleme
        page._set_tab("board")                                    # Arama, şüpheliler ve dedektif analizi
        page._go_step("notes")                                   # İlerleme şeridi → Notlar sekmesi
        self.assertEqual(page.tab, "notes")
        page.note_box.insert("1.0", "Joker'in geçmişi belirsiz.")
        page._add_note()
        note_id = app.data.get_investigation(inv_id)["notes"][0]["id"]
        page._edit_note(note_id)                                 # Not düzenleme
        page.note_box.delete("1.0", "end")
        page.note_box.insert("1.0", "Joker'in geçmişi hâlâ belirsiz.")
        page._add_note()
        self.assertEqual(app.data.get_investigation(inv_id)["notes"][0]["text"], "Joker'in geçmişi hâlâ belirsiz.")
        page._complete(inv_id)                                   # Sonuç yok → sonuç kutusuna götürür
        self.assertEqual(app.data.get_investigation(inv_id)["status"], "acik")
        page.conclusion_box.insert("1.0", "Kökeni bilinmiyor.")
        page._schedule_autosave()
        page._flush_autosave()                                   # Otomatik kayıt
        self.assertEqual(app.data.get_investigation(inv_id)["conclusion"], "Kökeni bilinmiyor.")
        page._set_tab("evidence")
        page._complete(inv_id)
        self.assertEqual(app.data.last_completed()["id"], inv_id)
        page._reopen_last()
        self.assertEqual(app.data.get_investigation(inv_id)["status"], "acik")

        # 3b) Dedektif Oyunu — Bağlantı Zinciri: hedef BFS ile seçilir, ipucu çok kaynaklı BFS,
        #     zincir (karakter / olay / çizgi roman halkaları) kurulunca çözülür
        page._open_game_hub()                                    # Oyun merkezi (karşılama ekranı)
        self.assertIsNone(page.current_id)
        page.case_level = "kolay"
        page._new_case(case_type="zincir")
        case_id = page.current_id
        self.assertTrue(app.data.get_investigation(case_id)["goal"]["target"])
        page._set_tab("notes")                                   # Boş sonuç kutusu önbellekte kalsın
        page._set_tab("board")
        page._complete(case_id)                                  # Zincir yok → kapanmaz, panoya götürür
        self.assertEqual((page.tab, app.data.get_investigation(case_id)["status"]), ("board", "acik"))
        while not page._case_solved():
            page._hint()
            hint = app.data.goal_status(app.data.get_investigation(case_id))["hint"]
            page._toggle_evidence(hint["kind"], hint["id"])
        page._complete(case_id)
        case = app.data.get_investigation(case_id)
        self.assertEqual(case["status"], "tamamlandi")
        self.assertTrue(case["conclusion"].startswith("Bağlantı kanıtlandı"))   # Gizli boş kutu üzerine yazmadı

        # 3c) Gizli Şüpheli: yanlış suçlama, ipucu kuyruğundan yeni ipucu, doğru suçlama, "Kapat ve Sıradaki"
        page._new_case(case_type="supheli")
        suspect_id = page.current_id
        target = app.data.get_investigation(suspect_id)["goal"]["target"]
        page._toggle_evidence("character", "joker" if target != "joker" else "batman")
        page._hint()
        page._toggle_evidence("character", target)
        status = app.data.goal_status(app.data.get_investigation(suspect_id))
        self.assertTrue(status["solved"])
        self.assertEqual((status["wrong"], status["hints"]), (1, 1))
        page._complete_and_next(suspect_id)
        self.assertEqual(app.data.get_investigation(suspect_id)["status"], "tamamlandi")
        follow_up = app.data.get_investigation(page.current_id)
        self.assertNotEqual(follow_up["id"], suspect_id)
        self.assertEqual(follow_up["goal"]["type"], "supheli")          # Aynı türde yeni vaka açıldı

        # 3d) Olay Köprüsü ve Ortak Bağlantı açılabilir, panoları hatasız çizilir
        for case_type in ("olay", "ortak"):
            page._new_case(case_type=case_type)
            self.pump(0.2)
            self.assertEqual(app.data.get_investigation(page.current_id)["goal"]["type"], case_type)

        # 4) Dashboard: sıradakini araştır (QUEUE dequeue) -> Batman dosyası açılır
        dashboard = self.show("dashboard")
        dashboard._investigate_next()
        self.pump()
        opened = app.data.get_investigation(app.pages["investigation"].current_id)
        self.assertEqual(opened["subject_id"], "batman")
        self.assertEqual(len(app.data.research_queue), 0)

        # 5) Event Files: olay detayı ve sıraya ekleme
        events = self.show("events")
        events.open_detail("the-killing-joke")
        events._enqueue("the-killing-joke")
        self.assertTrue(app.data.is_in_research_queue("the-killing-joke", "event"))

        # 6) Comic Library + My Collection: puan, favori, okuma listesi
        library = self.show("library", comic_id="the-killing-joke")
        library._rate("the-killing-joke", 4)
        library._toggle_favorite("the-killing-joke")
        library._set_status("civil-war-1", "Okunacak")
        self.assertEqual(app.data.rating("the-killing-joke"), 4)
        collection = self.show("collection")
        for tab in ("Favoriler", "Okuma Listem", "Puanlarım", "Notlarım"):
            collection.on_show(tab=tab)
            self.pump(0.1)
        self.assertEqual([c["id"] for c in app.data.favorite_comics()], ["the-killing-joke"])

        # 6b) Oyun Salonu — Kahraman Kartları: kısa bir oyun sonuna kadar oynanır (deste = QUEUE,
        #     ortadaki yığın ve son eller = STACK); sonuç skorlara kaydedilir
        arcade = self.show("arcade")
        arcade.size_seg.set("Kısa · 10")
        arcade._change_setting()                                 # Oyun başlamadığı için hemen yeni oyun
        self.assertEqual((arcade.game.size, arcade.state), ("kisa", "choose"))
        arcade._next_round()                                     # Özellik seçilmeden ilerlenemez
        self.assertEqual(arcade.state, "choose")
        while arcade.state != "over":
            if arcade.state == "choose":
                card = arcade.game.player.peek()
                arcade._choose(max(arcade.game.stats[card], key=lambda s: arcade.game.stats[card][s][0]))
            elif arcade.state == "reveal":
                arcade._next_round()
            else:                                                # Rakip "düşünüyor": beklemeden oynat
                arcade._computer_move()
        self.assertEqual(app.data.card_game_stats()["played"], 1)
        self.assertEqual(arcade.game.recent(1)[0]["round"], arcade.game.round)   # Son el yığının üstünde
        arcade._next_round()                                     # Bitti → "Yeni Oyun"
        self.assertEqual((arcade.game.round, arcade.state), (0, "choose"))

        # 6b-2) Oyun Salonu — Ben Kimim?: oyun seçiciyle geçilir; soru sor (STACK), geri al, yanlış tahmin,
        #       pas (QUEUE), doğru tahmin ve oyun sonu skoru
        arcade.game_seg.set("Ben Kimim?")
        arcade._switch_game("Ben Kimim?")
        self.pump(0.2)
        whoami = arcade.whoami
        self.assertFalse(arcade.card_area.winfo_ismapped())                    # Kart oyunu gizlendi
        if whoami.view == "rules":                                             # İlk kez: önce kurallar görünür
            whoami._toggle_rules()
        whoami.level_seg.set("Kolay · 24")
        whoami._change_level("Kolay · 24")                                     # Soru sorulmadığı için yeni oyun
        game = whoami.game
        self.assertEqual((game.level, whoami.state, len(game.candidates)), ("kolay", "ask", 24))
        # Fare bir portrenin altın halkasının üstündeyken halka bir kez çizilmeli (eski hata: halka sil/çiz
        # sonsuz döngüsü → "Yanıt vermiyor"). Aday, tuval öğelerinden değil fare konumundan bulunur.
        self.pump(0.3)
        hover_calls = []
        original_hover = whoami._set_hover
        whoami._set_hover = lambda char_id: (hover_calls.append(char_id), original_hover(char_id))
        first = sorted(whoami._cells)[0]
        cx, cy, r = whoami._cells[first]
        on_ring = (int(cx + (r + 3) * 0.7071), int(cy + (r + 3) * 0.7071))
        whoami.canvas.event_generate("<Motion>", x=on_ring[0], y=on_ring[1])
        self.pump(0.3)
        del whoami._set_hover                                                  # Asıl metoda geri dön
        self.assertEqual(hover_calls, [first])
        whoami._smart()                                                        # Akıllı Soru: seçer, sormaz
        self.assertIsNotNone(whoami.selected)
        self.assertEqual(game.questions_used, 0)
        whoami._ask()
        self.assertEqual((game.questions_used, len(game.asked)), (1, 1))
        before = set(game.candidates)
        whoami._ask(game.best_question())
        whoami._undo()                                                         # STACK POP: adaylar geri gelir
        self.assertEqual(game.candidates, before)
        wrong = next(c for c in game.candidates if c != game.secret)
        whoami._guess(wrong)
        self.assertEqual((game.wrong_guesses, whoami.state), (1, "ask"))
        passed = game.secret
        whoami._pass()                                                         # Kart destenin sonuna
        self.assertEqual(game.deck.to_list()[-1], passed)
        while whoami.state != "over":
            if whoami.state == "reveal":
                whoami._next_card()
                continue
            while len(game.candidates) > 1 and game.best_question():
                whoami._ask(game.best_question())
            whoami._guess(game.secret)
        self.pump(0.1)
        self.assertEqual(game.solved_count(), 5)
        self.assertEqual(app.data.whoami_stats()["played"], 1)
        whoami._next_card()                                                    # Bitti → "Yeni Oyun"
        self.assertEqual((whoami.state, whoami.game.questions_used), ("ask", 0))

        # 6b-3) Oyun Salonu — Şehir Savunması: kart seç + kareye tıkla (fare olayları), Geri Al (STACK),
        #       zaman akışı (QUEUE), gizlenince duraklama ve oyun sonu skoru
        arcade.game_seg.set("Savunma")
        arcade._switch_game("Savunma")
        self.pump(0.3)
        defense = arcade.defense
        self.assertFalse(whoami.winfo_ismapped())
        if defense.view == "rules":                                            # İlk kez: önce kurallar görünür
            defense._toggle_rules()
        defense.level_seg.set("Kolay")
        defense._change_level("Kolay")                                         # Henüz oynanmadı: yeni oyun
        self.pump(0.3)
        game = defense.game
        self.assertEqual((game.level, defense.running), ("kolay", True))
        lay = defense.layout
        hero = game.roster[0]
        card = (int(lay["hand_x"] + lay["card_w"] * 0.5), int(lay["hand_top"] + 20))
        cell = (int(defense._px(1.5)), int(defense._lane_y(2)))
        defense.canvas.event_generate("<Button-1>", x=card[0], y=card[1])      # Kahraman kartı seçilir
        self.assertEqual(defense.selected, hero)
        defense.canvas.event_generate("<Button-1>", x=cell[0], y=cell[1])      # Kareye yerleşir
        self.assertEqual(game.grid[(2, 1)]["id"], hero)
        self.assertIsNone(defense.selected)
        defense._undo()                                                        # STACK POP
        self.assertEqual(game.grid, {})
        game.energy = 1000
        defense._select(hero)
        defense._place(2, 1)
        hover_calls = []                                                       # Fare hareketi: yalnızca değişince
        original_hover = defense._set_hover
        defense._set_hover = lambda target: (hover_calls.append(target), original_hover(target))
        for dx in range(6):
            defense.canvas.event_generate("<Motion>", x=card[0] + dx, y=card[1])
        del defense._set_hover
        self.assertEqual(hover_calls, [("kart", hero)])
        orb = game._add_orb(3.5, 1, 25, "gok", [])                             # Altın küreye tıkla: enerji
        orb["born"] -= 1.0                                                     # Düşüşü bitmiş olsun
        energy = game.energy
        orb_x, orb_y = defense._orb_pos(orb)
        defense.canvas.event_generate("<Button-1>", x=int(orb_x), y=int(orb_y))
        self.assertEqual(game.energy, energy + 25)
        self.assertNotIn(orb, game.orbs)
        game.grid[(2, 1)]["power"] = 1.0                                       # Halkası dolan kahramana tıkla
        defense.canvas.event_generate("<Button-1>", x=cell[0], y=cell[1])
        self.assertEqual(game.grid[(2, 1)]["power"], 0)                        # Süper güç kullanıldı
        self.assertIn("super", [effect["kind"] for effect in defense.effects])
        defense.canvas.event_generate("<Button-1>", x=card[0], y=card[1])      # Sahadakinin kartı: güçlendir
        self.assertEqual(game.grid[(2, 1)]["level"], 2)
        self.pump(1.0)
        self.assertGreater(game.time, 0.5)                                     # Oyun döngüsü işliyor
        defense.toggle_pause()
        paused_at = game.time
        self.pump(0.3)
        self.assertEqual(game.time, paused_at)
        defense.toggle_pause()
        self.pump(0.3)
        self.assertGreater(game.time, paused_at)
        arcade.game_seg.set("Kartlar")
        arcade._switch_game("Kartlar")                                         # Gizlenince kendiliğinden durur
        self.pump(0.2)
        self.assertTrue(arcade.card_area.winfo_ismapped())
        self.assertFalse(defense.running)
        self.assertIsNone(defense._frame_job)
        arcade.game_seg.set("Savunma")
        arcade._switch_game("Savunma")
        defense.resume()
        while not game.finished:                                               # Oyunu hızla sonuna kadar oynat
            game.update(0.5)
        self.pump(0.3)                                                         # Döngü oyunun bittiğini görür
        self.assertFalse(defense.running)
        self.assertEqual(app.data.defense_stats()["played"], 1)
        defense.new_game()
        self.assertFalse(defense.game.finished)
        arcade.game_seg.set("Kartlar")
        arcade._switch_game("Kartlar")
        self.pump(0.1)
        self.assertTrue(arcade.card_area.winfo_ismapped())

        # 6c) Okuyucu: sayfa geçmişi (STACK) ve okuma sırasından "Sıradaki" (QUEUE)
        self._hide_readers()
        first = make_test_comic(app.data, "Okuyucu Testi", pages=6)
        second = make_test_comic(app.data, "Sıradaki Test", pages=2)
        app.data.set_reading_status(second, "okunacak")                 # Okuma sırasına ENQUEUE
        app.open_reader(first)
        reader = app.reader
        self.pump(0.3)
        reader.go_to(4, jump=True)                                      # Sayfa 5'e atla -> 1 PUSH
        reader.go_to(1, jump=True)                                      # Sayfa 2'ye atla -> PUSH
        reader.next_page()                                              # Tek sayfa çevirmek atlama değil
        self.assertEqual(reader.jumps.to_list(), [0, 4])
        self.assertTrue(reader.back_button.winfo_manager())              # "Geri: sayfa 5" görünür
        reader.go_back()                                                # POP -> sayfa 5
        self.assertEqual(reader.page, 4)
        reader.go_back()                                                # POP -> sayfa 1
        self.assertEqual((reader.page, len(reader.jumps)), (0, 0))
        self.assertFalse(reader.back_button.winfo_manager())
        reader.go_to(5, jump=True)                                      # Son sayfa: bitti, sıradaki önerilir
        self.assertEqual(app.data.reading_record(first)["status"], "okundu")
        self.assertEqual(reader.next_comic["id"], second)
        reader.open_next_comic()
        self.pump(0.4)
        self.assertEqual(app.reader.comic["id"], second)                 # Sıradaki açıldı ...
        self.assertNotIn(second, app.data.reading_order.to_list())     # ... ve okuma sırasından çıktı
        self.assertEqual(app.data.reading_order.to_list(), ["civil-war-1"])   # 6. adımda eklenen bekliyor
        app.close_reader()
        self.pump(0.1)

        # 7) Settings: yedek al -> koleksiyonu temizle -> yedekten geri yükle
        settings = self.show("settings")
        settings._create_backup()
        self.wait_chore()
        self.assertIn(("showinfo", "Yedek alındı"), self.dialogs)
        app.data.clear_collection()
        self.assertEqual(app.data.rating("the-killing-joke"), 0)
        settings._restore(None)
        self.wait_chore()
        self.pump(0.3)
        self.assertEqual(app.data.rating("the-killing-joke"), 4)          # yeni DataManager, eski veriler
        self.assertTrue(any(b["name"].startswith("otomatik-") for b in backup.list_backups()))

        # 8) Arayüz boyutu değişince sayfalar yeniden kurulur
        app.pages["settings"]._set_scale("%110")
        self.pump(0.5)
        self.assertEqual(app.data.setting("ui_scale"), 1.1)
        app.apply_ui_scale(1.0)

        # 9) Bütün kullanıcı verilerini sil -> hazır veriler kalır
        app.pages["settings"]._reset_all()
        self.wait_chore()
        self.pump(0.3)
        self.assertEqual(app.data.list_investigations(), [])
        self.assertIsNotNone(app.data.get_character("batman"))

        # 10) Hiçbir adımda arayüz hatası oluşmadı
        for key in app.page_classes:
            self.show(key)
        self.assertEqual(self.errors, [], f"Arayüz hataları: {self.errors}")
        self.assertNotIn("showerror", [kind for kind, _t in self.dialogs])


if __name__ == "__main__":
    unittest.main()
