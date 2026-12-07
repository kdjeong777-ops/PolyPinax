# -*- coding: utf-8 -*-
"""명함 OCR 관리 — 새 명함끼리 중복(적용 전) (명함 SOT §5.10 '새 명함끼리 중복', 명함찾기 SOT §5.24.8·§5.30, 261129-23)
— 가짜 명함 그림·임시 폴더·임시 DB·시험용 휴지통만. 인식은 캐시에 미리 넣은 가짜 결과(OCR 을 기다리지 않게).

A 읽기가 끝나면 저절로 새 명함 중복 창 — 묶기는 배경 일꾼, 이미 적용한 명함은 빼고 묶음
B 대표 = 확인·채운 칸이 많은 줄 · 처음 할 일(확실 → 합치기, 이름·회사만 → 따로 둠) · 그림 쓰임(같은 면 두 번 → 버림, 다른 면 → 뒷면)
C [확인 표에 반영] — 표에만: 합치기는 대표 줄에 둘째 번호·메일·뒷면 '넣음', 나머지 줄 빠짐·다시 훑어도 안 나옴, 원본·기록은 [적용] 때(261129-24)
G [중복 검사] ▸ 중복 정리 되돌리기 — 뺀 줄·대표 줄이 정리 전으로
E [적용] — 뒷면 정리본·인물 사진(두 번 적용해도 하나)·뺀 원본 휴지통, 휴지통에 못 보낸 묶음은 기록 없이 그대로 두었다가 다음 [적용] 때
D 변경 기록 '적용 전 정리' — 휴지통에 보낸 줄마다 남고 되살리면 그림 없는 명함
F 따로 둔 묶음은 저절로 다시 안 뜨고 [중복 검사] 로는 다시 · 중복 없으면 안 뜸
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path
from PIL import Image, ImageDraw

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_newdupe_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_newdupe_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
TR = TMP / "trash"
TR.mkdir()
import viewer.widgets.bookmark_tree as _btm
_btm._trash_fn = lambda: (lambda p: shutil.move(p, str(TR / Path(p).name)))     # 시험용 휴지통
asked = []
for nm in ("information", "warning"):
    setattr(QMessageBox, nm, staticmethod(lambda *a, **k: (asked.append(a[1] if len(a) > 1 else ""), QMessageBox.StandardButton.Ok)[1]))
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


def pic(path, shade):
    im = Image.new("RGB", (900, 520), (255, 255, shade))
    ImageDraw.Draw(im).rectangle((40, 40, 300 + shade, 200), outline="black", width=4)   # 그림마다 다른 바이트(지문)
    im.save(path, quality=90)


def fake_res(d):
    """가짜 인식 결과 — 지금 규칙의 다시 매기기(`rescore`)가 후보에 있는 이름·회사만 남기므로 후보도 넣는다."""
    r = dict(d, need_check=[])
    r["name_cands"] = [{"text": d["name"], "score": 1.0}] if d.get("name") else []
    r["company_cands"] = [{"text": d["company"], "score": 1.0}] if d.get("company") else []
    return r


try:
    from viewer.bizcard import importer as IM, store as S, multisplit as M, history as H, people as P
    from viewer.bizcard.store import source_sig
    F = TMP / "cards"
    F.mkdir()
    # 파일 이름 → 가짜 인식 결과
    CARDS = {
        "가짜1.jpg": {"name": "가짜일", "company": "가짜상사", "phones": [["cell", "010-0000-0001"]], "emails": ["one@example.com"]},
        "가짜1_두번.jpg": {"name": "가짜일", "company": "", "phones": [["cell", "010-0000-0001"]], "emails": []},
        "가짜2.jpg": {"name": "가짜이", "company": "가짜상사", "phones": [["cell", "010-0000-0002"], ["work", "02-0000-0002"]], "emails": []},
        "가짜2_영문.jpg": {"name": "Gazza Two", "company": "Fake Co", "phones": [["cell", "010-0000-0002"]], "emails": ["two@example.com"]},
        "가짜4a.jpg": {"name": "가짜사", "company": "", "phones": [["cell", "010-0000-0004"]], "emails": []},
        "가짜4b.jpg": {"name": "가짜사", "company": "", "phones": [["cell", "010-0000-0004"]], "emails": []},
        "가짜5_옛.jpg": {"name": "가짜오", "company": "", "phones": [["cell", "010-0000-0005"]], "emails": []},
        "가짜5_새.jpg": {"name": "가짜오", "company": "", "phones": [["cell", "010-0000-0005"]], "emails": []},
        "가짜6.jpg": {"name": "가짜육", "company": "가짜물산", "phones": [], "emails": []},
        "가짜6b.jpg": {"name": "가짜육", "company": "가짜물산", "phones": [], "emails": []},
        "가짜7.jpg": {"name": "가짜칠", "company": "", "phones": [["cell", "010-0000-0007"]], "emails": []},
    }
    for i, n in enumerate(CARDS):
        pic(F / n, 10 + i * 9)
    db = TMP / "local" / "bizcard.db"
    st = S.BizcardStore(db)
    seen = {}
    for it in IM.scan_folder(str(F)):
        res = fake_res(CARDS[os.path.basename(it.front)])
        st.recog_put(it.key, source_sig([it.pdf, it.front, it.back]), res)
        seen[os.path.normcase(os.path.abspath(it.front))] = source_sig([it.front])   # 다중 명함 세기는 건너뜀
    st.meta_set(M.SEEN_KEY, seen)
    old5 = str(F / "가짜5_옛.jpg")
    st.upsert({"front": str(TMP / "정리_가짜오.jpg"), "back": "", "src_key": os.path.normcase(os.path.abspath(old5)), "src_pdf": "",
               "name": "가짜오", "company": "", "title": "", "dept": "", "phones": [["cell", "010-0000-0005"]], "emails": [], "urls": [],
               "address": "", "en": {}, "tags": ["명함"], "scanned": "", "top1": None, "memo": ""})   # 이미 [적용] 한 명함
    st.close()

    from viewer.widgets import bizcard_import_dialog as BD
    BD.BizcardImportDialog.ASK_MEMO = False   # [적용] 뒤 명단 메모 물음(261207-18)은 test_bizcard_memo_261207 이 본다
    print("=== A 읽기가 끝나면 저절로 ===")
    dlg = BD.BizcardImportDialog(str(F), None, db=db)
    dlg.show()
    chk(pump_until(lambda: getattr(dlg, "newdupe_dlg", None) is not None and dlg.newdupe_dlg.isVisible(), 60),
        "A 읽기가 끝나면 새 명함 중복 창이 저절로 뜸")
    nd = getattr(dlg, "newdupe_dlg", None)
    chk(isinstance(getattr(dlg, "_nd_worker", None), BD._NewDupeWorker), "A 묶기는 배경 일꾼(_NewDupeWorker)")
    names = [[c["name"] for c in g["cards"]] for g in (nd.groups if nd else [])]
    chk(len(names) == 4, "A 묶음 넷(같은 면 두 번·앞/영문·같은 사진 둘·이름+회사)", str(names))
    chk(not any("가짜오" in g for g in names), "A 이미 적용한 명함과는 여기서 묶지 않음(적용 뒤 기존 명단 검토 몫)", str(names))

    print("\n=== B 대표·처음 할 일·그림 쓰임 ===")
    gi = {g["cards"][0]["name"]: i for i, g in enumerate(nd.groups)}
    g1, g2, g4, g6 = gi.get("가짜일"), gi.get("가짜이"), gi.get("가짜사"), gi.get("가짜육")
    chk(None not in (g1, g2, g4, g6), "B 대표 = 채운 칸이 많은 줄(가짜일·가짜이)", str(list(gi)))
    chk(nd.act[g1] == "merge" and nd.act[g2] == "merge" and nd.act[g6] == "keep",
        "B 처음 할 일 — 확실하면 합치기, 이름·회사만이면 따로 둠", str(nd.act))
    o1 = nd.others(g1)[0]["id"]
    o2 = nd.others(g2)[0]["id"]
    chk(nd.uses[g1][o1] == "drop" and nd.uses[g2][o2] == "back", "B 그림 쓰임 — 같은 면 두 번은 버림, 다른 면은 뒷면", str(nd.uses))
    nd.set_use(g1, o1, "photo")                                 # 인물 사진으로 바꿔 봄(바꿀 수 있게)
    nd.set_action(g4, "delete")
    chk(nd.uses[g1][o1] == "photo" and nd.act[g4] == "delete", "B 쓰임·할 일을 바꿈")
    plan2 = nd.plan(g2)
    chk("two@example.com" in plan2["fields"]["emails"] and len(plan2["fields"]["phones"]) == 2, "B 합친 값 = merge_plan(메일·번호 모두)",
        str(plan2["fields"]["phones"]))

    print("\n=== C [확인 표에 반영] — 표에만, 지우는 것은 [적용] 때 ===")
    n0 = dlg.table.rowCount()

    def reflect():
        nd.confirm(ask=False)
        pump_until(lambda: not nd.isVisible(), 5)
    reflect()
    rows = {os.path.basename(it.front): r for r, it in enumerate(dlg._items)}
    chk(dlg.table.rowCount() == n0 - 3 and "가짜1_두번.jpg" not in rows and "가짜2_영문.jpg" not in rows and "가짜4b.jpg" not in rows,
        "C 합친 줄·지운 줄은 표에서 빠짐", "%d→%d %s" % (n0, dlg.table.rowCount(), sorted(rows)))
    v2 = dlg._row_values(rows["가짜2.jpg"])
    chk("two@example.com" in v2["emails"] and v2["back"].endswith("가짜2_영문.jpg") and v2["keep_back"] and dlg.cell(rows["가짜2.jpg"], BD.C_BACK) == "넣음",
        "C 대표 줄에 둘째 메일·뒷면 '넣음'", str((v2["emails"], os.path.basename(v2["back"]), v2["keep_back"])))
    v1 = dlg._row_values(rows["가짜1.jpg"])
    chk(v1["photo_src"] and v1["photo_src"][0].endswith("가짜1_두번.jpg"), "C 인물 사진으로 고른 그림을 기억", str(v1["photo_src"]))
    chk((F / "가짜4b.jpg").exists() and (F / "가짜2_영문.jpg").exists(), "C 지우기·합치기 모두 원본은 [적용] 때까지 둠(261129-24)")
    keys = {os.path.basename(it.front) for it in dlg._scan()}
    chk("가짜2_영문.jpg" not in keys and "가짜4b.jpg" not in keys and "가짜2.jpg" in keys, "C 다시 훑어도 뺀 원본은 안 나옴", str(sorted(keys)))
    chk("가짜이" in dlg.cell(rows["가짜2.jpg"], BD.C_NAME) and dlg.table.item(rows["가짜2.jpg"], BD.C_MAIL).font().bold(),
        "C 합친 칸은 사람이 확인한 칸(굵게)")
    st = S.BizcardStore(db)
    chk(not [e for e in H.entries(st, time.time() - 600, time.time() + 5) if e.get("newcard")], "C [적용] 전에는 변경 기록에 남기지 않음")
    st.close()
    chk(len(dlg.pending_dupes()) == 3, "C 되돌릴 정리 셋(대표 줄)", str(len(dlg.pending_dupes())))

    print("\n=== G 중복 정리 되돌리기 ===")
    dlg._fill_dupe_menu()
    acts = [a.text() for a in dlg._dupe_menu.actions()]
    # 261205-3(디자인 SOT §2.25 R1): [중복 검사] 는 분할 단추 — 본체 = 중복 검사, ▾ = 되돌리기만
    chk(acts[:1] and acts[0].startswith("중복 정리 되돌리기 (3") and dlg._dupe_menu.actions()[0].isEnabled()
        and dlg.btn_dupe.popupMode() == dlg.btn_dupe.ToolButtonPopupMode.MenuButtonPopup,
        "G [중복 검사] 분할 단추 ▾ 에 '중복 정리 되돌리기 (3묶음)'", str(acts))
    chk(dlg.undo_dupes(ask=False) == 3, "G 되돌림")
    pump_until(lambda: dlg._worker is not None and dlg._worker.done_event.is_set() and not dlg._drain.isActive(), 60)
    pump_until(lambda: getattr(dlg, "newdupe_dlg", None) is not None and dlg.newdupe_dlg is not nd and dlg.newdupe_dlg.isVisible(), 30)
    rows = {os.path.basename(it.front): r for r, it in enumerate(dlg._items)}
    chk(dlg.table.rowCount() == n0 and "가짜2_영문.jpg" in rows and "가짜4b.jpg" in rows, "G 뺀 줄이 표에 돌아옴", "%d %s" % (dlg.table.rowCount(), sorted(rows)))
    chk("two@example.com" not in dlg._row_values(rows["가짜2.jpg"])["emails"] and not dlg.pending_dupes(), "G 대표 줄도 정리 전으로")
    nd = dlg.newdupe_dlg                                          # 읽기가 끝나 다시 저절로 뜬 창 — 같은 선택으로 다시 반영
    gi = {g["cards"][0]["name"]: i for i, g in enumerate(nd.groups)}
    g1, g4 = gi["가짜일"], gi["가짜사"]
    nd.set_use(g1, nd.others(g1)[0]["id"], "photo")
    nd.set_action(g4, "delete")
    reflect()

    print("\n=== E [적용] — 휴지통에 못 보낸 묶음은 그대로·기록 없음 ===")
    from PyQt6.QtCore import Qt as _Qt
    for r, it in enumerate(dlg._items):                          # 따로 둔 묶음(가짜육)은 적용하지 않음 — F 에서 다시 봄
        if os.path.basename(it.front).startswith("가짜6"):
            dlg.table.item(r, BD.C_ON).setCheckState(_Qt.CheckState.Unchecked)
    real_tf = _btm._trash_fn

    def flaky():
        def f(p):
            if "가짜4b" in p:
                raise PermissionError("잡힘")                   # 다른 프로그램이 연 원본 흉내
            shutil.move(p, str(TR / Path(p).name))
        return f
    _btm._trash_fn = flaky
    import viewer.pathutil as _pu
    _twf = _pu.trash_when_free
    _pu.trash_when_free = lambda p, fn, *a, **k: fn(p)            # 다시 시도 기다림 없이
    dlg._apply()
    pump_until(lambda: getattr(dlg, "applied", None) is not None, 60)
    st = S.BizcardStore(db)
    c2 = st.card_by_src(os.path.normcase(os.path.abspath(str(F / "가짜2.jpg")))) or st.card_by_src(str(F / "가짜2.jpg"))
    c1 = st.card_by_src(os.path.normcase(os.path.abspath(str(F / "가짜1.jpg")))) or st.card_by_src(str(F / "가짜1.jpg"))
    chk(c2 is not None and c2.get("back") and os.path.exists(c2["back"]) and "two@example.com" in (c2.get("emails") or []),
        "E 대표는 합친 값·뒷면 정리본으로 적용", str((c2 or {}).get("emails")))
    chk(c1 is not None and len(P.person_photos(c1["front"])) == 1, "E 인물 사진으로 고른 그림이 인물 사진 자리에",
        str(P.person_photos((c1 or {}).get("front"))))
    chk(not (F / "가짜2_영문.jpg").exists() and not (F / "가짜1_두번.jpg").exists() and (TR / "가짜2_영문.jpg").exists(),
        "E 뺀 원본은 [적용] 뒤 휴지통")
    ents = [e for e in H.entries(st, time.time() - 600, time.time() + 5) if e.get("newcard")]
    chk(len(ents) == 2 and (F / "가짜4b.jpg").exists() and [it.front for it in dlg.pending_dupes()] == [str(F / "가짜4a.jpg")],
        "E 휴지통에 못 보낸 지우기는 기록하지 않고 그대로 둠(다음 [적용] 때 다시)", str([e["name"] for e in ents]))
    st.close()
    chk(not dlg._row_values(dlg._row_of(next(it for it in dlg._items if it.front.endswith("가짜1.jpg"))))["photo_src"],
        "E 다시 [적용] 해도 인물 사진을 또 넣지 않음(쓰임 걷음)")
    _btm._trash_fn = real_tf
    dlg.applied = None
    dlg._apply()
    pump_until(lambda: getattr(dlg, "applied", None) is not None, 60)
    _pu.trash_when_free = _twf
    chk(not (F / "가짜4b.jpg").exists() and (TR / "가짜4b.jpg").exists() and not dlg.pending_dupes(), "E 다시 [적용] 하면 남은 지우기도 확정")
    st = S.BizcardStore(db)
    chk(len(P.person_photos(c1["front"])) == 1, "E 두 번 [적용] 해도 인물 사진은 하나")

    print("\n=== D 변경 기록 '적용 전 정리' ===")
    ents = [e for e in H.entries(st, time.time() - 600, time.time() + 5) if e.get("newcard")]
    chk(len(ents) == 3 and all(e["srcs"] == {"merge"} and e["kind"] == "delete" for e in ents), "D 합치거나 지운 줄 셋이 휴지통 뒤 기록에(출처 합치기)",
        str([(e["name"], e["srcs"]) for e in ents]))
    e2 = next((e for e in ents if e["name"] == "Gazza Two"), None)
    before = st.con.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
    nrest = H.restore(st, [e2]) if e2 else 0
    got = st.con.execute("SELECT front, name FROM cards WHERE name='Gazza Two'").fetchone()
    chk(nrest == 1 and got and str(got[0]).startswith("contact:") and st.con.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == before + 1,
        "D 되살리면 그림 없는 명함으로", str(got))
    st.close()

    print("\n=== F 따로 둠·[중복 검사] ===")
    dlg.newdupe_dlg = None
    dlg.newdupe_n = None
    dlg.check_new_dupes(manual=False)
    pump_until(lambda: dlg.newdupe_n is not None, 10)
    chk(dlg.newdupe_n == 0 and dlg.newdupe_dlg is None, "F 따로 둔 묶음은 저절로 다시 안 뜸", str(dlg.newdupe_n))
    dlg.check_new_dupes(manual=True)
    pump_until(lambda: dlg.newdupe_dlg is not None and dlg.newdupe_dlg.isVisible(), 10)
    chk(dlg.newdupe_dlg is not None and len(dlg.newdupe_dlg.groups) == 1, "F [중복 검사] 로는 따로 둔 묶음도 다시")
    n_before = len(dlg._items)
    if dlg.newdupe_dlg is not None:
        dlg.newdupe_dlg.reject()
        pump_until(lambda: not dlg.newdupe_dlg.isVisible(), 5)
    chk(dlg.newdupe_dlg is not None and n_before == len(dlg._items) and dlg.newdupe_dlg.done_choices is None,
        "F [닫기] 는 아무것도 바꾸지 않음")
    dlg.close()

    print("\n=== F2 중복 없으면 안 뜸 ===")
    G = TMP / "cards2"
    G.mkdir()
    st = S.BizcardStore(db)
    base = {"가짜8.jpg": {"name": "가짜팔", "phones": [["cell", "010-0000-0008"]]}, "가짜9.jpg": {"name": "가짜구", "phones": [["cell", "010-0000-0009"]]}}
    for i, n in enumerate(base):
        pic(G / n, 200 + i)
    seen2 = dict(st.meta_get(M.SEEN_KEY) or {})
    for it in IM.scan_folder(str(G)):
        st.recog_put(it.key, source_sig([it.pdf, it.front, it.back]), fake_res(dict(base[os.path.basename(it.front)], emails=[])))
        seen2[os.path.normcase(os.path.abspath(it.front))] = source_sig([it.front])
    st.meta_set(M.SEEN_KEY, seen2)
    st.close()
    d2 = BD.BizcardImportDialog(str(G), None, db=db)
    d2.show()
    pump_until(lambda: getattr(d2, "newdupe_n", None) is not None, 60)
    chk(d2.newdupe_n == 0 and getattr(d2, "newdupe_dlg", None) is None, "F2 중복이 없으면 창을 띄우지 않음", str(getattr(d2, "newdupe_n", None)))
    d2.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
