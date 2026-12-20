"""동영상 보기(PolyVid) 바탕 — 확장자 표·정보 읽기·포스터·라이브 포토 짝 (동영상 보기 SOT §4.1·§4.3·§4.6·§4.8, 261211-103 P0).

- 새 라이브러리를 들이지 않는다(SOT §9 V6): 정보·포스터는 이미 동봉된 `ffmpeg.exe`(녹화용, `recorder.find_ffmpeg`)를
  자식 프로세스로 부른다. 재생은 Qt 멀티미디어(FFmpeg 백엔드)가 따로 한다(P2).
- **배경에서만 부른다** — `probe`·`poster` 는 자식 프로세스를 기다린다(파이썬은 기다리는 동안 GIL 을 놓는다, SOT §6.1).
- **클라우드 전용 파일은 읽지 않는다**(SOT §4.3·§4.7): `allow_download` 가 거짓이면 `VideoCloudOnly` 를 내고 ffmpeg 를 부르지 않는다 —
  읽으면 iCloud·OneDrive 가 파일을 통째로 내려받는다(사진 보기 SOT §4.37 과 같은 규칙).
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from viewer.i18n import tr      # 261211-112: 화면(실패 창)에 그대로 보이는 오류 글 — i18n 은 Qt 없이 읽기만

# SOT §4.1: 동영상 확장자 표는 이것 하나 — 하이퍼링크 겹(media_overlay.VIDEO_EXT)도 이 표를 쓴다
VIDEO_EXTS = frozenset({".mov", ".mp4", ".m4v", ".3gp", ".mkv", ".webm", ".avi", ".wmv",
                        ".mpg", ".mpeg", ".mts", ".m2ts"})
LIVE_PHOTO_EXTS = frozenset({".heic", ".heif", ".jpg", ".jpeg"})   # §4.8 라이브 포토의 사진 쪽
LIVE_VIDEO_EXTS = frozenset({".mov"})                              # §4.8 라이브 포토의 동영상 쪽

POSTER_BOX = 512          # §4.3 포스터 긴 변(px) — 썸네일·본문 첫 그림. 본문 원본 해상도는 재생기가 그린다
POSTER_AT_S = 0.5         # §4.3 포스터 자리(초) — 더 짧은 동영상은 첫 프레임
FF_TIMEOUT_S = 20         # §4.3·§6.1 ffmpeg 한 번의 시간 제한 — 넘기면 죽이고 실패
CREATE_NO_WINDOW = 0x08000000
FF_FLAGS = (CREATE_NO_WINDOW | 0x00004000) if os.name == "nt" else 0   # 261211-183(동영상 보기 SOT §6.1): 배경 ffmpeg 는 낮은 우선순위(BELOW_NORMAL) — 다른 프로그램·타이핑이 먼저
HDR_TRANSFERS = ("arib-std-b67", "smpte2084")   # HLG · PQ


class VideoCloudOnly(OSError):
    """클라우드에만 있어 읽지 않은 동영상(§4.3) — 부르는 쪽은 자리표시를 그린다."""


class VideoToolMissing(RuntimeError):
    """`ffmpeg.exe` 가 없는 빌드(SOT §10 R2) — 부르는 쪽은 자리표시·Qt 메타데이터로 물러선다."""


@dataclass
class VideoInfo:
    duration_s: float = 0.0
    width: int = 0            # 보이는 가로(회전 반영)
    height: int = 0           # 보이는 세로(회전 반영)
    rotation: int = 0         # 시계 방향으로 돌려 보일 각도(0·90·180·270)
    vcodec: str = ""          # 'h264'·'hevc'·'prores' …
    fps: float = 0.0
    hdr: bool = False
    bit10: bool = False
    acodec: str = ""
    created: str = ""         # 촬영 시각 — 'YYYY-MM-DD HH:MM:SS'(creationdate 현지 시각 우선, 없으면 creation_time UTC)
    make: str = ""
    model: str = ""
    lat: float | None = None
    lon: float | None = None
    alt: float | None = None
    content_id: str = ""      # 라이브 포토 짝 열쇠(com.apple.quicktime.content.identifier)
    tags: dict = field(default_factory=dict)


def is_video(path) -> bool:
    """§4.2·§4.9: 사진 전용 기능을 끄는 판정은 이것 하나."""
    return Path(str(path)).suffix.lower() in VIDEO_EXTS


def video_on(pic) -> bool:
    """§4.1 사진 모드에서 동영상도 보기 — 환경설정 `picture.video_on`(값이 없으면 켬). `pic` 은 prefs 의 picture 묶음."""
    pic = pic if isinstance(pic, dict) else {}
    return bool(pic.get("video_on", True))


def pix_exts(video: bool) -> frozenset:
    """§4.1 사진 모드가 보이는 파일의 확장자 — 그림 표 + (켰으면) 동영상 표. 그림 전용 작업은 `image_page.PHOTO_EXTS` 그대로."""
    from viewer.image_page import PHOTO_EXTS
    return frozenset(PHOTO_EXTS) | VIDEO_EXTS if video else frozenset(PHOTO_EXTS)


def find_ffmpeg() -> str:
    from viewer.recorder import find_ffmpeg as _find
    return _find()


_FETCHED: dict = {}       # §4.7(261211-105) 이 세션에 `video_fetch` 로 받은 파일(경로·크기) — 속성이 늦게 바뀌어도 로컬로 본다
FETCHED_KEEP = 512        # 261211-112(응답성 SOT §9.2): 상한 — 넘으면 오래된 것부터


def _fetched_key(path, st):
    return (os.path.normcase(os.path.abspath(str(path))), st.st_size)


def mark_fetched(path) -> None:
    """§4.7 다 받은 파일 — 이 세션 동안 클라우드 전용으로 보지 않는다(다시 묻지 않음)."""
    try:
        _FETCHED[_fetched_key(path, os.stat(str(path)))] = True
        while len(_FETCHED) > FETCHED_KEEP:
            _FETCHED.pop(next(iter(_FETCHED)))
    except OSError:
        pass


def _cloud_only(path) -> bool:
    from viewer.photo_io import cloud_only
    try:
        st = os.stat(str(path))
    except OSError:
        return False
    return cloud_only(st) and _fetched_key(path, st) not in _FETCHED


def is_cloud(path) -> bool:
    """§4.7 클라우드 전용(받은 것은 빼고) — 재생기·편집 앞 판정은 이것 하나."""
    return _cloud_only(path)


def _guard(path, allow_download: bool) -> None:
    if not allow_download and _cloud_only(path):
        raise VideoCloudOnly(str(path))


def _ffmpeg() -> str:
    ff = find_ffmpeg()
    if not ff:
        raise VideoToolMissing("ffmpeg.exe")
    return ff


PIPE_STALL_S = 90.0      # 261211-145 C4: ffmpeg 가 이만큼 아무것도 내지 않으면 멈춘 것으로 보고 죽인다(장면 감지·음성 인식 소리 읽기)


class VideoStalled(RuntimeError):
    """ffmpeg 가 `PIPE_STALL_S` 동안 아무것도 내지 않았다."""


def pipe_items(p, stream, cancelled=None, size=None, stall_s=None):
    """`stream`(p 의 stdout·stderr)을 읽는 쪽 스레드가 따로 읽고, 여기서는 0.2초마다 취소·멈춤을 본다(261211-145 C4 —
    종전에는 읽기에서 막히면 취소도 멈춤도 못 봤다). `size` 가 있으면 그 바이트씩, 없으면 줄씩 낸다.
    `cancelled()` 가 참이면 ffmpeg 를 죽이고 None 을 한 번 낸 뒤 끝. 멈추면 죽이고 `VideoStalled`."""
    import queue
    import threading
    import time
    q = queue.Queue(maxsize=8)
    stop = threading.Event()

    def put(b):
        """넣기 — 읽는 쪽이 끝났으면(stop) 버리고 그만(261211-150 C2: 종전 가득 찬 큐에서 영원히 막혀 스레드·덩이가 남았다)."""
        while not stop.is_set():
            try:
                q.put(b, timeout=0.2)
                return True
            except queue.Full:
                continue
        return False

    def pump():
        b = b""
        try:
            while not stop.is_set():
                b = stream.read(size) if size else stream.readline()
                if not b or not put(b):
                    break
        except (OSError, ValueError):
            pass
        finally:
            put(b"")
    threading.Thread(target=pump, name="polyvid-pipe", daemon=True).start()
    stall = PIPE_STALL_S if stall_s is None else stall_s
    last = time.monotonic()
    done = False
    try:
        while True:
            if cancelled is not None and cancelled():
                yield None
                return
            try:
                b = q.get(timeout=0.2)
            except queue.Empty:
                if time.monotonic() - last > stall:
                    raise VideoStalled("ffmpeg")
                continue
            if not b:
                done = True
                return
            last = time.monotonic()
            yield b
    finally:
        # 끝까지 읽지 않고 끝남(취소·멈춤·읽는 쪽 예외·중간에 그만) — ffmpeg 를 죽이고, 읽는 스레드를 놓아 주고, 쥔 덩이를 버린다(C2)
        stop.set()
        if not done and p.poll() is None:
            p.kill()
        try:
            while True:
                q.get_nowait()
        except queue.Empty:
            pass


def _run(args, timeout=FF_TIMEOUT_S):
    """자식 프로세스 한 번 — 시간 제한을 넘기면 죽인다(subprocess.run 이 kill 한다)."""
    return subprocess.run(args, capture_output=True, timeout=timeout,
                          creationflags=FF_FLAGS)


def _dec(b: bytes) -> str:
    try:
        return (b or b"").decode("utf-8")
    except UnicodeDecodeError:
        return (b or b"").decode("cp949", errors="replace")


# ── 해석(순수 — 검사가 출력 글자로 잰다) ──────────────────────────────────────────

_ISO6709 = re.compile(r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)?")


def parse_iso6709(s: str):
    """'+37.5665+126.9780+038.000/' → (37.5665, 126.978, 38.0). 못 읽으면 None."""
    m = _ISO6709.match((s or "").strip())
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon, (float(m.group(3)) if m.group(3) else None)


def parse_ffmetadata(text: str) -> dict:
    """`-f ffmetadata` 출력(';FFMETADATA1' + key=value) → 머리(전역) 태그 dict. [STREAM]·[CHAPTER] 절은 넣지 않는다."""
    out = {}
    for ln in (text or "").splitlines():
        if ln.startswith("["):
            break
        if not ln or ln.startswith(";") or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        out[k.strip().lower()] = v.replace("\\=", "=").replace("\\;", ";").replace("\\#", "#").strip()
    return out


def _norm_when(s: str) -> str:
    """'2026-12-01T10:20:30+0900' · '2026-12-01T01:20:30.000000Z' → '2026-12-01 10:20:30'(적힌 시각 그대로)."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})", (s or "").strip())
    return "%s-%s-%s %s:%s:%s" % m.groups() if m else ""


def parse_probe(stderr: str, ffmeta: str = "") -> VideoInfo:
    """`ffmpeg -hide_banner -i <파일> -f ffmetadata -` 의 stderr(길이·흐름) + stdout(태그) → VideoInfo."""
    info = VideoInfo()
    err = stderr or ""
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        info.duration_s = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    lines = err.splitlines()
    vi = next((i for i, ln in enumerate(lines) if re.search(r"Stream #\d+:\d+.*: Video: ", ln)
               and "attached pic" not in ln), -1)
    if vi >= 0:
        v = lines[vi]
        m = re.search(r"Video: (\w+)", v)
        info.vcodec = m.group(1).lower() if m else ""
        m = re.search(r",\s*(\d{2,5})x(\d{2,5})[\s,\[]", v + " ")
        w, h = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        m = re.search(r"([\d.]+)\s*fps", v)
        info.fps = float(m.group(1)) if m else 0.0
        pix = re.search(r"Video: [^,]+,\s*([a-z0-9_]+)(?:\(([^)]*)\))?", v)
        if pix:
            info.bit10 = bool(re.search(r"(p010|10le|10be|p210|12le)", pix.group(1)))
            info.hdr = any(t in (pix.group(2) or "") for t in HDR_TRANSFERS)
        info.hdr = info.hdr or any(t in v for t in HDR_TRANSFERS)
        # 회전: 흐름 아래 'displaymatrix: rotation of -90.00 degrees' (반시계가 +) — 그 흐름 블록 안만 본다
        rot = 0.0
        for ln in lines[vi + 1:]:
            if re.search(r"Stream #\d+:\d+", ln):
                break
            m = re.search(r"rotation of (-?[\d.]+) degrees", ln)
            if m:
                rot = float(m.group(1))
                break
        info.rotation = int(round(-rot)) % 360
        if info.rotation in (90, 270):
            w, h = h, w
        info.width, info.height = w, h
    m = re.search(r"Stream #\d+:\d+.*: Audio: (\w+)", err)
    info.acodec = m.group(1).lower() if m else ""
    tags = parse_ffmetadata(ffmeta)
    info.tags = tags
    created = tags.get("com.apple.quicktime.creationdate", "")
    if not created:
        m = re.search(r"^\s*creation_time\s*:\s*(\S+)", err, re.M)
        created = m.group(1) if m else ""
    info.created = _norm_when(created)
    info.make = tags.get("com.apple.quicktime.make", "") or tags.get("make", "")
    info.model = tags.get("com.apple.quicktime.model", "") or tags.get("model", "")
    loc = parse_iso6709(tags.get("com.apple.quicktime.location.iso6709", "") or tags.get("location", ""))
    if loc:
        info.lat, info.lon, info.alt = loc
    info.content_id = tags.get("com.apple.quicktime.content.identifier", "")
    return info


# ── 파일을 읽는 길(배경에서만) ─────────────────────────────────────────────────

def probe(path, allow_download: bool = False) -> VideoInfo:
    """동영상 정보(§4.6). 클라우드 전용이면 VideoCloudOnly, ffmpeg 가 없으면 VideoToolMissing."""
    _guard(path, allow_download)
    r = _run([_ffmpeg(), "-hide_banner", "-nostdin", "-i", str(path), "-f", "ffmetadata", "-"])
    info = parse_probe(_dec(r.stderr), _dec(r.stdout))
    if not info.vcodec and not info.duration_s:
        raise OSError(tr("동영상으로 읽지 못함: {name}").format(name=Path(str(path)).name))   # 261211-112: 실패 창에 그대로 — 번역
    return info


def poster(path, box: int = POSTER_BOX, at_s: float | None = None, allow_download: bool = False) -> bytes:
    """포스터 한 장(§4.3) — JPEG 바이트, 긴 변 ≤ box, 회전 반영(ffmpeg 자동). 못 만들면 OSError."""
    _guard(path, allow_download)
    ff = _ffmpeg()
    at = POSTER_AT_S if at_s is None else max(0.0, float(at_s))
    # 원본보다 크게 키우지 않는다 — 'decrease' 만으로는 작은 동영상이 box 까지 커진다(본문 포스터가 흐려짐)
    vf = "scale='min(iw,%d)':'min(ih,%d)':force_original_aspect_ratio=decrease" % (box, box)
    base = [ff, "-hide_banner", "-nostdin", "-loglevel", "error"]
    tail = ["-frames:v", "1", "-vf", vf, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"]
    r = _run(base + ["-ss", "%.3f" % at, "-i", str(path)] + tail)
    if not r.stdout and at > 0:          # 그 자리보다 짧은 동영상 — 첫 프레임
        r = _run(base + ["-i", str(path)] + tail)
    if not r.stdout:
        raise OSError(tr("포스터를 만들지 못함: {err}").format(err=_dec(r.stderr)[-200:]))
    return r.stdout


SCRUB_MAX = 100           # §4.13(P6) 탐색바 미리보기 띠 장수 상한(메모리 §6.2)
SCRUB_BOX = 160           # 띠 한 장 긴 변(px)
SCRUB_STEP_MIN = 1.0      # 띠 간격 하한(초) — 짧은 동영상도 1초보다 촘촘히 뽑지 않는다


def scrub_step(dur_s, n: int = SCRUB_MAX) -> float:
    """띠 간격(초) — 길이 / n, 하한 `SCRUB_STEP_MIN`. 장 i 는 시각 i × 간격 부근."""
    return max(SCRUB_STEP_MIN, float(dur_s or 0.0) / max(1, int(n)))


def split_jpegs(blob: bytes) -> list:
    """mjpeg 묶음 출력(SOI…EOI 이어 붙음)을 장마다 나눈다 — 압축 자료 안의 FF 는 FF00 으로 채워져 EOI 가 끼지 않는다."""
    out, i = [], 0
    while True:
        a = blob.find(b"\xff\xd8", i)
        if a < 0:
            break
        b = blob.find(b"\xff\xd9", a + 2)
        if b < 0:
            break
        out.append(blob[a:b + 2])
        i = b + 2
    return out


def scrub_frames(path, dur_s, box: int = SCRUB_BOX, n: int = SCRUB_MAX, on_proc=None):
    """§4.13(P6) 탐색바 미리보기 띠 — (간격 초, [JPEG…] ≤ n). ffmpeg 한 번: 키프레임만 풀어(`-skip_frame nokey`) `fps=1/간격`.
    클라우드 전용이면 VideoCloudOnly(내려받지 않음). `on_proc(Popen)` — 부르는 쪽이 넘기면 죽일 수 있게. 시간 제한 `FF_TIMEOUT_S` × 6."""
    _guard(path, False)
    ff = _ffmpeg()
    step = scrub_step(dur_s, n)
    vf = "fps=1/%.3f,scale='min(iw,%d)':'min(ih,%d)':force_original_aspect_ratio=decrease" % (step, box, box)
    args = [ff, "-hide_banner", "-nostdin", "-loglevel", "error", "-skip_frame", "nokey", "-i", str(path),
            "-an", "-sn", "-vf", vf, "-frames:v", str(int(n)), "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "5", "-"]
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                         creationflags=FF_FLAGS)
    if on_proc is not None:
        on_proc(p)
    try:
        out, _ = p.communicate(timeout=FF_TIMEOUT_S * 6)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        raise OSError(tr("미리보기 띠를 만드는 시간이 넘었습니다"))
    return step, split_jpegs(out or b"")[:int(n)]


SUB_EXTS = (".srt", ".vtt", ".smi", ".sami", ".ass", ".ssa")   # §4.14(P7) 옆 자막 파일 — .smi·.ass 는 261211-110
SUB_MAX_BYTES = 2_000_000
_SUB_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})")
_SUB_TAG = re.compile(r"<[^>]*>|\{\\[^}]*\}")


def _sub_ms(h, m, s, f) -> int:
    return ((int(h or 0) * 60 + int(m)) * 60 + int(s)) * 1000 + int((f + "00")[:3])


def parse_subs(text: str) -> list:
    """SRT·WebVTT 글 → [(시작 ms, 끝 ms, 글)] 시작 순. 번호·머리·꾸밈 태그(<i>·{\\an8})는 뺀다."""
    out = []
    blocks = re.split(r"\r?\n\s*\r?\n", (text or "").lstrip("\ufeff"))
    for b in blocks:
        lines = [l.rstrip() for l in b.strip().splitlines()]
        for k, l in enumerate(lines):
            m = _SUB_TIME.search(l)
            if m:
                g = m.groups()
                a, z = _sub_ms(*g[:4]), _sub_ms(*g[4:])
                body = "\n".join(_SUB_TAG.sub("", x).strip() for x in lines[k + 1:]).strip()
                if body and z > a:
                    out.append((a, z, body))
                break
    out.sort(key=lambda c: c[0])
    return out


def sub_at(cues: list, ms: int) -> str:
    """그 시각에 보일 자막 글(없으면 '') — 시작 순 목록에서 이분 탐색."""
    import bisect
    i = bisect.bisect_right([c[0] for c in cues], int(ms)) - 1 if cues else -1
    while i >= 0:
        a, z, t = cues[i]
        if a <= ms < z:
            return t
        if z <= ms:
            return ""
        i -= 1
    return ""


def _sub_names(folder) -> list:
    """폴더의 자막 파일 이름(한 번 훑음) — 읽을 수 없으면 None."""
    try:
        return [e.name for e in os.scandir(folder) if e.name.lower().endswith(SUB_EXTS) and e.is_file()]
    except OSError:
        return None


def _match_subs(p: Path, names) -> list:
    stem = p.stem.lower()
    out = []
    for n in names:
        low = n.lower()
        core = low[:low.rfind(".")]
        if core == stem or (core.startswith(stem + ".") and "." not in core[len(stem) + 1:]):
            out.append(str(p.parent / n))
    return sorted(out, key=lambda x: (Path(x).stem.lower() != stem, x.lower()))


def find_subs(path) -> list:
    """같은 폴더 옆 자막 — `<이름>.srt`·`<이름>.<언어>.srt`·`.vtt`(이름 차례, 꼭 맞는 이름 먼저)."""
    p = Path(str(path))
    names = _sub_names(p.parent)
    return _match_subs(p, names) if names is not None else []


def subs_owners(paths) -> list:
    """옆 자막 파일이 있는 동영상들(주어진 차례) — 폴더마다 **한 번만** 훑는다(261211-145 C5 — 종전 동영상마다 폴더를 훑었다).
    배경에서 부른다."""
    seen = {}
    out = []
    for s in paths:
        p = Path(str(s))
        key = str(p.parent).lower()
        if key not in seen:
            seen[key] = _sub_names(p.parent) or []
        if _match_subs(p, seen[key]):
            out.append(s)
    return out


_SMI_SYNC = re.compile(r"<\s*sync\b[^>]*?\bstart\s*=\s*[\"']?(\d+)[^>]*>", re.I)
_SMI_P = re.compile(r"<\s*p\b[^>]*?\bclass\s*=\s*[\"']?([\w-]+)[^>]*>", re.I)
_SMI_BR = re.compile(r"<\s*br\s*/?\s*>", re.I)
_ASS_OVR = re.compile(r"\{[^}]*\}")


def _smi_text(seg: str) -> str:
    import html
    t = _SMI_BR.sub("\n", seg)
    t = re.sub(r"<[^>]*>", "", t)
    t = html.unescape(t).replace("\xa0", " ")
    return "\n".join(l.strip() for l in t.splitlines() if l.strip())


def parse_smi(text: str) -> list:
    """261211-110 SAMI(.smi) → [(시작 ms, 끝 ms, 글)]. `<SYNC Start=ms>` 마다 글, 빈 글(&nbsp;)이면 앞 글이 끝난다.
    언어 줄(`<P Class=KRCC>` 등)이 여럿이면 KR·KO 가 든 것, 없으면 처음 나온 것 하나만."""
    text = text or ""
    marks = [(int(m.group(1)), m.end(), m.start()) for m in _SMI_SYNC.finditer(text)]
    if not marks:
        return []
    classes = []
    for m in _SMI_P.finditer(text):
        c = m.group(1).upper()
        if c not in classes:
            classes.append(c)
    pick = next((c for c in classes if "KR" in c or "KO" in c), classes[0] if classes else None)
    segs = []
    for k, (ms, end, _s) in enumerate(marks):
        stop = marks[k + 1][2] if k + 1 < len(marks) else len(text)
        seg = text[end:stop]
        if pick is not None and len(classes) > 1:
            parts = re.split(r"(?=<\s*p\b)", seg, flags=re.I)
            seg = "".join(p for p in parts if (m := _SMI_P.match(p)) and m.group(1).upper() == pick)
        segs.append((ms, _smi_text(seg)))
    out = []
    for k, (ms, body) in enumerate(segs):
        if not body:
            continue
        z = segs[k + 1][0] if k + 1 < len(segs) else ms + 5000
        if z > ms:
            out.append((ms, z, body))
    out.sort(key=lambda c: c[0])
    return out


def _ass_ms(t: str) -> int | None:
    m = re.match(r"\s*(\d+):(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?\s*$", t or "")
    if not m:
        return None
    return _sub_ms(m.group(1), m.group(2), m.group(3), m.group(4) or "0")      # ASS 는 1/100초 '50' → 500 ms


def parse_ass(text: str) -> list:
    """261211-110 ASS·SSA → [(시작 ms, 끝 ms, 글)]. [Events] 의 Format·Dialogue 줄만 — 꾸밈 {\\…} 은 빼고 \\N 은 줄바꿈."""
    out, fmt, ev = [], None, False
    for line in (text or "").lstrip("﻿").splitlines():
        s = line.strip()
        if s.startswith("["):
            ev = s.lower() == "[events]"
            continue
        if not ev:
            continue
        if s.lower().startswith("format:"):
            fmt = [f.strip().lower() for f in s[7:].split(",")]
            continue
        if not s.lower().startswith("dialogue:") or not fmt or "text" not in fmt:
            continue
        vals = s[9:].split(",", len(fmt) - 1)
        if len(vals) < len(fmt):
            continue
        d = dict(zip(fmt, vals))
        a, z = _ass_ms(d.get("start", "")), _ass_ms(d.get("end", ""))
        body = _ASS_OVR.sub("", d.get("text", "")).replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
        body = "\n".join(l.strip() for l in body.splitlines() if l.strip())
        if a is not None and z is not None and z > a and body:
            out.append((a, z, body))
    out.sort(key=lambda c: c[0])
    return out


def decode_subs(raw: bytes) -> str:
    """자막 바이트 → 글: BOM(UTF-16·UTF-8)을 먼저 보고, 아니면 UTF-8, 그래도 안 되면 CP949(261211-110 — SAMI 는 UTF-16 도 흔하다)."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp949", errors="replace")


def read_subs(path) -> list:
    """옆 자막 파일 읽기 — 형식은 확장자로(.smi·.sami → SAMI, .ass·.ssa → ASS, 그 밖 SRT·WebVTT). 2 MB 넘으면 읽지 않는다."""
    try:
        if os.path.getsize(path) > SUB_MAX_BYTES:
            return []
        raw = open(path, "rb").read()
    except OSError:
        return []
    text = decode_subs(raw)
    low = str(path).lower()
    if low.endswith((".smi", ".sami")):
        return parse_smi(text)
    if low.endswith((".ass", ".ssa")):
        return parse_ass(text)
    return parse_subs(text)


_SUB_DIRS: dict = {}


def has_subs(path, scan: bool = True) -> bool:
    """261211-110 목록 표시용 — 같은 이름 자막이 있나. 폴더마다 한 번 훑고 폴더 수정 시각이 바뀔 때만 다시(썸네일 일꾼이 부른다).
    `scan=False`(261211-112 — 메인에서 부를 때): 폴더를 훑지 않고 들고 있는 것만 본다(처음 보는 폴더면 False)."""
    p = Path(str(path))
    d = str(p.parent)
    try:
        mt = os.stat(d).st_mtime_ns
    except OSError:
        return False
    hit = _SUB_DIRS.get(d)
    if (hit is None or hit[0] != mt) and not scan:
        return bool(hit) and p.stem.lower() in hit[1]
    if hit is None or hit[0] != mt:
        cores = set()
        try:
            for e in os.scandir(d):
                low = e.name.lower()
                if low.endswith(SUB_EXTS):
                    core = low[:low.rfind(".")]
                    cores.add(core)
                    if "." in core:
                        cores.add(core[:core.rfind(".")])
        except OSError:
            pass
        hit = (mt, cores)
        if len(_SUB_DIRS) > 64:
            _SUB_DIRS.clear()
        _SUB_DIRS[d] = hit
    return p.stem.lower() in hit[1]


FILTERS = ("all", "photo", "video")   # §4.1 목록 거름 — 키 `picture.video_filter`


def index_info(vi: "VideoInfo", path=None) -> dict:
    """§4.6(P4) 사진 정보 색인·머리 자동 태그가 받는 꼴(`photo_io.photo_info` 와 같은 열쇠)로 — 색인 행·`photo_tags.meta_tags` 가
    사진과 한 길로 쓴다. 촬영 시각은 `created`(현지 'YYYY-MM-DD HH:MM:SS'), 장비는 make·model, 위치는 (위도, 경도)."""
    make, model = (vi.make or "").strip(), (vi.model or "").strip()
    gps = (round(vi.lat, 6), round(vi.lon, 6)) if vi.lat is not None and vi.lon is not None else None
    ext = Path(str(path)).suffix.lstrip(".").upper() if path else ""
    return {"taken": vi.created or "", "width": int(vi.width or 0), "height": int(vi.height or 0),
            "camera": " ".join(x for x in (make, model) if x), "exif": {"Make": make, "Model": model} if model else {},
            "gps": gps, "format": ext, "duration": float(vi.duration_s or 0.0), "video": True}


def group_live(paths, mode: str = "all"):
    """§4.1·§4.8(P3) 사진 모드 목록 거름 + 라이브 포토 묶기 — 경로 목록(디스크를 읽지 않는다, 메인에서 수천 개도 한 번 훑기).
    돌려주는 것: (보일 경로 목록 — 들어온 차례 그대로, {사진 경로: 짝 동영상 경로}).
    - 짝 = 같은 폴더·같은 줄기(대소문자 무시)의 사진(`LIVE_PHOTO_EXTS`)과 `.mov` — 이름만 본다(파일을 열어 `content.identifier` 를
      맞춰 보지 않는다: 목록 때 파일마다 열면 느리고 클라우드 전용 파일을 내려받게 한다, §4.3).
    - `all`: 짝 동영상은 목록에서 빼고 사진 줄 하나로(그 사진이 '라이브') · `photo`: 동영상을 모두 빼고, 짝은 그대로 라이브 ·
      `video`: 동영상만(짝도 따로, 묶지 않는다 — 라이브 표시 없음). zip 줄은 `video` 에서만 뺀다."""
    mode = mode if mode in FILTERS else "all"
    from viewer.image_page import PHOTO_EXTS
    # 261211-215(응답성 SOT §4 ⑥): 글자로만 — 파일마다 Path 를 만들면 1만 장에 0.2~0.5초 섰다
    items = []                                     # (들어온 것, 확장자를 뺀 경로, 확장자)
    for p in paths:
        base, ext = os.path.splitext(str(p))
        items.append((p, base, ext.lower()))
    if mode == "video":
        return [p for p, _b, ext in items if ext in VIDEO_EXTS], {}
    movs = {os.path.normcase(b): p for p, b, ext in items if ext in LIVE_VIDEO_EXTS}
    order = (".heic", ".heif", ".jpg", ".jpeg")
    best = {}                                      # 짝 열쇠(폴더·줄기, 대소문자 무시) → (확장자 차례, 사진)
    if movs:
        for p, b, ext in items:
            if ext in LIVE_PHOTO_EXTS:
                k = os.path.normcase(b)
                if k in movs and (k not in best or order.index(ext) < best[k][0]):
                    best[k] = (order.index(ext), p)
    live = {str(best[k][1]): str(movs[k]) for k in best}
    hide = {str(movs[k]) for k in best}
    keep = []
    for p, _b, ext in items:
        if ext in VIDEO_EXTS and (mode == "photo" or str(p) in hide):
            continue
        if mode == "photo" and ext not in PHOTO_EXTS and ext != ".zip":
            continue
        keep.append(p)
    return keep, live


def live_partner(path, names) -> str:
    """§4.8 라이브 포토 짝 — 같은 폴더 이름 목록 `names`(파일 이름들)에서 같은 줄기의 반대쪽 파일 이름. 없으면 ''.
    사진이면 .mov 짝을, .mov 이면 사진 짝을 찾는다(대소문자 무시, 사진 쪽은 HEIC > HEIF > JPG 차례)."""
    p = Path(str(path))
    ext = p.suffix.lower()
    stem = p.stem.lower()
    if ext in LIVE_PHOTO_EXTS:
        want = LIVE_VIDEO_EXTS
    elif ext in LIVE_VIDEO_EXTS:
        want = LIVE_PHOTO_EXTS
    else:
        return ""
    order = (".heic", ".heif", ".jpg", ".jpeg", ".mov")
    hits = [n for n in names if Path(n).stem.lower() == stem and Path(n).suffix.lower() in want]
    hits.sort(key=lambda n: order.index(Path(n).suffix.lower()))
    return hits[0] if hits else ""
