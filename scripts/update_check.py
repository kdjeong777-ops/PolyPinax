# -*- coding: utf-8 -*-
"""앱 안 업데이트를 실제 릴리스로 끝까지 돌려 본다 (261201-4, 릴리스 SOT §14.5 U12·U19·U24).

설치 시험(`release_test.py install`)은 설치 프로그램만 돌려 **앱 안 업데이트(updater)를 못 본다**(U19).
이 도구는 GitHub 에 올라간 **낮은 판**(`--from`)을 띄우고, 앱이 스스로 높은 판을 찾아 받고·닫고·깔고·다시 띄우게 한 뒤 확인한다.
앱 코드는 건드리지 않는다 — 사람이 하는 일(창 닫기 → 업데이트 창에서 기본 단추 '업그레이드 후 종료')만 창 메시지로 대신한다.

  python scripts/update_check.py portable  --from v1.1.0      # 휴대용 zip 길(PowerShell 도우미) — UAC 없음
  python scripts/update_check.py installed --from v1.1.0      # 설치본 길(U24) — UAC 두 번(옛 판 설치·앱이 띄운 설치본)
  python scripts/update_check.py restore                      # 설치본이 옛 판에 남았을 때 최신 정식판으로 되돌림(UAC 한 번)
  --channel stable|beta (기본 stable, 261201-15) — stable 은 설정을 만진 적 없는 실제 사용자, beta 는 메뉴로 베타를 고른 사용자.

확인: 앱이 고른 길(휴대용 → zip, 설치본 → setup) · 받은 파일 판 · 닫힌 뒤 새 판으로 다시 뜸 · 실행 파일 판 = 목표 판 ·
설치 정보 판(설치본) · 다시 뜬 앱이 **같은 시험 프로필**을 씀(instances 등록)·관리자 아님 · 설정 값·표식 파일 그대로 ·
닫은 뒤 남은 프로세스 0 · 받아 둔 파일 정리. 결과는 `<작업 폴더>\\_review\\update_<길>_<옛 판>_<시각>\\summary.md`.

★ 시험 프로필 `POLYPDF_PROFILE=updchk` 로만 띄운다 — 사용자 실제 설정 폴더는 읽지도 쓰지도 않는다(다른 세션의 `test` 프로필과도 갈린다).
  다시 뜬 앱이 프로필을 잃으면 Claude 앱 안(MSIX)에서는 `pkg_guard` 가 시작에서 막고, 이 도구는 '프로필 잃음' 으로 실패를 적는다.
★ 설치본 길은 실행 중인 PolyPinax 가 없어야 한다 — 설치 프로그램이 같은 이름 프로세스를 모두 끝낸다(PrepareToInstall taskkill).
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

try:                                                # 한글·'—' 를 찍는다(검사 작성 SOT §14.7.2-21)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from viewer import branding as _br        # noqa: E402
from viewer import updater as _upd        # noqa: E402  — 앱과 같은 코드로 목표 판을 고른다(check_latest)

REVIEW = ROOT.parent / "_review"
DL = REVIEW / "update_check_dl"          # 받은 릴리스 자산(해시 맞춘 것) — 다시 돌릴 때 다시 받지 않는다
PROFILE = "updchk"
SENTINEL = "update_check_sentinel.txt"
CHANNELS = ("stable", "beta")


def seed_for(channel: str) -> dict:
    """시험 프로필에 심을 설정(261201-15). stable = 1.0 이후 설정을 만진 적 없는 실제 사용자(앱 기본값,
    `explicit` False — app.py 의 '1.0 전환 1회' 가 손대지 않는다), beta = 메뉴로 베타를 고른 사용자(`explicit` True)."""
    if channel not in CHANNELS:
        raise ValueError(channel)
    return {"update_channel": channel, "update_channel_explicit": channel == "beta",
            "auto_check_update": True, "auto_download_update": True}


SEED = seed_for("stable")                 # main() 이 --channel 로 바꾼다
PROGRAM_EXE = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / _br.EXE_STEM / _br.EXE_NAME

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
adv = ctypes.WinDLL("advapi32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
u32.GetWindow.restype = wt.HWND
u32.GetWindow.argtypes = [wt.HWND, wt.UINT]
WM_CLOSE, WM_KEYDOWN, WM_KEYUP, WM_CHAR, VK_RETURN = 0x10, 0x100, 0x101, 0x102, 0x0D


def say(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


# ── 프로세스·창 ─────────────────────────────────────────────────────────────
def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def image_of(pid: int) -> str:
    h = k32.OpenProcess(0x1000, False, pid)                      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(1024)
        return _norm(buf.value) if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k32.CloseHandle(h)


def pids_of(exe) -> list:
    """그 실행 파일로 뜬 프로세스 pid 들(경로가 같은 것만)."""
    arr = (wt.DWORD * 4096)()
    got = wt.DWORD()
    psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(got))
    want = _norm(exe)
    return [p for p in arr[: got.value // 4] if p and image_of(p) == want]


def pids_named(name: str) -> list:
    arr = (wt.DWORD * 4096)()
    got = wt.DWORD()
    psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(got))
    return [p for p in arr[: got.value // 4] if p and os.path.basename(image_of(p)).lower() == name.lower()]


def alive(pid: int) -> bool:
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    try:
        code = wt.DWORD()
        return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
    finally:
        k32.CloseHandle(h)


def elevated(pid: int):
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    tok = wt.HANDLE()
    try:
        if not adv.OpenProcessToken(h, 0x0008, ctypes.byref(tok)):     # TOKEN_QUERY
            return None
        val, n = wt.DWORD(), wt.DWORD()
        ok = adv.GetTokenInformation(tok, 20, ctypes.byref(val), 4, ctypes.byref(n))   # TokenElevation
        k32.CloseHandle(tok)
        return bool(val.value) if ok else None
    finally:
        k32.CloseHandle(h)


def windows(pid: int) -> list:
    """보이는 최상위 창 [(hwnd, 주인 있음, 제목)]."""
    out = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(h, _):
        p = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            buf = ctypes.create_unicode_buffer(512)
            u32.GetWindowTextW(h, buf, 512)
            out.append((h, bool(u32.GetWindow(h, 4)), buf.value))
        return True
    u32.EnumWindows(cb, 0)
    return out


def main_window(pid: int):
    return next((h for h, owned, _t in windows(pid) if not owned), None)


def wait(cond, secs: float, every: float = 0.5, note: str = "", note_every: float = 30.0):
    t0 = last = time.monotonic()
    while time.monotonic() - t0 < secs:
        v = cond()
        if v:
            return v
        if note and time.monotonic() - last >= note_every:
            say("  …", note, "(%d초)" % int(time.monotonic() - t0))
            last = time.monotonic()
        time.sleep(every)
    return None


def press_enter(h) -> None:
    """업데이트 창의 기본 단추('업그레이드 후 종료')를 누른다 — Enter 를 창에 보낸다(앞으로 가져오지 않아도 된다)."""
    u32.PostMessageW(h, WM_KEYDOWN, VK_RETURN, 0x001C0001)
    u32.PostMessageW(h, WM_CHAR, 0x0D, 0x001C0001)
    u32.PostMessageW(h, WM_KEYUP, VK_RETURN, 0xC01C0001)


# ── 파일·버전·릴리스 ────────────────────────────────────────────────────────
def exe_version(exe) -> str:
    import re
    f = Path(exe).parent / "_internal" / "viewer" / "__init__.py"
    try:
        return re.search(r'__version__\s*=\s*"([^"]+)"', f.read_text(encoding="utf-8")).group(1)
    except Exception:
        return ""


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def gh_download(tag: str, name: str, dest: Path) -> Path:
    """릴리스 자산과 그 .sha256 을 받아 해시를 맞춘다(U7 과 같은 확인)."""
    dest.mkdir(parents=True, exist_ok=True)
    f = dest / name
    if not (f.exists() and (dest / (name + ".sha256")).exists()):
        say("받는 중:", tag, name)
        r = subprocess.run(["gh", "release", "download", tag, "-R", _br.UPDATE_REPO, "-p", name, "-p", name + ".sha256",
                            "-D", str(dest), "--clobber"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise SystemExit("gh release download 실패: %s" % (r.stderr or r.stdout).strip())
    want = (dest / (name + ".sha256")).read_text(encoding="utf-8").split()[0].lower()
    if sha256(f) != want:
        raise SystemExit("해시가 다르다: %s" % f)
    return f


def target_info():
    """앱과 같은 채널(SEED 의 update_channel)·같은 코드로 고른 목표 릴리스."""
    info = _upd.check_latest(_br.UPDATE_REPO, channel=SEED["update_channel"])
    if not info:
        raise SystemExit("목표 릴리스를 못 찾았다(check_latest)")
    return info


def installed_info():
    ps = ("$k = Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*',"
          "'HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*' -ErrorAction SilentlyContinue |"
          " Where-Object { $_.DisplayName -like 'PolyPinax*' -or $_.DisplayName -like 'PolyPDF*' } | Select-Object -First 1;"
          " if ($k) { $k.DisplayVersion + '|' + $k.InstallLocation }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    dv, _, loc = r.stdout.strip().partition("|")
    return dv, loc


def run_setup(setup: Path, log: Path) -> str:
    say("설치 프로그램 실행 — **UAC 를 승인**해 주세요(2분 안):", setup.name)
    ps = ("$p = Start-Process -FilePath '%s' -ArgumentList '/SILENT','/NORESTART','/LOG=\"%s\"' -Verb RunAs -PassThru -Wait;"
          " $p.ExitCode" % (setup, log))
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    return (r.stdout.strip().splitlines() or ["?"])[-1]


# ── 한 번의 앱 안 업데이트 ───────────────────────────────────────────────────
def seed(data: Path) -> None:
    if data.exists():
        shutil.rmtree(data)
    data.mkdir(parents=True)
    (data / "settings.json").write_text(json.dumps({"preferences": SEED}, ensure_ascii=False, indent=1), encoding="utf-8")
    (data / SENTINEL).write_text("261201-4", encoding="utf-8")


def registered(data: Path, pid: int) -> bool:
    for f in (data / "instances").glob("*.json"):
        try:
            # 이름 'polypdf-<사용자>-<pid>-<번호>' 또는 내용 {"pid": …} — 숫자 일부만 맞는 것(43 ⊂ 4321)은 아니다
            if ("-%d-" % pid) in f.name or json.loads(f.read_text(encoding="utf-8")).get("pid") == pid:
                return True
        except Exception:
            pass
    return False


def update_once(exe: Path, data: Path, want_kind: str, target: str, rec: dict, out: Path) -> None:
    fail = rec["fail"]
    env = dict(os.environ, POLYPDF_PROFILE=PROFILE)
    env.pop("POLYPDF_IN_PACKAGE_OK", None)
    pend = data / ("PolyPDF-update-setup.ver" if want_kind == "setup" else "PolyPDF-update.ver")
    other = data / ("PolyPDF-update.ver" if want_kind == "setup" else "PolyPDF-update-setup.ver")
    for n in ("polypdf_update_cleanup.log", _upd.SETUP_LOG_NAME):
        try:
            (Path(os.environ["TEMP"]) / n).unlink()
        except Exception:
            pass

    t0 = time.monotonic()
    p = subprocess.Popen([str(exe)], env=env, cwd=str(exe.parent))
    old = p.pid
    say("옛 판 띄움 pid", old, "—", exe_version(exe))
    if not wait(lambda: main_window(old), 120):
        fail.append("옛 판 창이 120초 안에 뜨지 않았다")
        return
    # 처음 보이는 창은 시작 화면(splash)일 수 있다 — 준비됨은 시험 프로필 등록(instances)으로 본다
    if not wait(lambda: registered(data, old), 300, note="옛 판 시작을 기다림"):
        fail.append("옛 판이 300초 안에 시험 프로필에 등록되지 않았다(instances, 창: %s)" % [t for _w, _o, t in windows(old)])
        return
    say("업데이트 확인·미리 받기를 기다린다(시작 4초 뒤 확인 → 배경 받기)")

    def got():
        if other.exists():
            return "other"
        try:
            return pend.read_text(encoding="utf-8").strip() == target and "ok"
        except Exception:
            return None
    g = wait(got, 45 * 60, every=2, note="받는 중 — %s" % pend.name, note_every=60)
    rec["download_sec"] = round(time.monotonic() - t0)
    if g == "other":
        fail.append("앱이 고른 길이 다르다 — %s 이 아니라 %s" % (pend.name, other.name))
        return
    if not g:
        fail.append("45분 안에 %s 판을 받지 못했다(%s)" % (target, pend.name))
        return
    rec["kind"] = want_kind
    say("받기 끝(%d초): %s = %s" % (rec["download_sec"], pend.name, target))

    h = main_window(old)
    u32.PostMessageW(h, WM_CLOSE, 0, 0)
    dlg = wait(lambda: next((w for w, owned, t in windows(old) if w != h and ("업데이트" in t or "pdate" in t)), None), 30)
    if not dlg:
        fail.append("닫을 때 업데이트 창이 뜨지 않았다(창: %s)" % [t for _w, _o, t in windows(old)])
        return
    say("업데이트 창 → 기본 단추(업그레이드 후 종료)")
    press_enter(dlg)
    if want_kind == "setup":
        say("앱이 설치본을 띄운다 — **UAC 를 승인**해 주세요(2분 안)")
    if not wait(lambda: not alive(old), 180, note="옛 판이 닫히기를 기다림"):
        fail.append("옛 판이 180초 안에 닫히지 않았다(창: %s)" % [t for _w, _o, t in windows(old)])
        return
    t1 = time.monotonic()
    new = wait(lambda: next((q for q in pids_of(exe) if q != old and main_window(q)), None), 20 * 60, every=1,
               note="새 판이 다시 뜨기를 기다림")
    rec["relaunch_sec"] = round(time.monotonic() - t1)
    if not new:
        fail.append("닫힌 뒤 20분 안에 다시 뜨지 않았다")
        return
    say("다시 뜸 pid", new, "(%d초)" % rec["relaunch_sec"])
    rec["after_version"] = exe_version(exe)
    if rec["after_version"] != target:
        fail.append("실행 파일 판 %s ≠ 목표 %s" % (rec["after_version"], target))
    t2 = time.monotonic()
    rec["same_profile"] = bool(wait(lambda: registered(data, new) or not alive(new), 300, note="새 판 시작을 기다림")
                               and registered(data, new))
    rec["ready_sec"] = round(time.monotonic() - t2)
    rec["windows_after"] = [t for _w, _o, t in windows(new)]
    if not rec["same_profile"]:
        fail.append("다시 뜬 앱이 시험 프로필에 등록되지 않았다(살아 있음 %s, 창 %s) — 프로필을 잃었을 수 있다"
                    % (alive(new), rec["windows_after"]))
    # 시작 4초 뒤 배경 업데이트 확인이 받아 둔 파일을 지운다(cleanup_pending)
    wait(lambda: not list(data.glob("PolyPDF-update*")), 120, every=1)
    rec["elevated"] = elevated(new)
    if rec["elevated"]:
        fail.append("다시 뜬 앱이 관리자 권한이다")
    if not (data / SENTINEL).exists():
        fail.append("시험 프로필의 표식 파일이 사라졌다")
    try:
        s = json.loads((data / "settings.json").read_text(encoding="utf-8")).get("preferences") or {}
        rec["settings_kept"] = {k: s.get(k) for k in SEED}
        if any(s.get(k) != v for k, v in SEED.items()):
            fail.append("설정 값이 바뀌었다: %s" % rec["settings_kept"])
    except Exception as e:
        fail.append("settings.json 을 못 읽음: %s" % e)
    left = [f.name for f in data.glob("PolyPDF-update*")]
    rec["pending_left"] = left
    if left:
        fail.append("받아 둔 업데이트 파일이 남았다: %s" % left)

    for w, owned, _t in windows(new):
        if not owned:
            u32.PostMessageW(w, WM_CLOSE, 0, 0)
    if not wait(lambda: not pids_of(exe), 90):
        rec["leftover"] = pids_of(exe)
        fail.append("닫은 뒤 90초에도 프로세스가 남았다: %s" % rec["leftover"])
        for q in rec["leftover"]:
            subprocess.run(["taskkill", "/F", "/PID", str(q)], capture_output=True)
    for n in ("polypdf_update_cleanup.log", _upd.SETUP_LOG_NAME):
        f = Path(os.environ["TEMP"]) / n
        if f.exists():
            shutil.copy2(f, out / n)
            rec.setdefault("logs", []).append(n)


# ── 길별 ───────────────────────────────────────────────────────────────────
def leg_portable(a, out: Path, rec: dict, target: str) -> None:
    name = "%s-%s-win64-portable.zip" % (_br.ASSET_PREFIX, a.frm)
    z = gh_download(a.frm, name, DL)
    app = out / "portable"
    if app.exists():
        shutil.rmtree(app)
    say("푸는 중:", name)
    with zipfile.ZipFile(z) as zf:
        zf.extractall(app)
    exe = next(app.rglob(_br.EXE_NAME))
    if not (exe.parent / _br.PORTABLE_MARKER).exists():
        raise SystemExit("휴대용 표식이 없다: %s" % exe.parent)
    rec["before_version"] = exe_version(exe)
    data = exe.parent / ("Data-" + PROFILE)
    seed(data)
    update_once(exe, data, "zip", target, rec, out)
    if not a.keep:
        shutil.rmtree(app, ignore_errors=True)


def leg_installed(a, out: Path, rec: dict, target: str) -> None:
    running = pids_named(_br.EXE_NAME) + pids_named("PolyPDF.exe")
    if running:
        raise SystemExit("실행 중인 PolyPinax 가 있다(pid %s) — 닫고 다시(설치 프로그램이 모두 끝낸다)" % running)
    dv, loc = installed_info()
    rec["before_install"] = {"display_version": dv, "location": loc}
    say("설치 전:", dv or "(없음)", loc)
    setup = gh_download(a.frm, "%s%s.exe" % (_br.SETUP_PREFIX, a.frm.lstrip("v")), DL)
    code = run_setup(setup, out / "setup_from.log")
    dv, loc = installed_info()
    rec["from_install"] = {"exit": code, "display_version": dv}
    if code != "0" or dv != a.frm.lstrip("v") or exe_version(PROGRAM_EXE) != a.frm.lstrip("v"):
        rec["fail"].append("옛 판 설치 실패(종료 코드 %s · 설치 정보 %s · 앱 파일 %s)" % (code, dv, exe_version(PROGRAM_EXE)))
        return
    rec["before_version"] = exe_version(PROGRAM_EXE)
    data = Path(os.environ["APPDATA"]) / "LocalTools" / ("%s-%s" % (_br.APP_ID, PROFILE))
    seed(data)
    update_once(PROGRAM_EXE, data, "setup", target, rec, out)
    dv, _ = installed_info()
    rec["after_install"] = dv
    if dv != target:
        rec["fail"].append("설치 정보 판 %s ≠ 목표 %s" % (dv, target))
    if not a.keep:
        shutil.rmtree(data, ignore_errors=True)


def restore(a) -> int:
    info = target_info()
    v = info["version"]
    out = REVIEW / ("update_restore_%s" % time.strftime("%y%m%d-%H%M"))
    setup = gh_download(info["tag"], "%s%s.exe" % (_br.SETUP_PREFIX, v), DL)
    code = run_setup(setup, out / "setup.log")
    dv, _ = installed_info()
    say("되돌림: 종료 코드 %s · 설치 정보 %s · 앱 파일 %s" % (code, dv, exe_version(PROGRAM_EXE)))
    return 0 if (code == "0" and dv == v) else 1


def write_summary(out: Path, rec: dict) -> None:
    (out / "result.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = not rec["fail"]
    lines = ["# 앱 안 업데이트 확인 — %s(%s) %s → %s" % (rec["leg"], rec.get("channel", "?"), rec["from"], rec["target"]), "",
             "판정: **%s**" % ("통과" if ok else "실패"), ""]
    for k in ("before_install", "from_install", "before_version", "kind", "download_sec", "relaunch_sec", "ready_sec", "after_version",
              "after_install", "same_profile", "elevated", "settings_kept", "pending_left", "logs"):
        if k in rec:
            lines.append("- %s: %s" % (k, rec[k]))
    if rec["fail"]:
        lines += ["", "## 실패"] + ["- " + f for f in rec["fail"]]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    say("결과:", out / "summary.md", "—", "통과" if ok else "실패 %d" % len(rec["fail"]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for m in ("portable", "installed"):
        p = sub.add_parser(m)
        p.add_argument("--from", dest="frm", required=True, help="낮은 판 태그(예: v1.1.0-beta.21)")
        p.add_argument("--keep", action="store_true", help="푼 휴대용 폴더·시험 프로필을 남긴다")
    for p in (sub.choices["portable"], sub.choices["installed"], sub.add_parser("restore", help="최신 판 설치본으로 되돌린다(UAC)")):
        p.add_argument("--channel", choices=CHANNELS, default="stable",
                       help="앱 업데이트 채널(기본 stable = 실제 사용자 기본값, 261201-15)")
    a = ap.parse_args()
    global SEED
    SEED = seed_for(a.channel)
    if a.cmd == "restore":
        return restore(a)
    info = target_info()
    target = info["version"]
    if not _upd.is_newer(target, a.frm):
        raise SystemExit("목표 %s 가 %s 보다 높지 않다" % (target, a.frm))
    out = REVIEW / ("update_%s_%s_%s_%s" % (a.cmd, a.channel, a.frm.lstrip("v"), time.strftime("%y%m%d-%H%M")))
    out.mkdir(parents=True, exist_ok=True)
    rec = {"leg": a.cmd, "channel": a.channel, "from": a.frm, "target": target, "fail": []}
    say("목표:", info["tag"], "(앱과 같은 check_latest, 채널 %s)" % SEED["update_channel"])
    try:
        (leg_portable if a.cmd == "portable" else leg_installed)(a, out, rec, target)
    except SystemExit as e:
        rec["fail"].append(str(e))
    write_summary(out, rec)
    return 0 if not rec["fail"] else 1


if __name__ == "__main__":
    sys.exit(main())
