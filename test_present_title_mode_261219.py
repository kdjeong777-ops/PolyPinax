# -*- coding: utf-8 -*-
"""261211-202: 타이틀을 띄울 때 세미나 폴더 내용에 맞는 모드로(발표 SOT §6.11). 실제 MainWindow·실제 재생기(오프스크린).

  K 내용 판정 — PDF 하나라도 있으면 pdf(하위 폴더·섞임), 사진·동영상만이면 photo, 없으면 '', 백업 폴더는 세지 않음, 시간 한도
  A 사진 모드에서 본문 동영상 재생 중 → 타이틀 보기 → PDF 모드·이름 순 목록, 타이틀·슬라이드쇼는 그대로, 본문 재생 멈춤, 켤 때 모드 기억 그대로
  B 타이틀을 닫으면 슬라이드쇼로, 그 슬라이드쇼를 닫아도 PDF 모드 본문에 동영상을 열지 않는다
  C 타이틀이 떠 있는 동안 PDF 를 고르면 닫을 때 그 문서의 발표로(전체 화면 하나)
  D 반대 방향 — 사진만 있는 폴더면 사진 모드, 빈 폴더면 그대로, 섞이면 PDF 모드, 같은 폴더라도 모드가 다르면 다시
  E 저장 안 한 편집에서 취소하면 그대로 · 살피는 동안 다른 문서를 열었으면 끌고 가지 않는다
수정 전 코드로 A·B·C·D 실패(사진 모드 그대로, 목록이 비어 있음)."""
import os, sys, time, shutil, subprocess, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication
QStandardPaths.setTestModeEnabled(True)
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_pres_title_mode_%d" % os.getpid())
import test_fixtures as TF
import modal_guard
modal_guard.install(label=lambda: "타이틀 모드 261219", echo=False, watch_ms=60000)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.01)
    return cond is None



tmp = Path(tempfile.mkdtemp(prefix="polypdf_pres_title_mode_"))
mw = None
try:
    import pymupdf
    from PIL import Image
    from viewer import title_styles as TS, video_io
    from viewer.widgets import title_view as TV
    media, sem, pics, mix, empty, root = (tmp / n for n in ("매체", "세미나", "사진들", "섞임", "빈", "T"))
    for d in (media, sem / "둘째", pics, mix / "안", empty, pics / "_원본"):
        d.mkdir(parents=True)

    def pdf(p):
        d = pymupdf.open(); d.new_page(); d.new_page(); d.save(str(p)); d.close()
    for n in ("다.pdf", "가.pdf", "나.pdf"):
        pdf(sem / n)
    pdf(sem / "둘째" / "라.pdf"); pdf(mix / "안" / "문서.pdf"); pdf(pics / "_원본" / "옛.pdf")
    for p in (media / "b.png", pics / "1.png", pics / "2.png", mix / "1.png"):
        Image.new("RGB", (320, 200), (90, 90, 90)).save(p)
    Image.new("RGB", (320, 200), (9, 9, 9)).save(tmp / "휴식.png")
    FF = video_io.find_ffmpeg()
    first = media / "b.png"
    if FF:
        first = media / "a.mp4"
        subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=40", "-c:v", "libx264", "-g", "15",
                        "-pix_fmt", "yuv420p", str(first)], capture_output=True, stdin=subprocess.DEVNULL,
                       creationflags=0x08000000 if os.name == "nt" else 0, timeout=60)
    else:
        print("SKIP - ffmpeg 없음 — 동영상 대신 사진으로")
    st = TS.create(root, "휴식")
    TS.import_files(st.folder, [tmp / "휴식.png"]); st.items = ["휴식.png"]

    def seminar(d):
        st.set_seminar(d); st.save()

    # ── K ──
    if hasattr(TV, "folder_kind"):
        ex = tuple(video_io.pix_exts(True))
        got = [TV.folder_kind(d, ex) for d in (sem, pics, mix, empty, media)]
        chk(got == ["pdf", "photo", "pdf", "", "photo"], "K 폴더 내용", str(got))
        t0 = time.monotonic(); TV.folder_kind(pics, ex, -1.0)
        chk(time.monotonic() - t0 < 0.5, "K 한도를 넘기면 바로 끝")
    else:
        chk(False, "K 내용을 보는 길이 없다")

    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw._prefs["presentation_title_dir"] = str(root); mw._prefs["presentation_title_pick"] = {"style": "휴식", "item": "휴식.png"}
    mw._prefs["open_edit_mode"] = False
    mw._photo_prefs()["view_kind"] = "mixed"; mw._photo_prefs()["video_muted"] = True
    mw._photo_apply_view_kind()
    mw.resize(1300, 800); mw.show(); pump(timeout=0.5)
    bt, tv, act = mw.bookmark_tree, mw._title_main, mw._view_acts["title"]
    names = lambda: [Path(f).name for f in ((mw._photo_tree_list() if mw._photo_mode else bt.all_file_paths()) or [])]
    cov = lambda: (lambda w: None if w is None else w._covers.cover)(tv.window())
    full = lambda: [w for w in app.topLevelWidgets() if w.isVisible() and w.isFullScreen()]
    cur = lambda: str(mw.main_view.current_file() or "")

    def photo(folder, f):
        mw._set_photo_mode(True, load_last=False); mw.open_folder(folder); pump(lambda: len(names()) > 0, 5)
        mw._photo_open_file(str(f)); pump(lambda: cur() == str(f), 5); pump(timeout=0.2)

    def close_all():
        if mw.__dict__.get("_present") is not None:
            mw._present.close()
        if mw.__dict__.get("_title_stage") is not None:
            mw._title_stage.close()
        pump(timeout=0.4)

    # ── A ──
    photo(media, first)
    mw._photo_prefs()["mode"] = "photo"
    seminar(sem)
    act.trigger(); pump(lambda: cov() is not None, 5)
    pump(lambda: not mw._photo_mode and len(names()) == 4, 6); pump(timeout=0.4)
    chk(not mw._photo_mode, "A PDF 모드로 바뀐다")
    chk(bt._root_dir == sem and [n for n in names() if n != "라.pdf"] == ["가.pdf", "나.pdf", "다.pdf"] and "라.pdf" in names(), "A 책갈피창 — 그 폴더의 PDF 를 이름 순으로", str((bt._root_dir, names())))
    pr = mw.__dict__.get("_present")
    chk(cov() is not None and pr is not None and pr._photo and full() == [pr], "A 타이틀·그 밑의 슬라이드쇼는 그대로", str(full()))
    pb = mw.main_view.__dict__.get("_polyvid")
    chk(cur() == "" and (pb is None or pb.player is None), "A 본문은 비고 재생기를 놓는다", cur())
    chk(mw._photo_prefs().get("mode") == "photo", "A 켤 때의 모드 기억은 그대로")

    # ── B ──
    act.trigger(); pump(timeout=0.4)
    chk(cov() is None and mw._present is pr and pr.isVisible() and Path(pr._path) == first, "B 타이틀을 닫으면 슬라이드쇼로")
    pr.close(); pump(timeout=0.5)
    chk(not mw._photo_mode and cur() == "" and full() == [], "B 슬라이드쇼를 닫아도 PDF 모드 본문에 열지 않는다", cur())

    # ── C ──
    photo(media, first)
    act.trigger(); pump(lambda: cov() is not None and not mw._photo_mode, 6); pump(timeout=0.4)
    mw._on_bookmark_activated(str(sem / "나.pdf"), 1); TF.wait_main_open(mw); pump(timeout=0.2)
    act.trigger(); pump(lambda: mw.__dict__.get("_present") is not None and not mw._present._photo, 5); pump(timeout=0.4)
    p2 = mw.__dict__.get("_present")
    chk(p2 is not None and not p2._photo and Path(p2._path) == sem / "나.pdf" and p2._page == 1 and full() == [p2], "C 고른 PDF 의 발표로 — 전체 화면 하나", str(full()))

    # ── D ──
    seminar(pics)
    act.trigger(); pump(lambda: mw._photo_mode and len(names()) == 2, 6); pump(timeout=0.4)
    chk(mw._photo_mode and names() == ["1.png", "2.png"] and cov() is not None and cur() == "", "D 사진만 있는 폴더 — 사진 모드로", str((mw._photo_mode, names())))
    act.trigger(); pump(timeout=0.3)
    chk(mw.__dict__.get("_present") is p2 and Path(p2._path) == sem / "나.pdf", "D 닫으면 PDF 발표로")
    close_all()
    chk(mw._photo_mode and cur() == "", "D PDF 발표를 닫아도 사진 모드 본문에 열지 않는다", cur())
    seminar(empty)
    act.trigger(); pump(lambda: cov() is not None and bt._root_dir == empty, 5); pump(timeout=0.3)
    chk(mw._photo_mode and bt._root_dir == empty and isinstance(tv.window(), TV.TitleStage), "D 빈 폴더 — 모드 그대로(문서 없이 타이틀만의 창)")
    close_all(); seminar(mix)
    act.trigger(); pump(lambda: not mw._photo_mode and names() == ["문서.pdf"], 5)
    chk(not mw._photo_mode and names() == ["문서.pdf"], "D 섞이면 PDF 모드", str(names()))
    close_all()
    mw._set_photo_mode(True, load_last=False); mw.open_folder(mix); pump(lambda: names() == ["1.png"], 5)
    act.trigger(); pump(lambda: not mw._photo_mode and names() == ["문서.pdf"], 5)
    chk(not mw._photo_mode and names() == ["문서.pdf"] and bt._root_dir == mix, "D 같은 폴더라도 모드가 다르면 다시 읽는다", str(names()))
    n = []
    _sp = mw._set_photo_mode; mw._set_photo_mode = lambda *a, **k: (n.append(a), _sp(*a, **k))[1]
    close_all(); act.trigger(); pump(lambda: cov() is not None, 5); pump(timeout=0.6)
    chk(n == [], "D 이미 맞는 모드면 바꾸지 않는다", str(n))
    mw.__dict__.pop("_set_photo_mode"); close_all()

    # ── E ──
    photo(media, media / "b.png"); seminar(sem)
    mw._photo_leave_guard = lambda: False                       # 확인 창에서 취소
    act.trigger(); pump(lambda: cov() is not None, 5); pump(timeout=0.8)
    chk(mw._photo_mode and bt._root_dir == media and cur() == str(media / "b.png"), "E 취소하면 모드·책갈피창·본문 그대로", str(bt._root_dir))
    del mw._photo_leave_guard; close_all()
    if hasattr(TV, "folder_kind"):
        _fk = TV.folder_kind
        TV.folder_kind = lambda *a, **k: (time.sleep(0.8), _fk(*a, **k))[1]
        act.trigger(); pump(lambda: cov() is not None, 5)
        mw._photo_open_file(str(first)) if FF else mw.main_view.close_document()
        pump(timeout=1.5)
        chk(mw._photo_mode and bt._root_dir == media, "E 살피는 동안 다른 것을 열었으면 끌고 가지 않는다", str(bt._root_dir))
        TV.folder_kind = _fk
    close_all()
except Exception:
    import traceback
    traceback.print_exc(); fails.append("예외")
finally:
    try:
        if mw is not None:
            mw.close(); pump(timeout=0.2)
    except Exception:
        pass
    shutil.rmtree(tmp, ignore_errors=True)
print("ALL PASS" if not fails else "FAILED: %d %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
