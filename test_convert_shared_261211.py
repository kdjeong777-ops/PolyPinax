# -*- coding: utf-8 -*-
"""형식 변환 SOT §1.10 (261211-43): 여러 형식 한 번에 — 공통 분석은 한 번만, Word 자식은 다른 형식 쓰기와 동시에.

사용자 지시(2026-12-11): 여러 형식으로 한 번에 변환할 때 PDF 를 분석한 것 등 공통된 것을 함께 써서 속도를 높인다.
결정 A+B: 문서를 한 번 열어 OCR·수식 사본·글 줄·여백 판정을 함께(`convert.run_many`), pdf2docx 자식은 HWPX·PowerPoint 쓰기와 동시에.

픽스처(이 검사가 만든다 — 업무 파일 없음): 머리말·꼬리말·번호 제목·본문·표 하나가 있는 4쪽 PDF.
  A  결과가 같다 — `run_many` 로 만든 Word 원본 모양·줄잇기·HWPX 둘·PowerPoint·텍스트가 `run` 으로 형식마다 따로 만든 것과 본문 XML·글이 같다
  B  한 번 열기 — `PageSource` 를 한 번 열고, OCR 준비(`prepare_ocr`)·수식 사본(`use_math`)은 한 번, 쪽 줄 읽기(`page_lines`)는 따로 할 때의 절반 아래
  C  글 줄 기억 — 같은 열쇠로 다시 부르면 `page_lines` 를 다시 부르지 않고 사본을 준다(고쳐도 기억은 그대로), `prepare_ocr` 가 읽으면 비운다
  D  동시에 — pdf2docx 자식(`proc.run_child`)이 돌 때 HWPX 쓰기가 함께 돈다(시간이 겹친다)
  E  취소 — HWPX 쓰기 중 취소하면 `Cancelled`, 자식 줄도 멈추고 끝내지 못한 결과·사본이 남지 않는다
  F  실패 하나 — 한 형식이 실패해도 나머지 형식은 쓴다(형식마다 결과·예외)
**수정 전 코드로 A~F 실패**(`convert.run_many` 없음).
"""
import os, re, sys, tempfile, threading, time, zipfile, glob
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_convert_shared_%d" % os.getpid())
from viewer import convert

fails = []
KEYS = ["docx_shape", "docx_edit", "hwpx_shape", "hwpx_edit", "pptx_shape", "txt"]


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def build_pdf(dst):
    import fitz
    doc = fitz.open()
    words = ("The pavement layer was measured at several stations and the results are summarised in the following "
             "paragraphs with notes on method and accuracy for each section of the road ").split()
    for i in range(4):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 40), "Road Report 2026", fontsize=9)
        pg.insert_text((290, 815), str(i + 1), fontsize=9)
        y = 90
        pg.insert_text((72, y), "%d Section %d" % (i + 1, i + 1), fontsize=14, fontname="hebo")
        y += 26
        for k in range(14):
            line = " ".join(words[(k * 3 + i) % 10:(k * 3 + i) % 10 + 12])
            pg.insert_text((72, y), line, fontsize=10, color=(0.8, 0, 0) if k == 3 else (0, 0, 0))
            y += 14
        if i == 1:                                     # 선을 그은 표 하나
            x0, y0 = 72, y + 20
            for r in range(4):
                pg.draw_line((x0, y0 + r * 18), (x0 + 300, y0 + r * 18))
            for c in range(4):
                pg.draw_line((x0 + c * 100, y0), (x0 + c * 100, y0 + 54))
            for r in range(3):
                for c in range(3):
                    pg.insert_text((x0 + c * 100 + 6, y0 + r * 18 + 13), "c%d%d" % (r, c), fontsize=9)
    doc.save(dst)


def parts(path):
    """견줄 본문 — 형식마다 결과를 정하는 XML(시각·파일 이름 같은 꼬리는 빼고)."""
    if path.endswith(".txt"):
        return {"txt": open(path, "rb").read()}
    out = {}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if re.search(r"(word/(document|styles|header\d*|footer\d*)\.xml|Contents/(section\d+|header)\.xml|"
                         r"ppt/slides/slide\d+\.xml)$", n):
                # python-hwpx 는 문단·머리말 id 를 무작위로 매긴다 — 번호만 빼고 견준다
                out[n] = re.sub(rb'\b(id|idRef)="\d+"', rb'\1=""', z.read(n))
    return out


def in_thread(fn):
    box = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as e:          # noqa: BLE001
            box["e"] = e
    th = threading.Thread(target=run)
    th.start()
    while th.is_alive():
        app.processEvents()
        th.join(0.02)
    if "e" in box:
        raise box["e"]
    return box.get("v")


class Count:
    """함수 하나를 감싸 부른 수를 센다(실제 함수를 그대로 부른다)."""
    def __init__(self, owner, name):
        self.owner, self.name, self.n = owner, name, 0
        self.orig = getattr(owner, name)
        me = self

        def wrap(*a, **k):
            me.n += 1
            return me.orig(*a, **k)
        setattr(owner, name, wrap)

    def undo(self):
        setattr(self.owner, self.name, self.orig)


def check_same_and_once(src, tmp):
    from viewer import text_extract2 as tx
    from viewer.convert.source import PageSource
    sep = os.path.join(tmp, "sep")
    one = os.path.join(tmp, "one")
    os.makedirs(sep)
    os.makedirs(one)
    cl = Count(tx, "page_lines")
    co = Count(PageSource, "prepare_ocr")
    cm = Count(PageSource, "use_math")
    ce = Count(PageSource, "__enter__")
    sep_out = {}
    for k in KEYS:
        sep_out[k] = str(in_thread(lambda k=k: convert.run(src, k, None, out_dir=sep)))
    n_sep = (cl.n, co.n, cm.n, ce.n)
    cl.n = co.n = cm.n = ce.n = 0
    got = in_thread(lambda: convert._run_many_here(src, KEYS, None, out_dir=one))
    n_one = (cl.n, co.n, cm.n, ce.n)
    for c in (cl, co, cm, ce):
        c.undo()
    errs = [(k, e) for k, _o, e in got if e is not None]
    chk(not errs and [k for k, _o, _e in got] == KEYS, "A run_many 가 형식마다 결과(keys 차례·실패 없음)", repr(errs))
    for k, out, _e in got:
        if out is None:
            continue
        a = parts(sep_out[k])
        b = parts(str(out))
        diff = [n for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)]
        chk(a and not diff, "A %s 결과가 따로 변환과 같다" % k, "다름: %s" % diff[:5])
    print("   센 수(page_lines, prepare_ocr, use_math, 열기) 따로 %s · 한 번에 %s" % (n_sep, n_one))
    chk(n_one[3] == 1 and n_sep[3] == len(KEYS), "B 문서를 한 번 연다", "%s / %s" % (n_one, n_sep))
    chk(n_one[1] == 1 and n_one[2] == 1, "B OCR 준비·수식 사본은 한 번", "%s" % (n_one,))
    chk(n_one[0] * 2 <= n_sep[0], "B 쪽 줄 읽기가 따로 할 때의 절반 이하", "%d / %d" % (n_one[0], n_sep[0]))


def check_memo(src):
    from viewer import text_extract2 as tx
    from viewer.convert.source import PageSource
    with PageSource(src) as ps:
        c = Count(tx, "page_lines")
        e1 = []
        r1 = ps.lines(0, tables="omit", join=False, edges=e1)
        r1[0]["text"] = "CHANGED"
        e2 = []
        r2 = ps.lines(0, tables="omit", join=False, edges=e2)
        n_hit = c.n
        ps.lines(0, tables="omit", join=True)
        n_other = c.n
        c.undo()
    chk(n_hit == 1, "C 같은 열쇠는 page_lines 를 다시 부르지 않는다", "부른 수 %d" % n_hit)
    chk(r2[0]["text"] != "CHANGED", "C 기억은 사본 — 부르는 쪽이 고쳐도 그대로")
    chk(e1 == e2 and len(e2) > 0, "C 머리말·꼬리말 줄(edges)도 같게 채운다", "%s / %s" % (len(e1), len(e2)))
    chk(n_other == 2, "C 잇기가 다르면 다시 읽는다", "부른 수 %d" % n_other)
    # prepare_ocr 가 새로 읽으면 비운다 — OCR 엔진 대신 저장 낱말을 돌려주는 대역으로 실제 prepare_ocr 를 돈다
    import fitz
    d = fitz.open()
    d.new_page()
    p = os.path.join(os.path.dirname(src), "blank.pdf")
    d.save(p)
    with PageSource(p) as ps:
        ps.lines(0)
        before = len(ps._lines_memo)
        ws = [{"x0": 100, "y0": 100, "x1": 200, "y1": 130, "surface": "word%d" % i, "conf": 0.9} for i in range(10)]
        ps._stored_words = lambda k: ([], 0)
        from viewer.study import ocr

        class P:
            def __init__(self, *_a):
                pass

            def read(self, *_a, **_k):
                return {"words": ws, "dpi": 300, "text": "word"}
        old = ocr.LangPicker
        ocr.LangPicker = P
        try:
            n = ps.prepare_ocr([0])
        finally:
            ocr.LangPicker = old
        chk(before == 1 and n == 1 and not ps._lines_memo, "C prepare_ocr 가 읽으면 글 줄 기억을 비운다", "%d %d %d" % (before, n, len(ps._lines_memo)))


def check_parallel(src, tmp):
    from viewer.convert import proc, writers
    from viewer.convert import hwpx_writer
    log = {}
    orig_child, orig_h = proc.run_child, writers.WRITERS["hwpx_shape"]

    def child(prep, *a, **k):
        log.setdefault("child", [time.perf_counter(), None])
        try:
            return orig_child(prep, *a, **k)
        finally:
            log["child"][1] = time.perf_counter()

    def hw(*a, **k):
        log["hwpx"] = [time.perf_counter(), None]
        try:
            return orig_h(*a, **k)
        finally:
            log["hwpx"][1] = time.perf_counter()
    proc.run_child, writers.WRITERS["hwpx_shape"] = child, hw
    try:
        out = os.path.join(tmp, "par")
        got = in_thread(lambda: convert._run_many_here(src, ["docx_shape", "hwpx_shape"], None, out_dir=out))
    finally:
        proc.run_child, writers.WRITERS["hwpx_shape"] = orig_child, orig_h
    ok = all(e is None for _k, _o, e in got)
    c, h = log.get("child"), log.get("hwpx")
    chk(ok and c and h and c[0] < h[1] and h[0] < c[1], "D pdf2docx 자식과 HWPX 쓰기가 시간이 겹친다",
        "%s child=%s hwpx=%s" % (got, c, h))
    _ = hwpx_writer


def check_cancel(src, tmp):
    from viewer.convert import proc
    out = os.path.join(tmp, "cancel")
    seen = {"child_done": None}
    orig = proc.run_child

    def child(prep, on_prog, should_cancel):
        r = orig(prep, on_prog, should_cancel)
        seen["child_done"] = should_cancel()
        seen["src"] = prep["job"]["src"]
        return r
    proc.run_child = child

    def prog(i, d, n, label):
        return not (["docx_shape", "hwpx_shape", "pptx_shape"][i] == "hwpx_shape" and d >= 1)
    err = None
    try:
        in_thread(lambda: convert._run_many_here(src, ["docx_shape", "hwpx_shape", "pptx_shape"], None, out_dir=out, progress=prog))
    except convert.Cancelled as e:
        err = e
    finally:
        proc.run_child = orig
    left = sorted(os.listdir(out)) if os.path.isdir(out) else []
    chk(err is not None, "E 취소하면 Cancelled")
    chk(not left, "E 끝내지 못한 결과가 남지 않는다", repr(left))
    chk(seen["child_done"] in (True, None), "E 자식 줄도 취소를 받는다", repr(seen))
    s = seen.get("src")
    chk(not s or s == src or not os.path.exists(s), "E 자식에 넘긴 사본이 남지 않는다", repr(s))
    names = [t.name for t in threading.enumerate()]
    chk("convert-docx-child" not in names, "E 자식 줄이 끝났다", repr(names))


def check_one_fails(src, tmp):
    from viewer.convert import writers
    orig = writers.WRITERS["hwpx_edit"]

    def boom(*_a, **_k):
        raise ValueError("boom")
    writers.WRITERS["hwpx_edit"] = boom
    try:
        out = os.path.join(tmp, "fail")
        got = in_thread(lambda: convert._run_many_here(src, ["hwpx_edit", "hwpx_shape", "pptx_shape"], None, out_dir=out))
    finally:
        writers.WRITERS["hwpx_edit"] = orig
    d = {k: (o, e) for k, o, e in got}
    chk(isinstance(d["hwpx_edit"][1], ValueError) and d["hwpx_edit"][0] is None, "F 실패한 형식은 예외로", repr(d))
    chk(d["hwpx_shape"][0] and d["pptx_shape"][0] and os.path.exists(str(d["pptx_shape"][0])), "F 나머지 형식은 쓴다", repr(d))
    chk(not glob.glob(os.path.join(out, "*_줄잇기.hwpx")), "F 실패한 형식 파일은 지운다", repr(os.listdir(out)))


def check_child(src, tmp):
    """G(261211-44): `run_many` 는 보조 프로세스에서 쓴다 — 이 프로세스의 쓰기 함수는 돌지 않고, 형식마다 진행·결과가 오며,
    결과는 이 프로세스에서 쓴 것과 같다. 취소는 자식에게 전해져 결과가 남지 않는다. 번역·MS Word 는 이 프로세스에서."""
    from viewer import index_proc
    from viewer.convert import writers
    calls, jobs = [], []
    saved = dict(writers.WRITERS)
    for k, f in saved.items():
        writers.WRITERS[k] = (lambda *a, _f=f, _k=k, **kw: (calls.append(_k), _f(*a, **kw))[1])
    orig_job = index_proc.run_job

    def rj(job, *a, **kw):
        jobs.append(job.get("kind") or "word")
        return orig_job(job, *a, **kw)
    index_proc.run_job = rj
    seen = []
    try:
        out = os.path.join(tmp, "child")
        keys = ["hwpx_edit", "pptx_shape", "txt"]
        got = in_thread(lambda: convert.run_many(src, keys, None, out_dir=out,
                                                 progress=lambda i, d, n, l: seen.append((i, l)) or True))
        here = os.path.join(tmp, "child_here")
        ref = {k: o for k, o, _e in in_thread(lambda: convert._run_many_here(src, keys, None, out_dir=here))}
    finally:
        writers.WRITERS.clear(); writers.WRITERS.update(saved)
        index_proc.run_job = orig_job
    chk(jobs[:1] == ["run_many"], "G run_many 는 보조 프로세스 일감(run_many)으로", repr(jobs))
    chk(not [c for c in calls[:0]] and all(e is None for _k, _o, e in got), "G 형식마다 결과가 온다", repr(got))
    n_here = len(calls)
    chk(n_here == len(keys), "G 이 프로세스의 쓰기 함수는 자식 일감 동안 돌지 않는다(비교용 이 프로세스 실행만 셈)", repr(calls))
    chk({i for i, _l in seen} == {0, 1, 2}, "G 형식마다 진행이 온다(형식 차례)", repr(sorted({i for i, _l in seen})))
    for k, o, _e in got:
        if o is None:
            continue
        a, b = parts(str(o)), parts(str(ref[k]))
        diff = [n for n in sorted(set(a) | set(b)) if a.get(n) != b.get(n)]
        chk(a and not diff, "G %s 자식 결과가 이 프로세스 결과와 같다" % k, repr(diff[:4]))
    out2 = os.path.join(tmp, "child_cancel")
    err = None
    try:
        in_thread(lambda: convert.run_many(src, ["hwpx_shape", "pptx_shape"], None, out_dir=out2,
                                           progress=lambda i, d, n, l: not (i == 0 and d >= 1)))
    except convert.Cancelled as e:
        err = e
    left = os.listdir(out2) if os.path.isdir(out2) else []
    chk(err is not None and not left, "G 취소는 자식에게 전해지고 결과가 남지 않는다", repr((err, left)))


def main():
    if not hasattr(convert, "_run_many_here"):
        chk(False, "A~F convert.run_many 가 있다")
        print("RESULT: %d FAIL" % len(fails))
        return 1
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), "polypdf_conv_*")))
    tmp = tempfile.mkdtemp(prefix="polypdf_shared_")
    src = os.path.join(tmp, "doc.pdf")
    build_pdf(src)
    check_same_and_once(src, tmp)
    check_memo(src)
    check_parallel(src, tmp)
    check_cancel(src, tmp)
    check_one_fails(src, tmp)
    check_child(src, tmp)
    left = set(glob.glob(os.path.join(tempfile.gettempdir(), "polypdf_conv_*"))) - before
    chk(not left, "E Word 사본 임시 폴더가 남지 않는다(전체)", repr(sorted(left)))
    print("RESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
    return 1 if fails else 0


_rc = main()
sys.stdout.flush()
os._exit(_rc)
