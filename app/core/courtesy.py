"""
courtesy.py — Arka plandaki hazırlıklar arayüze yol verir.

Python aynı anda tek iş parçacığı yürütür. Arka planda yoğun bir hesap sürerken arayüz her küçük adımından sonra sıranın
yeniden kendisine gelmesini bekler: 2,4 ms'lik bir çizimin böyle 480 ms sürdüğü ölçüldü. Bu yüzden hazırlık yapan iş
parçacıkları (bkz. app/ui/warmup.py) adım aralarında give_way() çağırır: arayüz o sırada çiziyor ya da bir tıklamayı
işliyorsa bitene kadar, ekranda bir animasyon sürüyorsa o durana kadar uyurlar. Arayüz zaten bir iş parçacığının sonucunu
bekliyorsa durmazlar. Arayüzün kendisi çağırdığında give_way() hiçbir şey yapmaz.
"""

import math
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

IDLE = {"mainloop", "update", "wait_window", "wait_variable", "wait"}    # Tk burada olay, threading.wait ise bir iş parçacığını bekler
MOTION = .06                                     # son kareden sonra bu kadar süre "hareket var" sayılır
PATIENCE, SHOW, TURN = .25, 3.0, .1              # meşgul arayüz ve süren hareket en çok ne kadar beklenir; sonra ne kadar çalışılır

_main = threading.main_thread().ident
_thread = threading.local()                      # next: bu iş parçacığı arayüze en erken ne zaman yeniden bakacak
_thread.next = math.inf                          # arayüzün kendisi kimseye yol vermez
_closing = False
_pools = {}                                      # [VERİ YAPISI: DICTIONARY] ad -> iş parçacığı havuzu
_moved = 0.0                                     # ekrana son animasyon karesinin basıldığı an


class Closing(Exception):
    """Program kapanıyor: yarıdaki hazırlık bırakılır."""


def pool(name, threads, **options):
    """Adı verilen iş parçacığı havuzu (uçuş kareleri, dönen kartlar…). İlk istenişte kurulur, sonra hep aynısı kullanılır."""
    if name not in _pools:
        _pools[name] = ThreadPoolExecutor(threads, thread_name_prefix=name, **options)
    return _pools[name]


def stop():
    """Program kapanıyor: süren ve bekleyen hazırlıklar bırakılır (yoksa Python hepsinin bitmesini bekler)."""
    closing()
    for executor in _pools.values():
        executor.shutdown(wait=False, cancel_futures=True)
    _pools.clear()


def front():
    """Çağıran, arayüzün kendisi mi (ana iş parçacığı)?"""
    return threading.get_ident() == _main


def polite():
    """Bu iş parçacığı bundan sonra arayüze yol verir."""
    _thread.next = 0.0


def hurry(seconds=1.0):
    """Ekrandaki hareket bu işin sonucunu bekliyor (ör. kaydırılan haritanın zemini): bir süre yol verilmez."""
    if getattr(_thread, "next", math.inf) != math.inf:
        _thread.next = time.perf_counter() + seconds


def closing(on=True):
    global _closing
    _closing = on


def moving():
    """Ekrana bir animasyon karesi basıldı (bkz. animation.Tween, office.Painter)."""
    global _moved
    _moved = time.perf_counter()


def front_is_busy():
    """Arayüz şu an bir iş mi yapıyor? (Boştayken ana iş parçacığının en üstteki Python işlevi Tk'nin mainloop'udur.)"""
    frame = sys._current_frames().get(_main)
    return frame is not None and frame.f_code.co_name not in IDLE


def give_way():
    """Uzun işlerin adım aralarında çağrılır."""
    began = busy = now = time.perf_counter()     # busy: arayüzün meşgul kaldığı sürenin başı (hareket bitince saymaya başlar)
    if now < getattr(_thread, "next", math.inf):
        return
    nap = .002
    while not _closing:
        if now - _moved < MOTION:
            busy, late = now, now - began > SHOW
        elif front_is_busy():
            late = now - busy > PATIENCE
        else:
            break
        if late:                                 # yol verilen iş de hiç ilerleyemez olmasın
            _thread.next = now + TURN
            return
        time.sleep(nap)
        nap, now = min(.008, nap * 1.5), time.perf_counter()
    if _closing:
        raise Closing
    _thread.next = time.perf_counter() + .0005
