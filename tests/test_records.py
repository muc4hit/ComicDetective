"""
Kayıt bölümlerinin işlem testleri: karakter kartoteki, kitaplık ve olay çekmecesi. Kartları çevirme, rafları kaydırma, arama ve
süzgeçler; dosyalardaki düğmeler; ekleme, düzenleme, görsel verme ve silme.
"""

import os
import shutil
import tkinter as tk
import unittest
from unittest import mock

from PIL import Image

from testenv import TEMP_DIR   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from hidden_app import HiddenAppTests, buttons, mouse, press, tap, written  # noqa: E402
from app.core import images  # noqa: E402


def picture_file(name, size=(300, 400), color=(200, 30, 30)):
    """Geçici klasörde bir görsel; yolunu döndürür."""
    path = os.path.join(TEMP_DIR, name)
    Image.new("RGB", size, color).save(path)
    return path


def write(field, text):
    """Form alanına yazar."""
    start = "1.0" if isinstance(field, tk.Text) else 0
    field.delete(start, "end")
    field.insert(start, text)


def center(shape):
    return mouse(sum(p[0] for p in shape) / len(shape), sum(p[1] for p in shape) / len(shape))


class RecordTests(HiddenAppTests):
    def choosing(self, path):
        """Dosya seçme penceresinde bu dosya seçilmiş gibi."""
        return mock.patch("tkinter.filedialog.askopenfilename", lambda **_k: path)

    def answering(self, page, yes=True):
        """Onay penceresinde evet / hayır denmiş gibi."""
        return mock.patch(f"app.ui.pages.{page}.messagebox.askyesno", return_value=yes)

    def fill(self, **values):
        """Açılan formu doldurup kaydeder."""
        form = self.dialogs()[0]
        for name, text in values.items():
            write(form.fields[name], text)
        form.save()
        self.finish_chore()
        self.assertEqual(self.dialogs(), [])

    def search(self, page, text):
        """Arama fişine yazar; sonuçların gelmesini bekler."""
        write(page.search_entry, text)
        page._schedule_refresh()
        page._schedule_refresh()                                         # Yazarken her tuşta çağrılır: tek arama yapılır
        self.pump(lambda: page._search_job is None)


# =====================================================================
# KARTOTEK VE KARAKTER DOSYASI
# =====================================================================
class CatalogTests(RecordTests):
    def setUp(self):
        super().setUp()
        self.page = page = self.open("comicverse")
        page.search_entry.delete(0, "end")
        page.universe, page.only_favorites, page._grid_state = "Tümü", False, None
        page.show_list()
        page.list_view.redraw()
        self.view, self.car = page.list_view, page.carousel
        self.car.go_to(0)

    def test_cards_turn_like_a_ring(self):
        car, count = self.car, len(self.page.results)
        self.assertEqual(count, len(self.app.data.characters))
        car.turn(-1)
        self.assertEqual((car.index, car.current()), (count - 1, self.page.results[-1]))
        self.assertIn(f"{count} / {count}", written(self.view))
        car.go_to(2)                                                     # Halkanın kısa yönünden: sondan başa
        self.assertEqual((car.target, car.index), (2, 2))
        car.go_to(-1)
        self.assertEqual(car.index, count - 1)
        ruler = [spot for spot in self.view.spots if spot["tag"] == "alt"][-24:]
        ruler[12]["command"]()                                           # Cetvelin ortasına tıkla
        self.assertAlmostEqual(car.index, count / 2, delta=count / 20)

    def test_click_and_drag(self):
        car, view = self.car, self.view
        side = car._quad(1)
        right = max(p[0] for p in side)
        view._click(mouse(right - 8, sum(p[1] for p in side) / 4))       # Yandaki kart: ortaya gelir
        self.assertEqual((car.index, self.page.current_id), (1, None))
        car._press(mouse(700, view.h / 2))
        car._dragging(mouse(695, view.h / 2))                            # Elin titremesi sürükleme sayılmaz
        self.assertEqual(car.index, 1)
        car._dragging(mouse(700 - car.width * .84, view.h / 2))          # İki kart sola
        self.assertEqual(car.index, 3)
        car._clicked(car.target)                                         # Sürükleme bitince tıklama sayılmaz
        self.assertIsNone(self.page.current_id)
        car._release(mouse())
        self.pump(lambda: car._drag is None)
        character = car.current()
        view._click(center(car._quad(0)))                                # Ortadaki kart: dosyası açılır
        self.assertEqual(self.page.current_id, character["id"])

    def test_cards_glide_to_their_place(self):
        car = self.car
        self.settings(animations="on")
        car.turn(3)
        self.assertIsNotNone(car._job)
        self.pump(lambda: car._job is None and not car.asked)
        self.assertEqual((car.pos, car.index), (3.0, 3))
        car.go_to(len(car.items) // 2)                                   # Uzaktaki kart: yakınından başlanır
        self.pump(lambda: car._job is None)
        self.assertEqual(car.pos, float(car.target))
        shown = {car.items[i % len(car.items)]["id"] for _far, i in car._visible(car.pos)}
        self.pump(lambda: shown <= {key[0] for key in car.sharp})        # Duran kartların hepsi keskinleşir

    def test_changed_card_is_drawn_again(self):
        car = self.car
        self.pump(lambda: not car.asked)
        first = car.current()["id"]
        face = car.big[first]
        car.forget(first)
        self.assertNotIn(first, car.big)
        car.draw()
        self.pump(lambda: first in car.big)
        self.assertIsNot(car.big[first], face)
        car.forget()
        self.assertEqual((car.big, car.small, car.sharp), ({}, {}, {}))
        car.draw()

    def test_search_and_filters(self):
        page, data = self.page, self.app.data
        self.search(page, "bat")
        self.assertEqual(page.results, data.search_characters("bat", None))
        self.assertIs(self.car.current(), page.results[0])
        self.search(page, "qwxzq")
        self.assertEqual((page.results, buttons(self.view, "Dosyayı aç")), ([], []))
        self.assertIn("bos", self.view.photos)
        page._open_current()                                             # Kart yok: Enter etkisiz
        self.car.turn(1)
        self.assertIsNone(page.current_id)
        self.search(page, "")
        press(self.view, "DC")
        self.assertEqual({character["universe"] for character in page.results}, {"DC"})
        press(self.view, "Tümü")
        self.assertEqual(len(page.results), len(data.characters))

    def test_favorites(self):
        page, data = self.page, self.app.data
        first = self.car.current()["id"]
        press(self.view, "Favoriye ekle")
        self.assertTrue(data.is_favorite_character(first))
        press(self.view, "Favoriler")
        self.assertEqual([character["id"] for character in page.results], [first])
        self.assertEqual(self.car.side, 0)                               # Tek kart: yanında kendisi görünmez
        press(self.view, "Favoriden çıkar")
        self.assertEqual(page.results, [])
        press(self.view, "Favoriler")
        self.assertEqual(len(page.results), len(data.characters))
        page.open_from_grid(first)
        press(page.detail_view, "Favorilere ekle")
        press(page.detail_view, "Favoride")
        self.assertFalse(data.is_favorite_character(first))

    def test_dossier_buttons(self):
        page, data = self.page, self.app.data
        press(self.view, "Dosyayı aç")
        dossier, subject = page.detail_view, page.current_id
        press(dossier, "Sıraya ekle")
        self.assertTrue(data.is_in_research_queue(subject))
        press(dossier, "Sırada")                                         # İkinci kez eklenmez
        self.assertEqual(len(data.research_queue), 1)
        press(dossier, "Kürede göster")
        self.assertEqual((self.app.current_key, self.app.pages["relationship_map"].selected), ("relationship_map", subject))
        self.app.show_page("comicverse")
        self.assertEqual(page.current_id, subject)                       # Dosya açık kalmıştı
        press(dossier, "Araştır")
        self.assertEqual(self.app.current_key, "investigation")
        investigation = data.get_investigation(self.app.pages["investigation"].current_id)
        self.assertEqual(investigation["subject_id"], subject)

    def test_portrait_is_given_and_taken_back(self):
        page, data = self.page, self.app.data
        page.open_from_grid("thor")
        with self.choosing(""):                                          # Pencere kapatıldı
            press(page.detail_view, "Görsel ekle")
        self.assertIsNone(self.app.chore)
        with self.choosing(os.path.join(TEMP_DIR, "yok.jpg")), mock.patch("app.ui.pages.comicverse.messagebox.showerror") as error:
            press(page.detail_view, "Görsel ekle")
            self.finish_chore()
        self.assertEqual(error.call_count, 1)
        with self.choosing(picture_file("thor.jpg")):
            press(page.detail_view, "Görsel ekle")
            self.finish_chore()
        self.assertTrue(images.character_image_path(data.get_character("thor")))
        with self.answering("comicverse", False):
            press(page.detail_view, "Görseli kaldır")
        self.assertTrue(buttons(page.detail_view, "Görseli değiştir"))
        with self.answering("comicverse"):
            press(page.detail_view, "Görseli kaldır")
        self.assertIsNone(images.character_image_path(data.get_character("thor")))
        self.assertTrue(buttons(page.detail_view, "Görsel ekle"))

    def test_own_character_from_start_to_end(self):
        page, data = self.page, self.app.data
        press(self.view, "Yeni karakter")
        self.fill(name="Deneme Kahramanı", description="Formdan eklendi.")
        mine = page.current_id
        self.assertEqual(data.character_name(mine), "Deneme Kahramanı")
        self.assertIn("Formdan eklendi.", written(page.detail_view.body))
        press(page.detail_view, "Düzenle")
        self.fill(name="Yeni Adı", team="Deneme Takımı")
        self.assertEqual(data.character_name(mine), "Yeni Adı")
        self.assertIn("Deneme Takımı", written(page.detail_view))
        with self.answering("comicverse", False):
            press(page.detail_view, "Sil")
        self.assertIn(mine, data.characters)
        with self.answering("comicverse"):
            press(page.detail_view, "Sil")
        self.assertNotIn(mine, data.characters)
        self.assertIsNone(page.current_id)                               # Kartoteğe dönüldü, kartı da gitti
        self.assertNotIn(mine, {character["id"] for character in page.results})

    def test_own_character_and_its_relations(self):
        """Ansiklopedide olmayan dost yalnızca yazıdır; olan dost ilişki ağına da girer ve tıklanır."""
        page, data, leaf = self.page, self.app.data, self.page.detail_view.body
        press(self.view, "Yeni karakter")
        self.fill(name="Yalnız Kahraman", allies="Olmayan Biri")
        mine = page.current_id
        page.detail_view.select("Bağlantılar")
        self.assertIn("Olmayan Biri", written(leaf))
        self.assertTrue(any("ilişki haritasında bağlantısı yok" in text for text in written(leaf)))
        press(page.detail_view, "Düzenle")
        self.fill(allies="Olmayan Biri, Batman")
        self.assertFalse(any("ilişki haritasında bağlantısı yok" in text for text in written(leaf)))
        press(leaf, "Batman")
        self.assertEqual(page.current_id, "batman")
        page.escape()
        self.assertEqual(page.current_id, mine)
        page.detail_view.select("Arşiv")
        self.assertTrue(any("kayıtlı bir olay yok" in text for text in written(leaf)))
        with self.answering("comicverse"):
            press(page.detail_view, "Sil")
        self.assertNotIn(mine, data.characters)


# =====================================================================
# KİTAPLIK VE ÇİZGİ ROMAN DOSYASI
# =====================================================================
class LibraryPageTests(RecordTests):
    def setUp(self):
        super().setUp()
        self.page = page = self.open("library")
        page.search_entry.delete(0, "end")
        page.show_list()
        page._set(universe="Tümü", only_mine=False, sort="Ada göre")
        self.view = page.list_view

    def test_shelves_scroll(self):
        page, view = self.page, self.view
        titles = [title for title, _comics in page.rows]
        self.assertIn("Marvel", titles)
        page._scroll(1)
        self.assertEqual(page.top, 1)
        press(view, "Yukarı")
        self.assertEqual((page.top, buttons(view, "Yukarı")), (0, []))
        for _turn in range(9):
            page._scroll(1)
        self.assertEqual((page.top, buttons(view, "Aşağı")), (len(page.rows) - 3, []))
        page._scroll(-9)

    def test_books_slide_on_their_shelf(self):
        page, view = self.page, self.view
        page.top = next(i for i, (title, _comics) in enumerate(page.rows) if title == "Marvel")
        page._fill_shelves()
        index = next(i for i in range(3) if page.rows[page.top + i][0] == "Marvel")
        shelf, comics = page.shelves[index], page.rows[page.top + index][1]

        def on_shelf():
            shelf.finish()
            tags = {tag for item in view.find_withtag(shelf.tag) for tag in view.gettags(item)}
            return [comic["id"] for comic in comics if f"{shelf.tag}_{comic['id']}" in tags]
        first = on_shelf()
        self.assertLess(len(first), len(comics))                         # Hepsi bir sıraya sığmaz
        self.assertEqual((first, buttons(view, "Önceki")), ([comic["id"] for comic in comics[:len(first)]], []))
        press(view, "Sonraki", len(buttons(view, "Sonraki")) - 1)        # (raflar yukarıdan aşağı çizilir: en alttaki dolu raf)
        moved = next(title for title, offset in page.offsets.items() if offset)
        self.assertTrue(buttons(view, "Önceki"))
        press(view, "Önceki")
        self.assertEqual((buttons(view, "Önceki"), on_shelf()), ([], first))
        page._slide("Marvel", 999)                                       # Sona gelindi: son kitaplar görünür, sıra boş kalmaz
        self.assertEqual(on_shelf(), [comic["id"] for comic in comics[-len(first):]])
        self.assertIn(moved, dict(page.rows))

    def test_book_under_the_mouse_steps_forward(self):
        page, view, shelf = self.page, self.view, self.page.shelves[0]
        shelf.finish()
        name = next(iter(shelf.photos))                                  # rafın ilk kitabı
        book, spot = view.find_withtag(name)[0], next(spot for spot in view.spots if spot["tag"] == "raf0")

        def look():
            return view.itemcget(book, "image"), view.coords(book)
        rest = look()
        view._move(center(spot["shape"]))
        self.assertNotEqual(look(), rest)
        view._set_hot(None)
        self.assertEqual(look(), rest)
        view._click(center(spot["shape"]))
        self.assertEqual(f"raf0_{page.current_id}", name)

    def test_search_and_filters(self):
        page, view, data = self.page, self.view, self.app.data
        self.search(page, "batman")
        self.assertEqual(page.results, data.search_comics("batman"))
        self.assertEqual(page.rows[0][0], f"Sonuçlar: {len(page.results)} çizgi roman")
        self.search(page, "qwxzq")
        self.assertEqual(page.rows, [])
        self.assertIn("bos", view.photos)
        self.search(page, "")
        with mock.patch.object(page, "_fill_shelves", wraps=page._fill_shelves) as fill:
            press(view, "DC")
            self.assertEqual(fill.call_count, 1)                         # Raflar tıklama başına bir kez dizilir
        self.assertEqual({comic["universe"] for comic in page.results}, {"DC"})
        press(view, "Tümü")
        for name, key in (("Ada göre", "Yıla göre"), ("Yıla göre", "Yeniden eskiye"), ("Yeniden eskiye", "Ada göre")):
            press(view, name)
            self.assertEqual(page.sort, key)
            if key == "Yıla göre":
                years = [comic.get("year") or 0 for comic in page.results if comic.get("year")]
                self.assertEqual(years, sorted(years))
        press(view, "Yüklediklerim")
        self.assertEqual(page.results, [])
        press(view, "Yüklediklerim")
        self.assertEqual(len(page.results), len(data.comics))

    def test_empty_first_shelf_is_no_problem(self):
        page = self.page
        with mock.patch.object(page.detail_view, "rehearse") as rehearse:
            page.encore()
            page.rows = [("Yüklediklerim", []), ("Marvel", [self.app.data.get_comic("civil-war-1")])]
            page.encore()
            self.assertEqual(rehearse.call_count, 2)
            page.rows = [("Yüklediklerim", [])]
            page.encore()
            self.assertEqual(rehearse.call_count, 2)

    def test_cover_is_given_and_taken_back(self):
        page, data = self.page, self.app.data
        page.open_detail("batman-1")
        comic = data.get_comic("batman-1")
        self.assertEqual(buttons(page.detail_view, "Kapağı sıfırla"), [])
        broken = os.path.join(TEMP_DIR, "bozuk.png")
        with open(broken, "wb") as handle:
            handle.write(b"resim degil")
        with self.choosing(broken), mock.patch("app.ui.pages.library.messagebox.showerror") as error:
            press(page.detail_view, "Kapağı değiştir")
            self.finish_chore()
        self.assertEqual((error.call_count, data.has_custom_cover(comic)), (1, False))
        with self.choosing(picture_file("kapak.jpg")):
            press(page.detail_view, "Kapağı değiştir")
            self.finish_chore()
        self.assertTrue(data.has_custom_cover(comic))
        press(page.detail_view, "Kapağı sıfırla")
        self.assertFalse(data.has_custom_cover(comic))

    def test_own_comic_from_start_to_end(self):
        page, data = self.page, self.app.data
        pages = [picture_file(f"sayfa{number}.png", (60, 90), (number * 60, 10, 10)) for number in range(1, 4)]
        press(self.view, "Yükle")
        with mock.patch("tkinter.filedialog.askopenfilenames", lambda **_k: pages):
            self.dialogs()[0]._choose_files()
        with mock.patch("app.ui.pages.library.messagebox.showinfo") as info:
            self.fill(title="Deneme Kitabı", characters="Batman, Olmayan Biri")
        self.assertIn("Olmayan Biri", info.call_args.args[1])
        mine = page.current_id
        comic = data.get_comic(mine)
        self.assertEqual((comic["title"], comic["page_count"], comic["characters"]), ("Deneme Kitabı", 3, ["batman"]))
        self.assertTrue(buttons(page.detail_view, "Oku"))
        with mock.patch("app.ui.pages.library.messagebox.showinfo"):
            press(page.detail_view, "Düzenle")
            self.fill(title="Yeni Kitap", characters="Batman")
        self.assertEqual(data.get_comic(mine)["title"], "Yeni Kitap")
        press(page.detail_view, "Favorilere ekle")
        self.assertTrue(data.is_favorite_comic(mine))
        page.show_list()
        self.assertEqual([c["id"] for c in dict(page.rows)["Yüklediklerim"]], [mine])
        page.open_detail(mine)
        with self.answering("library", False):
            press(page.detail_view, "Sil")
        self.assertIn(mine, data.comics)
        with self.answering("library"):
            press(page.detail_view, "Sil")
        self.assertNotIn(mine, data.comics)
        self.assertEqual((page.current_id, dict(page.rows)["Yüklediklerim"]), (None, []))

    def test_progress_and_missing_file(self):
        page, data, leaf = self.page, self.app.data, self.page.detail_view.body
        comic, _ = data.add_comic({"title": "Yarım Kitap"}, [picture_file(f"yarim{n}.png", (60, 90), (n * 60, 10, 10)) for n in (1, 2, 3)])
        page.open_detail(comic["id"])
        page.detail_view.select("Okuma")
        self.assertIn("3 sayfa, henüz okunmadı.", written(leaf))
        data.update_reading_progress(comic["id"], 2, 3)
        page.show_detail()
        self.assertTrue(any(text.startswith("Sayfa 2 / 3   (%66)") for text in written(leaf)))
        shutil.rmtree(data.comic_file_path(comic))
        data._check_comic_file(comic)                                    # (programın bir sonraki açılışında olduğu gibi)
        data.store.version += 1
        page.detail_view.select("Künye")
        self.assertIn("Dosya bulunamadı veya bozuk", written(leaf))
        page.show_detail()
        self.assertEqual(buttons(page.detail_view, "Oku"), [])
        with self.answering("library"):                                  # Dosyası olmayan kayıt da silinebilir
            press(page.detail_view, "Sil")
        self.assertNotIn(comic["id"], data.comics)

    def test_reading_state_and_stars(self):
        page, data = self.page, self.app.data
        page.open_detail("flashpoint-1")
        leaf = page.detail_view.body
        page.detail_view.select("Okuma")
        for label, status in (("Okunuyor", "okunuyor"), ("Okundu", "okundu"), ("Listede değil", None)):
            press(leaf, label)
            self.assertEqual((data.reading_record("flashpoint-1") or {}).get("status"), status)
        page._rate("flashpoint-1", 5)
        self.assertEqual(data.rating("flashpoint-1"), 5)
        page._rate("flashpoint-1", 0)
        page.detail_view.select("Hikâye")
        press(leaf, data.character_name(data.get_comic("flashpoint-1")["characters"][0]))
        self.assertEqual(self.app.current_key, "comicverse")


# =====================================================================
# OLAY ÇEKMECESİ VE OLAY DOSYASI
# =====================================================================
class EventPageTests(RecordTests):
    def setUp(self):
        super().setUp()
        self.page = page = self.open("events")
        page.search_entry.delete(0, "end")
        page.show_list()
        page._set(universe="Tümü", sort="Yayın tarihine göre")
        page.select(0)
        self.view = page.list_view

    def test_drawer(self):
        page, view = self.page, self.view
        years = [event.get("year") or 0 for event in page.results]
        self.assertEqual(years, sorted(years))
        page.select(3)
        self.assertIn(self.app.data.event_period(page.selected()), written(view))
        page.select(-5)                                                  # Baştan öncesi yok
        self.assertEqual(page.index, 0)
        page.select(999)
        self.assertEqual(page.index, len(page.results) - 1)
        page.select(6)
        folders = [spot for spot in view.spots if spot["tag"] == "dosya"][:13]
        folders[2]["command"]()                                          # Arkadaki dosyanın kulakçığına tıkla
        self.assertEqual(page.index, 2)
        press(view, "Dosyayı aç")
        opened = page.current_id
        self.assertEqual(opened, page.results[2]["id"])
        self.assertTrue(page.escape())
        self.assertEqual(page.selected()["id"], opened)                  # Bakılan dosya çekili kalır

    def test_search_and_filters(self):
        page, view, data = self.page, self.view, self.app.data
        self.search(page, "crisis")
        self.assertEqual(page.results, data.search_events("crisis", None, "year"))
        self.search(page, "qwxzq")
        self.assertEqual((page.results, page.selected()), ([], None))
        self.assertIn("bos", view.photos)
        page._open_selected()
        page.select(3)
        self.assertIsNone(page.current_id)
        self.search(page, "")
        with mock.patch.object(page, "_fill_drawer", wraps=page._fill_drawer) as fill:
            press(view, "Marvel")
            self.assertEqual(fill.call_count, 1)                         # Çekmece tıklama başına bir kez çizilir
        self.assertEqual({event["universe"] for event in page.results}, {"Marvel"})
        press(view, "Yayın tarihine göre")
        order = [event.get("story_order") or 0 for event in page.results]
        self.assertEqual((page.sort, order), ("Hikâye sırasına göre", sorted(order)))

    def test_folder_buttons(self):
        page, view, data = self.page, self.view, self.app.data
        event = page.selected()
        press(view, "Sıraya ekle")                                       # Çekmecedeyken de çalışır
        self.assertTrue(data.is_in_research_queue(event["id"], "event"))
        self.assertTrue(any("araştırma sırasında" in text for text in written(view)))
        press(view, "Dosyayı aç")
        press(page.detail_view, "Sırada")
        self.assertEqual(len(data.research_queue), 1)
        page.detail_view.select("Zaman çizgisi")
        others = data.search_events(universe=event["universe"], sort="story")
        other = next(e for e in others[:6] if e["id"] != event["id"])
        press(page.detail_view.body, f"#{other.get('story_order') or '?'}   {other['title']}")
        self.assertEqual(page.current_id, other["id"])
        press(page.detail_view, "Araştır")
        self.assertEqual(self.app.current_key, "investigation")
        investigation = data.get_investigation(self.app.pages["investigation"].current_id)
        self.assertEqual((investigation["subject_kind"], investigation["subject_id"]), ("event", other["id"]))

    def test_own_event_from_start_to_end(self):
        page, data = self.page, self.app.data
        press(self.view, "Yeni olay")
        with mock.patch("app.ui.pages.event_files.messagebox.showinfo") as info:
            self.fill(title="Deneme Olayı", year="2001", characters="Batman, Olmayan Biri", description="Bir şeyler oldu.")
        self.assertIn("Olmayan Biri", info.call_args.args[1])
        mine = page.current_id
        self.assertEqual(data.get_event(mine)["characters"], ["batman"])
        self.assertIn("Bir şeyler oldu.", written(page.detail_view.body))
        press(page.detail_view, "Düzenle")
        self.fill(title="Yeni Olay", characters="Batman")
        self.assertEqual(data.get_event(mine)["title"], "Yeni Olay")
        page.show_list()
        self.assertEqual(page.selected()["id"], mine)
        self.assertTrue(buttons(self.view, "Sil"))                       # Kendi olayı: çekmeceden de silinebilir
        with self.answering("event_files", False):
            press(self.view, "Sil")
        self.assertIn(mine, data.events)
        with self.answering("event_files"):
            press(self.view, "Sil")
        self.assertNotIn(mine, data.events)
        self.assertNotIn(mine, {event["id"] for event in page.results})


if __name__ == "__main__":
    unittest.main()
