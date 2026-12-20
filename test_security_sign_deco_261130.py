# -*- coding: utf-8 -*-
"""261130-10: 꾸민 PDF 에 전자서명하면 꾸밈이 사라지던 결함 (보안 SOT §3.5·§3.10, 편집 꾸밈 SOT, 책갈피창·저장 SOT §4.7.16).

결함: 꾸밈은 앱 기록(옆 파일 page_meta.json)이 원본이고, '저장' 은 그 사본을 PDF 의 'PolyPDF' 레이어(OCG)로 넣는다.
PolyPDF 화면은 그 레이어를 끈다(옆 파일 꾸밈과 두 번 그려지지 않게). 서명 결과는 **새 파일**(`<이름>_서명.pdf`)이라
옆 파일 꾸밈이 없다 → PolyPDF 로 서명 파일을 열면 꾸밈이 하나도 보이지 않았다(레이어는 꺼지고, 그려 줄 옆 파일 꾸밈도 없음).
'그대로 서명' 을 고르면 꾸밈은 서명 파일에 아예 들어가지 않았다.

실제 MainWindow·[서명 확정] 길(가짜 Hello·가짜 서명 창), 오프스크린, 실제 설정 폴더를 쓰지 않는다(검사 작성 SOT §14.7.2).
A. 꾸밈 → 서명 단추 차례(사전 점검 '저장하고 서명' → 자리 → [서명 확정]) → 서명 파일을 PolyPDF 가 연 화면(본문 문서)에
   꾸밈이 보인다(수정 전 실패 — 레이어가 꺼져 사라짐)
B. 같은 파일을 다른 뷰어처럼(레이어를 끄지 않고) 그려도 보인다 · 서명은 유효
C. 서명 파일의 꾸밈은 굽힌 내용(PolyPDF 레이어가 아님) — 레이어를 꺼도 사라지지 않는다 · 원본은 종전대로 레이어 사본
D. '그대로 서명'(원본을 저장하지 않음) 도 화면에 보이던 꾸밈이 서명 파일에 들어간다 · 원본 바이트 그대로(수정 전 실패)
E. 자리만 먼저 놓고 [서명 확정] 에서 처음 '저장하고 서명' → 확정이 멈추지 않는다(수정 전 `document closed`)
"""
import os, sys, shutil, time, hashlib, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["POLYPDF_FAKE_HELLO"] = "1"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import fitz
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QRectF
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox, QDialog

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_sign_deco_%d" % os.getpid())
import modal_guard
guard = modal_guard.install(label=lambda: "서명 꾸밈", echo=False)
from viewer import sign_core as sc, sign_store as st, sign_drafts as sdr, pdf_mirror as pm

fails = []
PW = "Sign-Test-2026!"
RED = {"shape": "rect", "rect": [0.05, 0.05, 0.30, 0.12], "color": "#ff0000", "fill": "full", "width": 2, "alpha": 100}


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def spin(sec=0.3):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def red_ratio(doc, pno=0, frac=(0.07, 0.06, 0.28, 0.11)):
    """그 쪽의 꾸밈 자리(쪽 비율)에서 빨간 화소 비율."""
    page = doc[pno]
    pix = page.get_pixmap(matrix=fitz.Matrix(0.5, 0.5), alpha=False)
    x0, y0, x1, y1 = (int(frac[0] * pix.width), int(frac[1] * pix.height), int(frac[2] * pix.width), int(frac[3] * pix.height))
    n = red = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b = pix.pixel(x, y)[:3]
            n += 1
            red += (r > 200 and g < 80 and b < 80)
    return red / max(n, 1)


def red_file(path, hide=False):
    with fitz.open(str(path)) as d:
        if hide:
            pm.hide_for_view(d)
        return red_ratio(d)


tmp = Path(tempfile.mkdtemp(prefix="signdeco_"))
try:
    pfx, info = sc.create_id("홍길동", PW)
    st.add_id(pfx, info)
    from viewer import sign_hello as sh
    sh.store(info.fp, PW)
    st.set_id_flag(info.fp, hello=True)
    d_ = st.load(); d_["appearance"]["show_image"] = False; st.save(d_)   # 그림 없는 서명(그림 물음을 건너뛴다)

    src = tmp / "folder"; src.mkdir()
    a_path = src / "계약서.pdf"
    b_path = src / "견적서.pdf"
    e_path = src / "확인서.pdf"
    for p_ in (a_path, b_path, e_path):
        d = fitz.open()
        for i in range(2):
            pg = d.new_page(width=595, height=842)
            pg.insert_text((72, 300), "Page %d contract text" % (i + 1), fontsize=18)
        d.save(str(p_)); d.close()

    from viewer.app import MainWindow
    import viewer.widgets.sign_dialogs as sdlg
    import test_fixtures as _TFX; _TFX.autotag_off()
    mw = MainWindow(); mw._skip_save_on_close = True
    mw.resize(1200, 900); mw.show(); spin(0.3)
    mw.open_folder(str(src)); spin(0.8)

    picked = {}
    QMessageBox.exec = lambda self: (setattr(self, "_pick", next((b for b in self.buttons() if picked.get("text") and picked["text"] in b.text()), None)), 0)[1]
    QMessageBox.clickedButton = lambda self: getattr(self, "_pick", None)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a, **k: print("   [info]", a[2] if len(a) > 2 else a))
    QMessageBox.warning = staticmethod(lambda *a, **k: print("   [warning]", a[1:3] if len(a) > 2 else a))

    class _Dlg(sdlg.SignDialog):
        def exec(self):
            self._sign()
            return QDialog.DialogCode.Accepted
    sdlg.SignDialog = _Dlg

    class _Unlock(sdlg.SignUnlockDialog):
        def exec(self):
            self._hello()
            return QDialog.DialogCode.Accepted
    sdlg.SignUnlockDialog = _Unlock

    def sign_with_deco(path, answer, first_check=True):
        """꾸밈 → (서명 단추처럼) 사전 점검 → 자리 → [서명 확정]. first_check=False 면 확정 때 처음 묻는다."""
        mw._edit_dirty = False                   # 앞 파일 꾸밈은 아래에서 저장소에 바로 썼다 — 남은 표시로 '떠나기 전 저장' 을 묻지 않게(261211-214)
        mw.open_pdfs([str(path)]); spin(0.5)
        _TFX.wait_main_open(mw)
        mv = mw.main_view
        mv.go_to_page(0); spin(0.2)
        mw._on_edit_mode_toggled(True); spin(0.2)
        mv._page_strokes = [dict(RED)]
        mv._save_page_strokes(); mw._ensure_page_meta_store().save(); spin(0.1)
        mw._on_edit_mode_toggled(False); spin(0.2)
        chk(red_ratio(mv._doc.doc) < 0.05, "준비 %s — 본문 문서 자체에는 꾸밈이 없다(꾸밈은 위에 그린다)" % path.name)
        picked["text"] = answer
        if first_check:                          # `action_sign_pdf` 가 자리를 놓기 전에 하는 사전 점검(§3.5)
            mw._sign_preflight(str(path)); spin(0.5)
            mv = mw.main_view
        mw._sign_pending = str(path); mw._sign_pending_mode = "sign"
        z = mv._zoom
        mw._on_sign_region(QRectF(300 * z, 600 * z, 450 * z, 660 * z), view=mv)
        spin(0.3)
        chk(len(sdr.drafts(path)) == 1, "준비 %s — 서명 자리 하나" % path.name)
        mv.sign_draft_band.btn_confirm.click()
        spin(2.0)
        return src / (path.stem + "_서명.pdf")

    # A·B·C — '저장하고 서명'
    out = sign_with_deco(a_path, "저장하고 서명")
    chk(out.exists(), "A0 서명 파일이 생겼다", str(list(src.iterdir())))
    mv = mw.main_view
    chk(str(mv.current_file() or "") == str(out), "A1 서명 파일을 연다", str(mv.current_file()))
    chk(red_ratio(mv._doc.doc) > 0.6, "A 서명 파일을 PolyPDF 로 열면 꾸밈이 보인다", "%.2f" % red_ratio(mv._doc.doc))
    chk(red_file(out) > 0.6, "B 다른 뷰어(레이어를 끄지 않음)에서도 꾸밈이 보인다", "%.2f" % red_file(out))
    rep = sc.verify_pdf(str(out), st.trusted())
    chk(len(rep.sigs) == 1 and rep.worst == sc.OK_TRUSTED, "B2 서명은 유효", str([(s.field, s.state) for s in rep.sigs]))
    chk(red_file(out, hide=True) > 0.6, "C 서명 파일의 꾸밈은 굽힌 내용 — PolyPDF 레이어를 꺼도 남는다", "%.2f" % red_file(out, hide=True))
    chk(red_file(a_path, hide=True) < 0.05 and red_file(a_path) > 0.6,
        "C2 원본은 종전대로 '저장' 사본(레이어) — 레이어를 끄면 안 보인다(옆 파일 꾸밈이 원본)")

    # D — '그대로 서명'(원본을 저장하지 않음)
    b_sha = sha(b_path)
    out_b = sign_with_deco(b_path, "그대로 서명")
    chk(out_b.exists(), "D0 서명 파일이 생겼다", str(list(src.iterdir())))
    chk(sha(b_path) == b_sha, "D1 '그대로 서명' — 원본 바이트 그대로")
    chk(red_file(out_b) > 0.6 and red_file(out_b, hide=True) > 0.6, "D 화면에 보이던 꾸밈이 서명 파일에 들어간다(굽힘)",
        "%.2f %.2f" % (red_file(out_b), red_file(out_b, hide=True)))
    rep = sc.verify_pdf(str(out_b), st.trusted())
    chk(len(rep.sigs) == 1 and rep.worst == sc.OK_TRUSTED, "D2 서명은 유효", str([(s.field, s.state) for s in rep.sigs]))

    # E — 자리만 먼저 놓고 [서명 확정] 에서 처음 '저장하고 서명'(저장이 본문 문서를 다시 연다)
    out_e = sign_with_deco(e_path, "저장하고 서명", first_check=False)
    chk(out_e.exists(), "E [서명 확정] 의 '저장하고 서명' 뒤에도 확정이 멈추지 않는다(수정 전 document closed)", str(list(src.iterdir())))
    chk(out_e.exists() and red_file(out_e, hide=True) > 0.6, "E2 그 서명 파일에도 꾸밈이 구워져 있다")
    mw._confirm_close_edit = lambda: True
    mw.close(); spin(0.2)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    shutil.rmtree(str(tmp), ignore_errors=True)

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
