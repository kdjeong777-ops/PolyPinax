# -*- coding: utf-8 -*-
"""261201-5: 리본 줄 폭 재기는 액션이 몰려 바뀌어도 줄마다 이벤트 한 번 (디자인 SOT §2.9.3 '다시 재기', 응답성 SOT §6).

종전: 액션 `changed` 마다 `RibbonRow._sync_seps` → `_fit_spacers`(모든 단추 sizeHint + 레이아웃 activate) — 사진 ↔ PDF 모드 전환
한 번에 63~80번, 부하가 있으면 그것만 0.25~0.66초(test_photo_mode_swap_261104 E 의 큰 덩어리, 2026-12-01 실측).
실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3).
A. ★ 모드 전환 한 번(이벤트까지 처리)에 `_fit_spacers` 는 줄 수 이하(수정 전 코드: 수십 번)
B. 구분선은 곧바로 맞다 — 이벤트를 처리하기 전에도 보이는 구분선 양쪽에 보이는 단추(겹친·끝 구분선 없음)
C. 이벤트 뒤 빈 칸 정책이 맞다 — 그 자리에서 다시 재도 바뀌는 줄이 없다
D. 줄을 처음 짤 때(`set_items`)는 종전대로 그 자리에서 잰다(첫 그림부터 맞게)
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_ribbon_fit_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "리본 폭", echo=False)   # 검사 작성 SOT §14.7.2 의 6
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=15.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


# 창을 만들기 **전에** 바꿔 둔다 — 줄이 만들 때 묶는 슬롯도 이것을 쓰게
from viewer.widgets import ribbon as rbm
fits = []
_orig_fit = rbm.RibbonRow._fit_spacers


def _fit(self, *a, **k):
    fits.append(id(self))
    return _orig_fit(self, *a, **k)


rbm.RibbonRow._fit_spacers = _fit


def lone_seps(rb):
    """보이는 구분선 중 앞이나 뒤에 보이는 단추가 없는 것."""
    bad = []
    for k in rb.keys():
        r = rb.row(k)
        acts = [a for a in r.actions()]
        for i, a in enumerate(acts):
            if not a.isSeparator() or not a.isVisible():
                continue

            def vis(x):
                w = r.widgetForAction(x)
                return (not x.isSeparator()) and x.isVisible() and w is not None and not w.property("ribbonSpacer")
            before = next((x for x in reversed(acts[:i]) if vis(x) or (x.isSeparator() and x.isVisible())), None)
            after = next((x for x in acts[i + 1:] if vis(x) or (x.isSeparator() and x.isVisible())), None)
            if before is None or after is None or before.isSeparator() or after.isSeparator():
                bad.append(k)
    return bad


def policies(rb):
    out = {}
    for k in rb.keys():
        r = rb.row(k)
        ws = [r.widgetForAction(a) for a in (getattr(r, "lead", None), getattr(r, "trail", None)) if a is not None]
        out[k] = tuple(w.sizePolicy().horizontalPolicy() for w in ws if w is not None)
    return out


tmp = Path(tempfile.mkdtemp(prefix="polypdf_ribbon_fit_"))
try:
    from PIL import Image
    import fitz
    pdf = tmp / "보고서.pdf"
    d = fitz.open()
    for i in range(3):
        d.new_page().insert_text((72, 72), "page %d" % (i + 1))
    d.save(str(pdf)); d.close()
    Image.new("RGB", (400, 300), (40, 120, 200)).save(tmp / "가 사진.jpg", "JPEG")

    from viewer.app import MainWindow
    from viewer.history import HistoryItem
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    rb = mw._ribbon
    nrows = len(rb.keys())
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind()
    mw.open_folder(tmp)
    pump(lambda: sum(1 for _ in mw.bookmark_tree._iter_file_nodes()) >= 1)
    mw._load_main(HistoryItem(str(pdf), 1, "", "bookmark")); pump(timeout=0.5)

    res = {}
    for on in (True, False, True, False):
        fits.clear()
        mw._set_photo_mode(on)
        res.setdefault("lone", []).extend(lone_seps(rb))      # B — 이벤트 처리 전
        pump(timeout=0.6)
        res.setdefault("n", []).append(len(fits))
        p0 = policies(rb)
        for k in rb.keys():
            _orig_fit(rb.row(k))
        res.setdefault("drift", []).append({k: (p0[k], v) for k, v in policies(rb).items() if p0[k] != v})
    print("  실측: 전환마다 _fit_spacers %s (줄 %d)" % (res["n"], nrows))
    chk(all(n <= nrows for n in res["n"]), "A ★ 모드 전환 한 번에 폭 재기는 줄 수 이하(수정 전: 수십 번)", "%s · 줄 %d" % (res["n"], nrows))
    chk(not res["lone"], "B 구분선은 곧바로 맞다(이벤트 전에도 겹친·끝 구분선 없음)", str(res["lone"]))
    chk(not any(res["drift"]), "C 이벤트 뒤 빈 칸 정책이 맞다(다시 재도 바뀌지 않음)", str(res["drift"]))

    # D
    r = rb.row(rb.keys()[0])
    items = [a for a in r.actions() if not a.isSeparator() and not (r.widgetForAction(a) and r.widgetForAction(a).property("ribbonSpacer"))]
    fits.clear()
    r.set_items(items)
    chk(len(fits) >= 1, "D 줄을 처음 짤 때는 그 자리에서 잰다", str(len(fits)))
    mw.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)          # Qt 소멸 단계 충돌을 피한다(MainWindow 검사 관례)
