# -*- coding: utf-8 -*-
"""261211-242: 사진 여러 장을 골라 우클릭으로 해시태그 한꺼번에 추가 (태그 SOT §8.1.1, 사진 보기 SOT §4.20).

사용자 지시 "사진을 여러장 선택하여 마우스 옵션으로 해시태그를 추가할 수 있도록 해".
실제 MainWindow·실제 클릭으로 고르기·실제 우클릭 메뉴·실제 글자 입력(QTest). 시험 모드 설정 폴더만 쓴다.
  A 책갈피창 세 장 — 메뉴 '해시태그 추가 (3장)'(‘해시태그 편집’ 자리), 한 장이면 종전 '해시태그 편집'
  B 창 — 붙을 태그 칩, 이미 쓰는 태그가 치는 낱말로 좁혀지고 Tab 으로 완성, 빈 칸이면 [추가] 꺼짐, Enter 로 추가
  C 더하기만 — 있던 직접·자동·기본 정보·거절 기록 그대로, 이미 있는 사진은 건너뜀, 더한 태그의 거절만 풂, 있는 표기로
  D 끝나면 — 줄 꼬리·고른 것 그대로·사진 파일은 그대로·색인 태그 글·상태 줄
  E [태그 추가 되돌리기] — 기록이 전과 똑같다, 그사이 고친 기록이면 더한 태그만 뺀다, file_tags.bak.json 을 만들지 않는다
  F 썸네일 줄에서 고른 사진+동영상, 동영상만 둘, [취소]·[해시태그 수정 창 열기]
  G zip 안·휴대 장치 사진이 섞이면 흐리게 · 새 판 태그 자료면 쓰지 않는다
  H 3,000장 — 메인이 1초 넘게 서지 않는다
"""
import os, sys, tempfile, shutil, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QPoint, Qt, QTimer
QStandardPaths.setTestModeEnabled(True)                     # 검사 작성 SOT §14.7.2 의 3
from PyQt6.QtGui import QInputMethodEvent
from PyQt6.QtWidgets import QApplication, QMenu, QPushButton
from PyQt6.QtTest import QTest
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_tagadd261220_%d" % os.getpid())
import modal_guard
modal_guard.install(label=lambda: "태그 추가", dialogs=False, watch_ms=15000, echo=True)
import test_fixtures as _fx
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


def ime(ed, text):
    """한글은 입력기 확정 이벤트로 — 오프스크린 `QTest.keyClicks` 로 한글을 치면 프로세스가 죽는다."""
    for ch in text:
        ev = QInputMethodEvent()
        ev.setCommitString(ch)
        app.sendEvent(ed, ev)


seen = {"texts": [], "on": {}, "pick": None}


def fake_exec(self, *a, **k):
    acts = [x for x in self.actions() if not x.isSeparator()]
    name = lambda x: x.text().split("\t")[0]
    seen["texts"] = [name(x) for x in acts]
    seen["on"] = {name(x): x.isEnabled() for x in acts}
    pick, seen["pick"] = seen["pick"], None
    return next((x for x in acts if name(x) == pick), None)     # CtxMenu.exec 가 눌러 준다


QMenu.exec = fake_exec
M = Qt.KeyboardModifier
tmp = Path(tempfile.mkdtemp(prefix="polypdf_tagadd_"))
try:
    from PIL import Image
    for i in range(1, 6):
        Image.new("RGB", (300 + i, 200), (40 * i, 90, 160)).save(tmp / ("%d.jpg" % i), "JPEG")
    for i in (1, 2):
        (tmp / ("v%d.mp4" % i)).write_bytes(b"\0" * 64)
    J = [str(tmp / ("%d.jpg" % i)) for i in range(1, 6)]
    V = [str(tmp / ("v%d.mp4" % i)) for i in (1, 2)]
    _fx.autotag_off()
    from viewer.app import MainWindow
    mw = MainWindow(); mw._skip_save_on_close = True
    mw._prefs["photo_auto_tag"] = False
    mw.resize(1300, 900); mw.show(); pump()
    bt = mw.bookmark_tree
    mw._set_photo_mode(True)
    mw.open_folder(tmp)
    node = lambda p: next((it for it in bt._iter_file_nodes() if os.path.normcase(str(it.data(0, bt.DATA_FILE))) == os.path.normcase(p)), None)
    chk(pump(lambda: node(J[4]) is not None and node(V[1]) is not None), "준비 — 사진 5·동영상 2")
    bt.set_sort_mode(bt.SORT_NAME); pump()
    st = bt._tags

    def click(p, mod=M.NoModifier):
        it = node(p); bt.tree.scrollToItem(it)
        QTest.mouseClick(bt.tree.viewport(), Qt.MouseButton.LeftButton, mod, bt.tree.visualItemRect(it).center())
        pump()

    def menu(p, pick=None):
        seen["pick"] = pick
        bt._on_tree_context_menu(bt.tree.visualItemRect(node(p)).center())

    def drive(fn):
        """다음에 뜨는 모달 창에 fn(창) — 실제 exec 안에서."""
        out = {}

        def poll():
            d = app.activeModalWidget()
            if d is None:
                if time.monotonic() - t0 < 8:
                    QTimer.singleShot(20, poll)
                return
            try:
                fn(d, out)
            except Exception as e:
                out["err"] = repr(e); d.reject()
            out["done"] = True
        t0 = time.monotonic()
        QTimer.singleShot(20, poll)
        return out

    sel = lambda: sorted(Path(str(i.data(0, bt.DATA_FILE))).name for i in bt.tree.selectedItems())
    chips = lambda flow: [flow.itemAt(i).widget().text() for i in range(flow.count())]

    # 바탕 태그 — 4.jpg 는 다른 사진이라 '이미 쓰는 태그' 원천
    st.set(J[3], "포장단면 crack")
    st.set(J[0], "기존 포장")
    st.set_auto_part(J[1], "meta", ["2026-12-01"]); st.set_auto(J[1], ["포장", "2026-12-01"])
    st.set(J[2], "셋"); st.reject(J[2], ["칼라", "놔둠"])
    rec0 = {p: st.record(p) for p in J + V}
    bytes0 = {p: Path(p).read_bytes() for p in J}
    bak = st._bak_path()
    chk("qttest" in str(bak).lower(), "준비 — 시험 설정 폴더", str(bak))

    def idx(word):
        """사진 정보 색인의 1.jpg 줄에 그 낱말이 있나('' = 줄이 있나)."""
        from viewer import photo_index
        try:
            con = photo_index.connect_read()
            try:
                r = con.execute("SELECT name, tags FROM photos WHERE name = '1.jpg'").fetchall()
            finally:
                con.close()
        except Exception:
            return False
        return bool(r) and word in str(r)
    chk(pump(lambda: idx(""), 60), "준비 — 사진 정보 색인 줄")      # 색인이 아직이면 태그 글을 맞출 줄이 없다

    # A
    click(J[0]); menu(J[0])
    chk("해시태그 편집" in seen["texts"] and not any(t.startswith("해시태그 추가") for t in seen["texts"]), "A 한 장이면 종전 '해시태그 편집'", str(seen["texts"]))
    k1 = seen["texts"].index("해시태그 편집")
    prev1 = seen["texts"][k1 - 1]
    click(J[1], M.ControlModifier); click(J[2], M.ControlModifier)
    chk(sel() == ["1.jpg", "2.jpg", "3.jpg"], "A Ctrl+클릭으로 세 장", str(sel()))
    menu(J[1])
    L3 = "해시태그 추가 (3장)"
    chk(seen["on"].get(L3) is True and "해시태그 편집" not in seen["texts"], "A 세 장이면 '해시태그 추가 (3장)'", str(seen["texts"]))
    if L3 not in seen["texts"]:
        raise SystemExit                                  # 수정 전 코드 — 나머지는 이 줄이 있어야 한다
    chk(seen["texts"][seen["texts"].index(L3) - 1] == prev1, "A 자리는 '해시태그 편집' 자리 그대로", str(seen["texts"]))

    # B·C
    def type_in(d, o):
        o["add0"] = d.btn_add.isEnabled()
        ime(d.ed, "포")
        o["narrow"] = chips(d._sugg)
        QTest.keyClick(d.ed, Qt.Key.Key_Tab)
        o["tab"] = d.ed.text()
        d.ed.clear(); ime(d.ed, "도로 포장, 칼라")                 # 사용자 예 — 띄어쓰기도 나누기(2026-12-20)
        o["user"] = chips(d._preview)
        d.ed.clear(); ime(d.ed, "도로 포장단")
        QTest.keyClick(d.ed, Qt.Key.Key_Tab)
        o["tab2"] = d.ed.text()
        d.ed.clear()
        ime(d.ed, "#포장, 칼라, CRACK")
        o["preview"] = chips(d._preview)
        o["add1"] = d.btn_add.isEnabled()
        o["default"] = [b.text() for b in d.findChildren(QPushButton) if b.isDefault() or b.autoDefault()]
        shot = os.environ.get("POLYPDF_SHOT")
        if shot:
            app.processEvents(); d.grab().save(shot)
        QTest.keyClick(d.ed, Qt.Key.Key_Return)
    o = drive(type_in); menu(J[1], L3)
    chk(pump(lambda: o.get("done")) and not o.get("err"), "B 창이 뜬다", str(o))
    pump()
    chk(o.get("add0") is False and o.get("add1") is True, "B 빈 칸이면 [추가] 꺼짐", str(o))
    chk(o.get("narrow") == ["#포장", "#포장단면"], "B 치는 낱말로 좁혀진다", str(o.get("narrow")))
    chk(str(o.get("tab")).startswith("포장,"), "B Tab 으로 완성", repr(o.get("tab")))
    chk(o.get("user") == ["#도로", "#포장", "#칼라"], "B '도로 포장, 칼라' → 셋", str(o.get("user")))
    chk(o.get("tab2") == "도로 포장단면, ", "B 완성은 띄어쓰기 뒤 끝 낱말만", repr(o.get("tab2")))
    chk(o.get("preview") == ["#포장", "#칼라", "#crack"], "B 붙을 태그 미리보기(있는 표기로)", str(o.get("preview")))
    chk(o.get("default") == [], "B 기본 단추 없음(디자인 §2.7)", str(o.get("default")))
    chk(st.get_manual(J[0]) == ["기존", "포장", "칼라", "crack"], "C 있던 태그에 더하기만", str(st.get_manual(J[0])))
    chk(st.get_manual(J[1]) == ["칼라", "crack"] and "포장" in st.get_auto(J[1]) and st.get_auto_part(J[1], "meta") == ["2026-12-01"],
        "C 자동으로 이미 있는 태그는 두 번 붙이지 않고 자동·기본 정보 그대로", str(st.record(J[1])))
    chk(st.get_manual(J[2]) == ["셋", "포장", "칼라", "crack"] and st.get_rejected(J[2]) == ["놔둠"], "C 더한 태그의 거절만 풀림", str(st.record(J[2])))
    chk(all(st.record(p) == rec0[p] for p in (J[3], J[4], V[0])), "C 고르지 않은 파일은 그대로")

    # D
    chk(all("칼라" in node(p).text(0) or "칼라" in str(node(p).toolTip(0)) for p in J[:3]) or
        all("칼라" in " ".join(str(node(p).text(c)) for c in range(bt.tree.columnCount())) for p in J[:3]),
        "D 줄 꼬리에 새 태그", node(J[0]).text(0))
    chk(sel() == ["1.jpg", "2.jpg", "3.jpg"], "D 고른 것 그대로", str(sel()))
    chk("3장에 해시태그를 추가" in mw.status.currentMessage(), "D 상태 줄", mw.status.currentMessage())
    chk(all(Path(p).read_bytes() == bytes0[p] for p in J), "D 사진 파일은 그대로")
    chk(pump(lambda: idx("칼라"), 30), "D 사진 정보 색인의 태그 글")

    # '이미 있는 사진은 건너뜀' — 같은 것을 다시
    o = drive(lambda d, o: (ime(d.ed, "포장"), QTest.mouseClick(d.btn_add, Qt.MouseButton.LeftButton)))
    r3 = {p: st.record(p) for p in J[:3]}
    undo_btn = mw.__dict__.get("_tag_add_undo")
    menu(J[1], L3); pump(lambda: o.get("done")); pump()
    chk(all(st.record(p) == r3[p] for p in J[:3]) and "이미" in mw.status.currentMessage(), "C 모두 이미 있으면 아무것도 바꾸지 않는다", mw.status.currentMessage())

    # E
    chk(undo_btn is not None and undo_btn.isVisible() and mw.__dict__.get("_tag_add_undo") is undo_btn, "E 상태 줄에 [태그 추가 되돌리기]")
    QTest.mouseClick(undo_btn, Qt.MouseButton.LeftButton); pump()
    chk(all(st.record(p) == rec0[p] for p in J[:3]), "E 되돌리면 기록이 전과 똑같다", str([st.record(p) for p in J[:3]]))
    chk("칼라" not in node(J[0]).text(0) and mw.__dict__.get("_tag_add_undo") is None, "E 꼬리도 되돌아가고 단추는 사라진다", node(J[0]).text(0))
    from viewer import bg_write
    bg_write.flush()
    chk(not bak.exists(), "E file_tags.bak.json 은 건드리지 않는다")
    ch = st.add_manual(J[:2], ["새것"])
    st.set(J[0], st.get_manual(J[0]) + ["나중"])
    st.undo_add(ch)
    chk(st.get_manual(J[0]) == ["기존", "포장", "나중"] and st.record(J[1]) == rec0[J[1]], "E 그사이 고친 기록이면 더한 태그만 뺀다", str(st.get_manual(J[0])))
    st.put_record(J[0], rec0[J[0]])

    # E2 — 2단의 아래 책갈피창이 든 저장소가 방금 붙인 태그(261211-244) — 메뉴로 더하고 단추로 되돌린다
    from viewer.tag_store import TagStore
    low = TagStore()
    low.set(J[3], low.get_manual(J[3]) + ["아래창"])
    click(J[3]); click(J[4], M.ControlModifier)
    r4 = st.record(J[4])
    o = drive(lambda d, o: (ime(d.ed, "위창"), QTest.mouseClick(d.btn_add, Qt.MouseButton.LeftButton)))
    menu(J[3], "해시태그 추가 (2장)"); pump(lambda: o.get("done")); pump()
    chk({"아래창", "위창"} <= set(st.get_manual(J[3])) and "위창" in st.get_manual(J[4]), "E2 아래 창이 방금 붙인 태그가 남는다", str(st.record(J[3])))
    QTest.mouseClick(mw.__dict__["_tag_add_undo"], Qt.MouseButton.LeftButton); pump()
    chk("아래창" in st.get_manual(J[3]) and "위창" not in st.get_manual(J[3]) and st.record(J[4]) == r4, "E2 되돌려도 남는다", str(st.record(J[3])))

    # E3 — 추가한 뒤 사진 이름을 바꿔도 되돌리기가 듣는다(261211-244)
    r3, r4 = st.record(J[3]), st.record(J[4])
    o = drive(lambda d, o: (ime(d.ed, "이름전"), QTest.mouseClick(d.btn_add, Qt.MouseButton.LeftButton)))
    menu(J[3], "해시태그 추가 (2장)"); pump(lambda: o.get("done")); pump()
    new3 = str(Path(J[3]).with_name("새이름.jpg"))
    os.rename(J[3], new3); bt._after_rename(node(J[3]), Path(J[3]), Path(new3)); pump()
    chk("이름전" in st.get_manual(new3), "E3 준비 — 이름을 바꾼 사진에 태그가 따라온다", str(st.record(new3)))
    QTest.mouseClick(mw.__dict__["_tag_add_undo"], Qt.MouseButton.LeftButton); pump()
    chk(st.record(new3) == r3 and st.record(J[4]) == r4 and st.record(J[3]) is None, "E3 되돌리면 새 이름의 사진에서 빠진다", str((st.record(new3), st.record(J[4]), st.record(J[3]))))
    os.rename(new3, J[3]); bt._after_rename(node(new3), Path(new3), Path(J[3])); pump()

    # F — 썸네일 줄(사진 + 동영상)
    click(J[0])                                           # 책갈피창에서 여럿 고르면 줄은 고른 것만 — 하나로 되돌려 폴더 전체를
    strip = mw._photo_strip_widget(create=False)
    chk(strip is not None and pump(lambda: V[0] in strip._items or any(os.path.normcase(x) == os.path.normcase(V[0]) for x in strip._items)), "F 썸네일 줄")

    def sclick(p, mod=M.NoModifier):
        if not pump(lambda: p in strip._items, 5):
            print("   줄:", [Path(x).name for x in strip.paths()], [Path(x).name for x in strip._items])
        it = strip._items[p]; strip.scrollToItem(it)
        QTest.mouseClick(strip.viewport(), Qt.MouseButton.LeftButton, mod, strip.visualItemRect(it).center()); pump()
        if mod == M.NoModifier:                           # 사진이 열린 뒤에 다음을 — 늦게 열리며 고른 칸이 하나로 돌아간다
            pump(lambda: os.path.normcase(str(mw.main_view.current_file() or "")) == os.path.normcase(p), 5); pump()
    sclick(J[4]); sclick(V[0], M.ControlModifier)
    chk(sorted(strip.selected_paths()) == sorted([J[4], V[0]]), "F 사진 하나 + 동영상 하나", str(strip.selected_paths()))
    L2 = "해시태그 추가 (2장)"
    add = lambda word: (lambda d, o: (ime(d.ed, word), QTest.mouseClick(d.btn_add, Qt.MouseButton.LeftButton)))
    o = drive(add("현장")); seen["pick"] = L2
    strip.menuRequested.emit(J[4], QPoint(10, 10)); pump(lambda: o.get("done")); pump()
    chk(L2 in seen["texts"] and "현장" in st.get(J[4]) and "현장" in st.get(V[0]), "F 썸네일 줄 — 동영상이 섞여도 둘 다", str(seen["texts"]))
    chk(sorted(strip.selected_paths()) == sorted([J[4], V[0]]), "F 썸네일 줄 고른 것 그대로", str(strip.selected_paths()))
    sclick(V[0]); sclick(V[1], M.ControlModifier)
    o = drive(add("동영상태그")); seen["pick"] = L2
    strip.menuRequested.emit(V[0], QPoint(10, 10)); pump(lambda: o.get("done")); pump()
    chk(L2 in seen["texts"] and all("동영상태그" in st.get(v) for v in V), "F 동영상만 둘 골라도", str(seen["texts"]))
    r = {v: st.record(v) for v in V}
    o = drive(lambda d, o: (ime(d.ed, "버림"), QTest.mouseClick(d.btn_cancel, Qt.MouseButton.LeftButton))); seen["pick"] = L2
    strip.menuRequested.emit(V[0], QPoint(10, 10)); pump(lambda: o.get("done")); pump()
    chk(all(st.record(v) == r[v] for v in V), "F [취소] 는 아무것도 하지 않는다")
    sclick(J[0]); sclick(J[4], M.ControlModifier)
    chk(sorted(strip.selected_paths()) == sorted([J[0], J[4]]), "F 사진 둘 고름", "%s %s" % (strip.selected_paths(), mw.main_view.current_file()))
    o = drive(lambda d, o: QTest.mouseClick(d.btn_edit, Qt.MouseButton.LeftButton)); seen["pick"] = L2
    strip.menuRequested.emit(J[0], QPoint(10, 10)); pump(lambda: o.get("done"))
    o2 = drive(lambda d, o: (o.update(cls=type(d).__name__, paths=list(getattr(d, "_paths", []))), d.reject()))
    pump(lambda: o2.get("done")); pump()
    chk(o2.get("cls") == "TagApplyDialog" and sorted(o2.get("paths") or []) == sorted([J[0], J[4]]), "F [해시태그 수정 창 열기] — 썸네일 줄에서 고른 사진으로", str(o2))

    # G
    real = mw._photo_any_cached
    mw._photo_any_cached = lambda ps: any(str(p) == J[0] for p in ps or ())
    strip.menuRequested.emit(J[0], QPoint(10, 10)); pump()
    chk(seen["on"].get(L2) is False, "G zip 안·휴대 장치 사진이 섞이면 흐리게", str(seen["on"].get(L2)))
    mw._photo_any_cached = real
    st.newer = True
    r0 = st.record(J[0])
    chk(st.add_manual([J[0]], ["안됨"]) == {} and st.record(J[0]) == r0, "G 새 판 태그 자료면 쓰지 않는다")
    st.newer = False

    # H — 저장소에 3,000장(가짜 경로)
    from viewer.widgets import tag_add_dialog as T
    many = [str(tmp / "big" / ("%04d.jpg" % i)) for i in range(3000)]
    t = time.perf_counter(); n = T.apply_add(mw, many, ["대량", "시험"]); dt = time.perf_counter() - t
    t = time.perf_counter(); mw._tag_add_undo.click(); du = time.perf_counter() - t
    print("   3,000장 추가 %.3f초 · 되돌리기 %.3f초" % (dt, du))
    chk(n == 3000 and dt < 1.0 and du < 1.0, "H 3,000장 — 메인 1초 안", "%.2f %.2f" % (dt, du))
    chk(not any(st.get(p) for p in many), "H 되돌리기")
    pump()
    mw.close()
except SystemExit:
    pass
except Exception:
    import traceback
    traceback.print_exc(file=sys.stdout)
    fails.append("예외")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\nRESULT:", "ALL PASS" if not fails else "%d FAIL" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
