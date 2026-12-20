# -*- coding: utf-8 -*-
"""발표 '타이틀' 스타일 저장(발표 SOT §6.11, 261211-175) — 화면과 무관.

스타일 하나 = 폴더 하나(이름 = 폴더 이름) 안에 `style.json` + 자료 사본. 폴더째 다른 컴퓨터로 옮겨도 그대로 쓴다.
복사·휴지통처럼 오래 걸릴 수 있는 일(`import_files`·`copy_style`·`trash`)은 **배경 스레드에서** 부른다."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import threading
import time
from pathlib import Path

META = "style.json"
KIND = "polypinax-title-style"
VERSION = 1
ROOT_NAME = "PolyPinax Titles"
MUSIC_EXTS = frozenset({".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".wma"})
TIMER_MODES = ("off", "clock", "minutes")                      # 끔 · 목표 시각까지 · 분(261211-181)
TIMER_POS = ("bottom-right", "bottom-left", "top-right", "top-left", "center")
TIMER_SIZES = {"normal": 0.08, "large": 0.14, "huge": 0.22}    # 화면 높이에 대한 글자 높이
MINUTES_MAX = 600
_CHUNK = 1 << 20
_RESERVED = {"con", "prn", "aux", "nul"} | {"com%d" % i for i in range(1, 10)} | {"lpt%d" % i for i in range(1, 10)}


class Cancelled(Exception):
    pass


class ReadOnlyStyle(Exception):
    """더 새 판 — 보여 주기만 한다."""


def default_root() -> Path:
    from PyQt6.QtCore import QStandardPaths as Q
    return Path(Q.writableLocation(Q.StandardLocation.DocumentsLocation) or str(Path.home())) / ROOT_NAME


def kind_of(path) -> str | None:
    """'photo' · 'pdf' · 'video' · None."""
    from viewer.image_page import PHOTO_EXTS
    from viewer.video_io import VIDEO_EXTS
    e = Path(str(path)).suffix.lower()
    if e == ".pdf":
        return "pdf"
    if e in PHOTO_EXTS:
        return "photo"
    return "video" if e in VIDEO_EXTS else None


def clean_name(name: str) -> str:
    """폴더 이름으로 쓸 수 있는 스타일 이름 — 쓸 수 없으면 빈 글."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(name or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")[:80].strip(" .")
    return "" if s.split(".")[0].lower() in _RESERVED else s


def free_name(folder: Path, name: str) -> str:
    """`folder` 에 없는 이름 — 같으면 ' (2)'. 대소문자는 가리지 않는다(Windows)."""
    used = {n.lower() for n in os.listdir(folder)} if folder.is_dir() else set()
    used.add(META)
    stem, ext = os.path.splitext(name)
    out, i = name, 2
    while out.lower() in used:
        out = "%s (%d)%s" % (stem, i, ext)
        i += 1
    return out


class Style:
    """스타일 하나 — `items`·`music`(스타일 음악)은 같은 폴더의 파일 이름."""

    def __init__(self, folder, raw: dict | None = None):
        self.folder = Path(folder)
        self.raw = dict(raw or {})
        self.version = _int(self.raw.get("version"), VERSION)
        its = self.raw.get("items")
        self.items = [n for n in (_name(d) for d in (its if isinstance(its, list) else [])) if n and kind_of(n)]
        m = _name(self.raw.get("music"))
        self.music = m if m and Path(m).suffix.lower() in MUSIC_EXTS else None
        self.extra = {}                                        # 파일 이름 → 항목의 나머지 값(title·pages·music·모르는 키)
        for d in its if isinstance(its, list) else []:
            if _name(d):
                self.extra.setdefault(_name(d), {k: v for k, v in d.items() if k != "file"})

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def read_only(self) -> bool:
        return self.version > VERSION

    def path(self, name: str) -> Path:
        return self.folder / name

    def present(self) -> list:
        """파일이 있는 항목만."""
        return [n for n in self.items if self.path(n).is_file()]

    def music_path(self, name: str | None = None) -> Path | None:
        """스타일 음악(`name` 이 있으면 그 항목에서 날 음악) — 없거나 파일이 없으면 None."""
        m = self.music_of(name) if name is not None else None
        m = self.music if m is None else m
        p = self.path(m) if m else None
        return p if p is not None and p.is_file() else None

    # ── 항목마다 음악(261211-201)·소리 크기(261211-199) ──
    def music_of(self, name: str) -> str | None:
        """항목의 음악 — None = 스타일 음악, 빈 글 = 음악 없음, 그 밖은 파일 이름."""
        v = (self.extra.get(name) or {}).get("music")
        if v == "none":
            return ""
        m = _name(v)
        return m if m and Path(m).suffix.lower() in MUSIC_EXTS else None

    def set_music_of(self, name: str, music: str | None) -> None:
        self._put(name, "music", None if music is None else {"file": music} if music else "none")

    def musics(self) -> list:
        """쓰고 있고 파일이 있는 음악들 — 스타일 음악 먼저."""
        return [m for m in dict.fromkeys([self.music] + [self.music_of(n) for n in self.items]) if m and self.path(m).is_file()]

    def uses(self, name: str) -> bool:
        """항목이나 음악으로 쓰는 파일인가."""
        k = name.lower()
        return any(x and x.lower() == k for x in self.items + [self.music] + [self.music_of(n) for n in self.items])

    def level(self) -> int | None:
        """소리 크기 0~100 — 정한 적 없으면 None."""
        v = self.raw.get("volume")
        v = v.get("level") if isinstance(v, dict) else None
        return max(0, min(100, int(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None

    def muted(self) -> bool:
        v = self.raw.get("volume")
        return isinstance(v, dict) and v.get("mute") is True

    def set_volume(self, level: int | None = None, mute: bool | None = None) -> None:
        old = self.raw.get("volume")
        new = dict(old) if isinstance(old, dict) else {}
        if level is not None:
            new["level"] = max(0, min(100, int(level)))
        if mute is not None:
            new["mute"] = bool(mute)
        self.raw["volume"] = new

    # ── 항목마다 — 보이는 이름·보여줄 쪽(261211-180) ──
    def label(self, name: str) -> str:
        """보이는 이름 — 정하지 않았으면 파일 이름."""
        t = (self.extra.get(name) or {}).get("title")
        return (" ".join(t.split())[:120] if isinstance(t, str) else "") or name

    def set_label(self, name: str, text: str) -> None:
        t = " ".join(str(text or "").split())[:120]
        self._put(name, "title", t if t and t != name else None)

    def pages(self, name: str) -> list:
        """PDF 에서 보여줄 쪽(1부터, 쪽 차례). 빈 목록 = 모든 쪽."""
        v = (self.extra.get(name) or {}).get("pages")
        return sorted({n for n in v if type(n) is int and n > 0}) if isinstance(v, list) else []

    def set_pages(self, name: str, pages) -> None:
        self._put(name, "pages", sorted(set(pages)) or None)

    def _put(self, name: str, key: str, value) -> None:
        d = self.extra.setdefault(name, {})
        if value is None:
            d.pop(key, None)
        else:
            d[key] = value

    # ── 남은 시간(261211-181) ──
    def timer(self) -> dict:
        """`{"mode","at","minutes","pos","size"}` — 없거나 이상한 값은 기본으로. `at` 은 'HH:MM', 정한 적 없으면 빈 글."""
        t = self.raw.get("timer")
        t = t if isinstance(t, dict) else {}
        hm, mode, pos, size = parse_at(t.get("at")), t.get("mode"), t.get("pos"), t.get("size")
        return {"mode": mode if mode in TIMER_MODES and (hm or mode != "clock") else "off",
                "at": "%02d:%02d" % hm if hm else "",
                "minutes": max(1, min(MINUTES_MAX, _int(t.get("minutes"), 10))),
                "pos": pos if pos in TIMER_POS else TIMER_POS[0],
                "size": size if size in list(TIMER_SIZES) else "large"}

    def set_timer(self, **kv) -> None:
        old = self.raw.get("timer")
        new = dict(old) if isinstance(old, dict) else {}
        new.update(self.timer())
        new.update(kv)
        self.raw["timer"] = new

    # ── 세미나 폴더(261211-193) — 경로만 기억한다 ──
    def seminar(self) -> Path | None:
        """이 타이틀을 띄울 때 책갈피창에 보일 폴더. 타이틀 저장 폴더 안이면 그 자리 기준(폴더째 옮겨도 맞게)."""
        d = self.raw.get("seminar")
        d = d if isinstance(d, dict) else {}
        rel, p = d.get("rel"), d.get("path")
        if isinstance(rel, str) and rel and not os.path.isabs(rel) and ":" not in rel and ".." not in re.split(r"[/\\]", rel):
            return self.folder.parent / rel
        return Path(p) if isinstance(p, str) and p.strip() else None

    def set_seminar(self, folder) -> None:
        if not folder:
            self.raw.pop("seminar", None)
            return
        p, base = os.path.abspath(str(folder)), os.path.abspath(str(self.folder.parent))
        if os.path.normcase(p).startswith(os.path.normcase(base).rstrip(os.sep) + os.sep):
            self.raw["seminar"] = {"rel": os.path.relpath(p, base).replace(os.sep, "/")}
        else:
            self.raw["seminar"] = {"path": p}

    def follow(self, old, new) -> bool:
        """세미나 폴더가 `old` 이거나 그 안이면 `new` 쪽으로(261211-204) — 바뀌었으면 True."""
        from viewer.pathutil import norm_key, path_in
        p = self.seminar()
        if p is None or not (path_in(p, old) or norm_key(p) == norm_key(old)):
            return False
        rel = os.path.relpath(str(p), str(old))
        self.set_seminar(new if rel == "." else os.path.join(str(new), rel))
        return True

    def save(self, only_if: bytes | None = None) -> bool:
        """`only_if` — 디스크의 글이 그것일 때만 쓴다(배경 쓰기가 그사이의 저장을 덮지 않게). 안 썼으면 False."""
        if self.read_only:
            raise ReadOnlyStyle(self.name)
        self.raw.update(kind=KIND, version=VERSION,
                        items=[dict(self.extra.get(n) or {}, file=n) for n in self.items],
                        music=({"file": self.music} if self.music else None))
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / ("%s.%d.part" % (META, threading.get_ident()))   # 메인과 배경이 같은 임시 파일을 쓰지 않게
        tmp.write_text(json.dumps(self.raw, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            if only_if is not None and (self.folder / META).read_bytes() != only_if:
                return False
            os.replace(tmp, self.folder / META)
            return True
        finally:
            tmp.unlink(missing_ok=True)


def _int(v, d: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def parse_at(v) -> tuple | None:
    """'13:30' → (13, 30)."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", v) if isinstance(v, str) else None
    h, mi = (int(m.group(1)), int(m.group(2))) if m else (99, 99)
    return (h, mi) if h < 24 and mi < 60 else None


def clock_left(at: str, now) -> float:
    """목표 시각까지 남은 초(지났으면 음수) — 앞뒤 12시간 안에서 가까운 쪽(자정을 넘는 휴식·막 지난 시각)."""
    hm = parse_at(at)
    if hm is None:
        return 0.0
    s = hm[0] * 3600 + hm[1] * 60 - (now.hour * 3600 + now.minute * 60 + now.second + now.microsecond / 1e6)
    return s - 86400 if s > 43200 else s + 86400 if s <= -43200 else s


def suggest_at(now) -> str:
    """처음 보일 목표 시각 — 10분 뒤를 5분 단위로 올린다."""
    m = -(-(now.hour * 60 + now.minute + 10) // 5) * 5 % 1440
    return "%02d:%02d" % divmod(m, 60)


def fmt_left(sec: float) -> str:
    """9:05 · 1:09:05 — 올림(10:00 부터 시작해 0 이 되는 순간 0:00)."""
    s = int(max(0, math.ceil(sec)))
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)


def _name(d) -> str:
    """`{"file": …}` → 파일 이름만. 밖에서 온 폴더가 다른 곳을 가리키지 못하게 폴더 부분은 버린다."""
    f = d.get("file") if isinstance(d, dict) else None
    if not isinstance(f, str):
        return ""
    n = re.split(r"[/\\]", f)[-1].strip()
    return "" if n in ("", ".", "..") or ":" in n else n


_NEWER_LOGGED = set()


def _log_newer(ver: int) -> None:
    """더 새 판 — error.log 에 한 줄(판마다 프로세스에 한 번, 이름·경로 없이). 릴리스 SOT §2.4 ③."""
    if ver in _NEWER_LOGGED:
        return
    _NEWER_LOGGED.add(ver)
    try:
        from viewer import settings_store
        settings_store._log_error("[title] newer style version %d > %d — read only, not overwritten" % (ver, VERSION))
    except Exception:                                          # noqa: BLE001 — 기록은 못 해도 띄우기는 된다
        pass


def _parse(folder, blob: bytes) -> Style | None:
    try:
        raw = json.loads(blob.decode("utf-8-sig"))
    except ValueError:
        return None
    return Style(folder, raw) if isinstance(raw, dict) and raw.get("kind") == KIND else None


def load(folder) -> Style | None:
    """스타일 폴더를 읽는다 — 우리 것이 아니거나 깨졌으면 None."""
    try:
        st = _parse(folder, (Path(folder) / META).read_bytes())
    except OSError:
        return None
    if st is None:
        return None
    if st.read_only:
        _log_newer(st.version)
    else:
        for old, new in list(_MOVED):                          # 배경이 아직 쓰는 중 — 읽은 쪽이 옛 자리를 다시 저장하지 않게
            st.follow(old, new)
    return st


# ── 앱 안에서 바꾼 폴더 이름(261211-204) ──
_MOVED = []                                                    # 배경이 아직 다 쓰지 않은 (옛 폴더, 새 폴더)
_FOLLOW = threading.Lock()                                     # 배경 일꾼끼리만 — 메인은 잡지 않는다


def follow_folders(root) -> int:
    """`_MOVED` 의 폴더를 세미나 폴더로 쓰는 스타일을 모두 새 자리로 고쳐 쓴다 → 고친 수. **배경에서** 부른다. 더 새 판은 건드리지 않는다."""
    n = 0
    with _FOLLOW:
        moves = list(_MOVED)
        try:
            for name in names(root) if moves else ():
                for _ in range(5):                             # 그사이 다른 저장이 있었으면 다시 읽는다
                    f = Path(root) / name
                    try:
                        blob = (f / META).read_bytes()
                        st = _parse(f, blob)
                        if st is None or st.read_only or not any([st.follow(o, w) for o, w in moves]):
                            break
                        if st.save(only_if=blob):
                            n += 1
                            break
                    except OSError:                            # 잠깐 잡힌 파일이면 다시, 읽기 전용 USB 등이면 그 스타일만 그대로
                        time.sleep(0.1)
        finally:
            del _MOVED[:len(moves)]
    return n


def names(root) -> list:
    """저장 폴더의 스타일 이름들(가나다 차례) — `style.json` 이 있는 폴더만."""
    try:
        with os.scandir(root) as it:
            out = [e.name for e in it if e.is_dir() and os.path.isfile(os.path.join(e.path, META))]
    except OSError:
        return []
    return sorted(out, key=str.lower)


def create(root, name: str) -> Style:
    """새 스타일(빈 것). 같은 이름이 있으면 FileExistsError."""
    f = Path(root) / name
    f.mkdir(parents=True, exist_ok=False)
    st = Style(f)
    st.save()
    return st


def rename(st: Style, name: str) -> Style:
    if st.read_only:
        raise ReadOnlyStyle(st.name)
    dst = st.folder.parent / name
    if dst.exists() and name.lower() != st.name.lower():
        raise FileExistsError(name)
    os.rename(st.folder, dst)
    return Style(dst, st.raw)


# ── 배경에서 부르는 일 ──────────────────────────────────────────────────

def _copy(src: Path, dst: Path, step, cancelled) -> None:
    part = dst.with_name(dst.name + ".part")
    try:
        with open(src, "rb") as a, open(part, "wb") as b:
            while True:
                if cancelled():
                    raise Cancelled()
                buf = a.read(_CHUNK)
                if not buf:
                    break
                b.write(buf)
                step(len(buf))
        try:
            shutil.copystat(src, part)
        except OSError:
            pass
        os.replace(part, dst)
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


def pdf_pages(path) -> int:
    """PDF 쪽 수 — 열 수 없으면 0."""
    import fitz
    try:
        with fitz.open(str(path)) as d:
            return 0 if d.needs_pass else d.page_count
    except Exception:
        return 0


def pdf_locked(path) -> bool:
    """여는 암호가 걸린 PDF — 타이틀로 띄울 수 없다."""
    import fitz
    d = fitz.open(str(path))
    try:
        return bool(d.needs_pass) or d.page_count < 1
    finally:
        d.close()


def import_files(folder, files, progress=lambda done, total: None, cancelled=lambda: False) -> tuple:
    """자료를 스타일 폴더로 복사 → (넣은 이름들, [(파일, 까닭)]). 까닭: 'locked' · 'error'. 취소면 이번에 넣은 것을 지우고 Cancelled.
    같은 폴더의 파일이면 복사하지 않고 그대로 쓴다."""
    folder = Path(folder)
    files = [Path(f) for f in files]
    total = 0
    for f in files:
        try:
            total += f.stat().st_size
        except OSError:
            pass
    done = [0]

    def step(n):
        done[0] += n
        progress(done[0], max(1, total))

    out, bad, made = [], [], []
    try:
        for f in files:
            if cancelled():
                raise Cancelled()
            try:
                if f.suffix.lower() == ".pdf" and pdf_locked(f):
                    bad.append((str(f), "locked"))
                    continue
                if os.path.normcase(os.path.abspath(f.parent)) == os.path.normcase(os.path.abspath(folder)):
                    out.append(f.name)
                    continue
                n = free_name(folder, f.name)
                _copy(f, folder / n, step, cancelled)
                made.append(folder / n)
                out.append(n)
            except Cancelled:
                raise
            except Exception:                                  # 읽을 수 없는 파일·깨진 PDF — 그 파일만 빼고 나머지는 넣는다
                bad.append((str(f), "error"))
    except Cancelled:
        for p in made:
            try:
                p.unlink()
            except OSError:
                pass
        raise
    return out, bad


def copy_style(st: Style, name: str, progress=lambda done, total: None, cancelled=lambda: False) -> Style:
    """다른 이름으로 저장 — 자료까지 복사한 새 스타일. 실패·취소면 만든 폴더를 지운다."""
    dst = st.folder.parent / name
    dst.mkdir(parents=True, exist_ok=False)
    use = list(dict.fromkeys(st.present() + st.musics()))
    total = sum(st.path(n).stat().st_size for n in use)
    done = [0]

    def step(n):
        done[0] += n
        progress(done[0], max(1, total))
    try:
        for n in use:
            _copy(st.path(n), dst / n, step, cancelled)
        new = Style(dst, {k: v for k, v in st.raw.items() if k not in ("items", "music")})
        new.items = [n for n in st.items if n in use]
        new.extra = {n: dict(st.extra.get(n) or {}) for n in new.items}
        new.music = st.music if st.music in use else None
        new.save()
        return new
    except BaseException:
        shutil.rmtree(dst, ignore_errors=True)                  # 방금 만든 사본만
        raise


def trash(paths) -> None:
    """휴지통으로 — 못 넣으면 그대로 두고 예외를 올린다(영구 삭제하지 않는다)."""
    from send2trash import send2trash
    from viewer.pathutil import trash_when_free
    for p in paths:
        if os.path.lexists(str(p)):
            trash_when_free(p, send2trash)
