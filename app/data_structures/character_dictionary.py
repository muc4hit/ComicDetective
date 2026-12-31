"""
==============================================================================
 VERİ YAPISI #2 — DICTIONARY (SÖZLÜK / HASH TABLE)
==============================================================================

NEREDE KULLANILIYOR?
  • ComicVerse karakter ansiklopedisi
        app/core/data_manager.py   ->  self.characters = CharacterDictionary()
        app/ui/pages/comicverse.py ->  kartlar, arama, filtre, detay ekranı
  • Uygulamanın her yerinde karakter ID'sinden karakter bilgisine ulaşmak
    için (Relationship Map, Dashboard, Veri Yapıları sayfası...)

NASIL UYGULANDI?
  Python'un dict tipi bir HASH TABLE'dır: anahtar bir hash fonksiyonundan
  geçirilir ve değerin bellekteki yeri doğrudan hesaplanır. Bu yüzden
  ID ile arama listeyi baştan sona taramaz; ortalama O(1) sürer.

  Bu sınıf ÜÇ sözlük kullanır:

    1) _characters      ANA SÖZLÜK      ID  -> karakter kaydı
         {"batman": {"name": "Batman", "universe": "DC", "powers": [...], ...}}

    2) _name_index      İKİNCİL İNDEKS  sadeleştirilmiş ad -> ID
         {"batman": "batman", "spider-man": "spider-man", "iron man": "iron-man"}
         Böylece "isimle bul" işlemi de O(1) olur ve aynı isimde iki karakter
         eklenmesi engellenir.

    3) _universe_index  GRUP İNDEKSİ    evren -> {ID kümesi}
         {"Marvel": {"thor", "hulk", ...}, "DC": {"batman", ...}}
         Evrene göre filtreleme ve Dashboard sayımları için.

İŞLEM KARMAŞIKLIKLARI (ortalama)
    add / get / remove / contains / get_by_name     O(1)
    search (metin içinde arama)                     O(n)  (bütün kayıtlar gezilir)
==============================================================================
"""

from app.core.text_utils import normalize_text, slugify


class CharacterDictionary:
    """Karakterleri ID üzerinden saklayan sözlük tabanlı ansiklopedi."""

    def __init__(self):
        self._characters = {}       # 1) ID -> karakter
        self._name_index = {}       # 2) normalize ad -> ID
        self._universe_index = {}   # 3) evren -> set(ID)

    # =================================================================
    # TEMEL İŞLEMLER
    # =================================================================
    def add(self, character):
        """Sözlüğe yeni karakter ekler.
        Aynı ID veya aynı isimde karakter varsa hata fırlatır."""
        char_id = character.get("id")
        name = character.get("name", "")
        if not char_id or not name:
            raise ValueError("Karakterin 'id' ve 'name' alanları zorunludur.")
        if char_id in self._characters:
            raise KeyError(f"'{char_id}' ID'li karakter zaten var.")
        name_key = normalize_text(name)
        if name_key in self._name_index:
            raise ValueError(f"'{name}' adında bir karakter zaten var.")

        self._characters[char_id] = character                 # O(1)
        self._name_index[name_key] = char_id                  # O(1)
        universe = character.get("universe", "Diğer")
        self._universe_index.setdefault(universe, set()).add(char_id)

    def get(self, char_id):
        """ID ile karakteri döndürür (yoksa None).  ORTALAMA O(1)"""
        return self._characters.get(char_id)

    def get_by_name(self, name):
        """İsimle karakteri döndürür: önce isim indeksinden ID bulunur,
        sonra ana sözlükten kayıt alınır. İki O(1) erişim."""
        char_id = self._name_index.get(normalize_text(name))
        return self._characters.get(char_id) if char_id else None

    def update(self, char_id, new_values):
        """Karakterin alanlarını günceller; isim/evren değişirse indeksleri de
        günceller. Güncellenmiş kaydı döndürür."""
        character = self._characters.get(char_id)
        if character is None:
            raise KeyError(f"'{char_id}' ID'li karakter bulunamadı.")

        new_name = new_values.get("name", character["name"])
        old_key, new_key = normalize_text(character["name"]), normalize_text(new_name)
        if new_key != old_key:
            if new_key in self._name_index:
                raise ValueError(f"'{new_name}' adında bir karakter zaten var.")
            del self._name_index[old_key]
            self._name_index[new_key] = char_id

        old_universe = character.get("universe", "Diğer")
        new_universe = new_values.get("universe", old_universe)
        if new_universe != old_universe:
            self._universe_index.get(old_universe, set()).discard(char_id)
            self._universe_index.setdefault(new_universe, set()).add(char_id)

        character.update(new_values)
        character["id"] = char_id   # ID asla değişmez
        return character

    def remove(self, char_id):
        """Karakteri ve indekslerdeki kayıtlarını siler. Silinen kaydı döndürür."""
        character = self._characters.pop(char_id, None)
        if character is None:
            return None
        self._name_index.pop(normalize_text(character["name"]), None)
        self._universe_index.get(character.get("universe", "Diğer"), set()).discard(char_id)
        return character

    def contains(self, char_id):
        return char_id in self._characters

    def __contains__(self, char_id):
        return char_id in self._characters

    def __len__(self):
        return len(self._characters)

    # =================================================================
    # LİSTELEME, FİLTRELEME, ARAMA
    # =================================================================
    def all(self):
        """Bütün karakterleri isme göre sıralı döndürür."""
        return sorted(self._characters.values(), key=lambda c: normalize_text(c["name"]))

    def ids(self):
        return list(self._characters.keys())

    def ids_in_universe(self, universe):
        """Evren indeksinden ilgili ID kümesini döndürür.  O(1)"""
        return set(self._universe_index.get(universe, set()))

    def count_by_universe(self):
        """{'Marvel': 16, 'DC': 13, ...} — Dashboard istatistikleri için."""
        return {u: len(ids) for u, ids in self._universe_index.items() if ids}

    def search(self, query="", universe=None):
        """Ad, gerçek ad, takım ve güçler içinde arama yapar; evrene göre süzer.
        Evren seçildiyse önce evren indeksi kullanılır, sadece o evrenin
        karakterleri gezilir."""
        q = normalize_text(query)
        if universe:
            candidates = [self._characters[i] for i in self._universe_index.get(universe, set())]
        else:
            candidates = list(self._characters.values())

        results = []
        for character in candidates:
            if not q:
                results.append(character)
                continue
            searchable = " ".join([
                character.get("name", ""),
                character.get("real_name", ""),
                character.get("team", ""),
                character.get("publisher", ""),
                " ".join(character.get("powers", [])),
            ])
            if q in normalize_text(searchable):
                results.append(character)
        results.sort(key=lambda c: normalize_text(c["name"]))
        return results

    def make_unique_id(self, name):
        """İsimden benzersiz bir ID üretir: 'Kara Şövalye' -> 'kara-sovalye',
        zaten varsa 'kara-sovalye-2' ..."""
        base = slugify(name)
        candidate, number = base, 2
        while candidate in self._characters:
            candidate = f"{base}-{number}"
            number += 1
        return candidate
