# -*- coding: utf-8 -*-
"""261202-3: 그림 속 수식 — 수식 OCR(Pix2Text, 자식 프로세스)로 찾아 읽고 1단계와 같은 길로 (단어학습 SOT §14.26, 형식 변환 SOT §1.4).

사용자 지시: "'수학문제_이미지.pdf' … 이걸 이용하여 이미지 수식의 변환 개선 수행을 검토해" — 결정: Pix2Text·설치본에 넣기·
변환 때 글·수식 함께 읽기·텍스트 창 저장 OCR 에도. 종전에는 Tesseract 가 수식을 잡글로 읽었고(`2x³−3x²…` → `22°`),
저장 OCR 이 없는 스캔 쪽은 변환에서 그림으로만 나갔다.
  A  `math_eq.from_latex` — 분수·근호(지수)·첨자·∑ 범위·lim·cases·\\operatorname·\\left|…\\right|·끝 잡글 → 1단계와 같은 한 줄 글·한글 스크립트·OMML
  B  `math_ocr.words`·`mask` — 수식 낱말(surface = 한 줄 글, lemma = math:LaTeX, 픽셀 자리), 그 자리를 흰색으로
  C  `ocr.build_page`(실제 Tesseract) — 수식을 먼저 찾아 그 자리를 가리고 읽고, 수식 낱말을 넣고 쪽 글에 제자리로(engine tesseract+math)
  D  변환(실제 `convert.run`, 저장 OCR 없음) — 그림 쪽도 변환 중에 읽어 텍스트는 한 줄 글, HWPX 는 한글 수식, Word 는 Word 수식
  E  조각 나눈 스캔 — 조각들이 쪽을 덮으면 바탕(HWPX 에 그림을 넣지 않음), 글자층 없는 쪽은 빈 표를 찾지 않음
  F  묶음 — 해시가 다르면 아무것도 쓰지 않음·맞으면 풂·`check_math`·`bundle_math`
  G  (모델·onnxruntime 이 있으면) 실제 자식 프로세스로 읽기 — 없으면 명시 SKIP
수식 인식 자리(`math_ocr.read`)는 C~E 에서 픽스처 수식 자리를 돌려주는 가짜로 바꾼다 — 모델 없이도 길 전체를 본다.
픽스처 `test_fixtures.math_image_pdf()` — 업무 PDF 를 쓰지 않는다. **수정 전 코드로 A~F 실패.**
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

fails = []
PUA = re.compile("[-]")


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def flat(s):
    return "".join(str(s).split())


ROOT = Path(tempfile.mkdtemp(prefix="t_mocr_"))
try:
    try:
        from viewer.convert import math_eq
        from viewer import math_ocr
        ok_mod = hasattr(math_eq, "from_latex")
    except ImportError as e:
        ok_mod = False
        chk(False, "A 수식 OCR 모듈이 있다", repr(e))
    if ok_mod:
        # A. LaTeX → 구조
        cases = {
            r"a _ { n + 1 } = \left\{ \begin{array} { l l } { 2 a _ { n } } & { ( a _ { n } < 7 ) } \\ { a _ { n } - 7 } & { ( a _ { n } \geq 7 ) } \end{array} \right.":
                ("a_(n+1)={ 2a_n (a_n<7) ; a_n−7 (a_n≥7) }", "{cases{"),
            r"\sum _ { k = 1 } ^ { 8 } a _ { k }": ("∑_(k=1)^8 a_k", "sum _{k=1} ^{8}"),
            r"\pi < \theta < \frac { 3 } { 2 } \pi": ("π<θ<3/2π", "{3} over {2}"),
            r"\operatorname { t a n } \theta - \frac { 6 } { \operatorname { t a n } \theta } = 1": ("tanθ−6/(tanθ)=1", "over {tan theta}"),
            r"\lim _ { x \to 0 } \frac { e ^ { 6 x } - 1 } { x }": ("lim_(x→0) (e^(6x)−1)/x", "lim _{x -> 0}"),
            r"\sqrt [ 3 ] { 2 7 }": ("3√27", "root {3} of {27}"),
            r"\left\vert a ^ { 2 } - b ^ { 2 } \right\vert = 5": ("|a^2−b^2|=5", "^{2}"),
            r"2 x ^ { 3 } - 3 x ^ { 2 } + k = 0 \circ ]": ("2x^3−3x^2+k=0", "{x} ^{3}"),
        }
        for lx, (lin, hw) in cases.items():
            e = math_eq.NodeEq(math_eq.from_latex(lx), (0, 0, 40, 12), 11)
            chk(e.linear() == lin and hw in e.hwp() and e.omml().startswith("<m:oMath"), f"A LaTeX → {lin}",
                f"{e.linear()!r} | {e.hwp()!r}")

        # B. 수식 낱말·가리기
        from PIL import Image
        forms = [{"box": [100, 50, 220, 90], "latex": r"\frac{3}{2}", "score": 0.9, "cls": 0}]
        ws = math_ocr.words(forms, 300)
        chk(len(ws) == 1 and ws[0]["surface"] == "3/2" and ws[0]["lemma"] == "math:" + r"\frac{3}{2}"
            and ws[0]["x0"] == 100 and math_ocr.is_math_word(ws[0]) and math_ocr.word_latex(ws[0]) == r"\frac{3}{2}",
            "B 수식 낱말 — 한 줄 글·math: LaTeX·픽셀 자리", str(ws))
        im = Image.new("RGB", (300, 200), (0, 0, 0))
        mk = math_ocr.mask(im, forms)
        chk(mk.getpixel((150, 70)) == (255, 255, 255) and mk.getpixel((10, 10)) == (0, 0, 0), "B 수식 자리만 흰색으로 가린다")

        # 가짜 수식 인식 — 픽스처 1쪽 수식 자리(pt → 그림 픽셀)
        src_doc = fitz.open(tf.math_pdf())
        P0 = src_doc[0]
        EQS = sorted(math_eq.page_equations(P0), key=lambda e: (round(e.rect[1] / 30), e.rect[0]))
        PW = P0.rect.width
        calls = {"n": 0}

        def fake_read(img):
            calls["n"] += 1
            s = img.width / PW
            return [{"box": [e.rect[0] * s, e.rect[1] * s, e.rect[2] * s, e.rect[3] * s], "latex": lx, "score": 0.95, "cls": 0}
                    for e, lx in zip(EQS, tf.MATH_LATEX)]
        math_ocr.available = lambda: True
        math_ocr.read = fake_read

        from viewer.study import ocr as study_ocr
        tess = bool(study_ocr.ensure_tesseract().get("ok"))
        if not tess:
            print("SKIP - C·D·E Tesseract 가 없다")
        else:
            # C. build_page
            img_pdf = ROOT / "그림수식.pdf"
            shutil.copy(tf.math_image_pdf(1), img_pdf)
            d = fitz.open(str(img_pdf))
            # 261202-4(§14.26 켜고 끄기): 기본은 끔 — 수식 인식을 부르지 않고 수식 낱말도 없다
            n0 = calls["n"]
            off = study_ocr.build_page(d, 0, lang=study_ocr.default_lang(), dpi=300, force_ocr=True)
            chk(calls["n"] == n0 and not any(math_ocr.is_math_word(w) for w in off["words"]) and off["engine"] == "tesseract",
                "C0 수식 찾기 끔(기본) — 수식 인식을 부르지 않는다", f"calls {calls['n'] - n0} engine {off.get('engine')}")
            res = study_ocr.build_page(d, 0, lang=study_ocr.default_lang(), dpi=300, force_ocr=True, math=True)
            d.close()
            mw = [w for w in res["words"] if math_ocr.is_math_word(w)]
            chk(sorted(w["surface"] for w in mw) == sorted(tf.MATH_LINEAR), "C 수식 낱말이 수식 수만큼·한 줄 글로",
                str([w["surface"] for w in mw]))
            chk(res.get("engine") == "tesseract+math" and "∑_(k=1)^8 a_k" in res.get("text", ""), "C 쪽 글에 수식이 제자리로",
                repr(res.get("text", "")[:200]))

            # D. 변환 — 저장 OCR 없이
            from viewer import convert
            before = set(glob.glob(os.path.join(tempfile.gettempdir(), "polypdf_conv_*")))
            out = convert.run(str(img_pdf), "txt", math_ocr=True)     # 261202-4: 수식 찾기는 켰을 때만(§14.26)
            txt = Path(out).read_text(encoding="utf-8-sig")
            chk(all(flat(x) in flat(txt) for x in tf.MATH_LINEAR) and "첫째" in flat(txt), "D 텍스트 — 그림 쪽도 읽어 수식은 한 줄 글로",
                repr(txt[:200]))
            out = convert.run(str(img_pdf), "hwpx_shape", math_ocr=True)
            z = zipfile.ZipFile(str(out))
            x = "".join(z.read(n).decode("utf-8") for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))
            sc = re.findall(r"<hp:script>([^<]*)</hp:script>", x)
            chk(x.count("<hp:equation") == len(tf.MATH_LINEAR) and any("over" in s for s in sc) and "@@" not in x,
                "D HWPX — 한글 수식 개체", str(sc))
            out = convert.run(str(img_pdf), "docx_shape", math_ocr=True)
            x = zipfile.ZipFile(str(out)).read("word/document.xml").decode("utf-8")
            chk(x.count("<m:oMath") == len(tf.MATH_LINEAR) and "<m:f>" in x and "<m:nary>" in x and "@@" not in x,
                "D Word — Word 수식", str(x.count("<m:oMath")))
            chk(set(glob.glob(os.path.join(tempfile.gettempdir(), "polypdf_conv_*"))) <= before, "D 임시 폴더가 남지 않는다")

            # E. 조각 나눈 스캔
            tiled = ROOT / "조각.pdf"
            shutil.copy(tf.math_image_pdf(3), tiled)
            out = convert.run(str(tiled), "hwpx_shape", math_ocr=True)
            z = zipfile.ZipFile(str(out))
            x = "".join(z.read(n).decode("utf-8") for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n))
            chk("<hp:pic" not in x and x.count("<hp:equation") == len(tf.MATH_LINEAR), "E 조각들이 쪽을 덮으면 바탕 — 그림 없이 글·수식",
                f"pic {x.count('<hp:pic')} eq {x.count('<hp:equation')}")
            from viewer.convert.source import PageSource
            with PageSource(str(tiled)) as ps:
                chk(ps.tables(0) == [], "E 글자층 없는 쪽은 표를 찾지 않는다")

        # F. 묶음
        from viewer import components
        md = ROOT / "mo_src"
        for n in math_ocr.MODEL_FILES:
            (md / n).parent.mkdir(parents=True, exist_ok=True)
            (md / n).write_bytes(b"x" * 16)
        (md / math_ocr.NOTICE).write_text("MIT", encoding="utf-8")
        chk(components.check_math(md), "F check_math — 모델 파일과 NOTICE")
        arc = ROOT / "b.zip"
        with zipfile.ZipFile(arc, "w") as zf:
            for p in md.rglob("*"):
                if p.is_file():
                    zf.write(p, p.relative_to(md).as_posix())
        good = hashlib.sha256(arc.read_bytes()).hexdigest()
        dest = ROOT / "stage" / "mathocr"
        ok1, _m = components.stage_math(str(arc), str(dest), sha256="0" * 64)
        chk(not ok1 and not dest.exists(), "F 해시가 다르면 아무것도 쓰지 않는다")
        ok2, _m = components.stage_math(str(arc), str(dest), sha256=good)
        chk(ok2 and components.check_math(dest), "F 해시가 맞으면 풀어 둔다")
        chk(components.bundle_math(str(md), str(ROOT / "dist" / "mathocr")) == 0 and
            components.bundle_math(str(ROOT / "없음"), str(ROOT / "dist2")) == 3, "F bundle_math — 복사·원본 없음 3")
        chk(bool(math_ocr.MATH_SHA256) and len(math_ocr.MATH_SHA256) == 64 and math_ocr.MATH_BYTES > 0, "F 고정 SHA-256 이 박혀 있다")

        # G. 실제 자식(모델이 있으면)
        import importlib
        importlib.reload(math_ocr)
        if math_ocr.available():
            doc = fitz.open()
            pg = doc.new_page(width=300, height=120)
            pg.insert_text((40, 70), "x", fontname="tiro", fontsize=40)
            pg.insert_text((62, 50), "2", fontname="tiro", fontsize=24)
            pg.insert_text((85, 70), "+ 1 = 5", fontname="tiro", fontsize=40)
            pix = pg.get_pixmap(dpi=300)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            got = math_ocr.read(img)
            math_ocr.close()
            chk(got is not None, "G 실제 자식 프로세스가 답한다", str(got))
            if got:
                chk(any("x" in f["latex"] for f in got), "G 찾은 수식을 LaTeX 로 읽는다", str(got))
        else:
            print("SKIP - G 수식 OCR 모델·onnxruntime 이 없다(public/mathocr)")
finally:
    shutil.rmtree(ROOT, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
