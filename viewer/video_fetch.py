"""클라우드 전용 동영상 내려받기 한 길 (동영상 보기 SOT §4.7, 261211-105).

- 재생기(Qt FFmpeg)에 클라우드 전용 파일을 주면 iCloud 가 그 스레드 안에서 통째로 받고, 그 사이 재생기를 놓으면 메인이 기다려
  '응답 없음' 이 된다(실측 §4.7). 그래서 재생·전체 화면·라이브·편집은 먼저 `ensure_local` 로 받는다 — 확인 → 배경 일(진행·취소).
- 읽기는 일 스레드의 자식 데몬 스레드(1 MB씩 끝까지). iCloud 는 첫 읽기에서 다 받을 때까지 막히므로 일 스레드는
  `POLL_S` 마다 진행(디스크에 받은 크기 · 읽은 바이트)과 취소만 본다. 취소면 막힌 읽기를 `CancelSynchronousIo` 로 끊는다.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from viewer import video_io
from viewer.i18n import tr

CHUNK = 1 << 20           # 읽기 한 번(바이트)
POLL_S = 0.2              # 진행·취소 확인 간격
FETCH_STALL_S = 120       # 받은 크기가 이만큼 그대로면 실패
SCALE = 1000              # 진행 막대 척도(바이트는 신호 int 를 넘을 수 있다)


def on_disk(path) -> int:
    """디스크에 실제로 있는 바이트 — 클라우드 전용 자리표시는 0, 받는 동안 는다(Windows `GetCompressedFileSizeW`)."""
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.GetCompressedFileSizeW.restype = ctypes.c_ulong
            hi = ctypes.c_ulong(0)
            lo = k32.GetCompressedFileSizeW(str(path), ctypes.byref(hi))
            if lo == 0xFFFFFFFF and ctypes.GetLastError() != 0:
                return 0
            return (hi.value << 32) | lo
        except Exception:
            return 0
    try:
        return int(getattr(os.stat(str(path)), "st_blocks", 0)) * 512
    except OSError:
        return 0


def _cancel_io(tid) -> None:
    """읽기 스레드의 막힌 동기 입출력을 끊는다(Windows) — 실패해도 그 스레드는 데몬이라 앱을 붙잡지 않는다."""
    if os.name != "nt" or not tid:
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenThread(0x0001, False, int(tid))      # THREAD_TERMINATE — CancelSynchronousIo 가 요구
        if h:
            try:
                k32.CancelSynchronousIo(h)
            finally:
                k32.CloseHandle(h)
    except Exception:
        pass


def _mb(n) -> str:
    return "%.0f MB" % (n / 1e6) if n >= 10e6 else "%.1f MB" % (n / 1e6)


def _read_all(path, st) -> None:
    st["tid"] = threading.get_native_id()
    try:
        with open(str(path), "rb", buffering=0) as f:
            while not st["stop"]:
                b = f.read(CHUNK)
                if not b:
                    break
                st["read"] += len(b)
    except OSError as e:
        st["err"] = e
    st["done"] = True


def fetch(paths, progress) -> bool:
    """배경 일(`_run_merge_job`) — 클라우드 전용 동영상들을 끝까지 읽어 받는다. 취소면 `MergeCancelled`, 실패면 OSError."""
    from viewer.twoup import MergeCancelled
    paths = [str(p) for p in paths]
    sizes = [max(1, os.stat(p).st_size) for p in paths]
    total = sum(sizes)
    base = 0
    for i, (p, size) in enumerate(zip(paths, sizes)):
        st = {"read": 0, "done": False, "err": None, "tid": None, "stop": False}
        th = threading.Thread(target=_read_all, args=(p, st), daemon=True, name="polyvid-fetch")
        th.start()
        last, last_t = -1, time.monotonic()
        while True:
            th.join(POLL_S)
            got = min(size, max(st["read"], on_disk(p)))
            now = time.monotonic()
            if got != last:
                last, last_t = got, now
            lbl = tr("내려받는 중 {name} — {a} / {b}").format(name=Path(p).name, a=_mb(got), b=_mb(size))
            if len(paths) > 1:
                lbl += "  (%d/%d)" % (i + 1, len(paths))
            if not progress(int(SCALE * (base + got) / total), SCALE, lbl):
                st["stop"] = True
                _cancel_io(st["tid"])
                raise MergeCancelled()
            if st["done"]:
                break
            if now - last_t > FETCH_STALL_S:
                st["stop"] = True
                _cancel_io(st["tid"])
                raise OSError(tr("내려받기가 {n}초 동안 멈췄습니다 — 인터넷 연결·iCloud 를 확인하세요.").format(n=FETCH_STALL_S))
        if st["err"] is not None:
            raise st["err"]
        video_io.mark_fetched(p)
        base += size
    progress(SCALE, SCALE, tr("완료"))
    return True


def ensure_local(mw, paths, what: str = "", parent=None) -> bool:
    """§4.7 재생·편집 앞 — 클라우드 전용인 것이 있으면 '내려받을까요?' → 배경 내려받기(진행·취소). 모두 로컬이면 True.
    메인에서 부른다. 사용자가 닫거나 취소·실패면 False(재생기·ffmpeg 에 클라우드 전용 파일을 주지 않는다)."""
    from PyQt6.QtWidgets import QMessageBox
    from viewer import modal_util
    if isinstance(paths, (str, Path)):
        paths = [paths]
    todo = [str(p) for p in paths if p and video_io.is_cloud(p)]
    if not todo:
        return True
    try:
        size = sum(os.stat(p).st_size for p in todo)
    except OSError:
        size = 0
    vids = all(video_io.is_video(p) for p in todo)       # 261211-106(발표 SOT §6.10): 링크 사진도 이 한 길 — 사진이 섞이면 '파일'
    title = tr("클라우드에만 있는 동영상") if vids else tr("클라우드에만 있는 파일")
    head = Path(todo[0]).name if len(todo) == 1 else (tr("동영상 {n}개") if vids else tr("파일 {n}개")).format(n=len(todo))
    msg = (head + "\n\n" + (tr("이 PC 에 아직 받지 않은 동영상입니다({size}).") if vids
                            else tr("이 PC 에 아직 받지 않은 파일입니다({size}).")).format(size=_mb(size))
           + ("\n" + tr("‘{what}’ 전에 먼저 내려받아야 합니다.").format(what=what) if what else "")
           + "\n\n" + tr("지금 내려받을까요? 받는 동안 진행이 보이고 취소할 수 있습니다."))
    box = QMessageBox(QMessageBox.Icon.Question, title, msg, parent=parent or mw)
    box.setObjectName("videoFetchAsk")
    b_go = box.addButton(tr("내려받기"), QMessageBox.ButtonRole.AcceptRole)
    b_no = box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(b_go)
    box.setEscapeButton(b_no)
    modal_util.run_modal(box)
    if box.clickedButton() is not b_go:
        return False
    res = mw._run_merge_job(lambda progress: fetch(todo, progress), tr("동영상 내려받기") if vids else tr("파일 내려받기"), counts=False)
    if res.get("busy"):
        return False
    if res.get("cancelled"):
        try:
            mw.status.showMessage(tr("내려받기를 취소했습니다."), 5000)
        except Exception:
            pass
        return False
    if res.get("err") is not None or not res.get("ok", True):
        QMessageBox.warning(parent or mw, title, tr("내려받지 못했습니다: {e}").format(e=res.get("err") or "?"))
        return False
    return not any(video_io.is_cloud(p) for p in todo)
