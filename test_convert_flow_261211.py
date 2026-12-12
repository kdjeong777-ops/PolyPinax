# -*- coding: utf-8 -*-
"""261211-45: 줄잇기는 쪽을 이어 흐르고(새 장에서만 새 쪽), 표·그림은 자리차지·어울림, 장마다 홀·짝 머리말 (형식 변환 SOT §1.11).

사용자 지시(2026-12-11): "변환시 표나 그림은 자리차지 또는 어울림을 적용 … 전체 폭에 해당되면 자리차지, 폭의 일부에만 있을 경우 어울림 …
줄잇기 시 페이지를 넘어가 … 머리말 등에 장 제목 등이 포함되어 있는 경우(짝수쪽, 홀수쪽 등에 일정한 글자가 있음) 머리말(짝수쪽, 홀수쪽) 등으로 처리".
사용자 결정: 줄잇기는 원본 쪽 나눔 없이 흐르고 새 장은 쪽 나누기, 쪽이 나뉘어 끊긴 문장은 잇는다 · 두 모양 모두 · 전체 폭 = 본문 폭의 60 % · 새 장 = 맨 윗 단계 제목.

검사가 만든 8쪽 한글 PDF(장 둘 — 책갈피 1단계, 홀수쪽 머리말 = 장 제목·짝수쪽 = 문서 이름, 꼬리말 쪽 번호, 1쪽 끝에서 2쪽으로 넘어간 문장,
2쪽 전폭 표, 1쪽 오른쪽 좁은 그림)로:
  A  HWPX 줄잇기는 구역 둘(장마다) — 원본 쪽마다 구역이 아니다
  B  1쪽 끝에서 2쪽으로 넘어간 문장은 한 문단
  C  전폭 표 = 자리차지(TOP_AND_BOTTOM), 좁은 그림 = 어울림(SQUARE) — 줄잇기는 문단 기준(PARA)으로 글과 함께 흐른다
  D  구역마다 머리말 홀수쪽 = 그 장 제목, 짝수쪽 = 문서 이름(ODD·EVEN)
  E  HWPX 원본 모양은 쪽마다 구역 그대로, 표·그림은 쪽 기준 자리에 자리차지·어울림
  F  본문 글이 빠지거나 두 번 나오지 않는다
  G  Word 줄잇기도 구역 둘·넘어간 문장 한 문단·홀짝 머리글, Word 표·그림의 글 피하기
**수정 전 코드로 A·B·C·D·E 실패.**
"""
import os, re, sys, tempfile, zipfile, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import test_fixtures as _fx
_fx.app_name("convert_flow_261211")
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer import convert
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


PHRASE = "아스팔트콘크리트포장은도로의내구성을높이고차량의주행성을좋게하며유지관리비용을줄이는중요한구조물이므로시공관리가필요하"
DOC = "도로포장시공지침"
CH = ["제1장 총칙", "제2장 포장 설계"]
X0, X1 = 72.0, 523.0
CARRY_A = "넘어가는문장의앞부분은첫쪽의마지막줄에서끝나지않고"     # 1쪽 마지막 줄 끝(문장 안 끝남)
CARRY_B = "다음쪽첫줄로이어져야한다"                              # 2쪽 첫 줄 앞


def _fill(pg, y, text, size=12, width=X1 - X0):
    """`text` 를 오른쪽 끝까지 찬 줄들로(마지막 줄만 짧게) 쓰고 다음 y."""
    import fitz
    line = ""
    out = []
    for ch in text:
        if fitz.get_text_length(line + ch, fontname="korea", fontsize=size) > width:
            out.append(line)
            line = ""
        line += ch
    out.append(line)
    for ln in out:
        pg.insert_text((X0, y + size), ln, fontsize=size, fontname="korea")
        y += size * 1.5
    return y, out


def build(dst):
    import fitz
    doc = fitz.open()
    body = (PHRASE * 3)
    for i in range(8):
        pg = doc.new_page(width=595, height=842)
        num = i + 1
        ch = CH[0] if i < 4 else CH[1]
        if num % 2:                                    # 홀수쪽 머리말 = 장 제목(오른쪽), 짝수쪽 = 문서 이름(왼쪽)
            pg.insert_text((X1 - fitz.get_text_length(ch, fontname="korea", fontsize=9), 40), ch, fontsize=9, fontname="korea")
        else:
            pg.insert_text((X0, 40), DOC, fontsize=9, fontname="korea")
        pg.insert_text((285, 812), "- %d -" % num, fontsize=9, fontname="korea")
        y = 72.0
        if i in (0, 4):
            pg.insert_text((X0, y + 18), ch, fontsize=18, fontname="korea")
            y += 40
        if i == 1:                                     # 앞 쪽에서 넘어온 문장의 끝 + 문단 끝
            y, _o = _fill(pg, y, CARRY_B + "다.")
            y += 10
        if i == 0:                                     # 오른쪽 좁은 그림(본문 폭의 30 %) — 옆에 짧은 줄
            pg.insert_image(fitz.Rect(390, y, 523, y + 100), stream=_fx.picture_jpeg())
            for k in range(5):
                pg.insert_text((X0, y + 12 + k * 18), "그림옆의짧은설명줄%d번" % (k + 1), fontsize=12, fontname="korea")
            y += 116
        if i == 1:                                     # 전폭 표(본문 폭의 100 %)
            xs = [X0, 222.0, 372.0, X1]
            ys = [y, y + 25, y + 50, y + 75]
            for yy in ys:
                pg.draw_line(fitz.Point(xs[0], yy), fitz.Point(xs[-1], yy))
            for xx in xs:
                pg.draw_line(fitz.Point(xx, ys[0]), fitz.Point(xx, ys[-1]))
            for r, cells in enumerate([("항목", "방법", "값"), ("밀도", "시험가", "2.35"), ("공극", "시험나", "4.1")]):
                for c, tx in enumerate(cells):
                    pg.insert_text((xs[c] + 6, ys[r] + 17), tx, fontsize=10, fontname="korea")
            y += 95
        # 문단 둘(마지막 줄은 '다.')
        for k in range(2):
            y, _o = _fill(pg, y, body[k * 20:k * 20 + 120] + "다.")
            y += 10
        if i == 0:                                     # 쪽 끝 — 오른쪽 끝까지 찬 줄로 끝나는 문장(다음 쪽으로)
            per = 0
            while fitz.get_text_length(body[:per + 1], fontname="korea", fontsize=12) <= X1 - X0:
                per += 1
            y, lines = _fill(pg, y, body[:per * 3 - len(CARRY_A)] + CARRY_A)
            assert len(lines[-1]) >= 30, lines[-1]
    doc.set_toc([[1, CH[0], 1], [1, CH[1], 5]])
    doc.save(str(dst))
    doc.close()


def parts(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml")}


def plain(xml):
    return re.sub(r"\s+", "", "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", xml)))


def in_thread(fn):
    box = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as e:         # noqa: BLE001
            box["e"] = e
    t = threading.Thread(target=run)
    t.start()
    while t.is_alive():
        app.processEvents()
        t.join(0.05)
    if "e" in box:
        raise box["e"]
    return box["v"]


def check_hwpx_edit(out):
    P = parts(out)
    secs = sorted(n for n in P if re.match(r"Contents/section\d+\.xml$", n))
    chk(len(secs) == 2, "A HWPX 줄잇기는 구역 둘(장마다)", repr(secs))
    paras = []
    for n in secs:
        paras += [plain(p) for p in re.findall(r"<hp:p\b.*?</hp:p>", P[n], re.S)]
    chk(any(CARRY_A[-8:] in t and CARRY_B[:6] in t for t in paras), "B 쪽을 넘어간 문장은 한 문단",
        repr([t[-30:] for t in paras if CARRY_A[-8:] in t]))
    allx = "".join(P[n] for n in secs)
    tbl = re.findall(r"<hp:tbl\b[^>]*>", allx)
    pic = re.findall(r"<hp:pic\b[^>]*>", allx)
    chk(any('textWrap="TOP_AND_BOTTOM"' in t for t in tbl), "C 전폭 표 = 자리차지", repr(tbl[:2]))
    chk(any('textWrap="SQUARE"' in t for t in pic), "C 좁은 그림 = 어울림", repr(pic[:2]))
    rel = re.findall(r'<hp:pos\b[^>]*vertRelTo="(\w+)"', allx)
    chk(rel and "PAPER" not in [r for r in rel], "C 줄잇기의 표·그림은 문단 기준(글과 함께 흐른다)", repr(rel))
    heads = [(n, x) for n, x in P.items() if "<hp:header" in x or "<hp:headerFooter" in x]
    hx = {n: re.findall(r'<hp:header\b[^>]*applyPageType="(\w+)".*?</hp:header>', P[n], re.S) for n in secs}
    blocks = {n: re.findall(r'(<hp:header\b[^>]*applyPageType="(\w+)".*?</hp:header>)', P[n], re.S) for n in secs}
    want = [(CH[0], 0), (CH[1], 1)]
    for chname, k in want:
        bl = blocks[secs[k]] if k < len(secs) else []
        odd = [plain(b) for b, t in bl if t == "ODD"]
        even = [plain(b) for b, t in bl if t == "EVEN"]
        chk(any(chname.replace(" ", "") in o for o in odd) and any(DOC in e for e in even),
            "D 구역 %d 머리말 홀수쪽 = %s, 짝수쪽 = 문서 이름" % (k, chname), repr((hx.get(secs[k]) if k < len(secs) else None, odd, even)))
    text = "".join(paras)
    for frag in (PHRASE[:20], "그림옆의짧은설명줄3번", CARRY_B, "항목", "공극"):
        chk(text.count(frag) >= 1, "F 글이 남는다: %s" % frag)
    chk(text.count(CARRY_A[-10:]) == 1, "F 넘어간 문장이 두 번 나오지 않는다", str(text.count(CARRY_A[-10:])))
    return P


def check_hwpx_shape(out):
    P = parts(out)
    secs = sorted(n for n in P if re.match(r"Contents/section\d+\.xml$", n))
    chk(len(secs) == 8, "E HWPX 원본 모양은 쪽마다 구역", repr(len(secs)))
    allx = "".join(P[n] for n in secs)
    tbl = re.findall(r"<hp:tbl\b[^>]*>", allx)
    pic = re.findall(r"<hp:pic\b[^>]*>", allx)
    chk(any('textWrap="TOP_AND_BOTTOM"' in t for t in tbl) and any('textWrap="SQUARE"' in t for t in pic),
        "E 원본 모양도 표 = 자리차지·그림 = 어울림", repr((tbl[:1], pic[:1])))
    chk('vertRelTo="PAPER"' in allx, "E 원본 모양은 쪽 기준 자리")


def check_docx(out):
    with zipfile.ZipFile(out) as z:
        x = z.read("word/document.xml").decode("utf-8")
        names = z.namelist()
    sp = re.findall(r"<w:sectPr\b.*?</w:sectPr>", x, re.S)
    new_page = [q for q in sp if not re.search(r'<w:type w:val="(continuous|nextColumn)"', q)]
    chk(len(new_page) == 2, "G Word 줄잇기는 새 쪽 구역 둘(장마다) — 나머지는 이어지는 구역", "%d/%d" % (len(new_page), len(sp)))
    paras = [re.sub(r"\s+", "", "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p))) for p in re.findall(r"<w:p\b.*?</w:p>", x, re.S)]
    chk(any(CARRY_A[-8:] in t and CARRY_B[:6] in t for t in paras), "G Word 쪽을 넘어간 문장은 한 문단",
        repr([t[-30:] for t in paras if CARRY_A[-8:] in t]))
    chk(any("evenAndOddHeaders" in z for z in [x] + [""]) or "word/settings.xml" in names and "evenAndOddHeaders" in
        zipfile.ZipFile(out).read("word/settings.xml").decode("utf-8"), "G Word 홀·짝 머리글을 따로")
    anchors = re.findall(r"<wp:anchor\b.*?</wp:anchor>", x, re.S)
    chk(not any("<wp:wrapNone/>" in a and 'behindDoc="0"' in a for a in anchors), "G Word 그림이 글 앞에 떠 겹치지 않는다",
        repr([a[:120] for a in anchors if "<wp:wrapNone/>" in a][:2]))


def main():
    tmp = tempfile.mkdtemp(prefix="polypdf_flow_")
    src = os.path.join(tmp, "flow.pdf")
    build(src)
    convert.CHILD = False                      # 이 프로세스에서(쓰기 결과만 본다 — 보조 프로세스 길은 test_convert_shared_261211 G)
    got = in_thread(lambda: convert.run_many(src, ["hwpx_edit", "hwpx_shape", "docx_edit"], None, out_dir=tmp))
    res = {k: (o, e) for k, o, e in got}
    for k, (o, e) in res.items():
        chk(e is None and o and os.path.exists(o), "준비 %s 결과" % k, repr(e))
    if res["hwpx_edit"][0]:
        check_hwpx_edit(res["hwpx_edit"][0])
    if res["hwpx_shape"][0]:
        check_hwpx_shape(res["hwpx_shape"][0])
    if res["docx_edit"][0]:
        check_docx(res["docx_edit"][0])
    print("RESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
    return 1 if fails else 0


_rc = main()
sys.stdout.flush()
os._exit(_rc)
