"""
Aşama 3 testleri: Mystery Investigation (araştırma dosyaları, tamamlananlar
yığını = STACK, araştırma sırası = QUEUE) ve Event Files (olaylar).
Geçici bir klasörde çalışır, gerçek verilerinize dokunmaz.
"""

import random
import unittest

from testenv import fresh_db   # Veri klasörünü geçici klasöre yönlendirir (önce gelmeli)
from app.core.data_manager import CASE_LEVELS, DataManager  # noqa: E402


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def new(self, title, kind="", ref=""):
        return self.dm.create_investigation({"title": title, "subject_kind": kind, "subject_id": ref})

    def test_create_validation(self):
        with self.assertRaises(ValueError):
            self.new("   ")                                   # Başlık boş
        with self.assertRaises(ValueError):
            self.new("Konu yok", "character", "")             # Karakter seçilmemiş
        with self.assertRaises(ValueError):
            self.new("Hayalet", "character", "boyle-biri-yok")
        inv = self.new("Joker kimdir?", "character", "joker")
        self.assertEqual(inv["subject_name"], "Joker")
        self.assertEqual(inv["status"], "acik")

    def test_notes_evidence_and_persistence(self):
        inv = self.new("Batman dosyası", "character", "batman")
        with self.assertRaises(ValueError):
            self.dm.add_note(inv["id"], "   ")                # Boş not
        note = self.dm.add_note(inv["id"], "Joker ile 1940'tan beri düşman.")
        self.assertTrue(self.dm.toggle_evidence(inv["id"], "character", "green-goblin"))
        self.assertTrue(self.dm.toggle_evidence(inv["id"], "comic", "the-killing-joke"))
        items = self.dm.evidence_items(inv)
        goblin = next(i for i in items if i["id"] == "green-goblin")
        # Kanıt karakterine en kısa yol BFS ile bulunur
        self.assertEqual(goblin["path"], ["Batman", "Superman", "Spider-Man", "Green Goblin"])

        reloaded = DataManager()                              # Program yeniden açılmış gibi
        saved = reloaded.get_investigation(inv["id"])
        self.assertEqual(saved["notes"][0]["text"], note["text"])
        self.assertEqual(len(saved["evidence"]), 2)
        reloaded.delete_note(inv["id"], note["id"])
        self.assertFalse(reloaded.toggle_evidence(inv["id"], "character", "green-goblin"))   # Kaldırıldı
        self.assertEqual(DataManager().get_investigation(inv["id"])["notes"], [])

    def test_progress_steps(self):
        inv = self.new("Joker", "character", "joker")
        progress = self.dm.investigation_progress(inv)
        self.assertEqual((progress["done"], progress["total"]), (0, 5))
        self.assertEqual(progress["next"]["key"], "question")
        self.dm.update_investigation(inv["id"], {"title": "Joker", "question": "Kökeni ne?",
                                                 "subject_kind": "character", "subject_id": "joker"})
        self.dm.toggle_evidence(inv["id"], "character", "batman")
        self.dm.add_note(inv["id"], "Kimyasal fabrika.")
        self.assertEqual(self.dm.investigation_progress(inv)["next"]["key"], "conclusion")
        self.dm.set_conclusion(inv["id"], "Bilinmiyor.")
        self.dm.complete_investigation(inv["id"])
        progress = self.dm.investigation_progress(inv)
        self.assertEqual(progress["done"], 5)
        self.assertIsNone(progress["next"])

    def test_pin_many_skips_duplicates_and_respects_limit(self):
        inv = self.new("Batman", "character", "batman")
        self.dm.toggle_evidence(inv["id"], "character", "joker")
        added = self.dm.pin_evidence(inv["id"], [("character", "joker"), ("character", "robin"),
                                                 ("character", "boyle-biri-yok"), ("comic", "the-killing-joke")])
        self.assertEqual(added, 2)                            # Joker zaten panodaydı, olmayan kayıt atlandı
        self.assertEqual(len(DataManager().get_investigation(inv["id"])["evidence"]), 3)
        many = [("character", c["id"]) for c in self.dm.characters.all()]
        self.dm.pin_evidence(inv["id"], many)
        self.assertEqual(len(inv["evidence"]), 40)            # En fazla 40 kanıt
        with self.assertRaises(ValueError):
            self.dm.pin_evidence(inv["id"], [("comic", "civil-war-1")])

    def test_update_note(self):
        inv = self.new("Not", "character", "batman")
        note = self.dm.add_note(inv["id"], "İlk hâli")
        self.dm.update_note(inv["id"], note["id"], "Düzeltilmiş hâli")
        saved = DataManager().get_investigation(inv["id"])["notes"][0]
        self.assertEqual((saved["text"], saved["created_at"]), ("Düzeltilmiş hâli", note["created_at"]))
        with self.assertRaises(ValueError):
            self.dm.update_note(inv["id"], note["id"], "   ")
        with self.assertRaises(ValueError):
            self.dm.update_note(inv["id"], "yok", "metin")

    def test_insights_find_common_neighbours(self):
        inv = self.new("Joker", "character", "joker")
        insights = self.dm.investigation_insights(inv)
        self.assertEqual(insights["board_count"], 1)          # Yalnızca konu: ortak komşu aranamaz
        self.assertEqual(insights["leads"], [])
        self.assertEqual(insights["roles"].get("dusman"), 5)  # Joker'in 5 düşmanı (Graph kenarları)
        self.dm.toggle_evidence(inv["id"], "character", "batman")
        self.dm.toggle_evidence(inv["id"], "character", "harley-quinn")
        leads = {lead["name"]: lead["links"] for lead in self.dm.investigation_insights(inv)["leads"]}
        self.assertEqual(leads.get("Poison Ivy"), ["Batman", "Harley Quinn"])   # İkisine de bağlı
        for name, links in leads.items():
            self.assertGreaterEqual(len(links), 2)
            self.assertNotIn(name, ("Joker", "Batman", "Harley Quinn"))           # Panodakiler önerilmez

    def test_report_contains_sections(self):
        inv = self.new("Joker dosyası", "character", "joker")
        self.dm.toggle_evidence(inv["id"], "character", "green-goblin")
        self.dm.add_note(inv["id"], "Gotham'da başladı.")
        self.dm.set_conclusion(inv["id"], "Kökeni belirsiz.")
        report = self.dm.investigation_report(inv)
        self.assertTrue(report.startswith("# Joker dosyası"))
        for text in ("## Kanıtlar", "Joker › Batman › Superman › Spider-Man › Green Goblin", "Gotham'da başladı.",
                     "## Sonuç", "Kökeni belirsiz.", "#0001"):
            self.assertIn(text, report)

    # ---- Dedektif Oyunu: Bağlantı Zinciri ---------------------------------------
    def chain(self, start, target):
        """Karma grafta (karakter + olay + çizgi roman) BFS ile en kısa yol (anahtarlar)."""
        return self.dm.case_graph().find_path(f"character:{start}", f"character:{target}")

    def test_case_graph_links_events_and_comics(self):
        graph = self.dm.case_graph()
        self.assertEqual(graph.get_edge("character:batman", "event:hush")["type"], "olay")
        self.assertEqual(graph.get_edge("character:joker", "comic:the-killing-joke")["type"], "cizgi_roman")
        self.assertEqual(graph.get_edge("character:batman", "character:joker")["type"], "dusman")
        self.dm.add_relationship("spawn", "hellboy", "dost")              # Kaydedince graf yeniden kurulur
        self.assertIsNotNone(self.dm.case_graph().get_edge("character:spawn", "character:hellboy"))

    def test_connection_case_levels(self):
        for level, (_label, low, high) in CASE_LEVELS.items():
            inv = self.dm.create_connection_case(level, rng=random.Random(5))
            goal = inv["goal"]
            self.assertEqual(goal["type"], "zincir")
            path = self.chain(inv["subject_id"], goal["target"])            # BFS ile en kısa yol
            self.assertEqual(len(path) - 1, goal["optimal"])
            self.assertTrue(low <= goal["optimal"] <= high)
            self.assertEqual(inv["evidence"], [{"kind": "character", "id": goal["target"]}])   # Hedef panoda
        with self.assertRaises(ValueError):
            self.dm.create_connection_case("imkansiz")
        with self.assertRaises(ValueError):
            self.dm.create_case("bilinmeyen-tur")

    def test_connection_case_solving(self):
        inv = self.dm.create_connection_case("orta", start="joker", rng=random.Random(1))
        target = inv["goal"]["target"]
        status = self.dm.goal_status(inv)
        self.assertFalse(status["solved"])
        self.assertEqual(self.dm.investigation_progress(inv)["steps"][1]["label"], "Vakayı çöz")
        with self.assertRaises(ValueError):
            self.dm.toggle_evidence(inv["id"], "character", target)          # Hedef kaldırılamaz
        hidden = next(i for i in self.dm.evidence_items(inv) if i["id"] == target)
        self.assertIsNone(hidden["path"])                                    # Cevap (BFS yolu) gizli
        self.assertTrue(self.dm.investigation_insights(inv)["hidden"])       # Ortak komşu analizi kapalı
        self.dm.set_conclusion(inv["id"], "Tahmin")
        with self.assertRaises(ValueError):
            self.dm.complete_investigation(inv["id"])                        # Zincir kurulmadan kapanmaz
        self.dm.set_conclusion(inv["id"], "")

        path = self.chain("joker", target)
        self.dm.pin_evidence(inv["id"], [self.dm.split_key(k) for k in path[1:-1]])   # Tam en kısa zincir
        status = self.dm.goal_status(inv)
        self.assertTrue(status["solved"])
        self.assertEqual(status["chain_keys"], path)
        self.assertEqual(status["stars"], 3)                                 # İpucusuz, fazlasız
        self.assertTrue(inv["conclusion"].startswith("Bağlantı kanıtlandı (3 adım)"))   # Sonuç taslağı
        saved = DataManager().get_investigation(inv["id"])                   # Kalıcı mı?
        self.assertTrue(saved["goal"]["solved_at"])
        self.dm.complete_investigation(inv["id"])
        report = self.dm.investigation_report(inv)
        self.assertIn("## Vaka hedefi", report)
        self.assertIn("Bağlantı Zinciri", report)
        self.assertIn("★★★", report)

    def test_chain_can_go_through_an_event(self):
        # Aynı olayda yer alan ama ilişki ağında DOĞRUDAN bağlı olmayan iki karakteri seçip
        # zinciri yalnızca o olayla kuruyoruz: karakter › OLAY › karakter
        members = self.dm.get_event("blackest-night")["characters"]
        a, b = next((x, y) for x in members for y in members if x < y and not self.dm.graph.has_edge(x, y))
        inv = self.dm.create_case("zincir", "kolay", start=a, rng=random.Random(0))
        inv["goal"]["target"] = b                                            # Hedefi test için sabitle
        inv["evidence"] = [{"kind": "character", "id": b}]
        self.dm.toggle_evidence(inv["id"], "event", "blackest-night")        # Halka bir OLAY
        status = self.dm.goal_status(inv)
        self.assertTrue(status["solved"])
        self.assertEqual(status["chain_keys"], [f"character:{a}", "event:blackest-night", f"character:{b}"])

    def test_connection_case_hints_and_unsolving(self):
        inv = self.dm.create_connection_case("zor", start="joker", rng=random.Random(2))
        used = 0
        while not self.dm.goal_status(inv)["solved"]:
            hint = self.dm.connection_hint(inv["id"])                        # Çok kaynaklı BFS
            self.assertFalse(self.dm.is_evidence(inv, hint["kind"], hint["id"]))
            self.dm.toggle_evidence(inv["id"], hint["kind"], hint["id"])
            used += 1
        status = self.dm.goal_status(inv)
        self.assertEqual(status["hints"], used)
        self.assertEqual(len(status["chain"]) - 1, inv["goal"]["optimal"])  # İpuçları en kısa yolu kurar
        self.assertLess(status["stars"], 3)                                  # İpucu puanı düşürür
        with self.assertRaises(ValueError):
            self.dm.connection_hint(inv["id"])                               # Çözülmüş vakaya ipucu yok
        self.dm.toggle_evidence(inv["id"], *self.dm.split_key(status["chain_keys"][1]))   # Zinciri boz
        self.assertFalse(self.dm.goal_status(inv)["solved"])
        self.assertEqual(inv["goal"]["solved_at"], "")

    # ---- Dedektif Oyunu: Olay Köprüsü, Ortak Bağlantı, Gizli Şüpheli -----------
    def test_event_bridge_case(self):
        inv = self.dm.create_case("olay", "orta", rng=random.Random(3))
        a, b = inv["subject_id"], inv["goal"]["target"]
        answers = self.dm._case_answers(inv, inv["goal"], "olay")
        self.assertEqual(len(answers), 1)                                    # Orta: tek ortak kayıt
        answer = next(iter(answers))
        for key in answers:
            kind, ref_id = self.dm.split_key(key)
            record = self.dm.events.get(ref_id) if kind == "event" else self.dm.comics.get(ref_id)
            self.assertTrue({a, b} <= set(record["characters"]))            # İkisi de o kayıtta
        wrong = next(e for e in self.dm.events.values() if not {a, b} <= set(e["characters"]))
        self.dm.toggle_evidence(inv["id"], "event", wrong["id"])            # Yanlış tahmin
        self.dm.toggle_evidence(inv["id"], "event", wrong["id"])            # Kaldır ...
        self.dm.toggle_evidence(inv["id"], "event", wrong["id"])            # ... aynı yanlış iki kez sayılmaz
        self.assertEqual(inv["goal"]["wrong"], 1)
        first = self.dm.case_hint(inv["id"])                                 # 1. ipucu: tür ve dönem
        self.assertIsNone(first["key"])
        self.assertIn("yıllar", first["text"])
        second = self.dm.case_hint(inv["id"])                                # 2. ipucu: cevabın adı
        self.assertEqual(second["key"], answer)
        with self.assertRaises(ValueError):
            self.dm.case_hint(inv["id"])                                     # Başka ipucu yok
        self.dm.toggle_evidence(inv["id"], *self.dm.split_key(answer))
        status = self.dm.goal_status(inv)
        self.assertTrue(status["solved"])
        self.assertEqual(status["stars"], 1)                                 # 2 ipucu + 1 yanlış = 3 ceza
        self.assertTrue(inv["conclusion"].startswith("Olay köprüsü bulundu"))
        with self.assertRaises(ValueError):
            self.dm.toggle_evidence(inv["id"], *self.dm.split_key(answer))   # Cevap panodan kaldırılamaz
        verdicts = {i["id"]: i["verdict"] for i in self.dm.evidence_items(inv)}
        self.assertEqual(verdicts[wrong["id"]], "yanlis")
        self.assertEqual(verdicts[self.dm.split_key(answer)[1]], "dogru")

    def test_common_link_case(self):
        for level, check in (("kolay", lambda n: n >= 3), ("orta", lambda n: n == 2), ("zor", lambda n: n == 1)):
            inv = self.dm.create_case("ortak", level, rng=random.Random(4))
            goal = inv["goal"]
            answers = self.dm._common_neighbors(inv["subject_id"], goal["target"], goal["rel"])
            self.assertTrue(check(len(answers)), (level, answers))
            for char_id in answers:                                          # Graph: ikisine de doğrudan bağlı
                self.assertIsNotNone(self.dm.graph.get_edge(inv["subject_id"], char_id))
                self.assertIsNotNone(self.dm.graph.get_edge(goal["target"], char_id))
        answer = sorted(answers)[0]
        self.dm.toggle_evidence(inv["id"], "character", inv["subject_id"])  # Sorudaki kişi tahmin sayılmaz
        self.assertEqual(goal["wrong"], 0)
        self.dm.toggle_evidence(inv["id"], "character", answer)
        status = self.dm.goal_status(inv)
        self.assertTrue(status["solved"])
        self.assertEqual(status["stars"], 3)                                 # İpucusuz, yanlışsız
        self.assertGreaterEqual(goal["seconds"], 0)

    def test_hidden_suspect_case_uses_clue_queue(self):
        inv = self.dm.create_case("supheli", "orta", start="wolverine", rng=random.Random(6))
        goal = inv["goal"]
        self.assertEqual(inv["subject_kind"], "")                            # Konu yok: kim olduğu gizli
        self.assertEqual(inv["evidence"], [])
        self.assertEqual(len(goal["clues_shown"]), 2)                         # Orta: 2 ipucu açık başlar
        all_clues = goal["clues_shown"] + goal["clue_queue"]
        self.assertTrue(all("wolverine" not in c.lower() for c in all_clues))   # Ad hiçbir ipucunda yok
        self.assertTrue(all_clues[0].startswith("Marvel evreninden"))         # Belirsizden belirgine
        self.assertEqual(self.dm.goal_status(inv)["target_name"], "???")
        self.assertNotIn("Wolverine", self.dm.investigation_report(inv))     # Rapor da ele vermez
        nxt = goal["clue_queue"][0]
        self.assertEqual(self.dm.case_hint(inv["id"])["text"], nxt)          # DEQUEUE: sıradaki ipucu
        self.assertEqual(goal["clues_shown"][-1], nxt)
        self.dm.toggle_evidence(inv["id"], "character", "batman")            # Yanlış suçlama
        self.assertEqual(goal["wrong"], 1)
        self.dm.toggle_evidence(inv["id"], "character", "wolverine")         # Doğru suçlama
        status = self.dm.goal_status(inv)
        self.assertTrue(status["solved"])
        self.assertEqual(status["stars"], 2)                                 # 1 ipucu + 1 yanlış (1 ceza bağışlı)
        self.assertEqual(inv["title"], "Gizli Şüpheli: Wolverine")
        with self.assertRaises(ValueError):
            self.dm.toggle_evidence(inv["id"], "character", "wolverine")     # Suçlu panodan kaldırılamaz
        reloaded = DataManager().get_investigation(inv["id"])                # Kuyruk kalıcı
        self.assertEqual(reloaded["goal"]["clue_queue"], goal["clue_queue"])

    def test_case_stats_and_rank(self):
        self.assertEqual(self.dm.case_stats()["rank"], "Çaylak Dedektif")
        for start in ("wolverine", "batman"):
            inv = self.dm.create_case("supheli", "kolay", start=start, rng=random.Random(1))
            self.dm.toggle_evidence(inv["id"], "character", start)
        stats = self.dm.case_stats()
        self.assertEqual(stats["solved"], 2)
        self.assertEqual(stats["stars"], 6)
        self.assertEqual(stats["by_type"]["supheli"]["solved"], 2)
        self.assertEqual(stats["rank"], "Müfettiş")                          # 5 yıldız ve üstü
        self.assertEqual(stats["next_rank"], "Dedektif")

    def test_legacy_link_case_still_loads(self):
        inv = self.new("Eski vaka", "character", "joker")
        inv["goal"] = {"type": "baglanti", "target": "green-goblin", "optimal": 4, "level": "zor",
                       "hints": 0, "last_hint": "batman", "solved_at": "", "stars": 0}
        self.dm.save_user()
        reloaded = DataManager().get_investigation(inv["id"])
        self.assertEqual(reloaded["goal"]["type"], "zincir")                 # 1.7.0 kaydı yeni türe çevrilir
        status = DataManager().goal_status(reloaded)
        self.assertEqual(status["hint"]["key"], "character:batman")          # Eski ipucu biçimi de okunur
        self.assertFalse(status["solved"])

    def test_context_uses_graph(self):
        inv = self.new("Batman", "character", "batman")
        context = self.dm.investigation_context(inv)
        ids = {c["id"] for c in context["characters"]}
        self.assertIn("joker", ids)                           # Graph komşusu
        self.assertIn("the-killing-joke", [c["id"] for c in context["comics"]])
        self.assertIn("flashpoint", [e["id"] for e in context["events"]])

    def test_complete_requires_conclusion_and_locks(self):
        inv = self.new("Kilit testi")
        with self.assertRaises(ValueError):
            self.dm.complete_investigation(inv["id"])         # Sonuç yazılmamış
        self.dm.set_conclusion(inv["id"], "Çözüldü.")
        self.dm.complete_investigation(inv["id"])
        with self.assertRaises(PermissionError):
            self.dm.add_note(inv["id"], "Kilitli dosyaya not")

    def test_history_stack_is_lifo_and_persisted(self):
        ids = []
        for title in ("Birinci", "İkinci", "Üçüncü"):
            inv = self.new(title)
            self.dm.set_conclusion(inv["id"], "Sonuç")
            self.dm.complete_investigation(inv["id"])        # PUSH
            ids.append(inv["id"])
        self.assertEqual([i["id"] for i in self.dm.history_list()], ids[::-1])   # Üstte en son tamamlanan

        reloaded = DataManager()
        self.assertEqual(reloaded.last_completed()["id"], ids[2])
        self.assertEqual(reloaded.reopen_last_completed()["id"], ids[2])        # POP: son giren ilk çıkar
        self.assertEqual(reloaded.reopen_last_completed()["id"], ids[1])
        self.assertEqual(reloaded.get_investigation(ids[1])["status"], "acik")
        self.assertEqual(reloaded.get_investigation(ids[0])["status"], "tamamlandi")

    def test_delete_removes_from_middle_of_stack(self):
        ids = []
        for title in ("A", "B", "C"):
            inv = self.new(title)
            self.dm.set_conclusion(inv["id"], "Sonuç")
            self.dm.complete_investigation(inv["id"])
            ids.append(inv["id"])
        self.dm.delete_investigation(ids[1])                  # Ortadaki eleman
        self.assertEqual(self.dm.investigation_history.to_list(), [ids[0], ids[2]])   # Sıra korunur
        self.assertIsNone(self.dm.get_investigation(ids[1]))

    def test_queue_with_events_and_investigate_next(self):
        self.assertTrue(self.dm.enqueue_research("civil-war", "event"))
        self.assertTrue(self.dm.enqueue_research("thor"))
        self.assertFalse(self.dm.enqueue_research("civil-war", "event"))
        with self.assertRaises(ValueError):
            self.dm.enqueue_research("olmayan-olay", "event")

        reloaded = DataManager()
        inv, created, item = reloaded.investigate_next_in_queue()      # DEQUEUE: ilk eklenen
        self.assertTrue(created)
        self.assertEqual((item["kind"], item["id"]), ("event", "civil-war"))
        self.assertEqual(inv["subject_id"], "civil-war")
        # Aynı konu tekrar sıraya girip çekilirse yeni dosya açılmaz, mevcut açık dosya kullanılır
        reloaded.dequeue_research()                                      # thor
        reloaded.enqueue_research("civil-war", "event")
        again, created_again, _ = reloaded.investigate_next_in_queue()
        self.assertFalse(created_again)
        self.assertEqual(again["id"], inv["id"])
        self.assertEqual(reloaded.investigate_next_in_queue(), (None, False, None))   # Kuyruk boş

    def test_remove_from_queue_keeps_order(self):
        for char_id in ("thor", "loki", "hulk"):
            self.dm.enqueue_research(char_id)
        self.dm.remove_from_research_queue("loki")
        self.assertEqual([i["id"] for i in self.dm.research_queue], ["thor", "hulk"])

    def test_corrupt_investigation_record_is_repaired(self):
        self.dm.user["investigations"].append({"id": "inv-99", "status": "tamamlandi", "notes": "bozuk"})
        self.dm.save_user()
        reloaded = DataManager()
        inv = reloaded.get_investigation("inv-99")
        self.assertEqual(inv["notes"], [])
        self.assertEqual(reloaded.last_completed()["id"], "inv-99")   # Kilitli kalmaz: yığına eklendi


class EventTests(unittest.TestCase):
    def setUp(self):
        fresh_db()
        self.dm = DataManager()

    def form(self, **values):
        base = {"title": "Gotham Karanlığı", "universe": "DC", "year": "2020", "characters": "Batman, Robin"}
        base.update(values)
        return base

    def test_seed_events_and_sorting(self):
        self.assertEqual(len(self.dm.events), 39)
        by_year = [e["id"] for e in self.dm.search_events(sort="year")]
        self.assertEqual(by_year[0], "dark-phoenix-saga")                  # 1980
        self.assertEqual(by_year[-1], "darkseid-war")                      # 2015
        dc_story = [e["id"] for e in self.dm.search_events(universe="DC", sort="story")]
        self.assertEqual(dc_story[:3], ["crisis-on-infinite-earths", "batman-year-one", "the-killing-joke"])
        joker = [e["id"] for e in self.dm.search_events("joker")]
        self.assertEqual(joker[0], "the-killing-joke")                     # Başlıkta geçen önce
        self.assertIn("a-death-in-the-family", joker)                       # Karakter olarak geçenler de bulunur

    def test_event_validation(self):
        for bad in ({"title": ""}, {"year": ""}, {"year": "abc"}, {"year": "1800"},
                    {"year": "2000", "end_year": "1999"}, {"story_order": "0"}, {"universe": "Yok"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.dm.add_event(self.form(**bad))

    def test_add_update_delete_user_event(self):
        event, unknown = self.dm.add_event(self.form(characters="Batman, Kimse", comics=["the-killing-joke", "yok"]))
        self.assertEqual(unknown, ["Kimse"])
        self.assertEqual(event["characters"], ["batman"])
        self.assertEqual(event["comics"], ["the-killing-joke"])
        self.assertEqual(event["end_year"], 2020)               # Bitiş yılı boşsa başlangıç yılı
        self.assertIn(event["id"], [e["id"] for e in DataManager().events_for_character("batman")])

        self.dm.update_event(event["id"], self.form(title="Gotham Karanlığı II", story_order="7"))
        reloaded = DataManager()
        self.assertEqual(reloaded.get_event(event["id"])["story_order"], 7)

        reloaded.enqueue_research(event["id"], "event")
        inv = reloaded.create_investigation({"title": "Olay", "subject_kind": "character", "subject_id": "batman"})
        reloaded.toggle_evidence(inv["id"], "event", event["id"])
        reloaded.delete_event(event["id"])
        self.assertNotIn(event["id"], DataManager().events)
        self.assertEqual(len(reloaded.research_queue), 0)        # Kuyruktan da çıktı
        self.assertEqual(reloaded.get_investigation(inv["id"])["evidence"], [])   # Kanıttan da çıktı

    def test_builtin_event_protected(self):
        with self.assertRaises(PermissionError):
            self.dm.delete_event("civil-war")
        with self.assertRaises(PermissionError):
            self.dm.update_event("civil-war", self.form())

    def test_deleting_character_cleans_everything(self):
        char = self.dm.add_character({"name": "Gölge Ajan", "universe": "DC"})
        event, _ = self.dm.add_event(self.form(characters="Gölge Ajan"))
        self.dm.enqueue_research(char["id"])
        inv = self.dm.create_investigation({"title": "Ajan", "subject_kind": "character", "subject_id": "batman"})
        self.dm.toggle_evidence(inv["id"], "character", char["id"])
        self.dm.delete_character(char["id"])
        reloaded = DataManager()
        self.assertEqual(reloaded.get_event(event["id"])["characters"], [])
        self.assertEqual(len(reloaded.research_queue), 0)
        self.assertEqual(reloaded.get_investigation(inv["id"])["evidence"], [])


if __name__ == "__main__":
    unittest.main()
