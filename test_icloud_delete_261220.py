# -*- coding: utf-8 -*-
"""iCloud 사진 지우기 경고와 'PC 공간만 비우기' (사진 보기 SOT §4.25.2, 261211-222).

★ 실제 iCloud 폴더·실제 비우기는 쓰지 않는다 — 시험 폴더를 동기화 루트로 치고, Cloud Files API 는 같은 꼴의 흉내(`Fake`)로.
A. 알아보기 — 등록된 iCloud 사진 루트 안만(공유 앨범·Drive·OneDrive·이름만 같은 폴더·끈 루트는 아님), 못 읽으면 빈 답
B. 비우기 — 동기화 안 됨·고친 바이트·자리표시 아님·알 수 없음은 절대 비우지 않음, 여는 사이에 바뀌어도, 고정 풀기·실패하면 되돌림, 쓰는 중이면 다시
C. 진짜 API 로 보통 파일 — 비우지 않고 내용 그대로
D. 책갈피창 실제 Del 키·실제 단추 — 경고 글·장수·기본 [취소], Enter·Esc 로 지우지 않음, [PC 공간만 비우기] 는 파일·줄 그대로, [iCloud 에서도 지우기]
E. Shift+Del 도 같은 창 · iCloud 가 아니면 종전 창 · 라이브 포토 짝 · 일은 배경 스레드
F. 비슷한 사진 찾기 — 비운 묶음은 미처리 그대로, 다시 찾아도 열지 않고 묶음이 남는다
수정 전 코드로는 D·E·F 가 실패한다(경고 창이 없다).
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
QCoreApplication.setApplicationName("polypdf_icloud_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "iCloud 지우기", echo=False, dialogs=False)   # 확인 창을 실제로 띄워 누른다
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


tmp = Path(tempfile.mkdtemp(prefix="polypdf_icloud_"))
trash = Path(tempfile.mkdtemp(prefix="polypdf_icloud_trash_"))
root = tmp / "iCloud Photos" / "Photos"
plain = tmp / "plain"
root.mkdir(parents=True); plain.mkdir()

try:
    from viewer import icloud_photos as ic
except ImportError:
    ic = None


class Fake:
    """Cloud Files API 흉내 — 파일마다 {sync, modified, on_disk, pin}. 없는 파일 = 자리표시가 아님."""

    def __init__(self):
        self.st, self.calls, self.main, self.on_open, self.busy = {}, [], [], None, 0
        self.fail_dehydrate = 0

    def add(self, p, sync=1, modified=0, on_disk=None, pin=0):
        self.st[str(p)] = dict(sync=sync, modified=modified, on_disk=os.path.getsize(p) if on_disk is None else on_disk, pin=pin)

    def look(self, p):
        self.main.append(threading.current_thread() is threading.main_thread())
        if str(p) not in self.st:
            raise ic.CloudError(0x80070178)
        return dict(self.st[str(p)])

    def open(self, p):
        if self.busy > 0:
            self.busy -= 1
            raise ic.CloudError(0x80070020)
        if self.on_open:
            self.on_open(str(p))
        self.calls.append(("open", str(p)))
        return str(p)

    def info(self, h):
        return dict(self.st[h])

    def set_pin(self, h, v):
        self.calls.append(("pin", v)); self.st[h]["pin"] = v

    def dehydrate(self, h):
        if self.fail_dehydrate:
            raise ic.CloudError(self.fail_dehydrate)
        self.calls.append(("dehydrate", h)); self.st[h]["on_disk"] = 0

    def close(self, h):
        self.calls.append(("close", h))

    def is_root(self, p):
        return not str(p).endswith("off")


def jpg(p, seed):
    import numpy as np
    r = np.random.RandomState(seed)
    Image.fromarray((r.rand(6, 8, 3) * 255).astype("uint8")).resize((360, 270), Image.Resampling.BICUBIC).save(p, quality=90)
    return p


fake = Fake()
try:
    if ic is not None:
        # ── A ──
        tree = {"iCloudPhotos!S!Personal": [str(root)], "iCloudPhotos!S2!Personal": [str(tmp / "off")], "ApplePhotoStreams!S!Shared": [str(tmp / "shared")],
                "iCloudDrive!S!Personal": [str(tmp / "drive")], "OneDrive!S!Personal": [str(tmp / "one")], "iCloudPhotos!S3!Personal": None}

        class K:
            def __init__(self, v): self.v = v
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def okey(base, sub):
            if base == "HKLM":
                return K(tree)
            v = tree[sub.split("\\")[0]]
            if v is None:
                raise OSError("no")
            return K(v)
        wr = types.SimpleNamespace(HKEY_LOCAL_MACHINE="HKLM", OpenKey=okey, QueryInfoKey=lambda k: (len(k.v), len(k.v)),
                                   EnumKey=lambda k, i: list(k.v)[i], EnumValue=lambda k, i: ("S", k.v[i], 1))
        real_wr = sys.modules.get("winreg")
        ic._api_box["api"] = fake
        sys.modules["winreg"] = wr
        chk(ic.roots() == [str(root)], "A 등록된 iCloud 사진 루트만 — 공유 앨범·Drive·OneDrive·꺼진 루트 아님", ic.roots())
        inside, out = str(root / "a.jpg"), str(plain / "a.jpg")
        got = ic.pick([out, inside.upper(), str(tmp / "iCloud Photos" / "Photos2" / "a.jpg"), str(tmp / "shared" / "a.jpg")])
        chk(got == [inside.upper()], "A 루트 안만(대소문자 무시, 이름이 이어지는 옆 폴더 아님)", got)
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(root), str(tmp / "link"))
            chk(ic.pick([str(tmp / "link" / "a.jpg")]) == [str(tmp / "link" / "a.jpg")], "A 연결 지점으로 들어온 길도 알아본다")
            os.rmdir(tmp / "link")
        wr.OpenKey = lambda *a: (_ for _ in ()).throw(OSError("denied"))
        chk(ic.roots() == [] and ic.pick([inside]) == [], "A 레지스트리를 못 읽으면 빈 답(종전 동작)")
        wr.OpenKey = okey
        wr.EnumKey = lambda k, i: (time.sleep(3), list(k.v)[i])[1]
        t = time.monotonic(); ic.pick([inside]); t = time.monotonic() - t
        chk(t < 1.0, "A 알아보기가 느려도 메인은 1초 안에", t)
        if real_wr is not None:
            sys.modules["winreg"] = real_wr

        # ── B ──
        f = jpg(root / "b.jpg", 1); body = f.read_bytes()
        ic.BUSY_STEP_S = 0.01
        def one(**kw):
            fake.calls.clear(); fake.st.clear()
            if kw.pop("known", True):
                fake.add(f, **kw)
            return ic.free(f)
        deh = lambda: any(c[0] == "dehydrate" for c in fake.calls)
        chk(one() == (ic.FREED, len(body)) and deh(), "B 동기화된 파일은 비운다(크기 셈)")
        chk(one(sync=0)[0] == ic.NOT_SYNCED and not fake.calls, "B ★ 동기화 안 됨 — 열지도 비우지도 않는다", fake.calls)
        chk(one(modified=1)[0] == ic.NOT_SYNCED and not deh(), "B ★ 고친 바이트가 있으면 비우지 않는다")
        chk(one(known=False)[0] == ic.NOT_CLOUD and not fake.calls, "B ★ iCloud 가 맡은 파일이 아니면(아직 올라가지 않음) 비우지 않는다")
        chk(one(on_disk=0)[0] == ic.ALREADY and not deh(), "B 이미 클라우드 전용이면 셈만")
        fake.on_open = lambda p: fake.st[p].update(sync=0)
        chk(one()[0] == ic.NOT_SYNCED and not deh() and fake.calls[-1][0] == "close", "B ★ 여는 사이에 고쳐졌으면 비우지 않고 놓는다", fake.calls)
        fake.on_open = None
        chk(one(pin=1)[0] == ic.FREED and ("pin", 2) in fake.calls, "B '항상 유지' 고정은 풀고 비운다")
        fake.fail_dehydrate = 0x80070179
        chk(one(pin=1)[0] == ic.NOT_SYNCED and fake.st[str(f)]["pin"] == 1, "B Windows 가 거부하면 고정을 되돌리고 까닭", fake.st)
        fake.fail_dehydrate = 0x80004005
        chk(one()[0] == ic.FAILED, "B 모르는 오류 — 비우지 못함")
        fake.fail_dehydrate = 0
        fake.busy = 3
        chk(one()[0] == ic.FREED, "B 잠깐 쓰는 중이면 기다렸다 다시")
        fake.busy, ic.BUSY_WAIT_S = 9999, 0.1
        chk(one()[0] == ic.BUSY and not deh(), "B 끝내 쓰는 중이면 건너뛴다")
        fake.busy = 0
        ic._api_box["api"] = None
        chk(ic.free(f)[0] == ic.NOT_CLOUD, "B API 가 없는 Windows 면 비우지 않는다")

        # ── C ──
        if os.name == "nt":
            ic._api_box.clear()
            chk(ic._api() is not None and ic.free(f)[0] == ic.NOT_CLOUD and f.read_bytes() == body, "C 진짜 API — 보통 파일은 비우지 않고 내용 그대로", ic.free(f))
        f.unlink()
        ic._api_box["api"] = fake
        ic.roots = lambda: [str(root)]
    fake.st.clear(); fake.main.clear()

    # ── D·E ── 실제 창
    import test_fixtures as _fx
    _fx.autotag_off()
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda p: shutil.move(p, str(trash / ("%d_%s" % (time.monotonic_ns(), Path(p).name)))))
    sub = root
    for i in range(1, 5):
        jpg(sub / ("%d.jpg" % i), i)
    (sub / "4.MOV").write_bytes(b"mov" * 50)                        # 라이브 포토 짝
    for p in sub.iterdir():
        fake.add(p)
    for i in range(1, 3):
        jpg(plain / ("p%d.jpg" % i), 10 + i)
    said, olds = [], []
    QMessageBox.information = staticmethod(lambda par, ti, tx, *a, **k: said.append((str(ti), str(tx))))
    old_ans = {"v": QMessageBox.StandardButton.No}
    QMessageBox.question = staticmethod(lambda par, ti, tx, *a, **k: (olds.append(str(tx)), old_ans["v"])[1])
    QMessageBox.warning = staticmethod(lambda par, ti, tx, *a, **k: (olds.append(str(tx)), old_ans["v"])[1])

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._set_photo_mode(True) if hasattr(mw, "_set_photo_mode") else mw.set_photo_mode(True)
    mw.open_folder(tmp)
    nodes = lambda: {Path(str(it.data(0, bt.DATA_FILE))).name: it for it in bt._iter_file_nodes()}
    chk(pump(lambda: {"1.jpg", "p1.jpg"} <= set(nodes())), "준비 — 사진 목록", list(nodes()))
    if not bt.is_edit_mode():
        bt.btn_edit.setChecked(True); pump()
    box = {}

    def answer(how):
        """뜬 확인 창을 실제로 누른다 — 단추 글 일부 또는 키."""
        box.clear(); olds.clear(); said.clear()

        def hit(k=0):
            w = app.activeModalWidget()
            if w is None or w.objectName() != "icloudDeleteAsk":
                if k < 200 and not olds:
                    QTimer.singleShot(20, lambda: hit(k + 1))
                return
            box.update(text=w.text(), title=w.windowTitle(), default=w.defaultButton().text() if w.defaultButton() else "", buttons=[b.text() for b in w.buttons()])
            if isinstance(how, str):
                b = next((b for b in w.buttons() if how in b.text()), None)
                QTest.mouseClick(b, Qt.MouseButton.LeftButton) if b is not None else w.reject()
            else:
                QTest.keyClick(w, how)
        QTimer.singleShot(20, hit)

    def press(names, how, shift=False):
        bt.tree.clearSelection()
        for n in names:
            nodes()[n].setSelected(True)
        bt.tree.setFocus()
        answer(how)
        QTest.keyClick(bt.tree, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier)
        pump(rest=0.4)

    for how, nm in ((Qt.Key.Key_Return, "Enter"), (Qt.Key.Key_Escape, "Esc"), ("취소", "[취소]")):
        press(["1.jpg"], how)
        chk(bool(box) and (sub / "1.jpg").exists() and not said, "D %s 로는 지우지도 비우지도 않는다" % nm, (box, olds, said))
    chk("아이폰과 iCloud 에서도 지워집니다" in box.get("text", "") and "30일" in box.get("text", "") and "최근 삭제된 항목" in box.get("text", ""), "D 경고 글", box)
    chk(box.get("default") == "취소" and len(box.get("buttons", [])) == 3, "D 기본 단추는 [취소], 단추 셋", box)
    press(["1.jpg", "2.jpg", "p1.jpg"], "PC 공간만")
    t = box.get("text", "")
    chk("2개는 iCloud" in t and "나머지 1개" in t, "D 섞이면 각각 몇 개인지", t)
    chk(all((d / n).exists() for d, n in ((sub, "1.jpg"), (sub, "2.jpg"), (plain, "p1.jpg"))) and {"1.jpg", "2.jpg", "p1.jpg"} <= set(nodes()), "D 비워도 파일과 줄은 그대로")
    chk(fake.st.get(str(sub / "1.jpg"), {}).get("on_disk") == 0 and str(plain / "p1.jpg") not in str(fake.calls), "D iCloud 사진만 비운다", fake.calls)
    chk(len(said) == 1 and "2개를 비워" in said[0][1], "D 결과 창 — 비운 수·크기", said)
    chk(bool(fake.main) and not any(fake.main), "E 비우기는 배경 스레드에서", fake.main)
    if fake.st:
        fake.st[str(sub / "3.jpg")]["sync"] = 0
    press(["1.jpg", "3.jpg"], "PC 공간만")
    chk(len(said) == 1 and "비운 것이 없습니다" in said[0][1] and "이미 iCloud 에만 있던 것: 1개" in said[0][1] and "동기화가 끝나지 않았습니다: 1개" in said[0][1],
        "D 결과 창 — 건너뛴 수와 까닭", said)
    press(["4.jpg"], "PC 공간만")
    chk(bool(box) and fake.st.get(str(sub / "4.MOV"), {}).get("on_disk") == 0, "E 라이브 포토 짝 동영상도 함께 비운다", (box, sorted(os.path.basename(p) for p, s in fake.st.items() if not s["on_disk"])))
    press(["2.jpg"], "PC 공간만", shift=True)
    chk(box.get("title") == "완전 삭제 확인" and (sub / "2.jpg").exists(), "E Shift+Del 도 같은 경고", (box, olds))
    t = box.get("text", "")
    chk("되돌릴 수 없습니다" not in t and "휴지통에는 남지 않습니다" in t and "30일 안에" in t, "E ★ Shift+Del 글이 서로 어긋나지 않는다(261211-226)", t)
    press(["2.jpg", "p1.jpg"], "취소", shift=True)
    t = box.get("text", "")
    chk("iCloud 사진이 아닌 1개는 되살릴 수 없습니다" in t and t.count("되살릴 수 있습니다") == 1, "E Shift+Del 에 섞이면 되살릴 수 없는 수도", t)
    press(["1.jpg"], "취소")
    chk("휴지통으로 보냅니다" in box.get("text", "") and "되살릴 수 없습니다" not in box.get("text", ""), "E Del 은 종전 글", box)
    press(["p1.jpg"], "취소")
    chk(not box and len(olds) == 1 and "iCloud" not in olds[0], "E iCloud 가 아니면 종전 창 그대로", (box, olds))
    press(["4.jpg"], "iCloud 에서도")
    chk(bool(box) and not (sub / "4.jpg").exists() and not (sub / "4.MOV").exists() and "4.jpg" not in nodes() and len(list(trash.iterdir())) == 2,
        "D [iCloud 에서도 지우기] 는 종전 한 길(휴지통·짝 함께)", (box, list(trash.iterdir())))

    # ── F ── 비슷한 사진 찾기
    fake.st.clear()
    sim = root / "sim"; sim.mkdir()
    im = Image.open(jpg(sim / "s0.jpg", 77)); im.load()
    for j in (1, 2):
        im.resize((360 - 30 * j, 270 - 22 * j)).save(sim / ("s%d.jpg" % j), quality=90)
    for p in sim.iterdir():
        fake.add(p)
    mw.open_folder(sim)
    pump(lambda: set(nodes()) == {"s0.jpg", "s1.jpg", "s2.jpg"})
    if not bt.is_edit_mode():
        bt.btn_edit.setChecked(True); pump()
    from viewer import photo_io, photo_similar
    _co = photo_io.cloud_only
    gone_sizes = set()
    photo_io.cloud_only = lambda st: st.st_size in gone_sizes or _co(st)
    mw._photo_similar_dialog()
    from viewer.widgets.photo_similar_dialog import PhotoSimilarDialog
    dlg = next(w for w in app.topLevelWidgets() if isinstance(w, PhotoSimilarDialog))
    chk(pump(lambda: dlg.res is not None and dlg.groups and not dlg._busy), "F 준비 — 묶음 하나")
    n0 = len(dlg.todo)
    dlg._check_all(); pump()
    answer("PC 공간만")
    dlg.delete_checked(); pump(rest=0.4)
    chk(bool(box) and len(said) == 1 and "2개를 비워" in said[0][1], "F 비운 결과를 이 창이 한 번 알린다", (box, said, olds))
    chk(len(dlg.todo) == n0 == 1 and not dlg.res.marks and len(list(sim.iterdir())) == 3, "F ★ 정리함으로 가지 않고 미처리 그대로", (dlg.todo, dlg.res.marks))
    gone_sizes.update(os.path.getsize(sim / n) for n in ("s1.jpg", "s2.jpg"))
    opened = []
    _fp = photo_similar.fingerprint
    photo_similar.fingerprint = lambda p, *a: (opened.append(p), _fp(p, *a))[1]
    r = photo_similar.find(sim)
    chk(len(r.groups[0]) == 1 and len(r.groups[0][0]) == 3 and not opened and r.cloud == 0 and sum(i.cloud for i in r.items) == 2,
        "F 다시 찾아도 클라우드 사진을 열지 않고 묶음이 남는다", (r.groups, opened, r.cloud))
    photo_similar.fingerprint = _fp
    photo_io.cloud_only = _co
    chk(not errs, "예외 없음", errs)
    dlg.close(); mw.close(); pump()
finally:
    shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(trash, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
