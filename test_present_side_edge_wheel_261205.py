# -*- coding: utf-8 -*-
"""261205-34: 발표 우측 패널 글 칸 끝의 휠 — 텍스트 창과 같은 '멈췄다 한 번 더' (입력 SOT §2.13 B, 발표 SOT §6.5 '키 ↑↓').

실제 휠 이벤트(OS 시각을 준 것)를 글 칸 뷰포트에 보낸다(검사 작성 SOT §14.7.2). 손의 쉼은 이벤트 시각을 띄워 흉내 낸다.
내용 셋(번역·텍스트·단어장) 모두:
E1. 끝에 닿게 한 굴림 흐름은 그 흐름이 계속돼도 쪽을 넘기지 않는다
E2. 쉰 뒤 새로 굴리면 다음 쪽 — 글 칸 맨 위·패널 현재 줄은 첫 줄
E3. 넘긴 흐름의 남은 휠은 새 쪽을 스크롤하지 않는다(맨 위 그대로)
E4. 다시 굴리면 스크롤된다 · 맨 위에서 쉰 뒤 위로 → 앞 쪽, 글 칸 맨 끝·패널 현재 줄은 끝 줄
E5. 파일 첫 쪽 맨 위에서 쉰 뒤 위로는 머문다
수정 전 코드: 끝에 닿은 다음 칸에 넘기고(FitPageWheel) 남은 휠이 새 쪽을 스크롤해 실패.
261205-74: 번역기는 가짜(검사 작성 SOT §14.7.2 함정 표 '개발 폴더 실제 모델') — 개발 폴더에 실제 번역 모델(public/mt)이
있으면 번역 글이 늦게 들어와 결과가 갈렸다. 가짜는 줄마다 조금 늦게 더 긴 글을 주어, 앞 쪽으로 넘긴 뒤 번역이 채워져
길어져도 글 칸이 끝에 붙어 있는지(E4) 늘 본다 — 같은 쪽을 다시 채울 때 자리 잡기를 놓던 결함(수정 전 코드로 E4 실패).
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, QPointF, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QWheelEvent

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_presedgewheel261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


class _Wheel(QWheelEvent):
    ts = 0

    def timestamp(self):
        return self.ts


clock = {"t": 1000000}


def wheel(view, dy, gap_ms=30):
    """손이 gap_ms 뒤에 굴린 한 칸(OS 시각) — 뷰포트에 실제 휠 이벤트로."""
    clock["t"] += gap_ms
    vp = view.viewport()
    at = QPoint(20, 20)
    ev = _Wheel(QPointF(at), QPointF(vp.mapToGlobal(at)), QPoint(0, 0), QPoint(0, dy),
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    ev.ts = clock["t"] & 0xFFFFFFFF
    QApplication.sendEvent(vp, ev)
    app.processEvents()


root = Path(tempfile.mkdtemp(prefix="presedgewheel261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow
    # 261205-74: 번역기를 가짜로 — 모델 유무와 상관없이 같은 결과(줄마다 조금 늦게, 원문보다 긴 고정 글)
    from viewer.study import offline_mt

    class FakeMt:
        remember = False
        memory = None

        def loaded(self):
            return {"en-ko", "ko-en"}

        def unload(self):
            pass

        def translate_text(self, text, pair, terms=None):
            time.sleep(0.02)
            return "번역 " + text + " 번역 글로 조금 더 길다"

    offline_mt.Engine = FakeMt
    offline_mt.engine_importable = lambda: True
    offline_mt.model_ready = lambda pair=None, d=None: True
    from viewer.widgets.main_view import _PdfGraphicsView as _V
    IDLE = int(_V.EDGE_IDLE_MS) + 150

    pb = root / "port.pdf"
    d = fitz.open()
    for p in range(3):
        pg = d.new_page(width=595, height=842)
        for k in range(30):
            pg.insert_text((60, 40 + k * 25), "P%dL%02d" % (p, k), fontsize=11)
    d.save(str(pb)); d.close()

    def rows_of(page0):
        return [{"text": "P%dL%02d line of text" % (page0, k), "rect": (60, 30 + k * 25, 200, 42 + k * 25)} for k in range(30)]

    def text_resolver(path, page0, done):
        rows = rows_of(int(page0))
        QTimer.singleShot(10, lambda: done(rows, False))

    def vocab_resolver(path, page0):
        return [{"lemma": "w%d" % k, "text": "w%d — 뜻 P%d" % (k, int(page0)), "rect": (60, 30 + k * 25, 90, 42 + k * 25)}
                for k in range(30)]

    for kind in ("text", "vocab", "translate"):
        w = PresentationWindow(str(pb), 0, None, side_text_resolver=text_resolver, side_vocab_resolver=vocab_resolver,
                               side_panel=True, side_kind=kind, side_pin=True, side_font=30)
        w.resize(1280, 720); w.show(); spin(0.3)
        w._render(); spin(0.4)
        sp = w._side
        view = {"text": sp.text_view, "vocab": sp.vocab_view, "translate": sp.tr_pane.view}[kind]
        sb = view.verticalScrollBar()
        chk(sp.isVisible() and sp.kind() == kind and sb.maximum() > 0, "[%s] 준비 — 글 칸에 스크롤이 있음" % kind,
            str((sp.isVisible(), sp.kind(), sb.maximum())))

        if kind == "translate":               # 261205-74: 첫 쪽 번역이 다 채워진 뒤 시작(굴리는 동안 길어지지 않게)
            from viewer.widgets.translate_pane import PENDING
            t_end = time.time() + 6.0
            while time.time() < t_end and any(o == PENDING for o in sp.tr_pane._out):
                spin(0.1)
            spin(0.3)
            sb = view.verticalScrollBar()

        # E1 — 한 흐름으로 끝까지 굴리고 더 굴려도 머묾
        clock["t"] += IDLE
        for _ in range(300):
            wheel(view, -120)
            if sb.value() >= sb.maximum():
                break
        for _ in range(6):
            wheel(view, -120)
        spin(0.3)
        chk(w._page == 0 and sp.page() == 0 and sb.value() >= sb.maximum(),
            "[%s] E1 끝에 닿게 한 흐름은 계속 굴려도 쪽을 넘기지 않음" % kind, str((w._page, sp.page(), sb.value(), sb.maximum())))

        # E2 — 쉰 뒤 새로 한 칸 → 다음 쪽, 맨 위·첫 줄
        clock["t"] += IDLE
        wheel(view, -120)
        spin(0.4)
        sb = view.verticalScrollBar()
        chk(w._page == 1 and sp.page() == 1 and sb.value() == 0 and sp.current() == 0,
            "[%s] E2 쉰 뒤 새로 굴리면 다음 쪽·글 칸 맨 위·첫 줄" % kind, str((w._page, sp.page(), sb.value(), sp.current())))

        # E3 — 넘긴 흐름의 남은 휠은 버림
        for _ in range(4):
            wheel(view, -120)
        spin(0.2)
        chk(w._page == 1 and sb.value() == 0, "[%s] E3 넘긴 흐름의 남은 휠은 새 쪽을 스크롤하지 않음" % kind, str((w._page, sb.value())))

        # E4 — 다시 굴리면 스크롤, 맨 위에서 쉰 뒤 위로 → 앞 쪽 맨 끝·끝 줄
        clock["t"] += IDLE
        wheel(view, -120)
        spin(0.1)
        chk(sb.value() > 0 and w._page == 1, "[%s] E4 쉰 뒤 다시 굴리면 새 쪽 안을 스크롤" % kind, str((sb.value(), w._page)))
        clock["t"] += IDLE
        for _ in range(300):
            wheel(view, 120)
            if sb.value() <= 0:
                break
        wheel(view, 120)
        spin(0.2)
        chk(w._page == 1, "[%s] E4 맨 위에 닿게 한 흐름은 앞 쪽으로 넘기지 않음" % kind, str(w._page))
        clock["t"] += IDLE
        wheel(view, 120)
        spin(0.5)
        if kind == "translate":               # 261205-74: 번역이 다 채워져 길어진 뒤에도 끝에 붙어 있는가
            from viewer.widgets.translate_pane import PENDING
            t_end = time.time() + 6.0
            while time.time() < t_end and (sp.page() != 0 or any(o == PENDING for o in sp.tr_pane._out)):
                spin(0.1)
            spin(0.3)
        sb = view.verticalScrollBar()
        n = 30
        chk(w._page == 0 and sp.page() == 0 and sb.value() >= sb.maximum() > 0 and sp.current() == n - 1,
            "[%s] E4 쉰 뒤 위로 → 앞 쪽·글 칸 맨 끝·끝 줄" % kind,
            str((w._page, sp.page(), sb.value(), sb.maximum(), sp.current())))

        # E5 — 파일 첫 쪽 맨 위에서는 머묾
        clock["t"] += IDLE
        for _ in range(300):
            wheel(view, 120)
            if sb.value() <= 0:
                break
        clock["t"] += IDLE
        wheel(view, 120)
        spin(0.3)
        chk(w._page == 0 and sp.page() == 0, "[%s] E5 파일 첫 쪽 맨 위에서는 머묾" % kind, str((w._page, sp.page())))
        w.close(); spin(0.2)
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7
