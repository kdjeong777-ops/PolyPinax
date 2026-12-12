# -*- coding: utf-8 -*-
"""261211-75(PDF 번역·요약 SOT §9.2 '반쯤 쓴 파일을 남기지 않는다', 점검 261211-72 K22)

번역 docx 를 대상에 바로 쓰고 [번역·요약] 창이 예외를 삼켜, 쓰다 멈추면 반쯤 쓴 파일이 알림 없이 남을 수 있었다.

A build_docx — 쓰다 멈추면 대상·`.part` 둘 다 남지 않고 예외가 올라온다 · 잘 쓰면 대상만 남는다
B [번역·요약] 작업 스레드(`_TransWorker.run`, API·용어집은 가짜) — 저장이 실패하면 done 의 저장 실패 글이 차고 파일이 남지 않는다
C 창 `_on_trans` — 저장 실패 글이 정보 줄에 보인다(‘완료’ 만이 아니다)
"""
import os, sys, tempfile, shutil
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QApplication
QStandardPaths.setTestModeEnabled(True)
app = QApplication.instance() or QApplication(sys.argv)

import docx.document
from viewer.study import export_translation as ex

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


_real_save = docx.document.Document.save


def _broken_save(self, path):
    with open(path, "wb") as f:              # 반쯤 쓰다가 멈춘 꼴
        f.write(b"PK\x03\x04half")
    raise OSError("disk full (test)")


tmp = tempfile.mkdtemp(prefix="pp_k22_")
try:
    # ── A ──
    out = os.path.join(tmp, "a_번역.docx")
    docx.document.Document.save = _broken_save
    raised = False
    try:
        ex.build_docx(out, title="t", translation="본문")
    except OSError:
        raised = True
    finally:
        docx.document.Document.save = _real_save
    chk(raised, "A 쓰다 멈추면 예외가 올라온다")
    chk(not os.path.exists(out), "A 반쯤 쓴 대상 파일이 남지 않는다", repr(os.listdir(tmp)))
    chk(not any(n.endswith(".part") for n in os.listdir(tmp)), "A 임시 .part 도 남지 않는다", repr(os.listdir(tmp)))
    ok_out = os.path.join(tmp, "b_번역.docx")
    ex.build_docx(ok_out, title="t", translation="본문")
    chk(os.path.exists(ok_out) and os.path.getsize(ok_out) > 1000, "A 잘 쓰면 대상이 있다")
    chk(not os.path.exists(ok_out + ".part"), "A 잘 쓴 뒤 .part 없음")

    # ── B ──
    from viewer.widgets import translate_dialog as td
    from viewer.study import glossary_build as gb, summarize as sm, dict_store as dsm
    src_dir = os.path.join(tmp, "src")
    os.makedirs(src_dir)
    src = os.path.join(src_dir, "paper.pdf")
    import fitz
    d = fitz.open(); d.new_page().insert_text((72, 72), "Asphalt paper"); d.save(src); d.close()

    class _NoStore:
        def __init__(self, *a, **k):
            raise RuntimeError("no store in test")
    patches = [(dsm, "DictStore", _NoStore), (gb, "build_glossary_with_auto", lambda *a, **k: []),
               (td.tapi, "translate_text_debug", lambda *a, **k: ("번역문", ["ok"])),
               (sm, "citation_apa_debug", lambda *a, **k: ("", [])), (sm, "summarize_debug", lambda *a, **k: ("", [])),
               (sm, "assemble", lambda c, s, t: t), (ex, "docx_to_pdf", lambda a, b: (False, "no word"))]
    saved = [(m, n, getattr(m, n)) for m, n, _v in patches]
    for m, n, v in patches:
        setattr(m, n, v)
    got = []
    w = td._TransWorker("k", "text", "m", "api", source_path=src)
    w._build_assets = lambda folder, name: ([], [])
    w.done.connect(lambda *a: got.append(a))
    docx.document.Document.save = _broken_save
    try:
        w.run()                                 # 같은 스레드에서 바로(신호는 바로 이어짐)
    finally:
        docx.document.Document.save = _real_save
        for m, n, v in saved:
            setattr(m, n, v)
    args = got[0] if got else ()
    chk(len(args) >= 6 and "disk full" in str(args[5]), "B 저장 실패 글이 done 에 실린다", repr(args[2:]))
    left = [n for n in os.listdir(src_dir) if n.endswith((".docx", ".part"))]
    chk(not left, "B 반쯤 쓴 docx·.part 가 남지 않는다", repr(left))

    # ── C ──
    dlg = td.TranslatePocDialog({}, None)
    try:
        dlg._on_trans("번역문", ["ok"], "", "", [], "OSError: disk full (test)")
        txt = dlg.info.text()
    except TypeError as e:
        txt = "TypeError " + str(e)
    chk("disk full" in txt, "C 정보 줄에 저장 실패가 보인다", repr(txt))
    dlg.close()
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
