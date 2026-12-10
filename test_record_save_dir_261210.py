# -*- coding: utf-8 -*-
"""261210-5(영상·음성 SOT §2.1 ⑥⑦, 발표 SOT §9): 녹화 저장 폴더 한 길·저장 확인.

사용자 원문: "발표 동영상 저장이 안됨. (영상 관련 폴더를 설정하지 않을 경우 파일이 있는 폴더에 저장되어야 하는데 저장 안됨)"

실제 `MainWindow`·실제 ffmpeg 녹화로(가짜 녹화기 없음):
  A 설정이 비면 발표 파일이 있는 하위 폴더에 저장(종전 책갈피 맨 위 폴더 `_folder`)
  B 사진 모드처럼 `_folder` 가 없어도 그 파일 폴더(종전 홈 폴더)
  C 설정 폴더에 쓸 수 없으면 파일 폴더로 옮겨 실제로 저장하고 상태 줄로 알림(종전 '녹화 시작 실패')
  D ffmpeg 가 파일을 못 만들고 끝나면 '녹화 저장 실패' 알림(종전 '녹화 저장' 으로 보임)
수정 전 코드로 A·B·C·D 실패."""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "녹화 저장 폴더", echo=False)
QCoreApplication.setApplicationName("polypdf_rec_save_dir_%d" % os.getpid())
import fitz

fails = []


def chk(ok, msg, extra=""):
    print(("PASS - " if ok else "FAIL - ") + msg + ("" if ok else "  " + str(extra)))
    if not ok:
        fails.append(msg)


def spin_until(cond, s):
    t = time.time()
    while time.time() - t < s:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


from viewer import recorder
FF = recorder.find_ffmpeg("")
if not FF:
    print("SKIP - ffmpeg 없음(구성요소 설치 뒤 다시)")
    sys.stdout.flush(); os._exit(0)

root = Path(tempfile.mkdtemp(prefix="recsave261210_"))
try:
    sub = root / "하위 폴더"
    sub.mkdir()
    pdf = sub / "강의자료.pdf"
    d = fitz.open(); d.new_page().insert_text((60, 80), "rec"); d.save(str(pdf)); d.close()
    photos = root / "사진"
    photos.mkdir()
    photo = photos / "a.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xd9")
    blocked = root / "막힌.txt"            # 폴더 자리에 파일 — 그 아래에는 폴더를 만들 수도 쓸 수도 없다
    blocked.write_text("x")

    from viewer import present_controller as PC
    from viewer.app import MainWindow
    mw = MainWindow()
    warns = []
    PC.QMessageBox.warning = staticmethod(lambda *a, **k: warns.append(a[1:3]) or 0)
    msgs = []
    _orig = mw.status.showMessage
    mw.status.showMessage = lambda m, *a: (msgs.append(m), _orig(m, *a))

    class _Pres:
        _photo = False
        def __init__(self, p): self._path = p
        def set_recording_state(self, *a, **k): pass

    mw._prefs["recording_dir"] = ""
    mw._prefs["recording_test_ok"] = True
    mw._prefs["ffmpeg_path"] = FF
    mw._prefs["recording_audio_mode"] = "none"

    # ---- A: 설정 비면 발표 파일 폴더 ----
    mw._folder = root
    mw._present = _Pres(str(pdf))
    out = Path(mw._present_record_path())
    chk(out.parent == sub, "A 설정이 비면 발표 파일이 있는 폴더(하위 폴더)", out.parent)

    # ---- B: _folder 없어도 그 파일 폴더 ----
    mw._folder = None
    mw._present = _Pres(str(photo))
    out = Path(mw._present_record_path())
    chk(out.parent == photos, "B 책갈피 폴더가 없어도 그 파일 폴더(종전 홈)", out.parent)

    # ---- C: 설정 폴더에 못 쓰면 파일 폴더로 실제 저장·알림 ----
    mw._folder = root
    mw._present = _Pres(str(pdf))
    mw._prefs["recording_dir"] = str(blocked / "녹화")
    warns.clear(); msgs.clear()
    mw._on_record_toggle()
    started = spin_until(lambda: (mw._rec is not None and mw._rec.is_recording()
                                  and getattr(mw, "_rec_starting", None) is None) or warns, 20)
    chk(started and not warns and mw._rec is not None, "C 설정 폴더에 못 써도 녹화가 시작됨", warns)
    if mw._rec is not None:
        rec = mw._rec
        chk(Path(rec.out_path).parent == sub, "C 파일 폴더로 옮겨 저장", rec.out_path)
        chk(any("쓸 수 없어" in m for m in msgs), "C 옮긴 것을 상태 줄로 알림", msgs[-3:])
        time.sleep(1.5)
        msgs.clear()
        mw._on_record_stop()
        spin_until(lambda: any("녹화 저장" in m for m in msgs) or warns, 20)
        chk(Path(rec.out_path).is_file() and Path(rec.out_path).stat().st_size > 1024 and not warns,
            "C 멈추면 파일 폴더에 영상이 실제로 생김", (rec.out_path, warns))

    # ---- D: ffmpeg 가 파일을 못 만들면 실패 알림 ----
    mw._prefs["recording_dir"] = ""
    mw._prefs["recording_audio_mode"] = "mic"
    mw._prefs["recording_mic"] = "PolyPDF 없는 장치 261210"
    warns.clear(); msgs.clear()
    mw._on_record_toggle()
    spin_until(lambda: mw._rec is None or mw._rec is not getattr(mw, "_rec_starting", None), 30)
    rec = mw._rec
    if rec is not None:
        out = rec.out_path
        mw._on_record_stop()
        spin_until(lambda: warns or any("녹화 저장" in m for m in msgs), 30)
        chk(not Path(out).exists() or Path(out).stat().st_size < 1024, "D 준비 — 파일이 생기지 않음", out)
        chk(any("실패" in str(w[0]) for w in warns) and not any(m.startswith("녹화 저장:") for m in msgs),
            "D 파일이 없으면 '녹화 저장 실패' 알림(종전 '녹화 저장')", (warns, msgs[-3:]))
    else:
        chk(bool(warns), "D 시작에서 실패면 알림", msgs[-3:])
    mw._present = None
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)   # 검사 작성 SOT §14.7 — Qt 소멸 단계 충돌을 피한다
