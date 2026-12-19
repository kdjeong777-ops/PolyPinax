"""동영상 편집 — 지금 프레임을 사진으로 · 구간 무손실 자르기 · 접촉 시트 PDF (동영상 보기 SOT §4.10·§4.11·§4.12, 261211-103 P5).

세 일 모두 **원본을 건드리지 않고 새 파일**을 같은 폴더에 만든다(같은 이름이면 `(1)`·`(2)`). ffmpeg 는 동봉 `ffmpeg.exe`(새 라이브러리 없음,
SOT V6) — 부르는 일은 모두 배경(`MainWindow._run_merge_job`, 응답성 SOT §4.3)에서. 새 파일은 같은 폴더의 `~` 로 시작하는 임시 이름에
다 쓴 뒤 `os.replace`(배경 안에서) — 목록 훑기·색인은 `~` 파일을 보지 않는다.
순수 부분(이름·시각·EXIF·쪽 배치)은 검사가 바로 잰다.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from viewer.i18n import tr

SHEET_N = 12                 # §4.12 접촉 시트 장면 수(기본)
SHEET_COLS = 4               # 4 × 3 — A4 가로 한 쪽
SHEET_BOX = 640              # 장면 한 장 긴 변(px)
CUT_TIMEOUT_S = 900          # §4.11 무손실 자르기 한 번의 시간 제한(복사라 보통 몇 초)
GIF_MAX_S = 15.0             # §4.14(P7) GIF 길이 상한(초)
GIF_BOX = 480                # GIF 긴 변(px) — 원본보다 키우지 않는다
GIF_FPS = 12                 # GIF 초당 장수
CROP_CRF = 18                # §4.21(261211-166) 크롭 다시 압축 화질(libx264 — 낮을수록 좋음, 18 = 눈으로 거의 같음)
CROP_TIMEOUT_MIN_S = 900     # 크롭 한 번의 시간 제한 — 길이 × CROP_TIMEOUT_PER_S 와 큰 쪽
CROP_TIMEOUT_PER_S = 8
CROP_MIN_PX = 32             # 자른 뒤 한 변 최소(px)


# ── 이름·시각(순수) ─────────────────────────────────────────────────────────────

def stamp(at_s: float) -> str:
    """프레임 이름 꼬리 — 12.3초 → '0m12s', 1시간 넘으면 '1h02m05s'."""
    s = int(max(0.0, at_s))
    h, m, sec = s // 3600, s // 60 % 60, s % 60
    return ("%dh%02dm%02ds" % (h, m, sec)) if h else ("%dm%02ds" % (m, sec))


def frame_target(src, at_s: float) -> Path:
    """`<이름>_프레임_0m12s.jpg` — 꼬리는 만드는 때의 화면 언어(다국어 SOT §8, 이름을 다시 읽는 코드 없음)."""
    from viewer.pathutil import unique_path
    p = Path(str(src))
    return unique_path(p.with_name("%s%s_%s.jpg" % (p.stem, tr("_프레임"), stamp(at_s))))


CUT_SUB_MIN_MS = 1          # §4.11(261211-128): 잘라 맞춘 자막 줄이 이보다 짧으면 버린다
CUT_KEY_MAX_S = 20.0        # 무손실 자르기가 키프레임으로 앞당겨지는 최대(이보다 멀면 길이 재기가 틀린 것으로 본다)


def cut_target(src) -> Path:
    from viewer.pathutil import unique_path
    p = Path(str(src))
    return unique_path(p.with_name(p.stem + tr("_잘라냄") + p.suffix))


def sheet_target(src) -> Path:
    from viewer.pathutil import unique_path
    p = Path(str(src))
    return unique_path(p.with_name(p.stem + tr("_접촉시트") + ".pdf"))


def parse_time(text: str):
    """'1:02.5'·'62.5'·'1:02:03' → 초(float). 못 읽으면 None."""
    t = (text or "").strip().replace(",", ".")
    if not t:
        return None
    try:
        parts = [float(x) for x in t.split(":")]
    except ValueError:
        return None
    if len(parts) > 3 or any(x < 0 for x in parts):
        return None
    s = 0.0
    for x in parts:
        s = s * 60 + x
    return s


def fmt_time(s: float) -> str:
    s = max(0.0, float(s))
    m, sec = divmod(s, 60)
    h, m = divmod(int(m), 60)
    return ("%d:%02d:%04.1f" % (h, m, sec)) if h else ("%d:%04.1f" % (m, sec))


def sheet_times(duration_s: float, n: int = SHEET_N) -> list:
    """장면 자리 — 길이를 n 칸으로 나눈 칸 가운데(첫·끝의 검은 화면을 피한다)."""
    d = max(0.0, float(duration_s or 0.0))
    n = max(1, int(n))
    return [round(d * (i + 0.5) / n, 3) for i in range(n)]


# ── EXIF(순수) ─────────────────────────────────────────────────────────────────

def _taken_plus(created: str, at_s: float) -> str:
    """'YYYY-MM-DD HH:MM:SS' + 초 → EXIF 'YYYY:MM:DD HH:MM:SS'. 없으면 ''."""
    import datetime as _dt
    try:
        t = _dt.datetime.strptime((created or "")[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return (t + _dt.timedelta(seconds=int(at_s))).strftime("%Y:%m:%d %H:%M:%S")


def exif_app1(vi, at_s: float) -> bytes:
    """§4.10 프레임 사진에 옮길 머리 — 촬영 시각(동영상 시각 + 프레임 자리)·장비·위치. JPEG APP1 조각(없으면 b'')."""
    from PIL import Image
    ex = Image.Exif()
    taken = _taken_plus(getattr(vi, "created", ""), at_s)
    if taken:
        ex[0x0132] = taken                       # DateTime
        ex.get_ifd(0x8769)[0x9003] = taken       # DateTimeOriginal
    if getattr(vi, "make", ""):
        ex[0x010F] = vi.make
    if getattr(vi, "model", ""):
        ex[0x0110] = vi.model
    lat, lon = getattr(vi, "lat", None), getattr(vi, "lon", None)
    if lat is not None and lon is not None:
        def dms(v):
            v = abs(float(v))
            d = int(v)
            m = int((v - d) * 60)
            return (float(d), float(m), round((v - d - m / 60) * 3600, 4))
        g = ex.get_ifd(0x8825)
        g[1] = "N" if lat >= 0 else "S"
        g[2] = dms(lat)
        g[3] = "E" if lon >= 0 else "W"
        g[4] = dms(lon)
    if not len(ex) and not ex.get_ifd(0x8769) and not ex.get_ifd(0x8825):
        return b""
    data = ex.tobytes()
    if not data.startswith(b"Exif\x00\x00"):
        data = b"Exif\x00\x00" + data
    return b"\xff\xe1" + (len(data) + 2).to_bytes(2, "big") + data


def with_exif(jpeg: bytes, app1: bytes) -> bytes:
    """JPEG 바이트에 APP1 조각을 SOI 바로 뒤에 — 다시 압축하지 않는다(화질 그대로)."""
    if not app1 or not jpeg.startswith(b"\xff\xd8"):
        return jpeg
    return jpeg[:2] + app1 + jpeg[2:]


# ── ffmpeg(배경에서만 부른다) ──────────────────────────────────────────────────

def _popen(args, progress=None, timeout=CUT_TIMEOUT_S):
    """자식 프로세스 — `progress()` 가 False(취소)면 죽이고 None. 시간 제한을 넘겨도 죽이고 TimeoutError."""
    from viewer.video_io import FF_FLAGS
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=FF_FLAGS)
    t0 = time.monotonic()
    try:
        while True:
            try:
                out, err = p.communicate(timeout=0.2)
                return p.returncode, out, err
            except subprocess.TimeoutExpired:
                pass
            if progress is not None and progress() is False:
                p.kill()
                p.communicate()
                return None
            if time.monotonic() - t0 > timeout:
                p.kill()
                p.communicate()
                raise TimeoutError("ffmpeg")
    finally:
        if p.poll() is None:
            p.kill()


def frame_jpeg(src, at_s: float) -> bytes:
    """원본 해상도 한 프레임(JPEG 높은 화질, 회전 반영 — ffmpeg 자동)."""
    from viewer.video_io import _ffmpeg, _run, _dec
    args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-ss", "%.3f" % max(0.0, at_s), "-i", str(src),
            "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", "-"]
    r = _run(args)
    if not r.stdout and at_s > 0:
        r = _run(args[:5] + ["-i", str(src)] + args[9:])      # 끝 너머 — 첫 프레임
    if not r.stdout:
        raise OSError(_dec(r.stderr).strip()[:200] or "frame")
    return r.stdout


def save_frame(src, at_s: float, dst) -> Path:
    """§4.10 — 프레임을 사진으로(촬영 시각·장비·위치 머리), 임시 이름 → 바꿔 이름."""
    from viewer import video_io
    try:
        vi = video_io.probe(src, allow_download=True)
    except Exception:
        vi = None
    data = frame_jpeg(src, at_s)
    if vi is not None:
        data = with_exif(data, exif_app1(vi, at_s))
    dst = Path(str(dst))
    tmp = dst.with_name("~" + dst.name + ".polypdf-tmp")
    try:
        tmp.write_bytes(data)
        os.replace(str(tmp), str(dst))
    finally:
        if tmp.exists():
            tmp.unlink()
    return dst


_MP4_FAMILY = (".mov", ".mp4", ".m4v", ".3gp")
_SUB_TRACK_CODEC = {".mov": "mov_text", ".mp4": "mov_text", ".m4v": "mov_text", ".3gp": "mov_text", ".mkv": "srt"}   # 글 자막을 다시 담을 수 있는 그릇
_TEXT_SUBS = ("subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text")   # 그림 자막(PGS·DVD)은 글로 꺼낼 수 없다
_PTS = re.compile(r"pts_time:\s*(-?[\d.]+)")
_START = re.compile(r"\bstart:\s*(-?[\d.]+)")
_SUB_STREAM = re.compile(r"Stream #0:\d+(?:\[\w+\])?(?:\((\w+)\))?: Subtitle: (\w+)")


def cut(src, start_s: float, end_s: float, dst, progress=None) -> Path | None:
    """§4.11 무손실 — `-c copy`(재인코딩 없음). 시작은 그 앞 키프레임으로 맞춰진다. 취소면 None(반쯤 쓴 파일 없음).
    자막 트랙은 여기서 넘기지 않는다 — `-ss` 복사에 자막을 섞으면 자막 첫 줄 시각까지 당겨져 동영상 시간도 어긋난다(261211-128 실측) → `cut_inner_subs`."""
    from viewer.video_io import _ffmpeg, _dec
    src, dst = Path(str(src)), Path(str(dst))
    tmp = dst.with_name("~" + dst.stem + ".polypdf-tmp" + dst.suffix)
    args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", "%.3f" % max(0.0, start_s), "-i", str(src), "-t", "%.3f" % max(0.05, end_s - start_s),
            "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-map_metadata", "0", "-avoid_negative_ts", "make_zero"]
    if src.suffix.lower() in _MP4_FAMILY:
        args += ["-movflags", "use_metadata_tags"]
    args.append(str(tmp))
    try:
        r = _popen(args, progress)
        if r is None:
            return None
        code, _out, err = r
        if code != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise OSError(_dec(err).strip()[:300] or "ffmpeg %s" % code)
        os.replace(str(tmp), str(dst))
        return dst
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def cut_cues(cues, k_ms: int, end_ms: int) -> list:
    """§4.11(261211-128) 잘라낸 파일의 자막 — [k, end] 에 걸친 줄만. 걸친 줄은 구간 안으로 잘라 맞추고 k 만큼 앞당긴다."""
    out = []
    for a, b, text in cues:
        if b <= k_ms or a >= end_ms:
            continue
        a2, b2 = max(a, k_ms) - k_ms, min(b, end_ms) - k_ms
        if b2 - a2 >= CUT_SUB_MIN_MS:
            out.append((a2, b2, text))
    return out


def cut_offset(src, dst, start_s: float) -> float:
    """원본 시각 − 새 파일 시각(초). 새 파일 첫 장면은 원본에서 `start_s` 앞 키프레임 K 이고, 새 파일에서는 B 프레임 지연 d 뒤에 보인다(실측 0.094초)
    → K − d. 길이로 짐작하면(끝 − 길이) 소리 꼬리 때문에 0.17초 어긋났다(261211-128 실측)."""
    from viewer.video_io import _ffmpeg, _run, _dec
    lo = max(0.0, start_s - CUT_KEY_MAX_S)
    r = _run([_ffmpeg(), "-hide_banner", "-nostdin", "-copyts", "-skip_frame", "nokey", "-ss", "%.3f" % lo,
              "-t", "%.3f" % (start_s - lo + 0.05), "-i", str(src), "-map", "0:v:0", "-vf", "showinfo", "-f", "null", "-"])
    err = _dec(r.stderr)
    m = _START.search(err)
    s0 = float(m.group(1)) if m else 0.0
    keys = [float(x) - s0 for x in _PTS.findall(err)]
    keys = [k for k in keys if k <= start_s + 0.001]
    if not keys:
        return start_s
    r = _run([_ffmpeg(), "-hide_banner", "-nostdin", "-i", str(dst), "-map", "0:v:0", "-frames:v", "1", "-vf", "showinfo", "-f", "null", "-"])
    m = _PTS.search(_dec(r.stderr))
    d = float(m.group(1)) if m else 0.0
    return max(0.0, max(keys) - max(0.0, d))


def cut_subs(src, dst, k_s: float, end_s: float) -> list:
    """§4.11(261211-128) 옆 자막 파일마다 같은 구간을 새 파일 이름의 `.srt` 로(`<새 이름>[.언어].srt`).
    빈 결과·이미 있는 이름은 만들지 않는다(남의 파일을 덮지 않음). 만든 경로 목록."""
    from viewer import video_io, video_asr
    s, d = Path(str(src)), Path(str(dst))
    made, seen = [], set()
    for f in video_io.find_subs(s):
        fp = Path(f)
        core = fp.name[:fp.name.rfind(".")]
        target = d.with_name(d.stem + core[len(s.stem):] + ".srt")       # '.ko' 같은 언어 꼬리는 그대로
        if target.name.lower() in seen or target.exists():
            continue
        cues = cut_cues(video_io.read_subs(f), int(round(k_s * 1000)), int(round(end_s * 1000)))
        if not cues:
            continue
        seen.add(target.name.lower())
        video_asr.write_srt(cues, target)
        made.append(target)
    return made


def inner_subs(src) -> list:
    """§4.11(261211-128) 들어 있는 **글** 자막 트랙 → [(언어, [(시작 ms, 끝 ms, 글)])] 차례대로. 한 번 읽어 트랙마다 임시 .srt 로."""
    import tempfile
    from viewer.video_io import _ffmpeg, _run, _dec, parse_subs
    r = _run([_ffmpeg(), "-hide_banner", "-nostdin", "-i", str(src)])
    found = [(j, (lang or "").lower(), codec) for j, (lang, codec) in enumerate(_SUB_STREAM.findall(_dec(r.stderr)))]
    texts = [(j, lang) for j, lang, codec in found if codec.lower() in _TEXT_SUBS]
    if not texts:
        return []
    d = Path(tempfile.mkdtemp(prefix="polypdf_subs_"))
    try:
        args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(src)]
        for j, _lang in texts:
            args += ["-map", "0:s:%d" % j, "-f", "srt", str(d / ("%d.srt" % j))]
        _run(args)
        out = []
        for j, lang in texts:
            f = d / ("%d.srt" % j)
            try:
                out.append((lang, parse_subs(f.read_text(encoding="utf-8", errors="replace"))))
            except OSError:
                pass
        return out
    finally:
        shutil.rmtree(d, ignore_errors=True)


def cut_inner_subs(src, dst, off_s: float, end_s: float) -> int:
    """잘라낸 `dst` 에 원본의 글 자막 트랙을 같은 구간으로 잘라 다시 담는다(`-c copy` 다시 싸기 — 동영상·소리는 그대로). 담은 트랙 수.
    담을 그릇이 없는 형식(.avi 등)·그림 자막·구간에 글이 없는 트랙은 건너뛴다."""
    import tempfile
    from viewer.video_io import _ffmpeg, _run, _dec
    from viewer import video_asr
    dst = Path(str(dst))
    codec = _SUB_TRACK_CODEC.get(dst.suffix.lower())
    if not codec:
        return 0
    tracks = [(lang, cut_cues(cues, int(round(off_s * 1000)), int(round(end_s * 1000)))) for lang, cues in inner_subs(src)]
    tracks = [(lang, cues) for lang, cues in tracks if cues]
    if not tracks:
        return 0
    d = Path(tempfile.mkdtemp(prefix="polypdf_subs_"))
    tmp = dst.with_name("~" + dst.stem + ".polypdf-tmp" + dst.suffix)
    try:
        args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(dst)]
        for n, (_lang, cues) in enumerate(tracks):
            video_asr.write_srt(cues, d / ("%d.srt" % n))
            args += ["-i", str(d / ("%d.srt" % n))]
        args += ["-map", "0:v", "-map", "0:a?"]
        for n in range(len(tracks)):
            args += ["-map", "%d:0" % (n + 1)]
        args += ["-c", "copy", "-c:s", codec, "-map_metadata", "0"]
        for n, (lang, _cues) in enumerate(tracks):
            if lang and lang != "und":
                args += ["-metadata:s:s:%d" % n, "language=%s" % lang]
        if dst.suffix.lower() in _MP4_FAMILY:
            args += ["-movflags", "use_metadata_tags"]
        args.append(str(tmp))
        r = _run(args)
        if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise OSError(_dec(r.stderr).strip()[:300] or "ffmpeg %s" % r.returncode)
        os.replace(str(tmp), str(dst))
        return len(tracks)
    finally:
        shutil.rmtree(d, ignore_errors=True)
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def gif_target(src) -> Path:
    """`<이름>.gif` — 같은 폴더, 있으면 (1)·(2)."""
    from viewer.pathutil import unique_path
    s = Path(str(src))
    return Path(unique_path(str(s.with_suffix(".gif"))))


def gif_filter(box: int = GIF_BOX, fps: int = GIF_FPS) -> str:
    """fps → 긴 변 box(키우지 않음) → 팔레트 만들기 → 그 팔레트로 그리기(한 번의 실행)."""
    sc = ("scale='if(gte(iw,ih),min(iw,{b}),-2)':'if(gte(iw,ih),-2,min(ih,{b}))':flags=lanczos").format(b=int(box))
    return ("fps=%d,%s,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" % (int(fps), sc))


def gif(src, start_s: float, end_s: float, dst, progress=None) -> Path | None:
    """§4.14 GIF — 길이는 `GIF_MAX_S` 까지(넘으면 시작부터 줄임), 소리 없음. 취소면 None(반쯤 쓴 파일 없음)."""
    from viewer.video_io import _ffmpeg, _dec
    src, dst = Path(str(src)), Path(str(dst))
    tmp = dst.with_name("~" + dst.stem + ".polypdf-tmp.gif")
    dur = max(0.1, min(float(end_s) - float(start_s), GIF_MAX_S))
    args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", "%.3f" % max(0.0, start_s), "-t", "%.3f" % dur, "-i", str(src),
            "-an", "-filter_complex", gif_filter(), "-loop", "0", str(tmp)]
    try:
        r = _popen(args, progress)
        if r is None:
            return None
        code, _out, err = r
        if code != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise OSError(_dec(err).strip()[:300] or "ffmpeg %s" % code)
        os.replace(str(tmp), str(dst))
        return dst
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def sheet_layout(w: float, h: float, n: int, cols: int = SHEET_COLS, margin: float = 28.0, head: float = 46.0, cap: float = 14.0):
    """쪽 안 칸들(x0, y0, x1, y1) — 머리 띠 아래 cols 열, 칸 아래 시각 글 자리 `cap`."""
    rows = max(1, (n + cols - 1) // cols)
    gap = 8.0
    cw = (w - 2 * margin - gap * (cols - 1)) / cols
    ch = (h - margin - head - margin - gap * (rows - 1)) / rows
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        x0 = margin + c * (cw + gap)
        y0 = head + margin * 0.5 + r * (ch + gap)
        out.append((x0, y0, x0 + cw, y0 + ch - cap))
    return out


def contact_sheet(srcs, dst, n: int = SHEET_N, progress=None) -> Path | None:
    """§4.12 — 동영상마다 A4 가로 한 쪽(장면 n 장·시각·이름·정보). 취소면 None."""
    import fitz
    from viewer import twoup, video_io
    from viewer.pdf_font import subset_fonts_safely
    W, H = twoup.PAGE_SIZES["A4"][1], twoup.PAGE_SIZES["A4"][0]
    dst = Path(str(dst))
    doc = fitz.open()
    total = len(srcs) * n
    k = 0
    try:
        for src in srcs:
            vi = video_io.probe(src, allow_download=True)
            page = doc.new_page(width=W, height=H)
            twoup._kr_text(page, (28, 30), Path(str(src)).name, 13, bold=True)
            info = " · ".join(x for x in (fmt_time(vi.duration_s), "%d×%d" % (vi.width, vi.height) if vi.width else "",
                                          (vi.vcodec or "").upper(), vi.created[:16] if vi.created else "",
                                          " ".join(x for x in (vi.make, vi.model) if x)) if x)
            twoup._kr_text(page, (28, 44), info, 9, color=(0.35, 0.35, 0.35))
            times = sheet_times(vi.duration_s, n)
            for (x0, y0, x1, y1), t in zip(sheet_layout(W, H, n), times):
                if progress is not None and progress(k, total, tr("장면 뽑는 중: {name}").format(name=Path(str(src)).name)) is False:
                    return None
                k += 1
                try:
                    jpg = video_io.poster(src, SHEET_BOX, at_s=t, allow_download=True)
                except Exception:
                    jpg = b""
                if jpg:
                    page.insert_image(fitz.Rect(x0, y0, x1, y1), stream=jpg, keep_proportion=True)
                else:
                    page.draw_rect(fitz.Rect(x0, y0, x1, y1), color=(0.7, 0.7, 0.7), width=0.5)
                lab = fmt_time(t)
                tw = twoup._kr_width(lab, 8)
                twoup._kr_text(page, ((x0 + x1) / 2 - tw / 2, y1 + 10), lab, 8, color=(0.25, 0.25, 0.25))
        subset_fonts_safely(doc)
        tmp = dst.with_name("~" + dst.stem + ".polypdf-tmp.pdf")
        try:
            doc.save(str(tmp), garbage=3, deflate=True)
            doc.close()
            doc = None
            os.replace(str(tmp), str(dst))
        finally:
            if tmp.exists():
                tmp.unlink()
        return dst
    finally:
        if doc is not None:
            doc.close()


# ── 창에서 부르는 길(메인) ─────────────────────────────────────────────────────

def _position_s(mw, src) -> float:
    """지금 본문 재생기의 자리(그 동영상을 보고 있을 때) — 아니면 포스터 자리."""
    from viewer.pathutil import norm_key
    from viewer.video_io import POSTER_AT_S
    for mv in getattr(mw, "_mv", None) or [getattr(mw, "main_view", None)]:
        pb = mv.__dict__.get("_polyvid") if mv is not None else None
        if pb is not None and pb.path and norm_key(str(pb.path)) == norm_key(str(src)) and not pb.live_for:
            if pb.player is not None:
                return pb.player.position() / 1000.0
            return pb.slider.value() / 1000.0
    return POSTER_AT_S


def _marks(mw, src):
    from viewer.pathutil import norm_key
    for mv in getattr(mw, "_mv", None) or [getattr(mw, "main_view", None)]:
        pb = mv.__dict__.get("_polyvid") if mv is not None else None
        if pb is not None and pb.path and norm_key(str(pb.path)) == norm_key(str(src)):
            return pb.mark_in, pb.mark_out
    return None, None


def _job(mw, fn, title, cancellable=True, reads=None):
    out = {}

    def job(progress):
        out["r"] = fn(progress)
    res = mw._run_merge_job(job, title, cancellable=cancellable, counts=False, lower=cancellable, reads=reads)
    if res.get("busy"):
        return "busy", None
    if res.get("err") is not None:
        return "err", res["err"]
    if res.get("cancelled") or out.get("r") is None:
        return "cancelled", None
    return "ok", out["r"]


def _done(mw, st, val, what):
    from PyQt6.QtWidgets import QMessageBox
    if st == "ok":
        mw.status.showMessage(tr("{what}: {name}").format(what=what, name=Path(str(val)).name), 8000)
        offer_open(mw, val, what)
    elif st == "err":
        QMessageBox.warning(mw, what, tr("만들지 못했습니다: {e}").format(e=val))
    elif st == "cancelled":
        mw.status.showMessage(tr("취소했습니다."), 4000)


def offer_open(mw, path, what) -> bool:
    """§4.15(P8): 저장 뒤 목록에 넣고 '열까요?' — 사진·동영상·GIF 는 이 창 본문에, PDF 는 새 창에서(늘 묻는다). 열었으면 True."""
    from PyQt6.QtWidgets import QMessageBox
    from viewer import modal_util
    p = Path(str(path))
    try:
        mw.bookmark_tree._sync_after_transfer(p.parent)          # 같은 폴더 — 새 파일이 목록에 보이게
    except Exception:
        pass
    pdf = p.suffix.lower() == ".pdf"
    msg = tr("{what}: {name}").format(what=what, name=p.name) + "\n\n" + (tr("새 창에서 열까요?") if pdf else tr("열까요?"))
    box = QMessageBox(QMessageBox.Icon.Question, what, msg, parent=mw)
    box.setObjectName("videoOpenAsk")
    b_open = box.addButton(tr("새 창에서 열기") if pdf else tr("열기"), QMessageBox.ButtonRole.AcceptRole)
    b_close = box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(b_open)
    box.setEscapeButton(b_close)
    modal_util.run_modal(box)
    if box.clickedButton() is not b_open:
        return False
    if pdf:
        from viewer import new_window
        if not new_window.launch(new_window.build_args(files=[str(p)])):
            QMessageBox.warning(mw, tr("새 창"), tr("새 창을 열지 못했습니다."))
            return False
    else:
        mw._on_bookmark_activated(str(p), 0)
    return True


def ui_save_frame(mw, src, at_s=None) -> Path | None:
    """§4.10 동영상 메뉴·조작 줄 — 지금 프레임을 사진으로."""
    from viewer import video_fetch
    if not video_fetch.ensure_local(mw, [src], tr("프레임을 사진으로 저장")):   # §4.7(261211-105): 클라우드 전용이면 먼저 받기
        return None
    at = _position_s(mw, src) if at_s is None else float(at_s)
    dst = frame_target(src, at)
    st, val = _job(mw, lambda progress: (progress(0, 1, tr("프레임 저장 중…")), save_frame(src, at, dst))[1],
                   tr("지금 프레임을 사진으로"), cancellable=False)
    _done(mw, st, val, tr("프레임을 사진으로 저장했습니다"))
    return val if st == "ok" else None


def _range_dialog(mw, src, name, title, note_text, max_len=None):
    """§4.11·§4.14·§4.15 — 시작·끝 창. 미리보기 재생(▶·탐색바·구간 재생)하며 '[ 시작으로'·'끝으로 ]'(지금 재생 자리 — I·O) 로 정하고, 칸을 손으로 고쳐도 된다.
    표시한 I·O(없으면 처음·끝, `max_len` 이면 처음부터 그 길이)로 채운다. (시작, 끝) 초 또는 None.
    객체 이름 `<name>Dialog`·`Start`·`End`·`Play`·`Seek`·`Time`·`SetStart`·`SetEnd`·`PlayRange`(검사가 찾는다)."""
    from PyQt6.QtWidgets import QDialog, QMessageBox
    from viewer import modal_util
    from viewer import video_fetch
    # §4.7(261211-105): 클라우드 전용이면 먼저 받기 — 종전엔 아래 길이 읽기(메인)·창 재생기가 받는 동안 멈췄다
    if not video_fetch.ensure_local(mw, [src], title):
        return None
    # 261211-112(§6.1): 길이는 메인에서 ffmpeg 로 읽지 않는다 — 본문이 열 때 배경에서 읽어 둔 것, 없으면 창 재생기의 길이(_on_dur)
    from viewer import video_doc
    vi = video_doc.info_cached(src)
    dur = float(getattr(vi, "duration_s", 0) or 0.0)
    mi, mo = _marks(mw, src)
    a = (mi or 0) / 1000.0
    b = (mo / 1000.0) if mo else dur
    if max_len and (b <= a or b - a > max_len):
        b = a + max_len if not dur else min(dur, a + max_len)
    pb = mw.main_view.__dict__.get("_polyvid") if getattr(mw, "main_view", None) is not None else None
    if pb is not None:
        pb.pause()                                       # §4.15: 창을 열면 본문 재생은 멈춘다
    dlg = RangeDialog(mw, src, name, title, note_text, a, b, dur)
    dlg._max_len = max_len
    try:
        if modal_util.run_modal(dlg) != QDialog.DialogCode.Accepted:
            return None
        s, e = dlg.ed_a.value(), dlg.ed_b.value()
        dur = dlg.dur
    finally:
        dlg.release()
    if s is None or e is None or e <= s or (dur and s >= dur):
        QMessageBox.warning(mw, title, tr("시작·끝 시각을 확인하세요(끝이 시작보다 뒤)."))
        return None
    if dur:
        e = min(e, dur)
    return s, e


def _range_dialog_class():
    from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, QSizeF, Qt, QUrl, pyqtSignal
    from PyQt6.QtGui import QColor, QPainter, QPen, QValidator
    from PyQt6.QtWidgets import (QAbstractSpinBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGraphicsScene, QGraphicsView,
                                 QHBoxLayout, QLabel, QPushButton, QSlider, QStyle, QStyleOptionSlider, QVBoxLayout)

    class _TimeSpin(QDoubleSpinBox):
        """§4.11(261211-107) 시작·끝 칸 — `m:ss.s` 글, 위·아래 단추·화살표·휠 0.1초(PageUp·PageDown 1초)."""

        def __init__(self, parent, v, top):
            super().__init__(parent)
            self.setDecimals(3)
            self.setSingleStep(0.1)
            self.setRange(0.0, max(0.1, top))
            self.setKeyboardTracking(False)
            self.setAccelerated(True)
            self.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
            self.setValue(v)

        def textFromValue(self, v):
            return fmt_time(v)

        def valueFromText(self, text):
            v = parse_time(text)
            return float(v) if v is not None else self.value()

        def validate(self, text, pos):
            ok = parse_time(text) is not None
            return (QValidator.State.Acceptable if ok else QValidator.State.Intermediate), text, pos

        def setText(self, s):
            v = parse_time(s)
            if v is not None:
                self.setValue(v)

    class _MarkSlider(QSlider):
        """§4.11(261211-107) 탐색바 + 시작 `[`·끝 `]` 표식(잡아 끌기) — 표식 밖을 누르면 그 자리로 곧바로."""
        markMoved = pyqtSignal(bool, int)        # (시작인가, ms)
        jumped = pyqtSignal(int)
        HIT = 8

        def __init__(self, parent):
            super().__init__(Qt.Orientation.Horizontal, parent)
            self.marks = [None, None]
            self._drag = None
            self.setMinimumHeight(30)
            self.setMouseTracking(True)

        def _rects(self):
            opt = QStyleOptionSlider()
            self.initStyleOption(opt)
            st = self.style()
            g = st.subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, self)
            h = st.subControlRect(QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, self)
            return g, h

        def x_of(self, v) -> float:
            g, h = self._rects()
            span = max(1, g.width() - h.width())
            return g.left() + h.width() / 2.0 + QStyle.sliderPositionFromValue(self.minimum(), self.maximum(), int(v), span)

        def value_at(self, x) -> int:
            g, h = self._rects()
            span = max(1, g.width() - h.width())
            px = int(round(x - g.left() - h.width() / 2.0))
            return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), max(0, min(span, px)), span)

        def set_marks(self, a, b):
            self.marks = [a, b]
            self.update()

        def _hit(self, x):
            best = None
            for i, m in enumerate(self.marks):
                if m is None:
                    continue
                d = abs(self.x_of(m) - x)
                if d <= self.HIT and (best is None or d < best[1]):
                    best = (i, d)
            return None if best is None else best[0]

        def mousePressEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton:
                x = e.position().x()
                i = self._hit(x)
                if i is not None:
                    self._drag = i
                    e.accept()
                    return
                g, h = self._rects()
                if not h.contains(e.position().toPoint()):
                    v = self.value_at(x)
                    self.setValue(v)
                    self.jumped.emit(v)
            super().mousePressEvent(e)

        def mouseMoveEvent(self, e):
            if self._drag is not None:
                self.markMoved.emit(self._drag == 0, self.value_at(e.position().x()))
                e.accept()
                return
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._hit(e.position().x()) is not None
                           else Qt.CursorShape.ArrowCursor)
            super().mouseMoveEvent(e)

        def mouseReleaseEvent(self, e):
            if self._drag is not None:
                self._drag = None
                e.accept()
                return
            super().mouseReleaseEvent(e)

        def paintEvent(self, e):
            super().paintEvent(e)
            a, b = self.marks
            if a is None and b is None:
                return
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            hl = self.palette().highlight().color()
            g, _h = self._rects()
            cy = g.center().y()
            if a is not None and b is not None and b > a:
                band = QColor(hl)
                band.setAlpha(80)
                xa, xb = self.x_of(a), self.x_of(b)
                p.fillRect(QRectF(xa, cy - 4, xb - xa, 8), band)
            p.setPen(QPen(hl, 2))
            top, bot = 2.0, self.height() - 2.0
            for m, sgn in ((a, 1), (b, -1)):
                if m is None:
                    continue
                x = self.x_of(m)
                p.drawLine(QPointF(x, top), QPointF(x, bot))
                p.drawLine(QPointF(x, top), QPointF(x + 4 * sgn, top))
                p.drawLine(QPointF(x, bot), QPointF(x + 4 * sgn, bot))
            p.end()

    class _RangeDialog(QDialog):
        """구간 창 — 창 안 재생기 하나(닫으면 놓는다)."""
        PREVIEW_H = 300

        def __init__(self, mw, src, name, title, note_text, a, b, dur):
            super().__init__(mw)
            self.mw, self.src, self.dur = mw, str(src), float(dur or 0.0)
            self._range_end = None
            self.setObjectName(name + "Dialog")
            self.setWindowTitle(title)
            lay = QVBoxLayout(self)
            self.view = QGraphicsView(self)
            self.view.setObjectName(name + "Preview")
            self.view.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)   # 261211-104 — 회전 메타 동영상 띠만 다시 그림
            self.view.setStyleSheet("background:#000;border:none;")
            self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.view.setMinimumSize(int(self.PREVIEW_H * 16 / 9), self.PREVIEW_H)
            self._scene = QGraphicsScene(self.view)
            from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
            self.item = QGraphicsVideoItem()
            self._scene.addItem(self.item)
            self.view.setScene(self._scene)
            lay.addWidget(self.view, 1)
            self.view.viewport().installEventFilter(self)     # 261211-107: 칸 크기가 바뀔 때마다 영상 면을 다시 맞춘다
            row = QHBoxLayout()
            from viewer.widgets.icons import themed_icon
            self._ico = lambda n: themed_icon(n, None, 18)
            self.btn_play = QPushButton(self)                 # 261211-107: 글자 '❚❚' 대신 아이콘(글꼴 따라 옆으로 벌어졌다)
            self.btn_play.setIcon(self._ico("play_line"))
            self.btn_play.setIconSize(QSize(18, 18))
            self.btn_play.setObjectName(name + "Play")
            self.btn_play.setToolTip(tr("재생·멈춤 (Space)"))
            self.btn_play.clicked.connect(self.toggle)
            self.slider = _MarkSlider(self)
            self.slider.setObjectName(name + "Seek")
            self.slider.setRange(0, int(self.dur * 1000))
            self.slider.sliderMoved.connect(self._seek)
            self.slider.jumped.connect(self._seek)
            self.slider.markMoved.connect(self._move_mark)
            self.lbl = QLabel("0:00.0", self)
            self.lbl.setObjectName(name + "Time")
            row.addWidget(self.btn_play)
            row.addWidget(self.slider, 1)
            row.addWidget(self.lbl)
            lay.addLayout(row)
            row2 = QHBoxLayout()
            self.btn_a = QPushButton(tr("[ 시작으로"), self)
            self.btn_a.setObjectName(name + "SetStart")
            self.btn_a.setToolTip(tr("지금 재생 자리를 시작으로 (I)"))
            self.btn_a.clicked.connect(lambda: self.set_mark(True))
            top = self.dur if self.dur > 0 else 24 * 3600.0
            self.ed_a, self.ed_b = _TimeSpin(self, a, top), _TimeSpin(self, b, top)   # 261211-107: 위·아래 단추 칸
            self.ed_a.setObjectName(name + "Start"); self.ed_b.setObjectName(name + "End")
            for ed, st in ((self.ed_a, True), (self.ed_b, False)):
                ed.setMinimumWidth(96)
                ed.valueChanged.connect(lambda _v, st=st: self._on_spin(st))
            self.slider.set_marks(int(a * 1000), int(b * 1000))
            self.btn_range = QPushButton(tr("구간 재생"), self)
            self.btn_range.setObjectName(name + "PlayRange")
            self.btn_range.setToolTip(tr("시작부터 끝까지만 재생하고 멈춥니다"))
            self.btn_range.clicked.connect(self.play_range)
            self.btn_b = QPushButton(tr("끝으로 ]"), self)
            self.btn_b.setObjectName(name + "SetEnd")
            self.btn_b.setToolTip(tr("지금 재생 자리를 끝으로 (O)"))
            self.btn_b.clicked.connect(lambda: self.set_mark(False))
            row2.addWidget(self.btn_a)
            row2.addWidget(QLabel(tr("시작"), self))
            row2.addWidget(self.ed_a)
            row2.addStretch(1)
            row2.addWidget(self.btn_range)
            row2.addStretch(1)
            row2.addWidget(QLabel(tr("끝"), self))
            row2.addWidget(self.ed_b)
            row2.addWidget(self.btn_b)
            lay.addLayout(row2)
            note = QLabel(note_text, self)
            note.setWordWrap(True)
            lay.addWidget(note)
            bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
            bb.accepted.connect(self.accept)
            bb.rejected.connect(self.reject)
            lay.addWidget(bb)
            from PyQt6.QtMultimedia import QMediaPlayer
            from viewer.video_player import audio_output
            self.player = QMediaPlayer(self)
            self.audio = audio_output(self)
            from viewer import video_warm
            self.player.positionChanged.connect(lambda _ms: video_warm.touch())   # 261211-182(§6.1): 소리 장치를 깨워 둔다
            try:
                pic = mw._photo_prefs()
            except Exception:
                pic = {}
            self.audio.setVolume(max(0.0, min(1.0, float(pic.get("video_volume", 0.8)))))
            self.audio.setMuted(bool(pic.get("video_muted", False)))
            self.player.setAudioOutput(self.audio)
            self.player.setVideoOutput(self.item)
            self.player.positionChanged.connect(self._on_pos)
            from viewer import video_subs                      # 261211-110(§4.14): 같은 이름 자막도 구간 창에서 — 본문과 같은 층·켬
            self._subs = video_subs.SubLayer(self._scene)
            self._subs.load(self.src, video_subs.enabled(mw))
            self.player.positionChanged.connect(self._subs.update)
            self.player.durationChanged.connect(self._on_dur)
            self.player.playbackStateChanged.connect(
                lambda _s: self.btn_play.setIcon(self._ico("pause" if self.playing() else "play_line")))
            self.player.setSource(QUrl.fromLocalFile(self.src))
            self.player.setPosition(int(a * 1000))
            self.player.pause()                              # 261211-107: 멈춤 상태로 열어 첫 화면을 그린다(재생 없이 자리 옮김도 그 화면)
            self._fit()

        def _on_dur(self, d):
            if d > 0:
                self.slider.setRange(0, int(d))
                for ed in (self.ed_a, self.ed_b):
                    ed.setMaximum(d / 1000.0)
                known = self.dur > 0
                self.dur = d / 1000.0
                if not known and self.ed_b.value() <= self.ed_a.value():
                    # 261211-112: 길이를 몰라 끝이 비었다 — 재생기가 알려 준 길이로(처음부터 `max_len` 이면 그 길이까지)
                    ml = self.__dict__.get("_max_len")
                    self.ed_b.setValue(min(self.dur, self.ed_a.value() + ml) if ml else self.dur)

        def _seek(self, ms):
            """재생하지 않을 때도 그 자리 화면을 그린다(멈춘 재생기에 자리 — §4.11 의 4)."""
            if self.player is None:
                return
            self.player.setPosition(int(ms))
            if not self.playing():
                from PyQt6.QtMultimedia import QMediaPlayer
                if self.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
                    self.player.pause()

        def _move_mark(self, start: bool, ms: int):
            """표식 끌기 — 멈추고 시작·끝 칸을 바꾼다(칸이 표식·화면을 따라 맞춘다). 시작은 끝 − 0.1초를 넘지 못한다."""
            self._range_end = None
            if self.playing():
                self.player.pause()
            s = self.ed_a.value()
            e = self.ed_b.value()
            v = ms / 1000.0
            if start:
                self.ed_a.setValue(max(0.0, min(v, e - 0.1)))
            else:
                self.ed_b.setValue(min(self.ed_b.maximum(), max(v, s + 0.1)))

        def _on_spin(self, start: bool):
            a, b = self.ed_a.value(), self.ed_b.value()
            self.slider.set_marks(int(a * 1000), int(b * 1000))
            if self.player is not None and not self.playing():
                self._seek(int((a if start else b) * 1000))

        def eventFilter(self, obj, e):
            if e.type() == QEvent.Type.Resize and obj is self.view.viewport():
                self._fit()
            return super().eventFilter(obj, e)

        def _fit(self):
            r = self.view.viewport().rect()
            w, h = float(max(1, r.width())), float(max(1, r.height()))
            self.item.setSize(QSizeF(w, h))
            self.item.setPos(0, 0)
            self._scene.setSceneRect(QRectF(0, 0, w, h))
            if self.__dict__.get("_subs") is not None:
                self._subs.layout()

        def resizeEvent(self, e):
            super().resizeEvent(e)
            self._fit()

        def playing(self) -> bool:
            from PyQt6.QtMultimedia import QMediaPlayer
            return self.player is not None and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

        def toggle(self):
            self._range_end = None
            if self.playing():
                self.player.pause()
            else:
                self.player.play()

        def play_range(self):
            """시작~끝만 재생하고 멈춘다."""
            s, e = self.ed_a.value(), self.ed_b.value()
            if s is None or e is None or e <= s:
                return
            self._range_end = int(e * 1000)
            self.player.setPosition(int(s * 1000))
            self.player.play()

        def position_s(self) -> float:
            return self.player.position() / 1000.0

        def set_mark(self, start: bool):
            (self.ed_a if start else self.ed_b).setValue(self.position_s())

        def _on_pos(self, ms):
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True)
                self.slider.setValue(int(ms))
                self.slider.blockSignals(False)
            self.lbl.setText(fmt_time(ms / 1000.0))
            if self._range_end is not None and ms >= self._range_end:
                self._range_end = None
                self.player.pause()

        def keyPressEvent(self, e):
            k = e.key()
            from PyQt6.QtWidgets import QLineEdit as _LE
            typing = isinstance(self.focusWidget(), (_LE, QAbstractSpinBox))
            if not typing and k == Qt.Key.Key_Space:
                self.toggle(); return
            if not typing and k in (Qt.Key.Key_I, Qt.Key.Key_O):
                self.set_mark(k == Qt.Key.Key_I); return
            super().keyPressEvent(e)

        def release(self):
            p, a = self.player, getattr(self, "audio", None)
            self.player = self.audio = None
            if p is not None:
                from viewer.video_player import drop_player   # §6.1(261211-117): stop() 을 부르지 않는다 — 닫을 때 교착(실측)
                drop_player(p, a)

    _RangeDialog.MarkSlider, _RangeDialog.TimeSpin = _MarkSlider, _TimeSpin   # 261211-121: 슬라이드쇼 구간 줄이 함께 쓴다
    return _RangeDialog


_RD = None


def range_parts():
    """261211-121(발표 SOT §6.4 '구간 설정'): 구간 창 부품 (MarkSlider, TimeSpin) — 슬라이드쇼 조절 바의 보기 전용 구간 줄이 같은 것을 쓴다."""
    global _RD
    if _RD is None:
        _RD = _range_dialog_class()
    return _RD.MarkSlider, _RD.TimeSpin


def RangeDialog(*a, **k):
    """구간 창 — Qt 위젯 클래스는 처음 쓸 때 만든다(이 모듈의 순수 함수는 Qt 없이 쓰인다)."""
    global _RD
    if _RD is None:
        _RD = _range_dialog_class()
    return _RD(*a, **k)


def ui_cut(mw, src) -> Path | None:
    """§4.11 — 시작·끝(표시한 I·O, 없으면 처음·끝)을 고쳐 받고 무손실로 새 파일."""
    rg = _range_dialog(mw, src, "videoCut", tr("구간 잘라 새 파일로"),
                       tr("다시 압축하지 않아 빠르고 화질이 그대로입니다. 시작은 그 앞 키프레임으로 맞춰져 조금 앞에서 시작할 수 있습니다.\n"
                          "원본은 그대로 두고 같은 폴더에 새 파일을 만듭니다."))
    if rg is None:
        return None
    s, e = rg
    dst = cut_target(src)
    subs = []

    def work(progress):
        r = cut(src, s, e, dst, progress=lambda: progress(0, 1, tr("잘라 저장하는 중: {name}").format(name=dst.name)))
        if r is not None:                        # 261211-128: 자막도 그 구간만(옆 파일·들어 있는 글 트랙) — 실패해도 동영상은 남긴다
            try:
                off = cut_offset(src, r, s)
                subs.extend(cut_subs(src, r, off, e))
                subs.extend([None] * cut_inner_subs(src, r, off, e))
            except OSError:
                pass
        return r

    st, val = _job(mw, work, tr("구간 잘라 새 파일로"), reads=[str(src)])
    _done(mw, st, val, tr("잘라 저장했습니다 (자막 함께)") if subs else tr("잘라 저장했습니다"))
    return val if st == "ok" else None


def ui_gif(mw, src) -> Path | None:
    """§4.14 — 구간(최대 GIF_MAX_S 초)을 GIF 로, 같은 폴더 `<이름>.gif`."""
    rg = _range_dialog(mw, src, "videoGif", tr("GIF 로 저장"),
                       tr("최대 {n}초 · 긴 변 {b}px · 초당 {f}장, 소리 없음 — 길면 시작부터 {n}초만 저장합니다.").format(
                           n=int(GIF_MAX_S), b=GIF_BOX, f=GIF_FPS), max_len=GIF_MAX_S)
    if rg is None:
        return None
    s, e = rg
    e = min(e, s + GIF_MAX_S)
    dst = gif_target(src)
    st, val = _job(mw, lambda progress: gif(src, s, e, dst, progress=lambda: progress(0, 1, tr("GIF 만드는 중: {name}").format(name=dst.name))),
                   tr("GIF 로 저장"), reads=[str(src)])
    _done(mw, st, val, tr("GIF 로 저장했습니다"))
    return val if st == "ok" else None


def _subs_lang(mw, n: int = 1):
    """§4.16 언어 창 `videoSubsDialog` — 언어 코드 또는 None(취소). 고른 언어·'단어장 용어로 고치기' 는 기억한다. `n` 은 고른 동영상 수(여럿이면 한 줄 더)."""
    from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QComboBox, QDialogButtonBox, QCheckBox
    from viewer import modal_util, video_asr
    from viewer.i18n import language
    names = {"": tr("자동 판별"), "ko": tr("한국어"), "en": tr("영어"), "ja": tr("일본어"), "zh": tr("중국어")}   # 이름은 화면 언어로(OCR 창과 같다)
    pic = mw._photo_prefs() if hasattr(mw, "_photo_prefs") else {}
    cur = pic.get("video_asr_lang")
    if cur not in video_asr.LANGS:
        cur = language() if language() in video_asr.LANGS else ""
    dlg = QDialog(mw)
    dlg.setObjectName("videoSubsDialog")
    dlg.setWindowTitle(tr("자막 만들기"))
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(tr("동영상의 말소리를 인식해 같은 이름의 자막 파일(.srt)을 만듭니다 — 이 PC 안에서만(인터넷 없음)."), dlg))
    if n > 1:                                     # §4.16(261211-129): 여럿 — 한 번에 하나씩 차례로
        lay.addWidget(QLabel(tr("고른 동영상 {n}개를 차례로 만듭니다 — 한 번에 하나씩, 진행 창에서 취소할 수 있습니다.").format(n=n), dlg))
    combo = QComboBox(dlg)
    combo.setObjectName("videoSubsLang")
    for code in video_asr.LANGS:
        combo.addItem(names[code], code)
    combo.setCurrentIndex(video_asr.LANGS.index(cur))
    row = QLabel(tr("말하는 언어"), dlg)
    lay.addWidget(row)
    lay.addWidget(combo)
    terms = QCheckBox(tr("단어장 용어로 고치기 — 비슷하게 잘못 들은 말을 내 단어장·전문 용어집의 말로"), dlg)   # §4.18(261211-127)
    terms.setObjectName("videoSubsTerms")
    terms.setChecked(bool(pic.get("video_asr_terms", True)))
    lay.addWidget(terms)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dlg)
    bb.button(QDialogButtonBox.StandardButton.Ok).setText(tr("만들기"))
    bb.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("취소"))
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    if modal_util.run_modal(dlg) != QDialog.DialogCode.Accepted:
        return None
    lang = combo.currentData() or ""
    pic["video_asr_lang"] = lang
    pic["video_asr_terms"] = terms.isChecked()
    return lang


def asr_fix_hint(kind=None) -> str:
    """모델·엔진이 없을 때 할 일 — 판에 맞게(261211-146 U1). kind: 'portable'·'setup'·'dev'(None 이면 이 실행본을 본다)."""
    if kind is None:
        from viewer import updater
        from viewer.settings_store import has_portable_marker
        inst = updater.install_dir()
        kind = ("portable" if has_portable_marker(inst) else "setup") if updater.is_frozen() else "dev"
    if kind == "portable":
        return tr("휴대용 판입니다 — 새 휴대용 zip 을 받아 지금 폴더에 그대로 덮어쓰세요(설정·자료는 Data 폴더라 남습니다).")
    if kind == "dev":
        return tr("개발 실행입니다 — components.py stage-asr 로 모델을 asr 폴더에 풀고 requirements.txt 를 다시 설치하세요.")
    return tr("설치 프로그램을 다시 실행해 주세요 — 앱 안 업데이트로 올라왔으면 '업데이트 확인'으로 받은 설치 프로그램을 한 번 더 실행하면 됩니다(설정·자료는 그대로).")


def _asr_ready(mw, title) -> bool:
    """음성 인식 엔진·모델이 있으면 True — 없으면 무엇이 없는지와 판에 맞는 할 일을 알린다(261211-146 U1)."""
    from PyQt6.QtWidgets import QMessageBox
    from viewer import video_asr
    if not video_asr.model_ready():          # 검사가 바꿔 끼우는 자리(모델) — 먼저
        QMessageBox.information(mw, title, tr("음성 인식 모델이 없습니다.") + "\n\n" + asr_fix_hint())
        return False
    if not video_asr.engine_importable():
        QMessageBox.information(mw, title, tr("음성 인식 엔진(sherpa-onnx)이 없습니다.") + "\n\n" + asr_fix_hint())
        return False
    return True


def asr_work(src, lang: str, dur: float, use_terms: bool, progress):
    """§4.16·§4.20 음성 인식 한 편(배경) — ('work', 1차, 용어로 고친 수) · ('empty', 0) · ('newer', 0) · None(취소).
    1차 = 전체 문장 + 장면 바뀜(같은 배경 일에서), 용어로 고치기(켬일 때), 숨은 1차 파일에 저장까지.
    261211-171(§4.22): 자막 만들기·관리 창의 첫 단계 '영상 음성 인식' 이 부른다(종전 `ui_make_subs` 안의 일)."""
    from viewer import video_asr
    from viewer import video_submake as M
    if M.work_path(src).exists() and M._peek_version(M.work_path(src)) > M.WORK_VERSION:
        return ("newer", 0)                              # 261211-145 C2: 더 새 판 1차를 덮어쓰지 않는다(인식 전에 — 헛일 없게)
    name = Path(str(src)).name
    label = tr("자막 만드는 중: {name}").format(name=name)
    progress(0, 1, tr("음성 인식 모델을 싣는 중…"))
    words = []
    cues = video_asr.transcribe(src, lang, duration_s=dur, words_out=words,
                                progress=lambda d, tot: progress(int(d), int(max(tot, d, 1)), label))
    if cues is None:
        return None
    if not cues:
        return ("empty", 0)
    sents = video_asr.sentences(words) if words else M.sentences_from_cues(cues)
    scan = tr("장면 바뀜을 찾는 중…")
    scenes = M.scene_cuts(src, lambda d, tot: progress(int(d * 10), int(max(tot, d, 0.1) * 10), scan), dur)
    if scenes is None:
        return None
    lg = lang
    if not lg:
        from viewer.study import offline_mt
        p = offline_mt.detect_pair([video_asr.join_words(s) for s in sents])
        lg = p.split("-")[0] if p else ""
    w = M.new_work(lg, sents, scenes)
    fixed = []
    if use_terms:                                        # §4.18(261211-127): 단어장 용어로 고치기(이 배경 스레드의 자기 연결)
        from viewer import video_terms
        progress(1, 1, tr("단어장 용어로 고치는 중…"))
        tm = video_terms.load_terms()
        try:
            rows, fixed = video_terms.fix_cues([(r[0], r[1], r[2]) for r in M.sent_rows(w)], tm)
        finally:
            tm.close()
        if fixed:
            M.apply_sent_rows(w, rows)
    M.save_work(src, w)
    return ("work", w, len(fixed))


def ui_make_subs(mw, src):
    """§4.16 동영상 하나의 '자막 만들기'(동영상 메뉴) — 261211-171(§4.22): 자막 만들기·관리 창을 연다(자막이 없으면 첫 단계 음성 인식부터).
    언어·용어 고르기와 인식은 창 안의 첫 단계가 한다(종전 언어 창 → 인식 → 창)."""
    from viewer import video_submake_ui
    if not src:
        return None
    return video_submake_ui.ui_open_path(mw, str(src))


def subs_options_many(mw, srcs):
    """§4.16(261211-129) 여럿 — (언어 코드, 만들 것, 건너뛴 것) 또는 None(취소). 언어 창 한 번 →
    옆 자막 파일이 이미 있는 동영상이 있으면 한 번만 묻는다(`videoSubsManyExists` — [건너뛰기]·[덮어쓰기]·[취소]).
    덮어쓰기면 `<이름>.srt` 를 새로 쓴다(다른 형식 옆 파일 .smi 등은 그대로). 검사는 이 함수를 바꿔 끼운다(창 없이)."""
    from PyQt6.QtWidgets import QMessageBox
    from viewer import modal_util, video_io
    lang = _subs_lang(mw, len(srcs))
    if lang is None:
        return None
    # 261211-145 C5: 옆 자막 찾기는 배경에서, 폴더마다 한 번(종전: 메인에서 동영상마다 폴더를 훑었다 — 수백 개·네트워크 폴더면 섰다)
    st, has = _job(mw, lambda _progress: video_io.subs_owners(list(srcs)), tr("자막 만들기"), cancellable=True)
    if st != "ok":
        return None
    if not has:
        return lang, list(srcs), []
    box = QMessageBox(QMessageBox.Icon.Question, tr("자막 만들기"),
                      tr("고른 동영상 {n}개 가운데 {k}개에는 이미 자막 파일이 있습니다.").format(n=len(srcs), k=len(has)), parent=mw)
    box.setObjectName("videoSubsManyExists")
    b_skip = box.addButton(tr("건너뛰기"), QMessageBox.ButtonRole.AcceptRole)
    b_over = box.addButton(tr("덮어쓰기"), QMessageBox.ButtonRole.DestructiveRole)
    b_no = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(b_skip)
    box.setEscapeButton(b_no)
    modal_util.run_modal(box)
    c = box.clickedButton()
    if c is b_over:
        return lang, list(srcs), []
    if c is b_skip:
        return lang, [s for s in srcs if s not in has], has
    return None


def ui_make_subs_many(mw, srcs) -> dict | None:
    """§4.16(261211-129) 책갈피창에서 고른 동영상 여럿의 자막 — 배경 일 하나에서 **한 번에 하나씩** 차례로(인식 엔진은 한 번만 싣는다),
    진행은 전체(n/총)·취소. 클라우드 전용은 한 번에 묻고 받기(§4.7), 동영상이 아닌 것은 뺀다, 단어장 용어로 고치기(§4.18)도 같은 길.
    끝나면 요약 창(`videoSubsManyDone`). 결과 {'made': [...], 'empty': [...], 'failed': [(이름, 까닭)], 'skipped': [...], 'cancelled': bool}."""
    from PyQt6.QtWidgets import QMessageBox
    from viewer import video_asr, video_fetch, video_doc, video_io, modal_util
    title = tr("자막 만들기")
    srcs = [str(p) for p in (srcs or []) if p and video_io.is_video(str(p))]
    if not srcs:
        return None
    if len(srcs) == 1:
        r = ui_make_subs(mw, srcs[0])
        return {"made": [str(r)] if r else [], "empty": [], "failed": [], "skipped": [], "cancelled": r is None}
    if not _asr_ready(mw, title):                             # 261211-145 C14: 엔진(sherpa_onnx)도 — 모델 파일만 보지 않는다
        return None
    if not video_fetch.ensure_local(mw, srcs, title):          # §4.7: 클라우드 전용은 묶어 한 번 묻기
        return None
    opt = subs_options_many(mw, srcs)
    if opt is None:
        return None
    lang, todo, skipped = opt
    res = {"made": [], "empty": [], "failed": [], "skipped": list(skipped), "cancelled": False}
    if todo:
        pic = mw._photo_prefs() if hasattr(mw, "_photo_prefs") else {}
        use_terms = bool(pic.get("video_asr_terms", True))
        durs = [float(getattr(video_doc.info_cached(s), "duration_s", 0) or 0.0) for s in todo]
        total = len(todo)

        def work(progress):
            rec = None
            tm = None
            try:
                progress(0, total * 1000, tr("음성 인식 모델을 싣는 중…"))
                rec = video_asr.recognizer(lang)
                if use_terms:
                    from viewer import video_terms
                    tm = video_terms.load_terms()
                for i, (src, dur) in enumerate(zip(todo, durs)):
                    name = Path(src).name
                    label = tr("자막 만드는 중 ({i}/{n}): {name}").format(i=i + 1, n=total, name=name)

                    def tick(d, tot, i=i, label=label):
                        return progress(i * 1000 + int(1000 * min(1.0, d / max(tot, d, 1e-6))), total * 1000, label)
                    if tick(0, 1) is False:
                        res["cancelled"] = True
                        break
                    try:
                        cues = video_asr.transcribe(src, lang, duration_s=dur, progress=tick, rec=rec)
                    except Exception as e:                 # 한 파일이 망가져도 나머지는 계속
                        res["failed"].append((name, str(e)[:200]))
                        continue
                    if cues is None:
                        res["cancelled"] = True
                        break
                    if not cues:
                        res["empty"].append(src)
                        continue
                    if tm is not None:
                        from viewer import video_terms
                        cues, _fixed = video_terms.fix_cues(cues, tm)
                    try:
                        dst = video_asr.target(src)
                        video_asr.write_srt(cues, dst)
                        res["made"].append(str(dst))
                    except OSError as e:
                        res["failed"].append((name, str(e)[:200]))
            finally:
                if tm is not None:
                    tm.close()
            return res
        st, val = _job(mw, work, title, reads=list(todo))
        if st in ("busy", "err"):
            _done(mw, st, val, title)
            return None
        if st == "cancelled":
            res["cancelled"] = True
        _subs_refresh_many(mw, todo, res["made"])
    lines = [tr("만든 자막: {n}개").format(n=len(res["made"]))]
    if res["skipped"]:
        lines.append(tr("이미 자막이 있어 건너뜀: {n}개").format(n=len(res["skipped"])))
    if res["empty"]:
        lines.append(tr("말소리를 찾지 못함: {n}개").format(n=len(res["empty"])))
    if res["failed"]:
        lines.append(tr("만들지 못함: {n}개").format(n=len(res["failed"])))
        lines += ["  · %s — %s" % f for f in res["failed"][:5]]
    if res["cancelled"]:
        lines.append(tr("중간에 취소했습니다 — 그 앞까지 만든 자막은 남습니다."))
    box = QMessageBox(QMessageBox.Icon.Information, title, "\n".join(lines), parent=mw)
    box.setObjectName("videoSubsManyDone")
    modal_util.run_modal(box)
    mw.status.showMessage(lines[0], 8000)
    return res


def _subs_refresh_many(mw, srcs, made) -> None:
    """여럿 만든 뒤 — 보고 있는 동영상이 그 가운데 있으면 새 자막을 곧바로(§4.14)."""
    by = {str(Path(m).with_suffix("")).lower(): m for m in made}
    for s in srcs:
        m = by.get(str(Path(s).with_suffix("")).lower())
        if m:
            _subs_refresh(mw, s, m)
    try:
        if made:
            mw.bookmark_tree._sync_after_transfer(Path(made[0]).parent)   # 목록의 자막 표시(§4.14)가 새로 보이게
    except Exception:
        pass


def _subs_refresh(mw, src, made) -> None:
    """만든 자막을 보고 있는 동영상에 곧바로 — 옆 자막을 다시 읽고 새 파일을 고른다(켬은 기억, §4.14)."""
    from viewer.pathutil import norm_key
    for mv in getattr(mw, "_mv", None) or [getattr(mw, "main_view", None)]:
        pb = mv.__dict__.get("_polyvid") if mv is not None else None
        if pb is None or not pb.path or norm_key(str(pb.path)) != norm_key(str(src)):
            continue
        pb._subs_load()
        for i, (f, _c) in enumerate(pb._side_subs):
            if norm_key(str(f)) == norm_key(str(made)):
                pb.subs_choose(("file", i))
                break


def ui_contact_sheet(mw, srcs) -> Path | None:
    """§4.12 — 고른 동영상(들)의 접촉 시트 PDF(첫 동영상 이름으로)."""
    srcs = [str(p) for p in srcs if p]
    if not srcs:
        return None
    from viewer import video_fetch
    if not video_fetch.ensure_local(mw, srcs, tr("접촉 시트 PDF 만들기")):   # §4.7(261211-105): 클라우드 전용인 것만 묶어 한 번
        return None
    dst = sheet_target(srcs[0])
    st, val = _job(mw, lambda progress: contact_sheet(srcs, dst, progress=progress), tr("접촉 시트 PDF 만들기"), reads=list(srcs))
    _done(mw, st, val, tr("접촉 시트 PDF 를 만들었습니다"))
    return val if st == "ok" else None
# ── §4.21 크롭 — 영상 전체를 잘라 원본 대체(261211-166) ─────────────────────────────

def crop_box(w: int, h: int, margins) -> tuple:
    """보이는 크기 w×h · 여백 [위, 아래, 왼, 오른] % → ffmpeg crop (폭, 높이, x, y) — 모두 짝수(yuv420 은 홀수 크기를 못 쓴다)."""
    t, b, l, r = (max(0.0, float(v)) / 100.0 for v in margins)
    x = int(round(w * l)) // 2 * 2
    y = int(round(h * t)) // 2 * 2
    cw = int(round(w * (1.0 - l - r))) // 2 * 2
    ch = int(round(h * (1.0 - t - b))) // 2 * 2
    cw = max(CROP_MIN_PX, min(cw, (w - x) // 2 * 2))
    ch = max(CROP_MIN_PX, min(ch, (h - y) // 2 * 2))
    return cw, ch, x, y

def crop_args(src, box, tmp) -> list:
    """다시 압축 인자 — 회전 메타는 ffmpeg 가 먼저 세운다(보이는 방향의 자리 그대로), 소리·글 자막은 복사, 정보 묶음 유지."""
    from viewer.video_io import _ffmpeg
    cw, ch, x, y = box
    ext = Path(str(src)).suffix.lower()
    args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(src),
            "-map", "0:v:0", "-map", "0:a?", "-map", "0:s?", "-vf", "crop=%d:%d:%d:%d" % (cw, ch, x, y)]
    if ext == ".webm":
        args += ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0"]
    else:
        args += ["-c:v", "libx264", "-crf", str(CROP_CRF), "-preset", "medium", "-pix_fmt", "yuv420p"]
    args += ["-c:a", "copy", "-c:s", "copy", "-map_metadata", "0"]
    if ext in _MP4_FAMILY:
        args += ["-movflags", "+faststart+use_metadata_tags"]
    args.append(str(tmp))
    return args

def crop_replace(src, box, progress=None, duration_s: float = 0.0):
    """§4.21 — 잘라 다시 압축한 것을 같은 폴더 임시 이름에 다 쓰고 크기를 확인한 뒤, 원본은 백업 자리(`_원본`, `photo_backup`)로 옮기고
    그 자리에 넣는다. 취소면 None(원본 그대로). 바꿔 넣기가 실패하면 원본을 제자리로. 배경에서만 부른다. 돌려줌 = (경로, 백업)."""
    from viewer import photo_backup, video_io
    from viewer.video_io import _dec
    src = Path(str(src))
    tmp = src.with_name("~" + src.stem + ".polypdf-tmp" + src.suffix)
    limit = max(CROP_TIMEOUT_MIN_S, float(duration_s or 0) * CROP_TIMEOUT_PER_S)
    try:
        r = _popen(crop_args(src, box, tmp), progress, timeout=limit)
        if r is None:
            return None
        code, _out, err = r
        if code != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise OSError(_dec(err).strip()[:300] or "ffmpeg %s" % code)
        vi = video_io.probe(tmp)                       # 다 썼는지 열어 확인 — 그 전에는 원본을 건드리지 않는다
        if (vi.width, vi.height) != (box[0], box[1]):
            raise OSError("verify %dx%d" % (vi.width, vi.height))
        bk = photo_backup.move_to_backup(str(src), src.name)
        try:
            os.replace(str(tmp), str(src))
        except Exception:
            photo_backup.restore(bk, str(src))
            raise
        return str(src), bk
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass

def _crop_dialog_class():
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout
    from viewer.widgets.crop_dialog import CropCanvas

    class VideoCropDialog(QDialog):
        """§4.21 — 한 장면 위에 자를 틀(네 변·안쪽 끌기, 사진·쪽 크롭과 같은 `CropCanvas`) · 결과 크기 · 다시 압축 안내."""

        def __init__(self, parent, img, w: int, h: int, name: str):
            super().__init__(parent)
            self.setObjectName("videoCrop")
            self.setWindowTitle(tr("동영상 크롭: {name}").format(name=name))
            self.w, self.h = int(w), int(h)
            lay = QVBoxLayout(self)
            self.canvas = CropCanvas(self)
            self.canvas.setObjectName("videoCropCanvas")
            self.canvas.setMinimumSize(560, 360)
            self.canvas.set_image(img)
            self.canvas.set_margins([0.0, 0.0, 0.0, 0.0])
            self.canvas.marginsDragged.connect(self._dragged)
            lay.addWidget(self.canvas, 1)
            self.lbl_size = QLabel(self)
            self.lbl_size.setObjectName("videoCropSize")
            lay.addWidget(self.lbl_size)
            note = QLabel(tr("영상 전체(모든 장면)를 이 틀로 자릅니다. 다시 압축하므로 길이에 따라 시간이 걸립니다.\n"
                             "자른 파일이 원본 자리에 들어가고, 원본은 같은 폴더의 '_원본' 폴더로 옮깁니다."), self)
            note.setWordWrap(True)
            note.setObjectName("videoCropNote")
            lay.addWidget(note)
            bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
            self.btn_ok = bb.button(QDialogButtonBox.StandardButton.Ok)
            self.btn_ok.setText(tr("크롭"))
            bb.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("취소"))
            bb.accepted.connect(self.accept)
            bb.rejected.connect(self.reject)
            lay.addWidget(bb)
            self.resize(760, 600)
            self._dragged(self.canvas._m)

        def margins(self) -> list:
            return list(self.canvas._m)

        def set_margins(self, m) -> None:
            self.canvas.set_margins(list(m))
            self._dragged(m)

        def _dragged(self, m) -> None:
            self.canvas._m = list(m)
            cw, ch, _x, _y = crop_box(self.w, self.h, m)
            same = not any(float(v) > 0 for v in m)
            self.lbl_size.setText(tr("{w}×{h} → {cw}×{ch}").format(w=self.w, h=self.h, cw=cw, ch=ch))
            self.btn_ok.setEnabled(not same)
            self.canvas.update()

    return VideoCropDialog

def _crop_meta(mw, src, box, w: int, h: int) -> None:
    """§4.21(261211-177) — 크롭이 성공한 동영상의 사이드카(경로 열쇠, 처음 화면 기준): 슬라이드쇼 보기 크롭은 지우고,
    전체 화면에서 남긴 필기·개체는 보이던 자리 그대로 잘린 화면으로 옮긴다(사진 다듬기 `_photo_tune_meta` 와 같은 계산).
    보기 회전은 화소에 들어가지 않아 그대로."""
    from viewer import photo_crop
    src = str(src)
    try:
        st = mw._meta_store_for(src)
        if st is None:
            return
        cw, ch, x, y = box
        boxv = (x / w, y / h, (x + cw) / w, (y + ch) / h)
        hit = st.reset_crop(src)
        for get, put, fn in ((st.get_drawings, st.set_drawings, photo_crop.map_strokes), (st.get_images, st.set_images, photo_crop.map_images)):
            items = get(src, 0)
            if items:
                put(src, 0, fn(items, boxv))
                hit = True
        if hit:
            st.save()
    except Exception:
        pass


def ui_crop(mw, src) -> str | None:
    """§4.21 동영상 메뉴 '크롭' — 장면 하나를 배경에서 읽어 틀을 고르고, 다시 압축해 원본 자리에(원본은 `_원본`). 원본을 바꾸는 사진 작업 잠금을 같이 쓴다."""
    from PyQt6.QtGui import QImage
    from PyQt6.QtWidgets import QMessageBox
    from viewer import modal_util, video_fetch, video_io
    if not video_fetch.ensure_local(mw, [src], tr("크롭")):
        return None
    if not mw._photo_orig_free():
        return None
    at = _position_s(mw, src)
    got = {}

    def read(progress):
        progress(0, 1, tr("장면 읽는 중…"))
        got["vi"] = video_io.probe(src)
        got["jpg"] = frame_jpeg(src, at)
        return True
    st, val = _job(mw, read, tr("크롭"), cancellable=False)
    if st != "ok":
        _done(mw, st, val, tr("크롭"))
        return None
    vi = got["vi"]
    img = QImage.fromData(got["jpg"])
    w, h = (img.width(), img.height()) if not img.isNull() else (vi.width, vi.height)
    if w < CROP_MIN_PX * 2 or h < CROP_MIN_PX * 2:
        QMessageBox.information(mw, tr("크롭"), tr("너무 작은 동영상이라 자를 수 없습니다."))
        return None
    dlg = _crop_dialog_class()(mw, img, w, h, Path(str(src)).name)
    if modal_util.run_modal(dlg) != dlg.DialogCode.Accepted:
        return None
    box = crop_box(w, h, dlg.margins())
    if not mw._photo_orig_lock():
        return None
    mw._photo_sync_backup_dir()
    mw._close_main_view_doc()                        # 재생기·포스터가 쥔 원본을 놓는다(§4.4 R3 한 길)
    out = {}
    try:
        def job(progress):
            out["r"] = crop_replace(src, box, lambda: progress(0, 1, tr("크롭하는 중(다시 압축): {name}").format(name=Path(str(src)).name)),
                                    vi.duration_s)
        res = mw._run_merge_job(job, tr("크롭"), cancellable=True, counts=False, lower=False)
    finally:
        mw._photo_orig_busy = False
    ok = res.get("err") is None and not res.get("cancelled") and not res.get("busy") and out.get("r")
    if ok:
        _crop_meta(mw, src, box, w, h)               # 261211-177: 처음 화면 기준 값 — 잘린 파일에 그대로 두면 두 번 잘리고 어긋난다
    try:
        mw._photo_tune_refresh(str(src))             # 썸네일 줄 — 같은 이름으로 바뀐 파일
    except Exception:
        pass
    mw._on_bookmark_activated(str(src), 0)           # 본문에 다시(놓았던 것 — 잘랐든 아니든)
    if res.get("err") is not None:
        QMessageBox.warning(mw, tr("크롭"), tr("자르지 못했습니다(원본은 그대로): {e}").format(e=res["err"]))
        return None
    if not ok:
        mw.status.showMessage(tr("취소했습니다."), 4000)
        return None
    mw.status.showMessage(tr("크롭했습니다 — {w}×{h}, 원본은 '_원본' 폴더에").format(w=box[0], h=box[1]), 8000)
    return out["r"][0]
