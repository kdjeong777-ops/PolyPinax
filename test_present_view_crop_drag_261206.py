# -*- coding: utf-8 -*-
"""261205-72(발표 SOT §4.2.3·§4.2.3.3): 발표 '보기 크롭 설정'(261211-40 개명) — 선 끌기 크롭·홀짝 2쪽 미리보기·여백 분석 최적 크롭.

검사가 만든 PDF(세로 4쪽, 홀수쪽은 본문이 오른쪽으로·짝수쪽은 왼쪽으로 치우침 — 제본 여백)로:
  D1 미리보기 칸(CropCanvas)의 왼쪽 선을 실제 마우스로 끌면 전역 좌측 스핀·유효 크롭이 바뀐다 · 한 변 최대 45%
  D2 홀짝을 켜면 칸 둘 — 지금 쪽이 든 책 펼침 쌍(짝 왼쪽·홀 오른쪽), 왼쪽 칸 끌기는 짝수 칸만·오른쪽 칸은 홀수 칸만
  A1 [여백 분석해 최적 크롭] — 본문 상자 − 여유 1%, 홀짝이면 좌·우를 홀/짝 따로(제본 여백이 거꾸로)
  A2 2분할 맞춤(fit: 화면 1920×1080·2분할·겹침 10%) — 남는 축(세로 쪽 반쪽이 화면보다 좁으면 좌·우)을 되돌려 화면 채움이 늘고 위·아래는 그대로
  P  순수 함수 best_crop·content_margins 숫자
  D3 틀을 통째로 옮기면 크기 그대로 — 한 변이 45% 에 닿으면 거기서 멈춤(261205-79, 점검 261205-75 M1)
  A3 쪽 비율은 첫 쪽(표지) 뺀 쪽들의 가운데 값 — 첫 쪽만 가로여도 세로 쪽으로 2분할 맞춤(261205-79 J3)
  A4 재는 동안 [확인] 꺼짐 · 창을 닫으면 남은 쪽을 재지 않음(261205-79 J4 ②)
수정 전 코드로 실패(미리보기 칸·단추·함수가 없다 · D3 틀이 커짐 · A3 표지 비율 · A4 닫아도 계속 잼)."""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261206vcrop")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PyQt6.QtCore import QStandardPaths, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "보기 설정 크롭", echo=False)
import fitz

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin(s=0.1):
    t = time.time()
    while time.time() - t < s:
        app.processEvents(); time.sleep(0.01)


root = tempfile.mkdtemp(prefix="vcrop261206_")
pdf = os.path.join(root, "a.pdf")
W_, H_ = 595.0, 842.0
BOX = {1: (140, 100, 520, 760), 0: (60, 100, 440, 760)}     # (x0,y0,x1,y1) — 1-based 홀수쪽(=page0 짝) 오른쪽 치우침
d = fitz.open()
for i in range(4):
    pg = d.new_page(width=W_, height=H_)
    x0, y0, x1, y1 = BOX[(i + 1) % 2]
    pg.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0, 0, 0), fill=(0.2, 0.2, 0.2))
d.save(pdf); d.close()
doc = fitz.open(pdf)


def renderer(p, dpi):
    pix = doc[int(p)].get_pixmap(dpi=int(dpi))
    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(img)


def drag(cv, a, b):
    QTest.mousePress(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
    for k in range(1, 6):
        QTest.mouseMove(cv, QPoint(a.x() + (b.x() - a.x()) * k // 5, a.y() + (b.y() - a.y()) * k // 5))
        app.processEvents()
    QTest.mouseRelease(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)
    spin(0.1)


def edge_pts(cv, side, to_pct):
    """칸의 지금 틀 변(side: 'l'·'r') 가운데 점 → 쪽 폭의 to_pct % 자리."""
    r = cv._img_rect()
    c = cv._crop_rect(r)
    y = int(c.center().y())
    if side == "l":
        a = QPoint(int(round(c.left())), y)
        b = QPoint(int(round(r.left() + r.width() * to_pct / 100.0)), y)
    else:
        a = QPoint(int(round(c.right())), y)
        b = QPoint(int(round(r.right() - r.width() * to_pct / 100.0)), y)
    return a, b


from viewer.widgets import view_settings_dialog as VS
from viewer.widgets.view_settings_dialog import ViewSettingsDialog


def make(page_no, oe=False, fit=None, rend=None):
    kw = dict(page_no=page_no, global_crop=(0, 0, 0, 0), page_crop=(0, 0, 0, 0), has_page_crop=False,
              oddeven=(oe, (0, 0), (0, 0)), preview_pages=[page_no - 1], renderer=rend or renderer,
              pages_for=lambda p: [p], step=lambda cur, dd: (cur + dd) if 0 <= cur + dd < 4 else None)
    try:
        dlg = ViewSettingsDialog(page_count=4, fit=fit, **kw)
    except TypeError:
        dlg = ViewSettingsDialog(**kw)                 # 수정 전 코드 — 인자가 없다
    dlg.resize(1000, 760); dlg.show(); spin(0.3)
    return dlg


try:
    # ---- D1 ----
    dlg = make(1)
    cvs = getattr(dlg, "canvases", None)
    chk(bool(cvs) and cvs[0].isVisible() and not cvs[1].isVisible(), "D1 준비 — 미리보기 칸 하나(쪽 크롭 창 CropCanvas)")
    if cvs:
        a, b = edge_pts(cvs[0], "l", 12)
        drag(cvs[0], a, b)
        chk(abs(dlg.sp_gl.value() - 12) <= 1 and dlg.effective_crop(0)[2] == dlg.sp_gl.value(),
            "D1 왼쪽 선 끌기 → 전역 좌측 스핀·유효 크롭", (dlg.sp_gl.value(), dlg.effective_crop(0)))
        a, b = edge_pts(cvs[0], "r", 60)
        drag(cvs[0], a, b)
        chk(dlg.sp_gr.value() == VS.CROP_MAX, "D1 한 변 최대 45%", dlg.sp_gr.value())
    dlg.close(); spin(0.1)

    # ---- D3: 틀 통째로 옮기기 — 크기 그대로(45%) ----
    dlg = make(1)
    cvs = getattr(dlg, "canvases", None)
    if cvs:
        dlg.sp_gt.setValue(10); dlg.sp_gb.setValue(40); spin(0.2)
        cv = cvs[0]
        r = cv._img_rect()
        c = cv._crop_rect(r)
        mid = QPoint(int(c.center().x()), int(c.center().y()))
        drag(cv, mid, QPoint(mid.x(), int(r.top() - r.height() * 0.3)))      # 위로 끝까지
        t, b = dlg.sp_gt.value(), dlg.sp_gb.value()
        chk(t + b == 50 and b <= VS.CROP_MAX, "D3 위로 끝까지 옮겨도 틀 크기 그대로(위+아래 50)·아래 ≤ 45", (t, b))
        chk((t, b) == (5, 45), "D3 아래 변이 45% 에 닿은 자리에서 멈춤", (t, b))
    dlg.close(); spin(0.1)

    # ---- D2 ----
    dlg = make(3)
    cvs = getattr(dlg, "canvases", None)
    QTest.mouseClick(dlg.chk_oe, Qt.MouseButton.LeftButton); spin(0.3)
    chk(bool(cvs) and getattr(dlg, "_canvas_pages", None) == [1, 2] and cvs[1].isVisible(),
        "D2 홀짝 켬 → 칸 둘: 2쪽(짝) 왼쪽 · 3쪽(홀) 오른쪽", getattr(dlg, "_canvas_pages", None))
    if cvs:
        before = (dlg.sp_ol.value(), dlg.sp_or.value(), dlg.sp_el.value(), dlg.sp_er.value())
        a, b = edge_pts(cvs[0], "r", 20)
        drag(cvs[0], a, b)
        chk(abs(dlg.sp_er.value() - 20) <= 1 and (dlg.sp_ol.value(), dlg.sp_or.value()) == before[:2],
            "D2 왼쪽 칸(짝) 오른 선 → 짝수 우측만", (dlg.sp_ol.value(), dlg.sp_or.value(), dlg.sp_el.value(), dlg.sp_er.value()))
        a, b = edge_pts(cvs[1], "l", 15)
        drag(cvs[1], a, b)
        chk(abs(dlg.sp_ol.value() - 15) <= 1 and abs(dlg.sp_er.value() - 20) <= 1,
            "D2 오른쪽 칸(홀) 왼 선 → 홀수 좌측만", (dlg.sp_ol.value(), dlg.sp_er.value()))
        QTest.mouseClick(dlg.nav.btn_next, Qt.MouseButton.LeftButton); spin(0.2)
        chk(dlg._canvas_pages == [3, None] or dlg._canvas_pages == [3, 4] or dlg._canvas_pages[0] == 3,
            "D2 다음 쪽(4쪽) → 그 쪽이 든 쌍(4쪽 짝 왼쪽)", dlg._canvas_pages)
    dlg.close(); spin(0.1)

    # ---- A1 ----
    def run_auto(dlg):
        btn = getattr(dlg, "btn_auto", None)
        if btn is None:
            return False
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
        t0 = time.time()
        while dlg._auto is not None and time.time() - t0 < 15:
            spin(0.05)
        return dlg._auto is None

    dlg = make(1)
    QTest.mouseClick(dlg.chk_oe, Qt.MouseButton.LeftButton); spin(0.2)
    ok = run_auto(dlg)
    chk(ok, "A1 준비 — 단추로 여백 분석이 끝남")
    if ok:
        # 본문: y 100..760 / 842 → 위 11.9% 아래 9.7%, 홀수(1-based) x 140..520 → 왼 23.5% 오른 12.6%, 짝수 x 60..440 → 10.1%·26.1%
        t, b = dlg.sp_gt.value(), dlg.sp_gb.value()
        chk(abs(t - 11) <= 1 and abs(b - 9) <= 1, "A1 위·아래 = 본문 상자 − 1%", (t, b))
        chk(abs(dlg.sp_ol.value() - 22) <= 1 and abs(dlg.sp_or.value() - 12) <= 1
            and abs(dlg.sp_el.value() - 9) <= 1 and abs(dlg.sp_er.value() - 25) <= 1,
            "A1 홀짝 좌·우를 따로(제본 여백이 거꾸로)",
            (dlg.sp_ol.value(), dlg.sp_or.value(), dlg.sp_el.value(), dlg.sp_er.value()))
        chk("4" in dlg.lbl_auto.text(), "A1 알림 줄에 분석 쪽 수", dlg.lbl_auto.text())
    dlg.close(); spin(0.1)

    # ---- A2 ----
    fit = {"w": 1920, "h": 1080, "split": True, "overlap": 0.1}
    dlg = make(1, fit=fit)
    ok = run_auto(dlg)
    if ok:
        t, b, l, r = dlg.sp_gt.value(), dlg.sp_gb.value(), dlg.sp_gl.value(), dlg.sp_gr.value()
        tight = VS.best_crop([(p, VS.content_margins(renderer(p, 30).toImage())) for p in range(4)], False, None, None)
        chk(abs(t - tight["t"]) <= 1 and abs(b - tight["b"]) <= 1, "A2 위·아래는 본문 상자 그대로(세로 쪽 반쪽은 폭이 남음)",
            (t, b, tight["t"], tight["b"]))
        chk(l + r < tight["l"] + tight["r"], "A2 좌·우를 되돌려 화면을 더 채움(본문은 안 자름)", (l, r, tight["l"], tight["r"]))
        chk("겹침" in dlg.lbl_auto.text() and "%" in dlg.lbl_auto.text(), "A2 알림 줄에 화면 채움·겹침", dlg.lbl_auto.text())
    else:
        chk(False, "A2 여백 분석")
    dlg.close(); spin(0.1)

    # ---- A3: 첫 쪽(표지)만 가로 — 쪽 비율은 나머지 쪽의 가운데 값 ----
    def rend_cover(p, dpi):
        pm = renderer(p, dpi)
        if int(p) == 0:                                   # 표지 — 가로로 긴 그림
            return pm.scaled(pm.height(), pm.width())
        return pm

    dlg = make(2, fit=fit, rend=rend_cover)
    ok = run_auto(dlg)
    chk(ok and "겹침" in dlg.lbl_auto.text(), "A3 첫 쪽만 가로여도 세로 쪽으로 2분할 맞춤(알림에 겹침)", dlg.lbl_auto.text())
    dlg.close(); spin(0.1)
    asp = getattr(VS, "page_aspect", None)
    chk(asp is not None and abs(asp([(0, 1.6), (1, 0.7), (2, 0.71), (3, 0.69)]) - 0.7) < 1e-9
        and asp([(0, 1.6)]) == 1.6 and asp([]) is None
        and abs(asp([(0, 1.6)] + [(k, 0.7 if k < 6 else 2.0) for k in range(1, 9)]) - 0.7) < 1e-9,
        "A3 page_aspect — 첫 쪽 뺀 앞 AUTO_ASPECT_PAGES 쪽 가운데 값 · 첫 쪽뿐이면 그 쪽")
    if asp is not None:
        chk(getattr(VS, "AUTO_ASPECT_PAGES", None) == 5, "A3 AUTO_ASPECT_PAGES = 5")
        r1 = VS.best_crop([(1, (10.0, 10.0, 10.0, 10.0))], False, fit, 1.0)
        r2 = VS.best_crop([(1, (10.0, 10.0, 10.0, 10.0))], False, dict(fit, split=False), 1.0)
        chk(r1["fill"] != r2["fill"], "A3 정사각 쪽(높이 = 폭)도 세로 — 2분할 맞춤(발표 _page_is_split 과 같게)",
            (r1["fill"], r2["fill"]))

    # ---- A4: 재는 동안 [확인] 꺼짐 · 닫으면 멈춤 ----
    calls = []

    def rend_slow(p, dpi):
        calls.append(int(p))
        return renderer(p, dpi)

    dlg = make(1, rend=rend_slow)
    from PyQt6.QtWidgets import QDialogButtonBox
    okb = dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
    QTest.mouseClick(dlg.btn_auto, Qt.MouseButton.LeftButton)
    app.processEvents()
    chk(dlg._auto is not None and not okb.isEnabled(), "A4 재는 동안 [확인] 꺼짐", (dlg._auto is not None, okb.isEnabled()))
    n0 = len(calls)
    QTest.keyClick(dlg, Qt.Key.Key_Escape); spin(0.3)
    chk(not dlg.isVisible() and dlg._auto is None and len(calls) == n0, "A4 Esc 로 닫으면 남은 쪽을 재지 않음",
        (dlg.isVisible(), dlg._auto is not None, n0, len(calls)))
    dlg2 = make(1)
    ok = run_auto(dlg2)
    okb2 = dlg2.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
    chk(ok and okb2.isEnabled(), "A4 다 재면 [확인] 다시 켜짐")
    dlg2.close(); spin(0.1)

    # ---- P ----
    bc = getattr(VS, "best_crop", None)
    if bc is None:
        chk(False, "P best_crop 함수")
    else:
        res = bc([(0, (20.0, 10.0, 15.0, 5.0)), (1, (12.0, 30.0, 5.0, 15.0))], True, None, None)
        chk((res["t"], res["b"]) == (11, 9) and res["odd"] == (14, 4) and res["even"] == (4, 14), "P 변마다 가장 작은 여백 − 1%·홀짝 따로", res)
        chk(bc([(0, None)], False, None, None) is None, "P 빈 쪽만이면 None")
        img = QImage(100, 200, QImage.Format.Format_RGB888); img.fill(0xFFFFFF)
        for y in range(40, 160):
            for x in range(20, 70):
                img.setPixel(x, y, 0x000000)
        m = VS.content_margins(img)
        chk(m is not None and abs(m[0] - 20) < 0.6 and abs(m[1] - 20) < 0.6 and abs(m[2] - 20) < 1.1 and abs(m[3] - 30) < 1.1,
            "P content_margins", m)
finally:
    doc.close()
    import shutil
    shutil.rmtree(root, ignore_errors=True)

print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7.2 #26
