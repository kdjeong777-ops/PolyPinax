"""좌측 1단 - 책갈피 트리 위젯.

bookmarks.json 또는 폴더의 PDF 파일 목록을 트리로 보여준다.
리프 클릭 시 bookmarkActivated(file_path, page) 시그널 emit.

v1.6.2: 각 PDF 파일 리프에 PDF 자체의 내부 책갈피(TOC)가 있으면 자식으로 펼쳐 표시.
폴더 로딩 시간을 위해 **lazy load** — 사용자가 갈매기(▸)를 처음 펼칠 때 PyMuPDF
`doc.get_toc()` 로 한 번만 읽어들인다.
"""
from __future__ import annotations

import json
from viewer.modal_util import run_modal, run_menu
import os
from viewer.i18n import tr, tr_noop, korea_only_visible  # 261008: 화면 문구(다국어 SOT §6·§7)
from viewer.pathutil import path_in as _path_in      # 261120-29(§4.9.4): 보기 기준 폴더 안인가
from pathlib import Path
from typing import Optional

import re
import shutil
from typing import Optional as _Opt
import fitz
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QObject, QEventLoop
from PyQt6.QtWidgets import (
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QLabel,
    QPushButton,
    QRadioButton,
    QButtonGroup,
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QSpinBox,
    QMessageBox,
    QComboBox,
    QFileDialog,
    QInputDialog,
    QApplication,
)


# v1.6.20: 휴지통 이동 — 미설치 환경에서도 import 자체는 깨지지 않게 보호
# 261014-26(마스터 §5 시작 import): 지울 때 처음 싣는다 — 시작 때 싣으면 약 0.12초(send2trash.win)
def _trash_fn():
    try:
        from send2trash import send2trash
        return send2trash
    except Exception:
        return None


TRASH_FAIL_SHOW = 10    # 못 지운 사진 이름을 이만큼까지 적는다(나머지는 '외 n장')


def _trash_fail_text(failed, photo: bool = True, permanent: bool = False) -> str:
    """261117-4(사진 보기 SOT §4.25.1) · 261117-6(PDF 도): 못 지운 파일 [(경로, 예외)] → 창 글 — 이름과 까닭. 셸 오류 문자열(OLE error 0x…)을 그대로 보이지 않는다.
    261211-114(책갈피창·저장 SOT §4.7.17.2): 완전 삭제(`permanent`)면 까닭에 휴지통 말을 쓰지 않는다."""
    from viewer.pathutil import trash_error_kind
    why = {"busy": tr("다른 프로그램이 쓰고 있습니다"), "denied": tr("권한이 없습니다(읽기 전용·보호된 폴더)")}
    lines, kinds = [], set()
    for p, e in failed[:TRASH_FAIL_SHOW]:
        k = trash_error_kind(e)
        kinds.add(k)
        other = tr("지우지 못했습니다 ({err})") if permanent else tr("휴지통으로 보내지 못했습니다 ({err})")
        lines.append("· %s — %s" % (Path(p).name, why.get(k) or other.format(err=e)))
    more = len(failed) - TRASH_FAIL_SHOW
    if more > 0:
        lines.append((tr("… 외 {n}장") if photo else tr("… 외 {n}개")).format(n=more))
    if photo:
        head = tr("사진 {n}장을 지우지 못했습니다 — 목록에 그대로 둡니다.").format(n=len(failed))
        tail = [tr("사진 앱·탐색기 미리 보기·동기화 프로그램 등을 닫은 뒤 다시 지우세요.")] if "busy" in kinds else []
    else:
        head = tr("PDF 파일 {n}개를 지우지 못했습니다 — 목록에 그대로 둡니다.").format(n=len(failed))
        tail = [tr("그 PDF 를 연 다른 프로그램(PDF 뷰어·탐색기 미리 보기·동기화 프로그램 등)을 닫은 뒤 다시 지우세요.")] \
            if "busy" in kinds else []
    return "\n".join([head, ""] + lines + ([""] + tail if tail else []))


# 261115-20(마스터 §8.1 · CLAUDE.md §2 · 책갈피창·저장 SOT §4.7.25): 뷰어가 아는 bookmarks.json 형식.
# 이보다 큰 `version` 은 쓰지 않는다(로드 거부) — 읽는 곳(책갈피창·검색 '책갈피 순')은 모두 read_bookmarks_json 으로.
BOOKMARKS_JSON_VERSION = 1


class BookmarksJsonTooNew(Exception):
    """bookmarks.json 의 version 이 뷰어가 아는 것보다 크다(또는 정수가 아니다)."""

    def __init__(self, version):
        super().__init__(str(version))
        self.version = version


def read_bookmarks_json(path) -> dict:
    """bookmarks.json 을 읽는다 — version 이 없거나 BOOKMARKS_JSON_VERSION 이하일 때만.
    크면 BookmarksJsonTooNew, 읽기·JSON 오류는 그대로 올린다."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("bookmarks.json is not an object")
    v = data.get("version")
    if v is not None:
        try:
            ok = isinstance(v, (int, str)) and not isinstance(v, bool) and int(v) <= BOOKMARKS_JSON_VERSION
        except ValueError:
            ok = False
        if not ok:
            raise BookmarksJsonTooNew(v)
    return data


# 파일명 무효 문자 (Windows 기준)
_INVALID_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


from viewer.pathutil import is_note_related_dir as _is_note_related_dir


def scan_subfolders(root) -> list:
    """루트 아래 하위 폴더(상대경로 순) — 숨김·`__` 빼고 깊이 4·최대 200개. **배경 스레드에서만** 부른다(261201-19).

    260902-1: 종전 `rglob("*")` 는 파일까지 전부 훑어 우클릭 메뉴가 수 초 뒤에 떴다 → 폴더만·깊이·상한.
    261201-19: 그래도 메인에서 하위 메뉴마다 훑으면 네트워크·큰 폴더에서 선다(응답성 SOT §6) → `_SubdirWorker`."""
    out = []
    root = Path(root)
    try:
        for cur, dirs, _files in os.walk(root, topdown=True):
            rel_depth = len(Path(cur).relative_to(root).parts)
            dirs[:] = sorted((d for d in dirs if not d.startswith(".") and not d.startswith("__")
                              and not _is_note_related_dir(os.path.join(cur, d))), key=str.lower)   # 261211-81 K27: 표식 있는 노트 관련자료만
            if rel_depth >= 4:            # 너무 깊은 곳은 메뉴에서 생략(직접 선택으로)
                dirs[:] = []
                continue
            for d in dirs:
                out.append(Path(cur) / d)
                if len(out) >= 200:
                    return out
    except Exception:
        pass
    return out


class _SubdirWorker(QObject):
    """폴더로 복사·이동 대상 목록 — 루트 하위 폴더를 배경에서 한 번(261201-19). done(루트 글, 폴더 목록)."""
    done = pyqtSignal(str, list)
    finished = pyqtSignal()

    def __init__(self, root):
        super().__init__()
        self._root = str(root)

    def run(self):
        try:
            self.done.emit(self._root, scan_subfolders(self._root))
        finally:
            self.finished.emit()


# 페이지 배지 패턴: "  (p.10)" 또는 "  (p.10–12)" / "  (p.10-12)"
_PAGE_BADGE_RE = re.compile(r"\s*\(p\.\s*\d+(?:\s*[-–]\s*\d+)?\)\s*$")


# 260611-57: 암호화 표시용 데이터 역할(트리 위젯과 공유)
_ENC_ROLE = Qt.ItemDataRole.UserRole + 5
# 260618-1: 암호화 파일의 인증 상태 — "owner"(전체/암호열음·초록), "user"(제한암호·노랑),
#           "locked"(미인증·빨강). 색 원/삼각형 표식에 사용.
_AUTH_ROLE = Qt.ItemDataRole.UserRole + 6


class _EditableTree(QTreeWidget):
    """드래그 재배치(InternalMove) 발생 시 dropped 시그널 — 편집 '변경됨' 추적용(260606-4).
    260618-27: 외부에서 PDF/폴더를 드롭하면 pathDropped 로 알림(이 트리=해당 창에 등록).
    드래그가 이 트리 위에 올라오면 테두리 강조(상/하단 영역 구분)."""
    dropped = pyqtSignal()
    delPressed = pyqtSignal()       # 260611-56: DEL 키 → 선택 삭제(휴지통)
    pathDropped = pyqtSignal(str)   # 260618-27: 외부 PDF/폴더 드롭(이 창에 열기)
    pathsDropped = pyqtSignal(list)  # 260915-5(§4.9.2): 놓은 PDF/폴더 **전부**(종전 pathDropped 는 첫 항목만)

    @staticmethod
    def _ext_paths(md):
        """드롭 가능한 외부 경로(PDF/폴더)만 추출."""
        out = []
        if md is not None and md.hasUrls():
            from pathlib import Path as _P
            for u in md.urls():
                if not u.isLocalFile():
                    continue
                lf = u.toLocalFile()
                try:
                    if lf.lower().endswith((".pdf", ".polypdf.zip")) or _P(lf).is_dir():   # 261105-9: 전달 묶음
                        out.append(lf)
                except Exception:
                    pass
        return out

    def _set_drop_hl(self, on: bool):
        if on:
            if not hasattr(self, "_base_ss"):
                self._base_ss = self.styleSheet()
            self.setStyleSheet((self._base_ss or "")
                               + "\nQTreeWidget{border:2px solid #1565c0; background:rgba(21,101,192,0.08);}")
        else:
            self.setStyleSheet(getattr(self, "_base_ss", ""))

    @staticmethod
    def _own_drag(md) -> bool:
        """261117-3(§4.7.30): 이 앱이 책갈피창에서 밖으로 끄는 파일 — 책갈피창에 다시 놓으면 아무 일도 하지 않는다."""
        if md is None or not md.hasUrls():
            return False
        from viewer import shell_drag
        return shell_drag.is_own([u.toLocalFile() for u in md.urls() if u.isLocalFile()])

    file_drag = None                # 261117-3(§4.7.30): BookmarkTree._start_file_drag — 파일 줄이면 셸 끌기로 맡고 True
    internal_drag_ok = None         # 261117-3: 트리 안 끌기(책갈피 옮기기·복사)를 시작해도 되나 — 편집 모드만

    def startDrag(self, actions):
        """261117-3(책갈피창·저장 SOT §4.7.30): 보기 모드의 파일 줄 = 파일 탐색기로(셸 끌기), 편집 모드 = 트리 안 끌기(종전)."""
        fn = self.file_drag
        if callable(fn) and fn():
            return
        ok = self.internal_drag_ok
        if callable(ok) and not ok():
            return
        super().startDrag(actions)

    @staticmethod
    def _copy_mod(e) -> bool:
        return bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)

    def _drop_dest(self, e):
        """놓을 자리 — (부모 줄|None=맨 위, 그 안 자리). 줄 위면 그 줄의 끝, 줄 사이면 그 줄 앞·뒤."""
        it = self.itemAt(e.position().toPoint())
        P = QAbstractItemView.DropIndicatorPosition
        ind = self.dropIndicatorPosition()
        if it is None or ind == P.OnViewport:
            return None, self.topLevelItemCount()
        if ind == P.OnItem:
            return it, it.childCount()
        par = it.parent()
        idx = par.indexOfChild(it) if par is not None else self.indexOfTopLevelItem(it)
        return par, idx + (1 if ind == P.BelowItem else 0)

    def _copy_bookmarks(self, e) -> bool:
        """261117-3(사용자 지시 '책갈피의 위치만 복사, 이동 가능'): Ctrl+끌어 놓기 = 책갈피 줄 **복사**(같은 쪽을 가리키는 책갈피 하나 더).
        실제 쪽은 건드리지 않는다. 고른 줄만(하위 책갈피는 따라가지 않는다), 파일 줄은 복사하지 않는다."""
        own = self.is_file_row
        items = [x for x in self.selectedItems() if not (callable(own) and own(x))]
        if not items or len(items) != len(self.selectedItems()):
            return False
        par, idx = self._drop_dest(e)
        if par is None:
            return False
        clones = []
        for x in items:
            c = x.clone()
            c.takeChildren()
            clones.append(c)
        par.insertChildren(min(idx, par.childCount()), clones)
        par.setExpanded(True)
        self.clearSelection()
        for c in clones:
            c.setSelected(True)
        self.setCurrentItem(clones[0])
        return True

    is_file_row = None              # 261117-3: BookmarkTree._is_file_node

    def dragEnterEvent(self, e):
        if self._own_drag(e.mimeData()):
            e.ignore(); return                       # 261117-3: 제가 밖으로 끄는 파일
        if self._ext_paths(e.mimeData()):
            e.acceptProposedAction(); self._set_drop_hl(True); return
        super().dragEnterEvent(e)

    drop_allowed = None             # 261116-3(책갈피창·저장 SOT §4.7.28): BookmarkTree._drop_allowed — 책갈피는 그 파일 밖으로 못 놓는다

    def _internal_drop_ok(self, e) -> bool:
        """트리 안 끌기(자기 줄 끌기)를 이 자리에 놓아도 되나 — 판정은 BookmarkTree 한 곳."""
        fn = self.drop_allowed
        if not callable(fn):
            return True
        md = e.mimeData()
        if md is None or not any(md.hasFormat(t) for t in self.model().mimeTypes()):
            return True
        pos = e.position().toPoint()
        it = self.itemAt(pos)
        P = QAbstractItemView.DropIndicatorPosition
        ind = self.dropIndicatorPosition()
        if it is None or ind == P.OnViewport:
            dest = None
        elif ind == P.OnItem:
            dest = it
        else:
            dest = it.parent()
        return bool(fn(self.selectedItems(), dest))

    def dragMoveEvent(self, e):
        if self._own_drag(e.mimeData()):
            e.ignore(); return
        if self._ext_paths(e.mimeData()):
            e.acceptProposedAction(); return
        super().dragMoveEvent(e)
        if not self._internal_drop_ok(e):             # 261116-3: 파일 밖 — 금지 표시
            e.ignore()
        elif e.isAccepted() and self._copy_mod(e):
            e.setDropAction(Qt.DropAction.CopyAction)   # 261117-3: Ctrl = 책갈피 위치 복사('+')

    def dragLeaveEvent(self, e):
        self._set_drop_hl(False)
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        if self._own_drag(e.mimeData()):
            self._set_drop_hl(False)
            e.ignore(); return                       # 261117-3: 끈 파일을 책갈피창에 다시 놓음 — 아무 일도 없다
        paths = self._ext_paths(e.mimeData())
        if paths:
            self._set_drop_hl(False)
            # 260915-5(§4.9.2, 사용자 보고 "책갈피창에 놓았는데 파일명이 추가되지 않았다"): 종전에는
            #   첫 항목만 넘겨 그 파일 하나로 목록을 새로 열었다 → 전부 넘기고 앱이 목록에 더한다.
            self.pathsDropped.emit(list(paths))
            e.acceptProposedAction()
            return
        if not self._internal_drop_ok(e):             # 261116-3(§4.7.28): 파일 밖 — 놓아도 아무 일 없다
            e.ignore()
            return
        if self._copy_mod(e):                         # 261117-3(§4.7.30): Ctrl = 책갈피 위치 복사
            md = e.mimeData()
            if md is not None and any(md.hasFormat(t) for t in self.model().mimeTypes()) and self._copy_bookmarks(e):
                e.setDropAction(Qt.DropAction.CopyAction)
                e.accept()
                self.dropped.emit()
            else:
                e.ignore()
            return
        super().dropEvent(e)
        self.dropped.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Delete:
            # 261211-98(책갈피창·저장 SOT §4.7.17.2): Shift 는 이 키 이벤트에서 — 앱 전체 수식키 상태는 한 박자 늦을 수 있다
            self.del_shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.delPressed.emit(); e.accept(); return
        # 261115-12(응답성 SOT §4.7 ⑤): 키로 옮긴 줄인가 — 다른 파일이면 상태와 상관없이 '표지 먼저'
        self._key_nav = True
        try:
            super().keyPressEvent(e)
        finally:
            self._key_nav = False

    def drawBranches(self, painter, rect, index):
        """260611-57/260618-1: 암호화 파일은 펼침표시(삼각형)·원을 인증 상태별 색으로.
        초록=암호 열음(owner/전체), 노랑=제한 암호로 열음(user), 빨강=미인증."""
        item = self.itemFromIndex(index)
        if item is None or not item.data(0, _ENC_ROLE):
            super().drawBranches(painter, rect, index)
            return
        from PyQt6.QtGui import QColor, QPolygon
        from PyQt6.QtCore import QPoint
        auth = item.data(0, _AUTH_ROLE)
        if auth == "owner":
            col = QColor(34, 160, 70)        # 초록 — 암호 열음(전체 권한)
        elif auth == "user":
            col = QColor(235, 170, 0)        # 노랑 — 제한 암호로 열음
        else:
            col = QColor(214, 40, 40)        # 빨강 — 미인증(암호 미입력)
        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(col)
        cx = rect.right() - 11
        cy = rect.center().y()
        if item.childCount() > 0:                    # 책갈피 있음 → 붉은 삼각형
            if self.isExpanded(index):
                pts = [QPoint(cx - 5, cy - 3), QPoint(cx + 5, cy - 3), QPoint(cx, cy + 4)]
            else:
                pts = [QPoint(cx - 3, cy - 5), QPoint(cx - 3, cy + 5), QPoint(cx + 4, cy)]
            painter.drawPolygon(QPolygon(pts))
        else:                                        # 책갈피 없음 → 붉은 원
            painter.drawEllipse(QPoint(cx, cy), 4, 4)
        painter.restore()


class _SlimButton(QPushButton):
    """261011-4(디자인 SOT §2.8.5): 권장 폭을 글자·아이콘 폭으로 알리는 단추 — Qt 기본 권장 폭(약 80px)이면 ◀▶▲▼ 묶음이
    패널보다 넓어졌다. 늘어나는 것은 흐르는 줄의 오른쪽 끝 맞춤이 한다."""

    def __init__(self, text: str = "", hint_w: int | None = 24):
        super().__init__(text)
        self._hint_w = None if hint_w is None else int(hint_w)
        if self._hint_w is not None:
            self.setMinimumWidth(self._hint_w)

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        w = self._hint_w
        if w is None:                    # '아이콘 + 글자 + 여백' (편집·취소·저장)
            icon = (self.iconSize().width() + 2) if not self.icon().isNull() else 0
            w = self.fontMetrics().horizontalAdvance(self.text().strip()) + icon + 12   # 테두리·안쪽 여백
        return QSize(w, super().sizeHint().height())

    def minimumSizeHint(self):
        return self.sizeHint()


class BookmarkTree(QWidget):
    """책갈피 트리. bookmarkActivated(file_path, page_index) 시그널.

    v1.6.2: PDF 내부 책갈피(TOC) 를 파일 노드의 자식으로 lazy load.
    """

    bookmarkActivated = pyqtSignal(str, int)
    favoriteRequested = pyqtSignal()      # v1.6.1 F4 (책갈피창 — 현재 폴더를 즐겨찾기 등록)
    addFileFavoriteRequested = pyqtSignal(str)  # 260615-4: ⑫ 특정 파일을 즐겨찾기 등록
    addFolderFavoriteRequested = pyqtSignal(str)  # 261204-29: 우클릭 폴더 줄 '즐겨찾기에 추가' — 그 폴더
    bookmarksEdited = pyqtSignal(str, str)   # v1.6.18: (src_pdf, edited_pdf) 저장 완료
    editCancelled = pyqtSignal()             # 260611-9: 편집 취소(저장 전 수정 되돌리기)
    dragHoverOpen = pyqtSignal(str, int)       # 261012-12(마스터 §4.7.18): 썸네일·스크린샷을 끌고 파일·책갈피 위에 머묾 → (파일, 쪽)
    _fileDragDone = pyqtSignal(object, int)    # 261117-3(§4.7.30): 끌기 하나(dict), 대상이 돌려준 효과 — 다른 스레드에서 올 수 있다
    _fileDragMoved = pyqtSignal(object, list, list)  # 261117-3: 끌기 하나, 옮겨져 없어진 파일들, 그대로인 파일들(배경 확인 결과)
    bookmarksUndoable = pyqtSignal(str, object, object)  # 261012-10(§4.6.8): (파일, 전, 후) — 편집 되돌리기 기록
    bookmarksChanged = pyqtSignal(str)       # 261019-3(마스터 §4.7.21): 그 파일의 책갈피를 이 창에서 바꿨다 — 다른 책갈피창이 같은 파일이면 따라간다
    bookmarksReverted = pyqtSignal()         # 261019-3: 저장 전 고침을 버렸다(취소·편집 끝 '저장 안 함') — 따라간 창은 디스크로 되돌린다
    createBookmarksRequested = pyqtSignal(str)  # 260606-4: 파일 우클릭 '책갈피 생성'(자동생성 다이얼로그)
    createStudyRequested = pyqtSignal(str)      # 260606-5: 파일 우클릭 '단어장 생성'
    createStudyBookmarksRequested = pyqtSignal(str)  # 260606-11 · 261102-6: 일괄 OCR(종전 단어장·책갈피 동시 생성)
    mergeFilesRequested = pyqtSignal(list)      # 260606-13: 선택 파일들 병합(경로 리스트)
    translateFileRequested = pyqtSignal(str)    # 260621-P0: 파일 우클릭 '번역'(단일)
    flattenFileRequested = pyqtSignal(str)      # 260930-2(§4.7.13): 파일 우클릭 '평탄화해서 내보내기'(261011-2 이름)
    saveAsFileRequested = pyqtSignal(str)       # 261008-1(§4.7.13): 파일 우클릭 '다른 이름으로 저장'
    convertFilesRequested = pyqtSignal(object, str)  # 261014-11(형식 변환 SOT §2.1): ([파일], 형식 키)
    convertFolderRequested = pyqtSignal(str)         # 261202-6(형식 변환 SOT §2.5): 폴더 줄 '변환 (폴더)' — 폴더 경로
    ocrFolderRequested = pyqtSignal(str)             # 261202-4(텍스트 창 SOT §5.5.1): 폴더 줄 'OCR 로 글자층 생성 (폴더)'
    ocrLayerFilesRequested = pyqtSignal(object)      # 261014-16(텍스트 창 SOT §5.5): [파일] — OCR 글자층 일괄
    compressFilesRequested = pyqtSignal(object)      # 261014-21(마스터 §4.7.19): [파일] — PDF 압축
    redactFileRequested = pyqtSignal(str)            # 261014-22(보안 SOT §14): 파일 — 가림(개인정보 지우기)
    shareFilesRequested = pyqtSignal(list)           # 261105-9(마스터 §4.7.23): 파일들 — 전달 묶음(.polypdf.zip)
    zipUnpackRequested = pyqtSignal(str, object, str)   # 261106-5(사진 보기 SOT §4.24.1): zip, 안 이름 목록|None(모두), "here"|"pick"
    zipMemberActivated = pyqtSignal(str, str)        # 261106-5: PDF 모드 zip 안 PDF 줄을 눌렀다 — zip, 안 이름
    printFilesRequested = pyqtSignal(object, object)  # 261105-12(마스터 §4.7.13): 맨 위 '인쇄…' — ([파일], (첫 쪽, 끝 쪽|None) 또는 None)
    translateFilesRequested = pyqtSignal(list)  # 260621-P0: 선택 파일들 번역(경로 리스트)
    compareFilesRequested = pyqtSignal(str, str)  # 261014-23(마스터 §4.11): 두 파일 비교
    photoActionRequested = pyqtSignal(str, list)  # 261104-3(사진 보기 SOT 4.20): 사진 모드 메뉴 — (일 이름, 사진 경로들)
    filterEmptied = pyqtSignal(bool)                 # 261107-9(검색 SOT §5.1): 거르기 결과가 비었다(True)·다시 생겼다(False) — 앱이 본문·썸네일을 비우고 되돌린다
    fileActionRequested = pyqtSignal(str, list, object)  # 261107-2(디자인 SOT §2.9.8): 'ocr_read'·'present'·'sign'·'info'·'rotate'(-8)·'restore'(-29) — (일, [파일], 쪽 범위|각도|None)
    editGlossaryRequested = pyqtSignal(str)      # 260623: 그 PDF 번역 용어집 교정
    filePasswordEntered = pyqtSignal(str)    # 260618-1: 우클릭 '암호 입력' 성공 — 앱이 재로드
    releaseFileRequested = pyqtSignal(str)   # v1.6.21: 파일 작업 직전 — 앱이 핸들 해제
    videoFilterChanged = pyqtSignal(str)     # 261211-103(동영상 보기 SOT §4.1) P3: 목록 거름을 사용자가 바꿈 — 앱이 설정에 남긴다
    fileOpCompleted = pyqtSignal(str, str)   # v1.6.21: (old, new) new=="" 삭제, new==old 실패
    splitViewRequested = pyqtSignal(bool)    # 260618-25: 1단→2단 진입(True)
    pathDropped = pyqtSignal(str)            # 260618-27: 외부 PDF/폴더 드롭 → 이 창에 열기
    pathsDropped = pyqtSignal(list)          # 260915-5(§4.9.2): 놓은 PDF/폴더 전부
    copyPaneRequested = pyqtSignal()         # 260618-27: 이 책갈피창 기준 반대 창으로 복사
    viewModeChanged = pyqtSignal(bool, str)  # 260825: (is_folder, 폴더|파일 경로) — 파일↔폴더 전환
    filesRelocated = pyqtSignal(list)        # 260901-2: [[old, new], ...] 파일 복사/이동 완료
    folderRelocated = pyqtSignal(str, str)   # 261211-204(§4.7.14): (옛 폴더, 새 폴더) — 안에 PDF 가 없어도
    filesCopied = pyqtSignal(list)           # 261105-8: [[원본, 사본], ...] 복사 완료 — 사본에 작업 결과(마스터 §4.7.14)
    viewListModeChanged = pyqtSignal(bool)   # 260901-3: 사용자가 목록 보기를 바꿈(True=트리)
    filesListed = pyqtSignal()               # 260906-1: 폴더 목록 채우기 완료(비동기 스캔 후)
    probeProgress = pyqtSignal(int, int, str)  # 260906-4: 목록 조사 진행(done, total, 파일명)
    probeFinished = pyqtSignal()               # 260906-4: 목록 조사 끝
    # 261025-4(디자인 SOT §2.8.6): 아래 글 줄은 창 상태 표시줄로 — 개수는 일반 칸, 알림·진행은 임시 메시지
    countChanged = pyqtSignal()                # count_text() 가 바뀌었거나 이 창이 보이기·숨기기
    noticeRequested = pyqtSignal(str, int)     # (글, ms) — ms 0 = 진행(끝날 때까지), 빈 글 + 0 = 그 진행 끝
    NOTICE_MS = 5000                           # 알림이 상태 표시줄에 머무는 시간

    DATA_FILE = Qt.ItemDataRole.UserRole + 0
    DATA_PAGE = Qt.ItemDataRole.UserRole + 1
    DATA_TOC_LOADED = Qt.ItemDataRole.UserRole + 2   # v1.6.2: TOC lazy load 완료 플래그
    DATA_IS_TOC_PLACEHOLDER = Qt.ItemDataRole.UserRole + 3   # v1.6.2: 펼치기 유도용 더미 자식 표식
    # 261024-4(마스터 §15): 파일 경로 → 본문에 열린 그 문서의 목차(get_toc 꼴) 또는 None(모름 → 파일을 연다). 앱이 넣는다
    toc_provider = None
    # 261201-6(응답성 SOT §4 ⑥): 사진 모드 '수정일 순' 값(사진 컨트롤러가 넣는다). 클래스에 기본값을 둔다 — 없을 때
    #   `getattr(self, …, None)` 은 Qt 객체의 속성 찾기 실패라 한 번에 약 0.1ms, 3천 파일 정렬에 0.94초 섰다(파일마다 세 번)
    photo_sort_time = None
    DATA_ENCRYPTED = _ENC_ROLE                       # 260611-57: 암호화 파일 표식
    DATA_AUTH = _AUTH_ROLE                            # 260618-1: 인증 상태(owner/user/locked)
    DATA_BASELABEL = Qt.ItemDataRole.UserRole + 7    # 260623: 해시태그 접미 적용 전 원본 라벨
    DATA_IS_FOLDER = Qt.ItemDataRole.UserRole + 8    # 260901-2: 트리 보기의 폴더 그룹 행
    DATA_PROBED = Qt.ItemDataRole.UserRole + 9       # 260906-1: 표식 검사 큐에 넣은 행
    DATA_ALL_EXPANDED = Qt.ItemDataRole.UserRole + 10  # 261008-6: '모두 펼치기' 를 이 파일에 적용함
    DATA_SIGNED = Qt.ItemDataRole.UserRole + 11      # 261010-27(보안 SOT §4): 전자서명 있음 — 아이콘 `sign`

    # 260906-1(응답성 SOT §4.1 '폴더 열기 3단 규칙'):
    SCAN_BUDGET_MS = 150     # 메인 스레드에서 목록을 훑어 볼 예산. 넘기면 워커로 넘긴다.
    FILL_CHUNK = 400         # 한 틱의 행 수 상한(시간 상한에 먼저 걸리는 것이 보통)
    PREP_SLICE_MS = 100      # 261211-215: 그리기 준비가 이만큼 썼으면 다음 단계는 다음 틱에(작은 목록은 종전처럼 바로 다 들어간다)
    FILL_SLICE_MS = 25       # ★ 한 틱이 쓰는 시간 상한 — 개수로 끊으면 느린 드라이브에서
                             #   한 틱이 수백 ms 로 늘어 창이 멈춘 느낌이 난다(실측)
    FILL_INTERVAL_MS = 10    # ★ 0 금지 — Windows WM_TIMER 가 굶는다(§5)
    PROBE_INTERVAL_MS = 20   # 표식 검사 '모으기' 지연 — 스크롤마다 워커를 띄우지 않기 위해
    PROBE_SCAN_DELAY_MS = 80  # 260906-4: 보이는 행 걷기 지연(스크롤 중에는 걷지 않는다)
    EXPAND_SLICE_MS = 30      # 261008-6: '모두 펼치기' 한 틱의 시간 상한(최소 파일 하나는 처리)
    EXPAND_INTERVAL_MS = 10   # 다음 틱까지(0 금지 — 응답성 SOT §5)

    # 260901-2: 폴더 그룹 행 색 — 디자인 SOT §2.5(테마 무관, 밝은 노랑+어두운 글자)
    FOLDER_ROW_BG = "#fdf3c0"
    FOLDER_ROW_FG = "#1a1a1a"
    TREE_INDENT = 12        # 260902-1: 계층 들여쓰기(px) — 디자인 SOT §2.8

    # 261008(다국어 SOT §5): 정렬은 내부 키 — 화면 이름(SORT_LABELS)과 나눈다(종전엔 '이름 순' 이 곧 값).
    SORT_BOOK = "book"
    SORT_NAME = "name"
    SORT_MTIME = "mtime"
    SORT_SIZE = "size"
    SORT_EXT = "ext"              # 261104-2(사진 보기 SOT 4.8, R12): 사진 모드에서만 — 같은 형식끼리, 그 안은 이름
    SORT_LABELS = ((SORT_BOOK, tr_noop("책갈피 순")), (SORT_NAME, tr_noop("이름 순")),
                   (SORT_MTIME, tr_noop("수정일 순")), (SORT_SIZE, tr_noop("크기 순")))

    def set_sort_mode(self, key: str) -> None:
        """정렬을 내부 키로 고른다(콤보 신호로 재렌더)."""
        i = self._sort_combo.findData(key)
        if i >= 0:
            self._sort_combo.setCurrentIndex(i)

    def sort_name_once(self) -> None:
        """261211-193(발표 SOT §6.11): 지금 폴더에서만 이름 순 — 다른 폴더를 열면 종전 정렬로. 사용자가 콤보를 만지면 그 고름이 남는다."""
        was = self._sort_combo.currentData()
        if was != self.SORT_NAME:
            self._sort_back = (str(self._root_dir), was)
            self.set_sort_mode(self.SORT_NAME)

    def _sort_restore(self, folder) -> None:
        from viewer.pathutil import norm_key
        back = self.__dict__.get("_sort_back")
        if back and norm_key(back[0]) != norm_key(folder):
            self._sort_back = None
            self._sort_combo.blockSignals(True)                # 곧 새 목록을 그린다
            self.set_sort_mode(back[1])
            self._sort_combo.blockSignals(False)

    # ── 261104-2(사진 보기 SOT 4.2·4.3·4.8): 사진 모드 — 같은 목록 길에 확장자만 바꾼다 ──
    def _photo_on(self) -> bool:
        return bool(self.__dict__.get("_photo", False))

    def _list_exts(self) -> tuple:
        if self._photo_on():
            from viewer.video_io import pix_exts                 # 261211-103(동영상 보기 SOT §4.1): 켰으면 동영상도
            return tuple(sorted(pix_exts(self.__dict__.get("_video", True)))) + (".zip",)   # 261104-4(사진 보기 SOT 4.24): 사진이 든 zip 도
        return (".pdf", ".zip")                                # 261106-5(사진 보기 SOT §4.24.1): PDF 가 든 zip 도

    def _list_keep(self, unknown=None):
        """목록에 둘지 — zip 은 사진 모드면 사진이 든 것만(4.24), PDF 모드면 PDF 가 든 것만(전달 묶음 .polypdf.zip 은 빼고,
        §4.24.1). 그 밖은 모두.

        261106-23(응답성 SOT §4.1 '목록의 파일마다 열지 않는다'): `unknown`(list) 을 주면 **메인용** — zip 을 열지 않고
        기억한 목차(`zip_unpack.peek_kind`)만 본다. 모르는 zip 은 `unknown` 에 넣고 빼 둔다 → 부른 쪽이 배경 훑기로 넘긴다.
        주지 않으면 **배경용**(`FolderScanWorker`) — `zip_unpack.scan_keep`(목차를 읽고 기억한다)."""
        from viewer import zip_unpack
        photo = self._photo_on()
        kind = "photo" if photo else "pdf"

        def pre(p):
            # 원본 백업(사진 펴기 261106-15 · PDF 처음 원본 261107-29, 사진 보기 SOT §4.43)은 목록에서 뺀다 — `_원본` 폴더는
            #   `iter_pdfs` 가 내려가지 않으니, 여기서는 환경설정의 고정 백업 폴더를 고른 때만 본다(파일마다 경로를 풀지 않게)
            from viewer import photo_backup
            return not (photo_backup.custom_dir() and photo_backup.is_backup_path(p))
        if unknown is None:
            return zip_unpack.scan_keep(kind, pre)

        def keep(p):
            if not pre(p):
                return False
            if not str(p).lower().endswith(".zip"):
                return True
            got = zip_unpack.peek_kind(p, kind)
            if got is None:
                unknown.append(p)
                return False
            return got
        return keep

    # ── 261106-5(사진 보기 SOT §4.24.1): zip 줄 — 풀기·PDF 모드에서 펼쳐 보기 ──
    DATA_TOC_UNREAD = Qt.ItemDataRole.UserRole + 13   # 261211-224: 목차를 읽지 못했다 — 줄이 비어도 '책갈피 없음' 이 아니라 '모름'
    DATA_TOC_READ = Qt.ItemDataRole.UserRole + 14     # 261211-246: 파일에서 읽은 때의 책갈피(repr) — 고치지 않은 낡은 줄을 가른다
    DATA_ZIP_MEMBER = Qt.ItemDataRole.UserRole + 12   # PDF 모드 zip 줄 아래 PDF 행: (zip 경로, zip 안 이름)

    @staticmethod
    def _is_zip_path(p) -> bool:
        return bool(p) and str(p).lower().endswith(".zip")

    def _fill_zip_members(self, item) -> None:
        """PDF 모드 zip 줄을 펼치면 안의 PDF 를 아래 줄로(읽기 전용 — 누르면 그 파일만 캐시로 꺼내 본문에).
        261106-23: 목차는 목록을 훑을 때 배경에서 읽어 둔 것(`peek_members`)만 쓴다 — 없으면 '…' 를 두고 배경에서 읽어 채운다."""
        from viewer import zip_unpack
        zp = str(item.data(0, self.DATA_FILE))
        got = zip_unpack.peek_members(zp, (".pdf",))
        if got is None:
            self._zip_members_bg(item, zp)
            return
        self._put_zip_members(item, zp, got)

    def _zip_members_bg(self, item, zp: str) -> None:
        from viewer.workers import run_in_thread
        from viewer.zip_unpack import ZipMembersWorker
        while item.childCount():
            item.takeChild(0)
        ph = QTreeWidgetItem(["…"])
        ph.setData(0, self.DATA_IS_TOC_PLACEHOLDER, True)
        ph.setDisabled(True)
        item.addChild(ph)
        item.setData(0, self.DATA_TOC_LOADED, True)        # 기다리는 동안 다시 펼쳐도 한 번만
        w = ZipMembersWorker(zp, (".pdf",))

        def _done(z, got, it=item):
            try:
                if it.treeWidget() is not self.tree or str(it.data(0, self.DATA_FILE)) != z:
                    return                                  # 그 사이 목록이 바뀌었다
                self._put_zip_members(it, z, got)
            except RuntimeError:
                return                                      # 행이 이미 지워졌다
        w.done.connect(_done)
        run_in_thread(w, self._scan_keep)

    def _put_zip_members(self, item, zp: str, got) -> None:
        from viewer.widgets.icons import file_kind_icon
        while item.childCount():
            item.takeChild(0)
        for raw, shown in got:
            ch = QTreeWidgetItem([Path(shown).stem])
            ch.setData(0, self.DATA_ZIP_MEMBER, (zp, raw))
            ch.setToolTip(0, shown)
            ch.setIcon(0, file_kind_icon(shown))
            item.addChild(ch)
        item.setData(0, self.DATA_TOC_LOADED, True)

    def _zip_menu_actions(self, menu, zp: str, members_sel=None) -> None:
        """zip 줄·zip 안 줄 우클릭 — '여기에 풀기'(zip 이름 새 폴더)·'다른 폴더에 풀기...'·(고른 안 줄) '고른 n개 풀기...'."""
        if members_sel:
            a = menu.addAction(tr("고른 {n}개 풀기").format(n=len(members_sel)))
            a.setToolTip(tr("고른 파일만 고른 폴더에 풉니다."))
            a.triggered.connect(lambda _=False, z=zp, m=list(members_sel): QTimer.singleShot(
                0, lambda: self.zipUnpackRequested.emit(z, m, "pick")))
        a = menu.addAction(tr("여기에 풀기"))
        a.setToolTip(tr("zip 이 있는 폴더에 zip 이름으로 폴더를 만들어 모두 풉니다."))
        a.triggered.connect(lambda _=False, z=zp: QTimer.singleShot(0, lambda: self.zipUnpackRequested.emit(z, None, "here")))
        a = menu.addAction(tr("다른 폴더에 풀기"))
        a.setToolTip(tr("풀어 넣을 폴더를 고릅니다."))
        a.triggered.connect(lambda _=False, z=zp: QTimer.singleShot(0, lambda: self.zipUnpackRequested.emit(z, None, "pick")))

    def _zip_context_menu(self, item, pos) -> bool:
        """PDF 모드의 zip 줄·zip 안 줄 — 풀기 메뉴만(PDF 저장 묶음은 zip 에 뜻이 없다). 처리했으면 True."""
        mem = item.data(0, self.DATA_ZIP_MEMBER)
        zp = mem[0] if mem else item.data(0, self.DATA_FILE)
        if not mem and (self._photo_on() or not self._is_zip_path(zp)):
            return False
        from viewer.widgets.ctx_menu import CtxMenu
        menu = CtxMenu(self)
        menu.group("zip")
        sel = []
        if mem:
            sel = [it.data(0, self.DATA_ZIP_MEMBER)[1] for it in self.tree.selectedItems()
                   if it.data(0, self.DATA_ZIP_MEMBER) and it.data(0, self.DATA_ZIP_MEMBER)[0] == zp]
            if mem[1] not in sel:
                sel = [mem[1]]
        self._zip_menu_actions(menu, str(zp), sel)
        menu.group("file")
        a = menu.addAction(tr("파일 탐색기 열기"))
        a.triggered.connect(lambda _=False, z=str(zp): self._reveal_in_explorer(z))
        run_menu(menu, self.tree.viewport().mapToGlobal(pos))
        return True

    def set_video_on(self, on: bool) -> None:
        """261211-103(동영상 보기 SOT §4.1): 사진 모드 목록에 동영상도 — 바뀌었고 사진 모드면 지금 폴더를 같은 길로 다시 훑는다."""
        on = bool(on)
        if on == bool(self.__dict__.get("_video", True)):
            return
        self.__dict__["_video"] = on
        self._vfilter_show()
        if self._photo_on() and self._root_dir is not None:
            self.load_folder(self._root_dir)

    # ── 261211-103(동영상 보기 SOT §4.1·§4.8) P3: 목록 거름(모두·사진만·동영상만)·라이브 포토 묶기 ──
    def _vfilter(self) -> str:
        return self.__dict__.get("_vfilter_mode", "all")

    def _vfilter_show(self) -> None:
        c = self.__dict__.get("_vfilter_combo")
        if c is not None:
            c.setVisible(self._photo_on() and bool(self.__dict__.get("_video", True)))

    def set_video_filter(self, mode: str, reload: bool = True) -> None:
        """앱이 설정 값(`picture.video_filter`)을 넣는다 — 바뀌었고 사진 모드면 이미 훑은 목록을 다시 그린다(디스크를 다시 훑지 않는다)."""
        from viewer.video_io import FILTERS
        mode = mode if mode in FILTERS else "all"
        c = self.__dict__.get("_vfilter_combo")
        if c is not None and c.currentData() != mode:
            c.blockSignals(True)
            c.setCurrentIndex(max(0, c.findData(mode)))
            c.blockSignals(False)
        if mode == self._vfilter():
            return
        self.__dict__["_vfilter_mode"] = mode
        if reload and self._photo_on() and self._mode == "flat":
            self._render_flat()

    def _on_vfilter_combo(self) -> None:
        mode = self._vfilter_combo.currentData() or "all"
        self.set_video_filter(mode)
        self.videoFilterChanged.emit(mode)

    def _live_map(self) -> dict:
        return self.__dict__.get("_live") or {}

    def live_partner_of(self, path) -> str:
        """그 사진의 라이브 포토 짝 동영상(지금 목록에서 묶인 것) — 없으면 ''."""
        if not path:
            return ""
        from viewer.pathutil import norm_key
        lm = self.__dict__.get("_live_keys")
        if lm is None:
            lm = self.__dict__["_live_keys"] = {norm_key(k): v for k, v in self._live_map().items()}
        return lm.get(norm_key(str(path)), "")

    def live_partners(self, paths) -> list:
        """§4.8 짝 파일 작업 — 묶여 숨은 짝 동영상(늘 함께 — 사용자 결정 261215). 이미 든 것은 빼고."""
        from viewer.pathutil import norm_key
        have = {norm_key(str(p)) for p in paths or []}
        out = []
        for p in paths or []:
            q = self.live_partner_of(p)
            if q and norm_key(q) not in have and os.path.exists(q):
                have.add(norm_key(q))
                out.append(q)
        return out

    def set_photo_mode(self, on: bool) -> None:
        """사진 모드를 켜고 끈다 — 그림 파일만 보이고(확장자는 이름에서 빼고 형식 아이콘), 정렬에 '확장자 순'.
        지금 폴더를 같은 길(폴더 열기 3단, 응답성 SOT §4.1)로 다시 훑는다. 파일 모드 목록(PDF 여러 개)은 비운다."""
        on = bool(on)
        if on == self._photo_on():
            return
        self.__dict__["_photo"] = on
        self._vfilter_show()                        # 261211-103 P3(동영상 보기 SOT §4.1)
        c = self._sort_combo
        i = c.findData(self.SORT_EXT)
        if on and i < 0:
            c.blockSignals(True)
            c.addItem(tr("확장자 순"), self.SORT_EXT)
            c.blockSignals(False)
        elif not on and i >= 0:
            c.blockSignals(True)
            if c.currentIndex() == i:
                c.setCurrentIndex(c.findData(self.SORT_NAME))
            c.removeItem(i)
            c.blockSignals(False)
        if self._root_dir is not None:
            self.load_folder(self._root_dir)
        else:
            self._cancel_scan()
            self._cancel_fill()
            self.tree.clear()
            self._pdfs_flat = []
            self._set_count("")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root_dir: Optional[Path] = None
        self._count_text: str = ""                  # 261025-4: 'N개 PDF' 등 — 상태 표시줄 일반 칸(앱이 보인다)
        self._kt = lambda text, key: text           # 261017-1(디자인 SOT §2.9.2): 메뉴 오른쪽 단축키 칸(app 이 주입)
        self._edit_mode: bool = False               # v1.6.18
        self._split_on: bool = False                # 260618-25: 우클릭 1단/2단 라벨용
        self._pane_idx: int = 0                      # 260618-27: 0=상단(1창)/1=하단(2창)
        self._mode: str = "none"                    # v1.6.19: none|json|flat|single
        self._pdfs_flat: list = []                  # v1.6.19: 평탄 모드 파일 캐시
        # 260901-2: False=단일(평탄) / True=트리(폴더 그룹). **기본은 트리**(사용자 지정) —
        #   하위 폴더가 없으면 트리여도 평탄 목록과 같은 모양이라 기본값으로 안전하다.
        self._view_tree: bool = True
        # 261120-29·-30(책갈피창·저장 SOT §4.9.4): 보기 기준 폴더 — 폴더 모드로 연 폴더. [📄 파일] 로 가도 기억(_view_base_kept)
        self._view_base: Optional[Path] = None
        self._view_base_kept: bool = False
        self._single_file: Optional[Path] = None    # 260822: 파일 모드로 연 단일 PDF
        self._current_file_getter = None            # 260822: 앱이 현재 본문 파일 경로 제공
        self._dirty: bool = False                   # 260606-4: 편집 변경 여부
        self._reload_fn = None                       # 260611-9: 편집 취소 시 원본 재로드용
        # 260611-18(A4): 저장 버튼이 page_meta(숨김/회전/선긋기/이미지/하이퍼링크)도 저장
        self._meta_is_dirty = None                   # () -> bool
        self._meta_commit = None                     # () -> None (디스크 저장 + 썸네일 반영)
        self._peer_tree = None                       # 261211-246: 2단의 다른 책갈피창(앱이 넣는다)
        self._moved_out = None                       # 261211-246: (옛 경로) -> bool — 본문 파일이 목록 밖으로(앱이 넣는다, §4.7.24)
        self._leave_guard = None                     # 261211-214(§4.7.33): (폴더) -> bool — 목록을 다른 폴더로 바꾸기 전에(앱이 넣는다)
        self._flush_hook = None                      # 261211-216: () — 본문에서 쓰는 중인 칸 확정 `MainWindow._flush_inputs`(앱이 넣는다)
        self._page_edit_here = None                  # 261211-214(§4.7.33): (경로) — 옆 창에 보관한 쪽 편집이 있으면 그 창으로(앱이 넣는다)
        self._page_edit_dirty = None                 # 260821: () -> bool (썸네일 페이지 삭제/이동)
        self._page_edit_save = None                  # 260821: (src, bookmarks_raw) -> None (앱 재구성 저장)
        self._finalize_save = None                   # 260822: (src, produced) -> final_path (덮어쓰기/_edited)
        self._after_save = None                      # 261011-2(§4.7.16): (path, reopen=) -> bool — 다른 뷰어용 사본을 PDF 에
        self._is_save_as = lambda: False             # 261017-15(§4.7.13): 앱의 '다른 이름으로 저장' 깃발
        self._file_op = None                         # 261014-4(§4.7.14): (fn, label) -> 예외|None — 배경 파일 작업(앱의 `_file_op_bg`)
        # 260611-61: 네비게이션 합치기 — 선택 클릭이 click+currentChanged 로 2번 발화하는 것을
        #   1회로 합치고, 트리 선택 하이라이트가 먼저 그려진 뒤(지연) 이동/암호창이 뜨게 함.
        self._pending_nav = None
        self._nav_scheduled = False
        # 260611-59: 암호화/책갈피 표식을 배경(점진)으로 검사 — 시작·폴더로딩 지연 방지
        self._probe_queue: list = []
        self._probe_timer = QTimer(self)
        self._probe_timer.setInterval(self.PROBE_INTERVAL_MS)
        self._probe_timer.timeout.connect(self._probe_tick)
        # 260906-2: 표식 검사는 워커 스레드가 한다(큰 파일 1건이 메인을 멈추던 문제).
        self._probe_worker = None
        self._probe_pending: dict = {}
        self._probe_keep: list = []
        self._probe_token = 0        # 취소된 이전 검사의 결과가 새 트리에 섞이지 않게
        self._probe_total = 0        # 260906-4: 이번 묶음 진행 표시용
        self._probe_done = 0
        self.probe_provider = None   # 앱이 주입: (path,size,mtime) -> (enc,has_toc,auth)|None
        self.bizcard_import = None    # 261117-8(명함 SOT §5.10, D11): 앱이 주입 — (폴더) 명함 OCR 관리 창
        self.bizcard_add = None       # 261205-12·261207-32(명함 SOT §5.33): 앱이 주입 — (경로들, card) '주소록에 사진 추가'·card=True '새 명함 추가'
        self.bizcard_add_on = lambda: False   # 명함 모드(사용 체크 + 명함 폴더가 정해짐)일 때만 그 줄
        self.bizcard_on = lambda: True        # 261211-94(명함 SOT §5.27): 앱이 주입 — 사용 체크가 꺼지면 '명함 OCR 관리' 줄 없음
        self.bizcard_mail = None      # 261205-13(명함 SOT §5.34): 앱이 주입 — (경로들) '이메일 보내기'
        self.bizcard_mail_on = lambda: False  # 명함 모드이고 구글 계정이 연결됐을 때만
        self.photo_menu_fill = None   # 앱이 주입: (메뉴, 사진 경로들, 'tree', 책갈피창 줄) — 사진 세 메뉴 한 함수(사진 보기 SOT §4.20, 261107-2)
        self.view_only = None           # 앱이 주입: () -> True 면 보기만(섞은 2단의 아래 창, 사진 보기 SOT §4.47, 261116-19) — 우클릭·Del·이름 변경 막음
        self.view_only_menu = None      # 앱이 주입: (파일 경로|None, 전역 좌표) — 보기만일 때의 우클릭 메뉴('그 모드로 보기')
        self.free_runner = None         # 앱이 주입: ([경로]) -> {경로: (결과, 바이트)} — iCloud 사진 'PC 공간만 비우기' 를 배경에서(사진 보기 SOT §4.25.2, 261211-222)
        self.trash_runner = None        # 앱이 주입: ([경로]) -> {경로: None|예외} — 사진 휴지통 보내기를 배경·다시 시도로(사진 보기 SOT §4.25.1, 261117-4)
        self.xfer_quick = None          # 앱이 주입: (하위 메뉴, run(폴더)) -> bool — 폴더로 복사·이동 맨 위 즐겨찾기·최근 폴더(261112-18)
        self.xfer_done = None           # 앱이 주입: (대상 폴더) — 복사·이동이 되면 최근 폴더 맨 앞에(261112-18)
        self.xfer_open_offer = None     # 앱이 주입: (제목, 완료 글, [새 경로], 사진?) -> 물었으면 True — 새 창에서 열지 묻기(261201-33, §4.7.14)
        self.save_first_check = None    # 앱이 주입: (파일들) -> True 면 저장 전 쪽 편집이 있어 알렸다 — 저장 ▸ 사본 넷 앞(261107-21, 마스터 §4.7.13)
        self.pdf_backup_of = None       # 앱이 주입: (PDF) -> 처음 원본 백업 경로|None — '원본으로 되돌리기' 를 보일지(261107-29, 마스터 §4.7.5)
        self.probe_db_path = None    # 앱이 주입: 조사 결과를 적어 둘 인덱스 DB
        self._probe_paused = False   # 260906-5(응답성 SOT §4 ①): 인덱싱 중에는 조사를 멈춘다
        self._probe_scan_timer = QTimer(self)     # 260906-4: 보이는 행 걷기를 모아서 1회
        self._probe_scan_timer.setSingleShot(True)
        self._probe_scan_timer.setInterval(self.PROBE_SCAN_DELAY_MS)
        self._probe_scan_timer.timeout.connect(self._queue_visible_probes)
        self._in_visible_scan = False            # 재진입 방지(걷는 도중 신호가 다시 온다)
        # 261008-6(마스터 §4.7.3, 사용자 지시): '모두 펼치기' 상태 — 켜져 있는 동안 **보이는 파일**의
        #   책갈피를 펼친다. 목록 전체를 한꺼번에 읽으면 수 초~수십 초 선다(실측 157개 11.8초).
        self._expand_all_mode = False
        # 261114-3(§4.7.3, 사용자 지시): '모두 접기' 상태 — ↑↓ 로 접힌 파일 줄에 와도 펼치지 않는다(표지만 빠르게).
        #   Enter·마우스 누름·→ 때만 펼친다. '모두 펼치기' 를 고르면 꺼진다.
        self._collapse_all_mode = False
        self._expand_timer = QTimer(self)
        self._expand_timer.setSingleShot(True)
        self._expand_timer.setInterval(self.EXPAND_INTERVAL_MS)
        self._expand_timer.timeout.connect(self._apply_expand_mode)
        # 260906-1: 폴더 스캔(워커) 상태 — 늦게 오는 이전 폴더 결과는 토큰으로 거른다.
        self._scan_worker = None
        self._scan_token = 0
        self._scan_keep: list = []
        self._scan_after = None      # 스캔→채우기 완료 후 1회 실행
        self._scan_stats: dict = {}  # {경로: (크기, 수정시각)} — 정렬용(스캔 때 공짜로 얻음)
        # 260906-1: 트리 점진 채우기 상태
        self._fill_plan: list = []
        self._fill_pos = 0
        self._fill_folders: dict = {}
        self._fill_after = None      # 채우기 완료 후 1회 실행(선택 복원 등)
        # 261115-4(책갈피창·저장 SOT §4.7.24): 목록을 다시 만들어도 본문 파일 줄을 고른다 — 한 곳(_keep_rows/_restore_rows)
        self._shown_file_fn = None   # 앱: 이 책갈피창의 창 본문에 열린 파일
        self._row_keep = None        # (지킬 경로, 본문 파일인가, 줄 차례, 목록 출처)
        self._rows_filled: list = [] # 261211-215: 채우는 동안 넣은 (경로, 줄) 차례대로 — 다 차면 `file_rows` 의 기억이 된다
        self._mt_map: dict = {}      # 261211-215: 이번 그리기의 정렬 시각(경로 → 초) — 한 번만 구한다
        self._row_by_path: dict = {} # 261211-215: 채울 때 만든 표(normcase 경로 → 파일 줄) — `_row_at` 이 살아 있는지 본 뒤 쓴다
        self._order_shown: list = [] # 평탄 목록에 마지막으로 늘어놓은 차례(Path) — 없어진 파일의 '다음'
        self._fill_timer = QTimer(self)
        self._fill_timer.setInterval(self.FILL_INTERVAL_MS)
        self._fill_timer.timeout.connect(self._fill_tick)
        self._build_ui()

    def set_meta_hooks(self, is_dirty_fn, commit_fn):
        """260611-18(A4): app 이 page_meta 미저장 여부·커밋을 주입."""
        self._meta_is_dirty = is_dirty_fn
        self._meta_commit = commit_fn

    def set_page_edit_hooks(self, dirty_fn, save_fn, finalize_fn=None):
        """260821/260822: app 이 썸네일 페이지 편집 여부·재구성 저장·저장 목적지 배치를 주입."""
        self._page_edit_dirty = dirty_fn
        self._page_edit_save = save_fn
        self._finalize_save = finalize_fn

    def set_study_hooks(self, commit_fn, pending_fn=None, discard_fn=None):
        """261019-1(단어학습 SOT §14.21): [저장] 이 그 파일의 저장 안 한 OCR·단어장도 확정한다(앱이 주입).
        261019-6(사용자 지시 '편집모드에서 저장하는 것을 기준'): 편집 모드를 끌 때 그 파일의 저장 안 한 OCR·단어장도
        책갈피 고침과 **같은 확인 창**으로 묻는다 — `pending_fn(경로)`·`discard_fn(경로)`."""
        self._study_commit = commit_fn
        self._study_pending_fn = pending_fn
        self._study_discard_fn = discard_fn

    def set_ocr_layer_hook(self, fn):
        """261107-30(텍스트 창 SOT §5.4.1): [저장] 전에 그 파일의 앱 OCR 을 PDF 글자층에 넣을지 묻는다(앱이 주입).
        `fn(경로)` → `"cancel"` · `None`(넣지 않음) · 계획(`.tmp` 글자층을 넣은 임시 PDF, `.done(최종)`, `.discard()`)."""
        self._ocr_layer_fn = fn

    def _study_pending_path(self):
        """편집 대상 파일에 저장 안 한 OCR·단어장이 있으면 그 경로, 없으면 None."""
        fn = getattr(self, "_study_pending_fn", None)
        if not callable(fn):
            return None
        try:
            t = self._target_file_item()
            p = t.data(0, self.DATA_FILE) if t is not None else None
            return p if p and fn(str(p)) else None
        except Exception:
            return None

    def _commit_study(self, path) -> bool:
        fn = getattr(self, "_study_commit", None)
        try:
            return bool(fn(str(path))) if callable(fn) else False
        except Exception:
            return False

    def set_merge_allowed(self, allowed: bool):
        """260618-1: 현재 문서 권한에 따라 병합 메뉴 허용 여부(앱이 주입)."""
        self._merge_allowed = bool(allowed)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 0)       # 261025-4: 아래 0 — 아래 끝을 본문과 맞춘다(디자인 SOT §2.8.6)

        # v1.6.1 F4: 검색 입력창 + 즐겨찾기 추가 버튼
        from PyQt6.QtWidgets import QHBoxLayout, QPushButton
        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        from viewer.widgets.search_ghost import SearchGhost   # 261117-42(검색창 SOT §6.1): 찾은 글은 떠나면 흐리게
        SearchGhost(self.search_edit, instant=True)
        self.search_edit.setPlaceholderText(tr("목록 명칭 검색..."))
        self.search_edit.textChanged.connect(self._on_filter)
        search_row.addWidget(self.search_edit, 1)

        # 260623: 즐겨찾기 별 버튼 삭제 → 해시태그(#) 필터 버튼. (폴더 즐겨찾기는 우클릭 메뉴로)
        # 261120-69(검색 SOT §5.1 '공용 위젯 하나'): 명함찾기와 같은 `TagFilterMenu` — 이 창은 넘기는 값만
        from viewer.widgets.tag_filter_menu import TagFilterMenu
        self.btn_tag = QPushButton("#")
        self.btn_tag.setToolTip(tr("해시태그로 검색 — 등록된 태그 보기/선택"))
        self._tag_filter = TagFilterMenu(
            self.btn_tag, self.search_edit, lambda: self._list_tag_counts(),
            known=lambda: (self._tags.all_tags() if self._tags else []),
            clear_label=tr("검색 비우기"),
            empty_text=tr("(이 목록의 파일에 해시태그 없음 — 파일 우클릭 → 해시태그 편집)"),
            head=lambda: self._tag_busy_text(), tail=lambda _m: self._add_tag_tool_items(), parent=self)
        self._tag_menu = self._tag_filter.menu
        search_row.addWidget(self.btn_tag)
        layout.addLayout(search_row)

        try:
            from viewer.tag_store import TagStore
            self._tags = TagStore()
        except Exception:
            self._tags = None

        # 261011-4(디자인 SOT §2.8.5, 사용자 지시): 머리 배열 — 정렬 / 보기([파일][트리]) / 편집([편집][취소][저장]) /
        #   삭제([삭제][복사]) / 책갈피 조작([책갈피명 수정][◀▶▲▼]). 모든 줄은 흐르는 줄이고 **오른쪽 끝을 검색 줄에 맞춘다**
        #   (`FlowLayout(justify=True)` — 남는 폭을 늘어날 수 있는 단추에 나눈다). 좁으면 종전대로 아래 줄로 흐른다.
        #   흐르는 줄은 다른 위젯 안이 아니라 패널 레이아웃에 **바로** 둔다(§2.8.5 — 한 겹 안이면 바뀐 높이가 전해지지 않는다).
        from viewer.widgets.flow_layout import FlowLayout as _Flow
        from PyQt6.QtGui import QIcon
        from PyQt6.QtCore import QSize
        from viewer.resources_path import resource_path
        from viewer.widgets.icons import themed_icon as _ticon

        # ── 정렬 줄: 정렬: [콤보] [↻(보기 모드만)] ──
        self._sort_row_w = QWidget()
        sort_row = _Flow(self._sort_row_w, spacing=4, center=False, justify=True)
        sort_row.addWidget(QLabel(tr("정렬:")))
        self._sort_combo = QComboBox()
        for _k, _t in self.SORT_LABELS:                    # 보이는 글자 + 내부 키
            self._sort_combo.addItem(tr(_t), _k)
        self._sort_combo.setCurrentIndex(self._sort_combo.findData(self.SORT_MTIME))   # 초기 = 수정일순(내림차순)
        # 261009-14(디자인 SOT §2.8.4): 콤보 자신의 크기 계산(가장 긴 항목 + 화살표)을 최소 폭으로 — 남는 폭은 늘어난다
        self._sort_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._sort_combo.setMinimumWidth(self._sort_combo.sizeHint().width())
        self._sort_combo.currentIndexChanged.connect(lambda _i: self._on_sort_changed(""))
        self._sort_combo.activated.connect(lambda _i: self.__dict__.pop("_sort_back", None))   # 261211-193: 직접 고른 정렬은 남긴다
        sort_row.addWidget(self._sort_combo)
        # 260611-61: 새로고침(↻) — 외부에서 파일 추가 시 트리 갱신. 261011-4: 정렬 오른쪽(사용자 결정)
        #   261012-3(사용자 지시): 편집 모드에서도 보인다 — 저장 안 한 수정이 있으면 먼저 묻는다(refresh)
        self.btn_refresh = QPushButton()             # 261128-10(디자인 SOT §4.8 ①): 그린 ↻ — 그림은 _paint_icons
        self.btn_refresh.setFixedWidth(30)
        self.btn_refresh.setToolTip(tr("책갈피 새로고침 (외부에서 파일이 추가/변경된 경우)"))
        self.btn_refresh.clicked.connect(self.refresh)
        # 261201-1(디자인 SOT §2.9.2 '단추 툴팁의 키'): 같은 일을 하는 키를 툴팁 끝 키캡으로 — 앱 필터 한 곳(`key_hints`)
        from viewer.widgets import key_hints as _kh
        _kh.bind(self.btn_refresh, "refresh")       # Ctrl+R = 포커스 책갈피창의 이 단추
        sort_row.addWidget(self.btn_refresh)
        # 261211-103(동영상 보기 SOT §4.1, 사용자 결정 '정렬 줄 콤보') P3: 목록 거름 — 사진 모드에서 동영상을 켰을 때만 보인다
        self._vfilter_combo = QComboBox()
        self._vfilter_combo.setObjectName("videoFilterCombo")
        for _k, _t in (("all", tr("사진·동영상")), ("photo", tr("사진만")), ("video", tr("동영상만"))):
            self._vfilter_combo.addItem(_t, _k)
        self._vfilter_combo.setToolTip(tr("사진 모드 목록 거름 — '사진·동영상' 에서는 라이브 포토의 동영상을 사진 한 줄로 묶습니다"))
        self._vfilter_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self._vfilter_combo.currentIndexChanged.connect(lambda _i: self._on_vfilter_combo())
        self._vfilter_combo.setVisible(False)
        sort_row.addWidget(self._vfilter_combo)
        layout.addWidget(self._sort_row_w)

        # ── 보기 줄: [📄 파일 / 📁 폴더] [트리 / 단일] — 정렬·파일/폴더·트리/단일은 모두 보기 종류 ──
        self.btn_mode = QPushButton(tr("폴더"))       # 261128-10: 그림(파일·폴더 라인)은 _update_mode_button
        self.btn_mode.setToolTip(tr("파일 모드 ↔ 폴더 모드 전환\n"
                                 "· 파일 모드: 현재 파일만 표시\n"
                                 "· 폴더 모드: 그 폴더의 PDF 전체 표시"))
        self.btn_mode.clicked.connect(self._toggle_view_mode)
        # 260901-2: 단일/트리 보기 토글 — 라벨 = **현재 보기**(클릭마다 전환). 261011-4: 단추 하나(종전 보기 모드용·편집 모드용 둘)
        self.btn_view_mode_v = QPushButton(tr("트리") if self._view_tree else tr("단일"))
        self.btn_view_mode_v.setToolTip(
            tr("목록 보기: 단일 ↔ 트리 (클릭마다 전환)\n"
            "단일 = 하위 폴더 구분 없이 모든 PDF 를 한 위계로\n"
            "트리 = 폴더명 아래에 그 폴더의 파일을 묶어서"))
        self.btn_view_mode_v.setIconSize(QSize(16, 16))
        self.btn_view_mode_v.clicked.connect(self._toggle_tree_view)
        self.btn_view_mode = self.btn_view_mode_v           # 옛 이름(편집 1행 단추)도 같은 단추를 가리킨다
        self._update_view_mode_icon()
        self._view_row_w = QWidget()
        view_row = _Flow(self._view_row_w, spacing=3, center=False, justify=True)
        view_row.addWidget(self.btn_mode)
        view_row.addWidget(self.btn_view_mode_v)

        # ── 편집 줄: [편집] [취소] [저장] ──
        from viewer.widgets.icons import BTN_ICON_PX          # 디자인 SOT §4.6: 아이콘 위아래 여백(종전 18 은 단추에 꽉 찼다)
        self.btn_edit = _SlimButton(tr(" 편집"), None)
        self.btn_edit.setCheckable(True)
        self.btn_edit.setToolTip(tr("책갈피 편집 모드"))
        # 260611-9: 편집 아이콘 — 비선택=파란 연필, 선택(편집 중)=붉은 연필. 261128-10(디자인 SOT §4.8): 그린 라인 연필
        #   (파랑 = accent, 빨강 = tone "stop") — 종전 icon_edit_blue/red.png, 테마가 바뀌면 _paint_icons 가 다시
        self.btn_edit.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
        self._update_edit_icon()
        self.btn_edit.toggled.connect(self.set_edit_mode)
        self._edit_row_w = QWidget()
        edit_row = _Flow(self._edit_row_w, spacing=3, center=False, justify=True)
        edit_row.addWidget(self.btn_edit)
        # 260611-9: 편집 ↔ 저장 사이에 '취소'(저장 전 수정 되돌리기). 편집모드에서만 표시.
        self.btn_cancel = _SlimButton(tr(" 취소"), None)   # 그림 = 라인 ✕(261128-10, 종전 icon_cancel.png)
        self.btn_cancel.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
        self.btn_cancel.setToolTip(tr("편집 후 저장 전의 수정 사항을 모두 취소(되돌리기)"))
        self.btn_cancel.clicked.connect(self._op_cancel)
        self.btn_cancel.setVisible(False)
        edit_row.addWidget(self.btn_cancel)
        self.btn_save = _SlimButton(tr(" 저장"), None)     # 그림 = 파일 탭과 같은 파란 플로피(261128-10 §4.8 ③, 종전 이모지 💾)
        self.btn_save.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
        self.btn_save.setToolTip(tr("저장 — 책갈피·쪽 편집·회전·크롭은 원본 PDF 에, 꾸밈·하이퍼링크·태그는 다른 뷰어에서도 보이게 PDF 에 함께 넣습니다. 굽거나 크롭 바깥을 지우려면 '평탄화 사본'.") + " " + tr("하이라이트는 표준 주석으로, 그 밖의 꾸밈은 'PolyPDF' 레이어로 들어가 다른 프로그램에서도 보이지만 그 프로그램의 주석 도구로는 고치지 못합니다."))
        self.btn_save.clicked.connect(lambda: self._op_save())   # 261031-3: clicked(checked) 가 file_path 자리로 들어가지 않게(디자인 SOT §2.9)
        self.btn_save.setVisible(False)
        _kh.bind(self.btn_save, "save")             # Ctrl+S = 포커스 책갈피창 저장
        edit_row.addWidget(self.btn_save)
        self._edit_row = edit_row
        # 261011-4(디자인 SOT §2.8.5): [편집][취소][저장] 은 한 줄로 잇는다(`_SlimButton(…, None)`) — Qt 기본 권장 폭(약 75px)이면 좁은 패널(185)에서
        #   [편집][취소] / [저장] 으로 갈렸다. 권장 폭을 '아이콘 + 글자' 폭으로 알리고 남는 폭은 오른쪽 끝 맞춤이 나눈다
        self._apply_edit_row_stretch(False)
        # 260901-2: '다중/단일' 토글 폐지 — 선택은 **항상 다중 가능**(ExtendedSelection)으로 통일.
        self._multi_sel = True

        # ── 삭제 줄: [🗑️ 삭제] [📋 복사] — '⭐ 선택만' 은 Shift + 삭제로(마스터 §4.7.17, 261011-4) ──
        row2 = QWidget()
        r2 = _Flow(row2, spacing=3, center=False, justify=True)
        self.btn_delete = self._mk_btn(tr("삭제"),
                                       tr("선택 삭제 (책갈피=트리에서 제거 · 파일=휴지통)\n"
                                          "Shift 를 누른 채 누르거나 Shift+Del 이면: 책갈피만 골랐으면 그 책갈피만 남기고 그 파일의 나머지 책갈피 삭제, "
                                          "파일을 골랐으면 휴지통 없이 완전 삭제(확인 뒤 — 되돌릴 수 없음)"),   # 261211-114(§4.7.17.2) · -165 글 키 괄호 없앰(디자인 §2.9.2)
                                       self._op_delete)
        _kh.bind(self.btn_delete, fixed="Del")     # 책갈피창 Del = 이 단추(`_on_del_key` → `_op_delete`)
        r2.addWidget(self.btn_delete)
        self.btn_copy_to = self._mk_btn(tr("복사"), tr("선택 파일을 다른 폴더로 복사"), self._op_copy_to)
        r2.addWidget(self.btn_copy_to)               # 261128-10: 휴지통·복사 그림은 _paint_icons(종전 이모지 🗑️·📋)

        # ── 책갈피 조작 줄: [책갈피명 수정] [◀ ▶ ▲ ▼ 한 묶음] ──
        self.btn_edit_single = _SlimButton("", 28)       # 그림 = 라인 연필(261128-10, 종전 icon_bookmark_edit.png)
        self.btn_edit_single.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
        self.btn_edit_single.setToolTip(tr("책갈피명 수정 (단일 편집: 제목·페이지)"))
        self.btn_edit_single.clicked.connect(self._op_edit_single)
        _kh.bind(self.btn_edit_single, "rename_item")   # F2 = 같은 이름 변경 창(`_edit_item`)
        row1 = QWidget()
        r1 = _Flow(row1, spacing=3, center=False, justify=True)
        self.edit_ops = row1            # 편집 조작 줄 = edit_ops(편집 모드에서만 보인다)
        r1.addWidget(self.btn_edit_single)
        # 261010-9: ◀▶▲▼ 는 **한 묶음**(줄이 갈라지지 않게). 261011-4: 오른쪽 끝을 맞추려 늘어날 때는 네 단추가 나눠 늘어난다
        self._arrow_group = QWidget()
        self._arrow_group.setProperty("flow_weight", 4)
        _ag = QHBoxLayout(self._arrow_group)
        _ag.setContentsMargins(0, 0, 0, 0); _ag.setSpacing(2)
        #   261128-10(디자인 SOT §4.8 ②): 글리프 ◀▶▲▼ → 파란 꺾쇠 ‹ › ∧ ∨ (그림은 _paint_icons)
        self._arrow_btns = []
        for chev, tip, slot in (("chevron_left", tr("책갈피 내어쓰기 (상위로)"), self._op_outdent),
                                ("chevron_right", tr("책갈피 들여쓰기 (하위로)"), self._op_indent),
                                ("chevron_up", tr("책갈피 위로 이동 (같은 부모 안)"), self._op_move_up),
                                ("chevron_down", tr("책갈피 아래로 이동 (같은 부모 안)"), self._op_move_down)):
            b = _SlimButton("", 24)                      # 줌 단추와 같은 24
            b.setToolTip(tip); b.clicked.connect(slot)
            _ag.addWidget(b)
            self._arrow_btns.append((b, chev))
        r1.addWidget(self._arrow_group)
        self._paint_icons()

        self._edit_ops_row2 = row2
        self.edit_ops.setVisible(False)
        row2.setVisible(False)
        layout.addWidget(self._view_row_w)
        layout.addWidget(self._edit_row_w)
        layout.addWidget(row2)
        layout.addWidget(self.edit_ops)

        self.tree = _EditableTree()
        self._rows_cache = None                      # 261211-215: `file_rows` — 줄이 들고 나거나 파일이 바뀌면 버린다
        _m = self.tree.model()
        for _sg in (_m.rowsInserted, _m.rowsRemoved, _m.rowsMoved, _m.modelReset):
            _sg.connect(self._drop_rows_cache)
        _m.dataChanged.connect(self._rows_data_changed)
        self.tree.setHeaderHidden(True)
        # 260902-1(사용자 요청, 디자인 §2.8): 계층 들여쓰기 20→12px — 폴더>파일>책갈피 3단이
        #   쌓이면 좁은 패널에서 글자가 거의 안 보였다. 긴 이름은 '…' 로 자르지 않고 열 폭을
        #   내용에 맞춰 가로 스크롤로 끝까지 볼 수 있게(탐색기 관례).
        self.tree.setIndentation(self.TREE_INDENT)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.tree.header().setStretchLastSection(False)
        from PyQt6.QtWidgets import QHeaderView as _QHV
        self.tree.header().setSectionResizeMode(0, _QHV.ResizeMode.ResizeToContents)
        # 261115-12(응답성 SOT §4 ⑥): 줄 높이는 모두 같다(굵은 글꼴·같은 아이콘) — 줄마다 크기를 묻지 않게.
        #   열 폭(ResizeToContents)도 기본은 줄 1000개를 훑는다 — 보이는 줄만(파일 3061개 폴더에서 ↓·스크롤·모두 접기가 1~5초 섰다).
        self.tree.setUniformRowHeights(True)
        self.tree.header().setResizeContentsPrecision(0)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # 260901-2: 생성 시점부터 다중 선택 가능(종전엔 편집모드 전환 때 비로소 적용됐다).
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.itemActivated.connect(self._on_activated)
        self.tree.itemClicked.connect(self._on_activated)
        # 260611-60: 선택만 바뀌어도(키보드 ↑↓ 등) 해당 파일·페이지로 이동
        self.tree.currentItemChanged.connect(self._on_current_changed)
        # 261012-12(마스터 §4.7.18): 썸네일·스크린샷을 끌고 파일·책갈피 위에 머물면 그 파일을 본문·썸네일에 연다
        self._drag_hover_item = None
        self._drag_hover_timer = QTimer(self)
        self._drag_hover_timer.setSingleShot(True)
        self._drag_hover_timer.setInterval(self.DRAG_HOVER_MS)
        self._drag_hover_timer.timeout.connect(self._drag_hover_fire)
        self.tree.viewport().installEventFilter(self)
        self.tree.itemPressed.connect(lambda it, _c=0: self._bm_cache_unit(it))   # 261012-10: 누를 때도 기준
        # 260606-4: 더블클릭=편집 창, 우클릭=컨텍스트 메뉴, 드롭=변경됨 표시
        self.tree.itemDoubleClicked.connect(self._on_double_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.tree.dropped.connect(self._on_tree_dropped)
        self.tree.drop_allowed = self._drop_allowed          # 261116-3(§4.7.28): 책갈피는 그 파일 밖으로 못 놓는다
        self.tree.file_drag = self._start_file_drag          # 261117-3(§4.7.30): 보기 모드 파일 줄 → 파일 탐색기
        self.tree.internal_drag_ok = lambda: bool(self._edit_mode)
        self.tree.is_file_row = self._is_file_node
        self._fileDragDone.connect(self._on_file_drag_done)
        self._fileDragMoved.connect(self._on_file_drag_moved)
        self.tree.delPressed.connect(self._on_del_key)    # 260611-56: DEL=선택 삭제
        # 260618-27: 외부 PDF/폴더 드롭 → 이 책갈피창(=해당 메인 창)에 등록. 비편집 모드에서도
        #   외부 드롭은 받도록 acceptDrops 상시 ON(내부 재배치 드래그는 편집모드에서만).
        self.tree.setAcceptDrops(True)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)   # 261117-3(§4.7.30): 보기 모드 = 파일 끌어내기
        self.tree.setDragEnabled(True)
        self.tree.setDropIndicatorShown(False)
        self.tree.pathDropped.connect(self.pathDropped.emit)
        self.tree.pathsDropped.connect(self.pathsDropped.emit)
        # v1.6.2: 갈매기(▸) 펼침 시 PDF 내부 TOC lazy load
        self.tree.itemExpanded.connect(self._on_item_expanded)
        # 260906-1: 화면에 보이는 행만 표식 검사(응답성 SOT §4) — 스크롤·펼침·접힘마다 다시 걷되,
        #   ★ 신호에서 **바로 걷지 않고 한 번으로 모은다**(`_schedule_visible_probes`).
        #   260906-4(실측): 표식을 붙이면 행 모양이 바뀌고 → 스크롤바 `rangeChanged` 가 다시 와서
        #   같은 걷기를 부르는 **되먹임**이 생겼다. 휠 1회에 이 함수가 평균 7회 돌아
        #   스크롤이 굼떴다(휠 1건 24ms). rangeChanged 연결은 끊는다 — 행이 늘어나는 경우는
        #   채우기(`_fill_tick`)가 직접 부르므로 놓치지 않는다.
        self.tree.verticalScrollBar().valueChanged.connect(
            lambda _v: self._schedule_visible_probes())
        self.tree.itemExpanded.connect(lambda _it: self._schedule_visible_probes())
        self.tree.itemCollapsed.connect(lambda _it: self._schedule_visible_probes())
        # 261115-15(§4.7.3): 고른 줄이 접힌 줄 안으로 숨으면 보이는 조상을 고른다 — 다음 ↓ 가 맨 위로 튀지 않게
        self.tree.itemCollapsed.connect(lambda _it: self._lift_hidden_current())
        layout.addWidget(self.tree, 1)
        # 261025-4(디자인 SOT §2.8.6): 종전 트리 아래 글 줄(`info`)은 없앴다 — 개수·알림은 창 상태 표시줄.
        #   아래 여백도 0 이라야 트리 아래 끝이 썸네일·본문 아래 끝과 같다.

    # ---- 261025-4: 개수 글·알림 (상태 표시줄로 내보낸다) ----
    def count_text(self) -> str:
        return self._count_text

    def _set_count(self, text: str) -> None:
        self._count_text = text or ""
        self.countChanged.emit()

    def _notice(self, text: str, ms: Optional[int] = None) -> None:
        self.noticeRequested.emit(text, self.NOTICE_MS if ms is None else ms)

    def _progress(self, text: str) -> None:
        self.noticeRequested.emit(text, 0)

    def _progress_done(self) -> None:
        self.noticeRequested.emit("", 0)

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self.countChanged.emit()

    def _mk_btn(self, text: str, tip: str, slot) -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b

    def changeEvent(self, ev):
        """261011-4: 테마(팔레트)가 바뀌면 트리/단일 아이콘도 그 색으로 다시."""
        try:
            from PyQt6.QtCore import QEvent
            if ev.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange) and hasattr(self, "btn_view_mode_v"):
                self._update_view_mode_icon()
                if hasattr(self, "_arrow_btns"):
                    self._paint_icons()                  # 261128-10: 머리 단추 그림도 그 테마로
        except Exception:
            pass
        super().changeEvent(ev)

    def _update_view_mode_icon(self):
        """261011-4(디자인 SOT §2.8.5): 트리/단일 단추 아이콘 — 지금 보기를 나타낸다(라벨과 같다)."""
        try:
            from viewer.widgets.icons import themed_icon
            self.btn_view_mode_v.setIcon(themed_icon("view_tree" if self._view_tree else "view_single"))
        except Exception:
            pass

    def _update_edit_icon(self):
        """260611-9: 편집 비선택=파란 연필 / 선택(편집 중)=붉은 연필. 261128-10(디자인 SOT §4.8): 그린 라인 연필."""
        from viewer.widgets.icons import themed_icon, BTN_ICON_PX
        on = self.btn_edit.isChecked()
        self.btn_edit.setIcon(themed_icon("pencil", size=BTN_ICON_PX, dpr=2.0, accent=not on, tone="stop" if on else None))

    def _paint_icons(self):
        """261128-10(디자인 SOT §4.8): 머리 단추 그림 — 만들 때와 테마가 바뀔 때(changeEvent). 종전 이모지·글리프·PNG."""
        try:
            from viewer.widgets.icons import themed_icon, color_icon, BTN_ICON_PX
        except Exception:
            return
        ti = lambda n, **k: themed_icon(n, size=BTN_ICON_PX, dpr=2.0, **k)
        self.btn_refresh.setIcon(ti("refresh"))
        self._update_mode_button()
        self._update_edit_icon()
        self.btn_cancel.setIcon(ti("close"))
        self.btn_save.setIcon(color_icon("save", size=BTN_ICON_PX))
        self.btn_delete.setIcon(ti("trash"))
        self.btn_copy_to.setIcon(ti("copy"))
        self.btn_edit_single.setIcon(ti("pencil"))
        for b, chev in getattr(self, "_arrow_btns", ()):
            b.setIcon(ti(chev, accent=True))

    def _op_cancel(self):
        """260611-9: 편집 후 저장 전의 모든 수정 사항 취소(되돌리기). 편집모드는 유지."""
        if QMessageBox.question(
                self, tr("편집 취소"),
                tr("저장 전의 모든 수정 사항을 취소(되돌리기)할까요?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        ) != QMessageBox.StandardButton.Yes:
            return
        if self._dirty and self._reload_fn is not None:
            self._dirty = False          # 261211-227: 먼저 — 다시 그리기가 버린 고침을 되붙이지 않게
            try:
                self._reload_fn()        # 원본(디스크) 책갈피로 트리 재로드 → 편집 되돌림
            except Exception:
                pass
        self._dirty = False
        from viewer import doc_meta as _dm
        _dm.clear_pending()              # 261107-31(마스터 §4.12): 문서 정보 고침도 되돌린다
        from viewer import form_fill as _ff
        _ff.clear_pending()  # 261128-13(편집 꾸밈 SOT §4.6.14): 서식 체크박스도 되돌린다(열린 문서는 editCancelled 뒤 다시 연다)
        self._sync_selection_mode()
        self.editCancelled.emit()        # app: 숨김/회전/선긋기/하이퍼링크 스냅샷 복원
        self.bookmarksReverted.emit()

    # --- 로드 -------------------------------------------------------------

    def set_font_scale(self, s) -> None:
        """261021-5(입력 SOT §3.2): 목록 글자 배율(Ctrl++/−/0). 굵게 따로 잡은 폴더 행도 함께."""
        from PyQt6.QtGui import QFont
        from PyQt6.QtWidgets import QTreeWidgetItemIterator
        from viewer import view_scale
        if getattr(self, "_font_base_pt", None) is None:
            from PyQt6.QtGui import QFontInfo
            self._font_base_pt = self.tree.font().pointSizeF()
            if self._font_base_pt <= 0:                   # 픽셀로 잡힌 글꼴
                self._font_base_pt = QFontInfo(self.tree.font()).pointSizeF() or 9.0
        f = QFont(self.tree.font())
        f.setPointSizeF(self._font_base_pt * view_scale.clamp(s))
        self.tree.setFont(f)
        it = QTreeWidgetItemIterator(self.tree)
        while it.value() is not None:
            item = it.value()
            if item.data(0, self.DATA_IS_FOLDER):
                bf = QFont(f); bf.setBold(True); item.setFont(0, bf)
            it += 1

    def refresh(self):
        """260611-61: 현재 로드 소스를 다시 읽어 트리 갱신(외부에서 파일 추가/변경 시).
        261012-3(사용자 지시): 편집 모드에서도 된다 — 다시 읽으면 저장 안 한 책갈피 수정이 사라지므로
        수정이 있으면 [저장 후 새로고침] / [버리고 새로고침] / 취소 를 묻는다. 편집 모드는 그대로 둔다."""
        if self._edit_mode and self._dirty:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(tr("책갈피 새로고침"))
            box.setText(tr("저장하지 않은 책갈피 수정이 있습니다. 새로 고치면 다시 읽은 내용으로 바뀝니다."))
            b_save = box.addButton(tr("저장 후 새로고침"), QMessageBox.ButtonRole.AcceptRole)
            b_drop = box.addButton(tr("버리고 새로고침"), QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(b_save)
            run_modal(box)
            c = box.clickedButton()
            if c is b_save:
                if not self.save_edited():       # 저장하지 못했다 — 다시 읽지 않는다
                    return
            elif c is not b_drop:
                return
            else:
                self._dirty = False              # 261211-227: 버렸다 — 다시 그려도 되붙이지 않는다
                self.bookmarksReverted.emit()    # 261019-3(점검): 버린 고침을 따라간 다른 책갈피창도 되돌린다
        if callable(self._reload_fn):
            self._reload_fn()
            if self._edit_mode:
                self._dirty = False

    def load_folder(self, folder: str | Path) -> bool:
        """folder 안의 bookmarks.json 을 우선 사용. 없으면 PDF 파일 목록을 트리로.

        260906-1: PDF 목록 수집은 **예산(SCAN_BUDGET_MS) 안에 끝나면 즉시**, 넘기면
        워커 스레드로 넘기고 이 함수는 바로 반환한다 — 즉 큰 폴더에서는 반환 시점에
        트리가 비어 있을 수 있다. 목록에 의존하는 쪽은 `filesListed` 를 기다린다.
        """
        self._keep_rows()            # 261115-4(§4.7.24): 비우기 전에 지킬 줄
        self._sort_restore(folder)   # 261211-193: 세미나 폴더에서만 쓰던 이름 순을 되돌린다
        self._root_dir = Path(folder)
        self._view_base, self._view_base_kept = Path(folder), False   # 261120-29(§4.9.4)
        self._reload_fn = lambda f=Path(folder): self.load_folder(f)   # 260611-9: 취소 재로드
        self._cancel_scan()          # 260906-1: 이전 폴더 스캔 중단(결과 섞임 방지)
        self._cancel_fill()
        self._reset_probe_queue()
        self.tree.clear()
        self.__dict__["_bm_cache"] = {}     # 261012-10: 다시 읽으면 되돌리기 기준도 새로

        json_path = self._root_dir / "bookmarks.json"
        data = None
        if json_path.exists() and not self._photo_on():     # 사진 모드는 분할 산출물 목록을 쓰지 않는다
            try:
                data = read_bookmarks_json(json_path)
            except BookmarksJsonTooNew as e:   # 261115-20(§4.7.25): 새 분할기 형식 — 쓰지 않고 PDF 목록으로
                # 번역 문구 안의 앱 이름은 원문 글자로(branding.py 머리 규칙)
                self._notice(tr("이 폴더의 bookmarks.json 은 새 분할기로 만든 형식({v})이라 이 판에서 읽을 수 없습니다"
                                " — PDF 목록으로 보여 줍니다. PolyPinax 를 업데이트하세요.").format(v=e.version),
                             self.NOTICE_MS * 3)
            except Exception as e:
                self._set_count("")
                self._notice(tr('bookmarks.json 읽기 실패: {e}').format(e=e))
                return False
        if data is not None:
            self._mode = "json"          # v1.6.19
            self._pdfs_flat = []
            self._populate_from_json(data)
            self._set_count(
                f"{data.get('source_pdf', '')} · {data.get('total_pages', '?')}p"
            )
            self._update_mode_button()
            self._restore_rows()              # 261115-4(§4.7.24)
            self._queue_visible_probes()      # 260906-1: json 모드도 보이는 행부터 표식 검사
            return True

        # 폴더 안의 PDF 파일들을 평면 트리로
        self._mode = "flat"             # v1.6.19
        self._pdfs_flat = []
        self._update_mode_button()
        self._scan_pdfs()               # 260906-1: 예산 내면 즉시 렌더, 아니면 워커로
        return True

    # ----- 260906-1: 폴더 스캔 (응답성 SOT §4.1 '폴더 열기 3단 규칙') -------------
    def _scan_pdfs(self, after=None):
        """PDF 목록 수집 — 메인에서 예산만큼만 훑고, 남으면 워커에 넘긴다.

        보통 폴더는 예산 안에서 끝나 **종전과 똑같이** 그 자리에서 렌더된다.
        예산을 넘긴 큰 폴더만 비동기가 되므로, 작은 폴더의 동작·테스트는 그대로다.
        `after` 는 트리를 다 채운 뒤 1회 실행된다(선택 복원 등).
        """
        import time
        from viewer.pathutil import iter_pdfs
        self._scan_after = after
        # 예산은 **폴더를 하나 훑을 때마다** 확인한다(`should_cancel`). 찾은 PDF 수로 세면
        # 하위 폴더가 수만 개인데 PDF 는 몇 개뿐인 트리에서 확인 지점이 오지 않는다.
        deadline = time.monotonic() + self.SCAN_BUDGET_MS / 1000.0

        def _expired() -> bool:
            return time.monotonic() > deadline

        stats: dict = {}
        unknown: list = []      # 261106-23: 목차를 모르는 zip — 메인에서 열지 않고 배경 훑기로 넘긴다
        try:
            found = list(iter_pdfs(self._root_dir, should_cancel=_expired, stats=stats, exts=self._list_exts(),
                                   keep=self._list_keep(unknown)))
        except Exception:
            found = []
        if not _expired() and not unknown:
            self._pdfs_flat = found
            self._scan_stats = stats
            self._render_flat(after=after)
            return
        # 예산 초과 — 부분 결과는 버리고(중복·순서 뒤섞임 방지) 워커가 처음부터 다시 훑는다.
        self._pdfs_flat = []
        self._scan_stats = {}
        self._progress(tr("사진 찾는 중...") if self._photo_on() else tr("PDF 찾는 중..."))
        self._start_scan_worker(self._root_dir)

    def _start_scan_worker(self, folder: Path):
        from viewer.workers import FolderScanWorker, run_in_thread
        self._scan_token += 1
        token = self._scan_token
        w = FolderScanWorker(folder, exts=self._list_exts(), keep=self._list_keep())
        self._scan_worker = w
        w.batch.connect(lambda paths, st, t=token: self._on_scan_batch(t, paths, st))
        w.finished.connect(lambda done, t=token: self._on_scan_done(t, done))
        w.error.connect(lambda _e: None)
        run_in_thread(w, self._scan_keep)

    def _cancel_scan(self):
        """진행 중인 폴더 스캔 중단 + 토큰 증가(이미 큐에 든 신호까지 무시)."""
        self._scan_token += 1
        self._progress_done()             # 261025-4: 상태 표시줄의 'PDF 찾는 중' 을 지운다
        w, self._scan_worker = self._scan_worker, None
        if w is not None:
            try:
                w.request_cancel()
            except Exception:
                pass

    def _on_scan_batch(self, token: int, paths: list, stats: dict):
        # 워커 스레드에서 오는 신호 — 위젯이 이미 없어졌을 수 있다(앱 종료 중).
        try:
            if token != self._scan_token or self._mode != "flat":
                return
            self._pdfs_flat.extend(paths)
            self._scan_stats.update(stats)
            self._progress((tr('{n}장 찾는 중...') if self._photo_on() else tr('{n}개 PDF 찾는 중...')).format(n=len(self._pdfs_flat)))
        except RuntimeError:
            return

    def _on_scan_done(self, token: int, completed: bool):
        try:
            if token != self._scan_token or self._mode != "flat":
                return
            self._scan_worker = None
            self._progress_done()         # 261025-4: 진행 글을 지우면 개수 글이 다시 보인다
            if completed:
                self._render_flat(after=getattr(self, "_scan_after", None))
            self._scan_after = None
        except RuntimeError:
            return

    # ----- 260901-2: 행 종류 판별 · 파일 노드 순회 (★ 트리 보기 필수 계약) -----
    #   트리 보기에서 파일 노드는 폴더 그룹 행의 **자식**이 되므로, 종전 관용구
    #   `it.parent() is None and it.data(0, DATA_FILE)` 는 전부 거짓이 된다.
    #   새 코드는 반드시 아래 헬퍼를 쓴다(마스터 SOT §7.6).
    def _is_folder_node(self, it) -> bool:
        return bool(it is not None and it.data(0, self.DATA_IS_FOLDER))

    def _is_file_node(self, it) -> bool:
        """파일 노드 = DATA_FILE 이 있고, 폴더 행이 아니며, **부모가 파일/책갈피가 아닌** 행.

        260902-1(결함 수정): 책갈피(TOC) 자식도 DATA_FILE 을 갖는다(페이지 이동용). 종전
        판정이 그것을 파일로 오판해 '책갈피명 수정'이 파일명 수정으로 가고, 우클릭 메뉴가
        책갈피에 파일 메뉴를 띄웠다. 부모 조건이 종전 `parent() is None` 의 본뜻이다."""
        if it is None or not it.data(0, self.DATA_FILE) or it.data(0, self.DATA_IS_FOLDER):
            return False
        par = it.parent()
        return par is None or not par.data(0, self.DATA_FILE)

    def _iter_file_nodes(self):
        """보기 모드와 무관하게 트리의 모든 파일 노드를 트리 출현 순서로 순회.
        폴더 행·(JSON 모드의) 그룹 행처럼 DATA_FILE 이 없는 행은 안으로 내려간다."""
        for i in range(self.tree.topLevelItemCount()):
            yield from self._iter_folder_files(self.tree.topLevelItem(i), _self_ok=True)

    def _drop_rows_cache(self, *_a) -> None:
        self._rows_cache = None

    def _rows_data_changed(self, _a, _b, roles=()) -> None:
        if self._rows_cache is not None and (not roles or self.DATA_FILE in roles or self.DATA_IS_FOLDER in roles):
            self._rows_cache = None

    def file_rows(self) -> list:
        """[(경로, 파일 줄)] 모두, 보이는 차례 — `_iter_file_nodes` 와 같은 줄을 **바뀔 때까지 기억한다**(채우기가 끝나면 넣은 것 그대로).
        목록을 받은 쪽마다·사진을 넘길 때마다 수만 줄을 다시 훑지 않게(응답성 SOT §4 ⑥, 261211-215). 받은 목록은 고치지 않는다."""
        if self._rows_cache is None:
            F = self.DATA_FILE
            self._rows_cache = [(str(it.data(0, F) or ""), it) for it in self._iter_file_nodes()]
        return self._rows_cache

    def _iter_folder_files(self, node, _self_ok=False):
        """node 아래(또는 node 자신)의 파일 노드. 파일 노드 아래(책갈피)로는 내려가지 않는다."""
        if node.data(0, self.DATA_FILE):          # 파일/책갈피 — 그 아래는 책갈피뿐
            if _self_ok and self._is_file_node(node):
                yield node
            return
        # 261211-215(응답성 SOT §4 ⑥): 여기 아래는 부모가 파일이 아님을 이미 안다 — 줄마다 되묻지 않는다(1만 줄 0.25초 → 0.03초)
        F, D = self.DATA_FILE, self.DATA_IS_FOLDER
        for i in range(node.childCount()):
            ch = node.child(i)
            if ch is None:
                continue
            if ch.data(0, F):
                if not ch.data(0, D):
                    yield ch
            elif ch.childCount():
                yield from self._iter_folder_files(ch, _self_ok=True)

    def _file_node_of(self, it):
        """임의 행 → 소속 파일 노드(자기 자신 포함). 폴더 행이면 None."""
        cur = it
        while cur is not None:
            if self._is_file_node(cur):
                return cur
            if self._is_folder_node(cur):
                return None
            cur = cur.parent()
        return None

    def _reveal_in_explorer(self, path: str):
        """탐색기에서 그 파일이 든 폴더를 열고 파일을 고른다 (260910-8).

        `explorer /select,` 는 폴더를 열면서 그 파일을 짚어 준다 — 폴더만 여는 것보다
        어느 파일인지 바로 보인다. 실패하면 폴더만 연다.
        """
        import os
        import subprocess
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        p = str(path or "")
        if not p:
            return
        try:
            if os.path.exists(p):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
                return
        except Exception:
            pass
        d = os.path.dirname(p)
        if d and os.path.isdir(d):
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _open_folder_in_explorer(self, folder) -> None:
        """261014-1: 폴더 행의 '파일 탐색기 열기' — 그 폴더 자체를 연다."""
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        if folder and Path(folder).is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _file_path_of(self, it) -> str:
        """임의 행 → 그 행이 속한 **파일 경로**. 없으면 빈 문자열.

        260910-8: '파일 폴더 열기' 는 책갈피 행에서도 눌린다. 책갈피는 파일의 자식이라
        위로 올라가 파일 노드를 찾는다(`_file_node_of`).
        """
        node = self._file_node_of(it)
        if node is None:
            return ""
        try:
            return str(node.data(0, self.DATA_FILE) or "")
        except Exception:
            return ""

    def _add_ocr_layer_action(self, menu, files) -> bool:
        """'OCR 로 글자층 생성'(261016-1 개명, 옛 'OCR 글자층 넣기...' — 261107-2 'OCR 로' 띄어 씀·'…' 뗌) — 스캔 PDF 에 우리 OCR 로 보이지 않는 글자층(텍스트 창 SOT §5.5). 창은 메뉴가 닫힌 뒤에."""
        files = [f for f in (files or []) if f]
        if not files:
            return False
        a = menu.addAction(tr("OCR 로 글자층 생성") if len(files) == 1
                           else tr('OCR 로 글자층 생성 ({n}개 파일)').format(n=len(files)))
        a.setToolTip(tr("글자층이 없는 스캔 쪽을 OCR 로 읽어 보이지 않는 글자층을 원본 PDF 에 넣습니다 — "
                        "다른 프로그램에서도 검색·복사가 됩니다(처음 한 번 백업을 남깁니다)."))
        a.triggered.connect(lambda _=False, fs=list(files): QTimer.singleShot(
            0, lambda: self.ocrLayerFilesRequested.emit(fs)))
        return True

    def _selected_file_nodes(self) -> list:
        """선택된 파일 노드(트리 순서·중복 제거). 폴더 행을 골랐으면 그 아래 파일 전체."""
        out, seen = [], set()

        def add(node):
            p = node.data(0, self.DATA_FILE)
            if p and p not in seen:
                seen.add(p); out.append(node)

        for it in self.tree.selectedItems():
            if self._is_folder_node(it):
                for f in self._iter_folder_files(it):
                    add(f)
            else:
                f = self._file_node_of(it)
                if f is not None:
                    add(f)
        return out

    # ----- 렌더 -----------------------------------------------------------
    def is_tree_view(self) -> bool:
        """260901-2: True=트리(폴더 그룹) 보기 / False=단일(평탄) 보기."""
        return bool(self._view_tree)

    def set_tree_view(self, on: bool):
        """260901-2: 보기 모드 전환. 평탄 모드(bookmarks.json 없음)에서만 의미가 있다."""
        on = bool(on)
        if on == self._view_tree:
            return
        self._view_tree = on
        if getattr(self, "btn_view_mode_v", None) is not None:
            self.btn_view_mode_v.setText(tr("트리") if on else tr("단일"))
            self._update_view_mode_icon()
        if self._mode == "flat":
            # 261115-4(§4.7.24): 선택은 _render_flat 이 한 곳에서 되살린다(종전 after 로 다시 골라 본문을 다시 열었다)
            self._render_flat()

    def _toggle_tree_view(self):
        if self._mode != "flat":
            QMessageBox.information(
                self, tr("안내"),
                tr("단일/트리 보기는 폴더를 연 목록에서만 동작합니다.\n"
                "(bookmarks.json 이 있는 분할 폴더·단일 파일 보기는 그 구조를 그대로 유지합니다.)"))
            return
        self.set_tree_view(not self._view_tree)
        # 260901-3: **사용자가 직접 바꾼 경우에만** 알린다(프로그램적 set_tree_view 는 조용히)
        #   — 앱이 이 신호로 설정을 저장하고 반대편 트리에 반영하는데, set_tree_view 에서
        #     발신하면 반영이 다시 신호를 낳아 되먹임이 된다.
        self.viewListModeChanged.emit(self._view_tree)

    def _render_flat(self, after=None):
        """v1.6.19: 평탄 모드 렌더 — 현재 정렬 콤보 적용.
        260901-2: 트리 보기면 폴더 그룹으로 묶어 렌더.
        260906-1: 행 생성은 한 틱에 **FILL_SLICE_MS 만큼만** 나눠 넣는다(응답성 SOT §4) —
        파일이 수만 개면 위젯 생성만으로도 창이 멈춘다. 한 틱에 끝나면 종전과 같다.

        ★ 행이 **나중에** 생기므로, 다 그린 뒤 해야 하는 일(선택 복원 등)은 호출 직후가
        아니라 `after` 로 넘긴다. 검색어 재적용은 완료 시 자동으로 한다."""
        self._keep_rows()                         # 261115-4(§4.7.24): 비우기 전에 지킬 줄 — 되살리기는 _finish_fill
        self._reset_probe_queue()
        self._cancel_fill()
        self._fill_after = after
        self._row_by_path = {}
        self._rows_filled = []
        self._mt_map = {}
        self.tree.clear()
        self.__dict__["_bm_cache"] = {}     # 261012-10: 다시 읽으면 되돌리기 기준도 새로
        self.__dict__["_live"] = {}
        self.__dict__.pop("_live_keys", None)
        # 261211-215: 준비(정렬 → 거름 → 차례)도 단계 사이에 이벤트 루프로 돌아간다 — 다 합치면 사진 3만 장에서 1초였다.
        #   작은 목록은 여기서 모두 끝나고 첫 덩이까지 바로 들어간다(종전과 같다)
        self._fill_prep = self._prepare_fill()
        self._fill_tick()
        if self._fill_prep is not None or self._fill_plan:
            self._fill_timer.start()

    def _prepare_fill(self):
        """채울 계획 만들기 — 한 단계마다 `yield`(`_fill_tick` 이 `PREP_SLICE_MS` 를 넘겼으면 거기서 쉰다)."""
        pdfs = self._sorted_flat()
        yield
        if self._photo_on():                      # 261211-103(동영상 보기 SOT §4.1·§4.8) P3: 거름·라이브 포토 묶기(이름만 — 파일을 열지 않음)
            from viewer.video_io import group_live
            pdfs, self.__dict__["_live"] = group_live(pdfs, self._vfilter())
            yield
        # 260618-27: '(bookmarks.json 없음)' 표기 삭제 · 261106-5(§4.24.1): PDF 수에 zip 줄은 세지 않는다
        n_pdf = len(pdfs) if self._photo_on() else sum(1 for p in pdfs if not self._is_zip_path(p))
        self._set_count((tr('{n}장') if self._photo_on() else tr('{n}개 PDF')).format(n=n_pdf))
        self._fill_plan = self._build_fill_plan(pdfs)
        self._mt_map = {}
        self._order_shown = [p for _parts, p in self._fill_plan]   # 261115-4: 없어진 파일의 '다음' 을 찾을 차례
        self._fill_pos = 0
        self._fill_folders = {}

    def _build_fill_plan(self, pdfs: list) -> list:
        """260906-1: 넣을 순서를 **위젯 없이** 먼저 정한다 — [(rel_parts|None, pdf), ...].

        `None` 은 최상위 행. 배치 규칙은 종전 `_render_tree_grouped` 와 같다
        (디자인 §2.8: 폴더 그룹 먼저(이름 순) → 루트 직속 파일).
        """
        if not self._view_tree:
            return [(None, p) for p in pdfs]
        root = self._root_dir
        # 260906-1: 상대 경로는 **문자열 자르기**로 낸다. `Path.relative_to` 는 파일마다
        #   Path 를 새로 만들어, 파일 28,954개에서 이 루프만 0.8초가 걸렸다(실측).
        import os as _os
        rootstr = str(root) if root else ""
        if rootstr and not rootstr.endswith(_os.sep):
            rootstr += _os.sep
        rlen = len(rootstr)
        groups: dict = {}
        by_dir: dict = {}           # 261211-215: 폴더 글자 → 그 묶음 — 파일마다 부모 Path 를 만들지 않는다
        for pdf in pdfs:
            s = str(pdf)
            d = s[:s.rfind(_os.sep) + 1]
            lst = by_dir.get(d)
            if lst is None:
                if rootstr and d.startswith(rootstr):
                    parts = tuple(x for x in d[rlen:].split(_os.sep) if x)
                else:
                    parts = ()      # 루트 밖(방어) — 루트 직속으로
                lst = by_dir[d] = groups.setdefault(parts, [])
            lst.append(pdf)
        if self._sort_combo.currentData() == self.SORT_MTIME:
            return self._mtime_fill_plan(groups)
        plan: list = []
        for parts in sorted((k for k in groups if k), key=lambda t: [x.lower() for x in t]):
            for pdf in groups[parts]:
                plan.append((parts, pdf))
        for pdf in groups.get((), []):            # 루트 직속 파일은 폴더 그룹 아래에
            plan.append((None, pdf))
        return plan

    def _mtime_fill_plan(self, groups: dict) -> list:
        """261014-1(사용자 요청): 트리 보기 + '수정일 순' — 폴더를 위로 모으지 않고 **같은 층의
        폴더와 파일을 함께** 수정일 내림차순으로 늘어놓는다(폴더·파일·폴더 순도 가능).

        폴더의 수정일 = 그 아래(하위 폴더 포함) PDF 중 **가장 최근 수정일**. 폴더 자체의 mtime 은
        안의 파일을 고쳐도 바뀌지 않아(Windows) '최근에 손댄 폴더' 를 나타내지 못한다.
        값은 스캔 때 받은 `_scan_stats` 를 쓴다 — 디스크를 다시 읽지 않는다(응답성 SOT §4).
        폴더 행은 첫 자손 파일이 들어올 때 만들어지므로(`_fill_folder_item`), 깊이 우선으로
        내놓으면 각 층의 순서가 이 정렬 그대로 된다."""
        tree: dict = {"files": [], "dirs": {}}
        for parts, lst in groups.items():
            node = tree
            for x in parts:
                node = node["dirs"].setdefault(x, {"files": [], "dirs": {}})
            node["files"].extend(lst)

        def newest(node) -> float:
            m = max((mt[str(p)] for p in node["files"]), default=0.0)
            for sub in node["dirs"].values():
                m = max(m, newest(sub))
            node["m"] = m
            return m

        mt = self._mt_map                                # 정렬 때 구한 값(261211-215) — 파일마다 다시 묻지 않는다
        if not mt:
            mt = self._mtimes(p for lst in groups.values() for p in lst)
        newest(tree)
        plan: list = []

        def walk(node, parts: tuple):
            rows = [(mt[str(p)], 0, p) for p in node["files"]]
            rows += [(sub["m"], 1, name) for name, sub in node["dirs"].items()]
            rows.sort(key=lambda r: r[0], reverse=True)       # 안정 정렬 — 같은 시각이면 들어온 순
            for _m, is_dir, v in rows:
                if is_dir:
                    walk(node["dirs"][v], parts + (v,))
                else:
                    plan.append((parts or None, v))

        walk(tree, ())
        return plan

    def _fill_folder_item(self, parts: tuple) -> QTreeWidgetItem:
        """폴더 행을 만들거나 재사용(상위 폴더가 없으면 함께 생성)."""
        it = self._fill_folders.get(parts)
        if it is not None:
            return it
        root = self._root_dir
        it = QTreeWidgetItem([parts[-1]])
        self._style_folder_node(it, (root / Path(*parts)) if root else Path(*parts))
        if len(parts) == 1:
            self.tree.addTopLevelItem(it)
        else:
            self._fill_folder_item(parts[:-1]).addChild(it)
        it.setExpanded(True)
        self._fill_folders[parts] = it
        return it

    def _fill_tick(self):
        """계획의 다음 덩이를 트리에 넣는다. 다 넣으면 타이머를 멈추고 알린다."""
        import time
        t0 = time.monotonic()
        prep = self._fill_prep
        while prep is not None:
            try:
                next(prep)
            except StopIteration:
                self._fill_prep = prep = None
                if not self._fill_plan:           # 빈 폴더도 '다 채웠다'로 알린다
                    self._finish_fill()
                    return
            if time.monotonic() > t0 + self.PREP_SLICE_MS / 1000.0:
                return                            # 다음 단계·첫 덩이는 다음 틱에
        plan = self._fill_plan
        if not plan:
            self._fill_timer.stop()
            return
        deadline = time.monotonic() + self.FILL_SLICE_MS / 1000.0
        end = min(len(plan), self._fill_pos + self.FILL_CHUNK)
        pos = self._fill_pos
        self.tree.setUpdatesEnabled(False)
        try:
            while pos < end:
                parts, pdf = plan[pos]
                node = self._make_file_node(pdf)
                s = str(pdf)
                self._row_by_path[os.path.normcase(s)] = node
                self._rows_filled.append((s, node))
                if parts is None:
                    self.tree.addTopLevelItem(node)
                else:
                    self._fill_folder_item(parts).addChild(node)
                pos += 1
                # 시간 상한 확인은 16행마다(시계 호출 자체도 비용이다)
                if (pos & 0x0F) == 0 and time.monotonic() > deadline:
                    break
        finally:
            self.tree.setUpdatesEnabled(True)
        self._fill_pos = end = pos
        if end >= len(plan):
            self._finish_fill()
        else:
            self._queue_visible_probes()

    def _finish_fill(self):
        """채우기 완료 — 검색어 재적용 → 예약된 후처리 → 보이는 행 검사 → 알림."""
        self._fill_timer.stop()
        self._fill_plan = []
        self._fill_folders = {}
        self._rows_cache, self._rows_filled = self._rows_filled, []      # 261211-215: 방금 넣은 것이 곧 지금 목록
        # 채우는 동안 들어온 행에도 현재 검색어를 적용한다(빈 검색어면 전부 보임 = 기본).
        if (self.search_edit.text() or "").strip():
            self._on_filter(self.search_edit.text())
        self._restore_rows()                      # 261115-4(§4.7.24): 본문 파일 줄을 다시 고른다 — 따로 고를 것(after)은 그다음
        fn, self._fill_after = self._fill_after, None
        if fn is not None:
            try:
                fn()
            except Exception:
                pass
        self._queue_visible_probes()
        self.filesListed.emit()

    _fill_prep = None                             # 그리기 준비가 남아 있으면 그 생성기(`_prepare_fill`)

    def _cancel_fill(self):
        """진행 중인 점진 채우기 중단(트리를 다시 그리기 전에 반드시)."""
        self._fill_timer.stop()
        self._fill_prep = None
        self._fill_plan = []
        self._fill_pos = 0
        self._fill_folders = {}
        self._fill_after = None

    def _make_file_node(self, pdf: Path) -> QTreeWidgetItem:
        item = QTreeWidgetItem([pdf.stem])
        item.setData(0, self.DATA_FILE, str(pdf))
        item.setData(0, self.DATA_PAGE, 0)
        if self._photo_on():
            # 261104-2(사진 보기 SOT 4.8): 그림은 형식 아이콘(JPG·PNG·HEIC …) — 형식·테마마다 한 번만 그린 것을 다시 쓴다
            from viewer.widgets.icons import file_kind_icon
            if str(pdf) in self._live_map():       # 261211-103(동영상 보기 SOT §4.8) P3: 라이브 포토 — 형식 아이콘 LIVE
                item.setIcon(0, file_kind_icon("LIVE"))
                item.setToolTip(0, tr("라이브 포토 — 같은 이름의 동영상과 한 줄입니다. 본문에서 LIVE 단추나 Shift 로 움직임을 봅니다"))
            else:
                item.setIcon(0, file_kind_icon(pdf))
        elif self._is_zip_path(pdf):
            # 261106-5(사진 보기 SOT §4.24.1): PDF 모드의 zip 줄 — 형식 아이콘 ZIP, 펼치면 안의 PDF
            from viewer.widgets.icons import file_kind_icon
            item.setIcon(0, file_kind_icon(pdf))
            item.setToolTip(0, tr("펼치면 안의 PDF 가 보입니다(누르면 사본으로 엽니다) — 우클릭으로 풀기"))
            self._attach_toc_placeholder(item, pdf)
            return item
        else:
            item.setIcon(0, self._leaf_icon())          # 260902-5: 파일 표식
        self._decorate_file_node(item, pdf)
        return item

    def _style_folder_node(self, item: QTreeWidgetItem, folder: Path):
        """260901-2: 폴더 그룹 행 — 옅은 노랑 배경 + 굵게 + 폴더 아이콘(디자인 §2.5)."""
        from PyQt6.QtGui import QBrush, QColor, QFont
        item.setData(0, self.DATA_IS_FOLDER, True)
        item.setData(0, self.DATA_PAGE, None)
        item.setBackground(0, QBrush(QColor(self.FOLDER_ROW_BG)))
        item.setForeground(0, QBrush(QColor(self.FOLDER_ROW_FG)))
        f = QFont(self.tree.font()); f.setBold(True); item.setFont(0, f)   # 261021-5: 목록 글자 배율을 따른다
        try:
            from viewer.widgets.icons import themed_icon
            # 배경이 테마 무관 밝은 노랑 → 아이콘 전경도 라이트로 강제(디자인 §2.5 각주)
            item.setIcon(0, themed_icon("folder", dark=False))
        except Exception:
            pass
        item.setToolTip(0, str(folder))

    def _sorted_flat(self) -> list:
        mode = self._sort_combo.currentData() if hasattr(self, "_sort_combo") else self.SORT_BOOK
        lst = list(self._pdfs_flat)
        if mode == self.SORT_NAME or mode == self.SORT_BOOK:
            # JSON 없는 평탄 모드에서 '책갈피 순'은 의미가 없으므로 이름 순 폴백
            lst.sort(key=lambda p: p.stem.lower())
        elif mode == self.SORT_MTIME:
            mt = self._mt_map = self._mtimes(lst)
            lst.sort(key=lambda p: mt[str(p)], reverse=True)
        elif mode == self.SORT_SIZE:
            lst.sort(key=lambda p: self._sort_stat(p)[0], reverse=True)
        elif mode == self.SORT_EXT:
            # 같은 형식의 다른 확장자(.jpg·.jpeg)는 한 무리 — 형식 이름, 그 안은 이름 차례. 값은 이름에서(디스크를 다시 읽지 않는다)
            from viewer.widgets.icons import file_kind
            lst.sort(key=lambda p: ((file_kind(p) or p.suffix.upper()), p.stem.lower()))
        return lst

    def _mtimes(self, files) -> dict:
        """경로 → 정렬 시각 — `_sort_stat(p)[1]` 과 같은 값을 한 번에(261211-215: 1만 장에 정렬·폴더 시각·늘어놓기로 세 번 묻던 것)."""
        when = self.photo_sort_time if self._photo_on() else None
        stats, out = self._scan_stats, {}
        for p in files:
            s = str(p)
            t = when(s) if when is not None else None
            if not t:
                v = stats.get(s)
                t = v[1] if v is not None else _stat(p).st_mtime
            out[s] = t
        return out

    def _sort_stat(self, p) -> tuple:
        """정렬 키용 (크기, 수정시각). 260906-1: 스캔할 때 `os.scandir` 가 이미 준 값을 쓴다.

        여기서 `Path.stat()` 을 다시 부르면 **파일 수만큼** 디스크를 때린다 — 실측
        외장 SSD 의 PDF 28,954개 수정일 정렬에 12.5초가 걸렸고 그동안 창이 멈췄다."""
        v = self._scan_stats.get(str(p))
        if v is None:
            st = _stat(p)
            v = (st.st_size, st.st_mtime)
        # 261104-12(사진 보기 SOT §4.37): 사진 모드의 '수정일 순' 은 이름 앞 날짜와 **같은 값**(촬영 시각, 없으면 파일 시각)으로
        when = self.photo_sort_time                 # 261201-6: 클래스 기본값 — getattr 실패 찾기를 하지 않는다
        if when is not None and self._photo_on():
            t = when(str(p))
            if t:
                return (v[0], t)
        return v

    def _on_sort_changed(self, _text: str):
        """정렬 콤보 변경 — 평탄 모드에서만 재렌더."""
        if self._mode == "flat":
            self._render_flat()
        # json/single 모드는 무시 (JSON 순서/단일 파일 유지)

    # ----- 260822: 파일/폴더 모드 -----
    def set_current_file_getter(self, fn):
        """앱이 현재 본문 파일 경로를 제공(폴더→파일 전환 시 대상 파일)."""
        self._current_file_getter = fn

    def _is_file_mode(self) -> bool:
        return self._mode == "single"

    def view_base(self):
        """261120-29(§4.9.4): 보기 기준 폴더 — 창 제목이 `<기준> ▸ <하위 경로>` 로 가른다. 없으면 지금 목록의 폴더."""
        if self._root_dir is None:                   # 목록을 비웠다(사진 모드 전환 등 — 남은 기준을 쓰지 않는다)
            return None
        return self._view_base or self._root_dir

    def _update_mode_button(self):
        """모드 버튼 라벨을 현재 모드에 맞게 — 파일 모드면 '폴더 모드로', 폴더면 '파일 모드로'."""
        if not hasattr(self, "btn_mode"):
            return
        from viewer.widgets.icons import themed_icon   # 261128-10(디자인 SOT §4.8 ①): 라인 파일·폴더 그림(종전 이모지 📄·📁)
        if self._is_file_mode():
            self.btn_mode.setText(tr("파일"))   # 현재=파일, 클릭 시 폴더로
            self.btn_mode.setIcon(themed_icon("file"))
        else:
            self.btn_mode.setText(tr("폴더"))   # 현재=폴더, 클릭 시 파일로
            self.btn_mode.setIcon(themed_icon("folder"))

    def _current_selected_file(self):
        """트리에서 선택된 최상위 파일(없으면 앱 제공 현재 파일)."""
        it = self.tree.currentItem()
        while it is not None and not it.data(0, self.DATA_FILE):
            it = it.parent()
        if it is not None and it.data(0, self.DATA_FILE):
            return Path(it.data(0, self.DATA_FILE))
        if callable(self._current_file_getter):
            try:
                f = self._current_file_getter()
                if f and str(f).lower().endswith(".pdf"):
                    return Path(f)
            except Exception:
                pass
        return None

    def _toggle_view_mode(self):
        """파일 모드 ↔ 폴더 모드 전환."""
        if self._is_file_mode():
            # 파일 → 폴더: 현재 파일이 있는 폴더의 PDF 전체 표시, 그 파일 선택
            # 260915-5(§4.9.1, 사용자 지시): **지금 선택된 파일**의 폴더로 연다 — 선택이 없으면 본문 파일,
            #   그것도 없으면 파일 모드로 연 파일. (종전은 파일 모드로 연 파일이 먼저였다.)
            f = self._current_selected_file() or self._single_file
            folder = (f.parent if f else self._root_dir)
            # 261120-30(§4.9.4, 사용자 지시): 폴더 모드에서 온 파일 모드면 **보기 기준 폴더**로 돌아간다 — 종전에는
            #   그 파일의 폴더(하위 폴더)로 열려 기준이 거기 고정됐다
            base = self._view_base
            if self._view_base_kept and base is not None and Path(base).is_dir() and (f is None or _path_in(f, base)):
                folder = base
            if not folder or not Path(folder).exists():
                self._notice(tr("폴더를 찾을 수 없습니다."))
                return
            if self._leave_guard is not None and not self._leave_guard(str(folder)):
                return                        # 261211-214(§4.7.33): 저장 안 한 편집 — 계속 편집
            self.load_folder(folder)
            if f:
                self._select_top_file(f)
            self.viewModeChanged.emit(True, str(folder))
        else:
            # 폴더 → 파일: 선택(또는 현재 본문) 파일만 표시
            f = self._current_selected_file()
            if not f or not f.exists():
                self._notice(tr("파일 모드로 볼 파일을 먼저 선택하세요."))
                return
            if self._leave_guard is not None and not self._leave_guard(str(f.parent)):
                return                        # 261211-214(§4.7.33)
            self.load_single_pdf(f, keep_base=True)     # 261120-30: 보기 기준 폴더를 기억
            self.viewModeChanged.emit(False, str(f))

    def _select_top_file(self, path):
        """최상위 파일 노드 중 path 를 선택·스크롤.
        260628: 비교 키를 표준 `pathutil.norm_key` 로 통일(app·검색결과와 동일 키; SOT §7.0).
        구 `Path.resolve().lower()` 는 파일시스템을 타서 느리고 없는 파일에서 예외."""
        from viewer.pathutil import norm_key
        key = norm_key(path)
        for it in self._iter_file_nodes():          # 260901-2: 트리 보기 포함
            d = it.data(0, self.DATA_FILE)
            try:
                if d and norm_key(d) == key:
                    par = it.parent()                  # 폴더 그룹 안이면 펼쳐서 보이게
                    while par is not None:
                        par.setExpanded(True); par = par.parent()
                    self.tree.setCurrentItem(it)
                    self.tree.scrollToItem(it)
                    return
            except Exception:
                pass

    # ----- 261115-4(책갈피창·저장 SOT §4.7.24): 목록을 다시 만든 뒤 선택 되살리기 — 한 곳 -----
    def set_shown_file_getter(self, fn):
        """앱이 이 책갈피창의 창(`_pane_idx`) 본문에 열린 파일을 알려 준다."""
        self._shown_file_fn = fn

    def _shown_file(self) -> str:
        fn = self._shown_file_fn
        if not callable(fn):
            return ""
        try:
            return str(fn() or "")
        except Exception:
            return ""

    def _list_source(self) -> tuple:
        """'같은 목록을 다시 읽었나' 를 가르는 열쇠 — 폴더(파일 모드는 모드만)·사진 모드."""
        from viewer.pathutil import norm_key
        mode = getattr(self, "_mode", "")
        root = norm_key(self._root_dir) if (mode != "single" and self._root_dir) else ""
        return (mode, root, bool(self._photo_on()))

    def _keep_rows(self) -> None:
        self._keep_shown()
        self._hold_edits()

    def _keep_shown(self) -> None:
        """목록을 비우기 **전에** — 지킬 파일과 지금 줄 차례를 떠 둔다. 지킬 파일은 그 창 본문에 열린 파일,
        본문이 비었으면(이동·이름 변경이 핸들을 풀었다 등) 고른 줄의 파일 — 이것은 **없어졌을 때 다음 파일**에만 쓴다
        (있으면 되살리지 않는다 — 폴더 열기가 먼저 본문을 닫은 때 고른 줄만 되살리면 '본문 = 고른 줄' 이 깨진다).
        비운(채우는 중인) 목록을 다시 비우면(폴더 열기 → 채우기) 앞에 떠 둔 것을 그대로 쓴다.
        큰 목록에서도 가볍게 — 평탄 목록은 늘어놓은 차례(Path)를 그대로 들고, 비교 키는 없어졌을 때만 만든다."""
        try:
            if self._row_keep is not None and (self.tree.topLevelItemCount() == 0 or self._fill_plan):
                return
            path = self._shown_file()
            shown = bool(path)
            if not shown:
                it = self.tree.currentItem()
                node = self._file_node_of(it) if it is not None else None
                path = str(node.data(0, self.DATA_FILE) or "") if node is not None else ""
            if not path:
                self._row_keep = None
                return
            if self._mode == "flat" and self._order_shown and not self._fill_plan:
                order = list(self._order_shown)
            else:
                order = [it.data(0, self.DATA_FILE) for it in self._iter_file_nodes()]
            self._row_keep = (path, shown, order, self._list_source())
        except RuntimeError:
            self._row_keep = None

    def _row_at(self, path):
        """채울 때 만든 표에서 그 파일 줄(261211-215) — 지워졌거나(목록 다시 그림·줄 빼기) 경로가 바뀐 줄이면 None."""
        it = self._row_by_path.get(os.path.normcase(str(path)))
        if it is None:
            return None
        try:
            if it.treeWidget() is self.tree and os.path.normcase(str(it.data(0, self.DATA_FILE) or "")) == os.path.normcase(str(path)):
                return it
        except RuntimeError:
            pass
        return None

    def _find_file_row(self, path):
        """파일 줄을 경로로 — 채울 때 만든 표를 먼저, 없으면 훑는다(이름 끝을 먼저 견줘 큰 목록에서도 가볍다)."""
        from viewer.pathutil import norm_key
        import os as _os
        key = norm_key(path)
        hit = self._row_at(key)
        if hit is not None:
            return hit
        tail = _os.path.basename(str(path)).lower()
        n = len(tail)
        for it in self._iter_file_nodes():
            d = it.data(0, self.DATA_FILE)
            if d and d[-n:].lower() == tail and norm_key(d) == key:
                return it
        return None

    def _restore_rows(self) -> None:
        """목록이 **다 찬 뒤** — 떠 둔 본문 파일 줄을 고른다(신호 막음 — 본문은 이미 그 파일, 다시 열지 않는다).
        없어졌으면 같은 목록을 다시 읽은 때만 원래 차례의 다음(마지막이면 이전) 파일을 고르고, 누른 것과 같은 길로 연다."""
        self._put_held_edits()
        keep, self._row_keep = self._row_keep, None
        if not keep:
            return
        path, shown, order, src = keep
        try:
            target = self._find_file_row(path)
            nav = False
            if target is not None and not shown:
                return                                   # 본문이 빈 채 고른 줄은 그대로 — 앱이 고를 몫
            if target is None:
                if src != self._list_source():
                    return                               # 다른 폴더·파일을 열었다 — 앱이 고른 것이 이긴다
                from viewer.pathutil import norm_key
                k = norm_key(path)
                flat = self._mode == "flat" and bool(self._row_by_path)      # 261211-215: 방금 채운 표가 곧 '지금 줄' — 다시 훑지 않는다
                kf = os.path.normcase if flat else norm_key
                keys = [kf(str(p)) for p in order]       # 없어졌을 때만 만든다
                if k not in keys:
                    return                               # 원래 목록에 없던 파일 — 고를 '다음' 이 없다
                i = keys.index(k)
                now = {}
                if not flat:
                    for it in self._iter_file_nodes():
                        d = it.data(0, self.DATA_FILE)
                        if d:
                            now.setdefault(norm_key(d), it)
                for ck in keys[i + 1:] + keys[:i][::-1]:
                    target = self._row_at(ck) if flat else now.get(ck)
                    if target is not None:
                        break
                if target is None:
                    return
                nav = True                               # 없어졌다 — 다음 파일을 누른 것과 같은 길로 연다(본문 = 고른 줄)
            self._pick_row(target)
            if nav:
                self._emit_nav(target.data(0, self.DATA_FILE), 0)
        except RuntimeError:
            return

    def _pick_row(self, target) -> None:
        """그 파일 줄을 **신호를 막고** 고르고 보이게 — 본문은 이미 그 파일(다시 열지 않는다). §4.7.24·§4.7.26 의 한 고르기."""
        par = target.parent()
        while par is not None:                           # 폴더 줄만 펼친다 — 파일 줄은 그대로(§4.7.3 모두 접기)
            par.setExpanded(True)
            par = par.parent()
        self.tree.blockSignals(True)
        try:
            self.tree.clearSelection()
            self.tree.setCurrentItem(target)
            target.setSelected(True)
        finally:
            self.tree.blockSignals(False)
        self.tree.scrollToItem(target)

    # ----- 261115-27(책갈피창·저장 SOT §4.7.26, 사용자 결정 '컷 목록으로 바꿈'): 스크린샷 컷 목록 -----
    def in_shot_list(self) -> bool:
        """지금 목록이 컷 목록인가 — 들어간 뒤 다른 것을 열면(그 길이 `_reload_fn` 을 바꾼다) 아니다."""
        fn = self.__dict__.get("_shot_reload")
        return fn is not None and self._reload_fn is fn

    def show_shot_list(self, paths, current=None) -> bool:
        """컷 목록(파일 모드, 받은 차례 = 스트립 순서)으로 바꾸고 current 줄을 고르기만 한다.
        같은 목록이면 다시 만들지 않고 줄만 옮긴다. 저장 안 한 편집이 있으면 바꾸지 않는다. 컷이 없으면 원래 목록으로."""
        files = []
        for x in paths or []:
            if x and Path(x).exists() and str(Path(x)) not in files:
                files.append(str(Path(x)))
        if not files:
            self.leave_shot_list()
            return False
        if not self.in_shot_list():
            if getattr(self, "_dirty", False):
                return False
            self._shot_prev = self._reload_fn            # 들어가기 전 목록 — 돌아갈 때 이것을 다시 읽는다
        if not (self.in_shot_list() and self.__dict__.get("_shot_files") == files):
            self._build_shot_list(files)
        if current:
            it = self._find_file_row(current)
            if it is not None:
                self._pick_row(it)
        return True

    def _build_shot_list(self, files) -> None:
        self._row_keep = None                            # §4.7.24 되살리기는 쓰지 않는다 — 보던 폴더의 '다음 파일' 을 열지 않게
        self._cancel_scan()
        self._cancel_fill()
        self._reset_probe_queue()
        self._root_dir = Path(files[0]).parent
        self._view_base, self._view_base_kept = self._root_dir, False   # 261120-29(§4.9.4)
        self._single_file = Path(files[0])
        self._file_list = [Path(f) for f in files]
        self._mode = "single"
        self._pdfs_flat = []
        self._shot_files = list(files)
        self._shot_reload = lambda: self.show_shot_list(self.__dict__.get("_shot_files") or [])
        self._reload_fn = self._shot_reload
        self.tree.clear()
        self.__dict__["_bm_cache"] = {}
        for f in files:
            p = Path(f)
            item = QTreeWidgetItem([p.stem])
            item.setData(0, self.DATA_FILE, str(p))
            item.setData(0, self.DATA_PAGE, 0)
            item.setToolTip(0, str(p))
            self.tree.addTopLevelItem(item)
        self._set_count(tr('캡처 {n}개').format(n=len(files)))
        self._update_mode_button()

    def leave_shot_list(self) -> None:
        """컷 목록이면 들어가기 전 목록을 다시 읽는다(폴더면 load_folder — §4.7.24 가 본문 파일 줄을 고른다)."""
        if not self.in_shot_list():
            return
        prev = self.__dict__.get("_shot_prev")
        self._shot_reload = None
        self._shot_prev = None
        if callable(prev):
            prev()
        else:
            self._reload_fn = None
            self.tree.clear()
            self._set_count("")

    def load_single_pdf(self, pdf_path: str | Path, keep_base: bool = False) -> bool:
        """v1.6.11 I1/I2: 단일 PDF 한 개만 트리에 표시 (내부 TOC lazy load).
        261120-30(§4.9.4): `keep_base` — 폴더 모드에서 [📄 파일] 로 온 것이면 보기 기준 폴더를 기억한다(그 안의 파일일 때만)."""
        p = Path(pdf_path)
        self._keep_rows()                # 261115-4(§4.7.24)
        self._root_dir = p.parent
        keep = bool(keep_base) and self._view_base is not None and _path_in(p, self._view_base)
        self._view_base, self._view_base_kept = (self._view_base, True) if keep else (p.parent, False)
        self._single_file = p            # 260822: 파일 모드 → 폴더 모드 전환 기준
        self._file_list = [p]            # 261008-1: 이전 여러 파일 목록이 남지 않게(§4.7.14)
        self._reload_fn = lambda pp=p, kb=keep: self.load_single_pdf(pp, keep_base=kb)   # 260611-9: 취소 재로드
        self._mode = "single"            # v1.6.19
        self._pdfs_flat = []
        # 260915-3: 폴더 목록을 채우던 중이면 먼저 멈춘다 — 안 멈추면 다음 채우기 틱이 지운 행에
        #   붙이다 RuntimeError 로 앱이 죽었다(실측: 시작 때 복원한 폴더를 채우는 중 PDF 인자로 열기).
        self._cancel_scan()
        self._cancel_fill()
        self._reset_probe_queue()
        self.tree.clear()
        self.__dict__["_bm_cache"] = {}     # 261012-10: 다시 읽으면 되돌리기 기준도 새로
        if not p.exists():
            self._set_count("")
            self._notice(tr('파일 없음: {name}').format(name=p.name))
            return False
        item = QTreeWidgetItem([p.stem])      # .pdf 제거 (M2)
        item.setData(0, self.DATA_FILE, str(p))
        item.setData(0, self.DATA_PAGE, 0)
        self._decorate_file_node(item, p)      # 암호화 표식 + 책갈피 있으면 ▸
        self.tree.addTopLevelItem(item)
        item.setExpanded(False)
        self._set_count(tr('{name} (단일 파일)').format(name=p.name))
        self._update_mode_button()
        # 260906-1: 파일 1개뿐이라 표식(암호화·책갈피 ▸)을 바로 확정한다.
        # 261108-17(응답성 SOT §4.9): 단 메인에서 열지 않는다 — 처음 보는 파일은 백신 검사 동안 1초 넘게 섰다. 배경에서 그 하나만.
        self._probe_one_bg(item)
        self._restore_rows()             # 261115-4(§4.7.24)
        return True

    def load_pdf_files(self, paths) -> list:
        """260915-3(마스터 §4.9): **파일 모드**로 여러 PDF 를 한 목록에 — 받은 순서, 중복·없는 파일 제외.

        하나뿐이면 `load_single_pdf` 와 같다. 표식 검사는 보이는 행부터(파일이 많을 수 있다).
        '폴더 모드로' 전환은 **고른 파일**의 폴더로 간다(`_toggle_view_mode`). 표시한 경로 목록을 돌려준다."""
        from viewer.pathutil import norm_key
        seen, files = set(), []
        for x in paths or []:
            p = Path(x)
            k = norm_key(str(p))
            if k in seen or not p.exists() or p.suffix.lower() != ".pdf":
                continue
            seen.add(k)
            files.append(p)
        # 260915-5(§4.9.1, 사용자 지시): **파일명 순** — 폴더 모드 '이름 순'(`_sorted_flat`)과 같은 키.
        #   탐색기 다중 열기는 실행 순서가 정해져 있지 않아 받은 순서로 두면 매번 달랐다.
        files.sort(key=lambda q: (q.stem.lower(), str(q).lower()))
        if len(files) <= 1:
            if files:
                self.load_single_pdf(files[0])
            return [str(f) for f in files]
        self._keep_rows()                # 261115-4(§4.7.24)
        self._root_dir = files[0].parent
        self._view_base, self._view_base_kept = self._root_dir, False   # 261120-29(§4.9.4)
        self._single_file = files[0]
        self._file_list = list(files)
        self._reload_fn = lambda fs=tuple(files): self.load_pdf_files(fs)
        self._mode = "single"
        self._pdfs_flat = []
        self._cancel_scan()              # load_single_pdf 와 같은 이유
        self._cancel_fill()
        self._reset_probe_queue()
        self.tree.clear()
        self.__dict__["_bm_cache"] = {}     # 261012-10: 다시 읽으면 되돌리기 기준도 새로
        for p in files:
            item = QTreeWidgetItem([p.stem])
            item.setData(0, self.DATA_FILE, str(p))
            item.setData(0, self.DATA_PAGE, 0)
            item.setToolTip(0, str(p))
            self._decorate_file_node(item, p)
            self.tree.addTopLevelItem(item)
        self._set_count(tr('{n}개 파일 (파일 모드)').format(n=len(files)))
        self._update_mode_button()
        self._queue_visible_probes()
        self._restore_rows()             # 261115-4(§4.7.24)
        return [str(f) for f in files]

    def add_pdf_files(self, paths) -> list:
        """260915-3(§4.9): 지금 파일 모드 목록 **뒤에** 더한다(이미 있는 것은 뺀다). 더한 경로 목록."""
        from viewer.pathutil import norm_key
        have = {norm_key(str(d)) for d in self.all_file_paths()}
        cur = [Path(d) for d in self.all_file_paths()]
        new = [str(Path(x)) for x in paths or []
               if Path(x).exists() and str(x).lower().endswith(".pdf") and norm_key(str(x)) not in have]
        if not new:
            return []
        keep = self.tree.currentItem()
        keep_file = self._file_node_of(keep).data(0, self.DATA_FILE) if keep is not None and self._file_node_of(keep) else None
        shown = self.load_pdf_files([str(c) for c in cur] + new)
        if keep_file:
            self.tree.blockSignals(True)
            try:
                self._select_top_file(keep_file)
            finally:
                self.tree.blockSignals(False)
        return [p for p in new if p in shown]

    def _populate_from_json(self, data: dict):
        bookmarks = data.get("bookmarks", [])

        def add(parent_item, nodes):
            for node in nodes:
                # v1.5.0 M2: 표시 제목에서 .pdf 확장자 제거
                display_title = node["title"]
                if display_title.lower().endswith(".pdf"):
                    display_title = display_title[:-4]
                item = QTreeWidgetItem([display_title])
                full_path: Optional[Path] = None
                if node.get("file"):
                    full_path = self._root_dir / node["file"]
                    item.setData(0, self.DATA_FILE, str(full_path))
                    item.setData(0, self.DATA_PAGE, 0)
                    item.setIcon(0, self._leaf_icon())
                else:
                    item.setIcon(0, self._dir_icon())
                # 페이지 정보를 부가 표시
                if node.get("page_start") and node.get("page_end"):
                    if node["page_start"] == node["page_end"]:
                        item.setText(0, f"{display_title}  (p.{node['page_start']})")
                    else:
                        item.setText(0,
                            f"{display_title}  (p.{node['page_start']}–{node['page_end']})")
                if parent_item is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent_item.addChild(item)
                add(item, node.get("children", []))
                # v1.6.2/260611-59: 파일 노드는 배경 검사 큐에 등록(암호화 표식 + 책갈피 있으면 ▸)
                #   json 자식이 있으면 _probe_tick 가 placeholder 는 부착하지 않음(childCount>0).
                if full_path is not None:
                    self._decorate_file_node(item, full_path)

        self._reset_probe_queue()
        add(None, bookmarks)
        self.tree.expandToDepth(0)

    # --- v1.6.2: PDF 내부 TOC -------------------------------------------
    def _probe_pdf(self, pdf_path):
        """260611-57/260618-1: (암호화여부, 책갈피보유, 인증상태, 서명) 반환(서명 261010-27). 결과 캐시(경로+크기+mtime).
        암호화+미인증이면 저장된 암호로 해제 시도, 실패하면 책갈피여부 None(미상).
        인증상태: None(암호화 아님) / "owner"(전체 권한) / "user"(제한 암호) / "locked"(미인증)."""
        p = Path(pdf_path)
        # 261103-20(사진 보기 SOT 4.14 G5): PDF 가 아닌 파일(사진 등)은 열어 보지 않는다 — 큰 사진을 PDF 로 열면 그만큼 선다
        if p.suffix.lower() != ".pdf":
            return (False, False, None, False)
        try:
            st = p.stat(); key = (str(p), int(st.st_size), int(st.st_mtime))
        except Exception:
            return (False, False, None, False)       # 부르는 쪽이 넷으로 푼다(종전 셋이라 ValueError)
        got = self._probe_cache_get(key)
        if got is not None:
            return got
        enc = False; has_toc = False; auth = None; signed = False
        try:
            doc = fitz.open(str(p))
            try:
                enc = bool(doc.needs_pass)
                if enc:
                    auth = "locked"
                    try:
                        from viewer import secure_store
                        pw = secure_store.recall_any(str(p))
                    except Exception:
                        pw = None
                    lvl = doc.authenticate(pw) if pw else 0
                    if lvl:
                        # PyMuPDF authenticate: 4=owner(전체), 2=user(제한). 둘 다면 owner.
                        auth = "owner" if (lvl & 4) else "user"
                        has_toc = bool(doc.get_toc())
                    else:
                        has_toc = None          # 미상(잠김)
                else:
                    has_toc = bool(doc.get_toc())
                from viewer.sign_core import probe_signed      # 261010-27(보안 SOT §4)
                signed = probe_signed(doc)
            finally:
                doc.close()
        except Exception:
            enc = False; has_toc = False; auth = None; signed = False
        return self._probe_cache_put(key, (enc, has_toc, auth, signed))

    # ── 261207-6(점검 261205-99 F4, 응답성 SOT §9.2): 조사 결과 메모리 캐시는 상한이 있다 ──
    PROBE_CACHE_KEEP = 5000     # (경로·크기·수정 시각) 키 몇 개까지 — 넘으면 가장 오래 쓰지 않은 것부터 버린다

    def _probe_cache_od(self):
        """`_probe_cache` 를 `OrderedDict` 로 돌려준다 — 검사가 `{}` 를 넣어 두었어도 바꿔 담는다."""
        from collections import OrderedDict
        cache = self.__dict__.get("_probe_cache")
        if not isinstance(cache, OrderedDict):
            cache = self._probe_cache = OrderedDict(cache or {})
        return cache

    def _probe_cache_get(self, key):
        """아는 결과(읽으면 맨 뒤로 — 최근에 쓴 것) 또는 None."""
        cache = self.__dict__.get("_probe_cache")
        if not cache or key not in cache:
            return None
        cache = self._probe_cache_od()
        cache.move_to_end(key)
        return cache[key]

    def _probe_cache_put(self, key, res):
        """결과를 넣고 상한을 넘은 만큼 오래된 것부터 버린다 — 넣은 값을 돌려준다."""
        cache = self._probe_cache_od()
        cache[key] = res
        cache.move_to_end(key)
        while len(cache) > self.PROBE_CACHE_KEEP:
            cache.popitem(last=False)
        return res

    def _decorate_file_node(self, item: QTreeWidgetItem, pdf_path: Path):
        """260611-57/59: 암호화·책갈피 표식(붉은 삼각형/원·펼침 placeholder)은 `_probe_tick`
        이 점진 적용한다. 여기서는 이름표(해시태그)만 붙인다.

        260906-1: 종전에는 **폴더의 모든 파일**을 여기서 큐에 넣었다. 검사 한 건이
        `fitz.open`(실측 평균 20ms)이라 파일이 29,000개면 메인 스레드가 10분 멈췄다.
        → 큐 등록은 `_queue_visible_probes()` 가 **보이는 행에 한해** 한다(응답성 SOT §4).
        """
        self._apply_tag_label(item, str(pdf_path))

    # --- 해시태그(파일 분류) -------------------------------------------------
    def _apply_tag_label(self, item: QTreeWidgetItem, path: str):
        """파일명 뒤에 ` #태그` 접미를 붙여 표시(원본 라벨은 DATA_BASELABEL 에 보존)."""
        if self._tags is None:
            return
        base = item.data(0, self.DATA_BASELABEL)
        if base is None:
            base = item.text(0)
            item.setData(0, self.DATA_BASELABEL, base)
        tags = self._tags.get(path)
        # 260829 P2(태그 SOT §8.3·디자인 §2.11): 자동 태그는 `·#` 중점 접두로 구분 —
        # 표시 구분은 장식이 아니라 자동 부여의 안전장치다(확인을 대신한다).
        def _chip(t):
            return ("·#" if self._tags.is_auto(path, t) else "#") + t
        suffix = ("   " + "  ".join(_chip(t) for t in tags)) if tags else ""
        item.setText(0, base + suffix)
        tip = path
        try:
            y = self._tags.get_year(path)
            kws = self._tags.get_keywords(path)
            extra = [x for x in ([tr('작성연도 {y}').format(y=y)] if y else [])
                     + ([tr('키워드: {join}').format(join=' · '.join(kws))] if kws else [])]
            if extra:
                tip = path + "\n" + "\n".join(extra)
        except Exception:
            pass
        item.setToolTip(0, tip)

    def refresh_tag_labels(self, paths=None):
        """260829 P2: 자동 부여/되돌리기 후 전체 파일 라벨·필터 갱신(§8.5).
        `paths` — 261201-6(응답성 SOT §4 ⑥): **이 저장소에서 바뀐 파일만**(디스크를 다시 읽지 않는다). 색인 중 50개마다 오는
        빠른 태그(`_apply_fast_tags`)가 모든 줄을 다시 칠하고 태그 파일을 다시 읽어, 1만 파일 폴더에서 한 번에 수백 ms 씩 섰다.
        거르기는 검색 칸에 글이 있을 때만 다시(태그 꼬리가 바뀌어도 빈 검색이면 모두 보인다)."""
        if self._tags is None:
            return
        import os as _os
        keys = None
        if paths is None:
            try:
                self._tags._load()                  # 다른 경로(백업 복원)로 바뀐 파일 재읽기
            except Exception:
                pass
        else:
            keys = {_os.path.normcase(str(p)) for p in paths}
            if not keys:
                return
        with self.batch_rows():                     # 261105-6: 줄마다 글을 바꾸면 행 수의 제곱(응답성 SOT §4 ⑥)
            for it in self._iter_file_nodes():      # 260901-2: 트리 보기 포함
                p = it.data(0, self.DATA_FILE)
                if p and (keys is None or _os.path.normcase(str(p)) in keys):
                    self._apply_tag_label(it, p)
        if keys is None or (self.search_edit.text() or "").strip():
            self._on_filter(self.search_edit.text())

    def _list_tag_counts(self) -> dict:
        """{태그: 지금 목록의 파일 수} — 거르기(`_on_filter` 의 `file_has_tags`)와 **같은 줄·같은 태그**(`TagStore.get`).
        태그 저장소 전체(`tag_counts` — 다른 폴더·다른 모드의 파일까지)로 세면 고른 개수와 남는 줄이 어긋난다(261107-9, 검색 SOT §5.1)."""
        import os
        cnt = {}
        if self._tags is None:
            return cnt
        seen = set()
        for it in self._iter_file_nodes():
            path = it.data(0, self.DATA_FILE)
            if not path:
                continue
            k = os.path.normcase(str(path))
            if k in seen:
                continue
            seen.add(k)
            try:
                ts = self._tags.get(path)
            except Exception:
                ts = []
            for t in {x for x in ts}:
                cnt[t] = cnt.get(t, 0) + 1
        return cnt

    def _rebuild_tag_menu(self):
        """'#' 버튼 — 체크형 패널 풀다운(검색 SOT §5.1). 261120-69: 공용 `TagFilterMenu` 가 그린다(명함찾기와 한 위젯).
        개수 = **지금 목록의 파일** 기준(`_list_tag_counts`, 261107-9), 칸에 든 토큰은 태그 저장소에 있는 태그면 (0) 으로 남김."""
        self._tag_filter.rebuild()

    def _tag_busy_text(self) -> str:
        try:                                  # 261114-13(태그 SOT §8.2): 태그 계산이 도는 동안 맨 위 한 줄
            return self.window().autotag_busy_text()
        except Exception:
            return ""

    def _add_tag_tool_items(self):
        """'#' 메뉴 끝 — '해시태그 수정'(태그 SOT §8.7, 261113-9 — 종전 '해시태그 넣기')·'해시태그 폴더로 사본 저장'(§8.8) — 글 끝 '…' 없음(디자인 SOT §2.7, 261112-1). 261111-6: '새 태그 후보 검토' 는
        없앴다(그 기능은 '해시태그 수정' 창 왼쪽 '새 태그 후보'). 태그가 하나도 없어도 보인다 — 처음 붙이는 길."""
        ap, ex = getattr(self, "tag_apply_provider", None), getattr(self, "tag_export_provider", None)
        if not callable(ap) and not callable(ex):
            return
        self._tag_menu.addSeparator()
        if callable(ap):
            a = self._tag_menu.addAction(tr("해시태그 수정"))
            a.triggered.connect(lambda: self.tag_apply_provider())
        if callable(ex):
            b = self._tag_menu.addAction(tr("해시태그 폴더로 사본 저장"))
            b.triggered.connect(lambda: self.tag_export_provider())

    def _add_tag_to_search(self, tag: str):
        self._tag_filter.add(tag)

    def _remove_tag_from_search(self, tag: str):
        """§5.1 체크 해제 = 토큰 제거(진실은 검색박스 텍스트)."""
        self._tag_filter.remove(tag)

    def set_format(self, paths, fmt) -> list:
        """261114-2(태그 SOT §5.3.2): 문서 종류 바꾸기 — 자동 종류는 거절, fmt 는 직접 태그(None = 종류 없음)."""
        if self._tags is None:
            return []
        changed = self._tags.set_format(list(paths), fmt)
        if changed:
            self.refresh_tag_labels()
        return changed

    def _edit_file_tags(self, path: str):
        """파일 해시태그 편집 다이얼로그 → 저장 후 라벨/필터 갱신.

        260829 P3(§8.1): 입력줄은 **수동만**, 자동 태그는 칩(✕거절/📌승격)으로 분리.
        ★ P2 잠복 결함 수정 — 기존엔 get() 합집합을 입력줄에 넣어 확인만 눌러도
        자동 태그 전부가 manual 로 저장(무단 승격)됐다."""
        if self._tags is None or not path:
            return
        from viewer.widgets.tag_edit_dialog import TagEditDialog
        auto = self._tags.get_auto(path)
        conf = {}
        try:
            v = self._tags._data.get(self._tags._key(path))
            if isinstance(v, dict):
                conf = dict(v.get("auto_conf") or {})
        except Exception:
            pass
        sugg = None
        if callable(getattr(self, "suggest_provider", None)):
            try:
                sugg = self.suggest_provider(path)       # 세션 캐시 기반(§8.1) — 없으면 None
            except Exception:
                sugg = None
        dlg = TagEditDialog(Path(path).stem, self._tags.get_manual(path),
                            self._tags.all_tags(), self,
                            auto_tags=auto, auto_conf=conf, suggestions=sugg,
                            locked_tags=self._tags.get_auto_part(path, "meta"))   # 261111-16: 사진 기본 정보는 잠금(태그 SOT §8.1)
        if run_modal(dlg):
            # ★ 순서 고정: set(수동 교체) → promote(auto→manual 추가) → reject.
            #   promote 를 set 앞에 두면 입력줄이 manual 을 덮어써 승격이 사라진다.
            self._tags.set(path, dlg.tags())
            pro = dlg.promoted_tags()
            if pro:
                self._tags.promote(path, pro)            # 📌 만 승격(§8.1 — 확인은 승격 아님)
            rej = dlg.rejected_tags()
            if rej:
                self._tags.reject(path, rej)             # 영구 — 다시 붙지 않음(§1-⑤)
            # 같은 파일의 모든 노드 라벨 갱신
            for it in self._iter_file_nodes():      # 260901-2: 트리 보기 포함
                if it.data(0, self.DATA_FILE) == path:
                    self._apply_tag_label(it, path)
            self._on_filter(self.search_edit.text())

    def showEvent(self, e):
        """260906-1: 처음 보일 때·창 크기가 바뀔 때도 보이는 행을 검사 큐에 넣는다.

        스크롤바 신호만으로는 부족하다 — 항목이 한 화면에 다 들어가면 범위가 바뀌지 않아
        신호가 오지 않고, 위젯이 뜨기 전에는 뷰포트 높이가 0 이라 아무것도 안 보인다."""
        super().showEvent(e)
        self._queue_visible_probes()
        self.countChanged.emit()          # 261025-4: 아래 책갈피창이 나타나면 상태 표시줄이 '위 · 아래' 로

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._queue_visible_probes()

    def _reset_probe_queue(self):
        """트리 재구성 시 이전 큐(이미 삭제된 항목 참조) 폐기 + 진행 중 검사 취소."""
        self._probe_queue = []
        self._probe_timer.stop()
        self._probe_pending = {}
        self._probe_token = getattr(self, "_probe_token", 0) + 1
        self._tree_gen = getattr(self, "_tree_gen", 0) + 1     # 261108-17: 배경 한 파일 읽기(`_peek_bg`)의 낡은 결과 버리기
        w, self._probe_worker = getattr(self, "_probe_worker", None), None
        if w is not None:
            try:
                w.request_cancel()      # 남은 파일은 열지 않는다(다른 폴더로 넘어갔다)
            except Exception:
                pass

    def _visible_file_items(self) -> list:
        """260906-1: 지금 뷰포트에 보이는 **파일 행**들. 없으면 빈 목록."""
        out: list = []
        try:
            tree = self.tree
            h = tree.viewport().height()
        except Exception:
            return out
        y = 0
        for _ in range(400):            # 방어 상한(행 높이가 0으로 보고되는 경우)
            if y >= h:
                break
            it = tree.itemAt(4, y)
            if it is None:
                break
            r = tree.visualItemRect(it)
            y = (r.bottom() + 1) if r.height() > 0 else (y + 18)
            if self._is_file_node(it):
                out.append(it)
        return out

    def _schedule_visible_probes(self):
        """260906-4: 보이는 행 걷기를 **모아서 한 번**만 예약한다.

        스크롤 중에는 타이머가 계속 뒤로 밀려 걷지 않는다 — 손을 떼면 그때 한 번 걷는다.
        신호마다 즉시 걷던 종전 방식은 표식 부착 → 행 변경 → 스크롤바 신호 → 다시 걷기의
        되먹임을 만들어 휠 1회에 7회씩 돌았다(실측)."""
        try:
            self._probe_scan_timer.start()      # 이미 대기 중이면 시각만 미뤄진다
        except Exception:
            pass
        self._schedule_expand_mode()            # 261008-6: 새로 보이는 파일도 펼친다

    def _queue_visible_probes(self):
        """보이는 파일 행 중 아직 검사하지 않은 것만 큐에 넣는다(응답성 SOT §4).

        한 번 넣은 행은 `DATA_PROBED` 로 표시해 같은 행을 다시 열지 않는다.
        ★ 재진입 금지 — 걷는 도중의 `setData` 가 다시 신호를 부를 수 있다."""
        if getattr(self, "_in_visible_scan", False):
            return
        self._in_visible_scan = True
        try:
            self._queue_visible_probes_inner()
        finally:
            self._in_visible_scan = False
        self._schedule_expand_mode()            # 261008-6: 목록이 새로 채워지면(채우기·다시 읽기) 다시 건다

    def _queue_visible_probes_inner(self):
        added = False
        for it in self._visible_file_items():
            if it.data(0, self.DATA_PROBED):
                continue
            path = it.data(0, self.DATA_FILE)
            if not path or not str(path).lower().endswith(".pdf"):
                continue
            it.setData(0, self.DATA_PROBED, True)
            known = self._known_probe(str(path))
            if known is not None:            # 260906-4: 이미 아는 파일은 **열지 않는다**
                self._apply_probe(it, str(path), known)
                continue
            self._probe_queue.append((it, str(path)))
            added = True
        if added and not self._probe_timer.isActive():
            self._probe_timer.start()

    def _known_probe(self, path: str):
        """이 파일의 조사 결과를 이미 아는가 → (enc, has_toc, auth, signed) 또는 None.

        260906-4: ① 이번 실행에서 본 것(`_probe_cache`), ② 인덱스에 적어 둔 것
        (`probe_provider` — 인덱싱 때 같이 기록된다). 둘 다 파일 크기·수정시각이
        같을 때만 쓴다. 종전에는 캐시를 두고도 **묻지 않아**, 정렬을 바꾸거나 같은
        폴더를 다시 열 때마다 같은 파일을 또 열었다(실측)."""
        try:
            st = Path(path).stat()
            key = (path, int(st.st_size), int(st.st_mtime))
        except Exception:
            return None
        known = self._probe_cache_get(key)
        if known is not None:
            return known
        fn = getattr(self, "probe_provider", None)
        if callable(fn):
            try:
                got = fn(path, int(st.st_size), int(st.st_mtime))
            except Exception:
                got = None
            if got is not None:
                return self._probe_cache_put(key, tuple(got))
        return None

    def _apply_probe(self, item, path: str, res: tuple) -> None:
        """조사 결과를 행에 반영(암호화 표식 · 서명 아이콘 · 책갈피 펼침 표시)."""
        enc, has_toc, auth = res[0], res[1], res[2]
        signed = bool(res[3]) if len(res) > 3 else False
        try:
            if enc:
                item.setData(0, self.DATA_ENCRYPTED, True)
                item.setData(0, self.DATA_AUTH, auth)
                item.setToolTip(0, self._enc_tooltip(auth))
            self._mark_signed(item, signed)
            if has_toc and item.childCount() == 0:
                self._attach_toc_placeholder(item, Path(path))
        except RuntimeError:
            pass

    def _probe_for_menu(self, item) -> None:
        """261107-19(응답성 SOT §4 ③): 우클릭 — 그 행의 조사 결과를 **아는 것만** 붙이고, 모르면 배경 검사 줄에 넣는다.
        파일을 열지 않는다. 결과가 오면(`_on_probe_result`) 표식이 붙고 다음 우클릭부터 '암호 입력' 줄이 있다."""
        try:
            if item is None or not self._is_file_node(item):
                return
            path = item.data(0, self.DATA_FILE)
            if not path or not str(path).lower().endswith(".pdf"):
                return
            path = str(path)
            known = self._known_probe(path)
            if known is not None:
                item.setData(0, self.DATA_PROBED, True)
                self._apply_probe(item, path, known)
                return
            queued = any(p == path for _it, p in self._probe_queue) or path in (self._probe_pending or {})
            item.setData(0, self.DATA_PROBED, True)
            if not queued:
                self._probe_queue.append((item, path))
            if not self._probe_timer.isActive() and self._probe_worker is None:
                self._probe_timer.start()
        except RuntimeError:
            pass

    def _ensure_probed(self, item, force: bool = False) -> None:
        """그 행 하나를 **지금 바로** 검사(펼칠 때처럼 결과가 즉시 필요한 경우 — 우클릭은 `_probe_for_menu`).

        보이는 행만 검사하므로, 아직 차례가 오지 않은 행에서도 책갈피 여부를 알아야 하는
        곳은 이것을 부른다. 파일 1개라 비용은 fitz.open 한 번(따뜻하면 20ms, 처음 여는 파일은 백신 검사로 1초+).

        `DATA_PROBED` 는 **큐에 넣었다**는 뜻이지 검사가 끝났다는 뜻이 아니다 — 큐에만 들어간
        행에서 결과가 당장 필요하면 `force=True`(결과는 `_probe_cache` 가 받쳐 준다)."""
        try:
            if item is None or (item.data(0, self.DATA_PROBED) and not force):
                return
            path = item.data(0, self.DATA_FILE)
            if not path or not str(path).lower().endswith(".pdf"):
                return
            item.setData(0, self.DATA_PROBED, True)
            enc, has_toc, auth, signed = self._probe_pdf(Path(path))
            if enc:
                item.setData(0, self.DATA_ENCRYPTED, True)
                item.setData(0, self.DATA_AUTH, auth)
                item.setToolTip(0, self._enc_tooltip(auth))
            self._mark_signed(item, signed)
            if has_toc and item.childCount() == 0:
                self._attach_toc_placeholder(item, Path(path))
        except Exception:
            pass

    # ── 261108-17(응답성 SOT §4.9): 그 파일 하나를 **지금** 알아야 할 때도 메인에서 열지 않는다 ──
    PEEK_TOC_KEEP = 16          # 배경에서 읽은 목차를 몇 파일까지 들고 있나(단일 파일 열기 → 곧 펼치기)

    def _peek_bg(self, item, path: str, then) -> None:
        """그 파일 하나를 배경(`PdfPeekWorker`)에서 열어 표식·목차를 읽고, 메인에서 `then(item, r)` 을 부른다.

        종전 `_ensure_probed`·펼치기는 메인에서 `fitz.open` 했다 — 처음 보는 파일은 백신이 검사하는 동안 1초 넘게 섰다.
        같은 파일을 읽는 중이면 기다리는 줄에만 더한다(두 번 열지 않는다). 그 사이 목록을 다시 만들었으면(`_tree_gen`)
        결과를 버리고, 행이 지워졌거나 다른 파일이 됐으면 그 행은 건너뛴다."""
        from viewer.workers import PdfPeekWorker, run_in_thread
        k = (getattr(self, "_tree_gen", 0), str(path))
        waits = self.__dict__.setdefault("_peek_waits", {})
        if k in waits:
            waits[k].append((item, then))
            return
        waits[k] = [(item, then)]
        w = PdfPeekWorker(str(path))
        w.done.connect(lambda r, k=k: self._on_peek_done(k, r))
        run_in_thread(w, self._probe_keep)

    def _on_peek_done(self, k, r: dict) -> None:
        try:
            waits = self.__dict__.get("_peek_waits") or {}
            lst = waits.pop(k, [])
            if k[0] != getattr(self, "_tree_gen", 0):
                return                                      # 목록이 바뀌었다 — 낡은 결과
            path = k[1]
            if r.get("ok"):
                key = (path, int(r["size"]), int(r["mtime"]))
                self._probe_cache_put(key, (r["enc"], r["has_toc"], r["auth"], bool(r.get("signed", False))))
                tocs = self.__dict__.setdefault("_peek_tocs", {})
                tocs.pop(key, None)
                tocs[key] = list(r.get("toc") or [])
                while len(tocs) > self.PEEK_TOC_KEEP:
                    tocs.pop(next(iter(tocs)))
            for item, then in lst:
                try:
                    if item.treeWidget() is not self.tree or str(item.data(0, self.DATA_FILE)) != path:
                        continue                            # 그 사이 행이 지워졌거나 다른 파일이 됐다
                    then(item, r)
                except RuntimeError:
                    continue
            self.tree.viewport().update()
        except RuntimeError:
            return                                          # 창이 이미 닫혔다

    def _peek_toc_known(self, path: str):
        """배경에서 읽어 둔 그 파일의 목차(크기·수정 시각이 같을 때만) 또는 None — 파일을 열지 않는다."""
        tocs = self.__dict__.get("_peek_tocs")
        if not tocs:
            return None
        try:
            st = Path(path).stat()
        except Exception:
            return None
        got = tocs.get((str(path), int(st.st_size), int(st.st_mtime)))
        return list(got) if got is not None else None

    def _probe_one_bg(self, item) -> None:
        """그 행 하나의 표식(암호화·서명·책갈피 ▸)을 **곧바로** — 아는 것은 바로 붙이고, 모르면 배경에서 그 하나만 연다.
        검사 줄(`_probe_tick`)과 달리 인덱싱 중 멈춤·크기 상한을 따르지 않는다(사용자가 지금 연 그 파일)."""
        try:
            path = item.data(0, self.DATA_FILE)
            if not path or not str(path).lower().endswith(".pdf"):
                return
            path = str(path)
            item.setData(0, self.DATA_PROBED, True)
            known = self._known_probe(path)
            if known is not None:
                self._apply_probe(item, path, known)
                return

            def _then(it, r):
                if r.get("ok"):
                    self._apply_probe(it, r["path"], (r["enc"], r["has_toc"], r["auth"], bool(r.get("signed"))))
            self._peek_bg(item, path, _then)
        except RuntimeError:
            pass

    def set_probe_paused(self, on: bool) -> None:
        """260906-5(응답성 SOT §4 ①): 파일을 여는 배경 작업은 **한 번에 하나만**.

        인덱싱이 도는 동안에는 목록 조사를 멈춘다 — 둘이 겹치면 메인이 받는 GIL 조각이
        반으로 줄어 창이 '응답 없음' 이 된다. 인덱싱이 `probe_cache` 를 채우므로 끝난 뒤에는
        조사할 것이 대개 남지 않는다. 큐는 그대로 두고 풀릴 때 이어서 한다."""
        self._probe_paused = bool(on)
        if not self._probe_paused and self._probe_queue and not self._probe_timer.isActive():
            self._probe_timer.start()

    def _probe_tick(self):
        """260906-2: 모아 둔 행들을 **워커 스레드**에 넘긴다(타이머는 모으기용 지연).

        종전에는 여기서 직접 `fitz.open` 을 했다 — 파일이 크면 한 건에 수 초가 걸려
        메인 스레드가 그대로 멈췄고, 창이 '응답 없음' 이 됐다(실측 4.5초, 260906 보고).
        보이는 행만 검사해도(260906-1) 큰 파일 하나면 같은 일이 벌어진다."""
        self._probe_timer.stop()
        if self._probe_paused or self._probe_worker is not None or not self._probe_queue:
            return
        pending: dict = {}
        for item, path in self._probe_queue:
            pending.setdefault(path, []).append(item)
        self._probe_queue = []
        self._probe_pending = pending
        from viewer.workers import ProbeWorker, run_in_thread
        self._probe_token += 1
        token = self._probe_token
        paths = list(pending.keys())
        self._probe_total = len(paths)
        self._probe_done = 0
        self.probeProgress.emit(0, self._probe_total, "")
        w = ProbeWorker(paths, db_path=getattr(self, "probe_db_path", None))
        self._probe_worker = w
        w.result.connect(lambda r, t=token: self._on_probe_result(t, r))
        w.finished.connect(lambda t=token: self._on_probe_finished(t))
        run_in_thread(w, self._probe_keep)

    def _on_probe_result(self, token: int, r: dict):
        """워커가 파일 1건을 다 본 결과를 트리에 반영(메인 스레드)."""
        if token != self._probe_token:
            return                  # 취소된 이전 세대(다른 폴더) — 버린다
        try:
            res = (r["enc"], r["has_toc"], r["auth"], bool(r.get("signed", False)))
            self._probe_cache_put((r["path"], r["size"], r["mtime"]), res)
            for item in self._probe_pending.pop(r["path"], []):
                self._apply_probe(item, r["path"], res)
            self._probe_done += 1
            self.probeProgress.emit(self._probe_done, self._probe_total,
                                    Path(r["path"]).name)
            self.tree.viewport().update()
        except RuntimeError:
            return
        except Exception:
            return

    def _on_probe_finished(self, token: int):
        """한 묶음이 끝났다 — 그 사이 스크롤로 쌓인 행이 있으면 이어서 검사한다."""
        if token != self._probe_token:
            return
        try:
            self._probe_worker = None
            self._probe_pending = {}
            if self._probe_queue and not self._probe_timer.isActive():
                self._probe_timer.start()
            else:
                self.probeFinished.emit()
        except RuntimeError:
            return

    @staticmethod
    def _enc_tooltip(auth) -> str:
        """260618-1: 암호화 파일 인증 상태별 툴팁."""
        if auth == "owner":
            return tr("암호화 설정 파일 - 암호 열음")
        if auth == "user":
            return tr("암호화 설정 파일 - 제한 암호로 열음")
        return tr("암호화 설정 파일")

    def _prompt_file_password(self, item: QTreeWidgetItem, path: str):
        """260618-1: 우클릭 '암호 입력' — 마스터/제한 무관 새 암호로 잠금 해제.
        성공 시 세션 저장 + 표식(색·툴팁) 갱신 + filePasswordEntered 발행."""
        from PyQt6.QtWidgets import QInputDialog, QLineEdit
        pw, ok = QInputDialog.getText(
            self, tr("암호 입력"),
            tr("'{name}'\n암호를 입력하세요 (마스터/제한 암호 모두 가능):").format(name=Path(path).name),
            QLineEdit.EchoMode.Password)
        if not ok:
            return
        try:
            doc = fitz.open(path)
        except Exception as e:
            QMessageBox.warning(self, tr("암호 입력"), tr('파일을 열 수 없습니다:\n{e}').format(e=e))
            return
        try:
            lvl = doc.authenticate(pw or "")
        finally:
            doc.close()
        if not lvl:
            QMessageBox.warning(self, tr("암호 입력"), tr("암호가 올바르지 않습니다."))
            return
        try:
            from viewer import secure_store
            secure_store.set_session(path, pw)
        except Exception:
            pass
        # 캐시 무효화 후 재검사 → 색·툴팁 즉시 반영
        cache = getattr(self, "_probe_cache", None)
        if cache:
            for k in [k for k in cache if k[0] == str(Path(path))]:
                cache.pop(k, None)
        try:
            enc, _has, auth, signed = self._probe_pdf(Path(path))
            if enc:
                item.setData(0, self.DATA_ENCRYPTED, True)
                item.setData(0, self.DATA_AUTH, auth)
                item.setToolTip(0, self._enc_tooltip(auth))
            self._mark_signed(item, signed)
        except Exception:
            pass
        try:
            self.tree.viewport().update()
        except Exception:
            pass
        self.filePasswordEntered.emit(path)

    def _attach_toc_placeholder(self, leaf_item: QTreeWidgetItem, pdf_path: Path):
        """리프(파일 노드)에 펼침 표시(▸) 유도용 더미 자식을 붙임.

        실제 TOC 는 사용자가 펼칠 때 `_on_item_expanded` 가 lazy load.
        TOC 가 없는 PDF 도 처음에는 갈매기가 보이지만, 펼치면 사라짐
        (UX 단순화 — 폴더 로딩 시 모든 PDF 를 열어보는 비용 회피).
        """
        ph = QTreeWidgetItem(["…"])
        ph.setData(0, self.DATA_IS_TOC_PLACEHOLDER, True)
        ph.setDisabled(True)
        leaf_item.addChild(ph)

    def _on_item_expanded(self, item: QTreeWidgetItem, sync: bool = False):
        """펼친 파일 행의 책갈피를 단다. 261108-17(응답성 SOT §4.9): 디스크에서 읽어야 하면 **배경에서**(`_peek_bg`) —
        읽는 동안 '…' 가 보이고 결과가 오면 채운다. 결과를 그 자리에서 써야 하는 편집 길(책갈피 넣기·통째 바꾸기·
        쪽에 맞는 책갈피 고르기)만 `sync=True` 로 종전처럼 그 자리에서 읽는다(그 길은 대개 본문에 열린 파일 → `toc_provider`)."""
        # 이미 로드한 적 있으면 패스
        if item.data(0, self.DATA_TOC_LOADED) and not (sync and item.data(0, self.DATA_TOC_UNREAD)):
            return
        file_path = item.data(0, self.DATA_FILE)
        if self._is_zip_path(file_path) and not self._photo_on():
            self._fill_zip_members(item)                 # 261106-5(§4.24.1): 목차 대신 안의 PDF
            return
        # 261024-4(마스터 §15): 본문에 열린 파일이면 그 문서의 목차를 쓴다 — 쪽을 넘길 때(`select_for_page`) 같은 파일을
        #   메인에서 다시 열어 창이 섰다(빌드 시험 T1 1.25초, 스택 fz_open_file). 없으면(None) 종전대로 연다.
        prov = self.toc_provider
        toc = None
        if prov is not None and file_path:
            try:
                toc = prov(file_path)
            except Exception:
                toc = None
        if toc is None and file_path:
            toc = self._peek_toc_known(str(file_path))      # 261108-17: 배경에서 막 읽어 둔 것(단일 파일 열기 등)
        # 261025-4: 목차를 받았으면 표식 검사도 먼저 하지 않는다 — 표식은 배경 검사 큐가 단다.
        # 260906-1: 표식 검사는 보이는 행만 하므로, 아직 차례가 오지 않은 행을 펼쳤을 수 있다(placeholder 가 없다).
        #   261108-17: 종전에는 이때 그 행을 메인에서 검사(`_ensure_probed` → fitz.open)한 뒤 목차를 또 열었다(두 번).
        #   → '…' 를 먼저 달고 아래 목차 읽기 한 번으로 끝낸다(책갈피가 없으면 `_fill_toc` 이 '…' 를 뗀다).
        if (self._is_file_node(item) and item.childCount() == 0 and file_path
                and (toc is not None or str(file_path).lower().endswith(".pdf"))):   # 사진 등은 열지 않는다(261103-20)
            self._attach_toc_placeholder(item, Path(file_path))
        # 자식 중 placeholder 가 있는지 확인
        ph_idx = -1
        for i in range(item.childCount()):
            child = item.child(i)
            if child.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                ph_idx = i
                break
        if ph_idx < 0:
            return

        if not file_path or not Path(file_path).exists():
            item.takeChild(ph_idx)
            item.setData(0, self.DATA_TOC_LOADED, True)
            item.setData(0, self.DATA_TOC_UNREAD, True)
            return

        if toc is not None:
            self._fill_toc(item, ph_idx, file_path, list(toc))
            return
        if not sync:
            self._peek_bg(item, str(file_path), self._on_toc_peeked)    # 261108-17: 배경에서 읽어 채운다
            return

        # (sync) TOC 읽기 (암호화 파일은 저장된 암호로 해제 시도)
        toc, read = [], False
        try:
            doc = fitz.open(file_path)
            try:
                authed = True
                if doc.needs_pass:
                    try:
                        from viewer import secure_store
                        pw = secure_store.recall_any(file_path)
                    except Exception:
                        pw = None
                    authed = bool(pw and doc.authenticate(pw))
                if authed:
                    toc = doc.get_toc() or []
                    read = True
            finally:
                doc.close()
        except Exception:
            toc = []
        self._fill_toc(item, ph_idx, file_path, toc, read=read)

    def _on_toc_peeked(self, item, r: dict) -> None:
        """261108-17: 배경에서 읽은 목차를 펼친 행에 단다(메인). 그 사이 편집 길이 그 자리에서 읽었으면(이미 LOADED) 둔다."""
        if item.data(0, self.DATA_TOC_LOADED):
            return
        if r.get("ok"):
            self._apply_probe(item, r["path"], (r["enc"], r["has_toc"], r["auth"], bool(r.get("signed"))))
        ph_idx = next((i for i in range(item.childCount())
                       if item.child(i).data(0, self.DATA_IS_TOC_PLACEHOLDER)), -1)
        if ph_idx < 0:
            return
        self._fill_toc(item, ph_idx, r["path"], list(r.get("toc") or []),
                       read=bool(r.get("ok")) and (not r.get("enc") or r.get("auth") in ("owner", "user")))
        # '모두 펼치기' 중이면 읽어 단 책갈피도 펼친다(`_apply_expand_mode` 는 읽기를 기다리지 않는다)
        if getattr(self, "_expand_all_mode", False) and item.data(0, self.DATA_ALL_EXPANDED) and item.childCount():
            self.tree.setUpdatesEnabled(False)
            try:
                with self._quiet_tree():
                    self._set_subtree_expanded(item, True)
            finally:
                self.tree.setUpdatesEnabled(True)
            self._anchor_apply()                         # 261115-15: 늦게 단 책갈피도 고른 줄을 밀지 않게

    def _fill_toc(self, item: QTreeWidgetItem, ph_idx: int, file_path, toc: list, read: bool = True) -> None:
        """placeholder 를 떼고 평탄한 목차(level, title, page1based)를 그 파일 행 아래 나무로 단다.
        `read=False` = 읽지 못했다 — 빈 것을 '책갈피 없음' 으로 여기지 않게 표시한다(261211-224)."""
        # placeholder 제거
        item.takeChild(ph_idx)
        item.setData(0, self.DATA_TOC_LOADED, True)
        item.setData(0, self.DATA_TOC_UNREAD, not read)
        item.setData(0, self.DATA_TOC_READ, repr([]) if read else None)

        if not toc:
            # 내부 책갈피 없음 → 펼침 표시 숨김 (자식이 없어지므로 자동)
            return

        # 평탄한 (level, title, page1based) 리스트 → 중첩 트리로
        stack = [item]
        levels = [0]
        for level, title, page in toc:
            while levels and levels[-1] >= level:
                stack.pop()
                levels.pop()
            if not stack:
                stack = [item]; levels = [0]
            child = QTreeWidgetItem([str(title).strip() or tr("(제목 없음)")])
            child.setData(0, self.DATA_FILE, file_path)
            # PyMuPDF TOC 페이지는 1-based, bookmarkActivated 는 0-based
            child.setData(0, self.DATA_PAGE, max(0, int(page) - 1))
            child.setData(0, self.DATA_TOC_LOADED, True)  # TOC 자식은 더 펼치지 않음
            stack[-1].addChild(child)
            stack.append(child)
            levels.append(level)
        item.setData(0, self.DATA_TOC_READ, repr(self._toc_rows_of(item)))

    def _leaf_icon(self):
        """260902-5(사용자 요청): 파일 행 앞 문서 아이콘 — 파일과 그 아래 책갈피를 한눈에 구분.
        테마 단색(§4.3). 테마 전환 시 refresh_icons() 가 다시 칠한다.
        261201-6(응답성 SOT §4 ⑥): 테마 색마다 한 번 그려 같은 아이콘을 나눠 쓴다 — 종전에는 줄마다 새로 그려 3천 파일 채우기에 0.9초."""
        try:
            from viewer.widgets.icons import fg_color, themed_icon
            key = fg_color(None)
            hit = self.__dict__.get("_leaf_icon_memo")
            if hit is None or hit[0] != key:
                hit = self.__dict__["_leaf_icon_memo"] = (key, themed_icon("file"))
            return hit[1]
        except Exception:
            from PyQt6.QtGui import QIcon
            return QIcon()

    def batch_rows(self):
        """여러 줄의 글·아이콘을 한꺼번에 바꿀 때 — `with bt.batch_rows(): …`. 첫 열이 '내용에 맞춤'이라 줄 하나를 바꿀 때마다
        트리가 모든 행을 다시 재서(행 수의 제곱, 아래 `refresh_icons` 의 261011-7) 사진 1,500장에 이름 앞 날짜를 붙이는 데 25초
        멈췄다(261104-12). 바꾸는 동안만 맞춤·화면 갱신을 멈추고 끝난 뒤 한 번 잰다(응답성 SOT §4 ⑥)."""
        from contextlib import contextmanager
        from PyQt6.QtWidgets import QHeaderView as _QHV

        @contextmanager
        def _cm():
            hdr = self.tree.header()
            mode = hdr.sectionResizeMode(0)
            hdr.setSectionResizeMode(0, _QHV.ResizeMode.Interactive)
            self.tree.setUpdatesEnabled(False)
            try:
                yield
            finally:
                self.tree.setUpdatesEnabled(True)
                hdr.setSectionResizeMode(0, mode)
        return _cm()

    def refresh_icons(self):
        """260902-5: 테마 전환 후 파일 행 아이콘 재적용(폴더 행은 테마 무관이라 그대로).
        261010-27: 서명된 파일은 `sign` 아이콘을 지킨다."""
        ico = self._leaf_icon()
        sig = self._signed_icon()
        # 261011-7(응답성 SOT §4·⑥): 열 폭이 '내용에 맞춤'(ResizeToContents)이라 아이콘 하나를 바꿀 때마다 트리가 모든 행을
        #   다시 재서 열 폭을 셈했다 — 행 수의 제곱. 파일 3,060개에서 47초 '응답 없음'(설치 시험 T6, 색인 중 다크 전환).
        #   바꾸는 동안만 맞춤·화면 갱신을 멈추고 끝난 뒤 한 번 잰다(실측 0.1초 미만).
        from PyQt6.QtWidgets import QHeaderView as _QHV
        hdr = self.tree.header()
        mode = hdr.sectionResizeMode(0)
        hdr.setSectionResizeMode(0, _QHV.ResizeMode.Interactive)
        self.tree.setUpdatesEnabled(False)
        try:
            for it in self._iter_file_nodes():
                it.setIcon(0, sig if it.data(0, self.DATA_SIGNED) else ico)
        finally:
            self.tree.setUpdatesEnabled(True)
            hdr.setSectionResizeMode(0, mode)

    def _signed_icon(self):
        try:
            from viewer.widgets.icons import themed_icon
            return themed_icon("sign")
        except Exception:
            return self._leaf_icon()

    SIGNED_TIP = tr_noop("전자서명 있음 — 열면 본문 위 띠에 검증 결과가 보입니다.")

    def _mark_signed(self, item, signed: bool) -> None:
        """261010-27(보안 SOT §4): 서명된 파일 행 — 아이콘 `sign`, 툴팁 한 줄(암호화 툴팁 뒤)."""
        try:
            was = bool(item.data(0, self.DATA_SIGNED))
            if bool(signed) == was:
                return
            item.setData(0, self.DATA_SIGNED, bool(signed))
            item.setIcon(0, self._signed_icon() if signed else self._leaf_icon())
            tip = item.toolTip(0) or ""
            line = tr(self.SIGNED_TIP)
            if signed and line not in tip:
                item.setToolTip(0, (tip + "\n" + line) if tip else line)
            elif not signed and line in tip:
                item.setToolTip(0, tip.replace("\n" + line, "").replace(line, ""))
        except RuntimeError:
            pass

    def _dir_icon(self):
        from PyQt6.QtGui import QIcon
        return QIcon()

    # --- 필터 -------------------------------------------------------------

    # 디자인 SOT §2.5 '태그 켜짐' 토큰 — (바탕, 글자). 261114-1: 다크에서 흰 상자에 흐린 '#1' 이던 것(글자색이 테마색이었다)
    from viewer.theme import TAG_ACTIVE              # 명함찾기 `#` 단추와 한 벌(261120-66)

    def _style_tag_button(self):
        """`#` 거르기 단추 — 켜지면(태그 토큰이 있으면) 테마별 바탕·글자 한 쌍 + 굵게, 꺼지면 테마 기본. 테마를 바꾸면 다시 부른다."""
        from viewer import theme as _theme
        self.btn_tag.setStyleSheet(_theme.tag_button_style(bool(getattr(self, "_tag_active", False))))   # 한 곳(디자인 SOT §2.5, 261120-68)

    def _on_filter(self, text: str):
        toks = (text or "").strip().split()
        tagq = [t[1:].lower() for t in toks if t.startswith("#") and len(t) > 1]
        # 261117-30(검색 SOT §4.2): `#` 없는 글은 연산자 질의(띄어쓰기 AND·| OR·-NOT·괄호·"구절") — 단위는 파일
        #   (이름·책갈피 글·키워드·연도를 함께), `#태그` 토큰은 종전대로 따로 AND(§5.1)
        import re as _re
        from viewer.query import parse as _parse
        pq = _parse(_re.sub(r'(?<!\S)#\S+', " ", text or ""))
        textq = "" if pq.empty else (text or "").strip()   # 거르기 켜짐 표시(빈 결과 알림)에만 쓴다
        _SEP = "\x1f"                                      # 칸 사이 — 빈칸 무시(flat)가 칸을 넘어 잇지 않게

        def _sub_text(item) -> str:
            return _SEP.join([item.text(0)] + [_sub_text(item.child(i)) for i in range(item.childCount())])
        # 260830 P4(검색 SOT §5.1): 버튼에 활성 태그 수 표시(#N + 강조 — 디자인 §2.11)
        try:
            self._tag_active = bool(self._tag_filter.update_button())   # 글·색 — 공용 위젯 한 곳(261120-69)
        except Exception:
            pass

        def text_match(item: QTreeWidgetItem, extra: str = "") -> bool:
            if pq.empty:
                return True
            return pq.matches(_sub_text(item) + (_SEP + extra if extra else ""))

        # 261113-9(태그 SOT §8.9, 사용자 결정 '#태그 거르기만'): `#균열` 은 짝 `#crack` 도 — 짝은 이름 그대로 같을 때만
        try:
            from viewer.tag_pairs import shared as _pairs
            _pt = _pairs()
            mates = {q: (_pt.partner(q) or "").lower() for q in tagq}
        except Exception:
            mates = {}

        def file_has_tags(path) -> bool:
            if not tagq:
                return True
            ftags = [t.lower() for t in (self._tags.get(path) if (self._tags and path) else [])]
            return all(any(ft == q or ft.startswith(q) or (mates.get(q) and ft == mates[q]) for ft in ftags) for q in tagq)

        def file_text_match(item, path) -> bool:
            """260830 P4(태그 SOT §8.4): 파일 항목은 키워드·연도도 일반 텍스트 검색에
            포함 — 별도 토큰(kw:·year:) 없이 '2023' 을 치면 그 해 자료가 걸린다."""
            if pq.empty:
                return True
            extra = ""
            if self._tags is not None:
                try:
                    y = self._tags.get_year(path)
                    extra = _SEP.join(list(self._tags.get_keywords(path)) + ([str(y)] if y else []))
                except Exception:
                    extra = ""
            return text_match(item, extra)              # 261117-30: 낱말마다 이름·책갈피·키워드·연도 어디든(같은 파일 안에서)

        def apply_row(it) -> bool:
            """행 하나를 거르고 가시성을 반환. 260901-2: 폴더 행은 '보이는 자식이 있으면' 보인다."""
            if self._is_folder_node(it):
                any_visible = False
                for c in range(it.childCount()):
                    if apply_row(it.child(c)):
                        any_visible = True
                it.setHidden(not any_visible)
                return any_visible
            path = it.data(0, self.DATA_FILE)
            is_file = bool(path)
            # 해시태그 필터는 파일에만 적용. 텍스트는 파일명/자식(책갈피)+키워드·연도에 적용.
            vis = (file_has_tags(path) and file_text_match(it, path)) if is_file \
                else text_match(it)
            it.setHidden(not vis)
            # 자식(책갈피) 가시성: 부모 보일 때 텍스트로 거름
            if vis:
                for c in range(it.childCount()):
                    self._filter_text_recursive(it.child(c), pq)
            return vis

        for i in range(self.tree.topLevelItemCount()):
            apply_row(self.tree.topLevelItem(i))
        files = list(self._iter_file_nodes())             # 파일이 하나도 없는 목록(빈 폴더·읽는 중)은 '거르기 결과 없음' 이 아니다
        self._show_no_match(bool(tagq or textq) and bool(files) and not any(not it.isHidden() for it in files),
                            (text or "").strip())

    NO_MATCH_TEXT = tr_noop("‘{q}’ 에 맞는 파일이 이 목록에 없습니다.")

    def _show_no_match(self, on: bool, query: str = ""):
        """거르기 결과가 비면 목록 자리에 알림 한 줄(261107-9, 검색 SOT §5.1) — 빈 목록 옆에 앞서 연 파일이 남아 있어
        '못 찾았는데 화면은 그대로' 로 보였다. 바뀔 때 `filterEmptied` — 앱이 본문·썸네일을 비우고(사용자 결정 '비우기') 결과가 생기면 되돌린다."""
        lbl = self.__dict__.get("_no_match_lbl")
        if bool(on) != bool(self.__dict__.get("_no_match_on")):
            self._no_match_on = bool(on)
            self.filterEmptied.emit(bool(on))
        if not on:
            if lbl is not None:
                lbl.hide()
            return
        if lbl is None:
            from PyQt6.QtWidgets import QLabel
            lbl = QLabel(self.tree.viewport())
            lbl.setObjectName("treeNoMatch")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setWordWrap(True)
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lbl.setStyleSheet("color: palette(placeholder-text); padding: 12px;")
            self._no_match_lbl = lbl
        lbl.setText(tr(self.NO_MATCH_TEXT).format(q=query))
        vp = self.tree.viewport()
        lbl.setGeometry(0, 0, vp.width(), max(60, min(vp.height(), 120)))
        lbl.show()
        lbl.raise_()

    def _filter_text_recursive(self, item: QTreeWidgetItem, pq) -> bool:
        """책갈피 줄 — 긍정 낱말이 든 줄(또는 그런 자식이 있는 줄)만 보인다(261117-30, 검색 SOT §4.2). `pq` 는 `viewer.query.Query`."""
        if pq is None or pq.empty:
            ok = True
        else:
            pat = pq.pattern()
            ok = bool(pat and pat.search(item.text(0) or ""))
        child = False
        for i in range(item.childCount()):
            if self._filter_text_recursive(item.child(i), pq):
                child = True
        vis = ok or child
        item.setHidden(not vis)
        return vis

    # --- 활성화 -----------------------------------------------------------

    def _on_activated(self, item: QTreeWidgetItem, _column: int = 0):
        if item is None or item.data(0, self.DATA_IS_TOC_PLACEHOLDER):
            return
        # 260611-9: 편집모드에서 Ctrl/Shift+클릭은 '다중 선택' 제스처 → 메인 이동을 하지 않음.
        #   (이동하면 select_for_page 가 setCurrentItem 으로 다중 선택을 깨뜨려 다중선택 실패)
        from PyQt6.QtWidgets import QApplication
        mods = QApplication.keyboardModifiers()
        # 260825-5: Ctrl/Shift+클릭 = 다중 선택 제스처 → 메인 이동 안 함(보기·편집 공통).
        if (mods & (Qt.KeyboardModifier.ControlModifier
                    | Qt.KeyboardModifier.ShiftModifier)):
            return
        mem = item.data(0, self.DATA_ZIP_MEMBER)
        if mem:                                          # 261106-5(§4.24.1): zip 안 PDF — 앱이 캐시로 꺼내 본문에
            self.zipMemberActivated.emit(str(mem[0]), str(mem[1]))
            return
        path = item.data(0, self.DATA_FILE)
        if self._is_zip_path(path) and not self._photo_on():
            item.setExpanded(not item.isExpanded())      # PDF 모드 zip 줄은 펼치기/접기(본문에 zip 을 열지 않는다)
            return
        quick = False
        if not self._photo_on() and self._keep_collapsed(item):
            item.setExpanded(True)                       # 261114-3(§4.7.3): 모두 접기 상태 — Enter·마우스 누름 때만 펼친다(→ 는 Qt 기본)
        elif path and not self._photo_on():
            try:                                         # 261114-5(응답성 SOT §4.7 ⑤): 가벼운 넘김이면 누름도 표지 먼저
                from viewer import perf_mode
                quick = perf_mode.is_lite()
            except Exception:
                quick = False
        # 261205-54(열람 이력 SOT §3): 파일 줄(목차 줄이 아님)은 쪽을 정하지 않은 열기 — 앱이 지난번 본 쪽에서 연다
        resume = self._is_file_row(item)
        # 260606-4: 편집 모드에서도 선택 시 해당 책갈피 위치로 메인 이동
        if self._edit_mode:
            if path:
                self._emit_nav(path, item.data(0, self.DATA_PAGE) or 0, quick=quick, resume=resume)
            return
        if not path:
            # 가지 노드면 펼치기/접기
            item.setExpanded(not item.isExpanded())
            return
        self._emit_nav(path, item.data(0, self.DATA_PAGE) or 0, quick=quick, resume=resume)

    def last_nav_resume(self) -> bool:
        """261205-54: 지금 내보내는 이동이 파일 줄 누름인가(열람 이력 SOT §3) — `bookmarkActivated` 를 받는 동안만 참."""
        return bool(self.__dict__.get("_last_nav_resume", False))

    def _emit_nav(self, path, page, quick: bool = False, resume: bool = False):
        """260611-61: 클릭의 이중 발화를 1회로 합치고, 선택 하이라이트가 먼저
        그려진 뒤 이동(+암호창)이 뜨도록 지연 발행.
        261114-5(응답성 SOT §4.7 ⑤): `quick` = 파일 옮김 '표지 먼저' — 앱이 `last_nav_quick()` 으로 읽는다.
        보통 이동(클릭·Enter)은 모아 둔 표지 먼저 옮김을 버린다."""
        if not quick:
            self._quick_cancel()
            if not getattr(self.tree, "_key_nav", False):
                self.nav_by_key = False              # 261211-207(입력 SOT §3.2.8): 누른 이동
        self.__dict__["_pending_nav_v"] = (path, int(page or 0), bool(quick), bool(resume))
        if not self._nav_scheduled:
            self._nav_scheduled = True
            QTimer.singleShot(0, self._flush_nav)

    @property
    def _pending_nav(self):
        return self.__dict__.get("_pending_nav_v")

    @_pending_nav.setter
    def _pending_nav(self, v):
        """앱·사진·가상 프린터가 `None` 을 넣어 예약한 이동을 버린다 — 모아 둔 표지 먼저 옮김(261114-5)도 함께 버린다."""
        self.__dict__["_pending_nav_v"] = v
        if v is None:
            self._quick_cancel()

    def _flush_nav(self):
        self._nav_scheduled = False
        nav = self.__dict__.get("_pending_nav_v")
        self.__dict__["_pending_nav_v"] = None          # 모아 둔 표지 먼저 옮김은 그대로 둔다(그 사이 새로 눌렀을 수 있다)
        if nav:
            self._last_nav_quick = bool(nav[2]) if len(nav) > 2 else False
            self._last_nav_path = str(nav[0])
            self.__dict__["_last_nav_resume"] = bool(nav[3]) if len(nav) > 3 else False
            try:
                self.bookmarkActivated.emit(nav[0], int(nav[1]))
            finally:
                self._last_nav_quick = False
                self.__dict__["_last_nav_resume"] = False

    # ---- 261114-5(응답성 SOT §4.7 ⑤, 사용자 지시·결정): 파일 옮김 — 잇단 옮김 모으기 + 표지 먼저 ----
    QUICK_HOLD_MS = 250       # 앞 옮김 뒤 이 안에 온 옮김은 모은다(마지막 것만)
    QUICK_SETTLE_MS = 130     # 모은 옮김은 키가 이만큼 멈추면 연다

    def last_nav_quick(self) -> bool:
        """지금 내보내는 `bookmarkActivated` 가 '표지 먼저' 옮김인가 — 신호를 받는 그 자리에서만 참."""
        return bool(self.__dict__.get("_last_nav_quick"))

    def _quick_eligible(self, item, path) -> bool:
        """표지 먼저로 옮기나 — '모두 접기' 상태의 접힌 파일 줄, 또는 **다른 파일**로 옮길 때 그것이 키(↑↓·Home/End 등)이거나
        가벼운 넘김이면. 261115-12(사용자 결정 '키보드 이동엔 항상') — 종전 261114-5 는 '모두 접기 상태 + 느린 PC' 에만이었다.
        마우스 누름·Enter 는 종전대로 바로 다 연다."""
        if not path or self._photo_on():
            return False
        if self._keep_collapsed(item):
            return True
        if not getattr(self.tree, "_key_nav", False):
            try:
                from viewer import perf_mode
                if not perf_mode.is_lite():
                    return False
            except Exception:
                return False
        from viewer.pathutil import norm_key
        last = self.__dict__.get("_last_nav_path")
        return not last or norm_key(str(last)) != norm_key(str(path))

    def _quick_nav(self, path, page, resume: bool = False) -> None:
        """잇단 옮김은 마지막 것만 — 앞 옮김 뒤 `QUICK_HOLD_MS` 가 지났으면 곧바로, 아니면 키가 `QUICK_SETTLE_MS` 멈출 때(사용자 결정 '멈춘 파일만 열기')."""
        import time as _t
        now = _t.monotonic()
        tmr = self.__dict__.get("_quick_timer")
        if tmr is None:
            tmr = self._quick_timer = QTimer(self)
            tmr.setSingleShot(True)
            tmr.timeout.connect(self._quick_fire)
        if not tmr.isActive() and (now - self.__dict__.get("_quick_last_t", -1e9)) * 1000.0 >= self.QUICK_HOLD_MS:
            self._quick_last_t = now
            self._emit_nav(path, page, quick=True, resume=resume)
            return
        self._quick_pend = (path, int(page or 0), bool(resume))
        tmr.start(self.QUICK_SETTLE_MS)

    def _quick_fire(self) -> None:
        pend = self.__dict__.pop("_quick_pend", None)
        if pend is not None:
            import time as _t
            self._quick_last_t = _t.monotonic()
            self._emit_nav(pend[0], pend[1], quick=True, resume=bool(pend[2]) if len(pend) > 2 else False)

    def _quick_cancel(self) -> None:
        tmr = self.__dict__.get("_quick_timer")
        if tmr is not None:
            tmr.stop()
        self.__dict__.pop("_quick_pend", None)

    def _on_current_changed(self, cur, _prev):
        """260611-60: 선택 항목 변경 시(키보드 이동 포함) 파일/페이지로 이동.
        편집모드의 Ctrl/Shift 다중선택 제스처와 프로그램적 선택(blockSignals)은 제외."""
        if cur is None:
            return
        self._bm_cache_unit(cur)             # 261012-10: 고치기 전 모양(되돌리기 기준)
        from PyQt6.QtWidgets import QApplication
        mods = QApplication.keyboardModifiers()
        # 260825-5: Ctrl/Shift 다중선택 제스처는 이동 제외(보기·편집 공통).
        if (mods & (Qt.KeyboardModifier.ControlModifier
                    | Qt.KeyboardModifier.ShiftModifier)):
            return
        path = cur.data(0, self.DATA_FILE)
        if self._is_zip_path(path) and not self._photo_on():
            return                                       # 261106-5(§4.24.1): PDF 모드 zip 줄은 본문에 열지 않는다
        if path and not cur.data(0, self.DATA_IS_TOC_PLACEHOLDER):
            self.nav_by_key = bool(getattr(self.tree, "_key_nav", False))   # 261211-207: ↑↓ 로 훑기 — 자리 하나만 남긴다
            resume = self._is_file_row(cur)              # 261205-54(열람 이력 SOT §3)
            if self._quick_eligible(cur, path):          # 261114-5(응답성 SOT §4.7 ⑤)
                self._quick_nav(path, cur.data(0, self.DATA_PAGE) or 0, resume=resume)
                return
            self._emit_nav(path, cur.data(0, self.DATA_PAGE) or 0, resume=resume)

    def _is_file_row(self, item) -> bool:
        """261205-54(열람 이력 SOT §3): 파일 줄(목차 줄이 아님) — 맨 위 줄이거나 폴더 묶음 줄의 자식."""
        if item is None or not item.data(0, self.DATA_FILE):
            return False
        par = item.parent()
        return par is None or bool(par.data(0, self.DATA_IS_FOLDER))

    # ---- 260606-4: 더블클릭 편집 / 우클릭 메뉴 / 변경 추적 ----------------
    DRAG_HOVER_MS = 600

    @staticmethod
    def _is_page_drag(md) -> bool:
        """끄는 것이 썸네일 쪽이거나 그림 파일(스크린샷 카드)인가 — 책갈피 끌기(제 항목)와 가른다."""
        if md is None:
            return False
        if md.hasFormat("application/x-polypdf-pages"):
            return True
        if md.hasUrls():
            from viewer.image_page import is_image_path
            return any(u.isLocalFile() and is_image_path(u.toLocalFile()) for u in md.urls())
        return False

    def eventFilter(self, obj, event):
        from PyQt6.QtCore import QEvent
        if obj is self.tree.viewport() and event.type() in (
                QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop, QEvent.Type.DragLeave):
            if event.type() == QEvent.Type.DragLeave:
                self._drag_hover_timer.stop()
                self._drag_hover_item = None
                return False
            if self.tree._own_drag(event.mimeData()):
                self._drag_hover_timer.stop()    # 261117-3(§4.7.30): 제가 끄는 파일(사진) — 머묾 열기도 놓기도 없다
                self._drag_hover_item = None
                event.ignore()
                return True
            if not self._is_page_drag(event.mimeData()):
                return False                     # 책갈피 옮기기 등 — 종전대로
            if event.type() == QEvent.Type.Drop:
                self._drag_hover_timer.stop()
                event.ignore()                   # 책갈피창에는 놓지 않는다 — 썸네일에 놓는다
                return True
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()                       # 계속 움직임을 받으려고(놓기는 위에서 거절)
            it = self.tree.itemAt(event.position().toPoint())
            if it is not None and it.data(0, self.DATA_FILE) and not it.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                if it is not self._drag_hover_item:
                    self._drag_hover_item = it
                    self._drag_hover_timer.start()
            else:
                self._drag_hover_item = None
                self._drag_hover_timer.stop()
            return True
        return super().eventFilter(obj, event)

    def _drag_hover_fire(self) -> None:
        it = self._drag_hover_item
        if it is None:
            return
        try:
            path = str(it.data(0, self.DATA_FILE) or "")
            pg = it.data(0, self.DATA_PAGE)
            self.dragHoverOpen.emit(path, int(pg) if pg is not None else 0)
        except RuntimeError:
            pass                                 # 그 사이 목록이 다시 그려졌다

    # ── 저장 안 한 책갈피 고침 — 파일마다 (261211-225, 책갈피창·저장 SOT §4.7.21·§4.7.33) ──
    #   `_dirty` 는 '이 창에 저장 안 한 책갈피 고침이 있나'. 어느 파일인지는 **그 파일 줄**로 든다 — 이름을 바꾸거나 옮겨도 따라가고,
    #   그 줄을 디스크에서 다시 읽으면(`_refresh_file_toc`) 빠진다. [저장] 은 한 파일만 쓰므로 나머지는 '저장 안 됨' 으로 남는다.
    @property
    def _dirty(self) -> bool:
        return bool(self.__dict__.get("_dirty_any")) or bool(self.__dict__.get("_edit_hold")) or bool(self._edited_rows())

    @_dirty.setter
    def _dirty(self, on) -> None:
        self.__dict__["_dirty_any"] = bool(on)       # 어느 파일인지 모르는 고침(줄을 못 찾았을 때)
        if not on:
            self.__dict__["_edited"] = []
            self.__dict__["_edit_hold"] = {}

    def _edited_rows(self) -> list:
        from PyQt6 import sip
        rows = self.__dict__["_edited"] = [it for it in self.__dict__.get("_edited") or [] if not sip.isdeleted(it)]
        return [it for it in rows if it.treeWidget() is self.tree]       # 옮기느라 잠깐 떼어 둔 줄은 잊지 않는다

    def _note_edited(self, unit) -> None:
        self.__dict__["_dirty_any"] = False
        if not any(it is unit for it in self._edited_rows()):
            self.__dict__["_edited"].append(unit)

    def edited_paths(self) -> list:
        """저장 안 한 책갈피 고침이 있는 파일들."""
        held = [h["path"] for h in (self.__dict__.get("_edit_hold") or {}).values()]
        return list(dict.fromkeys([str(it.data(0, self.DATA_FILE)) for it in self._edited_rows()] + held))

    # 261211-227(§4.7.21): 목록을 다시 그려도(정렬·보기 바꾸기, 파일 복사·이동, 폴더 이름 변경, 파일 더하기) 저장 안 한 고침은 남는다 —
    #   고친 파일 줄의 책갈피를 떼어 들고 있다가 새 줄에 되붙인다. 버릴 때는 `_dirty = False` 를 **먼저** 부른다.
    def _hold_edits(self) -> None:
        if getattr(self, "_mode", "") == "json":          # 줄 구조가 파일 안팎으로 섞인다 — 다시 읽는 일이 없는 모드
            return
        from viewer.pathutil import norm_key
        hold = self.__dict__.setdefault("_edit_hold", {})
        with self._quiet_tree():
            for it in self._edited_rows():
                path = str(it.data(0, self.DATA_FILE))
                stack, opened = [it.child(i) for i in range(it.childCount())], []
                while stack:
                    c = stack.pop()
                    if c.isExpanded():
                        opened.append(c)
                    stack.extend(c.child(i) for i in range(c.childCount()))
                hold[norm_key(path)] = {"path": path, "open": it.isExpanded(), "opened": opened, "kids": it.takeChildren()}
        self.__dict__["_edited"] = []

    def _put_held_edits(self) -> None:
        hold, self.__dict__["_edit_hold"] = self.__dict__.get("_edit_hold") or {}, {}
        for h in hold.values():
            unit = self._unit_for_path(h["path"])
            if unit is None:                              # 그 파일이 이 목록에 없다 — 목록을 바꾸는 길은 먼저 묻는다(§4.7.33)
                continue
            with self._quiet_tree():
                unit.takeChildren()
                unit.addChildren(h["kids"])
                unit.setData(0, self.DATA_TOC_LOADED, True)
                unit.setData(0, self.DATA_TOC_UNREAD, False)
                unit.setExpanded(h["open"])
                for c in h["opened"]:
                    c.setExpanded(True)
            self.__dict__.setdefault("_edited", []).append(unit)

    def follow_moved(self, pairs) -> None:
        """이름 변경·이동(`filesRelocated` 한 길) — 고침이 있는 파일 줄을 새 경로로. 목록을 다시 그리기 **전에** 부른다(이미 새 경로면 그대로)."""
        from viewer.pathutil import norm_key
        hold = self.__dict__.get("_edit_hold") or {}
        rows = {norm_key(str(it.data(0, self.DATA_FILE))): it for it in self._edited_rows()}
        if not rows and not hold:
            return
        for old, new in pairs:
            k = norm_key(str(old)) if old else ""
            if k in hold:
                h = hold.pop(k)
                h["path"] = str(new)
                stack = list(h["kids"])
                hold[norm_key(str(new))] = h
            elif k in rows:
                it = rows[k]
                stack = [it]
            else:
                continue
            with self._quiet_tree():
                if k in rows:
                    it.setText(0, Path(new).stem)
                    it.setData(0, self.DATA_BASELABEL, Path(new).stem)
                    if it.toolTip(0) == str(old):
                        it.setToolTip(0, str(new))
                while stack:
                    c = stack.pop()
                    if norm_key(str(c.data(0, self.DATA_FILE) or "")) == k:
                        c.setData(0, self.DATA_FILE, str(new))
                    stack.extend(c.child(i) for i in range(c.childCount()))
            swap = lambda p: Path(new) if norm_key(str(p)) == k else p                # noqa: E731 — 이 창의 목록도
            self._pdfs_flat = [swap(p) for p in self._pdfs_flat]
            if getattr(self, "_file_list", None):
                self._file_list = [swap(p) for p in self._file_list]

    def is_edited(self, path) -> bool:
        from viewer.pathutil import norm_key
        k = norm_key(str(path))
        return bool(self.__dict__.get("_dirty_any")) or any(norm_key(p) == k for p in self.edited_paths())

    def toc_changed(self, path) -> bool:
        """이 창에서 그 파일의 책갈피를 고쳤나(261211-246). '저장 안 됨' 표시(`is_edited`) · 고친 창을 따라간 줄 · 파일에서 읽은 때와 달라진 줄
        (표시를 빠뜨린 길이 있어도 고침을 잃지 않게). **디스크와 다르다는 것만으로는 고친 것이 아니다** — 그사이 다른 곳에서 고쳤을 수 있다."""
        if self.is_edited(path):
            return True
        unit = self._unit_for_path(path)
        if unit is None:
            return False
        if str(unit.data(0, self.DATA_FILE)) in self.__dict__.get("_mirror_paths", ()):
            return True
        rows, was = self._toc_rows_of(unit), unit.data(0, self.DATA_TOC_READ)
        return rows is not None and was is not None and repr(rows) != was

    def forget_edited(self, path) -> None:
        """그 파일의 고침이 파일에 들어갔다(또는 디스크로 다시 읽었다)."""
        from viewer.pathutil import norm_key
        k = norm_key(str(path))
        self.__dict__["_dirty_any"] = False
        unit = self._unit_for_path(path)
        if unit is not None and unit.data(0, self.DATA_TOC_READ) is not None:
            unit.setData(0, self.DATA_TOC_READ, repr(self._toc_rows_of(unit)))       # 261211-246: 지금 줄이 곧 파일의 것
        self.__dict__["_edited"] = [it for it in self._edited_rows() if norm_key(str(it.data(0, self.DATA_FILE))) != k]
        (self.__dict__.get("_edit_hold") or {}).pop(k, None)

    def save_edited(self) -> bool:
        """고친 파일을 **모두** [저장] — 하나라도 저장하지 못했으면 False(고침은 남는다). 본문 파일 먼저(쪽 편집과 같은 저장에)."""
        paths = sorted(self.edited_paths(), key=lambda p: not self._is_main_file(p))
        if not paths:
            return not self._dirty or (self._op_save(quiet=True) is not False and not self._dirty)
        for p in paths:
            if self._op_save(p, quiet=True) is False or self.is_edited(p):
                return False
        return True

    def _toc_rows_of(self, item):
        """그 줄의 책갈피 [(제목, 쪽 1-based, 레벨)] — 아직 읽지 않았거나 읽지 못했으면 **None(모름)**, 정말 비었으면 [] (261211-224)."""
        out: list = []
        self._walk_collect(item, 0, out)
        if not out and (not item.data(0, self.DATA_TOC_LOADED) or item.data(0, self.DATA_TOC_UNREAD)):
            return None
        return out

    def toc_rows_for_save(self, path):
        """저장할 때 이 창이 아는 그 파일의 책갈피 — 줄이 없거나 모르면 None(책갈피창·저장 SOT §4.7.13)."""
        from viewer.pathutil import norm_key
        held = (self.__dict__.get("_edit_hold") or {}).get(norm_key(str(path)))
        if held is not None:                             # 목록을 다시 그리는 중 — 들고 있는 것이 이 창의 값(261211-227)
            tmp = QTreeWidgetItem([""])
            tmp.setData(0, self.DATA_FILE, held["path"])
            tmp.addChildren(held["kids"])
            out: list = []
            self._walk_collect(tmp, 0, out)
            held["kids"] = tmp.takeChildren()
            return out
        unit = self._unit_for_path(path)
        return None if unit is None else self._toc_rows_of(unit)

    def _units_of(self, items) -> list:
        """그 책갈피들이 든 파일 줄(겹치지 않게) — 떼기 **전에** 부른다(떼면 현재 줄이 이웃 파일로 옮겨 간다)."""
        out: list = []
        for it in items or []:
            u = self._bm_unit(it)
            if u is not None and not any(x is u for x in out):
                out.append(u)
        return out

    def _mark_dirty(self, units=None):
        """책갈피를 고쳤다. `units` = 고친 파일 줄들(여러 파일일 수 있거나 현재 줄이 옮겨 갔을 때) — 없으면 현재 줄의 파일."""
        if not units and self._bm_unit(self.tree.currentItem()) is None:
            self._dirty = True
        self._bm_record()                    # 261012-10(§4.6.8)
        for u in units or [None]:
            self._emit_changed(u)

    # ===== 261117-3(책갈피창·저장 SOT §4.7.30, 사용자 지시·결정 A·가): 파일 줄 → 파일 탐색기 =====
    MOVE_WATCH_S = 600          # 이동(Shift) 뒤 원본이 없어지는지 배경에서 지켜보는 최대 시간(드라이브 넘어 큰 파일 이동)

    def _drag_paths(self) -> list:
        """끌어낼 파일들 — 누른 줄이 파일 줄이면 고른 파일 줄들(누른 줄이 고른 것에 없으면 그 줄 하나). 실제 파일만
        (zip 안·휴대 장치 사진·자리 줄은 빠진다 — 가상 파일을 만들지 않는다)."""
        it = self.tree.currentItem()
        if it is None or not self._is_file_node(it) or it.data(0, self.DATA_IS_TOC_PLACEHOLDER):
            return []
        sel = [x for x in self.tree.selectedItems() if self._is_file_node(x)]
        nodes = sel if it in sel else [it]
        out = []
        for n in nodes:
            p = str(n.data(0, self.DATA_FILE) or "")
            try:
                if p and os.path.isfile(p):
                    out.append(p)
            except (OSError, ValueError):
                pass
        return out

    def _start_file_drag(self) -> bool:
        """`_EditableTree.startDrag` 이 부른다 — 보기 모드의 파일 줄이면 셸 끌기로 맡고 True(트리 안 끌기는 하지 않는다).
        그냥 끌기 = 복사, Shift = 이동(놓는 순간 그 파일을 앱이 놓는다). 복사·이동은 탐색기가 자기 스레드에서 —
        이 함수는 놓거나 취소하면 곧바로 돌아온다(메인이 복사를 기다리지 않는다, 응답성 SOT §4.8)."""
        if self._edit_mode:
            return False                         # 편집 모드 = 트리 안 끌기(종전)
        it = self.tree.currentItem()
        if it is None or not self._is_file_node(it):
            return True                          # 보기 모드의 책갈피 줄 — 끌지 않는다
        paths = self._drag_paths()
        if paths:
            self.drag_out(paths)
        return True

    def drag_out(self, paths) -> dict:
        """261117-7: 파일들을 앱 밖으로 끄는 한 길 — 책갈피창 파일 줄(`_start_file_drag`)과 사진 썸네일 줄이 부른다(사용자 결정 D2:
        그냥 = 복사, Shift = 이동). 놓는 순간 Shift 면 본문이 연 그 파일만 먼저 놓고, 이동이면 원본이 없어지는지 배경에서 봐
        이 책갈피창의 한 길(`_on_file_drag_moved` → 줄 빼기·`fileOpCompleted(old, "")`)로, 아니면 놓았던 파일을 다시 연다.
        놓거나 취소하면 곧바로 돌아온다(복사·이동은 탐색기가). 돌려줌: `shell_drag.drag_files` 의 결과(못 끌면 result 'error')."""
        from viewer import shell_drag
        paths = [str(p) for p in paths or []]
        if not paths or not shell_drag.available():
            return {"result": "error", "shift": False, "effect": 0, "async": False}
        drag = {"paths": paths, "released": [], "done": False}

        def on_move(ps):
            # 이동은 본문이 연 파일이면 막힌다 — 놓기 전에 그 파일만 놓는다(휴지통 길과 같은 핸드셰이크). 앱의 놓음 기억은
            #   하나라(`_released_state` — 부를 때마다 새로) 연 파일 하나만 부른다
            from viewer.pathutil import norm_key
            cur = self._open_file_now()
            for p in ps:
                if cur and norm_key(str(p)) == norm_key(str(cur)):
                    self.releaseFileRequested.emit(p)
                    drag["released"].append(p)

        try:
            hwnd = int(self.tree.window().winId())
        except Exception:
            hwnd = 0
        from viewer import icloud_photos
        only = {}
        if icloud_photos.pick(paths):               # 261211-232(사진 보기 SOT §4.41.1): 놓는 곳은 앱이 묻지 못한다 — iCloud 사진은 복사만 내놓는다
            only = {"effects": shell_drag.DROPEFFECT_COPY}
            self._notice(tr("iCloud 사진은 끌어서 복사만 됩니다 — 옮기려면 우클릭 '폴더로 이동' 을 쓰세요(아이폰에서도 지워집니다)."))
        r = shell_drag.drag_files(paths, hwnd, on_move, lambda eff, d=drag: self._fileDragDone.emit(d, int(eff)), **only)
        drag.update(r)
        if r.get("result") == "drop" and (r.get("shift") or (r.get("effect", 0) & shell_drag.DROPEFFECT_MOVE)):
            self._watch_moved(drag)              # 끝은 배경 확인이 알린다
        elif drag["released"]:
            self._fileDragMoved.emit(drag, [], list(drag["paths"]))   # 이동이 아니었다 — 놓았던 파일을 다시 연다
        return r

    def _on_file_drag_done(self, drag, eff) -> None:
        drag["done"] = True                      # 대상이 끝을 알렸다(비동기 EndOperation 또는 곧바로) — 배경 확인이 곧 마무리

    def _watch_moved(self, drag) -> None:
        """이동 뒤 원본이 없어지는지 배경에서 본다(탐색기는 놓은 곳을 알려 주지 않는다). 메인은 stat 하지 않는다."""
        import threading, time as _t
        paths = list(drag["paths"])
        cap = float(self.MOVE_WATCH_S)

        from viewer import shell_drag

        def run():
            t0 = _t.monotonic()
            settle = None
            idle = 0
            while True:
                gone = [p for p in paths if not os.path.exists(p)]
                if len(gone) == len(paths):
                    break
                if drag.get("done"):
                    settle = settle or _t.monotonic()
                    if _t.monotonic() - settle > 2.0:     # 끝났다고 한 뒤 2초 — 남은 것은 옮기지 않았다(취소·실패·충돌 건너뜀)
                        break
                # 끝 알림(EndOperation)이 오지 않는 대상도 있다(실측 — 셸 놓기 대상이 같은 프로세스일 때) → 3초 뒤부터 남은 원본을
                #   아무도 열고 있지 않은 채 2초(4번)가 지나면 옮기는 중이 아니다(드라이브를 넘는 이동은 복사 동안 원본을 연다)
                left = [p for p in paths if p not in gone]
                if _t.monotonic() - t0 > 3.0 and left and not any(shell_drag.in_use(p) for p in left):
                    idle += 1
                    if idle >= 4:
                        break
                else:
                    idle = 0
                if _t.monotonic() - t0 > cap:
                    break
                _t.sleep(0.5)
            gone = [p for p in paths if not os.path.exists(p)]
            self._fileDragMoved.emit(drag, gone, [p for p in paths if p not in gone])

        threading.Thread(target=run, name="bm-drag-move-watch", daemon=True).start()

    def _on_file_drag_moved(self, drag, gone, stayed) -> None:
        """이동 결과 — 없어진 파일은 삭제와 같은 한 길(`fileOpCompleted(old, "")` — 목록·본문), 그대로면 놓았던 파일을 다시 연다."""
        from viewer.pathutil import norm_key
        released = {norm_key(p) for p in drag.get("released") or []}
        keys = {norm_key(p): p for p in gone}
        for node in list(self._iter_file_nodes()):
            d = node.data(0, self.DATA_FILE)
            if d and norm_key(str(d)) in keys:
                self._take_node(node)
                if self._mode == "flat":
                    self._pdfs_flat = [q for q in self._pdfs_flat if norm_key(str(q)) != norm_key(str(d))]
        for p in gone:
            self.fileOpCompleted.emit(str(p), "")
        for p in stayed:
            if norm_key(p) in released:
                self.fileOpCompleted.emit(str(p), str(p))   # 옮기지 않았다 — 원본 다시 열기
        if gone:
            self._notice(tr("파일 {n}개를 옮겼습니다").format(n=len(gone)))

    def _drop_allowed(self, items, dest) -> bool:
        """261116-3(책갈피창·저장 SOT §4.7.28, 사용자 지시): 끈 줄들을 `dest` 아래(None = 맨 위)에 놓아도 되나 — 판정 한 곳.
        책갈피는 같은 파일의 파일 줄이나 그 파일 안 책갈피 아래로만, 파일 줄은 파일·책갈피 아래로는 안 된다."""
        dest_file = self._file_node_of(dest) if dest is not None else None
        for it in items or []:
            if it is None or it.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                continue
            if self._is_file_node(it):
                if dest_file is not None:
                    return False                     # 파일이 다른 파일·책갈피 아래로(폴더 줄 아래는 종전대로)
                continue
            own = self._file_node_of(it)
            if own is None:
                continue                             # 폴더 줄 등 — 종전대로
            if dest_file is not own:
                return False                         # 그 파일 밖(파일 목록 단계·다른 파일)
        return True

    def _on_tree_dropped(self):
        if self._edit_mode:
            self._mark_dirty()

    # ===== 261019-3(마스터 §4.7.21, 사용자 지시): 2단 보기 — 같은 파일이면 두 책갈피창이 같은 책갈피 =====
    def _emit_changed(self, item=None) -> None:
        if getattr(self, "_mirroring", False):
            return
        unit = self._bm_unit(item if item is not None else self.tree.currentItem())
        if unit is not None and unit.data(0, self.DATA_FILE):
            self._note_edited(unit)
            self.bookmarksChanged.emit(str(unit.data(0, self.DATA_FILE)))

    def _unit_for_path(self, path):
        """그 경로(표준 비교 키)의 파일 행 — 없으면 None."""
        from viewer.pathutil import norm_key
        k = norm_key(str(path))
        for it in self._iter_file_nodes():
            d = it.data(0, self.DATA_FILE)
            if d and norm_key(str(d)) == k:
                return self._bm_unit(it)
        return None

    def mirror_file_from(self, other, path) -> bool:
        """다른 책갈피창(`other`)의 그 파일 책갈피를 이 창의 같은 파일 행에 그대로 옮긴다. 이 창에 그 파일이 없으면 아무것도 안 한다.
        이 창의 저장 안 됨 표시(`_dirty`)는 바꾸지 않는다 — 고친 창이 저장·취소를 맡고, 끝나면 이 창은 디스크로 다시 읽는다."""
        mine = self._unit_for_path(path)
        src = other._unit_for_path(path) if other is not None else None
        if mine is None or src is None or mine is src:
            return False
        snap = other._bm_snapshot(src)
        self._mirroring = True
        try:
            with self._quiet_tree():
                expanded = mine.isExpanded()
                mine.takeChildren()
                for c in self._bm_items_from(snap[1]):
                    mine.addChild(c)
                mine.setData(0, self.DATA_TOC_LOADED, True)
                mine.setData(0, self.DATA_TOC_UNREAD, src.data(0, self.DATA_TOC_UNREAD))
                mine.setExpanded(expanded)       # 따라간 창의 펼침은 그대로(접어 둔 파일을 펼치지 않는다)
            self.__dict__.setdefault("_bm_cache", {})[str(mine.data(0, self.DATA_FILE))] = snap
            self.__dict__.setdefault("_mirror_paths", set()).add(str(mine.data(0, self.DATA_FILE)))
        finally:
            self._mirroring = False
        return True

    def reload_mirrored(self, paths=None) -> None:
        """따라간 파일(또는 `paths`)의 책갈피를 디스크에서 다시 읽는다 — 고친 창이 저장·취소한 뒤."""
        want = set(self.__dict__.get("_mirror_paths", set())) if paths is None else {str(p) for p in paths}
        with self._quiet_tree():                 # 261019-3(점검): 현재 항목이 떼어져도 이 창 본문이 움직이지 않게
            for p in want:
                unit = self._unit_for_path(p)
                if unit is not None:
                    self._refresh_file_toc(unit)
        if paths is None:
            self.__dict__["_mirror_paths"] = set()
        else:
            self.__dict__.setdefault("_mirror_paths", set()).difference_update(want)

    # ===== 261012-10(마스터 §4.6.8 2단계): 책갈피 편집 되돌리기 — 파일 단위 스냅숏 =====
    #   책갈피 고침(추가·삭제·이름·레벨·이동·정렬·끌어 놓기)은 모두 `_mark_dirty`/`_on_tree_dropped` 로 끝난다.
    #   바뀌기 전 모양은 그 파일 행을 처음 고를 때(누름·현재 항목 바뀜·편집 모드 켬) 떠 두고, 고친 뒤 앞뒤를
    #   `bookmarksUndoable(파일, 전, 후)` 로 앱에 넘긴다 — 앱의 편집 기록이 되돌릴 때 `restore_bookmarks` 를 부른다.
    def _bm_unit(self, item):
        """그 항목이 속한 '파일 행' — 같은 파일 경로를 가진 가장 위 조상(폴더·json 모드 모두). 없으면 None."""
        if item is None:
            return None
        path = item.data(0, self.DATA_FILE)
        if not path:
            return None
        unit = item
        p = item.parent()
        while p is not None and p.data(0, self.DATA_FILE) == path:
            unit = p
            p = p.parent()
        return unit

    def _bm_find_unit(self, path):
        for it in self._iter_file_nodes():
            if str(it.data(0, self.DATA_FILE) or "") == str(path):
                return self._bm_unit(it)
        return None

    def _bm_snapshot(self, unit):
        """(비교용 서명, 자식들을 Qt 직렬화한 바이트). 서명은 글·쪽·깊이 — 같으면 바뀐 것이 없다.
        바이트로 두는 까닭: 기록이 값을 깊은 복사하는데 Qt 항목 객체는 복사되지 않는다. 항목의 모든 역할(글·쪽·아이콘·색)이 담긴다."""
        from PyQt6.QtCore import QByteArray, QDataStream, QIODevice
        sig = []
        ba = QByteArray()
        ds = QDataStream(ba, QIODevice.OpenModeFlag.WriteOnly)

        def walk(node, depth):
            ds.writeInt32(node.childCount())
            for i in range(node.childCount()):
                ch = node.child(i)
                sig.append((ch.text(0), ch.data(0, self.DATA_PAGE), depth,
                            bool(ch.data(0, self.DATA_IS_TOC_PLACEHOLDER))))
                ch.write(ds)
                walk(ch, depth + 1)
        walk(unit, 0)
        return (tuple(sig), bytes(ba))

    @staticmethod
    def _bm_items_from(data: bytes) -> list:
        from PyQt6.QtCore import QByteArray, QDataStream, QIODevice
        # 261019-3: 바이트 배열을 변수에 붙들어 둔다 — `QDataStream(QByteArray(data))` 처럼 임시로 넘기면 파이썬이 곧바로
        #   지워, 스트림이 해제된 메모리를 읽었다(뒤쪽 항목 제목이 비거나 프로그램이 죽음 — 2단 따라가기 시험에서 8번에 1~2번).
        buf = QByteArray(data)
        ds = QDataStream(buf, QIODevice.OpenModeFlag.ReadOnly)

        def read_children(parent):
            out = []
            for _ in range(ds.readInt32()):
                it = QTreeWidgetItem()
                it.read(ds)
                for c in read_children(it):
                    it.addChild(c)
                out.append(it)
            return out
        return read_children(None)

    def _bm_cache_unit(self, item) -> None:
        if not self._edit_mode:
            return
        unit = self._bm_unit(item)
        if unit is None:
            return
        cache = self.__dict__.setdefault("_bm_cache", {})
        key = str(unit.data(0, self.DATA_FILE))
        if key not in cache:
            cache[key] = self._bm_snapshot(unit)

    def _bm_record(self) -> None:
        """고친 뒤 — 지금 항목의 파일 행 앞뒤를 앱에 넘기고 기준을 새로 잡는다."""
        if getattr(self, "_bm_restoring", False):
            return
        unit = self._bm_unit(self.tree.currentItem())
        if unit is None:
            return
        cache = self.__dict__.setdefault("_bm_cache", {})
        key = str(unit.data(0, self.DATA_FILE))
        after = self._bm_snapshot(unit)
        before = cache.get(key)
        cache[key] = after
        if before is not None and before[0] != after[0]:
            self.bookmarksUndoable.emit(key, before, after)

    def bm_reset_history(self) -> None:
        """기준을 비운다 — 다시 읽기·편집 모드 켬/끔·취소 때."""
        self.__dict__["_bm_cache"] = {}
        if self._edit_mode:
            self._bm_cache_unit(self.tree.currentItem())

    # 261211-208(책갈피창·저장 SOT §4.7.32): 되살리기 — 스냅숏(Qt 직렬화) 대신 읽을 수 있는 값으로 남기고 다시 단다
    def bookmarks_of(self, path):
        """그 파일 행의 책갈피 [[제목, 쪽(1부터), 깊이(0부터)], …] — 행이 없거나 아직 읽지 않았으면 None."""
        out = self.toc_rows_for_save(path)
        return None if out is None else [list(x) for x in out]

    def put_bookmarks(self, path, rows) -> bool:
        """그 파일 행의 책갈피를 `bookmarks_of` 값으로 바꾸고 저장 안 됨으로 둔다. 행이 아직 없으면 False."""
        unit = self._unit_for_path(path)
        if unit is None:
            return False
        with self._quiet_tree():
            unit.takeChildren()
            unit.addChild(QTreeWidgetItem([""]))          # `_fill_toc` 가 떼는 자리 줄
            self._fill_toc(unit, 0, unit.data(0, self.DATA_FILE), [(int(d) + 1, t, int(p)) for t, p, d in rows])
            unit.setExpanded(True)
        self._emit_changed(unit)
        return True

    def restore_bookmarks(self, path, snap) -> bool:
        """되돌리기·다시실행 — 그 파일 행의 자식을 스냅숏으로 바꾼다(파일 행은 그대로)."""
        unit = self._bm_find_unit(path)
        if unit is None or snap is None:
            return False
        self._bm_restoring = True
        try:
            self.tree.blockSignals(True)
            was = unit.isExpanded()
            unit.takeChildren()
            for c in self._bm_items_from(snap[1]):
                unit.addChild(c)
            unit.setExpanded(was or not self.is_collapse_all_mode())   # 261114-12(§4.7.3): 모두 접기 상태면 펼침은 그대로
            self.tree.setCurrentItem(unit)
        finally:
            self.tree.blockSignals(False)
            self._bm_restoring = False
        self.__dict__.setdefault("_bm_cache", {})[str(path)] = snap
        self._emit_changed(unit)                 # 261019-3: 되돌리기도 같은 파일의 다른 책갈피창에
        return True


    def ensure_edit_mode(self, what: str = "") -> bool:
        """261019-2(마스터 §4.7.0, 사용자 지시): **책갈피를 바꾸는 일은 편집 모드에서만**. 보기 모드면 켤지 묻고,
        예면 편집 모드를 켠 뒤 True(부른 쪽이 그 일을 이어서 한다), 아니오면 False(아무것도 바꾸지 않는다).
        종전에는 보기 모드에서도 책갈피가 바뀌어 '저장 안 됨' 인데 [저장] 단추가 숨어 있었다."""
        if self._edit_mode:
            return True
        head = (tr("'{what}' 은(는) 편집 모드에서만 할 수 있습니다.").format(what=what) if what
                else tr("책갈피는 편집 모드에서만 바꿀 수 있습니다."))
        if QMessageBox.question(self, tr("편집 모드"), head + "\n" + tr("편집 모드를 켜고 계속할까요?")) \
                != QMessageBox.StandardButton.Yes:
            return False
        self.btn_edit.setChecked(True)               # 사용자가 ✏ 를 누른 것과 같은 길(앱의 편집 시작 처리 포함)
        return bool(self._edit_mode)

    def _edit_item(self, item: Optional[QTreeWidgetItem]):
        """항목 종류에 맞는 편집 창(파일명 / 책갈피 제목·페이지).
        파일 이름 변경은 디스크 일이라 언제나, 책갈피는 편집 모드에서만(261019-2 `ensure_edit_mode`)."""
        if item is None or item.data(0, self.DATA_IS_TOC_PLACEHOLDER) or self._is_view_only():   # 261116-19: 보기만이면 이름 변경 없음
            return
        if self._is_file_node(item):
            self._edit_file_node(item)
            return
        if not self.ensure_edit_mode(tr("책갈피 이름 변경")):
            return
        target = self._target_file_item() or _top_of(item)
        if target is not None and target.data(0, self.DATA_FILE):
            self._edit_bookmark_node(item, target)
        else:
            QMessageBox.information(self, tr("안내"), tr("대상 PDF 파일을 알 수 없습니다."))

    def _on_double_clicked(self, item: QTreeWidgetItem, _column: int = 0):
        if not self._edit_mode:
            return
        self._edit_item(item)

    def _bookmark_page_range(self, item):
        """261105-12(마스터 §4.7.13 '맨 위 인쇄'): 책갈피 행 → (첫 쪽, 끝 쪽|None) 0-based.
        끝 = 다음 책갈피(같은 층 다음, 없으면 위층의 다음) 앞 쪽 — 없으면 None(그 파일 끝 쪽)."""
        start = item.data(0, self.DATA_PAGE)
        if start is None:
            return None
        start = int(start)
        cur = item
        while cur is not None and not self._is_file_node(cur):
            par = cur.parent()
            if par is None:
                break
            for j in range(par.indexOfChild(cur) + 1, par.childCount()):
                nx = par.child(j)
                p = nx.data(0, self.DATA_PAGE)
                if p is not None and not nx.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                    return (start, max(start, int(p) - 1))
            cur = par
        return (start, None)

    def print_targets(self, item, pm):
        """그 줄의 인쇄 대상 (파일들, 쪽 범위|None) — 우클릭 맨 위 '인쇄' 와 키 Ctrl+P(책갈피창 포커스, `key_actions.print_`)가
        같은 함수(261107-26). 파일 행 = 고른 파일들, 책갈피 행 = 그 책갈피 쪽 범위, 폴더 행 = 그 아래 PDF 전부(사진 모드 폴더 행은 없음),
        사진 줄 = 고른 사진. 대상이 없으면 ([], None)."""
        if item is None or item.data(0, self.DATA_IS_TOC_PLACEHOLDER):
            return [], None
        is_folder = self._is_folder_node(item)
        if is_folder and pm:
            return [], None
        files = [str(it.data(0, self.DATA_FILE)) for it in self._selected_file_nodes()]
        if is_folder:
            mine = [str(f.data(0, self.DATA_FILE)) for f in self._iter_folder_files(item)]
            files = files if item.isSelected() else mine
        else:
            own = self._file_path_of(item)
            if not own:
                return [], None
            if own not in files:
                files = [own]
        if not pm:
            files = [f for f in files if f.lower().endswith(".pdf")]
        if not files:
            return [], None
        rng = None
        if (len(files) == 1 and not is_folder and not self._is_file_node(item)
                and item.data(0, self.DATA_PAGE) is not None):
            rng = self._bookmark_page_range(item)          # 책갈피 행 — 그 쪽 범위
        return files, rng

    def _add_print_action(self, menu, item, pm) -> None:
        """261105-12(마스터 §4.7.13, 사용자 지시 '책갈피창의 리스트 선택시 옵션창 가장 상단에 인쇄'): 메뉴 맨 위 '인쇄'.
        대상은 `print_targets`. 인쇄 창은 메뉴가 닫힌 뒤(§4.7.11) — 앱이 `printFilesRequested` 를 받아 기존 인쇄 길로.
        261107-26: Ctrl+P 도 이 창 포커스면 같은 대상이라 키 칸을 보인다."""
        files, rng = self.print_targets(item, pm)
        if not files:
            return
        n = len(files)
        if n == 1:
            label = tr("인쇄")
        elif pm:
            label = tr('인쇄 ({n}장)').format(n=n)
        else:
            label = tr('인쇄 ({n}개 파일)').format(n=n)
        act = menu.addAction(self._kt(label, "print"))
        act.setToolTip(tr("인쇄 창을 엽니다."))
        act.triggered.connect(lambda _=False, fs=list(files), r=rng: QTimer.singleShot(
            0, lambda: self.printFilesRequested.emit(fs, r)))

    # ── 우클릭 메뉴 — 여섯 메뉴 한 틀(디자인 SOT §2.9.8, 261107-2) ──────────────
    def _act(self, menu, text, cb, *, tip=None, enabled=True, key=None):
        """메뉴 항목 하나 — 일은 메뉴가 닫힌 뒤(마스터 §4.7.11 '메뉴 안에서 모달 창')."""
        a = menu.addAction(self._kt(text, key) if key else text)
        if tip:
            a.setToolTip(tip)
        a.setEnabled(bool(enabled))
        if cb is not None:
            a.triggered.connect(lambda _=False, f=cb: QTimer.singleShot(0, f))
        return a

    def _file_action(self, kind: str, paths, extra=None) -> None:
        self.fileActionRequested.emit(kind, [str(p) for p in paths], extra)

    def _mi_restore(self, menu, path) -> None:
        """'원본으로 되돌리기'(PDF, 261107-29 — 마스터 §4.7.5) — 처음 덮어쓸 때 남긴 원본 백업이 **있을 때만**(모양 묶음, 사진과 같은 이름)."""
        chk = self.pdf_backup_of
        if not path or chk is None or not chk(str(path)):
            return
        menu.group("shape")
        self._act(menu, tr("원본으로 되돌리기"), lambda p=str(path): self._file_action("restore", [p]),
                  tip=tr("처음 덮어쓸 때 백업해 둔 원본으로 되돌립니다 — 지금 파일은 휴지통으로 갑니다."))

    def _mi_xfer(self, menu, nodes) -> None:
        """'폴더로 복사 ▸'·'폴더로 이동 ▸'(261107-2 — 옛 '파일 복사 (N개)'·'파일 이동 (N개)', 사진과 같은 이름). 편집 모드."""
        if not nodes:
            return
        n = len(nodes)
        try:
            subs = self._subfolders()          # 261201-19: 두 하위 메뉴가 한 목록(디스크는 배경에서 — 다음 메뉴부터 새 목록)
            self._refresh_subfolders_bg()
            self._add_transfer_submenu(menu, tr("폴더로 복사") if n == 1 else tr("폴더로 복사 ({n}개)").format(n=n), nodes, False, subs)
            self._add_transfer_submenu(menu, tr("폴더로 이동") if n == 1 else tr("폴더로 이동 ({n}개)").format(n=n), nodes, True, subs)
        except Exception:
            pass                       # 260902-1: 서브메뉴 실패가 메뉴 전체를 막지 않게

    def _mi_pdf_tools(self, menu, path, files, *, in_sub=False, item=None, ocr_range=None, compare=None) -> None:
        """PDF 파일의 도구 묶음 — 책갈피창 파일 줄과 '파일 ▸' 가 같은 차례·이름(디자인 SOT §2.9.8 의 4).
        `in_sub` 면 밖에 따로 있는 OCR 로 읽기·서명은 빼고 파일 단위 것만."""
        menu.group("tool")
        if item is not None and item.data(0, self.DATA_ENCRYPTED):         # 260618-1: 암호 걸린 파일이면 맨 앞
            self._act(menu, tr("암호 입력"), lambda it=item, p=path: self._prompt_file_password(it, p))
        self._act(menu, tr("일괄 OCR"), lambda p=path: self.createStudyBookmarksRequested.emit(p),
                  tip=tr("OCR·단어장·책갈피를 한 번에 만듭니다."))       # 261130-11·261201-3(사용자 지시): OCR 셋의 맨 앞
        if not in_sub:
            self._act(menu, tr("OCR 로 읽기"), lambda p=path, r=ocr_range: self._file_action("ocr_read", [p], r),
                      tip=tr("파일은 바꾸지 않고, 읽은 글을 텍스트 창에 보입니다."), key="ocr_read")   # 261107-26: 키도 이 줄 파일 전체
        self._add_ocr_layer_action(menu, files or [path])
        self._act(menu, tr("책갈피 생성"), lambda p=path: self.createBookmarksRequested.emit(p))
        if korea_only_visible():                    # 단어장·영→한 번역은 한국 전용(다국어 SOT §7)
            self._act(menu, tr("단어장 생성"), lambda p=path: self.createStudyRequested.emit(p))
            fs = list(files or [path])
            self._act(menu, tr("번역") if len(fs) == 1 else tr("번역 ({n}개 파일)").format(n=len(fs)),
                      lambda f=fs: self.translateFilesRequested.emit(f))
            ok_g, tip_g = True, None
            try:
                from viewer.study.export_translation import resolve_glossary_sidecar
                if not resolve_glossary_sidecar(path):
                    ok_g, tip_g = False, tr("이 PDF 의 번역 용어집이 없습니다(먼저 번역).")
            except Exception:
                pass
            self._act(menu, tr("번역 용어집 교정"), lambda p=path: self.editGlossaryRequested.emit(p), enabled=ok_g, tip=tip_g)
        if compare:
            self._act(menu, tr("두 파일 비교"), lambda a=compare[0], b=compare[1]: self.compareFilesRequested.emit(a, b),
                      tip=tr("두 PDF 의 바뀐 곳을 2단 보기로 나란히 보여 줍니다(옛판 = 수정 시각이 이른 파일)."))
        if not in_sub:
            self._act(menu, tr("서명"), lambda p=path: self._file_action("sign", [p]))
        # 261204-29(사용자 지시 '서명 밑에 즐겨찾기에 추가'): 그 파일 — 리본 '현재 파일 추가'·Ctrl+D 와 같은 함수(파일 ▸ = 본문 파일 = 키 대상)
        self._act(menu, tr("즐겨찾기에 추가"), lambda p=path: self.addFileFavoriteRequested.emit(str(p)), key="fav_add_file")
        self._act(menu, tr("해시태그 편집"), lambda p=path: self._edit_file_tags(p))
        if str(path).lower().endswith(".pdf") and self._tags is not None:
            # 261114-2(태그 SOT §5.3.2): 문서 종류 ▸ — 고른 PDF 모두(우클릭한 파일이 고름 밖이면 그 파일만)
            import os
            from viewer.auto_tag import FORMAT_VOCAB
            sel = [q for q in self.selected_file_paths() if str(q).lower().endswith(".pdf")]
            targets = sel if any(os.path.normcase(q) == os.path.normcase(path) for q in sel) else [path]
            sub = menu.sub(tr("문서 종류")) if hasattr(menu, "sub") else menu.addMenu(tr("문서 종류"))
            cur = {t.lower() for t in self._tags.get_manual(path)}
            for fv in FORMAT_VOCAB:
                a_ = self._act(sub, fv, lambda v=fv, ts=list(targets): self.set_format(ts, v))
                a_.setCheckable(True)
                a_.setChecked(fv.lower() in cur)
            sub.addSeparator()
            self._act(sub, tr("종류 없음"), lambda ts=list(targets): self.set_format(ts, None))

    def add_file_items(self, menu, path: str) -> None:
        """PDF 썸네일창·본문의 '파일 ▸' — 책갈피창 파일 줄의 파일 단위 항목을 같은 함수·같은 차례로(디자인 SOT §2.9.8 의 4)."""
        node = self._file_node_for_path(str(path))
        # 261204-29(디자인 SOT §2.9.8 의 1): 책갈피창 파일 줄과 같은 묶음 차례 — 저장(폴더로 복사·이동) → 파일 → 편집 → 모양 → 도구
        if self._edit_mode and node is not None:
            menu.group("save")
            self._mi_xfer(menu, [node])
        # 261107-16(사용자 지시): '경로 복사' 는 메뉴에 두지 않는다 — 키 Ctrl+Shift+C(key_actions)로만, 메뉴는 '파일 탐색기 열기'
        menu.group("file")
        self._act(menu, tr("파일 탐색기 열기"), lambda p=path: self._reveal_in_explorer(p), key="reveal")   # 본문·썸네일 키 = 지금 본문 파일
        menu.group("edit")
        self._act(menu, self._kt(tr("파일·책갈피 이름 변경"), "rename_item").split("\t")[0],
                  (lambda n=node: self._edit_item(n)) if node is not None else None, enabled=node is not None,
                  tip=None if node is not None else tr("책갈피창 목록에 있는 파일만 이름을 바꿀 수 있습니다."))
        self._mi_restore(menu, path)                     # 261107-29: 모양 — 처음 원본 백업이 있을 때만
        self._mi_pdf_tools(menu, path, [path], in_sub=True, item=node)   # 도구 — 즐겨찾기에 추가도 여기(261204-29)

    def _copy_ok(self, files) -> bool:
        """사본 넷 앞 — 저장 전 쪽 편집이 있으면 앱이 알리고 False(261107-21)."""
        chk = self.save_first_check
        return not (chk is not None and chk(list(files or [])))

    def _tree_save_menu(self, menu, target, files, *, folder_files=None, merge=None, folder=None) -> None:
        """책갈피창 PDF 줄의 '저장 ▸'(디자인 SOT §2.9.8 의 3) — 모두 **누른 줄의 파일**에(260930-2·261008-1).
        폴더 줄이면(`folder`) 용량 줄인 사본(읽은 파일이 있을 때)·'변환 (폴더)'(형식 변환 SOT §2.5, 261202-6)."""
        from viewer.widgets.ctx_menu import add_save_menu
        if folder is not None:
            n = len(folder_files or [])
            cp = ([{"text": tr("용량 줄인 사본 ({n}개 파일)").format(n=n),
                    "cb": lambda fs=list(folder_files): self._copy_ok(fs) and self.compressFilesRequested.emit(fs),
                    "tip": tr("그림 해상도·품질을 낮춰 용량을 줄인 새 파일을 만듭니다 — 글자는 그대로, 원본은 그대로.")}]
                  if folder_files else [])
            add_save_menu(menu, copies=cp,
                          make=[{"text": tr("변환 (폴더)"), "cb": lambda d=str(folder): self.convertFolderRequested.emit(d),
                                 "tip": tr("이 폴더 안 PDF 를 한 번에 Word·한글·Excel·PowerPoint·이미지·텍스트로 바꿉니다 — 형식·하위 폴더·저장 위치는 변환 창에서 고릅니다.")},
                                # 261202-4(텍스트 창 SOT §5.5.1): 폴더 OCR — 창은 메뉴가 닫힌 뒤에
                                {"text": tr("OCR 로 글자층 생성 (폴더)"),
                                 "cb": lambda d=str(folder): QTimer.singleShot(0, lambda: self.ocrFolderRequested.emit(d)),
                                 "tip": tr("이 폴더 안 스캔 PDF 에 OCR 글자층을 넣습니다 — 하위 폴더·자리를 비우면 시작은 창에서 고릅니다. "
                                           "파일마다 끝나는 대로 저장하고, 멈추면 다음에 이어서 합니다.")}])
            return
        n = len(files)
        nn = "" if n == 1 else " " + tr("({n}개 파일)").format(n=n)
        mk = None
        if merge is not None:
            mk = {"text": tr("PDF 저장") + (" " + tr("({n}개 병합)").format(n=len(merge)) if len(merge) > 1 else ""),
                  "cb": (lambda fs=list(merge): self.mergeFilesRequested.emit(fs)) if len(merge) > 1 else None,
                  "enabled": len(merge) > 1,
                  "tip": tr("고른 PDF 들을 차례대로 합친 새 PDF 를 만듭니다.") if len(merge) > 1
                  else tr("편집 모드에서 파일을 둘 이상 고르면 고른 파일을 병합합니다.")}
        add_save_menu(
            menu,
            save={"cb": lambda f=target: self._op_save(file_path=f),
                  "tip": tr("책갈피·쪽 편집·회전·크롭은 원본 PDF 에, 꾸밈(선·도형·글·사진)·하이퍼링크·태그는 다른 뷰어에서도 보이게 PDF 에 함께 넣습니다 — PolyPinax 에서 계속 고칠 수 있습니다([저장] 단추와 같은 동작).") + " " + tr("하이라이트는 표준 주석으로, 그 밖의 꾸밈은 'PolyPDF' 레이어로 들어가 다른 프로그램에서도 보이지만 그 프로그램의 주석 도구로는 고치지 못합니다.")},
            save_as={"text": self._kt(tr("다른 이름으로 저장"), "save_as"),     # 261107-20: F12 도 이 창의 지금 줄 파일(key_actions.save_as)
                     "cb": lambda f=target: self.saveAsFileRequested.emit(f),
                     "tip": tr("책갈피·꾸밈·쪽 편집을 새 파일로 — 폴더와 이름을 고릅니다(기본 <원본>_edited.pdf).")},
            copies=[{"text": tr("평탄화 사본"), "cb": lambda f=target: self._copy_ok([f]) and self.flattenFileRequested.emit(f),
                     "tip": tr("꾸밈·삽입 사진을 쪽 내용으로 구워 다른 프로그램에서도 보이게 합니다.")},
                    {"text": tr("용량 줄인 사본") + nn, "cb": lambda fs=list(files): self._copy_ok(fs) and self.compressFilesRequested.emit(fs),
                     "tip": tr("그림 해상도·품질을 낮춰 용량을 줄인 새 파일을 만듭니다 — 글자는 그대로, 원본은 그대로.")},
                    {"text": tr("개인정보 지운 사본"), "cb": lambda f=target: self._copy_ok([f]) and self.redactFileRequested.emit(str(f)),
                     "tip": tr("고른 영역·주민번호·전화번호 같은 개인정보를 실제로 지운 새 파일을 만듭니다(원본은 그대로).")},
                    {"text": tr("전달 묶음") + nn, "cb": lambda fs=list(files): self._copy_ok(fs) and self.shareFilesRequested.emit(fs),
                     "tip": tr("PDF 와 OCR 결과·고친 글·꾸밈·하이퍼링크를 묶음 파일(.polypdf.zip) 하나로 — 받는 사람이 PolyPinax 로 열면 그대로 봅니다.")}],
            make=[mk,
                  {"text": tr("변환") + nn, "cb": lambda fs=list(files): self.convertFilesRequested.emit(fs, ""),
                   "tip": tr("Word·한글·Excel·PowerPoint·이미지·텍스트로 바꾼 새 파일을 만듭니다 — 형식은 변환 창에서 고릅니다.")}])

    def _photo_tree_extra(self, item, paths) -> dict:
        """사진 줄 — 책갈피창만의 줄을 사진 메뉴 채우기(`photo_menu_fill`)에 넘긴다(사진 보기 SOT §4.20)."""
        own = self._file_path_of(item)
        new_base = self.new_folder_base(item)
        ex = {"rename": (lambda it=item: self._edit_item(it)),
              "delete": self._op_delete,
              "split": ((tr("옆 창에 열기"), self.copyPaneRequested.emit) if self._split_on
                        else (self._kt(tr("2단 보기"), "toggle_split"), lambda: self.splitViewRequested.emit(True))),
              "tags": (lambda p=own: self._edit_file_tags(p)) if self._is_file_node(item) else None,
              "label_style": lambda: self.photoActionRequested.emit("label_style_tree", [])}
        if new_base is not None:
            ex["new_folder"] = lambda b=new_base: self._new_folder_notice(b)
        return ex

    def new_folder_base(self, item):
        """우클릭 '새 폴더 만들기' 의 자리 — 폴더 행이면 그 안, 파일·책갈피 행이면 그 파일이 든 폴더, 아니면 열린 폴더.
        키 Ctrl+Shift+N(책갈피창 포커스, `key_actions.new_folder`)도 이 함수(261107-26). 폴더 목록 모드가 아니면 None(메뉴 줄 없음)."""
        if self._mode != "flat":
            return None
        if item is not None and self._is_folder_node(item) and item.toolTip(0):
            return Path(item.toolTip(0))
        own = self._file_path_of(item) if item is not None else None
        base = Path(own).parent if own else self._root_dir
        return base or None

    def _new_folder_notice(self, base) -> None:
        d = self._ask_new_folder(base=base)
        if d is not None:
            # 다시 훑지 않는다 — 빈 폴더는 트리에 행이 없다(PDF 가 든 폴더만 보인다) — 만든 것을 글로 알린다.
            self._notice(tr('새 폴더: {name} — 폴더로 복사·이동의 대상으로 고를 수 있습니다.').format(name=d.name))

    def _on_tree_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None or item.data(0, self.DATA_IS_TOC_PLACEHOLDER):
            return
        if self._is_view_only():                         # 261116-19(사진 보기 SOT §4.47): 섞은 2단 아래 창 — 보기만
            if self.view_only_menu is not None:
                self.view_only_menu(self._file_path_of(item), self.tree.viewport().mapToGlobal(pos))
            return
        if self._zip_context_menu(item, pos):            # 261106-5(§4.24.1): PDF 모드 zip 줄·안 줄
            return
        # 261107-19(응답성 SOT §4 ③): 메뉴는 암호화 여부(DATA_ENCRYPTED)를 **아는 것만** 본다 — 모르면 배경 검사 줄에 넣고
        #   기다리지 않는다. 종전 `_ensure_probed` 는 처음 보는 파일을 메인에서 열어 백신 검사로 1초+ 섰다.
        self._probe_for_menu(item if self._is_file_node(item) else self._file_node_of(item))
        # 260606-13: 편집모드에서 여러 파일 선택 후 우클릭 → 병합 메뉴(선택 유지)
        sel_files = [it for it in self.tree.selectedItems()
                     if self._is_file_node(it)]
        if not (self._edit_mode and item.isSelected() and len(sel_files) >= 2):
            if not item.isSelected():
                # 260902-3(사용자 보고 — 편집모드 우클릭 무반응·'2단 보기'로 튐): 종전
                #   setCurrentItem 이 currentItemChanged → 네비게이션(파일 열기)을 일으켜,
                #   **메뉴가 떠 있는 동안** 다른 PDF 가 로드됐다. 우클릭은 **선택만** 바꾼다 — 이동은 좌클릭/Enter 의 몫.
                self.tree.blockSignals(True)
                try:
                    self.tree.clearSelection()
                    self.tree.setCurrentItem(item)
                    item.setSelected(True)
                finally:
                    self.tree.blockSignals(False)
                self._pending_nav = None            # 직전에 예약된 이동도 취소
            sel_files = []
        from viewer.widgets.ctx_menu import CtxMenu
        menu = CtxMenu(self)
        pm = self._photo_on()           # 261104-3(사진 보기 SOT 4.20): 사진 모드 메뉴
        _dir_target = self._file_path_of(item)
        _folder_row = Path(item.toolTip(0)) if self._is_folder_node(item) else None
        gpos = self.tree.viewport().mapToGlobal(pos)
        # ── 사진 모드 사진 줄·zip 줄 — 사진 세 메뉴 한 함수(사진 보기 SOT §4.20) ──
        if pm and _dir_target and self.photo_menu_fill is not None:
            if self._is_zip_path(_dir_target):               # 261106-5(§4.24.1): 사진 zip 줄 — 맨 위에 풀기
                menu.group("zip")
                self._zip_menu_actions(menu, str(_dir_target))
            _ps = [str(it.data(0, self.DATA_FILE)) for it in self._selected_file_nodes()]
            if _dir_target not in _ps:
                _ps = [_dir_target]
            try:
                self.photo_menu_fill(menu, list(_ps), "tree", self._photo_tree_extra(item, _ps))
            except Exception:
                import traceback
                traceback.print_exc()
            run_menu(menu, gpos)
            return
        # ── PDF 모드(·사진 모드 폴더 줄) ──
        is_file = self._is_file_node(item)
        is_bookmark = (not is_file and not self._is_folder_node(item) and bool(item.data(0, self.DATA_FILE)))
        files = [str(it.data(0, self.DATA_FILE)) for it in self._selected_file_nodes()]
        if _dir_target and _dir_target not in files:
            files = [_dir_target]
        merge = None
        if sel_files and not pm and getattr(self, "_merge_allowed", True):   # 260618-1: 권한 없으면 숨김
            merge = [str(it.data(0, self.DATA_FILE)) for it in sel_files]
        # 261204-29(디자인 SOT §2.9.8 의 1, 사용자 지시): 맨 위 저장 묶음 — 저장 ▸ · 폴더로 복사 ▸ · 폴더로 이동 ▸
        #   저장 ▸ 은 모두 누른 행이 속한 파일에(260930-2 '일반뷰어용' 과 같은 방식)
        _ff = []
        if _folder_row is not None and not pm:
            _ff = [str(f.data(0, self.DATA_FILE)) for f in self._iter_folder_files(item)]
        if _dir_target and not pm:
            self._tree_save_menu(menu, _dir_target, files, merge=merge if merge else [_dir_target])
        elif _folder_row is not None and not pm:     # 261202-6: 읽은 파일이 없는(접힌) 폴더에도 '변환 (폴더)'
            self._tree_save_menu(menu, None, [], folder_files=_ff, folder=_folder_row)
        # 260901-2: 편집모드 — 선택한 파일들을 폴더로 복사/이동(대상: 선택된 폴더·하위 폴더·새 폴더)
        xfer_files = self._selected_file_nodes() if self._edit_mode else []
        if item.isSelected() is False and self._edit_mode:
            f = self._file_node_of(item)
            xfer_files = ([f] if f is not None
                          else (list(self._iter_folder_files(item)) if self._is_folder_node(item) else []))
        if xfer_files:
            menu.group("save")
            self._mi_xfer(menu, xfer_files)
        # 인쇄 — 저장 묶음 바로 아래(261105-12 맨 위 → 261204-29 사용자 결정) · 여러 파일이면 병합도 한 번에
        menu.group("print")
        self._add_print_action(menu, item, pm)
        if merge:
            self._act(menu, tr("PDF 저장") + " " + tr("({n}개 병합)").format(n=len(merge)),   # 261111-24 — 저장 ▸ 와 같은 일·같은 이름
                      lambda fs=list(merge): self.mergeFilesRequested.emit(fs))
        # 파일 — 261107-26(디자인 SOT §2.9.2): 아래 키 칸은 이 창 포커스의 키가 이 줄에 같은 일을 할 때만(`key_actions`)
        menu.group("file")
        if _dir_target:
            self._act(menu, tr("파일 탐색기 열기"), lambda p=_dir_target: self._reveal_in_explorer(p), key="reveal")
        elif _folder_row is not None:
            self._act(menu, tr("파일 탐색기 열기"), lambda d=_folder_row: self._open_folder_in_explorer(d), key="reveal")
        _new_base = self.new_folder_base(item)               # 키 Ctrl+Shift+N 과 같은 자리
        if _new_base is not None:
            self._act(menu, tr("새 폴더 만들기"), lambda b=_new_base: self._new_folder_notice(b), key="new_folder")
        # 보기 — 260618-27: 1단=‘2단 보기’(진입), 2단=이 창의 파일·쪽을 반대 창에 연다('옆 창에 열기', 261016-2)
        menu.group("view")
        if not pm:                                   # 261205-44(디자인 SOT §2.9.8): PDF 줄 — 보기 묶음 맨 위 '바탕색 ▸'
            from viewer import page_color_ui as _pcui
            _pcui.add_ctx_menu(menu, self.window())
        if self._split_on:
            self._act(menu, tr("옆 창에 열기"), self.copyPaneRequested.emit)
        else:
            self._act(menu, self._kt(tr("2단 보기"), "toggle_split"), lambda: self.splitViewRequested.emit(True))
        if _dir_target and not pm:
            self._act(menu, tr("발표보기"), lambda p=_dir_target: self._file_action("present", [p]), key="present")
        if not pm:                                   # 사진에는 책갈피가 없다(4.20) — 260908-1 펼치기/접기
            act_exp_all = self._act(menu, tr("책갈피 모두 펼치기"), lambda: self.toggle_expand_all(True),
                                    key="bm_expand_all",     # 261115-8: 다시 누르면 해제(같은 키도)
                                    tip=tr("책갈피 창에 보이는 파일들의 책갈피를 모두 펼칩니다. "
                                           "스크롤해서 새로 보이는 파일도 펼칩니다('모두 접기' 까지)."))
            act_exp_all.setCheckable(True)           # 261008-6: '모두 펼치기' 는 상태다 — 켜져 있으면 체크
            act_exp_all.setChecked(self._expand_all_mode)
            act_col_all = self._act(menu, tr("책갈피 모두 접기"), lambda: self.toggle_expand_all(False),
                                    key="bm_collapse_all",
                                    tip=tr("모든 파일의 책갈피를 접습니다. 위아래 키로 파일을 옮겨 다녀도 펼치지 않고 표지만 보여 줍니다 — "
                                           "Enter·마우스 누름·→ 키로 그 파일을 펼칩니다('모두 펼치기' 까지)."))
            act_col_all.setCheckable(True)           # 261114-3: '모두 접기' 도 상태다 — 켜져 있으면 체크
            act_col_all.setChecked(self._collapse_all_mode)
        if self._edit_mode:
            if is_bookmark:                          # 260902-5: 책갈피 행 → '책갈피 수정'(제목·페이지·단계 261116-2)
                self._act(menu, tr("책갈피 수정"), lambda it=item: self._edit_item(it), key="rename_item")   # F2 와 같은 함수
            # 261116-2(책갈피창·저장 SOT §4.7.27 ⑤): '책갈피 수정' 바로 아래 — 누른 줄이 속한 파일의 책갈피 전부, 단계를 지키며
            _sfn = self._file_node_of(item)
            if _sfn is not None and _sfn.childCount() and not pm:
                self._act(menu, tr("페이지순 책갈피 정렬(선택 파일)"), lambda f=_sfn: self._op_sort_by_page(f),
                          tip=tr("이 파일의 책갈피를 같은 단계 안에서 페이지 순서로 늘어놓습니다 — 하위 책갈피는 부모를 따라갑니다"))
        # 편집 — 261204-29(사용자 지시 '이름 변경·삭제를 별도의 그룹으로', 파일 회전 바로 위)
        menu.group("edit")
        act_rename = menu.addAction(self._kt(tr("파일·책갈피 이름 변경"), "rename_item"))   # 261019-1: 단축키 설정(기본 F2)
        act_delete = menu.addAction(self._kt(tr("파일·책갈피 삭제"), "Del"))   # 261017-1(디자인 SOT §2.9.2): 책갈피창 Del 과 같다
        act_rename.triggered.connect(lambda _=False, it=item: self._edit_item(it))
        act_delete.triggered.connect(lambda _=False: self._op_delete())
        if self._edit_mode and _folder_row is not None:   # 260901-3: 폴더 행 — 이름 변경 / 삭제(빈 폴더만)
            self._act(menu, tr("폴더 이름 변경"), lambda d=_folder_row: self._rename_folder(d))
            self._act(menu, tr("폴더 삭제"), lambda d=_folder_row: self._delete_folder(d))
        # 모양 — 261107-8(마스터 §4.7.13): 파일 통째 회전(모든 쪽, 저장 전 회전 → 💾 저장 한 길)
        #   261204-29(사용자 지시 '목차 페이지 만들기 위로 파일 회전'): 회전 바로 아래 목차 페이지 만들기(종전 보기 묶음)
        if is_file and _dir_target and not pm:
            menu.group("shape")
            rm = menu.sub(tr("파일 회전"))
            for _lbl, _d in ((tr("왼쪽 90° 회전"), -90), (tr("오른쪽 90° 회전"), 90), (tr("180° 회전"), 180)):
                self._act(rm, _lbl, lambda p=_dir_target, d=_d: self._file_action("rotate", [p], d),
                          tip=tr("이 파일의 모든 쪽을 돌립니다 — [저장] 하면 PDF 에 들어갑니다."))
        if self._edit_mode and not pm:
            # 261116-5(§4.7.29): 그 파일 책갈피로 목차 쪽을 만들어 1쪽 뒤(2쪽부터)에 끼워 저장(앱 `toc_page_flow`)
            _sfn = self._file_node_of(item)
            _tfp = str(_sfn.data(0, self.DATA_FILE) or "") if _sfn is not None and _sfn.childCount() else ""
            if _tfp.lower().endswith(".pdf"):
                menu.group("shape")
                self._act(menu, tr("목차 페이지 만들기"), lambda p=_tfp: self._file_action("toc_page", [p]),
                          tip=tr("이 파일의 책갈피로 목차 쪽을 만들어 1쪽(표지) 바로 뒤에 끼워 저장합니다 — 목차 줄을 누르면 그 쪽으로 갑니다"))
        if is_file and _dir_target and not pm:
            self._mi_restore(menu, _dir_target)          # 261107-29(§4.7.5): 처음 원본 백업이 있을 때만
        # 도구
        if is_file and not pm:
            cmp_pair = None
            if merge and len(merge) == 2:            # 261014-23(마스터 §4.11): 꼭 두 개일 때
                cmp_pair = (merge[0], merge[1])
            if merge and korea_only_visible():
                pass                                 # 여러 파일 번역은 아래 '번역 (N개 파일)'
            self._mi_pdf_tools(menu, _dir_target, merge or files, item=item,
                               ocr_range=None, compare=cmp_pair)
        elif is_bookmark and _dir_target and not pm:
            menu.group("tool")                       # 책갈피 행 — 그 책갈피 쪽 범위를 읽거나, 그 파일에 글자층
            rng = self._bookmark_page_range(item) if item.data(0, self.DATA_PAGE) is not None else None
            self._act(menu, tr("OCR 로 읽기"), lambda p=_dir_target, r=rng: self._file_action("ocr_read", [p], r),
                      tip=tr("파일은 바꾸지 않고, 읽은 글을 텍스트 창에 보입니다."), key="ocr_read")   # 키도 그 쪽 범위
            self._add_ocr_layer_action(menu, files)
        elif _ff:
            menu.group("tool")                       # 261014-16(텍스트 창 SOT §5.5): 폴더 행 — 그 아래 파일 전체에 OCR 글자층
            self._add_ocr_layer_action(menu, _ff)
        if pm and _folder_row is not None and self.bizcard_import is not None and self.bizcard_on():   # 261117-8(명함 SOT §5.10, D11) · 261211-94 사용 체크
            menu.group("tool")                       # 도구 묶음(디자인 SOT §2.9.8 의 1) — 종전 없는 묶음 'bizcard' 로 단언이 터졌다(261117-8 덧고침)
            _bz = menu.addAction(tr("명함 OCR 관리"))
            _bz.triggered.connect(lambda _c=False, f=str(_folder_row): self.bizcard_import(f))
        if _folder_row is not None:                  # 261204-29(사용자 결정 '폴더 줄도'): 그 폴더를 즐겨찾기에(리본 '현재 폴더 추가' 는 연 폴더)
            menu.group("tool")
            self._act(menu, tr("즐겨찾기에 추가"), lambda d=str(_folder_row): self.addFolderFavoriteRequested.emit(d),
                      tip=tr("이 폴더를 즐겨찾기(등록 폴더)에 추가합니다."))
        # 261205-12·261207-32·261207-37(명함 SOT §5.33, D37·D40): 명함 모드면 도구 묶음 맨 끝 '새 명함 추가'·'주소록에 사진 추가' — 고른 파일·폴더 모두(책갈피 줄 제외)
        _bz_paths = [] if is_bookmark else self._bizcard_add_paths(item)
        if _bz_paths and self.bizcard_add is not None and self.bizcard_add_on():
            menu.group("tool")
            self._act(menu, tr("새 명함 추가"), lambda ps=list(_bz_paths): self.bizcard_add(ps, True),
                      tip=tr("고른 파일·폴더를 명함 프로그램의 새 명함 추가 창으로 — 명함을 새로 읽어 넣습니다."))
            from viewer.bizcard.addfiles import PHOTO_EXTS
            _ph_paths = [p for p in _bz_paths if os.path.isdir(p) or os.path.splitext(p)[1].lower() in PHOTO_EXTS]
            if _ph_paths:                         # 그림 파일·폴더가 있을 때만(PDF·문서 줄만이면 없음 — D40)
                self._act(menu, tr("주소록에 사진 추가"), lambda ps=list(_ph_paths): self.bizcard_add(ps),
                          tip=tr("고른 그림 파일(폴더는 안의 그림)을 기존 사람의 인물 사진으로 넣습니다 — 문서 내용이 든 그림도 사진으로, PDF·문서 파일은 받지 않습니다."))
        # 261205-13(명함 SOT §5.34, 사용자 지시): 그 아래 '이메일 보내기' — 고른 파일 줄만(폴더·책갈피 줄 제외), 구글 연결일 때
        _ml_paths = [] if is_bookmark else [p for p in _bz_paths if os.path.isfile(p)]
        if _ml_paths and self.bizcard_mail is not None and self.bizcard_mail_on():
            menu.group("tool")
            self._act(menu, tr("이메일 보내기"), lambda ps=list(_ml_paths): self.bizcard_mail(ps),
                      tip=tr("고른 파일을 붙여 메일로 — 명함 프로그램에서 받는 사람을 골라 Gmail 로 보냅니다."))
        if pm:                                    # 261104-13(사진 보기 SOT 4.38): 사진 모드 줄 표기 — 메뉴 끝
            self._act(menu, tr("보기설정"), lambda: self.photoActionRequested.emit("label_style_tree", []))
        run_menu(menu, gpos)

    def _bizcard_add_paths(self, item) -> list:
        """'새 명함 추가'·'주소록에 사진 추가'(명함 SOT §5.33) 로 넘길 경로 — 고른 파일 줄·폴더 줄 모두(책갈피 줄은 뺌), 누른 줄이 고른 것 밖이면 그 줄만."""
        def path_of(it):
            if self._is_folder_node(it):
                return str(it.toolTip(0) or "")
            if self._is_file_node(it):
                return str(it.data(0, self.DATA_FILE) or "")
            return ""
        sel = [it for it in self.tree.selectedItems()] if item.isSelected() else [item]
        out = []
        for it in sel:
            p = path_of(it)
            if p and p not in out:
                out.append(p)
        return out

    # ===== v1.6.18: 책갈피 편집 모드 ========================================
    def _apply_edit_row_stretch(self, on: bool):
        """260611-73: 편집/취소/저장 행 폭 분배.
        항목 인덱스: 0=편집 1=↻새로고침 2=취소 3=저장 4=trailing stretch.
        on=True  → 편집·취소·저장 균등(전체 폭, 아래 행들과 동일),
        on=False → 편집+↻만 왼쪽 정렬(뒤쪽 stretch)."""
        r = getattr(self, "_edit_row", None)
        if r is None or not hasattr(r, "setStretchFactor"):
            return                    # 261009-14: FlowLayout 은 단추를 글자 폭으로 두고 좁으면 줄을 바꾼다
        # 260902-1: 인덱스 고정(0/2/3/4)이던 것을 위젯 기준으로 — 행에 버튼(트리/단일)을
        #   끼워 넣자 번호가 밀려 취소/저장 대신 엉뚱한 항목이 늘어나던 것을 방지.
        for b in (self.btn_edit, self.btn_cancel, self.btn_save):
            r.setStretchFactor(b, 1 if on else 0)
        r.setStretch(r.count() - 1, 0 if on else 1)   # trailing stretch(마지막 항목)

    def is_edit_mode(self) -> bool:
        return self._edit_mode

    def _flush_body_inputs(self) -> None:
        """본문에서 쓰는 중인 양식 칸·글상자를 확정(261211-216: `window()` 로 찾지 않는다 — 홀로 뜬 책갈피창은 그것이 자기 자신이다)."""
        if self._flush_hook is not None:
            self._flush_hook()

    def set_split_state(self, on: bool) -> None:
        """260618-25: 현재 1단/2단 상태(우클릭 메뉴 라벨 결정용)."""
        self._split_on = bool(on)

    def set_pane_role(self, idx: int) -> None:
        """260618-27: 이 책갈피창의 창 인덱스(0=상단/1창, 1=하단/2창)."""
        self._pane_idx = 1 if idx == 1 else 0

    def set_edit_mode(self, on: bool):
        on = bool(on)
        if not on and self._edit_mode:
            self._flush_body_inputs()     # 261211-211: 쓰던 양식 칸도 센다
        # 260606-4: 편집 모드를 끌 때 변경분이 있으면 저장 여부 확인
        # 261019-6: 그 파일의 저장 안 한 OCR·단어장도 같은 창에서(편집 모드 [저장] 이 기준)
        pend = self._study_pending_path() if (not on and self._edit_mode) else None
        from viewer import doc_meta as _dm      # 261107-31(마스터 §4.12): 저장 안 한 문서 정보 고침도 센다
        from viewer import form_fill as _ff
        info_pend = bool(not on and self._edit_mode and (_dm.has_pending() or _ff.has_pending()))  # 261128-13(편집 꾸밈 SOT §4.6.14): 서식 체크박스도
        if not on and self._edit_mode and (self._dirty or pend or info_pend):
            msg = (tr("수정한 내용(저장하지 않은 OCR·단어장 포함)이 있습니다. 저장할까요?") if pend
                   else tr("수정한 내용이 있습니다. 저장할까요?"))
            ret = QMessageBox.question(
                self, tr("편집 종료"), msg,
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel)
            if ret == QMessageBox.StandardButton.Cancel:
                # 편집 모드 유지
                self.btn_edit.blockSignals(True)
                self.btn_edit.setChecked(True)
                self.btn_edit.blockSignals(False)
                return
            if ret == QMessageBox.StandardButton.Save:
                if self._dirty:                      # 책갈피 저장이 OCR·단어장도 확정한다. 261211-225: 고친 파일 모두
                    if not self.save_edited():       # 261019-6(점검): 저장이 실패·취소됐으면 편집 모드 유지(고침을 잃지 않게)
                        self.btn_edit.blockSignals(True)
                        self.btn_edit.setChecked(True)
                        self.btn_edit.blockSignals(False)
                        return
                elif pend:
                    # 261107-30(텍스트 창 SOT §5.4.1): [저장] 과 같은 길 — 그 파일의 OCR 을 글자층에 넣을지도 묻는다
                    if self._op_save(str(pend), quiet=True) is False:
                        self.btn_edit.blockSignals(True)
                        self.btn_edit.setChecked(True)
                        self.btn_edit.blockSignals(False)
                        return
                if info_pend and not self.save_doc_meta_pending():
                    self.btn_edit.blockSignals(True)     # 261107-31: 문서 정보를 쓰지 못했다 — 고침을 잃지 않게 편집 모드 유지
                    self.btn_edit.setChecked(True)
                    self.btn_edit.blockSignals(False)
                    return
            else:
                _dm.clear_pending()                      # 261107-31: 버림 — 문서 정보 고침도
                _ffp = _ff.pending_paths()
                _ff.clear_pending()                      # 261128-13: 서식 체크박스도 — 연 문서는 다시 열어 파일 값으로
                if _ffp and callable(getattr(self, "_form_discard_fn", None)):
                    try:
                        self._form_discard_fn(_ffp)
                    except Exception:
                        pass
                if self._dirty:
                    self._dirty = False              # 261211-227: 먼저(위 [취소] 와 같다)
                    if self._reload_fn is not None:  # 261019-3(점검): 고친 창도 디스크 책갈피로 되돌린다
                        try:
                            self._reload_fn()
                        except Exception:
                            pass
                    self.bookmarksReverted.emit()    # 버린 고침을 따라간 다른 책갈피창도 되돌린다
                if pend and callable(getattr(self, "_study_discard_fn", None)):
                    try:
                        self._study_discard_fn(str(pend))
                    except Exception:
                        pass
            self._dirty = False
        self._edit_mode = on
        self.bm_reset_history()              # 261012-10: 되돌리기 기준은 편집 모드 한 번 동안
        if on:
            self._dirty = False
        self.edit_ops.setVisible(on)
        self._edit_ops_row2.setVisible(on)
        self.btn_save.setVisible(on)          # 260611-8: 저장은 편집모드에서만
        self.btn_cancel.setVisible(on)        # 260611-9: 취소도 편집모드에서만
        # 261012-3(사용자 지시): ↻ 는 편집 모드에서도 보인다(종전 260611-61 은 비편집모드에서만)
        self._apply_edit_row_stretch(on)      # 260611-73: 편집모드=3버튼 전체폭 균등
        self.btn_edit.blockSignals(True)
        self.btn_edit.setChecked(on)
        self.btn_edit.blockSignals(False)
        self._update_edit_icon()              # 260611-9: 파랑↔빨강
        self._sync_selection_mode()
        # v1.6.19: 마우스 드래그 이동(편집 모드에서만)
        if on:
            self.tree.setDragEnabled(True)
            self.tree.setAcceptDrops(True)
            self.tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
            self.tree.setDropIndicatorShown(True)
        else:
            # 260618-27: 비편집 모드에서도 외부 PDF/폴더 드롭은 받는다(내부 재배치 드래그만 비활성).
            # 261117-3(§4.7.30): 보기 모드에서는 파일 줄을 파일 탐색기로 끌어낸다 — 끌기를 켜되 시작은
            #   `_EditableTree.startDrag` 가 파일 줄만 셸 끌기로 맡고, 트리 안 끌기는 하지 않는다(`internal_drag_ok`).
            self.tree.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
            self.tree.setDragEnabled(True)
            self.tree.setAcceptDrops(True)
            self.tree.setDropIndicatorShown(False)

    def _sync_selection_mode(self, *_):
        # 260825-5: 보기 모드에서도 Ctrl/Shift+클릭으로 여러 파일 선택 가능(인쇄 등).
        #   평범한 클릭은 단일 선택+이동, Ctrl/Shift 클릭은 다중 선택(이동 안 함).
        # 260901-2: 편집모드도 동일 — '다중/단일' 토글을 없애고 **항상 ExtendedSelection**.
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

    # ---- target 파일 식별 -----------------------------------------------
    def _target_file_item(self) -> Optional[QTreeWidgetItem]:
        """편집 대상 파일 노드. 단일 PDF 모드면 그 파일, 폴더 모드면 선택 항목 기준."""
        sel = self.tree.selectedItems()
        # 1) 단일 PDF 트리
        # 260901-2: 트리 보기에서는 파일이 폴더 행의 자식이므로 최상위가 아니라 파일 노드로 센다.
        files = list(self._iter_file_nodes())
        if len(files) == 1:
            return files[0]
        # 2) 선택 항목이 속한 파일 노드(모두 같은 파일이어야 함)
        if sel:
            tops = {}
            for it in sel:
                f = self._file_node_of(it)
                if f is not None:
                    tops[id(f)] = f
            if len(tops) == 1:
                return next(iter(tops.values()))
        return None

    # ---- 선택 항목 수집 -------------------------------------------------
    def _selected_editable(self, target: QTreeWidgetItem) -> list:
        """target 자손인 선택 항목만(placeholder/플래그/파일노드 제외).

        조상-자손 관계 중복 제거 — 조상만 남김 (삭제·들여쓰기 일관 처리).
        """
        sel = [it for it in self.tree.selectedItems()
               if it is not target
               and not it.data(0, self.DATA_IS_TOC_PLACEHOLDER)
               and _is_descendant(it, target)]
        # 조상이 이미 선택에 있으면 자손은 제외
        sel_set = set(map(id, sel))
        result = []
        for it in sel:
            p = it.parent()
            skip = False
            while p is not None and p is not target:
                if id(p) in sel_set:
                    skip = True
                    break
                p = p.parent()
            if not skip:
                result.append(it)
        return result

    # ---- 들여쓰기 / 내어쓰기 -------------------------------------------
    def _quiet_tree(self):
        """260908-1: 노드를 떼었다 붙이는 동안 트리 신호를 막는 컨텍스트.

        `takeChild` 로 **현재 항목이 사라지면** Qt 가 현재를 이웃으로 옮기며
        `currentItemChanged` 를 낸다 → 본화면이 **바로 위 책갈피로 이동**했다
        (사용자 보고 260908: "레벨 조정 후 상부 책갈피로 이동"). 조작이 끝난 뒤
        `_restore_cursor` 가 제자리를 잡아 주므로, 그 사이의 신호는 버린다."""
        tree = self.tree

        class _Q:
            def __enter__(self_inner):
                tree.blockSignals(True)
                return self_inner

            def __exit__(self_inner, *a):
                tree.blockSignals(False)
                return False

        return _Q()

    def _op_indent(self):
        target = self._target_file_item()
        if target is None:
            QMessageBox.information(self, tr("안내"), tr("편집할 PDF 파일을 트리에서 선택하세요."))
            return
        items = self._selected_editable(target)
        if not items:
            return
        # 트리 출현 순서대로
        items.sort(key=lambda it: _path_to(it, target))
        moved = 0
        with self._quiet_tree():                       # 260908-1
            for it in items:
                parent = it.parent() or target
                idx = parent.indexOfChild(it)
                if idx <= 0:
                    continue
                prev = parent.child(idx - 1)
                parent.takeChild(idx)
                prev.addChild(it)
                prev.setExpanded(True)
                moved += 1
        self._restore_cursor(items)
        if not moved:                                  # 261116-3(§4.7.28): 그 자리에 머문다 — 짧게 알린다
            self._notice(tr("바로 위에 같은 단계 책갈피가 없어 더 하위로 옮길 수 없습니다."))
            return
        self._mark_dirty([target])

    def _op_outdent(self):
        target = self._target_file_item()
        if target is None:
            QMessageBox.information(self, tr("안내"), tr("편집할 PDF 파일을 트리에서 선택하세요."))
            return
        items = self._selected_editable(target)
        if not items:
            return
        # 역순(bottom-up)
        items.sort(key=lambda it: _path_to(it, target), reverse=True)
        moved = 0
        with self._quiet_tree():                       # 260908-1
            for it in items:
                parent = it.parent()
                if parent is None or parent is target:
                    continue    # 이미 단계 1 — 더 올리면 파일 밖이다(261116-3, §4.7.28)
                grand = parent.parent() or target
                p_idx = grand.indexOfChild(parent)
                parent.takeChild(parent.indexOfChild(it))
                grand.insertChild(p_idx + 1, it)
                moved += 1
        self._restore_cursor(items)
        if not moved:                                  # 261116-3(§4.7.28): 그 자리에 머문다 — 짧게 알린다
            self._notice(tr("단계 1 책갈피입니다 — 파일 밖으로는 옮길 수 없습니다."))
            return
        self._mark_dirty([target])

    # ---- 260908-1(사용자 요청): 모두 펼치기 / 모두 접기 ------------------
    def _op_expand_all(self, on: bool):
        """'모두 펼치기' / '모두 접기' — **파일 안의 책갈피**를 펼치거나 접는다(마스터 §4.7.3).

        261008-6(사용자 지시): 대상은 **책갈피 창에 보이는 파일들**이다. 목록 전체를 한꺼번에 읽으면
        멈춘다 — 실측 다운로드 폴더 PDF 157개 책갈피 읽기 11.8초(한 파일 최대 1.6초). 그래서
        '모두 펼치기' 는 **상태**로 켜 두고, 보이는 파일만 시간을 나눠(`EXPAND_SLICE_MS`) 펼친다.
        스크롤·폴더 펼침·목록 다시 읽기로 **새로 보이는 파일**도 그때 펼친다. '모두 접기' 는 상태를 끄고
        읽어 둔 파일의 책갈피를 접는다. 상태 중에 사용자가 접은 파일은 다시 펼치지 않는다.

        '모두 펼치기' 는 파일 줄을 펼쳐 책갈피가 다 보이게 한다. **'모두 접기' 는 파일 줄까지 접어
        책갈피가 하나도 보이지 않게** 한다(261008-7, 사용자 결정 — 종전 260908 '파일 줄은 접지 않는다' 를
        바꿨다: 2단 이하만 접으니 1~2단짜리 파일이 많은 목록은 접어도 거의 그대로여서 '작동 안 한다' 고 보였다.
        실측 62줄 → 56줄). 폴더 줄(트리 보기)은 책갈피가 아니라 건드리지 않는다."""
        self._expand_all_mode = bool(on)
        self._collapse_all_mode = not on                 # 261114-3: 접기 상태 — ↑↓ 로 와도 펼치지 않는다
        if on:
            self._anchor_begin()                         # 261115-15: 펼치는 동안 고른 줄을 제 높이에
            self._apply_expand_mode()
            return
        self._expand_timer.stop()
        nodes = [n for n in self._iter_file_nodes()
                 if n.isExpanded() or n.data(0, self.DATA_TOC_LOADED) or n.data(0, self.DATA_ALL_EXPANDED)]
        self._anchor_begin()                             # 261115-15: 고른 줄의 화면 높이를 기억
        self.tree.setUpdatesEnabled(False)
        try:
            with self._quiet_tree():
                for n in nodes:
                    n.setData(0, self.DATA_ALL_EXPANDED, None)
                    n.setExpanded(False)             # 먼저 접어 안쪽을 숨긴다 — 아래는 값만 바뀐다(한 번에)
                    stack = [n.child(k) for k in range(n.childCount())]
                    while stack:
                        c = stack.pop()
                        if c.isExpanded():
                            c.setExpanded(False)
                        stack.extend(c.child(k) for k in range(c.childCount()))
        finally:
            self.tree.setUpdatesEnabled(True)
        self._lift_hidden_current()                      # 신호를 막고 접었으니 직접
        self._anchor_apply()
        self._anchor = None

    def _set_subtree_expanded(self, node, on: bool) -> None:
        """node 아래 책갈피를 모두 펼치거나 접는다 — **한 번에**(응답성 SOT §4.4).

        보이는 행을 하나씩 `setExpanded` 하면 그때마다 보기가 행 목록을 다시 짜 **제곱으로** 느려진다
        (실측 책갈피 4,500개 15.6초 — Windows 가 '응답 없음' 으로 닫았다, 사용자 보고 261008-6).
        node 를 잠깐 접어 안쪽 행을 숨기고(숨은 행의 펼침 표시는 값만 바뀐다) 다 정한 뒤 한 번만 펼친다.
        호출하는 쪽이 `_quiet_tree()` 와 `setUpdatesEnabled(False)` 로 감싼다."""
        def walk(n):
            for k in range(n.childCount()):
                c = n.child(k)
                if c.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                    continue
                c.setExpanded(on)
                walk(c)
        node.setExpanded(False)
        walk(node)
        node.setExpanded(True)

    def _schedule_expand_mode(self) -> None:
        if getattr(self, "_expand_all_mode", False) and not self._expand_timer.isActive():
            self._expand_timer.start()

    def _apply_expand_mode(self) -> None:
        """'모두 펼치기' 상태에서 **지금 보이는** 파일 중 아직 펼치지 않은 것을 펼친다(시간 나눠서).

        책갈피를 아직 읽지 않은 파일은 먼저 읽는다(`_on_item_expanded` — 손으로 펼칠 때와 같은 길).
        한 틱은 `EXPAND_SLICE_MS` 안에서 끝내되 최소 한 파일은 처리하고, 남으면 다음 틱으로 넘긴다.
        펼치면 보이는 파일이 바뀌므로(책갈피가 화면을 채운다) 틱마다 보이는 행을 다시 센다."""
        if not self._expand_all_mode:
            return
        import time as _t
        t0 = _t.perf_counter()
        while True:
            it = next((x for x in self._visible_file_items()
                       if not x.data(0, self.DATA_ALL_EXPANDED)), None)
            if it is None:
                return                               # 보이는 파일은 다 펼쳤다 — 스크롤 등을 기다린다
            if (_t.perf_counter() - t0) * 1000.0 >= self.EXPAND_SLICE_MS:
                self._expand_timer.start()           # 남은 것은 다음 틱에(그 사이 화면·입력이 돈다)
                return
            it.setData(0, self.DATA_ALL_EXPANDED, True)
            if not it.data(0, self.DATA_TOC_LOADED):
                try:
                    self._on_item_expanded(it)       # 책갈피 읽기(placeholder → 실제 책갈피)
                except Exception:
                    pass
            if it.childCount():
                self.tree.setUpdatesEnabled(False)
                try:
                    with self._quiet_tree():
                        self._set_subtree_expanded(it, True)
                finally:
                    self.tree.setUpdatesEnabled(True)
            self._anchor_apply()                     # 261115-15: 고른 줄을 제 높이로 — 그 둘레가 '보이는 파일'
            # 펼친 만큼 보이는 행이 바뀐다 — 다음 바퀴에서 다시 센다

    def is_expand_all_mode(self) -> bool:
        return bool(self._expand_all_mode)

    def is_collapse_all_mode(self) -> bool:
        return bool(self.__dict__.get("_collapse_all_mode"))

    def toggle_expand_all(self, on: bool) -> None:
        """261115-8(§4.7.3, 사용자 지시): 메뉴 '책갈피 모두 펼치기/접기' 와 단축키의 한 길 —
        그 상태가 꺼져 있으면 켜고(`_op_expand_all`), 켜져 있으면 해제한다(평소 상태 — 줄 펼침은 그대로)."""
        if not (self.is_expand_all_mode() if on else self.is_collapse_all_mode()):
            self._op_expand_all(on)
            return
        self._expand_all_mode = False
        self._collapse_all_mode = False
        self._expand_timer.stop()
        self._anchor = None
        if on:                                   # 다시 켜면 보이는 파일을 처음부터 펼치게 표시를 지운다
            marked = [n for n in self._iter_file_nodes() if n.data(0, self.DATA_ALL_EXPANDED)]
            if marked:
                with self._quiet_tree():
                    for n in marked:
                        n.setData(0, self.DATA_ALL_EXPANDED, None)

    ANCHOR_MS = 5000

    def _anchor_begin(self) -> None:
        """261115-15(§4.7.3): 모두 펼치기·접기 전 고른 줄의 창 안 높이를 기억 — 창 밖이면 기억하지 않는다."""
        self._anchor = None
        cur = self.tree.currentItem()
        if cur is None:
            return
        r = self.tree.visualItemRect(cur)
        if r.height() <= 0 or not self.tree.viewport().rect().intersects(r):
            return
        import time as _t
        self._anchor = (cur, r.top(), None, _t.monotonic())

    def _anchor_apply(self) -> None:
        """기억한 높이에 고른 줄(숨었으면 보이는 조상)이 오도록 스크롤 — 사용자가 그 사이 스크롤했거나
        다른 줄을 골랐거나 오래되면 그만둔다. 맞춘 뒤에도 창 밖이면 최소로 보이게(EnsureVisible)."""
        a = self.__dict__.get("_anchor")
        if not a:
            return
        it, y0, vb, t0 = a
        import time as _t
        tree = self.tree
        sb = tree.verticalScrollBar()
        cur = tree.currentItem()
        if ((vb is not None and sb.value() != vb) or (_t.monotonic() - t0) * 1000 > self.ANCHOR_MS
                or cur is None or (cur is not it and self._visible_anchor(it) is not cur)):
            self._anchor = None
            return
        tgt = self._visible_anchor(cur)
        r = tree.visualItemRect(tgt)
        if r.height() > 0 and r.top() != y0:
            tree.updateGeometries()                  # 펼침·접힘으로 바뀐 스크롤 범위를 지금 반영
            if tree.verticalScrollMode() == tree.ScrollMode.ScrollPerItem:
                d = round((r.top() - y0) / r.height())
            else:
                d = r.top() - y0
            if d:
                sb.setValue(sb.value() + d)
        tree.scrollToItem(tgt, tree.ScrollHint.EnsureVisible)
        self._anchor = (it, y0, sb.value(), t0)

    def _visible_anchor(self, it):
        """it 이 접힌 줄 안에 숨었으면 보이는 가장 가까운 조상(가장 바깥의 접힌 줄), 아니면 it."""
        vis, p = it, it.parent()
        while p is not None:
            if not p.isExpanded():
                vis = p
            p = p.parent()
        return vis

    def _lift_hidden_current(self) -> None:
        """261115-15(§4.7.3): 고른 줄이 접힌 줄 안으로 숨었으면 보이는 조상을 고른다 — 본문은 옮기지 않는다
        (신호를 막는다 — 본문은 이미 그 안의 쪽). 숨은 줄이 고른 줄로 남으면 Qt 의 ↓ 가 맨 위 줄로 갔다."""
        cur = self.tree.currentItem()
        if cur is None:
            return
        vis = self._visible_anchor(cur)
        if vis is cur:
            return
        with self._quiet_tree():
            self.tree.setCurrentItem(vis)

    def _nav_ahead(self, fpk: str, norm_key) -> bool:
        """261115-10(§4.7.3): 이 창이 **아직 내보내지 않은 옮김**(모아 둔 `_quick_pend`·예약한 `_pending_nav`)이 다른 파일인가 —
        그러면 본문의 쪽 알림은 늦게 열린 지나온 파일 것이라 고른 줄을 되돌리면 안 된다(사용자 보고 '두 번 눌러야·내려가다 올라감')."""
        for nav in (self.__dict__.get("_quick_pend"), self.__dict__.get("_pending_nav_v")):
            if nav and norm_key(str(nav[0])) != fpk:
                return True
        return False

    def _keep_collapsed(self, node) -> bool:
        """261114-3(§4.7.3): '모두 접기' 상태에서 접힌 파일 줄인가 — 본문만 따라가고 줄은 접힌 채 둔다."""
        return (self.is_collapse_all_mode() and node is not None and not node.isExpanded()
                and self._is_file_node(node))

    # ---- 260908-1(사용자 요청): 선택 책갈피를 페이지순으로 정렬 ----------
    def _op_sort_by_page(self, target=None):
        """'페이지순 책갈피 정렬(선택 파일)' — 누른 줄이 속한 **파일의 책갈피 전부**를 쪽 순으로.

        261116-2(책갈피창·저장 SOT §4.7.27 ⑤, 사용자 지시 '단계가 나눠있을 경우 이를 무시하지 말고'):
          - **같은 부모 안에서** 쪽 오름차순(같은 쪽이면 원래 차례 — 안정 정렬). 하위는 부모를 따라가고 단계는 그대로다.
          - 쪽 정보가 없는 항목은 그 부모 안 맨 뒤에 원래 차례로.
        종전(260908-1)은 고른 책갈피와 하위를 **한 줄로 평탄하게** 늘어놓아 단계를 잃었다(§4.7.4).
        `target` = 정렬할 파일 줄(우클릭한 줄의 파일) — 없으면 고른 것의 파일.
        """
        target = target if target is not None else self._target_file_item()
        if target is None:
            QMessageBox.information(self, tr("안내"), tr("편집할 PDF 파일을 트리에서 선택하세요."))
            return
        if not target.data(0, self.DATA_TOC_LOADED):          # 아직 안 읽은 책갈피 — 그 자리에서 읽는다
            self._on_item_expanded(target, sync=True)
        cur = self.tree.currentItem()

        def page_of(it):
            v = it.data(0, self.DATA_PAGE)
            return int(v) if isinstance(v, int) else None

        n = [0]

        def sort_children(node):
            kids = [node.child(i) for i in range(node.childCount())]
            real = [k for k in kids if not k.data(0, self.DATA_IS_TOC_PLACEHOLDER)]
            if len(real) > 1:
                with_page = [(i, k) for i, k in enumerate(real) if page_of(k) is not None]
                no_page = [k for k in real if page_of(k) is None]
                with_page.sort(key=lambda pair: (page_of(pair[1]), pair[0]))
                ordered = [k for _i, k in with_page] + no_page
                if ordered != real:
                    for k in real:
                        node.takeChild(node.indexOfChild(k))
                    for k in ordered:
                        node.addChild(k)
            for k in real:
                n[0] += 1
                sort_children(k)

        with self._quiet_tree():
            sort_children(target)
        if cur is not None:
            self._restore_cursor([cur])
        self._mark_dirty([target])           # 우클릭한 줄의 파일 — 현재 줄과 다를 수 있다
        self._notice(tr('페이지순 정렬: {n}개').format(n=n[0]))

    # ---- 삭제 / 선택만 남기기 ------------------------------------------
    def _on_del_key(self):
        """260611-56: 편집 모드에서 DEL 키 → 휴지통 버튼과 동일(선택 삭제)."""
        if self._edit_mode and not self._is_view_only():   # 261116-19: 섞은 2단 아래 창은 지우지 않는다
            sh = bool(getattr(self.tree, "del_shift", False))
            self._op_delete(keep_mode=sh, permanent=sh)   # 261211-98: Shift+Del — 책갈피만이면 남기기, 파일이면 완전 삭제

    def _is_view_only(self) -> bool:
        """261116-19(사진 보기 SOT §4.47): 앱이 '보기만'이라 하는가 — 섞은 2단의 아래 책갈피창."""
        try:
            return bool(self.view_only is not None and self.view_only())
        except Exception:
            return False

    def _op_delete(self, keep_mode=None, permanent=None, note="", report=None, careful=False):
        """v1.6.20 K3: 파일 노드는 휴지통, 책갈피 노드는 트리에서 제거(혼합 허용).
        261011-4(마스터 §4.7.17): **Shift + 삭제**(Shift + Del)이고 고른 것이 한 파일 안의 책갈피뿐이면
        고른 책갈피만 남기고 그 파일의 나머지 책갈피를 지운다(확인 창).
        261211-98(책갈피창·저장 SOT §4.7.17.2): 파일 줄이 있는 Shift + 삭제는 파일을 **완전 삭제**(휴지통 아님, 확인 창 기본 [아니요]).
        `permanent` 가 None 이면 누른 그 순간의 Shift 로 정한다. `note` = 확인 창 첫 줄에 더할 글(261211-217).
        `report` = 결과를 받을 사전(261211-220) — 주면 지우기 실패 창을 띄우지 않고 부른 쪽이 알린다.
        `careful` = 경고 그림에 기본 [아니요](261211-240, 남길 사진까지 묶음째 지우기)."""
        sel = [it for it in self.tree.selectedItems()
               if not it.data(0, self.DATA_IS_TOC_PLACEHOLDER)]
        if not sel:
            return
        # 261019-2: 책갈피를 지우는 것은 편집 모드에서만 — 파일 삭제(휴지통)는 언제나
        if any(not (self._is_file_node(it) or self._is_folder_node(it)) for it in sel) \
                and not self.ensure_edit_mode(tr("책갈피 삭제")):
            return
        shift = bool(QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        if keep_mode is None:
            keep_mode = shift
        if permanent is None:
            permanent = shift
        if keep_mode and not any(self._is_file_node(it) or self._is_folder_node(it) for it in sel):
            self._op_keep_selected()
            return
        files = [it for it in sel
                 if self._is_file_node(it)]
        bookmarks = [it for it in sel if it not in files]
        # 책갈피 노드는 target 자손인 것만
        if bookmarks:
            target = self._target_file_item()
            if target is not None:
                bookmarks = [it for it in bookmarks if _is_descendant(it, target)]
                # 조상 중복 제거
                sel_set = set(map(id, bookmarks))
                bookmarks = [it for it in bookmarks
                             if not any(id(_a) in sel_set
                                        for _a in _ancestors(it, target))]
            else:
                bookmarks = []

        if not files and not bookmarks:
            QMessageBox.information(self, tr("안내"), tr("삭제할 항목이 없습니다."))
            return

        # 확인 메시지 구성
        msg_parts = [note] if note else []
        permanent = bool(permanent and files)
        if permanent:
            msg_parts.append((tr('사진 {n}장을 완전히 삭제합니다 — 휴지통으로 보내지 않아 되돌릴 수 없습니다.') if self._photo_on()
                              else tr('PDF 파일 {n}개를 완전히 삭제합니다 — 휴지통으로 보내지 않아 되돌릴 수 없습니다.')).format(n=len(files)))
        elif files:
            _send2trash = _trash_fn()
            if _send2trash is None:
                QMessageBox.warning(self, tr("send2trash 필요"),
                    tr("파일 삭제(휴지통)는 send2trash 모듈이 필요합니다.\n"
                    "  pip install send2trash"))
                return
            msg_parts.append((tr('사진 {n}장을 휴지통으로 보냅니다.') if self._photo_on()
                              else tr('PDF 파일 {n}개를 휴지통으로 보냅니다.')).format(n=len(files)))
        _live_n = len(self.live_partners([str(it.data(0, self.DATA_FILE)) for it in files])) if (files and self._photo_on()) else 0
        if _live_n:                                  # 261211-103(동영상 보기 SOT §4.8, 사용자 결정 '늘 함께') P3
            msg_parts.append(tr('라이브 포토 동영상 {n}개도 함께 지웁니다.').format(n=_live_n))
        if bookmarks:
            msg_parts.append(tr('책갈피 {n}개를 트리에서 제거합니다.').format(n=len(bookmarks)))
        from viewer import icloud_photos
        _paths = [str(it.data(0, self.DATA_FILE)) for it in files]
        _all = _paths + (self.live_partners(_paths) if files and self._photo_on() else [])
        _cloud = icloud_photos.pick(_all) if files else []
        if _cloud:                                   # 261211-222(사진 보기 SOT §4.25.2): iCloud 사진 — 아이폰에서도 지워진다
            if permanent:                            # 261211-226: iCloud 에서는 30일 안에 되살릴 수 있으니 '되돌릴 수 없습니다' 라고 하지 않는다
                msg_parts[1 if note else 0] = (tr('사진 {n}장을 완전히 삭제합니다 — 이 PC 의 휴지통에는 남지 않습니다.') if self._photo_on()
                                               else tr('PDF 파일 {n}개를 완전히 삭제합니다 — 이 PC 의 휴지통에는 남지 않습니다.')).format(n=len(files))
            ans = self._ask_icloud(msg_parts, len(_cloud), len(_all), permanent)
            if ans == "free":
                self._free_files(_cloud, report)
            if ans != "delete":
                return
        elif permanent:
            _Y, _N = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
            if QMessageBox.warning(self, tr("완전 삭제 확인"), tr('{join}\n계속할까요?').format(join='\n'.join(msg_parts)),
                                   _Y | _N, _N) != _Y:       # 기본 [아니요] — Enter 로 바로 지우지 않게
                return
        elif careful:
            _Y, _N = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
            if QMessageBox.warning(self, tr("삭제 확인"), tr('{join}\n계속할까요?').format(join='\n'.join(msg_parts)), _Y | _N, _N) != _Y:
                return
        elif QMessageBox.question(
            self, tr("삭제 확인"), tr('{join}\n계속할까요?').format(join='\n'.join(msg_parts))
        ) != QMessageBox.StandardButton.Yes:
            return

        # 책갈피 제거 (선택만)
        units = self._units_of(bookmarks)
        for it in bookmarks:
            parent = it.parent() or self._target_file_item()
            if parent is not None:
                parent.takeChild(parent.indexOfChild(it))
        if bookmarks:
            self._mark_dirty(units)

        if files:
            self._trash_files(files, permanent=permanent, report=report)

    def _ask_icloud(self, parts, n, total, permanent) -> str:
        """261211-222(사진 보기 SOT §4.25.2): iCloud 사진이 든 지우기 확인 — 'delete'|'free'|''. 기본 단추는 [취소]."""
        from viewer import icloud_photos
        box = QMessageBox(self)
        box.setObjectName("icloudDeleteAsk")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("완전 삭제 확인") if permanent else tr("삭제 확인"))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("\n".join(parts) + "\n\n" + icloud_photos.warn_text(n, total, permanent))
        b_del = box.addButton(tr("iCloud 에서도 지우기"), QMessageBox.ButtonRole.DestructiveRole)
        b_free = box.addButton(tr("PC 공간만 비우기"), QMessageBox.ButtonRole.ActionRole)
        b_no = box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_no)
        box.setEscapeButton(b_no)
        from viewer.modal_util import run_modal
        run_modal(box)
        hit = box.clickedButton()
        return "delete" if hit is b_del else "free" if hit is b_free else ""

    def _free_files(self, paths, report=None) -> None:
        """261211-222: 이 PC 에 내려받은 내용만 비운다 — 파일은 목록·디스크에 그대로. `report` 를 주면 `freed` 에 담고 알림은 부른 쪽이."""
        from viewer import icloud_photos
        res = (self.free_runner if callable(self.free_runner) else icloud_photos.free_many)(paths)
        if report is not None:
            report["freed"] = res
            return
        QMessageBox.information(self, tr("PC 공간만 비우기"), icloud_photos.result_text(res))

    def _open_file_now(self):
        """이 책갈피창의 창 본문에 열린 파일(없으면 앱의 지금 본문 파일) — 없으면 None."""
        for fn in (self._shown_file_fn, self._current_file_getter):
            try:
                cur = fn() if callable(fn) else None
            except Exception:
                cur = None
            if cur:
                return str(cur)
        return None

    def _trash_files(self, files, permanent: bool = False, report=None) -> None:
        """261117-4(사진 보기 SOT §4.25.1) · 261117-6(§4.7.17.1, PDF 도 같은 길): 파일 휴지통 보내기 한 길 — 앱의
        `trash_runner`(배경 `_file_op_bg`·잠깐 잡히면 다시 `trash_when_free`)로 한 번에. 못 지운 파일은 목록에 남기고 창 하나로
        이름·까닭(셸 오류 문자열을 그대로 보이지 않는다). 지운 것은 줄 빼기 → `fileOpCompleted(경로, "")`.
        - **PDF** 는 본문이 열면 파일을 잡는다 → 보내기 **전에** 본문에 열린 그 파일만 놓는다(v1.6.21 핸드셰이크 — 앱의 놓음 기억이 하나라
          연 파일 하나만), 못 지웠으면 다시 연다(`fileOpCompleted(경로, 경로)`).
        - **사진** 은 파일을 잡지 않는다 → 칸 비우기는 **지운 뒤** 지운 사진에만(못 지운 사진은 보던 그대로).
        - 보내는 동안 목록이 새로 만들어졌을 수 있다(폴더 감시 등) — 들고 있던 줄이 죽었으면 **경로로 다시 찾는다**(261211-220, §4.7.14).
        `report` 를 주면 `trashed`(지운 경로)·`failed`([(경로, 예외)], 짝 동영상까지)를 담고 실패 창은 띄우지 않는다."""
        from PyQt6 import sip
        from viewer.pathutil import norm_key
        photo = self._photo_on()
        paths = [str(it.data(0, self.DATA_FILE)) for it in files]
        partners = self.live_partners(paths) if photo else []   # 261211-103(동영상 보기 SOT §4.8) P3: 묶인 짝 동영상도 함께
        released = []
        if not photo:
            cur = self._open_file_now()
            for p in paths:
                if cur and norm_key(p) == norm_key(cur):
                    self.releaseFileRequested.emit(p)
                    released.append(p)
            if released:
                QApplication.processEvents()
        runner = self.trash_runner if callable(self.trash_runner) else self._trash_here
        if permanent:                                  # 261211-98(§4.7.17.2): 완전 삭제 — 같은 길, 지우는 함수만 `os.remove`
            if runner is not self._trash_here:
                try:
                    res = runner(paths + partners, photo=photo, permanent=True) or {}
                except TypeError:
                    res = self._trash_here(paths + partners, photo=photo, permanent=True)
            else:
                res = self._trash_here(paths + partners, photo=photo, permanent=True)
        else:
            try:
                res = runner(paths + partners, photo=photo) or {}
            except TypeError:
                res = runner(paths + partners) or {}  # 옛 꼴 주입(검사 등)
        trashed, failed = 0, []
        alive = not any(sip.isdeleted(it) for it in files)
        rows = {} if alive else {norm_key(str(n.data(0, self.DATA_FILE))): n for n in self._iter_file_nodes()}
        if self._mode == "flat":                          # 한 번에 뺀다 — 파일마다 전체 목록을 다시 만들면 수천 장에서 멈춘다
            gone = {p for p in paths if res.get(p, 1) is None}
            self._pdfs_flat = [q for q in self._pdfs_flat if str(q) not in gone]
        for it, p in zip(files, paths):
            err = res.get(p, RuntimeError("?"))
            if err is not None:
                failed.append((p, err))
                if p in released:
                    self.fileOpCompleted.emit(p, p)   # 못 지움 — 놓았던 원본 다시 열기
                continue
            if photo:
                self.releaseFileRequested.emit(p)
            trashed += 1
            if not alive:
                it = rows.pop(norm_key(p), None)
            if it is not None and not sip.isdeleted(it):
                self._take_node(it)                   # 260901-2: 트리 보기(폴더 자식)도
            self.fileOpCompleted.emit(p, "")          # 삭제 — 메인 비움 유지
        if trashed:
            self._notice((tr('파일 {trashed}개 완전히 삭제됨') if permanent
                          else tr('파일 {trashed}개 휴지통으로 이동됨')).format(trashed=trashed))
        if report is not None:
            report["trashed"] = [p for p in paths if res.get(p, 1) is None]
            report["failed"] = failed + [(p, res[p]) for p in partners if res.get(p) is not None]
        elif failed:
            QMessageBox.warning(self, tr("삭제 실패") if permanent else tr("휴지통 이동 실패"), _trash_fail_text(failed, photo=photo, permanent=permanent))

    @staticmethod
    def _trash_here(paths, photo=False, permanent=False) -> dict:
        """앱이 `trash_runner` 를 주지 않은 책갈피창(앱 밖 검사 등) — 그 자리에서 한 번씩. {경로: None|예외}."""
        trash = os.remove if permanent else _trash_fn()
        out = {}
        for p in paths:
            try:
                trash(p)
                out[p] = None
            except Exception as e:                    # noqa: BLE001
                out[p] = e
        return out

    def _take_node(self, it: QTreeWidgetItem):
        """260901-2: 트리에서 노드 제거 — 최상위/폴더 자식 어느 쪽이든.

        종전 `indexOfTopLevelItem` 만 쓰던 코드는 트리 보기에서 파일이 폴더 행의 자식이라
        인덱스가 -1 이 되어 **삭제해도 목록에 남아 있었다**."""
        par = it.parent()
        if par is not None:
            par.takeChild(par.indexOfChild(it))
            if self._is_folder_node(par) and par.childCount() == 0:
                self._take_node(par)          # 빈 폴더 행은 함께 정리
            return
        idx = self.tree.indexOfTopLevelItem(it)
        if idx >= 0:
            self.tree.takeTopLevelItem(idx)

    # ---- 260901-2: 파일 복사 / 이동 -------------------------------------
    def _subfolders(self) -> list:
        """루트 아래 하위 폴더(상대경로 순, 숨김·`__` 제외, 깊이 4·200개) — **디스크를 훑지 않는다**(261201-19, 응답성 SOT §6).

        배경(`_SubdirWorker`)이 이 루트에서 훑어 둔 목록, 아직 없으면 트리의 폴더 행(PDF 가 든 폴더만)."""
        root = self._root_dir
        if not root:
            return []
        cache = self.__dict__.get("_subdir_cache")
        if cache and cache[0] == str(root):
            return list(cache[1])
        root = Path(root)
        out, seen = [], set()

        def walk(node):
            for i in range(node.childCount()):
                ch = node.child(i)
                if self._is_folder_node(ch) and ch.toolTip(0):
                    d = Path(ch.toolTip(0))
                    try:
                        parts = d.relative_to(root).parts
                    except ValueError:
                        continue
                    if parts and len(parts) <= 4 and str(d) not in seen \
                            and not any(p.startswith(".") or p.startswith("__") for p in parts):
                        seen.add(str(d)); out.append(d)
                    walk(ch)
        walk(self.tree.invisibleRootItem())
        out.sort(key=lambda d: str(d.relative_to(root)).lower())
        return out[:200]

    def _refresh_subfolders_bg(self) -> None:
        """루트 하위 폴더를 배경에서 한 번 훑어 기억(261201-19) — 메뉴를 열 때마다 부른다(다음 메뉴부터 새 목록), 훑는 중이면 다시 띄우지 않는다."""
        root = self._root_dir
        if not root or self.__dict__.get("_subdir_busy"):
            return
        from viewer.workers import run_in_thread
        self._subdir_busy = True
        w = _SubdirWorker(root)
        w.done.connect(self._on_subfolders_done)
        w.finished.connect(self._on_subfolders_finished)
        run_in_thread(w, self._scan_keep)

    def _on_subfolders_done(self, root: str, dirs: list) -> None:
        if self._root_dir and str(self._root_dir) == root:     # 그새 다른 폴더를 열었으면 버린다
            self._subdir_cache = (root, list(dirs))

    def _on_subfolders_finished(self) -> None:
        self._subdir_busy = False

    def _source_folder_of(self, paths: list):
        """260901-4: 선택한 파일들이 있는 폴더(모두 같은 폴더일 때). 섞였으면 첫 파일 기준.

        '새 폴더 만들기'·'다른 폴더 선택'의 **기준 위치**다 — 정리하려는 자료가 있는
        세부 폴더에서 시작해야 옮길 곳을 루트부터 다시 찾지 않는다."""
        folders = []
        for p in paths:
            d = Path(p).parent
            if d not in folders:
                folders.append(d)
        if folders:
            return folders[0]
        return self._root_dir

    def _add_transfer_submenu(self, menu, title: str, file_items: list, move: bool, subs=None):
        """260901-2: '파일 복사/이동' 서브메뉴 — 대상 폴더 후보를 나열.

        260901-4(사용자 요청) 순서: ① 새 폴더 만들기 ② 다른 폴더 선택 ③ 트리에서 선택한 폴더
        ④ 루트 아래 하위 폴더. ①②를 맨 위에 두는 이유는 하위 폴더가 많을 때 목록 끝까지
        내려가야 닿던 문제를 없애기 위함이고, 둘 다 **선택한 파일이 있는 세부 폴더**를
        기준으로 연다(`_source_folder_of`).
        각 항목은 자체 `triggered` 로 실행한다(바깥 chosen 분기와 무관)."""
        from viewer.widgets.ctx_menu import CtxMenu
        sub = CtxMenu(menu, title)
        paths = [Path(it.data(0, self.DATA_FILE)) for it in file_items]
        src = self._source_folder_of(paths)

        # 261014-4(§4.7.14): 옮기기는 진행창(중첩 루프)을 연다 — 메뉴가 **닫힌 뒤에** 돌린다(§4.7.11 '메뉴 안에서 모달 창').
        def later(fn):
            return lambda _=False: QTimer.singleShot(0, fn)

        def add(label, folder):
            a = sub.addAction(label)
            a.triggered.connect(later(lambda d=folder: self._transfer_files(paths, d, move)))

        # 261112-18(사용자 지시·결정): 맨 위 ⭐ 즐겨찾기 폴더 + 최근 폴더 — 사진 메뉴와 같은 함수(앱 `_xfer_fill_quick`)
        if self.xfer_quick is not None:
            try:
                if self.xfer_quick(sub, lambda d: self._transfer_files(paths, d, move)):
                    sub.addSeparator()
            except Exception:
                pass
        a_new = sub.addAction(tr("새 폴더 만들기"))     # ①
        a_new.triggered.connect(
            later(lambda: self._transfer_files(paths, self._ask_new_folder(base=src), move)))
        a_pick = sub.addAction(tr("다른 폴더 선택"))    # ②
        a_pick.triggered.connect(
            later(lambda: self._transfer_files(paths, self._ask_pick_folder(move, start=src), move)))
        sub.addSeparator()

        picked = [it for it in self.tree.selectedItems() if self._is_folder_node(it)]
        seen = set()
        for it in picked:                      # ③ 선택된 폴더 행
            d = Path(it.toolTip(0))
            if str(d) not in seen:
                seen.add(str(d)); add(tr('📂 {name}  (선택한 폴더)').format(name=d.name), d)
        subs = [d for d in (self._subfolders() if subs is None else subs) if str(d) not in seen]
        if subs:
            if seen:
                sub.addSeparator()
            root = self._root_dir
            for d in subs[:40]:                # ④ 하위 폴더
                add(str(d.relative_to(root)).replace("\\", " / "), d)
        menu.addMenu(sub)
        return sub

    def _ask_new_folder(self, base=None):
        """루트(또는 선택·지정 폴더) 아래에 새 폴더를 만들고 그 경로를 반환. 취소면 None."""
        from PyQt6.QtWidgets import QInputDialog
        if base is None:
            base = self._root_dir
            for it in self.tree.selectedItems():
                if self._is_folder_node(it):
                    base = Path(it.toolTip(0)); break
        if not base:
            QMessageBox.information(self, tr("안내"), tr("먼저 폴더를 열어 주세요."))
            return None
        name, ok = QInputDialog.getText(
            self, tr("새 폴더 만들기"), tr('{base} 아래에 만들 폴더 이름:').format(base=base))
        name = (name or "").strip()
        if not ok or not name:
            return None
        if _INVALID_FILENAME_RE.search(name):
            QMessageBox.warning(self, tr("오류"), tr("폴더 이름에 사용할 수 없는 글자가 있습니다."))
            return None
        d = Path(base) / name
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            QMessageBox.warning(self, tr("폴더 만들기 실패"), f"{name}: {e}")
            return None
        return d

    def _rename_folder(self, folder: Path):
        """260901-3: 폴더 이름 변경 — 안에 든 PDF·사진·동영상(261211-205)의 태그도 새 경로로 함께 옮긴다.

        폴더를 통째로 rename 하면 그 아래 모든 파일의 경로가 바뀌므로, 태그 저장소의
        키(경로)도 같이 갱신해야 태그가 끊기지 않는다(태그 SOT §6.1)."""
        from PyQt6.QtWidgets import QInputDialog
        folder = Path(folder)
        if not folder.is_dir():
            QMessageBox.warning(self, tr("오류"), tr('폴더가 없습니다: {folder}').format(folder=folder))
            return
        name, ok = QInputDialog.getText(self, tr("폴더 이름 변경"), tr("새 폴더 이름:"), text=folder.name)
        name = (name or "").strip()
        if not ok or not name or name == folder.name:
            return
        if _INVALID_FILENAME_RE.search(name):
            QMessageBox.warning(self, tr("오류"), tr("폴더 이름에 사용할 수 없는 글자가 있습니다."))
            return
        new = folder.with_name(name)
        if new.exists():
            QMessageBox.warning(self, tr("오류"), tr('같은 이름의 폴더가 이미 있습니다: {name}').format(name=name))
            return
        # 260906-9(응답성 SOT §6): `rglob` 금지 — 끝까지 돌아야 첫 결과가 나오고 취소가
        #   안 된다. 표준 수집기는 대소문자도 무시한다(`.PDF` 도 핸들 해제·태그 승계 대상).
        # 261211-205(§4.7.14): 사진·동영상도 — 종전에는 PDF 만이라 그 기록이 옛 이름에 남았다. 모으기는 배경에서(수만 장)
        from viewer import file_carry
        from viewer.pathutil import rename_when_free
        label = tr('이름 바꾸는 중: {name}').format(name=folder.name)
        op, inside = self._file_op, []
        if op is None:
            inside = file_carry.folder_files(folder)
        else:
            op(lambda: inside.extend(file_carry.folder_files(folder)), label)
        cut = len(str(folder))
        pairs = [[str(p), str(new) + str(p)[cut:]] for p in inside]
        for p in inside:                      # 열려 있으면 핸들 해제(v1.6.21 규약)
            self.releaseFileRequested.emit(str(p))
        QApplication.processEvents()
        if op is None:
            e = self._rename_bg(folder, new, label)
        else:
            def _job():
                rename_when_free(folder, new)
                file_carry.after_folder_rename(folder, new, pairs)
            e = op(_job, label)
        if e is not None:
            QMessageBox.warning(self, tr("이름 변경 실패"),
                                tr('{name}: {e}\n다른 프로그램이 폴더 안 파일을 잡고 있을 수 있습니다.').format(name=folder.name, e=e))
            for p in inside:                  # 261201-35(§4.7.14): 놓았으면 실패에도 끝 신호 — 원본 다시 열기
                self.fileOpCompleted.emit(str(p), str(p))
            return
        self.follow_moved(pairs)              # 261211-227: 저장 안 한 책갈피 고침 — 아래에서 목록을 다시 그리기 전에
        self.folderRelocated.emit(str(folder), str(new))
        with self._tags_bulk():               # 저장은 한 번(261211-205)
            for o, n in pairs:
                self._after_move(o, n)        # 태그 승계

        def _breathe():                       # 짝이 수만 개면 단계 사이에 화면을 그린다 — 사용자 입력은 받지 않는다(응답성 SOT §5)
            if len(pairs) > 2000:
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        _breathe()
        for o, n in pairs:                    # 놓은 본문을 새 자리에서 다시 연다 — 파일 이름 변경과 같은 차례(261211-205)
            self.fileOpCompleted.emit(o, n)
        self._sync_after_transfer(new)
        _breathe()
        if pairs:
            self.filesRelocated.emit(pairs)   # 인덱스·메인뷰 갱신
        self._notice(tr('폴더 이름 변경: {name} → {name1}').format(name=folder.name, name1=name))

    EMPTY_CHECK_CAP = 200      # 260906-9: '비었는가' 판정에 훑는 항목 상한

    @staticmethod
    def _count_files(folder: Path, cap: int = 200):
        """260906-9(응답성 SOT §6): 하위 파일 수를 **상한까지만** 센다 → (개수, 잘렸나).

        `rglob("*")` 은 수만 개짜리 트리를 끝까지 훑어 메인 스레드를 붙잡는다.
        비었는지만 알면 되는 자리에서는 상한에서 멈추고 '이상' 으로 알린다."""
        import os as _os
        n = 0
        stack = [str(folder)]
        while stack:
            cur = stack.pop()
            try:
                with _os.scandir(cur) as it:
                    for e in it:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                stack.append(e.path)
                            else:
                                n += 1
                                if n >= cap:
                                    return n, True
                        except OSError:
                            continue
            except (PermissionError, OSError):
                continue
        return n, False

    def _delete_folder(self, folder: Path):
        """260901-3: 폴더 삭제 — **비어 있을 때만**.

        안에 파일이 있으면 지우지 않는다(대량 유실 방지). 파일부터 옮기거나 지우게 안내한다."""
        folder = Path(folder)
        if not folder.is_dir():
            QMessageBox.warning(self, tr("오류"), tr('폴더가 없습니다: {folder}').format(folder=folder))
            return
        # 260906-9(응답성 SOT §6): 종전 `rglob("*")` 은 **트리 전체를 끝까지** 훑었다.
        #   여기서 필요한 것은 '비었는가' 뿐이므로 상한까지만 세고 멈춘다.
        n_rest, capped = self._count_files(folder, cap=self.EMPTY_CHECK_CAP)
        if n_rest:
            how_many = tr('{n_rest}개 이상').format(n_rest=n_rest) if capped else tr('{n_rest}개').format(n_rest=n_rest)
            QMessageBox.information(
                self, tr("삭제할 수 없음"),
                tr("'{name}' 안에 파일이 {how_many} 있습니다.\n\n먼저 파일을 다른 폴더로 옮기거나 삭제한 뒤 폴더를 지워 주세요.\n(실수로 자료가 통째로 사라지지 않도록 빈 폴더만 삭제합니다.)").format(name=folder.name, how_many=how_many))
            return
        if QMessageBox.question(
                self, tr("폴더 삭제"),
                tr('빈 폴더를 삭제할까요?\n\n{folder}').format(folder=folder)) != QMessageBox.StandardButton.Yes:
            return
        try:
            shutil.rmtree(folder)             # 빈 폴더(하위 빈 폴더 포함)
        except Exception as e:
            QMessageBox.warning(self, tr("삭제 실패"), f"{folder.name}: {e}")
            return
        self._sync_after_transfer(folder.parent)
        self._notice(tr('폴더 삭제됨: {name}').format(name=folder.name))

    def _ask_pick_folder(self, move: bool, start=None):
        """260901-4: 시작 위치 = 선택한 파일이 있는 세부 폴더(없으면 루트)."""
        base = start if start is not None else self._root_dir
        d = QFileDialog.getExistingDirectory(
            self, tr("이동 대상 폴더") if move else tr("복사 대상 폴더"),
            str(base) if base else "")
        return Path(d) if d else None

    def _transfer_files(self, paths: list, dst, move: bool):
        """260901-2: 파일들을 dst 로 복사/이동.

        이동은 되돌리기 어려우므로 ① 확인을 받고 ② 뷰어 핸들을 먼저 풀고(`releaseFileRequested`)
        ③ 성공한 것만 태그를 새 경로로 옮긴 뒤(`TagStore.rehome` — 태그 SOT §6.1)
        ④ `filesRelocated` 로 앱에 알려 인덱스·메인뷰를 갱신하게 한다."""
        if dst is None:
            return
        dst = Path(dst)
        paths = [Path(p) for p in paths]
        if not paths:
            return
        if not dst.is_dir():
            QMessageBox.warning(self, tr("오류"), tr('대상 폴더가 없습니다: {dst}').format(dst=dst))
            return
        word = tr("이동") if move else tr("복사")
        # 대상이 원본과 같은 폴더면 이동은 무의미(복사는 사본 생성이라 허용)
        if move:
            paths = [p for p in paths if p.parent.resolve() != dst.resolve()]
            if not paths:
                QMessageBox.information(self, tr("안내"), tr("이미 그 폴더에 있는 파일입니다."))
                return
            if QMessageBox.question(
                    self, tr("파일 이동"),
                    tr('{n}개 파일을 아래 폴더로 이동할까요?\n\n{dst}\n\n디스크상 파일이 실제로 옮겨집니다.').format(n=len(paths), dst=dst)) != QMessageBox.StandardButton.Yes:
                return
            # 261211-227: 이 목록 밖으로 나가는 파일의 저장 안 한 책갈피 고침은 따라갈 줄이 없다 — 먼저 묻는다(§4.7.33 과 같은 확인 창)
            # 261211-246: 다른 책갈피창에서만 고친 파일도 — 고침이 든 창마다, 그 창의 목록 밖으로 나가면 묻는다
            for t in filter(None, (self, self._peer_tree)):
                if not any(t.is_edited(p) for p in paths) or (t._mode == "flat" and t._root_dir and _path_in(dst, t._root_dir)):
                    continue
                was = t.edited_paths()
                if t._leave_guard is not None and not t._leave_guard(str(dst)):
                    return
                t.reload_mirrored(was)                   # 버렸으면 파일 값으로 — [버리기] 는 고친 파일 **모두**를 버린다
        done, pairs, errors = 0, [], []
        copied = []                            # 261105-8: [원본, 사본]
        for src in paths:
            if not src.exists():
                errors.append(tr('{name}: 원본 없음').format(name=src.name))
                continue
            target = _unique_path(dst / src.name)
            try:
                if move:
                    self.releaseFileRequested.emit(str(src))   # v1.6.21 핸들 해제 규약
                    QApplication.processEvents()
                    err = self._rename_bg(src, target, tr('옮기는 중: {name}').format(name=src.name), move=True)
                    if err is not None:
                        raise err
                    self._after_move(src, target)
                    pairs.append([str(src), str(target)])
                    self._live_follow([(str(src), str(target))])   # 261211-103(동영상 보기 SOT §4.8) P3: 짝 동영상도
                else:
                    err = self._copy_bg(src, target, tr('복사 중: {name}').format(name=src.name))
                    if err is not None:
                        raise err
                    pairs.append(["", str(target)])
                    copied.append([str(src), str(target)])
                    self._live_follow([(str(src), str(target))], copy=True)   # 261211-103 P3: 짝 동영상도
                done += 1
            except Exception as e:
                errors.append(f"{src.name}: {e}")
                if move:                          # 261201-35(§4.7.14): 놓았으면 실패에도 끝 신호 — 원본 다시 열기
                    self.fileOpCompleted.emit(str(src), str(src))
        if done and self.xfer_done is not None:
            try:
                self.xfer_done(str(dst))          # 261112-18: 최근 복사·이동 폴더(모드마다 따로)
            except Exception:
                pass
        if pairs:
            self.follow_moved(pairs)          # 261211-227: 저장 안 한 책갈피 고침 — 목록을 다시 그리기 전에
            self._sync_after_transfer(dst)
            self.filesRelocated.emit(pairs)
            for o, n in pairs:
                if o and not (self._moved_out is not None and self._unit_for_path(n) is None and self._moved_out(o)):
                    self.fileOpCompleted.emit(o, n)   # 261211-246(§4.7.14): 놓은 파일을 새 자리에서, 함께 닫힌 옆 창도 다시 연다(이름 변경과 같게)
        if copied:
            self.filesCopied.emit(copied)
        msg = tr('{done}개 파일을 {dst} 로 {word}했습니다.').format(done=done, dst=dst, word=word)
        if errors:
            msg += tr('\n실패: {join}').format(join=', '.join(errors[:5]))
        self._notice(tr('파일 {done}개 {word}됨').format(done=done, word=word))
        # 261201-33(§4.7.14): 하나라도 됐으면 완료 알림 대신 '새 창에서 열까요?' — 앱 상태(filesRelocated·filesCopied)를 맞춘 뒤
        if done and self.xfer_open_offer is not None and self.xfer_open_offer(
                tr('{word} 완료').format(word=word), msg, [n for _o, n in pairs], False):
            return
        QMessageBox.information(self, tr('{word} 완료').format(word=word), msg)

    def _tags_bulk(self):
        """여러 파일의 태그를 옮길 때 — 저장을 한 번으로(`TagStore.bulk`)."""
        from contextlib import nullcontext
        return self._tags.bulk() if self._tags is not None else nullcontext()

    def _after_move(self, src: Path, dst: Path):
        """이동한 파일의 해시태그·키워드를 새 경로로 승계(태그 SOT §6.1)."""
        if self._tags is None:
            return
        try:
            self._tags.rehome(str(src), str(dst))
        except Exception:
            pass

    def _sync_after_transfer(self, dst: Path):
        """복사/이동 후 목록 재구성 — 루트 안의 변화만 반영(편집 중 책갈피는 건드리지 않음)."""
        if self._mode != "flat" or not self._root_dir:
            return
        try:
            # 260906-1: 목록 재수집도 예산 규칙을 따른다(큰 폴더에서 복사/이동 뒤 멈춤 방지).
            # 261115-4(§4.7.24): 선택은 _render_flat 이 한 곳에서 되살린다(옮겨 없어진 파일이면 다음 파일).
            self._scan_pdfs()
        except Exception:
            pass

    def _op_copy_to(self):
        """v1.6.20 K4: 선택한 PDF 파일들을 다른 폴더로 복사.
        260901-2: 대상 선택·실행은 우클릭 '파일 복사'와 같은 구현을 쓴다."""
        sel = self._selected_file_nodes()
        if not sel:
            QMessageBox.information(self, tr("안내"), tr("복사할 PDF 파일을 선택하세요."))
            return
        paths = [Path(it.data(0, self.DATA_FILE)) for it in sel]
        # 260901-4: 선택한 파일이 있는 세부 폴더에서 열기(우클릭 '다른 폴더 선택'과 동일)
        self._transfer_files(paths, self._ask_pick_folder(
            False, start=self._source_folder_of(paths)), False)

    def _op_keep_selected(self):
        target = self._target_file_item()
        if target is None:
            return
        items = [it for it in self.tree.selectedItems()
                 if it is not target
                 and not it.data(0, self.DATA_IS_TOC_PLACEHOLDER)
                 and _is_descendant(it, target)]
        if not items:
            return
        keep = set()
        for it in items:
            cur = it
            while cur is not None and cur is not target:
                keep.add(id(cur))
                cur = cur.parent()
        # target 자손 중 keep 에 없는 노드 삭제 — bottom-up
        def prune(node: QTreeWidgetItem):
            for i in reversed(range(node.childCount())):
                ch = node.child(i)
                prune(ch)
                if id(ch) not in keep and not ch.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                    node.takeChild(i)
        def count_drop(node: QTreeWidgetItem) -> int:
            n = 0
            for i in range(node.childCount()):
                ch = node.child(i)
                if ch.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                    continue
                n += count_drop(ch) + (0 if id(ch) in keep else 1)
            return n
        drop = count_drop(target)
        if drop == 0:
            QMessageBox.information(self, tr("안내"), tr("지울 책갈피가 없습니다 — 이미 선택한 책갈피만 있습니다."))
            return
        if QMessageBox.question(
            self, tr("선택한 책갈피만 남기기"),
            tr("Shift + 삭제 — 선택한 책갈피 {k}개(와 그 상위)만 남기고 이 파일의 나머지 책갈피 {d}개를 지웁니다.\n"
               "저장하기 전에는 [취소] 로 되돌릴 수 있습니다. 계속할까요?").format(k=len(items), d=drop)
        ) != QMessageBox.StandardButton.Yes:
            return
        prune(target)
        self._mark_dirty([target])

    # ---- 단일 편집 -------------------------------------------------------
    def _op_edit_single(self):
        sel = [it for it in self.tree.selectedItems()
               if not it.data(0, self.DATA_IS_TOC_PLACEHOLDER)]
        if len(sel) != 1:
            QMessageBox.information(self, tr("안내"), tr("편집할 항목 1개를 선택하세요."))
            return
        it = sel[0]
        # v1.6.20: 최상위 파일 노드면 파일명 변경 다이얼로그
        if self._is_file_node(it):
            self._edit_file_node(it)
            return
        # 일반 책갈피 — 제목/페이지
        target = self._target_file_item() or _top_of(it)
        if target is None or not target.data(0, self.DATA_FILE):
            QMessageBox.information(self, tr("안내"), tr("대상 PDF 파일을 알 수 없습니다."))
            return
        self._edit_bookmark_node(it, target)

    def _edit_bookmark_node(self, it: QTreeWidgetItem, target: QTreeWidgetItem):
        # 페이지 범위 — 가능하면 PDF 의 페이지수로
        max_page = 1
        try:
            d = fitz.open(target.data(0, self.DATA_FILE))
            try:
                max_page = max(1, d.page_count)
            finally:
                d.close()
        except Exception:
            max_page = 9999
        cur_title = _PAGE_BADGE_RE.sub("", it.text(0)).rstrip()
        cur_page = int(it.data(0, self.DATA_PAGE) or 0) + 1

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("책갈피 편집"))
        dlg.setMinimumWidth(560)                    # v1.6.20 K1
        f = QFormLayout(dlg)
        ed_title = QLineEdit(cur_title)
        ed_title.setMinimumWidth(460)               # v1.6.20 K1
        f.addRow(tr("제목:"), ed_title)
        sp_page = QSpinBox()
        sp_page.setRange(1, max_page)
        sp_page.setValue(min(max_page, max(1, cur_page)))
        f.addRow(tr("페이지:"), sp_page)
        # 261116-2(책갈피창·저장 SOT §4.7.27 ④): 단계 — 단계 1 ~ 바로 위 줄의 단계 + 1(위 형제가 없으면 지금 단계까지)
        cur_depth = self.bm_depth(it)
        cmb_depth = QComboBox()
        for k in range(1, self._max_depth_for(it) + 1):
            cmb_depth.addItem(tr('(단계 {n})').format(n=k), k)
        cmb_depth.setCurrentIndex(max(0, cur_depth - 1))
        f.addRow(tr("단계:"), cmb_depth)
        self._edit_depth_combo = cmb_depth               # 검사가 실제 창의 고르기를 본다
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dlg)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return
        new_title = ed_title.text().strip() or tr("(제목 없음)")
        new_page = int(sp_page.value())
        it.setText(0, f"{new_title}  (p.{new_page})")
        it.setData(0, self.DATA_PAGE, new_page - 1)
        new_depth = int(cmb_depth.currentData() or cur_depth)
        if new_depth != cur_depth:
            self._move_to_depth(it, target, new_depth)
        self._mark_dirty([target])

    def _max_depth_for(self, it) -> int:
        """261116-2(§4.7.27 ④): 그 책갈피가 될 수 있는 가장 깊은 단계 — 바로 위 줄(위 형제의 맨 끝 자손)의 단계 + 1."""
        par = it.parent()
        if par is None:
            return max(1, self.bm_depth(it))
        idx = par.indexOfChild(it)
        if idx <= 0:
            return max(1, self.bm_depth(it))         # 첫 하위 — 더 들일 자리가 없다
        p = par.child(idx - 1)
        while True:
            kids = [p.child(i) for i in range(p.childCount())
                    if not p.child(i).data(0, self.DATA_IS_TOC_PLACEHOLDER)]
            if not kids:
                break
            p = kids[-1]
        return self.bm_depth(p) + 1

    def _move_to_depth(self, it, target, depth: int) -> None:
        """261116-2(§4.7.27 ④): 그 책갈피(하위와 함께)를 단계 `depth` 로 — 들여쓰기·내어쓰기(§4.7.2)를 그 수만큼 되풀이."""
        depth = max(1, min(int(depth), self._max_depth_for(it)))
        with self._quiet_tree():
            guard = 64
            while self.bm_depth(it) < depth and guard:
                guard -= 1
                parent = it.parent() or target
                idx = parent.indexOfChild(it)
                if idx <= 0:
                    break
                prev = parent.child(idx - 1)
                parent.takeChild(idx)
                prev.addChild(it)                        # 위 형제의 맨 끝 하위로(들여쓰기와 같다)
                prev.setExpanded(True)
            while self.bm_depth(it) > depth and guard:
                guard -= 1
                parent = it.parent()
                if parent is None or parent is target:
                    break
                grand = parent.parent() or target
                p_idx = grand.indexOfChild(parent)
                parent.takeChild(parent.indexOfChild(it))
                grand.insertChild(p_idx + 1, it)         # 부모 바로 뒤 형제로(내어쓰기와 같다)
        self._restore_cursor([it])

    def _edit_file_node(self, it: QTreeWidgetItem):
        """v1.6.20 K2: 파일 노드 단일 편집 → 디스크상 파일명 변경."""
        old_path = Path(it.data(0, self.DATA_FILE))
        cur_stem = old_path.stem

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("파일명 변경"))
        dlg.setMinimumWidth(560)
        f = QFormLayout(dlg)
        ed_name = QLineEdit(cur_stem)
        ed_name.setMinimumWidth(460)
        f.addRow(tr("파일명 (확장자 제외):") if self._photo_on() else tr("파일명 (.pdf 제외):"), ed_name)
        hint = QLabel(tr("<small>변경 시 디스크상 파일이 함께 이름이 바뀝니다. "
                      "메인 뷰어에서 열려 있으면 잠시 다른 파일로 전환 후 시도하세요.</small>"))
        hint.setStyleSheet("color:#666;"); hint.setWordWrap(True)
        f.addRow("", hint)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dlg)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if run_modal(dlg) != QDialog.DialogCode.Accepted:
            return

        new_stem = ed_name.text().strip()
        if not new_stem or _INVALID_FILENAME_RE.search(new_stem):
            QMessageBox.warning(self, tr("오류"), tr("파일명에 사용할 수 없는 글자가 있습니다."))
            return
        new_path = old_path.with_name(new_stem + old_path.suffix)
        if new_path == old_path:
            return
        if new_path.exists():
            QMessageBox.warning(self, tr("오류"), tr('같은 이름의 파일이 이미 있습니다: {name}').format(name=new_path.name))
            return
        # v1.6.21: 메인 뷰어가 같은 파일을 열고 있으면 잠시 닫도록 알림
        self.releaseFileRequested.emit(str(old_path))
        QApplication.processEvents()
        e = self._rename_bg(old_path, new_path, tr('이름 바꾸는 중: {name}').format(name=old_path.name))
        if e is not None:
            QMessageBox.warning(self, tr("변경 실패"),
                tr('파일 이름 변경 실패: {e}\n다른 프로그램이 파일을 잡고 있을 수 있습니다.').format(e=e))
            self.fileOpCompleted.emit(str(old_path), str(old_path))   # revert → 원본 재로드
            return
        self._live_follow([(str(old_path), str(new_path))], rename=True)   # 261211-103(동영상 보기 SOT §4.8) P3
        self._after_rename(it, old_path, new_path)

    def _live_follow(self, pairs, rename: bool = False, copy: bool = False) -> None:
        """261211-103(동영상 보기 SOT §4.8, 사용자 결정 '늘 함께') P3: 라이브 포토 사진을 옮기거나(이름 바꾸거나·복사하면) 묶여 숨은 짝
        동영상도 같은 줄기·같은 폴더로 — 같은 배경 길(`_rename_bg`·`_copy_bg`). 그 이름이 이미 있으면 짝은 그대로 둔다(덮어쓰지 않는다)."""
        if not self._photo_on():
            return
        for old, new in pairs:
            q = self.live_partner_of(old)
            if not q or not os.path.exists(q):
                continue
            new_p = Path(new)
            tgt = new_p.with_name(new_p.stem + Path(q).suffix)
            if tgt.exists():
                continue
            if copy:
                self._copy_bg(q, tgt, tr('복사 중: {name}').format(name=Path(q).name))
            else:
                self._rename_bg(q, tgt, tr('옮기는 중: {name}').format(name=Path(q).name), move=not rename)
            lm = self.__dict__.get("_live")
            if lm is not None and not copy:
                lm.pop(old, None)
                lm[str(new)] = str(tgt)
                self.__dict__.pop("_live_keys", None)

    def _rename_bg(self, src, dst, label: str, move: bool = False):
        """261014-4(마스터 §4.7.14): 이름 바꾸기·옮기기를 **배경에서**, 잠깐 잡혀 있으면 기다렸다 다시(`rename_when_free`).
        실패면 그 예외, 성공이면 None. 앱이 실행기를 안 넣었으면(단독 위젯·검사) 기다리지 않고 한 번만 — 메인을 세우지 않게."""
        from viewer.pathutil import rename_when_free
        if self._file_op is None:
            try:
                rename_when_free(src, dst, move=move, wait_s=0)
                return None
            except Exception as e:                      # noqa: BLE001
                return e
        return self._file_op(lambda: rename_when_free(src, dst, move=move), label)

    def _copy_bg(self, src, dst, label: str):
        """261105-7(응답성 SOT §4.4): 파일 복사도 **배경에서** — 메인에서 `shutil.copy2` 를 부르면 큰 파일·네트워크 폴더·
        백신 검사 동안 창이 선다. 임시 이름에 쓰고 다 쓰면 바꿔 이름 — 실패하면 반쯤 쓴 파일을 남기지 않는다.
        실패면 그 예외, 성공이면 None. 앱이 실행기를 안 넣었으면(단독 위젯·검사) 그 자리에서 한 번."""
        import os
        src, dst = Path(src), Path(dst)

        def _job():
            tmp =dst.with_name(dst.name + ".polypdf-copy.tmp")
            try:
                shutil.copy2(str(src), str(tmp))
                os.replace(str(tmp), str(dst))
            except BaseException:
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise
        if self._file_op is None:
            try:
                _job()
                return None
            except Exception as e:                      # noqa: BLE001
                return e
        return self._file_op(_job, label)

    def _after_rename(self, it, old_path: Path, new_path: Path):
        """261008-1(마스터 §4.7.14, 사용자 보고 '새로 추가한 PDF 여러 개를 연속으로 이름 변경하면
        꺼질 때가 있다'): 디스크 이름을 바꾼 **뒤** 앱 상태를 새 이름에 맞춘다.

        ① 행 — 대화상자와 `processEvents` 동안 목록이 다시 그려졌으면 `it` 는 이미 지워진
           C++ 객체다. 그대로 `setText` 하면 RuntimeError 이고, Qt 슬롯 안의 처리 안 된 예외는
           앱을 끝낸다(0xC0000409). → 살아 있는지 보고, 아니면 **경로로 다시 찾는다**.
        ② 목록 캐시 — 폴더 모드 `_pdfs_flat`·정렬 통계, 파일 모드 `_file_list`·`_single_file`·
           다시 읽기(`_reload_fn`, ↻·편집 취소가 부른다)가 옛 경로를 들고 있으면, 다음에 다시 그릴 때
           새 이름 파일이 빠지고 없는 옛 파일이 행으로 돌아온다(그 행을 또 바꾸면 '파일 없음').
        ③ 태그·색인·꾸밈 — 파일 이동·폴더 이름 변경과 **같은 길**(`_after_move` + `filesRelocated`).
           종전에는 이름 변경만 이 길을 타지 않아 태그·검색·꾸밈이 옛 이름에 남았다.
        """
        from viewer.pathutil import norm_key
        old_s, new_s = str(old_path), str(new_path)
        try:
            from PyQt6 import sip
            alive = it is not None and not sip.isdeleted(it)
        except Exception:
            alive = it is not None
        node = it if alive else self._file_node_for_path(old_s)
        if node is not None:
            node.setText(0, new_path.stem)
            # 261201-28: 태그 접미의 바탕 이름도 새 이름으로 — 옛 이름이 남으면 다음 `refresh_tag_labels`
            #   (색인 끝·태그 바꿈 등 배경 일 뒤)가 행을 옛 이름으로 되돌렸다(책갈피창·저장 SOT §4.7.14 ①)
            node.setData(0, self.DATA_BASELABEL, new_path.stem)
            node.setData(0, self.DATA_FILE, new_s)
            if node.toolTip(0) == old_s:
                node.setToolTip(0, new_s)
            # 책갈피(자식) 행도 그 파일을 가리킨다 — 다시 펼치지 않아도 새 경로로
            stack = [node.child(i) for i in range(node.childCount())]
            while stack:
                ch = stack.pop()
                if ch.data(0, self.DATA_FILE) == old_s:
                    ch.setData(0, self.DATA_FILE, new_s)
                stack.extend(ch.child(i) for i in range(ch.childCount()))
        ok = norm_key(old_s)

        def _swap(p):
            return Path(new_s) if norm_key(str(p)) == ok else p
        self._pdfs_flat = [_swap(p) for p in self._pdfs_flat]
        if old_s in self._scan_stats:
            self._scan_stats[new_s] = self._scan_stats.pop(old_s)
        if getattr(self, "_file_list", None):
            self._file_list = [_swap(p) for p in self._file_list]
        if self._single_file is not None and norm_key(str(self._single_file)) == ok:
            self._single_file = Path(new_s)
        if self._mode == "single":
            # 파일 모드 다시 읽기는 **지금 목록**을 쓴다(만들 때의 경로를 붙잡지 않는다)
            if len(getattr(self, "_file_list", None) or []) > 1:
                self._reload_fn = lambda: self.load_pdf_files(list(self._file_list))
            elif self._single_file is not None:
                self._reload_fn = lambda: self.load_single_pdf(self._single_file)
        self._after_move(old_path, new_path)                          # 태그 승계
        if node is not None:
            try:
                from PyQt6 import sip
                if not sip.isdeleted(node):
                    self._apply_tag_label(node, new_s)                # 261201-28: 승계한 태그 접미를 새 이름 뒤에
            except Exception:
                pass
        self.fileOpCompleted.emit(old_s, new_s)                       # 본문 다시 열기
        self.filesRelocated.emit([[old_s, new_s]])                    # 색인·꾸밈·검색 범위
        self._notice(tr('이름 변경: {name} → {name1}').format(name=old_path.name, name1=new_path.name))

    def bm_depth(self, item) -> int:
        """261116-2(책갈피창·저장 SOT §4.7.27 ③): 단계 — 파일 줄 0, 파일 바로 아래 첫 책갈피 1, 그 아래 2 …"""
        n = 0
        p = item
        while p is not None and p.data(0, self.DATA_PAGE) is not None and not self._is_file_node(p):
            n += 1
            p = p.parent()
        return n

    def suggest_add_level(self, file_path: str = "") -> tuple:
        """260908-1(사용자 요청): 새 책갈피의 **기본 레벨**과 고를 수 있는 최대 레벨.

        기본값은 **바로 위 책갈피와 같은 레벨** — 목차를 이어 쓰는 것이 보통이라,
        고른 자리의 형제로 놓는 것이 기대에 맞는다. 고른 것이 없으면 맨 끝 항목 기준.
        반환 (기본 레벨, 최대 레벨) — 둘 다 1부터 센다(사용자에게 보이는 수)."""
        anchor = self._selected_bookmark_anchor(file_path)
        if anchor is None:
            return 1, 1
        # 261116-2(§4.7.27 ③): 단계는 bm_depth 하나로 — 종전에는 파일 줄(쪽 값 0 을 가진다)까지 세어 첫 책갈피가 '레벨 2' 로 보였다
        lv = self.bm_depth(anchor)
        return lv, lv + 1          # 같은 단계(기본) 또는 한 단계 아래까지

    def _selected_bookmark_anchor(self, file_path: str = ""):
        """새 책갈피를 놓을 기준이 되는 '고른 책갈피'. 없으면 그 파일의 마지막 책갈피."""
        for it in self.tree.selectedItems():
            if it.data(0, self.DATA_PAGE) is not None                     and not it.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                if not file_path or self._same_file(it, file_path):
                    return it
        node = self._file_node_for_path(file_path) if file_path else None
        if node is not None and node.childCount():
            last = node.child(node.childCount() - 1)
            return last if last.data(0, self.DATA_PAGE) is not None else None
        return None

    def _same_file(self, item, file_path: str) -> bool:
        d = item.data(0, self.DATA_FILE)
        if not d or not file_path:
            return False
        if d == file_path:
            return True
        # 260915-10(응답성 SOT §4.4): `Path.resolve()` 는 노드마다 디스크를 탄다 — 표준 비교 키(SOT §7.0)로
        from viewer.pathutil import norm_key
        return norm_key(d) == norm_key(file_path)

    def _file_node_for_path(self, file_path: str):
        for top in self._iter_file_nodes():
            if self._same_file(top, file_path):
                return top
        return None

    def has_file(self, file_path: str, warn: bool = False) -> bool:
        """261019-3(점검): 이 책갈피창에 그 파일 행이 있나 — 없으면 넣을 곳이 없다(2단에서 다른 창에만 있는 파일).
        `warn` 이면 없을 때 알린다(종전에는 아무 일 없이 '추가됨' 만 떴다)."""
        ok = self._file_node_for_path(file_path) is not None
        if not ok and warn:
            QMessageBox.information(self, tr("책갈피"), tr("이 책갈피창에 '{name}' 이(가) 없어 책갈피를 넣을 수 없습니다.")
                                    .format(name=Path(file_path).name))
        return ok

    def add_bookmark(self, file_path: str, page_1based: int, title: str,
                     level: int = None, depth: int = None) -> None:
        """v1.6.20 K5: 책갈피 추가 (저장 시 PDF 에 반영).

        260908-1(사용자 요청) 세 가지가 바뀌었다.
          - **고른 책갈피 바로 아래**에 넣는다(종전에는 파일 끝에 붙였다).
          - `level` 로 깊이를 정한다. 1 = 고른 것과 같은 레벨(형제),
            2 = 고른 것의 하위. 주지 않으면 같은 레벨.
          - 넣은 **그 하나만** 선택한다(종전에는 이전에 넣은 것까지 다중 선택됐다).
        261116-2(책갈피창·저장 SOT §4.7.27 ①③): `depth` = 단계(파일 아래 첫 책갈피 = 1). 주면 `level` 보다 앞선다 —
        고른 것의 단계 b 와 같으면 형제, b+1 이면 하위, 그보다 작은 k 면 고른 것의 단계 k 조상 바로 뒤 형제.
        """
        # 대상 파일 노드 찾기(경로 슬래시·대소문자 차이에 견고하게 — 260915-10: resolve 대신 norm_key)
        target = self._file_node_for_path(file_path)
        if target is None:
            return
        # placeholder 가 남아있으면 지금 읽는다(261108-17: 펼치기는 배경 읽기라 넣을 자리를 정하려면 그 자리에서)
        if not target.data(0, self.DATA_TOC_LOADED) or target.data(0, self.DATA_TOC_UNREAD):
            self._on_item_expanded(target, sync=True)
            target.setExpanded(True)
        title = (title or "").strip() or tr("(제목 없음)")
        ch = QTreeWidgetItem([f"{title}  (p.{int(page_1based)})"])
        ch.setData(0, self.DATA_FILE, file_path)
        ch.setData(0, self.DATA_PAGE, max(0, int(page_1based) - 1))
        ch.setData(0, self.DATA_TOC_LOADED, True)
        anchor = self._selected_bookmark_anchor(file_path)
        if anchor is not None and depth is not None:      # 261116-2: 단계 → 고른 것에 견준 자리
            b = self.bm_depth(anchor)
            d = max(1, min(int(depth), b + 1))
            if d < b:
                while anchor is not None and self.bm_depth(anchor) > d:
                    anchor = anchor.parent()                  # 단계 d 조상 — 그 바로 뒤 형제로
            level = 2 if d == b + 1 else 1
        with self._quiet_tree():
            if anchor is None:
                target.addChild(ch)                 # 책갈피가 하나도 없으면 끝에
            elif int(level or 1) >= 2:
                anchor.insertChild(0, ch)           # 고른 것의 **하위** 첫 자리
                anchor.setExpanded(True)
            else:
                par = anchor.parent() or target     # 고른 것의 **바로 아래 형제**
                par.insertChild(par.indexOfChild(anchor) + 1, ch)
            target.setExpanded(True)
            p = ch.parent()
            while p is not None:
                p.setExpanded(True); p = p.parent()
            # 260908-1: **넣은 하나만** 선택 — 종전에는 이전 것들이 남아 다중 선택됐다.
            self.tree.clearSelection()
            ch.setSelected(True)
            self.tree.setCurrentItem(ch)
        self.tree.scrollToItem(ch)
        self._mark_dirty()

    def replace_file_bookmarks(self, file_path: str, bookmarks: list) -> bool:
        """261019-1(마스터 §4.4.2): 그 파일 행의 책갈피를 통째로 바꾼다 — **저장 안 됨**(PDF 는 [저장] 때).
        `bookmarks` = [(제목, 쪽 1-based, 레벨 0-based)]. 바꾸기 전 모양은 되돌리기 기준으로 남는다
        (편집 모드일 때 — 부르는 쪽이 먼저 켠다). 파일 행이 없으면 목록에 더한다."""
        target = self._file_node_for_path(file_path)
        if target is None:
            self.add_or_refresh_file(file_path)
            target = self._file_node_for_path(file_path)
            if target is None:
                return False
        if not target.data(0, self.DATA_TOC_LOADED):
            self._on_item_expanded(target, sync=True)   # 지금 책갈피를 읽어 둔다 — 되돌리기 '전' 모양
        self.tree.setCurrentItem(target)
        self._bm_cache_unit(target)
        with self._quiet_tree():
            target.takeChildren()
            stack, levels = [target], [-1]
            for title, page, level in bookmarks:
                lv = max(0, int(level))
                while len(levels) > 1 and levels[-1] >= lv:
                    stack.pop(); levels.pop()
                ch = QTreeWidgetItem([str(title).strip() or tr("(제목 없음)")])
                ch.setData(0, self.DATA_FILE, str(target.data(0, self.DATA_FILE)))
                ch.setData(0, self.DATA_PAGE, max(0, int(page) - 1))
                ch.setData(0, self.DATA_TOC_LOADED, True)
                stack[-1].addChild(ch)
                stack.append(ch); levels.append(lv)
            target.setData(0, self.DATA_TOC_LOADED, True)
            target.setData(0, self.DATA_TOC_UNREAD, False)
            target.setExpanded(True)
        self.tree.setCurrentItem(target)
        self.tree.scrollToItem(target)
        self._mark_dirty()
        return True

    # ---- 260606-4: 책갈피 생성/편집 완료 후 새로고침(목록 유지) ----------
    def _refresh_file_toc(self, item: QTreeWidgetItem):
        """파일 노드의 내부 책갈피(TOC) 자식을 디스크에서 다시 읽어 갱신.
        261114-12(§4.7.3): '모두 접기' 상태면 그 줄의 펼침은 그대로 — 접혀 있던 줄은 접힌 채(책갈피는 펼칠 때 읽는다)."""
        was = item.isExpanded()
        self.__dict__["_edited"] = [it for it in self._edited_rows() if it is not item]      # 261211-225: 고침은 디스크 값으로 바뀐다
        for i in reversed(range(item.childCount())):
            item.takeChild(i)
        item.setData(0, self.DATA_TOC_LOADED, False)
        item.setData(0, self.DATA_TOC_UNREAD, False)
        fp = item.data(0, self.DATA_FILE)
        if fp:
            self._attach_toc_placeholder(item, Path(fp))
        item.setExpanded(False)
        if self.is_collapse_all_mode() and not was:
            return
        item.setExpanded(True)        # itemExpanded → _on_item_expanded 가 lazy load
        if self.tree.signalsBlocked():
            self._on_item_expanded(item)          # 261211-246: 신호를 막고 부른 길(다른 창 저장 뒤 다시 읽기)은 '…' 만 남았다

    def add_or_refresh_file(self, file_path: str, after: str = None):
        """기존 트리 목록을 유지한 채 해당 파일 노드를 추가하거나 책갈피를 갱신.

        260915-1(마스터 §4.7.5): `after` = 이 파일을 만든 원본. 원본을 못 덮어써 새 이름으로
        저장했을 때, 새 노드를 **원본 바로 아래**(같은 부모)에 넣고 원본 노드는 디스크 상태로
        다시 읽는다 — 편집은 새 파일로 갔으니 원본 노드에 편집한 책갈피가 남아 있으면 안 된다."""
        fp = Path(file_path)
        # 260915-10(응답성 SOT §4.4): 종전에는 노드마다 `Path.resolve()`(디스크 조회)를 두 번씩 불러
        #   파일 300개 폴더에서 저장 뒤 0.4~0.6초 메인이 섰다. 표준 비교 키(SOT §7.0)로 — 파일시스템을 타지 않는다.
        from viewer.pathutil import norm_key
        fk = norm_key(fp)
        ak = norm_key(after) if after else None

        anchor = None
        for top in self._iter_file_nodes():         # 260901-2: 트리 보기 포함
            d = top.data(0, self.DATA_FILE)
            if not d:
                continue
            dk = norm_key(d)
            if dk == fk:
                self._refresh_file_toc(top)
                self._place_by_sort(top, fp)          # 261019-7: 저장으로 수정일·크기가 바뀌었으면 자리도
                self.tree.setCurrentItem(top)
                self.tree.scrollToItem(top)
                return
            if ak is not None and anchor is None and dk == ak:
                anchor = top
        # 없으면 새 파일 노드로 추가(기존 목록은 그대로) — 원본이 있으면 그 바로 아래, 없으면 맨 끝
        item = QTreeWidgetItem([fp.stem])
        item.setData(0, self.DATA_FILE, str(fp))
        item.setData(0, self.DATA_PAGE, 0)
        item.setIcon(0, self._leaf_icon())          # 260902-5: 파일 표식
        self._attach_toc_placeholder(item, fp)
        if anchor is not None:
            self._refresh_file_toc(anchor)
            anchor.setExpanded(False)
            par = anchor.parent()
            if par is not None:
                par.insertChild(par.indexOfChild(anchor) + 1, item)
            else:
                self.tree.insertTopLevelItem(self.tree.indexOfTopLevelItem(anchor) + 1, item)
        else:
            self.tree.addTopLevelItem(item)
        if self._mode == "flat" and fp not in self._pdfs_flat:
            self._pdfs_flat.append(fp)
            self._order_shown.append(fp)             # 261115-4(§4.7.24): 되살리기 차례에도
        self._place_by_sort(item, fp)                # 261019-7: 고른 정렬대로 제자리에(새로 고침 없이)
        if not self.is_collapse_all_mode():          # 261114-12(§4.7.3): 모두 접기 상태면 새 줄도 접힌 채
            item.setExpanded(True)
        self.tree.setCurrentItem(item)
        self.tree.scrollToItem(item)

    def _place_by_sort(self, item, fp) -> None:
        """261019-7(마스터 §4.7.22, 사용자 보고 '수정일로 정렬 시 새로 만든 파일이 맨 뒤로 가고 새로 고쳐야 앞으로 온다'):
        파일 행 하나를 **지금 정렬 기준**(이름·수정일·크기)에 맞는 자리로 옮긴다 — 목록 전체를 다시 그리지 않는다
        (펼침·선택·저장 안 한 책갈피가 그대로). '책갈피 순'이면 종전대로(원본 바로 아래·맨 끝). 같은 부모 안의 파일 행끼리만 견준다."""
        mode = self._sort_combo.currentData() if hasattr(self, "_sort_combo") else self.SORT_BOOK
        flat = getattr(self, "_mode", "") == "flat"
        if mode == self.SORT_BOOK:
            if not flat:
                return                                # bookmarks.json 순서가 곧 '책갈피 순' — 원본 바로 아래
            mode = self.SORT_NAME                     # 261019-7(점검): 평탄 목록의 '책갈피 순' 은 이름 순으로 보인다(`_sorted_flat`)
        try:
            st = _stat(fp)
            self._scan_stats[str(fp)] = (st.st_size, st.st_mtime)   # 새 값으로(정렬 키 캐시)
        except Exception:
            pass
        # 트리 보기 + 수정일 순은 같은 층의 폴더와 파일을 섞어 늘어놓는다(`_mtime_fill_plan`) — 폴더도 견준다
        mixed = mode == self.SORT_MTIME and bool(getattr(self, "_view_tree", False))

        def key(path):
            p = Path(path)
            if mode == self.SORT_NAME:
                return (p.stem.lower(),)
            sz, mt = self._sort_stat(p)
            return (-(mt if mode == self.SORT_MTIME else sz),)

        def newest(folder) -> float:
            m = 0.0
            for i in range(folder.childCount()):
                c = folder.child(i)
                if self._is_file_node(c):
                    m = max(m, self._sort_stat(Path(c.data(0, self.DATA_FILE)))[1])
                elif c.data(0, self.DATA_IS_FOLDER):
                    m = max(m, newest(c))
            return m

        def row_key(it):
            if self._is_file_node(it):
                d = it.data(0, self.DATA_FILE)
                return key(d) if d else None
            if mixed and it.data(0, self.DATA_IS_FOLDER):
                return (-newest(it),)
            return None

        self._move_row_to(item, row_key(item), row_key)
        if mixed:                                     # 새 파일이 들어간 폴더들도 새 수정일 자리로
            p = item.parent()
            while p is not None and p.data(0, self.DATA_IS_FOLDER):
                self._move_row_to(p, row_key(p), row_key)
                p = p.parent()

    def _move_row_to(self, item, mine, row_key) -> None:
        """같은 부모 안에서 `row_key` 가 있는 행끼리 견주어 `mine` 자리로 옮긴다 — 선택·현재 항목·하위 펼침은 그대로."""
        if mine is None:
            return
        par = item.parent()
        n = par.childCount() if par is not None else self.tree.topLevelItemCount()
        at = (lambda i: par.child(i)) if par is not None else self.tree.topLevelItem
        cur = par.indexOfChild(item) if par is not None else self.tree.indexOfTopLevelItem(item)
        target = None
        ranked = []
        for i in range(n):
            it = at(i)
            if it is item:
                continue
            k = row_key(it)
            if k is None:
                continue
            ranked.append(i)
            if target is None and k > mine:
                target = i
        if target is None:                            # 모두보다 뒤 — 견준 마지막 행 다음
            target = (ranked[-1] + 1) if ranked else n
        if target > cur:
            target -= 1                               # 빼낸 뒤 위치
        if target == cur:
            return
        # 떼었다 붙이면 Qt 가 선택·현재 항목·하위 펼침을 잊는다 — 떠 두었다가 되살린다
        opened = []

        def walk(node):
            for i in range(node.childCount()):
                c = node.child(i)
                if c.isExpanded():
                    opened.append(c)
                walk(c)
        walk(item)
        from PyQt6.QtCore import QItemSelectionModel
        expanded = item.isExpanded()
        cur_item = self.tree.currentItem()
        selected = [it for it in self.tree.selectedItems()]
        with self._quiet_tree():
            if par is not None:
                par.takeChild(cur)
                par.insertChild(target, item)
            else:
                self.tree.takeTopLevelItem(cur)
                self.tree.insertTopLevelItem(target, item)
            item.setExpanded(expanded)
            for c in opened:
                c.setExpanded(True)
            if cur_item is not None:
                self.tree.setCurrentItem(cur_item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            for it in selected:
                it.setSelected(True)

    # ---- 260606-9: 활성 창 위치에 해당하는 책갈피 선택·스크롤 -------------
    def select_for_page(self, file_path: str, page0: int):
        """주어진 파일·페이지(0-based)에 해당하는 책갈피를 선택·스크롤(네비게이션 없음).
        260609-11: 편집 모드에서도 동작(요청). blockSignals 로 네비게이션은 발생 안 함."""
        if not file_path:
            return
        # 260829(§19.11 P-D): Path.resolve() 는 항목마다 디스크 syscall(_getfinalpathname)을
        #   부른다 — 페이지 이동마다 파일 수만큼 반복돼(실측 732회/페이지, 127ms) 유휴 복귀
        #   프리징의 주범이었다. 프로젝트 표준 norm_key(normcase+normpath, 순수 문자열)로 교체.
        try:
            from viewer.pathutil import norm_key
            fpk = norm_key(file_path)
        except Exception:
            fpk = str(file_path).lower()
            def norm_key(p):  # 폴백 — 동일 규칙 근사
                return str(p).lower()
        if self._nav_ahead(fpk, norm_key):
            return                                  # 261115-10(§4.7.3): 이미 다른 파일로 옮겼다 — 늦게 온 앞 파일 알림은 고른 줄을 되돌리지 않는다
        top = None
        for it in self._iter_file_nodes():          # 260901-2: 트리 보기 포함
            d = it.data(0, self.DATA_FILE)
            if d and (d == str(file_path) or norm_key(d) == fpk):
                top = it
                break
        if top is None:
            return
        if self._keep_collapsed(top):
            # 261114-3(§4.7.3, 사용자 지시 '빠르게 위아래 파일을 이동하며 표지만'): 모두 접기 상태의 접힌 파일 줄은
            #   책갈피를 읽지도 펼치지도 않고 **파일 줄**을 고른다 — 안쪽 책갈피를 고르면 scrollToItem 이 부모를 펼친다.
            if len(self.tree.selectedItems()) <= 1 and self.tree.currentItem() is not top:
                self.tree.blockSignals(True)
                self.tree.setCurrentItem(top)
                self.tree.blockSignals(False)
            self.tree.scrollToItem(top)
            return
        if not top.data(0, self.DATA_TOC_LOADED):
            self._on_item_expanded(top, sync=True)   # 261108-17: 아래에서 바로 걷는다 — 그 자리에서(대개 열린 문서 → toc_provider)
            top.setExpanded(True)          # TOC lazy load
        best = [None, -1]                  # [item, page]

        def walk(node):
            for k in range(node.childCount()):
                ch = node.child(k)
                if ch.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                    continue
                pg = ch.data(0, self.DATA_PAGE)
                if pg is not None and int(pg) <= page0 and int(pg) >= best[1]:
                    best[0] = ch
                    best[1] = int(pg)
                walk(ch)
        walk(top)
        # 260611-9: 다중 선택 중이면 동기화로 선택을 깨지 않음(다중선택 보존). 스크롤만.
        if len(self.tree.selectedItems()) > 1:
            if best[0] is not None:
                self.tree.scrollToItem(best[0])
            return
        target = best[0] or top
        # 260611-8: 같은 페이지에 책갈피가 여러 개여도, 현재 선택이 이미 그 페이지면 유지.
        #   (기존엔 동일 페이지의 '마지막' 책갈피로 옮겨가던 문제)
        cur = self.tree.currentItem()
        if cur is not None and best[0] is not None:
            cpg = cur.data(0, self.DATA_PAGE)
            if (cpg is not None and not cur.data(0, self.DATA_IS_TOC_PLACEHOLDER)
                    and int(cpg) == best[1]):
                # 260902-1: 트리 보기에서는 최상위 조상이 **폴더 행**이라 `top` 과 달라져
                #   '같은 파일' 판정이 항상 실패 → 파일 노드를 클릭해도 첫 책갈피로 튀고,
                #   같은 페이지의 여러 책갈피 중 마지막만 골라지던 결함. 소속 파일 노드로 비교.
                if self._file_node_of(cur) is top:
                    target = cur
        if self.is_collapse_all_mode():
            # 261115-10(§4.7.3): 모두 접기 상태 — 접힌 책갈피 안이면 보이는 가장 가까운 조상을 고른다(펼치지 않는다)
            vis, p = target, (target.parent() if target is not top else None)
            while p is not None:
                if not p.isExpanded():
                    vis = p                          # 위로 갈수록 바깥 — 가장 바깥 접힌 줄이 보이는 줄
                if p is top:
                    break
                p = p.parent()
            target = vis
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(target)
        self.tree.blockSignals(False)
        self.tree.scrollToItem(target)

    # ---- 위/아래 이동 (v1.6.19) -----------------------------------------
    def _op_move_up(self):
        self._move(-1)

    def _op_move_down(self):
        self._move(+1)

    def _move(self, direction: int):
        """다중 선택 일괄 이동. 같은 부모 안에서 한 칸씩. 부모 경계 존중."""
        items = [it for it in self.tree.selectedItems()
                 if not it.data(0, self.DATA_IS_TOC_PLACEHOLDER)]
        if not items:
            return
        units = self._units_of(items)
        # 부모별 그룹화
        groups: dict = {}
        for it in items:
            key = id(it.parent()) if it.parent() is not None else 0
            groups.setdefault(key, []).append(it)
        moved = 0
        # 261116-3(책갈피창·저장 SOT §4.7.28): 같은 부모 안에서만 — 파일 첫·마지막 책갈피는 그 자리에 머문다.
        #   떼었다 붙이는 동안 신호를 막는다(§4.7.2 — 현재 줄이 사라지면 본문이 옆 책갈피로 튀었다).
        with self._quiet_tree():
            for grp in groups.values():
                parent = grp[0].parent()
                def idx_of(x):
                    return (parent.indexOfChild(x) if parent is not None
                            else self.tree.indexOfTopLevelItem(x))
                grp.sort(key=idx_of, reverse=(direction > 0))    # 위로 = 오름차순, 아래로 = 내림차순
                n = parent.childCount() if parent is not None else self.tree.topLevelItemCount()
                for it in grp:
                    idx = idx_of(it)
                    new_idx = idx + direction
                    if new_idx < 0 or new_idx >= n:
                        continue
                    if parent is not None:
                        parent.takeChild(idx)
                        parent.insertChild(new_idx, it)
                    else:
                        self.tree.takeTopLevelItem(idx)
                        self.tree.insertTopLevelItem(new_idx, it)
                    it.setSelected(True)
                    moved += 1
        self._restore_cursor(items)
        if not moved:
            self._notice(tr("맨 위 책갈피라 더 위로 옮길 수 없습니다 — 파일 밖으로는 옮기지 않습니다.") if direction < 0
                         else tr("맨 아래 책갈피라 더 아래로 옮길 수 없습니다 — 파일 밖으로는 옮기지 않습니다."))
            return
        self._mark_dirty(units)

    def _restore_cursor(self, items: list):
        """260902-5(사용자 보고): 이동·들여쓰기 뒤 **현재 항목(커서)** 이 옮긴 책갈피에 남게.

        take/insert 로 노드를 옮기면 Qt 가 현재 항목을 비우고 선택도 풀린다(단일 선택은
        커서가 사라지고, 들여쓰기는 다중 선택도 풀렸다). 옮긴 것들을 다시 선택하고 첫
        항목을 현재로 — blockSignals 로 감싸 네비게이션(파일 이동)은 일으키지 않는다."""
        items = [it for it in items if it is not None]
        if not items:
            return
        from PyQt6.QtCore import QItemSelectionModel
        self.tree.blockSignals(True)
        try:
            for it in items:
                par = it.parent()
                while par is not None:            # 접힌 부모 안으로 들어갔으면 펼쳐서 보이게
                    par.setExpanded(True); par = par.parent()
            # ★ setCurrentItem 은 기본 명령이 ClearAndSelect 라 **다른 선택을 지운다**(다중
            #   선택이 풀리던 원인). 커서만 옮기는 NoUpdate 로 현재 항목을 잡고, 선택은 따로.
            self.tree.selectionModel().setCurrentIndex(
                self.tree.indexFromItem(items[0]), QItemSelectionModel.SelectionFlag.NoUpdate)
            for it in items:
                it.setSelected(True)
        finally:
            self.tree.blockSignals(False)
        self.tree.scrollToItem(items[0])

    # ---- 저장: 평탄화 → apply_bookmarks_to_pdf -------------------------
    def _op_save(self, file_path: str = None, quiet: bool = False):
        """💾 저장. `file_path` 를 주면 그 파일(261008-1: 책갈피창 우클릭 '저장' — 옛 '저장(PolyPDF용)').
        `quiet` — 편집 모드를 끌 때의 [저장](바뀐 것이 없어도 알리지 않는다). 사용자가 취소하면 False."""
        self._flush_body_inputs()         # 261211-211: 본문 위에서 쓰는 중인 칸을 먼저 확정
        # 260611-18(A4): 책갈피 변경이 없어도 개체/주석(page_meta) 변경이 있으면 저장.
        meta_dirty = bool(self._meta_is_dirty and self._meta_is_dirty())
        target = self._file_node_for_path(file_path) if file_path else self._target_file_item()
        if target is None or not target.data(0, self.DATA_FILE):
            if meta_dirty:
                self._commit_meta()      # 개체만 삽입한 경우 — 트리 선택 없이도 저장
                return
            QMessageBox.information(self, tr("안내"), tr("편집할 PDF 파일을 트리에서 선택하세요."))
            return
        src = Path(target.data(0, self.DATA_FILE))
        if not src.exists():
            QMessageBox.warning(self, tr("오류"), tr('원본 PDF 없음: {src}').format(src=src))
            return
        if src.suffix.lower() != ".pdf":
            # 261103-19(사진 보기 SOT 4.14 G1): 사진 등은 책갈피·쪽 편집 저장이 없다 — 꾸밈(사이드카)만 남기고 원본은 건드리지 않는다
            self.forget_edited(src)
            self._commit_meta()
            return
        # 261211-246: 위·아래 책갈피창 가운데 **고친** 창의 값만 [(title, page_1based, level)] · 아무도 고치지 않았으면 None(원본 그대로) —
        #   종전에는 원본과 다르기만 하면 이 창의 줄을 써, 펼쳐 둔 뒤 다른 곳에서 더한 책갈피를 지웠다
        ask = getattr(self, "_edited_toc", None)
        bookmarks_raw = ask(str(src)) if callable(ask) else (self._toc_rows_of(target) if self.toc_changed(str(src)) else None)
        # 260606-13: 원본 PDF의 현재 책갈피(TOC)와 비교해 '실제 변경 여부'로 메시지 결정
        orig = self._read_orig_toc(src)
        # 261008-1(§4.7.13): 아직 펼쳐 읽지 않은 파일은 트리에 책갈피가 **없을 뿐** 지운 것이 아니다.
        #   우클릭 '저장' 은 접힌 파일에서 흔히 눌린다 — 그대로 비교하면 '모든 책갈피가
        #   제거되었습니다' 를 묻고, 예를 누르면 책갈피가 실제로 지워졌다. → 원본 책갈피 그대로 둔다.
        # 261211-224: 그대로면 None — 저장이 원본 책갈피를 다시 쓰지 않는다(쪽 안 위치·색·펼침이 남는다).
        #   원본을 읽지 못했으면(orig None) 고친 것이 있을 때만 이 창의 값을 쓴다.
        if bookmarks_raw is not None and (bookmarks_raw == orig or (orig is None and not (bookmarks_raw and self.is_edited(src)))):
            bookmarks_raw = None
        # 260821: 썸네일에서 페이지 삭제/이동이 있으면 앱이 페이지 재구성 + 책갈피 remap 으로 저장.
        #   (기존엔 페이지 편집이 이 저장 경로에 없어 '변경 사항이 없습니다'로 저장 안 되던 버그)
        # 261008-1(마스터 §4.7.13): 쪽 편집은 **본문에 열린 파일**의 것이다. 우클릭은 선택만 바꾸고
        #   본문은 그대로라(260902-3) 다른 파일을 눌러 저장하면 그 편집이 엉뚱한 파일에 들어갈 수
        #   있었다 → 저장 대상이 본문 파일일 때만 쪽 편집 저장으로 간다(아니면 편집은 그대로 남는다).
        if self._page_edit_here is not None:
            self._page_edit_here(str(src))
        if (self._page_edit_dirty and self._page_edit_dirty() and self._page_edit_save
                and self._is_main_file(str(src))):
            if self._page_edit_save(str(src), bookmarks_raw) is False:
                return False                  # 261211-214(§4.7.33): 취소·실패 — 책갈피 고침 표시를 끄지 않는다
            self.forget_edited(src)
            self._commit_meta()
            # 261019-1: 저장 안 한 OCR·단어장도 함께 확정 — 저장이 끝난 **뒤**(확정은 배경 작업이라 이벤트를 돌린다:
            #   저장이 미뤄 둔 안내 창이 저장 도중에 뜨지 않게)
            QTimer.singleShot(0, lambda s=src: self._commit_study(s))
            return
        # 261107-30(텍스트 창 SOT §5.4.1): 앱 OCR 을 PDF 글자층에 넣을지 묻는다 — 넣으면 그 임시 파일을 바탕으로 저장(한 번).
        #   쪽 편집이 함께 있는 저장(위)은 이번에는 묻지 않는다 — 쪽 번호가 바뀌므로 다음 [저장] 때 묻는다
        layer = None
        fn = getattr(self, "_ocr_layer_fn", None)
        if callable(fn):
            try:
                layer = fn(str(src))
            except Exception as e:
                QMessageBox.warning(self, tr("저장"), tr("OCR 글자층을 만들지 못했습니다 — 넣지 않고 저장합니다.\n\n원인: {e}").format(e=e))
                layer = None
            if layer == "cancel":
                return False
        try:
            return self._op_save_write(src, bookmarks_raw, orig, meta_dirty, layer, quiet)
        finally:
            if layer is not None and hasattr(layer, "discard"):
                layer.discard()

    def _op_save_write(self, src, bookmarks_raw, orig, meta_dirty, layer, quiet):
        """`_op_save` 의 쓰기 — `layer` 가 있으면 글자층을 넣은 임시 PDF 를 바탕으로 책갈피를 얹어 저장한다(§5.4.1)."""
        base = Path(layer.tmp) if layer is not None else src
        # 261017-15(§4.7.13, 점검): '다른 이름으로 저장' 이면 책갈피가 그대로여도 새 파일을 만든다(아래 길) —
        #   종전엔 이 가지에서 사본을 원본에 넣고 끝나 **원본을 덮어썼다**
        save_as = bool(self._is_save_as())
        from viewer import doc_meta as _dm
        info_fields = _dm.pending(src)   # 261107-31(마스터 §4.12): 문서 정보 고침이 있으면 책갈피가 그대로여도 쓴다
        from viewer import form_fill as _ff
        form_fields = _ff.pending(src)  # 261128-13(편집 꾸밈 SOT §4.6.14): 서식 체크박스도 — 있으면 책갈피가 그대로여도 쓴다
        if bookmarks_raw is None and not save_as and layer is None and not info_fields and not form_fields:
            self.forget_edited(src)
            node = self._file_node_for_path(str(src))
            if orig is not None and node is not None and self._toc_rows_of(node) not in (None, orig):
                with self._quiet_tree():
                    self._refresh_file_toc(node)          # 261211-246: 낡은 줄 — 원본의 것으로 다시 보인다
            self._commit_meta()          # 개체/주석 등 page_meta 변경은 저장
            mirrored = self._run_after_save(str(src))
            studied = self._commit_study(src)    # 261019-1: 책갈피는 그대로여도 OCR·단어장은 확정
            if quiet:
                pass
            elif studied:
                QMessageBox.information(self, tr("저장"), tr("저장하지 않았던 OCR·단어장 결과를 저장했습니다."))
            elif not meta_dirty and not mirrored:
                QMessageBox.information(self, tr("책갈피 저장"), tr("변경 사항이 없습니다."))
            return
        if bookmarks_raw is not None and not bookmarks_raw and orig:
            # 모든 책갈피 삭제(기존 대비 변경) → 책갈피 없는 PDF로 저장 확인
            if QMessageBox.question(
                self, tr("책갈피 저장"),
                tr("모든 책갈피가 제거되었습니다.\n기존 책갈피를 지운 PDF로 저장할까요?")
            ) != QMessageBox.StandardButton.Yes:
                return
        # 벤더링된 pdf_bookmarker 사용
        try:
            from viewer import bookmarker_bridge as bridge
            # 260822: 임시로 생성 후 목적지 배치(기본=원본 덮어쓰기, Shift=_edited(충돌 시 (k)))
            tmp = src.with_name(src.stem + "_book_savetmp.pdf")

            def _write():
                # 261102-4(응답성 SOT §4.4): 쓰개 불러오기(`pdf_bookmarker`·pypdf import)도 배경에서 — 처음 [저장] 때
                #   메인에서 불러와 1.1초 섰다(_96 실측)
                if not bridge.is_available():
                    raise RuntimeError(bridge.get_status())
                import pdf_bookmarker as pb  # alias 등록됨
                bms = None if bookmarks_raw is None else [pb.Bookmark(title=t, page=p, level=l) for (t, p, l) in bookmarks_raw]
                o = bridge.apply_to_pdf(base, tmp, bms)
                if info_fields:                         # 261107-31(마스터 §4.12): 문서 정보 고침도 같은 임시 파일에
                    _dm.write_info(o, info_fields, source=src)
                if form_fields:
                    _ff.write_fields(o, form_fields, source=src)
                return o
            # 261019-1(응답성 SOT §4.4): pypdf 로 파일 전체를 다시 쓰는 일이라 배경에서(앱의 `_file_op_bg`) —
            #   책갈피 자동 생성 결과도 이제 이 [저장] 으로 쓰여 큰 문서가 흔해졌다
            if self._file_op is not None:
                _res = {}
                _e = self._file_op(lambda: _res.update(out=_write()), tr("책갈피 쓰는 중…"))
                if _e is not None:
                    raise _e
                out = _res["out"]
            else:
                out = _write()
            if self._finalize_save is not None:
                out = self._finalize_save(str(src), str(out))
            else:
                _dst = src.with_name(src.stem + "_edited.pdf")
                import os as _os
                _os.replace(str(out), str(_dst)); out = str(_dst)
        except Exception as e:
            from viewer.file_overwrite import SaveCancelled
            if isinstance(e, SaveCancelled):          # 260915-2: 사용자가 취소 — 편집은 그대로 남는다
                return
            # 261103-10(단어학습 SOT §14.21): PDF 쓰기가 실패해도 그 파일의 보류 OCR·단어장은 PDF 와 별개라 저장한다 —
            #   종전엔 함께 버려져(저장 안 됨으로 남아) 사용자가 우측 아래 단추를 따로 눌러야 했고, 'Could not read
            #   Boolean object' 같은 원문만 보여 무엇이 저장 안 됐는지 알 수 없었다
            studied = self._commit_study(src)
            msg = tr("책갈피를 PDF 에 쓰지 못했습니다 — 책갈피 고침은 '저장 안 됨' 으로 남습니다.\n\n원인: {e}").format(e=e)
            if studied:
                msg += "\n\n" + tr("OCR·단어장 결과는 따로 저장했습니다.")
            QMessageBox.warning(self, tr("저장 실패"), msg)
            return
        if layer is not None:
            layer.done(str(out))         # 261107-30: 넣은 쪽의 OCR 서명·반영 표시
        if info_fields:
            _dm.clear_pending(src)       # 261107-31: 문서 정보 고침이 들어갔다
        if form_fields:
            _ff.clear_pending(src)       # 261128-13: 서식 체크박스도 들어갔다
        self.forget_edited(src)
        self._commit_meta()              # 260611-18(A4): 책갈피+개체 동시 저장
        QTimer.singleShot(0, lambda s=src: self._commit_study(s))   # 261019-1: OCR·단어장 확정은 저장이 끝난 뒤(위와 같은 까닭)
        # 261017-15(§4.7.9, 점검): 사본은 **다시 열기 전에** 넣고(reopen=False) 여는 것은 bookmarksEdited 한 번 —
        #   종전엔 사본이 한 번 더 열어 두 번 깜빡였다. 새 이름이면 꾸밈·숨김·링크는 `_finalize_save` 가 이미 옮겼다(261112-12, §4.7.5 의 3)
        self._run_after_save(str(out), reopen=False)
        self.bookmarksEdited.emit(str(src), str(out))

    def _run_after_save(self, path: str, reopen: bool = True) -> bool:
        """261011-2(§4.7.16): 저장 뒤 꾸밈·하이퍼링크·태그 사본을 PDF 에(다른 뷰어에 보이게). 넣었으면 True.
        `reopen=False` 는 부른 쪽이 곧 다시 열 때(261017-15)."""
        if self._after_save is None:
            return False
        try:
            return bool(self._after_save(path, reopen=reopen))
        except Exception:
            return False

    def _is_main_file(self, path: str) -> bool:
        """그 경로가 본문(쪽 썸네일)에 열린 파일인가. 본문을 알 수 없으면 True(종전 동작)."""
        if not callable(self._current_file_getter):
            return True
        try:
            cur = self._current_file_getter()
        except Exception:
            return True
        if not cur:
            return True
        from viewer.pathutil import norm_key
        return norm_key(str(cur)) == norm_key(str(path))

    def save_doc_meta_pending(self) -> bool:
        """261107-31(마스터 §4.12): 남은 문서 정보 고침을 파일마다 [저장] 길로(편집 모드 끌 때·종료 창). 모두 들어갔으면 True."""
        from viewer import doc_meta as _dm
        from viewer import form_fill as _ff          # 261128-13(편집 꾸밈 SOT §4.6.14): 서식 체크박스 보류도 같은 길
        for p in list(dict.fromkeys(_dm.pending_paths() + _ff.pending_paths())):
            if not Path(p).exists():
                _dm.clear_pending(p)                 # 지운 파일 — 쓸 곳이 없다
                _ff.clear_pending(p)
                continue
            if self._op_save(str(p), quiet=True) is False:
                return False
        return not (_dm.has_pending() or _ff.has_pending())

    def _commit_meta(self):
        """260611-18(A4): page_meta 미저장 변경을 디스크에 저장(+썸네일 반영)."""
        if self._meta_commit:
            try:
                self._meta_commit()
            except Exception:
                pass

    def all_file_paths(self) -> list:
        """260606-15: 트리의 최상위 파일 노드 경로 목록(PDF 병합 좌측 리스트용).
        261103-20(사진 보기 SOT 4.12): 같은 이름의 앞 정의(260616-3, 검색 범위용)는 이 정의에 덮여 죽은 코드였다 — 지웠다(동작 그대로)."""
        out = []
        if self._photo_on():                        # 261211-215: 사진 모드 목록에는 PDF 가 없다 — 수만 줄을 훑지 않는다
            return out
        for it in self._iter_file_nodes():          # 260901-2: 트리 보기 포함
            d = it.data(0, self.DATA_FILE)
            if d and str(d).lower().endswith(".pdf"):
                out.append(str(d))
        return out

    def selected_file_paths(self) -> list:
        """260825: 선택된 PDF 파일 노드 경로(트리 순서·중복 제거) — 여러 파일 인쇄용.

        QTreeWidgetItem 은 unhashable 이라 set 에 넣으면 예외 → item.isSelected() 로 판정."""
        out, seen = [], set()

        def walk(item):
            for i in range(item.childCount()):
                ch = item.child(i)
                d = ch.data(0, self.DATA_FILE)
                if ch.isSelected() and d and str(d).lower().endswith(".pdf"):
                    s = str(d)
                    if s not in seen:
                        seen.add(s); out.append(s)
                walk(ch)

        walk(self.tree.invisibleRootItem())
        return out

    def ordered_pdf_files(self) -> list:
        """260609-28: 책갈피창 시각 순서(깊이우선 전위)대로 '구별되는' PDF 파일 경로 목록.

        분할본 bookmarks.json 은 챕터 그룹 아래 파일 리프가 **중첩**될 수 있어
        최상위만 보는 all_file_paths() 로는 파일 경계 이동이 동작하지 않는다.
        모든 깊이의 파일 리프(TOC 자식은 부모와 같은 경로 → 중복 제거)를
        순서대로 모은다 — 파일 단위 위/아래 이동의 기준 목록."""
        out, seen = [], set()

        def walk(item):
            for i in range(item.childCount()):
                ch = item.child(i)
                d = ch.data(0, self.DATA_FILE)
                if d and str(d).lower().endswith(".pdf"):
                    s = str(d)
                    if s not in seen:
                        seen.add(s); out.append(s)
                walk(ch)

        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            d = it.data(0, self.DATA_FILE)
            if d and str(d).lower().endswith(".pdf"):
                s = str(d)
                if s not in seen:
                    seen.add(s); out.append(s)
            walk(it)
        return out

    @staticmethod
    def _read_orig_toc(src):
        """원본 PDF의 현재 책갈피를 (title, page_1based, level) 리스트로(비교용). 읽지 못했으면 **None** — '없음([])' 이 아니다(261211-224)."""
        try:
            import fitz
            from viewer.page_edit_build import read_toc, toc_rows
            with fitz.open(str(src)) as d:
                if d.needs_pass:
                    from viewer import secure_store
                    pw = secure_store.recall_any(str(src))
                    if not (pw and d.authenticate(pw)):
                        return None
                return toc_rows(read_toc(d, simple=True))
        except Exception:
            return None

    def _walk_collect(self, node: QTreeWidgetItem, level: int, out: list):
        for i in range(node.childCount()):
            ch = node.child(i)
            if ch.data(0, self.DATA_IS_TOC_PLACEHOLDER):
                continue
            page = ch.data(0, self.DATA_PAGE)
            if page is None:
                # 파일이지만 페이지 없음 — 스킵
                self._walk_collect(ch, level, out)
                continue
            title = _PAGE_BADGE_RE.sub("", ch.text(0)).rstrip() or tr("(제목 없음)")
            out.append((title, int(page) + 1, level))
            self._walk_collect(ch, level + 1, out)


# ─── 모듈 헬퍼 ──────────────────────────────────────────────────────
def _top_of(it: QTreeWidgetItem) -> QTreeWidgetItem:
    while it.parent() is not None:
        it = it.parent()
    return it


def _is_descendant(it: QTreeWidgetItem, ancestor: QTreeWidgetItem) -> bool:
    cur = it.parent()
    while cur is not None:
        if cur is ancestor:
            return True
        cur = cur.parent()
    return False


def _ancestors(it: QTreeWidgetItem, root: QTreeWidgetItem):
    """it 의 조상들(root 미포함) 위→아래 순으로 반환."""
    cur = it.parent()
    out = []
    while cur is not None and cur is not root:
        out.append(cur)
        cur = cur.parent()
    return out


def _unique_path(target: Path) -> Path:
    """target 이 존재하면 (1), (2), ... 접미사로 충돌 회피.
    260628: 표준 `pathutil.unique_path` 위임(SOT §7.0)."""
    from viewer.pathutil import unique_path
    return unique_path(target)


def _stat(p: Path):
    """안전한 stat — 실패 시 0 으로 채운 더미."""
    try:
        return p.stat()
    except Exception:
        class _Z:
            st_mtime = 0.0
            st_size = 0
        return _Z()


def _path_to(it: QTreeWidgetItem, root: QTreeWidgetItem) -> tuple:
    """root 까지의 인덱스 경로(루트→리프). 정렬키로 사용 — 트리 출현 순서."""
    path: list = []
    cur = it
    while cur is not None and cur is not root:
        parent = cur.parent() or root
        path.append(parent.indexOfChild(cur))
        cur = cur.parent()
    return tuple(reversed(path))
