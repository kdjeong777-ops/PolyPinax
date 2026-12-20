# -*- coding: utf-8 -*-
"""261211-203·-204: 타이틀 zip 상한·자세히 목록, 세미나 폴더 이름 따라가기(발표 SOT §6.11). 실제 MainWindow(오프스크린).

  L 담기 상한 = 불러오기 상한 — 경계(꼭 맞으면 불러와진다, 하나 넘으면 묶지 않고 알린다), 크기·설정 글도, 거절될 긴 이름은 빼고 나머지는 불러와진다
  D '자세히' — 담지 않는 파일이 먼저, 잘리면 '외 N개'
  F 앱 안 폴더 이름 변경 — 세미나 폴더 자체·상위 폴더·여러 스타일·저장 폴더 안(rel)·사진만 든 폴더, 남의 폴더·이름이 비슷한 폴더는 그대로, 더 새 판은 안 씀
  S 타이틀 저장 폴더 자체·상위 폴더 이름 변경 — 설정과 그 안의 세미나 폴더도(261211-228)
  R 배경이 쓰는 동안 — 메인은 서지 않고, 그사이 읽은 스타일은 새 자리, 그사이 저장한 소리 크기는 남는다
수정 전 코드로 L·D·F 실패."""
import os, sys, time, json, shutil, tempfile, threading
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_title_follow_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "타이틀 따라가기 261220", echo=False, watch_ms=60000)
fails = []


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
        time.sleep(0.01)
    return cond is None


tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_title_follow_"))

mw = None
try:
    import pymupdf
    from PIL import Image
    from viewer import title_styles as TS, title_zip as TZ
    from viewer.widgets import pres_title_zip as PZ
    root, lib = tmp / "타이틀", tmp / "자료실"
    sem, pics, near, inner = lib / "봄" / "세미나", lib / "봄" / "사진", lib / "봄 2" / "세미나", root / "안쪽 자료"
    for d in (sem, pics, near, inner):
        d.mkdir(parents=True)

    def pdf(p):
        d = pymupdf.open(); d.new_page(); d.save(str(p)); d.close()
    for n in range(3):
        pdf(sem / ("%d.pdf" % n))
    pdf(near / "n.pdf"); pdf(inner / "i.pdf")
    Image.new("RGB", (60, 40), (9, 9, 9)).save(pics / "p.png")

    def style(name, seminar, ver=None):
        s = TS.create(root, name)
        Image.new("RGB", (60, 40), (9, 9, 9)).save(s.folder / "a.png")
        s.items = ["a.png"]; s.set_seminar(seminar); s.save()
        if ver:
            raw = json.loads((s.folder / TS.META).read_text(encoding="utf-8")); raw["version"] = ver
            (s.folder / TS.META).write_text(json.dumps(raw), encoding="utf-8")
        return s
    s1, s2, s3 = style("하나", sem), style("둘", sem), style("사진", pics)
    s4, s5, s6 = style("비슷", near), style("안쪽", inner), style("새 판", sem, 9)
    at = lambda s: TS.load(s.folder).seminar()

    # ── L ──
    class Ctl:
        pres, mw = None, None
    warned, boxes = [], []
    PZ._warn = lambda ctl, t: warned.append(t)
    PZ._run = lambda ctl, text, fn: (fn(lambda *_a: None, lambda: False), None)
    PZ.run_modal = lambda box: boxes.append(box)
    keep = (TZ.MAX_FILES, TZ.MAX_BYTES, TZ.MAX_META)
    pl, out = TZ.plan(s1), tmp / "o.zip"

    def both():
        """(담는 쪽이 만들었나, 불러오는 쪽이 받나)."""
        out.unlink(missing_ok=True)
        try:
            TZ.export_zip(s1, pl, out)
        except TZ.ZipRefused as e:
            return "안 만듦 " + e.what, not list(tmp.glob("*.part"))
        except OSError as e:
            return "오류", type(e).__name__
        try:
            TZ.check_zip(out)
        except TZ.ZipRefused as e:
            return "만듦", e.what
        return "만듦", "받음"
    n = len(pl["files"]) + 2
    got = []
    for i, v in ((0, n), (0, n - 1), (1, pl["bytes"]), (1, pl["bytes"] - 1), (2, 100)):
        TZ.MAX_FILES, TZ.MAX_BYTES, TZ.MAX_META = [v if i == k else x for k, x in enumerate(keep)]
        got.append(both())
        del warned[:], boxes[:]
        PZ._plan(Ctl, s1)
        got[-1] += (len(warned), len(boxes))
    TZ.MAX_FILES, TZ.MAX_BYTES, TZ.MAX_META = keep
    ok, no = ("만듦", "받음", 0, 1), ("안 만듦 big", True, 1, 0)
    chk(got == [ok, no, ok, no, no], "L 담는 상한과 불러오는 상한이 같다·담기 전에 알린다", str(got))
    TZ.MAX_FILES = n - 1; del warned[:]
    PZ._plan(Ctl, s1); TZ.MAX_FILES = keep[0]
    chk(warned and "4개" in warned[0] and "최대 3개" in warned[0] and "세미나 폴더" in warned[0], "L 수·상한을 알린다", str(warned))
    long = "긴" * 238 + ".pdf"
    made = True
    try:
        shutil.copy("\\\\?\\" + str(sem / "0.pdf"), "\\\\?\\" + str(sem / long))
    except OSError:
        made = False
        print("SKIP - 긴 이름을 만들 수 없는 드라이브")
    if made:
        pl = TZ.plan(s1)
        chk(both() == ("만듦", "받음") and (long, "name") in pl["skipped"] and pl["seminar"] == 3, "L 긴 이름 하나 때문에 통째로 거절되지 않는다", str(both()))
        os.unlink("\\\\?\\" + str(sem / long))

    # ── D ──
    pl = {"files": [("", "style/f%05d.png" % i, 1) for i in range(2500)], "style": 2500, "seminar": None, "bytes": 1, "missing": False,
          "skipped": [("빠짐%d.exe" % i, "type") for i in range(7)]}
    _p, TZ.plan = TZ.plan, lambda *a, **k: pl
    del boxes[:]
    PZ._plan(Ctl, s1)
    d = boxes[0].detailedText().split("\n")
    chk(d[0] == "담지 않는 파일" and d[1:8] == ["  빠짐%d.exe" % i for i in range(7)] and d[-1] == "  외 507개" and len(d) < 2010, "D 담지 않는 파일이 먼저·외 N개", str((d[:3], d[-2:], len(d))))
    pl["skipped"] = [("빠짐%d.exe" % i, "type") for i in range(3000)]; del boxes[:]
    PZ._plan(Ctl, s1)
    d = boxes[0].detailedText().split("\n")
    chk("  외 1000개" in d and d[-1] == "  외 2500개" and len(d) < 2010, "D 둘 다 잘리면 둘 다 적는다", str(d[-4:]))
    pl["skipped"], pl["files"] = [], pl["files"][:3]; del boxes[:]
    PZ._plan(Ctl, s1)
    chk(boxes[0].detailedText().split("\n") == ["담는 파일", "  f00000.png", "  f00001.png", "  f00002.png"], "D 짧으면 그대로")
    TZ.plan = _p

    # ── F ──
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw._prefs["presentation_title_dir"] = str(root)
    mw.resize(1200, 700); mw.show(); pump(timeout=0.4)
    mw.open_folder(lib); pump(lambda: len(mw.bookmark_tree.all_file_paths() or []) >= 4, 5)
    bt = mw.bookmark_tree

    def rename(folder, name):
        QInputDialog.getText = staticmethod(lambda *a, **k: (name, True))
        bt._rename_folder(Path(folder))
        pump(lambda: not any(t.name == "title-follow" for t in threading.enumerate()), 5)
        return Path(folder).with_name(name)
    newer = (s6.folder / TS.META).read_bytes()
    b = [(s.folder / TS.META).read_bytes() for s in (s4, s5)]
    sem2 = rename(sem, "세미나 새 이름")
    chk(sem2.is_dir() and at(s1) == sem2 and at(s2) == sem2, "F 이름을 바꾸면 따라간다(스타일 둘)", str((at(s1), at(s2))))
    chk(at(s3) == pics and [(s.folder / TS.META).read_bytes() for s in (s4, s5)] == b, "F 다른 폴더를 쓰는 스타일은 다시 쓰지도 않는다")
    pics2 = rename(pics, "사진 새 이름")
    chk(at(s3) == pics2, "F 사진만 든 폴더도", str(at(s3)))
    up = rename(lib / "봄", "여름")
    chk([at(s) for s in (s1, s2, s3)] == [up / sem2.name] * 2 + [up / pics2.name], "F 상위 폴더 이름", str([at(s) for s in (s1, s2, s3)]))
    chk(at(s4) == near and near.is_dir(), "F 이름이 비슷한 옆 폴더는 그대로", str(at(s4)))
    in2 = rename(inner, "안쪽 새 이름")
    chk(at(s5) == in2 and TS.load(s5.folder).raw["seminar"] == {"rel": "안쪽 새 이름"}, "F 저장 폴더 안은 rel 그대로", str(TS.load(s5.folder).raw.get("seminar")))
    chk((s6.folder / TS.META).read_bytes() == newer, "F 더 새 판은 쓰지 않는다")
    chk(not [p for p in root.rglob("*.part")], "F 임시 파일이 남지 않는다")
    rename(up / sem2.name, "마지막"); rename(up / "마지막", sem2.name)
    chk(at(s1) == up / sem2.name, "F 바꿨다 되돌려도 맞다", str(at(s1)))
    cards, s7 = tmp / "명함", None                             # 명함 폴더 이전(폴더를 옮기는 다른 길)
    cards.mkdir(); Image.new("RGB", (60, 40), (9, 9, 9)).save(cards / "가짜.png")
    s7 = style("명함", cards)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = QMessageBox.warning = staticmethod(lambda *a, **k: None)
    to = mw._bizcard_relocate(str(cards), str(tmp / "명함 새 자리"))
    pump(lambda: not any(t.name == "title-follow" for t in threading.enumerate()), 5)
    chk(to and (Path(to) / "가짜.png").is_file() and at(s7) == Path(to), "F 명함 폴더 이전도", str((to, at(s7))))
    os.rename(near, near.with_name("밖에서")); pump(timeout=0.2)
    chk(at(s4) == near, "F 앱 밖에서 바꾼 것은 종전대로")

    # ── S ── 타이틀 저장 폴더 자체·상위 폴더(261211-228) — 본 창의 따라가기 길(폴더 이름 변경 신호)로
    box, tdir = lib / "타이틀 상자", lib / "타이틀 상자" / "내 타이틀"
    box.mkdir()
    shutil.copytree(root, tdir)
    inner2 = tdir / "자료"; inner2.mkdir(); pdf(inner2 / "x.pdf")
    y = TS.load(tdir / "하나"); y.raw["seminar"] = {"path": str(inner2)}; y.save()       # 절대 경로로 저장 폴더 안을 가리키는 스타일
    mw._prefs["presentation_title_dir"] = str(tdir)
    mw._prefs["presentation_title_pick"] = {"style": "하나", "item": "a.png"}
    ctl = mw._title_main
    saved, _sn = [], mw._save_settings_now
    mw._save_settings_now = lambda *a, **k: saved.append(mw._prefs["presentation_title_dir"])
    t2 = rename(tdir, "내 타이틀 새")
    st = ctl.style()
    chk(ctl.root() == t2 and st is not None and st.name == "하나" and saved == [str(t2)], "S 저장 폴더 이름을 바꿔도 스타일을 찾는다(설정 저장)", str((ctl.root(), saved)))
    chk(st is not None and st.seminar() == t2 / "자료", "S 그 안을 가리키던 세미나 폴더도", str(st and st.seminar()))
    b2 = rename(box, "상자 새")
    st = ctl.style()
    chk(ctl.root() == b2 / t2.name and st is not None and st.seminar() == b2 / t2.name / "자료", "S 상위 폴더 이름도", str((ctl.root(), st and st.seminar())))
    n = len(saved); rename(up / pics2.name, "관계없는 이름")
    chk(ctl.root() == b2 / t2.name and len(saved) == n, "S 관계없는 폴더면 그대로", str((ctl.root(), saved)))
    _dr, home = TS.default_root, lib / "PolyPinax Titles"
    shutil.copytree(b2 / t2.name, home); TS.default_root = lambda: home                  # 처음 자리(빈 값)
    mw._prefs["presentation_title_dir"] = ""
    h2 = rename(home, "옮긴 처음 자리")
    chk(ctl.root() == h2 and ctl.style() is not None, "S 처음 자리를 바꿔도", str(ctl.root()))
    TS.default_root = _dr
    mw._save_settings_now = _sn
    mw._prefs["presentation_title_dir"] = str(root)

    # ── R ──
    if hasattr(TS, "follow_folders"):
        _names, gate, where = TS.names, threading.Event(), []
        TS.names = lambda r: (where.append(threading.current_thread() is threading.main_thread()), gate.wait(5), _names(r))[2]
        t0 = time.monotonic()
        bt.folderRelocated.emit(str(up / sem2.name), str(up / "옮긴 곳"))
        dt = time.monotonic() - t0
        pump(lambda: where, 3)
        x = TS.load(s1.folder)
        chk(dt < 0.3 and where == [False] and x.seminar() == up / "옮긴 곳", "R 쓰기는 배경·그동안 읽어도 새 자리", str((dt, where, x.seminar())))
        _sv, once = TS.Style.save, []

        def save(self, only_if=None):                          # 배경이 읽은 뒤 쓰기 직전에 메인이 소리 크기를 저장
            if only_if is not None and self.name == "둘" and not once:
                once.append(1)
                y = TS.load(self.folder); y.set_volume(level=33); _sv(y)
            return _sv(self, only_if)
        TS.Style.save = save
        gate.set(); pump(lambda: not TS._MOVED and not any(t.name == "title-follow" for t in threading.enumerate()), 5)
        TS.Style.save, TS.names = _sv, _names
        raw = json.loads((s2.folder / TS.META).read_text(encoding="utf-8"))
        chk(once and raw["volume"]["level"] == 33 and Path(raw["seminar"]["path"]) == up / "옮긴 곳", "R 그사이 저장한 값은 남고 새 자리도 적힌다", str(raw))
    else:
        chk(False, "R 따라가는 길이 없다")
except Exception:
    import traceback
    traceback.print_exc(); fails.append("예외")
finally:
    try:
        if mw is not None:
            mw.close(); pump(timeout=0.2)
    except Exception:
        pass
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if fails else 0)
