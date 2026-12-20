# -*- coding: utf-8 -*-
"""비슷한 사진 찾기 (사진 보기 SOT §4.49, 261211-212) — 사진은 모두 여기서 만들어 낸다.

A. 묶이는 것: 크기만 줄인 것·많이 압축한 것·밝기 바꾼 것·EXIF 로 돌린 것·똑같은 파일, 기준 = 화소 큰 원본
B. 안 묶이는 것: 다른 그림·화소 자체를 돌린 그림·서로 다른 민무늬(똑같은 민무늬 파일만)
C. 연사: 촬영 시각이 이어지면 흔들린 사진도 한 묶음, 연사 문턱이 없으면 놓친다
D. 캐시: 두 번째는 지문을 다시 만들지 않음·바뀐 파일만·지운 파일 행 빠짐·손상 파일·더 새 판은 건드리지 않음
E. 클라우드에만 있는 사진은 열지 않고 센다, `_원본`·숨은 폴더·하위 폴더 빼기, [취소] 해도 만든 지문은 남는다
F. 창(실제 MainWindow·우클릭 항목·실제 클릭): 처음 체크 없음·체크한 것만 휴지통·묶음 모두 체크면 확인·바뀐 파일 체크 해제·
   이름 변경 따라감·닮은 정도를 바꿔도 사진을 다시 읽지 않음·목록에 없는 사진은 알림
G. 20,000장: 찾는 동안·결과를 띄우는 동안 메인 최장 정지 < 1초, 찾는 도중 닫아도 멀쩡
"""
import os, shutil, sqlite3, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_similar_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "비슷한 사진 찾기", echo=False)
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance
from viewer import photo_io, photo_similar as ps
from viewer.twoup import MergeCancelled

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=20.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.005)
    return False


def scene(seed, W=700, H=525):
    """큰 무늬 + 도형 — 씨앗마다 다른 장면."""
    r = np.random.RandomState(seed)

    def noise(n, amp):
        a = (r.rand(n, int(n * W / H) + 1, 3) * 255).astype("uint8")
        return np.asarray(Image.fromarray(a).resize((W, H), Image.Resampling.BICUBIC), float) / 255 * amp

    a = noise(3, 120) + noise(6, 70) + noise(14, 40) + np.linspace(60, -40, H)[:, None, None]
    im = Image.fromarray(np.clip(a, 0, 255).astype("uint8"))
    d = ImageDraw.Draw(im)
    for _ in range(r.randint(3, 9)):
        x, y, w, h = r.randint(0, W), r.randint(0, H), r.randint(30, 200), r.randint(30, 200)
        (d.ellipse if r.rand() < .5 else d.rectangle)([x, y, x + w, y + h], fill=tuple(int(v) for v in r.randint(0, 255, 3)))
    return im


def save(im, p, q=92, when="", orient=0):
    ex = Image.Exif()
    if orient:
        ex[0x0112] = orient
    if when:
        ex.get_ifd(0x8769)[0x9003] = when
    im.save(str(p), "JPEG", quality=q, exif=ex)


def names(res, groups):
    return [sorted(os.path.basename(res.items[i].path) for i in g) for g in groups]


tmp = Path(tempfile.mkdtemp(prefix="polypdf_similar_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_similar_trash_"))
try:
    # ── A·B ──
    d1 = tmp / "묶음"; d1.mkdir()
    base = scene(1).crop((0, 0, 600, 450))
    save(base, d1 / "a_원본.jpg")
    save(base.resize((300, 225), Image.Resampling.LANCZOS), d1 / "a_작게.jpg", 70)
    save(base, d1 / "a_압축.jpg", 25)
    save(ImageEnhance.Brightness(base).enhance(1.2), d1 / "a_밝게.jpg")
    save(base.rotate(90, expand=True), d1 / "a_exif돌림.jpg", orient=6)        # 화소는 돌아 있고 EXIF 가 세운다
    shutil.copyfile(d1 / "a_원본.jpg", d1 / "a_원본 (1).jpg")
    save(base.rotate(90, expand=True), d1 / "b_화소돌림.jpg")
    for k in range(2, 14):
        save(scene(k).crop((0, 0, 600, 450)), d1 / ("c_%02d.jpg" % k))
    Image.new("RGB", (600, 450), (120, 160, 210)).save(d1 / "f1.png")
    Image.new("RGB", (600, 450), (122, 160, 208)).save(d1 / "f2.png")
    shutil.copyfile(d1 / "f1.png", d1 / "f1 사본.png")
    (d1 / "x_깨짐.jpg").write_bytes(b"not a picture" * 50)
    r = ps.find(d1)
    want = sorted(["a_원본.jpg", "a_작게.jpg", "a_압축.jpg", "a_밝게.jpg", "a_exif돌림.jpg", "a_원본 (1).jpg"])
    flat = ["f1 사본.png", "f1.png"]
    g1 = names(r, r.groups[1])
    chk(sorted(g1) == sorted([want, flat]), "A·B 기본 단계 — 변형 여섯만 한 묶음, 다른 그림·화소 돌림·다른 민무늬는 안 묶음", str(g1))
    top = next((g for g in r.groups[1] if len(g) == 6), [0])
    chk(os.path.basename(r.items[top[0]].path) in ("a_원본.jpg", "a_밝게.jpg", "a_exif돌림.jpg"), "A 기준 = 화소 큰 사진", r.items[top[0]].path)
    order = [os.path.basename(r.items[i].path) for i in top]
    chk(order.index("a_원본.jpg") < order.index("a_원본 (1).jpg") and order[-1] == "a_작게.jpg", "A 남길 차례 — 사본 이름은 뒤, 작은 것은 끝", str(order))
    chk(sorted(names(r, r.same)) == sorted([sorted(["a_원본.jpg", "a_원본 (1).jpg"]), flat]), "A 똑같은 파일만", str(names(r, r.same)))
    chk(r.bad == 1 and r.total == 23, "B 깨진 그림은 세어 알린다", "%s %s" % (r.bad, r.total))
    ex = next(i for i in r.items if i.path.endswith("a_exif돌림.jpg"))
    chk((ex.w, ex.h) == (600, 450), "A EXIF 로 세운 크기", "%s %s" % (ex.w, ex.h))
    chk(sum(len(g) for g in r.groups[0]) <= sum(len(g) for g in r.groups[1]) <= sum(len(g) for g in r.groups[2]), "A 느슨할수록 많이 묶는다")

    # ── C ──
    d2 = tmp / "연사"; d2.mkdir()
    rr = np.random.RandomState(7)
    for s in range(12):
        sc = scene(100 + s)
        for k in range(4):
            dx, dy = (int(rr.randint(0, 31)), int(rr.randint(0, 23))) if k else (0, 0)
            im = sc.crop((dx, dy, dx + 600, dy + 450)).copy()
            ImageDraw.Draw(im).ellipse([150 + k * 30, 250, 205 + k * 30, 360], fill=(200, 60, 50))
            save(im, d2 / ("s%02d_%d.jpg" % (s, k)), when="2026:05:01 10:%02d:%02d" % (s * 2, k * 2))

    def found(res):
        ok = mix = 0
        for g in names(res, res.groups[1]):
            ok += len(g) - 1
            mix += len({n[:3] for n in g}) > 1
        return ok, mix

    r2 = ps.find(d2)
    on = found(r2)
    keep = ps.BURST_LEVELS
    ps.BURST_LEVELS = ps.LEVELS
    off = found(ps.find(d2))
    ps.BURST_LEVELS = keep
    chk(on[0] >= 32 and on[1] == 0, "C 연사 36장 가운데 거의 모두, 다른 장면과 섞이지 않음", str(on))
    chk(off[0] < on[0], "C 연사 문턱이 없으면 놓친다", "%s → %s" % (off, on))
    print("   연사 편입", off[0], "→", on[0], "/ 36")

    # ── D ──
    calls = []
    _fp = ps.fingerprint
    ps.fingerprint = lambda p: (calls.append(os.path.basename(str(p))), _fp(p))[1]
    r3 = ps.find(d1)
    chk(calls == ["x_깨짐.jpg"] and names(r3, r3.groups[1]) == g1, "D 두 번째는 캐시 — 같은 결과", str(calls))
    calls.clear()
    save(scene(50).crop((0, 0, 600, 450)), d1 / "c_02.jpg")
    os.remove(d1 / "c_03.jpg")
    (d1 / "x_깨짐.jpg").unlink()
    ps.find(d1)
    con = sqlite3.connect(str(ps.db_path()))
    left = [k for (k,) in con.execute("SELECT key FROM fp")]
    con.close()
    chk(calls == ["c_02.jpg"], "D 바뀐 파일만 다시", str(calls))
    chk(not any(k.endswith("c_03.jpg") for k in left) and any("s00_0" in k for k in left), "D 없어진 사진의 행만 빠진다(다른 폴더는 그대로)")
    for suf in ("-wal", "-shm"):
        Path(str(ps.db_path()) + suf).unlink(missing_ok=True)
    ps.db_path().write_bytes(b"broken" * 2000)
    calls.clear()
    chk(names(ps.find(d1), ps.find(d1).groups[1]) == g1 and len(calls) == 21, "D 손상된 캐시는 새로 만든다", str(len(calls)))
    con = sqlite3.connect(str(ps.db_path())); con.execute("PRAGMA user_version=99"); con.commit(); con.close()
    calls.clear()
    chk(len(ps.find(d1).groups[1]) == 2 and len(calls) == 21, "D 더 새 앱의 캐시는 쓰지 않고도 돈다")
    con = sqlite3.connect(str(ps.db_path())); v = con.execute("PRAGMA user_version").fetchone()[0]; con.close()
    chk(v == 99, "D 더 새 판을 덮어쓰지 않는다", str(v))
    ps.db_path().unlink()

    # ── E ──
    d3 = tmp / "자리"; (d3 / "_원본").mkdir(parents=True); (d3 / ".숨김").mkdir(); (d3 / "하위").mkdir()
    for q in ("1.jpg", "_원본/1.jpg", ".숨김/1.jpg", "하위/1.jpg", "구름.jpg"):
        save(base, d3 / q)
    _co = photo_io.cloud_only
    (d3 / "구름.jpg").write_bytes((d3 / "구름.jpg").read_bytes() + b"\0" * 777)
    csz = (d3 / "구름.jpg").stat().st_size
    photo_io.cloud_only = lambda st: st.st_size == csz
    calls.clear()
    r4 = ps.find(d3)
    chk(r4.cloud == 1 and "구름.jpg" not in calls and len(r4.items) == 2, "E 클라우드 사진은 열지 않는다·백업·숨은 폴더 뺌", "%s %s" % (r4.cloud, calls))
    chk(len(ps.find(d3, sub=False).items) == 1, "E 하위 폴더 빼기")
    photo_io.cloud_only = _co
    ps.db_path().unlink()
    calls.clear()
    n_say = []
    _quick, ps.fingerprint = ps.fingerprint, lambda p: (time.sleep(.15), _quick(p))[1]   # 빠른 PC 에서 [취소] 전에 다 끝나지 않게
    try:
        ps.find(d1, progress=lambda d, t, s: (n_say.append(d), d < 4)[1])
        chk(False, "E [취소] 면 MergeCancelled")
    except MergeCancelled:
        chk(True, "E [취소] 면 MergeCancelled")
    ps.fingerprint = _quick
    had = len(set(calls)); calls.clear()
    ps.find(d1)
    chk(0 < len(calls) < 21, "E 멈춰도 만든 지문은 남아 이어진다", "%d → %d" % (had, len(calls)))

    # ── F ──
    infos, warns, answer = [], [], [QMessageBox.StandardButton.Yes]
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a, **k: (infos.append(a[2]), QMessageBox.StandardButton.Ok)[1])
    QMessageBox.warning = staticmethod(lambda *a, **k: (warns.append(a[2]), answer[0])[1])
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda p: os.rename(p, str(trash / Path(p).name)))
    from viewer.app import MainWindow
    from viewer.widgets.ctx_menu import CtxMenu
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._prefs.setdefault("picture", {})["view_kind"] = "mixed"
    mw._photo_apply_view_kind(); mw._set_photo_mode(True)
    mw.open_folder(d1)
    disk = lambda: sorted(x.name for x in d1.iterdir())
    chk(pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == len(disk())), "F 폴더 목록")

    def menu_action():
        m = CtxMenu(mw)
        mw._photo_menu_fill(m, [str(d1 / "a_원본.jpg")], "strip")
        return m, next((a for a in m.actions() if a.text().startswith("비슷한 사진 찾기")), None)

    m, act = menu_action()
    chk(act is not None and act.isEnabled(), "F 우클릭 메뉴 '비슷한 사진 찾기'")
    act.trigger()
    chk(pump(lambda: mw.__dict__.get("_photo_similar") is not None and mw._photo_similar.res is not None), "F 창이 뜨고 결과가 나온다")
    dlg = mw._photo_similar
    row_of = lambda n: next((i for i in range(dlg.lst_photos.count()) if os.path.basename(dlg.res.items[dlg.lst_photos.item(i).data(Qt.ItemDataRole.UserRole)].path) == n), -1)
    big = lambda: next((k for k, g in enumerate(dlg.groups) if any("a_" in dlg.res.items[i].path for i in g)), -1)

    def go_big():
        dlg.lst_groups.setCurrentIndex(dlg.model.index(big())); pump()

    go_big()
    chk(not dlg.checked and not dlg.btn_del.isEnabled() and all(dlg.lst_photos.item(i).checkState() == Qt.CheckState.Unchecked for i in range(dlg.lst_photos.count())),
        "F 처음에는 아무것도 체크하지 않는다")
    chk(dlg.lst_photos.item(0).text().startswith("남길 사진 제안"), "F 첫 줄 = 남길 사진 제안", dlg.lst_photos.item(0).text())
    chk(pump(lambda: not dlg.pair.missing()), "F 나란히 보기 두 장이 읽힌다")
    chk(pump(lambda: len(dlg._thumbs) >= 6), "F 썸네일")
    v = dlg.pair
    from PyQt6.QtCore import QPoint, QPointF
    from PyQt6.QtGui import QWheelEvent
    pt = QPointF(v.width() * .25, v.height() * .3)
    QApplication.sendEvent(v, QWheelEvent(pt, v.mapToGlobal(pt), QPoint(), QPoint(0, 240), Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False))
    z = v.zoom
    QTest.mouseDClick(v, Qt.MouseButton.LeftButton, pos=pt.toPoint())
    chk(z > 1.3 and v.zoom == 1.0, "F Ctrl+휠 확대·두 번 눌러 맞춤", "%s %s" % (z, v.zoom))

    def tick(n):                                                   # 실제 키 — 그 줄로 가서 Space
        dlg.lst_photos.setCurrentRow(row_of(n)); dlg.lst_photos.setFocus()
        QTest.keyClick(dlg.lst_photos, Qt.Key.Key_Space); app.processEvents()

    click = lambda b: (QTest.mouseClick(b, Qt.MouseButton.LeftButton), pump())
    before = disk()
    tick("a_작게.jpg")
    chk(len(dlg.checked) == 1 and dlg.btn_del.isEnabled(), "F Space 로 체크")
    click(dlg.btn_del)
    chk(pump(lambda: "a_작게.jpg" not in disk()) and disk() == [n for n in before if n != "a_작게.jpg"] and os.listdir(trash) == ["a_작게.jpg"], "F 체크한 것만 휴지통으로")
    pump()
    chk(row_of("a_작게.jpg") < 0 and dlg.lst_photos.count() == 5 and not dlg.checked, "F 지운 줄이 빠진다", str(dlg.lst_photos.count()))
    calls.clear()
    dlg.cmb_level.setCurrentIndex(dlg.cmb_level.findData(-1)); pump()
    chk(len(dlg.groups) == 2 and all(len(g) == 2 for g in dlg.groups), "F '똑같은 파일만'")
    dlg.cmb_level.setCurrentIndex(dlg.cmb_level.findData(1)); pump()
    chk(not calls and mw._photo_prefs().get("similar_level") == 1, "F 닮은 정도를 바꿔도 사진을 다시 읽지 않는다", str(calls))
    go_big()
    dlg.model.setData(dlg.model.index(big()), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
    chk(len(dlg.checked) == 4 and dlg.groups[big()][0] not in dlg.checked, "F 묶음 체크는 남길 사진만 남긴다")
    tick(os.path.basename(dlg.res.items[dlg.groups[big()][0]].path))
    answer[0] = QMessageBox.StandardButton.No
    before = disk()
    click(dlg.btn_del)
    chk(len(warns) == 1 and "모두 체크" in warns[0] and disk() == before, "F 묶음을 모두 지우려 하면 한 번 더 — 아니요면 그대로", str(warns))
    click(dlg.btn_none)
    chk(not dlg.checked, "F 체크 모두 해제")
    # 이름 변경 — 앱의 실제 이름 바꾸기
    mw._photo_batch_rename([str(d1 / "a_압축.jpg")], "새이름")
    new = next((n for n in disk() if n.startswith("새이름")), "?")
    chk(pump(lambda: row_of(new) >= 0), "F 이름을 바꾸면 그 줄이 새 이름으로", new)
    # 찾은 뒤 바뀐 파일
    go_big(); tick("a_밝게.jpg"); tick(new)
    with open(d1 / "a_밝게.jpg", "ab") as fh:
        fh.write(b"\0" * 9)
    infos.clear(); click(dlg.btn_del)
    chk("a_밝게.jpg" in disk() and new not in disk() and any("체크를 풀었습니다" in t for t in infos), "F 바뀐 파일은 지우지 않고 알린다", str(infos))
    # 다른 폴더를 연 뒤
    go_big(); tick("a_원본 (1).jpg")
    mw.open_folder(d2); pump(lambda: sum(1 for _ in bt._iter_file_nodes()) == 48)
    infos.clear(); click(dlg.btn_del)
    chk("a_원본 (1).jpg" in disk() and any("목록에 없어" in t for t in infos), "F 책갈피창 목록에 없으면 지우지 않고 알린다", str(infos))

    # ── G ──
    N = 20000
    pool = [ps.hash_of(scene(s, 64, 48)) for s in range(400)]
    rr = np.random.RandomState(3)
    tiles = np.stack([np.frombuffer(t, dtype=np.uint8) for _h, t in pool]).astype(int)
    fake = {}
    for k in range(N):
        t = np.clip(tiles[k % 400].reshape(16, 16, 3) * rr.uniform(.2, 1.3) + np.asarray(Image.fromarray((rr.rand(4, 4, 3) * 255).astype("uint8")).resize((16, 16), 3), int) * rr.uniform(0, 1), 0, 255).astype("uint8")
        fake["C:\\없는자리\\%05d.jpg" % k] = ps.hash_of(Image.fromarray(t)) + (4000, 3000, 1.7e9 + k // 3)
    _ls, _fp2 = ps.list_photos, ps.fingerprint
    ps.list_photos = lambda folder, sub=True, tick=None, *_a: ([(p, 1000 + i, i) for i, p in enumerate(fake)], [])
    ps.fingerprint = lambda p: fake[p]
    gap, last = [0.0], [time.perf_counter()]

    def beat():
        n = time.perf_counter(); gap[0] = max(gap[0], n - last[0]); last[0] = n

    tm = QTimer(); tm.setInterval(10); tm.timeout.connect(beat)
    last[0] = time.perf_counter(); tm.start()
    t0 = time.perf_counter(); dlg.start("C:\\없는자리"); el = time.perf_counter() - t0
    pump(); click(dlg.btn_all)
    dlg.cmb_level.setCurrentIndex(dlg.cmb_level.findData(2)); pump()
    tm.stop()
    chk(dlg.res is not None and dlg.res.total == N and len(dlg.groups) > 100, "G 20,000장 결과", str(dlg.lbl_info.text()))
    chk(gap[0] < 1.0, "G 최장 정지 < 1초", "%.2f" % gap[0])
    print("   20,000장 %.1f초 (지문 흉내 %.1f · 견주기 %.1f) · 최장 정지 %.0f ms · 묶음 %d" % (
        el, dlg.res.times["fingerprint"], dlg.res.times["compare"], gap[0] * 1000, len(dlg.groups)))
    QTimer.singleShot(150, dlg.close)                               # 찾는 도중 닫는다
    t0 = time.perf_counter(); dlg.start("C:\\없는자리"); el = time.perf_counter() - t0
    pump()
    chk(mw.__dict__.get("_photo_similar") is None, "G 찾는 도중 닫아도 멀쩡", "%.1f" % el)
    ps.list_photos, ps.fingerprint = _ls, _fp2
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    for d in (tmp, trash):
        shutil.rmtree(d, ignore_errors=True)
    try:
        from viewer.settings_store import settings_dir
        own = settings_dir()
        if own.name == "polypdf_photo_similar_%d" % os.getpid():      # 이 검사만의 폴더일 때만
            shutil.rmtree(own, ignore_errors=True)
        else:
            print("   설정 폴더를 지우지 않음:", own.name)
    except Exception:
        pass

print("\n" + ("ALL PASS" if not fails else "FAILED: %s" % fails), flush=True)
os._exit(1 if fails else 0)
