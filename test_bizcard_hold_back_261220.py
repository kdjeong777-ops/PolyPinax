# -*- coding: utf-8 -*-
"""'병합 보관' 에 남은 명단을 제자리로 (명함찾기 SOT §5.24.8 '보관에 남은 명단', 261211-235) — 가짜 명함·임시 DB 만(명함 SOT §2.1).

261211-234 전의 실패가 남긴 모습(명단은 살아 있고 사진은 '병합 보관')을 그대로 만들어, 중복 검토 창의 단추·목록을 실제로 누른다.
A. 단추 — 남은 명단이 있을 때만, 몇 개인지
B. 고른 것만 — 정리본 앞·뒤, 원본 앞·뒤, 인물 사진이 원래 폴더로(원본 폴더는 병합 전 백업에서), 고르지 않은 명단은 그대로
C. 이미 있는 이름은 덮지 않는다 · 이름이 같은 명단이 둘 남았으면 인물 사진은 두고 알린다
D. 명함 DB 를 못 쓰면 사진을 되돌린다 · 도중에 꺼졌으면 다음에 처음부터
E. 남은 명단을 다시 병합해도 풀린다(사진 잃지 않음)
F. '병합 보관' 으로 치우는 파일은 명단이 따라가지 않는다 — 명단 관리에서 앞면만 지운 명단이 뒷면을 앞면으로 가진다
"""
import os, sys, tempfile, time, shutil, sqlite3, types
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import faulthandler
faulthandler.enable()
faulthandler.dump_traceback_later(80, exit=True)
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_holdback_%d" % os.getpid())
TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="bizcard_holdback_")))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
from PIL import Image
from viewer import dbutil
dbutil.BUSY_MS_BG = 400                              # 잠금이 안 풀리는 경우를 짧게(제품 30초)
from viewer.bizcard import people as P, store as S
from viewer.widgets import bizcard_find_dialog as FD, bizcard_roster_dialog as RD
fails, said = [], []
DB, CARDS = TMP / "local" / "bizcard.db", TMP / "cards"
HOLD, OUT, FACE, SCAN = CARDS / P.HOLD_DIR, CARDS / "정리", CARDS / P.PEOPLE_DIR, TMP / "scan"
sys.excepthook = lambda t, e, tb: (fails.append("슬롯 예외"), __import__("traceback").print_exception(t, e, tb))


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


QMessageBox.warning = QMessageBox.information = QMessageBox.question = staticmethod(
    lambda *a, **k: said.append(str(a[2])) or QMessageBox.StandardButton.Yes)


def jpg(p, color="white"):
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (340, 200), color).save(p)
    return p


def files(root=None):
    return sorted(str(p.relative_to(TMP)) for d in ((root,) if root else (CARDS, SCAN)) for p in d.rglob("*") if p.is_file())


def row(i):
    con = sqlite3.connect(DB)
    try:
        r = con.execute("SELECT front, back, src_key FROM cards WHERE id=?", (i,)).fetchone()
        return tuple(os.path.relpath(x, os.path.normcase(TMP)) if x and not x.startswith("contact:") else x for x in r) if r else None
    finally:
        con.close()


low = lambda *a: os.path.normcase(os.path.join(*a))
no = [0]


def card(st, name, src_dir=CARDS, faces=1, phone=None):
    no[0] += 1
    f = jpg(OUT / ("%s_가짜사.jpg" % name))
    b = jpg(OUT / ("%s_가짜사_뒷면.jpg" % name))
    o = jpg(src_dir / ("s%d_1.jpg" % no[0]))
    jpg(src_dir / ("s%d_2.jpg" % no[0]))
    for k in range(faces):
        jpg(FACE / ("%s_가짜사%s.jpg" % (name, " (%d)" % (k + 1) if k else "")), "red")
    return st.upsert({"front": str(f), "back": str(b), "src_key": str(o), "name": name, "company": "가짜사",
                      "phones": [("cell", phone or "010-0000-%04d" % no[0])]})


def strand(st, i, follow=True):
    """261211-234 전의 병합이 명함 DB 쓰기에서 실패한 모습 — 사진은 모두 보관으로, follow 면 명단도 따라감(앱 안)."""
    c = P.card_by_id(st, i)
    for f in [x for grp in P.card_files(c) for x in grp]:
        HOLD.mkdir(exist_ok=True)
        stem, ext = os.path.splitext(os.path.basename(f))
        to, k = HOLD / (stem + ext), 2
        while to.exists():
            to, k = HOLD / ("%s (%d)%s" % (stem, k, ext)), k + 1
        shutil.move(f, to)
        if follow:
            P.relocate_cards(st, [(f, str(to))])


def click_held(dd, ids, shot=None):
    """단추 → 목록 → 체크 → [고른 명단 제자리로] (실제 누름)."""
    dd.held_dlg = None
    QTest.mouseClick(dd.btn_hold, Qt.MouseButton.LeftButton)
    pump(lambda: dd.held_dlg is not None or not dd.working)
    d = dd.held_dlg
    if d is None:
        return None
    for k in range(d.tree.topLevelItemCount()):
        if d.tree.topLevelItem(k).data(0, Qt.ItemDataRole.UserRole) in ids:
            d.tree.topLevelItem(k).setCheckState(0, Qt.CheckState.Checked)
    pump()
    QTest.mouseClick(d.btn_ok if ids else d, Qt.MouseButton.LeftButton)
    if not ids:
        d.reject()
    pump(lambda: not dd.working)
    pump()
    return d


try:
    (CARDS / "정리").mkdir(parents=True)
    st = S.BizcardStore(DB)
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    P.src_init(st)
    a = card(st, "가짜가", faces=2)
    b = card(st, "가짜나")
    c = card(st, "가짜다", src_dir=SCAN)
    n = card(st, "가짜라")
    fd = FD.BizcardFindDialog(None, db=DB)
    fd._bz_folder = str(CARDS)
    fd.show(); pump()
    dd = fd.open_dupes(exec_=False); dd.show(); pump(lambda: not dd.working)
    chk(dd.btn_hold.isHidden(), "A 남은 명단이 없으면 단추도 없다")
    f0, r0 = files(), {i: row(i) for i in (a, b, c, n)}
    dbutil.copy_db(DB, dd.bak)                         # 병합 전 백업 — 원본 폴더를 여기서 안다
    strand(st, a); strand(st, b, follow=False); strand(st, c)
    f1 = files()
    dd.reload(); pump()
    chk(dd.btn_hold.isVisible() and "3" in dd.btn_hold.text(), "A 남은 명단 셋을 단추에", dd.btn_hold.text())

    d = click_held(dd, [])
    chk(d is not None and d.tree.topLevelItemCount() == 3 and not d.btn_ok.isEnabled() and files() == f1, "B 목록에 셋·고르기 전에는 꺼짐, 닫으면 그대로",
        d and d.tree.topLevelItemCount())
    click_held(dd, [c])
    chk(row(c) == r0[c] and sum(x.startswith("scan") for x in files()) == 2 and "가짜다_가짜사.jpg" in os.listdir(FACE),
        "B 원본은 병합 전 폴더로(백업에서)·인물 사진도", (row(c), r0[c], files()))
    chk(row(a)[0].startswith(low("cards", "병합 보관")) and "2" in dd.btn_hold.text(), "B 고르지 않은 명단은 그대로", (row(a), dd.btn_hold.text()))

    print("\n=== D. 실패·꺼짐 ===")
    f2, ra = files(), row(a)
    lock = sqlite3.connect(DB, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    said.clear()
    click_held(dd, [a])
    lock.rollback(); lock.close()
    chk(files() == f2 and row(a) == ra and said, "D 명함 DB 를 못 쓰면 사진도 되돌아가고 알린다", (files(), said))
    dd.jr_hold.begin()                                 # 옮기는 도중 꺼진 모습 — 한 장만 옮겨지고 명함 DB 는 그대로
    one = HOLD / "가짜가_가짜사.jpg"
    dd.jr_hold.note(one, OUT / one.name)
    os.rename(one, OUT / one.name)
    dd.jr_hold.close()
    dd.reload()
    chk(dd.btn_hold.isVisible(), "D 꺼진 뒤에도 단추가 보인다")
    click_held(dd, [a, b])
    chk(files() == f0 and all(row(i) == r0[i] for i in (a, b, c, n)), "B·D 모두 제자리 — 처음과 똑같다",
        ([x for x in files() if x not in f0], [x for x in f0 if x not in files()], row(a), r0[a]))
    chk(dd.btn_hold.isHidden() and not dd.jr_hold.path.exists(), "A 다 돌리면 단추가 사라진다")

    print("\n=== C. 이름이 겹칠 때 ===")
    if dd.bak.exists():
        dd.bak.unlink()
    strand(st, a)
    jpg(OUT / "가짜가_가짜사.jpg", "green")              # 그 사이 생긴 다른 파일
    size = (OUT / "가짜가_가짜사.jpg").read_bytes()
    dd.reload(); click_held(dd, [a])
    fr = P._real(P.card_by_id(fd._store(), a)["front"])
    chk((OUT / "가짜가_가짜사.jpg").read_bytes() == size and os.path.basename(fr) == "가짜가_가짜사 (2).jpg" and os.path.exists(fr)
        and len(P.person_photos(fr)) == 2, "C 이미 있는 파일은 덮지 않고, 인물 사진도 새 이름을 따라간다", (fr, files(FACE)))
    e = card(st, "가짜마", phone="010-0000-0099")
    strand(st, e)
    e2 = card(st, "가짜마", phone="010-0000-0098")
    strand(st, e2)
    dd.reload()
    d = click_held(dd, [e, e2])
    left = files(HOLD)
    chk("인물 사진은 남김" in d.tree.topLevelItem(0).text(1) and len(left) == 2 and dd.btn_hold.isHidden(),
        "C 이름이 같은 둘이면 누구의 인물 사진인지 몰라 남긴다", (d.tree.topLevelItem(0).text(1), left))
    chk(all(os.path.exists(P.card_by_id(fd._store(), i)[k]) for i in (e, e2) for k in ("front", "back", "src_key")), "C 나머지는 둘 다 제자리")

    print("\n=== E. 다시 병합 ===")
    import viewer.widgets.bookmark_tree as _btm
    _btm._trash_fn = lambda: (lambda p: os.remove(p))
    g1 = card(st, "가짜바", phone="010-0000-0077")
    for p in (OUT / "가짜바_가짜사.jpg", OUT / "가짜바_가짜사_뒷면.jpg", FACE / "가짜바_가짜사.jpg"):      # 둘째 장의 파일 이름이 다르게
        q = p.with_name(p.name.replace("가짜사", "가짜사2"))
        os.rename(p, q); P.relocate_cards(st, [(str(p), str(q))])
    g2 = card(st, "가짜바", phone="010-0000-0077")
    strand(st, g2)
    total = len(files())
    dd.reload(); pump()
    for gi in range(len(dd.groups)):
        dd.gchk[gi] = any(x["id"] in (g1, g2) for x in dd.groups[gi]["cards"])
    said.clear()
    dd.apply(ask=False); pump(lambda: not dd.working); pump()
    keep = g2 if row(g1) is None else g1
    chk([row(g1) is None, row(g2) is None].count(True) == 1 and len(files()) == total, "E 남은 명단도 병합된다(사진 수 그대로)",
        (row(g1), row(g2), len(files()), total, said))
    if dd.btn_hold.isVisible():                        # 남은 명단이 대표였다 — 그 사진은 아직 보관에
        dd._drop_old_hold()                            # 다음 병합이 비울 때 살아 있는 명단의 사진은 빼야 한다
        chk(all(os.path.exists(TMP / x) for x in row(keep)), "E '병합 보관' 을 비워도 살아 있는 명단의 사진은 남는다", row(keep))
        dd.reload(); click_held(dd, [keep])
    chk(dd.btn_hold.isHidden() and row(keep)[0].startswith(low("cards", "정리")) and all(os.path.exists(TMP / x) for x in row(keep)),
        "E 남긴 명단의 사진을 제자리로", (row(keep), said))
    dd.close()

    print("\n=== F. 보관으로 치우는 파일 ===")
    from viewer.app import MainWindow
    mw = types.SimpleNamespace()

    class BT:                                          # 앱의 이름 바꾸기 한 길 — 끝나면 명함 DB 가 따라간다(MainWindow._bizcard_follow 그대로)
        def _rename_bg(self, s, t, label):
            try:
                os.rename(s, t)
            except OSError as ex:
                return ex

        def _after_rename(self, it, o, w):
            MainWindow._bizcard_follow(mw, [(str(o), str(w))])
    mw.bookmark_tree = BT()
    fd._mw = mw
    ros = RD.RosterDialog(fd); ros.show(); pump()
    before = row(n)
    ros.delete_picks(P.card_by_id(fd._store(), n), ["front"], ask=False)
    pump(lambda: not getattr(mw, "_bizcard_follow_on", False)); pump()
    now = row(n)
    chk(now[0] == before[0] and not now[1], "F 앞면만 지운 명단 — 뒷면이 앞면이 되고, 보관 자리를 가리키지 않는다", now)
    ros.undo(); pump(lambda: not getattr(mw, "_bizcard_follow_on", False)); pump()
    chk(row(n) == before and all(os.path.exists(TMP / x) for x in before), "F 되돌리면 처음대로", row(n))
    fd._mw = None
    ros.close(); fd.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
print("FAILURES: %d" % len(fails))
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
