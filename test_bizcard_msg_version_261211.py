# -*- coding: utf-8 -*-
"""PolyCardex 단일 실행 말에 판 (릴리스 SOT §2.4 ⑥ · 명함 SOT §5.27 '별도 프로그램'·'업데이트', 261211-52).
가짜 목록 파일 이름만(명함 SOT §2.1 — 실제 명함 값 없음), 시험 프로필(QStandardPaths 시험 모드).

사용자 원문(261211-48): "전체 sot를 검토하여 전체 sot와 노트 sot를 수정 보완해. 향후 업그레이드 용이성과 메모리 관리 등을 고려해야 해"
→ 점검 5: 명함 단일 실행 말에 판이 없음(모르는 말은 '앞으로' 로 받았다).

A 보내는 말 — `show_msg()`·`add_msg()` 머리에 `v<MSG_VERSION> `, 받으면 원래 일(show·add·card·mail)
B 판 없는 옛 말(`show`·`add <파일>` 등)은 그대로 받는다(옛 판이 보낸 말)
C 더 큰 판의 말·모르는 말은 무시('', '') — error.log 에 한 줄, 목록 파일 경로는 싣지 않음
D `job_handler` — 무시한 말에는 창을 앞으로 내지도 일을 넘기지도 않음, 맞는 말은 그대로
E 실제 통로 — 둘째 실행(다른 프로세스)이 기본 말로 보내면 첫째가 'show' 로 받음(기본 말에 판)
수정 전 코드: MSG_VERSION·show_msg 가 없고, 모르는 말·더 큰 판의 말을 'show' 로 받아 창을 앞으로 냈다.
"""
import os, sys, subprocess, faulthandler
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
faulthandler.dump_traceback_later(120, exit=True)

from PyQt6.QtCore import QStandardPaths, QCoreApplication, QElapsedTimer
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_msgver_%d" % os.getpid())
from viewer import settings_store
from viewer.bizcard import standalone as SA

LOGS = []
settings_store._log_error = lambda text: LOGS.append(str(text))    # error.log 대신(실제 설정 폴더를 쓰지 않음)

FAILS = []


def chk(ok, name, extra=""):
    print(("PASS - " if ok else "FAIL - ") + name + ((" :: " + str(extra)) if extra and not ok else ""))
    if not ok:
        FAILS.append(name)


# ── A 보내는 말에 판 ──
ver = getattr(SA, "MSG_VERSION", None)
chk(isinstance(ver, int) and ver >= 1, "A MSG_VERSION 이 있다", ver)
head = b"v%d " % (ver or 0)
show = SA.show_msg() if hasattr(SA, "show_msg") else b"show"
chk(show == head + b"show", "A show_msg = v<판> show", show)
chk(SA.add_msg("fake.json", "card").startswith(head + b"card "), "A add_msg 머리에 판", SA.add_msg("fake.json", "card"))
for kind in ("add", "card", "mail"):
    chk(SA.parse_msg(SA.add_msg("fake_%s.json" % kind, kind)) == (kind, "fake_%s.json" % kind), "A %s 말 되받기" % kind)
chk(SA.parse_msg(show) == ("show", ""), "A show 말 되받기")

# ── B 판 없는 옛 말 ──
LOGS.clear()
chk(SA.parse_msg(b"show") == ("show", ""), "B 옛 show")
chk(SA.parse_msg(b"add old.json") == ("add", "old.json"), "B 옛 add <파일>")
chk(SA.parse_msg(b"mail old.json") == ("mail", "old.json"), "B 옛 mail <파일>")
chk(not LOGS, "B 옛 말은 기록 없음", LOGS)

# ── C 더 큰 판·모르는 말 ──
LOGS.clear()
newer = b"v%d add secret_path_fake.json" % ((ver or 0) + 1)
r = SA.parse_msg(newer)
chk(r == ("", ""), "C 더 큰 판의 말은 무시", r)
chk(len(LOGS) == 1 and "newer" in LOGS[0], "C 더 큰 판 — error.log 한 줄", LOGS)
chk(all("secret_path_fake" not in l for l in LOGS), "C 기록에 목록 파일 경로 없음", LOGS)
LOGS.clear()
r = SA.parse_msg(head + b"jump somewhere")
chk(r == ("", ""), "C 모르는 말(같은 판)은 무시", r)
chk(SA.parse_msg(b"garbage") == ("", ""), "C 모르는 말(판 없음)은 무시")
chk(len(LOGS) == 2 and all("unknown" in l for l in LOGS), "C 모르는 말 — 각각 한 줄", LOGS)

# ── D job_handler ──
FRONT, JOBS = [], []


class FakeDlg:
    def take_job(self, k, paths):
        JOBS.append((k, list(paths)))


h = SA.job_handler(lambda: FakeDlg(), lambda: FRONT.append(1))
h(newer)
h(b"garbage")
chk(not FRONT and not JOBS, "D 무시한 말 — 앞으로 내지 않음·일 없음", (FRONT, JOBS))
h(show)
chk(len(FRONT) == 1 and not JOBS, "D show — 앞으로만", (FRONT, JOBS))
lf = SA.write_add(["C:/fake/one.jpg"])
h(SA.add_msg(lf, "add"))
chk(len(FRONT) == 2 and JOBS == [("add", ["C:/fake/one.jpg"])], "D add — 앞으로 + 일 넘김", (FRONT, JOBS))
chk(not os.path.exists(lf), "D 목록 파일은 읽고 지움")

# ── E 실제 통로(둘째 프로세스가 기본 말) ──
GOT = []
name = "polypdf_msgver_test_%d" % os.getpid()
srv = SA._single_instance(name, lambda: GOT.append("on_show"), on_msg=lambda b: GOT.append(SA.parse_msg(b)))
chk(srv is not None, "E 첫째는 서버")
code = ("import sys; sys.path.insert(0, %r)\n"
        "from PyQt6.QtCore import QCoreApplication\n"
        "app = QCoreApplication(sys.argv[:1])\n"
        "from viewer.bizcard import standalone as SA\n"
        "r = SA._single_instance(%r, lambda: None)\n"
        "sys.exit(0 if r is None else 3)\n") % (HERE, name)
p = subprocess.Popen([sys.executable, "-c", code])
t = QElapsedTimer()
t.start()
while p.poll() is None and t.elapsed() < 20000:
    app.processEvents()
for _ in range(50):
    app.processEvents()
chk(p.returncode == 0, "E 둘째는 보내고 끝남", p.returncode)
chk(GOT == [("show", "")], "E 첫째가 기본 말을 show 로 받음", GOT)
srv.close()

print("\n=== %s ===" % ("ALL PASS" if not FAILS else "FAILURE (%d)" % len(FAILS)))
for f in FAILS:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if FAILS else 0)
