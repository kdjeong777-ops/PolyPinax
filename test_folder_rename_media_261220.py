# -*- coding: utf-8 -*-
"""261211-205: 사진·동영상이 든 폴더의 이름을 바꿔도 그 파일들의 기록이 따라간다(책갈피창·저장 SOT §4.7.14). 실제 MainWindow(오프스크린).

  A 사진 모드 — 태그·꾸밈·보기 회전·크롭·고친 글·이어 보기·사진 정보(확정 OCR·종류)·즐겨찾기·최근·본문·따로 정한 백업 폴더, 하위 폴더 안·상위 폴더 이름
  B PDF 모드·섞인 폴더 — 사진은 PDF 색인에 넣지 않고 PDF 는 종전대로, 이름이 비슷한 옆 폴더는 그대로
  C 실패하면 아무것도 바꾸지 않고 놓은 본문을 다시 연다
  D 파일 하나 이름 변경 — 사진 정보(확정 OCR)·즐겨찾기도 같은 길로
  E 큰 폴더(사진 `N_BIG` 장) — 메인 최장 정지 1초 미만(응답성 SOT §5), 태그 저장은 한 번
수정 전 코드로 A·B·D 실패."""
import os, sys, time, shutil, sqlite3, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_folder_media_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "폴더 이름·사진 261220", echo=False, watch_ms=60000)
N_BIG = int(os.environ.get("N_BIG", "12000"))
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.005)
    return cond is None


tmp = Path(tempfile.mkdtemp(prefix="polypdf_folder_media_"))
mw = None
try:
    import pymupdf
    from PIL import Image
    from viewer import settings_store, photo_index, video_resume, photo_backup, tag_store, text_fix_store
    from viewer.page_meta import PageMetaStore
    settings_store.save({"preferences": {"picture": {"mode": "photo", "view_kind": "mixed"}, "startup_mode": "none"}})
    lib = tmp / "자료"
    trip, near = lib / "묶음" / "여행", lib / "묶음" / "여행 2"
    (trip / "하위").mkdir(parents=True); near.mkdir()

    def img(p):
        Image.new("RGB", (64, 48), (9, 90, 9)).save(p)
    names = ["가.jpg", "하위/나.png", "영상.mp4", "하위/영상.mp4"]
    for n in names:
        img(trip / n) if n[-3:] != "mp4" else (trip / n).write_bytes(b"\0" * 64)
    img(near / "가.jpg"); img(lib / "바깥.jpg")
    d = pymupdf.open(); d.new_page().insert_text((50, 80), "folderrenameword"); d.save(str(trip / "문서.pdf")); d.close()

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 700); mw.show(); pump(timeout=0.5)
    mw.open_folder(lib); pump(lambda: len(mw.bookmark_tree.all_file_paths() or []) >= 5, 8); pump(timeout=1.0)
    bt = mw.bookmark_tree
    tags = bt._tags
    warned = []
    QMessageBox.warning = staticmethod(lambda *a, **k: warned.append(a[-1]))
    QMessageBox.information = staticmethod(lambda *a, **k: None)

    def rename(folder, name):
        QInputDialog.getText = staticmethod(lambda *a, **k: (name, True))
        bt._rename_folder(Path(folder))
        pump(timeout=0.6)
        return Path(folder).with_name(name)

    def idx(p):
        con = photo_index.connect()
        try:
            return con.execute("SELECT ocr, kind, path FROM photos WHERE key=?", (os.path.normcase(str(p)),)).fetchone()
        finally:
            con.close()

    def mark(f, names):
        st, fx = mw._ensure_page_meta_store(), text_fix_store.store()
        for i, n in enumerate(names):
            p = str(f / n)
            tags.set(p, ["태그%d" % i])
            st.set_photo_rotation(p, 90); st.set_photo_crop(p, (0.1, 0.1, 0.9, 0.9))
            st.set_drawings(p, 0, [{"points": [[0.1, 0.1], [0.2, 0.2]], "width": 2}])
            fx.set_fix(p, 0, 0, "고친 %d" % i, "옛 글")
            video_resume.note(p, 60000 + i, 600000, True)
            con = photo_index.connect()
            with con:
                photo_index.upsert(con, os.path.normcase(p), p, os.path.normcase(str(Path(p).parent)), Path(p).name, Path(p).suffix, os.stat(p).st_size, os.stat(p).st_mtime_ns, {}, [], ocr="확정글%d" % i)
                con.execute("UPDATE photos SET kind='1:서류' WHERE key=?", (os.path.normcase(p),))
            con.close()
        st.save()

    def lost(f, names):
        """끊긴 것 이름들."""
        st, fx, out = mw._ensure_page_meta_store(), text_fix_store.store(), []
        for i, n in enumerate(names):
            p = str(f / n)
            got = {"태그": tags.get(p) == ["태그%d" % i], "회전": st.photo_rotation(p) == 90, "보기 크롭": bool(st.photo_crop(p)),
                   "꾸밈": bool(st.get_drawings(p, 0)), "고친 글": fx.has_fixes(p), "이어 보기": video_resume.get(p, 600000) == 60000 + i}
            r = idx(p)
            got["사진 정보"] = bool(r) and (r[0], r[1]) == ("확정글%d" % i, "1:서류") and r[2] == p
            out += ["%s:%s" % (n, k) for k, ok in got.items() if not ok]
        return out
    # ── A ──
    chk(mw._photo_mode, "A 사진 모드")
    mark(trip, names); mark(near, ["가.jpg"])
    chk(lost(trip, names) == [], "A 바꾸기 전 기록이 있다", str(lost(trip, names)))
    mw._favorites = [{"name": "사진", "kind": "file", "file": str(trip / "하위" / "나.png"), "folder": str(trip / "하위"), "rel": ""},
                     {"name": "폴더", "kind": "folder", "folder": str(trip), "rel": ""},
                     {"name": "옆", "kind": "folder", "folder": str(near), "rel": ""}]
    mw._recent_folders = [str(trip / "하위"), str(near)]; mw._recent_files = [str(trip / "가.jpg")]
    mw._photo_pdf_lists["_favorites"] = [{"name": "문서", "kind": "file", "file": str(trip / "문서.pdf"), "folder": str(trip), "rel": ""}]
    bk = tmp / "백업"; photo_backup.set_custom_dir(str(bk))
    b = photo_backup.backup_dir_for(trip / "가.jpg"); b.mkdir(parents=True); (b / "가.jpg").write_bytes(b"orig")
    photo_backup.record(b / "가.jpg", "가.jpg", "가.jpg")
    mw._on_bookmark_activated(str(trip / "가.jpg"), 0); pump(lambda: str(mw.main_view.current_file() or "").endswith("가.jpg"), 5)
    started = []
    _siw = mw._start_index_worker
    mw._start_index_worker = lambda w, *a, **k: (started.append(getattr(w, "_single_file", None) or getattr(w, "single_file", None)), _siw(w, *a, **k))[1]
    t2 = rename(trip, "여행 새 이름")
    chk(t2.is_dir() and lost(t2, names) == [], "A 폴더 이름을 바꿔도 사진·동영상 기록이 따라간다", str(lost(t2, names)))
    chk(lost(near, ["가.jpg"]) == [], "A 이름이 비슷한 옆 폴더는 그대로", str(lost(near, ["가.jpg"])))
    f = mw._favorites
    chk([f[0]["file"], f[0]["folder"], f[1]["folder"], f[2]["folder"]] == [str(x) for x in (t2 / "하위" / "나.png", t2 / "하위", t2, near)], "A 즐겨찾기", str(f))
    chk(mw._photo_pdf_lists["_favorites"][0]["file"] == str(t2 / "문서.pdf"), "A 다른 모드 즐겨찾기도")
    chk(mw._recent_folders[:2] == [str(t2 / "하위"), str(near)] and str(t2 / "가.jpg") in mw._recent_files and str(trip / "가.jpg") not in mw._recent_files,
        "A 최근 폴더·파일", str((mw._recent_folders, mw._recent_files)))
    cur = str(mw.main_view.current_file() or "")
    chk(cur == str(t2 / "가.jpg"), "A 보던 사진은 새 자리에서 이어 본다", cur)
    chk(photo_backup.find_backup(str(t2 / "가.jpg")) is not None, "A 따로 정한 백업 폴더의 원본도 찾는다")
    photo_backup.set_custom_dir("")
    up = rename(lib / "묶음", "묶음 새 이름")
    t3 = up / t2.name
    chk(lost(t3, names) == [] and lost(up / near.name, ["가.jpg"]) == [], "A 상위 폴더 이름도", str(lost(t3, names)))
    chk(pump(lambda: PageMetaStore(lib).photo_rotation(str(t3 / "가.jpg")) == 90, 4), "A 옆 파일(사이드카)이 디스크에도 새 이름")
    chk(not [s for s in started if s and not str(s).lower().endswith(".pdf")], "A 사진을 PDF 색인에 걸지 않는다", str(started))
    # ── B ──
    mw._set_photo_mode(False); pump(timeout=0.5)
    mw.open_folder(lib); pump(lambda: any(str(p).endswith("문서.pdf") for p in mw.bookmark_tree.all_file_paths() or []), 8)
    pump(lambda: not mw._index_workers, 30)

    def pdf_rows():
        con = sqlite3.connect(str(mw._db_path))
        try:
            return [r[0] for r in con.execute("SELECT path FROM files")]
        finally:
            con.close()
    tags.set(str(t3 / "문서.pdf"), ["문서태그"]); del started[:]
    calls, _r = [], type(mw)._index_single_file
    mw._index_single_file = lambda p: (calls.append(str(p)), _r(mw, p))[1]
    t4 = rename(t3, "섞인 폴더")
    chk(lost(t4, names) == [], "B PDF 모드에서 바꿔도 사진·동영상 기록이 따라간다", str(lost(t4, names)))
    chk("문서태그" in tags.get(str(t4 / "문서.pdf")) and pdf_rows() == [str(t4 / "문서.pdf")], "B PDF 는 종전대로(태그·색인 경로)", str(pdf_rows()))
    chk(not [c for c in calls if not c.lower().endswith(".pdf")] and not getattr(mw, "_index_after", None), "B 사진은 PDF 색인 길에 들어가지 않는다", str(calls))
    only = lib / "사진만"; only.mkdir(); img(only / "다.jpg"); mark(only, ["다.jpg"])
    o2 = rename(only, "사진만 2")
    chk(lost(o2, ["다.jpg"]) == [], "B 사진만 든 폴더도", str(lost(o2, ["다.jpg"])))
    # ── C ──
    _bg, reopened = bt._rename_bg, []
    bt.fileOpCompleted.connect(lambda a, c: reopened.append((a, c)))
    sent = []
    bt.filesRelocated.connect(lambda p: sent.append(p))
    from viewer import pathutil
    _rw = pathutil.rename_when_free

    def _bad(*a, **k):
        raise OSError("가짜 실패")
    from test_fixtures import wait_main_open
    mw._on_bookmark_activated(str(t4 / "문서.pdf"), 0); wait_main_open(mw); pump(lambda: str(mw.main_view.current_file() or "").endswith("문서.pdf"), 5)
    pathutil.rename_when_free = _bad
    rename(t4, "안 됨")
    pathutil.rename_when_free = _rw
    chk(t4.is_dir() and warned and reopened and not sent and lost(t4, names) == [], "C 실패하면 기록도 그대로", str((warned, sent, lost(t4, names))))
    pump(lambda: str(mw.main_view.current_file() or "").endswith("문서.pdf"), 5)
    chk(str(mw.main_view.current_file() or "") == str(t4 / "문서.pdf"), "C 놓은 본문을 다시 연다", str(mw.main_view.current_file()))
    # ── D ──
    mw._set_photo_mode(True); pump(timeout=0.5); mw.open_folder(lib); pump(timeout=1.0)
    a, c = t4 / "가.jpg", t4 / "가 새 이름.jpg"
    mark(t4, names)
    mw._favorites = [{"name": "사진", "kind": "file", "file": str(a), "folder": str(t4), "rel": ""}]
    bt.releaseFileRequested.emit(str(a))
    chk(bt._rename_bg(a, c, "이름") is None, "D 이름 변경")
    bt._after_rename(bt._file_node_for_path(str(a)), a, c); pump(timeout=0.5)
    r = idx(c)
    chk(bool(r) and r[0] == "확정글0" and idx(a) is None, "D 파일 하나 이름 변경도 확정한 OCR 글이 남는다", str(r))
    chk(mw._favorites[0]["file"] == str(c), "D 즐겨찾기", str(mw._favorites))
    # ── E ──
    if N_BIG:
        big = lib / "많음"; big.mkdir(parents=True)
        src = big / "p00000.jpg"; img(src)
        t0 = time.monotonic()
        for i in range(1, N_BIG):
            if i % 1000 == 0:
                (big / ("s%02d" % (i // 1000))).mkdir()
                src = Path(shutil.copy(src, big / ("s%02d.jpg" % (i // 1000))))      # 하드 링크는 파일마다 1024개까지
            os.link(src, big / ("s%02d" % (i // 1000) if i >= 1000 else "") / ("p%05d.jpg" % i))
        with tags.bulk():
            for i in range(0, 1000):
                tags.set(str(big / ("p%05d.jpg" % i)), ["큰%d" % i])
        rot = mw._ensure_page_meta_store()._data.setdefault("photo_rot", {})      # 사이드카 기록도 많게
        for q in big.rglob("*.jpg"):
            rot[q.relative_to(lib).as_posix()] = 90
        con = photo_index.connect()
        with con:
            for p in [q for q in big.rglob("*.jpg")]:
                con.execute("INSERT OR REPLACE INTO photos(key, path, folder, name, ext, ocr) VALUES(?,?,?,?,?,?)",
                            (os.path.normcase(str(p)), str(p), os.path.normcase(str(p.parent)), p.name, ".jpg", "글"))
                con.execute("INSERT INTO photo_fts(key, body) VALUES(?,?)", (os.path.normcase(str(p)), "글"))
        con.close()
        print("  만들기 %.1fs" % (time.monotonic() - t0), flush=True)
        gap, last, stacks = [0.0], [time.monotonic()], []
        import threading, traceback
        run = [True]

        def watch():                                            # 오래 서면 그 자리를 남긴다
            me = threading.main_thread().ident
            while run[0]:
                time.sleep(0.05)
                w = time.monotonic() - last[0]
                if w > 0.5 and (not stacks or stacks[-1][0] != last[0]):
                    stacks.append((last[0], "".join(traceback.format_stack(sys._current_frames()[me])[-4:])))
        bt._sync_after_transfer(lib); pump(timeout=3.0)          # 새 폴더를 목록에
        tm = QTimer(); tm.setInterval(5)

        def beat():
            n_ = time.monotonic(); gap[0] = max(gap[0], n_ - last[0]); last[0] = n_
        tm.timeout.connect(beat); tm.start(); pump(timeout=0.2); gap[0] = 0.0
        saves, _sv = [], tag_store.TagStore._save
        tag_store.TagStore._save = lambda self: (saves.append(0 if self._bulk_depth else 1), _sv(self))[1]
        last[0] = time.monotonic(); threading.Thread(target=watch, daemon=True).start()
        t0 = time.monotonic()
        QInputDialog.getText = staticmethod(lambda *a, **k: ("많음 2", True))
        bt._rename_folder(big)
        whole = time.monotonic() - t0
        pump(timeout=0.3); beat(); run[0] = False
        tag_store.TagStore._save = _sv
        big2 = big.with_name("많음 2")
        print("  사진 %d장 — 최장 정지 %.2fs, 전체 %.1fs, 태그 저장 %d" % (N_BIG, gap[0], whole, sum(saves)), flush=True)
        for _t, s in stacks[:4]:
            print(s)
        chk(gap[0] < 1.0, "E 최장 정지 1초 미만", "%.2f" % gap[0])
        chk(tags.get(str(big2 / "p00999.jpg")) == ["큰999"] and (idx(big2 / "s02" / "p02001.jpg") or ("",))[0] == "글" and mw._ensure_page_meta_store().photo_rotation(str(big2 / "s02" / "p02001.jpg")) == 90, "E 큰 폴더도 따라갔다")
        chk(sum(saves) <= 2, "E 태그 저장은 한 번", str(sum(saves)))
except Exception:
    import traceback
    traceback.print_exc(); fails.append("예외")
finally:
    try:
        if mw is not None:
            mw.close(); pump(timeout=0.2)
    except Exception:
        pass
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if fails else 0)
