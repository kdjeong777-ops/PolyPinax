# -*- coding: utf-8 -*-
"""자막 여럿 체크 (동영상 보기 SOT §4.19 의 3, 261211-144 사용자 지시).

결함: 원문이 영어일 때 .ja 를 골라도 '번역 자막' 보기에서 .ko 만 나왔다(번역 짝이 ko·en 만 알았다).
고침: CC 메뉴의 원본 자막·번역 자막·함께 보기를 없애고 옆 자막 줄을 여럿 체크 — 체크한 것 모두 보임.
A. 순수 — 꼬리(tag_of)·언어 꼬리 ja·옛 값 올림(video_sub_show → video_sub_pick)·처음 고름·여러 줄 색
B. 본문 CC 메뉴 실제 클릭 — 옛 세 항목 없음 · .ja 체크 → 원본 + 일본어(한국어 아님) · 메뉴가 닫히지 않음 · 원본 해제 → 일본어만 ·
   셋 체크 → 세 줄 · '끔' → 모두 해제 · CC 왼쪽 클릭 → 마지막 체크 묶음 · 기억(다른 동영상에서도 같은 꼬리)
C. 텍스트 창 보기 — 나란히·번역만이 번역창 언어(ja)의 자막을 체크
D. 슬라이드쇼 조절 바 CC — 같은 여럿 체크
E. (261211-150 C1) CC·속도 메뉴를 여러 번 열어도 메뉴·QActionGroup 이 쌓이지 않음(본문·슬라이드쇼)
F. (261211-151) 여럿 체크한 채 지우기 — 지운 파일만 체크에서 빠짐·메뉴 글에 이름 · 하나였으면 처음 파일
G. (261211-152) 체크한 자막 줄 앞 화면 줄 색 견본(체크 차례 = 색 차례)·체크를 바꾸면 갱신·안 한 줄은 없음
실제 MainWindow·실제 클릭(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 ffmpeg 로 만든다.
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMenu
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_subs_pick_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막 여럿 체크", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_io, video_subs as VS

# A — 순수
chk(VS.tag_of("d/v.srt", "d/v.mp4") == "" and VS.tag_of("d/v.ja.srt", "d/v.mp4") == "ja" and VS.tag_of("e/other.srt", "d/v.mp4") == "~other.srt",
    "A 꼬리 — 원본 '' · 언어 · 다른 이름")
chk(VS.lang_tag("v.ja.srt") == "ja" and VS.lang_tag("v.zh-tw.srt") == "zh-tw" and VS.lang_tag("v.srt") == "", "A 언어 꼬리는 ko·en 만이 아님")


class _MW:
    def __init__(self, p):
        self.p = p

    def _photo_prefs(self):
        return self.p


m1 = _MW({"video_sub_show": "both"})
chk(VS.picked_tags(m1) == ["", "ko"] and "video_sub_show" not in m1.p and m1.p["video_sub_pick"] == ["", "ko"], "A 옛 값 올림 — 함께 보기 → 원본+ko")
chk(VS.picked_tags(_MW({"video_sub_show": "tr"})) == ["ko"] and VS.picked_tags(_MW({})) == [""], "A 옛 값 올림 — 번역 → ko, 없으면 원본")
F = [(Path("d/v.srt"), []), (Path("d/v.ja.srt"), []), (Path("d/v.ko.srt"), [])]
chk(VS.initial_pick(_MW({"video_sub_pick": ["ja", "ko"]}), F, "d/v.mp4") == [1, 2] and VS.initial_pick(_MW({"video_sub_pick": ["fr"]}), F, "d/v.mp4") == [0],
    "A 처음 고름 — 기억한 꼬리들, 없으면 첫 파일")
chk(VS.orig_index(F, "d/v.mp4", 1) == 0 and VS.index_of_tag(F, "d/v.mp4", "ko") == 2, "A 번역 자막의 원본 · 꼬리로 찾기")

FF = video_io.find_ffmpeg()
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_subs_pick_"))


def srt(p, a, b):
    p.write_text("1\n00:00:00,500 --> 00:00:03,000\n%s\n\n2\n00:00:03,000 --> 00:00:06,000\n%s\n\n" % (a, b), encoding="utf-8")


def menu_click(m, name):
    a = [x for x in m.actions() if x.objectName() == name]
    if not a:
        return False
    if not m.isVisible():
        m.popup(m.parentWidget().mapToGlobal(m.parentWidget().rect().center()) if m.parentWidget() else m.pos())
        pump(timeout=0.2)
    QTest.mouseClick(m, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, m.actionGeometry(a[0]).center())
    pump(timeout=0.2)
    return True


try:
    if not FF:
        print("SKIP - ffmpeg.exe 없음 — B~D")
        raise SystemExit
    V = tmp / "lecture.mp4"
    V2 = tmp / "talk.mp4"
    for v in (V, V2):
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=8",
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(v)],
                       capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    srt(tmp / "lecture.srt", "hello world", "second line")
    srt(tmp / "lecture.ja.srt", "こんにちは", "二行目")
    srt(tmp / "lecture.ko.srt", "안녕 세상", "둘째 줄")
    srt(tmp / "talk.srt", "talk one", "talk two")
    srt(tmp / "talk.ja.srt", "トーク", "二")

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1300, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for kk in ("video_on", "video_autoplay", "video_filter", "video_subs", "video_sub_show", "video_sub_pick", "video_sub_size"):
        pic.pop(kk, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pb = mv.__dict__.get("_polyvid")
    pump(lambda: pb is not None and len(pb._side_subs) == 3, 5)
    names = [Path(str(f)).name for f, _c in pb._side_subs]
    ja = names.index("lecture.ja.srt")
    ko = names.index("lecture.ko.srt")
    org = names.index("lecture.srt")
    pb.play(); pump(lambda: pb.playing(), 5)
    pb.player.setPosition(1500); pump(lambda: pb.sub_text() == "hello world", 5)
    pb.pause(); pump(timeout=0.2)
    chk(pb.sub_text() == "hello world" and pb.subs_files() == [org], "B 처음 — 원본 하나", repr(pb.sub_text()))

    # B — 본문 CC 메뉴
    m = pb.subs_menu(pb.bar)
    onames = [a.objectName() for a in m.actions()]
    chk(not any(n.startswith("polyvidSubsShow") for n in onames), "B 원본 자막·번역 자막·함께 보기 항목 없음", str(onames))
    chk(all(a.isCheckable() for a in m.actions() if a.objectName().startswith("polyvidSubsFile")) and
        sum(1 for n in onames if n.startswith("polyvidSubsFile")) == 3, "B 자막 파일 줄마다 체크 칸", str(onames))
    m.popup(pb.bar.mapToGlobal(pb.bar.rect().topLeft())); pump(timeout=0.3)
    menu_click(m, "polyvidSubsFile%d" % ja)
    pb.player.setPosition(1400); pump(lambda: "こんにちは" in pb.sub_text(), 4)
    chk(pb.sub_text() == "hello world\nこんにちは" and "안녕" not in pb.sub_text(), "B .ja 체크 → 원본 + 일본어(한국어 아님)", repr(pb.sub_text()))
    chk(m.isVisible(), "B 자막 줄을 눌러도 메뉴가 닫히지 않음(여럿 체크)")
    menu_click(m, "polyvidSubsFile%d" % org)
    pump(lambda: pb.sub_text() == "こんにちは", 3)
    chk(pb.sub_text() == "こんにちは" and pb.subs_files() == [ja], "B 원본 해제 → 일본어만", repr(pb.sub_text()))
    menu_click(m, "polyvidSubsFile%d" % org)
    menu_click(m, "polyvidSubsFile%d" % ko)
    pump(lambda: pb.sub_text().count("\n") == 2, 3)
    chk(pb.sub_text() == "hello world\nこんにちは\n안녕 세상", "B 셋 체크 → 세 줄(파일 차례)", repr(pb.sub_text()))
    html = pb._subs_layer.txt.toHtml()
    chk(VS.LINE_COLORS[1] in html.lower() and VS.LINE_COLORS[2] in html.lower(), "B 둘째·셋째 줄은 다른 색")
    chk(pic.get("video_sub_pick") == ["", "ja", "ko"], "B 고른 꼬리 기억", str(pic.get("video_sub_pick")))
    menu_click(m, "polyvidSubsFile%d" % ko)
    menu_click(m, "polyvidSubsOff")
    pump(lambda: pb.sub_text() == "", 3)
    chk(pb.sub_text() == "" and pb.subs_files() == [] and not m.isVisible() and not pb.btn_subs.isChecked(), "B '끔' → 모두 해제·메뉴 닫힘")
    QTest.mouseClick(pb.btn_subs, Qt.MouseButton.LeftButton); pump(lambda: pb.sub_text() != "", 3)
    chk(pb.subs_files() == [org, ja] and pb.sub_text() == "hello world\nこんにちは", "B CC 왼쪽 클릭 → 마지막 체크 묶음", repr(pb.sub_text()))
    QTest.mouseClick(pb.btn_subs, Qt.MouseButton.LeftButton); pump(timeout=0.2)
    QTest.mouseClick(pb.btn_subs, Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(pb.subs_files() == [org, ja], "B 끄고 켜도 같은 묶음")
    mw._photo_open_file(str(V2))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V2))
    pump(lambda: len(pb._side_subs) == 2, 5)
    n2 = [Path(str(f)).name for f, _c in pb._side_subs]
    chk(sorted(n2[i] for i in pb.subs_files()) == ["talk.ja.srt", "talk.srt"], "B 다른 동영상도 같은 꼬리(원본+ja)", str(pb.subs_files()))
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(lambda: len(pb._side_subs) == 3, 5)

    # C — 텍스트 창 보기
    tp = mw.text_panel
    mw._vm_text(); pump(timeout=0.5)
    pump(lambda: tp.sub_mode(), 4)
    tp.set_translate_mode("side")
    tp.set_translate_enabled(True); pump(timeout=0.3)
    tp.tr_pane._pick_pair = lambda: "en-ja"
    tp._pick_translate_mode("only"); pump(timeout=0.2)
    chk(pb.subs_files() == [ja], "C 번역만 → 번역창 언어(ja) 자막만", str(pb.subs_files()))
    tp._pick_translate_mode("side"); pump(timeout=0.2)
    chk(pb.subs_files() == [org, ja], "C 나란히 → 원본 + ja", str(pb.subs_files()))
    tp.tr_pane._pick_pair = lambda: "en-ko"
    tp._pick_translate_mode("only"); pump(timeout=0.2)
    chk(pb.subs_files() == [ko], "C 번역창이 ko 면 ko", str(pb.subs_files()))
    del tp.tr_pane._pick_pair
    tp.set_translate_enabled(False); pump(timeout=0.2)

    # E — 261211-150 C1: 누를 때마다 새로 짓는 CC·속도 메뉴는 닫으면 지운다(종전 바 아래 메뉴·QActionGroup 이 쌓였다)
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QActionGroup

    def owned():
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        return len(pb.bar.findChildren(QMenu)), len(pb.bar.findChildren(QActionGroup))
    real_exec = QMenu.exec
    QMenu.exec = lambda self, *a, **k: None
    try:
        n0 = owned()
        for _k in range(5):
            pb._subs_menu()
            pb._speed_menu()
        n1 = owned()
    finally:
        QMenu.exec = real_exec
    chk(n1 == n0, "E CC·속도 메뉴를 다섯 번 열어도 바 아래 메뉴·묶음이 늘지 않음", "%s → %s" % (n0, n1))

    # G — 261211-152: 체크한 자막 줄 앞에 화면 줄 색 견본(체크 차례 = 색 차례), 체크를 바꾸면 갱신, 체크 안 한 줄은 견본 없음
    from viewer import video_subs as VS2

    def swatch(a):
        if a.icon().isNull():
            return None
        return a.icon().pixmap(32, 32).toImage().pixelColor(8, 8).name()
    pb.subs_set(files=[org, ja]); pump(timeout=0.2)
    gm = pb.subs_menu(pb.bar)
    acts = {x.objectName(): x for x in gm.actions()}
    want = {org: VS2.line_color(sorted([org, ja]).index(org)), ja: VS2.line_color(sorted([org, ja]).index(ja))}
    chk(swatch(acts["polyvidSubsFile%d" % org]) == want[org] and swatch(acts["polyvidSubsFile%d" % ja]) == want[ja]
        and swatch(acts["polyvidSubsFile%d" % ko]) is None,
        "G 체크한 줄에 그 줄이 화면에 그려지는 색 견본·안 한 줄은 없음", str([(k, swatch(acts["polyvidSubsFile%d" % k])) for k in (org, ja, ko)]))
    acts["polyvidSubsFile%d" % ko].trigger(); pump(timeout=0.2)
    order = pb.subs_files()
    chk(all(swatch(acts["polyvidSubsFile%d" % k]) == VS2.line_color(order.index(k)) for k in order) and len(order) == 3,
        "G 체크를 더하면 견본도 차례대로 다시", str([(k, swatch(acts["polyvidSubsFile%d" % k])) for k in order]))
    gm.deleteLater()

    # D — 슬라이드쇼 조절 바
    pb.subs_set(files=[org]); pump(timeout=0.2)
    mw.activateWindow(); mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_F5)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = getattr(mw, "_present", None)
    pp = pres.__dict__.get("_polyvid_present") if pres is not None else None
    pump(lambda: pp is not None and pp.playing(), 8)
    from viewer.widgets.pres_video_bar import bar_for
    bar = bar_for(pres)
    got = []
    real_exec = QMenu.exec
    QMenu.exec = lambda self, *a, **k: got.append(self)
    try:
        bar._subs_menu()
    finally:
        QMenu.exec = real_exec
    pm = got[0] if got else None
    chk(pm is not None and not any(a.objectName().startswith("polyvidSubsShow") for a in pm.actions())
        and any(a.objectName() == "polyvidSubsFile%d" % ja for a in pm.actions()), "D 슬라이드쇼 CC 메뉴도 자막 줄 체크·옛 세 항목 없음")
    if pm is not None:
        pm.popup(pres.mapToGlobal(pres.rect().center())); pump(timeout=0.3)
        menu_click(pm, "polyvidSubsFile%d" % ja)
        pp.player.pause()
        pp.player.setPosition(1500); pump(lambda: "こんにちは" in pp.sub_text(), 4)
        chk(pp.sub_text() == "hello world\nこんにちは" and pm.isVisible(), "D 체크 → 두 자막(메뉴 열린 채)", repr(pp.sub_text()))
        pm.close()
    QMenu.exec = lambda self, *a, **k: None
    try:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        k0 = len(bar.findChildren(QMenu))
        for _k in range(5):
            bar._subs_menu()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        k1 = len(bar.findChildren(QMenu))
    finally:
        QMenu.exec = real_exec
    chk(k1 == k0, "E 슬라이드쇼 CC 메뉴도 쌓이지 않음", "%d → %d" % (k0, k1))
    pres.close(); pump(timeout=0.5)

    # F — 261211-151: 여럿 체크한 채 '이 자막 파일 지우기' → 지운 파일만 체크에서 빠지고 나머지 체크·기억은 그대로(종전 모두 풀고 처음 파일)
    import send2trash as _s2t
    from PyQt6.QtWidgets import QMessageBox
    from viewer import video_subs as VS
    real_q, real_t = QMessageBox.question, _s2t.send2trash
    QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
    _s2t.send2trash = lambda p: os.remove(p)                 # 휴지통 대신 지움(검사 임시 폴더)
    try:
        pb.subs_set(files=[ja, ko]); pump(timeout=0.2)
        first = min(ja, ko)
        gone = Path(str(pb._side_subs[first][0])).name
        keep = Path(str(pb._side_subs[max(ja, ko)][0])).name
        menu = pb.subs_menu(pb.bar)
        dl = [x for x in menu.actions() if x.objectName() == "polyvidSubsDelete"][0]
        chk(gone in dl.text(), "F 지우기 메뉴 글에 지울 파일 이름", dl.text())
        dl.trigger(); pump(timeout=0.5)
        menu.deleteLater()
    finally:
        QMessageBox.question, _s2t.send2trash = real_q, real_t
    names2 = [Path(str(f)).name for f, _c in pb._side_subs]
    left = [names2[i] for i in pb.subs_files()]
    chk(gone not in names2 and left == [keep] and VS.picked_tags(mw) == [VS.tag_of(keep, V)],
        "F 지운 파일만 체크에서 빠지고 남은 체크·기억 그대로", str((left, VS.picked_tags(mw))))
    pb.subs_set(files=[0]); pump(timeout=0.2)
    menu = pb.subs_menu(pb.bar)
    QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
    _s2t.send2trash = lambda p: os.remove(p)
    try:
        [x for x in menu.actions() if x.objectName() == "polyvidSubsDelete"][0].trigger(); pump(timeout=0.5)
        menu.deleteLater()
    finally:
        QMessageBox.question, _s2t.send2trash = real_q, real_t
    chk(pb.subs_files() == [0] and len(pb._side_subs) == 1, "F 하나만 체크였으면 종전처럼 남은 처음 파일", str(pb.subs_files()))
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
