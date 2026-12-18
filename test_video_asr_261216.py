# -*- coding: utf-8 -*-
"""음성 인식으로 자막 만들기 (동영상 보기 SOT §4.16, 261211-119 사용자 지시).

A. 말 구간 나누기 — 말·짧은 쉼(안 끊음)·긴 쉼(끊음)·20초 넘는 말(그 안에서 자름)·아주 짧은 소리(버림)
B. 자막 줄 — 42자 넘으면 두 줄, 넘치면 시각 비례로 나눔 · 되풀이(환각) 버림 · srt 형식 · 다른 이름 `<이름>.auto.srt`·(1)
C. 흘려 읽기 — 덩어리 경계에 걸친 말을 잃지 않고 시각이 맞음(가짜 인식기, 덩어리 2초) · 취소면 None
D. 본문(실제 MainWindow) — 자막 없는 동영상에도 CC·'자막 만들기' 단추가 보임 · 단추 → 배경 일 → `<이름>.srt` · 곧바로 그 자막이 켜짐
   · 이미 있으면 '다른 이름' → `.auto.srt` · 취소면 파일 없음
E. 실제 모델(설치 폴더 asr\\ 에 있을 때만, 없으면 SKIP) — 자연 음성 모델도 있으면 한국어 낭독을 인식(글자 오류 < 15%)
F. 설치본 묶음(261211-122, 릴리스 SOT §14.5 U16) — 고정 해시가 박혀 있음·해시가 다르면 아무것도 쓰지 않음·맞으면 풀고 확인·`bundle_asr`·
   `check-asr` 종료 코드·CI 배선(빌드 전 마련 → build_ci 복사 → 빌드 뒤 막기, update zip 은 뺌)
표본은 numpy·ffmpeg 로 만든다. 실제 설정 폴더를 쓰지 않는다.
"""
import os, sys, tempfile, shutil, time, subprocess, wave, re
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication
from pathlib import Path
import numpy as np

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_asr_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막 만들기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_asr as A, video_io
SR = A.SR


def tone(sec, f=440.0, amp=0.3):
    t = np.arange(int(sec * SR)) / SR
    return (amp * np.sin(2 * np.pi * f * t)).astype(np.float32)


def quiet(sec):
    return np.zeros(int(sec * SR), np.float32)


def spans_s(x):
    rms = A.frame_rms(x)
    return [(round(s * A.FRAME_S, 2), round(e * A.FRAME_S, 2)) for s, e in A.speech_spans(rms, A.threshold(rms))]


def mux(path, x):
    """소리(16 kHz float) → 회색 화면 mp4."""
    w = Path(str(path) + ".wav")
    with wave.open(str(w), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(SR)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=10", "-i", str(w),
                    "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", str(path)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    w.unlink()


FF = video_io.find_ffmpeg()
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_asr_"))
try:
    # F — 설치본 묶음(가짜 모델 바이트 — 실제 묶음과 같은 꼴)
    import zipfile, hashlib
    from viewer import components as C
    chk(len(A.ASR_SHA256) == 64 and A.ASR_BYTES > 300_000_000 and A.ASR_ARCHIVE.endswith(".zip"), "F 고정 SHA-256·크기가 박혀 있음")
    fz = tmp / "asr.zip"
    with zipfile.ZipFile(fz, "w") as zf:
        zf.writestr(A.NOTICE, "MIT")
        for n in A.MODEL_FILES:
            zf.writestr(A.MODEL_DIRNAME + "/" + n, b"x" * 10)
    good = hashlib.sha256(fz.read_bytes()).hexdigest()
    dst = tmp / "stage" / "asr"
    ok, msg = C.stage_asr(fz, dst, sha256="0" * 64)
    chk(not ok and not dst.exists(), "F 해시가 다르면 아무것도 쓰지 않음", msg)
    ok, msg = C.stage_asr(fz, dst, sha256=good)
    chk(ok and C.check_asr(dst) and not (dst.parent / ".unpack_asr").exists(), "F 해시가 맞으면 풀고 확인", msg)
    bad = tmp / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", "x")
    ok, msg = C.stage_asr(bad, tmp / "stage2" / "asr", sha256=hashlib.sha256(bad.read_bytes()).hexdigest())
    chk(not ok and not (tmp / "stage2" / "evil.txt").exists() and not (tmp / "evil.txt").exists(), "F 풀 자리 밖 이름(zip slip) 거절", msg)
    dist = tmp / "dist" / "asr"
    chk(C.bundle_asr(dst, dist) == 0 and C.check_asr(dist) and C.bundle_asr(tmp / "없음", tmp / "d2") == 3, "F bundle_asr 복사·원본 없으면 3")
    r = subprocess.run([sys.executable, "-m", "viewer.components", "check-asr", str(tmp / "없음")], capture_output=True,
                       cwd=os.path.dirname(os.path.abspath(__file__)), creationflags=0x08000000 if os.name == "nt" else 0)
    chk(r.returncode == 1, "F check-asr 없으면 종료 코드 1(CI 가 막는다)")
    root = Path(os.path.dirname(os.path.abspath(__file__)))
    yml = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    bat = (root / "build_ci.bat").read_text(encoding="utf-8")
    i_stage, i_build = yml.find("stage-asr"), yml.find("cmd /c build_ci.bat")
    i_verify, i_zip = yml.find("check-asr"), yml.find('Remove-Item "$stage\\asr"')
    chk(0 < i_stage < i_build < i_verify and i_zip > 0 and "polypdf-asr-whisper-small-int8-" in yml,
        "F CI 배선 — 빌드 전 마련·빌드 뒤 막기·update zip 은 뺌", "%d %d %d %d" % (i_stage, i_build, i_verify, i_zip))
    chk("bundle-asr asr dist\\%APP_EXE%\\asr" in bat, "F build_ci 가 asr 를 dist 로 복사")

    # A — 말 구간
    x = np.concatenate([quiet(1), tone(1.0), quiet(0.15), tone(1.0), quiet(1.0), tone(0.1), quiet(1.0), tone(25.0), quiet(0.5)])
    sp = spans_s(x)
    chk(len(sp) >= 3 and abs(sp[0][0] - 1.0) < 0.05 and abs(sp[0][1] - 3.15) < 0.06,
        "A 짧은 쉼(0.15초)은 안 끊고 한 구간 1.0~3.15초", str(sp[:2]))
    chk(all(e - s >= A.ASR_MIN_S for s, e in sp) and not any(3.9 < s < 4.4 for s, e in sp), "A 0.1초 소리는 버림", str(sp))
    long_ = [(s, e) for s, e in sp if s >= 5.0]
    chk(len(long_) >= 2 and all(e - s <= A.ASR_MAX_S + 0.01 for s, e in long_) and abs(long_[-1][1] - 30.25) < 0.06,
        "A 25초 말은 20초 안으로 나눠 끝까지", str(long_))

    # B — 자막 줄
    c1 = A.cues_for(1000, 3000, "짧은 글")
    chk(c1 == [(1000, 3000, "짧은 글")], "B 짧은 글 한 줄", str(c1))
    long_text = " ".join(["가나다라마바사"] * 14)      # 111 자
    c2 = A.cues_for(0, 9000, long_text)
    chk(len(c2) == 2 and all(len(l) <= A.ASR_LINE_CHARS for _a, _b, t in c2 for l in t.split("\n"))
        and c2[0][2].count("\n") == 1 and c2[0][1] == c2[1][0] and c2[-1][1] == 9000,
        "B 긴 글 — 두 줄씩·시각 이어 나눔", str(c2))
    chk(A.hallucinated("감사합니다 감사합니다 감사합니다 감사합니다 감사합니다") and not A.hallucinated("입구를 지나면 오른쪽에 어린이 열람실이 있고 왼쪽에는 휴게 공간이 있습니다"),
        "B 되풀이(환각) 판정")
    srt = A.srt_text([(0, 1500, "하나"), (3723456, 3725000, "둘\n셋")])
    chk(srt == "1\n00:00:00,000 --> 00:00:01,500\n하나\n\n2\n01:02:03,456 --> 01:02:05,000\n둘\n셋\n\n", "B srt 형식", repr(srt))
    v0 = tmp / "가 영상.mp4"
    chk(A.target(v0).name == "가 영상.srt" and A.target(v0, True).name == "가 영상.auto.srt", "B 이름")
    (tmp / "가 영상.auto.srt").write_text("x", encoding="utf-8")
    chk(A.target(v0, True).name == "가 영상.auto(1).srt", "B 다른 이름도 있으면 (1)")
    (tmp / "가 영상.auto.srt").unlink()
    # 쓴 srt 를 앱의 읽기 길이 그대로 읽는다(-110)
    A.write_srt([(500, 1500, "첫 줄"), (2000, 3000, "둘째\n줄")], tmp / "r.srt")
    chk(video_io.read_subs(tmp / "r.srt") == [(500, 1500, "첫 줄"), (2000, 3000, "둘째\n줄")] and not (tmp / "~r.srt").exists(),
        "B 쓴 srt 를 앱이 그대로 읽음·임시 파일 없음")
    (tmp / "r.srt").unlink()

    # G — 261211-140 자막 나누기(사용자 지시 '문장이 끝나면 다음 문장은 다음 자막에 · 문장이 이어지는데 단어 1개나 몇개만 하나의
    #     자막으로 만들어지지 않게 · 말소리가 없는데 자막이 미리 시작하지 않게 … 실제 영상에 맞춰')
    if not hasattr(A, "build_cues"):
        chk(False, "G 자막을 문장·소리 시각으로 나누는 build_cues 가 있다")
    else:
        def vo(*rngs):                                    # 소리 나는 틀(20ms) 시각 목록
            return [ms for a, b in rngs for ms in range(a, b, 20)]

        def span(text, *rngs, n=0):
            return [w + (n,) for w in A.word_times(text, vo(*rngs), 20)]
        g1 = A.build_cues(span("Welcome to the new library tour. Today we will look at the reading rooms.", (1000, 2600), (2900, 5600)))
        chk([c[2] for c in g1] == ["Welcome to the new library tour.", "Today we will look at the reading rooms."]
            and g1[0][1] <= 2700 and g1[1][0] >= 2880, "G 한 구간 안 두 문장 — 문장마다 자막·경계는 숨 쉬는 틈", str(g1))
        g2 = A.build_cues(span("The children's room is on the", (1000, 3000), n=0) + span("left.", (3500, 4000), n=1)
                          + span("Next we go upstairs. And", (5000, 7000), n=2) + span("then we see the roof garden.", (7400, 9400), n=3))
        chk([c[2] for c in g2] == ["The children's room is on the left.", "Next we go upstairs.", "And then we see the roof garden."],
            "G 문장 중간 쉼으로 떨어진 몇 낱말은 같은 문장에 붙는다(앞 문장에 붙지 않음)", str(g2))
        g3 = A.build_cues(span("We stopped here and", (1000, 3000), n=0) + span("resumed.", (5000, 5600), n=1))
        chk(len(g3) == 2 and g3[0][1] <= 3300 and g3[1][0] >= 5000, "G 긴 쉼(1초 넘음)은 잇지 않고 빈 곳에 자막을 걸지 않는다", str(g3))
        g4 = A.build_cues(span("The children's room is on the left.", (1000, 3000), n=0) + span("and the quiet zone is on the right.", (3600, 5600), n=1))
        chk([c[2] for c in g4] == ["The children's room is on the left", "and the quiet zone is on the right."],
            "G 다음 말이 소문자면 인식기가 찍은 마침표는 문장 끝이 아님(빼고 쉼에서 나눔)", str(g4))
        long_s = ("Today we will look at the reading rooms and the study areas on the second floor where students can "
                  "work quietly during the exam period.")
        g5 = A.build_cues(span(long_s, (1000, 9000)))
        lens = [len(c[2].replace("\n", " ")) for c in g5]
        chk(len(g5) == 2 and min(lens) / max(lens) > 0.6 and all(len(c[2].split()) > 3 for c in g5)
            and all(len(l) <= A.ASR_LINE_CHARS for c in g5 for l in c[2].split("\n")), "G 긴 문장은 고르게 나눔(몇 낱말 꼬리 없음)", str(g5))
        g6 = A.build_cues(span("Mr. Smith met Dr. Lee in the U.S. yesterday.", (1000, 4000)))
        chk(len(g6) == 1, "G 줄임말(Mr.·Dr.·U.S.)은 문장 끝이 아님", str(g6))
        g7 = A.build_cues(span("Hi.", (1000, 1200)) + span("Fine.", (3000, 3200), n=1))
        chk(g7[0][1] - g7[0][0] >= 800 and g7[0][1] <= 3000, "G 너무 짧은 자막은 다음 자막 앞까지만 늘림", str(g7))

    if not FF:
        print("SKIP - ffmpeg.exe 없음 — 이하")
        raise SystemExit

    # C — 흘려 읽기(가짜 인식기 — 받은 소리 길이를 글로)
    class _Res:
        text = ""

    class _Stream:
        def __init__(self):
            self.result = _Res()

        def accept_waveform(self, sr, y):
            self.n = len(y) / sr

    class FakeRec:
        def create_stream(self):
            return _Stream()

        def decode_stream(self, s):
            s.result.text = "길이 %.1f 초입니다." % s.n     # 문장으로 끝낸다 — 끝 없는 몇 낱말 조각은 이웃과 잇는다(261211-140)

    sig = np.concatenate([quiet(0.5), tone(1.2), quiet(0.6), tone(1.4), quiet(0.6), tone(1.0), quiet(0.6), tone(2.4), quiet(0.6)])
    VC = tmp / "흘림.mp4"
    mux(VC, sig)
    real_block = A.ASR_BLOCK_S
    A.ASR_BLOCK_S = 2                                     # 1.9~3.3초 말이 첫 덩어리 경계(2초)에 걸친다
    try:
        got = A.transcribe(str(VC), "", rec=FakeRec())
    finally:
        A.ASR_BLOCK_S = real_block
    want = [(0.5, 1.7), (2.3, 3.7), (4.3, 5.3), (5.9, 8.3)]
    ok = got is not None and len(got) == 4 and all(abs(a / 1000 - w0) < 0.12 and abs(b / 1000 - w1) < 0.12
                                                     for (a, b, _t), (w0, w1) in zip(got, want))
    chk(ok, "C 덩어리 경계에 걸친 말도 한 구간·시각 맞음(덩어리 2초)", str(got))
    chk(A.transcribe(str(VC), "", rec=FakeRec(), progress=lambda d, t: False) is None, "C 취소 → None")

    # D — 본문(실제 MainWindow·실제 단추)
    V = tmp / "현장 영상.mp4"
    mux(V, np.concatenate([quiet(0.5), tone(1.5), quiet(1.0), tone(1.5), quiet(1.0)]))
    chk(V.is_file(), "표본 만듦")
    from viewer import video_edit as VE
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 800); mw.show(); pump(timeout=0.5)
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for k in ("video_on", "video_autoplay", "video_filter", "video_subs", "video_asr_lang"):
        pic.pop(k, None)
    pic["video_muted"] = True
    mw._photo_apply_view_kind()
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pump(timeout=0.5)
    pb = mv.__dict__.get("_polyvid")
    pb._show_bar(True); pump(timeout=0.2)
    chk(pb.btn_subs.isVisible(), "D 자막 없는 동영상에도 CC 단추가 보임(§4.16 — 종전은 자막이 있을 때만)")
    chk(getattr(pb, "btn_make_subs", None) is None, "D 따로 '자막 만들기' 단추 없음(261211-123 — CC 메뉴로)")
    from PyQt6.QtWidgets import QMessageBox
    asked = []

    def fake_exec(box):                         # '자막이 없습니다. 만들까요?' → [자막 만들기]
        asked.append(box.objectName())
        [b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.AcceptRole][0].click()
        return 0

    real_ready, real_eng, real_tr = A.model_ready, A.engine_importable, A.transcribe
    calls = []

    def fake_tr(src, lang="", progress=None, duration_s=0.0, rec=None, words_out=None):
        calls.append(lang)
        if progress is not None:
            progress(1.0, 4.0)
        return [(500, 2000, "첫 말입니다."), (3000, 4500, "둘째 말입니다.")]

    from viewer import video_submake_ui as UI, video_fetch as VF
    real_open, real_el = UI.open_window, VF.ensure_local
    steps = []

    def fake_open(mw_, src, wk, **k):     # 261211-171: 자막 만들기·관리 창 — ① [음성 인식 시작] · ④ [최종 자막으로 나누기] · [저장] 을 누른 것처럼
        dlg = UI.SubMakeDialog(mw_, str(src), wk, 4.5, step=k.get("step"))
        saved = None
        try:
            steps.append(dlg.step)
            dlg.cmb_lang.setCurrentIndex(dlg.cmb_lang.findData("ko"))
            dlg.chk_terms.setChecked(False)
            if dlg.run_asr():
                dlg.make_final()
                dlg.save()
                saved = dlg.saved_to
        finally:
            dlg.release()
            dlg.deleteLater()
        if saved is not None:
            VE._subs_refresh(mw_, src, saved)
        return saved
    UI.open_window = fake_open
    VF.ensure_local = lambda *a, **k: True
    A.model_ready = lambda d=None: True
    A.engine_importable = lambda: True
    A.transcribe = fake_tr
    real_exec, real_q = QMessageBox.exec, QMessageBox.question
    QMessageBox.exec = fake_exec
    qs = []
    try:
        pb.btn_subs.click()
        QMessageBox.exec = real_exec
        dst = tmp / "현장 영상.srt"
        pump(lambda: dst.is_file() and pb._side_subs, 15)
        chk(asked == ["polyvidSubsAsk"], "D 자막 없을 때 CC → '자막이 없습니다. 만들까요?'", str(asked))
        chk(steps == [UI.S_ASR], "D [자막 만들기] → 자막 만들기·관리 창이 ① 영상 음성 인식으로 열림(261211-171)", str(steps))
        got = video_io.read_subs(dst) if dst.is_file() else []
        chk([c[2] for c in got] == ["첫 말입니다.", "둘째 말입니다."] and abs(got[0][0] - 500) < 50 and abs(got[1][0] - 3000) < 50
            and calls == ["ko"], "D ① 인식(배경) → 1차 → ④ 나누기·저장 → '<이름>.srt'", str((calls, got)))
        chk(pb._side_subs and Path(pb._side_subs[pb._sub_choice[1]][0]).name == dst.name if pb._sub_choice else False,
            "D 만든 자막이 곧바로 켜짐", str(pb._sub_choice))
        chk(pb.btn_subs.isChecked(), "D CC 단추 켜짐")
        # 이미 1차·자막이 있으면 — 다시 인식할지 묻고, 저장 때 덮어쓸지 묻는다(종전 '다른 이름 .auto.srt' 는 261211-171 에 없앰)
        QMessageBox.question = lambda *a, **k: (qs.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Yes)[1]
        steps.clear()
        UI.ui_open_path(mw, str(V)); pump(timeout=0.5)
        chk(steps == [UI.S_FINAL] and len(qs) >= 2 and "다시 인식" in qs[0] and any("덮어씁니다" in q for q in qs),
            "D 다시 — ④ 로 열림 · '다시 인식' 묻기 · 덮어쓸지 묻기", str((steps, qs)))
        # 인식 취소 → 자막 파일 그대로
        before = dst.read_bytes()
        A.transcribe = lambda *a, **k: None
        UI.ui_open_path(mw, str(V)); pump(timeout=0.5)
        chk(dst.read_bytes() == before and not any(p.name.startswith("~") for p in tmp.iterdir()), "D 취소 → 자막 파일 그대로")
        # '다시 인식' 에 아니오 → 인식하지 않음
        n0 = len(calls)
        A.transcribe = fake_tr
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.No
        UI.ui_open_path(mw, str(V)); pump(timeout=0.3)
        chk(len(calls) == n0, "D '다시 인식' 아니오 → 인식하지 않음")
    finally:
        QMessageBox.exec, QMessageBox.question = real_exec, real_q
        A.model_ready, A.engine_importable, A.transcribe = real_ready, real_eng, real_tr
        UI.open_window, VF.ensure_local = real_open, real_el
    mw._set_photo_mode(False)
    mw.close()

    # E — 실제 모델
    if not A.model_ready():
        print("SKIP - E 음성 인식 모델 없음(%s)" % A.model_dir())
    else:
        from viewer.study import neural_tts as N
        if not N.model_ready():
            print("SKIP - E 자연 음성 모델 없음(낭독 표본을 만들 수 없다)")
        else:
            import threading
            TEXT = ["오늘은 새로 지은 도서관을 둘러보겠습니다.", "운영 시간은 평일 오전 아홉 시부터 오후 여섯 시까지입니다."]
            parts = []

            def syn():
                s = N.Synth()
                for t in TEXT:
                    y = np.frombuffer(bytes(s.generate(t, "ko", 0, 8, 1.0)), np.int16).astype(np.float32) / 32768
                    n = int(len(y) * SR / N.SAMPLE_RATE)
                    parts.append(np.interp(np.linspace(0, len(y) - 1, n), np.arange(len(y)), y).astype(np.float32))
                    parts.append(quiet(1.0))
            th = threading.Thread(target=syn); th.start(); th.join()
            VE2 = tmp / "낭독.mp4"
            mux(VE2, np.concatenate([quiet(1.0)] + parts))
            out = []
            th = threading.Thread(target=lambda: out.append(A.transcribe(str(VE2), "ko")))
            th.start(); th.join()
            cues = out[0] or []
            from difflib import SequenceMatcher
            from viewer.study import tts_text as T
            ref = re.sub(r"[^가-힣]", "", " ".join(TEXT))
            hyp = re.sub(r"[^가-힣]", "", T.ko_numbers(" ".join(c[2] for c in cues)))
            err = 1 - SequenceMatcher(None, ref, hyp, autojunk=False).ratio()
            chk(len(cues) == 2 and err < 0.15 and cues[0][0] >= 900, "E 실제 Whisper 로 한국어 낭독 인식(두 자막·오류 < 15%·시각)",
                "%s err=%.2f" % (cues, err))
            # E2 — 261211-140: 영어로 이어 말하기(문장 사이 쉼 0.1초)·문장 중간 쉼·긴 침묵 — 문장마다 자막, 시각은 말소리에
            PLAN = [("Welcome to the new library tour.", 0.1),
                    ("Today we will look at the reading rooms and the study areas on the second floor.", 0.1),
                    ("The children's room is on the left", 0.6), ("and the quiet zone is on the right.", 3.0),
                    ("Please keep your voice down.", 0.1), ("Thank you.", 1.0)]
            parts2, spoken = [quiet(1.0)], []

            def syn2():
                s = N.Synth()
                at = 1.0
                for text, gap in PLAN:
                    y = np.frombuffer(bytes(s.generate(text, "en", 0, 8, 1.0)), np.int16).astype(np.float32) / 32768
                    n = int(len(y) * SR / N.SAMPLE_RATE)
                    y = np.interp(np.linspace(0, len(y) - 1, n), np.arange(len(y)), y).astype(np.float32)
                    nz = np.nonzero(np.abs(y) > 0.02)[0]
                    y = y[max(0, nz[0] - 800):nz[-1] + 800]           # 낭독기 앞뒤 쉼을 깎아 사람처럼 이어 말한다
                    parts2.append(y)
                    spoken.append((at, at + len(y) / SR))
                    at += len(y) / SR + gap
                    parts2.append(quiet(gap))
            th = threading.Thread(target=syn2); th.start(); th.join()
            VE3 = tmp / "영어 낭독.mp4"
            mux(VE3, np.concatenate(parts2))
            out = []
            th = threading.Thread(target=lambda: out.append(A.transcribe(str(VE3), "en")))
            th.start(); th.join()
            cues = out[0] or []
            print("   E2 자막:", cues)
            txt = [c[2].replace("\n", " ") for c in cues]
            chk(len(cues) >= 5 and not any(re.search(r"[.?!] \S", x) for x in txt),
                "E2 문장이 끝나면 다음 문장은 다음 자막(한 자막에 문장 끝 + 다음 문장 앞 낱말 없음)", str(txt))
            chk(all(len(x.split()) > 2 or x.rstrip().endswith((".", "?", "!")) for x in txt),
                "E2 문장이 이어지는데 몇 낱말만 따로 된 자막 없음", str(txt))
            starts = [a for a, _b in spoken]
            early = [(c[0], c[2]) for c in cues if not any(c[0] >= (s0 - 0.25) * 1000 for s0 in starts if s0 * 1000 <= c[0] + 400)]
            silent = [c for c in cues if 12.0 * 1000 < c[0] < spoken[4][0] * 1000 - 250 or (c[0] < spoken[3][1] * 1000 < c[1] - 400)]
            near = [min(abs(c[0] / 1000 - s0) for s0 in starts) for c in cues if c[2].replace("\n", " ")[:1].isupper()]
            chk(not early and not silent and max(near or [0]) < 0.3,
                "E2 문장 첫 자막은 그 말소리 0.3초 안에 시작·3초 침묵에 자막 없음", "%s %s %s" % (near, early, silent))
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
