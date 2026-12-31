"""
İlişki küresi bölümünün testleri: küre (globe_view.py), düz harita (flat_map.py) ve sağdaki kâğıt (relationship_map.py).
"""

import math
import tkinter as tk
import unittest
from unittest import mock

from hidden_app import HiddenAppTests   # Önce gelmeli (veri klasörünü geçici klasöre yönlendirir)
from app import config  # noqa: E402
from app.ui import animation, flat_map  # noqa: E402
from app.ui.pages.relationship_map import FILTER_ALL  # noqa: E402


def mouse(x, y, delta=0):
    return mock.Mock(x=round(x), y=round(y), delta=delta)


class MapPageTests(HiddenAppTests):
    def setUp(self):
        super().setUp()
        self.app.data.user["settings"].update(animations="off", character_intro="off")
        self.app.show_page("relationship_map")
        self.app.update()
        self.page = page = self.app.pages["relationship_map"]
        if page.mode == "duz":
            page._toggle_mode()
        if page.universe_filter.get() != FILTER_ALL:
            page._set_universe(FILTER_ALL)
        page.globe_view.place, page.globe_view.zoom, page.flat.fresh = None, 1.0, True
        page.picked.clear()
        page._clear_selection()
        page._turn_to("Kişi")

    def written(self):
        """Sağdaki kâğıtta yazanlar."""
        sheet = self.page.side
        return [sheet.itemcget(item, "text") for item in sheet.find_all() if sheet.type(item) == "text"]

    def click(self, view, x, y):
        view._press(mouse(x, y))
        view._release(mouse(x, y))

    def flat_map(self):
        """Düz haritaya geçer; açılış hareketi bitince döndürür."""
        self.page._toggle_mode()
        flat = self.page.flat
        self.pump(lambda: not (flat._anim and flat._anim.running))
        return flat

    def assert_apart(self, circles, share=1.0):
        """Portreler (x, y, yarıçap) birbirinin üstüne binmiyor."""
        for i, (x, y, r) in enumerate(circles):
            for a, b, q in circles[i + 1:]:
                self.assertGreater(math.hypot(x - a, y - b), (r + q) * share)

    # ---- Küre
    def test_person_on_the_globe(self):
        page, globe = self.page, self.page.globe_view
        self.assertIn("Kürede bir portreye tıkla", " ".join(self.written()))
        x, y, _r, _kind, node = next(hit for hit in globe.hits if hit[3] == "kisi")
        self.click(globe, x, y)
        self.assertEqual(page.selected, node)
        relations = self.app.data.relations_of(node)
        self.assertTrue({relation["name"] for relation in relations} <= set(self.written()))
        self.assertEqual({hit[4] for hit in globe.hits}, {node, *(relation["id"] for relation in relations)})
        self.assertTrue(page.escape())                                   # Önce seçim bırakılır, sonra odaya dönülür
        self.assertIsNone(page.selected)
        self.assertFalse(page.escape())

    def test_crowded_place_opens_like_a_fan(self):
        page, globe = self.page, self.page.globe_view
        place_id = max(page.groups, key=lambda key: len(page.groups[key][1]))
        globe.rotate_to(place_id)                                        # Yer bize bakan yüze gelsin
        x, y, r = next(hit[:3] for hit in globe.hits if hit[3:] == ("yer", place_id))
        steps = [-.8, -.4, 0, .4, .8]                                    # (portrenin üstünde komşu yerlerin noktaları da durabilir)
        self.click(globe, *next((x + a * r, y + b * r) for a in steps for b in steps if globe._hit(x + a * r, y + b * r) == ("yer", place_id)))
        members = page.groups[place_id][1]
        fan = [hit for hit in globe.hits if hit[3] == "kisi"]
        self.assertEqual({hit[4] for hit in fan}, set(members))
        self.assert_apart([hit[:3] for hit in fan], .95)
        self.assertTrue({self.app.data.character_name(node) for node in members} <= set(self.written()))

    def test_turning_and_zooming(self):
        globe = self.page.globe_view
        angle = globe.globe.lon
        globe._press(mouse(globe.cx, globe.cy))
        globe._move(mouse(globe.cx + 80, globe.cy + 10))
        globe._release(mouse(globe.cx + 80, globe.cy + 10))
        self.assertLess(globe.globe.lon, angle)                          # Sağa sürüklenen kürenin batısı görünür
        self.assertIsNone(self.page.selected)
        radius = globe.radius
        for _turn in range(9):
            globe._wheel(1)
        self.assertAlmostEqual(globe.radius, radius * 2.4)               # En çok bu kadar büyür
        for _turn in range(9):
            globe._wheel(-1)
        self.assertAlmostEqual(globe.radius, radius)

    def test_motion_ends_with_a_settled_picture(self):
        """Hareket sürerken kareler Tk'ye uğramadan basılır; durunca zemine işlenir."""
        page = self.page
        self.app.data.user["settings"]["animations"] = "on"
        for view, act in ((page.globe_view, lambda: page._select("batman")), (page.globe_view, lambda: page.globe_view.set_zoom(1.5))):
            act()
            self.assertIsNotNone(view.holes)
            self.pump(lambda v=view: not v.busy)
            self.assertIsNone(view.holes)
        page.flat.forget()                                               # Harita yeni açılıyor gibi: portreler iğnelerinden çıkar
        page._toggle_mode()
        self.assertIsNotNone(page.flat.holes)
        self.pump(lambda: not page.flat._anim.running)
        self.assertIsNone(page.flat.holes)
        self.assertEqual(page.flat.positions, page.flat._layout(page.flat.scale))
        page.on_hide()

    # ---- Fare (animasyonlar açıkken)
    def test_double_click_opens_the_person_clicked_first(self):
        """İlk tık küreyi döndürür; ikinci tık bu yüzden başka bir yere denk gelir."""
        page = self.page
        self.settings(animations="on")
        for name in ("küre", "harita"):
            with self.subTest(name):
                flat = self.flat_map() if name == "harita" else None
                canvas, view = (flat.canvas, flat) if flat else (page.view, page.globe_view)
                if flat:
                    x, y, node = next((entry[1], entry[2], entry[0]) for entry in flat.nodes if entry[0] == "wolverine")
                else:
                    x, y, node = next((hit[0], hit[1], hit[4]) for hit in view.hits if hit[3] == "kisi" and view._hit(*hit[:2]) == hit[3:]
                                      and page.view.spot_at(*hit[:2]) is None)
                with mock.patch.object(self.app, "show_page") as show:
                    for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>") * 2:                   # gerçek olaylar: ikinci basış çift tık olur
                        canvas.event_generate(sequence, x=round(x), y=round(y))
                        self.app.update()
                show.assert_called_once_with("comicverse", character_id=node)
                page._clear_selection()
                self.pump(lambda: not page.globe_view.busy)
                x, y = (20, 20) if flat else (view.cx + view.radius * 1.3, view.cy + view.radius * .9)             # boş yer
                with mock.patch.object(self.app, "show_page") as show:
                    self.click(view, x, y)
                    view._double(mouse(x, y))
                    view._release(mouse(x, y))
                show.assert_not_called()

    def quick(self, canvas, x, y, times):
        """Aynı yere art arda basar (Tk ikinci ve sonraki basışları çift tık sayar)."""
        for _press in range(times):
            for sequence in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                canvas.event_generate(sequence, x=round(x), y=round(y))
        self.app.update()

    def test_quick_presses_on_a_button_all_count(self):
        page, view = self.page, self.page.view
        (x0, y0), _right, (x1, y1), _left = next(spot for spot in view.spots if spot["tag"] == "tur")["shape"]
        with mock.patch.object(page, "_toggle_type", wraps=page._toggle_type) as toggle:
            self.quick(view, (x0 + x1) / 2, (y0 + y1) / 2, 6)            # İlişki türü etiketi: gizle, göster, gizle…
        self.assertEqual((toggle.call_count, page.enabled_types()), (6, set(config.RELATION_TYPES)))
        flat = self.flat_map()
        scale, (x, y) = flat.scale, flat.canvas.spots[0]["shape"][0]
        self.quick(flat.canvas, x + 5, y + 5, 3)                         # "+"
        self.assertAlmostEqual(flat.scale, scale * 1.25 ** 3)

    def test_quick_second_press_can_drag(self):
        page = self.page
        for name in ("küre", "harita"):
            with self.subTest(name):
                if name == "harita":
                    view = self.flat_map()
                    canvas, x, y = view.canvas, 20, 20
                    self.assertIsNone(view._node_at(x, y))
                else:
                    view, canvas = page.globe_view, page.view
                    r = view.radius * .6
                    x, y = next((view.cx + r * math.cos(a), view.cy + r * math.sin(a)) for a in range(7)
                                if view._hit(view.cx + r * math.cos(a), view.cy + r * math.sin(a)) is None)
                before = view.center if name == "harita" else view.globe.lon
                self.quick(canvas, x, y, 1)
                for sequence, step in (("<ButtonPress-1>", 0), ("<B1-Motion>", 50), ("<ButtonRelease-1>", 50)):
                    canvas.event_generate(sequence, x=round(x) + step, y=round(y))
                after = view.center if name == "harita" else view.globe.lon
                self.assertNotEqual(before, after)
                self.assertIsNone(view._drag)
                self.pump(lambda v=view: v._job is None)

    def test_wheel_turns_only_what_is_under_the_mouse(self):
        """Tekerlek olayı odaktaki parçaya gelir; farenin altındaki kıpırdar."""
        page, view = self.page, self.page.view
        page._select("batman")
        self.app.update()
        self.assertLess(page.side.yview()[1], 1)
        states = []
        for under in (view, page.side, None):
            with mock.patch.object(tk.Misc, "winfo_containing", lambda _self, *_where, _u=under, **_more: _u):
                view.event_generate("<MouseWheel>", delta=-120 if under is page.side else 120)
            states.append((page.globe_view.zoom, page.side.yview()[0]))
        self.assertEqual([zoom for zoom, _top in states], [1.12] * 3)
        self.assertEqual(states[0][1], 0)
        self.assertGreater(states[1][1], 0)
        self.assertEqual(states[2][1], states[1][1])

    def test_name_appears_under_the_mouse(self):
        page, globe = self.page, self.page.globe_view
        canvas = page.view
        x, y, _r, _kind, _node = next(hit for hit in globe.hits if hit[3] == "kisi")
        globe._point(mouse(x, y))
        self.assertEqual((canvas.cget("cursor"), len(canvas.find_withtag("yer"))), ("hand2", 1))
        while globe._hit(x, y):                                          # Küre altından dönüp gidiyor, fare yerinde duruyor
            globe.globe.lon += 7
            globe.draw()
        self.assertEqual((canvas.cget("cursor"), canvas.find_withtag("yer")), ("fleur", ()))
        x, y, _r, _kind, _node = next(hit for hit in globe.hits if hit[3] == "yer" and globe._hit(*hit[:2]) == hit[3:])
        canvas.event_generate("<Motion>", x=round(x), y=round(y))
        self.assertEqual(len(canvas.find_withtag("yer")), 1)
        canvas.event_generate("<Leave>", x=-5, y=round(y))               # Fare pencereden çıktı
        self.assertEqual((globe.hover, canvas.find_withtag("yer")), (None, ()))

        flat = self.flat_map()
        node, x, y = next(entry[:3] for entry in flat.nodes if entry[0] == "wolverine")
        texts, draw = [], flat_map.print_art.caption
        with mock.patch.object(flat_map.print_art, "caption", lambda text, *rest: texts.append(text) or draw(text, *rest)):
            flat._point(mouse(x, y))
            self.assertTrue(any(text.startswith(self.app.data.character_name(node)) and "bağlantı" in text for text in texts))
            texts.clear()
            flat._point(mouse(x + 1, y))                                 # Aynı portrenin üstünde: yeniden çizilmez
            self.assertEqual(texts, [])
            self.assertEqual((flat.hover, flat.canvas.cget("cursor")), (node, "hand2"))
            flat.canvas.event_generate("<Leave>", x=-5, y=-5)
            self.assertEqual((flat.hover, flat.canvas.cget("cursor")), (None, ""))
            self.assertFalse(any("bağlantı" in text for text in texts))

    def test_dragging_and_letting_go(self):
        self.settings(animations="on")
        globe = self.page.globe_view
        x, y, angle = globe.cx, globe.cy, globe.globe.lon
        globe._press(mouse(x, y))
        for step in range(1, 5):                                         # Birikmiş fare olayları tek karede toplanır
            globe._move(mouse(x + 15 * step, y))
        self.assertIsNotNone(globe._job)
        self.assertIsNone(globe.holes)
        self.pump(lambda: globe._job is None)
        self.assertIsNotNone(globe.holes)                                # Kareler doğrudan pencereye basılıyor
        self.assertAlmostEqual(globe.globe.lon, angle - 60 * 57.3 / globe.radius)
        self.assertTrue(globe.busy)
        globe._release(mouse(x + 60, y))
        turned = globe.globe.lon
        self.assertTrue(globe._spin.running)                             # Savruldu: yavaşlayarak durur
        self.pump(lambda: not globe.busy)
        self.assertLess(globe.globe.lon, turned)
        self.assertIsNone(globe.holes)

        self.page._select("batman")                                      # Durdurup bırakılan küre savrulmaz: portreler yeni yerlerine kayar
        self.pump(lambda: not globe.busy)
        globe._press(mouse(x, y))
        for _still in range(8):
            globe._move(mouse(x + 90, y))
        self.pump(lambda: globe._job is None)
        before = dict(globe.offsets)
        globe._release(mouse(x + 90, y))
        self.assertTrue(globe._tween.running)
        self.pump(lambda: not globe.busy)
        self.assertNotEqual(globe.offsets, before)
        self.assertEqual(globe.offsets, globe._fan_out())
        self.assertIsNone(globe.holes)
        self.page._clear_selection()
        self.pump(lambda: not globe.busy)

        flat = self.flat_map()
        (x0, y0), scale = flat.center, flat.scale
        flat._press(mouse(300, 200))
        flat._move(mouse(360, 170))
        self.pump(lambda: flat._job is None)
        self.assertIsNotNone(flat.holes)
        flat._release(mouse(360, 170))
        self.assertIsNone(flat.holes)
        self.assertAlmostEqual(flat.center[0], x0 - 60 / scale)
        self.assertAlmostEqual(flat.center[1], y0 + 30 / scale)
        self.assertIsNone(self.page.selected)                            # Sürüklemek kimseyi seçmez
        flat._press(mouse(*[(spot["shape"][0][0] + 5, spot["shape"][0][1] + 5) for spot in flat.canvas.spots][0]))
        self.assertIsNone(flat._drag)                                    # Düğmeye basmak haritayı tutmaz

    def test_path_is_drawn_step_by_step(self):
        """Yol keşif sırasıyla uzar: hiçbir karede bitmiş hâli önceden görünmez."""
        page, real = self.page, animation.tween
        self.settings(animations="on")
        for name in ("küre", "harita"):
            with self.subTest(name), mock.patch.object(animation, "tween", lambda widget, seconds, *rest, **more: real(widget, seconds / 4, *rest, **more)):
                view = page.globe_view if name == "küre" else self.flat_map()
                if name == "harita":
                    view.zoom_by(8, 5, 5)                                # Yol ekranın dışında kalsın: harita önce ona kayar
                    self.pump(lambda: view.goal is None)
                    self.assertGreater(view.zoom, 3)
                page.picked.update(path_start="Batman", path_goal="Spider-Man")
                shown, draw = [], view.draw
                with mock.patch.object(view, "draw", lambda moving=False: shown.append((page.path_reveal, moving)) or draw(moving)):
                    page._find_path()
                    self.pump(lambda: shown[-1] == (1.0, False))
                parts = [part for part, _moving in shown]
                self.assertEqual(parts, sorted(parts))
                self.assertLess(parts[0], .05)
                self.assertGreater(len(set(parts)), 5)
                if name == "küre":
                    self.assertEqual({hit[4] for hit in view.hits}, set(page.path))
                else:
                    self.assertTrue(set(page.path) <= {entry[0] for entry in view.nodes})
                    self.assertEqual(set(view.reached), set(page.path))

    def test_lights_run_along_the_lines(self):
        """Seçilenin çevresinde nabız atar, bağlantılarında ışık akar; harita kayarken beklerler, animasyonlar kapalıysa yokturlar."""
        page = self.page
        self.settings(animations="on")
        flat = self.flat_map()
        page._select("batman")
        canvas = flat.canvas

        def places():
            return [canvas.coords(item) for item in (flat.pulse[0], flat.sparks[0][0])]
        self.assertEqual(len(flat.sparks), self.app.data.graph.degree("batman"))
        before = places()
        self.pump(lambda: all(a != b for a, b in zip(before, places())))
        page.on_hide()
        flat._press(mouse(300, 200))
        flat._move(mouse(330, 200))
        self.pump(lambda: flat._job is None)
        self.assertEqual(canvas.find_withtag("isilti"), ())
        self.assertTrue(flat._tick(.5))
        flat._release(mouse(330, 200))
        self.assertTrue(canvas.find_withtag("isilti"))
        self.settings(animations="off")
        flat.draw()
        self.assertEqual((canvas.find_withtag("isilti"), flat._tick(.6)), ((), False))

    # ---- Düz harita
    def test_flat_map_moves_to_hidden_people(self):
        """Sağdaki listeden seçilen kişi ekranda değilse harita ona kayar; görünüyorsa yerinde kalır."""
        page, flat = self.page, self.flat_map()
        flat.zoom_by(8, 5, 5)
        scale, (w, h) = flat.scale, flat.size

        def visible(node):
            x, y = flat._at(*flat.positions[node])
            return 0 < x < w and 0 < y < h
        self.assertFalse(visible("wolverine"))
        page._select_or_show("wolverine")
        self.assertTrue(visible("wolverine"))
        self.assertAlmostEqual(flat.scale, scale)
        center = flat.center
        page._select_or_show("wolverine")
        self.assertEqual(flat.center, center)
        flat.ensure_visible(["wolverine", "black-panther", "batman"])     # Birden çok kişi: hepsi sığsın diye uzaklaşır
        self.assertTrue(all(map(visible, ("wolverine", "black-panther", "batman"))))
        self.assertLess(flat.scale, scale)

    def test_flat_map_places_everyone_apart(self):
        page = self.page
        page._toggle_mode()
        flat = page.flat
        self.assertEqual(set(flat.positions), set(self.app.data.graph.nodes()))
        self.assertEqual({node[0] for node in flat.nodes}, set(flat.positions))
        self.assert_apart([node[1:4] for node in flat.nodes], .95)
        node, x, y = next(entry[:3] for entry in flat.nodes if entry[0] == "wolverine")
        self.assertEqual(flat._node_at(x, y), "wolverine")
        self.click(flat, x, y)
        self.assertEqual(page.selected, node)
        self.assertIn(self.app.data.relations_of(node)[0]["name"], self.written())

    def test_zoom_keeps_the_point_under_the_mouse(self):
        self.page._toggle_mode()
        flat = self.page.flat

        def under(x, y):
            return flat.center[0] + (x - flat.size[0] / 2) / flat.scale, flat.center[1] + (y - flat.size[1] / 2) / flat.scale
        before, scale = under(300, 200), flat.scale
        flat._wheel(mouse(300, 200, 120))
        self.assertGreater(flat.scale, scale)
        for old, new in zip(before, under(300, 200)):
            self.assertAlmostEqual(old, new)
        flat.zoom_by(100, 300, 200)
        self.assertAlmostEqual(flat.zoom, flat_map.MAX_ZOOM)
        flat.show_world()
        self.assertAlmostEqual(flat.zoom, 1.0)
        flat.fit()
        self.assertEqual((flat.scale, flat.center), flat._fitted([point for point, _members in self.page.groups.values()]))

    def test_universe_filter(self):
        page = self.page
        page._toggle_mode()
        universe = config.UNIVERSES[0]
        page._set_universe(universe)
        self.assertEqual(set(page.flat.positions), set(self.app.data.characters.ids_in_universe(universe)) & set(self.app.data.graph.nodes()))
        other = next(node for node in self.app.data.graph.nodes() if node not in page.node_place)
        page._select_or_show(other)                                      # Başka evrenden biri: süzgeç kalkar
        self.assertEqual((page.universe_filter.get(), page.selected), (FILTER_ALL, other))

    # ---- Bağlantı araştırma ve ilişkiler
    def test_shortest_path(self):
        page, data = self.page, self.app.data
        page._set_side_tab("Yol bul")
        self.assertNotEqual(page.picked["path_start"], page.picked["path_goal"])         # "Yolu bul" hemen denenebilir
        for flat in (False, True):
            if flat:
                page._toggle_mode()
            page.picked.update(path_start="Batman", path_goal="Spider-Man")
            page._find_path()
            self.assertEqual(page.path, data.find_connection("batman", "spider-man"))
            self.assertEqual(page.path_reveal, 1.0)
            text = "\n".join(self.written())
            for node in page.path:
                self.assertIn(data.character_name(node), text)
            page._clear_selection()
        page.picked["path_goal"] = "Batman"
        with mock.patch("app.ui.pages.relationship_map.messagebox.showwarning") as warn:
            page._find_path()
        self.assertEqual((warn.call_count, page.path), (1, []))

    def test_path_and_the_filters(self):
        """Yol, açık türlere ve görünen evrene uyar; gösterilemeyecekse nedeni yazılır."""
        page, data = self.page, self.app.data
        page._set_side_tab("Yol bul")
        for flat in (False, True):
            with self.subTest(flat=flat):
                if flat:
                    page._toggle_mode()
                page._set_universe("Marvel")
                page.picked.update(path_start="Batman", path_goal="Spider-Man")
                page._find_path()                                        # Yol başka evrene geçiyor: süzgeç kalkar
                self.assertEqual((page.universe_filter.get(), page.path[0], page.path[-1]), (FILTER_ALL, "batman", "spider-man"))
                with mock.patch.object(self.app, "toast") as toast:
                    page._set_universe("DC")                             # Yolun yarısı görünmeyecek: temizlenir
                toast.assert_called_once()
                self.assertEqual(page.path, [])
                page._set_universe(FILTER_ALL)
                page._toggle_only_open()
                kinds = list(page.types)
                for kind in kinds:
                    page._toggle_type(kind)
                with mock.patch("app.ui.pages.relationship_map.messagebox.showwarning") as warn:
                    page._find_path()
                self.assertEqual((warn.call_args.args[0], page.path), ("Tür seçilmedi", []))
                page._toggle_type("aile")                                # Yalnızca aile bağlarıyla bu ikisine ulaşılamaz
                page._find_path()
                self.assertEqual(page.path, data.find_connection("batman", "spider-man", {"aile"}) or [])
                self.assertIn("Bağlantı bulunamadı", self.written())
                self.assertTrue(any("açık türlerle" in text for text in self.written()))
                for kind in kinds:
                    if kind != "aile":
                        page._toggle_type(kind)
                page._toggle_only_open()
                page._clear_selection()
                self.assertNotIn("Bağlantı bulunamadı", self.written())

    def test_new_and_deleted_characters(self):
        """Başka bölümde eklenen ya da silinen karakterler, dönünce listelerde ve kürede de değişir."""
        page, data = self.page, self.app.data
        page._set_side_tab("Yol bul")
        loner = data.add_character({"name": "Yalnız Kişi", "universe": "Diğer"})["id"]
        page.on_show()
        self.assertIn("Yalnız Kişi", page.menus["path_start"].cget("values"))
        page._select_or_show(loner)
        self.assertTrue(any("hiç bağlantısı yok" in text for text in self.written()))
        with mock.patch.object(self.app, "toast") as toast:
            page._enqueue_selected()
            page._enqueue_selected()
        self.assertIn("zaten", toast.call_args.args[0])
        page._set_side_tab("Yol bul")
        page.picked.update(path_start="Yalnız Kişi", path_goal="Batman")
        page._find_path()
        self.assertIn("Yalnız Kişi ile Batman arasında hiçbir ilişki zinciri yok.", self.written())
        data.add_relationship(loner, "batman", "dost")
        page.on_show()
        page._find_path()
        self.assertEqual(page.path, [loner, "batman"])
        data.delete_character(loner)
        page.on_show()
        self.assertEqual((page.path, loner in page.node_place), ([], False))
        self.assertNotIn("Yalnız Kişi", page.menus["path_start"].cget("values"))
        page.picked["path_start"] = "Yalnız Kişi"
        with mock.patch("app.ui.pages.relationship_map.messagebox.showwarning") as warn:
            page._find_path()
        self.assertEqual(warn.call_args.args[0], "Eksik seçim")

    def test_builtin_relationships_are_kept(self):
        page = self.page
        page._select("batman")
        page._set_side_tab("İlişki ekle")
        page.picked.update(new_a="Batman", new_b="Joker")
        with mock.patch("app.ui.pages.relationship_map.messagebox.showwarning") as warn:
            page._add_relationship()
        self.assertIn("zaten bir ilişki var", warn.call_args.args[1])
        box = "app.ui.pages.relationship_map.messagebox."
        with mock.patch(box + "askyesno", side_effect=[False, True]), mock.patch(box + "showerror") as error:
            page._remove_relationship("joker")                           # Vazgeçti
            error.assert_not_called()
            page._remove_relationship("joker")
        self.assertIn("Hazır ilişkiler silinemez", error.call_args.args[1])
        self.assertTrue(self.app.data.graph.has_edge("batman", "joker"))

    def test_relationship_is_added_and_removed(self):
        page, data = self.page, self.app.data
        nodes = data.graph.nodes()
        a, b = next((a, b) for a in nodes for b in nodes if a != b and not data.graph.has_edge(a, b))
        page._set_side_tab("İlişki ekle")
        page.picked.update(new_a=data.character_name(a), new_b=data.character_name(b))
        page.new_note.insert(0, "Aynı kütüphaneye gidiyorlar")
        page._add_relationship()
        self.assertTrue(data.graph.has_edge(a, b))
        self.assertEqual((page.selected, page.new_note.get()), (a, ""))
        self.assertIn(data.character_name(b), self.written())
        with mock.patch("app.ui.pages.relationship_map.messagebox.askyesno", return_value=True):
            page._remove_relationship(b)
        self.assertFalse(data.graph.has_edge(a, b))
        self.assertNotIn(data.character_name(b), self.written())


if __name__ == "__main__":
    unittest.main()
