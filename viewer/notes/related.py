# -*- coding: utf-8 -*-
"""노트 관련자료 — 요약 파일 원본·동영상 등을 원문 옆 `관련자료\\<원문 이름>\\` 에 (노트 SOT §9.7, 261211-79).

Qt 위젯은 부르지 않는다 — 복사·옮기기는 배경 줄(노트 큐·`file_carry`)에서.
자리는 원문 경로에서 정해진다(노트 DB 에 적지 않음). 원문 폴더에 못 쓰면 노트 자료 폴더 `related\\<해시>`.
"""
import hashlib
import os
import shutil
from pathlib import Path

from viewer.pathutil import NOTE_RELATED_DIRNAME as RELATED_DIRNAME   # 번역하지 않는다
from viewer.pathutil import NOTE_RELATED_MARKER as MARKER, is_note_related_dir   # 261211-81 K27: 표식 있는 것만 목록·색인에서 뺀다
FALLBACK_SUB = "related"


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def primary_dir(pdf) -> Path:
    p = Path(pdf)
    return p.parent / RELATED_DIRNAME / p.stem


def fallback_dir(pdf, base=None) -> Path:
    if base is None:
        from viewer.notes.store import notes_dir
        base = notes_dir()
    h = hashlib.sha1(_norm(pdf).encode("utf-8")).hexdigest()[:12]
    return Path(base) / FALLBACK_SUB / h


def related_dirs(pdf, base=None) -> list:
    return [primary_dir(pdf), fallback_dir(pdf, base)]


def _own_root(rel_root: Path) -> bool:
    """앱이 쓸 수 있는 `관련자료` 인가 — 없거나(앱이 만들고 표식) 표식이 있을 때만. 표식 없이 이미 있으면 사용자 폴더(261211-81 K35)."""
    return not rel_root.exists() or is_note_related_dir(rel_root)


def list_files(pdf, base=None) -> list:
    """두 자리의 파일(이름순). 없으면 []. 표식 없는 `관련자료`(사용자 폴더)는 보지 않는다(K35)."""
    out = []
    for i, d in enumerate(related_dirs(pdf, base)):
        if i == 0 and not is_note_related_dir(d.parent):
            continue
        try:
            with os.scandir(d) as it:
                out += [Path(e.path) for e in it if e.is_file()]
        except OSError:
            pass
    return sorted(out, key=lambda p: p.name.lower())


def has_files(pdf, base=None) -> bool:
    return bool(list_files(pdf, base))


def _mark(rel_root: Path) -> None:
    """앱이 만든 `관련자료` 폴더에 숨김 표식을 둔다(261211-81 K27) — 사용자가 원래 쓰던 같은 이름 폴더와 가른다."""
    if rel_root.name != RELATED_DIRNAME:
        return
    m = rel_root / MARKER
    if m.exists():
        return
    m.write_bytes(b"")
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(m), 0x02)     # FILE_ATTRIBUTE_HIDDEN
        except Exception:
            pass


def _free_name(d: Path, name: str) -> Path:
    t = d / name
    if not t.exists():
        return t
    stem, ext = os.path.splitext(name)
    i = 2
    while True:
        t = d / ("%s (%d)%s" % (stem, i, ext))
        if not t.exists():
            return t
        i += 1


def copy_in(pdf, src, base=None):
    """`src` 를 관련자료에 복사 → (사본 경로, 대신 자리였나). 원문 폴더에 못 쓰면 노트 자료 폴더. 둘 다 실패면 예외."""
    name = Path(src).name
    last = None
    for i, d in enumerate(related_dirs(pdf, base)):
        tmp = None
        if i == 0 and not _own_root(d.parent):
            continue                                      # K35: 사용자가 쓰던 `관련자료` — 표식을 붙이지 않고 노트 자료 폴더로
        try:
            made = i == 0 and not d.parent.exists()
            d.mkdir(parents=True, exist_ok=True)
            if made:
                _mark(d.parent)                           # 앱이 새로 만든 때만 표식
            dst = _free_name(d, name)
            tmp = dst.with_name(dst.name + ".part")
            shutil.copyfile(str(src), str(tmp))
            os.replace(str(tmp), str(dst))
            return dst, i > 0
        except OSError as e:
            last = e
            if tmp is not None:
                try:
                    os.remove(str(tmp))
                except OSError:
                    pass
            _drop_empty(d)
    raise last if last else OSError("copy failed")


def _drop_empty(d: Path) -> None:
    """비게 된 `<원문>` 폴더와 그 위 `관련자료` 폴더를 지운다(비었을 때만)."""
    try:
        d.rmdir()
    except FileNotFoundError:
        pass                                   # 폴더째 옮겼다 — 위 `관련자료` 만 본다
    except OSError:
        return
    if d.parent.name in (RELATED_DIRNAME, FALLBACK_SUB):
        try:
            left = list(d.parent.iterdir())
            if [x.name for x in left] == [MARKER]:          # 표식만 남았으면 함께 지운다
                (d.parent / MARKER).unlink()
            d.parent.rmdir()
        except OSError:
            pass


def reveal(path) -> None:
    """탐색기에서 그 파일을 짚어 폴더를 연다(없으면 폴더) — 배경 스레드(메인을 막지 않는다, 응답성 SOT)."""
    import subprocess
    import threading

    def _job(p=os.path.normpath(str(path))):
        try:
            if os.path.isfile(p):
                subprocess.Popen(["explorer", "/select,", p])
            else:
                os.startfile(p if os.path.isdir(p) else os.path.dirname(p))   # noqa: S606 — 앱이 만든 관련자료 폴더
        except Exception:
            pass
    threading.Thread(target=_job, name="polypdf-note-related", daemon=True).start()


def carry_related(pairs, copy: bool = False, base=None, problems=None) -> int:
    """앱 안 이름 바꾸기·옮기기 뒤 관련자료 폴더를 새 자리로(배경, 노트 SOT §9.7). 옮긴 수.
    261211-81: 옛 경로가 `.pdf` 이고 그 `관련자료` 에 표식이 있을 때만(K28 — 사진·사용자가 만든 같은 이름 폴더는 그대로),
    새 자리에 같은 이름이 있거나 새 자리의 `관련자료` 가 표식 없는 사용자 폴더면(K35) 건너뜀, `rename_when_free(move=True)`, 건너뜀·실패는 `problems` 에 이름(K29).
    복사는 옮기지 않는다."""
    if copy:
        return 0
    from viewer.pathutil import rename_when_free
    n = 0
    for a, b in pairs or []:
        if not a or not b or not str(a).lower().endswith(".pdf"):
            continue
        for k, (oa, ob) in enumerate(zip(related_dirs(a, base), related_dirs(b, base))):
            if _norm(oa) == _norm(ob) or not oa.is_dir():
                continue
            if k == 0 and not is_note_related_dir(oa.parent):
                continue                                  # 표식 없는 `관련자료` — 사용자 폴더, 따라가지 않는다
            if ob.exists() or (k == 0 and not _own_root(ob.parent)):
                if problems is not None:                  # K35: 대상 쪽 표식 없는 `관련자료` 는 사용자 폴더 — 그 안으로 옮기지 않는다
                    problems.append(oa.name)
                continue
            try:
                made = k == 0 and not ob.parent.exists()
                ob.parent.mkdir(parents=True, exist_ok=True)
                if made:
                    _mark(ob.parent)
                rename_when_free(oa, ob, move=True)
                _drop_empty(oa)
                n += 1
            except Exception:                             # noqa: BLE001
                if problems is not None:
                    problems.append(oa.name)
                _drop_empty(ob)
    return n
