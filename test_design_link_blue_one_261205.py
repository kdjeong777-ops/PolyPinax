# -*- coding: utf-8 -*-
"""261205-42(점검 261205-39 L4): 링크 파랑·발표 패널 바탕은 `theme` 토큰 한 곳 — 디자인 SOT §2.5.

  B1 theme 에 토큰이 있다 — LINK_BLUE·LINK_BLUE_ON_DARK·PRES_PANEL_BG, 반투명 꼴 `rgba(색, 알파)`
  B2 점검이 짚은 자리(서명 자리 상자·발표 우측 패널·발표 썸네일 패널·색 아이콘 표)에 값 사본이 없다 — 토큰을 쓴다
  B3 그 자리 값이 토큰과 같다(색 아이콘 ▶ 라이트·다크, 서명 자리 테두리, 발표 패널 CSS)
**수정 전 코드로 실패**(PRES_PANEL_BG·rgba 없음, 사본 남음).
"""
import os, re, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


from viewer import theme
chk(getattr(theme, "LINK_BLUE", None) == "#1565c0" and getattr(theme, "LINK_BLUE_ON_DARK", None) == "#5aa0f0",
    "B1 링크 파랑·다크 짝 토큰")
chk(getattr(theme, "PRES_PANEL_BG", None) == "#2b2b2b", "B1 발표 패널 바탕 토큰 PRES_PANEL_BG")
rg = getattr(theme, "rgba", None)
chk(callable(rg) and rg(theme.LINK_BLUE, 0.85) == "rgba(21,101,192,0.85)", "B1 반투명 꼴 theme.rgba")

COPY = re.compile(r"#1565c0|#5aa0f0|#2b2b2b|21,\s*101,\s*192", re.I)
SPOTS = {
    "viewer/widgets/sign_draft_layer.py": None,
    "viewer/widgets/pres_side_panel.py": None,
    "viewer/widgets/icons.py": "ACCENT = ",                 # 색 아이콘 표 줄
    "viewer/widgets/presentation.py": "_PresThumbPanel",    # 썸네일 패널(그 클래스 안)
}
for rel, only in SPOTS.items():
    src = open(os.path.join(HERE, rel), encoding="utf-8").read()
    if only == "_PresThumbPanel":
        a = src.find("class _PresThumbPanel")
        b = src.find("\nclass ", a + 10)
        src = src[a:b if b > 0 else len(src)]
        hits = [ln.strip() for ln in src.splitlines() if COPY.search(ln)]
    elif only:
        hits = [ln.strip() for ln in src.splitlines() if ln.lstrip().startswith(only) and COPY.search(ln)]
    else:
        hits = [ln.strip() for ln in src.splitlines() if COPY.search(ln) and not ln.lstrip().startswith("#")]
    chk(not hits, "B2 %s 에 값 사본 없음" % rel, str(hits[:3]))

from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer.widgets import icons, sign_draft_layer, pres_side_panel
chk(icons.ACCENT["play"] == {False: theme.LINK_BLUE, True: theme.LINK_BLUE_ON_DARK}, "B3 색 아이콘 ▶ 파랑 = 토큰", str(icons.ACCENT["play"]))
chk(sign_draft_layer.ACCENT == theme.LINK_BLUE, "B3 서명 자리 테두리 = 토큰")
css = pres_side_panel._CSS
chk(theme.PRES_PANEL_BG in css and theme.rgba(theme.LINK_BLUE, 0.85) in css, "B3 발표 패널 CSS 가 토큰 값", css[:120])

print()
print("실패 %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
