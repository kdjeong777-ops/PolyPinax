# -*- coding: utf-8 -*-
"""고른 묶음 되돌리기를 두 번 — 앞에서 못 돌린 사진이 기록에서 지워지지 않는다 (명함찾기 SOT §5.24.8, 261211-252).
가짜 명함·임시 DB 만(명함 SOT §2.1).

묶음 A 를 되돌릴 때 A 의 인물 사진이 잠겨 못 돌림 → 묶음 B 를 되돌림(모두 됨) → 다음 병합이 그 사진을 휴지통으로 보내지 않는다.
수정 전(261211-247)에는 B 의 되돌리기가 기록의 `stuck` 을 빈 목록으로 덮어, 인물 사진(명단의 앞·뒷면·원본 칸에 없는 것)이 휴지통으로 갔다.
"""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.environ.get("POLYPDF_SRC") or os.path.dirname(os.path.abspath(__file__)))
import faulthandler
faulthandler.enable()
faulthandler.dump_traceback_later(100, exit=True)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_undostuck_%d" % os.getpid())
TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="bizcard_stuck_")))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
from PIL import Image
from viewer import dbutil
dbutil.BUSY_MS_BG = 1500
from viewer.bizcard import people as P, store as S
from viewer.widgets import bizcard_find_dialog as FD
import viewer.widgets.bookmark_tree as _btm
fails, said, binned = [], [], []
_btm._trash_fn = lambda: (lambda p: (binned.append(os.path.basename(str(p))), os.remove(p)))
DB, CARDS = TMP / "local" / "bizcard.db", TMP / "cards"
sys.excepthook = lambda t, e, tb: (fails.append("슬롯 예외"), __import__("traceback").print_exception(t, e, tb))
QMessageBox.warning = QMessageBox.information = QMessageBox.question = staticmethod(
    lambda *a, **k: said.append(str(a[2])) or QMessageBox.StandardButton.Yes)
no = [0]


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=15.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.2:
            return True
        time.sleep(0.005)
    return False


def jpg(p, color="white"):
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (340, 200), color).save(p)
    return p


def card(st, name, com, phone, faces=("red", "green")):
    no[0] += 1
    f = jpg(CARDS / "정리" / ("%s_%s.jpg" % (name, com)), (no[0] * 9, 10, 90))
    b = jpg(CARDS / "정리" / ("%s_%s_뒷면.jpg" % (name, com)), (no[0] * 9, 90, 10))
    o = jpg(CARDS / ("s%d_1.jpg" % no[0]), (no[0] * 9, 50, 50))
    for k, col in enumerate(faces):
        jpg(CARDS / P.PEOPLE_DIR / ("%s_%s%s.jpg" % (name, com, " (%d)" % (k + 1) if k else "")), col)
    return st.upsert({"front": str(f), "back": str(b), "src_key": str(o), "name": name, "company": com,
                      "phones": [("cell", phone)]})


def merge(dd, only=None):
    for gi in range(len(dd.groups)):
        dd.gchk[gi] = only is None or any(c["id"] in only for c in dd.groups[gi]["cards"])
    n = dd.apply(ask=False)
    pump(lambda: not dd.working); pump()
    return n


def nk(p):
    return os.path.normcase(os.path.abspath(p))


try:
    (CARDS / "정리").mkdir(parents=True)
    st = S.BizcardStore(DB)
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    P.src_init(st)
    for nm, ph in (("가짜나", "010-0000-0201"), ("가짜다", "010-0000-0202")):
        card(st, nm, "가짜사A", ph); card(st, nm, "가짜사B", ph)
    st.close()
    fd = FD.BizcardFindDialog(None, db=DB)
    fd._bz_folder = str(CARDS)
    fd.show(); pump()
    dd = fd.open_dupes(exec_=False)
    dd.show(); pump(lambda: not dd.working); pump()
    merge(dd)
    gs = dd.jr.read()["groups"]
    chk(len(gs) == 2, "두 묶음을 합쳤다", list(gs))
    k1, k2 = list(gs)[:2]
    live = {nk(x) for r in fd._store().con.execute("SELECT front, back, src_key FROM cards") for x in r if x}
    stuck = next((b for _a, b in gs[k1]["moves"] if Path(b).parent.name == P.HOLD_DIR and nk(_a) not in live
                  and P.PEOPLE_DIR in _a), None)
    chk(stuck is not None, "묶음 A 에 '병합 보관' 으로 간 인물 사진이 있다", gs[k1]["moves"])
    home = next(a_ for a_, b in gs[k1]["moves"] if b == stuck)
    fp = open(stuck, "rb")                             # 다른 프로그램이 열고 있다
    try:
        dd.undo_groups([int(k1)]); pump(lambda: not dd.working); pump()
        chk(os.path.exists(stuck) and not os.path.exists(home), "A 를 되돌릴 때 잠긴 인물 사진은 보관에 남는다")
        dd.undo_groups([int(k2)]); pump(lambda: not dd.working); pump()
        kept = {nk(b) for _a, b in dd.jr.read().get("stuck") or []}
        chk(nk(stuck) in kept, "B 를 되돌린 뒤에도 기록에 A 의 못 돌린 사진이 남는다", kept)
        s3 = S.BizcardStore(DB)
        card(s3, "가짜라", "가짜사A", "010-0000-0203", faces=()); x2 = card(s3, "가짜라", "가짜사B", "010-0000-0203", faces=()); s3.close()
        dd.reload(); pump()
        binned.clear()
        merge(dd, only=[x2])                           # 다음 병합 — 아직 잠겨 있다
        chk(os.path.basename(stuck) not in binned and os.path.exists(stuck), "다음 병합이 그 사진을 휴지통으로 보내지 않는다", binned)
    finally:
        fp.close()
    dd.undo(ask=False); pump(lambda: not dd.working); pump()
    s3 = S.BizcardStore(DB)
    card(s3, "가짜마", "가짜사A", "010-0000-0204", faces=()); x3 = card(s3, "가짜마", "가짜사B", "010-0000-0204", faces=()); s3.close()
    dd.reload(); pump()
    merge(dd)                                          # 풀린 뒤 — 사진은 휴지통이 아니라 어딘가에 남는다
    chk(os.path.exists(stuck) or os.path.exists(home), "풀린 뒤에도 그 사진은 지워지지 않는다", binned)
    dd.close()
    fd.close()
except Exception:                                      # noqa: BLE001
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d — %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
