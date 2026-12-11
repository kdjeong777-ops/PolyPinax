# -*- coding: utf-8 -*-
"""261211-12(영상·음성 SOT §1.1 '읽을 글 모으기'·§1.8 의 6 ★·§1.10 '앞단', 전체 SOT 점검 261211-7 U1·U2).

U1 — 사용자 결정 'mp3 도 창 줄로': 본문 mp3 의 읽을 글 = 텍스트 창 줄(화면 읽기 §1.7 과 같은 길).
  실제 mp3 일꾼 `StudyMp3Worker._collect_jobs`(배경 글 모으기)로, 머리말·꼬리말·표가 든 3쪽 PDF(이 검사가 만든다):
  A '표·그림 생략' 켬(omit_all) → 머리말·꼬리말·표 칸·생략 표시를 읽지 않고 본문·쪽은 다 읽는다
  B 생략 끔(lines) → 표 칸도 읽되 칸 줄은 다음 본문과 한 문장으로 잇지 않는다(창 줄 하나 = 한 단위)
  C 메인 쪽 `MainWindow._text_page_worker_args` 와 일꾼이 같은 인자 함수(`text_extract2.panel_kwargs`)를 쓴다
U2 — 사용자 결정 '꺼도 한글 수사': 자연 음성 '숫자·단위 풀어 읽기' 를 꺼도 한국어 조각의 숫자는 한글 수사.
  D `neural_tts.pieces_for(글, normalize=False)` → 한국어 조각에 아라비아 숫자 없음, 단위 풀기는 하지 않음(끈 뜻 그대로)
  E 영어 조각의 숫자는 그대로
수정 전 코드로 A·B·C·D 실패."""
import os, sys, re, tempfile, shutil

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fitz
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QStandardPaths, QCoreApplication

app = QApplication.instance() or QApplication(sys.argv)
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_mp3panel_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


HEAD = "Road Manual Running Header"
BODY = [["Alpha bravo charlie delta echo.", "Foxtrot golf hotel india juliet."],
        ["Kilo lima mike november oscar.", "Papa quebec romeo sierra tango."],
        ["Uniform victor whiskey xray yankee.", "Zulu alpha bravo charlie delta."]]


def build(dst):
    d = fitz.open()
    for k in range(3):
        pg = d.new_page(width=595, height=842)
        pg.insert_text((72, 40), HEAD, fontsize=9)
        pg.insert_text((290, 815), "- %d -" % (k + 1), fontsize=9)
        pg.insert_text((72, 110), BODY[k][0], fontsize=12)
        if k == 0:
            pg.insert_text((80, 150), "Table 1. Test results", fontsize=9)
            x = [80.0, 230.0, 380.0, 515.0]
            y = [160.0, 182.0, 204.0, 226.0]
            for yy in y:
                pg.draw_line(fitz.Point(x[0], yy), fitz.Point(x[-1], yy))
            for xx in x:
                pg.draw_line(fitz.Point(xx, y[0]), fitz.Point(xx, y[-1]))
            for r in range(3):
                for c in range(3):
                    pg.insert_text((x[c] + 6, y[r] + 15), "Cell r%dc%d" % (r, c), fontsize=9)
        pg.insert_text((72, 300), BODY[k][1], fontsize=12)
    d.save(dst); d.close()


def collect(src, root, tables):
    from viewer.workers import StudyMp3Worker
    w = StudyMp3Worker([], rate=0, voice_name=None, resume=False, tts_cfg={}, speed=None,
                       collect={"path": src, "sections": [(os.path.join(root, "a.mp3"), os.path.join(root, "a.lrc"), 0, 3)],
                                "db_path": os.path.join(root, "study.db"), "tables": tables, "join_lines": False})
    jobs = w._collect_jobs()
    return [t for (_m, _l, segs) in jobs for (t, _lg) in segs]


root = tempfile.mkdtemp(prefix="polypdf_mp3panel_")
try:
    src = os.path.join(root, "doc.pdf")
    build(src)
    said = collect(src, root, "omit_all")
    allt = " ".join(said)
    bad = [s for s in said if "Cell" in s or "Header" in s or re.search(r"- \d -", s) or "[표" in s]
    chk(not bad, "A 생략 켬 — 머리말·꼬리말·표 칸·생략 표시를 읽지 않는다", bad)
    chk(all(b in allt for pg in BODY for b in pg), "A 본문은 세 쪽 다 읽는다", said)

    said2 = collect(src, root, "lines")
    cells = [s for s in said2 if "Cell" in s]
    chk(cells and not any(b in s for s in cells for pg in BODY for b in pg),
        "B 생략 끔 — 표 칸도 읽고 칸 줄을 본문과 한 문장으로 잇지 않는다", said2)
    chk(not any("Header" in s for s in said2), "B 머리말은 여전히 읽지 않는다", said2)

    from viewer import text_extract2 as tx
    import inspect
    from viewer.app import MainWindow
    chk(hasattr(tx, "panel_kwargs") and "panel_kwargs(" in inspect.getsource(MainWindow._text_page_worker_args),
        "C 창 일꾼 인자와 mp3 가 같은 함수(panel_kwargs)")

    # ---- U2 ----
    from viewer.study import neural_tts as N
    ps = N.pieces_for("시험은 2026년 3월에 12회 실시하고 길이는 150 mm 이다.", False, True)
    ko = " ".join(t for t, lg in ps if lg == "ko")
    chk(ko and not re.search(r"\d", ko), "D 풀어 읽기 꺼도 한국어 조각 숫자는 한글 수사", ps)
    chk("mm" in ko or "밀리" not in ko, "D 끈 뜻 그대로 — 단위 풀기는 하지 않는다", ko)
    pe = N.pieces_for("The test was repeated 12 times in 2026.", False, True)
    chk(pe and pe[0][1] == "en" and "12" in pe[0][0], "E 영어 조각 숫자는 그대로", pe)
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
