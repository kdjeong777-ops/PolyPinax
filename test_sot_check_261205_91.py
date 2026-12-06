# -*- coding: utf-8 -*-
"""261205-91(SOT 점검 261205-91 N2·N3·N4 — 응답성 SOT §9.2 되풀이 누적·닫힌 창).

N2 해시태그 창(`TagApplyDialog`)을 닫은 뒤 늦게 온 짝 단어 추천은 칸을 건드리지 않는다 — 창은 run_modal 로 지워지므로
   늦은 결과가 지워진 칸에 닿으면 안 된다(`done()` 이 요청 번호를 올린다).
N3 발표 보기 설정의 겹침 칸 범위는 상수 `OVERLAP_MAX` 하나에서(생성·set_overlap_pct 와 같게).
N4 인쇄 임시 폴더 — 인쇄마다 atexit 등록이 늘지 않고, 이미 지운 폴더는 목록에서 빠진다.
(N1 — 부모를 뒤로 준·공장 함수로 만든 모달 창 — 은 `test_sot_compliance.py` §9.2 가 본다.)
수정 전 코드로 N2·N3·N4 실패."""
import os, sys, re, shutil, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)               # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_sotchk91_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


TMP = Path(tempfile.mkdtemp(prefix="sotchk91_"))
try:
    # ── N2 ─────────────────────────────────────────────
    try:
        import test_fixtures
        pdf = test_fixtures.text_pdf()
        from viewer.tag_store import TagStore
        from viewer.widgets import tag_apply_dialog as TA
        ta = TA.TagApplyDialog(TagStore(TMP / "tags.json"), [str(pdf)], [str(pdf)])
        ta.show(); app.processEvents()
        ta._pair_for = "가나"
        ta.pair_words = None
        rid = ta._pair_req                                # 닫기 전에 나간 요청
        ta.done(0)
        ta._on_pair_words(rid, "가나", ["늦은결과"])        # 늦게 온 결과(신호가 부르는 것과 같은 메서드)
        chk(ta.__dict__.get("pair_words") is None, "N2 닫은 해시태그 창은 늦게 온 짝 단어 결과를 버린다",
            str(ta.__dict__.get("pair_words")))
        ta.deleteLater(); app.processEvents()
    except Exception as e:
        chk(False, "N2 해시태그 창", repr(e))

    # ── N3 ─────────────────────────────────────────────
    src = open(os.path.join(HERE, "viewer", "widgets", "presentation.py"), encoding="utf-8").read()
    rng = re.findall(r"sp_ov\.setRange\(([^)]*)\)", src)
    chk(bool(rng) and all("OVERLAP_MAX" in r for r in rng), "N3 겹침 칸 범위는 OVERLAP_MAX 에서", str(rng))

    # ── N4 ─────────────────────────────────────────────
    import atexit
    from viewer.print_controller import PrintMixin

    class Host(PrintMixin):
        pass

    calls = []
    real = atexit.register
    atexit.register = lambda *a, **k: calls.append(a)
    try:
        h = Host()
        made = [h._mk_print_tmpdir("sotchk91_p_") for _ in range(5)]
        for d in made[:3]:
            shutil.rmtree(d, ignore_errors=True)          # 구운 사본 바꿈 등으로 이미 지운 폴더
        made.append(h._mk_print_tmpdir("sotchk91_p_"))
    finally:
        atexit.register = real
    chk(len(calls) <= 1, "N4 인쇄마다 atexit 등록이 늘지 않는다", "등록 %d번" % len(calls))
    chk(len(h._print_tmpdirs) == 3, "N4 이미 지운 임시 폴더는 목록에서 빠진다", "목록 %d" % len(h._print_tmpdirs))
    h.cleanup_print_tmpdirs()
    chk(not any(os.path.isdir(str(d)) for d in made), "N4 정리하면 남은 임시 폴더가 모두 지워진다")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(0 if not fails else 1)
