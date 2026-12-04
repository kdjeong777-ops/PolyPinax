# -*- coding: utf-8 -*-
"""261204-4: 변환 배경 그림(형식 변환 SOT §1.6 '메모리')은 쓰는 때 꺼낸다 — 쪽 수만큼 한꺼번에 쥐지 않는다.

종전 `layout.backgrounds` 는 대상 쪽 전체의 배경 그림 바이트를 쓰기 전에 한꺼번에 올렸다 — 쪽마다 다른 바탕 그림(번역본 등,
글자층 있는 쪽의 `BG_MIN_AREA` 이상 그림)이면 쪽 수만큼 늘었다(실측 30쪽 20 MB).
  A  `backgrounds` 결과에 그림 바이트가 없고, 부른 뒤 쥔 메모리 < 그림 총량의 40%(`BG_IMG_CACHE` 개만 기억, 종전 ≈ 100%)
  B  `bg_image` 가 항목마다 바이트를 돌려주고, 기억은 `BG_IMG_CACHE` 개를 넘지 않는다
  C  Word·HWPX 변환에 배경이 쪽마다 그대로 — Word 머리글 '글 뒤로' 그림·HWPX 바탕쪽 그림이 쪽 수만큼
**수정 전 코드로 A·B 실패.**
"""
import os, re, shutil, sys, tempfile, tracemalloc, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import fitz
from viewer import convert
from viewer.convert import layout, source

fails = []
N = 32                       # 쪽 수 — 쪽마다 다른 바탕 그림(기억 8 개의 네 배)
IMG_W, IMG_H = 150, 200      # 압축 안 되는 잡음(약 90 KB)


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def make_pdf(path):
    d = fitz.open()
    for k in range(N):
        p = d.new_page(width=595, height=842)
        pix = fitz.Pixmap(fitz.csRGB, IMG_W, IMG_H, os.urandom(IMG_W * IMG_H * 3), False)
        p.insert_image(p.rect, pixmap=pix)                  # 쪽 전체 바탕 그림(글자층 있는 쪽 → 배경 ②)
        for j in range(12):
            p.insert_text((60, 90 + j * 32), "Translated body line %d on page %d" % (j, k), fontsize=11)
    d.save(path)
    d.close()


def main():
    tmp = tempfile.mkdtemp(prefix="bgmem261204_")
    try:
        pdf = os.path.join(tmp, "bg.pdf")
        make_pdf(pdf)
        from viewer.text_extract2 import has_text_layer  # noqa: F401 — 불러오기 메모리는 재지 않게
        with source.PageSource(pdf) as ps:
            layout.backgrounds(ps, [0])
            ps._bg = None
            if hasattr(ps, "_bg_img"):
                ps._bg_img = None
            total = 0
            for k in range(N):
                for it in ps.doc.load_page(k).get_images(full=True):
                    got = ps.doc.extract_image(int(it[0]))
                    total += len((got or {}).get("image") or b"")
            tracemalloc.start()
            bg = layout.backgrounds(ps, list(range(N)))
            held, _peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            items = [b for v in bg.values() for b in v]
            chk(len(bg) == N, "A 쪽마다 바탕 그림이 배경으로", str(len(bg)))
            chk(not any("data" in b for b in items), "A 결과에 그림 바이트가 없다(쓰는 때 꺼낸다)")
            chk(held < total * 0.4, "A 부른 뒤 쥔 메모리 < 그림 총량의 40%(종전 ≈ 100%)",
                "%.1f MB / %.1f MB" % (held / 1e6, total / 1e6))
            # B
            fn = getattr(layout, "bg_image", None)
            chk(callable(fn), "B layout.bg_image 가 있다")
            if callable(fn):
                ok = all((fn(ps, b) or (b"",))[0] for b in items)
                chk(ok, "B 항목마다 그림 바이트를 꺼낸다")
                cache = getattr(ps, "_bg_img", None) or {}
                chk(len(cache) <= layout.BG_IMG_CACHE, "B 기억은 BG_IMG_CACHE 개 이하", str(len(cache)))
        # C. 변환 결과에 배경이 쪽마다
        dst = convert.run(pdf, "docx_shape")
        z = zipfile.ZipFile(dst)
        heads = [z.read(n).decode("utf-8") for n in z.namelist() if re.match(r"word/header\d*\.xml$", n)]
        n_behind = sum(x.count('behindDoc="1"') for x in heads)
        z.close()
        chk(n_behind >= N, "C Word 머리글 '글 뒤로' 배경 그림이 쪽마다", "%d / %d" % (n_behind, N))
        os.remove(dst)
        dst = convert.run(pdf, "hwpx_shape")
        z = zipfile.ZipFile(dst)
        masters = [z.read(n).decode("utf-8") for n in z.namelist() if "masterpage" in n.lower() and n.endswith(".xml")]
        z.close()
        n_pic = sum(m.count("<hp:pic") for m in masters)
        chk(n_pic >= N, "C HWPX 바탕쪽 배경 그림이 쪽마다", "%d / %d" % (n_pic, N))
        os.remove(dst)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("\n" + ("ALL PASS" if not fails else f"FAIL {len(fails)}: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)
