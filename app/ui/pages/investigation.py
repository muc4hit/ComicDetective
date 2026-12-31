"""
investigation.py — Gizem panosu: duvardaki mantar pano.

DOSYALAR (dosya seçili değilken)
  • Üstte iğnelenmiş dört vaka ilanı (Dedektif Oyunu), yanında zorluk ve "yeni dosya / sıradakini araştır"
  • Altta karton dosyalar (tekerlekle çevrilir) ve en çok bağlantısı olan karakterler (tıkla, dosyası açılsın)
  • Sağda tamamlanan dosyaların yığını: yalnızca en üstteki geri açılabilir (STACK)

SORUŞTURMA (bir dosya seçilince)
  • Pano    : sürüklenebilir fotoğraflar, kırmızı ipler üzerinde BFS adım sayısı
  • Kapak   : dosya no, başlık, soru, beş adımlık ilerleme, işlemler (tamamla, düzenle, rapor, sil)
  • Defter  : sağdaki kâğıt. Üç yaprağı vardır:
        ŞÜPHELİLER : vaka kartı ve ipuçları, arayıp iğneleme, Graph komşuları (role göre süzülür), analiz
        NOTLAR     : notlar (Ctrl+Enter ile ekle, düzenle, sil), kendiliğinden kaydedilen sonuç
        KANITLAR   : kanıt listesi (BFS yolları), evren içi zaman çizelgesi, soruşturma günlüğü

DEDEKTİF OYUNU (dosyaya bir amaç): rütbe, zorluk, 4 oyun türü
  Bağlantı Zinciri : iki karakteri karakter / olay / çizgi roman halkalarıyla bağla (karma graf, BFS)
  Olay Köprüsü     : iki karakterin birlikte yer aldığı olayı / çizgi romanı iğnele
  Ortak Bağlantı   : iki karakterin ikisiyle de bağlantılı karakteri iğnele (Graph ortak komşu)
  Gizli Şüpheli    : ipuçlarını KUYRUKTAN sırayla aç, gizli karakteri iğneleyerek suçla

KULLANILAN VERİ YAPILARI
  [QUEUE] "Sıradakini araştır" → data.investigate_next_in_queue() → DEQUEUE
  [STACK] "Tamamla" → PUSH, "En üsttekini geri aç" → POP (yalnızca en üstteki açılabilir)
  [GRAPH] İpuçları graph.neighbors(), kanıt yolları graph.find_path() (BFS),
          dedektif analizi panodaki karakterlerin ortak komşularıyla bulunur,
          Bağlantı Zinciri panoyla sınırlı BFS ile kontrol edilir, ipucu çok kaynaklı BFS ile bulunur
  [QUEUE] Gizli Şüpheli ipuçları bir kuyrukta durur; "Yeni ipucu" DEQUEUE yapar
"""

import random
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageDraw, ImageTk

from app import config
from app.core import art3d, courtesy, images, print_art
from app.core.data_manager import CASE_LEVELS, CASE_TYPES, case_number, format_duration
from app.core.text_utils import normalize_text, slugify, upper
from app.ui import warmup
from app.ui.dialogs.investigation_form import InvestigationFormDialog
from app.ui.office import Mute, SceneView, ScenePage, Slip, plaque, stock_photo
from app.ui.sheet import Sheet, note_field
from app.ui.widgets import canvas_font, truncate, ui_scale

C = config.COLORS
N = config.NIGHT_COLORS
INK, PAPER, YELLOW = print_art.INK, print_art.PAPER, print_art.YELLOW
MANILA = ((232, 200, 128), (222, 188, 116), (238, 208, 140))
FILTERS = {"Açık": "acik", "Tamamlanan": "tamamlandi", "Tümü": None}
EVIDENCE_KINDS = {"Karakter": "character", "Çizgi roman": "comic", "Olay": "event"}
KIND_ICONS = {"character": "people", "comic": "book", "event": "calendar"}
KIND_LABELS = {"character": "Karakter", "comic": "Çizgi roman", "event": "Olay"}
# İlişki türüne göre soruşturmadaki rol (Graph kenar türünden)
ROLES = {"dusman": ("ŞÜPHELİ", "#C2183F"), "dost": ("MÜTTEFİK", "#1B7F43"), "ortak": ("ORTAK", "#A8650B"),
         "aile": ("AİLE", "#6A28C9"), "akil_hocasi": ("AKIL HOCASI", "#0F4C9C"), "": ("İLGİLİ", "#574C3D")}
STRING_RED = "#B0202C"
TABS = {"board": "Şüpheliler", "notes": "Notlar", "evidence": "Kanıtlar"}       # defterin yaprakları
ALL_ROLES = "TÜMÜ"
# Vaka ilanlarındaki iki yüz (yalnızca resim; vakalar her seferinde ağdan üretilir)
CASE_FACES = {"zincir": ("batman", "thanos"), "olay": ("iron-man", "captain-america"), "ortak": ("superman", "wonder-woman"),
              "supheli": ("joker", None)}


# =====================================================================
# KANIT PANOSU — tk.Canvas üzerinde sürüklenebilir polaroidler ve kırmızı ipler
# =====================================================================
class EvidenceBoard(tk.Canvas):
    """Tek pano bütün dosyalar için kullanılır: load() seçilen dosyanın kartlarını iğneler. Boyunu sahnedeki yerinden alır
    (fit_in); böylece daha ekrana gelmeden çizilebilir."""

    def __init__(self, master, page):
        super().__init__(master, bg="#8A5A2C", highlightthickness=0, bd=0)
        self.scale = ui_scale(self)
        self.page, self.data = page, page.data
        self.investigation, self.locked, self.positions, self.items, self.goal = None, False, {}, [], None
        self.photos = {}            # ekrandaki kartların Tk resimleri (silinmesinler diye referans tutulur)
        self.w = self.h = 0
        self._drag = self._background = None
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", self._on_double)
        self.bind("<Motion>", self._on_motion)

    def load(self, investigation):
        """Dosyanın kartlarını panoya dizer (kullanıcının sürüklediği kartlar yerinde kalır)."""
        self.investigation, self.locked = investigation, investigation.get("status") == "tamamlandi"
        self.positions = self.page.board_positions.setdefault(investigation["id"], {})
        self.items = self._collect()
        self.redraw()

    def fit_in(self, picture):
        """Mantar zemin: sahnedeki panonun, bu tuvalin arkasında kalan parçası. Panonun boyu da odur."""
        self.w, self.h = picture.size
        self._background = ImageTk.PhotoImage(picture, master=self)

    def understudy(self, view):
        return DryBoard(self.data, view.s)

    # ---- Panodaki kartlar ------------------------------------------------
    def _collect(self):
        """Konu kartı + kanıt kartları. Her kart: key, kind, id, title, subtitle, photo, stamp, path.
        Vakada iki uç kart vardır: konu solda (BAŞLANGIÇ / 1. KİŞİ), goal["target"] sağda (HEDEF / 2. KİŞİ).
        Tahmin oyunlarında doğru cevap "CEVAP", yanlış tahmin "YANLIŞ" damgası alır."""
        inv = self.investigation
        items = []
        status = self.data.goal_status(inv)
        self.goal = status if status and not status["broken"] else None
        case = self.goal["type"] if self.goal else None
        ends = {"zincir": (("BAŞLANGIÇ", C["gold"]), ("HEDEF", STRING_RED)),
                "olay": (("1. KİŞİ", C["gold"]), ("2. KİŞİ", C["gold"])),
                "ortak": (("1. KİŞİ", C["gold"]), ("2. KİŞİ", C["gold"])),
                "supheli": (None, ("SUÇLU", C["green"]))}.get(case, (None, None))
        kind, ref_id = inv.get("subject_kind"), inv.get("subject_id")
        if kind and self.data.ref_exists(kind, ref_id):
            items.append(self._card(kind, ref_id, subject=True))
            if self.goal:
                items[0]["stamp"] = ends[0]
        elif case == "supheli":                               # Gizli şüpheli: soru işaretli dosya kartı
            clues = len(self.goal.get("clues", []))
            items.append({"key": "subject", "kind": "", "id": None, "title": "GİZLİ ŞÜPHELİ",
                          "subtitle": f"{clues} ipucu açık  ·  {self.goal['wrong']} yanlış", "photo": None,
                          "stamp": ("? ? ?", STRING_RED), "subject": True, "path": None, "note": True,
                          "label": "VAKA"})
        else:
            items.append({"key": "subject", "kind": "", "id": None, "title": truncate(inv["title"], 26),
                          "subtitle": "Genel araştırma", "photo": None, "stamp": ("DOSYA", C["gold"]),
                          "subject": True, "path": None, "note": True, "label": "DOSYA"})
        roles = {}
        if kind == "character":
            for relation in self.data.relations_of(ref_id):            # [GRAPH] komşular → rol
                roles[relation["id"]] = relation["type"]
        for evidence in self.data.evidence_items(inv):                   # [GRAPH] BFS yolları
            card = self._card(evidence["kind"], evidence["id"], path=evidence["path"], role=roles.get(evidence["id"]))
            if evidence.get("target"):
                card.update(target=True, stamp=ends[1])
            elif evidence.get("verdict") == "dogru":
                card.update(stamp=("CEVAP", C["green"]), answer=True)
            elif evidence.get("verdict") == "yanlis":
                card.update(stamp=("ELENDİ" if case == "supheli" else "YANLIŞ", "#7A1420"))
            items.append(card)
        # Vakada başlangıç ve hedef dışındaki kartlar ortadaki alana dizilir
        self._middle = [i["key"] for i in items if not i["subject"] and not i.get("target")]
        return items

    def _card(self, kind, ref_id, subject=False, path=None, role=None):
        name = self.data.ref_name(kind, ref_id)
        card = {"key": f"{kind}:{ref_id}", "kind": kind, "id": ref_id, "subject": subject, "path": path,
                "photo": None, "stamp": None, "note": kind == "event"}
        if kind == "character":
            character = self.data.get_character(ref_id)
            card.update(title=name, subtitle=character.get("real_name") or character.get("universe", ""),
                        photo=images.character_master(character))
            if subject:
                card["stamp"] = ("KONU", C["gold"])
            elif role:                                         # Konuyla doğrudan ilişki türü (Graph kenarı)
                card["stamp"] = (upper(config.relation_label(role)), config.relation_color(role))
        elif kind == "comic":
            comic = self.data.get_comic(ref_id)
            card.update(title=self.data.comic_display_title(comic), subtitle=str(comic.get("year") or ""),
                        photo=images.comic_cover_pil(comic, images.MASTER_COVER))
        else:
            event = self.data.get_event(ref_id)
            card.update(title=name, subtitle=self.data.event_period(event))
            if subject:
                card["stamp"] = ("KONU", STRING_RED)
        return card

    @property
    def _fit(self):
        """Kart ölçeği: pano genişledikçe büyür; vakada, en küçük pencerede de sığacak kadar küçülür."""
        wide = self.w / self.scale
        return min(1.0, max(0.62, wide / 980)) if self.goal else min(1.25, max(0.82, wide / 860))

    def _card_size(self, item):
        s, end = self.scale * self._fit, item["subject"] or item.get("target")
        if self.goal:                                     # Vakada kartlar daha büyük (pano da büyük)
            if item["note"]:
                base = (176, 128) if end else (150, 108)
            elif item["kind"] == "comic":
                base = (124, 172)
            else:
                base = (164, 208) if end else (124, 160)
        elif item["note"]:
            base = (150, 110) if item["subject"] else (132, 96)
        elif item["kind"] == "comic":
            base = (108, 150)
        else:
            base = (150, 190) if end else (112, 144)
        return int(base[0] * s), int(base[1] * s)

    def _look(self, item, highlight=False):
        """Kartın resmi (çizilmişse önbellekten) ve raptiyesinin, kartın ortasına göre yeri."""
        return images.board_card(item["key"], self._card_size(item), item["title"], item.get("subtitle", ""), item["photo"], item["stamp"],
                                 highlight=highlight, note=item["note"], label=item.get("label", "OLAY"))

    def _case_position(self, item):
        """Vaka yerleşimi: konu solda, ikinci kişi / hedef sağda, ara kanıtlar ortada
        sütunlar halinde (soldan sağa iğnelenme sırasıyla)."""
        w, gap = self.w, 14 * self.scale
        end_w = self._card_size({"note": False, "kind": "character", "subject": True})[0]
        margin = (end_w / 2 + gap) / w                     # Uç kartın merkezi (kenardan)
        if item["subject"]:
            return margin, 0.5
        if item.get("target"):
            return 1 - margin, 0.5
        # Ara kartlar iki uç kartın ARASINDAKİ alana dizilir; sığmazsa satır sayısı artar
        left, right = 2 * margin, 1 - 2 * margin
        mid_w = self._card_size({"note": False, "kind": "character", "subject": False})[0] + 8 * self.scale
        fit_columns = max(1, int((right - left) * w // mid_w))
        slot, count = self._middle.index(item["key"]), len(self._middle)
        rows = min(3, max(1 if count <= 2 else 2 if count <= 8 else 3, -(-count // fit_columns)))
        columns = -(-count // rows)                       # Yukarı yuvarlanmış bölme
        column, row = divmod(slot, rows)
        x = left + (right - left) * (column + 0.5) / columns
        y = 0.5 if rows == 1 else 0.24 + 0.54 * row / (rows - 1)
        return x, y

    def _default_position(self, index, count):
        """Konu ortada; kanıtlar sağına ve soluna sütunlar halinde (pano geniş, alçak olduğu için).
        Dönen değerler panonun genişlik/yükseklik oranıdır (0..1)."""
        if index == 0:
            return 0.5, 0.5
        n = count - 1                                     # Kanıt sayısı
        slot = index - 1
        left = slot % 2 == 0                              # Sırayla bir sola bir sağa
        side_index = slot // 2                            # O taraftaki kaçıncı kart
        side_count = (n + 1) // 2 if left else n // 2     # O taraftaki toplam kart
        column, row = divmod(side_index, 2)               # Sütun başına 2 kart; 0: dış sütun, 1: iç sütun...
        in_column = min(2, side_count - column * 2)
        offset = [0.11, 0.29, 0.20][min(column, 2)]       # 9. kanıttan sonrası araya serpiştirilir (sürüklenebilir)
        x = offset if left else 1 - offset
        y = 0.5 if in_column == 1 else 0.24 + 0.54 * row / (in_column - 1)
        if column == 1:                                    # İç sütun biraz kaydırılır (üst üste binmesin)
            y = min(0.82, y + 0.08)
        elif column >= 2:
            y = 0.5 + (0.12 if row else -0.12)
        return x, y

    def _pos(self, item, index):
        """Kartın merkezi. Kullanıcının sürükleyip bıraktığı kartlar o yerde kalır (self.positions);
        diğerleri her çizimde güncel kart sayısına göre otomatik yerleştirilir."""
        fx, fy = self.positions.get(item["key"]) or (self._case_position(item) if self.goal else
                                                     self._default_position(index, len(self.items)))
        return fx * self.w, fy * self.h

    # ---- Çizim -----------------------------------------------------------
    def redraw(self):
        s, w, h = self.scale, self.w, self.h
        if w < 50 or self.investigation is None:
            return
        self.delete("all")
        self.photos = {}
        self.create_image(0, 0, image=self._background, anchor="nw")
        hint = "Sürükle: taşı  ·  çift tıkla: kaydı aç  ·  " + (
            "altın ip: kurulan zincir" if self.goal and self.goal["type"] == "zincir" else
            "doğru kart iki kişiye de bağlanır" if self.goal and self.goal["type"] != "supheli" else
            "yanlış suçlanan ELENDİ damgası alır" if self.goal else "kırmızı ip: konuya en kısa yol (BFS)")
        for dx, color in ((1, "#2A1606"), (0, "#FFF3D6")):
            self.create_text(12 * s + dx, h - 12 * s + dx, anchor="w", text=hint, fill=color, font=canvas_font(self, 12, "bold"))
        if self.positions:
            item = self.create_text(w - 12 * s, h - 12 * s, anchor="e", text="Düzeni sıfırla", fill="#FFCE1F", font=canvas_font(self, 13, "bold"))
            self.tag_bind(item, "<Button-1>", lambda _e: self.after_idle(self.page._reset_layout))

        centers = {}
        for i, item in enumerate(self.items):
            # Kart her zaman panonun içinde kalsın (dar pencerede / büyük ölçekte kenardan taşmasın)
            cx, cy = self._pos(item, i)
            half_w, half_h = self._card_size(item)[0] / 2 + 10 * s, self._card_size(item)[1] / 2 + 10 * s
            cx = min(max(cx, half_w), max(half_w, w - half_w))
            cy = min(max(cy, half_h), max(half_h, h - half_h))
            centers[item["key"]] = (cx, cy)
        pins = {}
        dragged = self._drag["key"] if self._drag and self._drag["moved"] else None
        for item in self.items:
            picture, pin = self._look(item, item["key"] == dragged)
            self.photos[item["key"]] = stock_photo(self, picture)        # PIL → PhotoImage dönüşümü bir kez yapılır
            cx, cy = centers[item["key"]]
            pins[item["key"]] = (cx + pin[0], cy + pin[1])

        characters = [i for i in self.items if i["kind"] == "character"]
        if self.goal:
            self._draw_case_links([i for i in self.items if i["kind"]], pins)
        # İlişki bağlantıları: kanıt karakterleri arasındaki Graph kenarları (kesikli, renkli)
        for a_index, a in enumerate(characters if not self.goal else []):
            for b in characters[a_index + 1:]:
                edge = self.data.graph.get_edge(a["id"], b["id"])
                if edge and not (a["subject"] or b["subject"]):
                    (x1, y1), (x2, y2) = pins[a["key"]], pins[b["key"]]
                    self.create_line(x1, y1, x2, y2, fill=config.relation_color(edge["type"]), width=max(1, int(s)),
                                     dash=(int(6 * s), int(4 * s)))

        # Kırmızı ipler: konudan her kanıta (hafif sarkık). Vakada ip yerine gerçek bağlantılar çizilir.
        subject_key = self.items[0]["key"]
        sx, sy = pins[subject_key]
        for item in self.items[1:] if not self.goal else []:
            x2, y2 = pins[item["key"]]
            mx, my = (sx + x2) / 2, (sy + y2) / 2 + 22 * s
            self.create_line(sx, sy, mx, my, x2, y2, smooth=True, fill="#3A0B10", width=int(4 * s))
            self.create_line(sx, sy, mx, my, x2, y2, smooth=True, fill=STRING_RED, width=max(2, int(2 * s)))
            label = self._string_label(item)
            if label:
                tx, ty = (sx + 2 * mx + x2) / 4, (sy + 2 * my + y2) / 4
                text = self.create_text(tx, ty, text=label, fill="#1C1A17", font=canvas_font(self, 11, "bold"))
                x0, y0, x1, y1 = self.bbox(text)
                self.create_rectangle(x0 - 5 * s, y0 - 2 * s, x1 + 5 * s, y1 + 2 * s, fill="#E9DFC7", outline="#8C7F66")
                self.tag_raise(text)

        # Kartlar (sürüklenen en üstte)
        order = sorted(self.items, key=lambda i: i["key"] == dragged)
        for item in order:
            cx, cy = centers[item["key"]]
            self.create_image(cx, cy, image=self.photos[item["key"]], tags=("card", f"key={item['key']}"))

        if len(self.items) == 1:
            self._caption(w / 2, 30 * s, "Panoda henüz kanıt yok: sağdaki defterde birine tıkla, panoya iğnelensin")
        elif self.goal and not self._middle and not self.goal["solved"]:
            self._caption(w / 2, 30 * s, {
                "zincir": "Başlangıç ile hedefin arasına karakter, olay ya da çizgi roman iğnele",
                "olay": "İkisinin birlikte yer aldığı olayı ya da çizgi romanı iğnele",
                "ortak": "İkisiyle de bağlantılı karakteri iğnele",
                "supheli": "İpuçlarını oku, şüpheliyi ara ve iğnele (suçla)"}[self.goal["type"]])
        if self.locked:
            stamp = self.create_text(w - 120 * s, 60 * s, text="DOSYA KAPANDI", angle=12, fill="#E5332A",
                                     font=canvas_font(self, 26, "bold", family="title"))
            x0, y0, x1, y1 = self.bbox(stamp)
            self.create_rectangle(x0 - 8 * s, y0 - 2 * s, x1 + 8 * s, y1 + 2 * s, outline="#E5332A", width=int(3 * s))

    def _caption(self, x, y, text):
        """Panoya yapıştırılmış sarı yazı şeridi."""
        self.photos["serit"] = stock_photo(self, print_art.caption(text, int(15 * self.scale), line=max(1, int(2 * self.scale))))
        self.create_image(x, y, image=self.photos["serit"])

    def _draw_case_links(self, cards, pins):
        """Vaka: panodaki kartlar arasındaki GERÇEK bağlantılar (karma graf kenarları): karakter–karakter
        ilişkileri, karakter–olay ("Olayda") ve karakter–çizgi roman ("Çizgi romanda").
        Kurulan zincirin / doğru cevabın kenarları kalın altın çizgiyle, diğerleri ince çizgiyle çizilir."""
        s = self.scale
        graph = self.data.case_graph()                                    # [GRAPH] karma graf
        chain = self.goal.get("chain_keys", [])
        golden = {frozenset(pair) for pair in zip(chain, chain[1:])}
        for answer in self.goal.get("answer_keys", set()):              # Doğru cevap iki kişiye altınla bağlanır
            if self.goal["type"] in ("olay", "ortak"):
                golden |= {frozenset((answer, f"character:{self.goal['start']}")),
                           frozenset((answer, self.goal["target_key"]))}
        for a_index, a in enumerate(cards):
            for b in cards[a_index + 1:]:
                edge = graph.get_edge(a["key"], b["key"])                # [GRAPH] doğrudan bağlantı var mı?
                if not edge:
                    continue
                (x1, y1), (x2, y2) = pins[a["key"]], pins[b["key"]]
                color = {"olay": "#C9B88F", "cizgi_roman": "#8FB3C9"}.get(edge["type"]) or \
                    config.relation_color(edge["type"])
                label = {"olay": "Olayda", "cizgi_roman": "Çizgi romanda"}.get(edge["type"]) or \
                    config.relation_label(edge["type"])
                if frozenset((a["key"], b["key"])) in golden:
                    self.create_line(x1, y1, x2, y2, fill="#3A2A08", width=int(7 * s))
                    self.create_line(x1, y1, x2, y2, fill=N["gold"], width=max(3, int(4 * s)))
                else:
                    self.create_line(x1, y1, x2, y2, fill="#1A1030", width=int(4 * s))
                    self.create_line(x1, y1, x2, y2, fill=color, width=max(2, int(2 * s)),
                                     dash=(int(6 * s), int(4 * s)) if edge["type"] in ("olay", "cizgi_roman") else None)
                tx, ty = (x1 + x2) / 2, (y1 + y2) / 2
                text = self.create_text(tx, ty, text=label, fill="#1C1A17", font=canvas_font(self, 10.5, "bold"))
                x0, y0, x1b, y1b = self.bbox(text)
                self.create_rectangle(x0 - 4 * s, y0 - 1 * s, x1b + 4 * s, y1b + 1 * s, fill="#E9DFC7",
                                      outline="#8C7F66")
                self.tag_raise(text)

    @staticmethod
    def _string_label(item):
        if item["kind"] != "character":
            return KIND_LABELS.get(item["kind"], "")
        if item["path"] is None:
            return ""
        if not item["path"]:
            return "bağlantı yok"
        steps = len(item["path"]) - 1
        return f"BFS {steps} adım"

    # ---- Fare ------------------------------------------------------------
    def _key_at(self, x, y):
        for item_id in reversed(self.find_overlapping(x - 1, y - 1, x + 1, y + 1)):
            for tag in self.gettags(item_id):
                if tag.startswith("key="):
                    return tag[4:]
        return None

    def _on_press(self, event):
        key = self._key_at(event.x, event.y)
        x, y = self.coords(f"key={key}") if key else (0, 0)  # Kart, tutulduğu yerinden taşınır (ortası fareye atlamaz)
        self._drag = {"key": key, "x": event.x, "y": event.y, "dx": x - event.x, "dy": y - event.y, "moved": False} if key else None

    def _on_drag(self, event):
        drag = self._drag
        if not drag:
            return
        if abs(event.x - drag["x"]) + abs(event.y - drag["y"]) > 3:
            drag["moved"] = True
        if drag["moved"]:
            fx = min(0.97, max(0.03, (event.x + drag["dx"]) / self.w))     # Kart panodan dışarı çıkmasın
            fy = min(0.95, max(0.05, (event.y + drag["dy"]) / self.h))
            self.positions[drag["key"]] = (fx, fy)
            self.redraw()

    def _on_release(self, _event):
        moved = self._drag and self._drag["moved"]
        self._drag = None
        if moved:
            self.redraw()

    def _on_double(self, event):
        key = self._key_at(event.x, event.y)
        opener = self.page._opener(*key.split(":", 1)) if key and ":" in key else None
        if opener:
            opener()
        else:                                    # açılacak kaydı yok (ör. not kâğıdı): tutup sürüklemek için basılmıştır
            self._on_press(event)

    def _on_motion(self, event):
        self.configure(cursor="fleur" if self._key_at(event.x, event.y) else "")


class DryBoard(Mute):
    """Panonun ekransız dublörü (bkz. office.DryView): dosyanın kartlarını önbelleğe çizer."""

    _collect, _card, _card_size, _look, _fit = (vars(EvidenceBoard)[name] for name in ("_collect", "_card", "_card_size", "_look", "_fit"))

    def __init__(self, data, scale):
        self.data, self.scale = data, scale

    def fit_in(self, picture):
        self.w, self.h = picture.size

    def load(self, investigation):
        self.investigation = investigation
        for item in self._collect():
            courtesy.give_way()
            self._look(item)


# =====================================================================
# SAYFA
# =====================================================================
class InvestigationPage(ScenePage):
    TITLE = "Gizem panosu"
    SUBTITLE = "QUEUE ile sıradakini çek, STACK ile tamamlananları geri aç, GRAPH/BFS ile bağla"
    FIRST_VIEW = "list_view"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.current_id = None
        self.filter, self.first = "Açık", 0          # Dosya süzgeci ve görünen ilk dosya sırası
        self.tab = "board"                           # Defterin açık yaprağı (bkz. TABS)
        self.role_filter = ALL_ROLES                 # Şüpheliler: hangi rol gösteriliyor
        self.evidence_kind = "character"             # Arama: karakter / çizgi roman / olay
        self.editing_note = None                     # Düzenlenen notun id'si (None: yeni not)
        self.case_level = "orta"                     # Yeni vakanın zorluğu (bkz. CASE_LEVELS)
        self._last_result = None                     # _run ile çalıştırılan son işlemin dönüş değeri
        self._search_job = self._evidence_job = self._autosave_job = None
        self._autosave_inv, self._saved_text = None, ""
        self._result_refs = []
        self.board_positions = {}                    # dosya id -> {kart: (x, y)} (panodaki yerleşim, oturum boyunca)
        self.folders = {}                            # [VERİ YAPISI: DICTIONARY] çizilmiş karton dosyalar (bkz. _folder_look)
        self.listed = None                           # dosyaların listesi verilerin hangi hâliyle çizildi

        self.list_view = SceneView(self, app, "investigation", self._compose_files, app.go_room)
        self.search_entry = Slip(self.list_view, self._schedule_list_refresh)
        self.list_view.on_wheel(lambda delta: self._turn(-1 if delta > 0 else 1))

        self.case_view = SceneView(self, app, "investigation", self._compose_case, self._open_game_hub, "Dosyalar")
        self.board = EvidenceBoard(self.case_view, self)
        self.sheet = Sheet(self.case_view)
        self.search_frame = tk.Frame(self.sheet, bg="#FFFFFF", highlightthickness=max(1, int(1.5 * ui_scale(self))),
                                     highlightbackground="#17130F")
        self.evidence_search = Slip(self.search_frame)
        self.evidence_search.configure(font=canvas_font(self, 13.5))
        self.evidence_search.pack(fill="both", expand=True, padx=int(9 * ui_scale(self)))
        self.evidence_search.hint("Adını yaz… (Enter: iğnele)")
        self.evidence_search.bind("<KeyRelease>", self._schedule_evidence_results)
        self.evidence_search.bind("<Return>", lambda _e: self._pin_first_result())
        self.note_box = note_field(self.sheet)
        self.note_box.bind("<Control-Return>", lambda _e: (self._add_note(), "break")[1])
        self.conclusion_box = note_field(self.sheet)
        self.conclusion_box.bind("<KeyRelease>", self._schedule_autosave)
        self.show_view(self.list_view)

    # =================================================================
    # SAYFA GÖSTERİMİ
    # =================================================================
    def on_show(self, investigation_id=None, **_kwargs):
        self._flush_autosave()
        if investigation_id and self.data.get_investigation(investigation_id):
            self.select(investigation_id)
            return
        if self.current_id and not self.data.get_investigation(self.current_id):
            self.current_id = None
        if not self.is_current(self.current_id):     # Başka sayfada veriler değişti
            self.refresh_current()

    def on_hide(self):
        self._flush_autosave()

    def destroy(self):
        self._flush_autosave()                       # program kapatılırken de son yazılanlar kaybolmasın
        super().destroy()

    def escape(self):
        if self.current_id is None:
            return False
        self._open_game_hub()
        return True

    def encore(self):
        """Dosya görünümü: kâğıtları ve dosyaların kartları arka planda çizilir, sonra bir kez görünmeden kurulur. İlk açılan
        dosya da böylece ötekiler kadar çabuk gelir."""
        size = self._size()
        if min(size) > 60 and size != (self.case_view.w, self.case_view.h):
            job = warmup.background(self._rehearse_cases, size, ui_scale(self.app))
            warmup.when_quiet(self.app, lambda: self._set_up_case(size), job)

    def _rehearse_cases(self, size, s):
        """[yan iş parçacığı]"""
        actor, stage = self.double(size, s, "case_view")
        actor.tab, actor.role_filter = "board", ALL_ROLES
        for investigation in [*self.data.list_investigations("acik"), *self.data.history_list()][:8]:
            actor.current_id = investigation["id"]
            actor._compose_case(stage)

    def _set_up_case(self, size):
        if self.winfo_exists() and size == self._size() != (self.case_view.w, self.case_view.h):
            with self.beneath(self.case_view):
                self.case_view.redraw(*size)
                # Yıldız, yazı tiplerimizde yoktur: Tk onu ilk seferinde bütün yazı tiplerinde arar (~25 ms)
                self.sheet.create_text(0, 0, text="★☆", font=canvas_font(self.sheet, 13))

    def _show(self, view):
        """Görünümü öne getirir. Pencerenin bu boyunda daha çizilmediyse beklemeden çizer ve True döndürür."""
        self.show_view(view)
        if (view.w, view.h) == self._size():
            return False
        view.redraw(*self._size())
        return True

    def _open_game_hub(self):
        """Dosyayı bırakıp bütün dosyaların ve vaka ilanlarının olduğu panoya döner."""
        self._flush_autosave()
        self.current_id = None
        self.refresh_current()

    def refresh_current(self):
        """İşlemden sonra ekranı yeniler (defterin kaydırma yeri ve yazılmış metinler korunur)."""
        if self.current_id is None:
            if not self._show(self.list_view) and self.listed != self.data.version:
                self.list_view.redraw()
        elif not self._show(self.case_view):
            self._render_case()
        self.mark_current(self.current_id)

    def select(self, inv_id):
        investigation = self.data.get_investigation(inv_id)
        if investigation is None:
            return
        self._flush_autosave()
        if inv_id != self.current_id:                # Başka dosya: yazı kutuları o dosyanın metinleriyle dolar
            self.current_id, self.tab = inv_id, "board"
            self.editing_note, self.role_filter = None, ALL_ROLES
            goal = investigation.get("goal")
            # Olay Köprüsü vakasında cevap bir olay / çizgi roman olduğu için arama olaylarla başlar
            self.evidence_kind = "event" if goal and self.data.case_type(goal) == "olay" else "character"
            self.note_box.delete("1.0", "end")
            self.evidence_search.delete(0, "end")
            self._load_conclusion(force=True)
            self.sheet.yview_moveto(0)
        self.refresh_current()

    # =================================================================
    # DOSYALAR
    # =================================================================
    def _compose_files(self, view):
        s, w, h, self.listed = view.s, view.w, view.h, self.data.version
        left, right = 36 * s, w - 40 * s
        title = print_art.lettering("GİZEM PANOSU", int(31 * s), fill=YELLOW, plate=print_art.RED)
        view.base.paste(title, (int(196 * s), int(6 * s)), title)
        stats = self.data.case_stats()
        missing = f"{stats['stars']} yıldız" + (f"  ·  {stats['next_rank']} için {stats['next_need'] - stats['stars']} daha" if stats["next_rank"] else "")
        plate = plaque(stats["rank"], 17 * s, missing)
        view.base.paste(plate, (int(right - plate.width), int(8 * s)), plate)
        # Dört vaka ilanı
        side = 206 * s
        top, high, gap = 66 * s, min(268 * s, h * .375), 16 * s
        wide = (right - left - side - gap * 4) / 4
        for index, key in enumerate(CASE_TYPES):
            self._case_poster(view, key, stats["by_type"][key], left + index * (wide + gap), top, wide, high, (-1.1, .7, -.6, 1.0)[index])
        # Sağda: zorluk ve yeni dosya
        x, y = right - side + 6 * s, top - 2 * s
        view.sheet(x, y, side - 6 * s, high + 4 * s, (255, 250, 236), pins=1)
        y = view.ink(x + 14 * s, y + 18 * s, "Zorluk", 15, "harf") + 4 * s
        bx = x + 12 * s
        for level, (label, _low, _high) in CASE_LEVELS.items():
            bw, bh = view.label_button(bx, y, label, lambda k=level: self._set_level(k), "yellow" if level == self.case_level else "white", 12.5, tags="ustte")
            bx += bw + 1 * s
        y += bh + 8 * s
        _w, bh = view.label_button(x + 12 * s, y, "Rastgele vaka", lambda: self._new_case(case_type="rastgele"), "ink", 14, tags="ustte")
        y += bh + 10 * s
        ImageDraw.Draw(view.base).line((x + 12 * s, y, x + side - 20 * s, y), fill=(190, 172, 132), width=max(1, int(2 * s)))
        y += 9 * s
        _w, bh = view.label_button(x + 12 * s, y, "Yeni dosya", self._new_investigation, "red", 14, tags="ustte")
        y += bh + 7 * s
        _w, bh = view.label_button(x + 12 * s, y, "Sıradakini araştır", self._investigate_next, "blue", 14, tags="ustte")
        queue = self.data.research_queue
        if queue.is_empty():
            text = "QUEUE boş. Karakter ya da olay dosyasında 'Sıraya ekle'."
        else:
            front = queue.peek()                                   # [VERİ YAPISI: QUEUE] PEEK: sıradaki (çıkarmadan bak)
            text = f"QUEUE: {len(queue)} kayıt. Önde: {self.data.ref_name(front.get('kind'), front['id'])}"
        view.ink(x + 14 * s, y + bh + 6 * s, text, 11.5, color=C["muted"], width=side - 34 * s, lines=3)
        # Dosyalar
        self.files_top = top + high + 20 * s
        x = view.search_slip(self.search_entry, left, self.files_top, 232 * s, "Dosyalarda ve notlarda ara")
        view.tab_row(FILTERS, self.filter, self._set_filter, x + 12 * s, self.files_top + 38 * s)
        self._pile(view, right - 222 * s, self.files_top, 222 * s, h - self.files_top - 26 * s)
        self.files_box = (left, self.files_top + 50 * s, right - 222 * s - 22 * s, h - 24 * s)
        self._refresh_list()

    def _case_poster(self, view, key, entry, x, y, w, h, angle):
        """Duvara iğnelenmiş vaka ilanı."""
        s, (name, about) = view.s, CASE_TYPES[key]
        view.sheet(x, y, w, h, (252, 244, 222), angle=angle, pins=1)
        band = int(h * .33)
        art = print_art.burst((int(w - 20 * s), band), (.5, .6), (222, 206, 168), (236, 222, 190), 18)
        size, draw = int(band * .72), ImageDraw.Draw(art)
        faces = [self.data.get_character(c) if c else None for c in CASE_FACES[key]]
        spots = [(int(art.width * .10), int(band * .16)), (int(art.width * .90 - size * .8), int(band * .16))]
        if key == "supheli":
            spots = [(int(art.width / 2 - size * .4), int(band * .16))]
        for face, (px, py) in zip(faces, spots):
            if face:
                photo = images.character_pil(face, (int(size * .8), size)).convert("RGB")
                if key == "supheli":                 # Yüzü görünmez
                    photo = photo.convert("L").point(lambda v: 22 + v // 9).convert("RGB")
                art.paste(photo, (px, py))
                draw.rectangle((px, py, px + photo.width, py + photo.height), outline=PAPER, width=max(2, int(3 * s)))
        if len(spots) == 2:                          # Aradaki ip ve soru işareti
            (ax, ay), (cx, cy) = spots
            ax, cx, ay = ax + size * .8, cx, ay + size * .5
            draw.line((ax, ay, (ax + cx) / 2, ay + 8 * s, cx, ay), fill=print_art.rgb(STRING_RED), width=max(2, int(3 * s)), joint="curve")
        mark = print_art.lettering("?", int(band * .62), fill=YELLOW)
        art.paste(mark, (int(art.width / 2 - mark.width / 2), int(band / 2 - mark.height / 2)), mark)
        view.base.paste(art, (int(x + 10 * s), int(y + 14 * s)))
        ty = view.ink(x + 14 * s, y + band + 20 * s, name, 19, "harf", width=w - 24 * s)
        lines = max(1, min(3, int((y + h - 64 * s - ty) / (19 * s))))   # skor satırının üstünde kalsın
        ty = view.ink(x + 14 * s, ty + 1 * s, about, 12.5, color=C["muted"], width=w - 26 * s, lines=lines)
        score = f"{entry['solved']} çözüldü · {entry['stars']} yıldız" if entry["solved"] else "Henüz çözülmedi"
        if entry["best"]:
            score += f" · {format_duration(entry['best'])}"
        view.ink(x + 14 * s, y + h - 60 * s, score, 11.5, "kalin", color=C["red"], width=w - 26 * s)
        bw, _bh = view.label_button(x + 12 * s, y + h - 12 * s, "Oyna", lambda: self._new_case(case_type=key), "red", 14, "sw", "ustte")
        open_case = self._latest_open_case(key)
        if open_case:
            view.label_button(x + 14 * s + bw, y + h - 12 * s, "Devam et", lambda: self.select(open_case["id"]), "white", 12.5, "sw", "ustte")

    def _pile(self, view, x, y, w, h):
        """[VERİ YAPISI: STACK] Tamamlanan dosyalar üst üste yığılıdır; en son kapanan en üsttedir."""
        s = view.s
        view.picture(x, y, print_art.caption("TAMAMLANANLAR · STACK", int(13 * s), line=max(1, int(2 * s))), tags="ustte", name="yigin_adi")
        stack = self.data.history_list()
        bottom = y + h - (40 * s if stack else 0)
        if not stack:
            view.ink(x + 4 * s, y + 40 * s, "Yığın boş. Kapattığın her dosya buraya, yığının üstüne konur (PUSH).", 13, color=(250, 236, 204),
                     width=w - 8 * s, lines=4)
            return
        shown = stack[:min(6, int((bottom - y - 60 * s) / (31 * s)))]
        step, deep = 31 * s, 26 * s
        if len(stack) > len(shown):
            view.ink(x + w / 2, bottom - 18 * s, f"altında {len(stack) - len(shown)} dosya daha", 11.5, color=(250, 236, 204), anchor="c")
            bottom -= 22 * s
        for depth in reversed(range(len(shown))):    # alttan üste çizilir
            investigation = shown[depth]
            base = bottom - (len(shown) - 1 - depth) * step
            shift = ((depth * 37) % 5 - 2) * 3 * s
            x0, x1 = x + 8 * s + shift, x + w - 14 * s + shift
            tone = (255, 222, 92) if depth == 0 else MANILA[depth % 3]
            layer = Image.new("RGBA", (int(w + 30 * s), int(step + deep + 10 * s)), (0, 0, 0, 0))
            draw, ox, oy = ImageDraw.Draw(layer), x - 10 * s, base - step - deep
            side = [(x0 - ox, step + deep), (x0 - ox, deep + 2 * s), (x1 - ox, deep + 2 * s), (x1 - ox, step + deep)]
            lid = [(x0 - ox, deep + 2 * s), (x0 - ox + 16 * s, 2 * s), (x1 - ox - 16 * s, 2 * s), (x1 - ox, deep + 2 * s)]
            if depth == 0:
                draw.polygon(lid, fill=print_art.mix(tone, (255, 255, 255), .25) + (255,), outline=INK + (255,), width=max(1, int(2 * s)))
            draw.polygon(side, fill=tone + (255,), outline=INK + (255,), width=max(1, int(2 * s)))
            face = print_art.font("kalin", 12.5 * s)
            text = print_art.fit(f"{case_number(investigation)}  {investigation['title'].replace('→', '›')}", face.getlength, x1 - x0 - 18 * s)
            draw.text((x0 - ox + 9 * s, deep + 2 * s + (step - 2 * s) / 2), text, font=face, fill=INK + (255,), anchor="lm")
            view.base.paste(layer, (int(ox), int(oy)), layer)
            view.link((x0, base - step, x1, base), lambda i=investigation["id"]: self.select(i))
        view.label_button(x + w / 2, y + h, "En üsttekini geri aç", self._reopen_last, "yellow", 13, "s", "ustte")

    def _set_level(self, level):
        self.case_level = level
        self.list_view.redraw()

    def _schedule_list_refresh(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(180, lambda: (setattr(self, "first", 0), self._refresh_list()))

    def _set_filter(self, label):
        self.filter, self.first = label, 0
        self.list_view.redraw()

    def _turn(self, step):
        """Tekerlek: dosyaların sonraki / önceki sırası."""
        if self.current_id is None and 0 <= self.first + step < getattr(self, "pages", 1):
            self.first += step
            self._refresh_list()

    def _refresh_list(self):
        """Karton dosyaları dizer; yer kalırsa arkasından en çok bağlantısı olan karakterlerin boş dosyaları gelir."""
        self._search_job = None
        view = self.list_view
        if not view.w:
            return
        s, (x0, y0, x1, y1) = view.s, self.files_box
        view.delete("dosya")
        view.clear_spots("dosya")
        query = self.search_entry.get()
        found = self.data.list_investigations(FILTERS[self.filter], query)
        items = [("dosya", i) for i in found]
        if not query.strip() and self.filter != "Tamamlanan":
            # [VERİ YAPISI: GRAPH] ilişki ağında derecesi en yüksek karakterler: en çok ipucunu onlar verir
            items += [("hizli", (self.data.get_character(c), n)) for c, n in self.data.graph.most_connected(12) if self.data.get_character(c)]
        columns = max(2, round((x1 - x0) / (246 * s)))
        rows = max(1, int((y1 - y0) / (140 * s)))
        cw, ch = (x1 - x0) / columns, (y1 - y0) / rows
        self.pages = max(1, -(-len(items) // columns) - rows + 1)
        self.first = min(self.first, self.pages - 1)
        if not items:
            text = "Aramaya uyan dosya yok." if query.strip() else "Henüz tamamlanan dosya yok."
            view.picture((x0 + x1) / 2, (y0 + y1) / 2, print_art.caption(text, int(16 * s)), "c", "dosya", "bos")
        start = self.first * columns
        for index, (kind, item) in enumerate(items[start:start + rows * columns]):
            x, y = x0 + index % columns * cw, y0 + index // columns * ch
            size = (int(cw - 14 * s), int(ch - 12 * s))
            view.picture(x, y, self._folder_look(kind, item, size, start + index), tags="dosya", name=f"dosya{index}")
            command = (lambda i=item["id"]: self.select(i)) if kind == "dosya" else (lambda c=item[0]["id"]: self._quick_start(c))
            view.link((x, y, x + size[0], y + size[1]), command, "dosya")
        if self.pages > 1:
            view.picture(x1 - 14 * s, self.files_top + 6 * s, print_art.caption(f"Tekerlek: {self.first + 1} / {self.pages}", int(12 * s), line=max(1, int(2 * s))),
                         "ne", "dosya", "sayac")
        view.tag_raise("ustte")
        view.raise_back()

    def _folder_look(self, kind, item, size, index):
        """Dosyanın resmi: veriler değişmediği sürece bir kez çizilir (aramada ve süzgeçte hazır resim kullanılır)."""
        key = (kind, item["id"] if kind == "dosya" else item[0]["id"], size, index % 3)
        version, look = self.folders.get(key, (None, None))
        if version != self.data.version:
            if len(self.folders) > 90:
                self.folders.clear()
            look = self._folder(item, size, index) if kind == "dosya" else self._blank_folder(*item, size)
            look.shared = True                       # Tk karşılığı da saklansın (bkz. office.stock_photo)
            self.folders[key] = (self.data.version, look)
        return look

    def _folder(self, investigation, size, index):
        """Karton dosya: kulakçığında numarası, ataşla tutturulmuş fotoğrafı, beş adımın işaretleri."""
        s, (w, h), goal = self.list_view.s, size, investigation.get("goal")
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw, tone, lip = ImageDraw.Draw(img), MANILA[index % 3], 19 * s
        tab = min(w * .52, 108 * s)
        shape = [(0, h - 4 * s), (0, 3 * s), (4 * s, 0), (tab, 0), (tab + 10 * s, lip), (w - 5 * s, lip), (w - 5 * s, h - 4 * s)]
        draw.polygon([(x + 4 * s, y + 4 * s) for x, y in shape], fill=(20, 8, 2, 110))
        draw.polygon(shape, fill=tone + (255,))
        draw.line(shape + shape[:1], fill=INK + (255,), width=max(1, int(2 * s)), joint="curve")
        bold, body = print_art.font("kalin", 12 * s), print_art.font("govde", 12 * s)
        draw.text((10 * s, lip * .55), f"DOSYA {case_number(investigation)}", font=bold, fill=(110, 40, 20), anchor="lm")
        # Fotoğraf
        ph = int(h - lip - 24 * s)
        pw = int(min(ph * .76, w * .40))
        kind, ref_id = investigation.get("subject_kind"), investigation.get("subject_id")
        if kind == "character" and ref_id in self.data.characters:
            photo = images.character_pil(self.data.get_character(ref_id), (pw, ph)).convert("RGB")
        else:
            photo = art3d.paper((pw, ph), PAPER)
            icon = images.icon_pil("fingerprint" if goal else "calendar" if kind == "event" else "folder", int(pw * .55), STRING_RED)
            photo.paste(icon, (int((pw - icon.width) / 2), int((ph - icon.height) / 2)), icon)
        frame = Image.new("RGB", (pw + int(6 * s), ph + int(6 * s)), PAPER)
        frame.paste(photo, (int(3 * s), int(3 * s)))
        ImageDraw.Draw(frame).rectangle((0, 0, frame.width - 1, frame.height - 1), outline=INK)
        img.paste(frame, (int(9 * s), int(lip + 8 * s)))
        clip = art3d.paperclip(30 * s)
        img.paste(clip, (int(18 * s), int(lip - 3 * s)), clip)
        # Yazılar
        x, y, room = 22 * s + pw, lip + 9 * s, w - pw - 36 * s
        face = print_art.font("kalin", 15 * s)
        rows = print_art.wrap(investigation["title"].replace("→", "›"), face, room)
        for row in rows[:2]:
            draw.text((x, y), print_art.fit(row + ("…" if row is rows[1 if len(rows) > 1 else 0] and len(rows) > 2 else ""), face.getlength, room), font=face, fill=INK)
            y += 18 * s
        if goal:
            level = CASE_LEVELS.get(goal.get("level"), ("Vaka",))[0]
            meta = [f"{CASE_TYPES[self.data.case_type(goal)][0]} · {level}", f"{goal['stars']} yıldızla çözüldü" if goal.get("solved_at") else "Çözülmedi"]
        else:
            meta = [f"{len(investigation.get('evidence', []))} kanıt · {len(investigation.get('notes', []))} not"]
        for row in meta:
            draw.text((x, y + 2 * s), print_art.fit(row, body.getlength, room), font=body, fill=(92, 72, 40))
            y += 15 * s
        progress = self.data.investigation_progress(investigation)
        box, by = 11 * s, h - 22 * s
        for i, step in enumerate(progress["steps"]):
            bx = x + i * (box + 5 * s)
            draw.rectangle((bx, by, bx + box, by + box), fill=PAPER + (255,), outline=INK, width=max(1, int(1.5 * s)))
            if step["done"]:
                draw.line((bx + 2 * s, by + box * .5, bx + box * .42, by + box - 2 * s, bx + box + 2 * s, by - 2 * s), fill=print_art.rgb(STRING_RED), width=max(2, int(2.4 * s)), joint="curve")
        if investigation.get("status") == "tamamlandi":
            stamp = print_art.lettering("KAPANDI", int(19 * s), fill=print_art.rgb(STRING_RED), stroke=0, angle=-9)
            img.paste(stamp, (int(w - stamp.width - 12 * s), int(h - stamp.height - 12 * s)), stamp)
        return img

    def _blank_folder(self, character, degree, size):
        """Dosyası henüz açılmamış karakter: beyaz fiş."""
        s, (w, h) = self.list_view.s, size
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw, top = ImageDraw.Draw(img), 19 * s
        draw.rectangle((4 * s, top + 4 * s, w - 1, h - 1), fill=(20, 8, 2, 100))
        draw.rectangle((0, top, w - 5 * s, h - 5 * s), fill=PAPER + (255,), outline=INK, width=max(1, int(1.5 * s)))
        for y in range(int(top + 40 * s), int(h - 12 * s), max(6, int(15 * s))):
            draw.line((h * .72, y, w - 14 * s, y), fill=(222, 208, 176))
        ph = int(h - top - 22 * s)
        photo = images.character_pil(character, (int(min(ph * .76, w * .40)), ph)).convert("RGB")   # ada yer kalsın
        img.paste(photo, (int(9 * s), int(top + 8 * s)))
        x, room = 18 * s + photo.width + 4 * s, w - photo.width - 36 * s
        face, body = print_art.font("kalin", 15 * s), print_art.font("govde", 12 * s)
        draw.text((x, top + 10 * s), print_art.fit(character["name"], face.getlength, room), font=face, fill=INK)
        draw.text((x, top + 30 * s), print_art.fit(f"{degree} bağlantı", body.getlength, room), font=body, fill=(92, 72, 40))
        draw.text((x, h - 26 * s), print_art.fit("Dosyasını aç", face.getlength, room), font=print_art.font("harf", 14 * s), fill=print_art.RED)
        head = art3d.pin(int(6 * s))
        img.paste(head, (int((w - head.width) / 2), int(top - head.height * .4)), head)
        return img

    def _latest_open_case(self, case_type):
        """O türdeki en son güncellenen açık vaka (yoksa None)."""
        for investigation in self.data.list_investigations("acik"):
            if investigation.get("goal") and self.data.case_type(investigation["goal"]) == case_type:
                return investigation
        return None

    # =================================================================
    # SORUŞTURMA: pano + kapak + defter
    # =================================================================
    def _compose_case(self, view):
        """Sabit zemin: kapağın ve defterin kâğıtları. Üstlerindeki yazılar _render_case ile yenilenir."""
        s, w, h = view.s, view.w, view.h
        wide = min(440 * s, max(378 * s, w * .325))
        left, right = 34 * s, w - 40 * s - wide
        self.cover = (left, 52 * s, right - 20 * s, 168 * s)
        self.paper = (right, 54 * s, wide, h - 54 * s - 26 * s)
        view.sheet(self.cover[0], self.cover[1], self.cover[2] - left, self.cover[3] - self.cover[1], (252, 244, 222), pins=2)
        view.sheet(right + 6 * s, 60 * s, wide, self.paper[3], (236, 224, 192))          # alttaki yaprak
        view.sheet(*self.paper, PAPER, blur=5, strength=60)
        x0, y0, x1, y1 = (int(v) for v in (left - 4 * s, self.cover[3] + 8 * s, right - 14 * s, h - 26 * s))
        self.board.fit_in(view.base.crop((x0, y0, x1, y1)))
        view.window("pano", self.board, x0, y0, x1 - x0, y1 - y0)
        view.window("defter", self.sheet, right + 4 * s, 62 * s, wide - 8 * s, self.paper[3] - 14 * s)
        if self.current_id:
            self._render_case()

    def _render_case(self):
        """Kapak, pano ve defter: seçili dosyanın son hâli."""
        investigation = self.data.get_investigation(self.current_id) if self.current_id else None
        if investigation is None or not self.case_view.w:
            return
        self._load_conclusion()
        self._render_cover(investigation)
        self.board.load(investigation)
        self._render_sheet(investigation)

    # ---- Kapak
    def _render_cover(self, investigation):
        view, s = self.case_view, self.case_view.s
        x0, y0, x1, y1 = self.cover
        view.delete("kapak")
        view.clear_spots("kapak")
        locked, inv_id = investigation.get("status") == "tamamlandi", investigation["id"]
        kind, ref_id = investigation.get("subject_kind"), investigation.get("subject_id")
        x, size = x0 + 12 * s, (int(70 * s), int(92 * s))
        if kind == "character" and ref_id in self.data.characters:
            photo = images.character_pil(self.data.get_character(ref_id), size).convert("RGB")
        else:
            photo = art3d.paper(size, (236, 222, 184))
            icon = images.icon_pil("fingerprint" if investigation.get("goal") else "calendar" if kind == "event" else "folder", int(38 * s), STRING_RED)
            photo.paste(icon, (int((size[0] - icon.width) / 2), int((size[1] - icon.height) / 2)), icon)
        view.picture(x, y0 + 12 * s, photo, tags="kapak", name="kapak_foto")
        view.create_rectangle(x, y0 + 12 * s, x + size[0], y0 + 12 * s + size[1], outline="#17130F", width=max(1, int(2 * s)), tags="kapak")
        x += size[0] + 14 * s
        # İşlemler (sağ üst)
        bx, top = x1 - 10 * s, y0 + 10 * s
        actions = [("Sil", "white", lambda: self._delete(inv_id)), ("Rapor", "white", lambda: self._export_report(inv_id))]
        if not locked:
            actions += [("Düzenle", "white", lambda: self._edit(inv_id)), ("Dosyayı kapat", "yellow", lambda: self._complete(inv_id))]
        elif self.data.last_completed() is investigation:
            actions += [("Geri aç", "yellow", self._reopen_last)]
        for text, look, command in actions:
            bx -= view.label_button(bx, top, text, command, look, 12.5, "ne", "kapak", "kapak")[0] + 2 * s
        # Dosya no ve konu
        head = view.create_text(x, top + 13 * s, anchor="w", text=f"DOSYA {case_number(investigation)}", fill=C["red"],
                                font=(config.FONT_MONO, -int(14 * s), "bold"), tags="kapak")
        subject = self._subject_text(investigation)
        sx = view.bbox(head)[2] + 10 * s
        command = self._opener(kind, ref_id) if self.data.ref_exists(kind, ref_id) else None
        if bx - sx > 60 * s:
            subject_item = view.clipped(sx, top + 13 * s, subject, bx - sx - 8 * s, canvas_font(view, 12, "bold"), C["muted"], tags="kapak")
            if command:
                view.spot(view.bbox(subject_item), command,
                          lambda on: view.itemconfigure(subject_item, fill=C["red"] if on else C["muted"]), "kapak")
        # Başlık ve soru
        view.clipped(x, y0 + 52 * s, investigation["title"], x1 - x - 14 * s, canvas_font(view, 23, family="title"), C["text"], tags="kapak")
        question = investigation.get("question", "").strip()
        if locked:
            on_top = self.data.last_completed() is investigation
            question = "Dosya kapandı ve kilitlendi. " + ("Yığının ÜSTÜNDE: geri açılabilir." if on_top else "Önce yığında üstündekiler açılmalı (LIFO).")
        item = view.clipped(x, y0 + 74 * s, question or "Araştırma sorusu ekle: ne öğrenmek istiyorsun?", x1 - x - 14 * s,
                            canvas_font(view, 13.5), C["text"] if question else C["red"], tags="kapak")
        if not locked:
            view.spot(view.bbox(item), lambda: self._edit(inv_id, focus_question=True), None, "kapak")
        # Beş adım
        progress, px, py = self.data.investigation_progress(investigation), x, y0 + 98 * s
        for step in progress["steps"]:
            upcoming, box = progress["next"] is step, 12 * s
            view.create_rectangle(px, py - box / 2, px + box, py + box / 2, fill="#FFFFFF", outline="#17130F", width=max(1, int(1.5 * s)), tags="kapak")
            if step["done"]:
                view.create_line(px + 2 * s, py, px + box * .42, py + box * .32, px + box + 3 * s, py - box * .75, fill=STRING_RED,
                                 width=max(2, int(2.6 * s)), tags="kapak")
            item = view.create_text(px + box + 6 * s, py, anchor="w", text=step["label"], fill=C["red"] if upcoming and not locked else C["muted"],
                                    font=canvas_font(view, 12, "bold" if upcoming else "normal"), tags="kapak")
            right = view.bbox(item)[2]
            if not locked:
                view.spot((px, py - 11 * s, right, py + 11 * s), lambda k=step["key"]: self._go_step(k),
                          lambda on, i=item, c=view.itemcget(item, "fill"): view.itemconfigure(i, fill="#17130F" if on else c), "kapak")
            px = right + 14 * s
        # Defterin kulakçıkları
        counts = {"notes": len(investigation.get("notes", [])), "evidence": len(investigation.get("evidence", []))}
        labels = {f"{title} {counts[key]}" if counts.get(key) else title: key for key, title in TABS.items()}
        view.delete("kulak")
        view.clear_spots("kulak")
        view.tab_row(labels, next(n for n, k in labels.items() if k == self.tab), lambda n: self._set_tab(labels[n]),
                     self.paper[0] + 12 * s, self.paper[1] + 4 * s, 14, self.paper[2] - 20 * s, "kulak")
        view.raise_back()

    def _subject_text(self, investigation):
        kind = investigation.get("subject_kind", "")
        if not kind:
            return "Dedektif Oyunu" if investigation.get("goal") else "Genel araştırma"
        name = investigation.get("subject_name") or investigation.get("subject_id")
        missing = "" if self.data.ref_exists(kind, investigation.get("subject_id")) else "  (silinmiş)"
        return f"{config.SUBJECT_KINDS[kind]}: {name}{missing}"

    def _go_step(self, key):
        """İlerlemedeki bir adıma tıklanınca o işin yapıldığı yere götürür."""
        if key == "question":
            self._edit(self.current_id, focus_question=True)
        elif key == "evidence":
            self._set_tab("board")
        elif key == "notes":
            self._set_tab("notes", focus="note")
        elif key == "conclusion":
            self._set_tab("notes", focus="conclusion")
        elif key == "complete":
            self._complete(self.current_id)

    def _set_tab(self, key, focus=None):
        """Defterin yaprağını çevirir. focus: "note" / "conclusion" verilirse o yazı kutusuna imleç konur."""
        self._flush_autosave()
        if key != self.tab:
            self.sheet.yview_moveto(0)
        self.tab = key
        investigation = self.data.get_investigation(self.current_id) if self.current_id else None
        if investigation is None or not self.case_view.w:
            return
        self._render_cover(investigation)
        self._render_sheet(investigation)
        box = {"note": self.note_box, "conclusion": self.conclusion_box}.get(focus)
        if box is not None:
            self.sheet.show(focus)
            self.after(60, lambda: box.winfo_exists() and box.focus_set())

    # ---- Defter
    def _render_sheet(self, investigation):
        sheet, locked = self.sheet, investigation.get("status") == "tamamlandi"
        sheet.begin(int(self.paper[2] - 8 * self.case_view.s))
        {"board": self._write_suspects, "notes": self._write_notes, "evidence": self._write_evidence}[self.tab](sheet, investigation, locked)
        sheet.end()

    # ---- Yaprak 1: vaka kartı, arama, şüpheliler, analiz
    def _write_suspects(self, sheet, investigation, locked):
        if investigation.get("goal"):
            self._write_goal(sheet, investigation, locked)
        if not locked:
            self._write_search(sheet, investigation)
        kind = investigation.get("subject_kind")
        if not kind:
            sheet.heading("Şüpheliler")
            sheet.text("Gizli Şüpheli vakasında hazır liste yok: ipuçlarını oku, aklındaki karakteri yukarıda ara ve panoya iğneleyerek suçla."
                       if investigation.get("goal") else "Genel dosyalarda kendiliğinden ipucu çıkmaz. Kanıtları yukarıdaki aramayla ekle.", color=C["muted"])
        elif not self.data.ref_exists(kind, investigation.get("subject_id")):
            sheet.heading("Şüpheliler")
            sheet.text("Bu dosyanın konusu silinmiş; ipuçları gösterilemiyor.", color=C["muted"])
        else:
            context = self.data.investigation_context(investigation)    # [VERİ YAPISI: GRAPH] neighbors() ile hesaplanır
            self._write_people(sheet, investigation, context["characters"], locked)
            for title, ev_kind, items in (
                    ("Kaynak çizgi romanlar", "comic", [(c["id"], self.data.comic_display_title(c), str(c.get("year") or "")) for c in context["comics"]]),
                    ("İlgili olaylar", "event", [(e["id"], e["title"], self.data.event_period(e)) for e in context["events"]])):
                if items:
                    sheet.heading(title)
                    sheet.rows([self._entry(investigation, ev_kind, ref_id, name, sub, locked) for ref_id, name, sub in items], height=38)
        self._write_analysis(sheet, investigation, locked)

    def _entry(self, investigation, kind, ref_id, name, sub, locked, color=None, tone=None):
        """Defterdeki bir satır: tıklayınca panoya iğnelenir / panodan çıkar; işaret kalemiyle boyalıysa panodadır."""
        pinned = self.data.is_evidence(investigation, kind, ref_id)
        return {"title": name, "sub": "panoda" if pinned else sub, "marked": pinned, "color": color, "tone": C["red"] if pinned else tone,
                "character": self.data.get_character(ref_id) if kind == "character" else None, "icon": KIND_ICONS[kind],
                "command": None if locked else lambda: self._toggle_evidence(kind, ref_id)}

    def _write_people(self, sheet, investigation, clues, locked):
        """Graph komşuları; üstte role göre süzgeç (şüpheli, müttefik…) ve "Görünenleri iğnele"."""
        sheet.heading("Şüpheliler", "Graph komşuları · tıkla, iğnele")
        if not clues:
            sheet.text("İlişki ağında bağlantılı karakter yok.", color=C["muted"])
            return

        def role_of(clue):
            return ROLES.get(clue.get("type") or "", ROLES[""])
        counts = {}
        for clue in clues:
            counts[role_of(clue)[0]] = counts.get(role_of(clue)[0], 0) + 1
        if self.role_filter != ALL_ROLES and self.role_filter not in counts:
            self.role_filter = ALL_ROLES
        if len(counts) > 1:
            names = [ALL_ROLES] + [role for role, _color in ROLES.values() if role in counts]
            sheet.words([(f"{n} {counts.get(n, len(clues))}", n, n == self.role_filter) for n in names], self._set_role_filter, 11.5)
        visible = [clue for clue in clues if self.role_filter in (ALL_ROLES, role_of(clue)[0]) and self.data.get_character(clue["id"])]
        goal = investigation.get("goal")
        guessing = bool(goal) and self.data.case_type(goal) != "zincir"   # Tahmin oyunlarında toplu iğneleme yok
        waiting = [("character", c["id"]) for c in visible if not self.data.is_evidence(investigation, "character", c["id"])]
        if not locked and not guessing and len(waiting) > 1:
            sheet.buttons([(f"Görünen {len(waiting)} kişiyi iğnele", "white", lambda: self._pin_many(waiting))], 12)
        sheet.rows([self._entry(investigation, "character", clue["id"], self.data.character_name(clue["id"]),
                                clue["label"], locked, role_of(clue)[1], role_of(clue)[1]) for clue in visible], columns=2)

    def _set_role_filter(self, role):
        self.role_filter = role
        self._render_sheet(self.data.get_investigation(self.current_id))

    def _write_goal(self, sheet, investigation, locked):
        """VAKA KARTI: türü, kişileri, ipucu düğmesi, alınan ipuçları, puan ve durum."""
        status = self.data.goal_status(investigation)
        if not status or status["broken"]:
            sheet.text("Vakanın başlangıç ya da hedef karakteri silinmiş; hedef gösterilemiyor.", color=C["red"])
            return
        kind = status["type"]
        detail = {"zincir": f"en kısa yol {status.get('optimal', 0)} adım", "olay": "olay ya da çizgi roman bul", "ortak": "ortak karakteri bul",
                  "supheli": f"{len(status.get('clues', []))} ipucu açık"}[kind]
        sheet.heading(status["type_label"], f"{status['level_label']} · {detail}", top=0)
        if kind != "supheli":
            join = " → " if kind == "zincir" else " & "
            sheet.text(status["start_name"] + join + status["target_name"], 16, "bold", gap=3)
        text, color, weight = self._goal_status_text(status, locked)
        sheet.text(text, 13, weight, color, gap=7)
        if not status["solved"] and not locked:
            left = status.get("clues_left", 0)
            items = [] if kind == "supheli" and not left else [(f"Yeni ipucu ({left} kaldı)" if kind == "supheli" else "İpucu al", "blue", self._hint)]
            if status["hint"]:
                hint = status["hint"]
                items.append((f"İğnele: {truncate(hint['name'], 22)}", "red", lambda: self._toggle_evidence(hint["kind"], hint["id"])))
            sheet.buttons(items)
        elif status["solved"] and not locked:
            sheet.buttons([("Kapat ve sıradaki vaka", "yellow", lambda: self._complete_and_next(investigation["id"])),
                           ("Vakayı kapat", "white", lambda: self._complete(investigation["id"])),
                           ("Sonucu gör", "white", lambda: self._set_tab("notes", focus="conclusion"))], 12.5)
        # Gizli Şüpheli: kuyruktan sırayla çıkan ipuçları. Diğerlerinde alınan son ipuçları.
        clues = status.get("clues", []) if kind == "supheli" else status["hint_log"][-2:]
        for number, clue in enumerate(clues, start=1):
            sheet.text(f"{number}.  {clue}" if kind == "supheli" else f"İpucu: {clue}", 15, family="balloon", color="#0F4C9C", gap=2)
        score = [f"{status['hints']} ipucu"] if status["hints"] else []
        score += [f"{status['wrong']} yanlış"] if status["wrong"] else []
        score += [f"süre {format_duration(status['seconds'])}"] if status["solved"] and status["seconds"] else []
        if score:
            sheet.space(3)
            sheet.text("  ·  ".join(score), 11.5, "bold", C["faint"])

    @staticmethod
    def _goal_status_text(status, locked):
        """Vaka kartının yazısı: çözüldüyse sonuç, değilse ne yapılacağı. Dönüş: (yazı, renk, kalınlık)."""
        kind = status["type"]
        stars = "★" * status["stars"] + "☆" * (3 - status["stars"])
        more = f" Toplam {status['answer_count']} doğru cevap vardı." if status.get("answer_count", 0) > 1 else ""
        if status["solved"]:
            if kind == "zincir":
                steps = len(status["chain"]) - 1
                verdict = "En kısa yolu buldun!" if steps == status["optimal"] else f"En kısa yol {status['optimal']} adımdı."
                text = f"ÇÖZÜLDÜ  {stars}\n{steps} adımlık zincir: " + " › ".join(status["chain"]) + f". {verdict}"
            elif kind == "olay":
                text = f"ÇÖZÜLDÜ  {stars}\n{status['start_name']} ile {status['target_name']}, {status['found']} içinde birlikte yer aldı.{more}"
            elif kind == "ortak":
                text = f"ÇÖZÜLDÜ  {stars}\n{status['found']}, hem {status['start_name']} hem {status['target_name']} ile bağlantılı.{more}"
            else:
                text = f"ÇÖZÜLDÜ  {stars}\nGizli şüpheli: {status['target_name']}. {status['wrong']} yanlış suçlama."
            return text + ("" if locked else " Sonuç taslağı kendiliğinden yazıldı."), C["green"], "bold"
        if kind == "zincir":
            text = (f"Aradaki halkaları iğnele: karakter, olay ya da çizgi roman olabilir. {status['start_name']} tarafına bağlı kanıt: "
                    f"{status['start_side']}, {status['target_name']} tarafına: {status['target_side']}. İpucusuz ve fazladan kart iğnelemeden çözersen ★★★")
        elif kind == "olay":
            text = (f"İkisinin birlikte yer aldığı olayı ya da çizgi romanı iğnele. Aşağıdaki listeler {status['start_name']} kaydından gelir. "
                    "İpucusuz ve yanlışsız çözersen ★★★")
        elif kind == "ortak":
            text = f"İkisiyle de bağlantılı karakteri iğnele. Aşağıda {status['start_name']} kişisinin bağlantıları var. İpucusuz ve yanlışsız çözersen ★★★"
        else:
            text = "İpuçlarını oku, şüpheliyi aramayla bul ve panoya iğneleyerek suçla. En fazla 1 yeni ipucu ya da yanlışla çözersen ★★★"
        return text, C["text"], "normal"

    # ---- Arayıp iğneleme (karakter / çizgi roman / olay)
    def _write_search(self, sheet, investigation):
        """Yazdıkça eşleşen kayıtlar altta satır olarak çıkar; tıklayınca (veya Enter ile ilki) panoya iğnelenir."""
        sheet.heading("Ara ve iğnele", top=12 if investigation.get("goal") else 0)
        sheet.words([(label, key, key == self.evidence_kind) for label, key in EVIDENCE_KINDS.items()], self._set_evidence_kind)
        sheet.widget("ara", self.search_frame, 32)
        typed, self._result_refs = normalize_text(self.evidence_search.get()), []
        if not typed:
            return
        kind = self.evidence_kind
        matches = [(name, ref) for name, ref in self._evidence_options(kind).items() if typed in normalize_text(name)]
        matches.sort(key=lambda m: (not normalize_text(m[0]).startswith(typed), m[0]))
        self._result_refs = [(kind, ref) for _name, ref in matches[:8] if not self.data.is_evidence(investigation, kind, ref)]
        sheet.rows([self._entry(investigation, kind, ref, name, KIND_LABELS[kind], False) for name, ref in matches[:8]],
                   columns=2 if kind == "character" else 1, height=38)
        if not matches:
            sheet.text("Eşleşen kayıt yok.", color=C["muted"])

    def _set_evidence_kind(self, kind):
        self.evidence_kind = kind
        self._refresh_evidence_results()

    def _schedule_evidence_results(self, event=None):
        if event is not None and event.keysym == "Return":
            return
        if self._evidence_job:
            self.after_cancel(self._evidence_job)
        self._evidence_job = self.after(150, self._refresh_evidence_results)

    def _evidence_options(self, kind):
        """{görünen ad: id} — aranabilecek kayıtlar."""
        if kind == "character":
            return {c["name"]: c["id"] for c in self.data.characters.all()}
        if kind == "comic":
            return {self.data.comic_display_title(c): c["id"] for c in self.data.search_comics()}
        return {e["title"]: e["id"] for e in self.data.search_events()}

    def _refresh_evidence_results(self):
        self._evidence_job = None
        investigation = self.data.get_investigation(self.current_id) if self.current_id else None
        if investigation is not None and self.tab == "board" and self.case_view.w:
            self._render_sheet(investigation)

    def _pin_first_result(self):
        if self._evidence_job:                  # Yazım bitmeden Enter'a basıldıysa önce sonuçları güncelle
            self.after_cancel(self._evidence_job)
            self._refresh_evidence_results()
        if not self._result_refs:
            self.app.toast("Eklenecek yeni bir sonuç yok")
            return
        self._toggle_evidence(*self._result_refs[0])

    # ---- Dedektif analizi (Graph: ortak komşular)
    def _write_analysis(self, sheet, investigation, locked):
        insights = self.data.investigation_insights(investigation)      # [VERİ YAPISI: GRAPH] ortak komşular + BFS
        sheet.heading("Dedektif analizi", "Graph: ortak komşular")
        if insights["roles"]:
            counts = sorted(insights["roles"].items(), key=lambda pair: -pair[1])
            sheet.text("Konunun bağlantıları: " + ", ".join(f"{n} {config.relation_label(t).lower()}" for t, n in counts), color=C["muted"])
        if insights.get("hidden"):
            sheet.text("Vaka çözülene kadar ortak komşu analizi kapalı (cevabı ele verirdi). Takılırsan 'İpucu al'.", color=C["muted"])
        elif insights["board_count"] < 2:
            sheet.text("Gözden kaçan bağlantıları görmek için panoya en az bir karakter daha iğnele.", color=C["muted"])
        elif not insights["leads"]:
            sheet.text("Panodaki karakterleri birbirine bağlayan yeni biri bulunamadı.", color=C["muted"])
        sheet.rows([{"title": lead["name"], "sub": f"panodaki {len(lead['links'])} kişiye bağlı: {', '.join(lead['links'])}", "tone": C["red"],
                     "character": self.data.get_character(lead["id"]), "right": [("chevron_right", self._opener("character", lead["id"]))],
                     "command": None if locked else lambda r=lead["id"]: self._toggle_evidence("character", r)} for lead in insights["leads"]])
        if insights["unconnected"]:
            sheet.text(f"Konuya ilişki ağında bağlanamayan kanıt: {', '.join(insights['unconnected'])}", 12.5, "bold", C["red"])

    # ---- Yaprak 2: notlar ve sonuç
    def _write_notes(self, sheet, investigation, locked):
        notes = investigation.get("notes", [])
        editing = next((n for n in notes if n.get("id") == self.editing_note), None) if not locked else None
        if editing is None:
            self.editing_note = None
        if not locked:
            sheet.heading("Notu düzenle" if editing else "Yeni not", "Ctrl+Enter ekler", top=0)
            sheet.widget("note", self.note_box, 76)
            sheet.buttons([("Notu güncelle", "red", self._add_note), ("Vazgeç", "white", self._cancel_note_edit)] if editing else
                          [("Not ekle", "red", self._add_note)])
        sheet.heading("Sonuç", "" if locked else "yazdıkça kaydedilir", top=6 if not locked else 0)
        if locked:
            sheet.text(investigation.get("conclusion") or "—", 14.5, family="balloon")
        else:
            sheet.widget("conclusion", self.conclusion_box, 128, gap=3)
            self._autosave_item = sheet.text(" ", 11.5, color=C["faint"], gap=3)
            sheet.buttons([("Kaydet ve dosyayı kapat", "yellow", lambda: self._complete(investigation["id"]))])
        sheet.heading("Notlar", f"{len(notes)} not")
        if not notes:
            sheet.text("Henüz not yok. İlk gözlemini yaz.", color=C["muted"])
        for note in reversed(notes):                                  # En yeni not en üstte
            self._write_note(sheet, note, locked, note is editing)

    def _write_note(self, sheet, note, locked, editing):
        """Sarı yapışkan not: el yazısı, sağ üstte kalem ve çöp."""
        s, x, y = sheet.s, sheet.pad, sheet.y
        sheet.y += 25 * s
        sheet.text(note.get("text", ""), 14.5, family="balloon", indent=12, gap=10)
        back = sheet.create_rectangle(x, y, x + sheet.room, sheet.y, fill="#FFE9A8", outline=C["red"] if editing else "#D9B95C", width=max(1, int((3 if editing else 1) * s)))
        sheet.tag_lower(back)
        sheet.create_text(x + 12 * s, y + 13 * s, anchor="w", text=note.get("created_at", ""), fill="#7A5C14", font=(config.FONT_MONO, -int(11 * s)))
        if not locked:
            for i, (icon, command) in enumerate((("delete", self._delete_note), ("edit", self._edit_note))):
                cx = x + sheet.room - (16 + i * 26) * s
                photos = [sheet._icon(icon, int(13 * s), "#7A5C14"), sheet._icon(icon, int(13 * s), C["red"])]
                item = sheet.create_image(cx, y + 13 * s, image=photos[0])
                sheet.spot((cx - 12 * s, y, cx + 12 * s, y + 26 * s), lambda c=command, n=note["id"]: c(n),
                           lambda on, k=item, p=photos: sheet.itemconfigure(k, image=p[1 if on else 0]))
        sheet.y += 9 * s

    # ---- Yaprak 3: kanıtlar ve kronoloji
    def _write_evidence(self, sheet, investigation, locked):
        sheet.heading("Kanıtlar", "konuya en kısa yol: BFS" if investigation.get("subject_kind") == "character" else "", top=0)
        items, entries = self.data.evidence_items(investigation), []      # [VERİ YAPISI: GRAPH] BFS yolları burada hesaplanır
        if not items:
            sheet.text("Panoda kanıt yok. 'Şüpheliler' yaprağındaki birine tıkla ya da adını arayıp ekle.", color=C["muted"])
        for item in items:
            if item.get("verdict") == "dogru":
                detail, color = "DOĞRU CEVAP: vakayı çözdü", C["green"]
            elif item.get("verdict") == "yanlis":
                detail, color = "YANLIŞ TAHMİN: cevap bu değil", C["red"]
            elif item.get("target") and item["path"] is None:
                detail, color = "Vakanın kişisi", C["red"]
            elif item["path"] is None:
                detail, color = KIND_LABELS[item["kind"]], C["muted"]
            elif item["path"]:
                detail, color = f"{len(item['path']) - 1} adım: " + " › ".join(item["path"]), C["muted"]
            else:
                detail, color = "İlişki ağında bağlantısı bulunamadı", C["red"]
            # Vakanın kişisi ve çözülmüş vakanın cevabı panodan kaldırılamaz
            removable = not locked and not item.get("target") and item.get("verdict") != "dogru"
            entries.append({"title": item["name"], "sub": detail, "tone": color, "icon": KIND_ICONS.get(item["kind"], "info"),
                            "character": self.data.get_character(item["id"]) if item["kind"] == "character" else None,
                            "command": self._opener(item["kind"], item["id"]),
                            "right": [("close", lambda k=item["kind"], r=item["id"]: self._toggle_evidence(k, r))] if removable else []})
        sheet.rows(entries)
        # Evren içi zaman çizelgesi
        story = []
        for item in items:
            if item["kind"] == "event":
                event = self.data.get_event(item["id"])
                story.append((str(event.get("year") or "?"), event["title"], self._opener("event", item["id"])))
            elif item["kind"] == "comic":
                comic = self.data.get_comic(item["id"])
                story.append((str(comic.get("year") or "?"), self.data.comic_display_title(comic), self._opener("comic", item["id"])))
        if investigation.get("subject_kind") == "event" and self.data.ref_exists("event", investigation["subject_id"]):
            event = self.data.get_event(investigation["subject_id"])
            story.append((str(event.get("year") or "?"), f"{event['title']} (konu)", self._opener("event", event["id"])))
        if story:
            sheet.heading("Evren içi zaman çizelgesi")
            self._write_line(sheet, [(when, title, STRING_RED, command) for when, title, command in sorted(story, key=lambda e: e[0])])
        log = [(investigation.get("created_at", ""), "Dosya açıldı", C["blue"])]
        log += [(n.get("created_at", ""), truncate(n.get("text", ""), 70), C["muted"]) for n in investigation.get("notes", [])]
        if investigation.get("completed_at"):
            log.append((investigation["completed_at"], "Dosya kapatıldı", C["green"]))
        sheet.heading("Soruşturma günlüğü")
        self._write_line(sheet, [(date[5:16] if len(date) >= 16 else date, text, color, None) for date, text, color in sorted(log, key=lambda e: e[0])[-8:]])

    @staticmethod
    def _write_line(sheet, entries):
        """Dikey zaman çizgisi: solda tarih, çizgide nokta, sağda olay."""
        s, rail = sheet.s, sheet.pad + 92 * sheet.s
        start = sheet.y + 9 * s
        for when, title, color, command in entries:
            y = sheet.y + 9 * s
            sheet.create_text(rail - 14 * s, y, anchor="e", text=when, fill=C["muted"], font=(config.FONT_MONO, -int(12 * s), "bold"))
            sheet.create_oval(rail - 5 * s, y - 5 * s, rail + 5 * s, y + 5 * s, fill=color, outline="#17130F", tags="nokta")
            sheet.text(title, 13, "bold", indent=106, gap=9, command=command)
            last = y
        sheet.tag_lower(sheet.create_line(rail, start, rail, last, fill="#17130F", width=max(1, int(2 * s))))
        sheet.space(4)

    # =================================================================
    # KANIT DEĞİŞİNCE
    # =================================================================
    def _case_solved(self):
        """Seçili dosya çözülmüş bir vaka mı?"""
        investigation = self.data.get_investigation(self.current_id) if self.current_id else None
        return bool(investigation and investigation.get("goal") and investigation["goal"].get("solved_at"))

    def _reset_layout(self):
        """Sürüklenen kartları otomatik yerlerine döndürür."""
        self.board_positions.pop(self.current_id, None)
        self.board.load(self.data.get_investigation(self.current_id))

    # =================================================================
    # İŞLEMLER
    # =================================================================
    def _opener(self, kind, ref_id):
        """Kayda tıklanınca ilgili sayfada açan fonksiyon."""
        if kind == "character":
            return lambda: self.app.show_page("comicverse", character_id=ref_id)
        if kind == "comic":
            return lambda: self.app.show_page("library", comic_id=ref_id)
        if kind == "event":
            return lambda: self.app.show_page("events", event_id=ref_id)
        return None

    def _run(self, operation, success=None):
        """Veri işlemini çalıştırır; hata olursa anlaşılır mesaj gösterir. Başarılıysa True."""
        try:
            result = operation()
        except (ValueError, PermissionError) as error:
            messagebox.showerror("İşlem yapılamadı", str(error), parent=self.app)
            return False
        self._last_result = result
        if success:
            self.app.toast(success if isinstance(success, str) else success(result), "success")
        return True

    def _new_investigation(self):
        InvestigationFormDialog(self.app, None, lambda inv: (self.app.toast("Araştırma dosyası açıldı", "success"),
                                                             self.select(inv["id"])))

    def _edit(self, inv_id, focus_question=False):
        self._flush_autosave()
        InvestigationFormDialog(self.app, self.data.get_investigation(inv_id),
                                lambda inv: (self.app.toast("Dosya güncellendi", "success"), self.refresh_current()),
                                focus_question=focus_question)

    def _quick_start(self, char_id):
        """Hızlı başlat: karakterin açık dosyasını açar, yoksa yeni dosya oluşturur."""
        investigation, created = self.data.open_or_create_investigation("character", char_id)
        self.app.toast("Yeni dosya açıldı" if created else "Açık dosyası bulundu", "success")
        self.app.refresh_footer()
        self.select(investigation["id"])

    def _investigate_next(self):
        # [VERİ YAPISI: QUEUE] DEQUEUE: sıradaki (ilk eklenen) karakter/olay çıkarılır
        investigation, created, item = self.data.investigate_next_in_queue()
        if investigation is None:
            self.app.toast("Araştırma sırası boş")
            self.refresh_current()
            return
        name = self.data.ref_name(item["kind"], item["id"])
        self.app.toast(f"Sıradan çekildi: {name} — " + ("yeni dosya açıldı" if created else "açık dosyasına eklendi"),
                       "success")
        self.app.refresh_footer()
        self.select(investigation["id"])

    def _toggle_evidence(self, kind, ref_id):
        solved_before, wrong_before = self._case_solved(), self._case_wrong()
        if self._run(lambda: self.data.toggle_evidence(self.current_id, kind, ref_id)):
            if not self._announce_solved(solved_before) and not self._announce_wrong(wrong_before, kind, ref_id):
                self.app.toast("Panoya iğnelendi" if self._last_result else "Panodan kaldırıldı", "success")
            self.refresh_current()

    def _pin_many(self, refs):
        solved_before = self._case_solved()
        if self._run(lambda: self.data.pin_evidence(self.current_id, refs)):
            added = self._last_result
            if not self._announce_solved(solved_before):
                self.app.toast(f"{added} kayıt panoya iğnelendi" if added else "Hepsi zaten panoda", "success")
            self.refresh_current()

    def _case_wrong(self):
        """Seçili vakadaki yanlış tahmin sayısı (vaka değilse 0)."""
        investigation = self.data.get_investigation(self.current_id) if self.current_id else None
        return (investigation or {}).get("goal", {}).get("wrong", 0) if investigation else 0

    def _announce_wrong(self, wrong_before, kind, ref_id):
        """Tahmin oyunlarında yanlış iğneleme yapıldıysa uyarır. Dönüş: gösterildiyse True."""
        if self._case_wrong() <= wrong_before:
            return False
        name = self.data.ref_name(kind, ref_id)
        investigation = self.data.get_investigation(self.current_id)
        accuse = self.data.case_type(investigation["goal"]) == "supheli"
        self.app.toast(f"{'Yanlış suçlama' if accuse else 'Yanlış tahmin'}: {truncate(name, 30)}  ·  "
                       "puanın düştü, tekrar dene", "error")
        return True

    def _announce_solved(self, solved_before):
        """Vaka bu işlemle çözüldüyse kutlama mesajı gösterir. Dönüş: gösterildiyse True."""
        if solved_before or not self._case_solved():
            return False
        status = self.data.goal_status(self.data.get_investigation(self.current_id))
        stars = "★" * status["stars"] + "☆" * (3 - status["stars"])
        if status["type"] == "zincir":
            detail = f"{len(status['chain']) - 1} adımlık zincir kuruldu"
        elif status["type"] == "supheli":
            detail = f"gizli şüpheli: {status['target_name']}"
        else:
            detail = f"cevap: {truncate(status['found'], 30)}"
        if status["seconds"]:
            detail += f"  ·  {format_duration(status['seconds'])}"
        self.app.toast(f"Vaka çözüldü! {stars}  ·  {detail}", "success")
        return True

    def _new_case(self, level=None, case_type="zincir"):
        """Seçili zorlukta yeni bir vaka açar. case_type: CASE_TYPES anahtarı ya da "rastgele"."""
        if case_type == "rastgele":
            case_type = random.choice(list(CASE_TYPES))
        if self._run(lambda: self.data.create_case(case_type, level or self.case_level)):
            investigation = self._last_result
            self.app.toast(f"Yeni vaka · {CASE_TYPES[case_type][0]}: {truncate(investigation['title'], 50)}",
                           "success")
            self.app.refresh_footer()
            self.select(investigation["id"])

    def _complete_and_next(self, inv_id):
        """Çözülen vakayı kapatır (Stack → PUSH) ve aynı türde, aynı zorlukta yeni bir vaka açar."""
        goal = (self.data.get_investigation(inv_id) or {}).get("goal") or {}
        case_type, level = self.data.case_type(goal), goal.get("level") or self.case_level
        if self._complete(inv_id, quiet=True):
            self._new_case(level=level if level in CASE_LEVELS else None, case_type=case_type)

    def _hint(self):
        """Vaka türüne göre ipucu: zincirde eksik halka (çok kaynaklı BFS), olay/ortakta önce
        dönem/evren sonra cevap, gizli şüphelide ipucu KUYRUĞUNDAN sıradaki ipucu."""
        if self._run(lambda: self.data.case_hint(self.current_id)):
            hint = self._last_result
            self.app.toast(f"İpucu: {truncate(hint['text'], 90)}", "success")
            self.refresh_current()

    def _add_note(self):
        text = self.note_box.get("1.0", "end")
        if self.editing_note:
            note_id = self.editing_note
            ok = self._run(lambda: self.data.update_note(self.current_id, note_id, text), "Not güncellendi")
        else:
            ok = self._run(lambda: self.data.add_note(self.current_id, text), "Not eklendi")
        if ok:
            self.editing_note = None
            self.note_box.delete("1.0", "end")
            self.refresh_current()

    def _edit_note(self, note_id):
        """Notu yazı kutusuna yükler; "Notu güncelle" ile kaydedilir."""
        investigation = self.data.get_investigation(self.current_id)
        note = next((n for n in investigation.get("notes", []) if n.get("id") == note_id), None)
        if note is None:
            return
        self.editing_note = note_id
        self.note_box.delete("1.0", "end")
        self.note_box.insert("1.0", note.get("text", ""))
        self._set_tab("notes", focus="note")

    def _cancel_note_edit(self):
        self.editing_note = None
        self.note_box.delete("1.0", "end")
        self.refresh_current()

    def _delete_note(self, note_id):
        if not messagebox.askyesno("Notu sil", "Bu not silinsin mi?", parent=self.app):
            return
        if self._run(lambda: self.data.delete_note(self.current_id, note_id), "Not silindi"):
            if self.editing_note == note_id:
                self.editing_note = None
                self.note_box.delete("1.0", "end")
            self.refresh_current()

    # ---- Sonucun otomatik kaydı -------------------------------------------------
    def _conclusion_text(self):
        return self.conclusion_box.get("1.0", "end").strip()

    def _load_conclusion(self, force=False):
        """Kayıtlı sonucu kutuya yazar; kullanıcının kaydedilmemiş yazısının üstüne yazmaz."""
        investigation = self.data.get_investigation(self.current_id) or {}
        stored = investigation.get("conclusion", "").strip()
        if force or (self._conclusion_text() == self._saved_text and stored != self._saved_text):
            self.conclusion_box.delete("1.0", "end")
            self.conclusion_box.insert("1.0", stored)
            self._saved_text = stored

    def _autosave_note(self, text, color):
        """Sonuç kutusunun altındaki küçük yazı."""
        if self.tab == "notes" and getattr(self, "_autosave_item", None):
            try:
                self.sheet.itemconfigure(self._autosave_item, text=text, fill=color)
            except tk.TclError:
                pass

    def _schedule_autosave(self, _event=None):
        if self._autosave_job:
            self.after_cancel(self._autosave_job)
        self._autosave_inv = self.current_id
        self._autosave_job = self.after(900, lambda: self._autosave(self._autosave_inv))
        self._autosave_note("Yazılıyor…", C["faint"])

    def _flush_autosave(self):
        """Bekleyen otomatik kaydı hemen yapar (yaprak / dosya değişmeden önce)."""
        if self._autosave_job:
            self.after_cancel(self._autosave_job)
            self._autosave(self._autosave_inv)

    def _autosave(self, inv_id):
        self._autosave_job = None
        investigation, text = self.data.get_investigation(inv_id), self._conclusion_text()
        if investigation is None or inv_id != self.current_id or investigation.get("status") != "acik":
            return
        if text == investigation.get("conclusion", "").strip():
            self._autosave_note("", C["faint"])
            return
        try:
            self.data.set_conclusion(inv_id, text)
        except (ValueError, PermissionError) as error:
            self._autosave_note(str(error), C["red"])
            return
        self._saved_text = text
        self._autosave_note(f"Kendiliğinden kaydedildi · {investigation.get('updated_at', '')[11:16]}", C["green"])
        if self.case_view.w:
            self._render_cover(investigation)              # "Sonucu yaz" adımı işaretlensin

    def _save_conclusion(self):
        """Kutudaki sonucu kaydeder (değişmediyse dokunmaz). Dönüş: sorun yoksa True."""
        if self._autosave_job:
            self.after_cancel(self._autosave_job)
            self._autosave_job = None
        text = self._conclusion_text()
        investigation = self.data.get_investigation(self.current_id)
        if investigation is None or investigation.get("status") != "acik" or text == investigation.get("conclusion", "").strip():
            return True
        if self._run(lambda: self.data.set_conclusion(self.current_id, text)):
            self._saved_text = text
            return True
        return False

    def _complete(self, inv_id, quiet=False):
        """Dosyayı kapatır. quiet=True: başarıda dosyayı seçmez (ör. 'Kapat ve Sıradaki Vaka').
        Dönüş: kapatıldıysa True."""
        # Yazılmış ama kaydedilmemiş sonuç varsa önce onu kaydet
        if inv_id == self.current_id and not self._save_conclusion():
            return False
        investigation = self.data.get_investigation(inv_id)
        goal = investigation.get("goal") if investigation is not None else None
        if goal and not goal.get("solved_at"):
            # Vaka çözülmeden kapatılamaz → kullanıcıyı panoya götür
            self.app.toast("Vakayı kapatmadan önce çözün: cevabı (ya da zinciri) panoya iğneleyin")
            self._set_tab("board")
            return False
        if investigation is not None and not investigation.get("conclusion", "").strip():
            # Sonuç yazılmamış: kullanıcıyı doğrudan sonuç kutusuna götür
            self.app.toast("Dosyayı kapatmadan önce sonucu yazın")
            self._set_tab("notes", focus="conclusion")
            return False
        # [VERİ YAPISI: STACK] PUSH: tamamlanan dosya yığının üstüne konur
        if self._run(lambda: self.data.complete_investigation(inv_id),
                     None if quiet else "Dosya tamamlandı ve yığının üstüne kondu (PUSH)"):
            if not quiet:
                self.refresh_current()
            return True
        self.refresh_current()
        return False

    def _reopen_last(self):
        # [VERİ YAPISI: STACK] POP: yalnızca en son tamamlanan dosya geri açılabilir
        investigation = self.data.reopen_last_completed()
        if investigation is None:
            self.app.toast("Yığın boş: geri açılacak dosya yok")
            return
        self.app.toast(f"'{truncate(investigation['title'], 30)}' yeniden açıldı (POP)", "success")
        self.select(investigation["id"])

    def _export_report(self, inv_id):
        """Dosyayı okunabilir bir rapor (.md / .txt) olarak kullanıcının seçtiği yere kaydeder."""
        self._flush_autosave()
        investigation = self.data.get_investigation(inv_id)
        path = filedialog.asksaveasfilename(parent=self.app, title="Raporu Kaydet", defaultextension=".md",
                                            initialfile=f"{slugify(investigation['title']) or 'dosya'}-rapor.md",
                                            filetypes=[("Markdown", "*.md"), ("Metin", "*.txt")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.data.investigation_report(investigation))
        except OSError as error:
            messagebox.showerror("Rapor kaydedilemedi", str(error), parent=self.app)
            return
        self.app.toast("Rapor kaydedildi", "success")

    def _delete(self, inv_id):
        investigation = self.data.get_investigation(inv_id)
        if not messagebox.askyesno("Dosyayı sil", f"'{investigation['title']}' dosyası notları ve kanıtlarıyla "
                                                  "birlikte kalıcı olarak silinsin mi?", parent=self.app):
            return
        if self._autosave_job:
            self.after_cancel(self._autosave_job)
            self._autosave_job = None
        if self._run(lambda: self.data.delete_investigation(inv_id), "Dosya silindi"):
            self.current_id = None
            self.editing_note = None
            self.board_positions.pop(inv_id, None)
            self.refresh_current()
