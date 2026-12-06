"""261204-27 (다국어 SOT §8 '사용법 도움말' — 도움말 PDF, 사용자 결정 '앱이 그 자리에서 만들기')

A. `help_dialog.usage_pdf` 가 ko·en 사용법을 PDF 로 만든다 — 쪽이 여럿, 글자를 꺼낼 수 있고(검색 가능), 그 언어 도움말이다
B. `<h3>` 절마다 PDF 책갈피가 하나씩, 같은 이름·같은 차례, 쪽 번호가 줄지 않는다
C. 실제 사용법 창에 [PDF 로 열기]·[PDF 로 저장] 단추 — 열기는 임시 폴더에 만들고 새 창 한 길(`new_window.launch`, `--new-window` 와 그 파일)로
D. 저장은 고른 자리에 쓰고 `.part` 를 남기지 않는다
E. (261205-43) 열기 임시 PDF 는 `%TEMP%\PolyPinax_help` 한 곳 — 리더가 잡고 있으면 새 이름으로 만들고, 놓은 것은 다음 열기 때 지운다
   (수정 전 코드는 잡힌 같은 파일에 다시 써서 '만들지 못했습니다' — E 가 실패한다)
F. (261205-93, 응답성 SOT §4 ⑥) 단추를 누르면 바로 돌아오고 PDF 는 배경 스레드에서(`help_pdf.HtmlPdfWorker`) — 만드는 동안 두 단추 꺼짐, 끝나면 켜짐
   (수정 전 코드는 메인에서 다 만든 뒤 돌아와 F 가 실패한다 — 처음 한 번 글꼴 읽기로 2~3.8초 섰다)
G. (261207-5, 점검 261205-99 F1) 만드는 중에 창을 닫아 지워도(run_modal 의 deleteLater·gc) 늦은 결과가 지운 단추를 건드리지 않고 새 창도 열지 않는다
   (수정 전 코드는 클로저가 지운 단추를 건드려 RuntimeError, 끝만 메서드로 바꾸면 창의 _keep 과 함께 도는 QThread 가 지워져 죽는다)
글꼴: 오프스크린 Qt 는 글꼴이 없어 글자가 네모가 된다 — `QT_QPA_FONTDIR` 로 Windows 글꼴을 준다(test_i18n_settings_layout 과 같음).
수정 전 코드(261204-27 전 help_dialog)에는 `usage_pdf`·단추가 없어 A~D 가 실패한다.
"""
import os, sys, re, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
os.environ.pop("POLYPDF_LANG", None)
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton

app = QApplication.instance() or QApplication(sys.argv[:1])
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


tmp = Path(tempfile.mkdtemp(prefix="polypdf_help_pdf_"))
try:
    import fitz
    from viewer import i18n, new_window
    from viewer.widgets import help_dialog as hd

    for code, title in (("ko", "PolyPinax 사용법"), ("en", "Using PolyPinax")):
        i18n.install(None, code)
        html = hd.usage_html()
        heads = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", h)).strip()
                 for h in re.findall(r"<h3[^>]*>(.*?)</h3>", html, flags=re.S)]
        out = tmp / ("help_%s.pdf" % code)
        n = hd.usage_pdf(str(out))
        d = fitz.open(str(out))
        try:
            # ── A ──
            chk(out.is_file() and n == d.page_count and n >= 5, "A [%s] PDF 를 여러 쪽으로 만들었다" % code, str(n))
            first = d[0].get_text()
            chk(title in first, "A [%s] 첫 쪽에 그 언어 도움말 제목(글자를 꺼낼 수 있음)" % code, first[:60])
            chk(not (tmp / ("help_%s.pdf.part" % code)).exists(), "A [%s] 임시 .part 를 남기지 않는다" % code)
            # ── B ──
            toc = d.get_toc()
            chk([t[1] for t in toc] == heads, "B [%s] <h3> 절마다 책갈피 하나, 같은 이름·차례" % code,
                "%d/%d" % (len(toc), len(heads)))
            pages = [t[2] for t in toc]
            chk(pages == sorted(pages) and all(1 <= p <= d.page_count for p in pages),
                "B [%s] 책갈피 쪽 번호가 차례대로·범위 안" % code, str(pages))
        finally:
            d.close()

    # ── C ──
    import time

    def wait_pdf(d, limit=60.0):
        """261205-93: PDF 는 배경 스레드에서 — 다 될 때까지 이벤트를 돌린다(단추가 다시 켜질 때까지)."""
        t = time.monotonic()
        while getattr(d, "_busy", False) and time.monotonic() - t < limit:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()

    i18n.install(None, "ko")
    dlg = hd.HelpDialog()
    names = [b.text() for b in dlg.findChildren(QPushButton)]
    chk("PDF 로 열기" in names and "PDF 로 저장" in names, "C 사용법 창에 PDF 단추 둘", str(names))
    seen = []
    real_launch = new_window.launch
    new_window.launch = lambda args: (seen.append(list(args)), True)[1]
    try:
        dlg._open_pdf()
        # ── F (261205-93, 응답성 SOT §4 ⑥) — 단추를 누르면 바로 돌아오고 PDF 는 배경에서: 돌아온 때는 아직 만드는 중, 단추는 꺼짐 ──
        chk(getattr(dlg, "_busy", False) and not seen and not dlg.btn_pdf_open.isEnabled() and not dlg.btn_pdf_save.isEnabled(),
            "F [PDF 로 열기] 는 메인을 세우지 않는다 — 돌아온 때 아직 만드는 중·두 단추 꺼짐", str(seen))
        wait_pdf(dlg)
        chk(dlg.btn_pdf_open.isEnabled() and dlg.btn_pdf_save.isEnabled(), "F 다 만들면 두 단추가 다시 켜진다")
    finally:
        new_window.launch = real_launch
    want = os.path.join(tempfile.gettempdir(), hd.TEMP_SUBDIR, hd.pdf_name("ko"))   # 261205-43: 임시 PDF 는 한 폴더에
    chk(len(seen) == 1 and "--new-window" in seen[0] and any(os.path.normcase(a) == os.path.normcase(want) for a in seen[0]),
        "C [PDF 로 열기] 는 임시 폴더 PDF 를 새 창 한 길로", str(seen))
    chk(os.path.isfile(want) and fitz.open(want).page_count >= 5, "C 열기 전에 PDF 를 만들어 두었다")

    # ── D ──
    target = tmp / "저장" / "도움말.pdf"
    target.parent.mkdir()
    real_get, real_info = QFileDialog.getSaveFileName, QMessageBox.information
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(target)[:-4], "PDF (*.pdf)"))   # 확장자 없이 골라도 .pdf
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    try:
        dlg._save_pdf()
        wait_pdf(dlg)
    finally:
        QFileDialog.getSaveFileName, QMessageBox.information = real_get, real_info
    chk(target.is_file() and fitz.open(str(target)).get_toc(), "D [PDF 로 저장] 은 고른 자리에(.pdf 붙임) 책갈피 있는 PDF")
    chk(not list(target.parent.glob("*.part")), "D .part 를 남기지 않는다")

    # ── E (261205-43, 점검 261205-27 L6) — 리더가 잡은 임시 PDF 에 다시 쓰지 않고, 놓은 것은 다음에 정리 ──
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING = 0x80000000, 1, 3
    h = k32.CreateFileW(want, GENERIC_READ, FILE_SHARE_READ, None, OPEN_EXISTING, 0, None)   # 리더처럼 — 쓰기·지우기 막음
    chk(h not in (None, wintypes.HANDLE(-1).value), "E 준비 — 첫 PDF 를 쓰기 막고 잡았다")
    warned, seen2 = [], []
    real_warn = QMessageBox.warning
    QMessageBox.warning = staticmethod(lambda *a, **k: (warned.append(a[2] if len(a) > 2 else a), QMessageBox.StandardButton.Ok)[1])
    new_window.launch = lambda args: (seen2.append(list(args)), True)[1]
    try:
        dlg._open_pdf()
        wait_pdf(dlg)
    finally:
        new_window.launch = real_launch
        QMessageBox.warning = real_warn
        k32.CloseHandle(h)
    p2 = [a for a in (seen2[0] if seen2 else []) if a.lower().endswith(".pdf")]
    chk(not warned and len(seen2) == 1, "E 잡힌 PDF 가 있어도 [PDF 로 열기] 가 실패하지 않는다", str(warned))
    chk(p2 and os.path.normcase(p2[0]) != os.path.normcase(want) and os.path.isfile(p2[0]),
        "E 새 이름으로 만들었다(잡힌 파일에 다시 쓰지 않음)", str(p2))
    new_window.launch = lambda args: True
    try:
        dlg._open_pdf()                                    # 놓인 뒤 다시 열기 — 지난 임시 PDF 들은 지운다
        wait_pdf(dlg)
    finally:
        new_window.launch = real_launch
    left = sorted(os.listdir(os.path.dirname(want)))
    chk(left == [hd.pdf_name("ko")], "E 놓인 지난 임시 PDF 는 다음 열기 때 정리 — 하나만 남음", str(left))
    dlg.close()

    # ── G (261207-5, 점검 261205-99 F1) — 만드는 중에 창을 닫아 지우면(run_modal 의 deleteLater 와 같은 길) 늦은 결과가 지운 창을 건드리지 않는다 ──
    import gc, threading
    from PyQt6.QtCore import QCoreApplication, QEvent
    built = threading.Event()
    real_worker = hd.HtmlPdfWorker

    class _Spy(real_worker):                               # 참조를 잡지 않고 '다 만들었다' 만 알린다
        def run(self):
            try:
                super().run()
            finally:
                built.set()
    errs, seen3 = [], []
    real_hook = sys.excepthook
    sys.excepthook = lambda t, v, tb: errs.append("%s: %s" % (t.__name__, v))
    hd.HtmlPdfWorker = _Spy
    new_window.launch = lambda args: (seen3.append(list(args)), True)[1]
    try:
        dlg3 = hd.HelpDialog()
        dlg3.show()
        dlg3._open_pdf()
        dlg3.close()
        dlg3.deleteLater()                                 # run_modal 이 하는 것
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        del dlg3
        gc.collect()
        t0 = time.monotonic()
        while not built.is_set() and time.monotonic() - t0 < 60:
            app.processEvents()
            time.sleep(0.02)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 1.5:                 # 늦은 done 이 메인에 닿을 시간
            app.processEvents()
            time.sleep(0.02)
    finally:
        hd.HtmlPdfWorker = real_worker
        new_window.launch = real_launch
        sys.excepthook = real_hook
    chk(built.is_set(), "G 준비 — 창을 지운 뒤에도 PDF 를 끝까지 만들었다")
    chk(not errs, "G 만드는 중에 창을 지워도 늦은 결과가 지운 창(단추)을 건드리지 않는다", str(errs))
    chk(not seen3, "G 지운 창의 늦은 결과로 새 창을 열지 않는다", str(seen3))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    from viewer import i18n as _i
    _i.install(None, "ko")
    shutil.rmtree(str(tmp), ignore_errors=True)

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
