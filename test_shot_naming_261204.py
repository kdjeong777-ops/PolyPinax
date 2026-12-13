# -*- coding: utf-8 -*-
"""261204-42(스크린샷 SOT §1 '이름', 다국어 SOT §7 용어): 화면 글 '스크린샷' → '캡처', 그 창 이름은 '캡처창'(en 'Captures').

사용자 지시(2026-12-04): '스크린샷-> 캡쳐창'. 결정: 화면 글 모두 '캡처'(앱 표준 표기), 창 이름은 '캡처창', 영어는 'Captures'.
그대로 두는 것: 태그 값 `스크린샷`(저장 데이터)·기본 파일 이름 `스크린샷.pdf`·설정 키·명령 id.

A 실제 창: 보기 탭 단추·창 머리 제목·단축키 이름(Ctrl+6)·환경설정 칸 이름이 '캡처창', 2단 ▾ 항목 '캡처', 썸네일 우클릭 '캡처 붙여넣기'
B 영어: 같은 글이 'Captures'·'Paste Captures'
C 화면 글 전부: viewer 의 tr·trp·trn·tr_noop 문자열 중 '스크린샷' 은 허용 목록(태그·파일 이름)뿐 · 도움말에도 태그 줄 하나뿐
"""
import ast, os, sys, pathlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_shot_naming_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "캡처창 이름", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


# ---- C (소스 전부 — 실제 창이 모든 글을 띄우지는 못하므로 tr 키 전체를 본다) ----
ALLOW = {"스크린샷.pdf",                                         # 기본 파일 이름(다국어 SOT §5 — 디스크에 남는 값)
         "스크린샷",                                              # tag_rules_panel 의 태그 갈래 이름 = 태그 값
         "사진 자동 해시태그 (촬영일·지역·장비·스크린샷)",
         "사진 기본 정보(촬영일·지역·장비·스크린샷)로 붙은 태그 — 사진에서 다시 읽어 붙으므로 고치거나 지울 수 없습니다"}
KW = {"tr", "trp", "trn", "tr_noop"}
found = []
for f in sorted((ROOT / "viewer").rglob("*.py")):
    if "_vendor" in f.parts:
        continue
    tree = ast.parse(f.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) in KW:
            for a in node.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and "스크린샷" in a.value:
                    found.append((f.name, node.lineno, a.value))
bad = [x for x in found if x[2] not in ALLOW]
chk(not bad, "C1 화면 글(tr 키)에 '스크린샷' 이 태그·파일 이름 말고는 없다", str(bad[:6]))
chk(any(x[0] == "tag_rules_panel.py" for x in found), "C2 태그 갈래 이름 '스크린샷' 은 그대로(태그 값)")
hk = (ROOT / "resources" / "help" / "help_ko.html").read_text(encoding="utf-8")
he = (ROOT / "resources" / "help" / "help_en.html").read_text(encoding="utf-8")
chk(hk.count("스크린샷") == 1 and "스크린샷 태그" in hk and "15. 캡처창" in hk, "C3 도움말(ko) — 태그 줄 하나만 남고 절 제목 '캡처창'", str(hk.count("스크린샷")))
chk(he.lower().count("screenshot") == 1 and "15. Captures" in he, "C4 도움말(en) — 'Captures'", str(he.lower().count("screenshot")))

# ---- A ----
fx.autotag_off()
from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
chk(mw.act_toggle_shot.text() == "캡처창", "A1 보기 탭 단추 = 캡처창", mw.act_toggle_shot.text())
rb = mw._ribbon
rb.select("view"); app.processEvents()
row = rb._rows["view"]
texts = [row.widgetForAction(a).text() for a in row.actions() if isinstance(row.widgetForAction(a), QToolButton)]
chk("캡처창" in texts and "스크린샷" not in texts, "A2 보기 탭 줄에 '캡처창'", str(texts))
from PyQt6.QtWidgets import QLabel
labels = [l.text() for l in mw.shot_strip.findChildren(QLabel)]
chk(any("캡처창" in t for t in labels) and not any("스크린샷" in t for t in labels), "A3 창 머리 제목 = 캡처창", str(labels[:5]))
vs = mw._sc_defs.get("view_shot")
chk(vs is not None and vs[0] == "캡처창" and vs[1] == "", "A4 단축키 이름 = 캡처창(261211-70 부터 기본 키 없음 — Ctrl+6 은 검색)", str(vs))
from viewer.widgets import settings_dialog as SDLG
# 261211-94(디자인 SOT §2.14): '캡처창' 쪽은 없애고 '세부 조정' 쪽의 묶음 '캡처창' 으로
_sd = SDLG.SettingsDialog({}, None)
chk("shots" not in [k for k, _v, _g in SDLG.PAGES] and _sd._scrolls["tuning"].widget().isAncestorOf(_sd.spin_screenshot)
    and _sd.spin_screenshot.parentWidget().title() == "캡처창", "A5 환경설정 묶음 이름 = 캡처창(세부 조정 쪽, 261211-94)")
_sd.deleteLater()
kinds = [a.text() for a in mw._split_kind_acts.values()]
chk(kinds == ["PDF", "PIX", "캡처"], "A6 2단 ▾ 항목 = PDF·PIX·캡처", str(kinds))

# ---- B ----
from viewer import i18n
i18n.install(None, "en")
chk(i18n.tr("캡처창") == "Captures" and i18n.tr("캡처 붙여넣기") == "Paste Captures" and i18n.tr("캡처 PDF 저장") == "Save Capture PDF",
    "B1 영어 = Captures·Paste Captures·Save Capture PDF", "%s|%s" % (i18n.tr("캡처창"), i18n.tr("캡처 붙여넣기")))
chk(i18n.tr("스크린샷.pdf") == "Screenshots.pdf", "B2 기본 파일 이름 번역은 그대로")
i18n.install(None, "ko")

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
