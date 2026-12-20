"""테마 대응 단색(라인) 아이콘 — 화면 디자인 통일용 (260616-14).

규칙(작업계획서 '화면 디자인 작업 계획서.md' 참조):
- 모든 아이콘은 단색 라인 스타일로 통일.
- **다크 모드 = 밝은 회색(흰색 계열)**, 라이트 모드 = 짙은 회색.
- 리소스 PNG 의존 없이 QPainter 로 그려, 어떤 테마/배율에서도 또렷하게.

사용: `from viewer.widgets.icons import themed_icon` → `btn.setIcon(themed_icon("globe"))`.
새 아이콘은 `_DRAW` 에 그리기 함수를 추가하면 곧바로 themed_icon 으로 쓸 수 있다.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QPainterPath, QPainterPathStroker, QPen, QColor, QPolygonF, QTransform
from viewer.i18n import tr                   # 261205-3 후속: 모듈 머리에서(함수 안 import 는 UnboundLocalError 위험 — test_i18n_keys F)


def fg_color(dark: bool | None = None) -> str:
    """현재(또는 지정) 테마의 아이콘 전경색."""
    if dark is None:
        try:
            from viewer import theme
            dark = theme.is_dark()
        except Exception:
            dark = False
    return "#e8e8e8" if dark else "#444444"


# --- 개별 그리기(16x16 캔버스, p=QPainter, c=QColor) -----------------------

def _search(p, c):
    p.setPen(QPen(c, 1.7))
    p.drawEllipse(QPointF(6.3, 6.3), 4.0, 4.0)
    p.drawLine(QPointF(9.4, 9.4), QPointF(14.0, 14.0))


def _globe(p, c):
    p.setPen(QPen(c, 1.4))
    p.drawEllipse(QPointF(8, 8), 6.2, 6.2)
    p.drawEllipse(QPointF(8, 8), 2.6, 6.2)      # 세로 자오선
    p.drawLine(QPointF(1.9, 8), QPointF(14.1, 8))
    p.drawLine(QPointF(3.0, 4.4), QPointF(13.0, 4.4))
    p.drawLine(QPointF(3.0, 11.6), QPointF(13.0, 11.6))


def _close(p, c):
    p.setPen(QPen(c, 1.8))
    p.drawLine(QPointF(4, 4), QPointF(12, 12))
    p.drawLine(QPointF(12, 4), QPointF(4, 12))


def _chevron_up(p, c):
    p.setPen(QPen(c, 1.8))
    p.drawLine(QPointF(4, 10), QPointF(8, 5.5))
    p.drawLine(QPointF(8, 5.5), QPointF(12, 10))


def _chevron_down(p, c):
    p.setPen(QPen(c, 1.8))
    p.drawLine(QPointF(4, 6), QPointF(8, 10.5))
    p.drawLine(QPointF(8, 10.5), QPointF(12, 6))


def _chevron_left(p, c):
    p.setPen(QPen(c, 1.8))
    p.drawLine(QPointF(10, 4), QPointF(5.5, 8))
    p.drawLine(QPointF(5.5, 8), QPointF(10, 12))


def _chevron_right(p, c):
    p.setPen(QPen(c, 1.8))
    p.drawLine(QPointF(6, 4), QPointF(10.5, 8))
    p.drawLine(QPointF(10.5, 8), QPointF(6, 12))


def _star(p, c):
    p.setPen(QPen(c, 1.3))
    import math
    pts = []
    cx, cy = 8.0, 8.4
    for k in range(10):
        r = 6.2 if k % 2 == 0 else 2.6
        a = -math.pi / 2 + k * math.pi / 5
        pts.append(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)))
    p.drawPolygon(QPolygonF(pts))


def _bookmark(p, c):
    p.setPen(QPen(c, 1.5))
    poly = QPolygonF([QPointF(4.5, 2.5), QPointF(11.5, 2.5),
                      QPointF(11.5, 13.5), QPointF(8, 10.3),
                      QPointF(4.5, 13.5)])
    p.drawPolygon(poly)


def _refresh(p, c):
    p.setPen(QPen(c, 1.5))
    p.drawArc(QRectF(3, 3, 10, 10), 60 * 16, 250 * 16)
    p.drawLine(QPointF(12.5, 3.5), QPointF(12.8, 7.0))
    p.drawLine(QPointF(12.8, 7.0), QPointF(9.4, 6.4))


def _folder(p, c):
    """260901-2: 책갈피 트리 폴더 그룹 행용 — 탭 달린 폴더 윤곽(디자인 §4.4: 1.4~1.8px 라인)."""
    p.setPen(QPen(c, 1.5))
    poly = QPolygonF([QPointF(2.2, 12.8), QPointF(2.2, 4.0), QPointF(6.3, 4.0),
                      QPointF(7.6, 5.6), QPointF(13.8, 5.6), QPointF(13.8, 12.8)])
    p.drawPolygon(poly)


def _file(p, c):
    """260902-5: 책갈피 트리 파일 행용 — 모서리 접힌 문서 윤곽(디자인 §4.4)."""
    p.setPen(QPen(c, 1.5))
    poly = QPolygonF([QPointF(4.0, 2.2), QPointF(9.6, 2.2), QPointF(12.2, 4.8),
                      QPointF(12.2, 13.8), QPointF(4.0, 13.8)])
    p.drawPolygon(poly)
    p.drawLine(QPointF(9.6, 2.2), QPointF(9.6, 4.8))
    p.drawLine(QPointF(9.6, 4.8), QPointF(12.2, 4.8))


# 261008: 편집모드 도형 버튼(직사각형/둥근 사각형/원) — 폰트 글리프(▭❒◯)는 크기·모양이
#   제각각이라(❒ 는 그림자 상자) 그린다. 직사각형·둥근 사각형은 같은 크기(모서리만 다름).
def _shape_rect(p, c):
    p.setPen(QPen(c, 1.6))
    p.drawRect(QRectF(0.8, 3.0, 14.4, 10.0))


def _shape_round(p, c):
    p.setPen(QPen(c, 1.6))
    p.drawRoundedRect(QRectF(0.8, 3.0, 14.4, 10.0), 3.2, 3.2)


def _shape_circle(p, c):
    p.setPen(QPen(c, 1.6))
    p.drawEllipse(QPointF(8, 8), 6.3, 6.3)


def _line_straight(p, c):
    """261111-5 보완(사용자 지시 '직선 버튼의 직선이 너무 얇아. 옆의 직사각형의 선굵기와 동일하게'): 선긋기 단추의 직선 —
    글리프 ─ 는 글꼴 획이라 얇았다. 도형(직사각형) 단추와 같은 굵기·같은 그림 크기(`LINE_ICON_PX`)로 그린다."""
    p.setPen(QPen(c, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
    p.drawLine(QPointF(0.8, 8.0), QPointF(15.2, 8.0))


def _crop(p, c):
    """261010-7: 크롭 — 네모(왼·위 변) + 대각선 + 오른쪽 아래 재단 표시(오른 변·아래 변이 모서리 밖으로 나간다)."""
    p.setPen(QPen(c, 1.6))
    p.drawLine(QPointF(3, 1.5), QPointF(3, 12))       # 왼 변
    p.drawLine(QPointF(3, 3), QPointF(13, 3))         # 위 변
    p.drawLine(QPointF(13, 3), QPointF(13, 14.5))     # 오른 변 — 아래로 나간다
    p.drawLine(QPointF(1.5, 13), QPointF(14.5, 13))   # 아래 변 — 오른쪽으로 나간다
    p.drawLine(QPointF(3, 13), QPointF(13, 3))        # 대각선


SIGN_PEN_W = 1.8                    # 서명 곡선 굵기 — 다른 라인 그림(1.3~1.6)보다 굵게, 손글씨 붓 느낌


def _sign(p, c):
    """전자서명(보안 SOT §3) — 261128-12(사용자 지시 '서명 아이콘을 … 간단화된 아이콘으로', 다시 '이거와 같이 아이콘을 사인한
    서명으로 만들어'): 펜 없이 **사인한 서명 곡선 하나** — 왼쪽 아래에서 높이 솟았다 내려와 작은 물결 둘, 오른쪽으로 길게 끝난다.
    둥근 끝·굵은 단색(테마 따라감, 디자인 SOT §4.8 ①). 종전 261010-22 의 꺾인 선 셋은 무엇인지 알기 어려웠다."""
    s = QPainterPath(QPointF(1.0, 10.4))
    s.cubicTo(QPointF(2.6, 8.6), QPointF(4.4, 4.4), QPointF(5.6, 5.0))
    s.cubicTo(QPointF(7.0, 5.8), QPointF(3.8, 12.2), QPointF(5.4, 12.0))
    s.cubicTo(QPointF(6.8, 11.8), QPointF(7.6, 7.4), QPointF(8.8, 7.8))
    s.cubicTo(QPointF(9.8, 8.2), QPointF(9.0, 10.8), QPointF(9.9, 10.6))
    s.cubicTo(QPointF(10.8, 10.4), QPointF(11.0, 8.8), QPointF(12.0, 9.0))
    s.cubicTo(QPointF(12.8, 9.2), QPointF(13.8, 9.2), QPointF(15.0, 8.4))
    p.setPen(QPen(c, SIGN_PEN_W, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(s)


def _image(p, c):
    """261101-3(마스터 §4.6.11): 이미지 넣기 — 그림 틀 + 산 + 해."""
    p.setPen(QPen(c, 1.5))
    p.drawRoundedRect(QRectF(1.5, 2.5, 13.0, 11.0), 1.2, 1.2)        # 틀
    p.drawPolyline(QPolygonF([QPointF(2.2, 12.6), QPointF(6.2, 7.8), QPointF(9.0, 10.6),
                              QPointF(10.8, 9.0), QPointF(13.8, 12.6)]))   # 산
    p.drawEllipse(QPointF(10.6, 5.7), 1.3, 1.3)                       # 해


def _view_tree(p, c):
    """261011-4(디자인 SOT §2.8.5): 책갈피창 '트리' 보기 — 위 마디에서 세로 줄이 내려가 두 가지로 갈린다."""
    p.setPen(QPen(c, 1.5))
    p.drawRect(QRectF(2.5, 2.2, 4.0, 3.2))                 # 윗 마디(폴더)
    p.drawLine(QPointF(4.5, 5.4), QPointF(4.5, 12.0))      # 줄기
    p.drawLine(QPointF(4.5, 8.0), QPointF(8.0, 8.0))       # 가지 1
    p.drawLine(QPointF(4.5, 12.0), QPointF(8.0, 12.0))     # 가지 2
    p.drawLine(QPointF(9.5, 8.0), QPointF(13.8, 8.0))      # 아래 항목 1
    p.drawLine(QPointF(9.5, 12.0), QPointF(13.8, 12.0))    # 아래 항목 2


def _view_single(p, c):
    """261011-4(디자인 SOT §2.8.5): 책갈피창 '단일' 보기 — 같은 높이의 줄 넷(점 + 줄)."""
    p.setPen(QPen(c, 1.5))
    for y in (3.0, 6.3, 9.6, 12.9):
        p.drawPoint(QPointF(3.0, y))
        p.drawLine(QPointF(5.5, y), QPointF(13.8, y))


HAND_FINGERS = ((4.0, 3.6), (6.4, 1.6), (8.8, 1.6), (11.2, 3.2))   # 손가락 넷 (왼쪽 x, 끝 높이) — 폭 HAND_FW, 가운데가 길다
HAND_FW = 2.4            # 손가락 하나 폭 — 이웃과 맞닿아 바깥선 하나(종전 2.0 은 0.4 떠서 사이마다 테 두 줄이 붙었다)
HAND_SEP_W = 0.7         # 손가락 사이 선 굵기 — 바깥선(1.4)의 절반(사용자 지시 '손가락 사이를 얇은 선으로')


def _hand(p, c):
    """261107-36(입력 SOT §4.1·마스터 §4.6.12): 손바닥(화면 끌기) — 손가락 넷 + 엄지 + 손바닥을 합친 펼친 손 윤곽.
    261111-14(사용자 지시 '손바닥은 원래(오늘 수정전) 아이콘에서 손가락 사이를 얇은 선으로 바꿔'): 모양은 261107-36 그대로(엄지도),
    손가락은 맞닿게 이어 **바깥선 하나**(굵기 1.4)로 두르고, 손가락 사이는 **얇은 선 하나**(`HAND_SEP_W`). 종전에는 손가락 막대를
    0.4 띄워 사이마다 테 두 줄 + 사이 선이 겹쳐 굵은 줄로 보였다(오늘 261111-9 윤곽만·-12 엄지 벌림은 이 지시로 되돌렸다)."""
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)                             # 겹친 곳을 구멍 없이 합친다
    for x, top in HAND_FINGERS:
        path.addRoundedRect(QRectF(x, top, HAND_FW, 9.0 - top), 1.0, 1.0)
    thumb = QPainterPath()
    thumb.addRoundedRect(QRectF(0.0, 0.0, 2.0, 5.4), 1.0, 1.0)
    path.addPath(QTransform().translate(1.0, 7.2).rotate(-40).map(thumb))   # 엄지 — 왼쪽에서 비스듬히
    path.addRoundedRect(QRectF(4.0, 7.0, 9.6, 7.6), 3.2, 3.2)              # 손바닥
    p.setPen(QPen(c, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path.simplified())
    p.setPen(QPen(c, HAND_SEP_W, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
    for (xa, ta), (xb, tb) in zip(HAND_FINGERS, HAND_FINGERS[1:]):        # 손가락 사이 — 얇은 선 하나, 짧은 손가락 끝 조금 아래에서 손바닥까지
        p.drawLine(QPointF(xb, max(ta, tb) + 0.9), QPointF(xb, 7.6))


SELECT_DASH = (2.0, 1.6)   # 개체 선택 점선 — 대시·간격(펜 굵기 배수 아님, 16 격자 칸)
_SELECT_ARROW = ((7.4, 6.4), (7.4, 15.2), (9.6, 13.1), (11.2, 16.0), (12.9, 15.2), (11.4, 12.4), (14.4, 12.4))


def _select_box(p, c):
    """261116-10(디자인 SOT §4.2, 사용자 보고 '다크모드에서 개체선택의 점선 상자가 안 보임'): 개체 선택 —
    왼쪽 위 점선 상자 + 오른쪽 아래 채운 화살표 커서. 커서 둘레를 비워 점선과 떨어지게. 종전 PNG 는 어두운 회색 고정이었다."""
    pen = QPen(c, 1.4, Qt.PenStyle.CustomDashLine, Qt.PenCapStyle.FlatCap)
    pen.setDashPattern([SELECT_DASH[0] / 1.4, SELECT_DASH[1] / 1.4])
    p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(1.2, 1.2, 10.0, 10.0))
    arrow = QPolygonF([QPointF(x, y) for x, y in _SELECT_ARROW])
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)     # 커서 둘레 1px 를 비운다
    p.setPen(QPen(Qt.GlobalColor.black, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.GlobalColor.black)
    p.drawPolygon(arrow)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.setPen(QPen(c, 0.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(c)
    p.drawPolygon(arrow)


def _menu(p, c):
    """세 줄(≡, 메뉴) — 같은 길이 가로줄 셋(디자인 SOT §4.2, 261120-37)."""
    pen = QPen(c, 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    for y in (4.0, 8.0, 12.0):
        p.drawLine(QPointF(2.5, y), QPointF(13.5, y))


def _gear(p, c):
    """톱니바퀴(환경설정) — 이 여덟 개 바깥 원 + 가운데 빈 원(디자인 SOT §4.2, 261120-17)."""
    import math
    cx, cy, r_out, r_in, n = 8.0, 8.0, 7.0, 5.1, 8
    pts = []
    for k in range(n):
        a0 = 2 * math.pi * k / n
        for da, r in ((-0.20, r_in), (-0.13, r_out), (0.13, r_out), (0.20, r_in)):
            a = a0 + da
            pts.append(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)))
    path = QPainterPath()
    path.addPolygon(QPolygonF(pts))
    path.closeSubpath()
    hole = QPainterPath()
    hole.addEllipse(QPointF(cx, cy), 2.3, 2.3)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPath(path.subtracted(hole))


# --- 261128-10(디자인 SOT §4.8, 사용자 결정 '1~3단계 모두'): 이모지·글리프·옛 PNG 단추를 대신하는 라인 그림 -------------
def _pen(p, c, w=1.5):
    pen = QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)


def _pencil(p, c):
    """연필(✎·편집) — 오른쪽 위에서 왼쪽 아래로 기운 몸통 + 뾰족한 끝 + 지우개 쪽 띠."""
    _pen(p, c)
    p.drawPolygon(QPolygonF([QPointF(11.2, 1.8), QPointF(14.2, 4.8), QPointF(5.2, 13.8),
                             QPointF(1.8, 14.2), QPointF(2.2, 10.8)]))
    p.drawLine(QPointF(9.4, 3.6), QPointF(12.4, 6.6))       # 지우개 쪽 띠
    p.drawLine(QPointF(2.2, 10.8), QPointF(5.2, 13.8))      # 깎은 끝 경계


def _trash(p, c):
    """휴지통(🗑·삭제) — 뚜껑 줄 + 손잡이 + 아래로 좁아지는 통 + 세로 줄 둘."""
    _pen(p, c)
    p.drawLine(QPointF(2.0, 4.0), QPointF(14.0, 4.0))
    p.drawPolyline(QPolygonF([QPointF(6.0, 4.0), QPointF(6.4, 2.0), QPointF(9.6, 2.0), QPointF(10.0, 4.0)]))
    p.drawPolyline(QPolygonF([QPointF(3.6, 4.0), QPointF(4.6, 14.2), QPointF(11.4, 14.2), QPointF(12.4, 4.0)]))
    p.drawLine(QPointF(6.6, 6.6), QPointF(6.8, 11.8))
    p.drawLine(QPointF(9.4, 6.6), QPointF(9.2, 11.8))


def _copy(p, c):
    """복사(📋) — 겹친 종이 둘(뒤 종이는 앞 종이에 가린 두 변만)."""
    _pen(p, c)
    p.drawRoundedRect(QRectF(5.4, 5.4, 8.8, 9.6), 1.2, 1.2)
    p.drawPolyline(QPolygonF([QPointF(3.2, 11.6), QPointF(1.8, 11.6), QPointF(1.8, 1.6),
                              QPointF(10.4, 1.6), QPointF(10.4, 3.4)]))


def _clip_in(p, c):
    """클립보드 가져오기(📥) — 클립보드 판 + 위 집게 + 안쪽 아래 화살표."""
    _pen(p, c)
    p.drawRoundedRect(QRectF(2.6, 2.8, 10.8, 12.2), 1.2, 1.2)
    p.drawRoundedRect(QRectF(5.6, 1.4, 4.8, 2.8), 0.8, 0.8)
    p.drawLine(QPointF(8.0, 6.4), QPointF(8.0, 12.4))
    p.drawPolyline(QPolygonF([QPointF(5.4, 9.8), QPointF(8.0, 12.4), QPointF(10.6, 9.8)]))


def _brush(p, c):
    """다듬기(🖌) — 기운 붓대 + 둥근 붓털."""
    _pen(p, c)
    p.drawLine(QPointF(14.2, 1.8), QPointF(7.6, 8.4))
    p.drawLine(QPointF(12.6, 1.6), QPointF(14.4, 3.4))
    path = QPainterPath(QPointF(7.4, 7.0))
    path.cubicTo(QPointF(9.6, 8.4), QPointF(9.6, 9.0), QPointF(8.8, 10.6))
    path.cubicTo(QPointF(7.6, 13.4), QPointF(4.4, 14.6), QPointF(1.6, 14.4))
    path.cubicTo(QPointF(3.0, 12.8), QPointF(2.6, 10.4), QPointF(4.4, 8.4))
    path.cubicTo(QPointF(5.4, 7.2), QPointF(6.4, 6.6), QPointF(7.4, 7.0))
    p.drawPath(path)


def _fullscreen(p, c):
    """전체화면(⛶) — 네 귀퉁이 꺾쇠."""
    _pen(p, c, 1.6)
    for x, y, dx, dy in ((2, 2, 1, 1), (14, 2, -1, 1), (2, 14, 1, -1), (14, 14, -1, -1)):
        p.drawPolyline(QPolygonF([QPointF(x, y + 4 * dy), QPointF(x, y), QPointF(x + 4 * dx, y)]))


def _monitor(p, c):
    """본화면(🖥) — 화면 + 받침."""
    _pen(p, c)
    p.drawRoundedRect(QRectF(1.6, 2.4, 12.8, 8.6), 1.0, 1.0)
    p.drawLine(QPointF(8.0, 11.0), QPointF(8.0, 13.6))
    p.drawLine(QPointF(4.8, 13.8), QPointF(11.2, 13.8))


def _screen_off(p, c):
    """화면 숨기기(261211-174) — 안을 채운 화면 + 받침."""
    _monitor(p, c)
    p.fillRect(QRectF(3.4, 4.2, 9.2, 5.0), c)


def _title_card(p, c):
    """타이틀(261211-175) — 화면 안 T."""
    _pen(p, c)
    p.drawRoundedRect(QRectF(1.6, 2.6, 12.8, 10.8), 1.0, 1.0)
    p.drawLine(QPointF(5.2, 5.8), QPointF(10.8, 5.8))
    p.drawLine(QPointF(8.0, 5.8), QPointF(8.0, 10.6))


def _music(p, c):
    """음악(261211-201) — 이은 음표 둘."""
    _pen(p, c)
    p.drawLine(QPointF(6.0, 11.8), QPointF(6.0, 3.8))
    p.drawLine(QPointF(6.0, 3.8), QPointF(13.0, 2.6))
    p.drawLine(QPointF(13.0, 2.6), QPointF(13.0, 10.6))
    p.drawEllipse(QPointF(4.3, 11.9), 1.7, 1.5)
    p.drawEllipse(QPointF(11.3, 10.7), 1.7, 1.5)


def _music_off(p, c):
    """음악 없음(261211-201) — 음표 + 빗금."""
    _music(p, c)
    p.drawLine(QPointF(2.0, 2.0), QPointF(14.2, 14.2))


def _timer(p, c):
    """시간(⏱) — 둥근 판 + 위 꼭지 + 바늘."""
    _pen(p, c)
    p.drawEllipse(QPointF(8.0, 9.0), 5.6, 5.6)
    p.drawLine(QPointF(6.4, 1.6), QPointF(9.6, 1.6))
    p.drawLine(QPointF(8.0, 1.6), QPointF(8.0, 3.4))
    p.drawLine(QPointF(8.0, 9.0), QPointF(10.6, 6.4))
    p.drawLine(QPointF(12.6, 3.6), QPointF(13.6, 4.6))


def _pause(p, c):
    """일시정지(⏸) — 세로 막대 둘."""
    _pen(p, c, 2.2)
    p.drawLine(QPointF(5.4, 3.0), QPointF(5.4, 13.0))
    p.drawLine(QPointF(10.6, 3.0), QPointF(10.6, 13.0))


def _play_line(p, c):
    """재생(▶, 라인 계열 자리 — 영상 겹침) — 테두리 삼각형."""
    _pen(p, c, 1.6)
    p.drawPolygon(QPolygonF([QPointF(4.4, 2.6), QPointF(4.4, 13.4), QPointF(13.4, 8.0)]))


def _play_solid(p, c):
    """재생 — 속을 채운 모서리 둥근 삼각형(261211-172, 영상 위 둥근 단추)."""
    _pen(p, c, 1.8)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(4.2, 2.8), QPointF(4.2, 13.2), QPointF(13.4, 8.0)]))


def _seek10(p, c, fwd: bool):
    """10초 앞·뒤(261211-172) — 위가 트인 둥근 화살표 안에 '10'(글꼴 없이 선으로, `_rot_90_label` 과 같은 까닭)."""
    _pen(p, c, 1.2)
    cx, cy, r = 8.0, 8.7, 6.0
    p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), 90 * 16, (315 if fwd else -315) * 16)   # 위 가운데(화살촉)에서 반대쪽으로 돌아 촉 앞이 트임
    s = 1.0 if fwd else -1.0
    _pen(p, c, 0.8)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(cx - s * 0.6, cy - r - 2.0), QPointF(cx - s * 0.6, cy - r + 2.0), QPointF(cx + s * 2.6, cy - r)]))
    p.setBrush(Qt.BrushStyle.NoBrush)
    _pen(p, c, 1.15)
    p.drawPolyline(QPolygonF([QPointF(4.9, 7.4), QPointF(6.1, 6.6), QPointF(6.1, 11.2)]))      # 1
    p.drawEllipse(QRectF(7.9, 6.6, 3.0, 4.6))                                                    # 0


def _seek_back10(p, c):
    """10초 뒤로."""
    _seek10(p, c, False)


def _seek_fwd10(p, c):
    """10초 앞으로."""
    _seek10(p, c, True)


def _restart(p, c):
    """처음으로(⏮) — 세로 막대 + 왼쪽 삼각형."""
    _pen(p, c, 1.6)
    p.drawLine(QPointF(3.4, 3.0), QPointF(3.4, 13.0))
    p.drawPolygon(QPolygonF([QPointF(13.0, 3.0), QPointF(13.0, 13.0), QPointF(5.6, 8.0)]))


def _speaker(p, c):
    _pen(p, c)
    p.drawPolygon(QPolygonF([QPointF(1.8, 6.0), QPointF(4.4, 6.0), QPointF(7.8, 2.8),
                             QPointF(7.8, 13.2), QPointF(4.4, 10.0), QPointF(1.8, 10.0)]))


def _volume(p, c):
    """소리(🔊) — 스피커 + 물결 둘."""
    _speaker(p, c)
    p.drawArc(QRectF(6.6, 5.0, 5.0, 6.0), -60 * 16, 120 * 16)
    p.drawArc(QRectF(6.2, 2.6, 8.4, 10.8), -60 * 16, 120 * 16)


def _volume_down(p, c):
    """소리 작게(🔉−) — 스피커 + −."""
    _speaker(p, c)
    p.drawLine(QPointF(10.0, 8.0), QPointF(14.6, 8.0))


def _volume_up(p, c):
    """소리 크게(🔊＋) — 스피커 + ＋."""
    _speaker(p, c)
    p.drawLine(QPointF(10.0, 8.0), QPointF(14.6, 8.0))
    p.drawLine(QPointF(12.3, 5.7), QPointF(12.3, 10.3))


def _mute(p, c):
    """소리 끔(🔇) — 스피커 + ×."""
    _speaker(p, c)
    p.drawLine(QPointF(10.2, 5.8), QPointF(14.4, 10.2))
    p.drawLine(QPointF(14.4, 5.8), QPointF(10.2, 10.2))


def _eye(p, c):
    """보이기(👁) — 눈 윤곽 + 동공."""
    _pen(p, c)
    path = QPainterPath(QPointF(1.4, 8.0))
    path.quadTo(QPointF(8.0, 0.6), QPointF(14.6, 8.0))
    path.quadTo(QPointF(8.0, 15.4), QPointF(1.4, 8.0))
    p.drawPath(path)
    p.drawEllipse(QPointF(8.0, 8.0), 2.2, 2.2)


def _two_page(p, c):
    """2단 보기(🗗) — 나란한 쪽 둘."""
    _pen(p, c)
    p.drawRect(QRectF(1.6, 2.6, 5.8, 10.8))
    p.drawRect(QRectF(8.6, 2.6, 5.8, 10.8))


def _present(p, c):
    """발표(📽) — 화면 + 세 다리 받침."""
    _pen(p, c)
    p.drawRect(QRectF(1.8, 2.0, 12.4, 7.8))
    p.drawLine(QPointF(8.0, 9.8), QPointF(8.0, 14.2))
    p.drawLine(QPointF(8.0, 11.0), QPointF(4.6, 14.4))
    p.drawLine(QPointF(8.0, 11.0), QPointF(11.4, 14.4))


def _page_color(p, c):
    """바탕색(261205-33, 디자인 SOT §2.26) — 쪽 테두리 + 오른쪽 절반을 칠한 바탕(흰 종이 ↔ 어두운 종이)."""
    _pen(p, c)
    p.drawRoundedRect(QRectF(3.0, 1.6, 10.0, 12.8), 1.0, 1.0)
    p.setBrush(c)
    p.drawRect(QRectF(8.0, 1.6, 5.0, 12.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(4.8, 5.0), QPointF(7.0, 5.0))
    p.drawLine(QPointF(4.8, 8.0), QPointF(7.0, 8.0))
    p.drawLine(QPointF(4.8, 11.0), QPointF(7.0, 11.0))


def _book(p, c):
    """단어장(📖) — 펼친 책(가운데 등 + 양쪽 면)."""
    _pen(p, c)
    p.drawPolygon(QPolygonF([QPointF(8.0, 4.2), QPointF(4.8, 2.8), QPointF(1.4, 3.4), QPointF(1.4, 13.0),
                             QPointF(4.8, 12.4), QPointF(8.0, 13.8), QPointF(11.2, 12.4), QPointF(14.6, 13.0),
                             QPointF(14.6, 3.4), QPointF(11.2, 2.8)]))
    p.drawLine(QPointF(8.0, 4.2), QPointF(8.0, 13.8))


def _vocab(p, c):
    """단어장 — 사전: 덮은 책 + 책등 줄 + 오른쪽 색인 탭 셋 + 표지 줄 둘. 261204-51(디자인 SOT §4.5, 사용자 지시
    '단어장 아이콘이 직관적이지 않아 다른 아이콘을 제안해', 고른 시안 '다 사전(색인 탭)') — 종전 단어장도 `book`(펼친 책, `사용법` 이 계속 씀)."""
    _pen(p, c, 1.3)
    p.drawRoundedRect(QRectF(1.6, 1.6, 10.4, 12.8), 1.0, 1.0)
    p.drawLine(QPointF(3.8, 1.8), QPointF(3.8, 14.2))
    p.save()                                      # 색인 탭 — 채운 작은 네모(테두리 선이면 작은 크기에서 셋이 한 막대로 붙는다)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    for y in (2.4, 6.9, 11.4):
        p.drawRect(QRectF(12.6, y, 2.0, 2.2))
    p.restore()
    _pen(p, c, 1.3)
    p.drawLine(QPointF(5.8, 5.4), QPointF(10.0, 5.4))
    p.drawLine(QPointF(5.8, 8.0), QPointF(10.0, 8.0))


def _pin(p, c):
    """고정(📌) — 기운 압정(머리 + 몸 + 바늘)."""
    _pen(p, c)
    p.drawPolygon(QPolygonF([QPointF(9.4, 1.6), QPointF(14.4, 6.6), QPointF(12.6, 7.4),
                             QPointF(9.8, 10.2), QPointF(10.0, 12.6), QPointF(3.4, 6.0),
                             QPointF(5.8, 6.2), QPointF(8.6, 3.4)]))
    p.drawLine(QPointF(6.6, 9.4), QPointF(1.8, 14.2))


def _check(p, c):
    """확인(✔) — 꺾인 체크."""
    _pen(p, c, 1.8)
    p.drawPolyline(QPolygonF([QPointF(2.6, 8.4), QPointF(6.2, 12.0), QPointF(13.6, 4.0)]))


def _undo(p, c):
    """되돌리기(↶) — 왼쪽 위로 도는 호 + 화살촉."""
    _pen(p, c)
    path = QPainterPath(QPointF(3.6, 6.4))
    path.lineTo(QPointF(9.6, 6.4))
    path.cubicTo(QPointF(15.0, 6.4), QPointF(15.0, 13.6), QPointF(9.6, 13.6))
    path.lineTo(QPointF(6.4, 13.6))
    p.drawPath(path)
    p.drawPolyline(QPolygonF([QPointF(6.4, 3.4), QPointF(3.4, 6.4), QPointF(6.4, 9.4)]))


def _nav_arrow(p, c, left: bool) -> None:
    """261211-207(디자인 SOT §4.2 `nav_back`·`nav_fwd`): 곧은 화살표 — 도는 호(`undo`)와 헷갈리지 않게."""
    _pen(p, c, 1.5)
    s = 1 if left else -1
    p.drawLine(QPointF(8 - 5 * s, 8), QPointF(8 + 5.4 * s, 8))
    p.drawPolyline(QPolygonF([QPointF(8 - 1 * s, 3.8), QPointF(8 - 5.2 * s, 8), QPointF(8 - 1 * s, 12.2)]))


def _nav_back(p, c):
    _nav_arrow(p, c, True)


def _nav_fwd(p, c):
    _nav_arrow(p, c, False)


def _rot_arc(p, c, start_deg: float, span_deg: float, cy: float = 8.6) -> None:
    """261210-2(디자인 SOT §4.2 `rotate_*`): 돌아가는 호 + 끝의 화살촉. span < 0 = 시계 방향(Qt 각도는 반시계가 +)."""
    import math
    _pen(p, c, 1.5)
    cx, r = 8.0, 5.6
    p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(start_deg * 16), int(span_deg * 16))
    end = math.radians(start_deg + span_deg)
    ex, ey = cx + r * math.cos(end), cy - r * math.sin(end)
    sgn = -1.0 if span_deg < 0 else 1.0                      # 진행 방향(화면 좌표)의 접선
    tx, ty = -sgn * math.sin(end), -sgn * math.cos(end)
    for a in (math.radians(150), math.radians(-150)):          # 접선을 ±150° 돌린 두 날개
        wx = tx * math.cos(a) - ty * math.sin(a)
        wy = tx * math.sin(a) + ty * math.cos(a)
        p.drawLine(QPointF(ex, ey), QPointF(ex + 3.2 * wx, ey + 3.2 * wy))


ROT_90_CY = 6.2                 # 261211-6: 좌·우 90° 는 호를 올리고 그 아래에 '90'
ROT_90_BOX = (4.2, 10.2, 3.1, 5.2, 1.6)   # (왼쪽, 위, 숫자 폭, 숫자 높이, 사이) — 16 칸 기준


def _rot_90_label(p, c):
    """261211-6(사용자 지시 '화살표 아래에 90 을 작게'): 호 아래 가운데 '90' — 글꼴 없이 선으로 그린다.
    글꼴로 그리면 16px 에서 획이 뭉개지고 글꼴이 없는 곳(오프스크린 검사)에서는 네모가 된다 — 다른 라인 그림과 같은 펜."""
    x, y, w, h, gap = ROT_90_BOX
    _pen(p, c, 1.15)
    # 9 — 위 동그라미 + 오른쪽 기둥이 아래로 내려와 왼쪽으로 살짝 굽는다
    p.drawEllipse(QRectF(x, y, w, h * 0.56))
    path = QPainterPath(QPointF(x + w, y + h * 0.28))
    path.lineTo(QPointF(x + w, y + h * 0.72))
    path.quadTo(QPointF(x + w, y + h), QPointF(x + w * 0.45, y + h))
    path.lineTo(QPointF(x + w * 0.15, y + h))
    p.drawPath(path)
    # 0 — 세로로 긴 동그라미
    p.drawEllipse(QRectF(x + w + gap, y, w, h))


def _rotate_right(p, c):
    """오른쪽 90° 회전 — 왼쪽 위에서 시계 방향으로 도는 호 + 아래 '90'(261210-2, 261211-6)."""
    _rot_arc(p, c, 160, -140, ROT_90_CY)
    _rot_90_label(p, c)


def _rotate_left(p, c):
    """왼쪽 90° 회전 — 오른쪽 위에서 반시계 방향으로 도는 호 + 아래 '90'(261210-2, 261211-6)."""
    _rot_arc(p, c, 20, 140, ROT_90_CY)
    _rot_90_label(p, c)


def _rotate_180(p, c):
    """180° 회전 — 반 바퀴 넘게 도는 U 자 호(261210-2)."""
    _rot_arc(p, c, 200, -240)


def _check_box(p, c):
    """꾸미기 체크(261128-13, 편집 꾸밈 SOT §4.6.14) — 둥근 네모 칸 + 칸 밖으로 뻗는 체크."""
    _pen(p, c, 1.4)
    p.drawRoundedRect(QRectF(1.6, 3.2, 10.6, 10.6), 1.6, 1.6)
    _pen(p, c, 1.8)
    p.drawPolyline(QPolygonF([QPointF(4.2, 8.4), QPointF(6.8, 11.0), QPointF(14.4, 2.2)]))


def _scale(p, c):
    """법령(⚖) — 기둥 + 가로대 + 양쪽 접시."""
    _pen(p, c, 1.4)
    p.drawLine(QPointF(8.0, 2.0), QPointF(8.0, 13.6))
    p.drawLine(QPointF(5.0, 14.0), QPointF(11.0, 14.0))
    p.drawLine(QPointF(2.6, 4.0), QPointF(13.4, 4.0))
    for x in (3.6, 12.4):
        p.drawLine(QPointF(x, 4.0), QPointF(x - 2.0, 8.6))
        p.drawLine(QPointF(x, 4.0), QPointF(x + 2.0, 8.6))
        p.drawArc(QRectF(x - 2.4, 6.6, 4.8, 4.0), 180 * 16, 180 * 16)


def _road(p, c):
    """건설기준 — 멀어지며 좁아지는 도로 양쪽 끝 + 가운데 끊긴 차선. 261204-44(디자인 SOT §4.5, 사용자 지시
    '건설기준 아이콘을 도로나 빌딩으로', 고른 시안 '가 원근 도로 + 차선') — 종전 `building`(건물 + 창 넷 + 문)을 바꿈."""
    _pen(p, c, 1.4)
    p.drawLine(QPointF(6.2, 1.5), QPointF(1.0, 14.8))
    p.drawLine(QPointF(9.8, 1.5), QPointF(15.0, 14.8))
    _pen(p, c, 1.6)
    for y0, y1 in ((2.4, 4.2), (6.4, 8.8), (11.0, 14.4)):
        p.drawLine(QPointF(8.0, y0), QPointF(8.0, y1))


def _link(p, c):
    """하이퍼링크(🔗) — 비스듬히 엮인 고리 둘."""
    _pen(p, c, 1.5)
    p.save()
    p.translate(8.0, 8.0)
    p.rotate(-45)
    p.drawRoundedRect(QRectF(-7.0, -2.4, 7.6, 4.8), 2.4, 2.4)
    p.drawRoundedRect(QRectF(-0.6, -2.4, 7.6, 4.8), 2.4, 2.4)
    p.restore()


def _redo(p, c):
    """다시 하기(↷) — 되돌리기의 좌우 거울."""
    p.save()
    p.translate(16.0, 0.0)
    p.scale(-1.0, 1.0)
    _undo(p, c)
    p.restore()


# --- 261204-36(디자인 SOT §4.5 '도구 탭 … PDF 묶음', 사용자 지시·결정): 도구 탭 PDF 묶음 단추 그림 — 작게(FAV_ICON_PX) 그려도
#   알아보게 선을 적게. 전자서명은 꾸미기 줄과 같은 `sign`.
def _img2pdf(p, c):
    """이미지 → PDF — 오른쪽 위를 접은 종이 안 아래에 산(해는 뺐다 — 사용자 '복잡해'). 편집 '이미지 넣기' 의 `image` 와 구분."""
    _pen(p, c, 1.4)
    p.drawPolygon(QPolygonF([QPointF(2.6, 1.4), QPointF(10.4, 1.4), QPointF(13.4, 4.4),
                             QPointF(13.4, 14.6), QPointF(2.6, 14.6)]))
    p.drawPolyline(QPolygonF([QPointF(10.4, 1.4), QPointF(10.4, 4.4), QPointF(13.4, 4.4)]))
    p.drawPolyline(QPolygonF([QPointF(2.6, 13.0), QPointF(6.2, 8.0), QPointF(8.6, 10.8),
                              QPointF(10.2, 9.4), QPointF(13.4, 13.0)]))


def _merge(p, c):
    """병합 — 위 양쪽 두 줄기가 가운데로 모여 아래로 내려가는 화살표."""
    _pen(p, c, 1.6)
    for x in (3.0, 13.0):
        path = QPainterPath(QPointF(x, 1.6))
        path.cubicTo(QPointF(x, 6.0), QPointF(8.0, 6.0), QPointF(8.0, 9.4))
        p.drawPath(path)
    p.drawLine(QPointF(8.0, 9.4), QPointF(8.0, 14.2))
    p.drawPolyline(QPolygonF([QPointF(5.0, 11.4), QPointF(8.0, 14.4), QPointF(11.0, 11.4)]))


def _nup(p, c):
    """다단 생성 — 종이 한 장 안에 작은 쪽 2×2(여러 쪽 모아 찍기). 보기 '2단' 의 `two_page` 와 구분."""
    _pen(p, c, 1.4)
    p.drawRect(QRectF(2.2, 1.4, 11.6, 13.2))
    _pen(p, c, 1.2)
    for x in (3.9, 8.4):
        for y in (3.1, 8.4):
            p.drawRect(QRectF(x, y, 3.7, 4.5))


def _lock(p, c):
    """암호화 — 자물쇠(둥근 고리 + 몸통 + 채운 열쇠 구멍)."""
    _pen(p, c, 1.6)
    p.drawArc(QRectF(4.6, 1.4, 6.8, 7.6), 0, 180 * 16)
    p.drawLine(QPointF(4.6, 5.2), QPointF(4.6, 7.2))
    p.drawLine(QPointF(11.4, 5.2), QPointF(11.4, 7.2))
    _pen(p, c, 1.5)
    p.drawRoundedRect(QRectF(2.6, 7.2, 10.8, 7.6), 1.4, 1.4)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(8.0, 10.2), 1.3, 1.3)
    p.drawRect(QRectF(7.4, 10.4, 1.2, 2.6))


def _convert(p, c):
    """261204-37(디자인 SOT §4.5): 변환 — 위는 오른쪽 →, 아래는 왼쪽 ← 맞바꿈 화살표 둘(사용자 결정 '맞바꿈 ⇄')."""
    _pen(p, c, 1.6)
    p.drawLine(QPointF(2.0, 5.0), QPointF(13.6, 5.0))
    p.drawPolyline(QPolygonF([QPointF(10.6, 2.0), QPointF(13.8, 5.0), QPointF(10.6, 8.0)]))
    p.drawLine(QPointF(14.0, 11.0), QPointF(2.4, 11.0))
    p.drawPolyline(QPolygonF([QPointF(5.4, 8.0), QPointF(2.2, 11.0), QPointF(5.4, 14.0)]))


def _install(p, c):
    """261204-37(디자인 SOT §4.5): 설치·설정 — 아래로 내려오는 화살표 + 위가 열린 받침(받아서 설치)."""
    _pen(p, c, 1.6)
    p.drawLine(QPointF(8.0, 1.6), QPointF(8.0, 10.0))
    p.drawPolyline(QPolygonF([QPointF(4.4, 6.6), QPointF(8.0, 10.2), QPointF(11.6, 6.6)]))
    p.drawPolyline(QPolygonF([QPointF(2.0, 10.4), QPointF(2.0, 14.2), QPointF(14.0, 14.2), QPointF(14.0, 10.4)]))


# --- 261204-37 확대(디자인 SOT §4.5 '메뉴 탭 그림 + 글자', 사용자 '아직 아이콘 안 들어 있는 것 모두'·결정): 보기·파일·즐겨찾기·도구·도움말 탭 ---
def _one_page(p, c):
    """보기 1단 — 세로 쪽 한 장(2단 `two_page` 의 짝)."""
    _pen(p, c, 1.4)
    p.drawRect(QRectF(4.0, 1.6, 8.0, 12.8))


def _text(p, c):
    """보기 텍스트 — 큰 T + 오른쪽 글 줄 셋(사용자 결정 '나 T + 줄')."""
    _pen(p, c, 1.7)
    p.drawLine(QPointF(1.6, 2.6), QPointF(9.4, 2.6))
    p.drawLine(QPointF(5.5, 2.6), QPointF(5.5, 13.6))
    _pen(p, c, 1.4)
    for y in (7.0, 10.2, 13.4):
        p.drawLine(QPointF(9.0, y), QPointF(14.6, y))


def _patent(p, c):
    """보기 특허(등록정보) — 글 줄 둘 있는 종이 + 오른쪽 아래 도장 고리(사용자 결정 '나 종이 + 도장')."""
    _pen(p, c, 1.4)
    p.drawRect(QRectF(2.2, 1.4, 9.6, 11.6))
    for y in (4.2, 6.8):
        p.drawLine(QPointF(4.2, y), QPointF(9.8, y))
    p.drawEllipse(QPointF(11.6, 11.6), 3.2, 3.2)


def _flatten(p, c):
    """파일 평탄화 — 겹친 층 셋(위 마름모 + 아래 꺾인 층 둘)."""
    _pen(p, c, 1.4)
    p.drawPolygon(QPolygonF([QPointF(8.0, 1.6), QPointF(14.6, 5.0), QPointF(8.0, 8.4), QPointF(1.4, 5.0)]))
    p.drawPolyline(QPolygonF([QPointF(1.4, 8.2), QPointF(8.0, 11.6), QPointF(14.6, 8.2)]))
    p.drawPolyline(QPolygonF([QPointF(1.4, 11.4), QPointF(8.0, 14.8), QPointF(14.6, 11.4)]))


def _manage(p, c):
    """즐겨찾기 항목 관리 — 큰 톱니(`gear`) + 오른쪽 아래 귀퉁이를 비운 자리에 줄 셋(사용자 결정 '큰 톱니 + 귀퉁이 줄')."""
    p.save()
    p.scale(0.86, 0.86)
    _gear(p, c)
    p.restore()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0))
    p.drawRect(QRectF(8.4, 8.6, 7.6, 7.4))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    _pen(p, c, 1.5)
    for y in (10.0, 12.6, 15.0):
        p.drawLine(QPointF(9.6, y), QPointF(15.4, y))


def _dict_web(p, c):
    """도구 인터넷 사전 보강 — 왼쪽 아래 펼친 책 반쪽 + 오른쪽 위 작은 지구."""
    _pen(p, c, 1.3)
    p.drawPolygon(QPolygonF([QPointF(8.0, 7.6), QPointF(5.0, 6.4), QPointF(1.2, 7.0), QPointF(1.2, 14.4),
                             QPointF(5.0, 13.8), QPointF(8.0, 15.0)]))
    p.drawEllipse(QPointF(11.4, 5.0), 3.6, 3.6)
    p.drawEllipse(QPointF(11.4, 5.0), 1.4, 3.6)
    p.drawLine(QPointF(7.8, 5.0), QPointF(15.0, 5.0))


def _tag(p, c):
    """도구 태그 — 꼬리표(왼쪽 위 구멍)."""
    _pen(p, c, 1.5)
    p.drawPolygon(QPolygonF([QPointF(1.6, 2.4), QPointF(8.2, 2.4), QPointF(14.6, 8.8), QPointF(8.8, 14.6), QPointF(1.6, 7.4)]))
    p.drawEllipse(QPointF(5.0, 5.6), 1.3, 1.3)


def _reindex(p, c):
    """도구 인덱스(재구축) — 색인 줄 넷 + 오른쪽 아래 도는 화살표."""
    _pen(p, c, 1.5)
    for y, x1 in ((2.8, 13.6), (6.2, 13.6), (9.6, 6.6), (13.0, 6.6)):
        p.drawLine(QPointF(1.6, y), QPointF(x1, y))
    _pen(p, c, 1.4)
    p.drawArc(QRectF(8.4, 8.4, 6.6, 6.6), 90 * 16, 270 * 16)
    p.drawPolyline(QPolygonF([QPointF(11.0, 7.0), QPointF(11.9, 8.4), QPointF(10.4, 9.4)]))


def _update(p, c):
    """도움말 업데이트 확인 — 도는 화살표 고리 안에 아래 화살표(새 판 받기)."""
    _pen(p, c, 1.5)
    p.drawArc(QRectF(1.8, 1.8, 12.4, 12.4), 60 * 16, 300 * 16)
    p.drawPolyline(QPolygonF([QPointF(11.4, 0.8), QPointF(11.4, 3.4), QPointF(8.8, 3.6)]))
    p.drawLine(QPointF(8.0, 5.0), QPointF(8.0, 11.0))
    p.drawPolyline(QPolygonF([QPointF(5.6, 8.8), QPointF(8.0, 11.2), QPointF(10.4, 8.8)]))


def _info(p, c):
    """도움말 정보 — 원 안 i."""
    _pen(p, c, 1.5)
    p.drawEllipse(QPointF(8.0, 8.0), 6.4, 6.4)
    _pen(p, c, 1.7)
    p.drawLine(QPointF(8.0, 7.0), QPointF(8.0, 11.8))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(8.0, 4.6), 1.0, 1.0)


# 261205-3(디자인 SOT §2.25 R2): 글리프 단추(＋ + 0 − 〜 T T↘)·글만 단추(사전·사용자) 대신
def _plus(p, c):
    """추가(＋) — 가운데 십자."""
    _pen(p, c, 1.7)
    p.drawLine(QPointF(8.0, 2.6), QPointF(8.0, 13.4))
    p.drawLine(QPointF(2.6, 8.0), QPointF(13.4, 8.0))


def _user(p, c):
    """사용자(사람) — 머리 원 + 어깨 반원."""
    _pen(p, c, 1.5)
    p.drawEllipse(QPointF(8.0, 5.2), 2.9, 2.9)
    path = QPainterPath()
    path.moveTo(2.4, 14.4)
    path.cubicTo(2.6, 9.6, 13.4, 9.6, 13.6, 14.4)
    p.drawPath(path)


def _zoom(p, c, kind):
    _pen(p, c, 1.5)
    p.drawEllipse(QPointF(6.8, 6.8), 4.8, 4.8)
    _pen(p, c, 2.0)
    p.drawLine(QPointF(10.4, 10.4), QPointF(14.4, 14.4))
    _pen(p, c, 1.4)
    if kind in ("in", "out"):
        p.drawLine(QPointF(4.4, 6.8), QPointF(9.2, 6.8))
    if kind == "in":
        p.drawLine(QPointF(6.8, 4.4), QPointF(6.8, 9.2))
    if kind == "reset":
        p.drawRect(QRectF(4.8, 4.8, 4.0, 4.0))


def _zoom_in(p, c):
    """확대 — 돋보기 + ＋."""
    _zoom(p, c, "in")


def _zoom_out(p, c):
    """축소 — 돋보기 + −."""
    _zoom(p, c, "out")


def _zoom_reset(p, c):
    """원래 크기(100%) — 돋보기 + 네모."""
    _zoom(p, c, "reset")


def _line_free(p, c):
    """자유곡선(〜) — 물결 한 줄."""
    _pen(p, c, 1.6)
    path = QPainterPath()
    path.moveTo(1.6, 10.4)
    path.cubicTo(4.0, 3.0, 6.4, 3.0, 8.0, 8.0)
    path.cubicTo(9.6, 13.0, 12.0, 13.0, 14.4, 5.6)
    p.drawPath(path)


def _text_box(p, c):
    """글쓰기(T) — 큰 T."""
    _pen(p, c, 1.8)
    p.drawLine(QPointF(2.8, 2.8), QPointF(13.2, 2.8))
    p.drawLine(QPointF(8.0, 2.8), QPointF(8.0, 13.6))


def _leader(p, c):
    """지시선 글쓰기(T↘) — 왼쪽 위 작은 T + 오른쪽 아래로 가는 화살 선."""
    _pen(p, c, 1.6)
    p.drawLine(QPointF(1.6, 2.2), QPointF(8.0, 2.2))
    p.drawLine(QPointF(4.8, 2.2), QPointF(4.8, 8.6))
    _pen(p, c, 1.4)
    p.drawLine(QPointF(7.6, 7.6), QPointF(14.2, 14.2))
    p.drawLine(QPointF(14.2, 14.2), QPointF(14.2, 10.2))
    p.drawLine(QPointF(14.2, 14.2), QPointF(10.2, 14.2))


def _note(p, c):
    """261211-57(노트 SOT §5.1, 디자인 SOT §4.8 ①): 노트 탭 — 왼쪽 묶음 고리가 있는 공책과 글 줄 셋."""
    p.setPen(QPen(c, 1.5))
    p.drawRoundedRect(QRectF(3.6, 1.8, 9.6, 12.4), 1.2, 1.2)
    for y in (4.6, 8.0, 11.4):
        p.drawLine(QPointF(2.0, y), QPointF(5.0, y))
    p.setPen(QPen(c, 1.2))
    for y in (5.6, 8.0, 10.4):
        p.drawLine(QPointF(7.0, y), QPointF(11.2, y))


def _memo(p, c):
    """261211-210(텍스트 창 SOT §12, 디자인 SOT §4.8 ①): 우측 '메모' 탭 — 꼬리 달린 말풍선과 글 줄 둘."""
    p.setPen(QPen(c, 1.5))
    p.drawPolyline(QPolygonF([QPointF(6.4, 11.2), QPointF(3.8, 14.0), QPointF(3.8, 11.2), QPointF(2.0, 11.2), QPointF(2.0, 2.6),
                              QPointF(14.0, 2.6), QPointF(14.0, 11.2), QPointF(6.4, 11.2)]))
    p.setPen(QPen(c, 1.2))
    for y in (5.6, 8.2):
        p.drawLine(QPointF(4.8, y), QPointF(11.2, y))


def _calendar(p, c):
    """261211-57(노트 SOT §6.1): 노트 도구 줄 '날짜' — 고리 둘 달린 달력."""
    p.setPen(QPen(c, 1.5))
    p.drawRoundedRect(QRectF(2.0, 3.4, 12.0, 10.8), 1.2, 1.2)
    p.drawLine(QPointF(2.0, 6.6), QPointF(14.0, 6.6))
    p.drawLine(QPointF(5.4, 1.6), QPointF(5.4, 4.6))
    p.drawLine(QPointF(10.6, 1.6), QPointF(10.6, 4.6))
    p.setPen(QPen(c, 1.8))
    for x in (5.2, 8.0, 10.8):
        p.drawPoint(QPointF(x, 9.4))
    p.drawPoint(QPointF(5.2, 12.0))


def _summary_file(p, c):
    """261211-79(노트 SOT §9.7): 요약 파일 넣기 — 모서리 접힌 문서, 위 굵은 요약 띠와 짧은 줄 둘."""
    p.setPen(QPen(c, 1.5))
    poly = QPolygonF([QPointF(3.4, 1.8), QPointF(9.8, 1.8), QPointF(12.6, 4.6),
                      QPointF(12.6, 14.2), QPointF(3.4, 14.2)])
    p.drawPolygon(poly)
    p.drawLine(QPointF(9.8, 1.8), QPointF(9.8, 4.6)); p.drawLine(QPointF(9.8, 4.6), QPointF(12.6, 4.6))
    p.setPen(QPen(c, 2.4))
    p.drawLine(QPointF(5.4, 6.8), QPointF(10.6, 6.8))
    p.setPen(QPen(c, 1.2))
    p.drawLine(QPointF(5.4, 9.6), QPointF(10.6, 9.6))
    p.drawLine(QPointF(5.4, 12.0), QPointF(8.8, 12.0))


def _attach(p, c):
    """261211-79: 관련자료 첨부 — 클립."""
    from PyQt6.QtGui import QPainterPath
    p.setPen(QPen(c, 1.4))
    path = QPainterPath(QPointF(10.4, 5.2))
    path.lineTo(QPointF(10.4, 11.4))
    path.arcTo(QRectF(5.6, 9.0, 4.8, 4.8), 0, -180)
    path.lineTo(QPointF(5.6, 3.8))
    path.arcTo(QRectF(5.6, 1.6, 6.6, 4.4), 180, -180)
    path.lineTo(QPointF(12.2, 11.8))
    path.arcTo(QRectF(4.0, 7.6, 8.2, 8.0), 0, -180)
    path.lineTo(QPointF(4.0, 5.6))
    p.drawPath(path)


def _related(p, c):
    """261211-79: 관련자료 — 종이 한 장이 꽂힌 폴더."""
    p.setPen(QPen(c, 1.5))
    p.drawLine(QPointF(5.4, 6.0), QPointF(5.4, 2.6)); p.drawLine(QPointF(5.4, 2.6), QPointF(11.6, 2.6))
    p.drawLine(QPointF(11.6, 2.6), QPointF(11.6, 6.0))
    poly = QPolygonF([QPointF(1.8, 5.2), QPointF(5.8, 5.2), QPointF(7.2, 6.8), QPointF(14.2, 6.8),
                      QPointF(14.2, 13.8), QPointF(1.8, 13.8)])
    p.drawPolygon(poly)


_DRAW = {
    "search": _search, "globe": _globe, "close": _close,
    "chevron_up": _chevron_up, "chevron_down": _chevron_down,
    "chevron_left": _chevron_left, "chevron_right": _chevron_right,
    "star": _star, "bookmark": _bookmark, "refresh": _refresh,
    "folder": _folder, "file": _file,
    "shape_rect": _shape_rect, "shape_round": _shape_round, "shape_circle": _shape_circle,
    "crop": _crop, "sign": _sign, "image": _image, "line_straight": _line_straight,
    "view_tree": _view_tree, "view_single": _view_single, "hand": _hand, "select_box": _select_box,
    "gear": _gear, "menu": _menu,
    # 261128-10(디자인 SOT §4.8): 이모지·글리프·옛 PNG 대신
    "pencil": _pencil, "trash": _trash, "copy": _copy, "clip_in": _clip_in, "brush": _brush,
    "fullscreen": _fullscreen, "monitor": _monitor, "screen_off": _screen_off, "title_card": _title_card, "music": _music, "music_off": _music_off, "timer": _timer, "pause": _pause,
    "play_solid": _play_solid, "seek_back10": _seek_back10, "seek_fwd10": _seek_fwd10,   # 261211-172: 영상 위 둥근 단추
    "play_line": _play_line, "restart": _restart, "volume": _volume, "volume_down": _volume_down,
    "volume_up": _volume_up, "mute": _mute, "eye": _eye, "two_page": _two_page, "present": _present, "page_color": _page_color,
    "book": _book, "vocab": _vocab, "pin": _pin, "check": _check, "undo": _undo, "redo": _redo, "nav_back": _nav_back, "nav_fwd": _nav_fwd,
    "scale": _scale, "road": _road, "link": _link,
    "rotate_left": _rotate_left, "rotate_right": _rotate_right, "rotate_180": _rotate_180,   # 261210-2: 본문 툴바 회전
    "check_box": _check_box,                     # 261128-13(편집 꾸밈 SOT §4.6.14): 꾸미기 체크 단추
    # 261204-36(디자인 SOT §4.5): 도구 탭 PDF 묶음
    "img2pdf": _img2pdf, "merge": _merge, "nup": _nup, "lock": _lock,
    "convert": _convert, "install": _install,    # 261204-37: 도구 탭 변환·설치·설정
    # 261204-37 확대: 보기·파일·즐겨찾기·도구·도움말 탭
    "one_page": _one_page, "text": _text, "patent": _patent, "flatten": _flatten, "manage": _manage,
    "dict_web": _dict_web, "tag": _tag, "reindex": _reindex, "update": _update, "info": _info,
    # 261205-3(디자인 SOT §2.25): 글리프·글만 단추 대신
    "plus": _plus, "user": _user, "zoom_in": _zoom_in, "zoom_out": _zoom_out, "zoom_reset": _zoom_reset,
    "line_free": _line_free, "text_box": _text_box, "leader": _leader,
    "memo": _memo,                              # 261211-210: 우측 '메모' 탭
    "note": _note, "calendar": _calendar,        # 261211-57(노트 SOT §5·§6): 노트 탭·날짜 도구
    "summary_file": _summary_file, "attach": _attach, "related": _related,   # 261211-79(노트 SOT §9.7)
}


# --- 색 아이콘(채움) — 본문 도구 줄의 읽기 ▶/■·캡처 카메라 (261025-10, 디자인 SOT §4.5) ----------
#   글리프 ▶·■ 는 글꼴 기준선 탓에 단추 가운데보다 아래로 처졌다 — 16x16 캔버스 가운데에 그린다.
#   다크는 같은 색 계열을 밝게(어두운 바탕에서 또렷하게). 값은 이 표 하나.
from viewer.theme import LINK_BLUE as _LB, LINK_BLUE_ON_DARK as _LBD   # 261205-42(점검 L4): 파랑 값은 theme 토큰
ACCENT = {"play": {False: _LB, True: _LBD},
          "stop": {False: "#c0392b", True: "#e05545"}}
ACCENT["camera"] = ACCENT["play"]


def _play(p, c):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(4.0, 2.0), QPointF(4.0, 14.0), QPointF(14.0, 8.0)]))


def _stop(p, c):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(3.0, 3.0, 10.0, 10.0), 1.2, 1.2)


# 사진 크롭 창 가운데 '고친 대로 → 결과' 표시(디자인 SOT §2.21·§4.5). 261106-10 블록 화살표 → 261106-12 사용자 지시
#   '너무 큼. 60% 크기로, 우측 삼각형으로' — 끝이 둥근 채운 삼각형 하나. 은은한 회색(밝은 테마는 꺼진 단추 글보다 옅게).
ACCENT["tri_right"] = {False: "#cfcfcf", True: "#58585e"}


def _tri_right(p, c):
    pen = QPen(c, 1.8)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)         # 같은 색 테로 세 귀를 둥글게
    p.setPen(pen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(4.0, 2.4), QPointF(13.4, 8.0), QPointF(4.0, 13.6)]))


def _camera(p, c):
    """카메라 몸체(위 가운데 뷰파인더 턱) + 렌즈 고리 + 오른쪽 위 플래시 점 — 렌즈·플래시는 뚫어 바탕이 보인다."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(0.5, 4.0, 15.0, 10.5), 2.0, 2.0)
    p.drawPolygon(QPolygonF([QPointF(4.6, 4.5), QPointF(5.8, 1.8), QPointF(10.2, 1.8), QPointF(11.4, 4.5)]))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    p.drawEllipse(QPointF(8.0, 9.2), 3.9, 3.9)
    p.drawEllipse(QPointF(13.1, 6.4), 0.9, 0.9)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.drawEllipse(QPointF(8.0, 9.2), 2.5, 2.5)


# 261031-12(디자인 SOT §2.9.5·§4.5, 사용자 결정 '시안 C'): 즐겨찾기 탭 — 폴더·파일·검색어. 파랑은 ▶·카메라와 같은 값.
FAV_YELLOW = {False: ("#f0b429", "#ffcf4a"), True: ("#d99a12", "#f5bd2e")}     # 폴더 뒤판·앞판
FAV_FILE_FOLD = {False: "#9cc3f0", True: "#b8d6fa"}                              # 파일 접힌 모서리
FAV_ICON_PX = 13                                                                 # 즐겨찾기 탭 단추 아이콘 — 단추 폭이 늘지 않게 작게
for _k in ("fav_folder", "fav_file", "fav_search"):
    ACCENT[_k] = ACCENT["play"]


def _fav_folder(p, c, dark=False):
    """노란 폴더(탭·뒤판·앞판) + 오른쪽 아래 작은 파란 면(사용자가 보낸 그림의 파란 면)."""
    back, front = FAV_YELLOW[bool(dark)]
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(back))
    p.drawRoundedRect(QRectF(1.0, 2.5, 6.0, 3.0), 1.0, 1.0)
    p.drawRoundedRect(QRectF(1.0, 4.0, 14.0, 10.5), 1.4, 1.4)
    p.setBrush(QColor(front))
    p.drawRoundedRect(QRectF(1.0, 6.2, 14.0, 8.3), 1.4, 1.4)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(9.0, 7.6, 4.6, 5.6), 1.2, 1.2)


def _fav_file(p, c, dark=False):
    """파란 종이 — 접힌 모서리는 밝은 파랑, 흰 줄 셋."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(3, 1), QPointF(10, 1), QPointF(13.5, 4.5), QPointF(13.5, 15), QPointF(3, 15)]))
    p.setBrush(QColor(FAV_FILE_FOLD[bool(dark)]))
    p.drawPolygon(QPolygonF([QPointF(10, 1), QPointF(13.5, 4.5), QPointF(10, 4.5)]))
    p.setBrush(QColor("#ffffff" if not dark else "#f2f2f2"))
    for y in (7.0, 9.6, 12.2):
        p.drawRect(QRectF(5.0, y, 6.4, 1.2))


def _fav_search(p, c, dark=False):
    """파란 돋보기 — 굵은 고리 + 둥근 손잡이."""
    p.setPen(QPen(c, 2.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(6.6, 6.6), 4.4, 4.4)
    p.setPen(QPen(c, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(10.0, 10.0), QPointF(14.2, 14.2))


# 261031-13(디자인 SOT §2.9.7·§4.5, 사용자 결정 '열린 폴더+↑ / 플로피 / 문+→'): 파일 탭 그림
OK_GREEN = {False: "#2e9b4f", True: "#4cc06f"}       # 새 창 ⊕·인쇄 표시등
EXIT_RED = ACCENT["stop"]                             # 종료 → (정지 ■ 와 같은 빨강)
FILE_GRAY = {False: "#5f6b78", True: "#c4ccd6"}      # 인쇄 몸체·문 테
LIVE_YELLOW = {False: "#f9a825", True: "#ffd54f"}    # 261211-103 P3(디자인 SOT §4.8 ④·동영상 보기 SOT §4.8): 라이브 포토 배지·본문 LIVE 단추
PAPER_WHITE = {False: "#ffffff", True: "#f2f2f2"}
for _k in ("open", "open_folder", "open_file", "new_window", "save", "print", "exit"):
    ACCENT[_k] = ACCENT["play"]


def _open(p, c, dark=False):
    """열린 노란 폴더(앞판이 비스듬히) + 파란 ↑."""
    back, front = FAV_YELLOW[bool(dark)]
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(back))
    p.drawRoundedRect(QRectF(1.0, 2.5, 6.0, 3.0), 1.0, 1.0)
    p.drawRoundedRect(QRectF(1.0, 4.0, 12.5, 10.5), 1.4, 1.4)
    p.setBrush(QColor(front))
    p.drawPolygon(QPolygonF([QPointF(3.6, 7.0), QPointF(15.5, 7.0), QPointF(13.0, 14.5), QPointF(1.0, 14.5)]))
    p.setPen(QPen(c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(11.5, 6.5), QPointF(11.5, 1.2))
    p.drawLine(QPointF(11.5, 1.2), QPointF(9.2, 3.5))
    p.drawLine(QPointF(11.5, 1.2), QPointF(13.8, 3.5))


def _open_folder_body(p, dark, front_only=False):
    """열린 노란 폴더 — 뒤판(탭) + 비스듬히 열린 앞판. front_only 면 앞판만(그 사이에 서류를 넣을 때)."""
    back, front = FAV_YELLOW[bool(dark)]
    p.setPen(Qt.PenStyle.NoPen)
    if not front_only:
        p.setBrush(QColor(back))
        p.drawRoundedRect(QRectF(1.0, 2.5, 6.0, 3.0), 1.0, 1.0)
        p.drawRoundedRect(QRectF(1.0, 4.0, 12.5, 10.5), 1.4, 1.4)
    p.setBrush(QColor(front))
    p.drawPolygon(QPolygonF([QPointF(3.6, 8.0), QPointF(15.5, 8.0), QPointF(13.0, 14.5), QPointF(1.0, 14.5)]))


def _open_folder(p, c, dark=False):
    """261111-13(사용자 지시 '폴더열기 … 첫번째 사진을 참조'): 파일 탭 '폴더 열기' — 앞판이 비스듬히 열린 노란 폴더.
    등록 폴더(▾, `fav_folder` — 닫힌 폴더 + 파란 면)와 다르게."""
    _open_folder_body(p, dark)


def _open_file(p, c, dark=False):
    """261111-13(사용자 지시 '파일열기는 열린 폴더에서 서류가 나오는 이미지'): 파일 탭 '파일 열기' — 열린 폴더에서 위로 나오는 파란 서류.
    등록 파일(▾, `fav_file` — 파란 서류만)과 다르게."""
    back, _front = FAV_YELLOW[bool(dark)]
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(back))
    p.drawRoundedRect(QRectF(1.0, 4.0, 6.0, 3.0), 1.0, 1.0)                  # 탭
    p.drawRoundedRect(QRectF(1.0, 5.5, 12.5, 9.0), 1.4, 1.4)                 # 뒤판
    p.setBrush(c)                                                             # 서류 — 폴더에서 위로 나온다
    p.drawPolygon(QPolygonF([QPointF(5.0, 0.8), QPointF(10.2, 0.8), QPointF(12.6, 3.2), QPointF(12.6, 11.0), QPointF(5.0, 11.0)]))
    p.setBrush(QColor(FAV_FILE_FOLD[bool(dark)]))
    p.drawPolygon(QPolygonF([QPointF(10.2, 0.8), QPointF(12.6, 3.2), QPointF(10.2, 3.2)]))
    p.setBrush(QColor(PAPER_WHITE[bool(dark)]))
    for y in (4.4, 6.6):
        p.drawRect(QRectF(6.6, y, 4.4, 1.0))
    _open_folder_body(p, dark, front_only=True)                               # 앞판이 서류 아래를 덮는다


def _new_window(p, c, dark=False):
    """흰 창 + 파란 제목줄 + 오른쪽 아래 초록 ⊕."""
    d = bool(dark)
    p.setPen(QPen(c, 1.2))
    p.setBrush(QColor(PAPER_WHITE[d]))
    p.drawRoundedRect(QRectF(1.0, 2.0, 12.0, 10.5), 1.2, 1.2)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(1.0, 2.0, 12.0, 3.0), 1.2, 1.2)
    p.setBrush(QColor(OK_GREEN[d]))
    p.drawEllipse(QPointF(12.3, 12.3), 3.5, 3.5)
    p.setPen(QPen(QColor("#ffffff"), 1.5))
    p.drawLine(QPointF(12.3, 10.4), QPointF(12.3, 14.2))
    p.drawLine(QPointF(10.4, 12.3), QPointF(14.2, 12.3))


def _save(p, c, dark=False):
    """파란 플로피 — 흰 라벨(파란 셔터 창)·아래 흰 칸."""
    w = QColor(PAPER_WHITE[bool(dark)])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(1.5, 1.5), QPointF(12.5, 1.5), QPointF(14.5, 3.5), QPointF(14.5, 14.5), QPointF(1.5, 14.5)]))
    p.setBrush(w)
    p.drawRect(QRectF(4.0, 1.5, 7.0, 4.5))
    p.setBrush(c)
    p.drawRect(QRectF(8.4, 2.3, 1.6, 2.9))
    p.setBrush(w)
    p.drawRoundedRect(QRectF(3.5, 8.5, 9.0, 6.0), 0.8, 0.8)


def _print(p, c, dark=False):
    """회색 프린터 + 흰 종이(위·아래, 파란 글 줄) + 초록 표시등."""
    d = bool(dark)
    g, w = QColor(FILE_GRAY[d]), QColor(PAPER_WHITE[d])
    p.setPen(QPen(g, 1.0)); p.setBrush(w)
    p.drawRect(QRectF(4.0, 1.0, 8.0, 4.5))
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(g)
    p.drawRoundedRect(QRectF(1.0, 5.0, 14.0, 7.0), 1.5, 1.5)
    p.setPen(QPen(g, 1.0)); p.setBrush(w)
    p.drawRect(QRectF(4.0, 9.5, 8.0, 5.5))
    p.setPen(QPen(c, 1.0))
    p.drawLine(QPointF(5.5, 11.5), QPointF(10.5, 11.5))
    p.drawLine(QPointF(5.5, 13.3), QPointF(9.0, 13.3))
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(OK_GREEN[d]))
    p.drawEllipse(QPointF(12.6, 7.3), 0.9, 0.9)


def _exit(p, c, dark=False):
    """회색 문 테 + 밖으로 나가는 빨간 →."""
    d = bool(dark)
    p.setPen(QPen(QColor(FILE_GRAY[d]), 1.4)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF([QPointF(8.5, 4.0), QPointF(8.5, 1.5), QPointF(1.5, 1.5), QPointF(1.5, 14.5),
                              QPointF(8.5, 14.5), QPointF(8.5, 12.0)]))
    p.setPen(QPen(QColor(EXIT_RED[d]), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(5.0, 8.0), QPointF(14.5, 8.0))
    p.drawLine(QPointF(14.5, 8.0), QPointF(11.8, 5.3))
    p.drawLine(QPointF(14.5, 8.0), QPointF(11.8, 10.7))


ACCENT["eraser_thin"] = {False: "#cf6b4f", True: "#e8805f"}   # 261116-10 지우개 끝(§2.5) — 종전 PNG 의 붉은 끝, 다크는 밝게
ACCENT["eraser_thick"] = ACCENT["eraser_page"] = ACCENT["eraser_thin"]
ERASER_TIP_FRAC = 0.36     # 지우개 길이 중 붉은 끝의 몫
ERASER_FILL = {False: "#ffffff", True: "#2f2f33"}   # 지우개 몸통·청소 종이 — 다크는 어둡게(밝은 테·종이 줄이 보이게, §2.5)


def _eraser_at(p, c, dark, cx, cy, length, width):
    """(cx, cy) 가운데에 왼쪽 아래로 기운 지우개 — 흰 몸통 + 붉은 끝(c) + '아이콘 전경' 테."""
    d = bool(dark)
    p.save()
    p.translate(cx, cy); p.rotate(-45)
    body = QPainterPath()
    body.addRoundedRect(QRectF(-length / 2, -width / 2, length, width), min(1.6, width / 2.4), min(1.6, width / 2.4))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(ERASER_FILL[d])); p.drawPath(body)
    cut = -length / 2 + length * ERASER_TIP_FRAC
    p.save(); p.setClipPath(body)
    p.setBrush(c); p.drawRect(QRectF(-length / 2 - 1, -width / 2 - 1, cut + length / 2 + 1, width + 2))
    p.restore()
    fg = QColor(fg_color(d))
    p.setPen(QPen(fg, 1.2)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(body)
    p.drawLine(QPointF(cut, -width / 2), QPointF(cut, width / 2))
    p.restore()


def _eraser_thin(p, c, dark=False):
    """261116-10(디자인 SOT §4.5): 지우개(얇게) — 가는 지우개. 종전 `icon_eraser_thin.png` 는 테가 어두운 회색 고정이었다."""
    _eraser_at(p, c, dark, 8.0, 8.0, 17.0, 3.8)


def _eraser_thick(p, c, dark=False):
    """261116-10: 지우개(두껍게) — 굵은 지우개."""
    _eraser_at(p, c, dark, 8.0, 8.0, 15.5, 6.6)


def _eraser_page(p, c, dark=False):
    """261116-10: 청소(현재 쪽 선긋기 지움) — 접힌 종이(줄 셋) 위에 굵은 지우개."""
    d = bool(dark)
    fg = QColor(fg_color(d))
    paper = QPolygonF([QPointF(1.0, 0.8), QPointF(8.6, 0.8), QPointF(11.6, 3.8), QPointF(11.6, 13.0), QPointF(1.0, 13.0)])
    p.setPen(QPen(fg, 1.2)); p.setBrush(QColor(ERASER_FILL[d]))
    p.drawPolygon(paper)
    p.drawPolyline(QPolygonF([QPointF(8.6, 0.8), QPointF(8.6, 3.8), QPointF(11.6, 3.8)]))
    p.setPen(QPen(fg, 1.0))
    for y, x2 in ((5.2, 8.6), (7.6, 9.2), (10.0, 6.4)):
        p.drawLine(QPointF(3.2, y), QPointF(x2, y))
    _eraser_at(p, c, dark, 10.6, 10.4, 11.0, 5.4)


def _mp3(p, c):
    """261031-18(디자인 SOT §4.5, 사용자 지시 '▶ 와 색 통일'): mp3 저장 — 8분음표 + 오른쪽 아래 ✚, 모두 ▶ 색.
    종전 `icon_mp3.png`(밝은 파랑 그라데이션)를 대신한다 — 테마마다 ▶ 와 같은 색이 된다."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.save()
    p.translate(5.2, 12.0)
    p.rotate(-25)
    p.drawEllipse(QRectF(-3.4, -2.4, 6.8, 4.8))       # 음표 머리
    p.restore()
    p.drawRoundedRect(QRectF(7.6, 2.0, 1.8, 10.2), 0.9, 0.9)   # 기둥
    path = QPainterPath()                               # 깃발
    path.moveTo(9.0, 2.0)
    path.cubicTo(11.6, 2.6, 13.4, 4.4, 12.4, 7.6)
    path.cubicTo(12.2, 5.8, 11.0, 4.9, 9.0, 4.6)
    path.closeSubpath()
    p.drawPath(path)
    p.drawRoundedRect(QRectF(12.4, 10.4, 1.6, 5.4), 0.5, 0.5)  # ✚
    p.drawRoundedRect(QRectF(10.5, 12.3, 5.4, 1.6), 0.5, 0.5)


ACCENT["mp3"] = ACCENT["play"]


def _ocr(p, c):
    """OCR — 네 귀퉁이 꺾쇠(스캔 틀) 안 큰 T, ▶ 색. 261204-39(디자인 SOT §4.5, 사용자 지시 "ocr 아이콘을 ocr 단어 안 넣고",
    고른 시안 '마 스캔 틀 + T'): 종전 261107-34 의 'OCR' 글자는 6px 라 작은 크기에서 뭉개졌다 — 글자 없는 그림으로."""
    pen = QPen(c, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    a, b, k = 1.0, 15.0, 3.6
    for (x, y, dx, dy) in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1), (b, b, -1, -1)):
        p.drawPolyline(QPolygonF([QPointF(x, y + dy * k), QPointF(x, y), QPointF(x + dx * k, y)]))
    p.setPen(QPen(c, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawLine(QPointF(4.6, 4.8), QPointF(11.4, 4.8))
    p.drawLine(QPointF(8.0, 4.8), QPointF(8.0, 11.6))


ACCENT["ocr"] = ACCENT["play"]


def _ocr_batch(p, c):
    """일괄 OCR — 뒤에 겹친 종이 둘(꺾인 선) + 앞에 줄인 OCR 그림(`_ocr`), ▶ 색. 261204-39: OCR 과 같은 계열
    (종전 261204-37 의 라인 그림 '겹친 종이 + 글 줄' 을 바꿈)."""
    pen = QPen(c, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF([QPointF(0.8, 5.0), QPointF(0.8, 15.2), QPointF(11.0, 15.2)]))
    p.drawPolyline(QPolygonF([QPointF(2.6, 3.4), QPointF(2.6, 13.4), QPointF(12.8, 13.4)]))
    p.save()
    p.translate(4.2, 0.4)
    p.scale(0.74, 0.74)
    _ocr(p, c)
    p.restore()


ACCENT["ocr_batch"] = ACCENT["play"]

# 261111-5(디자인 SOT §4.5, 사용자 지시 "'하이라이트' 하이라이트로 인식하기 어려운 이미지 … 약간 더 두껍고, 투명도가 있는 듯한 이미지"):
#   선긋기 단추의 하이라이트 모드 — 글자 줄(아이콘 전경) 위를 지나는 굵은 반투명 노랑 띠. 띠 밑으로 글자 줄이 비쳐 '투명' 이 보인다.
ACCENT["highlighter"] = {False: "#ffd000", True: "#ffe066"}
LINE_ICON_PX = 18        # 직선 그림 크기 = 도형 단추 그림(`MainView._shape_kind_icon` size 18) — 같은 굵기로 보이게
HL_ALPHA = 0.65         # 띠 불투명도 — 밑 글자 줄이 비쳐 보이는 정도
HL_TEXT = {False: "#444444", True: "#e8e8e8"}      # 디자인 SOT §2.5 '아이콘 전경'
HL_EDGE = {False: "#9a6b00", True: "#d9a400"}      # 띠 테 — 켜진 단추의 살구색 바탕에서도 띠가 보이게


def set_line_mode_face(btn, mode: int, glyphs, dark=None) -> None:
    """선긋기 단추 얼굴 — 하이라이트(1)는 형광펜 그림, 직선(0)은 도형 단추와 같은 굵기의 그림(`line_straight`, 크기 `LINE_ICON_PX`),
    자유곡선(2)은 `line_free` 그림(261205-3 — 종전 글리프 〜, 본문 도구 줄·발표 보기가 함께 쓴다)."""
    from PyQt6.QtCore import QSize
    if int(mode) == 1:
        btn.setText("")
        btn.setIcon(color_icon("highlighter", dark=dark, size=BTN_ICON_PX))
        btn.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
    elif int(mode) == 0:
        btn.setText("")
        btn.setIcon(themed_icon("line_straight", dark=dark, size=LINE_ICON_PX, dpr=2.0))   # 도형 단추와 같은 dpr
        btn.setIconSize(QSize(LINE_ICON_PX, LINE_ICON_PX))
    else:
        # 261205-3(디자인 SOT §2.25 R2): 자유곡선도 그림(`line_free`) — 종전 글리프 〜(`glyphs` 는 옛 호출 호환으로만 받는다)
        btn.setText("")
        btn.setIcon(themed_icon("line_free", dark=dark, size=LINE_ICON_PX, dpr=2.0))
        btn.setIconSize(QSize(LINE_ICON_PX, LINE_ICON_PX))


def _highlighter(p, c, dark=False):
    """굵은 반투명 형광펜 띠(살짝 기운 둥근 끝) + 그 밑에 비치는 글자 줄 하나."""
    p.setPen(QPen(QColor(HL_TEXT[bool(dark)]), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(3.0, 8.5), QPointF(13.0, 8.5))          # 글자 줄
    band = QColor(c)
    band.setAlphaF(HL_ALPHA)
    line = QPainterPath(QPointF(3.2, 9.6))
    line.lineTo(QPointF(12.8, 7.4))
    st = QPainterPathStroker()
    st.setWidth(6.0)
    st.setCapStyle(Qt.PenCapStyle.RoundCap)
    shape = st.createStroke(line).simplified()                 # 형광펜 띠 — 굵고 반투명
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(band)
    p.drawPath(shape)
    # 261111-5 보완(사용자 지시 '아이콘이 선택되어 있을 때 하이라이트가 오히려 잘 안보여'): 켜진 단추의 살구색 바탕(#ffce99)이
    #   노랑과 가까워 띠가 묻혔다 — 띠 가장자리에 진한 호박색 테(`HL_EDGE`)를 둘러 어느 바탕에서도 띠 모양이 선다.
    p.setPen(QPen(QColor(HL_EDGE[bool(dark)]), 0.9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(shape)

# 261103-3(디자인 SOT §4.6, 사용자 지시 '아이콘이 단추에 꽉 차 답답'): 그림 단추의 아이콘은 단추 높이에서 위아래 ICON_MARGIN 씩 비운다.
#   도구 줄·단어장 머리줄의 26px 단추는 BTN_ICON_PX — 종전 22·24 는 단추를 꽉 채웠다. 16 은 검색결과·메뉴 탭 글자 단추의 아이콘과도 같다.
ICON_MARGIN = 4          # 이보다 좁으면 답답 — 모든 그림 단추의 최소(검사 test_design_icon_margin)
BTN_ICON_PX = 16
def _rec(p, c):
    """261128-10(디자인 SOT §4.8): 녹화(●) — 정지 ■ 와 같은 빨강 원."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(8.0, 8.0), 5.4, 5.4)


def _rec_pause(p, c):
    """261128-10: 녹화 일시정지(‖) — 빨강 막대 둘."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(3.6, 3.0, 3.2, 10.0), 0.8, 0.8)
    p.drawRoundedRect(QRectF(9.2, 3.0, 3.2, 10.0), 0.8, 0.8)


ACCENT["rec"] = ACCENT["rec_pause"] = ACCENT["stop"]
_COLOR_DRAW = {"play": _play, "stop": _stop, "camera": _camera, "tri_right": _tri_right, "mp3": _mp3, "ocr": _ocr, "ocr_batch": _ocr_batch,
               "rec": _rec, "rec_pause": _rec_pause,
               "highlighter": _highlighter,
               "fav_folder": _fav_folder, "fav_file": _fav_file, "fav_search": _fav_search,
               "open_folder": _open_folder, "open_file": _open_file,
               "open": _open, "new_window": _new_window, "save": _save, "print": _print, "exit": _exit,
               "eraser_thin": _eraser_thin, "eraser_thick": _eraser_thick, "eraser_page": _eraser_page}
_COLOR_NEEDS_DARK = {"highlighter", "fav_folder", "fav_file", "fav_search", "open_folder", "open_file", "open", "new_window", "save", "print", "exit",
                     "eraser_thin", "eraser_thick", "eraser_page"}   # 두 색 이상 — 테마도 넘긴다

# 261025-10(디자인 SOT §2.7): 글자 + 메뉴 단추의 드롭다운 표시는 **Qt 메뉴 화살표 하나**(오른쪽 아래) — 글자에 ▾ 를 붙이지 않는다.
#   글자가 화살표에 붙지 않게 오른쪽 안쪽 여백만 준다(바탕·테두리는 기본 스타일 그대로).
DROP_PAD_RIGHT = 10


def drop_button(btn) -> None:
    """메뉴가 달린 글자 단추(QToolButton) — 화살표 자리만큼 오른쪽 여백."""
    btn.setStyleSheet("QToolButton{padding-right:%dpx;}" % DROP_PAD_RIGHT)


_split_key_filter = None


def split_button(btn) -> None:
    """261108-24(디자인 SOT §2.10): 아이콘 + 이름 분할 단추 — 본체를 누르면 실행, ▾ 칸은 메뉴(`MenuButtonPopup`).
    종전에는 메뉴가 따로 단추라 Tab 으로 가서 Space 로 열었다 — 한 단추가 되면 Space 는 실행이므로
    **Alt+↓ · F4** 로 메뉴를 연다(콤보와 같은 키). `drop_button` 여백은 쓰지 않는다 — ▾ 칸은 Qt 가 따로 그린다."""
    from PyQt6.QtCore import QObject, QEvent
    from PyQt6.QtWidgets import QToolButton
    global _split_key_filter
    if _split_key_filter is None:
        class _SplitKeys(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Type.KeyPress and (
                        ev.key() == Qt.Key.Key_F4 or (ev.key() == Qt.Key.Key_Down
                                                      and ev.modifiers() & Qt.KeyboardModifier.AltModifier)):
                    if obj.menu() is not None:
                        obj.showMenu()
                        return True
                return False
        _split_key_filter = _SplitKeys()
    btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
    btn.installEventFilter(_split_key_filter)


# 261205-3(디자인 SOT §2.25 C1, 사용자 결정 '▾ 마지막 고른 것 기억'): 분할 단추 본체 = ▾ 에서 마지막에 고른 항목.
#   값은 이 표 하나 — 메인 창이 settings 'split_last' 로 저장하고 시작 때 `split_restore` 로 되살린다.
SPLIT_LAST: dict = {}
_split_remember_btns: list = []


def split_remember(btn, key: str, items, run, tip: str = "") -> None:
    """메뉴 항목이 **같은 일의 갈래**(범위·출처)인 분할 단추 — 본체를 누르면 마지막에 고른 갈래(처음엔 첫 항목)로 `run(갈래)`.
    items = [(갈래, 이름)]. ▾ 메뉴는 지금 갈래에 체크, 툴팁은 `tip` + '누르면: 이름'. 그림·글자 꼴은 부르는 쪽이 정한다."""
    from PyQt6.QtGui import QActionGroup
    from PyQt6.QtWidgets import QMenu
    split_button(btn)
    items = list(items)
    names = dict(items)
    m = QMenu(btn)
    grp = QActionGroup(m)
    grp.setExclusive(True)
    acts = {}
    for k, label in items:
        a = m.addAction(label)
        a.setCheckable(True)
        grp.addAction(a)
        acts[k] = a

    def cur():
        k = SPLIT_LAST.get(key)
        return k if k in names else items[0][0]

    def sync():
        k = cur()
        acts[k].setChecked(True)
        head = tr("누르면: {name}").format(name=names[k].rstrip("…").strip())
        btn.setToolTip(tip + "\n" + head if tip else head)

    def pick(k):
        SPLIT_LAST[key] = k
        sync()
        run(k)

    for k, a in acts.items():
        a.triggered.connect(lambda _=False, k=k: pick(k))
    btn.setMenu(m)
    btn.clicked.connect(lambda _=False: run(cur()))
    btn.setProperty("splitKey", key)
    btn._split_sync = sync
    _split_remember_btns.append(btn)
    sync()


def split_restore(data) -> None:
    """settings 'split_last' 를 되살리고 이미 만든 분할 단추의 체크·툴팁을 맞춘다."""
    if isinstance(data, dict):
        SPLIT_LAST.update({str(k): str(v) for k, v in data.items()})
    alive = []
    for b in _split_remember_btns:
        try:
            b._split_sync()
            alive.append(b)
        except RuntimeError:                 # 지워진 위젯
            pass
    _split_remember_btns[:] = alive


def _paint_button_icon(btn) -> None:
    spec = btn.property("iconSpec")
    if not spec:
        return
    kind, name = spec.split(":", 1)
    px = btn.iconSize().width() or BTN_ICON_PX
    if kind == "color":
        ic = color_icon(name, size=px)
    elif kind == "kind":
        ic = file_kind_icon(name, size=px)
    elif kind == "accent":
        ic = themed_icon(name, size=px, dpr=2.0, accent=True)
    elif kind == "light":                    # 늘 밝은 바탕 위(본문 글상자 띠) — 테마와 상관없이 라이트 꼴
        ic = themed_icon(name, False, size=px, dpr=2.0)
    else:
        ic = themed_icon(name, size=px, dpr=2.0)
    btn.setIcon(ic)


def set_button_icon(btn, name: str, kind: str = "line") -> None:
    """261205-3(디자인 SOT §2.25 C3, 사용자 결정 '그림 단추 도우미 하나로'): 단추 그림을 이름·꼴로 달고 테마가 바뀌면 다시 칠한다.
    kind = line(§4.8 ① 단색) · accent(② 파란 라인) · color(③ 색 그림) · kind(④ 형식 배지) · light(늘 라이트 꼴).
    그림을 바꿀 때도 이 함수 — 테마 연결은 단추마다 한 번만 건다."""
    btn.setProperty("iconSpec", "%s:%s" % (kind, name))
    if not btn.property("iconSpecBound"):
        btn.setProperty("iconSpecBound", True)
        bind_theme_refresh(btn, lambda b=btn: _paint_button_icon(b))
    else:
        _paint_button_icon(btn)


def icon_button(name: str, tip: str = "", *, kind: str = "line", parent=None, checkable: bool = False,
                size: int = 26, text: str = ""):
    """261205-3(디자인 SOT §2.25 R2·C3): 도구 줄 그림 단추 하나 — 그림만(이름은 툴팁·접근성 이름), 26px 정사각, 그림 `BTN_ICON_PX`.
    텍스트 창 `_icon_btn` 꼴을 공용으로 올린 것."""
    from PyQt6.QtCore import QSize
    from PyQt6.QtWidgets import QToolButton
    b = QToolButton(parent)
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
    b.setIconSize(QSize(BTN_ICON_PX, BTN_ICON_PX))
    b.setFixedHeight(size)
    b.setMinimumWidth(size)
    b.setCheckable(checkable)
    if tip:
        b.setToolTip(tip)
    b.setText(text or tip.split(" — ")[0])     # 그림만이라 보이지 않는다 — 접근성 이름·검사가 쓴다
    b.setAccessibleName(b.text())
    set_button_icon(b, name, kind)
    return b


def corner_arrow_rect(widget):
    """Qt 가 메뉴 단추(InstantPopup)에 그리는 작은 ▾ 의 자리 — QCommonStyle 의 CC_ToolButton 계산 그대로."""
    from PyQt6.QtCore import QRect
    from PyQt6.QtWidgets import QStyle
    mbi = widget.style().pixelMetric(QStyle.PixelMetric.PM_MenuButtonIndicator, None, widget)
    r = widget.rect()
    return QRect(r.right() + 5 - mbi, r.height() - mbi + 4, mbi - 6, mbi - 6)


def _make_corner_combo():
    from PyQt6.QtWidgets import QComboBox, QStyle, QStyleOption, QStyleOptionComboBox, QStylePainter

    class CornerArrowComboBox(QComboBox):
        """261025-10(디자인 SOT §2.7, 사용자 지시): 콤보의 ▾ 를 드롭다운 단추와 같은 모양으로 — 오른쪽 아래 작은 화살표.
        Fusion 의 큰 화살표(SC_ComboBoxArrow)는 빼고 그리고, 메뉴 단추와 같은 자리·같은 그림(PE_IndicatorArrowDown)을 얹는다.

        261105-26(사용자 지시 '쪽맞춤 버튼의 폭을 최소화', 디자인 SOT §2.9.2): `compact = True` 면 폭 = **가장 긴 항목 글 +
        양쪽 안 여백**(왼쪽 `COMPACT_PAD_LEFT`, 오른쪽 화살표 자리 `DROP_PAD_RIGHT`) — Fusion 이 큰 화살표 몫으로 잡던 폭을 뺀다.
        항목이 늘면(사진 모드 '원래 크기') 그 글에 맞춰 다시 잰다."""

        compact = False
        COMPACT_PAD_LEFT = 6

        def _compact_size(self, base):
            fm = self.fontMetrics()
            tw = max([fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())] or [0])
            base.setWidth(tw + self.COMPACT_PAD_LEFT + DROP_PAD_RIGHT + 2)
            return base

        def sizeHint(self):
            s = super().sizeHint()
            return self._compact_size(s) if self.compact else s

        def minimumSizeHint(self):
            s = super().minimumSizeHint()
            return self._compact_size(s) if self.compact else s

        def paintEvent(self, _ev):
            p = QStylePainter(self)
            opt = QStyleOptionComboBox()
            self.initStyleOption(opt)
            opt.subControls &= ~QStyle.SubControl.SC_ComboBoxArrow
            p.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
            if self.compact:              # 글 자리 = 화살표 자리만 빼고 다(종전 편집 칸은 큰 화살표 폭을 뺐다)
                from PyQt6.QtCore import Qt as _Qt
                p.drawItemText(self.rect().adjusted(self.COMPACT_PAD_LEFT, 0, -DROP_PAD_RIGHT, 0),
                               int(_Qt.AlignmentFlag.AlignLeft | _Qt.AlignmentFlag.AlignVCenter),
                               opt.palette, self.isEnabled(), opt.currentText, self.foregroundRole())
            else:
                p.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opt)
            a = QStyleOption()
            a.initFrom(self)
            a.rect = corner_arrow_rect(self)
            p.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorArrowDown, a)

    return CornerArrowComboBox


CornerArrowComboBox = _make_corner_combo()


def color_icon(name: str, dark: bool | None = None, size: int = 16, *, dpr: float = 2.0) -> QIcon:
    """이름으로 테마별 색 아이콘(채움) — `ACCENT` 표의 색. 없는 이름이면 빈 아이콘."""
    fn = _COLOR_DRAW.get(name)
    if fn is None:
        return QIcon()
    if dark is None:
        try:
            from viewer import theme
            dark = theme.is_dark()
        except Exception:
            dark = False
    c = QColor(fg_color(True) if dark and name in WHITE_IN_DARK else ACCENT[name][bool(dark)])
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.scale(size / 16.0, size / 16.0)
        if name in _COLOR_NEEDS_DARK:
            fn(p, c, bool(dark))
        else:
            fn(p, c)
    finally:
        p.end()
    return QIcon(pm)


# 사진 보기 SOT §4.8(사용자 결정 '가안 수정'): 책갈피창 줄 앞 **파일 종류** 아이콘 — 접힌 종이 + 아래 색 띠에 형식 글자,
#   첫 영문은 크게(JPG 면 J)·나머지는 작게. 형식마다 띠 색이 다르고, 첫 글자가 같은 PDF·PNG 는 색으로, 같은 회색 TIF·BMP 는 첫 글자로 가린다.
FILE_KIND_COLOR = {"PDF": {False: "#d93025", True: "#ef5350"}, "JPG": ACCENT["play"],
                   "PNG": OK_GREEN, "HEIC": {False: "#7b3fb3", True: "#b388e8"},
                   "GIF": {False: "#d9822b", True: "#f0a050"}, "TIF": FILE_GRAY, "BMP": FILE_GRAY,
                   "WEBP": {False: "#00838f", True: "#4dd0e1"},
                   "ZIP": {False: "#8d6e63", True: "#bcaaa4"},     # 261104-4(사진 보기 SOT 4.24): 사진이 든 zip
                   "XLSX": {False: "#1d6f42", True: "#4caf7d"},    # 261120-42(명함찾기 SOT §5.24.2 '할 일 내보내기' 단추) — EXT_KIND 에는 없다
                   "DOCX": {False: "#2b579a", True: "#6e9be0"},
                   # 261128-10(디자인 SOT §4.8, 사용자 결정 '안 A 형식 색 배지'): 변환·내보내기 단추도 같은 배지 — PPT 는 PDF 빨강과 갈리는 주황,
                   #   한글은 워드 파랑보다 밝은 하늘색(글자 H 로도 갈린다), 텍스트는 회색
                   "PPTX": {False: "#c4501c", True: "#f08a55"},
                   "HWPX": {False: "#1b8ec2", True: "#5bb8e6"},
                   "TXT": FILE_GRAY,
                   # 261211-103(동영상 보기 SOT §4.1): 사진 모드 목록의 동영상 — 아이폰 .mov 는 짙은 남색, mp4 는 자주, 그 밖은 회색 VID
                   "MOV": {False: "#283593", True: "#7986cb"}, "MP4": {False: "#ad1457", True: "#f06292"}, "VID": FILE_GRAY,
                   "LIVE": LIVE_YELLOW}   # 261211-103 P3(동영상 보기 SOT §4.8): 라이브 포토 사진 줄
FILE_KIND_TEXT = {"XLSX": "X", "DOCX": "W", "PPTX": "P", "HWPX": "H", "TXT": "T"}   # 그리는 글자가 형식 이름과 다른 것 — 오피스·한글·텍스트는 한 글자
# 261128-10(디자인 SOT §4.8): 내보내기·변환 결과 확장자 → 배지 형식(`EXT_KIND` 는 목록 줄용이라 문서 형식을 넣지 않는다)
EXPORT_KIND = {".docx": "DOCX", ".xlsx": "XLSX", ".pptx": "PPTX", ".hwpx": "HWPX", ".txt": "TXT",
               ".pdf": "PDF", ".jpg": "JPG", ".jpeg": "JPG", ".png": "PNG", ".webp": "WEBP"}
EXT_KIND = {".pdf": "PDF", ".jpg": "JPG", ".jpeg": "JPG", ".png": "PNG", ".heic": "HEIC", ".heif": "HEIC",
            ".gif": "GIF", ".tif": "TIF", ".tiff": "TIF", ".bmp": "BMP", ".webp": "WEBP", ".zip": "ZIP",   # 같은 형식의 다른 확장자는 한 아이콘
            ".mov": "MOV", ".mp4": "MP4", ".m4v": "MP4", ".3gp": "VID", ".mkv": "VID", ".webm": "VID", ".avi": "VID",
            ".wmv": "VID", ".mpg": "VID", ".mpeg": "VID", ".mts": "VID", ".m2ts": "VID"}   # 261211-103: 동영상(video_io.VIDEO_EXTS)
FILE_KIND_LINE = {False: "#9aa3ad", True: "#6b737c"}     # 종이 테두리
INK_DARK = "#1e1f22"                                      # 밝은 띠 위 글자
_FILE_KIND_CACHE: dict = {}


def file_kind(path) -> str | None:
    """경로(또는 확장자)의 형식 이름(`EXT_KIND` 값) — 모르는 확장자는 None."""
    s = str(path).lower()
    dot = s.rfind(".")
    return EXT_KIND.get(s[dot:]) if dot >= 0 else None


def band_ink(color: str) -> str:
    """띠 글자색 — 밝은 띠(어두운 테마의 회색·청록 등)에는 어두운 글자, 그 밖에는 흰 글자(대비)."""
    q = QColor(color)
    return INK_DARK if 0.299 * q.redF() + 0.587 * q.greenF() + 0.114 * q.blueF() > 0.62 else "#ffffff"


FILE_KIND_PAGE = QRectF(0.8, 0.6, 14.4, 14.8)   # 형식 색 종이(16 격자) — 오른쪽 위 모서리를 접는다
FILE_KIND_FOLD = 3.6                             # 접힌 모서리 크기
FILE_KIND_HEAD_CAP = 11.0                        # 첫 글자 대문자 높이 — 아이콘 높이(16)에 가깝게(261104-5, 사용자 지시)
FILE_KIND_TAIL_CAP = 4.2                         # 나머지 글자 대문자 높이
FILE_KIND_BASE = 14.0                            # 글자 바닥선
FILE_KIND_FONT = "Arial"                         # 형식 글자 글꼴(굵게)


def _cap_font(cap: float):
    """대문자 높이가 cap(10배 좌표)인 굵은 글꼴 — 정수 픽셀 크기라 dpr 과 무관하다."""
    from PyQt6.QtGui import QFont, QFontMetricsF
    f = QFont(FILE_KIND_FONT)                    # 기본 글꼴은 J 갈고리가 짧아 크게 그리면 I 처럼 보였다
    f.setBold(True)
    f.setPixelSize(100)
    c = QFontMetricsF(f).capHeight() or 72.0
    f.setPixelSize(max(1, round(100 * cap / c)))
    return f, QFontMetricsF(f)


def _file_kind(p, kind: str, dark: bool):
    d = bool(dark)
    col = FILE_KIND_COLOR[kind][d]
    ink = QColor(band_ink(col))
    r, k = FILE_KIND_PAGE, FILE_KIND_FOLD
    # 종이 전체가 형식 색 — 첫 글자를 아이콘 높이만큼 키우려고 종전 '흰 종이 + 아래 띠' 를 한 면으로(261104-5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(col))
    p.drawPolygon(QPolygonF([QPointF(r.left(), r.top()), QPointF(r.right() - k, r.top()),
                             QPointF(r.right(), r.top() + k), QPointF(r.right(), r.bottom()),
                             QPointF(r.left(), r.bottom())]))
    fold = QColor(ink)
    fold.setAlphaF(0.45)
    p.setBrush(fold)
    p.drawPolygon(QPolygonF([QPointF(r.right() - k, r.top()), QPointF(r.right() - k, r.top() + k),
                             QPointF(r.right(), r.top() + k)]))
    # 글자는 10배 좌표에서 정수 픽셀 크기로 그린다 — 점(pt) 크기는 그림판 DPI(dpr)에 따라 폭이 달라졌다
    (big, fb), (small, fs) = _cap_font(FILE_KIND_HEAD_CAP * 10), _cap_font(FILE_KIND_TAIL_CAP * 10)
    text = FILE_KIND_TEXT.get(kind, kind)
    head, tail = text[0], text[1:]
    wh, wt = fb.horizontalAdvance(head), fs.horizontalAdvance(tail)
    avail = (r.width() - 0.8) * 10
    sx = min(1.0, avail / (wh + wt))             # 넓은 W·네 글자는 가로로만 좁힌다(높이는 그대로)
    p.save()
    p.scale(0.1, 0.1)
    p.translate((r.left() + 0.4) * 10 + (avail - (wh + wt) * sx) / 2.0, FILE_KIND_BASE * 10)
    p.scale(sx, 1.0)
    p.setPen(ink)
    p.setFont(big)
    p.drawText(QPointF(0, 0), head)
    p.setFont(small)
    p.drawText(QPointF(wh, 0), tail)
    p.restore()


def file_kind_icon(path_or_kind, dark: bool | None = None, size: int = 16, *, dpr: float = 2.0) -> QIcon:
    """책갈피창 줄 앞 파일 종류 아이콘(사진 보기 SOT §4.8). 모르는 형식이면 빈 아이콘.
    형식·테마·크기마다 **한 번만** 그린다 — 수천 줄 목록에서 줄마다 그리지 않게(응답성 SOT §6)."""
    kind = path_or_kind if path_or_kind in FILE_KIND_COLOR else (file_kind(path_or_kind)
                                                                  or EXPORT_KIND.get(str(path_or_kind).lower()))
    if kind is None:
        return QIcon()
    if dark is None:
        try:
            from viewer import theme
            dark = theme.is_dark()
        except Exception:
            dark = False
    key = (kind, bool(dark), size, dpr)
    ico = _FILE_KIND_CACHE.get(key)
    if ico is None:
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            p.scale(size / 16.0, size / 16.0)
            _file_kind(p, kind, bool(dark))
        finally:
            p.end()
        ico = _FILE_KIND_CACHE[key] = QIcon(pm)
    return ico


# --- 261204-8(텍스트 창 SOT §2 '그림 단추', 디자인 SOT §4.5): 텍스트 창 셋째 줄 그림 — 모두 색 그림(color_icon) ---------------
PLUS_SCALE = 0.8        # ✚ 배지가 붙는 그림은 본 그림을 왼쪽 위로 이만큼 줄인다 — ✚ 와 겹치지 않게


def _plus_badge(p, c):
    """오른쪽 아래 ✚ — mp3 음표의 ✚ 와 같은 자리·굵기(`_mp3`)."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(12.4, 10.4, 1.6, 5.4), 0.5, 0.5)
    p.drawRoundedRect(QRectF(10.5, 12.3, 5.4, 1.6), 0.5, 0.5)


def _with_plus(draw):
    """본 그림(draw(p))을 왼쪽 위 `PLUS_SCALE` 배로, 그리고 ✚ — 다섯 그림이 같은 틀을 쓴다."""
    def fn(p, c, dark=False):
        p.save()
        p.scale(PLUS_SCALE, PLUS_SCALE)
        draw(p, c, bool(dark))
        p.restore()
        _plus_badge(p, c)
    return fn


def _ocr_redo(p, c):
    """재OCR — OCR 그림(`_ocr`)을 줄이고 오른쪽 아래에 돌아가는 화살표."""
    p.save()
    p.scale(PLUS_SCALE, PLUS_SCALE)
    _ocr(p, c)
    p.restore()
    pen = QPen(c, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(9.4, 9.4, 6.0, 6.0), 100 * 16, 260 * 16)      # 거의 한 바퀴 — 위에서 열린 고리
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(11.0, 8.2), QPointF(13.6, 9.6), QPointF(11.2, 11.4)]))   # 고리 끝 화살촉


def _bm_body(p, c, dark=False):
    _bookmark(p, c)


def _pdf_in_body(p, c, dark=False):
    """종이(오른쪽 위 접힘) + 왼쪽 바깥에서 들어와 아래로 꺾여 종이 안으로 드는 화살표."""
    pen = QPen(c, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF([QPointF(10.0, 1.5), QPointF(5.5, 1.5), QPointF(5.5, 14.5), QPointF(14.5, 14.5),
                              QPointF(14.5, 6.0), QPointF(10.0, 1.5), QPointF(10.0, 6.0), QPointF(14.5, 6.0)]))
    p.drawPolyline(QPolygonF([QPointF(0.8, 5.0), QPointF(3.6, 5.0), QPointF(3.6, 9.6), QPointF(10.6, 9.6)]))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(12.6, 9.6), QPointF(9.6, 7.4), QPointF(9.6, 11.8)]))   # 종이 안의 화살촉


def _docx_body(p, c, dark=False):
    _file_kind(p, "DOCX", bool(dark))


def _translate(p, c):
    """번역 — 왼쪽 위 `A`, 오른쪽 아래 `가`, 그 사이 → (사용자 결정 'A → 가')."""
    from PyQt6.QtGui import QFont
    f = QFont("Arial")
    f.setBold(True)
    f.setPixelSize(8)
    p.setFont(f)
    p.setPen(c)
    p.drawText(QRectF(0.0, 0.0, 7.0, 8.0), int(Qt.AlignmentFlag.AlignCenter), "A")
    fk = QFont("Malgun Gothic")
    fk.setBold(True)
    fk.setPixelSize(8)
    p.setFont(fk)
    p.drawText(QRectF(8.0, 7.6, 8.0, 8.4), int(Qt.AlignmentFlag.AlignCenter), "가")
    p.setPen(QPen(c, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(3.0, 10.6), QPointF(6.4, 10.6))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawPolygon(QPolygonF([QPointF(8.0, 10.6), QPointF(5.8, 9.0), QPointF(5.8, 12.2)]))


for _n, _f in (("ocr_redo", _ocr_redo), ("translate", _translate),
               ("bm_add", _with_plus(_bm_body)), ("pdf_in", _with_plus(_pdf_in_body)),
               ("docx_add", _with_plus(_docx_body))):
    _COLOR_DRAW[_n] = _f
    ACCENT.setdefault(_n, ACCENT["play"])
_COLOR_NEEDS_DARK.update({"bm_add", "pdf_in", "docx_add"})       # _with_plus 는 테마를 받는다(Word 배지가 테마 색)


def _save_as(p, c, dark=False):
    """261204-37(디자인 SOT §4.5): 파일 탭 '다른 이름' — 파란 플로피(`save`)를 왼쪽 위 0.78 배 + 오른쪽 아래 연필(둘레를 비워 떨어지게),
    연필은 '아이콘 전경'(테마 회색)."""
    p.save()
    p.scale(0.78, 0.78)
    _save(p, c, dark)
    p.restore()
    poly = QPolygonF([QPointF(13.4, 6.6), QPointF(15.6, 8.8), QPointF(9.6, 14.8), QPointF(7.0, 15.4), QPointF(7.6, 12.8)])
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    p.setPen(QPen(QColor(0, 0, 0), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QColor(0, 0, 0))
    p.drawPolygon(poly)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    _pen(p, QColor(fg_color(dark)), 1.3)
    p.drawPolygon(poly)


_COLOR_DRAW["save_as"] = _save_as
ACCENT["save_as"] = ACCENT["save"]
_COLOR_NEEDS_DARK.add("save_as")

# 261204-41(디자인 SOT §4.5, 사용자 지시·결정 '사진1·사진2 에 있는 버튼만'): 다크 테마에서 ACCENT 대신 아이콘 전경(흰색)으로 칠하는 색 그림 —
#   텍스트 창 그림 단추 계열과 mp3 음표. 하이라이트·캡처 카메라·읽기 ▶·빨강·파일 탭 그림은 넣지 않는다.
# 261204-42 덧붙임(사용자 지시 '보기 메뉴의 리본메뉴인 스크린샷의 아이콘을 다크모드에서 흰색으로', 결정 '보기 탭 단추만'):
#   보기 탭 '캡처창' 단추만 같은 카메라를 `camera_view` 이름으로 — 본문 도구 줄 캡처·검색결과 '전체 캡쳐'(`camera`)는 초록 그대로
_COLOR_DRAW["camera_view"] = _camera
ACCENT["camera_view"] = ACCENT["camera"]
WHITE_IN_DARK = frozenset({"ocr", "ocr_redo", "ocr_batch", "bm_add", "pdf_in", "translate", "docx_add", "mp3", "camera_view"})


# 사진 보기 SOT 4.1(사용자 결정 '시안 C, 위 안테나 뺌'): 리본 맨 왼쪽 PDF ↔ 사진 모드 토글 — 브라운관 TV 화면 안에 문서·사진 두 장,
#   화면에는 지금 모드 그림 하나만(261104-2), 오른쪽 다이얼 바늘이 그쪽. 몸체·다리는 시안 스크립트(_review/polypicture/make_tv_icons.py)의 확정안을 따른다.
TV_GLASS = {False: "#22303a", True: "#11171c"}          # 화면 유리
TV_KNOB = {False: "#ffffff", True: "#2b3138"}           # 다이얼·스피커


def _tv_pdf(p, d, x, y, w, h, active):
    fold = min(w, h) * 0.32
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(FILE_KIND_COLOR["PDF"][d] if active else FILE_KIND_LINE[d]))
    p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + w - fold, y), QPointF(x + w, y + fold),
                             QPointF(x + w, y + h), QPointF(x, y + h)]))
    paper = QColor(PAPER_WHITE[d])
    paper.setAlphaF(0.85)
    p.setBrush(paper)
    p.drawPolygon(QPolygonF([QPointF(x + w - fold, y), QPointF(x + w - fold, y + fold), QPointF(x + w, y + fold)]))
    p.setBrush(QColor(PAPER_WHITE[d]))
    for k in range(3):
        p.drawRect(QRectF(x + w * 0.18, y + h * (0.42 + 0.17 * k), w * 0.6, max(0.55, h * 0.08)))


def _tv_photo(p, d, x, y, w, h, active):
    p.save()
    if not active:
        p.setOpacity(0.55)
    p.setPen(Qt.PenStyle.NoPen)
    r = min(w, h) * 0.12
    p.setBrush(QColor(ACCENT["play"][d] if active else FILE_KIND_LINE[d]))
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)
    # 해(노란 점)는 뺐다 — 작은 단추에서 달처럼 보여 오히려 헷갈렸다(사용자 지시, 사진 보기 SOT 4.1). 하늘 + 산만.
    p.setBrush(QColor(OK_GREEN[d] if active else PAPER_WHITE[d]))
    p.drawPolygon(QPolygonF([QPointF(x, y + h), QPointF(x + w * 0.38, y + h * 0.45), QPointF(x + w * 0.62, y + h * 0.75),
                             QPointF(x + w * 0.78, y + h * 0.58), QPointF(x + w, y + h)]))
    p.restore()


TV_SCREEN = QRectF(1.3, 2.9, 11.0, 9.2)                 # 화면 — 몸체 대부분(다이얼 칸은 오른쪽 좁게)


def _mode_tv(p, photo: bool, dark: bool):
    """261104-2(사용자 지시 '내용 구분이 안 돼 — 크게, 한 화면에 PDF 또는 사진만'): 화면에는 **지금 모드 그림 하나**만,
    화면을 채워 크게 — PDF 모드는 붉은 PDF 문서, 사진 모드는 산·해 사진. 종전 시안 C 는 두 장을 겹쳐 작아 구분이 안 됐다."""
    d = bool(dark)
    screen = _tv_body(p, d, -45 if photo else -135)
    s = TV_SCREEN
    p.save()
    p.setClipPath(screen)
    if photo:
        _tv_photo(p, d, s.x(), s.y(), s.width(), s.height(), True)        # 사진이 화면 전체
    else:
        w, h = 7.6, s.height() - 0.8                                       # 세로 문서 — 화면 높이를 거의 다
        _tv_pdf(p, d, s.x() + (s.width() - w) / 2, s.y() + 0.4, w, h, True)
    p.restore()


def _tv_body(p, d: bool, needle_deg: float):
    """TV 몸체·다리·다이얼·스피커·화면 유리 — 모드 토글과 명함 아이콘(명함 SOT §5.27)이 함께 쓴다. 반환 = 화면 경로."""
    import math
    body = QColor(FILE_GRAY[d])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(body)
    p.drawRoundedRect(QRectF(0.3, 1.9, 15.4, 11.2), 2.0, 2.0)
    p.setPen(QPen(body, 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(2.6, 13.1), QPointF(2.1, 14.3))
    p.drawLine(QPointF(13.4, 13.1), QPointF(13.9, 14.3))
    knob = QColor(TV_KNOB[d])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(knob)
    p.drawEllipse(QPointF(14.0, 5.0), 0.95, 0.95)
    a = math.radians(needle_deg)                                    # 바늘 — 켜진 모드 쪽
    p.setPen(QPen(body, 0.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(14.0, 5.0), QPointF(14.0 + 0.8 * math.cos(a), 5.0 + 0.8 * math.sin(a)))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(knob)
    p.drawEllipse(QPointF(14.0, 7.9), 0.65, 0.65)
    p.setPen(QPen(knob, 0.5))
    p.drawLine(QPointF(13.3, 9.9), QPointF(14.7, 9.9))
    p.drawLine(QPointF(13.3, 10.9), QPointF(14.7, 10.9))
    s = TV_SCREEN
    screen = QPainterPath()
    screen.addRoundedRect(s, 1.5, 1.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(TV_GLASS[d]))
    p.drawPath(screen)
    return screen


def mode_tv_icon(photo: bool, dark: bool | None = None, size: int = 16, *, dpr: float = 2.0) -> QIcon:
    """리본 맨 왼쪽 모드 토글 그림(사진 보기 SOT 4.1) — `photo` 가 지금 모드(앞 장)."""
    if dark is None:
        try:
            from viewer import theme
            dark = theme.is_dark()
        except Exception:
            dark = False
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.scale(size / 16.0, size / 16.0)
        _mode_tv(p, bool(photo), bool(dark))
    finally:
        p.end()
    return QIcon(pm)


BIZCARD_PAPER = {False: "#ffffff", True: "#e8edf2"}     # 명함 종이(261117-56, 명함 SOT §5.27)


def _bizcard(p, dark: bool):
    """PolyCardex 아이콘 — 모드 토글과 **같은 TV**(사용자 지시 261119 '동일한 TV에 넣어서 통일성'), 화면 가득 흰 명함
    (왼쪽 파란 사람 머리·어깨 + 오른쪽 회색 글 줄 셋)."""
    d = bool(dark)
    screen = _tv_body(p, d, -90)                          # 바늘은 가운데(PDF·사진 어느 쪽도 아님)
    s = TV_SCREEN
    p.save()
    p.setClipPath(screen)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(BIZCARD_PAPER[d]))
    card = QRectF(s.x() + 0.7, s.y() + 1.2, s.width() - 1.4, s.height() - 2.4)
    p.drawRoundedRect(card, 0.8, 0.8)
    p.setBrush(QColor(ACCENT["play"][d]))                 # 사람 — 강조 파랑(디자인 SOT 색 토큰)
    cx, cy = card.x() + 2.6, card.y() + 2.4
    p.drawEllipse(QPointF(cx, cy), 1.3, 1.3)
    path = QPainterPath()
    path.moveTo(cx - 2.0, card.bottom() - 0.6)
    path.cubicTo(cx - 2.0, cy + 1.3, cx + 2.0, cy + 1.3, cx + 2.0, card.bottom() - 0.6)
    path.closeSubpath()
    p.drawPath(path)
    p.setPen(QPen(QColor(FILE_GRAY[d]), 0.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    x0 = card.x() + 5.4
    for k, x1 in enumerate((card.right() - 0.8, card.right() - 0.8, card.right() - 2.2)):
        y = card.y() + 1.6 + k * 1.9
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
    p.restore()


NOTE_APP_GREEN = {False: "#2e7d32", True: "#66bb6a"}   # PolyNote 노트 — 앱 밖 아이콘 polynote 바탕과 같은 초록(디자인 SOT §4.5·§4.7)


def _note_app(p, dark: bool):
    """본 창 [노트] 단추(261211-62 사용자 지시 'tv 안에 초록색 노트', 디자인 SOT §4.5) — 모드·명함과 **같은 TV**,
    화면에는 모드 TV 의 붉은 PDF 와 같은 틀로 세로 **초록 노트** 한 장(위 흰 고리 셋 + 흰 글 줄 셋)."""
    d = bool(dark)
    screen = _tv_body(p, d, -90)
    s = TV_SCREEN
    p.save()
    p.setClipPath(screen)
    p.setPen(Qt.PenStyle.NoPen)
    w, h = 7.6, s.height() - 0.8                          # 모드 TV 의 PDF 문서와 같은 크기
    x, y = s.x() + (s.width() - w) / 2, s.y() + 0.4
    p.setBrush(QColor(NOTE_APP_GREEN[d]))
    p.drawRoundedRect(QRectF(x, y + 0.7, w, h - 0.7), 0.7, 0.7)
    white = QColor(PAPER_WHITE[d])
    p.setPen(QPen(white, 0.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))    # 고리(스프링) 셋 — 위 가장자리를 넘나듦
    for k in range(3):
        cx = x + w * (0.25 + 0.25 * k)
        p.drawLine(QPointF(cx, y + 0.15), QPointF(cx, y + 1.9))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(white)
    for k in range(3):
        lw = w * (0.6 if k < 2 else 0.4)
        p.drawRect(QRectF(x + w * 0.18, y + h * (0.42 + 0.17 * k), lw, max(0.55, h * 0.08)))
    p.restore()


def note_app_icon(dark: bool | None = None, size: int = 16, *, dpr: float = 2.0) -> QIcon:
    """본 화면 탭 줄의 PolyNote 아이콘 — 명함 아이콘 왼쪽, 같은 TV·같은 크기(노트 SOT §12.1)."""
    if dark is None:
        try:
            from viewer import theme
            dark = theme.is_dark()
        except Exception:
            dark = False
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.scale(size / 16.0, size / 16.0)
        _note_app(p, bool(dark))
    finally:
        p.end()
    return QIcon(pm)


def bizcard_icon(dark: bool | None = None, size: int = 16, *, dpr: float = 2.0) -> QIcon:
    """본 화면 탭 줄의 PolyCardex 아이콘(명함 SOT §5.27) — 모드 토글 오른쪽, 같은 TV·같은 크기."""
    if dark is None:
        try:
            from viewer import theme
            dark = theme.is_dark()
        except Exception:
            dark = False
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.scale(size / 16.0, size / 16.0)
        _bizcard(p, bool(dark))
    finally:
        p.end()
    return QIcon(pm)


def themed_icon(name: str, dark: bool | None = None, size: int = 16, *,
                pad_right: int = 0, dpr: float = 1.0, accent: bool = False, tone: str | None = None) -> QIcon:
    """이름으로 테마색 단색 아이콘 생성. 없는 이름이면 빈 아이콘.

    pad_right: 오른쪽에 둘 빈 폭(px) — 가운데 정렬 버튼에서 그림을 왼쪽으로 비킬 때
    (도형 버튼이 ▾ 풀다운 영역과 붙지 않게). dpr: 고해상도 렌더 배율.
    accent: 261128-6(디자인 SOT §4.3) — 회색 전경 대신 ▶·캡처 카메라와 같은 파랑(ACCENT["play"]).
    tone: 261128-10(디자인 SOT §4.8) — `ACCENT` 의 다른 색 이름(예: "stop" = 닫기·편집 중 빨강). accent 보다 앞선다."""
    fn = _DRAW.get(name)
    if fn is None:
        return QIcon()
    if accent or tone:
        if dark is None:
            try:
                from viewer import theme
                dark = theme.is_dark()
            except Exception:
                dark = False
        c = QColor(ACCENT[tone or "play"][bool(dark)])
    else:
        c = QColor(fg_color(dark))
    pm = QPixmap(int((size + pad_right) * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if size != 16:
            p.scale(size / 16.0, size / 16.0)
        fn(p, c)
    finally:
        p.end()
    return QIcon(pm)


def bind_theme_refresh(widget, fn) -> None:
    """261128-6(디자인 SOT §4.3): fn() 을 지금 한 번, 그리고 widget 이 테마 바뀜(StyleChange·
    PaletteChange — theme.apply_app 의 setPalette. 스타일은 처음 한 번만 걸어 그 뒤로는 PaletteChange 만 온다, 261130-7)을 받을 때마다 부른다.
    창을 만들 때 한 번만 칠한 아이콘·스타일이 테마를 바꾼 뒤 옛 색으로 남지 않게. fn 안의
    setStyleSheet 가 다시 StyleChange 를 보내도 되풀이하지 않는다."""
    from PyQt6.QtCore import QObject, QEvent

    class _ThemeRefresh(QObject):
        _KINDS = (QEvent.Type.StyleChange, QEvent.Type.PaletteChange)

        def __init__(self, parent):
            super().__init__(parent)
            self._busy = False

        def eventFilter(self, obj, ev):
            if ev.type() in self._KINDS and not self._busy:
                self._busy = True
                try:
                    fn()
                except Exception:
                    pass
                finally:
                    self._busy = False
            return False

    f = _ThemeRefresh(widget)
    widget.installEventFilter(f)
    widget._theme_refresh_filter = f
    fn()
