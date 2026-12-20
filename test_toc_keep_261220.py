# -*- coding: utf-8 -*-
"""저장이 원본 책갈피를 지우지 않고, 아래 책갈피창의 고침도 묻는다 (261211-224·-225, 책갈피창·저장 SOT §4.7.9·§4.7.13·§4.7.33).

결함 -224 쪽 편집 저장이 왼쪽 책갈피창 줄에서만 책갈피를 모아, 접혀 있거나 그 목록에 없는 파일이면 '모름' 을 '없음' 으로 저장했다(12 → 0).
결함 -225 종료 확인이 왼쪽 책갈피창만 봐 아래(2창) 책갈피창의 저장 안 한 고침을 묻지 않고 닫았다. 한 창에서 두 파일을 고치면 하나만 저장됐다.
실제 MainWindow·닫기 이벤트(`mw.close()`)·썸네일 쪽 삭제·책갈피창 조작으로(오프스크린, 시험 설정 — 검사 작성 SOT §14.7.2).
A 모두 접기 · B 목록에 없는 파일 · C 2단 오른쪽의 다른 폴더 파일 — 쪽을 지우고 저장해도 제목·쪽·단계·쪽 안 위치·색·굵게·펼침·웹 주소가 남는다
D 목차 없는 PDF 는 그대로 없음 · E 사용자가 다 지웠으면 없음 · F 고친 책갈피는 고친 대로 새 쪽 번호로
G 책갈피를 읽지 못하면 저장을 멈추고 원본·편집이 남는다(다른 이름으로 저장은 된다)
H 아래 책갈피창의 고침 — 닫을 때 묻고 [취소] 면 남고 [저장 후 종료] 면 저장 · 되살리기 사본에도 · 폴더를 바꿀 때도 묻는다
I 한 창에서 두 파일을 고치면 둘 다 저장 · J 책갈피를 고치지 않은 저장은 책갈피를 다시 쓰지 않는다
"""
import os, sys, time, shutil, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_toc_keep_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "책갈피 지키기", echo=False)
import test_fixtures as TF
TF.autotag_off()
import fitz
fails = []
ANSWER = {"pick": None}
ASKED = []
WARNED = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def spin(sec):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        time.sleep(0.01)


def _exec(box, *a, **k):
    ASKED.append(box.text())
    box._clicked = next((b for b in box.buttons() if b.text() == ANSWER["pick"]), None) or next(
        (b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.RejectRole), None)
    return 0


QMessageBox.exec = _exec
QMessageBox.clickedButton = lambda box: getattr(box, "_clicked", None)
QMessageBox.question = staticmethod(lambda *a, **k: ASKED.append(a[2]) or ANSWER.get("q", QMessageBox.StandardButton.Yes))
QMessageBox.warning = staticmethod(lambda *a, **k: WARNED.append(a[2]) or QMessageBox.StandardButton.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)


QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(one / "새 이름.pdf"), "PDF (*.pdf)"))


def rich(dst):
    """쪽 안 위치·색·굵게·펼침·웹 주소가 저마다 다른 책갈피를 가진 PDF."""
    d = fitz.open(TF.text_pdf())
    P = fitz.Point
    d.set_toc([
        [1, "첫 장", 1, {"kind": 1, "to": P(30, 100), "zoom": 2, "color": (1, 0, 0), "bold": True}],
        [2, "첫 절", 2, {"kind": 1, "to": P(10, 200), "zoom": 0, "italic": True}],
        [2, "지울 절", 3, {"kind": 1, "to": P(10, 50), "zoom": 0}],
        [1, "둘째 장", 5, {"kind": 1, "to": P(0, 300), "zoom": 1.5}],
        [2, "둘째 절", 6, {"kind": 1, "to": P(0, 333), "zoom": 0}],
        [1, "누리집", -1, {"kind": 2, "uri": "https://example.com/"}],
    ])
    x = d.get_outline_xrefs()
    d.xref_set_key(x[0], "Count", "2")         # 첫 장 펼침, 둘째 장 접힘
    d.xref_set_key(x[3], "Count", "-1")
    d.save(str(dst)); d.close()


def toc(p):
    """[(단계, 제목, 쪽, 목적지 꼬리 또는 주소, 색, 글꼴 깃발, 펼침 부호)]"""
    out = []
    with fitz.open(str(p)) as d:
        rows, xs = d.get_toc(simple=False), d.get_outline_xrefs()
        for (lv, t, pg, e), x in zip(rows, xs):
            dest = d.xref_get_key(x, "Dest")[1]
            if dest == "null":
                dest = d.xref_get_key(x, "A/D")[1]
            tail = dest[dest.index("/"):].rstrip("]").strip() if "/" in dest else e.get("uri") or ""
            out.append((lv, t, pg, " ".join(tail.split()), e.get("color"), bool(e.get("bold")), bool(e.get("italic")),
                        d.xref_get_key(x, "Count")[1][:1] == "-"))
    return out


def npages(p):
    with fitz.open(str(p)) as d:
        return d.page_count


def without3(rows):
    """3쪽을 지운 뒤 있어야 할 것."""
    return [r[:2] + (r[2] - 1 if r[2] > 3 else r[2],) + r[3:] for r in rows if r[2] != 3]


root = Path(tempfile.mkdtemp(prefix="polypdf_tockeep_"))
try:
    one, two, three = root / "one", root / "two", root / "three"
    for d in (one, two, three):
        d.mkdir()
    for p in (one / "a.pdf", one / "c.pdf", one / "e.pdf", one / "f.pdf", one / "g.pdf", two / "b.pdf", two / "h.pdf", three / "x.pdf"):
        rich(p)
    with fitz.open(TF.text_pdf()) as d:
        d.set_toc([])
        d.save(str(one / "d.pdf"))
    with fitz.open(str(one / "g.pdf")) as d:            # G — 목차 뿌리는 있는데 첫 항목이 깨졌다
        rt = int(d.xref_get_key(d.pdf_catalog(), "Outlines")[1].split()[0])
        first = int(d.xref_get_key(rt, "First")[1].split()[0])
        d.update_object(first, "null")
        d.save(str(one / "g2.pdf"))
    os.replace(one / "g2.pdf", one / "g.pdf")
    want = toc(one / "a.pdf")
    chk(len(want) == 6 and len({r[3] for r in want}) == 6, "준비 — 책갈피 여섯, 목적지가 모두 다르다", str(want))

    from viewer.app import MainWindow
    from viewer.history import HistoryItem as HI
    from viewer import bg_write
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 850); mw.show(); spin(0.3)
    bt, br, pt = mw.bookmark_tree, mw.bookmark_tree_right, mw.page_thumbs

    def row(tree, p):
        return next((n for n in tree._iter_file_nodes() if os.path.normcase(str(n.data(0, tree.DATA_FILE))) == os.path.normcase(str(p))), None)

    def load(p):
        mw._load_main(HI(str(p), 0, "", "bookmark")); spin(0.3)
        TF.wait_main_open(mw); spin(0.4)

    def drop3():
        pt.list.clearSelection(); pt.list.item(2).setSelected(True); pt.list.setCurrentRow(2)
        pt._delete_selected(); spin(0.2)

    def close(pick):
        ASKED.clear(); WARNED.clear(); ANSWER["pick"] = pick
        r = mw._confirm_close_edit()             # 닫기 이벤트가 부르는 그 판정(창은 다음 시험에 쓴다)
        spin(0.4); TF.wait_main_open(mw); spin(0.3)
        return r

    def edit(tree, on=True):
        if tree.is_edit_mode() != on:
            tree.btn_edit.setChecked(on); spin(0.3)

    def rename_first(tree, p, text):
        """그 파일의 첫 책갈피 제목을 바꾼다 — 책갈피창의 실제 값 바꾸기 길(`replace_file_bookmarks`)."""
        n = row(tree, p)
        n.setExpanded(True); spin(0.3)
        rows = tree.toc_rows_for_save(p) if hasattr(tree, "toc_rows_for_save") else tree.bookmarks_of(p)
        rows = [tuple(r) for r in rows]
        tree.replace_file_bookmarks(str(p), [(text,) + rows[0][1:]] + rows[1:]); spin(0.2)

    mw.open_folder(one); spin(0.8)
    bt.toggle_expand_all(False) if hasattr(bt, "toggle_expand_all") else bt._op_expand_all(False)
    edit(bt)

    # A — 모두 접기(목차를 읽지 않은 줄)
    load(one / "a.pdf"); drop3()
    chk(close("저장 후 종료") is True and npages(one / "a.pdf") == 29, "A 모두 접기 — 쪽 삭제를 저장했다", str((ASKED, WARNED)))
    chk(toc(one / "a.pdf") == without3(want), "A 책갈피의 제목·쪽·위치·색·펼침·주소가 그대로", "\n%s\n%s" % (toc(one / "a.pdf"), without3(want)))

    # B — 어느 책갈피창 목록에도 없는 파일
    load(three / "x.pdf"); drop3()
    chk(row(bt, three / "x.pdf") is None, "B 준비 — 목록에 없다")
    chk(close("저장 후 종료") is True and npages(three / "x.pdf") == 29 and toc(three / "x.pdf") == without3(want),
        "B 목록에 없는 파일도 책갈피가 남는다", str(toc(three / "x.pdf")))

    # D — 목차 없는 PDF
    load(one / "d.pdf"); drop3()
    chk(close("저장 후 종료") is True and npages(one / "d.pdf") == 29 and toc(one / "d.pdf") == [] and not WARNED,
        "D 책갈피 없는 PDF 는 그대로 저장", str(WARNED))

    # E — 사용자가 책갈피를 모두 지우고 쪽도 지움
    load(one / "e.pdf"); n = row(bt, one / "e.pdf"); n.setExpanded(True); spin(0.4)
    bt.tree.clearSelection()
    for i in range(n.childCount()):
        n.child(i).setSelected(True)
    bt.tree.selectionModel().setCurrentIndex(bt.tree.indexFromItem(n.child(0)), bt.tree.selectionModel().SelectionFlag.NoUpdate)
    bt._op_delete(); spin(0.2)
    chk(n.childCount() == 0 and bt._dirty, "E 준비 — 책갈피를 다 지웠다", str(n.childCount()))
    drop3()
    chk(close("저장 후 종료") is True and npages(one / "e.pdf") == 29 and toc(one / "e.pdf") == [], "E 정말 다 지웠으면 없이 저장", str(toc(one / "e.pdf")))

    # F — 고친 책갈피 + 쪽 삭제
    load(one / "f.pdf"); rename_first(bt, one / "f.pdf", "고친 장"); drop3()
    chk(close("저장 후 종료") is True, "F 저장", str(WARNED))
    got = [(r[0], r[1], r[2]) for r in toc(one / "f.pdf")]
    chk(got[0] == (1, "고친 장", 1) and (1, "둘째 장", 4) in got and not any("지울" in r[1] for r in got) and npages(one / "f.pdf") == 29,
        "F 고친 제목이 새 쪽 번호로 들어간다", str(got))

    # G — 책갈피를 읽지 못하는 PDF
    load(one / "g.pdf"); drop3()
    before = (one / "g.pdf").read_bytes()
    chk(close("저장 후 종료") is False, "G 읽지 못하면 저장을 멈춘다(닫지 않는다)")
    chk((one / "g.pdf").read_bytes() == before and any("책갈피를 읽지 못했습니다" in w for w in WARNED) and mw._page_edits_dirty(),
        "G 원본·편집이 그대로이고 까닭을 알린다", str(WARNED))
    mw._force_save_as = True
    try:
        WARNED.clear()
        ok = mw._save_page_edits_for(str(one / "g.pdf")); spin(0.5)
    finally:
        mw._force_save_as = False
    made = list(one.glob("새 이름*.pdf"))
    chk(bool(ok) and len(made) == 1 and npages(made[0]) == 29 and (one / "g.pdf").read_bytes() == before, "G 다른 이름으로 저장은 된다", str((ok, made, WARNED)))
    if not ok:
        mw._discard_page_edits(str(one / "g.pdf")); spin(0.2)

    # J — 책갈피를 고치지 않은 [저장](문서 정보만) — 책갈피는 다시 쓰지 않는다
    from viewer import doc_meta as dm
    load(one / "c.pdf"); row(bt, one / "c.pdf").setExpanded(True); spin(0.4)
    dm.set_pending(str(one / "c.pdf"), "title", "가짜 제목")
    bt._op_save(str(one / "c.pdf"), quiet=True); spin(0.4); TF.wait_main_open(mw)
    with fitz.open(str(one / "c.pdf")) as d:
        t = d.metadata.get("title")
    chk(t == "가짜 제목" and toc(one / "c.pdf") == want, "J 문서 정보만 저장해도 책갈피 위치·색·펼침이 그대로", "%s %s" % (t, toc(one / "c.pdf")))

    # I — 한 창에서 두 파일을 고치고 편집 모드를 끈다
    rename_first(bt, one / "a.pdf", "고친 a"); rename_first(bt, one / "c.pdf", "고친 c")
    chk(close(None) is False and any("저장하지 않은" in t for t in ASKED), "I 닫을 때 묻는다 — [취소]")
    ANSWER["q"] = QMessageBox.StandardButton.Save
    edit(bt, False); spin(0.5); TF.wait_main_open(mw)
    chk(toc(one / "a.pdf")[0][1] == "고친 a" and toc(one / "c.pdf")[0][1] == "고친 c", "I 두 파일의 고침이 모두 저장됐다",
        str((toc(one / "a.pdf")[0][1], toc(one / "c.pdf")[0][1])))
    chk(not bt.is_edit_mode() and not bt._dirty, "I 편집 모드가 꺼지고 남은 고침이 없다")

    # C — 2단, 오른쪽에 다른 폴더의 파일(아래 창은 보기 모드)
    edit(bt); load(one / "c.pdf"); mw._view_as_split(); spin(0.5); TF.wait_main_open(mw)
    mw._set_active_pane(1); mw._set_pane_folder(1, two); spin(0.8); load(two / "b.pdf")
    drop3()
    chk(close("저장 후 종료") is True and npages(two / "b.pdf") == 29 and toc(two / "b.pdf") == without3(want),
        "C 오른쪽의 다른 폴더 파일도 책갈피가 남는다", str(toc(two / "b.pdf")))

    # H — 아래 책갈피창의 고침(왼쪽은 보기 모드)
    edit(bt, False); edit(br)
    chk(br.is_edit_mode() and not mw._in_edit() and close(None) is True and not ASKED, "H 준비 — 아래 창만 편집 모드, 고침이 없으면 묻지 않는다", str(ASKED))
    mw._recover_start(); spin(0.3)
    rename_first(br, two / "h.pdf", "아래 고침")
    chk(close(None) is False and any("저장하지 않은" in t for t in ASKED) and br._dirty, "H 아래 책갈피창의 고침도 닫을 때 묻고 [취소] 면 남는다", str(ASKED))
    rec = [r.get("bookmarks") for r in mw._recover_collect()["files"].values() if r["path"].endswith("h.pdf")]
    chk(bool(rec) and rec[0][0][0] == "아래 고침", "H 되살리기 사본에도 남는다", str(rec)[:200])
    ASKED.clear(); ANSWER["pick"] = None
    chk(mw.open_folder(three, pane=1) is False and bool(ASKED) and br._dirty and row(br, two / "h.pdf") is not None, "H 아래 폴더를 바꿀 때도 묻고 [계속 편집] 이면 그대로", str(ASKED))
    chk(close("저장 후 종료") is True and toc(two / "h.pdf")[0][1] == "아래 고침" and not br._dirty, "H [저장 후 종료] 면 저장된다", str(toc(two / "h.pdf")[:1]))
    chk([r[:3] for r in toc(two / "h.pdf")][1:5] == [r[:3] for r in want][1:5], "H 나머지 책갈피는 그대로", str(toc(two / "h.pdf")))
    rename_first(br, two / "h.pdf", "버릴 고침")
    ASKED.clear()
    chk(close("저장 안 하고 종료") is True and toc(two / "h.pdf")[0][1] == "아래 고침", "H [저장 안 하고 종료] 면 파일은 그대로")
    # 같은 파일이 두 창에 — 나중에 고친 것 하나로 저장되고 한 번만 묻는다
    br._dirty = False
    mw._set_pane_folder(1, one); spin(0.8); edit(bt); edit(br)
    rename_first(bt, one / "c.pdf", "위에서"); rename_first(br, one / "c.pdf", "아래에서")
    chk(close("저장 후 종료") is True and toc(one / "c.pdf")[0][1] == "아래에서" and len(ASKED) == 1 and not bt._dirty and not br._dirty,
        "H 두 창이 같은 파일을 고치면 나중 것으로 한 번에", str((toc(one / "c.pdf")[0][1], ASKED, bt._dirty, br._dirty)))
    # 실제 닫기 이벤트
    rename_first(br, one / "c.pdf", "닫기 시험")
    ASKED.clear(); ANSWER["pick"] = None
    chk(mw.close() is False and bool(ASKED), "H 실제 창 닫기 — 묻고 [취소] 면 닫히지 않는다")
    ANSWER["pick"] = "저장 후 종료"
    chk(mw.close() is True and toc(one / "c.pdf")[0][1] == "닫기 시험", "H 실제 창 닫기 — 저장하고 닫힌다", str(toc(one / "c.pdf")[:1]))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    try:
        from viewer import bg_write as _bw
        _bw.flush()
    except Exception:
        pass
    shutil.rmtree(str(root), ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
