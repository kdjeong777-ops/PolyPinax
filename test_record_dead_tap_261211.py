# -*- coding: utf-8 -*-
"""261211-33(전체 SOT 점검 — 메모리, 영상·음성 SOT §2.1 ⑧·응답성 SOT §9.2): 녹화가 저절로 끝나면(ffmpeg 가 사라짐) 읽기 소리 받기도 끝난다.

종전 `PresentMixin._check_rec_alive` 는 `self._rec = None` 만 하고 녹화기의 `voice_tap` 을 놓지 않아, 그 뒤 녹화가 아닌데도
읽는 소리 덩이가 다음 녹화를 시작할 때까지 한도 없이 쌓였다(48kHz 에서 시간당 약 345MB, 녹화 아닌데 SAPI 알림도).
  A 실제 `_check_rec_alive` 를 죽은 녹화기로 부른 뒤 `voice_tap.active()` 는 거짓
  B 그 뒤 `voice_tap.add` 는 아무 데도 쌓지 않는다(옛 Tap 의 segs 도 비었다)
  C 녹화 아닌데 SAPI 알림을 띄우지 않는다(`note_sapi_once` 거짓)
수정 전 코드로 A·B·C 실패."""
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
from viewer import voice_tap, present_controller

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


class DeadRec:
    """ffmpeg 가 사라진 녹화기 — 시작 때 받기를 열어 둔 채."""
    out_path = "dead.mp4"

    def __init__(self):
        self._tap = voice_tap.begin(time.monotonic())

    def is_recording(self):
        return False


class Status:
    def showMessage(self, *a):
        pass


class Host(present_controller.PresentMixin):
    def __init__(self):
        self.status = Status()

    def _update_rec_buttons(self, *a, **k):
        pass


r = DeadRec()
tap = r._tap
voice_tap.add(time.monotonic(), b"\x01\x00" * 480, 48000)      # 녹화 중 읽은 소리
h = Host()
h._rec = r
h._check_rec_alive()
chk(h._rec is None, "전제: 죽은 녹화를 알아챘다")
chk(not voice_tap.active(), "A 녹화가 저절로 끝나면 읽기 소리 받기도 끝난다")
for _ in range(50):
    voice_tap.add(time.monotonic(), b"\x01\x00" * 4800, 48000)
chk(not tap.segs, "B 그 뒤 읽는 소리는 쌓이지 않는다", len(tap.segs))
chk(not voice_tap.note_sapi_once(), "C 녹화 아닌데 SAPI '녹화에 안 들어감' 알림을 띄우지 않는다")

print("ALL PASS" if not fails else "FAILS: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)          # 검사 작성 SOT §14.7.2-26
