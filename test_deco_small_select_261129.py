# -*- coding: utf-8 -*-
"""작은 꾸밈 선택 표식 — 손잡이를 개체 밖으로 (편집 꾸밈 SOT §4.6.13, 261129-9).

A 쪽 보기에서 4 mm 체크를 실제 마우스로 고르면, 그린 화면의 개체 안쪽에 손잡이 파랑이 없고 밖 꼭짓점에 ㄱ·ㄴ 꺾쇠가 있다
B 작은 개체 몸통을 누르고 끌면 이동(크기 그대로) — 종전에는 안쪽이 모두 크기 손잡이 영역이라 크기가 바뀌었다
C 바깥 모서리(꺾쇠 자리)를 끌면 크기가 바뀐다 — 누르는 영역 16×16 이 바깥쪽에
D 큰 개체는 종전 8손잡이(꼭짓점 위 ±8)
E 가늘고 긴 글상자(높이 14px)는 위아래 변 손잡이만 남고 좌우는 없다
F 배율 1.5(노트북 화면)에서 A·B 를 자식으로 다시
수정 전 코드에는 `_sel_grips` 가 없고 작은 개체 안쪽에 손잡이가 그려져 실패한다.
"""
import os, sys, tempfile, shutil, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CHILD = "--child" in sys.argv
from pathlib import Path
from PyQt6.QtWidgets import QApplication

fails = []
TAG = "[x1.5] " if CHILD else ""


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", TAG + msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


app = QApplication.instance() or QApplication(sys.argv[:1])
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint, QPointF
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
QCoreApplication.setApplicationName("polypdf_check_%d" % os.getpid())
from PyQt6.QtTest import QTest
from PyQt6.QtGui import QColor
import fitz
import modal_guard
modal_guard.install(label=lambda: "작은 개체 선택", echo=False)

root = Path(tempfile.mkdtemp(prefix="polypdf_check_"))
pdf = root / "a.pdf"
d = fitz.open(); d.new_page(width=595, height=842); d.save(str(pdf)); d.close()


def blue(c):
    return abs(c.red() - 0x15) < 40 and abs(c.green() - 0x65) < 40 and abs(c.blue() - 0xc0) < 40


try:
    from viewer.page_meta import PageMetaStore
    from viewer.widgets.main_view import MainView
    st = PageMetaStore(root)
    mv = MainView()
    mv._img_resolver = lambda f, p: st.get_images(f, p)
    mv._img_setter = lambda f, p, imgs: st.set_images(f, p, imgs)
    mv.resize(1000, 1100); mv.show()
    mv.load_document(pdf, 0); app.processEvents()
    mv.set_draw_mode(True); app.processEvents()
    pr = mv._page_view_rect()
    pw, ph = mv.page_size_pt()
    vp = mv.view.viewport()
    ov = mv._draw_overlay

    def to_vp(x, y):
        """페이지 사각형(pr) 좌표 = 뷰포트 좌표(test_deco_check_261128 과 같다)."""
        return QPoint(int(round(x)), int(round(y)))

    mv.pick_check(kind="v")                                         # 4 mm(기본)
    cx_pt, cy_pt = 300, 400
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     to_vp(pr.left() + pr.width() * cx_pt / pw, pr.top() + pr.height() * cy_pt / ph))
    app.processEvents()
    QTest.keyClick(mv.view, Qt.Key.Key_Escape); app.processEvents()
    chk(len(mv._img_objects) == 1 and mv._draw_kind != "check", "준비 — 4 mm 체크 하나, 체크 도구 끔")
    obj = mv._img_objects[0]
    cx, cy, hw, hh, rot = mv._img_geom(obj, pr)
    chk(2 * hw < 40, "준비 — 쪽 보기에서 작은 개체(짧은 변 < 40px)", f"{2 * hw:.1f}px")

    # ── A 그린 화면 ──
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, to_vp(cx, cy))
    app.processEvents()
    chk(mv._img_selected == 0, "A0 실제 마우스로 체크를 고른다")
    pix = ov.grab(); img = pix.toImage(); dpr = pix.devicePixelRatio()

    def at(x, y):
        return img.pixelColor(int(x * dpr), int(y * dpr))

    inside = sum(1 for yy in range(int(cy - hh) + 1, int(cy + hh))
                 for xx in range(int(cx - hw) + 1, int(cx + hw)) if blue(at(xx, yy)))
    chk(inside == 0, "A1 개체 안쪽에 손잡이·테두리 파랑이 없다", f"파란 점 {inside}")
    o = 3
    corners = [(cx - hw - o, cy - hh - o), (cx + hw + o, cy - hh - o), (cx - hw - o, cy + hh + o), (cx + hw + o, cy + hh + o)]
    near = [any(blue(at(x + dx, y + dy)) for dx in (-1, 0, 1) for dy in (-1, 0, 1)) for x, y in corners]
    chk(all(near), "A2 밖 꼭짓점 넷에 꺾쇠 파랑", str(near))
    arm = [any(blue(at(cx - hw - o + 5, cy - hh - o + dy)) for dy in (-1, 0, 1)),
           any(blue(at(cx - hw - o + dx, cy - hh - o + 5)) for dx in (-1, 0, 1))]
    chk(all(arm), "A3 꺾쇠 팔(ㄱ·ㄴ) — 꼭짓점에서 두 방향으로", str(arm))

    # ── B 몸통 끌기 = 이동 ──
    r0 = list(obj["rect"])
    chk(mv._img_hit(QPoint(int(cx), int(cy)), pr) == (0, "move"), "B1 작은 개체 가운데는 '이동'",
        str(mv._img_hit(QPoint(int(cx), int(cy)), pr)))
    p0 = to_vp(cx, cy); p1 = to_vp(cx + 40, cy + 25)
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p0)
    for k in range(1, 6):
        QTest.mouseMove(vp, QPoint(p0.x() + (p1.x() - p0.x()) * k // 5, p0.y() + (p1.y() - p0.y()) * k // 5))
        app.processEvents()
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1); app.processEvents()
    r1 = list(mv._img_objects[0]["rect"])
    chk(abs(r1[2] - r0[2]) < 1e-6 and abs(r1[3] - r0[3]) < 1e-6 and abs((r1[0] - r0[0]) * pr.width() - 40) < 3,
        "B2 끌면 이동, 크기 그대로", f"{r0} → {r1}")

    if not CHILD:
        # ── C 바깥 모서리 끌기 = 크기 ──
        cx, cy, hw, hh, rot = mv._img_geom(mv._img_objects[0], pr)
        chk(mv._img_hit(QPoint(int(cx + hw + 7), int(cy + hh + 7)), pr) == (0, "br"), "C1 바깥 7px 은 모서리 손잡이")
        q0 = to_vp(cx + hw + 6, cy + hh + 6); q1 = to_vp(cx + hw + 36, cy + hh + 36)
        w0 = mv._img_objects[0]["rect"][2]
        QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, q0)
        for k in range(1, 6):
            QTest.mouseMove(vp, QPoint(q0.x() + (q1.x() - q0.x()) * k // 5, q0.y() + (q1.y() - q0.y()) * k // 5))
            app.processEvents()
        QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, q1); app.processEvents()
        chk(mv._img_objects[0]["rect"][2] > w0 * 1.5, "C2 바깥 모서리를 끌면 커진다",
            f"{w0 * pr.width():.1f} → {mv._img_objects[0]['rect'][2] * pr.width():.1f}px")

        # ── D 큰 개체 = 종전 8손잡이 ──
        mv._img_objects[0]["rect"] = [0.2, 0.2, 0.3, 0.2]; mv._img_selected = 0; ov.update(); app.processEvents()
        cx, cy, hw, hh, rot = mv._img_geom(mv._img_objects[0], pr)
        g = mv._sel_grips((cx, cy, hw, hh, rot))
        chk(not g["compact"] and len(g["grips"]) == 8, "D1 큰 개체는 보통 표식 8손잡이")
        chk(mv._img_hit(QPoint(int(cx - hw + 6), int(cy - hh + 6)), pr) == (0, "tl")
            and mv._img_hit(QPoint(int(cx), int(cy - hh + 5)), pr) == (0, "t"), "D2 큰 개체 손잡이는 꼭짓점·변 위 ±8")
        pix = ov.grab(); img = pix.toImage(); dpr = pix.devicePixelRatio()
        c = img.pixelColor(int((cx - hw + 2) * dpr), int((cy - hh + 2) * dpr))
        chk(c.lightness() > 240, "D3 큰 개체는 꼭짓점 위 흰 사각형(종전 그대로)", c.name())

        # ── E 가는 글상자 ──
        g = mv._sel_grips((500.0, 500.0, 100.0, 7.0, 0.0))
        chk(g["compact"] and "t" in g["grips"] and "b" in g["grips"] and "l" not in g["grips"] and "r" not in g["grips"],
            "E1 가는 글상자는 위아래 변 손잡이만", str(sorted(g["grips"])))
        chk(mv._sel_grip_at((500.0, 500.0, 100.0, 7.0, 0.0), QPointF(500, 500 - 7 - 6)) == "t"
            and mv._sel_grip_at((500.0, 500.0, 100.0, 7.0, 0.0), QPointF(500, 500)) is None,
            "E2 위 변 손잡이는 밖에서 잡히고 가운데는 몸통")
        chk(mv._sel_grip_at((500.0, 500.0, 6.0, 6.0, 90.0), QPointF(500 + 6 + 6, 500 + 6 + 6)) in ("tr", "br", "bl", "tl"),
            "E3 돌린 작은 개체도 바깥 모서리가 잡힌다")
    mv.close()
finally:
    shutil.rmtree(root, ignore_errors=True)

if not CHILD:
    # ── F 배율 1.5 ──
    env = dict(os.environ, QT_SCALE_FACTOR="1.5", PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "--child"], env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    print(r.stdout.strip())
    chk(r.returncode == 0, "F1 배율 1.5 에서 A·B 통과", r.stderr[-800:])

print("ALL PASS" if not fails else f"{len(fails)} FAIL")
sys.stdout.flush()
os._exit(1 if fails else 0)
