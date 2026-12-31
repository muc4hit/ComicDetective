"""
who_am_i_panel.py — OYUN SALONU: "Ben Kimim?" oyununun ekranı.

Oyunun kuralları ve veri yapısı işleri app/core/who_am_i.py dosyasındadır; bu panel yalnızca
oyunu ekranda gösterir:
  • Sol  : kalan adayların portreleri (aday azaldıkça büyürler). Üstte son sorunun cevabı (EVET/HAYIR) ve puan,
           altta sırası gelmeyi bekleyen kapalı kartlar (QUEUE) ile Pas / Pes Et.
  • Sağ  : soru kataloğu (kategori satırı + soru listesi + Sor / Akıllı Soru) ve sorulan sorular
           (STACK: en yeni üstte, Geri Al).

Parçalar bir kez kurulur; her soruda yalnızca yazılar değişir ve tuvaller yeniden çizilir.
"""

import math
import tkinter as tk

from PIL import ImageDraw, ImageTk

from app import config
from app.core import art3d, images, print_art, world_map
from app.core.text_utils import initials
from app.core.who_am_i import LEVELS, PASS_LIMIT, WRONG_GUESS_COST, WhoAmIGame, first_year
from app.ui import warmup
from app.ui.office import InkCanvas
from app.ui.screen import NEON, Choice, Manual, ScreenBar
from app.ui.widgets import button, canvas_font, measure, truncate, ui_scale

C = config.COLORS
CATEGORY_LABELS = {"Evren": "evren", "Takım": "takim", "Yıl": "yil", "Mekan": "mekan", "İlişki": "iliski",
                   "Olay": "olay"}
LOG_ROWS = 5                                                     # Sorulan sorulardan ekranda kaçı görünür
EVET_BG, HAYIR_BG = "#1FA463", "#C42B4B"

RULES = [
    "Bilgisayar gizlice bir karakter kartı seçer: SEN o karaktersin ama kim olduğunu bilmiyorsun.",
    "Sağdan bir kategori seç (Evren, Takım, Yıl, Mekan, İlişki, Olay), bir soruya tıkla ve 'Sor'a bas "
    "(çift tıklamak da sorar). Bilgisayar gizli karaktere bakıp EVET ya da HAYIR der.",
    "Cevaba uymayan adaylar ekrandan kalkar; aday azaldıkça portreler büyür. Listede yalnızca adayları "
    "gerçekten bölen sorular görünür.",
    "Kim olduğunu bildiğinde portresine tıkla. Doğruysa kart biter; yanlışsa o aday elenir ve tahmin "
    f"{WRONG_GUESS_COST} soru sayılır.",
    "Her kart (başlangıç puanı − soru sayısı − 2 × yanlış tahmin) puan getirir, en az 1. Başlangıç puanı: "
    "Kolay 10, Normal 12, Zor 14. Bir oyunda 5 kart vardır.",
    f"'Pas' kartı destenin sonuna gönderir (oyunda {PASS_LIMIT} kez); sırası gelince yeniden sorulur. "
    "'Pes Et' kartı açar, 0 puan.",
    "'Akıllı Soru' adayları EN EŞİT ikiye bölen soruyu seçer. Her cevap adayların yarısını elerse 48 aday "
    "yaklaşık 6 soruda bir kişiye iner (2⁶ = 64): ikili arama fikri.",
]
STRUCTURE_HELP = [
    ("DICTIONARY", "Soru kataloğu bir sözlüktür: soru → cevabı EVET olan karakterlerin kümesi (ters dizin). "
                   "Soru sorulunca adaylar tek bir küme kesişimiyle (∩) ya da farkıyla (−) süzülür."),
    ("GRAPH", "İlişki soruları ilişki ağından gelir: 'X ile bağlantın var mı?' komşulara, 'X senin düşmanın mı?' "
              "kenar türüne, 'en az 10 bağlantın var mı?' düğümün derecesine bakar."),
    ("QUEUE", "Gizli kartlar bir kuyruktur: sıradaki kart öndedir. Bilinen kart çıkar (dequeue); "
              "'Pas' kartı sona gönderir (dequeue + enqueue)."),
    ("STACK", "Sorduğun sorular bir yığındır (en yeni üstte). 'Geri Al' üstteki soruyu çıkarır (pop) ve "
              "adayları o sorudan önceki haline döndürür; soru hakkı geri gelmez."),
]


class WhoAmIPanel(tk.Frame):
    """Ben Kimim? oyun alanı. bar: ekranın üst satırı (Oyun Salonu sayfası yerleştirir)."""

    def __init__(self, master, app):
        super().__init__(master, bg=C["panel"])
        self.app, self.data = app, app.data
        self.level = "normal"
        self.game = None
        self.state = "ask"            # ask (soru sor/tahmin et) / reveal (kart açıldı) / over (oyun bitti)
        self.last = None              # Son soru/tahmin kaydı (tuvalin üstünde gösterilir)
        self.result = None            # Biten kartın sonucu (reveal)
        self.record = False
        self.category = "evren"
        self.selected = None          # Listede seçili soru id'si
        self.question_ids = []        # Listedeki satır -> soru id'si
        self.view = "board"           # board (adaylar) / rules (Nasıl Oynanır?)
        self.portraits = warmup.Portraits(self.data)
        self._canvas_photos = {}      # Tuval görselleri (PhotoImage referansı tutulmazsa görsel kaybolur)
        self._drawn = images.changes  # Görsellerin hangi hâliyle çizildi?
        self._canvas_size = (0, 0)
        self._redraw_job = None
        self._portrait_job = None     # Arka planda hazırlanan portreleri bekleyen zamanlayıcı
        self._hovered = None

        total = len(self.data.characters.all())
        self.level_labels = {f"{name} · {count or total}": key for key, (name, count, _p) in LEVELS.items()}
        self.level_seg = Choice(self.level_labels, self._change_level,
                                next(label for label, key in self.level_labels.items() if key == self.level))
        self.bar = ScreenBar(master)
        self._fill_bar()
        s = ui_scale(self)
        self.grid_columnconfigure(0, weight=9, uniform="whoami")
        self.grid_columnconfigure(1, weight=5, uniform="whoami")
        self.grid_rowconfigure(0, weight=1)
        self._build_board(s)
        self._build_asker(s)
        if self.data.whoami_stats()["played"] == 0:        # İlk kez oynayana önce kuralları göster
            self._toggle_rules()

    # =================================================================
    # KURULUM (bir kez)
    # =================================================================
    def _fill_bar(self):
        self.bar.show([("sec", "Zorluk", self.level_seg), ("komut", "Yeni oyun", self.new_game),
                       ("komut", "Oyuna dön" if self.view == "rules" else "Nasıl oynanır?", self._toggle_rules)])

    def _build_board(self, s):
        self.canvas = tk.Canvas(self, bg=C["panel"], highlightthickness=0, bd=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Motion>", self._on_canvas_motion)
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Leave>", lambda _e: self._hovered and self._set_hover(None))
        # Tuval üstündeki düğme (Sonraki Kart / Yeni Oyun)
        self.canvas_button = button(self.canvas, "Sonraki Kart", "next", self._next_card, kind="primary",
                                    height=38, compound="right")
        self.deck_canvas = InkCanvas(self, bg=C["panel"], height=int(92 * s))       # Sırada bekleyen kartlar
        self.deck_canvas.grid(row=1, column=0, sticky="ew")
        self.deck_canvas.bind("<Configure>", lambda _e: self.game and self._render_deck())
        self.manual = Manual(self, [
            ("giris", "Amaç: Evet/hayır sorularıyla gizli karakterin kim olduğunu en az soruda bulmak. Bütün sorular ve cevaplar "
                      "uygulamanın kendi verisinden gelir (karakter bilgileri, ilişki ağı, mekanlar, olaylar)."),
            ("kurallar", RULES), ("baslik", "Bu oyundaki veri yapıları", STRUCTURE_HELP), ("baslik", "Skorun", [])])

    def _build_asker(self, s):
        side = tk.Frame(self, bg=C["panel"])
        side.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=(int(16 * s), 0))
        self.category_seg = Choice(CATEGORY_LABELS, self._change_category)
        ScreenBar(side, [("sec", "", self.category_seg)], size=13, align="left").pack(fill="x")

        holder = tk.Frame(side, bg=C["input"], highlightthickness=max(1, int(2 * s)), highlightbackground=C["border"])
        holder.pack(fill="both", expand=True, pady=(int(6 * s), int(8 * s)))
        text = tk.Text(holder, height=4, width=20, wrap="word", bg=C["input"], fg=C["text"], relief="flat", bd=0,
                       highlightthickness=0, font=canvas_font(self, 12.5), cursor="hand2", padx=int(4 * s),
                       pady=int(6 * s), spacing1=int(4 * s), spacing3=int(4 * s),
                       selectbackground=C["input"], selectforeground=C["text"], inactiveselectbackground=C["input"])
        bar = tk.Canvas(holder, width=int(9 * s), bg=C["input"], highlightthickness=0)

        def moved(first, last):                  # ince kaydırma çizgisi
            bar.delete("all")
            if float(last) - float(first) < 1:
                h = bar.winfo_height()
                bar.create_rectangle(2, float(first) * h, 8 * s, float(last) * h, fill=C["border"], width=0)
        text.configure(yscrollcommand=moved)
        bar.bind("<Configure>", lambda _e: moved(*text.yview()))
        for name in ("<Button-1>", "<B1-Motion>"):
            bar.bind(name, lambda e: text.yview_moveto(max(0, e.y / max(1, bar.winfo_height()) - .1)))
        bar.pack(side="right", fill="y", padx=int(2 * s), pady=int(4 * s))
        text.pack(side="left", fill="both", expand=True)
        indent = int(12 * s)
        text.tag_configure("q", lmargin1=indent, lmargin2=indent, rmargin=indent)
        text.tag_configure("hover", foreground=NEON["sari"])
        text.tag_configure("chosen", background=NEON["sari"], foreground=C["ink"])
        text.tag_configure("empty", foreground=C["faint"], lmargin1=indent, lmargin2=indent)
        text.tag_raise("chosen")
        text.bind("<Button-1>", self._on_list_click)
        text.bind("<Double-Button-1>", self._on_list_double)
        text.bind("<Motion>", self._on_list_motion)
        text.bind("<Leave>", lambda _e: self.question_text.tag_remove("hover", "1.0", "end"))
        self.question_text = text

        self.ask_bar = ScreenBar(side, size=19)
        self.ask_bar.configure(height=int(42 * s))
        self.ask_bar.pack(fill="x")
        self.log_canvas = InkCanvas(side, bg=C["panel"], height=int((34 + LOG_ROWS * 25) * s))
        self.log_canvas.pack(fill="x", pady=(int(8 * s), 0))
        self.log_canvas.bind("<Configure>", lambda _e: self.game and self._render_log())

    # =================================================================
    # OYUN AKIŞI
    # =================================================================
    def on_show(self):
        if self.game is None:
            self.new_game()
        elif self._drawn != images.changes:              # bir portre değişti
            self._render()
        self._render_rules_score()

    def new_game(self):
        self.game = WhoAmIGame(self.data, self.level)
        self.state = "ask"
        self.last = self.result = None
        self.record = False
        self.selected = None
        self._render()

    def _change_level(self, label):
        self.level = self.level_labels[label]
        game = self.game
        if game is None or game.finished or (not game.results and not game.questions_used and not game.passed):
            self.new_game()
        else:
            self.app.toast("Yeni zorluk bir sonraki oyunda geçerli olacak: 'Yeni Oyun'a bas.")

    def _change_category(self, label):
        self.category = CATEGORY_LABELS[label]
        self._render_questions()

    def _toggle_rules(self):
        """Adaylar <-> Nasıl Oynanır? görünümü."""
        if self.view == "board":
            self.view = "rules"
            self.canvas.grid_remove()
            self.manual.grid(row=0, column=0, sticky="nsew")
            self._render_rules_score()
        else:
            self.view = "board"
            self.manual.grid_remove()
            self.canvas.grid()
        self._fill_bar()

    def _select(self, qid):
        self.selected = qid
        self._render_questions()
        self._render_buttons()

    def _ask(self, qid=None):
        qid = qid or self.selected
        if self.state != "ask" or not qid:
            return
        self.last = self.game.ask(qid)
        self.selected = None
        self._render()

    def _smart(self):
        """Akıllı Soru: adayları en eşit bölen soruyu bulur, kategorisine geçer ve seçer (sormaz)."""
        if self.state != "ask":
            return
        qid = self.game.best_question()
        if qid is None:
            self.app.toast("Soracak soru kalmadı: kalan adaylardan birini tahmin et.")
            return
        category = self.game.questions[qid]["category"]
        if category != self.category:
            self.category = category
            self.category_seg.set(next(label for label, key in CATEGORY_LABELS.items() if key == category))
        self._select(qid)
        yes = len(self.game.questions[qid]["yes"] & self.game.candidates)
        self.app.toast(f"Akıllı soru: {yes} aday EVET, {len(self.game.candidates) - yes} aday HAYIR der. "
                       "Sormak için 'Sor'a bas.")

    def _guess(self, char_id):
        if self.state != "ask":
            return
        outcome = self.game.guess(char_id)
        if outcome["correct"]:
            self._card_done(outcome)
        else:
            self.last = self.game.asked.peek()            # Yanlış tahmin kaydı yığının üstünde
            self._hovered = None
            self._render()

    def _give_up(self):
        if self.state == "ask":
            self._card_done(self.game.give_up())

    def _card_done(self, outcome):
        """Kart bitti (doğru tahmin ya da pes): kart açılır. Oyun bittiyse skor hemen kaydedilir."""
        self.result = outcome
        self.state = "reveal"
        self.last = None
        self.selected = None
        if self.game.finished:
            game = self.game
            self.record = self.data.record_whoami(game.level, game.score, game.solved_count(), game.total_cards)
        self._render()

    def _pass(self):
        if self.state != "ask" or not self.game.can_pass():
            return
        self.game.pass_card()
        self.last = None
        self.selected = None
        self.app.toast("Kart destenin SONUNA gönderildi (QUEUE). Sırası gelince en baştan sorulacak.")
        self._render()

    def _undo(self):
        if self.state == "ask" and self.game.undo():
            self.last = self.game.asked.peek()
            self._render()

    def _next_card(self):
        if self.state == "over":
            self.new_game()
        elif self.state == "reveal":
            self.state = "over" if self.game.finished else "ask"
            self.result = None if self.state == "ask" else self.result
            if self.state == "over":
                messages = {True: ("Yeni rekor!", "success"), False: ("Oyun bitti.", "info")}
                self.app.toast(*messages[self.record])
            self._render()

    # ---- Soru listesi (tk.Text) olayları ------------------------------------------
    def _line_at(self, event):
        index = self.question_text.index(f"@{event.x},{event.y}")
        line = int(index.split(".")[0]) - 1
        return line if 0 <= line < len(self.question_ids) else None

    def _on_list_click(self, event):
        line = self._line_at(event)
        if line is not None and self.state == "ask":
            self._select(self.question_ids[line])
        return "break"                                   # Metin seçimi yapılmasın

    def _on_list_double(self, event):
        line = self._line_at(event)
        if line is not None:
            self._ask(self.question_ids[line])
        return "break"

    def _on_list_motion(self, event):
        text = self.question_text
        text.tag_remove("hover", "1.0", "end")
        line = self._line_at(event)
        if line is not None and self.state == "ask":
            text.tag_add("hover", f"{line + 1}.0", f"{line + 2}.0")

    # =================================================================
    # EKRANI GÜNCELLEME
    # =================================================================
    def _render(self):
        if self._drawn != images.changes or len(self._canvas_photos) > 400:      # (her şey yeniden çizilirken boşaltılır:
            self._canvas_photos.clear()                                          # ekranda duran bir resim silinmiş olmaz)
            self._drawn = images.changes
        self._render_questions()
        self._render_buttons()
        self._render_log()
        self._render_deck()
        self._redraw()

    def _render_questions(self):
        game, text = self.game, self.question_text
        questions = game.available_questions(self.category) if self.state == "ask" else []
        self.question_ids = [qid for qid, _q in questions]
        if self.selected not in self.question_ids:
            self.selected = None
        text.configure(state="normal")
        text.delete("1.0", "end")
        for index, (qid, question) in enumerate(questions):
            tags = ("q", "chosen") if qid == self.selected else ("q",)
            text.insert("end", question + ("\n" if index < len(questions) - 1 else ""), tags)
        if not questions:
            message = ("Bu kategoride adayları bölen soru kalmadı. Başka bir kategori seç ya da tahmin et."
                       if self.state == "ask" else "Kart açıldı. Devam etmek için soldaki düğmeye bas.")
            text.insert("end", message, "empty")
        text.configure(state="disabled")
        if self.selected:
            text.see(f"{self.question_ids.index(self.selected) + 1}.0")

    def _render_buttons(self):
        asking = self.state == "ask"
        self.ask_bar.show([("komut", "Akıllı soru", self._smart, asking), ("komut", "Sor", self._ask, asking and bool(self.selected))])

    def _render_log(self):
        """Sorulan sorular: yığının üstünden alta (en yeni üstte)."""
        canvas, s = self.log_canvas, ui_scale(self)
        canvas.delete("all")
        canvas.clear_spots()
        w = canvas.winfo_width() - 6 * s
        if w < 60:
            return
        if self.state == "ask":
            recent = self.game.recent(LOG_ROWS)                                     # [VERİ YAPISI: STACK] üstten alta
        else:
            recent = (self.result or {}).get("log", [])[:LOG_ROWS]                 # Açılan kartın soruları
        canvas.create_text(0, 13 * s, anchor="w", text="SORULAR · STACK", fill=NEON["mavi"], font=canvas_font(self, 14, family="title"))
        can_undo = self.state == "ask" and self.game.can_undo()
        item = canvas.create_text(w, 13 * s, anchor="e", text="GERİ AL", fill=NEON["mavi"] if can_undo else C["border"],
                                  font=canvas_font(self, 14, family="title"))
        if can_undo:
            box = canvas.bbox(item)
            canvas.spot((box[0] - 6, 0, w, 28 * s), self._undo,
                        lambda on: canvas.itemconfigure(item, fill=NEON["pembe"] if on else NEON["mavi"]))
        if not recent:
            canvas.create_text(0, 42 * s, anchor="w", text="Henüz soru sorulmadı.", fill=C["faint"], font=canvas_font(self, 12))
        for index, entry in enumerate(recent):
            y = (43 + index * 25) * s
            if entry["kind"] == "tahmin":
                pill, color = "YANLIŞ", C["orange"]
            else:
                pill, color = ("EVET", EVET_BG) if entry["answer"] else ("HAYIR", HAYIR_BG)
            canvas.create_rectangle(0, y - 10 * s, 54 * s, y + 10 * s, fill=color, width=0)
            canvas.create_text(27 * s, y, text=pill, fill="#FFFFFF", font=canvas_font(self, 10, "bold"))
            count = canvas.create_text(w, y, anchor="e", text=f"{entry['before']}→{entry['after']}", fill=C["faint"], font=canvas_font(self, 11))
            canvas.clipped(62 * s, y, entry["text"], canvas.bbox(count)[0] - 70 * s, canvas_font(self, 12),
                           C["text"] if index == 0 else C["muted"])

    def _render_deck(self):
        """Deste: sırada bekleyen kapalı kartlar 3B dizilir (öndeki kart en solda), biten kartlar açılmıştır."""
        canvas, game, s = self.deck_canvas, self.game, ui_scale(self)
        canvas.delete("all")
        canvas.clear_spots()
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if w < 60:
            return
        canvas.create_line(0, 2, w, 2, fill=C["border"], width=max(1, int(2 * s)))
        canvas.create_text(0, 20 * s, anchor="w", text="DESTE · QUEUE", fill=NEON["mavi"], font=canvas_font(self, 14, family="title"))
        canvas.create_text(0, 40 * s, anchor="w", text="öndeki kart solda", fill=C["faint"], font=canvas_font(self, 11))
        deck, x = game.deck.to_list(), 132 * s                # [VERİ YAPISI: QUEUE] önden arkaya
        size = int(64 * s)
        for index, card in enumerate(deck):
            passed = card in game.passed
            photo = self._photo(("sirt", size, index == 0, passed), lambda i=index, p=passed: self._card_back(size, i == 0, p))
            canvas.create_image(x, h / 2 + 3 * s, anchor="w", image=photo)
            x += photo.width() - (2 if index == 0 else 12) * s
        x += 26 * s
        for result in game.results:                           # Biten kartlar: açık, altında puanı
            photo = self._photo(("acik", result["card"], size), lambda r=result: images.character_pil(
                self.data.get_character(r["card"]), (int(size * .62), int(size * .80))))
            color = NEON["yesil"] if result["correct"] else NEON["sari"]
            canvas.create_image(x, 10 * s, anchor="nw", image=photo)
            canvas.create_rectangle(x, 10 * s, x + photo.width(), 10 * s + photo.height(), outline=color, width=max(1, int(2 * s)))
            canvas.create_text(x + photo.width() / 2, h - 12 * s, text=f"+{result['points']}" if result["correct"] else "pes", fill=color,
                               font=canvas_font(self, 12, "bold"))
            x += photo.width() + 10 * s
        if self.state == "ask":
            bw, _bh = canvas.label_button(w - 2, h / 2 + 2 * s, "Pes et", self._give_up, "red", 14, anchor="e")
            if game.can_pass():
                canvas.label_button(w - bw - 10 * s, h / 2 + 2 * s, f"Pas ({game.passes_left})", self._pass, "blue", 14, anchor="e")

    @staticmethod
    def _card_back(size, first, passed):
        """Kapalı kart: "?" ve dönük duruş; pas geçilen kartın köşesi kıvrık gibi sarıdır."""
        w, h = int(size * .70), size
        face = print_art.burst((w, h), (.5, .5), (60, 24, 120), (106, 40, 201), 12)
        draw = ImageDraw.Draw(face)
        if passed:
            draw.polygon([(w, 0), (w, h * .34), (w * .52, 0)], fill=print_art.YELLOW)
        draw.text((w / 2, h / 2), "?", font=print_art.font("harf", h * .60), fill=print_art.YELLOW if first else (196, 180, 255), anchor="mm")
        draw.rectangle((0, 0, w - 1, h - 1), outline=print_art.YELLOW if first else print_art.PAPER, width=max(2, w // 18))
        look, _x, _y = art3d.warp(face, art3d.card_quad(0, 0, w, h, 8 if first else 34))
        return look

    def _render_rules_score(self):
        stats = self.data.whoami_stats()
        best = "  ·  ".join(f"{LEVELS[level][0]} {score or '–'}" for level, score in stats["best"].items())
        self.manual.set_tail(f"{stats['played']} oyun  ·  {stats['solved']}/{stats['cards']} kart bilindi\nEn yüksek puan:  {best}")

    # =================================================================
    # TUVAL (adaylar / açılan kart / oyun sonu)
    # =================================================================
    def _on_resize(self, event):
        if (event.width, event.height) != self._canvas_size:
            self._canvas_size = (event.width, event.height)
            if self._redraw_job:
                self.after_cancel(self._redraw_job)
            self._redraw_job = self.after(30, self._redraw)

    def settle(self):
        """Bekleyen yeniden çizim varsa hemen yapar (bkz. warmup.behind)."""
        if self._redraw_job:
            self.after_cancel(self._redraw_job)
            self._redraw()

    def _photo(self, key, make):
        """PhotoImage önbelleği (aynı portre aynı boyutta bir kez üretilir)."""
        if key not in self._canvas_photos:
            self._canvas_photos[key] = ImageTk.PhotoImage(make(), master=self.canvas)
        return self._canvas_photos[key]

    def _avatar(self, char_id, d):
        """Yuvarlak portre; daha hazır değilse None."""
        look = self.portraits.get(char_id, d)
        return look and self._photo(("av", char_id, d), lambda: look)

    def _redraw(self):
        self._redraw_job = None
        if self._portrait_job:
            self.after_cancel(self._portrait_job)
            self._portrait_job = None
        canvas = self.canvas
        canvas.delete("all")
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if w < 50 or h < 50 or self.game is None:
            return
        if self.state == "ask":
            self._draw_candidates(w, h)
        elif self.state == "reveal":
            self._draw_reveal(w, h)
        else:
            self._draw_summary(w, h)

    def _draw_banner(self, w, s):
        """Tuvalin üstü: son sorunun cevabı ya da başlangıç yönergesi, sağda puan. Dönüş: bant yüksekliği."""
        canvas, last, game = self.canvas, self.last, self.game
        bh = int(54 * s)
        x = w - 6 * s
        for label, value, color in (("TOPLAM", game.score, NEON["sari"]), ("BU KART", game.card_points(), NEON["mavi"]),
                                    ("KART", f"{game.card_number()}/{game.total_cards}", C["text"])):
            item = canvas.create_text(x, bh * .64, anchor="e", text=str(value), fill=color, font=canvas_font(self, 24, family="title"))
            left = min(canvas.bbox(item)[0], canvas.bbox(canvas.create_text(x, bh * .18, anchor="e", text=label, fill=C["faint"],
                                                                            font=canvas_font(self, 10, "bold")))[0])
            x = left - 18 * s
        if last is None:
            canvas.create_text(0, bh * .30, anchor="w", fill=NEON["sari"], font=canvas_font(self, 19, family="title"),
                               text="Sen gizli bir karaktersin. Kimsin?")
            canvas.create_text(0, bh * .76, anchor="w", fill=C["muted"], font=canvas_font(self, 12),
                               text="Sağdan soru sor; kim olduğunu bilince portresine tıkla.")
            return bh
        if last["kind"] == "tahmin":
            pill, color = "YANLIŞ", C["orange"]
            line = f"{self.data.character_name(last['card'])} değilsin  (tahmin {WRONG_GUESS_COST} soru sayıldı)"
        else:
            pill, color = ("EVET", NEON["yesil"]) if last["answer"] else ("HAYIR", "#FF5468")
            line = last["text"]
        item = canvas.create_text(0, bh * .5, anchor="w", fill=color, text=pill, font=canvas_font(self, 34, family="title"))
        left = canvas.bbox(item)[2] + 14 * s
        face = canvas_font(self, 13, "bold")
        canvas.create_text(left, bh * .30, anchor="w", fill=C["text"], font=face, text=print_art.fit(line, measure(canvas, face), x - left))
        canvas.create_text(left, bh * .74, anchor="w", fill=C["muted"], font=canvas_font(self, 12),
                           text=f"{last['before']} aday → {last['after']} aday  ({last['before'] - last['after']} elendi)")
        return bh

    def _draw_candidates(self, w, h):
        canvas, game = self.canvas, self.game
        s = ui_scale(self)
        top = self._draw_banner(w, s) + int(8 * s)
        footer = int(22 * s)
        ids = sorted(game.candidates, key=lambda cid: self.data.character_name(cid).lower())
        n = len(ids)
        name_h = int(16 * s)
        area_w, area_h = w, h - top - footer
        # En büyük portreyi veren sütun sayısını bul (aday azaldıkça portreler büyür)
        best = (0, 1)
        for cols in range(1, n + 1):
            rows = math.ceil(n / cols)
            d = min(area_w / cols - 12 * s, area_h / rows - name_h - 10 * s)
            if d > best[0]:
                best = (d, cols)
        d = int(max(22 * s, min(best[0], 120 * s)))
        cols = best[1]
        rows = math.ceil(n / cols)
        cell_w = min(area_w / cols, d + 46 * s)
        cell_h = d + name_h + 10 * s
        x0 = (w - cell_w * cols) / 2
        y0 = top + max(0, (area_h - cell_h * rows) / 2)
        name_size = 10 if d >= 40 * s else 9
        max_chars = max(5, int(cell_w / (name_size * 0.58 * s)))
        self._cells = {}
        for index, char_id in enumerate(ids):
            character = self.data.get_character(char_id)
            col, row = index % cols, index // cols
            cx = x0 + col * cell_w + cell_w / 2
            cy = y0 + row * cell_h + d / 2 + 4 * s
            tag = f"c:{char_id}"
            photo = self._avatar(char_id, d)
            if photo:
                canvas.create_image(cx, cy, image=photo, tags=(tag, "cand"))
            else:                                 # Portre arka planda diskten okunuyor: gelene kadar baş harfler durur (bkz. _arrive)
                r = d / 2
                canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=C["card_hover"], outline="",
                                   tags=(tag, "cand", f"ph:{char_id}"))
                canvas.create_text(cx, cy, text=initials(character["name"]), fill=C["faint"],
                                   font=canvas_font(self, max(8, int(d / s / 3)), "bold"),
                                   tags=(tag, "cand", f"ph:{char_id}"))
            canvas.create_text(cx, cy + d / 2 + name_h / 2 + 2 * s, text=truncate(character["name"], max_chars),
                               fill=C["text"], font=canvas_font(self, name_size), tags=(tag, "cand"))
            self._cells[char_id] = (cx, cy, d / 2)
        # Bir adayın tıklanabilir alanı: hücre genişliği × (portre + isim). _candidate_at bunu kullanır.
        self._cell_box = (cell_w / 2, d / 2 + 4 * s, d / 2 + name_h + 4 * s)
        self._footer_y = h - footer / 2
        self._hovered = None                      # Tuval yeni çizildi: halka yeniden çizilsin
        self._set_hover(self._candidate_at(*self._pointer()))
        if self.portraits.waiting:
            self._portrait_job = self.after(20, self._arrive)

    def _arrive(self):
        """Arka planda hazır olan portreler yer tutucu dairelerin yerine konur."""
        self._portrait_job, canvas = None, self.canvas
        for char_id, d, *_look in self.portraits.arrived():
            photo = canvas.find_withtag(f"ph:{char_id}") and self._avatar(char_id, d)
            if photo:
                cx, cy, _r = self._cells[char_id]
                canvas.delete(f"ph:{char_id}")
                canvas.create_image(cx, cy, image=photo, tags=(f"c:{char_id}", "cand"))
        canvas.tag_raise("hover")                 # Altın halka yeni portrelerin üstünde kalsın
        if self.portraits.waiting:
            self._portrait_job = self.after(20, self._arrive)

    # ---- Fare: aday, tuval öğelerine bağlanan olaylarla DEĞİL, konumdan bulunur -------------
    # Eskiden her portreye <Enter>/<Leave> bağlıydı. Fare altın halkanın üstüne gelince Tk "portreden çıktı"
    # sayıp halkayı siliyor, sonra "portreye girdi" sayıp yeniden çiziyordu: sonsuz döngü ve "Yanıt
    # vermiyor". Şimdi tuvale tek bir <Motion> bağlı; aday hesaplanır ve yalnızca DEĞİŞİNCE çizim yapılır.
    def _pointer(self):
        """Farenin tuval üzerindeki konumu (tuvalin dışındaysa (-1, -1))."""
        canvas = self.canvas
        try:
            x = canvas.winfo_pointerx() - canvas.winfo_rootx()
            y = canvas.winfo_pointery() - canvas.winfo_rooty()
        except tk.TclError:
            return -1, -1
        if 0 <= x < canvas.winfo_width() and 0 <= y < canvas.winfo_height():
            return x, y
        return -1, -1

    def _candidate_at(self, x, y):
        """(x, y) noktasındaki aday (portresi veya ismi); yoksa None."""
        if self.state != "ask" or not getattr(self, "_cells", None):
            return None
        half_w, above, below = self._cell_box
        for char_id, (cx, cy, _r) in self._cells.items():
            if abs(x - cx) <= half_w and cy - above <= y <= cy + below:
                return char_id
        return None

    def _on_canvas_motion(self, event):
        hovered = self._candidate_at(event.x, event.y)
        if hovered != self._hovered:                 # Yalnızca değişince yeniden çiz
            self._set_hover(hovered)

    def _on_canvas_click(self, event):
        char_id = self._candidate_at(event.x, event.y)
        if char_id:
            self._guess(char_id)

    def _set_hover(self, char_id):
        """Fare bir adayın üstündeyken: altın halka + alttaki ipucu yazısı."""
        canvas = self.canvas
        canvas.delete("hover")
        if self.state != "ask" or not hasattr(self, "_cells"):
            return
        self._hovered = char_id
        s = ui_scale(self)
        w = canvas.winfo_width()
        if char_id and char_id in self._cells:
            cx, cy, r = self._cells[char_id]
            canvas.create_oval(cx - r - 3 * s, cy - r - 3 * s, cx + r + 3 * s, cy + r + 3 * s, outline=NEON["sari"],
                               width=max(2, int(3 * s)), tags="hover")
            canvas.configure(cursor="hand2")
            text = (f"Tıkla: '{self.data.character_name(char_id)}' olduğunu tahmin et "
                    f"(yanlışsa {WRONG_GUESS_COST} soru sayılır)")
            color = NEON["sari"]
        else:
            canvas.configure(cursor="")
            left = len(self.game.candidates)
            text = f"{left} aday kaldı  ·  {len(self.game.pool) - left} aday elendi  ·  Tahmin için portreye tıkla"
            color = C["faint"]
        canvas.create_text(w / 2, self._footer_y, text=text, fill=color, font=canvas_font(self, 10), tags="hover")

    def _facts(self, character):
        """Açılan kartın kanonik bilgileri (oyunun sorularının cevapları)."""
        place = world_map.get_place(character.get("home"))
        year = first_year(character)
        facts = [("Evren", character.get("universe") or "—"),
                 ("Takım", character.get("team") or "takımı yok"),
                 ("İlk çıkış", f"{character.get('first_appearance', '')}" if year else "bilinmiyor"),
                 ("Mekan", place["name"] if place else "—"),
                 ("Bağlantı", f"ilişki ağında {self.data.graph.degree(character['id'])} bağlantı"),
                 ("Olay", f"{len(self.data.events_for_character(character['id']))} büyük olay")]
        return facts

    def _draw_reveal(self, w, h):
        canvas, result = self.canvas, self.result
        s = ui_scale(self)
        character = self.data.get_character(result["card"])
        ph = int(min(h - 40 * s, 300 * s))
        pw = int(ph * 0.72)
        text_w = min(w - pw - 60 * s, 380 * s)
        x0 = (w - pw - 30 * s - text_w) / 2
        y0 = (h - ph) / 2
        photo = self._photo(("poster", character["id"], pw, ph), lambda: images.character_pil(character, (pw, ph)))
        canvas.create_rectangle(x0 - 3, y0 - 3, x0 + pw + 3, y0 + ph + 3,
                                fill=C["green"] if result["correct"] else NEON["sari"], width=0)
        canvas.create_image(x0, y0, image=photo, anchor="nw")
        x = x0 + pw + 30 * s
        y = y0 + 6 * s
        headline, color = ("DOĞRU BİLDİN!", C["green"]) if result["correct"] else ("PES ETTİN", NEON["sari"])
        canvas.create_text(x, y, anchor="nw", text=headline, fill=color, font=canvas_font(self, 24, family="title"))
        y += 40 * s
        canvas.create_text(x, y, anchor="nw", text=f"Gizli kart: {character['name']}", fill=C["text"],
                           font=canvas_font(self, 15, "bold"), width=text_w)
        y += 24 * s
        if character.get("real_name"):
            canvas.create_text(x, y, anchor="nw", text=character["real_name"], fill=C["muted"],
                               font=canvas_font(self, 11))
            y += 20 * s
        if result["correct"]:
            wrong = f" · {result['wrong']} yanlış tahmin" if result["wrong"] else ""
            score = f"+{result['points']} puan  ({result['questions']} soru{wrong})"
        else:
            score = f"0 puan  ({result['questions']} soru soruldu)"
        canvas.create_text(x, y + 4 * s, anchor="nw", text=score, fill=color, font=canvas_font(self, 13, "bold"))
        y += 32 * s
        for label, value in self._facts(character):
            canvas.create_text(x, y, anchor="nw", text=label.upper(), fill=C["faint"],
                               font=canvas_font(self, 9, "bold"))
            item = canvas.create_text(x + 76 * s, y - 1 * s, anchor="nw", text=truncate(value, 48), fill=C["text"],
                                      font=canvas_font(self, 11), width=text_w - 76 * s)
            y = max(y + 20 * s, canvas.bbox(item)[3] + 5 * s)     # Uzun değer iki satıra geçerse alttakini it
        last_card = self.game.finished
        self.canvas_button.configure(text="Sonuçları Gör" if last_card else "Sonraki Kart",
                                     image=images.icon("next", 15, "#FFFFFF"), fg_color=C["red"],
                                     hover_color=C["red_hover"], text_color="#FFFFFF")
        canvas.create_window(x, min(y + 12 * s, h - 46 * s), anchor="nw", window=self.canvas_button)

    def _draw_summary(self, w, h):
        canvas, game = self.canvas, self.game
        s = ui_scale(self)
        y = max(14 * s, (h - (150 + 46 * len(game.results)) * s) / 2)
        canvas.create_text(w / 2, y, text="OYUN BİTTİ", fill=NEON["sari"], font=canvas_font(self, 26, family="title"),
                           anchor="n")
        y += 44 * s
        summary = (f"Toplam {game.score} / {game.max_score()} puan  ·  {game.solved_count()}/{game.total_cards} "
                   f"kart bilindi  ·  {LEVELS[game.level][0]}")
        canvas.create_text(w / 2, y, text=summary, fill=C["text"], font=canvas_font(self, 13, "bold"), anchor="n")
        y += 26 * s
        if self.record:
            canvas.create_text(w / 2, y, text=f"YENİ REKOR ({LEVELS[game.level][0]})!", fill=C["green"],
                               font=canvas_font(self, 12, "bold"), anchor="n")
        y += 30 * s
        d = int(36 * s)
        row_w = min(w - 40 * s, 440 * s)
        x0 = (w - row_w) / 2
        for result in game.results:
            character = self.data.get_character(result["card"])
            canvas.create_rectangle(x0, y, x0 + row_w, y + d + 8 * s, fill=C["card"], width=0)
            photo = self._photo(("av", character["id"], d), lambda c=character: images.avatar_pil(c, d))      # (yüzü bellekte)
            canvas.create_image(x0 + 6 * s + d / 2, y + 4 * s + d / 2, image=photo)
            canvas.create_text(x0 + d + 16 * s, y + 4 * s + d / 2, anchor="w", text=character["name"],
                               fill=C["text"], font=canvas_font(self, 12, "bold"))
            if result["correct"]:
                detail, color = f"{result['questions']} soru  ·  +{result['points']}", C["green"]
            else:
                detail, color = "pes  ·  0", NEON["sari"]
            canvas.create_text(x0 + row_w - 12 * s, y + 4 * s + d / 2, anchor="e", text=detail, fill=color,
                               font=canvas_font(self, 12, "bold"))
            y += d + 14 * s
        self.canvas_button.configure(text="Yeni Oyun", image=images.icon("refresh", 15, C["ink"]),
                                     fg_color=NEON["sari"], hover_color="#FFE27A", text_color=C["ink"])
        canvas.create_window(w / 2, min(y + 10 * s, h - 46 * s), anchor="n", window=self.canvas_button)

    def destroy(self):
        for job in (self._redraw_job, self._portrait_job):
            if job:
                self.after_cancel(job)
        self._redraw_job = self._portrait_job = None
        super().destroy()
