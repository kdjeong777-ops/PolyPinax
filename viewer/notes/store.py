# -*- coding: utf-8 -*-
"""notes.db — 노트 저장소(노트 SOT §3·§4, 261211-57 P0).

- 자리: `local_data_dir()\\notes\\notes.db`(검사 모드면 설정 폴더 아래 — 실제 자료를 건드리지 않게).
- 판(릴리스 SOT §2.4, 노트 SOT §3.5): `user_version` = `NOTES_DB_VERSION`. 더 크면 **읽기만**(판·표를 고치지 않음),
  작으면 옮기기 전 백업 → 판마다 옮기기 함수(`MIGRATIONS[n]` = n→n+1)를 한 트랜잭션으로 → 실패하면 되돌리고 읽기만.
  쓰기마다 먼저 판을 다시 읽는다(다른 프로세스가 올렸으면 그 쓰기는 하지 않고 읽기만으로).
- 메인 스레드는 이 모듈의 DB 를 열지 않는다 — `NotesQueue`(배경 줄 하나)로만(§13).
"""
from __future__ import annotations

import os
import json
import time
import uuid
import zlib
from pathlib import Path

from viewer.notes import const

DB_NAME = "notes.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
    doc_id TEXT PRIMARY KEY, key TEXT UNIQUE, path TEXT, fp TEXT, name TEXT,
    pages INTEGER DEFAULT 0, missing INTEGER DEFAULT 0, seen_at REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS docs_fp ON docs(fp);
CREATE TABLE IF NOT EXISTS notes(
    note_id TEXT PRIMARY KEY, doc_id TEXT, body_html TEXT DEFAULT '', body_text TEXT DEFAULT '',
    apa_csl TEXT DEFAULT '', apa_text TEXT DEFAULT '', created_at REAL, updated_at REAL,
    edit_days INTEGER DEFAULT 0, rev INTEGER DEFAULT 0, device TEXT DEFAULT '', deleted INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS notes_doc ON notes(doc_id);
CREATE TABLE IF NOT EXISTS note_days(
    note_id TEXT, day TEXT, first_at REAL, last_at REAL, saves INTEGER DEFAULT 0,
    PRIMARY KEY(note_id, day));
CREATE TABLE IF NOT EXISTS revisions(
    rev_id TEXT PRIMARY KEY, note_id TEXT, at REAL, day TEXT, kind TEXT, body_html BLOB,
    apa_text TEXT DEFAULT '', summary TEXT DEFAULT '', media TEXT DEFAULT '', device TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS revisions_note ON revisions(note_id, at);
CREATE TABLE IF NOT EXISTS projects(
    project_id TEXT PRIMARY KEY, name TEXT, desc_html TEXT DEFAULT '', created_at REAL, updated_at REAL,
    deleted INTEGER DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS projects_name ON projects(name COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS note_projects(note_id TEXT, project_id TEXT, PRIMARY KEY(note_id, project_id));
CREATE TABLE IF NOT EXISTS media(sha TEXT PRIMARY KEY, ext TEXT, bytes INTEGER, w INTEGER, h INTEGER, added_at REAL);
CREATE TABLE IF NOT EXISTS note_media(note_id TEXT, sha TEXT, PRIMARY KEY(note_id, sha));
CREATE TABLE IF NOT EXISTS sync(
    item TEXT PRIMARY KEY, remote_id TEXT, remote_ver TEXT, base_rev INTEGER, base_hash TEXT, dirty INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(note_id UNINDEXED, body, apa, name);
"""

# 판 n → n+1 옮기기 함수(conn 을 받아 표를 고친다, 같은 단계를 두 번 돌려도 같게) — 판을 올릴 때 여기에 하나씩
MIGRATIONS: dict = {}


class NotesNewer(Exception):
    """새 판 PolyPinax 가 만든 notes.db(또는 옮기기 실패) — 읽기만 한다(릴리스 SOT §2.4 ③)."""


def _log(msg: str) -> None:
    try:
        from viewer import settings_store
        settings_store._log_error("[notes] " + msg)          # 경로·노트 내용은 싣지 않는다(§2)
    except Exception:
        pass


def notes_dir() -> Path:
    from viewer import settings_store
    try:
        from PyQt6.QtCore import QStandardPaths              # PyQt6 에는 isTestModeEnabled 가 없다 — 시험 폴더 이름(qttest)으로 안다
        loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        if "qttest" in str(loc).replace("\\", "/").lower().split("/"):   # 검사 — 실제 %LOCALAPPDATA% 를 쓰지 않는다(§14.7.2)
            return Path(settings_store.settings_dir()) / "notes"
    except Exception:
        pass
    return Path(settings_store.local_data_dir()) / "notes"


def db_path() -> Path:
    return notes_dir() / DB_NAME


def norm(p) -> str:
    from viewer.pathutil import norm_key
    return norm_key(str(p))


def day_of(at: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(at))


def _uid() -> str:
    return uuid.uuid4().hex


def backup_db(conn, path: Path, old_ver: int, keep: int = None) -> Path:
    """판을 올리기 직전 `backup\\notes.v<옛 판>.bak`(SQLite 백업 API) — 최근 `keep` 벌만."""
    keep = const.NOTE_BAK_KEEP if keep is None else keep
    bdir = Path(path).parent / "backup"
    bdir.mkdir(parents=True, exist_ok=True)
    dst = bdir / ("notes.v%d.bak" % old_ver)
    tmp = dst.with_suffix(".tmp")
    from viewer import dbutil
    b = dbutil.connect(tmp, busy_ms=dbutil.BUSY_MS_BG, row_factory=False)
    try:
        conn.backup(b)
        b.execute("PRAGMA journal_mode=DELETE")              # 백업 파일 하나로(-wal 없이)
    finally:
        b.close()
    os.replace(tmp, dst)
    olds = sorted(bdir.glob("notes.v*.bak"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in olds[keep:]:
        try:
            p.unlink()
        except Exception:
            pass
    return dst


UNSAVED_DIR = "unsaved"


def save_unsaved(path, html: str, folder: Path = None) -> Path:
    """새 판 DB 라 쓰지 못한 글을 버리지 않는다(§3.5 '그 쓰기를 버리지 않고 남긴 채 읽기만', 261211-67 K12) —
    DB 를 건드리지 않고 `notes\\unsaved\\<파일 이름>-<시각>.html` 파일로. 배경 줄에서."""
    d = Path(folder) if folder else notes_dir() / UNSAVED_DIR
    d.mkdir(parents=True, exist_ok=True)
    stem = "".join(c for c in Path(str(path or "note")).stem if c not in '<>:"/\\|?*')[:60] or "note"
    p = d / ("%s-%s.html" % (stem, time.strftime("%Y%m%d-%H%M%S")))
    k = 2
    while p.exists():
        p = d / ("%s-%s-%d.html" % (stem, time.strftime("%Y%m%d-%H%M%S"), k))
        k += 1
    p.write_text(html or "", encoding="utf-8")
    return p


def _rev_html(blob) -> str:
    try:
        return zlib.decompress(blob).decode("utf-8") if blob else ""
    except Exception:
        return ""


def html_text(html: str) -> str:
    """노트 HTML → 평문(줄 = 문단) — 이력 비교·되돌린 판의 찾기 글. 메인·배경 어디서나(Qt 없이)."""
    import re
    from html import unescape
    s = re.sub(r"(?is)<(head|style|script)[^>]*>.*?</\1>", "", html or "")
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h[1-6]>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return "\n".join(x.rstrip() for x in unescape(s).replace("\u2028", "\n").splitlines()).strip("\n")


class NotesStore:
    """배경 줄에서만 연다. `readonly` 면 읽기만(새 판·옮기기 실패)."""

    def __init__(self, path=None, create: bool = True):
        from viewer import dbutil
        self.path = Path(path) if path else db_path()
        if not create and not self.path.exists():
            raise FileNotFoundError(str(self.path))
        self.conn = dbutil.connect(self.path, busy_ms=dbutil.BUSY_MS_BG)
        self.readonly = False
        self.reason = ""                                     # 'newer' | 'migrate'
        try:
            self._open_version()
        except Exception:
            self.close()
            raise

    def _uv(self) -> int:
        return int(self.conn.execute("PRAGMA user_version").fetchone()[0] or 0)

    def _open_version(self) -> None:
        ver = const.NOTES_DB_VERSION
        uv = self._uv()
        if uv > ver:                                         # 새 판 — 표를 만들거나 고치지 않는다
            self.readonly, self.reason = True, "newer"
            _log("newer db %d > %d — read only" % (uv, ver))
            return
        if uv == ver:
            return
        if uv == 0:
            # 처음 만들기(판 0 = 만들기를 끝내지 못한 DB 도 — 표는 IF NOT EXISTS 라 다시 돌려도 같다) — 표와 판을 **한 트랜잭션**으로
            # (261211-67 K3: executescript 는 앞서 커밋하고 문장마다 따로라 끊기면 판 0 인 반쪽 DB 가 남아 영구 읽기만이 됐다)
            self._create(ver)
            return
        try:                                                 # 옛 판 — 백업 뒤 한 트랜잭션으로 한 단계씩
            backup_db(self.conn, self.path, uv)
            self.conn.isolation_level = None
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                if self._uv() != uv:                         # 그사이 다른 프로세스가 옮겼다
                    self.conn.execute("ROLLBACK")
                else:
                    for n in range(uv, ver):
                        MIGRATIONS[n](self.conn)
                    self.conn.execute("PRAGMA user_version=%d" % ver)
                    self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
            finally:
                self.conn.isolation_level = ""
        except Exception as e:
            self.readonly, self.reason = True, "migrate"
            _log("migrate %d -> %d failed: %s — read only" % (uv, ver, type(e).__name__))

    def _create(self, ver: int) -> None:
        stmts = [s.strip() for s in _SCHEMA.split(";") if s.strip()]
        iso = self.conn.isolation_level
        self.conn.isolation_level = None
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                if self._uv() == 0:                          # 그사이 다른 프로세스가 만들었으면 그대로
                    for s in stmts:
                        self.conn.execute(s)
                    self.conn.execute("PRAGMA user_version=%d" % ver)
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
        finally:
            self.conn.isolation_level = iso

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def _writable(self) -> None:
        """쓰기 직전 — 판을 다시 읽어 다른 프로세스가 올렸으면 읽기만으로 바꾸고 이 쓰기는 하지 않는다(§3.5 '두 프로세스')."""
        if self.readonly:
            raise NotesNewer(self.reason)
        uv = self._uv()
        if uv > const.NOTES_DB_VERSION:
            self.readonly, self.reason = True, "newer"
            _log("db became %d while open — read only" % uv)
            raise NotesNewer("newer")

    # ── 원본(docs) ──
    def doc_by_key(self, key):
        r = self.conn.execute("SELECT * FROM docs WHERE key=?", (key,)).fetchone()
        return dict(r) if r else None

    def find_doc(self, path, fp=None):
        """§4.2 — 경로 키 → 지문(옛 파일 없으면 이동, 있으면 복사). 읽기만이면 지문 결과를 고치지 않고 돌려만 준다."""
        key = norm(path)
        d = self.doc_by_key(key)
        if d is not None:
            return d
        if fp is None:
            from viewer.file_fp import fingerprint
            fp = fingerprint(path)
        if not fp:
            return None
        cands = [dict(r) for r in self.conn.execute(
            "SELECT * FROM docs WHERE fp=? AND key<>? ORDER BY seen_at DESC", (fp, key))]
        if not cands:
            return None
        gone = [r for r in cands if not (r["path"] and os.path.exists(r["path"]))]
        r = gone[0] if gone else cands[0]
        if self.readonly:
            return r
        self.carry(r["key"], key, str(path), copy=not gone)
        return self.doc_by_key(key)

    def ensure_doc(self, path, fp=None, pages: int = 0, at: float = None) -> str:
        self._writable()
        at = time.time() if at is None else at
        d = self.find_doc(path, fp)
        if d is not None:
            self.conn.execute("UPDATE docs SET seen_at=?, missing=0, pages=CASE WHEN ?>0 THEN ? ELSE pages END WHERE doc_id=?",
                              (at, pages, pages, d["doc_id"]))
            self.conn.commit()
            return d["doc_id"]
        if fp is None:
            from viewer.file_fp import fingerprint
            fp = fingerprint(path)
        did = _uid()
        self.conn.execute("INSERT INTO docs(doc_id, key, path, fp, name, pages, missing, seen_at) VALUES(?,?,?,?,?,?,0,?)",
                          (did, norm(path), str(path), fp or "", Path(str(path)).name, int(pages or 0), at))
        self._trim_docs(did)
        self.conn.commit()
        return did

    def _trim_docs(self, keep_id) -> None:
        """노트 없는 docs 행이 NOTE_MAX_DOCS 를 넘으면 오래 안 본 것부터(노트 있는 행은 지우지 않음, §3.2)."""
        q = "FROM docs WHERE doc_id<>? AND doc_id NOT IN (SELECT doc_id FROM notes)"
        n = self.conn.execute("SELECT COUNT(*) FROM docs WHERE doc_id NOT IN (SELECT doc_id FROM notes)").fetchone()[0]
        if n > const.NOTE_MAX_DOCS:                          # 세는 것은 새 행 포함, 지우는 것은 새 행 빼고
            self.conn.execute("DELETE FROM docs WHERE doc_id IN (SELECT doc_id " + q + " ORDER BY seen_at ASC LIMIT ?)",
                              (keep_id, n - const.NOTE_MAX_DOCS))

    def carry(self, old_key, new_key, new_path, copy: bool) -> bool:
        """앱 안 이동(키를 새 경로로)·복사(노트 한 벌 더) — §4.3. 커밋까지."""
        self._writable()
        if old_key == new_key:
            return False
        r = self.doc_by_key(old_key)
        if r is None:
            return False
        name = Path(str(new_path)).name
        if not copy:
            self.conn.execute("DELETE FROM docs WHERE key=? AND doc_id<>?", (new_key, r["doc_id"]))
            self.conn.execute("UPDATE docs SET key=?, path=?, name=?, missing=0 WHERE doc_id=?",
                              (new_key, str(new_path), name, r["doc_id"]))
            self.conn.commit()
            return True
        if self.doc_by_key(new_key) is not None:            # 이미 노트가 있는 자리 — 덮어쓰지 않는다
            return False
        nd = _uid()
        self.conn.execute("INSERT INTO docs(doc_id, key, path, fp, name, pages, missing, seen_at) VALUES(?,?,?,?,?,?,0,?)",
                          (nd, new_key, str(new_path), r["fp"], name, r["pages"], time.time()))
        for n in self.conn.execute("SELECT * FROM notes WHERE doc_id=? AND deleted=0", (r["doc_id"],)).fetchall():
            nid = _uid()
            self.conn.execute(
                "INSERT INTO notes(note_id, doc_id, body_html, body_text, apa_csl, apa_text, created_at, updated_at, "
                "edit_days, rev, device, deleted) VALUES(?,?,?,?,?,?,?,?,?,?,?,0)",
                (nid, nd, n["body_html"], n["body_text"], n["apa_csl"], n["apa_text"], n["created_at"], n["updated_at"],
                 n["edit_days"], 0, n["device"]))
            for t in ("note_days", "note_projects", "note_media"):
                cols = [c[1] for c in self.conn.execute("PRAGMA table_info(%s)" % t)]
                rest = [c for c in cols if c != "note_id"]
                self.conn.execute("INSERT OR IGNORE INTO %s(note_id, %s) SELECT ?, %s FROM %s WHERE note_id=?"
                                  % (t, ",".join(rest), ",".join(rest), t), (nid, n["note_id"]))
            self._fts(nid, n["body_text"], n["apa_text"], name)
            self.mark_dirty("note:" + nid)
        self._trim_docs(nd)
        self.conn.commit()
        return True

    # ── 노트 ──
    def note_for_doc(self, doc_id):
        r = self.conn.execute("SELECT * FROM notes WHERE doc_id=? AND deleted=0 ORDER BY created_at LIMIT 1",
                              (doc_id,)).fetchone()
        return dict(r) if r else None

    def _fts(self, note_id, text, apa, name) -> None:
        self.conn.execute("DELETE FROM notes_fts WHERE note_id=?", (note_id,))
        self.conn.execute("INSERT INTO notes_fts(note_id, body, apa, name) VALUES(?,?,?,?)",
                          (note_id, text or "", apa or "", name or ""))

    def add_revision(self, note_id, kind, body_html, apa_text="", at=None, summary="", media="") -> str:
        at = time.time() if at is None else at
        rid = _uid()
        if not summary:                                   # 하단 목록은 머리만 읽는다(§10) — 글자 수를 남길 때 적어 둔다
            summary = json.dumps({"chars": len(html_text(body_html))})
        self.conn.execute("INSERT INTO revisions(rev_id, note_id, at, day, kind, body_html, apa_text, summary, media, device) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (rid, note_id, at, day_of(at), kind, zlib.compress((body_html or "").encode("utf-8")),
                           apa_text or "", summary, media, self.device()))
        self._trim_revs(note_id, at)
        return rid

    def _trim_revs(self, note_id, now) -> None:
        """노트마다 NOTE_MAX_REVS — 오래된 'day' 판부터, conflict·clear 는 NOTE_TRASH_DAYS 전에는 남김(§10)."""
        n = self.conn.execute("SELECT COUNT(*) FROM revisions WHERE note_id=?", (note_id,)).fetchone()[0]
        over = n - const.NOTE_MAX_REVS
        if over <= 0:
            return
        keep_after = now - const.NOTE_TRASH_DAYS * 86400
        self.conn.execute(
            "DELETE FROM revisions WHERE rev_id IN (SELECT rev_id FROM revisions WHERE note_id=? AND "
            "(kind NOT IN ('conflict','clear') OR at < ?) ORDER BY at ASC LIMIT ?)", (note_id, keep_after, over))

    def revision_body(self, rev_id) -> str:
        r = self.conn.execute("SELECT body_html FROM revisions WHERE rev_id=?", (rev_id,)).fetchone()
        return zlib.decompress(r[0]).decode("utf-8") if r and r[0] else ""

    # ── 이력 목록·되돌리기 (§10, 261211-57 P4) ──
    def revision_list(self, note_id) -> list:
        """하단 이력 목록 — 새 것이 위, **머리만** 읽는다(본문 BLOB 을 풀지 않음, §10).
        줄마다 {"rev_id","at","day"(그 판 글의 날),"kind","saves","plus","minus"} — 글자 ± 는 바로 다음(더 새) 판과의 글자 수 차이.
        'day' 판은 어제까지의 마지막 판이므로 그 글의 날 = 그 판보다 앞선 마지막 수정일(note_days)."""
        if not note_id:
            return []
        days = {r[0]: int(r[1] or 0) for r in self.conn.execute("SELECT day, saves FROM note_days WHERE note_id=?", (note_id,))}
        cur = self.conn.execute("SELECT length(body_text) FROM notes WHERE note_id=?", (note_id,)).fetchone()
        newer = int((cur[0] if cur else 0) or 0)
        out = []
        for rid, at, day, kind, summ in self.conn.execute(
                "SELECT rev_id, at, day, kind, summary FROM revisions WHERE note_id=? ORDER BY at DESC", (note_id,)):
            try:
                chars = int(json.loads(summ or "{}").get("chars"))
            except (ValueError, TypeError, AttributeError):
                chars = None
            shown = day
            if kind == "day":
                before = [k for k in days if k < day]
                shown = max(before) if before else day
            d = (newer - chars) if (chars is not None and newer is not None) else 0
            out.append({"rev_id": rid, "at": at, "day": shown, "kind": kind, "saves": days.get(shown, 0),
                        "plus": max(0, d), "minus": max(0, -d)})
            newer = chars
        return out

    def restore_revision(self, doc_id, rev_id, base_rev: int) -> dict:
        """[이 판으로 되돌리기] — 지금 판을 이력('restore')에 남기고 그 판 글을 지금 판으로 저장. 반환은 `save_note` 와 같다."""
        self._writable()
        cur = self.note_for_doc(doc_id)
        body = self.revision_body(rev_id)
        if cur is not None and (cur.get("body_html") or "").strip():
            self.add_revision(cur["note_id"], "restore", cur["body_html"], cur["apa_text"])
            self.conn.commit()
        return self.save_note(doc_id, body, html_text(body), base_rev)

    def device(self) -> str:
        r = self.conn.execute("SELECT value FROM meta WHERE key='device_id'").fetchone()
        if r:
            return r[0]
        if self.readonly:
            return ""
        d = _uid()[:12]
        self.conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('device_id', ?)", (d,))
        return d

    def mark_dirty(self, item: str) -> None:
        """동기화 대기열(§13.1 — DB 의 `sync.dirty` 가 대기열) — 'note:<id>'·'project:<id>'. 커밋은 부르는 쪽."""
        self.conn.execute("INSERT INTO sync(item, dirty) VALUES(?, 1) ON CONFLICT(item) DO UPDATE SET dirty=1", (item,))

    def save_note(self, doc_id, body_html, body_text, base_rev: int, at: float = None, apa_text=None, apa_csl=None) -> dict:
        """§3.3·§6.3·§10 — `rev` 확인 저장. 반환 {"rev", "conflict": bool, "note_id"}.
        - 처음 저장이면 노트를 만든다(빈 노트를 열기만 한 것은 만들지 않는다 — 부르는 쪽이 빈 글이면 부르지 않음).
        - 그날 첫 저장이면 직전 판을 이력 'day' 로.
        - `rev` 가 다르면(다른 편집기가 먼저 저장) 지금 판을 그대로 쓰되 DB 의 판을 이력 'conflict' 로 남긴다 — 잃지 않는다(N3)."""
        self._writable()
        at = time.time() if at is None else at
        day = day_of(at)
        cur = self.note_for_doc(doc_id)
        name = (self.conn.execute("SELECT name FROM docs WHERE doc_id=?", (doc_id,)).fetchone() or [""])[0]
        conflict = False
        if cur is None:
            nid = _uid()
            self.conn.execute(
                "INSERT INTO notes(note_id, doc_id, body_html, body_text, apa_text, apa_csl, created_at, updated_at, edit_days, rev, device, deleted) "
                "VALUES(?,?,?,?,?,?,?,?,0,1,?,0)",
                (nid, doc_id, body_html, body_text, apa_text or "", apa_csl or "", at, at, self.device()))
            rev = 1
        else:
            nid = cur["note_id"]
            if int(cur["rev"] or 0) != int(base_rev or 0):
                conflict = True
                self.add_revision(nid, "conflict", cur["body_html"], cur["apa_text"], at)
            elif day_of(float(cur["updated_at"] or at)) != day and cur["body_html"]:
                self.add_revision(nid, "day", cur["body_html"], cur["apa_text"], at)
            rev = int(cur["rev"] or 0) + 1
            self.conn.execute("UPDATE notes SET body_html=?, body_text=?, apa_text=COALESCE(?, apa_text), apa_csl=COALESCE(?, apa_csl), "
                              "updated_at=?, rev=?, device=? WHERE note_id=?",
                              (body_html, body_text, apa_text, apa_csl, at, rev, self.device(), nid))
        self.conn.execute("INSERT INTO note_days(note_id, day, first_at, last_at, saves) VALUES(?,?,?,?,1) "
                          "ON CONFLICT(note_id, day) DO UPDATE SET last_at=excluded.last_at, saves=saves+1", (nid, day, at, at))
        nd = self.conn.execute("SELECT COUNT(*) FROM note_days WHERE note_id=?", (nid,)).fetchone()[0]
        self.conn.execute("UPDATE notes SET edit_days=? WHERE note_id=?", (nd, nid))
        self._sync_note_media(nid, body_html)
        row = self.conn.execute("SELECT apa_text, apa_csl FROM notes WHERE note_id=?", (nid,)).fetchone()
        self._fts(nid, body_text, apa_effective(row[0], row[1]), name)   # §7 — 고친 APA 가 없으면 서지에서 만든 꼴로 찾는다
        self.mark_dirty("note:" + nid)
        self.conn.commit()
        return {"rev": rev, "conflict": conflict, "note_id": nid}

    # ── 그림 (§3.1·§9, 261211-57 P3) ──
    def media_dir(self) -> Path:
        return self.path.parent / "media"

    def put_media(self, img) -> dict:
        """QImage → 줄여 굽고 내용 해시 이름 파일로(같은 그림은 한 번만). 반환 {"sha","w","h","ext"}. 배경 줄에서만."""
        from viewer.notes import media
        data, ext, w, h, sha = media.encode(img)
        media.write_media(self.media_dir(), data, ext, sha)
        if not self.readonly:
            self.conn.execute("INSERT OR IGNORE INTO media(sha, ext, bytes, w, h, added_at) VALUES(?,?,?,?,?,?)",
                              (sha, ext, len(data), w, h, time.time()))
            self.conn.commit()
        return {"sha": sha, "w": w, "h": h, "ext": ext}

    def _sync_note_media(self, note_id, html) -> None:
        """본문이 쓰는 그림 목록(note_media) — 지금 판 기준. 옛 판(이력)의 그림 파일은 지우지 않는다(§10)."""
        from viewer.notes import media
        self.conn.execute("DELETE FROM note_media WHERE note_id=?", (note_id,))
        self.conn.executemany("INSERT OR IGNORE INTO note_media(note_id, sha) VALUES(?,?)",
                              [(note_id, s) for s in media.shas_in(html)])

    def cleanup_media(self) -> int:
        """§3.4 '그림 정리 기준' — 어느 노트의 `note_media` 에도, 남은 어느 이력 판에도 없는 그림만 지운다(파일·행).
        배경 줄에서 앱 시작 뒤 한 번(261211-67 K9). 반환 = 지운 그림 수. 읽기만이면 아무것도 지우지 않는다."""
        from viewer.notes import media
        if self.readonly:
            return 0
        self._writable()
        used = {r[0] for r in self.conn.execute("SELECT sha FROM note_media")}
        for (h,) in self.conn.execute("SELECT body_html FROM notes"):
            used.update(media.shas_in(h or ""))
        for body, m in self.conn.execute("SELECT body_html, media FROM revisions"):
            used.update(media.shas_in(_rev_html(body)))
            used.update(s for s in (m or "").split(",") if s)
        folder = self.media_dir()
        fresh = time.time() - 3600                             # 방금 넣고 아직 저장 전인 그림(다른 프로세스 편집기)은 남긴다
        gone = set()
        for sha, added in self.conn.execute("SELECT sha, added_at FROM media").fetchall():
            if sha not in used and float(added or 0) < fresh:
                gone.add(sha)
        if folder.is_dir():
            for f in folder.iterdir():
                sha = f.stem
                try:
                    old = f.stat().st_mtime < fresh
                except OSError:
                    continue
                if f.is_file() and f.suffix.lower() in (".png", ".jpg") and len(sha) >= 16 and sha not in used and old:
                    gone.add(sha)
        n = 0
        for sha in gone:
            for ext in ("png", "jpg"):
                f = folder / ("%s.%s" % (sha, ext))
                try:
                    if f.exists():
                        f.unlink()
                except OSError:
                    continue
            self.conn.execute("DELETE FROM media WHERE sha=?", (sha,))
            n += 1
        self.conn.commit()
        return n

    # ── 지운 노트 (§3.4, 261211-67 K10) ──
    def delete_note(self, note_id: str, at: float = None) -> None:
        """PolyNote [노트 삭제] — `deleted=1` + 동기화에 지움 표시. `NOTE_TRASH_DAYS` 동안 '지운 노트' 에서 되살린다."""
        self._writable()
        at = time.time() if at is None else at
        self.conn.execute("UPDATE notes SET deleted=1, updated_at=?, rev=rev+1 WHERE note_id=?", (at, note_id))
        self.conn.execute("DELETE FROM notes_fts WHERE note_id=?", (note_id,))
        self.mark_dirty("note:" + note_id)
        self.conn.commit()

    def trash(self) -> list:
        """지운 노트 — 지운 차례(최근 먼저). [{"note_id","doc_id","path","name","at"}]."""
        return [dict(r) for r in self.conn.execute(
            "SELECT n.note_id, o.doc_id, o.path, o.name, n.updated_at AS at FROM notes n JOIN docs o ON o.doc_id=n.doc_id "
            "WHERE n.deleted=1 ORDER BY n.updated_at DESC LIMIT ?", (const.NOTE_SEARCH_MAX,))]

    def restore_note(self, note_id: str) -> bool:
        """되살리기 — 그 파일에 이미 다른 노트가 있으면 되살리지 않는다(False, 두 노트가 한 파일에 붙지 않게)."""
        self._writable()
        r = self.conn.execute("SELECT doc_id, body_text, apa_text, apa_csl FROM notes WHERE note_id=? AND deleted=1",
                              (note_id,)).fetchone()
        if r is None or self.note_for_doc(r["doc_id"]) is not None:
            return False
        self.conn.execute("UPDATE notes SET deleted=0, updated_at=?, rev=rev+1 WHERE note_id=?", (time.time(), note_id))
        name = (self.conn.execute("SELECT name FROM docs WHERE doc_id=?", (r["doc_id"],)).fetchone() or [""])[0]
        self._fts(note_id, r["body_text"], apa_effective(r["apa_text"], r["apa_csl"]), name)
        self.mark_dirty("note:" + note_id)
        self.conn.commit()
        return True

    def purge_trash(self, now: float = None) -> int:
        """`NOTE_TRASH_DAYS` 가 지난 지운 노트의 행을 정리한다(그림은 뒤이은 `cleanup_media` 가 기준대로). 반환 = 정리한 노트 수."""
        if self.readonly:
            return 0
        self._writable()
        now = time.time() if now is None else now
        old = [r[0] for r in self.conn.execute("SELECT note_id FROM notes WHERE deleted=1 AND updated_at<?",
                                               (now - const.NOTE_TRASH_DAYS * 86400,))]
        for nid in old:
            for t in ("note_days", "note_projects", "note_media", "revisions", "notes_fts"):
                self.conn.execute("DELETE FROM %s WHERE note_id=?" % t, (nid,))
            self.conn.execute("DELETE FROM notes WHERE note_id=?", (nid,))
        self.conn.commit()
        return len(old)

    def housekeep(self) -> dict:
        """앱 시작 뒤 한 번(배경 줄) — 지운 노트 정리 → 그림 정리(§3.4)."""
        return {"trash": self.purge_trash(), "media": self.cleanup_media()}

    # ── 원본 없음·다시 잇기 (§3.4·§4.4, 261211-67 K10) ──
    def mark_missing(self, rows) -> list:
        """목록 행마다 원본이 있는지 보고 `docs.missing` 을 맞춘다(배경 줄). 행에 `missing` 칸을 붙여 돌려준다."""
        ch = []
        for r in rows:
            miss = 0 if (r.get("path") and os.path.exists(r["path"])) else 1
            if int(r.get("missing") or 0) != miss:
                ch.append((miss, r["doc_id"]))
            r["missing"] = miss
        if ch and not self.readonly:
            try:
                self._writable()
                self.conn.executemany("UPDATE docs SET missing=? WHERE doc_id=?", ch)
                self.conn.commit()
            except NotesNewer:
                pass
        return rows

    def relink_doc(self, doc_id: str, new_path, fp: str = None) -> bool:
        """[원본 다시 잇기] — 경로를 새 파일로(지문 비교·묻기는 부르는 쪽). 새 자리에 이미 노트가 있으면 False."""
        self._writable()
        if fp is None:
            from viewer.file_fp import fingerprint
            fp = fingerprint(new_path)
        key = norm(new_path)
        other = self.doc_by_key(key)
        if other is not None and other["doc_id"] != doc_id:
            if self.note_for_doc(other["doc_id"]) is not None:
                return False
            self.conn.execute("DELETE FROM docs WHERE doc_id=?", (other["doc_id"],))
        name = Path(str(new_path)).name
        self.conn.execute("UPDATE docs SET key=?, path=?, name=?, fp=?, missing=0, seen_at=? WHERE doc_id=?",
                          (key, str(new_path), name, fp or "", time.time(), doc_id))
        for (nid,) in self.conn.execute("SELECT note_id FROM notes WHERE doc_id=?", (doc_id,)).fetchall():
            self.conn.execute("UPDATE notes_fts SET name=? WHERE note_id=?", (name, nid))
            self.mark_dirty("note:" + nid)
        self.conn.commit()
        return True

    def doc_fp(self, doc_id) -> str:
        r = self.conn.execute("SELECT fp FROM docs WHERE doc_id=?", (doc_id,)).fetchone()
        return (r[0] if r else "") or ""

    def doc_path(self, doc_id):
        r = self.conn.execute("SELECT path FROM docs WHERE doc_id=?", (doc_id,)).fetchone()
        return r[0] if r else None

    # ── PolyNote 목록 (§12.3·§13.1, 261211-57 P5) — 머리 칸만, 쪽 단위 ──
    def list_days(self, limit: int = None, offset: int = 0) -> list:
        """노트를 고친 날(내림차순) — [(day, 노트 수)]."""
        limit = const.NOTE_LIST_PAGE if limit is None else limit
        return [(r[0], r[1]) for r in self.conn.execute(
            "SELECT d.day, COUNT(DISTINCT d.note_id) FROM note_days d JOIN notes n ON n.note_id=d.note_id AND n.deleted=0 "
            "GROUP BY d.day ORDER BY d.day DESC LIMIT ? OFFSET ?", (limit, offset))]

    def docs_on_day(self, day: str) -> list:
        """그날 고친 노트의 파일 — 시각 차례. [{"doc_id","path","name","at"}]."""
        return [dict(r) for r in self.conn.execute(
            "SELECT o.doc_id, o.path, o.name, o.missing, d.last_at AS at FROM note_days d JOIN notes n ON n.note_id=d.note_id AND n.deleted=0 "
            "JOIN docs o ON o.doc_id=n.doc_id WHERE d.day=? ORDER BY d.first_at", (day,))]

    def docs_in_project(self, project_id: str) -> list:
        return [dict(r) for r in self.conn.execute(
            "SELECT o.doc_id, o.path, o.name, o.missing, n.updated_at AS at FROM note_projects p JOIN notes n ON n.note_id=p.note_id AND n.deleted=0 "
            "JOIN docs o ON o.doc_id=n.doc_id WHERE p.project_id=? ORDER BY o.name COLLATE NOCASE", (project_id,))]

    def noted_docs(self, order: str = "name", limit: int = None, offset: int = 0) -> list:
        """노트가 있는 파일 — order 'name'(가나다)·'recent'(최근 수정)."""
        limit = const.NOTE_LIST_PAGE if limit is None else limit
        ob = "n.updated_at DESC" if order == "recent" else "o.name COLLATE NOCASE"
        return [dict(r) for r in self.conn.execute(
            "SELECT o.doc_id, o.path, o.name, o.missing, n.updated_at AS at FROM notes n JOIN docs o ON o.doc_id=n.doc_id "
            "WHERE n.deleted=0 AND (n.body_text<>'' OR n.apa_text<>'') ORDER BY %s LIMIT ? OFFSET ?" % ob, (limit, offset))]

    def search(self, q: str, limit: int = None) -> list:
        """찾기(§12.2 위 찾기 칸) — 본문·APA·이름에서. 낱말마다 앞부분 일치, 결과는 NOTE_SEARCH_MAX 까지."""
        limit = const.NOTE_SEARCH_MAX if limit is None else limit
        words = [w.replace('"', '""') for w in (q or "").split() if w.strip()]
        if not words:
            return []
        expr = " ".join('"%s"*' % w for w in words)
        return [dict(r) for r in self.conn.execute(
            "SELECT o.doc_id, o.path, o.name, o.missing, n.updated_at AS at FROM notes_fts f JOIN notes n ON n.note_id=f.note_id AND n.deleted=0 "
            "JOIN docs o ON o.doc_id=n.doc_id WHERE notes_fts MATCH ? ORDER BY rank LIMIT ?", (expr, limit))]

    def update_project(self, project_id: str, name: str = None, desc_html: str = None) -> None:
        """[고치기] — 이름(대소문자 무시 고유)·주요 내용."""
        self._writable()
        if name is not None:
            name = " ".join(name.split())
            if not name:
                raise ValueError("empty name")
            r = self.conn.execute("SELECT project_id FROM projects WHERE name=? COLLATE NOCASE AND project_id<>?",
                                  (name, project_id)).fetchone()
            if r:
                raise ValueError("duplicate name")
            self.conn.execute("UPDATE projects SET name=?, updated_at=? WHERE project_id=?", (name, time.time(), project_id))
        if desc_html is not None:
            self.conn.execute("UPDATE projects SET desc_html=?, updated_at=? WHERE project_id=?", (desc_html, time.time(), project_id))
        self.mark_dirty("project:" + project_id)
        self.conn.commit()

    # ── 프로젝트 (§8.2, 261211-57 P2) ──
    def list_projects(self) -> list:
        return [dict(r) for r in self.conn.execute(
            "SELECT project_id, name, desc_html FROM projects WHERE deleted=0 ORDER BY name COLLATE NOCASE")]

    def add_project(self, name: str) -> str:
        """이름은 대소문자 무시 고유 — 있으면 그 id(지운 것이면 되살림)."""
        name = " ".join((name or "").split())
        if not name:
            raise ValueError("empty name")
        self._writable()
        r = self.conn.execute("SELECT project_id FROM projects WHERE name=? COLLATE NOCASE", (name,)).fetchone()
        now = time.time()
        if r:
            self.conn.execute("UPDATE projects SET deleted=0, updated_at=? WHERE project_id=?", (now, r[0]))
            pid = r[0]
        else:
            pid = _uid()
            self.conn.execute("INSERT INTO projects(project_id, name, created_at, updated_at, deleted) VALUES(?,?,?,?,0)",
                              (pid, name, now, now))
        self.mark_dirty("project:" + pid)
        self.conn.commit()
        return pid

    def delete_project(self, project_id: str) -> int:
        """지워도 노트는 남고 연결만 끊는다 — 끊은 노트 수(동기화 때 지움을 알리게 행은 deleted 표시로 남김)."""
        self._writable()
        nids = [r[0] for r in self.conn.execute("SELECT note_id FROM note_projects WHERE project_id=?", (project_id,))]
        n = self.conn.execute("DELETE FROM note_projects WHERE project_id=?", (project_id,)).rowcount
        self.conn.execute("UPDATE projects SET deleted=1, updated_at=? WHERE project_id=?", (time.time(), project_id))
        self.mark_dirty("project:" + project_id)
        for nid in nids:
            self.mark_dirty("note:" + nid)
        self.conn.commit()
        return n

    def project_note_count(self, project_id: str) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM note_projects WHERE project_id=?", (project_id,)).fetchone()[0]

    def note_projects(self, note_id: str) -> list:
        if not note_id:
            return []
        return [r[0] for r in self.conn.execute(
            "SELECT np.project_id FROM note_projects np JOIN projects p ON p.project_id=np.project_id "
            "WHERE np.note_id=? AND p.deleted=0 ORDER BY p.name COLLATE NOCASE", (note_id,))]

    def set_note_projects(self, note_id: str, ids) -> None:
        self._writable()
        self.conn.execute("DELETE FROM note_projects WHERE note_id=?", (note_id,))
        self.conn.executemany("INSERT OR IGNORE INTO note_projects(note_id, project_id) VALUES(?,?)",
                              [(note_id, i) for i in dict.fromkeys(ids or [])])
        self.mark_dirty("note:" + note_id)
        self.conn.commit()


def apa_effective(apa_text, apa_csl) -> str:
    """보이는 APA — 사용자가 고친 글(`apa_text`)이 있으면 그것, 없으면 서지(`apa_csl`)로 만든 꼴(§7.1)."""
    if (apa_text or "").strip():
        return apa_text
    if not (apa_csl or "").strip():
        return ""
    from viewer.notes import cite
    return cite.format_apa(cite.loads(apa_csl))


def carry_notes(pairs, copy: bool = False, path=None) -> int:
    """`file_carry.carry_records` 가 부른다(배경) — notes.db 가 없으면 만들지 않고 넘어간다(§4.3)."""
    pairs = [(str(a), str(b)) for a, b in (pairs or []) if a and b]
    p = Path(path) if path else db_path()
    if not pairs or not p.exists():
        return 0
    st = NotesStore(p, create=False)
    n = 0
    try:
        if st.readonly:
            return 0
        for a, b in pairs:
            try:
                if st.carry(norm(a), norm(b), b, copy):
                    n += 1
            except NotesNewer:
                break
            except Exception:
                pass
    finally:
        st.close()
    return n


try:
    from viewer.read_history import HistoryQueue
except Exception:                                            # pragma: no cover — Qt 없는 자식 프로세스
    HistoryQueue = None

if HistoryQueue is not None:
    class NotesQueue(HistoryQueue):
        """노트 배경 줄 하나 — 열람 이력 `HistoryQueue` 와 같은 꼴(`submit(fn, cb)`, cb 는 메인). 응답성 SOT §4.4 감사표 한 행."""

        def __init__(self, parent=None, name: str = "notes"):
            super().__init__(parent)
            try:
                self._th.name = name             # 261211-73 K15: 네트워크 줄은 'notes-net'
            except Exception:
                pass

        def flush(self, timeout: float = const.NOTE_EXIT_FLUSH_S) -> bool:
            return super().flush(timeout)
