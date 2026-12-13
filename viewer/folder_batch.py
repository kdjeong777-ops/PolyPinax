# -*- coding: utf-8 -*-
"""폴더 일괄 작업의 공용 틀 (응답성 SOT §4.10, 261202-6 사용자 결정 '공용 틀 하나·분담').

폴더 안 파일을 하나씩 처리하는 일(폴더 변환 — 형식 변환 SOT §2.5, 폴더 OCR)은 이 틀 하나로 돈다.
기능은 '파일 하나 처리'(`do_one`)만 주고, 찾기·진행 창·취소·끝 집계·남은 목록·절전 막기는 여기서 맡는다.

- `find_files(root, exts, subfolders, cancelled)` — 배경에서만 부른다(`run_queue(root=…)` 가 작업 스레드에서 부른다).
- `run_queue(mw, do_one, *, title, files=None, root=None, …)` — 실행은 `mw._run_merge_job` 하나(진행 창·[취소]·겹침 거절).
  `do_one(path, progress, cancelled) -> (상태, 까닭, 결과)`, 상태는 "ok"·"skip"·"fail".
- `keep_awake()` — with 문맥 관리자, 처리 동안 시스템 절전만 막는다(예외·중단에도 풀린다).
- `pending(mw, key)`·`clear(mw, key)` — 중단 때 남긴 목록(설정 폴더의 `folder_batch.json`, 261204-2 — 옛 `settings.json` 키는 옮긴다).
- `idle_only`(쉴 때 실행, 261202-4) — 파일마다 시작 전에 마지막 입력 뒤 `IDLE_START_MIN` 분을 기다린다(응답성 SOT §4.10).
"""
from __future__ import annotations

import contextlib
import os
from collections import deque
import sys
import time
from pathlib import Path

from viewer.i18n import tr

OK, SKIP, FAIL = "ok", "skip", "fail"
STATE_SAVE_S = 20.0          # 남은 목록을 쓰는 간격의 하한(§4.8 — 파일마다 쓰지 않는다)
STATE_FILE = "folder_batch.json"   # 남은 목록 — 설정 폴더에 따로(261204-2, settings.json 에 두면 설정 저장마다 함께 직렬화)
STATE_KEEP_DAYS = 30         # 이만큼 지난 남은 목록은 읽을 때 버린다(`"at"`)
SUMMARY_LIST = 10            # 끝 글에 적는 실패 줄 수
IDLE_START_MIN = 5           # 쉴 때 실행(§4.10 `idle_only`, 261202-4) — 마지막 입력 뒤 이만큼(분) 지나면 다음 파일을 시작
IDLE_POLL_S = 5.0            # 기다리는 동안 입력 시각을 묻는 간격(배경 스레드 — 메인을 깨우지 않는다)


def idle_seconds() -> float:
    """마지막 마우스·키보드 입력 뒤 지난 초(Windows `GetLastInputInfo`). 모르면 0(= 사용 중으로 본다)."""
    if sys.platform != "win32":
        return 0.0
    try:
        import ctypes

        class _LII(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        lii = _LII()
        lii.cbSize = ctypes.sizeof(_LII)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - lii.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


# ── 찾기 ──────────────────────────────────────────────────────────────

def find_files(root, exts=(".pdf",), subfolders=True, cancelled=None) -> list:
    """`root` 아래 확장자가 `exts` 인 파일(문자열 경로, 경로 차례). 배경 스레드에서만 부른다.

    하위 폴더는 `pathutil.iter_pdfs` 규칙 그대로(링크 폴더·원본 백업 폴더·표식 있는 노트 `관련자료` 로 내려가지 않음), `~` 로 시작하는 파일은 뺀다."""
    exts = tuple(e.lower() for e in exts)
    out = []
    if subfolders:
        from viewer.pathutil import iter_pdfs
        for p in iter_pdfs(root, should_cancel=cancelled, exts=exts):
            if not p.name.startswith("~"):
                out.append(str(p))
    else:
        try:
            with os.scandir(str(root)) as it:
                for e in it:
                    if cancelled is not None and cancelled():
                        break
                    try:
                        if (e.is_file(follow_symlinks=False) and e.name.lower().endswith(exts)
                                and not e.name.startswith("~")):
                            out.append(e.path)
                    except OSError:
                        continue
        except OSError:
            pass
    out.sort(key=lambda s: os.path.normcase(s))
    return out


# ── 절전 막기 ─────────────────────────────────────────────────────────

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def _set_state(flags: int) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))
    except Exception:
        pass


@contextlib.contextmanager
def keep_awake():
    """들어가면 시스템 절전을 막고(화면은 꺼져도 된다), 나갈 때 — 예외·중단이어도 — 푼다.
    Windows 의 이 값은 부른 스레드에 붙으므로, 처리하는 그 스레드에서 건다."""
    _set_state(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
    try:
        yield
    finally:
        _set_state(_ES_CONTINUOUS)


# ── 남은 목록 ─────────────────────────────────────────────────────────

_cache = {"path": "", "data": None}     # 읽은 남은 목록(파일 하나 — 일괄 중 20초마다 다시 읽지 않게)


def _state_path() -> Path:
    from viewer.settings_store import settings_dir
    return settings_dir() / STATE_FILE


def _store(mw, reload: bool = False) -> dict:
    """설정 폴더의 `folder_batch.json`(261204-2). 옛 `settings.json` 의 `folder_batch` 키가 남아 있으면 옮기고 지운다."""
    import json
    from viewer import bg_write
    p = _state_path()
    if reload or _cache["data"] is None or _cache["path"] != str(p):
        data = {}
        try:
            if bg_write.exists(p):
                d = json.loads(bg_write.read_text(p))        # 맡겨 둔 쓰기가 있으면 그 글
                if isinstance(d, dict):
                    data = d
        except Exception:
            data = {}
        _cache.update(path=str(p), data=data)
    st = _cache["data"]
    prefs = getattr(mw, "_prefs", None)
    old = prefs.pop("folder_batch", None) if isinstance(prefs, dict) else None
    if isinstance(old, dict) and old:
        for k, v in old.items():
            st.setdefault(k, v)
        _write(st)
        fn = getattr(mw, "_save_settings_now", None)
        if fn is not None:
            try:
                fn()                                         # 옛 키를 뺀 설정
            except Exception:
                pass
    return st


def _write(st: dict) -> None:
    import json
    from viewer import bg_write
    try:
        bg_write.submit(_state_path(), json.dumps(st, ensure_ascii=False))   # 쓰기는 배경 줄(응답성 SOT §4.8)
    except Exception:
        pass


def pending(mw, key: str):
    """중단 때 남긴 `{"root", "files", "at"}` — 없거나 `STATE_KEEP_DAYS` 지났으면 None. 이어서 할지는 기능이 묻는다."""
    if not key:
        return None
    st = _store(mw, reload=True)
    v = st.get(key)
    if not (isinstance(v, dict) and v.get("files")):
        return None
    try:
        at = float(v.get("at") or 0)
    except (TypeError, ValueError):
        at = 0.0
    if time.time() - at > STATE_KEEP_DAYS * 86400:
        st.pop(key, None)
        _write(st)
        return None
    return v


def clear(mw, key: str) -> None:
    st = _store(mw)
    if key and st.pop(key, None) is not None:
        _write(st)


def _put(mw, key, root, files) -> None:
    st = _store(mw)
    if files:
        st[key] = {"root": str(root or ""), "files": list(files), "at": int(time.time())}
    else:
        st.pop(key, None)
    _write(st)


# ── 실행 ──────────────────────────────────────────────────────────────

def run_queue(mw, do_one, *, title: str, files=None, root=None, exts=(".pdf",), subfolders=True,
              on_file_done=None, state_key: str | None = None, idle_only: bool = False, lower: bool = False) -> dict:
    """파일마다 `do_one(path, progress, cancelled)` 을 배경에서 부른다(응답성 SOT §4.10).

    - `progress(done, total, label) -> bool` 은 그 파일 안의 진행(막대는 파일마다 1000칸, 글 위 줄 `n/N · 이름`).
      False 가 오면 [취소] — `do_one` 은 `twoup.MergeCancelled` 를 내거나 곧 돌아온다. `cancelled()` 로도 물을 수 있다.
    - `do_one` 의 예외는 그 파일만 "fail". `MergeCancelled` 는 일괄을 멈춘다(하던 파일은 남은 쪽에).
    - `on_file_done(path, 상태, 까닭, 결과)` — 파일 하나 끝날 때마다 **메인에서**. 예외를 내면 그 파일을 "skip"(까닭 = 예외 글).
      겹치지 않는다(콜백 안의 저장이 중첩 루프를 돌려도 다음 파일은 대기열에서 기다린다), 콜백을 주면 끝 목록의 결과는 None(261204-2).
    - `files` — 그 사이 없어진 파일은 작업 스레드에서 뺀다(이어 하기 목록).
    - `state_key` — 남은 목록을 설정 폴더 `folder_batch.json` 의 `[state_key]` 에(시작·간격마다·멈출 때), 다 끝나면 지운다.
    - `idle_only` — 쉴 때 실행(§4.10, 261202-4): 파일마다 시작 전에 마지막 입력 뒤 `IDLE_START_MIN` 분이 지날 때까지 기다린다.
      하던 파일은 입력이 와도 끝낸다.

    돌려줌: {"done": [(경로, 상태, 까닭, 결과)…], "remaining": [...], "cancelled", "err", "busy"}."""
    from PyQt6.QtCore import QObject, pyqtSignal
    from viewer.progress_text import file_head
    from viewer.twoup import MergeCancelled

    done = []                                    # (경로, 상태, 까닭, 결과) — 메인에서만 고친다
    st = {"files": list(files) if files is not None else None, "next": 0, "stop": False,
          "last": (0, 1, ""), "saved_at": 0.0,
          "waiting": set(), "placing": None}     # 261210-3: 끝 신호를 보냈지만 아직 메인이 처리하지 않은 파일 · 지금 처리하는 파일

    class _Relay(QObject):
        fileDone = pyqtSignal(object)
        listed = pyqtSignal(object)

    relay = _Relay()

    def _remaining(from_i):
        fs = st["files"] or []
        return fs[from_i:]

    def _on_listed(fs):                          # 메인 — 찾은 목록을 남은 목록으로
        if state_key:
            _put(mw, state_key, root, fs)
            st["saved_at"] = time.monotonic()

    queue = deque()                              # 261204-2(§4.10): 끝 신호 — 콜백(저장)이 겹치지 않게 차례로
    placing = {"v": False}

    def _reading():
        """261210-3(응답성 SOT §4.3 '내린 일이 읽는 파일'): 아직 끝나지 않은 파일 — 남은 것·하는 것·저장 차례를 기다리는 것.
        지금 메인이 처리(저장)하는 파일은 뺀다 — 일괄이 제 차례에 하는 저장이 스스로 막히지 않게."""
        fs = st["files"] or []
        out = set(fs[st["next"]:]) | set(st["waiting"])
        out.discard(st["placing"])
        return list(out)

    def _place(item):
        i, path, status, why, result = item
        st["placing"] = path
        try:
            if on_file_done is not None:
                try:
                    on_file_done(path, status, why, result)
                except Exception as e:           # noqa: BLE001 — 그 파일만 건너뜀으로(OCR 세션 바람 ①)
                    status, why = SKIP, str(e) or type(e).__name__
                result = None                    # 콜백이 썼다 — 끝 목록에 쪽 서명·통계를 끝까지 쥐지 않는다
        finally:
            st["placing"] = None
            st["waiting"].discard(path)
        done.append((path, status, why, result))
        if state_key and time.monotonic() - st["saved_at"] >= STATE_SAVE_S:
            _put(mw, state_key, root, _remaining(i + 1))
            st["saved_at"] = time.monotonic()

    def _on_done(item):                          # 메인 — 파일 하나 끝
        queue.append(item)
        if placing["v"]:                         # 앞 파일의 저장(중첩 이벤트 루프) 안 — 그 저장이 끝나면 꺼낸다
            return
        placing["v"] = True
        try:
            while queue:
                _place(queue.popleft())
        finally:
            placing["v"] = False

    relay.fileDone.connect(_on_done)
    relay.listed.connect(_on_listed)

    def _wait_idle(prog, left):
        """사용자가 자리를 비울 때까지(배경 스레드) — 기다리는 동안도 [취소] 를 받는다."""
        label = tr("자리를 비우면 시작합니다 · 남은 {n}개").format(n=left)
        while idle_seconds() < IDLE_START_MIN * 60.0:
            t_end = time.monotonic() + IDLE_POLL_S
            while time.monotonic() < t_end:
                if prog(0, 1, label) is False:       # [취소] 는 0.5초 안에
                    raise MergeCancelled()
                time.sleep(0.5)

    def _job(progress):
        def _cancelled():
            if st["stop"]:
                return True
            d, t, lbl = st["last"]
            if progress(d, t, lbl) is False:
                st["stop"] = True
            return st["stop"]

        with keep_awake():
            if st["files"] is None:
                if progress(0, 1, tr("파일 찾는 중…")) is False:
                    st["stop"] = True
                    raise MergeCancelled()
                st["files"] = find_files(root, exts=exts, subfolders=subfolders, cancelled=_cancelled)
                if st["stop"]:
                    raise MergeCancelled()
            else:                                # 이어 하기 목록 — 그 사이 없어진 파일은 여기서(배경) 뺀다(261204-2)
                st["files"] = [f for f in st["files"] if os.path.isfile(f)]
            fs = st["files"]
            relay.listed.emit(list(fs))
            n = len(fs)
            for i, path in enumerate(fs):
                st["next"] = i
                head = file_head(i, n, Path(path).name)

                def prog(d, t, label="", _i=i, _head=head):
                    t = max(1, int(t))
                    total = n * 1000
                    val = _i * 1000 + int(1000 * min(int(d), t) / t)
                    text = f"{_head}\n{label}" if label else _head
                    st["last"] = (val, total, text)
                    ok = progress(val, total, text)
                    if ok is False:
                        st["stop"] = True
                    return ok

                if prog(0, 1) is False:
                    raise MergeCancelled()
                if idle_only:
                    _wait_idle(prog, n - i)
                try:
                    status, why, result = do_one(path, prog, _cancelled)
                except MergeCancelled:
                    raise
                except Exception as e:           # noqa: BLE001 — 한 파일 실패가 일괄을 멈추지 않게
                    if st["stop"]:
                        raise MergeCancelled()
                    status, why, result = FAIL, str(e) or type(e).__name__, None
                st["waiting"].add(path)          # 261210-3: 메인이 처리할 때까지 '읽는 파일'에 남긴다
                if st["stop"]:                   # 돌아왔지만 [취소] 가 눌렸다 — 그 파일은 끝난 것으로 적고 멈춘다
                    relay.fileDone.emit((i, path, status, why, result))
                    st["next"] = i + 1
                    raise MergeCancelled()
                relay.fileDone.emit((i, path, status, why, result))
                st["next"] = i + 1
            st["next"] = n

    res = mw._run_merge_job(_job, title, counts=False, lower=lower,
                            reads=_reading)   # 261207-25(U4)·261210-3: 아직 끝나지 않은 파일 — 내려 둔 동안 그 원본 저장을 막는다
    remaining = _remaining(st["next"]) if st["files"] is not None else []
    if state_key and not res.get("busy"):
        if res.get("ok") and not remaining:
            clear(mw, state_key)
        elif st["files"] is not None:
            _put(mw, state_key, root, remaining)   # 하던 파일까지 남은 쪽에(OCR 세션 바람 ②)
    try:
        relay.fileDone.disconnect(); relay.listed.disconnect()
    except Exception:
        pass
    return {"done": done, "remaining": remaining, "cancelled": bool(res.get("cancelled")),
            "err": res.get("err"), "busy": bool(res.get("busy"))}


def counts(res: dict) -> dict:
    c = {OK: 0, SKIP: 0, FAIL: 0}
    for _p, s, _w, _r in res.get("done") or []:
        c[s] = c.get(s, 0) + 1
    return c


def summary(res: dict) -> str:
    """`성공 n · 건너뜀 n · 실패 n` + 실패 목록(처음 `SUMMARY_LIST` 개)."""
    c = counts(res)
    text = tr("성공 {ok}개 · 건너뜀 {skip}개 · 실패 {bad}개").format(ok=c[OK], skip=c[SKIP], bad=c[FAIL])
    bad = [(p, w) for p, s, w, _r in res.get("done") or [] if s == FAIL]
    text += "".join("\n· %s — %s" % (Path(p).name, w) for p, w in bad[:SUMMARY_LIST])
    if len(bad) > SUMMARY_LIST:
        text += "\n" + tr("… 외 {n}개").format(n=len(bad) - SUMMARY_LIST)
    return text
