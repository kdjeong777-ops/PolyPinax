# -*- coding: utf-8 -*-
"""261204-12·-13·-14: 다른 뷰어용 사본(책갈피창·저장 SOT §4.7.16)을 표준 PDF 답게.

길마다 실제 처리기(`MainWindow` 열기·책갈피창 `_op_save` → `_mirror_to_pdf`)를 부른다.
A. 꾸밈(글상자)·글줄 하이라이트·태그를 넣고 [저장] — 사본이 들어간다(준비)
F. (-12) 그 PDF 를 옆 파일 없는 폴더로 복사 → 열면 'PolyPDF' 레이어가 **보인다**(꾸밈이 사라져 보이지 않게),
   [저장] 해도 PDF 의 레이어 내용·하이라이트·링크가 **남는다**(종전: 레이어를 끄고, 저장이 사본을 지웠다)
G. (-12) 그 사본에 새 꾸밈을 더해 [저장] — 옛 것은 남고 새 것이 덧붙는다(사용자 결정 '그대로 두고 덧붙임')
P. (-12) 모르는 사본의 평탄화 사본 — 옛 꾸밈이 쪽 내용으로 남는다
O. (-12) 원래 폴더에서 꾸밈을 모두 지우고 [저장] — 사본이 지워진다(종전 그대로)
H. (-13) 하이라이트 주석: `/NM` 쪽마다 고유(PolyPDF:hl:…), `/CA` = 하이라이트 불투명도, `/Contents` = 칠한 글,
   `/T` = 작성자(설정 `annot_author`, 비면 Windows 사용자 이름), `/CreationDate`·`/M`
K. (-14) 태그가 XMP `pdf:Keywords` 에도, 다른 PC(옆 파일·태그 파일 없음)에서 열면 PolyPDF 태그를 되읽는다 —
   사용자가 붙인 태그가 있으면 덮어쓰지 않는다
"""
import os, sys, tempfile, shutil, time, re
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
guard = modal_guard.install(label=lambda: "검사")   # 검사 작성 SOT §14.7.2 의 6
QCoreApplication.setApplicationName("polypdf_mirrorforeign_%d" % os.getpid())

fails = []
BOX = {"text_box": True, "rect": [0.1, 0.05, 0.5, 0.1], "text": "OLDBOX", "size_pt": 12}
BOX2 = {"text_box": True, "rect": [0.1, 0.6, 0.5, 0.65], "text": "NEWBOX", "size_pt": 12}


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.3):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def make_pdf(p: Path):
    d = fitz.open()
    for i in range(2):
        pg = d.new_page(width=595, height=842)
        pg.insert_text((72, 300), "Alpha Beta Gamma P%d" % (i + 1), fontsize=14)
    d.set_toc([[1, "one", 1], [1, "two", 2]])
    d.set_xml_metadata(XMP)                              # K2: XMP 가 있는 문서
    d.save(str(p)); d.close()


XMP = ('<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">'
       '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
       'xmlns:pdf="http://ns.adobe.com/pdf/1.3/"><pdf:Producer>검사</pdf:Producer></rdf:Description></rdf:RDF>'
       '</x:xmpmeta><?xpacket end="w"?>')


def layer_names(p) -> list:
    d = fitz.open(str(p))
    try:
        return [c.get("text") for c in (d.layer_ui_configs() or [])]
    finally:
        d.close()


def fnum(v) -> float:
    try:
        return float(v)
    except Exception:
        return -1.0


def layer_items(p) -> int:
    """PDF 의 'PolyPDF' 레이어 내용이 있는 쪽 수(지워 보아 센다 — 메모리 사본에서)."""
    from viewer import pdf_mirror as _pm
    d = fitz.open(str(p))
    try:
        n = 0
        for name in ("PolyPDF",):
            n += _pm.remove_layer(d)
        return n
    finally:
        d.close()


def layer_texts(p) -> str:
    d = fitz.open(str(p))
    try:
        return " ".join(pg.get_text() for pg in d)
    finally:
        d.close()


def hl_annots(p) -> list:
    d = fitz.open(str(p))
    out = []
    try:
        for pg in d:
            for a in pg.annots() or []:
                if a.type[0] == fitz.PDF_ANNOT_HIGHLIGHT:
                    x = a.xref
                    out.append({k: d.xref_get_key(x, k)[1] for k in ("NM", "CA", "Contents", "T", "CreationDate", "M")})
    finally:
        d.close()
    return out


root = Path(tempfile.mkdtemp(prefix="mirrorforeign_"))
try:
    fa = root / "a"; fa.mkdir()
    fb = root / "b"; fb.mkdir()
    pa = fa / "문서.pdf"
    make_pdf(pa)
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1300, 900); mw.show(); spin(0.3)
    QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Ok)
    mw._confirm_edit_save = lambda *a_, **k: "discard"
    mw._prefs["annot_author"] = "검사작성자"
    mw._prefs["draw_highlight_alpha"] = 40
    bt = mw.bookmark_tree

    def open_file(folder, p):
        mw.open_folder(str(folder)); spin(0.8)
        if not bt.is_edit_mode():
            bt.btn_edit.setChecked(True); spin(0.3)
        mw._on_bookmark_activated(str(p), 0); spin(1.0)
        __import__("test_fixtures").wait_main_open()
        mw.main_view.go_to_page(0); spin(0.2)

    def add_strokes(strokes):
        mv = mw.main_view
        mv._page_strokes = list(mv._page_strokes or []) + [dict(s) for s in strokes]
        mv._save_page_strokes(); mw._ensure_page_meta_store().save(); spin(0.1)

    def save():
        mw._edit_dirty = True
        bt._op_save(); spin(2.5)

    def layer_on_in_view() -> bool:
        d = mw.main_view._doc.doc
        for c in d.layer_ui_configs() or []:
            if c.get("text") == "PolyPDF":
                return bool(c.get("on"))
        return True                                       # 레이어 없음 = 가린 것 없음

    # ---- A. 준비 — 원래 폴더에서 꾸밈·하이라이트·태그
    open_file(fa, pa)
    d0 = fitz.open(str(pa)); pw, ph = d0[0].rect.width, d0[0].rect.height
    words = [w for w in d0[0].get_text("words") if w[4] in ("Beta", "Gamma")]
    d0.close()
    rects = [(min(w[0] for w in words), min(w[1] for w in words), max(w[2] for w in words), max(w[3] for w in words))]
    hl = mw._text_hl_stroke(rects, pw, ph, "#ffe680")
    add_strokes([BOX, hl])
    bt._tags.set(str(pa), ["검사태그"])
    save()
    chk(layer_items(pa) >= 1, "A1 [저장] 이 PolyPDF 레이어 사본을 넣었다")
    chk(len(hl_annots(pa)) == 1, "A2 하이라이트 주석 하나", str(hl_annots(pa)))

    # ---- H. (-13) 주석 내용
    hs = hl_annots(pa)
    if hs:
        h0 = hs[0]
        chk(h0["NM"].startswith("PolyPDF:hl:") and len(h0["NM"]) > len("PolyPDF:hl:") + 8, "H1 /NM 고유(PolyPDF:hl:…)", h0["NM"])
        chk(abs(fnum(h0["CA"]) - 0.4) < 0.02, "H2 /CA = 하이라이트 불투명도 40%", h0["CA"])
        chk("Beta" in (h0["Contents"] or "") and "Gamma" in (h0["Contents"] or ""), "H3 /Contents = 칠한 글", h0["Contents"])
        chk(h0["T"] == "검사작성자", "H4 /T = 설정한 작성자 이름", h0["T"])
        chk(str(h0["CreationDate"]).startswith("D:") and str(h0["M"]).startswith("D:"), "H5 /CreationDate·/M", str(h0))
    from viewer import edit_controller as _ec
    old_author = mw._prefs.pop("annot_author", None)
    got = mw._annot_author() if hasattr(mw, "_annot_author") else None
    chk(got == (os.environ.get("USERNAME") or os.getlogin()), "H6 작성자 칸이 비면 Windows 사용자 이름", got)
    mw._prefs["annot_author"] = old_author

    # ---- K. (-14) XMP
    d = fitz.open(str(pa)); xmp = d.get_xml_metadata() or ""; kw = (d.metadata or {}).get("keywords"); d.close()
    chk("검사태그" in (kw or ""), "K1 /Keywords 에 태그", kw)
    chk("검사태그" in xmp and "Keywords" in xmp, "K2 XMP pdf:Keywords 에도 태그", xmp[:300])

    # ---- F. (-12) 옆 파일 없는 폴더로 복사 → 열기
    pb = fb / "문서.pdf"
    shutil.copyfile(str(pa), str(pb))
    saved_rec = bt._tags.record(str(pa))
    bt._tags._data.pop(bt._tags._key(str(pa)), None)       # 다른 PC 흉내 — 이 PC 태그 파일이 원본을 모른다
    open_file(fb, pb)
    chk(layer_on_in_view(), "F1 옆 파일 기록 없는 사본은 PolyPDF 레이어를 끄지 않는다(꾸밈이 보인다)")
    chk("검사태그" in bt._tags.get_manual(str(pb)), "K3 다른 PC(이 PC 가 지문을 모름) 사본은 PDF 의 태그를 수동 태그로 되읽는다",
        str(bt._tags.get_manual(str(pb))))
    save()
    chk("PolyPDF-prev" in layer_names(pb), "F2 [저장] 뒤 옛 사본은 넘겨받은 레이어(PolyPDF-prev)로 남는다", str(layer_names(pb)))
    chk("OLDBOX" in layer_texts(pb), "F3 [저장] 뒤에도 옛 글상자 글이 PDF 에 있다")
    chk(len(hl_annots(pb)) == 1, "F4 [저장] 뒤에도 하이라이트 주석이 남는다", str(hl_annots(pb)))

    # ---- G. 새 꾸밈 덧붙임
    open_file(fb, pb)
    add_strokes([BOX2])
    save()
    tx = layer_texts(pb)
    chk("OLDBOX" in tx and "NEWBOX" in tx, "G1 옛 꾸밈은 남고 새 꾸밈이 덧붙는다", tx[:200])
    open_file(fb, pb)
    chk(not layer_on_in_view(), "G2 사본을 넣은 뒤에는 옆 파일이 아는 PDF — 새 PolyPDF 레이어는 끈다(두 번 그리지 않게)")
    d = mw.main_view._doc.doc
    prev_on = [c.get("on") for c in (d.layer_ui_configs() or []) if c.get("text") == "PolyPDF-prev"]
    chk(prev_on == [True], "G3 넘겨받은 옛 레이어는 PolyPDF 화면에서도 보인다", str(prev_on))

    # ---- K4·K5. 같은 PC 복사본(지문을 앎)·수동 태그가 있는 사본은 되읽지 않는다
    bt._tags.put_record(str(pa), saved_rec)
    bt._tags.ensure_fp(str(pa))
    fc = root / "c"; fc.mkdir(); pc = fc / "문서.pdf"
    shutil.copyfile(str(pa), str(pc))
    open_file(fc, pc)
    chk(not bt._tags.get_manual(str(pc)), "K4 이 PC 가 지문을 아는 복사본은 태그를 되읽지 않는다(태그 SOT §6.1 ④)",
        str(bt._tags.get_manual(str(pc))))
    fd = root / "d"; fd.mkdir(); pd_ = fd / "문서.pdf"
    shutil.copyfile(str(pb), str(pd_))
    bt._tags.set(str(pd_), ["내태그"])
    open_file(fd, pd_)
    chk(bt._tags.get_manual(str(pd_)) == ["내태그"], "K5 수동 태그가 있으면 덮어쓰지 않는다", str(bt._tags.get_manual(str(pd_))))

    # ---- P. 모르는 사본의 평탄화 사본 — 옛 꾸밈이 쪽 내용으로 남는다(레이어를 지우는 곳마다 keep_foreign)
    fe = root / "e"; fe.mkdir(); pe = fe / "문서.pdf"
    shutil.copyfile(str(pa), str(pe))
    open_file(fe, pe)
    flat = fe / "평탄.pdf"
    from PyQt6.QtWidgets import QFileDialog
    _gsf = QFileDialog.getSaveFileName
    QFileDialog.getSaveFileName = staticmethod(lambda *a_, **k: (str(flat), "PDF (*.pdf)"))
    try:
        mw._apply_drawings_to_pdf({}, str(pe), with_hyperlinks=True); spin(2.5)
    finally:
        QFileDialog.getSaveFileName = _gsf
    chk(flat.exists() and "OLDBOX" in layer_texts(flat), "P1 모르는 사본의 평탄화 사본에 옛 글상자가 남는다")
    if flat.exists():
        d = fitz.open(str(flat))
        try:
            oc_left = sum(1 for pg in d for xo in (pg.get_xobjects() or []) if d.xref_get_key(xo[0], "OC")[0] == "xref")
        finally:
            d.close()
        chk(oc_left == 0, "P2 넘겨받은 레이어 내용은 쪽 내용으로 풀렸다(레이어를 꺼도 남는다)", str(oc_left))

    # ---- O. 원래 폴더 — 꾸밈 모두 지우고 [저장] → 사본 지움(종전 그대로)
    open_file(fa, pa)
    mv = mw.main_view
    for pg in range(2):
        mw._ensure_page_meta_store().set_drawings(str(pa), pg, [])
    mw._ensure_page_meta_store().save()
    mv.go_to_page(1); spin(0.2); mv.go_to_page(0); spin(0.2)
    save()
    chk(layer_items(pa) == 0 and len(hl_annots(pa)) == 0, "O1 원래 폴더에서 꾸밈을 모두 지운 [저장]은 사본을 지운다",
        "%d %s" % (layer_items(pa), hl_annots(pa)))

    print("모달:", [(s[1], s[2][:50]) for s in guard.seen])
    mw._confirm_close_edit = lambda: True
    mw.close(); spin(0.2)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(str(root), ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
