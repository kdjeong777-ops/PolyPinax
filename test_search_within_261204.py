# -*- coding: utf-8 -*-
"""261204-34(검색창 SOT §9.1~§9.3): 검색결과 — 우클릭 모두 펼치기·접기, 조각 글의 찾은 말 굵게, 검색창 '결과 내' 체크.

사용자 지시 '마우스 옵션으로 내용 모두 접기/펼치기 추가 · 검색된 내용에서 검색한 항목은 볼드체 등으로 구분하기 쉽게 ·
검색한 후 해당 리스트에서 추가 검색하는 기능 추가', 결정 '검색창 결과 내 체크'·'굵게만'.
실제 색인·실제 마우스·키·컨텍스트 메뉴 이벤트로:
  A  '결과 내' 체크는 범위 단추 바로 오른쪽, 처음엔 꺼짐
  B  조각 글 — 대괄호 없이, 찾은 말만 굵게(그린 그림이 굵게 없는 것과 다르다), 엑셀 글은 종전 '<…>' 그대로
  C  연산자 질의는 조각 안 긍정 낱말 모두 굵게, '-' 낱말은 아님 · 정규식은 맞은 자리
  D  결과 목록 오른쪽 누름 → '모두 접기'·'모두 펼치기' (결과 없으면 끈 채·툴팁)
  E  '결과 내' 켜고 찾으면 앞 결과 쪽 중 두 말이 다 있는 쪽만 · 본문 강조는 두 말 · 상태줄 '결과 내 검색'
  F  켜 둔 채 또 좁히기 · '-낱말' 로 빼기 · .* 토글로 다시 찾아도 처음 좁힐 때의 바탕으로
  G  결과가 없으면 보통 검색(상태줄 알림) · 끄면 전체에서
수정 전 코드는 '결과 내' 체크가 없어 A 부터 실패한다.
"""
import os, sys, time, faulthandler, tempfile, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(240, exit=True)

from PyQt6.QtCore import QStandardPaths, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(echo=False)
from PyQt6.QtCore import QCoreApplication as _QCA
_QCA.setApplicationName("polypdf_search_within_%d" % os.getpid())
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, ("" if c else extra))
    if not c:
        fails.append(m)


def make_pdf(path, words_by_page):
    import fitz
    d = fitz.open()
    for words in words_by_page:
        pg = d.new_page(width=420, height=595)
        pg.insert_text((50, 80), "page text " + words, fontsize=12)
    d.save(str(path)); d.close()


def wait(cond, sec=8.0):
    t0 = time.time()
    while time.time() - t0 < sec and not cond():
        app.processEvents(); time.sleep(0.02)
    app.processEvents()
    return cond()


tmp = tempfile.mkdtemp(prefix="polypdf_within_")
try:
    from pathlib import Path
    folder = Path(tmp) / "pdfs"; folder.mkdir()
    Z, M, A = folder / "z_doc.pdf", folder / "m_doc.pdf", folder / "a_doc.pdf"
    make_pdf(Z, ["alpha beta", "alpha gamma", "beta", "alpha beta delta"])
    make_pdf(M, ["alpha beta omega", "gamma"])
    make_pdf(A, ["beta", "zeta"])
    from viewer.indexer import PdfIndex
    db = Path(tmp) / "index.db"
    ix = PdfIndex(db)
    for p in (Z, M, A):
        ix.index_file(p)
    ix.close()

    from test_fixtures import wait_main_open
    from viewer.app import MainWindow, HistoryItem
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1500, 900); mw.show(); mw.activateWindow(); QTest.qWait(200)
    mw._db_path = db
    mw._folder = folder
    bt = mw.bookmark_tree
    bt.load_folder(folder)
    wait(lambda: len(bt.all_file_paths()) == 3)
    mw._refresh_search_scope()
    mw._load_main(HistoryItem(str(Z), 0, "", "bookmark")); wait_main_open(mw); QTest.qWait(150)
    mw._vm_search(); QTest.qWait(100)
    sb, sr, mv = mw.search_bar, mw.search_results, mw.main_view
    QTest.mouseClick(sb.btn_scope, Qt.MouseButton.LeftButton); QTest.qWait(50)
    chk(sb.scope() == "folder", "준비 — 범위 '폴더'")

    # A
    lay = sb.layout()
    chk(lay.indexOf(sb.chk_within) == lay.indexOf(sb.btn_scope) + 1 and not sb.chk_within.isChecked()
        and sb.chk_within.text() == "결과 내",
        "A '결과 내' 체크는 범위 단추 바로 오른쪽·처음 꺼짐")

    done = []
    _orig = mw._on_search_finished

    def spy(q, r, **kw):
        _orig(q, r, **kw); done.append(q)
    mw._on_search_finished = spy
    msgs = []

    def search_enter(q):
        QTest.mouseClick(sb.edit, Qt.MouseButton.LeftButton); sb.edit.selectAll()
        QTest.keyClicks(sb.edit, q); n0 = len(done)
        QTest.keyClick(sb.edit, Qt.Key.Key_Return)
        ok = wait(lambda: len(done) > n0)
        msgs.append(mw.status.currentMessage())          # 끝난 뒤 상태줄
        QTest.qWait(150)
        return ok

    def pages():
        out = set()
        for i in range(sr.tree.topLevelItemCount()):
            t = sr.tree.topLevelItem(i)
            for j in range(t.childCount()):
                c = t.child(j)
                if c.data(0, sr.DATA_FILE):
                    out.add((t.text(0), int(c.data(0, sr.DATA_PAGE))))
        return out

    def item_of(name, page):
        for i in range(sr.tree.topLevelItemCount()):
            t = sr.tree.topLevelItem(i)
            if t.text(0) != name:
                continue
            for j in range(t.childCount()):
                c = t.child(j)
                if c.data(0, sr.DATA_PAGE) == page and c.data(0, sr.DATA_FILE):
                    return c
        return None

    def bold_words(it):
        hits = it.data(0, sr.DATA_HITS) or []
        return [it.text(0)[a:b].lower() for a, b in hits]

    # B
    chk(search_enter("alpha"), "준비 — 검색 끝")
    chk(pages() == {("z_doc", 0), ("z_doc", 1), ("z_doc", 3), ("m_doc", 0)}, "준비 — alpha 쪽 넷", str(pages()))
    it = item_of("z_doc", 0)
    chk(it is not None and "[" not in it.text(0) and "<" not in it.text(0) and "alpha" in it.text(0),
        "B 조각 글에 대괄호·표시 없음", it.text(0) if it else "")
    chk(it is not None and bold_words(it) == ["alpha"], "B 찾은 말만 굵게", str(bold_words(it) if it else None))
    sr.tree.scrollToItem(it); QTest.qWait(50)
    rect = sr.tree.visualItemRect(it)
    img_b = sr.tree.viewport().grab(rect).toImage()
    hits = it.data(0, sr.DATA_HITS)
    it.setData(0, sr.DATA_HITS, None); QTest.qWait(30)
    img_n = sr.tree.viewport().grab(rect).toImage()
    it.setData(0, sr.DATA_HITS, hits); QTest.qWait(30)
    chk(img_b != img_n, "B 굵게 그린 그림은 굵게 없는 그림과 다르다")
    chk(any("<alpha>" in r.snippet for r in sr.get_displayed_results()), "B 엑셀 글은 종전 '<…>' 그대로")

    # C
    chk(search_enter("alpha beta"), "준비 — 연산자 검색 끝")
    it = item_of("z_doc", 0)
    chk(it is not None and sorted(bold_words(it)) == ["alpha", "beta"], "C 연산자 — 긍정 낱말 모두 굵게", str(bold_words(it) if it else None))
    chk(search_enter("alpha -gamma"), "준비 — NOT 검색 끝")
    it = item_of("z_doc", 3)
    chk(it is not None and bold_words(it) == ["alpha"] and item_of("z_doc", 1) is None, "C '-' 낱말은 굵게 하지 않는다",
        str(bold_words(it) if it else None))
    QTest.mouseClick(sb.btn_regex, Qt.MouseButton.LeftButton)
    wait(lambda: True, 0.3)
    chk(search_enter("al.ha"), "준비 — 정규식 검색 끝")
    it = item_of("m_doc", 0)
    chk(it is not None and bold_words(it) == ["alpha"], "C 정규식 — 맞은 자리 굵게", str(bold_words(it) if it else None))
    QTest.mouseClick(sb.btn_regex, Qt.MouseButton.LeftButton); QTest.qWait(50)
    chk(search_enter("alpha"), "준비 — 다시 alpha")

    # D
    picked = []
    _qexec = QMenu.exec

    def fake_exec(menu, *a, **kw):
        acts = [x for x in menu.actions() if not x.isSeparator()]
        picked.append([(x.text(), x.isEnabled(), x.toolTip()) for x in acts])
        want = fake_exec.want
        for x in acts:
            if x.text() == want:
                return x
        return None
    QMenu.exec = fake_exec

    def right_click(want):
        fake_exec.want = want
        pos = QPoint(20, 10)
        ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, sr.tree.viewport().mapToGlobal(pos))
        QApplication.sendEvent(sr.tree.viewport(), ev); QTest.qWait(50)

    def all_expanded(v):
        return all(sr.tree.topLevelItem(i).isExpanded() == v for i in range(sr.tree.topLevelItemCount()))
    right_click("모두 접기")
    chk(picked and [t for t, _e, _t in picked[-1]] == ["모두 펼치기", "모두 접기"], "D 메뉴 — 모두 펼치기·모두 접기", str(picked))
    chk(sr.tree.topLevelItemCount() >= 2 and all_expanded(False), "D '모두 접기' — 파일 줄 모두 접힘")
    right_click("모두 펼치기")
    chk(all_expanded(True), "D '모두 펼치기' — 모두 펼침")
    saved = (list(sr._results), sr._query)
    sr.set_results("", [])
    right_click("모두 접기")
    chk(picked and all(not e and t for _x, e, t in picked[-1]), "D 결과 없으면 끈 채·툴팁에 까닭", str(picked[-1]))
    QMenu.exec = _qexec
    sr.set_results(saved[1], saved[0])

    # E
    QTest.mouseClick(sb.chk_within, Qt.MouseButton.LeftButton, pos=QPoint(6, sb.chk_within.height() // 2))
    chk(sb.chk_within.isChecked() and sb.within(), "E 마우스로 '결과 내' 켬")
    chk(search_enter("beta"), "준비 — 결과 내 검색 끝")
    chk(pages() == {("z_doc", 0), ("z_doc", 3), ("m_doc", 0)}, "E 앞 결과 쪽 중 두 말이 다 있는 쪽만(a_doc·z 3쪽 아님)", str(pages()))
    chk("결과 내 검색 완료" in msgs[-1], "E 상태줄 '결과 내 검색 완료'", msgs[-1])
    from viewer.query import parse
    chk(sorted(parse(mv._query).positives) == ["alpha", "beta"] if getattr(mv, "_query", None) is not None else False,
        "E 본문 강조는 두 말", str(getattr(mv, "_query", None)))
    it = item_of("z_doc", 0)
    chk(it is not None and sorted(bold_words(it)) == ["alpha", "beta"], "E 조각 글도 두 말 굵게", str(bold_words(it) if it else None))
    chk(sb.edit.text() == "beta", "E 검색 칸에는 친 글만", sb.edit.text())

    # F
    chk(search_enter("-delta"), "준비 — 빼기")
    chk(pages() == {("z_doc", 0), ("m_doc", 0)}, "F '-낱말' 로 빼기(바탕 = 'beta' 결과)", str(pages()))
    for _ in range(2):                                  # .* 켬 → 끔 — 같은 글로 다시 찾음
        n0 = len(done)
        QTest.mouseClick(sb.btn_regex, Qt.MouseButton.LeftButton)
        wait(lambda: len(done) > n0); QTest.qWait(150)
    chk(not sb.btn_regex.isChecked() and pages() == {("z_doc", 0), ("m_doc", 0)},
        "F .* 토글로 다시 찾아도 처음 좁힐 때의 바탕으로", str(pages()))
    chk(search_enter("omega"), "준비 — 또 좁히기")
    chk(pages() == {("m_doc", 0)}, "F 켜 둔 채 또 좁히기", str(pages()))
    chk(search_enter("delta"), "준비 — 좁힌 결과에 없는 말")
    chk(pages() == set(), "F 좁힌 결과(m_doc 1쪽)에 없는 말이면 빈 결과(z 4쪽의 delta 는 아님)", str(pages()))

    # G
    sr.set_results("", []); mw._last_results = []
    chk(search_enter("beta"), "준비 — 결과 없을 때")
    chk(("a_doc", 0) in pages() and ("z_doc", 2) in pages(), "G 결과가 없으면 보통 검색", str(pages()))
    chk("지금 결과가 없어" in msgs[-1], "G 상태줄 알림", msgs[-1])
    chk(search_enter("alpha"), "준비 — 바탕 alpha")
    QTest.mouseClick(sb.chk_within, Qt.MouseButton.LeftButton, pos=QPoint(6, sb.chk_within.height() // 2))
    chk(not sb.within(), "G 마우스로 끔")
    chk(search_enter("beta"), "준비 — 끄고 검색")
    chk(("a_doc", 0) in pages() and ("z_doc", 2) in pages(), "G 끄면 전체에서", str(pages()))
    mw.close()
except Exception:
    import traceback; traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("FAILED:", len(fails)) if fails else print("ALL PASS")
sys.stdout.flush()
os._exit(1 if fails else 0)          # Qt 소멸 단계 충돌을 피한다(MainWindow 검사 관례)
