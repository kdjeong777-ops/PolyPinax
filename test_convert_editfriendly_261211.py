# -*- coding: utf-8 -*-
"""형식 변환 SOT §1.9·§2.1·§2.3 (261211-42): 여러 형식 한 번에 · 이름 꼬리 · 편집 쉽게(여백·글자 크기·스타일·색·그림).

사용자 지시(2026-12-11): 변환 형식을 체크박스로 여러 형식 한 번에(파일명 끝 '_줄잇기' 등), 줄잇기 등을 편집하기 쉽게 —
원본 여백·머리말·꼬리말 여백, '한 줄로 입력' 쓰지 않기, 글자 크기 유지(필요하면 자간), 제목·캡션·표 내용 스타일,
본문 색 그대로, 그림(책 표지 포함)은 그림으로.
결정: Ⓐ 체크 기억·방식 있는 형식은 늘 꼬리 Ⓑ 원본 모양·줄잇기 모두 Ⓒ 스타일은 실제 모양·책갈피 없으면 번호 제목·크기 줄임 없앰
Ⓓ 되풀이 안 되는 큰 그림은 본문 그림(글 뒤로).

픽스처(이 검사가 만든다 — 업무 파일 없음): 표지 1쪽(쪽을 덮는 그림 + 제목 글) + 본문 3쪽(머리말·꼬리말, 쪽 가장자리 테두리 선,
본문 글 왼쪽 72 pt, `1 Introduction`(14 pt 굵게)·`1.1 Background`(12 pt 굵게) 번호 제목, 10 pt 본문 + 10.2 pt 조각, 빨간 줄 하나) + 글이 짧은 마지막 쪽. 책갈피 없음.
  A  이름 — `out_stem`: 원본 모양 `_원본모양`·줄잇기 `_줄잇기`·MS Word `_MSWord`, PowerPoint·Excel·텍스트는 꼬리 없음
  B  변환 창 — 문서 형식이 체크박스(둘 이상 체크), `format_keys()` 가 체크한 것 모두, [변환] 이 `convert_formats` 에 기억, 다음 창이 그대로
  C  HWPX(원본 모양·줄잇기) — 왼쪽 여백 ≈ 본문 글 자리(테두리 선 아님), 글이 짧은 쪽도 오른쪽 여백 그대로, 위 여백 = 머리말 위끝·머리말 길이는 본문 첫 줄까지,
     '한 줄로 입력'(SQUEEZE) 없음, 10.2 pt → 10 pt(크기 맞춤), 빨간 글자 모양, `본문`·`개요 1`·`개요 2` 스타일과 그 문단,
     표지 그림은 글 뒤로(BEHIND_TEXT)
  D  Word 원본 모양·줄잇기 — 쪽 여백 왼쪽 ≈ 72 pt(테두리 20 pt 아님), 아래 여백 > 20 pt, 글이 짧은 쪽도 오른쪽·아래 여백이 커지지 않음, 10.2 pt 조각은 크기 10(장평 없음),
     빨간 런, `PolyBody` 스타일(실제 글자 모양)·`Heading1`·`Heading2` 문단, 본문 런의 같은 직접 서식이 걷힘
  E  PowerPoint — 빨간 글상자
  F  쪽 맞춤 — 글자 크기를 줄이지 않는다(`fit_plan` scale 1)
**수정 전 코드로 A~F 실패.**
"""
import os, re, sys, tempfile, threading, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_editfriendly_%d" % os.getpid())
from viewer import convert

fails = []
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
HH = "{http://www.hancom.co.kr/hwpml/2011/head}"
RED = (0.8, 0.0, 0.0)
BODY_X = 72.0
HEAD_Y = 40.0


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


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


def build_pdf(dst):
    import fitz
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)            # 표지 — 쪽을 덮는 그림 한 장 + 제목 글
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 80), 0)
    pix.set_rect(pix.irect, (40, 90, 160))
    pg.insert_image(fitz.Rect(0, 0, 595, 842), stream=pix.tobytes("png"))
    pg.insert_text((90, 300), "Cover Title Of The Report", fontsize=28, color=(1, 1, 1))
    words = ("The pavement layer was measured at several stations and the results are summarised in the following "
             "paragraphs with notes on method and accuracy for each section of the road ").split()
    for i in range(3):
        pg = doc.new_page(width=595, height=842)
        pg.draw_rect(fitz.Rect(20, 20, 575, 822), color=(0, 0, 0), width=0.8)    # 쪽 가장자리 테두리(여백 판정에 넣지 않는다)
        pg.insert_text((BODY_X, HEAD_Y + 9), "EDIT FRIENDLY REPORT HEADER", fontsize=9)
        pg.insert_text((290, 812), f"- {i + 1} -", fontsize=9)
        y = 110.0
        if i == 0:
            pg.insert_text((BODY_X, y), "1 Introduction", fontsize=14, fontname="hebo")
            y += 26
            pg.insert_text((BODY_X, y), "1.1 Background", fontsize=12, fontname="hebo")
            y += 22
        for k in range(30):
            line = " ".join(words[(k * 3 + j) % len(words)] for j in range(13))
            size = 10.2 if k % 5 == 2 else 10.0
            color = RED if (i == 0 and k == 4) else (0, 0, 0)
            pg.insert_text((BODY_X, y), line, fontsize=size, color=color)
            y += 14
            if y > 770:
                break
    pg = doc.new_page(width=595, height=842)            # 글이 짧은 마지막 쪽 — 오른쪽·아래 여백을 키우지 않는다(§1.9 ①)
    pg.insert_text((BODY_X, HEAD_Y + 9), "EDIT FRIENDLY REPORT HEADER", fontsize=9)
    pg.insert_text((290, 812), "- 4 -", fontsize=9)
    pg.insert_text((BODY_X, 110), "Short closing note.", fontsize=10)
    doc.save(dst)
    doc.close()


def check_names(src):
    exp = {"docx_shape": "_원본모양", "docx_edit": "_줄잇기", "docx_word": "_MSWord",
           "hwpx_shape": "_원본모양", "hwpx_edit": "_줄잇기"}
    base = os.path.splitext(os.path.basename(src))[0]
    for key, tail in exp.items():
        try:
            got = convert.out_stem(src, key)
        except AttributeError as e:
            chk(False, "A out_stem 이 있다", repr(e))
            return
        chk(got == base + tail, "A %s → 꼬리 %s" % (key, tail), got)
    for key in ("pptx_shape", "xlsx", "txt"):
        chk(convert.out_stem(src, key) == base, "A %s 꼬리 없음" % key)
    chk(convert.out_path(src, "docx_edit").name == base + "_줄잇기.docx", "A out_path 도 꼬리")


def check_dialog(src):
    from PyQt6.QtWidgets import QCheckBox
    from viewer.widgets.convert_dialog import ConvertDialog
    prefs = {}
    try:
        dlg = ConvertDialog(None, files=[src], page_count=4, ext_ai=(False, ""), fmt_prefs=prefs)
    except TypeError as e:
        chk(False, "B 변환 창이 형식 기억(fmt_prefs)을 받는다", repr(e))
        return
    dlg.show(); app.processEvents()
    b1, b2 = dlg._fmt_btn["docx_edit"], dlg._fmt_btn["hwpx_shape"]
    chk(isinstance(b1, QCheckBox), "B 문서 형식은 체크박스", type(b1).__name__)
    for b in dlg._fmt_btn.values():
        b.setChecked(False)
    b1.setChecked(True); b2.setChecked(True); app.processEvents()
    chk(b1.isChecked() and b2.isChecked(), "B 둘을 함께 체크")
    keys = dlg.format_keys() if hasattr(dlg, "format_keys") else []
    chk(set(keys) == {"docx_edit", "hwpx_shape"}, "B format_keys = 체크한 것 모두", str(keys))
    dlg._accept()
    chk(set(prefs.get("keys", ())) == {"docx_edit", "hwpx_shape"}, "B [변환] 이 convert_formats 에 기억", str(prefs))
    dlg2 = ConvertDialog(None, files=[src], page_count=4, ext_ai=(False, ""), fmt_prefs=prefs)
    chk(set(dlg2.format_keys()) == {"docx_edit", "hwpx_shape"}, "B 다음 창이 기억한 형식으로 연다", str(dlg2.format_keys()))
    dlg2.close()


def conv(src, key, out):
    return in_thread(lambda: convert.run(src, key, None, out_dir=out))


def hwpx_parts(path):
    from lxml import etree
    z = zipfile.ZipFile(path)
    head = etree.fromstring(z.read("Contents/header.xml"))
    secs = [etree.fromstring(z.read(n)) for n in sorted(z.namelist()) if re.match(r"Contents/section\d+\.xml$", n)]
    return head, secs


def check_hwpx(src, out):
    from viewer.convert.hwpx_writer import HWPUNIT_PER_PT
    for key in ("hwpx_shape", "hwpx_edit"):
        dst = conv(src, key, out)
        head, secs = hwpx_parts(dst)
        margins = [m for s in secs for m in s.iter(HP + "margin")]
        body = margins[1:] if len(margins) > 1 else margins     # 첫 구역 = 표지
        left = [int(m.get("left")) / HWPUNIT_PER_PT for m in body]
        chk(left and all(BODY_X - 4 <= v <= BODY_X + 1 for v in left), "C %s 왼쪽 여백 ≈ 본문 글 자리(테두리 아님)" % key, str(left))
        right = [int(m.get("right")) / HWPUNIT_PER_PT for m in body]
        chk(right and max(right) <= BODY_X * 1.5 + 1, "C %s 글이 짧은 쪽도 오른쪽 여백이 커지지 않는다" % key, str(right))
        tops = [int(m.get("top")) / HWPUNIT_PER_PT for m in body]
        hl = [int(m.get("header")) / HWPUNIT_PER_PT for m in body]
        chk(tops and all(HEAD_Y - 4 <= v <= HEAD_Y + 2 for v in tops), "C %s 위 여백 = 머리말 위끝" % key, str(tops))
        chk(hl and all(t + h >= 95 for t, h in zip(tops, hl)), "C %s 머리말 길이는 본문 첫 줄까지" % key, str(list(zip(tops, hl))))
        wraps = {e.get("lineWrap") for e in head.iter(HH + "breakSetting")}
        chk("SQUEEZE" not in wraps, "C %s '한 줄로 입력'(SQUEEZE) 없음" % key, str(wraps))
        chars = {e.get("id"): e for e in head.iter(HH + "charPr")}
        used = {r.get("charPrIDRef") for s in secs for r in s.iter(HP + "run")}
        heights = {int(chars[c].get("height")) for c in used if c in chars}
        chk(1020 not in heights and 1000 in heights, "C %s 10.2 pt 조각은 10 pt 로(크기 맞춤)" % key, str(sorted(heights)))
        colors = {chars[c].get("textColor", "").upper() for c in used if c in chars}
        chk("#CC0000" in colors, "C %s 빨간 글자 모양" % key, str(colors))
        styles = {e.get("id"): e.get("name") for e in head.iter(HH + "style")}
        pst = {}
        for s in secs:
            for p in s.iter(HP + "p"):
                t = "".join(x.text or "" for x in p.iter(HP + "t")).strip()
                if t:
                    pst.setdefault(styles.get(p.get("styleIDRef"), "?"), []).append(t)
        intro = [n for n, ts in pst.items() if any(t.startswith("1 Introduction") for t in ts)]
        back = [n for n, ts in pst.items() if any(t.startswith("1.1 Background") for t in ts)]
        chk(intro == ["개요 1"] and back == ["개요 2"], "C %s 번호 제목 → 개요 1·개요 2" % key, str((intro, back)))
        chk("본문" in pst and any("pavement" in t for t in pst["본문"]), "C %s 본문 문단은 '본문' 스타일" % key, str(list(pst)))
        wrapv = [e.get("textWrap") for s in secs[:1] for e in s.iter(HP + "pic")]
        chk("BEHIND_TEXT" in wrapv, "C %s 표지 그림은 글 뒤로" % key, str(wrapv))


def check_word(src, out):
    from lxml import etree
    for key in ("docx_shape", "docx_edit"):
        dst = conv(src, key, out)
        z = zipfile.ZipFile(dst)
        root = etree.fromstring(z.read("word/document.xml"))
        sty = etree.fromstring(z.read("word/styles.xml"))
        pgm = [m for m in root.iter(W + "pgMar")]
        lefts = [int(m.get(W + "left")) / 20.0 for m in pgm]
        bots = [int(m.get(W + "bottom")) / 20.0 for m in pgm]
        body = lefts[1:] or lefts
        chk(body and max(body) >= BODY_X - 4 and min(body) >= 40, "D %s 쪽 여백 왼쪽 ≈ 본문 글 자리(테두리 20 pt 아님)" % key, str(lefts))
        chk(bots and max(bots[1:] or bots) > 20.5, "D %s 아래 여백이 20 pt 로 내려가지 않는다" % key, str(bots))
        rights = [int(m.get(W + "right")) / 20.0 for m in pgm][1:]
        chk(rights and max(rights) <= BODY_X * 1.5 + 1 and max(bots[1:] or bots) <= 200,
            "D %s 글이 짧은 쪽도 오른쪽·아래 여백이 커지지 않는다" % key, str((rights, bots)))
        szs, scaled, red = set(), 0, False
        for r in root.iter(W + "r"):
            rpr = r.find(W + "rPr")
            if rpr is None:
                continue
            s = rpr.find(W + "sz")
            if s is not None:
                szs.add(s.get(W + "val"))
            if rpr.find(W + "w") is not None:
                scaled += 1
            c = rpr.find(W + "color")
            if c is not None and (c.get(W + "val") or "").upper() == "CC0000":
                red = True
        chk("21" not in szs and "20.5" not in szs and scaled == 0, "D %s 10.2 pt 는 크기 10(장평 없음)" % key, str((szs, scaled)))
        chk(red, "D %s 빨간 런" % key)
        body_st = next((s for s in sty.iter(W + "style") if s.get(W + "styleId") == "PolyBody"), None)
        bsz = body_st.find(W + "rPr/" + W + "sz") if body_st is not None else None
        chk(bsz is not None and bsz.get(W + "val") == "20", "D %s 'PolyBody'(본문) 스타일에 실제 글자 크기 10 pt" % key)
        pst = {}
        for p in root.iter(W + "p"):
            t = "".join(x.text or "" for x in p.iter(W + "t")).strip()
            ps = p.find(W + "pPr/" + W + "pStyle")
            if t:
                pst.setdefault(ps.get(W + "val") if ps is not None else "", []).append(t)
        intro = [n for n, ts in pst.items() if any(t.startswith("1 Introduction") for t in ts)]
        back = [n for n, ts in pst.items() if any(t.startswith("1.1 Background") for t in ts)]
        chk(intro == ["Heading1"] and back == ["Heading2"], "D %s 번호 제목 → Heading1·Heading2" % key, str((intro, back)))
        plain = 0
        for p in root.iter(W + "p"):
            ps = p.find(W + "pPr/" + W + "pStyle")
            if ps is not None and ps.get(W + "val") == "PolyBody":
                for r in p.iter(W + "r"):
                    rpr = r.find(W + "rPr")
                    if rpr is None or rpr.find(W + "sz") is None:
                        plain += 1
        chk(plain > 10, "D %s 본문 런의 같은 직접 서식(크기)이 걷힘" % key, str(plain))


def check_pptx(src, out):
    from pptx import Presentation
    dst = conv(src, "pptx_shape", out)
    red = False
    for slide in Presentation(str(dst)).slides:
        for sh in slide.shapes:
            if not sh.has_text_frame:
                continue
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    try:
                        if r.font.color and r.font.color.type is not None and str(r.font.color.rgb).upper() == "CC0000":
                            red = True
                    except Exception:
                        pass
    chk(red, "E PowerPoint 빨간 글상자")


def check_fit():
    from viewer.convert import layout
    p = layout.fit_plan(1500, 2, 450, 12, 18)
    chk(p["scale"] == 1.0, "F 쪽 맞춤이 글자 크기를 줄이지 않는다", str(p))


def main():
    out = tempfile.mkdtemp(prefix="polypdf_editfriendly_")
    src = os.path.join(out, "editfriendly.pdf")
    build_pdf(src)
    check_names(src)
    check_dialog(src)
    check_fit()
    check_hwpx(src, out)
    check_word(src, out)
    check_pptx(src, out)
    print("RESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
    if fails:
        print("=== FAILURE (%d) ===" % len(fails))
        for f in fails:
            print(" -", f)
    return 1 if fails else 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush(); os._exit(_rc)
