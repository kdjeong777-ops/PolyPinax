# -*- coding: utf-8 -*-
"""동영상 보기(PolyVid) P0 바탕 — `viewer/video_io.py` (동영상 보기 SOT §4.1·§4.3·§4.6·§4.8, 261211-103).

A. §4.1 확장자 표 하나 — 하이퍼링크 겹(media_overlay.VIDEO_EXT)도 같은 표, 아이폰 .mov·.mp4 포함
B. §4.6 parse_probe — 아이폰 태그(위치 ISO 6709·장비·현지 촬영 시각·라이브 포토 열쇠)·회전(세로)·HDR·10비트·길이를 출력 글자로
C. §4.3·§4.6 실제 길 — 검사가 ffmpeg.exe 로 만든 표본(H.264·HEVC hvc1·HEVC 10비트 HLG·세로 회전)으로 probe·poster
   (ffmpeg.exe 가 없으면 C 만 명시적 SKIP)
D. §4.3 클라우드 전용이면 ffmpeg 를 부르지 않고 VideoCloudOnly(내려받기를 일으키지 않는다) — allow_download 면 부른다
E. §4.8 라이브 포토 짝 — 같은 줄기 이름, 대소문자 무시, 사진 쪽 HEIC 우선, 다른 줄기·다른 종류는 짝 아님
F. SOT §10 R2 ffmpeg.exe 없는 빌드 — VideoToolMissing(오류 창이 아니라 부르는 쪽이 물러설 수 있게)
"""
import os, sys, tempfile, shutil, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3 — 실제 설정 폴더를 쓰지 않는다
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


from viewer import video_io as vio
from viewer.widgets import media_overlay

# ── A ──
chk(media_overlay.VIDEO_EXT is vio.VIDEO_EXTS, "A 하이퍼링크 겹의 동영상 표 = video_io.VIDEO_EXTS(표 하나)")
chk({".mov", ".mp4", ".m4v", ".3gp"} <= vio.VIDEO_EXTS, "A 아이폰·휴대폰 확장자 포함")
chk(vio.is_video("C:/x/IMG_0001.MOV") and not vio.is_video("C:/x/IMG_0001.HEIC"), "A is_video 대소문자 무시·사진은 아님")
chk(media_overlay.media_kind("a.MOV") == "video", "A media_kind 가 같은 표로 판정")

# ── B ── (실제 ffmpeg 8 출력 꼴을 옮긴 글자 — 업무 파일 아님)
ERR = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'x.mov':
  Metadata:
    major_brand     : qt
    creation_time   : 2026-12-01T01:20:30.000000Z
    com.apple.quicktime.location.ISO6709: +37.5665+126.9780+038.000/
  Duration: 00:01:02.50, start: 0.000000, bitrate: 3672 kb/s
  Stream #0:0[0x1](und): Video: hevc (Main 10) (hvc1 / 0x31637668), yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67, progressive), 3840x2160 [SAR 1:1 DAR 16:9], 3648 kb/s, 59.94 fps, 60 tbr, 600 tbn (default)
    Metadata:
      creation_time   : 2026-12-01T01:20:30.000000Z
    Side data:
      displaymatrix: rotation of -90.00 degrees
  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, stereo, fltp, 161 kb/s (default)
"""
META = """;FFMETADATA1
major_brand=qt
com.apple.quicktime.content.identifier=ABCD-1234
com.apple.quicktime.location.ISO6709=+37.5665+126.9780+038.000/
com.apple.quicktime.make=Apple
com.apple.quicktime.model=iPhone 15
com.apple.quicktime.creationdate=2026-12-01T10:20:30+0900
"""
i = vio.parse_probe(ERR, META)
chk(abs(i.duration_s - 62.5) < 1e-6, "B 길이 1:02.50 → 62.5초", str(i.duration_s))
chk(i.vcodec == "hevc" and i.acodec == "aac", "B 코덱 hevc·aac", "%s %s" % (i.vcodec, i.acodec))
chk(i.rotation == 90 and (i.width, i.height) == (2160, 3840), "B 회전 -90 → 시계 90, 보이는 크기 세로", "%s %s×%s" % (i.rotation, i.width, i.height))
chk(i.hdr and i.bit10, "B HLG HDR·10비트")
chk(abs(i.fps - 59.94) < 1e-6, "B fps 59.94", str(i.fps))
chk(i.created == "2026-12-01 10:20:30", "B 촬영 시각 = creationdate 현지 시각(UTC 가 아니라)", i.created)
chk((i.lat, i.lon, i.alt) == (37.5665, 126.978, 38.0), "B 위치 ISO 6709", str((i.lat, i.lon, i.alt)))
chk(i.make == "Apple" and i.model == "iPhone 15" and i.content_id == "ABCD-1234", "B 장비·라이브 포토 열쇠")
j = vio.parse_probe(ERR.replace("com.apple", "x"), "")
chk(j.created == "2026-12-01 01:20:30", "B creationdate 가 없으면 creation_time", j.created)
chk(vio.parse_iso6709("+91.0+10.0/") is None and vio.parse_iso6709("") is None, "B 범위 밖·빈 위치는 None")

# ── E ──
names = ["IMG_0001.HEIC", "img_0001.mov", "IMG_0002.JPG", "IMG_0002.MOV", "IMG_0002.HEIC", "IMG_0003.MP4", "IMG_0003.JPG"]
chk(vio.live_partner("C:/a/IMG_0001.HEIC", names) == "img_0001.mov", "E 사진 → .mov 짝(대소문자 무시)")
chk(vio.live_partner("C:/a/IMG_0002.MOV", names) == "IMG_0002.HEIC", "E .mov → 사진 짝은 HEIC 우선")
chk(vio.live_partner("C:/a/IMG_0003.JPG", names) == "", "E .mp4 는 라이브 포토 짝 아님")
chk(vio.live_partner("C:/a/IMG_0009.HEIC", names) == "", "E 다른 줄기는 짝 아님")

# ── D ──
import viewer.photo_io as pio
calls = []
real_run, real_cloud = vio._run, pio.cloud_only
vio._run = lambda *a, **k: calls.append(a) or subprocess.CompletedProcess(a, 0, b"", b"")
pio.cloud_only = lambda st: True
try:
    tmpd = Path(tempfile.mkdtemp(prefix="polypdf_video_cloud_"))
    fake = tmpd / "IMG_0001.MOV"
    fake.write_bytes(b"\0" * 16)
    for fn in (vio.probe, vio.poster):
        try:
            fn(fake)
            ok = False
        except vio.VideoCloudOnly:
            ok = True
        chk(ok, "D 클라우드 전용 → %s 는 VideoCloudOnly" % fn.__name__)
    chk(not calls, "D 클라우드 전용이면 ffmpeg 를 부르지 않는다", str(len(calls)))
    if vio.find_ffmpeg():
        try:
            vio.poster(fake, allow_download=True)
        except OSError:
            pass
        chk(bool(calls), "D allow_download=True 면 읽는다(사용자가 고른 재생·편집)")
    shutil.rmtree(tmpd, ignore_errors=True)
finally:
    vio._run, pio.cloud_only = real_run, real_cloud

# ── F ──
real_find = vio.find_ffmpeg
vio.find_ffmpeg = lambda: ""
try:
    try:
        vio.probe(__file__)
        ok = False
    except vio.VideoToolMissing:
        ok = True
    chk(ok, "F ffmpeg.exe 없음 → VideoToolMissing")
finally:
    vio.find_ffmpeg = real_find

# ── C ──
ff = vio.find_ffmpeg()
if not ff:
    print("SKIP - C ffmpeg.exe 없음(표본을 만들 수 없다)")
else:
    tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_io_"))
    try:
        NOWIN = 0x08000000 if os.name == "nt" else 0

        def make(name, args):
            out = tmp / name
            r = subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error"] + args + [str(out)],
                               capture_output=True, creationflags=NOWIN, timeout=120)
            return out if r.returncode == 0 and out.exists() else None

        src = ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=1.2",
               "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2"]
        h264 = make("동영상 h264.mp4", src + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                                         "-metadata", "creation_time=2026-12-01T01:20:30Z"])
        hevc = make("IMG_0001.MOV", src + ["-c:v", "libx265", "-tag:v", "hvc1", "-pix_fmt", "yuv420p", "-c:a", "aac",
                                           "-shortest", "-movflags", "use_metadata_tags",
                                           "-metadata", "com.apple.quicktime.make=Apple",
                                           "-metadata", "com.apple.quicktime.location.ISO6709=+37.5665+126.9780+038.000/",
                                           "-metadata", "com.apple.quicktime.content.identifier=ABCD-1234",
                                           "-x265-params", "log-level=none"])
        hdr = make("hdr.mov", ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=1",
                               "-c:v", "libx265", "-tag:v", "hvc1", "-pix_fmt", "yuv420p10le",
                               "-x265-params", "log-level=none:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc",
                               "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc"])
        rot = None
        if h264:
            out = tmp / "세로.mov"
            r = subprocess.run([ff, "-y", "-hide_banner", "-loglevel", "error", "-display_rotation", "90", "-i", str(h264),
                                "-c", "copy", str(out)], capture_output=True, creationflags=NOWIN, timeout=60)
            rot = out if r.returncode == 0 else None
        chk(all((h264, hevc, hdr, rot)), "C 표본 넷을 만들었다", str((h264, hevc, hdr, rot)))
        if h264:
            a = vio.probe(h264)
            chk(a.vcodec == "h264" and (a.width, a.height) == (640, 360) and abs(a.duration_s - 1.2) < 0.15,
                "C H.264 정보(코덱·크기·길이)", str(a))
            chk(a.created == "2026-12-01 01:20:30", "C creation_time 이 촬영 시각으로", a.created)
            jp = vio.poster(h264)
            im = QImage.fromData(jp)
            chk(jp[:2] == b"\xff\xd8" and not im.isNull() and max(im.width(), im.height()) <= vio.POSTER_BOX,
                "C 포스터 JPEG·긴 변 ≤ POSTER_BOX", "%d×%d" % (im.width(), im.height()))
            sm = QImage.fromData(vio.poster(h264, box=128, at_s=50))
            chk(not sm.isNull() and sm.width() == 128, "C 길이보다 뒤 자리면 첫 프레임으로 물러선다·box 반영", "%d×%d" % (sm.width(), sm.height()))
        if hevc:
            b = vio.probe(hevc)
            chk(b.vcodec == "hevc" and b.make == "Apple" and b.content_id == "ABCD-1234" and b.lat == 37.5665,
                "C 아이폰 HEVC .mov 의 태그(장비·라이브 포토 열쇠·위치)", str(b))
        if hdr:
            c = vio.probe(hdr)
            chk(c.hdr and c.bit10, "C HEVC 10비트 HLG → HDR·10비트", str(c))
        if rot:
            d = vio.probe(rot)
            chk(d.rotation in (90, 270) and (d.width, d.height) == (360, 640), "C 회전 표본은 세로 크기", str(d))
            pim = QImage.fromData(vio.poster(rot))
            chk(pim.height() > pim.width(), "C 포스터도 세로(회전 반영)", "%d×%d" % (pim.width(), pim.height()))
        bad = tmp / "깨짐.mp4"
        bad.write_bytes(b"not a video" * 10)
        try:
            vio.probe(bad)
            ok = False
        except vio.VideoCloudOnly:
            ok = False
        except OSError:
            ok = True
        chk(ok, "C 깨진 파일은 OSError(부르는 쪽이 '열 수 없음' 자리표시)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
