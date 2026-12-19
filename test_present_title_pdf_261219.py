# -*- coding: utf-8 -*-
"""261211-185: 발표 타이틀의 PDF 는 다른 프로세스에서 열고 그린다(발표 SOT §6.11, 응답성 SOT §4 ③) · 더 새 판 style.json 은 error.log 한 줄.

  H 무거운 도면(선 15만 개, 쪽 하나 1초 넘음): 띄우기·넘기기에서 메인 최장 정지 < 0.5초, 그동안 앞 사진이 남는다, 기다리는 동안 누른 화살표는 쌓였다 쓰인다
  C 그리는 중에 닫아도 곧바로 닫히고 자식이 끝난다 · 깨진 PDF 는 안내 글, 화살표로 나간다
  F 자식을 띄울 수 없어도·자식이 도중에 죽어도 그려진다
  N 더 새 판 — error.log 한 줄(한 번), 이름·경로 없음
수정 전 코드로 실패한다(H 메인이 1초 넘게 선다, N 기록 없음)."""
import json, os, random, shutil, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QWidget
from pathlib import Path
import pymupdf
from PIL import Image

app = QApplication([])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond, timeout=30.0):
    """→ (됐나, 메인 최장 정지 초)."""
    t = last = time.perf_counter()
    gap = 0.0
    while time.perf_counter() - t < timeout:
        app.processEvents()
        time.sleep(0.004)
        n = time.perf_counter(); gap = max(gap, n - last); last = n
        if cond():
            return True, gap
    return False, gap


def rgb(c, x=0.5):
    im = c.grab().toImage()
    q = im.pixelColor(int(im.width() * x), im.height() // 2)
    return q.red(), q.green(), q.blue()


def near(a, b):
    return all(abs(x - y) < 14 for x, y in zip(a, b))


tmp = Path(tempfile.mkdtemp(prefix="polypdf_title_pdf_"))
try:
    from viewer import settings_store, title_styles as TS
    from viewer.widgets.pres_title import TitleCover
    d = tmp / "도면 모음"; d.mkdir()
    Image.new("RGB", (1600, 900), (200, 30, 30)).save(d / "a.png")
    r = random.Random(2)
    ink = ["0.2 w 0 0 0.8 RG"]
    for _ in range(150000):
        x, y = r.random() * 1600, r.random() * 900
        ink.append("%.1f %.1f m %.1f %.1f l S" % (x, y, x + r.random() * 60, y + r.random() * 60))
    doc = pymupdf.open()
    for i in range(3):
        pg = doc.new_page(width=1600, height=900); pg.insert_text((10, 10), "a")
        doc.update_stream(pg.get_contents()[0], "\n".join(ink).encode())
    doc.save(str(d / "big.pdf"), deflate=True); doc.close()
    doc = pymupdf.open()
    for c in ((0, 0.6, 0), (0.6, 0.6, 0)):
        pg = doc.new_page(width=1600, height=900); pg.draw_rect(pg.rect, color=c, fill=c)
    doc.save(str(d / "small.pdf")); doc.close()
    (d / "bad.pdf").write_bytes(b"not a pdf")
    host = QWidget(); host.resize(1920, 1080); host.show(); host.activateWindow()
    st = TS.Style(d, {"items": [{"file": n} for n in ("a.png", "big.pdf", "small.pdf", "bad.pdf")]})

    def cover(start):
        return TitleCover(host, None, st, start)

    # ── H ──
    c = cover("a.png")
    pump(lambda: c._img is not None, 10)
    red = c._img
    t0 = time.perf_counter(); c.nav(1); call = time.perf_counter() - t0
    app.processEvents()
    chk(near(rgb(c), (200, 30, 30)), "H 그리는 동안 앞 사진이 남는다", str(rgb(c)))
    ok, gap = pump(lambda: c._img is not red and c._img is not None)
    print("     띄우기: 부르기 %.3f초 · 메인 최장 정지 %.3f초" % (call, gap))
    chk(ok and c.current() == "big.pdf" and c.page() == 0 and max(call, gap) < 0.5, "H 무거운 쪽을 띄워도 메인이 서지 않는다", "%.2f %.2f" % (call, gap))
    cur = c._img
    t0 = time.perf_counter(); c.nav(1); call = time.perf_counter() - t0
    ok, gap = pump(lambda: c._img is not cur)
    print("     넘기기: 부르기 %.3f초 · 메인 최장 정지 %.3f초" % (call, gap))
    chk(ok and c.page() == 1 and max(call, gap) < 0.5, "H 쪽을 넘겨도 서지 않는다", "%.2f %.2f" % (call, gap))
    c.close_cover()
    c = cover("a.png")
    pump(lambda: c._img is not None, 10)
    for _ in range(4):                                         # → 도면(1쪽) → 2쪽 → 3쪽 → 작은 PDF
        c.nav(1)
    chk(c.current() == "big.pdf", "H 쪽 수를 모르는 동안 누른 → 가 PDF 를 건너뛰지 않는다", c.current())
    ok, _g = pump(lambda: c.current() == "small.pdf" and c._img is not None and near(rgb(c), (0, 153, 0)))
    chk(ok and c.page() == 0, "H 쌓인 → 만큼 넘어간다", str((c.current(), c.page(), rgb(c))))

    # ── C ──
    pr = c._painter._proc
    c.nav(-1); pump(lambda: False, 0.15)
    t0 = time.perf_counter(); c.close_cover(); took = time.perf_counter() - t0
    ok, _g = pump(lambda: pr.poll() is not None, 5)
    chk(ok and took < 0.3, "C 그리는 중에 닫아도 바로 닫히고 자식이 끝난다", "%.2f %s" % (took, pr.poll()))
    c = cover("bad.pdf")
    pump(lambda: bool(c._note), 15)
    chk("bad.pdf" in c._note, "C 깨진 PDF 는 안내 글", c._note)
    c.nav(-1)
    ok, _g = pump(lambda: c._img is not None and not c._note, 15)
    chk(ok and c.current() == "small.pdf" and c.page() == 1 and near(rgb(c), (153, 153, 0)), "C ← 로 나가면 앞 PDF 의 마지막 쪽", str((c.current(), c.page(), rgb(c))))

    # ── F ──
    c._painter._proc.kill()
    c.nav(-1)
    ok, _g = pump(lambda: near(rgb(c), (0, 153, 0)), 15)
    chk(ok and c.page() == 0, "F 자식이 죽어도 이어 그린다", str(rgb(c)))
    c.close_cover()
    from viewer import index_proc
    _cmd = index_proc._command
    index_proc._command = lambda a, s=None: [sys.executable, "-c", "raise SystemExit(3)"]
    c = cover("small.pdf")
    ok, _g = pump(lambda: near(rgb(c), (0, 153, 0)), 15)
    chk(ok, "F 자식을 띄울 수 없어도 그려진다", str(rgb(c)))
    c.close_cover()
    index_proc._command = _cmd

    # ── N ──
    got = []
    _le = settings_store._log_error
    settings_store._log_error = got.append
    nd = tmp / "비밀 세미나"; nd.mkdir()
    (nd / "style.json").write_text(json.dumps({"kind": TS.KIND, "version": TS.VERSION + 1, "items": [{"file": "이름.png"}]}), encoding="utf-8")
    a, b = TS.load(nd), TS.load(nd)
    TS.load(d)
    settings_store._log_error = _le
    chk(a.read_only and b.read_only and len(got) == 1 and "version %d > %d" % (TS.VERSION + 1, TS.VERSION) in got[0], "N 더 새 판은 error.log 한 줄(한 번)", str(got))
    chk(not any(w in "".join(got) for w in ("비밀", "이름", str(tmp))), "N 이름·경로를 남기지 않는다", str(got))
except BaseException as e:
    import traceback
    traceback.print_exc()
    fails.append("예외 %r" % (e,))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
    print("ALL PASS" if not fails else "FAILED %d" % len(fails))
    sys.stdout.flush()
    os._exit(1 if fails else 0)
