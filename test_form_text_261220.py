# -*- coding: utf-8 -*-
"""PDF 서식의 글자 칸·고르기 칸 채우기 (261211-211, 편집 꾸밈 SOT §4.6.16).

실제 MainWindow·실제 마우스·키보드로(오프스크린). 파일은 모두 임시 폴더에 만든다.
W. `form_text.set_values` — 부모·자식 필드, 같은 이름 칸 둘, 글자 수 상한, 막힌 칸은 그대로, 한글 겉모습(다른 엔진 pdfium 으로도 보임)
A. 편집 모드에서 칸을 누르면 그 자리에 입력칸, Enter·Tab 으로 확정, Esc 는 버림, 파일은 아직 그대로
B. 고르기(콤보·목록), 읽기 전용·비밀번호·XFA·서명된 PDF·보기 모드는 입력칸이 뜨지 않고 까닭
C. 쓰는 중에 바로 [저장] 해도 들어간다 → 다시 열어 값·겉모습, 보류가 빈다
D. 암호 문서 — 연 뒤 다시 열어도 저장 전 값이 보이고, 저장하면 암호 그대로
"""
import os, sys, tempfile, time, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QPoint, QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QComboBox, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit
from PyQt6.QtTest import QTest
import test_fixtures as tf
import modal_guard

app = QApplication.instance() or QApplication(sys.argv[:1])
tf.app_name("form_text")
modal_guard.install(label=lambda: "양식 글자 칸", echo=False)
import fitz
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, sec=10.0):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.25:
            return True
        time.sleep(0.01)
    return False


T, C, L = fitz.PDF_WIDGET_TYPE_TEXT, fitz.PDF_WIDGET_TYPE_COMBOBOX, fitz.PDF_WIDGET_TYPE_LISTBOX
RO, ML, PW, ED = 1, 1 << 12, 1 << 13, 1 << 18


def form_pdf(path, xfa=False, **save):
    d = fitz.open()
    pg = d.new_page(width=420, height=500)
    pg.insert_text((50, 30), "Application form")

    def add(t, name, y, h=20, value=None, x=60, **k):
        w = fitz.Widget()
        w.field_type, w.field_name, w.rect = t, name, fitz.Rect(x, y, x + 200, y + h)
        for a, b in k.items():
            setattr(w, a, b)
        if value is not None:
            w.field_value = value
        pg.add_widget(w)
    add(T, "name", 50, text_maxlen=12, value="old")
    add(T, "memo", 80, 60, field_flags=ML, text_fontsize=11)
    add(C, "city", 150, choice_values=["Seoul", "Busan"], value="Seoul")
    add(L, "fruit", 180, 50, choice_values=[["a", "Apple"], ["b", "배"]])
    add(T, "locked", 240, field_flags=RO, value="fixed")
    add(T, "secret", 270, field_flags=PW)
    add(C, "free", 300, choice_values=["One", "Two"], field_flags=ED)
    if xfa:
        x = d.get_new_xref()
        d.update_object(x, "<<>>")
        d.update_stream(x, b"<xdp/>")
        d.xref_set_key(d.pdf_catalog(), "AcroForm/XFA", "%d 0 R" % x)
    d.save(str(path), **save)
    d.close()
    return str(path)


def values(path, pw=None):
    d = fitz.open(path)
    if pw:
        d.authenticate(pw)
    out = {w.field_name: w.field_value for p in d for w in (p.widgets() or [])}
    d.close()
    return out


def ink(path, rect, engine="mupdf"):
    """그 칸의 어두운 화소 수."""
    if engine == "mupdf":
        d = fitz.open(path)
        pm = d[0].get_pixmap(dpi=144, clip=fitz.Rect(rect), colorspace=fitz.csGRAY)
        n = sum(1 for b in pm.samples if b < 128)
        d.close()
        return n
    import pypdfium2 as pf
    d = pf.PdfDocument(path)
    d.init_forms()
    im = d[0].render(scale=2, may_draw_forms=True).to_pil().convert("L")
    im = im.crop([int(v * 2) for v in rect])
    d.close()
    return sum(1 for b in im.tobytes() if b < 128)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_form_text_"))
try:
    from viewer import form_text as FT, form_fill as FF
    # ── W
    p = form_pdf(tmp / "w.pdf")
    d = fitz.open(p)
    n = FT.set_values(d, {"name": "홍길동과아주아주아주긴이름입니다", "memo": "첫 줄\n둘째 줄", "city": "Busan", "fruit": ["b"],
                          "locked": "바꿈", "secret": "pw1234", "free": "직접 쓴 값"})
    d.save(str(tmp / "w2.pdf"), garbage=3, deflate=True)
    d.close()
    v = values(str(tmp / "w2.pdf"))
    chk(n == 5 and v["name"] == "홍길동과아주아주아주긴이"[:12] and v["city"] == "Busan" and v["fruit"] == "b"
        and v["free"] == "직접 쓴 값" and v["memo"].split() == ["첫", "줄", "둘째", "줄"], "W1 값이 들어간다(상한에서 자름)", (n, v))
    chk(v["locked"] == "fixed" and not v["secret"], "W2 읽기 전용·비밀번호 칸은 그대로", v)
    boxes = {"name": (60, 50, 260, 70), "memo": (60, 80, 260, 140), "fruit": (60, 180, 260, 230), "free": (60, 300, 260, 320)}
    got = {(k, e): ink(str(tmp / "w2.pdf"), b, e) for k, b in boxes.items() for e in ("mupdf", "pdfium")}
    chk(all(x > 40 for x in got.values()), "W3 두 엔진에서 글이 보인다", got)
    d = fitz.open(str(tmp / "w2.pdf"))
    fonts = [d.xref_object(x) for x in range(1, d.xref_length()) if "/FontFile" in (d.xref_object(x) or "")]
    size = os.path.getsize(tmp / "w2.pdf")
    d.close()
    chk(fonts and size < 400_000, "W4 글꼴이 들어 있고(쓴 글자만) 파일이 커지지 않는다", (len(fonts), size))
    # 부모·자식 이름, 같은 필드의 칸 둘
    d = fitz.open(p)
    tree = FT._tree(d)
    fx, (wx,) = tree["name"][0]
    if fx == wx:                                      # 필드와 칸이 한 개체면 나누지 않고 부모만 단다
        kids = [wx]
    par = d.get_new_xref()
    d.update_object(par, "<</T(person)/Kids[%d 0 R]>>" % fx)
    d.xref_set_key(fx, "Parent", "%d 0 R" % par)
    d.xref_set_key(d.pdf_catalog(), "AcroForm/Fields", "[%d 0 R]" % par)
    names = [r["name"] for r in FT.fields_on(d[0])]
    n = FT.set_values(d, {"person.name": "자식"})
    chk("person.name" in names and n == 1 and d.xref_get_key(fx, "V")[1] == "자식", "W5 부모 이름까지 이은 이름으로 찾는다", (names, n))
    d.close()

    # ── 앱
    from viewer.app import MainWindow
    tf.autotag_off()
    win = MainWindow()
    win._prefs["open_edit_mode"] = True
    win.resize(1200, 900)
    win.show()
    notes = []
    show = win.status.showMessage
    win.status.showMessage = lambda s, *a: (notes.append(s), show(s, *a))[1]

    def open_(path):
        win.open_pdf(Path(path), page=0)
        tf.wait_main_open(win)
        pump(lambda: win.main_view._doc is not None and win.main_view._page_item is not None)
        pump()
        return win.main_view

    def click(mv, x, y):
        import fitz as _f
        pr = mv._page_view_rect()
        r = mv._doc.doc[0].rect
        q = _f.Point(x, y) * mv._doc.doc[0].rotation_matrix
        pt = QPoint(int(pr.left() + (q.x - r.x0) * pr.width() / r.width), int(pr.top() + (q.y - r.y0) * pr.height() / r.height))
        mv.view.ensureVisible(mv._page_item) if False else None
        QTest.mouseClick(mv.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pt)
        pump()

    def ed(mv):
        fe = mv.__dict__.get("_form_ed")
        return fe.widget if fe is not None else None

    src = form_pdf(tmp / "form.pdf")
    h0 = Path(src).read_bytes()
    mv = open_(src)
    chk(win.bookmark_tree.is_edit_mode(), "A0 편집 모드")
    click(mv, 100, 60)
    w = ed(mv)
    chk(isinstance(w, QLineEdit) and w.text() == "old" and w.maxLength() == 12, "A1 글자 칸을 누르면 그 자리 입력칸·지금 값·상한", w)
    g = w.geometry()
    pr = mv._page_view_rect()
    chk(abs(g.left() - (pr.left() + 60 * pr.width() / 420)) < 4 and abs(g.top() - (pr.top() + 50 * pr.height() / 500)) < 4, "A2 입력칸 자리 = 칸 자리", g)
    QTest.keyClicks(w, "x")
    QTest.keyClick(w, Qt.Key.Key_Escape)
    pump()
    chk(ed(mv) is None and not FF.has_pending(src), "A3 Esc 는 버린다")
    click(mv, 100, 60)
    ed(mv).setText("김철수")
    QTest.keyClick(ed(mv), Qt.Key.Key_Tab)
    pump()
    chk(FF.pending(src) == {("name", FT.TEXT): "김철수"}, "A4 Tab 이 확정한다", FF.pending(src))
    w = ed(mv)
    chk(isinstance(w, QPlainTextEdit), "A5 Tab 은 다음 칸(여러 줄)으로", w)
    w.setPlainText("여러 줄")
    QTest.keyClick(w, Qt.Key.Key_Return)
    pump()
    chk(ed(mv) is w, "A6 여러 줄 칸의 Enter 는 줄바꿈")
    click(mv, 350, 450)                               # 빈 곳 — 초점이 떠나면 확정
    pump(lambda: ed(mv) is None, 3)
    chk(("memo", FT.TEXT) in FF.pending(src), "A7 다른 곳을 누르면 확정한다", FF.pending(src))
    chk(Path(src).read_bytes() == h0, "A8 [저장] 전에는 파일이 그대로")
    live = {r["name"]: r["value"] for r in FT.fields_on(mv._doc.doc[0])}
    chk(live["name"] == "김철수", "A9 화면의 문서에는 덧입혔다", live)
    # 처음 값으로 돌리면 보류가 사라진다
    click(mv, 100, 60); ed(mv).setText("old"); QTest.keyClick(ed(mv), Qt.Key.Key_Return); pump()
    chk(("name", FT.TEXT) not in FF.pending(src), "A10 파일의 값으로 돌리면 보류 없음", FF.pending(src))

    # ── B
    click(mv, 100, 160)
    w = ed(mv)
    chk(isinstance(w, QComboBox) and w.currentText() == "Seoul" and not w.isEditable(), "B1 콤보", w)
    w.setCurrentIndex(1); w.activated.emit(1); pump()
    chk(FF.pending(src).get(("city", FT.TEXT)) == "Busan", "B2 고르면 곧바로 확정", FF.pending(src))
    click(mv, 100, 200)
    w = ed(mv)
    chk(isinstance(w, QListWidget) and w.count() == 2, "B3 목록", w)
    w.setCurrentRow(1); QTest.keyClick(w, Qt.Key.Key_Return); pump()
    chk(FF.pending(src).get(("fruit", FT.TEXT)) == ["b"], "B4 목록 고름", FF.pending(src))
    for y, word, tag in ((250, "읽기 전용", "B5 읽기 전용"), (280, "비밀번호", "B6 비밀번호 칸")):
        notes.clear()
        click(mv, 100, y)
        chk(ed(mv) is None and any(word in s for s in notes), tag + " 은 까닭만 알린다", notes)

    # ── C: 쓰는 중에 바로 저장
    asked = []
    QMessageBox.information = staticmethod(lambda *a, **k: asked.append(a[2] if len(a) > 2 else ""))
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    click(mv, 100, 60)
    ed(mv).setText("저장직전")
    win.bookmark_tree.btn_save.click()
    pump(lambda: Path(src).read_bytes() != h0 and not FF.has_pending(src), 30)
    pump()
    v = values(src)
    chk(v["name"] == "저장직전" and v["city"] == "Busan" and v["fruit"] == "b" and v["memo"].strip() == "여러 줄", "C1 [저장] 이 파일에", v)
    chk(not FF.has_pending(), "C2 보류가 비었다")
    chk(ink(src, boxes["name"], "pdfium") > 40, "C3 다시 열면 다른 엔진에서도 한글이 보인다")
    tf.wait_main_open(win)

    # ── B 이어서: XFA · 보기 모드 · 서명
    mv = open_(form_pdf(tmp / "xfa.pdf", xfa=True))
    notes.clear(); click(mv, 100, 60)
    chk(ed(mv) is None and any("XFA" in s for s in notes), "B7 XFA 는 안내만", notes)
    mv = open_(form_pdf(tmp / "signed.pdf"))
    from viewer import sign_core
    real, sign_core.doc_is_signed = sign_core.doc_is_signed, lambda doc: True
    notes.clear(); click(mv, 100, 60)
    sign_core.doc_is_signed = real
    chk(ed(mv) is None and any("서명" in s for s in notes), "B8 서명된 PDF 는 채우지 않는다", notes)
    win.bookmark_tree.btn_edit.setChecked(False); pump()
    notes.clear(); click(mv, 100, 60)
    chk(ed(mv) is None and any("편집 모드" in s for s in notes), "B9 보기 모드에서는 안내만", notes)
    win.bookmark_tree.btn_edit.setChecked(True); pump()

    # 회전한 쪽
    d = fitz.open(form_pdf(tmp / "r0.pdf")); d[0].set_rotation(90); d.save(str(tmp / "rot.pdf")); d.close()
    mv = open_(str(tmp / "rot.pdf"))
    click(mv, 100, 60)
    chk(isinstance(ed(mv), QLineEdit), "A11 돌린 쪽에서도 칸을 찾는다")
    if ed(mv) is not None:
        QTest.keyClick(ed(mv), Qt.Key.Key_Escape)

    # ── D 암호 문서
    enc = form_pdf(tmp / "enc.pdf", encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="own", user_pw="usr")
    from viewer.pdf_doc import PdfDocument
    FF.set_pending(enc, ("name", FT.TEXT), "암호속", original="old")
    pd = PdfDocument(enc)
    pd.authenticate("own")
    chk({r["name"]: r["value"] for r in FT.fields_on(pd.doc[0])}["name"] == "암호속", "D1 인증한 뒤 저장 전 값이 덧입혀진다")
    pd.doc.close()
    FF.write_fields(enc, FF.pending(enc), password="own")
    chk(values(enc, "usr")["name"] == "암호속" and fitz.open(enc).needs_pass, "D2 쓰고 나서도 암호 그대로")
    FF.clear_pending()

    # ── E 되살리기 사본에 글자 칸 값이 담긴다
    FF.set_pending(src, ("name", FT.TEXT), "남김", original="저장직전")
    rows = FF.recover_values(src)
    FF.clear_pending()
    FF.set_recovered(src, rows)
    chk(FF.pending(src) == {("name", FT.TEXT): "남김"}, "E1 되살리기 값 왕복", rows)
    FF.set_pending(src, ("name", FT.TEXT), "저장직전")
    chk(not FF.has_pending(src), "E2 되살린 뒤에도 원래 값으로 돌리면 보류 없음", FF.pending(src))

    # ── F 책갈피창이 MainWindow 밖의 홀로 뜬 창이어도(261211-216: `window()` 로 찾다가 자기 자신을 끝없이 불렀다)
    from viewer.widgets.bookmark_tree import BookmarkTree
    alone = BookmarkTree()
    alone.set_edit_mode(True); alone.set_edit_mode(False)
    chk(not alone.is_edit_mode(), "F1 앱 없이 홀로 뜬 책갈피창도 편집 모드를 끈다")
    mv = open_(src)
    bt = win.bookmark_tree
    bt.setParent(None); bt.show(); pump()
    chk(bt.window() is bt, "F2 준비 — 떼어 낸 책갈피창")
    h1 = Path(src).read_bytes()
    click(mv, 100, 60)
    chk(ed(mv) is not None, "F2 준비 — 입력칸")
    ed(mv).setText("떼어낸창")
    bt.btn_save.click()
    pump(lambda: Path(src).read_bytes() != h1 and not FF.has_pending(src), 30)
    chk(values(src)["name"] == "떼어낸창", "F3 떼어 낸 창의 [저장] 도 쓰던 칸을 확정한다", values(src))
except Exception:
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
try:
    from viewer import bg_write
    bg_write.flush()
except Exception:
    pass
os._exit(1 if fails else 0)
