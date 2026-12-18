"""텍스트 창의 동영상 자막 목록·번역 자막 (동영상 보기 SOT §4.19, 261211-132).

텍스트 창은 쓰는 쪽(텍스트 창 SOT §2.4) — 줄 목록·번역창·보기는 그 창의 틀을 그대로 쓴다.
- `fill` — 본문이 동영상이면 고른 옆 자막(번역 자막을 고르고 있으면 그 원본)의 줄을 텍스트 창에, 시작–끝은 왼쪽 여백에 보기만.
- `on_edit` — 고친 글은 재생 자막에 곧바로, 마지막 글자 뒤 `SAVE_MS` 에 그 자막 파일에(배경 스레드).
- `on_gutter` — 여백(시각)을 누르면 '자막 만들기·관리 창에서 고칩니다 — 열까요?'(261211-171).
- `apply_translation` — '자막으로 적용': 번역창의 번역을 같은 시각으로 `<동영상 이름>.<언어>.srt` 에.
- `on_view` — 텍스트 창 보기(원문만·나란히·번역만)를 보이는 자막 체크(원본 · 원본+번역 · 번역 — 번역 언어는 번역창 방향, 261211-144)로.
"""
from __future__ import annotations

import threading
from pathlib import Path

from viewer.i18n import tr

SAVE_MS = 800


def _state(mw) -> dict:
    st = mw.__dict__.get("_vtext")
    if st is None:
        st = mw.__dict__["_vtext"] = {"video": None, "index": None, "file": None, "cues_id": None,
                                      "line": -1, "dirty": False, "timer": None}
    return st


def _pb(mw):
    mv = getattr(mw, "main_view", None)
    pb = mv.__dict__.get("_polyvid") if mv is not None else None
    return pb if (pb is not None and pb.path) else None


def is_video(mw) -> bool:
    """본문이 사진 모드의 동영상인가."""
    mv = getattr(mw, "main_view", None)
    return bool(mv is not None and getattr(mw, "_photo_mode", False) and getattr(getattr(mv, "_doc", None), "is_video", False))


def source(pb):
    """텍스트 창이 보일 옆 자막 차례 — 고른 옆 파일 가운데 첫째(트랙·끔이면 첫 파일), 번역 자막이면 그 원본. 없으면 None."""
    from viewer import video_subs
    files = pb._side_subs
    if not files:
        return None
    sel = [k for k in pb.subs_files() if 0 <= k < len(files)]
    i = sel[0] if sel else 0
    return video_subs.orig_index(files, pb.path, i)


def _tr_lang(tp) -> str:
    """번역창 방향의 목표 언어('en-ko' → 'ko')."""
    try:
        pair = tp.tr_pane._pick_pair()
    except Exception:
        pair = ""
    return pair.split("-")[-1] if "-" in pair else "ko"


def view_files(key: str, i, j) -> list:
    """텍스트 창 보기 → 보일 옆 자막 체크(261211-144) — 원문만 [원본] · 나란히 [원본, 번역] · 번역만 [번역]. 번역이 없으면 [원본]."""
    if j is None:
        return [i]
    return {"side": [i, j], "only": [j]}.get(key, [i])


def _fmt(ms) -> str:
    from viewer.video_edit import fmt_time
    return fmt_time(int(ms) / 1000.0)


def fill(mw, tp) -> None:
    """텍스트 창 = 이 동영상의 자막 목록(§4.19 의 1)."""
    flush(mw)
    st = _state(mw)
    tp.set_sub_mode(True)
    pb = _pb(mw)
    if pb is None:
        tp.set_gutter(None)
        tp.set_page("", 0, [], tr("동영상의 자막을 읽는 중…"))
        st.update(video=None, index=None, file=None, cues_id=None)
        return
    i = source(pb)
    if i is None:
        msg = (tr("동영상 안에 든 자막은 텍스트 창에 보이지 않습니다 — 옆 자막 파일을 열거나 만드세요.") if pb._tracks()
               else tr("이 동영상에는 자막 파일이 없습니다 — CC 를 눌러 자막을 만드세요."))
        tp.set_gutter(None)
        tp.set_page(str(pb.path), 0, [], msg)
        st.update(video=str(pb.path), index=None, file=None, cues_id=None)
        return
    f, cues = pb._side_subs[i]
    rows = [{"text": c[2], "style": "body", "cue": k} for k, c in enumerate(cues)]
    tp.set_page(str(f), 0, rows, tr("자막 {name} · {n}줄 — 시작·끝 시각은 '자막 만들기·관리' 에서 고칩니다").format(name=Path(str(f)).name, n=len(cues)))
    tp.set_gutter(["%s–%s" % (_fmt(a), _fmt(b)) for a, b, _t in cues],
                  tr("시작–끝 시각(보기만) — 누르면 자막 만들기·관리 창에서 고칠 수 있습니다"))
    st.update(video=str(pb.path), index=i, file=str(f), cues_id=id(cues), line=tp.current_line())


def follow(pb) -> None:
    """본문 재생기의 자막이 바뀌었다(고름·다시 읽음) — 텍스트 창이 이 동영상 자막을 보이고 있고 바뀌었으면 다시 채운다."""
    mw = pb.mw
    tp = getattr(mw, "text_panel", None)
    if tp is None or not tp.sub_mode() or _pb(mw) is not pb:
        return
    try:
        if mw.search_tabs.currentWidget() is not tp:
            return
    except Exception:
        return
    st = _state(mw)
    i = source(pb)
    now = (str(pb.path), i, str(pb._side_subs[i][0]) if i is not None else None, id(pb._side_subs[i][1]) if i is not None else None)
    if now != (st["video"], st["index"], st["file"], st["cues_id"]):
        mw._reload_text_panel()


# ── 고침 ──
def on_edit(mw, line: int, text: str) -> None:
    """텍스트 창에서 자막 글을 고쳤다 — 재생 자막에 곧바로, 잠시 뒤 파일에."""
    st = _state(mw)
    pb = _pb(mw)
    i = st["index"]
    if pb is None or i is None or str(pb.path) != st["video"] or not (0 <= i < len(pb._side_subs)):
        return
    f, cues = pb._side_subs[i]
    if str(f) != st["file"] or not (0 <= line < len(cues)):
        return
    a, b, _t = cues[line]
    new = list(cues)
    new[line] = (a, b, text)
    pb._side_subs[i] = (f, new)
    pb._subs_layer.files = pb._side_subs
    st["cues_id"] = id(new)
    st["dirty"] = True
    pb.subs_refresh_view()
    tmr = st.get("timer")
    if tmr is None:
        from PyQt6.QtCore import QTimer
        tmr = QTimer(mw)
        tmr.setSingleShot(True)
        tmr.setInterval(SAVE_MS)
        tmr.timeout.connect(lambda: flush(mw))
        st["timer"] = tmr
    tmr.start()


_BRIDGE = None


def _bridge():
    """배경 쓰기의 끝을 메인으로(신호는 받는 쪽 스레드로 줄 선다)."""
    global _BRIDGE
    if _BRIDGE is None:
        from PyQt6.QtCore import QObject, pyqtSignal

        class _B(QObject):
            done = pyqtSignal(object, str, str, str)     # mw, 동영상, 쓴 곳, 오류
        _BRIDGE = _B()
        _BRIDGE.done.connect(_saved)
    return _BRIDGE


def flush(mw) -> None:
    """남은 고침을 그 자막 파일에(배경 — `~` 임시 → `os.replace`). `.srt` 가 아니면 같은 이름 `.srt`(§4.17)."""
    st = _state(mw)
    tmr = st.get("timer")
    if tmr is not None:
        tmr.stop()
    if not st.get("dirty"):
        return
    st["dirty"] = False
    pb = _pb(mw)
    i = st["index"]
    if pb is None or i is None or str(pb.path) != st["video"] or not (0 <= i < len(pb._side_subs)):
        return
    f, cues = pb._side_subs[i]
    from viewer import video_subedit
    video = str(pb.path)
    dst = video_subedit.save_target(video, f)
    keep = [(a, b, t) for a, b, t in video_subedit.norm(cues) if t.strip()]
    br = _bridge()

    def work():
        err = ""
        try:
            from viewer import video_asr
            video_asr.write_srt(keep, dst)
        except Exception as e:                    # noqa: BLE001
            err = str(e) or type(e).__name__
        br.done.emit(mw, video, str(dst), err)
    th = threading.Thread(target=work, name="polyvid-text-save", daemon=True)
    st["thread"] = th
    th.start()


def wait(mw, timeout: float = 5.0) -> None:
    """쓰는 중이면 끝날 때까지 — **검사 전용**(261211-145 C7: 앱 길에서는 메인을 세우지 않게 `after_saved` 로 미룬다)."""
    th = _state(mw).get("thread")
    if th is not None:
        th.join(timeout)


def busy(mw) -> bool:
    th = _state(mw).get("thread")
    return bool(th is not None and th.is_alive())


def after_saved(mw, fn, _left: int = 200) -> None:
    """남은 배경 쓰기가 끝난 뒤 `fn()` — 기다리지 않고 50ms 뒤 다시 본다(최대 10초, 그 뒤엔 그냥 부른다)."""
    if busy(mw) and _left > 0:
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(50, lambda: after_saved(mw, fn, _left - 1))
        return
    fn()


def _saved(mw, video, dst, err) -> None:
    if err:
        mw.status.showMessage(tr("자막을 저장하지 못했습니다: {e}").format(e=err), 8000)
        return
    st = _state(mw)
    from viewer.pathutil import norm_key
    if st.get("file") and norm_key(dst) != norm_key(st["file"]):      # .smi 등을 고쳤다 — 같은 이름 .srt 가 생겼으니 그것을 고른다
        from viewer import video_edit
        video_edit._subs_refresh(mw, video, dst)
    mw.status.showMessage(tr("자막을 고쳤습니다: {name}").format(name=Path(dst).name), 4000)


def on_cursor(mw, tp) -> None:
    """텍스트 창에서 다른 줄로 — 본문 재생 자리를 그 자막 시작으로."""
    if not tp.sub_mode():
        return
    st = _state(mw)
    k = tp.current_line()
    if k == st.get("line"):
        return
    st["line"] = k
    pb = _pb(mw)
    i = st["index"]
    if pb is None or i is None or not (0 <= i < len(pb._side_subs)):
        return
    cues = pb._side_subs[i][1]
    if 0 <= k < len(cues):
        pb._seek_to(cues[k][0])


def on_gutter(mw, line: int) -> bool:
    """여백(시각)을 눌렀다 — 시각은 자막 만들기·관리 창(④ 나누기·적용)에서. 열면 True."""
    from PyQt6.QtWidgets import QMessageBox
    from viewer import modal_util
    box = QMessageBox(QMessageBox.Icon.Information, tr("자막 시각"),
                      tr("시작·끝 시각은 텍스트 창에서 고치지 않습니다 — 자막 만들기·관리 창에서 고칩니다. 열까요?"), parent=mw)
    box.setObjectName("polyvidTextTimeAsk")
    yes = box.addButton(tr("자막 만들기·관리 열기"), QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(yes)
    modal_util.run_modal(box)
    if box.clickedButton() is not yes:
        return False
    flush(mw)
    pb = _pb(mw)
    i = _state(mw)["index"]
    if pb is None or i is None:
        return False

    def go():                                    # 261211-145 C7: 남은 쓰기를 메인에서 기다리지 않는다(종전 th.join(5.0))
        if _pb(mw) is not pb or not pb.path:
            return
        if not pb.subs_files()[:1] == [i]:       # 편집 창은 고른 첫째 자막 — 이 자막이 첫째가 아니면 이것만(261211-144)
            pb.subs_choose(("file", i))
        from viewer import video_subedit
        pb.sub_edit_end(False)
        video_subedit.ui_edit(mw, pb, row=line)
    after_saved(mw, go)
    return True


# ── 번역 자막 ──
def tr_target(video, lang: str) -> Path:
    v = Path(str(video))
    return v.with_name("%s.%s.srt" % (v.stem, lang))


def apply_translation(mw, ask: bool = True):
    """'자막으로 적용'(§4.19 의 2) — 번역창의 번역을 같은 시각으로 `<동영상 이름>.<언어>.srt` 에. 쓴 경로 또는 None."""
    from PyQt6.QtWidgets import QMessageBox
    tp = mw.text_panel
    st = _state(mw)
    pb = _pb(mw)
    i = st["index"]
    if pb is None or i is None or not (0 <= i < len(pb._side_subs)) or not tp.translate_enabled():
        return None
    flush(mw)                                    # 원본 쓰기는 배경 — 여기서는 메모리의 줄만 쓴다(261211-145 C7: 기다리지 않음)
    f, cues = pb._side_subs[i]
    # 261211-137: '덜 됨' 은 번역창이 아직 채우는 줄(…)로만 가린다 — 번역 모델이 빈 글을 돌려준 줄('Shh.'·'Yep' 등,
    #   번역창에는 빈 줄로 보여 다 된 것처럼 보인다)은 끝난 줄이다. 그런 줄은 원문을 그대로 쓴다(빈 자막을 만들지 않게).
    from viewer.widgets.translate_pane import PENDING
    outs = [tp.tr_pane.text_of(k) for k in range(len(cues))]
    left = sum(1 for c, o in zip(cues, outs) if c[2].strip() and o == PENDING)
    if left:
        mw.status.showMessage(tr("번역이 아직 끝나지 않았습니다({n}줄 남음) — 번역창이 다 채워진 뒤 다시 누르세요.").format(n=left), 6000)
        return None
    kept = {k for k, (c, o) in enumerate(zip(cues, outs)) if c[2].strip() and not (o or "").strip()}   # 261211-145 C15: 집합(줄마다 찾음)
    outs = [c[2] if k in kept else o for k, (c, o) in enumerate(zip(cues, outs))]
    pair = tp.tr_pane._pick_pair()
    lang = pair.split("-")[-1] if "-" in pair else "ko"
    dst = tr_target(pb.path, lang)
    from viewer.pathutil import norm_key
    if norm_key(str(dst)) == norm_key(str(f)):
        mw.status.showMessage(tr("원본 자막과 같은 이름이라 쓰지 않습니다: {name}").format(name=dst.name), 6000)
        return None
    if ask and dst.exists():
        box = QMessageBox(QMessageBox.Icon.Question, tr("자막으로 적용"),
                          tr("번역 자막이 이미 있습니다. 덮어쓸까요?\n{name}").format(name=dst.name), parent=mw)
        box.setObjectName("polyvidTextTrOverwrite")
        yes = box.addButton(tr("덮어쓰기"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        from viewer import modal_util
        modal_util.run_modal(box)
        if box.clickedButton() is not yes:
            return None
    from viewer import video_subedit
    new = [(a, b, o.strip()) for (a, b, _t), o in zip(cues, outs) if (o or "").strip()]
    r, val = video_subedit.save(mw, new, dst, tr("자막으로 적용"))
    if r != "ok":
        if r == "err":
            QMessageBox.warning(mw, tr("자막으로 적용"), tr("저장하지 못했습니다: {e}").format(e=val))
        return None
    orig = str(f)
    pb._subs_load()
    i2 = next((k for k, (g, _c) in enumerate(pb._side_subs) if norm_key(str(g)) == norm_key(orig)), 0)   # 텍스트 창은 원본 그대로
    j2 = next((k for k, (g, _c) in enumerate(pb._side_subs) if norm_key(str(g)) == norm_key(str(dst))), None)
    pb.subs_set(files=view_files(tp.view_key(), i2, j2))     # 261211-144: 보기대로 체크(나란히면 둘)
    try:
        mw.bookmark_tree._sync_after_transfer(Path(str(dst)).parent)
    except Exception:
        pass
    if kept:
        mw.status.showMessage(tr("번역 자막을 저장했습니다: {name} — 번역이 비어 원문 그대로 둔 줄 {n}").format(name=dst.name, n=len(kept)), 8000)
    else:
        mw.status.showMessage(tr("번역 자막을 저장했습니다: {name}").format(name=dst.name), 6000)
    return dst


def on_view(mw, key: str) -> None:
    """텍스트 창 보기가 바뀌었다 — 자막 목록을 보이는 중이고 번역창 언어의 번역 자막(`<이름>.<언어>.srt`)이 있으면
    보이는 자막 체크를 따라 바꾼다(§4.19 의 3, 261211-144 — 종전 '원본·번역·함께' 값 대신 체크; 언어는 ko 고정이 아니라 번역창 방향)."""
    tp = getattr(mw, "text_panel", None)
    pb = _pb(mw)
    if tp is None or pb is None or not tp.sub_mode():
        return
    from viewer import video_subs
    i = source(pb)
    j = video_subs.index_of_tag(pb._side_subs, pb.path, _tr_lang(tp))
    if i is None or j is None or j == i:
        return
    pb.subs_set(files=view_files(key, i, j))
