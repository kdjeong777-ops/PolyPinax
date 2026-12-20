# -*- coding: utf-8 -*-
"""iCloud 사진을 폴더 밖으로 옮길 때의 경고와 [대신 복사] (사진 보기 SOT §4.41.1, 261211-232).

★ 실제 iCloud 폴더는 쓰지 않는다 — 시험 폴더를 동기화 루트로 친다.
A. 옮기는 함수 — 다 쓴 뒤에만 원본을 지운다: 복사 실패·크기 다름·도중에 고쳐짐·원본을 못 지움이면 원본 그대로, 반쪽·두 벌 없음
B. 실제 우클릭 메뉴 '폴더로 이동' + 실제 단추 — 경고 글·장수·기본 [취소], Enter·Esc 로 옮기지 않음, [옮기기], [대신 복사], 라이브 포토 짝·동영상
C. 섞이면 각각 몇 개, [대신 복사] 는 iCloud 사진만 복사하고 나머지는 옮긴다
D. iCloud 폴더 안에서 옮기기·iCloud 가 아닌 사진·복사는 종전 창(경고 없음)
E. 클라우드 전용 — 묻는 창은 하나, 먼저 내려받고, 받지 못하거나 취소하면 아무것도 옮기지 않는다
F. 끌어내기(Shift = 이동) — iCloud 사진이 들면 복사만 내놓고 알린다
수정 전 코드로는 A·B 부터 실패하고 끝까지 가지 못한다(경고 창이 없어 그대로 옮긴다).
"""
import os, shutil, sys, tempfile, threading, time, types
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_icmove_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "iCloud 옮기기", echo=False, dialogs=False)   # 확인 창을 실제로 띄워 누른다
from PIL import Image

fails, errs = [], []
sys.excepthook = lambda t, v, tb: errs.append("%s: %s" % (t.__name__, v))


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=15.0, rest=0.2):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > rest:
            return True
        time.sleep(0.004)
    return False


tmp = Path(tempfile.mkdtemp(prefix="polypdf_icmove_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_icmove_trash_"))
root = tmp / "iCloud Photos" / "Photos"
plain = tmp / "plain"
root.mkdir(parents=True); plain.mkdir()

def jpg(p, seed):
    import numpy as np
    r = np.random.RandomState(seed)
    Image.fromarray((r.rand(6, 8, 3) * 255).astype("uint8")).resize((240, 180), Image.Resampling.BICUBIC).save(p, quality=90)
    return p


out = tmp / "out"; out.mkdir()
(root / "sub").mkdir()
try:
    from viewer import icloud_photos as ic
    ic.roots = lambda: [str(root)]

    # ── A ──
    if chk(hasattr(ic, "move_out"), "A 옮기는 함수가 있다") is None and hasattr(ic, "move_out"):
        f = root / "x.bin"
        body = os.urandom(50_000)

        def one(patch=None):
            for q in out.iterdir():
                q.unlink()
            f.write_bytes(body)
            c2, rm = shutil.copy2, os.remove
            try:
                if patch:
                    patch()
                ic.move_out(f, out / "x.bin")
                return "ok"
            except OSError:
                return "err"
            finally:
                shutil.copy2, os.remove = c2, rm
        chk(one() == "ok" and not f.exists() and (out / "x.bin").read_bytes() == body and len(list(out.iterdir())) == 1, "A 옮김 — 바이트 그대로")
        real = shutil.copy2

        def short():
            shutil.copy2 = lambda a, b, **k: Path(b).write_bytes(body[:100])
        chk(one(short) == "err" and f.read_bytes() == body and not list(out.iterdir()), "A ★ 덜 쓰였으면 원본을 지우지 않고 반쪽도 남기지 않는다", list(out.iterdir()))

        def edited():
            def c(a, b, **k):
                real(a, b); Path(a).write_bytes(body + b"new")
            shutil.copy2 = c
        chk(one(edited) == "err" and f.read_bytes() == body + b"new" and not list(out.iterdir()), "A ★ 복사하는 사이 원본이 고쳐졌으면 지우지 않는다")

        def nodel():
            rm = os.remove

            def r(p):
                if str(p) == str(f):
                    raise PermissionError(13, "denied", str(p))
                return rm(p)
            os.remove = r
        ic.BUSY_WAIT_S, _bw = 0.2, ic.BUSY_WAIT_S
        chk(one(nodel) == "err" and f.exists() and not list(out.iterdir()), "A 원본을 지우지 못하면 사본을 거둔다(두 벌 없음)", list(out.iterdir()))
        ic.BUSY_WAIT_S = _bw
        f.unlink()

    # ── 준비 ──
    import test_fixtures as _fx
    _fx.autotag_off()
    for i in range(1, 9):
        jpg(root / ("%d.jpg" % i), i)
    (root / "4.MOV").write_bytes(b"mov" * 50)
    for i in range(1, 5):
        jpg(plain / ("p%d.jpg" % i), 20 + i)
    said, olds, ans = [], [], {"v": QMessageBox.StandardButton.Yes}
    QMessageBox.information = staticmethod(lambda par, ti, tx, *a, **k: said.append(str(tx)))
    QMessageBox.warning = staticmethod(lambda par, ti, tx, *a, **k: said.append(str(tx)))
    QMessageBox.question = staticmethod(lambda par, ti, tx, *a, **k: (olds.append(str(tx)), ans["v"])[1])
    from PyQt6.QtWidgets import QMenu
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw._xfer_open_offer = lambda *a, **k: True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._set_photo_mode(True)
    mw.open_folder(tmp)
    nodes = lambda: {Path(str(it.data(0, bt.DATA_FILE))).name: it for it in bt._iter_file_nodes()}
    chk(pump(lambda: {"1.jpg", "8.jpg", "p4.jpg"} <= set(nodes())), "준비 — 사진 목록", list(nodes()))
    box, seen, turn = {}, [], [0]

    def answer(how):
        box.clear(); olds.clear(); said.clear(); seen.clear()
        turn[0] += 1
        me = turn[0]

        def hit(k=0):
            if me != turn[0]:
                return                                             # 앞 차례의 남은 예약 — 다음 창을 누르지 않게
            w = app.activeModalWidget()
            if not isinstance(w, QMessageBox):
                if k < 60 and not olds:
                    QTimer.singleShot(20, lambda: hit(k + 1))
                return
            seen.append(w.objectName())
            box.update(text=w.text(), default=w.defaultButton().text() if w.defaultButton() else "", buttons=[b.text() for b in w.buttons()])
            b = next((b for b in w.buttons() if how == b.text()), None) if isinstance(how, str) else None
            QTimer.singleShot(60, lambda: hit(k + 1))
            if b is not None:
                QTest.mouseClick(b, Qt.MouseButton.LeftButton)
            elif isinstance(how, str):
                w.reject()
            else:
                QTest.keyClick(w, how)
        QTimer.singleShot(20, hit)

    def move(paths, dst, how, mv=True):
        """우클릭 메뉴의 '폴더로 이동'(복사) 아래 최근 폴더를 실제로 누른다."""
        mw._photo_prefs()["transfer_dirs"] = [str(dst)]
        m = QMenu()
        mw._photo_xfer_menu(m, [str(p) for p in paths])
        sub = [a.menu() for a in m.actions() if a.menu() is not None][1 if mv else 0]
        act = next(a for a in sub.actions() if a.text() == Path(dst).name)
        answer(how)
        act.trigger()
        pump(rest=0.6)

    # ── B ──
    one = root / "1.jpg"
    for how, nm in ((Qt.Key.Key_Return, "Enter"), (Qt.Key.Key_Escape, "Esc"), ("취소", "[취소]")):
        move([one], out, how)
        chk(seen == ["icloudMoveAsk"] and one.exists() and not list(out.iterdir()), "B %s 로는 옮기지 않는다" % nm, (seen, olds))
    t = box.get("text", "")
    chk("아이폰과 iCloud 에서는 지워지고 옮긴 폴더에만 남습니다" in t and "30일 안에" in t and "공유 보관함" in t and str(out) in t, "B 경고 글", t)
    chk(box.get("default") == "취소" and box.get("buttons") and set(box["buttons"]) == {"대신 복사", "옮기기", "취소"}, "B 기본 [취소], 단추 셋", box)
    raw = one.read_bytes()
    main_t, _c2 = [], shutil.copy2
    shutil.copy2 = lambda *a, **k: (main_t.append(threading.current_thread() is threading.main_thread()), _c2(*a, **k))[1]
    move([one], out, "옮기기")
    chk(seen == ["icloudMoveAsk"] and not olds and not one.exists() and (out / "1.jpg").is_file() and (out / "1.jpg").read_bytes() == raw and "1.jpg" not in
        {n for n, it in nodes().items() if str(root) in str(it.data(0, bt.DATA_FILE))}, "B [옮기기] — 묻는 창은 하나", (seen, olds, list(out.iterdir())))
    move([root / "2.jpg"], out, "대신 복사")
    chk(seen == ["icloudMoveAsk"] and (root / "2.jpg").exists() and (out / "2.jpg").exists(), "B [대신 복사] — 원본은 그대로, 사본", seen)
    chk(main_t and not any(main_t), "B 파일 일은 배경에서", main_t)
    shutil.copy2 = _c2
    move([root / "4.jpg"], out, "옮기기")
    chk("2개" not in box.get("text", "x2개").split("\n")[0] and (out / "4.jpg").exists() and (out / "4.MOV").exists() and not (root / "4.MOV").exists(),
        "B 라이브 포토 짝도 함께", (box, list(out.iterdir())))
    if bt._tags is not None:
        bt._tags.set(str(root / "3.jpg"), ["여행"])
        move([root / "3.jpg"], out, "옮기기")
        chk((out / "3.jpg").exists() and bt._tags.get_manual(str(out / "3.jpg")) == ["여행"], "B 태그가 따라간다")

    # ── C ──
    move([root / "5.jpg", plain / "p1.jpg"], out, "대신 복사")
    t = box.get("text", "")
    chk("1개는 iCloud 사진입니다" in t and "나머지 1개" in t and "iCloud 사진이 아닌 것은 옮깁니다" in t, "C 각각 몇 개인지", t)
    chk((root / "5.jpg").exists() and (out / "5.jpg").exists() and not (plain / "p1.jpg").exists() and (out / "p1.jpg").exists(),
        "C [대신 복사] — iCloud 사진은 복사, 나머지는 옮김", list(out.iterdir()))
    move([root / "5.jpg", plain / "p2.jpg"], out, "옮기기")
    chk(not (root / "5.jpg").exists() and (out / "5 (2).jpg").exists() and not (plain / "p2.jpg").exists(), "C [옮기기] — 모두 옮김")

    # ── D ──
    move([root / "6.jpg"], root / "sub", "취소")
    chk(not seen and len(olds) == 1 and "아이폰" not in olds[0] and (root / "sub" / "6.jpg").exists(), "D iCloud 사진 폴더 안이면 종전 창", (seen, olds))
    move([plain / "p3.jpg"], out, "취소")
    chk(not seen and len(olds) == 1 and (out / "p3.jpg").exists(), "D iCloud 가 아니면 종전 창", (seen, olds))
    move([root / "7.jpg"], out, "취소", mv=False)
    chk(not seen and not olds and (root / "7.jpg").exists() and (out / "7.jpg").exists(), "D 복사는 묻지 않는다", (seen, olds))
    (out / "7.jpg").unlink()

    # ── E ──
    from viewer import video_fetch, video_io
    far, log, mode = {str(root / "7.jpg"), str(root / "8.jpg")}, [], {"v": "ok"}
    _co, _ft = video_io._cloud_only, video_fetch.fetch
    video_io._cloud_only = lambda p: str(p) in far or _co(p)

    def fake_fetch(paths, progress):
        from viewer.twoup import MergeCancelled
        log.append(("fetch", [Path(p).name for p in paths], (out / "7.jpg").exists(), threading.current_thread() is threading.main_thread()))
        if mode["v"] == "cancel":
            raise MergeCancelled()
        if mode["v"] == "fail":
            raise OSError("net")
        far.difference_update(map(str, paths))
        return True
    video_fetch.fetch = fake_fetch
    for md in ("cancel", "fail"):
        mode["v"] = md; log.clear()
        move([root / "7.jpg", plain / "p4.jpg"], out, "옮기기")
        chk(len(log) == 1 and (root / "7.jpg").exists() and (plain / "p4.jpg").exists() and not (out / "7.jpg").exists() and not (out / "p4.jpg").exists(),
            "E ★ 받기 %s — 아무것도 옮기지 않는다" % md, (log, seen))
    chk("먼저 내려받습니다" in box.get("text", "") and seen.count("videoFetchAsk") == 0, "E 묻는 창은 하나(받는다는 말도 그 안에)", (seen, box))
    mode["v"] = "ok"; log.clear()
    move([root / "7.jpg"], out, "옮기기")
    chk(log == [("fetch", ["7.jpg"], False, False)] and (out / "7.jpg").exists() and not (root / "7.jpg").exists(), "E 받은 뒤에 옮긴다(배경)", log)
    log.clear()
    move([root / "8.jpg"], out, "대신 복사")
    chk(len(log) == 1 and (out / "8.jpg").exists() and (root / "8.jpg").exists(), "E [대신 복사] 도 받은 뒤에", log)
    video_io._cloud_only, video_fetch.fetch = _co, _ft

    # ── F ──
    from viewer import shell_drag
    got = []
    shell_drag.drag_files = lambda ps, hwnd=0, on_move=None, on_done=None, effects=3, **k: (got.append(effects), {"result": "cancel", "shift": False, "effect": 0, "async": False})[1]
    shell_drag.available = lambda: True
    mw._photo_drag_out([str(root / "8.jpg")])
    msg = mw.status.currentMessage()
    mw._photo_drag_out([str(plain / "p4.jpg")])
    chk(got == [shell_drag.DROPEFFECT_COPY, 3], "F iCloud 사진이 들면 끌어내기는 복사만, 아니면 종전대로", got)
    chk("iCloud" in msg and "폴더로 이동" in msg, "F 까닭을 상태 줄에", msg)
    chk(not errs, "예외 없음", errs)
    mw.close(); pump()
finally:
    shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(trash, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
