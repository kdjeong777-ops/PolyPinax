# -*- coding: utf-8 -*-
"""261201-6: 메인 스레드는 디스크에 새 파일을 만들거나 DB 에 쓰지 않는다 — 남은 세 곳 (응답성 SOT §4.8·§6 '메인에서 새 파일 만들기').

백신 실시간 검사는 새로 만든 파일을 붙들고, 그동안 부른 스레드가 선다(메인 `os.replace` 21.4초·보류 DB 1.37초 이력).
정지 시간은 기계·백신마다 흔들려 판정에 못 쓴다 → **메인 스레드의 파일 만들기·DB 연결 수**로 본다(audit hook, 검사 작성 SOT §14.7.2).

F. 첫 설치 첫 실행 — 빈 설정 폴더에서 실제 `MainWindow` 를 띄우고 폴더·PDF 를 열 때 메인 스레드가 설정 폴더 안에
   새 파일·폴더를 만들거나(쓰기 열기·`os.replace`·`mkdir`) **없던** SQLite 파일에 연결하는 일이 0번.
   수정 전 코드: 창 등록 `instances\\*.json`(+폴더)·`index.db`(+`.checked`, `_startup_index_check`)·`signing` 폴더(서명 자리 기록 읽기) — 실패.
   (study.db 는 배경 준비가 먼저 만든다 — 메인의 첫 `StudyStore()` 가 준비를 기다린다)
U. 그 규칙 자체 — UI 대기 연결 `PdfIndex(없는 경로, busy_ms=BUSY_MS_UI)` 는 파일을 만들지 않고 '못 읽음'(예외)·배경 연결은 만든다 ·
   손상 표식이 있으면 UI 연결은 지우지 않는다 · 배경 준비(`startup_pending`)가 본 study.db 를 만든다 · 창 등록이 배경에서 생기고 닫으면 지워진다.
P. 사진 OCR 확정(`_photo_ocr_committed`) — 메인 스레드의 `photo_index.db` 연결 0번(수정 전 1번 — 실패), 확정 글이 사진 검색에 들어간다.
"""
import os, sys, time, tempfile, shutil, threading, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"          # 검사 작성 SOT §14.7
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
faulthandler.dump_traceback_later(240, exit=True)

import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_maindisk_%d" % os.getpid())   # 늘 새 설정 폴더 = 첫 설치 첫 실행
import modal_guard
guard = modal_guard.install(label=lambda: "검사")
from pathlib import Path
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def spin(ms=800, until=None):
    t = time.perf_counter()
    while (time.perf_counter() - t) * 1000 < ms:
        app.processEvents(); QTest.qWait(10)
        if until is not None and until():
            break


from viewer import settings_store
CFG = os.path.normcase(str(settings_store.settings_dir()))
MAIN = threading.main_thread()
ON = [False]
events = []                                         # (종류, 경로) — 메인 스레드, 설정 폴더 안


def _in_cfg(p) -> bool:
    try:
        return os.path.normcase(os.path.abspath(os.fsdecode(p))).startswith(CFG)
    except Exception:
        return False


def _hook(ev, args):
    if not ON[0] or threading.current_thread() is not MAIN:
        return
    try:
        if ev == "open":
            p, mode, flags = args
            if not isinstance(p, (str, bytes, os.PathLike)) or not _in_cfg(p):
                return
            if (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                    (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
                events.append(("쓰기 열기", os.fsdecode(p)))
        elif ev in ("os.rename", "os.replace") and _in_cfg(args[1]):
            events.append((ev, os.fsdecode(args[1])))
        elif ev == "os.mkdir" and _in_cfg(args[0]) and not os.path.isdir(os.fsdecode(args[0])):
            events.append(("mkdir", os.fsdecode(args[0])))
        elif ev == "sqlite3.connect":
            db = os.fsdecode(args[0]) if isinstance(args[0], (str, bytes, os.PathLike)) else ""
            if db and _in_cfg(db):
                events.append(("sqlite 연결" + ("" if os.path.exists(db) else "(새 파일)"), db))
    except Exception:
        pass


sys.addaudithook(_hook)


def short(evs):
    return sorted({"%s %s" % (k, os.path.relpath(p, CFG)) for k, p in evs})


root = tempfile.mkdtemp(prefix="polypdf_maindisk_")
try:
    for i in range(4):
        d = fitz.open(); d.new_page(); d.new_page()
        d[0].insert_text((72, 72), "hello %d" % i)
        d.set_toc([[1, "장 %d" % i, 1]])
        d.save(os.path.join(root, "f%d.pdf" % i)); d.close()

    # ── F 첫 설치 첫 실행 ───────────────────────────────────────────────
    chk(not os.path.exists(os.path.join(CFG, "index.db")), "F 전제 — 빈 설정 폴더(색인 없음)")
    from viewer.study import study_store as _ss, glossary_import as _gi
    _ss.enable_pending(True)
    _ss.start_pending_prep()                         # main.py 와 같은 차례
    _gi.start_dict_prep()
    ON[0] = True
    from viewer.app import MainWindow
    w = MainWindow(); w.resize(1100, 760); w.show()
    spin(2500)                                       # `_startup_index_check`(1.2초 뒤)까지
    w.open_folder(Path(root))
    spin(5000, until=lambda: os.path.exists(os.path.join(CFG, "index.db")) and not getattr(w, "_index_workers", None))
    spin(800)
    from viewer.history import HistoryItem
    w._load_main(HistoryItem(os.path.join(root, "f1.pdf"), 1, "", "bookmark"))
    spin(4000, until=lambda: os.path.basename(w.main_view.current_file() or "") == "f1.pdf")
    spin(1500)
    ON[0] = False
    made = [e for e in events if not e[0].startswith("sqlite 연결") or e[0].endswith("(새 파일)")]
    chk(not made, "F 첫 실행 — 메인 스레드가 설정 폴더에 새 파일·폴더·DB 를 만들지 않는다", short(made))
    chk(os.path.exists(os.path.join(CFG, "study.db")), "F study.db 는 배경 준비가 만든다")
    regs = list(Path(CFG, "instances").glob("polypdf-*.json"))
    chk(len(regs) >= 1, "F 창 등록은 배경 쓰기로 생긴다", str(regs))
    # 색인은 배경 색인(자식 프로세스·워커)이 만든다 — 여기서는 그것을 대신해 배경 스레드로 만든 뒤,
    #   UI 대기 연결(목록 조사 캐시)이 '못 읽음' 을 붙들지 않고 다시 열려 읽는지 본다
    from viewer.indexer import PdfIndex as _PI
    if not os.path.exists(str(w._db_path)):
        _t = threading.Thread(target=lambda: _PI(w._db_path).close()); _t.start(); _t.join()
    chk(w._probe_info_cached(os.path.join(root, "f0.pdf"), 0, 0.0) is None and getattr(w, "_probe_idx", None) is not None,
        "F 색인이 생긴 뒤 UI 연결은 다시 열려 읽는다", str(getattr(w, "_probe_idx", None)))

    # ── P 사진 OCR 확정 ─────────────────────────────────────────────────
    from viewer import photo_index
    from PIL import Image
    ph = os.path.join(root, "receipt.jpg")
    Image.new("RGB", (40, 30), "white").save(ph)
    con = photo_index.connect()
    with con:
        photo_index.upsert(con, os.path.normcase(os.path.abspath(ph)), ph, os.path.normcase(root), "receipt.jpg",
                           ".jpg", os.path.getsize(ph), os.stat(ph).st_mtime_ns, {}, [])
    con.close()
    pdb = os.path.normcase(str(photo_index.db_path()))
    events.clear()
    ON[0] = True
    w._photo_ocr_committed([(ph, "가나다라 zebracode", None, [])])
    ON[0] = False
    main_con = [e for e in events if e[0].startswith("sqlite 연결") and os.path.normcase(e[1]) == pdb]
    chk(not main_con, "P 사진 OCR 확정 — 메인 스레드의 photo_index.db 연결 0번", "%d번" % len(main_con))
    spin(2000, until=lambda: bool(photo_index.search("zebracode")))
    got = photo_index.search("zebracode")
    chk(len(got) == 1 and os.path.normcase(got[0]["path"]) == os.path.normcase(ph), "P 확정 글이 사진 검색에 들어간다", str(got))
    w.close(); spin(300)

    # ── U 규칙 자체 ─────────────────────────────────────────────────────
    from viewer.indexer import PdfIndex
    import sqlite3
    nd = os.path.join(root, "u", "index.db")
    try:
        PdfIndex(nd, busy_ms=PdfIndex.BUSY_MS_UI)
        ui_ok = False
    except sqlite3.OperationalError:
        ui_ok = True
    chk(ui_ok and not os.path.exists(nd) and not os.path.isdir(os.path.dirname(nd)),
        "U UI 대기 연결은 없는 색인을 만들지 않고(폴더도) '못 읽음'")
    bg = PdfIndex(nd)
    chk(os.path.exists(nd), "U 배경 연결은 색인을 만든다")
    bg.close()
    Path(nd + ".corrupt").write_text("x", encoding="utf-8")
    try:
        PdfIndex(nd, busy_ms=PdfIndex.BUSY_MS_UI)
        ui_ok = False
    except sqlite3.OperationalError:
        ui_ok = True
    chk(ui_ok and os.path.exists(nd), "U 손상 표식이 있으면 UI 연결은 지우지 않고 '못 읽음'(지우기는 배경)")
    os.remove(nd + ".corrupt")
    sd = Path(root, "u2", "study.db")
    _orig_def = _ss.default_db_path
    _ss.default_db_path = lambda: sd
    try:
        sd.parent.mkdir(parents=True, exist_ok=True)
        _ss.startup_pending()                         # 앱 진입점의 배경 준비(보류 → 본 study.db → 옛 보류 지우기)
        chk(sd.exists(), "U 배경 준비가 본 study.db 도 만든다")
        st = _ss.StudyStore(sd)
        chk(st.conn.execute("SELECT count(*) FROM sqlite_master WHERE name='ocr_page'").fetchone()[0] == 1,
            "U 배경이 만든 study.db 에 표가 있다")
        st.close()
    finally:
        _ss.default_db_path = _orig_def
    from viewer import bg_write
    from viewer.instance_link import InstanceLink
    il = InstanceLink(lambda *a: {})
    bg_write.flush()
    chk(il._reg is not None and il._reg.exists(), "U 창 등록 파일이 배경에서 생긴다", str(il._reg))
    reg = il._reg
    il.close()
    chk(reg is not None and not reg.exists(), "U 닫으면 창 등록을 지운다")
    il2 = InstanceLink(lambda *a: {})                # 쓰기 전에 곧바로 닫아도 등록이 남지 않는다
    reg2 = il2._reg
    il2.close()
    time.sleep(bg_write.DELAY_S + 0.3)
    chk(reg2 is not None and not reg2.exists(), "U 쓰기 전에 닫아도 등록이 뒤늦게 생기지 않는다")
finally:
    ON[0] = False
    spin(200)
    shutil.rmtree(root, ignore_errors=True)
    shutil.rmtree(CFG, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)                 # 창 검사 — Qt 소멸 때의 크래시가 판정을 덮지 않게(검사 작성 SOT §14.7)
