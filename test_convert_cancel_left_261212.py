# -*- coding: utf-8 -*-
"""형식 변환 점검 고침 (261211-68, SOT 점검 261211-65 K5·K6·K7 — 형식 변환 SOT §1.10 '진행·취소'·§2.5 '건너뛰기', 사진 보기 SOT §4.35).

검사가 만든 1쪽 PDF·빈 파일로(업무 파일 없음), 오프스크린·시험 모드(실제 설정 폴더를 쓰지 않는다 — 검사 작성 SOT §14.7.2).
A (K5 자식 쪽) 보조 프로세스 일감 `serve_run_many` 는 결과 자리를 정하는 즉시 `("dst", 형식, 경로)` 를 부모에 보낸다 — 결과(`result`)보다 먼저
B (K5 부모 쪽) 자식을 강제로 끝낸 취소 — 결과가 오지 않은 형식의 반쯤 쓴 파일은 지우고, 끝낸 형식의 파일은 남긴다, `Cancelled.left` 는 비었다
C (K5) 지우지 못한 파일(쥐고 있음)은 `Cancelled.left` 로 — 실제 `_run_convert` 의 상태줄이 '지웠습니다' 대신 그 파일 이름
D (K7) 폴더 변환 건너뛰기 `fresh_result` — 화면 언어(한국어)와 다른 언어의 꼬리(`_Joined`)로 만든 결과도 찾는다, 영어 화면에서 `_줄잇기` 도
**수정 전 코드로 A~D 실패.** K6(사진 → 여러 형식)은 `test_photo_convert_261104` G.
"""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)                 # 검사 작성 SOT §14.7.2 — 실제 설정 폴더를 쓰지 않는다
from PyQt6.QtWidgets import QApplication
from pathlib import Path
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_cancel_left_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "변환 취소", echo=False)
from viewer import convert, i18n, index_proc, settings_store

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_cancel_left_"))
import fitz
src = tmp / "report.pdf"
d = fitz.open()
pg = d.new_page(width=595, height=842)
pg.insert_text((72, 90), "Road Report line one", fontsize=11)
pg.insert_text((72, 110), "Road Report line two", fontsize=11)
d.save(str(src)); d.close()

# ---- A 자식 쪽: 결과 자리를 먼저 알린다 --------------------------------------------------------------
class FakeConn:
    def __init__(self):
        self.sent = []

    def poll(self, _t=0):
        return False

    def send(self, m):
        self.sent.append(m)

conn = FakeConn()
job = {"src": str(src), "keys": ["txt"], "pages": None, "settings_dir": str(settings_store.settings_dir()),
       "local_dir": None, "lang": "ko"}
convert.serve_run_many(conn, job)
kinds = [m[0] for m in conn.sent if m[0] != "kprogress"]
dst_msg = [m for m in conn.sent if m[0] == "dst"]
chk(dst_msg and dst_msg[0][1] == "txt" and Path(dst_msg[0][2]).name == "report.txt"
    and kinds.index("dst") < kinds.index("result"), "A 자식은 결과 자리를 결과보다 먼저 알린다", str(kinds))
chk(getattr(convert, "_CLAIM", None) is None, "A 일감이 끝나면 알림 걸이를 놓는다")
for f in tmp.glob("report*.txt"):
    f.unlink()

# ---- B 부모 쪽: 강제로 끝낸 취소 ----------------------------------------------------------------------
done_p = tmp / "report_줄잇기.hwpx"
half_p = tmp / "report_원본모양.hwpx"
_orig_run_job = index_proc.run_job
held = {}


def fake_run_job(job, on_progress, should_cancel, *, on_message=None, **_k):
    """자식이 hwpx_edit 를 끝내고 hwpx_shape 를 쓰다가 취소를 받고 CANCEL_WAIT_S 안에 못 끝나 강제 종료된 것처럼."""
    on_message(("dst", "hwpx_edit", str(done_p)))
    done_p.write_bytes(b"PK done")
    on_message(("result", "hwpx_edit", str(done_p), None))
    on_message(("dst", "hwpx_shape", str(half_p)))
    half_p.write_bytes(b"PK half")                     # 반쯤 쓴 파일
    if held.get("lock"):
        held["fh"] = open(half_p, "rb")                # 손자가 아직 쥐고 있다
    on_message(("kprogress", 1, 1, 2, "x"))            # 부모가 [취소] → progress False
    return True                                        # run_job 은 강제 종료 뒤 True
index_proc.run_job = fake_run_job
got = []


def cancel_progress(i, d_, n, label):
    return False
err = None
try:
    convert._run_in_child(src, ["hwpx_edit", "hwpx_shape"], [0, 1], None, cancel_progress,
                          lambda k, o, e: got.append((k, o, e)))
except convert.Cancelled as e:
    err = e
chk(err is not None and not half_p.exists() and done_p.exists() and list(getattr(err, "left", ["x"])) == [],
    "B 강제 종료 취소 — 반쯤 쓴 결과는 지우고 끝낸 형식은 남긴다",
    f"err={err!r} half={half_p.exists()} done={done_p.exists()} left={getattr(err, 'left', None)}")

# ---- C 지우지 못한 파일 → 상태줄이 사실대로 ------------------------------------------------------------
done_p.unlink(missing_ok=True)
held["lock"] = True
if hasattr(convert, "CANCEL_LEFT_WAIT_S"):
    convert.CANCEL_LEFT_WAIT_S = 0.4
err = None
try:
    convert._run_in_child(src, ["hwpx_edit", "hwpx_shape"], [0, 1], None, cancel_progress, lambda *a: None)
except convert.Cancelled as e:
    err = e
left = list(getattr(err, "left", []) or [])
chk(err is not None and left and Path(left[0]).name == half_p.name, "C 지우지 못한 파일은 Cancelled.left 로", str(left))
held["fh"].close()
index_proc.run_job = _orig_run_job

from viewer.app import MainWindow
mw = MainWindow(); mw._skip_save_on_close = True
_orig_many = convert.run_many


def fake_many(src_, keys, *a, **k):
    raise convert.Cancelled(left=[str(half_p)])
convert.run_many = fake_many
mw._run_convert([str(src)], ["hwpx_shape"], None)
t0 = time.monotonic()
while time.monotonic() - t0 < 5 and "취소" not in mw.status.currentMessage():
    app.processEvents(); time.sleep(0.02)
msg = mw.status.currentMessage()
chk(half_p.name in msg and "지웠습니다" not in msg, "C 실제 _run_convert 상태줄 — 지우지 못한 파일 이름, '지웠습니다' 아님", msg)


def fake_many_ok(src_, keys, *a, **k):
    raise convert.Cancelled()
convert.run_many = fake_many_ok
mw._run_convert([str(src)], ["hwpx_shape"], None)
t0 = time.monotonic()
while time.monotonic() - t0 < 5 and "지웠습니다" not in mw.status.currentMessage():
    app.processEvents(); time.sleep(0.02)
chk("지웠습니다" in mw.status.currentMessage(), "C 다 지웠으면 종전 문구", mw.status.currentMessage())
convert.run_many = _orig_many
half_p.unlink(missing_ok=True)
done_p.unlink(missing_ok=True)

# ---- D 건너뛰기는 어느 언어의 꼬리든 ----------------------------------------------------------------
old = time.time() - 100
os.utime(src, (old, old))
en = tmp / "report_Joined.docx"
en.write_bytes(b"x")
f = convert.fresh_result(str(src), "docx_edit")
chk(f is not None and f.name == en.name, "D 한국어 화면 — 영어 꼬리(_Joined) 결과도 건너뛴다", str(f))
en.unlink()
ko = tmp / "report_원본모양.hwpx"
ko.write_bytes(b"x")
try:
    i18n.install(None, code="en")
    f = convert.fresh_result(str(src), "hwpx_shape")
finally:
    i18n.install(None, code="ko")
chk(f is not None and f.name == ko.name, "D 영어 화면 — 한국어 꼬리(_원본모양) 결과도 건너뛴다", str(f))
chk(convert.fresh_result(str(src), "hwpx_edit") is None, "D 결과가 없으면 None(다른 방식 꼬리와 헷갈리지 않는다)")

mw.close()
import shutil
shutil.rmtree(tmp, ignore_errors=True)
print("\n=== FAILURES (%d) ===" % len(fails) if fails else "\nALL PASS")
for m in fails:
    print(" -", m)
os._exit(1 if fails else 0)
