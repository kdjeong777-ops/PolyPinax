# -*- coding: utf-8 -*-
"""261211-108·-109: 사진 모드 슬라이드쇼(발표 창) — 동영상 아래 조절 바 · 왼쪽 패널에 앞뒤 사진·동영상 썸네일
(발표 SOT §6.4·§10, 동영상 보기 SOT §4.13 '슬라이드쇼 조절 바', 사진 보기 SOT §4.12).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
  A -109 왼쪽 끝으로 마우스(실제 이동) → 패널이 넘김 원천 차례의 파일들(쪽이 아니라), 지금 파일 고름, 보이는 칸 썸네일이 배경에서 옴
       · 칸을 누르면 그 파일로 · 클라우드 전용은 썸네일 일꾼에 cloud=True(열지 않음 — 내려받지 않음) · 넘기면 고른 칸이 따라감
  B -108 동영상 차례에서 마우스를 아래로(실제 이동) → 조절 바, 위로 가면 잠시 뒤 숨음, 바 위 누름은 넘기지 않음
  C 바 단추 — 재생·멈춤 · 소리 켬·끔(설정 기억) · 소리 크기 · 탐색바 누른 자리
  D 구간 A·B(단추·키 I·O) — 반복 없이 구간만 재생(B 에서 멈춤, 다시 ▶ 면 A 부터), 반복이면 A 로 되돌아감, 다른 동영상으로 넘기면 구간 지움, 사진 차례면 바 숨음
수정 전 코드로 실패한다(패널은 쪽 하나·조절 바 없음)."""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_video_bar_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "슬라이드쇼 조절 바 261216", echo=False)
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


from viewer import video_io
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_vbar_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur, size="640x360"):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30:duration=%g" % (size, dur),
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=%g" % dur,
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p

    from PIL import Image
    V = make("가 영상.mov", 6)
    V2 = make("나 짧은.mov", 2, "320x240")
    P = tmp / "다 사진.jpg"
    Image.new("RGB", (320, 240), (200, 120, 40)).save(P, "JPEG")
    chk(V.is_file() and V2.is_file() and P.is_file(), "표본 만듦")
    (tmp / "가 영상.srt").write_text("1\n00:00:00,000 --> 00:00:05,900\n자막 표본\n", encoding="utf-8")   # E: 옆 자막(261211-110)
    now = time.time()
    for i, f in enumerate((P, V2, V)):          # 목록은 최근 것 먼저 — 차례 가 영상 → 나 짧은 → 다 사진
        os.utime(f, (now - 300 + i * 60, now - 300 + i * 60))

    # 클라우드 전용 흉내 — V2 만(썸네일 일꾼이 원본을 열지 않는 길로 가는지)
    from viewer import photo_io
    from viewer.widgets import photo_strip
    _orig_cloud = photo_io.cloud_only
    _v2_size = os.stat(V2).st_size
    photo_io.cloud_only = lambda st: (getattr(st, "st_size", -1) == _v2_size) or _orig_cloud(st)
    thumb_calls = []
    _orig_load = photo_strip.load_thumb

    def _rec_load(path, box=photo_strip.THUMB_BOX, cloud=False):
        thumb_calls.append((str(Path(path)), bool(cloud)))
        return _orig_load(path, box, cloud=cloud)
    photo_strip.load_thumb = _rec_load

    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter"):
        pic.pop(k, None)
    pic["video_muted"] = True
    pic["video_volume"] = 0.8
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    lst = [str(Path(x)) for x in mw._photo_list()]
    chk(lst == [str(V), str(V2), str(P)], "표본 차례", str([Path(x).name for x in lst]))
    mw.activateWindow(); mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_F5)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = getattr(mw, "_present", None)
    chk(pres is not None, "F5 → 슬라이드쇼")
    pres.resize(1280, 720); pump(timeout=0.3)
    pp = pres.__dict__.get("_polyvid_present")
    pump(lambda: pp is not None and pp.playing(), 8)
    # 발표 창은 본창 위에 겹친 최상위 창 — 위젯 판 QTest.mouseMove 는 커서 아래 창(본창)으로 가므로 발표 창의 QWindow 로 직접 보낸다

    # ── A ──
    QTest.mouseMove(pres.windowHandle(), QPoint(2, 300)); pump(timeout=0.3)
    tp = pres._thumb_panel
    items = [tp.list.item(i) for i in range(tp.list.count())]
    got = [str(Path(str(it.data(Qt.ItemDataRole.UserRole)))) for it in items]
    chk(tp.isVisible() and got == lst, "A 왼쪽 패널 = 앞뒤 사진·동영상(넘김 원천 차례)", str(got))
    cur = tp.list.currentItem()
    chk(cur is not None and str(Path(str(cur.data(Qt.ItemDataRole.UserRole)))) == str(V), "A 지금 파일을 고름")
    local = [it for it in items if str(Path(str(it.data(Qt.ItemDataRole.UserRole)))) != str(V2)]   # V2 = 클라우드 흉내(캐시가 없으면 빈 칸)
    pump(lambda: all(not it.icon().isNull() for it in local), 15)
    chk(local and all(not it.icon().isNull() for it in local), "A 보이는 칸 썸네일이 배경에서 옴(내려받은 파일)")
    chk((str(V2), True) in thumb_calls and (str(V2), False) not in thumb_calls,
        "A 클라우드 전용은 썸네일 일꾼이 열지 않는 길(cloud=True — 내려받지 않음)", str(thumb_calls))
    chk(items and items[0].text().strip() == V.stem, "A 칸 글 = 이름(확장자 없이)", items[0].text() if items else "")
    if len(items) == 3:
        r = tp.list.visualItemRect(items[2])
        QTest.mouseClick(tp.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())
        pump(timeout=0.4)
        chk(str(pres._path) == str(P), "A 칸을 누르면 그 파일로", str(pres._path))
        QTest.keyClick(pres, Qt.Key.Key_Left); pump(timeout=0.4)
        cur = tp.list.currentItem()
        chk(cur is not None and str(Path(str(cur.data(Qt.ItemDataRole.UserRole)))) == str(V2),
            "A 넘기면 고른 칸이 따라감", str(pres._path))
        QTest.keyClick(pres, Qt.Key.Key_Left); pump(lambda: pp.path == str(V) and pp.playing(), 8)
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 300)); pump(timeout=0.3)

    # ── B ──
    chk(pp.path == str(V) and pp.playing(), "B 동영상 차례에서 재생 중")
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 715)); pump(timeout=0.2)
    bar = pres.findChild(QWidget, "presVideoBar")
    chk(bar is not None and bar.isVisible(), "B 아래로 마우스 → 조절 바")
    if bar is None:
        raise SystemExit
    chk(bar.geometry().bottom() <= pres.height() and bar.width() > pres.width() // 2, "B 바는 창 아래 넓게", str(bar.geometry()))
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 300)); pump(timeout=0.3)
    chk(bar.isVisible(), "B 위로 가도 곧바로 숨지 않음")
    pump(lambda: not bar.isVisible(), 3)
    chk(not bar.isVisible(), "B 잠시 뒤 숨음")
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 715)); pump(timeout=0.2)
    path0 = str(pres._path)
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(bar.width() - 4, bar.height() // 2))
    pump(timeout=0.3)
    chk(str(pres._path) == path0, "B 바 위 누름은 넘기지 않음", str(pres._path))

    # ── C ──
    bplay = bar.findChild(QWidget, "presVideoPlay")
    QTest.mouseClick(bplay, Qt.MouseButton.LeftButton); pump(lambda: not pp.playing(), 3)
    chk(not pp.playing(), "C 재생·멈춤 단추 → 멈춤")
    QTest.mouseClick(bplay, Qt.MouseButton.LeftButton); pump(lambda: pp.playing(), 3)
    chk(pp.playing(), "C 다시 누르면 재생")
    bmute = bar.findChild(QWidget, "presVideoMute")
    m0 = pp.audio.isMuted()
    QTest.mouseClick(bmute, Qt.MouseButton.LeftButton); pump(timeout=0.1)
    chk(pp.audio.isMuted() == (not m0) and bool(mw._photo_prefs().get("video_muted")) == (not m0),
        "C 소리 켬·끔 — 재생기·설정 기억", str((m0, pp.audio.isMuted(), mw._photo_prefs().get("video_muted"))))
    vol = bar.findChild(QWidget, "presVideoVolume")
    vol.setValue(30); pump(timeout=0.1)
    chk(abs(pp.audio.volume() - 0.3) < 0.02 and abs(float(mw._photo_prefs().get("video_volume")) - 0.3) < 0.02,
        "C 소리 크기 — 재생기·설정", str((pp.audio.volume(), mw._photo_prefs().get("video_volume"))))
    seek = bar.findChild(QWidget, "presVideoSeek")
    pump(lambda: seek.maximum() > 0, 3)
    QTest.mouseClick(seek, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(seek.width() // 2, seek.height() // 2))
    pump(timeout=0.4)
    chk(abs(pp.player.position() - seek.maximum() // 2) < 900, "C 탐색바 가운데를 누르면 그 자리로",
        "%d / %d" % (pp.player.position(), seek.maximum()))

    # ── E (261211-110 연결): 자막이 있으면 CC 단추 — 동영상 세션의 PresentPlayback 자막 API 가 있을 때만 ──
    bsubs = bar.findChild(QWidget, "presVideoSubs")
    if hasattr(pp, "has_subs"):
        bar._sync_ui(); pump(timeout=0.2)
        chk(bsubs is not None and bsubs.isVisible() and bsubs.isChecked(), "E 옆 자막이 있으면 CC 단추(켬)")
        pp.subs_choose(None); bar._subs_button()
        chk(not bsubs.isChecked() and mw._photo_prefs().get("video_subs") is False, "E 자막 끔 — 단추·기억")
        pp.subs_choose(("file", 0)); bar._subs_button()
        # 261211-130(동영상 보기 SOT §4.14): 본문 CC 와 같은 누름 — 왼쪽 클릭 켬·끔, 오른쪽 클릭 고르기 메뉴
        from PyQt6.QtGui import QContextMenuEvent
        from PyQt6.QtWidgets import QMenu
        menus = []
        real_mexec = QMenu.exec
        QMenu.exec = lambda self, *a, **k: (menus.append(1), None)[1]
        try:
            QTest.mouseClick(bsubs, Qt.MouseButton.LeftButton); pump(timeout=0.2)
            chk(pp.subs_choice() is None and not bsubs.isChecked() and not menus, "E 왼쪽 클릭 → 끔(메뉴 안 뜸)")
            QTest.mouseClick(bsubs, Qt.MouseButton.LeftButton); pump(timeout=0.2)
            chk(pp.subs_choice() == ("file", 0) and bsubs.isChecked() and not menus, "E 다시 왼쪽 클릭 → 마지막 고른 것으로 켬")
            c = bsubs.rect().center()
            QApplication.sendEvent(bsubs, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, c, bsubs.mapToGlobal(c))); pump(timeout=0.2)
            chk(menus == [1], "E 오른쪽 클릭 → 고르기 메뉴")
        finally:
            QMenu.exec = real_mexec
    else:
        chk(bsubs is not None and not bsubs.isVisible(), "E 자막 API 가 없으면 CC 단추 숨김")

    # ── D ──
    pp.player.setPosition(1000); pump(lambda: abs(pp.player.position() - 1000) < 200, 5)
    QTest.keyClick(pres, Qt.Key.Key_I); pump(timeout=0.1)          # 261211-121: A·B 단추는 구간 줄로 — 키 I·O 는 그대로
    pp.player.setPosition(2500); pump(lambda: abs(pp.player.position() - 2500) < 200, 5)
    QTest.keyClick(pres, Qt.Key.Key_O); pump(timeout=0.1)
    rng = bar.range() if hasattr(bar, "range") else None
    chk(rng is not None and "[" in bar.findChild(QWidget, "presVideoTime").text(), "D 키 I·O 로 구간", str(rng))
    seen = []
    pp.player.positionChanged.connect(seen.append)
    pp.player.setPosition(1000)
    if not pp.playing():
        pp.player.play()
    pump(lambda: not pp.playing(), 5)
    pump(timeout=0.3)
    a, b = rng if rng else (0, 0)
    fin = pp.player.position()
    chk(not pp.playing() and str(pres._path) == str(V) and b - 300 <= fin <= b + 400,
        "D 반복 없이 구간 끝에서 멈춤(넘어가지 않음)", "b=%s 멈춘 자리=%s seq=%s" % (b, fin, seen[:12]))
    QTest.mouseClick(bplay, Qt.MouseButton.LeftButton)
    pump(timeout=0.6)
    chk(pp.playing() and a - 100 <= pp.player.position() <= b, "D 구간 끝에서 멈춘 뒤 ▶ → A 부터 다시 재생(옛 위치 알림에 멈추지 않음)",
        str((pp.playing(), pp.player.position())))
    pump(lambda: not pp.playing(), 4)
    # F (261211-113 V2): 키 Space·K 도 단추와 같이 — 구간 끝에서 멈춘 뒤 누르면 A 부터(곧바로 다시 멈추지 않음)
    for key, nm in ((Qt.Key.Key_Space, "Space"), (Qt.Key.Key_K, "K")):
        pump(timeout=0.3)
        QTest.keyClick(pres, key)
        pump(timeout=0.6)
        chk(pp.playing() and a - 100 <= pp.player.position() <= b,
            "F 구간 끝에서 멈춘 뒤 %s → A 부터 다시 재생" % nm, str((pp.playing(), pp.player.position())))
        pump(lambda: not pp.playing(), 4)
    QTest.mouseClick(bar.findChild(QWidget, "presVideoLoop"), Qt.MouseButton.LeftButton)
    seen.clear()
    QTest.mouseClick(bplay, Qt.MouseButton.LeftButton)
    pump(timeout=3.5)
    back = any(seen[i] > b - 600 and seen[i + 1] < a + 400 for i in range(len(seen) - 1))
    run = [seen[i + 1] for i in range(len(seen) - 1) if 0 <= seen[i + 1] - seen[i] <= 1000]   # 이어 재생한 자리만(되감은 뒤 옛 위치 한 번은 뺌)
    chk(seen and back and not [x for x in run if x > b + 400], "D 반복이면 구간 끝에서 A 로 되돌아감",
        "a=%s b=%s n=%d max=%s" % (a, b, len(seen), max(seen or [0])))
    pp.player.positionChanged.disconnect(seen.append)
    QTest.keyClick(pres, Qt.Key.Key_Right); pump(lambda: pp.path == str(V2), 5); pump(timeout=0.3)
    chk(bar.range() is None, "D 다른 동영상으로 넘기면 구간 지움")
    QTest.keyClick(pres, Qt.Key.Key_Right); pump(timeout=0.5)
    chk(str(pres._path) == str(P) and not bar.isVisible(), "D 사진 차례면 바 숨음")
    chk(not bsubs.isVisible() or not bar.isVisible(), "E 사진 차례면 CC 도 보이지 않음")
    QTest.mouseMove(pres.windowHandle(), QPoint(640, 715)); pump(timeout=0.2)
    chk(not bar.isVisible(), "D 사진 차례에서 아래로 가도 바 없음")
    pres.close(); pump(timeout=0.5)
    # G (261211-113 V3): 슬라이드쇼를 열고 마우스를 움직이기 전 누른 I·O 도 구간이 된다
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(timeout=0.5)
    mw._open_presentation()                      # 두 번째는 F5 와 같은 길을 바로(첫 창이 닫힌 뒤 오프스크린 포커스가 본창에 돌아오지 않음)
    pump(lambda: getattr(mw, "_present", None) is not None and mw._present is not pres, 5)
    pres2 = mw._present
    pp2 = pres2.__dict__.get("_polyvid_present") if pres2 is not None else None
    pump(lambda: pp2 is not None and pp2.playing() and pp2.player.position() > 600, 8)
    QTest.keyClick(pres2, Qt.Key.Key_I); pump(timeout=0.8)
    QTest.keyClick(pres2, Qt.Key.Key_O); pump(timeout=0.1)
    vb2 = pres2.__dict__.get("_video_bar") if pres2 is not None else None
    chk(vb2 is not None and vb2.range() is not None, "G 마우스를 움직이기 전 I·O → 구간",
        str(vb2.range() if vb2 is not None else "바 없음"))
    if pres2 is not None:
        pres2.close(); pump(timeout=0.5)
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
for m_ in fails:
    print(" -", m_)
sys.stdout.flush(); os._exit(1 if fails else 0)
