# -*- coding: utf-8 -*-
"""261205-31: 발표 파일별 보기 기억 — 앱이 켜져 있는 동안 (발표 SOT §6.6).

실제 신호(창 닫기·파일 넘김)와 앱 쪽 생성 인자 길(`PresentMixin._pres_view_args`)로 본다(검사 작성 SOT §14.7.2).
V1. 파일 A 에서 분할 끔·좌우 겹침·단어장·패널 핀을 바꾸고 닫음 → 기억(viewStateLeft)
V2. A 를 다시 만들면 A 값(분할 끔 — 쪽 방향 무시·패널 핀 펼침·본문 여백 = 패널 폭) · 기억 없는 B 는 전역 기본(쪽 방향 분할)
V3. 발표 중 A → B 로 넘어가면 넘어가기 전 A 값이 남음
V4. 이름 변경(filesRelocated 쌍) 뒤 새 경로로 기억 · 복사(옛 "")는 옮기지 않음
V5. 상한 넘으면 오래된 것부터 버림 · 설정(prefs)에 기억 키 없음
수정 전 코드: 신호·인자·기억이 없어 실패.
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_presviewmem261205_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


root = Path(tempfile.mkdtemp(prefix="presviewmem261205_"))
try:
    from viewer.widgets.presentation import PresentationWindow
    from viewer.present_controller import PresentMixin
    import viewer.widgets.presentation as PW

    def port(name):
        p = root / name
        d = fitz.open()
        for _ in range(2):
            pg = d.new_page(width=595, height=842)
            pg.insert_text((60, 80), "TOP", fontsize=22)
            pg.insert_text((60, 700), "BOT", fontsize=22)
        d.save(str(p)); d.close()
        return p

    pa, pb = port("a.pdf"), port("b.pdf")

    def text_resolver(path, page0, done):
        QTimer.singleShot(10, lambda: done([{"text": "TOP", "rect": (60, 60, 160, 85)}], True))

    class _Host:
        def __init__(self):
            self._prefs = {"presentation_dual": False, "presentation_facing": False, "presentation_overlap_pct": 10,
                           "presentation_vocab": False, "presentation_side_panel": False,
                           "presentation_side_kind": "translate", "presentation_side_font": 16,
                           "presentation_side_pin": False}

    for name in ("_pres_view_args", "_pres_view_put", "_pres_view_rehome"):
        if hasattr(PresentMixin, name):
            setattr(_Host, name, getattr(PresentMixin, name))
    h = _Host()
    ok_api = all(hasattr(h, n) for n in ("_pres_view_args", "_pres_view_put", "_pres_view_rehome"))
    chk(ok_api, "V 준비 — 앱 쪽 기억 길(_pres_view_args·_put·_rehome)")

    def open_w(path):
        kw = h._pres_view_args(str(path)) if ok_api else {}
        w = PresentationWindow(str(path), 0, None, side_text_resolver=text_resolver,
                               side_vocab_resolver=lambda p, g: None, **kw)
        if hasattr(w, "viewStateLeft") and ok_api:
            w.viewStateLeft.connect(h._pres_view_put)
        w.setGeometry(0, 0, 1600, 900)        # 숨은 채 모니터 크기(실제 시작 길 — §6.5 핀 261205-28)
        w._render()
        w.show(); spin(0.4)
        w._render(); spin(0.3)
        return w

    # V1
    w = open_w(pa)
    chk(w._split_mode is True, "V1 준비 — 세로 쪽은 분할 기본", str(w._split_mode))
    w.set_split(False)
    w.set_overlap_pct(20) if hasattr(w, "set_overlap_pct") else None
    w.set_vocab(True)
    w.set_side_panel(True)
    w._side.set_pinned(True); spin(0.3)
    w.close(); spin(0.3)
    mem = getattr(h, "_pres_view_mem", {})
    st = mem.get(str(pa)) if ok_api else None
    chk(st is not None and st.get("split") is False and st.get("side_pin") is True and st.get("vocab") is True
        and st.get("overlap") == 20 and st.get("side_panel") is True,
        "V1 닫으면 그 파일 값을 기억", str(st))
    chk("fill" not in (st or {}), "V1 화면 채움은 기억하지 않음(세션 한정 — 종전 사용자 지정)", str(st))

    # V2 — 기억 없는 B 는 전역 기본(prefs 는 바꾸지 않음)
    w = open_w(pb)
    chk(w._split_mode is True and not w._side_on and not w._vocab_on,
        "V2 기억 없는 파일은 전역 기본·쪽 방향 분할", str((w._split_mode, w._side_on, w._vocab_on)))
    w.close(); spin(0.3)
    w = open_w(pa)
    sp = w._side
    chk(w._split_mode is False and w._vocab_on and w._side_on and sp.pinned() and not sp.isHidden(),
        "V2 A 를 다시 열면 A 값(분할 끔·단어장·패널 핀 펼침)",
        str((w._split_mode, w._vocab_on, w._side_on, sp.pinned(), sp.isHidden())))
    chk(w.layout().contentsMargins().right() == sp.width() == w._side_reserve(),
        "V2 되살린 핀 — 본문 여백 = 패널 폭", str((w.layout().contentsMargins().right(), sp.width())))
    chk(h._prefs["presentation_side_pin"] is False and h._prefs["presentation_vocab"] is False,
        "V2 기억으로 연 값이 전역 기본을 바꾸지 않음", str(h._prefs))

    # V3 — 발표 중 A → B, 넘어가기 전 A 값
    w.set_split(True); spin(0.1)
    w._switch_file(str(pb), False); spin(0.3)
    st = getattr(h, "_pres_view_mem", {}).get(str(pa))
    chk(st is not None and st.get("split") is True, "V3 다른 파일로 넘어가기 전 A 값(분할 켬)이 남음", str(st))
    w.close(); spin(0.3)
    chk(str(pb) in getattr(h, "_pres_view_mem", {}), "V3 닫을 때는 지금 파일(B) 값")

    # V4 — 이름 변경
    pa2 = str(root / "a2.pdf")
    if ok_api:
        h._pres_view_rehome([[str(pa), pa2], ["", str(root / "copy.pdf")]])
    mem = getattr(h, "_pres_view_mem", {})
    chk(pa2 in mem and str(pa) not in mem and str(root / "copy.pdf") not in mem,
        "V4 이름 변경 뒤 새 경로로 기억·복사는 그대로", str(list(mem)))

    # V5 — 상한
    mx = getattr(PW, "PRES_VIEW_MEM_MAX", 0)
    chk(mx > 0, "V5 준비 — 상한 상수", str(mx))
    if ok_api and mx > 0:
        for i in range(mx + 5):
            h._pres_view_put(str(root / ("f%d.pdf" % i)), {"split": False})
        mem = h._pres_view_mem
        chk(len(mem) == mx and str(root / "f0.pdf") not in mem and str(root / ("f%d.pdf" % (mx + 4))) in mem,
            "V5 상한 — 오래된 것부터 버림", str(len(mem)))
    chk(not any("view_mem" in k for k in h._prefs), "V5 설정(prefs)에 기억 키 없음", str(list(h._prefs)))
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("FAIL %d" % len(fails) if fails else "ALL PASS")
sys.stdout.flush(); os._exit(1 if fails else 0)
