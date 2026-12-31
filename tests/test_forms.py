"""
Form testleri: dört formun ortak iskeleti (form.py), alanları, kaydetme / hata akışı ve pencereyi dondurmadan yapılan
uzun dosya işleri (chore.py). Pencereler görünmez açılır; geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import os
import threading
import tkinter as tk
import unittest
from unittest import mock

from PIL import Image

from testenv import TEMP_DIR   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from hidden_app import HiddenAppTests  # noqa: E402
from app import config  # noqa: E402
from app.core import images  # noqa: E402


class FormTests(HiddenAppTests):
    def setUp(self):
        super().setUp()
        self.saved = []

    def on_saved(self, *result):
        self.saved.append(result)

    @staticmethod
    def write(field, text):
        start = "1.0" if isinstance(field, tk.Text) else 0
        field.delete(start, "end")
        field.insert(start, text)

    def test_character_form_saves_and_edits(self):
        from app.ui.dialogs.character_form import CharacterFormDialog
        form = CharacterFormDialog(self.app, None, self.on_saved)
        self.assertEqual(form.first, form.fields["name"])
        form.save()                                                      # Ad boş: form açık kalır, nedeni yazar
        self.finish_chore()
        self.assertIn("boş bırakılamaz", form.error_label.cget("text"))
        self.write(form.fields["name"], "Form Kahramanı")
        self.write(form.fields["powers"], "Uçmak, Hızlı yazmak")
        self.write(form.fields["description"], "Formdan eklendi.")
        self.assertIn("Wakanda", form.home.cget("values"))               # Marvel'ın kurgusal yerleri
        form.fields["universe"]._clicked(mock.Mock(x=form.fields["universe"].edges[1] + 5))       # DC'ye tıkla
        self.assertNotIn("Wakanda", form.home.cget("values"))
        form.home.set("Gotham City")
        form.save()
        self.finish_chore()
        character = self.saved.pop()[0]
        self.assertEqual((character["universe"], character["home"], character["powers"], character["description"]),
                         ("DC", "gotham", ["Uçmak", "Hızlı yazmak"], "Formdan eklendi."))
        self.assertEqual(self.dialogs(), [])

        form = CharacterFormDialog(self.app, character, self.on_saved)
        self.assertEqual((form.fields["name"].get(), form.fields["universe"].get(), form.home.get(), form.fields["powers"].get()),
                         ("Form Kahramanı", "DC", "Gotham City", "Uçmak, Hızlı yazmak"))
        self.write(form.fields["team"], "Deneme Takımı")
        picture = os.path.join(TEMP_DIR, "portre.jpg")
        Image.new("RGB", (3000, 4000), (200, 30, 30)).save(picture)
        with mock.patch("tkinter.filedialog.askopenfilename", lambda **_k: picture):
            form._choose_image()
        form.save()
        self.finish_chore()
        character = self.saved.pop()[0]
        self.assertEqual(character["team"], "Deneme Takımı")
        with Image.open(config.to_absolute(character["image"])) as stored:
            self.assertEqual(stored.size, (900, 1200))
        self.app.data.delete_character(character["id"])

    def test_comic_form_uploads_without_blocking(self):
        from app.ui.dialogs.comic_form import ComicFormDialog
        pages = []
        for number in range(1, 13):
            pages.append(os.path.join(TEMP_DIR, f"form_sayfa{number}.png"))
            Image.new("RGB", (60, 90), (number * 20, 10, 10)).save(pages[-1])
        form = ComicFormDialog(self.app, None, self.on_saved, preset={"characters": ["doctor-doom"], "publisher": "Marvel Comics"})
        self.assertEqual((form.fields["characters"].get(), form.fields["publisher"].get()), ("Doctor Doom", "Marvel Comics"))
        with mock.patch("tkinter.filedialog.askopenfilenames", lambda **_k: list(reversed(pages))):
            form._choose_files()
        self.assertIn("12 görsel sayfa", form.file_label.cget("text"))
        self.assertIn("Son: form_sayfa12.png", form.file_label.cget("text"))      # 10 ve 12, 2'den sonra gelir
        self.assertEqual(form.fields["title"].get(), "Form Sayfa1")
        self.write(form.fields["characters"], "Doctor Doom, Olmayan Biri")
        self.write(form.fields["year"], "bin dokuz yüz")
        form.save()
        self.finish_chore()
        self.assertTrue(form.error_label.cget("text"))                   # Yıl hatalı
        self.assertEqual(self.saved, [])
        self.write(form.fields["year"], "1999")
        form.save()
        self.assertIsNotNone(self.app.chore)                             # Kopyalama yan iş parçacığında: form hâlâ açık
        self.assertEqual(self.dialogs(), [form])
        self.finish_chore()
        comic, unknown = self.saved.pop()
        self.assertEqual((comic["page_count"], comic["year"], comic["characters"], unknown), (12, 1999, ["doctor-doom"], ["Olmayan Biri"]))
        self.assertEqual(self.dialogs(), [])

        form = ComicFormDialog(self.app, comic, self.on_saved)
        self.write(form.fields["title"], "Yeni Ad")
        form._use_first_page()
        form.save()
        self.finish_chore()
        self.assertEqual(self.saved.pop()[0]["title"], "Yeni Ad")
        self.app.data.delete_comic(comic["id"])

    def test_pictures_are_chosen_and_taken_back(self):
        """Karakter portresi ve kitap kapağı: seçilen önizlenir, bozuk dosya öncekini bozmaz, vazgeçilince bir şey değişmez."""
        from app.ui.dialogs import character_form, comic_form
        good, broken = os.path.join(TEMP_DIR, "yeni.png"), os.path.join(TEMP_DIR, "bozuk.png")
        Image.new("RGB", (300, 400), (20, 120, 200)).save(good)
        with open(broken, "wb") as handle:
            handle.write(b"resim degil")
        data = self.app.data
        character = data.add_character({"name": "Görsel Denemesi", "universe": "DC"}, good)
        comic, _unknown = data.add_comic({"title": "Kapak Denemesi", "universe": "DC"}, [good])
        for module, dialog, record, choose, undo, path, removed in (
                (character_form, "CharacterFormDialog", character, "_choose_image", "_clear_image", "image_path", "remove_image"),
                (comic_form, "ComicFormDialog", comic, "_choose_cover", "_use_first_page", "cover_path", "reset_cover")):
            with self.subTest(dialog):
                form = getattr(module, dialog)(self.app, record, self.on_saved)
                looks = [form.preview.cget("image")]
                with mock.patch.object(module.filedialog, "askopenfilename", side_effect=[good, "", broken]), \
                        mock.patch.object(module.messagebox, "showerror") as error:
                    for _turn in range(3):
                        getattr(form, choose)()
                        looks.append(form.preview.cget("image"))
                self.assertIsNot(looks[1], looks[0])
                self.assertTrue(looks[1] is looks[2] is looks[3])
                self.assertEqual((getattr(form, path), getattr(form, removed), error.call_count), (good, False, 1))
                getattr(form, undo)()
                self.assertEqual((getattr(form, path), getattr(form, removed)), (None, True))
                self.assertIsNot(form.preview.cget("image"), looks[1])
                form.save()
                self.finish_chore()
        self.assertEqual(self.saved[0][0]["image"], "")
        self.assertFalse(os.path.exists(config.to_absolute(character["image"])))
        data.delete_character(character["id"])
        data.delete_comic(comic["id"])

    def test_choices_light_up_under_the_mouse(self):
        from app.ui.dialogs.form import Segments
        chosen = []
        choice = Segments(self.app, ["Bir", "İki", "Üç"], "İki", chosen.append)
        middle = [round((a + b) / 2) for a, b in zip(choice.edges, choice.edges[1:])]

        def fills():
            return [choice.itemcget(f"kutu{i}", "fill") for i in range(3)]
        still = fills()
        self.assertEqual([color == config.COLORS["maroon"] for color in still], [False, True, False])
        choice._hover(choice._at(middle[2]))
        self.assertEqual([old == new for old, new in zip(still, fills())], [True, True, False])
        choice._hover(None)
        self.assertEqual(fills(), still)
        for index in (1, 2, 2):                                          # Zaten seçili olana tıklamak bir şey yapmaz
            choice._clicked(mock.Mock(x=middle[index]))
        self.assertEqual((choice.get(), chosen), ("Üç", ["Üç"]))
        choice.enable(False)
        choice._clicked(mock.Mock(x=middle[0]))
        choice._hover(0)
        self.assertEqual((choice.get(), fills()[0]), ("Üç", still[0]))
        choice.destroy()

    def test_event_form_selects_comics(self):
        from app.ui.dialogs.event_form import EventFormDialog
        form = EventFormDialog(self.app, None, self.on_saved)
        comics = form.fields["comics"]
        self.assertEqual(len(comics.items), len(self.app.data.comics))
        for index in (2, 0, 1, 1):                                       # Aynı satıra ikinci tıklama işareti kaldırır
            comics._clicked(mock.Mock(y=index * comics.high + 5))
        self.assertEqual(comics.get(), [comics.items[0][0], comics.items[2][0]])
        self.write(form.fields["title"], "Form Olayı")
        self.write(form.fields["year"], "2001")
        self.write(form.fields["consequences"], "Hiçbir şey eskisi gibi olmadı.")
        form.save()
        event, unknown = self.saved.pop()
        self.assertEqual((event["year"], event["comics"], event["consequences"], unknown),
                         (2001, comics.get() if comics.winfo_exists() else event["comics"], "Hiçbir şey eskisi gibi olmadı.", []))
        form = EventFormDialog(self.app, event, self.on_saved)
        self.assertEqual(form.fields["comics"].get(), event["comics"])
        self.assertEqual(form.fields["end_year"].get(), "")              # Başlangıçla aynıysa yazılmaz
        form.cancel()
        self.assertEqual((self.dialogs(), self.saved), ([], []))
        self.app.data.delete_event(event["id"])

    def test_investigation_form_finds_the_subject(self):
        from app.ui.dialogs.investigation_form import InvestigationFormDialog
        form = InvestigationFormDialog(self.app, None, self.on_saved, subject_kind="character", subject_id="batman", focus_question=True)
        self.assertEqual((form.subject_box.get(), form.first), ("Batman", form.fields["question"]))
        kind = form.fields["kind"]
        kind._clicked(mock.Mock(x=kind.edges[1] + 5))                    # Olay
        self.assertEqual((kind.get(), form.subject_box.get()), ("Olay", ""))
        self.write(form.fields["title"], "Form araştırması")
        form.subject_box.set("Böyle bir olay yok")
        form.save()
        self.assertIn("bulunamadı", form.error_label.cget("text"))
        form.subject_box.set("civil war")                                # Büyük/küçük harf ve yıl yazılmadan da bulunur
        form.save()
        investigation = self.saved.pop()[0]
        self.assertEqual((investigation["subject_kind"], investigation["subject_id"]), ("event", "civil-war"))

        case = dict(investigation, goal={"type": "zincir"})              # Vakada konu değiştirilemez
        form = InvestigationFormDialog(self.app, case, self.on_saved)
        kind = form.fields["kind"]
        kind._clicked(mock.Mock(x=5))
        self.assertEqual(kind.get(), "Olay")
        self.assertEqual(form.subject_box.cget("state"), "disabled")

    def test_forms_look_like_paper_on_the_doom_page_too(self):
        """Doom sayfası açıkken düğme yazıları beyaz üstüne beyaz kalıyordu."""
        from app.ui.dialogs.comic_form import ComicFormDialog
        with mock.patch.object(images, "SQUARE", False):
            form = ComicFormDialog(self.app)
            self.assertFalse(images.SQUARE)                              # Doom sayfasının kendi görünümü geri verildi
        cancel = [b for b in form.save_button.master.winfo_children() if b is not form.save_button][0]
        self.assertEqual((cancel.cget("text"), cancel.cget("text_color"), cancel.cget("corner_radius")), ("Vazgeç", config.COLORS["text"], 0))

    def test_closed_forms_leave_no_listeners(self):
        """CustomTkinter her pencerede ve kaydırılan alanda bütün programı dinleyen yeni işlevler bağlıyordu."""
        from app.ui.dialogs.event_form import EventFormDialog
        EventFormDialog(self.app).destroy()
        sequences = ("<Button-1>", "<MouseWheel>", "<KeyPress-Shift_L>")
        before = [self.app.tk.call("bind", "all", sequence) for sequence in sequences]
        for _ in range(3):
            EventFormDialog(self.app).destroy()
        self.assertEqual([self.app.tk.call("bind", "all", sequence) for sequence in sequences], before)

    def test_wheel_scrolls_the_form_and_the_list_in_it(self):
        from app.ui.dialogs.event_form import EventFormDialog
        form = EventFormDialog(self.app)
        self.app.update()
        page, comics = form.body._parent_canvas, form.fields["comics"].canvas
        form.fields["issues"].event_generate("<MouseWheel>", delta=-120)
        self.assertGreater(page.yview()[0], 0)
        where = page.yview()[0]
        comics.event_generate("<MouseWheel>", delta=-120)                # Liste kayar, form durur
        self.assertGreater(comics.yview()[0], 0)
        self.assertEqual(page.yview()[0], where)
        comics.yview_moveto(0)
        comics.event_generate("<MouseWheel>", delta=120)                 # Liste zaten başta: form kayar
        self.assertLess(page.yview()[0], where)


class ChoreTests(HiddenAppTests):
    def test_work_runs_beside_the_window(self):
        from app.ui.chore import Chore
        started, go, results = threading.Event(), threading.Event(), []

        def work():
            started.set()
            go.wait(10)
            return threading.current_thread() is threading.main_thread()
        chore = Chore(self.app, "Deneniyor…", work, lambda job: results.append(job.result()))
        close = self.app.protocol("WM_DELETE_WINDOW")
        self.pump(started.is_set)
        self.pump(lambda: chore.winfo_width() > 100)                     # İş uzadı: not göründü
        self.app.tk.eval(close)                                          # Kapatma düğmesi iş bitene kadar çalışmaz
        self.assertTrue(self.app.winfo_exists())
        go.set()
        self.finish_chore()
        self.assertEqual(results, [False])
        self.assertFalse(chore.winfo_exists())
        self.assertNotEqual(self.app.protocol("WM_DELETE_WINDOW"), close)

    def test_errors_reach_the_window(self):
        from app.ui.chore import Chore
        results = []

        def broken():
            raise OSError("disk dolu")
        Chore(self.app, "Deneniyor…", broken, lambda job: results.append(str(job.exception())))
        self.finish_chore()
        self.assertEqual(results, ["disk dolu"])

    def test_backstage_waits_for_the_chore(self):
        from app.ui import warmup
        self.app.last_input = 0
        with mock.patch("app.ui.animation.busy", lambda: False):
            self.assertTrue(warmup.quiet(self.app))
            self.app.chore = object()
            self.assertFalse(warmup.quiet(self.app))
            self.app.chore = None


class ShelfTests(HiddenAppTests):
    def test_changed_cover_is_drawn_again_on_the_shelf(self):
        """Raftaki kitabın kapağı, düzenleme Doom sayfasından yapılsa bile yenilenir."""
        from app.ui.props import Shelf
        library = self.app.page("library")
        shelf, item = Shelf(library.list_view, "deneme"), library._item(self.app.data.get_comic("batman-1"))
        first = shelf._sprite(item, 200, False)
        self.assertIs(shelf._sprite(item, 200, False), first)
        images.forget_comic("batman-1")
        self.assertIsNot(shelf._sprite(item, 200, False), first)


if __name__ == "__main__":
    unittest.main()
