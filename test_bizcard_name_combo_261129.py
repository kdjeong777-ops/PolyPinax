# -*- coding: utf-8 -*-
"""명함 성명 — 파일 이름 힌트가 '명함' 을 성명으로 읽지 않음 · 확인 표 성명 풀다운이 눌렀다 떼면 곧 닫히지 않음 ·
띄운 이름 덤 · 회사명 조각은 성명이 아님 (명함 SOT §5.2.1·§5.10·§5.22·§5.25, 261129-5·-8) — 가짜 명함만(명함 SOT §2.1).

오프스크린, 실제 설정·데이터 폴더를 쓰지 않는다(검사 작성 SOT §14.7.2).
A. 다중 나누기 조각 이름(`<원본> 명함 01.jpg`, 원본에 '_')·휴대폰 사진 이름은 이름·회사 힌트가 없다 — ScanSnap `회사_이름` 은 그대로
B. 힌트가 없으면 성명 후보에 '명함' 이 없다(OCR 줄로 이름을 고름)
D. 옛 캐시 다시 매기기 — 지금은 힌트가 없는 원천의 파일 이름 후보·덤·회사 힌트를 걷음
E. 고른 간격으로 띄운 한글 2~4자 줄의 이름 후보에 고정 덤(배우는 특징 밖)
F. 회사명을 떼어 낸 후보(덩이 조각·같은 줄·한 글자 다름·기관 끝말)는 성명이 아님 — 이름이 없으면 비우고 '확인 필요',
   이름만 따로 쓴 줄은 회사명 안에 있어도 남김, 옛 캐시도
C. 확인 표 성명 칸 풀다운 — ▼ 를 두 번 누르기 간격보다 길게 누른 뒤 떼도 목록이 열려 있다(실제 마우스 눌림·뗌,
   뗌은 팝업이 잡은 마우스로) · 목록 밖 다른 곳을 누르면 닫힌다 · 짧게 누르기도 그대로 열림
"""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt, QPoint
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QComboBox, QWidget
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_namecombo_%d" % os.getpid())
fails = []
TMP = Path(tempfile.mkdtemp(prefix="bizcard_namecombo_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
from viewer import theme
theme.apply_app("light")                             # 앱과 같은 스타일(Fusion)


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def pump(sec=0.3, cond=None):
    t = time.monotonic()
    while time.monotonic() - t < sec:
        app.processEvents()
        if cond is not None and cond():
            return True
        time.sleep(0.005)
    return cond is None


def finish():
    print("FAILURES: %d" % len(fails))
    for f in fails:
        print("  -", f)
    sys.stdout.flush()
    os._exit(1 if fails else 0)


try:
    from viewer.bizcard import recognize as R
    print("=== A. 파일 이름 힌트 ===")
    for nm in ("20261129_101010 명함 01.jpg", "KakaoTalk_20261129_123456789 명함 02.jpg", "IMG_1234 명함 03.jpg",
               "20261129_101010.jpg", "KakaoTalk_20261129_123456789.jpg", "IMG_1234.jpg", "가나다_홍길동 명함 01.jpg"):
        chk(R.parse_hint(nm) == ("", ""), "A 힌트 없음 — %s" % nm, repr(R.parse_hint(nm)))
    chk(R.parse_hint("가나다_홍길동.jpg") == ("홍길동", "가나다"), "A ScanSnap 회사_이름 은 그대로", repr(R.parse_hint("가나다_홍길동.jpg")))
    chk(R.parse_hint("가나다_홍길동_1.jpg") == ("홍길동", "가나다"), "A 앞면 접미사 _1 도 그대로")
    chk(R.parse_hint("가나다_명함.jpg")[0] == "", "A 자리 글자 '명함' 은 이름이 아님")

    print("\n=== B. 성명 후보 ===")
    L = R.Line
    lines = [L("가나다 주식회사", 0.06, 90, 0.1), L("홍 길 동", 0.10, 80, 0.4), L("부장", 0.05, 90, 0.4, 0.7),
             L("010-0000-0001", 0.04, 90, 0.8)]
    hint = R.parse_hint("20261129_101010 명함 01.jpg")[0]
    side = R.parse_lines(lines, hint)
    names = [c.text for c in side.names_ko]
    chk("명함" not in names and names[:1] == ["홍길동"], "B 조각 이름에서 '명함' 이 성명 후보가 되지 않음 · 1위는 OCR 이름", repr(names[:3]))

    print("\n=== E. 띄운 이름 ===")
    boxes = [(20, 10, 40, 40), (120, 10, 40, 40), (220, 10, 40, 40)]
    chk(R.spaced_of(boxes, ["홍", "길", "동"]) == 1.0, "E 고른 간격으로 띄운 한글 세 글자 = 띄운 이름")
    chk(R.spaced_of([(20, 10, 40, 40), (62, 10, 40, 40), (220, 10, 40, 40)], ["홍", "길", "동"]) == 0.0,
        "E 간격이 고르지 않으면 띄운 이름 아님")
    chk(R.spaced_of([(20, 10, 40, 40), (62, 10, 40, 40), (104, 10, 40, 40)], ["홍", "길", "동"]) == 0.0,
        "E 붙여 쓴 글자(틈이 좁음)는 띄운 이름 아님")
    chk(R.spaced_of(boxes, ["홍길", "동", "님"]) == 0.0, "E 한 글자씩이 아니면 띄운 이름 아님")
    chk(R.spaced_of(boxes + [(320, 10, 40, 40), (420, 10, 40, 40)], ["가", "나", "다", "라", "마"]) == 0.0, "E 다섯 자는 아님")
    # 같은 크기 두 줄 — 띄운 쪽이 1위
    lines = [L("김철수", 0.08, 85, 0.2, 0.5, -1.0, "", 0.0), L("홍 길 동", 0.08, 85, 0.5, 0.5, -1.0, "", 1.0),
             L("가나다 주식회사", 0.05, 90, 0.8), L("기술 연구소", 0.05, 90, 0.9)]
    nk = R.name_candidates_ko(lines, [])
    chk(nk[0].text == "홍길동" and nk[0].feat.get("spaced") == 1.0, "E 같은 크기면 띄운 이름이 1위",
        repr([(c.text, c.score) for c in nk[:2]]))
    old_fix = dict(R.NAME_FIX)
    R.NAME_FIX.update(spaced=0.0)
    chk(R.name_candidates_ko(lines, [])[0].text == "김철수", "E (대조) 고정 특징을 끄면 종전 순서")
    R.NAME_FIX.update(old_fix)
    w = {k: 0.0 for k in R.NAME_FEATS}
    chk(R.name_score({"spaced": 1.0}, w) == R.NAME_FIX["spaced"] and "spaced" not in R.NAME_FEATS,
        "E 띄운 이름 덤은 배운 가중치와 따로 늘 더함(배우는 특징 칸 수 그대로)")
    # 흩어진 글 읽기가 글자마다 따로 낸 줄을 이은 것도 — 가운데가 고른 간격이면 띄운 이름
    singles = [L("홍", 0.08, 80, 0.5, 0.30, 0.54), L("길", 0.08, 80, 0.5, 0.40, 0.54), L("동", 0.08, 80, 0.5, 0.50, 0.54)]
    j = R.join_letter_lines(singles)
    chk(len(j) == 1 and j[0].text == "홍길동" and j[0].spaced == 1.0, "E 따로 읽힌 글자를 이은 줄도 띄운 이름")

    print("\n=== F. 회사명 조각은 성명이 아니다(261129-8) ===")
    def card(lines):
        s = R.parse_lines(lines)
        return R.merge_sides(s, None)
    comp_lines = [L("가나다기업", 0.09, 85, 0.1), L("가냐다기업", 0.09, 90, 0.1, 0.5, -1.0, "w")]
    tail = [L("010-0000-0001", 0.04, 90, 0.8), L("user@example.com", 0.04, 90, 0.85)]
    c1 = card(comp_lines + [L("홍 길", 0.07, 40, 0.45)] + tail)
    chk(c1.company == "가나다기업" and c1.name == "홍길", "F 성명이 흐리게 읽혀도 회사명 조각('나다기' 등)이 이기지 않음",
        "%s / %s" % (c1.name, [x.text for x in c1.name_cands]))
    c2 = card(comp_lines + tail)
    chk(c2.name == "" and "name" in c2.need_check and c2.company == "가나다기업",
        "F 성명이 아예 안 읽히면 성명은 비우고 '확인 필요'·회사는 그대로", "%s / %s" % (c2.name, c2.company))
    c3 = card([L("가냐다 기업", 0.09, 85, 0.1)] + tail)
    chk(c3.name == "" or not R.company_bit(c3.name, {"org": 1.0}, c3.company or "가냐다기업"),
        "F 띄어 읽힌 회사 줄의 앞말('가냐다 기업' 의 '가냐다')도 성명이 아님", "%s / %s" % (c3.name, c3.company))
    c4 = card([L("홍길동건축사사무소", 0.06, 85, 0.1), L("홍 길 동", 0.09, 80, 0.4, 0.5, -1.0, "", 1.0)] + tail)
    chk(c4.name == "홍길동", "F 사람 이름을 딴 회사라도 이름만 따로 쓴 줄의 이름은 남음", c4.name)
    chk(not R.company_bit("홍길동", {"org": 1.0}, "가나다기업홍길동") and R.company_bit("가나다", {"org": 1.0}, "가나다기업"),
        "F 기관 낱말 뒤 끝에 붙어 읽힌 이름은 회사 조각이 아님(§5.28 이 회사에서 뗌)")
    nk = R.name_candidates_ko([L("기술연구소홍길동", 0.08, 85, 0.3)], [])
    chk(nk and nk[0].text == "홍길동", "F 기관 낱말 뒤에 붙은 이름('기술연구소홍길동')은 그대로 뗌", repr([c.text for c in nk[:3]]))
    chk("가나다" not in [c.text for c in R.name_candidates_ko([L("가나다기업", 0.09, 85, 0.1)], [])]
        and "나다기" not in [c.text for c in R.name_candidates_ko([L("가나다기업", 0.09, 85, 0.1)], [])],
        "F 기관 낱말로 끝나는 덩이에서는 성씨 자리 조각을 떼지 않음")
    old8 = {"name": "가냐다", "company": "가나다기업", "company_cands": [{"text": "가나다기업", "score": 4.0, "feat": {}}],
            "name_cands": [{"text": "가냐다", "score": 5.0, "why": [], "feat": {"bias": 1.0, "sur": 1.0, "len3": 1.0, "frag": 1.0, "h": 1.0}},
                           {"text": "홍길동", "score": 4.0, "why": [], "feat": {"bias": 1.0, "sur": 1.0, "len3": 1.0, "h": 0.6}}],
            "need_check": []}
    r8 = R.rescore(old8)
    chk(r8["name"] == "홍길동" and "가냐다" not in [c["text"] for c in r8["name_cands"]],
        "F 옛 캐시 — 다시 매기기에서 회사명 조각 후보를 걷고 다음 후보", r8["name"])

    print("\n=== G. 직위가 붙은 이름 — 글자 크기로 가르기(261129-19) ===")
    from viewer.bizcard import layout as LY
    from PIL import Image, ImageDraw, ImageFont
    fpath = next((f for f in (r"C:\Windows\Fonts\batang.ttc", r"C:\Windows\Fonts\malgun.ttf") if os.path.exists(f)), None)
    if fpath is None:
        print("SKIP - G 한글 글꼴 없음")
    else:
        big, small = ImageFont.truetype(fpath, 64), ImageFont.truetype(fpath, 30)

        def draw(kind, gap=100):
            im = Image.new("RGB", (1000, 400), "white")
            d = ImageDraw.Draw(im)
            y = 150
            xs = {}
            if kind == "left":
                d.text((300, y + 26), "부장", font=small, fill="black")
                x = 375
            elif kind == "far":
                d.text((60, y + 26), "부장", font=small, fill="black")
                x = 420
            else:
                x = 300
            xs["name0"] = x
            for ch in "홍길동":
                d.text((x, y), ch, font=big, fill="black")
                x += gap
            xs["name1"] = x - gap + 64
            if kind == "right":
                d.text((x - gap + 75, y + 26), "부장", font=small, fill="black")
            return im, xs

        for kind in ("left", "right"):
            im, xs = draw(kind)
            lv = LY.leaves(im, chunks=True)
            bx = [b for b in lv if "bx0" in b]
            ok = len(bx) == 1 and abs(bx[0]["bx0"] * 1000 - xs["name0"]) < 25 and abs(bx[0]["bx1"] * 1000 - xs["name1"]) < 25
            chk(ok, "G 직위가 %s 에 붙은 줄 — 큰 글자 셋만 이름 자리로" % ("왼쪽" if kind == "left" else "오른쪽"),
                repr([(round(b["bx0"] * 1000), round(b["bx1"] * 1000)) for b in bx]) + " " + repr(xs))
        im, _ = draw("far")
        chk(not any("bx0" in b for b in LY.leaves(im, chunks=True)), "G 떨어진 직위는 따로 잎 — 가를 것 없음")
        m = Image.new("L", (400, 80), 255)
        dm = ImageDraw.Draw(m)
        dm.text((10, 5), "홍길동", font=big, fill=0)
        import numpy as np
        chk(LY.big_span(np.asarray(m) < 128) is None, "G 같은 크기 글자만이면 가르지 않음")
        # 큰 글자 무리 자리를 잘라 한 번 더 읽는다 — block_lines 가 그 자리 그림을 읽게 함(OCR 은 가짜로)
        seen = []
        _orig = R.ocr_lines
        R.ocr_lines = lambda img, *a, **k: (seen.append(img.size), [])[1]
        try:
            im, xs = draw("left")
            R.BIG_SPLIT = True
            R.block_lines(im)
            n_on = len(seen)
            seen.clear()
            R.BIG_SPLIT = False
            R.block_lines(im)
            n_off = len(seen)
        finally:
            R.ocr_lines = _orig
            R.BIG_SPLIT = True
        chk(n_on == n_off + 1, "G 직위가 붙은 잎은 큰 글자 자리만 한 번 더 읽음", "%d %d" % (n_on, n_off))

    print("\n=== H. 왼쪽 직책에 성씨가 붙어 읽힘(261129-21) ===")
    for t in ("기획실장홍 길 동", "기획실장/홍 길 동", "실장홍 길 동", "기획실장 홍 길 동", "기획실장/ 홍 길 동", "기획실장홍길동"):
        s = R.parse_lines([L(t, 0.08, 80, 0.4), L("가나다기업", 0.06, 85, 0.1)])
        nk = [c.text for c in s.names_ko]
        chk(nk[:1] == ["홍길동"] and (not s.titles_ko or s.titles_ko[0].endswith("실장")),
            "H '%s' → 성명 홍길동(성씨를 놓친 '길동' 아님)·직함 …실장" % t, repr(nk[:3]) + " " + repr(s.titles_ko[:1]))
    chk(R.split_glued_title("기획실장홍 길 동") == "기획실장 홍 길 동" and R.split_glued_title("기획실장/홍 길 동") == "기획실장/ 홍 길 동",
        "H 직책 끝에 붙은 한 글자를 뒤의 띄운 낱글자 쪽으로 뗌")
    chk(R.split_glued_title("가나다기업 길 동") == "가나다기업 길 동" and R.split_glued_title("홍길동 부장") == "홍길동 부장",
        "H 직책 낱말이 아니면·뒤가 낱글자가 아니면 그대로")
    if fpath is not None:
        mid = ImageFont.truetype(fpath, 30)
        im = Image.new("RGB", (1000, 400), "white")
        d = ImageDraw.Draw(im)
        d.text((200, 176), "기획실장/", font=mid, fill="black")
        x_small_end = 200 + int(d.textlength("기획실장/", font=mid))
        x = x_small_end + 1                            # 성씨가 직책 끝에 거의 붙음
        x_name0 = x
        for ch in "홍길동":
            d.text((x, 150), ch, font=big, fill="black")
            x += 100
        bx = [b for b in LY.leaves(im, chunks=True) if "bx0" in b]
        chk(len(bx) == 1 and abs(bx[0]["bx0"] * 1000 - x_name0) < 20,
            "H 직책 끝에 거의 붙은 성씨도 큰 글자 무리 안(경계 글자 너비로 가름)",
            repr([round(b["bx0"] * 1000) for b in bx]) + " name0=%d" % x_name0)

    print("\n=== I. 오른쪽 직위가 붙은 이름(261129-22) ===")
    for t, nm, ti in (("홍길동부장", "홍길동", "부장"), ("홍길동대표이사", "홍길동", "대표이사"), ("남궁민수팀장", "남궁민수", "팀장")):
        s9 = R.parse_lines([L(t, 0.08, 80, 0.4), L("가나다기업", 0.06, 85, 0.1)])
        chk([c.text for c in s9.names_ko][:1] == [nm] and s9.titles_ko[:1] == [ti],
            "I '%s' → 성명 %s·직함 %s(통째 직위 아님)" % (t, nm, ti), repr([c.text for c in s9.names_ko[:2]]) + " " + repr(s9.titles_ko[:1]))
    for t in ("가나다건설부장", "기획실장", "정보통신부장", "이사장", "송변전팀장"):
        chk(R.split_glued_title(t) == t, "I '%s' 는 가르지 않음(기관 낱말·두 자 앞말·통째 직함·드문 음절)" % t, R.split_glued_title(t))
    chk(not any(c.text in ("가나다", "나다건") for c in R.parse_lines([L("가나다건설부장", 0.08, 80, 0.4)]).names_ko),
        "I 회사+직위가 붙은 꼴에서 회사 조각을 성명으로 떼지 않음")

    print("\n=== D. 옛 캐시 다시 매기기 ===")
    hf = {"bias": 1.0, "sur": 1.0, "len2": 1.0, "hint": 1.0}
    of = {"bias": 1.0, "h": 1.0, "sur": 1.0, "len3": 1.0, "conf": 0.8}
    old = {"name": "명함", "company": "20261129", "company_cands": [],
           "name_cands": [{"text": "명함", "score": 6.1, "why": ["hint", "파일이름"], "feat": hf},
                          {"text": "홍길동", "score": 4.0, "why": [], "feat": of}], "need_check": ["name"]}
    crop = "20261129_101010 명함 01.jpg"
    rr = R.rescore(old, hint=R.parse_hint(crop))
    chk(rr["name"] == "홍길동" and [c["text"] for c in rr["name_cands"]] == ["홍길동"],
        "D 조각 원천의 옛 캐시 — 파일 이름 후보 '명함' 을 걷고 OCR 이름이 1위", repr([c["text"] for c in rr["name_cands"]]))
    chk(rr["company"] == "" and "company" in rr["need_check"], "D 파일 이름 회사 힌트('20261129')도 걷고 '확인 필요'", rr["company"])
    keep = R.rescore(dict(old, company="가나다"), hint=("명함", "가나다"))
    chk(keep["name"] == "명함" and keep["company"] == "가나다", "D 힌트가 그대로면(ScanSnap) 옛 결과 그대로")
    chk(R.rescore(old)["name"] == "명함", "D hint 를 주지 않으면 종전 그대로(다른 호출)")

    print("\n=== C. 확인 표 성명 풀다운 ===")

    def fake(path, ui_lang="ko"):
        return R.CardResult(name="홍길동", company="가나다", phones=[("cell", "010-0000-0009")], emails=["user@example.com"],
                            name_cands=[R.Cand("홍길동", 4.0), R.Cand("김철수", 3.0), R.Cand("이영희", 2.0)],
                            company_cands=[R.Cand("가나다", 2.0)], langs=("한글",), back_promo=None, need_check=("name",))
    R.recognize = fake
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
    from viewer.widgets import bizcard_import_dialog as BD
    BD.BizcardImportDialog.check_new_dupes = lambda self, manual=True: False   # 같은 가짜 명함끼리 새 명함 중복 창이 저절로 떠 목록을 가로채지 않게(261129-23)
    from PIL import Image
    F = TMP / "cards"
    F.mkdir()
    for i in range(3):
        Image.new("RGB", (339, 186), (200 + i * 10, 220, 240)).save(F / ("가나다_홍길동%d.jpg" % i))
    dlg = BD.BizcardImportDialog(str(F), None, db=TMP / "local" / "b.db")
    dlg.resize(1300, 600)
    dlg.show()
    dlg.activateWindow()
    pump(30, lambda: dlg.bar.value() == 3 and not dlg._pending)
    t = dlg.table
    hold = QApplication.doubleClickInterval() / 1000.0 + 0.3

    def editor(row):
        t.setFocus()
        t.setCurrentCell(row, BD.C_NAME)
        pump(0.1)
        t.edit(t.model().index(row, BD.C_NAME))
        pump(0.3)
        eds = [w for w in t.findChildren(QComboBox) if w.isVisible()]
        return eds[0] if eds else None

    def press_release(cb, secs):
        """▼ 를 실제처럼 — 눌림은 콤보에, 뗌은 그때 마우스를 잡은 위젯(열린 팝업)에."""
        p = QPoint(cb.width() - 6, cb.height() // 2)
        g = cb.mapToGlobal(p)
        QTest.mousePress(cb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        pump(secs)
        grab = QWidget.mouseGrabber() or (cb.view().window() if cb.view().isVisible() else cb)
        QTest.mouseRelease(grab, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, grab.mapFromGlobal(g))
        pump(0.4)

    cb = editor(0)
    chk(cb is not None, "C 성명 칸 편집기는 풀다운")
    if cb is not None:
        press_release(cb, hold)
        chk(cb.view().isVisible(), "C ▼ 를 %.1f초 누른 뒤 떼도 목록이 열려 있음" % hold)
        # 목록 밖(표 아래쪽 빈 곳)을 누르면 닫힘 — 팝업이 잡은 마우스로
        if cb.view().isVisible():
            pop = cb.view().window()
            out = pop.mapFromGlobal(t.viewport().mapToGlobal(QPoint(t.viewport().width() - 5, t.viewport().height() - 5)))
            QTest.mouseClick(pop, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, out)
            pump(0.4)
            chk(not cb.view().isVisible(), "C 목록 밖을 누르면 닫힘")
        QTest.keyClick(cb, Qt.Key.Key_Escape)
        pump(0.3)
    cb = editor(1)
    if cb is not None:
        press_release(cb, 0.05)
        chk(cb.view().isVisible(), "C 짧게 눌러도 목록이 열림")
        # 목록에서 고르면 칸에 들어가고 닫힘
        if cb.view().isVisible():
            v = cb.view()
            r = v.visualRect(v.model().index(1, 0))
            QTest.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())
            pump(0.4)
            QTest.keyClick(app.focusWidget() or t, Qt.Key.Key_Return)
            pump(0.4)
            chk(t.item(1, BD.C_NAME).text() == "김철수" and not any(w.view().isVisible() for w in t.findChildren(QComboBox)),
                "C 목록에서 고르면 칸에 들어감", t.item(1, BD.C_NAME).text())
    dlg.close()
except Exception:
    import traceback
    traceback.print_exc()
    chk(False, "예외 없이 끝남")
finish()
