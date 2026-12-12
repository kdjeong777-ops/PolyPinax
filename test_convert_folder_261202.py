# -*- coding: utf-8 -*-
"""261202-6: 폴더 변환 — 폴더 안 PDF 를 한 번에 (형식 변환 SOT §2.5, 틀은 응답성 SOT §4.10).

사용자 지시 "변환도 폴더로 실행될 수 있게 해" · 결정: 공용 틀 하나 / 변환 창 [폴더 고르기] + 책갈피창 폴더 줄 둘 다 /
저장 위치 고르게(처음 원본 옆, 고른 폴더면 하위 구조 그대로) / 하위 폴더 포함·PDF 만·결과가 새로 있으면 건너뜀.
`test_fixtures.pdf_tree()` 폴더를 실제 `action_convert_folder`·`action_convert`(변환 창 exec·끝 창만 가짜 응답)로:
  A  변환 창 [폴더 고르기] — 파일 창에 있음, 사진 창·고른 쪽 창에는 없음 · 폴더 모드(폴더 묶음 보임·범위 문서 전체만) · 고른 값 기억(`convert_folder`)
  B  원본 옆 — 하위 폴더 포함(넷)/뺌(둘), `~` 파일·PDF 아닌 파일·원본 백업 폴더는 변환하지 않음
  C  고른 폴더 — 하위 구조 그대로
  D  결과가 새로 있으면 건너뜀(` (2)` 없음) · 끄면 ` (2)` · 원본이 더 새로우면 다시
  E  한 파일 실패(깨진 PDF)가 일괄을 멈추지 않음 · 끝 글에 수
  F  책갈피창 폴더 줄 `저장 ▸` '변환 (폴더)' → `action_convert_folder`, 파일 창 [폴더 고르기] 로 고른 폴더도 같은 길
**수정 전 코드로 실패.**
"""
import os, shutil, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import test_fixtures
test_fixtures.app_name("convert_folder_261202")
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard                                   # 검사 작성 SOT §14.7.2 의 6 — 남은 모달은 닫고 적는다
guard = modal_guard.install(label=lambda: "폴더 변환", watch_ms=0, echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def spin(n=5, ms=20):
    for _ in range(n):
        app.processEvents(); QTest.qWait(ms)


def rel_all(root):
    out = []
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            out.append(os.path.relpath(os.path.join(dp, f), root).replace("\\", "/"))
    return sorted(out)


TMP = Path(tempfile.mkdtemp(prefix="convfolder_test_"))
try:
    QMessageBox.question = staticmethod(lambda *x, **k: QMessageBox.StandardButton.No)
    infos = []
    QMessageBox.information = staticmethod(lambda *x, **k: infos.append(x[2] if len(x) > 2 else ""))
    QMessageBox.warning = staticmethod(lambda *x, **k: infos.append(x[2] if len(x) > 2 else ""))
    from viewer import convert
    from viewer.widgets import convert_dialog as cdmod
    from viewer.widgets.convert_dialog import ConvertDialog

    # ── A. 변환 창 ──
    one = test_fixtures.small_pdf(TMP / "one.pdf", "ONE")
    d1 = ConvertDialog(None, files=[one], page_count=2)
    d1.show(); app.processEvents()
    btn = getattr(d1, "btn_folder", None)
    chk(btn is not None and btn.isVisible(), "A 파일 변환 창에 [폴더 고르기]")
    d2 = ConvertDialog(None, files=[one], page_count=1, keys=convert.PHOTO_KEYS)
    d3 = ConvertDialog(None, files=[one], page_count=2, picked_pages=[0])
    d2.show(); d3.show(); app.processEvents()
    chk(getattr(d2, "btn_folder", None) is not None and not d2.btn_folder.isVisible()
        and not d3.btn_folder.isVisible(), "A 사진 창·고른 쪽 창에는 [폴더 고르기] 없음")
    d2.close(); d3.close()
    if hasattr(d1, "set_folder"):
        d1.set_folder(str(TMP))
        app.processEvents()
        chk(d1.folder() == str(TMP) and d1.g_folder.isVisible() and d1.rb_all.isChecked() and not d1._g_rng.isEnabled()
            and TMP.name in d1.lbl_target.text(), "A 폴더 모드 — 폴더 묶음 보임·범위 문서 전체만·대상 줄", d1.lbl_target.text())
        fp = {}
        d4 = ConvertDialog(None, files=[one], page_count=2, folder=str(TMP), folder_prefs=fp)
        d4.chk_sub.setChecked(False); d4.chk_skip.setChecked(False)
        d4.ed_dest.setText(str(TMP / "dest")); d4.rb_dest_dir.setChecked(True)
        d4._accept()
        chk(fp == {"sub": False, "skip": False, "dest": "dir", "dest_dir": str(TMP / "dest")}, "A [변환] 뒤 폴더 값 기억", str(fp))
        d5 = ConvertDialog(None, files=[one], page_count=2, folder=str(TMP), folder_prefs=fp)
        chk(d5.folder_options() == {"sub": False, "skip": False, "dest_dir": str(TMP / "dest")}, "A 다음 창의 처음 값 = 지난 값",
            str(d5.folder_options()))
        d6 = ConvertDialog(None, files=[one], page_count=2, folder=str(TMP), folder_prefs={})
        chk(d6.folder_options() == {"sub": True, "skip": True, "dest_dir": None}, "A 처음 값 — 하위 폴더·건너뛰기 켬·원본 옆",
            str(d6.folder_options()))
    else:
        chk(False, "A 변환 창에 폴더 모드가 있다")
    d1.close()

    # ── 실제 창 ──
    setup = {"fn": None}

    def fake_exec(dlg):
        if setup["fn"]:
            setup["fn"](dlg)
        dlg._accept()
        return dlg.result() or cdmod.ConvertDialog.DialogCode.Accepted
    cdmod.ConvertDialog.exec = fake_exec
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1200, 800); mw.show(); spin()

    def opts(sub=True, skip=True, dest=None, key="txt"):
        def fn(dlg):
            if key in dlg._fmt_btn:                   # 261211-42: 형식은 체크박스 — 그 형식 하나만 체크
                for k_, b_ in dlg._fmt_btn.items():
                    b_.setChecked(k_ == key)
            dlg.chk_sub.setChecked(sub); dlg.chk_skip.setChecked(skip)
            if dest:
                dlg.ed_dest.setText(str(dest)); dlg.rb_dest_dir.setChecked(True)
            else:
                dlg.rb_dest_src.setChecked(True)
        return fn

    def run_folder(root, **o):
        setup["fn"] = opts(**o)
        fn = getattr(mw, "action_convert_folder", None)
        if fn is None:
            chk(False, "MainWindow.action_convert_folder 가 있다")
            return False
        r = fn(str(root)); spin(3)
        return r

    # ── B. 원본 옆 ──
    r1 = TMP / "r1"
    test_fixtures.pdf_tree(r1)
    before = set(rel_all(r1))
    ok = run_folder(r1)
    new = sorted(set(rel_all(r1)) - before)
    chk(ok and new == ["B.txt", "a.txt", "sub/c.txt", "sub/deep/d.txt"],
        "B 원본 옆 — 하위 폴더까지 넷, ~ 파일·txt·_원본 은 변환 안 함", str(new))
    if (r1 / "a.txt").exists():
        chk("AAA heading 1" in (r1 / "a.txt").read_text(encoding="utf-8-sig"), "B 결과에 그 파일의 글")
    r2 = TMP / "r2"
    test_fixtures.pdf_tree(r2)
    before = set(rel_all(r2))
    run_folder(r2, sub=False)
    new = sorted(set(rel_all(r2)) - before)
    chk(new == ["B.txt", "a.txt"], "B 하위 폴더 뺌 — 맨 위 둘만", str(new))

    # ── C. 고른 폴더 ──
    r3 = TMP / "r3"; dest = TMP / "out3"
    test_fixtures.pdf_tree(r3)
    before = set(rel_all(r3))
    run_folder(r3, dest=dest)
    chk(set(rel_all(r3)) == before, "C 고른 폴더면 원본 폴더에는 아무것도 안 만든다")
    chk(rel_all(dest) == ["B.txt", "a.txt", "sub/c.txt", "sub/deep/d.txt"] if dest.exists() else False,
        "C 고른 폴더에 하위 구조 그대로", str(rel_all(dest) if dest.exists() else None))

    # ── D. 건너뛰기 ──
    infos.clear()
    before = set(rel_all(r1))
    msgs = []
    real_q = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *x, **k: msgs.append(x[2] if len(x) > 2 else "") or QMessageBox.StandardButton.No)
    run_folder(r1)
    chk(set(rel_all(r1)) == before, "D 결과가 새로 있으면 건너뜀 — ' (2)' 없음", str(sorted(set(rel_all(r1)) - before)))
    last = (infos + msgs)[-1:] or [""]
    chk("4" in last[0] and ("건너뜀" in last[0] or "skip" in last[0].lower()), "D 끝 글에 건너뜀 수", str(last))
    future = time.time() + 120
    os.utime(r1 / "a.pdf", (future, future))
    before = set(rel_all(r1))
    run_folder(r1)
    new = sorted(set(rel_all(r1)) - before)
    chk(new == ["a (2).txt"], "D 원본이 더 새로우면 다시 변환", str(new))
    before = set(rel_all(r1))
    run_folder(r1, skip=False)
    new = sorted(set(rel_all(r1)) - before)
    chk(len(new) == 4 and all(" (2)" in n or " (3)" in n for n in new), "D 건너뛰기를 끄면 ' (2)' 로 새로", str(new))
    QMessageBox.question = real_q

    # ── E. 한 파일 실패 ──
    r4 = TMP / "r4"
    test_fixtures.small_pdf(r4 / "good.pdf", "GOOD")
    (r4 / "bad.pdf").write_bytes(b"not really a pdf")
    test_fixtures.small_pdf(r4 / "z.pdf", "ZZZ")
    infos.clear()
    msgs.clear()
    QMessageBox.question = staticmethod(lambda *x, **k: msgs.append(x[2] if len(x) > 2 else "") or QMessageBox.StandardButton.No)
    run_folder(r4)
    QMessageBox.question = real_q
    chk((r4 / "good.txt").exists() and (r4 / "z.txt").exists() and not (r4 / "bad.txt").exists(),
        "E 깨진 PDF 하나가 일괄을 멈추지 않음", str(rel_all(r4)))
    last = (msgs + infos)[-1:] or [""]
    chk("bad.pdf" in last[0], "E 끝 글에 실패 목록", str(last))
    r5 = TMP / "r5"; r5.mkdir()
    infos.clear()
    run_folder(r5)
    chk(infos and ("없습니다" in infos[-1] or "no" in infos[-1].lower()), "E PDF 가 없으면 '변환할 PDF 가 없습니다'", str(infos))

    # ── F. 책갈피창 폴더 줄·파일 창 [폴더 고르기] ──
    from viewer.widgets.ctx_menu import CtxMenu
    bt = mw.bookmark_tree
    menu = CtxMenu(bt)
    try:
        bt._tree_save_menu(menu, None, [], folder_files=[], folder=Path(r2))
    except TypeError as e:
        chk(False, "F 폴더 줄 저장 메뉴가 폴더를 받는다", repr(e))

    def all_actions(m):
        for a in m.actions():
            yield a
            if a.menu() is not None:
                yield from all_actions(a.menu())
    acts = [a for a in all_actions(menu) if a.text().replace("&", "") == "변환 (폴더)"]
    chk(len(acts) == 1, "F 폴더 줄 저장 ▸ 에 '변환 (폴더)'(읽은 파일이 없어도)", str([a.text() for a in all_actions(menu)]))
    called = []
    mw.action_convert_folder = lambda d, fmt=None: called.append(str(d))
    if acts:
        acts[0].trigger(); spin(2)
    chk(called == [str(r2)], "F '변환 (폴더)' → action_convert_folder(그 폴더)", str(called))
    del mw.action_convert_folder
    # 파일 창 [폴더 고르기] 로 고른 폴더 → 같은 폴더 변환 길
    r6 = TMP / "r6"
    test_fixtures.small_pdf(r6 / "x.pdf", "XXX")

    def pick(dlg):
        opts()(dlg)
        dlg.set_folder(str(r6))
    setup["fn"] = pick
    mw.action_convert(files=[one], fmt="txt"); spin(3)
    chk((r6 / "x.txt").exists() and not (TMP / "one.txt").exists(), "F 파일 창에서 [폴더 고르기] 로 고르면 그 폴더를 변환",
        str(rel_all(r6)))
    mw.close(); spin(2)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
