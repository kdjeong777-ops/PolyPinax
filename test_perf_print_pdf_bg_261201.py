# -*- coding: utf-8 -*-
"""261201-17: 인쇄 창 'PDF로 저장' 세 길은 메인 스레드에서 쓰지 않는다 (인쇄·다단 SOT §11.10.9, 응답성 SOT §4.4·§6 'BusyCursor + 동기 대기').

수정 전 실측(메인): 600쪽(쪽마다 그림) 전체 21.4초, 스크린샷 30장 46.3초 정지.
정지 시간은 기계마다 흔들리므로 **메인 스레드의 PDF 열기·쪽 뽑기·그림 넣기·저장·쓰기 열기 수**를 주로 보고(검사 작성 SOT §14.7.2),
하트비트 최장 정지는 넉넉한 기준(1초)으로 함께 본다.

A. 낱쪽 뽑기 `_export_pages_pdf`(300쪽) — 메인의 fitz 열기·insert_pdf·save·쓰기 열기 0번, 최장 정지 < 1초, 쪽 수·차례(떨어진 쪽 포함) 그대로.
B. 스크린샷 `_export_images_pdf` — 메인의 그림 넣기·save 0번, 쪽 수 = 그림 수. 읽을 그림이 없으면 False·대상 없음.
C. 임시 PDF 놓기 `_copy_pdf` — 메인의 쓰기 열기·shutil 복사 0번, 내용 같음, `.part` 남지 않음.
D. [취소] — 진행창의 [취소] 단추를 눌러(실제 이벤트) 멈추면 대상·`.part` 가 남지 않고 False.
E. 원본 막음 — 저장 창에서 본문에 연 파일(또는 원천)을 고르면 빈 값(쓰지 않음) + 알림.
수정 전 코드는 A·B·C·D·E 실패.
"""
import os, sys, time, tempfile, shutil, threading, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"          # 검사 작성 SOT §14.7
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(400, exit=True)

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QProgressDialog, QPushButton, QFileDialog
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_printpdf_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
import test_fixtures
from pathlib import Path
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(ms=800, until=None):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(10)
        if until is not None and until():
            break


MAIN = threading.main_thread()
ON = [False]
calls = []                                          # 메인 스레드에서 일어난 무거운 일


def _wrap(cls, name):
    orig = getattr(cls, name)

    def f(*a, **k):
        if ON[0] and threading.current_thread() is MAIN:
            calls.append("%s.%s" % (cls.__name__, name))
        return orig(*a, **k)
    setattr(cls, name, f)


for _c, _n in ((fitz.Document, "save"), (fitz.Document, "insert_pdf"), (fitz.Page, "insert_image")):
    _wrap(_c, _n)
_orig_open = fitz.open


def _open(*a, **k):
    if ON[0] and threading.current_thread() is MAIN and a:
        calls.append("fitz.open")
    return _orig_open(*a, **k)


fitz.open = _open
ROOT = [""]


def _hook(ev, args):
    if not ON[0] or threading.current_thread() is not MAIN:
        return
    try:
        if ev == "open":
            p, mode, flags = args
            if not isinstance(p, (str, bytes, os.PathLike)):
                return
            if not os.path.normcase(os.fsdecode(p)).startswith(os.path.normcase(ROOT[0])):
                return
            if (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                    (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
                calls.append("쓰기 열기 " + os.path.basename(os.fsdecode(p)))
        elif ev in ("shutil.copyfile", "os.replace"):
            calls.append(ev)
    except Exception:
        pass


sys.addaudithook(_hook)

gaps = []
_last = [0.0]


def _tick():
    t = time.perf_counter(); gaps.append(t - _last[0]); _last[0] = t


hb = QTimer(); hb.setInterval(20); hb.timeout.connect(_tick)


def measure(fn):
    calls.clear(); gaps.clear(); _last[0] = time.perf_counter()
    hb.start(); ON[0] = True
    t0 = time.perf_counter()
    try:
        r = fn()
    finally:
        ON[0] = False
    dt = time.perf_counter() - t0
    app.processEvents(); _tick(); hb.stop()
    return r, (max(gaps) if gaps else dt), list(calls)


root = tempfile.mkdtemp(prefix="polypdf_printpdf_")
ROOT[0] = root
try:
    import io
    from PIL import Image
    big = os.path.join(root, "big.pdf")
    s = _orig_open(test_fixtures.text_pdf())
    d = _orig_open()
    for _ in range(10):
        d.insert_pdf(s)                              # 300쪽
    s.close()
    b = io.BytesIO(); Image.effect_noise((900, 1200), 60).convert("RGB").save(b, "JPEG", quality=80)
    for pg in d:
        pg.insert_image(fitz.Rect(50, 300, 545, 800), stream=b.getvalue())
    d.save(big, deflate=True); d.close()
    NP = 300

    from viewer.app import MainWindow
    w = MainWindow(); w.resize(1000, 700); w.show()
    spin(1500)

    # ── A 낱쪽 뽑기 ─────────────────────────────────────────────────────
    o1 = os.path.join(root, "o1.pdf")
    ok, stall, cl = measure(lambda: w._export_pages_pdf(big, list(range(NP)), o1))
    chk(ok is True and os.path.exists(o1), "A 낱쪽 뽑기가 끝나고 파일이 생긴다", str(ok))
    chk(not cl, "A 메인 스레드의 fitz 열기·쪽 뽑기·저장·쓰기 열기 0번", str(sorted(set(cl))))
    chk(stall < 1.0, "A 하트비트 최장 정지 < 1초", "%.2f초" % stall)
    if os.path.exists(o1):
        with _orig_open(o1) as od:
            chk(od.page_count == NP, "A 쪽 수 그대로", str(od.page_count))
    chk(not os.path.exists(o1 + ".part"), "A `.part` 가 남지 않는다")
    o1b = os.path.join(root, "o1b.pdf")
    sel = [5, 6, 7, 2, 9]
    w._export_pages_pdf(big, sel, o1b)
    with _orig_open(big) as sd, _orig_open(o1b) as od:
        want = [sd[p].get_text()[:60] for p in sel]
        got = [od[i].get_text()[:60] for i in range(od.page_count)]
    chk(got == want, "A 떨어진 쪽·거꾸로 쪽도 고른 차례 그대로", str(len(got)))

    # ── B 스크린샷 ──────────────────────────────────────────────────────
    imgs = []
    for i in range(4):
        p = os.path.join(root, "s%d.png" % i)
        Image.new("RGB", (640, 400), (i * 40, 90, 160)).save(p)
        imgs.append(p)
    o2 = os.path.join(root, "o2.pdf")
    ok, stall, cl = measure(lambda: w._export_images_pdf(imgs, o2))
    chk(ok is True and os.path.exists(o2), "B 스크린샷 PDF 가 생긴다", str(ok))
    chk(not cl, "B 메인 스레드의 그림 넣기·저장·쓰기 열기 0번", str(sorted(set(cl))))
    if os.path.exists(o2):
        with _orig_open(o2) as od:
            chk(od.page_count == 4, "B 쪽 수 = 그림 수", str(od.page_count))
    bad = os.path.join(root, "bad.png"); Path(bad).write_bytes(b"not an image")
    o2b = os.path.join(root, "o2b.pdf")
    n_seen = len(guard.seen)
    ok = w._export_images_pdf([bad], o2b)
    chk(ok is False and not os.path.exists(o2b) and not os.path.exists(o2b + ".part"),
        "B 읽을 그림이 없으면 False·대상·.part 없음")
    chk(any("내보낼 이미지" in r[2] for r in guard.seen[n_seen:]), "B 읽을 그림이 없으면 알림", guard.report())

    # ── C 임시 PDF 놓기 ─────────────────────────────────────────────────
    o3 = os.path.join(root, "o3.pdf")
    Path(o3).write_bytes(b"old")                     # 이미 있는 대상(저장 창이 덮어쓰기를 물은 뒤)
    ok, stall, cl = measure(lambda: w._copy_pdf(big, o3))
    chk(ok is True and Path(o3).read_bytes() == Path(big).read_bytes(), "C 놓은 파일 = 임시 PDF", str(ok))
    chk(not cl, "C 메인 스레드의 쓰기 열기·복사·바꿔치기 0번", str(sorted(set(cl))))
    chk(not os.path.exists(o3 + ".part"), "C `.part` 가 남지 않는다")

    # ── D [취소] ────────────────────────────────────────────────────────
    slow = []
    for i in range(8):
        p = os.path.join(root, "n%d.png" % i)
        Image.effect_noise((2400, 1600), 50).convert("RGB").save(p)
        slow.append(p)
    o4 = os.path.join(root, "o4.pdf")
    clicked = []

    def _press_cancel():
        if clicked:
            return
        for dlg in QApplication.topLevelWidgets():
            if isinstance(dlg, QProgressDialog) and dlg.isVisible():
                for btn in dlg.findChildren(QPushButton):
                    if btn.isVisible() and btn.isEnabled():
                        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
                        clicked.append(btn.text())
                        return
    pc = QTimer(); pc.setInterval(50); pc.timeout.connect(_press_cancel); pc.start()
    ok = w._export_images_pdf(slow, o4)
    pc.stop()
    chk(bool(clicked), "D 진행창의 [취소] 단추를 누를 수 있다")
    chk(ok is False and not os.path.exists(o4), "D [취소] 하면 False·대상이 생기지 않는다", str(ok))
    chk(not os.path.exists(o4 + ".part"), "D [취소] 하면 `.part` 가 남지 않는다")
    # 큰 그림은 장마다 PyMuPDF C 호출이 GIL 을 0.3초대 쥔다 — 장 사이에 넘기지 않으면 배경이어도 메인이 굶는다(응답성 SOT §4 ⑦)
    o5 = os.path.join(root, "o5.pdf")
    ok, stall, cl = measure(lambda: w._export_images_pdf(slow[:5], o5))
    chk(ok is True and stall < 1.0, "D 큰 그림 5장 — 하트비트 최장 정지 < 1초", "%s %.2f초" % (ok, stall))

    # ── E 원본 막음 ─────────────────────────────────────────────────────
    from viewer.history import HistoryItem
    w._load_main(HistoryItem(big, 1, "", "bookmark"))
    spin(4000, until=lambda: os.path.normcase(w.main_view.current_file() or "") == os.path.normcase(big))
    _orig_gsf = QFileDialog.getSaveFileName
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (big, "PDF"))
    n_seen = len(guard.seen)
    try:
        got = w._save_pdf_dialog("x.pdf")
        other = os.path.join(root, "a.pdf")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (os.path.join(root, "o1.pdf"), "PDF"))
        got_src = w._save_pdf_dialog("x.pdf", sources=[os.path.join(root, "o1.pdf")])
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (other[:-4], "PDF"))
        got_new = w._save_pdf_dialog("x.pdf")
    finally:
        QFileDialog.getSaveFileName = _orig_gsf
    chk(got == "", "E 본문에 연 파일을 고르면 쓰지 않는다(빈 값)", repr(got))
    chk(got_src == "", "E 이 저장의 원천 파일을 고르면 쓰지 않는다", repr(got_src))
    chk(any("원본 파일에는 저장하지 않습니다" in r[2] for r in guard.seen[n_seen:]), "E 막을 때 알린다", guard.report())
    chk(got_new == other, "E 다른 이름은 그대로(.pdf 붙임)", repr(got_new))
    w.close(); spin(300)
finally:
    ON[0] = False
    shutil.rmtree(root, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)                 # 창 검사 — Qt 소멸 때의 크래시가 판정을 덮지 않게(검사 작성 SOT §14.7)
