# -*- coding: utf-8 -*-
"""261205-10(형식 변환 SOT §2.6): 변환 창 '문서 번역' — 텍스트 창 글을 번역한 Word·HWPX(줄잇기), 표·그림은 그림으로.

사용자 지시(2026-12-05): "변환의 왼쪽 리스트에 문서 번역을 추가해. 오른쪽 내용은 '문서'와 동일하게 구성해 (다만, 영문자료는 한글,
한글자료는 영문으로 번역된다는 것과, 내부 번역과 외부 AI 활용 중에 선택하도록 해.만일 외부 API가 연결되어 있지 않으면 내부 번역만
가능하도록 해. 기본은 내부번역이야." · 결정: 줄잇기 형식만·텍스트 창의 표·그림 인식을 쓰고 표·그림은 그림으로 · 이름 _한글/_eng ·
방향은 문서 전체로 한 번 · 외부 AI 는 번역만·사전 용어 우선.

A 변환 창 왼쪽에 '문서 번역'(셋째), 오른쪽 형식은 Word (줄잇기)·한글 HWPX (줄잇기) 둘뿐 · 처음 엔진은 내부 번역 · 방향 안내 줄
  · 외부 연결이 없으면 '외부 AI' 흐림 + 까닭 풍선 · 연결되면 고를 수 있다 · 고른 값이 format_key·translate_options 로 나온다
B 썸네일·메뉴의 형식 하위 메뉴(ready_formats())에는 번역 형식이 없다
C 영문 PDF → 내부 번역 → `<이름>_한글.docx`: 글 줄은 번역, 표·그림은 그림 2장(그 글은 넣지 않음), 캡션 줄은 번역 · 배경 스레드에서
D 한글 PDF → `<이름>_eng.hwpx`(한→영), 2쪽이어도 쪽 나눔 없이 흐름(261205-53 §2.6.2 — 종전 둘째 쪽 첫 문단에 쪽 나눔), 그림 BinData
E 외부 AI — 번호 표지로 보내고 받는다, 표지가 빠진 문단은 한 번 더 따로, 단어장 용어를 함께 보낸다(그 청크에 나오는 것만)
F 진행 중 취소 → Cancelled, 결과 파일 없음
G 앱: 키·로그인이 없으면 외부 AI 를 못 고르고, 키가 있으면 고를 수 있다 · 고른 외부 엔진은 설정의 키·인증·모델을 담아 넘긴다
H 폴더 변환 건너뛰기 — 원본보다 새 `_한글`·`_eng` 결과가 있으면 그 경로
"""
import os, sys, json, tempfile, shutil, threading, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QRadioButton

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_translate_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "문서 번역", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def in_thread(fn):
    """내부 번역 엔진은 메인 스레드에서 부르지 않는다(응답성 SOT) — 실제처럼 배경 스레드에서."""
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


def en_pdf(dst, pages=1):
    import fitz
    doc = fitz.open()
    for k in range(pages):
        pg = doc.new_page(width=595, height=842)
        y = 80
        for t in ["Asphalt binder performance is evaluated with several laboratory tests.",
                  "The results show that the modified binder improves rutting resistance."]:
            pg.insert_text((70, y), t, fontsize=11); y += 22
        x = [70.0, 240.0, 400.0, 520.0]
        ys = [200.0, 225.0, 250.0, 275.0]
        for yy in ys:
            pg.draw_line(fitz.Point(x[0], yy), fitz.Point(x[-1], yy))
        for xx in x:
            pg.draw_line(fitz.Point(xx, ys[0]), fitz.Point(xx, ys[-1]))
        for r, cells in enumerate([("Item", "Method", "Limit"), ("Sand equivalent", "KS F 2340", "50 min"),
                                   ("Shape index", "KS F 2384", "45 min")]):
            for c, t in enumerate(cells):
                pg.insert_text((x[c] + 6, ys[r] + 17), t, fontsize=10)
        pg.insert_text((70, 185), "Table 1. Quality of fine aggregate", fontsize=10)
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 120), False)
        pix.clear_with(180)
        pg.insert_image(fitz.Rect(150, 320, 450, 500), pixmap=pix)
        pg.insert_text((150, 520), "Figure 1. Sample photograph of the mixture", fontsize=10)
        pg.insert_text((70, 560), "The mixture was compacted with a gyratory compactor.", fontsize=11)
    doc.save(str(dst)); doc.close()


def ko_pdf(dst, pages=2):
    import fitz
    kw = dict(fontsize=11, fontfile=fx._KRFONT, fontname="kr") if fx._KRFONT else dict(fontsize=11)
    doc = fitz.open()
    for k in range(pages):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((70, 90), "아스팔트 바인더의 성능을 여러 실내 시험으로 평가하였다.", **kw)
        pg.insert_text((70, 115), "개질 바인더는 소성 변형 저항성을 높였다.", **kw)
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 120), False)
        pix.clear_with(120)
        pg.insert_image(fitz.Rect(150, 320, 450, 500), pixmap=pix)
        pg.insert_text((150, 520), "그림 1. 혼합물 시료 사진", **kw)
        pg.insert_text((70, 560), "혼합물은 선회다짐기로 다졌다.", **kw)
    doc.save(str(dst)); doc.close()


class FakeEngine:
    """오프라인 엔진 대역 — 모델 없이 길만 본다(모델 품질은 텍스트 창 검사 몫)."""
    calls = []

    def __init__(self, *a, **k):
        self.remember = True
        self.memory = None

    def translate_text(self, text, pair, terms=()):
        FakeEngine.calls.append((pair, text))
        return ("[KO] " if pair == "en-ko" else "[EN] ") + text

    def unload(self):
        pass


root = Path(tempfile.mkdtemp(prefix="polypdf_convtr_"))
try:
    from viewer import convert
    from viewer.convert import translate_doc
    from viewer.study import offline_mt as mt

    # ── A 변환 창 ──
    from viewer.widgets.convert_dialog import ConvertDialog
    src_en = root / "Paper.pdf"
    en_pdf(src_en)
    dlg = ConvertDialog(None, files=[str(src_en)], page_count=1, ext_ai=(False, "까닭 글"))
    names = [dlg.lst_groups.item(i).text() for i in range(dlg.lst_groups.count())]
    chk(names == ["문서", "문서 번역", "이미지"], "A 왼쪽 목록 둘째가 '문서 번역'(261205-49 '문서' 아래로)", str(names))
    dlg.lst_groups.setCurrentRow(1); app.processEvents()
    page = dlg.stack.currentWidget()
    radios = [b.text() for b in page.findChildren(QRadioButton) if b.objectName().startswith("fmt_")]
    chk(radios == ["Word (줄잇기)", "한글 HWPX (줄잇기)"], "A 오른쪽 형식은 줄잇기 둘뿐", str(radios))
    chk(dlg.format_key() == "tr_docx", "A 처음 고른 형식은 Word (줄잇기)", str(dlg.format_key()))
    chk(dlg.rb_tr_internal.isChecked(), "A 처음 엔진은 내부 번역")
    chk(not dlg.rb_tr_external.isEnabled() and dlg.rb_tr_external.toolTip() == "까닭 글",
        "A 외부 연결이 없으면 '외부 AI' 흐림 + 까닭 풍선", str((dlg.rb_tr_external.isEnabled(), dlg.rb_tr_external.toolTip())))
    chk("영문 자료는 한글로" in dlg.lbl_tr_dir.text(), "A 방향 안내 줄", dlg.lbl_tr_dir.text())
    dlg.rb_tr_external.setChecked(True)
    chk(dlg.translate_options() == {"engine": "internal"}, "A 흐린 외부는 골라도 내부로", str(dlg.translate_options()))
    dlg.close()
    dlg = ConvertDialog(None, files=[str(src_en)], page_count=1, ext_ai=(True, ""))
    dlg.lst_groups.setCurrentRow(1); app.processEvents()
    chk(dlg.rb_tr_external.isEnabled(), "A 연결되면 '외부 AI' 를 고를 수 있다")
    dlg.rb_tr_external.click(); dlg._tr_btn["tr_hwpx"].click(); app.processEvents()
    chk(dlg.format_key() == "tr_hwpx" and dlg.translate_options() == {"engine": "external"},
        "A 고른 형식·엔진이 그대로 나온다", str((dlg.format_key(), dlg.translate_options())))
    dlg.lst_groups.setCurrentRow(0); app.processEvents()
    chk(dlg.format_key() == "docx_shape", "A '문서' 로 돌아가면 문서 형식(번역 형식이 섞이지 않는다)", str(dlg.format_key()))
    dlg.close()

    # ── B 하위 메뉴 ──
    keys = [f.key for f in convert.ready_formats()]
    chk(not set(keys) & set(convert.TRANSLATE_KEYS) and "docx_edit" in keys, "B 형식 하위 메뉴에는 번역 형식이 없다", str(keys))

    # ── C 영문 → 내부 → _한글.docx ──
    real_engine = mt.Engine
    mt.Engine = FakeEngine
    try:
        out = in_thread(lambda: convert.run(str(src_en), "tr_docx", None, translate={"engine": "internal"}))
    finally:
        mt.Engine = real_engine
    chk(out is not None and Path(out).name == "Paper_한글.docx" and Path(out).exists(), "C 이름은 <이름>_한글.docx", str(out))
    from docx import Document
    D = Document(str(out))
    paras = [p.text for p in D.paragraphs if p.text]
    chk(paras and all(p.startswith("[KO] ") for p in paras), "C 글 줄은 모두 번역(영→한)", str(paras))
    chk(any("Table 1." in p for p in paras) and any("Figure 1." in p for p in paras), "C 캡션 줄은 글로 번역", str(paras))
    # 261205-49(형식 변환 SOT §1.8): 표는 표가 처음 값(칸 글도 번역 — 처음 값 켬), 그림은 원문 그림. 종전 '표·그림은 그림 2장' 은 표 = 그림일 때
    cells = [c.text for tb in D.tables for row in tb.rows for c in row.cells]
    chk(len(D.inline_shapes) == 1 and len(D.tables) == 1, "C 표는 표·그림은 그림 1장(표 = 표 처음 값)",
        str((len(D.inline_shapes), len(D.tables))))
    chk("[KO] Sand equivalent" in cells and "[KO] Item" in cells, "C '표 안 글도 번역' 처음 값 켬 — 칸 글도 번역", str(cells))
    joined = " ".join(paras)
    chk("Sand equivalent" not in joined and "[표" not in joined and "[그림]" not in joined,
        "C 표 안 글·표지 글은 넣지 않는다(번역하지 않음)", joined[:200])
    chk(all(p == "en-ko" for p, _t in FakeEngine.calls), "C 방향은 문서 전체로 영→한", str({p for p, _t in FakeEngine.calls}))
    mt.Engine = FakeEngine
    try:
        out_i = in_thread(lambda: convert.run(str(src_en), "tr_docx", None, translate={"engine": "internal"},
                                              table={"mode": "image"}, out_dir=str(root / "c_img")))
        out_k = in_thread(lambda: convert.run(str(src_en), "tr_docx", None, translate={"engine": "internal"},
                                              table={"mode": "table", "translate": False}, out_dir=str(root / "c_keep")))
    finally:
        mt.Engine = real_engine
    Di, Dk = Document(str(out_i)), Document(str(out_k))
    chk(len(Di.inline_shapes) == 2 and not Di.tables, "C 표 = 그림이면 표·그림은 그림 2장(종전 261205-10)",
        str((len(Di.inline_shapes), len(Di.tables))))
    kc = [c.text for tb in Dk.tables for row in tb.rows for c in row.cells]
    chk("Sand equivalent" in kc and not any(c.startswith("[KO]") for c in kc),
        "C '표 안 글도 번역' 끄면 칸 글은 원문", str(kc))

    # ── D 한글 2쪽 → _eng.hwpx ──
    src_ko = root / "보고서.pdf"
    ko_pdf(src_ko, 2)
    FakeEngine.calls = []
    mt.Engine = FakeEngine
    try:
        out2 = in_thread(lambda: convert.run(str(src_ko), "tr_hwpx", None, translate={"engine": "internal"}))
    finally:
        mt.Engine = real_engine
    chk(out2 is not None and Path(out2).name == "보고서_eng.hwpx", "D 이름은 <이름>_eng.hwpx", str(out2))
    with zipfile.ZipFile(str(out2)) as z:
        sec = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("Contents/section"))
        bins = [n for n in z.namelist() if n.startswith("BinData/")]
    chk("[EN] " in sec and all(p == "ko-en" for p, _t in FakeEngine.calls), "D 한→영 번역 글이 들어갔다",
        str({p for p, _t in FakeEngine.calls}))
    # 261205-53(형식 변환 SOT §2.6.2): 원문 쪽마다 나누지 않는다 — 책갈피 없는 문서는 쪽 나눔 없이 흐른다(종전 쪽마다 하나)
    chk(sec.count('pageBreak="1"') == 0, "D 원문 쪽마다 쪽 나눔을 두지 않는다(§2.6.2)", str(sec.count('pageBreak="1"')))
    chk(len(bins) >= 1, "D 그림이 BinData 로 들어갔다", str(bins))

    # ── E 외부 AI ──
    from viewer.study import translate_api as ta
    sent = []

    class _Stream:
        def __init__(self, kw):
            self.kw = kw
            sent.append(kw)
            body = kw["messages"][0]["content"]
            import re
            items = re.findall("⟦(\\d+)⟧ (.*)", body)
            out = []
            for n, t in items:
                if len(sent) == 1 and n == items[-1][0]:
                    continue                       # 첫 호출은 마지막 문단을 빠뜨린다 — 다시 보내야 한다
                out.append("⟦%s⟧ 번역:%s" % (n, t))
            self.text_stream = ["\n".join(out)]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return None

    class _Client:
        class messages:
            @staticmethod
            def stream(**kw):
                return _Stream(kw)
    real_client, real_av, real_terms = ta._client, ta.available, None
    import viewer.text_word as tw
    real_terms = tw.dict_terms
    ta._client = lambda key="", auth="api": _Client()
    ta.available = lambda: True
    tw.dict_terms = lambda: [("asphalt binder", "아스팔트 바인더"), ("gyratory compactor", "선회다짐기"), ("unused term", "안 씀")]
    try:
        out3 = in_thread(lambda: convert.run(str(src_en), "tr_docx", None,
                                             translate={"engine": "external", "api": {"key": "k", "auth": "api", "model": "m"}}))
    finally:
        ta._client, ta.available, tw.dict_terms = real_client, real_av, real_terms
    chk(out3 is not None and Path(out3).name == "Paper_한글 (2).docx", "E 외부 AI 결과 — 겹치면 ' (2)'", str(out3))
    paras3 = [p.text for p in Document(str(out3)).paragraphs if p.text]
    chk(paras3 and all(p.startswith("번역:") for p in paras3), "E 모든 글 줄이 외부 번역(빠진 문단도 다시 보내 채움)", str(paras3))
    chk(len(sent) == 2 and sent[0]["model"] == "m", "E 첫 호출 + 빠진 문단 한 번 더(모델은 설정 값)", str(len(sent)))
    sys0 = sent[0]["system"][0]["text"]
    chk("asphalt binder → 아스팔트 바인더" in sys0 and "unused term" not in sys0, "E 그 청크에 나오는 단어장 용어만 함께 보낸다", sys0[-200:])

    # ── F 취소 ──
    from viewer.convert import Cancelled
    calls = {"n": 0}

    def cancel_prog(d, t, label=""):
        calls["n"] += 1
        return calls["n"] < 2
    mt.Engine = FakeEngine
    got = None
    try:
        in_thread(lambda: convert.run(str(src_en), "tr_hwpx", None, translate={"engine": "internal"}, progress=cancel_prog))
    except Cancelled:
        got = "cancelled"
    finally:
        mt.Engine = real_engine
    chk(got == "cancelled" and not (root / "Paper_한글.hwpx").exists(), "F 취소하면 Cancelled, 결과 파일 없음",
        str((got, list(p.name for p in root.iterdir()))))

    # ── G 앱 ──
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow()
    fx.autotag_off(mw)
    mw._prefs["anthropic_api_key"] = ""
    mw._prefs["translate_auth"] = "api"
    ok, why = mw._convert_ext_ai()
    chk(not ok and "API 키" in why, "G 키·로그인이 없으면 외부 AI 를 못 고른다(까닭)", str((ok, why)))
    mw._prefs["anthropic_api_key"] = "sk-test"
    mw._prefs["translate_model"] = "claude-sonnet-4-6"
    ok2, _w = mw._convert_ext_ai()
    chk(ok2 == ta.available(), "G 키가 있으면(모듈이 있을 때) 고를 수 있다", str((ok2, ta.available())))
    dlg = ConvertDialog(mw, files=[str(src_en)], page_count=1, ext_ai=(True, ""))
    dlg.lst_groups.setCurrentRow(1); dlg.rb_tr_external.click(); app.processEvents()
    opts = mw._convert_translate_opts(dlg)
    chk(opts == {"engine": "external", "api": {"key": "sk-test", "auth": "api", "model": "claude-sonnet-4-6"}},
        "G 외부 엔진은 설정의 키·인증·모델을 담아 넘긴다", str({k: v for k, v in opts.items() if k != "api"}))
    dlg.close()
    mw._prefs["anthropic_api_key"] = ""
    mw.close()

    # ── H 폴더 건너뛰기 ──
    os.utime(str(src_en), (1, 1))
    fr = convert.fresh_result(str(src_en), "tr_docx")
    chk(fr is not None and fr.name == "Paper_한글.docx", "H 원본보다 새 _한글 결과가 있으면 건너뛴다", str(fr))
    chk(convert.fresh_result(str(src_en), "tr_hwpx") is None, "H 다른 형식 결과는 건너뛰지 않는다")
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
