# -*- coding: utf-8 -*-
"""261211-175: 발표 '타이틀' — 등록·스타일·폴더째 옮기기(발표 SOT §6.11). 실제 MainWindow 발표·관리 창(오프스크린).

  S 저장(title_styles): 사본·같은 이름·암호 PDF·취소가 반쪽을 남기지 않음·밖을 가리키는 경로 버림·더 새 판은 읽기만·모르는 키 남김·쓸 수 없는 이름
  M 관리 창: 실제 단추로 새 스타일·추가·위로·음악·다른 이름으로·이름 변경·빼기·삭제(휴지통), 폴더를 옮겨도 그대로
  T Ctrl+1: 고른 항목을 띄움 — 사진·PDF 그림이 보임, 화살표로 쪽·항목 넘김(끝 뒤 처음), 스페이스바·누름이면 닫힘(쪽 그대로)
  U 메뉴: 항목 체크·골라 띄움·스타일 불러오기, 띠 단추, 항목이 없으면 관리 창
  V 동영상은 되풀이·음악이 있으면 소리 끔, 음악은 항목을 넘겨도 이어지고 닫으면 놓음(ffmpeg.exe 없으면 명시적 SKIP)
수정 전 코드로 실패한다."""
import json, os, shutil, subprocess, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMenu, QPushButton, QWidget
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_title_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "타이틀 261218", echo=False)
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


K, M, L = Qt.Key, Qt.KeyboardModifier, Qt.MouseButton.LeftButton
from PyQt6.QtTest import QTest
tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_title_"))
pres = None


def cover():
    return next((w for w in pres.findChildren(QWidget, "presCover") if w.isVisible()), None)


def key(k, mod=M.NoModifier):
    QTest.keyClick(QApplication.focusWidget() or pres, k, mod); pump(timeout=0.05)


def center():
    """겹 가운데 색."""
    im = cover().grab().toImage()
    return im.pixelColor(im.width() // 2, im.height() // 2)


def near(c, rgb):
    return all(abs(a - b) < 12 for a, b in zip((c.red(), c.green(), c.blue()), rgb))


try:
    import pymupdf
    from PIL import Image
    src = tmp / "원본"; src.mkdir()
    P1, P2, DOC, LOCK = src / "시작.png", src / "휴식.jpg", src / "안내.pdf", src / "잠김.pdf"
    Image.new("RGB", (800, 450), (200, 30, 30)).save(P1)
    Image.new("RGB", (450, 800), (30, 30, 200)).save(P2, quality=95)
    d = pymupdf.open()
    for rgb in ((0, 0.6, 0), (0.6, 0.6, 0)):
        pg = d.new_page(width=800, height=450)
        pg.draw_rect(pg.rect, color=rgb, fill=rgb)
    d.save(str(DOC))
    d.save(str(LOCK), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y"); d.close()
    root = tmp / "타이틀"

    # ── S ──
    from viewer import title_styles as TS
    st = TS.create(root, "세미나")
    got, bad = TS.import_files(st.folder, [P1, LOCK, DOC])
    chk(got == ["시작.png", "안내.pdf"] and [w for _f, w in bad] == ["locked"], "S 사본을 넣고 암호 PDF 는 뺀다", str((got, bad)))
    got2, _ = TS.import_files(st.folder, [P1])
    chk(got2 == ["시작 (2).png"] and P1.exists(), "S 같은 이름이면 (2)·원본 그대로", str(got2))
    before = sorted(os.listdir(st.folder))
    n = [0]

    def stop():
        n[0] += 1
        return n[0] > 3
    try:
        TS.import_files(st.folder, [P2, DOC], cancelled=stop)
        chk(False, "S 취소가 걸린다")
    except TS.Cancelled:
        chk(sorted(os.listdir(st.folder)) == before, "S 취소하면 반쪽 파일이 남지 않는다", str(os.listdir(st.folder)))
    st.items = ["시작.png", "안내.pdf"]; st.raw["memo"] = 7; st.save()
    raw = json.loads((st.folder / "style.json").read_text(encoding="utf-8"))
    chk(raw["version"] == 1 and raw["memo"] == 7 and raw["items"] == [{"file": "시작.png"}, {"file": "안내.pdf"}], "S 저장 형식·모르는 키 남김", str(raw))
    evil = root / "밖"; evil.mkdir()
    (evil / "style.json").write_text(json.dumps({"kind": TS.KIND, "version": 1, "items": [
        {"file": "../세미나/시작.png"}, {"file": "C:\\x\\y.jpg"}, {"file": ".."}, {"file": 3}, "z", {"file": "a.exe"}], "music": {"file": "..\\b.mp3"}}), encoding="utf-8")
    e = TS.load(evil)
    chk(e.items == ["시작.png", "y.jpg"] and e.present() == [] and e.music == "b.mp3" and e.music_path() is None, "S 폴더 밖을 가리키지 못한다", str((e.items, e.music)))
    (evil / "style.json").write_text(json.dumps({"kind": TS.KIND, "version": 9, "items": []}), encoding="utf-8")
    try:
        TS.load(evil).save(); ro = False
    except TS.ReadOnlyStyle:
        ro = True
    chk(ro and json.loads((evil / "style.json").read_text(encoding="utf-8"))["version"] == 9, "S 더 새 판은 고치지 않는다")
    chk([TS.clean_name(x) for x in ("a/b:c", " .. ", "con", "휴식 화면.")] == ["a b c", "", "", "휴식 화면"], "S 쓸 수 없는 이름")
    shutil.rmtree(root)

    # ── 발표 창 ──
    from viewer.app import MainWindow
    from test_fixtures import wait_main_open
    from viewer.widgets import pres_title as PT
    main = tmp / "본문.pdf"
    d = pymupdf.open()
    for i in range(5):
        d.new_page(width=800, height=500).insert_text((60, 100), "page %d" % (i + 1), fontsize=40)
    d.save(str(main)); d.close()
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.3)
    mw._prefs["presentation_title_dir"] = str(root)
    mw._prefs["presentation_title_pick"] = {}
    mw.open_pdf(main); wait_main_open(mw); pump(lambda: mw.main_view.current_file() is not None, 8); pump(timeout=0.4)
    mw._open_presentation(); pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pres.resize(1280, 720); pres.activateWindow(); pres.setFocus(); pump(timeout=0.2)
    pres._go(2); pump(timeout=0.1)

    # ── U(빈 때)·M ──
    opened = []
    _rm = PT.run_modal
    PT.run_modal = lambda dlg: opened.append(dlg)
    key(K.Key_1, M.ControlModifier)
    chk(len(opened) == 1 and isinstance(opened[0], PT.TitleManageDialog) and cover() is None, "U 항목이 없으면 관리 창")
    dlg = opened[0]; dlg.show(); pump(timeout=0.2)

    def press(name):
        b = dlg.findChild(QPushButton, name)
        chk(b.isEnabled(), "M 단추 켜짐 %s" % name)
        QTest.mouseClick(b, L); pump(timeout=0.1)
    ask = [""]
    QInputDialog.getText = staticmethod(lambda *a, **k: (ask[0], True))
    pickf = [[]]
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in pickf[0]], ""))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(pickf[0][0]), ""))
    ask[0] = "세미나"; press("title_new")
    chk((root / "세미나" / "style.json").is_file(), "M 새 스타일 폴더")
    pickf[0] = [P1, DOC, P2]; press("title_add")
    chk(dlg.ls.count() == 3 and (root / "세미나" / "안내.pdf").is_file(), "M 추가하면 사본이 들어간다", str(dlg.ls.count()))
    dlg.ls.setCurrentRow(2); press("title_up")
    chk(TS.load(root / "세미나").items == ["시작.png", "휴식.jpg", "안내.pdf"], "M 위로 — 바로 저장", str(TS.load(root / "세미나").items))
    import wave
    W = src / "음악.wav"
    with wave.open(str(W), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000)
    pickf[0] = [W]; press("title_music_pick")
    chk(TS.load(root / "세미나").music == "음악.wav", "M 음악")
    ask[0] = "복사본"; press("title_save_as")
    c = TS.load(root / "복사본")
    chk(c is not None and c.present() == ["시작.png", "휴식.jpg", "안내.pdf"] and c.music_path() is not None and dlg.st.name == "복사본", "M 다른 이름으로 저장")
    ask[0] = "휴식용"; press("title_rename")
    chk(TS.names(root) == ["세미나", "휴식용"] and mw._prefs["presentation_title_pick"]["style"] == "휴식용", "M 이름 변경", str(TS.names(root)))
    trashed = []
    import send2trash
    _s2t = send2trash.send2trash
    send2trash.send2trash = lambda p: (trashed.append(os.path.basename(str(p))), shutil.rmtree(p) if os.path.isdir(p) else os.remove(p))
    dlg.ls.setCurrentRow(1); press("title_remove")
    chk(trashed == ["휴식.jpg"] and TS.load(root / "휴식용").items == ["시작.png", "안내.pdf"] and P2.exists(), "M 빼면 사본만 휴지통으로", str(trashed))
    _qrm = PT.run_modal
    PT.run_modal = lambda box: box.buttons()[[b.text() for b in box.buttons()].index("삭제")].click()
    press("title_delete")
    PT.run_modal = _qrm
    chk(trashed[-1] == "휴식용" and TS.names(root) == ["세미나"] and dlg.st.name == "세미나", "M 스타일 삭제 — 남은 스타일로", str((trashed, TS.names(root))))
    send2trash.send2trash = _s2t
    moved = tmp / "다른 컴퓨터"
    shutil.copytree(root, moved)
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(moved))
    press("title_dir_change")
    chk(dlg.st is not None and dlg.st.folder == moved / "세미나" and dlg.ls.count() == 3 and "(없음)" not in dlg.ls.item(0).text(), "M 폴더째 옮겨도 그대로")
    dlg.close(); dlg.deleteLater(); PT.run_modal = _rm
    pres.activateWindow(); pres.setFocus(); pump(timeout=0.2)

    # ── T ──
    TS.create(moved, "둘째")
    s = TS.load(moved / "세미나")
    s.music = None; s.save()
    key(K.Key_1, M.ControlModifier)
    cv = cover()
    chk(isinstance(cv, PT.TitleCover) and cv.current() == "시작.png" and cv.geometry() == pres.rect(), "T Ctrl+1 이 첫 항목을 띄운다")
    pump(lambda: cv._img is not None, 5); pump(timeout=0.1)
    chk(near(center(), (200, 30, 30)), "T 사진이 보인다", center().name())
    key(K.Key_Right); pump(lambda: cv._img is not None, 5); pump(timeout=0.1)
    chk(cover() is cv and cv.current() == "휴식.jpg" and near(center(), (30, 30, 200)), "T → 다음 항목", center().name())
    key(K.Key_Right); pump(lambda: near(center(), (0, 153, 0)), 15)          # 261211-185: 다른 프로세스가 그린다
    chk(cv.current() == "안내.pdf" and cv.page() == 0 and near(center(), (0, 153, 0)), "T PDF 첫 쪽", center().name())
    key(K.Key_PageDown); pump(lambda: near(center(), (153, 153, 0)), 15)
    chk(cv.page() == 1 and near(center(), (153, 153, 0)), "T PDF 다음 쪽", center().name())
    key(K.Key_Down)
    chk(cv.current() == "시작.png", "T 마지막 뒤는 처음")
    key(K.Key_Left); pump(lambda: cv.page() == 1, 15)
    chk(cv.current() == "안내.pdf" and cv.page() == 1, "T 처음 앞은 마지막 항목 마지막 쪽", str((cv.current(), cv.page())))
    key(K.Key_Space)
    chk(cover() is None and pres._page == 2, "T 스페이스바로 닫힘 — 쪽 그대로", str(pres._page))
    key(K.Key_1, M.ControlModifier)
    chk(cover().current() == "시작.png", "T 넘겨도 고른 항목은 그대로")
    QTest.mouseClick(pres.windowHandle(), L, M.NoModifier, QPoint(900, 400)); pump(timeout=0.1)
    chk(cover() is None and pres._page == 2, "T 누름으로 닫힘 — 쪽 그대로", str(pres._page))
    pump(timeout=QApplication.doubleClickInterval() / 1000 + 0.1)
    key(K.Key_1, M.ControlModifier)
    (moved / "세미나" / "휴식.jpg").write_bytes(b"broken")
    key(K.Key_Right); pump(lambda: bool(cover()._note), 5)
    chk(cover() is not None and "휴식.jpg" in cover()._note, "T 깨진 파일은 안내 글")
    key(K.Key_A)

    # ── U ──
    btn = pres.findChild(QWidget, "pres_title")
    m = btn.menu(); m.aboutToShow.emit()
    acts = {a.text(): a for a in m.actions() if a.text()}
    chk(list(acts) == ["시작.png", "휴식.jpg", "안내.pdf", "남은 시간", "소리", "스타일", "다른 컴퓨터로", "타이틀 관리"], "U 메뉴 차례", str(list(acts)))
    chk(acts["시작.png"].isChecked() and not acts["안내.pdf"].isChecked(), "U 고른 항목 체크")
    acts["안내.pdf"].trigger(); pump(timeout=0.2)
    chk(cover() is not None and cover().current() == "안내.pdf", "U 고르면 바로 띄운다")
    key(K.Key_A)
    pres._show_topbar(); pump(timeout=0.1)
    QTest.mouseClick(btn, L, M.NoModifier, QPoint(12, btn.height() // 2)); pump(timeout=0.2)
    chk(cover() is not None and cover().current() == "안내.pdf", "U 띠 단추 = 고른 항목")
    key(K.Key_A)
    sub = m.findChild(QMenu, "pres_title_styles")
    sa = {a.text(): a for a in sub.actions()}
    chk(sorted(sa) == ["둘째", "세미나"] and sa["세미나"].isChecked(), "U 스타일 목록", str(sorted(sa)))
    sa["둘째"].trigger(); pump(timeout=0.1)
    chk(pres._covers.title.style().name == "둘째", "U 스타일 불러오기")
    pres._covers.title.pick("세미나", "시작.png")

    # ── V ──
    from viewer import video_io
    FF = video_io.find_ffmpeg()
    if not FF:
        print("SKIP - V: ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    else:
        V = moved / "세미나" / "짧은.mp4"
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x10a0a0:size=640x360:rate=30:duration=1",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(V)], capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
        s = TS.load(moved / "세미나"); s.items = ["짧은.mp4", "시작.png"]; s.music = "음악.wav"; s.save()
        pres._covers.title.pick("세미나", "짧은.mp4")
        key(K.Key_1, M.ControlModifier)
        cv = cover()
        pump(lambda: cv._player is not None and cv._player.position() > 600, 8)
        back = pump(lambda: cv._player.position() < 400, 5)
        chk(back and cv._player.playbackState() == cv._player.PlaybackState.PlayingState, "V 동영상은 끝나면 처음부터 되풀이")
        chk(cv._player.audioOutput() is None, "V 음악이 있으면 동영상 소리는 끔")
        mus = cv._music
        pump(lambda: mus.playbackState() == mus.PlaybackState.PlayingState, 3)
        time.sleep(0.2); pump(timeout=1.2)
        chk(mus.playbackState() == mus.PlaybackState.PlayingState, "V 음악은 1초가 지나도 되풀이")
        key(K.Key_Right); pump(timeout=0.2)
        chk(cv._player is None and cv._music is mus, "V 넘겨도 음악은 이어진다")
        key(K.Key_A); pump(timeout=0.3)
        chk(cover() is None and cv._music is None, "V 닫으면 음악을 놓는다")
        key(K.Key_1, M.ControlModifier)
        pres.close(); pump(timeout=0.3)
        chk(pres._covers.cover is None, "V 타이틀이 뜬 채 발표를 닫아도 정리")
except BaseException as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % (e,))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
    print("ALL PASS" if not fails else "FAILED %d" % len(fails))
    sys.stdout.flush()
    os._exit(1 if fails else 0)
