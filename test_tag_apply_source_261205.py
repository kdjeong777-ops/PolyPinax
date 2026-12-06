# -*- coding: utf-8 -*-
"""해시태그 손보기 (261205-5, 태그 SOT §8.5·§8.7, 사용자 지시).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3).
A. '해시태그 수정' 찾기 칸에 글자를 쳐도 '붙은 태그' 목록은 그대로(사용자 보고 '붙은 태그의 내용이 사라져')
B. 태그 출처 나누기 — PDF 창의 '기존 태그'·PDF 자동 부여의 '알려진 태그' 에 명함 폴더·사진 태그가 없다, 사진 창은 사진 태그만
C. 도구 `태그 ▸` 네 항목 — 전체 태그 자동 부여 · 태그 수정 · 자동 태그 전체 삭제 · 삭제 파일 태그 정리
D. 창 [태그 자동 부여](PDF) — 고른 파일에만 붙고, ↶ 한 번에 그 전 기록으로 돌아간다
E. 창 [태그 자동 부여](사진) — 고른 사진의 머리 태그를 만들고, ↶ 로 되돌아간다
명함 값은 가짜만 쓴다(명함 SOT §2.1).
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_tag_source_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "태그 출처", echo=False)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond, timeout=15.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def rows(lw, kind=None):
    from viewer.widgets.tag_apply_dialog import KIND_ROLE
    return [lw.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lw.count())
            if lw.item(i).data(Qt.ItemDataRole.UserRole) and (kind is None or lw.item(i).data(KIND_ROLE) == kind)]


def jpg(p, model=None):
    from PIL import Image
    im = Image.new("RGB", (64, 48), (120, 140, 160))
    kw = {}
    if model:
        ex = Image.Exif()
        ex[0x0110] = model                               # Model
        kw["exif"] = ex.tobytes()
    im.save(p, "JPEG", **kw)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_tagsrc_"))
try:
    import test_fixtures as TFX
    TFX.autotag_off()                                    # 폴더를 열 때 도는 전체 계산이 D 를 흔들지 않게(검사 작성 SOT §14.7.2 의 23)
    docs = tmp / "docs"; docs.mkdir()
    cards = tmp / "cards"; cards.mkdir()
    pics = tmp / "pics"; pics.mkdir()
    A = TFX.small_pdf(str(docs / "a.pdf"), "alpha", 2)
    B = TFX.small_pdf(str(docs / "b.pdf"), "beta", 2)
    CARD = str(cards / "card1.jpg"); jpg(CARD)
    P1 = str(pics / "p1.jpg"); jpg(P1, model="TestCam")
    P2 = str(pics / "p2.jpg"); jpg(P2)
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw._prefs.setdefault("picture", {})["bizcard_folder"] = str(cards)
    mw._prefs["photo_kind_ocr"] = False                  # E 는 머리 태그만 본다(OCR·얼굴 찾기 없이)
    mw._prefs["photo_people"] = False
    mw.resize(1100, 700); mw.show(); pump(lambda: False, 0.3)
    bt = mw.bookmark_tree
    st = bt._tags
    st.set(A, ["가족", "아스팔트"])
    st.set(CARD, ["가짜회사"])                           # 명함 폴더 기록(가짜 값)
    st.set(P2, ["바다"])
    mw.open_folder(str(docs)); pump(lambda: len(list(bt._iter_file_nodes())) == 2, 10)

    from viewer.widgets import tag_apply_dialog as TAD
    real_exec = TAD.TagApplyDialog.exec
    shown = []
    TAD.TagApplyDialog.exec = lambda self_: (shown.append(self_), 0)[1]
    mw.open_tag_apply()
    TAD.TagApplyDialog.exec = real_exec
    dlg = shown[0] if shown else None
    chk(dlg is not None, "열림")
    if dlg is not None:
        dlg.show(); pump(lambda: False, 0.1)
        # A 찾기 칸 — 붙은 태그는 그대로
        dlg.lst_files.selectAll(); pump(lambda: False, 0.05)
        before = sorted(rows(dlg.lst_tags))
        dlg.ed_find.setText("asphalt"); pump(lambda: False, 0.05)
        after = sorted(rows(dlg.lst_tags))
        chk(before == ["가족", "아스팔트"] and after == before, "A 찾기 칸에 글자를 쳐도 붙은 태그 목록은 그대로", f"{before} → {after}")
        dlg.ed_find.setText(""); pump(lambda: False, 0.05)

        # B 출처 — PDF 창의 '기존 태그'
        dlg.lst_files.clearSelection()
        for i in range(dlg.lst_files.count()):
            if dlg.lst_files.item(i).data(Qt.ItemDataRole.UserRole) == B:
                dlg.lst_files.item(i).setSelected(True)
        pump(lambda: False, 0.05)
        known = rows(dlg.lst_avail, "tag")
        chk("가족" in known and "가짜회사" not in known and "바다" not in known,
            "B PDF 창 '기존 태그' — PDF 태그만(명함 폴더·사진 태그 없음)", str(known))
        allp = st.all_tags("pdf", mw._tag_card_dir()) if hasattr(mw, "_tag_card_dir") else st.all_tags()
        chk("가짜회사" not in allp and "바다" not in allp and "가족" in allp, "B PDF 자동 부여의 알려진 태그 — PDF 기록만", str(allp))

        # D 창 [태그 자동 부여] — 고른 파일(B)에만, ↶ 로 되돌림
        recA, recB = st.record(A), st.record(B)
        btn = getattr(dlg, "btn_auto", None)
        chk(btn is not None and btn.isVisible(), "D 창 위 줄에 [태그 자동 부여]")
        if btn is not None:
            btn.click()
            ok = pump(lambda: not dlg._auto_busy and mw.__dict__.get("_autotag_worker") is None, 60)
            chk(ok, "D 자동 부여가 끝난다(배경)")
            chk(bool(st.get_auto(B)), "D 고른 파일에 자동 태그가 붙는다", str(st.record(B)))
            chk(st.record(A) == recA, "D 고르지 않은 파일은 그대로", f"{recA} → {st.record(A)}")
            chk(dlg.btn_undo.isEnabled(), "D ↶ 가 켜진다")
            dlg.btn_undo.click(); pump(lambda: False, 0.05)
            chk(st.record(B) == recB, "D ↶ 한 번에 자동 부여 전으로", f"{recB} → {st.record(B)}")
            dlg.btn_redo.click(); pump(lambda: False, 0.05)
            chk(bool(st.get_auto(B)), "D ↷ 로 다시")
        dlg.reject()

    # C 도구 메뉴
    menu = next((a.menu() for a in mw.menuBar().actions() if a.text().startswith("도구")), None)
    subs = {a.text(): [x.text() for x in a.menu().actions()] for a in (menu.actions() if menu else []) if a.menu()}
    chk(subs.get("태그") == ["전체 태그 자동 부여", "태그 수정", "자동 태그 전체 삭제", "삭제 파일 태그 정리"],
        "C 도구 태그 ▸ 네 항목", str(subs.get("태그")))
    shown.clear()
    TAD.TagApplyDialog.exec = lambda self_: (shown.append(self_), 0)[1]
    acts = {x.text(): x for a in (menu.actions() if menu else []) if a.menu() and a.text() == "태그" for x in a.menu().actions()}
    if "태그 수정" in acts:
        acts["태그 수정"].trigger()
    TAD.TagApplyDialog.exec = real_exec
    chk(len(shown) == 1 and not shown[0]._show_cand_first, "C '태그 수정' 은 '#' 메뉴와 같게 연다")
    if shown:
        shown[0].reject()

    # E 사진 — 출처·[태그 자동 부여]
    pd = TAD.TagApplyDialog(st, [P1, P2], [P1], mw, keep=mw.__dict__.setdefault("_thread_keep", []))
    pd.show(); pump(lambda: False, 0.1)
    known = rows(pd.lst_avail, "tag")
    chk("가족" not in known and "가짜회사" not in known, "E 사진 창 '기존 태그' — 사진 태그만", str(known))
    rec1 = st.record(P1)
    if getattr(pd, "btn_auto", None) is not None:
        pd.btn_auto.click()
        chk(pump(lambda: not pd._auto_busy, 30), "E 사진 자동 부여가 끝난다(배경)")
        chk("TestCam" in st.get_auto_part(P1, "meta") and not st.get_auto_part(P2, "meta"),
            "E 고른 사진에만 머리 태그(장비)", f"{st.record(P1)} {st.record(P2)}")
        pd.btn_undo.click(); pump(lambda: False, 0.05)
        chk(st.record(P1) == rec1, "E ↶ 로 사진 자동 부여 전으로", f"{rec1} → {st.record(P1)}")
    else:
        chk(False, "E 사진 창에 [태그 자동 부여]")
    pd.reject()
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
