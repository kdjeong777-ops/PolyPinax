# -*- coding: utf-8 -*-
"""261203-2: 변환의 다단 — 문서의 단 기능으로, 왼쪽 단 다음 오른쪽 단 · 배경은 배경 기능으로 (형식 변환 SOT §1.5·§1.6, §4.1 고침 10).

사용자 원문(2026-12-03): "다단일 경우 왼쪽단 부터 읽고, 그후 오른쪽 단을 읽어. 한줄에 왼쪽, 오른쪽을 나눠서 쓰지말아야 해. … 변환시에는
다단일 경우 반드시 다단 기능 (한글/워드 단-2 등)을 적용해 … 변환시는 머리말, 꼬리말, 배경 등의 기능으로 구현해".
단 판정은 텍스트 창 SOT 소유(261203-1) — 이 검사는 `PageSource.columns` 를 픽스처의 구역(`test_fixtures.COLS_REGIONS`)으로 바꿔
**쓰는 쪽**만 본다. 픽스처 `test_fixtures.columns_pdf()`(3쪽: 전폭 제목 → 2단 본문·가운데 세로선 → 전폭 꼬리 글, 머리말·쪽 번호, 쪽마다 같은 로고).
  A  Word 원본 모양·줄잇기(실제 `convert.run`, pdf2docx 자식) — 다단 구역 `w:cols w:num="2"`·단 구분선 `w:sep`, 왼쪽 단 글 → 오른쪽 단 글,
     한 문단에 두 단 줄이 섞이지 않음, 제목은 앞·꼬리 글은 뒤
  B  HWPX 원본 모양·줄잇기 — 단 정의 `colCount="2"`(단마다 너비, 몫의 합 = 32768)·단 구분선·단 나누기·1단 되돌림, 섞이지 않음, 차례
  C  배경 — 되풀이 로고가 HWPX 바탕쪽(글 뒤)·Word 머리글 '글 뒤로'(쪽 기준 원본 자리), 본문 그림으로는 없음
  D  머리말 글은 본문 문단에 없다(머리말·꼬리말 기능 — §1.1)
  E  구역이 없으면(1단 판정) 종전과 같다 — HWPX 에 2단 정의가 없다
  F  스캔 쪽(`scanned_pdf`)은 변환 중 OCR 글이 본문 문단으로 — 낱말 conf 는 0~1 인데 문턱이 60 이라 늘 그림 쪽이 되었다
  G  Word — 맨 위 구역에 줄 없이 도형만 있어도 그 쪽 글이 빠지지 않는다(빈 Section → paragraphs[-2] 예외로 쪽 통째 빠짐, 스캔 문제지)
**수정 전 코드로 A~C·F·G 실패.**
"""
import os, re, shutil, sys, tempfile, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import test_fixtures
from viewer import convert
from viewer.convert import source

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


REGIONS = test_fixtures.COLS_REGIONS
_orig_columns = getattr(source.PageSource, "columns", None)


def use_regions(on: bool) -> None:
    source.PageSource.columns = (lambda self, pg: [dict(g) for g in REGIONS]) if on else (lambda self, pg: [])


L_RE, R_RE = re.compile(r"\bL1\d\d\b"), re.compile(r"\bR1\d\d\b")


def _order_ok(texts, tag):
    """1쪽 낱말 차례 — 제목 < 왼쪽 단 전부 < 오른쪽 단 전부 < 꼬리 글, 한 문단에 두 단이 없다."""
    joined = "\n".join(texts)
    pos = lambda s: joined.find(s)          # noqa: E731
    lefts = [pos("L1%02d" % k) for k in range(12)]
    rights = [pos("R1%02d" % k) for k in range(12)]
    chk(min(lefts + rights) >= 0, f"{tag} 두 단 글이 모두 있다", f"{lefts} {rights}")
    chk(max(lefts) < min(rights), f"{tag} 왼쪽 단 글이 모두 오른쪽 단 글보다 먼저", f"L {lefts} R {rights}")
    chk(0 <= pos("Alpha chapter opening") < min(lefts), f"{tag} 전폭 제목은 단 앞")
    chk(pos("WIDE1") > max(rights), f"{tag} 전폭 꼬리 글은 단 뒤")
    mixed = [t for t in texts if L_RE.search(t) and R_RE.search(t)]
    chk(not mixed, f"{tag} 한 문단에 두 단 줄이 섞이지 않는다", str(mixed[:2]))


def docx_parts(path):
    z = zipfile.ZipFile(path)
    doc = z.read("word/document.xml").decode("utf-8")
    heads = {n: z.read(n).decode("utf-8") for n in z.namelist() if re.match(r"word/header\d*\.xml$", n)}
    return doc, heads


def docx_paras(xml):
    return ["".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)]


def hwpx_parts(path):
    z = zipfile.ZipFile(path)
    secs = [z.read(n).decode("utf-8") for n in sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))]
    masters = [z.read(n).decode("utf-8") for n in z.namelist() if "masterpage" in n.lower() and n.endswith(".xml")]
    return secs, masters


def hwpx_body(xml):
    """머리말·꼬리말·바탕쪽 조각을 뺀 본문."""
    return re.sub(r"<hp:(header|footer)\b.*?</hp:\1>", "", xml, flags=re.S)


def hwpx_paras(xml):
    body = hwpx_body(xml)
    return ["".join(re.findall(r"<hp:t>([^<]*)</hp:t>", p)) for p in re.split(r"<hp:p\b", body)]


def main():
    pdf = test_fixtures.columns_pdf()
    tmp = tempfile.mkdtemp(prefix="cols261203_")
    try:
        src = os.path.join(tmp, "cols.pdf")
        shutil.copy(pdf, src)
        use_regions(True)
        # ── A. Word ───────────────────────────────────────────────
        for key in ("docx_shape", "docx_edit"):
            try:
                dst = convert.run(src, key)
            except Exception as e:                 # noqa: BLE001
                chk(False, f"A {key} 변환", repr(e))
                continue
            doc, heads = docx_parts(dst)
            cols = re.findall(r"<w:cols\b[^>]*>", doc)
            chk(any('w:num="2"' in c for c in cols), f"A {key} 다단 구역에 Word 단 2(w:cols w:num=2)", str(cols[:4]))
            chk(any('w:sep="1"' in c for c in cols), f"A {key} 단 구분선(w:sep)", str(cols[:4]))
            chk(len(re.findall(r'<w:type w:val="nextColumn"/>', doc)) >= 1, f"A {key} 단 나눔 구역")
            _order_ok(docx_paras(doc), f"A {key}")
            # C(Word). 배경
            behind = [n for n, x in heads.items() if 'behindDoc="1"' in x]
            chk(behind, f"C {key} 되풀이 로고가 머리글에 '글 뒤로'", str(list(heads)))
            if behind:
                x = heads[behind[0]]
                off = [int(v) for v in re.findall(r"<wp:posOffset>(-?\d+)</wp:posOffset>", x)[:2]]
                want = [int(round(test_fixtures.COLS_LOGO[0] * 12700)), int(round(test_fixtures.COLS_LOGO[1] * 12700))]
                chk(off and all(abs(a - b) <= 12700 for a, b in zip(off, want)), f"C {key} 배경 자리 = 원본(쪽 기준)", f"{off} {want}")
                chk('relativeFrom="page"' in x, f"C {key} 배경 위치 기준 = 쪽")
            chk("<pic:pic" not in doc, f"C {key} 본문에 로고 그림이 없다")
            # D(Word). 머리말은 본문에 없다
            chk("COLS HEADER TEXT" not in "".join(docx_paras(doc)), f"D {key} 머리말 글은 본문 문단에 없다")
            os.remove(dst)
        # ── B. HWPX ───────────────────────────────────────────────
        for key in ("hwpx_shape", "hwpx_edit"):
            try:
                dst = convert.run(src, key)
            except Exception as e:                 # noqa: BLE001
                chk(False, f"B {key} 변환", repr(e))
                continue
            secs, masters = hwpx_parts(dst)
            s0 = secs[0] if secs else ""
            defs = re.findall(r"<hp:colPr\b[^>]*>", s0)
            chk(any('colCount="2"' in d for d in defs), f"B {key} 단 정의 colCount=2", str(defs))
            # 첫 2단 정의의 단 너비 — 줄잇기는 쪽을 이어 흘러 한 구역에 쪽마다 단 정의가 있다(§1.11, 261211-45)
            d2 = re.search(r'<hp:colPr\b[^>]*colCount="2".*?</hp:colPr>', s0, re.S)
            sz = [(int(a), int(b)) for a, b in re.findall(r'<hp:colSz width="(\d+)" gap="(\d+)"', d2.group(0) if d2 else "")]
            chk(len(sz) == 2 and sum(a + b for a, b in sz) == 32768, f"B {key} 단마다 너비(몫의 합 32768)", str(sz))
            if len(sz) == 2:
                ratio = sz[0][0] / float(sum(a + b for a, b in sz))
                chk(0.35 < ratio < 0.5, f"B {key} 왼쪽 단 너비 ≈ 원본", f"{ratio:.3f}")
            chk("colLine" in s0, f"B {key} 단 구분선(colLine)")
            chk('columnBreak="1"' in s0, f"B {key} 단 나누기(columnBreak)")
            i2 = next((k for k, d in enumerate(defs) if 'colCount="2"' in d), -1)
            chk(i2 >= 0 and any('colCount="1"' in d for d in defs[i2 + 1:]), f"B {key} 다단 뒤 1단으로 되돌림(꼬리 글)", str(defs))
            _order_ok(hwpx_paras(s0), f"B {key}")
            # C(HWPX). 배경 = 바탕쪽
            chk(masters and any("<hp:pic" in m and "BEHIND_TEXT" in m for m in masters), f"C {key} 되풀이 로고가 바탕쪽 그림(글 뒤)")
            chk(all('<hp:masterPage idRef="' in s for s in secs), f"C {key} 모든 구역이 바탕쪽을 쓴다", str(len(secs)))
            chk(all("<hp:pic" not in hwpx_body(s) for s in secs), f"C {key} 본문에 로고 그림이 없다")
            # D(HWPX).
            chk("COLS HEADER TEXT" not in "".join(hwpx_paras(s0)), f"D {key} 머리말 글은 본문 문단에 없다")
            os.remove(dst)
        # ── E. 구역 없음(1단 판정) — 종전과 같다 ────────────────────────
        use_regions(False)
        dst = convert.run(src, "hwpx_shape")
        secs, _m = hwpx_parts(dst)
        chk(secs and not re.search(r'colCount="2"', secs[0]), "E 구역이 없으면 HWPX 에 2단 정의가 없다(종전)")
        os.remove(dst)
        # ── F·G. 스캔 쪽(변환 중 OCR) ─────────────────────────────────
        scan = os.path.join(tmp, "scan.pdf")
        shutil.copy(test_fixtures.scanned_pdf(), scan)
        # F. 낱말 conf 는 0~1 — 문턱을 60 으로 두어 일반 스캔 쪽 OCR 이 늘 버려지고 그림 쪽이 되었다
        dst = convert.run(scan, "hwpx_shape", [0])
        secs, _m = hwpx_parts(dst)
        chk("body line" in "".join(hwpx_paras("".join(secs))), "F 스캔 쪽은 변환 중 OCR 글이 본문 문단으로(믿을 낱말 문턱 0~1 척도)")
        os.remove(dst)
        # G. Word — 맨 위 구역에 줄 없이 그림(스캔 조각)만 있어도 그 쪽 글이 빠지지 않는다(빈 Section → paragraphs[-2] 예외로 쪽 통째 빠짐)
        import fitz
        scan2 = os.path.join(tmp, "scan2.pdf")
        d = fitz.open(scan)
        d[0].draw_rect(fitz.Rect(40, 20, 600, 60), color=None, fill=(0.85, 0.85, 0.85))   # 맨 위 구역 = 도형만
        d.save(scan2)
        d.close()
        source.PageSource.columns = lambda self, pg: [{"y0": 160.0, "y1": 600.0, "cols": [[60.0, 300.0], [330.0, 600.0]]}]
        dst = convert.run(scan2, "docx_shape", [0])
        doc, _h = docx_parts(dst)
        txt = "\n".join(docx_paras(doc))
        chk(all(f"body line {k}" in txt for k in range(6)), "G Word 스캔 쪽 — 다단 구역이 있어도 쪽 글이 빠지지 않는다", txt[:120])
        os.remove(dst)
    finally:
        if _orig_columns is not None:
            source.PageSource.columns = _orig_columns
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("\n" + ("ALL PASS" if not fails else f"FAIL {len(fails)}: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)
