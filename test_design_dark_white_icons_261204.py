# -*- coding: utf-8 -*-
"""261204-41(디자인 SOT §4.5 'WHITE_IN_DARK'): 다크 테마에서 텍스트 창 그림 단추 계열·mp3 음표 그림은 흰색(아이콘 전경).

사용자 지시(2026-12-04): '하이라이트 이외의 다른 아이콘을 다크모드에서 흰색으로 만들어. 그리고, 다른 메뉴에서도 마찬가지로 적용해.
… 이것(mp3 음표)도 다크모드에서 흰색으로 바꿔'. 범위 결정: '사진1·사진2 에 있는 버튼만 — 캡쳐·읽기 아이콘은 해당하지 않아',
여러 색 파일 탭 그림은 '지금 색 그대로'.

실제 MainWindow 에서 apply_theme 으로 테마를 바꾸고 실제 단추의 그림 화소를 본다.
A 그림 함수: 여덟 그림이 다크에서 흰색, 라이트에서 ▶ 파랑 · 빼는 그림(하이라이트·카메라·▶·■·플로피)은 다크에서도 종전 색
B 실제 단추: 다크로 바꾸면 텍스트 창 OCR·도구 탭 OCR·일괄 OCR·mp3 음표가 흰색, 캡처 카메라는 파랑 그대로 · 라이트로 돌리면 파랑
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QWidget

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_dark_white_icons_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "다크 흰색 그림", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def share(icon, color, px=32):
    """진한 화소 가운데 color 에 가까운 몫(0~1)과 진한 화소 수."""
    im = icon.pixmap(px, px).toImage()
    want = QColor(color)
    n = near = 0
    for y in range(im.height()):
        for x in range(im.width()):
            c = im.pixelColor(x, y)
            if c.alpha() > 200:
                n += 1
                if abs(c.red() - want.red()) + abs(c.green() - want.green()) + abs(c.blue() - want.blue()) < 60:
                    near += 1
    return (near / n if n else 0.0), n


fx.autotag_off()
from viewer.widgets import icons as I

WHITE, BLUE_D, BLUE_L = I.fg_color(True), I.ACCENT["play"][True], I.ACCENT["play"][False]
SET = ["ocr", "ocr_redo", "ocr_batch", "bm_add", "pdf_in", "translate", "mp3"]
for n in SET:
    sd, nd = share(I.color_icon(n, True, 32, dpr=1.0), WHITE)
    sl, nl = share(I.color_icon(n, False, 32, dpr=1.0), BLUE_L)
    chk(nd > 30 and sd >= 0.8, "A1 %s 다크 = 흰색" % n, "%.2f %d" % (sd, nd))
    chk(nl > 30 and sl >= 0.8, "A2 %s 라이트 = ▶ 파랑 그대로" % n, "%.2f %d" % (sl, nl))
sd, _ = share(I.color_icon("docx_add", True, 32, dpr=1.0), WHITE)
chk(sd > 0.05, "A3 docx_add 다크 — ✚ 가 흰색(형식 배지는 형식 색)", "%.2f" % sd)
for n, col in (("camera", BLUE_D), ("play", BLUE_D), ("stop", I.ACCENT["stop"][True]), ("highlighter", None)):
    ic = I.color_icon(n, True, 32, dpr=1.0)
    if col:
        s, k = share(ic, col)
        chk(k > 30 and s >= 0.6, "A4 %s 다크는 종전 색 그대로" % n, "%.2f %d" % (s, k))
    sw, _k = share(ic, WHITE)
    chk(sw < 0.2, "A5 %s 다크에서 흰색이 아니다" % n, "%.2f" % sw)
sd, nd = share(I.color_icon("camera_view", True, 32, dpr=1.0), WHITE)
chk(nd > 30 and sd >= 0.8, "A7 camera_view 다크 = 흰색(보기 탭 캡처창, 261204-42)", "%.2f %d" % (sd, nd))
sw, _k = share(I.color_icon("save", True, 32, dpr=1.0), WHITE)
sb, _k = share(I.color_icon("save", True, 32, dpr=1.0), BLUE_D)
chk(sb > 0.3, "A6 파일 탭 플로피는 다크에서도 파랑(지금 색 그대로)", "%.2f %.2f" % (sb, sw))

from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()


def buttons():
    tp = mw.text_panel
    ocr_tab = mw._cmds.get("tools.ocr") or next((a for a, nm, _c in getattr(mw, "_tools_icon_acts", ()) if nm == "ocr"), None)
    mp3s = [w for w in mw.findChildren(QWidget) if w.property("colorIcon") == "mp3"]
    cams = [w for w in mw.findChildren(QWidget) if w.property("colorIcon") == "camera"]
    return tp.btn_ocr, ocr_tab, mw._cmds.get("tools.study_and_bookmarks"), mp3s, cams


for theme, want, other in (("dark", WHITE, BLUE_D), ("light", BLUE_L, WHITE)):
    mw.apply_theme(theme); app.processEvents()
    b_ocr, a_ocr, a_batch, mp3s, cams = buttons()
    s, k = share(b_ocr.icon(), want)
    chk(k > 30 and s >= 0.7, "B1 %s 텍스트 창 OCR 그림 단추" % theme, "%.2f %d" % (s, k))
    chk(a_ocr is not None, "B2 도구 탭 OCR 액션 있음")
    if a_ocr is not None:
        s, k = share(a_ocr.icon(), want)
        chk(k > 15 and s >= 0.7, "B2 %s 도구 탭 OCR" % theme, "%.2f %d" % (s, k))
    s, k = share(a_batch.icon(), want)
    chk(k > 15 and s >= 0.7, "B3 %s 도구 탭 일괄 OCR" % theme, "%.2f %d" % (s, k))
    chk(bool(mp3s), "B4 mp3 음표 단추 있음")
    for w in mp3s[:2]:
        s, k = share(w.icon(), want)
        chk(k > 15 and s >= 0.7, "B4 %s mp3 음표" % theme, "%.2f %d" % (s, k))
    for w in cams[:1]:
        s, k = share(w.icon(), WHITE)
        chk(s < 0.2, "B5 %s 캡처 카메라는 흰색이 아니다(제외)" % theme, "%.2f" % s)
    # G 261204-42 덧붙임(결정 '보기 탭 단추만'): 보기 탭 '캡처창' 단추 카메라만 다크에서 흰색, 라이트는 ▶ 파랑
    a_shot = mw._cmds.get("view.shot")
    chk(a_shot is not None and mw._tab_icon_cmds.get("view.shot") == ("camera_view", True), "G1 보기 탭 캡처창 = camera_view",
        str(mw._tab_icon_cmds.get("view.shot")))
    if a_shot is not None:
        s, k = share(a_shot.icon(), want)
        chk(k > 15 and s >= 0.7, "G2 %s 보기 탭 캡처창 카메라" % theme, "%.2f %d" % (s, k))
    caps = getattr(mw, "_cap_btns", [])
    chk(bool(caps), "G3 본문 도구 줄 캡처 단추 있음")
    for cap in caps[:1]:
        s, k = share(cap.icon(), WHITE)
        chk(s < 0.2, "G3 %s 본문 도구 줄 캡처 카메라는 흰색이 아니다" % theme, "%.2f" % s)

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
