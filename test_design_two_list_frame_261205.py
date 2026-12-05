# -*- coding: utf-8 -*-
"""좌/우 두 목록 창을 창 틀(디자인 SOT §4.9.1)에 맞춤 (261205-26, 사용자 답 '모두 고쳐' — 261205-23 의 §4.9.2 다른 점).
가짜 값(`example.com` 주소)·임시 명함 DB·임시 사전 DB·`test_fixtures` PDF·시험 프로필만(명함 SOT §2.1).

여섯 창(이메일 보내기·모음 메뉴 관리·단어장 관리·여러 PDF 번역·해시태그 수정·PDF 병합) 모두 실제 이벤트로:
  두 번 누르기(왼쪽 = 넣기·오른쪽 = 빼기) · 왼쪽 Enter = 넣기 · 오른쪽 Delete = 빼기 · 오른쪽이 비면 안내 · 오른쪽 제목에 개수 ·
  넣은 것은 왼쪽에서 숨김(같은 것을 두 번 넣을 수 없는 창) · 차례 단추는 가운데 맨 아래(TransferButtons.tail) ·
  따로 뜨는 창(번역·병합·이 PDF 사전)은 크기·최대화 기억 · 아래 하는 일 단추는 오른쪽.
수정 전 코드: 번역·병합 두 번 누르기 없음·모음 오른쪽 두 번 누르기 없음·Enter/Delete 없음·안내 없음·병합은 공용 단추 없음 — 실패.
"""
import os, sys, tempfile, time, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(240, exit=True)
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox, QLabel, QListWidget

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_twolist_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="twolist_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
(TMP / "local").mkdir()
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
import test_fixtures as F
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(t=0.15):
    end = time.monotonic() + t
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def rows(view):
    """보이는 줄(숨긴 줄 빼고) — QListWidget 또는 QTreeWidget 의 아이 줄."""
    if isinstance(view, QListWidget):
        return [view.item(i) for i in range(view.count()) if not view.item(i).isHidden()]
    out = []
    for i in range(view.topLevelItemCount()):
        top = view.topLevelItem(i)
        out += [top.child(j) for j in range(top.childCount()) if not top.child(j).isHidden() and not top.isHidden()]
    return out


def dbl(view, it):
    view.scrollToItem(it)
    pump(0.05)
    r = view.visualItemRect(it)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())   # 사람처럼 누르고 두 번
    QTest.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())
    pump(0.1)


def pick(view, it):
    view.clearSelection()
    view.setCurrentItem(it)
    it.setSelected(True)


def key(view, k):
    view.setFocus()
    pump(0.05)
    QTest.keyClick(view, k)
    pump(0.1)


def hint_visible(view):
    return any(isinstance(w, QLabel) and w.isVisible() and w.text() for w in view.viewport().children())


def frame(name, left, right, title=None, hides=True, right_count=None, unit="개"):
    """두 번 누르기·Enter·Delete·빈 안내·개수·숨김을 실제 이벤트로."""
    cnt = right_count or (lambda: right.count())
    n0 = cnt()
    chk(n0 == 0 and hint_visible(right), "[%s] 오른쪽이 비면 목록 안 안내" % name, str(n0))
    L = rows(left)
    if not L:
        chk(False, "[%s] 준비 — 왼쪽 줄" % name)
        return
    first = L[0]
    dbl(left, first)
    chk(cnt() == n0 + 1, "[%s] 왼쪽 두 번 누르기 = 넣기" % name, str(cnt()))
    chk(not hint_visible(right), "[%s] 넣으면 안내 사라짐" % name)
    if hides:
        chk(first.isHidden(), "[%s] 넣은 것은 왼쪽에서 숨김" % name)
    if title is not None:
        chk(("%d%s" % (cnt(), unit)) in title(), "[%s] 오른쪽 제목에 개수" % name, title())
    L = rows(left)
    if L:
        pick(left, L[0])
        key(left, Qt.Key.Key_Return)
        chk(cnt() == n0 + 2, "[%s] 왼쪽 Enter = 넣기" % name, str(cnt()))
    R = rows(right)
    pick(right, R[-1])
    key(right, Qt.Key.Key_Delete)
    chk(cnt() == n0 + 1, "[%s] 오른쪽 Delete = 빼기" % name, str(cnt()))
    R = rows(right)
    dbl(right, R[0])
    chk(cnt() == n0, "[%s] 오른쪽 두 번 누르기 = 빼기" % name, str(cnt()))
    if hides:
        chk(not first.isHidden(), "[%s] 빼면 왼쪽에 돌아옴" % name)


def tail_has(dlg, *btns):
    tb = getattr(dlg, "transfer", None)
    return tb is not None and all(b in getattr(tb, "_tails", []) for b in btns)


def size_memory(name, make, key_name):
    prefs = {}
    d = make(prefs)
    d.show(); pump(0.1)
    d.resize(d.minimumWidth() + 123, d.minimumHeight() + 45)
    pump(0.1)
    w, h = d.width(), d.height()
    d.done(0); pump(0.05)
    st = (prefs.get("two_list_windows") or {}).get(key_name) or {}
    chk(st.get("w") == w and st.get("h") == h, "[%s] 닫을 때 크기 기억(two_list_windows.%s)" % (name, key_name), str(st))
    d2 = make(prefs)
    d2.show(); pump(0.1)
    chk((d2.width(), d2.height()) == (w, h), "[%s] 다시 열면 그 크기" % name, str((d2.width(), d2.height())))
    d2.done(0)
    # 설정에 키가 None 으로 남아 있어도(앱 설정 저장 허용 목록이 적을 수 있었다) 닫을 때 죽지 않고 새로 적는다
    prefs3 = {"two_list_windows": None}
    d3 = make(prefs3)
    d3.show(); pump(0.05)
    d3.done(0); pump(0.05)
    chk(isinstance((prefs3.get("two_list_windows") or {}).get(key_name), dict),
        "[%s] 설정 값이 None 이어도 닫을 때 크기를 적는다(죽지 않음)" % name, str(prefs3))


pdfs = []
for nm in ("가 보고서", "나 도면", "다 사양"):
    p = TMP / (nm + ".pdf")
    p.write_bytes(Path(F.text_pdf()).read_bytes())          # test_fixtures 가 만든 PDF 를 이름만 바꿔
    pdfs.append(str(p))

# ── 이메일 보내기 ──
print("=== 이메일 보내기 ===")
from viewer.bizcard import people as P, store as S
st = S.BizcardStore(TMP / "local" / "bizcard.db")
st.meta_set(P.KINDS_FIXED_KEY, 1.0)
for i, (n, e) in enumerate((("가나", "a@example.com"), ("다라", "b@example.com"), ("마바", "c@example.com"))):
    st.upsert({"front": str(TMP / ("c%d.jpg" % i)), "name": n, "company": "가짜사", "emails": [e]})
P.fav_init(st, "즐겨찾기")
st.con.commit()
from viewer.widgets import bizcard_mail_dialog as MD
md = MD.MailDialog(None, st, [pdfs[0]], "me@example.com", False)
md.resize(900, 640); md.show(); pump(0.2)
frame("이메일 보내기", md.lst_left, md.lst_right, title=md.lbl_right.text, unit="명")
md.resize(950, 650); pump(0.1)
md.close(); pump(0.1)
chk((st.meta_get("mail_window", {}) or {}).get("w") == 950, "[이메일 보내기] 닫을 때 크기 기억(명함 DB meta mail_window)",
    str(st.meta_get("mail_window", None)))

# ── 모음 메뉴 관리 ──
print("=== 모음 메뉴 관리 ===")
from viewer.widgets import ribbon as RB
rc = RB.RibbonCustomizePanel([("파일", ["a", "b", "c"])], [], {"a": "가", "b": "나", "c": "다"})
rc.resize(900, 600); rc.show(); pump(0.2)
frame("모음 메뉴 관리", rc.tree, rc.list, title=getattr(rc, "lbl_list", QLabel()).text)
chk(tail_has(rc, rc.btn_up, rc.btn_down), "[모음 메뉴 관리] 차례 ∧ ∨ 는 가운데 맨 아래")
ed = getattr(rc, "ed_find", None)
chk(ed is not None and ed.mapTo(rc, ed.rect().topLeft()).y() < rc.tree.mapTo(rc, rc.tree.rect().topLeft()).y(),
    "[모음 메뉴 관리] 찾기 칸이 목록 위")
if ed is not None:
    ed.setText("나"); pump(0.1)
    chk([it.text(0) for it in rows(rc.tree)] == ["나"], "[모음 메뉴 관리] 찾기 칸으로 거름", str([it.text(0) for it in rows(rc.tree)]))
    ed.setText("")
rc.close()

# ── 단어장 관리 ──
print("=== 단어장 관리 ===")
from viewer.study import dict_store as ds
from viewer.widgets import dict_manager_dialog as DM
dic = ds.DictStore(str(TMP / "dict.db"))
for sid, nm in (("g1", "도로 용어집"), ("g2", "건설 용어집"), ("g3", "재료 용어집")):
    dic.add_source(sid, nm, kind="base", priority=50)
dm = DM.DictManagerPanel(dic, {}, host=None)
dm.resize(900, 600); dm.show(); pump(0.2)
dm._move_all(False); pump(0.1)
frame("단어장 관리", dm.lst_wait, dm.lst_use, title=getattr(dm, "lbl_use", QLabel()).text, hides=False)
chk(tail_has(dm, dm.btn_up, dm.btn_dn), "[단어장 관리] 우선순위 ∧ ∨ 는 가운데 맨 아래")
dm.close()

# ── 여러 PDF 번역 ──
print("=== 여러 PDF 번역 ===")
from viewer.widgets import translate_files_dialog as TF
tf = TF.TranslateFilesDialog(pdfs, [], {})
tf.resize(900, 600); tf.show(); pump(0.2)
frame("여러 PDF 번역", tf.left, tf.right, title=getattr(tf, "lbl_right", QLabel()).text)
chk(tail_has(tf, getattr(tf, "btn_up", None), getattr(tf, "btn_dn", None)), "[여러 PDF 번역] 차례 ∧ ∨ 는 가운데 맨 아래")
chk(tf.btn_run.mapTo(tf, tf.btn_run.rect().topLeft()).x() > tf.width() // 2, "[여러 PDF 번역] [번역 실행] 은 아래 오른쪽")
tf.close()
size_memory("여러 PDF 번역", lambda pf: TF.TranslateFilesDialog(pdfs, [], pf), "translate_files")

# ── PDF 병합 ──
print("=== PDF 병합 ===")
from viewer.widgets import merge_dialog as MG
from viewer.widgets.transfer_buttons import TransferButtons
mg = MG.MergeFilesDialog(pdfs, [], [], None)
mg.resize(1200, 640); mg.show(); pump(0.2)
chk(isinstance(getattr(mg, "transfer", None), TransferButtons), "[PDF 병합] 가운데가 공용 TransferButtons")
frame("PDF 병합", mg.left, mg.right, title=getattr(mg, "lbl_right", QLabel()).text)
chk(tail_has(mg, getattr(mg, "btn_up", None), getattr(mg, "btn_dn", None)), "[PDF 병합] 차례 ∧ ∨ 는 가운데 맨 아래")
mg.close()


class _Host:
    def __init__(self, pf):
        self._prefs = pf


from PyQt6.QtWidgets import QWidget


class _HostW(QWidget):
    def __init__(self, pf):
        super().__init__()
        self._prefs = pf


HOSTS = []


def _merge(pf):
    HOSTS.append(_HostW(pf))                                 # 부모를 붙잡아 둔다(지워지면 창도 지워진다)
    return MG.MergeFilesDialog(pdfs, [], [], HOSTS[-1])


size_memory("PDF 병합", _merge, "merge")


# ── 해시태그 수정 ──
print("=== 해시태그 수정 ===")
from viewer.tag_store import TagStore
from viewer.widgets import tag_apply_dialog as TA
ts = TagStore(TMP / "tags.json")
KEEP = []
ta = TA.TagApplyDialog(ts, [pdfs[0]], [pdfs[0]], keep=KEEP, known=["가태그", "나태그", "다태그"])
ta.resize(1100, 700); ta.show(); pump(0.3)


def tag_rows():
    return [ta.lst_tags.item(i) for i in range(ta.lst_tags.count()) if ta.lst_tags.item(i).data(Qt.ItemDataRole.UserRole)]


def avail_tags():
    return [it for it in rows(ta.lst_avail) if it.data(TA.KIND_ROLE) == "tag"]


chk(not tag_rows() and hint_visible(ta.lst_tags), "[해시태그 수정] 붙은 태그가 없으면 안내")
a0 = avail_tags()
if a0:
    dbl(ta.lst_avail, a0[0])
    chk(len(tag_rows()) == 1, "[해시태그 수정] 왼쪽 두 번 누르기 = 붙이기", str(len(tag_rows())))
    chk("1개" in ta.g_attached.title() and "파일 1개" in ta.g_attached.title(), "[해시태그 수정] 제목에 붙은 태그 개수·파일 수", ta.g_attached.title())
    a1 = avail_tags()
    pick(ta.lst_avail, a1[0]); key(ta.lst_avail, Qt.Key.Key_Return)
    chk(len(tag_rows()) == 2, "[해시태그 수정] 왼쪽 Enter = 붙이기", str(len(tag_rows())))
    pick(ta.lst_tags, tag_rows()[0]); key(ta.lst_tags, Qt.Key.Key_Delete)
    chk(len(tag_rows()) == 1, "[해시태그 수정] 오른쪽 Delete = 떼기", str(len(tag_rows())))
    dbl(ta.lst_tags, tag_rows()[0])
    chk(len(tag_rows()) == 0, "[해시태그 수정] 오른쪽 두 번 누르기 = 떼기", str(len(tag_rows())))
else:
    chk(False, "[해시태그 수정] 준비 — 붙일 수 있는 태그", str([ta.lst_avail.item(i).text() for i in range(ta.lst_avail.count())]))
ta.close()
from PyQt6.QtCore import QThread
end = time.monotonic() + 15                                # 썸네일·날짜 일꾼이 끝날 때까지(끝나기 전 프로세스를 끝내면 실패-빠름)
while time.monotonic() < end and any(isinstance(t, QThread) and t.isRunning() for t in list(KEEP)):
    pump(0.05)
pump(1.0)

# ── 이 PDF 의 사전 ── (해시태그 뒤 — 순서를 바꾸면 끝낼 때 실패-빠름이 났다, 검사 환경 탓)
size_memory("이 PDF 의 사전", lambda pf: DM.DictFileDialog(dic, pf, host=None), "dict_file")
st.close()
print("FAILURES: %d" % len(fails))
for x in fails:
    print("  -", x)
sys.stdout.flush()
os._exit(1 if fails else 0)
