# -*- coding: utf-8 -*-
"""텍스트 창에 자막·번역 자막·두 자막·자막 크기 (동영상 보기 SOT §4.19, 텍스트 창 SOT §2.4, 261211-132 사용자 지시).

A. 순수 — 번역 자막 짝(이름만)·원본 찾기·보이는 자막 값대로 위·아래 줄
B. 텍스트 창 자막 목록 — 동영상을 열고 텍스트 탭: 줄 = 자막, 시각은 왼쪽 여백(글에 없음 — 고칠 수 없다), PDF 전용 단추 숨김 ·
   실제 키로 글을 고치면 재생 자막에 곧바로·잠시 뒤 그 .srt 에 · 다른 줄로 가면 재생 자리가 그 자막 시작 ·
   여백을 실제로 누르면 '자막 편집 창에서' 안내 → 열면 그 줄로
C. 번역 — 번역이 덜 됐으면 '자막으로 적용' 이 쓰지 않음 · 실제 클릭으로 <이름>.ko.srt(같은 시각) · 나란히 = 함께(두 줄) · 번역만 = 번역 · 원문만 = 원본
D. CC 메뉴 — 자막 파일 여럿 체크(261211-144, 종전 원본·번역·함께) · 자막 크기(글자가 1.5배) · 두 줄 띠가 영상 폭 안
E. 사진으로 넘기면 자막 목록 모양을 거둔다
실제 MainWindow·실제 클릭·키(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 ffmpeg 로 만든다. 번역 엔진은 쓰지 않는다(번역창 글을 바꿔 끼움).
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_text_subs_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "텍스트 창 자막", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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
F = [(Path("v.srt"), []), (Path("v.ko.srt"), []), (Path("w.ko.srt"), []), (Path("v.en.srt"), [])]
chk(VS.tr_index(F, "d/v.mp4", 0) == 1 and VS.tr_index(F, "d/v.mp4", 3) == 1 and VS.tr_index(F, "d/v.mp4", 1) == 3,
    "A 번역 자막 짝 — <이름>.ko/.en.srt, 원본 언어와 다른 것", str([VS.tr_index(F, "d/v.mp4", k) for k in range(4)]))
chk(VS.orig_index(F, "d/v.mp4", 1) == 0 and VS.orig_index(F, "d/v.mp4", 0) == 0, "A 번역 자막을 고르면 원본")
chk(VS.tr_index([(Path("v.srt"), [])], "d/v.mp4", 0) is None, "A 짝이 없으면 None")


chk(VS.index_of_tag(F, "d/v.mp4", "ko") == 1 and VS.index_of_tag(F, "d/v.mp4", "ja") is None, "A 꼬리로 번역 자막 찾기(261211-144 — 원본·번역·함께 값은 여럿 체크로)")

FF = video_io.find_ffmpeg()
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_text_subs_"))
try:
    if not FF:
        print("SKIP - ffmpeg.exe 없음 — B~E")
        raise SystemExit
    V = tmp / "clip.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=8",
                    "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(V)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    S = tmp / "clip.srt"
    S.write_text("1\n00:00:00,500 --> 00:00:03,000\nhello world\n\n2\n00:00:03,000 --> 00:00:06,000\nsecond line\n\n", encoding="utf-8")
    from PyQt6.QtGui import QImage
    img = QImage(320, 200, QImage.Format.Format_RGB32)
    img.fill(0x336699)
    img.save(str(tmp / "photo.png"))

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
    pump(timeout=0.5)
    pb = mv.__dict__.get("_polyvid")
    tp = mw.text_panel
    tp.set_translate_enabled(False)
    mw._vm_text(); pump(timeout=0.5)
    from viewer import video_text as VT

    # B — 텍스트 창 자막 목록
    pump(lambda: tp.sub_mode() and len(tp.rows()) == 2, 4)
    doc_text = tp.edit.toPlainText()
    chk(tp.sub_mode() and [r["text"] for r in tp.rows()] == ["hello world", "second line"], "B 텍스트 창 줄 = 자막", str(tp.rows()))
    chk(tp.gutter_labels() == ["0:00.5–0:03.0", "0:03.0–0:06.0"] and tp._gutter.isVisible() and "0:00" not in doc_text,
        "B 시작–끝은 왼쪽 여백에 보기만(글에 없다)", str((tp.gutter_labels(), doc_text)))
    chk(not tp.btn_ocr.isVisible() and not tp.btn_word.isVisible() and not tp.btn_hl.isVisible() and not tp.btn_bm.isVisible(),
        "B 재OCR·Word·하이라이트·책갈피 단추 숨김")
    pb.play(); pump(lambda: pb.playing(), 5)
    pb.player.setPosition(1500); pump(lambda: pb.sub_text() == "hello world", 5)
    pb.pause(); pump(timeout=0.2)
    tp.edit.setFocus()
    cur = tp.edit.textCursor()
    cur.setPosition(len("hello world"))
    tp.edit.setTextCursor(cur)
    pump(timeout=0.1)
    QTest.keyClicks(tp.edit, "X")
    pump(timeout=0.2)
    chk(pb.sub_text() == "hello worldX", "B 고친 글이 재생 자막에 곧바로", repr(pb.sub_text()))
    chk(video_io.read_subs(S)[0][2] == "hello world", "B 치는 동안은 아직 파일에 쓰지 않음")
    pump(timeout=VT.SAVE_MS / 1000.0 + 0.4); VT.wait(mw); pump(timeout=0.3)
    chk(video_io.read_subs(S) == [(500, 3000, "hello worldX"), (3000, 6000, "second line")], "B 잠시 뒤 그 .srt 에(시각 그대로)",
        str(video_io.read_subs(S)))
    chk(not any(p.name.startswith("~") for p in tmp.iterdir()), "B 임시 파일 없음")
    QTest.keyClick(tp.edit, Qt.Key.Key_Down); pump(lambda: abs(pb.player.position() - 3000) < 200, 3)
    chk(tp.current_line() == 1 and abs(pb.player.position() - 3000) < 200, "B 다른 줄로 가면 재생 자리가 그 자막 시작", str(pb.player.position()))
    # 여백 누름 → 안내
    from viewer import modal_util, video_subedit
    asked, opened = [], []
    real_run, real_edit = modal_util.run_modal, video_subedit.ui_edit

    def fake_run(box, answer="cancel"):
        asked.append(box.objectName())
        want = [b for b in box.buttons() if box.buttonRole(b) == QMessageBox_.ButtonRole.AcceptRole] if answer == "yes" else \
               [b for b in box.buttons() if box.buttonRole(b) == QMessageBox_.ButtonRole.RejectRole]
        if want:
            want[0].click()
        return 0
    from PyQt6.QtWidgets import QMessageBox as QMessageBox_
    g = tp._gutter
    blk = tp.edit.document().findBlockByNumber(1)
    y = int(tp.edit.document().documentLayout().blockBoundingRect(blk).top() - tp.edit.verticalScrollBar().value() + 4)
    modal_util.run_modal = fake_run
    try:
        QTest.mouseClick(g, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(10, y))
        pump(timeout=0.2)
        modal_util.run_modal = lambda box: fake_run(box, "yes")
        video_subedit.ui_edit = lambda mw_, pb_, row=None: opened.append(row)
        QTest.mouseClick(g, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(10, y))
        pump(timeout=0.2)
    finally:
        modal_util.run_modal, video_subedit.ui_edit = real_run, real_edit
    chk(asked == ["polyvidTextTimeAsk", "polyvidTextTimeAsk"] and opened == [1], "B 여백(시각)을 누르면 '자막 편집 창에서' 안내 → 열면 그 줄",
        str((asked, opened)))
    # 261211-145 C7: 배경 쓰기가 느려도 여백 누름이 메인을 세우지 않는다(종전 th.join(5.0)) — 쓰기가 끝난 뒤 창
    from viewer import video_asr as VA
    real_ws = VA.write_srt
    VA.write_srt = lambda cues, dst: (time.sleep(1.2), real_ws(cues, dst))[1]
    opened.clear()
    try:
        tp.edit.setFocus()
        QTest.keyClick(tp.edit, Qt.Key.Key_End)
        QTest.keyClicks(tp.edit, "Y"); pump(timeout=0.1)
        modal_util.run_modal = lambda box: fake_run(box, "yes")
        video_subedit.ui_edit = lambda mw_, pb_, row=None: opened.append(row)
        t0 = time.monotonic()
        VT.on_gutter(mw, 1)
        took = time.monotonic() - t0
        early = list(opened)
        pump(lambda: opened, 5)
    finally:
        VA.write_srt = real_ws
        modal_util.run_modal, video_subedit.ui_edit = real_run, real_edit
    chk(took < 0.5 and early == [] and opened == [1] and video_io.read_subs(S)[1][2] == "second lineY",
        "B 느린 배경 쓰기 — 여백 누름은 기다리지 않고, 쓰기가 끝난 뒤 편집 창(261211-145 C7)", "%.2fs %s %s" % (took, early, opened))
    QTest.keyClick(tp.edit, Qt.Key.Key_Backspace)
    pump(timeout=VT.SAVE_MS / 1000.0 + 0.4); VT.wait(mw); pump(timeout=0.3)

    # C — 번역 → 자막으로 적용
    tp.set_translate_mode("side")
    tp.set_translate_enabled(True); pump(timeout=0.3)
    chk(tp.btn_sub_apply.isVisible(), "C 번역이 켜지면 '자막으로 적용' 단추")
    from viewer.widgets.translate_pane import PENDING
    tp.tr_pane.text_of = lambda k: PENDING                  # 번역창이 아직 채우는 줄(…) — 261211-137 부터 '덜 됨' 은 이것만
    tp.tr_pane._pick_pair = lambda: "en-ko"
    QTest.mouseClick(tp.btn_sub_apply, Qt.MouseButton.LeftButton); pump(timeout=0.3)
    K = tmp / "clip.ko.srt"
    chk(not K.exists(), "C 번역이 덜 됐으면 쓰지 않음")
    fake = ["안녕 세상", "둘째 줄"]
    tp.tr_pane.text_of = lambda k: fake[k] if 0 <= k < 2 else ""
    QTest.mouseClick(tp.btn_sub_apply, Qt.MouseButton.LeftButton)
    pump(lambda: K.exists(), 5); pump(timeout=0.4)
    chk(K.exists() and video_io.read_subs(K) == [(500, 3000, "안녕 세상"), (3000, 6000, "둘째 줄")], "C 실제 클릭 → <이름>.ko.srt(같은 시각)",
        str(video_io.read_subs(K) if K.exists() else None))
    kn = [Path(str(f)).name for f, _c in pb._side_subs]
    chk(len(pb._side_subs) == 2 and tp.sub_mode() and [r["text"] for r in tp.rows()][0] == "hello worldX", "C 짝 생김 · 텍스트 창은 원본 그대로", str(tp.rows()))
    pb.player.setPosition(1500); pump(lambda: "안녕" in pb.sub_text(), 4)
    chk(pb.sub_text() == "hello worldX\n안녕 세상", "C 나란히 = 두 자막", repr(pb.sub_text()))
    tp._pick_translate_mode("only"); pump(timeout=0.2)
    chk(pb.sub_text() == "안녕 세상" and [kn[i] for i in pb.subs_files()] == ["clip.ko.srt"], "C 번역만 = 번역 자막", repr(pb.sub_text()))
    chk(tp._gutter_tr.isVisible(), "C 번역만 보기에서도 시각 여백")
    QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton); pump(timeout=0.2)
    chk(not tp.btn_tr.isChecked() and pb.sub_text() == "hello worldX" and not tp.btn_sub_apply.isVisible(),
        "C 원문만 = 원본 자막·적용 단추 숨김", repr(pb.sub_text()))

    # D — CC 메뉴
    m = pb.subs_menu(pb.bar)
    names = [a.objectName() for a in m.actions()]
    chk(not any(n.startswith("polyvidSubsShow") for n in names) and "polyvidSubsFile1" in names, "D CC 메뉴 — 옛 원본·번역·함께 없음, 자막 줄 체크(261211-144)", str(names))
    [a for a in m.actions() if a.objectName() == "polyvidSubsFile%d" % kn.index("clip.ko.srt")][0].trigger(); pump(timeout=0.2)
    chk(pb.sub_text() == "hello worldX\n안녕 세상", "D 번역 자막도 체크 → 두 자막", repr(pb.sub_text()))
    lay = pb._subs_layer
    px0 = lay.txt.font().pixelSize()
    sm = [a for a in m.actions() if a.menu() is not None and a.menu().objectName() == "polyvidSubsSize"]
    chk(bool(sm), "D CC 메뉴 '자막 크기'")
    if sm:
        [a for a in sm[0].menu().actions() if a.objectName() == "polyvidSubsSize150"][0].trigger(); pump(timeout=0.2)
    px1 = lay.txt.font().pixelSize()
    chk(abs(px1 - px0 * 1.5) <= 2 and pic.get("video_sub_size") == 150, "D 자막 크기 150% → 글자 1.5배·기억", "%s → %s" % (px0, px1))
    VS.set_size(mw, 100); pump(timeout=0.1)
    # 두 줄 띠가 영상 폭 안(아주 긴 글)
    lay.set_text("long " * 60, "긴 번역 " * 40); pump(timeout=0.1)
    sr = lay.visible_rect()
    bg = lay.bg.rect()
    chk(bg.left() >= sr.left() - 1 and bg.right() <= sr.right() + 1, "D 긴 두 줄 띠도 영상 폭 안(줄바꿈)", str((bg, sr)))
    pb.subs_refresh_view(); pump(timeout=0.1)

    # F — 261211-136 '상태 줄 글자 겹침': 알림이 떠 있는 동안 본문 정보 줄(떠 있는 단추)은 숨고, 알림이 사라지면
    #     텍스트 창 정보 줄(상태 줄 왼쪽 일반 칸) 글을 덮지 않는 자리로(자리가 없으면 숨음) — 실제 알림을 띄워 본다
    host = mw.page_nav_host
    ib = host.info_line(0)
    mw.status.clearMessage(); pump(timeout=0.4)
    tp.info.setText("자막 " + "가" * 40 + " · 99줄"); pump(timeout=0.4)

    def _overlap():
        pi = mw._panel_info
        if not (ib.isVisible() and pi.isVisible() and tp.info.isVisible()):
            return False
        x0 = tp.info.mapTo(mw.status, tp.info.rect().topLeft()).x() + tp.info.contentsMargins().left()
        x1 = x0 + tp.info.fontMetrics().horizontalAdvance(tp.info.text())
        return ib.geometry().left() < x1 and ib.geometry().right() > x0
    chk(tp.info.isVisible() and not _overlap(), "F 알림이 없을 때 — 본문 정보 줄이 텍스트 창 정보 줄 글을 덮지 않음",
        str((ib.isVisible(), ib.geometry().getRect(), tp.info.text()[:10])))
    mw.status.showMessage("알림 " * 3, 600); pump(timeout=0.2)
    chk(not ib.isVisible() and not mw._panel_info.isVisible(), "F 알림이 뜨면 상시 글(본문 정보 줄·텍스트 창 정보 줄)은 숨음",
        str((ib.isVisible(), mw._panel_info.isVisible())))
    pump(lambda: not mw.status.currentMessage(), 3); pump(timeout=0.3)
    chk(mw._panel_info.isVisible() and not _overlap(), "F 알림이 사라지면 상시 글이 돌아오고 겹치지 않음")

    # G — 261211-137 '번역이 끝났는데 아직이라 함': 번역 모델이 빈 글을 돌려준 줄은 끝난 줄 — 실제 번역 일꾼 길(rowDone → 번역창)로
    from viewer.study import offline_mt as MT
    if MT.engine_importable() and MT.model_ready("en-ko"):
        del tp.tr_pane.text_of
        del tp.tr_pane._pick_pair
        real_ts = MT.translate_styled
        MT.translate_styled = lambda eng, text, pair, terms=(), style=None: "" if "second" in text else real_ts(eng, text, pair, terms, style)
        try:
            K.unlink()
            tp.set_translate_enabled(True); tp._pick_translate_mode("side"); pump(timeout=0.3)
            if not tp.btn_tr.isChecked():
                QTest.mouseClick(tp.btn_tr, Qt.MouseButton.LeftButton)
            tp.tr_pane.set_direction("en-ko")
            tp.tr_pane.retranslate()
            pump(lambda: tp.tr_pane._out and PENDING not in tp.tr_pane._out, 90); pump(timeout=0.3)
            out = list(tp.tr_pane._out)
            msgs = []
            real_sm = mw.status.showMessage
            mw.status.showMessage = lambda m, ms=0: (msgs.append(m), real_sm(m, ms))
            try:
                QTest.mouseClick(tp.btn_sub_apply, Qt.MouseButton.LeftButton)
                pump(lambda: K.exists(), 5); pump(timeout=0.3)
            finally:
                del mw.status.showMessage
            subs = video_io.read_subs(K) if K.exists() else None
            chk(len(out) == 2 and out[1] == "" and K.exists() and subs is not None and len(subs) == 2 and subs[1][2] == "second line",
                "G 번역이 빈 줄이 있어도 '아직' 이 아니라 적용 — 그 줄은 원문 그대로", str((out, subs, msgs)))
            chk(any("1" in m for m in msgs) and not any("아직" in m for m in msgs), "G 원문으로 둔 줄 수를 알림", str(msgs))
        finally:
            MT.translate_styled = real_ts
    else:
        print("SKIP - 번역 모델 없음 — G")

    # E — 사진으로 넘기면 거둔다
    mw._photo_open_file(str(tmp / "photo.png"))
    pump(lambda: not tp.sub_mode(), 4); pump(timeout=0.3)
    chk(not tp.sub_mode() and tp.gutter_labels() is None and tp.btn_ocr.isVisible(), "E 사진으로 넘기면 자막 목록 모양 거둠")
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
