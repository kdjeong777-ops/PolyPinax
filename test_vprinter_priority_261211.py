# -*- coding: utf-8 -*-
"""261211-97: 가상 프린터 받기 실행의 우선순위 — 보통(가상 프린터 SOT §4.4).

사용자 보고 'PPT 인쇄돼서 잘 떴고 … 책갈피창 파일명에서 오른쪽 단추로 옵션창을 불러 폴더 이동하려는데, 몇 번 눌러도 한동안 옵션창이 안 떴다.
 좀 시간 지나서는 됐다'. 이 PC 의 예약 작업 'PolyPDF Print Receiver' 는 <Priority> 가 없어 작업 스케줄러 기본 7(보통 아래)이었다 —
창이 없을 때 그 `--printed` 실행이 그대로 창이 되어 인쇄한 프로그램·백신이 바쁜 동안 화면 일이 밀렸다.
  P1 새 작업 XML 은 <Priority>4</Priority>(보통)
  P2 이미 있는 옛 작업(우선순위 없음 = 7)은 명령이 같아도 다시 만든다 · P3 이미 4 면 건드리지 않는다
  P4 `normal_priority()` — 낮게 뜬 실행(CPU 보통 아래·메모리·입출력 낮음)을 실제로 보통으로 되돌린다(자식 프로세스에서 실측)
  P5 main.py `--printed` 는 받기 통로를 잡기 전에 `normal_priority()` 를 부른다
"""
import os, sys, subprocess, re
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from viewer import vprinter_recv as R

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


xml = R._task_xml(r"C:\P\PolyPinax.exe", "--printed")
chk("<Priority>4</Priority>" in xml, "P1 새 예약 작업은 <Priority>4</Priority>(보통)", xml[:400])

_gx, _rg, _lc = R._task_get_xml, R._task_register, R.launch_command
regs, have = [], {"xml": None}
R._task_get_xml = lambda name: have["xml"]
R._task_register = lambda name, x: (regs.append(x), True)[1]
R.launch_command = lambda: (r"C:\P\PolyPinax.exe", "--printed")
try:
    have["xml"] = re.sub(r"<Priority>\d+</Priority>", "", xml)            # 1.1.2-beta.2 까지 만든 작업
    chk(R.ensure_task() and len(regs) == 1 and "<Priority>4</Priority>" in regs[0],
        "P2 옛 작업(우선순위 없음 = 기본 7)은 명령이 같아도 보통 우선순위로 다시 만든다", str(len(regs)))
    regs.clear()
    have["xml"] = xml
    chk(not R.ensure_task() and not regs, "P3 이미 보통 우선순위면 건드리지 않는다", str(len(regs)))
finally:
    R._task_get_xml, R._task_register, R.launch_command = _gx, _rg, _lc

if os.name == "nt":
    probe = r'''
import sys, ctypes
from ctypes import wintypes
sys.path.insert(0, sys.argv[1])
k = ctypes.WinDLL("kernel32"); nt = ctypes.WinDLL("ntdll")
k.GetCurrentProcess.restype = wintypes.HANDLE
h = k.GetCurrentProcess()
k.GetPriorityClass.argtypes = [wintypes.HANDLE]
class M(ctypes.Structure):
    _fields_ = [("p", wintypes.ULONG)]
k.SetProcessInformation.argtypes = k.GetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
nt.NtSetInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG]
nt.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p]
k.SetProcessInformation(h, 0, ctypes.byref(M(2)), 4)                       # 작업 스케줄러가 낮춘 모양
nt.NtSetInformationProcess(h, 33, ctypes.byref(wintypes.ULONG(1)), 4)
def now():
    m = M(0); io = wintypes.ULONG(0)
    k.GetProcessInformation(h, 0, ctypes.byref(m), 4)
    nt.NtQueryInformationProcess(h, 33, ctypes.byref(io), 4, None)
    return "%x %d %d" % (k.GetPriorityClass(h), m.p, io.value)
before = now()
from viewer.vprinter_recv import normal_priority
normal_priority()
print(before, "|", now())
'''
    BELOW_NORMAL = 0x4000
    out = subprocess.run([sys.executable, "-c", probe, os.path.dirname(os.path.abspath(__file__))],
                         capture_output=True, text=True, creationflags=BELOW_NORMAL, timeout=60)
    line = (out.stdout or "").strip().splitlines()[-1:] or [out.stderr[-300:]]
    try:
        before, after = [x.strip().split() for x in line[0].split("|")]
        chk(before[0] == "4000" and int(before[1]) < 5 and int(before[2]) < 2, "P4 준비 — 낮게 뜬 실행(보통 아래·메모리·입출력 낮음)", line[0])
        chk(after == ["20", "5", "2"], "P4 normal_priority() 가 CPU·메모리·입출력 우선순위를 보통으로 되돌린다", line[0])
    except Exception:
        chk(False, "P4 측정", str(line) + (out.stderr or "")[-300:])

src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"), encoding="utf-8").read()
blk = src[src.index('printed = "--printed" in sys.argv[1:]'):]
blk = blk[:blk.index("printed_start(")]
chk("normal_priority()" in blk, "P5 main.py --printed 는 받기 통로를 잡기 전에 normal_priority() 를 부른다")

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
