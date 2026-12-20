# -*- coding: utf-8 -*-
"""261211-231: 앱 안에서 폴더 이름을 바꾸면 저장·시작 폴더 설정도 새 이름을 따라간다(책갈피창·저장 SOT §4.7.14).
실제 MainWindow(오프스크린)의 책갈피창 '폴더 이름 변경' 으로.

  T 표 — 이름이 _dir·_path·_folder 로 끝나는 설정은 모두 표에 있다, 표의 키는 저장 허용 목록을 지나도 남는다
  A 폴더 자체·상위 폴더 — 모든 키, 디스크에도. 대소문자·슬래시가 다른 값, 시작할 때 열 PDF
  B 경계 — 이름이 비슷한 폴더(A 와 A2)·관계없는 폴더·빈 값·글자 값, 이름 변경 실패, 되돌리기
  C 환경설정 창이 열려 있을 때 — [확인] 이 옛 값으로 덮지 않는다, 고치던 다른 칸은 남는다, 바꾼 것이 없으면 [적용] 이 꺼진 채
  D 창이 둘 — 이름을 바꾼 창이 알리고, 받은 창은 기억만 고친다(저장은 하지 않는다)
  E 원본 백업 폴더가 바꾼 폴더 안에 있을 때 — 그 안의 같은 자리도 새 이름으로
수정 전 코드로 A·C·D·E 실패."""
import os, re, sys, time, json, shutil, tempfile, threading
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_saved_follow_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "저장 폴더 따라가기 261220", echo=False, watch_ms=60000)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_saved_follow_"))
mw = None
try:
    import pymupdf
    from viewer import settings_store as SS, photo_backup, bg_write
    from viewer.app import MainWindow

    def pdf(p):
        p.parent.mkdir(parents=True, exist_ok=True)
        d = pymupdf.open(); d.new_page(); d.save(str(p)); d.close()
    top = tmp / "자료"
    a = top / "업무"
    for d in ("녹화", "캡처", "내보내기", "백업", "명함"):
        (a / d).mkdir(parents=True)
    pdf(a / "첫 쪽.pdf"); pdf(a / "하위" / "나.pdf"); pdf(top / "업무2" / "다.pdf"); pdf(top / "남의 것" / "라.pdf")

    SS.save({"preferences": {"startup_mode": "none"}})
    mw = MainWindow(); mw.resize(900, 600)
    app.processEvents()
    bt = mw.bookmark_tree
    warned = []
    QMessageBox.warning = staticmethod(lambda *x, **k: warned.append(str(x[-1])))
    mw.open_folder(top)
    t = time.monotonic()
    while time.monotonic() - t < 15 and len(bt.all_file_paths()) < 4:
        app.processEvents(); time.sleep(0.01)

    def rename(folder, name):
        QInputDialog.getText = staticmethod(lambda *x, **k: (name, True))
        bt._rename_folder(Path(folder))
        app.processEvents()
        return Path(folder).with_name(name)

    # 값을 넣고 읽는 자리 — 종류마다 실제 설정 모양 그대로
    TOP = ("recording_dir", "shot_save_dir", "patent_save_dir", "glossary_dir", "presentation_title_dir", "startup_path", "ffmpeg_path")
    SUB = {"convert_folder": ("dest_dir",), "notes": ("export_dir",), "vprinter": ("default_dir",),
           "picture": ("bizcard_folder", "warp_backup_dir", "warp_dir", "unzip_dir", "share_dir")}

    def put(base, full=True):
        p = mw._prefs
        for k in TOP:
            p[k] = str(base / ("도구/ffmpeg.exe" if k == "ffmpeg_path" else "녹화")).replace("/", "\\")
        for g, ks in SUB.items():
            d = dict(p.get(g) or {})
            for k in ks:
                d[k] = str(base / k)
            p[g] = d
        p["merge_presets"] = [{"name": "가", "cover_template": str(base / "표지.docx"), "toc_template": "", "divider_template": str(base / "간지.docx")}]
        p["transfer_dirs"] = [str(base)]
        mw._photo_mode_last["photo"] = {"last_open": {"kind": "folder", "path": str(base)}, "last_main": {"file_path": str(base / "사진.jpg"), "page_index": 0}}
        mw._tag_export_last = str(base / "태그")

    def vals(p):
        out = {k: p.get(k) for k in TOP}
        for g, ks in SUB.items():
            out.update({g + "." + k: (p.get(g) or {}).get(k) for k in ks})
        m = (p.get("merge_presets") or [{}])[0]
        out.update(cover=m.get("cover_template"), divider=m.get("divider_template"), transfer=(p.get("transfer_dirs") or [None])[0])
        return out

    def wrong(p, base):
        return {k: v for k, v in vals(p).items() if not str(v or "").startswith(str(base) + os.sep) and str(v) != str(base)}

    def disk():
        bg_write.flush(timeout=5.0)
        return json.loads(SS.settings_path().read_text(encoding="utf-8"))

    # ── T ── 표
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer", "app.py"), encoding="utf-8").read()
    body = src[src.index("    def _apply_prefs(self"):]
    body = body[:body.index("\n    def ", 10)]
    named = {k for k in re.findall(r'^\s+"([a-z_]+(?:_dir|_path|_folder))":', body, re.M)} - {"text_translate_dir", "convert_folder", "ocr_folder"}   # 방향·묶음
    table = set(getattr(SS, "PATH_PREF_KEYS", ()))
    chk(named and named <= table, "T 경로 설정이 모두 표에 있다", str(named - table))
    put(a)
    mw._apply_prefs(dict(mw._prefs), only_changed=True)
    chk(not wrong(mw._prefs, a), "T 표의 키가 저장 허용 목록을 지나도 남는다", str(wrong(mw._prefs, a)))

    # ── A ── 폴더 자체
    put(a)
    b = rename(a, "업무 보관")
    chk(b.is_dir() and not warned and not wrong(mw._prefs, b), "A 폴더 이름을 바꾸면 설정이 모두 새 이름", str((warned, wrong(mw._prefs, b))))
    d = disk()
    chk(not wrong(d["preferences"], b), "A 디스크의 설정도", str(wrong(d["preferences"], b)))
    pl = mw._photo_mode_last["photo"]
    chk(pl["last_open"]["path"] == str(b) and pl["last_main"]["file_path"] == str(b / "사진.jpg"), "A 다른 모드의 마지막 자리도", str(pl))
    chk(mw._tag_export_last == str(b / "태그"), "A 해시태그 사본의 지난 폴더도", str(mw._tag_export_last))
    chk(photo_backup.custom_dir() == str(b / "warp_backup_dir"), "A 원본 백업이 쓰는 자리도 바로", photo_backup.custom_dir())
    #   상위 폴더 — 보는 폴더를 한 단계 위로
    mw.open_folder(tmp); app.processEvents()
    top2 = rename(top, "자료 2026")
    b = top2 / b.name
    chk(top2.is_dir() and not wrong(mw._prefs, b), "A 상위 폴더 이름도", str((warned, wrong(mw._prefs, b))))
    #   대소문자·슬래시가 다른 값, 시작할 때 열 PDF
    (top2 / "Work").mkdir()
    mw._prefs["recording_dir"] = str(top2 / "WORK" / "Rec").replace("\\", "/")
    mw._prefs["startup_path"] = str(b / "첫 쪽.pdf")
    c = rename(top2 / "Work", "Work Old")
    chk(mw._prefs["recording_dir"] == str(c / "Rec"), "A 대소문자·슬래시가 달라도", mw._prefs["recording_dir"])
    b = rename(b, "보관")
    chk(mw._prefs["startup_path"] == str(b / "첫 쪽.pdf") and Path(mw._prefs["startup_path"]).is_file(), "A 시작할 때 열 PDF 도", mw._prefs["startup_path"])

    # ── B ── 경계
    put(b)
    near = top2 / "업무2"
    mw._prefs["recording_dir"] = str(near / "녹화"); mw._prefs["patent_save_dir"] = ""; mw._prefs["shot_save_dir"] = str(tmp / "다른 곳")
    (top2 / "업무").mkdir()
    was = vals(mw._prefs)
    e = rename(top2 / "업무", "업무 옛것")
    chk(e.is_dir() and vals(mw._prefs) == was, "B 이름이 비슷한 폴더·관계없는 폴더는 그대로", str([k for k in was if vals(mw._prefs)[k] != was[k]]))
    del warned[:]
    rename(b, "남의 것")                               # 이미 있는 이름 — 합치지 않는다
    chk(warned and vals(mw._prefs) == was, "B 같은 이름이 있으면 알리고 설정은 그대로", str(warned))
    keep = bt._file_op
    calls = []
    bt._file_op = lambda fn, label="": OSError("잡힘") if (calls.append(1) or len(calls) > 1) else fn()   # 모으기는 되고 이름 바꾸기가 실패
    del warned[:]
    rename(b, "안 되는 이름")
    bt._file_op = keep
    chk(warned and b.is_dir() and vals(mw._prefs) == was, "B 이름 변경이 실패하면 그대로", str((warned, b.is_dir())))
    put(b)
    n = rename(b, "잠깐"); ok1 = not wrong(mw._prefs, n)
    b = rename(n, b.name)
    chk(ok1 and b.is_dir() and not wrong(mw._prefs, b), "B 이름을 되돌리면 설정도 되돌아온다", str(wrong(mw._prefs, b)))

    # ── C ── 환경설정 창이 열려 있을 때
    from viewer.widgets.settings_dialog import SettingsDialog
    put(b)
    dlg = SettingsDialog(mw._prefs, mw, host=mw); mw._settings_dialog = dlg
    dlg.show(); app.processEvents()
    clean = not dlg.is_dirty()
    b = rename(b, "보관 2")
    chk(clean and not dlg.is_dirty() and not dlg.btn_apply.isEnabled(), "C 바꾼 것이 없던 창은 [적용] 이 꺼진 채")
    dlg.ed_annot_author.setText("가명")
    b = rename(b, "보관 3")
    chk(dlg.rec.ed_rec_dir.text() == str(b / "녹화"), "C 창의 칸도 새 이름", dlg.rec.ed_rec_dir.text())
    dlg.accept(); app.processEvents()
    chk(not wrong(mw._prefs, b), "C [확인] 이 옛 이름으로 되돌리지 않는다", str(wrong(mw._prefs, b)))
    chk(mw._prefs.get("annot_author") == "가명", "C 고치던 다른 칸은 저장된다", str(mw._prefs.get("annot_author")))
    chk(not wrong(disk()["preferences"], b), "C 디스크에도", str(wrong(disk()["preferences"], b)))
    dlg.dispose(); app.processEvents()
    b = rename(b, "보관 4")                            # 닫힌 창이 남아 있어도
    chk(not wrong(mw._prefs, b), "C 닫은 창이 있어도 따라간다", str(wrong(mw._prefs, b)))

    # ── D ── 창이 둘
    sent = []

    class Link:
        def broadcast(self, msg, timeout=0):
            sent.append((dict(msg), timeout, threading.current_thread() is threading.main_thread())); return 1

        def holders(self, p):
            return []

        def close(self):
            pass
    real, mw._instance_link = mw._instance_link, Link()
    old = b
    b = rename(b, "보관 5")
    t = time.monotonic()
    while not sent and time.monotonic() - t < 5:
        app.processEvents(); time.sleep(0.01)
    moved = [m for m, _t, _m in sent if m.get("op") == "folder_moved"]
    chk(len(moved) == 1 and moved[0]["path"] == str(old) and moved[0]["page"] == str(b), "D 이름을 바꾼 창이 다른 창에 한 번 알린다", str(sent))
    chk(sent and not any(on_main for _m, _t, on_main in sent), "D 알림은 메인 스레드에서 기다리지 않는다", str(sent))
    put(old)                                           # 이제 이 창이 '다른 창' — 옛 경로를 들고 있다
    del sent[:]
    saves = []
    keep_save = mw._save_settings_now
    mw._save_settings_now = lambda: saves.append(1)
    r = mw._on_instance_request("folder_moved", str(old), str(b))
    mw._save_settings_now = keep_save
    chk(r.get("ok") and not wrong(mw._prefs, b), "D 알림을 받은 창의 기억도 새 이름", str((r, wrong(mw._prefs, b))))
    chk(not saves and not sent, "D 받은 창은 저장하지도 다시 알리지도 않는다", str((saves, sent)))
    mw._instance_link = real
    #   진짜 통로 — 이 창의 서버에 다른 스레드(다른 창 몫)가 보낸다
    put(old)
    from viewer.instance_link import _request
    got = []
    th = threading.Thread(target=lambda: got.append(_request(real.name, {"op": "folder_moved", "path": str(old), "page": str(b)}, 3000)), daemon=True)
    th.start()
    t = time.monotonic()
    while th.is_alive() and time.monotonic() - t < 8:
        app.processEvents(); time.sleep(0.01)
    chk(got and (got[0] or {}).get("ok") and not wrong(mw._prefs, b), "D 실제 통로로도", str((got, wrong(mw._prefs, b))))

    # ── E ── 원본 백업 폴더가 바꾼 폴더 안에
    mw._prefs["picture"]["warp_backup_dir"] = str(b / "백업")
    mw._photo_sync_backup_dir()
    inner = photo_backup.backup_dir_for(b / "하위" / "나.pdf")
    inner.mkdir(parents=True); (inner / "나.pdf").write_bytes(b"x")
    b = rename(b, "보관 6")
    now = photo_backup.backup_dir_for(b / "하위" / "나.pdf")
    chk(str(now).startswith(str(b)) and (now / "나.pdf").is_file(), "E 백업 폴더 안의 같은 자리도 새 이름", str(now))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    try:
        if mw is not None:
            mw.close()
            app.processEvents()
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
print("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
