# -*- coding: utf-8 -*-
"""자막 글 고치기 (동영상 보기 SOT §4.17, 261211-124 사용자 지시·결정).

A. 순수 함수 — 나누기·합치기·넣기·지우기·전체 시간 밀기·찾아 바꾸기·지금 줄·저장 자리(.srt 그대로 · .smi → 같은 이름 .srt · 있으면 (1))
B. 본문 바로 고침 — 재생 중 자막 글을 실제로 누르면 멈추고 글 칸 · 글 쓰고 Enter → 그 .srt 에 곧바로 · Esc 취소 ·
   두 번 누름이 쪽 맞춤으로 새지 않음 · 글 밖을 누르면 글 칸 없음 · .smi 를 고치면 같은 이름 .srt 가 생기고 그것으로
C. 편집 창(261211-131 목록 표) — 열(체크·시작·끝·내용) · 종전 고치기 칸·[ 시작으로·끝으로 ] 없음 · 되돌리기·다시 하기 아이콘 ·
   줄을 누르면 그 줄 범위 재생(끝에서 멈춤) · 고른 줄 시간 칸 위 단추 · 내용 두 번 누름 → 칸 안 편집(멈춤·Shift+Enter·Enter·Esc) ·
   글자 커서 자리 나누기 · 체크 → 합치기·지우기 · 추가하기 → 끝 설정 → 내용 · 찾아 바꾸기 · 전체 시간 밀기 · 저장 → .srt ·
   고친 채 닫으면 저장할지 묻기 · CC 메뉴 '자막 편집' → 저장하면 본문에 곧바로
실제 MainWindow·실제 클릭·키(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 ffmpeg 로 만든다.
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QPlainTextEdit
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_subedit_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막 고치기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_io, video_subedit as SE

# A — 순수 함수
C = [(1000, 3000, "첫째 둘째"), (3000, 5000, "셋째")]
s = SE.split_cue(C, 0, 2)
chk(s == [(1000, 2000, "첫째"), (2000, 3000, "둘째"), (3000, 5000, "셋째")] or (s[0][2] == "첫째" and s[1][2] == "둘째" and len(s) == 3),
    "A 나누기 — 글자 커서 자리·시각 비례", str(s))
s2 = SE.split_cue(C, 0, 2, at_ms=2500)
chk(s2[0][1] == 2500 and s2[1][0] == 2500, "A 나누기 — 지금 재생 자리가 그 줄 안이면 그 시각", str(s2))
chk(SE.merge_next(C, 0) == [(1000, 5000, "첫째 둘째 셋째")], "A 다음 줄과 합치기")
n, k = SE.insert_at(C, 6000)
chk(n[k] == (6000, 6000 + SE.NEW_MS, "") and len(n) == 3, "A 넣기 — 지금 자리에 새 줄", str(n))
n2, k2 = SE.insert_at(C, 0)
chk(n2[k2] == (0, 1000, "") and k2 == 0, "A 넣기 — 다음 줄 앞까지", str(n2))
chk(SE.delete_cue(C, 1) == [C[0]], "A 지우기")
chk(SE.shift_all(C, 500) == [(1500, 3500, "첫째 둘째"), (3500, 5500, "셋째")] and SE.shift_all(C, -3500) == [(0, 1500, "셋째")],
    "A 전체 시간 밀기(앞으로 밀려 0 앞이면 자르고 빼기)")
r, cnt = SE.replace_all([(0, 1, "Apple apple"), (1, 2, "pear")], "apple", "사과")
chk(cnt == 2 and r[0][2] == "사과 사과", "A 찾아 바꾸기(대소문자 무시)", str(r))
chk(SE.find_next(C, "셋", 0) == 1 and SE.find_next(C, "없음", 0) is None, "A 다음 찾기")
chk(SE.cue_at(C, 3000) == 1 and SE.cue_at(C, 500) is None, "A 지금 줄")

FF = video_io.find_ffmpeg()
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_subedit_"))
try:
    chk(SE.save_target(tmp / "a.mp4", tmp / "a.ko.srt") == tmp / "a.ko.srt", "A 저장 자리 — .srt 는 그 파일")
    (tmp / "a.srt").write_text("x", encoding="utf-8")
    chk(SE.save_target(tmp / "a.mp4", tmp / "a.smi") == tmp / "a (1).srt", "A 저장 자리 — .smi 는 같은 이름 .srt(있으면 (1))")
    if not FF:
        print("SKIP - ffmpeg.exe 없음 — B·C")
        raise SystemExit
    V = tmp / "현장 영상.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=8",
                    "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(V)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    S = tmp / "현장 영상.srt"
    S.write_text("1\n00:00:00,500 --> 00:00:03,000\n처음 자막\n\n2\n00:00:03,000 --> 00:00:06,000\n둘째 자막\n\n", encoding="utf-8")

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 760); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for kk in ("video_on", "video_autoplay", "video_filter", "video_subs", "video_asr_lang"):
        pic.pop(kk, None)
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
    pump(lambda: pb.sub_text() == "처음 자막", 5)
    pump(timeout=0.2)
    vp = mv.view.viewport()

    def sub_point():
        r = pb.surface.mapFromScene(pb._sub_bg.sceneBoundingRect()).boundingRect().translated(pb.surface.pos())
        return r.center()

    def editor():
        return vp.findChild(QPlainTextEdit, "polyvidSubInline")

    # B — 본문 바로 고침
    chk(pb.playing() and pb._sub_bg.isVisible(), "B 재생 중 자막 보임")
    pb.player.setPosition(800)                  # 누르기 바로 앞에 줄 안쪽으로 — 기다리는 동안 재생이 줄 끝(3초)을 넘으면 다른 글을 누른다(흔들림)
    pump(lambda: pb.sub_text() == "처음 자막" and pb.position_ms() < 2000 and pb.surface.isVisible(), 6)   # 첫 그림이 와야 자막 누름을 받는다(_sub_hit — 느린 기계에서 흔들림)
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, sub_point())
    pump(lambda: editor() is not None and editor().isVisible(), 3)
    ed = editor()
    chk(ed is not None and ed.isVisible() and ed.toPlainText() == "처음 자막" and not pb.playing(), "B 자막 글을 누르면 영상 멈추고 그 글 칸",
        str((ed is not None, pb.playing())))
    if ed is not None:
        QTest.keyClicks(ed, "Fixed first")   # QTest.keyClicks 는 한글 글자에서 Qt 가 꺼진다(실측) — 키는 영문으로
        QTest.keyClick(ed, Qt.Key.Key_Return)
        pump(lambda: editor() is None or not editor().isVisible(), 3)
        pump(timeout=0.3)
        chk(video_io.read_subs(S)[0][2] == "Fixed first" and video_io.read_subs(S)[1][2] == "둘째 자막", "B Enter → 그 .srt 에 곧바로",
            str(video_io.read_subs(S)))
        chk(pb.sub_text() == "Fixed first" and pb._sub_bg.isVisible(), "B 본문에 고친 글", repr(pb.sub_text()))
        chk(not any(p.name.startswith("~") for p in tmp.iterdir()), "B 임시 파일 없음")
    # Esc 취소
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, sub_point())
    pump(lambda: editor() is not None and editor().isVisible(), 3)
    ed = editor()
    if ed is not None:
        QTest.keyClicks(ed, "drop me")
        QTest.keyClick(ed, Qt.Key.Key_Escape)
        pump(timeout=0.3)
    chk(video_io.read_subs(S)[0][2] == "Fixed first" and pb.sub_text() == "Fixed first", "B Esc → 그대로")
    # 두 번 누름은 쪽 맞춤으로 새지 않음
    mv._zoom_by(1.6); pump(timeout=0.4)
    z0 = mv.view.transform().m11()
    pump(timeout=0.3)
    QTest.mouseDClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, sub_point())
    pump(timeout=0.4)
    chk(abs(mv.view.transform().m11() - z0) < 1e-6, "B 자막 위 두 번 누름 — 쪽 맞춤 안 됨", "%s %s" % (z0, mv.view.transform().m11()))
    if editor() is not None:
        QTest.keyClick(editor(), Qt.Key.Key_Escape)
        pump(timeout=0.2)
    mv.choose_fit(mv.FIT_PAGE); pump(timeout=0.5)
    # 글 밖 누름
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(vp.width() // 2, vp.height() // 3))
    pump(timeout=0.3)
    chk(editor() is None or not editor().isVisible(), "B 자막 밖을 누르면 글 칸 없음")
    # .smi → 같은 이름 .srt
    S.unlink()
    M = tmp / "현장 영상.smi"
    M.write_text("<SAMI><BODY><SYNC Start=500><P Class=KRCC>스미 자막<SYNC Start=3000><P Class=KRCC>&nbsp;</BODY></SAMI>", encoding="utf-8")
    pb._subs_load()
    pb.subs_choose(("file", 0))
    pb.player.setPosition(1500); pump(lambda: pb.sub_text() == "스미 자막", 5); pump(timeout=0.2)
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, sub_point())
    pump(lambda: editor() is not None and editor().isVisible(), 3)
    if editor() is not None:
        QTest.keyClicks(editor(), "smi fixed")
        QTest.keyClick(editor(), Qt.Key.Key_Return)
        pump(timeout=0.4)
    chk(S.is_file() and video_io.read_subs(S)[0][2] == "smi fixed" and M.is_file() and pb.sub_text() == "smi fixed",
        "B .smi 를 고치면 같은 이름 .srt 가 생기고 그것으로(.smi 는 그대로)", repr(pb.sub_text()))
    M.unlink()

    # C — 편집 창(261211-131 목록 표 · 261211-133 체크 열 없앰: 시작 · 끝 · 내용 — 실제 클릭·키)
    from PyQt6.QtWidgets import QPushButton, QTableWidget, QAbstractSpinBox
    cues = [(500, 3000, "하나 둘"), (3000, 6000, "셋 apple")]
    dlg = SE.SubEditDialog(mw, str(V), str(S), cues, 8.0)
    dlg.show(); pump(timeout=0.6)
    tb = dlg.findChild(QTableWidget, "subEditTable")

    def btn(name):
        return dlg.findChild(QPushButton, name)

    def cell_pt(r, c, dx=None):
        rc = tb.visualRect(tb.model().index(r, c))
        return QPoint(rc.left() + dx, rc.center().y()) if dx is not None else rc.center()

    def cell_ed():                      # 닫힌 칸은 deleteLater 전까지 남는다 — 보이는 것만
        eds = [e for e in tb.findChildren(QPlainTextEdit, "subEditCellText") if e.isVisible()]
        return eds[-1] if eds else None

    def check_row(r):                   # 261211-133: 체크 칸 대신 Ctrl+누르기로 줄을 더 고른다
        QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, cell_pt(r, 0))
        pump(timeout=0.1)

    def open_ed(r):
        QTest.mouseDClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(r, 2))
        pump(lambda: cell_ed() is not None and cell_ed().isVisible(), 3)
        return cell_ed()
    hdr = [tb.horizontalHeaderItem(c).text() for c in range(tb.columnCount())]
    chk(tb is not None and tb.rowCount() == 2 and hdr == ["시작", "끝", "내용"] and dlg.row() == 0 and not dlg.playing(),
        "C 표 열(시작·끝·내용 — 체크 열 없음)·두 줄·첫 줄 고름(열 때는 재생 안 함)", str(hdr))
    chk(btn("subEditCont") is not None and btn("subEditCont").isChecked() and btn("subEditRepeat") is not None
        and not btn("subEditRepeat").isChecked(), "C '연속'(기본 켬)·'반복' 단추")
    QTest.mouseClick(btn("subEditCont"), Qt.MouseButton.LeftButton); pump(timeout=0.1)   # 아래 종전 검사는 둘 다 끔(한 번 재생)으로
    chk(dlg.play_mode() == "once" and mw._photo_prefs().get("video_subedit_play") == "once", "C 둘 다 끔 → 기억", dlg.play_mode())
    chk(all(dlg.findChild(QWidget_, n) is None for QWidget_ in (QPushButton, QPlainTextEdit) for n in
            ("subEditSetStart", "subEditSetEnd", "subEditText", "subEditInsert")) and dlg.findChild(QTableWidget, "subEditList") is None,
        "C 종전 아래 고치기 칸·[ 시작으로·끝으로 ] 없음")
    chk(btn("subEditUndo").text() == "" and not btn("subEditUndo").icon().isNull() and not btn("subEditRedo").icon().isNull(),
        "C 되돌리기·다시 하기는 아이콘 단추")
    # 줄을 누르면 그 줄 범위를 재생(끝에서 멈춤)
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(1, 2))
    pump(lambda: dlg.playing() and dlg.player.position() >= 2900, 4)
    chk(dlg.row() == 1 and dlg.playing() and dlg.player.position() < 4000, "C 줄을 누르면 그 줄 시작부터 재생", str(dlg.player.position()))
    pump(lambda: not dlg.playing(), 6)
    chk(not dlg.playing() and 5800 <= dlg.player.position() <= 6400, "C 그 줄 끝에서 멈춤", str(dlg.player.position()))
    # 시간 칸 — 고른 줄의 위·아래 단추 칸
    sp_a = tb.cellWidget(1, 0)
    chk(isinstance(sp_a, QAbstractSpinBox) and sp_a.objectName() == "subEditStart" and tb.cellWidget(0, 0) is None,
        "C 고른 줄에만 시작·끝 위·아래 단추 칸")
    if sp_a is not None:
        sp_a.setFocus(); QTest.keyClick(sp_a, Qt.Key.Key_Up); pump(timeout=0.2)
    chk(dlg.cues[1][0] == 3100 and tb.item(1, 0).text() == SE.fmt_ms(3100), "C 시작 칸 위 단추(0.1초) → 표·자막 바뀜", str(dlg.cues))
    # 내용 칸 — 두 번 누르면 칸 안에서 고침, 쓰면 영상 멈춤, Enter 확정
    dlg.player.play(); pump(lambda: dlg.playing(), 3)
    ed = open_ed(1)
    chk(ed is not None and not dlg.playing(), "C 내용 두 번 누르면 칸 안 편집·영상 멈춤")
    if ed is not None:
        QTest.keyClick(ed, Qt.Key.Key_End); QTest.keyClicks(ed, "!")
        QTest.keyClick(ed, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier); QTest.keyClicks(ed, "x")
        QTest.keyClick(ed, Qt.Key.Key_Return); pump(timeout=0.2)
    chk(dlg.cues[1][2] == "셋 apple!\nx" and tb.item(1, 2).text() == "셋 apple!\nx" and (cell_ed() is None or not cell_ed().isVisible()),
        "C Shift+Enter 줄바꿈·Enter 확정 → 표에", repr(dlg.cues[1][2]))
    QTest.mouseClick(btn("subEditUndo"), Qt.MouseButton.LeftButton); pump(timeout=0.1)
    chk(dlg.cues[1][2] == "셋 apple" and tb.item(1, 2).text() == "셋 apple", "C 되돌리기 아이콘", str(dlg.cues))
    QTest.mouseClick(btn("subEditRedo"), Qt.MouseButton.LeftButton); pump(timeout=0.1)
    chk(dlg.cues[1][2] == "셋 apple!\nx", "C 다시 하기 아이콘")
    ed = open_ed(1)
    if ed is not None:
        QTest.keyClick(ed, Qt.Key.Key_End); QTest.keyClicks(ed, "zzz"); QTest.keyClick(ed, Qt.Key.Key_Escape); pump(timeout=0.2)
    chk(dlg.cues[1][2] == "셋 apple!\nx", "C Esc 취소")
    # 나누기 — 내용 칸의 글자 커서 자리
    ed = open_ed(0)
    if ed is not None:
        cur = ed.textCursor(); cur.setPosition(2); ed.setTextCursor(cur)
    dlg.player.setPosition(100); pump(timeout=0.2)
    QTest.mouseClick(btn("subEditSplit"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(len(dlg.cues) == 3 and dlg.cues[0][2] == "하나" and dlg.cues[1][2] == "둘" and tb.rowCount() == 3, "C 나누기 — 글자 커서 자리", str(dlg.cues))
    # 줄 여럿 고르기(Ctrl+누르기) → 합치기
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(0, 0)); pump(timeout=0.1)
    check_row(1)
    chk(dlg.checked() == [0, 1] and cell_ed() is None, "C Ctrl+누르기로 두 줄 고름(내용 칸은 열리지 않음)", str(dlg.checked()))
    QTest.mouseClick(btn("subEditMerge"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(len(dlg.cues) == 2 and dlg.cues[0] == (500, 3000, "하나 둘") and dlg.checked() == [0], "C 고른 줄 합치기", str((dlg.cues, dlg.checked())))
    # 추가하기 → 끝 설정 → 내용 입력
    dlg.player.pause(); dlg.player.setPosition(6500); pump(lambda: abs(dlg.player.position() - 6500) < 100, 3)
    QTest.mouseClick(btn("subEditAdd"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(len(dlg.cues) == 3 and dlg.cues[2][0] == 6500 and btn("subEditAdd").text() == "끝 설정" and dlg.playing(),
        "C 추가하기 → 지금 자리 새 줄·단추 '끝 설정'·재생", str((dlg.cues, btn("subEditAdd").text())))
    pump(lambda: dlg.player.position() >= 7300, 4)
    QTest.mouseClick(btn("subEditAdd"), Qt.MouseButton.LeftButton)
    pump(lambda: cell_ed() is not None and cell_ed().isVisible(), 3)
    end = dlg.cues[2][1]
    chk(7200 <= end <= 7900 and btn("subEditAdd").text() == "추가하기" and not dlg.playing() and cell_ed() is not None,
        "C 끝 설정 → 그때가 끝·내용 칸 열림", str((dlg.cues, dlg.playing())))
    if cell_ed() is not None:
        QTest.keyClicks(cell_ed(), "new line"); QTest.keyClick(cell_ed(), Qt.Key.Key_Return); pump(timeout=0.2)
    chk(dlg.cues[2] == (6500, end, "new line"), "C 추가한 줄에 내용", str(dlg.cues))
    dlg.undo(); pump(timeout=0.1)
    dlg.undo(); pump(timeout=0.1)
    chk(len(dlg.cues) == 2, "C 추가는 되돌리기 두 번(내용·추가)", str(dlg.cues))
    dlg.redo(); dlg.redo(); pump(timeout=0.1)
    chk(len(dlg.cues) == 3 and dlg.cues[2][2] == "new line", "C 다시 하기로 돌아옴", str(dlg.cues))
    # 찾아 바꾸기·전체 시간 밀기
    dlg.toggle_find(); dlg.ed_find.setText("apple"); dlg.ed_repl.setText("사과")
    chk(dlg.replace_all() == 1 and dlg.cues[1][2] == "셋 사과!\nx", "C 찾아 바꾸기", str(dlg.cues))
    dlg.toggle_find()
    dlg.shift(1000)
    chk(dlg.cues[0][0] == 1500 and dlg.cues[1] == (4100, 7000, "셋 사과!\nx"), "C 전체 시간 밀기", str(dlg.cues))
    # 줄 여럿 고르기 → 지우기
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(0, 0)); pump(timeout=0.1)
    check_row(2)
    QTest.mouseClick(btn("subEditDelete"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(dlg.cues == [(4100, 7000, "셋 사과!\nx")] and tb.rowCount() == 1, "C 고른 줄 함께 지우기", str(dlg.cues))
    # 줄이 많으면 스크롤
    chk(tb.verticalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff, "C 표 세로 스크롤")
    chk(dlg.save() and video_io.read_subs(S) == [(4100, 7000, "셋 사과!\nx")], "C 저장 → .srt", str(video_io.read_subs(S)))
    # 고친 채(내용 칸 열린 채) 닫으면 묻기 → [저장] — 표에서 Enter 로 고른 줄 내용 쓰기
    tb.setFocus(); QTest.keyClick(tb, Qt.Key.Key_Return)
    pump(lambda: cell_ed() is not None, 3)
    ed = cell_ed()
    chk(ed is not None, "C 표에서 Enter → 고른 줄 내용 칸")
    if ed is not None:
        QTest.keyClick(ed, Qt.Key.Key_End); QTest.keyClicks(ed, "?")
    from PyQt6.QtWidgets import QMessageBox
    asked = []
    real_exec = QMessageBox.exec

    def fake_exec(box):
        asked.append(box.objectName())
        [b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.AcceptRole][0].click()
        return 0
    QMessageBox.exec = fake_exec
    try:
        dlg.close(); pump(timeout=0.3)
    finally:
        QMessageBox.exec = real_exec
    chk(asked == ["subEditAskSave"] and any("?" in c[2] for c in video_io.read_subs(S)) and dlg.player is None,
        "C 고친 채 닫으면 저장할지 묻기·재생기 놓음", str((asked, video_io.read_subs(S), dlg.player)))
    dlg.deleteLater()

    # D — 261211-133 보완: 연속 되풀이 · 크게 보기(최대화·F11) · 시간 열 폭 · 줄 높이 · 시간 칸 단추 바탕
    from PyQt6.QtGui import QPalette
    long1 = "신규 골재를 드라이어로 이동시켜 가열한 후 핫엘리베이터로"
    dlg = SE.SubEditDialog(mw, str(V), str(S), [(500, 2500, "하나"), (3000, 6000, long1)], 8.0)
    dlg.show(); pump(timeout=0.6)
    tb = dlg.findChild(QTableWidget, "subEditTable")
    QTest.mouseClick(btn("subEditRepeat"), Qt.MouseButton.LeftButton); pump(timeout=0.1)
    chk(dlg.loop_on() and mw._photo_prefs().get("video_subedit_play") == "loop", "D '반복' 켬 → 기억")
    pos = []
    dlg.player.positionChanged.connect(lambda ms: pos.append(ms))
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(0, 2))
    pump(lambda: any(p >= 2300 for p in pos) and pos and pos[-1] < 1500 and dlg.playing(), 6)
    hi = [i for i, p in enumerate(pos) if p >= 2300]
    chk(hi and any(p < 1500 for p in pos[hi[0]:]) and dlg.playing(), "D 반복 — 줄 끝에서 시작으로 되풀이(멈추지 않음)", str(pos[-8:]))
    ed = open_ed(0)
    pump(timeout=0.3)
    chk(ed is not None and dlg.playing() and dlg._range_end == 2500, "D 반복 — 내용 칸을 고치는 동안에도 그 줄 재생", str((dlg.playing(), dlg._range_end)))
    if ed is not None:
        QTest.keyClick(ed, Qt.Key.Key_Escape); pump(timeout=0.2)
    sp_b = tb.cellWidget(0, 1)
    if sp_b is not None:
        sp_b.setValue(2.0); pump(timeout=0.2)
    chk(dlg._range_end == 2000 and dlg.playing(), "D 반복 — 끝을 바꾸면 바뀐 범위로", str(dlg._range_end))
    QTest.mouseClick(btn("subEditRepeat"), Qt.MouseButton.LeftButton)
    pump(lambda: not dlg.playing(), 4)
    chk(not dlg.playing() and dlg.play_mode() == "once", "D 반복 끄면 줄 끝에서 멈춤", str(dlg.player.position()))
    # 연속 — 목록을 이어서·고치면 멈춤·고침이 끝나면 그 줄 처음부터 · 반복과는 하나만
    QTest.mouseClick(btn("subEditRepeat"), Qt.MouseButton.LeftButton); pump(timeout=0.1)
    QTest.mouseClick(btn("subEditCont"), Qt.MouseButton.LeftButton); pump(timeout=0.1)
    chk(dlg.cont_on() and not dlg.loop_on() and mw._photo_prefs().get("video_subedit_play") == "cont", "D 연속을 켜면 반복은 꺼짐(하나만)")
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(1, 0)); pump(timeout=0.3)
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(0, 0))
    pump(lambda: dlg.player.position() >= 3300, 6)
    chk(dlg.playing() and dlg.player.position() >= 3300 and dlg.row() == 1, "D 연속 — 줄 끝에서 멈추지 않고 다음 줄로(표도 따라감)",
        str((dlg.playing(), dlg.player.position(), dlg.row())))
    tb.setFocus(); QTest.keyClick(tb, Qt.Key.Key_Return)
    pump(lambda: cell_ed() is not None, 3); pump(timeout=0.3)
    chk(cell_ed() is not None and not dlg.playing(), "D 연속 — 내용을 고치기 시작하면 멈춤")
    p_edit = dlg.player.position()
    if cell_ed() is not None:
        QTest.keyClick(cell_ed(), Qt.Key.Key_Escape)
    pump(lambda: dlg.playing(), 3); pump(timeout=0.2)
    chk(dlg.playing() and 2950 <= dlg.player.position() < p_edit + 400 and dlg._range_end is None,
        "D 연속 — 고침이 끝나면 그 줄 처음부터 다시(이어서 목록)", str((dlg.playing(), dlg.player.position(), p_edit)))
    # 시간 열 폭 — 시각 글 + 위·아래 단추만큼(종전 112px)
    fm = tb.fontMetrics()
    w_need = fm.horizontalAdvance(SE.fmt_ms(8000))
    chk(tb.columnCount() == 3 and w_need < tb.columnWidth(0) <= w_need + 60 and tb.columnWidth(0) == tb.columnWidth(1),
        "D 시작·끝 열 폭 = 글 폭 + 단추", str((tb.columnWidth(0), w_need)))
    # 줄 높이 — 내용 열이 넓으면 긴 글도 한 줄 높이(창을 넓힌 뒤 다시 잰다)
    dlg.resize(1600, 700); pump(timeout=0.4)
    one = max(fm.lineSpacing(), tb.cellWidget(tb.currentRow(), 0).sizeHint().height() if tb.cellWidget(tb.currentRow(), 0) else 0)
    fits = fm.horizontalAdvance(long1) + 16 < tb.columnWidth(2)
    chk(fits and tb.rowHeight(1) <= fm.lineSpacing() * 1.5 + 12 and tb.rowHeight(0) <= one + 14,   # +4 = 공용 표 줄 안쪽 여백(261211-135)
        "D 줄 높이가 글 높이를 크게 넘지 않음", str((tb.rowHeight(0), tb.rowHeight(1), fm.lineSpacing(), tb.columnWidth(2))))
    # 시간 칸 단추 — 고른 줄이어도 파란 강조가 비치지 않는다
    sp_a = tb.cellWidget(tb.currentRow(), 0)
    from PyQt6.QtWidgets import QApplication as _QA0
    hl = _QA0.palette().color(QPalette.ColorGroup.Active, QPalette.ColorRole.Highlight)   # 표는 고른 줄 회색(261211-135) — 앱 강조색(파랑)과 견준다
    blue = 0
    if sp_a is not None:
        img = tb.viewport().grab(sp_a.geometry()).toImage()
        n = 0
        for x in range(0, img.width(), 2):
            for y in range(0, img.height(), 2):
                c = img.pixelColor(x, y); n += 1
                if abs(c.red() - hl.red()) + abs(c.green() - hl.green()) + abs(c.blue() - hl.blue()) < 40:
                    blue += 1
        blue = blue / max(1, n)
    chk(sp_a is not None and blue < 0.05, "D 시간 칸(위·아래 단추)에 고른 줄 파란 바탕이 비치지 않음", "%.2f" % blue)
    # 우클릭 메뉴 — 내용 칸(고른 글 앞에서 나누기)·줄(합치기·지우기·추가하기), 실제 ContextMenu 이벤트
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QMenu
    real_mexec = QMenu.exec
    menus, want = [], []

    def fake_mexec(menu, *a, **k):
        menus.append((menu.objectName(), [x.objectName() for x in menu.actions()]))
        hit = [x for x in menu.actions() if x.objectName() == want[0]]
        if hit and hit[0].isEnabled():
            hit[0].trigger()
            return hit[0]
        return None

    def ctx(w, p):
        QApplication.sendEvent(w, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p, w.mapToGlobal(p)))
        pump(timeout=0.3)
    from viewer import modal_util as _mu
    real_run, ran = _mu.run_menu, []

    def count_run(menu, *a, **k):                                 # 261211-160: 우클릭 메뉴는 run_menu 한 길
        ran.append(menu.objectName())
        return real_run(menu, *a, **k)
    _mu.run_menu = count_run
    QMenu.exec = fake_mexec
    try:
        dlg.player.pause(); pump(timeout=0.1)
        QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(1, 0)); pump(timeout=0.2)
        tb.setFocus(); QTest.keyClick(tb, Qt.Key.Key_Return)          # 고른 줄 내용 칸(표에서 Enter)
        pump(lambda: cell_ed() is not None, 3)
        ed = cell_ed()
        chk(ed is not None, "D 내용 칸 열림(표에서 Enter)")
        if ed is not None:
            cur = ed.textCursor(); cur.setPosition(10); cur.setPosition(12, cur.MoveMode.KeepAnchor); ed.setTextCursor(cur)
            want[:] = ["subEditMenuSplit"]
            ctx(ed.viewport(), ed.cursorRect().center())
        chk(menus and menus[-1][0] == "subEditTextMenu" and len(menus[-1][1]) > 6 and len(dlg.cues) == 3
            and dlg.cues[1][2] == long1[:10].strip() and dlg.cues[2][2] == long1[10:].strip(),
            "D 내용 칸 우클릭 '여기서 나누기' — 고른 글 앞에서(글 고치기 항목도 함께)", str((menus[-1:], dlg.cues)))
        QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(1, 2)); pump(timeout=0.1)
        check_row(2)
        want[:] = ["subEditMenuMerge"]
        ctx(tb.viewport(), cell_pt(1, 2))
        chk(menus[-1][0] == "subEditRowMenu" and len(dlg.cues) == 2 and dlg.cues[1][2] == long1[:10].strip() + " " + long1[10:].strip(),
            "D 줄 우클릭 '고른 줄 합치기'", str(dlg.cues))
        QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(0, 2)); pump(timeout=0.1)
        want[:] = ["subEditMenuDelete"]
        ctx(tb.viewport(), cell_pt(0, 2))
        chk(len(dlg.cues) == 1 and dlg.cues[0][0] == 3000, "D 줄 우클릭 '고른 줄 지우기'", str(dlg.cues))
        dlg.player.pause(); dlg.player.setPosition(500); pump(lambda: abs(dlg.player.position() - 500) < 100, 3)
        want[:] = ["subEditMenuAdd"]
        ctx(tb.viewport(), cell_pt(0, 2))
        chk(len(dlg.cues) == 2 and btn("subEditAdd").text() == "끝 설정", "D 줄 우클릭 '추가하기'", str(dlg.cues))
        dlg._end_add()
        chk({"subEditRowMenu", "subEditTextMenu"} <= set(ran) and len(ran) == len(menus),
            "D 줄·내용 칸 우클릭 메뉴는 run_menu 한 길(261211-160)", str((ran, [n for n, _x in menus])))
    finally:
        QMenu.exec = real_mexec
        _mu.run_menu = real_run
    # 크게 보기 — 최대화 단추 · F11 전체 화면 · Esc 로 돌아옴(창은 닫히지 않음)
    chk(bool(dlg.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint), "D 제목 줄 최대화 단추")
    dlg.activateWindow(); tb.setFocus()
    QTest.keyClick(tb, Qt.Key.Key_F11); pump(timeout=0.3)
    chk(dlg.isFullScreen(), "D F11 → 전체 화면")
    QTest.keyClick(tb, Qt.Key.Key_Escape); pump(timeout=0.3)
    chk(not dlg.isFullScreen() and dlg.isVisible(), "D 전체 화면에서 Esc → 돌아옴(창은 그대로)")
    dlg._dirty = False
    dlg.close(); pump(timeout=0.2)
    dlg.deleteLater()

    # E — 261211-134 '자막 수정하고 나서 응답 없음': 닫을 때 재생하던 편집 창 재생기를 정리(지우기·소스 비우기)하면 메인이 0.3~2.5초 섰다 —
    #     지우지 않고 멈춰 쉬게, 같은 동영상이면 다시 쓰고, 파일 작업 앞(release_all)에는 손잡이를 놓는다(동영상 보기 SOT §6.1)
    from PyQt6 import sip
    from PyQt6.QtCore import QTimer
    from viewer import video_player as VPm
    beat = {"t": time.monotonic(), "max": 0.0}

    def _tick():
        now = time.monotonic()
        beat["max"] = max(beat["max"], now - beat["t"])
        beat["t"] = now
    hb = QTimer(); hb.setInterval(20); hb.timeout.connect(_tick); hb.start()
    dlg = SE.SubEditDialog(mw, str(V), str(S), [(500, 2500, "하나"), (3000, 6000, "둘")], 8.0)
    dlg.show(); pump(timeout=0.6)
    tb = dlg.findChild(QTableWidget, "subEditTable")
    if not dlg.loop_on():
        QTest.mouseClick(btn("subEditRepeat"), Qt.MouseButton.LeftButton)
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(0, 2))
    pump(timeout=2.5)
    for _k in range(6):
        sp = tb.cellWidget(0, 1)
        if sp is not None:
            sp.stepBy(-1)
        pump(timeout=0.3)
    p = dlg.player
    was_playing = dlg.playing()
    beat["t"], beat["max"] = time.monotonic(), 0.0
    dlg._dirty = False
    dlg.close(); pump(timeout=1.5)
    close_gap = beat["max"]
    from PyQt6.QtMultimedia import QMediaPlayer as _QMP
    chk(was_playing and p is not None and not sip.isdeleted(p) and not p.source().isEmpty()
        and p.playbackState() != _QMP.PlaybackState.PlayingState and p in VPm._DYING,
        "E 닫으면 재생기는 지우지 않고 멈춰 쉰다(동영상은 열어 둔 채·파일 작업 때 놓을 목록에)",
        str((was_playing, p is not None and sip.isdeleted(p))))
    chk(close_gap < 1.0, "E 재생하던 편집 창을 닫을 때 메인 정지 < 1초", "%.2fs" % close_gap)
    dlg.deleteLater()
    dlg = SE.SubEditDialog(mw, str(V), str(S), [(500, 2500, "하나")], 8.0)
    chk(dlg.player is p and dlg.slider.maximum() > 0, "E 같은 동영상을 다시 열면 그 재생기를 그대로(소스를 다시 넣지 않음)")
    dlg._dirty = False; dlg.close(); pump(timeout=0.3); dlg.deleteLater()
    VPm.release_all(mw); pump(lambda: p.source().isEmpty(), 3)
    chk(p.source().isEmpty(), "E 파일 작업 앞(release_all)에는 쉬는 재생기도 동영상 손잡이를 놓는다")
    dlg = SE.SubEditDialog(mw, str(V), str(S), [(500, 2500, "하나")], 8.0)
    chk(dlg.player is not p and not dlg.player.source().isEmpty(), "E 놓은 뒤 다시 열면 새 재생기에 동영상")
    p2 = dlg.player
    dlg._dirty = False; dlg.close(); pump(timeout=0.3); dlg.deleteLater()
    # 261211-145 C9: 본문이 다른 파일로 가면 쉬는 편집 창 재생기(그 동영상 손잡이)를 놓는다 — 같은 동영상이면 그대로
    V2 = tmp / "다른 영상.mp4"
    shutil.copyfile(str(V), str(V2))
    mw.bookmark_tree.load_folder(tmp); pump(timeout=0.5)
    VPm._pool_release(str(V))
    kept = any(x[0] is p2 for x in SE._POOL)
    beat["t"], beat["max"] = time.monotonic(), 0.0
    mw._photo_open_file(str(V2))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V2))
    from PyQt6.QtCore import QEvent as _QE                # deleteLater 는 바깥 이벤트 고리에서 — 검사의 processEvents 는 따로 보낸다
    pump(lambda: (QCoreApplication.sendPostedEvents(None, _QE.Type.DeferredDelete), sip.isdeleted(p2))[1], 3)
    chk(kept and not SE._POOL and sip.isdeleted(p2) and beat["max"] < 1.0,
        "E 본문이 다른 동영상으로 가면 쉬는 편집 창 재생기를 놓음(같은 동영상이면 남김, 메인 정지 < 1초)", "%s %s %.2fs" % (kept, SE._POOL, beat["max"]))
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(lambda: pb.path == str(V) and pb._side_subs, 5)
    # 261211-145 C8: 고칠 때마다 표 전체를 다시 만들지 않는다 — 바뀐 줄만(앞뒤 같은 줄의 칸은 그대로), 줄 수가 바뀌어도 표 = 자막
    many = [(i * 1000, i * 1000 + 800, "줄 %d" % i) for i in range(300)]
    dlg = SE.SubEditDialog(mw, str(V), str(S), many, 300.0)
    dlg.show(); pump(timeout=0.3)
    tb = dlg.findChild(QTableWidget, "subEditTable")
    first, last = tb.item(0, 2), tb.item(299, 2)
    new = list(dlg.cues)
    new[150] = (new[150][0], new[150][1], "고친 줄")
    dlg._apply(new, 150); pump(timeout=0.1)
    chk(tb.item(0, 2) is first and tb.item(299, 2) is last and tb.item(150, 2).text() == "고친 줄",
        "E 한 줄 고침 — 그 줄만 다시(다른 줄 칸은 그대로, 종전: 표 전체)")
    new = [c for k, c in enumerate(dlg.cues) if k not in (10, 11)]
    new.insert(200, (200500, 200700, "넣은 줄"))
    dlg._apply(SE.norm(new), 10); pump(timeout=0.1)
    same = tb.rowCount() == len(dlg.cues) and all(tb.item(r, 2).text() == dlg.cues[r][2] and tb.item(r, 0).text() == SE.fmt_ms(dlg.cues[r][0])
                                                   for r in range(len(dlg.cues)))
    chk(same and tb.rowCount() == 299 and tb.cellWidget(10, 0) is not None and sum(
        1 for r in range(tb.rowCount()) if tb.cellWidget(r, 0) is not None) == 1,
        "E 지우기·넣기로 줄 수가 바뀌어도 표 = 자막 · 시간 단추 칸은 고른 줄에만", str(tb.rowCount()))
    dlg.undo(); pump(timeout=0.1)
    chk(tb.rowCount() == 300 and all(tb.item(r, 2).text() == dlg.cues[r][2] for r in range(300)), "E 되돌리기도 표 = 자막")
    dlg._dirty = False; dlg.close(); pump(timeout=0.3); dlg.deleteLater()
    # 261211-148: 많은 줄 창 첫 열기 — 줄 높이를 한 번에 재지 않고 나눠서(열기 정지 < 1초), 다 재면 긴 끝 줄도 줄 바꿈 높이
    import time as _tm
    big = [(i * 1000, i * 1000 + 800, "줄 %d" % i) for i in range(3000)]
    big[-1] = (big[-1][0], big[-1][1], "아주 긴 끝 줄 " * 40)
    t0 = _tm.perf_counter()
    dlg = SE.SubEditDialog(mw, str(V), str(S), big, 3000.0)
    dlg.show(); QApplication.processEvents()
    took = _tm.perf_counter() - t0
    tb = dlg.findChild(QTableWidget, "subEditTable")
    chk(dlg.fit_pending() and took < 1.0, "E 3000줄 첫 열기 — 줄 높이는 나눠 재는 중·열기 정지 < 1초(종전 한 번에 — 5000줄 1.7초)", "%.3f" % took)
    pump(lambda: not dlg.fit_pending(), 10)
    one = tb.rowHeight(0)
    chk(not dlg.fit_pending() and tb.rowHeight(2999) > one * 2, "E 다 재면 긴 끝 줄도 줄 바꿈 높이", "%d %d" % (one, tb.rowHeight(2999)))
    dlg._dirty = False; dlg.close(); pump(timeout=0.3); dlg.deleteLater()
    hb.stop()
    pb.play(); pump(lambda: pb.player is not None and pb.playing(), 5); pb.pause(); pump(timeout=0.2)   # release_all 이 본문 재생기도 놓았다 — 아래 CC 검사용

    # J — 261211-141 '자막편집창에서 자막내용 뒷부분을 ...로 숨기지 마. 다 보여줘': 내용 칸 글이 칸 폭에 거의 꽉 찰 때도
    #     줄 높이가 여백을 뺀 폭에서 바꾼 줄 수만큼이고 '…' 로 줄이지 않는다
    from PyQt6.QtCore import QRect as _QR
    dj = SE.SubEditDialog(mw, str(V), str(S), [(500, 2500, "x")], 8.0)
    dj.resize(900, 600); dj.show(); pump(timeout=0.6)
    tj = dj.table
    fmj = tj.fontMetrics()
    cw = tj.columnWidth(2)
    words, line = ["reading", "rooms", "study", "areas", "second", "floor", "library", "students"], ""
    k = 0
    while fmj.horizontalAdvance(line + " " + words[k % len(words)]) < cw - 4:   # 칸 폭에서 여백만큼 모자란 한 줄
        line = (line + " " + words[k % len(words)]).strip()
        k += 1
    texts_j = [line, line + "\n" + line, " ".join([line] * 3)]
    dj._apply([(500 + i * 2000, 2400 + i * 2000, x) for i, x in enumerate(texts_j)], 0)
    pump(timeout=0.4)
    need = []
    for r in range(tj.rowCount()):
        h = fmj.boundingRect(_QR(0, 0, cw - 16, 1 << 20), int(Qt.TextFlag.TextWordWrap.value), tj.item(r, 2).text()).height() + 4
        need.append((tj.rowHeight(r), h))
    chk(tj.textElideMode() == Qt.TextElideMode.ElideNone and all(rh >= h for rh, h in need),
        "J 내용 칸 글을 '…' 로 줄이지 않고 줄 높이가 다 보이는 만큼(칸에 거의 꽉 찬 글)", "%s %s" % (tj.textElideMode(), need))
    dj._dirty = False
    dj.done(0); dj.release(); dj.deleteLater(); pump(timeout=0.2)

    # I — 261211-139 '자막 종류가 2개 이상일 때 편집할 자막 종류를 선택하거나, 2개의 자막을 같이 보면서 편집 … 합쳐지거나, 삭제하거나,
    #     새로 생기면 서로 같이 수정': 자막 고르기·함께(같은 시각끼리 짝·짝 없는 줄 따로)·지우기·합치기·나누기(짝은 글 비율)·추가하기·
    #     되돌리기 한 단계·두 파일 저장(시각 한 벌) — 실제 클릭
    import shutil as _sh
    from PyQt6.QtWidgets import QPushButton as _QPB2, QComboBox as _QCB, QTableWidget as _QTW
    from viewer import video_subs as _VS, modal_util as _mu2
    V2 = tmp / "강의 녹화.mp4"
    _sh.copyfile(V, V2)
    SA, SB = tmp / "강의 녹화.srt", tmp / "강의 녹화.ko.srt"
    SA.write_text("1\n00:00:00,500 --> 00:00:02,000\none two three four\n\n2\n00:00:02,000 --> 00:00:04,000\nsecond line\n\n"
                  "3\n00:00:04,000 --> 00:00:06,000\nthird\n\n", encoding="utf-8")
    SB.write_text("1\n00:00:00,600 --> 00:00:02,000\n하나 둘 셋 넷\n\n2\n00:00:02,100 --> 00:00:04,000\n둘째 줄\n\n"
                  "3\n00:00:06,500 --> 00:00:07,500\n번역만 있는 줄\n\n", encoding="utf-8")
    sides = _VS.load_files(str(V2))
    cuesA = [c for f, c in sides if Path(f).name == SA.name][0]
    try:
        d = SE.SubEditDialog(mw, str(V2), str(SA), cuesA, 8.0, sides=sides)
    except TypeError as ex:
        d = None
        chk(False, "I 자막 편집 창이 옆 자막 목록을 받는다(고르기·함께)", str(ex))
    if d is not None:
        d.show(); pump(timeout=0.6)
        dt = d.findChild(_QTW, "subEditTable")
        pick, partner = d.findChild(_QCB, "subEditPick"), d.findChild(_QCB, "subEditPartner")
        tog = d.findChild(_QPB2, "subEditTogether")

        def B(name):
            return d.findChild(_QPB2, name)

        def texts(col):
            return [(dt.item(r, col).text() if dt.item(r, col) else None) for r in range(dt.rowCount())]

        def pt(r, c):
            return dt.visualRect(dt.model().index(r, c)).center()

        def click_row(r, mod=Qt.KeyboardModifier.NoModifier):
            QTest.mouseClick(dt.viewport(), Qt.MouseButton.LeftButton, mod, pt(r, 0))
            pump(timeout=0.15)

        def open_ed(r, c):
            QTest.mouseClick(dt.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pt(r, c))
            pump(timeout=0.5)                    # 사람처럼 그 칸을 먼저 고르고(그 사이 이벤트가 돈다) 두 번 누른다
            QTest.mouseDClick(dt.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pt(r, c))
            pump(lambda: d._ed is not None and d._ed.isVisible(), 3)
            return d._ed
        chk(pick is not None and pick.isVisible() and pick.count() == 2 and tog is not None and tog.isVisible()
            and partner is not None and not partner.isVisible() and pick.currentText() == SA.name,
            "I 자막이 둘이면 위 줄에 자막 고르기·함께(짝 칸은 함께일 때만)", str((pick and pick.count(), pick and pick.currentText())))
        QTest.mouseClick(tog, Qt.MouseButton.LeftButton); pump(timeout=0.3)
        hdr = [dt.horizontalHeaderItem(c).text() for c in range(dt.columnCount())]
        chk(dt.columnCount() == 4 and hdr[2:] == [SA.name, SB.name] and partner.isVisible() and partner.currentText() == SB.name,
            "I 함께 — 네 열(머리글 파일 이름)·처음 짝은 번역 짝", str(hdr))
        chk(texts(2) == ["one two three four", "second line", "third", ""] and texts(3) == ["하나 둘 셋 넷", "둘째 줄", "", "번역만 있는 줄"],
            "I 같은 시각(0.3초 안)끼리 짝·짝 없는 줄은 따로 한 줄", str((texts(2), texts(3))))
        # 지우기 → 두 자막에서 함께, 되돌리기 한 번에 둘 다
        click_row(1); QTest.mouseClick(B("subEditDelete"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
        chk(dt.rowCount() == 3 and "second line" not in texts(2) and "둘째 줄" not in texts(3), "I 지우기 — 짝 줄도 함께", str(texts(3)))
        QTest.mouseClick(B("subEditUndo"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
        chk(dt.rowCount() == 4 and texts(2)[1] == "second line" and texts(3)[1] == "둘째 줄", "I 되돌리기 한 번에 두 자막", str(texts(3)))
        # 합치기(여럿 고름) → 칸마다 띄어 잇는다
        click_row(1); click_row(2, Qt.KeyboardModifier.ControlModifier)
        QTest.mouseClick(B("subEditMerge"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
        chk(dt.rowCount() == 3 and texts(2)[1] == "second line third" and texts(3)[1] == "둘째 줄", "I 합치기 — 짝 줄도 함께", str((texts(2), texts(3))))
        # 나누기 — 글자 커서 자리, 짝 칸은 같은 비율의 띄어쓰기
        ed = open_ed(0, 2)
        if ed is not None:
            cur = ed.textCursor(); cur.setPosition(13); ed.setTextCursor(cur)
        QTest.mouseClick(B("subEditSplit"), Qt.MouseButton.LeftButton); pump(timeout=0.3)
        chk(texts(2)[:2] == ["one two three", "four"] and texts(3)[:2] == ["하나 둘 셋", "넷"], "I 나누기 — 짝 칸 글은 같은 비율의 띄어쓰기에서",
            str((texts(2), texts(3))))
        # 추가하기 → 두 칸 빈 줄, 두 칸 모두 써 넣는다
        d.player.pause(); pump(timeout=0.1); d.seek(7600); pump(lambda: abs(d.player.position() - 7600) < 100, 3)
        QTest.mouseClick(B("subEditAdd"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
        chk(dt.rowCount() == 5 and any(texts(2)[r] == "" and texts(3)[r] == "" for r in range(5)), "I 추가하기 — 두 자막에 함께 빈 줄", str(texts(3)))
        QTest.mouseClick(B("subEditAdd"), Qt.MouseButton.LeftButton)
        pump(lambda: d._ed is not None and d._ed.isVisible(), 3)
        if d._ed is not None:
            ed1 = d._ed
            QTest.keyClicks(ed1, "added"); QTest.keyClick(ed1, Qt.Key.Key_Return); pump(timeout=0.3)
        ra = texts(2).index("added") if "added" in texts(2) else -1
        ed2 = open_ed(ra, 3) if ra >= 0 else None
        if ed2 is not None:
            from PyQt6.QtGui import QInputMethodEvent as _IME
            _ime = _IME(); _ime.setCommitString("추가됨")
            QApplication.sendEvent(ed2, _ime)               # 한글은 입력기 이벤트로(검사 작성 SOT §14.7.2 함정 24 — QTest 글쇠는 프로세스가 127 로 꺼짐)
            QTest.keyClick(ed2, Qt.Key.Key_Return); pump(timeout=0.3)
        chk(ra >= 0 and texts(3)[ra] == "추가됨", "I 새 줄의 짝 칸도 두 번 눌러 고침", str(texts(3)))
        # 저장 → 두 파일, 시각은 한 벌
        QTest.mouseClick(B("subEditSave"), Qt.MouseButton.LeftButton)
        pump(lambda: video_io.read_subs(SB) and video_io.read_subs(SB)[-1][2] == "추가됨", 5)
        fa, fb = video_io.read_subs(SA), video_io.read_subs(SB)
        chk([c[2] for c in fa] == ["one two three", "four", "second line third", "added"], "I 저장 — 고른 자막 파일", str(fa))
        chk([c[2] for c in fb] == ["하나 둘 셋", "넷", "둘째 줄", "번역만 있는 줄", "추가됨"], "I 저장 — 짝 자막 파일도(짝 없는 줄은 그 파일에만)", str(fb))
        chk(fb[2][0] == fa[2][0] == 2000 and fb[3][0] == 6500 and fa[-1][0] == fb[-1][0], "I 짝 줄 시각은 한 벌·짝 없는 줄은 제 시각",
            str((fa, fb)))
        # 함께 끔 → 하나만, 다른 자막을 고르면 그 자막
        QTest.mouseClick(tog, Qt.MouseButton.LeftButton); pump(timeout=0.3)
        pick.setCurrentIndex(pick.findText(SB.name)); pump(timeout=0.3)
        chk(dt.columnCount() == 3 and texts(2) == ["하나 둘 셋", "넷", "둘째 줄", "번역만 있는 줄", "추가됨"] and not partner.isVisible(),
            "I 자막 고르기 — 고른 자막만 세 열로", str(texts(2)))
        asked9 = []
        real9 = _mu2.run_modal

        def _ans9(role):
            def run(box):
                asked9.append(box.objectName())
                for bb in box.buttons():
                    if box.buttonRole(bb) == role:
                        bb.click()
                return 0
            return run
        try:
            d._commit_text(0, "고친 글")
            _mu2.run_modal = _ans9(QMessageBox.ButtonRole.RejectRole)
            pick.setCurrentIndex(pick.findText(SA.name)); pump(timeout=0.3)
            chk(asked9 == ["subEditAskSave"] and pick.currentText() == SB.name and texts(2)[0] == "고친 글",
                "I 고친 채 다른 자막을 고르면 물음 — 취소면 그대로", str((asked9, pick.currentText())))
            _mu2.run_modal = _ans9(QMessageBox.ButtonRole.DestructiveRole)
            pick.setCurrentIndex(pick.findText(SA.name)); pump(timeout=0.3)
            chk(pick.currentText() == SA.name and texts(2)[0] == "one two three" and video_io.read_subs(SB)[0][2] == "하나 둘 셋",
                "I '저장 안 함' 이면 바뀌고 그 파일은 그대로", str(texts(2)))
        finally:
            _mu2.run_modal = real9
        d.done(0); d.release(); d.deleteLater(); pump(timeout=0.2)

    # H — 261211-138 '닫기 버튼이 기능을 안해': 모달 창(실제 exec 처럼 setModal)에서 [닫기]·제목 줄 X·Esc 로 닫히고(finished),
    #     고친 것이 있으면 묻고(저장 안 함 → 닫힘·취소 → 남음), 재생하던 창을 닫아도 메인 정지 < 1초(-134)
    from PyQt6.QtCore import QTimer as _QT
    from PyQt6.QtWidgets import QPushButton as _QPB, QMessageBox as _QMB
    from viewer import modal_util as _mu

    def _modal_dlg(dirty=False):
        d = SE.SubEditDialog(mw, str(V), str(S), [(500, 2500, "하나"), (3000, 6000, "둘")], 8.0)
        d.setModal(True)
        fin = []
        d.finished.connect(lambda r: fin.append(r))
        d.show(); pump(timeout=0.5)
        if dirty:
            d._dirty = True
        return d, fin

    for how in ("button", "x", "esc"):
        d, fin = _modal_dlg()
        if how == "button":
            b = [w for w in d.findChildren(_QPB) if w.text() == "닫기"]
            QTest.mouseClick(b[0], Qt.MouseButton.LeftButton) if b else None
        elif how == "x":
            d.close()                                   # 제목 줄 X = 닫기 이벤트
        else:
            d.table.setFocus(); QTest.keyClick(d.table, Qt.Key.Key_Escape)
        pump(lambda: not d.isVisible(), 2)
        chk(not d.isVisible() and fin and d.player is None, "H 모달 창 %s 로 닫힘(finished·재생기 놓음)" % how,
            str((d.isVisible(), fin, d.player is None)))
        if d.isVisible():
            d.done(0); pump(timeout=0.2)
        d.deleteLater()
    asked = []
    real_run_h = _mu.run_modal

    def _ans(which):
        def run(box):
            asked.append(box.objectName())
            for bb in box.buttons():
                if box.buttonRole(bb) == which:
                    bb.click()
                    return 0
            return 0
        return run
    try:
        d, fin = _modal_dlg(dirty=True)
        _mu.run_modal = _ans(_QMB.ButtonRole.RejectRole)          # 취소
        d.close(); pump(timeout=0.3)
        chk(d.isVisible() and not fin and asked == ["subEditAskSave"], "H 고친 것이 있으면 묻고 — 취소면 창이 남음", str((asked, fin)))
        _mu.run_modal = _ans(_QMB.ButtonRole.DestructiveRole)     # 저장 안 함
        b = [w for w in d.findChildren(_QPB) if w.text() == "닫기"]
        QTest.mouseClick(b[0], Qt.MouseButton.LeftButton)
        pump(lambda: not d.isVisible(), 2)
        chk(not d.isVisible() and fin and asked.count("subEditAskSave") == 2, "H '저장 안 함' 이면 닫힘(한 번만 물음)", str((asked, fin)))
        if d.isVisible():
            d.done(0)
        d.deleteLater()
    finally:
        _mu.run_modal = real_run_h
    # 재생하던 모달 창을 [닫기] — 메인 정지
    import time as _t
    beat = {"t": _t.monotonic(), "max": 0.0}

    def _tick():
        now = _t.monotonic(); beat["max"] = max(beat["max"], now - beat["t"]); beat["t"] = now
    hb = _QT(); hb.setInterval(20); hb.timeout.connect(_tick); hb.start()
    d, fin = _modal_dlg()
    d.play_range(0); pump(lambda: d.playing(), 3); pump(timeout=0.5)
    beat["t"], beat["max"] = _t.monotonic(), 0.0
    b = [w for w in d.findChildren(_QPB) if w.text() == "닫기"]
    QTest.mouseClick(b[0], Qt.MouseButton.LeftButton)
    pump(timeout=1.2)
    hb.stop()
    chk(not d.isVisible() and beat["max"] < 1.0, "H 재생하던 창을 [닫기] — 닫히고 메인 정지 < 1초", "%.2fs %s" % (beat["max"], d.isVisible()))
    if d.isVisible():
        d.done(0)
    d.deleteLater(); pump(timeout=0.2)

    # F — 261211-135 '테이블이 예전 스타일이야. 명함의 테이블 스타일로': 공용 목록 표 꾸밈(격자선 없음·옅게 번갈아·고른 줄 회색), 시간 칸은 고른 줄에 녹게, 다크도
    from PyQt6.QtGui import QColor as _QC, QPalette as _QP
    from PyQt6.QtWidgets import QApplication as _QA
    try:
        from viewer.widgets import list_table as LT
    except ImportError:
        LT = None
    dlg = SE.SubEditDialog(mw, str(V), str(S), [(500, 2500, "하나"), (3000, 6000, "둘"), (6500, 7500, "셋")], 8.0)
    dlg.resize(900, 500); dlg.show(); pump(timeout=0.6)
    tb = dlg.findChild(QTableWidget, "subEditTable")
    lc = LT.LIST_TABLE_COLORS["light"] if LT else {}
    chk(LT is not None and not tb.showGrid() and tb.alternatingRowColors() and tb.styleSheet() == LT.table_css(lc),
        "F 자막 표 = 명함찾기 목록 표와 같은 공용 꾸밈(격자선 없음·번갈아 줄)", tb.styleSheet()[:60])
    from viewer.widgets import bizcard_find_dialog as _BF
    chk(LT is not None and _BF.DETAIL_BG is LT.LIST_TABLE_COLORS, "F 명함찾기도 같은 색 표를 쓴다(한 벌)")
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(1, 2))
    pump(timeout=0.4)
    dlg.player.pause(); pump(timeout=0.2)
    img = tb.viewport().grab().toImage()
    r2 = tb.visualRect(tb.model().index(1, 2))
    px = _QC(img.pixel(r2.right() - 6, r2.center().y()))
    want = _QC(lc.get("sel", "#000000"))
    hi = tb.palette().color(_QP.ColorRole.Highlight)
    chk(abs(px.red() - want.red()) + abs(px.green() - want.green()) + abs(px.blue() - want.blue()) < 24,
        "F 고른 줄 = 옅은 회색(진한 파랑 아님)", "%s vs %s (강조 %s)" % (px.name(), want.name(), hi.name()))
    sp = tb.cellWidget(1, 0)
    chk(sp is not None and not sp.hasFrame() and sp.palette().color(_QP.ColorRole.Base).name() == want.name(),
        "F 시간 칸은 테두리 없이 고른 줄 색에 녹는다")
    old = _QA.palette()
    dark = _QP(old)
    for role, col in ((_QP.ColorRole.Window, "#202124"), (_QP.ColorRole.Base, "#1e1e20"), (_QP.ColorRole.Text, "#e6e6e6"),
                      (_QP.ColorRole.WindowText, "#e6e6e6")):
        dark.setColor(role, _QC(col))
    _QA.setPalette(dark); pump(timeout=0.5)
    dc = LT.LIST_TABLE_COLORS["dark"] if LT else {}
    sp = tb.cellWidget(dlg.row(), 0)
    chk(LT is not None and tb.styleSheet() == LT.table_css(dc) and sp is not None
        and sp.palette().color(_QP.ColorRole.Base).name() == _QC(dc["sel"]).name(),
        "F 다크 테마로 바꾸면 표·시간 칸도 다크 색",
        str((tb.styleSheet()[11:30], sp is not None and sp.palette().color(_QP.ColorRole.Base).name(), dlg.row())))
    pump(timeout=0.2)                                  # 새 QSS 가 그려질 때까지
    sp = tb.cellWidget(dlg.row(), 0)
    pxd = _QC(tb.viewport().grab(sp.geometry()).toImage().pixel(1, sp.height() // 2)) if sp is not None else _QC("#ffffff")
    wd = _QC(dc.get("sel", "#000000"))
    chk(abs(pxd.red() - wd.red()) + abs(pxd.green() - wd.green()) + abs(pxd.blue() - wd.blue()) < 24,
        "F 다크 — 시간 칸 그려진 바탕도 다크 고른 줄 색(안쪽 글 칸 포함)", "%s vs %s" % (pxd.name(), wd.name()))
    _QA.setPalette(old); pump(timeout=0.3)
    dlg._dirty = False; dlg.close(); pump(timeout=0.3); dlg.deleteLater()

    # CC 메뉴 — 261211-171(사용자 결정 '두 창을 하나로'): '자막 편집' 은 없애고 '자막 만들기·관리' 창의 ④ 나누기·적용에서 고침 → 저장하면 본문에 곧바로
    pb._subs_load(); pb.subs_choose(("file", 0)); pump(timeout=0.2)
    m = pb.subs_menu(pb.bar)
    ea = [a for a in m.actions() if a.objectName() == "polyvidSubsEdit"]
    wa = [a for a in m.actions() if a.objectName() == "polyvidSubsWork"]
    chk(not ea and wa and wa[0].isEnabled(), "C CC 메뉴 — '자막 편집' 없음 · '자막 만들기·관리'")
    m.deleteLater()
    from viewer import modal_util
    from PyQt6.QtWidgets import QMessageBox as _QMB2
    real_run, real_q2 = modal_util.run_modal, _QMB2.question
    steps = []

    def fake_run(d):
        if not hasattr(d, "go_step"):
            return real_run(d)
        steps.append((d.step, len(d.cues)))
        d._commit_text(0, "창에서 고침"); d.save()
        return 0
    modal_util.run_modal = fake_run
    _QMB2.question = lambda *a, **k: _QMB2.StandardButton.Yes
    try:
        n_cues = len(video_io.read_subs(S))
        wa[0].trigger(); pump(lambda: steps, 5)
    finally:
        modal_util.run_modal, _QMB2.question = real_run, real_q2
    from viewer import video_submake_ui as _UI
    chk(steps == [(_UI.S_FINAL, n_cues)], "C 1차 파일이 없으면 ④ 로 열리고 최종 = 지금 자막 줄 그대로", str((steps, n_cues)))
    pb.player.setPosition(5000); pump(lambda: pb.sub_text() == "창에서 고침", 4)
    chk(video_io.read_subs(S)[0][2] == "창에서 고침" and pb.sub_text() == "창에서 고침", "C 창에서 저장 → 본문 자막 곧바로", repr(pb.sub_text()))
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
