"""260609-17 (F4): 화면+음성 녹화 — ffmpeg subprocess(gdigrab+dshow).

설계(끊김 최소화): ffmpeg 가 캡처·인코딩·버퍼링을 전담. 앱은 시작/일시정지/중지만.
- 비디오 H.264(libx264, CRF 23 ≈ CQ 23), 30fps, yuv420p.
- 오디오 AAC 192kbps. 소스: 마이크/시스템/둘 다(amix)/없음.
- 중지는 stdin 에 'q' 전송 → MP4 moov 정상 마감(파일 안 깨짐).
- 일시정지는 프로세스 suspend/resume(ntdll) — 베스트에포트.
ffmpeg.exe 위치: 설정 경로 → 실행파일 옆 → 패키지 옆 → PATH.
"""
from __future__ import annotations

import os
import re
import sys
import shutil
import subprocess
import threading
import time
import ctypes
from pathlib import Path
from viewer.i18n import tr

CREATE_NO_WINDOW = 0x08000000

# 261201-16(영상·음성 SOT §2.1 ★, 응답성 SOT §6 '다른 프로세스를 기다리기'): 이 모듈의 함수는 ffmpeg 를 띄우고 기다린다
#   (장치 목록·녹화 테스트·멈춤) — 메인 스레드에서 부르지 않는다(`present_controller.run_rec_call`).
#   배경에서 마감 중인 멈춤은 여기 센다 — 앱이 끝나기 전에 `main.py` 가 `wait_stops` 로 마감(moov)까지 기다린다.
_STOPS = threading.Condition()
_stops_pending = 0
STOP_WAIT_S = 15.0          # 마감을 기다리는 상한 — stop() 의 8+3초보다 넉넉히


def begin_stop() -> None:
    """배경 멈춤을 띄우기 **전에**(메인에서) 센다 — 띄운 스레드가 아직 stop() 에 닿기 전에 앱이 끝나도 기다리게."""
    global _stops_pending
    with _STOPS:
        _stops_pending += 1


def end_stop() -> None:
    global _stops_pending
    with _STOPS:
        _stops_pending = max(0, _stops_pending - 1)
        _STOPS.notify_all()


def wait_stops(timeout: float = STOP_WAIT_S) -> bool:
    """마감 중인 멈춤이 모두 끝날 때까지(상한 timeout) — 다 끝났으면 True."""
    with _STOPS:
        return _STOPS.wait_for(lambda: _stops_pending == 0, timeout)


# 261211-8(영상·음성 SOT §2.1 ⑨): 읽기 소리 섞기는 마감과 따로 센다 — 새 녹화(`wait_stops`)는 섞기를 기다리지 않고,
#   앱 종료는 남은 시간만 `wait_mixes` 로 기다린 뒤 `cancel_mixes` 로 섞는 ffmpeg·임시 파일을 정리한다(원본 mp4 는 그대로).
_mixes_pending = 0
_MIX_JOBS: dict = {}            # id → [Popen 또는 None, 임시 출력, 임시 WAV]
_mix_cancelled = False


def begin_mix() -> None:
    global _mixes_pending
    with _STOPS:
        _mixes_pending += 1


def end_mix() -> None:
    global _mixes_pending
    with _STOPS:
        _mixes_pending = max(0, _mixes_pending - 1)
        _STOPS.notify_all()


def wait_mixes(timeout: float = STOP_WAIT_S) -> bool:
    """진행 중인 섞기가 모두 끝날 때까지(상한 timeout) — 다 끝났으면 True."""
    with _STOPS:
        return _STOPS.wait_for(lambda: _mixes_pending == 0, max(0.0, timeout))


def cancel_mixes() -> None:
    """앱 종료 — 남은 섞기 ffmpeg 을 끝내고 `*.mix.mp4`·임시 WAV 를 지운다. 이 뒤 새 섞기는 띄우지 않는다."""
    global _mix_cancelled
    with _STOPS:
        _mix_cancelled = True
        jobs = list(_MIX_JOBS.values())
    for proc, tmp, wav in jobs:
        if proc is not None:
            try:
                proc.kill()
                proc.wait(3)
            except Exception:
                pass
        for f in (tmp, wav):
            try:
                if f:
                    os.remove(f)
            except OSError:
                pass


def _track_tmp(key=None, wav=None):
    """261211-34(영상·음성 SOT §2.1 ⑨-1): 섞기 전 임시 WAV 를 `cancel_mixes` 가 알게 등록한다.
    `key` 없이 부르면 새 자리를 만들어 그 키(취소됐으면 None), `key, wav` 면 경로를 적는다(취소됐으면 False)."""
    with _STOPS:
        if _mix_cancelled:
            return None if key is None else False
        if key is None:
            key = object()
            _MIX_JOBS[key] = [None, None, None]
            return key
        if key in _MIX_JOBS:
            _MIX_JOBS[key][2] = str(wav)
        return True


def _untrack_tmp(key) -> None:
    with _STOPS:
        _MIX_JOBS.pop(key, None)


FFMPEG_MIN_BYTES = 5 * 1024 * 1024   # 이보다 작은 ffmpeg.exe 는 진짜가 아니다(choco shim 392 KB, 진짜 정적 빌드 ~100 MB)


def real_ffmpeg(path) -> bool:
    """진짜 ffmpeg 인가 — 261014-31: CI 배포본에 choco **shim**(다른 경로를 가리키는 작은 실행 파일)이 들어가 녹화가
    `Cannot find file at '..\\lib\\ffmpeg\\…'` 로 바로 끝났다. 크기로 거른다(실행해 보면 메인이 선다 — 응답성 SOT §6)."""
    try:
        return bool(path) and os.path.isfile(path) and os.path.getsize(path) >= FFMPEG_MIN_BYTES
    except OSError:
        return False


def find_ffmpeg(configured: str = "") -> str:
    cands = []
    if configured:
        cands.append(configured)
    try:
        cands.append(str(Path(sys.executable).parent / "ffmpeg.exe"))
    except Exception:
        pass
    try:
        base = getattr(sys, "_MEIPASS", None)
        if base:
            cands.append(str(Path(base) / "ffmpeg.exe"))
    except Exception:
        pass
    try:
        cands.append(str(Path(__file__).resolve().parent.parent / "ffmpeg.exe"))
    except Exception:
        pass
    for c in cands:
        if real_ffmpeg(c):
            return c
    w = shutil.which("ffmpeg")
    return w if real_ffmpeg(w) else ""


def _list_devices_text(ffmpeg: str) -> str:
    """ffmpeg -list_devices 출력 텍스트(stderr+stdout). 실패 시 ''."""
    if not ffmpeg:
        return ""
    try:
        p = subprocess.run([ffmpeg, "-hide_banner", "-f", "dshow",
                            "-list_devices", "true", "-i", "dummy"],
                           capture_output=True, timeout=15,
                           creationflags=CREATE_NO_WINDOW)
        raw = (p.stderr or b"") + (p.stdout or b"")
        try:
            return raw.decode("utf-8")
        except Exception:
            return raw.decode("cp949", errors="replace")
    except Exception:
        return ""


def list_audio_devices(ffmpeg: str) -> list:
    """dshow 오디오 입력 장치명(친숙한 이름) 목록 — 드롭다운 표시용."""
    out = _list_devices_text(ffmpeg)
    if not out:
        return []
    names, in_audio = [], False
    for line in out.splitlines():
        if "(audio)" in line:
            m = re.search(r'"([^"]+)"', line)
            if m:
                names.append(m.group(1))
        elif "DirectShow audio devices" in line:
            in_audio = True
    if not names:
        for line in out.splitlines():
            if "DirectShow video devices" in line:
                in_audio = False
            elif "DirectShow audio devices" in line:
                in_audio = True
            elif in_audio:
                m = re.search(r'"([^"]+)"', line)
                if m:
                    names.append(m.group(1))
    return names


def _norm_dev(s: str) -> str:
    return re.sub(r"\s+", "", (s or "")).lower()


def audio_alt_map(ffmpeg: str) -> dict:
    """친숙한 오디오 장치명(정규화) → 대체 이름('@device_cm_…', ASCII) 매핑.
    260618-15: 장치명에 ®·괄호·한글이 있으면 subprocess 로 ffmpeg 에 넘길 때 매칭이 깨져
    'Could not find audio only device' 가 났다. ASCII 대체 이름으로 열면 그 문제가 사라진다."""
    out = _list_devices_text(ffmpeg)
    amap, cur = {}, None
    for line in out.splitlines():
        m = re.search(r'"([^"]+)"\s*\(audio\)', line)
        if m:
            cur = m.group(1)
            continue
        if cur is not None:
            ma = re.search(r'Alternative name\s+"([^"]+)"', line)
            if ma:
                amap[_norm_dev(cur)] = ma.group(1)
                cur = None
    return amap


def resolve_audio_device(ffmpeg: str, name: str) -> str:
    """260618-15: 친숙한 장치명을 대체 이름(@device…)으로 해석. 이미 @… 이거나 매칭 실패 시 원본."""
    if not name or name.startswith("@"):
        return name
    try:
        alt = audio_alt_map(ffmpeg).get(_norm_dev(name))
        return alt or name
    except Exception:
        return name


def guess_system_device(devices: list) -> str:
    """시스템 소리 loopback 장치 추정(Stereo Mix/가상 오디오 등)."""
    keys = ["stereo mix", "스테레오 믹스", "what u hear", "wave out",
            "virtual-audio", "cable output", "voicemeeter", "loopback", "믹스"]
    for d in devices:
        dl = d.lower()
        if any(k in dl for k in keys):
            return d
    return ""


def guess_mic_device(devices: list) -> str:
    keys = ["microphone", "마이크", "mic"]
    for d in devices:
        dl = d.lower()
        if any(k in dl for k in keys):
            return d
    return devices[0] if devices else ""


def build_command(ffmpeg, out_path, *, audio_mode="none", mic="", system="",
                  fps=30, crf=23, abitrate="192k", duration=None):
    """ffmpeg 명령 인자 리스트 생성. duration(초)이 주어지면 그 시간 뒤 자동 종료(테스트용)."""
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "warning",
           "-f", "gdigrab", "-framerate", str(int(fps)), "-i", "desktop"]
    audios = []
    if audio_mode in ("mic", "both") and mic:
        audios.append(mic)
    if audio_mode in ("system", "both") and system:
        audios.append(system)
    # 260618-7: 마이크·시스템이 같은 장치면 동일 신호를 두 번 섞어 '음성 2중'으로 들리던 문제 →
    #   중복 장치 제거(한 번만 캡처). (노트북에서 마이크가 스피커 소리를 함께 잡는 음향상 이중은
    #   물리적 현상이라 코드로 막을 수 없음 — 설정에서 '시스템'만 선택 권장.)
    _seen = set(); _uniq = []
    for a in audios:
        k = a.strip().lower()
        if k not in _seen:
            _seen.add(k); _uniq.append(a)
    audios = _uniq
    for a in audios:
        dev = resolve_audio_device(ffmpeg, a)      # 260618-15: ASCII 대체 이름 우선(유니코드 매칭 깨짐 방지)
        cmd += ["-f", "dshow", "-i", f"audio={dev}"]
    # 인코딩
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)),
            "-pix_fmt", "yuv420p", "-r", str(int(fps))]
    if len(audios) >= 2:
        cmd += ["-filter_complex", "[1:a][2:a]amix=inputs=2:duration=first[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:a", "aac", "-b:a", abitrate]
    elif len(audios) == 1:
        cmd += ["-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", abitrate]
    else:
        cmd += ["-map", "0:v", "-an"]
    if duration:
        cmd += ["-t", str(int(duration))]      # 260618-14: 테스트용 자동 종료
    cmd += ["-movflags", "+faststart", str(out_path)]
    return cmd


REC_TAIL_S = 0.25      # 261210-10: [q] 를 보낸 뒤 화면을 더 잡는 시간(실측 0.2~0.3초) — 영상 0초 = q 시각 + 이것 − 영상 길이


def media_info(ffmpeg, path):
    """(길이 초, 소리 트랙 있나) — 동봉 ffmpeg 의 스트림 정보(ffprobe 는 동봉하지 않는다). 배경에서만."""
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, timeout=30,
                           creationflags=CREATE_NO_WINDOW)
        info = (r.stderr or b"").decode("utf-8", "replace")
    except Exception:
        return 0.0, False
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    d = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 0.0
    return d, ("Audio:" in info)


def mix_voice(ffmpeg, mp4, wav, has_audio, abitrate="192k"):
    """261210-10(영상·음성 SOT §2.1 ⑧): 녹화 mp4 에 읽기 소리 WAV 를 섞는다 — 영상은 그대로 복사, 소리만 다시 인코딩.
    마이크·시스템 소리가 있으면 둘을 섞고(amix, 크기 그대로), 없으면 읽기 소리를 영상 길이에 맞춰 넣는다. 성공하면 True(제자리 바꿈)."""
    tmp = str(mp4) + ".mix.mp4"
    key = object()
    with _STOPS:
        if _mix_cancelled:
            return False
        _MIX_JOBS[key] = [None, tmp, str(wav)]          # 261211-8: 앱 종료가 정리할 수 있게
    if has_audio:
        flt = "[0:a][1:a]amix=inputs=2:duration=first:normalize=0[a]"
        tail = []
    else:
        flt = "[1:a]apad[a]"
        tail = ["-shortest"]
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp4), "-i", str(wav),
           "-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
           "-c:a", "aac", "-b:a", abitrate] + tail + ["-movflags", "+faststart", "-f", "mp4", tmp]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        with _STOPS:
            _MIX_JOBS[key][0] = p
            cancelled = _mix_cancelled
        if cancelled:
            p.kill()
        try:
            rc = p.wait(600)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait(5); rc = -1
        with _STOPS:
            cancelled = _mix_cancelled
        if rc == 0 and not cancelled and os.path.isfile(tmp) and os.path.getsize(tmp) >= 1024:
            os.replace(tmp, str(mp4))
            return True
    except Exception:
        pass
    finally:
        with _STOPS:
            _MIX_JOBS.pop(key, None)
    try:
        os.remove(tmp)
    except OSError:
        pass
    return False


def writable_dir(d) -> bool:
    """261210-5(영상·음성 SOT §2.1 ⑥): 그 폴더에 녹화 파일을 쓸 수 있나 — 만들어 보고 임시 파일을 써 본다(배경에서만 부른다)."""
    import tempfile
    try:
        Path(d).mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(d), prefix=".polypdf_w_")
        os.close(fd)
        os.remove(tmp)
        return True
    except Exception:
        return False


def _err_tail(path, n=6) -> str:
    try:
        with open(path, "rb") as f:
            txt = f.read().decode("utf-8", "replace").strip()
        return "\n".join(txt.splitlines()[-n:])
    except Exception:
        return ""


def _nt_set_suspend(pid, suspend):
    try:
        PROCESS_ALL = 0x1F0FFF
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_ALL, False, int(pid))
        if not h:
            return False
        fn = (ctypes.windll.ntdll.NtSuspendProcess if suspend
              else ctypes.windll.ntdll.NtResumeProcess)
        fn(h)
        ctypes.windll.kernel32.CloseHandle(h)
        return True
    except Exception:
        return False


class ScreenRecorder:
    def __init__(self, ffmpeg, out_path, *, audio_mode="none", mic="", system="",
                 fps=30, crf=23, abitrate="192k", fallback_dirs=()):
        self.ffmpeg = ffmpeg
        self.out_path = str(out_path)
        self.fallback_dirs = [str(x) for x in (fallback_dirs or ())]   # 261210-5: 첫 폴더에 못 쓰면 차례로
        self.note = ""                       # 261210-5: 다른 폴더로 옮겼으면 알림 글(메인이 상태 줄에)
        self._err_log = ""                   # 261210-5: ffmpeg 오류 출력(버리지 않는다 — 실패 알림에 끝 몇 줄)
        self.audio_mode = audio_mode
        self.mic = mic
        self.system = system
        self.fps = fps
        self.crf = crf
        self.abitrate = abitrate
        self._proc = None
        self._paused = False
        # 261201-16: 시작·멈춤이 서로 다른 배경 스레드에서 온다 — 멈춤이 먼저 오면 띄우지 않는다(고아 ffmpeg 없음)
        self._lock = threading.Lock()
        self._stopped = False
        self._tap = None                     # 261210-10: 읽기 소리 받기(voice_tap)
        self._t_popen = 0.0
        self._t_q = 0.0
        self.voice_secs = 0.0                # 섞은 읽기 소리 길이(초) — 0 이면 섞지 않음

    def is_recording(self):
        return self._proc is not None and self._proc.poll() is None

    def is_paused(self):
        return self._paused

    def command(self):
        return build_command(self.ffmpeg, self.out_path, audio_mode=self.audio_mode,
                             mic=self.mic, system=self.system, fps=self.fps,
                             crf=self.crf, abitrate=self.abitrate)

    def start(self):
        if self.is_recording():
            return True, tr("이미 녹화 중입니다.")
        if not self.ffmpeg or not os.path.isfile(self.ffmpeg):
            return False, tr("ffmpeg 를 찾을 수 없습니다.")
        try:
            # 261210-5(영상·음성 SOT §2.1 ⑥): 쓸 수 있는 첫 폴더 — 못 쓰면 다음 폴더로 옮기고 알림 글
            first = Path(self.out_path).parent
            if not writable_dir(first):
                from viewer.pathutil import unique_path
                for d in self.fallback_dirs:
                    if Path(d) != first and writable_dir(d):
                        self.out_path = str(unique_path(Path(d) / Path(self.out_path).name))
                        self.note = tr("{a} 에 쓸 수 없어 {b} 에 저장합니다").format(a=first, b=d)
                        break
                else:
                    return False, tr("녹화 파일을 저장할 폴더에 쓸 수 없습니다: {d}").format(d=first)
            cmd = self.command()            # 장치 이름 풀기 — ffmpeg 장치 목록(느림, 잠금 밖에서)
            import tempfile
            fd, self._err_log = tempfile.mkstemp(prefix="polypdf_rec_", suffix=".log")
            os.close(fd)
            with self._lock:
                if self._stopped:           # 시작 중에 멈춤·창 닫기가 왔다
                    return False, ""
                with open(self._err_log, "wb") as ef:   # 자식이 핸들을 물려받는다 — 여기서는 닫아도 된다
                    self._proc = subprocess.Popen(
                        cmd, stdin=subprocess.PIPE,
                        stdout=subprocess.DEVNULL, stderr=ef,
                        creationflags=CREATE_NO_WINDOW)
                from viewer import voice_tap       # 261210-10(SOT §2.1 ⑧): 이제부터 앱이 내는 읽기 소리를 받는다
                self._t_popen = time.monotonic()
                self._tap = voice_tap.begin(self._t_popen)
            self._paused = False
            return True, tr("녹화 시작")
        except Exception as e:
            self._proc = None
            return False, tr('녹화 시작 실패: {e}').format(e=e)

    def pause(self):
        if self.is_recording() and not self._paused:
            if _nt_set_suspend(self._proc.pid, True):
                self._paused = True
                if self._tap is not None:
                    self._tap.pause()

    def resume(self):
        if self.is_recording() and self._paused:
            if _nt_set_suspend(self._proc.pid, False):
                self._paused = False
                if self._tap is not None:
                    self._tap.resume()

    def stop(self, mix: bool = True):
        """멈추고 마감한다 — 261210-5(§2.1 ⑦): (저장됨, 알림 글)을 돌려준다(파일이 있고 1KB 이상이면 저장됨).
        261211-8(§2.1 ⑨): `mix=False` 면 마감·저장 확인만 — 읽기 소리 섞기는 부르는 쪽이 `mix_voice_now` 로 따로(멈춤 일꾼)."""
        with self._lock:
            self._stopped = True
            p = self._proc
        if p is None:
            return None
        self._finish(p)
        res = self.saved_result()
        if mix:
            self._mix_voice(bool(res and res[0]))
        return res

    def mix_voice_now(self, saved: bool) -> None:
        """261211-8: `stop(mix=False)` 뒤의 읽기 소리 섞기(배경)."""
        self._mix_voice(bool(saved))

    def _mix_voice(self, saved: bool) -> None:
        """261210-10(SOT §2.1 ⑧): 받은 읽기 소리를 WAV 로 써서 mp4 에 섞는다(배경 — 멈춤 길). 영상 0초 = q 시각 + REC_TAIL_S − 영상 길이."""
        tap, self._tap = self._tap, None
        if tap is None:
            return
        if not saved:
            tap.end(None)
            return
        import tempfile
        dur, has_audio = media_info(self.ffmpeg, self.out_path)
        if dur <= 0:
            tap.end(None)
            return
        start = max(self._t_popen, self._t_q + REC_TAIL_S - dur) if self._t_q else None
        # 261211-34(SOT §2.1 ⑨-1, 점검 261211-33 K5): 임시 WAV 는 만든 그때 등록 — 소리를 쓰는 동안(`tap.end`) 앱이 끝나도 `cancel_mixes` 가 지운다.
        #   이미 취소됐으면(앱 종료 중) 만들지 않는다.
        key = _track_tmp()
        if key is None:
            tap.end(None)
            return
        fd, wav = tempfile.mkstemp(prefix="polypdf_voice_", suffix=".wav")
        os.close(fd)
        try:
            if not _track_tmp(key, wav):
                tap.end(None)                  # 그새 앱 종료가 취소했다 — 소리를 쓰지 않는다
                return
            secs = tap.end(wav, start, dur)
            if secs > 0 and mix_voice(self.ffmpeg, self.out_path, wav, has_audio, self.abitrate):
                self.voice_secs = secs
        finally:
            _untrack_tmp(key)
            try:
                os.remove(wav)
            except OSError:
                pass

    def saved_result(self):
        """261210-5: 마감 뒤 파일 확인 — (True, 경로) 또는 (False, 알림 글 + ffmpeg 오류 끝 몇 줄)."""
        out = Path(self.out_path)
        try:
            ok = out.is_file() and out.stat().st_size >= 1024
        except OSError:
            ok = False
        tail = _err_tail(self._err_log) if self._err_log else ""
        if self._err_log:
            try:
                os.remove(self._err_log)
            except OSError:
                pass
            self._err_log = ""
        if ok:
            return True, str(out)
        msg = tr("녹화 파일이 만들어지지 않았습니다: {p}").format(p=out)
        if tail:
            msg += tr('\n\n[ffmpeg 오류]\n{tail}').format(tail=tail)
        else:
            msg += (tr("\n\nffmpeg 출력이 전혀 없습니다 — 백신(Windows Defender)이 ffmpeg 실행을 "
                    "차단했을 수 있습니다. 설치 폴더의 ffmpeg.exe 를 보안 예외에 추가한 뒤 다시 시도하세요."))
        return False, msg

    def _finish(self, p):
        try:
            if self._paused:
                _nt_set_suspend(p.pid, False)
                self._paused = False
            if p.poll() is None:
                self._t_q = time.monotonic()     # 261210-10: 읽기 소리 맞춤 기준
                try:
                    p.stdin.write(b"q")
                    p.stdin.flush()
                except Exception:
                    pass
                try:
                    p.wait(timeout=8)
                except Exception:
                    p.terminate()
                    try:
                        p.wait(timeout=3)
                    except Exception:
                        p.kill()
        finally:
            self._proc = None
            self._paused = False


def record_test(ffmpeg_cfg: str = "", audio_mode: str = "mic", mic: str = "", system: str = ""):
    """260609-17(F4)/260618-14: 3초 테스트 녹화 — (합격, 알림 글). 실패 시 ffmpeg 실제 오류·종료코드 표시.
    출력이 비면 백신(Defender)의 ffmpeg 실행 차단을 의심해 안내(조용한 실패 방지).
    261201-16: `present_controller._test_recording` 에서 옮김 — **배경에서만** 부른다(3초 녹화·장치 목록, 상한 30초)."""
    import tempfile
    ff = find_ffmpeg(ffmpeg_cfg)
    if not ff:
        return False, tr("ffmpeg 를 찾을 수 없습니다. (구성요소 설치 또는 설정에서 경로 지정)")
    out = Path(tempfile.gettempdir()) / "polypdf_rectest.mp4"
    try:
        if out.exists():
            out.unlink()
    except Exception:
        pass
    am = audio_mode
    cmd = build_command(ff, str(out), audio_mode=am, mic=mic, system=system, duration=3)
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=30,
                           creationflags=CREATE_NO_WINDOW)
        rc = p.returncode
        err = (p.stderr or b"").decode("utf-8", "replace").strip()
    except FileNotFoundError:
        return False, (tr("ffmpeg 실행 파일이 없습니다(백신이 삭제·격리했을 수 있음).\n"
                       "Windows 보안에서 ffmpeg.exe 를 허용/복원하거나 다시 설치하세요."))
    except subprocess.TimeoutExpired:
        return False, tr("테스트 시간 초과(녹화가 정상 종료되지 않음).")
    except OSError as e:
        return False, (tr("ffmpeg 을 실행할 수 없습니다(백신 차단 의심): %s\n"
                       "설치 폴더의 ffmpeg.exe 를 Windows 보안 예외에 추가하세요.") % e)
    if not out.exists() or out.stat().st_size < 1024:
        tail = "\n".join(err.splitlines()[-6:]) if err else ""
        msg = tr("녹화 파일이 생성되지 않았습니다 (ffmpeg 종료코드 %s).") % rc
        if tail:
            msg += tr('\n\n[ffmpeg 오류]\n{tail}').format(tail=tail)
        else:
            msg += (tr("\n\nffmpeg 출력이 전혀 없습니다 — 백신(Windows Defender)이 ffmpeg 실행을 "
                    "차단했을 수 있습니다. 설치 폴더의 ffmpeg.exe 를 보안 예외에 추가한 뒤 다시 시도하세요."))
        return False, msg
    # 오디오 스트림 유무 확인
    try:
        pr = subprocess.run([ff, "-hide_banner", "-i", str(out)],
                            capture_output=True, timeout=15, creationflags=CREATE_NO_WINDOW)
        has_audio = "Audio:" in (pr.stderr or b"").decode("utf-8", "replace")
    except Exception:
        has_audio = False
    if am != "none" and not has_audio:
        return True, (tr("화면 녹화는 정상입니다. 단, 선택한 오디오가 녹음되지 않았습니다.\n"
                      "장치 선택을 확인하세요(시스템 소리는 Stereo Mix/가상 오디오 필요)."))
    return True, tr('테스트 성공 — 화면{v} 정상 녹화됩니다.').format(v=tr('·소리 모두') if am != 'none' else '')
