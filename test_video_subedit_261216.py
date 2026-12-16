# -*- coding: utf-8 -*-
"""자막 글 고치기 (동영상 보기 SOT §4.17, 261211-124 사용자 지시·결정).

A. 순수 함수 — 나누기·합치기·넣기·지우기·전체 시간 밀기·찾아 바꾸기·지금 줄·저장 자리(.srt 그대로 · .smi → 같은 이름 .srt · 있으면 (1))
B. 본문 바로 고침 — 재생 중 자막 글을 실제로 누르면 멈추고 글 칸 · 글 쓰고 Enter → 그 .srt 에 곧바로 · Esc 취소 ·
   두 번 누름이 쪽 맞춤으로 새지 않음 · 글 밖을 누르면 글 칸 없음 · .smi 를 고치면 같은 이름 .srt 가 생기고 그것으로
C. 편집 창(261211-131 목록 표) — 열(체크·시작·끝·내용) · 종전 고치기 칸·[ 시작으로·끝으로 ] 없음 · 되돌리기·다시 하기 아이콘 ·
   줄을 누르면 그 줄 범위 재생(끝에서 멈춤) · 고른 줄 시간 칸 위 단추 · 내용 두 번 누름 → 칸 안 편집(멈춤·Shift+Enter·Enter·Esc) ·
   글자 커서 자리 나누기 · 체크 → 합치기·지우기 · 추가하기 → 끝 설정 → 내용 · 찾아 바꾸기 · 전체 시간 밀기 · 저장 → .srt ·
   고친 채 닫으면 저장할지 묻기 · CC 메뉴 '자막 편집…' → 저장하면 본문에 곧바로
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
    pump(lambda: pb.sub_text() == "처음 자막" and pb.position_ms() < 2000, 3)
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

    # C — 편집 창(261211-131 목록 표: 체크 · 시작 · 끝 · 내용 — 실제 클릭·키)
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

    def check_row(r):
        QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(r, 0, 11))
        pump(timeout=0.1)

    def open_ed(r):
        QTest.mouseDClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(r, 3))
        pump(lambda: cell_ed() is not None and cell_ed().isVisible(), 3)
        return cell_ed()
    hdr = [tb.horizontalHeaderItem(c).text() for c in range(tb.columnCount())]
    chk(tb is not None and tb.rowCount() == 2 and hdr[1:] == ["시작", "끝", "내용"] and dlg.row() == 0 and not dlg.playing(),
        "C 표 열(체크·시작·끝·내용)·두 줄·첫 줄 고름(열 때는 재생 안 함)", str(hdr))
    chk(all(dlg.findChild(QWidget_, n) is None for QWidget_ in (QPushButton, QPlainTextEdit) for n in
            ("subEditSetStart", "subEditSetEnd", "subEditText", "subEditInsert")) and dlg.findChild(QTableWidget, "subEditList") is None,
        "C 종전 아래 고치기 칸·[ 시작으로·끝으로 ] 없음")
    chk(btn("subEditUndo").text() == "" and not btn("subEditUndo").icon().isNull() and not btn("subEditRedo").icon().isNull(),
        "C 되돌리기·다시 하기는 아이콘 단추")
    # 줄을 누르면 그 줄 범위를 재생(끝에서 멈춤)
    QTest.mouseClick(tb.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, cell_pt(1, 3))
    pump(lambda: dlg.playing() and dlg.player.position() >= 2900, 4)
    chk(dlg.row() == 1 and dlg.playing() and dlg.player.position() < 4000, "C 줄을 누르면 그 줄 시작부터 재생", str(dlg.player.position()))
    pump(lambda: not dlg.playing(), 6)
    chk(not dlg.playing() and 5800 <= dlg.player.position() <= 6400, "C 그 줄 끝에서 멈춤", str(dlg.player.position()))
    # 시간 칸 — 고른 줄의 위·아래 단추 칸
    sp_a = tb.cellWidget(1, 1)
    chk(isinstance(sp_a, QAbstractSpinBox) and sp_a.objectName() == "subEditStart" and tb.cellWidget(0, 1) is None,
        "C 고른 줄에만 시작·끝 위·아래 단추 칸")
    if sp_a is not None:
        sp_a.setFocus(); QTest.keyClick(sp_a, Qt.Key.Key_Up); pump(timeout=0.2)
    chk(dlg.cues[1][0] == 3100 and tb.item(1, 1).text() == SE.fmt_ms(3100), "C 시작 칸 위 단추(0.1초) → 표·자막 바뀜", str(dlg.cues))
    # 내용 칸 — 두 번 누르면 칸 안에서 고침, 쓰면 영상 멈춤, Enter 확정
    dlg.player.play(); pump(lambda: dlg.playing(), 3)
    ed = open_ed(1)
    chk(ed is not None and not dlg.playing(), "C 내용 두 번 누르면 칸 안 편집·영상 멈춤")
    if ed is not None:
        QTest.keyClick(ed, Qt.Key.Key_End); QTest.keyClicks(ed, "!")
        QTest.keyClick(ed, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier); QTest.keyClicks(ed, "x")
        QTest.keyClick(ed, Qt.Key.Key_Return); pump(timeout=0.2)
    chk(dlg.cues[1][2] == "셋 apple!\nx" and tb.item(1, 3).text() == "셋 apple!\nx" and (cell_ed() is None or not cell_ed().isVisible()),
        "C Shift+Enter 줄바꿈·Enter 확정 → 표에", repr(dlg.cues[1][2]))
    QTest.mouseClick(btn("subEditUndo"), Qt.MouseButton.LeftButton); pump(timeout=0.1)
    chk(dlg.cues[1][2] == "셋 apple" and tb.item(1, 3).text() == "셋 apple", "C 되돌리기 아이콘", str(dlg.cues))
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
    # 체크 → 합치기
    check_row(0); check_row(1)
    chk(dlg.checked() == [0, 1], "C 줄 앞 체크 칸", str(dlg.checked()))
    QTest.mouseClick(btn("subEditMerge"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(len(dlg.cues) == 2 and dlg.cues[0] == (500, 3000, "하나 둘") and dlg.checked() == [], "C 체크한 줄 합치기", str(dlg.cues))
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
    # 체크 여럿 → 지우기
    check_row(0); check_row(2)
    QTest.mouseClick(btn("subEditDelete"), Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(dlg.cues == [(4100, 7000, "셋 사과!\nx")] and tb.rowCount() == 1, "C 체크한 줄 함께 지우기", str(dlg.cues))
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

    # CC 메뉴 '자막 편집…' → 저장하면 본문에 곧바로
    pb._subs_load(); pb.subs_choose(("file", 0)); pump(timeout=0.2)
    m = pb.subs_menu(pb.bar)
    ea = [a for a in m.actions() if a.objectName() == "polyvidSubsEdit"]
    chk(ea and ea[0].isEnabled(), "C CC 메뉴에 '자막 편집…'")
    from viewer import modal_util
    real_run = modal_util.run_modal

    def fake_run(d):
        d._commit_text(0, "창에서 고침"); d.save()
        return 0
    modal_util.run_modal = fake_run
    try:
        ea[0].trigger(); pump(timeout=0.5)
    finally:
        modal_util.run_modal = real_run
    pb.player.setPosition(5000); pump(lambda: pb.sub_text() == "창에서 고침", 4)
    chk(video_io.read_subs(S)[0][2] == "창에서 고침" and pb.sub_text() == "창에서 고침", "C 창에서 저장 → 본문 자막 곧바로", repr(pb.sub_text()))
    pb.subs_choose(None)
    m = pb.subs_menu(pb.bar)
    chk(not [a for a in m.actions() if a.objectName() == "polyvidSubsEdit"][0].isEnabled(), "C 끔·트랙이면 편집 꺼짐")
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
