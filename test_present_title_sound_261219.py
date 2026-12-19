# -*- coding: utf-8 -*-
"""261211-199·-201: 타이틀 소리 크기(스타일마다)·항목마다 음악(발표 SOT §6.11). 실제 MainWindow·실제 재생기(오프스크린).

  F 저장 형식 — 없으면 종전대로, 이상한 값·폴더 밖 이름, 다른 이름으로 저장·zip 이 쓰는 음악을 모두 담음, zip 에 없는 항목 음악은 '없음'
  V 크기 — 정한 적 없으면 동영상 소리 크기, 메뉴 막대가 떠 있는 타이틀에 바로, 끄는 동안 저장 안 함, 음소거, 항목을 바꿔도·PPT 에 덮였다 이어져도 그대로
  P 항목 음악 — 같은 음악은 같은 재생기·자리로 이어지고, 다르면 새로, 없음이면 동영상 자기 소리, 없는 파일은 소리 없이
  M 관리 창 — 줄의 이름표를 실제로 눌러 고름, 여러 줄 한 번에, 음악 고르기, 쓰지 않게 된 사본만 휴지통으로, 여러 줄 빼기
수정 전 코드로 실패한다."""
import json, os, sys, time, shutil, subprocess, tempfile, wave
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QPoint, QStandardPaths, QCoreApplication, Qt
from PyQt6.QtWidgets import QApplication, QCheckBox, QFileDialog, QMenu, QPushButton, QSlider
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_title_sound_%d" % os.getpid())
import test_fixtures as TF
import modal_guard
modal_guard.install(label=lambda: "타이틀 소리 261219", echo=False, watch_ms=60000)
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



from PyQt6.QtTest import QTest
tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_title_sound_"))
mw = None
K, L, M = Qt.Key, Qt.MouseButton.LeftButton, Qt.KeyboardModifier
try:
    import pymupdf
    from PIL import Image
    from viewer import title_styles as TS, title_zip as TZ, video_cover as VC, video_io
    root, src = tmp / "T", tmp / "src"
    src.mkdir()
    for n in ("a", "b", "c"):
        with wave.open(str(src / (n + ".wav")), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000 * 20)
    for n in ("1.png", "2.png", "4.png"):
        Image.new("RGB", (320, 180), (80, 80, 80)).save(src / n)
    d = pymupdf.open()
    for i in range(3):
        d.new_page()
    d.save(str(src / "3.pdf")); d.close()
    FF = video_io.find_ffmpeg()
    if FF:
        subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=20", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                        "-t", "20", "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src / "5.mp4")],
                       capture_output=True, stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0, timeout=60)

    # ── F ──
    st = TS.create(root, "휴식")
    vids = ["5.mp4"] if FF else []
    TS.import_files(st.folder, [src / n for n in ["1.png", "2.png", "3.pdf", "4.png", "a.wav", "b.wav", "c.wav"] + vids])
    st.items = ["1.png", "2.png", "3.pdf", "4.png"] + vids; st.music = "a.wav"; st.save()
    raw = json.loads((st.folder / "style.json").read_text(encoding="utf-8"))
    chk("volume" not in raw and raw["items"][0] == {"file": "1.png"} and st.level() is None and st.music_of("1.png") is None
        and st.music_path("1.png") == st.path("a.wav"), "F 정하지 않으면 종전 형식·스타일 음악")
    st.set_music_of("2.png", "b.wav"); st.set_music_of("4.png", "c.wav"); st.save()
    g = TS.load(st.folder)
    chk([g.music_of(n) for n in g.items[:4]] == [None, "b.wav", None, "c.wav"] and g.musics() == ["a.wav", "b.wav", "c.wav"], "F 저장하고 다시 읽음")
    bad = TS.Style(tmp, {"items": [{"file": "x.png", "music": {"file": "..\\..\\z.mp3"}}, {"file": "y.png", "music": {"file": "q.exe"}}, {"file": "z.png", "music": 3}],
                         "volume": {"level": "x", "mute": 1}})
    chk([bad.music_of(n) for n in bad.items] == ["z.mp3", None, None] and bad.level() is None and not bad.muted()
        and TS.Style(tmp, {"volume": {"level": 900}}).level() == 100, "F 이상한 값은 기본으로, 폴더 밖은 이름만")
    cp = TS.copy_style(g, "사본")
    chk(cp.musics() == ["a.wav", "b.wav", "c.wav"], "F 다른 이름으로 저장 — 항목 음악까지")
    g2 = TS.load(cp.folder); g2.set_music_of("1.png", "없는.mp3"); g2.set_volume(35, True); g2.save()
    z = tmp / "t.zip"
    TZ.export_zip(g2, TZ.plan(g2), z)
    back = TZ.import_zip(z, tmp / "받음", "받음")
    chk(back is not None and back.musics() == ["a.wav", "b.wav", "c.wav"] and back.music_of("1.png") == "" and (back.level(), back.muted()) == (35, True),
        "F zip — 쓰는 음악 모두·크기, 들어 있지 않은 것은 음악 없음")
    shutil.rmtree(cp.folder)

    # ── 준비 ──
    full = [False]
    VC.foreign_full = lambda h: full[0]
    from viewer.app import MainWindow
    from viewer.widgets import pres_title as PT
    from PyQt6.QtMultimedia import QMediaPlayer
    mw = MainWindow(); mw._skip_save_on_close = True
    mw._prefs["presentation_title_dir"] = str(root); mw._prefs["presentation_title_pick"] = {"style": "휴식", "item": "1.png"}
    mw._prefs["open_edit_mode"] = False
    mw._photo_prefs()["video_volume"] = 0.6
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    mw.open_pdf(src / "3.pdf"); TF.wait_main_open(mw); pump(timeout=0.3)
    mw.act_present.trigger(); pump(lambda: mw.__dict__.get("_present") is not None, 5); pump(timeout=0.3)
    pres = mw._present
    ctl = pres._covers.title
    cover = lambda: pres._covers.cover
    on = lambda p: p is not None and p.playbackState() == QMediaPlayer.PlaybackState.PlayingState
    src_of = lambda p: os.path.basename(p.source().toLocalFile())
    vol = lambda a: round(a.volume(), 2)

    def sound_menu():
        m = QMenu(); ctl.fill_menu(m)
        s = m.findChild(QMenu, "pres_title_sound")
        s._keep = m
        return s

    # ── V·P ──
    ctl.show_title(); c = cover()
    pump(lambda: on(c._music) and c._music.position() > 300, 8)
    chk(src_of(c._music) == "a.wav" and vol(c._mout) == 0.6, "V 정한 적 없으면 동영상 소리 크기", str(vol(c._mout)))
    s = sound_menu(); s.aboutToShow.emit()
    bar = s.findChild(QSlider, "title_vol")
    chk(bar is not None and bar.value() == 60, "V 메뉴 막대에 지금 크기")
    saves = []
    _sv = TS.Style.save
    TS.Style.save = lambda self: (saves.append(1), _sv(self))[1]
    bar.setSliderDown(True); bar.setValue(30); bar.setValue(20)
    chk(vol(c._mout) == 0.2 and not saves, "V 끄는 동안 바로 들리고 저장은 하지 않는다", str((vol(c._mout), len(saves))))
    bar.setSliderDown(False); pump(timeout=0.1)
    chk(len(saves) == 1 and TS.load(st.folder).level() == 20, "V 놓으면 한 번 저장", str(len(saves)))
    TS.Style.save = _sv
    mt = next(a for a in s.actions() if a.objectName() == "title_mute")
    mt.trigger()
    chk(vol(c._mout) == 0.0 and TS.load(st.folder).muted() and TS.load(st.folder).level() == 20, "V 음소거")
    bar.setValue(40)
    chk(vol(c._mout) == 0.4 and not mt.isChecked() and not TS.load(st.folder).muted(), "V 크기를 바꾸면 음소거가 풀린다")
    chk(mw._photo_prefs()["video_volume"] == 0.6, "V 동영상 소리 크기는 그대로")

    pa = c._music
    c.nav(1); pump(lambda: on(c._music) and c._music.position() > 100, 8)
    chk(c.current() == "2.png" and src_of(c._music) == "b.wav" and c._music is not pa and vol(c._mout) == 0.4, "P 다른 음악 — 앞 것을 놓고 새로, 크기 그대로")
    c.nav(1); pump(lambda: on(c._music) and c._music.position() > 500 and not c._wait and len(c._pages) == 3, 15)
    pa, at = c._music, c._music.position()
    c.nav(1); pump(timeout=0.3)
    chk(c.current() == "3.pdf" and c._music is pa and src_of(pa) == "a.wav" and on(pa) and pa.position() >= at, "P PDF 쪽을 넘겨도 끊기지 않는다")
    full[0] = True
    chk(pump(lambda: not on(c._music), 3), "V 다른 전체 화면에 덮이면 멈춤")
    at = c._music.position(); full[0] = False
    chk(pump(lambda: on(c._music), 3) and c._music is pa and vol(c._mout) == 0.4 and c._music.position() >= at - 50, "V 이어져도 크기·자리 그대로")
    t = TS.load(st.folder); t.set_music_of("1.png", "b.wav"); t.save(); c.close_cover(); pump(timeout=0.2)
    ctl.show_title("1.png"); c = cover(); pump(lambda: on(c._music) and c._music.position() > 500, 8)
    pa, at = c._music, c._music.position(); c.nav(1); pump(timeout=0.2)
    chk(c.current() == "2.png" and c._music is pa and c._music.position() >= at, "P 두 항목이 같은 음악이면 이어진다")
    c.close_cover(); pump(timeout=0.2)
    t = TS.load(st.folder); t.set_music_of("1.png", "없는.mp3"); t.set_music_of("2.png", "")
    if FF:
        t.set_music_of("5.mp4", "")
    t.save()
    ctl.show_title("1.png"); c = cover(); pump(timeout=0.3)
    chk(c._music is None and not c._note, "P 없는 음악 파일 — 소리 없이")
    c.nav(1); pump(timeout=0.2)
    chk(c.current() == "2.png" and c._music is None, "P 음악 없음")
    c.close_cover(); pump(timeout=0.2)
    if FF:
        ctl.show_title("5.mp4"); c = cover(); pump(lambda: on(c._player), 12)
        chk(c._music is None and c._player.audioOutput() is not None and vol(c._audio) == 0.4, "P 음악 없음인 동영상은 자기 소리, 같은 크기")
        c.nav(1); pump(timeout=0.2); c.close_cover(); pump(timeout=0.2)
        t = TS.load(st.folder); t.set_music_of("5.mp4", None); t.save()
        ctl.show_title("5.mp4"); c = cover(); pump(lambda: on(c._player) and on(c._music), 12)
        chk(src_of(c._music) == "a.wav" and c._player.audioOutput() is None, "P 음악이 있으면 동영상 소리는 없다")
        c.close_cover(); pump(timeout=0.2)
    else:
        print("SKIP - ffmpeg 없음(동영상)")

    # ── M ──
    t = TS.load(st.folder); t.set_music_of("1.png", None); t.set_music_of("2.png", "b.wav"); t.save()
    dlg = PT.TitleManageDialog(ctl, mw); dlg.resize(760, 640); dlg.show(); pump(timeout=0.3)
    if os.environ.get("SHOT"):
        dlg.grab().save(os.environ["SHOT"] + "_dlg.png"); s.popup(QPoint(0, 0)); pump(timeout=0.2); s.grab().save(os.environ["SHOT"] + "_menu.png"); s.close()
    trashed = []
    import send2trash
    send2trash.send2trash = lambda p: (os.remove(p), trashed.append(Path(p).name))      # 실제 길(쓰는 중이면 풀릴 때까지)에서 마지막만 바꿈
    ls = dlg.ls
    from viewer.widgets.pres_title_sound import music_text
    chk([music_text(dlg.st, n) for n in dlg.st.items[:4]] == ["스타일 음악", "b.wav", "스타일 음악", "c.wav"], "M 줄에 지금 음악")

    def tag(r, mod=M.NoModifier):
        pos = ls.tag_rect(ls.visualRect(ls.model().index(r, 0))).center()
        QTest.mouseClick(ls.viewport(), L, mod, pos); pump(timeout=0.15)
        m = app.activePopupWidget()
        return m if isinstance(m, QMenu) else None

    def choose(m, obj, text=None):
        a = next(a for a in m.actions() if a.objectName() == obj and (text is None or a.text() == text))
        m.setActiveAction(a); QTest.keyClick(m, K.Key_Return); pump(timeout=0.2)
    m = tag(0)
    chk(m is not None and [a.text() for a in m.actions() if a.text()] == ["스타일 음악 (a.wav)", "a.wav", "b.wav", "c.wav", "음악 없음", "다른 음악 고르기"]
        and m.actions()[0].isChecked(), "M 이름표를 누르면 고르기", str(m and [a.text() for a in m.actions()]))
    choose(m, "title_item_music_file", "c.wav")
    chk(TS.load(st.folder).music_of("1.png") == "c.wav" and not trashed and TS.load(st.folder).path("c (2).wav").exists() is False, "M 담긴 음악을 다시 고름 — 복사하지 않는다")
    ls.setCurrentRow(0)
    for r in (1, 3):
        QTest.mouseClick(ls.viewport(), L, M.ControlModifier, ls.visualRect(ls.model().index(r, 0)).topLeft() + QPoint(15, 8))
    chk(ls.rows() == [0, 1, 3], "M 여러 줄 고르기", str(ls.rows()))
    chk(not dlg.b_up.isEnabled() and not dlg.b_pages.isEnabled() and dlg.b_imus.isEnabled(), "M 여럿이면 위로·쪽 고르기는 끔")
    m = tag(1)
    chk(ls.rows() == [0, 1, 3] and not any(a.isChecked() for a in m.actions()), "M 고른 줄의 이름표 — 고른 것 그대로")
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(src / "c.wav"), ""))
    choose(m, "title_item_music_none")
    g = TS.load(st.folder)
    chk([g.music_of(n) for n in ("1.png", "2.png", "4.png")] == ["", "", ""] and sorted(trashed) == ["b.wav", "c.wav"] and g.path("a.wav").is_file(),
        "M 한 번에 음악 없음 — 쓰지 않게 된 사본만 휴지통", str((trashed, [g.music_of(n) for n in g.items])))
    m = tag(2); choose(m, "title_item_music_pick")
    chk(TS.load(st.folder).music_of("3.pdf") == "c.wav" and g.path("c.wav").is_file() and TS.load(st.folder).music_of("1.png") == "", "M 다른 음악 고르기 — 그 줄에만")
    del trashed[:]
    dlg.findChild(QPushButton, "title_music_remove").click(); pump(timeout=0.1)
    chk(trashed == ["a.wav"] and TS.load(st.folder).music_of("3.pdf") == "c.wav" and g.path("c.wav").is_file(), "M 스타일 음악을 빼도 항목 음악은 남는다", str(trashed))
    chk(ls.state() == ls.State.NoState and ls.item(0).text() == "1.png", "M 이름표를 눌러도 이름 고치기가 아니다")
    rb = dlg.findChild(QSlider, "title_row_vol")
    chk(rb.value() == 40, "M 소리 크기 줄"); rb.setValue(55); dlg.findChild(QCheckBox, "title_row_mute").click()
    chk((TS.load(st.folder).level(), TS.load(st.folder).muted()) == (55, True), "M 소리 크기 줄 — 바로 저장")
    del trashed[:]
    ls.setCurrentRow(1); QTest.mouseClick(ls.viewport(), L, M.ControlModifier, ls.visualRect(ls.model().index(2, 0)).topLeft() + QPoint(15, 8))
    dlg.findChild(QPushButton, "title_remove").click(); pump(timeout=0.2)
    chk(TS.load(st.folder).items == ["1.png", "4.png"] + vids and sorted(trashed) == ["2.png", "3.pdf", "c.wav"], "M 여러 줄 빼기 — 그 항목만 쓰던 음악도", str(trashed))
    dlg.close()
except Exception:
    import traceback
    traceback.print_exc(); fails.append("예외")
finally:
    try:
        if mw is not None:
            if mw.__dict__.get("_present") is not None:
                mw._present.close()
            mw.close(); pump(timeout=0.2)
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
