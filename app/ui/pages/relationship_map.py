"""
relationship_map.py — İlişki küresi.

[VERİ YAPISI: GRAPH] Bu sayfanın tamamı self.data.graph (RelationshipGraph)
üzerine kuruludur:
  • Düğümler      -> graph.nodes()          (her karakter yuvarlak bir portre)
  • Kenarlar      -> graph.edges()          (ilişki türüne göre renkli yay çizgileri)
  • Tıklama       -> graph.neighbors(id)    (bağlantılı karakterler ve ilişki türleri)
  • Yol bulma     -> graph.find_path(a, b)  (BFS ile en kısa bağlantı yolu)
  • İlişki ekleme -> graph.add_edge(...)    /  silme -> graph.remove_edge(...)

İKİ GÖRÜNÜM (çizimleri kendi dosyalarındadır; bu dosya seçimi, süzgeçleri ve sağdaki kâğıdı yönetir)
  Küre       : masadaki dünya küresi döndürülür; karakterler memleketlerinde durur (bkz. app/ui/globe_view.py)
  Düz harita : aynı ağ, masaya serilmiş dünya haritasında (bkz. app/ui/flat_map.py)

Sağdaki kâğıtta üç kulakçık vardır: "Kişi" (seçili karakter ve komşuları), "Yol bul" (BFS), "İlişki ekle".
Alttaki renkli etiketler ilişki türlerini açıp kapatır.
"""

import tkinter as tk
from tkinter import messagebox

from app import config
from app.core import art3d, images, print_art, world_map
from app.ui import warmup
from app.ui.flat_map import FlatMap
from app.ui.globe_view import GlobeView
from app.ui.office import SceneView, ScenePage, Slip
from app.ui.sheet import Sheet
from app.ui.widgets import canvas_font, headline, option_menu, ui_scale

C = config.COLORS
FILTER_ALL = "Tümü"
POPULARITY = {char_id: rank for rank, char_id in enumerate(config.CHARACTER_POPULARITY)}


class Choice:
    """Seçili değeri tutan küçük kutu (süzgeçlerin durumu)."""

    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class RelationshipMapPage(ScenePage):
    TITLE = "İlişki küresi"
    SUBTITLE = "Karakter ilişki ağı — GRAPH (komşuluk listesi) ve BFS"
    SIDE_TABS = ["Kişi", "Yol bul", "İlişki ekle"]

    def __init__(self, master, app):
        super().__init__(master, app)
        self.mode, self.side_tab = "kure", "Kişi"
        self.sheet_x, self.sheet_w = 10 ** 6, 0      # sağdaki kâğıdın sol kenarı ve eni (piksel)
        self.universe_filter = Choice(FILTER_ALL)
        self.types = {kind: Choice(True) for kind in config.RELATION_TYPES}      # alttaki etiketler: hangi türler görünüyor
        self.groups = {}             # yer id -> ((x, y) dünya noktası, [karakterler]): görünen evren için
        self.places = {}             # yer id -> yer kaydı
        self.node_place = {}         # karakter -> yer kaydı
        self.selected = None
        self.path, self.path_reveal = [], 1.0        # BFS yolu ve ne kadarının çizildiği (0..1)
        self.path_note = ""          # yol bulunamadıysa nedeni
        self.only_open = Choice(False)               # "Yalnızca açık ilişki türleri"
        self.names, self.signature = [], None
        self.picked, self.menus = {}, {}             # [VERİ YAPISI: DICTIONARY] açılır liste -> seçili yazı / listenin kendisi
        self.portraits = {}          # [VERİ YAPISI: DICTIONARY] (karakter, çap, halka…) -> hazır portre
        self.toured = False          # bölüme ilk girişteki kısa tur atıldı mı
        self.flat_ready = None       # düz haritanın provası hangi pencere boyunda yapıldı

        self.view = SceneView(self, app, "relationship_map", self._compose, back=app.go_room)
        self.globe_view, self.flat = GlobeView(self, self.view), FlatMap(self, self.view)
        self.side = Sheet(self.view)
        self.note_frame = tk.Frame(self.side, bg="#FFFFFF", highlightthickness=max(1, int(1.5 * self.side.s)), highlightbackground="#17130F")
        self.new_note = Slip(self.note_frame)
        self.new_note.configure(font=canvas_font(self, 13))
        self.new_note.pack(fill="both", expand=True, padx=int(9 * self.side.s))
        self.new_note.hint("Not (isteğe bağlı)")

    # =================================================================
    # SAYFA GÖSTERİMİ
    # =================================================================
    def prepare(self):
        self.globe_view.page = self.flat.page = self
        self._rebuild_groups()

    def encore(self):
        """Düz haritanın provası: "Düz harita" düğmesine basılınca zemini ve portreleri hazır bulunur. ~1 saniye sürdüğü için
        öteki bölümlerin önüne geçmez: hepsi kurulunca ya da bu bölüme girilince, pencere boyu başına bir kez yapılır."""
        size = self._size()
        if self.flat_ready != size:
            self.flat_ready = size
            warmup.background(self._rehearse_flat, size, ui_scale(self.app))

    def _rehearse_flat(self, size, s):
        """[yan iş parçacığı]"""
        actor, stage = self.double(size, s)
        actor.mode, actor.selected, actor.path = "duz", None, []
        for name in dict.fromkeys([self.universe_filter.get(), FILTER_ALL, *config.UNIVERSES]):              # önce açık olan evren
            actor.universe_filter = Choice(name)
            actor.prepare()
            actor._compose(stage)
            actor.flat.rehearse()

    def on_show(self, focus=None, **_kwargs):
        self.show_view(self.view)
        if not self.is_current():                    # ilk açılış ya da veriler değişti
            self.mark_current()
            self._refresh_data()
        if focus and focus in self.data.characters:
            self.toured = True
            self._select_or_show(focus)
            return
        (self.globe_view if self.mode == "kure" else self.flat).settle()
        if self.app.pages.get(self.app.current_key) is self:         # (arka planda kurulurken değil)
            self.after(60, self._arrived)

    def _refresh_data(self):
        """Karakter ya da ilişki eklendi, silindi, değişti: ekrandaki her şey yenilenir."""
        self.names = [c["name"] for c in self.data.characters.all()]
        self.portraits.clear()                       # portreler değişmiş olabilir (görsel yükleme)
        if self.selected not in self.data.characters:
            self.selected = None
        if any(node not in self.data.characters for node in self.path):
            self.path = []
        signature = (self.data.graph.edge_count(), tuple((c["id"], c.get("home", "")) for c in self.data.characters.all()))
        if signature != self.signature:              # konumlar ya da bağlantılar değişti: yerleşim yeniden hesaplanır
            self.signature = signature
            self.prepare()
            self.flat.forget()
        if self.view.w:
            self.view.redraw()
            self._show_flat()

    def _arrived(self):
        """Bölüm ekrana geldi: haritadaki ışıklar yeniden akar; ilk girişte küre en kalabalık yere doğru kısa bir tur atar."""
        self.encore()
        if self.mode == "duz":
            self.flat.resume()
        elif not self.toured and self.groups and not (self.selected or self.path or self.globe_view.busy):
            self.toured = True
            self.globe_view.rotate_to(max(self.groups, key=lambda place_id: len(self.groups[place_id][1])), 1.1)

    def on_hide(self):
        self._stop_motion()

    def destroy(self):
        self._stop_motion()
        self.flat.close()
        super().destroy()

    def escape(self):
        """Önce seçim bırakılır, sonra odaya dönülür."""
        if self.selected or self.path or self.globe_view.place:
            self.globe_view.place = None
            self._clear_selection()
            return True
        return False

    def _stop_motion(self):
        self.globe_view.stop()
        self.flat.stop()
        self.path_reveal = 1.0

    # =================================================================
    # ARAYÜZ
    # =================================================================
    def _compose(self, view):
        s, w, h = view.s, view.w, view.h
        # Üst sıra: evren kulakçıkları ve görünüm düğmesi
        x = view.tab_row([FILTER_ALL] + config.UNIVERSES, self.universe_filter.get(), self._set_universe, 190 * s, 52 * s) + 12 * s
        x += view.label_button(x, 19 * s, "Düz harita" if self.mode == "kure" else "Küreye dön", self._toggle_mode, "yellow", 14, tags="ustte")[0] + 4 * s
        if self.mode == "kure":
            view.label_button(x, 19 * s, "Büyüt", lambda: self.globe_view.set_zoom(self.globe_view.zoom * 1.25), "white", 14, tags="ustte")
        # Sağdaki kâğıt. Kürenin arkasındaki sahne, kâğıt konmadan önce kesilir: kâğıdın gölgesi kürenin üstüne düşer
        top, bottom = 56 * s, h - 16 * s
        self.sheet_w = min(372 * s, w * .34)
        self.sheet_x = w - self.sheet_w - 16 * s
        scene = view.base.crop((0, 0, int(self.sheet_x), int(h)))
        view.sheet(self.sheet_x, top, self.sheet_w, bottom - top, print_art.PAPER, blur=10)
        view.window("yan", self.side, self.sheet_x + 10 * s, top + 10 * s, self.sheet_w - 18 * s, bottom - top - 20 * s)
        self._draw_side_tabs(view)
        self._draw_types(view)
        if self.mode == "duz":
            mx, my, mw, mh = 16 * s, 66 * s, self.sheet_x - 34 * s, h - 128 * s
            view.sheet(mx, my, mw, mh, (250, 247, 236), blur=12)
            view.window("harita", self.flat.canvas, mx + 12 * s, my + 12 * s, mw - 24 * s, mh - 24 * s)
            self.flat.resize(mw - 24 * s, mh - 24 * s)
        else:
            self.globe_view.layout(scene, art3d.cast(scene.size, (self.sheet_w, bottom - top), self.sheet_x, top, 10 * s, 130, (5 * s, 8 * s)))
            self.globe_view.draw()
        self.refresh_side()

    def _draw_side_tabs(self, view):
        """Kâğıdın kulakçıkları (yaprak değişince yalnızca bunlar yeniden çizilir)."""
        s = view.s
        view.delete("yaprak")
        view.clear_spots("yaprak")
        view.tab_row(self.SIDE_TABS, self.side_tab, self._set_side_tab, self.sheet_x + 8 * s, 56 * s, 14, self.sheet_w - 10 * s, tag="yaprak")

    def _draw_types(self, view):
        """Alt sıra: ilişki türleri. Etikete tıklayınca o türdeki çizgiler gizlenir/görünür."""
        s, x, bottom = view.s, 16 * view.s, view.h - 18 * view.s
        view.delete("tur||kalem")
        view.clear_spots("tur")
        for kind, (label, color) in config.RELATION_TYPES.items():
            on = self.types[kind].get()
            look = print_art.caption(label, int(13 * s), fill=color if on else (112, 100, 84),
                                     color=config.ink_on(color) if on else (200, 190, 170), line=max(1, int(2 * s)))
            view.picture(x, bottom - look.height, look, tags=("ustte", "tur"), name=f"tur{kind}")
            view.link((x, bottom - look.height, x + look.width, bottom), lambda k=kind: self._toggle_type(k), "tur", "#FFCE1F")
            x += look.width + 6 * s

    def _toggle_type(self, kind):
        self.types[kind].set(not self.types[kind].get())
        self._draw_types(self.view)
        self._redraw_network()

    def enabled_types(self):
        return {kind for kind, choice in self.types.items() if choice.get()}

    def _set_universe(self, name):
        self._stop_motion()
        self._filter_universe(name)
        self.selected = self.selected if self.selected in self.node_place else None
        if any(node not in self.node_place for node in self.path):
            self.path = []                           # yarım yol göstermek yanıltıcı olur
            self.app.toast("BFS yolu bu filtrede tam görünmediği için temizlendi.", "info")
        self.view.redraw()
        self._show_flat()

    def _filter_universe(self, name):
        self.universe_filter.set(name)
        self.globe_view.place = None
        self._rebuild_groups()
        self.flat.fresh = True                       # düz harita yeni karakterlere sığdırılacak

    def _toggle_mode(self):
        self._stop_motion()
        self.mode = "duz" if self.mode == "kure" else "kure"
        self.view.redraw()
        self._show_flat()

    def _show_flat(self):
        if self.mode == "duz":
            self.update_idletasks()                  # tuval yerine otursun: harita görünerek açılır
            self.flat.show()

    def _redraw_network(self):
        """Seçim, yol ya da görünen türler değişti."""
        if self.mode == "kure":
            self.globe_view.rearrange()
        else:
            self.flat.draw()

    def portrait(self, node, diameter, ring, ring_width, dim):
        """Yuvarlak portre (PIL). Son kullanılanlar hazır tutulur: hareket ederken saniyede 60 kez ekrana basılırlar."""
        key = (node, diameter, ring, ring_width, dim)
        look = self.portraits.get(key)
        if look is None:
            if len(self.portraits) > 2500:
                self.portraits.clear()
            look = self.portraits[key] = images.avatar_pil(self.data.get_character(node), diameter, ring, ring_width, dim)
        return look

    # =================================================================
    # KARAKTERLER VE YERLERİ
    # =================================================================
    def _visible_nodes(self):
        universe = self.universe_filter.get()
        if universe == FILTER_ALL:
            return self.data.graph.nodes()
        members = self.data.characters.ids_in_universe(universe)
        return [n for n in self.data.graph.nodes() if n in members]

    def _rebuild_groups(self):
        """Görünen karakterleri yerlerine göre gruplar: yer -> (dünya noktası, karakterler).
        Bir yerdeki karakterler popülerlik sırasıyla dizilir (en ünlüsü iğneye en yakın)."""
        graph = self.data.graph
        groups, places, node_place = {}, {}, {}
        for node in self._visible_nodes():
            character = self.data.get_character(node)
            if character is None:
                continue
            place = world_map.home_of(character)
            places[place["id"]] = place
            node_place[node] = place
            groups.setdefault(place["id"], (place["point"], []))[1].append(node)
        last = len(POPULARITY)
        for _point, members in groups.values():
            members.sort(key=lambda n: (POPULARITY.get(n, last), -graph.degree(n), self.data.character_name(n)))
        self.groups, self.places, self.node_place = groups, places, node_place

    # =================================================================
    # SAĞDAKİ KÂĞIT
    # =================================================================
    def _set_side_tab(self, name):
        if name != self.side_tab:
            self._turn_to(name)

    def _turn_to(self, name):
        """Kâğıdın bir yaprağını baştan yazar."""
        self.side_tab = name
        if self.view.w:
            self._draw_side_tabs(self.view)
            self.refresh_side(top=True)

    def refresh_side(self, top=False):
        """Açık yaprağı yeniden yazar. top: en baştan gösterilir (yoksa kaydırma yeri korunur)."""
        sheet = self.side
        if not isinstance(sheet, Sheet) or not self.sheet_w:         # provada yazılmaz: kâğıtta gerçek açılır listeler vardır
            return
        sheet.begin(int(self.sheet_w - 18 * sheet.s))
        if self.side_tab == "Yol bul":
            self._write_path(sheet)
        elif self.side_tab == "İlişki ekle":
            self._write_new(sheet)
        elif self.selected:
            self._write_person(sheet)
        elif self.mode == "kure" and self.globe_view.place in self.groups:
            self._write_place(sheet)
        else:
            sheet.heading("Seçili karakter", top=0)
            sheet.text("Kürede bir portreye tıkla. Bağlantıları kürenin üstünden çizilir ve burada listelenir." if self.mode == "kure" else
                       "Haritada bir portreye tıkla. Bağlantıları haritanın üstünden çizilir ve burada listelenir.", color=C["muted"])
        sheet.end(keep=not top)

    def _menu(self, sheet, name, label, values, unlike=None):
        """Kâğıttaki açılır liste. İlk gerektiğinde kurulur; seçili yazı self.picked içindedir. unlike: baştan, bu listede
        seçili olandan farklı bir değer seçilir (iki karakter aynı kişi olmasın)."""
        choices = [value for value in values if value != self.picked.get(unlike)]
        if self.picked.get(name) not in choices:
            self.picked[name] = choices[0] if choices else "—"
        menu = self.menus.get(name)
        if menu is None:
            menu = self.menus[name] = option_menu(sheet, values, lambda value: self.picked.update({name: value}), dynamic_resizing=False)
        elif menu.cget("values") != values:
            menu.configure(values=values)
        menu.set(self.picked[name])
        sheet.text(label, 12, color=C["muted"], gap=2)
        sheet.widget(name, menu, 36)

    def _write_person(self, sheet):
        """Seçili karakter: kimliği, yeri ve grafdaki komşuları."""
        node, character = self.selected, self.data.get_character(self.selected)
        universe, place = character.get("universe", ""), world_map.home_of(character)
        relations = self.data.relations_of(node)     # [VERİ YAPISI: GRAPH] neighbors()
        sheet.profile(images.character_pil(character, (int(74 * sheet.s), int(98 * sheet.s))), universe, config.universe_color(universe),
                      headline(character["name"], character), f"{self.data.graph.degree(node)} bağlantı")
        sheet.fact("pin", place["name"], place.get("note", ""))
        sheet.buttons([("Profili aç", "white", lambda: self.app.show_page("comicverse", character_id=node)),
                       ("Sıraya ekle", "white", self._enqueue_selected)])
        sheet.heading("Bağlantılar", "Graph komşuları", top=4)
        if not relations:
            sheet.text("Bu karakterin hiç bağlantısı yok (yalnız düğüm).", color=C["muted"])
        sheet.rows([{"title": relation["name"], "sub": relation["label"], "tone": config.relation_ink(relation["type"]),
                     "color": config.relation_color(relation["type"]), "character": self.data.get_character(relation["id"]),
                     "command": lambda other=relation["id"]: self._select_or_show(other),
                     "right": [] if relation["builtin"] else [("close", lambda other=relation["id"]: self._remove_relationship(other))]}
                    for relation in relations])

    def _write_place(self, sheet):
        """Küredeki bir yere tıklandı: orada yaşayanlar listelenir."""
        place, members = self.places[self.globe_view.place], self.groups[self.globe_view.place][1]
        sheet.heading(place["name"], f"{len(members)} karakter", top=0)
        if place.get("note"):
            sheet.text(place["note"], color=C["muted"], gap=9)
        entries = []
        for node in members:
            character = self.data.get_character(node)
            entries.append({"title": character["name"], "sub": f"{self.data.graph.degree(node)} bağlantı", "character": character,
                            "color": config.universe_color(character.get("universe")), "command": lambda n=node: self._select(n)})
        sheet.rows(entries)

    def _write_path(self, sheet):
        """Bağlantı araştırma: iki karakter seçilir; bulunan yol altta adım adım yazılır."""
        sheet.heading("Bağlantı araştır", "Graph: BFS", top=0)
        sheet.text("BFS, iki karakter arasındaki en kısa ilişki zincirini bulur; " + ("küre zinciri izler." if self.mode == "kure" else
                   "zincir haritada adım adım çizilir."), color=C["muted"], gap=9)
        self._menu(sheet, "path_start", "Başlangıç", self.names)
        self._menu(sheet, "path_goal", "Hedef", self.names, unlike="path_start")
        sheet.check("Yalnızca açık ilişki türleri", self.only_open.get(), self._toggle_only_open)
        sheet.buttons([("Yolu bul", "red", self._find_path), ("Temizle", "white", self._clear_selection)])
        if self.path_note:
            sheet.heading("Bağlantı bulunamadı", top=6)
            sheet.text(self.path_note, color=C["red"])
        if self.path:
            sheet.heading("Bağlantı bulundu", f"{len(self.path) - 1} adım", top=6)
        for i, node in enumerate(self.path):
            character = self.data.get_character(node)
            sheet.rows([{"title": f"{i + 1}.  {character['name']}", "sub": world_map.home_of(character)["name"], "character": character}])
            if i < len(self.path) - 1:
                kind = self.data.graph.get_edge(node, self.path[i + 1])["type"]
                sheet.bond(config.relation_label(kind), config.relation_color(kind), config.relation_ink(kind))

    def _write_new(self, sheet):
        sheet.heading("Yeni ilişki", "Graph: add_edge", top=0)
        sheet.text("Grafa yeni bir kenar eklenir. Yalnızca kendi eklediğin ilişkiler silinebilir.", color=C["muted"], gap=9)
        self._menu(sheet, "new_a", "1. karakter", self.names)
        self._menu(sheet, "new_b", "2. karakter", self.names, unlike="new_a")
        self._menu(sheet, "new_type", "İlişki türü", [label for label, _color in config.RELATION_TYPES.values()])
        sheet.space(4)
        sheet.widget("new_note", self.note_frame, 36, gap=12)
        sheet.buttons([("İlişkiyi ekle", "red", self._add_relationship)])

    # =================================================================
    # SEÇİM VE KOMŞULAR — graph.neighbors()
    # =================================================================
    def _select(self, node):
        self._stop_motion()
        self.selected, self.path, self.path_note = node, [], ""
        self.picked["path_start"] = self.data.character_name(node)
        self._turn_to("Kişi")
        if self.mode == "kure":
            self.globe_view.rotate_to(self.node_place[node]["id"])
        else:
            self.flat.draw()

    def _select_or_show(self, node):
        """Karakteri seçer; ekranda görünmüyorsa süzgeci kaldırır, haritayı ona kaydırır."""
        if node not in self.node_place:              # başka evrende
            self._stop_motion()
            self._filter_universe(FILTER_ALL)
            self.view.redraw()
            self._show_flat()
        self._select(node)
        if self.mode == "duz":
            self.flat.ensure_visible([node])

    def _clear_selection(self):
        self._stop_motion()
        self.selected, self.path, self.path_note = None, [], ""
        self.refresh_side()
        self._redraw_network()

    def _enqueue_selected(self):
        if self.selected and self.data.enqueue_research(self.selected):   # [VERİ YAPISI: QUEUE]
            self.app.toast("Araştırma sırasına eklendi", "success")
            self.app.refresh_footer()
        else:
            self.app.toast("Bu karakter zaten araştırma sırasında")

    # =================================================================
    # BAĞLANTI ARAŞTIRMA — graph.find_path() (BFS)
    # =================================================================
    def _picked_id(self, name):
        character = self.data.characters.get_by_name(self.picked.get(name, ""))   # [DICTIONARY] isimle O(1)
        return character["id"] if character else None

    def _toggle_only_open(self):
        self.only_open.set(not self.only_open.get())
        self.refresh_side()

    def _find_path(self):
        start, goal = self._picked_id("path_start"), self._picked_id("path_goal")
        if not start or not goal:
            messagebox.showwarning("Eksik seçim", "Lütfen iki karakter seçin.", parent=self.app)
            return
        if start == goal:
            messagebox.showwarning("Aynı karakter", "Başlangıç ve hedef farklı karakterler olmalı.", parent=self.app)
            return
        allowed = self.enabled_types() if self.only_open.get() else None
        if allowed == set():
            messagebox.showwarning("Tür seçilmedi", "En az bir ilişki türü açık olmalı.", parent=self.app)
            return
        self._stop_motion()
        self.selected, self.path_note = None, ""
        self.path = self.data.find_connection(start, goal, allowed) or []         # [VERİ YAPISI: GRAPH] BFS
        if not self.path:
            self.path_note = (f"{self.data.character_name(start)} ile {self.data.character_name(goal)} arasında hiçbir ilişki zinciri yok"
                              + (" (açık türlerle)." if allowed else "."))
        elif any(node not in self.node_place for node in self.path):              # yol başka evrene geçiyor: hepsi gösterilir
            self._filter_universe(FILTER_ALL)
            self.view.redraw()
            self._show_flat()
        self.refresh_side()
        if not self.path:
            self._redraw_network()
        elif self.mode == "kure":
            self.globe_view.play_path()
        else:
            self.path_reveal = 0.0                   # harita yola doğru kayarken yol daha çizilmemiştir
            self.flat.ensure_visible(self.path)
            self.flat.play_path()

    # =================================================================
    # İLİŞKİ EKLEME / SİLME — graph.add_edge() / graph.remove_edge()
    # =================================================================
    def _add_relationship(self):
        a, b = self._picked_id("new_a"), self._picked_id("new_b")
        kind = next((key for key, (label, _color) in config.RELATION_TYPES.items() if label == self.picked.get("new_type")), None)
        try:
            self.data.add_relationship(a, b, kind, self.new_note.get())
        except ValueError as error:
            messagebox.showwarning("İlişki eklenemedi", str(error), parent=self.app)
            return
        self.new_note.delete(0, "end")
        self.app.toast(f"İlişki eklendi: {self.picked['new_a']} – {self.picked['new_b']}", "success")
        self.app.refresh_footer()
        self.on_show(focus=a)

    def _remove_relationship(self, other):
        node = self.selected
        if not messagebox.askyesno("İlişkiyi sil", f"{self.data.character_name(node)} – {self.data.character_name(other)} ilişkisi silinsin mi?",
                                   parent=self.app):
            return
        try:
            self.data.remove_relationship(node, other)
        except (ValueError, PermissionError) as error:
            messagebox.showerror("Silinemedi", str(error), parent=self.app)
            return
        self.app.toast("İlişki silindi", "success")
        self.app.refresh_footer()
        self.on_show(focus=node)
