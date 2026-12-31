"""
event_files.py — Olay dosyaları: dolabın açık çekmecesi.

İKİ GÖRÜNÜM
  1) Çekmece : olaylar ayakta duran karton dosyalardır; tekerlek veya ok tuşlarıyla karıştırılır. Çekilen dosya
               öne çıkar: görseli, özeti ve düğmeleri görünür. Arama, evren kulakçıkları ve iki sıralama:
        • Yayın tarihine göre  : olayların yayımlandığı yıla göre (bütün evrenler karışık)
        • Hikâye sırasına göre : her evren kendi içinde, hikâyedeki kronolojik sıraya göre
  2) Dosya   : açık karton dosya (bkz. app/ui/dossier.py): künye, ne oldu, sonuçları, karakterler, çizgi romanlar,
               aynı evrende önceki/sonraki olay, "Araştır" ve "Sıraya ekle"

KULLANILAN VERİ YAPILARI
  [DICTIONARY] Karakter adları ve bağlantıları CharacterDictionary üzerinden alınır.
  [QUEUE]      "Sıraya ekle" olayı research_queue'ya ENQUEUE eder.
"""

from tkinter import messagebox

from PIL import Image, ImageDraw

from app import config
from app.core import art3d, images, print_art
from app.ui.dialogs.event_form import EventFormDialog
from app.ui.dossier import Dossier
from app.ui.office import SceneView, ScenePage, Slip
from app.ui.widgets import canvas_font, headline

C = config.COLORS
FILTER_ALL = "Tümü"
SORTS = {"Yayın tarihine göre": "year", "Hikâye sırasına göre": "story"}
INK, PAPER = print_art.INK, print_art.PAPER
MANILA = ((232, 200, 128), (222, 188, 116), (238, 208, 140))
SLOTS = 13                                       # çekmecede aynı anda adı okunan dosya sayısı


class EventFilesPage(ScenePage):
    TITLE = "Olay dosyaları"
    SUBTITLE = "Büyük çizgi roman olaylarının arşivi"
    FIRST_VIEW = "list_view"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.current_id = None
        self.universe, self.sort = FILTER_ALL, "Yayın tarihine göre"
        self.results, self.index = [], 0             # Süzgece uyan olaylar ve çekilen dosyanın sırası
        self._search_job = None
        self._list_state = None
        self.empty = None                            # çekmecenin dosyasız zemini (PIL): her adımda dosyalar bunun üstüne çizilir
        self.visuals = {}                            # [VERİ YAPISI: DICTIONARY] (olay, boy) -> çekilen dosyadaki resim
        self.list_view = SceneView(self, app, "events", self._draw_drawer, back=app.go_room)
        self.search_entry = Slip(self.list_view, self._schedule_refresh)
        self.search_entry.bind("<Return>", lambda _e: self._open_selected())
        self.detail_view = Dossier(self, app, self.show_list, "Çekmeceye dön")
        self.list_view.on_wheel(lambda delta: self.select(self.index + (-1 if delta > 0 else 1)))
        for key, step in (("<Up>", -1), ("<Down>", 1), ("<Prior>", -8), ("<Next>", 8)):
            self.list_view.bind(key, lambda _e, d=step: self.select(self.index + d))
        self.list_view.bind("<Return>", lambda _e: self._open_selected())

    # ---- Olayın görseli ---------------------------------------------------
    def _event_comics(self, event):
        return [self.data.get_comic(c) for c in event.get("comics", []) if c in self.data.comics]

    def _event_characters(self, event):
        return [self.data.get_character(c) for c in event.get("characters", []) if c in self.data.characters]

    def _event_visual(self, event):
        """Olayı temsil eden görsel (PIL): ilgili ilk çizgi romanın kapağı, yoksa ilk karakterin
        portresi, o da yoksa olay adıyla tasarlanmış geçici kapak."""
        comics = self._event_comics(event)
        if comics:
            return images.comic_cover_pil(comics[0], images.MASTER_COVER)
        characters = self._event_characters(event)
        if characters:
            return images.character_master(characters[0])
        return images.make_comic_placeholder(event, images.MASTER_COVER)

    # =================================================================
    # 1) ÇEKMECE
    # =================================================================
    def _schedule_refresh(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(180, self.refresh)

    def refresh(self, show=True):
        """Süzgece uyan olayları çekmeceye dizer; çekili dosya listede kaldıysa yerinde kalır. (show=False: çizmeden)"""
        self._search_job = None
        state = (self.data.version, self.search_entry.get(), self.universe, self.sort)
        if state == self._list_state:                # Hiçbir şey değişmedi: çekmece zaten hazır
            return
        self._list_state = state
        self.prepare()
        if show:
            self._refill()

    def prepare(self):
        selected = self.selected()
        self.results = self.data.search_events(self.search_entry.get(), None if self.universe == FILTER_ALL else self.universe,
                                               SORTS[self.sort])
        ids = [event["id"] for event in self.results]
        self.index = ids.index(selected["id"]) if selected and selected["id"] in ids else 0

    def selected(self):
        return self.results[self.index] if self.index < len(self.results) else None

    def select(self, index):
        index = max(0, min(index, len(self.results) - 1))
        if index != self.index and self.results:
            self.index = index
            self._refill()

    def encore(self):
        event = self.selected()
        if event:
            self.detail_view.rehearse(lambda view, *box: self._draw_cover(view, event, *box))

    def _open_selected(self):
        if self.selected():
            self.open_detail(self.selected()["id"])

    def _set(self, **options):
        """Süzgeç düğmeleri: üst sıra da değişir, sahne bir kez, bütünüyle çizilir."""
        for name, value in options.items():
            setattr(self, name, value)
        self.refresh(show=False)
        self.list_view.redraw()

    def _draw_drawer(self, view):
        s, y = view.s, 14 * view.s
        x = view.search_slip(self.search_entry, 190 * s, y, min(236 * s, view.w * .20), "Olay, sayı, yazar, karakter")
        x = view.tab_row([FILTER_ALL] + config.UNIVERSES, self.universe, lambda n: self._set(universe=n), x + 14 * s, y + 38 * s) + 10 * s
        other = next(name for name in SORTS if name != self.sort)
        view.label_button(x, y + 5 * s, self.sort, lambda: self._set(sort=other), "white", 13, tags="ustte")
        view.label_button(view.w - 12 * s, y + 5 * s, "Yeni olay", self._new_event, "red", 14, "ne", "ustte")
        self.empty = view.base
        self._fill_drawer(view)

    def _refill(self):
        """Yalnızca dosyaları yeniler (çekmecenin kendisi yerinde kalır)."""
        if self.list_view.w and self.empty:          # Henüz ekrana gelmediyse: ilk boyutlanınca _draw_drawer çizer
            self._fill_drawer(self.list_view)
            self.list_view.show_floor()

    def _fill_drawer(self, view):
        """Dosyaları arkadan öne, zeminin üstüne çizer; çekilen dosya en önde açılır."""
        s, view.base = view.s, self.empty.copy()
        view.delete("dosya")
        view.clear_spots("dosya")
        if not self.results:
            view.picture(view.w / 2, view.h * .42, print_art.caption("Uygun olay yok. 'Yeni olay' ile kendi olayını ekleyebilirsin.", int(17 * s)),
                         "c", "dosya", "bos")
            return
        # Pencere: çekilen dosya görünen dizinin ortalarında kalsın
        first = max(0, min(self.index - SLOTS // 2, len(self.results) - SLOTS))
        shown = list(enumerate(self.results))[first:first + SLOTS]
        spots = []
        card_top = view.h * .565
        for slot, (index, event) in enumerate(shown):
            t = (slot + .4) / SLOTS                   # 0: çekmecenin arkası, 1: önü
            z = .16 + .66 * t
            (x0, y), (x1, _y) = view.at((-2.80, .955, z)), view.at((-1.76, .955, z))
            spots.append((index, self._draw_folder(view, event, index, x0, x1, y, card_top + 40 * s, index == self.index)))
        for index, shape in spots:
            view.spot(shape, lambda i=index: self.select(i), None, "dosya")
        self._draw_pulled(view, self.selected(), card_top)
        if first > 0 or first + SLOTS < len(self.results):
            view.picture(view.w - 14 * s, 64 * s, print_art.caption(f"{self.index + 1} / {len(self.results)} dosya", int(14 * s), line=max(1, int(2 * s))),
                         "ne", "dosya", "sayac")
        view.tag_raise("ustte")
        view.raise_back()

    def _draw_folder(self, view, event, index, x0, x1, y, bottom, chosen):
        """Ayakta duran bir karton dosya: üstte kaydırmalı kulakçığı, altı öndekinin arkasında kalır."""
        s, draw, width = view.s, ImageDraw.Draw(view.base), x1 - x0
        tone = (255, 222, 92) if chosen else MANILA[index % 3]
        lift = 12 * s if chosen else 0
        size = max(11, width / 46)
        face = print_art.font("kalin", size)
        text = f"{event.get('year') or '?'}   {event['title']}" if self.sort == "Yayın tarihine göre" else \
            f"{event.get('universe')} #{event.get('story_order') or '?'}   {event['title']}"
        tab_w, tab_h = min(width * .46, face.getlength(text) + size * 2.4), size * 1.75
        while face.getlength(text) > tab_w - size * 1.6 and len(text) > 6:
            text = text[:-2].rstrip("… ") + "…"
        tx = x0 + (width - tab_w) * ((index % 4) / 3)
        top = y - lift
        shape = [(x0, bottom), (x0, top), (tx, top), (tx + size * .6, top - tab_h), (tx + tab_w - size * .6, top - tab_h), (tx + tab_w, top),
                 (x1, top), (x1, bottom)]
        shadow = Image.new("L", (int(width + 8 * s), int(10 * s)), 70)
        view.base.paste((20, 10, 2), (int(x0 - 4 * s), int(top - 6 * s)), shadow)
        draw.polygon(shape, fill=tone)
        draw.line(shape, fill=INK, width=max(1, int(2 * s)), joint="curve")
        accent = print_art.rgb(config.universe_color(event.get("universe")))
        draw.rectangle((tx + size * .75, top - tab_h * .78, tx + size * 1.05, top - tab_h * .20), fill=accent)
        draw.text((tx + size * 1.35, top - tab_h / 2), text, font=face, fill=INK, anchor="lm")
        return [(x0, top), (tx, top), (tx + size * .6, top - tab_h), (tx + tab_w - size * .6, top - tab_h), (tx + tab_w, top), (x1, top),
                (x1, top + 22 * s), (x0, top + 22 * s)]

    def _photo(self, event, w, h, cell):
        """Çekilen dosyadaki görsel (bir kez hazırlanır)."""
        key = (event["id"], w, h, self.data.version)
        photo = self.visuals.get(key)
        if photo is None:
            if len(self.visuals) > 40:
                self.visuals.clear()
            visual = self._event_visual(event)
            photo = visual.resize((w, h), Image.LANCZOS) if self._event_comics(event) else \
                print_art.print_photo(visual, (w, h), cell=cell, centering=(.5, .2)).copy()
            ImageDraw.Draw(photo).rectangle((0, 0, w - 1, h - 1), outline=INK, width=max(1, int(2 * self.list_view.s)))
            self.visuals[key] = photo
        return photo

    def _draw_pulled(self, view, event, top):
        """Çekilen dosya: önde, bize dönük duran kâğıt."""
        s = view.s
        w = min(1010 * s, view.w - 60 * s)
        x, h, m = (view.w - w) / 2, view.h - top - 16 * s, 12 * s
        art3d.lay_paper(view.base, (w, h), (255, 222, 92), x, top, 0, 12 * s, 150, (4 * s, 10 * s))
        view.base.paste(art3d.paper((w - m * 2, h - m * 1.2), PAPER), (int(x + m), int(top + m)))
        # Görsel
        ph = h - m * 1.2 - 28 * s
        pw = ph * .70
        px, py = x + m + 14 * s, top + m + 14 * s
        view.base.paste(self._photo(event, int(pw), int(ph), max(4, int(4.4 * s))), (int(px), int(py)))
        tx, tw = px + pw + 22 * s, x + w - m - 18 * s - px - pw - 22 * s
        accent = print_art.rgb(config.universe_color(event.get("universe")))
        title = print_art.fit_lettering(headline(event["title"], event), int(38 * s), tw - 130 * s, fill=(255, 255, 255), plate=accent)
        view.base.paste(title, (int(tx - 4 * s), int(py - 6 * s)), title)
        view.create_text(x + w - m - 16 * s, py + 2 * s, anchor="ne", text=self.data.event_period(event), fill="#D9241C",
                         font=canvas_font(view, 21, "bold"), tags="dosya")
        y = py + title.height + 2 * s
        facts = [event.get("issues"), f"{len(self._event_characters(event))} karakter"]
        if self.data.is_in_research_queue(event["id"], "event"):
            facts.append("araştırma sırasında")
        line = view.clipped(tx, y, "   ·   ".join(f for f in facts if f), tw, canvas_font(view, 13, "bold"), "#574C3D", "nw", "dosya")
        y = view.bbox(line)[3] + 6 * s
        room = py + ph - 42 * s - y
        text = " ".join((event.get("description") or "Açıklama eklenmemiş.").split())
        if event.get("consequences"):
            text += "\n\nSonuç: " + " ".join(event["consequences"].split())
        view.paragraph(tx, y, text, tw, room, canvas_font(view, 15), tags="dosya")
        view.spot((x, top, x + w, top + h), self._open_selected, None, "dosya")
        bx = tx
        for label, _icon, command, kind in [("Dosyayı aç", "", self._open_selected, "primary")] + self._actions(event):
            bx += view.label_button(bx, py + ph - 33 * s, label, command, {"primary": "red" if label == "Dosyayı aç" else "yellow",
                                                                         "danger": "white"}.get(kind, "white"), 14, tags="dosya", tag="dosya")[0] + 4 * s

    # =================================================================
    # SAYFA GÖSTERİMİ
    # =================================================================
    def on_show(self, event_id=None, **kwargs):
        if event_id and event_id in self.data.events:
            self.open_detail(event_id)
        elif self.current_id in self.data.events:
            self.show_detail()
        else:
            self.show_list()

    def show_list(self):
        last, self.current_id = self.current_id, None
        self.show_view(self.list_view)
        self.list_view.focus_set()
        self.refresh()
        ids = [event["id"] for event in self.results]
        if last in ids:
            self.select(ids.index(last))

    def escape(self):
        if self.current_id is None:
            return False
        self.show_list()
        return True

    def open_detail(self, event_id):
        self.current_id = event_id
        self.show_detail()

    def refresh_after_change(self):
        """Sıra durumu değişti: açık olan görünüm (dosya ya da çekmece) tazelenir."""
        if self.current_id:
            self.show_detail()
        else:
            self.refresh()

    # =================================================================
    # 2) KARTON DOSYA
    # =================================================================
    def show_detail(self):
        event = self.data.get_event(self.current_id)
        if event is None:
            self.show_list()
            return
        self.detail_view.show((self.current_id, self.data.version), lambda view, *box: self._draw_cover(view, event, *box),
                              [("Ne oldu?", lambda leaf: self._fill_story(leaf, event)),
                               ("Kimler vardı?", lambda leaf: self._fill_people(leaf, event)),
                               ("Zaman çizgisi", lambda leaf: self._fill_timeline(leaf, event))])

    def _actions(self, event):
        """Dosyadaki düğmeler: (yazı, ikon, komut, stil)."""
        event_id = event["id"]
        in_queue = self.data.is_in_research_queue(event_id, "event")
        actions = [("Araştır", "search", lambda: self._investigate(event_id), "primary"),
                   ("Sırada" if in_queue else "Sıraya ekle", "queue", lambda: self._enqueue(event_id), "secondary")]
        if self.data.can_edit_event(event_id):
            actions.append(("Düzenle", "edit", lambda: self._edit(event_id), "secondary"))
            actions.append(("Sil", "delete", lambda: self._delete(event_id), "danger"))
        return actions

    def _draw_cover(self, view, event, x, y, w, h):
        s, pad = view.s, 22 * view.s
        actions = self._actions(event)
        foot = view.stamps_height(actions, w - pad * 2)
        ph = int(min(h * .50, (w * .48) * 1.5, h - foot - 6 * 27 * s - 74 * s))   # 6 künye satırına yer kalsın
        box = view.photograph(self._event_visual(event).resize((int(ph * 2 / 3), ph), Image.LANCZOS), x + pad, y + 20 * s, 2.0)
        tx = x + pad + box[2] + 14 * s
        room = x + w - tx - 14 * s
        accent = print_art.rgb(config.universe_color(event.get("universe")))
        bottom = view.heading(headline(event["title"], event), tx, y + 26 * s, room, 36, plate=accent)
        item = view.create_text(tx, bottom + 4 * s, anchor="nw", width=room, text=self.data.event_period(event), fill=C["red"],
                                font=canvas_font(view, 22, "bold"))
        rows = [("EVREN", event.get("universe")),
                ("HİKÂYE SIRASI", f"#{event['story_order']}" if event.get("story_order") else ""),
                ("YAYINEVİ", event.get("publisher")), ("SAYILAR", event.get("issues")), ("YAZAR / ÇİZER", event.get("creators")),
                ("KAYIT", "Hazır olay" if event.get("builtin") else "Senin eklediğin olay")]
        view.typed(x + pad, max(y + 20 * s + box[3], view.bbox(item)[3]) + 14 * s, w - pad * 2, rows)
        view.stamps(actions, x + pad, y + h - foot - 8 * s, w - pad * 2)

    def _fill_story(self, leaf, event):
        for title, text in (("Ne oldu?", event.get("description") or "Açıklama eklenmemiş."),
                            ("Sonuçları ve etkisi", event.get("consequences") or "—")):
            leaf.section(title)
            leaf.text(text, 15, gap=9)

    def _fill_people(self, leaf, event):
        leaf.section("Olaydaki karakterler")
        leaf.chips([{"text": character["name"], "character": character, "color": config.universe_color(character.get("universe")),
                     "command": lambda c=character["id"]: self.app.show_page("comicverse", character_id=c)}
                    for character in self._event_characters(event)], 38, 8, bold=True, empty="Bu olaya karakter bağlanmamış.")
        leaf.covers("İlgili çizgi romanlar", self._event_comics(event), self.data,
                    lambda comic_id: self.app.show_page("library", comic_id=comic_id), "Bu olaya çizgi roman bağlanmamış.")

    def _fill_timeline(self, leaf, event):
        """Aynı evrendeki olaylar hikâye sırasıyla; bu olay işaretlidir."""
        leaf.section(f"{event.get('universe')} zaman çizgisi", "Hikâye sırasına göre. Bir olaya tıklayınca dosyası açılır.")
        rows = []
        for other in self.data.search_events(universe=event.get("universe"), sort="story"):
            here = other["id"] == event["id"]
            rows.append({"text": f"#{other.get('story_order') or '?'}   {other['title']}", "right": self.data.event_period(other),
                         "dot": (C["red"], 12) if here else (C["faint"], 8),
                         "command": None if here else lambda i=other["id"]: self.open_detail(i)})
        leaf.links(rows, 36, 13, gap=2)

    # =================================================================
    # İŞLEMLER
    # =================================================================
    def _investigate(self, event_id):
        investigation, created = self.data.open_or_create_investigation("event", event_id)
        self.app.toast("Yeni araştırma dosyası açıldı" if created else "Açık araştırma dosyasına gidildi", "success")
        self.app.show_page("investigation", investigation_id=investigation["id"])

    def _enqueue(self, event_id):
        # [VERİ YAPISI: QUEUE] ENQUEUE
        if self.data.enqueue_research(event_id, "event"):
            self.app.toast(f"Araştırma sırasına eklendi ({len(self.data.research_queue)}. sırada)", "success")
        else:
            self.app.toast("Bu olay zaten araştırma sırasında", "info")
        self.app.refresh_footer()
        self.refresh_after_change()

    def _report_unknown(self, unknown):
        if unknown:
            messagebox.showinfo("Bazı karakterler bulunamadı",
                                "Şu adlar ansiklopedide olmadığı için olaya bağlanmadı:\n" + ", ".join(unknown),
                                parent=self.app)

    def _new_event(self):
        def saved(event, unknown):
            self.app.toast(f"'{event['title']}' olaylara eklendi", "success")
            self._report_unknown(unknown)
            self.open_detail(event["id"])
        EventFormDialog(self.app, None, saved)

    def _edit(self, event_id):
        def saved(_event, unknown):
            self.app.toast("Değişiklikler kaydedildi", "success")
            self._report_unknown(unknown)
            self.show_detail()
        EventFormDialog(self.app, self.data.get_event(event_id), saved)

    def _delete(self, event_id):
        event = self.data.get_event(event_id)
        if not messagebox.askyesno("Olayı sil", f"'{event['title']}' kalıcı olarak silinsin mi?\n"
                                                "Araştırma sırasından ve kanıt panolarından da çıkarılacak.",
                                   parent=self.app):
            return
        try:
            self.data.delete_event(event_id)
        except PermissionError as error:
            messagebox.showerror("Silinemedi", str(error), parent=self.app)
            return
        self.app.toast("Olay silindi", "success")
        self.app.refresh_footer()
        self.show_list()
