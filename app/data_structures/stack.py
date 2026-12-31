"""
==============================================================================
 VERİ YAPISI #3 — STACK (YIĞIN)  —  LIFO: Last In, First Out (Son giren ilk çıkar)
==============================================================================

NEREDE KULLANILIYOR?
  • ComicVerse karakter gezinme geçmişi
        app/core/data_manager.py   ->  self.navigation_stack = Stack(...)
        app/ui/pages/comicverse.py ->  open_related_character()  : PUSH
                                       go_back()                 : POP
    Kullanıcı Batman → Joker → Harley Quinn şeklinde gezinirse yığın:
            üst  ->  [ Joker   ]      "Geri" tuşuna basıldığında POP ile
                     [ Batman  ]      en üstteki (en son ziyaret edilen)
            alt  ->  [ ...     ]      karakter çıkarılır ve ekranda gösterilir.

  • Oyun Salonu — Kahraman Kartları
        app/core/card_game.py      ->  CardGame.pot     : ortadaki kart yığını (PUSH / POP)
                                       CardGame.history : "Son Eller" (kapasiteli yığın)

  • Okuyucuda sayfa geçmişi
        app/ui/reader_window.py    ->  ReaderWindow.jumps : sayfaya atlayınca PUSH, "Geri" POP

  • Oyun Salonu — Ben Kimim?
        app/core/who_am_i.py       ->  WhoAmIGame.asked : sorulan sorular (PUSH); "Geri Al" POP edip
                                       adayları o sorudan önceki haline döndürür

  • Oyun Salonu — Şehir Savunması
        app/core/city_defense.py   ->  CityDefenseGame.placements : kahraman yerleştirmeleri (PUSH);
                                       "Geri Al" POP edip son yerleştirileni kaldırır

  • Gizli Doom sayfası — pencere teması
        app/ui/main_window.py      ->  MainWindow.theme_stack : sayfa açılınca eski tema PUSH,
                                       sayfadan çıkınca POP edilip geri yüklenir

  • Veri Yapıları sayfasındaki canlı Push/Pop gösterimi
        app/ui/pages/data_structures_page.py

NASIL UYGULANDI?
  Python listesi kullanılır. Listenin SONU yığının ÜSTÜDÜR.
    push -> list.append()  : O(1)
    pop  -> list.pop()     : O(1)
    peek -> list[-1]       : O(1)

  Kapasite (capacity) verilirse ve yığın doluysa, yeni eleman eklenmeden önce
  EN ALTTAKİ (en eski) eleman atılır. Böylece gezinme geçmişi sınırsız büyümez.
==============================================================================
"""


class Stack:
    """LIFO mantığıyla çalışan yığın sınıfı."""

    def __init__(self, capacity=None):
        self._items = []          # Listenin sonu = yığının üstü
        self.capacity = capacity  # None ise sınırsız

    # ------------------------------------------------------------------ PUSH
    def push(self, item):
        """Yığının ÜSTÜNE eleman ekler."""
        if self.capacity is not None and len(self._items) >= self.capacity:
            self._items.pop(0)    # Kapasite doluysa en eski (en alttaki) kaydı sil
        self._items.append(item)

    # ------------------------------------------------------------------- POP
    def pop(self):
        """Yığının ÜSTÜNDEKİ elemanı çıkarır ve döndürür.
        Yığın boşsa IndexError fırlatır (önce is_empty() ile kontrol edin)."""
        if self.is_empty():
            raise IndexError("Yığın boş: pop yapılamaz.")
        return self._items.pop()

    # ------------------------------------------------------------------ PEEK
    def peek(self):
        """Üstteki elemanı ÇIKARMADAN döndürür. Boşsa None döner."""
        if self.is_empty():
            return None
        return self._items[-1]

    # ------------------------------------------------------------- Yardımcılar
    def is_empty(self):
        return len(self._items) == 0

    def size(self):
        return len(self._items)

    def __len__(self):
        return len(self._items)

    def clear(self):
        self._items.clear()

    def to_list(self):
        """Elemanları ALTTAN ÜSTE doğru liste olarak döndürür (kopya).
        Ekranda yığını göstermek ve dosyaya kaydetmek için kullanılır."""
        return list(self._items)

    def __repr__(self):
        return f"Stack(alt->üst: {self._items})"
