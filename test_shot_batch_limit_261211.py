# -*- coding: utf-8 -*-
"""261211-55: 검색 결과 일괄 캡처의 위 한계 — 스크린샷 SOT §6·§10, 응답성 SOT §9.2 '상한 없는 캐시는 결함'.

  A  결과가 상한(SHOT_MAX_LIMIT=1000)보다 많으면 앞에서 상한까지만 찍는다(결과 1500 → 1000 번, 앞 1000 개 차례대로),
     확인 창이 그것을 미리 알린다, 한도·저장 값은 상한을 넘지 않는다
  B  [아니요] 면 한도를 올리지 않는다(종전에는 묻기 전에 올렸다)
  C  상한보다 적으면 종전대로 모두 찍고 필요한 만큼만 올린다
  D  환경설정 칸 범위·MiniStrip.set_max_items 가 같은 상수로 자른다
실제 함수 `MainWindow._on_search_screenshot_requested` 를 부르고, 쪽 열기·찍기(`_load_main`·`action_screenshot`)만 세는 것으로 바꾼다.
"""
import os
import sys
from types import SimpleNamespace

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)        # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_shot_batch_limit_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "일괄 캡처 상한", echo=False)                  # §14.7.2 의 6

fails = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else " FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
    if not cond:
        fails.append(name)


try:
    from viewer.widgets import strip as strip_mod
    LIMIT = getattr(strip_mod, "SHOT_MAX_LIMIT", 1000)
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True

    loaded, shots, asked = [], [], []
    mw._load_main = lambda item, then=None, sync=False: loaded.append((item.file_path, item.page_index))
    mw.action_screenshot = lambda *a, **k: shots.append(1)
    answer = [QMessageBox.StandardButton.Yes]

    def _q(parent, title, text, *a, **k):
        asked.append(text)
        return answer[0]
    QMessageBox.question = staticmethod(_q)

    def run(n):
        res = [SimpleNamespace(file_path="C:/x/doc%d.pdf" % (i // 50), page_index=i % 50) for i in range(n)]
        mw.search_results.get_displayed_results = lambda: res
        loaded.clear(); shots.clear(); asked.clear()
        mw._on_search_screenshot_requested()
        return res

    # ---------- B [아니요] 면 한도 그대로 ----------
    mw.shot_strip.clear()
    mw.shot_strip.set_max_items(30)
    mw._prefs["screenshot_max"] = 30
    answer[0] = QMessageBox.StandardButton.No
    run(200)
    check("B [아니요] — 찍지 않음", not shots)
    check("B [아니요] — 한도를 올리지 않음", mw.shot_strip.max_items() == 30 and mw._prefs["screenshot_max"] == 30,
          f"max={mw.shot_strip.max_items()} pref={mw._prefs['screenshot_max']}")

    # ---------- A 상한보다 많은 결과 ----------
    answer[0] = QMessageBox.StandardButton.Yes
    res = run(LIMIT + 500)
    check("A 앞에서 상한까지만 찍음", len(shots) == LIMIT, f"찍음 {len(shots)}")
    check("A 앞 결과부터 차례대로", loaded[:3] == [(r.file_path, r.page_index) for r in res[:3]]
          and loaded[-1] == (res[LIMIT - 1].file_path, res[LIMIT - 1].page_index))
    check("A 확인 창이 상한을 알림", asked and str(LIMIT) in asked[0] and str(LIMIT + 500) in asked[0], asked[:1])
    check("A 한도·저장 값 ≤ 상한", mw.shot_strip.max_items() <= LIMIT and int(mw._prefs["screenshot_max"]) <= LIMIT,
          f"max={mw.shot_strip.max_items()} pref={mw._prefs['screenshot_max']}")

    # ---------- C 상한보다 적은 결과 ----------
    mw.shot_strip.set_max_items(30)
    mw._prefs["screenshot_max"] = 30
    run(120)
    check("C 모두 찍음", len(shots) == 120)
    check("C 종전대로 올림(지금 한도 + 결과 수)", mw.shot_strip.max_items() == 150, f"max={mw.shot_strip.max_items()}")

    # ---------- D 같은 상수 ----------
    mw.shot_strip.set_max_items(LIMIT * 5)
    check("D set_max_items 가 상한으로 자름", mw.shot_strip.max_items() == LIMIT, f"max={mw.shot_strip.max_items()}")
    from viewer.widgets.settings_dialog import SettingsDialog
    dlg = SettingsDialog(dict(mw._prefs), mw)
    check("D 환경설정 칸 범위 위 끝 = 상한", dlg.spin_screenshot.maximum() == LIMIT, f"{dlg.spin_screenshot.maximum()}")
    dlg.deleteLater()
    mw.close()
except Exception as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %s" % type(e).__name__)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
