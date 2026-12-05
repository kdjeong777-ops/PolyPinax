# -*- coding: utf-8 -*-
"""261205-3(디자인 SOT §2.25): 단추·메뉴 통일 — 텍스트 창 단추가 기준.

사용자 지시(2026-12-05): '텍스트창의 워드 저장 버튼 등의 개선 사항을 프로그램 전반 UI에 통일성 있게 적용해'.
결정: 전부 한 번에 · Word 저장 그림 = 텍스트 창 것(docx_add) · 찾기 이전·다음 = ▲▼ · 편의 C1~C3 모두.

A R1 분할 단추 — 단어장 읽기 [▶ 구간 | ▾] 한 단추, 리본 전자서명 ▾ 분할
B R2 같은 동작 같은 그림 — 단어장 Word = 텍스트 창 Word(docx_add), 단어장 만들기 = vocab, 검색 막대 이전·다음 = ∧ ∨,
  단어장 머리줄 [사전]·[＋]·[사용자] 그림만, 창 아래 확대 단추 그림, 본문 자유곡선·글쓰기 그림
C C1 ▾ 마지막 고른 것 기억 — split_remember 본체가 마지막 갈래, settings 'split_last' 로 저장·되살림
D R5 다크로 바꾸면 C3 도우미 단추가 다시 칠해진다
E R4 짧은 이름 — 캡처창 [복사]·[가져오기], 화면 글에 '캡쳐' 없음
"""
import os, re, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_ui_unify_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "단추 통일", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def img(icon, px=26):
    return icon.pixmap(px, px).toImage()


def lightness(im):
    cs = [im.pixelColor(x, y) for y in range(im.height()) for x in range(im.width()) if im.pixelColor(x, y).alpha() > 160]
    return sum(c.lightness() for c in cs) / len(cs) if cs else -1


from viewer.widgets import icons as I

# ---- C (도우미 단위) ----
runs = []
b = QToolButton()
I.split_remember(b, "t_unify", [("a", "가"), ("b", "나…")], runs.append, tip="팁")
b.click()
chk(runs == ["a"], "C1 처음 본체 = 첫 갈래", str(runs))
acts = b.menu().actions()
chk([a.text() for a in acts] == ["가", "나…"] and acts[0].isChecked(), "C2 ▾ 메뉴 = 갈래, 지금 갈래에 체크")
acts[1].trigger()
b.click()
chk(runs == ["a", "b", "b"] and I.SPLIT_LAST.get("t_unify") == "b", "C3 ▾ 에서 고른 갈래가 본체가 된다", str(runs))
chk("나" in b.toolTip() and "…" not in b.toolTip().split("\n")[-1] and b.toolTip().startswith("팁"), "C4 툴팁 끝에 '누르면: 나'", b.toolTip())
chk(b.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup, "C5 분할 단추(MenuButtonPopup)")
I.split_restore({"t_unify": "a"})
chk(b.menu().actions()[0].isChecked() and "가" in b.toolTip().split("\n")[-1], "C6 split_restore 가 체크·툴팁을 맞춘다", b.toolTip())
I.split_restore({"t_unify": "zz"})
runs.clear(); b.click()
chk(runs == ["a"], "C7 모르는 갈래면 첫 갈래", str(runs))

# ---- A·B·D·E 실제 창 ----
fx.autotag_off()
from viewer.app import MainWindow
mw = MainWindow(); mw.resize(1600, 950); mw.show(); app.processEvents()
sp = mw.study_panel
tp = mw.text_panel

# A
chk(sp.btn_readmode is sp.btn_play and sp.btn_play.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
    and sp.btn_play.menu() is not None, "A1 단어장 읽기 = 분할 단추 하나(재생 구간은 ▾)")
chk(sp.btn_play.text() == sp._read_mode, "A2 단어장 읽기 단추 글 = 지금 재생 구간", repr(sp.btn_play.text()))
sign = [a for a in mw.findChildren(__import__("PyQt6.QtGui", fromlist=["QAction"]).QAction)
        if a.menu() is not None and a.text().replace("&", "") == "전자서명"]
chk(sign and all(a.property("ribbonSplit") for a in sign), "A3 리본 전자서명 ▾ 는 분할 단추(본체 = 서명)", str(len(sign)))

# B
for name, w, spec in (("사전", sp.btn_file_dict, "line:book"), ("새 용어", sp.btn_add, "line:plus"),
                      ("사용자", sp.btn_user_terms, "line:user"), ("단어장 만들기", sp.btn_build, "line:vocab"),
                      ("Word", sp.btn_word, "color:docx_add")):
    chk(w.property("iconSpec") == spec and not w.icon().isNull(), "B1 단어장 [%s] 그림 = %s" % (name, spec), str(w.property("iconSpec")))
chk(all(w.text() == "" or (isinstance(w, QToolButton) and w.toolButtonStyle() == w.toolButtonStyle().ToolButtonIconOnly)
        for w in (sp.btn_file_dict, sp.btn_add, sp.btn_user_terms)), "B2 단어장 머리줄 단추는 그림만(글리프·글 없음)")
chk(img(sp.btn_word.icon(), 16) == img(tp.btn_word.icon(), 16), "B3 단어장 Word = 텍스트 창 Word 저장 그림(같은 화소)")
sb = mw.search_bar
chk(img(sb.btn_prev.icon(), 16) == img(I.themed_icon("chevron_up", accent=True), 16)
    and img(sb.btn_next.icon(), 16) == img(I.themed_icon("chevron_down", accent=True), 16), "B4 검색 막대 이전·다음 = ∧ ∨")
zs = [z.property("iconSpec") for z in mw._zoom_btns]
chk(zs == ["line:zoom_in", "line:zoom_reset", "line:zoom_out"] and all(z.text() == "" for z in mw._zoom_btns),
    "B5 창 아래 확대 단추 = 그림(글리프 + 0 − 없음)", str(zs))
mv = mw.main_view
mv.set_draw_line_mode(2); app.processEvents()
chk(mv._draw_mode_btn.text() == "" and not mv._draw_mode_btn.icon().isNull(), "B6 본문 자유곡선 = 그림(〜 없음)")
mv.set_draw_line_mode(0)
chk(mv._text_btn.text() in ("", None) and not mv._text_btn.icon().isNull(), "B7 본문 글쓰기 = 그림(T 없음)", repr(mv._text_btn.text()))

# E
chk(mw.btn_clip.text() == "복사" and mw.btn_clip_in.text() == "가져오기", "E1 캡처창 [복사]·[가져오기]",
    "%r %r" % (mw.btn_clip.text(), mw.btn_clip_in.text()))
bad = []
for root, _d, files in os.walk(os.path.join(HERE, "viewer")):
    if "_vendor" in root:
        continue
    for f in files:
        if f.endswith(".py"):
            src = open(os.path.join(root, f), encoding="utf-8").read()
            bad += ["%s: %s" % (f, m) for m in re.findall(r'tr\(\s*["\']([^"\']*캡쳐[^"\']*)', src)]
chk(not bad, "E2 화면 글에 '캡쳐' 없음(표기 '캡처')", str(bad[:5]))

# C (텍스트 창 Word 저장 — 본체 = 마지막 고른 범위)
got = []
tp.exportWordRequested.connect(got.append)
I.SPLIT_LAST.pop("text_word", None)
tp.btn_word.click()
[a for a in tp.btn_word.menu().actions() if a.text() == "문서 전체"][0].trigger()
tp.btn_word.click()
chk(got == ["page", "all", "all"] and tp.btn_word.toolTip().endswith("문서 전체"),
    "C9 텍스트 창 Word 저장 본체 = 처음 현재 쪽, ▾ 에서 고른 '문서 전체' 뒤로는 그것", str(got) + " " + tp.btn_word.toolTip()[-20:])
tp.exportWordRequested.disconnect(got.append)

# C (실제 저장)
I.SPLIT_LAST["t_unify"] = "b"
chk(mw._build_settings_payload().get("split_last", {}).get("t_unify") == "b", "C8 settings 'split_last' 로 저장")

# D
light0 = lightness(img(sp.btn_add.icon()))
mw.apply_theme("dark"); app.processEvents()
light1 = lightness(img(sp.btn_add.icon()))
chk(light1 > light0 + 60, "D1 다크로 바꾸면 도우미 단추(＋)를 밝게 다시 칠함", "%.0f → %.0f" % (light0, light1))
chk(lightness(img(mw._zoom_btns[0].icon())) > 150, "D2 확대 단추도 다크 그림")
mw.apply_theme("light"); app.processEvents()

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
