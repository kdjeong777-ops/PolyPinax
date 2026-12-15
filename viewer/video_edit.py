"""동영상 편집 — 지금 프레임을 사진으로 · 구간 무손실 자르기 · 접촉 시트 PDF (동영상 보기 SOT §4.10·§4.11·§4.12, 261211-103 P5).

세 일 모두 **원본을 건드리지 않고 새 파일**을 같은 폴더에 만든다(같은 이름이면 `(1)`·`(2)`). ffmpeg 는 동봉 `ffmpeg.exe`(새 라이브러리 없음,
SOT V6) — 부르는 일은 모두 배경(`MainWindow._run_merge_job`, 응답성 SOT §4.3)에서. 새 파일은 같은 폴더의 `~` 로 시작하는 임시 이름에
다 쓴 뒤 `os.replace`(배경 안에서) — 목록 훑기·색인은 `~` 파일을 보지 않는다.
순수 부분(이름·시각·EXIF·쪽 배치)은 검사가 바로 잰다.
"""
from __future__ import annotations

import os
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
    from viewer.video_io import CREATE_NO_WINDOW
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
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


def cut(src, start_s: float, end_s: float, dst, progress=None) -> Path | None:
    """§4.11 무손실 — `-c copy`(재인코딩 없음). 시작은 그 앞 키프레임으로 맞춰진다. 취소면 None(반쯤 쓴 파일 없음)."""
    from viewer.video_io import _ffmpeg, _dec
    src, dst = Path(str(src)), Path(str(dst))
    tmp = dst.with_name("~" + dst.stem + ".polypdf-tmp" + dst.suffix)
    args = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-ss", "%.3f" % max(0.0, start_s), "-i", str(src), "-t", "%.3f" % max(0.05, end_s - start_s),
            "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-map_metadata", "0", "-avoid_negative_ts", "make_zero"]
    if src.suffix.lower() in (".mov", ".mp4", ".m4v", ".3gp"):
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
    elif st == "err":
        QMessageBox.warning(mw, what, tr("만들지 못했습니다: {e}").format(e=val))
    elif st == "cancelled":
        mw.status.showMessage(tr("취소했습니다."), 4000)


def ui_save_frame(mw, src, at_s=None) -> Path | None:
    """§4.10 동영상 메뉴·조작 줄 — 지금 프레임을 사진으로."""
    at = _position_s(mw, src) if at_s is None else float(at_s)
    dst = frame_target(src, at)
    st, val = _job(mw, lambda progress: (progress(0, 1, tr("프레임 저장 중…")), save_frame(src, at, dst))[1],
                   tr("지금 프레임을 사진으로"), cancellable=False)
    _done(mw, st, val, tr("프레임을 사진으로 저장했습니다"))
    return val if st == "ok" else None


def _range_dialog(mw, src, name, title, note_text, max_len=None):
    """시작·끝 작은 창 — 표시한 I·O(없으면 처음·끝, `max_len` 이면 처음부터 그 길이)로 채운다. (시작, 끝) 초 또는 None.
    객체 이름 `<name>Dialog`·`<name>Start`·`<name>End`(검사가 찾는다)."""
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox
    from viewer import video_io
    from viewer.modal_util import run_modal
    try:
        vi = video_io.probe(src, allow_download=True)
        dur = float(vi.duration_s or 0.0)
    except Exception:
        dur = 0.0
    mi, mo = _marks(mw, src)
    a = (mi or 0) / 1000.0
    b = (mo / 1000.0) if mo else dur
    if max_len and (b <= a or b - a > max_len):
        b = a + max_len if not dur else min(dur, a + max_len)
    dlg = QDialog(mw)
    dlg.setObjectName(name + "Dialog")
    dlg.setWindowTitle(title)
    f = QFormLayout(dlg)
    ed_a, ed_b = QLineEdit(fmt_time(a), dlg), QLineEdit(fmt_time(b), dlg)
    ed_a.setObjectName(name + "Start"); ed_b.setObjectName(name + "End")
    f.addRow(tr("시작"), ed_a)
    f.addRow(tr("끝"), ed_b)
    note = QLabel(note_text, dlg)
    note.setWordWrap(True)
    f.addRow(note)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dlg)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    f.addRow(bb)
    if run_modal(dlg) != QDialog.DialogCode.Accepted:
        return None
    s, e = parse_time(ed_a.text()), parse_time(ed_b.text())
    if s is None or e is None or e <= s or (dur and s >= dur):
        QMessageBox.warning(mw, title, tr("시작·끝 시각을 확인하세요(끝이 시작보다 뒤)."))
        return None
    if dur:
        e = min(e, dur)
    return s, e


def ui_cut(mw, src) -> Path | None:
    """§4.11 — 시작·끝(표시한 I·O, 없으면 처음·끝)을 고쳐 받고 무손실로 새 파일."""
    rg = _range_dialog(mw, src, "videoCut", tr("구간 잘라 새 파일로"),
                       tr("다시 압축하지 않아 빠르고 화질이 그대로입니다. 시작은 그 앞 키프레임으로 맞춰져 조금 앞에서 시작할 수 있습니다.\n"
                          "원본은 그대로 두고 같은 폴더에 새 파일을 만듭니다."))
    if rg is None:
        return None
    s, e = rg
    dst = cut_target(src)
    st, val = _job(mw, lambda progress: cut(src, s, e, dst, progress=lambda: progress(0, 1, tr("잘라 저장하는 중: {name}").format(name=dst.name))),
                   tr("구간 잘라 새 파일로"), reads=[str(src)])
    _done(mw, st, val, tr("잘라 저장했습니다"))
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


def ui_contact_sheet(mw, srcs) -> Path | None:
    """§4.12 — 고른 동영상(들)의 접촉 시트 PDF(첫 동영상 이름으로)."""
    srcs = [str(p) for p in srcs if p]
    if not srcs:
        return None
    dst = sheet_target(srcs[0])
    st, val = _job(mw, lambda progress: contact_sheet(srcs, dst, progress=progress), tr("접촉 시트 PDF 만들기"), reads=list(srcs))
    _done(mw, st, val, tr("접촉 시트 PDF 를 만들었습니다"))
    return val if st == "ok" else None
