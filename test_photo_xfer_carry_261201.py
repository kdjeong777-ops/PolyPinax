# -*- coding: utf-8 -*-
"""사진 복사·이동의 사이드카는 `_rehome_sidecars`(file_carry) 한 길 (사진 보기 SOT §4.41, 261201-10).

종전에는 사진 길(`_photo_transfer`)이 사이드카 기록(꾸밈·보기 회전·크롭)을 스스로 옮기고, 이어서 `filesRelocated`·`filesCopied`
의 `_rehome_sidecars` 가 같은 일을 한 번 더 했다(결과는 같음 — 대상 사이드카를 두 번 읽고 썼다).
A. 연 폴더 밖 복사 — 대상 폴더 사이드카에 그 사진 기록이 **한 번만** 들어가고(import_entry 한 번), 크롭·회전·꾸밈이 있다
B. 연 폴더 안 복사 — 사본 키에 **한 번만**(import_entry·copy_file 합쳐 한 번), 보기 회전·크롭까지(꾸밈 없는 사진도)
C. 연 폴더 밖 이동 — 대상에 한 번, 연 폴더 옛 키 지움
D. 정적 — 사진 길은 사이드카를 만지지 않는다(export_entry·import_entry·drop_entry 없음)
실제 설정 폴더를 쓰지 않는다(검사 작성 SOT §14.7.2 의 3).
"""
import os
import sys
import time
import shutil
import inspect
import tempfile
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


app = QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_photo_xfer_carry_%d" % os.getpid())
import modal_guard
modal_guard.install(echo=False)
from PIL import Image

tmp = Path(tempfile.mkdtemp(prefix="polypdf_photo_xfer_carry_"))
try:
    pix = tmp / "pix"
    (pix / "sub").mkdir(parents=True)
    out = tmp / "out"
    out.mkdir()
    for nm, c in (("a.jpg", (200, 0, 0)), ("b.jpg", (0, 200, 0)), ("c.jpg", (0, 0, 200))):
        Image.new("RGB", (64, 48), c).save(pix / nm, "JPEG")
    A, B, C = pix / "a.jpg", pix / "b.jpg", pix / "c.jpg"
    from viewer import settings_store
    settings_store.save({"preferences": {"picture": {"mode": "photo", "view_kind": "mixed"}, "startup_mode": "none"}})
    from viewer.app import MainWindow
    from viewer.page_meta import PageMetaStore
    win = MainWindow()
    win._skip_save_on_close = True
    win.show()

    def spin(sec):
        end = time.monotonic() + sec
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
    spin(1)
    win.open_folder(pix)
    spin(2)
    win._on_bookmark_activated(str(C), 0)
    spin(1)

    # 기록 쓰기 세기 — 실제 저장소 메서드를 감싼다(실제 경로 그대로 부른다)
    calls = []
    _imp, _cp = PageMetaStore.import_entry, PageMetaStore.copy_file

    def spy_imp(self, file_path, entry):
        calls.append(("import", os.path.normcase(str(file_path))))
        return _imp(self, file_path, entry)

    def spy_cp(self, src, dst):
        calls.append(("copy", os.path.normcase(str(dst))))
        return _cp(self, src, dst)
    PageMetaStore.import_entry, PageMetaStore.copy_file = spy_imp, spy_cp

    def writes(p):
        k = os.path.normcase(str(p))
        return sum(1 for _w, kk in calls if kk == k)

    st = win._ensure_page_meta_store()
    win._photo_set_crop(str(A), (0.5, 0.0, 1.0, 0.5))
    st.set_photo_rotation(str(A), 90)
    st.set_drawings(str(A), 0, [{"points": [[0.1, 0.1], [0.2, 0.2]], "width": 2}])
    win._photo_set_crop(str(B), (0.0, 0.0, 0.5, 0.5))       # B — 꾸밈 없이 크롭·회전만
    st.set_photo_rotation(str(B), 180)
    st.save()
    spin(0.3)

    # A. 연 폴더 밖 복사
    calls.clear()
    win._photo_transfer([str(A)], str(out), False)
    spin(1)
    oa = out / "a.jpg"
    os_ = PageMetaStore(out)
    chk(oa.exists() and os_.photo_crop(str(oa)) == (0.5, 0.0, 1.0, 0.5) and os_.photo_rotation(str(oa)) == 90
        and bool(os_.get_drawings(str(oa), 0)), "A 밖 복사 — 대상 사이드카에 크롭·회전·꾸밈")
    chk(writes(oa) == 1, "A 밖 복사 — 대상 사이드카에 한 번만(한 길)", "writes=%d %s" % (writes(oa), calls))

    # B. 연 폴더 안 복사 — 꾸밈 없는 사진(보기 회전·크롭만)
    calls.clear()
    win._photo_transfer([str(B)], str(pix / "sub"), False)
    spin(1)
    sb = pix / "sub" / "b.jpg"
    st = win._ensure_page_meta_store()
    chk(sb.exists() and st.photo_crop(str(sb)) == (0.0, 0.0, 0.5, 0.5) and st.photo_rotation(str(sb)) == 180,
        "B 안 복사 — 사본 키에 보기 회전·크롭(copy_file 이 사진 보기 키도)",
        str((st.photo_crop(str(sb)), st.photo_rotation(str(sb)))))
    chk(st.photo_crop(str(B)) == (0.0, 0.0, 0.5, 0.5), "B 안 복사 — 원본 키 그대로")
    chk(writes(sb) == 1, "B 안 복사 — 사본 키에 한 번만(한 길)", "writes=%d %s" % (writes(sb), calls))
    spin(0.5)
    chk(PageMetaStore(pix).photo_rotation(str(sb)) == 180, "B 안 복사 — 디스크 사이드카에도(저장 대기 편집 없음)")

    # C. 연 폴더 밖 이동
    _q = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    calls.clear()
    win._photo_transfer([str(A)], str(out), True)
    spin(1)
    QMessageBox.question = _q
    na = out / "a (2).jpg"
    st = win._ensure_page_meta_store()
    chk(na.exists() and not A.exists() and PageMetaStore(out).photo_crop(str(na)) == (0.5, 0.0, 1.0, 0.5)
        and st.export_entry(str(A)) is None, "C 밖 이동 — 대상 사이드카에, 연 폴더 옛 키 지움")
    chk(writes(na) == 1, "C 밖 이동 — 대상 사이드카에 한 번만", "writes=%d %s" % (writes(na), calls))
    PageMetaStore.import_entry, PageMetaStore.copy_file = _imp, _cp

    # D. 정적 — 사진 길은 사이드카를 만지지 않는다
    from viewer import photo_controller as PC
    src = inspect.getsource(PC.PhotoMixin._photo_transfer) if hasattr(PC, "PhotoMixin") else ""
    if not src:
        for v in vars(PC).values():
            if inspect.isclass(v) and "_photo_transfer" in vars(v):
                src = inspect.getsource(vars(v)["_photo_transfer"])
                break
    chk(bool(src) and not any(w in src for w in ("export_entry", "import_entry", "drop_entry", "PageMetaStore")),
        "D 사진 길(_photo_transfer)은 사이드카를 만지지 않는다 — file_carry 한 길")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
