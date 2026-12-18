# -*- coding: utf-8 -*-
"""자막 만들기·관리 창 (동영상 보기 SOT §4.20·§4.22, 261211-142 사용자 지시·결정).

A. 데이터(Qt 없음) — 1차 문장(문장 끝·긴 쉼에서만) · 나누기(장면 바뀜·말 쉼·두 줄) · 번역 열은 원문과 같은 시간(글자 비율) ·
   나눈 뒤 더한 언어도 최종에 · 1차 글 고침 → 낱말 시각 다시 놓기 · 엑셀 저장·불러오기(오른쪽 열 = 언어) · 시각 읽기 ·
   최종 → .srt 파일들 · 끊어진 자막 → 문장 · subwork 저장·읽기 · 엑셀만으로 1차 · 장면 바뀜 감지(ffmpeg)
B. 창 — 실제 클릭: 1차 열 · 번역 추가(내장 번역은 가짜) · 최종 자막으로 나누기(장면 자리에서 끊김·번역 열 함께) ·
   엑셀로 저장 → 밖에서 열 더함 → 불러오기(최종에도 그 언어) · 단계 오가기 · 최종에서 합치기(모든 언어) · 저장(.srt·.ko.srt·.fr.srt·subwork,
   있던 파일은 한 번 묻기) · 내장 번역 없는 언어는 엑셀 안내
C. 자막 만들기 길 — 음성 인식(가짜, 낱말 시각) → 장면 감지(실제) → 1차 → subwork → 창(바꿔 끼움)
D. CC 메뉴 '자막 만들기·관리' — 1차 파일이 없으면 지금 자막을 문장으로 이어 연다
E. 261211-145 — 더 새 판 1차는 읽기만·저장·새로 만들기 모두 덮어쓰지 않음(C2) · 1차 읽기는 배경·큰 파일은 읽지 않음(C6) · 숨김 속성(C13)
F. 261211-145 C4 — 멈춘 ffmpeg 죽임·기다리는 동안 취소·장면 감지 진행 · 261211-150 C2 취소·예외 뒤 읽는 스레드 남지 않음
실제 MainWindow·실제 클릭(오프스크린, 실제 설정 폴더를 쓰지 않는다). 표본은 ffmpeg 로 만든다.
"""
import os, sys, json, tempfile, shutil, time, subprocess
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
QCoreApplication.setApplicationName("polypdf_video_submake_%d" % os.getpid())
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

# A — 데이터
sents = A.sentences(WORDS)
chk([A.join_words(s) for s in sents] == [S1, S2], "A 1차 = 문장마다 하나(길이로 나누지 않음)", str([A.join_words(s) for s in sents]))
chk(len(A.sentences(W("one two three", 0) + W("four five.", 2500, span=1))) == 2, "A 1초 넘는 쉼은 1차에서도 나눔")
work = M.new_work("en", sents, scenes=[4000])
M.set_lang(work, "ko", ["새 도서관 둘러보기에 오신 것을 환영합니다.", "오늘은 건물 2층의 열람실과 공부 공간을 함께 보겠습니다."])
chk(M.codes(work) == ["ko"] and M.sent_rows(work)[1][3].startswith("오늘은"), "A 번역 열(문장마다)")
fin = M.split_all(work)
chk(len(fin) >= 3 and fin[0][2] == S1, "A 나누기 — 첫 문장 그대로, 긴 문장은 여럿", str([r[2] for r in fin]))
cut = [r[0] for r in fin if 3800 <= r[0] <= 4300]
chk(bool(cut), "A 장면 바뀜(4초) 자리에서 끊김", str([(r[0], r[1]) for r in fin]))
chk(all(len(r) == 4 and r[3].strip() for r in fin), "A 번역 열이 최종 줄마다(원문과 같은 시간)", str([r[3] for r in fin]))
chk(" ".join(" ".join(r[3].split()) for r in fin[1:]) == "오늘은 건물 2층의 열람실과 공부 공간을 함께 보겠습니다.", "A 번역 조각을 이으면 원래 문장",
    str([r[3] for r in fin[1:]]))
chk(all(fin[k][1] <= fin[k + 1][0] for k in range(len(fin) - 1)), "A 최종 줄이 겹치지 않음")
chk(fin[0][0] == 500 and fin[0][1] < 2600, "A 시각은 말소리(쉼을 메우지 않음)", str(fin[0][:2]))
ov = A.cues_of([[["a", " ", 0, 1020, 0], ["b.", " ", 1020, 2000, 0]], [["c", " ", 1980, 3000, 1], ["d.", " ", 3000, 4000, 1]]])
chk(ov[0][1] <= ov[1][0], "A 이웃 낱말 소리 틀이 겹쳐도 자막은 겹치지 않음", str(ov))
work["final"] = fin
M.set_lang(work, "ja", ["ようこそ。", "今日は二階の閲覧室と学習スペースを見ます。"])
chk(all(len(r) == 5 for r in work["final"]) and "".join(r[4] for r in work["final"][1:]) == "今日は二階の閲覧室と学習スペースを見ます。",
    "A 나눈 뒤 더한 언어는 그 언어만 최종에 나눠 넣음", str([r[4] for r in work["final"]]))
rows = M.sent_rows(work)
rows[1] = (rows[1][0], rows[1][1], "Today we see rooms.") + rows[1][3:]
M.apply_sent_rows(work, rows)
ws2 = work["sentences"][1]["words"]
chk([w[0] for w in ws2] == ["Today", "we", "see", "rooms."] and ws2[0][2] >= 2600 and ws2[-1][3] <= rows[1][1]
    and all(ws2[k][2] <= ws2[k + 1][2] for k in range(3)), "A 1차 글을 고치면 원래 소리 시각에 다시 놓음", str(ws2))
chk(work["langs"]["ko"][1].startswith("오늘은"), "A 1차 고침에도 번역 열 그대로")
chk(M.parse_ms("0:00:01.500") == 1500 and M.parse_ms("01:02,3") == 62300 and M.parse_ms(2.5) == 2500 and M.parse_ms("") is None,
    "A 엑셀 시각 읽기")
chk(M.code_of(" ZH-tw ") == "zh-tw" and M.code_of("a/b") == "ab", "A 엑셀 머리글 → 언어 꼬리")
sc = M.sentences_from_cues([(0, 1000, "Hello there, this is"), (1100, 2000, "a test. And"), (2100, 3000, "more words here.")])
chk([A.join_words(s) for s in sc] == ["Hello there, this is a test.", "And more words here."], "A 끊어진 자막 → 문장으로 이음",
    str([A.join_words(s) for s in sc]))
ff = M.final_files(r"C:\x\강의.mp4", work)
chk([p.name for p, _c in ff] == ["강의.srt", "강의.ko.srt", "강의.ja.srt"], "A 최종 → .srt·.<언어>.srt", str([p.name for p, _c in ff]))

FF = video_io.find_ffmpeg()
tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_submake_"))
try:
    x = M.excel_out(work, tmp / "a.xlsx", ["자막", "번호", "시작", "끝"])
    from openpyxl import load_workbook
    wb = load_workbook(x)
    sh = wb.active
    head = [c.value for c in sh[1]]
    chk(head[:4] == ["번호", "시작", "끝", "en"] and head[4:] == ["ko", "ja"] and sh.cell(2, 4).value == S1,
        "A 엑셀 저장 — 번호·시작·끝·원문·번역 열", str(head))
    sh.cell(1, 7, "fr")
    sh.cell(2, 7, "Bienvenue.")
    sh.cell(3, 7, "Aujourd'hui nous voyons les salles.")
    wb.save(x)
    got = M.excel_in(x)
    lg = M.excel_langs_for(work, got)
    chk(got["order"] == ["ko", "ja", "fr"] and lg["fr"] == ["Bienvenue.", "Aujourd'hui nous voyons les salles."], "A 엑셀 불러오기 — 오른쪽 열을 언어로", str(lg))
    w2 = M.work_from_excel(got)
    chk(len(w2["sentences"]) == 2 and w2["lang"] == "en" and w2["sentences"][0]["a"] == 500, "A 1차가 없으면 엑셀 시작·끝·원문으로", str(w2["sentences"][:1]))
    V0 = tmp / "v.mp4"
    M.save_work(V0, work)
    back = M.load_work(V0)
    chk(back is not None and back["langs"] == work["langs"] and len(back["final"]) == len(work["final"])
        and (tmp / "v.subwork.json").is_file() and not any(p.name.startswith("~") for p in tmp.iterdir()), "A subwork 저장·읽기(임시 파일 없음)")
    (tmp / "v.subwork.json").unlink()                     # 숨은 파일 — 그 위에 바로 쓰기(open 'w')는 Windows 가 거절한다
    (tmp / "v.subwork.json").write_text('{"version": 99, "sentences": []}', encoding="utf-8")
    from viewer import settings_store as _SS
    _logged, _real_log = [], _SS._log_error
    _SS._log_error = lambda text: _logged.append(text)
    M._NEWER_LOGGED.clear()
    try:
        chk(M.readonly(M.load_work(V0)) == "newer", "A 더 새 판 subwork 는 읽기만(261211-145 C2 — 종전 None 이면 새 1차가 덮어씀)")
        M.load_work(V0)
        M._peek_version(M.work_path(V0))
    finally:
        _SS._log_error = _real_log
    chk(len(_logged) == 1 and "[subwork] newer version" in _logged[0] and "subwork.json" not in _logged[0],
        "A 더 새 판은 error.log 에 한 줄(한 번만·이름 없이 — 261211-150 C3, 릴리스 SOT §2.4 ③)", str(_logged))
    if not FF:
        print("SKIP - ffmpeg.exe 없음 — 장면·B·C·D")
        raise SystemExit
    V = tmp / "강의 녹화.mp4"
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=4",
                    "-f", "lavfi", "-i", "color=c=blue:size=320x180:rate=25:duration=3",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]",
                    "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", str(V)],
                   capture_output=True, creationflags=0x08000000 if os.name == "nt" else 0, timeout=120)
    scenes = M.scene_cuts(str(V))
    chk(any(3800 <= s <= 4200 for s in scenes) and len(scenes) <= 3, "A 장면 바뀜 감지(4초)", str(scenes))

    # B — 창
    from viewer.app import MainWindow
    from viewer import video_submake_ui as UI
    from viewer.study import offline_mt as MT
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1100, 760); mw.show(); pump(timeout=0.5)
    mw._photo_prefs()["video_muted"] = True
    w = M.new_work("en", A.sentences(WORDS), scenes=[4000])
    dlg = UI.SubMakeDialog(mw, str(V), w, 7.0)
    dlg.show(); pump(timeout=0.5)
    btn = lambda n: dlg.findChild(QPushButton, n)
    chk(dlg.table.columnCount() == 3 and len(dlg.cues) == 2 and dlg.cues[1][2] == S2, "B 1차 — 문장 두 줄(시작·끝·원문)", str(dlg.cues))
    # 261211-171(§4.22): 단계 창 — 1차가 있고 나누기 전이면 ② 원문 전체 자막으로 열린다
    chk(dlg.step == UI.S_SENT and dlg.steps.currentRow() == UI.S_SENT and dlg.steps.count() == 4, "B 처음은 ② 원문 전체 자막(단계 넷)")

    def step(k):
        it = dlg.steps.item(k)
        QTest.mouseClick(dlg.steps.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, dlg.steps.visualItemRect(it).center())
        pump(lambda: dlg.step == k, 2)
    real = (MT.engine_importable, MT.model_ready, M.translate, QMessageBox.question, QMessageBox.information)
    asked, infos = [], []
    MT.engine_importable = lambda: True
    MT.model_ready = lambda pair, d=None: True
    M.translate = lambda texts, pair, progress=None: ["번역 %d 하나 둘 셋 넷." % (k + 1) for k in range(len(texts))] if pair == "en-ko" else None
    QMessageBox.question = lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Yes)[1]
    QMessageBox.information = lambda *a, **k: infos.append(a[2] if len(a) > 2 else "")
    try:
        dlg._asked_tr = True                      # ③ 처음 물음은 새 검사(test_video_subwork_261218)가 본다
        step(UI.S_LANG)
        QTest.mouseClick(btn("subMakeAddLang"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
        chk(dlg.table.columnCount() == 4 and dlg.table.horizontalHeaderItem(3).text() == "ko" and dlg.cues[1][3] == "번역 2 하나 둘 셋 넷.",
            "B [번역 추가] → 'ko' 열(1차 문장을 통째로)", str(dlg.cues))
        QTest.mouseClick(btn("subWorkNext"), Qt.MouseButton.LeftButton); pump(lambda: dlg.step == UI.S_FINAL, 2)
        QTest.mouseClick(btn("subMakeSplit"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
        chk(dlg.stage == "final" and dlg.step == UI.S_FINAL and len(dlg.cues) >= 3, "B [최종 자막으로 나누기] → ④ 나누기·적용", str(dlg.cues))
        chk(any(3800 <= c[0] <= 4300 for c in dlg.cues) and all(c[3].strip() for c in dlg.cues),
            "B 장면 자리에서 끊기고 번역 열도 같은 줄에", str([(c[0], c[3]) for c in dlg.cues]))
        n_final = len(dlg.cues)
        x2 = tmp / "밖에서.xlsx"
        dlg._ask_save_path = lambda default: str(x2)
        step(UI.S_SENT)
        QTest.mouseClick(btn("subMakeExcelOut"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
        chk(x2.is_file(), "B [엑셀로 저장]")
        wb = load_workbook(x2)
        sh = wb.active
        sh.cell(1, 6, "fr")
        sh.cell(2, 6, "Bienvenue à la nouvelle bibliothèque.")
        sh.cell(3, 6, "Aujourd'hui nous regardons les salles de lecture et les espaces d'étude.")
        wb.save(x2)
        dlg._ask_open_path = lambda: str(x2)
        QTest.mouseClick(btn("subMakeExcelIn"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
        chk(dlg.step == UI.S_LANG and dlg.table.columnCount() == 5 and dlg.table.horizontalHeaderItem(4).text() == "fr" and len(dlg.cues) == 2
            and dlg.cues[0][4] == "Bienvenue à la nouvelle bibliothèque.", "B [엑셀·CSV 받기] → 'fr' 열 · 곧바로 ③ 추가 언어", str(dlg.cues))
        step(UI.S_FINAL)
        chk(dlg.stage == "final" and len(dlg.cues) == n_final and all(c[4].strip() for c in dlg.cues),
            "B ④ — 나눈 것 그대로 · 'fr' 열이 최종에도 나눠 들어감", str([c[4] for c in dlg.cues]))
        dlg.set_checked([1, 2]); pump(timeout=0.1)
        before = [c[3] for c in dlg.cues[1:3]]
        QTest.mouseClick(btn("subEditMerge"), Qt.MouseButton.LeftButton); pump(timeout=0.3)
        chk(len(dlg.cues) == n_final - 1 and dlg.cues[1][3] == " ".join(before), "B 최종에서 합치기 — 모든 언어 열이 함께", str(dlg.cues[1]))
        (tmp / "강의 녹화.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\n옛것\n\n", encoding="utf-8")
        asked.clear()
        QTest.mouseClick(btn("subEditSave"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
        names = sorted(p.name for p in tmp.iterdir() if p.name.startswith("강의 녹화"))
        chk(names == ["강의 녹화.fr.srt", "강의 녹화.ko.srt", "강의 녹화.mp4", "강의 녹화.srt", "강의 녹화.subwork.json"], "B 저장 — .srt·언어별 .srt·subwork", str(names))
        chk(len(asked) == 1 and "강의 녹화.srt" in asked[0], "B 있던 자막 파일은 덮어쓸지 한 번 묻기", str(asked))
        chk(len(video_io.read_subs(tmp / "강의 녹화.ko.srt")) == n_final - 1 and video_io.read_subs(tmp / "강의 녹화.srt")[0][2] == S1,
            "B 저장한 자막 = 최종 줄")
        asked.clear()
        QTest.mouseClick(btn("subEditSave"), Qt.MouseButton.LeftButton); pump(timeout=0.5)
        chk(not asked and not dlg._dirty, "B 이 창이 쓴 파일은 다시 저장할 때 묻지 않음", str(asked))
        dlg.reject(); pump(timeout=0.3)
        chk(not dlg.isVisible(), "B 닫기")
        back = UI.work_for(str(V))
        chk(back["final"] is not None and M.codes(back) == ["ko", "fr"] and len(back["sentences"]) == 2, "B 다시 열면 1차·최종·언어 그대로")
        # 내장 번역 없는 언어
        wj = M.new_work("ja", [W("こんにちは。", 0)])
        dj = UI.SubMakeDialog(mw, str(V), wj, 7.0)
        dj.show(); pump(timeout=0.3)
        infos.clear()
        dj.go_step(UI.S_LANG); pump(timeout=0.2)
        QTest.mouseClick(dj.findChild(QPushButton, "subMakeAddLang"), Qt.MouseButton.LeftButton); pump(timeout=0.3)
        chk(dj.table.columnCount() == 3 and infos and "엑셀" in infos[0], "B 내장 번역이 없는 언어 → 엑셀로 밖에서 번역 안내", str(infos))
        dj.reject(); pump(timeout=0.2)
    finally:
        MT.engine_importable, MT.model_ready, M.translate, QMessageBox.question, QMessageBox.information = real

    # C — 음성 인식 길(인식만 가짜) — 261211-171: 창의 ① 단계 [음성 인식 시작] → `video_edit.asr_work`(배경) → ② 로
    from viewer import video_edit as VE, video_fetch as VF

    def fake_tr(src, lang="", progress=None, duration_s=0.0, rec=None, words_out=None):
        if words_out is not None:
            words_out.extend(WORDS)
        return A.build_cues(WORDS)
    real2 = (A.model_ready, A.engine_importable, A.transcribe, VF.ensure_local)
    A.model_ready = lambda d=None: True
    A.engine_importable = lambda: True
    A.transcribe = fake_tr
    VF.ensure_local = lambda *a, **k: True
    (tmp / "강의 녹화.subwork.json").unlink()
    try:
        dc = UI.SubMakeDialog(mw, str(V), M.new_work(""), 7.0)
        dc.show(); pump(timeout=0.3)
        chk(dc.step == UI.S_ASR and not dc.editor.isVisible(), "C 1차가 없으면 ① 영상 음성 인식으로 열림")
        dc.chk_terms.setChecked(False)
        dc.cmb_lang.setCurrentIndex(dc.cmb_lang.findData("en"))
        QTest.mouseClick(dc.findChild(QPushButton, "subWorkAsrRun"), Qt.MouseButton.LeftButton)
        pump(lambda: dc.step == UI.S_SENT, 10)
        gw = dc.work
        chk(dc.step == UI.S_SENT and [s_["text"] for s_ in gw["sentences"]] == [S1, S2] and len(dc.cues) == 2,
            "C 음성 인식 → 1차 = 전체 문장 → ② 로", str(gw.get("sentences", "")[:1]))
        chk(any(3800 <= s_ <= 4200 for s_ in gw["scenes"]), "C 장면 바뀜도 같은 일에서", str(gw.get("scenes")))
        chk((tmp / "강의 녹화.subwork.json").is_file(), "C 1차는 숨은 파일에")
        dc._dirty = False
        dc.reject(); pump(timeout=0.2)
    finally:
        A.model_ready, A.engine_importable, A.transcribe, VF.ensure_local = real2

    # D — CC 메뉴
    pic = mw._photo_prefs()
    pic["view_kind"] = "mixed"
    for kk in ("video_on", "video_autoplay", "video_filter", "video_subs"):
        pic.pop(kk, None)
    mw._photo_apply_view_kind()
    (tmp / "강의 녹화.subwork.json").unlink()
    for p in tmp.iterdir():
        if p.suffix in (".srt", ".xlsx") or p.name.startswith("v."):
            p.unlink()
    (tmp / "강의 녹화.srt").write_text("1\n00:00:00,500 --> 00:00:01,500\nHello there, this is\n\n"
                                      "2\n00:00:01,600 --> 00:00:02,500\na test. And\n\n"
                                      "3\n00:00:02,600 --> 00:00:03,500\nmore words here.\n\n", encoding="utf-8")
    mw._set_photo_mode(True)
    mw.bookmark_tree.load_folder(tmp)
    pump(timeout=1.0)
    mv = mw.main_view
    mw._photo_open_file(str(V))
    pump(lambda: str(getattr(getattr(mv, "_doc", None), "path", "")) == str(V))
    pb = mv.__dict__.get("_polyvid")
    pump(lambda: pb is not None and pb._side_subs, 5)
    opened = []
    real3 = UI.open_window
    UI.open_window = lambda mw_, src, wk, **k: opened.append(wk)
    try:
        m = pb.subs_menu(pb.bar)
        act = [a for a in m.actions() if a.objectName() == "polyvidSubsWork"]
        chk(bool(act) and act[0].isEnabled() and act[0].text() == "자막 만들기·관리", "D CC 메뉴 '자막 만들기·관리'")
        if act:
            act[0].trigger(); pump(lambda: opened, 3)
    finally:
        UI.open_window = real3
    chk(opened and [s["text"] for s in opened[0]["sentences"]] == ["Hello there, this is a test.", "And more words here."],
        "D 1차 파일이 없으면 지금 자막을 문장으로 이어 연다", str(opened[0]["sentences"] if opened else None))

    # E — 261211-145 C2(더 새 판 1차는 읽기만·덮어쓰지 않음)·C6(1차 읽기는 배경·큰 파일)·C13(숨김 속성)
    import threading
    WP = M.work_path(str(V))
    newer = json.dumps({"version": M.WORK_VERSION + 1, "lang": "en", "sentences": [{"a": 0, "b": 900, "text": "From the future.", "words": []}],
                        "langs": {}, "scenes": [], "final": None, "future_key": [1, 2]}, ensure_ascii=False)
    WP.write_text(newer, encoding="utf-8")
    wn = M.load_work(str(V))
    chk(wn is not None and M.readonly(wn) == "newer" and wn["sentences"][0]["text"] == "From the future.", "E 더 새 판 1차 → 읽기만(내용은 보임)")
    try:
        M.save_work(str(V), M.new_work("en"))
        raised = False
    except M.WorkReadOnly:
        raised = True
    chk(raised and WP.read_text(encoding="utf-8") == newer, "E 이미 있는 더 새 판 파일은 새 1차로도 덮어쓰지 않음(종전: 판 1로 덮어씀)")
    seen, threads = [], []
    real_lw = M.load_work
    M.load_work = lambda v: (threads.append(threading.current_thread() is threading.main_thread()), real_lw(v))[1]
    UI.open_window = lambda mw_, src, wk, **k: seen.append(wk)
    try:
        UI.ui_open(mw, pb); pump(lambda: seen, 5)
    finally:
        UI.open_window, M.load_work = real3, real_lw
    chk(threads == [False], "E CC '자막 만들기·관리' — 1차 파일 읽기는 배경 스레드", str(threads))
    chk(seen and M.readonly(seen[0]) == "newer", "E 그 길로 연 창의 1차도 읽기만")
    infos2 = []
    real_inf = QMessageBox.information
    QMessageBox.information = lambda *a, **k: infos2.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Ok
    try:
        dn = UI.SubMakeDialog(mw, str(V), wn, 7.0)
        dn.show(); pump(timeout=0.3)
        sb = dn.findChild(QPushButton, "subEditSave")
        chk(sb is not None and not sb.isEnabled() and "새 판" in dn.note.text(), "E 창 — 저장 단추 꺼짐·까닭 안내")
        chk(dn.save() is False and WP.read_text(encoding="utf-8") == newer and infos2, "E 저장 길(단축키 등)도 막힘 · 파일 그대로")
        chk(not dn.btn_asr.isEnabled(), "E 읽기만 창은 [음성 인식] 도 꺼짐")
        dn._dirty = False
        dn.reject(); pump(timeout=0.2)
        called = []
        real4 = A.transcribe
        A.transcribe = lambda *a, **k: called.append(1) or []
        try:
            r = VE.asr_work(str(V), "en", 7.0, False, lambda *a: True)
        finally:
            A.transcribe = real4
        chk(not called and r == ("newer", 0) and WP.read_text(encoding="utf-8") == newer,
            "E 음성 인식도 인식 전에 멈춤 · 파일 그대로", str(r))
    finally:
        QMessageBox.information = real_inf
    real_max = M.WORK_MAX_BYTES
    M.WORK_MAX_BYTES = 10
    try:
        chk(M.readonly(M.load_work(str(V))) == "big", "E 너무 큰 1차 파일은 읽지 않고 읽기만")
    finally:
        M.WORK_MAX_BYTES = real_max
    WP.unlink()
    M.save_work(str(V), M.new_work("en", [W("One.", 0)]))
    if os.name == "nt":
        import ctypes
        att = ctypes.windll.kernel32.GetFileAttributesW(str(WP))
        chk(att != -1 and att & 0x02, "E 1차 파일은 숨김 속성", hex(att))
        M.save_work(str(V), M.new_work("en", [W("Two.", 0)]))
        att2 = ctypes.windll.kernel32.GetFileAttributesW(str(WP))
        chk(M.load_work(str(V))["sentences"][0]["text"] == "Two." and att2 & 0x02, "E 숨은 파일 위에 다시 저장 — 바뀌고 숨김 그대로")

    # F — 261211-145 C4: 읽기에서 막혀도 곧바로 취소 · 아무것도 내지 않으면 죽임 · 장면 감지 진행
    from viewer import video_io as VI
    slow = [sys.executable, "-c", "import time; time.sleep(30)"]
    p = subprocess.Popen(slow, stdout=subprocess.PIPE, creationflags=0x08000000 if os.name == "nt" else 0)
    t0 = time.monotonic()
    try:
        list(VI.pipe_items(p, p.stdout, stall_s=0.6))
        stalled = False
    except VI.VideoStalled:
        stalled = True
    p.wait(5)
    chk(stalled and time.monotonic() - t0 < 5 and p.poll() is not None, "F 아무것도 내지 않는 ffmpeg — 멈춤으로 보고 죽임(종전: 끝없이 기다림)",
        "%.1fs" % (time.monotonic() - t0))
    p = subprocess.Popen(slow, stdout=subprocess.PIPE, creationflags=0x08000000 if os.name == "nt" else 0)
    t0 = time.monotonic()
    got = list(VI.pipe_items(p, p.stdout, cancelled=lambda: time.monotonic() - t0 > 0.3, size=4096))
    p.wait(5)
    chk(got == [None] and time.monotonic() - t0 < 3 and p.poll() is not None, "F 읽기에서 기다리는 동안에도 취소 — 곧바로 죽임",
        "%.1fs" % (time.monotonic() - t0))
    seen_p = []
    sc = M.scene_cuts(str(V), lambda d, tot: seen_p.append((d, tot)), 7.0)
    chk(any(3800 <= s <= 4200 for s in sc) and seen_p and max(d for d, _t in seen_p) > 1.0, "F 장면 감지 — 진행(-progress)을 내며 같은 결과",
        str((sc, seen_p[-1:] if seen_p else None)))
    t0 = time.monotonic()
    chk(M.scene_cuts(str(V), lambda d, tot: False, 7.0) is None and time.monotonic() - t0 < 3, "F 장면 감지 취소는 곧바로")
    # 261211-150 C2: 읽는 쪽이 먼저 끝나도(취소·예외) 읽는 스레드가 가득 찬 큐에서 막혀 남지 않고, 예외면 ffmpeg 도 죽인다
    import threading

    class _P:
        killed = False

        def poll(self):
            return 0 if self.killed else None

        def kill(self):
            self.killed = True

    class _Endless:
        def __init__(self, p):
            self.p = p

        def read(self, n):
            return b"" if self.p.killed else b"x" * n

    def pipes():
        return sum(1 for th in threading.enumerate() if th.name == "polyvid-pipe" and th.is_alive())
    before = pipes()
    p1, k = _P(), [0]
    for b in VI.pipe_items(p1, _Endless(p1), cancelled=lambda: k[0] >= 1, size=1 << 16):
        k[0] += 1
        time.sleep(0.3)
    p2 = _P()
    try:
        for b in VI.pipe_items(p2, _Endless(p2), size=1 << 16):
            time.sleep(0.3)
            raise RuntimeError("일이 깨짐")
    except RuntimeError:
        pass
    deadline = time.monotonic() + 3
    while pipes() > before and time.monotonic() < deadline:
        time.sleep(0.1)
    chk(pipes() == before and p2.killed, "F 취소·예외 뒤 읽는 스레드가 남지 않고 ffmpeg 도 죽임(종전: 큐에서 영원히 막힘)", "%d %s" % (pipes() - before, p2.killed))
    mw._set_photo_mode(False)
    mw.close()
except SystemExit:
    pass
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
