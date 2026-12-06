# -*- coding: utf-8 -*-
"""261205-85: 발표 '본문 읽기' 상하 2분할 — 경계에 잘린 줄은 위 반쪽 몫이 아니다 (발표 SOT §6.8 '따라 이동').

사용자 지시 "읽기시 위아래 크롭된 상태에서 상부를 읽을 때 마지막 줄이 문자에서 일부만 보이는데, 그 줄도 상부 화면으로
읽고 있어. 문자가 중간에 나뉘는 경우 그 윗 줄까지만 읽고, 다음 장으로 넘어가도록 해."
결정(사용자): '위에서 시작, 잘린 줄에서 넘김'.

실제 길로 — F5 길로 발표 창을 열고, 띠의 읽기 단추를 마우스로. 위 반쪽 경계(쪽 pt)는 같은 창 크기에서 먼저 잰다.
C1. 첫 줄이 경계에 잘린 문장 — 그 문장을 읽을 때 이미 아래 반쪽
C2. 첫 줄은 위 반쪽에 온전, 둘째 줄이 잘린 문장 — 읽기 시작은 위 반쪽, 그 문장을 다 읽기 전에 아래 반쪽으로
C3. 아래 반쪽에서 ▶ — 경계에 잘린 줄로 시작하는 문장부터(위 반쪽에 온전히 든 줄은 건너뜀)
수정 전 코드: C1·C2 는 줄 가운데가 위 반쪽 안이라 위 반쪽에 머묾.

261205-87(점검 261205-86 D1 '판정 고치기', C6):
C4. 겹침 0% — 경계 줄이 두 반쪽 모두에서 잘려도 아래 반쪽에서 ▶ 면 그 줄의 문장부터(건너뛰지 않음)
C6. 읽기 ▾ 메뉴를 여러 번 열어도 성우 고르기 묶음(QActionGroup)은 하나
수정 전 코드: C4 는 다음 문장부터, C6 은 연 횟수만큼 묶음이 쌓임.
"""
import os, sys, tempfile, shutil, time, re

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication, QToolButton
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_present_read_cut_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


SAY_S = 0.4


class TimedTts:
    def __init__(self):
        self.said = []
        self._until = 0.0

    def available(self):
        return True

    def speak_reading(self, text):
        self.said.append((time.time(), text))
        self._until = time.time() + max(SAY_S, len(text) / 10.0)   # 실제처럼 글 길이만큼(초당 10자) — 예상 시간 안에 끝나지 않게
        return True

    def speak(self, text, lang="eng", queue=False):
        return self.speak_reading(text)

    def is_speaking(self):
        return time.time() < self._until

    def saw_speaking(self):
        return True

    def stop(self):
        self._until = 0.0

    def voice_names(self):
        return ["Voice A", "Voice B"]

    def __getattr__(self, name):
        return lambda *a, **k: None


def wait_until(cond, budget=6.0):
    t0 = time.time()
    while time.time() - t0 < budget:
        QTest.qWait(30)
        if cond():
            return True
    return False


SENT = re.compile(r"Page (\d+) sentence (\d+)")


def ps(text):
    m = SENT.search(text or "")
    return (int(m.group(1)) - 1, int(m.group(2))) if m else (None, None)


class _Stop(Exception):
    pass


root = tempfile.mkdtemp(prefix="polypdf_presreadcut_")
try:
    from viewer.app import MainWindow
    import test_fixtures as _fx
    _fx.tts_sapi_only()
    from viewer.history import HistoryItem
    mw = MainWindow(); mw.resize(1600, 900); mw.show(); app.processEvents()
    sapi = TimedTts()
    mw._study_get_tts = lambda: sapi
    mw._maybe_offer_ocr = lambda *a, **k: False

    def open_pres(path):
        mw._load_main(HistoryItem(path, 0, "", "bookmark")); QTest.qWait(800)
        _fx.wait_main_open()
        mw._open_presentation(); QTest.qWait(500)
        w_ = mw._present
        w_.resize(1280, 720); QTest.qWait(200)
        w_.set_split(True); w_._go(0); QTest.qWait(300)
        return w_

    # ---- 위 반쪽 경계(쪽 pt) 재기 — 같은 창 크기·같은 쪽 크기 ----
    probe = os.path.join(root, "probe.pdf")
    d = fitz.open(); d.new_page(width=595, height=842).insert_text((72, 100), "probe", fontsize=14); d.save(probe); d.close()
    w = open_pres(probe)
    xf = w._page_xf.get(0)
    if not (w._page_is_split() and w._split_half == 0 and xf is not None):
        chk(False, "준비 — 2분할 위 반쪽", (w._page_is_split(), w._split_half, xf is not None))
        raise _Stop()
    inv, ok_inv = xf[0].inverted()
    y_b = inv.mapRect(xf[1]).bottom()                     # 위 반쪽에 보이는 마지막 pt(쪽 좌표)
    print("위 반쪽 경계 y =", round(y_b, 1))
    chk(300 < y_b < 800, "준비 — 위 반쪽 경계가 쪽 안", y_b)
    ov0 = w._overlap_frac
    w.set_overlap_pct(0); QTest.qWait(200)                # C4 — 겹침 0% 의 경계(= 가운데)
    xf0 = w._page_xf.get(0)
    inv0, _ok0 = xf0[0].inverted()
    y_b0 = inv0.mapRect(xf0[1]).bottom()
    print("겹침 0% 경계 y =", round(y_b0, 1))
    chk(300 < y_b0 < y_b, "준비 — 겹침 0% 경계가 기본 겹침 경계보다 위", (y_b0, y_b))
    w.set_overlap_pct(int(round(ov0 * 100))); QTest.qWait(100)
    w.close(); QTest.qWait(300)

    # ---- 검사 PDF — 경계에 걸치는 줄(기준선 y_b+4, 글자 위쪽은 경계 위 · 아래쪽은 경계 밑) ----
    src = os.path.join(root, "doc.pdf")
    d = fitz.open()
    pg = d.new_page(width=595, height=842)                # 1쪽 — 문장 2 가 한 줄로 경계에 잘림
    pg.insert_text((72, 110), "Page 1 sentence 1 is here.", fontsize=14)
    pg.insert_text((72, y_b + 4), "Page 1 sentence 2 is cut.", fontsize=14)
    pg.insert_text((72, y_b + 60), "Page 1 sentence 3 is below.", fontsize=14)
    pg = d.new_page(width=595, height=842)                # 2쪽 — 문장 2 의 둘째 줄이 잘림
    pg.insert_text((72, 110), "Page 2 sentence 1 is here.", fontsize=14)
    pg.insert_text((72, y_b - 40), "Page 2 sentence 2 starts on this long line and goes", fontsize=14)
    pg.insert_text((72, y_b + 4), "on to the end.", fontsize=14)
    pg.insert_text((72, y_b + 60), "Page 2 sentence 3 is below.", fontsize=14)
    pg = d.new_page(width=595, height=842)                # 3쪽 — 겹침 0% 경계(가운데)에 걸친 줄(C4)
    pg.insert_text((72, 110), "Page 3 sentence 1 is here.", fontsize=14)
    pg.insert_text((72, y_b0 + 4), "Page 3 sentence 2 straddles.", fontsize=14)
    pg.insert_text((72, y_b0 + 80), "Page 3 sentence 3 is below.", fontsize=14)
    d.save(src); d.close()

    w = open_pres(src)
    ra = mw.read_aloud
    btn = w.findChild(QToolButton, "pres_read")
    if btn is None:
        chk(False, "준비 — 띠 읽기 단추")
        raise _Stop()

    def press():
        w._show_topbar(); QTest.qWait(100)
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton, pos=QPoint(10, btn.height() // 2))
        QTest.qWait(80)

    def said_last():
        return ps(sapi.said[-1][1]) if sapi.said else (None, None)

    # ---- C1: 첫 줄이 잘린 문장은 읽기 전에 아래 반쪽으로 ----
    w._go(0); w._split_half = 0; w._render(); QTest.qWait(200)
    chk(w._page_is_split() and w._split_half == 0, "C1 준비 — 1쪽 위 반쪽")
    sapi.said.clear()
    press()
    ok = wait_until(lambda: said_last() == (0, 2), 12.0)
    QTest.qWait(60)
    chk(ok, "C1 준비 — 문장 2 읽음", [s for _t, s in sapi.said][:3])
    chk(ok and w._page == 0 and w._split_half == 1, "C1 첫 줄이 경계에 잘린 문장은 아래 반쪽에서 읽음",
        "half=%s" % w._split_half)
    ra.stop(); QTest.qWait(200)

    # ---- C2: 위에서 시작, 잘린 줄에 닿을 때 아래 반쪽으로 ----
    w._go(1); QTest.qWait(150)
    w._split_half = 0; w._render(); QTest.qWait(200)
    chk(w._page == 1 and w._split_half == 0, "C2 준비 — 2쪽 위 반쪽")
    sapi.said.clear()
    press()
    ok = wait_until(lambda: said_last() == (1, 2), 12.0)
    half_at_say = w._split_half
    chk(ok and half_at_say == 0, "C2 첫 줄이 온전한 문장은 위 반쪽에서 시작", (ok, half_at_say))
    ok2 = wait_until(lambda: w._split_half == 1 or said_last() != (1, 2), 12.0)
    chk(ok2 and w._split_half == 1 and said_last() == (1, 2),
        "C2 그 문장을 읽는 중(다음 문장 전)에 아래 반쪽으로", (w._split_half, said_last()))
    ra.stop(); QTest.qWait(200)

    # ---- C3: 아래 반쪽에서 ▶ — 경계에 잘린 줄의 문장부터(위 반쪽 몫인 문장 1 은 건너뜀) ----
    w._go(0); QTest.qWait(150)
    w._split_half = 1; w._render(); QTest.qWait(200)
    sapi.said.clear()
    press()
    ok = wait_until(lambda: sapi.said, 6.0)
    chk(ok and ps(sapi.said[0][1]) == (0, 2) and w._split_half == 1,
        "C3 아래 반쪽에서 ▶ — 잘린 줄의 문장부터·반쪽 그대로", ([s for _t, s in sapi.said][:2], w._split_half))
    ra.stop(); QTest.qWait(200)

    # ---- C4: 겹침 0% — 아래 반쪽에서 ▶ 면 두 반쪽 모두에서 잘린 경계 줄의 문장부터 ----
    ov_keep = int(round(w._overlap_frac * 100))
    w.set_overlap_pct(0)
    w._go(2); QTest.qWait(150)
    w._split_half = 1; w._render(); QTest.qWait(200)
    sapi.said.clear()
    press()
    ok = wait_until(lambda: sapi.said, 6.0)
    chk(ok and ps(sapi.said[0][1]) == (2, 2) and w._split_half == 1,
        "C4 겹침 0% 아래 반쪽 ▶ — 경계에 걸친 줄의 문장부터(건너뛰지 않음)", ([s for _t, s in sapi.said][:2], w._split_half))
    ra.stop(); QTest.qWait(200)
    w.set_overlap_pct(ov_keep)

    # ---- C6: 읽기 ▾ 메뉴를 여러 번 열어도 성우 묶음은 하나 ----
    from PyQt6.QtWidgets import QMenu
    from PyQt6.QtGui import QActionGroup
    m = btn.menu()
    for _k in range(3):
        m.aboutToShow.emit(); app.processEvents()
    vm = m.findChild(QMenu, "menuReadVoices")
    if vm is None:
        chk(False, "C6 준비 — 성우 메뉴")
    else:
        QTest.qWait(50)
        n_g = len([g for g in vm.findChildren(QActionGroup)])
        chk(n_g == 1, "C6 메뉴를 세 번 열어도 성우 묶음은 하나", n_g)
except _Stop:
    pass
finally:
    try:
        guard.uninstall()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7 — Qt 소멸 단계 충돌을 피한다
