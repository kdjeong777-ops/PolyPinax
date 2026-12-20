"""파일 해시태그·키워드·연도 저장소 — SOT: `파일 태그·키워드 작업 계획서.md`.

스키마 v2 (§6, 260829): `file_tags.json` 의 **값 타입으로 버전 구분**.
- v1 = list       → 전부 수동 태그. 그대로 유효(마이그레이션 없음 — lazy).
- v2 = dict       → manual/auto/auto_conf/rejected/keywords/year/fp …

핵심 계약 (위반 = 회귀 위험 1순위, §6):
- `get()` 은 **manual + auto 합집합**(manual 우선) — 트리 라벨·`#` 필터·
  `all_tags()` 가 전부 여기 걸려 있어 반환 형태를 바꾸면 안 된다.
- `set()` 은 **manual 로만** 쓴다. auto/rejected/keywords 는 보존.
- 자동 로직이 manual 을 건드리는 경로는 없다(§1-②).

파일 이동 내성 (§6.1, 260829 — 기존 절대경로 키 결함 수정):
- 경로가 주 키(조회 O(1)·v1 호환). 경로가 빗나가면 **지문**으로 재연결.
- 지문: PDF `/ID[0]`(`id:`) ▶ 폴백 `size`+앞 64KB SHA-1(`h64:`).
- ★ 유일성 가드 — 지문이 2개 이상 항목에 걸리면 재연결하지 않는다
  (분할 산출물이 `/ID` 를 공유할 수 있다). `id:` 중복 감지 시 `h64:` 강등.
- 이사만 자동 처리, 복사본은 상속하지 않는다(조용한 복제 금지).
- 고아 항목은 앱이 임의로 지우지 않는다 — `prune_missing()` 은 사용자
  확인 후에만 호출된다(§8.5).

저장 견고성 (§6):
- ★ 원자적 쓰기(tmp + `os.replace`) — `secure_store` 260618-4 와 같은 함정.
- 일괄 작업은 `with store.bulk():` 로 저장을 모아 **1회**만 쓴다.

표준 라이브러리만 사용(지문의 `/ID` 읽기에만 fitz 를 지연 임포트).
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from viewer import bg_write


FILE_VERSION = 2           # §6.2(261211-51, 릴리스 SOT §2.4 ①) — 파일 맨 위 `_meta.v`. 판 번호는 여기 한 곳(2 = §6 의 v2 기록 꼴)
_HEAD_CHARS = 400          # §6.2 의 2 — 쓰기 전 머리에서 쓴 표(`_meta.w`)만 본다
_W_RE = re.compile(r'"_meta"\s*:\s*\{[^}]*?"w"\s*:\s*"([^"]*)"')
MAX_KEYWORDS = 10          # §9.1 — 파일당 키워드 상한
AUTO_FIELDS = ("auto", "auto_conf", "auto_at", "auto_src", "auto_parts")   # 자동 칸 — 지울 때 함께(§6, auto_parts 는 §5.7)
AUTO_PART_ORDER = ("meta", "kind", "people", "ocr")   # §5.7 사진 — `auto` 합집합의 차례(촬영일·지역·장비 → 종류 → 인물 → 확정 OCR 형식, 261122-19)


TAG_SEP = r"[\s,]+"        # 친 글에서 태그를 나누는 글자 — 공백·쉼표 모두(사용자 결정 2026-12-20 '띄어쓰기도 나누기', 태그 SOT §8.1.1)


def normalize_tags(tags) -> list:
    """문자열('#도로 콘크리트, 지침') 또는 리스트 → 정규화 태그 리스트(앞 '#'·공백 제거, 중복 제거)."""
    if isinstance(tags, str):
        tags = re.split(TAG_SEP, tags)
    out, seen = [], set()
    for t in (tags or []):
        t = (t or "").lstrip("#").strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def typed_cut(text: str) -> tuple:
    """(끝 낱말 앞까지의 글, 치고 있는 끝 낱말) — 자동 완성이 끝 낱말만 바꾼다. 구분 글자로 끝나면 끝 낱말은 ''."""
    text = str(text or "")
    end = 0
    for m in re.finditer(TAG_SEP, text):
        end = m.end()
    return text[:end], text[end:]


@lru_cache(maxsize=20000)
def _tag_key(raw: str) -> str:
    """태그 저장 키 — `Path.resolve()` 소문자. **저장 형식이므로 바꾸지 않는다**.

    260906-1(성능): `resolve()` 는 호출마다 `nt._getfinalpathname` 을 2회 부른다(실측).
    라벨 한 줄을 그리는 데 `get`·`get_year`·`get_keywords` 가 각각 키를 만들어 **행마다
    6회 syscall** 이 났고, 폴더 열기의 최대 비용이었다(1,000행 1.06초 중 0.92초).
    같은 문자열은 다시 계산하지 않는다 — 결과 형식은 종전과 **바이트 동일**하므로
    `file_tags.json` 기존 키와 그대로 맞는다.

    ※ 표준 `pathutil.norm_key`(파일시스템을 타지 않음)로 바꾸는 편이 더 빠르지만,
      **저장된 키 형식이 달라져** 기존 태그가 통째로 미아가 된다 → 마이그레이션이
      필요한 별개 작업(마스터 §15 백로그).
    """
    try:
        # 260908-5(성능): `resolve()` 는 **파일마다** 파일시스템을 두 번 탄다.
        #   폴더를 열 때 파일 수만큼 나므로, 폴더 하나에 메인 스레드가 누계 650ms 붙잡혔다
        #   (응답성 SOT §7 실측, 1초 넘는 정지 6회의 주된 원인).
        #   경로에서 **디렉터리만 resolve** 하고 파일명을 붙이면 결과 문자열은 같으면서
        #   호출 수가 '파일 수' 에서 '폴더 수' 로 준다(같은 폴더는 캐시가 받는다).
        #   ★ 키 형식은 종전과 **바이트 동일** — 기존 `file_tags.json` 이 그대로 맞는다.
        pp = Path(raw)
        parent = _resolve_dir(str(pp.parent))
        if parent:
            return (parent + "\\" + pp.name).lower()
        return str(pp.resolve()).lower()
    except Exception:
        return raw.lower()


@lru_cache(maxsize=4096)
def _resolve_dir(d: str) -> str:
    """폴더 경로의 `resolve()` — 같은 폴더는 한 번만 판다."""
    try:
        return str(Path(d).resolve())
    except Exception:
        return ""


def card_folder() -> str:
    """명함 폴더(환경설정 `picture.bizcard_folder`, 명함 SOT §5.12) — 정규화(소문자·절대). 없으면 ''."""
    try:
        from viewer import settings_store
        pic = settings_store.peek_pref("picture")
        d = str((pic or {}).get("bizcard_folder") or "").strip() if isinstance(pic, dict) else ""
    except Exception:
        d = ""
    return os.path.normcase(os.path.abspath(d)) if d else ""


def tag_source(path, card_dir=None) -> str:
    """기록의 출처(태그 SOT §8.7 '태그 출처 나누기', 261205-5) — 'card'(명함 폴더 안) · 'pdf' · 'photo'(사진 확장자) · 'other'.
    `card_dir` 를 주지 않으면 설정에서 읽는다(여러 번 부를 때는 `card_folder()` 를 한 번 읽어 넘긴다)."""
    k = os.path.normcase(str(path))
    cd = card_folder() if card_dir is None else (os.path.normcase(os.path.abspath(card_dir)) if card_dir else "")
    if cd:
        root = cd.rstrip("\\/")
        if k == root or k.startswith(root + os.sep) or k.startswith(root + "/"):
            return "card"
    ext = os.path.splitext(k.split("|", 1)[-1])[1]
    if ext == ".pdf":
        return "pdf"
    from viewer.image_page import PHOTO_EXTS
    return "photo" if ext in PHOTO_EXTS else "other"


def known_tags_of(store, keys) -> list:
    """store 의 keys 기록에서 모든 태그 — `TagStore.known_tags` 의 본체(배경에서 사본으로도 부른다). 날짜 꼴·meta 로만 쓰인 태그 뺌."""
    import re as _re
    seen, other, meta_only = {}, set(), set()
    for k in keys:
        try:
            meta = {t.lower() for t in store.get_auto_part(k, "meta")}
            man = None
            for t in store.get(k):
                tl = t.lower()
                if _re.match(r"^\d{4}-\d{2}-\d{2}$", t or ""):
                    continue
                seen.setdefault(tl, t)
                if tl in meta:
                    if man is None:
                        man = {m.lower() for m in store.get_manual(k)}
                    if tl not in man:
                        meta_only.add(tl)
                        continue
                other.add(tl)
        except Exception:
            continue
    return [t for tl, t in seen.items() if tl in other or tl not in meta_only]


class TagStore:
    def __init__(self, path=None):
        if path is None:
            try:
                from viewer.settings_store import settings_dir
                path = Path(settings_dir()) / "file_tags.json"
            except Exception:
                path = Path.home() / ".polypdf_file_tags.json"
        self._path = Path(path)
        self._data = {}          # key(절대경로 소문자) -> list(v1) | dict(v2)
        self._bulk_depth = 0
        self._dirty = False
        self.newer = False       # §6.2 의 4 — 파일 판이 FILE_VERSION 보다 크면 읽기만(쓰지 않는다)
        self._seen_w = None      # §6.2 의 2 — 내가 마지막으로 읽었거나 쓴 표
        self._sync_text = None   # §6.2 의 3 — 그때의 글(합칠 때만 풀어 기준으로)
        self._unsynced = False   # §6.2 의 9 — 처음 읽기를 못 해 디스크를 모른다(다음 합치기는 표가 같아도 전체를 읽는다)
        self._bad = None         # §6.2 의 9 — [읽혔지만 풀리지 않은 글, 처음 본 시각, 본 횟수]
        self._deferred = False   # §6.2 의 9 — 읽지 못해 미룬 쓰기가 있다
        self._retry_n = 0
        self._retry_on = False
        self._load()

    # ── 로드/저장 ─────────────────────────────────────────────────────────
    def _load(self):
        """처음 읽기·다시 읽기. 261211-244(§6.2 의 8): 저장 안 한 변경이 있으면 합치고(`pull`), 읽지 못했으면(잠김·빈 글·깨진 글)
        들고 있던 값을 그대로 둔다 — 종전에는 빈 것으로 바뀌어 다음 저장이 태그를 지울 수 있었다."""
        if self._dirty:
            self.pull()
            return
        text = None
        try:
            text = bg_write.read_text(self._path)                             # 261108-15: 맡겨 둔 쓰기가 있으면 그 글
            d = json.loads(text) or {}
            if not isinstance(d, dict):
                raise ValueError("not a dict")
        except FileNotFoundError:
            d = {}
            self._unsynced = False
        except Exception:
            self._unsynced = True                                            # 261211-253(§6.2 의 9): 디스크를 모른다 — 덮지 않게
            if self._data:
                return
            d, text = {}, None
        else:
            self._unsynced = False
        meta = d.pop("_meta", None)                                           # 261211-51(§6.2 의 1): 판 칸은 메모리 기록에 넣지 않는다
        self._data = d
        self._sync_text = text
        self._seen_w = meta.get("w") if isinstance(meta, dict) else None
        self._note_version(meta)
        if text is not None and not self.newer:
            self._take_unsaved()

    def _note_version(self, meta):
        """§6.2 의 4 — 더 큰 판이면 `newer` 를 켜고 error.log 에 한 줄(한 번만)."""
        try:
            v = int((meta or {}).get("v") or 0) if isinstance(meta, dict) else 0
        except Exception:
            v = 0
        if v > FILE_VERSION and not self.__dict__.get("newer"):
            self.newer = True
            try:
                from viewer import settings_store
                settings_store._log_error("[태그] %s 판 %d > %d — 새 판에서 만든 자료라 읽기만" % (self._path, v, FILE_VERSION))
            except Exception:
                pass

    def _disk_head(self):
        """(머리 글, 전체 글을 얻는 함수) — 같은 프로세스의 맡겨 둔 글이 먼저, 없으면 디스크 머리만 읽는다."""
        pt = bg_write.pending_text(self._path)
        if pt is not None:
            return pt[:_HEAD_CHARS], (lambda: pt)
        try:
            with open(self._path, encoding="utf-8") as f:
                head = f.read(_HEAD_CHARS)
        except FileNotFoundError:
            return "", None                          # 파일이 없다 — 덮어도 잃을 것이 없다
        except Exception:
            return None, None                        # 잠김 등 — 읽지 못함(§6.2 의 9)
        return head, (lambda: Path(self._path).read_text(encoding="utf-8"))

    def _base(self) -> dict:
        """합치기 기준(내가 마지막으로 읽었거나 쓴 글)을 푼 것."""
        if self._sync_text:
            try:
                base = json.loads(self._sync_text) or {}
                if isinstance(base, dict):
                    base.pop("_meta", None)
                    return base
            except Exception:
                pass
        return {}

    def _apply_mine(self, d: dict, pairs) -> dict:
        """§6.2 의 3 — 디스크 값 `d` 위에 (열쇠, 기준 기록, 내 기록) 중 내가 바꾼 것만 얹는다."""
        for k, b, mine in pairs:
            if mine != b:
                if mine is None:
                    d.pop(k, None)
                elif k in d and d[k] != b and d[k] != mine:
                    d[k] = self._merge_rec(b, mine, d[k])               # 같은 기록을 둘이 바꿨다(261211-244)
                else:
                    d[k] = mine
        return d

    def _sync_with_disk(self) -> bool:
        """§6.2 의 2·3 — 남이 썼으면(머리의 쓴 표가 내 것과 다르면) 디스크 값 위에 내가 바꾼 기록만 덮어 합친다.
        261211-253(§6.2 의 9): 합쳤거나 합칠 것이 없으면 True, **읽지 못했으면 False** — 그때 쓰면 남의 기록을 덮는다."""
        head, full = self._disk_head()
        if head is None:
            self._bad = None
            return False                             # 잠김
        if full is None:
            self._unsynced = False                   # 파일 없음
            return True
        m = _W_RE.search(head)
        if not self._unsynced and (m.group(1) if m else None) == self._seen_w:
            return True
        try:
            text = full()
        except Exception:
            self._bad = None
            return False                             # 머리는 읽혔지만 전체는 잠김
        try:
            d = json.loads(text)
            if not isinstance(d, dict):
                raise ValueError("not a dict")
        except Exception:
            if not self._broken(text):
                return False                         # 빈 글·깨진 글 — 쓰는 중일 수 있다
            d, text = {}, None                       # 오래 그대로인 깨진 파일 — 사본을 남겼으니 내 값 전부로
        meta = d.pop("_meta", None)
        self._note_version(meta)
        if self.newer:
            return True
        base = self._base() if text is not None else {}
        self._data = self._apply_mine(d, ((k, base.get(k), self._data.get(k)) for k in set(base) | set(self._data)))
        self._unsynced, self._bad = False, None
        m = _W_RE.search(text[:_HEAD_CHARS]) if text else None   # 머리와 전체를 읽는 사이 또 쓰였을 수 있다 — 전체 글의 표로
        self._sync_text, self._seen_w = text, (m.group(1) if m else None)
        return True

    BROKEN_AFTER_S = 10.0        # §6.2 의 9 — 읽히지만 풀리지 않는 같은 글이 이만큼·세 번 넘게 이어지면 깨진 파일
    RETRY_S = (1, 3, 10, 30)     # §6.2 의 9 — 미룬 쓰기 다시 해 보기(마지막 간격을 되풀이)
    EXIT_WAIT_S = 1.0            # §6.2 의 9 — 앱 종료 때 다시 해 보는 시간

    def _broken(self, text) -> bool:
        """읽혔지만 풀리지 않는 글 — 같은 글이 `BROKEN_AFTER_S` 넘게 세 번 이상이면 깨진 파일로 보고 사본을 남긴다(True)."""
        now = time.monotonic()
        if self._bad is None or self._bad[0] != text:
            self._bad = [text, now, 0]
        self._bad[2] += 1
        if self._bad[2] < 3 or now - self._bad[1] < self.BROKEN_AFTER_S:
            return False
        if text.strip():
            try:
                bk = self._path.with_name("file_tags.broken-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
                bg_write.submit(bk, text, delay=0)
                from viewer import settings_store
                settings_store._log_error("[태그] %s 가 깨져 %s 로 남기고 새로 씁니다" % (self._path, bk.name))
            except Exception:
                return False
        self._bad = None
        return True

    def _unsaved_path(self) -> Path:
        return self._path.with_name("file_tags.unsaved.json")

    def _defer(self):
        """§6.2 의 9 — 읽지 못해 쓰기를 미룬다: `_dirty` 그대로, 처음이면 error.log 한 줄, 다시 해 보기·종료 고리."""
        self._dirty = True
        if not self._deferred:
            self._deferred, self._retry_n = True, 0
            try:
                from viewer import settings_store
                settings_store._log_error("[태그] %s 를 읽지 못해 쓰기를 미룸(다른 프로그램이 쥐고 있음)" % self._path)
            except Exception:
                pass
        bg_write.add_flush_hook(self._flush_hook)
        if self._retry_on or self.__dict__.get("_exiting"):
            return
        try:
            from PyQt6.QtCore import QCoreApplication, QThread, QTimer
            app = QCoreApplication.instance()
            if app is None or QThread.currentThread() is not app.thread():
                return
            rs = self.RETRY_S or (30,)
            delay = rs[min(self._retry_n, len(rs) - 1)]
            self._retry_n += 1
            self._retry_on = True
            QTimer.singleShot(int(delay * 1000), self._retry)
        except Exception:
            self._retry_on = False

    def _retry(self):
        self._retry_on = False
        if self._deferred and self._dirty and self._bulk_depth == 0:
            self._save()

    def _settled(self):
        """미룬 쓰기가 끝났다(썼거나 쓸 것이 없어졌다)."""
        if self._deferred:
            self._deferred = False
            bg_write.remove_flush_hook(self._flush_hook)

    def _flush_hook(self):
        """§6.2 의 9 — 앱 종료 직전(`bg_write.flush()`): `EXIT_WAIT_S` 동안 다시 해 보고, 끝내 못 읽으면 내가 바꾼 기록만 unsaved 파일로."""
        if not (self._deferred and self._dirty) or self.__dict__.get("newer"):
            return
        self._exiting = True
        try:
            end = time.monotonic() + self.EXIT_WAIT_S
            while True:
                if self._bulk_depth == 0:
                    self._save()
                if not self._dirty or self.newer:
                    return
                if time.monotonic() >= end:
                    break
                time.sleep(0.1)
            base = self._base()
            ch = {k: [base.get(k), self._data.get(k)] for k in set(base) | set(self._data) if base.get(k) != self._data.get(k)}
            if not ch:
                return
            try:
                old = json.loads(Path(self._unsaved_path()).read_text(encoding="utf-8")).get("changes") or {}
            except Exception:
                old = {}
            for k, (b, mine) in ch.items():
                old[k] = [old[k][0] if k in old else b, mine]    # 앞서 남긴 것이 있으면 그 기준을 둔다
            bg_write.submit(self._unsaved_path(), json.dumps({"v": FILE_VERSION, "changes": old}, ensure_ascii=False, indent=0), delay=0)
            try:
                from viewer import settings_store
                settings_store._log_error("[태그] 종료 때도 %s 를 읽지 못해 바꾼 %d건을 %s 에 남김(다음 실행에서 얹음)"
                                          % (self._path, len(ch), self._unsaved_path().name))
            except Exception:
                pass
        finally:
            self._exiting = False

    def _take_unsaved(self):
        """§6.2 의 9 — 지난번 종료 때 못 쓴 변경(unsaved 파일)이 있으면 읽은 값 위에 얹어 쓰고 그 파일을 지운다(두 번 얹어도 같다)."""
        up = self._unsaved_path()
        if not up.exists():
            return
        try:
            j = json.loads(up.read_text(encoding="utf-8"))
            if int(j.get("v") or 0) > FILE_VERSION:
                return                                   # 새 판이 남긴 것 — 건드리지 않는다
            ch = j.get("changes") or {}
        except Exception:
            return
        self._data = self._apply_mine(self._data, ((k, v[0], v[1]) for k, v in ch.items() if isinstance(v, list) and len(v) == 2))
        self._save()
        if not self._dirty:
            try:
                up.unlink()
            except Exception:
                pass

    def pull(self):
        """남이 쓴 것이 있으면 지금 합친다(쓰지는 않는다) — 있는 태그를 보고 정하는 일(`add_manual`·`undo_add`) 직전에.
        저장 안 한 내 변경은 남고, 읽지 못하면 아무것도 바뀌지 않는다. 보통은 머리 몇 백 글자만 읽는다."""
        if not self.__dict__.get("newer"):
            self._sync_with_disk()

    @classmethod
    def _merge_rec(cls, base, mine, disk):
        """§6.2 의 3 — 같은 파일의 기록을 둘이 바꿨을 때: 직접 태그·거절은 디스크 값에 **내가 더하고 뺀 것만** 얹고,
        자동 칸은 한 덩이로·나머지 칸은 칸마다 내가 바꿨으면 내 것, 아니면 디스크 것."""
        b, m, o = ({"manual": list(x)} if isinstance(x, list) else dict(x or {}) for x in (base, mine, disk))
        low = lambda ts: {t.lower() for t in ts or ()}
        out = {}
        for f in ("manual", "rejected"):
            gone, had = low(b.get(f)) - low(m.get(f)), low(b.get(f)) | low(o.get(f))
            out[f] = [t for t in o.get(f) or () if t.lower() not in gone] + [t for t in m.get(f) or () if t.lower() not in had]
        pin = low(m.get("manual")) - low(b.get("manual"))            # 내가 방금 붙인 것은 거절이 아니다(붙이기 = 거절 풀기)
        out["rejected"] = [t for t in out["rejected"] if t.lower() not in pin]
        src = m if any(m.get(f) != b.get(f) for f in AUTO_FIELDS) else o
        for f in AUTO_FIELDS:
            if f in src:
                out[f] = copy.deepcopy(src[f])
        for f in (set(b) | set(m) | set(o)) - set(out) - set(AUTO_FIELDS):
            src = m if m.get(f) != b.get(f) else o
            if f in src:
                out[f] = src[f]
        if not out["rejected"]:
            out.pop("rejected")
        if out.get("auto"):
            cls._drop_auto(out, low(out["manual"]) | low(out.get("rejected")))
        return out["manual"] if set(out) == {"manual"} and isinstance(mine, list) else out

    _gen = 0                     # 고친 세대 — 쓰기는 모두 _save 를 지난다(일괄이면 끝날 때). 전체 태그 목록 캐시 열쇠(§8.7)

    def keys_of(self, source: str, card_dir=None) -> list:
        """그 출처(`tag_source` — 'pdf'·'photo'·'card'·'other')의 기록 열쇠(261205-5)."""
        cd = card_folder() if card_dir is None else card_dir
        return [k for k in list(self._data.keys()) if tag_source(k, cd) == source]

    def known_tags(self, source: str | None = None, card_dir=None) -> list:
        """저장소의 모든 태그(대소문자는 처음 나온 꼴) — 날짜 꼴과 사진 기본 정보로만 쓰인 태그(§5.7 `meta`)는 뺀다.
        '해시태그 수정' 창의 '기존 태그'(§8.7). 기록이 많으면 세는 데 오래 걸려(1만 개 0.1~0.35초) 세대가 같으면 다시 세지 않는다.
        `source` 를 주면 그 출처의 기록만(261205-5 '태그 출처 나누기' — 명함·사진 태그가 PDF 쪽에 오르지 않게)."""
        if source is not None:
            cd = card_folder() if card_dir is None else card_dir
            cs = self.__dict__.setdefault("_known_src_cache", {})
            c = cs.get((source, cd))
            if c is not None and c[0] == self._gen and c[1] is self._data:
                return list(c[2])
            out = known_tags_of(self, self.keys_of(source, cd))
            cs[(source, cd)] = (self._gen, self._data, out)
            return list(out)
        c = getattr(self, "_known_cache", None)
        if c is not None and c[0] == self._gen and c[1] is self._data:
            return list(c[2])
        out = known_tags_of(self, list(self._data.keys()))
        self._known_cache = (self._gen, self._data, out)
        return list(out)

    def seed_known(self, tags, gen=None, data=None):
        """다른 곳(배경 계산·같은 내용의 사본)에서 센 목록을 캐시로 — 세대·데이터가 지금과 같을 때만 받는다."""
        if (gen is None or gen == self._gen) and (data is None or data is self._data):
            self._known_cache = (self._gen, self._data, list(tags))

    def _save(self):
        """260829(§6): ★ 원자적 쓰기 — 임시파일 + os.replace. 중간 크래시에도 JSON 이 깨지지 않는다.
        bulk() 안에서는 쓰지 않고 표시만 해 뒀다가 빠져나올 때 1회 저장."""
        self._gen += 1
        if self._bulk_depth > 0:
            self._dirty = True
            return
        if self.__dict__.get("newer"):               # 261211-51(§6.2 의 4): 새 판 파일은 쓰지 않는다(판도 덮지 않는다)
            self._dirty = False
            self._settled()
            return
        try:
            if not self._sync_with_disk():           # 261211-51(§6.2 의 2·3): 남이 썼으면 합치고 쓴다
                self._defer()                        # 261211-253(§6.2 의 9): 읽지 못했으면 덮지 않고 미룬다
                return
            if self.newer:
                self._dirty = False
                self._settled()
                return
            w = os.urandom(6).hex()
            out = {"_meta": {"v": FILE_VERSION, "w": w}}
            out.update(self._data)
            text = json.dumps(out, ensure_ascii=False, indent=0)
            # 261108-15(응답성 SOT §6): 쓰기는 배경 줄(`bg_write` — tmp·os.replace·실패 알림), 메인은 직렬화만
            bg_write.submit(self._path, text)
            self._sync_text, self._seen_w = text, w
            self._dirty = False
            self._settled()
        except Exception:
            pass

    @contextmanager
    def bulk(self):
        """일괄 작업용 — 블록 안의 모든 변경을 모아 저장 1회(§6·§7)."""
        self._bulk_depth += 1
        try:
            yield self
        finally:
            self._bulk_depth -= 1
            if self._bulk_depth == 0 and self._dirty:
                self._save()                   # _dirty 만 켜던 길(일괄 안)도 여기서 _save → 세대가 오른다(known_tags 캐시)

    # ── 백업/복원 (§6 되돌리기) ───────────────────────────────────────────
    def backup(self) -> bool:
        """일괄 자동 부여 직전 스냅샷(1세대). 실패 시 False — 호출자는 일괄을 시작하면 안 된다."""
        try:
            # 261108-15: 지금 메모리 값을 백업 이름으로 맡긴다(메인에서 파일을 복사하지 않는다 — 종전 copy2)
            bg_write.submit(self._bak_path(), json.dumps(self._data, ensure_ascii=False, indent=0), delay=0)
            return True
        except Exception:
            return False

    def restore_backup(self) -> bool:
        try:
            if not bg_write.exists(self._bak_path()):
                return False
            d = json.loads(bg_write.read_text(self._bak_path())) or {}
            self._data = d if isinstance(d, dict) else {}
            self._data.pop("_meta", None)        # 261211-51: 판 칸은 메모리 기록에 넣지 않는다
            self._save()                         # 261108-15: 배경 줄로(종전 copy2)
            return True
        except Exception:
            return False

    def _bak_path(self) -> Path:
        return self._path.with_name("file_tags.bak.json")

    # ── 키/레코드 ─────────────────────────────────────────────────────────
    @staticmethod
    def _key(p) -> str:
        """저장 키. **정적 메서드로 유지한다** — `TagStore._key` 를 클래스에서 직접 부르는
        곳이 있다(`workers.AutoTagWorker`, `test_auto_tag.py`). 260908-5 에 인스턴스
        메서드로 바꿨다가 그 호출이 깨졌다.

        비용은 `_tag_key` 쪽에서 없앴다 — 부모 디렉터리만 `resolve` 하고 캐시한다
        (응답성 SOT §4.5·§12). 300건 79.6ms → 2.1ms 라 빠른 길을 따로 둘 이유가 없다."""
        return _tag_key(str(p or ""))


    def _dictify(self, key: str) -> dict:
        """v1(list) 항목을 v2(dict)로 승격(lazy 마이그레이션, §6). 없으면 생성."""
        v = self._data.get(key)
        if v is None:
            v = {"manual": []}
            self._data[key] = v
        elif isinstance(v, list):
            v = {"manual": list(v)}
            self._data[key] = v
        return v

    @staticmethod
    def _is_empty_rec(v) -> bool:
        if isinstance(v, list):
            return not v
        return not any(v.get(f) for f in
                       ("manual", "auto", "rejected", "keywords", "year", "fp"))

    def _collapse(self, key: str):
        v = self._data.get(key)
        if v is not None and self._is_empty_rec(v):
            self._data.pop(key, None)

    # ── 태그 조회/수정 — v1 계약 유지 ─────────────────────────────────────
    def get(self, path) -> list:
        """★ manual + auto 합집합(manual 우선). 반환 형태 변경 금지(§6 회귀 위험 1순위)."""
        v = self._data.get(self._key(path))
        if v is None:
            return []
        if isinstance(v, list):
            return list(v)
        man = list(v.get("manual") or [])
        low = {t.lower() for t in man}
        return man + [t for t in (v.get("auto") or []) if t.lower() not in low]

    def set(self, path, tags):
        """manual 로만 저장. auto/rejected/keywords 등은 보존(§6)."""
        tags = normalize_tags(tags)
        k = self._key(path)
        v = self._data.get(k)
        if v is None or isinstance(v, list):
            if tags:
                self._data[k] = tags                 # v1 형태 유지(파일 최소 변경)
            else:
                self._data.pop(k, None)
        else:
            v["manual"] = tags
            self._collapse(k)
        self._save()

    def get_manual(self, path) -> list:
        v = self._data.get(self._key(path))
        if isinstance(v, list):
            return list(v)
        if isinstance(v, dict):
            return list(v.get("manual") or [])
        return []

    def get_auto(self, path) -> list:
        v = self._data.get(self._key(path))
        if isinstance(v, dict):
            return list(v.get("auto") or [])
        return []

    def is_auto(self, path, tag) -> bool:
        return (tag or "").lower() in {t.lower() for t in self.get_auto(path)}

    def get_rejected(self, path) -> list:
        v = self._data.get(self._key(path))
        if isinstance(v, dict):
            return list(v.get("rejected") or [])
        return []

    def set_auto(self, path, tags, src: str = "local", conf: dict | None = None):
        """자동 태그 교체. rejected·manual 중복은 자동 제외(§6). 상한 판정은 파이프라인(§5.6) 소관."""
        tags = normalize_tags(tags)
        k = self._key(path)
        v = self._dictify(k)
        block = {t.lower() for t in (v.get("rejected") or [])}
        block |= {t.lower() for t in (v.get("manual") or [])}
        tags = [t for t in tags if t.lower() not in block]
        if tags:
            v["auto"] = tags
            if conf:
                v["auto_conf"] = {t: round(float(conf[t]), 4)
                                  for t in tags if t in conf}
            else:
                v.pop("auto_conf", None)
            v["auto_at"] = int(time.time())
            v["auto_src"] = src
        else:
            for f in AUTO_FIELDS:
                v.pop(f, None)
        parts = v.get("auto_parts")
        if isinstance(parts, dict) and tags:         # 부분이 있던 기록(사진, §5.7) — 남은 태그만 제 부분에, 새 것은 `_` 로
            low = {t.lower() for t in tags}
            keep = {p: [t for t in ts if t.lower() in low] for p, ts in parts.items() if p != "_"}
            keep = {p: ts for p, ts in keep.items() if ts}
            inparts = {t.lower() for ts in keep.values() for t in ts}
            rest = [t for t in tags if t.lower() not in inparts]
            if rest:
                keep["_"] = rest
            v["auto_parts"] = keep
        else:
            v.pop("auto_parts", None)
        self._collapse(k)
        self._save()

    def get_auto_part(self, path, part: str) -> list:
        v = self._data.get(self._key(path))
        if isinstance(v, dict):
            return list((v.get("auto_parts") or {}).get(part) or [])
        return []

    def set_auto_part(self, path, part: str, tags, src: str = "photo"):
        """자동 칸의 **한 부분만** 바꾼다(태그 SOT §5.7 — 사진의 meta·kind·people·ocr). 다른 부분·사용자 태그·거절은 그대로.
        `auto` = 부분들의 합집합(부분 차례). 부분 없이 쓴 옛 자동 태그는 `_` 부분으로 남긴다. 바뀌었으면 True."""
        tags = normalize_tags(tags)
        k = self._key(path)
        cur = self._data.get(k)
        if not tags and not (isinstance(cur, dict) and part in (cur.get("auto_parts") or {})):
            return False                              # 지울 것이 없다 — 기록을 건드리지 않는다
        v = self._dictify(k)
        block = {t.lower() for t in (v.get("rejected") or [])}
        block |= {t.lower() for t in (v.get("manual") or [])}
        tags = [t for t in tags if t.lower() not in block]
        parts = v.get("auto_parts")
        if not isinstance(parts, dict):
            parts = {"_": list(v["auto"])} if v.get("auto") else {}
        if parts.get(part, []) == tags and v.get("auto_parts") is not None:
            self._collapse(k)
            return False
        if tags:
            parts[part] = tags
        else:
            parts.pop(part, None)
        union, low = [], set()
        for p in sorted(parts, key=lambda p: (AUTO_PART_ORDER.index(p) if p in AUTO_PART_ORDER else len(AUTO_PART_ORDER), p == "_", p)):
            for t in parts[p]:
                if t.lower() not in low:
                    low.add(t.lower())
                    union.append(t)
        if union:
            v["auto"] = union
            v["auto_parts"] = parts
            if v.get("auto_conf"):
                v["auto_conf"] = {t: c for t, c in v["auto_conf"].items() if t.lower() in low}
            v["auto_at"] = int(time.time())
            v["auto_src"] = src
        else:
            for f in AUTO_FIELDS:
                v.pop(f, None)
            v.pop("auto_parts", None)
        self._collapse(k)
        self._save()
        return True

    def remap_auto(self, fn) -> list:
        """모든 파일의 **자동** 태그를 `fn(태그) → 새 태그 | None(뺀다)` 으로 옮긴다(§5.8 — 규칙을 바꾼 뒤, 파일을 다시 읽지 않는다).
        모든 부분(`auto_parts`)·`auto`·`auto_conf` 를 함께. 사용자 태그·거절한 태그와 겹치면 뺀다(§6). 바뀐 키 목록을 돌려준다.
        `fn.wants_key` 면 `fn(태그, 파일 키)` — PDF 에만 쓰는 규칙(§5.8 의 7, 261113-10)."""
        changed = []
        _k = [""]
        if getattr(fn, "wants_key", False):
            _f0 = fn
            fn = lambda t: _f0(t, _k[0])                 # noqa: E731

        def _map(ts, block):
            out, low = [], set()
            for t in ts or []:
                n = fn(t)
                if n and n.lower() not in block and n.lower() not in low:
                    low.add(n.lower())
                    out.append(n)
            return out
        with self.bulk():
            for k, v in list(self._data.items()):
                if not isinstance(v, dict) or not v.get("auto"):
                    continue
                _k[0] = k
                block = {t.lower() for t in (v.get("rejected") or [])} | {t.lower() for t in (v.get("manual") or [])}
                new_auto = _map(v["auto"], block)
                parts = v.get("auto_parts")
                new_parts = None
                if isinstance(parts, dict):
                    new_parts = {p: _map(ts, block) for p, ts in parts.items()}
                    new_parts = {p: ts for p, ts in new_parts.items() if ts}
                if new_auto == v["auto"] and (new_parts is None or new_parts == parts):
                    continue
                conf = v.get("auto_conf") or {}
                if conf:
                    nc = {}
                    for t, c in conf.items():
                        n = fn(t)
                        if n and n.lower() in {x.lower() for x in new_auto}:
                            nc[n] = c
                    conf = nc
                if new_auto:
                    v["auto"] = new_auto
                    if conf:
                        v["auto_conf"] = conf
                    else:
                        v.pop("auto_conf", None)
                    if new_parts:
                        v["auto_parts"] = new_parts
                    else:
                        v.pop("auto_parts", None)
                else:
                    for f in AUTO_FIELDS:
                        v.pop(f, None)
                changed.append(k)
                self._collapse(k)
            if changed:
                self._dirty = True
        return changed

    def rename_pdf_tag(self, old: str, new: str) -> list:
        """PDF 기록의 **직접 붙인·거절한** 태그 이름을 바꾼다(261114-14 — 종전 형식 '설명서' → '제품설명서', 자동 태그는 `remap_auto`).
        바뀐 키 목록."""
        ol = str(old).lower()
        changed = []

        def ren(ts):
            out, low = [], set()
            for t in ts or []:
                t2 = new if str(t).lower() == ol else t
                if str(t2).lower() not in low:
                    low.add(str(t2).lower())
                    out.append(t2)
            return out
        with self.bulk():
            for k, v in list(self._data.items()):
                if not str(k).lower().endswith(".pdf"):
                    continue
                if isinstance(v, list):
                    if any(str(t).lower() == ol for t in v):
                        self._data[k] = ren(v)
                        changed.append(k)
                    continue
                if not isinstance(v, dict):
                    continue
                hit = False
                for fld in ("manual", "rejected"):
                    if any(str(t).lower() == ol for t in (v.get(fld) or [])):
                        v[fld] = ren(v[fld])
                        hit = True
                if hit:
                    changed.append(k)
            if changed:
                self._dirty = True
        return changed

    @staticmethod
    def _drop_from_parts(v: dict, drop: set):
        parts = v.get("auto_parts")
        if not isinstance(parts, dict):
            return
        for p in list(parts):
            parts[p] = [t for t in parts[p] if t.lower() not in drop]
            if not parts[p]:
                parts.pop(p)
        if not parts:
            v.pop("auto_parts", None)

    def set_format(self, paths, fmt=None) -> list:
        """§5.3.2 문서 종류 바꾸기(261114-2) — 고른 파일 모두: 다른 종류의 자동 태그는 거절(다시 안 붙음), 다른 종류의
        직접 태그는 빼고, `fmt` 를 직접 태그로(거절했던 것이면 거절을 푼다). fmt=None 이면 종류 없음. 바뀐 경로 목록."""
        from viewer.auto_tag import FORMAT_VOCAB
        vocab = {v.lower() for v in FORMAT_VOCAB}
        fl = (fmt or "").lower()
        changed = []
        with self.bulk():
            for p in paths:
                before = self.record(p)
                auto = [t for t in self.get_auto(p) if t.lower() in vocab and t.lower() != fl]
                if auto:
                    self.reject(p, auto)
                man = [t for t in self.get_manual(p) if t.lower() not in vocab or t.lower() == fl]
                if fmt:
                    v = self._data.get(self._key(p))
                    if isinstance(v, dict) and any(r.lower() == fl for r in v.get("rejected") or ()):
                        v["rejected"] = [r for r in v["rejected"] if r.lower() != fl]
                    if fl not in {t.lower() for t in man}:
                        man.append(fmt)
                if man != self.get_manual(p):
                    self.set(p, man)
                elif self.record(p) != before:
                    self._save()
                if self.record(p) != before:
                    changed.append(p)
        return changed

    def reject(self, path, tags):
        """사용자가 뺀 자동 태그 — rejected 에 영구 기록 + auto 에서 제거(§1-⑤)."""
        tags = normalize_tags(tags)
        if not tags:
            return
        k = self._key(path)
        v = self._dictify(k)
        rej = v.get("rejected") or []
        low = {t.lower() for t in rej}
        rej += [t for t in tags if t.lower() not in low]
        v["rejected"] = rej
        self._drop_auto(v, {t.lower() for t in tags})
        self._save()

    @classmethod
    def _drop_auto(cls, v: dict, drop: set):
        """자동 칸(부분·확신도 포함)에서 그 태그(소문자)를 뺀다 — 거절·두 저장소 합치기 공용."""
        v["auto"] = [t for t in (v.get("auto") or []) if t.lower() not in drop]
        cls._drop_from_parts(v, drop)
        if v.get("auto_conf"):
            v["auto_conf"] = {t: c for t, c in v["auto_conf"].items()
                              if t.lower() not in drop}
        if not v["auto"]:
            for f in AUTO_FIELDS:
                v.pop(f, None)

    def promote(self, path, tags):
        """자동 → 수동 승격(§8.1 📌). 이후 재계산이 건드리지 못한다."""
        tags = normalize_tags(tags)
        k = self._key(path)
        v = self._data.get(k)
        if not isinstance(v, dict):
            return
        auto_low = {t.lower(): t for t in (v.get("auto") or [])}
        man = v.get("manual") or []
        man_low = {t.lower() for t in man}
        moved = []
        for t in tags:
            tl = t.lower()
            if tl in auto_low and tl not in man_low:
                man.append(auto_low[tl])
                moved.append(tl)
        if not moved:
            return
        v["manual"] = man
        v["auto"] = [t for t in (v.get("auto") or []) if t.lower() not in moved]
        self._drop_from_parts(v, set(moved))
        if not v["auto"]:
            for f in AUTO_FIELDS:
                v.pop(f, None)
        if v.get("auto_conf"):
            v["auto_conf"] = {t: c for t, c in v["auto_conf"].items()
                              if t.lower() not in moved}
        self._save()

    def clear_auto(self, paths=None):
        """자동 태그 일괄 삭제(None=전체). manual 무손실(§8.5)."""
        keys = ([self._key(p) for p in paths] if paths is not None
                else list(self._data.keys()))
        with self.bulk():
            for k in keys:
                v = self._data.get(k)
                if isinstance(v, dict):
                    for f in AUTO_FIELDS:
                        v.pop(f, None)
                    self._collapse(k)
            self._dirty = True

    def clear_auto_tag(self, tag: str):
        """특정 태그의 자동 부여만 전 파일에서 회수(§8.5 — 한 태그가 잘못 퍼졌을 때). 사진 기본 정보(meta 부분)로 붙은 파일은
        건드리지 않는다 — 기본 정보는 사진 머리에서 오고 사용자가 지우는 태그가 아니다(§8.1, 261111-26)."""
        tl = (tag or "").lower()
        if not tl:
            return
        with self.bulk():
            for k, v in list(self._data.items()):
                if isinstance(v, dict) and v.get("auto"):
                    if tl in {t.lower() for t in ((v.get("auto_parts") or {}).get("meta") or [])}:
                        continue
                    v["auto"] = [t for t in v["auto"] if t.lower() != tl]
                    self._drop_from_parts(v, {tl})
                    if v.get("auto_conf"):
                        v["auto_conf"] = {t: c for t, c in v["auto_conf"].items()
                                          if t.lower() != tl}
                    if not v["auto"]:
                        for f in AUTO_FIELDS:
                            v.pop(f, None)
                    self._collapse(k)
            self._dirty = True

    # ── 태그 통계 ─────────────────────────────────────────────────────────
    def tag_counts(self) -> dict:
        """{태그: 파일 수} — manual+auto 합집합 기준. 연도는 태그가 아니므로 불포함(§3.6).
        `#` 풀다운의 개수 표시용(검색 SOT §5.1)."""
        cnt = {}
        for k in self._data:
            for t in self.get(k):
                cnt[t] = cnt.get(t, 0) + 1
        return cnt

    def all_tags(self, source: str | None = None, card_dir=None) -> list:
        """등록된 모든 태그(사용 빈도 내림차순 → 이름순). v1 과 같은 계약.
        `source` 를 주면 그 출처의 기록만 센다(261205-5 — PDF 자동 부여의 '알려진 태그'는 'pdf')."""
        if source is None:
            cnt = self.tag_counts()
        else:
            cnt = {}
            for k in self.keys_of(source, card_dir):
                for t in self.get(k):
                    cnt[t] = cnt.get(t, 0) + 1
        return sorted(cnt, key=lambda t: (-cnt[t], t.lower()))

    # ── 키워드 (§9) ───────────────────────────────────────────────────────
    def get_keywords(self, path) -> list:
        v = self._data.get(self._key(path))
        if isinstance(v, dict):
            return list(v.get("keywords") or [])
        return []

    def kw_edited(self, path) -> bool:
        v = self._data.get(self._key(path))
        return bool(isinstance(v, dict) and v.get("kw_edited"))

    def set_keywords(self, path, kws, src: str = "local", edited: bool | None = None):
        """키워드 저장(최대 10, §9.1). edited=True 면 이후 자동 재생성이 덮어쓰지 않는다
        — 그 판단(건너뛰기)은 파이프라인이 kw_edited() 로 한다."""
        kws = [str(w).strip() for w in (kws or []) if str(w).strip()]
        seen, out = set(), []
        for w in kws:
            if w.lower() not in seen:
                seen.add(w.lower())
                out.append(w)
        out = out[:MAX_KEYWORDS]
        k = self._key(path)
        v = self._dictify(k)
        if out:
            v["keywords"] = out
            v["kw_at"] = int(time.time())
            v["kw_src"] = src
        else:
            for f in ("keywords", "kw_at", "kw_src"):
                v.pop(f, None)
        if edited is not None:
            if edited:
                v["kw_edited"] = True
            else:
                v.pop("kw_edited", None)
        self._collapse(k)
        self._save()

    # ── 작성연도 (§9.4 — 태그가 아니다) ───────────────────────────────────
    def get_year(self, path):
        v = self._data.get(self._key(path))
        if isinstance(v, dict):
            return v.get("year")
        return None

    def get_year_info(self, path) -> tuple:
        v = self._data.get(self._key(path))
        if isinstance(v, dict) and v.get("year"):
            return v.get("year"), v.get("year_src", ""), v.get("year_conf", 0.0)
        return None, "", 0.0

    def set_year(self, path, year, src: str = "", conf: float = 0.0):
        k = self._key(path)
        v = self._dictify(k)
        if year:
            v["year"] = int(year)
            v["year_src"] = src
            v["year_conf"] = round(float(conf), 2)
        else:
            for f in ("year", "year_src", "year_conf"):
                v.pop(f, None)
        self._collapse(k)
        self._save()

    # ── 지문 · 파일 이동 내성 (§6.1) ──────────────────────────────────────
    @staticmethod
    def _fp_of(path, force_h64: bool = False) -> tuple:
        """(지문 문자열, size). `id:`=PDF /ID[0], `h64:`=size+앞 64KB SHA-1.
        /ID 는 유일하다고 가정하면 안 된다(분할 형제 공유 가능) — 충돌 처리는 호출부."""
        p = Path(path)
        size = p.stat().st_size
        if not force_h64:
            try:
                import fitz                      # 지연 임포트 — 스토어는 표준lib 유지
                d = fitz.open(str(p))
                try:
                    t, val = d.xref_get_key(-1, "ID")
                    m = re.match(r"\[\s*<([0-9A-Fa-f]+)>", val or "")
                    if t == "array" and m and m.group(1):
                        return "id:" + m.group(1).lower(), size
                finally:
                    d.close()
            except Exception:
                pass
        import hashlib
        h = hashlib.sha1()
        with open(p, "rb") as f:
            h.update(f.read(65536))
        return f"h64:{size}:{h.hexdigest()}", size

    def ensure_fp(self, path) -> str | None:
        """항목의 지문을 계산·저장(이미 있으면 재사용 — §7 재계산 없음).
        ★ `id:` 가 다른 항목과 충돌하면 양쪽 다 `h64:` 로 강등(§6.1 가드 ②)."""
        k = self._key(path)
        if k not in self._data:
            return None
        v = self._dictify(k)
        if v.get("fp"):
            return v["fp"]
        try:
            fp, size = self._fp_of(k)
        except Exception:
            return None
        if fp.startswith("id:"):
            clash = [ok for ok, ov in self._data.items()
                     if ok != k and isinstance(ov, dict) and ov.get("fp") == fp]
            if clash:
                fp, size = self._fp_of(k, force_h64=True)
                for ok in clash:                     # 기존 충돌 항목도 강등(파일 있을 때만)
                    try:
                        nfp, nsz = self._fp_of(ok, force_h64=True)
                        self._data[ok]["fp"] = nfp
                        self._data[ok]["size"] = nsz
                    except Exception:
                        pass
        v["fp"] = fp
        v["size"] = size
        self._save()
        return fp

    def knows_fp(self, path) -> bool:
        """261204-14(§6.1 ⑦): 이 태그 파일의 **다른** 항목이 그 파일 지문(`id:`·`h64:` 둘 다)을 아는가 — 같은 PC 의 복사본.
        지문은 계산해 둔 항목만 본다(`fp` 없는 항목은 모른다고 본다). 이 저장소는 바꾸지 않는다."""
        k = self._key(path)
        fps = set()
        for force in (False, True):
            try:
                fps.add(self._fp_of(path, force_h64=force)[0])
            except Exception:
                pass
        return any(isinstance(v, dict) and v.get("fp") in fps for ok, v in self._data.items() if ok != k)

    def set_fp(self, path, fp: str, size: int):
        """워커가 계산한 지문을 채워 넣기(§6.1 — UI 스레드에서 저장만). 항목 없으면 무시."""
        k = self._key(path)
        if k in self._data and fp:
            v = self._dictify(k)
            v["fp"] = fp
            v["size"] = int(size or 0)
            self._save()

    def auto_tag_set(self) -> list:
        """자동 부여된 태그의 어휘(§8.5 '이 태그의 자동 부여만 취소' 메뉴용) — 빈도 내림차순.
        사진 기본 정보(meta 부분)로 붙은 것은 세지 않는다 — 취소할 수 없는 태그라 메뉴에 늘어놓지 않는다(§8.1, 261111-26)."""
        cnt = {}
        for v in self._data.values():
            if isinstance(v, dict):
                meta = {t.lower() for t in ((v.get("auto_parts") or {}).get("meta") or [])}
                for t in (v.get("auto") or []):
                    if t.lower() not in meta:
                        cnt[t] = cnt.get(t, 0) + 1
        return sorted(cnt, key=lambda t: (-cnt[t], t.lower()))

    def rehome_missing(self, new_path, fp: str | None = None,
                       size: int | None = None) -> str:
        """§6.1 재연결 절차. 반환: 'exists'(경로 적중=비용 0) / 'moved'(이사 — 태그 따라감)
        / 'copy'(복사본 — 상속 안 함) / 'new'(모름) / 'ambiguous'(지문 충돌 — 안전하게 포기).
        `fp`/`size` 를 주면 지문 계산을 건너뛴다(워커가 미리 계산 — UI 스레드 무봉쇄)."""
        k_new = self._key(new_path)
        if k_new in self._data:
            return "exists"                          # ① 경로 적중 — 지문 계산 없음
        try:
            if fp is None:
                fp, size = self._fp_of(new_path)     # ② 빗나감 — 이때만 지문 계산
        except Exception:
            return "new"

        def _match(f):
            return [k for k, v in self._data.items()
                    if isinstance(v, dict) and v.get("fp") == f]

        matches = _match(fp)
        if fp.startswith("id:"):
            if len(matches) > 1:
                # 저장된 id 중복(분할 형제 등) — 파일이 남은 항목은 h64 로 강등(가드 ②)
                for ok in list(matches):
                    try:
                        nfp, nsz = self._fp_of(ok, force_h64=True)
                        self._data[ok]["fp"] = nfp
                        self._data[ok]["size"] = nsz
                    except Exception:
                        pass                         # 파일 소실분은 id 로 남는다
                matches = _match(fp)
            if len(matches) != 1:
                # ★ id 로 못 찾음 — 저장 쪽이 이미 h64 로 강등돼 있을 수 있다(등록 시
                #   가드 ② 이후의 정상 상태). h64 로 2차 조회해야 태그가 유실되지 않는다.
                fp2, size2 = self._fp_of(new_path, force_h64=True)
                m2 = _match(fp2)
                if len(m2) == 1:
                    matches, fp, size = m2, fp2, size2
                elif len(m2) > 1:
                    return "ambiguous"
                else:
                    return "ambiguous" if len(matches) > 1 else "new"
        if len(matches) > 1:
            return "ambiguous"                       # ★ 잘못 잇기 > 못 잇기 — 포기
        if not matches:
            return "new"                             # ⑤ 새 파일
        old = matches[0]
        if os.path.exists(old):
            return "copy"                            # ④ 복사본 — 상속 금지(조용한 복제)
        v = self._data.pop(old)                      # ③ 이사 — 키 이동, 옛 항목 삭제
        v["fp"] = fp
        v["size"] = size
        self._data[k_new] = v
        self._save()
        return "moved"

    def copy_tags(self, src_path, dst_path, drop_meta: bool = False) -> bool:
        """앱 안에서 복사한 사본에 태그를 따라붙인다(§6.1-⑥, 261111-7) — 직접·자동·거절·키워드·연도.
        지문(`fp`·`size`)은 빼고(같은 지문 둘이면 재연결이 모호해진다), 사본에 기록이 있으면 합친다. 바뀌었으면 True.
        `drop_meta` — 정보를 지운 사본(공유용·PDF 가림)은 사진 기본 정보(meta 부분 — 지역·장비·날짜·스크린샷)를
        넘기지 않는다(261111-26). 사본의 기본 정보는 사진 정보 색인이 사본 머리에서 다시 만든다(§5.7)."""
        import copy as _copy
        ks, kd = self._key(src_path), self._key(dst_path)
        v = self._data.get(ks)
        if v is None or ks == kd:
            return False
        src = {"manual": list(v)} if isinstance(v, list) else _copy.deepcopy(v)
        src.pop("fp", None)
        src.pop("size", None)
        parts0 = src.get("auto_parts")
        if drop_meta and isinstance(parts0, dict) and parts0.get("meta"):
            meta = parts0.pop("meta")
            keep = {t.lower() for ts in parts0.values() for t in ts}      # 다른 부분에도 있는 태그는 남긴다
            gone = {t.lower() for t in meta} - keep
            src["auto"] = [t for t in (src.get("auto") or []) if t.lower() not in gone]
            if src.get("auto_conf"):
                src["auto_conf"] = {t: c for t, c in src["auto_conf"].items() if t.lower() not in gone}
            if not parts0:
                src.pop("auto_parts", None)
            if not src["auto"]:
                for f in AUTO_FIELDS:
                    src.pop(f, None)
        cur = self._data.get(kd)
        if cur is None:
            self._data[kd] = src
        else:
            d = self._dictify(kd)
            for f in ("manual", "auto", "rejected", "keywords"):
                have = list(d.get(f) or [])
                low = {str(t).lower() for t in have}
                add = [t for t in (src.get(f) or []) if str(t).lower() not in low]
                if add:
                    d[f] = have + add
            parts = src.get("auto_parts")
            if isinstance(parts, dict):
                dp = d.setdefault("auto_parts", {})
                for p_, ts in parts.items():
                    have = dp.get(p_) or []
                    dp[p_] = have + [t for t in ts if t not in have]
            for f in ("year", "year_src", "year_conf", "auto_conf", "auto_at", "auto_src", "kw_edited"):
                if f in src and f not in d:
                    d[f] = src[f]
        self._save()
        return True

    def record(self, path):
        """그 파일의 태그 기록 사본(없으면 None) — '해시태그 넣기' 되돌리기용(§8.7)."""
        import copy as _copy
        v = self._data.get(self._key(path))
        return None if v is None else _copy.deepcopy(v)

    def put_record(self, path, rec):
        """`record` 로 받은 기록을 그대로 되돌려 놓는다(None = 기록 없음)."""
        import copy as _copy
        k = self._key(path)
        if rec is None:
            self._data.pop(k, None)
        else:
            self._data[k] = _copy.deepcopy(rec)
        self._save()

    def add_manual(self, paths, tags) -> dict:
        """고른 파일 모두에 직접 태그로 **더하기만**(§8.1.1, 261211-242) — 이미 보이는 태그(직접·자동·사진 기본 정보)면 그 파일은
        건너뛰고, 거절했던 태그면 거절을 푼다. 저장 한 번. 돌려주는 것 = 바뀐 파일 {경로: (전 기록, 후 기록)} — `undo_add` 에 준다."""
        tags, out = normalize_tags(list(tags or [])), {}
        self.pull()                                      # 261211-244: 다른 창·다른 프로그램이 방금 붙인 것을 보고 더한다
        if not tags or self.__dict__.get("newer"):       # 새 판 태그 파일은 읽기만(§6.2 의 4)
            return out
        with self.bulk():
            for p in dict.fromkeys(str(x) for x in paths or ()):
                have = {t.lower() for t in self.get(p)}
                add = [t for t in tags if t.lower() not in have]
                if not add:
                    continue
                before = self.record(p)
                v = self._data.get(self._key(p))
                if isinstance(v, dict) and v.get("rejected"):
                    low = {t.lower() for t in add}
                    v["rejected"] = [r for r in v["rejected"] if r.lower() not in low]
                self.set(p, self.get_manual(p) + add)
                out[p] = (before, self.record(p))
        if self.__dict__.get("newer") and out:           # 저장하려는 순간 새 판 파일로 바뀌어 있었다 — 쓰지 않았으니 메모리도 되돌린다
            with self.bulk():
                for p, (before, _a) in out.items():
                    self.put_record(p, before)
            out = {}
        return out

    def undo_add(self, changes: dict) -> int:
        """`add_manual` 되돌리기 — 그 뒤 손대지 않은 기록은 전 기록 그대로. 달라졌으면 파일마다 **추가가 붙인 것만** 떼고
        추가가 푼 거절만 되살린다(261211-244 — 그사이 고정·추가·거절한 것은 그대로). 되돌린 파일 수."""
        def parts(rec, f):
            return list(rec if f == "manual" else ()) if isinstance(rec, list) else list((rec or {}).get(f) or ())
        low = lambda ts: {t.lower() for t in ts}
        n = 0
        self.pull()
        if self.__dict__.get("newer"):
            return 0
        with self.bulk():
            for p, (before, after) in (changes or {}).items():
                now = self.record(p)
                if now == after:
                    self.put_record(p, before)
                    n += 1
                    continue
                added = low(parts(after, "manual")) - low(parts(before, "manual"))
                freed = [t for t in parts(before, "rejected") if t.lower() not in low(parts(after, "rejected"))]
                man = self.get_manual(p)
                keep = [t for t in man if t.lower() not in added]
                back = [t for t in freed if t.lower() not in low(parts(now, "rejected"))]
                if keep != man:
                    self.set(p, keep)
                if back:
                    self.reject(p, back)
                n += bool(keep != man or back)
        return n

    def rehome(self, old_path, new_path):
        """앱이 직접 옮긴 경우(§8.6 폴더 정리) — 지문 계산 없이 키만 이동."""
        ko, kn = self._key(old_path), self._key(new_path)
        if ko in self._data and kn not in self._data:
            self._data[kn] = self._data.pop(ko)
            self._save()

    # ── 고아 항목 (§6.1 삭제·복원 — 앱이 임의로 지우지 않는다) ─────────────
    def count_missing(self) -> int:
        return sum(1 for k in self._data if not os.path.exists(k))

    def prune_missing(self) -> int:
        """없는 파일 항목 정리 — ★ 사용자 확인 후에만 호출할 것(§8.5)."""
        gone = [k for k in self._data if not os.path.exists(k)]
        for k in gone:
            self._data.pop(k, None)
        if gone:
            self._save()
        return len(gone)


# ── 신규 태그 후보 적립(§5.4-5·§8.5) — 파일 단위가 아니라 전역이라 별도 파일 ──
def _candidates_path() -> Path:
    try:
        from viewer.settings_store import settings_dir
        return Path(settings_dir()) / "tag_candidates.json"
    except Exception:
        return Path.home() / ".polypdf_tag_candidates.json"


def load_candidates(path=None) -> dict:
    """{"cand": {태그: {"n": 건수, "files": [예시…]}}, "rejected": [태그…]}"""
    p = Path(path) if path else _candidates_path()
    try:
        d = json.loads(bg_write.read_text(p)) or {}    # 맡겨 둔 쓰기가 있으면 그 글(261111-28)
    except Exception:
        d = {}
    d.setdefault("cand", {})
    d.setdefault("rejected", [])
    return d


def save_candidates(data: dict, path=None):
    """261111-28(응답성 SOT §4.8 '메인은 파일을 쓰지 않는다'): 쓰기는 배경 줄(`bg_write` — tmp·os.replace·실패 알림),
    부르는 쪽은 직렬화만. 종전엔 '해시태그 넣기' 창 [무시]·후보 [적용]·후보 적립이 메인에서 tmp + os.replace 를 했다."""
    p = Path(path) if path else _candidates_path()
    try:
        bg_write.submit(p, json.dumps(data, ensure_ascii=False, indent=0))
    except Exception:
        pass


# 후보마다 남기는 근거 파일 수 — '해시태그 넣기' 가 후보를 지금 목록의 근거 파일로 센다(태그 SOT §8.7, 261111-20 덧붙임). 종전 8개는 개수가 모자랐다
CAND_FILES_MAX = 200


def merge_candidates(new_items: dict, path=None) -> dict:
    """워커가 모은 신규 후보를 적립 파일에 병합(전역 rejected 는 재적립 금지)."""
    data = load_candidates(path)
    rej = {t.lower() for t in data["rejected"]}
    for tag, info in (new_items or {}).items():
        if tag.lower() in rej:
            continue
        cur = data["cand"].setdefault(tag, {"n": 0, "files": []})
        cur["n"] = int(cur.get("n", 0)) + int(info.get("n", 1))
        for f in info.get("files", []):
            if f not in cur["files"]:
                cur["files"] = (cur["files"] + [f])[:CAND_FILES_MAX]
    save_candidates(data, path)
    return data
