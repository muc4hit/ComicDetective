"""
comicverse.py — Karakterler: masanın üstündeki 3B kartotek.

İKİ GÖRÜNÜM
  1) Kartotek : karakter kartları masada ayakta durur; tekerlek, ok tuşları, sürükleme veya tıklama ile
                çevrilir (bkz. app/ui/carousel.py). Arama, evren kulakçıkları, favori süzgeci, yeni karakter.
  2) Dosya    : açık karton dosya (bkz. app/ui/dossier.py). Sol yaprakta fotoğraf, künye ve işlemler; sağda
                "Dosya", "Bağlantılar" ve "Arşiv" kulakçıkları.

KULLANILAN VERİ YAPILARI
  [DICTIONARY] Kartlar ve dosya self.data.characters (CharacterDictionary)
               üzerinden ID ile alınır; arama search() ile yapılır.
  [STACK]      Dosyada başka bir karaktere geçildiğinde, ekrandaki
               karakter navigation_stack'e PUSH edilir. "Geri" (veya
               Alt+Sol Ok, Esc) POP ile bir önceki karaktere döner.
  [GRAPH]      "Bağlantılar" kulakçığı graph.neighbors() ile doldurulur.
  [QUEUE]      "Sıraya ekle" düğmesi research_queue'ya ENQUEUE eder.
               ("Araştır" düğmesi karakter için araştırma dosyası açar — Gizem panosu.)

GÖRSELLER: "Görsel Ekle" ile her karaktere (hazır olanlara da) kendi görselinizi
verebilirsiniz; görsel yoksa program telifsiz bir silüet afiş çizer (bkz. images.py).
"""

import os
from tkinter import filedialog, messagebox

from PIL import Image, ImageDraw, ImageFilter

from app import config
from app.core import images, print_art, world_map
from app.ui import animation
from app.ui.chore import Chore
from app.ui.dialogs.character_form import CharacterFormDialog
from app.ui.intro import CharacterIntro
from app.ui.carousel import CardCarousel, card_face
from app.ui.dossier import Dossier
from app.ui.office import SceneView, ScenePage, Slip
from app.ui.widgets import canvas_font, headline

C = config.COLORS
FILTER_ALL = "Tümü"
IMAGE_TYPES = [("Görseller", "*.jpg *.jpeg *.png *.webp"), ("Bütün dosyalar", "*.*")]


class ComicVersePage(ScenePage):
    TITLE = "Karakterler"
    SUBTITLE = "3B kartotek — DICTIONARY + STACK"
    FIRST_VIEW = "list_view"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.current_id = None      # Dosyası açık olan karakter
        self.results = []           # Kartotekteki karakterler (süzgece uyanlar)
        self.universe = FILTER_ALL
        self.only_favorites = False
        self._search_job = None
        self._grid_state = None     # Kartotekin gösterdiği (veri sürümü, arama, süzgeç)
        self.list_view = SceneView(self, app, "comicverse", self._draw_list, back=app.go_room)
        self.carousel = CardCarousel(self.list_view, self._card_face, lambda c: self.card_clicked(c["id"]), self._card_changed)
        self.search_entry = Slip(self.list_view, self._schedule_refresh)
        self.search_entry.bind("<Return>", lambda _e: self._open_current())
        self.detail_view = Dossier(self, app, self.go_back, "Geri")
        view = self.list_view
        view.on_wheel(lambda delta: self.carousel.turn(-1 if delta > 0 else 1))
        for key, command in (("<Left>", lambda _e: self.carousel.turn(-1)), ("<Right>", lambda _e: self.carousel.turn(1)),
                             ("<Prior>", lambda _e: self.carousel.turn(-6)), ("<Next>", lambda _e: self.carousel.turn(6)),
                             ("<Home>", lambda _e: self.carousel.go_to(0)), ("<End>", lambda _e: self.carousel.go_to(-1)),
                             ("<Return>", lambda _e: self._open_current())):
            view.bind(key, command)

    # =================================================================
    # 1) KARTOTEK
    # =================================================================
    def _card_face(self, character, size):
        """Kart yüzü bir kez çizilir (~110 ms) ve diske yazılır; sonraki açılışlarda ~3 ms'de okunur.
        [VERİ YAPISI: DICTIONARY] Anahtar karta etki eden her şeyi içerir: ad, gerçek ad, evren,
        görsel dosyası ve değişme zamanı, favori yıldızı, boyut. Biri değişirse kart yeniden çizilir."""
        path, stamp = images.character_image_path(character), 0
        if path:
            try:
                stamp = os.path.getmtime(path)
            except OSError:
                path = None
        name, real = headline(character["name"], character), character.get("real_name") or "Gerçek adı bilinmiyor"
        accent, star = config.universe_color(character.get("universe")), self.data.is_favorite_character(character["id"])
        key = ("kartyuzu", character["id"], character["name"], name, real, character.get("universe"), accent, star,
               path, stamp, tuple(size))
        return images.disk_cached(key, lambda: card_face(lambda box: images.character_pil(character, box), size,
                                                         name, real, accent, star), keep=False)

    def _draw_list(self, view):
        s, w, h = view.s, view.w, view.h
        horizon = view.at((.10, .785, 2.42))[1]                      # masanın arka kenarı
        height = min(h * .60, w * .40)
        self.carousel.layout(horizon - h * .10, h * .80, height)
        shade = Image.new("L", (64, 16), 0)                          # kartların masaya düşen gölgesi
        ImageDraw.Draw(shade).ellipse((4, 3, 60, 13), fill=150)
        shade = shade.filter(ImageFilter.GaussianBlur(2.4)).resize((int(w * .86), int(h * .20)), Image.BICUBIC)
        view.base.paste((18, 8, 2), (int(w * .07), int(h * .70)), shade)
        self._draw_tools(view)
        self.carousel.draw()
        self._card_changed(self.carousel.current())

    def _draw_tools(self, view):
        """Üst sıra: geri etiketinin yanında arama fişi ve evren kulakçıkları, sağda yeni karakter."""
        s, w, y = view.s, view.w, 14 * view.s
        x = view.search_slip(self.search_entry, 190 * s, y, min(260 * s, w * .22), "Ad, takım veya güç ara")
        tx = view.tab_row([FILTER_ALL] + config.UNIVERSES, self.universe, self._set_universe, x + 16 * s, y + 38 * s) + 12 * s
        view.label_button(tx, y + 4 * s, "Favoriler", self._toggle_only_favorites,
                          "yellow" if self.only_favorites else "white", 14, tags="ustte")
        view.label_button(w - 14 * s, y + 4 * s, "Yeni karakter", self._new_character, "red", 14, anchor="ne", tags="ustte")

    def _card_changed(self, character):
        """Ortadaki kart değişti: altındaki yazılar ve cetveldeki işaret yenilenir."""
        view = self.list_view
        if not view.w:
            return
        view.delete("alt")
        view.clear_spots("alt")
        s, w, h = view.s, view.w, view.h
        self.carousel.holes = []
        if character is None:
            view.picture(w / 2, h * .5, print_art.caption("Aramanıza uygun karakter bulunamadı.", int(18 * s)), "center", "alt", "bos")
            return
        char_id = character["id"]
        # Kartın önündeki fiş: kısa açıklama ve düğmeler
        bw = min(640 * s, w * .56)
        x, y = (w - bw) / 2, h * .80 + 14 * s
        self.carousel.holes = [(x - 2 * s, y - 2 * s, x + bw + 6 * s, y + 77 * s)]      # kartlar dönerken fişin üstüne basılmasın
        view.create_rectangle(x + 5 * s, y + 6 * s, x + bw + 5 * s, y + 76 * s, fill="#241309", width=0, tags="alt")
        view.create_rectangle(x, y, x + bw, y + 70 * s, fill="#FAF4E3", outline="#17130F", width=max(1, int(2 * s)), tags="alt")
        text = " ".join((character.get("description") or "Açıklama eklenmemiş.").split())
        view.paragraph(x + 16 * s, y + 10 * s, text, bw - 200 * s, 54 * s, canvas_font(view, 13), tags="alt")
        view.label_button(x + bw - 12 * s, y + 10 * s, "Dosyayı aç", self._open_current, "red", 14, "ne", "alt", "alt")
        favorite = self.data.is_favorite_character(char_id)
        view.label_button(x + bw - 12 * s, y + 39 * s, "Favoriden çıkar" if favorite else "Favoriye ekle",
                          lambda: self._toggle_favorite_from_card(char_id), "yellow" if favorite else "white", 11, "ne", "alt", "alt")
        # Cetvel: kartotekte neredeyiz? Tıklayınca oraya gidilir
        count, left, right, ry = len(self.results), w * .12, w * .88, h - 20 * s
        view.create_line(left, ry, right, ry, fill="#FFCE1F", width=max(2, int(3 * s)), tags="alt")
        for i in range(0, count, max(1, count // 40)):
            tx = left + (right - left) * i / max(1, count - 1)
            view.create_line(tx, ry - (9 if i % 10 == 0 else 5) * s, tx, ry, fill="#FFCE1F", width=max(1, int(2 * s)), tags="alt")
        mark = left + (right - left) * self.carousel.index / max(1, count - 1)
        view.create_polygon(mark - 9 * s, ry - 20 * s, mark + 9 * s, ry - 20 * s, mark, ry - 3 * s, fill="#E5332A", outline="#17130F",
                            width=max(1, int(2 * s)), tags="alt")
        view.create_text(right + 14 * s, ry - 4 * s, anchor="w", text=f"{self.carousel.index + 1} / {count}", fill="#FFF3D0",
                         font=canvas_font(view, 14, "bold"), tags="alt")
        for i in range(24):
            x0 = left + (right - left) * i / 24
            view.spot((x0, ry - 16 * s, x0 + (right - left) / 24 + 1, ry + 14 * s),
                      lambda k=i: self.carousel.go_to(round((k + .5) / 24 * (count - 1))), None, "alt")

    def encore(self):
        character = self.carousel.current()
        if character:
            self.detail_view.rehearse(lambda view, *box: self._draw_profile(view, character, *box))

    def _open_current(self):
        character = self.carousel.current()
        if character:
            self.card_clicked(character["id"])

    def _set_universe(self, name):
        self.universe = name
        self._filter_changed()

    def _toggle_only_favorites(self):
        self.only_favorites = not self.only_favorites
        self._filter_changed()

    def _filter_changed(self):
        """Üst sıradaki düğmeler de değişir: kartotek yeniden dizilir ve sahne bir kez, bütünüyle çizilir."""
        self._grid_state = None
        self.refresh_grid(show=False)
        self.list_view.redraw()

    def _schedule_refresh(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(180, self.refresh_grid)   # Her tuşta değil, yazma bitince ara

    def refresh_grid(self, show=True):
        """Arama/süzgeç sonucunu kartoteke dizer (show=False: çizmeden)."""
        self._search_job = None
        state = (self.data.version, self.search_entry.get(), self.universe, self.only_favorites)
        if state == self._grid_state:               # Hiçbir şey değişmedi: kartlar zaten yerinde
            return
        self._grid_state = state
        keep = self.carousel.current()
        # [VERİ YAPISI: DICTIONARY] arama ve evren indeksiyle filtreleme
        self.results = self.data.search_characters(self.search_entry.get(), None if self.universe == FILTER_ALL else self.universe,
                                                   favorites_only=self.only_favorites)
        self.carousel.set_items(self.results, keep["id"] if keep and not self.search_entry.get() else None, show)

    def _forget_card(self, char_id):
        self._grid_state = None
        self.carousel.forget(char_id)

    def _toggle_favorite_from_card(self, char_id):
        added = self.data.toggle_favorite_character(char_id)
        self.app.toast("Favorilere eklendi" if added else "Favorilerden çıkarıldı", "success")
        self.carousel.forget(char_id)            # Kartın üstündeki yıldız değişti
        self._grid_state = None
        self.refresh_grid()
        return added

    # =================================================================
    # SAYFA GÖSTERİMİ
    # =================================================================
    def on_show(self, character_id=None, **_kwargs):
        if character_id and character_id in self.data.characters:
            self.open_from_grid(character_id)
        elif self.current_id in self.data.characters:
            self.show_detail()          # Profil açıkken sayfaya geri dönüldüyse aynı yerde kal
        else:
            self.show_list()

    def show_list(self):
        self.current_id = None
        self.show_view(self.list_view)
        self.list_view.focus_set()
        self.refresh_grid()

    def escape(self):
        if self.current_id is None:
            return False
        self.go_back()
        return True

    # =================================================================
    # KARAKTER GİRİŞ ANİMASYONU ("geçiş videosu", bkz. app/ui/intro.py)
    # =================================================================
    def card_clicked(self, char_id):
        """Izgaradaki karta tıklandı: önce giriş animasyonu, sonra profil."""
        self._open_with_intro(char_id, self.open_from_grid)

    def related_clicked(self, char_id):
        """Profildeki ilişkili karaktere tıklandı (STACK'e PUSH edilir)."""
        if char_id == self.current_id or char_id not in self.data.characters:
            return
        self._open_with_intro(char_id, self.open_related_character)

    def _open_with_intro(self, char_id, opener):
        mode = self.data.setting("character_intro")
        if mode == "off" or not animation.enabled(self.app) or char_id not in self.data.characters:
            opener(char_id)
            return
        # Profil sayfası, animasyon durgun bir kareye gelince perdenin arkasında kurulur
        CharacterIntro(self.app, self.data, self.data.get_character(char_id), config.INTRO_DURATIONS[mode],
                       prepare_page=lambda: opener(char_id)).start()

    # =================================================================
    # GEZİNME — [VERİ YAPISI: STACK]
    # =================================================================
    def open_from_grid(self, char_id):
        """Kart ızgarasından (veya başka sayfadan) karakter açılır.
        Yeni bir gezinme başladığı için yığın temizlenir."""
        self.data.navigation_stack.clear()
        self.current_id = char_id
        self.show_detail()

    def open_related_character(self, char_id):
        """Profildeyken ilişkili bir karaktere geçilir.
        Ekrandaki karakter yığına PUSH edilir (geri dönebilmek için)."""
        if char_id == self.current_id or char_id not in self.data.characters:
            return
        if self.current_id:
            self.data.navigation_stack.push(self.current_id)       # PUSH
        self.current_id = char_id
        self.show_detail()

    def go_back(self):
        """Yığından POP yapılarak bir önceki karaktere dönülür.
        Yığın boşsa kart ızgarasına dönülür."""
        stack = self.data.navigation_stack
        while not stack.is_empty():
            previous_id = stack.pop()                               # POP
            if previous_id in self.data.characters:   # Bu arada silinmiş olabilir
                self.current_id = previous_id
                self.show_detail()
                return
        self.show_list()

    # =================================================================
    # 2) KARTON DOSYA
    # =================================================================
    def show_detail(self, same_tabs=False):
        """same_tabs: yalnızca sol yapraktaki düğmeler değişti (favori, sıra); sağdaki yapraklar yeniden kurulmaz."""
        character = self.data.get_character(self.current_id)   # [VERİ YAPISI: DICTIONARY] O(1) erişim
        if character is None:
            self.show_list()
            return
        self.detail_view.back_text = "Geri" if len(self.data.navigation_stack) else "Kartoteke dön"
        self.detail_view.show((self.current_id, self.data.version),
                              lambda view, *box: self._draw_profile(view, character, *box),
                              [("Dosya", lambda leaf: self._fill_file(leaf, character)),
                               ("Bağlantılar", lambda leaf: self._fill_network(leaf, character)),
                               ("Arşiv", lambda leaf: self._fill_archive(leaf, character))],
                              strip=self._draw_stack, same_tabs=same_tabs)

    def _draw_stack(self, view, x, y, w, _h):
        """Sağ yaprağın altı: gezinme yığını (STACK) canlı olarak görünür."""
        s, stack = view.s, self.data.navigation_stack
        names = [self.data.character_name(i) for i in stack.to_list()[-4:]]
        parts = (["…"] if len(stack) > len(names) else []) + names + [f"[{self.data.character_name(self.current_id)}]"]
        view.create_line(x, y + 4 * s, x + w, y + 4 * s, fill=C["border"], width=max(1, int(2 * s)), dash=(6, 4))
        label = view.create_text(x, y + 21 * s, anchor="w", text="GEZİNME YIĞINI (STACK)", fill=C["red"], font=canvas_font(view, 11, "bold"))
        left = view.bbox(label)[2] + 10 * s
        self.breadcrumb = view.clipped(left, y + 21 * s, "  ›  ".join(parts) + f"    {len(stack)} kayıt, Geri = POP", x + w - left,
                                       canvas_font(view, 13), C["text"])

    def _actions(self, character):
        """Sol yapraktaki düğmeler: (yazı, ikon, komut, stil)."""
        char_id = character["id"]
        favorite = self.data.is_favorite_character(char_id)
        in_queue = self.data.is_in_research_queue(char_id)
        has_image = images.character_image_path(character) is not None
        actions = [
            ("Araştır", "search", lambda: self._investigate(char_id), "primary"),
            ("Favoride" if favorite else "Favorilere ekle", "star", lambda: self._toggle_favorite(char_id),
             "danger" if favorite else "secondary"),
            ("Sırada" if in_queue else "Sıraya ekle", "queue", lambda: self._enqueue(char_id), "secondary"),
            ("Kürede göster", "link", lambda: self.app.show_page("relationship_map", focus=char_id), "secondary"),
            ("Görseli değiştir" if has_image else "Görsel ekle", "camera", lambda: self._set_image(char_id), "secondary"),
        ]
        if has_image:
            actions.append(("Görseli kaldır", "remove", lambda: self._remove_image(char_id), "secondary"))
        if self.data.can_edit_character(char_id):
            actions.append(("Düzenle", "edit", lambda: self._edit_character(char_id), "secondary"))
            actions.append(("Sil", "delete", lambda: self._delete_character(char_id), "danger"))
        return actions

    def _draw_profile(self, view, character, x, y, w, h):
        s, pad = view.s, 22 * view.s
        actions = self._actions(character)
        foot = view.stamps_height(actions, w - pad * 2)
        ph = int(min(h * .50, (w * .50) / .75, h - foot - 5 * 24 * s - 74 * s))   # 5 künye satırına yer kalsın
        portrait = images.character_pil(character, (int(ph * .75), ph))
        box = view.photograph(portrait, x + pad, y + 20 * s)
        tx = x + pad + box[2] + 14 * s
        room = x + w - tx - 14 * s
        accent = config.universe_color(character.get("universe"))
        bottom = view.heading(headline(character["name"], character), tx, y + 26 * s, room, 42, plate=print_art.rgb(accent))
        item = view.create_text(tx, bottom + 2 * s, anchor="nw", width=room, text=character.get("real_name") or "Gerçek adı bilinmiyor",
                                fill=C["text"], font=canvas_font(view, 18, family="balloon"))
        bottom = view.bbox(item)[3] + 8 * s
        if character.get("team"):
            view.create_text(tx, bottom, anchor="nw", width=room, text=character["team"], fill=C["muted"], font=canvas_font(view, 13, "bold"))
        rows = [("EVREN", character.get("universe")), ("YAYINEVİ", character.get("publisher")),
                ("İLK GÖRÜNÜM", character.get("first_appearance")), ("KONUM", world_map.home_of(character)["name"]),
                ("BAĞLANTI", f"{self.data.graph.degree(character['id'])} (graf derecesi)")]
        view.typed(x + pad, max(y + 20 * s + box[3], bottom) + 16 * s, w - pad * 2, rows)
        view.stamps(actions, x + pad, y + h - foot - 8 * s, w - pad * 2)

    def _fill_actions(self, _character=None):
        """Düğmeleri (favori, sıra durumu vb.) yeniler: sol yaprak yeniden çizilir."""
        if self.current_id:
            self.show_detail(same_tabs=True)

    # ---- Kulakçıklar -----------------------------------------------------
    def _fill_file(self, leaf, character):
        leaf.section("Biyografi")
        leaf.text(character.get("description") or "Açıklama eklenmemiş.", 15, gap=9)
        leaf.section("Güçler ve yetenekler")
        leaf.chips([{"text": power} for power in character.get("powers", [])], 28, empty="Güç bilgisi yok.")
        leaf.section("Takımlar")
        teams = [team.strip() for team in (character.get("team") or "").replace("/", ",").split(",") if team.strip()]
        leaf.chips([{"text": team} for team in teams], 28, empty="Takım bilgisi yok.")
        leaf.note(self.app, "character", character["id"])

    def _fill_network(self, leaf, character):
        for title, key, kind in (("Dostları", "allies", "dost"), ("Düşmanları", "enemies", "dusman")):
            leaf.section(title)
            leaf.links([self._person_row(name, config.relation_color(kind)) for name in character.get(key, [])], empty="—")
        leaf.section("İlişki ağı", "İlişki küresindeki bağlantılar; graph.neighbors() ile bulunur.")
        groups = {}
        for relation in self.data.relations_of(character["id"]):     # [VERİ YAPISI: GRAPH] neighbors()
            groups.setdefault(relation["type"], []).append(relation["id"])
        if not groups:
            leaf.empty("Bu karakterin ilişki haritasında bağlantısı yok. İlişki küresinden ekleyebilirsiniz.")
        for kind, people in groups.items():
            color = config.relation_color(kind)
            leaf.chips([{"text": self.data.character_name(i), "character": self.data.get_character(i), "color": color,
                         "command": lambda i=i: self.related_clicked(i)} for i in people],
                       label=(config.relation_label(kind), color, config.relation_ink(kind)))

    def _person_row(self, name, color):
        """Dost / düşman satırı: ansiklopedide olanlar portreli ve tıklanabilir (STACK PUSH)."""
        other = self.data.characters.get_by_name(name)               # [DICTIONARY] isimle O(1) arama
        return {"text": name, "character": other, "color": color, "command": lambda: self.related_clicked(other["id"])} if other else \
            {"text": name, "dot": (color, 8)}

    def _fill_archive(self, leaf, character):
        leaf.covers("Çizgi romanları", self.data.comics_for_character(character["id"]), self.data,
                    lambda comic_id: self.app.show_page("library", comic_id=comic_id),
                    "Bu karakterle ilişkilendirilmiş çizgi roman yok. Kitaplıkta bir çizgi romanı düzenlerken "
                    "'İlgili karakterler' alanına bu karakteri yazabilirsiniz.")
        leaf.section("Yer aldığı olaylar")
        leaf.links([{"text": event["title"], "icon": "calendar", "right": f"{self.data.event_period(event)}   ·   {event.get('universe', '')}",
                     "command": lambda i=event["id"]: self.app.show_page("events", event_id=i)}
                    for event in self.data.events_for_character(character["id"])], 42, 13,
                   empty="Bu karakterin yer aldığı kayıtlı bir olay yok.")

    # =================================================================
    # İŞLEMLER
    # =================================================================
    def _toggle_favorite(self, char_id):
        added = self.data.toggle_favorite_character(char_id)
        self.app.toast("Favorilere eklendi" if added else "Favorilerden çıkarıldı", "success")
        self._forget_card(char_id)
        self._fill_actions()

    def _investigate(self, char_id):
        """Karakter için açık araştırma dosyası varsa ona gider, yoksa yeni dosya açar."""
        investigation, created = self.data.open_or_create_investigation("character", char_id)
        self.app.toast("Yeni araştırma dosyası açıldı" if created else "Açık araştırma dosyasına gidildi", "success")
        self.app.show_page("investigation", investigation_id=investigation["id"])

    def _enqueue(self, char_id):
        # [VERİ YAPISI: QUEUE] ENQUEUE
        if self.data.enqueue_research(char_id):
            self.app.toast(f"Araştırma sırasına eklendi ({len(self.data.research_queue)}. sırada)", "success")
        else:
            self.app.toast("Bu karakter zaten araştırma sırasında", "info")
        self.app.refresh_footer()
        self._fill_actions()

    def _set_image(self, char_id):
        """[GÖRSEL YÖNETİMİ] Karaktere kullanıcının kendi görselini verir (hazır karakterlere de)."""
        path = filedialog.askopenfilename(parent=self.app, title="Karakter görseli seçin", filetypes=IMAGE_TYPES)
        if not path:
            return

        def done(job):
            try:
                job.result()
            except (ValueError, OSError) as error:
                messagebox.showerror("Görsel eklenemedi", str(error), parent=self.app)
                return
            self._image_changed(char_id, "Görsel kaydedildi")
        Chore(self.app, "Görsel kaydediliyor…", lambda: self.data.set_character_portrait(char_id, path), done)

    def _remove_image(self, char_id):
        if not messagebox.askyesno("Görseli kaldır", "Bu karakterin görseli kaldırılsın mı?\n"
                                                     "Yerine tasarım silüet gösterilecek.", parent=self.app):
            return
        self.data.remove_character_portrait(char_id)
        self._image_changed(char_id, "Görsel kaldırıldı")

    def _image_changed(self, char_id, message):
        images.forget_character(char_id)
        self._forget_card(char_id)
        self.app.toast(message, "success")
        self.show_detail()

    def _new_character(self):
        def saved(character):
            self.app.toast(f"{character['name']} ansiklopediye eklendi", "success")
            self.app.refresh_footer()
            self.open_from_grid(character["id"])
        CharacterFormDialog(self.app, None, saved)

    def _edit_character(self, char_id):
        def saved(character):
            self._forget_card(char_id)
            self.app.toast("Değişiklikler kaydedildi", "success")
            self.app.refresh_footer()
            self.show_detail()
        CharacterFormDialog(self.app, self.data.get_character(char_id), saved)

    def _delete_character(self, char_id):
        name = self.data.character_name(char_id)
        if not messagebox.askyesno("Karakteri sil", f"'{name}' kalıcı olarak silinsin mi?\n"
                                                     "İlişki haritasındaki bağlantıları da silinecek.",
                                   parent=self.app):
            return
        try:
            self.data.delete_character(char_id)
        except PermissionError as error:
            messagebox.showerror("Silinemedi", str(error), parent=self.app)
            return
        images.forget_character(char_id)
        self._forget_card(char_id)
        self.app.toast(f"{name} silindi", "success")
        self.app.refresh_footer()
        self.go_back()
