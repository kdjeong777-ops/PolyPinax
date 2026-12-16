# -*- coding: utf-8 -*-
"""모달 창·팝업 메뉴 띄우기 — 응답성 SOT §9.2 '같은 조작을 되풀이해 느는 것'(점검 261205-86 D3, 261205-89 · 261211-154).

부모를 준 대화상자를 `exec()` 만 하면 닫힌 뒤에도 부모(대개 메인창)의 자식으로 남아, 열 때마다 하나씩 쌓이고
들고 있던 그림·dict·입력 칸(암호 포함)도 남는다. `run_modal(dlg)` 는 `exec()` 결과를 그대로 돌려주고 지우기를 건다.
누를 때마다 부모를 주고 새로 짓는 팝업 메뉴(`QMenu(self)`·`CtxMenu(self)`)도 같다 — `run_menu(m, 자리)`(261211-154).

`deleteLater` 는 **이 함수를 부른 곳이 이벤트 루프로 돌아간 뒤** 지운다 — 같은 함수 안에서 `exec()` 뒤 값 읽기
(`dlg.values()`·칸 글자·고른 항목)와 그 뒤 다른 모달 창(더 깊은 루프)은 그대로 된다. 메뉴 항목이 `QTimer.singleShot(0, …)` 로
미룬 일은 지우기보다 먼저 올라간 이벤트라 먼저 돈다. `test_sot_compliance.py` 가 빠진 곳을 막는다.
"""


def run_modal(dlg):
    """`dlg.exec()` 를 돌려주고 닫힌 창을 지우게 한다(같은 창을 다시 띄우지 않는 곳에서만)."""
    try:
        return dlg.exec()
    finally:
        try:
            dlg.deleteLater()
        except (RuntimeError, AttributeError):   # 이미 지워진 창 · 검사의 가짜 창(deleteLater 없음)
            pass


def run_menu(menu, *args, **kw):
    """`menu.exec(*args)` 를 돌려주고 닫힌 메뉴를 지우게 한다 — 누를 때마다 새로 짓는 팝업 메뉴(261211-154).
    하위 메뉴·`QActionGroup` 은 메뉴를 부모로 만들면 함께 지워진다. 한 번 만들어 다시 쓰는 메뉴(`self.x_menu`)에는 쓰지 않는다."""
    try:
        return menu.exec(*args, **kw)
    finally:
        try:
            menu.deleteLater()
        except (RuntimeError, AttributeError):   # 이미 지워진 메뉴 · 검사의 가짜 메뉴
            pass
