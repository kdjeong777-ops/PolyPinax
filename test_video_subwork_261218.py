# -*- coding: utf-8 -*-
"""자막 만들기·관리 단계 창 (동영상 보기 SOT §4.22, 261211-171 사용자 지시·결정 '두 창을 하나로'·'지금 형식 + CSV').

A. 데이터(Qt 없음) — CSV 보내기(BOM UTF-8, 엑셀과 같은 열)·받기(UTF-8·CP949) · 표로 1차 갱신(원문·시각까지, 빈 시각은 지금 것,
   번역 열은 문장마다·나눈 뒤면 최종에도, 원문·시각이 바뀌면 최종은 '다시 나누기' 표시) · 옆 자막 파일로 1차·최종(언어 꼬리 = 번역 열) ·
   전체 문장 그대로 .srt 들
B. 창 — 단계 넷(왼쪽 목록·오른쪽 도움말·내용) · 단계 누르면 그 단계 · CSV 받기(언어 열 있으면 ③ 으로, 없으면 ② 그대로) ·
   [전체 문장으로 적용] · ③ 처음 들어오면 번역할지 한 번 묻기(원문에 따라 한국어·영어) · ① 에서는 표를 숨김
실제 창·실제 클릭(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본 동영상은 ffmpeg 로 만든다.
"""
import os, sys, tempfile, shutil, time, subprocess
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_subwork_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막 만들기·관리 창", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_io, video_asr as A, video_submake as M


def W(text, a, step=300, span=0):
    return [[tk, " ", a + k * step, a + k * step + step - 40, span] for k, tk in enumerate(text.split())]


S1 = "Welcome to the new library tour."
S2 = "Today we will look at the reading rooms and the study areas on the second floor of the building."
WORDS = W(S1, 500) + W(S2, 2600, span=1)
HEADS = ["자막", "번호", "시작", "끝"]
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_subwork_"))
try:
    # A — 데이터
    w = M.new_work("en", A.sentences(WORDS))
    M.set_lang(w, "ko", ["환영합니다.", "오늘은 열람실을 봅니다."])
    C = tmp / "자막표.csv"
    M.table_out(w, C, HEADS)
    raw = C.read_bytes()
    chk(raw.startswith(b"\xef\xbb\xbf") and "번호,시작,끝,en,ko" in raw.decode("utf-8-sig").splitlines()[0],
        "A CSV 보내기 — BOM UTF-8 · 엑셀과 같은 열(번호·시작·끝·원문·언어)", raw[:60])
    got = M.table_in(C)
    chk([r[3] for r in got["rows"]] == [S1, S2] and got["rows"][0][1] == 500 and got["order"] == ["ko"] and got["langs"]["ko"][1] == "오늘은 열람실을 봅니다.",
        "A CSV 받기 — 원문·시각·언어 열 그대로", str(got["rows"][:1]))
    C2 = tmp / "한글엑셀.csv"
    C2.write_bytes("번호,시작,끝,ko,en\n1,0:00:01.000,0:00:02.000,안녕하세요,Hello\n".encode("cp949"))
    g2 = M.csv_in(C2)
    chk(g2["rows"] == [(1, 1000, 2000, "안녕하세요")] and g2["orig"] == "ko" and g2["langs"]["en"] == ["Hello"], "A CP949 CSV(한글 엑셀 'CSV' 저장)도 읽음", str(g2))
    # 표로 1차 갱신 — 원문·시각까지
    w["final"] = M.split_all(w)
    rows = [list(r) for r in got["rows"]]
    rows[0] = [1, 300, 2400, S1]                                   # 첫 줄 시각을 앞당김
    rows[1] = [2, None, None, "Today we will see the reading rooms."]   # 둘째 줄 글을 고치고 시각은 비움 → 지금 시각
    g3 = dict(got, rows=[tuple(r) for r in rows], order=["ko", "fr"],
              langs={"ko": got["langs"]["ko"], "fr": ["Bienvenue.", "Aujourd'hui les salles."]})
    old_b = M.sent_rows(w)[1][:2]
    res = M.update_from_table(w, g3)
    sr = M.sent_rows(w)
    chk(res["rows"] == 2 and res["changed"] == 2 and sr[0][:2] == (300, 2400) and sr[1][:2] == old_b and sr[1][2] == "Today we will see the reading rooms.",
        "A 표로 갱신 — 원문·시각까지 · 빈 시각은 지금 것", str((res, sr)))
    ws2 = w["sentences"][1]["words"]
    chk([x[0] for x in ws2][-1] == "rooms." and ws2[0][2] >= old_b[0] and ws2[-1][3] <= old_b[1], "A 고친 원문 — 낱말 시각을 다시 놓음", str(ws2[:2]))
    chk(M.codes(w) == ["ko", "fr"] and "fr" in res["langs"] and w["langs"]["fr"][1] == "Aujourd'hui les salles.", "A 번역 열 'fr' 이 문장마다", str(w["langs"]))
    chk(w.get("final_stale") and all(len(r) == 5 for r in w["final"]), "A 나눈 뒤면 최종에도 열 · 원문·시각이 바뀌어 '다시 나누기' 표시", str(w["final"][:1]))
    res0 = M.update_from_table(w, dict(g3, rows=[tuple(r) for r in rows], order=[], langs={}))
    chk(res0["changed"] == 0, "A 같은 표를 다시 받으면 바뀐 줄 0", str(res0))
    w0 = M.new_work("")
    r0 = M.update_from_table(w0, g2)
    chk(r0["rows"] == 1 and w0["lang"] == "ko" and M.codes(w0) == ["en"], "A 1차가 비어 있으면 표만으로 1차(원문 언어 = 머리글)", str((r0, w0["lang"])))
    # 옆 자막 파일로 — 원문 = 고른 파일(최종 = 그 줄 그대로), 언어 꼬리 파일 = 번역 열
    V0 = tmp / "강의.mp4"
    en = [(500, 1500, "Hello there,"), (1500, 2500, "this is a test."), (3000, 4000, "And more.")]
    ko = [(500, 2500, "안녕하세요, 시험입니다."), (3000, 4000, "그리고 더.")]
    wf = M.work_from_files(V0, [(tmp / "강의.srt", en), (tmp / "강의.ko.srt", ko)], 0)
    chk([s["text"] for s in wf["sentences"]] == ["Hello there, this is a test.", "And more."] and [r[:3] for r in wf["final"]] == [list(c) for c in en],
        "A 옆 파일 — 1차 = 문장으로 이음 · 최종 = 그 파일 줄 그대로", str(wf["final"]))
    chk(M.codes(wf) == ["ko"] and wf["langs"]["ko"] == ["안녕하세요, 시험입니다.", "그리고 더."] and wf["final"][2][3] == "그리고 더.",
        "A 언어 꼬리 파일 → 번역 열(문장·최종 줄 시각에 맞춤)", str((wf["langs"], wf["final"])))
    ff = M.final_files(V0, w, rows=M.sent_rows(w))
    chk([p.name for p, _c in ff] == ["강의.srt", "강의.ko.srt", "강의.fr.srt"] and ff[0][1][1][2] == "Today we will see the reading rooms.",
        "A 전체 문장 그대로 → .srt 들(줄 = 1차 문장)", str([(p.name, len(c)) for p, c in ff]))

    FF = video_io.find_ffmpeg()
    if not FF:
        print("SKIP - ffmpeg.exe 없음 — B")
        raise SystemExit
    V = tmp / "강의 녹화.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=7",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(V)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)

    # B — 창
    from viewer.app import MainWindow
    from viewer import video_submake_ui as UI, modal_util as MU
    from viewer.study import offline_mt as MT
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 760); mw.show(); pump(timeout=0.5)
    mw._photo_prefs()["video_muted"] = True
    dlg = UI.SubMakeDialog(mw, str(V), M.new_work("en", A.sentences(WORDS)), 7.0)
    dlg.show(); pump(timeout=0.5)
    btn = lambda n: dlg.findChild(QPushButton, n)
    chk(dlg.steps.count() == 4 and [dlg.steps.item(k).text().split("  ", 1)[1] for k in range(4)] == ["영상 음성 인식", "원문 전체 자막", "추가 언어", "나누기·적용"],
        "B 왼쪽 단계 넷(번호와 이름)", str([dlg.steps.item(k).text() for k in range(dlg.steps.count())]))
    _x = [btn(n).mapTo(dlg, btn(n).rect().center()).x() for n in ("subWorkPrev", "subEditSave", "subWorkNext", "subWorkClose")]
    chk(_x == sorted(_x) and _x[1] - _x[0] > 200 and dlg.width() - _x[2] < 260, "B 아래 줄 — [이전] 왼쪽 끝, [저장]·[다음]·[닫기] 오른쪽 끝(디자인 SOT §2.28, 261211-177)", str(_x))
    chk(dlg.step == UI.S_SENT and "원문 전체 자막" in dlg.lbl_help.text() and dlg.editor.isVisible(), "B 1차가 있으면 ② 로 · 오른쪽 위 도움말")

    def step(k):
        QTest.mouseClick(dlg.steps.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         dlg.steps.visualItemRect(dlg.steps.item(k)).center())
        pump(lambda: dlg.step == k, 2)
    step(UI.S_ASR)
    chk(dlg.step == UI.S_ASR and not dlg.editor.isVisible() and "2문장" in dlg.findChild(type(dlg.lbl_help), "subWorkAsrState").text(),
        "B 단계 누름 → ① (표 숨김 · 이미 있는 문장 수와 다시 인식 안내)")
    step(UI.S_SENT)
    # CSV 받기 — 언어 열 없이 글만 고침 → ② 그대로
    C3 = tmp / "고침.csv"
    C3.write_text("번호,시작,끝,en\n1,0:00:00.500,0:00:02.460,Welcome to our library.\n2,,,%s\n" % S2, encoding="utf-8-sig")
    dlg._ask_open_path = lambda: str(C3)
    QTest.mouseClick(btn("subMakeExcelIn"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
    chk(dlg.step == UI.S_SENT and dlg.cues[0][2] == "Welcome to our library." and dlg.table.columnCount() == 3,
        "B CSV 받기(언어 열 없음) → ② 그대로 · 원문 갱신", str(dlg.cues[:1]))
    # 언어 열이 있으면 곧바로 ③
    C4 = tmp / "번역.csv"
    C4.write_text("번호,시작,끝,en,ko\n1,,,Welcome to our library.,우리 도서관에 오신 것을 환영합니다.\n2,,,%s,오늘은 열람실을 봅니다.\n" % S2, encoding="utf-8-sig")
    dlg._ask_open_path = lambda: str(C4)
    QTest.mouseClick(btn("subMakeExcelIn"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
    chk(dlg.step == UI.S_LANG and dlg.steps.currentRow() == UI.S_LANG and dlg.table.columnCount() == 4 and dlg.cues[1][3] == "오늘은 열람실을 봅니다."
        and "ko" in dlg.findChild(type(dlg.lbl_help), "subWorkLangState").text(), "B 받은 표에 언어 열 → 곧바로 ③ 추가 언어(그 언어 보임)", str(dlg.cues))
    # 전체 문장으로 적용
    step(UI.S_SENT)
    real_q = QMessageBox.question
    asked = []
    QMessageBox.question = lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Yes)[1]
    try:
        QTest.mouseClick(btn("subWorkApplySent"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
    finally:
        QMessageBox.question = real_q
    s0 = video_io.read_subs(tmp / "강의 녹화.srt")
    s1 = video_io.read_subs(tmp / "강의 녹화.ko.srt")
    chk([c[2] for c in s0] == ["Welcome to our library.", S2] and [c[2] for c in s1][1] == "오늘은 열람실을 봅니다." and not asked
        and dlg.work.get("final") is None and M.load_work(str(V)) is not None,
        "B [전체 문장으로 적용] — 나누지 않고 문장 그대로 .srt·.ko.srt · 1차도 저장", str((s0, asked)))
    dlg._dirty = False
    dlg.reject(); pump(timeout=0.2)
    # ③ 처음 들어오면 번역할지 묻기(원문 영어 → 한국어)
    d2 = UI.SubMakeDialog(mw, str(V), M.new_work("en", A.sentences(WORDS)), 7.0)
    d2.show(); pump(timeout=0.3)
    real = (MT.engine_importable, MT.model_ready, M.translate, MU.run_modal)
    seen = []

    def fake_run(box):
        if box.objectName() == "subWorkAskTranslate":
            seen.append(box.text())
            [b for b in box.buttons() if b.text() == "번역"][0].click()
            return 0
        return real[3](box)
    MT.engine_importable = lambda: True
    MT.model_ready = lambda pair, d=None: True
    M.translate = lambda texts, pair, progress=None: ["번역 %d" % (k + 1) for k in range(len(texts))] if pair == "en-ko" else None
    MU.run_modal = fake_run
    try:
        d2.go_step(UI.S_LANG)
        pump(lambda: M.codes(d2.work), 3)
        n_seen = len(seen)
        d2.go_step(UI.S_SENT); d2.go_step(UI.S_LANG); pump(timeout=0.3)
    finally:
        MT.engine_importable, MT.model_ready, M.translate, MU.run_modal = real
    chk(n_seen == 1 and "한국어" in seen[0] and M.codes(d2.work) == ["ko"] and d2.cues[0][3] == "번역 1",
        "B ③ 처음 — '한국어로 번역할까요?' → [번역] → 'ko' 열", str((seen, d2.cues[:1])))
    chk(len(seen) == 1 and d2.btn_tr.text() == "한국어로 번역", "B 다시 들어와도 묻지 않음 · 단추 글은 원문에 따라", d2.btn_tr.text())
    d2._dirty = False
    d2.reject(); pump(timeout=0.2)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
