"""
==============================================================================
 VERİ YAPISI #4 — QUEUE (KUYRUK)  —  FIFO: First In, First Out (İlk giren ilk çıkar)
==============================================================================

NEREDE KULLANILIYOR?
  1) ARAŞTIRMA SIRASI
        app/core/data_manager.py   ->  self.research_queue = Queue()
                                       enqueue_research()  : ENQUEUE
                                       dequeue_research()  : DEQUEUE
     Kullanıcı araştırmak istediği karakterleri sıraya ekler; "Sıradakini
     araştır" dendiğinde İLK EKLENEN karakter ilk olarak araştırılır.
     Kuyruk data/db/user.json içinde kalıcı olarak saklanır.

  2) GRAPH ÜZERİNDE BFS (Genişlik Öncelikli Arama)
        app/data_structures/graph.py -> find_path(), bfs_order()
     İki karakter arasındaki en kısa bağlantı yolu bulunurken ziyaret
     edilecek düğümler bu kuyrukta bekletilir.

  2b) DEDEKTİF OYUNU — GİZLİ ŞÜPHELİ İPUÇLARI
        app/core/data_manager.py   ->  case_hint()  : DEQUEUE (sıradaki ipucu)
     İpuçları belirsizden belirgine sıralanıp kuyruğa konur; "Yeni İpucu"
     her seferinde baştakini çıkarır. Kuyruk dosyanın goal["clue_queue"]
     alanında kalıcı olarak saklanır.

  2c) OYUN SALONU — KAHRAMAN KARTLARI DESTELERİ
        app/core/card_game.py      ->  CardGame.player / CardGame.computer
     Oynanan kart destenin önünden çekilir (DEQUEUE); eli kazanan, kartları
     destesinin sonuna ekler (ENQUEUE).

  2d) OYUN SALONU — BEN KİMİM? GİZLİ KARTLARI
        app/core/who_am_i.py       ->  WhoAmIGame.deck
     Sıradaki gizli kart öndedir (peek); bilinen kart çıkar (DEQUEUE). "Pas" kartı
     destenin sonuna gönderir (DEQUEUE + ENQUEUE).

  2e) ÇİZGİ ROMAN OKUMA SIRASI
        app/core/data_manager.py   ->  self.reading_order = Queue()
     "Okunacak" yapılan çizgi roman sona eklenir (ENQUEUE); okumaya başlanınca
     sıradan çıkar (DEQUEUE). Okuyucu son sayfada "Sıradaki" çizgi romanı önerir.

  2f) OYUN SALONU — ŞEHİR SAVUNMASI: DALGA SIRASI VE ŞERİTLER
        app/core/city_defense.py   ->  CityDefenseGame.wave_queue / CityDefenseGame.lanes
     Gelecek kötüler çıkış zamanına göre kuyruktadır; zamanı gelen baştan çıkar
     (DEQUEUE) ve şeridinin sonuna girer (ENQUEUE); Lider'in çağırdığı yardakçılar
     da sona eklenir. Kötüler birbirini geçemez; kahraman kuyruğu baştan gezip önündeki
     ilk kötüye vurur, şehre ulaşan baştan çıkar (DEQUEUE). Aynı anda yenilenler kuyruk
     bir tur döndürülerek (dequeue + enqueue) çıkarılır.

  2g) GİZLİ DOOM SAYFASI — INTRO VİDEOLARI
        app/core/doom_lore.py      ->  intro_queue()          : ENQUEUE (dosya adı sırasıyla)
        app/ui/doom_intro.py       ->  DoomIntro._next_video(): DEQUEUE (sıradaki video)
     data/doom_intro klasöründeki videolar art arda oynatılır; kuyruk boşalınca sayfa açılır.

  3) Veri Yapıları sayfasındaki canlı Enqueue/Dequeue gösterimi

NASIL UYGULANDI?  BAĞLI LİSTE (linked list)
  Python listesinde list.pop(0) işlemi O(n)'dir (bütün elemanlar kayar).
  Bu yüzden kuyruğu düğümlerden (Node) oluşan bir bağlı liste ile yazdık:

        front (baş)                                  rear (son)
           │                                            │
         [Batman] ──next──> [Joker] ──next──> [Harley Quinn] ──> None
           ▲                                            ▲
       DEQUEUE buradan                         ENQUEUE buraya

    enqueue -> sona yeni düğüm bağla      : O(1)
    dequeue -> baştaki düğümü kopar       : O(1)
    peek    -> baştaki düğümün değeri     : O(1)
==============================================================================
"""


class _Node:
    """Bağlı listenin tek bir halkası: bir değer ve bir sonraki düğümün adresi."""

    __slots__ = ("value", "next")

    def __init__(self, value):
        self.value = value
        self.next = None


class Queue:
    """FIFO mantığıyla çalışan, bağlı liste tabanlı kuyruk sınıfı."""

    def __init__(self):
        self._front = None   # Kuyruğun başı (ilk çıkacak eleman)
        self._rear = None    # Kuyruğun sonu (en son eklenen eleman)
        self._size = 0

    # --------------------------------------------------------------- ENQUEUE
    def enqueue(self, item):
        """Kuyruğun SONUNA eleman ekler."""
        new_node = _Node(item)
        if self._rear is None:          # Kuyruk boşsa baş ve son aynı düğüm olur
            self._front = new_node
            self._rear = new_node
        else:
            self._rear.next = new_node  # Eski sonu yeni düğüme bağla
            self._rear = new_node       # Yeni son artık bu düğüm
        self._size += 1

    # --------------------------------------------------------------- DEQUEUE
    def dequeue(self):
        """Kuyruğun BAŞINDAKİ elemanı çıkarır ve döndürür.
        Kuyruk boşsa IndexError fırlatır (önce is_empty() ile kontrol edin)."""
        if self.is_empty():
            raise IndexError("Kuyruk boş: dequeue yapılamaz.")
        removed = self._front
        self._front = removed.next      # Baş bir sonraki düğüme kayar
        if self._front is None:         # Kuyruk boşaldıysa son da sıfırlanır
            self._rear = None
        self._size -= 1
        return removed.value

    # ------------------------------------------------------------------ PEEK
    def peek(self):
        """Baştaki elemanı ÇIKARMADAN döndürür. Boşsa None döner."""
        return None if self._front is None else self._front.value

    # ------------------------------------------------------------- Yardımcılar
    def is_empty(self):
        return self._size == 0

    def size(self):
        return self._size

    def __len__(self):
        return self._size

    def clear(self):
        self._front = None
        self._rear = None
        self._size = 0

    def to_list(self):
        """Elemanları BAŞTAN SONA doğru liste olarak döndürür (ekranda gösterim
        ve JSON'a kaydetme için). Bağlı liste düğüm düğüm gezilir: O(n)."""
        items = []
        current = self._front
        while current is not None:
            items.append(current.value)
            current = current.next
        return items

    def __iter__(self):
        return iter(self.to_list())

    def __repr__(self):
        return f"Queue(baş->son: {self.to_list()})"
