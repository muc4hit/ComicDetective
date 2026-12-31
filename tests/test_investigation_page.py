"""
Gizem panosunun fare ve klavye testleri.

  • Pano: kart tutulduğu yerden sürüklenir, panonun dışına çıkmaz; her dosyanın düzeni kendine aittir; çift tıklama kaydı açar
  • Defter: yazdıkça arama, Enter ile iğneleme, role göre süzme, notlar, sonucun kendiliğinden kaydı, rapor
  • Dosyalar: arama, süzgeç, tekerlek
  • Vakalar: ipucu, yanlış tahmin, çözüm, kapatıp sıradakine geçme
"""

import os
import re
import unittest
from unittest import mock

from testenv import TEMP_DIR   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from hidden_app import HiddenAppTests, mouse, press, written  # noqa: E402
from app.core.data_manager import CASE_TYPES  # noqa: E402

BATMAN, JOKER = "character:batman", "character:joker"


class CaseFileTests(HiddenAppTests):
    """Her test Batman hakkında yeni bir dosyayla başlar."""

    def setUp(self):
        super().setUp()
        self.data = self.app.data
        for investigation in list(self.data.user["investigations"]):
            self.data.delete_investigation(investigation["id"])
        page = self.app.page("investigation")
        page.current_id = None
        page.board_positions.clear()
        self.inv = self.new("Deneme dosyası")
        self.page = self.open("investigation", investigation_id=self.inv["id"])
        self.board, self.sheet = self.page.board, self.page.sheet
        toast = mock.patch.object(self.app, "toast")
        self.toast = toast.start()
        self.addCleanup(toast.stop)

    def new(self, title, subject="batman"):
        return self.data.create_investigation({"title": title, "subject_kind": "character", "subject_id": subject, "question": "Kim?"})

    def pin(self, *refs):
        for ref in refs:
            self.data.toggle_evidence(self.page.current_id, *ref.split(":"))
        self.page.refresh_current()
        self.app.update()

    def card(self, key):
        return self.board.coords(f"key={key}")

    def drag(self, key, dx, dy, hold=(0, 0)):
        """Kartı ortasından hold kadar uzağından tutup sürükler; ilk ve son yerini döndürür."""
        x, y = before = self.card(key)
        self.board._on_press(mouse(x + hold[0], y + hold[1]))
        self.board._on_drag(mouse(x + hold[0] + dx, y + hold[1] + dy))
        self.board._on_release(mouse())
        return before, self.card(key)

    def told(self):
        return self.toast.call_args.args[0]

    def assertNear(self, point, other, delta=1.5):
        for a, b in zip(point, other):
            self.assertAlmostEqual(a, b, delta=delta)


class BoardTests(CaseFileTests):
    def test_card_is_dragged_from_where_it_is_held(self):
        self.pin(JOKER, "character:robin")
        self.assertEqual(self.drag(JOKER, 2, 1)[0], self.card(JOKER))         # Titreyen el sürükleme sayılmaz
        self.assertEqual(self.board.positions, {})
        (x, y), after = self.drag(JOKER, 60, 25, hold=(20, -30))
        self.assertNear(after, (x + 60, y + 25))
        self.assertIn("Düzeni sıfırla", written(self.board))
        self.page._reset_layout()
        self.assertNear(self.card(JOKER), (x, y))
        self.assertNotIn("Düzeni sıfırla", written(self.board))

    def test_card_stays_on_the_board(self):
        self.pin(JOKER)
        wide, high = self.board._card_size(next(item for item in self.board.items if item["key"] == JOKER))
        for dx, dy in ((-5000, -5000), (5000, 5000)):
            x, y = self.drag(JOKER, dx, dy)[1]
            self.assertTrue(wide / 2 <= x <= self.board.w - wide / 2 and high / 2 <= y <= self.board.h - high / 2, (x, y))

    def test_dragged_card_is_on_top(self):
        self.pin(JOKER, "character:robin")
        x, y = self.card(JOKER)
        self.board._on_press(mouse(x, y))
        self.board._on_drag(mouse(*self.card(BATMAN)))
        self.assertIn(f"key={JOKER}", self.board.gettags(self.board.find_withtag("card")[-1]))
        self.assertEqual(self.board._key_at(*self.card(BATMAN)), JOKER)
        self.board._on_release(mouse())

    def test_every_file_keeps_its_own_layout(self):
        self.pin(JOKER)
        moved = self.drag(JOKER, 70, 40)[1]
        other = self.new("İkinci dosya")
        self.page.select(other["id"])
        self.pin(JOKER)
        self.assertEqual(self.board.positions, {})
        self.page.select(self.inv["id"])
        self.assertNear(self.card(JOKER), moved)

    def test_double_click_opens_the_record(self):
        self.pin(JOKER, "comic:civil-war-1", "event:civil-war")
        for key, section, name in ((BATMAN, "comicverse", "character_id"), ("comic:civil-war-1", "library", "comic_id"),
                                   ("event:civil-war", "events", "event_id")):
            with mock.patch.object(self.app, "show_page") as show:
                self.board._on_double(mouse(*self.card(key)))
            show.assert_called_once_with(section, **{name: key.split(":")[1]})
        with mock.patch.object(self.app, "show_page") as show:
            self.board._on_double(mouse(2, 2))                               # Boş mantar
            self.page.select(self.data.create_investigation({"title": "Genel", "subject_kind": "", "subject_id": ""})["id"])
            self.board._on_double(mouse(*self.card("subject")))               # Kaydı olmayan dosya kartı
        show.assert_not_called()

    def test_quick_second_press_can_drag(self):
        """Kaydı olmayan dosya kartı: Tk'nin "çift tık" saydığı ikinci basış da kartı tutar."""
        self.page.select(self.data.create_investigation({"title": "Genel", "subject_kind": "", "subject_id": ""})["id"])
        self.app.update()
        x, y = self.card("subject")
        for sequence, dx, dy in (("<ButtonPress-1>", 0, 0), ("<ButtonRelease-1>", 0, 0), ("<ButtonPress-1>", 0, 0), ("<B1-Motion>", 50, 20),
                                 ("<ButtonRelease-1>", 50, 20)):
            self.board.event_generate(sequence, x=round(x) + dx, y=round(y) + dy)
        self.assertNear(self.card("subject"), (x + 50, y + 20))

    def test_cursor_and_empty_board(self):
        self.board._on_motion(mouse(*self.card(BATMAN)))
        self.assertEqual(self.board.cget("cursor"), "fleur")
        self.board._on_motion(mouse(2, 2))
        self.assertEqual(self.board.cget("cursor"), "")
        self.board._on_press(mouse(2, 2))
        self.board._on_drag(mouse(90, 90))                                   # Kart tutulmadı
        self.board._on_release(mouse())
        self.assertEqual(self.board.positions, {})


class SearchTests(CaseFileTests):
    def type(self, text, key="a"):
        self.page.evidence_search.delete(0, "end")
        self.page.evidence_search.insert(0, text)
        self.page._schedule_evidence_results(mouse(keysym=key))

    def test_results_come_while_typing(self):
        page = self.page
        self.type("jok", "Return")                                           # Enter arama değil, iğnelemedir
        self.assertIsNone(page._evidence_job)
        self.type("jo")
        self.type("jok")
        self.pump(lambda: page._evidence_job is None)
        self.assertEqual(page._result_refs[0], ("character", "joker"))
        page._pin_first_result()
        self.assertTrue(self.data.is_evidence(self.inv, "character", "joker"))
        self.assertNotIn(("character", "joker"), page._result_refs)

    def test_enter_does_not_wait_for_the_results(self):
        for kind, text, ref_id in (("comic", "killing", "the-killing-joke"), ("event", "civil war", "civil-war")):
            self.page._set_evidence_kind(kind)
            self.type(text)
            self.page._pin_first_result()
            self.assertTrue(self.data.is_evidence(self.inv, kind, ref_id))

    def test_nothing_found(self):
        self.type("zzzz")
        self.pump(lambda: self.page._evidence_job is None)
        self.assertIn("Eşleşen kayıt yok.", written(self.sheet))
        self.page._pin_first_result()
        self.assertEqual(self.told(), "Eklenecek yeni bir sonuç yok")

    def test_roles(self):
        """Şüpheliler süzülür; "Görünenleri iğnele" yalnızca süzülenleri iğneler."""
        counts = dict(re.fullmatch(r"(.+) (\d+)", text).groups() for text in written(self.sheet) if re.fullmatch(r"[A-ZÇĞİÖŞÜ ]+ \d+", text))
        self.assertGreater(len(counts), 2)
        self.assertEqual(int(counts.pop("TÜMÜ")), sum(int(n) for n in counts.values()))
        role, count = max(counts.items(), key=lambda pair: int(pair[1]))
        self.page._set_role_filter(role)
        press(self.sheet, f"Görünen {count} kişiyi iğnele")
        self.assertEqual(len(self.inv["evidence"]), int(count))
        self.page._set_role_filter("OLMAYAN ROL")
        self.assertEqual(self.page.role_filter, "TÜMÜ")


class NotebookTests(CaseFileTests):
    def setUp(self):
        super().setUp()
        self.page._set_tab("notes")

    def write(self, box, text):
        box.delete("1.0", "end")
        box.insert("1.0", text)

    def conclude(self, text):
        self.write(self.page.conclusion_box, text)
        self.page._schedule_autosave()

    def test_notes(self):
        page, sheet = self.page, self.sheet
        with mock.patch("tkinter.messagebox.showerror") as error:
            press(sheet, "Not ekle")
        self.assertIn("boş", error.call_args.args[1])
        self.write(page.note_box, "İlk gözlem.")
        press(sheet, "Not ekle")
        note = self.inv["notes"][0]
        self.assertEqual((note["text"], page.note_box.get("1.0", "end").strip()), ("İlk gözlem.", ""))
        page._edit_note(note["id"])
        self.assertEqual(page.note_box.get("1.0", "end").strip(), "İlk gözlem.")
        press(sheet, "Vazgeç")
        self.assertEqual((page.editing_note, page.note_box.get("1.0", "end").strip()), (None, ""))
        page._edit_note(note["id"])
        self.write(page.note_box, "Düzeltilmiş gözlem.")
        press(sheet, "Notu güncelle")
        self.assertEqual([n["text"] for n in self.inv["notes"]], ["Düzeltilmiş gözlem."])
        page._edit_note(note["id"])
        for answer, left in ((False, 1), (True, 0)):
            with mock.patch("tkinter.messagebox.askyesno", return_value=answer):
                page._delete_note(note["id"])
            self.assertEqual(len(self.inv["notes"]), left)
        self.assertEqual((page.editing_note, page.note_box.get("1.0", "end").strip()), (None, ""))
        page._edit_note("olmayan")

    def test_conclusion_is_saved_while_typing(self):
        page = self.page
        self.conclude("Sonuç")
        self.conclude("Sonuç bu.")
        self.assertIn("Yazılıyor…", written(self.sheet))
        self.pump(lambda: page._autosave_job is None)
        self.assertEqual(self.inv["conclusion"], "Sonuç bu.")
        self.assertTrue(any(text.startswith("Kendiliğinden kaydedildi") for text in written(self.sheet)))
        version = self.data.version
        page._schedule_autosave()                                             # Değişen bir şey yok
        page._flush_autosave()
        self.assertEqual(self.data.version, version)
        self.conclude("u" * 3001)
        page._flush_autosave()
        self.assertEqual(self.inv["conclusion"], "Sonuç bu.")
        self.assertTrue(any("3000" in text for text in written(self.sheet)))

    def test_typed_conclusion_is_never_lost(self):
        other = self.new("Öteki")
        for number, leave in enumerate((lambda: self.page._set_tab("board"), lambda: self.page.select(other["id"]),
                                        lambda: self.open("dashboard"), lambda: self.page._open_game_hub())):
            self.open("investigation", investigation_id=self.inv["id"])
            self.page._set_tab("notes")
            self.conclude(f"Sonuç {number}")
            leave()
            self.assertEqual(self.inv["conclusion"], f"Sonuç {number}")

    def test_deleted_file_is_not_saved_again(self):
        self.conclude("Yarım kalan")
        with mock.patch("tkinter.messagebox.askyesno", side_effect=(False, True)):
            self.page._delete(self.inv["id"])
            self.assertIsNotNone(self.data.get_investigation(self.inv["id"]))
            self.page._delete(self.inv["id"])
        self.assertEqual((self.page.current_id, self.page._autosave_job), (None, None))
        self.assertIsNone(self.data.get_investigation(self.inv["id"]))

    def test_subject_on_the_cover(self):
        """Dosyanın konusu fareyle kızarır (başka bir yazı değil) ve kaydını açar."""
        view = self.page.case_view

        def colors():
            return {view.itemcget(item, "text"): view.itemcget(item, "fill") for item in view.find_withtag("kapak") if view.type(item) == "text"}
        before, name = colors(), "Karakter: Batman"
        item = next(i for i in view.find_withtag("kapak") if view.type(i) == "text" and view.itemcget(i, "text") == name)
        x0, y0, x1, y1 = view.bbox(item)
        spot = view.spot_at((x0 + x1) / 2, (y0 + y1) / 2)
        spot["hover"](True)
        self.assertEqual([text for text, color in colors().items() if color != before[text]], [name])
        spot["hover"](False)
        self.assertEqual(colors(), before)
        with mock.patch.object(self.app, "show_page") as show:
            spot["command"]()
        show.assert_called_once_with("comicverse", character_id="batman")
        general = self.data.create_investigation({"title": "Konusuz", "subject_kind": "", "subject_id": ""})
        self.page.select(general["id"])
        self.assertIn("Genel araştırma", colors())

    def test_steps_lead_to_the_work(self):
        page = self.page
        for step, tab in (("evidence", "board"), ("notes", "notes"), ("evidence", "board"), ("conclusion", "notes")):
            page._go_step(step)
            self.assertEqual(page.tab, tab)
            self.wait(.08)
        page._go_step("question")
        dialog, = self.dialogs()
        dialog.cancel()
        page._set_tab("board")
        page._go_step("complete")                                             # Sonuç yazılmadan kapanmaz
        self.assertEqual((self.told(), page.tab, self.inv["status"]), ("Dosyayı kapatmadan önce sonucu yazın", "notes", "acik"))

    def test_close_and_reopen(self):
        page = self.page
        self.conclude("u" * 3001)
        with mock.patch("tkinter.messagebox.showerror") as error:
            self.assertFalse(page._complete(self.inv["id"]))
        error.assert_called_once()
        self.conclude("Dosya bitti.")                                         # Kaydedilmesi beklenmeden kapatılır
        press(self.sheet, "Kaydet ve dosyayı kapat")
        self.assertEqual((self.inv["status"], self.inv["conclusion"]), ("tamamlandi", "Dosya bitti."))
        self.assertIn("DOSYA KAPANDI", written(self.board))
        self.assertIn("Dosya bitti.", written(self.sheet))
        press(page.case_view, "Geri aç")                                      # STACK: POP
        self.assertEqual(self.inv["status"], "acik")
        self.assertNotIn("DOSYA KAPANDI", written(self.board))
        page._reopen_last()
        self.assertIn("Yığın boş", self.told())

    def test_report(self):
        self.data.add_note(self.inv["id"], "Rapora giren not.")
        path = os.path.join(TEMP_DIR, "rapor.md")
        with mock.patch("tkinter.filedialog.asksaveasfilename", side_effect=("", path, TEMP_DIR)) as ask, \
                mock.patch("tkinter.messagebox.showerror") as error:
            self.page._export_report(self.inv["id"])                          # Vazgeçti
            self.assertFalse(os.path.exists(path))
            self.page._export_report(self.inv["id"])
            self.assertEqual(ask.call_args.kwargs["initialfile"], "deneme-dosyasi-rapor.md")
            self.assertEqual(self.told(), "Rapor kaydedildi")
            self.page._export_report(self.inv["id"])                          # Yazılamayan yer
        self.assertEqual(error.call_args.args[0], "Rapor kaydedilemedi")
        with open(path, encoding="utf-8") as handle:
            report = handle.read()
        self.assertIn("Deneme dosyası", report)
        self.assertIn("Rapora giren not.", report)


class FileListTests(CaseFileTests):
    def setUp(self):
        super().setUp()
        for number in range(2, 16):
            self.new(f"Dosya numara {number}")
        self.page._open_game_hub()
        self.view = self.page.list_view

    def files(self):
        return [spot for spot in self.view.spots if spot["tag"] == "dosya"]

    def search(self, text):
        self.page.search_entry.delete(0, "end")
        self.page.search_entry.insert(0, text)
        self.page._schedule_list_refresh()
        self.page._schedule_list_refresh()
        self.pump(lambda: self.page._search_job is None)

    def test_wheel(self):
        page = self.page
        self.assertGreater(page.pages, 1)
        page._turn(-1)
        self.assertEqual(page.first, 0)
        for _turn in range(page.pages + 2):
            page._turn(1)
        self.assertEqual(page.first, page.pages - 1)
        self.assertTrue(self.files())

    def test_search_and_filters(self):
        self.page._turn(1)
        self.search("numara 12")
        self.assertEqual((len(self.files()), self.page.first), (1, 0))
        self.files()[0]["command"]()
        self.assertEqual(self.data.get_investigation(self.page.current_id)["title"], "Dosya numara 12")
        self.assertTrue(self.page.escape())
        self.assertFalse(self.page.escape())
        self.search("zzzz")
        self.assertEqual(self.files(), [])
        self.assertIn("bos", self.view.photos)
        self.search("")
        self.page._set_filter("Tamamlanan")
        self.assertEqual(self.files(), [])
        self.page._set_filter("Açık")

    def test_next_in_the_queue(self):
        """[QUEUE] Sıradaki araştırılır: önce sıraya giren önce gelir; dosyası varsa o açılır."""
        self.data.clear_research_queue()
        self.data.enqueue_research("thor")
        self.data.enqueue_research("batman")
        for name in ("thor", "batman"):
            press(self.view, "Sıradakini araştır")
            self.assertEqual(self.data.get_investigation(self.page.current_id)["subject_id"], name)
            self.page._open_game_hub()
        press(self.view, "Sıradakini araştır")
        self.assertEqual(self.told(), "Araştırma sırası boş")


class EvidenceTests(CaseFileTests):
    """Kanıtların ilişki ağındaki yeri: pano, defter ve analiz aynı şeyi söyler."""

    def setUp(self):
        super().setUp()
        self.loner = self.data.add_character({"name": "Yalnız Kişi"})["id"]
        self.addCleanup(lambda: self.loner in self.data.characters and self.data.delete_character(self.loner))

    def test_evidence_without_a_connection(self):
        self.pin(f"character:{self.loner}")
        self.assertIn("bağlantı yok", written(self.board))
        self.assertIn("Konuya ilişki ağında bağlanamayan kanıt: Yalnız Kişi", written(self.sheet))
        self.page._set_tab("evidence")
        self.assertIn("İlişki ağında bağlantısı bulunamadı", written(self.sheet))
        self.page._toggle_evidence("character", self.loner)
        self.assertTrue(any("Panoda kanıt yok" in text for text in written(self.sheet)))

    def test_subject_without_a_connection_and_deleted(self):
        case = self.new("Yalnız dosya", self.loner)
        self.page.select(case["id"])
        self.assertIn("İlişki ağında bağlantılı karakter yok.", written(self.sheet))
        self.data.delete_character(self.loner)
        self.open("investigation")
        self.assertTrue(any("konusu silinmiş" in text for text in written(self.sheet)))
        self.assertTrue(any(text.startswith("Karakter: Yalnız Kişi") for text in written(self.page.case_view)))
        self.assertEqual([item["key"] for item in self.board.items], ["subject"])
        self.data.delete_investigation(case["id"])                           # Dosya başka yerde silindi: listeye dönülür
        self.open("investigation")
        self.assertIsNone(self.page.current_id)

    def test_shared_neighbours_are_offered(self):
        """[GRAPH] Panodaki en az iki kişiyle bağlantılı olanlar ipucudur; tıklanınca iğnelenir."""
        self.pin(JOKER, "character:robin")
        leads = self.data.investigation_insights(self.inv)["leads"]
        self.assertTrue(leads)
        self.assertTrue(any(text.startswith(f"panodaki {len(leads[0]['links'])} kişiye bağlı") for text in written(self.sheet)))
        self.page._toggle_evidence("character", leads[0]["id"])
        self.assertTrue(self.data.is_evidence(self.inv, "character", leads[0]["id"]))

    def test_verdicts_in_the_evidence_list(self):
        self.page._new_case(level="kolay", case_type="ortak")
        case = self.data.get_investigation(self.page.current_id)
        self.page._set_tab("evidence")
        self.assertIn("Vakanın kişisi", written(self.sheet))
        ends, kind = {case["subject_id"], case["goal"]["target"]}, case["goal"].get("rel")
        linked = {c for c in self.data.characters.ids() if c not in ends and all(self.data.graph.has_edge(c, end) for end in ends)}
        answers = {c for c in linked if not kind or all(self.data.graph.get_edge(c, end)["type"] == kind for end in ends)}      # ("ikisinin de düşmanı…")
        wrong = next(c for c in self.data.characters.ids() if c not in ends | linked)
        self.page._toggle_evidence("character", wrong)
        self.assertTrue(any(text.startswith("YANLIŞ TAHMİN") for text in written(self.sheet)))
        case["created_at"] = "2020-01-01 10:00"                              # Süre de yazılsın
        self.page._toggle_evidence("character", answers.pop())
        self.assertTrue(any(text.startswith("DOĞRU CEVAP") for text in written(self.sheet)))
        self.page._open_game_hub()                                           # İlanda çözülen vaka ve en iyi süre
        self.assertGreater(self.data.case_stats()["by_type"]["ortak"]["solved"], 0)

    def test_tall_pile_of_closed_files(self):
        """[STACK] Yığına sığmayan dosyalar sayıyla söylenir; üsttekiler tıklanır."""
        for number in range(9):
            case = self.new(f"Biten dosya {number}")
            self.data.set_conclusion(case["id"], "Bitti.")
            self.data.complete_investigation(case["id"])
        with mock.patch.object(self.page.list_view, "ink", wraps=self.page.list_view.ink) as ink:
            self.page._open_game_hub()
        hidden = [call.args[2] for call in ink.call_args_list if "dosya daha" in str(call.args[2])]
        shown = 9 - int(re.search(r"\d+", hidden[0]).group())
        self.assertGreater(shown, 0)
        pile = [spot for spot in self.page.list_view.spots if spot["tag"] == "" and spot["command"] and getattr(spot["command"], "__defaults__", None)]
        titles = [self.data.get_investigation(spot["command"].__defaults__[0]) for spot in pile
                  if self.data.get_investigation(spot["command"].__defaults__[0])]
        self.assertEqual({case["title"] for case in titles}, {f"Biten dosya {number}" for number in range(9 - shown, 9)})


class CaseTests(CaseFileTests):
    def play(self, kind):
        self.page._new_case(level="kolay", case_type=kind)
        return self.data.get_investigation(self.page.current_id)

    def status(self):
        return self.data.goal_status(self.data.get_investigation(self.page.current_id))

    def test_hints_solve_every_case(self):
        for kind in CASE_TYPES:
            with self.subTest(kind=kind):
                case = self.play(kind)
                for _step in range(12):
                    self.page._hint()
                    hint = self.status()["hint"]
                    if hint:
                        self.page._toggle_evidence(hint["kind"], hint["id"])
                    elif kind == "supheli" and not self.status()["clues_left"]:
                        self.page._toggle_evidence("character", case["goal"]["target"])
                    if self.status()["solved"]:
                        break
                self.assertTrue(self.status()["solved"])
                self.assertIn("Vaka çözüldü!", self.told())
                self.assertGreater(self.status()["hints"], 0)
                press(self.sheet, "Kapat ve sıradaki vaka")
                self.assertEqual(case["status"], "tamamlandi")
                following = self.data.get_investigation(self.page.current_id)["goal"]
                self.assertEqual((following["type"], following["level"]), (kind, "kolay"))

    def test_wrong_guess(self):
        case = self.play("supheli")
        wrong = next(c["id"] for c in self.data.characters.all() if c["id"] != case["goal"]["target"])
        self.page._toggle_evidence("character", wrong)
        self.assertIn("Yanlış suçlama", self.told())
        self.assertEqual((self.status()["wrong"], self.status()["solved"]), (1, False))
        self.page._complete(case["id"])                                       # Çözülmeden kapanmaz
        self.assertIn("önce çözün", self.told())
        self.assertEqual(case["status"], "acik")

    def test_case_with_a_deleted_character(self):
        created = self.data.add_character({"name": "Silinecek", "allies": "Batman"})["id"]
        case = self.play("ortak")
        case["goal"]["target"] = created
        self.data.delete_character(created)
        self.page.refresh_current()
        self.assertTrue(any("silinmiş" in text for text in written(self.sheet)))

    def test_random_case(self):
        self.page._new_case(case_type="rastgele")
        self.assertIn(self.data.case_type(self.data.get_investigation(self.page.current_id)["goal"]), CASE_TYPES)


if __name__ == "__main__":
    unittest.main()
