# -*- coding: utf-8 -*-
"""261211-80 덧(종합 점검 K37·K38·K42·K44, 노트 SOT §13.1·§15): 노트 쪽 메모리·문구·색 토큰.

  K37 프로젝트 메뉴를 열 때마다 하위 메뉴 '프로젝트 지우기' 가 쌓이지 않는다(QMenu.clear 는 하위 메뉴 객체를 지우지 않는다)
  K38 노트를 바꾸면(set_media → load_html) 앞 노트 그림 자원이 문서에 남지 않는다(setHtml 은 자원을 비우지 않는다)
  K42 구글 연결 안내의 환경설정 길 = '고급 › 추가 기능 → PolyNote :: 노트'(261211-94 재배치)
  K44 노트 쪽 고정 색(#c0392b·#888·#d0d0d0) 대신 토큰
수정 전 코드로 실패한다."""
import os, sys, inspect
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QEvent, QUrl
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtGui import QImage, QColor, QTextDocument

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_note_leaks_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def flush():
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


# ── K37 ──
from viewer.notes.head import MetaRow, ProjectRow
host = MetaRow()
row = ProjectRow(host)
row.set_projects([{"project_id": "p1", "name": "가짜 프로젝트 하나"}, {"project_id": "p2", "name": "가짜 프로젝트 둘"}], ["p1"])
for _ in range(5):
    row.menu.aboutToShow.emit()
    flush()
subs = [m for m in row.menu.findChildren(QMenu)]
chk(len(subs) == 1, "K37 다섯 번 열어도 하위 메뉴 '프로젝트 지우기' 는 하나", str(len(subs)))
acts = [a.text() for a in row.menu.actions()]
chk(acts.count("프로젝트 지우기") == 1, "K37 메뉴 줄도 하나", str(acts))

# ── K38 ──
from viewer.notes.editor import NoteEditor
ed = NoteEditor()
ia = QImage(300, 200, QImage.Format.Format_RGB32); ia.fill(QColor("#ff0000"))
ib = QImage(120, 80, QImage.Format.Format_RGB32); ib.fill(QColor("#00ff00"))
ed.set_media({"aaaa": ia})
ed.load_html('<p>A</p><img src="note-media:aaaa">')
ed.set_media({"bbbb": ib})
ed.load_html('<p>B</p><img src="note-media:bbbb">')
r = ed.document().resource(QTextDocument.ResourceType.ImageResource.value, QUrl("note-media:aaaa"))
size = (r.width(), r.height()) if isinstance(r, QImage) else None
chk(size != (300, 200), "K38 노트 B 로 바꾸면 노트 A 그림 자원이 문서에 없다", str(size))
rb = ed.document().resource(QTextDocument.ResourceType.ImageResource.value, QUrl("note-media:bbbb"))
chk(isinstance(rb, QImage) and (rb.width(), rb.height()) == (120, 80), "K38 지금 노트 그림은 그대로")
chk(set(ed._media) == {"bbbb"}, "K38 캐시도 지금 노트 것만")

# ── K42 ──
from viewer.widgets import google_help
chk("고급 › 추가 기능 → PolyNote :: 노트" in google_help.NOTE_IN_APP and "환경설정 → 노트 →" not in google_help.NOTE_IN_APP,
    "K42 안내의 환경설정 길이 새 자리")

# ── K44 ──
from viewer.notes import sync_sched, editor as _ed_mod
s1 = inspect.getsource(sync_sched)
s2 = inspect.getsource(_ed_mod)
chk("#c0392b" not in s1 and "color:#888" not in s1, "K44 동기화 연결 창 — 고정 색 대신 토큰")
chk("#d0d0d0" not in s2, "K44 그림 자리표시 — 고정 회색 대신 팔레트")

print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
