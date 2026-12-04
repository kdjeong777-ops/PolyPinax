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
coll_btns = {}
for rr in mw.findChildren(RibbonRow):
    if rr.collection:                            # 261204-46: 모음 줄은 '그림만 보기'(기본 켬)로 그림만 — 아래 A5 에서 따로
        for a in rr.actions():
            w = rr.widgetForAction(a)
            if isinstance(w, QToolButton) and not w.property("ribbonSpacer"):
                coll_btns.setdefault(id(a), []).append(w)
        continue
    if not rr.use_short:                         # 짧은 이름을 쓰는 줄(파일·도구 탭)만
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
    cw = coll_btns.get(id(a), [])
    chk(all(w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly for w in cw),
        "A5 %s 모음 줄에 있으면 그림만(261204-46 그림만 보기 기본 켬)" % short, str([w.toolButtonStyle() for w in cw]))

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

# D 261204-37: 변환·환경설정·설치·설정 — 변환 = convert(⇄), 환경설정 = gear(재사용), 설치·설정 = install. 변환은 파일 탭에도
WANT2 = {"변환": "convert", "환경설정": "gear", "설치·설정": "install"}
acts2 = list(getattr(mw, "_tools_setup_icon_acts", ()))
chk(sorted(n for _a, n in acts2) == sorted(WANT2.values()), "D0 변환·환경설정·설치·설정 그림 목록", str([n for _a, n in acts2]))
for a, name in acts2:
    ws = tool_btns.get(id(a), [])
    texts = sorted({w.text() for w in ws})
    chk(bool(ws) and all(w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon for w in ws)
        and not a.icon().isNull(), "D1 %s 단추는 그림 + 글자" % name, str([(w.text(), w.toolButtonStyle()) for w in ws]))
    chk(any(WANT2.get(t) == name for t in texts), "D2 %s 그림이 맞는 단추(%s)" % (name, texts))
    chk(img_of(a.icon(), 32) == img_of(themed_icon(name, False, 13, dpr=2.0), 32), "D3 %s 그림 = themed_icon(%s)" % (name, name))
if acts2:
    exp = next((a for a, n in acts2 if n == "convert"), None)
    chk(exp is getattr(mw, "act_export", None) and len(tool_btns.get(id(exp), [])) >= 2,
        "D4 변환은 파일 탭과 같은 액션 — 두 탭 단추 모두 그림", str(len(tool_btns.get(id(exp), []))))
cimg = {n: img_of(themed_icon(n, False, 32, dpr=1.0), 32) for n in ("convert", "install", "gear", "merge")}
chk(cimg["convert"] != cimg["merge"] and cimg["install"] != cimg["convert"] and len(inked(cimg["install"])) >= 40
    and len(inked(cimg["convert"])) >= 40, "D5 convert·install 그림이 비지 않고 서로·병합과 다르다")
mw.apply_theme("dark"); app.processEvents()
chk(all(mean_light(img_of(a.icon())) > 180 for a, _n in acts2) and acts2, "D6 다크로 바꾸면 밝게 다시 칠함")
mw.apply_theme("light"); app.processEvents()

# E 261204-37 확대: 메뉴 탭 모든 줄에 그림 없는 단추가 없다(숨김 '기타 ▾' 는 글자), 줄마다 그림 크기 FAV_ICON_PX, 일괄 OCR 이 OCR 앞
from viewer.widgets.icons import FAV_ICON_PX, color_icon
rb = mw._ribbon
rev = {id(a): cid for cid, a in mw._cmds.items()}
bare = []
for key in rb._order:
    rb.select(key); app.processEvents()
    row = rb._rows[key]
    chk(row.iconSize().height() == FAV_ICON_PX, "E1 %s 줄 그림 크기 = FAV_ICON_PX" % key, str(row.iconSize()))
    for a in row.actions():
        w = row.widgetForAction(a)
        if a.isSeparator() or not isinstance(w, QToolButton) or w.property("ribbonSpacer") or not w.isVisible():
            continue
        if a.icon().isNull() or w.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly:
            bare.append("%s:%s" % (key, w.text()))
chk(not bare, "E2 메뉴 탭에 그림 없는 단추가 없다", str(bare))
tab = getattr(mw, "_tab_icon_cmds", {})
chk(len(tab) >= 20, "E3 명령 id → 그림 표", str(len(tab)))
for cid, (name, colored) in tab.items():
    a = mw._cmds.get(cid)
    if a is None:
        chk(False, "E4 %s 명령 있음" % cid)
        continue
    want = color_icon(name, False, FAV_ICON_PX) if colored else themed_icon(name, False, FAV_ICON_PX, dpr=2.0)
    chk(img_of(a.icon(), 26) == img_of(want, 26), "E4 %s 그림 = %s" % (cid, name))
NEW37 = ["one_page", "text", "patent", "flatten", "manage", "dict_web", "tag", "reindex", "update", "info"]   # ocr_batch 는 -39 에 색 그림으로(F)
nimg = {n: img_of(themed_icon(n, False, 32, dpr=1.0), 32) for n in NEW37 + ["gear", "two_page", "file", "book"]}
chk(all(len(inked(nimg[n])) >= 30 for n in NEW37), "E5 새 그림이 비지 않음", str({n: len(inked(nimg[n])) for n in NEW37}))
chk(all(nimg[x] != nimg[y] for i, x in enumerate(NEW37) for y in NEW37[i + 1:])
    and nimg["manage"] != nimg["gear"] and nimg["one_page"] != nimg["two_page"], "E6 새 그림이 서로·옛 그림(gear·two_page)과 다르다")
sa_l, sa_d = img_of(color_icon("save_as", False, 32, dpr=1.0), 32), img_of(color_icon("save_as", True, 32, dpr=1.0), 32)
chk(sa_l != img_of(color_icon("save", False, 32, dpr=1.0), 32) and sa_l != sa_d, "E7 다른 이름 = 플로피 + 연필, 테마 따라 다름")
trow = rb._rows["tools"]
order = [trow.widgetForAction(a).text() for a in trow.actions()
         if isinstance(trow.widgetForAction(a), QToolButton) and not trow.widgetForAction(a).property("ribbonSpacer")]
chk("일괄 OCR" in order and "OCR" in order and order.index("일괄 OCR") < order.index("OCR"), "E8 일괄 OCR 이 OCR 앞", str(order[:4]))
mw.apply_theme("dark"); app.processEvents()
dv = mean_light(img_of(mw._cmds["help.about"].icon()))
chk(dv > 180, "E9 다크로 바꾸면 탭 그림도 밝게(정보)", str(dv))
mw.apply_theme("light"); app.processEvents()

# F 261204-39: OCR 계열 그림(ocr·ocr_redo·ocr_batch)에 글자가 없다(스캔 틀 + T), 일괄 OCR 은 같은 ▶ 색 계열
from PyQt6.QtGui import QPainter, QPixmap, QColor
import viewer.widgets.icons as IC


class TextSpy(QPainter):
    texts = []

    def drawText(self, *a):
        TextSpy.texts.append(a[-1])
        return super().drawText(*a)


for nm in ("ocr", "ocr_batch", "ocr_redo"):
    fn = IC._COLOR_DRAW.get(nm) or IC._DRAW.get(nm)
    chk(fn is not None, "F1 %s 그림 함수 있음" % nm)
    if fn is None:
        continue
    TextSpy.texts = []
    px = QPixmap(32, 32); px.fill(Qt.GlobalColor.transparent)
    sp = TextSpy(px); sp.scale(2, 2); fn(sp, QColor("#1a73e8")); sp.end()
    chk(not TextSpy.texts, "F2 %s 그림에 글자를 쓰지 않는다" % nm, str(TextSpy.texts))
for dark in (False, True):
    want_c = QColor(IC.fg_color(True) if dark else IC.ACCENT["play"][False])   # 261204-41: 다크는 흰색
    im = img_of(color_icon("ocr_batch", dark, 32, dpr=1.0), 32)
    ink = [(x, y) for y in range(im.height()) for x in range(im.width()) if im.pixelColor(x, y).alpha() > 200]
    near = [1 for x, y in ink if sum(abs(a - b) for a, b in zip(im.pixelColor(x, y).getRgb()[:3], want_c.getRgb()[:3])) < 60]
    chk(len(ink) > 40 and len(near) >= 0.8 * len(ink), "F3 일괄 OCR 그림 = OCR 계열 색(%s)" % ("다크" if dark else "라이트"), "%d %d" % (len(ink), len(near)))
oi = img_of(color_icon("ocr", False, 32, dpr=1.0), 32)
chk(oi != img_of(color_icon("ocr_batch", False, 32, dpr=1.0), 32), "F4 OCR·일괄 OCR 그림이 다르다")
chk(mw._tab_icon_cmds.get("tools.study_and_bookmarks") == ("ocr_batch", True), "F5 도구 탭 일괄 OCR = 색 그림 ocr_batch")

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
