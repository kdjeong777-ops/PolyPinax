# -*- coding: utf-8 -*-
"""261204-31: 텍스트 창 스타일 칸 끝 '스타일 수정…' 창 · 줄은 스타일 묶음 + 그림 단추 묶음 (텍스트 창 SOT §2·§3.4, 디자인 SOT §2.8.4).

사용자 지시: "스타일의 드롭다운 항목으로 '스타일 수정'을 추가하여 스타일로 정한 폰트 등을 수정할 수 있도록 해."
사용자 결정: 줄에는 스타일 칸·표·그림 생략·문장 잇기·아이콘만, 폭이 모자라면 아이콘을 아래 줄로 · 창은 [확인] 때만 반영.

A 스타일 칸 끝에 구분선 + '스타일 수정…', 줄에 글꼴·크기·B·자간·줄간격 칸이 없다
B 키로 '스타일 수정…' 을 고르면 창이 뜨고, 칸·줄의 스타일은 그대로(제목으로 바뀌지 않음)
C [취소] → 스타일 값 그대로, 저장 신호 없음
D 창에서 내용 크기·글꼴·자간·줄간격을 바꾸고 [확인] → 값이 바뀌고 줄에 입혀지고 저장 신호 하나
E 창에서 제목으로 옮겨 [기본값으로] → 제목만 기본값([확인] 뒤)
F 넓으면 스타일 칸과 그림 단추가 한 줄, 좁으면 그림 단추 묶음이 통째로 아래 줄, 문턱 위아래로 오간다
"""
import os, sys, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(120, exit=True)

from PyQt6.QtCore import QStandardPaths, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QDialogButtonBox
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(n=6):
    for _ in range(n):
        app.processEvents(); QTest.qWait(15)


try:
    from viewer.widgets.text_panel import TextPanel, DEFAULT_STYLES
    tp = TextPanel()
    tp.resize(900, 600); tp.show(); spin()
    rows = [{"text": "Big Title", "style": "title", "rect": [72, 60, 300, 80]},
            {"text": "Body line one.", "style": "body", "rect": [72, 100, 300, 112]},
            {"text": "Body line two.", "style": "body", "rect": [72, 120, 300, 132]}]
    tp.set_page("x.pdf", 0, rows); spin()
    cmb = tp.cmb_style
    saved = []
    sig = getattr(tp, "stylesEdited", None)
    if sig is not None:
        sig.connect(lambda: saved.append(1))

    # ── A ──
    items = [cmb.itemText(i) for i in range(cmb.count())]
    chk(items[-1] == "스타일 수정…" and items[:2] == ["제목", "내용"] and cmb.itemText(2) == ""
        and cmb.model().item(2) is not None and not cmb.model().item(2).isEnabled() if cmb.count() > 3 else False,
        "A 칸 = 제목·내용·구분선·'스타일 수정…'", str(items))
    chk(not any(hasattr(tp, n) for n in ("cmb_font", "sp_size", "btn_bold", "sp_sp", "sp_ls")),
        "A 줄에 글꼴·크기·B·자간·줄간격 칸이 없다", str([n for n in ("cmb_font", "sp_size", "btn_bold", "sp_sp", "sp_ls") if hasattr(tp, n)]))

    def put_cursor(i):
        c = tp.edit.textCursor()
        c.setPosition(tp.edit.document().findBlockByNumber(i).position() + 1)
        tp.edit.setTextCursor(c); spin(2)

    def with_dialog(act):
        """창이 뜨면 act(창) — 검사 쪽에서 누른다."""
        seen = []

        def go():
            d = getattr(tp, "_style_dlg", None)
            if d is None or not d.isVisible():
                QTimer.singleShot(50, go)
                return
            seen.append(d)
            act(d)
        QTimer.singleShot(50, go)
        return seen

    def pick_edit():
        cmb.setFocus(); spin(2)
        QTest.keyClick(cmb, Qt.Key.Key_End); spin(10)

    # ── B·C ──
    put_cursor(1)
    before = tp.styles()
    styles_rows = [r["style"] for r in tp.rows()]
    seen = with_dialog(lambda d: QTest.mouseClick(d.buttons.button(QDialogButtonBox.StandardButton.Cancel),
                                                  Qt.MouseButton.LeftButton))
    pick_edit()
    chk(seen, "B 키로 '스타일 수정…' 을 고르면 창이 뜬다")
    chk(cmb.currentData() == "body" and [r["style"] for r in tp.rows()] == styles_rows,
        "B 칸은 '내용' 그대로·줄의 스타일 그대로", str((cmb.currentData(), [r["style"] for r in tp.rows()])))
    chk(tp.styles() == before and not saved, "C [취소] → 스타일 값 그대로·저장 없음", str((tp.styles() == before, saved)))

    # ── D ──
    def edit_body(d):
        d.sp_size.setValue(18.0)
        d.cmb_font.setCurrentText("바탕")
        d.sp_sp.setValue(1.5)
        d.sp_ls.setValue(2.0)
        QTest.mouseClick(d.buttons.button(QDialogButtonBox.StandardButton.Ok), Qt.MouseButton.LeftButton)
    seen = with_dialog(edit_body)
    pick_edit()
    st = tp.styles()["body"]
    chk(seen and st["size_pt"] == 18.0 and st["family"] == "바탕" and st["spacing_pt"] == 1.5 and st["line_spacing"] == 2.0,
        "D [확인] → 내용 스타일 값이 바뀐다", str(st))
    chk(tp.styles()["title"] == before["title"], "D 제목 스타일은 그대로")
    blk = tp.edit.document().findBlockByNumber(1)
    it = blk.begin()
    f = it.fragment().charFormat().font() if not it.atEnd() else None
    chk(f is not None and abs(f.pointSizeF() / getattr(tp, "_view_scale", 1.0) - 18.0) < 0.6 and f.family() == "바탕",
        "D 내용 줄에 바로 입혀진다(글꼴·크기)", str((f.pointSizeF(), f.family()) if f else None))
    chk(saved == [1], "D 저장 신호 하나", str(saved))

    # ── E ──
    tp.set_styles({"title": {"size_pt": 30.0, "bold": False}}); spin()

    def reset_title(d):
        d.cmb_key.setCurrentIndex(d.cmb_key.findData("title"))
        QTest.mouseClick(d.btn_reset, Qt.MouseButton.LeftButton)
        QTest.mouseClick(d.buttons.button(QDialogButtonBox.StandardButton.Ok), Qt.MouseButton.LeftButton)
    seen = with_dialog(reset_title)
    pick_edit()
    chk(seen and tp.styles()["title"] == DEFAULT_STYLES["title"] and tp.styles()["body"]["size_pt"] == 18.0,
        "E [기본값으로] 는 고른 스타일(제목)만", str(tp.styles()))

    # ── F ──
    def cy(w):
        return w.mapTo(tp, w.rect().center()).y()
    icons = [tp.btn_ocr, tp.btn_hl, tp.btn_bm, tp.btn_apply, tp.btn_tr, tp.btn_word]
    need = tp.one_line_width()
    tp.resize(need + 4, 600); spin(10)
    wide = all(abs(cy(b) - cy(cmb)) <= 6 for b in icons) and all(abs(cy(w) - cy(cmb)) <= 6 for w in (tp.cb_omit, tp.cb_join))
    chk(wide, "F 넓으면(문턱 %d) 스타일 칸·생략·잇기·그림 단추 한 줄" % need, str([cy(w) for w in [cmb] + icons]))
    tp.resize(need - 20, 600); spin(10)
    ys = {cy(b) for b in icons}
    chk(len(ys) == 1 and min(ys) > cy(cmb) + 6 and abs(cy(tp.cb_join) - cy(cmb)) <= 6,
        "F 문턱 아래면 그림 단추 묶음이 통째로 아래 줄(스타일 줄은 그대로)", str((sorted(ys), cy(cmb), cy(tp.cb_join))))
    tp.resize(need + 4, 600); spin(10)
    chk(all(abs(cy(b) - cy(cmb)) <= 6 for b in icons), "F 다시 넓히면 한 줄로 돌아온다")
    chk(all(w.width() >= w.sizeHint().width() - 1 for w in icons + [cmb, tp.cb_omit, tp.cb_join]),
        "F 한 줄일 때 칸이 잘리지 않는다")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("=== FAILURE (%d) ===" % len(fails) if fails else "=== ALL PASS ===")
sys.stdout.flush()
os._exit(1 if fails else 0)
