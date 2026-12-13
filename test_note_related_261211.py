# -*- coding: utf-8 -*-
"""261211-79(노트 SOT §9.7, 사용자 지시·결정): 관련자료 — 요약 파일 원본·동영상 등을 원문 옆 `관련자료\\<원문 이름>\\` 에.

실제 `MainWindow`(노트 켬)·`NotesController`·`Inserter` 를 오프스크린으로, 시험 설정 폴더.
A. 요약 파일 넣기 → 내용은 본문, 원본은 `관련자료\\doc79\\`(같은 이름은 ' (2)') · [관련자료] 처음엔 꺼짐 → 넣은 뒤 켜짐
B. [관련자료 첨부] → 동영상을 관련자료에 복사만 · 차림표 줄 · PDF 는 2창 · 사진은 사진 모드 · 그 밖은 폴더 열기(탐색기)
C. 원문 폴더에 못 쓰면 노트 자료 폴더 `related\\<해시>` · [관련자료] 가 그 자리도 본다
D. 앱 안 이름 변경(`_on_files_relocated` → carry, 배경) 뒤 관련자료 폴더가 새 이름으로 · 옛 `관련자료` 는 지움 · 복사는 옮기지 않음
E. `iter_pdfs`(색인·책갈피창·사진 목록)·`scan_subfolders` 가 `관련자료` 를 뺀다
F. 단추 이름 '요약 파일 넣기'·아이콘 셋
수정 전 코드: 모두 실패(관련자료 모듈·단추 없음, 목록에 관련자료 PDF 가 나옴).
"""
import os, sys, time, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_related_79")
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 관련자료", echo=False)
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


tmp = Path(tempfile.mkdtemp(prefix="note79_"))
pdf = tmp / "doc79.pdf"
shutil.copy(fx.text_pdf(), pdf)
REL = "관련자료"
rc = 1
try:
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1400, 900); mw.show(); pump()
    mw._apply_prefs({**mw._prefs, "notes": {"on": True}}); pump()
    ctl = mw._notes_ctl
    mw.open_pdf(pdf)
    fx.wait_main_open(mw)                                  # 검사 작성 SOT §14.7.2 의 28
    mw.act_toggle_search.setChecked(True)
    mw.search_tabs.setCurrentWidget(ctl.pane); pump()
    ctl.doc_changed()
    pump(lambda: ctl._loaded_for == str(pdf) and not ctl.pane.editor.isReadOnly(), 8)
    pane = ctl.pane
    rdir = tmp / REL / "doc79"

    # ── F ──
    try:
        b = pane.buttons
        chk("요약 파일 넣기" in b["ai"].toolTip() and "AI 요약 넣기" not in b["ai"].toolTip(), "F1 단추 이름 '요약 파일 넣기'", b["ai"].toolTip())
        from viewer.widgets.icons import _DRAW
        chk(all(k in _DRAW for k in ("summary_file", "attach", "related")) and "attach" in b and "related" in b,
            "F2 아이콘 summary_file·attach·related 와 단추 둘")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("F 예외")

    # ── A ──
    try:
        chk(not pane.buttons["related"].isEnabled(), "A1 관련자료가 없으면 [관련자료] 꺼짐(흐림)")
        md = tmp / "src" / "sum79.md"
        md.parent.mkdir()
        md.write_text("# Head\n\nsummary words 79\n", encoding="utf-8")
        ctl.ins.files([str(md)], pane.editor.textCursor().position())
        pump(lambda: (rdir / "sum79.md").exists() and "summary words 79" in pane.editor.toPlainText(), 8)
        chk((rdir / "sum79.md").exists() and (rdir / "sum79.md").read_text(encoding="utf-8") == md.read_text(encoding="utf-8"),
            "A2 원본은 관련자료\\doc79\\sum79.md 에 복사")
        chk("summary words 79" in pane.editor.toPlainText() and md.exists(), "A3 내용은 본문에, 고른 원본은 그대로")
        pump(lambda: pane.buttons["related"].isEnabled(), 5)
        chk(pane.buttons["related"].isEnabled(), "A4 넣은 뒤 [관련자료] 켜짐")
        ctl.ins.files([str(md)], pane.editor.textCursor().position())
        pump(lambda: (rdir / "sum79 (2).md").exists(), 8)
        chk((rdir / "sum79 (2).md").exists(), "A5 같은 이름은 ' (2)'(덮어쓰지 않음)")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("A 예외")

    # ── B ──
    try:
        vid = tmp / "src" / "clip79.mp4"
        vid.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
        sub_pdf = tmp / "src" / "ref79.pdf"
        shutil.copy(fx.text_pdf(), sub_pdf)
        pic = tmp / "src" / "pic79.png"
        from PyQt6.QtGui import QImage, QColor
        im = QImage(40, 30, QImage.Format.Format_RGB32); im.fill(QColor("#3366aa")); im.save(str(pic))
        body0 = pane.editor.toPlainText()
        ctl.ins.attach_files([str(vid), str(sub_pdf), str(pic)])
        pump(lambda: (rdir / "pic79.png").exists() and len(ctl._related_files) >= 5, 8)
        chk((rdir / "clip79.mp4").read_bytes() == vid.read_bytes() and pane.editor.toPlainText() == body0,
            "B1 첨부 → 관련자료에 복사만(본문 그대로)")
        chk("관련자료" in pane.last_notice, "B2 한 일 알림(상태 줄)", repr(pane.last_notice))
        ctl._fill_related_menu()
        names = [a.text() for a in pane.related_menu.actions() if a.text()]
        chk({"clip79.mp4", "ref79.pdf", "sum79.md"} <= set(names) and names[-1] == "폴더 열기", "B3 차림표 — 파일 줄 + [폴더 열기]", str(names))
        opened, shown = [], []
        mw.open_in_right_pane = lambda p: opened.append(p)
        from viewer.notes import related
        _rv = related.reveal
        related.reveal = lambda p: shown.append(p)
        try:
            for a in pane.related_menu.actions():
                if a.text() in ("ref79.pdf", "clip79.mp4"):
                    a.trigger()
        finally:
            related.reveal = _rv
            del mw.open_in_right_pane
        # 사진 — 실제 사진 모드 길(그 폴더·그 사진, 사용자 결정 '사진은 PolyPDF 사진 모드로 열어')
        for a in pane.related_menu.actions():
            if a.text() == "pic79.png":
                a.trigger()
        pump(lambda: getattr(mw, "_photo_mode", False) and str(getattr(mw.main_view, "_path", "") or mw.main_view.current_file() or "").endswith("pic79.png"), 10)
        cur = str(mw.main_view.current_file() or "")
        chk(getattr(mw, "_photo_mode", False) and cur.endswith("pic79.png"), "B6 사진은 PolyPDF 사진 모드로 그 사진", repr((getattr(mw, "_photo_mode", None), cur)))
        mw._set_photo_mode(False, load_last=False); pump(timeout=0.3)
        chk(opened == [str(rdir / "ref79.pdf")], "B4 PDF 는 2창(open_in_right_pane)", str(opened))
        chk(shown == [str(rdir / "clip79.mp4")], "B5 동영상은 탐색기에서 그 파일 짚기(폴더 열기)", str(shown))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("B 예외")

    # ── C ──
    try:
        from viewer.notes import related
        ro = tmp / "ro"; ro.mkdir()
        rpdf = ro / "rodoc.pdf"; shutil.copy(fx.text_pdf(), rpdf)
        (ro / REL).write_text("not a folder", encoding="utf-8")      # 원문 폴더에 관련자료 폴더를 만들 수 없음
        dst, fb = related.copy_in(rpdf, tmp / "src" / "clip79.mp4")
        from viewer.notes.store import notes_dir
        chk(fb and Path(dst).exists() and str(Path(notes_dir()) / "related") in str(dst), "C1 못 쓰면 노트 자료 폴더 related\\<해시>", str(dst))
        chk([p.name for p in related.list_files(rpdf)] == ["clip79.mp4"], "C2 보는 길은 그 자리도 본다")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("C 예외")

    # ── D ──
    try:
        new = tmp / "doc79_renamed.pdf"
        ctl.save_now(); ctl.queue.flush(); pump(timeout=0.3)
        mw.open_pdf(rpdf)                                  # 원문을 놓아야 이름을 바꿀 수 있다(열린 파일 잠금)
        fx.wait_main_open(mw)
        pump(timeout=0.3)
        os.replace(pdf, new)
        mw._on_files_relocated([[str(pdf), str(new)]])
        ndir = tmp / REL / "doc79_renamed"
        pump(lambda: (ndir / "clip79.mp4").exists(), 10)
        chk((ndir / "clip79.mp4").exists() and (ndir / "sum79.md").exists() and not rdir.exists(),
            "D1 이름 변경 → 관련자료\\doc79_renamed\\ 로 옮김", str(list(ndir.iterdir()) if ndir.exists() else None))
        from viewer import file_carry
        cp = tmp / "copy79.pdf"; shutil.copy(new, cp)
        file_carry.carry_records([(str(new), str(cp))], copy=True)
        chk(not (tmp / REL / "copy79").exists() and (ndir / "clip79.mp4").exists(), "D2 복사는 옮기지 않음")
        other = tmp / "sub"; other.mkdir()
        moved = other / "doc79_renamed.pdf"
        os.replace(new, moved)
        file_carry.carry_records([(str(new), str(moved))], copy=False)
        chk((other / REL / "doc79_renamed" / "clip79.mp4").exists() and not (tmp / REL).exists(),
            "D3 다른 폴더로 옮김 → 따라가고 비게 된 옛 관련자료 폴더는 지움")
    except Exception:
        import traceback; traceback.print_exc(); fails.append("D 예외")

    # ── E ──
    try:
        from viewer.pathutil import iter_pdfs
        from viewer.widgets.bookmark_tree import scan_subfolders
        found = [str(p) for p in iter_pdfs(tmp)]
        chk(not any(REL in p for p in found) and any(p.endswith("doc79_renamed.pdf") for p in found),
            "E1 iter_pdfs 가 관련자료로 내려가지 않음", str(found))
        subs = [str(s) for s in scan_subfolders(tmp)]
        chk(not any(REL in s for s in subs) and any("sub" in s for s in subs), "E2 하위 폴더 차림표에 관련자료 없음", str(subs))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("E 예외")
    rc = 1 if fails else 0
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
    rc = 1
print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush()
os._exit(rc)
