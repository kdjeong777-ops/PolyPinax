# -*- coding: utf-8 -*-
"""형식 변환 SOT §1.7: 변환 결과에 그림·표 제목을 개체 캡션으로, 책갈피 제목을 단계별 제목 스타일로.

사용자 지시(2026-12-05): "#변환 * 그림 및 표제목을 캡션으로 삽입 * 책갈피로 사용된 제목 등의 제목에 대해 단계에 따라 스타일 부여"
결정: 제목 줄은 본문에서 빼고 그림·표에 붙은 캡션(그림 아래였으면 아래, 표 위였으면 위) · 번호는 자동 번호, 원문과 다르면 원인을 보고
다시 맞추고 그래도 다르면 오른쪽에 (원문 번호) · 장 번호(`Table 2.1`)는 글, 뒤 숫자는 장마다 1부터 자동 · 책갈피 없으면 제목 스타일 없음 ·
Word·HWPX 원본 모양·줄잇기 + 문서 번역.
픽스처 `test_fixtures.captions_pdf()` — 책갈피 깊이 1·2, 표 위 제목·그림 아래 제목, `Table 2.1/2.2`·`Figure 2.1`, 겹친 `Figure 3` 두 번,
그림에서 먼 제목 꼴 본문 줄 `Figure 1 shows …`.
  A  판정 한 곳(structure) — parse_caption(장 번호·번호 자리·caption_at 의 조사 거름), Numberer(첫·장·건너뜀·겹침), Headings(책갈피·꺾인 제목), attach
  B  Word 원본 모양·줄잇기 — 제목 1·2 스타일, 캡션 스타일 7개가 표 바로 위·그림 바로 아래, SEQ(장 바뀜 \\r 1·겹친 번호 `(3)`),
     먼 본문 줄은 캡션 아님, 제목 스타일 정의는 개요 수준 + 제목 줄 글자 모양(261211-42 §1.9 ⑤ — 종전 '모양 비움'),
     캡션 스타일은 표 캡션·그림 캡션(`TableCaption`·`FigureCaption`, 바탕 `Caption`)
  C  HWPX 원본 모양·줄잇기 — 개체 캡션 7개(표 TOP·그림 BOTTOM), 자동 번호 TABLE/PICTURE·새 번호는 개체 앞 본문 런, 제목 줄은 본문에 없음,
     '개요 1'·'개요 2' 스타일, 본문은 '본문' 스타일(앞 문단의 개요 스타일을 물려받지 않음), 먼 본문 줄은 본문
  D  문서 번역 Word·HWPX(내부 엔진 대역) — 번역문 제목 줄이 그림 곁 캡션, 책갈피 제목 스타일
  E  책갈피가 없으면 번호 제목(`1 `·`1.1 ` + 본문보다 큼, 261211-42 §1.9 — 종전 '제목 스타일 없음')(캡션은 그대로)
**수정 전 코드로 A~E 실패.**
"""
import os, re, shutil, sys, tempfile, threading, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_caption_%d" % os.getpid())
import test_fixtures
from viewer import convert

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


CAPS = ["Table 1. Test results", "Figure 1. Overall structure", "Table 2.1 Mix design", "Table 2.2 Gradation",
        "Figure 2.1 Sample photo", "Figure 3. Trend of strength", "Figure 4 (3). Trend of stiffness"]
HEAD1 = ["1 Introduction", "2 Materials", "3 Results"]
HEAD2 = ["1.1 Scope of the work"]
STRAY = "Figure 1 shows the layout"
CAP_STYLES = ("Caption", "TableCaption", "FigureCaption")     # 261211-42 §1.9 ⑤ — 표 캡션·그림 캡션 스타일(바탕 Caption)


def check_a():
    try:
        from viewer.convert import structure as S
    except Exception as e:                      # noqa: BLE001
        chk(False, "A structure 모듈", repr(e))
        return
    c = S.parse_caption("Table 2.1 Mix design")
    chk(c and c["kind"] == "table" and c["chapter"] == "2." and c["n"] == 1 and c["before"] == "Table 2." and c["after"] == " Mix design",
        "A 'Table 2.1' → 장 '2.'·번호 1·앞 글·뒤 글", str(c))
    c = S.parse_caption("<그림 3-12> 단면")
    chk(c and c["kind"] == "figure" and c["chapter"] == "3-" and c["n"] == 12 and c["label"] == "그림", "A '<그림 3-12>' → 장 '3-'·12", str(c))
    chk(S.parse_caption("그림 2에서 보듯이 균열이 늘었다") is None, "A 번호 뒤 조사면 본문 문장(caption_at 한 곳)")
    c = S.parse_caption("Figure IV. Plan")
    chk(c and c["n"] is None, "A 숫자 아닌 번호는 글 그대로(번호 없음)", str(c))
    num = S.Numberer()
    got = [num.take(S.parse_caption(t)) for t in ("Figure 5. a", "Figure 6. b", "Figure 9. c", "Figure 9. d", "Figure 2.1 e", "Figure 2.2 f")]
    chk(got == [(5, ""), (6, ""), (9, ""), (10, " (9)"), (1, ""), (2, "")],
        "A 번호 — 첫 캡션·건너뜀은 원문, 겹친 번호는 자동 + (원문), 장이 바뀌면 다시", str(got))
    cnt = S.Counter()
    chk([cnt.restart("T", v) for v in (5, 6, 9, 10, 1)] == [True, False, True, False, True], "A 쓰기 셈 — 다음 번호와 다르면 다시 시작")
    import fitz
    d = fitz.open(test_fixtures.captions_pdf())
    h = S.Headings(d, [0, 1, 2])
    chk(bool(h) and h.level(0, "1 Introduction") == 1 and h.level(0, "1.1  Scope of the work") == 2 and h.level(1, "2 Materials") == 1,
        "A 책갈피 깊이 → 제목 단계(빈칸 무시)")
    chk(h.level(0, "1 Introduction") is None, "A 책갈피 하나는 한 번만")
    h2 = S.Headings(d, [0])
    chk(h2.level(0, "1.1 Scope of") == 2 and h2.level(0, "the work") == 2, "A 두 줄로 꺾인 제목의 다음 줄도")
    h0 = S.Headings(fitz.open(), None)
    h0.body_size = 10.0
    chk(not h0.by_page and h0.level(0, "1 Introduction", size=16) == 1 and h0.level(0, "1 Introduction", size=10) is None
        and h0.level(0, "1.1 Scope", size=10, bold=True) == 2 and h0.level(0, "3 개월간 측정했다.", size=16) is None,
        "A 책갈피가 없으면 번호 제목 — 본문보다 크거나 굵은 짧은 번호 줄만(문장 아님)")   # 261211-42 §1.9
    objs = [((197, 300, 397, 410), "image"), ((80, 160, 515, 226), "table")]
    chk(S.attach((210, 418, 330, 430), "figure", objs)[:2] == (0, "BOTTOM"), "A 그림 아래 제목 → 아래 캡션")
    chk(S.attach((80, 141, 170, 152), "table", objs)[:2] == (1, "TOP"), "A 표 위 제목 → 위 캡션")
    chk(S.attach((72, 630, 400, 642), "figure", objs) is None, "A 개체에서 먼 줄은 붙지 않는다")


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def body_seq(path):
    """본문 위 단계 요소 차례 — [(종류, 스타일, 글, SEQ 명령들)]."""
    from lxml import etree
    root = etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    out = []
    for el in root.find(W + "body"):
        if el.tag == W + "tbl":
            out.append(("tbl", None, "", []))
        elif el.tag == W + "p":
            st = el.find("%spPr/%spStyle" % (W, W))
            t = "".join(x.text or "" for x in el.iter(W + "t"))
            ins = [x.text or "" for x in el.iter(W + "instrText")]
            kind = "img" if next(el.iter(W + "drawing"), None) is not None else "p"
            if t.strip() or kind == "img":
                out.append((kind, st.get(W + "val") if st is not None else None, t, ins))
    return out


def check_word(dst, tag, *, headings=True):
    seq = body_seq(dst)
    caps = [(k, t, ins) for k, (_kd, s, t, ins) in enumerate(seq) if s in CAP_STYLES]
    chk([t.strip() for _k, t, _i in caps] == CAPS, f"{tag} 캡션 스타일 문단 7개(번호 글 = 자동 번호 결과)", str([t for _k, t, _i in caps]))
    ok = True
    for k, t, _i in caps:
        if t.startswith("Table"):
            ok &= k + 1 < len(seq) and seq[k + 1][0] == "tbl"
        else:
            ok &= k > 0 and seq[k - 1][0] == "img"
    chk(ok, f"{tag} 표 캡션은 표 바로 위·그림 캡션은 그림 바로 아래", str([(s[0], s[1], s[2][:20]) for s in seq if s[0] != "p" or s[1]]))
    ins = {t.strip(): " ".join(i) for _k, t, i in caps}
    chk("SEQ Table" in ins.get("Table 1. Test results", "") and "\\r" not in ins.get("Table 1. Test results", ""),
        f"{tag} 'Table 1' 은 SEQ Table(다시 시작 없음)", str(ins))
    chk("\\r 1" in ins.get("Table 2.1 Mix design", "") and "\\r" not in ins.get("Table 2.2 Gradation", ""),
        f"{tag} 장이 바뀐 'Table 2.1' 은 \\r 1, 'Table 2.2' 는 이어서", str(ins))
    chk("\\r 3" in ins.get("Figure 3. Trend of strength", "") and "SEQ Figure" in ins.get("Figure 4 (3). Trend of stiffness", ""),
        f"{tag} 'Figure 3' 은 원문 3 부터, 겹친 번호는 자동 4 + (3)", str(ins))
    stray = [s for _kd, s, t, _i in seq if t.startswith(STRAY)]
    chk(stray and stray[0] not in CAP_STYLES, f"{tag} 그림에서 먼 '{STRAY} …' 는 캡션 아님", str(stray))
    h1 = [t.strip() for _kd, s, t, _i in seq if s == "Heading1"]
    h2 = [t.strip() for _kd, s, t, _i in seq if s == "Heading2"]
    if headings:
        chk(h1 == HEAD1 and h2 == HEAD2, f"{tag} 책갈피 깊이대로 제목 1·2(제목 줄만 — 본문 줄과 나눔)", str((h1, h2)))
        st = zipfile.ZipFile(dst).read("word/styles.xml").decode("utf-8")
        m = re.search(r'<w:style [^>]*w:styleId="Heading1".*?</w:style>', st, re.S)
        chk(m and "outlineLvl" in m.group(0) and '<w:sz w:val="32"/>' in m.group(0),
            f"{tag} 제목 1 스타일 정의는 개요 수준 + 제목 줄 글자 크기 16 pt(§1.9 ⑤)", m.group(0)[:300] if m else "없음")
    else:
        chk(h1 == HEAD1 and h2 == HEAD2, f"{tag} 책갈피가 없으면 번호 제목(§1.9)", str((h1, h2)))


HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def hwpx_info(path):
    from lxml import etree
    z = zipfile.ZipFile(path)
    secs = [etree.fromstring(z.read(n)) for n in sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))]
    header = z.read("Contents/header.xml").decode("utf-8")
    ids = {m.group(2): m.group(1) for m in re.finditer(r'<hh:style id="(\d+)"[^>]*engName="([^"]+)"', header)}
    caps, body, newnums = [], [], []
    for root in secs:
        for c in root.iter(HP + "caption"):
            txt = ""
            for e in c.iter():
                if e.tag == HP + "t":
                    txt += e.text or ""
                elif e.tag == HP + "autoNum":
                    txt += "<%s %s>" % (e.get("numType"), e.get("num"))
            caps.append((c.get("side"), c.getparent().tag.split("}")[1], txt))
        for p in root.iter(HP + "p"):
            anc = p.getparent()
            inside = False
            while anc is not None:
                if anc.tag == HP + "caption":
                    inside = True
                    break
                anc = anc.getparent()
            if inside:
                continue
            t = "".join(x.text or "" for x in p.iter(HP + "t") if not any(a.tag == HP + "caption" for a in x.iterancestors()))
            if t.strip():
                body.append((p.get("styleIDRef"), t))
        for r in root.iter(HP + "run"):
            for nn in r.iter(HP + "newNum"):
                nxt = r.getnext()
                newnums.append((nn.get("numType"), nn.get("num"), nxt is not None and any(
                    e.tag in (HP + "pic", HP + "tbl") for e in nxt)))
    return caps, body, ids, newnums


def check_hwpx(dst, tag, *, headings=True):
    caps, body, ids, newnums = hwpx_info(dst)
    want = [("TOP", "tbl", "Table <TABLE 1>. Test results"), ("BOTTOM", "pic", "Figure <PICTURE 1>. Overall structure"),
            ("TOP", "tbl", "Table 2.<TABLE 1> Mix design"), ("TOP", "tbl", "Table 2.<TABLE 2> Gradation"),
            ("BOTTOM", "pic", "Figure 2.<PICTURE 1> Sample photo"), ("BOTTOM", "pic", "Figure <PICTURE 3>. Trend of strength"),
            ("BOTTOM", "pic", "Figure <PICTURE 4> (3). Trend of stiffness")]
    chk(caps == want, f"{tag} 개체 캡션 7개 — 표 위·그림 아래, 자동 번호(장 글·겹친 번호 (3))", str(caps))
    chk(("TABLE", "1", True) in newnums and ("PICTURE", "3", True) in newnums and all(x[2] for x in newnums),
        f"{tag} 새 번호는 개체 바로 앞 본문 런에(캡션 안에 두면 한글이 다음 캡션부터 적용)", str(newnums))
    texts = [t for _s, t in body]
    chk(not any(t.startswith(("Table 1.", "Figure 1. Overall", "Table 2.1", "Figure 2.1")) for t in texts),
        f"{tag} 캡션으로 붙인 제목 줄은 본문에 없다", str([t for t in texts if t.startswith(("Table", "Figure"))]))
    chk(any(t.startswith(STRAY) for t in texts), f"{tag} 그림에서 먼 '{STRAY} …' 는 본문 그대로")
    o1, o2 = ids.get("Outline 1"), ids.get("Outline 2")
    h1 = [t for s, t in body if s == o1]
    h2 = [t for s, t in body if s == o2]
    if headings:
        chk([t.strip() for t in h1] == HEAD1 and [t.strip() for t in h2] == HEAD2, f"{tag} 책갈피 깊이대로 '개요 1'·'개요 2'", str((h1, h2)))
        plain = [s for s, _t in body if s not in (o1, o2)]
        chk(sum(1 for s in plain if s == ids.get("Body")) >= 8 and all(s in ("0", ids.get("Body"), ids.get("Table Text")) for s in plain),
            f"{tag} 제목 아닌 본문은 '본문' 스타일(앞 문단의 개요 스타일을 물려받지 않음, §1.9 ⑤)", str(body[:6]))
    else:
        chk([t.strip() for t in h1] == HEAD1 and [t.strip() for t in h2] == HEAD2, f"{tag} 책갈피가 없으면 번호 제목 '개요 1'·'개요 2'(§1.9)",
            str((h1, h2)))


def in_thread(fn):
    box = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as e:          # noqa: BLE001
            box["e"] = e
    th = threading.Thread(target=run)
    th.start()
    while th.is_alive():
        app.processEvents()
        th.join(0.02)
    if "e" in box:
        raise box["e"]
    return box.get("v")


class FakeEngine:
    """오프라인 엔진 대역 — 글 끝에 ' (ko)' 를 붙인다(제목 줄의 라벨·번호는 그대로 남아 번역문에서도 번호를 찾는다)."""

    def __init__(self, *a, **k):
        self.remember = False
        self.memory = None

    def translate_text(self, text, pair, terms=()):
        return text + " (ko)"

    def unload(self):
        pass


def check_translate(src):
    from viewer.study import offline_mt as mt
    real = mt.Engine
    mt.Engine = FakeEngine
    try:
        out_d = in_thread(lambda: convert.run(src, "tr_docx", [0, 1, 2], translate={"engine": "internal"}))
        out_h = in_thread(lambda: convert.run(src, "tr_hwpx", [0, 1, 2], translate={"engine": "internal"}))
    finally:
        mt.Engine = real
    seq = body_seq(out_d)
    caps = [(k, t) for k, (_kd, s, t, _i) in enumerate(seq) if s == "Caption"]
    chk(len(caps) == 7 and all(t.endswith("(ko)") for _k, t in caps), "D Word 번역 — 번역문 제목 줄 7개가 캡션", str(caps))
    ok = all((k + 1 < len(seq) and seq[k + 1][0] == "tbl") if t.startswith("Table") else (k > 0 and seq[k - 1][0] == "img")
             for k, t in caps)
    chk(ok, "D Word 번역 — 표 제목은 표(261205-49 표 = 표가 처음 값) 바로 위·그림 제목은 바로 아래",
        str([(s[0], s[1], s[2][:16]) for s in seq]))
    fld = " ".join(" ".join(i) for _kd, s, _t, i in seq if s == "Caption")
    chk("SEQ Table" in fld and "SEQ Figure" in fld and "\\r 1" in fld, "D Word 번역 — 번역문에서 번호를 찾아 SEQ", fld)
    h1 = [t for _kd, s, t, _i in seq if s == "Heading1"]
    h2 = [t for _kd, s, t, _i in seq if s == "Heading2"]
    chk(len(h1) == 3 and len(h2) == 1 and all(t.endswith("(ko)") for t in h1 + h2),
        "D Word 번역 — 원문이 책갈피 제목인 줄만 제목 1·2", str((h1, h2)))
    caps_h, body_h, ids, _n = hwpx_info(out_h)
    chk(len(caps_h) == 7 and [c[1] for c in caps_h if c[0] == "TOP"] == ["tbl"] * 3
        and [c[1] for c in caps_h if c[0] == "BOTTOM"] == ["pic"] * 4,
        "D HWPX 번역 — 표 3개(위)·그림 4개(아래)에 캡션", str(caps_h))
    chk(not any(t.startswith(("Table 1.", "Figure 1. Overall")) for _s, t in body_h), "D HWPX 번역 — 캡션 줄은 본문에 없다")
    chk(sum(1 for s, _t in body_h if s == ids.get("Outline 1")) == 3, "D HWPX 번역 — '개요 1' 세 문단", str(body_h[:5]))


def main():
    check_a()
    pdf = test_fixtures.captions_pdf()
    tmp = tempfile.mkdtemp(prefix="caption261205_")
    try:
        src = os.path.join(tmp, "caps.pdf")
        shutil.copy(pdf, src)
        for key in ("docx_shape", "docx_edit", "hwpx_shape", "hwpx_edit"):
            try:
                dst = str(convert.run(src, key, [0, 1, 2]))
            except Exception as e:                 # noqa: BLE001
                chk(False, f"{key} 변환", repr(e))
                continue
            (check_word if dst.endswith(".docx") else check_hwpx)(dst, ("B " if dst.endswith(".docx") else "C ") + key)
        try:
            check_translate(src)
        except Exception as e:                     # noqa: BLE001
            chk(False, "D 문서 번역", repr(e))
        import fitz
        src2 = os.path.join(tmp, "notoc.pdf")
        d = fitz.open(pdf)
        d.set_toc([])
        d.save(src2)
        d.close()
        for key in ("docx_shape", "hwpx_shape"):
            dst = str(convert.run(src2, key, [0, 1, 2]))
            (check_word if dst.endswith(".docx") else check_hwpx)(dst, "E " + key, headings=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nRESULT:", "ALL PASS" if not fails else f"{len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush(); os._exit(_rc)
