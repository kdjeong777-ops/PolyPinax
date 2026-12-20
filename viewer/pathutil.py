"""260628: 공통 경로 유틸 — 경로 비교 키·중복 회피·파일명 정제의 **단일 표준**.

배경(감사 260628): 경로 정규화가 네 갈래로 갈라져 있었다.
  app._norm_path / search_panel._norm_key  = normcase(normpath(p))   (동일 코드 복붙)
  bookmark_tree                            = str(Path(p).resolve()).lower()
  indexer                                  = Python 측 normcase(normpath) ↔ SQL 측 lower(replace(...))
서로 다른 키로 비교하면 **조용히 매칭 실패**한다(검색 범위 누락·책갈피 선택 안 됨).
`resolve()` 는 파일시스템을 타서 느리고 없는 파일에서 예외가 난다.

규칙 (마스터 SOT §7.0):
  - 경로를 비교·매칭·dict 키로 쓰면 반드시 `norm_key()`.
  - 인덱스 검색 범위의 SQL 변환 `lower(replace(f.path,'/','\\'))` 은 `norm_key()` 와
    **같은 문자열**을 만들어야 한다. 한쪽을 바꾸면 반드시 함께 바꾼다.
  - `study/export_translation._safe_name`(120자·'번역' 폴백),
    `study/image_fetch._safe_name`(영숫자/한글+타임스탬프),
    `study/export_translation._unique_pair`(docx·pdf 동일 접미)는 도메인 요구가 달라
    **의도적으로 별도 유지**한다(여기로 통합하지 말 것).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

__all__ = ["norm_key", "real_dir", "rel_key", "unique_path", "safe_name", "iter_pdfs"]

# 파일명 금지문자(Windows) — 치환 대상
_BAD_CHARS = re.compile(r'[\\/:*?"<>|]+')
_WS = re.compile(r"\s+")


def norm_key(p) -> str:
    """경로 '비교 키' 표준 — 대소문자·구분자·`.`/`..` 정리.

    `os.path.normcase(os.path.normpath(str(p)))`. 파일시스템을 타지 않으므로
    존재하지 않는 경로에도 안전하고 빠르다. 실패 시 원본 문자열로 폴백."""
    try:
        return os.path.normcase(os.path.normpath(str(p)))
    except Exception:
        return str(p)


def path_in(p, base) -> bool:
    """`p` 가 폴더 `base` 안(하위 포함)인가 — 문자열(`norm_key`)로만 견준다(261120-29, 책갈피창·저장 SOT §4.9.4).
    `resolve` 를 쓰지 않는다 — Windows 에서 그 파일 핸들을 열어 큰 PDF 에서 1초 넘게 선 적이 있다(`rel_key`)."""
    try:
        b = norm_key(os.path.abspath(str(base))).rstrip("\\/")
        return norm_key(os.path.abspath(str(p))).startswith(b + os.sep)
    except Exception:
        return False


def moved_path(p, old, new):
    """261211-231(책갈피창·저장 SOT §4.7.14): 폴더 `old` 가 `new` 가 됐다 — `p` 가 그 폴더이거나 그 안이면 새 경로, 아니면 None."""
    a = norm_key(old).rstrip("\\/")
    s = os.path.normpath(str(p))
    k = norm_key(s)
    return os.path.normpath(str(new)) + s[len(a):] if k == a or k.startswith(a + os.sep) else None


_REAL_DIRS: dict = {}


def real_dir(d) -> str:
    """폴더의 실제 경로(`resolve` — 정션·대소문자 풀기), 폴더 문자열마다 한 번만(261108-10). 파일 핸들은 열지 않는다."""
    k = str(d)
    r = _REAL_DIRS.get(k)
    if r is None:
        r = str(Path(k).resolve(strict=False))
        if len(_REAL_DIRS) > 2048:
            _REAL_DIRS.clear()
        _REAL_DIRS[k] = r
    return r


def rel_key(base, file_path, known=None):
    """사이드카 키 — `base` 폴더에 대한 `file_path` 의 상대 경로('/' 구분), 폴더 밖이면 None (261108-10, 응답성 SOT §6).

    `hyperlinks.json`·`page_meta.json` 이 함께 쓴다. **파일 자체는 `resolve()` 하지 않는다** — Windows `realpath` 는 그 파일의
    핸들을 두 번 열어(`_getfinalpathname`) 막 연 큰 PDF 의 첫 쪽 표시가 1.24초 섰다(beta.7 설치 시험 T3). 폴더만 풀고
    이름을 붙인다(`tag_store._tag_key` 의 260908-5 방식). 종전 키는 디스크의 대소문자였으므로 `known`(저장된 키들)에
    대소문자만 다른 키가 있으면 그것을 돌려준다. 예외는 부르는 쪽이 받는다."""
    b = real_dir(base)
    p = Path(os.path.abspath(str(file_path)))
    f = os.path.join(real_dir(p.parent), p.name)
    if os.path.normcase(os.path.commonpath([b, f])) != os.path.normcase(b):
        return None
    key = os.path.relpath(f, b).replace("\\", "/")
    if known and key not in known:
        low = key.lower()
        key = next((k for k in known if k.lower() == low), key)
    return key


def rename_keys(base, dicts, pairs) -> tuple:
    """261211-205(책갈피창·저장 SOT §4.7.14): 사이드카 키를 한꺼번에 — `dicts`(키 → 기록, 여러 개) 에서 `pairs` [(옛, 새)] 의 키를 바꾼다.
    하나씩 `rel_key(known=…)` 로 하면 짝 × 기록 수라 수천 장 폴더에서 메인이 선다. 기록이 없는 짝은 건너뛴다.
    반환 (바꾼 수, 새 경로가 `base` 밖이라 두고 온 짝 — 기록이 있는 것만)."""
    low = {k.lower(): k for d in dicts for k in d}
    if not low:
        return 0, []
    b = os.path.normcase(real_dir(base)).rstrip("\\/") + os.sep

    dirs = {}                                  # 폴더 → 키 앞부분(밖이면 None) — 폴더마다 한 번

    def rel(p):
        h, t = os.path.split(str(p))
        if h not in dirs:
            f = os.path.join(real_dir(os.path.abspath(h)), "")
            dirs[h] = f[len(b):].replace("\\", "/") if os.path.normcase(f).startswith(b) else None
        return None if dirs[h] is None else dirs[h] + t
    n, rest = 0, []
    for old, new in pairs:
        ko = low.get((rel(old) or "").lower())
        if ko is None:
            continue
        kn = rel(new)
        if kn is None:
            rest.append((old, new))
            continue
        kn = low.get(kn.lower(), kn)
        if kn == ko:
            continue
        for d in dicts:
            if ko in d:
                d[kn] = d.pop(ko)
        low.pop(ko.lower(), None)
        low[kn.lower()] = kn
        n += 1
    return n, rest


def unique_path(target, first: int = 1) -> Path:
    """`target` 이 이미 있으면 'name (1).ext', 'name (2).ext' … 로 회피(Windows 방식).

    `first` 는 처음 붙일 번호 — 형식 변환은 2부터(형식 변환 SOT §2.3, 261014-11 사용자 결정).
    반환은 항상 `Path`. 문자열이 필요하면 호출측에서 `str()`."""
    t = Path(target)
    if not t.exists():
        return t
    parent, stem, suffix = t.parent, t.stem, t.suffix
    i = int(first)
    while True:
        cand = parent / f"{stem} ({i}){suffix}"
        if not cand.exists():
            return cand
        i += 1


def safe_name(s: str, fallback: str = "", maxlen: int = 80) -> str:
    """파일명으로 안전한 문자열 — 금지문자 `_` 치환, 공백 압축, 양끝 ' .' 제거, 길이 제한.

    결과가 비면 `fallback`."""
    out = _BAD_CHARS.sub("_", (s or "").strip())
    out = _WS.sub(" ", out).strip(" .")
    return out[:maxlen] if out else fallback


# 261211-79(노트 SOT §9.7): 노트 관련자료 폴더 이름 — 번역하지 않는다. 목록·색인은 이 이름과 아래 표식이 함께 있을 때만 뺀다(261211-81).
# 노트 패키지 밖에 둔다(노트를 끈 상태에서 목록·색인이 노트 패키지를 들여오지 않게 — 노트 SOT §3).
NOTE_RELATED_DIRNAME = "관련자료"
# 261211-81(K27): 앱이 만든 관련자료 폴더에만 두는 숨김 표식 — 이 표식이 있는 `관련자료` 만 뺀다.
#   사용자가 원래 쓰던 같은 이름 폴더(1.1.1·beta.1)는 표식이 없어 종전대로 목록·색인에 나온다.
NOTE_RELATED_MARKER = ".polypdf-related"


def is_note_related_dir(path) -> bool:
    """`path` 가 앱이 만든 노트 관련자료 폴더인가 — 이름이 `관련자료` 이고 표식 파일이 있다."""
    p = str(path)
    return (os.path.normcase(os.path.basename(p.rstrip("\\/"))) == os.path.normcase(NOTE_RELATED_DIRNAME)
            and os.path.isfile(os.path.join(p, NOTE_RELATED_MARKER)))


def iter_pdfs(folder, should_cancel=None, stats=None, exts=(".pdf",), keep=None, skip_related=True):
    """260906-1: `folder` 하위의 PDF 를 하나씩 내놓는 제너레이터 (`rglob("*.pdf")` 대체).

    `Path.rglob` 은 **끝까지 돌아야** 첫 결과를 쓸 수 있고 중간에 멈출 수도 없어,
    파일이 수만 개인 트리(외장 드라이브 루트 등)를 열면 호출한 스레드가 통째로 멈춘다.
    이 함수는 `os.scandir` 재귀라 항목마다 양보·취소가 가능하다(응답성 SOT §4).

    - `should_cancel()` 이 True 를 내면 즉시 중단한다(폴더당 한 번 이상 확인).
    - 권한이 없는 하위 폴더는 **건너뛴다**(전체 스캔은 계속).
    - 심볼릭 링크·정션 폴더로는 **내려가지 않는다** — `rglob` 과 같은 규칙이고
      순환 링크에서 무한 루프에 빠지지 않는다.
    - 확장자 판정은 대소문자를 무시한다(`.PDF` 포함) — `rglob` 과 동일.
    - `stats` 에 dict 를 주면 `{경로문자열: (크기, 수정시각)}` 를 함께 채운다. Windows 의
      `os.scandir` 는 이 값을 디렉터리 열거에서 **이미 받아 오므로 추가 비용이 없다** —
      나중에 정렬하려고 `Path.stat()` 을 다시 부르면 파일 수만큼 디스크를 또 때린다
      (실측: 외장 SSD 의 PDF 28,954개를 수정일로 정렬하는 데 **12.5초**, 그동안 창이 멈춘다).
    - 261104-2(사진 보기 SOT §3.7·4.3): `exts` — 고를 확장자(소문자 튜플). 사진 모드가 그림 확장자로 같은 길을 쓴다.
      색인은 기본값(PDF 만) 그대로다.
    - 261104-4(사진 보기 SOT 4.24): `keep(경로)` 를 주면 그것이 False 인 항목은 뺀다(사진 모드 — 사진이 없는 zip).
    - 261107-29(마스터 §4.7.5, 사진 보기 SOT §4.43): 원본 백업 폴더 `_원본`(`photo_backup.BACKUP_DIRNAME`)으로는 **내려가지 않는다** —
      PDF 목록·색인(자식 프로세스 포함)·사진 목록이 모두 이 함수라 백업이 한 곳에서 숨는다.
    """
    from viewer.photo_backup import BACKUP_DIRNAME
    skip = os.path.normcase(BACKUP_DIRNAME)
    rel = os.path.normcase(NOTE_RELATED_DIRNAME)     # 261211-79·-81(K27): 표식이 있는 노트 관련자료만 숨긴다(skip_related)
    stack = [str(folder)]
    while stack:
        if should_cancel is not None and should_cancel():
            return
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            nm = os.path.normcase(entry.name)
                            if nm != skip and not (skip_related and nm == rel and is_note_related_dir(entry.path)):
                                stack.append(entry.path)
                        elif entry.name.lower().endswith(exts):
                            if keep is not None and not keep(entry.path):
                                continue
                            if stats is not None:
                                try:
                                    st = entry.stat(follow_symlinks=False)
                                    stats[entry.path] = (st.st_size, st.st_mtime)
                                except OSError:
                                    pass
                            yield Path(entry.path)
                    except OSError:
                        continue          # 개별 항목 접근 실패는 건너뛴다
        except (PermissionError, OSError):
            continue                      # 못 여는 폴더는 건너뛰고 나머지를 계속


RENAME_WAIT_S = 4.0     # 이만큼은 '잠깐 잡힌 것' 으로 보고 다시 시도한다 — 색인이 한 파일을 읽는 시간보다 넉넉히
RENAME_STEP_S = 0.15


def _is_sharing_violation(e: OSError) -> bool:
    """Windows 공유 위반(32 = 다른 프로세스가 사용 중, 5 = 접근 거부 — 백신·색인이 막 연 때 함께 나온다)."""
    return getattr(e, "winerror", None) in (32, 5)


def rename_when_free(src, dst, move: bool = False, wait_s: float = RENAME_WAIT_S) -> None:
    """261014-4(마스터 §4.7.14): 파일·폴더 이름 바꾸기/옮기기 — 잠깐 잡혀 있으면 **기다렸다가 다시** 한다.

    Windows 는 누가 파일을 열고 있으면(같은 프로세스의 MuPDF 도) 이름을 못 바꾼다(`WinError 32`). 폴더를 열면 배경 색인
    (자식 프로세스)이 파일을 하나씩 짧게 열기 때문에, 그 순간 이름 바꾸기가 실패했다 — 부하가 클수록 자주. 공유 위반만
    `wait_s` 동안 다시 시도하고, 그 밖의 오류와 끝내 안 풀린 경우는 그대로 올린다. **메인 스레드에서 부르지 않는다**(기다린다).

    `move` 면 다른 드라이브로의 이동만 `shutil.move`(복사 후 지우기)로 — 같은 드라이브는 늘 이름 바꾸기다. `shutil.move` 를
    먼저 부르면 원본이 잠겨 있을 때 **복사는 되고 지우기는 실패해 두 벌**이 남는다.
    """
    import shutil
    import time
    src, dst = str(src), str(dst)
    deadline = time.monotonic() + max(0.0, wait_s)
    while True:
        try:
            os.rename(src, dst)
            return
        except OSError as e:
            if move and getattr(e, "winerror", None) == 17:      # 다른 드라이브 — 복사 후 지우기
                shutil.move(src, dst)
                return
            if not _is_sharing_violation(e) or time.monotonic() >= deadline:
                raise
        time.sleep(RENAME_STEP_S)


# 셸 파일 작업(IFileOperation, send2trash)이 내는 HRESULT — 원본 공유 위반·원본 접근 거부(COPYENGINE_E_*_SRC)
_SHELL_BUSY = {0x80270027}                       # SHARING_VIOLATION_SRC — 실측(261117, 다른 핸들이 연 파일)
_SHELL_DENIED = {0x80270021, 0x80270003}         # ACCESS_DENIED_SRC · REQUIRES_ELEVATION


def trash_error_kind(e: BaseException) -> str:
    """261117-4(사진 보기 SOT §4.25.1): 휴지통 보내기 오류를 'busy'(누가 쓰고 있음)·'denied'(권한)·'other' 로.
    send2trash 의 Windows 판은 `OSError(winerror=HRESULT)` 로 올린다 — 문자열은 `OLE error 0x80270027` 꼴이라 그대로 보이지 않는다."""
    w = getattr(e, "winerror", None)
    if isinstance(w, int):
        h = w & 0xFFFFFFFF
        if w == 32 or h in _SHELL_BUSY:
            return "busy"
        if w == 5 or h in _SHELL_DENIED:
            return "denied"
    if isinstance(e, PermissionError):
        return "denied"
    return "other"


def trash_when_free(path, trash, wait_s: float = RENAME_WAIT_S) -> None:
    """261117-4(사진 보기 SOT §4.25.1): 휴지통으로 — 잠깐 잡혀 있으면 **기다렸다가 다시**(`rename_when_free` 와 같은 생각).

    사진 폴더를 열면 배경 색인·자동 태그·썸네일이 파일을 하나씩 짧게 연다(지우기 공유 없이) — 그 순간 셸 파일 작업이 공유 위반으로
    거부된다. 'busy'·'denied' 만 `wait_s` 동안 다시, 그 밖은 바로 올린다. 오류가 났어도 파일이 없어졌으면 지운 것으로 본다.
    **메인 스레드에서 부르지 않는다**(기다린다)."""
    import time
    p = str(path)
    deadline = time.monotonic() + max(0.0, wait_s)
    while True:
        try:
            trash(p)
            return
        except OSError as e:
            if not os.path.lexists(p):
                return
            if trash_error_kind(e) == "other" or time.monotonic() >= deadline:
                raise
        time.sleep(RENAME_STEP_S)
