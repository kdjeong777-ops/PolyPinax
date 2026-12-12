# -*- coding: utf-8 -*-
"""발표 SOT §6·§6.7·§6.9, 디자인 SOT §2.25 C4 — 띠 단추 정리 (261211-40).

사용자 지시: "설정에 바탕색 항목을 제일 위에 추가(바탕색 설정)" · "바탕색 버튼 삭제" · "설정의 '보기 설정' → '보기 크롭 설정'" ·
"'링크실행'을 '단어장' 버튼 왼쪽으로 이동" · "버튼의 글자 크기를 동일하게 수정".

실제 발표 창·실제 톱니 단추 누르기·실제 메뉴 항목·실제 읽기 단추 끼우기(set_read_button)로 본다.
  B1 띠에 '바탕색' 단추가 없다
  B2 톱니 메뉴 맨 위가 '바탕색 설정 ▸'(네 값), '검은색' 을 고르면 발표 바탕이 검은색으로 바뀌고 pageColorChanged 가 난다
  B3 '링크실행' 이 '단어장' 바로 왼쪽(띠 줄 차례·화면 자리)
  B4 글 있는 단추(링크실행·단어장·우측 패널·읽기)의 그려지는 글꼴 크기·굵기가 모두 같다
  B5 톱니·우클릭 메뉴의 '보기 크롭 설정' 이 보기 크롭 창 신호를 내고, 그 창 제목도 '보기 크롭 설정'
  B6 사진 슬라이드쇼(_photo)에는 '바탕색 설정' 이 없다(톱니·우클릭이 같은 함수 _add_page_color_item — 톱니로 본다)
  B7 실제 우클릭 메뉴 보기 묶음 맨 위에도 같은 '바탕색 설정 ▸', 고르면 바탕이 바뀐다(사용자 결정 '우클릭에도 넣어')
수정 전 코드로 B1~B5·B7 실패(12항목 — 종전 글 높이 링크실행 16·읽기 15·단어장·우측 패널 12). B6 은 지킴 검사."""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu, QPushButton, QToolButton, QAbstractButton
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtTest import QTest
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer.widgets.presentation import PresentationWindow

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def spin(sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        time.sleep(0.01)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_barorder_"))
d = fitz.open()
for i in range(3):
    d.new_page(width=595, height=842).insert_text((60, 100), "page %d" % (i + 1), fontsize=30)
pdf = tmp / "띠.pdf"
d.save(str(pdf)); d.close()

pw = PresentationWindow(str(pdf), 0, None, page_color="default")
pw.resize(1400, 720); pw.show()
spin(0.3)
read_btn = QToolButton()
read_btn.setText("▶ 전체")
pw.set_read_button(read_btn)               # 실제 앱이 pres_read.attach 에서 부르는 길
pw._topbar.show(); pw._topbar.raise_()
spin(0.3)

# ---- B1 ----
bar_btns = [b for b in pw._topbar.findChildren(QAbstractButton) if not b.isHidden()]
chk(not [b for b in bar_btns if b.text() == "바탕색" or b.objectName() == "pres_page_color"],
    "B1 띠에 '바탕색' 단추가 없다", [b.text() for b in bar_btns])

# ---- B2 ---- 실제 톱니 단추를 눌러 뜬 메뉴를 본다
got = {}


def _look():
    m = QApplication.activePopupWidget()
    if isinstance(m, QMenu):
        acts = [a for a in m.actions() if not a.isSeparator()]
        got["texts"] = [a.text() for a in acts]
        if acts and acts[0].menu() is not None:
            sub = acts[0].menu()
            sub.aboutToShow.emit()
            got["sub"] = [a.text() for a in sub.actions()]
            got["checked"] = [a.text() for a in sub.actions() if a.isChecked()]
            dark = [a for a in sub.actions() if a.objectName().endswith("_dark")]
            if dark:
                dark[0].trigger()
        m.close()


emitted = []
pw.pageColorChanged.connect(emitted.append)
gear = getattr(pw, "_tb_gear", None)
if gear is not None:
    QTimer.singleShot(150, _look)
    QTest.mouseClick(gear, Qt.MouseButton.LeftButton)
    spin(0.3)
texts = got.get("texts") or []
chk(texts[:2] == ["바탕색 설정", "선 남김"], "B2 톱니 메뉴 맨 위 '바탕색 설정', 그 다음 '선 남김'", texts[:3])
chk(got.get("sub") == ["자동", "흰색", "세피아", "검은색"] and got.get("checked") == ["흰색"],
    "B2 '바탕색 설정' 하위 — 네 값·지금 값(흰색)에 체크", (got.get("sub"), got.get("checked")))
chk(pw._pchoice == "dark" and pw._pcolor == "dark" and emitted == ["dark"],
    "B2 '검은색' 을 고르면 발표 바탕이 검은색·기억 신호", (pw._pchoice, getattr(pw, "_pcolor", None), emitted))

# ---- B3 ----
row = pw._tb_row1
lp, vo = pw._tb_linkplay, pw._tb_vocab
chk(row.indexOf(lp) + 1 == row.indexOf(vo), "B3 띠 줄 차례 — '링크실행' 바로 다음이 '단어장'", (row.indexOf(lp), row.indexOf(vo)))
between = [b for b in bar_btns if b not in (lp, vo) and lp.geometry().right() < b.geometry().center().x() < vo.geometry().left()
           and abs(b.geometry().center().y() - vo.geometry().center().y()) < 10]
chk(lp.geometry().right() < vo.geometry().left() and not between, "B3 화면에서도 '링크실행' 이 '단어장' 바로 왼쪽",
    (lp.geometry(), vo.geometry(), [b.text() for b in between]))

# ---- B4 ----
txt_btns = {"링크실행": lp, "단어장": vo, "우측 패널": pw._tb_side, "읽기": read_btn}
sizes = {}
for k, b in txt_btns.items():
    b.ensurePolished()
    sizes[k] = (QFontMetrics(b.font()).height(), b.font().pixelSize(), b.font().bold())   # 그리는 글 높이·스타일 크기·굵기
chk(len(set(sizes.values())) == 1, "B4 글 있는 띠 단추의 글꼴 크기·굵기가 모두 같다", sizes)

# ---- B5 ----
fired = []
pw.viewSettingsRequested.connect(lambda: fired.append(1))
gm = pw._build_settings_menu()
crop = [a for a in gm.actions() if a.text() == "보기 크롭 설정"]
chk(len(crop) == 1 and not [a for a in gm.actions() if a.text() == "보기 설정"],   # 옛 이름이 없어야 한다
    "B5 톱니 메뉴 '보기 크롭 설정'(옛 이름 없음)",
    [a.text() for a in gm.actions()])
if crop:
    crop[0].trigger(); spin(0.05)
chk(fired == [1], "B5 '보기 크롭 설정' 을 누르면 보기 크롭 창 신호", fired)
from viewer.widgets.view_settings_dialog import ViewSettingsDialog
dlg = ViewSettingsDialog(page_no=1, global_crop=(0, 0, 0, 0), page_crop=(0, 0, 0, 0), has_page_crop=False,
                         oddeven=(False, (0, 0), (0, 0)), preview_pages=[0],
                         renderer=(lambda p, dpi: pw._render_pixmap(dpi, p)))
chk(dlg.windowTitle() == "보기 크롭 설정", "B5 보기 크롭 창 제목이 메뉴 이름과 같다", dlg.windowTitle())
dlg.close()

# ---- B7 ---- 실제 우클릭 이벤트 — 보기 묶음 맨 위에도 같은 '바탕색 설정 ▸'(사용자 결정 '우클릭에도 넣어')
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QContextMenuEvent
got7 = {}


def _look7():
    m = QApplication.activePopupWidget()
    if isinstance(m, QMenu):
        acts = [a for a in m.actions() if not a.isSeparator()]
        got7["texts"] = [a.text() for a in acts]
        pc = [a for a in acts if a.text() == "바탕색 설정" and a.menu() is not None]
        if pc:
            sub = pc[0].menu(); sub.aboutToShow.emit()
            got7["sub"] = [a.text() for a in sub.actions()]
            sep = [a for a in sub.actions() if a.objectName().endswith("_sepia")]
            if sep:
                sep[0].trigger()
        m.close()


QTimer.singleShot(150, _look7)
QApplication.sendEvent(pw, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(640, 360), pw.mapToGlobal(QPoint(640, 360))))
spin(0.3)
t7 = got7.get("texts") or []
chk("바탕색 설정" in t7 and "상하 2분할 보기" in t7 and t7.index("바탕색 설정") + 1 == t7.index("상하 2분할 보기"),
    "B7 우클릭 메뉴 보기 묶음 맨 위(상하 2분할 바로 위)에 '바탕색 설정'", t7)
chk(got7.get("sub") == ["자동", "흰색", "세피아", "검은색"] and pw._pchoice == "sepia",
    "B7 우클릭 '바탕색 설정' 에서 세피아를 고르면 발표 바탕이 세피아", (got7.get("sub"), pw._pchoice))

# ---- B6 ----
pw._photo = True
pm = pw._build_settings_menu()
chk(not [a for a in pm.actions() if a.text() == "바탕색 설정"] and [a for a in pm.actions() if a.text() == "선 남김"],
    "B6 사진 슬라이드쇼에는 '바탕색 설정' 이 없다(나머지 메뉴는 그대로)", [a.text() for a in pm.actions()][:3])
pw._photo = False

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
