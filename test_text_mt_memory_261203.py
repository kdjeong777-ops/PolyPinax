# -*- coding: utf-8 -*-
"""261203-15(텍스트 창 SOT §11.8): 번역창 번역 기억 — 문장 단위 DB `mt_memory.db`.

사용자 결정(2026-12-03): 방식 "문장 단위 DB (추천)" · 상한 "200MB (추천)" · 암호 PDF "남기지 않음 (추천)" · 지우기 단추 "환경설정 (추천)".

실제 MainWindow 를 **따로 띄운 프로세스**(앱을 다시 켜는 것과 같다)에서, 텍스트 탭·[번역] 켬으로 쪽을 번역하게 하고 모델 호출 수를 센다:
A 처음 띄우면 모델로 번역하고 기억에 남긴다
B 다시 띄우면 같은 쪽을 **모델 없이**(호출 0) 같은 번역으로 — 앱을 다시 켜도 다시 번역하지 않는다
C 모델이 바뀌면(규칙 판을 바꾼 프로세스) 기억을 버리고 다시 번역한다
D 열 때 암호를 물은 PDF(기억한 암호로 열림)는 Word 저장 '끝까지 번역해 담기' 로 번역해도 기억에 남지 않는다
  (텍스트 창 줄 뽑기는 암호 PDF 를 암호 없이 열어 글이 안 나온다 — 따로 남긴 한계, 그래서 번역창 길은 시험할 수 없다)
그리고 이 프로세스의 배경 스레드에서 `MtMemory` 로:
E 상한을 넘으면 오래 안 쓴 것부터 지워 상한 아래로 — 최근 것은 남는다
F 메인 스레드에서는 DB 를 열지 않는다(응답성 SOT §4 ⑤)
G 환경설정 › 관리의 [번역 기억 지우기] — 확인 뒤 배경에서 비운다
"""
import os, sys, json, tempfile, shutil, time, subprocess, threading
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path

CHILD = len(sys.argv) > 1 and sys.argv[1] == "--child"

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
APP_NAME = sys.argv[2] if CHILD else "polypdf_mt_memory_%d" % os.getpid()
QCoreApplication.setApplicationName(APP_NAME)
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "번역 기억", echo=False)   # 검사 작성 SOT §14.7.2 의 6


def pump(ms=0):
    t0 = time.perf_counter()
    while True:
        app.processEvents()
        if (time.perf_counter() - t0) * 1000 >= ms:
            break
        time.sleep(0.005)


def in_thread(fn):
    """배경 스레드에서 fn() — 기억 DB 는 메인에서 열리지 않는다."""
    box = {}
    t = threading.Thread(target=lambda: box.__setitem__("r", fn()))
    t.start(); t.join()
    return box.get("r")


# ─────────────────────────── 자식: 실제 앱으로 한 쪽 번역 ───────────────────────────
if CHILD:
    pdf, rules, pw, mode = sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6]
    from viewer.study import mt_memory, offline_mt as mt
    mt_memory.MEMORY_RULES = int(rules)              # C: 모델이 바뀐 것과 같다(model_id 가 달라진다)
    calls = {"n": 0}
    _raw = mt.Engine._raw

    def counted(self, pair, sents, nbest=1):
        calls["n"] += len(sents)
        return _raw(self, pair, sents, nbest)
    mt.Engine._raw = counted
    out = {"ok": False}
    try:
        if pw:
            from viewer import secure_store
            secure_store.set_session(pdf, pw)
        from viewer.app import MainWindow
        from viewer.history import HistoryItem
        from viewer.widgets import translate_pane as _tpm
        mw = MainWindow(); mw.resize(1400, 900); mw.show(); app.processEvents()
        fx.autotag_off(mw)
        mw._load_main(HistoryItem(pdf, 0, "", "bookmark")); fx.wait_main_open(mw)
        mw._vm_text(); pump(300)
        tp = mw.text_panel; pane = tp.tr_pane
        if not tp.translate_enabled():
            tp.btn_tr.setChecked(True); pump(100)
        word_ok = None
        if mode == "word":
            # D: 암호 PDF 는 텍스트 창 줄 뽑기가 열지 못해(암호 없이 연다 — 따로 남긴 한계) Word 저장 '끝까지 번역해 담기'(§7.1) 길로
            from PyQt6.QtWidgets import QFileDialog
            dst = os.path.join(os.path.dirname(pdf), "out.docx")
            QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (dst, ""))
            mw._on_text_export_word("page"); pump(300)
            word_ok = any(f.endswith(".docx") for f in os.listdir(os.path.dirname(pdf)))
        t0 = time.perf_counter()
        filled = False
        while mode != "word" and time.perf_counter() - t0 < 90:
            pump(30)
            if pane._out and all(o != _tpm.PENDING for o in pane._out) and any(o.strip() for o in pane._out):
                filled = True
                break
        pump(300)
        mem = mt_memory.default()
        out = {"ok": filled if mode != "word" else bool(word_ok), "raw": calls["n"], "texts": list(pane._out),
               "protected": bool(getattr(mw.main_view._doc, "password_protected", False)),
               "count": in_thread(mem.count), "path": str(mem.path)}
        try:
            mw.close(); pump(200)
        except Exception:
            pass
    except Exception as e:                      # noqa: BLE001
        out = {"ok": False, "err": repr(e)}
    print("RESULT " + json.dumps(out, ensure_ascii=False))
    sys.stdout.flush()
    os._exit(0)

# ─────────────────────────── 부모 ───────────────────────────
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


from viewer.study import mt_memory, offline_mt as mt
root = Path(tempfile.mkdtemp(prefix="polypdf_mtmem_"))
try:
    db = mt_memory.default_path()
    for q in (db, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
        if q.exists():
            q.unlink()

    # ── F 메인 스레드에서는 열지 않는다 ──
    m_main = mt_memory.MtMemory(root / "main_guard.db")
    m_main.put_many("en-ko", 1, [("Hello.", "안녕.")])
    chk(m_main.get_many("en-ko", 1, ["Hello."]) == {} and not (root / "main_guard.db").exists(),
        "F 메인 스레드에서 부르면 DB 를 열지도 쓰지도 않는다")

    # ── E 상한 — 오래 안 쓴 것부터 ──
    cap = 256 * 1024
    m = mt_memory.MtMemory(root / "cap.db", max_bytes=cap, mid="test")

    def fill_cap():
        m.put_many("en-ko", 1, [("old sentence %05d " % i + "x" * 150, "옛 문장 %d" % i) for i in range(1200)])
        c = m._conn()
        with c:
            c.execute("UPDATE mt SET used = used - 30")          # 한 달 전에 쓴 것으로
        m.put_many("en-ko", 1, [("new sentence %05d " % i + "y" * 150, "새 문장 %d" % i) for i in range(1200)])
        m.trim()
        c = m._conn()
        old = c.execute("SELECT COUNT(*) FROM mt WHERE src LIKE 'old%'").fetchone()[0]
        new = c.execute("SELECT COUNT(*) FROM mt WHERE src LIKE 'new%'").fetchone()[0]
        size = m.size_bytes()
        m.close()
        return old, new, size
    old_n, new_n, size = in_thread(fill_cap)
    chk(size <= cap, "E 상한을 넘으면 상한 아래로 줄인다", "%d > %d" % (size, cap))
    chk(new_n > 0 and old_n < 1200 and (old_n == 0 or new_n == 1200),
        "E 오래 안 쓴 것부터 지운다 — 최근 것이 남는다", "old %d new %d" % (old_n, new_n))

    have_mt = mt.engine_importable() and all(mt.model_ready(p) for p in mt.PAIRS)
    if not have_mt:
        print("SKIP - 번역 모델(public\\mt)·엔진이 없다 — A~D 건너뜀")
    else:
        src = root / "doc.pdf"
        shutil.copy(fx.text_pdf(), src)
        enc = root / "enc.pdf"
        import fitz
        d = fitz.open(str(src)); d.save(str(enc), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o"); d.close()

        def child(pdf, rules=mt_memory.MEMORY_RULES, pw="", mode="pane"):
            r = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", APP_NAME, str(pdf), str(rules), pw, mode],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, cwd=HERE)
            for line in (r.stdout or "").splitlines():
                if line.startswith("RESULT "):
                    return json.loads(line[7:])
            return {"ok": False, "err": (r.stdout or "")[-800:] + (r.stderr or "")[-1500:]}

        a = child(src)
        chk(a.get("ok") and a.get("raw", 0) > 0 and a.get("count", 0) > 0,
            "A 처음 띄우면 모델로 번역하고 기억에 남긴다", str({k: a.get(k) for k in ("ok", "raw", "count", "err")}))
        chk(Path(a.get("path", "")).parent == db.parent and Path(a.get("path", "")).name == "mt_memory.db",
            "A 기억은 설정 폴더의 mt_memory.db", a.get("path", ""))
        b = child(src)
        chk(b.get("ok") and b.get("raw", -1) == 0, "B 다시 띄우면 같은 쪽을 모델 없이(호출 0)",
            str({k: b.get(k) for k in ("ok", "raw", "err")}))
        chk(b.get("texts") == a.get("texts"), "B 기억에서 꺼낸 번역이 처음 번역과 같다")
        c = child(src, rules=mt_memory.MEMORY_RULES + 1)
        chk(c.get("ok") and c.get("raw", 0) > 0, "C 모델이 바뀌면 기억을 버리고 다시 번역한다",
            str({k: c.get(k) for k in ("ok", "raw", "err")}))

        for q in (db, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
            if q.exists():
                q.unlink()
        e = child(enc, pw="u", mode="word")
        chk(e.get("ok") and e.get("protected") is True and e.get("raw", 0) > 0,
            "D 준비 — 암호 PDF 를 기억한 암호로 열어 Word 저장으로 번역했다", str({k: e.get(k) for k in ("ok", "protected", "raw", "err")}))
        chk(e.get("count", -1) == 0, "D 열 때 암호를 물은 PDF 의 번역은 기억에 남지 않는다", str(e.get("count")))

    # ── G 환경설정 [번역 기억 지우기] ──
    def seed():
        mm = mt_memory.default()
        mm.put_many("en-ko", 1, [("Seed sentence %d." % i, "씨앗 %d." % i) for i in range(50)])
        n = mm.count()
        mm.close()
        return n
    chk(in_thread(seed) >= 50, "G 준비 — 기억에 50문장")
    from PyQt6.QtWidgets import QMessageBox
    from viewer.widgets import settings_dialog as sd
    asked = []
    _q = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(a[1] if len(a) > 1 else ""), QMessageBox.StandardButton.Yes)[1])
    try:
        dlg = sd.SettingsDialog({}, None, host=None, page="manage")
        dlg.show(); pump(100)
        dlg._ensure_page("manage") if hasattr(dlg, "_ensure_page") else None
        pump(50)
        dlg.btn_mt_memory_clear.click()
        t0 = time.perf_counter()
        while not dlg.btn_mt_memory_clear.isEnabled() and time.perf_counter() - t0 < 10:
            pump(30)
        pump(100)
    finally:
        QMessageBox.question = _q

    def cnt():
        mm = mt_memory.default()
        n = mm.count()
        mm.close()
        return n
    chk(asked and in_thread(cnt) == 0, "G [번역 기억 지우기] — 확인을 묻고 배경에서 비운다", str((asked, in_thread(cnt))))
    try:
        dlg.close()
    except Exception:
        pass
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
