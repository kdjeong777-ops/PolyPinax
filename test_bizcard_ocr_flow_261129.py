# -*- coding: utf-8 -*-
"""명함 사진으로 입력 뒤 명함 OCR 관리 — 고른 사진만·다중 먼저·두 장 동시 OCR·[적용] 뒤 중복 검토
(명함 SOT §5.10 '입력한 사진만'·§5.26, 명함찾기 SOT §5.24.8, 261129-7) — 가짜 명함 그림·임시 폴더만.

A 입력한 사진만 열면 표에는 그 사진만(기존 명함 30장은 올리지도 읽지도 않음)
B 다중 명함 확인 창이 **읽기 전에** 뜬다 — 그때 그 사진의 인식 캐시가 없다(여러 장 사진을 한 장으로 읽어 버리지 않음)
C 나누면 원본은 표에서 빠지고 조각 셋 + 한 장짜리만 읽는다(폴더 전체를 다시 읽지 않음)
D OCR 은 두 장씩 동시(겹쳐 도는 수 최대 2)
E [적용] 뒤 방금 넣은 명함이 기존 명단과 같은 사람으로 보이면 그 묶음만 보이는 중복 검토로 넘어감(없으면 안 넘어감) · [전체 보기]
"""
import os, sys, tempfile, time, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_ocrflow_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_ocrflow_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
for nm in ("information", "warning"):
    setattr(QMessageBox, nm, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump_until(fn, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not fn():
        app.processEvents()
        time.sleep(0.01)
    return fn()


try:
    font = ImageFont.truetype("malgun.ttf", 60)
    small = ImageFont.truetype("malgun.ttf", 36)
except Exception:
    font = small = ImageFont.load_default()


def card(i):
    im = Image.new("RGB", (1100, 640), "white")
    d = ImageDraw.Draw(im)
    d.text((70, 60), "가짜%d" % i, fill="black", font=font)
    d.text((70, 200), "가짜상사", fill="black", font=small)
    d.text((70, 300), "010-0000-%04d" % i, fill="black", font=small)
    return im


try:
    from viewer.bizcard import importer as IM, store as S, multisplit as M, people as P
    from viewer.bizcard.store import source_sig
    F = TMP / "cards"
    F.mkdir()
    for i in range(30):                                               # 기존 명함(지난번에 다 읽음)
        card(1000 + i).save(F / ("가짜상사_가짜%d.jpg" % (1000 + i)), quality=85)
    db = TMP / "local" / "bizcard.db"
    st = S.BizcardStore(db)
    seen = {}
    for it in IM.scan_folder(str(F)):
        st.recog_put(it.key, source_sig([it.pdf, it.front, it.back]), {"name": "가짜", "phones": [], "emails": [], "need_check": []})
        seen[os.path.normcase(os.path.abspath(it.front))] = source_sig([it.front])
    st.meta_set(M.SEEN_KEY, seen)
    st.close()
    single = F / "새_한장.jpg"
    card(7001).save(single, quality=90)
    multi = F / "새_여러장.jpg"
    big = Image.new("RGB", (2600, 1700), (40, 40, 45))
    for k, (x, y) in enumerate(((100, 100), (1400, 100), (100, 950))):
        big.paste(card(7101 + k), (x, y))
    big.save(multi, quality=90)

    # D 준비 — 실제 인식을 감싸 겹쳐 도는 수를 센다
    live = {"n": 0, "max": 0}
    lk = threading.Lock()
    real_rec = IM.R.recognize

    def counting(path, **kw):
        with lk:
            live["n"] += 1
            live["max"] = max(live["max"], live["n"])
        try:
            time.sleep(0.3)
            return real_rec(path, **kw)
        finally:
            with lk:
                live["n"] -= 1
    IM.R.recognize = counting

    print("=== A·B 입력한 사진만 열기 — 다중 먼저 ===")
    from viewer.widgets import bizcard_import_dialog as BD
    BD.BizcardImportDialog.ASK_MEMO = False   # [적용] 뒤 명단 메모 물음(261207-18)은 test_bizcard_memo_261207 이 본다
    seen_dlg = {}

    def on_multi(dlg_self):
        st2 = S.BizcardStore(db)
        seen_dlg["cache"] = st2.recog_get(str(multi), source_sig([str(multi)])) is not None
        seen_dlg["rows"] = dlg_self.table.rowCount()
        st2.close()
    dlg = BD.BizcardImportDialog(str(F), None, db=db, only=[str(single), str(multi)])
    dlg.show()
    chk(dlg.table.rowCount() == 2 and dlg.btn_all.isVisible(), "A 표에는 입력한 사진 둘만·[전체 보기] 보임", str(dlg.table.rowCount()))
    chk(pump_until(lambda: dlg.multi_dlg is not None and dlg.multi_dlg.isVisible(), 30), "B 다중 명함 확인 창이 뜸")
    on_multi(dlg)
    chk(seen_dlg.get("cache") is False, "B 확인 창이 뜰 때 그 사진은 아직 읽지 않음(한 장으로 읽어 버리지 않음)", str(seen_dlg))
    md = dlg.multi_dlg
    md.accept_split()                                                 # 실제 [나누기] 와 같은 길(창도 닫음)

    print("\n=== C 조각·한 장짜리만 읽기 ===")
    chk(pump_until(lambda: not dlg._multi_busy() and dlg._worker is not None and dlg._worker.done_event.is_set()
                   and dlg.table.rowCount() == 4, 120), "C 나눈 뒤 표는 한 장짜리 + 조각 셋(넷)", str(dlg.table.rowCount()))
    keys = sorted(os.path.basename(it.front) for it in dlg._items)
    chk(not any("가짜상사_가짜10" in k for k in keys) and "새_여러장.jpg" not in keys, "C 기존 명함·나눈 원본은 표에 없음", str(keys))
    print("\n=== D 두 장씩 동시 ===")
    chk(IM.ImportWorker.PARALLEL == 2 and live["max"] == 2, "D OCR 이 두 장씩 겹쳐 돎(최대 2)", str(live))
    IM.R.recognize = real_rec

    print("\n=== E [적용] 뒤 중복 검토 ===")
    for r in range(dlg.table.rowCount()):                              # 이름이 비면 적용되지 않으니 가짜 이름을 둔다
        it = dlg._items[r]
        if not (it.edit.get("name") or (it.result or {}).get("name")):
            it.edit["name"] = "가짜조각%d" % r
    calls = []

    class _FD:
        def open_dupes(self, exec_=True, focus=None):
            calls.append(set(focus or ()))
    dlg._mw = type("H", (), {"find_dlg": _FD(), "_thread_keep": []})()
    st = S.BizcardStore(db)
    st.close()
    dlg._apply()
    chk(pump_until(lambda: getattr(dlg, "applied", None) is not None, 60) and dlg.applied, "E [적용] 됨", str(getattr(dlg, "applied", None)))
    pump_until(lambda: getattr(dlg, "dupe_groups_n", None) is not None, 30)
    chk(dlg.dupe_groups_n == 0 and not calls, "E 기존 명단과 겹치는 사람이 없으면 중복 검토로 넘어가지 않음", str((dlg.dupe_groups_n, calls)))
    st = S.BizcardStore(db)
    new_ids = sorted(dlg.dupe_ids)
    c0 = P.card_by_id(st, new_ids[0])
    twin = P._insert_contact(st, {"name": c0.get("name") or "가짜", "phones": [("cell", "010-0000-9999")], "emails": ["twin@example.com"]}, ["명함"])
    P.update_card(st, new_ids[0], {"phones": [("cell", "010-0000-9999")]})
    st.con.commit()
    st.close()
    dlg.dupe_groups_n = None
    dlg._dupes_after_apply([{"key": it.key} for it in dlg._items])
    pump_until(lambda: getattr(dlg, "dupe_groups_n", None) is not None, 30)
    chk(dlg.dupe_groups_n >= 1 and calls and new_ids[0] in calls[-1], "E 같은 사람으로 보이면 방금 넣은 명함으로 중복 검토를 엶", str((dlg.dupe_groups_n, calls)))
    from viewer.widgets.bizcard_find_dialog import BizcardFindDialog
    from viewer.bizcard import face_thumb as FT
    FT._no_detector = True
    fd = BizcardFindDialog(None, db=db)
    dd = fd.open_dupes(exec_=False, focus={new_ids[0]})
    pump_until(lambda: dd.groups is not None, 5)
    chk(dd.groups and all(any(c["id"] == new_ids[0] for c in g["cards"]) for g in dd.groups) and twin in [c["id"] for g in dd.groups for c in g["cards"]],
        "E 중복 검토 창은 방금 넣은 명함이 든 묶음만", str([[c["id"] for c in g["cards"]] for g in dd.groups]))
    dd.close()
    fd.close()
    chk(dlg.show_all() is True and dlg.table.rowCount() >= 30 and not dlg.btn_all.isVisible(), "E [전체 보기] 면 폴더 전체를 표에", str(dlg.table.rowCount()))
    pump_until(lambda: dlg._worker is not None and dlg._worker.done_event.is_set(), 120)
    dlg.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
