"""261205-52 — 텍스트 창·형식 변환·문서 번역 세 길이 같은 머리말·꼬리말·표·그림 판정을 내는지(문서 인식 SOT §7).

표본은 `test_fixtures.regions_pdf()`(업무 PDF 를 쓰지 않는다 — CLAUDE.md §3), 세 쪽 모두 되풀이 머리말·꼬리말.
 1쪽  제목 없는 막대 그래프(축 눈금) · 바탕 칠한 해설 상자(공식 풀이 짧은 줄 셋, 제목 없음)
 2쪽  막대 위 값 글이 격자 칸에 든 그래프('Figure 5.') · 진짜 표('Table 1.' 3×3)
 3쪽  글 든 상자 다섯 흐름도('Figure 6.')
 4쪽  이름표 붙은 선 그림, 제목은 '< … >' 꼴(그림 제목으로 못 읽음)·축 눈금 없음

A 머리말·꼬리말 — 세 길 모두 본문 줄에 없고, 빠진 줄(edges)은 같다
B 그림 사각형 — 텍스트 창 [그림] 줄 · 변환 flat_regions · 번역 page_pictures(그린 그림) 가 쪽마다 같다
C 표 사각형 — 텍스트 창 [표] 줄 · 변환/번역 표(ps.tables) 가 쪽마다 같다
D 1쪽 제목 없는 그래프는 그림(축 눈금), 해설 상자는 그림이 아니고 글이 본문에 남는다
E 2쪽 값 든 그래프는 표가 아니라 그림, 진짜 표는 표 · F 3쪽 흐름도는 그림
H 4쪽 선 그림은 제목을 못 읽어도 틀 밖 그림 획으로 그림(SOT §5.2 ③)
G 번역 길(collect_page_rows, omit_tables)의 줄이 텍스트 창 '표·그림 생략' 줄과 같다
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz  # noqa: E402

import test_fixtures as F  # noqa: E402

fails = []


def check(name, ok, extra=""):
    print(("통과 " if ok else "실패 ") + name + (("  — " + str(extra)) if (extra and not ok) else ""))
    if not ok:
        fails.append(name)


def rnd(r):
    return tuple(int(round(float(v))) for v in r)


def same(a, b, tol=3):
    a, b = sorted(a), sorted(b)
    return len(a) == len(b) and all(all(abs(x - y) <= tol for x, y in zip(p, q)) for p, q in zip(a, b))


def main():
    from viewer import text_extract2 as tx
    from viewer import text_word as tw
    from viewer.convert import layout as L
    from viewer.convert.source import PageSource

    path = F.regions_pdf()
    doc = fitz.open(path)
    n = doc.page_count
    tp = {}          # 쪽 → (줄, 머리말·꼬리말)
    for k in range(n):
        edges = []
        rows = tx.page_lines(doc, path, k, tables="omit_all", join_lines=False, edges_out=edges)
        tp[k] = (rows, [e.get("text") for e in edges])
    got = tw.collect_page_rows(path, doc, list(range(n)), omit_tables=True)
    tr_rows = {int(k): rows for k, rows in (got or [])}
    with PageSource(path) as ps:
        cv = {}
        for k in range(n):
            cv[k] = {"figs": [rnd(f) for f, t in L.flat_regions(ps, k) if t == "figure"],
                     "pics": [rnd(d["rect"]) for d in L.page_pictures(ps, k) if d.get("drawn")],
                     "tables": [rnd(t) for t, _rows in ps.tables(k)],
                     "edges": [e.get("text") for e in L.page_edges(ps, k)],
                     "body": [str(r.get("text", "")) for r in ps.lines(k, tables="omit", join=False)]}

    for k in range(n):
        rows, edges = tp[k]
        text = [str(r.get("text", "")) for r in rows]
        figs = [rnd(r["rect"]) for r in rows if r.get("kind") == "figure" and r.get("rect")]
        tabs = [rnd(r["rect"]) for r in rows if r.get("kind") == "table" and r.get("rect")]
        tag = "%d쪽" % (k + 1)
        check("A %s 머리말·꼬리말 — 텍스트 창·변환 빠진 줄이 같다" % tag,
              F.REGIONS_HEADER in edges and edges == cv[k]["edges"], (edges, cv[k]["edges"]))
        check("A %s 머리말 — 세 길 본문에 없음" % tag,
              not any(F.REGIONS_HEADER in s for s in text + cv[k]["body"]
                      + [str(r.get("text", "")) for r in tr_rows.get(k, [])]))
        check("B %s 그림 — 텍스트 창 = 변환 = 번역" % tag,
              same(figs, cv[k]["figs"]) and same(figs, cv[k]["pics"]), (figs, cv[k]["figs"], cv[k]["pics"]))
        check("C %s 표 — 텍스트 창 = 변환·번역" % tag, same(tabs, cv[k]["tables"]), (tabs, cv[k]["tables"]))
        check("G %s 번역 줄 = 텍스트 창 '표·그림 생략' 줄" % tag,
              [str(r.get("text", "")) for r in tr_rows.get(k, [])] == text)

    rows0 = tp[0][0]
    t0 = [str(r.get("text", "")) for r in rows0]
    figs0 = [rnd(r["rect"]) for r in rows0 if r.get("kind") == "figure"]
    check("D 1쪽 제목 없는 그래프 — 그림 하나(축 눈금)", len(figs0) == 1 and figs0[0][1] < 400, figs0)
    check("D 1쪽 해설 상자 — 그림 아님(변환도)", not any(f[1] >= 400 for f in cv[0]["figs"]), cv[0]["figs"])
    check("D 1쪽 해설 상자 글 — 본문에 남음", all(any(w in s for s in t0) for w in F.REGIONS_BOX_WORDS), t0)
    rows1 = tp[1][0]
    f1 = [rnd(r["rect"]) for r in rows1 if r.get("kind") == "figure"]
    t1 = [rnd(r["rect"]) for r in rows1 if r.get("kind") == "table"]
    check("E 2쪽 값 든 그래프 — 그림, 표 아님", len(f1) == 1 and not any(t[1] < 400 for t in t1), (f1, t1))
    check("E 2쪽 진짜 표 — 표(세 길)", len(t1) == 1 and t1[0][1] >= 430 and len(cv[1]["tables"]) == 1, (t1, cv[1]["tables"]))
    f2 = [rnd(r["rect"]) for r in tp[2][0] if r.get("kind") == "figure"]
    check("F 3쪽 흐름도 — 그림(세 길)", len(f2) == 1 and len(cv[2]["figs"]) == 1, (f2, cv[2]["figs"]))
    f3 = [rnd(r["rect"]) for r in tp[3][0] if r.get("kind") == "figure"]
    t3 = [str(r.get("text", "")) for r in tp[3][0]]
    check("H 4쪽 '< … >' 제목 선 그림 — 그림(세 길), 이름표는 본문에 없음",
          len(f3) == 1 and len(cv[3]["figs"]) == 1 and not any(s.strip() in ("initial loading", "unloading", "reloading") for s in t3), (f3, cv[3]["figs"]))
    doc.close()


if __name__ == "__main__":
    main()
    print("실패 %d" % len(fails) if fails else "모두 통과")
    sys.exit(1 if fails else 0)
