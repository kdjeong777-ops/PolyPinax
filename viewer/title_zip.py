# -*- coding: utf-8 -*-
"""타이틀 스타일 옮기기 zip(발표 SOT §6.11, 261211-194) — Qt 없음, 모두 배경에서 부른다.

담는 것: `manifest.json` · `style/`(style.json + 쓰는 자료·음악) · `seminar/`(세미나 폴더의 파일).
경로·열람 기록은 담지 않는다 — 허용 확장자만(`ALLOW`) 담고, 풀 때도 같은 목록으로 다시 거른다(실행 파일·스크립트는 없다).
불러오기: 판·이름·크기를 먼저 보고, 저장 폴더 안 임시 자리에 푼 뒤 이름을 바꾼다. 받은 zip 은 믿지 않는 자료다."""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

from viewer import title_styles as TS

KIND, VERSION, MANIFEST = "polypinax-title-zip", 1, "manifest.json"
SEMINAR_SUFFIX = " 세미나"                                      # 불러온 세미나 파일 폴더 = '<스타일> 세미나'(저장 폴더 바로 아래)
MAIL_LIMIT = 20 * 1024 * 1024                                  # 많은 메일 서비스의 첨부 한도(20~25MB)
MAX_FILES, MAX_BYTES, MAX_META = 20000, 64 * 1024 ** 3, 16 * 1024 * 1024
FREE_MARGIN = 64 * 1024 * 1024
_CHUNK = 1 << 20
DOC_EXTS = frozenset(".doc .docx .ppt .pptx .pps .ppsx .xls .xlsx .hwp .hwpx .txt .csv .rtf .md .srt .vtt .smi .ass".split())


def _allow() -> frozenset:
    from viewer.image_page import PHOTO_EXTS
    from viewer.video_io import VIDEO_EXTS
    return frozenset(PHOTO_EXTS) | frozenset(VIDEO_EXTS) | TS.MUSIC_EXTS | DOC_EXTS | {".pdf"}


class ZipRefused(Exception):
    """불러오지 않는 zip — what = 'bad'(우리 것이 아님·이상한 이름) · 'newer' · 'big' · 'space'."""

    def __init__(self, what: str):
        super().__init__(what)
        self.what = what


# ── 담기 ────────────────────────────────────────────────────────────────
def _hidden(e) -> bool:
    if e.name.startswith((".", "~$")):
        return True
    try:
        a = e.stat(follow_symlinks=False).st_file_attributes
    except (OSError, AttributeError):
        return False
    return bool(a & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))


def _walk(root: Path, cancelled):
    """(상대 경로, DirEntry) — 링크·숨김·원본 백업(`_원본`)·관련자료 폴더로는 내려가지 않는다."""
    from viewer.pathutil import is_note_related_dir
    from viewer.photo_backup import BACKUP_DIRNAME
    todo = [(str(root), "")]
    while todo:
        d, rel = todo.pop()
        if cancelled():
            raise TS.Cancelled()
        try:
            with os.scandir(d) as it:
                es = sorted(it, key=lambda e: e.name.lower())
        except OSError:
            continue
        for e in es:
            try:
                if e.is_symlink() or getattr(e, "is_junction", lambda: False)():
                    continue
                if e.is_dir(follow_symlinks=False):
                    if not _hidden(e) and e.name != BACKUP_DIRNAME and not is_note_related_dir(e.path):
                        todo.append((e.path, rel + e.name + "/"))
                elif e.is_file(follow_symlinks=False):
                    yield rel + e.name, e
            except OSError:
                continue


def plan(st: TS.Style, progress=lambda done, total: None, cancelled=lambda: False) -> dict:
    """무엇을 담을지 — {"files":[(원본, zip 안 이름, 크기)], "style","seminar","bytes","skipped":[(이름, 까닭)],"missing"}.
    까닭: 'type'(담지 않는 종류) · 'cloud'(클라우드에만 있음) · 'hidden' · 'name'(불러올 때 거절될 이름, 261211-203). `seminar` 는 담는 세미나 파일 수(폴더를 정하지 않았으면 None)."""
    from viewer.video_io import is_cloud
    files, skipped, seen = [], [], set()

    def named(arc: str) -> bool:
        try:
            _safe_parts(arc.split("/", 1)[1])
        except ZipRefused:
            return False
        if arc.lower() in seen:                                # 대소문자만 다른 이름(대소문자를 가리는 폴더)
            return False
        seen.add(arc.lower())
        return True
    for n in dict.fromkeys(st.present() + st.musics()):
        p = st.path(n)
        if is_cloud(p):
            skipped.append((n, "cloud"))
        elif not named("style/" + n):
            skipped.append((n, "name"))
        else:
            files.append((str(p), "style/" + n, p.stat().st_size))
    style, sem, missing, allow = len(files), st.seminar(), False, _allow()
    count = None
    if sem is not None:
        missing = not sem.is_dir()
        count = 0
        for rel, e in (() if missing else _walk(sem, cancelled)):
            if _hidden(e):
                skipped.append((rel, "hidden"))
            elif os.path.splitext(e.name)[1].lower() not in allow:
                skipped.append((rel, "type"))
            elif is_cloud(e.path):
                skipped.append((rel, "cloud"))
            elif not named("seminar/" + rel):
                skipped.append((rel, "name"))
            else:
                files.append((e.path, "seminar/" + rel, e.stat(follow_symlinks=False).st_size))
                count += 1
    return {"files": files, "style": style, "seminar": count, "bytes": sum(f[2] for f in files), "skipped": skipped, "missing": missing}


def _meta(st: TS.Style, pl: dict) -> tuple:
    """(manifest.json, style.json) 글."""
    raw = {k: v for k, v in st.raw.items() if k != "seminar"}  # 이 PC 의 경로는 담지 않는다
    have = {a for _s, a, _n in pl["files"]}
    items = [dict(st.extra.get(n) or {}, file=n) for n in st.items if "style/" + n in have]
    music = {"file": st.music} if st.music and "style/" + st.music in have else None
    raw.update(kind=TS.KIND, version=max(st.version, TS.VERSION), items=items, music=music)
    man = {"kind": KIND, "version": VERSION, "name": st.name, "seminar": pl["seminar"] is not None and not pl["missing"]}
    return json.dumps(man, ensure_ascii=False), json.dumps(raw, ensure_ascii=False, indent=1)


def over_limit(st: TS.Style, pl: dict) -> str | None:
    """`check_zip` 이 'big' 으로 거절할 zip 인가 — 'files' · 'bytes' · 'meta' · None. 상한은 두 쪽이 같은 값을 본다(261211-203)."""
    if len(pl["files"]) + 2 > MAX_FILES:                       # + manifest.json · style.json
        return "files"
    if pl["bytes"] > MAX_BYTES:
        return "bytes"
    return "meta" if max(len(t.encode("utf-8")) for t in _meta(st, pl)) > MAX_META else None


def export_zip(st: TS.Style, pl: dict, dst, progress=lambda done, total: None, cancelled=lambda: False) -> int:
    """`plan` 대로 zip 하나 → 크기. 다 쓴 뒤에만 그 이름이 된다(`.part`)."""
    dst = Path(dst)
    part = dst.with_name(dst.name + ".part")
    if over_limit(st, pl):
        raise ZipRefused("big")
    man, raw = _meta(st, pl)
    done, total = 0, max(1, pl["bytes"])
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, allowZip64=True, strict_timestamps=False) as z:   # 사진·PDF·동영상은 이미 압축돼 있다
            z.writestr(MANIFEST, man)
            z.writestr("style/" + TS.META, raw)
            for src, arc, _n in pl["files"]:
                zi = zipfile.ZipInfo.from_file(src, arc, strict_timestamps=False)
                with open(src, "rb") as a, z.open(zi, "w", force_zip64=True) as b:
                    while True:
                        if cancelled():
                            raise TS.Cancelled()
                        buf = a.read(_CHUNK)
                        if not buf:
                            break
                        b.write(buf)
                        done += len(buf)
                        progress(min(done, total), total)
        os.replace(part, dst)
        return dst.stat().st_size
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


def _zone(path) -> bytes:
    """인터넷에서 받은 표시(메일 첨부) — 푼 문서에도 남겨 Office 가 보호된 보기로 열게. 없으면 빈 값(USB 의 FAT 등)."""
    try:
        with open(str(path) + ":Zone.Identifier", "rb") as f:
            return f.read(4096)
    except OSError:
        return b""


# ── 불러오기 ────────────────────────────────────────────────────────────
def _safe_parts(rel: str) -> list:
    """zip 안 상대 이름 → 조각들. 폴더 밖·드라이브·대체 스트림·예약 이름·끝 점/공백이면 'bad'(zip slip)."""
    parts = rel.split("/")
    for x in parts:
        if x in ("", ".", "..") or re.search(r'[<>:"\\|?*\x00-\x1f]', x) or x[-1] in " ." or x.split(".")[0].lower() in TS._RESERVED or len(x) > 240:
            raise ZipRefused("bad")
    return parts


def check_zip(src) -> dict:
    """아무것도 풀지 않고 본다 → {"name","files":[(ZipInfo, 'style'|'seminar', 조각들)],"raw","seminar","bytes"}."""
    try:
        with zipfile.ZipFile(str(src)) as z:
            infos = z.infolist()
            if len(infos) > MAX_FILES:
                raise ZipRefused("big")
            by = {}
            for i in infos:
                if i.filename.lower() in by:                   # 같은 이름 둘 — 검사한 것과 푸는 것이 달라질 수 있다
                    raise ZipRefused("bad")
                by[i.filename.lower()] = i
            m, s = by.get(MANIFEST), by.get("style/" + TS.META)
            if m is None or s is None:
                raise ZipRefused("bad")
            if max(m.file_size, s.file_size) > MAX_META:
                raise ZipRefused("big")
            man, raw = json.loads(z.read(m).decode("utf-8")), json.loads(z.read(s).decode("utf-8-sig"))
    except ZipRefused:
        raise
    except Exception:                                          # noqa: BLE001 — zip 이 아님·깨짐·암호 걸림
        raise ZipRefused("bad")
    if not isinstance(man, dict) or man.get("kind") != KIND or not isinstance(raw, dict) or raw.get("kind") != TS.KIND:
        raise ZipRefused("bad")
    if TS._int(man.get("version"), VERSION + 1) > VERSION or TS._int(raw.get("version"), TS.VERSION) > TS.VERSION:
        raise ZipRefused("newer")
    allow, files, skipped = _allow(), [], 0
    for i in infos:
        if i.is_dir() or i in (m, s):
            continue
        top, _, rel = i.filename.partition("/")
        if top not in ("style", "seminar"):
            raise ZipRefused("bad")
        parts = _safe_parts(rel)
        if top == "style" and len(parts) != 1:
            raise ZipRefused("bad")
        if os.path.splitext(parts[-1])[1].lower() not in allow:
            skipped += 1                                       # 우리 앱이 만든 zip 에는 없다 — 풀지 않는다
            continue
        files.append((i, top, parts))
    total = sum(i.file_size for i, _t, _p in files)
    if total > MAX_BYTES:
        raise ZipRefused("big")
    raw.pop("seminar", None)
    return {"name": TS.clean_name(man.get("name")) or "Title", "files": files, "raw": raw, "bytes": total, "skipped": skipped,
            "seminar": sum(t == "seminar" for _i, t, _p in files)}


def free_dir(root, name: str) -> str:
    """`root` 에 없는 폴더 이름 — 같으면 ' (2)'."""
    out, i = name, 2
    while os.path.lexists(os.path.join(root, out)):
        out, i = "%s (%d)" % (name, i), i + 1
    return out


def import_zip(src, root, name: str, replace: bool = False, progress=lambda done, total: None, cancelled=lambda: False) -> TS.Style:
    """`check_zip` 을 거쳐 `root/name` 으로 푼다. `replace` 면 있던 스타일을 휴지통으로 보낸 뒤 그 자리에."""
    info, root = check_zip(src), Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < info["bytes"] + FREE_MARGIN:
        raise ZipRefused("space")
    dst = root / name
    if os.path.lexists(dst) and not (replace and TS.load(dst) is not None):   # 스타일이 아닌 폴더는 치우지 않는다
        raise FileExistsError(name)
    tmp = Path(tempfile.mkdtemp(prefix=".part-", dir=root))
    sem_dst, zone = None, _zone(src)
    try:
        (tmp / "style").mkdir()
        done, total = 0, max(1, info["bytes"])
        with zipfile.ZipFile(str(src)) as z:
            for i, top, parts in info["files"]:
                out = tmp.joinpath(top, *parts)
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as a, open(out, "xb") as b:
                    left = i.file_size
                    while True:
                        if cancelled():
                            raise TS.Cancelled()
                        buf = a.read(_CHUNK)
                        if not buf:
                            break
                        left -= len(buf)
                        if left < 0:                           # 적어 둔 크기보다 크다 — 폭탄
                            raise ZipRefused("bad")
                        b.write(buf)
                        done += len(buf)
                        progress(min(done, total), total)
                if zone and out.suffix.lower() in DOC_EXTS:
                    try:
                        with open(str(out) + ":Zone.Identifier", "wb") as b:
                            b.write(zone)
                    except OSError:
                        pass
        if cancelled():
            raise TS.Cancelled()
        st = TS.Style(tmp / "style", info["raw"])
        st.items = st.present()
        st.music = st.music if st.music_path() else None
        for n in st.items:                                     # zip 에 들어 있지 않은 항목 음악(261211-201)
            if st.music_of(n) and st.music_path(n) is None:
                st.set_music_of(n, "")
        if info["seminar"]:
            sem_dst = root / free_dir(root, name + SEMINAR_SUFFIX)
            os.rename(tmp / "seminar", sem_dst)
        if sem_dst is not None:
            st.raw["seminar"] = {"rel": sem_dst.name}
        st.save()
        if dst.exists():
            TS.trash([dst])
        os.rename(tmp / "style", dst)
        return TS.load(dst)
    except BaseException as e:
        if sem_dst is not None:
            shutil.rmtree(sem_dst, ignore_errors=True)         # 방금 푼 것만
        if isinstance(e, (zipfile.BadZipFile, EOFError, RuntimeError, NotImplementedError)) and not isinstance(e, ZipRefused):
            raise ZipRefused("bad") from e
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ── 어디에 저장하나 ─────────────────────────────────────────────────────
def removable_drives() -> list:
    """꽂혀 있고 읽을 수 있는 이동식 드라이브 — ['E:\\\\', …]."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        old = k.SetErrorMode(1)                                # 빈 카드 읽개에서 '디스크를 넣으세요' 창이 뜨지 않게
        try:
            mask = k.GetLogicalDrives()
            ds = ["%s:\\" % chr(65 + i) for i in range(26) if mask >> i & 1]
            return [d for d in ds if k.GetDriveTypeW(d) == 2 and os.path.isdir(d)]
        finally:
            k.SetErrorMode(old)
    except Exception:                                          # noqa: BLE001 — Windows 가 아니거나 막힘
        return []
