"""261204-17 — 제목 붙은 표·그림 자리·'표·그림 생략'(텍스트 창 SOT §3.3.1·§3.3.2).

표본 PDF 는 검사가 만든다(업무 PDF 를 쓰지 않는다 — CLAUDE.md §3).
 1쪽  'TABLE 11' 제목 + 바깥 테두리 + 머리줄 아래 가로줄, 세로줄 없음(사용자 보고 꼴)
 2쪽  'Table 3' 제목 + 가로줄 셋만(booktabs)
 3쪽  같은 꼴인데 제목 없음 → 표 아님
 4쪽  상자·화살표 흐름도 + 아래 'Figure 6. …' 제목(사용자 보고 꼴) · 본문 문단
 5쪽  제목 없는 글 상자 무리(해설 상자) → 그림 아님
 6쪽  이미지 + '그림 2.1 …' 제목 · 본문 위로 흐르는 바탕 이미지(워터마크) → 그림 아님

A 1쪽 '표 생략'(omit_all): 표 안 줄이 빠지고 `[표 n열 × m행]` 한 줄, 제목 줄은 남음 · lines: 표 안 줄이 kind=table
B 2쪽 가로줄만 + 제목 → 표 · C 3쪽 제목 없음 → 표 아님(본문 그대로)
D 4쪽 omit_all: 상자 글이 빠지고 `[그림]` 한 줄이 그 자리, 'Figure 6.' 제목·본문 문단은 남음 · lines: 상자 글 그대로
E 5쪽 omit_all: 글 상자 글이 그대로(그림 아님)
F 6쪽 omit_all: 이미지 안 라벨이 빠지고 `[그림]`, 워터마크 위 본문은 그대로
G 형식 변환 길(`tables="omit"`)은 종전과 같다 — 제목 붙은 1열 표·그림 글을 빼지 않는다
H 텍스트 창 체크 이름 '표·그림 생략', 켜져 있으면 일꾼에 tables="omit_all"(실제 MainWindow 길)
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz  # noqa: E402

fails = []
_KEEP = []


def check(name, ok, extra=""):
    print(("통과 " if ok else "실패 ") + name + (("  — " + str(extra)) if (extra and not ok) else ""))
    if not ok:
        fails.append(name)


BODY = ("The binder test results are summarized in the following pages and the values are compared with the "
        "specification limits for each aging condition used in this study.")


def make_pdf(path):
    d = fitz.open()
    font = "helv"

    def text(pg, x, y, s, size=9):
        pg.insert_text((x, y), s, fontsize=size, fontname=font)

    # 1쪽 — TABLE 11: 바깥 테두리 + 머리줄 아래 가로줄, 세로줄 없음
    p = d.new_page(width=612, height=792)
    text(p, 72, 60, BODY[:90])
    text(p, 140, 100, "TABLE 11  Superpave binder properties for WesTrack materials", 10)
    p.draw_rect(fitz.Rect(120, 110, 490, 230), color=(0, 0, 0), width=0.8)
    p.draw_line((120, 128), (490, 128), color=(0, 0, 0), width=0.6)
    heads = ["Aging", "Test Method", "Temperature", "Parameter", "Value"]
    xs = [128, 196, 278, 360, 440]
    for x, h in zip(xs, heads):
        text(p, x, 122, h)
    data = [["Original", "Flash Point", "n/a", "n/a", "276 C"],
            ["", "Viscosity", "135 C", "n/a", "0.31 Pa s"],
            ["RTFO", "Mass Loss", "n/a", "n/a", "0.25%"],
            ["", "DSR", "25 C", "G sin d", "4270 kPa"],
            ["PAV", "BBR", "-12 C", "m-value", "0.315"]]
    for i, row in enumerate(data):
        for x, c in zip(xs, row):
            if c:
                text(p, x, 146 + i * 18, c)
    text(p, 72, 270, BODY[90:])

    # 2쪽 — Table 3: 가로줄 셋(booktabs), 세로줄·테두리 없음
    p = d.new_page(width=612, height=792)
    text(p, 140, 100, "Table 3  Coarse aggregate properties", 10)
    for y in (110, 128, 210):
        p.draw_line((120, y), (490, y), color=(0, 0, 0), width=0.8)
    for x, h in zip((128, 300, 420), ("Parameter", "Gravel A", "Gravel B")):
        text(p, x, 122, h)
    for i, row in enumerate([("Bulk Sp. Gr.", "2.539", "2.553"), ("Absorption", "2.4", "1.8"),
                             ("Angularity", "61.2", "100.0"), ("LA Abrasion", "27", "18")]):
        for x, c in zip((128, 300, 420), row):
            text(p, x, 146 + i * 18, c)

    # 3쪽 — 2쪽과 같은 꼴, 제목 없음
    p = d.new_page(width=612, height=792)
    text(p, 140, 100, "Results of the second test series are listed below.", 10)
    for y in (130, 148, 230):
        p.draw_line((120, y), (490, y), color=(0, 0, 0), width=0.8)
    for x, h in zip((128, 300, 420), ("Parameter", "Gravel A", "Gravel B")):
        text(p, x, 142, h)
    for i, row in enumerate([("Bulk Sp. Gr.", "2.539", "2.553"), ("Absorption", "2.4", "1.8")]):
        for x, c in zip((128, 300, 420), row):
            text(p, x, 166 + i * 18, c)

    # 4쪽 — 흐름도 + Figure 6 제목 + 본문
    p = d.new_page(width=612, height=792)
    text(p, 72, 60, BODY[:90])
    boxes = [(260, 80, 352, 98, "Materials Testing"),
             (90, 130, 190, 148, "Coarse Aggregates"), (260, 130, 352, 148, "Fine Aggregates"),
             (420, 130, 520, 148, "Asphalt Binder"),
             (90, 180, 190, 198, "Gradation (T27)"), (260, 180, 352, 198, "Gradation (T27)"),
             (420, 180, 520, 210, "DSR (TP5)"), (90, 230, 190, 248, "LA Abrasion")]
    for x0, y0, x1, y1, s in boxes:
        p.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0, 0, 0), width=0.7)
        text(p, x0 + 4, y0 + 13, s, 8)
    for (ax, ay, bx, by) in [(306, 98, 306, 130), (140, 114, 470, 114), (140, 114, 140, 130), (470, 114, 470, 130),
                             (140, 148, 140, 180), (306, 148, 306, 180), (470, 148, 470, 180), (140, 198, 140, 230)]:
        p.draw_line((ax, ay), (bx, by), color=(0, 0, 0), width=0.7)
    text(p, 72, 280, "Figure 6.  Materials characterization testing.", 9)
    text(p, 72, 320, BODY[:95])
    text(p, 72, 334, BODY[95:])

    # 5쪽 — 제목 없는 글 상자(해설) 무리: 글이 빽빽
    p = d.new_page(width=612, height=792)
    p.draw_rect(fitz.Rect(70, 80, 540, 300), color=(0, 0, 0), width=0.7)
    p.draw_rect(fitz.Rect(80, 90, 160, 106), color=(0, 0, 0), width=0.7)
    text(p, 86, 102, "Commentary", 8)
    for k in range(3):
        p.draw_line((80, 120 + k * 60), (530, 120 + k * 60), color=(0.5, 0.5, 0.5), width=0.5)
    for i in range(10):
        text(p, 86, 135 + i * 16, ("Note %d: " % i) + "the mixture shall be compacted at the temperature given "
                                                       "by the binder supplier and checked daily.")

    # 6쪽 — 이미지 + 그림 제목 / 바탕 이미지 위로 본문
    p = d.new_page(width=612, height=792)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 30), False)
    pix.clear_with(200)
    img = pix.tobytes("png")
    p.insert_image(fitz.Rect(150, 80, 400, 230), stream=img)
    text(p, 200, 150, "Plant", 9)
    text(p, 300, 190, "Hot bin", 9)
    p.insert_text((150, 250), "Figure 2.1  Asphalt plant layout", fontsize=9, fontname=font)
    p.insert_image(fitz.Rect(150, 400, 460, 640), stream=img)          # 바탕(워터마크)
    for i in range(8):
        text(p, 72, 420 + i * 24, BODY[:100])
    d.save(path)
    d.close()


def rows_of(tx, doc, path, k, mode):
    return tx.page_lines(doc, path, k, tables=mode, join_lines=False)


def texts(rows):
    return [str(r.get("text", "")) for r in rows]


def main():
    from viewer import text_extract2 as tx
    tmp = tempfile.mkdtemp(prefix="tf261204_")
    path = os.path.join(tmp, "tf.pdf")
    make_pdf(path)
    doc = fitz.open(path)

    # A
    om = rows_of(tx, doc, path, 0, "omit_all")
    t = texts(om)
    check("A 1쪽 omit_all — 표 안 줄이 빠짐", not any("Flash Point" in s or "4270" in s for s in t), t)
    ph = [s for s in t if s.startswith("[표") or s.startswith("[Table")]
    check("A 1쪽 omit_all — 표 자리 한 줄", len(ph) == 1, t)
    check("A 1쪽 — 표 제목 줄은 남음", any("TABLE 11" in s for s in t), t)
    check("A 1쪽 — 표 밖 본문은 남음", any("specification" in s or "binder test" in s for s in t), t)
    ln = rows_of(tx, doc, path, 0, "lines")
    tab = [r for r in ln if "4270" in str(r.get("text", ""))]
    check("A 1쪽 lines — 표 안 줄이 kind=table", bool(tab) and all(r.get("kind") == "table" for r in tab), ln)

    # B · C
    t2 = texts(rows_of(tx, doc, path, 1, "omit_all"))
    check("B 2쪽 가로줄만 + 제목 — 표(안 줄 빠지고 자리 한 줄)",
          not any("Absorption" in s for s in t2) and sum(1 for s in t2 if s.startswith("[표")) == 1, t2)
    t3 = texts(rows_of(tx, doc, path, 2, "omit_all"))
    check("C 3쪽 제목 없음 — 표 아님(본문 그대로)", any("Absorption" in s for s in t3) and not any(s.startswith("[표") for s in t3), t3)

    # D
    om4 = rows_of(tx, doc, path, 3, "omit_all")
    t4 = texts(om4)
    check("D 4쪽 omit_all — 흐름도 상자 글이 빠짐", not any("Coarse Aggregates" in s or "Materials Testing" in s for s in t4), t4)
    check("D 4쪽 omit_all — [그림] 한 줄", t4.count("[그림]") == 1, t4)
    check("D 4쪽 — 그림 제목 줄·본문은 남음",
          any(s.startswith("Figure 6.") for s in t4) and any("specification" in s or "binder test" in s for s in t4), t4)
    i_fig = t4.index("[그림]") if "[그림]" in t4 else -1
    i_cap = next((i for i, s in enumerate(t4) if s.startswith("Figure 6.")), -1)
    check("D 4쪽 — [그림] 은 그림 자리(제목 줄 앞)", 0 <= i_fig < i_cap, t4)
    t4l = texts(rows_of(tx, doc, path, 3, "lines"))
    check("D 4쪽 lines — 상자 글 그대로", any("Coarse Aggregates" in s for s in t4l) and "[그림]" not in t4l, t4l)

    # E
    t5 = texts(rows_of(tx, doc, path, 4, "omit_all"))
    check("E 5쪽 제목 없는 글 상자 — 그림 아님", "[그림]" not in t5 and sum(1 for s in t5 if s.startswith("Note")) >= 10, t5)

    # F
    t6 = texts(rows_of(tx, doc, path, 5, "omit_all"))
    check("F 6쪽 — 이미지 라벨 빠지고 [그림]", not any(s.strip() in ("Plant", "Hot bin") for s in t6) and "[그림]" in t6, t6)
    check("F 6쪽 — 그림 제목·워터마크 위 본문은 남음",
          any(s.startswith("Figure 2.1") for s in t6) and sum(1 for s in t6 if "binder test" in s) >= 8 and t6.count("[그림]") == 1, t6)

    # G
    g1 = texts(rows_of(tx, doc, path, 0, "omit"))
    g4 = texts(rows_of(tx, doc, path, 3, "omit"))
    check("G 변환 길(omit) — 제목 붙은 1열 표·그림 글을 빼지 않음",
          any("4270" in s for s in g1) and any("Coarse Aggregates" in s for s in g4) and "[그림]" not in g4, (g1, g4))
    doc.close()

    # H — 실제 MainWindow·텍스트 창·체크 누름
    import json
    import time
    from pathlib import Path
    from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
    QStandardPaths.setTestModeEnabled(True)
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtTest import QTest
    app = QApplication.instance() or QApplication(sys.argv[:1])
    QCoreApplication.setApplicationName("polypdf_text_tf_%d" % os.getpid())
    import test_fixtures as fx
    import modal_guard
    modal_guard.install(label=lambda: "표·그림 생략", echo=False)
    root = Path(tmp)
    (root / "bookmarks.json").write_text(json.dumps({"version": 1, "bookmarks": [
        {"title": "TF", "file": "tf.pdf", "children": []}]}), encoding="utf-8")
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
    _KEEP.extend([app, mw])          # 함수가 끝날 때 Qt 개체가 먼저 지워지지 않게 — os._exit 까지 붙잡는다
    fx.autotag_off(mw)

    def pump(ms=0):
        t0 = time.perf_counter()
        while True:
            app.processEvents()
            if (time.perf_counter() - t0) * 1000 >= ms:
                break
            time.sleep(0.005)

    def wait_rows(pred, timeout=15.0):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < timeout:
            app.processEvents()
            if tp._page == 3 and tp._rows and pred([str(r.get("text", "")) for r in tp._rows]):
                return True
            time.sleep(0.01)
        return False

    mw.open_folder(root); pump(200)
    A = next(f for f in mw.bookmark_tree.ordered_pdf_files() if Path(f).name == "tf.pdf")
    mw._on_bookmark_activated(A, 3); fx.wait_main_open(mw)
    tp = mw.text_panel
    mw.act_toggle_search.setChecked(False); mw._sync_right_layout(); pump(80)
    mw._vm_text(); pump(200)
    check("H 체크 이름 '표·그림 생략'·켜짐", tp.cb_omit.text().replace("&", "") == "표·그림 생략" and tp.cb_omit.isChecked(),
          tp.cb_omit.text())
    check("H 켜짐 — 텍스트 창에 [그림], 상자 글 없음",
          wait_rows(lambda t: "[그림]" in t and not any("Coarse Aggregates" in s for s in t)),
          [r.get("text") for r in (tp._rows or [])])
    QTest.mouseClick(tp.cb_omit, Qt.MouseButton.LeftButton, pos=tp.cb_omit.rect().center() - tp.cb_omit.rect().topLeft()
                     if False else tp.cb_omit.rect().center())
    pump(50)
    check("H 체크를 누르면 꺼짐", not tp.cb_omit.isChecked())
    check("H 꺼짐 — 상자 글이 돌아오고 [그림] 없음",
          wait_rows(lambda t: "[그림]" not in t and any("Coarse Aggregates" in s for s in t)),
          [r.get("text") for r in (tp._rows or [])])
    mw.close(); pump(100)

    print("실패 %d" % len(fails) if fails else "ALL PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    os._exit(rc)          # Qt 정리 차례에 기대지 않는다(다른 MainWindow 검사와 같게)
