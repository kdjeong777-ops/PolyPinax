# -*- coding: utf-8 -*-
"""260908-9: **SOT 준수 검사** — 규칙을 글이 아니라 검사로 지킨다.

사용자 지시(260908): "모든 SOT 에 따라 프로그램이 적합한지 검토하고 ... 이후 업그레이드시
최적의 상태를 유지하기 위해 기존 기준을 통일되게 지키기 쉽도록 수정 보완해."

문제는 규칙이 없다는 것이 아니라 **규칙이 문서에만 있다**는 것이었다. 응답성 SOT 신설의
계기도 그랬다 — "규칙이 산문 한가운데 섞여 있어 새 기능을 넣는 사람이 읽지 않았다"
(응답성 §1). 감사(260908-9)에서 실제로 셋이 어긋나 있었다.

  ① `AutoTagWorker` 가 `dict.db` 를 `sqlite3.connect` 로 직접 열었다(대기 상한 기본 5초)
  ② 새 워커 `TextOcrPageWorker` 가 응답성 §4.4 감사표에 없었다
  ③ 새 검사가 **업무 문서 절대경로**를 하드코딩했다(공개 저장소·가짜 통과, CLAUDE.md §3)

이 파일은 그런 어긋남을 **다음부터는 검사가 잡게** 한다. 문서를 고치는 사람과 코드를
고치는 사람이 달라도, 스위트를 돌리면 어긋남이 드러난다.

※ 이 검사는 **규칙의 소유자가 아니다.** 규칙 본문은 각 SOT 가 갖는다. 여기서는
  '기계로 확인할 수 있는 형태'만 다시 적는다. 규칙이 바뀌면 SOT 를 먼저 고치고
  이 파일을 맞춘다(CLAUDE.md §4).
"""
import os, re, sys, subprocess

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pathlib import Path

ROOT = Path(HERE)
SOT_DIR = ROOT.parent                       # PolyPDF/ — SOT 문서가 있는 곳(비공개)
NL = chr(10)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra)
    if not cond:
        fails.append(msg)


def py_files():
    for p in sorted((ROOT / "viewer").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        yield p


def read(p):
    try:
        return p.read_text(encoding="utf-8")
    except Exception:
        return ""


def strip_comments(src: str) -> str:
    """주석·독스트링 안의 '위반처럼 보이는 글'을 세지 않게 걷어낸다."""
    out = []
    for ln in src.splitlines():
        t = ln.split("#", 1)[0]
        out.append(t)
    s = NL.join(out)
    s = re.sub(r'"""(?:.|\n)*?"""', '""', s)
    s = re.sub(r"'''(?:.|\n)*?'''", "''", s)
    return s


CODE = {p: strip_comments(read(p)) for p in py_files()}
SOTS = {p.name: read(p) for p in sorted(SOT_DIR.glob("*.md"))}
SOT_ALL = NL.join(SOTS.values())
HAVE_SOT = bool(SOTS)

print("=== 응답성 SOT §4 ⑤ — SQLite 연결 표준 ===")
bad = [p for p, s in CODE.items()
       if "sqlite3.connect(" in s and p.name != "dbutil.py"]
chk(not bad, "⑤ `sqlite3.connect` 를 직접 부르는 곳이 없다(dbutil 만)",
    str([p.name for p in bad]))
users = [p for p, s in CODE.items() if "dbutil" in s or "_dbutil" in s or "_db." in s]
chk(len(users) >= 4, "⑤ DB 를 만지는 모듈이 표준 연결을 쓴다", str(len(users)) + "개")

print(NL + "=== 응답성 SOT §4 ⑦ — 양보는 점유율로 ===")
bad = [p for p, s in CODE.items() if "time.sleep(self.YIELD_S)" in s]
chk(not bad, "⑦ `time.sleep(self.YIELD_S)` 직접 호출이 없다(pacing.pace)",
    str([p.name for p in bad]))
wk = CODE.get(ROOT / "viewer" / "workers.py", "")
chk(wk.count("_pacing.pace(self)") >= 4, "⑦ 반복형 워커가 pace 를 쓴다",
    str(wk.count("_pacing.pace(self)")) + "곳")

print(NL + "=== 응답성 SOT §4 ⑥·§6 — 메인 스레드 ===")
bad = [p for p, s in CODE.items() if re.search(r"setInterval\(\s*0\s*\)", s)]
chk(not bad, "⑥ 간격 0 반복 타이머가 없다", str([p.name for p in bad]))
bad = []
for p, s in CODE.items():
    for m in re.finditer(r"\n(\s*)while\b[^\n]*:\n((?:\1\s+[^\n]*\n)+)", s):
        if "processEvents" in m.group(2) and "should_cancel" not in m.group(2):
            bad.append(p.name)
            break
chk(not bad, "§6 `while` 안에서 `processEvents()` 로 도는 곳이 없다", str(bad))
bad = [p for p, s in CODE.items()
       if re.search(r"\.rglob\(", s) and p.name not in ("pathutil.py",)]
chk(not bad, "§6 목록 수집은 `pathutil.iter_pdfs`(취소 가능) 로만", str([str(x) for x in bad]))


def _modal_leaks():
    """응답성 SOT §9.2(점검 261205-86 D3, 261205-89): 부모를 준 대화상자를 함수 안에서 `X.exec()` 하고 지우지 않는 곳.
    `modal_util.run_modal(X)`(exec 뒤 deleteLater)·`X.deleteLater()`·`X.setAttribute(…WA_DeleteOnClose…)`·그 클래스가
    `self.setAttribute(…WA_DeleteOnClose…)` 면 됨.
    261205-91(점검 261205-91 N1): 종전 검사가 못 본 꼴 셋 — ① 첫 인자 None 에 부모를 뒤(`parent=self`·위치 인자 `self`)로 줌
    ② 클래스 안 다른 상자에만 건 `WA_DeleteOnClose` 를 클래스 전체로 봄 ③ 창을 만들어 돌려주는 함수(`self.region_dialog(…)`·
    `_dialog_cls()(…)` — 이름에 dialog) — 셋 다 잡는다."""
    import ast
    trees = {}
    for p in py_files():
        if "_vendor" in p.parts:
            continue
        try:
            trees[p] = ast.parse(read(p))
        except SyntaxError:
            continue
    selfdel = {c.name for t in trees.values() for c in ast.walk(t)
               if isinstance(c, ast.ClassDef)
               and re.search(r"self\.setAttribute\([^\n]*WA_DeleteOnClose", ast.unparse(c))}

    def _none(x):
        return isinstance(x, ast.Constant) and x.value is None

    out = []
    for p, t in trees.items():
        for f in ast.walk(t):
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            src = ast.unparse(f)
            for n in ast.walk(f):
                if not (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.value, ast.Call)):
                    continue
                tg = n.targets[0]
                if isinstance(tg, ast.Tuple) and tg.elts:
                    tg = tg.elts[0]                   # dlg, ed = self.region_dialog(…)
                name = ast.unparse(tg)
                fn = n.value.func
                cn = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                is_cls = cn.endswith("Dialog") or cn in ("QMessageBox", "QDialog")
                is_fac = not is_cls and "dialog" in ast.unparse(fn).lower()   # 창을 만들어 돌려주는 함수 — 부모는 그 안에서
                if not (is_cls or is_fac) or cn in selfdel:
                    continue
                if is_cls:
                    a, kw = n.value.args, n.value.keywords
                    parented = ((a and not _none(a[0]))
                                or any(k.arg == "parent" and not _none(k.value) for k in kw)
                                or any(isinstance(x, ast.Name) and x.id == "self" for x in a))
                    if not parented:
                        continue
                if (name + ".exec(") not in src or (name + ".deleteLater(") in src:
                    continue
                if re.search(re.escape(name) + r"\.setAttribute\([^\n]*WA_DeleteOnClose", src):
                    continue
                out.append("%s:%d %s" % (p.relative_to(ROOT).as_posix(), n.lineno, cn or ast.unparse(fn)))
    return out


bad = _modal_leaks()
chk(not bad, "§9.2 부모를 준 모달 창은 exec 뒤 지운다(modal_util.run_modal) — 열 때마다 메인창 아래 쌓이지 않게",
    "%d곳 %s" % (len(bad), bad[:10]))


def _menu_leaks():
    """응답성 SOT §9.2(261211-154, 점검 261211-153): 함수 안에서 부모를 주고 새로 지은 팝업 메뉴를 `X.exec()` 하고 지우지 않는 곳.
    메뉴 = `QMenu`·이름이 `…Menu` 인 클래스(`CtxMenu`·`_HelpMenu` 등, 부모 인자가 있을 때)·이름에 `menu` 가 든 함수가 돌려준 것
    (`self._build_settings_menu()`·`keep_open_menu(…)`). `modal_util.run_menu(X, …)`·`X.deleteLater()`·`WA_DeleteOnClose` 면 됨.
    이름 없이 바로 부르는 `QMenu(self).exec(…)`·`f(QMenu(self)).exec(…)` 도 잡는다.
    261211-161(점검 261211-158 K3): 이름으로 메뉴임을 알 수 없는 것(`m = fn()` — 리본 우클릭 공급 함수가 돌려준 메뉴)은
    **자리를 받는 `m.exec(자리)`** 로 메뉴로 본다 — 대화상자의 `exec()` 는 인자가 없다. 인자를 받는 다른 exec(`QDrag.exec(동작)`)는 뺀다.
    한 번 만들어 다시 쓰는 메뉴를 돌려주는 함수를 이렇게 부르는 곳은 없어야 한다(그런 메뉴는 `self.x_menu.exec` 로 — 이름이 속성이라 보지 않는다)."""
    import ast
    out = []

    def _none(x):
        return isinstance(x, ast.Constant) and x.value is None

    _NOT_MENU_EXEC = ("QDrag",)        # 인자를 받지만 메뉴가 아닌 exec

    def _menu_cls(cn):
        return cn == "QMenu" or ((cn[:1].isupper() or cn.startswith("_")) and cn.endswith("Menu"))

    for p in py_files():
        if "_vendor" in p.parts:
            continue
        try:
            t = ast.parse(read(p))
        except SyntaxError:
            continue
        for f in ast.walk(t):
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            src = ast.unparse(f)
            for n in ast.walk(f):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.value, ast.Call):
                    name = ast.unparse(n.targets[0])
                    fn = n.value.func
                    cn = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                    is_cls = _menu_cls(cn)
                    at_pos = cn not in _NOT_MENU_EXEC and not cn.endswith("Dialog") and any(
                        isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "exec"
                        and ast.unparse(c.func.value) == name and c.args for c in ast.walk(f))
                    if not (is_cls or "menu" in cn.lower() or at_pos):
                        continue
                    if is_cls:
                        a = [x for x in n.value.args if not (isinstance(x, ast.Constant) and isinstance(x.value, str))]
                        if not ((a and not _none(a[0])) or any(k.arg == "parent" and not _none(k.value) for k in n.value.keywords)):
                            continue
                    if (name + ".exec(") not in src or (name + ".deleteLater(") in src:
                        continue
                    if re.search(r"run_menu\(\s*" + re.escape(name) + r"\b", src) \
                            or re.search(re.escape(name) + r"\.setAttribute\([^\n]*WA_DeleteOnClose", src):
                        continue
                    out.append("%s:%d %s" % (p.relative_to(ROOT).as_posix(), n.lineno, cn))
                elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "exec":
                    for c in ast.walk(n.func.value):
                        if isinstance(c, ast.Call):
                            cn = c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
                            if _menu_cls(cn) and c.args and not _none(c.args[0]):
                                out.append("%s:%d %s(…).exec" % (p.relative_to(ROOT).as_posix(), n.lineno, cn))
                                break
    return out


bad = _menu_leaks()
chk(not bad, "§9.2 누를 때마다 새로 짓는 팝업 메뉴는 exec 뒤 지운다(modal_util.run_menu) — 부모 아래 쌓이지 않게",
    "%d곳 %s" % (len(bad), bad[:10]))

print(NL + "=== 응답성 SOT §4.4 — 워커는 감사표에 등재 ===")
worker_names = sorted(set(re.findall(r"^class\s+([A-Za-z_]*Worker)\(",
                                     read(ROOT / "viewer" / "workers.py"), re.M)))
chk(len(worker_names) >= 10, "§4.4 워커를 찾았다", str(len(worker_names)) + "개")
if HAVE_SOT:
    resp = SOTS.get("응답성 작업 계획서.md", "")
    miss = [w for w in worker_names if not w.startswith("_") and w not in resp]
    chk(not miss, "§4.4 모든 워커가 감사표에 있다", str(miss))
else:
    print("SKIP - SOT 문서를 찾을 수 없다(공개 저장소 단독 실행)")

print(NL + "=== 마스터 §14.7 — 검사 규약 ===")
tests = sorted(p for p in ROOT.glob("test_*.py") if p.name != "test_fixtures.py")
noqt = [p.name for p in tests if "QT_QPA_PLATFORM" not in read(p)
        and "PyQt6" in read(p)]
chk(not noqt, "§14.7 Qt 를 쓰는 검사는 모두 오프스크린", str(noqt))
# 업무 문서 절대경로 금지 — `test_ocr_bookmarks.py` 만 예외(SOT 에 명시된 사유)
SAMPLE_OK = {"test_ocr_bookmarks.py"}
bad = [p.name for p in tests
       if "_samples" in read(p) and p.name not in SAMPLE_OK
       and re.search(r"_samples[" + re.escape(chr(92)) + r"/]", read(p))]
chk(not bad, "§14.7 업무 문서 절대경로를 쓰는 검사가 없다(픽스처를 쓴다)", str(bad))


def _qt_test_end(src):
    """검사 작성 SOT #26 — 모듈 끝 문장(`if __name__` 안·끝에서 부르는 모듈 함수 끝까지)을 글로 돌려준다."""
    import ast
    tree = ast.parse(src)

    def last(body):
        s = body[-1]
        while isinstance(s, ast.If) and "__name__" in ast.unparse(s.test) and s.body:
            s = s.body[-1]
        return s
    s = last(tree.body)
    seg = ast.unparse(s)
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for c in ast.walk(s):
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in funcs:
            seg += NL + ast.unparse(last(funcs[c.func.id].body))
            break
    return seg


# #26(점검 261205-81 J3) — QApplication 을 띄우는 검사는 `sys.stdout.flush(); os._exit(…)` 로 끝낸다.
# `sys.exit`·떨어져 끝남은 Qt 정리 중 0xC0000409 로 'ALL PASS' 뒤 실패가 될 수 있다(전체 검사는 check_boot 가 막지만 직접 돌리면 남음).
bad = [p.name for p in tests if "QApplication" in read(p) and "os._exit" not in _qt_test_end(read(p))]
chk(not bad, "§14.7.2-26 QApplication 을 띄우는 검사는 끝 문장이 os._exit 다(sys.exit·그냥 끝남 금지)",
    "%d개 %s" % (len(bad), bad[:12]))
import test_fixtures as _fx
for name in ("text_pdf", "scanned_pdf", "ruled_table_pdf", "scanned_form_pdf"):
    chk(hasattr(_fx, name), "§14.7 픽스처 `%s()` 가 있다" % name)
# 261025-7(마스터 §14.7.2 의 3): 메인 창을 띄우거나 설정 폴더를 쓰는 검사는 **시험 모드나 시험 프로필**을 켠다.
#   격리 없이 돈 검사 61개가 사용자 실제 `index.db` 에 검사 임시 폴더를 넣었다(그 색인은 손상된 채 발견됐다).
_USES_APPDATA = re.compile(r"\bMainWindow\(|setApplicationName\(|from viewer import [^\n]*\bsettings_store\b"
                           r"|from viewer\.settings_store import|import viewer\.settings_store")
_ISOLATED = re.compile(r"setTestModeEnabled\(True\)|POLYPDF_PROFILE")
bad = [p.name for p in tests
       if _USES_APPDATA.search(strip_comments(read(p))) and not _ISOLATED.search(strip_comments(read(p)))]
chk(not bad, "§14.7.2-3 메인 창·설정 폴더를 쓰는 검사는 시험 모드나 시험 프로필을 켠다", str(bad))
bad = [p.name for p in tests
       if re.search(r"setApplicationName\(\s*[\"']PolyPDF[\"']\s*\)", strip_comments(read(p)))]
chk(not bad, "§14.7.2-3 검사가 앱 이름을 실제 'PolyPDF' 로 정하지 않는다", str(bad))
# 261026-5 보완(마스터 §14.7.2 의 3): 시험 모드로 메인 창을 띄우는 검사는 **고유 앱 이름**(`polypdf_<이름>_<pid>`) 또는 시험 프로필 —
#   앱 이름을 정하지 않으면 모두 `qttest/python/settings.json` 하나를 나눠 써, 한 검사가 저장한 키(법령·KCSC·KIPO)가
#   다음 검사로 새어 순서에 따라 실패했다(261026 test_panel_toolbar). 261201-8: 남은 36개를 `test_fixtures.app_name(…)` 으로 옮겨 비었다 —
#   예외를 다시 두지 않는다(새 검사는 `app_name` 이나 `setApplicationName`).
APPNAME_KNOWN = set()
_shared = {p.name for p in tests
           if "setTestModeEnabled(True)" in strip_comments(read(p)) and re.search(r"\bMainWindow\(", strip_comments(read(p)))
           and "setApplicationName(" not in strip_comments(read(p)) and "app_name(" not in strip_comments(read(p))
           and "POLYPDF_PROFILE" not in strip_comments(read(p))}
chk(not (_shared - APPNAME_KNOWN), "§14.7.2-3 시험 모드로 메인 창을 띄우는 새 검사는 고유 앱 이름을 정한다", str(sorted(_shared - APPNAME_KNOWN)))
chk(not (APPNAME_KNOWN - _shared), "§14.7.2-3 고유 앱 이름으로 옮긴(또는 없앤) 파일은 APPNAME_KNOWN 에서 뺀다", str(sorted(APPNAME_KNOWN - _shared)))
# 261201-8(§14.7.2-3): 앱(main.py)을 시험 프로필로 띄우는 검사는 끝에 그 설정 폴더를 지운다 — `LocalTools\<APP_ID>-bzt…`·`-ptest…` 가 남았다.
bad = [p.name for p in tests if p.name != "test_fixtures.py"
       and re.search(r"POLYPDF_PROFILE\s*=", strip_comments(read(p))) and "main.py" in strip_comments(read(p))
       and not re.search(r"drop_profile\(|rmtree\(", strip_comments(read(p)))]
chk(not bad, "§14.7.2-3 앱을 시험 프로필로 띄운 검사는 끝에 그 폴더를 지운다(test_fixtures.drop_profile)", str(bad))
# 261025-13(마스터 §14.7.2 의 6): 메인 창을 띄우는 검사·도구는 오프스크린 모달을 `modal_guard.install(` 로 닫는다 — 각자 막던 방식을
#   새 도구가 빠뜨려 261025 오래 켜 두기 시험이 안내 창에서 77분 멈췄다. 아래는 그 전부터 있던 것(각자 막거나 모달이 안 뜬다) — **줄기만 한다**:
#   새 파일은 여기에 더하지 않고 `modal_guard` 를 쓴다. 옮긴 파일은 여기서 뺀다.
MODAL_KNOWN = {
    "test_about_notice.py", "test_auto_tag.py",
    "test_batch13.py", "test_batch19.py", "test_bookmark_gen_261019.py", "test_boundary_e2e.py", "test_capture.py",
    "test_capture_region_drag_261014.py", "test_close_edit_confirm.py", "test_compare_261014.py", "test_convert_261014.py",
    "test_convert_docx_261014.py", "test_convert_hwpx_261014.py", "test_convert_pptx_261014.py",
    "test_convert_word_com_261014.py", "test_cross_file_nav.py", "test_darktheme.py", "test_db_lock.py",
    "test_deco_copy_paste.py", "test_design_bk_status_count.py", "test_design_ribbon_tabs_261025.py",
    "test_design_toolbar_icons_261025.py", "test_draw_paint.py", "test_draw_unify.py", "test_dualpane.py", "test_edit_undo.py",
    "test_edit_undo2.py", "test_favorites_menu_groups.py", "test_file_rename_menu.py", "test_folder_scan.py",
    "test_fullwidth.py", "test_global_capture_mode.py", "test_hyperlink_integration.py",
    "test_i18n_core.py", "test_i18n_external.py", "test_i18n_keys.py", "test_i18n_packs.py", "test_i18n_panel_layout.py",
    "test_i18n_settings_layout.py", "test_i18n_switch.py", "test_image_annot.py", "test_image_geom.py", "test_image_tools.py",
    "test_index_corrupt_recover.py", "test_index_newfile.py", "test_input_highlight.py", "test_input_view_source.py",
    "test_main_draw_v2.py", "test_merge2.py", "test_merge_fast.py", "test_merge_phase2.py", "test_merge_preview_peer.py",
    "test_merge_thread.py", "test_merge_toc.py", "test_nav_save_index.py", "test_nup_create_261021.py",
    "test_nup_preset_order.py", "test_ocr_batch_261014.py", "test_open_multi_files.py", "test_page_crop.py",
    "test_page_edit_save_bg.py", "test_page_nav_261014.py", "test_page_rotate_save.py", "test_page_split.py",
    "test_page_upright.py", "test_pageedit.py", "test_panel_input_261014.py", "test_panel_toolbar.py",
    "test_paste_save_menu_261017.py", "test_pdf_compress_261014.py", "test_pen45.py", "test_perf_lite_flip.py",
    "test_perf_open_page.py", "test_perf_study_reads.py", "test_perpane_combo.py", "test_prefs_allowlist.py",
    "test_present_backzone_261025.py", "test_present_decorations.py", "test_present_options.py",
    "test_present_screen_261021.py", "test_recent_files.py", "test_recording_rotate.py", "test_rename_locked_261014.py",
    "test_render_cache.py", "test_reopen_after_save.py", "test_review_fixes_261024.py", "test_revise8.py",
    "test_revise_bm4.py", "test_revise_bm4b.py", "test_revise_bm4c.py", "test_revise_bm4d.py", "test_save_as_261017.py",
    "test_save_overwrite_locked.py", "test_screenshot_pdf_bake_261014.py",
    "test_security_redact_261014.py", "test_security_resign.py", "test_security_sign.py", "test_security_sign_drafts.py",
    "test_shortcuts_capture.py", "test_shortcuts_chrome_261021.py", "test_shot_clipboard_copy_261024.py",
    "test_shot_clipboard_pdf_open.py", "test_side_panels.py", "test_split_drawer.py", "test_start_view.py",
    "test_startup_open.py", "test_startup_open_arg.py", "test_temp_sweep_261014.py",
    "test_text_apply_multi.py", "test_text_panel.py", "test_text_word_bg_261014.py", "test_thumb_blank_page_261021.py",
    "test_thumb_drag_copy.py", "test_thumb_drag_real_261016.py", "test_thumb_menu_261016.py", "test_thumb_move_staged.py",
    "test_thumbs_rerender.py", "test_toc_review.py", "test_tool_cancel.py", "test_toolbar_align_play.py",
    "test_toolbar_center.py", "test_toolbar_split.py", "test_tools_menu_order.py", "test_two_page_staged_toc_261024.py",
    "test_ui_stall.py", "test_ui_stall_peer_table_261014.py", "test_update_channel.py", "test_update_order.py",
    "test_viewer_menu_261016.py", "test_vprinter_receive.py",
}
_mw_files = [(p, p.name) for p in tests] + [(p, "scripts/" + p.name) for p in sorted((ROOT / "scripts").glob("*.py"))]
_no_guard = {n for p, n in _mw_files
             if re.search(r"\bMainWindow\(", strip_comments(read(p))) and "modal_guard.install(" not in strip_comments(read(p))}
chk(not (_no_guard - MODAL_KNOWN), "§14.7.2-6 메인 창을 띄우는 새 검사·도구는 modal_guard 로 모달을 닫는다",
    str(sorted(_no_guard - MODAL_KNOWN)))
chk(not (MODAL_KNOWN - _no_guard), "§14.7.2-6 modal_guard 로 옮긴(또는 없앤) 파일은 MODAL_KNOWN 에서 뺀다",
    str(sorted(MODAL_KNOWN - _no_guard)))
# 261201-27(§14.7.2 의 28): 메인 창으로 본문에 PDF 를 여는 검사는 `test_fixtures.wait_main_open()` 으로 기다린다 — 처음 보는 PDF 는
#   배경에서 데운 뒤 열려(응답성 SOT §4.9) 고정 `spin`·`processEvents` 로는 바쁜 기계에서 본문이 비어 있었다(병렬 흔들림).
#   아래는 그 전부터 있던 것 — 늦춘 데우기(`POLYPDF_CHK_SLOW_WARM=1.5`)에서도 통과한 것만 남겼다. **줄기만 한다**:
#   새 파일은 여기에 더하지 않고 `wait_main_open` 을 쓴다. 옮긴 파일은 여기서 뺀다.
COLDOPEN_KNOWN = {
    "test_bm_depth_261116.py", "test_bm_keymove_limit_261116.py", "test_bookmark_save_xref.py",
    "test_boundary_e2e.py", "test_clipboard_formats_261112.py", "test_close_edit_confirm.py",
    "test_ctx_menu_order.py", "test_deco_copy_paste.py", "test_deco_drag_axis_261112.py",
    "test_deco_menu_dblclick_261116.py", "test_deco_textbox_one_box_261112.py", "test_design_fit_combo_261031.py",
    "test_design_key_tips_261201.py", "test_design_menu_keys_261107.py", "test_design_menu_std_keys_261201.py",
    "test_design_thumbs_top_261108.py", "test_doc_info_line_261107.py", "test_draw_paint.py", "test_draw_unify.py",
    "test_edit_undo.py", "test_edit_undo2.py", "test_image_geom.py", "test_image_tools.py",
    "test_img2pdf_photo_261111.py", "test_input_pdf_link_click_261116.py", "test_input_shortcut_swap_261128.py",
    "test_main_draw_v2.py", "test_merge_title_261117.py", "test_new_window_261128.py",
    "test_ocr_layer_check_261107.py", "test_ocr_layer_save_261107.py", "test_page_crop.py",
    "test_page_edit_info_261107.py", "test_page_edit_save_bg.py", "test_page_rotate_save.py", "test_page_split.py",
    "test_panel_input_261014.py", "test_pdf_backup_261107.py", "test_pdf_delete_fail_261117.py", "test_pen45.py",
    "test_perf_deco_drag_261201.py", "test_perf_lite_flip.py", "test_perf_main_disk_write_261201.py",
    "test_perf_mem_menu_261130.py", "test_perf_print_pdf_bg_261201.py", "test_perf_ribbon_fit_261201.py",
    "test_perf_study_reads.py", "test_perf_tiled_page_261114.py", "test_photo_address_261111.py",
    "test_photo_anim_261104.py", "test_photo_batch_261104.py", "test_photo_convert_261104.py",
    "test_photo_convert_fmt_261107.py", "test_photo_crop_261105.py", "test_photo_crop_nav_261106.py",
    "test_photo_crop_open_fast_261106.py", "test_photo_dates_261104.py", "test_photo_delete_261104.py",
    "test_photo_delete_fail_261117.py", "test_photo_device_261104.py", "test_photo_dnd_vp_261104.py",
    "test_photo_exif_display_261111.py", "test_photo_export_261104.py", "test_photo_fav_text_261116.py",
    "test_photo_flat_exif_261111.py", "test_photo_handcheck_261104.py", "test_photo_image_tune_261112.py",
    "test_photo_info_261104.py", "test_photo_label_style_261104.py", "test_photo_main_fs_261106.py",
    "test_photo_map_261104.py", "test_photo_menu_single_261115.py", "test_photo_menus_261104.py",
    "test_photo_mix_deco_261116.py", "test_photo_mix_lock_261116.py", "test_photo_mode_extras_261104.py",
    "test_photo_mode_folder_261105.py", "test_photo_names_261104.py", "test_photo_ocr_261104.py",
    "test_photo_ocr_many_261107.py", "test_photo_orient_save_261104.py", "test_photo_pair_261104.py",
    "test_photo_share_261104.py", "test_photo_slideshow_261104.py", "test_photo_split_kind_261116.py",
    "test_photo_split_return_261116.py", "test_photo_startup_261104.py", "test_photo_sync_261104.py",
    "test_photo_text_select_261104.py", "test_photo_transfer_261105.py", "test_photo_view_261104.py",
    "test_photo_warp_261106.py", "test_photo_warp_batch_261106.py", "test_photo_watch_261104.py",
    "test_photo_xfer_carry_261201.py", "test_photo_zip_261104.py", "test_photo_zip_title_261104.py",
    "test_present_backzone_261025.py", "test_recent_files.py", "test_review_fixes_261024.py", "test_revise_bm4.py",
    "test_revise_bm4c.py", "test_save_as_pick_261031.py", "test_save_bg_open_261102.py", "test_security_resign.py",
    "test_shortcut_keys_261107.py", "test_shortcuts_chrome_261021.py", "test_shot_clipboard_copy_261024.py",
    "test_shot_list_bm_261115.py", "test_shot_pane_keep_261115.py", "test_shot_split_261112.py",
    "test_shot_step_261115.py", "test_study_hover_tip_261107.py", "test_study_speak_click_261107.py",
    "test_tag_filter_count_261107.py", "test_thumb_blank_page_261021.py", "test_thumb_drag_copy.py",
    "test_thumb_drag_real_261016.py", "test_thumb_menu_261016.py", "test_thumbs_rerender.py",
    "test_toc_link_move_261116.py", "test_toc_page_261116.py", "test_toc_page_move_261116.py",
    "test_tool_cancel_jobs_bar_261106.py", "test_tree_print_261105.py", "test_tree_rotate_file_261107.py",
    "test_two_page_staged_toc_261024.py", "test_zip_unpack_261106.py",
}
_OPEN_MAIN = re.compile(r"\.(open_pdfs?|_on_bookmark_activated(_right)?|_load_main)\(")
_no_wait = {p.name for p in tests
            if re.search(r"\bMainWindow\(", strip_comments(read(p))) and _OPEN_MAIN.search(strip_comments(read(p)))
            and not re.search(r"wait_main_open|_main_opening|is_warm", strip_comments(read(p)))}
chk(not (_no_wait - COLDOPEN_KNOWN), "§14.7.2-28 본문에 PDF 를 여는 새 검사는 wait_main_open 으로 열기를 기다린다",
    str(sorted(_no_wait - COLDOPEN_KNOWN)))
chk(not (COLDOPEN_KNOWN - _no_wait), "§14.7.2-28 wait_main_open 으로 옮긴(또는 없앤) 파일은 COLDOPEN_KNOWN 에서 뺀다",
    str(sorted(COLDOPEN_KNOWN - _no_wait)))
# 261025-9 보완(마스터 §14.7.2 의 21): `scripts/*.py` 가 한글·'—' 를 찍으면 시작에 `sys.stdout.reconfigure(encoding="utf-8")` —
#   Windows 콘솔은 cp949 라 '—'(U+2014) 같은 글자에서 UnicodeEncodeError 로 멈춘다(`sot_row.py --dry-run`). stderr 로 한글을 내면
#   (`SystemExit("…")`·`file=sys.stderr`) `sys.stderr.reconfigure` 도. 아래는 그 전부터 있던 것 — **줄기만 한다**.
ENC_KNOWN = {"scripts/soak_test.py"}
_enc_bad = set()
for p in sorted((ROOT / "scripts").glob("*.py")):
    s = strip_comments(read(p))
    lits = [x for x in re.findall(r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'", s) if re.search(r"[^\x00-\x7f]", x)]
    if not lits:
        continue
    if "print(" in s and "stdout.reconfigure(" not in s:
        _enc_bad.add("scripts/" + p.name)
    if re.search(r"SystemExit\(\s*[\"'][^\"'\n]*[^\x00-\x7f]|file=sys\.stderr", s) and "stderr.reconfigure(" not in s \
            and "stdout.reconfigure(" not in s:
        _enc_bad.add("scripts/" + p.name)
chk(not (_enc_bad - ENC_KNOWN), "§14.7.2-21 한글·'—' 를 찍는 scripts 는 stdout(·stderr) 를 utf-8 로 바꾼다", str(sorted(_enc_bad - ENC_KNOWN)))
chk(not (ENC_KNOWN - _enc_bad), "§14.7.2-21 고친 scripts 는 ENC_KNOWN 에서 뺀다", str(sorted(ENC_KNOWN - _enc_bad)))

print(NL + "=== 검사 작성 SOT §14.7.1 — 검사 색인(이름 규칙으로 소유를 정한다) ===")
# ★ 이 표는 검사 작성 SOT §14.7.1 의 표와 **같은 내용**이다. 한쪽만 고치지 말 것. (261108-1: 마스터 §14.7 을 그 문서로 옮김 — 번호 그대로)
TEST_SOT = "검사 작성 작업 계획서.md"
# 마스터 소유('그 밖의 전부') 검사의 이름이 있어야 하는 곳 — 마스터와 거기서 떨어진 절(261108-1)
MASTER_FAMILY = ("PolyPDF 뷰어 통합 작업 계획서.md", "책갈피창·저장 작업 계획서.md", TEST_SOT, "릴리스 작업 계획서.md",
                 "편집 꾸밈 작업 계획서.md", "인쇄·다단 작업 계획서.md")   # 261117-63: 마스터에서 뗀 두 SOT
OWNER_RULES = [
    (("test_text_",), "텍스트 창"),
    (("test_study_", "test_vocab_", "test_ocr_", "test_dict_"), "단어장/단어학습"),
    (("test_pres", "test_recording_rotate"), "발표"),
    (("test_tag_", "test_auto_tag"), "파일 태그·키워드"),
    (("test_search_", "test_index_", "test_db_lock", "test_nav_save_index",
      "test_probe_cache"), "검색창"),
    (("test_capture", "test_screenshot", "test_shot_", "test_global_capture_mode",
      "test_shortcuts_capture"), "스크린샷"),
    (("test_law_", "test_side_panels"), "법령·고시"),
    (("test_trans_", "test_translate"), "PDF 번역·요약"),
    (("test_img2pdf", "test_image_pdf"), "이미지 PDF 변환"),
    (("test_media_", "test_tts_", "test_record_"), "영상 및 음성"),
    (("test_folder_scan", "test_ui_stall", "test_perf_", "test_prefs_allowlist",
      "test_tool_cancel", "test_startup_open", "test_kiwi_"), "응답성"),
    (("test_sot_",), "검사 작성"),                   # 261108-1: 응답성 SOT → 검사 작성 SOT §14.7.5
    (("test_input_", "test_wheel_"), "입력 장치"),
    (("test_theme_", "test_design_", "test_draw_tools"), "화면 디자인"),
    (("test_i18n_",), "다국어(언어팩)"),
    (("test_release_",), "릴리스"),
    (("test_security_",), "문서 보안"),
    (("test_convert_",), "형식 변환"),
    (("test_vprinter_",), "가상 프린터"),          # 261017 신설
    (("test_photo_",), "사진 보기"),                # 261103-19 신설
    (("test_bizcard_",), "명함"),                   # 261117-2 신설
    (("test_regions_",), "문서 인식"),              # 261205-52 신설
    (("test_read_history_",), "열람 이력"),         # 261205-54 신설
    (("test_note_",), "노트"),                      # 261211-47 신설(검사는 노트 SOT §16 P0 부터)
    (("test_video_",), "동영상 보기"),              # 261211-103 신설(동영상 보기 SOT §7.1)
]


def owner_of(name):
    for prefixes, owner in OWNER_RULES:
        if any(name.startswith(x) for x in prefixes):
            return owner
    return "마스터"


buckets = {}
for t in tests:
    buckets.setdefault(owner_of(t.name), []).append(t.name)
chk(all(owner_of(t.name) for t in tests), "모든 검사에 소유 SOT 가 정해진다")
print("     " + " / ".join("%s %d" % (k, len(v)) for k, v in sorted(buckets.items())))
if HAVE_SOT:
    idx = SOTS.get(TEST_SOT, "")
    chk("### 14.7.1" in idx, "§14.7.1 검사 색인이 검사 작성 SOT 에 있다")
    # 261012-13: 표에만 줄을 넣고 위 OWNER_RULES 를 잊은 적이 있다(`test_kiwi_`·`test_security_`) — 두 벌이 같은지 본다
    s1471 = idx[idx.find("### 14.7.1"):]
    s1471 = s1471[:s1471.find("**그 밖의 전부**")]
    doc_pfx = set(re.findall(r"`(test_[a-z0-9_]*)`", s1471))
    code_pfx = {x for pf, _ in OWNER_RULES for x in pf}
    chk(doc_pfx == code_pfx, "§14.7.1 표의 접두 = OWNER_RULES",
        "표만 %s / 코드만 %s" % (sorted(doc_pfx - code_pfx), sorted(code_pfx - doc_pfx)))
    # 모듈 SOT 가 소유한 검사는 그 SOT 의 §검증 표에도 이름이 있어야 한다
    NAMED = {
        "텍스트 창": "텍스트 창 작업 계획서.md",
        "문서 인식": "문서 인식(머리말·글·표·그림) 작업 계획서.md",
        "열람 이력": "열람 이력 작업 계획서.md",
        "노트": "노트 작업 계획서.md",
        "응답성": "응답성 작업 계획서.md",
        "입력 장치": "입력 장치 작업 계획서.md",
        "다국어(언어팩)": "다국어(언어팩) 작업 계획서.md",
        "릴리스": "릴리스 작업 계획서.md",
        "문서 보안": "문서 보안(암호·전자서명) 작업 계획서.md",
        "화면 디자인": "화면 디자인 작업 계획서.md",
        "검색창": "검색창 작업 계획서.md",
        "스크린샷": "스크린샷 작업 계획서.md",
        "발표": "발표(전체화면) 작업 계획서.md",
        "법령·고시": "법령·고시 작업 계획서.md",
        "PDF 번역·요약": "PDF 번역·요약 작업 계획서.md",
        "이미지 PDF 변환": "이미지 PDF 변환 작업 계획서.md",
        "영상 및 음성": "영상 및 음성 작업 계획서.md",
        "파일 태그·키워드": "파일 태그·키워드 작업 계획서.md",
        "형식 변환": "형식 변환 작업 계획서.md",
        "가상 프린터": "가상 프린터 작업 계획서.md",
        "사진 보기": "사진 보기(PolyPix) 작업 계획서.md",
        "동영상 보기": "동영상 보기(PolyVid) 작업 계획서.md",
        "명함": "명함 작업 계획서.md",
        "검사 작성": TEST_SOT,
        # 261205-80(점검 261205-75 M8): 단어장·단어학습 소유 검사도 — 둘 중 하나에 이름이 있으면 된다(빠져서 test_study_words_gil 이 어느 쪽에도 없었다)
        "단어장/단어학습": ("단어장 작업 계획서.md", "단어학습(OCR·어휘) 기능 작업계획서.md"),
    }
    for owner, sot_name in NAMED.items():
        names = sot_name if isinstance(sot_name, tuple) else (sot_name,)
        chk(all(n in SOTS for n in names), "%s 소유 SOT 파일이 있다" % owner, str([n for n in names if n not in SOTS]))
        txt = NL.join(SOTS.get(n, "") for n in names)
        miss = [n for n in buckets.get(owner, []) if n not in txt and n[:-3] not in txt]
        chk(not miss, "%s 소유 검사가 그 SOT §검증 표에 있다" % owner, str(miss))
    # 마스터 소유(접두에 안 걸린 것)는 마스터 본문(§0 밖) 어딘가에 이름이 있어야 한다 — 261012-13 점검에서 37개가 아무 데도 없었다
    mbody = NL.join(re.sub(r"^## 0\..*?(?=^## [1-9])", "", SOTS.get(n, ""), flags=re.S | re.M) for n in MASTER_FAMILY)
    miss = [n for n in buckets.get("마스터", []) if n not in mbody and n[:-3] not in mbody]
    chk(not miss, "마스터 소유 검사가 마스터(·책갈피창·저장·편집 꾸밈·인쇄·다단·검사 작성·릴리스 SOT) 본문에 있다(없으면 검사 작성 SOT §14.7.1 '그 밖의 마스터 검사' 표에)",
        "%d개 %s" % (len(miss), miss[:40]))

    # 260913-9(§14.7.1): SOT 본문에는 검사 항목 수를 적지 않는다 — 숫자는 곧 낡는다. §0 이력만 예외.
    def _body(txt):
        return re.sub(r"^## 0\..*?(?=^## [1-9])", "", txt, flags=re.S | re.M)
    counted = []
    for name, txt in SOTS.items():
        if name == "CLAUDE.md" or "아카이브" in name:
            continue
        b = _body(txt)
        counted += ["%s: %s" % (name[:12], x) for x in
                    # 261024-5(SOT 점검): 굵게 쓴 이름 뒤 `**(9항목)` 꼴도 — 종전 식은 괄호 앞 `**` 를 못 넘어 세 곳을 놓쳤다
                    re.findall(r"test_[a-z0-9_]+\.py`?\**\)?\s*\(?\**[0-9]+\s*항목", b)]
        if "| 파일 | 항목 |" in b:
            counted.append("%s: '항목' 열" % name[:12])
    chk(not counted, "§14.7.1 SOT 본문(§0 밖)에 검사 항목 수가 없다", str(counted[:4]))

print(NL + "=== 마스터 §6 — 모듈 지도 ===")
if HAVE_SOT:
    # 260913-9: 모든 모듈이 §6 에 한 줄씩 있어야 한다 — 어느 SOT 를 읽을지 찾을 길을 남긴다.
    mst = SOTS.get("PolyPDF 뷰어 통합 작업 계획서.md", "")
    s6 = mst.find("## 6. 디렉터리 구조"); s7 = mst.find("## 7. 모듈별 공개 API")
    sec6 = mst[s6:s7] if 0 <= s6 < s7 else ""
    chk(bool(sec6), "마스터 §6 모듈 지도가 있다")
    want = ["viewer/" + p.name for p in (ROOT / "viewer").glob("*.py")]
    for sub in ("widgets", "study"):
        want += ["%s/%s" % (sub, p.name) for p in (ROOT / "viewer" / sub).glob("*.py")
                 if p.name != "__init__.py"]
    miss = sorted(w for w in want if "`%s`" % w not in sec6)
    chk(not miss, "모든 모듈이 §6 에 있다(새 모듈은 한 줄 추가)", str(miss[:6]))
    listed = set(re.findall(r"`((?:viewer|widgets|study)/[A-Za-z0-9_]+\.py)`", sec6))
    gone = sorted(listed - set(want))
    chk(not gone, "§6 에 없어진 모듈이 남아 있지 않다", str(gone[:6]))
    # 261207-4(점검 261205-99 D8): 묶음 폴더(bizcard·convert)는 §6 에 폴더 한 행 `viewer/<폴더>/` 로 적는다 — 그 행 안에
    #   파일마다 `이름` 또는 `이름.py`(뒤에 `.함수` 도 됨)가 있어야 한다. 종전에는 이 두 폴더를 보지 않아 새 파일이 빠져도 못 잡았다.
    for sub in ("bizcard", "convert"):
        row = next((ln for ln in sec6.splitlines() if ln.startswith("| `viewer/%s/`" % sub)), "")
        chk(bool(row), "§6 에 `viewer/%s/` 행이 있다" % sub)
        miss = sorted(p.name for p in (ROOT / "viewer" / sub).glob("*.py") if p.name != "__init__.py"
                      and not re.search(r"`%s(?:\.py)?[`.]" % re.escape(p.stem), row))
        chk(not miss, "§6 `viewer/%s/` 행에 모든 파일이 있다(새 파일은 이름 하나 추가)" % sub, str(miss[:6]))

print(NL + "=== CLAUDE.md — 문서·저장소 규약 ===")
ver = read(ROOT / "viewer" / "__init__.py")
m = re.search(r'__version__\s*=\s*"([^"]+)"', ver)
chk(bool(m), "버전 문자열이 있다", m.group(1) if m else "")
chk(bool(m) and re.match(r"^\d+\.\d+\.\d+(-[A-Za-z0-9.]+)?$", m.group(1)),
    "버전이 SemVer 형식", m.group(1) if m else "")
if HAVE_SOT:
    ver_in_master = m and m.group(1) in SOTS.get("PolyPDF 뷰어 통합 작업 계획서.md", "")
    chk(bool(ver_in_master), "이 버전이 마스터 §0 연대기에 있다", m.group(1) if m else "")
    hdr = "| 날짜 | 버전 | 내용 |"
    # 자체 changelog 를 가진 문서는 3열 표 형식을 지킨다(마스터에 위임한 문서는 제외)
    delegated = ("버전 연대기(§0 changelog)는 마스터", "변경 이력(버전 한 줄)은 마스터")
    for name, txt in SOTS.items():
        # 아카이브는 이력을 담는 곳이라 자체 changelog 를 두지 않는다(260910)
        if name == "CLAUDE.md" or "아카이브" in name:
            continue
        if any(d in txt for d in delegated):
            continue
        chk(hdr in txt, "§0 changelog 가 3열 표 형식 — " + name)

print(NL + "=== CLAUDE.md §4 — 연대기는 §0 안에, 날짜 내림차순 (260910-7) ===")
# 마스터의 연대기 행 35개가 문서 앞머리 '문서 지도' 표(인용문 `>`) 안으로 새어 있었다.
#   `>` 없는 행이 인용문을 끊어 **문서 지도 표가 머리글만 남아 깨졌고**, 날짜가 가장
#   최근인 행이 문서 11번째 줄에 있어 다음 사람이 '§0 최상단' 을 찾으면 그 자리에 또
#   넣게 됐다 — beta.108 부터 beta.146 까지 실제로 그렇게 자랐다.
#   되돌리는 것만으로는 재발한다. 그래서 여기서 검사한다(이 파일 첫머리의 태도 그대로).
if HAVE_SOT:
    CROW = re.compile(r"^[|]\s*(20[0-9][0-9]-[0-9][0-9]-[0-9][0-9])\s*[|]")
    for name, txt in SOTS.items():
        if name == "CLAUDE.md" or "아카이브" in name:
            continue
        if any(d in txt for d in delegated):
            continue
        lines = txt.splitlines()
        h0 = next((i for i, l in enumerate(lines) if l.startswith("## 0.")), -1)
        if h0 < 0:
            continue
        # ⓐ §0 머리글 **앞**의 연대기 행 = 다른 표 안에 끼어든 것이다
        early = [i + 1 for i in range(h0) if CROW.match(lines[i])]
        chk(not early, "ⓐ 연대기 행이 §0 앞에 없다 — " + name,
            ("줄 " + str(early[:3]) + " 등 " + str(len(early)) + "행") if early else "")
        # ⓑ §0 표의 날짜가 내림차순 — 표 **한가운데** 잘못 끼우는 것까지 잡는다
        i = h0
        while i < len(lines) and not lines[i].startswith("| ---"):
            i += 1
        i += 1
        body = []
        while i < len(lines) and lines[i].startswith("|"):
            body.append(lines[i])
            i += 1
        ds = [CROW.match(l).group(1) for l in body if CROW.match(l)]
        rev = [k for k in range(1, len(ds)) if ds[k] > ds[k - 1]]
        chk(not rev, "ⓑ §0 연대기가 날짜 내림차순 — " + name,
            (str(len(rev)) + "곳 역행 "
             + str([ds[k - 1] + "->" + ds[k] for k in rev[:2]])) if rev
            else str(len(ds)) + "행")
print(NL + "=== CLAUDE.md §4 — §0 은 버전별 한 줄, 원문은 이력 아카이브 (260913-11·12) ===")
# 행마다 상세를 풀어 써 마스터 §0 이 문서의 71% 가 됐다(평균 1KB/행). 규칙은 '버전 한 줄 요약'
#   이었는데 검사가 없어 조용히 자랐다 — 길이와 짝을 여기서 막는다. 모듈 SOT §0 도 같다(260913-12).
if HAVE_SOT:
    MROW = re.compile(r"^\| (\d{4}-\d{2}-\d{2}) \| ([^|]+?) \| (.*) \|\s*$")
    arc0 = SOTS.get("뷰어 변경 이력 아카이브.md", "")
    chk(bool(arc0), "이력 아카이브 문서가 있다")
    MAXLEN = 220
    longr, unpaired, stray = [], [], []
    for name, txt in SOTS.items():
        if name == "CLAUDE.md" or "아카이브" in name:
            continue
        lines = txt.splitlines()
        # §0 changelog 표 = '## 0.' 절 안의 '| 날짜 | 버전 | 내용 |' 표. 마스터 위임 문서에는 없다.
        h0 = next((i for i, l in enumerate(lines) if l.startswith("## 0.")), -1)
        nxt = next((i for i in range(h0 + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        hi = next((i for i in range(max(h0, 0), nxt) if lines[i] == hdr), -1) if h0 >= 0 else -1
        in_table = set()
        if hi >= 0:
            i = hi + 2
            while i < len(lines) and lines[i].startswith("|"):
                in_table.add(i)
                i += 1
        for i, l in enumerate(lines):
            t = l.lstrip("> ").strip()      # 인용문·들여쓴 표 안의 행도 본다
            m = MROW.match(t) if t.startswith("| 20") else None
            if not m:
                continue
            tag = "%s %s %s" % (name[:10], m.group(1), m.group(2))
            if i not in in_table:
                # 본문 표 안에 끼어든 이력 행 — 260910-7(마스터), 260913-12(발표 §4 표)
                stray.append(tag + " 줄 " + str(i + 1))
                continue
            if len(m.group(0)) > MAXLEN:
                longr.append(tag)
            # 굵은 제목이 없는 옛 행은 첫 문장을 줄여 끝에 '…' 를 붙였다 — 원문의 앞부분과 대조
            title = m.group(3)[:-1] if m.group(3).endswith("…") else m.group(3)
            if ("| %s | %s | %s" % (m.group(1), m.group(2), title)) not in arc0:
                unpaired.append(tag)
    chk(not stray, "§0 표 밖(본문 표·인용문)에 날짜 이력 행이 없다", str(stray[:3]))
    chk(not longr, "모든 SOT §0 행이 한 줄 요약이다(%d자 이하, 상세는 이력 아카이브)" % MAXLEN,
        str(longr[:3]))
    chk(not unpaired, "§0 행마다 같은 날짜·버전·제목의 원문 행이 이력 아카이브에 있다",
        str(unpaired[:3]))

# SOT 문서는 공개 저장소에 들어가지 않는다(패턴이 아니라 git 판정으로 확인)
if HAVE_SOT:
    names = [n for n in SOTS if n != "CLAUDE.md"] + ["CLAUDE.md"]
    leak = []
    for n in names:
        try:
            r = subprocess.run(["git", "check-ignore", "-q", n], cwd=str(ROOT),
                               capture_output=True, timeout=20)
            if r.returncode != 0:
                leak.append(n)
        except Exception:
            leak.append("(git 실행 불가) " + n)
    chk(not leak, "★ 모든 SOT 문서가 공개 저장소에서 무시된다", str(leak))

print(NL + "=== CLAUDE.md §4 — SOT 는 '지금 사양' 만 담는다 (260910) ===")
# 문서 절반이 연대기가 되면 '지금 무엇이 규칙인가' 를 이력에서 캐내야 한다.
#   실제로 마스터(§17·§18)와 단어학습(§23~§71, 52%)이 그렇게 됐다.
if HAVE_SOT:
    import re as _re
    # '연대기 장' = 번호 뒤에 **날짜나 '수정/Phase'** 가 오고 버전이 붙은 것.
    #   `## 6. 디렉터리 구조 (v1.6.2)` 처럼 사양 장에 버전만 붙은 것은 아니다.
    # '연대기 장' = 번호 뒤에 **날짜나 '수정N/Phase N'** 이 오고 버전이 붙은 것.
    #   `## 6. 디렉터리 구조 (v1.6.2)` 처럼 사양 장에 버전만 붙은 것은 아니다.
    _D = chr(92) + 'd'
    _ESC = chr(92)
    CHRON = _re.compile('^## ' + _D + '+[a-z]?' + _ESC + '. '
                        + '(?:' + _D + '{6}|.*수정' + _D + '|.*Phase ' + _D + ')'
                        + '.*' + _ESC + '(v' + _D + '+' + _ESC + '.' + _D + '+'
                        + _ESC + '.' + _D + '+' + _ESC + ')')
    # 261117-63(사용자 결정 '연대기 검사 넓히기'): `##` 만 보던 것을 `###`~`#####` 절 제목까지,
    #   제목 꼬리의 옛 버전 표기 `(v1.6.2)`·`(1.4.2 현재)`, 본문의 작업 번호 사슬 '(261008-1 → 261014-1 → …)' 도 잡는다.
    CHRON_H = _re.compile(r'^#{2,5} §?\d+(?:\.\d+)*[a-z]?\.? .*(?:\(v\d+\.\d+\.\d+\)|\(\d+\.\d+\.\d+ 현재\)|— v\d+\.\d+\.\d+ 갱신)')
    CHAIN = _re.compile(r'\b\d{6}-\d+[^|\n]{0,40}? → \d{6}-\d+[^|\n]{0,40}? → \d{6}-\d+')
    for name, txt in SOTS.items():
        if '아카이브' in name or name == 'CLAUDE.md':
            continue        # 아카이브는 이력을 담는 곳이다
        bad_ch = [l for l in txt.splitlines() if CHRON.match(l)]
        chk(not bad_ch, '연대기 장이 SOT 본문에 남아 있지 않다 — ' + name,
            str(len(bad_ch)) + '장' if bad_ch else '')
        nobody = _re.sub(r'^## 0\..*?(?=^## [1-9])', '', txt, flags=_re.S | _re.M)   # §0 표는 이력이라 뺀다
        bad_h = [l[:60] for l in nobody.splitlines() if CHRON_H.match(l)]
        chk(not bad_h, '절 제목에 옛 버전 표기가 없다(제목은 지금 사양 — 버전은 §0) — ' + name, str(bad_h[:4]))
        bad_c = [m.group(0)[:60] for m in CHAIN.finditer(nobody)]
        chk(not bad_c, '본문에 작업 번호 사슬(A → B → C)이 없다 — 경위는 아카이브, 근거는 마지막 번호 하나 — ' + name, str(bad_c[:3]))
    # 아카이브도 CLAUDE.md 에 등재돼 있어야 한다(어디에 무엇이 있는지 한곳에서 보이게)
    claude = SOTS.get('CLAUDE.md', '')
    arch = [n for n in SOTS if '아카이브' in n]
    miss = [n for n in arch if n not in claude]
    chk(not miss, '아카이브 문서가 CLAUDE.md §3 에 등재돼 있다', str(miss))
    # 모든 SOT 가 CLAUDE.md 에 이름이 있어야 한다
    miss2 = [n for n in SOTS if n != 'CLAUDE.md' and n not in claude]
    chk(not miss2, '모든 SOT 가 CLAUDE.md 에 등재돼 있다', str(miss2))

print(NL + "=== 문서가 가리키는 절이 실제로 있는가 (260910) ===")
# 코드 주석이 `단어학습 SOT §14.8` 처럼 가리키는데 그 절이 없으면, 다음 사람은
#   규칙의 근거를 찾지 못한다. 문서를 재구성할 때 가장 먼저 낡는 것이 이 참조다.
if HAVE_SOT:
    import re as _re2
    NAMED_SOT = {
        '텍스트 창': '텍스트 창 작업 계획서.md',
        '단어학습': '단어학습(OCR·어휘) 기능 작업계획서.md',
        '응답성': '응답성 작업 계획서.md',
        '검색창': '검색창 작업 계획서.md',
    }
    bad_ref = []
    pat = _re2.compile(r'(텍스트 창|단어학습|응답성|검색창)\s*SOT\s*(§[0-9]+(?:\.[0-9]+)*)')
    for f, src in CODE.items():
        for who, sec in pat.findall(read(f)):        # 주석까지 본다
            doc = SOTS.get(NAMED_SOT[who], '')
            num = sec[1:]
            if not _re2.search(r'^#{2,4} ' + _re2.escape(num) + r'[ .]', doc, _re2.M):
                bad_ref.append('%s: %s SOT %s' % (f.name, who, sec))
    chk(not bad_ref, '코드가 가리키는 SOT 절이 실제로 있다',
        str(sorted(set(bad_ref))[:6]))
    # 260913-13: `[글](§5.1.1)` 은 링크처럼 보이지만 눌러도 가지 않는다(주소가 파일도 앵커도 아님).
    #   SOT 는 절을 평문 `§번호` 로 가리킨다.
    sec_links = ['%s: %s' % (n[:10], m) for n, t in SOTS.items()
                 for m in _re2.findall(r'\[[^\]\n]*\]\(§[^)\n]*\)',
                                       _re2.sub(r'`[^`\n]*`', '', t))]   # 코드 표기 안의 예시는 제외
    chk(not sec_links, 'SOT 가 절을 링크 `[글](§N)` 이 아니라 평문 §N 으로 가리킨다',
        str(sec_links[:4]))

print(NL + "=== 텍스트 창 SOT §3.5.1 — 잡음 판정의 단일 소유 ===")
owner = ROOT / "viewer" / "text_noise.py"
chk(owner.exists(), "판정 모듈이 있다")
bad = [p.name for p, s in CODE.items()
       if p.name not in ("text_noise.py",) and re.search(r"NOISE_MIN_H_PT\s*=\s*[0-9]", s)]
chk(not bad, "잡음 기준값을 딴 데서 새로 정하지 않는다", str(bad))
oc = CODE.get(ROOT / "viewer" / "study" / "ocr.py", "")
chk("keep_ocr_word" in oc, "OCR 경로가 같은 판정을 쓴다(단어장·검색까지 함께)")

print(NL + "=== 마스터 §7.0 — 경로 키 표준 ===")
pu = read(ROOT / "viewer" / "pathutil.py")
chk("def norm_key" in pu, "§7.0 `pathutil.norm_key` 가 표준 키")
chk("def iter_pdfs" in pu and "should_cancel" in pu,
    "§7.0 `iter_pdfs(should_cancel=)` 가 표준 수집기")

print(NL + "=== 빌드 — 새 모듈이 실행 파일에 들어가는가 ===")
bat = read(ROOT / "build_ci.bat")
chk("--collect-submodules viewer" in bat,
    "`viewer.*` 는 자동 포함 — 새 모듈에 별도 등재가 필요 없다")

print(NL + "=== 릴리스 SOT §14.5 U9 — 릴리스 보존 개수가 한 곳과 일치 (260913-14, 261108-1 마스터에서 옮김) ===")
rel = read(ROOT / ".github" / "workflows" / "release.yml")
pr = read(ROOT / "scripts" / "prune_releases.ps1")
mk = re.search(r"prune_releases\.ps1\s+-Keep\s+(\d+)", rel)
chk(bool(mk), "release.yml 이 릴리스 뒤에 prune_releases.ps1 -Keep N 을 부른다")
pr_code = "\n".join(l for l in pr.splitlines() if not l.lstrip().startswith("#"))
chk("gh release delete" in pr_code and "--cleanup-tag" not in pr_code,
    "정리 스크립트가 git 태그를 지우지 않는다(--cleanup-tag 없음)")
if HAVE_SOT and mk:
    u9 = re.search(r"U9 — 버전 릴리스는 최근 (\d+)개", SOTS.get("릴리스 작업 계획서.md", ""))
    chk(bool(u9) and u9.group(1) == mk.group(1), "SOT U9 보존 개수 = release.yml -Keep",
        "%s / %s" % (u9.group(1) if u9 else None, mk.group(1)))

print(NL + "=== 릴리스 SOT §14.5 U16 — 구성요소 릴리스 태그·자산 이름 (260913-15) ===")
comp = read(ROOT / "viewer" / "components.py")
ct = re.search(r'COMPONENTS_TAG\s*=\s*"([^"]+)"', comp)
chk(bool(ct), "components.py 에 COMPONENTS_TAG 가 있다")
chk('get("ffmpeg.exe")' in comp and 'get("tesseract.zip")' in comp,
    "설치가 자산 이름 ffmpeg.exe·tesseract.zip 으로 찾는다")
if HAVE_SOT and ct:
    mst16 = SOTS.get("릴리스 작업 계획서.md", "")
    m16 = re.search(r"U16 — .*?고정 태그 `([^`]+)`", mst16)
    chk(bool(m16) and m16.group(1) == ct.group(1), "SOT U16 태그 = COMPONENTS_TAG",
        "%s / %s" % (m16.group(1) if m16 else None, ct.group(1)))
    chk("`ffmpeg.exe`" in mst16 and "`tesseract.zip`" in mst16, "SOT U16 에 자산 이름이 적혀 있다")

print(NL + "=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for msg in fails:
    print(" -", msg)
sys.stdout.flush()
os._exit(0 if not fails else 1)
