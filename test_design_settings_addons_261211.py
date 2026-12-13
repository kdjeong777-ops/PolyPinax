# -*- coding: utf-8 -*-
"""261211-94: 환경설정 재배치 — '추가 기능' 쪽·제목 앞 사용 체크·'사진'·'캡처창' 쪽 없앰·발표 '자동 넘김' (디자인 SOT §2.14).

사용자 지시(요약): '보기·넘김' 의 '리본' 을 '넘김' 위로·이름 '리본 메뉴'·'페이지 이동' · 사진 슬라이드쇼 자동 넘김을 전체화면
설정·옵션(톱니·우클릭)으로 · '캡처창' 쪽 → '세부 조정' 묶음 · '세부 조정' 아래 '추가 기능' — 사진 보기·노트·주소록·열람 이력,
제목 앞 사용 체크(켜야 세부 칸이 기능) · '사진' 쪽 삭제. 결정(사용자): 자동 넘김 PDF·사진 공용 한 값 · 주소록을 끄면 명함 기능 모두 숨김.
  A 목록 — '사진'·'캡처창' 쪽 없음, '추가 기능' 이 '세부 조정' 바로 아래 · 보기·넘김 묶음 차례 '리본 메뉴' → '페이지 이동' ·
    캡처 한도 칸은 세부 조정 · 일반 쪽에 열람 이력·노트·보기 종류 없음
  B 추가 기능 — 묶음 넷(제목 꼴 '<프로그램> :: <일>', 차례), 모두 제목 체크, 끄면 안의 칸이 꺼진다
  C 저장 값 — 사진 보기 끔 = view_kind 'pdf' · 주소록 = picture.bizcard_on · 노트 = notes.on · 열람 이력 = read_history.on
  D 주소록 사용 — 값이 없으면 명함 폴더가 있을 때 켬(업그레이드 그대로) · 끄면 명함 모드 아님·아이콘 숨김·'명함 OCR 관리' 줄 없음
  E 발표 '자동 넘김' — 간격마다 다음 쪽, 마지막 쪽에서 경계 무장 없이 멈춤 · 톱니 메뉴 숫자칸 · 바꾸면 신호 → 앱이 picture.slide_interval_s 에
수정 전 코드로 실패한다('추가 기능' 쪽·bizcard_enabled·발표 자동 넘김이 없다)."""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QGroupBox, QMessageBox, QSpinBox, QWidgetAction
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_settings_addons_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "추가 기능 261211-94", watch_ms=0, echo=False)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def spin(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_addons_"))
try:
    from viewer.app import MainWindow
    from viewer.widgets import settings_dialog as sd
    from viewer import settings_store
    _ldir = tmp / "local"; _ldir.mkdir()
    settings_store._LOCAL_DIR_OVERRIDE = str(_ldir)   # 실제 %LOCALAPPDATA% 의 명함 자료를 보지 않게(G 의 '자료가 있으면 켬')
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.show(); QTest.qWait(200)
    mw._save_settings_now = lambda *a, **k: None

    # ── A ──
    ids = [p for p, _n, _g in sd.PAGES]
    chk("photo" not in ids and "shots" not in ids, "A '사진'·'캡처창' 쪽 없음", str(ids))
    chk("addons" in ids and ids.index("addons") == ids.index("tuning") + 1, "A '추가 기능' 이 '세부 조정' 바로 아래", str(ids))
    d = sd.SettingsDialog(dict(mw._prefs), parent=mw, host=mw, page="view"); d.show(); QTest.qWait(30)
    vt = [g.title() for g in d._scrolls["view"].widget().findChildren(QGroupBox)]
    chk(vt[:2] == ["리본 메뉴", "페이지 이동"], "A 보기·넘김 — '리본 메뉴' 가 '페이지 이동' 위", str(vt))
    chk(d._scrolls["tuning"].widget().isAncestorOf(d.spin_screenshot)
        and "캡처창" in [g.title() for g in d._scrolls["tuning"].widget().findChildren(QGroupBox)],
        "A 캡처창 묶음은 세부 조정 쪽")
    gen = d._scrolls["general"].widget()
    chk(not any(gen.isAncestorOf(w) for w in (d.chk_rh_on, d.chk_notes_on, d.chk_photo_on, d.chk_bizcard_on)),
        "A 일반 쪽에 열람 이력·노트·보기 종류·주소록 없음")

    # ── B ──
    add = d._scrolls["addons"].widget()
    groups = [g for g in add.findChildren(QGroupBox) if g.parent() is add]
    titles = [g.title() for g in groups]
    chk(titles == ["PolyPix :: 사진 보기", "PolyNote :: 노트", "PolyCardex :: 주소록", "열람 이력 관리"],
        "B 묶음 넷 — 이름·차례", str(titles))
    chk(all(g.isCheckable() for g in groups), "B 모두 제목 앞 사용 체크")
    d.chk_notes_on.setChecked(False); d.chk_bizcard_on.setChecked(False); QTest.qWait(10)
    chk(not d.chk_notes_cite.isEnabled() and not d.chk_notes_sync.isEnabled() and not d.ed_bizcard.isEnabled(),
        "B 끄면 안의 칸이 꺼진다(노트·주소록)")
    d.chk_notes_on.setChecked(True); d.chk_bizcard_on.setChecked(True); QTest.qWait(10)
    chk(d.chk_notes_cite.isEnabled() and d.ed_bizcard.isEnabled(), "B 켜면 안의 칸이 다시 켜진다")

    # ── C ──
    d.chk_photo_on.setChecked(False)
    d.chk_rh_on.setChecked(False)
    r = d.result_prefs()
    chk(r["picture"].get("view_kind") == "pdf" and r["picture"].get("bizcard_on") is True
        and r["notes"].get("on") is True and r["read_history"].get("on") is False,
        "C 저장 값 — view_kind·bizcard_on·notes.on·read_history.on", str((r["picture"].get("view_kind"), r["picture"].get("bizcard_on"),
                                                                         r["notes"].get("on"), r["read_history"].get("on"))))
    d.chk_photo_on.setChecked(True)
    chk(d.result_prefs()["picture"].get("view_kind") == "mixed", "C 사진 보기 켬 = 혼용")
    chk(d.btn_apply.isEnabled(), "C 제목 체크를 바꾸면 [적용] 이 켜진다")
    d.done(0)

    # ── D ──
    be = settings_store.bizcard_enabled
    chk(be({"bizcard_folder": str(tmp)}) is True and be({}) is False and be({"bizcard_folder": str(tmp), "bizcard_on": False}) is False
        and be({"bizcard_on": True}) is True, "D bizcard_enabled — 값이 없으면 명함 폴더가 있을 때 켬")
    pic = mw._prefs.setdefault("picture", {})
    pic["bizcard_folder"] = str(tmp)
    pic.pop("bizcard_on", None)
    mw._gate_api_dependent_ui(mw._prefs); QTest.qWait(10)
    b = getattr(mw, "_bizcard_btn", None)
    chk(mw._bizcard_mode_on() and b is not None and not b.isHidden(), "D 명함 폴더가 있던 사람(업그레이드) — 명함 모드·아이콘 그대로")
    pic["bizcard_on"] = False
    mw._gate_api_dependent_ui(mw._prefs); QTest.qWait(10)
    chk(not mw._bizcard_mode_on() and b.isHidden(), "D 주소록을 끄면 명함 모드 아님·아이콘 숨김")
    bt = mw.bookmark_tree
    chk(bt.bizcard_on() is False and bt.bizcard_add_on() is False, "D 책갈피창 '명함 OCR 관리'·'새 명함 추가' 줄 조건이 꺼짐")
    pic["bizcard_on"] = True
    chk(bt.bizcard_on() is True, "D 켜면 다시")
    pic.pop("bizcard_folder", None); pic.pop("bizcard_on", None)

    # ── E ──
    from viewer.widgets.presentation import PresentationWindow
    doc = fitz.open()
    for i in range(3):
        doc.new_page(width=842, height=595).insert_text((60, 100), "page %d" % (i + 1), fontsize=30)
    pdf = tmp / "가로.pdf"
    doc.save(str(pdf)); doc.close()
    pw = PresentationWindow(str(pdf), 0, None, auto_s=1)
    pw.resize(1280, 720); pw.show_presentation(); spin(0.2)
    got = []
    pw.autoIntervalChanged.connect(got.append)
    spin(1.3)
    chk(pw._page == 1, "E 1초 뒤 다음 쪽", str(pw._page))
    spin(1.2)
    chk(pw._page == 2, "E 다음 간격에 마지막 쪽", str(pw._page))
    spin(1.3)
    chk(pw._page == 2 and not pw._armed and not pw._auto_timer.isActive(), "E 마지막 쪽에서 경계 무장 없이 멈춘다",
        str((pw._page, pw._armed, pw._auto_timer.isActive())))
    menu = pw._build_settings_menu()
    sp = None
    for a in menu.actions():
        if isinstance(a, QWidgetAction) and a.defaultWidget() is not None:
            sp = a.defaultWidget().findChild(QSpinBox, "pres_auto_spin") or sp
    chk(sp is not None and sp.value() == 1, "E 톱니 메뉴에 '자동 넘김' 숫자칸(지금 값)")
    if sp is not None:
        sp.setValue(3)
        chk(got == [3] and pw._auto_s == 3 and pw._auto_timer.isActive() and pw._auto_timer.interval() == 3000,
            "E 숫자를 바꾸면 신호·곧바로 다시 잰다", str((got, pw._auto_s)))
        sp.setValue(0)
        chk(not pw._auto_timer.isActive(), "E 0 = 끔")
    menu.deleteLater()
    pw.close(); spin(0.2)

    # ── G 업그레이드 — 옛 판 설정(새 키 없음)을 그대로 읽어 같은 켬/끔으로 연다 ──
    old = {"picture": {"view_kind": "mixed", "bizcard_folder": str(tmp), "slide_interval_s": 7},
           "notes": {"on": True}, "read_history": {"on": True}}
    g = sd.SettingsDialog(old, parent=mw, host=mw)
    chk(g.chk_photo_on.isChecked() and g.chk_bizcard_on.isChecked() and g.chk_notes_on.isChecked() and g.chk_rh_on.isChecked(),
        "G 옛 설정 — 혼용·명함 폴더·노트·열람 이력 켬 그대로")
    rp = g.result_prefs()["picture"]
    chk(rp.get("slide_interval_s") == 7 and rp.get("bizcard_folder") == str(tmp), "G 옛 자동 넘김 간격·명함 폴더 값 그대로",
        str((rp.get("slide_interval_s"), rp.get("bizcard_folder"))))
    g.done(0)
    g = sd.SettingsDialog({"picture": {"view_kind": "pdf"}}, parent=mw, host=mw)
    chk(not g.chk_photo_on.isChecked() and not g.chk_bizcard_on.isChecked() and not g.chk_notes_on.isChecked()
        and not g.chk_rh_on.isChecked(), "G 옛 PDF 전용·명함 폴더 없음 — 모두 끔")
    # 261211-94 덧(종합 점검): 명함 폴더 없이 '명함 OCR 관리' 로 들이던 사람 — 자료(bizcard.db)가 있으면 켬 그대로
    from viewer.bizcard.store import db_path as _bz_db
    chk(not settings_store.bizcard_enabled({}), "G 명함 자료·폴더가 없으면 끔")
    _bz_db().write_bytes(b"")
    chk(settings_store.bizcard_enabled({}) and settings_store.bizcard_enabled({"view_kind": "mixed"}),
        "G 명함 폴더 없이 명함 자료만 있던 사람(업그레이드) — 주소록 켬")
    mw._prefs.setdefault("picture", {}).pop("bizcard_on", None)
    mw._prefs["picture"].pop("bizcard_folder", None)
    chk(mw.bookmark_tree.bizcard_on() is True, "G 그 사람은 업그레이드 뒤에도 '명함 OCR 관리' 줄이 보인다")
    g2 = sd.SettingsDialog({"picture": {"view_kind": "mixed"}}, parent=mw, host=mw)
    chk(g2.chk_bizcard_on.isChecked(), "G 환경설정 주소록 체크도 켬(같은 규칙)")
    g2.done(0)
    _bz_db().unlink()
    g.open_page("photo")
    chk(g.nav.currentItem().data(sd.PAGE_ROLE) == "addons", "G 옛 판이 기억한 '사진' 쪽 → 추가 기능")
    g.done(0)

    # ── F 겹침 규칙(사용자 보충 'pdf 전체화면에도') — 읽기·긋는 중엔 거르고, 읽기가 끝나면 다시 잰다 ──
    pw = PresentationWindow(str(pdf), 0, None, auto_s=1)
    pw.resize(1280, 720); pw.show_presentation(); spin(0.2)
    pw.read_set_page(0)
    spin(1.3)
    chk(pw._page == 0 and pw._auto_timer.isActive(), "F 본문 읽기가 쪽을 넘기는 중엔 자동 넘김을 거른다(타이머는 돈다)",
        str((pw._page, pw._auto_timer.isActive())))
    pw.read_end()
    chk(pw._auto_timer.isActive() and pw._auto_timer.remainingTime() > 800, "F 읽기가 멈추면 간격을 처음부터",
        str(pw._auto_timer.remainingTime()))
    spin(1.3)
    chk(pw._page == 1, "F 읽기 뒤에는 다시 넘긴다", str(pw._page))
    pw._cur_stroke = {"points": []}
    spin(1.2)
    chk(pw._page == 1, "F 선을 긋는 중엔 넘기지 않는다", str(pw._page))
    pw._cur_stroke = None
    pw.close(); spin(0.2)
    pic["slide_interval_s"] = 0
    mw._on_present_auto(5)
    chk(mw._prefs["picture"].get("slide_interval_s") == 5 and mw._auto_interval_s() == 5,
        "E 앱이 picture.slide_interval_s 에 기억(PDF·사진 한 값)")
    mw.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m_ in fails:
    print(" -", m_)
sys.stdout.flush()
os._exit(1 if fails else 0)
