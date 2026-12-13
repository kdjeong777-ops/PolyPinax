# -*- coding: utf-8 -*-
"""261211-81(노트 SOT §9.7, 점검 261211-80 K27~K30, 사용자 지시 '업그레이드시 회귀 등의 문제가 없게'): 관련자료 업그레이드 회귀.

옛 판(1.1.1·1.1.2-beta.1) 사용자의 폴더를 시드로 — 이름이 `관련자료` 인 **사용자 폴더**(표식 없음)에 PDF·사진이 있다.
K27 표식 없는 `관련자료` 는 `iter_pdfs`(색인·책갈피창·사진 목록)·`scan_subfolders`·다시 색인에 그대로, 앱이 만든 것(표식)만 빠짐
K28 사진·표식 없는 폴더의 원문 이름 변경은 관련자료를 옮기지 않음, 새 자리에 같은 이름이 있으면 합치지 않음
K29 건너뜀은 상태 줄 알림 · 진행 창 제목이 '원본에 저장' 이 아님
K30 폴더 이름 변경(`_rename_folder`, 실제 길)이 모으는 짝에 관련자료 안 PDF 도
K35 표식 없는 기존 `관련자료` 가 있는 곳에 첨부·원문 옮기기 — 표식을 붙이지 않음(대신 자리·problems)
실제 `MainWindow`·책갈피창·색인을 오프스크린으로, 시험 설정 폴더. 수정 전 코드: K27·K28·K29·K30 실패.
"""
import os, sys, time, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_related_up_81")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "관련자료 업그레이드", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=8.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


REL = "관련자료"
tmp = Path(tempfile.mkdtemp(prefix="note81_"))
# ── 옛 판 폴더 시드: 사용자가 원래 쓰던 '관련자료' (표식 없음) ──
user_rel = tmp / REL
(user_rel / "계약서").mkdir(parents=True)
shutil.copy(fx.text_pdf(), user_rel / "참고문헌.pdf")
shutil.copy(fx.text_pdf(), user_rel / "계약서" / "부속.pdf")
im = QImage(32, 24, QImage.Format.Format_RGB32); im.fill(QColor("#884422")); im.save(str(user_rel / "현장.jpg"))
shutil.copy(fx.text_pdf(), tmp / "계약서.pdf")
im.save(str(tmp / "보고서.jpg"))
(user_rel / "보고서").mkdir()
(user_rel / "보고서" / "note.txt").write_text("x", encoding="utf-8")
rc = 1
try:
    from viewer.pathutil import iter_pdfs
    from viewer.widgets.bookmark_tree import scan_subfolders
    from viewer import file_carry

    # ── K27 ──
    try:
        found = {Path(p).name for p in iter_pdfs(tmp)}
        chk({"참고문헌.pdf", "부속.pdf"} <= found, "K27-1 표식 없는 사용자 관련자료의 PDF 가 목록·색인 수집에 그대로", str(found))
        pics = {Path(p).name for p in iter_pdfs(tmp, exts=(".jpg",))}
        chk("현장.jpg" in pics, "K27-2 사진 목록에도 그대로", str(pics))
        subs = [str(s) for s in scan_subfolders(tmp)]
        chk(any(s.endswith(REL) or (REL + os.sep) in s or s == REL for s in subs), "K27-3 하위 폴더 차림표에 사용자 관련자료", str(subs))
        from viewer.indexer import PdfIndex
        idx = PdfIndex(tmp.parent / (tmp.name + "_idx81.db"))
        idx.index_folder(tmp)
        rows = [r[0] for r in idx.conn.execute("SELECT path FROM files").fetchall()] if hasattr(idx, "conn") else []
        chk(any("참고문헌.pdf" in r for r in rows), "K27-4 다시 색인 뒤에도 사용자 관련자료 PDF 행이 남음", str(rows)[:300])
        try:
            idx.close()
        except Exception:
            pass
        # 앱이 만든 관련자료(표식)는 빠진다
        from viewer.notes import related
        other = tmp / "notedir"; other.mkdir()
        npdf = other / "원문.pdf"; shutil.copy(fx.text_pdf(), npdf)
        related.copy_in(npdf, user_rel / "참고문헌.pdf")
        marker = other / REL / ".polypdf-related"
        found2 = {str(p) for p in iter_pdfs(other)}
        chk(marker.is_file() and not any(REL in p for p in found2), "K27-5 앱이 만든 관련자료는 표식이 있고 목록에서 빠짐", str(found2))
        chk([p.name for p in related.list_files(npdf)] == ["참고문헌.pdf"], "K27-6 표식 파일은 관련자료 목록에 나오지 않음")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K27 예외")

    # ── K28 ──
    try:
        os.replace(tmp / "보고서.jpg", tmp / "보고서2.jpg")
        file_carry.carry_records([(str(tmp / "보고서.jpg"), str(tmp / "보고서2.jpg"))])
        chk((user_rel / "보고서" / "note.txt").exists() and not (user_rel / "보고서2").exists(), "K28-1 사진 이름 변경은 관련자료를 옮기지 않음")
        os.replace(tmp / "계약서.pdf", tmp / "계약서_최종.pdf")
        file_carry.carry_records([(str(tmp / "계약서.pdf"), str(tmp / "계약서_최종.pdf"))])
        chk((user_rel / "계약서" / "부속.pdf").exists() and not (user_rel / "계약서_최종").exists(),
            "K28-2 표식 없는 사용자 관련자료\\계약서\\ 는 원문 이름 변경에 따라가지 않음")
        n2 = other / "원문2.pdf"
        (other / REL / "원문2").mkdir()
        (other / REL / "원문2" / "keep.txt").write_text("k", encoding="utf-8")
        os.replace(npdf, n2)
        probs = []
        file_carry.carry_records([(str(npdf), str(n2))], problems=probs)
        chk((other / REL / "원문" / "참고문헌.pdf").exists() and sorted(p.name for p in (other / REL / "원문2").iterdir()) == ["keep.txt"],
            "K28-3 새 자리에 같은 이름이 있으면 합치지 않음")
        chk(probs == ["원문"], "K29-1 건너뛴 관련자료는 problems 로(부른 쪽이 알림)", str(probs))
        os.replace(n2, npdf)
        shutil.rmtree(other / REL / "원문2")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K28 예외")

    # ── K35 (261211-81 덧, 점검 261211-80): 표식 없는 기존 관련자료에 표식을 붙이지 않음 ──
    try:
        umark = user_rel / ".polypdf-related"
        sp = tmp / "요약원문.pdf"; shutil.copy(fx.text_pdf(), sp)
        src = other / "summary35.txt"; src.write_text("s", encoding="utf-8")
        dst, fb = related.copy_in(sp, src)
        chk(not umark.exists() and fb and not (user_rel / "요약원문").exists(), "K35-1 copy_in — 사용자 관련자료에 쓰지도 표식을 붙이지도 않고 대신 자리로", str((dst, fb)))
        found3 = {Path(x).name for x in iter_pdfs(tmp)}
        chk({"참고문헌.pdf", "부속.pdf"} <= found3, "K35-2 첨부 뒤에도 사용자 PDF 가 목록에 그대로", str(found3))
        chk("summary35.txt" in [x.name for x in related.list_files(sp)], "K35-3 대신 자리에 넣은 파일이 관련자료 목록에")
        moved = tmp / "원문.pdf"
        os.replace(npdf, moved)
        probs35 = []
        file_carry.carry_records([(str(npdf), str(moved))], problems=probs35)
        chk(not umark.exists() and not (user_rel / "원문").exists() and (other / REL / "원문" / "참고문헌.pdf").exists() and probs35 == ["원문"],
            "K35-4 원문을 사용자 관련자료 옆으로 옮겨도 그 안으로 옮기거나 표식을 붙이지 않고 problems", str(probs35))
        os.replace(moved, npdf)
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K35 예외")

    # ── K29·K30 (실제 창) ──
    try:
        from viewer.app import MainWindow
        mw = MainWindow()
        mw._skip_save_on_close = True
        mw.resize(1300, 850); mw.show(); pump()
        titles = []
        _rmj = mw._run_merge_job
        mw._run_merge_job = lambda job, title, *a, **k: (titles.append(title), _rmj(job, title, *a, **k))[1]
        shown = []
        _sm = mw.status.showMessage
        mw.status.showMessage = lambda text, ms=0: (shown.append(str(text)), _sm(text, ms))[1]
        (other / REL / "원문2").mkdir()
        (other / REL / "원문2" / "keep.txt").write_text("k", encoding="utf-8")
        n2 = other / "원문2.pdf"
        os.replace(npdf, n2)
        mw._on_files_relocated([[str(npdf), str(n2)]])
        pump(lambda: any("관련자료" in s for s in shown), 8)
        chk(titles and all(t != "원본에 저장" for t in titles), "K29-2 진행 창 제목이 '원본에 저장' 이 아님", str(titles))
        chk(any("관련자료 폴더를 옮기지 못했습니다" in s and "원문" in s for s in shown), "K29-3 건너뛴 관련자료는 상태 줄 알림", str(shown[-3:]))
        shutil.rmtree(other / REL / "원문2")
        os.replace(n2, npdf)
        # K30 — 실제 폴더 이름 변경
        from PyQt6.QtWidgets import QInputDialog
        bt = mw.bookmark_tree
        got = []
        bt.filesRelocated.connect(lambda pairs: got.extend(pairs))
        _gt = QInputDialog.getText
        QInputDialog.getText = staticmethod(lambda *a, **k: ("notedir2", True))
        try:
            bt._rename_folder(other)
        finally:
            QInputDialog.getText = _gt
        pump(lambda: bool(got), 8)
        olds = [Path(o).name for o, _n in got]
        chk("원문.pdf" in olds and "참고문헌.pdf" in olds, "K30 폴더 이름 변경 짝에 관련자료 안 PDF 도", str(olds))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("K29·K30 예외")
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
