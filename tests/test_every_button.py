"""
Her düğmeye basan test. Bölümler dolu verilerle açılır; ekrandaki her tür düğmenin, satırın ve bağlantının üstüne gelinir ve tıklanır,
onay penceresine bir kez "hayır", bir kez "evet" denir. Hiçbirinde beklenmeyen bir hata olmamalı. Görünen her düğme de gerçekten
tıklanabilmeli: ne başka bir alan üstünü örtmeli ne de pencerenin dışında kalmalı. Aynı bölümlere programın izin verdiği en küçük
pencerede, en büyük yazılarla da bakılır.
"""

import os
import re
import shutil
import unittest
from unittest import mock

import testenv   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from hidden_app import HiddenAppTests  # noqa: E402
from test_collection import make_test_comic  # noqa: E402
from app import config  # noqa: E402
from app.core.data_manager import DataManager  # noqa: E402

COPY = os.path.join(testenv.TEMP_DIR, "kopya")   # dolu verilerin saklandığı yer
BUTTON = re.compile(r"b(.+?)-?\d+-?\d+0")        # InkCanvas.label_button'ın resimlerine verdiği ad


def canvases(part):
    """Ekranda görünen bütün tıklanabilir tuvaller."""
    from app.ui.office import InkCanvas
    found = [part] if isinstance(part, InkCanvas) and part.winfo_viewable() else []
    for child in part.winfo_children():
        found += canvases(child)
    return found


def unreachable(view):
    """Üstü başka bir tıklama alanıyla örtülmüş ya da pencereye sığmamış düğmelerin yazıları."""
    looks = {str(photo): BUTTON.fullmatch(name)[1] for name, photo in view.photos.items() if BUTTON.fullmatch(str(name))}
    wrong, width, height = [], view.winfo_width(), view.winfo_height()
    if view.cget("scrollregion"):                # kaydırılan kâğıt
        height = max(height, float(view.tk.splitlist(view.cget("scrollregion"))[3]))
    for item in view.find_all():
        if view.type(item) != "image" or view.itemcget(item, "image") not in looks or view.itemcget(item, "state") == "hidden":
            continue
        x0, y0, x1, y1 = view.bbox(item)
        for part in (.12, .5, .88):
            spot = view.spot_at(x0 + (x1 - x0) * part, (y0 + y1) / 2)
            corner = spot and spot["shape"][0]
            if not corner or abs(corner[0] - x0) > 2 or abs(corner[1] - y0) > 2 or x0 < -2 or y0 < -2 or x1 > width + 2 or y1 > height + 2:
                wrong.append(looks[view.itemcget(item, "image")])
                break
    return wrong


def misplaced_glow(view):
    """Fare üstüne gelince kendisi değil başka bir yer parlayan, hiç parlamayan ya da fare gidince eski hâline dönmeyen alanlar.
    Her türden bir taneye bakılır; seçili sekme gibi zaten parlak duranlar sayılmaz."""
    def looks():
        return {item: (view.coords(item), view.tk.call(view._w, "itemconfigure", item)) for item in view.find_all()}
    before, wrong, dark = looks(), [], {}
    for spot in view.spots[:]:
        kind = getattr(spot["hover"], "__code__", spot["hover"])
        if kind is None or not dark.get(kind, True):
            continue
        xs, ys = zip(*spot["shape"])
        name = f"{getattr(kind, 'co_qualname', kind)} {[round(v) for v in (min(xs), min(ys), max(xs), max(ys))]}"
        spot["hover"](True)
        boxes = [view.bbox(item) for item, look in looks().items() if look != before.get(item)]
        dark[kind] = "" if boxes else f"{name}: parlamıyor"
        if boxes and not any(box and box[0] < max(xs) and box[2] > min(xs) and box[1] < max(ys) and box[3] > min(ys) for box in boxes):
            wrong.append(f"{name}: parlayan {boxes}")
        spot["hover"](False)
        if looks() != before:
            wrong.append(f"{name}: eski hâline dönmedi")
            before = looks()
    return wrong + [name for name in dark.values() if name]


class ButtonTests(HiddenAppTests):
    SIZE, SCALE = "1440x880", 1.0

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.app.geometry(f"{cls.SIZE}+-30000+-30000")
        cls.app.update()
        if not os.path.exists(COPY):
            ButtonTests.fill(cls.app.data)

    @classmethod
    def fill(cls, data):
        """Her bölümde bir şeyler olsun."""
        comics = [comic["id"] for comic in data.search_comics(sort="title")]
        for number, comic_id in enumerate(comics[:14]):
            data.set_reading_status(comic_id, ("okundu", "okunacak", "okunuyor")[number % 3])
            data.toggle_favorite_comic(comic_id)
        for number, comic_id in enumerate(comics[:8]):
            data.set_rating(comic_id, 1 + number % 5)
            data.set_personal_note("comic", comic_id, "Bu çizgi roman için bir not.")
        for char_id in ("batman", "joker", "spider-man", "thor", "hulk", "robin", "iron-man", "venom", "thanos"):
            data.toggle_favorite_character(char_id)
            data.enqueue_research(char_id)
        data.enqueue_research("civil-war", "event")
        cls.character = data.add_character({"name": "Kendi Karakterim", "allies": "Batman", "description": "Bir deneme."})["id"]
        cls.event = data.add_event({"title": "Kendi Olayım", "year": "2001", "characters": "Batman, Joker"})[0]["id"]
        cls.comic = make_test_comic(data, "Kendi Kitabım")
        data.update_reading_progress(cls.comic, 2, 3)
        data.add_relationship(cls.character, "joker", "dusman", "Deneme")
        data.set_rating(cls.comic, 4)
        cls.closed = data.create_investigation({"title": "Kapanmış dosya", "subject_kind": "event", "subject_id": "civil-war",
                                                "question": "Kim haklıydı?"})["id"]
        data.toggle_evidence(cls.closed, "character", "iron-man")
        data.add_note(cls.closed, "İki taraf da.")
        data.set_conclusion(cls.closed, "Kimse.")
        data.complete_investigation(cls.closed)
        cls.case = data.create_investigation({"title": "Açık dosya", "subject_kind": "character", "subject_id": "batman",
                                              "question": "Kim bu?"})["id"]
        for kind, ref_id in (("character", "joker"), ("character", "robin"), ("character", "thor"), ("comic", comics[0]), ("event", "civil-war")):
            data.toggle_evidence(cls.case, kind, ref_id)
        data.add_note(cls.case, "İlk not.")
        data.add_note(cls.case, "İkinci not.")
        cls.goals = [data.create_case(kind)["id"] for kind in ("zincir", "supheli", "olay", "ortak")]
        for folder in ("db", os.path.join("library", "uploads")):
            shutil.copytree(os.path.join(testenv.TEMP_DIR, folder), os.path.join(COPY, folder))

    def setUp(self):
        super().setUp()
        for target in ("filedialog.askopenfilename", "filedialog.askopenfilenames", "filedialog.asksaveasfilename"):
            self.patch(f"tkinter.{target}", return_value="")
        for name in ("showinfo", "showwarning"):
            self.patch(f"tkinter.messagebox.{name}")
        self.patch("os.startfile", create=True)
        self.seen = set()                            # basılmış düğme türleri
        self.restore()

    def patch(self, target, **options):
        patch = mock.patch(target, **options)
        self.addCleanup(patch.stop)
        return patch.start()

    def restore(self):
        """Veriler ilk hâline döner."""
        testenv.fresh_db()
        shutil.rmtree(os.path.join(testenv.TEMP_DIR, "backups"), ignore_errors=True)      # (silmeden önce alınan otomatik yedekler)
        shutil.copytree(COPY, testenv.TEMP_DIR, dirs_exist_ok=True)
        data = DataManager()
        data.user["settings"]["ui_scale"] = self.SCALE
        self.app.reload_data(data=data)
        self.app.open_reader = self.app.open_doom = mock.Mock()          # okuyucu ve intro kendi testlerinde açılır

    def show(self, key, prepare, record):
        """Bölümü bu hâliyle açar; görünen tıklama alanlarını döndürür."""
        page = self.open(key, **record)
        if prepare:
            prepare(page)
            self.app.update()
        return [spot for view in canvases(page) for spot in view.spots]

    def look(self, key, prepare, record):
        """Açılışta hata yok; düğmelerin hepsi erişilebilir ve fareye doğru yerde karşılık verir."""
        spots = self.show(key, prepare, record)
        with self.subTest(section=key, record=record):
            self.assertEqual(self.errors, [])
            self.assertEqual([name for view in canvases(self.app.pages[key]) for name in unreachable(view)], [])
            self.assertEqual([place for view in canvases(self.app.pages[key]) for place in misplaced_glow(view)], [])
            self.assertTrue(spots)
        return spots

    def walk(self, key, prepare=None, **record):
        """Bölümün bu hâlindeki her tür tıklama alanına basar (aynı türden, örneğin listedeki satırlardan, bir testte biri yeter)."""
        spots = self.look(key, prepare, record)

        def fresh():
            """Bölümün aynı hâli. Önceki tıklama bir süzgeci ya da görünümü değiştirdiyse sayfalar baştan kurulur."""
            now = self.show(key, prepare, record)
            if len(now) != len(spots):
                self.app.rebuild_pages()
                now = self.show(key, prepare, record)
            self.assertEqual(len(now), len(spots), f"{key} {record or ''}: açılışta düğme sayısı değişti")
            return now
        for number, spot in enumerate(spots):
            if spot["command"] is None:
                continue
            kind = getattr(spot["command"], "__code__", spot["command"])
            if kind not in self.seen:
                self.seen.add(kind)
                self.click(fresh, number, f"{key} {record or ''} {number}")

    def click(self, show, number, name):
        for answer in (False, True):
            spot, data, version = show()[number], self.app.data, self.app.data.version
            with self.subTest(button=name, answer=answer), mock.patch("tkinter.messagebox.askyesno", return_value=answer) as asked, \
                    mock.patch("tkinter.messagebox.showerror") as failed:
                if spot["hover"]:
                    spot["hover"](True)
                    spot["hover"](False)
                spot["command"]()
                self.app.update()
                for dialog in self.dialogs():
                    dialog.cancel()
                self.finish_chore()
                self.assertEqual(failed.call_args_list, [])
                self.assertEqual(self.errors, [])
            self.errors.clear()
            if self.app.data is not data or data.version != version:
                self.restore()
            if not asked.called:
                break


class RecordButtonTests(ButtonTests):
    def test_dashboard(self):
        self.walk("dashboard")

    def test_history(self):
        for leaf in (0, 1):
            self.walk("history", lambda page, n=leaf: page.turn(n - page.leaf), status_filter="Tümü")

    def test_collection(self):
        for tab in ("Favoriler", "Okuma listem", "Puanlarım", "Notlarım"):
            self.walk("collection", lambda page: [shelf.finish() for shelf in page.shelves], tab=tab)

    def test_events(self):
        self.walk("events", lambda page: page.show_list())
        for event_id, tab in (("civil-war", "Ne oldu?"), ("civil-war", "Zaman çizgisi"), (self.event, "Kimler vardı?")):
            self.walk("events", lambda page, t=tab: page.detail_view.select(t), event_id=event_id)


class CatalogButtonTests(ButtonTests):
    def test_comicverse(self):
        self.walk("comicverse", lambda page: page.show_list())
        for tab, _write in self.open("comicverse", character_id="batman").detail_view.tabs[:]:
            self.walk("comicverse", lambda page, t=tab: page.detail_view.select(t), character_id="batman")
        self.walk("comicverse", character_id=self.character)

    def test_library(self):
        self.walk("library", lambda page: (page.show_list(), [shelf.finish() for shelf in page.shelves]))
        self.walk("library", lambda page: (page.show_list(), page._scroll(9), [shelf.finish() for shelf in page.shelves]))
        for comic_id, tab in (("civil-war-1", "Hikâye"), ("civil-war-1", "Okuma"), (self.comic, "Künye")):
            self.walk("library", lambda page, t=tab: page.detail_view.select(t), comic_id=comic_id)


class CaseButtonTests(ButtonTests):
    def test_files(self):
        def files(page, name="Açık"):
            page.current_id = None
            page.refresh_current()
            page._set_filter(name)
        self.walk("investigation", files)
        self.walk("investigation", lambda page: files(page, "Tümü"))

    def test_open_file(self):
        def leaf(page, name):
            page._set_tab(name)
            page.note_box.insert("1.0", "Eklenecek not")
        for tab in ("board", "notes", "evidence"):
            self.walk("investigation", lambda page, t=tab: leaf(page, t), investigation_id=self.case)

    def test_cases_and_closed_file(self):
        for inv_id in self.goals:
            self.walk("investigation", lambda page: page._set_tab("board"), investigation_id=inv_id)
        self.walk("investigation", lambda page: page._set_tab("evidence"), investigation_id=self.closed)


class OtherButtonTests(ButtonTests):
    def test_map(self):
        def side(page, name, mode="kure", person=None):
            if page.mode != mode:
                page._toggle_mode()
            page._select_or_show(person) if person else page._clear_selection()
            page._set_side_tab(name)
        self.walk("relationship_map", lambda page: side(page, "Kişi"))
        self.walk("relationship_map", lambda page: side(page, "Kişi", person=self.character))
        self.walk("relationship_map", lambda page: side(page, "Yol bul", "duz"))
        self.walk("relationship_map", lambda page: side(page, "İlişki ekle", "duz", "batman"))

    def test_blackboard(self):
        for topic in (None, "Graph", "Dictionary", "Stack", "Queue"):
            self.walk("data_structures", lambda page, t=topic: page.open(t))

    def test_arcade(self):
        self.walk("arcade", lambda page: page.open_menu())
        for game in ("cards", "whoami", "defense"):
            self.walk("arcade", game=game)

    def test_settings(self):
        self.walk("settings")

    def test_doom(self):
        from app.ui.pages.doom_page import TABS
        for tab in TABS:
            self.walk("doom", tab=tab)


class SmallWindow:
    """En küçük pencere, en büyük yazılar: tıklanmaz, yalnızca bakılır."""
    SIZE, SCALE = "1180x720", max(config.UI_SCALES.values())

    def walk(self, key, prepare=None, **record):
        self.look(key, prepare, record)


class SmallRecordTests(SmallWindow, RecordButtonTests):
    pass


class SmallCatalogTests(SmallWindow, CatalogButtonTests):
    pass


class SmallCaseTests(SmallWindow, CaseButtonTests):
    pass


class SmallOtherTests(SmallWindow, OtherButtonTests):
    pass

if __name__ == "__main__":
    unittest.main()
