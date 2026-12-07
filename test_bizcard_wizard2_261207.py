# -*- coding: utf-8 -*-
"""새 명함 추가 단계 창 손보기 (명함 SOT §5.36·D38, 명함찾기 SOT §5.24.8 '풀린 명함'·'명함 사진 삭제', 디자인 SOT §2.28, 261207-33).
가짜 명함 그림·임시 명함 폴더·임시 명함 DB·시험 프로필만(명함 SOT §2.1 — 실제 명함 값 없음).

사용자 원문(요지): "(이미지 분석) 사진 끝단이 자동 설정된 모서리일 경우 귀퉁이 집는 표시가 잘 안 보여 집기 어려움 — 각 선의 중앙도 잡아 조정 ·
'새 명함 만들기' 가 항상 짙은색(앞에 있으면 옅게) · (내용 확인) 오래 걸려 작업 중인지 모름 — 진행바 등으로 자세히 ·
중복 검사에서 병합 없이 '다음' 이면 체크한 것을 결합할지 묻기 · 내용을 고쳐 해결한 것은 없애지 말고 흐리게(별도 중복 검사창도) ·
첨부된 명함·사진 삭제 · '새 명함 목록' 메모 버튼은 위로 · 등록되면 '최근' 명단에"
결정(D38): 그림 삭제는 썸네일 줄에서 바로 · 풀린 명함은 [다시 찾기]·창을 다시 열 때까지 · [병합하고 다음]·[병합 없이 다음]·[취소].

A 테두리 손잡이 — 사진 둘레 여백(사진 끝 모서리 손잡이가 위젯 안)·흰 손잡이가 그려짐 · 변 가운데 끌기 = 그 변만 나란히 · 고르지 않은 테두리도 손잡이 끌기(실제 마우스)
B 단계 목록 머리 줄 '새 명함 만들기' — 입력 단계면 흐림(누를 수 없음), 다듬기부터 보통
C 내용 확인 진행 줄 — 첫 장 전 움직이는 막대·'글자 읽는 중 — 0 / 3장'·단계 글 '(0/3)'·[다음] 꺼짐 → 2장 → 다 읽음·[다음] 켜짐·넣은 표 막대 숨김
D 중복 검토 — 썸네일 줄에 앞·뒷면·인물 사진 · [그림 삭제]·Delete·우클릭 · 고쳐서 빠진 명함은 '풀림' 에 흐리게(체크 없음·병합 안 함·고치기 메뉴) · [다시 찾기] 면 사라짐
E 단계 창 4 → 5 — 체크한 묶음이 남았는데 [다음]: [취소]면 그대로 · [병합 없이 다음] · [병합하고 다음](확인 창 없이 병합 뒤 5) · 5 에 들어오면 '최근' 탭 · [메모 추가] 가 표 위
F (261207-35 U1) 배경 일 중 닫기 — 알리고 막았다가 일이 끝나면 저절로 닫힘
G (261207-35 U2) 본 뷰어 호스트(`_bizcard_find_dlg`)의 명함 OCR 관리 [새 명함 추가] 도 단계 창 — 명함찾기 창이 없으면 먼저 열고
수정 전 코드: 손잡이 여백·변 끌기·진행 줄·물음·풀림·[그림 삭제] 가 없어 실패(F·G 는 261207-35 전 코드로 실패 — 닫히지 않음·옛 새 명단 입력 창).
"""
import os, sys, tempfile, time, threading, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(600, exit=True)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu, QWidget, QProgressBar, QLineEdit
from PyQt6.QtGui import QImage, QColor
from PyQt6.QtTest import QTest
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_wizard2_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_wizard2_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
(TMP / "local").mkdir()
import modal_guard
modal_guard.install(label=lambda: "새 명함 추가 손보기", echo=False)   # 뜻밖의 모달은 닫고 실패로
ASKED, INFOS = [], []
QMessageBox.question = staticmethod(lambda *a, **k: (ASKED.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Yes)[1])
for _nm in ("information", "warning"):
    setattr(QMessageBox, _nm, staticmethod(lambda *a, **k: (INFOS.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Ok)[1]))
fails = []
NOMOD = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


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


def drag(w, a, b):
    QTest.mousePress(w, LEFT, NOMOD, a)
    QTest.mouseMove(w, b)
    QTest.mouseRelease(w, LEFT, NOMOD, b)


FOLD = TMP / "명함"
(FOLD / "정리").mkdir(parents=True)
db = TMP / "local" / "bizcard.db"
from viewer.bizcard import store as S, people as P, face_thumb as FT
FT._no_detector = True
st = S.BizcardStore(db)
st.meta_set(P.KINDS_FIXED_KEY, 1.0)
front, back = FOLD / "정리" / "가짜갑_가짜사.jpg", FOLD / "정리" / "가짜갑_가짜사_뒷면.jpg"
Image.new("RGB", (340, 200), "white").save(front)
Image.new("RGB", (340, 200), "gray").save(back)
A = st.upsert({"front": str(front), "back": str(back), "src_key": str(TMP / "scan_a.jpg"), "name": "가짜갑", "company": "가짜사",
               "phones": [("cell", "010-0000-1000")], "emails": [], "memo": ""})
face = TMP / "face.jpg"
Image.new("RGB", (120, 160), "red").save(face)
P.save_person_photo(str(face), P.next_photo_path(P.photo_front(P.card_by_id(st, A), "")))
B = P._insert_contact(st, {"name": "가짜갑", "phones": [("cell", "010-0000-1000")]}, ["명함"])
D1 = P._insert_contact(st, {"name": "가짜병", "phones": [("cell", "010-0000-4000")]}, ["명함"])
D2 = P._insert_contact(st, {"name": "가짜병", "phones": [("cell", "010-0000-4000")]}, ["명함"])
st.con.commit()
st.close()


class Host:
    def __init__(self):
        self._thread_keep = []


from viewer.widgets import bizcard_find_dialog as FD
from viewer.widgets import bizcard_dupe_dialog as DD
from viewer.widgets import bizcard_add_wizard as AW
host = Host()
fd = FD.BizcardFindDialog(None, db=db, host=host)
host.find_dlg = fd
fd._bz_folder = str(FOLD)
fd.resize(1100, 760)
fd.show()
pump(timeout=0.5)

try:
    # ── A ──
    print("=== A. 테두리 손잡이 ===")
    from viewer.widgets.bizcard_multi_dialog import BoxView
    bv = BoxView()
    bv.resize(420, 320)
    img = QImage(400, 300, QImage.Format.Format_RGB888)
    img.fill(QColor(30, 30, 30))
    bv.set_photo(img, (400, 300), [[[0, 0], [400, 0], [400, 300], [0, 300]], [[100, 100], [200, 100], [200, 200], [100, 200]]])
    bv.show()
    pump(timeout=0.2)
    c0 = bv.to_screen(0, 0)
    chk(c0.x() >= 4 and c0.y() >= 4, "A 사진 둘레 여백 — 사진 끝 모서리 손잡이가 위젯 안", str((c0.x(), c0.y())))
    bv.sel = 0
    bv.update()
    shot = bv.grab().toImage()
    px = QColor(shot.pixel(int(c0.x()), int(c0.y())))
    chk(px.lightness() > 200, "A 고른 테두리의 손잡이는 흰 바탕(어두운 사진 끝에서도 보임)", str(px.getRgb()))
    mid = bv.to_screen(200, 0).toPoint()
    drag(bv, mid, bv.to_screen(200, 40).toPoint())
    q = bv.quads[0]
    chk(abs(q[0][1] - 40) < 3 and abs(q[1][1] - 40) < 3 and abs(q[0][0]) < 1 and abs(q[1][0] - 400) < 1 and q[2] == [400, 300] and q[3] == [0, 300],
        "A 위 변 가운데 끌기 — 그 변만 나란히 내려감", str(q))
    bv.sel = -1
    drag(bv, bv.to_screen(200, 150).toPoint(), bv.to_screen(230, 150).toPoint())   # 고르지 않은 둘째 테두리의 오른쪽 변 가운데
    q1 = bv.quads[1]
    chk(bv.sel == 1 and abs(q1[1][0] - 230) < 3 and abs(q1[2][0] - 230) < 3 and q1[0] == [100, 100],
        "A 고르지 않은 테두리도 손잡이를 누르면 골라져 끌림", str((bv.sel, q1)))
    bv.close()

    # ── B ──
    print("=== B. 머리 줄 흐림 ===")
    w = fd.open_add_wizard()
    chk(w is not None and pump(lambda: w.isVisible(), 5), "B 단계 창")
    head = w.steps.item(2)
    chk(head.text().strip() == "새 명함 만들기" and not (head.flags() & Qt.ItemFlag.ItemIsEnabled),
        "B 입력 단계 — 머리 줄 '새 명함 만들기' 흐림", str(head.flags()))
    w._show(AW.P_TRIM)
    chk(bool(head.flags() & Qt.ItemFlag.ItemIsEnabled), "B 다듬기 단계 — 머리 줄 보통")
    w._show(AW.P_INPUT)

    # ── C ──
    print("=== C. 내용 확인 진행 줄 ===")

    class FakeImp(QWidget):                              # 넣은 확인 표 대신 — 일꾼·막대·줄만(OCR 없이 읽는 중 상태를 만든다)
        def __init__(self, parent):
            super().__init__(parent)
            self.bar = QProgressBar(self)
            self.bar.setRange(0, 3)
            self._items = [object()] * 3
            self._closing = False
            self.ev = threading.Event()
            self._worker = type("W", (), {"done_event": self.ev})()
    fake = FakeImp(w.stack.widget(AW.P_OCR))
    w.imp = fake
    w._enter_ocr()
    pump(timeout=0.4)
    chk(w.page == AW.P_OCR and "글자 읽는 중 — 0 / 3장" in w.ocr_lbl.text() and w.ocr_bar.maximum() == 0 and w.ocr_bar.isVisible(),
        "C 첫 장 전 — 움직이는 막대·'글자 읽는 중 — 0 / 3장'", w.ocr_lbl.text())
    chk(w.steps.item(4).text().strip().endswith("(0/3)") and not w.btn_next.isEnabled() and w.btn_next.toolTip(),
        "C 단계 글 '(0/3)'·[다음] 꺼짐(풍선)", w.steps.item(4).text())
    fake.bar.setValue(2)
    pump(lambda: "2 / 3장" in w.ocr_lbl.text(), 2)
    chk("2 / 3장" in w.ocr_lbl.text() and w.ocr_bar.maximum() == 3 and w.ocr_bar.value() == 2, "C 2장 읽음 — 막대 2/3", w.ocr_lbl.text())
    fake.ev.set()
    pump(lambda: w.btn_next.isEnabled(), 2)
    chk("다 읽음 3장" in w.ocr_lbl.text() and w.btn_next.isEnabled() and w.steps.item(4).text().strip() == "내용 확인",
        "C 다 읽음 — [다음] 켜짐·단계 글 원래대로", w.ocr_lbl.text())
    w._drop_ocr()
    w._show(AW.P_INPUT)
    pump(timeout=0.2)

    # ── D ──
    print("=== D. 중복 검토 — 그림 삭제·풀림 ===")
    dd = DD.BizcardDupeDialog(fd)
    dd.resize(1100, 700)
    dd.show()
    pump(timeout=0.3)
    chk(len(dd.groups) == 2 and hasattr(dd, "btn_del_pic"), "D 묶음 둘·[그림 삭제] 단추", str(len(dd.groups)))
    gi = next(i for i, g in enumerate(dd.groups) if A in {c["id"] for c in g["cards"]})
    dd.before.setCurrentItem(dd.before.topLevelItem(gi))
    pump(timeout=0.3)
    picks = [dd.thumbs.item(i).data(DD.PICK) for i in range(dd.thumbs.count())] if hasattr(DD, "PICK") else []
    keys = sorted(str(k) if k in ("front", "back") else "photo" for _c, k in picks)
    chk(keys == ["back", "front", "photo"], "D 썸네일 줄에 앞·뒷면·인물 사진", str(keys))
    row_b = next((i for i, (c, k) in enumerate(picks) if k == "back"), -1)
    dd.thumbs.setCurrentRow(row_b)
    ASKED.clear()
    dd.thumbs.setFocus()
    QTest.keyClick(dd.thumbs, Qt.Key.Key_Delete)
    pump(timeout=0.5)
    chk(ASKED and "휴지통" in ASKED[-1] and not back.exists() and not (P.card_by_id(fd._store(), A) or {}).get("back"),
        "D Delete — 확인 한 번 → 뒷면 휴지통·명함 뒷면 칸 비움", str((ASKED[-1:], back.exists())))
    dd.before.setCurrentItem(dd.before.topLevelItem(gi))
    pump(timeout=0.3)
    shown = []
    _o_exec = QMenu.exec
    QMenu.exec = lambda self, *a, **k: shown.append([x.text() for x in self.actions()])
    rp = next(i for i in range(dd.thumbs.count()) if dd.thumbs.item(i).data(DD.PICK)[1] not in ("front", "back"))
    dd.thumbs.setCurrentRow(rp)
    pump(timeout=0.2)
    rect = dd.thumbs.visualItemRect(dd.thumbs.item(rp))
    dd.thumbs.customContextMenuRequested.emit(rect.center())
    QMenu.exec = _o_exec
    chk(shown and shown[-1] == ["그림 삭제"], "D 썸네일 우클릭 '그림 삭제'", str((shown, rect, dd.thumbs.count())))
    photo_path = dd.thumbs.item(rp).data(DD.ROLE)
    dd.thumbs.setCurrentRow(rp)
    dd.btn_del_pic.click()
    pump(timeout=0.5)
    chk(not os.path.exists(photo_path), "D [그림 삭제] — 인물 사진 휴지통", photo_path)
    # B 의 휴대폰을 고쳐 묶음이 풀림
    gi = next(i for i, g in enumerate(dd.groups) if B in {c["id"] for c in g["cards"]})
    ed = DD.CardEditDialog(P.card_by_id(fd._store(), B), dd)
    hit = [e for e in ed.findChildren(QLineEdit) if e.text() == "010-0000-1000"]
    for e in hit:
        e.setText("010-9876-5432")                    # 한 자리 차이는 '번호 오타?' 로 묶이므로 멀리
    dd.edit_card(gi, B, dlg=ed)
    pump(timeout=0.3)
    gone = dd.gone_items() if hasattr(dd, "gone_items") else []
    ids = sorted((it.data(0, DD.ROLE) or (None, None))[1] for it in gone)
    grey = dd.palette().placeholderText().color()
    chk(hit and len(dd.groups) == 1 and ids == sorted([A, B]), "D 고쳐서 빠진 명함 둘이 '풀림' 에 남음", str((len(hit), len(dd.groups), ids)))
    chk(gone and all(it.foreground(0).color() == grey and not (it.flags() & Qt.ItemFlag.ItemIsUserCheckable) for it in gone),
        "D 풀린 명함은 흐리게·체크 없음")
    n_plan = sum(1 for g in range(len(dd.groups)) if dd.plan(g))
    chk(n_plan == 1 and "합칠 묶음 1개" in dd.lbl.text(), "D 풀린 명함은 병합 대상 아님", dd.lbl.text())
    if gone:
        shown = []
        QMenu.exec = lambda self, *a, **k: shown.append([x.text() for x in self.actions()])
        dd.before.customContextMenuRequested.emit(dd.before.visualItemRect(gone[0]).center())
        QMenu.exec = _o_exec
        chk(shown and "명함 고치기" in shown[-1], "D 풀린 명함 우클릭 '명함 고치기'", str(shown))
    b_find = next(b for b in dd.findChildren(DD.QPushButton) if b.text() == "다시 찾기")
    b_find.click()
    pump(timeout=0.3)
    chk(dd.gone_items() == [] if hasattr(dd, "gone_items") else False, "D [다시 찾기] 면 풀림이 사라짐")
    dd.close()

    # ── E ──
    print("=== E. 중복 검사 [다음] 물음·최근·메모 단추 ===")
    dd2 = DD.BizcardDupeDialog(fd, focus={D1, D2})
    w.dupe = dd2
    w.applied_ids = [D1, D2]
    w._dupe_t0 = 0.0
    w._show(AW.P_DUPE)
    said = []
    w.ask_merge = lambda n: (said.append(n), "cancel")[1]
    w.next()
    chk(said == [1] and w.page == AW.P_DUPE, "E 체크한 묶음이 남았는데 [다음] — 묻고, [취소] 면 그대로", str(said))
    w.ask_merge = lambda n: (said.append(n), "skip")[1]
    w.next()
    rec = [r[0] for r in fd._store().con.execute("SELECT card_id FROM recent").fetchall()]
    chk(w.page == AW.P_LIST and sorted(w.final_ids) == sorted([D1, D2]) and P.card_by_id(fd._store(), D1) and P.card_by_id(fd._store(), D2),
        "E [병합 없이 다음] — 합치지 않고 5", str(w.final_ids))
    chk(D1 in rec and D2 in rec, "E 5 에 들어오면 명함찾기 '최근' 탭에", str(rec))
    pump(timeout=0.3)
    y_memo = w.btn_memo.mapTo(w, QPoint(0, 0)).y()
    y_tbl = w.tbl.mapTo(w, QPoint(0, 0)).y()
    chk(w.btn_memo.isVisible() and y_memo < y_tbl, "E [메모 추가] 가 표 위", str((y_memo, y_tbl)))
    w._show(AW.P_DUPE)
    w.ask_merge = lambda n: (said.append(n), "merge")[1]
    ASKED.clear()
    w.next()
    chk(pump(lambda: w.page == AW.P_LIST and not w.busy, 20), "E [병합하고 다음] — 병합이 끝나면 5", str(w.page))
    alive = [i for i in (D1, D2) if P.card_by_id(fd._store(), i)]
    chk(len(alive) == 1 and w.final_ids == alive and w.merged and not any("묶음" in a and "합칩니다" in a for a in ASKED),
        "E 병합 확인 창 없이 합침·남은 명함 하나", str((alive, w.final_ids, ASKED)))
    w.close()
    pump(lambda: not w.isVisible(), 5)

    # ── F ──
    print("=== F. 일 중 닫기 → 끝나면 저절로 ===")
    w3 = fd.open_add_wizard()
    pump(lambda: w3.isVisible(), 5)
    w3._set_busy(True)
    INFOS.clear()
    w3.close()
    pump(timeout=0.3)
    chk(w3.isVisible() and INFOS and "끝난 뒤에 닫습니다" in INFOS[-1], "F 일 중 닫기 — 알리고 창은 남음", str(INFOS[-1:]))
    w3.close()
    pump(timeout=0.2)
    chk(len(INFOS) == 1, "F 다시 눌러도 알림은 한 번", str(INFOS))
    w3._set_busy(False)
    chk(pump(lambda: not w3.isVisible(), 3), "F 일이 끝나면 저절로 닫힘")

    # ── G ──
    print("=== G. 본 뷰어 명함 OCR 관리 [새 명함 추가] ===")
    from viewer.widgets import bizcard_import_dialog as BD

    class MainHost:                                     # 본 뷰어 MainWindow 처럼 — find_dlg 없이 _bizcard_find_dlg·_action_bizcard_find
        def __init__(self, ready):
            self._thread_keep = []
            self._bizcard_find_dlg = fd if ready else None
            self.opened = 0

        def _action_bizcard_find(self):
            self.opened += 1
            self._bizcard_find_dlg = fd
    for ready, label in ((True, "명함찾기 창이 열려 있으면"), (False, "명함찾기 창이 없으면 먼저 열고")):
        idlg = BD.BizcardImportDialog(str(FOLD), None, db=db)
        mh = MainHost(ready)
        idlg._mw = mh
        got = idlg.new_manual(exec_=False)
        chk(isinstance(got, AW.CardAddWizard) and got.isVisible() and mh.opened == (0 if ready else 1),
            "G 본 뷰어 — %s 단계 창" % label, type(got).__name__)
        if isinstance(got, AW.CardAddWizard):
            got.close()
        else:
            got.close() if got is not None else None
        pump(timeout=0.2)
        idlg._closing = True
        idlg.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
