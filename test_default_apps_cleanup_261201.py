# -*- coding: utf-8 -*-
"""휴대용 폴더를 지워도 남는 기본 앱 HKCU 키 — 세 길 (261201-9, 마스터 §14.10 · 사진 보기 SOT §4.45 '지우는 범위', 사용자 결정 '셋 다').

**사용자의 실제 기본 앱 등록은 건드리지 않는다** — A~C 는 가짜 레지스트리, D 는 실제 winreg 를 **시험용 키**
(`HKCU\\Software\\PolyPinaxTest261201_<pid>\\…`) 아래로 옮긴 꼴로만 쓰고 끝에 지운다. E 의 실제 `main.py --default-apps` 는
지금 만든 **빈 임시 폴더**를 가리키는 키만 지우므로 실제 등록에 닿지 않는다.
A. 시작 때 정리 `clean_dead_user_keys` — 설치판: 죽은 PDF 키 지움(다른 앱 값 그대로)·사진은 이 exe 로 고침·죽은 Applications 지움 /
   휴대용: PDF·같은 이름 Applications 는 고침, 옛 이름 Applications 는 지움 / 있는 exe 를 가리키는 키는 그대로
B. `기본 앱 해제` — 실제 메뉴 항목(tools.default_apps_off)을 눌러 HKCU 앱 키(옛·새 이름) 모두 지움, HKLM·다른 앱 값은 그대로,
   [아니요]면 아무것도 지우지 않음, 개발 실행은 안내만
C. `remove_keys_into` — 그 폴더를 가리키는 PDF·Applications 만, 다른 폴더(휴대용)의 사진 등록은 그대로
D. 실제 `Reg`(winreg) 로 쓰기 → `unregister_user` → 시험용 키 아래가 비었다 · 실제 HKU 에서 내 하이브를 `HiveReg` 로(261201-25)
F. 제거 — 올라와 있는 모든 사람 계정 하이브(HKU, `remove_keys_into_users`): 원래 사용자의 설치 폴더 키는 지우고
   다른 사용자의 휴대용 키·시스템 하이브는 그대로(261201-25, 가짜 레지스트리)
E. 설치 프로그램 — 제거(usUninstall, /KEEPPRINTER 아님)에서 `--default-apps remove-into "{app}"`, Capabilities `uninsdeletekey` ·
   `main.py --default-apps` 길(모르는 명령 2, 빈 폴더 remove-into 0) · 시작 길 `_repair_progids` 가 clean_dead_user_keys 를 부른다
"""
import os, re, subprocess, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_default_apps_cleanup_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "기본 앱 정리", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(t=0.3):
    end = time.monotonic() + t
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


class FakeReg:
    """(뿌리, 경로 소문자) → {이름: 값}."""

    def __init__(self):
        self.keys = {}

    def _k(self, root, path):
        return (root, path.lower())

    def get(self, root, path, name=""):
        return self.keys.get(self._k(root, path), {}).get(name)

    def has_key(self, root, path):
        return self._k(root, path) in self.keys

    def set(self, root, path, name, value, none_type=False):
        parts = path.split("\\")
        for i in range(1, len(parts) + 1):
            self.keys.setdefault(self._k(root, "\\".join(parts[:i])), {})
        self.keys[self._k(root, path)][name] = b"" if none_type else value

    def delete_value(self, root, path, name):
        d = self.keys.get(self._k(root, path))
        if d is not None and name in d:
            del d[name]
            return True
        return False

    def delete_tree(self, root, path):
        p = path.lower()
        hit = [k for k in self.keys if k[0] == root and (k[1] == p or k[1].startswith(p + "\\"))]
        for k in hit:
            del self.keys[k]
        return bool(hit)

    def subkeys(self, root, path):
        p = path.lower()
        pre = p + "\\" if p else ""
        return sorted({k[1][len(pre):].split("\\")[0] for k in self.keys
                       if k[0] == root and k[1].startswith(pre) and k[1] != p})


from viewer import pdf_default as pdd
from viewer import photo_default as phd
from viewer import branding as _br
H, L = pdd.HKCU, pdd.HKLM
INST = r"C:\Program Files\PolyPinax\PolyPinax.exe"
GONE = r"E:\USB\PolyPinax\PolyPinax.exe"              # 지운 휴대용 폴더
GONE_OLD = r"C:\Program Files\PolyPDF\PolyPDF.exe"      # 이사 전 설치 폴더(없음)
LIVE = r"D:\Other\PolyPinax\PolyPinax.exe"             # 다른 휴대용(있음)
HERE = r"F:\Port\PolyPinax\PolyPinax.exe"              # 지금 켠 휴대용
EXISTS = {INST.lower(), LIVE.lower(), HERE.lower()}
exists = lambda p: str(p).lower() in EXISTS
ANY_DRIVE = lambda p: True                                # 가짜 경로의 드라이브(E: 등)는 있다고 본다 — 실제 드라이브 판정은 A 의 261201-21 줄에서
cmd = lambda exe: '"%s" "%%1"' % exe
PDF_CMD = pdd.PROG_KEY + r"\shell\open\command"
PH_KEY = r"Software\Classes\%s" % phd.PROG_ID
PH_CMD = PH_KEY + r"\shell\open\command"
APPS = lambda n: r"Software\Classes\Applications\%s" % n
need = all(hasattr(pdd, n) for n in ("clean_dead_user_keys", "unregister_user", "remove_keys_into", "run_cli")) \
    and hasattr(phd, "remove_user_keys")
chk(need, "새 함수(clean_dead_user_keys·unregister_user·remove_keys_into·run_cli·photo remove_user_keys)")


def installed_hklm(r):
    """설치 프로그램 [Registry] 꼴(HKLM) — INST 를 가리킨다."""
    r.set(L, pdd.REG_APPS, pdd.APP, pdd.CAPS)
    r.set(L, pdd.PROG_KEY + r"\shell\open\command", "", cmd(INST))
    r.set(L, pdd.OPEN_WITH, pdd.PROG_ID, None, none_type=True)


def portable_keys(r, exe):
    pdd.write_user_keys(r, exe, "PDF", "PDF")
    phd.write_user_keys(r, exe, "Photo", "PolyPinax Photo", "PolyPinax", ico="x.ico")


if need:
    # ── A. 시작 때 정리 ──
    r = FakeReg(); installed_hklm(r); portable_keys(r, GONE)
    r.set(H, pdd.OPEN_WITH, "Other.pdf", None, none_type=True)          # 다른 앱 값
    r.set(H, APPS("PolyPDF.exe") + r"\shell\open\command", "", cmd(GONE_OLD))
    done = pdd.clean_dead_user_keys(r, INST, pdd.installed_for(INST, r), exists=exists, drive_ok=ANY_DRIVE)
    chk(pdd.installed_for(INST, r), "A 설치판 판정(HKLM 이 이 exe)")
    chk(not r.has_key(H, pdd.PROG_KEY) and r.get(H, pdd.OPEN_WITH, pdd.PROG_ID) is None
        and r.get(H, pdd.REG_APPS, pdd.APP) is None and not r.has_key(H, pdd.CAPS),
        "A 설치판 — 죽은 HKCU PDF 키를 지운다(HKLM 이 이어받음)", str(done))
    chk(r.get(H, pdd.OPEN_WITH, "Other.pdf") is not None and r.get(L, pdd.PROG_KEY + r"\shell\open\command") == cmd(INST),
        "A 다른 앱 값·HKLM 은 그대로")
    chk(r.get(H, PH_CMD) == cmd(INST) and r.get(H, pdd.REG_APPS, phd.APP) is not None,
        "A 설치판 — 사진은 지우지 않고 이 exe 로 고친다(HKLM 에 사진 등록 없음)", str(r.get(H, PH_CMD)))
    chk(not r.has_key(H, APPS("PolyPDF.exe")) and not r.has_key(H, APPS("PolyPinax.exe")),
        "A 죽은 Applications\\<옛·새 EXE_NAME> 지움")

    r = FakeReg(); portable_keys(r, GONE)
    r.set(H, APPS("PolyPDF.exe") + r"\shell\open\command", "", cmd(GONE_OLD))
    pdd.clean_dead_user_keys(r, HERE, pdd.installed_for(HERE, r), exists=exists, drive_ok=ANY_DRIVE)
    chk(r.get(H, PDF_CMD) == cmd(HERE) and r.get(H, PH_CMD) == cmd(HERE),
        "A 휴대용 — PDF·사진 명령을 이 exe 로 고친다", "%s %s" % (r.get(H, PDF_CMD), r.get(H, PH_CMD)))
    chk(r.get(H, APPS("PolyPinax.exe") + r"\shell\open\command") == cmd(HERE) and not r.has_key(H, APPS("PolyPDF.exe")),
        "A 휴대용 — 같은 이름 Applications 는 고치고 옛 이름은 지운다")

    r = FakeReg(); installed_hklm(r); portable_keys(r, LIVE)
    before = {k: dict(v) for k, v in r.keys.items()}
    done = pdd.clean_dead_user_keys(r, INST, True, exists=exists, drive_ok=ANY_DRIVE)
    chk(done == [] and r.keys == before, "A 있는 exe(다른 휴대용)를 가리키는 키는 그대로", str(done))

    # 261201-21: 드라이브 뿌리가 없으면(빠진 USB·끊긴 네트워크 드라이브) '없음' 으로 보지 않는다 — 실제 드라이브를 보는 기본 판정으로
    USB = r"Z:\Port\PolyPinax\PolyPinax.exe"
    for drv in (USB, r"\\nosuchserver261201\share\PolyPinax\PolyPinax.exe"):
        r = FakeReg(); installed_hklm(r); portable_keys(r, drv)
        before = {k: dict(v) for k, v in r.keys.items()}
        done = pdd.clean_dead_user_keys(r, INST, True, exists=lambda p, d=drv: str(p).lower() in EXISTS and p != d)
        chk(done == [] and r.keys == before, "A 드라이브 뿌리가 없는 휴대용 키는 그대로(%s)" % drv[:12], str(done))

    # ── C. remove_keys_into ──
    r = FakeReg(); installed_hklm(r); pdd.write_user_keys(r, INST, "PDF", "PDF")
    phd.write_user_keys(r, LIVE, "Photo", "PolyPinax Photo", "PolyPinax", ico="x.ico")
    r.set(H, pdd.OPEN_WITH, "Other.pdf", None, none_type=True)
    done = pdd.remove_keys_into(r, os.path.dirname(INST))
    chk(not r.has_key(H, pdd.PROG_KEY) and not r.has_key(H, APPS("PolyPinax.exe")) and r.get(H, pdd.OPEN_WITH, "Other.pdf") is not None,
        "C 그 폴더를 가리키는 PDF·Applications 만 지운다", str(done))
    chk(r.get(H, PH_CMD) == cmd(LIVE) and r.get(L, pdd.REG_APPS, pdd.APP),
        "C 다른 폴더(휴대용)의 사진 등록·HKLM 은 그대로")
    r2 = FakeReg(); phd.write_user_keys(r2, INST, "Photo", "PolyPinax Photo", "PolyPinax", ico="x.ico")
    pdd.remove_keys_into(r2, os.path.dirname(INST) + "\\")
    chk(not r2.has_key(H, PH_KEY) and r2.get(H, pdd.REG_APPS, phd.APP) is None
        and r2.get(H, phd.open_with_key(".jpg"), phd.PROG_ID) is None,
        "C 그 폴더를 가리키는 사진 ProgID 면 사진 키 전부(끝 \\ 가 있어도)")
    chk(pdd.remove_keys_into(FakeReg(), r"C:\Program Files\PolyPinaxX") == [] and not pdd._under(INST, r"C:\Program Files\PolyPin"),
        "C 이름이 앞부분만 같은 폴더는 '안' 이 아니다")
    # 261201-14: PDF ProgID 가 설치 폴더여도 다른 폴더(휴대용)를 가리키는 Applications\<옛·새 EXE_NAME> 은 그대로
    r3 = FakeReg(); installed_hklm(r3); pdd.write_user_keys(r3, INST, "PDF", "PDF")
    r3.set(H, APPS("PolyPinax.exe") + r"\shell\open\command", "", cmd(LIVE))
    r3.set(H, APPS("PolyPDF.exe") + r"\shell\open\command", "", cmd(r"D:\Old\PolyPDF\PolyPDF.exe"))
    done = pdd.remove_keys_into(r3, os.path.dirname(INST))
    chk(not r3.has_key(H, pdd.PROG_KEY) and r3.get(H, APPS("PolyPinax.exe") + r"\shell\open\command") == cmd(LIVE)
        and r3.get(H, APPS("PolyPDF.exe") + r"\shell\open\command") is not None,
        "C PDF 키를 지워도 휴대용을 가리키는 Applications 키는 그대로(261201-14)", str(done))

# ── F. 제거 — 올라와 있는 모든 사용자 하이브(HKU) (261201-25) ──
#   표준 사용자가 다른 관리자 계정으로 UAC 를 통과하면 제거 프로그램의 HKCU 는 그 관리자 것 — 원래 사용자 하이브(HKU\<SID>)도 본다
print("=== F. 제거 — HKU 하이브 모두 ===")
hku_fn = getattr(pdd, "remove_keys_into_users", None)
chk(callable(hku_fn) and hasattr(pdd, "HiveReg"), "F pdf_default.remove_keys_into_users·HiveReg 가 있다")
if callable(hku_fn) and hasattr(pdd, "HiveReg"):
    U = pdd.HKU
    ORIG, ADMIN, OTHER = "S-1-5-21-1-2-3-1001", "S-1-5-21-1-2-3-500", "S-1-12-1-9-9-9-9"
    r = FakeReg(); installed_hklm(r)
    for sid in (ORIG, ADMIN, OTHER, "S-1-5-18", ".DEFAULT"):
        r.set(U, sid + r"\Software", "x", "1")                       # 올라온 하이브(사용자 Software)
        r.set(U, sid + r"_Classes\.txt", "", "txtfile")               # _Classes 하이브
    hv = lambda sid: pdd.HiveReg(r, sid)
    portable_keys(hv(ORIG), INST)                                     # 원래 사용자 — 설치판으로 기본 앱 설정(PDF·사진·Applications)
    hv(ORIG).set(H, pdd.OPEN_WITH, "Other.pdf", None, none_type=True)
    portable_keys(hv(OTHER), LIVE)                                    # 다른 사용자 — 자기 휴대용
    portable_keys(hv("S-1-5-18"), INST)                               # 시스템 계정 하이브는 손대지 않는다
    chk(r.has_key(U, ORIG + r"_Classes\PolyPDF.pdf") and r.get(U, ORIG + r"\Software\RegisteredApplications", pdd.APP),
        "F HiveReg — Classes 는 <SID>_Classes 하이브로, 그 밖은 <SID> 하이브로")
    done = hku_fn(r, os.path.dirname(INST))
    chk(not r.has_key(U, ORIG + r"_Classes\PolyPDF.pdf") and not r.has_key(U, ORIG + r"_Classes\%s" % phd.PROG_ID)
        and not r.has_key(U, ORIG + r"_Classes\Applications\PolyPinax.exe")
        and r.get(U, ORIG + r"\Software\RegisteredApplications", pdd.APP) is None,
        "F 원래 사용자 하이브의 설치 폴더 키를 지운다", str(done))
    chk(r.get(U, ORIG + r"_Classes\.pdf\OpenWithProgids", "Other.pdf") is not None and r.get(U, ORIG + r"_Classes\.txt") == "txtfile",
        "F 원래 사용자의 다른 앱 값은 그대로")
    chk(r.get(U, OTHER + r"_Classes\PolyPDF.pdf\shell\open\command") == cmd(LIVE)
        and r.get(U, OTHER + r"_Classes\Applications\PolyPinax.exe\shell\open\command") == cmd(LIVE),
        "F 다른 사용자(S-1-12 Entra 포함)의 휴대용 키는 그대로")
    chk(r.has_key(U, r"S-1-5-18_Classes\PolyPDF.pdf"), "F 시스템·서비스 하이브(S-1-5-18 등)는 보지 않는다")
    chk([s.lower() for s in done] == [ORIG.lower()], "F 지운 하이브 = 원래 사용자 하나", str(sorted(done)))   # FakeReg 는 소문자로 둔다
    rc = pdd.run_cli(["remove-into", os.path.dirname(INST)], reg=FakeReg())
    chk(rc == 0, "F run_cli 가 reg 를 받아 하이브를 돈다(빈 레지스트리 0)", str(rc))

# ── B. 기본 앱 해제 — 실제 메뉴 항목 ──
_frozen, _exe = getattr(sys, "frozen", None), sys.executable


def set_frozen(on, exe=HERE):
    if on:
        sys.frozen = True
        sys.executable = exe
    else:
        sys.executable = _exe
        if _frozen is None:
            if hasattr(sys, "frozen"):
                del sys.frozen
        else:
            sys.frozen = _frozen


fake = {"reg": FakeReg()}
_real_reg = pdd.Reg
pdd.Reg = lambda: fake["reg"]                          # 메뉴가 만드는 레지스트리 = 가짜(실제 HKCU 에 닿지 않게)
notified = []
phd.notify_assoc_changed = lambda: notified.append(1)
infos, answer = [], {"yes": True}
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else "") or 0)
QMessageBox.question = staticmethod(
    lambda *a, **k: QMessageBox.StandardButton.Yes if answer["yes"] else QMessageBox.StandardButton.No)
try:
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 800); mw.show(); pump()
    act = (getattr(mw, "_cmds", {}) or {}).get("tools.default_apps_off")
    chk(act is not None and act.text() == "기본 앱 해제", "B 도구 탭 설치·설정 ▾ 에 '기본 앱 해제'(tools.default_apps_off)")
    if act is not None and need:
        r = fake["reg"]; installed_hklm(r); portable_keys(r, HERE)
        # 이사 전 이름의 사진·PDF 등록도
        r.set(H, r"Software\Classes\PolyPDF.photo\shell\open\command", "", cmd(GONE_OLD))
        r.set(H, phd.open_with_key(".png"), "PolyPDF.photo", None, none_type=True)
        r.set(H, r"Software\PolyPDF\PhotoCapabilities", "ApplicationName", "x")
        r.set(H, pdd.REG_APPS, "PolyPDFPhoto", r"Software\PolyPDF\PhotoCapabilities")
        r.set(H, r"Software\PolyPDF\Capabilities", "ApplicationName", "x")
        r.set(H, pdd.REG_APPS, "PolyPDF", r"Software\PolyPDF\Capabilities")
        r.set(H, phd.open_with_key(".jpg"), "Other.jpg", None, none_type=True)
        r.set(H, r"Software\PolyPDF", "Keep", "1")                 # 부모 키의 다른 값은 그대로
        answer["yes"] = False
        set_frozen(True); act.trigger(); pump(0.1); set_frozen(False)
        chk(r.has_key(H, pdd.PROG_KEY) and r.has_key(H, PH_KEY), "B [아니요]면 지우지 않는다")
        answer["yes"] = True; infos.clear(); notified.clear()
        set_frozen(True); act.trigger(); pump(0.1); set_frozen(False)
        left = sorted(k[1] for k in r.keys if k[0] == H and any(s in k[1] for s in ("polypdf", "polypix", "polypinax"))
                      and k[1] not in (r"software\polypdf", r"software\polypinax"))   # 부모 키(빈 키·다른 값)는 남는다
        vals = [(p, n) for (root, p), d in r.keys.items() if root == H for n in d
                if any(s in str(n).lower() for s in ("polypdf", "polypix", "polypinax"))]
        chk(not left and not vals, "B HKCU 앱 키(PDF·사진, 옛·새 이름)를 모두 지운다", "%s %s" % (left, vals))
        chk(r.get(H, phd.open_with_key(".jpg"), "Other.jpg") is not None and r.get(H, r"Software\PolyPDF", "Keep") == "1",
            "B 다른 앱 값·부모 키의 다른 값은 그대로")
        chk(r.get(L, pdd.REG_APPS, pdd.APP) and r.get(L, pdd.PROG_KEY + r"\shell\open\command") == cmd(INST),
            "B HKLM(설치판 PDF 후보)은 건드리지 않는다")
        chk(notified and infos and "지웠습니다" in infos[-1], "B 탐색기에 알리고 결과를 알린다", str(infos))
        infos.clear()
        set_frozen(True, INST); act.trigger(); pump(0.1); set_frozen(False)
        chk(infos and "지울 기본 앱 후보가 없습니다" in infos[-1] and "제거 프로그램" in infos[-1],
            "B 지울 것이 없으면 그렇게, 설치판이면 HKLM 은 제거 프로그램 몫이라고", str(infos))
        fake["reg"] = r3 = FakeReg(); portable_keys(r3, HERE); infos.clear()
        act.trigger(); pump(0.1)                                    # 개발 실행
        chk(r3.has_key(H, pdd.PROG_KEY) and infos and "개발 실행" in infos[-1], "B 개발 실행은 지우지 않고 안내만", str(infos))
    mw.close()
except Exception as e:
    import traceback; traceback.print_exc()
    chk(False, "B 실행 중 예외", repr(e))
finally:
    pdd.Reg = _real_reg
    set_frozen(False)

# ── D. 실제 winreg — 시험용 키 아래로 옮긴 꼴 ──
if need:
    import winreg
    SANDBOX = r"Software\PolyPinaxTest261201_%d" % os.getpid()

    class SandReg:
        """실제 `Reg` 에 위임 — 경로만 시험용 키 아래로(HKLM 도 HKCU 시험용 키 아래). 실제 Reg 의 재귀는 실제 Reg 안에서 돈다."""

        def __init__(self):
            self.raw = _real_reg()

        def _p(self, root, path):
            return "%s\\%s\\%s" % (SANDBOX, root, path)

        def get(self, root, path, name=""):
            return self.raw.get(H, self._p(root, path), name)

        def has_key(self, root, path):
            return self.raw.has_key(H, self._p(root, path))

        def set(self, root, path, name, value, none_type=False):
            return self.raw.set(H, self._p(root, path), name, value, none_type)

        def delete_value(self, root, path, name):
            return self.raw.delete_value(H, self._p(root, path), name)

        def delete_tree(self, root, path):
            return self.raw.delete_tree(H, self._p(root, path))

    sr = SandReg()

    def has_val(path, name):
        """빈 REG_NONE 은 값이 None 으로 읽혀 get 으로 가릴 수 없다 — 값이 있는지만 본다."""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sr._p(H, path)) as k:
                winreg.QueryValueEx(k, name)
            return True
        except OSError:
            return False

    try:
        portable_keys(sr, HERE)
        sr.set(H, pdd.OPEN_WITH, "Other.pdf", None, none_type=True)
        chk(sr.get(H, PDF_CMD) == cmd(HERE) and sr.get(H, PH_CMD) == cmd(HERE) and has_val(phd.open_with_key(".jpg"), phd.PROG_ID),
            "D 실제 winreg(시험용 키)에 썼다")
        done = pdd.unregister_user(sr)
        got = {"pdf": sr.has_key(H, pdd.PROG_KEY), "photo": sr.has_key(H, PH_KEY), "caps": sr.has_key(H, pdd.CAPS),
               "pcaps": sr.has_key(H, phd.CAPS), "regapp": has_val(pdd.REG_APPS, pdd.APP),
               "jpg": has_val(phd.open_with_key(".jpg"), phd.PROG_ID), "pdfow": has_val(pdd.OPEN_WITH, pdd.PROG_ID),
               "other": has_val(pdd.OPEN_WITH, "Other.pdf")}
        chk(got == dict.fromkeys(got, False) | {"other": True},
            "D 실제 winreg 지우기 길 — 앱 키만 지우고 다른 앱 값은 남는다", "%d개 %s" % (len(done), got))
    finally:
        _real_reg().delete_tree(H, SANDBOX)                    # 옮기지 않은 실제 Reg 로 시험용 키 하나만
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, SANDBOX).Close()
        chk(False, "D 시험용 키를 지웠다")
    except OSError:
        chk(True, "D 시험용 키를 지웠다")

    # 261201-25: 실제 HKU — 내 하이브를 HiveReg 로 보면 HKCU 와 같은 곳(시험용 키·Classes 아래 시험용 키 하나만)
    if hasattr(pdd, "HiveReg"):
        rr = _real_reg()
        mark = "PolyPinaxTest261201_%d" % os.getpid()
        cls_key = r"Software\Classes\%s" % mark
        try:
            rr.set(H, SANDBOX, "probe", mark)
            mine = [s for s in pdd.user_hives(rr) if pdd.HiveReg(rr, s).get(H, SANDBOX, "probe") == mark]
            chk(len(mine) == 1, "D 실제 HKU — 올라온 사람 계정 하이브 중 내 것을 찾는다", str(pdd.user_hives(rr)))
            if mine:
                hv = pdd.HiveReg(rr, mine[0])
                hv.set(H, cls_key + r"\shell\open\command", "", cmd(HERE))
                chk(rr.get(H, cls_key + r"\shell\open\command") == cmd(HERE), "D 실제 HKU — <SID>_Classes 에 쓴 것이 HKCU\\Software\\Classes 에 보인다")
                hv.delete_tree(H, cls_key)
                chk(not rr.has_key(H, cls_key), "D 실제 HKU — HiveReg 로 지우면 HKCU 에서도 사라진다")
        finally:
            rr.delete_tree(H, cls_key)
            rr.delete_tree(H, SANDBOX)

# ── E. 설치 프로그램·명령줄·시작 길 ──
iss = open(os.path.join(ROOT, "installer", "PolyPDF.iss"), encoding="utf-8-sig").read()
m = re.search(r"procedure CurUninstallStepChanged.*?\nend;", iss, re.S)
body = m.group(0) if m else ""
blk = re.search(r"usUninstall\)\s+and\s+\(UPos\('/KEEPPRINTER'.*?\n  end;", body, re.S)
chk(blk is not None and "--default-apps remove-into" in blk.group(0) and "{app}" in blk.group(0),
    "E 제거(usUninstall·/KEEPPRINTER 아님)에서 --default-apps remove-into \"{app}\"")
chk(re.search(r'Subkey: "Software\\\{#MyAppId\}\\Capabilities";[^\n]*Flags: uninsdeletekey', iss) is not None,
    "E HKLM Capabilities 는 uninsdeletekey")
main_src = open(os.path.join(ROOT, "main.py"), encoding="utf-8").read()
rp = re.search(r"def _repair_progids\(\).*?\n\n\n", main_src, re.S)
chk(rp is not None and "clean_dead_user_keys" in rp.group(0), "E 시작 길 _repair_progids 가 clean_dead_user_keys 를 부른다")
empty = tempfile.mkdtemp(prefix="defapps_")
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
rc_bad = subprocess.run([sys.executable, os.path.join(ROOT, "main.py"), "--default-apps", "nope"], cwd=ROOT, env=env,
                        capture_output=True, timeout=60).returncode
rc_ok = subprocess.run([sys.executable, os.path.join(ROOT, "main.py"), "--default-apps", "remove-into", empty], cwd=ROOT, env=env,
                       capture_output=True, timeout=60).returncode
chk(rc_bad == 2 and rc_ok == 0, "E main.py --default-apps — 모르는 명령 2, 빈 폴더 remove-into 0(창 없이)", "%s %s" % (rc_bad, rc_ok))
os.rmdir(empty)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
