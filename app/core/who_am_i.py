"""
who_am_i.py — OYUN SALONU: "Ben Kimim?" tahmin oyununun oyun mantığı.

Arayüzden bağımsızdır (app/ui/pages/who_am_i_panel.py yalnızca bu sınıfı çağırır), bu yüzden testlerle
doğrudan denenebilir (tests/test_who_am_i.py).

KURALLAR
  • Bilgisayar gizlice bir karakter kartı seçer: "Sen bu karaktersin ama kim olduğunu bilmiyorsun."
  • Evet/Hayır soruları sorarsın (Evren, Takım, İlk çıkış, Mekan, İlişki, Olay). Bilgisayar gizli
    karaktere bakıp doğru cevabı verir; cevaba uymayan adaylar elenir.
  • Kim olduğunu bildiğinde aday listesinden onu seçersin. Yanlış tahmin 2 soru sayılır ve o aday elenir.
  • Bir oyunda 5 kart vardır. Her kart (başlangıç puanı − soru sayısı − 2 × yanlış tahmin) puan
    getirir; en az 1. "Pas" kartı destenin sonuna gönderir (oyunda 2 kez). "Pes et" kartı açar, 0 puan.
  • Bütün sorular uygulamanın kendi kanonik verisinden üretilir (characters.json, ilişki ağı,
    places.json, events.json); hiçbir cevap uydurulmaz.

KULLANILAN VERİ YAPILARI
  [DICTIONARY] Soru kataloğu: soru id'si -> {metin, kategori, "evet" diyen karakterlerin kümesi}.
               Bu bir "ters dizin"dir (inverted index): her soru için cevabı EVET olanlar önceden
               hesaplanır; soru sorulunca adaylar tek bir küme kesişimiyle (∩) ya da farkıyla (−) süzülür.
  [GRAPH]      İlişki soruları: "X ile bağlantın var mı?" (graph.neighbors / has_edge),
               "X senin düşmanın mı?" (kenar türü 'dusman'), bağlantı sayısı soruları (graph.degree).
  [QUEUE]      Gizli kartların DESTESİ: sıradaki kart öndedir (peek). Bilinen kart çıkar (dequeue);
               "Pas" kartı destenin SONUNA gönderir (dequeue + enqueue) — sırası gelince yeniden sorulur.
  [STACK]      Sorulan soruların günlüğü: her soru üste konur (push), ekranda en son soru en üstte görünür.
               "Son soruyu geri al" yığının üstündeki kaydı çıkarır (pop) ve aday listesini o sorudan
               önceki haline döndürür (soru hakkı geri gelmez).
"""

import random
import re

from app import config
from app.core import world_map
from app.data_structures import Queue, Stack

# Zorluk: anahtar -> (ad, aday sayısı (None = hepsi), kart başına başlangıç puanı)
LEVELS = {
    "kolay": ("Kolay", 24, 10),
    "normal": ("Normal", 48, 12),
    "zor": ("Zor", None, 14),
}
CATEGORIES = {                    # Soru kategorileri (ekrandaki sırasıyla)
    "evren": "Evren",
    "takim": "Takım",
    "yil": "İlk çıkış",
    "mekan": "Mekan",
    "iliski": "İlişki",
    "olay": "Olay",
}
ROUNDS = 5                        # Bir oyundaki gizli kart sayısı
PASS_LIMIT = 2                    # Bir oyunda en fazla kaç kez pas geçilebilir
WRONG_GUESS_COST = 2              # Yanlış tahmin kaç soru sayılır
YEAR_THRESHOLDS = (1945, 1960, 1970, 1980, 1990, 2000)
DEGREE_THRESHOLDS = (5, 10, 15, 20)
MAX_PER_GROUP = 14                # İlişki/Olay sorularında listede en fazla bu kadar seçenek
KIND_QUESTIONS = {                # places.json "kind" alanı -> soru
    "space": "Uzayda (başka bir gezegende ya da boyutta) mı yaşıyorsun?",
    "fictional": "Yaşadığın yer kurgusal bir şehir/ülke mi (ör. Gotham, Wakanda)?",
}


def first_year(character):
    """'Amazing Fantasy #15 (1962)' -> 1962. Yıl yoksa None."""
    found = re.search(r"(19|20)\d\d", character.get("first_appearance", "") or "")
    return int(found.group(0)) if found else None


def character_pool(data, level):
    """Zorluğa göre aday karakterler: popülerlik sırasındaki ilk N karakter (Zor: hepsi)."""
    _name, count, _start = LEVELS[level]
    ids = [char_id for char_id in config.CHARACTER_POPULARITY if data.characters.get(char_id)]
    ids += sorted(c["id"] for c in data.characters.all() if c["id"] not in set(ids))   # Sonradan eklenenler
    return ids if count is None else ids[:count]


def build_questions(data, pool):
    """[VERİ YAPISI: DICTIONARY] Soru kataloğu (ters dizin): soru id -> {"text", "category", "yes": frozenset(id)}.

    Yalnızca havuzu GERÇEKTEN bölen sorular eklenir (en az bir EVET ve en az bir HAYIR aday)."""
    pool = list(pool)
    members = set(pool)
    characters = {char_id: data.characters.get(char_id) for char_id in pool}
    catalog = {}

    def add(qid, category, text, yes):
        yes = frozenset(yes) & members
        if 0 < len(yes) < len(members):
            catalog[qid] = {"text": text, "category": category, "yes": yes}

    # ---- Evren -------------------------------------------------------------------------
    universes = sorted({c.get("universe", "") for c in characters.values() if c.get("universe")})
    for universe in universes:
        add(f"evren:{universe}", "evren", f"{universe} evreninden misin?" if universe != "Diğer"
            else "Marvel ve DC dışında bir yayınevinden misin?",
            (i for i, c in characters.items() if c.get("universe") == universe))

    # ---- Takım (en az 2 üyesi olan takımlar) -----------------------------------------------
    add("takim:var", "takim", "Bir takımın üyesi misin?", (i for i, c in characters.items() if c.get("team")))
    teams = {}
    for char_id, c in characters.items():
        if c.get("team"):
            teams.setdefault(c["team"], set()).add(char_id)
    for team in sorted(teams, key=lambda t: (-len(teams[t]), t)):
        if len(teams[team]) >= 2:
            add(f"takim:{team}", "takim", f"{team} takımının üyesi misin?", teams[team])

    # ---- İlk çıkış yılı ---------------------------------------------------------------------
    years = {char_id: first_year(c) for char_id, c in characters.items()}
    for year in YEAR_THRESHOLDS:
        add(f"yil:once:{year}", "yil", f"İlk çıkışın {year} yılından önce mi?",
            (i for i, y in years.items() if y and y < year))
    for start in range(1930, 2030, 10):
        add(f"yil:onyil:{start}", "yil", f"İlk çıkışın {start}–{start + 9} arasında mı?",
            (i for i, y in years.items() if y and start <= y <= start + 9))

    # ---- Mekan (places.json) ----------------------------------------------------------------
    places = world_map.load_places()
    homes = {char_id: c.get("home", "") for char_id, c in characters.items()}
    for kind, text in KIND_QUESTIONS.items():
        add(f"mekan:tur:{kind}", "mekan", text,
            (i for i, home in homes.items() if home in places and places[home]["kind"] == kind))
    residents = {}
    for char_id, home in homes.items():
        if home in places:
            residents.setdefault(home, set()).add(char_id)
    for place_id in sorted(residents, key=lambda p: (-len(residents[p]), places[p]["name"])):
        if len(residents[place_id]) >= 2:
            add(f"mekan:{place_id}", "mekan", f"{places[place_id]['name']}, yaşadığın yer mi?", residents[place_id])

    # ---- İlişki ağı  [VERİ YAPISI: GRAPH] ------------------------------------------------------------------
    graph = data.graph
    for limit in DEGREE_THRESHOLDS:
        add(f"iliski:derece:{limit}", "iliski", f"İlişki ağında en az {limit} bağlantın var mı?",
            (i for i in pool if graph.has_node(i) and graph.degree(i) >= limit))
    linked, enemies = {}, {}
    for node in graph.nodes():
        links = [(other, edge) for other, edge in graph.neighbors(node) if other in members]   # [(komşu, kenar)]
        linked[node] = {other for other, _edge in links}        # Bu karakterle bağlantısı olan adaylar
        enemies[node] = {other for other, edge in links if edge["type"] == "dusman"}
    for kind, groups, template in (("bag", linked, "{name} ile bağlantın var mı?"),
                                   ("dusman", enemies, "{name} senin düşmanın mı?")):
        useful = [node for node, ids in groups.items() if len(ids) >= 2 and data.characters.get(node)]
        useful.sort(key=lambda node: (-len(groups[node]), node))
        for node in useful[:MAX_PER_GROUP]:
            add(f"iliski:{kind}:{node}", "iliski", template.format(name=data.character_name(node)), groups[node])

    # ---- Olaylar (Event Files) ----------------------------------------------------------------
    events = [e for e in data.events.values() if len(set(e.get("characters", [])) & members) >= 2]
    events.sort(key=lambda e: (-len(set(e["characters"]) & members), e.get("title", "")))
    for event in events[:MAX_PER_GROUP]:
        add(f"olay:{event['id']}", "olay", f"{event['title']} olayında yer aldın mı?", event["characters"])
    return catalog


class WhoAmIGame:
    """Bir "Ben Kimim?" oyunu: 5 gizli kart, her kart için evet/hayır soruları ve tahmin."""

    def __init__(self, data, level="normal", rounds=ROUNDS, rng=None, secrets=None):
        """secrets: gizli kartları elle vermek için (testlerde); verilmezse havuzdan rastgele seçilir."""
        if level not in LEVELS:
            raise ValueError("Geçersiz zorluk.")
        self.data = data
        self.level = level
        self.rng = rng or random.Random()
        self.pool = character_pool(data, level)                  # Aday karakterler (havuz)
        self.questions = build_questions(data, self.pool)        # [VERİ YAPISI: DICTIONARY] soru id -> soru
        self.start_points = LEVELS[level][2]
        self.deck = Queue()                                      # [VERİ YAPISI: QUEUE] gizli kartların destesi
        if secrets is None:
            secrets = self.rng.sample(self.pool, min(rounds, len(self.pool)))
        elif not secrets or any(char_id not in self.pool for char_id in secrets):
            raise ValueError("Gizli kartlar aday havuzunda olmalı.")
        for char_id in secrets:
            self.deck.enqueue(char_id)                           # [VERİ YAPISI: QUEUE] ENQUEUE: kartlar desteye dizilir
        self.total_cards = len(self.deck)
        self.asked = Stack()                                     # [VERİ YAPISI: STACK] sorulan sorular (en yeni üstte)
        self.results = []                                        # Biten kartlar: {card, points, questions, ...}
        self.score = 0
        self.passes_left = PASS_LIMIT
        self.passed = set()                                      # Pas geçilmiş kartlar (ekranda "pas" yazar)
        self.finished = False
        self._reset_card()

    # ---- Bilgi -----------------------------------------------------------------------------
    @property
    def secret(self):
        """Sıradaki gizli kart: destenin ÖNÜNDEKİ eleman — [QUEUE] PEEK."""
        return self.deck.peek()

    def character(self, char_id):
        """[VERİ YAPISI: DICTIONARY] id -> karakter kaydı, O(1)."""
        return self.data.characters.get(char_id)

    def card_number(self):
        """Ekranda gösterilen 'Kart 2/5' sayısı (bitenler + 1)."""
        return min(len(self.results) + 1, self.total_cards)

    def card_points(self):
        """Şu anki kart bilinirse kazanılacak puan."""
        return max(1, self.start_points - self.questions_used - WRONG_GUESS_COST * self.wrong_guesses)

    def available_questions(self, category=None):
        """Sorulmamış ve şu anki adayları GERÇEKTEN bölen sorular: [(soru id, metin), ...].
        (Cevabı herkes için aynı olan bir soru hiçbir adayı elemez; listede gösterilmez.)"""
        asked = {entry["qid"] for entry in self.asked.to_list() if entry.get("qid")}
        result = []
        for qid, question in self.questions.items():           # Sözlük ekleme sırasını korur
            if qid in asked or (category and question["category"] != category):
                continue
            yes = len(question["yes"] & self.candidates)
            if 0 < yes < len(self.candidates):
                result.append((qid, question["text"]))
        return result

    def best_question(self, category=None):
        """"Akıllı Soru": adayları EN EŞİT ikiye bölen soru (ikili arama fikri). Her cevapta adayların
        yaklaşık yarısı elenir; 48 aday ~6 soruda (2^6 = 64 ≥ 48) bir kişiye iner. Soru yoksa None."""
        best, best_gap = None, None
        for qid, _text in self.available_questions(category):
            yes = len(self.questions[qid]["yes"] & self.candidates)
            gap = abs(2 * yes - len(self.candidates))           # 0 = tam ortadan böler
            if best_gap is None or gap < best_gap:
                best, best_gap = qid, gap
        return best

    def recent(self, limit=6):
        """Sorulan sorular, EN YENİ önce (yığının üstünden alta)."""
        return list(reversed(self.asked.to_list()))[:limit]

    # ---- Oynama ------------------------------------------------------------------------------
    def ask(self, qid):
        """Bir soru sorar. Dönüş: günlük kaydı {qid, text, answer, before, after}."""
        self._check_open()
        if qid not in self.questions:
            raise ValueError("Bilinmeyen soru.")
        question = self.questions[qid]
        answer = self.secret in question["yes"]                 # Gizli karakter için doğru cevap
        before = len(self.candidates)
        snapshot = set(self.candidates)
        if answer:
            self.candidates &= question["yes"]                   # EVET: yalnızca "evet" diyenler kalır (∩)
        else:
            self.candidates -= question["yes"]                   # HAYIR: "evet" diyenler elenir (−)
        self.questions_used += 1
        entry = {"kind": "soru", "qid": qid, "text": question["text"], "answer": answer,
                 "before": before, "after": len(self.candidates), "snapshot": snapshot}
        self.asked.push(entry)                                   # [VERİ YAPISI: STACK] PUSH: en yeni soru üstte
        return entry

    def undo(self):
        """Son soruyu geri alır: yığının üstündeki kaydı çıkarır (POP) ve adayları o sorudan önceki
        haline döndürür. Soru hakkı GERİ GELMEZ (yanlışlıkla sorulan soruyu tekrar sormak için).
        Yanlış tahminler geri alınamaz. Dönüş: geri alınan kayıt ya da None."""
        self._check_open()
        top = self.asked.peek()
        if top is None or top["kind"] != "soru":
            return None
        entry = self.asked.pop()                                 # [VERİ YAPISI: STACK] POP
        self.candidates = entry["snapshot"]
        return entry

    def can_undo(self):
        top = self.asked.peek()
        return bool(top) and top["kind"] == "soru"

    def guess(self, char_id):
        """Tahmin. Doğruysa kart biter (dönüş: correct=True, points). Yanlışsa aday elenir."""
        self._check_open()
        if char_id not in self.candidates:
            raise ValueError("Bu karakter aday listesinde değil.")
        if char_id == self.secret:
            points = self.card_points()
            return self._finish_card(True, points)
        self.wrong_guesses += 1
        before = len(self.candidates)
        self.candidates.discard(char_id)
        name = self.data.character_name(char_id)
        self.asked.push({"kind": "tahmin", "qid": None, "card": char_id, "text": f"Tahmin: {name}?", "answer": False,
                         "before": before, "after": len(self.candidates), "snapshot": None})
        return {"correct": False, "card": char_id, "points": 0}

    def give_up(self):
        """Pes et: kart açılır, 0 puan."""
        self._check_open()
        return self._finish_card(False, 0)

    def can_pass(self):
        return not self.finished and self.passes_left > 0 and len(self.deck) > 1

    def pass_card(self):
        """Pas: gizli kartı destenin SONUNA gönderir — [QUEUE] DEQUEUE + ENQUEUE. Sırası gelince
        o kart en baştan (bütün adaylarla) yeniden sorulur."""
        if not self.can_pass():
            raise ValueError("Pas hakkın kalmadı ya da destede başka kart yok.")
        card = self.deck.dequeue()                               # [VERİ YAPISI: QUEUE] DEQUEUE: öndeki kart çıkar ...
        self.deck.enqueue(card)                                  # [VERİ YAPISI: QUEUE] ENQUEUE: ... ve en sona eklenir
        self.passes_left -= 1
        self.passed.add(card)
        self._reset_card()
        return card

    # ---- İç işler ------------------------------------------------------------------------------
    def _check_open(self):
        if self.finished:
            raise ValueError("Oyun bitti. Yeni bir oyun başlatın.")

    def _reset_card(self):
        """Yeni kart: bütün havuz aday olur, soru yığını boşalır."""
        self.candidates = set(self.pool)
        self.asked.clear()
        self.questions_used = 0
        self.wrong_guesses = 0

    def _finish_card(self, correct, points):
        card = self.deck.dequeue()                               # [VERİ YAPISI: QUEUE] DEQUEUE: kart desteden çıkar
        result = {"correct": correct, "card": card, "points": points, "questions": self.questions_used,
                  "wrong": self.wrong_guesses,
                  "log": list(reversed(self.asked.to_list()))}     # Bu kartın soruları (en yeni önce)
        self.results.append(result)
        self.score += points
        if self.deck.is_empty():
            self.finished = True
        else:
            self._reset_card()
        return result

    def solved_count(self):
        return sum(1 for r in self.results if r["correct"])

    def max_score(self):
        return self.start_points * self.total_cards
