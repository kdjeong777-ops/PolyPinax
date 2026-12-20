# -*- coding: utf-8 -*-
"""명함 병합·명단 관리 되돌리기의 네 길 (명함찾기 SOT §5.24.8·§5.31·§5.32, 261211-247) — 가짜 명함·임시 DB 만(명함 SOT §2.1).

A. 이어 옮긴 사진(인물 사진 차례 A→임시→B)이 실패 뒤에도 처음 자리·처음 내용으로 — 명단 관리·병합 기록, 되돌리다 꺼진 뒤 이어서
B. 명단 관리의 일이 실패해 되돌릴 때 배경의 '따라가기' 가 명단을 또 밀지 않는다(실제 `MainWindow._bizcard_follow`)
C. 병합 뒤 zip '바꾸기' — 앞 되돌리기 기록이 '멈춘 일' 로 남지 않는다 · 사진은 남는다 · 실패하면 기록 그대로 · '합치기' 는 기록 그대로
D. 명함 폴더를 옮긴 뒤 [병합 되돌리기] — 명단과 사진이 새 폴더에
E. 고른 묶음만 되돌렸는데 사진이 잠겨 있었으면 — 전체 되돌리기를 권하지 않고, 다음 병합이 휴지통으로 보내지 않고 제자리로
F. '보관에 남은 명단' 이 이름만 같은 다른 병합의 사진을 가져가지 않는다 · 백업을 못 고치면 알린다
G. 다중 명함 자르기가 도중에 실패하면 조각을 남기지 않고 알린다
H. 기록의 판 — 없음(옛 앱)·같음은 되돌리고, 큼(새 판)은 병합·되돌리기·보관·zip 바꾸기·폴더 이전 어디서도 기록·백업·사진을 덮거나 지우지 않는다
"""
import os, sys, tempfile, time, sqlite3, types, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.environ.get("POLYPDF_SRC") or os.path.dirname(os.path.abspath(__file__)))
import faulthandler
faulthandler.enable()
faulthandler.dump_traceback_later(100, exit=True)
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_undopaths_%d" % os.getpid())
TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="bizcard_undo_")))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
from PIL import Image
from viewer import dbutil
dbutil.BUSY_MS_BG = 1500
from viewer.app import MainWindow
from viewer.bizcard import people as P, store as S, archive as AR, importer as IM, multisplit as MS, holdback as HB
from viewer.widgets import bizcard_find_dialog as FD, bizcard_roster_dialog as RD
import viewer.widgets.bookmark_tree as _btm
fails, said, binned = [], [], []
_btm._trash_fn = lambda: (lambda p: (binned.append(os.path.basename(str(p))), os.remove(p)))
DB, CARDS = TMP / "local" / "bizcard.db", TMP / "cards"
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
no = [0]


def jpg(p, color="white"):
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (340, 200), color).save(p)
    return p


def card(st, name, com="가짜사", phone=None, faces=("red",), back=True):
    no[0] += 1
    f = jpg(CARDS / "정리" / ("%s_%s.jpg" % (name, com)), (no[0] * 9, 10, 90))
    b = jpg(CARDS / "정리" / ("%s_%s_뒷면.jpg" % (name, com)), (no[0] * 9, 90, 10)) if back else ""
    o = jpg(CARDS / ("s%d_1.jpg" % no[0]), (no[0] * 9, 50, 50))
    for k, col in enumerate(faces):
        jpg(CARDS / P.PEOPLE_DIR / ("%s_%s%s.jpg" % (name, com, " (%d)" % (k + 1) if k else "")), col)
    return st.upsert({"front": str(f), "back": str(b), "src_key": str(o), "name": name, "company": com,
                      "phones": [("cell", phone or "010-0000-%04d" % no[0])]})


def files(root=None):
    """{상대 경로: 내용} — 이름이 서로 바뀐 것은 내용으로만 드러난다."""
    root = root or CARDS
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def rows():
    con = sqlite3.connect(DB)
    try:
        return con.execute("SELECT id, front, back, src_key FROM cards ORDER BY id").fetchall()
    finally:
        con.close()


def dupes(fd):
    dd = fd.open_dupes(exec_=False)
    dd.show()
    pump(lambda: not dd.working); pump()
    return dd


def merge(dd, only=None):
    for gi in range(len(dd.groups)):
        dd.gchk[gi] = only is None or any(c["id"] in only for c in dd.groups[gi]["cards"])
    n = dd.apply(ask=False)
    pump(lambda: not dd.working); pump()
    return n


def forget():
    """수정 전 코드로 돌릴 때도 다음 항목이 앞 항목의 남은 기록에 걸리지 않게."""
    for x in DB.parent.glob("bizcard*"):
        if "undo" in x.name or "dupe_bak" in x.name or "hold_back" in x.name:
            x.unlink(missing_ok=True)


class BT:
    """앱의 이름 바꾸기 한 길 — 끝나면 명함 DB 가 따라간다(`MainWindow._bizcard_follow` 그대로)."""

    def __init__(self, mw):
        self.mw = mw

    def _rename_bg(self, s, t, label):
        try:
            os.rename(s, t)
        except OSError as ex:
            return ex

    def _after_rename(self, it, o, w):
        MainWindow._bizcard_follow(self.mw, [(str(o), str(w))])


class Grip:
    """다른 프로그램이 열고 있는 파일."""

    def __init__(self, p):
        self.fp = open(p, "rb")

    def free(self):
        self.fp.close()


try:
    (CARDS / "정리").mkdir(parents=True)
    st = S.BizcardStore(DB)
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    P.src_init(st)
    a = card(st, "가짜가", faces=("red", "green", "blue"))
    fd = FD.BizcardFindDialog(None, db=DB)
    fd._bz_folder = str(CARDS)
    fd.show(); pump()

    print("=== A. 이어 옮긴 사진 ===")
    ros = RD.RosterDialog(fd); ros.show(); pump()
    f0, r0 = files(), rows()

    def boom(fn):
        def run():
            fn()
            raise sqlite3.OperationalError("database is locked")
        return run
    fd._card = P.card_by_id(fd._store(), a)
    ros._record([a], boom(lambda: fd.apply_photo_order(list(reversed(P.person_photos(P._real(fd._card["front"])))))))
    chk(files() == f0 and rows() == r0, "A 인물 사진 차례를 바꾸다 실패하면 이름도 내용도 처음대로", sorted(files()))
    chk(said and "하기 전으로 돌렸습니다" in said[-1], "A 다 돌린 것으로 알린다", said[-1:])

    for p, data in f0.items():                         # (수정 전 코드로 돌릴 때도 다음이 이어지게)
        (CARDS / p).write_bytes(data)
    for p in set(files()) - set(f0):
        (CARDS / p).unlink()
    dd = dupes(fd)
    ph = P.person_photos(P._real(P.card_by_id(fd._store(), a)["front"]))
    dd.jr.begin()                                      # 병합이 옮기다 꺼진 모습 — 사진 차례가 바뀐 채
    for s, t in [(x, t) for x, t, _f in P.photo_renames(ph[0], list(reversed(ph)))] + [(t, f) for _x, t, f in P.photo_renames(ph[0], list(reversed(ph)))]:
        dd.jr.note(s, t)
        os.rename(s, t)
    dd.jr.close()
    real_rename, n = fd._rename, [0]

    def once(*a_, **k):                                # 되돌리다가 하나만 하고 막힘
        n[0] += 1
        return real_rename(*a_, **k) if n[0] == 1 else False
    fd._rename = once
    dd.undo(ask=False); pump(lambda: not dd.working)
    fd._rename = real_rename
    chk(dd.can_undo() and files() != f0, "A 되돌리다 막히면 [병합 되돌리기] 가 남는다")
    dd.undo(ask=False); pump(lambda: not dd.working); pump()
    chk(files() == f0 and not dd.can_undo(), "A 다시 누르면 남은 것만 이어서 — 처음과 똑같다", sorted(files()))
    dd.close()
    forget()

    print("\n=== B. 따라가기 ===")
    for p, data in f0.items():
        (CARDS / p).write_bytes(data)
    for p in set(files()) - set(f0):
        (CARDS / p).unlink()
    mw = types.SimpleNamespace()
    if hasattr(MainWindow, "_bizcard_unfollow"):
        mw._bizcard_unfollow = lambda moves: MainWindow._bizcard_unfollow(mw, moves)
    mw.bookmark_tree = BT(mw)
    fd._mw = mw
    real_rel = P.relocate_cards
    P.relocate_cards = lambda s, pairs: (time.sleep(0.03), real_rel(s, pairs))[1]     # 느린 디스크 — 따라가기가 뒤처진다
    c = P.card_by_id(fd._store(), a)
    fr, bk = P._real(c["front"]), P._real(c["back"])
    tmp = str(Path(fr).with_name("~가짜.jpg"))
    for k in range(3):
        ros._record([a], boom(lambda: [fd._rename(x, y, quiet=True) for x, y in ((fr, tmp), (bk, fr), (tmp, bk))]))      # 앞·뒷면이 서로 바뀐다
        pump(lambda: not getattr(mw, "_bizcard_follow_on", False)); pump()
        if rows() != r0 or files() != f0:
            break
    P.relocate_cards = real_rel
    chk(files() == f0, "B 앞·뒷면 바꾸다 실패 — 사진이 처음대로", sorted(files()))
    chk(rows() == r0, "B 명단의 앞면·뒷면도 처음대로(따라가기가 또 밀지 않음)", [tuple(os.path.basename(x) for x in r[1:]) for r in rows()])
    con = sqlite3.connect(DB)                          # (수정 전 코드로 돌릴 때도 이어지게)
    con.executemany("UPDATE cards SET front=?, back=?, src_key=? WHERE id=?", [r[1:] + r[:1] for r in r0]); con.commit(); con.close()
    for p, data in f0.items():
        (CARDS / p).write_bytes(data)
    for p in set(files()) - set(f0):
        (CARDS / p).unlink()
    fd._mw = None
    ros.close()

    print("\n=== C. 자료 바꾸기 ===")
    for nm, ph_ in (("가짜나", "010-0000-0201"), ("가짜다", "010-0000-0202")):
        card(st, nm, "가짜사A", ph_); card(st, nm, "가짜사B", ph_)
    z = TMP / "자료.zip"
    AR.export_zip(DB, str(CARDS), z)
    st.close()
    dd = dupes(fd)
    merge(dd)
    f1 = files()
    held = [p for p in f1 if P.HOLD_DIR in p]
    chk(held and dd.can_undo() and not dd.stopped() and len(rows()) == 3, "C 병합했다", (held, len(rows())))
    dd.close()
    bad = TMP / "깨짐.zip"
    with zipfile.ZipFile(z) as zi, zipfile.ZipFile(bad, "w") as zo:
        for i_ in zi.infolist():
            zo.writestr(i_, b"broken" if i_.filename == "bizcard.db" else zi.read(i_.filename))
    fd.import_archive(path=str(bad), mode="replace", folder=str(CARDS)); pump(lambda: getattr(fd, "_archive_busy", False) is False, 3); pump()
    dd = dupes(fd)
    chk(dd.can_undo() and dd.bak.exists(), "C 불러오기가 실패하면 되돌리기 기록 그대로")
    dd.close()
    one = TMP / "하나.zip"                              # 합치기 — 기록은 여전히 이 DB 의 것
    AR.export_zip(DB, str(CARDS), one)
    fd.archive_result = None
    fd.import_archive(path=str(one), mode="merge", folder=str(CARDS)); pump(lambda: fd.archive_result is not None); pump()
    dd = dupes(fd)
    chk(dd.can_undo() and not dd.stopped(), "C '합치기' 뒤에도 되돌릴 수 있고 멈춘 일로 보이지 않는다")
    dd.close()
    fd.archive_result = None
    said.clear()
    fd.import_archive(path=str(z), mode="replace", folder=str(CARDS)); pump(lambda: fd.archive_result is not None); pump()
    dd = dupes(fd)
    chk(len(rows()) == 5 and not dd.stopped() and not dd.can_undo() and not any("멈췄" in s for s in said), "C 병합 전 zip 으로 바꾸면 '멈춘 일' 이 남지 않는다",
        (len(rows()), dd.stopped(), said))
    chk(all(p in files() for p in held), "C '병합 보관' 의 사진은 지우지 않는다")
    merge(dd)
    chk(len(rows()) == 3 and not dd.stopped(), "C 그 뒤 병합이 된다", len(rows()))

    print("\n=== D. 명함 폴더 이전 ===")
    dd.undo(ask=False); pump(lambda: not dd.working); pump()
    forget()
    dd.reload(); pump()
    f2, n2 = files(), len(rows())
    merge(dd)
    dd.close()
    NEW = TMP / "새자리" / "cards"
    mwr = types.SimpleNamespace(_run_merge_job=lambda job, t: job(lambda *a_: True), _prefs={}, _save_settings_now=lambda: None,
                                bookmark_tree=types.SimpleNamespace(_tags=None, _after_move=lambda o, w: None))
    if not NEW.parent.exists():
        NEW.parent.mkdir()
    MainWindow._bizcard_relocate(mwr, str(CARDS), str(NEW))
    OLD, CARDS = CARDS, NEW
    fd._bz_folder = str(CARDS)
    dd = dupes(fd)
    dd.undo(ask=False); pump(lambda: not dd.working); pump()
    chk(len(rows()) == n2 and {k: v for k, v in files().items() if "명함 백업" not in k} == f2 and not OLD.exists(),
        "D 폴더를 옮긴 뒤 병합을 되돌리면 사진이 새 폴더의 제자리로", (len(rows()), n2, set(f2) ^ set(files()), OLD.exists()))
    chk(all(os.path.exists(x) for r in rows() for x in r[1:3] if x), "D 명단의 경로도 새 폴더",
        [(os.path.basename(x), os.path.relpath(x, os.path.normcase(CARDS))) for r in rows() for x in r[1:3] if x and not os.path.exists(x)])
    if not all(os.path.exists(x) for r in rows() for x in r[1:] if x):   # (수정 전 코드로 이어 가기)
        s9 = S.BizcardStore(DB)
        from viewer.bizcard.relocate import relocate_db
        relocate_db(s9, str(OLD), str(NEW)); s9.close()

    print("\n=== E. 고른 묶음만 되돌리기 ===")
    forget()
    dd.reload(); pump()
    said.clear(); binned.clear()
    merge(dd)
    gs = dd.jr.read()["groups"]
    k1 = next(iter(gs))
    stuck = next(b for _a, b in gs[k1]["moves"] if Path(b).parent.name == P.HOLD_DIR and "뒷면" not in b and not b.endswith("_1.jpg"))
    home = next(a_ for a_, b in gs[k1]["moves"] if b == stuck)
    g = Grip(stuck)
    dd.undo_groups([int(k1)]); pump(lambda: not dd.working); pump()
    chk(said and "제자리로 돌리지 못했습니다" in said[-1] and "[병합 되돌리기]" not in said[-1] and os.path.exists(stuck),
        "E 잠긴 사진을 알리되 전체 되돌리기를 권하지 않는다", said[-1:])
    binned.clear()
    s3 = S.BizcardStore(DB)
    card(s3, "가짜라", "가짜사A", "010-0000-0203"); x2 = card(s3, "가짜라", "가짜사B", "010-0000-0203"); s3.close()
    dd.reload(); pump()
    merge(dd, only=[x2])                               # 다음 병합 — 아직 잠겨 있다
    chk(os.path.basename(stuck) not in binned and os.path.exists(stuck), "E 다음 병합이 그 사진을 휴지통으로 보내지 않는다", binned)
    g.free()
    dd.reload(); pump()
    if not os.path.exists(home) and os.path.exists(stuck):      # 기록은 새 병합의 것 — '보관에 남은 명단' 이 찾아 준다
        chk(dd.btn_hold.isVisible() and "1" in dd.btn_hold.text(), "E '보관에 남은 명단' 에 보인다", dd.btn_hold.text())
    dd.undo(ask=False); pump(lambda: not dd.working); pump()
    s3 = S.BizcardStore(DB)
    card(s3, "가짜바", "가짜사A", "010-0000-0204"); x3 = card(s3, "가짜바", "가짜사B", "010-0000-0204"); s3.close()
    dd.reload(); pump()
    merge(dd, only=[x3])
    gs = dd.jr.read()["groups"]
    k3 = next(iter(gs))
    b3 = next(b for _a, b in gs[k3]["moves"] if Path(b).parent.name == P.HOLD_DIR)
    h3 = next(a_ for a_, b in gs[k3]["moves"] if b == b3)
    g = Grip(b3)
    dd.undo_groups([int(k3)]); pump(lambda: not dd.working); pump()
    g.free(); binned.clear()
    dd.reload(); pump()
    merge(dd, only=[x2])
    chk(os.path.exists(h3) and os.path.basename(b3) not in binned, "E 풀린 뒤의 병합은 먼저 제자리로 돌린다", (binned, os.path.exists(h3)))
    dd.close()

    print("\n=== F. 이름만 같은 사진 ===")
    s4 = S.BizcardStore(DB)
    ym = card(s4, "가짜마", "가짜사", "010-0000-0301", faces=())
    s4.close()
    dd = dupes(fd)
    log = dd.jr.read()
    other = jpg(CARDS / P.HOLD_DIR / "가짜마_가짜사.jpg", "yellow")          # 끝난 병합이 뺀, 이름이 같은 다른 사람의 사진
    log["moves"] = list(log["moves"]) + [(str(CARDS / "정리" / "옛_가짜마.jpg"), str(other))]
    dd.jr.update(log)
    os.remove(CARDS / "정리" / "가짜마_가짜사.jpg")                          # 이 명단의 앞면은 앱 밖에서 지워졌다
    dd.reload(); pump()
    s4 = S.BizcardStore(DB)
    skip = (dd._merged_away(),) if hasattr(dd, "_merged_away") else ()
    got = [r["id"] for r in HB.find(s4, dd.bak, *skip)]
    s4.close()
    chk(ym not in got and ("%d" % len(got) in dd.btn_hold.text() if got else not dd.btn_hold.isVisible()), "F 다른 병합의 사진을 이 명단의 것으로 보지 않는다", (dd.btn_hold.text(), ym, got))
    other.unlink()
    front = CARDS / "정리" / "가짜마_가짜사.jpg"
    jpg(CARDS / P.HOLD_DIR / "가짜마_가짜사.jpg", "pink")                    # 이번에는 정말 남은 사진(기록에 없음)
    log = dd.jr.read(); log["moves"] = [m for m in log["moves"] if m[1] != str(other)]; dd.jr.update(log)
    dd.reload(); pump()
    real_bak = HB.apply_backup

    def nobak(*a_, **k):
        raise sqlite3.OperationalError("disk I/O error")
    HB.apply_backup = nobak
    said.clear()
    dd.held_dlg = None
    QTest.mouseClick(dd.btn_hold, Qt.MouseButton.LeftButton)
    pump(lambda: dd.held_dlg is not None or not dd.working)
    d = dd.held_dlg
    if d is not None:
        for k in range(d.tree.topLevelItemCount()):
            d.tree.topLevelItem(k).setCheckState(0, Qt.CheckState.Checked)
        QTest.mouseClick(d.btn_ok, Qt.MouseButton.LeftButton)
        pump(lambda: not dd.working); pump()
    HB.apply_backup = real_bak
    chk(d is not None and front.exists() and any("백업" in s for s in said), "F 제자리로 돌리고, 병합 전 백업을 못 고친 것은 알린다", said)
    dd.close()

    print("\n=== G. 자르기 실패 ===")
    many = jpg(TMP / "multi" / "여러장.jpg")
    real_crop, k = MS.crop, [0]

    def crop(*a_, **kw):
        k[0] += 1
        if k[0] == 2:
            raise OSError("disk full")
        return real_crop(*a_, **kw)
    MS.crop = crop
    q = [[[10, 10], [150, 10], [150, 90], [10, 90]], [[170, 10], [320, 10], [320, 90], [170, 90]]]
    w = IM.SplitWorker([(str(many), q)])
    w.run()
    MS.crop = real_crop
    chk([p.name for p in (TMP / "multi").rglob("*") if p.is_file()] == [many.name], "G 도중에 실패하면 자른 조각을 남기지 않는다",
        [p.name for p in (TMP / "multi").rglob("*")])
    said.clear()
    dd = dupes(fd)
    dd._split_worker = w
    if hasattr(dd, "_multi_split_written"):
        dd._moving = None
        dd._multi_split_written([], [])
    chk(any("나누지 못했습니다" in s for s in said), "G 못 나눈 사진이 있다고 알린다", said)
    dd.close()

    print("\n=== H. 기록의 판 ===")
    import json
    from viewer.bizcard import movelog as ML
    forget()
    s4 = S.BizcardStore(DB)
    for nm, ph_ in (("가짜사람", "010-0000-0301"), ("가짜아", "010-0000-0302")):
        card(s4, nm, "가짜사A", ph_); y = card(s4, nm, "가짜사B", ph_)
    s4.close()
    dd = dupes(fd)
    log = dd.log_path
    put = lambda p, d: p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    meta = lambda: {x.name: x.read_bytes() for x in DB.parent.glob("bizcard.*") if "undo" in x.name or "hold_back" in x.name or "dupe_bak" in x.name}

    def same(what, f, r, m):
        chk(files() == f and rows() == r and meta() == m and not binned, "H " + what, (set(f) ^ set(files()), len(rows()), set(m) ^ set(meta()), binned))

    f4, r4 = files(), rows()
    merge(dd, only=[y])
    d = json.loads(log.read_text(encoding="utf-8"))
    chk(d.get("version") == getattr(ML, "VERSION", None) == 1, "H 기록에 판을 적는다", d.get("version"))
    dd.undo(ask=False); pump(lambda: not dd.working); pump()
    chk(files() == f4 and rows() == r4 and not log.exists(), "H 같은 판 — 되돌린다")
    merge(dd, only=[y])
    d = json.loads(log.read_text(encoding="utf-8")); d.pop("version", None)
    put(log, d)
    chk(dd.can_undo(), "H 판이 없는 옛 기록 — 되돌릴 수 있다")
    dd.undo(ask=False); pump(lambda: not dd.working); pump()
    chk(files() == f4 and rows() == r4 and not log.exists(), "H 판이 없는 옛 기록 — 되돌린다")

    merge(dd, only=[y])
    d = json.loads(log.read_text(encoding="utf-8"))
    for what, token in (("끝난 일", d["token"]), ("멈춘 일", "0" * 32)):
        put(log, dict(d, version=99, token=token))
        log.with_suffix(".part").write_text('["가", "나"]\n', encoding="utf-8")
        dd.close()
        said.clear(); binned.clear()
        dd = dupes(fd)
        f5, r5, m5 = files(), rows(), meta()
        chk(not said and dd.btn_undo.isVisible(), "H 새 판(%s) — 여는 것만으로는 묻지 않고 [병합 되돌리기] 는 보인다" % what, said)
        n_ = merge(dd)
        same("새 판(%s) — 병합하지 않고 기록·백업·보관 사진 그대로" % what, f5, r5, m5)
        chk(n_ == 0 and said and "업데이트" in said[-1], "H 새 판(%s) — 할 일을 알린다" % what, said[-1:])
        said.clear()
        dd.undo(ask=False); pump(lambda: not dd.working); pump()
        same("새 판(%s) — 되돌리지도 않는다" % what, f5, r5, m5)
        chk(said and "업데이트" in said[-1], "H 새 판(%s) — 되돌리기도 할 일을 알린다" % what, said[-1:])
        said.clear()
        dd._multi_chosen(types.SimpleNamespace(skipped=[], jobs=[("없음.jpg", [])]))
        same("새 판(%s) — 다중 명함 나누기도 시작하지 않는다" % what, f5, r5, m5)
        dd._drop_old_hold()
        same("새 판(%s) — 앞 보관 비우기가 건드리지 않는다" % what, f5, r5, m5)
    try:
        dd.jr.begin(); ok = False
    except Exception as e:
        ok = type(e).__name__ == "NewerLog"
    same("새 판 — 기록을 새로 시작할 수 없다(마지막 지킴이)", f5, r5, m5)
    chk(ok, "H 새 판 — begin 이 거절한다")

    held5 = [k for k in files() if P.HOLD_DIR in k]
    keep5 = meta()
    ML.forget(DB)                                      # zip 바꾸기·폴더 이전 — 지우지 않고 옆에 따로, 병합은 다시 된다
    m6 = meta()
    chk(sorted(v for v in m6.values()) == sorted(keep5.values()) and all(".newer" in k for k in m6) and all(k in files() for k in held5),
        "H 새 판 — 자료를 통째로 바꾸면 기록·백업을 지우지 않고 옆에 둔다", sorted(m6))
    dd.reload(); pump()
    card_n = len(rows())
    chk(not dd.can_undo() and merge(dd) > 0 and len(rows()) < card_n, "H 그 뒤 병합이 된다", (card_n, len(rows())))
    put(log, dict(json.loads(log.read_text(encoding="utf-8")), version=99))
    b7 = dd.bak.read_bytes()
    ML.relocate(DB, str(CARDS), str(TMP / "딴곳"))
    chk(not log.exists() and not dd.bak.exists() and b7 in meta().values() and set(m6) < set(meta()), "H 새 판 — 폴더 이전도 옆에 두고 앞서 둔 것을 덮지 않는다", sorted(meta()))

    hb = dd.jr_hold.path
    put(hb, {"version": 99, "token": "x", "moves": []})
    dd.reload(); pump(); said.clear()
    f5, r5, m5 = files(), rows(), meta()
    chk(dd.btn_hold.isVisible(), "H 새 판 '보관에 남은 명단' 기록 — 단추가 보인다")
    dd.show_held(); pump(lambda: not dd.working)
    chk(not dd.put_held([{"id": 1, "files": [], "cols": {}}]) and not dd.working, "H 새 판 '보관에 남은 명단' — 옮기지 않는다")
    same("새 판 '보관에 남은 명단' 기록 그대로", f5, r5, m5)
    chk(said and "업데이트" in said[-1], "H 새 판 '보관에 남은 명단' — 할 일을 알린다", said[-1:])
    dd.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
print("FAILURES: %d" % len(fails))
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
