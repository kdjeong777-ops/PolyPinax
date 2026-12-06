# -*- coding: utf-8 -*-
"""261205-1(사용자 지시) 일괄 OCR — 파일 / 폴더 고르기 — 책갈피창·저장 SOT §4.4.2 B3.

검사가 만든 폴더: a.pdf(스캔 4쪽, 책갈피 없음) · b.pdf(스캔 4쪽, 책갈피 'Keep me' 하나) · sub/c.pdf(스캔 2쪽, 책갈피 없음).
  A  `_action_batch_ocr` 가 먼저 대상 창 — 기본 '현재 파일', '책갈피도 모두 새로 만들기' 는 끔, 폴더 칸은 파일일 때 꺼짐.
     [폴더] 를 마우스로 누르면 두 체크가 켜지고 폴더는 그 파일의 폴더
  B  [시작] → 배경에서 세고 '정말 진행할까요?' — PDF 3개·10쪽·대략 시간, 기본 `아니요`. `아니요` 면 아무것도 하지 않는다
  C  `예` → 파일마다 OCR·단어장 확정, 책갈피 없는 a·c 는 책갈피를 써서 저장, b 는 책갈피 그대로, 끝 집계 한 번, 남은 목록 지움
  D  '책갈피도 모두 새로 만들기' 를 켜면 b 의 책갈피도 새로 만든다
**수정 전 코드로 실패**(대상 창이 없다).
"""
import os, sys, tempfile, time, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("POLYPDF_PROFILE", "ptest261205")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, Qt
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox
from PyQt6.QtTest import QTest

QStandardPaths.setTestModeEnabled(True)
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, "" if c else extra)
    if not c:
        fails.append(m)


app = QApplication.instance() or QApplication(sys.argv)
import modal_guard
guard = modal_guard.install(label=lambda: "일괄 OCR 폴더", echo=False)
infos, asks = [], []
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else ""))
QMessageBox.warning = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else ""))
answer = {"v": QMessageBox.StandardButton.No}


def _question(*a, **k):
    asks.append({"title": a[1] if len(a) > 1 else "", "text": a[2] if len(a) > 2 else "",
                 "default": a[4] if len(a) > 4 else k.get("defaultButton")})
    return answer["v"]
QMessageBox.question = staticmethod(_question)

root = Path(tempfile.mkdtemp(prefix="polypdf_batch261205_"))
from viewer.study import study_store as ss
ss.enable_pending(True, root / "pend" / "study_pending_test.db")
import test_fixtures as _fx
folder = root / "docs"
(folder / "sub").mkdir(parents=True)


def _scan(dst, n, toc=None):
    s = fitz.open(_fx.scanned_pdf())
    d = fitz.open()
    d.insert_pdf(s, from_page=0, to_page=n - 1)
    if toc:
        d.set_toc(toc)
    d.save(str(dst))
    d.close()
    s.close()


A, B, C = folder / "a.pdf", folder / "b.pdf", folder / "sub" / "c.pdf"
_scan(A, 4)
_scan(B, 4, [[1, "Keep me", 1]])
_scan(C, 2)


def toc_of(p):
    d = fitz.open(str(p))
    try:
        return d.get_toc()
    finally:
        d.close()


try:
    from viewer.widgets import batch_ocr_target as _bot
except ImportError as e:
    _bot = None
    chk(False, "A 대상 창 모듈이 있다", str(e))

from viewer.app import MainWindow
from viewer.history import HistoryItem
mw = MainWindow(); mw.show(); app.processEvents()
for _k in ("rate_ocr", "rate_text", "sub"):               # 시험 프로필에 남은 지난 실행 값 — C6 이 이번 실행을 보게
    (mw._prefs.get("ocr_folder") or {}).pop(_k, None)
from viewer import folder_batch as _fb0
_fb0.clear(mw, "batch_ocr")
mw._load_main(HistoryItem(str(A), 0, "", "bookmark")); app.processEvents(); QTest.qWait(300)
_fx.wait_main_open()

seen = []
plan = {"steps": []}
if _bot is not None:
    def _exec(self):
        self.show(); app.processEvents()
        seen.append({"file": self.rb_file.isChecked(), "renew": self.chk_renew.isChecked(),
                     "sub_en": self.chk_sub.isEnabled(), "renew_en": self.chk_renew.isEnabled()})
        for step in plan["steps"]:
            step(self); app.processEvents()
        return self.result()
    _bot.BatchOcrTargetDialog.exec = _exec


def click(w):
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=w.rect().center())


def click_folder(d):
    click(d.rb_folder)
    seen.append({"after_folder": True, "sub_en": d.chk_sub.isEnabled(), "renew_en": d.chk_renew.isEnabled(),
                 "renew": d.chk_renew.isChecked(), "lbl": d.lbl_folder.text()})


def click_renew(d):
    click(d.chk_renew)


def click_ok(d):
    click(d.buttons.button(QDialogButtonBox.StandardButton.Ok))


def wait_jobs(limit=120):
    t0 = time.time()
    while time.time() - t0 < limit:
        app.processEvents(); QTest.qWait(200)
        if not mw._jobs_list() and time.time() - t0 > 1:
            break
    QTest.qWait(300); app.processEvents()


# ── A·B: 폴더를 고르고 [시작] → 확인에 '아니요'
plan["steps"] = [click_folder, click_ok]
answer["v"] = QMessageBox.StandardButton.No
mw._action_batch_ocr()
wait_jobs(20)
first = seen[0] if seen else {}
chk(first.get("file") is True and first.get("renew") is False, "A1 대상 창 — 기본 '현재 파일', '책갈피도 모두 새로' 는 끔", str(seen[:1]))
chk(first.get("sub_en") is False and first.get("renew_en") is False, "A2 파일일 때 폴더 체크는 꺼짐", str(seen[:1]))
af = next((s for s in seen if s.get("after_folder")), {})
chk(af.get("sub_en") and af.get("renew_en") and af.get("renew") is False and af.get("lbl") == str(folder),
    "A3 [폴더] 를 누르면 체크가 켜지고 폴더는 그 파일의 폴더", str(af))
q = asks[-1] if asks else {}
chk("PDF 3개" in q.get("text", "") and "10쪽" in q.get("text", "") and "대략" in q.get("text", "") and "정말 진행" in q.get("text", ""),
    "B1 세고 묻는다 — PDF 3개·10쪽·대략 시간·정말 진행할까요", repr(q.get("text", ""))[:300])
chk(q.get("default") == QMessageBox.StandardButton.No, "B2 기본 단추는 '아니요'", str(q.get("default")))
st = ss.StudyStore()
chk(not st.done_pages(ss.file_key_for(str(C))) and toc_of(A) == [], "B3 '아니요' 면 아무것도 하지 않는다")
st.close()

# ── C: 다시, 이번에는 '예'
infos.clear()
plan["steps"] = [click_folder, click_ok]
answer["v"] = QMessageBox.StandardButton.Yes
from PyQt6.QtCore import QTimer
beat = {"last": time.perf_counter(), "max": 0.0}


def _beat():                                     # 응답성 SOT §5·§7 — 메인 하트비트(50ms)의 가장 긴 틈
    now = time.perf_counter()
    beat["max"] = max(beat["max"], now - beat["last"])
    beat["last"] = now
hb = QTimer()
hb.setInterval(50)
hb.timeout.connect(_beat)
t0 = time.time()
beat["last"] = time.perf_counter()
hb.start()
mw._action_batch_ocr()
wait_jobs()
hb.stop()
print("   실행 %.1fs · 메인 최장 정지 %.2fs" % (time.time() - t0, beat["max"]))
chk(beat["max"] < 1.0, "C0 폴더 일괄 OCR 동안 메인 최장 정지 < 1초(응답성 SOT §2)", "%.2fs" % beat["max"])
ta, tb, tc = toc_of(A), toc_of(B), toc_of(C)
chk(len(ta) > 0 and len(tc) > 0, "C1 책갈피 없던 a·sub/c 에 책갈피를 써서 저장(하위 폴더 포함)", f"a={ta} c={tc}")
chk(tb == [[1, "Keep me", 1]], "C2 책갈피가 있던 b 는 그대로", str(tb))
st = ss.StudyStore()
pend = set(st.pending_keys())
dbg = [(p.name, st.pending_summary(ss.file_key_for(str(p))), len(st.done_pages(ss.file_key_for(str(p)))), ss.file_key_for(str(p)) in pend) for p in (A, B, C)]
ok = all(len(st.done_pages(ss.file_key_for(str(p)))) >= n and ss.file_key_for(str(p)) not in pend
         for p, n in ((A, 4), (B, 4), (C, 2)))
st.close()
chk(ok, "C3 세 파일 모두 OCR 을 확정(보류 아님)", str(dbg))
fin = [s for s in infos if "책갈피를 넣어 저장한 파일" in s]
chk(len(fin) == 1 and "2개" in fin[0], "C4 끝 집계 한 번 — 책갈피 넣은 파일 2개", repr(infos)[:300])
from viewer import folder_batch
chk(not folder_batch.pending(mw, "batch_ocr"), "C5 다 끝나면 남은 목록을 지운다")
fp = mw._prefs.get("ocr_folder") or {}
chk(float(fp.get("rate_ocr") or 0) > 0 and fp.get("sub") is True, "C6 잰 시간으로 쪽당 값을 남긴다·하위 폴더 값 기억", str(fp))

# ── D: '책갈피도 모두 새로 만들기'
plan["steps"] = [click_folder, click_renew, click_ok]
mw._action_batch_ocr()
wait_jobs()
tb2 = toc_of(B)
chk(tb2 and tb2 != [[1, "Keep me", 1]], "D1 '모두 새로' 를 켜면 b 의 책갈피도 새로 만든다", str(tb2))
q = asks[-1] if asks else {}
chk("모든 PDF" in q.get("text", ""), "D2 확인 글에 '모든 PDF 에 새로' 가 보인다", repr(q.get("text", ""))[:200])

# ── E: 보류 확정은 다른 배경 일이 보류 저장소에 쓰는 동안에도 기다렸다 확정한다(단어학습 SOT §14.21 — 위 C3 가 때때로 잡던 것을 늘 재현)
import threading
fk = "e2e_lock_probe"
st = ss.StudyStore()
st.save_page(fk, 0, "probe", dpi=72, engine="t", source="ocr", conf=90.0, words=[], lang="eng")
st.close()
wrote = {}


def _writer():                                   # 다음 파일 OCR 의 save_page 처럼 — 다른 연결이 보류 저장소에 한 줄 쓰고 확정
    w2 = ss.StudyStore()
    try:
        w2.conn.execute("INSERT OR REPLACE INTO p.cleared(file_key) VALUES ('other_writer')")
        w2.conn.commit()
        wrote["ok"] = True
    except Exception as e_:                     # noqa: BLE001
        wrote["err"] = repr(e_)
    finally:
        w2.close()
th = threading.Thread(target=_writer)
st = ss.StudyStore()
_orig_drop = st._drop_pending


def _drop_late(k):                               # 확정 도중(보류를 읽은 뒤·지우기 전) 그 쓰기가 끼어든다 — 실측과 같은 때
    th.start()
    time.sleep(0.5)
    return _orig_drop(k)
st._drop_pending = _drop_late
try:
    okc, err = st.commit_pending(fk), None
except Exception as e_:
    okc, err = False, repr(e_)
th.join()
st._drop_pending = _orig_drop
err = err or wrote.get("err")
left = fk in st.pending_keys()
st.close()
chk(okc and not left, "E 다른 연결이 보류 저장소에 쓰는 중이어도 확정이 기다렸다 된다('database is locked' 아님)", str(err))

mw.close()
app.processEvents()
shutil.rmtree(root, ignore_errors=True)
print("\n결과:", "모두 통과" if not fails else "실패 %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
