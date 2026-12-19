# -*- coding: utf-8 -*-
"""261211-180·-181: 발표 타이틀 — PDF 쪽 고르기·항목 이름·남은 시간(발표 SOT §6.11). 실제 MainWindow 발표·관리 창(오프스크린).

  S 셈·저장(title_styles): 남은 시간 글·자정 넘김·이상한 값·옛 형식 그대로 열림·다른 이름으로 저장해도 이름·쪽·시간이 남음
  P 관리 창: 여러 쪽 PDF 를 추가하면 쪽 고르기(썸네일 그림·실제 누름), 한 쪽이면 묻지 않음, 다시 고르기, 고른 쪽만 화살표로
  N 이름: 목록에서 F2 로 고침 → 메뉴·저장, 파일 이름은 그대로, 빈 글이면 파일 이름
  C 시간: 메뉴에서 값만 바꿔도 켜짐, 표시 자리·크기, 동영상이 아닌 항목·쪽 넘김 위에도 남음, 누름이 통과해 닫힘
  D 분은 닫았다 띄워도 이어짐·다시 고르면 처음부터, 0:00 이면 종료 소리 한 번 + 저절로 닫힘, 이미 지난 목표 시각은 닫히지 않음, 발표 시간은 그대로
수정 전 코드로 실패한다."""
import json, os, shutil, sys, tempfile, time
from datetime import datetime, timedelta
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QTime
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QComboBox, QFileDialog, QLabel, QLineEdit, QMenu, QPushButton, QSpinBox, QTimeEdit, QWidget
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_title_opts_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "타이틀 쪽·시간 261219", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.01)
    return cond is None


K, M, L = Qt.Key, Qt.KeyboardModifier, Qt.MouseButton.LeftButton
from PyQt6.QtTest import QTest
tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_title_opts_"))
pres = None


def cover():
    return next((w for w in pres.findChildren(QWidget, "presCover") if w.isVisible()), None)


def key(k, mod=M.NoModifier):
    QTest.keyClick(QApplication.focusWidget() or pres, k, mod); pump(timeout=0.05)


def near(c, rgb):
    return all(abs(a - b) < 12 for a, b in zip((c.red(), c.green(), c.blue()), rgb))


RGB = [(200, 0, 0), (0, 200, 0), (0, 0, 200), (200, 200, 0), (0, 200, 200)]

try:
    import pymupdf
    from PIL import Image
    src, root = tmp / "원본", tmp / "타이틀"
    src.mkdir()
    DOC, ONE, PIC = src / "안내.pdf", src / "한쪽.pdf", src / "휴식.png"
    d = pymupdf.open()
    for c in RGB:
        pg = d.new_page(width=800, height=450)
        pg.draw_rect(pg.rect, color=[v / 255 for v in c], fill=[v / 255 for v in c])
    d.save(str(DOC)); d.close()
    d = pymupdf.open(); d.new_page(); d.save(str(ONE)); d.close()
    Image.new("RGB", (800, 450), (90, 90, 90)).save(PIC)

    # ── S ──
    from viewer import title_styles as TS
    chk([TS.fmt_left(x) for x in (600, 599.2, 545, 0.4, 0, -5, 4145)] == ["10:00", "10:00", "9:05", "0:01", "0:00", "0:00", "1:09:05"], "S 남은 시간 글",
        str([TS.fmt_left(x) for x in (600, 599.2, 545, 0.4, 0, -5, 4145)]))
    D = lambda h, m, s=0: datetime(2026, 12, 19, h, m, s)
    chk([TS.clock_left("13:30", D(13, 21)), TS.clock_left("00:10", D(23, 50)), TS.clock_left("23:55", D(0, 5)), TS.clock_left("13:30", D(13, 31))]
        == [540, 1200, -600, -60], "S 목표 시각 — 9분·자정 넘김·막 지난 것")
    chk([TS.suggest_at(D(13, 21)), TS.suggest_at(D(13, 20)), TS.suggest_at(D(23, 52))] == ["13:35", "13:30", "00:05"], "S 처음 목표 시각")
    old = root / "옛것"; old.mkdir(parents=True)
    shutil.copy(DOC, old / "안내.pdf")
    (old / "style.json").write_text(json.dumps({"kind": TS.KIND, "version": 1, "items": [{"file": "안내.pdf"}], "music": None}), encoding="utf-8")
    s = TS.load(old)
    chk(s.label("안내.pdf") == "안내.pdf" and s.pages("안내.pdf") == [] and s.timer()["mode"] == "off", "S 먼저 만든 스타일은 파일 이름·모든 쪽·끔")
    s.raw.update(items=[{"file": "안내.pdf", "title": 5, "pages": ["x", 0, -1, True, 3, 3]}], timer={"mode": "clock", "at": "99:99", "minutes": "z", "pos": 1, "size": []})
    s = TS.Style(old, s.raw)
    chk(s.label("안내.pdf") == "안내.pdf" and s.pages("안내.pdf") == [3] and s.timer() == {"mode": "off", "at": "", "minutes": 10, "pos": "bottom-right", "size": "large"},
        "S 이상한 값은 그 값만 기본으로", str((s.pages("안내.pdf"), s.timer())))
    s = TS.load(old)
    s.set_label("안내.pdf", "쉬는 시간"); s.set_pages("안내.pdf", [4, 2]); s.set_timer(mode="minutes", minutes=7); s.extra["안내.pdf"]["memo"] = 1; s.save()
    c = TS.copy_style(s, "사본")
    c = TS.load(c.folder)
    chk(c.label("안내.pdf") == "쉬는 시간" and c.pages("안내.pdf") == [2, 4] and c.timer()["minutes"] == 7 and c.extra["안내.pdf"]["memo"] == 1 and c.version == 1,
        "S 다른 이름으로 저장해도 이름·쪽·시간·모르는 키가 남는다", str(c.raw))
    shutil.rmtree(root)

    # ── 발표 창·관리 창 ──
    from viewer.app import MainWindow
    from test_fixtures import wait_main_open
    from viewer.widgets import pres_title as PT
    main = tmp / "본문.pdf"
    d = pymupdf.open()
    for i in range(5):
        d.new_page(width=800, height=500).insert_text((60, 100), "page %d" % (i + 1), fontsize=40)
    d.save(str(main)); d.close()
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.3)
    mw._prefs["presentation_title_dir"] = str(root)
    mw._prefs["presentation_title_pick"] = {}
    mw.open_pdf(main); wait_main_open(mw); pump(lambda: mw.main_view.current_file() is not None, 8); pump(timeout=0.4)
    mw._open_presentation(); pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pres.resize(1280, 720); pres.activateWindow(); pres.setFocus(); pump(timeout=0.2)
    pres._go(2); pump(timeout=0.1)
    ctl = pres._covers.title
    st = TS.create(root, "세미나")

    dlg = PT.TitleManageDialog(ctl, pres); dlg.show(); pump(timeout=0.2)
    seen = []

    def in_pages(dl):
        """쪽 고르기 창에서 실제 누름 — 2·4쪽."""
        if not hasattr(dl, "ls") or dl.objectName() != "presTitlePages":
            return _rm(dl)
        dl.show()
        ok = pump(lambda: all(not dl.ls.item(i).icon().isNull() and near(dl.ls.item(i).icon().pixmap(150, 150).toImage().pixelColor(
            dl.ls.item(i).icon().pixmap(150, 150).width() // 2, dl.ls.item(i).icon().pixmap(150, 150).height() // 2), RGB[i]) for i in range(5)), 8)
        seen.append((ok, dl.pages(), dl.lb_n.text()))
        for i in want[0]:
            QTest.mouseClick(dl.ls.viewport(), L, M.NoModifier, dl.ls.visualItemRect(dl.ls.item(i - 1)).center()); pump(timeout=0.05)
        seen.append((dl.pages(), dl.lb_n.text()))
        if want[1]:
            QTest.mouseClick(dl.findChild(QPushButton, "title_pages_ok"), L)
        else:
            QTest.mouseClick(dl.findChild(QPushButton, "title_pages_cancel"), L)
        return dl.result()
    _rm = PT.run_modal
    PT.run_modal = in_pages
    want = [[2, 4], True]
    pick = [[DOC, ONE, PIC]]
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in pick[0]], ""))

    def press(name):
        QTest.mouseClick(dlg.findChild(QPushButton, name), L); pump(timeout=0.1)

    # ── P ──
    press("title_add")
    chk(len(seen) == 2 and seen[0][0], "P 여러 쪽 PDF 만 묻고 썸네일이 그려진다", str(seen))
    chk(seen[0][1:] == ([], "모든 쪽") and seen[1] == ([2, 4], "고른 쪽 2개"), "P 눌러서 고른다", str(seen))
    chk(TS.load(st.folder).pages("안내.pdf") == [2, 4], "P 고른 쪽이 저장된다", str(TS.load(st.folder).raw))
    info = dlg.findChild(QLabel, "title_item_info")
    dlg.ls.setCurrentRow(0)
    chk("안내.pdf" in info.text() and "2, 4" in info.text() and dlg.b_pages.isEnabled(), "P 목록 아래에 파일·쪽", info.text())
    dlg.ls.setCurrentRow(2)
    chk(not dlg.b_pages.isEnabled(), "P 사진이면 쪽 고르기 꺼짐")
    dlg.ls.setCurrentRow(0); seen.clear(); want[:] = [[2, 5], True]
    press("title_pages_pick")
    chk(seen and seen[0][1] == [2, 4] and TS.load(st.folder).pages("안내.pdf") == [4, 5], "P 다시 고르기 — 전에 고른 쪽이 켜져 있다", str((seen, TS.load(st.folder).pages("안내.pdf"))))
    want[:] = [[4], False]
    press("title_pages_pick")
    chk(TS.load(st.folder).pages("안내.pdf") == [4, 5], "P 취소하면 그대로")

    # ── N ──
    it = dlg.ls.item(0)
    dlg.activateWindow(); dlg.ls.setFocus(); pump(timeout=0.1)

    def rename(text):
        QTest.keyClick(dlg.ls, K.Key_F2); pump(timeout=0.1)
        e = dlg.ls.findChild(QLineEdit)
        e.selectAll()
        (QTest.keyClicks(e, text) if text else QTest.keyClick(e, K.Key_Delete))
        QTest.keyClick(e, K.Key_Return); pump(timeout=0.1)
    rename("Coffee break")
    x = TS.load(st.folder)
    chk(x.label("안내.pdf") == "Coffee break" and x.items[0] == "안내.pdf" and (st.folder / "안내.pdf").is_file() and x.pages("안내.pdf") == [4, 5],
        "N F2 로 고친 이름 — 파일·쪽은 그대로", str(x.raw))
    dlg.ls.setCurrentRow(0); press("title_down")
    chk(TS.load(st.folder).label("안내.pdf") == "Coffee break" and dlg.ls.item(1).text() == "Coffee break", "N 차례를 바꿔도 따라간다")
    press("title_up")
    btn = pres.findChild(QWidget, "pres_title"); m = btn.menu()
    m.aboutToShow.emit()
    chk([a.text() for a in m.actions() if a.text()] == ["Coffee break", "한쪽.pdf", "휴식.png", "남은 시간", "소리", "스타일", "다른 컴퓨터로", "타이틀 관리"], "N 메뉴에 고친 이름",
        str([a.text() for a in m.actions()]))
    dlg.ls.setCurrentRow(1); rename("x"); dlg.ls.setCurrentRow(1); rename("")
    chk(TS.load(st.folder).label("한쪽.pdf") == "한쪽.pdf" and dlg.ls.item(1).text() == "한쪽.pdf", "N 빈 글이면 파일 이름으로")

    # ── C 관리 창 줄 ──
    cb = dlg.findChild(QComboBox, "title_row_mode")
    cb.setCurrentIndex(cb.findData("clock")); cb.activated.emit(cb.currentIndex()); pump(timeout=0.05)
    t = TS.load(st.folder).timer()
    chk(t["mode"] == "clock" and TS.parse_at(t["at"]) and dlg.time_row.at.isVisible() and not dlg.time_row.mins.isVisible(), "C 관리 창에서 목표 시각", str(t))
    dlg.close(); dlg.deleteLater(); PT.run_modal = _rm
    pres.activateWindow(); pres.setFocus(); pump(timeout=0.2)

    # ── P 보이기 ──
    ctl.set_timer(TS.load(st.folder), mode="off")
    ctl.pick("세미나", "안내.pdf")
    key(K.Key_1, M.ControlModifier)
    cv = cover()
    mid = lambda: cover().grab().toImage().pixelColor(cover().width() // 2, cover().height() // 2)
    pump(lambda: near(mid(), RGB[3]), 15)                      # 261211-185: 다른 프로세스가 그린다
    chk(cv.page() == 3 and near(mid(), RGB[3]) and cv.time is None, "P 고른 첫 쪽부터(시간 끔이면 글 없음)", str((cv.page(), mid().name())))
    key(K.Key_Right); pump(lambda: near(mid(), RGB[4]), 15); chk(cv.page() == 4 and near(mid(), RGB[4]), "P 화살표는 고른 쪽만", str(cv.page()))
    key(K.Key_Right); chk(cv.current() == "한쪽.pdf", "P 마지막 고른 쪽 뒤는 다음 항목", cv.current())
    key(K.Key_Left); pump(lambda: cv.current() == "안내.pdf" and cv.page() == 4, 15); chk(cv.current() == "안내.pdf" and cv.page() == 4, "P 앞으로 가면 마지막 고른 쪽")
    key(K.Key_A)

    # ── C 메뉴 ──
    def tmenu():
        m.aboutToShow.emit()
        return m.findChild(QMenu, "pres_title_time")
    tm = tmenu()
    chk([a.text() for a in tm.actions() if a.text()] == ["끄기", "목표 시각까지", "보이는 시간(분)", "자리", "크기"], "C 한 줄에 방식과 값 — 값만 있는 줄 없음(261211-195)", str([a.text() for a in tm.actions()]))
    tm.popup(QPoint(200, 200)); pump(timeout=0.3)
    for k, w in (("clock", tm.findChild(QTimeEdit, "title_time_at")), ("minutes", tm.findChild(QSpinBox, "title_time_min"))):
        a = next(a for a in tm.actions() if a.objectName() == "title_time_" + k)
        r = tm.actionGeometry(a)
        tx = tm.fontMetrics().horizontalAdvance(a.text()) + 40
        chk(w.isVisible() and r.contains(w.geometry()) and w.x() >= r.x() + tx and w.height() >= 18, "C '%s' 값이 같은 줄 오른쪽" % a.text(), str((w.geometry(), r, tx)))
    if os.environ.get("SHOT"):
        tm.grab().save(os.environ["SHOT"])
    tm.close()
    tm.findChild(QSpinBox, "title_time_min").setValue(25)
    t = TS.load(st.folder).timer()
    checked = [a.objectName() for a in tm.actions() if a.isChecked()]
    chk(t["mode"] == "minutes" and t["minutes"] == 25 and checked == ["title_time_minutes"], "C 분만 바꿔도 켜진다", str((t, checked)))
    far = datetime.now() + timedelta(minutes=90)
    tm = tmenu()
    tm.findChild(QTimeEdit, "title_time_at").setTime(QTime(far.hour, far.minute))
    t = TS.load(st.folder).timer()
    chk(t["mode"] == "clock" and t["at"] == far.strftime("%H:%M") and t["minutes"] == 25, "C 목표 시각만 바꿔도 켜진다", str(t))
    key(K.Key_1, M.ControlModifier); cv = cover()
    chk(cv.time is not None and cv.time.isVisible() and cv.time.text.startswith(("1:29:", "1:28:", "1:30:")), "C 목표 시각까지 남은 시간", cv.time.text if cv.time else "")
    g = cv.time.geometry()
    chk(g.right() > cv.width() * 0.9 and g.bottom() > cv.height() * 0.9 and cv.rect().contains(g), "C 처음 자리 오른쪽 아래", str(g))
    im = cv.grab(g).toImage()
    chk(any(near(im.pixelColor(x, im.height() // 2), (255, 255, 255)) for x in range(im.width())), "C 흰 글이 보인다")
    key(K.Key_Right); pump(timeout=0.2)
    chk(cover() is cv and cv.time.isVisible(), "C 넘겨도 남는다")
    pres.resize(900, 600); pump(timeout=0.1)
    chk(cv.rect().contains(cv.time.geometry()) and cv.time.geometry().right() > 800, "C 창 크기가 바뀌면 따라간다", str(cv.time.geometry()))
    pres.resize(1280, 720); pump(timeout=0.1)
    QTest.mouseClick(pres.windowHandle(), L, M.NoModifier, cv.mapTo(pres, cv.time.geometry().center())); pump(timeout=0.1)
    chk(cover() is None and pres._page == 2, "C 글 위를 눌러도 원래 화면", str(pres._page))
    pump(timeout=QApplication.doubleClickInterval() / 1000 + 0.1)
    sub = {a.text(): a.menu() for a in tmenu().actions() if a.menu()}
    chk(list(sub) == ["자리", "크기"], "C 자리·크기 메뉴", str(list(sub)))
    next(a for a in sub["자리"].actions() if a.text() == "가운데").trigger()
    sub = {a.text(): a.menu() for a in tmenu().actions() if a.menu()}
    next(a for a in sub["크기"].actions() if a.text() == "아주 크게").trigger()
    key(K.Key_1, M.ControlModifier); cv = cover()
    g2 = cv.time.geometry()
    chk(abs(g2.center().x() - cv.width() // 2) < 3 and abs(g2.center().y() - cv.height() // 2) < 3 and g2.height() > g.height() * 1.4, "C 가운데·아주 크게", str((g, g2)))
    key(K.Key_A)

    # ── D ──
    played = []
    pres._tone.play = lambda snd, vol: played.append((snd, vol))
    state0 = (pres._timer_ctl.state, json.dumps(pres._timer_cfg, sort_keys=True, default=str))
    tmenu().findChild(QSpinBox, "title_time_min").setValue(10)
    clock = [1000.0]
    from viewer.widgets import pres_title_time as TT
    _mono = TT.time.monotonic

    class _T:
        monotonic = staticmethod(lambda: clock[0])
    TT.time = _T
    key(K.Key_1, M.ControlModifier)
    chk(cover().time.text == "10:00", "D 분 — 10:00 부터", cover().time.text)
    clock[0] += 61; pump(lambda: cover().time.text == "8:59", 2)
    chk(cover().time.text == "8:59", "D 줄어든다", cover().time.text)
    key(K.Key_A); clock[0] += 60
    key(K.Key_1, M.ControlModifier)
    chk(cover().time.text == "7:59", "D 닫았다 띄우면 이어서", cover().time.text)
    key(K.Key_A)
    next(a for a in tmenu().actions() if a.objectName() == "title_time_minutes").trigger()
    key(K.Key_1, M.ControlModifier)
    chk(cover().time.text == "10:00", "D 다시 고르면 처음부터", cover().time.text)
    key(K.Key_A); clock[0] += 601; pump(timeout=0.3)
    chk(played == [], "D 사람이 먼저 닫았으면 소리 없음", str(played))
    key(K.Key_1, M.ControlModifier)
    chk(cover().time.text == "10:00", "D 끝난 뒤에는 처음부터", cover().time.text)
    clock[0] += 599.5; pump(lambda: cover().time.text == "0:01", 2)
    chk(cover() is not None and played == [], "D 0:01 에는 아직", str(played))
    clock[0] += 1; pump(lambda: cover() is None, 3); pump(timeout=0.3)
    end = pres._timer_cfg["alarm"]["end"]
    chk(cover() is None and played == [(end["sound"], end["vol"])] and pres._page == 2, "D 0:00 이면 종료 소리 한 번 + 저절로 닫힘, 쪽 그대로", str((played, pres._page)))
    chk(QApplication.focusWidget() is not None and (key(K.Key_Right), pres._page == 3)[1], "D 닫힌 뒤 바로 발표 키가 듣는다", str(pres._page))
    pres._alarm_muted = True; played.clear()
    key(K.Key_1, M.ControlModifier); clock[0] += 601; pump(lambda: cover() is None, 3)
    chk(cover() is None and played == [], "D 알람을 껐으면 소리 없이 닫힌다", str(played))
    pres._alarm_muted = False
    past = datetime.now() - timedelta(minutes=5)
    tmenu().findChild(QTimeEdit, "title_time_at").setTime(QTime(past.hour, past.minute))
    key(K.Key_1, M.ControlModifier); pump(timeout=0.5)
    chk(cover() is not None and cover().time.text == "0:00" and played == [], "D 이미 지난 목표 시각은 0:00 으로 두고 닫지 않는다")
    key(K.Key_A)
    chk((pres._timer_ctl.state, json.dumps(pres._timer_cfg, sort_keys=True, default=str)) == state0, "D 발표 시간은 바뀌지 않는다")
    tmenu().findChild(QSpinBox, "title_time_min").setValue(12)
    key(K.Key_1, M.ControlModifier); pres.close(); pump(timeout=0.3)
    chk(pres._covers.cover is None, "D 시간이 도는 채 발표를 닫아도 정리")
except BaseException as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % (e,))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
    print("ALL PASS" if not fails else "FAILED %d" % len(fails))
    sys.stdout.flush()
    os._exit(1 if fails else 0)
