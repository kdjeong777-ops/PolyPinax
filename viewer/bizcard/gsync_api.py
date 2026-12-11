# -*- coding: utf-8 -*-
"""구글 People API·Drive API REST (구글 싱크 SOT §5.29) — 표준 urllib 만, 배경에서 부른다.

요청마다 시간 상한 `HTTP_TIMEOUT`, 429·5xx 는 `RETRY_WAITS` 만큼 기다려 다시. 오류 글은 HTTP 상태·갈래만(명함 값·토큰 없음, §2.1 의 3).
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

PEOPLE_BASE = "https://people.googleapis.com"
DRIVE_BASE = "https://www.googleapis.com"
HTTP_TIMEOUT = 30
RETRY_WAITS = (1, 2, 4)
RATE_WAITS = (5, 10, 20, 40, 60)                 # 요청 한도(429) — Retry-After 가 없을 때 쉬는 초(끝 값을 되풀이, 261120-71)
RATE_TRIES = 12                                  # 429 를 이만큼 연달아 받으면 그때 실패(약 10분 — 배경 일꾼 안에서만 기다린다)
# 추가 칸(구글 싱크 SOT §5.29 '오가는 칸', 261122-25) — 생일·별명·기념일·관계·메신저·직업·사용자 칸(둘째부터 주소는 addresses 에)
EXTRA_FIELDS = "birthdays,nicknames,events,relations,imClients,occupations,userDefined"
PERSON_FIELDS = "names,organizations,phoneNumbers,emailAddresses,addresses,urls,biographies,photos,memberships,metadata," + EXTRA_FIELDS
UPDATE_BASE = "names,organizations,phoneNumbers,emailAddresses,addresses,urls,biographies"   # 추가 칸을 받은 적 없는 명함(§5.29 '추가 칸 처음')
UPDATE_FIELDS = UPDATE_BASE + "," + EXTRA_FIELDS
FOLDER_MIME = "application/vnd.google-apps.folder"
UPLOAD_CHUNK = 8 * 1024 * 1024                   # 재개 업로드 덩어리(바이트) — 구글 규칙 256KiB 의 배수, 파일 전체를 메모리에 올리지 않게(261205-40)
UPLOAD_STALLS = 3                                # 덩어리를 보냈는데 받은 자리가 그대로인 횟수 상한 — 넘으면 실패


class ApiError(Exception):
    """status = HTTP 상태(네트워크면 0), reason = 구글 오류 `reason` 한 낱말(예: storageQuotaExceeded) — 값·토큰은 싣지 않는다."""

    def __init__(self, what: str, status: int = 0, reason: str = ""):
        super().__init__(what)
        self.status = status
        self.reason = reason


def _reason(e) -> str:
    """HTTPError 본문에서 구글 오류 reason 한 낱말만(구글 싱크 SOT §5.29 '못 올렸을 때', 261120-70)."""
    try:
        d = json.loads(e.read().decode("utf-8", "replace") or "{}").get("error") or {}
        errs = d.get("errors") or []
        return str((errs[0].get("reason") if errs else "") or d.get("status") or "")[:40]
    except Exception:
        return ""


class Api:
    """token() = 접근 토큰을 주는 함수(gsync_auth.access_token). sleep 은 검사가 바꿔 끼운다."""

    def __init__(self, token, sleep=time.sleep):
        self._token, self._sleep = token, sleep

    # ── HTTP ──
    def _req(self, method: str, url: str, body=None, raw: bytes = None, ctype: str = "application/json", head=None,
             retry: bool = True, send_head=None, ok=()) -> bytes:
        """head = 받은 응답 머리를 채울 dict(재개 업로드의 Location — 261205-13, 상태는 `_status`).
        send_head = 더 실을 요청 머리(덩어리 올리기의 Content-Range), ok = 오류가 아닌 상태(재개 업로드 중간 308 — 261205-40).
        retry=False = 5xx·시간 초과·연결 끊김에 다시 보내지 않는다 — 멱등이 아닌 요청(Gmail 보내기, 261205-15: 다시 보내 2~4통이 갔다).
        한도(429)는 구글이 받지 않은 것이라 그대로 쉬었다 다시."""
        data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
        n429 = 0
        i = 0
        while i <= len(RETRY_WAITS):
            req = urllib.request.Request(url, data=data, method=method)
            req.add_header("Authorization", "Bearer " + self._token())
            if data is not None:
                req.add_header("Content-Type", ctype)
            for k, v in (send_head or {}).items():
                req.add_header(k, v)
            try:
                with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
                    if head is not None:
                        head.update({k.lower(): v for k, v in r.headers.items()})
                        head["_status"] = r.status
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code in ok:
                    if head is not None:
                        head.update({k.lower(): v for k, v in (e.headers or {}).items()})
                        head["_status"] = e.code
                    return e.read()
                if e.code == 429 and n429 < RATE_TRIES:     # 한도 — 실패로 끝내지 않고 쉬었다 이어 감(구글 싱크 SOT §5.29 '네트워크', 261120-71)
                    try:
                        wait = float((e.headers or {}).get("Retry-After") or 0)
                    except (TypeError, ValueError):
                        wait = 0
                    self._sleep(wait or RATE_WAITS[min(n429, len(RATE_WAITS) - 1)])
                    n429 += 1
                    continue
                if e.code >= 500 and retry and i < len(RETRY_WAITS):
                    self._sleep(RETRY_WAITS[i])
                    i += 1
                    continue
                raise ApiError("http %d" % e.code, e.code, _reason(e))
            except Exception as e:
                if retry and i < len(RETRY_WAITS):
                    self._sleep(RETRY_WAITS[i])
                    i += 1
                    continue
                raise ApiError(type(e).__name__)
        raise ApiError("retry")

    def _json(self, method, url, body=None):
        b = self._req(method, url, body)
        return json.loads(b.decode("utf-8") or "{}") if b else {}

    # ── People ──
    def list_people(self, progress=None) -> list:
        """내 주소록 연락처 전부(쪽마다 1000). progress(받은 수, 전체 수 — 모르면 0) = 쪽마다(미리보기 진행 표시, 261211-32)."""
        out, tok = [], ""
        while True:
            q = {"personFields": PERSON_FIELDS, "pageSize": 1000}
            if tok:
                q["pageToken"] = tok
            d = self._json("GET", PEOPLE_BASE + "/v1/people/me/connections?" + urllib.parse.urlencode(q))
            out += d.get("connections") or []
            tok = d.get("nextPageToken") or ""
            if progress is not None:
                progress(len(out), int(d.get("totalPeople") or d.get("totalItems") or 0))
            if not tok:
                return out

    def create(self, person: dict) -> dict:
        return self._json("POST", PEOPLE_BASE + "/v1/people:createContact?personFields=" + PERSON_FIELDS, person)

    def batch_create(self, persons: list) -> list:
        """새 연락처 여럿을 한 요청으로(최대 200 — `gsync.BATCH`, 261120-71). 반환 = 만든 사람들(보낸 차례)."""
        body = {"contacts": [{"contactPerson": p} for p in persons], "readMask": PERSON_FIELDS}
        d = self._json("POST", PEOPLE_BASE + "/v1/people:batchCreateContacts", body)
        return [x.get("person") or {} for x in d.get("createdPeople") or []]

    def batch_update(self, persons: dict, fields: str = UPDATE_FIELDS) -> dict:
        """연락처 여럿 고치기 한 요청으로 {resourceName: 사람(etag 포함)} → {resourceName: 고친 사람}(최대 200, 261120-71).
        fields = 고칠 칸(추가 칸을 받은 적 없는 명함은 `UPDATE_BASE` — 구글 추가 칸을 지우지 않게, 261122-25)."""
        body = {"contacts": persons, "updateMask": fields, "readMask": PERSON_FIELDS}
        d = self._json("POST", PEOPLE_BASE + "/v1/people:batchUpdateContacts", body)
        return {rn: (x.get("person") or {}) for rn, x in (d.get("updateResult") or {}).items()}

    def update(self, resource: str, person: dict, fields: str = UPDATE_FIELDS) -> dict:
        q = urllib.parse.urlencode({"updatePersonFields": fields, "personFields": PERSON_FIELDS})
        return self._json("PATCH", PEOPLE_BASE + "/v1/%s:updateContact?%s" % (resource, q), person)

    def delete(self, resource: str) -> None:
        self._req("DELETE", PEOPLE_BASE + "/v1/%s:deleteContact" % resource)

    def update_photo(self, resource: str, jpeg: bytes) -> dict:
        return self._json("PATCH", PEOPLE_BASE + "/v1/%s:updateContactPhoto" % resource,
                          {"photoBytes": base64.b64encode(jpeg).decode("ascii"), "personFields": "photos,metadata"})

    # ── 라벨(contactGroups — 같은 contacts 권한, 구글 싱크 SOT §5.29 '라벨', 261120-61) ──
    def list_groups(self) -> list:
        """[{resourceName, name, groupType}] — 시스템 라벨(SYSTEM_CONTACT_GROUP)도 함께, 거르기는 부르는 쪽이."""
        out, tok = [], ""
        while True:
            q = {"pageSize": 1000, "groupFields": "name,groupType"}
            if tok:
                q["pageToken"] = tok
            d = self._json("GET", PEOPLE_BASE + "/v1/contactGroups?" + urllib.parse.urlencode(q))
            out += d.get("contactGroups") or []
            tok = d.get("nextPageToken") or ""
            if not tok:
                return out

    def create_group(self, name: str) -> dict:
        return self._json("POST", PEOPLE_BASE + "/v1/contactGroups", {"contactGroup": {"name": name}})

    def modify_members(self, group: str, add=(), remove=()) -> dict:
        body = {}
        if add:
            body["resourceNamesToAdd"] = list(add)
        if remove:
            body["resourceNamesToRemove"] = list(remove)
        return self._json("POST", PEOPLE_BASE + "/v1/%s/members:modify" % group, body)

    def rename_group(self, group: str, name: str) -> dict:
        """라벨 이름 바꾸기 — 탭 이름을 따라(구글 싱크 SOT §5.29 '탭 라벨', 261128-31). etag 를 먼저 받아 함께 보낸다."""
        cur = self._json("GET", PEOPLE_BASE + "/v1/%s?groupFields=name" % group)
        return self._json("PUT", PEOPLE_BASE + "/v1/%s" % group,
                          {"contactGroup": {"name": name, "etag": cur.get("etag") or ""}, "updateGroupFields": "name"})

    def delete_group(self, group: str) -> None:
        self._req("DELETE", PEOPLE_BASE + "/v1/%s?deleteContacts=false" % group)   # 라벨만 — 연락처는 그대로

    def delete_photo(self, resource: str) -> None:
        self._req("DELETE", PEOPLE_BASE + "/v1/%s:deleteContactPhoto" % resource)

    def get_bytes(self, url: str) -> bytes:
        return self._req("GET", url)

    # ── Drive (drive.file — 이 앱이 만든 파일만) ──
    def ensure_folder(self, name: str) -> str:
        q = "name = '%s' and mimeType = '%s' and trashed = false" % (name.replace("'", "\\'"), FOLDER_MIME)
        d = self._json("GET", DRIVE_BASE + "/drive/v3/files?" + urllib.parse.urlencode({"q": q, "fields": "files(id)"}))
        fs = d.get("files") or []
        if fs:
            return fs[0]["id"]
        return self._json("POST", DRIVE_BASE + "/drive/v3/files?fields=id", {"name": name, "mimeType": FOLDER_MIME})["id"]

    def list_folder(self, folder_id: str) -> list:
        """폴더 안 파일 [{id, name, md5Checksum}] — 지난번 올린 기록이 없는 파일을 다시 올리지 않게(구글 싱크 SOT §5.29 '드라이브', 261122-6)."""
        out, token = [], ""
        q = "'%s' in parents and trashed = false" % folder_id.replace("'", "\\'")
        while True:
            args = {"q": q, "fields": "nextPageToken, files(id, name, md5Checksum)", "pageSize": 1000}
            if token:
                args["pageToken"] = token
            d = self._json("GET", DRIVE_BASE + "/drive/v3/files?" + urllib.parse.urlencode(args))
            out += d.get("files") or []
            token = d.get("nextPageToken") or ""
            if not token:
                return out

    def download(self, file_id: str) -> bytes:
        """드라이브 파일 내용 — 다른 PC 가 올린 인물 사진 받기(§5.29 '드라이브 사진 받기', 261128-32). drive.file 은 같은 클라이언트 ID 로 만든 파일만."""
        return self._req("GET", DRIVE_BASE + "/drive/v3/files/%s?alt=media" % urllib.parse.quote(file_id, safe=""))

    def upload(self, path: str, name: str, folder_id: str, file_id: str = "") -> str:
        """파일 올리기(있으면 내용만 바꿈) — 반환 = 파일 id."""
        with open(path, "rb") as f:
            content = f.read()
        bound = "polycardex_%d" % int(time.time() * 1000)
        meta = {"name": name} if file_id else {"name": name, "parents": [folder_id]}
        body = (("--%s\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n" % bound).encode("ascii")
                + json.dumps(meta, ensure_ascii=False).encode("utf-8")
                + ("\r\n--%s\r\nContent-Type: image/jpeg\r\n\r\n" % bound).encode("ascii") + content
                + ("\r\n--%s--" % bound).encode("ascii"))
        if file_id:
            url = DRIVE_BASE + "/upload/drive/v3/files/%s?uploadType=multipart&fields=id" % file_id
            method = "PATCH"
        else:
            url = DRIVE_BASE + "/upload/drive/v3/files?uploadType=multipart&fields=id"
            method = "POST"
        b = self._req(method, url, raw=body, ctype="multipart/related; boundary=" + bound)
        return json.loads(b.decode("utf-8"))["id"]

    def upload_big(self, path: str, name: str, folder_id: str, mime: str = "application/octet-stream") -> str:
        """큰 파일 올리기 — 재개 가능 업로드(세션 열기 → `UPLOAD_CHUNK` 덩어리를 `Content-Range` 로 이어 보냄), 반환 = 파일 id.
        메일 보내기의 드라이브 링크(명함 SOT §5.34 '보내기'). 파일 전체를 메모리에 올리지 않는다(점검 261205-27 M4, 261205-40) —
        덩어리 사이 응답은 308(`Range: bytes=0-N` = 받은 끝), 마지막 덩어리의 응답이 파일 id."""
        head = {}
        self._req("POST", DRIVE_BASE + "/upload/drive/v3/files?uploadType=resumable&fields=id",
                  {"name": name, "parents": [folder_id]}, head=head, ctype="application/json; charset=UTF-8")
        loc = head.get("location") or ""
        if not loc:
            raise ApiError("no upload session")
        mime = mime or "application/octet-stream"
        total = os.path.getsize(path)
        if total == 0:
            b = self._req("PUT", loc, raw=b"", ctype=mime)
            return json.loads(b.decode("utf-8"))["id"]
        start, stalls = 0, 0
        with open(path, "rb") as f:
            while True:
                f.seek(start)
                chunk = f.read(UPLOAD_CHUNK)
                h = {}
                b = self._req("PUT", loc, raw=chunk, ctype=mime, head=h, ok=(308,),
                              send_head={"Content-Range": "bytes %d-%d/%d" % (start, start + len(chunk) - 1, total)})
                if h.get("_status") != 308:
                    return json.loads(b.decode("utf-8"))["id"]
                rng = str(h.get("range") or "")
                try:
                    got = int(rng.rsplit("-", 1)[1]) + 1 if "-" in rng else 0
                except ValueError:
                    got = 0
                if got <= start or not chunk:
                    stalls += 1
                    if stalls > UPLOAD_STALLS:
                        raise ApiError("upload stalled")
                else:
                    stalls = 0
                start = max(start, got)

    def share_anyone(self, file_id: str) -> None:
        """'링크가 있는 누구나 보기' 권한 — drive.file 은 이 앱이 만든 파일에만(명함 SOT §5.34)."""
        self._json("POST", DRIVE_BASE + "/drive/v3/files/%s/permissions" % urllib.parse.quote(file_id, safe=""),
                   {"role": "reader", "type": "anyone"})


    def delete_file(self, file_id: str) -> None:
        """드라이브 파일 지우기 — 메일 보내기가 실패했을 때 올린 공개 파일을 남기지 않게(명함 SOT §5.34 '응답성', 261205-29).
        drive.file 은 이 앱이 만든 파일만 지울 수 있다."""
        self._req("DELETE", DRIVE_BASE + "/drive/v3/files/%s" % urllib.parse.quote(file_id, safe=""))


def drive_link(file_id: str) -> str:
    return "https://drive.google.com/file/d/%s/view" % file_id
