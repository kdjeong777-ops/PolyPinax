# -*- coding: utf-8 -*-
"""261204-5: HWPX 저장 메모리 — 그림 바이트는 python-hwpx 밖에 두고 저장 뒤 흘려 넣는다(형식 변환 SOT §1.6 '메모리'·§4.2).

사용자 원문(2026-12-04): "hwp저장 메모리 관련 수정해". python-hwpx 6.6 은 그림을 패키지에 쥐고 저장 때 전체 zip 을 메모리에서 만들어
검증해 최대 메모리가 그림 총량의 약 4 배였다(실측 30쪽·그림 20 MB → 82.9 MB).
  A  쪽마다 다른 그림(압축 안 되는 잡음) 문서의 HWPX 변환 최대 메모리(tracemalloc) < 그림 총량의 2 배(종전 ≈ 4 배)
  B  결과의 BinData 가 원본 그림 바이트 그대로 — 자리표(1×1) 그림이 남지 않는다, manifest·본문 참조가 모두 있다
  C  같은 그림(다른 쪽·다른 자리)은 BinData 하나를 함께 쓴다
  D  임시 파일(`.part.hwpx`·임시 폴더)이 남지 않는다
  E  변환의 자기 pdfplumber 문서(`PageSource.tables`)가 쪽마다 읽은 개체(그림 스트림)를 파일 끝까지 쥐지 않는다
**수정 전 코드로 A·C·E 실패.**
"""
import glob, hashlib, os, re, shutil, sys, tempfile, tracemalloc, zipfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths
QStandardPaths.setTestModeEnabled(True)
import fitz
from viewer import convert

fails = []
N = 24
IMG_W, IMG_H = 400, 500          # 압축 안 되는 잡음(약 600 KB) — 고정 사용량보다 그림 몫이 크게


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def noise_png(w, h):
    return fitz.Pixmap(fitz.csRGB, w, h, os.urandom(w * h * 3), False).tobytes("png")


def make_pdf(path):
    """쪽마다 다른 바탕 그림 + 글. 1쪽·4쪽에는 같은 작은 그림을 다른 자리에(되풀이 배경이 아닌 본문 그림)."""
    logo = noise_png(80, 60)
    d = fitz.open()
    for k in range(N):
        p = d.new_page(width=595, height=842)
        p.insert_image(p.rect, stream=noise_png(IMG_W, IMG_H))
        if k in (1, 4):
            y = 600 if k == 1 else 650
            p.insert_image(fitz.Rect(400, y, 520, y + 90), stream=logo)
        for j in range(12):
            p.insert_text((60, 90 + j * 32), "Translated body line %d on page %d" % (j, k), fontsize=11)
    d.save(path)
    d.close()
    return hashlib.sha1(logo).hexdigest()


def main():
    tmp = tempfile.mkdtemp(prefix="hwpxmem261204_")
    try:
        pdf = os.path.join(tmp, "m.pdf")
        make_pdf(pdf)
        d = fitz.open(pdf)
        originals = {}
        for k in range(N):
            for it in d.load_page(k).get_images(full=True):
                x = d.extract_image(int(it[0]))
                originals[hashlib.sha1(x["image"]).hexdigest()] = len(x["image"])
        d.close()
        total = sum(originals.values())
        os.remove(convert.run(pdf, "hwpx_shape", [0]))           # 불러오기 메모리는 재지 않게
        before = set(glob.glob(os.path.join(tempfile.gettempdir(), "polypdf_hwpx_*")))
        tracemalloc.start()
        dst = convert.run(pdf, "hwpx_shape")
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        chk(peak < total * 2.0, "A HWPX 변환 최대 메모리 < 그림 총량의 2 배(종전 ≈ 4 배)",
            "%.1f MB / %.1f MB" % (peak / 1e6, total / 1e6))
        z = zipfile.ZipFile(dst)
        names = [n for n in z.namelist() if n.startswith("BinData/")]
        sizes = {n: z.getinfo(n).file_size for n in names}
        hashes = {n: hashlib.sha1(z.read(n)).hexdigest() for n in names}
        hpf = z.read("Contents/content.hpf").decode("utf-8")
        secs = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("Contents/") and n.endswith(".xml"))
        z.close()
        chk(names and all(s > 600 for s in sizes.values()), "B 자리표(1×1) 그림이 남지 않는다", str(sorted(sizes.values())[:4]))
        chk(all(h in originals for h in hashes.values()), "B BinData 가 원본 그림 바이트 그대로")
        chk(set(originals) <= set(hashes.values()), "B 원본 그림이 모두 들어 있다", "%d / %d" % (len(set(hashes.values())), len(originals)))
        chk(all(n in hpf for n in names), "B manifest 에 모든 그림")
        ids = {n.split("/")[1].split(".")[0] for n in names}
        chk(all(re.search(r'binaryItemIDRef="%s"' % i, secs) for i in ids), "B 본문·바탕쪽이 모든 그림을 참조")
        chk(len(names) == len(set(hashes.values())), "C 같은 그림은 BinData 하나", "%d BinData, %d 가지" % (len(names), len(set(hashes.values()))))
        left = [p for p in glob.glob(os.path.join(tempfile.gettempdir(), "polypdf_hwpx_*")) if p not in before]
        chk(not os.path.exists(str(dst) + ".part.hwpx") and not left, "D 임시 파일이 남지 않는다", str(left))
        os.remove(dst)
        # E. 변환의 자기 pdfplumber 문서(`PageSource.tables`)가 쪽마다 읽은 개체(그림 스트림)를 파일 끝까지 쥐지 않는다
        #    (다른 경로 사본 — 표 결과 캐시가 걸리지 않게)
        from viewer.convert import source
        pdf2 = os.path.join(tmp, "m2.pdf")
        shutil.copy(pdf, pdf2)
        with source.PageSource(pdf2) as ps:
            ps.tables(0)
            tracemalloc.start()
            for k in range(1, N):
                ps.tables(k)
            held, _p = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            n_obj = len(getattr(getattr(ps._plumb, "doc", None), "_cached_objs", {}) or {})
        chk(held < total * 0.3, "E 표 읽기 뒤 쥔 메모리 < 그림 총량의 30%(개체 캐시를 쪽마다 비움)",
            "%.1f MB / %.1f MB, 캐시 개체 %d" % (held / 1e6, total / 1e6, n_obj))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("\n" + ("ALL PASS" if not fails else f"FAIL {len(fails)}: " + "; ".join(fails)))
    sys.exit(1 if fails else 0)
