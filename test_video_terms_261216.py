# -*- coding: utf-8 -*-
"""음성 인식 자막을 단어장 용어로 고치기 (동영상 보기 SOT §4.18, 261211-127 사용자 지시·결정).

A. 맞추기 — 한 글자 다른 말을 용어로(띄어 쓴 용어·조사 그대로) · 그 자체로 사전에 있는 말은 그대로 · 낱말 중간은 안 건드림 ·
   두 글자는 내 단어장만 · 영어 철자 하나 차이 · 고친 낱말 뽑기(조사 떼기)
B. 실제 dict.db(검사 모드 설정 폴더) — 내 단어장 + 전문 용어집만 쓰고 일반 사전은 안 씀 · 자막 만들기가 고쳐 쓰고 알림 ·
   창의 '단어장 용어로 고치기' 끔이면 그대로
C. 편집 창 '용어로 고치기'(되돌리기 됨) · 저장 때 고친 말을 내 단어장에 넣을지 묻고 넣으면 다음부터 쓰임
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_video_terms_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "자막 용어", echo=False)   # 검사 작성 SOT §14.7.2 의 6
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


from viewer import video_terms as T

# A
known = {"안정성", "교양"}
tm = T.Terms([("아스팔트 포장", False), ("안전성", False), ("교량", True), ("콘크리트", False), ("포장", False)],
             ["Superpave"], lambda w: w in known)
chk(T.fix_text("아스팔트 포진을 깔고", tm) == ("아스팔트 포장을 깔고", [("아스팔트 포진", "아스팔트 포장")]), "A 띄어 쓴 용어·조사 그대로")
chk(T.fix_text("콘크리드가 굳으면", tm)[0] == "콘크리트가 굳으면", "A 한 글자 다른 말 → 용어")
chk(T.fix_text("안정성 검토", tm)[0] == "안정성 검토", "A 그 자체로 사전에 있는 말은 그대로(헛고침 막기)")
chk(T.fix_text("교령 위", tm)[0] == "교량 위" and T.fix_text("교양 강좌", tm)[0] == "교양 강좌", "A 두 글자 — 내 단어장 용어·있는 말은 그대로")
chk(T.fix_text("포진", tm)[0] == "포진", "A 두 글자 — 전문 용어집 용어는 쓰지 않음")
chk(T.fix_text("우리콘크리드", tm)[0] == "우리콘크리드", "A 낱말 중간은 안 건드림")
chk(T.fix_text("the superpeve mix", tm)[0] == "the Superpave mix", "A 영어 철자 하나 차이")
chk(T.fix_text("아스팔트 포장", tm) == ("아스팔트 포장", []), "A 맞는 말은 그대로")
chk(T.changed_words([(0, 1, "교령을 건너 콘크리드")], [(0, 1, "교량을 건너 콘크리트")]) == [("교령", "교량"), ("콘크리드", "콘크리트")],
    "A 고친 낱말 뽑기(뒤에 같이 붙은 조사는 뗌)", str(T.changed_words([(0, 1, "교령을 건너 콘크리드")], [(0, 1, "교량을 건너 콘크리트")])))

tmp = Path(tempfile.mkdtemp(prefix="polypdf_video_terms_"))
try:
    from viewer.study.dict_store import DictStore
    ds = DictStore()
    chk("Temp" in str(ds.db_path) or "qttest" in str(ds.db_path).lower() or "test" in str(ds.db_path).lower(),
        "B 검사 모드 dict.db(실제 단어장 아님)", str(ds.db_path))
    ds.add_source("t_road", "검사 도로 용어집", kind="base", is_termbase=True)
    ds.add_entry(source_id="t_road", term_ko="아스팔트 포장", term_en="asphalt pavement")
    ds.add_source("t_general", "검사 일반 사전", kind="base", is_termbase=False)
    ds.add_entry(source_id="t_general", term_ko="가나다라마", term_en="general")
    ds.add_entry(term_ko="교량")
    ds.close()
    lt = T.load_terms()
    chk("아스팔트포장" in lt.ko_set and "교량" in lt.ko_set and "가나다라마" not in lt.ko_set, "B 내 단어장 + 전문 용어집만", str(sorted(lt.ko_set)))
    chk(T.fix_text("가나다라바 아스팔트 포진", lt)[0] == "가나다라바 아스팔트 포장", "B 실제 사전으로 고침")
    lt.close()

    # 자막 만들기 경로(인식은 가짜, 그 밖은 실제)
    from viewer import video_asr as A
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    V = tmp / "현장.mp4"
    V.write_bytes(b"\0" * 100)
    from viewer import video_submake_ui as UI
    real = (A.model_ready, A.engine_importable, A.transcribe)
    A.model_ready = lambda d=None: True
    A.engine_importable = lambda: True
    A.transcribe = lambda src, lang="", progress=None, duration_s=0.0, rec=None, words_out=None: [(500, 2000, "아스팔트 포진을 깔았다."), (2000, 3000, "교령 위다.")]

    def make(terms_on):                          # 261211-171: 자막 만들기·관리 창 ① [음성 인식 시작](용어로 고치기 칸) → 나누기 → 저장
        from viewer import video_submake as SM
        dlg = UI.SubMakeDialog(mw, str(V), SM.new_work(""), 3.0)
        try:
            dlg.cmb_lang.setCurrentIndex(dlg.cmb_lang.findData("ko"))
            dlg.chk_terms.setChecked(terms_on)
            dlg.run_asr()
            res = dlg.lbl_asr_result.text()
            dlg.make_final()
            dlg.save()
        finally:
            dlg.release()
            dlg.deleteLater()
        return res
    import viewer.video_fetch as VF
    real_el, real_q = VF.ensure_local, QMessageBox.question
    try:
        VF.ensure_local = lambda *a, **k: True
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
        mw._photo_prefs()["video_asr_terms"] = False
        res = make(True); pump(timeout=0.3)
        from viewer import video_io
        got = [c[2] for c in video_io.read_subs(tmp / "현장.srt")]
        chk(got == ["아스팔트 포장을 깔았다.", "교량 위다."], "B 자막 만들기가 용어로 고쳐 씀(1차 문장에서)", str(got))
        chk("2곳" in res, "B 고친 곳 수를 알림", res)
        chk(mw._photo_prefs().get("video_asr_terms") is True, "B 용어로 고치기 칸은 기억(video_asr_terms)")
        make(False); pump(timeout=0.3)
        got = [c[2] for c in video_io.read_subs(tmp / "현장.srt")]
        chk(got == ["아스팔트 포진을 깔았다.", "교령 위다."], "B 끔이면 그대로", str(got))
    finally:
        A.model_ready, A.engine_importable, A.transcribe = real
        VF.ensure_local, QMessageBox.question = real_el, real_q

    # C — 편집 창
    from viewer import video_subedit as SE
    S = tmp / "현장.srt"
    dlg = SE.SubEditDialog(mw, str(V), str(S), video_io.read_subs(S), 4.0)
    dlg.show(); pump(timeout=0.3)
    n = dlg.fix_terms(ask=False)
    chk(n == 2 and dlg.cues[0][2] == "아스팔트 포장을 깔았다.", "C '용어로 고치기'", str(dlg.cues))
    dlg.undo()
    chk(dlg.cues[0][2] == "아스팔트 포진을 깔았다.", "C 되돌리기 됨")
    dlg._commit_text(1, "교량 위 콘크리트")      # 261211-131: 고치기는 표의 내용 칸(칸이 확정하면 이 길)
    dlg._commit_text(0, "아스팔트 포진을 깔고 새말임")
    dlg._apply([(500, 2000, "아스팔트 포진을 깔고 슈퍼페이브"), (2000, 3000, "교령 위")], 0)
    dlg._base = [(500, 2000, "아스팔트 포진을 깔고 수퍼패이브"), (2000, 3000, "교령 위")]
    asked = []
    real_q = QMessageBox.question
    QMessageBox.question = lambda *a, **k: (asked.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Yes)[1]
    import threading
    from viewer.study import dict_store as _DS
    opened_on = []
    real_init = _DS.DictStore.__init__

    def spy_init(self, *a, **k):
        opened_on.append(threading.current_thread() is threading.main_thread())
        return real_init(self, *a, **k)
    _DS.DictStore.__init__ = spy_init
    try:
        dlg.save()
    finally:
        QMessageBox.question = real_q
        _DS.DictStore.__init__ = real_init
    chk(asked and "수퍼패이브 → 슈퍼페이브" in asked[0], "C 저장 때 고친 말을 내 단어장에 넣을지 묻기", str(asked))
    chk(opened_on and not any(opened_on), "C 단어장 찾기·넣기는 배경 스레드(261211-145 C10 — 종전 메인에서)", str(opened_on))
    ds = DictStore()
    chk(bool(ds.lookup("슈퍼페이브")), "C 넣은 말이 내 단어장에")
    ds.close()
    lt = T.load_terms()
    chk(T.fix_text("수퍼페이브 시험", lt)[0] == "슈퍼페이브 시험", "C 다음부터 그 말로 고침")
    lt.close()
    dlg._dirty = False
    dlg.close(); dlg.deleteLater()
    mw.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
