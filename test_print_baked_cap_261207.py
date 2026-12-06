# -*- coding: utf-8 -*-
"""261207-3(점검 261205-99 F5) — 인쇄 구운 사본 캐시 상한 (인쇄·다단 SOT §11.10.7, 응답성 SOT §10 '상한 없는 캐시는 결함').

`PrintMixin._baked_src` 는 원본마다 한 항목·구운 사본 하나를 앱을 끌 때까지 들고 있었다.
A. 원본을 BAKED_KEEP 보다 많이 구워도 캐시는 BAKED_KEEP 개, 버린 사본의 임시 폴더는 지워진다
B. 다시 쓴 원본은 맨 뒤로 — 가장 오래 쓰지 않은 것부터 버린다(방금 쓴 것은 남음)
C. 같은 원본을 다시 부르면 같은 사본(캐시가 여전히 듣는다)
실제 `_baked_src` 를 부른다 — 굽기 자체(`_bake_decorations`)만 아무것도 안 하게 바꾼다. 수정 전 코드로 A·B 실패.
"""
import os, sys, shutil, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2
import atexit
import test_fixtures
from viewer.print_controller import PrintMixin

fails = []
def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra if not c else "")
    if not c:
        fails.append(m)


class Host(PrintMixin):
    def _has_bakeables(self, src):
        return True

    def _bake_decorations(self, doc, src, links=True):
        pass

    def _bake_signature(self, src):
        return "sig"


KEEP = getattr(PrintMixin, "BAKED_KEEP", 8)
N = KEEP + 4
tmp = Path(tempfile.mkdtemp(prefix="polypdf_bakecap_"))
_reg = atexit.register
atexit.register = lambda *a, **k: None                 # 검사 프로세스 끝 정리는 아래에서 직접
h = Host()
try:
    base = test_fixtures.text_pdf()
    srcs = []
    for i in range(N):
        p = tmp / ("doc%02d.pdf" % i)
        shutil.copyfile(base, p)
        srcs.append(str(p))
    outs = {}
    for i, s in enumerate(srcs):
        outs[s] = h._baked_src(s)
        if i == 1:
            h._baked_src(srcs[0])                       # B — 0 번을 다시 써서 맨 뒤로
    cache = getattr(h, "_baked_cache", {})
    chk(len(cache) <= KEEP, "A 캐시는 BAKED_KEEP(%d) 개까지" % KEEP, "len=%d" % len(cache))
    alive = [s for s in srcs if os.path.isdir(str(Path(outs[s]).parent))]
    chk(len(alive) <= KEEP, "A 버린 사본의 임시 폴더는 지워진다", "남은 폴더 %d" % len(alive))
    chk(all(outs[s] != s for s in srcs), "A 구운 사본이 실제로 만들어졌다(원본 경로가 아님)")
    chk(not os.path.isdir(str(Path(outs[srcs[1]]).parent)), "B 가장 오래 쓰지 않은 것(1 번)은 버렸다")
    # 0 번은 1 번 뒤에 다시 썼지만 그 뒤 N-2 개가 들어왔다 — KEEP 이 N-2 보다 작으면 버려진다. 방금 쓴 마지막은 남는다
    chk(os.path.isdir(str(Path(outs[srcs[-1]]).parent)), "B 방금 구운 것은 남는다")
    again = h._baked_src(srcs[-1])
    chk(again == outs[srcs[-1]], "C 같은 원본을 다시 부르면 같은 사본", again)
    # B' — 다시 쓰기가 순서를 바꾸는지: 새 호스트에서 KEEP 개를 채우고 첫째를 다시 쓴 뒤 하나 더 넣으면 둘째가 버려진다
    h2 = Host()
    o2 = [h2._baked_src(s) for s in srcs[:KEEP]]
    h2._baked_src(srcs[0])
    h2._baked_src(srcs[KEEP])
    chk(os.path.isdir(str(Path(o2[0]).parent)), "B 다시 쓴 첫째는 남는다(맨 뒤로 감)")
    chk(not os.path.isdir(str(Path(o2[1]).parent)), "B 대신 둘째가 버려진다")
    h2.cleanup_print_tmpdirs()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    try:
        h.cleanup_print_tmpdirs()
    except Exception:
        pass
    atexit.register = _reg
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
