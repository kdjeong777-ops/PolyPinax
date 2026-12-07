# -*- coding: utf-8 -*-
"""새 명함 추가 — 단계 창 (명함 SOT §5.36, D36, 261207-30 · 모양 디자인 SOT §2.28).
가짜 명함 그림·임시 명함 폴더·임시 명함 DB·시험 프로필만(명함 SOT §2.1 — 실제 명함 값 없음). OCR 은 가짜 결과로 바꿔 끼운다.

사용자 원문(요지): "새명함 추가시 좌측에 항목제목, 우측에 해당 작업내용 … 입력 → 이미지 분석 → 새명함 만들기(다듬기·내용 확인) → 중복 검사 →
새명함 입력(메모는 자동으로 뜨지 않고 버튼 — 선택 없으면 전체, 선택하면 선택한 명함만)"
결정: 새 창(왼쪽 단계 목록·지금 단계 둥근 강조·이전 단계로 가면 고친 것으로 다시) · 지금 창(다중 확인·확인 표·중복 창)을 오른쪽에 넣어 다시 씀 ·
중복은 한 단계(이번 명함끼리 + 기존) · 메모 자동 물음 없앰 · 다듬기 = 90도 돌리기·모서리 끌기·삭제.

A 여는 곳 — 명함찾기 ≡ 메뉴 '새 명함 추가' 를 실제로 눌러 단계 창(하나만) · 왼쪽 단계 7줄(머리 줄 '새 명함 만들기'·들여 쓴 둘) · 지금 단계 강조(둥근 모서리) ·
  기본 단추 없음 · 아무것도 넣지 않으면 [다음] 꺼짐 · 명함 OCR 관리 [새 명함 추가] 도 같은 창
B 1 입력 — 사진 셋 복사(명함 폴더 맨 위, 원본 그대로) · 목록 셋 · [직접 입력] 창에는 [명함 사진으로 입력] 이 없음
C 2 이미지 분석 — 한 장 명함 1·여러 장 3 테두리, 명함 아닌 사진은 체크 꺼짐 + '명함 아님' · 다중 확인 창이 오른쪽 칸 안(창 아님, 단추 줄 없음)
D 3-1 다듬기 — 자르면 명함 4장·원본은 '다중 원본' · [이전] 이면 조각을 지우고 원본 제자리, 고친 테두리·체크는 기억 · 다시 [다음] ·
  돌리기(가로·세로 바뀜) · 모서리 고치기(다시 자름) · 뒷면으로(_1·_2) · 짝 풀기 · 삭제(휴지통)
E 3-2 내용 확인 — 확인 표가 오른쪽 칸 안([적용]·[닫기] 숨김), 이번 명함만 · [다음] = 적용 → 명함 DB · 명함 아닌 복사본은 휴지통 · 앞 단계 잠김
F 4 중복 검사 — 이번 명함과 기존 명단의 같은 사람 → 중복 창이 오른쪽 칸 안(닫기·다중 명함 찾기 숨김) · 병합 → [다음] 이면 남긴 명함으로 · 내용 확인도 잠김
G 5 새 명함 목록 — 표 · 자동 메모 창 없음 · [메모 추가] 고른 것 없으면 전체 · 고르면 그것만 · 우클릭 '메모 추가 (n명)' · [마침] → 명함찾기가 첫 명함을 고름
H 닫기 — 적용 전에 닫으면 '들인 사진 n장을 명함 폴더에서 뺄까요' → [예] 면 복사본 휴지통(원본 그대로)
수정 전 코드: `bizcard_add_wizard` 가 없고 메뉴는 '새 명단 입력' 이라 모두 실패.
"""
import os, sys, tempfile, time, json, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(600, exit=True)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu, QPushButton, QDialog
from PyQt6.QtTest import QTest
from PIL import Image, ImageDraw, ImageFont

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_wizard_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_wizard_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
(TMP / "local").mkdir()
import modal_guard
modal_guard.install(label=lambda: "새 명함 추가", echo=False)   # 뜻밖의 모달은 닫고 실패로(수정 전 코드가 멈추지 않게)
ASKED, INFOS = [], []
ANSWER = {"q": QMessageBox.StandardButton.Yes}
QMessageBox.question = staticmethod(lambda *a, **k: (ASKED.append(a[2] if len(a) > 2 else ""), ANSWER["q"])[1])
for _nm in ("information", "warning"):
    setattr(QMessageBox, _nm, staticmethod(lambda *a, **k: (INFOS.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Ok)[1]))
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=lambda: False, timeout=20.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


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


SRC = TMP / "자료"
SRC.mkdir()
one = SRC / "새_한장.jpg"
bg = Image.new("RGB", (1600, 1100), (40, 40, 45))
bg.paste(card(7001), (250, 230))
bg.save(one, quality=90)
multi = SRC / "새_여러장.jpg"
big = Image.new("RGB", (2600, 1700), (40, 40, 45))
for k, (x, y) in enumerate(((100, 100), (1400, 100), (100, 950))):
    big.paste(card(7101 + k), (x, y))
big.save(multi, quality=90)
photo = SRC / "풍경.jpg"
ph = Image.new("RGB", (1200, 900))
ph.putdata([((x * 255) // 1200, (y * 255) // 900, 120) for y in range(900) for x in range(1200)])
ph.save(photo, quality=90)
FOLD = TMP / "명함"
FOLD.mkdir()
db = TMP / "local" / "bizcard.db"

from viewer.bizcard import store as S, people as P, importer as IM, recognize as R, face_thumb as FT
FT._no_detector = True
st = S.BizcardStore(db)
OLD = P._insert_contact(st, {"name": "가짜기존", "phones": [("cell", "010-0000-0001")], "emails": ["old@example.com"]}, ["명함"])
st.con.commit()
st.close()


import threading
_NAMES, _GIVEN, _LK = ["갑가짜", "을가짜", "병가짜", "정가짜", "무가짜", "기가짜"], {}, threading.Lock()


def fake_recognize(path, ui_lang="ko"):                 # 가짜 OCR — 한 장 명함 조각은 기존 명단과 같은 사람, 나머지는 서로 다른 가짜 이름
    b = os.path.basename(str(path))
    if "한장" in b:
        return R.CardResult(name="가짜기존", company="가짜상사", phones=[("cell", "010-0000-0001")], sources={"front": str(path)})
    with _LK:
        k = _GIVEN.setdefault(b, len(_GIVEN))
    return R.CardResult(name=_NAMES[k % len(_NAMES)], company="가짜상사", phones=[("cell", "010-0000-%04d" % (200 + k))],
                        sources={"front": str(path)})
IM.R.recognize = fake_recognize


class Host:
    def __init__(self):
        self._thread_keep = []


from viewer.widgets import bizcard_find_dialog as FD
host = Host()
fd = FD.BizcardFindDialog(None, db=db, host=host)
host.find_dlg = fd
fd._bz_folder = str(FOLD)
fd.resize(1100, 760)
fd.show()
pump(timeout=0.5)

try:
    # ── A ──
    print("=== A. 여는 곳·단계 목록 ===")
    act = getattr(fd, "act_new_card", None)
    fd.main_menu.aboutToShow.emit()
    chk(act is not None and act.text() == "새 명함 추가", "A ≡ 메뉴 '새 명함 추가'", act.text() if act else None)
    if act is not None:
        act.trigger()
    w = getattr(fd, "add_wizard", None)
    chk(w is not None and pump(lambda: w.isVisible(), 5), "A 누르면 새 명함 추가 단계 창")
    from viewer.widgets import bizcard_add_wizard as AW
    AW.CardAddWizard.ANALYZE_OCR = staticmethod(lambda im: "")
    act.trigger()
    chk(fd.add_wizard is w and len([x for x in QApplication.topLevelWidgets() if isinstance(x, AW.CardAddWizard) and x.isVisible()]) == 1,
        "A 다시 눌러도 창은 하나")
    rows = [w.steps.item(r).text() for r in range(w.steps.count())]
    chk([r.strip() for r in rows] == ["입력", "이미지 분석", "새 명함 만들기", "명함 다듬기", "내용 확인", "중복 검사", "새 명함 목록"]
        and rows[3].startswith("    ") and rows[4].startswith("    ") and not rows[2].startswith(" "),
        "A 왼쪽 단계 7줄(머리 줄·들여 쓴 둘)", str(rows))
    chk(w.steps.currentRow() == 0 and "border-radius" in w.steps.styleSheet() and ":selected" in w.steps.styleSheet(),
        "A 지금 단계(입력) 강조 — 둥근 모서리")
    chk(not w.btn_next.isEnabled() and not any(b.isDefault() or b.autoDefault() for b in w.findChildren(QPushButton)),
        "A 넣은 것이 없으면 [다음] 꺼짐·기본 단추 없음")
    from viewer.widgets import bizcard_import_dialog as BD
    idlg = BD.BizcardImportDialog(str(FOLD), None, db=db)
    idlg._mw = host
    chk(idlg.btn_manual.text() == "새 명함 추가" and idlg.new_manual() is w, "A 명함 OCR 관리 [새 명함 추가] 도 같은 단계 창")
    idlg._closing = True
    idlg.close()

    # ── B ──
    print("=== B. 1 입력 ===")
    nd = w.manual()
    chk(nd is not None and not nd.btn_read.isVisible() and nd.isVisible(), "B [직접 입력] 창에는 [명함 사진으로 입력] 이 없음")
    if nd is not None:
        nd.reject()
    pump(timeout=0.2)
    chk(w.copy_in([str(one), str(multi), str(photo)]) and pump(lambda: not w.busy and len(w.files) == 3, 20),
        "B 사진 셋 복사", str(w.files))
    chk(all(os.path.dirname(p) == str(FOLD) for p in w.files) and all(p.exists() for p in (one, multi, photo))
        and w.lst_in.count() == 3 and w.btn_next.isEnabled(), "B 명함 폴더 맨 위에 복사·원본 그대로·목록 셋·[다음] 켜짐")

    # ── C ──
    print("=== C. 2 이미지 분석 ===")
    w.next()
    chk(w.page == AW.P_ANALYZE and w.steps.currentRow() == 1, "C 이미지 분석 단계(왼쪽 강조 이동)")
    chk(pump(lambda: not w.busy and w.multi is not None, 60), "C 분석 끝 → 다중 확인 화면")
    stt = {os.path.basename(p): (len(q), on) for p, q, on in w.multi.state()} if w.multi else {}
    chk(stt.get("새_한장.jpg") == (1, True) and stt.get("새_여러장.jpg") == (3, True) and stt.get("풍경.jpg", (0, False))[1] is False,
        "C 한 장 1·여러 장 3·명함 아닌 사진은 체크 꺼짐", str(stt))
    lbl = [w.multi.list.item(i).text() for i in range(w.multi.list.count())] if w.multi else []
    chk(any("풍경" in t and "명함 아님" in t for t in lbl), "C 명함 아닌 사진에 '명함 아님'", str(lbl))
    chk(w.multi is not None and not w.multi.isWindow() and not w.multi.btn_ok.isVisible() and w.multi.isVisible(),
        "C 다중 확인 창이 오른쪽 칸 안(창 아님·단추 줄 없음)")

    # ── D ──
    print("=== D. 3-1 다듬기 ===")
    w.next()
    chk(pump(lambda: not w.busy and w.page == AW.P_TRIM, 30) and len(w.cards) == 4, "D 명함 4장으로 자름", str(len(w.cards)))
    m_copy = [p for p in w.files if "여러장" in p][0]
    chk(not os.path.exists(m_copy) and os.path.exists(w.cut[m_copy]["orig"]) and "다중 원본" in w.cut[m_copy]["orig"],
        "D 원본은 '다중 원본' 으로")
    pieces = [c["front"] for c in w.cards]
    # 테두리 하나를 고쳐 둔 뒤 [이전]
    q_old = [list(map(list, q)) for q in w.cut[m_copy]["quads"]]
    w.btn_prev.click()
    chk(pump(lambda: not w.busy and w.page == AW.P_ANALYZE, 20), "D [이전] → 이미지 분석")
    chk(os.path.exists(m_copy) and not any(os.path.exists(p) for p in pieces), "D 조각은 지우고 원본은 제자리",
        str((getattr(w, "last_undo", None), os.path.exists(m_copy), [os.path.basename(p) for p in pieces if os.path.exists(p)])))
    stt2 = {os.path.basename(p): (q, on) for p, q, on in w.multi.state()}
    chk(stt2.get("새_여러장.jpg", (None,))[0] == q_old and stt2.get("풍경.jpg", (0, True))[1] is False,
        "D 고친 테두리·체크는 기억", str({k: (len(v[0]), v[1]) for k, v in stt2.items()}))
    w.next()
    chk(pump(lambda: not w.busy and w.page == AW.P_TRIM, 30) and len(w.cards) == 4, "D 다시 [다음] → 4장")
    pump(lambda: getattr(w, "thumbs_ready", False), 10)
    w.lst_cards.setCurrentRow(0)
    p0 = w.cards[0]["front"]
    s0 = Image.open(p0).size
    w.rotate(90)
    pump(lambda: not w.busy, 10)
    s1 = Image.open(p0).size
    chk(s1 == (s0[1], s0[0]), "D 돌리기 — 가로·세로 바뀜", str((s0, s1)))
    w.rotate(-90)
    pump(lambda: not w.busy, 10)
    w.lst_cards.setCurrentRow(1)
    c1 = w.cards[1]
    q = w.cut[c1["src"]]["quads"][c1["qi"]]
    small_q = [[q[0][0] + 60, q[0][1] + 60], [q[1][0] - 60, q[1][1] + 60], [q[2][0] - 60, q[2][1] - 60], [q[3][0] + 60, q[3][1] - 60]]
    b1 = Image.open(c1["front"]).size
    chk(w.recorner(small_q) and pump(lambda: not w.busy, 10), "D 모서리 고치기 — 다시 자름")
    a1 = Image.open(c1["front"]).size
    chk(a1[0] < b1[0] and a1[1] < b1[1], "D 고친 테두리대로 작아짐", str((b1, a1)))
    from viewer.widgets.bizcard_multi_dialog import BoxView
    bv = BoxView()
    bv.resize(400, 300)
    from PyQt6.QtGui import QImage
    bv.set_photo(QImage(400, 300, QImage.Format.Format_RGB888), (400, 300), [[[50, 50], [350, 50], [350, 250], [50, 250]]])
    bv.sel = 0
    NOMOD = Qt.KeyboardModifier.NoModifier
    QTest.mousePress(bv, Qt.MouseButton.LeftButton, NOMOD, bv.to_screen(50, 50).toPoint())
    QTest.mouseMove(bv, bv.to_screen(80, 90).toPoint())
    QTest.mouseRelease(bv, Qt.MouseButton.LeftButton, NOMOD, bv.to_screen(80, 90).toPoint())
    chk(abs(bv.quads[0][0][0] - 80) < 3 and abs(bv.quads[0][0][1] - 90) < 3 and bv.quads[0][2] == [350, 250],
        "D 모서리 끌기 — 그 모서리만 움직임(마우스)", str(bv.quads))
    w.lst_cards.setCurrentRow(2)                      # 셋째 명함을 둘째의 뒷면으로
    chk(w.pair() and pump(lambda: not w.busy, 10), "D 뒷면으로")
    c = w.cards[1]
    chk(len(w.cards) == 3 and c["front"].endswith("_1.jpg") and c["back"].endswith("_2.jpg")
        and os.path.exists(c["front"]) and os.path.exists(c["back"]), "D 짝 — <이름>_1·_2", str(c))
    back_row = [r for r in range(w.lst_cards.count()) if w.lst_cards.item(r).data(AW.ROLE) == (1, "back")]
    w.lst_cards.setCurrentRow(back_row[0] if back_row else -1)
    chk(w.unpair() and pump(lambda: not w.busy, 10) and len(w.cards) == 4 and not w.cards[1]["back"]
        and os.path.exists(w.cards[2]["front"]), "D 짝 풀기 — 따로 명함")
    w.lst_cards.setCurrentRow(w.lst_cards.count() - 1)
    gone = w.cards[-1]["front"]
    chk(w.delete_card() and len(w.cards) == 3 and not os.path.exists(gone), "D 삭제 — 휴지통")

    # ── E ──
    print("=== E. 3-2 내용 확인 ===")
    w.next()
    imp = w.imp
    chk(w.page == AW.P_OCR and imp is not None and not imp.isWindow() and not imp.btn_apply.isVisible(), "E 확인 표가 오른쪽 칸 안([적용] 숨김)")
    chk(pump(lambda: imp._worker is not None and imp._worker.done_event.is_set() and imp.table.rowCount() == 3
             and not imp._pending and all(it.result for it in imp._items), 60),
        "E 이번 명함 셋만 읽음", str(imp.table.rowCount()))
    for r in range(imp.table.rowCount()):               # 이름 칸을 사람이 고친 것처럼(빈 이름 줄은 적용되지 않는다 — 다른 명함 검사와 같게)
        if not imp.table.item(r, BD.C_NAME).text().strip():
            imp.table.item(r, BD.C_NAME).setText("가짜기존" if "한장" in os.path.basename(imp._items[r].front or "") else _NAMES[r])
    w.next()
    chk(w.applied and w.page == AW.P_DUPE and len(w.applied_ids) == 3, "E [다음] = 적용 → 중복 검사",
        str((w.applied_ids, INFOS[-2:], [imp.table.item(r, BD.C_NAME).text() for r in range(imp.table.rowCount())])))
    ph_copy = [p for p in w.files if "풍경" in p]
    chk(not any(os.path.exists(os.path.join(str(FOLD), "풍경.jpg")) for _ in [0]), "E 명함 아닌 복사본은 휴지통", str(ph_copy))
    flags = [bool(w.steps.item(r).flags() & Qt.ItemFlag.ItemIsSelectable) for r in range(w.steps.count())]
    chk(not flags[0] and not flags[1] and not flags[3] and flags[4] and w.steps.item(0).toolTip(),
        "E 적용 뒤 입력·분석·다듬기는 잠김(풍선), 내용 확인은 갈 수 있음", str(flags))

    # ── F ──
    print("=== F. 4 중복 검사 ===")
    chk(pump(lambda: not w.busy, 30) and getattr(w, "dupe_groups_n", 0) >= 1 and w.dupe is not None, "F 기존 명단과 같은 사람 묶음",
        str(getattr(w, "dupe_groups_n", None)))
    dd = w.dupe
    if dd is not None:
        chk(not dd.isWindow() and not dd.btn_multi.isVisible() and dd.btn_apply.isVisible(), "F 중복 창이 오른쪽 칸 안(다중 명함 찾기 숨김)")
        pump(lambda: dd.groups is not None, 10)
        ids_in = {c["id"] for g in (dd.groups or []) for c in g["cards"]}
        chk(OLD in ids_in and ids_in & set(w.applied_ids), "F 묶음에 기존 명함과 이번 명함", str(ids_in))
        time.sleep(1.1)                                 # 되돌리기 기록 시각이 단계에 들어온 뒤로
        dd.apply(ask=False)
        pump(lambda: not dd.working, 20)
    w.next()
    old_gone = P.card_by_id(fd._store(), OLD) is None
    chk(w.page == AW.P_LIST and w.merged and len(w.final_ids) == 3 and (old_gone or OLD in w.final_ids)
        and all(P.card_by_id(fd._store(), i) for i in w.final_ids), "F 병합 뒤 [다음] → 합쳐진 명함은 남긴 명함으로(셋)",
        str((w.applied_ids, w.final_ids)))
    flags = [bool(w.steps.item(r).flags() & Qt.ItemFlag.ItemIsSelectable) for r in range(w.steps.count())]
    chk(not flags[4] and bool(w.locked(AW.P_OCR)), "F 병합 뒤 내용 확인도 잠김", str(flags))

    # ── G ──
    print("=== G. 5 새 명함 목록 ===")
    vis = [x for x in QApplication.topLevelWidgets() if x.isVisible() and type(x).__name__ == "MemoEntryDialog"]
    chk(not vis and w.tbl.rowCount() == 3 and w.btn_next.text() == "마침", "G 표 셋·자동 메모 창 없음·[마침]", str(vis))
    E1 = "[2026-12-07 10:00] 가짜 미팅"
    w.tbl.clearSelection()
    chk(w.memo_add(E1) == 3, "G [메모 추가] 고른 것 없으면 전체")
    st = fd._store()
    memos = [(P.card_by_id(st, i) or {}).get("memo") or "" for i in w.final_ids]
    chk(all(m.startswith(E1) for m in memos), "G 모두 메모 맨 위", repr(memos))
    w.tbl.selectRow(0)
    E2 = "[2026-12-07 11:00] 가짜 둘째"
    chk(w.memo_add(E2) == 1, "G 고르면 그것만")
    memos2 = [(P.card_by_id(st, i) or {}).get("memo") or "" for i in w.final_ids]
    chk(memos2[0].startswith(E2) and not any(m.startswith(E2) for m in memos2[1:]), "G 고른 명함만 맨 위에", repr(memos2))
    shown = []
    _o_exec = QMenu.exec
    QMenu.exec = lambda self, *a, **k: shown.append([x.text() for x in self.actions()])
    w.tbl.customContextMenuRequested.emit(w.tbl.visualItemRect(w.tbl.item(0, 0)).center())
    QMenu.exec = _o_exec
    chk(shown and shown[-1] == ["메모 추가 (1명)"], "G 우클릭 '메모 추가 (1명)'", str(shown))
    first = w.final_ids[0]
    w.next()
    chk(pump(lambda: not w.isVisible(), 5) and fd._card is not None and fd._card["id"] == first, "G [마침] → 창 닫힘·명함찾기가 첫 명함을 고름",
        str(fd._card and fd._card.get("id")))

    # ── H ──
    print("=== H. 적용 전에 닫기 ===")
    w2 = fd.open_add_wizard()
    chk(w2 is not w and w2.isVisible(), "H 새 창")
    one2 = SRC / "새_닫기.jpg"                        # 이미 읽은 사진과 내용이 다르게(지문으로 빠지지 않게)
    bg2 = Image.new("RGB", (1600, 1100), (30, 50, 45))
    bg2.paste(card(7002), (250, 230))
    bg2.save(one2, quality=90)
    w2.copy_in([str(one2)])
    pump(lambda: not w2.busy and len(w2.files) == 1, 20)
    cp = w2.files[0] if w2.files else ""
    ASKED.clear()
    w2.close()
    pump(timeout=0.5)
    chk(ASKED and "뺄까요" in ASKED[-1] and "원본은 그대로" in ASKED[-1] and cp and not os.path.exists(cp) and one2.exists() and not w2.isVisible(),
        "H [예] 면 복사본은 휴지통·원본 그대로", str((ASKED[-1:], cp)))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
