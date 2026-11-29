# -*- coding: utf-8 -*-
"""261129-1(검색창 SOT §4.5): 검색 결과는 파일 차례로 찾아 찾은 것부터 묶음으로 보인다.

사용자 지시 '검색한 후 검색창에 내용이 늦게 표시되는데, 이를 빠르게 표시되는 것을 검토해. 검색된 내용부터 일부를 블럭 단위로
표시하는 것도 검토해'. 결정 '파일별 차례로 묶음 표시'·'첫 결과 바로, 이후 0.2초마다'·'개수순은 끝나면 한 번 정렬'·'상태줄 찾는 중 n/전체'.
  A  search_files 는 종전 search 와 같은 결과(연산자·대소문자·정규식·자리 없는 파일 섞어)·limit 에서 멈춤
  B  index_file 이 파일 쪽 자리(row_lo·row_hi)를 적고, 있던 색인은 finish_migration 이 채운다, 어긋난 자리는 믿지 않는다
  C  큰 색인(3만 쪽)에서 파일 하나 찾기가 종전 search(paths=[그 파일])보다 10배 넘게 빠르다
  D  실제 검색칸 Enter(폴더 범위) — 끝나기 전에 묶음이 목록에 붙고, 파일 줄 차례 = 책갈피창 차례, 상태줄 '찾는 중',
     끝나도 같으면 다시 그리지 않는다(첫 파일 줄이 같은 객체)
  E  개수순이면 끝난 뒤 한 번 개수순으로 다시 정렬된다
  F  새 검색은 앞 검색을 멈춘다 — 목록엔 새 검색 결과만
  G~I 261129-13(SOT 점검): '-' 낱말뿐 검색도 앞 검색을 멈춘다 · 범위를 모르는 검색(SearchWorker)의 늦은 결과가 새 결과를 덮지 않는다 ·
     앞 검색의 오류가 지금 검색 결과를 버리지 않는다
  J  261129-16(§4.1): 틀린 정규식이면 결과 목록을 비운다(앞 검색이 붙이다 만 결과를 남기지 않는다)
수정 전 코드는 search_files·row_lo 가 없고 묶음 없이 끝에 한 번에 그려 실패한다.
"""
import os, sys, time, tempfile, shutil, random, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("POLYPDF_LANG", None)
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(400, exit=True)
from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)                 # 검사 작성 SOT §14.7.2
from PyQt6.QtCore import QCoreApplication
QCoreApplication.setApplicationName("polypdf_search_stream_%d" % os.getpid())
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer import i18n
i18n.install(app, "ko")
import modal_guard
modal_guard.install(echo=False)
from pathlib import Path
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, ("" if c else extra))
    if not c:
        fails.append(m)


def wait(cond, sec=20.0):
    t0 = time.time()
    while time.time() - t0 < sec and not cond():
        app.processEvents(); time.sleep(0.01)
    app.processEvents()
    return cond()


tmp = Path(tempfile.mkdtemp(prefix="polypdf_stream_"))
try:
    from viewer.indexer import PdfIndex
    from viewer.query import flat_text
    if not hasattr(PdfIndex, "search_files"):
        chk(False, "A search_files 가 있다")
        raise SystemExit("search_files 없음 — 나머지는 볼 수 없다")

    # ── A: 같은 결과 ──
    WORDS = "아스팔트 포장 다짐 온도 균열 ASTM astm Asphalt 시험 기준 2024-10 표 3.5 품질-관리 골재".split()
    rnd = random.Random(5)
    ix = PdfIndex(tmp / "a.db"); c = ix.conn
    paths = []
    with c:
        for f in range(30):
            p = "C:\\d\\doc%03d.pdf" % f; paths.append(p)
            fid = c.execute("INSERT INTO files(path, mtime, page_count, size) VALUES(?,?,?,?)", (p, 0.0, 10, 1)).lastrowid
            rows = []
            for g in range(10):
                tx = "\n".join(" ".join(rnd.choice(WORDS) for _ in range(8)) for _ in range(6))
                rows.append((flat_text(tx), tx, fid, g))
            c.executemany("INSERT INTO pages2(flat, text, file_id, page_index) VALUES(?,?,?,?)", rows)
            last = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            if f % 7:                                   # 일부는 자리 없음 — 종전 꼴로 찾는다
                c.execute("UPDATE files SET row_lo=?, row_hi=? WHERE id=?", (last - 9, last, fid))
    bad = []
    for q, mode in [("아스팔트", None), ("다짐 온도", None), ("균열|포장 -시험", None), ('"품질 관리"', None),
                    ("ASTM", (True, False)), ("astm 균열", (True, False)), (r"\d{4}-\d{2}", (False, True)),
                    (r"(?-i:ASTM)", (False, True)), ("3.5", None), ("Asphalt|ASTM", (True, False))]:
        a = sorted((r.file_path, r.page_index, r.match_count, r.snippet) for r in ix.search(q, paths=paths, mode=mode, limit=10 ** 6))
        b = sorted((r.file_path, r.page_index, r.match_count, r.snippet)
                   for _, _, rs in ix.search_files(q, paths, mode=mode, limit=10 ** 6) for r in rs)
        if a != b or not a:
            bad.append((q, len(a), len(b)))
    chk(not bad, "A search_files = 종전 search(연산자·대소문자·정규식·자리 없는 파일)", str(bad))
    got = [r for _, _, rs in ix.search_files("아스팔트", paths, limit=25) for r in rs]
    chk(len(got) == 25, "A limit 에 닿으면 멈춘다", str(len(got)))
    order = [p for _, p, _ in ix.search_files("아스팔트", list(reversed(paths)))]
    chk(order[:3] == list(reversed(paths))[:3], "A 준 차례대로 파일을 낸다")
    # 어긋난 자리는 믿지 않는다 — 다른 파일 범위를 가리켜도 결과는 그 파일 것만
    fid0, lo0, hi0 = c.execute("SELECT id, row_lo, row_hi FROM files WHERE path=?", (paths[1],)).fetchone()
    with c:
        c.execute("UPDATE files SET row_lo=?, row_hi=? WHERE path=?", (lo0, hi0, paths[2]))   # 2번 파일이 1번 자리를 가리킴
    r2 = [r for _, _, rs in ix.search_files("아스팔트", [paths[2]]) for r in rs]
    chk(all(r.file_path == paths[2] for r in r2) and r2, "B 어긋난 자리는 믿지 않는다(종전 꼴로 그 파일 것만)")
    ix.close()

    # ── B: index_file 이 자리를 적고, 있던 색인은 채운다 ──
    import fitz
    pdfs = []
    for k in range(3):
        d = fitz.open()
        for g in range(5):
            d.new_page().insert_text((50, 80), "alpha beta page %d file %d" % (g, k), fontsize=12)
        pp = tmp / ("f%d.pdf" % k); d.save(str(pp)); d.close(); pdfs.append(pp)
    ix = PdfIndex(tmp / "b.db")
    for pp in pdfs:
        ix.index_file(pp)
    rr = ix.conn.execute("SELECT row_lo, row_hi, page_count FROM files ORDER BY id").fetchall()
    chk(all(r[0] is not None and r[1] - r[0] + 1 == r[2] for r in rr), "B index_file 이 row_lo·row_hi 를 적는다", str(rr))
    with ix.conn:                                       # 옛 색인 흉내 — 자리를 지우고 표식
        ix.conn.execute("UPDATE files SET row_lo=NULL, row_hi=NULL")
        ix.conn.execute(PdfIndex._MIGRATE_STATE)
        ix.conn.execute("INSERT OR REPLACE INTO migrate_state(name, pos) VALUES(?, 0)", (PdfIndex.ROW_RANGE,))
    ix.finish_migration()
    rr2 = ix.conn.execute("SELECT row_lo, row_hi FROM files ORDER BY id").fetchall()
    left = ix.conn.execute("SELECT count(*) FROM migrate_state WHERE name=?", (PdfIndex.ROW_RANGE,)).fetchone()[0]
    chk([tuple(r) for r in rr2] == [(r[0], r[1]) for r in rr] and left == 0, "B 있던 색인은 finish_migration 이 채우고 표식을 지운다", str(rr2))
    ix.close()

    # ── C: 큰 색인에서 파일 하나 ──
    ix = PdfIndex(tmp / "c.db"); c = ix.conn
    big = []
    texts = ["\n".join(" ".join(rnd.choice(WORDS) for _ in range(14)) for _ in range(30)) for _ in range(200)]
    with c:
        for f in range(300):
            p = "C:\\big\\doc%04d.pdf" % f; big.append(p)
            fid = c.execute("INSERT INTO files(path, mtime, page_count, size) VALUES(?,?,?,?)", (p, 0.0, 100, 1)).lastrowid
            c.executemany("INSERT INTO pages2(flat, text, file_id, page_index) VALUES(?,?,?,?)",
                          [(flat_text(texts[(f + g) % 200]), texts[(f + g) % 200], fid, g) for g in range(100)])
            last = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            c.execute("UPDATE files SET row_lo=?, row_hi=? WHERE id=?", (last - 99, last, fid))
    one = [big[150]]

    def best(fn, n=3):
        ts = []
        for _ in range(n):
            t = time.perf_counter(); fn(); ts.append(time.perf_counter() - t)
        return min(ts)
    t_old = best(lambda: ix.search("아스팔트", paths=one))
    t_new = best(lambda: [r for _, _, rs in ix.search_files("아스팔트", one) for r in rs])
    n_new = len([r for _, _, rs in ix.search_files("아스팔트", one) for r in rs])
    chk(n_new == 100 and t_new * 10 < t_old, "C 3만 쪽 색인에서 파일 하나 — 종전보다 10배 넘게 빠르다",
        "종전 %.0f ms · 새 %.1f ms · %d쪽" % (t_old * 1000, t_new * 1000, n_new))
    print("   (종전 %.0f ms → 새 %.1f ms)" % (t_old * 1000, t_new * 1000))
    ix.close()

    # ── D~F: 실제 앱 ──
    folder = tmp / "pdfs"; folder.mkdir()
    names_ = ["c_doc", "a_doc", "b_doc", "d_doc"]
    counts = {"c_doc": 1, "a_doc": 3, "b_doc": 2, "d_doc": 1}       # alpha 가 든 쪽 수
    for nm in names_:
        d = fitz.open()
        for g in range(4):
            d.new_page().insert_text((50, 80), ("alpha " if g < counts[nm] else "beta ") + "x%d" % g, fontsize=12)
        d.save(str(folder / (nm + ".pdf"))); d.close()
    db = tmp / "app.db"
    ix = PdfIndex(db)
    for nm in names_:
        ix.index_file(folder / (nm + ".pdf"))
    ix.close()
    from viewer import workers as W
    W.SearchFilesWorker.BATCH_S = 0.0                   # 파일마다 묶음 — 묶음이 끝보다 먼저 오는지 본다
    from viewer.app import MainWindow, HistoryItem
    from test_fixtures import wait_main_open
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1400, 900); mw.show(); mw.activateWindow(); QTest.qWait(200)
    mw._db_path = db; mw._folder = folder
    bt = mw.bookmark_tree
    bt.load_folder(folder)
    wait(lambda: len(bt.all_file_paths()) == 4)
    mw._refresh_search_scope()
    mw._load_main(HistoryItem(str(folder / "c_doc.pdf"), 0, "", "bookmark")); wait_main_open(mw); QTest.qWait(150)
    mw._vm_search(); QTest.qWait(100)
    sb, sr = mw.search_bar, mw.search_results
    sb.set_scope("folder")
    log = []
    _app, _fin = sr.append_results, sr.finish_results
    sr.append_results = lambda rs: (log.append(("batch", len(rs), sr.tree.topLevelItemCount())), _app(rs))
    sr.finish_results = lambda q, rs, empty_file=None: (log.append(("finish", len(rs), sr.tree.topLevelItemCount())),
                                                        _fin(q, rs, empty_file=empty_file))
    msgs = []
    _show = mw.status.showMessage
    mw.status.showMessage = lambda m, *a: (msgs.append(m), _show(m, *a))

    def enter(q):
        log.clear()
        QTest.mouseClick(sb.edit, Qt.MouseButton.LeftButton); sb.edit.selectAll()
        QTest.keyClicks(sb.edit, q); QTest.keyClick(sb.edit, Qt.Key.Key_Return)
        return wait(lambda: any(e[0] == "finish" for e in log))

    chk(enter("alpha"), "D 검색이 끝났다")
    batches = [e for e in log if e[0] == "batch" and e[1]]
    fin_i = next((i for i, e in enumerate(log) if e[0] == "finish"), -1)
    chk(len(batches) >= 2 and log.index(batches[0]) < fin_i, "D 끝나기 전에 묶음이 목록에 붙는다", str(log))
    tops = [sr.tree.topLevelItem(i) for i in range(sr.tree.topLevelItemCount())]
    want = [Path(p).stem for p in bt.ordered_pdf_files()]
    chk([t.text(0) for t in tops] == want, "D 파일 줄 차례 = 책갈피창 차례", "%s / %s" % ([t.text(0) for t in tops], want))
    chk(any("찾는 중" in m for m in msgs), "D 상태줄에 '찾는 중 n/전체 파일'", str(msgs[-5:]))
    first_top = tops[0]
    # 같은 질의를 다시 — 끝에서 다시 그리지 않으면 마지막 묶음 뒤 첫 줄 객체가 그대로
    enter("alpha")
    tops2 = [sr.tree.topLevelItem(i) for i in range(sr.tree.topLevelItemCount())]
    last_batch_top0 = tops2[0]
    chk(sum(t.childCount() for t in tops2) == 7, "D 결과 쪽 수가 맞다(1+3+2+1)", str(sum(t.childCount() for t in tops2)))
    QTest.qWait(100)
    chk(sr.tree.topLevelItem(0) is last_batch_top0, "D 끝나도 같으면 다시 그리지 않는다")

    # E 개수순
    sr.sort_combo.setCurrentIndex(sr.sort_combo.findData("count")); QTest.qWait(100)
    enter("alpha"); QTest.qWait(100)
    tops3 = [sr.tree.topLevelItem(i).text(0) for i in range(sr.tree.topLevelItemCount())]
    chk(tops3[:2] == ["a_doc", "b_doc"], "E 개수순 — 끝나면 개수순으로 다시 정렬", str(tops3))
    sr.sort_combo.setCurrentIndex(sr.sort_combo.findData("bookmark")) if sr.sort_combo.findData("bookmark") >= 0 else None

    # F 새 검색은 앞 검색을 멈춘다
    log.clear()
    sb.edit.setText("alpha"); sb._emit_search()
    sb.edit.setText("beta"); sb._emit_search()
    wait(lambda: any(e[0] == "finish" for e in log))
    QTest.qWait(300)
    rows = [sr.tree.topLevelItem(i).child(j).text(0) for i in range(sr.tree.topLevelItemCount())
            for j in range(sr.tree.topLevelItem(i).childCount())]
    chk(rows and all("beta" in r for r in rows) and sum(1 for e in log if e[0] == "finish") == 1,
        "F 새 검색은 앞 검색을 멈춘다 — 목록엔 새 검색 결과만", str(rows[:4]))

    def result_rows():
        rs = [sr.tree.topLevelItem(i).child(j).text(0) for i in range(sr.tree.topLevelItemCount())
              for j in range(sr.tree.topLevelItem(i).childCount())]
        return [r for r in rs if r != "검색결과 없음"]          # 지금 파일에 결과 없음 줄(§5.2)은 결과가 아니다

    # G 261129-13: '-' 낱말뿐(일찍 돌아가는 길)도 앞 검색을 멈춘다 — 옛 묶음·끝이 빈 결과 뒤에 붙지 않는다
    log.clear()
    sb.edit.setText("alpha"); sb._emit_search()
    sb.edit.setText("-alpha"); sb._emit_search()
    QTest.qWait(800)
    chk(not result_rows() and not any(e[0] == "finish" for e in log),
        "G '-' 낱말뿐 검색도 앞 검색을 멈춘다", "%s / %s" % (result_rows()[:3], log))

    # H 261129-13: 범위를 모르는(SearchWorker) 검색 — 늦게 끝난 앞 검색이 새 결과를 덮지 않는다
    _orig_search = PdfIndex.search

    def slow_search(self, q, *a, **k):
        if q == "alpha":
            time.sleep(0.5)
        return _orig_search(self, q, *a, **k)
    PdfIndex.search = slow_search
    _walk = mw._search_walk_order
    mw._search_walk_order = lambda s: None
    sb.edit.setText("alpha"); sb._emit_search()
    sb.edit.setText("beta"); sb._emit_search()
    QTest.qWait(1200)
    rows = result_rows()
    chk(rows and all("beta" in r for r in rows), "H 늦게 끝난 앞 검색(SearchWorker)이 새 결과를 덮지 않는다", str(rows[:4]))
    PdfIndex.search = _orig_search
    mw._search_walk_order = _walk

    # I 261129-13: 앞 검색의 오류가 지금 검색 결과를 버리게 하지 않는다
    _orig_sf = PdfIndex.search_files

    def odd_sf(self, q, *a, **k):
        if q == "alpha":
            time.sleep(0.3)
            raise RuntimeError("앞 검색 오류(시험)")
        time.sleep(0.7)
        yield from _orig_sf(self, q, *a, **k)
    PdfIndex.search_files = odd_sf
    log.clear()
    sb.edit.setText("alpha"); sb._emit_search()
    sb.edit.setText("beta"); sb._emit_search()
    wait(lambda: any(e[0] == "finish" for e in log), 4.0)
    rows = result_rows()
    chk(any(e[0] == "finish" for e in log) and rows and all("beta" in r for r in rows),
        "I 앞 검색의 오류가 지금 검색 결과를 버리지 않는다", "%s / %s" % (rows[:3], log))
    PdfIndex.search_files = _orig_sf

    # J 261129-16(§4.1 '잘못된 정규식', 지휘 결정 '비움'): 틀린 정규식이면 앞 검색 결과를 남기지 않고 목록을 비운다
    log.clear()
    sb.btn_regex.setChecked(True)
    sb.edit.setText("alpha"); sb._emit_search()
    wait(lambda: any(e[0] == "finish" for e in log))
    had = bool(result_rows())
    sb.edit.setText("al(pha"); sb._emit_search()
    QTest.qWait(500)
    chk(had and not result_rows(),
        "J 틀린 정규식이면 결과 목록을 비운다", "%s / 앞 결과 %s" % (result_rows()[:3], had))
    sb.btn_regex.setChecked(False)
    mw.close()
except SystemExit as e:
    print("멈춤 -", e)
except Exception:
    import traceback; traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("FAILED:", len(fails)) if fails else print("ALL PASS")
sys.stdout.flush()
os._exit(1 if fails else 0)
