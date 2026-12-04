# -*- coding: utf-8 -*-
"""261204-36(디자인 SOT §4.2·§4.5 '도구 탭 … PDF 묶음'): 도구 탭 PDF 묶음 다섯 단추 = 그림 + 글자.

사용자 지시(2026-12-04): '이미지, 병합, 다단, 암호화, 전자서명 버튼의 아이콘을 만들어서 넣어 — 해당 기능을 보여줄수 있고,
작은 아이콘으로 넣었을 때 바로 이해되는 그림'. 결정: 이미지 = 종이 + 산(해 없음), 병합 = 합류 화살표, 다단 = 한 장에 2×2,
암호화 = 자물쇠, 전자서명 = 꾸미기 줄 `sign` 재사용 — 모두 ① 단색 라인.

실제 MainWindow 의 도구 탭 줄(RibbonRow)에 놓인 단추로 본다.
A 다섯 액션 모두 그림이 있고, 도구 탭 줄의 단추가 그림 + 글자(TextBesideIcon)·글자 그대로(이미지·병합·다단·암호화·전자서명)
B 그림 다섯이 서로 다르고, 새 그림은 비슷한 옛 그림(image·two_page)과도 다르다 · 이미지 그림에 해(동그라미) 없음
C 다크로 바꾸면 밝은 색(#e8e8e8)으로 다시 칠한다 · 라이트는 #444444
"""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_tools_pdf_icons_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "도구 탭 PDF 아이콘", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def img_of(icon, px=26):
    return icon.pixmap(px, px).toImage()


def inked(img):
    """그림 칸의 진한 화소 색들(알파 > 160)."""
    out = []
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() > 160:
                out.append(c)
    return out


def mean_light(img):
    cs = inked(img)
    return sum(c.lightness() for c in cs) / len(cs) if cs else -1


fx.autotag_off()
from viewer.app import MainWindow
from viewer.widgets.icons import themed_icon
mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
fx.autotag_off(mw)
mw.apply_theme("light"); app.processEvents()

WANT = ["이미지", "병합", "다단", "암호화", "전자서명"]
acts = list(getattr(mw, "_tools_pdf_icon_acts", ()))
chk(len(acts) == 5, "A0 도구 탭 PDF 묶음 다섯 단추 목록", str(len(acts)))
# 도구 탭 줄에 실제로 놓인 단추(리본 줄은 짧은 이름을 단추 글로 쓴다)
from viewer.widgets.ribbon import RibbonRow
tool_btns = {}
for rr in mw.findChildren(RibbonRow):
    if not rr.use_short:                         # 짧은 이름을 쓰는 줄(파일·도구 탭)만 — 모음은 긴 이름
        continue
    for a in rr.actions():                      # 도구 탭이 앞에 없어도(숨은 줄) 놓인 단추를 본다
        w = rr.widgetForAction(a)
        if isinstance(w, QToolButton) and not w.property("ribbonSpacer"):
            tool_btns.setdefault(id(a), []).append(w)
by_short = {}
for a, name in acts:
    for w in tool_btns.get(id(a), []):
        by_short[w.text()] = (a, name)
chk(sorted(by_short) == sorted(WANT), "A1 도구 탭 줄의 이미지·병합·다단·암호화·전자서명 단추", str(sorted(by_short)))
for short in WANT:
    a, name = by_short.get(short, (None, None))
    if a is None:
        chk(False, "A2 %s 액션 있음" % short)
        continue
    ws = tool_btns.get(id(a), [])
    chk(not a.icon().isNull(), "A2 %s 액션에 그림" % short)
    chk(bool(ws) and all(w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon for w in ws),
        "A3 %s 단추는 그림 + 글자" % short, str([w.toolButtonStyle() for w in ws]))
    chk(bool(ws) and all(w.text() == short for w in ws), "A4 %s 단추 글자 그대로" % short, str([w.text() for w in ws]))

# B 서로 다른 그림
names = [n for _a, n in acts]
chk(sorted(names) == sorted(["img2pdf", "merge", "nup", "lock", "sign"]), "B0 그림 이름", str(names))
NEW = ["img2pdf", "merge", "nup", "lock", "sign"]
imgs = {n: img_of(themed_icon(n, False, 32, dpr=1.0), 32) for n in NEW + ["image", "two_page"]}
distinct = all(imgs[x] != imgs[y] for i, x in enumerate(NEW) for y in NEW[i + 1:])
chk(distinct, "B1 다섯 그림이 서로 다르다")
chk(imgs["img2pdf"] != imgs["image"] and imgs["nup"] != imgs["two_page"], "B2 이미지·다단 그림은 옛 image·two_page 와 다르다")
# 이미지 그림: 종이 위쪽 가운데(옛 시안의 해 자리, 32px 의 x 10~16·y 7~13)는 비어 있다
sun = [(x, y) for x in range(10, 17) for y in range(7, 14) if imgs["img2pdf"].pixelColor(x, y).alpha() > 120]
chk(not sun, "B3 이미지 그림에 해 없음(사용자 '복잡해')", str(sun[:5]))
for n in ("img2pdf", "merge", "nup", "lock"):
    chk(len(inked(imgs[n])) >= 40, "B4 %s 그림이 비지 않음" % n, str(len(inked(imgs[n]))))

# C 테마
light = {n: mean_light(img_of(a.icon())) for a, n in acts}
chk(all(0 <= v < 120 for v in light.values()), "C1 라이트 = 짙은 회색(#444)", str(light))
mw.apply_theme("dark"); app.processEvents()
dark = {n: mean_light(img_of(a.icon())) for a, n in acts}
chk(all(v > 180 for v in dark.values()), "C2 다크로 바꾸면 밝은 색(#e8e8e8)으로 다시 칠함", str(dark))
mw.apply_theme("light"); app.processEvents()

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
