# -*- coding: utf-8 -*-
"""261210-2(책갈피창·저장 SOT §4.7.31): 책갈피창에서 고른 **여러** PDF 의 모든 쪽을 돌려 바로 저장한다.

본문 툴바 회전 단추·`Ctrl+[`·`Ctrl+]` 가 책갈피창 포커스에서 파일을 둘 이상 골랐을 때 `key_actions.rotate` 가 부른다.
저장 전 회전(`page_meta` `rotation`)은 본문에 연 파일 하나에만 걸려 여러 파일을 담을 수 없다 — 그래서 사용자 결정(Q2,
2026-12-10) *"단추를 누르면 회전 후 바로 저장된다고 주의를 하고, 확인하면 진행하도록 해"* 대로 확인 창 뒤 바로 저장한다.

확인 → 건너뛸 파일 거르기(저장 안 한 편집·저장 전 회전·암호) → 배경(`_run_merge_job`)으로 파일마다 임시 PDF →
원본 놓기는 `MainWindow._finalize_save` 한 길(서명 가드·다른 창·첫 원본 백업) → 다른 뷰어용 사본 → 책갈피창·본문 다시.
`rotate_pdf` 는 Qt 를 쓰지 않는다(배경·검사에서 그대로 부른다).
"""
from __future__ import annotations

import os
from pathlib import Path

from viewer.i18n import tr


def dir_label(delta: int) -> str:
    d = int(delta) % 360
    return {90: tr("오른쪽 90°"), 270: tr("왼쪽 90°"), 180: tr("180°")}.get(d, "%d°" % d)


def rotate_pdf(src, out, delta: int) -> int:
    """`src` 의 모든 쪽 `/Rotate` 에 `delta` 를 더해 `out` 으로 쓴다. 돌린 쪽 수. 암호 PDF 는 ValueError."""
    import fitz
    from viewer import page_rotate
    doc = fitz.open(str(src))
    try:
        if doc.needs_pass:
            raise ValueError("encrypted")
        for pg in doc:
            page_rotate.rotate_page(pg, int(delta))
        n = doc.page_count
        doc.save(str(out), garbage=1, deflate=True)
        return n
    finally:
        doc.close()


SKIP_LIST_MAX = 15            # 끝 안내 창에 이름을 늘어놓는 수


def _reader(mw, f):
    """[아래로] 로 내린 일 가운데 `f` 를 읽는 일의 제목(없으면 None) — 저장 한 길의 거절과 같은 판정."""
    try:
        return mw._lowered_reader(f)
    except Exception:
        return None


def _reading(who) -> str:
    return tr("'{title}' 이 읽는 중").format(title=who)


def _confirm(mw, n: int, delta: int) -> bool:
    from PyQt6.QtWidgets import QMessageBox
    from viewer.modal_util import run_modal
    box = QMessageBox(QMessageBox.Icon.Warning, tr("회전"),
                      tr("고른 PDF {n}개의 모든 쪽을 {dir} 돌린 뒤 바로 파일에 저장합니다.").format(n=n, dir=dir_label(delta)),
                      parent=mw)
    box.setInformativeText(tr("[저장] 을 따로 누르지 않아도 원본 파일이 바뀝니다. 처음 덮어쓰는 파일은 원본 백업이 남아 "
                              "'원본으로 되돌리기' 로 돌아갈 수 있습니다."))
    b_ok = box.addButton(tr("회전 후 저장"), QMessageBox.ButtonRole.AcceptRole)
    b_no = box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(b_no)                     # Enter 로 바로 저장되지 않게
    run_modal(box)
    return box.clickedButton() is b_ok


def run(mw, paths, delta: int) -> list:
    """저장한 파일 경로 목록(그만두면 [])."""
    from PyQt6.QtWidgets import QMessageBox
    from viewer import page_rotate
    files = [str(p) for p in paths if str(p).lower().endswith(".pdf") and Path(str(p)).is_file()]
    if not files or int(delta) % 360 == 0:
        return []
    if not _confirm(mw, len(files), delta):
        return []
    title = tr("회전")
    skipped, todo = [], []
    for f in files:
        try:
            dirty = bool((mw._on_instance_request("query", f) or {}).get("dirty"))
        except Exception:
            dirty = False
        who = _reader(mw, f)
        if dirty or page_rotate.has_pending(f):
            skipped.append((f, tr("저장하지 않은 편집")))
        elif who:
            skipped.append((f, _reading(who)))
        else:
            todo.append(f)
    made = {}

    def _job(progress):
        for k, f in enumerate(todo):
            progress(k, len(todo), tr("회전 중: {name}").format(name=Path(f).name))
            src = Path(f)
            out = src.with_name("~" + src.stem + ".rotate-tmp.pdf")
            try:
                rotate_pdf(src, out, delta)
                made[f] = str(out)
            except ValueError:
                skipped.append((f, tr("암호 PDF")))
                try:
                    out.unlink(missing_ok=True)
                except Exception:
                    pass
        progress(len(todo), len(todo), tr("완료"))
    res = mw._run_merge_job(_job, title, cancellable=False) if todo else {"ok": True}
    if not res.get("ok"):
        for t in made.values():
            try:
                os.remove(t)
            except Exception:
                pass
        QMessageBox.warning(mw, title, res.get("err") or tr("알 수 없는 오류"))
        return []
    from viewer.file_overwrite import SaveCancelled
    cur = mw.main_view.current_file() if mw.main_view else None
    done = []
    for f in todo:
        tmp = made.get(f)
        if not tmp:
            continue
        who = _reader(mw, f)          # 261211-10: 돌리는 사이 내린 일이 읽기 시작했으면 — `_finalize_save` 의 파일마다 안내 창 대신 모아서
        if who:
            try:
                os.remove(tmp)
            except Exception:
                pass
            skipped.append((f, _reading(who)))
            continue
        try:
            final = str(mw._finalize_save(f, tmp, False, carry=False))   # 원본 덮어쓰기는 이 한 길(서명 가드·다른 창·첫 백업)
        except Exception as e:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
            skipped.append((f, str(e) if isinstance(e, SaveCancelled) else tr("저장 실패")))
            continue
        done.append(final)
        try:
            mw._mirror_to_pdf(final, reopen=False)
        except Exception:
            pass
        try:
            mw.bookmark_tree.add_or_refresh_file(final, after=f)
        except Exception:
            pass
    reopen = next((d for d in done if cur and os.path.normcase(d) == os.path.normcase(str(cur))), None)
    if reopen:
        try:
            mw._open_saved_file(reopen)                  # `_finalize_save` 가 기억한 그 쪽으로
        except Exception:
            pass
    elif done and cur:                                   # 261211-246: 본문 파일은 돌리지 않았다 — 저장이 닫은 본문을 그대로 다시
        for b in mw._bm_trees():
            b._pending_nav = None
        mw._reopen_closed_panes()
    msg = tr("{n}개 파일을 {dir} 돌려 저장했습니다.").format(n=len(done), dir=dir_label(delta))
    if skipped:
        # 261211-10(점검 261211-7 K5): 건너뛴 파일은 모아 끝에 한 번만 — 파일마다 창을 띄우지 않는다
        msg += " " + tr("건너뜀 {k}개: {names}").format(
            k=len(skipped), names=", ".join("%s(%s)" % (Path(f).name, why) for f, why in skipped[:5]))
        lines = ["• %s — %s" % (Path(f).name, why) for f, why in skipped[:SKIP_LIST_MAX]]
        if len(skipped) > SKIP_LIST_MAX:
            lines.append(tr("… 외 {k}개").format(k=len(skipped) - SKIP_LIST_MAX))
        QMessageBox.information(mw, title, tr("{n}개 파일을 {dir} 돌려 저장했습니다.").format(n=len(done), dir=dir_label(delta))
                                + "\n\n" + tr("건너뛴 파일 {k}개:").format(k=len(skipped)) + "\n" + "\n".join(lines))
    mw.status.showMessage(msg, 8000)
    return done
