# -*- coding: utf-8 -*-
"""사진 모드 목록 거름을 바꿔도 창이 서지 않는다 (사진 보기 SOT §4.3 · 동영상 보기 SOT §4.1 · 응답성 SOT §4 ⑥, 261211-215 사용자 보고
'동영상만 -> 사진만으로 변경했는데, 한동안 응답없음이 됐다 정상화 됐어').

실제 MainWindow(오프스크린, 실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3)와 실제 콤보로. 큰 목록은 실제 파일 대신
훑기 결과(`_pdfs_flat`)만 만들어 넣는다(파일 1만 개를 만들면 검사가 30초 — 거름은 디스크를 다시 훑지 않는다).
정지는 절대 시간만 보면 PC 마다 흔들려, 한 번에 도는 단계의 **나눔**과 최장 정지를 함께 본다.
A. `group_live` — Path 를 만들지 않고도 종전과 같은 결과(폴더 이름의 점·대소문자·한글)
B. '동영상만 → 사진만' 1만 장 — 썸네일 줄 목록은 바로, 칸은 나눠서, 최장 정지 1초 미만, 다 차면 칸·차례·지금 사진이 맞다
C. 채우는 동안 거름을 다시 바꾸면 옛 채우기가 이어지지 않는다 — 책갈피창·썸네일 줄 모두 마지막 거름 것만
D. 채우는 동안 목록을 비우면(폴더·모드 바꿈) 칸이 다시 생기지 않는다 · `stop` 뒤 같은 목록은 이어서 채운다
E. 사용자가 채우는 동안 고른 칸·움직인 자리를 빼앗지 않는다
F. 책갈피창 여러 고름이면 썸네일 줄은 고른 것만(줄 차례), `file_rows` 기억은 줄을 빼거나 이름을 바꾸면 새로
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_filter_stall_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "거름 정지", echo=False)
fails = []
N, NV = 10000, 200


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.002)
    return cond is None


# A
from viewer import video_io
P = Path(r"C:\사진.2025\sub.dir")
ps = [P / "IMG_1.HEIC", P / "img_1.jpg", P / "Img_1.MOV", P.parent / "IMG_1.mov", P / "b.JPG", P / "c.mp4", P / "z.zip", P / "noext"]
k, live = video_io.group_live(ps, "all")
chk([p.name for p in k] == ["IMG_1.HEIC", "img_1.jpg", "IMG_1.mov", "b.JPG", "c.mp4", "z.zip", "noext"] and k[0] is ps[0],
    "A 모두 — 짝 .MOV 만 숨김, 들어온 것 그대로", str(k))
chk(live == {str(ps[0]): str(ps[2])}, "A 짝 = 같은 폴더의 HEIC 먼저", str(live))
k, _l = video_io.group_live(ps, "photo")
chk([p.name for p in k] == ["IMG_1.HEIC", "img_1.jpg", "b.JPG", "z.zip"], "A 사진만", str(k))
k, _l = video_io.group_live(ps, "video")
chk([p.name for p in k] == ["Img_1.MOV", "IMG_1.mov", "c.mp4"], "A 동영상만", str(k))

tmp = Path(tempfile.mkdtemp(prefix="polypdf_filter_stall_"))
try:
    from PIL import Image
    for nm, c_ in (("a0.jpg", (200, 80, 60)), ("a1.jpg", (60, 160, 90)), ("a2.jpg", (60, 90, 190))):
        Image.new("RGB", (160, 120), c_).save(tmp / nm)
    from test_fixtures import autotag_off
    from viewer.app import MainWindow
    from viewer.widgets import photo_strip as PS
    mw = MainWindow(); mw._skip_save_on_close = True
    autotag_off(mw)
    mw.resize(1200, 800); mw.show(); pump(timeout=0.3)
    pic = mw._photo_prefs(); pic["view_kind"] = "mixed"; pic.pop("video_filter", None); pic["video_muted"] = True
    mw._photo_apply_view_kind()
    bt, c = mw.bookmark_tree, mw.bookmark_tree._vfilter_combo
    bt.load_folder(tmp)
    mw._set_photo_mode(True)
    pump(lambda: len(list(bt._iter_file_nodes())) == 3, 8)
    cur = str(tmp / "a1.jpg")
    mw._photo_open_file(cur)
    pump(lambda: str(mw.main_view.current_file() or "") == cur, 8)
    pump(timeout=0.5)
    # 큰 목록 — 훑기가 끝난 자리부터(실제 세 장 + 이름만 있는 사진·동영상)
    dirs = [tmp, tmp / "2024", tmp / "2025", tmp / "2025" / "가을"]
    flat = [tmp / ("a%d.jpg" % i) for i in range(3)]
    flat += [dirs[i * 4 // N] / ("IMG_%05d.jpg" % i) for i in range(N - 3)]
    flat += [dirs[i % 4] / ("MOV_%04d.mp4" % i) for i in range(NV)]
    bt._pdfs_flat = flat
    bt._scan_stats = {str(p): (1000 + i, 1.7e9 + i * 60) for i, p in enumerate(flat)}
    PS.PhotoThumbWorker.run = lambda self: self.finished.emit()      # 없는 파일 1만 개를 읽으러 가지 않게(배경 — 이 검사의 관심이 아니다)

    def strip():
        return mw._photo_strip_widget()

    def names():
        return [str(it.data(0, bt.DATA_FILE)) for it in bt._iter_file_nodes()]

    def pick(m):
        c.setCurrentIndex(c.findData(m))

    def done(n):
        return len(strip().paths()) == n and strip().count() == n and not bt._fill_timer.isActive()

    beat = [time.perf_counter()]; gaps = []

    def on_beat():
        now = time.perf_counter(); gaps.append(now - beat[0]); beat[0] = now

    hb = QTimer(); hb.setInterval(5); hb.timeout.connect(on_beat); hb.start()
    pick("video")
    chk(pump(lambda: done(NV) or len(names()) == NV, 20), "준비 — 동영상만", str(len(names())))
    pump(timeout=0.3)

    # B
    sizes = []                                       # 썸네일 줄 칸이 한 번에 는 수
    seen = [strip().count()]

    def watch():
        n = strip().count()
        if n != seen[0]:
            sizes.append(n - seen[0]); seen[0] = n

    wt = QTimer(); wt.setInterval(0); wt.timeout.connect(watch); wt.start()
    app.processEvents(); gaps.clear(); beat[0] = time.perf_counter()
    pick("photo")
    ok = pump(lambda: done(N), 40)
    pump(timeout=0.2)
    wt.stop()
    worst = max(gaps)
    chk(ok, "B 사진만 — 다 찬다", "%d/%d" % (strip().count(), N))
    chk(worst < 1.0, "B 최장 정지 1초 미만", "%.2f초" % worst)
    chk(max(sizes, default=0) < N // 2, "B 썸네일 줄 칸을 나눠 넣는다", str(sizes[:5]))
    print("     최장 정지 %.2f초 · 칸 덩이 %d개" % (worst, len(sizes)))
    tree_order = names()
    chk(strip().paths() == tree_order and len(tree_order) == N, "B 넘김 원천 = 책갈피창 차례")
    chk([strip().item(i).data(PS._PATH_ROLE) for i in range(0, N, 997)] == tree_order[::997], "B 칸 차례도 같다")
    ci = strip().currentItem()
    chk(ci is not None and ci.data(PS._PATH_ROLE) == cur, "B 지금 사진의 칸을 고름", str(ci and ci.data(PS._PATH_ROLE)))
    chk(ci is not None and strip().visualItemRect(ci).intersects(strip().viewport().rect()), "B 그 칸이 보인다")
    chk(bt.tree.currentItem() is not None and str(bt.tree.currentItem().data(0, bt.DATA_FILE)) == cur, "B 책갈피창도 그 줄")
    pump(lambda: not mw.__dict__.get("_photo_label_todo"), 20)
    chk(all(it.text(0).startswith(Path(str(it.data(0, bt.DATA_FILE))).stem) for it in list(bt._iter_file_nodes())[::499]),
        "B 줄 이름이 끝까지 붙음")

    # C
    pick("all"); pump(timeout=0.05)
    pick("photo"); pump(timeout=0.15)
    pick("video")
    pump(lambda: done(NV) or len(names()) == NV, 20); pump(timeout=0.6)
    nm = names()
    chk(len(nm) == NV and all(x.endswith(".mp4") for x in nm), "C 잇달아 바꾸면 책갈피창은 마지막 거름만", str(len(nm)))
    chk(strip().count() <= N, "C 썸네일 줄에 옛 칸이 겹치지 않음", str(strip().count()))
    s = strip()
    big = [str(p) for p in flat if p.suffix == ".jpg"]
    s.set_paths(big, current=big[-1])
    chk(s.filling() and s.paths() == big, "C 목록은 바로·칸은 채우는 중")
    s.set_paths(big[:50], current=big[7]); pump(timeout=0.4)
    chk(s.count() == 50 and s.currentItem().data(PS._PATH_ROLE) == big[7], "C 줄도 새 목록만(옛 채우기 버림)", str(s.count()))

    # D
    s.set_paths(big, current=big[-1])
    s.set_paths([]); pump(timeout=0.3)
    chk(s.count() == 0 and s.paths() == [], "D 비우면 칸이 다시 생기지 않음", str(s.count()))
    s.set_paths(big, current=big[-1]); s.stop(); n0 = s.count(); pump(timeout=0.3)
    chk(s.count() == n0 < len(big), "D 멈추면 채우기도 멈춤")
    s.set_paths(big, current=big[-1])
    pump(lambda: s.count() == len(big), 20)
    chk(s.count() == len(big) and s.currentItem().data(PS._PATH_ROLE) == big[-1], "D 같은 목록을 다시 넣으면 이어서, 늦게 들어온 칸도 고름")

    # E
    s.set_paths([]); s.set_paths(big, current=big[-1])
    s.setCurrentItem(s.item(3)); s._key_pick.stop()
    pump(lambda: s.count() == len(big), 20)
    chk(s.currentRow() == 3, "E 채우는 동안 고른 칸을 빼앗지 않음", str(s.currentRow()))
    s.set_paths([]); s.set_paths(big, current=big[-1])
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import QPointF, QPoint, Qt
    from PyQt6.QtGui import QWheelEvent
    ev = QWheelEvent(QPointF(20, 20), QPointF(s.viewport().mapToGlobal(QPoint(20, 20))), QPoint(0, 0), QPoint(0, -120),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    app.sendEvent(s.viewport(), ev)
    pump(lambda: s.count() == len(big), 20); pump(timeout=0.2)
    sb = s.verticalScrollBar()
    chk(s.currentRow() == len(big) - 1 and sb.value() < sb.maximum() // 2, "E 휠로 움직였으면 자리는 그대로(고르기만)", "%d/%d" % (sb.value(), sb.maximum()))

    # F
    pick("photo"); pump(lambda: len(names()) == N and not bt._fill_timer.isActive(), 30)
    rows = bt.file_rows()
    chk(rows is bt.file_rows() and [p for p, _i in rows] == names(), "F 기억한 줄 모음 = 실제 줄")
    its = [it for _p, it in rows[10:13]]
    bt.tree.blockSignals(True); bt.tree.clearSelection()
    for it in reversed(its):
        it.setSelected(True)
    bt.tree.blockSignals(False)
    chk(mw._photo_strip_source() == [p for p, _i in rows[10:13]], "F 여러 고름이면 고른 것만(줄 차례)")
    it0 = rows[0][1]; new = rows[0][0].replace(".jpg", "_새이름.jpg")
    it0.setData(0, bt.DATA_FILE, new)
    chk(bt.file_rows()[0][0] == new and bt._find_file_row(new) is it0 and bt._row_at(rows[0][0]) is None, "F 이름을 바꾸면 새로 읽음")
    par = rows[20][1].parent()
    (par.removeChild(rows[20][1]) if par is not None else bt.tree.takeTopLevelItem(bt.tree.indexOfTopLevelItem(rows[20][1])))
    chk(len(bt.file_rows()) == N - 1 and bt._row_at(rows[20][0]) is None, "F 줄을 빼면 새로 읽음")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    try:
        mw._photo_close_workers()
    except Exception:
        pass
    shutil.rmtree(str(tmp), ignore_errors=True)

print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
