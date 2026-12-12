# -*- coding: utf-8 -*-
"""노트 P2 — APA 머리말(261211-57, 노트 SOT §7·§15.3 test_note_cite).

A. 오프라인 찾기 — 정보 사전(제목·저자·연도)·XMP(dc·prism)·첫 쪽 DOI·첫 쪽 큰 글자 제목·파일 이름
B. APA 7 꼴 — 1·2·3~20·21명 이상 저자, 한글·기관 저자, 연도 없음(n.d.), 학술지(권·호·쪽·DOI), 제목만
C. 온라인 끔이면 네트워크 호출 없음, 켜면 DOI 하나만(가짜 응답) — 받은 칸만 덮고 실패면 오프라인 그대로('fail')
D. 실제 노트창 — 노트 없는 PDF 를 열면 ② 칸에 서지, 본문 없이 열기만 하면 노트를 만들지 않음,
   APA 를 고치면 저장·다시 열어도 고친 글(다시 채우지 않음), [다시 채우기] 를 누르면 서지로 돌아감
"""
import os, sys, time, shutil, tempfile, json, io
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_fixtures as fx
fx.app_name("note_cite")
from PyQt6.QtCore import QStandardPaths, Qt
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from pathlib import Path
import urllib.request

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "노트 서지", echo=False)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(cond=None, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        app.processEvents()
        if cond is not None and cond():
            return True
        if cond is None and time.monotonic() - t > 0.3:
            return True
        time.sleep(0.01)
    return False


net_calls = []
_orig_urlopen = urllib.request.urlopen


def _no_net(req, *a, **k):
    net_calls.append(getattr(req, "full_url", str(req)))
    raise OSError("network blocked in test")


urllib.request.urlopen = _no_net

import fitz
from viewer.notes import cite

tmp = Path(tempfile.mkdtemp(prefix="note_cite_"))


def make_pdf(name, meta=None, xmp=None, lines=()):
    p = tmp / name
    d = fitz.open()
    pg = d.new_page()
    y = 90
    for txt, size in lines:
        pg.insert_text((60, y), txt, fontsize=size)
        y += size * 1.8
    if meta:
        d.set_metadata(meta)
    if xmp:
        d.set_xml_metadata(xmp)
    d.save(str(p))
    d.close()
    return str(p)


XMP = """<?xpacket begin='' id='W5M0MpCehiHzreSzNTczkc9d'?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:prism="http://prismstandard.org/namespaces/basic/2.0/">
<dc:title><rdf:Alt><rdf:li xml:lang="x-default">Rutting of Test Pavements</rdf:li></rdf:Alt></dc:title>
<dc:creator><rdf:Seq><rdf:li>Doe, Jane</rdf:li><rdf:li>Roe, Richard P.</rdf:li></rdf:Seq></dc:creator>
<prism:doi>10.5555/test.0001</prism:doi><prism:publicationName>Journal of Test Roads</prism:publicationName>
<prism:volume>7</prism:volume><prism:number>2</prism:number><prism:startingPage>11</prism:startingPage>
</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end='w'?>"""

try:
    # ── A ──
    p1 = make_pdf("a1.pdf", meta={"title": "Fatigue of Fake Mixtures", "author": "Smith, John; Kim, Ann",
                                   "creationDate": "D:20190305120000"},
                  lines=[("Body text doi: 10.1234/fake.5678).", 10)])
    c1 = cite.offline_csl(p1)
    chk(c1.get("title") == "Fatigue of Fake Mixtures", "A. 정보 사전 제목", str(c1.get("title")))
    chk([a.get("family") for a in c1.get("author", [])] == ["Smith", "Kim"], "A. 정보 사전 저자 나눔", str(c1.get("author")))
    chk(c1.get("issued", {}).get("date-parts") == [[2019]], "A. 만든 날 → 연도")
    chk(c1.get("DOI") == "10.1234/fake.5678", "A. 첫 쪽 DOI(끝 문장부호 뗌)", str(c1.get("DOI")))
    p2 = make_pdf("a2.pdf", xmp=XMP, lines=[("x", 9)])
    c2 = cite.offline_csl(p2)
    chk(c2.get("title") == "Rutting of Test Pavements" and c2.get("DOI") == "10.5555/test.0001", "A. XMP 제목·DOI", str(c2))
    chk(c2.get("container-title") == "Journal of Test Roads" and c2.get("volume") == "7" and c2.get("type") == "article-journal",
        "A. XMP 학술지·권 → 학술지 꼴")
    chk(len(c2.get("author", [])) == 2, "A. XMP 저자 둘")
    p3 = make_pdf("a3.pdf", lines=[("Proceedings 2017", 9), ("A Very Large Title Line", 22), ("small text body here", 9)])
    c3 = cite.offline_csl(p3)
    chk(c3.get("title") == "A Very Large Title Line", "A. 정보가 없으면 첫 쪽 가장 큰 글자 줄", str(c3.get("title")))
    p4 = make_pdf("plain_name.pdf", lines=[("123", 9)])
    chk(cite.offline_csl(p4).get("title") == "plain_name", "A. 아무것도 없으면 파일 이름")

    # ── B ──
    def au(n):
        return [{"family": "F%d" % i, "given": "Given Name"} for i in range(n)]
    chk(cite.authors_apa(au(1)) == "F0, G. N.", "B. 저자 1명 머리글자", cite.authors_apa(au(1)))
    chk(cite.authors_apa(au(2)) == "F0, G. N., & F1, G. N.", "B. 저자 2명 &")
    s20 = cite.authors_apa(au(20))
    chk(s20.count(",") > 30 and s20.endswith("& F19, G. N.") and ". . ." not in s20, "B. 저자 20명 — 모두·& 마지막")
    s21 = cite.authors_apa(au(25))
    chk(". . . F24, G. N." in s21 and "F19," not in s21 and "F18, G. N." in s21, "B. 21명 이상 — 앞 19명 … 마지막", s21[-60:])
    chk(cite.parse_name("홍길동") == {"literal": "홍길동"}, "B. 한글 저자는 이름 그대로")
    chk("literal" in cite.parse_name("Korea Road Institute"), "B. 기관 저자는 통째로")
    j = cite.format_apa(c2)
    chk(j == "Doe, J., & Roe, R. P. (n.d.). Rutting of Test Pavements. Journal of Test Roads, 7(2), 11. https://doi.org/10.5555/test.0001",
        "B. 학술지 꼴·연도 없음 n.d.", j)
    chk("<i>Journal of Test Roads</i>" in cite.format_apa(c2, html=True) and "<i>7</i>" in cite.format_apa(c2, html=True),
        "B. 보이기 꼴은 학술지·권 기울임")
    chk(cite.format_apa({"title": "Only Title"}) == "Only Title [PDF]. (n.d.).", "B. 제목만", cite.format_apa({"title": "Only Title"}))

    # ── C ──
    net_calls.clear()
    off = cite.build_csl(p1, online=False)
    chk(not net_calls and off.get("_online") == "", "C. 온라인 끔 — 네트워크 호출 없음", str(net_calls))
    sent = []

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(req, timeout=None):
        sent.append((req.full_url, dict(req.header_items()), timeout))
        body = {"message": {"title": ["Online Title"], "author": [{"family": "Net", "given": "Ada"}],
                            "published-print": {"date-parts": [[2020, 1]]}, "container-title": ["Net Journal"],
                            "volume": "3", "issue": "1", "page": "1-9", "type": "journal-article"}}
        return _Resp(json.dumps(body).encode("utf-8"))
    on = cite.build_csl(p1, online=True, opener=fake_open)
    chk(len(sent) == 1 and sent[0][0].endswith("/works/10.1234/fake.5678"), "C. 켜면 DOI 하나로 한 번만", str(sent[:1]))
    hdr = {k.lower(): v for k, v in sent[0][1].items()} if sent else {}
    chk(hdr.get("user-agent", "").startswith("PolyPinax/") and "mailto" not in sent[0][0] and "@" not in hdr.get("user-agent", ""),
        "C. 보내는 것은 DOI·일반 User-Agent 뿐(이메일 없음)", str(hdr))
    chk(sent and sent[0][2] == cite.CITE_TIMEOUT_S, "C. 시간 상한 CITE_TIMEOUT_S")
    chk(on.get("title") == "Online Title" and on.get("_online") == "ok" and on.get("issued", {}).get("date-parts") == [[2020]],
        "C. 받은 칸만 덮음", str(on))

    def bad_open(req, timeout=None):
        raise OSError("429")
    bad = cite.build_csl(p1, online=True, opener=bad_open)
    chk(bad.get("title") == "Fatigue of Fake Mixtures" and bad.get("_online") == "fail", "C. 실패면 오프라인 그대로·'fail'")

    # ── D ──
    from viewer.app import MainWindow
    mw = MainWindow()
    mw._skip_save_on_close = True
    mw.resize(1400, 900)
    mw.show()
    try:
        mw.act_toggle_search.setChecked(True); mw._sync_right_layout()
        mw._apply_prefs({**mw._prefs, "notes": {"on": True, "online_cite": False}})
        c = mw._notes_ctl
        mw.search_tabs.setCurrentWidget(c.pane)
        net_calls.clear()
        mw.open_pdf(Path(p2))
        fx.wait_main_open(mw)
        box = c.pane.apa
        pump(lambda: "Rutting of Test Pavements" in box.edit.toPlainText(), 8)
        chk("Rutting of Test Pavements" in box.edit.toPlainText(), "D. 노트 없는 PDF — ② 칸에 서지", box.edit.toPlainText())
        chk(not net_calls, "D. 온라인 끔이면 노트창도 네트워크 없음", str(net_calls))
        pump(timeout=2.0)
        from viewer.notes.store import NotesStore, db_path

        def note_of(p):
            if not db_path().exists():
                return None
            s = NotesStore(create=False)
            try:
                d = s.find_doc(p)
                return s.note_for_doc(d["doc_id"]) if d else None
            finally:
                s.close()
        chk(note_of(p2) is None, "D. 서지만 채우고 본문이 없으면 노트를 만들지 않음")
        box.btn_fold.click()
        box.edit.setFocus()
        box.edit.selectAll()
        QTest.keyClicks(box.edit, "My edited APA")
        pump(lambda: (note_of(p2) or {}).get("apa_text") == "My edited APA", 8)
        n = note_of(p2) or {}
        chk(n.get("apa_text") == "My edited APA", "D. APA 를 고치면 노트를 만들고 고친 글 저장", str(n.get("apa_text")))
        chk(cite.loads(n.get("apa_csl")).get("DOI") == "10.5555/test.0001", "D. 서지(CSL)도 함께 저장")
        mw.open_pdf(Path(p1)); fx.wait_main_open(mw)
        pump(lambda: "Fatigue" in box.edit.toPlainText(), 8)
        mw.open_pdf(Path(p2)); fx.wait_main_open(mw)
        pump(lambda: c.pane.lbl_name.text() == "a2.pdf" and "My edited" in box.edit.toPlainText(), 8)
        chk(box.edit.toPlainText() == "My edited APA", "D. 다시 열어도 고친 APA(다시 채우지 않음)", box.edit.toPlainText())
        QTest.mouseClick(box.btn_refill, Qt.MouseButton.LeftButton)
        pump(lambda: "Rutting" in box.edit.toPlainText() and (note_of(p2) or {}).get("apa_text") == "", 8)
        chk("Rutting" in box.edit.toPlainText() and (note_of(p2) or {}).get("apa_text") == "", "D. [다시 채우기] — 서지로 돌아가 저장")
    finally:
        try:
            mw.close()
        except Exception:
            pass
finally:
    urllib.request.urlopen = _orig_urlopen

shutil.rmtree(tmp, ignore_errors=True)
print("\n결과:", "실패 %d" % len(fails) if fails else "ALL PASS")
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
