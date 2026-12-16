# -*- coding: utf-8 -*-
"""261211-116: 사진 모드 슬라이드쇼(발표 창) 동영상 전체 화면 손보기 (발표 SOT §6.4·§4.1 '사진 두 장'·§4.1.3, 동영상 보기 SOT §4.13).

실제 MainWindow·F5 로(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
차례: V(6초) → P1 → P2 → V2(1.5초) → VC(클라우드 전용 흉내) → P3
  A 메뉴 — 동영상 칸에는 상하 2분할·중앙겹침·좌우 2쪽·맞쪽이 없고, 사진 칸에는 있다 · '동영상 끝나면 다음 파일' 항목 · 동영상에서 S 키는 2분할을 켜지 않음
  B 화면 채움 — 동영상 재생 면이 비율을 무시하고 칸을 꽉 채움(메뉴 항목을 실제로 눌러)
  C 보기 크롭 — 그 동영상의 크롭이 재생 면에도 걸리고, 다른 파일로 갔다 와도 그대로
  D 동영상 끝나면 다음 파일 — 메뉴로 켬(설정 기억) → V2 가 끝나면 VC(클라우드) 건너뛰고 P3, 이름 상자 'P3 6 / 6'
       · 마지막(P3) 뒤는 처음(V) — 첫 화면에서 멈춘 채 이름 상자 '… 1 / 6' 1초 → 재생
  E 사진 두 장 — 좌우 2쪽이면 P1·P2 나란히(그리기 칸은 지금 파일), 다음은 짝 뒤 V2, 맞쪽이면 묶음 첫 사진이 홀로
수정 전 코드로 실패한다."""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMenu, QWidget
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_video_fit_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "슬라이드쇼 동영상 맞춤 261216", echo=False)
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

tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_vfit_"))
try:
    NOWIN = 0x08000000 if os.name == "nt" else 0

    def make(name, dur, size="640x360"):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=%s:rate=30:duration=%g" % (size, dur),
                        "-c:v", "libx264", "-g", "15", "-pix_fmt", "yuv420p", str(p)],
                       capture_output=True, creationflags=NOWIN, timeout=120)
        return p

    from PIL import Image
    V = make("가 영상.mp4", 6)
    V2 = make("라 짧은.mp4", 1.5, "320x240")
    VC = make("마 구름.mp4", 1)
    P1, P2, P3 = tmp / "나 사진.jpg", tmp / "다 사진.jpg", tmp / "바 사진.jpg"
    for i, p in enumerate((P1, P2, P3)):
        Image.new("RGB", (400, 300), (60 * i, 120, 200)).save(p, "JPEG")
    order = [V, P1, P2, V2, VC, P3]
    now = time.time()
    for i, f in enumerate(order):                     # 목록은 최근 것 먼저
        os.utime(f, (now - i * 60, now - i * 60))
    _orig_is_cloud = video_io.is_cloud
    video_io.is_cloud = lambda p: str(Path(p)) == str(VC) or _orig_is_cloud(p)   # VC 만 받지 않은 동영상 흉내

    from viewer.app import MainWindow
    from PyQt6.QtTest import QTest
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "slide_video_next", "slide_interval_s"):
        pic.pop(k, None)
    pic["video_muted"] = True
    mw._prefs["presentation_dual"] = False
    mw._prefs["presentation_facing"] = False
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    lst = [str(Path(x)) for x in mw._photo_list()]
    chk(lst == [str(x) for x in order], "표본 차례", str([Path(x).name for x in lst]))
    mw.activateWindow(); mv.view.setFocus()
    QTest.keyClick(mv.view, Qt.Key.Key_F5)
    pump(lambda: getattr(mw, "_present", None) is not None, 5)
    pres = mw._present
    pres.resize(1280, 720); pump(timeout=0.3)
    pp = pres.__dict__.get("_polyvid_present")
    pump(lambda: pp is not None and pp.playing(), 8)

    def menu_items():
        m = QMenu(pres)
        pres._add_view_items(m)
        texts = [a.text() for a in m.actions() if a.text()]
        names = [w.objectName() for w in m.findChildren(QWidget) if w.objectName()]
        objs = {a.objectName(): a for a in m.actions() if a.objectName()}
        return m, texts, names, objs

    # ── A ──
    m, texts, names, objs = menu_items()
    pdf_only = ("상하 2분할 보기", "좌우 2쪽 보기", "맞쪽")
    chk(not [t for t in pdf_only if t in texts] and "pres_overlap_spin" not in names,
        "A 동영상 칸 메뉴에 2분할·중앙겹침·좌우 2쪽·맞쪽 없음", str(texts))
    chk("화면 채움 (비율 변경)" in texts and "pres_video_next" in objs, "A 화면 채움·'동영상 끝나면 다음 파일' 항목", str(texts))
    m.deleteLater()
    QTest.keyClick(pres, Qt.Key.Key_S); pump(timeout=0.1)
    chk(not pres._split_mode, "A 동영상에서 S 키는 2분할을 켜지 않음")

    # ── B 화면 채움 ──
    pump(lambda: pp.item.nativeSize().width() > 0, 5)
    lab = pres._label
    m, texts, names, objs = menu_items()
    next(a for a in m.actions() if a.text() == "화면 채움 (비율 변경)").trigger()
    m.deleteLater(); pump(timeout=0.3)
    r = pp.item.boundingRect()
    chk(pp.item.aspectRatioMode() == Qt.AspectRatioMode.IgnoreAspectRatio and abs(r.width() - lab.width()) < 2
        and abs(r.height() - lab.height()) < 2, "B 화면 채움 — 재생 면이 비율 무시하고 칸 가득",
        "%s %s / %dx%d" % (pp.item.aspectRatioMode(), r, lab.width(), lab.height()))
    pres.set_fill_screen(False); pump(timeout=0.2)

    # ── C 보기 크롭 ──
    st = mw._meta_store_for(str(V))                         # 사진 모드에는 창 PDF 폴더가 없다 — 그 파일의 사이드카
    st.set_global_crop(str(V), 25.0, 25.0, 25.0, 25.0)    # 위·아래·왼쪽·오른쪽 % — 가운데 절반×절반만
    st.save()
    chk(tuple(mw._crop_for(str(V), 0)) == (25.0, 25.0, 25.0, 25.0), "C 발표 크롭 조회가 그 파일 사이드카를 읽음(종전 늘 0)",
        str(mw._crop_for(str(V), 0)))
    pres.refresh(); pump(timeout=0.3)

    def cropped():
        it = pp.item
        g = it.mapRectToScene(it.boundingRect())
        return g.width() > lab.width() * 1.5 and g.left() < -lab.width() * 0.2
    chk(cropped(), "C 보기 크롭이 재생 면에도 걸림(가운데 절반이 칸을 채움)",
        str(pp.item.mapRectToScene(pp.item.boundingRect())))
    QTest.keyClick(pres, Qt.Key.Key_Right); pump(lambda: str(pres._path) == str(P1), 5)
    QTest.keyClick(pres, Qt.Key.Key_Left); pump(lambda: pp.path == str(V), 5); pump(timeout=0.3)
    chk(pp.path == str(V) and cropped(), "C 다른 파일로 갔다 와도 크롭 그대로")
    st.reset_crop(str(V)); st.save(); pres.refresh(); pump(timeout=0.2)

    # ── D 동영상 끝나면 다음 파일 ──
    m, texts, names, objs = menu_items()
    objs["pres_video_next"].trigger()
    m.deleteLater(); pump(timeout=0.1)
    chk(pres._video_next and mw._photo_prefs().get("slide_video_next") is True, "D 메뉴로 켬 — 설정 기억")
    pres._switch_file(str(V2), to_end=False)
    pump(lambda: pp.path == str(V2) and pp.playing(), 5)
    pump(lambda: str(pres._path) != str(V2), 8)
    box = pres.findChild(QWidget, "presNameBox")
    chk(str(pres._path) == str(P3), "D V2 가 끝나면 받지 않은 동영상은 건너뛰고 다음 파일(P3)", str(pres._path))
    chk(box is not None and box.isVisible() and box.text() == "%s  6 / 6" % P3.stem, "D 가운데 이름 상자(확장자 없이·순서)",
        box.text() if box is not None else "상자 없음")
    pump(lambda: box is not None and not box.isVisible(), 3)
    chk(box is not None and not box.isVisible(), "D 이름 상자는 잠시 뒤 사라짐")
    # 마지막(P3) 뒤는 처음(V) — 동영상 첫 화면에서 멈춘 채 상자 → 재생
    from viewer.widgets import pres_video_next
    chk(pres_video_next.next_path(pres) == str(V), "D 마지막 뒤는 처음", str(pres_video_next.next_path(pres)))
    pres_video_next.step(pres); pump(timeout=0.3)
    chk(pp.path == str(V) and not pp.playing() and box.isVisible() and box.text() == "%s  1 / 6" % V.stem,
        "D 다음 동영상은 첫 화면에서 멈춘 채 이름 상자", str((pp.path, pp.playing(), box.text())))
    pump(lambda: pp.playing(), 3)
    chk(pp.playing(), "D 상자 뒤 재생")
    pres.set_video_next(False)
    pp.toggle(); pump(timeout=0.2)

    # ── E 사진 두 장 ──
    QTest.keyClick(pres, Qt.Key.Key_Right); pump(lambda: str(pres._path) == str(P1), 5)
    pres.set_dual(True); pump(timeout=0.3)
    chk(pres._photo_pair() == (str(P1), str(P2)) and list(pres._dual_rects) == [0], "E 좌우 2쪽 — P1·P2 나란히(그리기 칸은 지금 파일)",
        str((pres._photo_pair(), list(pres._dual_rects))))
    held = pres.__dict__.get("_pair_doc")
    chk(held is not None and held[0] == str(P2), "E 짝의 다른 사진은 따로 연 한 장")
    pm = pres._label.pixmap()
    chk(pm is not None and pm.width() > pm.height() * 1.6, "E 화면이 두 장 폭", str(pm.size() if pm is not None else None))
    QTest.keyClick(pres, Qt.Key.Key_Right); pump(lambda: str(pres._path) != str(P1), 5)
    chk(str(pres._path) == str(V2), "E 다음은 짝 뒤 첫 파일(V2)", str(pres._path))
    QTest.keyClick(pres, Qt.Key.Key_Left); pump(lambda: str(pres._path) != str(V2), 5)
    chk(str(pres._path) == str(P1), "E 이전은 앞 짝의 첫 사진(P1)", str(pres._path))
    pres.set_facing(True); pump(timeout=0.2)
    chk(pres._photo_pair() == (None, str(P1)), "E 맞쪽이면 묶음 첫 사진이 홀로 오른쪽", str(pres._photo_pair()))
    pres.set_facing(False); pres.set_dual(False)
    pres.close(); pump(timeout=0.5)
    mw._set_photo_mode(False)
    mw.close()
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
