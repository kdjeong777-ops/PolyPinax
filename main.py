"""PolyPDF - 진입점."""
from __future__ import annotations
import sys
import os
import shutil
import time
from pathlib import Path


def _ensure_module_search_path() -> None:
    """`viewer` 패키지 위치를 sys.path 에 보장.

    - 일반 실행: main.py 가 있는 폴더(= 프로젝트 루트)를 sys.path 에 추가.
    - PyInstaller --onefile: 부팅 시 `_MEIPASS` 임시 폴더에 해제된 모듈 위치를 추가.

    빌드시 `--hidden-import viewer.app` 이 있어도 PyInstaller 가
    local `viewer` 패키지를 표준 import 로 못 찾으면 일부 모듈이 번들에서 누락될 수 있음.
    그 경우 _MEIPASS 안에 viewer/ 가 풀려 있으므로 sys.path 추가만으로 복구 가능.
    """
    if getattr(sys, 'frozen', False):
        # PyInstaller onefile 부팅 후 해제 디렉토리
        base = getattr(sys, '_MEIPASS', None) or os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    if base and base not in sys.path:
        sys.path.insert(0, base)


_ensure_module_search_path()

# 261009-16(응답성 SOT §4 ③): 한국어 띄어쓰기(kiwi) 자식 프로세스로 불렸으면 — PyQt 를 싣기 **전에** 여기서 끝낸다.
#   kiwi 를 짓는 1.2초 동안 GIL 을 쥐어 창이 섰다. 다른 프로세스면 GIL 을 나누지 않는다(`viewer/kiwi_space.py`).
if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "--kiwi-space-server":
    from viewer.kiwi_space import serve
    serve(sys.argv[2])
    os._exit(0)
# 261009-19(응답성 SOT §4 ③): 색인 자식 프로세스 — 같은 까닭(PyMuPDF 의 C 호출이 GIL 을 쥔다). 창은 띄우지 않는다.
if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "--index-server":
    from viewer.index_proc import serve as _index_serve
    _index_serve(sys.argv[2])
    os._exit(0)
# 261014-13(형식 변환 SOT §4.1): 형식 변환 자식 프로세스(pdf2docx — 순수 파이썬이라 느리고 크다). 창은 띄우지 않는다.
if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "--convert-server":
    from viewer.convert.proc import serve as _convert_serve
    _convert_serve(sys.argv[2])
    os._exit(0)
# 261202-3(단어학습 SOT §14.26): 수식 OCR 자식 프로세스 — onnxruntime 이 자연 음성과 같은 이름 DLL 이라 이 프로세스에 싣지 않는다.
if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "--math-server":
    from viewer.math_ocr import serve as _math_serve
    _math_serve(sys.argv[2])
    os._exit(0)
# 261211-185(발표 SOT §6.11): 타이틀 PDF 쪽 그리기 자식 프로세스 — 무거운 도면이 GIL 을 쥐어 발표 창이 섰다. 창은 띄우지 않는다.
if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "--title-pdf-server":
    from viewer.title_pdf import serve as _title_serve
    _title_serve(sys.argv[2])
    os._exit(0)
# 261017(가상 프린터 SOT §4.5): 가상 프린터 설치·제거·상태 — 설치 프로그램과 도구 메뉴가 부른다. 창은 띄우지 않는다.
if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "--vprinter":
    from viewer.vprinter import run_cli as _vprinter_cli
    _rc = _vprinter_cli(sys.argv[2:])
    if sys.stdout is not None:                  # 설치본(창 전용)에는 표준 출력이 없다 — flush 가 예외를 내면 오류 창이 설치 프로그램을 붙든다(261017)
        sys.stdout.flush()
    os._exit(_rc)
# 261201-9(마스터 §14.10 '제거 프로그램'): 제거 프로그램이 이 설치 폴더를 가리키는 HKCU 기본 앱 키를 지울 때 부른다. 창은 띄우지 않는다.
if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "--default-apps":
    from viewer.pdf_default import run_cli as _default_apps_cli
    os._exit(_default_apps_cli(sys.argv[2:]))
# 261020-2(긴급, 릴리스 SOT §5): 빌드본 자가 시험 — 시작 때 싣는 모듈을 그대로 싣고 PDF 하나를 만들어 본 뒤 결과를 파일에 적는다.
#   CI 가 빌드 직후 돌려 '설치본이 시작하자마자 꺼짐'(PyMuPDF 2.0 의 빠진 모델 파일, beta.293)을 릴리스 전에 잡는다. 창은 띄우지 않는다.
if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
    _out = sys.argv[2]
    try:
        import fitz as _fz
        _d = _fz.open()
        _d.new_page().insert_text((72, 72), "selftest")
        _txt = _d[0].get_text()
        _d.close()
        from PyQt6.QtWidgets import QApplication as _QA       # noqa: F401
        import viewer.app as _va                              # noqa: F401 — 창 코드가 끄는 모듈 전부
        from viewer import __version__ as _ver
        # 261104-2(사진 보기 SOT 4.9): HEIC 해독기 — 빌드 묶음에 DLL(libheif·libde265)이 빠지면 여기서 실패한다
        import pi_heif as _ph
        _heif = "heif %s" % _ph.libheif_version()
        # 261104-14(사진 보기 SOT 4.9·§6.3, 릴리스 SOT 점검 목록): Qt 그림 플러그인 — 사진 썸네일·움직이는 그림이 쓴다.
        #   빌드 묶음에 imageformats(qjpeg·qtiff·qwebp·qgif)가 빠지면 사진이 열리지 않으므로 작은 그림을 실제로 풀어 본다
        import io as _io
        from PyQt6.QtCore import QCoreApplication as _QC, QByteArray as _QB
        from PyQt6.QtGui import QImage as _QI
        from PIL import Image as _PI
        _qa = _QC.instance() or _QC([sys.argv[0]])
        _ok = []
        for _fmt, _pil in (("jpeg", "JPEG"), ("tiff", "TIFF"), ("webp", "WEBP"), ("gif", "GIF")):
            _b = _io.BytesIO()
            _PI.new("RGB", (4, 3), (10, 20, 30)).save(_b, _pil)
            _q = _QI()
            if not (_q.loadFromData(_QB(_b.getvalue()), _fmt.upper()) and _q.width() == 4):
                raise RuntimeError("Qt 그림 플러그인 없음: " + _fmt)
            _ok.append(_fmt)
        _qimg = "qimg " + ",".join(_ok)
        # 261108-28(영상·음성 SOT §1.10, 릴리스 SOT §5): 자연 음성 엔진 — sherpa_onnx 를 실으면 onnxruntime.dll 까지 실린다.
        #   빌드 묶음에 DLL 이 빠지면 여기서 실패한다(261020-2 같은 '켜자마자 꺼짐' 을 빌드본에서 먼저 잡는다)
        import sherpa_onnx as _so
        _so.OfflineTtsConfig()
        _sherpa = "sherpa %s" % getattr(_so, "__version__", "?")
        # 261120-78(릴리스 SOT §5): Windows 내장 OCR·얼굴 찾기(PyWinRT) — 빌드 묶음에 winrt 하위 모듈이 빠지면 여기서 실패한다
        #   (명함 얼굴 썸네일·보조 OCR 은 오류를 삼켜 조용히 빠지므로 빌드본에서 먼저 잡는다)
        from winrt.windows.media.faceanalysis import FaceDetector as _FDt   # noqa: F401
        from winrt.windows.media.ocr import OcrEngine as _OEn               # noqa: F401
        from winrt.windows.graphics.imaging import SoftwareBitmap as _SBm   # noqa: F401
        _winrt = "winrt face=%s" % bool(_FDt.is_supported)
        # 261203-20(릴리스 SOT §14.2·§14.5 U16): 번역 엔진 — CTranslate2(libiomp5md 등 DLL)·SentencePiece 가 빌드 묶음에 빠지면
        #   [번역] 이 조용히 빈다. CI 의 'Verify translation bundle' 은 모델 파일만 보므로 엔진은 여기서 싣는다
        import ctranslate2 as _ct2
        import sentencepiece as _spm                          # noqa: F401
        _mt = "mt %s" % getattr(_ct2, "__version__", "?")
        # 261203-20: 수식 OCR — onnxruntime 1.32.0 은 자식(--math-server)에서만 싣는다(자연 음성의 onnxruntime 과 이름이 같다).
        #   모델이 있으면 자식을 실제로 띄워 'ready' 를 한 번 받는다(DLL·모델 읽기까지). 없으면(개발 실행) nomodel — CI 는 math ready 를 요구
        from viewer import math_ocr as _mo
        if _mo.models_ready():
            if not _mo._boot():
                raise RuntimeError("수식 OCR 자식이 ready 를 보내지 않음(--math-server)")
            _mo._retire()
            _math = "math ready"
        else:
            _math = "math nomodel"
        # 261211-187(발표 SOT §6.11): 타이틀 PDF 자식 — 못 뜨면 조용히 물러서(무거운 쪽에서 멈춤) 빌드본에서 먼저 잡는다
        from viewer import title_pdf as _tp
        _tp.child_check()
        with open(_out, "w", encoding="utf-8") as _f:
            _f.write("ok %s pymupdf %s %s %s %s %s %s %s titlepdf ready %s\n" % (_ver, _fz.VersionBind, _heif, _qimg, _sherpa, _winrt,
                                                               _mt, _math, "text" if "selftest" in _txt else "notext"))
        os._exit(0)
    except BaseException:
        import traceback as _tb
        with open(_out, "w", encoding="utf-8") as _f:
            _f.write("fail\n" + _tb.format_exc())
        os._exit(1)

# 260606-28: 무거운 import(fitz/viewer.app→kiwipiepy·study 등)는 스플래시 표시 후로
# 미뤄 클릭 즉시 중앙 아이콘이 뜨도록 함. 여기선 가벼운 PyQt 만 선로딩.
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from viewer.resources_path import resource_path
from viewer.branding import APP_ID, APP_NAME   # 261114-6(마스터 §1.1): 보이는 이름 / 내부 ID(설정 폴더 이름 — 이사 스위치 MOVED 가 정한다)
from viewer import branding as _branding


def _profile() -> str:
    """261009-19(마스터 §14.2.1·§14.5 U19): `POLYPDF_PROFILE=test` 면 앱 이름이 `PolyPDF-test` — 설정·색인·창 기록·QSettings 가
    **사용자 실제 폴더와 갈린다**. 시험 도구가 실제 설정을 백업·복원·삭제하다 사용자 색인을 지운 일이 있었다
    (Claude 앱 셸은 설정 폴더 복사본을 보는데 삭제는 실제 폴더에 닿았다). 영문·숫자·`-_` 만, 32자까지."""
    import re
    return re.sub(r"[^A-Za-z0-9_-]", "", os.environ.get("POLYPDF_PROFILE", ""))[:32]


APP_USER_MODEL_ID = _branding.AUMID     # 261114-8: 이사 판부터 LocalTools.PolyPinax(설치본 바로가기와 같게)


def _set_app_user_model_id(suffix: str = "") -> str:
    """261016-7(마스터 §14.2, 사용자 보고 '업데이트 뒤 작업 표시줄에 흰 백지'): 작업 표시줄 앱 ID 를 정한다 — **창을 만들기 전에**.

    ID 가 없으면 작업 표시줄은 창에 건 아이콘 대신 **exe 아이콘을 Windows 아이콘 캐시에서** 찾는다. 업데이트는 '제거 → 설치' 라
    exe 가 잠시 없는 사이 캐시가 빈 아이콘을 잡으면 흰 백지가 남았다(설치 끝 `ie4uinit -show`·exe 시각 바꾸기로는 Windows 11 에서
    되풀이). ID 를 주면 작업 표시줄이 **창 아이콘**(앱에 든 icon.png)을 쓴다. 시작 메뉴 바로가기도 같은 ID(설치 프로그램 [Icons]).
    시험 프로필은 다른 ID — 시험 창이 사용자 창과 한 단추로 묶이지 않게. 정한 ID(실패하면 '')."""
    aid = APP_USER_MODEL_ID + suffix + ("." + _profile() if _profile() else "")   # suffix '.Bizcard' = 명함 프로그램(명함 SOT §5.27)
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        if ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(aid)) != 0:
            return ""
        return aid
    except Exception:
        return ""


def _setup_portable() -> str:
    """261009-22(마스터 §14.9): exe 옆에 `PolyPDF.portable` 이 있으면 모든 데이터를 `<exe 폴더>\\Data` 에 둔다(휴대용).
    설정·색인·사전·스크린샷(`settings_store._DIR_OVERRIDE`), 창 위치 등 QSettings(레지스트리 대신 INI), 도구 자료(`local_data_dir`).
    폴더에 쓸 수 없으면(Program Files 등) %APPDATA% 로 물러서고 안내 문구를 돌려준다(창이 뜬 뒤 상태줄에)."""
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
        else Path(os.path.abspath(__file__)).parent
    try:
        from viewer import settings_store
        if not settings_store.has_portable_marker(base):          # 261114-8: 새·옛 표식 모두
            return ""
        d = settings_store.portable_dir(base, _profile())
        if d is None:
            return "portable-readonly"
        settings_store._DIR_OVERRIDE = str(d)
        settings_store.PORTABLE = True
        from PyQt6.QtCore import QSettings
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(d))
        return "portable"
    except Exception:
        return ""


def move_profile(old: Path, new: Path, tries: int = 1, wait: float = 0.25, log=None) -> str:
    """261114-8(마스터 §1.1, 이사 판): 옛 설정 폴더 → 새 이름. 'none'(옛 폴더 없음) · 'skip'(새 폴더에 설정이 이미 있음 — 둘 다 그대로) ·
    'moved'(이름 바꿈 — 같은 드라이브라 큰 색인도 즉시, 복사하지 않는다) · 'fail'(열린 파일 등 — 옛 폴더 그대로, 부르는 쪽이 옛 폴더를 쓴다).
    옛 폴더를 지우는 일은 없다(이름만 바뀐다) — 사용자 색인을 지운 사고(마스터 §14.2.1)를 되풀이하지 않게.
    261114-23 덧붙임 2(beta.14 설치 시험): 폴더 안 파일 하나라도 다른 프로그램이 열어 두면 이름 바꾸기가 실패한다 — `tries` 번 다시 해 보고,
    `log(글)` 이 있으면 결과·Windows 오류·잠근 프로그램을 남긴다(다음 실행이 다시 해 본다)."""
    old, new = Path(old), Path(new)
    if not old.is_dir():
        return "none"
    if (new / "settings.json").exists():
        if log:
            log("skip %s → %s (new folder already has settings)" % (old, new))
        return "skip"
    err = None
    for i in range(max(1, tries)):
        try:
            if new.exists():
                if any(new.iterdir()):
                    if log:
                        log("skip %s → %s (new folder not empty)" % (old, new))
                    return "skip"                # 새 폴더에 무엇이 있으면 섞지 않는다
                new.rmdir()
            new.parent.mkdir(parents=True, exist_ok=True)
            os.rename(old, new)
            if log:
                log("moved %s → %s%s" % (old, new, (" (try %d)" % (i + 1)) if i else ""))
            return "moved"
        except OSError as e:
            err = e
            if i + 1 < tries:
                time.sleep(wait)
    if log:
        try:
            from viewer.move_fix import lock_report
            rep = lock_report(old)
        except Exception:
            rep = ""
        log("fail %s → %s — winerror=%s %s · %s" % (old, new, getattr(err, "winerror", None), getattr(err, "strerror", err), rep))
    return "fail"


def copy_reg_tree(src: str, dst: str) -> int:
    """261114-8: HKCU 의 `src` 키(옛 QSettings — 창 위치 등)를 `dst` 로 복사 → 복사한 값 수. `dst` 가 이미 있으면 0(덮지 않는다)."""
    if sys.platform != "win32":
        return 0
    import winreg
    H = winreg.HKEY_CURRENT_USER
    try:
        winreg.CloseKey(winreg.OpenKey(H, dst))
        return 0
    except OSError:
        pass
    n = 0

    def _copy(s, d):
        nonlocal n
        try:
            sk = winreg.OpenKey(H, s)
        except OSError:
            return
        with sk, winreg.CreateKey(H, d) as dk:
            i = 0
            while True:
                try:
                    name, val, typ = winreg.EnumValue(sk, i)
                except OSError:
                    break
                winreg.SetValueEx(dk, name, 0, typ, val)
                n += 1
                i += 1
            subs, i = [], 0
            while True:
                try:
                    subs.append(winreg.EnumKey(sk, i))
                except OSError:
                    break
                i += 1
        for sub in subs:
            _copy(s + "\\" + sub, d + "\\" + sub)
    _copy(src, dst)
    return n


def dev_profile_dirs(old_set: Path, new_set: Path, old_local: Path, new_local: Path) -> dict:
    """261114-23: 개발 실행이 쓸 폴더 — 아무것도 옮기지 않는다. 새 이름 폴더에 설정이 없고 옛 폴더가 있으면 옛 폴더(문자열), 아니면 None.
    도구 자료 폴더(%LOCALAPPDATA%)도 같은 규칙(새 폴더가 없을 때만 옛 폴더)."""
    s = str(old_set) if (Path(old_set).is_dir() and not (Path(new_set) / "settings.json").exists()) else None
    l = str(old_local) if (Path(old_local).is_dir() and not Path(new_local).is_dir()) else None
    return {"settings": s, "local": l}


def _move_to_new_name() -> None:
    """261114-8(이사 판, `branding.MOVED`): 옛 이름(PolyPDF)의 설정 폴더·도구 자료 폴더·창 위치(QSettings)를 새 이름으로 한 번 옮긴다.
    스위치가 꺼져 있거나 시험 프로필·휴대용이면 하지 않는다. 옮기지 못한 설정 폴더는 그 실행에서 옛 폴더를 쓴다(`_DIR_OVERRIDE`)."""
    if not _branding.MOVED or _profile():
        return
    try:
        from viewer import settings_store as _ss
        if _ss.PORTABLE:
            return
        from PyQt6.QtCore import QStandardPaths
        new_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
        old_dir = new_dir.parent / _branding.OLD_ID
        la = Path(os.environ.get("LOCALAPPDATA") or str(Path.home()))
        if not getattr(sys, "frozen", False):
            # 261114-23: 개발 실행(.venv main.py)은 옮기지 않는다 — 깔린 옛 판(PolyPDF)이 같은 폴더를 쓰고 있어, 개발 실행이 옮기면
            #   옛 판이 빈 설정·빈 색인으로 뜬다. 새 폴더에 설정이 없으면 옛 폴더를 그대로 함께 쓴다(옮기기는 이사 판 설치본이 한다).
            plan = dev_profile_dirs(old_dir, new_dir, la / _branding.OLD_ID, la / _branding.APP_ID)
            if plan["settings"]:
                _ss._DIR_OVERRIDE = plan["settings"]
            if plan["local"]:
                _ss._LOCAL_DIR_OVERRIDE = plan["local"]
            return
        from viewer.move_fix import move_log
        _log = lambda t: move_log(new_dir.parent, t)   # 261114-23 덧붙임 2: %APPDATA%\LocalTools\<APP_ID>-move.log (두 폴더 밖)
        if move_profile(old_dir, new_dir, tries=3, log=_log) == "fail":
            _ss._DIR_OVERRIDE = str(old_dir)     # 이번 실행은 옛 폴더로 — 다음 실행에서 다시 옮겨 본다
        if move_profile(la / _branding.OLD_ID, la / _branding.APP_ID, tries=3, log=_log) == "fail":
            _ss._LOCAL_DIR_OVERRIDE = str(la / _branding.OLD_ID)   # 261114-23: 도구 자료(사용자 tessdata 등)도 이번 실행은 옛 폴더로
        copy_reg_tree(r"Software\LocalTools\%s" % _branding.OLD_ID, r"Software\LocalTools\%s" % _branding.APP_ID)
    except Exception:
        pass


def _repair_progids() -> None:
    """261114-8(이사 판): HKCU 의 옛 ProgID 명령이 없어진 실행 파일(옛 이름·옛 폴더)을 가리키면 지금 실행 파일로 — 휴대용 포함.
    빌드된 실행본·이사 스위치가 켜졌을 때만, 레지스트리 값 몇 개라 가볍다."""
    if not _branding.MOVED or _profile() or not getattr(sys, "frozen", False):
        return
    try:
        # 261201-9(마스터 §14.10 '시작 때 죽은 등록 정리'): 없는 실행 파일을 가리키는 HKCU 키 — 설치판 PDF 는 지우고(HKLM 이 이어받음),
        #   그 밖(사진·휴대용 PDF)은 이 exe 로 고친다(종전 repair_user_progids), 죽은 Applications\<옛·새 EXE_NAME> 도
        from viewer.pdf_default import Reg, clean_dead_user_keys, installed_for
        _reg = Reg()
        clean_dead_user_keys(_reg, sys.executable, installed_for(sys.executable, _reg))
    except Exception:
        pass
    try:
        # 261120-16(사진 SOT §4.45 '파일 아이콘'): 이미 등록한 사진 ProgID 의 아이콘을 파랑 사진 아이콘으로(다르면만, 탐색기에 알림)
        from viewer.pdf_default import Reg
        from viewer.photo_default import fix_icons
        fix_icons(Reg(), sys.executable)
    except Exception:
        pass
    try:
        # 261114-23 덧붙임 2(beta.14 설치 시험): 옛 Program Files\PolyPDF 가 지워져 죽은 사용자 바로가기·작업 표시줄 고정을 지금 실행 파일로
        from viewer.move_fix import repair_shortcuts, shortcut_folders, move_log, installed_start_link
        # 261115-25: 설치본(휴대용 아님)이고 설치본 시작 메뉴 바로가기가 있으면 사용자 시작 메뉴의 옛 바로가기는 지운다(겹침·제거 뒤 남음).
        #   휴대용 판은 종전대로 고친다(그 바로가기가 휴대용 실행 파일을 가리키게)
        from viewer import settings_store as _ss_sc
        done = repair_shortcuts(sys.executable, shortcut_folders(), aumid=_branding.AUMID,
                                installed_start=(not _ss_sc.PORTABLE) and installed_start_link().exists())
        for a, b in done:
            from PyQt6.QtCore import QStandardPaths
            move_log(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)).parent,
                     "shortcut %s → %s" % (a, b or "(removed)"))
    except Exception:
        pass


REPAIR_DELAY_MS = 4000      # 261201-18: 창이 뜨고 첫 복원·첫 쪽이 지난 뒤(응답성 SOT §4.2)


def _repair_progids_job() -> None:
    """배경 스레드 본문 — 그 스레드에서 COM 을 초기화하고 `_repair_progids`(바로가기 `WScript.Shell`·셸 링크는 COM)."""
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except Exception:
        pythoncom = None
    try:
        _repair_progids()
    finally:
        if pythoncom is not None:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def _start_repair_bg():
    """261201-18(응답성 SOT §4.2): 이사 판 뒷손질(레지스트리·바로가기)을 배경 스레드 하나로 — 종전 스플래시 중 메인에서
    `win32com` 첫 import·`.lnk` 마다 COM 으로 약 0.2초 시작을 늦췄다. 앱은 그 결과를 쓰지 않는다."""
    import threading
    t = threading.Thread(target=_repair_progids_job, name="startup-repair", daemon=True)
    t.start()
    return t


def _migrate_appdata() -> None:
    """v1.6.15: 프로그램명 변경(Smart PDF Viewer→PolyPDF)으로 AppData 경로가
    바뀌므로, 기존 settings.json/index.db/스크린샷을 신 폴더로 1회 복사.

    setApplicationName 호출 이후에만 정확한 신 경로를 얻을 수 있음.
    구 폴더는 보존(삭제 안 함). 실패해도 앱은 계속.
    """
    if _profile():
        return                       # 261009-19: 시험 프로필은 옛 폴더를 끌어오지 않는다
    try:
        from viewer import settings_store as _ss
        if _ss.PORTABLE:
            return                   # 261009-22: 휴대용은 PC 의 옛 폴더를 끌어오지 않는다
    except Exception:
        pass
    try:
        from PyQt6.QtCore import QStandardPaths
        new_dir = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppDataLocation))
        old_dir = new_dir.parent / "Smart PDF Viewer"
        if old_dir.exists() and not (new_dir / "settings.json").exists():
            new_dir.mkdir(parents=True, exist_ok=True)
            shutil.copytree(old_dir, new_dir, dirs_exist_ok=True)
    except Exception:
        pass


def _study_selftest(pdf_path: str) -> None:
    """frozen 진단: study 파이프라인(OCR+kiwipiepy+vocab)을 GUI 없이 실행해 로그 기록.
    POLYPDF_STUDY_SELFTEST=<pdf> 로 트리거. 네이티브 크래시 시 로그의 마지막 줄이 죽은 지점."""
    import time, traceback
    log = Path(os.environ.get("POLYPDF_STUDY_SELFTEST_LOG",
                              str(Path(pdf_path).with_suffix(".selftest.log"))))

    def w(m):
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {m}\n")

    try:
        log.write_text("", encoding="utf-8")
        w(f"frozen={getattr(sys,'frozen',False)} meipass={getattr(sys,'_MEIPASS',None)}")
        import fitz
        from viewer.study import ocr, vocab as V
        from viewer.study.study_store import StudyStore, file_key_for
        info = ocr.ensure_tesseract()
        w(f"tesseract ok={info.get('ok')} ver={info.get('version')} err={info.get('error')}")
        db = log.with_suffix(".db")
        if db.exists():
            db.unlink()
        store = StudyStore(db)
        fk = file_key_for(pdf_path)
        doc = fitz.open(pdf_path)
        w(f"opened {doc.page_count}p")
        store.set_meta(fk, str(pdf_path), doc.page_count, "kor")
        for i in [0, 1, 299, 300, 301, 437]:
            if i < doc.page_count:
                r = ocr.build_page(doc, i, lang="kor", dpi=300)
                store.save_page(fk, i, r["text"], dpi=r["dpi"], engine=r["engine"],
                                source=r["source"], conf=r["conf"], words=r["words"], lang="kor")
                w(f"page {i+1}: src={r['source']} words={len(r['words'])}")
        w("build_vocab start (kiwipiepy)...")
        s = V.build_vocab(store, fk, "kor")
        w(f"build_vocab OK: {s}")
        store.close()
        doc.close()
        w("SELFTEST DONE OK")
    except Exception:
        w("SELFTEST EXC:\n" + traceback.format_exc())


ERROR_LOG_NAME = "error.log"
ERROR_LOG_MAX = 1_000_000          # 이보다 커지면 비우고 새로 적는다(설정 폴더를 불리지 않게)


def _install_language(app) -> None:
    """261008(다국어 SOT §3.6): 화면 언어를 정하고 번역·Qt 기본 번역을 설치한다.

    ★ `setApplicationName` **뒤**여야 한다 — 설정 폴더가 앱 이름으로 정해진다(마스터 §14.2.1).
    ★ 창을 만들기 **전**이어야 한다 — 창은 문구를 `__init__` 에서 정한다(그래서 언어 변경은 재시작).
    설정은 `peek_pref` 로 언어만 읽는다(`load()` 의 마이그레이션·백업을 두 번 하지 않게).
    설정에 언어가 없으면 처음 정하는 규칙(설정 파일 있음 → ko, 없음 → 설치 언어·OS 언어)."""
    try:
        from viewer import i18n, settings_store
        code = settings_store.peek_pref("language")
        if not code:
            code = i18n.initial_language(settings_store.settings_path().exists())
        i18n.install(app, code)
    except Exception:
        pass                 # 언어를 못 정해도 한국어(원문)로 뜬다


def _install_excepthook() -> None:
    """261008-1(마스터 §14.7.3, 사용자 결정): 처리 안 된 Python 예외가 **앱을 끄지 않게**.

    PyQt6 은 `sys.excepthook` 이 기본값이면 Qt 슬롯 안의 처리 안 된 예외에서 `qFatal` 을
    부른다 → `Qt6Core.dll … 0xC0000409` 로 창이 그냥 사라진다. 같은 '꺼짐' 을 260915-3(채우기 틱),
    260930-4(클립보드 사진), 261008-1(이름 변경)에 겪었다 — 원인은 매번 다른 한 줄이었다.
    원인은 그때그때 고치되, 그 한 줄이 사용자의 작업 전체를 날리지 않도록 **기록하고 계속**한다.
      - 기록: 설정 폴더 `error.log`(시각·예외·호출 경로). 다음 원인 찾기의 근거다.
      - 알림: 열린 창의 상태줄에 한 줄. 대화상자는 띄우지 않는다(같은 예외가 연달아 나면 창이 쌓인다).
    ※ 테스트는 저마다 `sys.excepthook` 을 바꿔 예외를 모은다 — 이것은 앱 진입점에서만 건다.
    """
    import traceback
    import time

    def _hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        try:
            sys.stderr.write(text)
        except Exception:
            pass
        try:
            from viewer.settings_store import settings_dir   # 261009-22: 휴대용 모드도 같은 길
            d = settings_dir()
            log = d / ERROR_LOG_NAME
            mode = "w" if log.exists() and log.stat().st_size > ERROR_LOG_MAX else "a"
            with open(log, mode, encoding="utf-8") as f:
                f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")
        except Exception:
            pass
        try:
            for w in QApplication.topLevelWidgets():
                sb = getattr(w, "status", None)
                if sb is not None and hasattr(sb, "showMessage") and w.isVisible():
                    sb.showMessage(f"오류가 났지만 계속합니다: {etype.__name__}: {value} "
                                   f"(설정 폴더 {ERROR_LOG_NAME})", 10000)
                    break
        except Exception:
            pass

    sys.excepthook = _hook


CRASH_LOG_NAME = "crash.log"
BIZCARD_CRASH_LOG_NAME = "crash_bizcard.log"   # PolyCardex(명함 SOT §5.27, 261205-16)
_crash_file = None                 # faulthandler 가 쓰는 파일 — 프로세스가 끝날 때까지 열어 둔다


def _install_crash_log(name: str = CRASH_LOG_NAME) -> None:
    """261025-8(마스터 §14.7.3, 사용자 결정): **네이티브 크래시**(접근 위반 0xC0000005 등)의 호출 경로를 남긴다.

    excepthook 은 Python 예외만 받는다 — Qt·PyMuPDF 안에서 죽으면 이벤트 로그에 모듈 이름·주소만 남아
    원인을 찾을 수 없었다. `faulthandler` 가 그 순간 모든 스레드의 Python 스택을 설정 폴더 `crash.log` 에 쓴다.
    시작 때 `ERROR_LOG_MAX` 를 넘었으면 비운다. 실패해도 앱은 계속한다.
    name — PolyCardex(`--bizcard`)는 따로 `BIZCARD_CRASH_LOG_NAME`(두 프로세스가 한 파일을 비우지 않게, 명함 SOT §5.27, 261205-16)."""
    global _crash_file
    try:
        import faulthandler
        import time
        from viewer.settings_store import settings_dir
        log = settings_dir() / name
        mode = "w" if log.exists() and log.stat().st_size > ERROR_LOG_MAX else "a"
        _crash_file = open(log, mode, encoding="utf-8")
        _crash_file.write(f"=== 시작 {time.strftime('%Y-%m-%d %H:%M:%S')} pid={os.getpid()}\n")
        _crash_file.flush()
        faulthandler.enable(file=_crash_file, all_threads=True)
    except Exception:
        pass


def _make_splash(icon_path):
    """260606-28: 실행 즉시 화면 중앙에 뜨는 아이콘 스플래시.

    onedir 빌드라 부트로더 추출 지연은 없고, 체감 지연은 무거운 import
    (fitz/kiwipiepy/study)에서 발생 → QApplication 직후 이 스플래시를 띄우면
    클릭 즉시 '실행 중' 피드백이 보인다. 본 창이 뜨면 스르륵 사라진다.
    """
    from PyQt6.QtWidgets import QSplashScreen
    from PyQt6.QtGui import QPixmap, QPainter, QColor, QFont, QBrush
    from PyQt6.QtCore import QRect, QSize
    W, H = 300, 340
    canvas = QPixmap(W, H)
    canvas.fill(QColor(0, 0, 0, 0))            # 투명 배경
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # 둥근 카드
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor(40, 40, 44)))
    p.drawRoundedRect(QRect(0, 0, W, H), 18, 18)
    # 아이콘
    icon_drawn = False
    if icon_path:
        ip = QPixmap(icon_path)
        if not ip.isNull():
            ip = ip.scaled(QSize(160, 160), Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((W - ip.width()) // 2, 56, ip)
            icon_drawn = True
    if not icon_drawn:
        p.setPen(QColor(235, 235, 235))
        f = QFont(); f.setPointSize(40); f.setBold(True); p.setFont(f)
        p.drawText(QRect(0, 56, W, 160), Qt.AlignmentFlag.AlignCenter, "PDF")
    # 제목 / 안내
    p.setPen(QColor(240, 240, 240))
    f = QFont(); f.setPointSize(20); f.setBold(True); p.setFont(f)
    p.drawText(QRect(0, 228, W, 36), Qt.AlignmentFlag.AlignCenter, APP_NAME)
    p.setPen(QColor(170, 170, 175))
    f2 = QFont(); f2.setPointSize(11); p.setFont(f2)
    p.drawText(QRect(0, 270, W, 28), Qt.AlignmentFlag.AlignCenter, "실행 중…")
    p.end()

    splash = QSplashScreen(
        canvas,
        Qt.WindowType.SplashScreen | Qt.WindowType.WindowStaysOnTopHint)
    splash.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    return splash


def _fade_out_splash(app, splash, win):
    """본 창이 뜨면 스플래시를 부드럽게 페이드아웃 후 닫음."""
    from PyQt6.QtCore import QTimer
    state = {"op": 1.0}
    timer = QTimer(win)

    def _step():
        state["op"] -= 0.10
        if state["op"] <= 0:
            timer.stop()
            try:
                splash.finish(win)
            except Exception:
                splash.close()
        else:
            splash.setWindowOpacity(state["op"])

    timer.timeout.connect(_step)
    timer.start(28)                 # ~10스텝 ≈ 0.28초
    win._splash_fade_timer = timer  # GC 방지
    win._splash_ref = splash


def _startup_args(args):
    """명령줄 → (PDF 목록, 사진 목록) — PDF 가 있으면 사진은 쓰지 않는다(사진 보기 SOT §4.45). 가벼운 모듈만 부른다(창보다 먼저)."""
    try:
        from viewer.photo_default import split_args
        return split_args(args)
    except Exception:
        return ([a for a in args if a.lower().endswith(".pdf") and os.path.exists(a)], [])


def _set_app_names(app) -> None:
    """설정 폴더를 정하는 앱·조직 이름 — 본 뷰어와 명함 프로그램(`--bizcard`, 명함 SOT §5.27)이 같은 폴더를 쓰게 한 곳에서."""
    app.setApplicationName(APP_ID + ("-" + _profile() if _profile() else ""))   # 261009-19: 시험 프로필은 다른 폴더
    app.setOrganizationName("LocalTools")      # ★ 설정 폴더 %APPDATA%\LocalTools\<앱 이름> — 빠지면 %APPDATA%\<앱 이름> 으로 갈린다(261114-6 결함)


def _run_bizcard(app) -> int:
    """명함 SOT §5.27(D32): `--bizcard` — 본 창·스플래시·색인 없이 명함찾기 창 하나(viewer.bizcard.standalone).
    설정·데이터 폴더(앱 이름·시험 프로필·휴대용)와 화면 언어는 본 뷰어와 같게."""
    _set_app_names(app)
    _ico = resource_path("polycardex.png") or resource_path("icon.png")   # 261120-5: 바로가기와 같은 자기 아이콘(작업 표시줄은 창 아이콘)
    if _ico:
        app.setWindowIcon(QIcon(_ico))
    _install_excepthook()
    _install_crash_log(BIZCARD_CRASH_LOG_NAME)  # 261205-16(명함 SOT §5.27): PolyCardex 가 꺼졌는데 기록이 없었다
    _install_language(app)
    try:                                       # 261128-29(명함찾기 SOT §5.24.9 '테마 적용'): 창을 만들기 전에 본 뷰어와 같은 테마
        from viewer import settings_store, theme
        theme.apply_app(str(settings_store.peek_pref("theme") or "auto"))
        theme.follow_system()                  # 261207-21(디자인 SOT §2.1): '자동' 이면 Windows 모드 바뀜을 곧바로
    except Exception:
        pass
    from viewer.bizcard import standalone
    import getpass
    name = app.applicationName() + standalone.SERVER_SUFFIX + "-" + "".join(ch for ch in getpass.getuser() if ch.isalnum())
    _kind, _f = standalone.job_of(sys.argv[1:])     # 261205-12·-13(명함 SOT §5.33·§5.34): '명함에 추가'·'이메일 보내기' 목록
    return standalone.run(app, name, _f, _kind or "add")


def _run_note(app) -> int:
    """261211-57(노트 SOT §12.1): `--note` — 본 창·스플래시·색인 없이 PolyNote 창 하나(viewer.notes.standalone).
    설정·데이터 폴더·테마·언어는 본 뷰어와 같게, 작업 표시줄 앱 ID('.Note')·크래시 기록(crash_note.log)은 따로."""
    _set_app_names(app)
    _install_excepthook()
    from viewer.notes import standalone
    _install_crash_log(standalone.CRASH_LOG_NAME)
    _install_language(app)
    try:
        from viewer import settings_store, theme
        theme.apply_app(str(settings_store.peek_pref("theme") or "auto"))
        theme.follow_system()
    except Exception:
        pass
    _ico = resource_path("polynote.png") or resource_path("icon.png")   # 바로가기와 같은 자기 아이콘(작업 표시줄은 창 아이콘)
    if _ico:
        app.setWindowIcon(QIcon(_ico))
    import getpass
    name = app.applicationName() + standalone.SERVER_SUFFIX + "-" + "".join(ch for ch in getpass.getuser() if ch.isalnum())
    return standalone.run(app, name, standalone.path_of_argv(sys.argv[1:]))


def main():
    _st = os.environ.get("POLYPDF_STUDY_SELFTEST")
    if _st:
        # 셀프테스트 경로는 fitz 가 필요 — 지연 import
        _study_selftest(_st)
        return
    # 261122-1 덧붙임(응답성 SOT §4 ⑤, 명함 DB 손상 261123): 다른 앱(Claude 앱 터미널·Run 단추 등 MSIX) 안에서 띄우면 설정·자료 폴더가
    #   그 앱의 가상 사본으로 돌려 써져 SQLite 보조 파일(-wal·-shm)이 두 벌이 된다 — 실제 폴더를 열기 전에 알리고 끝낸다.
    from viewer import pkg_guard
    pkg_guard.stop_if_blocked((APP_ID, _branding.OLD_ID))
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass
    bizcard = "--bizcard" in sys.argv[1:]          # 명함 SOT §5.27(D32): 명함 프로그램 — 따로 묶이는 작업 표시줄 ID
    note = "--note" in sys.argv[1:]                # 261211-57(노트 SOT §12.1): PolyNote — 따로 묶이는 작업 표시줄 ID
    _set_app_user_model_id(".Bizcard" if bizcard else (".Note" if note else ""))   # 261016-7: 창(스플래시 포함)을 만들기 전에 — 작업 표시줄이 창 아이콘을 쓰게
    app = QApplication(sys.argv)
    _portable_note = _setup_portable()   # 261009-22(마스터 §14.9): 넘기기 통로 이름(open_gather)을 정하기 **전에**
    if bizcard:
        _rc = _run_bizcard(app)
        _close_dbs()                                 # 261122-3: 명함 프로그램도 끝내기 전에 WAL 비움
        sys.exit(_rc)
    if note:
        _rc = _run_note(app)
        _close_dbs()
        sys.exit(_rc)

    # 260915-3(마스터 §4.9, 사용자 지시): 탐색기에서 PDF 여러 개를 골라 열면 Windows 가 파일마다
    #   따로 실행한다 → 먼저 뜬 실행(대표)에게 파일을 넘기고 이 실행은 창 없이 끝난다.
    #   스플래시·무거운 준비 **전에** 해야 창이 번쩍이지 않는다.
    # 261128-16(책갈피창·저장 SOT §4.9.5): `--new-window` — 다른 창이 [새 창]·Shift+열기로 띄운 실행. 다른 창에 넘기지 않는다(아래 둘 건너뜀)
    try:
        from viewer import new_window as _nw
        nw_opts, _argv = _nw.parse(sys.argv[1:])
    except Exception:
        nw_opts, _argv = None, sys.argv[1:]
    pdf_args, photo_args = _startup_args(_argv)
    # 261112-10(사진 보기 SOT §4.45, 사용자 결정): 기본 사진 앱으로 두 번 누른 사진 — 사진 모드인 다른 창이 있으면 그 창에 넘기고 끝난다.
    #   창 찾기(설정 폴더의 instances)는 앱 이름이 있어야 해서 이름을 먼저 넣는다(아래에서 같은 값으로 다시 넣는다)
    if photo_args and nw_opts is None:
        try:
            app.setApplicationName(APP_ID + ("-" + _profile() if _profile() else ""))
            app.setOrganizationName("LocalTools")
            from viewer.instance_link import send_photo
            if send_photo(photo_args[0]):
                os._exit(0)
        except Exception:
            pass
    gather = None
    if (pdf_args or photo_args) and nw_opts is None:   # 사진 여러 장을 골라 열어도 한 창(마스터 §4.9 모으기 그대로)
        try:
            from viewer.open_gather import OpenGather, hand_off
            gather = OpenGather()
            if not gather.claim():
                gather = None
                if hand_off(pdf_args or photo_args):
                    os._exit(0)
        except Exception:
            gather = None
    # 261017(가상 프린터 SOT §4.4): 인쇄 뒤 예약 작업이 띄운 실행 — 켜진 창이 받기 통로를 열어 두었으면 알리고 창 없이 끝난다.
    #   없으면 이 실행이 창이 되어 받은 문서를 처리한다(지난 세션은 복원하지 않는다).
    #   261117-51: 받기 통로를 **여기서 곧바로** 잡는다 — 창이 뜬 뒤에 잡으면 엑셀처럼 작업을 여럿 보낼 때 둘째 실행도 창이 됐다(SOT §4.4)
    printed = "--printed" in sys.argv[1:]
    print_gather = None
    if printed:
        try:                                     # 261211-97(SOT §4.4): 예약 작업이 낮춘 우선순위를 보통으로 — 이 실행이 창이 될 수 있다
            from viewer.vprinter_recv import normal_priority
            normal_priority()
        except Exception:
            pass
        try:
            from viewer.vprinter_controller import printed_start
            from viewer.vprinter_recv import user_spool_dir
            print_gather = printed_start(user_spool_dir())
            if print_gather is None:
                os._exit(0)
        except Exception:
            print_gather = None

    # 260606-29: ★ QApplication 직후 — 무엇보다 먼저 스플래시(앱이름/아이콘/마이그레이션
    #            보다 앞). repaint() 로 동기 즉시 페인트 → 체감 지연 최소화.
    _ico = resource_path("icon.png")
    splash = None
    try:
        splash = _make_splash(_ico)
        splash.show()
        splash.repaint()           # 동기 페인트(이벤트 루프 대기 없이 즉시)
        app.processEvents()
    except Exception:
        splash = None

    # 스플래시가 뜬 뒤 나머지 초기 설정(모두 가벼움)
    _set_app_names(app)                         # 261009-19·261114-6: 앱·조직 이름(설정 폴더) — 명함 프로그램과 한 함수
    if _ico:
        app.setWindowIcon(QIcon(_ico))    # v1.6.1 G1: 작업표시줄/타이틀바 아이콘

    _move_to_new_name()      # 261114-8: 이사 판 — 옛 이름(PolyPDF) 설정 폴더를 새 이름으로(스위치가 꺼져 있으면 아무것도 안 함)
    _migrate_appdata()       # v1.6.15: 구 'Smart PDF Viewer' AppData 1회 이전
    _install_excepthook()    # 261008-1(§14.7.3): 처리 안 된 예외로 창이 사라지지 않게(앱 이름 뒤 — 기록 폴더)
    _install_crash_log()     # 261025-8(§14.7.3): 네이티브 크래시의 스택을 crash.log 에
    _install_language(app)   # 261008(다국어 SOT §3.6): 앱 이름 뒤·창 만들기 전 — 화면 언어 + Qt 기본 번역

    # --- 여기서부터 무거운 로딩(스플래시가 보이는 동안 진행) ---
    import fitz                                  # v1.3.0 C: PyMuPDF AA 레벨
    try:
        fitz.TOOLS.set_aa_level(8)
    except Exception:
        pass
    from viewer.app import MainWindow
    nw_pdf = nw_opts is not None and not nw_opts.get("photo")   # 261128-16: PDF 모드 새 창(폴더만 넘겨도)
    if pdf_args or printed or nw_pdf:        # 261104-20(사진 보기 SOT D1): 파일·인쇄로 뜬 창은 PDF 모드 — 창을 만들기 **전에**
        try:                                 #   알려야 사진 모드 복원(지난 사진 열기·사진 색인)을 하지 않는다
            from viewer import photo_controller as _pc
            _pc.START_PDF = True
        except Exception:
            pass
    # 261019-1(단어학습 SOT §14.21, 사용자 지시): OCR·단어장은 [저장]할 때만 study.db 에 — 그 전에는 이 창의
    #   보류 저장소. 지난 실행이 저장하지 않고 남긴 보류 파일은 지운다(배경 — 파일 지우기는 백신에 붙들릴 수 있다).
    #   261026-6: 이 실행의 보류 DB 도 같은 배경 스레드가 **먼저** 만든다 — 메인이 첫 쪽에서 새 파일을 만들면 백신에 1.37초 붙들렸다.
    try:
        from viewer.study import study_store as _ss
        _ss.enable_pending(True)
        _ss.start_pending_prep()
    except Exception:
        pass
    # 261108-16(단어장 SOT §5·응답성 SOT §4.8): dict.db 만들기·동봉 용어집 넣기도 배경에서 먼저(첫 실행 메인 1.16초였다)
    try:
        from viewer.study import glossary_import as _gi
        _gi.start_dict_prep()
    except Exception:
        pass

    win = MainWindow()
    # 261009-14(응답성 SOT §4.2·§12): 인자로 받은 PDF 가 있으면 지난 세션을 복원하지 않는다. 복원이 인자 열기보다 먼저
    #   줄을 서서 '이미 연 것이 있으면 덮지 않는다' 가드가 작동하지 않았다 — 지난 폴더(다운로드)를 메인에서 훑느라
    #   4.4초 선 뒤에야 요청한 파일을 열었다(설치본 실측). 이벤트 루프가 돌기 전이라 복원보다 앞선다.
    win._startup_has_args = bool(pdf_args or photo_args or nw_opts) or printed
    win._vp_gather_pre = print_gather     # 261117-51: 미리 잡은 받기 통로 — `_vprinter_start` 가 그대로 쓴다
    if pdf_args or printed or nw_pdf:     # 사진 인자는 사진 모드로(261112-10, D1 의 예외) — `_photo_open_arg` 가 모드를 바꾼다
        win._photo_force_pdf()           # 261104-2(사진 보기 SOT D1): 파일을 지정해 뜬 창은 PDF 모드로 시작
    win.show()
    try:                                  # 261211-208(책갈피창·저장 SOT §4.7.32): 저장 안 한 편집 남기기·지난 비정상 종료 확인
        from PyQt6.QtCore import QTimer as _QR
        _QR.singleShot(1500, win._recover_start)
    except Exception:
        pass
    # 261017(가상 프린터 SOT §4.4): 인쇄 받기 — 창이 뜬 뒤에(시작을 늦추지 않게). --printed 로 떴으면 곧바로
    try:
        from PyQt6.QtCore import QTimer as _QT
        _QT.singleShot(300 if printed else 2500, win._vprinter_start)
        # 261114-8 이사 판 뒷손질(옛 HKCU ProgID·사진 아이콘·옛 바로가기) — 261201-18: 창이 뜬 뒤 배경 스레드로(응답성 SOT §4.2)
        _QT.singleShot(REPAIR_DELAY_MS, _start_repair_bg)
    except Exception:
        pass
    # 261009-22(마스터 §14.9): 휴대용 모드 안내 — 쓸 수 없는 폴더라 물러섰으면 그 까닭을
    if _portable_note:
        try:
            from viewer.i18n import tr
            from viewer import settings_store as _ss
            if _portable_note == "portable":
                win.status.showMessage(tr("휴대용 모드 — 설정·색인을 이 폴더에 저장합니다: {path}").format(
                    path=_ss.settings_dir()), 8000)
            else:
                win.status.showMessage(tr("이 폴더에 쓸 수 없어 휴대용 모드를 쓰지 못합니다 — 설정은 사용자 폴더에 저장합니다."), 15000)
        except Exception:
            pass
    if splash is not None:
        _fade_out_splash(app, splash, win)
    # 260611-11: 인자로 받은 PDF 열기 — '연결 프로그램/기본 PDF 뷰어'로 더블클릭/Open with 지원.
    try:
        if nw_opts is not None:              # 261128-16(§4.9.5): 새 창 — 폴더·파일·쪽·맞춤(모으기 없음)
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, lambda: win._nw_open(nw_opts, pdf_args, photo_args))
        elif pdf_args:
            from PyQt6.QtCore import QTimer
            state = {"opened": False}

            def _open_initial():
                # 260915-3(§4.9): 이 실행의 파일 + 그새 넘겨받은 파일을 한 번에(여럿이면 파일 모드 목록)
                files = list(pdf_args) + (list(gather.pending) if gather is not None else [])
                state["opened"] = True
                if len(files) > 1:
                    win.open_pdfs(files)
                else:
                    win.open_pdf(Path(files[0]))
                if gather is not None:
                    gather.close_after()          # 창이 뜬 뒤 잠깐만 더 받는다

            if gather is not None:
                gather.filesReceived.connect(
                    lambda fs: win.add_pdfs(fs) if state["opened"] else None)
            QTimer.singleShot(0, _open_initial)
        elif photo_args:                     # 261112-10(사진 보기 SOT §4.45): 사진 모드로 그 폴더·그 사진(나머지 넘겨받은 사진은 같은 폴더 목록에 있다)
            from PyQt6.QtCore import QTimer

            def _open_photo():
                win._photo_open_arg(photo_args[0])
                if gather is not None:
                    gather.close_after()

            QTimer.singleShot(0, _open_photo)
    except Exception:
        pass
    code = app.exec()

    # 260628-14: ★ 종료 크래시 회피 — 이벤트 루프가 끝난 뒤 **즉시** 프로세스를 끝낸다.
    #
    #   증상: 창을 정상적으로 닫아도 Windows 이벤트 로그에 매번
    #     `PolyPDF.exe … Qt6Core.dll … 0xC0000409`(STATUS_STACK_BUFFER_OVERRUN) 가 쌓이고
    #     WER 보고가 뜬다(2026-08-29 사용자 보고, 설치본·개발본 양쪽 재현).
    #     오프스크린 테스트에서 겪은 것과 **같은 원인**으로, 거기서도 `os._exit` 로 우회했다(§14.7).
    #
    #   여기는 `app.exec()` 가 반환한 뒤 = **모든 저장이 끝나고**(closeEvent 에서 QSettings·
    #   settings.json 기록) 남은 일이 Qt 객체 소멸뿐인 지점이다. 그 소멸이 바로 죽는 곳이라
    #   건너뛴다. ※ closeEvent 안에서 부르면 안 된다 — `mw.close()` 를 쓰는 오프스크린
    #     테스트까지 프로세스가 죽고, Qt 콜백 안에서의 ExitProcess 는 오히려 더 위험하다
    #     (실제로 테스트 5개가 깨져 이 자리로 옮겼다).
    #   ※ `os._exit` 는 atexit 를 건너뛴다. 그렇다고 `atexit._run_exitfuncs()` 를 부르면
    #     **그 안에서 바로 이 크래시가 난다**(2026-08-29 표식 추적으로 확인 — app.exec() 반환
    #     직후 표식은 찍히고 그 다음 표식이 안 찍혔다). PyQt 등이 등록한 정리가 결국 같은
    #     Qt teardown 을 타기 때문이다. → **일괄 실행하지 않는다.**
    #     우리 쪽 정리(인쇄 임시폴더)는 closeEvent 에서 이미 끝낸다.
    try:
        # 261108-15(응답성 SOT §6): 설정·사이드카·태그·고친 글은 배경 줄(`bg_write`)이 쓴다 — 끝나기 전에 비우고 기다린다
        from viewer import bg_write
        bg_write.flush()
    except Exception:
        pass
    # 261201-16(발표 SOT §9.1): 창을 닫을 때 배경으로 넘긴 녹화 마감(ffmpeg moov)이 끝나기 전에 끝내지 않는다 — 녹화를 했을 때만
    if "viewer.recorder" in sys.modules:
        try:
            _rec = sys.modules["viewer.recorder"]
            _t0 = time.monotonic()
            _rec.wait_stops()
            # 261211-8(영상·음성 SOT §2.1 ⑨): 읽기 소리 섞기는 같은 상한 안의 남은 시간만 기다리고, 못 끝나면 정리(원본 mp4 는 그대로)
            _rec.wait_mixes(_rec.STOP_WAIT_S - (time.monotonic() - _t0))
            _rec.cancel_mixes()
        except Exception:
            pass
    _close_dbs()
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(code)


def _close_dbs() -> None:
    """끝내기 직전 SQLite WAL 비우기(응답성 SOT §4 ⑤ '끝낼 때 WAL 을 비운다', 261122-1 덧붙임·-3) — `os._exit` 는 연결을 닫지 않아
    묵은 -wal 이 남는다. 명함 DB 연결은 닫고(WAL 비움), 이 프로세스가 쓰기로 연 모든 DB(index.db·study.db·dict.db·photo_index.db …)는
    새 연결로 `wal_checkpoint(TRUNCATE)`(`dbutil.checkpoint_all`, 시간 상한)."""
    try:
        if "viewer.bizcard.store" in sys.modules:
            sys.modules["viewer.bizcard.store"].close_all()
    except Exception:
        pass
    try:
        from viewer import dbutil
        dbutil.checkpoint_all()
    except Exception:
        pass


if __name__ == "__main__":
    main()
