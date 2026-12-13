# -*- coding: utf-8 -*-
"""노트 구글 드라이브 동기화 — 앱 폴더(appDataFolder) 기록·받기/올리기·충돌·zip 백업 (노트 SOT §14, 261211-57 P6).

★ 켰을 때만(`notes.sync`, 기본 끔). 꺼져 있으면 이 모듈은 들여오지도 않는다(네트워크 없음).
★ 배경 스레드에서만 — 메인은 notes.db 를 열지 않는다. 프로세스 사이(본 뷰어·PolyNote)는 `notes_sync.lock`(QLockFile)으로 한 번에 하나.
★ 아무것도 잃지 않는다(N3) — 양쪽에서 고친 노트는 늦은 판이 노트, 다른 판은 이력 'conflict'(상대 PC 이름)에.
★ 노트 글·경로·토큰은 로그에 싣지 않는다(갈래만).

드라이브는 `Transport` 하나로 본다 — 실제 `DriveTransport`(Drive v3 REST), 검사·두 설정 폴더 손 확인은 `FolderTransport`
(환경 변수 `POLYPDF_FAKE_NOTE_DRIVE=<폴더>` — 구글 계정 없이 같은 폴더를 두 PC 의 드라이브처럼).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path

from viewer.i18n import tr
from viewer.notes import const

SCOPE_APPDATA = "https://www.googleapis.com/auth/drive.appdata"   # 앱 폴더만(비민감 범위, §14.1)
TOKEN_FILE = "notes_google.json"
FAKE_ENV = "POLYPDF_FAKE_NOTE_DRIVE"
LOCK_NAME = "notes_sync.lock"
MANIFEST = "manifest.json"
DRIVE_BASE = "https://www.googleapis.com/drive/v3"
UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
HTTP_TIMEOUT = 30

META_TOKEN = "sync_page_token"       # changes.list 다음 쪽 토큰
META_DONE = "sync_done"              # 이 PC 가 한 번이라도 동기화했는지(클라이언트가 바뀌어 앱 폴더가 비어 보일 때 알아보기)
META_FP = "sync_client_fp"

_NOTE_RE = re.compile(r"^note-([0-9a-f]{32})\.json$")
_PROJ_RE = re.compile(r"^project-([0-9a-f]{32})\.json$")
_MEDIA_RE = re.compile(r"^media-([0-9a-f]{40})\.(png|jpg)$")
_FILE_RE = re.compile(r"^[0-9a-f]{40}\.(png|jpg)$")      # notes\media 안 그림 파일(내용 sha1 이름 — media.encode)


class SyncError(Exception):
    """동기화를 이번 차례 그만둔 까닭 — 글은 갈래만."""


class ClientChanged(SyncError):
    """이 PC 는 동기화한 적이 있는데 앱 폴더에 manifest 가 없다 — 다른 구글 클라이언트로 연결된 것 같다(§14.2 ★ 위험). 묻기 전에는 올리지 않는다."""


def _log(msg: str) -> None:
    try:
        from viewer import settings_store
        settings_store._log_error("[notes-sync] " + msg)
    except Exception:
        pass


# ── 드라이브 ──
class Transport:
    """앱 폴더 하나. 파일 = {"id","name","version"}(version 은 글자 — 바뀔 때마다 달라짐)."""

    def list_all(self) -> list: raise NotImplementedError
    def start_token(self) -> str: raise NotImplementedError
    def changes(self, token: str) -> tuple: raise NotImplementedError   # ([{"id","name","version","removed"}], 새 토큰)
    def get(self, fid: str) -> bytes: raise NotImplementedError
    def meta(self, fid: str) -> dict: raise NotImplementedError        # 없으면 None
    def create(self, name: str, data: bytes) -> dict: raise NotImplementedError
    def update(self, fid: str, data: bytes) -> dict: raise NotImplementedError
    def delete(self, fid: str) -> None: raise NotImplementedError


class FolderTransport(Transport):
    """가짜 드라이브 — 폴더 하나(검사·두 설정 폴더 손 확인). 프로세스 둘이 함께 써도 되게 잠금 파일로 한 번에 하나."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.calls = []                                  # 검사가 보는 호출 기록(이름만)

    def _locked(self, fn):
        lk = self.root / ".lock"
        t0 = time.monotonic()
        while True:
            try:
                fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                if time.monotonic() - t0 > 10:
                    try:
                        lk.unlink()
                    except OSError:
                        pass
                time.sleep(0.02)
        try:
            return fn()
        finally:
            os.close(fd)
            try:
                lk.unlink()
            except OSError:
                pass

    def _idx(self) -> dict:
        try:
            return json.loads((self.root / "index.json").read_text(encoding="utf-8"))
        except Exception:
            return {"files": {}, "log": [], "seq": 0}

    def _save(self, idx) -> None:
        tmp = self.root / "index.json.part"
        tmp.write_text(json.dumps(idx), encoding="utf-8")
        os.replace(str(tmp), str(self.root / "index.json"))

    def list_all(self):
        self.calls.append("list")
        return [dict(v, id=k) for k, v in self._idx()["files"].items()]

    def start_token(self):
        return str(self._idx()["seq"])

    def changes(self, token):
        self.calls.append("changes")
        idx = self._idx()
        seen, out = set(), []
        for seq, fid, removed in reversed(idx["log"]):
            if seq <= int(token or 0) or fid in seen:
                continue
            seen.add(fid)
            f = idx["files"].get(fid)
            out.append({"id": fid, "name": (f or {}).get("name", ""), "version": (f or {}).get("version", ""),
                        "removed": bool(removed or f is None)})
        return list(reversed(out)), str(idx["seq"])

    def get(self, fid):
        self.calls.append("get")
        return (self.root / (fid + ".bin")).read_bytes()

    def meta(self, fid):
        f = self._idx()["files"].get(fid)
        return dict(f, id=fid) if f else None

    def _put(self, fid, name, data):
        def run():
            idx = self._idx()
            idx["seq"] += 1
            (self.root / (fid + ".bin")).write_bytes(data)
            idx["files"][fid] = {"name": name, "version": str(idx["seq"])}
            idx["log"].append([idx["seq"], fid, False])
            self._save(idx)
            return {"id": fid, "name": name, "version": str(idx["seq"])}
        return self._locked(run)

    def create(self, name, data):
        self.calls.append("create:" + name)
        return self._put(uuid.uuid4().hex, name, data)

    def update(self, fid, data):
        self.calls.append("update")
        f = self._idx()["files"].get(fid)
        if f is None:
            raise SyncError("gone")
        return self._put(fid, f["name"], data)

    def delete(self, fid):
        self.calls.append("delete")

        def run():
            idx = self._idx()
            if idx["files"].pop(fid, None) is not None:
                idx["seq"] += 1
                idx["log"].append([idx["seq"], fid, True])
                self._save(idx)
            try:
                (self.root / (fid + ".bin")).unlink()
            except OSError:
                pass
        self._locked(run)


class DriveTransport(Transport):
    """구글 드라이브 v3 앱 폴더(`spaces=appDataFolder`). `token()` 은 접근 토큰을 돌려주는 함수(gauth)."""

    def __init__(self, token):
        self.token = token

    def _req(self, method, url, data=None, ctype=None, raw=False):
        h = {"Authorization": "Bearer " + self.token()}
        if ctype:
            h["Content-Type"] = ctype
        req = urllib.request.Request(url, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                b = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise SyncError("http %d" % e.code)
        except Exception as e:
            raise SyncError(type(e).__name__)
        return b if raw else json.loads(b.decode("utf-8") or "{}")

    def list_all(self):
        out, page = [], ""
        while True:
            q = {"spaces": "appDataFolder", "pageSize": 1000, "fields": "nextPageToken,files(id,name,version)"}
            if page:
                q["pageToken"] = page
            r = self._req("GET", DRIVE_BASE + "/files?" + urllib.parse.urlencode(q)) or {}
            out += [{"id": f["id"], "name": f.get("name", ""), "version": str(f.get("version", ""))} for f in r.get("files", [])]
            page = r.get("nextPageToken")
            if not page:
                return out

    def start_token(self):
        r = self._req("GET", DRIVE_BASE + "/changes/startPageToken?" + urllib.parse.urlencode({"spaces": "appDataFolder"})) or {}
        return str(r.get("startPageToken") or "")

    def changes(self, token):
        out, page = [], token
        while True:
            q = {"pageToken": page, "spaces": "appDataFolder", "pageSize": 1000,
                 "fields": "nextPageToken,newStartPageToken,changes(fileId,removed,file(id,name,version,trashed))"}
            r = self._req("GET", DRIVE_BASE + "/changes?" + urllib.parse.urlencode(q)) or {}
            for c in r.get("changes", []):
                f = c.get("file") or {}
                out.append({"id": c.get("fileId", ""), "name": f.get("name", ""), "version": str(f.get("version", "")),
                            "removed": bool(c.get("removed") or f.get("trashed"))})
            if r.get("newStartPageToken"):
                return out, str(r["newStartPageToken"])
            page = r.get("nextPageToken")
            if not page:
                return out, token

    def get(self, fid):
        b = self._req("GET", DRIVE_BASE + "/files/%s?alt=media" % urllib.parse.quote(fid), raw=True)
        if b is None:
            raise SyncError("gone")
        return b

    def meta(self, fid):
        r = self._req("GET", DRIVE_BASE + "/files/%s?fields=id,name,version" % urllib.parse.quote(fid))
        return None if r is None else {"id": r["id"], "name": r.get("name", ""), "version": str(r.get("version", ""))}

    def create(self, name, data):
        bnd = "polynote" + uuid.uuid4().hex
        meta = json.dumps({"name": name, "parents": ["appDataFolder"]}).encode("utf-8")
        body = (b"--" + bnd.encode() + b"\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n" + meta +
                b"\r\n--" + bnd.encode() + b"\r\nContent-Type: application/octet-stream\r\n\r\n" + data +
                b"\r\n--" + bnd.encode() + b"--\r\n")
        r = self._req("POST", UPLOAD_BASE + "/files?uploadType=multipart&fields=id,name,version", body,
                      "multipart/related; boundary=" + bnd) or {}
        return {"id": r.get("id", ""), "name": name, "version": str(r.get("version", ""))}

    def update(self, fid, data):
        r = self._req("PATCH", UPLOAD_BASE + "/files/%s?uploadType=media&fields=id,name,version" % urllib.parse.quote(fid),
                      data, "application/octet-stream")
        if r is None:
            raise SyncError("gone")
        return {"id": r.get("id", fid), "name": r.get("name", ""), "version": str(r.get("version", ""))}

    def delete(self, fid):
        self._req("DELETE", DRIVE_BASE + "/files/%s" % urllib.parse.quote(fid), raw=True)


# ── 연결 (gauth 공용, §14.2) ──
def _conf() -> dict:
    from viewer import gauth
    return {"auth": gauth.AUTH_URL, "token": gauth.TOKEN_URL, "revoke": gauth.REVOKE_URL,
            "post": gauth.post, "token_path": lambda: gauth.settings_dir() / TOKEN_FILE}


_CLIENT = None


def auth():
    """노트 몫 `gauth.Client`(토큰 파일 notes_google.json) — 처음 부를 때 만든다."""
    global _CLIENT
    if _CLIENT is None:
        from viewer import gauth
        _CLIENT = gauth.Client(_conf, (SCOPE_APPDATA,), lambda: tr("로그인이 끝났습니다 — 이 창을 닫고 PolyPinax 로 돌아가세요."))
    return _CLIENT


def scopes() -> list:
    from viewer import gauth
    return [SCOPE_APPDATA] + list(gauth.SCOPE_ID)


def transport():
    """지금 쓸 드라이브 — 가짜 폴더(환경 변수)가 있으면 그것, 아니면 연결돼 있을 때만 실제 드라이브. 연결이 없으면 None."""
    fake = os.environ.get(FAKE_ENV, "").strip()
    if fake:
        return FolderTransport(fake)
    a = auth()
    if not a.connected():
        return None
    from viewer import gauth
    cid, sec = gauth.shared_client()
    return DriveTransport(lambda: a.access_token(cid, sec))


def connected() -> bool:
    return bool(os.environ.get(FAKE_ENV, "").strip()) or auth().connected()


# ── 기록 꼴 (§14.3) ──
def _hash(d: dict) -> str:
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def note_record(st, nid: str) -> dict:
    n = st.conn.execute("SELECT * FROM notes WHERE note_id=?", (nid,)).fetchone()
    if n is None:
        return None
    d = st.conn.execute("SELECT name, fp, pages FROM docs WHERE doc_id=?", (n["doc_id"],)).fetchone()
    days = [r[0] for r in st.conn.execute("SELECT day FROM note_days WHERE note_id=? ORDER BY day", (nid,))]
    projs = [r[0] for r in st.conn.execute("SELECT project_id FROM note_projects WHERE note_id=? ORDER BY project_id", (nid,))]
    return {"fmt": const.NOTE_SYNC_FMT, "note_id": nid,
            "doc": {"name": d["name"] if d else "", "fp": d["fp"] if d else "", "pages": int(d["pages"] or 0) if d else 0},
            "body_html": n["body_html"] or "", "apa_csl": n["apa_csl"] or "", "apa_text": n["apa_text"] or "",
            "created_at": float(n["created_at"] or 0), "updated_at": float(n["updated_at"] or 0),
            "edit_days": int(n["edit_days"] or 0), "note_days": days, "projects": projs,
            "rev": int(n["rev"] or 0), "device": n["device"] or "", "deleted": int(n["deleted"] or 0)}


def _note_key(rec: dict) -> dict:
    """충돌·같음 판정에 쓰는 칸(날짜 목록·판 번호·기기는 빼고 — 받은 뒤 합치면 달라지는 것)."""
    return {k: rec.get(k) for k in ("body_html", "apa_csl", "apa_text", "updated_at", "projects", "deleted")}


def project_record(st, pid: str) -> dict:
    p = st.conn.execute("SELECT * FROM projects WHERE project_id=?", (pid,)).fetchone()
    if p is None:
        return None
    return {"fmt": const.NOTE_SYNC_FMT, "project_id": pid, "name": p["name"], "desc_html": p["desc_html"] or "",
            "created_at": float(p["created_at"] or 0), "updated_at": float(p["updated_at"] or 0), "deleted": int(p["deleted"] or 0)}


def _proj_key(rec: dict) -> dict:
    return {k: rec.get(k) for k in ("name", "desc_html", "updated_at", "deleted")}


def device_name() -> str:
    """충돌 이력에 남기는 '상대 PC 이름' — 컴퓨터 이름(사람 이름·계정은 싣지 않음)."""
    return os.environ.get("COMPUTERNAME") or "PC"


class Syncer:
    """한 차례 = 받기 → 올리기(올리기 직전 판이 바뀌었으면 한 번 더 받기). `run()` 반환 = 세기."""

    def __init__(self, st, tr_: Transport, client_fp: str = "", now=time.time):
        self.st = st
        self.tr = tr_
        self.client_fp = client_fp
        self.now = now
        self.stats = {"down": 0, "up": 0, "conflict": 0, "media_up": 0, "media_down": 0, "skipped_newer": 0, "deleted": 0}
        self.changed_docs = set()                        # 받아서 바뀐 노트의 doc_id — 열린 노트를 다시 읽게
        self._pending_media = []                         # 261211-73 K16: 받은 노트의 그림 — 그 기록을 커밋한 뒤 트랜잭션 밖에서 내려받는다

    # meta·sync 표
    def _meta(self, k, default=""):
        r = self.st.conn.execute("SELECT value FROM meta WHERE key=?", (k,)).fetchone()
        return r[0] if r else default

    def _set_meta(self, k, v):
        self.st.conn.execute("INSERT INTO meta(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))

    def _srow(self, item):
        r = self.st.conn.execute("SELECT * FROM sync WHERE item=?", (item,)).fetchone()
        return dict(r) if r else None

    def _set_srow(self, item, remote_id=None, remote_ver=None, base_hash=None, dirty=None):
        cur = self._srow(item) or {"remote_id": "", "remote_ver": "", "base_hash": "", "dirty": 0}
        self.st.conn.execute(
            "INSERT INTO sync(item, remote_id, remote_ver, base_rev, base_hash, dirty) VALUES(?,?,?,0,?,?) "
            "ON CONFLICT(item) DO UPDATE SET remote_id=excluded.remote_id, remote_ver=excluded.remote_ver, "
            "base_hash=excluded.base_hash, dirty=excluded.dirty",
            (item, cur["remote_id"] if remote_id is None else remote_id, cur["remote_ver"] if remote_ver is None else remote_ver,
             cur["base_hash"] if base_hash is None else base_hash, cur["dirty"] if dirty is None else int(dirty)))

    # ── 차례 ──
    def _w(self) -> None:
        """쓰기 묶음마다 처음에 판을 다시 읽는다(노트 SOT §3.5 '두 프로세스'·릴리스 SOT §2.4 ⑥, 261211-67 K2) —
        다른 프로세스가 판을 올렸으면 이 쓰기를 하지 않고 차례를 멈춘다(새 판 앱이 다시 맞춘다)."""
        from viewer.notes.store import NotesNewer
        try:
            self.st._writable()
        except NotesNewer:
            raise SyncError("readonly")

    def run(self) -> dict:
        try:
            self._w()
            self._manifest()
            self.pull()
            for _ in range(2):
                if self.push():
                    break
                self.pull()                               # 올리기 직전 드라이브 판이 바뀜 — 받고 다시
            self._w()
            self._set_meta(META_DONE, "1")
            self.st.conn.commit()
        except SyncError:
            try:
                self.st.conn.rollback()
            except Exception:
                pass
            raise
        return dict(self.stats)

    def _manifest(self) -> None:
        r = self._srow("manifest")
        if r and r.get("remote_id") and self.tr.meta(r["remote_id"]):
            return
        m = [f for f in self.tr.list_all() if f["name"] == MANIFEST]
        if m:
            self._set_srow("manifest", m[0]["id"], m[0]["version"], "", 0)
            self.st.conn.commit()                         # K16: manifest 를 받는 HTTP 앞에서 트랜잭션을 닫는다
            try:
                d = json.loads(self.tr.get(m[0]["id"]).decode("utf-8"))
                if int(d.get("fmt") or 0) > const.NOTE_SYNC_FMT:
                    raise SyncError("newer manifest")
            except SyncError:
                raise
            except Exception:
                pass
            return
        if self._meta(META_DONE) == "1":
            raise ClientChanged("no manifest")
        self._w()
        from viewer import __version__
        body = json.dumps({"fmt": const.NOTE_SYNC_FMT, "app": __version__, "client": self.client_fp}).encode("utf-8")
        f = self.tr.create(MANIFEST, body)
        self._set_srow("manifest", f["id"], f["version"], "", 0)
        self._set_meta(META_FP, self.client_fp)
        self.st.conn.commit()

    def pull(self) -> None:
        tok = self._meta(META_TOKEN)
        if not tok:
            new_tok = self.tr.start_token()              # 목록보다 먼저 — 그사이 바뀐 것을 놓치지 않게
            items = [dict(f, removed=False) for f in self.tr.list_all()]
        else:
            items, new_tok = self.tr.changes(tok)
        self._w()
        media = {}
        for f in items:
            m = _MEDIA_RE.match(f.get("name") or "")
            if m and not f.get("removed"):
                media[m.group(1)] = f
                self._set_srow("media:" + m.group(1), f["id"], f["version"], "", 0)
        self.st.conn.commit()
        # 261211-73 K16(응답성 SOT §4.4, 노트 SOT §14.4 의 2): 기록마다 커밋 — HTTP(_load·그림)를 트랜잭션 안에서 부르지 않는다
        for f in items:                                   # 프로젝트 먼저(노트가 가리키는 id 가 있게)
            if _PROJ_RE.match(f.get("name") or "") and not f.get("removed"):
                self._recv_project(f)
                self._commit_rec()
        for f in items:
            name = f.get("name") or ""
            if _NOTE_RE.match(name) and not f.get("removed"):
                self._recv_note(f)
                self._commit_rec()
            elif f.get("removed"):
                self._w()
                self._forget(f["id"])
                self._commit_rec()
        self._w()
        self._set_meta(META_TOKEN, new_tok)
        self.st.conn.commit()

    def _commit_rec(self) -> None:
        """받은 기록 하나를 커밋하고, 그 기록이 가리킨 그림을 트랜잭션 밖에서 내려받는다(그림마다 커밋)."""
        self.st.conn.commit()
        todo, self._pending_media = self._pending_media, []
        for html in todo:
            self._fetch_media(html)

    def _forget(self, fid) -> None:
        """드라이브에서 파일이 사라짐([드라이브의 노트 지우기]·다른 PC 의 합침) — 이 PC 노트는 그대로, 다음에 고치면 새로 올림."""
        self.st.conn.execute("UPDATE sync SET remote_id='', remote_ver='', dirty=1 WHERE remote_id=? AND item<>'manifest'", (fid,))

    def _load(self, f) -> dict:
        try:
            d = json.loads(self.tr.get(f["id"]).decode("utf-8"))
        except SyncError:
            raise
        except Exception:
            _log("bad record")
            return None
        if int(d.get("fmt") or 0) > const.NOTE_SYNC_FMT:
            self.stats["skipped_newer"] += 1
            return None
        return d

    # ── 받은 프로젝트 ──
    def _recv_project(self, f) -> None:
        pid = _PROJ_RE.match(f["name"]).group(1)
        item = "project:" + pid
        s = self._srow(item)
        if s and s.get("remote_ver") == f["version"]:
            return
        rec = self._load(f)
        if rec is not None:
            self._w()
        if rec is None:
            return
        loc = project_record(self.st, pid)
        dirty = bool(s and s.get("dirty"))
        if loc is not None and dirty and float(loc["updated_at"]) >= float(rec.get("updated_at") or 0):
            self._set_srow(item, f["id"], f["version"], _hash(_proj_key(rec)), 1)     # 이 PC 판이 늦다 — 올림
            return
        name = " ".join(str(rec.get("name") or "").split()) or pid[:8]
        clash = self.st.conn.execute("SELECT project_id FROM projects WHERE name=? COLLATE NOCASE AND project_id<>?",
                                     (name, pid)).fetchone()
        if clash:                                          # 두 PC 가 따로 같은 이름을 만들었다 — 이름 뒤에 기기 표시
            name = "%s (%s)" % (name, str(rec.get("device") or device_name())[:16] or "2")
        self.st.conn.execute(
            "INSERT INTO projects(project_id, name, desc_html, created_at, updated_at, deleted) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(project_id) DO UPDATE SET name=excluded.name, desc_html=excluded.desc_html, "
            "updated_at=excluded.updated_at, deleted=excluded.deleted",
            (pid, name, rec.get("desc_html") or "", float(rec.get("created_at") or 0), float(rec.get("updated_at") or 0),
             int(rec.get("deleted") or 0)))
        if int(rec.get("deleted") or 0):
            self.st.conn.execute("DELETE FROM note_projects WHERE project_id=?", (pid,))
        self._set_srow(item, f["id"], f["version"], _hash(_proj_key(project_record(self.st, pid))), 0)
        self.stats["down"] += 1

    # ── 받은 노트 (§14.4 의 2·3, §14.5) ──
    def _doc_for(self, rec) -> str:
        d = rec.get("doc") or {}
        fp = str(d.get("fp") or "")
        if fp:
            r = self.st.conn.execute("SELECT doc_id FROM docs WHERE fp=? ORDER BY seen_at DESC LIMIT 1", (fp,)).fetchone()
            if r:
                return r[0]
        did = uuid.uuid4().hex                              # 원본 없음 — 같은 지문 PDF 를 처음 열 때 이어진다(§4.4)
        self.st.conn.execute("INSERT INTO docs(doc_id, key, path, fp, name, pages, missing, seen_at) VALUES(?,?,?,?,?,?,1,?)",
                             (did, "sync:" + did, "", fp, str(d.get("name") or ""), int(d.get("pages") or 0), 0))
        return did

    def _write_note(self, nid, doc_id, rec, keep_days=True) -> None:
        st = self.st
        cur = st.conn.execute("SELECT * FROM notes WHERE note_id=?", (nid,)).fetchone()
        if cur is None:
            st.conn.execute(
                "INSERT INTO notes(note_id, doc_id, body_html, body_text, apa_csl, apa_text, created_at, updated_at, edit_days, rev, device, deleted) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (nid, doc_id, rec["body_html"], _text(rec["body_html"]), rec.get("apa_csl") or "", rec.get("apa_text") or "",
                 float(rec.get("created_at") or 0), float(rec.get("updated_at") or 0), 0, 1, rec.get("device") or "",
                 int(rec.get("deleted") or 0)))
        else:
            st.conn.execute("UPDATE notes SET body_html=?, body_text=?, apa_csl=?, apa_text=?, updated_at=?, rev=rev+1, device=?, "
                            "deleted=? WHERE note_id=?",
                            (rec["body_html"], _text(rec["body_html"]), rec.get("apa_csl") or "", rec.get("apa_text") or "",
                             float(rec.get("updated_at") or 0), rec.get("device") or "", int(rec.get("deleted") or 0), nid))
        for day in rec.get("note_days") or []:
            st.conn.execute("INSERT OR IGNORE INTO note_days(note_id, day, first_at, last_at, saves) VALUES(?,?,?,?,0)",
                            (nid, str(day), float(rec.get("updated_at") or 0), float(rec.get("updated_at") or 0)))
        nd = st.conn.execute("SELECT COUNT(*) FROM note_days WHERE note_id=?", (nid,)).fetchone()[0]
        st.conn.execute("UPDATE notes SET edit_days=? WHERE note_id=?", (nd, nid))
        live = {r[0] for r in st.conn.execute("SELECT project_id FROM projects WHERE deleted=0")}
        st.conn.execute("DELETE FROM note_projects WHERE note_id=?", (nid,))
        st.conn.executemany("INSERT OR IGNORE INTO note_projects(note_id, project_id) VALUES(?,?)",
                            [(nid, p) for p in rec.get("projects") or [] if p in live])
        st._sync_note_media(nid, rec["body_html"])
        name = (st.conn.execute("SELECT name FROM docs WHERE doc_id=?", (doc_id,)).fetchone() or [""])[0]
        from viewer.notes.store import apa_effective
        st._fts(nid, _text(rec["body_html"]), apa_effective(rec.get("apa_text"), rec.get("apa_csl")), name)
        self._pending_media.append(rec["body_html"])      # K16: 커밋 뒤 `_commit_rec` 가 내려받는다
        self.changed_docs.add(doc_id)

    def _fetch_media(self, html) -> None:
        from viewer.notes import media
        mdir = self.st.media_dir()
        for sha in media.shas_in(html):
            if media.find_media(mdir, sha):
                continue
            s = self._srow("media:" + sha)
            if not s or not s.get("remote_id"):
                hit = [f for f in self.tr.list_all() if (_MEDIA_RE.match(f["name"]) or [None, None])[1] == sha] if s is None else []
                if not hit:
                    continue
                s = {"remote_id": hit[0]["id"]}
                self._set_srow("media:" + sha, hit[0]["id"], hit[0]["version"], "", 0)
                self.st.conn.commit()                     # K16: 다음 HTTP 앞에서 트랜잭션을 닫는다
            data = self.tr.get(s["remote_id"])
            ext = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
            if hashlib.sha1(data).hexdigest() != sha:            # 내용 주소 — 다르면 쓰지 않는다
                _log("media hash mismatch")
                continue
            media.write_media(mdir, data, ext, sha)
            self._w()
            self.st.conn.execute("INSERT OR IGNORE INTO media(sha, ext, bytes, w, h, added_at) VALUES(?,?,?,0,0,?)",
                                 (sha, ext, len(data), time.time()))
            self.st.conn.commit()                         # K16: 그림 줄마다 — 다음 그림의 HTTP 동안 잠그지 않게
            self.stats["media_down"] += 1

    def _recv_note(self, f) -> None:
        rid = _NOTE_RE.match(f["name"]).group(1)
        item = "note:" + rid
        s = self._srow(item)
        if s and s.get("remote_ver") == f["version"]:
            return                                          # 이 PC 가 올린 판 그대로
        rec = self._load(f)
        if rec is None:
            return
        self._w()
        rec.setdefault("body_html", "")
        loc = note_record(self.st, rid)
        if loc is None:
            doc_id = self._doc_for(rec)
            other = self.st.conn.execute("SELECT note_id FROM notes WHERE doc_id=? AND deleted=0 AND note_id<>?",
                                         (doc_id, rid)).fetchone()
            if other is not None and not int(rec.get("deleted") or 0):
                self._merge_same_doc(rid, rec, f, other[0], doc_id)
                return
            if int(rec.get("deleted") or 0):
                self._set_srow(item, f["id"], f["version"], _hash(_note_key(rec)), 0)
                return
            self._write_note(rid, doc_id, rec)
            self._set_srow(item, f["id"], f["version"], _hash(_note_key(note_record(self.st, rid))), 0)
            self.stats["down"] += 1
            return
        dirty = bool(s and s.get("dirty")) or s is None
        doc_id = self.st.conn.execute("SELECT doc_id FROM notes WHERE note_id=?", (rid,)).fetchone()[0]
        if not dirty or _note_key(loc) == _note_key(rec):
            if loc["body_html"] and loc["body_html"] != rec["body_html"]:
                from viewer.notes.store import day_of
                if day_of(float(loc["updated_at"] or 0)) != day_of(self.now()):
                    self.st.add_revision(rid, "day", loc["body_html"], loc["apa_text"], self.now())
            self._write_note(rid, doc_id, rec)
            self._set_srow(item, f["id"], f["version"], _hash(_note_key(note_record(self.st, rid))), 0)
            self.stats["down"] += 1
            return
        self._conflict(rid, doc_id, loc, rec, f)

    def _conflict(self, rid, doc_id, loc, rec, f) -> None:
        """양쪽에서 고침 — 늦은 판이 노트, 다른 판은 이력 'conflict'(상대 PC 이름). 지움 vs 고침은 고친 쪽(§14.5)."""
        item = "note:" + rid
        l_del, r_del = int(loc["deleted"] or 0), int(rec.get("deleted") or 0)
        if l_del != r_del:
            local_wins = not l_del
        else:
            local_wins = float(loc["updated_at"] or 0) >= float(rec.get("updated_at") or 0)
        self.stats["conflict"] += 1
        if local_wins:
            if rec.get("body_html") and not r_del:
                self._conflict_rev(rid, rec["body_html"], rec.get("apa_text") or "", rec.get("device") or "")
            for day in rec.get("note_days") or []:
                self.st.conn.execute("INSERT OR IGNORE INTO note_days(note_id, day, first_at, last_at, saves) VALUES(?,?,?,?,0)",
                                     (rid, str(day), float(rec.get("updated_at") or 0), float(rec.get("updated_at") or 0)))
            self._set_srow(item, f["id"], f["version"], _hash(_note_key(rec)), 1)    # 드라이브 판을 알고 있다 — 이 PC 판을 올림
        else:
            if loc["body_html"] and not l_del:
                self._conflict_rev(rid, loc["body_html"], loc["apa_text"] or "", device_name())
            self._write_note(rid, doc_id, rec)
            self._set_srow(item, f["id"], f["version"], _hash(_note_key(note_record(self.st, rid))), 0)
            self.stats["down"] += 1
        self.changed_docs.add(doc_id)

    def _conflict_rev(self, nid, body, apa, dev) -> None:
        rv = self.st.add_revision(nid, "conflict", body, apa, self.now())
        self.st.conn.execute("UPDATE revisions SET device=? WHERE rev_id=?", (str(dev or "")[:64], rv))

    def _merge_same_doc(self, rid, rec, f, lid, doc_id) -> None:
        """두 PC 가 같은 PDF 에 따로 처음 노트를 만들었다 — 작은 id 하나로 합친다(양쪽이 같은 답 → 오가지 않음).
        본문은 늦은 판, 다른 판은 이력 'conflict'. 진 id 의 드라이브 기록은 지움 표시로 올린다."""
        loc = note_record(self.st, lid)
        keep, lose = (rid, lid) if rid < lid else (lid, rid)
        r_late = float(rec.get("updated_at") or 0) > float(loc["updated_at"] or 0)
        win_rec, lose_rec = (rec, loc) if r_late else (loc, rec)
        self.stats["conflict"] += 1
        if keep == lid:                                    # 이 PC 노트가 남는다
            if r_late:
                self._conflict_rev(lid, loc["body_html"], loc["apa_text"], device_name())
                self._write_note(lid, doc_id, dict(rec, note_id=lid))
            elif rec.get("body_html"):
                self._conflict_rev(lid, rec["body_html"], rec.get("apa_text") or "", rec.get("device") or "")
            self.st.mark_dirty("note:" + lid)
            tomb = dict(rec, deleted=1, updated_at=self.now(), body_html="", apa_csl="", apa_text="")   # 진 쪽 기록 — 지움으로
            body = json.dumps(tomb, ensure_ascii=False).encode("utf-8")
            g = self.tr.update(f["id"], body)
            self._set_srow("note:" + rid, f["id"], g["version"], _hash(_note_key(tomb)), 0)
        else:                                              # 받은 id 가 남는다 — 이 PC 노트를 그 id 로
            self._rename_note(lid, rid)
            self._write_note(rid, doc_id, win_rec if r_late else dict(loc, note_id=rid))
            if lose_rec.get("body_html"):
                dev = device_name() if r_late else (rec.get("device") or "")
                self._conflict_rev(rid, lose_rec["body_html"], lose_rec.get("apa_text") or "", dev)
            self._set_srow("note:" + rid, f["id"], f["version"], _hash(_note_key(rec)), 1 if not r_late else 0)
            old = self._srow("note:" + lose)
            if old and old.get("remote_id"):               # 이 PC 가 옛 id 로 올린 적이 있다 — 지움 표시로
                tomb = dict(loc, note_id=lose, deleted=1, updated_at=self.now(), body_html="", apa_csl="", apa_text="")
                try:
                    self.tr.update(old["remote_id"], json.dumps(tomb, ensure_ascii=False).encode("utf-8"))
                except SyncError:
                    pass
            self.st.conn.execute("DELETE FROM sync WHERE item=?", ("note:" + lose,))
        self.changed_docs.add(doc_id)

    def _rename_note(self, old, new) -> None:
        c = self.st.conn
        for t in ("notes", "note_days", "note_projects", "note_media", "revisions"):
            c.execute("UPDATE %s SET note_id=? WHERE note_id=?" % t, (new, old))
        c.execute("DELETE FROM notes_fts WHERE note_id=?", (old,))

    # ── 올리기 (§14.4 의 4) — 그림 먼저, 노트 나중 ──
    def push(self) -> bool:
        """올림. 드라이브 판이 그사이 바뀐 기록을 만나면 False(받기 뒤 다시)."""
        rows = [r[0] for r in self.st.conn.execute(
            "SELECT item FROM sync WHERE dirty=1 AND (item LIKE 'project:%' OR item LIKE 'note:%') "
            "ORDER BY CASE WHEN item LIKE 'project:%' THEN 0 ELSE 1 END LIMIT ?", (const.NOTE_SYNC_BATCH,))]
        for item in rows:
            self._w()
            kind, xid = item.split(":", 1)
            rec = project_record(self.st, xid) if kind == "project" else note_record(self.st, xid)
            if rec is None:
                self.st.conn.execute("DELETE FROM sync WHERE item=?", (item,))
                self.st.conn.commit()                     # K16: 다음 기록의 HTTP 앞에서 닫는다
                continue
            if kind == "note":
                if not rec["body_html"] and not rec["apa_text"] and not rec["apa_csl"] and not rec["deleted"]:
                    self._set_srow(item, dirty=0)          # 빈 노트는 올리지 않는다
                    self.st.conn.commit()
                    continue
                self._push_media(rec["body_html"])
            s = self._srow(item) or {}
            body = json.dumps(rec, ensure_ascii=False).encode("utf-8")
            if s.get("remote_id"):
                m = self.tr.meta(s["remote_id"])
                if m is not None and str(m.get("version")) != str(s.get("remote_ver")):
                    self.st.conn.commit()
                    return False
                f = self.tr.update(s["remote_id"], body) if m is not None else self.tr.create("%s-%s.json" % (kind, xid), body)
            else:
                f = self.tr.create("%s-%s.json" % (kind, xid), body)
            key = _proj_key(rec) if kind == "project" else _note_key(rec)
            self._set_srow(item, f["id"], f["version"], _hash(key), 0)
            self.st.conn.commit()
            self.stats["up"] += 1
        return True

    def _push_media(self, html) -> None:
        from viewer.notes import media
        mdir = self.st.media_dir()
        for sha in media.shas_in(html):
            s = self._srow("media:" + sha)
            if s and s.get("remote_id"):
                continue                                    # 내용 주소 — 있으면 다시 올리지 않는다
            p = media.find_media(mdir, sha)
            if not p:
                continue
            self._w()
            f = self.tr.create("media-%s%s" % (sha, Path(p).suffix.lower()), Path(p).read_bytes())   # 한 장씩(긴 변 NOTE_IMG_MAX_PX 로 줄인 그림)
            self._set_srow("media:" + sha, f["id"], f["version"], "", 0)
            self.st.conn.commit()
            self.stats["media_up"] += 1

    def wipe_remote(self) -> int:
        """[드라이브의 노트 지우기] — 앱 폴더를 비우고 이 PC 동기화 기록을 처음으로(이 PC 노트는 그대로). 반환 = 지운 파일 수."""
        n = 0
        for f in self.tr.list_all():
            self.tr.delete(f["id"])
            n += 1
        self.st.conn.execute("DELETE FROM sync")
        self.st.conn.execute("DELETE FROM meta WHERE key IN (?,?,?)", (META_TOKEN, META_DONE, META_FP))
        for (nid,) in self.st.conn.execute("SELECT note_id FROM notes").fetchall():
            self.st.mark_dirty("note:" + nid)
        for (pid,) in self.st.conn.execute("SELECT project_id FROM projects").fetchall():
            self.st.mark_dirty("project:" + pid)
        self.st.conn.commit()
        return n


def _text(html: str) -> str:
    from viewer.notes.store import html_text
    return html_text(html)


def accept_new_client(st) -> None:
    """[다른 클라이언트로 계속] — 묻고 나서만: 이 PC 기록을 처음으로 돌려 다음 차례에 전부 올린다(§14.3)."""
    st.conn.execute("DELETE FROM sync")
    st.conn.execute("DELETE FROM meta WHERE key IN (?,?)", (META_TOKEN, META_DONE))
    for (nid,) in st.conn.execute("SELECT note_id FROM notes").fetchall():
        st.mark_dirty("note:" + nid)
    for (pid,) in st.conn.execute("SELECT project_id FROM projects").fetchall():
        st.mark_dirty("project:" + pid)
    st.conn.commit()


def run_once(store_path=None, tr_=None) -> dict:
    """배경에서 한 차례 — 자기 연결을 열고 닫는다(노트 배경 줄과 따로, 네트워크가 저장을 막지 않게).
    다른 프로세스가 동기화 중이면 {"busy": True}. 반환 = 세기 + {"changed": [doc_id…]}."""
    from PyQt6.QtCore import QLockFile
    from viewer.notes.store import NotesStore, notes_dir
    from viewer import gauth
    tr_ = tr_ or transport()
    if tr_ is None:
        return {"offline": True}
    d = Path(store_path).parent if store_path else notes_dir()
    d.mkdir(parents=True, exist_ok=True)
    lk = QLockFile(str(d / LOCK_NAME))
    lk.setStaleLockTime(10 * 60 * 1000)
    if not lk.tryLock(0):
        return {"busy": True}
    st = None
    try:
        st = NotesStore(store_path)
        s = Syncer(st, tr_, gauth.client_fp(gauth.shared_client()[0]))
        out = s.run()
        out["changed"] = sorted(s.changed_docs)
        return out
    finally:
        if st is not None:
            st.close()
        lk.unlock()


# ── [이 PC 노트 zip] (§14.6) ──
def export_zip(st, dst) -> dict:
    """notes.db 백업 API 사본 + 그림 + manifest. 배경에서. 반환 {"path","media"}."""
    from viewer import dbutil
    dst = Path(dst)
    tmpdb = dst.with_name(dst.name + ".db.part")
    b = dbutil.connect(tmpdb, busy_ms=dbutil.BUSY_MS_BG, row_factory=False)
    try:
        st.conn.backup(b)
        b.execute("PRAGMA journal_mode=DELETE")
    finally:
        b.close()
    from viewer import __version__
    part = dst.with_name(dst.name + ".part")
    n = 0
    try:
        with zipfile.ZipFile(str(part), "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps({"fmt": const.NOTE_ZIP_FMT, "db": const.NOTES_DB_VERSION,
                                             "app": __version__}))
            z.write(str(tmpdb), "notes.db")
            mdir = st.media_dir()
            if mdir.is_dir():
                for p in sorted(mdir.iterdir()):
                    if p.is_file() and _FILE_RE.match(p.name):
                        z.write(str(p), "media/" + p.name)
                        n += 1
        os.replace(str(part), str(dst))
    finally:
        for p in (tmpdb, part):
            try:
                p.unlink()
            except OSError:
                pass
    return {"path": str(dst), "media": n}


class ZipRefused(Exception):
    """불러오지 않는 zip — 'newer'(더 큰 판) · 'bad'(꼴이 다름·zip slip)."""


def check_zip(src) -> dict:
    """manifest 읽기·판 확인·이름 확인(zip slip) — 아무것도 풀지 않는다."""
    try:
        z = zipfile.ZipFile(str(src))
    except Exception:
        raise ZipRefused("bad")
    with z:
        names = z.namelist()
        if MANIFEST not in names or "notes.db" not in names:
            raise ZipRefused("bad")
        for n in names:
            if n in (MANIFEST, "notes.db"):
                continue
            if not (n.startswith("media/") and _FILE_RE.match(n[6:])):     # zip slip — 그림 이름 꼴만(경로 조각 없음)
                raise ZipRefused("bad")
        try:
            m = json.loads(z.read(MANIFEST).decode("utf-8"))
        except Exception:
            raise ZipRefused("bad")
    if int(m.get("fmt") or 0) > const.NOTE_ZIP_FMT or int(m.get("db") or 0) > const.NOTES_DB_VERSION:
        raise ZipRefused("newer")
    return m


def import_zip(src, notes_path) -> dict:
    """노트 배경 줄이 DB 를 닫은 뒤에만 — 지금 notes.db 는 backup\\notes.before-zip.bak 로 남기고 바꾼다. 그림은 없는 것만 더한다."""
    check_zip(src)
    notes_path = Path(notes_path)
    d = notes_path.parent
    d.mkdir(parents=True, exist_ok=True)
    (d / "media").mkdir(exist_ok=True)
    n = 0
    with zipfile.ZipFile(str(src)) as z:
        part = d / "notes.db.zip-part"
        part.write_bytes(z.read("notes.db"))
        if notes_path.exists():
            (d / "backup").mkdir(exist_ok=True)
            bak = d / "backup" / "notes.before-zip.bak"
            from viewer import dbutil
            c = dbutil.connect(notes_path, busy_ms=dbutil.BUSY_MS_BG, row_factory=False)
            b = dbutil.connect(bak.with_suffix(".tmp"), busy_ms=dbutil.BUSY_MS_BG, row_factory=False)
            try:
                c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                c.backup(b)
                b.execute("PRAGMA journal_mode=DELETE")
            finally:
                b.close()
                c.close()
            os.replace(str(bak.with_suffix(".tmp")), str(bak))
        for ext in ("-wal", "-shm"):
            try:
                Path(str(notes_path) + ext).unlink()
            except OSError:
                pass
        os.replace(str(part), str(notes_path))
        for name in z.namelist():
            if name.startswith("media/"):
                out = d / "media" / name[6:]
                if not out.exists():
                    out.write_bytes(z.read(name))
                    n += 1
    return {"media": n}
