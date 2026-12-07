# -*- coding: utf-8 -*-
"""돌아간 명함 — 판정·자르기·정리본 세우기 (명함 SOT §5.11·§5.26 '한 장 자르기'·§5.33 ③, 261207-19).
가짜 그림만(흰 명함 꼴 + 방향 표시 막대 + 바둑판 무늬) · 가짜 OCR(바로 선 명함일 때만 명함 글) · 임시 폴더·임시 명함 DB.

사용자 원문: "사진모드 등에서 명함을 추가시 등에서 명함이 90도 회전되어 있으면, 이를 회전시켜서 적절히 크롭하여 인식
(현재, 회전된 명함사진을 명함으로 인식하지 못함. 여러 명함이 함께 찍힌 경우도 마찬가지로 회전 적용해서 사용)"

A 명함에 추가 갈래 판정(`addfiles.classify`) — 바로 선 명함 = 명함 · **90도 누운 명함 = 명함**(돌려 읽음) · **어두운 바닥에 누운 명함 둘 = 명함**
  (명함 꼴 조각을 펴서 읽음) · 글 없는 사진 = 사진
B 한 장 자르기 — 바닥 가운데 누운 명함 한 장: `single_ok` 참(꽉 찬 명함은 거짓) · `MultiWorker(single=True)` 만 알림 ·
  확인 창 `min_n=1` 이면 체크 켬·[나누기] 일 하나 · `split_file` 이 한 장을 가로로 잘라 내고 원본은 `다중 원본`
C 정리본 세우기 — `write_side(rotate=90)`·`apply_cards`(줄의 `rotated`) 가 누운 원본을 바로 세워 쓴다
D 명함 OCR 관리 입력 길(`only=`) — 바닥 가운데 한 장 사진이면 읽기 전에 확인 창(체크 켬), [나누기] 뒤 표에는 잘라 낸 조각
수정 전 코드: 0도 한 번만 읽고(A 둘 실패), 한 장은 알리지도 자르지도 않고(B·D 실패), 정리본은 원본 방향(C 실패).
"""
import os, sys, tempfile, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from PIL import Image, ImageDraw, ImageStat

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_rotate_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_rotate_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
for nm in ("information", "warning"):
    setattr(QMessageBox, nm, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump_until(fn, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not fn():
        app.processEvents()
        time.sleep(0.01)
    return fn()


FAKE_CARD = "가짜인 대표 가짜상사 Tel 02-0000-0001 M 010-0000-0001 fake@example.com"


def card_img():
    """바로 선 가짜 명함 — 왼쪽 위 검은 막대(방향 표시), 가운데 띠 바둑판(글 획 대신), 오른쪽 아래는 비움."""
    im = Image.new("RGB", (900, 500), (246, 246, 242))
    d = ImageDraw.Draw(im)
    d.rectangle([40, 40, 400, 120], fill=(15, 15, 15))
    for yy in range(170, 300, 6):
        for xx in range(40, 860, 6):
            if ((xx // 6) + (yy // 6)) % 2:
                d.rectangle([xx, yy, xx + 5, yy + 5], fill=(20, 20, 20))
    return im


def upright(im) -> bool:
    g = im.convert("L")
    w, h = g.size
    if w < h * 1.2 or ImageStat.Stat(g).mean[0] < 120:
        return False
    tl = ImageStat.Stat(g.crop((0, 0, w // 2, h // 3))).mean[0]
    br = ImageStat.Stat(g.crop((w // 2, 2 * h // 3, w, h))).mean[0]
    return br - tl > 40


def fake_ocr(im) -> str:
    return FAKE_CARD if upright(im) else ""


def board(cards, size=(2400, 1600)):
    b = Image.new("RGB", size, (58, 60, 66))
    for im, (x, y) in cards:
        b.paste(im, (x, y))
    return b


try:
    from viewer.bizcard import addfiles as AF, multisplit as M, importer as IM, apply as AP, store as S
    F = TMP / "cards"
    F.mkdir()
    up = card_img()
    lying = up.rotate(-90, expand=True)                 # 시계 방향 90도 — 세로로 누운 명함
    p_up, p_lying = F / "up.png", F / "lying.png"
    up.save(p_up)
    lying.save(p_lying)
    p_multi = TMP / "multi.jpg"
    board([(lying, (300, 300)), (lying, (1400, 300))]).save(p_multi, quality=92)
    p_plain = TMP / "plain.png"
    Image.new("RGB", (900, 600), (90, 140, 200)).save(p_plain)

    print("=== A 갈래 판정 ===")
    chk(AF.classify(str(p_up), ocr=fake_ocr)[0] == AF.CARD, "A 바로 선 명함 = 명함")
    chk(AF.classify(str(p_lying), ocr=fake_ocr)[0] == AF.CARD, "A 90도 누운 명함 = 명함(돌려 읽음)", str(AF.classify(str(p_lying), ocr=fake_ocr)))
    chk(AF.classify(str(p_multi), ocr=fake_ocr)[0] == AF.CARD, "A 어두운 바닥에 누운 명함 둘 = 명함(조각을 펴서 읽음)",
        str(AF.classify(str(p_multi), ocr=fake_ocr)))
    chk(AF.classify(str(p_plain), ocr=fake_ocr)[0] == AF.PHOTO, "A 글 없는 사진 = 사진")

    print("\n=== B 한 장 자르기 ===")
    F2 = TMP / "in"
    F2.mkdir()
    p_one = F2 / "one.jpg"
    board([(lying, (950, 350))]).save(p_one, quality=92)
    quads, full, _pv = M.detect_file(str(p_one))
    chk(len(quads) == 1 and M.single_ok(quads, full), "B 바닥 가운데 한 장 — 찾음·안쪽(single_ok)", str((len(quads), full)))
    qf, ff, _ = M.detect_file(str(p_up))
    chk(not M.single_ok(qf, ff), "B 사진을 꽉 채운 명함은 자르지 않음", str(len(qf)))
    db = TMP / "local" / "bizcard.db"

    def run_worker(**kw):
        got = []
        w = IM.MultiWorker([str(p_one)], db, force=True, **kw)
        w.found.connect(lambda p, q, pv: got.append((p, q, pv)))
        w.run()
        return got
    got0 = run_worker()
    got1 = run_worker(single=True)
    chk(not got0 and len(got1) == 1 and len(got1[0][1]) == 1, "B MultiWorker 는 single 일 때만 한 장 사진을 알림", str((len(got0), len(got1))))
    from viewer.widgets.bizcard_multi_dialog import MultiSplitDialog
    if got1:
        md = MultiSplitDialog(got1, None, min_n=1)
        checked = md.list.item(0).checkState() == Qt.CheckState.Checked
        md.accept_split()
        chk(checked and len(md.jobs) == 1, "B 확인 창(min_n=1) — 체크 켬·[나누기] 일 하나", str((checked, md.jobs and len(md.jobs))))
        md2 = MultiSplitDialog(got1, None)
        chk(md2.list.item(0).checkState() == Qt.CheckState.Unchecked, "B 다른 길(min_n 기본 2)은 한 장을 체크하지 않음")
        md2.deleteLater()
        F3 = TMP / "cut"
        F3.mkdir()
        one2 = F3 / "one.jpg"
        board([(lying, (950, 350))]).save(one2, quality=92)
        made = M.split_file(str(one2), got1[0][1])
        piece = Image.open(made[0]) if made else None
        chk(len(made) == 1 and piece.width > piece.height and (F3 / M.MULTI_DIR / "one.jpg").exists() and not one2.exists(),
            "B split_file — 한 장을 가로로 잘라 냄·원본은 '다중 원본'", str(made))
        chk(M.split_file(str(F3 / M.MULTI_DIR / "one.jpg")) == [], "B 모서리 없이 스스로 찾을 때는 종전대로 두 장 미만이면 그대로")

    print("\n=== C 정리본 세우기 ===")
    out = TMP / "out"
    out.mkdir()
    dst = out / "w.jpg"
    try:
        ok = AP.write_side(str(p_lying), "", 0, dst, rotate=90)
        chk(ok and upright(Image.open(dst)), "C write_side(rotate=90) — 누운 원본을 바로 세워 씀")
    except TypeError as e:
        chk(False, "C write_side(rotate=90) — 누운 원본을 바로 세워 씀", repr(e))
    p_lying_jpg = F / "lying.jpg"
    lying.save(p_lying_jpg, quality=95)
    done = AP.apply_cards([{"key": str(p_lying_jpg), "front": str(p_lying_jpg), "back": "", "pdf": "", "keep_back": False,
                            "name": "가짜인", "company": "가짜상사", "langs": ["한글"], "rotated": 90}], out / "정리", db)
    chk(done and upright(Image.open(done[0][0])), "C apply_cards — 줄의 rotated 로 정리본(JPG)도 세움", str(done))

    print("\n=== D 명함 OCR 관리 입력 길 ===")
    from viewer.widgets import bizcard_import_dialog as BD
    F4 = TMP / "flow"
    F4.mkdir()
    p_in = F4 / "새_한장.jpg"
    board([(lying, (950, 350))]).save(p_in, quality=92)
    dlg = BD.BizcardImportDialog(str(F4), None, db=db, only=[str(p_in)])
    dlg.show()
    shown = pump_until(lambda: dlg.multi_dlg is not None and dlg.multi_dlg.isVisible(), 30)
    md3 = dlg.multi_dlg
    chk(shown and md3.list.item(0).checkState() == Qt.CheckState.Checked, "D 바닥 가운데 한 장 사진 — 읽기 전에 확인 창(체크 켬)")
    if shown:
        md3.accept_split()
        chk(pump_until(lambda: dlg.table.rowCount() == 1 and " 명함 01" in os.path.basename(dlg._items[0].front), 60),
            "D [나누기] 뒤 표에는 잘라 낸 조각", str([os.path.basename(it.front) for it in dlg._items]))
    dlg.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
