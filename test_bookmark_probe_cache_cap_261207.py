# -*- coding: utf-8 -*-
"""261207-6(점검 261205-99 F4): 책갈피창 조사 결과 메모리 캐시 `_probe_cache` 에 상한이 있다.

책갈피창·저장 SOT §4.7.3 '조사 결과 메모리 캐시에는 상한이 있다', 응답성 SOT §9.2 '상한 없는 캐시는 결함'.
종전에는 (경로·크기·수정 시각) 키가 쌓이기만 했다 — 폴더를 옮겨 다니거나 파일이 바뀔 때마다 늘었다.

실제 길로 넣는다: 배경 목록 조사 결과(`_on_probe_result`), 그 파일 하나 읽기(`_on_peek_done`),
영구 캐시에서 가져오기(`_known_probe` 의 `probe_provider`), 메인 조사(`_probe_pdf`).
  A 목록 조사 결과를 상한보다 많이 받아도 상한 이하
  B 가장 오래 쓰지 않은 것부터 버린다 — 중간에 읽은 키는 남고 처음 넣은 키는 빠진다
  C 그 파일 하나 읽기 결과도 상한 이하
  D 영구 캐시에서 가져온 것도 상한 이하
  E 검사가 `{}` 를 넣어 두어도(종전 검사들) 그대로 동작
  F 실제 PDF 를 `_probe_pdf` 로 조사하면 캐시에서 같은 결과
"""
import os, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtWidgets import QApplication

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


app = QApplication.instance() or QApplication(sys.argv)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)          # 검사 작성 SOT §14.7.2 — 실제 설정 폴더를 쓰지 않는다
QCoreApplication.setApplicationName("polypdf_probe_cap_%d" % os.getpid())
from viewer.widgets.bookmark_tree import BookmarkTree
import test_fixtures

KEEP = getattr(BookmarkTree, "PROBE_CACHE_KEEP", 5000)
tmp = Path(tempfile.mkdtemp(prefix="probe_cap_"))
try:
    bt = BookmarkTree()

    def res_for(i):
        return {"path": str(tmp / ("f%05d.pdf" % i)), "size": 100 + i, "mtime": 1700000000,
                "enc": False, "has_toc": bool(i % 2), "auth": None, "signed": False}

    # A — 목록 조사 결과
    bt._probe_pending = {}
    tok = bt._probe_token
    for i in range(KEEP + 300):
        bt._on_probe_result(tok, res_for(i))
    n = len(bt._probe_cache)
    chk(n <= KEEP, "A 목록 조사 결과를 상한보다 많이 받아도 상한 이하", "(%d, 상한 %d)" % (n, KEEP))

    # B — 가장 오래 쓰지 않은 것부터: 실제 파일 하나를 넣고, 거의 다 찼을 때 읽고, 더 넣는다
    real = tmp / "real.pdf"
    shutil.copyfile(test_fixtures.text_pdf(), real)
    st = real.stat()
    bt._probe_cache = {}
    first = res_for(0)
    bt._on_probe_result(tok, first)
    bt._on_probe_result(tok, {"path": str(real), "size": int(st.st_size), "mtime": int(st.st_mtime),
                              "enc": False, "has_toc": True, "auth": None, "signed": False})
    for i in range(1, KEEP - 10):
        bt._on_probe_result(tok, res_for(i))
    got = bt._known_probe(str(real))                    # 읽으면 최근에 쓴 것이 된다
    chk(got == (False, True, None, False), "B 아는 파일은 캐시에서 읽는다", str(got))
    for i in range(KEEP, KEEP + 100):
        bt._on_probe_result(tok, res_for(i))
    keys = bt._probe_cache.keys()
    chk((str(real), int(st.st_size), int(st.st_mtime)) in keys,
        "B 중간에 읽은 키는 남는다(가장 오래 쓰지 않은 것부터 버림)")
    chk((first["path"], first["size"], first["mtime"]) not in keys, "B 처음 넣고 쓰지 않은 키는 빠진다")
    chk(len(bt._probe_cache) <= KEEP, "B 상한 이하", "(%d)" % len(bt._probe_cache))

    # C — 그 파일 하나 읽기(_on_peek_done)
    bt._probe_cache = {}
    gen = getattr(bt, "_tree_gen", 0)
    for i in range(KEEP + 50):
        r = res_for(i); r["ok"] = True
        bt._on_peek_done((gen, r["path"]), r)
    chk(len(bt._probe_cache) <= KEEP, "C 그 파일 하나 읽기 결과도 상한 이하", "(%d)" % len(bt._probe_cache))
    chk(len(bt.__dict__.get("_peek_tocs") or {}) <= bt.PEEK_TOC_KEEP, "C 목차 캐시는 종전대로 PEEK_TOC_KEEP")

    # D — 영구 캐시(probe_provider)에서 가져온 것: 실제 파일 KEEP+20 개를 만들 수 없으니 미리 채우고 하나 더
    bt._probe_cache = {}
    for i in range(KEEP):
        bt._on_probe_result(tok, res_for(i))
    bt.probe_provider = lambda p, s, m: (False, False, None, False)
    other = tmp / "other.pdf"; other.write_bytes(real.read_bytes())
    got = bt._known_probe(str(other))
    chk(got == (False, False, None, False), "D 영구 캐시에서 가져온다", str(got))
    chk(len(bt._probe_cache) <= KEEP, "D 영구 캐시에서 가져온 것도 상한 이하", "(%d)" % len(bt._probe_cache))
    bt.probe_provider = None

    # E — 검사들이 `{}` 를 넣어 둔 경우
    bt._probe_cache = {}
    bt._on_probe_result(tok, res_for(1))
    chk(len(bt._probe_cache) == 1, "E 넣은 것이 들어 있다", "(%d)" % len(bt._probe_cache))

    # F — 메인 조사(_probe_pdf)
    bt._probe_cache = {}
    a = bt._probe_pdf(str(real))
    b = bt._probe_pdf(str(real))
    chk(len(a) == 4 and a == b, "F _probe_pdf 결과가 캐시에서 같다", str(a))
    for i in range(KEEP + 10):
        bt._on_probe_result(tok, res_for(i))
    chk(len(bt._probe_cache) <= KEEP, "F 메인 조사와 섞여도 상한 이하", "(%d)" % len(bt._probe_cache))
    bt.deleteLater()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else f"FAILURE ({len(fails)})") + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(0 if not fails else 1)
