# -*- coding: utf-8 -*-
"""261211-192·-193: 보기 탭 '타이틀 보기'·하단 안내·깜박임·세미나 폴더(발표 SOT §6.11). 실제 MainWindow(오프스크린).

  R 발표보기 오른쪽 분할 단추, ▾ 는 발표 띠와 같은 항목
  E 문서 없이 — 타이틀만의 전체 화면, 하단 안내, 다시 누르면 닫힘, 아무 키로도 닫힘, 닫히면 본 뷰어
  D 문서가 있으면 그 문서의 발표 위에, 닫으면 발표가 남고 안내가 '본 뷰어'·숨김이면 '숨김'
  B 깜박임은 다른 모니터일 때만 돌고, 닫거나 본 창이 숨으면 멈춘다
  F 타이틀이 떠 있는 동안 본 창에서 고른 문서로 이어진다(문서 없이 띄웠을 때도)
  S 세미나 폴더 — 책갈피창이 그 폴더를 이름 순으로, 본문 문서는 그대로, 다른 폴더를 열면 종전 정렬, 없는 폴더는 안내만, 저장 폴더 안이면 상대 자리"""
import os, sys, time, shutil, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
from PyQt6.QtWidgets import QApplication, QLabel, QMenu, QToolButton, QWidget
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_title_view_%d" % os.getpid())
import test_fixtures as TF
import modal_guard
modal_guard.install(label=lambda: "타이틀 보기 261219", echo=False)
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


from PyQt6.QtTest import QTest
tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_title_view_"))
try:
    import pymupdf
    from PIL import Image
    docs, sem, root = tmp / "문서", tmp / "세미나", tmp / "타이틀"
    for d in (docs, sem, sem / "둘째"):
        d.mkdir(parents=True)

    def pdf(p, n=3):
        d = pymupdf.open()
        for i in range(n):
            d.new_page().insert_text((72, 72), "p%d" % i)
        d.save(str(p)); d.close()
    A, B = docs / "가.pdf", docs / "나.pdf"
    pdf(A); pdf(B)
    for i, n in enumerate(("다.pdf", "가.pdf", "나.pdf")):
        pdf(sem / n, 1)
        os.utime(sem / n, (1_700_000_000 + i * 100,) * 2)
    pdf(sem / "둘째" / "라.pdf", 1)
    from viewer import title_styles as TS
    Image.new("RGB", (800, 450), (90, 90, 90)).save(tmp / "휴식.png")
    st = TS.create(root, "휴식")
    TS.import_files(st.folder, [tmp / "휴식.png"]); st.items = ["휴식.png"]; st.save()

    from viewer.app import MainWindow
    mw = MainWindow()
    mw._prefs["presentation_title_dir"] = str(root)
    mw._prefs["open_edit_mode"] = False
    mw.resize(1400, 800); mw.show(); pump(timeout=1.0)
    from viewer.widgets.title_view import TitleStage
    tv = mw._title_main
    act = mw._view_acts["title"]
    box, txt = tv.light.box, tv.light.text
    cov = lambda: (lambda w: None if w is None else w._covers.cover)(tv.window())

    # ── R ──
    ribbon = mw._ribbon if hasattr(mw, "_ribbon") else next(w for w in mw.findChildren(QWidget) if type(w).__name__ == "Ribbon")
    ribbon.select("view"); pump(timeout=0.2)
    ids = [a.property("cmd_id") for a in ribbon.row("view").actions() if a.property("cmd_id")]
    chk("view.title" in ids and ids.index("view.title") == ids.index("view.present") + 1, "R 발표보기 바로 오른쪽", str(ids))
    b = next((w for w in act.associatedObjects() if isinstance(w, QToolButton) and w.isVisible()), None)
    chk(b is not None and b.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup and not act.icon().isNull(), "R 그림이 있는 분할 단추")
    act.menu().aboutToShow.emit()
    chk([a.text() for a in act.menu().actions() if a.text()][:2] == ["휴식.png", "남은 시간"] and any(a.objectName() == "pres_title_manage" for a in act.menu().actions()),
        "R 펼침 메뉴 = 발표 띠와 같은 항목", str([a.text() for a in act.menu().actions()]))

    # ── E ──
    mw._clear_workspace(); pump(timeout=0.2)
    chk(mw._present_source() is None and box.isHidden(), "E 준비 — 문서 없음·안내 없음")
    act.trigger()
    pump(lambda: cov() is not None and txt.text() != "", 5)
    chk(isinstance(tv.window(), TitleStage) and tv.window().isFullScreen() and cov().geometry() == tv.window().rect() and mw.__dict__.get("_present") is None,
        "E 문서 없이 타이틀만의 전체 화면")
    chk(box.isVisible() and txt.text() == "전체 화면: 타이틀", "E 하단 안내 — 타이틀", txt.text())
    from viewer import awake
    act.trigger(); pump(lambda: tv.window() is None, 3); pump(timeout=0.2)
    chk(tv.window() is None and box.isHidden() and mw.isVisible(), "E 다시 누르면 닫히고 본 뷰어")
    act.trigger(); pump(lambda: cov() is not None, 5); pump(timeout=0.2)
    QTest.keyClick(cov(), Qt.Key.Key_Space); pump(lambda: tv.window() is None, 3)
    chk(tv.window() is None, "E 아무 키로도 닫힌다")
    act.menu().aboutToShow.emit()
    next(a for a in act.menu().actions() if a.text() == "휴식.png").trigger(); pump(lambda: cov() is not None, 5)
    chk(cov() is not None, "E 메뉴에서 항목을 골라도 띄운다")
    next(a for a in act.menu().actions() if a.text() == "휴식.png").trigger(); pump(timeout=0.6)
    chk(cov() is not None and isinstance(tv.window(), TitleStage) and tv.window().isVisible(), "E 보이는 중에 항목을 고르면 닫지 않고 바꿔 띄운다")
    # ── F(문서 없이) ──
    mw.open_folder(docs); mw._on_bookmark_activated(str(A), 1); TF.wait_main_open(mw); pump(timeout=0.3)
    act.trigger(); pump(lambda: mw.__dict__.get("_present") is not None, 5); pump(timeout=0.3)
    pr = mw._present
    chk(pr is not None and Path(pr._path) == A and mw.__dict__.get("_title_stage") is None and cov() is None, "F 떠 있는 동안 연 문서의 발표로 이어진다")

    pr.close(); pump(timeout=0.3); mw._clear_workspace(); pump(timeout=0.1)
    act.trigger(); pump(lambda: cov() is not None, 5); stage = tv.window()
    mw._on_bookmark_activated(str(A), 1); TF.wait_main_open(mw)
    mw.act_present.trigger(); pump(lambda: mw.__dict__.get("_present") is not None, 5); pump(timeout=0.4)
    tops = [w for w in app.topLevelWidgets() if w.isVisible() and w.isFullScreen()]
    chk(tops == [mw._present] and mw.__dict__.get("_title_stage") is None, "F 타이틀만의 창에서 F5 — 전체 화면은 하나만", str(tops))
    pr = mw._present

    # ── D ──
    mw.status.showMessage("파일 로드: x.pdf"); pump(timeout=0.1)
    hid = not box.isVisible()
    pump(box.isVisible, 6)
    chk(hid and txt.text() == "전체 화면: 본 뷰어" and box.isVisible(), "D 안내 — 본 뷰어(시간 제한 없는 임시 메시지가 계속 덮지 않는다)", txt.text())
    act.trigger(); pump(lambda: cov() is not None, 5); pump(timeout=0.2)
    chk(tv.window() is pr and txt.text() == "전체 화면: 타이틀", "D 발표 위에 타이틀", txt.text())
    glow = lambda: b.findChild(QWidget, "titleGlow")
    chk(not tv.light.timer.isActive(), "B 같은 모니터면 깜박이지 않는다(본 창이 가려져 있다)")
    pr.screen = lambda: object()
    tv.light.sync()
    seen = set()
    t0 = time.monotonic()
    while time.monotonic() - t0 < 2.2:
        pump(timeout=0.05); seen.add(bool(glow() is not None and glow().isVisible()))
    chk(tv.light.timer.isActive() and seen == {True, False} and glow().geometry() == b.rect(), "B 다른 모니터면 단추가 깜박인다", str(seen))
    mw.hide(); pump(timeout=0.2)
    chk(not tv.light.timer.isActive(), "B 본 창이 안 보이면 멈춘다")
    mw.show(); pump(timeout=0.2)
    chk(tv.light.timer.isActive(), "B 다시 보이면 깜박인다")
    act.trigger(); pump(timeout=0.3)
    chk(cov() is None and mw._present is pr and pr.isVisible() and txt.text() == "전체 화면: 본 뷰어", "D 다시 누르면 문서 발표로", txt.text())
    chk(not tv.light.timer.isActive() and not glow().isVisible(), "B 닫으면 깜박임도 멈춘다")
    pr._covers.show_black(); pump(timeout=0.1)
    chk(txt.text() == "전체 화면: 숨김", "D 안내 — 숨김", txt.text())
    act.trigger(); pump(timeout=0.3)
    chk(txt.text() == "전체 화면: 타이틀", "D 숨긴 화면에서 누르면 타이틀로", txt.text())

    # ── F(발표 위) ──
    mw._on_bookmark_activated(str(B), 2); TF.wait_main_open(mw); pump(timeout=0.3)
    act.trigger(); pump(lambda: Path(pr._path) == B, 3); pump(timeout=0.2)
    chk(Path(pr._path) == B and pr._page == 2 and cov() is None, "F 타이틀 뒤 본 창에서 고른 문서·쪽으로", str((pr._path, pr._page)))
    act.trigger(); pump(lambda: cov() is not None, 3); pump(timeout=0.2); pr._go(0)
    act.trigger(); pump(timeout=0.3)
    chk(Path(pr._path) == B and pr._page == 0, "F 고르지 않았으면 발표의 쪽 그대로", str(pr._page))

    # ── S ──
    bt = mw.bookmark_tree
    names = lambda: [Path(f).name for f in (bt.ordered_pdf_files() or [])]
    bt.set_sort_mode(bt.SORT_MTIME); pump(timeout=0.2)
    s = TS.load(root / "휴식"); s.set_seminar(sem); s.save()
    chk(TS.load(root / "휴식").seminar() == sem and TS.load(root / "휴식").version == 1, "S 폴더 경로만 기억(판 번호 그대로)")
    act.trigger(); pump(lambda: bt._root_dir == sem and len(names()) == 4, 5); pump(timeout=0.3)
    chk(bt._root_dir == sem and [n for n in names() if n != "라.pdf"] == ["가.pdf", "나.pdf", "다.pdf"] and "라.pdf" in names(), "S 책갈피창 — 그 폴더를 이름 순으로(하위 폴더도)", str((bt._root_dir, names())))
    chk(Path(str(mw.main_view.current_file())) == B and cov() is not None and Path(mw._folder) == sem, "S 본문 문서·타이틀은 그대로, 검색 범위는 그 폴더")
    act.trigger(); pump(timeout=0.3)
    chk(Path(pr._path) == B, "S 닫아도 발표 문서는 그대로")
    n0 = []
    orig = bt.load_folder; bt.load_folder = lambda f: (n0.append(f), orig(f))[1]
    act.trigger(); pump(timeout=0.6); act.trigger(); pump(timeout=0.3)
    chk(n0 == [], "S 이미 그 폴더면 다시 읽지 않는다", str(n0))
    bt.load_folder = orig
    mw.open_folder(docs); pump(timeout=0.5)
    chk(bt._sort_combo.currentData() == bt.SORT_MTIME, "S 다른 폴더를 열면 종전 정렬로", str(bt._sort_combo.currentData()))
    said = []
    mw.status.messageChanged.connect(said.append)              # 색인 안내가 바로 덮어도 놓치지 않게
    s.set_seminar(tmp / "없는 폴더"); s.save()
    act.trigger(); pump(lambda: any("찾을 수 없" in m for m in said), 4)
    chk(any("세미나 폴더를 찾을 수 없습니다" in m for m in said) and bt._root_dir == docs and cov() is not None, "S 없는 폴더 — 안내만, 타이틀은 뜬다", str(said))
    act.trigger(); pump(timeout=0.2)
    (root / "휴식 세미나").mkdir()
    s.set_seminar(root / "휴식 세미나"); s.save()
    moved = tmp / "옮긴 곳"; shutil.copytree(root, moved)
    chk(TS.load(moved / "휴식").seminar() == moved / "휴식 세미나", "S 저장 폴더 안이면 폴더째 옮겨도 맞다", str(TS.load(moved / "휴식").seminar()))
    s.raw["seminar"] = {"rel": "../../밖"}
    chk(s.seminar() is None, "S 밖을 가리키는 상대 자리는 쓰지 않는다")
    s.set_seminar(sem); s.save()
    from viewer.widgets.pres_title import TitleManageDialog
    dlg = TitleManageDialog(tv, mw); dlg.show(); pump(timeout=0.2)
    chk(dlg.findChild(QLabel, "title_seminar").text() == str(sem) and dlg.b_sem_rm.isEnabled(), "S 관리 창에 세미나 폴더")
    dlg.b_sem_rm.click(); pump(timeout=0.1)
    chk(TS.load(root / "휴식").seminar() is None and dlg.lb_sem.text() == "없음" and not dlg.b_sem_rm.isEnabled(), "S 빼기")
    dlg.close()
    pr.close(); pump(timeout=0.5)
    chk(box.isHidden() and mw.__dict__.get("_present") is None, "D 발표를 닫으면 안내도 사라진다")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if fails else 0)
