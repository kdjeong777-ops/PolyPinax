# -*- coding: utf-8 -*-
"""노트 관련자료 — 요약 파일 원본·동영상 등을 원문 옆 `관련자료\\<원문 이름>\\` 에 (노트 SOT §9.7, 261211-79).

Qt 위젯은 부르지 않는다 — 복사·옮기기는 배경 줄(노트 큐·`file_carry`)에서.
자리는 원문 경로에서 정해진다(노트 DB 에 적지 않음). 원문 폴더에 못 쓰면 노트 자료 폴더 `related\\<해시>`.
"""
import hashlib
import os
import shutil
from pathlib import Path

from viewer.pathutil import NOTE_RELATED_DIRNAME as RELATED_DIRNAME   # 번역하지 않는다 — 목록·색인이 이 이름으로 뺀다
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


def list_files(pdf, base=None) -> list:
    """두 자리의 파일(이름순). 없으면 []."""
    out = []
    for d in related_dirs(pdf, base):
        try:
            with os.scandir(d) as it:
                out += [Path(e.path) for e in it if e.is_file()]
        except OSError:
            pass
    return sorted(out, key=lambda p: p.name.lower())


def has_files(pdf, base=None) -> bool:
    return bool(list_files(pdf, base))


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
        try:
            d.mkdir(parents=True, exist_ok=True)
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
            d.parent.rmdir()
        except OSError:
            pass


def _move_dir(a: Path, b: Path) -> bool:
    if not a.is_dir():
        return False
    if not b.exists():
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(a), str(b))
    else:
        for e in list(a.iterdir()):
            shutil.move(str(e), str(_free_name(b, e.name)))
    _drop_empty(a)
    return True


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


def carry_related(pairs, copy: bool = False, base=None) -> int:
    """앱 안 이름 바꾸기·옮기기 뒤 관련자료 폴더를 새 자리로(배경). 복사는 옮기지 않는다. 옮긴 수."""
    if copy:
        return 0
    n = 0
    for a, b in pairs or []:
        if not a or not b:
            continue
        for oa, ob in zip(related_dirs(a, base), related_dirs(b, base)):
            try:
                if _norm(oa) != _norm(ob) and _move_dir(oa, ob):
                    n += 1
            except Exception:
                pass
    return n
