# -*- coding: utf-8 -*-
"""전체 검사의 시작 스크립트 — `release_test.py checks` 가 검사 하나를 이것으로 감싸 돌린다 (261113-7, 릴리스 SOT §4.1, 검사 작성 SOT §14.7).

    python -I scripts/check_boot.py test_x.py

검사 파일은 고치지 않는다. 하는 일 둘:
1. **판정 뒤 종료 멈춤 막기** — `os._exit` 를 `TerminateProcess` 로 바꾼다. `os._exit` 의 `ExitProcess` 는 DLL detach 에서
   가끔 교착해(배경 스레드·QtMultimedia 등) 'ALL PASS' 를 찍고도 600초까지 끝나지 않았다(지난 시간 초과 27건 중 21건, 261112-23).
   `TerminateProcess` 는 detach 를 돌리지 않는다. 종료 코드는 그대로다(판정은 종료 코드).
2. **검사마다 따로 쓰는 설정 폴더** — Qt 시험 모드를 켜고 앱 이름을 `polypdf_chk_<검사>_<pid>` 로 먼저 정한다.
   이름을 정하지 않는 검사(56개)는 모두 기본 이름(`python`)의 같은 폴더를 써서, 병렬로 돌리면 설정·색인이 겹친다.
   검사가 스스로 이름·시험 모드를 정하면 그것이 이긴다(뒤에 부르므로). 폴더 지우기는 실행기가 한다(`CHK_PREFIX`).
3. **죽어도 로그가 남게** (261129-32) — 실행기는 `-I`(격리: 사용자 site-packages·`PYTHON*` 환경 변수를 보지 않음)로 띄우므로
   `PYTHONUNBUFFERED` 가 **무시된다** — 출력이 파일 버퍼에 남아, 검사가 접근 위반으로 죽으면 로그가 통째로 비었다(261129-31 에서
   어디서 죽었는지 몰랐음). 그래서 여기서 stdout·stderr 를 **줄마다 비우고**(검사가 `reconfigure(encoding=…)` 만 해도 그대로)
   `faulthandler` 를 켜 죽은 자리의 파이썬 스택(모든 스레드)이 로그에 남게 한다. `-I` 는 그대로 둔다(격리가 목적).
4. **스스로 정한 이름의 설정 폴더도 지우게** (261201-8) — 검사 대부분(379개)은 제 이름 `polypdf_<이름>_<pid>` 를 정해 2 를 이긴다.
   그 폴더는 `polypdf_chk_` 가 아니라 실행기가 지우지 못해 `%APPDATA%\\qttest` 에 1만 7천 개가 쌓였다. 이 pid 를 임시 폴더의
   `PID_FILE` 에 적어 두면 실행기가 `qttest` 아래 `polypdf_*_<pid>` 를 지운다.
5. **`sys.exit` 로 끝나는 검사·그냥 끝나는 검사도 Qt 정리 없이** (261201-8) — 1 은 `os._exit` 만 바꾼다. `sys.exit` 는 파이썬 종료 절차의
   Qt 정리에서 가끔 0xC0000409·0xC0000005 로 죽어(검사 작성 SOT §14.7) 'ALL PASS' 를 찍고도 병렬에서 실패로 적혔다
   (`test_bizcard_gsync_photo_loop` 261129·`test_toc_page_move` 261124). `SystemExit` 를 받아 그 코드로 `os._exit`(→ 1) 한다.
   잡히지 않은 예외는 그대로 둔다(파이썬이 스택을 찍고 1 로 끝난다).
6. **pid 가 다시 쓰여도 옛 폴더를 읽지 않게** (261201-8) — 검사 이름은 `polypdf_<이름>_<pid>` 라, Windows 가 pid 를 다시 주면 죽은 실행이
   남긴 폴더(설정·서명 ID 목록)를 그대로 읽었다(`test_security_sign_drafts` X1·U4 — 옛 '홍길동' ID 가 함께 열림, local_183ebbce 가 가림).
   시작 전에 이 pid 로 끝나는 `qttest\\polypdf_*_<pid>` 를 지운다.
7. **늦춘 데우기 시험** (261201-27) — 환경 변수 `POLYPDF_CHK_SLOW_WARM=<초>` 가 있으면 처음 보는 PDF 의 배경 데우기
   (`WarmReadWorker.run`, 응답성 SOT §4.9)를 그만큼 늦춘다. 본문 열기를 고정 시간만 기다리는 검사를 찾는 시험이다
   (검사 작성 SOT §14.7.2 의 28). `is_warm` 은 그대로 둔다 — 저장 직후처럼 앱이 따뜻하다고 보는 길이 살아 있어야 한다.
   평소 전체 검사에는 쓰지 않는다.
"""
import ctypes
import faulthandler
import os
import runpy
import sys

CHK_PREFIX = "polypdf_chk_"
PID_FILE = ".check_boot_pid"          # 검사마다 받은 임시 폴더(TMPDIR)에 이 프로세스 pid 를 적는다(위 4)


def _drop_stale(pid: int):
    """위 6 — 이 pid 로 끝나는 옛 검사 설정 폴더(`qttest\\polypdf_*_<pid>`)는 죽은 실행이 남긴 것이다 — 시작 전에 지운다."""
    import glob
    import shutil
    for root in (os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")):
        if not root:
            continue
        q = os.path.join(root, "qttest")
        for pat in ("polypdf_*_%d" % pid, os.path.join("*", "polypdf_*_%d" % pid)):
            for d in glob.glob(os.path.join(q, pat)):
                shutil.rmtree(d, ignore_errors=True)


def _slow_warm(sec):
    """위 7 — 배경 데우기를 `sec` 초 늦춘다(값이 없거나 0 이면 아무것도 하지 않는다)."""
    try:
        sec = float(sec or 0)
    except ValueError:
        return
    if sec <= 0:
        return
    import time
    try:
        import viewer.workers as w
    except Exception:
        return                                              # 앱을 쓰지 않는 검사
    orig = w.WarmReadWorker.run

    def run(self, *a, **k):
        time.sleep(sec)
        return orig(self, *a, **k)
    w.WarmReadWorker.run = run
    print("[check_boot] 늦춘 데우기 %.1f초" % sec)


def _hard_exit(code=0):
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    try:
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p        # ★ 없으면 의사 핸들 (HANDLE)-1 이 잘려 조용히 실패(검사 작성 SOT §14.7)
        k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k.TerminateProcess(k.GetCurrentProcess(), int(code) & 0xFFFFFFFF)
    except Exception:
        pass
    _orig_exit(code)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)   # 검사 작성 SOT §14.7.2-21 — 한글·'—' / 줄마다 비움(위 3)
        sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass
    try:
        faulthandler.enable(file=sys.stderr, all_threads=True)          # 접근 위반 때 스택을 로그로(위 3)
    except Exception:
        pass
    if len(sys.argv) < 2:
        print("사용: check_boot.py <검사 파일> [인수…]")
        return 2
    test = os.path.abspath(sys.argv[1])
    sys.argv = [test] + sys.argv[2:]
    sys.path[0] = os.path.dirname(test)                     # 검사를 직접 돌린 것과 같은 sys.path[0]
    try:
        from PyQt6.QtCore import QCoreApplication, QStandardPaths
        QStandardPaths.setTestModeEnabled(True)
        QCoreApplication.setApplicationName("%s%s_%d" % (CHK_PREFIX, os.path.splitext(os.path.basename(test))[0], os.getpid()))
    except Exception:
        pass
    _drop_stale(os.getpid())                                # 위 6
    try:                                                    # 위 4 — 실행기가 이 pid 로 끝난 설정 폴더를 지운다
        with open(os.path.join(os.environ.get("TMPDIR") or os.environ.get("TEMP") or ".", PID_FILE), "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    _slow_warm(os.environ.get("POLYPDF_CHK_SLOW_WARM"))    # 위 7
    try:
        runpy.run_path(test, run_name="__main__")
    except SystemExit as e:                                 # 위 5 — sys.exit 로 끝나는 검사도 Qt 정리 없이 끝낸다
        code = e.code
        if code is None:
            code = 0
        elif not isinstance(code, int):
            print(code, file=sys.stderr)
            code = 1
        os._exit(code)
    os._exit(0)                                             # 위 5 — 끝까지 흘러내린 검사도 같다
    return 0


_orig_exit = os._exit
if sys.platform == "win32":
    os._exit = _hard_exit

if __name__ == "__main__":
    sys.exit(main())
