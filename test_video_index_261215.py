# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P4 — 사진 정보 색인·자동 해시태그·검색에 동영상 (동영상 보기 SOT §4.6, 261211-103).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3). 표본은 검사가 만든다(동영상은 ffmpeg.exe
— 없으면 명시적 SKIP, 촬영일·장비·위치는 아이폰과 같은 QuickTime 태그). 실제 사용자 사진·동영상 이름을 쓰지 않는다.
A. `index_info` — 색인·자동 태그가 받는 꼴(촬영일·장비·위치·길이)
B. 사진 모드로 폴더를 열면 배경 색인 훑기가 동영상 행도 넣는다 — 촬영일·장비
C. 머리 자동 태그(날짜·지역·장비)가 동영상에도, 스크린샷 판정은 하지 않는다
D. 사진 모드 검색(`_photo_search`)에서 태그·촬영일·이름으로 동영상이 찾아진다
E. 종류(OCR)·인물 판정 목록에는 동영상이 들지 않는다
F. 동영상을 끄면 다음 훑기가 동영상 행을 지우고, 검색 결과에도 없다
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_index_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "동영상 색인", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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
vi = video_io.VideoInfo(duration_s=3.5, width=1080, height=1920, created="2026-12-01 10:20:30", make="Apple", model="iPhone 15",
                        lat=37.5665, lon=126.978)
d = video_io.index_info(vi, r"C:\x\IMG_0001.MOV")
chk(d["taken"] == "2026-12-01 10:20:30" and d["camera"] == "Apple iPhone 15" and d["exif"] == {"Make": "Apple", "Model": "iPhone 15"}
    and d["gps"] == (37.5665, 126.978) and d["duration"] == 3.5 and d["format"] == "MOV" and d["video"] is True,
    "A index_info — 사진 머리와 같은 열쇠", str(d))
from viewer import photo_tags
chk(photo_tags.date_tag(d) == "2026-12-01" and photo_tags.device_tag(d) == "iPhone15", "A 날짜·장비 태그 규칙 그대로",
    "%s %s" % (photo_tags.date_tag(d), photo_tags.device_tag(d)))

FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다) — B 이하")
    print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
    sys.stdout.flush(); os._exit(1 if fails else 0)

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_index_"))
try:
    from PIL import Image
    Image.new("RGB", (320, 240), (60, 160, 90)).save(tmp / "풍경.jpg")
    NOWIN = 0x08000000 if os.name == "nt" else 0
    V = tmp / "여행 영상.mov"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=1.5",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "use_metadata_tags",
                    "-metadata", "com.apple.quicktime.make=Apple", "-metadata", "com.apple.quicktime.model=iPhone 15",
                    "-metadata", "com.apple.quicktime.creationdate=2026-12-01T10:20:30+0900",
                    "-metadata", "com.apple.quicktime.location.ISO6709=+37.5665+126.9780+038.000/", str(V)],
                   capture_output=True, creationflags=NOWIN, timeout=120)
    chk(V.is_file(), "표본 만듦")

    from viewer.app import MainWindow
    from viewer import photo_index
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    mw._prefs["photo_people"] = False
    mw._prefs["photo_kind_ocr"] = False          # 종류 OCR 은 이 검사와 무관(E 는 판정 목록으로 잰다)
    mw._prefs["photo_auto_tag"] = True
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    pic.pop("video_on", None)                    # 기본 켬
    mw._photo_apply_view_kind()
    idx_done = []
    real_done = mw._photo_index_done
    mw._photo_index_done = lambda f, x, y, n: (idx_done.append(n), real_done(f, x, y, n))
    mw._set_photo_mode(True)
    mw.open_folder(tmp)
    chk(pump(lambda: bool(idx_done), timeout=60), "B 색인 훑기 끝")
    pump(timeout=0.8)
    con = photo_index.connect()
    row = con.execute("SELECT name, taken, camera, width, height, tags FROM photos WHERE key=?", (os.path.normcase(str(V)),)).fetchone()
    chk(row is not None and row[1] == "2026-12-01" and row[2] == "Apple iPhone 15" and row[3] == 320,
        "B 동영상 행 — 촬영일·장비·크기", str(row))
    root = photo_index.norm_folder(tmp)
    # E
    kinds = [p for _k, p in photo_index.kind_todo(con, root, 999)]
    people = [p for _k, p in photo_index.people_todo(con, root, 999)]
    con.close()
    chk(any(p.endswith("풍경.jpg") for p in kinds) and not any(p.endswith(".mov") for p in kinds + people),
        "E 종류·인물 판정 목록에 동영상 없음(사진은 있음)", str(kinds + people))
    # C
    tags = mw.bookmark_tree._tags
    auto = tags.get_auto(str(V))
    chk("2026-12-01" in auto and "iPhone15" in auto and "중구" in auto, "C 자동 태그 날짜·지역·장비", str(auto))
    chk(photo_tags.SCREENSHOT not in auto, "C 스크린샷 판정 없음")
    chk(row is not None and "#iPhone15" in (row[5] or ""), "C 색인 행 태그 글에도", str(row))

    # D
    def found(q):
        mw._photo_search_paths = None
        mw._photo_search(q)
        pump(timeout=0.3)
        return [Path(p).name for p in (mw.__dict__.get("_photo_search_paths") or [])]

    chk(found("#iPhone15") == ["여행 영상.mov"], "D 장비 태그로 동영상", str(found("#iPhone15")))
    chk(found("#중구") == ["여행 영상.mov"], "D 지역 태그로 동영상", str(found("#중구")))
    chk(found("여행") == ["여행 영상.mov"], "D 이름으로 동영상", str(found("여행")))
    chk("여행 영상.mov" in found("2026-12-01"), "D 촬영일로 동영상", str(found("2026-12-01")))
    # F — 동영상 끄기
    mw._photo_search("")
    pic["video_on"] = False
    mw._photo_apply_view_kind()
    pump(timeout=0.5)
    idx_done.clear()
    mw._photo_index_start()
    chk(pump(lambda: bool(idx_done), timeout=60), "F 다시 훑기 끝")
    con = photo_index.connect()
    left = con.execute("SELECT COUNT(*) FROM photos WHERE key=?", (os.path.normcase(str(V)),)).fetchone()[0]
    con.close()
    chk(left == 0, "F 동영상을 끄면 동영상 행을 지운다", str(left))
    chk(found("#iPhone15") == [], "F 검색 결과에도 없음", str(found("#iPhone15")))
    pic.pop("video_on", None)
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
