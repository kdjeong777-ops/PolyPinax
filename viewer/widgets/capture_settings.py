"""캡쳐 '사용자 크기' 5개 설정 다이얼로그 (이름·가로·세로) — 260606-17."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QGridLayout, QLabel, QLineEdit, QSpinBox,
    QDialogButtonBox,
)
from viewer.i18n import tr, tr_all, tr_noop

# 261211-87(스크린샷 SOT §3.1, 사용자 지시): 기본 이름은 설정 파일에 글자로 남기지 않고(빈 이름) 화면 언어로 그때 만든다 —
#   옛 판은 그때 언어의 글자('사용자 크기1'·'사용자1')를 저장해 영어 화면에서도 한글로 남았다. 옛 글자는 모든 언어로 알아본다.
DEFAULT_W, DEFAULT_H = 300, 200
_DEFAULT_ID = tr_noop("사용자 크기{i}")
_OLD_DEFAULT_IDS = (tr_noop("사용자{i}"),)          # 옛 기본 이름(944c681~) — 저장된 것을 알아보는 데만


def default_name(i: int) -> str:
    return tr(_DEFAULT_ID).format(i=i + 1)


def is_default_name(name, i: int) -> bool:
    n = str(name or "").strip()
    if not n:
        return True
    for mid in (_DEFAULT_ID,) + _OLD_DEFAULT_IDS:
        for t in tr_all(mid):
            try:
                if n == t.format(i=i + 1):
                    return True
            except (KeyError, IndexError, ValueError):
                continue
    return False


def size_name(s: dict, i: int) -> str:
    """화면에 보일 이름 — 기본 이름이면 지금 언어로."""
    n = str((s or {}).get("name") or "").strip()
    return default_name(i) if is_default_name(n, i) else n


def is_set(s: dict, i: int) -> bool:
    """사용자가 바꾼 크기인가(이름 또는 가로·세로가 기본값과 다름)."""
    s = s or {}
    return (not is_default_name(s.get("name"), i)
            or int(s.get("w", DEFAULT_W)) != DEFAULT_W or int(s.get("h", DEFAULT_H)) != DEFAULT_H)


def normalized(sizes) -> list:
    """다섯 칸으로 맞추고 기본 이름은 빈 이름으로(설정 파일에 언어 글자를 남기지 않음)."""
    out = []
    for i in range(5):
        s = sizes[i] if isinstance(sizes, list) and i < len(sizes) and isinstance(sizes[i], dict) else {}
        n = str(s.get("name") or "").strip()
        out.append({"name": "" if is_default_name(n, i) else n,
                    "w": int(s.get("w", DEFAULT_W)), "h": int(s.get("h", DEFAULT_H))})
    return out


def visible_indices(sizes, cur_mode: str = "") -> list:
    """▾ 메뉴에 보일 번호 — 1번은 늘, 2~5 는 바꾼 것만, 지금 고른 번호는 늘(체크가 사라지지 않게)."""
    cur = -1
    if isinstance(cur_mode, str) and cur_mode.startswith("user"):
        try:
            cur = int(cur_mode[4:])
        except ValueError:
            cur = -1
    return [i for i in range(5)
            if i == 0 or i == cur or (i < len(sizes) and is_set(sizes[i], i))]


class CaptureSizesDialog(QDialog):
    def __init__(self, sizes: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("사용자 크기 설정"))
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(tr("캡처 박스의 사용자 크기 5개 (이름·가로·세로 픽셀)")))
        g = QGridLayout()
        g.addWidget(QLabel(tr("이름")), 0, 1)
        g.addWidget(QLabel(tr("가로(px)")), 0, 2)
        g.addWidget(QLabel(tr("세로(px)")), 0, 3)
        self._rows = []
        for i in range(5):
            s = sizes[i] if i < len(sizes) else {}
            g.addWidget(QLabel(f"{i+1}"), i + 1, 0)
            name = QLineEdit(size_name(s, i))
            w = QSpinBox(); w.setRange(20, 10000); w.setValue(int(s.get("w", 300)))
            h = QSpinBox(); h.setRange(20, 10000); h.setValue(int(s.get("h", 200)))
            g.addWidget(name, i + 1, 1)
            g.addWidget(w, i + 1, 2)
            g.addWidget(h, i + 1, 3)
            self._rows.append((name, w, h))
        v.addLayout(g)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def result_sizes(self) -> list:
        out = []
        for i, (name, w, h) in enumerate(self._rows):
            out.append({"name": name.text().strip(), "w": int(w.value()), "h": int(h.value())})
        return normalized(out)
