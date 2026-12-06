# -*- coding: utf-8 -*-
"""261205-89(점검 261205-86 D3·D4 사용자 결정): 닫힌 모달 창 지우기·설정 견고·구운 사본 지우기.

응답성 SOT §9.2(부모를 준 모달 창은 exec 뒤 지운다), 문서 보안 SOT §6(암호 칸 비움), 인쇄·다단 SOT(옛 구운 사본 지움),
마스터 §8.2(폐지 키·옛 꼴 설정). 실제 MainWindow 의 길로 본다.

A `run_modal` 과 실제 `MainWindow.action_encrypt_pdf`(암호화 창)를 여러 번 열고 닫아도 메인창 자식 대화상자 수가
  늘지 않는다(종전 열 때마다 하나씩)
B `settings_store._migrate` 가 `schema_version` "17"(글자)에도 죽지 않는다
C `remember_window` 가 `two_list_windows` 가 목록이거나 항목이 숫자여도 죽지 않는다
D `_apply_prefs` 가 옛 파일의 폐지 키 `restore_screenshots: true` 를 False 로 남긴다
E 꾸밈을 바꿔 같은 원본을 다시 구우면 옛 구운 사본 폴더가 지워진다(종전 앱을 끌 때까지 남음)
"""
import os, sys, time, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QTimer, QEvent
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QDialog

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_modal_cleanup_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
modal_guard.install(label=lambda: "모달 창 지우기", echo=False)   # 검사 작성 SOT §14.7.2 의 6
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def pump(sec=0.2):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def flush_deletes():
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app.processEvents()


tmp = Path(tempfile.mkdtemp(prefix="polypdf_modal89_"))
try:
    # ── B ──
    from viewer import settings_store
    try:
        settings_store._migrate({"schema_version": "17", "x": 1})
        ok = True
    except Exception as e:
        ok = False; print("   ", repr(e))
    chk(ok, "B schema_version 이 글자 \"17\" 이어도 _migrate 가 죽지 않는다")

    # ── C ──
    from viewer.widgets.transfer_buttons import remember_window
    ok = True
    for prefs in ({"two_list_windows": [1, 2]}, {"two_list_windows": {"x": [3]}}, {"two_list_windows": {"x": 5}}):
        d = QDialog()
        try:
            remember_window(d, prefs, "x")
        except Exception as e:
            ok = False; print("   ", prefs, repr(e))
        d.deleteLater()
    chk(ok, "C two_list_windows 가 목록·숫자 꼴이어도 창을 연다")

    import fitz
    pdf = tmp / "A.pdf"
    d = fitz.open(); d.new_page(width=400, height=600).insert_text((40, 80), "page one"); d.save(str(pdf)); d.close()
    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    fx.autotag_off(mw)
    mw.open_pdf(pdf); pump(0.5)
    fx.wait_main_open(mw)

    # ── A ── 도우미 자체와 실제 앱 함수(암호화 창 `action_encrypt_pdf`)
    def n_dialogs():
        flush_deletes()
        return len([w for w in mw.findChildren(QDialog)])

    try:
        from viewer.modal_util import run_modal
    except ImportError:                  # 수정 전 코드(A/B 비교) — 도우미가 없으면 그냥 exec
        def run_modal(dlg):
            return dlg.exec()
    base = n_dialogs()
    for _ in range(5):
        dlg = QDialog(mw)
        QTimer.singleShot(0, dlg.accept)
        run_modal(dlg)
    chk(n_dialogs() == base, "A run_modal 로 다섯 번 열고 닫아도 메인창 자식 대화상자가 늘지 않는다", str((base, n_dialogs())))
    # 실제 앱 함수 — 암호화 창(EncryptDialog): 열자마자 취소(modal_guard 가 닫는다)
    base = n_dialogs()
    for _ in range(3):
        QTimer.singleShot(50, lambda: [w.reject() for w in QApplication.topLevelWidgets()
                                       if isinstance(w, QDialog) and w.isVisible()])
        try:
            mw.action_encrypt_pdf()
        except Exception as e:
            print("   ", repr(e))
        pump(0.1)
    chk(n_dialogs() == base, "A 실제 암호화 창을 세 번 열고 닫아도 쌓이지 않는다", str((base, n_dialogs())))

    # ── D ──
    mw._apply_prefs(dict(mw._prefs, restore_screenshots=True))
    chk(mw._prefs.get("restore_screenshots") is False, "D 폐지 키 restore_screenshots 는 옛 값 true 도 False 로 남는다",
        str(mw._prefs.get("restore_screenshots")))

    # ── E ──
    st = mw._ensure_page_meta_store()
    st.set_drawings(str(pdf), 0, [{"color": "#ff0000", "width": 12, "alpha": 100, "points": [[0.05, 0.5], [0.95, 0.5]]}])
    st.save()
    b1 = mw._baked_src(str(pdf))
    st.set_drawings(str(pdf), 0, [{"color": "#0000ff", "width": 12, "alpha": 100, "points": [[0.05, 0.3], [0.95, 0.3]]}])
    st.save()
    b2 = mw._baked_src(str(pdf))
    chk(b1 != str(pdf) and b2 != str(pdf) and b1 != b2, "E 준비 — 두 번 구웠다", str((b1, b2)))
    chk(not os.path.exists(b1) and os.path.exists(b2), "E 꾸밈을 바꿔 다시 구우면 옛 구운 사본은 지워진다",
        str((os.path.exists(b1), os.path.exists(b2))))
    chk(len([k for k in mw._baked_cache if k[0] == str(pdf)]) == 1, "E 굽기 캐시에 그 원본 항목은 하나",
        str(len(mw._baked_cache)))
    mw.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(str(tmp), ignore_errors=True)

print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
