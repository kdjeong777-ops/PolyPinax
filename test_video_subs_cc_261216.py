# -*- coding: utf-8 -*-
"""자막 잘림·CC 메뉴 (동영상 보기 SOT §4.14·§4.16, 261211-123 사용자 지시).

A. 긴 자막 — 화면 폭 안에서 줄을 바꾸고 양옆이 잘리지 않음: 글자 층 혼자(좁은 창) · 본문 재생 · 본문 확대(재생 면이 창보다 커짐)
C. CC 누름(261211-130) — 실제 왼쪽 클릭 = 켬·끔(마지막 고른 것으로 다시 켬, 메뉴 안 뜸) · 오른쪽 클릭 = 옵션 메뉴 · 툴팁 안내
B. CC 메뉴 — '자막 만들기' 단추 없음 · 메뉴에 자막 만들기·관리·고르기·자막 삭제(261211-170) · 자막이 없을 때 CC → '자막이 없습니다. 만들까요?'
   · 지우기는 확인 뒤 휴지통(옆 파일) · 들어 있는 트랙은 지우기 없음
실제 MainWindow·실제 단추(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 ffmpeg 로 만든다.
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, QRect
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_subs_cc_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막 CC", echo=False)   # 검사 작성 SOT §14.7.2 의 6
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.01)
    return cond is None


LONG = ("오늘은 새로 지은 도서관을 둘러보겠습니다 입구를 지나면 오른쪽에 어린이 열람실이 있고 왼쪽에는 신문과 잡지를 "
        "읽을 수 있는 휴게 공간이 있습니다")


def glob_rect(item, view):
    """장면 항목 → 화면(전역) 사각형."""
    r = view.mapFromScene(item.sceneBoundingRect()).boundingRect()
    return QRect(view.viewport().mapToGlobal(r.topLeft()), r.size())


def vis_glob(w):
    r = w.visibleRegion().boundingRect()
    return QRect(w.mapToGlobal(r.topLeft()), r.size())


from viewer import video_io, video_subs
FF = video_io.find_ffmpeg()
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_subs_cc_"))
try:
    # A1 — 글자 층 혼자(좁은 창)
    from PyQt6.QtWidgets import QGraphicsScene, QGraphicsView
    sc = QGraphicsScene(0, 0, 640, 360)
    gv = QGraphicsView(sc); gv.resize(660, 380); gv.show(); pump(timeout=0.2)
    lay = video_subs.SubLayer(sc)
    lay.set_text(LONG)
    pump(timeout=0.1)
    b = lay.txt.sceneBoundingRect()
    chk(b.left() >= 0 and b.right() <= 640 and b.height() > lay.txt.font().pixelSize() * 1.8,
        "A1 긴 자막이 칸 폭 안에서 여러 줄로", "%s" % b)
    lay.set_text("짧은 글")
    pump(timeout=0.1)
    b2 = lay.txt.sceneBoundingRect()
    chk(abs((b2.left() + b2.right()) / 2 - 320) < 3 and b2.width() < 200, "A1 짧은 글은 가운데 한 줄", "%s" % b2)
    gv.close()

    if not FF:
        print("SKIP - ffmpeg.exe 없음 — 이하")
        raise SystemExit
    V = tmp / "현장 영상.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
                    "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(V)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    S = tmp / "현장 영상.srt"
    S.write_text("1\n00:00:00,500 --> 00:00:05,500\n%s\n\n" % LONG, encoding="utf-8")
    chk(V.is_file(), "표본 만듦")

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1000, 700); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "video_subs", "video_asr_lang"):
        pic.pop(k, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(timeout=0.5)
    pb = mv.__dict__.get("_polyvid")
    pb.play(); pump(lambda: pb.playing(), 5)
    pb.player.setPosition(1500)
    pump(lambda: pb.sub_text() != "", 5)
    pb.pause(); pump(timeout=0.3)

    def inside(tag):
        t = glob_rect(pb._sub_txt, pb.surface)
        v = vis_glob(mv.view.viewport())
        ok = t.left() >= v.left() and t.right() <= v.right() and t.width() > 50
        chk(ok, tag, "글 %s · 보이는 곳 %s" % (t, v))

    inside("A2 본문 재생 — 긴 자막이 본문 창 안(양옆 잘림 없음)")
    mv._zoom_by(2.5); pump(timeout=0.6)
    pb._sub_layout(); pump(timeout=0.2)
    chk(pb.surface.width() > mv.view.viewport().width(), "A3 확대해 재생 면이 창보다 넓다", "%d %d" % (pb.surface.width(), mv.view.viewport().width()))
    inside("A3 본문 확대 — 긴 자막이 보이는 곳 안")
    mv.choose_fit(mv.FIT_PAGE); pump(timeout=0.5)

    # B — CC 메뉴
    chk(getattr(pb, "btn_make_subs", None) is None and pb.btn_subs.isVisibleTo(pb.bar), "B 따로 '자막 만들기' 단추 없음·CC 보임")
    m = pb.subs_menu(pb.bar)
    acts = {a.objectName(): a for a in m.actions() if a.objectName()}
    texts = [a.text() for a in m.actions()]
    chk("현장 영상.srt" in texts and acts.get("polyvidSubsWork") is not None and acts["polyvidSubsWork"].text() == "자막 만들기·관리"
        and "polyvidSubsMake" not in acts and "polyvidSubsEdit" not in acts
        and "polyvidSubsOpen" in acts and acts.get("polyvidSubsDelete") is not None and acts["polyvidSubsDelete"].isEnabled()
        and acts["polyvidSubsDelete"].text() == "자막 삭제",
        "B 메뉴 — 옆 파일·자막 만들기·관리·다른 자막 파일 열기·자막 삭제(261211-170 — 다시 만들기·편집 없음)", str(texts))
    O = tmp / "다른 곳" / "번역.srt"
    O.parent.mkdir()
    O.write_text("1\n00:00:00,500 --> 00:00:05,500\n다른 자막\n\n", encoding="utf-8")
    chk(pb.subs_open_file(str(O)) and pb.sub_text() == "다른 자막" and len(pb._side_subs) == 2, "B 다른 자막 파일 열기 → 곧바로 그 글", repr(pb.sub_text()))
    # C — 261211-130: 왼쪽 클릭 = 켬·끔(마지막 고른 것 기억), 오른쪽 클릭 = 옵션 메뉴
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import Qt as _Qt, QPoint
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QMenu
    menus = []
    real_exec = QMenu.exec
    QMenu.exec = lambda self, *a, **k: (menus.append(self.objectName()), None)[1]
    try:
        pb._show_bar(True); pump(timeout=0.2)
        pb.subs_choose(("file", 1)); pump(timeout=0.2)
        QTest.mouseClick(pb.btn_subs, _Qt.MouseButton.LeftButton); pump(timeout=0.3)
        chk(pb._sub_choice is None and not pb.btn_subs.isChecked() and pb.sub_text() == "" and not menus,
            "C 왼쪽 클릭 → 자막 끔(메뉴 안 뜸)·단추 꺼짐", str((pb._sub_choice, menus)))
        QTest.mouseClick(pb.btn_subs, _Qt.MouseButton.LeftButton); pump(timeout=0.3)
        chk(pb._sub_choice == ("file", 1) and pb.btn_subs.isChecked() and pb.sub_text() == "다른 자막" and not menus,
            "C 다시 왼쪽 클릭 → 마지막에 고른 자막으로 켬", str((pb._sub_choice, repr(pb.sub_text()))))
        c = pb.btn_subs.rect().center()
        QApplication.sendEvent(pb.btn_subs, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, c, pb.btn_subs.mapToGlobal(c)))
        pump(timeout=0.3)
        chk(menus == ["polyvidSubsMenu"] and pb._sub_choice == ("file", 1), "C 오른쪽 클릭 → 옵션 메뉴(켬·끔은 그대로)", str(menus))
        chk("오른쪽 클릭" in pb.btn_subs.toolTip(), "C 툴팁에 '오른쪽 클릭: 옵션'", pb.btn_subs.toolTip())
    finally:
        QMenu.exec = real_exec
    pb.subs_choose(("file", 0)); pump(timeout=0.2)
    import send2trash as S2T
    gone = []
    real_s2t = S2T.send2trash
    S2T.send2trash = lambda p: (gone.append(p), os.remove(p))
    from PyQt6.QtWidgets import QMessageBox
    real_q = QMessageBox.question
    QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
    try:
        ok = pb.subs_delete()
    finally:
        S2T.send2trash, QMessageBox.question = real_s2t, real_q
    chk(ok and not S.exists() and gone == [str(S)] and len(pb._side_subs) == 1 and pb._sub_choice == ("file", 0) and pb.sub_text() == "다른 자막",
        "B 지우기 — 확인 뒤 휴지통·목록에서 빠지고 남은 자막으로", str((gone, pb._sub_choice)))
    pb.subs_choose(None)
    m = pb.subs_menu(pb.bar)
    d = [a for a in m.actions() if a.objectName() == "polyvidSubsDelete"][0]
    chk(d.isEnabled(), "B 끔이어도 옆 파일이 있으면 '자막 삭제'(지울 파일은 창에서 고름 — 261211-170)")
    m.deleteLater()
    pb._side_subs.clear()
    m = pb.subs_menu(pb.bar)
    d = [a for a in m.actions() if a.objectName() == "polyvidSubsDelete"][0]
    chk(not d.isEnabled(), "B 옆 자막 파일이 없으면 '자막 삭제' 꺼짐")
    m.deleteLater()
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
