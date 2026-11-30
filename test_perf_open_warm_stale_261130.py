# -*- coding: utf-8 -*-
"""261130-6: 한 번 연 PDF 를 시간이 지난 뒤 다시 열어도 메인이 서지 않는다 (응답성 SOT §4.9·§6).

근거: 1.1.0 오래 켜 두기(soak4, 33.7분) — 30초 전에 연 PDF 를 `open_pdf` 로 다시 열 때 메인이 `fitz.open` 안에서 1.08초 섰다
(메인 CPU 31ms·읽기 2.5MB — 디스크·백신 대기). 종전 `is_warm` 은 '이 프로세스가 한 번 연 파일' 을 끝까지 따뜻하다고 보아
데우기(배경 파이썬 `read`)를 건너뛰고 메인이 곧바로 열었다. PyMuPDF 는 열기 동안 GIL 을 쥐므로 `fitz.open` 을 배경 스레드로
옮겨도 메인이 똑같이 선다 — 고침은 '방금 데운 것이 아니면 늘 배경에서 다시 데운 뒤 연다'.

검사는 디스크를 흉내 낸다: 파이썬 `read`(`warm_read`)로 최근 2초 안에 데운 적이 없는 파일을 **메인 스레드가** `fitz.open` 하면
1.2초 걸린다(GIL 을 쥔 C 호출처럼 메인이 선다). 시간이 지나는 것은 가짜 시계(`OFF`)로 — 실제로 기다리지 않는다.

A. `open_pdf` 로 한 번 연 a 를 60초 뒤 다시 — 하트비트 최장 < 1초(수정 전 1.2초+), 본문이 a
B. 책갈피창 파일 줄을 실제 마우스로 눌러 60초 전에 연 b 로 — 하트비트 최장 < 1초, 본문이 b
C. 방금 연 파일을 곧바로 다시 열면 데우지 않고 그 자리에서 연다(종전 그대로)
D. 데우기(`warm_read(limit=WARM_LIMIT)`)가 큰 파일의 뒤쪽(trailer·xref)까지 읽는다
E. 데우는 중 잇따라 열면 나중 것만 — 지나온 파일은 메인이 열지 않는다
F. 손상 PDF — 예외가 슬롯 밖으로 나가지 않고 앞 문서 그대로·상태줄에 알림
G. 데우는 중 창을 닫으면 닫힌 창에 열지 않는다
(검사 작성 SOT §14.7.2 — 실제 이벤트, 수정 전 코드로 A·B·D·F·G 실패 확인)
"""
import os, sys, time, tempfile, shutil, threading, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"          # 검사 작성 SOT §14.7
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

import fitz
from PyQt6.QtCore import Qt, QStandardPaths, QCoreApplication, QTimer
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "다시 열기 데우기", echo=False)      # 검사 작성 SOT §14.7.2 의 6
QStandardPaths.setTestModeEnabled(True)                                # 검사 작성 SOT §14.7.2 의 3
QCoreApplication.setApplicationName("polypdf_warm_stale_%d" % os.getpid())
fails = []
slot_errors = []
sys.excepthook = lambda t, v, tb: slot_errors.append(f"{t.__name__}: {v}")   # 슬롯 밖으로 나온 예외(PyQt 는 기본이 중단)


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(ms, until=None):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(5)
        if until is not None and until():
            break


# ── 가짜 시계·디스크 ──
import viewer.workers as W
OFF = [0.0]


def clock():
    return time.monotonic() + OFF[0]


W._clock = clock                                   # 고친 코드의 따뜻함 시계(없던 코드에는 그냥 남는 속성)
_norm = lambda p: os.path.normcase(os.path.abspath(str(p)))
last_read = {}                                     # 파이썬 read 로 데운 때(가짜 시계)
tracked = set()
main_opens = []                                    # (파일, 걸린 초)
COLD_S = 1.2
_owarm = W.warm_read
WARM_DELAY = [0.0]


def _spy_warm(path, *a, **k):
    if WARM_DELAY[0]:
        time.sleep(WARM_DELAY[0])                   # 백신 검사가 늦는 파일(배경 — GIL 을 놓는다)
    r = _owarm(path, *a, **k)
    last_read[_norm(path)] = clock()
    return r


W.warm_read = _spy_warm
_oopen = fitz.open


def _spy_open(*a, **k):
    if a and isinstance(a[0], (str, os.PathLike)) and threading.current_thread() is threading.main_thread():
        n = _norm(a[0])
        if n in tracked:
            t = last_read.get(n)
            slow = t is None or clock() - t > 2.0
            if slow:
                time.sleep(COLD_S)                  # 데우지 않은 디스크 — 메인이 C 호출 안에서 선다
            main_opens.append((Path(n).stem, slow))
    return _oopen(*a, **k)


fitz.open = _spy_open

# ── 하트비트 ──
beat = {"last": None, "max": 0.0}


def _tick():
    now = time.perf_counter()
    if beat["last"] is not None:
        beat["max"] = max(beat["max"], now - beat["last"])
    beat["last"] = now


hb = QTimer(); hb.setInterval(20); hb.timeout.connect(_tick)


def beat_reset():
    beat["last"] = time.perf_counter(); beat["max"] = 0.0


root = Path(tempfile.mkdtemp(prefix="polypdf_warm_stale_"))
try:
    for n in ("a", "b", "c"):
        d = fitz.open()
        for k in range(4):
            d.new_page().insert_text((50, 80), f"{n} p{k}")
        d.save(str(root / f"{n}.pdf")); d.close()
        tracked.add(_norm(root / f"{n}.pdf"))
    (root / "bad.pdf").write_bytes(b"this is not a pdf at all\n" * 200)
    tracked.add(_norm(root / "bad.pdf"))
    A, B, C, BAD = (str(root / f"{n}.pdf") for n in ("a", "b", "c", "bad"))

    from test_fixtures import wait_main_open
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1200, 800); mw.show(); app.processEvents()
    mv = mw.main_view
    hb.start()

    def cur():
        f = mv.current_file()
        return Path(f).stem if f else None

    def open_and_wait(p, ms=6000):
        mw.open_pdf(Path(p))
        wait_main_open(mw, ms / 1000)
        spin(ms, until=lambda: cur() == Path(p).stem)
        spin(300)

    open_and_wait(A)
    open_and_wait(B)
    chk(cur() == "b" and not slot_errors, "준비 — a·b 를 차례로 열었다", f"{cur()} {slot_errors}")

    # ── A ──
    OFF[0] += 60.0
    del main_opens[:]
    beat_reset()
    open_and_wait(A)
    chk(cur() == "a", "A 60초 뒤 open_pdf(a) — 본문이 a", str(cur()))
    chk(beat["max"] < 1.0, "A 하트비트 최장 < 1초", "%.2fs · 메인 열기 %s" % (beat["max"], main_opens))
    chk(not any(s for _n, s in main_opens), "A 메인 fitz.open 은 데운 뒤에만", str(main_opens))

    # ── C ──
    mw.open_pdf(Path(A))
    chk(not mw._main_opening() and cur() == "a", "C 방금 연 a 를 곧바로 다시 — 데우지 않고 그 자리에서", f"opening={mw._main_opening()}")
    spin(300)

    # ── B 책갈피창 실제 클릭 ──
    bt = mw.bookmark_tree
    bt.load_folder(root); spin(1200)
    try:
        bt.set_tree_view(False)
    except Exception:
        pass
    bt.btn_edit.setChecked(False); spin(200)
    row = {Path(n.data(0, bt.DATA_FILE)).stem: n for n in bt._iter_file_nodes()}
    chk("b" in row, "B 준비 — 책갈피창에 b 줄", str(list(row)))
    if "b" in row:
        spin(2500)                                  # 목록 표식 검사(배경)가 남긴 따뜻함이 지나가게(가짜 시계도 넘긴다)
        OFF[0] += 60.0
        del main_opens[:]
        it = row["b"]
        bt.tree.scrollToItem(it)
        rect = bt.tree.visualItemRect(it)
        beat_reset()
        QTest.mouseClick(bt.tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center())
        spin(6000, until=lambda: cur() == "b")
        spin(300)
        chk(cur() == "b", "B 책갈피창 b 줄 클릭 — 본문이 b", str(cur()))
        chk(beat["max"] < 1.0, "B 하트비트 최장 < 1초", "%.2fs · 메인 열기 %s" % (beat["max"], main_opens))
        chk(not any(s for _n, s in main_opens), "B 메인 fitz.open 은 데운 뒤에만", str(main_opens))

    # ── F 손상 PDF(책갈피창 줄 클릭) ──
    row = {Path(n.data(0, bt.DATA_FILE)).stem: n for n in bt._iter_file_nodes()}
    chk("bad" in row, "F 준비 — 책갈피창에 bad 줄", str(list(row)))
    if "bad" in row:
        del slot_errors[:]
        it = row["bad"]
        bt.tree.scrollToItem(it)
        QTest.mouseClick(bt.tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         bt.tree.visualItemRect(it).center())
        spin(400); wait_main_open(mw, 6); spin(600)
        msg = mw.status.currentMessage()
        chk(not slot_errors, "F 손상 PDF — 예외가 슬롯 밖으로 나가지 않는다", str(slot_errors))
        chk(cur() == "b", "F 앞 문서(b) 그대로", str(cur()))
        chk("bad.pdf" in msg, "F 상태줄에 열 수 없다는 알림(파일 이름)", repr(msg))
        beat_reset(); spin(300)
        chk(beat["max"] < 1.0, "F 뒤에도 창이 돈다", "%.2fs" % beat["max"])

    # ── D 뒤쪽까지 데우기 ──
    big = root / "big.pdf"
    d = fitz.open(); pg = d.new_page()
    blob = os.urandom(14 * 1024 * 1024)
    xref = d.get_new_xref(); d.update_object(xref, "<<>>"); d.update_stream(xref, blob, compress=False)
    pg.insert_text((50, 80), "big")
    d.save(str(big)); d.close()
    size = big.stat().st_size
    reads = []
    import builtins
    _bopen = builtins.open

    class _F:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def seek(self, *a):
            return self.f.seek(*a)

        def read(self, *a):
            b = self.f.read(*a)
            reads.append(self.f.tell())
            return b

        def __getattr__(self, k):
            return getattr(self.f, k)

    W.open = lambda p, *a, **k: _F(_bopen(p, *a, **k))
    try:
        _owarm(str(big), limit=W.WARM_LIMIT)
    finally:
        del W.open
    far = max(reads) if reads else 0
    chk(size > W.WARM_LIMIT + 4 * 1024 * 1024 and far >= size,
        "D 데우기가 큰 파일(앞 한도 넘음)의 끝까지 — fitz.open 은 trailer·xref 부터", f"읽은 끝 {far} / 크기 {size}")

    # ── E 잇따라 열기 ──
    OFF[0] += 60.0
    WARM_DELAY[0] = 0.4
    del main_opens[:]
    mw.open_pdf(Path(A))
    spin(50)
    mw.open_pdf(Path(C))
    wait_main_open(mw, 6); spin(6000, until=lambda: cur() == "c"); spin(800)
    chk(cur() == "c", "E 데우는 중 a → c — 본문은 나중 것(c)", str(cur()))
    chk(all(n != "a" for n, _s in main_opens), "E 지나온 a 는 메인이 열지 않는다", str(main_opens))
    WARM_DELAY[0] = 0.0

    # ── G 데우는 중 닫기 ──
    OFF[0] += 60.0
    WARM_DELAY[0] = 0.6
    del main_opens[:]
    mw.open_pdf(Path(A))
    spin(30)
    mw.close()
    spin(1800)
    chk(cur() != "a" and all(n != "a" for n, _s in main_opens), "G 데우는 중 창을 닫으면 닫힌 창에 a 를 열지 않는다",
        f"{cur()} {main_opens}")
    chk(not slot_errors, "G 예외 없음", str(slot_errors))
    WARM_DELAY[0] = 0.0
finally:
    hb.stop()
    fitz.open = _oopen
    shutil.rmtree(root, ignore_errors=True)

print("\n%s — 실패 %d" % ("ALL PASS" if not fails else "FAIL", len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
