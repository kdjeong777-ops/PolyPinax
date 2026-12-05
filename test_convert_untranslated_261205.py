# -*- coding: utf-8 -*-
"""261205-50(형식 변환 SOT §2.6.1 · 단어장 SOT §3.1·§4.1·§5.2): 미번역 단어 엑셀 → 사용자 사전.

사용자 지시(2026-12-05): "번역 후 적절한 번역이 되지 않은 단어는 알파벳 순으로 정리해서 엑셀 자료로 저장해서 제공해. 그리고, 이 엑셀자료를
사용자가 내용(영어단어, 한글단어, 한글뜻, 영어뜻)을 엑셀를 수정하여 사용자 사전으로 등록할 수 있도록 해. 번역이 되지 않는 단어는 기존 사용자
단어장 등에 없어야 해" · 결정: 문서 번역 끝에 자동 · 남은 원문 낱말, 약어 제외 · '용어집 가져오기' 에서 확인 한 번 · 추가일·수정일 기록.

시험 모드 설정 폴더의 실제 DictStore · 실제 MainWindow 처리기(`_run_convert`·`_action_import_glossary`·Word 저장 일)로, 내부 엔진만 대역
(정해 둔 낱말만 번역문에 남긴다 — 모델 품질은 텍스트 창 검사 몫):
A 영→한 문서 번역 → `Paper_한글_미번역 단어.xlsx`: 남은 영어 낱말만·알파벳 순·복수 합침·약어·단위·숫자 섞임·웹 주소·고유 명사·기능어·
  사전(사용자·사전 층)에 있는 낱말 빠짐 · 머리 줄 넷 · 낱말은 영어단어 칸
B 남은 낱말이 없으면 엑셀이 없다(지난 목록도 지운다)
C 변환 끝 알림에 '미번역 단어 n개 → 파일'
D 고친 엑셀을 '용어집 가져오기' → 확인 한 번 → 더함·바꿈·건너뜀, 같은 단어는 엑셀 값·빈 뜻은 그대로, 두 단어 빠진 행 건너뜀
E 추가일·수정일 — 옛 user_dict.db 는 추가일을 수정일로 채움, 고치면 수정일만, upsert 도 추가일 유지 · 사용자 뜻 편집 창 칸 여섯
F 다음 번역에서는 넣은 단어가 목록에 없다 · 한→영은 남은 한글 낱말(조사 뗌)이 한글단어 칸, 가나다 순
G 텍스트 창 Word 번역 저장도 옆에 엑셀
"""
import os, sys, tempfile, shutil, threading, sqlite3
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QMessageBox, QFileDialog

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_untranslated_%d" % os.getpid())
import test_fixtures as fx
import modal_guard
guard = modal_guard.install(label=lambda: "미번역 단어", echo=False)

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def wait_until(cond, sec=60):
    import time
    t0 = time.time()
    while not cond() and time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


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


EN_LINES = [
    "Pavements and the pavement surface were tested by Smith with AASHTO methods.",
    "The asphalt binder showed zarbing at 20 MPa in the B2 section, see www.example.com for florbs.",
    "Older pavements need repair.",
]
KO_LINES = ["아스팔트 포장을 시험하였다.", "다짐도가 높았다."]


def pdf(dst, lines, ko=False):
    import fitz
    kw = dict(fontsize=11, fontfile=fx._KRFONT, fontname="kr") if (ko and fx._KRFONT) else dict(fontsize=11)
    doc = fitz.open()
    pg = doc.new_page(width=595, height=842)
    y = 90
    for t in lines:
        pg.insert_text((60, y), t, **kw); y += 24
    doc.save(str(dst)); doc.close()


class FakeEngine:
    """번역문 = '[번역]' + 원문 낱말 가운데 LEAVE 에 든 것만(남은 원문 낱말을 정해 둔다)."""
    LEAVE = set()

    def __init__(self, *a, **k):
        self.remember = True
        self.memory = None

    def translate_text(self, text, pair, terms=()):
        kept = [w for w in str(text).replace(",", " ").replace(".", " ").split() if w.strip() in FakeEngine.LEAVE]
        return ("[번역] " if pair == "en-ko" else "[EN] ") + " ".join(kept)

    def unload(self):
        pass


def read_xlsx(p):
    from openpyxl import load_workbook
    wb = load_workbook(str(p), read_only=True)
    rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    wb.close()
    return rows


root = Path(tempfile.mkdtemp(prefix="polypdf_untr_"))
mw = None
try:
    from viewer.study import offline_mt as mt
    from viewer.study.dict_store import DictStore, USER_SOURCE_ID
    try:
        from viewer.convert import untranslated
    except ImportError:                 # 수정 전 코드 — 나머지 검사가 무엇이 없는지 보이게
        class untranslated:                # noqa: N801
            collect = staticmethod(lambda *a, **k: None)
            base_form = staticmethod(lambda w: w)
            after_translate = staticmethod(lambda *a, **k: None)
            xlsx_path = staticmethod(lambda p: Path(str(p) + '.none.xlsx'))
            note_for = staticmethod(lambda *a, **k: '')
    real_engine = mt.Engine
    mt.Engine = FakeEngine

    ds = DictStore()
    ds.add_entry(source_id=USER_SOURCE_ID, term_en="binder", term_ko="바인더")
    ds.add_source("t_base", "시험 사전", kind="base", priority=50)
    ds.add_entries("t_base", [{"term_en": "asphalt", "term_ko": "아스팔트"}, {"term_ko": "포장", "term_en": "pavement"}])
    ds.close()

    fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow()
    fx.autotag_off(mw)

    # ── A·C 영→한 문서 번역(실제 _run_convert) ──
    src = root / "Paper.pdf"
    pdf(src, EN_LINES)
    FakeEngine.LEAVE = {"Pavements", "pavement", "pavements", "Smith", "AASHTO", "asphalt", "binder", "zarbing", "MPa",
                        "B2", "www.example.com", "florbs", "the", "The", "Older"}
    guard.seen.clear()
    QMessageBox.question = staticmethod(lambda *a, **k: (guard.note("question", a[2] if len(a) > 2 else ""),
                                                         QMessageBox.StandardButton.No)[1])
    mw._run_convert([str(src)], "tr_docx", None, translate={"engine": "internal"})
    wait_until(lambda: (root / "Paper_한글.docx").exists())
    xl = root / "Paper_한글_미번역 단어.xlsx"
    chk(xl.exists(), "A 결과 옆에 '<결과 이름>_미번역 단어.xlsx'", str([p.name for p in root.iterdir()]))
    rows = read_xlsx(xl) if xl.exists() else [[]]
    chk(rows[0] == ["영어단어", "한글단어", "한글뜻", "영어뜻"], "A 머리 줄 넷", str(rows[0]))
    words = [r[0] for r in rows[1:]]
    # 사전에 있는 pavement(사전 층)·binder(사용자)·asphalt(사전 층), 약어 AASHTO, 단위 MPa, 숫자 섞임 B2, 웹 주소, 고유 명사 Smith,
    # 기능어 the, 원문에 소문자로 없는 Older 는 빠진다(낱말은 동봉 사전에 없을 지어낸 것 — 시험 PC 사전이 배경에서 실린다)
    chk(words == ["florbs", "zarbing"], "A 남은 낱말만·알파벳 순·빼는 것 모두 빠짐", str(words))
    chk(all((r[1] or "") == "" for r in rows[1:]), "A 영→한은 낱말이 영어단어 칸, 나머지 칸 비움")
    qs = [t for _l, k, t in guard.seen if k == "question"]
    chk(any("미번역 단어 2개" in t and "Paper_한글_미번역 단어.xlsx" in t for t in qs),
        "C 변환 끝 알림에 미번역 단어 줄", str(qs))

    # pavement 이 사전에 없을 때는 복수와 합쳐 기본꼴 하나
    words2 = untranslated.collect([(0, [{"text": "pavements pavement"}])],
                                  [(0, [{"text": "x pavements pavement cases"}])], "en-ko")
    chk(words2 is not None and "pavement" not in words2 and "pavements" not in words2, "A 사전 층 표제어 pavement 는 복수꼴도 빠짐", str(words2))
    chk(untranslated.base_form("cases") == "case" and untranslated.base_form("classes") == "class"
        and untranslated.base_form("studies") == "study", "A 복수 기본꼴(cases·classes·studies)")

    # ── B 남은 낱말 없음 → 엑셀 없음(지난 목록 지움) ──
    FakeEngine.LEAVE = set()
    os.remove(root / "Paper_한글.docx")
    mw._run_convert([str(src)], "tr_docx", None, translate={"engine": "internal"})
    wait_until(lambda: (root / "Paper_한글.docx").exists())
    chk(not xl.exists(), "B 0개면 엑셀을 만들지 않고 지난 목록을 지운다", str([p.name for p in root.iterdir()]))

    # ── D 엑셀 고쳐 들이기(실제 '용어집 가져오기') ──
    from openpyxl import Workbook
    ds = DictStore()
    ds.add_entry(source_id=USER_SOURCE_ID, term_en="rut", term_ko="바퀴자국", def_ko="있던 뜻")
    ds.close()
    wb = Workbook(); ws = wb.active
    ws.append(["영어단어", "한글단어", "한글뜻", "영어뜻"])
    ws.append(["zarbing", "소성변형", "바퀴 자국 변형", "permanent deformation"])   # 더함
    ws.append(["rut", "바퀴 패임", "", "a groove"])                                # 바꿈(빈 한글뜻은 그대로)
    ws.append(["florbs", "", "", ""])                                            # 건너뜀(한글단어 없음)
    ws.append(["binder", "바인더", "", ""])                                        # 건너뜀(바뀐 것 없음)
    imp = root / "edited.xlsx"
    wb.save(str(imp))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(imp), ""))
    QMessageBox.question = staticmethod(lambda *a, **k: (guard.note("question", a[2] if len(a) > 2 else ""),
                                                         QMessageBox.StandardButton.Yes)[1])
    guard.seen.clear()
    mw._action_import_glossary()
    qs = [t for _l, k, t in guard.seen if k == "question"]
    infos = [t for _l, k, t in guard.seen if k == "information"]
    chk(len(qs) == 1 and "행 3개" in qs[0], "D 확인 한 번 — 두 단어가 다 있는 행 수(4행 중 3)", str(qs))
    chk(any("더함 1개 · 바꿈 1개 · 건너뜀 2개" in t for t in infos), "D 끝 알림 더함·바꿈·건너뜀", str(infos))
    ds = DictStore()
    got = {e["term_en"]: e for e in ds.user_entries()}
    ds.close()
    chk(got.get("zarbing", {}).get("term_ko") == "소성변형" and got["zarbing"].get("def_en") == "permanent deformation",
        "D 새 단어는 사용자 사전에", str(got.get("zarbing")))
    chk(got.get("rut", {}).get("term_ko") == "바퀴 패임" and got["rut"].get("def_ko") == "있던 뜻"
        and got["rut"].get("def_en") == "a groove", "D 같은 단어는 엑셀 값·빈 뜻 칸은 있던 값", str(got.get("rut")))

    # ── E 날짜 ──
    r = got.get("zarbing") or {}
    chk(bool(r.get("created_at")) and r.get("created_at") == r.get("updated_at"), "E 더하면 추가일 = 수정일", str(r))
    ds = DictStore()
    ds.conn.execute("UPDATE u.dict_entry SET created_at='2020-01-01T00:00:00', updated_at='2020-01-01T00:00:00'"
                    " WHERE term_en='zarbing'")
    ds.conn.commit()
    ds.update_entry(int(r["entry_id"]), def_ko="고친 뜻")
    e2 = [e for e in ds.user_entries() if e["term_en"] == "zarbing"][0]
    chk(e2["created_at"] == "2020-01-01T00:00:00" and e2["updated_at"] > "2020", "E 고치면 수정일만", str(e2))
    ds.upsert_user_term("zarbing", "소성 변형")
    e3 = [e for e in ds.user_entries() if e["term_en"] == "zarbing"]
    chk(len(e3) == 1 and e3[0]["created_at"] == "2020-01-01T00:00:00" and e3[0]["term_ko"] == "소성 변형",
        "E upsert_user_term 도 추가일 유지", str(e3))
    ds.close()
    old = root / "old"
    old.mkdir()
    c = sqlite3.connect(str(old / "user_dict.db"))
    c.execute("CREATE TABLE dict_entry(entry_id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT, term_ko TEXT,"
              " term_en TEXT, norm_ko TEXT, norm_en TEXT, def_ko TEXT, def_en TEXT, examples TEXT, reference TEXT,"
              " level TEXT, hanja TEXT, image TEXT DEFAULT '', image_ref TEXT DEFAULT '', enabled INTEGER DEFAULT 1,"
              " updated_at TEXT)")
    c.execute("INSERT INTO dict_entry(entry_id,source_id,term_ko,term_en,norm_ko,norm_en,updated_at)"
              " VALUES(1000000005,'user','옛말','oldword','옛말','oldword','2021-05-06T07:08:09')")
    c.commit(); c.close()
    od = DictStore(old / "dict.db")
    oe = od.user_entries()
    od.close()
    chk(len(oe) == 1 and oe[0].get("created_at") == "2021-05-06T07:08:09", "E 옛 user_dict.db 는 추가일을 수정일로", str(oe))
    from viewer.widgets.user_terms_dialog import UserTermsDialog
    ds = DictStore()
    dlg = UserTermsDialog(ds, lambda e: None)
    heads = [dlg.table.horizontalHeaderItem(i).text() for i in range(dlg.table.columnCount())]
    chk(heads[-2:] == ["추가일", "수정일"], "E 사용자 뜻 편집 창에 추가일·수정일", str(heads))
    row = [i for i in range(dlg.table.rowCount()) if dlg.table.item(i, 1).text() == "zarbing"]
    chk(bool(row) and dlg.table.item(row[0], 4).text() == "2020-01-01", "E 날짜는 YYYY-MM-DD",
        str([dlg.table.item(row[0], c).text() for c in range(6)] if row else None))
    dlg.close(); ds.close()

    # ── F 다음 번역 — 넣은 단어는 목록에 없다 · 한→영 ──
    FakeEngine.LEAVE = {"zarbing", "florbs"}
    os.remove(root / "Paper_한글.docx")
    mw._run_convert([str(src)], "tr_docx", None, translate={"engine": "internal"})
    wait_until(lambda: (root / "Paper_한글.docx").exists())
    words = [r[0] for r in read_xlsx(xl)[1:]] if xl.exists() else []
    chk(words == ["florbs"], "F 사용자 사전에 넣은 zarbing 은 다음 목록에 없다", str(words))
    ko_rows = [(0, [{"text": t} for t in KO_LINES])]
    tr_rows = [(0, [{"text": "[EN] asphalt 뀽뀽도가 tested"}, {"text": "[EN] 뷁뷁체를 made 꿻꿻"}])]
    kw = untranslated.collect(ko_rows, tr_rows, "ko-en")
    chk(kw == sorted(["꿻꿻", "뀽뀽도", "뷁뷁체"]), "F 한→영은 남은 한글 낱말(조사 뗌)·가나다 순", str(kw))
    kx = root / "ko_eng.docx"
    untranslated.after_translate(ko_rows, tr_rows, "ko-en", kx)
    kp = untranslated.xlsx_path(kx)
    kr = read_xlsx(kp) if kp.exists() else [[], []]
    chk([r[1] for r in kr[1:]] == sorted(["꿻꿻", "뀽뀽도", "뷁뷁체"]) and all((r[0] or "") == "" for r in kr[1:]),
        "F 한→영은 한글단어 칸", str(kr))

    # ── G 텍스트 창 Word 번역 저장 ──
    from viewer.text_word import export_docx_views_job
    FakeEngine.LEAVE = {"florbs"}
    dst = root / "View_한글.docx"
    ok, msg, made = in_thread(lambda: export_docx_views_job(str(src), [0], {}, paths={"tr": str(dst)},
                                                            direction="en-ko"))
    gx = untranslated.xlsx_path(dst)
    chk(ok and gx.exists() and [r[0] for r in read_xlsx(gx)[1:]] == ["florbs"], "G Word 번역 저장 옆에 엑셀",
        str((ok, msg, [p.name for p in root.iterdir()])))
    chk("미번역 단어 1개" in untranslated.note_for([str(dst)]), "G 상태 표시줄 글", untranslated.note_for([str(dst)]))
finally:
    try:
        mt.Engine = real_engine
    except Exception:
        pass
    if mw is not None:
        mw.close()
    shutil.rmtree(root, ignore_errors=True)

print()
print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
