"""
storage.py — JSON tabanlı kalıcı veri saklama.

İKİ KATMANLI VERİ SİSTEMİ
  data/seed/  -> Uygulamayla gelen hazır veriler (karakterler, ilişkiler,
                 yer tutucu çizgi roman kayıtları). Program bu dosyaları SADECE OKUR.
  data/db/    -> Kullanıcının oluşturduğu her şey (kendi karakterleri,
                 ilişkileri, favorileri, okuma geçmişi, araştırma kuyruğu...).

Program açılırken iki katman birleştirilir. Hazır kayıtlar "builtin": True,
kullanıcı kayıtları "builtin": False olarak işaretlenir. Kullanıcı yalnızca
builtin=False olan kayıtları düzenleyip silebilir.

GÜVENLİ YAZMA
  Dosya önce geçici bir dosyaya yazılır, sonra os.replace ile asıl dosyanın
  yerine konur. Böylece yazma sırasında elektrik kesilse bile eski dosya
  bozulmaz. Okunamayan (bozuk) bir JSON dosyası silinmez; ".bozuk" uzantısıyla
  yedeklenir ve program boş veriyle çalışmaya devam eder.
"""

import copy
import json
import logging
import os
from datetime import datetime

log = logging.getLogger(__name__)


class JsonStore:
    def __init__(self, db_dir, seed_dir):
        self.db_dir = db_dir
        self.seed_dir = seed_dir
        self.version = 0       # Her kayıtta artar: sayfalar "veri değişti mi?" sorusunu buna bakarak yanıtlar
        self.warnings = []     # Açılışta kullanıcıya gösterilecek uyarılar
        os.makedirs(db_dir, exist_ok=True)

    # ------------------------------------------------------------------ OKUMA
    def _read_json(self, path, default):
        """JSON dosyasını okur. Dosya yoksa default döner; bozuksa yedekler."""
        if not os.path.exists(path):
            return copy.deepcopy(default)
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError) as error:
            log.exception("JSON okunamadı: %s", path)
            backup = f"{path}.{datetime.now():%Y%m%d-%H%M%S}.bozuk"
            try:
                os.replace(path, backup)
                message = (f"'{os.path.basename(path)}' dosyası bozuk olduğu için okunamadı. "
                           f"Yedeği şuraya alındı: {os.path.basename(backup)}")
            except OSError:
                message = f"'{os.path.basename(path)}' okunamadı: {error}"
            self.warnings.append(message)
            return copy.deepcopy(default)

    def load_seed(self, name):
        """data/seed/<name>.json — uygulamanın hazır verileri (liste)."""
        data = self._read_json(os.path.join(self.seed_dir, f"{name}.json"), [])
        return data if isinstance(data, list) else []

    def load_db(self, name, default):
        """data/db/<name>.json — kullanıcı verileri."""
        data = self._read_json(os.path.join(self.db_dir, f"{name}.json"), default)
        if not isinstance(data, type(default)):
            self.warnings.append(f"'{name}.json' beklenmeyen biçimde; varsayılan veri kullanıldı.")
            return copy.deepcopy(default)
        return data

    def load_collection(self, name):
        """Hazır kayıtlar + kullanıcı kayıtları (her biri builtin bayrağıyla)."""
        records = []
        for item in self.load_seed(name):
            if isinstance(item, dict):
                item["builtin"] = True
                records.append(item)
        for item in self.load_db(name, []):
            if isinstance(item, dict):
                item["builtin"] = False
                records.append(item)
        return records

    # ------------------------------------------------------------------ YAZMA
    def save_db(self, name, data):
        """Veriyi data/db/<name>.json dosyasına güvenli şekilde yazar."""
        path = os.path.join(self.db_dir, f"{name}.json")
        temp_path = path + ".tmp"
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
        self.version += 1

    def save_user_records(self, name, records):
        """Koleksiyondaki SADECE kullanıcı kayıtlarını (builtin=False) kaydeder.
        Hazır kayıtlar zaten seed klasöründe olduğu için tekrar yazılmaz.
        Alt çizgiyle başlayan alanlar (ör. _missing) program çalışırken hesaplanan
        geçici bilgilerdir; dosyaya yazılmaz."""
        user_records = []
        for record in records:
            if not record.get("builtin"):
                clean = {k: v for k, v in record.items() if k != "builtin" and not k.startswith("_")}
                user_records.append(clean)
        self.save_db(name, user_records)
