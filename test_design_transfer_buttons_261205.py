# -*- coding: utf-8 -*-
"""두 목록 옮김 단추 통일 + 이메일 보내기 '최근' 탭·찾기 칸 (261205-21, 디자인 SOT §4.9·명함 SOT §5.34).
가짜 값(`example.com` 주소)·임시 명함 DB·임시 사전 DB·시험 프로필만(명함 SOT §2.1).

사용자 원문: "'전체' 오른쪽에 최근 탭 추가 · 최근에 보낸 이메일 주소 보여줌 · 이메일 보내기 창이 뜰때 맨먼저 보여주는 것은 '최근' 탭 ·
검색을 탭 위로 옮겨. 검색에 입력시, '전체'에서 해당 이름을 검색하여 보여줌 · 추가/빼기 등을 일반적인 좌측창에서 선택, 우측창에 선택하는 것을 보여주는
화면 … 프로그램 전반적으로 통일한 디자인 … -> <- 와 같은 화살표와 유사한 표시". 결정: 꺾쇠+짧은 글, 항목별 간격·빼기는 맨 아래 조금 떨어지게, 다섯 곳 모두.

A 공용 단추 — 다섯 창(이메일 보내기·모음 메뉴 관리·단어장 관리·여러 PDF 번역·해시태그 수정)의 넣기·빼기가 `TransferButtons` 것,
  넣기 그림은 글 오른쪽(›)·빼기는 ‹ + 글('빼기'·'떼기' — '삭제'·'제거' 아님), 빼기가 넣기 무리 아래로 떨어짐(≥ REMOVE_GAP), 단추 사이 간격·너비 같음
B 이메일 보내기 — 탭 '전체' 다음 '최근', 보낸 뒤 그 주소가 최근(최근 먼저·한 번), 새 창은 '최근' 이 먼저(비었으면 '전체'),
  찾기 칸이 탭 줄 위, 글을 넣으면 '전체' 에서 찾고 지우면 앞 탭으로
수정 전 코드: transfer_buttons 모듈·'최근' 탭·찾기 칸 자리가 없어 실패.
"""
import os, sys, tempfile, time, json, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_transfer_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="transfer_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
(TMP / "local").mkdir()
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=lambda: False, timeout=3.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


try:
    from viewer.widgets import transfer_buttons as TB         # 수정 전 코드: 없는 모듈
except Exception as e:
    TB = None
    chk(False, "준비 — viewer.widgets.transfer_buttons 가져오기", repr(e))


def y_of(w, top):
    return w.mapTo(top, QPoint(0, 0)).y()


def check_column(name, top, add_btn, rem_btn, add_word, rem_word):
    """넣기·빼기 단추가 공용 위젯 것이고 모양·자리가 규칙대로인지."""
    tb = add_btn.parent() if add_btn is not None else None
    ok_cls = TB is not None and isinstance(tb, TB.TransferButtons) and rem_btn is not None and rem_btn.parent() is tb
    chk(ok_cls, "A [%s] 넣기·빼기가 공용 TransferButtons 의 단추" % name, str(type(tb).__name__ if tb else None))
    if not ok_cls:
        return
    chk(add_btn.text() == add_word and rem_btn.text() == rem_word, "A [%s] 글 '%s'·'%s'" % (name, add_word, rem_word),
        str((add_btn.text(), rem_btn.text())))
    chk(add_btn.layoutDirection() == Qt.LayoutDirection.RightToLeft and not add_btn.icon().isNull()
        and rem_btn.layoutDirection() == Qt.LayoutDirection.LeftToRight and not rem_btn.icon().isNull(),
        "A [%s] 넣기 그림은 글 오른쪽(›)·빼기 그림은 글 왼쪽(‹)" % name)
    ins = tb.in_buttons()
    outs = tb.out_buttons()
    gap = y_of(outs[0], top) - (y_of(ins[-1], top) + ins[-1].height())
    chk(outs[0] is rem_btn and gap >= TB.REMOVE_GAP - 2, "A [%s] 빼기는 넣기 무리 아래로 떨어져(%dpx)" % (name, gap), str(gap))
    allb = ins + outs
    steps = [y_of(b2, top) - (y_of(b1, top) + b1.height()) for b1, b2 in zip(ins, ins[1:])]
    chk(all(s >= TB.GAP - 2 for s in steps), "A [%s] 넣기 무리 단추 사이 간격" % name, str(steps))
    ws = {b.width() for b in allb}
    chk(len(ws) == 1, "A [%s] 단추 너비 같음" % name, str(ws))


# ════════ B 이메일 보내기 ════════
print("=== B 이메일 보내기 ===")
from viewer.bizcard import people as P, store as S
db = TMP / "local" / "bizcard.db"
st = S.BizcardStore(db)
st.meta_set(P.KINDS_FIXED_KEY, 1.0)
c1 = st.upsert({"front": str(TMP / "a.jpg"), "name": "가나", "company": "가짜사", "emails": ["a@example.com"]})
c2 = st.upsert({"front": str(TMP / "b.jpg"), "name": "다라", "company": "가짜사", "emails": ["b@example.com"]})
c3 = st.upsert({"front": str(TMP / "c.jpg"), "name": "마바", "company": "다른사", "emails": ["c@example.com"]})
P.fav_init(st, "즐겨찾기")
gid = P.fav_add_group(st, "모임")
P.fav_add(st, gid, [c2])
st.con.commit()
from viewer.widgets import bizcard_mail_dialog as MD
pdf = TMP / "보고서.pdf"
pdf.write_bytes(b"%PDF-1.4\n")
d = MD.MailDialog(None, st, [str(pdf)], "me@example.com", False)
d.resize(900, 640); d.show(); pump(timeout=0.2)
tabs = [d.tabs.tabText(i) for i in range(d.tabs.count())]
chk(tabs[:2] == ["전체", "최근"], "B 탭 '전체' 다음 '최근'", str(tabs))
chk(d.tabs.tabText(d.tabs.currentIndex()) == "전체", "B 보낸 적 없으면 '전체' 가 먼저", d.tabs.tabText(d.tabs.currentIndex()))
chk(y_of(d.ed_find, d) < y_of(d.tabs, d), "B 찾기 칸이 탭 줄 위", str((y_of(d.ed_find, d), y_of(d.tabs, d))))
d.tabs.setCurrentIndex(tabs.index("모임") if "모임" in tabs else 0)
pump(timeout=0.1)
d.ed_find.setText("마바")
pump(timeout=0.1)
rows = [d.lst_left.item(i).text() for i in range(d.lst_left.count())]
chk(d.tabs.tabText(d.tabs.currentIndex()) == "전체" and len(rows) == 1 and "c@example.com" in rows[0],
    "B 찾기에 넣으면 '전체' 에서 찾음(모임 탭 밖의 사람도)", str((d.tabs.tabText(d.tabs.currentIndex()), rows)))
d.ed_find.setText("")
pump(timeout=0.1)
chk(d.tabs.tabText(d.tabs.currentIndex()) == "모임", "B 찾기를 지우면 앞 탭으로", d.tabs.tabText(d.tabs.currentIndex()))
check_column("이메일 보내기", d, getattr(d, "btn_add", None), getattr(d, "btn_del", None), "추가", "빼기")
# 보낸 뒤 최근 — 실제 보내기 대신 끝 신호(_done)를 같은 길로
d.tabs.setCurrentIndex(0)
pump(timeout=0.1)
for i in range(d.lst_left.count()):
    if "c@example.com" in d.lst_left.item(i).text() or "a@example.com" in d.lst_left.item(i).text():
        d.lst_left.item(i).setSelected(True)
d.add_selected()
d._sending_rcpts = d.recipients() if not hasattr(d, "_sending_rcpts") else d.recipients()
d._done({"rcpt": 2, "attached": 1, "links": 0})
recent = st.meta_get("mail_recent", None)
chk(isinstance(recent, list) and set(recent) == {"a@example.com", "c@example.com"}, "B 보낸 주소가 최근에 남음", str(recent))
d.close()
d2 = MD.MailDialog(None, st, [str(pdf)], "me@example.com", False)
d2.resize(900, 640); d2.show(); pump(timeout=0.2)
chk(d2.tabs.tabText(d2.tabs.currentIndex()) == "최근", "B 새 창은 '최근' 탭이 먼저", d2.tabs.tabText(d2.tabs.currentIndex()))
rows = [d2.lst_left.item(i).text() for i in range(d2.lst_left.count())]
chk(len(rows) == 2 and all("가나" in r or "마바" in r for r in rows), "B 최근 탭 — 보낸 주소(명함 이름과 함께)", str(rows))
d2.lst_left.item(0).setSelected(True)
d2.add_selected()
d2._done({"rcpt": 1})
recent = st.meta_get("mail_recent", None) or []
chk(recent and recent[0] == d2.recipients()[0] and len(recent) == 2, "B 다시 보내면 맨 앞으로(같은 주소 한 번)", str(recent))
d2.close()

# ════════ A 다른 네 창 ════════
print("=== A 다른 창 ===")
# 모음 메뉴 관리
try:
    from viewer.widgets import ribbon as RB
    rc = RB.RibbonCustomizePanel([("파일", ["a", "b"])], ["a"], {"a": "가", "b": "나"})
    rc.resize(900, 600); rc.show(); pump(timeout=0.2)
    check_column("모음 메뉴 관리", rc, rc.btn_add, rc.btn_remove, "추가", "빼기")
    rc.close()
except Exception as e:
    chk(False, "A 모음 메뉴 관리 판", repr(e))
# 단어장 관리
try:
    from viewer.study import dict_store as ds
    from viewer.widgets import dict_manager_dialog as DM
    dm = DM.DictManagerPanel(ds.DictStore(str(TMP / "dict.db")), {}, host=None)
    dm.resize(900, 600); dm.show(); pump(timeout=0.2)
    check_column("단어장 관리", dm, dm.btn_add, dm.btn_remove, "추가", "빼기")
    chk(TB is not None and dm.btn_remove_all.text() == "모두 빼기" and dm.btn_remove_all in dm.btn_add.parent().out_buttons(),
        "A [단어장 관리] '모두 빼기' 는 빼기 무리", dm.btn_remove_all.text())
    dm.close()
except Exception as e:
    chk(False, "A 단어장 관리 판", repr(e))
# 여러 PDF 번역
try:
    from viewer.widgets import translate_files_dialog as TF
    tf = TF.TranslateFilesDialog([str(pdf)], [], {})
    tf.resize(900, 600); tf.show(); pump(timeout=0.2)
    check_column("여러 PDF 번역", tf, getattr(tf, "btn_add", None), getattr(tf, "btn_del", None), "추가", "빼기")
    if getattr(tf, "btn_add", None) is not None:
        tf.left_select_all() if hasattr(tf, "left_select_all") else None
    tf.close()
except Exception as e:
    chk(False, "A 여러 PDF 번역 창", repr(e))
# 해시태그 수정
try:
    from viewer.tag_store import TagStore
    from viewer.widgets import tag_apply_dialog as TA
    ts = TagStore(TMP / "tags.json")
    ta = TA.TagApplyDialog(ts, [str(pdf)], [str(pdf)])
    ta.resize(1100, 700); ta.show(); pump(timeout=0.3)
    check_column("해시태그 수정", ta, ta.btn_to, ta.btn_from, "붙이기", "떼기")
    ta.close()
except Exception as e:
    chk(False, "A 해시태그 수정 창", repr(e))
st.close()
print("FAILURES: %d" % len(fails))
for x in fails:
    print("  -", x)
sys.stdout.flush()
os._exit(1 if fails else 0)
