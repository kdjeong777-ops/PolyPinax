r"""260618-12: 선택 구성요소(ffmpeg=녹화, Tesseract=OCR)를 설치 폴더로 내려받기.

무거운 ffmpeg(≈100MB)·Tesseract(≈90MB)는 앱 배포본에 동봉하지 않고, 필요할 때만
GitHub 릴리스의 고정 태그 `components` 에 올려둔 자산(ffmpeg.exe / tesseract.zip)을
**설치 폴더(PolyPDF.exe 옆)**로 받아 둔다(재시작 불필요).
- ffmpeg.exe        → <설치폴더>\ffmpeg.exe      (recorder.find_ffmpeg 가 탐색)
- tesseract.zip     → <설치폴더>\tesseract\      (study.ocr._candidate_dirs 가 탐색)

자산 출처: `releases/tags/components` 우선, 없으면 `releases/latest`.
공개 저장소 전제(urllib, 토큰 불필요). 모든 외부 응답은 데이터로만 취급.
"""
from __future__ import annotations

import io
import json
import os
import tempfile
import zipfile
from pathlib import Path
# urllib.request 는 쓰는 함수에서 싣는다(261014-26, 마스터 §5 시작 import)

from viewer.updater import install_dir, valid_repo, DEFAULT_REPO, _UA
from viewer.i18n import tr

COMPONENTS_TAG = "components"

# 261108-12(릴리스 SOT §14.5 U16): 받은 구성요소는 **고정 SHA-256** 과 맞아야 설치 폴더에 둔다 — 종전에는 확인 없이
#   ffmpeg.exe 를 두고 숨김 실행했다(기획 '백신 오인·멈춤 줄이기' F4). 릴리스 쪽 값을 믿지 않고 앱에 박는다 —
#   `components` 릴리스가 바뀌면(make_components.ps1 → gh release upload) 이 값도 함께 고친다(U16).
#   CI 의 구성요소 마련 단계도 같은 값으로 확인한다(`python -m viewer.components verify <이름> <파일>`).
PINNED_SHA256 = {
    "ffmpeg.exe": "228d7a8556258de907fdb55f36850078ebc7680b84ec30d84ea02e99bec1d1eb",
    "tesseract.zip": "68bad8e98438ed02d800295893d55c9617b08f4cd0b6aef9025286d2f5641364",
}


def sha256_ok(name: str, data: bytes) -> bool:
    """받은 바이트가 `name` 의 고정 해시와 같은가. 고정 값이 없는 이름은 거절한다."""
    import hashlib
    want = PINNED_SHA256.get(name, "")
    return bool(want) and hashlib.sha256(data or b"").hexdigest() == want


def verify_file(name: str, path) -> bool:
    """파일이 `name` 의 고정 해시와 같은가(CI 확인용)."""
    try:
        return sha256_ok(name, Path(path).read_bytes())
    except OSError:
        return False


def repo_or_default(repo: str = "") -> str:
    """구성요소(`components` 릴리스)를 받는 저장소 = `branding.COMPONENTS_REPO`. 261202-1 부터 새 저장소(PolyPinax) — 옛 저장소가 보관(읽기 전용)이라
    새 자산(번역 모델)을 올릴 수 없어 같은 바이트로 옮겼다(사용자 결정). 옮길 때는 그 값 한 줄을 바꾼다.
    261207-2(릴리스 SOT §14.5, 점검 261205-99 F3·U2): 인자(설정 `update_repo`)는 보지 않는다 — 옛 저장소 값이 남은 PC 도
    구성요소는 늘 이 저장소에서(고정 SHA-256 은 이 저장소의 자산 것). 인자는 부르는 곳을 그대로 두려고 남긴다."""
    from viewer.branding import COMPONENTS_REPO
    return COMPONENTS_REPO


def _assets(repo: str, timeout: float = 8.0) -> dict:
    """{자산이름: 다운로드URL}. components 태그 우선, 없으면 latest. 실패 시 {}."""
    import urllib.request
    out: dict = {}
    for tag in (COMPONENTS_TAG, "latest"):
        api = (f"https://api.github.com/repos/{repo}/releases/latest" if tag == "latest"
               else f"https://api.github.com/repos/{repo}/releases/tags/{tag}")
        req = urllib.request.Request(
            api, headers={"Accept": "application/vnd.github+json", "User-Agent": _UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except Exception:
            continue
        for a in (data.get("assets") or []):
            n = str(a.get("name") or "")
            u = a.get("browser_download_url")
            if n and u and n not in out:
                out[n] = u
        if out:
            break
    return out


def _download(url: str, progress=None, timeout: float = 60.0):
    """URL → 바이트(메모리). progress(done,total)->False 면 취소. 실패/취소 None."""
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    buf = io.BytesIO()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(262144)
                if not chunk:
                    break
                buf.write(chunk)
                done += len(chunk)
                if progress is not None:
                    try:
                        if progress(done, total) is False:
                            return None
                    except Exception:
                        pass
        return buf.getvalue()
    except Exception:
        return None


def _download_to(url: str, dest: Path, progress=None, timeout: float = 60.0):
    """261108-28: 큰 자산(자연 음성 모델 123MB)은 메모리 대신 파일로 — 받으며 SHA-256 을 센다.
    돌려줌: 16진 해시(성공) / None(실패·취소 — dest 는 지운다)."""
    import hashlib
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress is not None:
                    try:
                        if progress(done, total) is False:
                            raise InterruptedError("cancelled")
                    except InterruptedError:
                        raise
                    except Exception:
                        pass
        return h.hexdigest()
    except BaseException:
        try:
            Path(dest).unlink()
        except OSError:
            pass
        return None


# --- 상태 ---------------------------------------------------------------
def ffmpeg_installed() -> bool:
    try:
        from viewer.recorder import find_ffmpeg
        return bool(find_ffmpeg(""))
    except Exception:
        return False


def voice_installed() -> bool:
    """261108-28: 자연 음성(Supertonic 3) 모델과 엔진이 있는가."""
    try:
        from viewer.study import neural_tts
        # 261108-32 덧붙임: 디스크로 판정 — 모델 7개 + 라이선스 사본(마지막에 쓰는 것이라 다 끝났다는 표시)
        return (neural_tts.engine_importable() and neural_tts.model_ready()
                and (neural_tts.model_dir() / neural_tts.LICENSE_LOCAL).is_file())
    except Exception:
        return False


def mt_installed() -> bool:
    """261202-1(텍스트 창 SOT §11): 오프라인 번역 엔진과 두 모델(영→한·한→영)·출처 표시가 있는가."""
    try:
        from viewer.study import offline_mt
        return offline_mt.engine_importable() and check_mt(offline_mt.mt_dir())
    except Exception:
        return False


def tesseract_installed() -> bool:
    try:
        from viewer.study import ocr
        return bool(ocr.ensure_tesseract().get("ok"))
    except Exception:
        return False


# --- 설치 ---------------------------------------------------------------
def install_ffmpeg(repo: str = "", progress=None) -> tuple[bool, str]:
    repo = repo_or_default(repo)
    url = _assets(repo).get("ffmpeg.exe")
    if not url:
        return False, tr("릴리스에서 ffmpeg.exe 자산을 찾지 못했습니다.")
    data = _download(url, progress)
    if data is None:
        return False, tr("다운로드가 취소되었거나 실패했습니다.")
    if not sha256_ok("ffmpeg.exe", data):                # 261108-12: 맞지 않으면 아무것도 쓰지 않는다
        return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
    dest = install_dir() / "ffmpeg.exe"
    try:
        tmp = str(dest) + ".part"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dest)            # 원자적 교체
        return True, str(dest)
    except Exception as e:
        return False, tr('저장 실패: {e}').format(e=e)


def install_tesseract(repo: str = "", progress=None) -> tuple[bool, str]:
    repo = repo_or_default(repo)
    url = _assets(repo).get("tesseract.zip")
    if not url:
        return False, tr("릴리스에서 tesseract.zip 자산을 찾지 못했습니다.")
    data = _download(url, progress)
    if data is None:
        return False, tr("다운로드가 취소되었거나 실패했습니다.")
    if not sha256_ok("tesseract.zip", data):             # 261108-12: 풀기 전에 확인
        return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
    base = install_dir()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = z.namelist()
            # zip 루트가 'tesseract/...' 이면 설치폴더에 그대로 풀고,
            # 아니면 설치폴더\tesseract\ 아래로 푼다.
            rooted = all(n.replace("\\", "/").startswith("tesseract/") for n in names if n.strip())
            dest = base if rooted else (base / "tesseract")
            dest.mkdir(parents=True, exist_ok=True)
            z.extractall(dest)
    except Exception as e:
        return False, tr('압축 해제 실패: {e}').format(e=e)
    try:
        from viewer.study import ocr
        ocr.reset_cache()                # 재탐색
    except Exception:
        pass
    return True, str(base / "tesseract")


def install_voice(repo: str = "", progress=None, *, url: str = "", sha256: str = "",
                  license_url: str = "", license_sha256: str = "") -> tuple[bool, str]:
    """261108-28(영상·음성 SOT §1.10, 릴리스 SOT §14.5 U16): 자연 음성 모델 — **고정 URL·고정 SHA-256**.

    받기 → 해시 확인 → 임시 폴더에 풀기(tar 'data' 거르개) → 파일 7개 확인 → 제자리로 옮기기. 어느 단계든 실패하면
    받은 것·푼 것을 지우고 **설치 폴더의 기존 모델은 그대로** 둔다.
    261108-28 덧붙임 2(사용자 결정 '우리 릴리스에 사본'): 받는 곳은 우리 `components` 릴리스 — 다른 구성요소처럼 그 태그에서
    이름으로 찾고, 못 찾으면 `neural_tts.MODEL_URL`(같은 사본의 고정 주소). 모델 라이선스 원문(OpenRAIL-M, 고정 SHA-256)도
    받아 모델 폴더에 둔다(사본 동봉 의무) — 못 받거나 해시가 다르면 설치하지 않는다. url·sha256·license_* 인자는 검사용.
    261109-3: 풀기부터는 `_place_voice` — CI 가 설치본에 넣을 때(`stage_voice`)와 한 길.
    """
    import hashlib
    import shutil
    from viewer.study import neural_tts
    if not url or not license_url:
        assets = _assets(repo_or_default(repo))
        url = url or assets.get(neural_tts.MODEL_ARCHIVE) or neural_tts.MODEL_URL
        license_url = license_url or assets.get(neural_tts.LICENSE_ASSET) or neural_tts.LICENSE_URL
    want = (sha256 or neural_tts.MODEL_SHA256).lower()
    lic_want = (license_sha256 or neural_tts.LICENSE_SHA256).lower()
    base = neural_tts.voices_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return False, tr('저장 실패: {e}').format(e=e)
    part = base / (neural_tts.MODEL_ARCHIVE + ".part")
    # 261108-32 덧붙임(사용자 보고 '중단된 채 100%'): 내려받기 100% 뒤에도 라이선스·풀기(123MB bz2 — 수십 초)가 남는데
    #   그동안 알림이 없어 멈춘 듯 보였다. 단계마다 `progress.phase(글, 퍼센트)` 로 알리고, 풀기 중에도 [중단] 을 듣는다.
    _ph = _phase_fn(progress)
    # 지난번에 받다 말거나 풀다 만 것(앱이 꺼진 경우 등)은 먼저 치운다 — 새 설치가 깨끗이 시작하게
    for leftover in (base / (".unpack_" + neural_tts.MODEL_DIRNAME), base / (".old_" + neural_tts.MODEL_DIRNAME)):
        shutil.rmtree(leftover, ignore_errors=True)
    try:
        part.unlink()
    except OSError:
        pass
    try:
        got = _download_to(url, part, progress)
        if got is None:
            return False, tr("다운로드가 취소되었거나 실패했습니다.")
        _ph(tr("무결성 확인 중…"), 100)
        if got.lower() != want:                                  # 맞지 않으면 아무것도 쓰지 않는다
            return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
        lic = _download(license_url)
        if lic is None or hashlib.sha256(lic).hexdigest() != lic_want:
            return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
        ok, msg = _place_voice(part, lic, base, progress)
    finally:
        try:
            part.unlink()
        except OSError:
            pass
    if not ok:
        return ok, msg
    try:
        from viewer.study import tts_engine
        tts_engine.invalidate()                                  # 다음 읽기부터 자연 음성(자동)
    except Exception:
        pass
    return True, msg


def _phase_fn(progress):
    phase = getattr(progress, "phase", None)

    def _ph(text, pct=-1):
        if phase is not None:
            try:
                phase(text, pct)
            except Exception:
                pass
    return _ph


def _place_voice(archive: Path, lic: bytes, base: Path, progress=None) -> tuple[bool, str]:
    """해시를 이미 확인한 모델 묶음(tar.bz2)과 라이선스 원문 → `base\\supertonic-3-int8\\`.
    임시 폴더에 풀기(tar 'data' 거르개) → 파일 7개 확인 → 라이선스 사본 → 바꿔치기. 실패하면 기존 모델은 그대로."""
    import shutil
    import tarfile
    from viewer.study import neural_tts
    _ph = _phase_fn(progress)
    tmp = base / (".unpack_" + neural_tts.MODEL_DIRNAME)
    old = base / (".old_" + neural_tts.MODEL_DIRNAME)
    final = base / neural_tts.MODEL_DIRNAME
    for leftover in (tmp, old):
        shutil.rmtree(leftover, ignore_errors=True)
    try:
        tmp.mkdir(parents=True)
        total = max(1, Path(archive).stat().st_size)

        class _Counting(io.RawIOBase):
            """풀기 진행률 — 압축 파일을 읽은 만큼(퍼센트). [중단] 이면 읽기를 멈춘다."""
            def __init__(self, f):
                self.f, self.n, self.last = f, 0, -1

            def readable(self):
                return True

            def readinto(self, b):
                if progress is not None and progress(-1, 0) is False:
                    raise InterruptedError("cancelled")
                k = self.f.readinto(b)
                self.n += k or 0
                pct = int(self.n * 100 / total)
                if pct != self.last:
                    self.last = pct
                    _ph(tr("압축 푸는 중… {pct}%").format(pct=pct), pct)
                return k
        try:
            with open(archive, "rb") as raw:
                with tarfile.open(fileobj=io.BufferedReader(_Counting(raw), 1 << 20), mode="r|bz2") as t:   # 흐름 모드 — 읽은 만큼 진행률
                    t.extractall(tmp, filter="data")             # 절대 경로·위로 올라가는 이름·링크를 막는다
        except InterruptedError:
            return False, tr("다운로드가 취소되었거나 실패했습니다.")
        except Exception as e:
            return False, tr('압축 해제 실패: {e}').format(e=e)
        _ph(tr("파일 확인 중…"), 100)
        src = tmp / neural_tts.MODEL_INNER
        if not neural_tts.model_ready(src):
            return False, tr("받은 묶음에 음성 모델 파일이 모두 있지 않습니다. 설치하지 않았습니다.")
        (src / neural_tts.LICENSE_LOCAL).write_bytes(lic)       # 모델 라이선스 사본을 모델 곁에
        if final.exists():
            os.replace(final, old)
        os.replace(src, final)
        shutil.rmtree(old, ignore_errors=True)
    except OSError as e:
        return False, tr('저장 실패: {e}').format(e=e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return True, str(final)


# --- 설치본에 넣기 (261109-3, 릴리스 SOT §14.5 U16 — CI·build_ci.bat) -------------
def _file_sha256(path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_voice(voices: Path) -> bool:
    """`voices\\supertonic-3-int8` 에 모델 7개와 라이선스 사본이 있는가(설치본·휴대용에 든 것의 확인)."""
    from viewer.study import neural_tts
    d = Path(voices) / neural_tts.MODEL_DIRNAME
    return neural_tts.model_ready(d) and (d / neural_tts.LICENSE_LOCAL).is_file()


def stage_voice(archive, license_file, voices, *, sha256: str = "", license_sha256: str = "") -> tuple[bool, str]:
    """components 릴리스에서 받은 두 자산을 **고정 SHA-256** 으로 확인하고 `voices` 아래에 푼다(CI 'Stage natural voice').
    해시가 다르면 아무것도 쓰지 않는다. 풀기는 구성요소 창과 같은 `_place_voice`."""
    from viewer.study import neural_tts
    want = (sha256 or neural_tts.MODEL_SHA256).lower()
    lic_want = (license_sha256 or neural_tts.LICENSE_SHA256).lower()
    try:
        if _file_sha256(archive) != want:
            return False, "model archive SHA-256 mismatch"
        lic = Path(license_file).read_bytes()
    except OSError as e:
        return False, "read failed: %s" % e
    import hashlib
    if hashlib.sha256(lic).hexdigest() != lic_want:
        return False, "license SHA-256 mismatch"
    base = Path(voices)
    base.mkdir(parents=True, exist_ok=True)
    return _place_voice(Path(archive), lic, base)


def bundle_voice(src_voices, dest_voices) -> int:
    """빌드 끝에 모델 폴더 하나만 `dist\\PolyPDF\\voices` 로 복사(build_ci.bat). 0 복사함 · 3 원본 없음(경고) · 1 실패."""
    import shutil
    from viewer.study import neural_tts
    if not check_voice(src_voices):
        return 3
    src = Path(src_voices) / neural_tts.MODEL_DIRNAME
    dst = Path(dest_voices) / neural_tts.MODEL_DIRNAME
    try:
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".*", "*.part"))
    except OSError:
        return 1
    return 0 if check_voice(dest_voices) else 1


# --- 261202-1(텍스트 창 SOT §11·릴리스 SOT §14.5 U16): 오프라인 번역 모델 — 자연 음성과 같은 길 ---------------
def check_mt(mt: Path) -> bool:
    """`mt\\` 에 두 모델 폴더(파일 넷씩)와 출처 표시 NOTICE 가 있는가."""
    from viewer.study import offline_mt
    d = Path(mt)
    return (all(offline_mt.model_ready(p, d / offline_mt.MODELS[p]) for p in offline_mt.PAIRS)
            and (d / offline_mt.NOTICE).is_file())


def _place_mt(archive: Path, base: Path, progress=None) -> tuple[bool, str]:
    """해시를 이미 확인한 묶음(zip) → `base\\`(= 설치 폴더\\mt). 임시 폴더에 풀고 확인한 뒤 제자리로 —
    어느 단계든 실패하면 기존 모델은 그대로."""
    import shutil
    from viewer.study import offline_mt
    _ph = _phase_fn(progress)
    base = Path(base)
    tmp = base.parent / (".unpack_mt")
    old = base.parent / (".old_mt")
    for p in (tmp, old):
        shutil.rmtree(p, ignore_errors=True)
    try:
        _ph(tr("푸는 중…"), -1)
        with zipfile.ZipFile(archive) as zf:
            root = tmp.resolve()
            for info in zf.infolist():                 # zip slip 막기 — 풀 자리 밖을 가리키는 이름은 거절
                dest = (tmp / info.filename).resolve()
                if root != dest and root not in dest.parents:
                    return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
            zf.extractall(tmp)
        if not check_mt(tmp):
            return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
        if base.exists():
            base.rename(old)
        tmp.rename(base)
        shutil.rmtree(old, ignore_errors=True)
    except (OSError, zipfile.BadZipFile) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if old.exists() and not base.exists():
            try:
                old.rename(base)
            except OSError:
                pass
        return False, tr('저장 실패: {e}').format(e=e)
    return True, tr("설치했습니다 — {name}").format(name=offline_mt.ENGINE_NAME)


def install_mt(repo: str = "", progress=None, *, url: str = "", sha256: str = "") -> tuple[bool, str]:
    """components 릴리스의 번역 모델 묶음을 **고정 SHA-256** 으로 확인하고 설치 폴더\\mt 에 둔다(구성요소 창)."""
    from viewer.study import offline_mt
    want = (sha256 or offline_mt.MT_SHA256).lower()
    if not want:
        return False, tr("이 판에는 번역 모델 내려받기가 아직 없습니다.")
    if not url:
        url = _assets(repo_or_default(repo)).get(offline_mt.MT_ARCHIVE, "")
    if not url:
        return False, tr("릴리스에서 파일을 찾지 못했습니다: {name}").format(name=offline_mt.MT_ARCHIVE)
    base = offline_mt.mt_dir()
    try:
        base.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return False, tr('저장 실패: {e}').format(e=e)
    part = base.parent / (offline_mt.MT_ARCHIVE + ".part")
    _ph = _phase_fn(progress)
    try:
        got = _download_to(url, part, progress)
        if got is None:
            return False, tr("다운로드가 취소되었거나 실패했습니다.")
        _ph(tr("무결성 확인 중…"), 100)
        if got.lower() != want:
            return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
        return _place_mt(part, base, progress)
    finally:
        try:
            part.unlink()
        except OSError:
            pass


def stage_mt(archive, mt, *, sha256: str = "") -> tuple[bool, str]:
    """CI 'Stage translation models' — components 의 묶음을 고정 SHA-256 으로 확인하고 `mt` 에 푼다. 다르면 아무것도 쓰지 않는다."""
    from viewer.study import offline_mt
    want = (sha256 or offline_mt.MT_SHA256).lower()
    if not want:
        return False, "MT_SHA256 not pinned"
    try:
        if _file_sha256(archive) != want:
            return False, "mt archive SHA-256 mismatch"
    except OSError as e:
        return False, "read failed: %s" % e
    Path(mt).parent.mkdir(parents=True, exist_ok=True)
    return _place_mt(Path(archive), Path(mt))


def bundle_mt(src_mt, dest_mt) -> int:
    """빌드 끝에 `mt` 폴더를 `dist\\<EXE>\\mt` 로 복사(build_ci.bat). 0 복사함 · 3 원본 없음(경고) · 1 실패."""
    import shutil
    if not check_mt(src_mt):
        return 3
    dst = Path(dest_mt)
    try:
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(Path(src_mt), dst, ignore=shutil.ignore_patterns(".*", "*.part"))
    except OSError:
        return 1
    return 0 if check_mt(dst) else 1


# --- 261202-3(단어학습 SOT §14.26·릴리스 SOT §14.5 U16): 수식 OCR 모델 — 번역 모델과 같은 길 -------------------------
def math_installed() -> bool:
    """수식 OCR 엔진(onnxruntime)과 두 모델·출처 표시가 있는가."""
    try:
        from viewer import math_ocr
        return math_ocr.engine_importable() and check_math(math_ocr.math_dir())
    except Exception:
        return False


def check_math(d) -> bool:
    """`mathocr\\` 에 위치 찾기·인식 모델 파일과 출처 표시 NOTICE 가 있는가."""
    from viewer import math_ocr
    d = Path(d)
    return math_ocr.models_ready(d) and (d / math_ocr.NOTICE).is_file()


def _place_math(archive: Path, base: Path, progress=None) -> tuple[bool, str]:
    """해시를 이미 확인한 묶음(zip) → `base\\`(= 설치 폴더\\mathocr). 임시 폴더에 풀고 확인한 뒤 제자리로(`_place_mt` 와 같은 순서)."""
    import shutil
    from viewer import math_ocr
    _ph = _phase_fn(progress)
    base = Path(base)
    tmp = base.parent / ".unpack_mathocr"
    old = base.parent / ".old_mathocr"
    bad = tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
    for p in (tmp, old):
        shutil.rmtree(p, ignore_errors=True)
    try:
        _ph(tr("푸는 중…"), -1)
        with zipfile.ZipFile(archive) as zf:
            root = tmp.resolve()
            for info in zf.infolist():                 # zip slip 막기
                dest = (tmp / info.filename).resolve()
                if root != dest and root not in dest.parents:
                    return False, bad
            zf.extractall(tmp)
        if not check_math(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
            return False, bad
        if base.exists():
            try:
                math_ocr.close()                       # 261204-3(단어학습 SOT §14.26): 살아 있는 자식이 옛 모델 폴더를 쥐지 않게
            except Exception:
                pass
            base.rename(old)
        tmp.rename(base)
        shutil.rmtree(old, ignore_errors=True)
    except (OSError, zipfile.BadZipFile) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if old.exists() and not base.exists():
            try:
                old.rename(base)
            except OSError:
                pass
        return False, tr('저장 실패: {e}').format(e=e)
    return True, tr("설치했습니다 — {name}").format(name=math_ocr.ENGINE_NAME)


def install_math(repo: str = "", progress=None, *, url: str = "", sha256: str = "") -> tuple[bool, str]:
    """components 릴리스의 수식 OCR 모델 묶음을 **고정 SHA-256** 으로 확인하고 설치 폴더\\mathocr 에 둔다(구성요소 창)."""
    from viewer import math_ocr
    want = (sha256 or math_ocr.MATH_SHA256).lower()
    if not want:
        return False, tr("이 판에는 수식 OCR 모델 내려받기가 아직 없습니다.")
    if not url:
        url = _assets(repo_or_default(repo)).get(math_ocr.MATH_ARCHIVE, "")
    if not url:
        return False, tr("릴리스에서 파일을 찾지 못했습니다: {name}").format(name=math_ocr.MATH_ARCHIVE)
    base = math_ocr.math_dir()
    try:
        base.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return False, tr('저장 실패: {e}').format(e=e)
    part = base.parent / (math_ocr.MATH_ARCHIVE + ".part")
    _ph = _phase_fn(progress)
    try:
        got = _download_to(url, part, progress)
        if got is None:
            return False, tr("다운로드가 취소되었거나 실패했습니다.")
        _ph(tr("무결성 확인 중…"), 100)
        if got.lower() != want:
            return False, tr("받은 파일이 손상되었거나 바뀌었습니다(무결성 검증 실패). 설치하지 않았습니다.")
        return _place_math(part, base, progress)
    finally:
        try:
            part.unlink()
        except OSError:
            pass


def stage_math(archive, dest, *, sha256: str = "") -> tuple[bool, str]:
    """CI 'Stage math OCR models' — 묶음을 고정 SHA-256 으로 확인하고 `dest` 에 푼다. 다르면 아무것도 쓰지 않는다."""
    from viewer import math_ocr
    want = (sha256 or math_ocr.MATH_SHA256).lower()
    if not want:
        return False, "MATH_SHA256 not pinned"
    try:
        if _file_sha256(archive) != want:
            return False, "math archive SHA-256 mismatch"
    except OSError as e:
        return False, "read failed: %s" % e
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    return _place_math(Path(archive), Path(dest))


def bundle_math(src, dest) -> int:
    """빌드 끝에 `mathocr` 폴더를 `dist\\<EXE>\\mathocr` 로 복사(build_ci.bat). 0 복사함 · 3 원본 없음(경고) · 1 실패."""
    import shutil
    if not check_math(src):
        return 3
    dst = Path(dest)
    try:
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(Path(src), dst, ignore=shutil.ignore_patterns(".*", "*.part"))
    except OSError:
        return 1
    return 0 if check_math(dst) else 1


# --- 261211-122(동영상 보기 SOT §4.16·릴리스 SOT §14.5 U16): 자막 만들기 음성 인식 모델 — 번역 모델과 같은 길 -----------
def check_asr(asr: Path) -> bool:
    """`asr\\` 에 Whisper small int8 세 파일과 출처 표시 NOTICE 가 있는가."""
    from viewer import video_asr
    d = Path(asr)
    return video_asr.model_ready(d / video_asr.MODEL_DIRNAME) and (d / video_asr.NOTICE).is_file()


def _place_asr(archive: Path, base: Path) -> tuple[bool, str]:
    """해시를 이미 확인한 묶음(zip) → `base\\`(= 설치 폴더\\asr). 임시 폴더에 풀고(zip slip 거름) 확인한 뒤 제자리로 —
    어느 단계든 실패하면 기존 모델은 그대로(`_place_mt` 와 같은 순서)."""
    import shutil
    base = Path(base)
    tmp = base.parent / ".unpack_asr"
    old = base.parent / ".old_asr"
    for p in (tmp, old):
        shutil.rmtree(p, ignore_errors=True)
    try:
        with zipfile.ZipFile(archive) as zf:
            root = tmp.resolve()
            for info in zf.infolist():
                dest = (tmp / info.filename).resolve()
                if root != dest and root not in dest.parents:
                    return False, "zip entry outside target"
            zf.extractall(tmp)
        if not check_asr(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
            return False, "asr files missing"
        if base.exists():
            base.rename(old)
        tmp.rename(base)
        shutil.rmtree(old, ignore_errors=True)
    except (OSError, zipfile.BadZipFile) as e:
        shutil.rmtree(tmp, ignore_errors=True)
        if old.exists() and not base.exists():
            try:
                old.rename(base)
            except OSError:
                pass
        return False, "unpack failed: %s" % e
    return True, "ok"


def stage_asr(archive, asr, *, sha256: str = "") -> tuple[bool, str]:
    """CI 'Stage speech recognition model' — components 의 묶음을 고정 SHA-256 으로 확인하고 `asr` 에 푼다. 다르면 아무것도 쓰지 않는다."""
    from viewer import video_asr
    want = (sha256 or video_asr.ASR_SHA256).lower()
    if not want:
        return False, "ASR_SHA256 not pinned"
    try:
        if _file_sha256(archive) != want:
            return False, "asr archive SHA-256 mismatch"
    except OSError as e:
        return False, "read failed: %s" % e
    Path(asr).parent.mkdir(parents=True, exist_ok=True)
    return _place_asr(Path(archive), Path(asr))


def bundle_asr(src_asr, dest_asr) -> int:
    """빌드 끝에 `asr` 폴더를 `dist\\<EXE>\\asr` 로 복사(build_ci.bat). 0 복사함 · 3 원본 없음(경고) · 1 실패."""
    import shutil
    if not check_asr(src_asr):
        return 3
    dst = Path(dest_asr)
    try:
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(Path(src_asr), dst, ignore=shutil.ignore_patterns(".*", "*.part", "~*"))
    except OSError:
        return 1
    return 0 if check_asr(dst) else 1


if __name__ == "__main__":                               # CI·build_ci.bat 가 부른다
    import sys
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "verify":                  # 261108-12: verify <이름> <파일>
        ok = verify_file(a[1], a[2])
        print("%s SHA-256 %s" % (a[1], "ok" if ok else "MISMATCH"))
        sys.exit(0 if ok else 1)
    if len(a) == 4 and a[0] == "stage-voice":             # 261109-3: stage-voice <묶음> <라이선스> <voices 폴더>
        ok, msg = stage_voice(a[1], a[2], a[3])
        print("stage-voice %s: %s" % ("ok" if ok else "FAILED", msg))
        sys.exit(0 if ok else 1)
    if len(a) == 3 and a[0] == "bundle-voice":            # 261109-3: bundle-voice <원본 voices> <dist voices>
        rc = bundle_voice(a[1], a[2])
        print("bundle-voice %s" % {0: "ok", 3: "SKIPPED (no model in %s)" % a[1]}.get(rc, "FAILED"))
        sys.exit(rc)
    if len(a) == 2 and a[0] == "check-voice":             # 261109-3: check-voice <voices 폴더>
        ok = check_voice(a[1])
        print("check-voice %s: %s" % ("ok" if ok else "MISSING", a[1]))
        sys.exit(0 if ok else 1)
    if len(a) == 3 and a[0] == "stage-mt":                # 261202-1: stage-mt <묶음 zip> <mt 폴더>
        ok, msg = stage_mt(a[1], a[2])
        # 성공 글은 화면 문구(한글·—)라 cp949 콘솔에서 print 가 깨진다 — 성공은 ASCII 로만
        print("stage-mt ok" if ok else ("stage-mt FAILED: %s" % msg).encode("ascii", "replace").decode())
        sys.exit(0 if ok else 1)
    if len(a) == 3 and a[0] == "bundle-mt":               # 261202-1: bundle-mt <원본 mt> <dist mt>
        rc = bundle_mt(a[1], a[2])
        print("bundle-mt %s" % {0: "ok", 3: "SKIPPED (no models in %s)" % a[1]}.get(rc, "FAILED"))
        sys.exit(rc)
    if len(a) == 2 and a[0] == "check-mt":                # 261202-1: check-mt <mt 폴더>
        ok = check_mt(a[1])
        print("check-mt %s: %s" % ("ok" if ok else "MISSING", a[1]))
        sys.exit(0 if ok else 1)
    if len(a) == 3 and a[0] == "stage-math":              # 261202-3: stage-math <묶음 zip> <mathocr 폴더>
        ok, msg = stage_math(a[1], a[2])
        print("stage-math ok" if ok else ("stage-math FAILED: %s" % msg).encode("ascii", "replace").decode())
        sys.exit(0 if ok else 1)
    if len(a) == 3 and a[0] == "bundle-math":             # 261202-3: bundle-math <원본 mathocr> <dist mathocr>
        rc = bundle_math(a[1], a[2])
        print("bundle-math %s" % {0: "ok", 3: "SKIPPED (no models in %s)" % a[1]}.get(rc, "FAILED"))
        sys.exit(rc)
    if len(a) == 2 and a[0] == "check-math":              # 261202-3: check-math <mathocr 폴더>
        ok = check_math(a[1])
        print("check-math %s: %s" % ("ok" if ok else "MISSING", a[1]))
        sys.exit(0 if ok else 1)
    if len(a) == 3 and a[0] == "stage-asr":               # 261211-122: stage-asr <묶음 zip> <asr 폴더>
        ok, msg = stage_asr(a[1], a[2])
        print("stage-asr ok" if ok else ("stage-asr FAILED: %s" % msg).encode("ascii", "replace").decode())
        sys.exit(0 if ok else 1)
    if len(a) == 3 and a[0] == "bundle-asr":              # 261211-122: bundle-asr <원본 asr> <dist asr>
        rc = bundle_asr(a[1], a[2])
        print("bundle-asr %s" % {0: "ok", 3: "SKIPPED (no model in %s)" % a[1]}.get(rc, "FAILED"))
        sys.exit(rc)
    if len(a) == 2 and a[0] == "check-asr":               # 261211-122: check-asr <asr 폴더>
        ok = check_asr(a[1])
        print("check-asr %s: %s" % ("ok" if ok else "MISSING", a[1]))
        sys.exit(0 if ok else 1)
    print("usage: python -m viewer.components verify <name> <file> | stage-voice <archive> <license> <voices>"
          " | bundle-voice <src voices> <dest voices> | check-voice <voices>")
    sys.exit(2)
