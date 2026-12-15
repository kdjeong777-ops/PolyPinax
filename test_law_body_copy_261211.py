# -*- coding: utf-8 -*-
"""261211-101(법령 SOT §4.1, 사용자 보고 '블럭 설정 후 Ctrl+C 뒤 다른 프로그램에 붙여넣기가 안 되는 경우'):
법령·건설기준·특허 창 본문에서 고른 글의 복사는 즉시 데이터 한 길(`clipboard_util.set_html`).

**실제 Windows 클립보드**로 잰다(검사 작성 SOT 오프스크린 예외 — 창은 화면에 띄우지 않는다, `WA_DontShowOnScreen`).
원인: 본문 `QTextBrowser` 의 Qt 기본 복사는 지연 렌더링(OLE) — 다른 프로그램이 클립보드를 쥐면 조용히 실패하고,
앱이 바쁜 동안 붙이는 쪽이 선다(스크린샷 SOT §8.3·§8.4, test_clipboard_formats_261112 H 와 같은 원인).

세 창마다:
A. 본문에서 글을 고르고 Ctrl+C(실제 키 이벤트) → 클립보드 주인이 앱의 즉시 데이터 창(`clipboard_util.owns`)·
   다른 프로세스가 그 글(CF_UNICODETEXT)과 `HTML Format` 을 곧바로 받는다·Qt 전용 형식 없음
B. 우클릭 메뉴의 '복사' 도 같다
C. 다른 프로그램이 클립보드를 1초 쥔 순간 Ctrl+C → 놓은 뒤 붙일 글이 그 글(사용자 증상 그대로)
수정 전 코드는 A·B(주인이 Qt 의 OLE 창)·C(붙일 글이 빈 글 — 다시 넣지 않음)가 실패한다(2026-12-15 실측).
다른 프로그램이 클립보드를 쥐어 넣지 못하면 그 항목은 '확인 못 함'. 끝에 사용자 클립보드의 글을 되돌린다.
"""
import os, sys, time, ctypes, subprocess
import ctypes.wintypes as wt
sys.stdout.reconfigure(encoding="utf-8")
if sys.platform != "win32":
    print("SKIP - Windows 클립보드 전용")
    sys.stdout.flush(); os._exit(0)
os.environ["QT_QPA_PLATFORM"] = "windows"          # 검사 작성 SOT §14.7 예외 — 실제 클립보드
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication, Qt
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_body_copy_%d" % os.getpid())
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
import modal_guard
modal_guard.install(label=lambda: "본문 복사", echo=False)
from viewer import clipboard_util

fails, unverified = [], []
u, k = ctypes.windll.user32, ctypes.windll.kernel32
u.OpenClipboard.argtypes = [wt.HWND]
u.EnumClipboardFormats.argtypes = [wt.UINT]; u.EnumClipboardFormats.restype = wt.UINT
u.GetClipboardData.argtypes = [wt.UINT]; u.GetClipboardData.restype = wt.HANDLE
k.GlobalLock.argtypes = [wt.HGLOBAL]; k.GlobalLock.restype = ctypes.c_void_p
k.GlobalUnlock.argtypes = [wt.HGLOBAL]


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def spin(sec):
    t0 = time.monotonic()
    while time.monotonic() - t0 < sec:
        app.processEvents(); time.sleep(0.01)


def clip_free(ms=300):
    t0 = time.monotonic()
    while (time.monotonic() - t0) * 1000 < ms:
        if u.OpenClipboard(None):
            u.CloseClipboard()
            return True
        time.sleep(0.01)
    return False


def read_text():
    for _ in range(100):
        if u.OpenClipboard(None):
            break
        time.sleep(0.02)
    else:
        return None
    try:
        h = u.GetClipboardData(13)
        if not h:
            return ""
        s = ctypes.wstring_at(k.GlobalLock(h)); k.GlobalUnlock(h)
        return s
    finally:
        u.CloseClipboard()


saved = read_text()                                # 끝에 되돌린다

# 다른 프로세스가 받는다 — 앱 메인이 잠깐 바쁜 동안에도(지연 렌더링이면 선다)
READER = ("import ctypes,ctypes.wintypes as wt,time,threading\n"
          "u=ctypes.windll.user32;k=ctypes.windll.kernel32\n"
          "k.GetCurrentProcess.restype=ctypes.c_void_p;k.TerminateProcess.argtypes=[ctypes.c_void_p,ctypes.c_uint]\n"
          "threading.Timer(20,lambda:k.TerminateProcess(k.GetCurrentProcess(),3)).start()\n"
          "u.GetClipboardData.restype=wt.HANDLE;k.GlobalLock.restype=ctypes.c_void_p;k.GlobalLock.argtypes=[wt.HANDLE]\n"
          "k.GlobalUnlock.argtypes=[wt.HANDLE];u.RegisterClipboardFormatW.restype=wt.UINT\n"
          "while not u.OpenClipboard(None):\n time.sleep(0.005)\n"
          "t=time.perf_counter();h=u.GetClipboardData(13);s=ctypes.wstring_at(k.GlobalLock(h)) if h else '';h and k.GlobalUnlock(h)\n"
          "hh=u.GetClipboardData(u.RegisterClipboardFormatW('HTML Format'))\n"
          "names=[];f=0\n"
          "while True:\n f=u.EnumClipboardFormats(f)\n if not f: break\n b=ctypes.create_unicode_buffer(256)\n names.append(b.value if u.GetClipboardFormatNameW(f,b,256) else str(f))\n"
          "u.CloseClipboard()\nprint('%.3f|%d|%s|%s'%(time.perf_counter()-t,1 if hh else 0,','.join(names),s),flush=True)\n")


def other_process_reads():
    rd = subprocess.Popen([sys.executable, "-c", READER], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace", creationflags=0x08000000,
                          env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    time.sleep(1.5)                                # 앱 메인이 바쁘다(메시지를 처리하지 않음)
    t0 = time.monotonic()
    while rd.poll() is None and time.monotonic() - t0 < 25:
        spin(0.05)
    try:
        out = (rd.communicate(timeout=5)[0] or "").strip()
    except subprocess.TimeoutExpired:
        rd.kill()
        out = ""
    try:
        sec, has_html, names, txt = out.splitlines()[-1].split("|", 3)
        return float(sec), has_html == "1", names.split(","), txt
    except Exception:
        return 99.0, False, [], out


def check(tag, do_copy, view, want):
    if not clip_free():
        print("SKIP -", tag, "— 확인 못 함(다른 프로그램이 클립보드를 쥠)", flush=True)
        unverified.append(tag)
        return
    do_copy()
    spin(0.3)
    if not clip_free(2000):
        print("SKIP -", tag, "— 확인 못 함(넣은 뒤 다른 프로그램이 쥠)", flush=True)
        unverified.append(tag)
        return
    chk(clipboard_util.owns(), "%s — 클립보드 주인이 앱의 즉시 데이터 창(Qt 지연 렌더링 아님)" % tag)
    sec, has_html, names, txt = other_process_reads()
    chk(txt.strip() == want and sec < 1.0, "%s — 다른 프로세스가 고른 글을 곧바로 받는다" % tag, (sec, txt[:60]))
    chk(has_html, "%s — HTML Format 도 있다(Word·메일)" % tag, names)
    chk(not any(n.startswith("application/x-qt") for n in names), "%s — Qt 전용 형식이 없다" % tag, names)


# C. 사용자가 겪은 그대로 — 다른 프로그램(클립보드 기록·메신저)이 클립보드를 잠깐 쥔 순간 Ctrl+C.
#    수정 전(Qt OleSetClipboard)은 한 번 실패하면 다시 넣지 않아 붙일 글이 없다. 지금은 타이머로 다시 넣는다.
HOLDER = ("import ctypes,time,sys\nu=ctypes.windll.user32\n"
          "while not u.OpenClipboard(None):\n time.sleep(0.005)\n"
          "u.EmptyClipboard()\nprint('held',flush=True)\ntime.sleep(1.0)\nu.CloseClipboard()\n")


def held_copy(tag, do_copy, want):
    if not clip_free():
        print("SKIP -", tag, "— 확인 못 함(다른 프로그램이 클립보드를 쥠)", flush=True)
        unverified.append(tag)
        return
    hp = subprocess.Popen([sys.executable, "-c", HOLDER], stdout=subprocess.PIPE, text=True, creationflags=0x08000000)
    if (hp.stdout.readline() or "").strip() != "held":
        hp.kill()
        unverified.append(tag)
        return
    do_copy()                                      # 쥐고 있는 동안 복사
    hp.wait(timeout=10)
    spin(3.0)                                      # 놓은 뒤 — 다시 넣기(RETRY_MS·RETRY_TRIES) 시간
    got = read_text()
    chk(got is not None and got.strip() == want, "%s — 놓은 뒤 붙일 글이 그 글" % tag, repr((got or "")[:60]))


from viewer.widgets.law_search_dialog import LawSearchPanel
from viewer.widgets.kcsc_search_dialog import KcscSearchPanel
from viewer.widgets.kipo_search_dialog import KipoSearchPanel

WANT = "제1조(목적) 이 법은"
for label, cls in (("법령", LawSearchPanel), ("건설기준", KcscSearchPanel), ("특허", KipoSearchPanel)):
    print("\n[%s]" % label, flush=True)
    p = cls("K")
    p.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    p.resize(900, 600)
    p.show()
    v = p.viewer
    v.setHtml("<p><b>제1조(목적)</b> 이 법은 시험 본문이다.</p><p>둘째 문단</p>")
    spin(0.1)

    def select(v=v):
        c = QTextCursor(v.document())
        c.setPosition(0)
        c.setPosition(len(WANT), QTextCursor.MoveMode.KeepAnchor)
        v.setTextCursor(c)
        v.setFocus()
        spin(0.05)

    def by_key(v=v):
        select()
        QTest.keyClick(v, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)     # 실제 키 이벤트(ShortcutOverride 포함)

    def by_menu(v=v):
        select()
        try:
            from viewer.widgets.body_find import copy_menu
            menu = copy_menu(v, v.viewport().rect().center())
        except ImportError:                        # 수정 전 코드 — Qt 표준 메뉴
            menu = v.createStandardContextMenu()
        acts = [a for a in menu.actions() if a.objectName() == "edit-copy"]
        if acts:
            acts[0].trigger()
        menu.deleteLater()

    check("%s A Ctrl+C" % label, by_key, v, WANT)
    check("%s B 우클릭 '복사'" % label, by_menu, v, WANT)
    held_copy("%s C 다른 프로그램이 클립보드를 쥔 순간 Ctrl+C" % label, by_key, WANT)
    p.close()

if saved is not None:
    clipboard_util.set_text(saved)
    spin(0.3)
print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
      + (" (확인 못 함 %d: %s)" % (len(unverified), unverified) if unverified else ""))
sys.stdout.flush()
os._exit(1 if fails else 0)
