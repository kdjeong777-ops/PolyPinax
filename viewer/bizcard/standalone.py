"""명함 프로그램 — 본 뷰어와 따로 도는 프로세스 (명함 SOT §5.27, D32).

`main.py --bizcard` 가 부른다. 본 창·스플래시·색인 없이 명함찾기 창 하나를 최상위 창으로 띄운다.
★ 경계: 이 모듈과 명함 창들은 `viewer.app` 을 import 하지 않는다 — 본 뷰어에서 쓰던 것은 `Host` 한 객체로만.
★ 명함 글·경로는 로그에 싣지 않는다(§2.1).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

from PyQt6.QtCore import QObject

from viewer.i18n import tr

SERVER_SUFFIX = "-bizcard"            # 단일 실행 통로 이름 = <앱 이름> + 이것
ARG = "--bizcard"
ADD_ARG = "--add"                     # 주소록에 사진 추가(§5.33, 261207-37) — 뒤에 목록 파일(JSON 경로 목록)
CARD_ARG = "--card"                   # 새 명함 추가(§5.33, 261207-32) — 같은 꼴 목록 파일 → 새 명함 추가 단계 창
ADD_PREFIX = "polycardex-add-"        # 목록 파일 이름 머리(임시 폴더)
MAIL_ARG = "--mail"                   # 이메일 보내기(§5.34) — 뒤에 같은 꼴 목록 파일
JOB_ARGS = {ADD_ARG: "add", MAIL_ARG: "mail", CARD_ARG: "card"}


APP_TITLE = "PolyCardex"            # 프로그램 이름(사용자 결정 261119, D32) — 제품 이름이라 번역하지 않는다. 바꿀 때는 여기 한 곳


def app_title() -> str:
    """창 제목·작업 표시줄 이름."""
    return APP_TITLE


def main_cmd(extra=()) -> list:
    """본 뷰어(같은 실행 파일)를 부르는 명령 — 설치본은 exe, 개발판은 python main.py."""
    if getattr(sys, "frozen", False):
        return [sys.executable] + list(extra)
    main = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "main.py")
    return [sys.executable, main] + list(extra)


def launch(popen=subprocess.Popen):
    """본 뷰어의 명함 아이콘 — 명함 프로그램을 따로 띄운다(이미 떠 있으면 그쪽이 앞으로 나온다). 반환 = Popen 또는 None."""
    try:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return popen(main_cmd([ARG]), close_fds=True, creationflags=flags if sys.platform == "win32" else 0)
    except Exception:
        return None


# ── 새 명함 추가·주소록에 사진 추가(명함 SOT §5.33, 261205-12·261207-32·261207-37) — 본 화면은 경로 목록만 넘긴다 ──
def write_add(paths) -> str:
    """경로 목록 → 임시 폴더의 목록 파일(JSON). 반환 = 그 파일 경로."""
    import json
    import tempfile
    fd, f = tempfile.mkstemp(prefix=ADD_PREFIX, suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump([str(p) for p in paths or []], fh, ensure_ascii=False)
    return f


def read_add(f) -> list:
    """목록 파일 → 경로 목록. 읽고 곧바로 지운다(경로만 담긴 파일이라도 남기지 않음). 못 읽으면 []."""
    import json
    out = []
    try:
        with open(f, encoding="utf-8") as fh:
            v = json.load(fh)
        out = [str(x) for x in v if x] if isinstance(v, list) else []
    except Exception:
        out = []
    try:
        if os.path.basename(str(f)).startswith(ADD_PREFIX):
            os.remove(f)
    except OSError:
        pass
    return out


def add_file_of(argv) -> str:
    """명령 인자에서 `--add <목록 파일>` 의 파일('' = 없음)."""
    a = list(argv or [])
    try:
        i = a.index(ADD_ARG)
        return str(a[i + 1]) if i + 1 < len(a) else ""
    except ValueError:
        return ""


def job_of(argv) -> tuple:
    """명령 인자에서 넘길 일 — ('add'|'mail'|'card', 목록 파일) · 없으면 ('', '')(§5.33·§5.34)."""
    a = list(argv or [])
    for i, x in enumerate(a):
        if x in JOB_ARGS and i + 1 < len(a):
            return JOB_ARGS[x], str(a[i + 1])
    return "", ""


MSG_VERSION = 1                       # 단일 실행 말의 판(릴리스 SOT §2.4 ⑥, 261211-52) — 말 꼴을 바꾸면 올린다


def _ver_head() -> bytes:
    return b"v%d " % MSG_VERSION


def show_msg() -> bytes:
    """단일 실행 통로 말 `v<판> show` — 창을 앞으로."""
    return _ver_head() + b"show"


def add_msg(f, kind: str = "add") -> bytes:
    """단일 실행 통로 말 `v<판> add <목록 파일>` · `… mail <목록 파일>` · `… card <목록 파일>`."""
    return _ver_head() + kind.encode("ascii") + b" " + str(f).encode("utf-8")


def _ignored(why: str) -> tuple:
    """모르는 말·더 큰 판의 말 — 무시하고 error.log 에 한 줄(목록 파일 경로는 싣지 않는다, §2.1)."""
    try:
        from viewer import settings_store
        settings_store._log_error("[bizcard] single-instance message ignored: %s" % why)
    except Exception:                                  # noqa: BLE001 — 기록 실패로 창을 멈추지 않는다
        pass
    return "", ""


def parse_msg(data) -> tuple:
    """단일 실행 통로 말 → ('add'|'mail'|'card', 목록 파일) · ('show', '') · 무시할 말이면 ('', '').
    판 없는 말은 옛 판(판 1 전)이 보낸 것으로 받는다. 더 큰 판·모르는 말은 무시하고 error.log 에만(릴리스 SOT §2.4 ⑥)."""
    b = bytes(data or b"")
    m = re.match(rb"v(\d+) ", b)
    if m:
        if int(m.group(1)) > MSG_VERSION:
            return _ignored("newer version %d" % int(m.group(1)))
        b = b[m.end():]
    if b.strip() == b"show":
        return "show", ""
    for kind in JOB_ARGS.values():
        k = kind.encode("ascii") + b" "
        if b.startswith(k):
            return kind, b[len(k):].decode("utf-8", "replace").strip()
    return _ignored("unknown")


def _send_job(paths, arg, popen=None):
    paths = [str(p) for p in paths or [] if p]
    if not paths:
        return None
    f = write_add(paths)
    try:
        popen = popen or subprocess.Popen
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return popen(main_cmd([ARG, arg, f]), close_fds=True, creationflags=flags if sys.platform == "win32" else 0)
    except Exception:
        read_add(f)                                    # 못 띄웠으면 목록 파일도 지운다
        return None


def send_add(paths, popen=None):
    """본 화면 '주소록에 사진 추가' — 목록 파일을 쓰고 `--bizcard --add <파일>` 로 띄운다(이미 떠 있으면 새 실행이 첫째에게 넘기고 끝남).
    반환 = Popen 또는 None."""
    return _send_job(paths, ADD_ARG, popen)


def send_card(paths, popen=None):
    """본 화면 '새 명함 추가'(§5.33, 261207-32) — 같은 꼴로 `--bizcard --card <파일>` → 새 명함 추가 단계 창."""
    return _send_job(paths, CARD_ARG, popen)


def send_mail(paths, popen=None):
    """본 화면 '이메일 보내기'(§5.34, 261205-13) — 같은 꼴로 `--bizcard --mail <파일>`."""
    return _send_job(paths, MAIL_ARG, popen)


def bizcard_folder() -> str:
    from viewer import settings_store
    pic = settings_store.peek_pref("picture")
    return str((pic or {}).get("bizcard_folder") or "").strip() if isinstance(pic, dict) else ""


class Host(QObject):
    """명함 창이 본 뷰어(MainWindow)에게 하던 일 — 별도 프로그램에서는 이 객체가 한다(경계, §5.27)."""

    def __init__(self, popen=subprocess.Popen):
        super().__init__()
        self._thread_keep = []
        self._popen = popen
        self._bizcard_dlg = None
        self.find_dlg = None

    def _action_bizcard_import(self, folder=None, only=None):
        """[명함 OCR 관리] — 지정한 명함 폴더(없으면 묻기)로 확인 표 창. 창은 하나."""
        from PyQt6.QtWidgets import QFileDialog
        folder = folder or bizcard_folder()
        if not folder or not os.path.isdir(folder):
            folder = QFileDialog.getExistingDirectory(self.find_dlg, tr("명함 OCR 관리"), "")
            if not folder:
                return None
        old = self._bizcard_dlg
        try:
            from PyQt6 import sip
            if old is not None and not sip.isdeleted(old) and old.isVisible():
                if os.path.normcase(os.path.abspath(str(old._folder))) == os.path.normcase(os.path.abspath(folder)):
                    old.raise_()
                    old.activateWindow()
                    return old
                old.close()
        except Exception:
            pass
        from PyQt6.QtCore import Qt
        from viewer.widgets.bizcard_import_dialog import BizcardImportDialog
        dlg = BizcardImportDialog(folder, None, only=only)   # only = 들인 사진만(261129-7)
        dlg._mw = self                                # 호스트(경계) — 스레드 보관·휴지통 길
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._bizcard_dlg = dlg
        dlg.show()
        return dlg

    def _trash_bg(self, paths, photo: bool = True) -> dict:
        """휴지통 — 본 뷰어 `_trash_bg` 와 같은 이름·같은 반환 {경로: None(지움)|예외}(§5.27 '경계', 261120-68).
        배경 스레드에서 `trash_when_free`(잠깐 잡히면 다시), 0.3초가 넘으면 진행 창 — 부른 쪽은 끝날 때까지 기다린다.
        별도 프로그램엔 사진 정보 색인이 없어 photo 는 받기만 한다.
        스레드는 `run_in_thread` 길(응답성 SOT §4.3 — QThread 직접 상속 신규 금지, 261201-32)."""
        import threading
        from PyQt6.QtCore import Qt, pyqtSignal
        from viewer.widgets.progress_dialog import ProgressDialog
        import viewer.widgets.bookmark_tree as _btm
        from viewer.pathutil import trash_when_free
        from viewer.workers import run_in_thread
        trash = _btm._trash_fn()
        ps = [str(p) for p in paths]
        out = {}
        done = threading.Event()

        class _TrashWorker(QObject):
            finished = pyqtSignal()

            def run(self_):
                try:
                    for p in ps:
                        try:
                            trash_when_free(p, trash)
                            out[p] = None
                        except Exception as e:        # noqa: BLE001
                            out[p] = e
                finally:
                    done.set()
                    self_.finished.emit()

        prog = ProgressDialog(tr("휴지통으로 보내는 중: {n}개").format(n=len(ps)), None, 0, 0, self.find_dlg)
        prog.setWindowTitle(tr("파일 지우기"))
        prog.setWindowModality(Qt.WindowModality.ApplicationModal)
        prog.setMinimumDuration(300)
        prog.setCancelButton(None)
        w = _TrashWorker()
        w.finished.connect(prog.close)                    # 큐 연결 — 메인 이벤트 고리에서 닫힘
        run_in_thread(w, self._thread_keep)
        if not done.is_set():
            prog.exec()                                   # 진행 창(0.3초 뒤 보임) — 본 뷰어 `_file_op_bg` 와 같은 모달 기다림
        done.wait()
        prog.deleteLater()
        for p in ps:
            out.setdefault(p, RuntimeError(tr("휴지통으로 보내지 못했습니다")))
        return out

    def _photo_open_arg(self, path) -> bool:
        """[명함 보기] — 본 뷰어에 사진을 넘긴다(사진 모드 창이 있으면 그 창이 받음 — 사진 SOT §4.45)."""
        try:
            self._popen(main_cmd([str(path)]), close_fds=True)
            return True
        except Exception:
            return False


def _single_instance(name: str, on_show, msg: bytes = None, on_msg=None):
    """단일 실행 — 첫째면 서버를 열어 돌려주고, 둘째면 첫째에게 `msg`(없으면 `show_msg()`, 또는 `add_msg` — §5.33)를 보내고 None.
    첫째는 받은 말을 `on_msg(바이트)` 로(없으면 `on_show()`)."""
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(name)
    if sock.waitForConnected(300):
        sock.write(msg if msg is not None else show_msg())
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return None
    srv = QLocalServer()
    QLocalServer.removeServer(name)
    srv.listen(name)

    def _on_new():
        c = srv.nextPendingConnection()
        if c is not None:
            box = {"done": False}

            def _got():                                # 말은 한 번에 쓴 짧은 바이트 — 처음 받은 것을 한 번만
                if box["done"]:
                    return
                data = bytes(c.readAll())
                if not data:
                    return
                box["done"] = True
                if on_msg is not None:
                    on_msg(data)
                else:
                    on_show()
            def _bye():                                # 끊긴 뒤에도 남은 말을 읽고 지운다
                _got()
                c.deleteLater()
            c.readyRead.connect(_got)
            c.disconnected.connect(_bye)
            _got()                                     # 연결과 함께 이미 와 있던 말
    srv.newConnection.connect(_on_new)
    return srv


def job_handler(get_dlg, show_front=lambda: None):
    """단일 실행 말 처리(첫째 쪽) — 창을 앞으로 내고 `add`·`mail` 목록을 읽어(파일은 지움) 명함찾기 창의 차례 줄로(§5.27, 261205-16).
    예외는 `sys.excepthook`(error.log)에 남기고 창은 그대로."""
    def on_msg(data):
        try:
            k, f = parse_msg(data)
            if not k:                                  # 모르는 말·더 큰 판 — 무시(error.log 는 parse_msg 가, 릴리스 SOT §2.4 ⑥)
                return
            show_front()
            if k in JOB_ARGS.values():
                paths = read_add(f) if f else []
                d = get_dlg()
                if paths and d is not None:
                    d.take_job(k, paths)
        except Exception:                              # noqa: BLE001
            sys.excepthook(*sys.exc_info())
    return on_msg


def run(app, server_name: str, add_file: str = "", kind: str = "add") -> int:
    """`main.py --bizcard [--add|--mail <목록 파일>]` — 명함찾기 창 하나. kind = add(주소록에 사진 추가)·card(새 명함 추가)·mail(이메일 보내기). 반환 = 끝 코드."""
    from PyQt6.QtCore import Qt, QTimer
    from viewer.widgets.bizcard_find_dialog import BizcardFindDialog
    host = Host()
    box = {}

    def show_front():
        d = box.get("dlg")
        if d is not None:
            if d.isMinimized():
                d.showNormal()
            d.show()
            d.raise_()
            d.activateWindow()

    on_msg = job_handler(lambda: box.get("dlg"), show_front)   # 새 명함 추가·주소록에 사진 추가(§5.33)·이메일 보내기(§5.34) — 차례 줄로(§5.27)
    srv = _single_instance(server_name, show_front, msg=add_msg(add_file, kind or "add") if add_file else show_msg(), on_msg=on_msg)
    if srv is None:
        return 0                                       # 이미 떠 있음 — 그 창을 앞으로(목록이 있으면 첫째가 받음)
    dlg = BizcardFindDialog(None, host=host)
    dlg.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinimizeButtonHint
                       | Qt.WindowType.WindowMaximizeButtonHint | Qt.WindowType.WindowCloseButtonHint)
    dlg.setWindowTitle(app_title())
    host.find_dlg = dlg
    box["dlg"] = dlg
    box["srv"] = srv
    app.setQuitOnLastWindowClosed(True)
    dlg.finished.connect(lambda _r: app.quit())
    dlg.show()
    if add_file:
        QTimer.singleShot(0, lambda: on_msg(add_msg(add_file, kind or "add")))
    return app.exec()
