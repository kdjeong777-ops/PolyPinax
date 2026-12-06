# -*- coding: utf-8 -*-
"""열람 이력 암호 — 점검 261205-61 H2·H3·M7·L3·L16·J1 고침 (261205-63, 열람 이력 SOT §5·§10·§11).

실제 환경설정 창·실제 암호 창 단추 누름으로(오프스크린, 시험 설정 폴더 — 검사 작성 SOT §14.7.2 의 3).
A. '열람 이력 사용' 을 켤 때 외장이 켜져 있고 암호가 없으면 정하기 창 — 취소하면 외장만 꺼짐, 안내 줄, 풍선 문구(H2·L3)
B. 암호 8자 미만 거절(J1)
C. [복구 키로 다시 정하기] — 틀린 키는 기억하지 않음, 맞는 키는 정함, 확인할 파일이 없으면 새 복구 키를 물음(H3)
D. 머리 n_pw·n_rk = 2^17, 옛 2^14 파일 읽기·쓰면 2^17 로 다시 감쌈, 너무 큰 n 거절(J1)
E. 암호 창이 끝나면 칸이 비고 창이 지워짐(M7)
F. 두 스레드가 history_keys.json 을 함께 써도 깨지지 않음(L16)
G. [풀기]가 메인을 막지 않음(scrypt 2^17 은 배경 — §10)
"""
import os, sys, tempfile, threading, time, json, base64, secrets
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("read_history_pw")
from PyQt6.QtCore import QStandardPaths, QTimer, QEvent
QStandardPaths.setTestModeEnabled(True)             # 실제 설정 폴더(history_keys.json)를 쓰지 않는다
from PyQt6.QtWidgets import QApplication, QMessageBox, QDialogButtonBox, QPushButton
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "열람 이력 암호", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(t=0.2):
    end = time.monotonic() + t
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def flush_deletes():
    for _ in range(3):
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


from viewer import read_history as rh
from viewer.widgets import history_pw_dialog as hpd
from viewer.widgets.settings_dialog import SettingsDialog

tmp = Path(tempfile.mkdtemp(prefix="polypdf_rhpw_"))
ext = tmp / "외장"
(ext / "자료").mkdir(parents=True)
empty = tmp / "빈드라이브"
empty.mkdir()
_real_roots = getattr(rh, "drive_roots", None)
rh.drive_roots = lambda: [str(r) for r in rh.EXTRA_DRIVE_ROOTS]   # 이 PC 의 실제 드라이브는 훑지 않는다
rh.EXTRA_DRIVE_ROOTS[:] = [str(ext)]

_answer = {"q": QMessageBox.StandardButton.Yes}
QMessageBox.question = staticmethod(lambda *a, **k: _answer["q"])
_warn = []
QMessageBox.warning = staticmethod(lambda *a, **k: _warn.append(a) or QMessageBox.StandardButton.Ok)
_rk_shown = []
_orig_rk_exec = hpd.RecoveryKeyDialog.exec
hpd.RecoveryKeyDialog.exec = lambda self: (_rk_shown.append(self.findChild(hpd.QLineEdit, "historyRecoveryKey").text()), 1)[1]


def ok_button(dlg):
    bb = dlg.findChild(QDialogButtonBox)
    return bb.button(QDialogButtonBox.StandardButton.Ok)


def nopw(sd):
    """안내 줄이 보이나 — 없으면 None(수정 전 코드)."""
    lbl = getattr(sd, "lbl_rh_nopw", None)
    return None if lbl is None else lbl.isVisibleTo(sd)


def kdf14(secret, salt):
    """옛 파일(머리 n = 2^14)을 만드는 열쇠 — 앱 코드와 따로."""
    import hashlib
    return hashlib.scrypt(secret.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)


try:
    # ── A. 사용을 켤 때 정하기 창(H2)·안내 줄·풍선(L3) ──────────────────────
    rh.keyring_clear()
    pw_calls = []
    _orig_pw_exec = hpd.PasswordDialog.exec
    hpd.PasswordDialog.exec = lambda self: (pw_calls.append(self), 0)[1]          # [취소]
    sd = SettingsDialog({"read_history": {"on": False, "drive": True, "name": ""}})
    sd.show(); pump()
    chk(sd.chk_rh_drive.isChecked(), "A 외장 기록은 기본 켬(J2 ① 유지)")
    sd.chk_rh_on.click(); pump()
    chk(len(pw_calls) == 1, "A '열람 이력 사용' 을 켤 때 외장이 켜져 있고 암호가 없으면 정하기 창", len(pw_calls))
    chk(sd.chk_rh_on.isChecked() and not sd.chk_rh_drive.isChecked(), "A 취소하면 외장만 꺼지고 사용은 켠 채",
        (sd.chk_rh_on.isChecked(), sd.chk_rh_drive.isChecked()))
    chk(nopw(sd) is False, "A 외장이 꺼지면 안내 줄 없음")
    flush_deletes()
    chk(not sd.findChildren(hpd.PasswordDialog), "E 환경설정이 연 암호 창은 끝나면 지운다(deleteLater)",
        len(sd.findChildren(hpd.PasswordDialog)))
    tip = sd.chk_rh_on.toolTip()
    chk("외장 드라이브" in tip and "설정 폴더에만" not in tip, "A 풍선이 외장 기록과 맞다(L3)", tip)
    sd.close(); sd.deleteLater(); flush_deletes()
    sd2 = SettingsDialog({"read_history": {"on": True, "drive": True, "name": ""}})
    sd2.show(); pump()
    chk(nopw(sd2) is True, "A 사용·외장이 켜졌는데 암호가 없으면 안내 줄")

    def _set_and_accept(self):
        pw_calls.append(self)
        rh.keyring_set("password-1", rh.new_recovery_key(), rh.now())
        return 1
    hpd.PasswordDialog.exec = _set_and_accept
    sd2.chk_rh_drive.click(); pump()                     # 끄기
    sd2.chk_rh_drive.click(); pump()                     # 다시 켜기 → 정하기 창 [확인]
    chk(sd2.chk_rh_drive.isChecked() and nopw(sd2) is False, "A 암호를 정하면 외장 켬·안내 줄 사라짐")
    sd2.close(); sd2.deleteLater(); flush_deletes()
    hpd.PasswordDialog.exec = _orig_pw_exec
    rh.keyring_clear()

    # ── B. 8자 미만 거절(J1) ─────────────────────────────────────────────
    chk(rh.MIN_PW_LEN == 8 and rh.SCRYPT_N == 2 ** 17, "B MIN_PW_LEN 8·SCRYPT_N 2^17", (rh.MIN_PW_LEN, rh.SCRYPT_N))
    d = hpd.PasswordDialog()
    d.show(); pump()
    d.ed_pw.setText("abcdefg"); d.ed_pw2.setText("abcdefg")
    ok_button(d).click(); pump()
    chk(d.isVisible() and not rh.keyring_get()[0] and "8" in d.note.text(), "B 7자 암호는 거절", d.note.text())
    d.reject(); d.deleteLater(); flush_deletes()

    # ── 외장 파일 하나(복구 키 rk1) ───────────────────────────────────────
    rk1 = rh.new_recovery_key()
    rh.keyring_set("password-1", rk1, 100.0)
    pe = ext / "자료" / "a.pdf"
    pe.write_bytes(b"%PDF-1.4\n% test\n")
    r0 = rh.save_job(str(pe), None, {"page": 3, "at": rh.now(), "user": "시험사람"}, True, db_path=tmp / "c.db")
    f = rh.drive_file(str(ext), "시험사람")
    chk(r0 is None and f.exists(), "D 외장 파일을 쓴다", r0)

    def head_of(p):
        raw = Path(p).read_bytes()
        return json.loads(raw[len(rh._MAGIC):].partition(b"\n")[0].decode("utf-8"))
    h = head_of(f)
    chk(h.get("n_pw") == 2 ** 17 and h.get("n_rk") == 2 ** 17, "D 새 파일 머리 n_pw·n_rk = 2^17", h.get("n_pw"))
    rh.keyring_clear()

    # ── C. 복구 키 확인(H3) ──────────────────────────────────────────────
    wrong = rh.new_recovery_key()
    d = hpd.PasswordDialog()
    d.show(); pump()
    d.btn_rk.click(); pump()
    d.ed_pw.setText("new-password"); d.ed_pw2.setText("new-password"); d.ed_rk.setText(wrong)
    ok_button(d).click(); pump()
    chk(d.isVisible() and rh.keyring_get() == ("", "", 0.0), "C 틀린 복구 키는 기억하지 않는다", rh.keyring_get()[1][:4])
    chk("맞지 않" in d.note.text(), "C 틀린 복구 키 — 창에 알림", d.note.text())
    d.ed_pw.setText("new-password"); d.ed_pw2.setText("new-password"); d.ed_rk.setText(rk1.lower().replace("-", ""))
    _rk_shown.clear()
    ok_button(d).click(); pump()
    kpw, krk, _ = rh.keyring_get()
    chk(not d.isVisible() and kpw == "new-password" and krk == rk1 and not _rk_shown,
        "C 맞는 복구 키(소문자·하이픈 없이) → 새 암호로 정함, 새 복구 키 창 없음", (kpw, krk == rk1, len(_rk_shown)))
    chk(d.ed_pw.text() == "" and d.ed_pw2.text() == "" and d.ed_rk.text() == "", "E 창이 끝나면 암호·복구 키 칸을 비운다")
    d.deleteLater(); flush_deletes()
    rh.keyring_clear()
    rh.EXTRA_DRIVE_ROOTS[:] = [str(empty)]
    d = hpd.PasswordDialog()
    d.show(); pump()
    d.btn_rk.click(); pump()
    _answer["q"] = QMessageBox.StandardButton.No
    d.ed_pw.setText("new-password"); d.ed_pw2.setText("new-password"); d.ed_rk.setText(rk1)
    ok_button(d).click(); pump()
    chk(d.isVisible() and rh.keyring_get()[1] == "", "C 확인할 파일이 없으면 묻고, [아니요] 면 기억하지 않는다")
    _answer["q"] = QMessageBox.StandardButton.Yes
    _rk_shown.clear()
    d.ed_pw.setText("new-password"); d.ed_pw2.setText("new-password"); d.ed_rk.setText(rk1)
    ok_button(d).click(); pump()
    krk = rh.keyring_get()[1]
    chk(not d.isVisible() and krk and krk != rk1 and _rk_shown == [krk], "C [예] 면 새 복구 키를 만들어 보여 준다", (krk == rk1, len(_rk_shown)))
    d.deleteLater(); flush_deletes()
    rh.keyring_clear()
    rh.EXTRA_DRIVE_ROOTS[:] = [str(ext)]

    # ── D. 옛 2^14 파일·너무 큰 n ────────────────────────────────────────
    old = rh.drive_file(str(ext), "옛사람")
    dk = secrets.token_bytes(32)
    s1, s2 = secrets.token_bytes(16), secrets.token_bytes(16)
    oh = {"v": 1, "kdf": "scrypt", "n": 2 ** 14,
          "salt_pw": base64.b64encode(s1).decode(), "wrap_pw": rh._wrap(kdf14("old-pass", s1), dk), "pw_at": 50.0,
          "salt_rk": base64.b64encode(s2).decode(), "wrap_rk": rh._wrap(kdf14(rk1, s2), dk)}
    body = rh._wrap(dk, json.dumps({"files": {}, "sessions": [], "_rk": rk1}).encode("utf-8"))
    old.write_bytes(rh._MAGIC + json.dumps(oh).encode() + b"\n" + body.encode())
    try:
        doc = rh.drive_load(old, "old-pass", "")
        chk(doc is not None, "D 옛 2^14 파일(머리 n)을 암호로 읽는다")
    except Exception as e:
        doc = None
        chk(False, "D 옛 2^14 파일(머리 n)을 암호로 읽는다", repr(e))
    rh.keyring_set("old-pass", "", 50.0)
    rh.save_job(str(pe), None, {"page": 2, "at": rh.now(), "user": "옛사람"}, True, db_path=tmp / "c.db")
    h = head_of(old)
    chk(h.get("n_pw") == 2 ** 17 and h.get("n_rk") == 2 ** 17, "D 옛 파일을 쓰면 2^17 로 다시 감싼다", (h.get("n_pw"), h.get("n_rk")))
    try:
        rh.drive_load(old, "", rk1)
        chk(True, "D 다시 감싼 뒤 복구 키로도 풀린다")
    except rh.DriveLocked:
        chk(False, "D 다시 감싼 뒤 복구 키로도 풀린다")
    big = dict(h, n_pw=2 ** 20)
    raw = old.read_bytes()
    old.write_bytes(rh._MAGIC + json.dumps(big).encode() + b"\n" + raw[len(rh._MAGIC):].partition(b"\n")[2])
    t0 = time.perf_counter()
    try:
        rh.drive_load(old, "old-pass", "")
        chk(False, "D 머리 n 이 너무 크면 거절")
    except rh.DriveLocked:
        chk(time.perf_counter() - t0 < 1.0, "D 머리 n 이 너무 크면 거절")
    rh.keyring_clear()

    # ── F. 두 스레드가 history_keys.json 을 함께 씀(L16) ─────────────────
    errs = []

    def writer(tag):
        for i in range(60):
            try:
                rh.keyring_set("pass-%s-%d" % (tag, i), rk1, float(i))
            except Exception as e:
                errs.append(repr(e))
    ths = [threading.Thread(target=writer, args=(t,)) for t in ("a", "b", "c")]
    for t in ths:
        t.start()
    writer("m")
    for t in ths:
        t.join()
    kp = rh._keys_path()
    left = [p.name for p in kp.parent.glob(kp.name + "*.tmp")]
    chk(not errs and rh.keyring_get()[0].startswith("pass-") and not left, "F 여러 스레드가 함께 써도 실패·남은 임시 파일 없음",
        (errs[:2], left[:2]))
    rh.keyring_clear()

    # ── G. [풀기]가 메인을 막지 않음 · 칸 비우기 ─────────────────────────
    ticks = []
    tm = QTimer(); tm.setInterval(20); tm.timeout.connect(lambda: ticks.append(time.perf_counter())); tm.start()
    u = hpd.UnlockDialog(str(f))
    u.show(); pump()
    u.ed_pw.setText("password-1")
    b_ok = next(b for b in u.findChildren(QPushButton) if b.text() == "풀기")
    ticks.clear()
    t0 = time.perf_counter()
    b_ok.click()
    dt = time.perf_counter() - t0
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    tm.stop()
    chk(u.result_kind == "unlocked" and rh.keyring_get()[0] == "password-1", "G 암호로 풀고 기억", u.result_kind)
    chk(dt > 0.3 and len(ticks) >= 5 and (max(gaps) if gaps else 9) < 0.3,
        "G 푸는 동안 메인 이벤트가 돈다(배경 scrypt)", (round(dt, 2), len(ticks), round(max(gaps), 2) if gaps else None))
    chk(u.ed_pw.text() == "" and u.ed_rk.text() == "", "E 풀기 창이 끝나면 칸을 비운다")
    u.deleteLater(); flush_deletes()

    # ── H. 중앙 DB files 상한(지휘 덧붙임 ②) ─────────────────────────────
    mf = getattr(rh, "MAX_FILES", None)
    chk(mf == 20000, "H files 상한 MAX_FILES = 20000", mf)
    rh.MAX_FILES = 5
    st = rh.CentralStore(tmp / "cap.db")
    st.put_session({"uid": "u0", "key": "k0", "user": "u", "host": "h", "opened": 1.0, "closed": 2.0, "start_page": 0,
                    "end_page": 0, "pages_seen": 1, "active_s": 60.0, "deco_pages": 0})
    for i in range(8):
        st.touch("k%d" % i, "p%d" % i, 0, 100.0 + i, "u")
    keys = sorted(r[0] for r in st.conn.execute("SELECT key FROM files"))
    chk(keys == ["k3", "k4", "k5", "k6", "k7"], "H 넘으면 가장 오래 안 본 파일 행부터 지운다", keys)
    chk(len(st.sessions("k0")) == 1, "H 지운 파일의 세션 행은 남긴다")
    st.close()
    rh.MAX_FILES = mf or 20000

    # ── I. 같은 머리면 scrypt 열쇠 재사용(지휘 덧붙임 ③) ────────────────
    calls = []
    _orig_kdf = rh._kdf
    rh._kdf = lambda *a, **k: (calls.append(1), _orig_kdf(*a, **k))[1]
    rh.keyring_set("password-1", rk1, 100.0)
    rh.save_job(str(pe), None, {"page": 4, "at": rh.now(), "user": "시험사람"}, True, db_path=tmp / "c.db")
    calls.clear()
    rh.save_job(str(pe), None, {"page": 5, "at": rh.now(), "user": "시험사람"}, True, db_path=tmp / "c.db")
    chk(len(calls) == 0, "I 같은 암호·같은 머리로 다시 쓰면 scrypt 를 다시 돌리지 않는다", len(calls))
    rh.keyring_set("password-2", rk1, 300.0)
    chk(not getattr(rh, "_KDF_CACHE", {1: 1}), "I 기억한 암호가 바뀌면 열쇠 캐시를 비운다")
    rh._kdf = _orig_kdf
    rh.keyring_clear()

    # ── J. [새로 시작]의 USB 지우기는 배경(지휘 덧붙임 ①) ─────────────────
    thr = []
    _orig_remove = os.remove
    os.remove = lambda p, *a, **k: (thr.append(threading.current_thread() is threading.main_thread()), _orig_remove(p, *a, **k))[1]
    hpd.PasswordDialog.exec = lambda self: 0
    u = hpd.UnlockDialog(str(f))
    u.show(); pump()
    u._reset(); pump()
    os.remove = _orig_remove
    hpd.PasswordDialog.exec = _orig_pw_exec
    chk(not f.exists() and thr == [False], "J [새로 시작]은 외장 파일을 배경 스레드에서 지운다", thr)
    u.deleteLater(); flush_deletes()
finally:
    try:
        rh.keyring_clear()
    except Exception:
        pass

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(0 if not fails else 1)
