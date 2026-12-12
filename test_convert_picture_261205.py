# -*- coding: utf-8 -*-
"""형식 변환 SOT §1.8: 그림은 원문 그대로 · 표는 표(기본)/그림 · 번역은 '표 안 글도 번역' · 왼쪽 목록 문서 → 문서 번역 → 이미지.

사용자 지시(2026-12-05): "#변환 * 변환시 그림은 원문의 그림을 그대로 들어가도록 해. 표는 표로할지(기본), 그림으로할 지 선택하도록 해.
(변역도 마찬가지이며, 번역은 표도 번역할지 선택하도록 해) * '문서 번역' -> '문서' 아래로 이동"
결정: 사진은 원본·도표는 한 장 · 표 선택은 문서·문서 번역 공통 하나·마지막 값 기억 · '표 안 글도 번역' 처음 켬·기억, 표 = 그림이면 흐리게.
픽스처 `test_fixtures.pictures_pdf()` — 제목 없는 사진(원본 JPEG `picture_jpeg()`), 선으로 그린 막대 그래프(눈금 글 `Q1`… `Zk`),
제목 `Table 1. Measured values` 가 붙은 줄 친 표.
  A  Word 원본 모양 — 사진은 원본 JPEG 바이트 그대로(pdf2docx 고침 12), 막대 그래프는 그림 한 장(눈금 글이 본문 글로 나오지 않음)
  B  Word 원본 모양·표 = 그림 — 표(`w:tbl`)가 없고 그림이 하나 늘며, 표 제목은 그 그림의 캡션(SEQ Table)
  C  HWPX 원본 모양 — 표 = 표면 `hp:tbl`·캡션 자동 번호 TABLE, 표 = 그림이면 `hp:tbl` 없이 그림 + 캡션 번호는 글(한글은 개체 종류로 센다).
     PowerPoint 표 = 그림이면 표 도형 없음
  D  문서 번역(내부 엔진 대역) — 텍스트 창이 그림으로 인식하지 않은 제목 없는 사진도 원본 JPEG 그대로, 표는 표(칸 글 번역)
  E  변환 창 — 왼쪽 차례 문서·문서 번역·이미지, '표' 줄은 문서·번역 형식에서 보이고 Excel·텍스트·이미지에서 숨김·MS Word 모듈은 흐림,
     '표 안 글도 번역' 은 표 = 그림이면 흐림, [변환] 이 값을 `convert_table` 에 남기고 다음 창이 그 값으로 연다
**수정 전 코드로 A~E 실패.**
"""
import os, re, sys, threading, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_picture_%d" % os.getpid())
import test_fixtures
from viewer import convert

fails = []
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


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


def conv(src, key, out_dir, **kw):
    try:
        return in_thread(lambda: convert.run(src, key, None, out_dir=out_dir, **kw))
    except TypeError as e:                  # 수정 전 코드 — table= 를 모른다
        chk(False, "%s 변환이 table 값을 받는다" % key, repr(e))
        return None


def media(path):
    z = zipfile.ZipFile(path)
    return {n: z.read(n) for n in z.namelist() if "/media/" in n or n.startswith("BinData/")}


def docx_info(path):
    from lxml import etree
    root = etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    text = "".join(x.text or "" for x in root.iter(W + "t"))
    tbls = sum(1 for _ in root.iter(W + "tbl"))
    pics = sum(1 for _ in root.iter(W + "drawing"))
    ins = " ".join(x.text or "" for x in root.iter(W + "instrText"))
    return text, tbls, pics, ins


def hwpx_info(path):
    from lxml import etree
    z = zipfile.ZipFile(path)
    tbls = pics = 0
    nums = []
    for n in sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n)):
        root = etree.fromstring(z.read(n))
        tbls += sum(1 for _ in root.iter(HP + "tbl"))
        pics += sum(1 for _ in root.iter(HP + "pic"))
        for c in root.iter(HP + "caption"):
            txt = ""
            for e in c.iter():
                if e.tag == HP + "t":
                    txt += e.text or ""
                elif e.tag == HP + "autoNum":
                    txt += "<%s>" % e.get("numType")
            nums.append(txt)
    return tbls, pics, nums


def check_word(src, out):
    jpg = test_fixtures.picture_jpeg()
    dst = conv(src, "docx_shape", os.path.join(out, "w_tab"))
    if dst is None:
        return
    m = media(dst)
    chk(any(v == jpg for v in m.values()), "A Word 원본 모양 — 사진은 원본 JPEG 바이트 그대로", str({k: len(v) for k, v in m.items()}))
    text, tbls, pics, _ins = docx_info(dst)
    chk("Zk" not in text and "Q3" not in text, "A Word — 막대 그래프 눈금 글은 그림 안(본문 글로 나오지 않음)", text[:200])
    chk(tbls == 1 and pics == 2, "A Word — 표 1·그림 2(사진·그래프 한 장)", str((tbls, pics)))
    dst2 = conv(src, "docx_shape", os.path.join(out, "w_img"), table={"mode": "image"})
    if dst2 is None:
        return
    text2, tbls2, pics2, ins2 = docx_info(dst2)
    chk(tbls2 == 0 and pics2 == 3, "B Word 표 = 그림 — 표 없고 그림 3", str((tbls2, pics2)))
    chk("Density" not in text2 and "SEQ Table" in ins2, "B Word 표 = 그림 — 칸 글은 그림 안, 표 제목은 그 그림의 캡션", text2[:200] + " | " + ins2)


def check_hwpx_pptx(src, out):
    dst = conv(src, "hwpx_shape", os.path.join(out, "h_tab"))
    dst2 = conv(src, "hwpx_shape", os.path.join(out, "h_img"), table={"mode": "image"})
    if dst is None or dst2 is None:
        return
    t1, p1, n1 = hwpx_info(dst)
    t2, p2, n2 = hwpx_info(dst2)
    chk(t1 == 1 and p1 == 2, "C HWPX 표 = 표 — 표 1·그림 2", str((t1, p1)))
    chk(t1 == 1 and n1 == ["Table <TABLE>. Measured values"], "C HWPX 표 = 표 — 표 캡션 자동 번호(TABLE)", str(n1))
    # 한글은 캡션 번호를 개체 종류로 센다 — 그림으로 넣은 표에 TABLE 자동 번호를 두면 그림 차례(3)가 찍혔다(한글 2022 대조)
    chk(t2 == 0 and p2 == 3 and n2 == ["Table 1. Measured values"], "C HWPX 표 = 그림 — 표 없이 그림 3, 표 제목 캡션 번호는 글(1)",
        str((t2, p2, n2)))
    chk(any(v == test_fixtures.picture_jpeg() for v in media(dst).values()), "C HWPX — 사진은 원본 JPEG 바이트")
    pp = conv(src, "pptx_shape", os.path.join(out, "p_img"), table={"mode": "image"})
    if pp is None:
        return
    from pptx import Presentation
    shapes = list(Presentation(pp).slides[0].shapes)
    chk(not any(s.has_table for s in shapes) and sum(1 for s in shapes if s.shape_type == 13) == 3,
        "C PowerPoint 표 = 그림 — 표 도형 없이 그림 3", str([s.shape_type for s in shapes]))


class FakeEngine:
    def __init__(self, *a, **k):
        self.remember = False
        self.memory = None

    def translate_text(self, text, pair, terms=()):
        return "[KO] " + text

    def unload(self):
        pass


def check_translate(src, out):
    from viewer.study import offline_mt as mt
    real = mt.Engine
    mt.Engine = FakeEngine
    try:
        dst = conv(src, "tr_docx", os.path.join(out, "t"), translate={"engine": "internal"})
        dsth = conv(src, "tr_hwpx", os.path.join(out, "th"), translate={"engine": "internal"})
    finally:
        mt.Engine = real
    if dst is None or dsth is None:
        return
    jpg = test_fixtures.picture_jpeg()
    chk(any(v == jpg for v in media(dst).values()), "D 번역 Word — 제목 없는 사진도 원본 JPEG 그대로",
        str({k: len(v) for k, v in media(dst).items()}))
    from docx import Document
    d = Document(dst)
    cells = [c.text for tb in d.tables for row in tb.rows for c in row.cells]
    chk(len(d.tables) == 1 and "[KO] Density" in cells, "D 번역 Word — 표는 표, 칸 글도 번역", str(cells))
    paras = " ".join(p.text for p in d.paragraphs)
    chk("Zk" not in paras and "Q3" not in paras, "D 번역 Word — 따로 넣은 도표 안 눈금 글은 글 줄로 나오지 않음", paras[:300])
    chk(any(v == jpg for v in media(dsth).values()) and hwpx_info(dsth)[0] == 1, "D 번역 HWPX — 사진 원본·표는 표")


def check_dialog(src):
    from PyQt6.QtWidgets import QWidget
    from viewer.widgets.convert_dialog import ConvertDialog
    prefs = {}
    try:
        dlg = ConvertDialog(None, files=[src], page_count=1, ext_ai=(False, ""), table_prefs=prefs)
    except TypeError as e:
        chk(False, "E 변환 창이 표 값을 받는다", repr(e))
        return
    dlg.show(); app.processEvents()
    names = [dlg.lst_groups.item(i).text() for i in range(dlg.lst_groups.count())]
    chk(names == ["문서", "문서 번역", "이미지"], "E 왼쪽 차례 문서·문서 번역·이미지", str(names))
    row = dlg.findChild(QWidget, "convert_table_row")
    chk(row is not None and row.isVisible() and dlg.rb_table["table"].isChecked(), "E 문서 형식 — '표' 줄이 보이고 처음 값 '표'")
    if row is None:
        return
    for key, shown, on in (("xlsx", False, False), ("txt", False, False), ("docx_word", True, False), ("hwpx_edit", True, True)):
        b = dlg._fmt_btn[key]
        for b_ in dlg._fmt_btn.values():         # 261211-42: 형식은 체크박스 — 그 형식 하나만 체크
            b_.setChecked(False)
        b.setEnabled(True); b.setChecked(True); app.processEvents()
        chk(row.isVisible() == shown and row.isEnabled() == on, "E %s — 표 줄 보임 %s·쓸 수 %s" % (key, shown, on),
            str((row.isVisible(), row.isEnabled())))
    dlg.lst_groups.setCurrentRow(2); app.processEvents()
    chk(not row.isVisible(), "E 이미지 — 표 줄 숨김")
    dlg.lst_groups.setCurrentRow(1); app.processEvents()
    chk(row.isVisible() and row.isEnabled() and dlg.chk_tr_table.isVisible() and dlg.chk_tr_table.isChecked(),
        "E 문서 번역 — 표 줄(같은 값)·'표 안 글도 번역' 처음 켬")
    dlg.rb_table["image"].click(); app.processEvents()
    chk(not dlg.chk_tr_table.isEnabled(), "E 표 = 그림이면 '표 안 글도 번역' 흐림")
    dlg.rb_table["table"].click(); dlg.chk_tr_table.setChecked(False); dlg.rb_table["image"].click(); app.processEvents()
    dlg._accept()
    chk(prefs == {"mode": "image", "translate": False}, "E [변환] 이 값을 기억(convert_table)", str(prefs))
    dlg2 = ConvertDialog(None, files=[src], page_count=1, ext_ai=(False, ""), table_prefs=prefs)
    chk(dlg2.rb_table["image"].isChecked() and not dlg2.chk_tr_table.isChecked(), "E 다음 창은 기억한 값으로 연다")
    dlg2.close()
    import viewer.convert as C
    chk(C.table_opts(None) == {"mode": "table", "translate": True} and C.table_opts({"mode": "x"})["mode"] == "table",
        "E 처음 값 — 표·표 안 글도 번역 켬")


def main():
    import tempfile
    src = test_fixtures.pictures_pdf()
    out = tempfile.mkdtemp(prefix="polypdf_pic_")
    check_dialog(src)
    check_word(src, out)
    check_hwpx_pptx(src, out)
    check_translate(src, out)
    print("RESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
    if fails:
        print("=== FAILURE (%d) ===" % len(fails))
        for f in fails:
            print(" -", f)
    return 1 if fails else 0


if __name__ == "__main__":
    _rc = main()
    sys.stdout.flush(); os._exit(_rc)
