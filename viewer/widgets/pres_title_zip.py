# -*- coding: utf-8 -*-
"""타이틀 메뉴 `다른 컴퓨터로 ▸`(발표 SOT §6.11, 261211-194) — USB·폴더에 zip 저장 · 이메일로 보내기 · zip 불러오기.

담기 전에 파일 수·크기와 목록을 보여 주고 확인을 받는다. 메일은 보내지 않는다 — zip 을 만들어 폴더와 기본 메일 앱의 쓰기 창만 연다."""
from __future__ import annotations

import os
from urllib.parse import quote

from PyQt6.QtCore import QLocale, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from viewer import title_styles as TS, title_zip as TZ
from viewer.i18n import tr
from viewer.modal_util import run_modal

MAIL_DIR = "_zip"                                              # 저장 폴더 아래 — 메일로 보낼 zip 을 두는 자리(같은 이름은 새로 쓴다)


DETAIL_MAX = 2000                                              # '자세히' 목록의 줄 수


def size_text(n: int) -> str:
    return QLocale().formattedDataSize(int(n), 1, QLocale.DataSizeFormat.DataSizeTraditionalFormat)


def _warn(ctl, text: str) -> None:
    QMessageBox.warning(ctl.pres, tr("타이틀"), text)


def _run(ctl, text: str, fn):
    from viewer.widgets.pres_title import run_job
    return run_job(ctl.pres, text, fn, tr("타이틀"))


def _detail(pl) -> str:
    """'자세히' — 담지 않는 파일을 먼저, 잘리면 '외 N개'(261211-203)."""
    out, room = [], DETAIL_MAX
    for head, names in ((tr("담지 않는 파일"), [n for n, _w in pl["skipped"]]), (tr("담는 파일"), [a.split("/", 1)[1] for _s, a, _n in pl["files"]])):
        if not names:
            continue
        take = names[:room]
        room -= len(take)
        out += ([""] if out else []) + [head] + ["  " + n for n in take]
        if len(take) < len(names):
            out.append("  " + tr("외 {n}개").format(n=len(names) - len(take)))
    return "\n".join(out)


def _too_big(st, pl) -> str:
    """불러올 때의 상한을 넘으면 알릴 글, 아니면 빈 글."""
    w = TZ.over_limit(st, pl)
    if w is None:
        return ""
    if w == "files":
        text = tr("파일이 너무 많아 zip 으로 묶지 않습니다: {n}개 (최대 {max}개)").format(n=len(pl["files"]), max=TZ.MAX_FILES - 2)
    elif w == "bytes":
        text = tr("너무 커서 zip 으로 묶지 않습니다: {size} (최대 {max})").format(size=size_text(pl["bytes"]), max=size_text(TZ.MAX_BYTES))
    else:
        return tr("zip 이 너무 큽니다.")
    return text + ("\n" + tr("타이틀 관리에서 세미나 폴더를 더 작은 폴더로 정하세요.") if pl["seminar"] else "")


def _plan(ctl, st):
    """담을 것을 배경에서 세고 확인을 받는다 — 그만두면 None."""
    pl, err = _run(ctl, tr("담을 파일을 세는 중"), lambda pr, c: TZ.plan(st, pr, c))
    if pl is None:
        if not isinstance(err, TS.Cancelled):
            _warn(ctl, tr("저장하지 못했습니다: {error}").format(error=err))
        return None
    big = _too_big(st, pl)
    if big:
        _warn(ctl, big)
        return None
    lines = [tr("타이틀 자료: {n}개").format(n=pl["style"])]
    if pl["missing"]:
        lines.append(tr("세미나 폴더를 찾을 수 없어 담지 않습니다: {path}").format(path=st.seminar()))
    elif pl["seminar"] is not None:
        lines.append(tr("세미나 폴더의 파일: {n}개 ({path})").format(n=pl["seminar"], path=st.seminar()))
    lines.append(tr("전체 크기: {size}").format(size=size_text(pl["bytes"])))
    if pl["skipped"]:
        lines.append(tr("담지 않는 파일: {n}개 — 숨긴 파일, 문서·사진·동영상이 아닌 파일, 클라우드에만 있는 파일, 이름이 너무 길거나 쓸 수 없는 파일").format(n=len(pl["skipped"])))
    box = QMessageBox(QMessageBox.Icon.Question, tr("zip 으로 묶기"), tr("'{name}' 타이틀을 zip 으로 묶을까요?").format(name=st.name), parent=ctl.pres)
    box.setObjectName("title_zip_confirm")
    box.setInformativeText("\n".join(lines))
    box.setDetailedText(_detail(pl))
    yes = box.addButton(tr("묶기"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(yes)
    run_modal(box)
    return pl if box.clickedButton() is yes else None


def _write(ctl, st, pl, dst) -> int | None:
    n, err = _run(ctl, tr("zip 으로 묶는 중"), lambda pr, c: TZ.export_zip(st, pl, dst, pr, c))
    if err is not None:
        if not isinstance(err, TS.Cancelled):
            _warn(ctl, tr("저장하지 못했습니다: {error}").format(error=err))
        return None
    return n


def _reveal(path) -> None:
    from viewer.notes.related import reveal
    reveal(path)


def save_zip(ctl) -> None:
    """USB·폴더에 저장 — 꽂힌 이동식 드라이브가 있으면 거기서부터 고른다."""
    st = ctl.style()
    pl = _plan(ctl, st) if st is not None else None
    if pl is None:
        return
    usb, _e = _run(ctl, tr("드라이브를 찾는 중"), lambda _p, _c: TZ.removable_drives())
    start = usb[0] if usb else ctl.mw._dialog_start_dir()
    dst, _f = QFileDialog.getSaveFileName(ctl.pres, tr("USB·폴더에 저장"), os.path.join(str(start), st.name + ".zip"), "ZIP (*.zip)")
    if not dst:
        return
    dst = dst if dst.lower().endswith(".zip") else dst + ".zip"
    n = _write(ctl, st, pl, dst)
    if n is None:
        return
    box = QMessageBox(QMessageBox.Icon.Information, tr("타이틀"), tr("저장했습니다: {path} ({size})").format(path=dst, size=size_text(n)), parent=ctl.pres)
    box.setInformativeText(tr("다른 컴퓨터에서 타이틀 ▾ 의 '다른 컴퓨터로' → 'zip 불러오기' 로 엽니다."))
    op = box.addButton(tr("폴더 열기"), QMessageBox.ButtonRole.ActionRole)
    box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
    run_modal(box)
    if box.clickedButton() is op:
        _reveal(dst)


def mail_zip(ctl) -> None:
    """이메일로 보내기 — zip 을 만들고 폴더와 메일 쓰기 창을 연다. 첨부와 보내기는 사용자가 한다."""
    st = ctl.style()
    pl = _plan(ctl, st) if st is not None else None
    if pl is None:
        return
    d = ctl.root() / MAIL_DIR
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        _warn(ctl, tr("저장하지 못했습니다: {error}").format(error=e))
        return
    dst = d / (st.name + ".zip")
    n = _write(ctl, st, pl, dst)
    if n is None:
        return
    box = QMessageBox(QMessageBox.Icon.Information, tr("이메일로 보내기"), tr("zip 을 만들었습니다: {name} ({size})").format(name=dst.name, size=size_text(n)), parent=ctl.pres)
    big = n > TZ.MAIL_LIMIT
    box.setInformativeText((tr("20MB 가 넘어 첨부가 거절될 수 있습니다. 클라우드 드라이브에 올려 링크로 보내거나 USB 로 옮기세요.") + "\n\n" if big else "")
                           + tr("메일 쓰기 창과 zip 이 있는 폴더를 엽니다. 폴더의 zip 을 메일로 끌어 넣고 보내세요."))
    go = box.addButton(tr("메일 쓰기 창 열기"), QMessageBox.ButtonRole.AcceptRole)
    op = box.addButton(tr("폴더만 열기"), QMessageBox.ButtonRole.ActionRole)
    box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(op if big else go)
    run_modal(box)
    c = box.clickedButton()
    if c is go or c is op:
        _reveal(dst)
    if c is go and not QDesktopServices.openUrl(QUrl("mailto:?subject=" + quote(st.name, safe=""))):
        _warn(ctl, tr("메일 쓰기 창을 열지 못했습니다. 쓰는 메일에서 폴더의 zip 을 첨부하세요."))


def load_zip(ctl) -> None:
    """zip 불러오기 — 확인하고 저장 폴더에 푼 뒤 그 스타일을 고른다."""
    usb, _e = _run(ctl, tr("드라이브를 찾는 중"), lambda _p, _c: TZ.removable_drives())
    src, _f = QFileDialog.getOpenFileName(ctl.pres, tr("zip 불러오기"), usb[0] if usb else ctl.mw._dialog_start_dir(), "ZIP (*.zip)")
    if not src:
        return
    info, err = _run(ctl, tr("zip 을 읽는 중"), lambda _p, _c: TZ.check_zip(src))
    if info is None:
        _refused(ctl, err)
        return
    root, name = ctl.root(), info["name"]
    text = [tr("타이틀 자료: {n}개").format(n=len(info["files"]) - info["seminar"])]
    if info["seminar"]:
        text.append(tr("세미나 파일: {n}개 — '{name}' 폴더에 풉니다").format(n=info["seminar"], name=name + TZ.SEMINAR_SUFFIX))
    text.append(tr("전체 크기: {size}").format(size=size_text(info["bytes"])))
    if info["skipped"]:
        text.append(tr("풀지 않는 파일: {n}개 — 문서·사진·동영상이 아닙니다").format(n=info["skipped"]))
    text.append(tr("저장 폴더: {path}").format(path=root))
    box = QMessageBox(QMessageBox.Icon.Question, tr("zip 불러오기"), tr("'{name}' 타이틀을 불러올까요?").format(name=name), parent=ctl.pres)
    box.setObjectName("title_zip_load")
    new, rep = TZ.free_dir(root, name), None
    if TS.load(root / name) is not None:
        text.append(tr("같은 이름의 스타일이 있습니다. 바꾸면 있던 스타일은 휴지통으로 갑니다."))
        ok = box.addButton(tr("'{name}' 로 불러오기").format(name=new), QMessageBox.ButtonRole.AcceptRole)
        rep = box.addButton(tr("바꾸기"), QMessageBox.ButtonRole.DestructiveRole)
    else:
        ok = box.addButton(tr("불러오기"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(ok)
    box.setInformativeText("\n".join(text))
    run_modal(box)
    c = box.clickedButton()
    if c is not ok and (rep is None or c is not rep):
        return
    replace = c is rep
    st, err = _run(ctl, tr("푸는 중"), lambda pr, cc: TZ.import_zip(src, root, name if replace else new, replace, pr, cc))
    if st is None:
        _refused(ctl, err)
        return
    ctl.pick(st.name)
    box = QMessageBox(QMessageBox.Icon.Information, tr("타이틀"), tr("'{name}' 타이틀을 불러왔습니다.").format(name=st.name), parent=ctl.pres)
    go = box.addButton(tr("바로 띄우기"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
    run_modal(box)
    if box.clickedButton() is go:
        QTimer.singleShot(0, ctl.show_title)


def _refused(ctl, err) -> None:
    if isinstance(err, TS.Cancelled):
        return
    if isinstance(err, TZ.ZipRefused):
        text = {"bad": tr("타이틀 zip 이 아니거나 손상되었습니다."), "newer": tr("더 새 버전에서 만든 zip 입니다. PolyPinax 를 업데이트하세요."),
                "big": tr("zip 이 너무 큽니다."), "space": tr("저장 폴더가 있는 드라이브에 빈 자리가 모자랍니다.")}[err.what]
    else:
        text = tr("불러오지 못했습니다: {error}").format(error=err)
    _warn(ctl, text)


def _once(ctl, fn) -> None:
    if ctl.mw.__dict__.get("_title_zip_busy"):                 # 진행 창이 뜨기 전 0.3초에 또 누름
        return
    ctl.mw.__dict__["_title_zip_busy"] = True
    try:
        fn(ctl)
    finally:
        ctl.mw.__dict__["_title_zip_busy"] = False


def fill(menu, ctl, st) -> None:
    """`다른 컴퓨터로 ▸` 항목 — 스타일이 없으면 불러오기만."""
    for text, name, fn, on in ((tr("USB·폴더에 저장"), "title_zip_save", save_zip, st), (tr("이메일로 보내기"), "title_zip_mail", mail_zip, st),
                               (tr("zip 불러오기"), "title_zip_load", load_zip, True)):
        a = menu.addAction(text)
        a.setObjectName(name)
        a.setEnabled(bool(on))
        a.triggered.connect(lambda _=False, fn=fn: QTimer.singleShot(0, lambda: _once(ctl, fn)))
