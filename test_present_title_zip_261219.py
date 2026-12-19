# -*- coding: utf-8 -*-
"""261211-194: 타이틀 zip 저장·메일·불러오기(발표 SOT §6.11). 실제 MainWindow 메뉴(오프스크린).

  P 담을 것 — 쓰는 자료·음악·세미나 폴더(하위 폴더도), 숨김·사이드카·실행 파일·`_원본` 은 빼고 알린다
  Z zip 에 이 PC 의 경로가 없다, 취소하면 아무것도 남지 않는다, 다 쓴 뒤에만 그 이름
  I 다른 저장 폴더에 풀기 — 이름·쪽·남은 시간·음악 그대로, 세미나 폴더가 푼 자리를 가리킴, 같은 이름·바꾸기(스타일이 아닌 폴더는 안 건드림)
  X 나쁜 zip — 폴더 밖 이름·드라이브·예약 이름·같은 이름 둘·실행 파일·더 새 판·다른 zip·깨진 zip, 남는 것 없음
  U 메뉴 — 확인 창의 수·크기, USB 먼저, 메일은 쓰기 창과 폴더만, 불러오면 그 스타일이 골라지고 띄우면 책갈피창에 세미나 파일"""
import os, sys, time, json, shutil, tempfile, zipfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_title_zip_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "타이틀 zip 261219", echo=False, watch_ms=0)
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


tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_title_zip_"))
try:
    import pymupdf
    from PIL import Image
    from viewer import title_styles as TS, title_zip as TZ
    src, root, sem, usb, away = (tmp / n for n in ("원본", "타이틀", "세미나 자료", "usb", "다른 컴퓨터"))
    for d in (src, sem / "둘째 날", sem / "_원본", usb):
        d.mkdir(parents=True)

    def pdf(p, n=3):
        d = pymupdf.open()
        for _ in range(n):
            d.new_page()
        d.save(str(p)); d.close()
    pdf(src / "안내.pdf"); Image.new("RGB", (400, 200), (9, 9, 9)).save(src / "휴식.png"); (src / "음악.mp3").write_bytes(b"ID3" + b"\0" * 3000)
    st = TS.create(root, "가을 세미나 v1.2")
    TS.import_files(st.folder, [src / "안내.pdf", src / "휴식.png", src / "음악.mp3"])
    st.items, st.music = ["안내.pdf", "휴식.png"], "음악.mp3"
    st.set_label("안내.pdf", "첫 화면"); st.set_pages("안내.pdf", [2, 3]); st.set_timer(mode="minutes", minutes=15)
    pdf(sem / "2 발표.pdf", 2); pdf(sem / "둘째 날" / "1 발표.pdf", 2); pdf(sem / "_원본" / "2 발표.pdf", 2)
    (sem / "순서.docx").write_bytes(b"PK doc"); (sem / "설치.exe").write_bytes(b"MZ"); (sem / "2 발표.polypdf.json").write_text("{}")
    (sem / "숨김.pdf").write_bytes(b"x")
    import ctypes
    ctypes.windll.kernel32.SetFileAttributesW(str(sem / "숨김.pdf"), 2)
    st.set_seminar(sem); st.save()

    # ── P ──
    pl = TZ.plan(st)
    arcs = sorted(a for _s, a, _n in pl["files"])
    chk(arcs == sorted(["style/안내.pdf", "style/휴식.png", "style/음악.mp3", "seminar/2 발표.pdf", "seminar/순서.docx", "seminar/둘째 날/1 발표.pdf"])
        and pl["style"] == 3 and pl["seminar"] == 3, "P 담을 파일", str(arcs))
    chk(sorted(pl["skipped"]) == sorted([("2 발표.polypdf.json", "type"), ("설치.exe", "type"), ("숨김.pdf", "hidden")]), "P 빼는 파일과 까닭", str(pl["skipped"]))

    # ── Z ──
    z1 = usb / "가을.zip"
    seen = []
    n = TZ.export_zip(st, pl, z1, lambda d, t: seen.append((d, t)))
    with zipfile.ZipFile(z1) as z:
        blob = z.read("style/style.json").decode("utf-8") + z.read("manifest.json").decode("utf-8")
        bad = z.testzip()
    chk(n == z1.stat().st_size and bad is None and seen[-1][0] == seen[-1][1], "Z 쓰기·진행")
    chk(str(tmp).split(os.sep)[-1] not in blob and "세미나 자료" not in blob and ":\\\\" not in blob, "Z 이 PC 의 경로가 없다", blob)
    try:
        TZ.export_zip(st, pl, usb / "취소.zip", cancelled=lambda: True); chk(False, "Z 취소")
    except TS.Cancelled:
        chk(sorted(os.listdir(usb)) == ["가을.zip"], "Z 취소하면 남는 것이 없다", str(os.listdir(usb)))

    # ── I ──
    g = TZ.import_zip(z1, away, "가을 세미나 v1.2")
    chk(g.items == ["안내.pdf", "휴식.png"] and g.label("안내.pdf") == "첫 화면" and g.pages("안내.pdf") == [2, 3] and g.music_path() is not None
        and g.timer()["mode"] == "minutes" and g.timer()["minutes"] == 15, "I 이름·쪽·시간·음악 그대로")
    s2 = g.seminar()
    chk(s2 == away / "가을 세미나 v1.2 세미나" and (s2 / "둘째 날" / "1 발표.pdf").is_file() and (s2 / "2 발표.pdf").read_bytes() == (sem / "2 발표.pdf").read_bytes(),
        "I 세미나 폴더가 푼 자리를 가리킨다", str(s2))
    chk(TS.names(away) == ["가을 세미나 v1.2"] and sorted(os.listdir(away)) == ["가을 세미나 v1.2", "가을 세미나 v1.2 세미나"], "I 임시 폴더가 남지 않는다", str(os.listdir(away)))
    try:
        TZ.import_zip(z1, away, "가을 세미나 v1.2"); chk(False, "I 같은 이름")
    except FileExistsError:
        chk(True, "I 같은 이름이면 거절")
    chk(TZ.free_dir(away, "가을 세미나 v1.2") == "가을 세미나 v1.2 (2)", "I 새 이름(점이 든 이름도)")
    trashed = []
    TS.trash, keep = (lambda ps: (trashed.extend(Path(p) for p in ps), [shutil.rmtree(p) for p in ps])), TS.trash
    TZ.import_zip(z1, away, "가을 세미나 v1.2", replace=True)
    chk(trashed == [away / "가을 세미나 v1.2"] and len(TS.names(away)) == 1, "I 바꾸기 — 있던 것은 휴지통", str(trashed))
    (away / "내 폴더").mkdir(); (away / "내 폴더" / "중요.txt").write_text("x")
    try:
        TZ.import_zip(z1, away, "내 폴더", replace=True); chk(False, "I 남의 폴더")
    except FileExistsError:
        chk((away / "내 폴더" / "중요.txt").is_file() and len(trashed) == 1, "I 스타일이 아닌 폴더는 바꾸지 않는다")
    TS.trash = keep

    # ── X ──
    man = {"kind": TZ.KIND, "version": 1, "name": "나쁜 것", "seminar": True}
    sty = {"kind": TS.KIND, "version": 1, "items": [{"file": "a.png"}], "music": None, "seminar": {"path": "\\\\host\\share"}}

    def make(files, man=man, sty=sty):
        p = tmp / "나쁜.zip"
        with zipfile.ZipFile(p, "w") as z:
            if man is not None:
                z.writestr("manifest.json", json.dumps(man))
            z.writestr("style/style.json", json.dumps(sty))
            for n in files:
                z.writestr(n if isinstance(n, zipfile.ZipInfo) else zipfile.ZipInfo(n), b"data")
        return p

    def refused(p):
        x = tmp / "x"
        try:
            TZ.import_zip(p, x, "나쁜 것")
        except TZ.ZipRefused as e:
            r = e.what
        else:
            r = "들어감"
        left = os.listdir(x) if x.is_dir() else []
        shutil.rmtree(x, ignore_errors=True)
        return r if not left else "%s 남음 %s" % (r, left)
    got = {}
    import warnings
    warnings.simplefilter("ignore")
    for n in ("seminar/../../밖.pdf", "seminar/C:/밖.pdf", "/밖.pdf", "seminar/con.pdf", "seminar/a.pdf:x.pdf", "seminar/점 ./a.pdf", "style/하위/a.png", "다른/a.pdf", "seminar//a.pdf"):
        got[n] = refused(make([n]))
    chk(set(got.values()) == {"bad"}, "X 폴더 밖·이상한 이름", str(got))
    chk(refused(make(["seminar/a.pdf", "seminar/A.pdf"])) == "bad", "X 같은 이름 둘")
    chk([refused(make([], dict(man, version=2))), refused(make([], man, dict(sty, version=2)))] == ["newer", "newer"], "X 더 새 판")
    (tmp / "깨짐.zip").write_bytes(b"PK\3\4 not zip")
    plain = tmp / "그냥.zip"
    with zipfile.ZipFile(plain, "w") as z:
        z.writestr("a.txt", "x")
    chk([refused(make([], None)), refused(tmp / "깨짐.zip"), refused(plain)] == ["bad"] * 3, "X 타이틀 zip 이 아니다")
    torn = tmp / "잘림.zip"
    raw = bytearray(z1.read_bytes()); k = raw.find(b"ID3"); raw[k + 10:k + 20] = b"\xff" * 10; torn.write_bytes(raw)
    chk(refused(torn) == "bad", "X 내용이 깨진 zip 은 남기지 않고 거절", "")
    p = make(["style/a.png", "seminar/설치.exe", "seminar/b.bat", "seminar/좋음.pdf"])
    g = TZ.import_zip(p, tmp / "y", "나쁜 것")
    chk(TZ.check_zip(p)["skipped"] == 2 and sorted(x.name for x in g.seminar().rglob("*")) == ["좋음.pdf"], "X 실행 파일은 풀지 않는다")
    chk(g.seminar() == tmp / "y" / "나쁜 것 세미나", "X zip 속 세미나 경로(네트워크 자리)는 쓰지 않는다", str(g.seminar()))
    du, TZ.shutil.disk_usage = shutil.disk_usage, lambda _p: type("U", (), {"free": 10})()
    r = refused(p); TZ.shutil.disk_usage = du
    chk(r == "space", "X 빈 자리가 모자라면 풀기 전에", r)

    # ── U ──
    from viewer.app import MainWindow
    from viewer.widgets import pres_title_zip as PZ
    mw = MainWindow()
    mw._prefs["presentation_title_dir"] = str(root)
    mw._prefs["open_edit_mode"] = False
    mw.resize(1300, 800); mw.show(); pump(timeout=0.8)
    menu = mw._view_acts["title"].menu()
    boxes, clicks, files, opened, shown = [], [], {}, [], []

    def fake_modal(box):
        boxes.append(box)
        if clicks:
            want = clicks.pop(0)
            b = next((b for b in box.buttons() if want in b.text()), None)
            if b is None:
                fails.append("단추 없음: %s in %s" % (want, [x.text() for x in box.buttons()]))
            box._got = b
        else:
            box._got = None
        box.clickedButton = lambda box=box: box._got
        return 0
    PZ.run_modal = fake_modal
    TZ.removable_drives = lambda: [str(usb) + os.sep]
    QFileDialog.getSaveFileName = staticmethod(lambda par, t, d, f: (files.setdefault("save", d), f))
    QFileDialog.getOpenFileName = staticmethod(lambda par, t, d, f: (files.__setitem__("opendir", d), (str(files["open"]), f))[1])
    PZ.QDesktopServices.openUrl = staticmethod(lambda u: opened.append(bytes(u.toEncoded()).decode()) or True)
    PZ._reveal = lambda p: shown.append(str(p))

    def click(name):
        menu.aboutToShow.emit()
        from PyQt6.QtWidgets import QMenu
        a = next(a for a in menu.findChild(QMenu, "pres_title_zip").actions() if a.objectName() == name)
        a.trigger()
        pump(lambda: mw.__dict__.get("_title_zip_busy") is True, 2)
        pump(lambda: not mw.__dict__.get("_title_zip_busy"), 20)
    clicks[:] = ["묶기", "닫기"]
    click("title_zip_save")
    info = boxes[0].informativeText()
    chk("타이틀 자료: 3개" in info and "세미나 폴더의 파일: 3개" in info and "담지 않는 파일: 3개" in info and "설치.exe" in boxes[0].detailedText()
        and "1 발표.pdf" in boxes[0].detailedText(), "U 담기 전 수·크기·목록", info)
    chk(files["save"].startswith(str(usb)) and Path(files["save"]).name == "가을 세미나 v1.2.zip" and Path(files["save"]).is_file(), "U USB 를 먼저, 스타일 이름으로", files.get("save"))
    files.pop("save"); boxes.clear(); clicks[:] = ["취소"]
    click("title_zip_save")
    chk("save" not in files and len(boxes) == 1, "U 확인에서 그만두면 묶지 않는다")
    boxes.clear(); clicks[:] = ["묶기", "메일 쓰기"]
    click("title_zip_mail")
    mz = root / "_zip" / "가을 세미나 v1.2.zip"
    chk(mz.is_file() and shown == [str(mz)] and len(opened) == 1 and opened[0].startswith("mailto:?subject=") and "attach" not in opened[0].lower(), "U 메일 — 쓰기 창과 zip 폴더", str((opened, shown)))
    chk("20MB" not in boxes[1].informativeText(), "U 작으면 크기 경고 없음")
    TZ.MAIL_LIMIT = 10; boxes.clear(); clicks[:] = ["묶기", "닫기"]; opened.clear(); shown.clear()
    click("title_zip_mail")
    chk("20MB" in boxes[1].informativeText() and not opened and not shown, "U 크면 알린다·닫으면 열지 않는다")
    mw._prefs["presentation_title_dir"] = str(tmp / "새 저장 폴더")
    menu.aboutToShow.emit()
    from PyQt6.QtWidgets import QMenu
    chk([a.isEnabled() for a in menu.findChild(QMenu, "pres_title_zip").actions()] == [False, False, True], "U 스타일이 없으면 불러오기만")
    files["open"] = z1; boxes.clear(); clicks[:] = ["불러오기", "바로 띄우기"]
    click("title_zip_load")
    tv = mw._title_main
    pump(lambda: tv.window() is not None and tv.window()._covers.cover is not None, 5)
    want = tmp / "새 저장 폴더" / "가을 세미나 v1.2 세미나"
    pump(lambda: mw.bookmark_tree._root_dir == want, 5); pump(timeout=0.4)
    chk(files["opendir"].startswith(str(usb)) and tv.style().name == "가을 세미나 v1.2" and tv.window() is not None and tv.window()._covers.cover is not None, "U 불러와 바로 띄움")
    chk(mw.bookmark_tree._root_dir == want and sorted(Path(f).name for f in mw.bookmark_tree.ordered_pdf_files()) == ["1 발표.pdf", "2 발표.pdf"], "U 책갈피창에 푼 세미나 파일",
        str(mw.bookmark_tree._root_dir))
    tv.show_title(); pump(timeout=0.4)
    boxes.clear(); clicks[:] = ["(2)", "닫기"]
    click("title_zip_load")
    chk("같은 이름" in boxes[0].informativeText() and tv.style().name == "가을 세미나 v1.2 (2)", "U 같은 이름 — 새 이름으로", tv.style().name)
    warned = []
    PZ._warn = lambda ctl, t: warned.append(t)
    files["open"] = plain; boxes.clear()
    click("title_zip_load")
    chk(warned and "타이틀 zip 이 아니" in warned[0] and not boxes, "U 다른 zip 은 알리고 끝", str(warned))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if fails else 0)
