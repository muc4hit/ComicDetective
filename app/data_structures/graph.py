"""
==============================================================================
 VERİ YAPISI #1 — GRAPH (GRAF)
==============================================================================

NEREDE KULLANILIYOR?
  • Relationship Map sayfası           app/ui/pages/relationship_map.py
        - Düğümleri (karakterleri) ve kenarları (ilişkileri) çizer
        - Bir karaktere tıklanınca neighbors() ile bağlantıları listeler
        - "Yolu bul" ile find_path() (BFS) çalıştırır
  • ComicVerse karakter detayı          app/ui/pages/comicverse.py
        - "İlişki Ağı" bölümü neighbors() ile doldurulur
  • Dashboard                           app/ui/pages/dashboard.py
        - most_connected() ile en çok bağlantısı olan karakterler
  • Mystery Investigation › Dedektif Oyunu       app/core/data_manager.py
        - case_graph(): karakter + olay + çizgi roman düğümlü KARMA graf (aynı sınıf)
        - Bağlantı Zinciri: find_path(allowed_nodes=pano), reachable(), find_path_between() (ipucu)
  • Graf, app/core/data_manager.py içinde oluşturulur:  self.graph = RelationshipGraph()

TEMSİL ŞEKLİ: KOMŞULUK LİSTESİ (Adjacency List)
    self._adjacency = {
        "batman": { "joker": {kenar}, "robin": {kenar}, "superman": {kenar} },
        "joker":  { "batman": {kenar}, "harley-quinn": {kenar} },
        ...
    }
    • Düğüm (vertex) = karakter ID'si          ör. "batman"
    • Kenar  (edge)  = ilişki bilgisi sözlüğü  ör. {"type": "dusman", "note": "..."}

  Graf YÖNSÜZDÜR (undirected): Batman–Joker kenarı eklenince hem
  batman→joker hem joker→batman kaydı oluşur ve ikisi AYNI kenar sözlüğünü
  paylaşır. Kenarın ilk yazıldığı yön "source"/"target" alanlarında saklanır
  (ör. "akıl hocası" ilişkisinde kimin kime hocalık ettiğini bilmek için).

NEDEN KOMŞULUK LİSTESİ?  (Komşuluk matrisi yerine)
  Karakter sayısı n ise matris n×n yer kaplar; oysa her karakterin sadece
  birkaç ilişkisi vardır (seyrek graf). Komşuluk listesi sadece var olan
  kenarları saklar: O(n + e) bellek.

İŞLEM KARMAŞIKLIKLARI
    add_node / has_node                 O(1)
    add_edge / has_edge / remove_edge   O(1)
    neighbors(düğüm)                    O(derece)
    remove_node(düğüm)                  O(derece)
    find_path (BFS)                     O(n + e)
==============================================================================
"""

from app.data_structures.queue import Queue


class RelationshipGraph:
    """Karakter ilişkilerini tutan yönsüz, etiketli graf."""

    def __init__(self):
        # ANA YAPI: düğüm -> {komşu düğüm -> kenar bilgisi}
        self._adjacency = {}

    # =================================================================
    # DÜĞÜM (NODE) İŞLEMLERİ
    # =================================================================
    def add_node(self, node):
        """Grafa yeni bir düğüm (karakter) ekler. Zaten varsa bir şey yapmaz."""
        if node not in self._adjacency:
            self._adjacency[node] = {}

    def remove_node(self, node):
        """Düğümü ve ona bağlı BÜTÜN kenarları siler."""
        if node not in self._adjacency:
            return
        for neighbor in list(self._adjacency[node].keys()):
            del self._adjacency[neighbor][node]   # Komşunun listesinden de çıkar
        del self._adjacency[node]

    def has_node(self, node):
        return node in self._adjacency

    def nodes(self):
        return list(self._adjacency.keys())

    def node_count(self):
        return len(self._adjacency)

    # =================================================================
    # KENAR (EDGE) İŞLEMLERİ
    # =================================================================
    def add_edge(self, source, target, rel_type, note="", builtin=False):
        """İki düğüm arasına ilişki (kenar) ekler. Düğümler yoksa oluşturulur.
        Aynı iki düğüm arasında zaten kenar varsa False döner."""
        if source == target:
            raise ValueError("Bir karakter kendisiyle ilişkilendirilemez.")
        self.add_node(source)
        self.add_node(target)
        if target in self._adjacency[source]:
            return False
        edge = {
            "source": source,
            "target": target,
            "type": rel_type,
            "note": note,
            "builtin": builtin,
        }
        # Yönsüz graf: kenar iki tarafa da (aynı sözlük nesnesiyle) yazılır
        self._adjacency[source][target] = edge
        self._adjacency[target][source] = edge
        return True

    def remove_edge(self, a, b):
        """İki düğüm arasındaki kenarı siler. Kenar yoksa False döner."""
        if not self.has_edge(a, b):
            return False
        del self._adjacency[a][b]
        del self._adjacency[b][a]
        return True

    def has_edge(self, a, b):
        return a in self._adjacency and b in self._adjacency[a]

    def get_edge(self, a, b):
        """İki düğüm arasındaki kenar bilgisini döndürür (yoksa None)."""
        if not self.has_edge(a, b):
            return None
        return self._adjacency[a][b]

    def neighbors(self, node):
        """Bir düğümün komşularını [(komşu, kenar), ...] olarak döndürür.
        Relationship Map'te bir karaktere tıklandığında bu fonksiyon çağrılır."""
        if node not in self._adjacency:
            return []
        return list(self._adjacency[node].items())

    def degree(self, node):
        """Bir düğümün kaç bağlantısı olduğunu döndürür."""
        return len(self._adjacency.get(node, {}))

    def edges(self):
        """Her kenarı BİR KEZ döndürür (yönsüz grafta iki kayıt aynı kenardır)."""
        result = []
        for node, links in self._adjacency.items():
            for edge in links.values():
                if edge["source"] == node:   # Sadece kaynak tarafında say
                    result.append(edge)
        return result

    def edge_count(self):
        return len(self.edges())

    # =================================================================
    # ARAMA ALGORİTMALARI
    # =================================================================
    def find_path(self, start, goal, allowed_types=None, allowed_nodes=None):
        """İki karakter arasındaki EN KISA bağlantı yolunu BFS ile bulur.

        BFS (Breadth-First Search / Genişlik Öncelikli Arama):
          1. Başlangıç düğümü kuyruğa (Queue) eklenir.
          2. Kuyruktan bir düğüm çıkarılır (dequeue), komşularına bakılır.
          3. Daha önce ziyaret edilmemiş her komşu kuyruğa eklenir (enqueue)
             ve "nereden gelindiği" (parent) kaydedilir.
          4. Hedefe ulaşıldığında parent kayıtları geriye doğru izlenerek yol
             oluşturulur. BFS katman katman ilerlediği için bulunan yol en
             az adımlı (en kısa) yoldur.

        allowed_types: Sadece bu ilişki türleri üzerinden ilerle (ör. {"dost"}).
                       None ise bütün ilişki türleri kullanılır.
        allowed_nodes: Verilirse yalnızca bu düğümlerden geçilebilir (ör. Bağlantı Vakasında
                       yalnızca panoya iğnelenmiş karakterler). None ise bütün düğümler.
        Dönüş: ["joker", "batman", "superman"] gibi bir liste ya da yol yoksa None.
        """
        if start not in self._adjacency or goal not in self._adjacency:
            return None
        if start == goal:
            return [start]

        visited = {start}
        parent = {start: None}
        queue = Queue()               # Kendi yazdığımız Queue sınıfı
        queue.enqueue(start)

        while not queue.is_empty():
            current = queue.dequeue()
            for neighbor, edge in self._adjacency[current].items():
                if neighbor in visited:
                    continue
                if allowed_types and edge["type"] not in allowed_types:
                    continue
                if allowed_nodes is not None and neighbor != goal and neighbor not in allowed_nodes:
                    continue
                visited.add(neighbor)
                parent[neighbor] = current
                if neighbor == goal:
                    return self._build_path(parent, goal)
                queue.enqueue(neighbor)
        return None   # Kuyruk bitti, hedefe ulaşılamadı: bağlantı yok

    def reachable(self, start, allowed_nodes=None):
        """start'tan (dolaylı da olsa) ulaşılabilen bütün düğümler — BFS ile.
        allowed_nodes verilirse yalnızca o düğümlerin üzerinden ilerlenir."""
        if start not in self._adjacency:
            return set()
        seen = {start}
        queue = Queue()
        queue.enqueue(start)
        while not queue.is_empty():
            current = queue.dequeue()
            for neighbor in self._adjacency[current]:
                if neighbor in seen or (allowed_nodes is not None and neighbor not in allowed_nodes):
                    continue
                seen.add(neighbor)
                queue.enqueue(neighbor)
        return seen

    def find_path_between(self, starts, goals):
        """ÇOK KAYNAKLI BFS: 'starts' grubundaki HERHANGİ bir düğümden 'goals' grubundaki
        herhangi bir düğüme giden en kısa yol. Bütün başlangıçlar kuyruğa birlikte konur;
        böylece BFS hepsinden aynı anda katman katman yayılır.
        Bağlantı Vakasında ipucu için kullanılır: başlangıç tarafındaki kanıtlardan hedef
        tarafındaki kanıtlara giden en kısa yolun üzerindeki ilk eksik karakter önerilir."""
        goals = set(goals)
        queue = Queue()
        parent = {}
        for node in starts:
            if node in self._adjacency and node not in parent:
                parent[node] = None
                queue.enqueue(node)
        while not queue.is_empty():
            current = queue.dequeue()
            if current in goals:
                return self._build_path(parent, current)
            for neighbor in self._adjacency[current]:
                if neighbor not in parent:
                    parent[neighbor] = current
                    queue.enqueue(neighbor)
        return None

    @staticmethod
    def _build_path(parent, goal):
        """parent sözlüğünü hedeften başlangıca doğru izleyip yolu çıkarır."""
        path = []
        node = goal
        while node is not None:
            path.append(node)
            node = parent[node]
        path.reverse()
        return path

    def is_connected(self, a, b, allowed_types=None):
        """İki karakter arasında (dolaylı da olsa) bağlantı var mı?"""
        return self.find_path(a, b, allowed_types) is not None

    def bfs_order(self, start):
        """BFS'in düğümleri hangi sırayla ve hangi seviyede ziyaret ettiğini
        döndürür: [(düğüm, seviye), ...]. Veri Yapıları sayfasında gösterim için."""
        if start not in self._adjacency:
            return []
        order = []
        level = {start: 0}
        queue = Queue()
        queue.enqueue(start)
        while not queue.is_empty():
            current = queue.dequeue()
            order.append((current, level[current]))
            for neighbor in self._adjacency[current]:
                if neighbor not in level:
                    level[neighbor] = level[current] + 1
                    queue.enqueue(neighbor)
        return order

    def most_connected(self, limit=5):
        """En çok bağlantısı olan düğümleri [(düğüm, derece), ...] döndürür."""
        ranking = [(node, len(links)) for node, links in self._adjacency.items()]
        ranking.sort(key=lambda pair: (-pair[1], pair[0]))
        return ranking[:limit]

    def __repr__(self):
        return f"RelationshipGraph({self.node_count()} düğüm, {self.edge_count()} kenar)"
