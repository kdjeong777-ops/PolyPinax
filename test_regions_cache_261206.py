# -*- coding: utf-8 -*-
"""261205-62(문서 인식 SOT §4 '도표 빼기 캐시'·§1 '사본 모으기', 점검 261205-61 H1·L12·L14·J3):

A 색인 중(`cached_only`) 표 인식을 미룬 쪽 — 뒤의 보통 호출에서 표로 잡힌 도표가 표에서 빠지고 `chart_boxes` 가 그 자리를 낸다
  (종전: 미룬 호출이 캐시에 `[]` 를 넣어 앱을 끌 때까지 도표가 [표] 로 남았다)
B 후보 없는 쪽은 도표 캐시에 쌓이지 않는다(상한 없이 쌓이던 갈래)
C 같은 판정은 한 곳 — 쪽 그려진 개체 캐시 함수 하나, 본문 줄 판정 하나, 제목 곁 판정은 공개 이름
D 목차 표·그림 목록 구간 라벨은 텍스트 창 제목 라벨 목록 하나 — 부표·Photo·Chart 목록도 따로 구간(261205-62)
E 목차 목록 종류는 라벨의 대표 이름(표·부표·그림·사진·도표) — `Fig.`·`Figure`·`그림` 이 섞여도 한 구간, `Table`·`표` 도 한 구간
  (261205-69, 결정 261205-66 J5 — 종전 소문자 값이라 `fig`·`figure` 가 갈렸다)
B 는 261205-69(점검 261205-66 L15)에 '넣기 전후 길이 같음'으로 — 종전 '상한 이하' 는 후보 없는 쪽을 넣어도 통과했다.
수정 전 코드로 실패.
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_regions_cache_%d" % os.getpid())

import test_fixtures
from viewer import text_extract2 as tx

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def reset():
    tx._TCACHE.clear()
    tx._CHCACHE.clear()
    try:
        tx._RGCACHE.clear()
    except Exception:
        pass


path = test_fixtures.regions_pdf()
PG = 1                                  # 2쪽 — 표로 잡히는 그래프 + 진짜 표

# 기준: 처음부터 보통 호출
reset()
ref_tables = [tuple(round(v) for v in bb) for bb, _r in tx._tables(path, PG)]
ref_charts = [tuple(round(v) for v in bb) for bb in tx.chart_boxes(path, PG)]
chk(len(ref_charts) >= 1, "기준 — 2쪽 표로 잡히는 그래프가 도표로 빠진다", str(ref_charts))

# ── A 색인 중 미룬 뒤 ──
reset()
first = tx._tables(path, PG, cached_only=True)
chk(first == [], "A 색인 중(cached_only) 호출은 표를 새로 파지 않는다", str(first))
got_tables = [tuple(round(v) for v in bb) for bb, _r in tx._tables(path, PG)]
got_charts = [tuple(round(v) for v in bb) for bb in tx.chart_boxes(path, PG)]
chk(got_tables == ref_tables, "A 미룬 뒤 보통 호출 — 도표가 표에서 빠진다(기준과 같은 표)", "%s != %s" % (got_tables, ref_tables))
chk(got_charts == ref_charts, "A 미룬 뒤 보통 호출 — chart_boxes 가 도표 자리를 낸다", "%s != %s" % (got_charts, ref_charts))
# 텍스트 창 줄 — 도표 자리는 [그림]
import fitz
d = fitz.open(path)
try:
    reset()
    tx._tables(path, PG, cached_only=True)
    rows = tx.page_lines(d, path, PG, tables="omit_all", join_lines=False)
    figs = [tuple(r["rect"]) for r in rows if r.get("kind") == "figure" and r.get("rect")]
    inter = lambda a, b: min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])
    chk(ref_charts and any(inter(f, ref_charts[0]) for f in figs),
        "A 미룬 뒤 텍스트 창 — 도표 자리가 [그림]", str(figs))
finally:
    d.close()

# ── B 후보 없는 쪽은 쌓이지 않는다 ──
reset()
before = len(tx._CHCACHE)
for k in range(5):
    tx._no_chart_tables(path, 1000 + k, [])
chk(len(tx._CHCACHE) == before, "B 후보 없는 쪽은 도표 캐시에 넣지 않는다(넣기 전후 길이 같음)",
    "%d -> %d" % (before, len(tx._CHCACHE)))

# ── C 한 곳 ──
from viewer import page_regions as pr, text_regions as trg
chk(getattr(pr, "page_drawings", None) is not None and trg.page_drawings is pr.page_drawings
    and tx._page_drawings is pr.page_drawings, "C 쪽 그려진 개체 캐시 함수는 page_regions.page_drawings 하나")
chk(getattr(pr, "prose_line", None) is not None, "C 본문 줄 판정 page_regions.prose_line 하나")
if getattr(pr, "prose_line", None) is not None:
    chk(not hasattr(trg, "_is_prose") or trg._is_prose is pr.prose_line, "C 텍스트 창은 그 판정을 쓴다")
    chk(pr.prose_line("The quick brown fox jumps over the lazy dog today"), "C 영문 본문 줄")
    chk(not pr.prose_line("0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8 0.9"), "C 숫자만인 줄은 본문 줄이 아니다")
    chk(pr.prose_line("아스팔트 혼합물은 골재와 아스팔트 바인더를 섞어 만든 포장 재료이다"), "C 한글 본문 줄")
chk(all(hasattr(trg, n) for n in ("caption_line", "caption_near", "CAP_FIG_RE")),
    "C page_regions 가 쓰는 제목 판정은 text_regions 공개 이름")
src = open(pr.__file__, encoding="utf-8").read()
chk("_tr._caption" not in src and "_tr._CAP_FIG" not in src, "C page_regions 는 text_regions 내부 이름을 쓰지 않는다")

# ── D 목차 목록 라벨은 텍스트 창 제목 라벨 하나(J5) ──
from viewer import toc_parse as tp
rows = [{"title": t} for t in ("1. 서론", "2. 본론", "표 1 재료", "표 2 시험", "부표 1 배합", "부표 2 결과",
                                 "Photo 1 Site", "Photo 2 Core", "Chart 1 Trend")]
segs = tp._page_segments(rows)
chk(segs == [[0, 1], [2, 3], [4, 5], [6, 7], [8]], "D 부표·Photo·Chart 목록도 따로 구간(라벨 사본 없음)", str(segs))
tsrc = open(tp.__file__, encoding="utf-8").read()
chk("표|그림|사진|도표" not in tsrc, "D toc_parse 에 라벨 사본이 없다")

# ── E 목록 종류는 대표 이름(J5, 261205-69) ──
rows = [{"title": t} for t in ("1. 서론", "Fig. 1 Map", "Figure 2 Plan", "그림 3 단면", "FIG 4 Detail",
                                 "Table 1 Mix", "표 2 시험", "TABLE 3 Result", "사진 1 현장", "Photo 2 Core")]
segs = tp._page_segments(rows)
chk(segs == [[0], [1, 2, 3, 4], [5, 6, 7], [8, 9]], "E Fig.·Figure·그림·FIG 한 구간, Table·표·TABLE 한 구간, 사진·Photo 한 구간",
    str(segs))
chk([tp._list_kind(w) for w in ("Fig.", "Figure", "부표", "Table", "Chart", "사진")] == ["그림", "그림", "부표", "표", "도표", "사진"]
    if hasattr(tp, "_list_kind") else False, "E 대표 이름 표·부표·그림·사진·도표")

print()
if fails:
    print("=== FAILURE (%d) ===" % len(fails))
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("=== ALL PASS ===")
sys.stdout.flush(); os._exit(0)
