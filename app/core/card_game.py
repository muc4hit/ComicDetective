"""
card_game.py — OYUN SALONU: "Kahraman Kartları" kart düellosunun oyun mantığı.

Arayüzden bağımsızdır (app/ui/pages/arcade.py yalnızca bu sınıfı çağırır), bu yüzden testlerle
doğrudan denenebilir (tests/test_card_game.py).

KURALLAR
  • Karakter kartları karıştırılır ve oyuncu ile bilgisayara eşit dağıtılır.
  • Her elde iki taraf da destesinin ÖNÜNDEKİ kartı oynar. Rakibin kartındaki KARAKTER görünür ama
    PUANLARI gizlidir: kim olduğuna bakıp hangi özellikte zayıf olabileceğini tahmin edersin.
  • Sırası gelen taraf bir özellik seçer (Bağlantı, Olay, Deneyim, Şöhret). O özellikte puanı
    yüksek olan eli kazanır ve iki kartı da destesinin SONUNA ekler.
  • EZELİ DÜŞMAN: İki kart ilişki ağında birbirinin DÜŞMANIYSA, o elde özelliği SEÇEN taraf +10 puan alır.
  • BERABERLİK: Kartlar ortadaki YIĞINDA kalır; bir sonraki eli kazanan yığındaki her şeyi alır.
  • Eli kazanan bir sonraki özelliği seçer. Bütün kartları toplayan oyunu kazanır.
    (El sınırına gelinirse — Kısa 30, Normal 40, Uzun 60 el — kartı çok olan kazanır.)

PUANLAR (her özellik 10–99 arası; uygulamanın kendi verisinden hesaplanır)
  Bağlantı : ilişki ağındaki bağlantı sayısı (Graph'ta düğümün derecesi)
  Olay     : yer aldığı büyük olay sayısı (Event Files)
  Deneyim  : çizgi romanlarda ilk göründüğünden bu yana geçen yıl
  Şöhret   : popülerlik sırası (config.CHARACTER_POPULARITY)
  Ham değerler farklı ölçeklerde olduğu için her özellik, karakterler arasındaki SIRASINA göre
  (yüzdelik dilim) 10–99 puana çevrilir. Eşit ham değer eşit puan demektir.

KULLANILAN VERİ YAPILARI
  [QUEUE]      Her oyuncunun DESTESİ bir kuyruktur: kart ÖNDEN çekilir (dequeue), kazanılan kartlar
               SONA eklenir (enqueue). Kart oyunlarındaki deste FIFO'nun gerçek hayattaki karşılığıdır.
  [STACK]      Ortadaki YIĞIN: her elde açılan kartlar üst üste konur (push); eli kazanan yığını
               üstten başlayarak alır (pop). Ayrıca "Son Eller" günlüğü bir yığındır (en üstte en son el).
  [DICTIONARY] Kart id'si -> karakter (DataManager.characters, O(1)) ve kart id'si -> puanlar sözlüğü.
  [GRAPH]      Ezeli düşman kuralı: iki kart arasında "dusman" türünde kenar var mı? (graph.get_edge)
               Graf yönsüz olduğu için kenar iki taraf için de aynıdır; bonus bu yüzden yalnızca SEÇENE verilir.
"""

import datetime
import random
import re
from bisect import bisect_left, bisect_right

from app import config
from app.data_structures import Queue, Stack

# Özellikler: anahtar -> (ad, açıklama)
STATS = {
    "baglanti": ("Bağlantı", "İlişki ağındaki bağlantı sayısı (Graph derecesi)"),
    "olay": ("Olay", "Yer aldığı büyük olay sayısı (Event Files)"),
    "deneyim": ("Deneyim", "İlk göründüğünden bu yana geçen yıl"),
    "sohret": ("Şöhret", "Popülerlik sırası"),
}
# Deste boyutu: anahtar -> (ad, toplam kart, en fazla el). Süre dolarsa kartı çok olan kazanır.
DECK_SIZES = {"kisa": ("Kısa", 10, 30), "normal": ("Normal", 16, 40), "uzun": ("Uzun", 24, 60)}
OPPONENTS = {
    "caylak": ("Çaylak Rakip", "Özelliği rastgele seçer"),
    "usta": ("Usta Rakip", "Kartının en güçlü özelliğini seçer"),
}
ENEMY_BONUS = 10          # Ezeli düşman bonusu (puan)
PLAYER, COMPUTER = "player", "computer"


def _percentile_scores(values):
    """{id: ham değer} -> {id: 10..99 puan}. Puan, değerin bütün karakterler arasındaki sırasına göredir;
    eşit değerler eşit puan alır."""
    ordered = sorted(values.values())
    n = len(ordered)
    scores = {}
    for char_id, value in values.items():        # Sıralı listede ikili arama: O(n log n)
        below = bisect_left(ordered, value)
        equal = bisect_right(ordered, value) - below
        share = (below + (equal - 1) / 2) / max(1, n - 1)        # 0 (en düşük) .. 1 (en yüksek)
        scores[char_id] = 10 + round(89 * share)
    return scores


def card_stats(data, year=None):
    """[VERİ YAPISI: DICTIONARY] kart id -> {özellik: (puan, açıklama metni)}. Bütün değerler uygulamanın verisinden gelir."""
    year = year or datetime.date.today().year
    popularity = {char_id: rank for rank, char_id in enumerate(config.CHARACTER_POPULARITY)}
    raw = {key: {} for key in STATS}
    texts = {key: {} for key in STATS}
    for character in data.characters.all():
        char_id = character["id"]
        degree = data.graph.degree(char_id)                               # [VERİ YAPISI: GRAPH] derece
        raw["baglanti"][char_id] = degree
        texts["baglanti"][char_id] = f"{degree} bağlantı"
        events = len(data.events_for_character(char_id))
        raw["olay"][char_id] = events
        texts["olay"][char_id] = f"{events} olay"
        found = re.search(r"(19|20)\d\d", character.get("first_appearance", ""))
        first = int(found.group(0)) if found else None
        raw["deneyim"][char_id] = year - first if first else 0
        texts["deneyim"][char_id] = f"{year - first} yıl (ilk: {first})" if first else "bilinmiyor"
        rank = popularity.get(char_id)
        raw["sohret"][char_id] = len(popularity) - rank if rank is not None else 0
        texts["sohret"][char_id] = f"{rank + 1}. sırada" if rank is not None else "sıralamada yok"
    scores = {key: _percentile_scores(values) for key, values in raw.items()}
    return {char_id: {key: (scores[key][char_id], texts[key][char_id]) for key in STATS}
            for char_id in raw["baglanti"]}


class CardGame:
    """Bir Kahraman Kartları oyunu (oyuncu bilgisayara karşı)."""

    def __init__(self, data, size="normal", opponent="usta", rng=None):
        if size not in DECK_SIZES:
            raise ValueError("Geçersiz deste boyutu.")
        if opponent not in OPPONENTS:
            raise ValueError("Geçersiz rakip.")
        self.data = data
        self.size, self.opponent = size, opponent
        self.rng = rng or random.Random()
        self.stats = card_stats(data)                     # [VERİ YAPISI: DICTIONARY] kart -> puanlar
        ids = sorted(self.stats)
        self.rng.shuffle(ids)
        _name, count, self.max_rounds = DECK_SIZES[size]
        count = min(count, len(ids) - len(ids) % 2)
        self.player = Queue()                             # [VERİ YAPISI: QUEUE] oyuncunun destesi
        self.computer = Queue()                           # [VERİ YAPISI: QUEUE] bilgisayarın destesi
        for index, char_id in enumerate(ids[:count]):     # Kartlar sırayla bir ona bir buna dağıtılır
            (self.player if index % 2 == 0 else self.computer).enqueue(char_id)
        self.pot = Stack()                                # [VERİ YAPISI: STACK] ortadaki yığın (beraberlikte birikir)
        self.history = Stack(capacity=12)                 # [VERİ YAPISI: STACK] son eller (en üstte en son el)
        self.round = 0
        self.turn = PLAYER                                # Özelliği kim seçecek
        self.finished = False
        self.winner = None                                # PLAYER / COMPUTER / None (berabere)

    # ---- Bilgi ---------------------------------------------------------------
    def character(self, card):
        """[VERİ YAPISI: DICTIONARY] Kart id'sinden karakter kaydı — O(1)."""
        return self.data.characters.get(card)

    def top_cards(self):
        """Sıradaki el: (oyuncunun öndeki kartı, bilgisayarın öndeki kartı) — [QUEUE] PEEK."""
        if self.finished:
            return None, None
        return self.player.peek(), self.computer.peek()

    def is_enemy(self, card, other):
        """[VERİ YAPISI: GRAPH] İki kart arasında 'dusman' kenarı var mı?"""
        edge = self.data.graph.get_edge(card, other)
        return bool(edge) and edge["type"] == "dusman"

    def rivalry(self):
        """Sıradaki eldeki iki kart ezeli düşman mı? (Oyuncu rakibin kartını gördüğü için bunu önceden bilir.)"""
        player_card, computer_card = self.top_cards()
        return bool(player_card and computer_card) and self.is_enemy(player_card, computer_card)

    def score(self, card, other, stat, chooser=False):
        """Kartın bu eldeki puanı: (toplam, ezeli düşman bonusu). Bonus yalnızca özelliği SEÇEN karta verilir."""
        bonus = ENEMY_BONUS if chooser and self.is_enemy(card, other) else 0
        return self.stats[card][stat][0] + bonus, bonus

    def computer_choice(self):
        """Bilgisayarın seçeceği özellik. Çaylak rastgele, Usta kartının en yüksek puanlı özelliğini seçer.
        (Usta da senin kartının puanlarını bilmez; yalnızca kendi kartına bakar.)"""
        card = self.computer.peek()
        if self.opponent == "caylak":
            return self.rng.choice(list(STATS))
        return max(STATS, key=lambda stat: (self.stats[card][stat][0], stat))

    def counts(self):
        return {"player": len(self.player), "computer": len(self.computer), "pot": len(self.pot)}

    def recent(self, limit=5):
        """Son eller, EN YENİ önce (yığının üstünden alta)."""
        return list(reversed(self.history.to_list()))[:limit]

    # ---- Oynama ----------------------------------------------------------------
    def play(self, stat):
        """Bir el oynar. stat: seçilen özellik. Dönüş: elin sonucu (sözlük)."""
        if self.finished:
            raise ValueError("Oyun bitti. Yeni bir oyun başlatın.")
        if stat not in STATS:
            raise ValueError("Geçersiz özellik.")
        chooser = self.turn
        player_card = self.player.dequeue()               # [VERİ YAPISI: QUEUE] DEQUEUE: öndeki kart çekilir
        computer_card = self.computer.dequeue()
        self.round += 1
        player_score, player_bonus = self.score(player_card, computer_card, stat, chooser == PLAYER)
        computer_score, computer_bonus = self.score(computer_card, player_card, stat, chooser == COMPUTER)
        self.pot.push(player_card)                        # [VERİ YAPISI: STACK] PUSH: açılan kartlar ortaya
        self.pot.push(computer_card)
        if player_score == computer_score:
            winner = None                                 # Berabere: kartlar yığında bekler
        else:
            winner = PLAYER if player_score > computer_score else COMPUTER
        taken = []
        if winner:
            deck = self.player if winner == PLAYER else self.computer
            while not self.pot.is_empty():
                card = self.pot.pop()                     # [VERİ YAPISI: STACK] POP: yığın üstten alınır ...
                deck.enqueue(card)                        # [VERİ YAPISI: QUEUE] ENQUEUE: ... ve destenin SONUNA eklenir
                taken.append(card)
            self.turn = winner                            # Kazanan bir sonraki özelliği seçer
        result = {
            "round": self.round, "stat": stat, "chooser": chooser, "winner": winner,
            "player_card": player_card, "computer_card": computer_card,
            "player_score": player_score, "computer_score": computer_score,
            "player_bonus": player_bonus, "computer_bonus": computer_bonus,
            "taken": taken, "pot": len(self.pot),
        }
        self.history.push(result)                         # [VERİ YAPISI: STACK] son eller günlüğü
        self._check_end()
        return result

    def _check_end(self):
        player, computer = len(self.player), len(self.computer)
        if player and computer and self.round < self.max_rounds:
            return
        self.finished = True
        if player != computer:
            self.winner = PLAYER if player > computer else COMPUTER
