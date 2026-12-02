# -*- coding: utf-8 -*-
"""261202-2: 수학 수식 변환 — 한글 수식 글꼴의 글자층 수식을 구조로 다시 세워 형식마다 수식으로 (형식 변환 SOT §1.4).

사용자 지시: "수학 수식을 인식하여 변환될 수 있도록 해" — 결정: Word = Word 수식 개체(OMML), HWPX = 한글 수식 개체,
텍스트·Excel·PowerPoint = 한 줄 유니코드 글. 종전에는 수식 글꼴의 사용자 영역 글자(U+E000~)가 그대로 나가 빈칸으로 보였다.
  A  `math_eq.page_equations` — 글자(1)·아래 첨자(a_n)·위 첨자(x^2)·분수(늘린 막대 글자)·근호(√10)·∑ 범위를 구조로
  B  텍스트(실제 `convert.run`) — 글 줄 차례 그대로 수식이 제자리에 한 줄 글로, 사용자 영역 글자·표지가 남지 않는다
  C  Word 원본 모양·줄잇기(pdf2docx 자식) — `m:oMath` 가 수식 수만큼(m:f·m:rad·m:sSub·m:sSup·m:nary), 표지·사용자 영역 글자 없음,
     글과 수식이 한 문단에 차례대로(표지가 따로 문단을 끊지 않는다)
  D  HWPX 원본 모양·줄잇기 — `hp:equation` 이 수식 수만큼(스크립트 over·sqrt·sum·_{n}·^{2}), 표지·사용자 영역 글자 없음
  E  PowerPoint — 한 줄 글
  F  임시 사본 폴더(`polypdf_conv_`)가 남지 않고 원본 파일은 그대로, 수식 글꼴이 없는 문서는 사본을 만들지 않는다
  G  2단을 둘러싼 선 묶음 안에 글이 많으면 선 그림이 아니다(§1 `FIG_MAX_CHARS`) — 글 줄이 HWPX 글로 남는다
픽스처는 `test_fixtures.math_pdf()`(작은 흉내 글꼴) — 업무 PDF·업무 글꼴을 쓰지 않는다. **수정 전 코드로 A~D·G 실패.**
"""
import glob, hashlib, os, re, shutil, sys, tempfile, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import fitz
import test_fixtures as tf
from viewer import convert

fails = []
PUA = re.compile("[-]")
TOK = re.compile(r"@\s*@\s*M")


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def flat(s: str) -> str:
    return "".join(str(s).split())


def tmp_dirs() -> set:
    return set(glob.glob(os.path.join(tempfile.gettempdir(), "polypdf_conv_*")))


ROOT = Path(tempfile.mkdtemp(prefix="t_math_"))
try:
    src = ROOT / "수학.pdf"
    shutil.copy(tf.math_pdf(), src)
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    before = tmp_dirs()
    n_eq = len(tf.MATH_LINEAR)

    # A. 구조
    try:
        from viewer.convert import math_eq
        d = fitz.open(str(src))
        eqs = sorted(math_eq.page_equations(d[0]), key=lambda e: (round(e.rect[1] / 30), e.rect[0]))
        got = [e.linear() for e in eqs]
        d.close()
        chk(got == tf.MATH_LINEAR, "A 수식 구조 — 글자·첨자·분수·근호·∑ 범위", str(got))
        om = "".join(e.omml() for e in eqs)
        chk(all(t in om for t in ("<m:f>", "<m:rad>", "<m:sSub>", "<m:sSup>", "<m:nary>")), "A OMML 마디")
        hw = " ".join(e.hwp() for e in eqs)
        chk(all(t in hw for t in ("{3} over {2}", "sqrt {10}", "sum _{k=1} ^{8}", "_{n}", "^{2}")), "A 한글 수식 스크립트", hw)
    except ImportError as e:                                  # 수정 전 코드 — 모듈이 없다
        chk(False, "A 수식 모듈이 있다", repr(e))

    # B. 텍스트
    out = convert.run(str(src), "txt", pages=[0])
    txt = Path(out).read_text(encoding="utf-8-sig")
    chk(not PUA.search(txt) and not TOK.search(txt), "B 텍스트 — 사용자 영역 글자·표지 없음", repr(txt[:200]))
    chk(flat(tf.MATH_LINE1) in flat(txt) and flat(tf.MATH_LINE2) in flat(txt), "B 텍스트 — 글 줄 차례 그대로 수식이 제자리에", repr(txt[:300]))

    # C. Word(pdf2docx 자식 프로세스)
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
    from lxml import etree
    for key in ("docx_shape", "docx_edit"):
        out = convert.run(str(src), key, pages=[0])
        x = zipfile.ZipFile(str(out)).read("word/document.xml").decode("utf-8")
        chk(x.count("<m:oMath") == n_eq, f"C {key} — Word 수식 {n_eq}개", str(x.count("<m:oMath")))
        chk(all(t in x for t in ("<m:f>", "<m:rad>", "<m:sSub>", "<m:sSup>", "<m:nary>")), f"C {key} — 분수·근호·첨자·∑")
        chk(not TOK.search(x) and not PUA.search(x) and "HyhwpEQ" not in x, f"C {key} — 표지·사용자 영역 글자·수식 글꼴 이름 없음")
        root = etree.fromstring(x.encode("utf-8"))
        paras = []
        for p in root.iter(W + "p"):
            s = ""
            for el in p:
                if el.tag == W + "r":
                    s += "".join(t.text or "" for t in el.iter(W + "t"))
                elif el.tag == M + "oMath":
                    s += "[M]"
            if s.strip():
                paras.append(flat(s))
        want = flat("첫째항이 [M]인 수열 [M]에서 [M]과 [M]의 합")
        chk(any(want in p for p in paras), f"C {key} — 글과 수식이 한 문단에 차례대로", str(paras[:4]))

    # D. HWPX
    for key in ("hwpx_shape", "hwpx_edit"):
        out = convert.run(str(src), key, pages=[0])
        z = zipfile.ZipFile(str(out))
        x = "".join(z.read(n).decode("utf-8") for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))
        sc = re.findall(r"<hp:script>([^<]*)</hp:script>", x)
        chk(x.count("<hp:equation") == n_eq, f"D {key} — 한글 수식 {n_eq}개", str(x.count("<hp:equation")))
        chk(any("over" in s for s in sc) and any("sqrt" in s for s in sc) and any("sum" in s for s in sc),
            f"D {key} — 스크립트 over·sqrt·sum", str(sc))
        chk('treatAsChar="1"' in x and 'font="HancomEQN"' in x, f"D {key} — 글자처럼 놓인 한글 수식 개체")
        chk(not TOK.search(x) and not PUA.search(x), f"D {key} — 표지·사용자 영역 글자 없음")

    # E. PowerPoint
    out = convert.run(str(src), "pptx_shape", pages=[0])
    z = zipfile.ZipFile(str(out))
    x = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("ppt/slides/slide"))
    t = "".join(re.findall(r"<a:t>([^<]*)</a:t>", x)).replace("&lt;", "<").replace("&gt;", ">")
    chk(all(flat(e) in flat(t) for e in tf.MATH_LINEAR) and not PUA.search(x) and not TOK.search(x),
        "E PowerPoint — 한 줄 글", t[:200])

    # F. 임시 사본·원본
    chk(tmp_dirs() <= before, "F 임시 사본 폴더가 남지 않는다", str(tmp_dirs() - before))
    chk(hashlib.sha256(src.read_bytes()).hexdigest() == digest, "F 원본 파일 그대로")
    plain = ROOT / "plain.pdf"
    shutil.copy(tf.paragraph_pdf(), plain)
    from viewer.convert.source import PageSource
    with PageSource(str(plain)) as ps:
        used = ps.use_math([0], None, mode="token") if hasattr(ps, "use_math") else False
        chk(used is False and not getattr(ps, "conv_path", None), "F 수식 글꼴 없는 문서는 사본을 만들지 않는다")

    # G. 두 단을 둘러싼 선 묶음 — 글이 많으면 선 그림이 아니다
    out = convert.run(str(src), "hwpx_shape", pages=[1])
    z = zipfile.ZipFile(str(out))
    x = "".join(z.read(n).decode("utf-8") for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))
    ts = "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", x))
    chk("왼쪽 단 3번째" in ts and "오른쪽 단 3번째" in ts, "G 두 단 글이 그림이 아니라 글로", ts[:120])
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
