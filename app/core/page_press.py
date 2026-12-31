"""
page_press.py — Okuyucunun matbaası: çizgi roman sayfalarını ayrı bir süreçte çizer.

PDF motoru (PyMuPDF) bir sayfayı çizerken Python'un kilidini bırakmaz. Taranmış ağır bir sayfa bu yüzden yan iş parçacığında
bile çizilse pencereyi 175-370 ms dondururdu. Sayfaları ikinci, penceresiz bir Python süreci çizer; arayüz o sırada akar:

    order(dosya, sayfa, ölçek)  --istek borusu-->  matbaa süreci  --hazır resim-->  Future

Süreç program boş kalınca ya da ilk çizgi roman açılınca başlar, program kapanınca biter. Açılamazsa ready() hep False
döner ve okuyucu sayfaları eskisi gibi kendisi çizer.
"""

import contextlib
import logging
import os
import pickle
import subprocess
import sys

from PIL import Image

from app import config
from app.core import courtesy
from app.core.comic_reader import ComicDocument, ComicOpenError, engine

log = logging.getLogger(__name__)
_opening = None                  # süreci başlatan iş (Future)
_process = None                  # matbaa süreci
_awake = False                   # süreç motorunu yükledi, istek bekliyor


# =====================================================================
# PROGRAMIN TARAFI
# =====================================================================
def _line():
    """İstekler tek sıradan gider: süreç aynı anda bir sayfa çizer."""
    return courtesy.pool("matbaa", 1)


def start():
    """Matbaayı arka planda açar (~0,5 saniye). Açıksa ya da açılıyorsa bir şey yapmaz."""
    global _opening
    if _opening is None:
        _opening = _line().submit(_open)


def _open():
    global _process, _awake
    try:
        _process = process = subprocess.Popen(
            [sys.executable, *(["--matbaa"] if config.FROZEN else ["-m", "app.core.page_press"])], cwd=config.BASE_DIR, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _awake = pickle.load(process.stdout)
    except (OSError, EOFError, pickle.UnpicklingError):
        if _opening is not None:                 # (program kapanırken yarıda kesilmesi olağandır)
            log.warning("Matbaa açılamadı; sayfaları okuyucu kendisi çizecek", exc_info=True)


def ready():
    return _awake and _process is not None and _process.poll() is None


def order(path, page, scale):
    """Sayfayı ısmarlar. Dönen Future, resmi (PIL.Image) ya da sayfa bozuksa ComicOpenError'ı taşır."""
    return _line().submit(_ask, _process, path, page, scale)


def _ask(process, path, page, scale):
    pickle.dump((path, page, scale), process.stdin)
    process.stdin.flush()
    answer = pickle.load(process.stdout)
    if isinstance(answer, str):
        raise ComicOpenError(answer)
    return Image.frombytes("RGB", *answer) if answer else None


def release(wait=False):
    """Matbaa açık tuttuğu dosyayı bırakır (Windows, başka bir sürecin açık tuttuğu dosyayı sildirmez).
    wait: bırakana kadar beklenir; dosyalar silinmeden ya da değiştirilmeden önce."""
    if ready():
        job = order(None, None, None)
        if wait:
            try:
                job.result(3)
            except (OSError, EOFError):          # (süre dolması da bir OSError'dır)
                log.warning("Matbaa dosyayı bırakamadı", exc_info=True)


def stop():
    """Program kapanıyor."""
    global _opening, _process, _awake
    process, _opening, _process, _awake = _process, None, None, False
    if process is not None:
        process.kill()
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            process.wait(2)
            process.stdin.close()
            process.stdout.close()


# =====================================================================
# MATBAA SÜRECİ
# =====================================================================
def serve():
    """İstekleri sırayla okur, resimleri yollar. Program kapanınca (ya da çökerse) istek borusu kapanır, süreç de biter."""
    requests, answers = sys.stdin.buffer, os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)                                # motorun yazdığı uyarılar resimlerin arasına karışmasın

    def send(answer):
        pickle.dump(answer, answers, pickle.HIGHEST_PROTOCOL)
        answers.flush()

    engine()
    send(True)
    document = None                              # son istenen dosya açık tutulur
    while True:
        try:
            path, page, scale = pickle.load(requests)
        except EOFError:
            return
        if document is not None and (page is None or document.path != path):
            document.close()
            document = None
        if page is None:
            send(None)
            continue
        try:
            document = document or ComicDocument(path)
            picture = document.render(page, scale)
            send((picture.size, picture.tobytes()))
        except ComicOpenError as error:
            send(str(error))


if __name__ == "__main__":
    serve()
