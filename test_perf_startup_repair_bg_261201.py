# -*- coding: utf-8 -*-
"""261201-18: 이사 판 시작 뒷손질(`main._repair_progids` — HKCU 키·사진 아이콘·옛 바로가기)은 창이 뜬 뒤 배경 스레드 (응답성 SOT §4.2).

종전에는 스플래시 중 메인에서 `win32com` 첫 import·`WScript.Shell`·`.lnk` 마다 COM — 실측 약 0.2초 시작을 늦췄다.
A. `main()` 은 `_repair_progids()` 를 곧바로 부르지 않고, 창을 띄운 뒤(`win.show()` 뒤) `_start_repair_bg` 를 타이머로 건다
B. `_start_repair_bg` 는 배경 스레드에서 돌고, 그 스레드에서 COM 을 쓸 수 있다(`WScript.Shell` 만들기 — CoInitialize 없으면 실패)
"""
import ast, os, sys, threading
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


try:
    import main
    src = open(main.__file__, encoding="utf-8").read()
    fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "main")
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    direct = [c for c in calls if isinstance(c.func, ast.Name) and c.func.id == "_repair_progids"]
    chk(not direct, "A main() 이 _repair_progids() 를 메인에서 곧바로 부르지 않는다", "%d곳" % len(direct))
    show_line = min((c.lineno for c in calls if isinstance(c.func, ast.Attribute) and c.func.attr == "show"
                     and isinstance(c.func.value, ast.Name) and c.func.value.id == "win"), default=None)
    sched = [c for c in calls if isinstance(c.func, ast.Attribute) and c.func.attr == "singleShot"
             and any(isinstance(a, ast.Name) and a.id == "_start_repair_bg" for a in c.args)]
    chk(bool(sched) and show_line is not None and all(c.lineno > show_line for c in sched),
        "A 창을 띄운 뒤 타이머로 _start_repair_bg", "show %s sched %s" % (show_line, [c.lineno for c in sched]))

    seen = {}

    def fake_repair():
        seen["thread"] = threading.current_thread()
        try:
            import win32com.client
            win32com.client.Dispatch("WScript.Shell")
            seen["com"] = True
        except Exception as e:                       # noqa: BLE001
            seen["com"] = repr(e)
    main._repair_progids = fake_repair
    t = main._start_repair_bg()
    t.join(20)
    chk(seen.get("thread") is not None and seen["thread"] is not threading.main_thread(), "B 배경 스레드에서 돈다", str(seen))
    chk(seen.get("com") is True, "B 그 스레드에서 COM(WScript.Shell)을 쓸 수 있다", str(seen.get("com")))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print()
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
