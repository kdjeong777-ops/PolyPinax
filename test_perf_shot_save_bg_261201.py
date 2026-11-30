# -*- coding: utf-8 -*-
"""261201-18: 스크린샷 '사진으로 저장'(다듬지 않은 그대로)은 복사·인코딩·쓰기를 배경에서 (응답성 SOT §4.8).

종전에는 메인에서 PNG·WebP 로 인코딩해 썼다 — 실측 1920~2560px 한 장 PNG 0.7~1.1초·WebP 1.8~2.8초(여러 장이면 곱).
정지 시간은 기계마다 흔들려 판정에 못 쓴다 → **메인 스레드의 인코딩·대상 파일 쓰기 수**로 본다(검사 작성 SOT §14.7.2).
A. 한 장 PNG → JPG(형식 바꿈): 메인 스레드 인코딩 0번·대상 쓰기 0번, 파일이 JPEG 으로 생긴다, 상태 줄에 저장 알림
B. 여러 장(같은 형식 — 복사): 메인 스레드 대상 쓰기 0번, 장마다 생긴다
C. 실패(쓸 수 없는 대상) — 예외 없이 상태 줄에 '저장하지 못했습니다'
"""
import os, sys, time, tempfile, shutil, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QFileDialog

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_shot_save_bg_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "검사", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(ms=300):
    t = time.monotonic()
    while (time.monotonic() - t) * 1000 < ms:
        app.processEvents(); time.sleep(0.01)


MAIN = threading.main_thread()
OUT = [None]
events = []


def _hook(ev, args):
    if OUT[0] is None or threading.current_thread() is not MAIN:
        return
    try:
        if ev == "open":
            p, mode, flags = args
            if isinstance(p, (str, os.PathLike)) and os.path.abspath(os.fspath(p)).startswith(OUT[0]):
                if (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                        (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
                    events.append(("쓰기", os.fspath(p)))
        elif ev == "shutil.copyfile" and os.path.abspath(os.fspath(args[1])).startswith(OUT[0]):
            events.append(("복사", os.fspath(args[1])))
    except Exception:
        pass


sys.addaudithook(_hook)
tmp = Path(tempfile.mkdtemp(prefix="polypdf_shot_save_bg_"))
out = tmp / "out"; out.mkdir()
_gs, _gd = QFileDialog.getSaveFileName, QFileDialog.getExistingDirectory
try:
    from PIL import Image
    shots = []
    for i in range(2):
        p = tmp / ("컷%d.png" % (i + 1))
        Image.new("RGBA", (400, 300), (200, 30 * i, 40, 255)).save(p, "PNG")
        shots.append(str(p))
    from viewer import image_tune
    enc_threads = []
    _enc = image_tune.encode

    def spy_encode(img, fmt):
        enc_threads.append(threading.current_thread())
        return _enc(img, fmt)
    image_tune.encode = spy_encode
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 760); mw.show(); pump(500)
    OUT[0] = os.path.abspath(str(out))

    # A
    dst = out / "하나.jpg"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(dst), "JPEG (*.jpg)"))
    events.clear()
    res = mw._shot_save_photo([shots[0]])
    pump(300)
    on_main = [t for t in enc_threads if t is MAIN]
    chk(enc_threads and not on_main, "A 형식 바꿈 — 메인 스레드 인코딩 0번", "%d/%d" % (len(on_main), len(enc_threads)))
    chk(not events, "A 메인 스레드가 대상 파일을 쓰지 않는다", str(events))
    chk(dst.exists() and dst.read_bytes()[:3] == b"\xff\xd8\xff" and res == [str(dst)], "A JPEG 으로 생긴다", str(res))
    chk("저장했습니다" in (mw.status.currentMessage() or "") or "saved" in (mw.status.currentMessage() or "").lower(),
        "A 상태 줄에 저장 알림", mw.status.currentMessage())

    # B
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(out))
    events.clear()
    res = mw._shot_save_photo(shots)
    pump(300)
    chk(not events, "B 여러 장 — 메인 스레드가 대상 파일을 쓰지 않는다", str(events))
    chk((out / "컷1.png").exists() and (out / "컷2.png").exists() and len(res) == 2, "B 장마다 생긴다", str(os.listdir(out)))

    # C
    bad = out / "없는 폴더" / "x.jpg"
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(bad), "JPEG (*.jpg)"))
    res = mw._shot_save_photo([shots[0]])
    pump(200)
    msg = mw.status.currentMessage() or ""
    chk(res == [] and not bad.exists() and ("저장하지 못했습니다" in msg or "could not" in msg.lower()),
        "C 실패 — 상태 줄에 알림", "%s / %s" % (res, msg))
    OUT[0] = None
    mw.close(); pump(200)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    OUT[0] = None
    QFileDialog.getSaveFileName, QFileDialog.getExistingDirectory = _gs, _gd
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)                 # 창 검사 — Qt 소멸 때의 크래시가 판정을 덮지 않게(검사 작성 SOT §14.7)
