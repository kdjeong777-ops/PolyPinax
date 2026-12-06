# -*- coding: utf-8 -*-
"""261205-55(형식 변환 SOT §1.8 덧붙임, 사용자 지시 2026-12-06 "일반 Word 변환의 JPEG 누락도 고쳐"):
JFIF·EXIF 머리 없는 JPEG(SOI 바로 뒤가 DQT — PDF 안 사진에 흔하다)를 python-docx 가 몰라 Word 변환에서 그 사진이 조용히 빠졌다.

A Word(원본 모양) — 그 사진이 들어가고, 바이트는 원본 JPEG(+ JFIF 머리, 다시 압축 없음)
B Word(줄잇기) — 같다
C `docx_writer.word_image` — 머리 없는 JPEG 에 JFIF 머리, PNG·보통 JPEG 는 그대로, python-docx 가 못 읽는 것은 PNG
수정 전 코드로 실패(사진 0장).
"""
import os, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_jpeg_%d" % os.getpid())

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def jpegs():
    """(보통 JPEG, JFIF 머리를 뺀 JPEG)."""
    import fitz
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 160, 100), False)
    pix.clear_with(150)
    data = pix.tobytes("jpeg")
    k = 2
    while data[k] == 0xFF and data[k + 1] in (0xE0, 0xE1):
        k += 2 + int.from_bytes(data[k + 2:k + 4], "big")
    bare = data[:2] + data[k:]
    assert bare[2:4] == b"\xff\xdb", bare[:6]
    return data, bare


root = Path(tempfile.mkdtemp(prefix="polypdf_jpeg_"))
try:
    import fitz
    from docx import Document
    from viewer import convert
    full, bare = jpegs()
    src = root / "photo.pdf"
    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((72, 72), "The photograph below shows the specimen.", fontsize=11)
    pg.insert_image(fitz.Rect(100, 120, 400, 300), stream=bare)
    pg.insert_text((72, 340), "The text after the photograph continues here.", fontsize=11)
    doc.save(str(src))
    doc.close()
    for tag, key in (("A", "docx_shape"), ("B", "docx_edit")):
        out = convert.run(str(src), key, None, out_dir=str(root / key))
        D = Document(str(out))
        blobs = [r.target_part.blob for r in D.part.rels.values() if "image" in r.reltype]
        chk(len(blobs) == 1, "%s %s — JFIF 없는 JPEG 사진이 들어간다" % (tag, key), str(len(blobs)))
        chk(blobs and blobs[0][:4] == b"\xff\xd8\xff\xe0" and blobs[0].endswith(bare[2:]),
            "%s %s — 원본 JPEG 바이트 + JFIF 머리(다시 압축 없음)" % (tag, key), str(blobs[0][:8] if blobs else None))

    # ── C 공용 도우미 ──
    from viewer.convert import docx_writer as dw
    got = getattr(dw, "word_image", None)
    chk(got is not None, "C word_image 가 있다")
    if got is not None:
        g = got(bare)
        chk(g[:4] == b"\xff\xd8\xff\xe0" and g[2:2 + len(dw.JFIF_APP0)] == dw.JFIF_APP0 and g.endswith(bare[2:]),
            "C 머리 없는 JPEG 에 JFIF 머리만", str(g[:8]))
        chk(got(full) == full, "C 보통 JPEG 는 그대로")
        png = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20), False).tobytes("png")
        chk(got(png) == png, "C PNG 는 그대로")
        pam = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 20), False).tobytes("pam")
        g2 = got(pam)
        chk(g2[:8] == b"\x89PNG\r\n\x1a\n", "C python-docx 가 못 읽는 그림은 PNG 로", str(g2[:8]))
finally:
    shutil.rmtree(root, ignore_errors=True)

print()
if fails:
    print("=== FAILURE (%d) ===" % len(fails))
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("=== ALL PASS ===")
sys.stdout.flush(); os._exit(0)
