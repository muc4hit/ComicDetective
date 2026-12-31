# ComicDetective — Mimari ve Geliştirme Planı

## 1. Katmanlar

Uygulama üç katmandan oluşur. Her katman yalnızca altındaki katmanı kullanır:

```
┌─────────────────────────────────────────────────────────────┐
│  ARAYÜZ (app/ui)                                            │
│  main_window.py  → oda ↔ bölüm geçişleri (kamera uçuşu), Esc │
│  office.py       → 3B oda, uçuş, bölüm sahnesi, büyüteç      │
│  pages/*.py      → odadaki her eşya bir bölüm               │
│  dialogs/*.py    → formlar (karakter, çizgi roman, olay,     │
│                    araştırma dosyası)                       │
│  reader_window.py→ çizgi roman okuyucu penceresi            │
└──────────────────────────┬──────────────────────────────────┘
                           │  self.data.<işlem>()
┌──────────────────────────▼──────────────────────────────────┐
│  ÇEKİRDEK (app/core)                                        │
│  data_manager.py → VERİ MERKEZİ: 4 veri yapısının örnekleri  │
│  storage.py      → JSON okuma/yazma (güvenli yazma)          │
│  validators.py   → form ve dosya kontrolleri                │
│  images.py       → görseller, yer tutucu kapaklar, ikonlar   │
│  world_map.py    → dünya haritası: izdüşüm, yerler, çizim,   │
│                    karakterleri yerlerinin etrafına dizme    │
│  card_game.py    → Oyun Salonu: Kahraman Kartları kuralları  │
│                    (desteler Queue, yığın Stack)            │
│  who_am_i.py     → Oyun Salonu: Ben Kimim? kuralları         │
│                    (soru dizini Dictionary, ilişki soruları │
│                    Graph, gizli kartlar Queue, sorular Stack)│
│  city_defense.py → Oyun Salonu: Şehir Savunması kuralları    │
│                    (dalga sırası ve şeritler Queue, savaş   │
│                    alanı Dictionary, taraflar Graph, Geri   │
│                    Al Stack)                                 │
│  doom_lore.py    → Gizli Doom sayfası: glitch yazısı, intro  │
│                    kuyruğu (Queue), bilgi sözlükleri, Doom'un│
│                    ağı (Graph)                               │
│  comic_reader.py → PDF / görsel sayfa okuma motoru           │
│  library.py      → yükleme, kopyalama, kapak, klasör sistemi │
│  backup.py       → .zip yedek alma / kontrol / geri yükleme, │
│                    otomatik güvenlik yedeği, sıfırlama       │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│  VERİ YAPILARI (app/data_structures)  — dersin odak noktası │
│  graph.py                → RelationshipGraph                │
│  character_dictionary.py → CharacterDictionary              │
│  stack.py                → Stack                            │
│  queue.py                → Queue (bağlı liste)              │
└─────────────────────────────────────────────────────────────┘
```

Veri yapıları dosyaları arayüzden tamamen bağımsızdır; tek başlarına test edilebilir
(`tests/test_data_structures.py`).

## 2. Veri yapılarının kullanım haritası

| Veri yapısı | Sınıf | Örneği nerede oluşturulur | Hangi özellik kullanır |
|---|---|---|---|
| Graph | `RelationshipGraph` | `DataManager.graph` | Relationship Map (çizim, komşular, BFS yolu, ilişki ekle/sil), karakter detayındaki ilişki ağı, Dashboard'daki "en çok bağlantılı" listesi, **Mystery Investigation ipuçları** (`investigation_context` → komşular), **kanıt bağlantı yolları** (`evidence_items` → BFS), **dedektif analizi** (`investigation_insights` → panodaki karakterlerin ortak komşuları), **Hızlı Başlat** (`most_connected` → derece) ve **Dedektif Oyunu** (`case_graph` → karakter + olay + çizgi roman düğümlü KARMA graf; Bağlantı Zinciri: `bfs_order` ile zorluk kadar uzak hedef, `goal_status` → `find_path(allowed_nodes=pano)` ve `reachable`, ipucu → çok kaynaklı BFS `find_path_between`; Ortak Bağlantı → ortak komşular; Gizli Şüpheli ipuçları → ilişki kenarları) |
| Dictionary | `CharacterDictionary` | `DataManager.characters` | ComicVerse kartları, arama ve filtre, detay ekranı, isimle arama (çizgi roman/olay formlarındaki karakter adları, kanıt seçici), Dashboard evren dağılımı (evren indeksi) |
| Dictionary (Python `dict`) | anahtar → kayıt | `DataManager.comics`, `.events`, `user["ratings"]`, `user["notes"]` | Çizgi roman/olay kayıtlarına id ile O(1) erişim; **My Collection** puanları (`comic_id → yıldız`) ve kişisel notları (`"comic:<id>"` / `"character:<id>"` → not) |
| Stack | `Stack` | `DataManager.navigation_stack` | ComicVerse gezinme geçmişi: `open_related_character()` → **push**, `go_back()` → **pop** |
| Stack | `Stack` | `DataManager.investigation_history` | Tamamlanan araştırma dosyaları: `complete_investigation()` → **push**, `reopen_last_completed()` → **pop**, `last_completed()` → **peek**; silmede yardımcı yığınla ortadan çıkarma (`_remove_from_history`). `user.json`'da kalıcı |
| Stack | `Stack` | `CardGame.pot`, `CardGame.history` | **Oyun Salonu — Kahraman Kartları:** her elde açılan iki kart ortadaki yığına **push**; beraberlikte birikir, eli kazanan üstten **pop** edip destesine ekler. "Son Eller" kapasiteli bir yığındır (en yeni üstte) |
| Queue | `Queue` | `CardGame.player`, `CardGame.computer` | **Oyun Salonu:** oyuncu desteleri. Oynanan kart önden **dequeue**, kazanılan kartlar sona **enqueue** (kart destesinin birebir karşılığı) |
| Dictionary (Python `dict`) | soru id → {metin, kategori, EVET kümesi} | `WhoAmIGame.questions` (`build_questions`) | **Oyun Salonu — Ben Kimim?:** soru kataloğu bir **ters dizin**dir; cevap EVET ise adaylar `∩`, HAYIR ise `−` ile tek adımda süzülür. Yalnızca havuzu gerçekten bölen sorular eklenir |
| Graph | `RelationshipGraph` | `DataManager.graph` | **Ben Kimim?** ilişki soruları: "X ile bağlantın var mı?" (`neighbors`), "X senin düşmanın mı?" (kenar türü `dusman`), "en az N bağlantın var mı?" (`degree`) |
| Queue | `Queue` | `WhoAmIGame.deck` | **Ben Kimim?** gizli kartları: sıradaki kart **peek**, bilinen/pes edilen kart **dequeue**, **Pas** = dequeue + enqueue (kart sona gider, sırası gelince en baştan sorulur) |
| Stack | `Stack` | `WhoAmIGame.asked` | **Ben Kimim?** sorulan sorular (en yeni üstte, aday kümesinin o andaki kopyasıyla). **Geri Al** = **pop** + adayları geri yükleme; yanlış tahmin kaydı geri alınamaz |
| Queue | `Queue` | `CityDefenseGame.wave_queue` | **Oyun Salonu — Şehir Savunması, dalga sırası:** gelecek bütün kötüler çıkış zamanına göre sıralı; zamanı gelen baştan **dequeue** edilip şeridine girer. "Sıradaki Kötüler" listesi kuyruğun başıdır (`upcoming`) |
| Queue | `Queue` × 5 | `CityDefenseGame.lanes` | **Şehir Savunması, şeritler:** yeni gelen kötü (ve Lider'in çağırdığı yardakçılar) sona **enqueue**; kötüler birbirini geçemez (sıra korunur); kahraman kuyruğu baştan gezip önündeki ilk kötüye vurur; şehre ulaşan baştaki kötü **dequeue**; aynı anda yenilenler kuyruk bir tur **döndürülerek** (dequeue + yaşayanı yeniden enqueue) çıkarılır |
| Dictionary (Python `dict`) | `(şerit, kare)` → kahraman | `CityDefenseGame.grid`, `.stats` | **Şehir Savunması:** karenin dolu olup olmadığı O(1); karakter id → hasar/can/maliyet/hız/rol/tip (kart puanları ve güçlerden); `HERO_ROLES` / `VILLAIN_KINDS`: rol/tip adı → katsayılar |
| Graph | `RelationshipGraph` | `DataManager.graph` | **Şehir Savunması:** kahraman/kötü ayrımı (`character_sides`: takım + `dusman` kenarları), kadro seçimi (gelecek kötülerin düşmanları önce) ve ezeli düşmana 2 kat hasar (`get_edge`) |
| Stack | `Stack` | `CityDefenseGame.placements` | **Şehir Savunması:** yerleştirme geçmişi; **Geri Al** = **pop** (yenilmiş kahramanın kaydı atlanır), enerjinin yarısı iade |
| Stack | `Stack` | `ReaderWindow.jumps` | **Okuyucuda sayfa geçmişi:** sayfaya atlayınca (sayfa kutusu, kaydırıcı, Home/End) bulunulan sayfa **push**; "Geri: sayfa N" / Backspace **pop**, düğmedeki sayfa **peek**. Tek sayfa çevirmek atlama sayılmaz; kapasite 50 |
| Queue | `Queue` | `DataManager.reading_order` | **Okuma sırası:** "Okunacak" = **enqueue**; okumaya başlanınca / okununca / listeden çıkarılınca `_sync_reading_order` ile sıradan çıkar (baştaysa **dequeue**, ortadaysa bir tur döndürme). `reading_queue()` ve `next_to_read()` kuyruk sırasını kullanır; okuyucu son sayfada "Sıradaki" önerir. `user.json → reading_order`'da kalıcı (eski veride "Okunacak" kayıtlar ekleme zamanına göre sıraya alınır) |
| Queue | `Queue` | `DoomIntro.queue` (`doom_lore.intro_queue`) | **Gizli Doom sayfası, intro:** `data/doom_intro` klasöründeki videolar doğal dosya adı sırasıyla **enqueue**; biri bitince baştaki **dequeue** edilip oynatılır, kuyruk boşalınca sayfa açılır |
| Stack | `Stack` | `MainWindow.theme_stack` | **Gizli Doom sayfası, tema:** sayfa açılınca geçerli tema **push** edilip Doom kalesi teması uygulanır; başka sayfaya geçince (veya sayfalar yeniden kurulurken) **pop** edilip geri yüklenir |
| Graph | `RelationshipGraph` | `DataManager.graph` | **Doom'un Ağı:** `neighbors("doctor-doom")` kanon komşuları Doom'un çevresine çizilir (`doom_lore.doom_network`) |
| Dictionary (Python `dict`) | başlık / yıl → bilgi | `doom_lore.FILM_INFO`, `DOOM_FILE`, `FILM_CAST`, `TIMELINE`, `READ_FOR_YEAR` | **Doom sayfası:** kartlar sözlükten satır satır kurulur; zaman çizelgesi ayrıntısı ve okuma önerisi yıla göre O(1) |
| Queue | `Queue` | `DataManager.research_queue` | Araştırma sırası (karakter **ve olay**): `enqueue_research()` / `dequeue_research()` / `investigate_next_in_queue()`; silinen kaydı sıradan çıkarma (`_remove_from_queue`: bir tur dequeue + enqueue); ayrıca `graph.find_path()` içindeki BFS |
| Queue | `Queue` | `Shelf.pending` (`app/ui/props.py`), `Sheet.waiting` (`sheet.py`), `CardCarousel.ready` (`carousel.py`), `Backstage.waiting` (`warmup.py`) | **Akıcı açılış:** raftaki kitaplar ve kâğıtlardaki portreler ekrandaki sırayla **enqueue**; her adımda birkaç ms boyunca baştan **dequeue** edilip çizilir, sonra sıra pencereye verilir (arayüz donmaz). Kartotekte yan iş parçacığının çizdiği kartlar arayüze kuyrukla geçer. `Backstage`: odaya bakılırken bölümler sırayla arka planda hazırlanır, tıklanan bölüm sırasını beklemez |
| Dictionary (Python `dict`) | anahtar → görsel / parça | `images._pil_cache` + `data/cache`, `CallbackSet` (`app/ui/performance.py`) | **Hız:** küçültülmüş görsel O(1) ile bellekten, yoksa diskten gelir; arayüz parçalarının kayıt defteri liste yerine sözlüktür, n parçayı silmek O(n²) yerine O(n) sürer |

Koddaki her kullanım `[VERİ YAPISI: ...]` yorumuyla işaretlidir.

## 3. Klasör yapısı

```
ComicDetective/
├── main.py                     Programı başlatır
├── requirements.txt            Gerekli paketler
├── ComicDetective.exe          Kurulumsuz çalışan hazır program (parçaları _internal klasöründe)
├── assets/fonts/               Yazı tipleri ve lisansları (OFL)
├── assets/comicdetective.ico   Program simgesi (yoksa program kendisi çizer)
├── docs/ARCHITECTURE.md        Bu dosya
├── app/
│   ├── config.py               Klasörler, renkler, yazı tipleri, ilişki türleri
│   ├── data_structures/        4 veri yapısı (Graph, Dictionary, Stack, Queue)
│   ├── core/                   Veri yönetimi, depolama, doğrulama, görseller
│   └── ui/                     Ana pencere, sayfalar, formlar
├── data/
│   ├── seed/                   Hazır veriler (SADECE OKUNUR)
│   │   ├── characters.json     81 karakter (41 Marvel, 38 DC, 2 diğer); her birinin `home` konumu
│   │   ├── places.json         44 harita konumu (gerçek şehir/ülke, kurgusal yer, gezegen)
│   │   ├── world_map.json      Ülke sınırları (Natural Earth 1:110m, kamu malı)
│   │   ├── relationships.json  382 ilişki (kanon)
│   │   ├── comics.json         22 yer tutucu çizgi roman kaydı (10 Marvel, 12 DC; dosyasız)
│   │   └── events.json         39 hazır olay (Event Files)
│   ├── db/                     Kullanıcı verileri (program otomatik oluşturur)
│   │   ├── characters.json     Kullanıcının eklediği karakterler
│   │   ├── relationships.json  Kullanıcının eklediği ilişkiler
│   │   ├── comics.json         Kullanıcının yüklediği çizgi romanların bilgileri
│   │   ├── events.json         Kullanıcının eklediği olaylar
│   │   └── user.json           Favoriler, araştırma sırası, okuma geçmişi, araştırma dosyaları,
│   │                           tamamlanan dosyalar yığını, puanlar, kişisel notlar, ayarlar,
│   │                           Oyun Salonu skorları ("games"), okuma sırası ("reading_order")
│   ├── images/characters/      Kullanıcının seçtiği karakter görselleri (<id>.png)
│   ├── images/covers/          Hazır çizgi roman kayıtlarına verilen kişisel kapaklar (<id>.png)
│   ├── library/builtin/<id>/   Her hazır kaydın klasörü: içine konan PDF/görseller kayda bağlanır
│   ├── library/builtin/        Örnek kütüphane: sizin bıraktığınız diğer dosyalar
│   ├── library/uploads/<id>/   Kullanıcı yüklemeleri (comic.pdf veya pages/, cover.png)
│   ├── cache/                  Küçültülmüş görsel kopyaları (program kendi üretir; silinebilir)
│   ├── backups/                Otomatik güvenlik yedekleri (son 5 .zip)
│   └── logs/app.log            Hata günlüğü
└── tests/                      Birim testleri + uçtan uca arayüz testi (test_ui_smoke.py)
```

### Hazır veri / kullanıcı verisi ayrımı
* `data/seed` içindeki kayıtlar **hazır** kayıtlardır (`builtin: true`). Düzenlenemez, silinemez.
* Kullanıcının oluşturduğu her şey `data/db` içine yazılır (`builtin: false`).
* Program açılırken ikisi birleştirilir. Böylece hazır veriler güncellense bile kullanıcı verisi kaybolmaz.

### Hata dayanıklılığı
* JSON önce `.tmp` dosyasına yazılır, sonra asıl dosyanın yerine konur (yarım yazma olmaz).
* Bozuk JSON dosyası silinmez; `.bozuk` uzantısıyla yedeklenir, kullanıcı uyarılır, program açılır.
* Görsel dosyaları Pillow ile doğrulanır; bozuk dosya kabul edilmez.
* Arayüzdeki beklenmeyen hatalar programı kapatmaz: günlüğe yazılır ve mesaj kutusu gösterilir.

## 4. Teknik kararlar

| Konu | Karar | Neden |
|---|---|---|
| Graf kütüphanesi | NetworkX yerine kendi `RelationshipGraph` sınıfımız | Ders, veri yapısının gerçekten uygulanmasını istiyor; komşuluk listesi ve BFS kodda açıkça görünüyor |
| Yerleşim algoritması (1.7.0) | **Coğrafi yerleşim:** her karakter `home` konumunun iğnesine bağlı; aynı yerdekiler iğnenin etrafına halkalar hâlinde dizilir, sonra kısa bir itme/yay benzetimiyle (`world_map.spread_layout`, ızgara ile komşu arama) üst üste binmeleri giderilir | Karakterin yeri anlamlı (Wolverine Kanada'da, Doom Latveria'da). Ayırma piksel cinsinden yapıldığı için her yakınlaştırma düzeyinde ayrı hesaplanıp önbelleğe alınır: yakınlaşınca kümeler iğnelerine doğru toplanır. Eski Fruchterman–Reingold kodu (`graph_layout.py`) kaldırıldı |
| Dünya haritası | Natural Earth 1:110m ülke sınırları (kamu malı) JSON'a çevrilip programa eklendi; Miller izdüşümü; zemin Pillow ile çizilir (2× örneklenmiş kara maskesi, nokta dokusu, kıyı ışıması, enlem/boylam çizgileri), görünüm değişmedikçe önbellekten gelir | İnternet ve ek paket gerekmez, telif sorunu yok. Marvel (kırmızı), DC (mavi), Tümü (altın), Diğer (mor) temaları; gezegenler haritanın üstündeki uzay şeridinde. Zemin yan iş parçacığında ve ekrandan biraz büyük çizilip saklanır (`flat_map.Ground`): sürüklerken ondan kesilir, yakınlaşırken gerilir (~60 kare/sn), net hâli arkadan gelir |
| Kuyruk | Bağlı liste | `list.pop(0)` O(n); bağlı listede dequeue O(1) |
| Veri saklama | JSON | Okunabilir, dosyalar açılıp incelenebilir; bu veri boyutu için SQLite gerekmiyor |
| Karakter görselleri | Programla çizilen siluetli portreler; kullanıcı ComicVerse › **Görsel Ekle** ile kendi görselini yükler | Telif sorunu yok; internetten görsel indirilmez. Görsel Pillow ile doğrulanıp `data/images/characters/<id>.png` olarak kopyalanır. Hazır karakterin kaydı değişmez, yalnızca görseli eklenir/kaldırılır |
| Çizgi roman kapakları | Tasarlanmış yer tutucu kapaklar; Comic Library › **Kapağı Değiştir** | Hazır kayıtların kapağı `data/images/covers/<id>.png` (kişisel kapak) olarak saklanır, kaydın kendisine dokunulmaz; kullanıcı yüklemelerinde kapak kendi klasörüne yazılır |
| Bölüm geçişi | Sayfalar önbellekte; odadan bölüme geçerken önceden çizilmiş 12 uçuş karesi pencerenin üstünde oynatılır (`Flight`), kareler arka planda açılır; bölümden bölüme doğrudan geçişte karanlık bir perde ~0,2 sn'de çekilir | Tkinter'da 3B yok; hazır kareler gerçek bir kamera hareketi gibi görünür ve tıklandığı an başlar |
| Animasyon motoru | `app/ui/animation.py`: `Tween` (zamana bağlı, `after()` ile ~60 fps), `Loop` (sürekli efektler), easing fonksiyonları | Ek paket gerekmez. Süre saatten hesaplanır: yavaş bilgisayarda kare atlanır ama animasyon uzamaz; widget kapanınca kendiliğinden durur. Settings'ten kapatılabilir |
| Karakter girişi | `CharacterIntro` (`app/ui/intro.py`): tam pencere `tk.Canvas`, sahneler bir **Queue**'da | Video dosyası yerine her karakter için o an çizilir (telif/dosya sorunu yok). Sahneler başlama sırasıyla kuyruğa girer, zamanı gelen baştan çekilir (FIFO). Profil sayfası, animasyonun **durgun anında** perde arkasında kurulur: perde kalkınca hazırdır; tıklamayla atlanabilir |
| Harita efektleri | Kavisli kenarlar, RGBA ışık haleleri (önbellekli), nabız halkası, akan noktalar, yolun adım adım çizimi, yerleşim değişiminde kayma | 81 düğümde tam çizim ≈20 ms, efekt karesi ≈0,1 ms (yalnızca halka ve noktalar taşınır, harita yeniden çizilmez); harita görünmüyorsa döngü durur |
| PDF okuma | PyMuPDF ile sayfa sayfa görüntüye çevirme | Hızlı, internet gerektirmez; görsel sayfalarla aynı arayüzü (`ComicDocument`) paylaşır |
| Yükleme | Dosyalar kütüphane klasörüne kopyalanır, önce geçici klasöre yazılır | Orijinal dosya silinse de çizgi roman kalır; yarıda kalan yükleme klasör bırakmaz |
| Okuma konumu | Her sayfa değişiminde `user.json`'a yazılır | Program beklenmedik kapansa bile kaldığınız sayfa kaybolmaz |
| Hazır kayıtların dosyaları | 22 hazır kaydın kendisi yalnızca bilgi içerir; okunacak PDF ya da görseller `data/library/builtin/<id>/` klasörüne sonradan konur ve kayda kendiliğinden bağlanır | Dosyası olmayan kayıt da listede kalır ve takip edilir; dosyalar kaldırılırsa program aynı çalışır |
| Tamamlanan dosyalar | Stack; yalnızca üstteki dosya geri açılabilir | "Geri al" davranışı LIFO'dur; Stack'in sadece push/pop ile çalıştığı derste açıkça gösterilebilir |
| Olay sıralaması | `year` (yayın yılı) ve `story_order` (evren içi hikâye sırası) ayrı alanlar | Yayın sırası ile hikâyedeki kronoloji farklı olabilir (ör. *Year One* 1987'de yayımlandı ama Batman'in ilk yılını anlatır) |
| Esnek yerleşim | `Sheet.words` / `Sheet.buttons` (etiketleri ve düğmeleri satıra sığdırır), `InkCanvas.clipped` / `paragraph` (yazıyı genişliğe göre keser, böler) | Pencere 1180 px'e kadar daraltıldığında içerik kesilmez |
| Yedek biçimi | Tek `.zip`: `db/`, `images/characters/`, `images/covers/`, `library/uploads/` + `manifest.json` | Tek dosya taşınması kolay; manifest sayesinde yabancı/bozuk zip ayırt edilir. Hazır veriler programla geldiği için yedeğe girmez |
| Güvenli geri yükleme | Önce kontrol (`inspect_backup`: manifest, JSON'lar, zip-slip), sonra otomatik güvenlik yedeği, geçici klasöre açma, en son klasör değiştirme | Yarım kalan / hatalı geri yükleme mevcut verileri bozmaz; yanlış işlem otomatik yedekten geri alınır |
| Veriyi yeniden yükleme | Geri yükleme/sıfırlama sonrası yeni `DataManager` oluşturulur, sayfalar yeniden kurulur | Dört veri yapısı diskteki yeni veriden baştan inşa edilir; eski veriyi tutan sayfa kalmaz |
| Arayüz boyutu | `ctk.set_widget_scaling`; değişince sayfalar silinip yeniden kurulur | Ölçek değişimi az widget'ı etkiler, hızlı olur; yeniden açılışta `user.json`'daki ayar uygulanır |
| Ayarlar | `user.json → settings`; geçersiz değer okunursa varsayılan kullanılır | Elle bozulan dosya programı çökertmez |
| Pencere boyutu | `size_window()`: istenen boyut × arayüz boyutu, ekrandan büyükse ekrana sığdırılır, ortalanır | 1366×768 laptop ekranında form/pencere taşmaz; %125'te formlar da büyür |
| Oyun Salonu puanları | Her özellik (Bağlantı = Graph derecesi, Olay = olay sayısı, Deneyim = ilk görünüşten bu yana yıl, Şöhret = popülerlik sırası) karakterler arasındaki **sırasına** göre 10–99 puana çevrilir; ezeli düşman (Graph'ta "dusman" kenarı) özelliği seçene +10; rakibin karakteri görünür, puanları gizli | Ham değerler farklı ölçeklerde; sıraya göre puan uydurma sayı gerektirmez ve kullanıcının eklediği karakterlere de kendiliğinden uygulanır. Oyun mantığı (`app/core/card_game.py`) arayüzden bağımsız, `test_card_game.py` ile denenir |
| Kaydırmasız oyun sayfası | Oyun Salonu `CTkScrollableFrame` kullanmaz; uzun "Nasıl Oynanır?" metni tek bir salt okunur `tk.Text` içinde kendi kayar | Sayfa bütünüyle kaydırılabilir yapılınca kaydırma çubuğu her yerleşim değişiminde yeniden çizildiği için ilk açılış ~5 sn sürüyordu; şimdi takılma 0,1 sn'nin altında. Parçalar bir kez kurulur, her elde yalnızca yazı/renk/görsel değişir |
| Ben Kimim? soruları | Sorular oyun başında kanonik veriden üretilir (evren, takım, ilk çıkış yılı, `places.json` yeri/türü, ilişki ağı, olaylar); listede yalnızca **kalan adayları bölen** sorular gösterilir; "Akıllı Soru" adayları en eşit bölen soruyu seçer (ikili arama: 24 aday ≤ 6 soru) | Cevaplar uydurulmaz, kullanıcının eklediği karakterler de kendiliğinden oyuna girer. İşe yaramayan soru sorulamaz. Mantık `app/core/who_am_i.py`'de, `test_who_am_i.py` ile denenir |
| İki oyun tek sayfada | Oyun Salonu'ndaki **OYUN** seçicisi alanları `grid_remove`/`pack_forget` ile değiştirir; Ben Kimim? paneli (`who_am_i_panel.py`) ilk seçildiğinde kurulur. Adaylar tek bir `tk.Canvas`'ta çizilir (aday azaldıkça portre büyür) | Sayfa açılışı yavaşlamaz; oyunlar arasında geçince iki oyun da kaldığı yerden devam eder. 81 portre CTk widget'ı yerine tek tuvalde çizildiği için soru sonrası yenileme 0,1 sn'nin altındadır. Portreler diskten ilk kez okunurken (karakter başına ~30 ms) önce baş harfli daire çizilir, gerçek portre yan iş parçacığında hazırlanıp gelir (`warmup.Portraits`); aksi halde "Oyuna Dön" ilk tıklamada pencereyi 1,5+ sn donduruyordu. Fare olayları tuval öğelerine (`tag_bind <Enter>/<Leave>`) bağlanmaz: tek bir `<Motion>` konumdan adayı bulur ve yalnızca aday değişince altın halkayı çizer. (Öğe olaylarıyla, fare halkanın üstüne gelince halka sil/çiz sonsuz döngüsü oluşup pencere "Yanıt vermiyor" oluyordu; uçtan uca test bunu denetler.) |
| Şehir Savunması döngüsü | Oyun mantığı (`city_defense.py`) gerçek zamandan bağımsızdır: `update(dt)` olay listesi döndürür. Panel (`city_defense_panel.py`) her kareyi tek bir resme çizer (`slate.py`) ve doğrudan pencereye basar (`office.Painter`): ~60 kare/sn; sabit zemin yalnızca boyut değişince, durum çubuğu ve kadro yalnızca içeriği değişince çizilir. `dt` en fazla 0,1 sn; panel ya da sayfa gizlenince (`winfo_viewable`) oyun kendiliğinden durur ve döngü biter. Fare yine tek `<Motion>`/`<Button-1>` ile konumdan hesaplanır (öncelik: kart > küre > süper gücü hazır kahraman > kötü > kare). Sağ sütun yalnızca içeriği değişince yazılır. Animasyonların saati oyunun saatidir (`game.time`): duraklayınca her şey donar | Testlerde oyun saniyeler içinde sonuna kadar oynatılabilir. Tk'nin tuvali kalabalık bir kareyi ~32 ms'de boyuyordu, tek resim ~7 ms sürüyor; arka planda işlemci harcanmaz. Kahraman/kötü ayrımı karakter kayıtlarında bir alan olmadığı için kanonik takımlardan ve ilişki ağından çıkarılır (45 kahraman, 36 kötü) |
| Menü yerine oda | Sol menü ve üst çubuk yok; bölümler odadaki eşyalardır (`office.ROOM_TAGS`), tıklama alanları eşyanın 3B köşelerinin ekrandaki dış çokgenidir (`art3d.hull`) | Hazır yönetim paneli iskeletinden kurtulmak; pencere boyu değişince alanlar kameradan yeniden hesaplanır |
| Bölüm içi çizim | Bölümlerin çoğu tek bir Canvas'tır (`SceneView`): zemin hazır kare, üstüne Pillow ile çizilmiş kâğıtlar, kartlar, kitaplar | Yüzlerce CTk parçası yerine tek tuval: açılış ve yeniden çizim çok daha hızlı (ör. kanıt iğneleme ~0,05 sn, kart oyununda el ~0,03 sn) |
| Uçtan uca test | Program gerçek ama görünmez (saydam, ekran dışı) bir pencerede açılır, butonların çağırdığı metotlar sırayla çalıştırılır | Hem veri katmanı hem arayüz birlikte denenir; ekranda pencere açılmaz, kullanıcının çalışması bölünmez |

## 5. Tasarım sistemi (Sürüm 1.5.0)

Bütün sayfalar aynı yapı taşlarını kullanır; bir rengi veya bileşeni değiştirmek tek bir yeri düzenlemekle olur.
Yeni paket eklenmedi: CustomTkinter + Pillow yeterli.

| Katman | Nerede | İçerik |
|---|---|---|
| Renkler | `config.COLORS`, `config.PALETTES` | Sararmış gazete kâğıdı, siyah mürekkep ve dört baskı rengi (sarı, kırmızı, mavi, pembe). Her bölüm kendi eşyasının renk takımıyla açılır (`use_palette`: kâğıt, atari, kara tahta, metal); gece sahneleri `NIGHT_COLORS`, Doom sayfası `DOOM_COLORS`; `UNIVERSE_COLORS` Marvel/DC |
| Basılı çizgi roman tasarımı | `app/core/print_art.py`, `app/ui/print_ui.py`, `assets/fonts` | Baskı noktaları, ışık hüzmeleri, patlama ve harfleme (`dots`, `burst`, `starburst`, `fit_lettering`, `caption`), pürüzsüz çizgi (`strokes`), satıra sığdırma (`fit`, `wrap`); `_ink_style` (bütün kutuların ortak kuralları). Doom sayfası kendi temasını kullanır |
| Hız | `app/ui/performance.py`, `warmup.py`, `office.Painter` / `Floor`, `slate.py`; `app/core/courtesy.py`, `page_press.py` | `performance.enable()` CustomTkinter'ın gereksiz çizimlerini önler; `warmup.Backstage` bölümleri odaya bakılırken hazırlar; `courtesy` yan iş parçacıklarının arayüze yol vermesini sağlar; hareketli ekranlar tek resim olarak doğrudan pencereye basılır; okuyucunun sayfalarını ayrı bir süreç çizer |
| Yazı tipleri | `config.FONT*`, `widgets.font/title_font/canvas_font`, `print_art.font` | Gövde Cabin Condensed, başlık Bangers (Türkçe "i" harfi düzeltilmiş hâli), balon Kalam (dosya yoksa Windows yazı tipleri), dosya numaraları Cascadia Mono |
| Temel bileşenler | `app/ui/office.py`, `sheet.py`, `leaf.py`, `slab.py`, `dialogs/form.py` | Hepsi tek tuvaldir: `InkCanvas` (tıklama alanları, `label_button`), `SceneView` (bölüm sahnesi), `Sheet` (kaydırılan kâğıt: satırlar, düğmeler, portreler), `Leaf` (dosya yaprağı), `Slab` (Doom'un taş levhaları), `FormDialog` (formlar) |
| Vitrin bileşenleri | `app/ui/props.py`, `carousel.py`, `dossier.py` | `Shelf` (kitap rafı ve kapaklar), `CardCarousel` (kartotek), `Dossier` (açık dosya: karakter, çizgi roman, olay) |
| Görsel üretimi | `app/core/images.py` | `icon` (emoji yerine çizilen ikonlar), `character_pil`/`avatar_pil` (siluetli portreler), `comic_poster`/`make_comic_placeholder` (tasarlanmış kapaklar), `board_card` (araştırma masası), `disk_cached` (önbellek) ve `forget_*` ile temizleme |
| Görsel yönetimi | `DataManager` | `set_character_portrait`, `remove_character_portrait`, `set_comic_cover`, `remove_comic_cover`, `has_custom_cover` |

Sayfa yenilemeleri:
* **Mystery Investigation:** dedektif masası. Sol tarafta dosya dolabı (dosya kartları, sıra, tamamlanan dosyalar yığını);
  ortada sürüklenebilir **kanıt panosu** (`EvidenceBoard`, tk.Canvas): fotoğraflı kartlar, raptiyeler, kırmızı ipler
  üzerinde BFS adım sayısı, ilişki türü damgaları, çift tıkla kaydı açma; altında yapışkan notlar, zaman çizgisi ve sonuç.
  Kullanılabilirlik yenilemesi: dosya kapağında 5 adımlı **ilerleme şeridi** ve "Sonraki adım"; içerik üç **sekmede**
  (Pano / Notlar ve Sonuç / Kanıtlar ve Kronoloji). Sekmeler bir kez kurulup saklanır (gösterdiği verinin "imzası"
  değişmedikçe yeniden kurulmaz); kanıt iğnelenince Pano sekmesi baştan kurulmaz, yalnızca değişen kart, tuval ve
  analiz güncellenir (CustomTkinter'da widget kurmak pahalı olduğu için). Şüphelilerde rol filtresi ve toplu iğneleme,
  yazdıkça arayıp iğneleme, **Dedektif Analizi** (ortak komşular), not düzenleme, otomatik kaydedilen sonuç,
  Markdown **rapor** (`DataManager.investigation_report`), hoş geldin ekranında Hızlı Başlat ve açık dosyalar.
  **Dedektif Oyunu** dosyaya bir amaç verir: dosyanın isteğe bağlı `goal` alanı (`type`, `target`, `level`, `hints`,
  `wrong`, `wrong_keys`, `last_hint`, `hint_log`, `solved_at`, `stars`, `started`, `seconds` + türe özel `optimal`,
  `rel`, `clues_shown`, `clue_queue`) vakayı tutar. Dört tür vardır: **Bağlantı Zinciri** (karma grafta panoyla
  sınırlı BFS; halkalar karakter, olay ya da çizgi roman), **Olay Köprüsü** (iki kişinin birlikte yer aldığı kayıt),
  **Ortak Bağlantı** (Graph ortak komşusu) ve **Gizli Şüpheli** (ipuçları kalıcı bir Queue'dan sırayla açılır).
  Karma graf (`DataManager.case_graph`) ilişki ağından türetilir, önbellekte tutulur ve karakter / ilişki / olay /
  çizgi roman kaydedilince sıfırlanır. Tahmin oyunlarında iğneleme bir cevap tahminidir (`_judge_pin`; yanlışlar
  ceza puanı). Her kanıt değişikliğinde `_sync_goal` durumu günceller; ilk çözüldüğü anda puan ve süre sabitlenir,
  sonuç taslağı yazılır. Çözülmemiş vaka kapatılamaz; cevabı ele verecek her şey (hedefin BFS yolu, ortak komşu
  analizi, gizli şüphelinin adı) çözülene kadar gizlidir. Hoş geldin ekranındaki oyun merkezi rütbe, yıldız ve tür
  başına istatistik (`case_stats`) gösterir. Vakada pano büyür (640 px) ve kartlar pano genişliğine göre ölçeklenir.
* **Relationship Map:** portreli düğümler, yakınlaştırma/uzaklaştırma/sığdır, sürükleme, seçilen düğümün ilişkilerini
  vurgulama, BFS yolu altın renkte; isimler kalabalık yapmasın diye yalnızca vurgu/yakınlaştırmada yazılır.
  (1.6.0: kavisli kenarlar, ışık haleleri, nabız halkası, akan noktalar, yolun adım adım çizilmesi.
  1.7.0: dünya haritası zemini; karakterler memleketlerinde, seçilen karakterin ülkesi altınla çizilir,
  Marvel ve DC için ayrı haritalar.)
* **Okuyucu:** koyu sahne, ortalanmış büyük sayfa, kenar okları ve kenara tıklayarak sayfa çevirme, sayfa numarası
  kutusu, yakınlaştırma, sığdırma, tam ekran, ilerleme çubuğu, kaldığın sayfadan devam.
* **Event Files, Reading History, My Collection, Settings, Veri Yapıları:** aynı kart, şerit ve kontrol bileşenleriyle
  yeniden düzenlendi. Bütün eski özellikler ve veri yapıları korunur.

## 6. Geliştirme aşamaları

| Aşama | İçerik | Durum |
|---|---|---|
| **1** | Mimari, 4 veri yapısı + testleri, JSON depolama, örnek veri, ana pencere, **Dashboard**, **ComicVerse** (Dictionary + Stack), **Relationship Map** (Graph + BFS), **Veri Yapıları** ekranı (Queue canlı gösterimi) | ✅ Tamamlandı |
| **2** | **Comic Library** (PDF/JPG/PNG/WEBP yükleme, meta veri formu, düzenleme/silme), **okuyucu** (sayfa ileri/geri, yakınlaştırma, tam ekran, kaldığın yerden devam), **Reading History** (Okunuyor/Okundu/Okunacak, ilerleme) | ✅ Tamamlandı |
| **3** | **Mystery Investigation** (araştırma dosyası oluştur/düzenle/sil, notlar, ilgili karakter ve çizgi romanlar, araştırma sırasını Queue'dan çekme, araştırma geçmişi için Stack), **Event Files** (kronolojik olaylar, olay ekleme, tarih/hikâye sırasına göre sıralama) | ✅ Tamamlandı |
| **4** | **My Collection** (favori çizgi romanlar, okuma listesi, puanlama, kişisel notlar), **Settings** (veri yedekleme/geri yükleme, veriyi sıfırlama, görünüm), Dashboard'un son hâli | ✅ Tamamlandı |
| **5** | Genel cilalama, uçtan uca testler | ✅ Tamamlandı |
| **Tasarım** | Profesyonel tasarım yenilemesi (Sürüm 1.5.0): tasarım sistemi, ikonlar, görsel yönetimi (kendi görselini yükleme), dedektif masası, haritada portreli düğümler ve yakınlaştırma, sinematik okuyucu | ✅ Tamamlandı |
| **Akıcılık** | Sürüm 1.6.0: animasyon motoru, ComicVerse'te ~4 sn'lik karakter giriş animasyonu (Queue ile sahneler), harita efektleri, sayfa/bildirim geçişleri, Settings'te animasyon ayarları | ✅ Tamamlandı |
| **Dünya haritası** | Sürüm 1.7.0: Relationship Map zemini dünya haritası (Marvel / DC / Tümü ayrı temalar), 81 karaktere kanona uygun konum (`home`), 44 yer (`places.json`), karakter formunda "Harita konumu", Künye'de konum satırı, `test_world_map.py` | ✅ Tamamlandı |
| **Araştırma masası** | Mystery Investigation kullanılabilirlik yenilemesi: sekmeler, ilerleme şeridi, rol filtresi ve toplu iğneleme, arayıp iğneleme, Dedektif Analizi (Graph ortak komşular), not düzenleme, otomatik kayıt, rapor dışa aktarma, Hızlı Başlat; 5 yeni test (89) | ✅ Tamamlandı |
| **Bağlantı Vakası** | Soruşturmaya amaç: iki karakteri panoda zincirle bağlama (Kolay/Orta/Zor), panoyla sınırlı BFS ile kontrol, çok kaynaklı BFS ile ipucu, 1–3 yıldız puan, raporda "Vaka hedefi"; Graph'a `allowed_nodes`, `reachable`, `find_path_between`; 5 yeni test (94) | ✅ Tamamlandı |
| **Dedektif Oyunu** | Bağlantı Vakası mini oyuna dönüştü: oyun merkezi (rütbe, yıldız, zorluk, 4 oyun kartı), 4 vaka türü (Bağlantı Zinciri, Olay Köprüsü, Ortak Bağlantı, Gizli Şüpheli), karma graf (olay ve çizgi roman halkaları), ipucu kuyruğu (Queue), yanlış tahmin cezası, süre, büyük ve ölçeklenen pano; kanon veri zenginleştirmesi (382 ilişki, 39 olay); 8 yeni test (102) | ✅ Tamamlandı |
| **Oyun Salonu** | Yeni menü (OYUN › Oyun Salonu): **Kahraman Kartları** kart düellosu bilgisayara karşı; desteler Queue, ortadaki yığın ve son eller Stack, kart bilgisi Dictionary, Bağlantı puanı ve ezeli düşman bonusu Graph; Kısa/Normal/Uzun deste, Çaylak/Usta rakip, skor ve rekor `user.json`'da; sayfada "Nasıl Oynanır?"; `test_card_game.py` 8 test (110) | ✅ Tamamlandı |
| **Okuyucu + veri yapıları** | Okuyucuda sayfa geçmişi **Stack** ("Geri: sayfa N", Backspace) ve okuma sırası gerçek bir **Queue** (`reading_order`, kalıcı; son sayfada "Sıradaki: …" önerisi); My Collection okuma listesi kuyruk sırasını gösterir; 2 yeni test + uçtan uca okuyucu adımı (112) | ✅ Tamamlandı |
| **Ben Kimim?** | Oyun Salonu'na ikinci oyun ve **OYUN** seçicisi: evet/hayır sorularıyla gizli karakteri bulma. Soru kataloğu **Dictionary** (ters dizin, küme ∩/−), ilişki soruları **Graph**, gizli kartlar **Queue** (Pas = sona gönder), sorulan sorular **Stack** (Geri Al = pop); Akıllı Soru (en eşit bölme), Kolay/Normal/Zor, zorluğa göre rekor `user.json`'da; "Nasıl Oynanır?" görünümü; `test_who_am_i.py` 8 test + uçtan uca adım (120) | ✅ Tamamlandı |
| **Şehir Savunması** | Oyun Salonu'na üçüncü oyun (seçici kısa adlarla: Kartlar / Ben Kimim? / Savunma): uygulamadaki karakterlerle şerit savunma. Dalga sırası ve 5 şerit **Queue** (FIFO, birbirini geçme yok, baştakine vuruş), savaş alanı **Dictionary**, kahraman/kötü ayrımı + kadro + 2 kat ezeli düşman hasarı **Graph**, Geri Al **Stack**; Kolay/Normal/Zor, duraklatma, zorluğa göre rekor `user.json`'da | ✅ Tamamlandı |
| **Şehir Savunması 2: animasyon ve aktif oynanış** | Oyun "yerleştir ve bekle" olmaktan çıktı: güçlerden çıkarılan 5 kahraman rolü (Nişancı, Muhafız, Dövüşçü, Büyücü, Stratejist) ve 7 kötü tipi (Koşucu, Dev, Uçan, Nişancı, Büyücü, Lider, Piyade), tıklanarak toplanan enerji küreleri, süper güçler, güçlendirme, dalga liderleri, mermiler. Tuvalde animasyonlar (sekme, hamle, parlama, parçacık, ışın, şimşek, sarsıntı); sabit zemin / kadro / hareketli katman ayrımı, değişmeyen etiketlere dokunulmaz (kare başına ~5 ms). `test_city_defense.py` 24 test + uçtan uca adım (144) | ✅ Tamamlandı |
| **Gizli bölüm: LATVERIA** | Easter egg: sol menüde adı glitch efektiyle hiç okunmayan giriş; tıklayınca `data/doom_intro` klasöründeki video(lar) sesiyle oynar (**ffpyplayer**; video yoksa çizim introsu), pencere Doom kalesi temasına geçer (tema **Stack**, Windows 11 başlık çubuğu rengi). Sayfa: animasyonlu afiş (maske ve kale alanlarında kullanıcının kendi Doom görselleri, `data/doom_gorseller`; yoksa program çizimi), Doom dosyası ve okuma rehberi, Doom'un Ağı (**Graph**), Avengers: Doomsday (2026) künyesi/takımlar/oyuncular, 1962–2026 zaman çizelgesi (**Dictionary**), kullanıcının kendi Doom çizgi romanlarını yüklediği arşiv. Intro videoları **Queue**. Program internetten görsel indirmez; telifli görsel getirmez. `test_doom.py` 14 test (158) | ✅ Tamamlandı |
| **Kozmik tema** | Doom hariç bütün uygulama: her bölüme özgün, kodla çizilmiş bir resim (10 sahne), yeni palet, yıldızlı başlıklar, yenilenen yer tutucu kapak/portreler, harita, simge; küçük pencerede sığan menü; sayfa açılışlarında hızlandırma; `test_cosmic.py` 5 test (163) | ✅ Tamamlandı |
| **Hızlandırma** | Ölçerek bulunan darboğazlar giderildi: verisi değişmeyen sayfa yeniden kurulmaz (`version`), küçültülmüş görseller diskte saklanır (`data/cache`), kartlar tek tuvale çizilir ve sırayla boyanır (**Queue**), CustomTkinter'ın gereksiz çizimleri atlanır (`performance.py`), animasyonlar yalnızca değişen parçayı günceller. %125 ölçekte taşan yazılar ve yarım kalan Doom teması düzeltildi. `test_performance.py` 9 test (172) | ✅ Tamamlandı |
| **3B Dedektif Ofisi** | Sürüm 3.0.0, ayrı klasör: sol menü, üst çubuk ve kart ızgaraları kaldırıldı; pencerenin tamamı 3B bir oda, her eşya bir bölüm, tıklayınca kamera uçar, Esc odaya döner; bozuk televizyon gizli girişi. Hazır kareler `tools/ofis3d` ile bir kez üretildi, program yeni paket istemez. `test_office.py` 15 test (189) | ✅ Tamamlandı |
| **Basılı çizgi roman sürümü** | Sürüm 2.0.0, ayrı klasör: bütün arayüz basılı dergi görünümüne geçti (kâğıt, mürekkep çizgisi, baskı noktaları, eğik paneller, içindekiler menüsü). Kozmik temanın dosyaları bu sürümde yok. `test_print_design.py` 8 test (175) | ✅ Tamamlandı |
| **Hızlandırma 2 ve cila** | Ölçülen bütün beklemeler giderildi: odaya bakılırken bölümler arkada sırayla hazırlanır (`warmup.Backstage`, **Queue**), arka plan işleri arayüze yol verir (`courtesy.py`), çizgi roman sayfaları ikinci bir işlemde çizilir (`page_press.py`), kâğıtlar ve formlar tek tuvaldir (`sheet.py`, `leaf.py`, `form.py`), hareketli kareler doğrudan pencereye basılır (`office.Painter`, `slate.py`), yükleme ve yedekleme yan iş parçacığındadır (`chore.py`). Pencerede tek tekerlek dinleyicisi vardır; arayüz boyutu değişince eski sayfalar bellekte kalmaz. Bölümlerin düğmeleri, fare ve klavye davranışları testlere bağlandı (472) | ✅ Tamamlandı |
