# -*- coding: utf-8 -*-
"""261211-41(영상·음성 SOT §1.17): 읽기 저장 창 — 읽을 글·범위·나누기·음성을 한 창에서.

사용자 지시: "읽기 저장 아이콘을 클릭시 창을 띄워 원문/번역문의 읽기 저장, 전체, 일부 페이지 범위 선택, 책갈피 중 일부 선택,
저장 음성 모드 등의 선택이 가능하도록 수정". 결정: 범위 셋 + 나누기 따로 · 원문·번역문·원문+번역문 · 엔진·목소리·빠르기 ·
고른 값 기억(쪽 범위·책갈피는 빼고).

실제 MainWindow 의 mp3 단추(btn_main_mp3) → 실제 창(exec) → 창 칸을 바꾸고 [저장…] → 실제 일꾼(StudyMp3Worker, 배경)으로 본다.
합성만 가짜(소리 장치·모델 없이 — 넘어온 문장을 적는다), 번역은 가짜 엔진(모델 없이 '[T]' 를 붙인다).
  A 단추를 누르면 읽기 저장 창 — 읽을 글 셋·범위 셋·책갈피 트리(5개)·나누기 단계(1·2)·엔진·목소리·빠르기
  B 쪽 범위 2-3 + 1단계마다 → 파일 하나 '01_Ch1', 2·3쪽 문장만
  C 틀린 쪽 범위는 창이 닫히지 않고 창 안에 알림
  D 책갈피 고르기(S1.2 + Ch2 — 부모를 체크하면 자식도) + 한 파일로 → 파일 하나(PDF 이름), 3~6쪽 문장
  E 고른 빠르기·목소리가 일꾼으로 가고 읽기 설정(read_aloud.rate·tts_voice)은 그대로
  F 설정 mp3_save 에 읽을 글·나누기·음성이 남고 범위는 남지 않는다, 다시 열면 그 값(범위는 문서 전체)
  G 원문+번역문 = 문장마다 원문 뒤 번역, 번역문 = 번역만, 번역은 배경 스레드에서
수정 전 코드로 17항목 실패(E 의 '읽기 설정은 그대로' 는 지킴 검사)."""
import os, sys, tempfile, time, threading

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "test")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from PyQt6.QtWidgets import QApplication, QFileDialog
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer, Qt
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_mp3_dialog_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "검사", dialogs=False, echo=False)   # 이 창은 실제로 띄워 칸을 만진다
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


root = tempfile.mkdtemp(prefix="polypdf_mp3dlg_")
src = os.path.join(root, "book.pdf")
d = fitz.open()
for i in range(6):
    d.new_page(width=595, height=842).insert_text((72, 110), "Page %d sentence is here for reading." % (i + 1), fontsize=12)
d.set_toc([[1, "Ch1", 1], [2, "S1.1", 1], [2, "S1.2", 3], [1, "Ch2", 4], [2, "S2.1", 5]])
d.save(src); d.close()
out_parent = os.path.join(root, "out")
os.makedirs(out_parent)

from viewer.study import mp3_export
SAVED = []


def fake_synth(segs, mp3, **k):
    SAVED.append((os.path.basename(mp3), [s for s, _l in segs]))
    with open(mp3, "wb") as f:
        f.write(b"ID3")
    return mp3


mp3_export.synth_to_mp3 = fake_synth
mp3_export._make_voice = lambda rate, hidden=(): (None, {})
mp3_export._find_voice = lambda voice, name: None
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: out_parent)

import test_fixtures as _fx
_fx.tts_sapi_only()
from viewer import workers as W
WORKER_ARGS = []
_init = W.StudyMp3Worker.__init__


def _rec_init(self, jobs, rate=0, voice_name=None, **k):
    WORKER_ARGS.append({"rate": rate, "voice_name": voice_name, "tts_cfg": dict(k.get("tts_cfg") or {}),
                        "collect": dict(k.get("collect") or {})})
    _init(self, jobs, rate=rate, voice_name=voice_name, **k)


W.StudyMp3Worker.__init__ = _rec_init

from viewer.app import MainWindow
from viewer.history import HistoryItem
mw = MainWindow(); mw.resize(1600, 1000); mw.show(); app.processEvents()
mw._load_main(HistoryItem(src, 0, "", "bookmark")); QTest.qWait(600)
_fx.wait_main_open()
mw._study_get_tts().voice_names = lambda: ["Voice A", "Voice B"]
rate0 = mw.read_aloud.rate
tts0 = dict(mw._prefs.get("tts_voice") or {})
mw._prefs.pop("mp3_save", None)

try:
    from viewer.widgets.mp3_save_dialog import Mp3SaveDialog
except Exception:
    Mp3SaveDialog = None


def run(setup, wait=True):
    """mp3 단추를 누르고, 뜬 읽기 저장 창에 setup(dlg) — 저장이면 일꾼 끝까지 기다린다. 창을 못 찾으면 None."""
    got = {"dlg": None}

    def _do(tries=[0]):
        dlg = QApplication.activeModalWidget()
        if Mp3SaveDialog is None or not isinstance(dlg, Mp3SaveDialog):
            tries[0] += 1
            if tries[0] < 40:
                QTimer.singleShot(50, _do)
            elif dlg is not None:
                dlg.close()
            return
        got["dlg"] = dlg
        got["info"] = setup(dlg)
    n0 = len(SAVED)
    QTimer.singleShot(50, _do)
    mw.btn_main_mp3.click()
    if wait and got["dlg"] is not None:
        for _ in range(200):
            if len(SAVED) > n0 and not mw._study_threads:
                break
            QTest.qWait(50)
        QTest.qWait(150)
    return got


def save(dlg):
    dlg.btn_save.click()


# ---- A ----
def _look(dlg):
    info = {"src": [rb.text() for rb in dlg._src_btns.values()], "all": dlg.rb_all.isChecked(),
            "marks": len(dlg._items), "levels": [dlg.cb_level.itemText(i) for i in range(dlg.cb_level.count())],
            "voices": [dlg.cb_voice.itemText(i) for i in range(dlg.cb_voice.count())],
            "rates": dlg.cb_rate.count(), "title": dlg.windowTitle()}
    dlg.reject()
    return info


g = run(_look, wait=False)
inf = g.get("info") or {}
chk(g["dlg"] is not None and inf.get("title") == "읽기 저장", "A mp3 단추를 누르면 읽기 저장 창", inf)
chk(inf.get("src") == ["원문", "번역문", "원문+번역문"] and inf.get("all"), "A 읽을 글 셋·범위 처음은 문서 전체", inf)
chk(inf.get("marks") == 5 and inf.get("levels") == ["1단계", "2단계"], "A 책갈피 트리 5개·나누기 단계 1·2", inf)
chk(inf.get("voices") == ["자동(언어별)", "Voice A", "Voice B"] and inf.get("rates") == 4, "A 목소리·빠르기 칸", inf)


# ---- B ----
def _b(dlg):
    dlg.rb_range.setChecked(True); dlg.ed_range.setText("2-3")
    dlg.cb_level.setCurrentIndex(0); dlg.rb_split.setChecked(True)
    save(dlg)


SAVED.clear()
run(_b)
names = [n for n, _ in SAVED]
sents = [s for _n, ss in SAVED for s in ss]
chk(names == ["01_Ch1.mp3"], "B 쪽 범위 2-3 + 1단계마다 → '01_Ch1' 하나", names)
chk(any("Page 2 " in s for s in sents) and any("Page 3 " in s for s in sents)
    and not any(("Page %d " % k) in s for s in sents for k in (1, 4, 5, 6)), "B 2·3쪽 문장만", sents)


# ---- C ----
def _c(dlg):
    dlg.rb_range.setChecked(True); dlg.ed_range.setText("9-12")
    save(dlg)
    QTest.qWait(50)
    info = {"vis": dlg.isVisible(), "err": dlg.lbl_err.text()}
    dlg.reject()
    return info


SAVED.clear()
g = run(_c, wait=False)
inf = g.get("info") or {}
chk(inf.get("vis") is True and "1~6" in (inf.get("err") or "") and not SAVED, "C 틀린 쪽 범위는 창이 닫히지 않고 알림", inf)


# ---- D·E ----
def _d(dlg):
    by = {it.text(0): it for it in dlg._items}
    by["S1.2"].setCheckState(0, Qt.CheckState.Checked)
    by["Ch2"].setCheckState(0, Qt.CheckState.Checked)
    child = by["S2.1"].checkState(0) == Qt.CheckState.Checked
    dlg.rb_one.setChecked(True)
    dlg.cb_rate.setCurrentIndex(dlg.cb_rate.findData(4))
    dlg.cb_voice.setCurrentIndex(dlg.cb_voice.findData("Voice B"))
    save(dlg)
    return {"child": child, "marks": dlg.rb_marks.isChecked()}


SAVED.clear(); WORKER_ARGS.clear()
g = run(_d)
inf = g.get("info") or {}
names = [n for n, _ in SAVED]
sents = [s for _n, ss in SAVED for s in ss]
chk(inf.get("child") and inf.get("marks"), "D 부모 책갈피를 체크하면 자식도 체크·범위는 책갈피 고르기", inf)
chk(names == ["book.mp3"], "D 한 파일로 → PDF 이름 파일 하나", names)
chk(all(any(("Page %d " % k) in s for s in sents) for k in (3, 4, 5, 6))
    and not any(("Page %d " % k) in s for s in sents for k in (1, 2)), "D 고른 책갈피 쪽(3~6쪽) 문장만", sents)
wa = WORKER_ARGS[-1] if WORKER_ARGS else {}
chk(wa.get("rate") == 4 and wa.get("voice_name") == "Voice B" and wa.get("tts_cfg", {}).get("neural") is False,
    "E 고른 빠르기·목소리·엔진이 일꾼으로", {k: wa.get(k) for k in ("rate", "voice_name")})
chk(mw.read_aloud.rate == rate0 and dict(mw._prefs.get("tts_voice") or {}) == tts0, "E 읽기 설정은 그대로",
    (mw.read_aloud.rate, rate0))

# ---- F ----
memo = dict(mw._prefs.get("mp3_save") or {})
chk(memo.get("split") == 0 and memo.get("rate") == 4 and memo.get("voice") == "Voice B" and memo.get("source") == "원문"
    and "pages" not in memo, "F 설정 mp3_save 에 나누기·음성이 남고 범위는 남지 않는다", memo)


def _f(dlg):
    info = {"all": dlg.rb_all.isChecked(), "one": dlg.rb_one.isChecked(), "rate": dlg.cb_rate.currentData(),
            "voice": dlg.cb_voice.currentData()}
    dlg.reject()
    return info


g = run(_f, wait=False)
inf = g.get("info") or {}
chk(inf.get("all") and inf.get("one") and inf.get("rate") == 4 and inf.get("voice") == "Voice B",
    "F 다시 열면 지난 값(범위는 문서 전체)", inf)

# ---- G ---- 가짜 번역 엔진(모델 없이)
from viewer.study import offline_mt as mt
import viewer.text_word as _tw
TR_THREADS = []


class FakeEngine:
    memory = None
    remember = True

    def translate_text(self, text, pair, terms=()):
        TR_THREADS.append(threading.current_thread() is threading.main_thread())
        return "[T] " + text

    def unload(self):
        pass


mt.Engine = FakeEngine
mt.engine_importable = lambda: True
mt.model_ready = lambda pair, d=None: True
_tw.dict_terms = lambda: []


def _g(source):
    def f(dlg):
        dlg._src_btns[source].setChecked(True)
        dlg.rb_range.setChecked(True); dlg.ed_range.setText("4")
        save(dlg)
    return f


SAVED.clear()
run(_g("원문+번역문"))
s_both = [s for _n, ss in SAVED for s in ss]
i4 = next((i for i, s in enumerate(s_both) if s.startswith("Page 4 ")), None)
chk(i4 is not None and i4 + 1 < len(s_both) and s_both[i4 + 1] == "[T] " + s_both[i4], "G 원문+번역문 = 원문 뒤 그 번역", s_both)
SAVED.clear()
run(_g("번역문"))
s_tr = [s for _n, ss in SAVED for s in ss]
chk(s_tr and all(s.startswith("[T] ") for s in s_tr) and any("Page 4 " in s for s in s_tr), "G 번역문 = 번역만", s_tr)
chk(TR_THREADS and not any(TR_THREADS), "G 번역은 배경 스레드에서", (len(TR_THREADS), sum(TR_THREADS)))
chk(WORKER_ARGS and WORKER_ARGS[-1]["collect"].get("source") == "번역문", "G 일꾼에 읽을 글이 간다",
    WORKER_ARGS[-1]["collect"].get("source") if WORKER_ARGS else None)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
