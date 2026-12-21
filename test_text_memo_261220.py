# -*- coding: utf-8 -*-
"""남이 단 메모 보기·목록 (261211-210, 텍스트 창 SOT §12).

P. `pdf_memo` — 스티커·표시에 붙은 글·답글, 우리 하이라이트·숨김·상태·글 없는 표시는 뺌, 돌리고 자른 쪽의 자리, 서식 글은 글만
A. 실제 MainWindow — 탭이 보일 때만 배경에서 읽음, 누르면 그 쪽·강조·뒤로 가기, 복사·텍스트 저장, 본문 풍선은 글 그대로, 파일은 그대로
B. 암호 문서·메모 없는 문서·파일 바꾸기
"""
import os, sys, tempfile, time, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QEvent, QPointF, QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QFileDialog, QToolTip
from PyQt6.QtTest import QTest
import test_fixtures as tf
import modal_guard

app = QApplication.instance() or QApplication(sys.argv[:1])
tf.app_name("pdf_memo")
modal_guard.install(label=lambda: "메모", echo=False)
import fitz
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, sec=10.0):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.25:
            return True
        time.sleep(0.01)
    return False


EVIL = "<b>굵게</b> <img src='http://x.invalid/a.png'> & 끝"


def memo_pdf(path, pages=5, **save):
    from viewer import pdf_mirror
    d = fitz.open()
    for i in range(pages):
        pg = d.new_page(width=400, height=600)
        pg.insert_text((50, 100), "Page %d body text here" % (i + 1))

    def info(a, who, text, **k):
        a.set_info(title=who, content=text, modDate=k.get("date", "D:20260102102000+09'00'"))
        a.update()
        return a
    p0 = d[0]
    s = info(p0.add_text_annot((300, 200), "x"), "검토자A", "첫 메모\n둘째 줄")
    r = info(p0.add_text_annot((300, 200), "x"), "검토자B", "답글입니다", date="D:20260103090000")
    d.xref_set_key(r.xref, "IRT", "%d 0 R" % s.xref)
    rr = info(p0.add_text_annot((300, 200), "x"), "검토자A", "답글의 답글", date="D:20260104090000")
    d.xref_set_key(rr.xref, "IRT", "%d 0 R" % r.xref)
    st = info(p0.add_text_annot((300, 200), "x"), "검토자B", "Accepted set by B")
    d.xref_set_key(st.xref, "IRT", "%d 0 R" % s.xref)
    d.xref_set_key(st.xref, "StateModel", "(Review)")
    info(p0.add_highlight_annot(fitz.Rect(50, 88, 120, 104)), "검토자A", EVIL)
    info(p0.add_underline_annot(fitz.Rect(130, 88, 160, 104)), "검토자A", "")            # 글 없는 표시
    h = info(p0.add_text_annot((20, 20), "x"), "검토자A", "숨긴 메모")
    d.xref_set_key(h.xref, "F", "2")
    pdf_mirror.add_highlights(d, {0: [([(50, 88, 120, 104)], "#ffe680")]}, author="나")    # 우리 앱이 넣은 하이라이트
    p3 = d[3]
    rc = info(p3.add_text_annot((100, 300), "x"), "검토자C", "x")
    d.xref_set_key(rc.xref, "Contents", "null")
    d.xref_set_key(rc.xref, "RC", fitz.get_pdf_str("<body><p>서식 <b>글</b></p><p>다음 &amp; 줄</p></body>"))
    d.save(str(path), **save)
    d.close()
    return str(path)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_memo_"))
try:
    src = memo_pdf(tmp / "memo.pdf")
    try:
        from viewer import pdf_memo
    except ImportError:
        pdf_memo = None
    chk(pdf_memo is not None, "P0 메모 읽기 모듈")
    if pdf_memo is None:
        raise SystemExit
    from viewer.widgets import memo_panel as MP
    got = pdf_memo.read_all(src)
    rows = got["rows"]
    chk([(r["page"], r["level"], r["kind"]) for r in rows] == [(0, 0, "highlight"), (0, 0, "note"), (0, 1, "note"), (0, 2, "note"), (3, 0, "note")],
        "P1 메모·답글 차례, 우리 하이라이트·숨김·상태·글 없는 표시는 뺌", [(r["page"], r["level"], r["kind"], r["text"]) for r in rows])
    chk(rows[0]["text"] == EVIL and rows[1]["text"] == "첫 메모\n둘째 줄" and rows[1]["author"] == "검토자A", "P2 글·작성자 그대로", rows[:2])
    chk(rows[4]["text"] == "서식 글\n다음 & 줄", "P3 서식 글은 글만", rows[4])
    chk(pdf_memo.plain("a\u202eb\x00c\r\nd") == "abc\nd", "P4 보이지 않는 글자를 뺀다")
    d = fitz.open(src)
    d[0].set_cropbox(fitz.Rect(20, 30, 380, 560))
    bad = []
    for rot in (0, 90, 180, 270):
        d[0].set_rotation(rot)
        for r in pdf_memo.read_page(d, 0):
            if r["kind"] != "highlight":
                continue
            x0, y0, x1, y1 = 50 - 20, 88 - 30, 120 - 20, 104 - 30          # 자른 쪽(360×530)에서 칠한 글 자리
            want = {0: (x0, y0, x1, y1), 90: (530 - y1, x0, 530 - y0, x1), 180: (360 - x1, 530 - y1, 360 - x0, 530 - y0),
                    270: (y0, 360 - x1, y1, 360 - x0)}[rot]
            if max(abs(u - v) for u, v in zip(want, r["rect"])) > 6:         # 하이라이트 상자는 끝 둥근 만큼 조금 넓다
                bad.append((rot, r["rect"], want))
    d.close()
    chk(not bad, "P5 돌리고 자른 쪽에서도 보이는 자리", bad)
    t0 = MP.as_text(rows)
    chk("[1쪽 · 메모 · 검토자A · 2026-01-02 10:20]" in t0 and "\n    [1쪽 · 답글 · 검토자B" in t0 and EVIL in t0, "P6 복사하는 글", t0)

    # ── A
    from viewer.app import MainWindow
    tf.autotag_off()
    h0 = Path(src).read_bytes()
    calls = []
    real = pdf_memo.read_all
    import threading
    pdf_memo.read_all = lambda p, *a, **k: (calls.append((Path(p).name, threading.current_thread() is threading.main_thread())), real(p, *a, **k))[1]
    win = MainWindow()
    win._prefs["open_edit_mode"] = False
    win.resize(1500, 900)
    win.show()

    def open_(path):
        win.open_pdf(Path(path), page=0)
        tf.wait_main_open(win)
        pump(lambda: win.main_view._doc is not None and win.main_view._page_item is not None)
        pump()
        return win.main_view
    mv = open_(src)
    mp = win.memo_panel
    tabs = win.search_tabs
    i = tabs.indexOf(mp)
    chk(i == tabs.count() - 1 and tabs.tabText(i) == "메모" and not tabs.tabIcon(i).isNull(), "A1 맨 오른쪽 '메모' 탭·그림", tabs.tabText(i))
    chk(not calls, "A2 탭을 보기 전에는 읽지 않는다", calls)
    win._vm_text()                                    # 우측 창을 켠다
    pump()
    chk(not calls, "A2b 다른 탭이 보이는 동안에도 읽지 않는다", calls)
    QTest.mouseClick(tabs.tabBar(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, tabs.tabBar().tabRect(i).center())
    pump(lambda: mp.list.count() == 5, 10)
    chk(mp.list.count() == 5 and calls == [("memo.pdf", False)], "A3 탭을 열면 배경에서 읽는다", (mp.list.count(), calls, mp.info.text()))
    tabs.setCurrentWidget(win.text_panel); pump(); tabs.setCurrentWidget(mp); pump()
    chk(len(calls) == 1, "A4 같은 파일은 다시 읽지 않는다", calls)
    it = mp.list.item(4)
    QTest.mouseClick(mp.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, mp.list.visualItemRect(it).center())
    pump()
    chk(mv.current_page() == 3 and mv._word_hl_groups and mv._word_hl_src == "memo", "A5 누르면 그 쪽·강조", (mv.current_page(), mv._word_hl_groups))
    it = mp.list.item(1)
    QTest.mouseClick(mp.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, mp.list.visualItemRect(it).center())
    pump()
    chk(mv.current_page() == 0, "A6 답글이 아닌 메모로", mv.current_page())
    QTest.keyClick(mp.list, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    pump()
    c = app.clipboard().text()
    chk(c.startswith("[1쪽 · 메모 · 검토자A") and "둘째 줄" in c and "답글" not in c, "A7 Ctrl+C 는 고른 것만", c)
    # 261211-255: 클립보드는 한 길 — 다른 프로그램이 쥐고 있어 끝내 못 넣으면 상태 표시줄에 알린다(말없이 빠지지 않는다)
    from viewer import clipboard_util as CU
    _put0, _who0 = CU._put, CU.holder_name
    CU._put = lambda fmts_fn, qt_fill, on_done=None, **k: on_done and on_done(False)
    CU.holder_name = lambda: "메모장"
    try:
        win.status.clearMessage()
        QTest.keyClick(mp.list, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        pump()
        chk("복사하지 못했습니다" in win.status.currentMessage() and "메모장" in win.status.currentMessage(),
            "A7b 복사 실패는 상태 표시줄에 쥔 프로그램과 함께", win.status.currentMessage())
    finally:
        CU._put, CU.holder_name = _put0, _who0
    out = tmp / "out.txt"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(out), ""))
    mp.list.clearSelection()
    mp.btn_save.click()
    pump(lambda: out.exists(), 5)
    chk(out.exists() and out.read_text(encoding="utf-8-sig").count("[") == 5, "A8 텍스트 저장(고른 것이 없으면 모두)")
    # 본문 풍선
    tips = []
    QToolTip.showText = staticmethod(lambda pos, text, *a: tips.append(text))
    r = rows[1]["rect"]
    z = mv._zoom
    vp = mv.view.viewport()

    def hover(x, y):
        p = mv.view.mapFromScene(QPointF(x * z, y * z))
        app.sendEvent(vp, QMouseEvent(QEvent.Type.MouseMove, QPointF(p), QPointF(vp.mapToGlobal(p)), Qt.MouseButton.NoButton,
                                      Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        pump()
    mv.view.ensureVisible(r[0] * z, r[1] * z, 20, 20)
    hover((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
    chk(tips and "첫 메모" in tips[-1] and "답글의 답글" in tips[-1], "A9 본문 메모 위 풍선(답글까지)", tips)
    r = rows[0]["rect"]
    hover((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
    chk(tips and "&lt;img src=" in tips[-1] and "<img" not in tips[-1], "A10 풍선은 글을 HTML 로 해석하지 않는다", tips[-1:])
    chk(Path(src).read_bytes() == h0, "A11 파일은 그대로")

    # ── B
    d = fitz.open(); d.new_page(); d.save(str(tmp / "none.pdf")); d.close()
    open_(str(tmp / "none.pdf"))
    pump(lambda: "없습니다" in mp.info.text(), 5)
    chk(mp.list.count() == 0 and "없습니다" in mp.info.text() and not mp.btn_save.isEnabled(), "B1 메모 없는 문서", mp.info.text())
    enc = memo_pdf(tmp / "enc.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="own", user_pw="usr")
    res = real(enc)
    chk(res["locked"] and not res["rows"], "B2 암호를 모르면 읽지 않는다")
    chk(len(real(enc, "usr")["rows"]) == 5, "B3 암호를 알면 읽는다")
except SystemExit:
    pass
except Exception:
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
try:
    from viewer import bg_write
    bg_write.flush()
except Exception:
    pass
os._exit(1 if fails else 0)
