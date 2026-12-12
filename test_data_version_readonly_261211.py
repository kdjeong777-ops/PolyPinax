# -*- coding: utf-8 -*-
"""261211-66(점검 261211-65 K1·K4, 단어학습 SOT §4 ③ · 단어장 SOT §3.2 · 릴리스 SOT §2.4 ③): 읽기만 DB 의 쓰는 길.

실제 `MainWindow` 를 시험 설정 폴더로 띄운다(사용자 설정 폴더는 쓰지 않는다):
K1. 전달 묶음 받기(`open_share_bundle` → `share_bundle.apply_records`) — study.db 가 새 판(읽기만)이면
    OCR 만 건너뛰고(판·내용 그대로) 고른 낱말·고친 글은 넣으며, 끝 창에 '새 판' 한 줄
K1b. 쓸 수 있는 study.db 면 받은 OCR 을 그대로 넣는다(되돌림 없음)
K4. 사전 고르기 판(환경설정 `고급 › 사전`) — 새 판 dict.db 면 한 줄을 보이고 dict.db 에 쓰는 단추를 끄며
    옮기기도 하지 않는다. 읽기·파일 단추(내보내기·백업)는 그대로.
    [적용]의 `_apply_dict_default` 는 예외 없이 아무것도 쓰지 않고, `사용자 뜻 편집` 은 창 없이 상태 줄 한 줄,
    단어장 창 `사전` 의 [기본 사전으로] 는 꺼진다.
"""
import os, sys, time, tempfile, shutil, sqlite3, contextlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)                                  # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog, QDialog

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_dv_ro_%d" % os.getpid())
import modal_guard                                                       # §14.7.2-6
modal_guard.install(echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


@contextlib.contextmanager
def raw(p):
    c = sqlite3.connect(str(p))
    try:
        yield c
        c.commit()
    finally:
        c.close()


def uv(p):
    with raw(p) as c:
        return c.execute("PRAGMA user_version").fetchone()[0]


root = Path(tempfile.mkdtemp(prefix="polypdf_dv_ro_"))
try:
    from viewer import settings_store
    logged = []
    settings_store._log_error = lambda text: logged.append(text)
    from viewer.settings_store import settings_dir
    chk("polypdf_dv_ro" in str(settings_dir()) or "qttest" in str(settings_dir()).lower(), "0 시험 설정 폴더", str(settings_dir()))

    # 새 판 dict.db — 앱이 열기 전에(시작 배경 준비도 넣지 않는다)
    from viewer.study import dict_store as DS
    dpath = DS.default_db_path()
    dpath.parent.mkdir(parents=True, exist_ok=True)
    s = DS.DictStore(dpath)
    s.add_source("base_x", "검사 사전", priority=50)
    s.conn.commit()
    s.close()
    DNEW = DS.SCHEMA_VERSION + 1
    with raw(dpath) as c:
        c.execute(f"PRAGMA user_version = {DNEW}")
        en0 = sorted(c.execute("SELECT source_id, enabled, priority FROM dict_source").fetchall())

    from viewer.study import study_store as ss
    ss.enable_pending(False)
    folder = root / "f"; folder.mkdir()
    a = folder / "a.pdf"
    d = fitz.open(); d.new_page().insert_text((40, 80), "alpha"); d.save(str(a)); d.close()

    infos = []
    QMessageBox.question = staticmethod(lambda *a_, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a_, **k: infos.append(str(a_[2] if len(a_) > 2 else "")))
    QMessageBox.warning = staticmethod(lambda *a_, **k: infos.append("W:" + str(a_[2] if len(a_) > 2 else "")))
    from viewer.app import MainWindow
    from viewer import share_controller
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); spin(0.3)
    mw.open_folder(str(folder)); spin(0.8)

    from viewer.study.study_store import StudyStore, UserStore, file_key_for
    from viewer.text_fix_store import store as fix_store
    W = [{"surface": "alpha", "lemma": "alpha", "x0": 1, "y0": 1, "x1": 9, "y1": 9}]
    k = file_key_for(a)
    st = StudyStore(); st.save_page(k, 0, "saved text", dpi=300, engine="t", source="ocr", conf=90, words=W, lang="en")
    st.set_meta(k, str(a), 1, "en"); spath = st.db_path; st.close()
    us = UserStore(); us.add_event(k, "alpha", "select"); us.close()
    fix_store().set_fix(str(a), 0, 0, "fixed line")

    out = root / "send" / "a.polypdf.zip"; out.parent.mkdir()
    share_controller.ShareDialog.exec = lambda self_: QDialog.DialogCode.Accepted
    QFileDialog.getSaveFileName = staticmethod(lambda *a_, **k_: (str(out), ""))
    mw.action_share_files([str(a)]); spin(0.3)
    chk(out.exists(), "K1-0 묶음을 만든다")

    # ── K1b 쓸 수 있는 study.db — 받은 OCR 이 들어간다 ──
    recv0 = root / "recv0"; recv0.mkdir()
    mw._share_ask_dest = lambda zp, n: recv0
    infos.clear()
    mw.open_share_bundle(out); spin(0.4)
    st = StudyStore()
    try:
        sv = st.saved_page(file_key_for(recv0 / "a.pdf"), 0)
    finally:
        st.close()
    chk(bool(sv) and sv[0] == "saved text", "K1b 쓸 수 있는 study.db 면 받은 OCR 을 넣는다", str(sv))
    chk(not any("새 판" in m for m in infos), "K1b 그때는 '새 판' 줄이 없다", str(infos))

    # ── K1 새 판 study.db ──
    if getattr(mw, "_study_store", None) is not None:
        mw._study_store.close(); mw._study_store = None
    SNEW = ss.STUDY_DB_VERSION + 1
    with raw(spath) as c:
        c.execute(f"PRAGMA user_version = {SNEW}")
        n_ocr0 = c.execute("SELECT COUNT(*) FROM ocr_page").fetchone()[0]
    ss._RO_LOGGED["done"] = False
    recv = root / "recv"; recv.mkdir()
    mw._share_ask_dest = lambda zp, n: recv
    infos.clear()
    mw.open_share_bundle(out); spin(0.4)
    na = recv / "a.pdf"
    kn = file_key_for(na)
    chk(na.exists(), "K1-1 PDF 는 푼다")
    with raw(spath) as c:
        n_ocr = c.execute("SELECT COUNT(*) FROM ocr_page").fetchone()[0]
        n_new = c.execute("SELECT COUNT(*) FROM ocr_page WHERE file_key=?", (kn,)).fetchone()[0]
    chk(uv(spath) == SNEW and n_ocr == n_ocr0 and n_new == 0, "K1-2 새 판 study.db 는 판·내용 그대로(OCR 은 넣지 않음)",
        f"uv={uv(spath)} n={n_ocr}/{n_ocr0} new={n_new}")
    us = UserStore()
    try:
        chk("alpha" in us.selected_set(kn), "K1-3 고른 낱말은 그대로 넣는다(뒤 자료가 빠지지 않는다)")
    finally:
        us.close()
    chk(bool(fix_store().get_fixes(str(na), 0)), "K1-4 고친 글도 넣는다")
    msg = "\n".join(infos)
    chk("새 판" in msg and "실패" not in msg, "K1-5 끝 창에 '새 판' 한 줄(실패 알림 아님)", msg)

    # ── K4 새 판 dict.db ──
    dic = mw._study_get_dict()
    chk(dic.read_only and dic.newer, "K4-0 새 판 사전 — 읽기만")
    from viewer.widgets.dict_manager_dialog import DictManagerPanel, DictFileDialog
    panel = DictManagerPanel(dic, mw._prefs, host=mw, mode="default")
    lbl = getattr(panel, "lbl_ro", None)
    chk(lbl is not None and not lbl.isHidden() and "새 판" in lbl.text(), "K4-1 판에 '새 판' 한 줄",
        lbl.text() if lbl is not None else "없음")
    off = [n for n in ("btn_import", "btn_wikt", "btn_adv", "btn_delete", "btn_restore", "btn_user", "btn_add", "btn_up")
           if getattr(panel, n).isEnabled()]
    chk(not off, "K4-2 dict.db 에 쓰는 단추는 꺼진다", str(off))
    refresh = getattr(panel, "btn_refresh", None)
    chk(refresh is not None and not refresh.isEnabled(), "K4-3 폴더 [새로고침] 도 꺼진다")
    chk(panel.btn_export.isEnabled() and panel.btn_backup.isEnabled(), "K4-4 내보내기·백업은 그대로")
    use0 = set(panel._use)
    for i in range(panel.lst_use.count()):
        panel.lst_use.item(i).setSelected(True)
    panel._remove()
    chk(set(panel._use) == use0, "K4-5 옮기기(두 번 누르기·Enter 길)도 하지 않는다", f"{panel._use} vs {use0}")
    err = None
    try:
        mw._apply_dict_default([], [s_[0] for s_ in reversed(en0)])
    except Exception as e:                                    # noqa: BLE001
        err = e
    with raw(dpath) as c:
        en1 = sorted(c.execute("SELECT source_id, enabled, priority FROM dict_source").fetchall())
    chk(err is None, "K4-6 [적용] 의 기본 선택 쓰기가 예외로 끊기지 않는다", repr(err))
    chk(en1 == en0 and uv(dpath) == DNEW, "K4-7 dict.db 는 그대로", f"{en1} vs {en0}")
    opened = []
    from viewer.widgets import user_terms_dialog as UTD
    UTD.UserTermsDialog.exec = lambda self_: opened.append(1) or 0
    msgs = []
    orig_show = mw.status.showMessage
    mw.status.showMessage = lambda m, t=0: msgs.append(m)
    try:
        mw._action_user_terms()
    finally:
        mw.status.showMessage = orig_show
    chk(not opened and any("단어장" in m and "새 판" in m for m in msgs),"K4-8 사용자 뜻 편집은 창 없이 상태 줄 한 줄", f"{opened} {msgs}")
    fd = DictFileDialog(dic, mw._prefs, host=mw, parent=mw)
    chk(not fd.btn_make_default.isEnabled(), "K4-9 이 PDF 판의 [기본 사전으로] 는 꺼진다")
    fd._saved = True
    fd.close()
    panel.deleteLater()
finally:
    try:
        mw.close()
    except Exception:
        pass
    shutil.rmtree(root, ignore_errors=True)

print()
print("ALL PASS" if not fails else f"FAIL {len(fails)}: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)
