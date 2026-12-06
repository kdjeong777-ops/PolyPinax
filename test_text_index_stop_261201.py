"""261201-36(텍스트 창 SOT §3.0 규칙 5·응답성 SOT §4 ①): 인덱싱을 사용자가 [중단] 해도 미뤄 둔 표 인식을 마저 한다.

종전 `MainWindow._on_index_finished` 는 중단이면 일찍 돌아가 `_text_tables_deferred` 를 건너뛰었다 — 지금 쪽은
쪽을 넘기기 전까지 표 표시·표 생략 없이 남았다. 실제 `_on_index_finished` 를 부르고 이벤트 루프를 돌려 본다.
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QApplication

QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

from viewer.app import MainWindow   # noqa: E402

FAILS = []


def chk(ok, name, info=""):
    print(("PASS - " if ok else "FAIL - ") + name + ("" if ok else "  " + str(info)))
    if not ok:
        FAILS.append(name)


class _Status:
    def __init__(self):
        self.msgs = []

    def showMessage(self, text, *_a):
        self.msgs.append(text)


class _Host:
    """`_on_index_finished` 가 만지는 것만 — 메서드 본문은 MainWindow 의 실제 것."""
    _on_index_finished = MainWindow._on_index_finished

    def __init__(self, stopped):
        self.status = _Status()
        self._index_user_stopped = stopped
        self._text_tables_deferred = True
        self.reloads = 0
        self.autotag = 0

    def _reload_text_panel(self):
        self.reloads += 1

    def _start_autotag_scan(self, *a, **k):
        self.autotag += 1

    def _pres_side_after_index(self):           # 261205-32: 발표 우측 패널 다시 받기(그 검사는 test_present_side_cost_261205)
        pass


def spin(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


# A. 사용자가 중단 — 표 인식은 마저, 태그 계산은 걸지 않는다(261105-25 그대로)
h = _Host(stopped=True)
h._on_index_finished()
spin(1.2)
chk(h.reloads == 1, "A 중단해도 미뤄 둔 표 인식 다시 뽑기", h.reloads)
chk(h._text_tables_deferred is False, "A 깃발을 내린다", h._text_tables_deferred)
chk(h.autotag == 0, "A 중단이면 태그 계산은 걸지 않는다", h.autotag)
chk(any("중단" in m for m in h.status.msgs), "A 상태줄은 '중단'", h.status.msgs)

# B. 끝까지 — 종전대로 표 인식·태그 계산 둘 다
h = _Host(stopped=False)
h._on_index_finished()
spin(1.2)
chk(h.reloads == 1 and h.autotag == 1, "B 끝까지면 표 인식·태그 계산", (h.reloads, h.autotag))

print()
if FAILS:
    print("=== FAILURE (%d) ===" % len(FAILS))
    for f in FAILS:
        print(" - " + f)
    sys.exit(1)
print("ALL PASS")
sys.stdout.flush(); os._exit(0)
