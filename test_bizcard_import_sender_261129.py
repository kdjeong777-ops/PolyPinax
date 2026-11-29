# -*- coding: utf-8 -*-
"""명함 OCR 관리 — 워커가 먼저 지워진 뒤 쌓인 신호를 받아도 죽지 않음 (261129-31, 명함 SOT §5.10·응답성 SOT §4.3) — 가짜 명함만.

종전: 창의 `_on_item_ready` 가 `self.sender()` 로 워커를 찾았다. 읽기가 캐시에서 곧바로 끝나 워커가 `deleteLater` 로
지워진 **뒤에** 메인이 쌓인 `itemDone` 을 받으면 지워진 객체를 건드려 접근 위반(0xC0000005)으로 죽었다
(전체 검사에서 test_bizcard_import_261117 가 동시 실행·배터리 때 가끔 죽음 — F 다시 연 창).
여기서는 그 순서를 일부러 만든다: 메인이 이벤트를 돌리지 않는 동안 워커를 끝내 지우고, 그다음에 신호를 받는다.
수정 전 코드로는 이 검사가 접근 위반으로 죽는다(종료 코드 3221225477).
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)   # 죽어도 어디까지 갔는지 남게
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication
from PyQt6 import sip
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_sender_%d" % os.getpid())
fails = []
TMP = Path(tempfile.mkdtemp(prefix="bizcard_sender_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


try:
    from PIL import Image
    from viewer.bizcard import recognize as R
    from viewer.widgets.bizcard_import_dialog import BizcardImportDialog

    def fake_recognize(path, ui_lang="ko"):            # 가짜 인식 — 파일 이름 힌트만
        hn, hc = R.parse_hint(path)
        return R.CardResult(name=hn or "", company=hc, phones=[], emails=[], name_cands=[R.Cand(hn or "가짜", 4.0)],
                            company_cands=[R.Cand(hc, 2.0)], langs=("한글",), back_promo=None, need_check=())
    R.recognize = fake_recognize
    F = TMP / "cards"
    F.mkdir()
    names = ["가나다_홍길동_1.jpg", "라마바_김철수_1.jpg", "사아자_이영희_1.jpg"]
    for n in names:
        Image.new("RGB", (339, 186), "white").save(F / n, quality=90)
    db = TMP / "t.db"

    for rnd in range(3):                               # 0 = 처음 읽기, 1·2 = 캐시에서 곧바로(다시 연 창)
        dlg = BizcardImportDialog(str(F), None, db=db)
        t0 = time.monotonic()
        while dlg._worker is None and time.monotonic() - t0 < 10:   # _begin 이 워커를 띄울 때까지만 이벤트를 돌림
            app.processEvents()
            time.sleep(0.005)
        w = dlg._worker
        chk(w is not None, "%d 워커가 떴다" % rnd)
        if w is None:
            break
        chk(w.done_event.wait(30), "%d 워커가 끝났다" % rnd)
        t1 = time.monotonic()                           # 메인 이벤트는 돌리지 않고 워커 스레드가 워커를 지울 때까지
        while not sip.isdeleted(w) and time.monotonic() - t1 < 5:
            time.sleep(0.01)
        chk(sip.isdeleted(w), "%d (전제) 쌓인 신호를 받기 전에 워커가 지워졌다" % rnd)
        # 신호를 받기 전에 표를 뒤집어 정렬 — 신호의 줄 번호(워커를 띄울 때의 줄)로 채우면 엉뚱한 줄에 들어간다(§5.10 '정렬').
        # 지워진 워커의 메모리가 운 좋게 남아 있어 죽지 않을 때도, 종전 코드는 sender() 를 잃고 줄 번호로 되돌아가 여기서 틀린다.
        from viewer.widgets import bizcard_import_dialog as BD
        dlg.table.blockSignals(True)
        for r in range(dlg.table.rowCount()):
            dlg.table.item(r, BD.C_DATE).setText("2020-01-%02d" % (r + 1))
        dlg.table.blockSignals(False)
        before = [it.base for it in dlg._items]
        dlg.sort_by(BD.C_DATE, BD.Qt.SortOrder.DescendingOrder)
        chk([it.base for it in dlg._items] == before[::-1], "%d (전제) 받기 전에 줄 차례가 뒤집혔다" % rnd, str([it.base for it in dlg._items]))
        t2 = time.monotonic()                           # 이제 쌓인 itemDone 을 받는다 — 종전 코드는 여기서 죽었다
        while time.monotonic() - t2 < 3 and (dlg._pending or dlg._drain.isActive() or time.monotonic() - t2 < 0.3):
            app.processEvents()
            time.sleep(0.005)
        filled = [(dlg._items[r].base.split("_")[1], dlg.cell(r, BD.C_NAME)) for r in range(dlg.table.rowCount())]
        chk(all(a == b for a, b in filled), "%d 지워진 워커의 신호도 그 명함 자신의 줄에 채워짐(죽지 않음)" % rnd, str(filled))
        dlg._closing = True
        dlg.close()
        dlg.deleteLater()
        t3 = time.monotonic()
        while time.monotonic() - t3 < 0.5:
            app.processEvents()
            time.sleep(0.01)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)          # Qt 소멸 단계 충돌을 피한다(검사 관례)
