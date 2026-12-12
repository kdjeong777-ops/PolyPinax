# -*- coding: utf-8 -*-
"""노트 메모리 — 노트창 몫(261211-57 P1, 노트 SOT §13.1·응답성 SOT §9.2 '같은 조작을 되풀이해 느는 것도 결함').

두 PDF 의 노트를 번갈아 열고 조금 고치기를 되풀이한다 — 파이썬 객체 수·스레드 수·열린 notes.db 연결이 늘지 않는다.
그림 캐시 상한(P3) · PolyNote 목록은 쪽 단위로만 읽고 열람 이력 DB 연결을 남기지 않음(P5, 노트 SOT §13.1).
"""
import os, sys, time, gc, shutil, threading, tempfile, sqlite3
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_memory")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 메모리", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


def open_conns():
    """열린 sqlite 연결 수(sqlite3.Connection 은 약한 참조를 못 걸어 gc 로 센다)."""
    gc.collect()
    return sum(1 for o in gc.get_objects() if isinstance(o, sqlite3.Connection))


tmp = Path(tempfile.mkdtemp(prefix="note_mem_"))
src = Path(fx.text_pdf())
pdfs = []
for i in range(2):
    p = tmp / ("m%d.pdf" % i)
    shutil.copy(src, p)
    import fitz
    d = fitz.open(str(p)); d.set_metadata({"title": "m%d" % i}); d.saveIncr(); d.close()
    pdfs.append(p)

from viewer.app import MainWindow
mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1400, 900)
mw.show()
try:
    mw.act_toggle_search.setChecked(True); mw._sync_right_layout()
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}})
    c = mw._notes_ctl
    mw.search_tabs.setCurrentWidget(c.pane)
    ed = c.pane.editor

    mw.open_pdf(pdfs[0])                     # 2단에 두 문서를 열어 두고 활성 창만 바꾼다 — PDF 를 다시 여는 시간 없이 노트만 번갈아
    fx.wait_main_open(mw)
    mw._toggle_split(True)
    mw._set_active_pane(1)
    mw.open_pdf(pdfs[1])
    fx.wait_main_open()

    def round_(i):
        p = pdfs[i % 2]
        mw._set_active_pane(i % 2)
        ok = pump(lambda: c.pane.lbl_name.text() == p.name and not ed.isReadOnly(), 5)
        if not ok:
            raise SystemExit("노트창이 %s 를 읽지 못함 — %s" % (p.name, c.pane.lbl_notice.text()))
        ed.moveCursor(ed.textCursor().MoveOperation.End)
        QTest.keyClicks(ed, "r%d " % i)

    conn0 = open_conns()
    for i in range(10):                      # 데우기(처음 들여오는 것·캐시)
        round_(i)
    c.save_now(); c.queue.flush()
    pump(timeout=0.3)
    gc.collect()
    obj0, th0 = len(gc.get_objects()), threading.active_count()
    from PyQt6.QtCore import QTimer, QElapsedTimer
    gap = {"max": 0, "last": None}
    clk = QElapsedTimer(); clk.start()

    def _tick():                              # 최장 정지(응답성 SOT §5) — 20ms 타이머 사이 가장 긴 틈
        now = clk.elapsed()
        if gap["last"] is not None:
            gap["max"] = max(gap["max"], now - gap["last"])
        gap["last"] = now
    tm = QTimer(); tm.timeout.connect(_tick); tm.start(20)
    for i in range(10, 60):                  # 50번
        round_(i)
    tm.stop()
    c.save_now(); c.queue.flush()
    pump(timeout=0.3)
    gc.collect()
    obj1, th1 = len(gc.get_objects()), threading.active_count()
    grow = obj1 - obj0
    chk(grow < 20000, "노트 50번 번갈아 열기 — 파이썬 객체 수가 늘지 않는다(잡음 상한 2만)", "%d → %d (%+d)" % (obj0, obj1, grow))
    chk(gap["max"] < 1000, "노트 바꿈·쓰기 동안 최장 정지 < 1초", "%dms" % gap["max"])
    chk(th1 <= th0, "스레드 수가 늘지 않는다", "%d → %d" % (th0, th1))
    conn1 = open_conns()
    chk(conn1 <= conn0 + 1, "sqlite 연결이 늘지 않는다(노트 배경 줄의 하나만 더)", "%d → %d" % (conn0, conn1))
    # 그림 캐시 상한(§13.1, P3) — 노트를 열 때 미리 읽는 그림 합이 NOTE_IMG_CACHE_MAX_BYTES 를 넘지 않는다
    from viewer.notes import media, const
    from PyQt6.QtGui import QImage, QColor
    mdir = tmp / "media_cap"
    shas = []
    for k in range(8):
        im = QImage(1600, 1600, QImage.Format.Format_ARGB32); im.fill(QColor(k * 30, 10, 10))
        data, ext, w, h, sha = media.encode(im)
        media.write_media(mdir, data, ext, sha)
        shas.append(sha)
    cap = 3 * 1600 * 1600 * 4 + 10
    got = media.load_media(mdir, shas, cap=cap)
    used = sum(i.sizeInBytes() for i in got.values())
    chk(used <= cap and 0 < len(got) < len(shas), "그림 캐시 — 상한을 넘으면 거기서 멈춤(나머지는 자리표시)", "%d장 %dB / 상한 %dB" % (len(got), used, cap))
    chk(const.NOTE_IMG_CACHE_MAX_BYTES <= 64 * 1024 * 1024, "그림 캐시 상한 값은 응답성 SOT §9.2 안(64MB 이하)")
    c.pane.set_doc(None)
    chk(not c.pane.editor._media, "문서를 닫으면 그림 캐시를 놓는다")
    from viewer.notes.store import NotesStore
    s = NotesStore(create=False)               # 시험 설정 폴더의 notes.db
    texts = [(s.note_for_doc(s.find_doc(p)["doc_id"]) or {}).get("body_text", "") for p in pdfs]
    s.close()
    chk("r58" in texts[0] and "r59" in texts[1], "되풀이한 글이 실제로 저장됨(검사가 헛돌지 않게)", str([x[-20:] for x in texts]))

    # ── P5: PolyNote 목록 — 쪽 단위·열람 이력 연결을 남기지 않음 ──
    s = NotesStore(tmp / "list" / "notes.db")
    n = const.NOTE_LIST_PAGE + 15
    base = time.time() - 86400 * (n + 2)
    for i in range(n):
        did = s.ensure_doc(str(tmp / ("x%04d.pdf" % i)), fp="fp%04d" % i)
        s.save_note(did, "<p>w%d</p>" % i, "w%d" % i, 0, at=base + 86400 * i)
    first, second = s.noted_docs(), s.noted_docs(offset=const.NOTE_LIST_PAGE)
    days = s.list_days()
    chk(len(first) == const.NOTE_LIST_PAGE and len(second) == 15 and len(days) == const.NOTE_LIST_PAGE,
        "PolyNote 목록 — 한 번에 NOTE_LIST_PAGE 행씩", "%d %d %d" % (len(first), len(second), len(days)))
    chk(all("body_html" not in r and "body_text" not in r for r in first), "PolyNote 목록 — 본문 없이 머리 칸만")
    chk(len(s.search("w1")) <= const.NOTE_SEARCH_MAX, "찾기 — NOTE_SEARCH_MAX 이하")
    s.close()
    from viewer import read_history
    cs = read_history.CentralStore()
    cs.conn.execute("INSERT OR REPLACE INTO files(key, path, fp, pages, last_page, last_at, last_user) VALUES('k1', ?, '', 1, 0, ?, 'u')",
                    (str(tmp / "seen.pdf"), time.time()))
    cs.conn.execute("INSERT INTO sessions(uid, key, user, host, opened, closed, start_page, end_page, pages_seen, active_s, deco_pages) "
                    "VALUES('m1', 'k1', 'u', 'h', ?, ?, 0, 0, 1, 1, 0)", (time.time() - 5, time.time()))
    cs.conn.commit()
    cs.close()
    from viewer.notes import standalone
    h0 = open_conns()
    for _ in range(30):
        d0 = standalone.seen_days(const.NOTE_LIST_PAGE)
        f0 = standalone.seen_files(d0[0] if d0 else "")
    chk(d0 and f0 and open_conns() <= h0, "열람 이력 읽기 — 30번 읽어도 연결이 남지 않음", "%d → %d" % (h0, open_conns()))
finally:
    try:
        mw.close()
    except Exception:
        pass

shutil.rmtree(tmp, ignore_errors=True)
print("\n결과:", "실패 %d" % len(fails) if fails else "ALL PASS")
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
