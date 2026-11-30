# -*- coding: utf-8 -*-
"""기본 PDF 앱으로 설정 — Windows 기본 앱 화면을 연다 (마스터 SOT §14.10, 261107-14).

Windows 는 앱이 기본 앱을 스스로 바꾸지 못하게 막는다 — 앱은 **후보로 보이게만** 하고 그 화면을 연다.
- 설치판: 설치 프로그램이 넣은 HKLM 등록(`installer/PolyPDF.iss` [Registry])이 이 exe 를 가리키면 아무것도 쓰지 않는다.
  예전에 앱이 쓴 HKCU 키가 있으면 지운다(HKCU 가 HKLM 을 가려 옛 exe 를 열지 않게).
- 설치 정보 없음(휴대용·zip): 같은 꼴을 HKCU 에 쓴다.
레지스트리는 `Reg` 하나로만 만진다 — 검사는 가짜 `Reg` 를 넘긴다(실제 레지스트리를 건드리지 않는다).
"""
from __future__ import annotations

import os

from viewer.branding import APP_NAME, APP_ID, ALL_PHOTO_PROG_IDS, ALL_EXE_NAMES, NEW_ID, OLD_ID

ALL_APP_IDS = tuple(dict.fromkeys((APP_ID, NEW_ID, OLD_ID)))   # 261201-9: 지울 때는 이사 전·뒤 이름 모두

# 261114-8(마스터 §1.1): 등록 키·값 이름·기본 앱 화면 URI 는 제품 단위 내부 ID(이사 판부터 PolyPinax — installer MyAppId 와 같다).
#   ProgID 는 PDF 모드 이름이라 PolyPDF.pdf 그대로(바꾸면 사용자가 고른 기본 PDF 앱이 풀린다).
APP = APP_ID
PROG_ID = "PolyPDF.pdf"                     # installer/PolyPDF.iss MyProgId 와 같다
CAPS = r"Software\%s\Capabilities" % APP
REG_APPS = r"Software\RegisteredApplications"
OPEN_WITH = r"Software\Classes\.pdf\OpenWithProgids"
PROG_KEY = r"Software\Classes\%s" % PROG_ID
URI_MACHINE = "ms-settings:defaultapps?registeredAppMachine=" + APP
URI_USER = "ms-settings:defaultapps?registeredAppUser=" + APP
URI_PLAIN = "ms-settings:defaultapps"
HKLM, HKCU, HKU = "HKLM", "HKCU", "HKU"
# 261201-25: 사람 계정 하이브만 — 로컬·도메인(S-1-5-21-)·Microsoft Entra(S-1-12-1-). 시스템·서비스(S-1-5-18·-19·-20·-80-)·.DEFAULT 는 보지 않는다
USER_SID_PREFIXES = ("S-1-5-21-", "S-1-12-1-")


class Reg:
    """winreg 얇은 감싸기 — (뿌리, 경로, 이름) 으로 읽기·쓰기·지우기. 실패는 None/False."""

    def __init__(self):
        import winreg
        self.w = winreg
        self.roots = {HKLM: winreg.HKEY_LOCAL_MACHINE, HKCU: winreg.HKEY_CURRENT_USER, HKU: winreg.HKEY_USERS}

    def subkeys(self, root, path):
        """바로 아래 키 이름 목록(없으면 [])."""
        out = []
        try:
            with self.w.OpenKey(self.roots[root], path) as k:
                i = 0
                while True:
                    try:
                        out.append(self.w.EnumKey(k, i)); i += 1
                    except OSError:
                        break
        except OSError:
            pass
        return out

    def get(self, root, path, name=""):
        w = self.w
        for view in ((w.KEY_WOW64_64KEY, w.KEY_WOW64_32KEY) if root == HKLM else (0,)):
            try:
                with w.OpenKey(self.roots[root], path, 0, w.KEY_READ | view) as k:
                    return w.QueryValueEx(k, name)[0]
            except OSError:
                continue
        return None

    def has_key(self, root, path):
        try:
            with self.w.OpenKey(self.roots[root], path):
                return True
        except OSError:
            return False

    def set(self, root, path, name, value, none_type=False):
        w = self.w
        with w.CreateKey(self.roots[root], path) as k:
            if none_type:
                w.SetValueEx(k, name, 0, w.REG_NONE, b"")
            else:
                w.SetValueEx(k, name, 0, w.REG_SZ, value)

    def delete_value(self, root, path, name):
        try:
            with self.w.OpenKey(self.roots[root], path, 0, self.w.KEY_SET_VALUE) as k:
                self.w.DeleteValue(k, name)
            return True
        except OSError:
            return False

    def delete_tree(self, root, path):
        """path 와 그 아래를 지운다(아래부터)."""
        w = self.w
        try:
            with w.OpenKey(self.roots[root], path, 0, w.KEY_READ) as k:
                subs = []
                i = 0
                while True:
                    try:
                        subs.append(w.EnumKey(k, i)); i += 1
                    except OSError:
                        break
            for s in subs:
                self.delete_tree(root, path + "\\" + s)
            w.DeleteKey(self.roots[root], path)
            return True
        except OSError:
            return False


def _cmd(exe: str) -> str:
    return '"%s" "%%1"' % exe


def cmd_exe(cmd) -> str:
    """열기 명령 `"exe" "%1"` 의 실행 파일 경로(없으면 "")."""
    if not cmd:
        return ""
    c = str(cmd).strip()
    return c[1:c.find('"', 1)] if c.startswith('"') else c.split(" ")[0]


def _same_exe(cmd, exe: str) -> bool:
    first = cmd_exe(cmd)
    if not first:
        return False
    return os.path.normcase(os.path.abspath(first)) == os.path.normcase(os.path.abspath(exe))


def _under(path: str, folder: str) -> bool:
    if not path or not folder:
        return False
    p = os.path.normcase(os.path.abspath(path))
    f = os.path.normcase(os.path.abspath(folder)).rstrip("\\/")
    return p.startswith(f + os.sep)


def drive_present(path: str) -> bool:
    """path 의 드라이브 뿌리('E:\\'·'\\\\server\\share\\')가 있나 — 없으면(빠진 USB·끊긴 네트워크 드라이브) 그 안의 exe 가
    '없다' 고 판정하지 않는다(261201-21, 마스터 §14.10). 드라이브 없는 상대 경로는 있음으로."""
    d = os.path.splitdrive(str(path or ""))[0]
    return not d or os.path.exists(d + "\\")


def _gone(path: str, exists, drive_ok) -> bool:
    """정리·고침 대상인 '없는 실행 파일' — 파일이 없고, 그 드라이브는 있다."""
    return bool(path) and not exists(path) and drive_ok(path)


def installed_for(exe: str, reg) -> bool:
    """설치 프로그램의 HKLM 등록이 이 exe 를 가리키나(설치판에서 실행 중)."""
    return bool(reg.get(HKLM, REG_APPS, APP)) and _same_exe(reg.get(HKLM, PROG_KEY + r"\shell\open\command"), exe)


def remove_user_keys(reg, exe_name: str = "PolyPDF.exe", apps: bool = True) -> list:
    """앱이 HKCU 에 쓴 PDF 키만 지운다 — `.pdf` 키·다른 앱의 값·UserChoice 는 그대로. 지운 것 목록.
    261201-9: 이사 전·뒤 이름(`Software\\<APP_ID>\\Capabilities`·등록 값, `Applications\\<옛·새 EXE_NAME>`) 모두.
    apps=False(261201-14, 제거 프로그램): `Applications\\<exe>` 는 남긴다 — 어느 폴더를 가리키나는 부르는 쪽이 따로 본다."""
    done = []
    if reg.delete_tree(HKCU, PROG_KEY):
        done.append(PROG_KEY)
    if reg.delete_value(HKCU, OPEN_WITH, PROG_ID):
        done.append(OPEN_WITH + "\\" + PROG_ID)
    for app_id in ALL_APP_IDS:
        if reg.delete_value(HKCU, REG_APPS, app_id):
            done.append(REG_APPS + "\\" + app_id)
        caps = r"Software\%s\Capabilities" % app_id
        if reg.delete_tree(HKCU, caps):
            done.append(caps)
    for name in dict.fromkeys(n for n in (exe_name,) + tuple(ALL_EXE_NAMES) if n and apps):   # 빈 이름 = Applications 통째 — 막는다
        key = r"Software\Classes\Applications\%s" % name
        if reg.delete_tree(HKCU, key):
            done.append(key)
    return done


def unregister_user(reg) -> list:
    """`기본 앱 해제`(261201-9, 마스터 §14.10): 이 앱이 HKCU 에 쓴 기본 앱 후보(PDF·사진, 옛 이름 포함)를 모두 지운다.
    HKLM(설치판 PDF 후보)은 건드리지 않는다. 지운 것 목록."""
    from viewer import photo_default
    return remove_user_keys(reg) + photo_default.remove_user_keys(reg)


def _app_keys(exe_name):
    return r"Software\Classes\Applications\%s" % exe_name


def clean_dead_user_keys(reg, exe: str, installed: bool, exists=os.path.exists, drive_ok=drive_present) -> list:
    """시작 때 정리(261201-9, 마스터 §14.10 '시작 때 죽은 등록 정리'): HKCU 앱 키가 **없는 실행 파일**을 가리키면 —
    설치판(installed): PDF 키는 지운다(HKLM 의 같은 ProgID 가 이어받는다) / 그 밖: ProgID 명령을 이 exe 로 고친다
    (`repair_user_progids` — 사진은 설치판도 고친다). `Applications\\<옛·새 EXE_NAME>` 이 없는 exe 를 가리키면 지운다
    (휴대용이고 이름이 이 exe 와 같으면 고친다). 있는 exe 를 가리키는 키는 그대로. 드라이브 뿌리가 없는 exe(빠진 USB·끊긴
    네트워크 드라이브)도 그대로(261201-21, `drive_present`). 바꾼 키 목록."""
    def dead(cmd):
        return _gone(cmd_exe(cmd), exists, drive_ok) and not _same_exe(cmd, exe)

    done = []
    if installed and dead(reg.get(HKCU, PROG_KEY + r"\shell\open\command")):
        done += remove_user_keys(reg, os.path.basename(exe))
    done += repair_user_progids(reg, exe, exists, drive_ok)
    base = os.path.basename(exe).lower()
    for name in ALL_EXE_NAMES:
        key = _app_keys(name)
        if not dead(reg.get(HKCU, key + r"\shell\open\command")):
            continue
        if not installed and name.lower() == base:
            reg.set(HKCU, key + r"\shell\open\command", "", _cmd(exe))
        else:
            reg.delete_tree(HKCU, key)
        done.append(key)
    return done


def remove_keys_into(reg, folder: str) -> list:
    """제거 프로그램(261201-9): HKCU 키 중 **folder 안의 실행 파일**을 가리키는 것만 지운다 — PDF ProgID 면 PDF 키 전부,
    사진 ProgID 면 사진 키 전부, `Applications\\<EXE_NAME>` 은 저마다 folder 안을 가리킬 때만. 다른 폴더(휴대용)를 가리키는 것은
    그대로. Capabilities·등록 값은 exe 경로가 없고 HKCU `PolyPDF.pdf` 하나에 매여 있어 PDF 키와 함께 지운다(261201-14). 지운 것 목록."""
    from viewer import photo_default
    into = lambda key: _under(cmd_exe(reg.get(HKCU, key + r"\shell\open\command")), folder)
    done = []
    if into(PROG_KEY):
        done += remove_user_keys(reg, apps=False)
    if any(into(r"Software\Classes\%s" % pid) for pid in ALL_PHOTO_PROG_IDS):
        done += photo_default.remove_user_keys(reg)
    for name in ALL_EXE_NAMES:
        key = _app_keys(name)
        if into(key) and reg.delete_tree(HKCU, key):
            done.append(key)
    return done


class HiveReg:
    """다른 사용자의 HKCU 처럼 — `HKU\\<SID>` 하이브를 HKCU 자리에 놓는 감싸기(261201-25). `Software\\Classes\\…` 는
    `<SID>_Classes` 하이브로(HKCU\\Software\\Classes 의 실체 — `<SID>\\Software\\Classes` 는 그리로 가는 링크, 이 PC 실측),
    그 밖은 `<SID>\\…`. HKLM 등 다른 뿌리는 그대로 넘긴다."""

    _CLS = "software\\classes\\"

    def __init__(self, reg, sid: str):
        self.reg, self.sid = reg, sid

    def _map(self, root, path):
        if root != HKCU:
            return root, path
        if path.lower().startswith(self._CLS):
            return HKU, self.sid + "_Classes\\" + path[len(self._CLS):]
        return HKU, self.sid + "\\" + path

    def get(self, root, path, name=""):
        return self.reg.get(*self._map(root, path), name)

    def has_key(self, root, path):
        return self.reg.has_key(*self._map(root, path))

    def set(self, root, path, name, value, none_type=False):
        return self.reg.set(*self._map(root, path), name, value, none_type=none_type)

    def delete_value(self, root, path, name):
        return self.reg.delete_value(*self._map(root, path), name)

    def delete_tree(self, root, path):
        return self.reg.delete_tree(*self._map(root, path))


def user_hives(reg) -> list:
    """`HKEY_USERS` 에 올라와 있는 사람 계정 SID(로그인해 있는 사용자 — 로그오프한 사용자의 하이브는 없다).
    `<SID>_Classes` 가 함께 올라온 것만(HKCU\\Software\\Classes 를 바로 볼 수 있을 때)."""
    names = reg.subkeys(HKU, "")
    low = {n.lower() for n in names}
    return [n for n in names if n.upper().startswith(USER_SID_PREFIXES) and not n.lower().endswith("_classes")
            and (n + "_Classes").lower() in low]


def remove_keys_into_users(reg, folder: str) -> dict:
    """제거 프로그램(261201-25, 마스터 §14.10 '제거 프로그램'): 올라와 있는 **모든 사람 계정 하이브**에서 `remove_keys_into` —
    표준 사용자가 다른 관리자 계정으로 UAC 를 통과해도(제거 프로그램의 HKCU 는 그 관리자 것) 원래 사용자의 키가 정리된다.
    하이브마다 folder 안을 가리키는 키만 지우니 다른 사용자의 휴대용 키는 그대로. → {SID: 지운 것 목록}(지운 게 있는 하이브만)."""
    out = {}
    for sid in user_hives(reg):
        try:
            done = remove_keys_into(HiveReg(reg, sid), folder)
        except Exception:
            continue
        if done:
            out[sid] = done
    return out


def run_cli(argv, reg=None) -> int:
    """`--default-apps remove-into <폴더>` — 제거 프로그램이 부른다(창 없음). 0 = 성공(지울 것이 없어도).
    261201-25: 실행 계정의 HKCU 와 올라와 있는 모든 사람 계정 하이브(HKU)를 본다."""
    if len(argv) >= 2 and argv[0] == "remove-into":
        try:
            reg = reg or Reg()
            done = remove_keys_into(reg, argv[1])
            done = bool(done) | bool(remove_keys_into_users(reg, argv[1]))
            if done:
                from viewer.photo_default import notify_assoc_changed
                notify_assoc_changed()
            return 0
        except Exception:
            return 1
    return 2


def write_user_keys(reg, exe: str, desc: str, app_desc: str) -> None:
    """설치 프로그램 [Registry] 와 같은 꼴을 HKCU 에 — 휴대용·zip 판."""
    reg.set(HKCU, PROG_KEY, "", desc)
    reg.set(HKCU, PROG_KEY + r"\DefaultIcon", "", '"%s",0' % exe)
    reg.set(HKCU, PROG_KEY + r"\shell\open\command", "", _cmd(exe))
    reg.set(HKCU, OPEN_WITH, PROG_ID, None, none_type=True)
    reg.set(HKCU, CAPS, "ApplicationName", APP_NAME)          # 기본 앱 화면에 보이는 이름(261114-6)
    reg.set(HKCU, CAPS, "ApplicationDescription", app_desc)
    reg.set(HKCU, CAPS + r"\FileAssociations", ".pdf", PROG_ID)
    reg.set(HKCU, REG_APPS, APP, CAPS)
    base = os.path.basename(exe)
    reg.set(HKCU, r"Software\Classes\Applications\%s\shell\open\command" % base, "", _cmd(exe))
    reg.set(HKCU, r"Software\Classes\Applications\%s" % base, "FriendlyAppName", APP_NAME)   # '연결 프로그램' 목록 이름


def prepare(exe: str, frozen: bool, reg, desc: str = "PDF (" + APP_NAME + ")", app_desc: str = APP_NAME) -> dict:
    """무엇을 할지 정하고 레지스트리를 맞춘다. → {"kind": "dev"|"installed"|"user", "uris": [...], "removed": [...]}"""
    if not frozen:
        return {"kind": "dev", "uris": [], "removed": []}
    if installed_for(exe, reg):
        return {"kind": "installed", "uris": [URI_MACHINE, URI_PLAIN],
                "removed": remove_user_keys(reg, os.path.basename(exe))}
    write_user_keys(reg, exe, desc, app_desc)
    return {"kind": "user", "uris": [URI_USER, URI_PLAIN], "removed": []}


def repair_user_progids(reg, exe: str, exists=os.path.exists, drive_ok=drive_present) -> list:
    """261114-8(이사 판): HKCU 에 앱이 쓴 ProgID(PDF `PolyPDF.pdf`·사진 `PolyPix.photo`/옛 `PolyPDF.photo`)의 열기 명령이
    **없는 실행 파일**을 가리키면 지금 실행 파일로 고친다 — 실행 파일 이름·설치 폴더가 바뀌어도 사용자가 고른 기본 앱이 그대로 열리게.
    있는 실행 파일(다른 휴대용 폴더 등)·드라이브 뿌리가 없는 실행 파일(빠진 USB 등, 261201-21)을 가리키면 건드리지 않는다. 고친 키 목록."""
    done = []
    for pid in (PROG_ID,) + tuple(ALL_PHOTO_PROG_IDS):
        key = r"Software\Classes\%s\shell\open\command" % pid
        cur = reg.get(HKCU, key)
        if not cur:
            continue
        c = str(cur).strip()
        first = c[1:c.find('"', 1)] if c.startswith('"') else c.split(" ")[0]
        if _gone(first, exists, drive_ok) and not _same_exe(cur, exe):
            reg.set(HKCU, key, "", _cmd(exe))
            icon = r"Software\Classes\%s\DefaultIcon" % pid
            if reg.get(HKCU, icon):
                if pid == PROG_ID:
                    reg.set(HKCU, icon, "", '"%s",0' % exe)
                else:                         # 261120-16(사진 SOT §4.45): 사진 ProgID 는 파랑 사진 아이콘
                    from viewer.photo_default import icon_value
                    reg.set(HKCU, icon, "", icon_value(exe))
            done.append(key)
    return done


def open_settings(uris, opener) -> str:
    """차례로 열어 본다 — 연 URI, 다 못 열면 ""."""
    for u in uris:
        try:
            if opener(u):
                return u
        except Exception:
            continue
    return ""
