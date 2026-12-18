# -*- coding: utf-8 -*-
"""책갈피창에서 고른 동영상 여럿의 자막 만들기 (동영상 보기 SOT §4.16, 261211-129).

실제 MainWindow 로(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 검사가 만든다(ffmpeg.exe — 없으면 명시적 SKIP).
인식 엔진은 바꿔 끼운다(모델이 없는 기계에서도 — 실제 인식은 test_video_asr_261216 E).
A. 동영상 메뉴(사진 메뉴 채우기 한 길) — 하나면 '자막 만들기·관리', 여럿이면 '자막 만들기 (n개)'(켜짐)
B. 여럿 — 실제 메뉴 항목 → 언어 한 번 → 이미 자막 있는 것 한 번 묻기([건너뛰기]) → 한 번에 하나씩 차례로(엔진은 한 번만 싣기)·
   말소리 없음·한 파일 실패는 건너뛰고 나머지 계속 → 요약 창(만든·건너뜀·말소리 없음·실패 수) · 동영상 아닌 것은 뺌 · 클라우드 확인은 한 번에
C. [덮어쓰기] → 이미 자막 있는 것도 .srt
D. 중간 취소 → 그 앞까지 만든 것만 남고 요약에 취소 줄
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_subs_many_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "여러 동영상 자막", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_edit as VE, video_io, video_asr as A, video_fetch, modal_util as MU
FF = video_io.find_ffmpeg()
if not FF:
    print("SKIP - ffmpeg.exe 없음(표본 동영상을 만들 수 없다)")
    print()
    print("ALL PASS")
    sys.stdout.flush(); os._exit(0)

NOWIN = 0x08000000 if os.name == "nt" else 0
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_subs_many_"))
try:
    def make(name):
        p = tmp / name
        subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10:duration=1",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-shortest", str(p)], capture_output=True, creationflags=NOWIN, timeout=60)
        return p

    VA, VB, VC, VD = make("a.mp4"), make("b.mp4"), make("c.mp4"), make("d.mp4")
    (tmp / "a.smi").write_text("<SAMI><BODY><SYNC Start=0><P Class=KRCC>있음\n</BODY></SAMI>\n", encoding="utf-8")
    PH = tmp / "photo.txt"
    PH.write_text("x", encoding="utf-8")
    chk(all(p.is_file() for p in (VA, VB, VC, VD)), "표본 만듦")

    from viewer.app import MainWindow
    from viewer.widgets.ctx_menu import CtxMenu
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1000, 700); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay"):
        pic.pop(k, None)
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)

    def menu_for(paths):
        m = CtxMenu(mw)
        mw._photo_menu_fill(m, [str(p) for p in paths], "tree", {})
        return m, {a.text(): a for a in m.actions() if a.text()}

    # A — 메뉴
    _m1, one = menu_for([VB])
    chk("자막 만들기·관리" in one and one["자막 만들기·관리"].isEnabled(), "A 하나 — '자막 만들기·관리'(261211-171 — 단계 창)", str(list(one)))
    m4, many = menu_for([VA, VB, VC, VD])
    key = "자막 만들기 (4개)"
    chk(key in many and many[key].isEnabled(), "A 여럿 — '자막 만들기 (4개)' 켜짐", str(list(many)))

    # 바꿔 끼우기
    real = (A.model_ready, A.recognizer, A.transcribe, VE._subs_lang, video_fetch.ensure_local, MU.run_modal)
    calls, recs, langs, fetch, boxes = [], [], [], [], []
    plan = {"answer": "건너뛰기", "cancel_at": None}

    def fake_tr(src, lang="", progress=None, duration_s=0.0, rec=None):
        name = Path(src).name
        calls.append((name, rec))
        if plan["cancel_at"] == name:
            return None
        if progress is not None and progress(0.5, 1.0) is False:
            return None
        if name == "c.mp4":
            return []
        if name == "d.mp4":
            raise OSError("망가진 파일")
        return [(0, 800, "말 " + name)]

    def fake_run(dlg):
        from PyQt6.QtWidgets import QMessageBox
        if isinstance(dlg, QMessageBox):
            boxes.append((dlg.objectName(), dlg.text()))
            if dlg.objectName() == "videoSubsManyExists":
                [b for b in dlg.buttons() if b.text() == plan["answer"]][0].click()
            return 0
        return real[5](dlg)

    A.model_ready = lambda d=None: True
    A.recognizer = lambda lang="", model=None: (recs.append(lang), "REC")[1]
    A.transcribe = fake_tr
    VE._subs_lang = lambda mw_, n=1: (langs.append(n), "ko")[1]
    video_fetch.ensure_local = lambda mw_, paths, what="", parent=None: (fetch.append(list(paths)), True)[1]
    MU.run_modal = fake_run
    import threading
    from viewer import video_io as VI
    scans = []
    real_sn = VI._sub_names
    VI._sub_names = lambda folder: (scans.append(threading.current_thread() is threading.main_thread()), real_sn(folder))[1]
    try:
        # B — 실제 메뉴 항목(동영상 아닌 것 섞어 부름은 함수로)
        many[key].trigger()
        pump(lambda: any(b[0] == "videoSubsManyDone" for b in boxes), 15)
        VI._sub_names = real_sn
        chk(scans[:1] == [False] and len(scans) == 1, "B 이미 자막 있는지는 배경에서 폴더 한 번만 훑음(261211-145 C5 — 종전: 메인에서 동영상마다)", str(scans))
        done = [b for b in boxes if b[0] == "videoSubsManyDone"]
        chk(langs == [4] and len(fetch) == 1 and len(fetch[0]) == 4, "B 언어 창 한 번(4개)·클라우드 확인 한 번에", "%s %s" % (langs, fetch))
        chk([b[0] for b in boxes][:1] == ["videoSubsManyExists"] and "1개" in boxes[0][1], "B 이미 자막 있는 것 한 번 묻기", str(boxes[:1]))
        chk([c[0] for c in calls] == ["b.mp4", "c.mp4", "d.mp4"] and all(c[1] == "REC" for c in calls) and recs == ["ko"],
            "B [건너뛰기] → 나머지를 차례로·엔진은 한 번만", "%s %s" % (calls, recs))
        chk((tmp / "b.srt").is_file() and not (tmp / "a.srt").exists() and not (tmp / "c.srt").exists() and not (tmp / "d.srt").exists(),
            "B b 만 .srt(a 건너뜀·c 말소리 없음·d 실패)", str(sorted(os.listdir(tmp))))
        txt = done[0][1] if done else ""
        chk("만든 자막: 1개" in txt and "건너뜀: 1개" in txt and "말소리를 찾지 못함: 1개" in txt and "만들지 못함: 1개" in txt and "d.mp4" in txt,
            "B 요약 창 — 만든·건너뜀·말소리 없음·실패(이름)", repr(txt))
        r = VE.ui_make_subs_many(mw, [str(PH)])
        chk(r is None, "B 동영상 아닌 것만이면 아무 일 없음")

        # C — 덮어쓰기
        (tmp / "b.srt").unlink()
        calls.clear(); boxes.clear()
        plan["answer"] = "덮어쓰기"
        r = VE.ui_make_subs_many(mw, [str(VA), str(VB), str(PH)])
        chk([c[0] for c in calls] == ["a.mp4", "b.mp4"] and (tmp / "a.srt").is_file() and (tmp / "a.smi").is_file(),
            "C [덮어쓰기] → 이미 있는 것도 .srt(다른 형식 .smi 는 그대로)·동영상 아닌 것 뺌", "%s %s" % (calls, sorted(os.listdir(tmp))))

        # D — 중간 취소
        for f in ("a.srt", "b.srt"):
            (tmp / f).unlink()
        calls.clear(); boxes.clear()
        plan["answer"] = "건너뛰기"
        plan["cancel_at"] = "c.mp4"
        r = VE.ui_make_subs_many(mw, [str(VB), str(VC), str(VD)])
        done = [b for b in boxes if b[0] == "videoSubsManyDone"]
        chk([c[0] for c in calls] == ["b.mp4", "c.mp4"] and (tmp / "b.srt").is_file() and r and r["cancelled"]
            and done and "취소" in done[0][1], "D 중간 취소 → 그 앞까지 만든 것만·요약에 취소", "%s %s" % (calls, done))
    finally:
        A.model_ready, A.recognizer, A.transcribe, VE._subs_lang, video_fetch.ensure_local, MU.run_modal = real
        VI._sub_names = real_sn
    # E — 261211-145 C14: 모델 파일이 있어도 엔진(sherpa_onnx)이 없으면 시작 전에 알림
    from PyQt6.QtWidgets import QMessageBox as _QMB
    infos = []
    real_e = (A.model_ready, A.engine_importable, A.transcribe, _QMB.information)
    A.model_ready = lambda d=None: True
    A.engine_importable = lambda: False
    A.transcribe = lambda *a, **k: infos.append("ran") or []
    _QMB.information = lambda *a, **k: infos.append(a[2] if len(a) > 2 else "") or _QMB.StandardButton.Ok
    from viewer import video_submake_ui as UI
    real_ow, seen1 = UI.open_window, []

    def fake_ow(mw_, src, wk, **k):              # 261211-171: 하나는 단계 창 — ① [음성 인식 시작] 꺼짐 · 까닭과 할 일을 그 단계 글에
        dlg = UI.SubMakeDialog(mw_, str(src), wk, 1.0, step=k.get("step"))
        seen1.append((dlg.step, dlg.btn_asr.isEnabled(), dlg.lbl_asr_state.text()))
        dlg.release()
        dlg.deleteLater()
    UI.open_window = fake_ow
    try:
        VE.ui_make_subs(mw, str(VB)); pump(timeout=0.3)
        r2 = VE.ui_make_subs_many(mw, [str(VB), str(VC)])
    finally:
        A.model_ready, A.engine_importable, A.transcribe, _QMB.information = real_e
        UI.open_window = real_ow
    chk(r2 is None and len(infos) == 1 and "엔진" in infos[0], "E 엔진이 없으면 여럿은 시작 전에 '엔진이 없습니다'", str(infos))
    chk(seen1 and not seen1[0][1] and "엔진" in seen1[0][2] and VE.asr_fix_hint() in seen1[0][2],
        "E 하나는 단계 창 — ① [음성 인식] 꺼짐 · '엔진이 없습니다'·할 일 안내", str(seen1))
    # 261211-146 U1: 할 일은 판에 맞게 — 휴대용은 zip 덮어쓰기, 설치본(앱 안 업데이트 포함)은 설치 프로그램 다시, 개발은 stage-asr
    hp, hs, hd = VE.asr_fix_hint("portable"), VE.asr_fix_hint("setup"), VE.asr_fix_hint("dev")
    chk("zip" in hp and "설치 프로그램" in hs and "업데이트" in hs and "stage-asr" in hd and VE.asr_fix_hint() in infos[0],
        "E 모델·엔진 없음 안내가 판에 맞게(휴대용·설치본·개발)", infos[0])
    mw._set_photo_mode(False)
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
