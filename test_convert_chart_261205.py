# -*- coding: utf-8 -*-
"""형식 변환 SOT §1.8 (261205-51): 도표는 글자까지 통째로 그림 한 장 · 표와 그림의 구분 · '표 넣기 (실제 표 / 캡처)'.

사용자 지시(2026-12-05): "#변환 * (그림1)선택창에서 표 그림 선택을 이해하기 어려워 * 표넣기 (실제표/캡쳐) 으로 수정해
* (그림2) 대부분의 그림을 캡쳐하여 넣지 않고, 그림부분과 글자 부분을 분할하여 넣었어. 그림은 글자 포함하여 해당 영역을 그대로 캡쳐해서 넣어.
(혹시 표하고 헷갈린 것이면 표와 그림의 구분을 다시 확실히 해)"
원인(실제 막대 그래프 쪽): ① 눈금 숫자 줄·범례 줄이 '긴 글 줄'(FIG_TEXT_LINES)로, 이름표 합이 FIG_MAX_CHARS 를 넘어 글 상자로 빠짐
② 격자선 칸에 값 글이 든 그래프는 pdfplumber 가 표로 잡아 그 선 묶음이 그림 후보에서 빠짐 — 둘 다 Word 에서 엔진이 막대를 표 칸 배경으로,
글자를 글로 쪼갰다. 픽스처 `test_fixtures.charts_pdf()` 가 두 꼴과 진짜 표·테두리 친 번호 문단을 갖는다.
  A  판정 — 1쪽 그래프(①)·2쪽 그래프(②)가 도표, 3쪽 흐름도(글 든 상자 다섯 — 상자 글이 글 상자 걸러내기에 걸리던 꼴)가 그림 한 장, 축 제목·항목 이름까지 한 영역. 2쪽 진짜 표·1쪽 등급 표(칸마다 같은 간격 숫자)는 표, 테두리 친 번호 문단은 도표 아님
  B  Word 원본 모양·줄잇기 — 그래프 글자(축 제목·범례·항목 이름)가 본문에도 표에도 없고 그림 3(흐름도 포함), 표는 진짜 표 2(등급 표 포함), 번호 문단은 글
  C  HWPX 원본 모양 — 같은 판정(표 2·그림 3, 그래프·흐름도 글자 없음)
  D  문서 번역 Word — 그래프 글자는 글 줄로 나오지 않고 그림 3·표 2, 번호 문단은 번역 글
  E  변환 창 — '표 넣기' 줄, 고르기 '실제 표'·'캡처'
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
QCoreApplication.setApplicationName("polypdf_convert_chart_%d" % os.getpid())
import test_fixtures
from viewer import convert

fails = []
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
CHART_WORDS = ("Laboratory", "Polymer", "PG+6", "Lane 12", "factorial", "hose diameter")   # 그래프·흐름도 안·곁 글자(축 제목·항목 이름·범례·상자 글)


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
    return in_thread(lambda: convert.run(src, key, None, out_dir=out_dir, **kw))


def leaked(text):
    return [w for w in CHART_WORDS if w in text]


def docx_info(path):
    """(글, 표 수, 그림 수). 표는 서로 다른 칸 글이 둘 이상인 것만 센다 — 엔진(pdf2docx)은 테두리 친 문단·쪽 틀(옆 탭)을
    글 한 칸짜리 틀(표)로 만든다(종전 그대로, 글은 글)."""
    from lxml import etree
    root = etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    text = " ".join(x.text or "" for x in root.iter(W + "t"))

    def cell_texts(t):
        return {"".join(x.text or "" for x in tc.iter(W + "t")).strip() for tc in t.iter(W + "tc")} - {""}
    tbls = sum(1 for t in root.iter(W + "tbl") if len(cell_texts(t)) > 1)
    pics = sum(1 for _ in root.iter(W + "drawing"))
    return text, tbls, pics


def hwpx_info(path):
    from lxml import etree
    z = zipfile.ZipFile(path)
    text, tbls, pics = "", 0, 0
    for n in sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n)):
        root = etree.fromstring(z.read(n))
        tbls += sum(1 for _ in root.iter(HP + "tbl"))
        pics += sum(1 for _ in root.iter(HP + "pic"))
        text += " ".join(x.text or "" for x in root.iter(HP + "t"))
    return text, tbls, pics


def check_judge(src):
    from viewer.convert import layout
    from viewer.convert.source import PageSource
    with PageSource(src) as ps:
        figs = []
        for pg in range(5):
            figs.append([tuple(f) for f, kind in layout.flat_regions(ps, pg) if kind == "figure"])
        t2 = ps.tables(1)
        chk(len(figs[0]) == 1, "A 1쪽 그래프(눈금 줄·범례 줄·이름표 많음)가 도표", str(figs[0]))
        if figs[0]:
            f = figs[0][0]
            # 축 제목(세로 글, 왼쪽)·항목 이름(아래)까지 — 틀은 x 130~540, y 110~330
            chk(f[0] < 100 and f[3] > 336, "A 1쪽 도표 영역에 축 제목·항목 이름까지", str(f))
        chk(len(figs[1]) == 1, "A 2쪽 그래프(격자 칸에 값 글 — 표로 잡히던 꼴)가 도표", str(figs[1]))
        chk(len(figs[2]) == 1 and figs[2][0][0] <= 61 and figs[2][0][2] >= 559, "A 3쪽 흐름도(글 든 상자 다섯)가 그림 한 장", str(figs[2]))
        chk(len(figs[3]) == 1 and figs[3][0][3] < 370 and figs[3][0][1] > 85,
            "A 4쪽 제목 줄까지 두른 그림 틀 — 그래프만 한 장(제목은 글)", str(figs[3]))
        chk(len(figs[4]) == 1 and figs[4][0][2] < 560 and figs[4][0][1] > 115 and figs[4][0][3] < 395,
            "A 5쪽 쪽 틀 안 격자 칸 값 그래프가 도표 한 장(옆 탭·본문·제목 빼고)", str(figs[4]))
        chk(len(t2) == 1 and t2[0][0][1] >= 390, "A 2쪽 표는 진짜 표 하나뿐(그래프는 표가 아님)", str([b for b, _ in t2]))
        chk(not any(f[1] >= 395 and f[3] <= 495 for f in figs[0]), "A 테두리 친 번호 문단은 도표가 아님", str(figs[0]))
        t1 = ps.tables(0)
        chk(len(t1) == 1 and t1[0][0][1] >= 560 and not any(f[3] > 540 for f in figs[0]),
            "A 같은 간격 숫자가 칸마다 든 등급 표는 표(칸 선이 숫자 사이를 지나 눈금이 아님)", str(([b for b, _ in t1], figs[0])))


def check_word(src, out):
    for key in ("docx_shape", "docx_edit"):
        dst = conv(src, key, os.path.join(out, key))
        text, tbls, pics = docx_info(dst)
        chk(not leaked(text), "B Word %s — 그래프 글자가 본문·표에 없음(그림 안)" % key, str(leaked(text)))
        chk(tbls == 2 and pics == 5, "B Word %s — 진짜 표 2·그림 5(그래프 넷·흐름도)" % key, str((tbls, pics)))
        chk("Prepare the specimens" in text and "Rut Depth, mm" in text and "-28" in text and "Stiffness" in text,
            "B Word %s — 번호 문단·표 칸 글은 글" % key)


def check_hwpx(src, out):
    dst = conv(src, "hwpx_shape", os.path.join(out, "h"))
    text, tbls, pics = hwpx_info(dst)
    chk(not leaked(text) and tbls == 2 and pics == 5, "C HWPX — 그래프·흐름도 글자 없음·표 2·그림 5", str((leaked(text), tbls, pics)))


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
    finally:
        mt.Engine = real
    from docx import Document
    d = Document(dst)
    paras = " ".join(p.text for p in d.paragraphs)
    _text, tbls, pics = docx_info(dst)
    chk(not leaked(paras), "D 문서 번역 — 그래프 글자가 글 줄로 나오지 않음", str(leaked(paras)))
    chk(tbls == 2 and pics == 5, "D 문서 번역 — 표 2·그림 5", str((tbls, pics)))
    chk("[KO] 1 Prepare" in paras or "[KO] Prepare" in paras, "D 문서 번역 — 번호 문단은 번역 글", paras[:300])


def check_dialog(src):
    from viewer.widgets.convert_dialog import ConvertDialog
    dlg = ConvertDialog(None, files=[src], page_count=2, ext_ai=(False, ""), table_prefs={})
    dlg.show(); app.processEvents()
    chk(dlg.lbl_table.text() == "표 넣기", "E 줄 이름 '표 넣기'", dlg.lbl_table.text())
    chk(dlg.rb_table["table"].text() == "실제 표" and dlg.rb_table["image"].text() == "캡처", "E 고르기 '실제 표'·'캡처'",
        str((dlg.rb_table["table"].text(), dlg.rb_table["image"].text())))
    dlg.close()


def main():
    import tempfile
    src = test_fixtures.charts_pdf()
    out = tempfile.mkdtemp(prefix="polypdf_chart_")
    check_dialog(src)
    check_judge(src)
    check_word(src, out)
    check_hwpx(src, out)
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
