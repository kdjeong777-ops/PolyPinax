# -*- coding: utf-8 -*-
"""구글 주소록 싱크 — 짝 맞추기·계획·반영 (구글 싱크 SOT §5.29, 261120-36).

`plan(store, people, opts)` 는 네트워크 없이 계획만(구글 목록은 부르는 쪽이 받아 넘긴다) — 미리보기 창이 보이고 사람이 고른 것만
`apply(...)` 가 반영한다. 둘 다 배경 일꾼에서 부른다(응답성 SOT §4). 명함 값은 구글로만 오가고 로그·오류 글에 싣지 않는다(§2.1).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from datetime import datetime

from viewer.bizcard import people as P
from viewer.bizcard import phone as PH
from viewer.i18n import tr

_log = logging.getLogger(__name__)

SRC = "google"                                  # contact_src 출처·태그
TAG = "구글"
OPT_PHOTOS, OPT_DRIVE, OPT_FOLDER = "gsync_photos", "gsync_drive", "gsync_drive_folder"   # 명함 DB meta
DRIVE_MAX_PX, DRIVE_QUALITY = 1600, 85          # 드라이브에 올리는 그림 — 긴 변·JPG 화질(PC 원본은 그대로, 261120-70 사용자 결정 '줄여서')
QUEUE_KEY = "gsync_media_queue"                 # meta — 2단계로 올릴 사진·드라이브 줄(§5.29 '단계', 261120-71)
PHOTO_MAX_PX = 720                              # 연락처 사진도 줄여서 — 구글이 어차피 작게 보관(261120-71)
BATCH = 200                                     # 일괄 만들기·고치기 한 요청의 사람 수(People API 상한)
MEDIA_TRIES = 3                                 # 2단계 한 줄이 이만큼 실패하면 대기열에서 빼 '지난번 못 올림'
FAILED_KEY = "gsync_failed"                     # meta — 지난 [적용] 에서 못 올린 사진·드라이브 줄 '갈래|명함 id|면'(§5.29 '못 올렸을 때')
MEDIA_WHY_KEY = "gsync_media_why"               # meta — 2단계 줄마다 마지막 실패 까닭 {'갈래|명함 id|면': quota·auth·limit·net·other·local}(값 없음, 261129-27·-30)
MEDIA_ERR_KEY = "gsync_media_err"               # meta — 2단계 줄마다 마지막 실패 꼴 {'갈래|명함 id|면': 'HTTP 400 · INVALID_ARGUMENT'·예외 이름}(값 없음, 261129-29)
HOLD_KEY = "gsync_hold"                         # meta — 같은 그림이 MEDIA_TRIES 번 거절돼 자동 보류한 줄 {'갈래|명함 id|면': 그림 지문}(261129-29)
PHOTO_KEEP = "k:"                               # 연락처 사진 '이대로 둠' 지문 머리 — 그 인물 사진이 바뀌기 전엔 다시 묻지 않음(261129-27)
MEMO_LINK_BACK, MEMO_LINK_PHOTO = "명함 뒷면", "인물 사진 {n}"   # 메모 끝 링크 줄 머리 — 데이터라 번역하지 않음(§5.29 '드라이브')
DRIVE_FOLDER_DEFAULT = "PolyCardex 명함"
DEFAULT_PHOTO = "default"                       # 구글 사진의 기본 실루엣 표시(photos[].default)

# 계획 줄 갈래
NEW_CARD, NEW_GOOGLE, TO_CARD, TO_GOOGLE, GONE_GOOGLE, GONE_CARD, PHOTO_UP, PHOTO_DOWN, DRIVE_UP = (
    "new_card", "new_google", "to_card", "to_google", "gone_google", "gone_card", "photo_up", "photo_down", "drive_up")
KAKAO_FROM_GOOGLE = -1.0                        # kakao_block.set_at — 구글 이름의 '#' 를 받아 적은 표시(0 = 싱크가 올리며 적은 자동, > 0 = 사람이 직접, 261120-72)
KAKAO_FIX = "kakao_fix"                          # 싱크가 자동으로 붙인 '#' 가 구글 흔적 규칙과 어긋남 → 바로잡기(§5.29 '카톡', 261120-72)
KAKAO_UP, KAKAO_DOWN = "kakao_up", "kakao_down"     # 카톡 친구추가 방지(구글 이름 앞 '#') 바꿈 → 구글 · 구글 이름대로 표시 맞춤
MERGED_GOOGLE = "merged_google"                 # 명함 합치기로 남지 못한 짝의 구글 연락처 — 지울까요(§5.29 '명함 합치기와 짝', 261120-46)
PHOTO_GONE = "photo_gone"                       # 명함에서 인물 사진을 모두 지운 짝 — 구글 연락처 사진도 지울까요(처음 꺼짐, 261120-65)
PHOTO_GONE_KEY = "gsync_photo_gone"             # meta — 그런 명함 id 들
GONE_VALUE = "gone_value"                       # 구글에서만 빠진 칸 값 — 명함에서도 지울까요(처음 꺼짐, 안 고르면 구글로 다시, 261120-62)
LABELS, LABEL_GONE = "labels", "label_gone"     # 고른 해시태그 ↔ 구글 라벨 맞춤 · 고른 목록에서 뺀 라벨 — 지울까요(§5.29 '라벨', 261120-61)
GOOGLE_EXTRA = "google_extra"                   # 명함 기준 — 구글에만 있는 연락처(명함에 없음) — 구글에서 지울까요(기본 체크, 남기면 구글에만 둠, 261122-17)
TAB_LABEL, TAB_GONE, TAB_G_GONE = "tab_label", "tab_gone", "tab_g_gone"   # 탭 ↔ 구글 라벨 · 지운 탭의 라벨 지움 · 구글에서 지운 라벨 — 탭 연결 끊음(§5.29 '탭 라벨', 261128-31)
DRIVE_DOWN = "drive_down"                        # 다른 PC 가 드라이브에 올린 인물 사진 받기(§5.29 '드라이브 사진 받기', 261128-32)
LINK_MOVE = "link_move"                          # 메모의 옛 드라이브 링크 줄 → 웹사이트 칸(이름표), 메모에서 뺌(§5.29 '드라이브', 261128-33)
META_TAB_GROUPS = "gsync_tab_groups"             # meta — {탭 id: {rn, name, members}} 지난 싱크 때
TAB_OFF_KEY = "gsync_tab_off"                    # meta — 구글에서 라벨을 지워 연결을 끊은 탭 id(다시 라벨을 만들지 않음)
PHOTO_CROP_VER = 1                               # 연락처 사진 얼굴 자르기 판 — 지문 'c<판>:' (§5.29 '사진', 261128-30)
KINDS = (NEW_CARD, NEW_GOOGLE, TO_CARD, GONE_VALUE, TO_GOOGLE, GONE_GOOGLE, GONE_CARD, MERGED_GOOGLE, GOOGLE_EXTRA, PHOTO_UP, PHOTO_DOWN, DRIVE_UP,
         DRIVE_DOWN, LINK_MOVE, KAKAO_UP, KAKAO_FIX, KAKAO_DOWN, LABELS, LABEL_GONE, TAB_LABEL, TAB_GONE, TAB_G_GONE, PHOTO_GONE)
OPT_LABELS = "gsync_label_tags"                  # meta — 구글 라벨로 올릴 해시태그(명함 환경설정)
OPT_LABELS_OFF = "gsync_label_off"               # meta — 환경설정에서 끈 것(구글 라벨이어도 다시 넣지 않음)
META_LABEL_GROUPS = "gsync_label_groups"         # meta — 앱이 쓴 라벨 {이름: contactGroups/…}
OPT_KAKAO_NEW = "gsync_kakao_new"               # meta — 구글에 새로 보낼 때 친구추가 방지(처음 켬)
KAKAO_MARK = "#"
DEFAULT_ON = {k: k not in (GONE_GOOGLE, GONE_CARD, LABEL_GONE, GONE_VALUE, PHOTO_GONE) for k in KINDS}
UNLINK_IF_KEPT = (GONE_GOOGLE, GONE_CARD, MERGED_GOOGLE, GOOGLE_EXTRA)   # 체크하지 않으면(남김) 짝만 풀림(§5.29 '지운 것', 261120-62)    # 지워짐은 기본 '남김'(§5.29 '지운 것'), 합쳐져 남음은 켬(사용자 결정 261121)
GOOGLE_WRITES = (NEW_GOOGLE, TO_GOOGLE, GONE_CARD, MERGED_GOOGLE, GOOGLE_EXTRA, KAKAO_UP, KAKAO_FIX, PHOTO_UP, DRIVE_UP, LABELS, LABEL_GONE,
                 TAB_LABEL, TAB_GONE, LINK_MOVE, PHOTO_GONE)   # 구글 쪽을 바꾸는 갈래 — 미리보기의 백업 권함(261122-18: 구글에만 있음 지우기도)


OPT_GMAIL = "gsync_gmail"                        # meta — Gmail 로 파일 보내기 범위를 연결에 더함(처음 꺼짐, 명함 SOT §5.34, 261205-13)
OPT_AUTO = "gsync_auto"                          # meta — PolyCardex 를 켤 때 자동 싱크(처음 켬, §5.29 '시작 때 자동 싱크', 261128-36)
AUTO_KINDS = (NEW_CARD, TO_CARD, KAKAO_DOWN, PHOTO_DOWN, DRIVE_DOWN, "link", TAB_G_GONE)   # 구글을 바꾸지 않는 갈래 — 자동 적용 후보


def auto_on(store) -> bool:
    v = store.meta_get(OPT_AUTO, None) if store is not None else None
    return True if v is None else bool(v)


def auto_rows(rows: list) -> tuple:
    """자동 싱크(261128-36, 사용자 결정 '추천대로 하되, 구글로 올리는 것은 사용자가 확인 후') — (바로 적용할 줄, 확인할 줄).
    바로 적용 = 처음 체크되는 줄 가운데 구글을 바꾸지 않는 것(가져옴·명함 고침·표시·사진 받기·짝·라벨/탭의 명함 쪽만).
    구글로 올리는 줄·처음 꺼진 줄(지움·충돌·구글에서 지운 값)·구글과 명함을 함께 바꾸는 라벨/탭 줄은 확인할 줄."""
    auto, pend = [], []
    for r in rows:
        k = r["kind"]
        ok = row_default(r) and (
            k in AUTO_KINDS
            or (k == LABELS and not r.get("add_g") and not r.get("rm_g"))
            or (k == TAB_LABEL and r.get("rn") and not (r.get("create") or r.get("rename_g") or r.get("add_g") or r.get("rm_g"))))
        (auto if ok else pend).append(r)
    return auto, pend


def auto_sync(store, api, folder: str = "", photos: bool = False, drive: bool = False,
              drive_folder: str = DRIVE_FOLDER_DEFAULT, skip_ids=None) -> dict:
    """시작 때 자동 싱크(배경 일꾼에서) — 계획 → 바로 적용할 줄만, 적용 직전 구글 목록을 다시 받아 그 사이 다른 PC 등이 바꾼 사람
    (etag 다름)은 건너뛴다(다음 싱크에 다시, 사용자 결정 '구글 변경표지로 거름'). 반환 {done, failed, pending, skipped, queued, reasons}.
    짝 기록이 하나도 없으면(첫 싱크 전) 아무것도 적용하지 않고 확인할 것으로만(261128-37, 사용자 결정 '처음은 자동 적용 안 함').
    skip_ids() = 적용 직전 지금 고치는 중인 명함 id 들 — 그 명함 줄은 확인할 것으로(저장이 받은 값을 덮지 않게, 261128-37)."""
    if not links(store):
        rows0 = plan(store, api.list_people(), folder, photos=photos, drive=drive)
        return {"done": 0, "failed": 0, "pending": len([r for r in rows0 if not r.get("hold")]), "skipped": 0, "queued": 0, "reasons": {}, "first": True}
    people = api.list_people()
    tags = bool(label_tags(store) or store.meta_get(META_LABEL_GROUPS, {}))
    try:
        groups = api.list_groups()
    except Exception:
        if tags:
            raise
        groups = None
    rows = plan(store, people, folder, photos=photos, drive=drive, groups=groups, tag_labels=tags)
    auto, pend = auto_rows(rows)
    out = {"done": 0, "failed": 0, "pending": len([r for r in pend if not r.get("hold")]), "skipped": 0, "queued": 0, "reasons": {}}   # 보류는 세지 않음(261129-29)
    if not auto:
        return out
    fresh = api.list_people()
    now = {p["resourceName"]: p.get("etag") for p in fresh}
    was = {p["resourceName"]: p.get("etag") for p in people}
    go = [r for r in auto if not str(r.get("rn") or "").startswith("people/") or now.get(r["rn"]) == was.get(r["rn"])]
    out["skipped"] = len(auto) - len(go)
    busy = set(skip_ids() or ()) if callable(skip_ids) else set()
    if busy:
        held = [r for r in go if r.get("card_id") in busy]
        go = [r for r in go if r.get("card_id") not in busy]
        out["pending"] += len(held)
    if go:
        order = {k: i for i, k in enumerate(KINDS + ("link",))}
        res = apply(store, api, sorted(go, key=lambda r: order.get(r["kind"], 99)), folder, drive_folder, people=fresh)
        for k in ("done", "failed", "queued"):
            out[k] = res.get(k, 0)
        out["reasons"] = res.get("reasons") or {}
    return out


def drive_on(store) -> bool:
    """사진 링크(드라이브) 켬 — 명함 DB meta 가 없으면 켬(§5.29 '드라이브(선택)', 사용자 결정 261122-25 '사진 링크 기본 켬')."""
    v = store.meta_get(OPT_DRIVE, None) if store is not None else None
    return True if v is None else bool(v)


def photo_gone_ids(store) -> set:
    return {int(x) for x in (store.meta_get(PHOTO_GONE_KEY, []) or [])}


def photo_gone_add(store, cid: int, on: bool = True) -> None:
    ids = photo_gone_ids(store)
    (ids.add if on else ids.discard)(int(cid))
    store.meta_set(PHOTO_GONE_KEY, sorted(ids))   # 구글 쪽을 바꾸는 갈래 — 미리보기의 백업 권함


def row_default(r: dict) -> bool:
    """미리보기 처음 체크 — 출처가 구글인 명함의 '구글로 보냄' 은 끔(구글에 이미 있을 수 있음, 사용자 결정 261121).
    줄에 `default_on` 이 있으면 그것(명함 기준이면 '명함에서 지워짐' 도 켬 — 261122-8)."""
    if r.get("default_on") is not None:
        return bool(r["default_on"])
    return False if r.get("maybe_dup") else DEFAULT_ON.get(r["kind"], True)

_G2C = {"mobile": "cell", "workFax": "fax", "homeFax": "fax", "otherFax": "fax"}
_C2G = {"cell": "mobile", "fax": "workFax", "work": "work"}
GOOGLE_ONLY_KEY = "gsync_google_only"            # meta — '명함에서 지워짐'·'합쳐져 남음'·'구글에만 있음(명함 기준)' 을 남긴 구글 연락처(구글에만 둠) — 다시 '가져옴' 으로 내지 않음, [연결 끊기] 때 지움(261122-8·-11·-17)


def _rt_kind(k) -> str:
    """번호 종류를 구글에 올렸다 돌려받은 꼴로(휴대폰·팩스·그 밖은 일반 전화) — 비교용(261122-8)."""
    return _G2C.get(_C2G.get(k or "", "work"), "work")


def _phone_key(n) -> str:
    """비교용 번호 숫자 — 적을 꼴로 고친 뒤(`+82 10…` 과 `010…` 을 같게, 261122-8). 한국 번호는 기본 국가와 상관없이
    국내 꼴 숫자(구글엔 `+82 …` 로 올리므로 — 261128-18)."""
    v = PH.normalize(n or "")
    d = PH.kr_digits(v)
    return d if d is not None else PH.digits(v)


def google_phone(n: str) -> str:
    """구글에 올릴 번호 꼴 — 한국 번호는 국제 꼴 `+82 10-0000-0000`(아이폰이 `+8210…` 착신을 국가 번호 없는 `010…` 과
    못 맞추는 일, 261128-18). 0 으로 시작하지 않는 대표번호·외국 번호·글이 섞인 번호는 그대로(§5.29 '오가는 칸')."""
    t = (n or "").strip()
    if not t or re.search(r"[^\d\s.\-()+·]", t):
        return t
    d = PH.kr_digits(t)
    if d is None or not d.startswith("0"):
        return t
    dom = PH.format_kr(d)
    return ("+82 " + dom[1:]) if dom else t


def init(store) -> None:
    """짝·카톡 표·열·트리거 — 연결마다 한 번. 열린 쓰기(합치기 등) 도중에 불려도 커밋하지 않는다 — 그 일의 커밋에 함께(261120-68)."""
    if getattr(store, "_gsync_inited", None) is store.con:
        return
    was_open = store.con.in_transaction
    store.con.execute("CREATE TABLE IF NOT EXISTS kakao_block(card_id INTEGER PRIMARY KEY, block INTEGER, set_at REAL)")
    store.con.execute("CREATE TRIGGER IF NOT EXISTS kakao_block_del AFTER DELETE ON cards "
                      "BEGIN DELETE FROM kakao_block WHERE card_id = OLD.id; END")
    store.con.execute("CREATE TABLE IF NOT EXISTS google_link(card_id INTEGER PRIMARY KEY, resource_name TEXT UNIQUE, "
                      "etag TEXT, synced REAL, photo_sig TEXT DEFAULT '', drive TEXT DEFAULT '')")
    if "front" not in {r[1] for r in store.con.execute("PRAGMA table_info(google_link)")}:
        store.con.execute("ALTER TABLE google_link ADD COLUMN front TEXT DEFAULT ''")   # 짝지은 명함의 열쇠 — 같은 id 를 다시 받은 새 명함과 가름
    if "merged" not in {r[1] for r in store.con.execute("PRAGMA table_info(google_link)")}:
        store.con.execute("ALTER TABLE google_link ADD COLUMN merged INTEGER DEFAULT 0")   # 합치기로 남지 못한 짝 — 남은 명함 id
    if "labels" not in {r[1] for r in store.con.execute("PRAGMA table_info(google_link)")}:
        store.con.execute("ALTER TABLE google_link ADD COLUMN labels TEXT DEFAULT '[]'")   # 지난 싱크 때 고른 라벨(261120-61)
    # 명함 파일 이름이 바뀌면(이름 바꾸기·옮기기·합치기) 짝의 열쇠도 따라감 — 어느 길이든 한 곳(261120-46)
    store.con.execute("CREATE TRIGGER IF NOT EXISTS google_link_front AFTER UPDATE OF front ON cards WHEN OLD.front IS NOT NEW.front "
                      "BEGIN UPDATE google_link SET front = NEW.front WHERE card_id = NEW.id AND front = OLD.front; END")
    if not was_open:
        store.con.commit()
    store._gsync_inited = store.con


def links(store) -> dict:
    init(store)
    return {r[0]: {"rn": r[1], "etag": r[2], "synced": r[3] or 0.0, "photo_sig": r[4] or "", "drive": json.loads(r[5] or "{}"),
                   "front": r[6] or "", "merged": r[7] or 0, "labels": json.loads(r[8] or "[]")}
            for r in store.con.execute("SELECT card_id, resource_name, etag, synced, photo_sig, drive, front, merged, labels FROM google_link")}


def _link_put(store, cid: int, rn: str, etag: str, **kw) -> None:
    old = links(store).get(cid) or {}
    row = store.con.execute("SELECT front FROM cards WHERE id=?", (cid,)).fetchone()
    keep_labels = old.get("labels", []) if old.get("rn") == rn else []
    store.con.execute("INSERT INTO google_link(card_id, resource_name, etag, synced, photo_sig, drive, front, labels) VALUES(?,?,?,?,?,?,?,?) "
                      "ON CONFLICT(card_id) DO UPDATE SET resource_name=excluded.resource_name, etag=excluded.etag, "
                      "synced=excluded.synced, photo_sig=excluded.photo_sig, drive=excluded.drive, front=excluded.front, labels=excluded.labels",
                      (cid, rn, etag or old.get("etag") or "", kw.get("synced", time.time()), kw.get("photo_sig", old.get("photo_sig", "")),
                       json.dumps(kw.get("drive", old.get("drive", {}))), (row[0] if row else "") or "",
                       json.dumps(list(kw.get("labels", keep_labels)), ensure_ascii=False)))


# ── 카톡 친구추가 방지(§5.29 '카톡 친구추가 방지') — 명함 이름에는 '#' 를 두지 않고 사람마다 표시만 ──
def kakao_rows(store) -> dict:
    init(store)
    return {r[0]: (bool(r[1]), r[2] or 0.0) for r in store.con.execute("SELECT card_id, block, set_at FROM kakao_block")}


def blocked_ids(store) -> set:
    return {cid for cid, (b, _t) in kakao_rows(store).items() if b}


def kakao_set(store, card_ids, on: bool, set_at=None) -> int:
    """표시 바꾸기 — set_at 이 지난 싱크보다 나중이면 다음 싱크가 구글 이름에 반영(§5.29). 사람이 바꾼 것은 지금 시각."""
    init(store)
    t = time.time() if set_at is None else set_at
    store.con.executemany("INSERT INTO kakao_block(card_id, block, set_at) VALUES(?,?,?) ON CONFLICT(card_id) "
                          "DO UPDATE SET block=excluded.block, set_at=excluded.set_at", [(int(c), int(bool(on)), t) for c in card_ids])
    store.con.commit()
    return len(list(card_ids))


def _kakao_keep(store, cid: int, on: bool) -> None:
    """구글에 올린 뒤 표시 적기 — 사람이 직접 정한 같은 표시(set_at > 0)는 그대로 두고(직접 정한 것임을 잃지 않게),
    아니면 싱크의 자동 표시(set_at 0)로(§5.29 '카톡' 차례, 261120-72)."""
    row = kakao_rows(store).get(int(cid))
    if row is not None and row[1] > 0 and bool(row[0]) == bool(on):
        return
    kakao_set(store, [cid], on, set_at=0.0)


def kakao_new_default(store) -> bool:
    v = store.meta_get(OPT_KAKAO_NEW, None)
    return True if v is None else bool(v)


def bare_name(n: str) -> str:
    return str(n or "").lstrip().lstrip(KAKAO_MARK).lstrip()


def merge_links(store, keeper: int, drops) -> None:
    """명함 합치기(`people.merge_db`) — 지워질 명함의 구글 짝·카톡 표시를 남는 명함으로(§5.29 '명함 합치기와 짝', 261120-46).
    남는 명함에 짝이 있으면 그것을, 없으면 drops 차례(대표 먼저)로 첫 짝을 옮긴다. 남지 못한 짝은 merged = keeper —
    다음 싱크에 '합쳐져 남은 구글 연락처' 로 보인다. 커밋은 부르는 쪽이."""
    init(store)
    lk, kb = links(store), kakao_rows(store)
    drops = [d for d in drops if d != keeper]
    moved = None
    if keeper not in lk:
        moved = next((d for d in drops if d in lk), None)
        if moved is not None:
            store.con.execute("UPDATE google_link SET card_id=?, merged=0 WHERE card_id=?", (keeper, moved))
    for d in drops:
        if d in lk and d != moved:
            store.con.execute("UPDATE google_link SET merged=? WHERE card_id=?", (keeper, d))
    store.con.execute("UPDATE google_link SET front=(SELECT front FROM cards WHERE id=?) WHERE card_id=?", (keeper, keeper))
    # '#' 표시 차례(§5.29 '카톡', 261120-72): 남는 명함의 직접 표시 → 지워지는 명함의 직접 표시 → 지워지는 명함의 구글 흔적(# 없음) → 자동 표시
    src = _google_src_ids(store)
    user_drop = next((d for d in ([moved] if moved is not None else []) + drops if d in kb and kb[d][1] > 0), None)
    if keeper in kb and kb[keeper][1] > 0:
        pass
    elif user_drop is not None:
        b, t = kb[user_drop]
        store.con.execute("INSERT INTO kakao_block(card_id, block, set_at) VALUES(?,?,?) ON CONFLICT(card_id) "
                          "DO UPDATE SET block=excluded.block, set_at=excluded.set_at", (keeper, int(b), t))
    elif any(d in src or (d in kb and kb[d][1] <= 0 and not kb[d][0]) or (d in lk and d not in kb) for d in drops):
        store.con.execute("INSERT INTO kakao_block(card_id, block, set_at) VALUES(?,0,0) ON CONFLICT(card_id) "
                          "DO UPDATE SET block=0, set_at=0", (keeper,))
    elif keeper not in kb:
        k_src = moved if moved in kb else next((d for d in drops if d in kb), None)
        if k_src is not None:
            b, t = kb[k_src]
            store.con.execute("INSERT INTO kakao_block(card_id, block, set_at) VALUES(?,?,?)", (keeper, int(b), t))


def unlink(store, cid=None) -> None:
    init(store)
    if cid is None:
        store.con.execute("DELETE FROM google_link")
        store.meta_set(GOOGLE_ONLY_KEY, [])         # [연결 끊기] — '구글에만 둠' 도 함께 지움(사용자 결정 261122-11)
    else:
        store.con.execute("DELETE FROM google_link WHERE card_id=?", (cid,))
    store.con.commit()


# ── 바꾸기: 구글 사람 ↔ 명함 값 ──
def _ts(s: str) -> float:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def person_time(p: dict) -> float:
    return max([_ts(x.get("updateTime", "")) for x in (p.get("metadata") or {}).get("sources") or []] or [0.0])


def person_values(p: dict) -> dict:
    nm = (p.get("names") or [{}])[0]
    name = nm.get("unstructuredName") or nm.get("displayName") or (
        (nm.get("familyName") or "") + (nm.get("givenName") or "") if re.search(r"[가-힣]", (nm.get("familyName") or "") + (nm.get("givenName") or ""))
        else " ".join(x for x in (nm.get("givenName"), nm.get("familyName")) if x))
    org = (p.get("organizations") or [{}])[0]
    phones = []
    for ph in p.get("phoneNumbers") or []:
        v = ph.get("value") or ""
        if v:
            phones.append((_G2C.get(ph.get("type") or "", "work"), PH.normalize(v)))
    kakao = str(name or "").lstrip().startswith(KAKAO_MARK)
    name = bare_name(name)
    return {"name": name or "", "kakao": kakao, "company": org.get("name") or "", "dept": org.get("department") or "",
            "title": org.get("title") or "", "phones": phones,
            "emails": [e.get("value") for e in p.get("emailAddresses") or [] if e.get("value")],
            "address": ((p.get("addresses") or [{}])[0].get("formattedValue") or ""),
            "urls": [u.get("value") for u in p.get("urls") or [] if u.get("value")],
            "memo": ((p.get("biographies") or [{}])[0].get("value") or ""),
            "extra": person_extra(p)}


# ── 추가 칸(명함찾기 SOT §5.24.1 '구글 추가 칸'·§5.29 '오가는 칸', 261122-25) ──
_DATE = re.compile(r"^\s*(?:(\d{4})[-./]\s*)?(\d{1,2})[-./]\s*(\d{1,2})\.?\s*$")


def date_str(d) -> str:
    """구글 날짜 {year?, month, day} → `YYYY-MM-DD`(해가 없으면 `MM-DD`), 없으면 ''."""
    if not isinstance(d, dict) or not d.get("month") or not d.get("day"):
        return ""
    if d.get("year"):
        return "%04d-%02d-%02d" % (int(d["year"]), int(d["month"]), int(d["day"]))
    return "%02d-%02d" % (int(d["month"]), int(d["day"]))


def date_obj(v: str):
    """`YYYY-MM-DD`·`MM-DD`(점·빗금도) → 구글 날짜, 날짜 꼴이 아니면 None."""
    m = _DATE.match(str(v or ""))
    if not m:
        return None
    mo, dy = int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= dy <= 31):
        return None
    d = {"month": mo, "day": dy}
    if m.group(1):
        d["year"] = int(m.group(1))
    return d


def person_extra(p: dict) -> list:
    """구글 사람 → 추가 칸 줄 [[갈래, 이름표, 값]](`people.extra_clean` 차례)."""
    out = []
    for b in (p.get("birthdays") or [])[:1]:
        out.append(["birthday", "", date_str(b.get("date")) or b.get("text") or ""])
    out += [["nickname", "", x.get("value") or ""] for x in p.get("nicknames") or []][:1]
    out += [["event", x.get("type") or "", date_str(x.get("date"))] for x in p.get("events") or []]
    out += [["relation", x.get("type") or "", x.get("person") or ""] for x in p.get("relations") or []]
    out += [["im", x.get("protocol") or "", x.get("username") or ""] for x in p.get("imClients") or []]
    out += [["address", x.get("type") or "", x.get("formattedValue") or ""] for x in (p.get("addresses") or [])[1:]]
    out += [["occupation", "", x.get("value") or ""] for x in p.get("occupations") or []]
    out += [["custom", x.get("key") or "", x.get("value") or ""] for x in p.get("userDefined") or []]
    return P.extra_clean(out)


def extra_person(extra) -> dict:
    """추가 칸 줄 → 구글 칸들(둘째부터 주소는 `addresses_more`) — 구글이 받지 않는 꼴(날짜 아닌 기념일)은 뺀다."""
    g = {"birthdays": [], "nicknames": [], "events": [], "relations": [], "imClients": [], "occupations": [], "userDefined": [],
         "addresses_more": []}
    for k, t, v in P.extra_clean(extra):
        if k == "birthday" and not g["birthdays"]:
            d = date_obj(v)
            g["birthdays"].append({"date": d} if d else {"text": v})
        elif k == "nickname" and not g["nicknames"]:
            g["nicknames"].append({"value": v})
        elif k == "event":
            d = date_obj(v)
            if d:
                g["events"].append(dict({"date": d}, **({"type": t} if t else {})))
        elif k == "relation":
            g["relations"].append(dict({"person": v}, **({"type": t} if t else {})))
        elif k == "im":
            g["imClients"].append(dict({"username": v}, **({"protocol": t} if t else {})))
        elif k == "address":
            g["addresses_more"].append(dict({"formattedValue": v}, **({"type": t} if t else {})))
        elif k == "occupation":
            g["occupations"].append({"value": v})
        elif k == "custom":
            g["userDefined"].append({"key": t or "-", "value": v})
    return g


def extra_known(c) -> bool:
    """추가 칸을 받은 적 있는 명함(NULL 이 아님) — 아니면 구글 추가 칸을 건드리지 않는다(§5.29 '추가 칸 처음')."""
    return c is not None and c.get("extra") is not None


def update_mask(c) -> str:
    from viewer.bizcard.gsync_api import UPDATE_BASE, UPDATE_FIELDS
    return UPDATE_FIELDS if extra_known(c) else UPDATE_BASE


def _takes_fields(fn) -> bool:
    """api 함수가 고칠 칸(fields)을 받는가 — 고칠 칸을 모르는 api(옛 가짜 api)는 늘 보낸 칸 그대로."""
    import inspect
    try:
        return "fields" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def _api_update(api, rn, person, c):
    """연락처 고치기 — 추가 칸을 받은 적 없는 명함은 기본 칸만(구글 추가 칸을 지우지 않게)."""
    mask = update_mask(c)
    from viewer.bizcard.gsync_api import UPDATE_FIELDS
    if mask == UPDATE_FIELDS or not _takes_fields(api.update):
        return api.update(rn, person)
    return api.update(rn, person, fields=mask)


def card_person(c: dict, etag: str = "", kakao: bool = False) -> dict:
    """명함 → 구글 사람(우리가 고치는 칸만). kakao = 이름 앞 '#'(카톡 친구추가 방지)."""
    nm = bare_name(c.get("name") or "")
    p = {"names": [{"unstructuredName": (KAKAO_MARK + nm) if (kakao and nm) else nm}],
         "organizations": [{"name": c.get("company") or "", "department": c.get("dept") or "", "title": c.get("title") or ""}],
         "phoneNumbers": [{"value": google_phone(n), "type": _C2G.get(k, "work")} for k, n in c.get("phones") or [] if n],
         "emailAddresses": [{"value": e} for e in c.get("emails") or [] if e],
         "addresses": [{"formattedValue": c.get("address") or ""}] if c.get("address") else [],
         "urls": [dict({"value": u}, **({"type": url_label(u)} if url_label(u) else {})) for u in c.get("urls") or [] if u],   # 드라이브 링크엔 이름표(261128-33)
         "biographies": [{"value": c.get("memo") or "", "contentType": "TEXT_PLAIN"}] if c.get("memo") else []}
    if extra_known(c):                                  # 추가 칸(261122-25) — 받은 적 없으면 싣지 않는다(고칠 칸에서도 빠짐)
        g = extra_person(c.get("extra"))
        more = g.pop("addresses_more")
        if more:
            p["addresses"] = (p["addresses"] or [{"formattedValue": ""}]) + more
        p.update(g)
    if etag:
        p["etag"] = etag
    return p


def _nz(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def _norm(v: dict) -> dict:
    return {"name": _nz(bare_name(v.get("name"))), "company": _nz(v.get("company")), "dept": _nz(v.get("dept")),
            "title": _nz(v.get("title")), "address": _nz(v.get("address")), "memo": (v.get("memo") or "").strip(),
            # 구글이 돌려주는 꼴과 같게 — 번호는 비교 숫자(`_phone_key` — 한국 번호면 국내 꼴 숫자, 구글엔 `+82 …` 로 올림 261128-18),
            # 종류는 올렸다 받은 꼴(종전: 명함의 `+82 10…`·종류 없는 번호가 명함 기준으로 올린 뒤에도 늘 '다름' 이라
            # 다시 싱크하면 '명함을 구글 값으로 고침' 이 나왔다 — 261122-8)
            "phones": sorted({(_rt_kind(k), _phone_key(n)) for k, n in v.get("phones") or [] if _phone_key(n)}),
            "emails": sorted({_nz(e) for e in v.get("emails") or [] if e}),
            "urls": sorted({(u or "").strip() for u in v.get("urls") or [] if u}),
            "extra": sorted({(k, t.strip().lower(), _nz(x)) for k, t, x in _extra_rt(v.get("extra"))})}


def _extra_rt(extra) -> list:
    """추가 칸을 구글에 올렸다 받은 꼴로(날짜 꼴 맞춤·쓸 수 없는 값 뺌) — 비교용."""
    if not extra:
        return []
    g = extra_person(extra)
    more = g.pop("addresses_more")
    return person_extra(dict(g, addresses=[{}] + more))


def lost_fields(card: dict, pv: dict, fields) -> list:
    """구글 쪽에서만 빠진 칸 — 글 칸은 명함에 있는데 구글이 빔, 전화·메일·누리집은 구글이 빠지기만 함(§5.29 '구글에서 지운 값')."""
    a, b = _norm(card), _norm(pv)
    out = []
    for f in fields:
        if isinstance(a[f], list):
            if set(b[f]) < set(a[f]):
                out.append(f)
        elif a[f] and not b[f]:
            out.append(f)
    return out


def diff_fields(card: dict, pv: dict) -> list:
    a, b = _norm(card), _norm(pv)
    return [k for k in a if a[k] != b[k]]


def _card_at_sync(store, cid: int, synced: float):
    """지난 싱크(synced) 뒤 사람이 처음 고치기 직전의 명함(변경 기록 §5.30 — 바뀌기 전 한 장) — 그 뒤 고친 적이 없으면 None.
    싱크가 고친 것(출처 sync)은 뺀다."""
    try:
        r = store.con.execute("SELECT row FROM card_history WHERE card_id=? AND kind='edit' AND at>? AND IFNULL(src,'edit')<>'sync' "
                              "ORDER BY id LIMIT 1", (cid, float(synced or 0))).fetchone()
    except Exception:
        return None
    if not r:
        return None
    try:
        row = json.loads(r[0] or "{}")
    except (ValueError, TypeError):
        return None
    for k in ("phones", "emails", "urls", "tags"):
        v = row.get(k)
        if isinstance(v, str):
            try:
                row[k] = json.loads(v or "[]")
            except (ValueError, TypeError):
                row[k] = []
    from viewer.bizcard.store import extra_load
    row["extra"] = extra_load(row.get("extra"))
    return row


# ── 짝 맞추기 ──
def _name_co(v: dict) -> str:
    from viewer.bizcard.recognize import strip_corp
    n = _nz(v.get("name"))
    return (n + "|" + _nz(strip_corp(v.get("company") or ""))) if n else ""


def _cell_keys(phones) -> set:
    """휴대폰 열쇠(끝 8자리) — 중복 검토와 같은 휴대폰 꼴(`people._mobile_keys` 한 곳 — 종류가 휴대폰이거나 01x, +82 꼴도, 팩스 빼고).
    구글 연락처·구글 vCard 는 종류 없는 번호를 '전화' 로 들인다(261120-46·-48)."""
    return {k[-8:] for k in P._mobile_keys({"phones": list(phones or [])})}


def match(cards: list, people: list) -> dict:
    """짝 없는 명함·사람 사이 — 메일 → 휴대폰 → 이름+회사 차례, 한 사람에 짝 하나. 반환 {card_id: resourceName}."""
    out, used = {}, set()
    pv = [(p["resourceName"], person_values(p)) for p in people]
    gcell = {rn: _cell_keys(v["phones"]) for rn, v in pv}
    ccell = {c["id"]: _cell_keys(c.get("phones")) for c in cards}
    for step in ("email", "cell", "name"):
        for c in cards:
            if c["id"] in out:
                continue
            for rn, v in pv:
                if rn in used:
                    continue
                if step == "email":
                    ok = bool({_nz(e) for e in c.get("emails") or [] if e} & {_nz(e) for e in v["emails"]})
                elif step == "cell":
                    ok = bool(ccell[c["id"]] & gcell[rn])
                else:
                    ok = bool(_name_co(c)) and _name_co(c) == _name_co(v)
                if ok:
                    out[c["id"]] = rn
                    used.add(rn)
                    break
    return out


def _google_src_ids(store) -> set:
    """출처가 구글인 칸이 있는 명함(구글 주소록 vCard 로 가져온 것 — `contact_src`, §5.24 D24)."""
    try:
        return {r[0] for r in store.con.execute("SELECT DISTINCT card_id FROM contact_src WHERE src=?", (SRC,))}
    except Exception:
        return set()


def show(v: dict, f: str) -> str:
    """미리보기 '옛 값 → 새 값' 의 한 칸 글(화면에만 — 로그에 싣지 않는다, §2.1 의 3)."""
    x = v.get(f)
    if f == "phones":
        x = ", ".join(n for _k, n in x or [] if n)
    elif f == "extra":                                  # 추가 칸 — '생일: …' 줄을 ' / ' 로(261122-25)
        x = " / ".join("%s%s: %s" % (tr(P.EXTRA_LABEL.get(k, k)), (" (%s)" % t) if t else "", val) for k, t, val in P.extra_clean(x))
    elif isinstance(x, (list, tuple)):
        x = ", ".join(str(i) for i in x if i)
    x = " / ".join(t.strip() for t in str(x or "").splitlines() if t.strip())
    return x if len(x) <= 80 else x[:79] + "…"


# ── 사진 ──
def g_photo(p: dict) -> str:
    """구글 연락처 사진 주소 — 기본 실루엣이면 ''. 출처가 연락처인 사진만(출처 없는 옛 응답도) — 상대의 구글 프로필 사진(PROFILE)은
    아이폰(CardDAV)에 연락처 사진으로 오지 않으므로 없는 것으로 본다(§5.29 '사진', 261128-18)."""
    for ph in p.get("photos") or []:
        src = ((ph.get("metadata") or {}).get("source") or {}).get("type")
        if src and src != "CONTACT":
            continue
        if not ph.get(DEFAULT_PHOTO) and ph.get("url"):
            return ph["url"]
    return ""


_SIG_MEMO = threading.local()


class _sig_memo:
    """`with _sig_memo():` — 그 스레드 안에서 같은 파일의 지문을 한 번만(계획 세우는 동안, 구글 싱크 SOT §5.29 '미리보기 속도', 261211-32 —
    종전엔 같은 그림을 명함마다 아홉 번까지 통째로 읽어 SHA1 했다)."""

    def __enter__(self):
        self._old = getattr(_SIG_MEMO, "d", None)
        _SIG_MEMO.d = {} if self._old is None else self._old
        return self

    def __exit__(self, *_a):
        _SIG_MEMO.d = self._old


def _sig(path: str) -> str:
    memo = getattr(_SIG_MEMO, "d", None)
    if memo is not None and path in memo:
        return memo[path]
    try:
        with open(path, "rb") as f:
            s = hashlib.sha1(f.read()).hexdigest()[:16]
    except OSError:
        s = ""
    if memo is not None:
        memo[path] = s
    return s


def _psig(path: str) -> str:
    """연락처 사진으로 올린 것의 지문 — 자르는 판을 섞는다(판이 바뀌면 다시 올림, §5.29 '사진', 261128-30)."""
    s = _sig(path)
    return ("c%d:%s" % (PHOTO_CROP_VER, s)) if s else ""


def _face_square(im):
    """연락처 사진 — 명함찾기 얼굴 썸네일과 같은 자르기(가장 큰 얼굴 + 머리 위 여백, 없으면 중요 부분 정사각)를 원본에서(261128-30)."""
    from viewer.bizcard import face_thumb as FT
    fs = FT.faces(im)
    return im.crop(FT.face_box(im, fs) if fs else FT.salient_box(im))


MEMO_PHOTO_RE = re.compile(r"^%s: https://drive\.google\.com/file/d/([^/\s?]+)/view(?:\?v=([0-9a-f]+))?\s*$"
                           % MEMO_LINK_PHOTO.replace("{n}", r"(\d+)"))


DRIVE_URL_RE = re.compile(r"^https://drive\.google\.com/file/d/([^/\s?#]+)/view(?:\?([^\s#]*))?$")
LINK_LABEL_FRONT, LINK_LABEL_BACK = "명함 앞면", "명함 뒷면"   # 웹사이트 칸 이름표 — 인물 사진은 MEMO_LINK_PHOTO 꼴(데이터라 번역하지 않음, 261128-33)


def side_link(fid: str, side: str, ver: str = "") -> str:
    """드라이브 링크 — 웹사이트 칸에 면마다 한 줄(261128-33). 끝 `?s=<면>&v=<내용 지문>`: 면(front·back·photo<n>)으로 이름표를,
    지문(올린 JPG md5 앞 12자)으로 같은 파일 id 의 내용 바뀜을 다른 PC 가 알아챈다(261128-32)."""
    from viewer.bizcard.gsync_api import drive_link
    return drive_link(fid) + "?s=" + side + ("&v=" + ver if ver else "")


def parse_drive_url(u: str):
    """드라이브 링크 → (파일 id, 면, 지문) — 아니면 None. 옛 링크(물음표 없음)는 면·지문이 ''."""
    m = DRIVE_URL_RE.match((u or "").strip())
    if not m:
        return None
    qs = dict(x.split("=", 1) for x in (m.group(2) or "").split("&") if "=" in x)
    return m.group(1), qs.get("s", ""), qs.get("v", "")


def url_label(u: str) -> str:
    """웹사이트 칸 이름표 — '명함 앞면'·'명함 뒷면'·'인물 사진 n'(이 앱이 적은 드라이브 링크만, 아니면 '')."""
    d = parse_drive_url(u)
    s = d[1] if d else ""
    if s == "front":
        return LINK_LABEL_FRONT
    if s == "back":
        return LINK_LABEL_BACK
    m = re.fullmatch(r"photo(\d+)", s)
    return MEMO_LINK_PHOTO.format(n=m.group(1)) if m else ""


def memo_photo_links(memo: str) -> list:
    """메모 끝 '인물 사진 n: <드라이브 링크>' 줄(옛 꼴) → [(n, 파일 id, 내용 지문)]."""
    out = []
    for ln in (memo or "").splitlines():
        m = MEMO_PHOTO_RE.match(ln.strip())
        if m:
            out.append((int(m.group(1)), m.group(2), m.group(3) or ""))
    return out


def photo_links(urls, memo: str = "") -> list:
    """인물 사진 드라이브 링크 [(n, 파일 id, 지문)] — 웹사이트 칸(`?s=photo<n>`, 261128-33) + 메모의 옛 줄(§5.29 '드라이브 사진 받기')."""
    out = []
    for u in urls or []:
        d = parse_drive_url(u)
        m = re.fullmatch(r"photo(\d+)", d[1]) if d else None
        if m:
            out.append((int(m.group(1)), d[0], d[2]))
    return out + memo_photo_links(memo)


def _is_link_line(ln: str) -> bool:
    s = ln.strip()
    return bool(MEMO_PHOTO_RE.match(s)) or (s.startswith(MEMO_LINK_BACK + ": ") and bool(DRIVE_URL_RE.match(s[len(MEMO_LINK_BACK) + 2:])))


def link_moves(c: dict, dr: dict) -> dict:
    """옛 링크를 웹사이트 칸으로(261128-33, 사용자 결정 '옮기고 메모에서 지움'·'뒷면도') — 메모의 '명함 뒷면:'·'인물 사진 n:' 줄은
    빼서 이름표 붙는 링크로 웹사이트에, 웹사이트의 옛 앞면 링크(물음표 없음, 이 PC 가 올린 앞면)는 '?s=front' 꼴로. 바꿀 것 {memo, urls} 또는 {}."""
    memo = c.get("memo") or ""
    urls = list(c.get("urls") or [])
    have = {(parse_drive_url(u) or ("",))[0] for u in urls}
    keep, add = [], []
    for ln in memo.splitlines():
        if not _is_link_line(ln):
            keep.append(ln)
            continue
        s = ln.strip()
        m = MEMO_PHOTO_RE.match(s)
        if m:
            fid, side, ver = m.group(2), "photo" + m.group(1), m.group(3) or ""
        else:
            fid, _s, ver = parse_drive_url(s[len(MEMO_LINK_BACK) + 2:])
            side = "back"
        if fid not in have:
            add.append(side_link(fid, side, ver))
            have.add(fid)
    front = (dr.get("front") or {}) if isinstance(dr.get("front"), dict) else {}
    new_urls = []
    for u in urls:
        d = parse_drive_url(u)
        if d and not d[1] and front.get("id") == d[0]:
            u = side_link(d[0], "front", front.get("v", ""))
        new_urls.append(u)
    new_urls += add
    new_memo = "\n".join(keep).strip("\n")
    out = {}
    if new_memo != memo.strip("\n") and len(keep) != len(memo.splitlines()):
        out["memo"] = new_memo
    if new_urls != urls:
        out["urls"] = new_urls
    return out


def _shrunk_md5(path) -> str:
    """드라이브에 올릴 꼴로 줄인 JPG 의 md5 — 받은 드라이브 파일과 이 PC 사진이 같은지(드라이브엔 줄인 것만 있다)."""
    import os
    try:
        tmp = _shrunk(path)
    except Exception:
        return ""
    try:
        return _md5(tmp)
    finally:
        os.unlink(tmp)


def first_photo(card: dict, folder: str) -> str:
    pf = P.photo_front(card, folder)
    ps = P.person_photos(pf) if pf else []
    return ps[0] if ps else ""


# ── 계획 ──
def all_cards(store) -> list:
    return [store._row(r) for r in store.con.execute("SELECT * FROM cards ORDER BY id")]


def label_tags(store) -> list:
    """구글 라벨로 올릴 해시태그(명함 환경설정, §5.29 '라벨')."""
    return [t for t in (store.meta_get(OPT_LABELS, []) or []) if str(t).strip()]


def label_off(store) -> set:
    return {P._tagkey(t) for t in (store.meta_get(OPT_LABELS_OFF, []) or [])}


def add_label_tags(store, names) -> None:
    """가져온 구글 라벨을 '구글 라벨로 올릴 해시태그' 에(끈 것 빼고) — 양방향(사용자 지시 261121)."""
    off, cur = label_off(store), label_tags(store)
    have = {P._tagkey(t) for t in cur}
    new = [n for n in dict.fromkeys(names or []) if P._tagkey(n) and P._tagkey(n) not in have and P._tagkey(n) not in off]
    if new:
        store.meta_set(OPT_LABELS, cur + new)


def _user_groups(groups) -> dict:
    """사람이 만든 라벨만 {contactGroups/…: 이름} — 시스템 라벨(myContacts·starred …)은 뺀다."""
    return {g["resourceName"]: g.get("name") or "" for g in groups or [] if g.get("groupType", "USER_CONTACT_GROUP") == "USER_CONTACT_GROUP"}


def person_labels(p: dict, gmap: dict) -> list:
    return [gmap[m["contactGroupMembership"]["contactGroupResourceName"]] for m in p.get("memberships") or []
            if (m.get("contactGroupMembership") or {}).get("contactGroupResourceName") in gmap]


PROGRESS_GAP = 0.1                               # 계획 진행 알림 사이 최소 초(구글 싱크 SOT §5.29 '미리보기 속도', 261211-32)


def plan(store, people: list, folder: str = "", photos: bool = False, drive: bool = False, card_first: bool = False,
         groups=None, tag_labels: bool = True, progress=None) -> list:
    """계획 줄 [{kind, card_id, rn, name, fields, ...}] — 네트워크 없이. 반영 전에는 아무것도 바꾸지 않는다.
    card_first = '명함 기준으로 올리기'(§5.29, 261120-59) — 명함 값이 이김: 구글에서 지워진 짝은 새 연락처로 다시, 구글 → 명함 줄 없음.
    progress(i, n) = 견준 명함 수(`PROGRESS_GAP` 초마다·끝에 한 번, 261211-32). 계획 동안 인물 폴더 목록·그림 지문은 한 번만 읽는다."""
    with P.listing_memo(), _sig_memo():
        return _plan(store, people, folder, photos, drive, card_first, groups, tag_labels, progress)


def _plan(store, people, folder, photos, drive, card_first, groups, tag_labels, progress) -> list:
    init(store)
    lk = links(store)
    kb = kakao_rows(store)
    new_k = kakao_new_default(store)
    cards = all_cards(store)
    by_id = {c["id"]: c for c in cards}
    by_rn = {p["resourceName"]: p for p in people}
    rn_linked = {v["rn"] for v in lk.values()}
    rows = []
    pairs = []
    regone = []                                            # card_first — 구글에서 지워진 짝의 명함(새 연락처로 다시)
    known = set(lk) | _google_src_ids(store)               # 예전 구글에 있던 명함(§5.29 '카톡' — 새로 보낼 때 # 없이, 261120-59)
    for cid, l in list(lk.items()):
        c, p = by_id.get(cid), by_rn.get(l["rn"])
        if c is not None and l.get("front") and l["front"] != (c.get("front") or ""):
            c = None                                       # 짝지은 명함은 지워졌고 같은 id 를 새 명함이 받음 — 새 명함은 짝 없는 쪽으로
            lk.pop(cid)
            lk[-cid] = l
        if c is None and p is not None:
            row = {"kind": MERGED_GOOGLE if l.get("merged") else GONE_CARD, "card_id": cid, "rn": l["rn"],
                   "name": person_values(p)["name"]}
            if card_first and row["kind"] == GONE_CARD:
                row["default_on"] = True                   # 명함 기준 — 명함에서 지운 사람은 구글에서도(사용자 결정 261122-8)
            rows.append(row)
        elif p is None and c is not None:
            if card_first:
                regone.append(c)
            else:
                rows.append({"kind": GONE_GOOGLE, "card_id": cid, "rn": l["rn"], "name": c.get("name") or ""})
        elif c is not None:
            pairs.append((c, p, l))
    free_cards = [c for c in cards if c["id"] not in lk] + regone
    from_google = _google_src_ids(store)
    # '#' 판정 차례(§5.29 '카톡', 261120-72): ① 직접 정한 표시 ② 구글 흔적 → # 없이 ③ 싱크가 적은 자동 표시 ④ 기본값
    auto_false = {cid for cid, (b, t) in kb.items() if t <= 0 and not b}
    linked_nokb = {cid for cid in lk if cid > 0 and cid not in kb}
    ev0 = from_google | auto_false | linked_nokb
    ev_mob = {k for c in cards if c["id"] in ev0 for k in P._mobile_keys(c)}

    def kakao_reason(c):
        cid, row = c["id"], kb.get(c["id"])
        if row is not None and row[1] > 0:
            return bool(row[0]), "user"
        if row is not None and (row[1] < 0 or (row[0] and cid in from_google and str(c.get("front") or "").startswith("contact:"))):
            return bool(row[0]), "google_name"                 # 구글 이름의 '#' 를 받아 적은 표시(옛 기록 — 구글에서 가져온 그림 없는 명함)
        if cid in from_google:
            return False, "google_src"
        if cid in auto_false:
            return False, "google_name"
        if cid in linked_nokb:
            return False, "linked"
        if set(P._mobile_keys(c)) & ev_mob:
            return False, "same_mobile"
        if row is not None:
            return bool(row[0]), "auto"
        return new_k, ("new" if new_k else "off")

    def new_kakao(c):
        return kakao_reason(c)[0]
    free_people = [p for p in people if p["resourceName"] not in rn_linked]
    m = match(free_cards, free_people)
    use_labels = groups is not None
    photo_gone = photo_gone_ids(store) if photos else set()
    gmap_all = _user_groups(groups) if use_labels else {}
    # 탭 라벨(§5.29 '탭 라벨', 261128-31)은 해시태그로 오가지 않는다 — 탭에 짝지은 라벨·탭과 이름이 같은 라벨·해시태그는 뺀다
    tabs = _tabs(store) if use_labels else []
    tmap = {str(k): v for k, v in (store.meta_get(META_TAB_GROUPS, {}) or {}).items()} if use_labels else {}
    toff = {str(x) for x in (store.meta_get(TAB_OFF_KEY, []) or [])} if use_labels else set()
    tab_keys = {P._tagkey(n) for g, n in tabs if str(g) not in toff}
    tab_rns = {v.get("rn") for v in tmap.values() if v.get("rn")}
    gmap = {rn: n for rn, n in gmap_all.items() if rn not in tab_rns and P._tagkey(n) not in tab_keys} if tag_labels else {}
    ch = {}
    if use_labels and tag_labels:                          # 고른 해시태그 + 구글 라벨(끈 것 빼고, 사용자 지시 261121 '구글의 라벨을 해시태그로')
        off = label_off(store)
        for t in label_tags(store) + sorted(gmap.values()):
            k = P._tagkey(t)
            if k and k not in off and k not in tab_keys:
                ch.setdefault(k, t)

    def _keys(names):
        return [k for k in dict.fromkeys(P._tagkey(t) for t in names or []) if k in ch]
    n_all, done, last = len(pairs) + len(free_cards), [0], [0.0]

    def tick(k=1):
        done[0] += k
        if progress is not None and (done[0] >= n_all or time.monotonic() - last[0] >= PROGRESS_GAP):
            last[0] = time.monotonic()
            progress(done[0], n_all)
    for c in free_cards:
        if c["id"] in m:
            pairs.append((c, by_rn[m[c["id"]]], {"rn": m[c["id"]], "synced": 0.0, "photo_sig": "", "drive": {}, "new": True}))
        else:
            rows.append({"kind": NEW_GOOGLE, "card_id": c["id"], "rn": "", "name": c.get("name") or "",
                         "kakao": new_kakao(c), "kakao_why": kakao_reason(c)[1],    # 새로 보낼 때는 기본 친구추가 방지(까닭은 미리보기에)
                         "maybe_dup": c["id"] in from_google and not card_first,    # 구글 vCard 로 가져온 명함 — 구글에 이미 있을 수 있음
                         "labels": [ch[k] for k in _keys(c.get("tags"))]})
            if photos and first_photo(c, folder):            # 새 연락처도 같은 [적용] 에서 사진·드라이브(261120-70)
                rows.append({"kind": PHOTO_UP, "card_id": c["id"], "rn": "", "new": True, "name": c.get("name") or "",
                             "path": first_photo(c, folder)})
            if drive:
                rows += _drive_rows(c, "", {}, folder, new=True)
            tick()
    g_only = set(store.meta_get(GOOGLE_ONLY_KEY, []) or [])   # '지워짐' 을 남긴 연락처 — 다시 가져오라 하지 않음(261122-8)
    for p in free_people:
        if card_first and p["resourceName"] not in m.values() and p["resourceName"] not in g_only:
            # 명함 기준 — 구글에만 있는 사람(이름 없는 것·짝 없이 명함에서 지워진 사람)도 미리보기에서 정한다(261122-17, 사용자 결정)
            rows.append({"kind": GOOGLE_EXTRA, "card_id": 0, "rn": p["resourceName"], "name": person_values(p)["name"]})
            continue
        if p["resourceName"] not in m.values() and not card_first and p["resourceName"] not in g_only:
            rows.append({"kind": NEW_CARD, "card_id": 0, "rn": p["resourceName"], "name": person_values(p)["name"],
                         "tags_add": [ch[k] for k in _keys(person_labels(p, gmap))]})
    for c, p, l in pairs:
        tick()
        pv = person_values(p)
        if not extra_known(c):                               # 추가 칸을 받은 적 없음 — 구글 값으로 보고 견준다(§5.29 '추가 칸 처음', 261122-25)
            c = dict(c, extra=pv["extra"], _extra_new=bool(pv["extra"]))
        d = diff_fields(c, pv)
        pt, ct, syn = person_time(p), float(c.get("updated") or 0), float(l.get("synced") or 0)
        g_k = pv["kakao"]
        row = kb.get(c["id"])
        c_k = g_k if row is None else row[0]                 # 표시가 없으면 구글 이름대로(이미 있는 연락처는 그대로)
        want, why = kakao_reason(c)
        if row is not None and row[1] == 0 and bool(row[0]) == g_k and want != g_k:
            # 싱크가 자동으로 붙인 '#' 가 구글 흔적 규칙과 어긋남 — '# 바로잡기'(구글 이름이 자동 표시 그대로일 때만, 261120-72)
            rows.append({"kind": KAKAO_FIX, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                         "kakao": want, "kakao_why": why, "etag": p.get("etag") or ""})
            c_k = want
        elif row is None and g_k:
            if not card_first:
                rows.append({"kind": KAKAO_DOWN, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "", "kakao": True})
        elif row is not None and row[0] != g_k:
            up = row[1] > syn or card_first                    # 표시를 바꾼 뒤면 구글로, 아니면 구글 이름대로(명함 기준이면 늘 구글로)
            rows.append({"kind": KAKAO_UP if up else KAKAO_DOWN, "card_id": c["id"], "rn": p["resourceName"],
                         "name": c.get("name") or "", "kakao": row[0] if up else g_k, "etag": p.get("etag") or ""})
            c_k = row[0] if up else g_k
        if d:
            g_new, c_new = pt > syn, ct > syn
            to_card = not card_first and ((g_new and not c_new) or (g_new == c_new and pt > ct))   # 한쪽만 바뀌었으면 그쪽, 둘 다면 나중 것
            if to_card and not l.get("new"):
                # 구글 고친 시각은 우리 칸이 안 바뀌어도(휴대폰 동기화·사진 등) 늦어진다 — 구글 값이 지난 싱크 때의 명함 값 그대로면
                # 바뀐 것은 명함뿐 → 구글로(261122-17, 사용자 보고 '명함 프로그램에서 조금 전 수정한 인물 자료' 가 '명함을 구글 값으로')
                old = _card_at_sync(store, c["id"], syn)
                if old is not None and not diff_fields(old, pv):
                    to_card = False
            lost = lost_fields(c, pv, d) if to_card and not l.get("new") else []   # 구글에서만 빠진 값은 따로 묻는다(261120-62)
            keep = [f for f in d if f not in lost]
            if keep:
                rows.append({"kind": TO_CARD if to_card else TO_GOOGLE, "card_id": c["id"], "rn": p["resourceName"],
                             "name": c.get("name") or pv["name"], "fields": keep, "etag": p.get("etag") or "", "link": bool(l.get("new")),
                             "kakao": c_k,
                             "changes": [(f,) + ((show(c, f), show(pv, f)) if to_card else (show(pv, f), show(c, f))) for f in keep]})
            if lost:
                rows.append({"kind": GONE_VALUE, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or pv["name"],
                             "fields": lost, "etag": p.get("etag") or "", "kakao": c_k,
                             "changes": [(f, show(c, f), show(pv, f)) for f in lost]})
        if c.get("_extra_new"):                              # 구글 추가 칸을 처음 받아 적는다 — '명함 고침 — 추가 칸'(처음 체크)
            r0 = next((r for r in rows if r["kind"] == TO_CARD and r["card_id"] == c["id"]), None)
            ch0 = ("extra", show({}, "extra"), show(pv, "extra"))
            if r0 is not None:
                r0["fields"].append("extra")
                r0["changes"].append(ch0)
            else:
                rows.append({"kind": TO_CARD, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or pv["name"],
                             "fields": ["extra"], "etag": p.get("etag") or "", "link": bool(l.get("new")), "kakao": c_k,
                             "changes": [ch0]})
        if not d and not l.get("new") and not any(r["card_id"] == c["id"] and r["kind"] in (TO_CARD, TO_GOOGLE, GONE_VALUE) for r in rows):
            # 값은 같은데 구글 번호가 국내 꼴 — 국제 꼴로 한 번 고쳐 올린다(§5.29 '오가는 칸', 261128-18)
            graw = [(x.get("value") or "").strip() for x in p.get("phoneNumbers") or [] if x.get("value")]
            if any(google_phone(v) != v for v in graw):
                rows.append({"kind": TO_GOOGLE, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or pv["name"],
                             "fields": ["phones"], "etag": p.get("etag") or "", "link": False, "kakao": c_k, "phone_form": True,
                             "changes": [("phones", ", ".join(graw),
                                          ", ".join(google_phone(n) for _k, n in c.get("phones") or [] if n))]})
        if l.get("new") and not d and not c.get("_extra_new"):   # 처음 짝 — 값이 같으면 짝만 적는다
            rows.append({"kind": "link", "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                         "etag": p.get("etag") or "", "labels": [ch[k] for k in set(_keys(c.get("tags"))) & set(_keys(person_labels(p, gmap)))]})
        if ch:                                               # 고른 해시태그 ↔ 구글 라벨(§5.29 '라벨', 261120-61)
            C, Gs = set(_keys(c.get("tags"))), set(_keys(person_labels(p, gmap)))
            L = (C & Gs) if l.get("new") else set(_keys(l.get("labels")))
            if card_first:
                add_g, rm_g, add_t, rm_t = C - Gs, Gs - C, set(), set()
            else:
                add_g, rm_g = (C - L) - Gs, (L - C) & Gs
                add_t, rm_t = (Gs - L) - C, (L - Gs) & C
            if add_g or rm_g or add_t or rm_t:
                nm = lambda ks: sorted(ch[k] for k in ks)
                txt = " ".join(["+" + x for x in nm(add_g)] + ["−" + x for x in nm(rm_g)])
                tt = " ".join(["+" + x for x in nm(add_t)] + ["−" + x for x in nm(rm_t)])
                rows.append({"kind": LABELS, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                             "add_g": nm(add_g), "rm_g": nm(rm_g), "add_t": nm(add_t), "rm_t": nm(rm_t),
                             "labels": nm((C | add_t) - rm_t),
                             "txt": "  ".join(x for x in (("구글 " + txt) if txt else "", ("해시태그 " + tt) if tt else "") if x)})
        if photos:
            mine = first_photo(c, folder)
            gp = g_photo(p)
            ps = l.get("photo_sig") or ""
            sm = _sig(mine) if mine else ""                   # 읽지 못하는 파일이면 빈 지문 — 아래 두 갈래로 건너뛰지 않는다
            if sm and ps == PHOTO_KEEP + sm:
                pass                                          # '이대로 둠' — 그 사진이 바뀌기 전엔 묻지 않음(261129-27)
            elif sm and not gp and ps == _psig(mine) and not card_first:
                pass                                          # 이 사진은 이미 올렸다 — 구글이 연락처 사진으로 돌려주지 않아도 다시 올리지 않음(261129-27 되풀이)
            elif mine and not gp:
                rows.append({"kind": PHOTO_UP, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                             "path": mine, "why": "profile" if p.get("photos") else "none"})
            elif mine and gp and l.get("photo_sig") and l["photo_sig"] == _sig(mine):
                # 이 PC 의 그 사진을 자르지 않고 올렸던 짝 — 얼굴 잘라 한 번 다시(§5.29 '사진', 261128-30)
                rows.append({"kind": PHOTO_UP, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                             "path": mine, "recrop": True, "why": "recrop"})
            elif gp and not mine and c["id"] in photo_gone:   # 명함에서 지운 사진 — 다시 받지 않고 구글 사진도 지울까(261120-65)
                rows.append({"kind": PHOTO_GONE, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or ""})
            elif gp and not mine and not card_first:
                rows.append({"kind": PHOTO_DOWN, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                             "url": gp})
        if drive:
            mv = link_moves(c, l.get("drive") or {}) if not l.get("new") else {}
            if mv:                                                # 옛 메모 링크 줄 → 웹사이트(261128-33)
                rows.append({"kind": LINK_MOVE, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                             "fields": sorted(mv), "etag": p.get("etag") or "",
                             "changes": [(f, show(c, f), show(mv, f)) for f in sorted(mv)]})
            rows += _drive_down_rows(c, p, l, folder)             # 다른 PC 가 올린 인물 사진(261128-32)
            rows += _drive_rows(c, p["resourceName"], l.get("drive") or {}, folder)
    if use_labels:                                           # 앱이 쓰던 라벨을 고른 목록에서 뺐으면 — 지울까요(기본 남김)
        used = store.meta_get(META_LABEL_GROUPS, {}) or {}
        for name, grn in sorted(used.items()):
            if P._tagkey(name) not in ch and grn in gmap:
                rows.append({"kind": LABEL_GONE, "card_id": 0, "rn": grn, "name": name})
        rows += _tab_rows(store, tabs, tmap, toff, gmap_all, people, pairs, card_first)
    queued = {_fail_key(x) for x in (store.meta_get(QUEUE_KEY, []) or [])}
    rows = [r for r in rows if _fail_key(r) not in queued]   # 대기열에서 올리는 중 — 다시 내지 않음(§5.29 '단계')
    failed = set(store.meta_get(FAILED_KEY, []) or [])
    last_why = store.meta_get(MEDIA_WHY_KEY, {}) or {}
    last_err = store.meta_get(MEDIA_ERR_KEY, {}) or {}
    hold = store.meta_get(HOLD_KEY, {}) or {}
    for r in rows:                                           # 지난번 못 올린 것 — '(지난번 못 올림)', 체크된 채(§5.29 '못 올렸을 때')
        if _fail_key(r) in failed:
            r["retry"] = True
        if _fail_key(r) in last_why:                         # 지난 실패 까닭(한 번이라도, 261129-27)
            r["last_why"] = last_why[_fail_key(r)]
        if _fail_key(r) in last_err:                         # 구체 꼴(HTTP 코드·구글 reason, 261129-29)
            r["last_err"] = last_err[_fail_key(r)]
        hk = hold.get(_fail_key(r))
        if hk and r.get("path") and _sig(r["path"]) == hk:   # 같은 그림이 거듭 거절 — 보류(처음 꺼짐·확인할 수에서 뺌, 그림이 바뀌면 풀림, 261129-29)
            r["hold"], r["default_on"] = True, False
    order = {k: i for i, k in enumerate(KINDS + ("link",))}
    rows.sort(key=lambda r: (order.get(r["kind"], 99), r.get("name") or ""))
    return rows


def _drive_rows(c, rn, have, folder, new=False) -> list:
    """드라이브 줄 — 정리본 앞·뒷면(그림 명함만)과 인물 사진들(`photo1`…), 지난번과 지문이 다른 것만(§5.29 '드라이브')."""
    out, sides = [], []
    if not str(c.get("front") or "").startswith("contact:"):
        sides += [("front", c.get("front") or ""), ("back", c.get("back") or "")]
    pf = P.photo_front(c, folder)
    sides += [("photo%d" % (i + 1), p) for i, p in enumerate(P.person_photos(pf) if pf else [])]
    known = {v.get("sig") for v in have.values() if isinstance(v, dict) and v.get("sig")}   # 드라이브에 이미 있는 내용(받은 것 'dl:…' 도, 261128-32)
    for side, path in sides:
        if path and _sig(path) and (have.get(side) or {}).get("sig") != _sig(path) and _sig(path) not in known:
            r = {"kind": DRIVE_UP, "card_id": c["id"], "rn": rn, "name": c.get("name") or "", "side": side, "path": path}
            if new:
                r["new"] = True
            out.append(r)
    return out


def _tabs(store) -> list:
    """탭 (id, 이름) 전부 — 탭 표가 아직 없는 명함 DB(탭을 연 적 없음)면 []."""
    import sqlite3
    try:
        return P.fav_groups(store)
    except sqlite3.OperationalError:
        return []


def _drive_down_rows(c, p, l, folder) -> list:
    """다른 PC 가 올린 인물 사진 받기 줄(§5.29 '드라이브 사진 받기', 261128-32) — 구글 연락처 메모의 '인물 사진 n: <링크>' 가운데
    이 PC 짝 기록(`drive` 의 어느 면·받은 것 'dl:<id>')에 없는 파일 id 만. 이 PC 의 n 번째 사진도 기록 뒤 바뀌었으면 충돌(처음 꺼짐)."""
    have = l.get("drive") or {}
    recs = [v for v in have.values() if isinstance(v, dict) and v.get("id")]
    pf = P.photo_front(c, folder)
    local_sigs = {_sig(x) for x in (P.person_photos(pf) if pf else [])}
    out, seen = [], set()
    pv = person_values(p)
    for n, fid, ver in photo_links(pv.get("urls"), pv.get("memo") or ""):
        mine = [v for v in recs if v["id"] == fid]
        if not fid or fid in seen or any(not ver or v.get("v", "") == ver for v in mine):
            continue                                       # 이 PC 가 올렸거나 이미 받은 그 판
        seen.add(fid)
        rec = mine[0] if mine else {}
        conflict = bool(rec.get("sig") and rec["sig"] not in local_sigs)   # 이 PC 의 그 사진도 받은 뒤(올린 뒤) 바뀜
        out.append({"kind": DRIVE_DOWN, "card_id": c["id"], "rn": p["resourceName"], "name": c.get("name") or "",
                    "side": "photo%d" % n, "file_id": fid, "ver": ver, "path": "", "conflict": conflict, "default_on": not conflict})
    return out


def _tab_rows(store, tabs, tmap, toff, gmap_all, people, pairs, card_first) -> list:
    """탭 ↔ 구글 라벨 줄(§5.29 '탭 라벨', 261128-31) — 탭마다 한 줄: 라벨 만들기·이름 바꿈·구성원 더함/뺌(짝지은 사람만).
    지난 싱크 때 기록(meta gsync_tab_groups)과 견줘 한쪽에서 바뀐 것만 다른 쪽으로, 처음엔 양쪽을 합친다."""
    rows = []
    rn2cid = {p["resourceName"]: c["id"] for c, p, _l in pairs}
    cid2rn = {v: k for k, v in rn2cid.items()}
    by_key = {}
    for rn, n in gmap_all.items():
        by_key.setdefault(P._tagkey(n), rn)
    gm = {}                                                  # 라벨 → 짝지은 명함 id
    for p in people:
        cid = rn2cid.get(p["resourceName"])
        if cid is None:
            continue
        for m in p.get("memberships") or []:
            g = (m.get("contactGroupMembership") or {}).get("contactGroupResourceName")
            if g:
                gm.setdefault(g, set()).add(cid)
    live = {str(g) for g, _n in tabs}
    for gid, name in tabs:
        if str(gid) in toff or not str(name or "").strip():
            continue
        rec = tmap.get(str(gid)) or {}
        if rec.get("rn") and rec["rn"] not in gmap_all and not card_first:
            rows.append({"kind": TAB_G_GONE, "card_id": 0, "rn": rec["rn"], "gid": gid, "name": name})
            continue
        grn = rec.get("rn") if rec.get("rn") in gmap_all else by_key.get(P._tagkey(name), "")
        first = not rec.get("rn") or rec.get("rn") != grn
        M = {c["id"] for c in P.fav_members(store, gid) if c["id"] in cid2rn}
        G_ = set(gm.get(grn, set())) if grn else set()
        L = (M & G_) if first else {int(x) for x in rec.get("members") or []}
        if card_first:
            add_g, rm_g, add_t, rm_t = M - G_, G_ - M, set(), set()
        else:
            add_g, rm_g = (M - L) - G_, (L - M) & G_
            add_t, rm_t = (G_ - L) - M, (L - G_) & M
        gname, old = gmap_all.get(grn, ""), rec.get("name") or ""
        ren_g = ren_t = ""
        if grn and gname != name:
            if card_first or first or old != name:            # 탭 이름이 바뀜(또는 처음) — 구글 라벨이 탭을 따름
                ren_g = name
            else:                                             # 탭은 그대로, 구글에서 라벨 이름을 바꿈 — 탭이 따름
                ren_t = gname
        final = sorted((M | add_t) - rm_t)
        if not (not grn or first or add_g or rm_g or add_t or rm_t or ren_g or ren_t or final != sorted(L)):
            continue
        rows.append({"kind": TAB_LABEL, "card_id": 0, "rn": grn, "gid": gid, "name": name, "create": not grn,
                     "add_g": sorted(cid2rn[x] for x in add_g), "rm_g": sorted(cid2rn[x] for x in rm_g),
                     "add_t": sorted(add_t), "rm_t": sorted(rm_t), "rename_g": ren_g, "rename_t": ren_t, "members": final})
    for gid_s, rec in sorted(tmap.items()):
        if gid_s not in live and rec.get("rn") in gmap_all:   # 탭을 지웠다 — 라벨도 지움(처음 체크, 사용자 결정 261128)
            rows.append({"kind": TAB_GONE, "card_id": 0, "rn": rec["rn"], "gid": int(gid_s), "name": rec.get("name") or ""})
    return rows


def _fail_key(r) -> str:
    return "%s|%s|%s" % (r["kind"], r.get("card_id"), r.get("side") or "")


def _why(e) -> str:
    """실패 까닭 갈래 — quota·auth·limit·net·other·local(값은 싣지 않는다). local = 구글에 보내기 전 이 PC 에서 난 예외(그림 읽기·자르기 등,
    261129-30 — 종전엔 '그 밖' 으로 뭉뚱그려 구글이 거절한 것처럼 보였다)."""
    from viewer.bizcard.gsync_auth import AuthError
    from viewer.bizcard.gsync_api import ApiError
    if isinstance(e, AuthError):                             # 토큰 갱신 — 서버가 거절(만료·철회)이면 auth, 닿지 못했으면 net(261128-37)
        return "net" if str(e) and not str(e).startswith("http") and str(e) not in ("not connected", "no access token") else "auth"
    st, rs = getattr(e, "status", None), (getattr(e, "reason", "") or "")
    if rs == "storageQuotaExceeded":
        return "quota"
    if st == 429 or rs in ("rateLimitExceeded", "userRateLimitExceeded", "RESOURCE_EXHAUSTED"):
        return "limit"
    if st in (401, 403):
        return "auth"
    if st == 0:
        return "net"
    if not isinstance(e, (ApiError, AuthError)):
        return "local"
    return "other"


def _detail(e) -> str:
    """실패 꼴 — 'HTTP <코드> · <구글 reason>' 또는 예외 이름(값·토큰·경로는 싣지 않는다, 261129-29 — '그 밖' 으로 뭉뚱그리던 것)."""
    st, rs = getattr(e, "status", None), (getattr(e, "reason", "") or "")
    if st:
        return ("HTTP %d · %s" % (st, rs)) if rs else ("HTTP %d" % st)
    from viewer.bizcard.gsync_api import ApiError
    if isinstance(e, ApiError):
        return (str(e) or "ApiError")[:40]                   # 네트워크 — 예외 이름만 담겨 있다
    return type(e).__name__


def _shrunk(path) -> str:
    """드라이브에 올릴 줄인 사본(긴 변 DRIVE_MAX_PX·JPG DRIVE_QUALITY) — 임시 파일 경로, 부른 쪽이 지운다."""
    import os
    import tempfile
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((DRIVE_MAX_PX, DRIVE_MAX_PX))
        fd, tmp = tempfile.mkstemp(suffix=".jpg")
        os.close(fd)
        im.save(tmp, "JPEG", quality=DRIVE_QUALITY)
    return tmp


def counts(rows: list) -> dict:
    out = {}
    for r in rows:
        out[r["kind"]] = out.get(r["kind"], 0) + 1
    return out


# ── 반영 ──
def apply(store, api, rows: list, folder: str = "", drive_folder: str = DRIVE_FOLDER_DEFAULT, progress=None,
          people=None) -> dict:
    """반영 — 바뀐 명함은 변경 기록에 출처 '싱크' 로(§5.30)."""
    from viewer.bizcard import history as H
    with H.source(store, "sync"):
        return _apply(store, api, rows, folder, drive_folder, progress, people)


def _apply(store, api, rows: list, folder: str = "", drive_folder: str = DRIVE_FOLDER_DEFAULT, progress=None,
           people=None) -> dict:
    """1단계 — 고른 글 줄만 반영(배경). 사진·드라이브 줄은 대기열(QUEUE_KEY)에 넣고 2단계 `run_media` 가 올린다(§5.29 '단계', 261120-71).
    반환 {'done', 'failed', 'delete_cards': [id], 'reasons': {까닭: n}, 'queued': 대기열에 넣은 수} — 명함 지우기는 부르는 쪽이 휴지통 길로(§5.20)."""
    init(store)
    P.src_init(store)
    done = failed = 0
    delete_cards = []
    reasons = {}
    media = [r for r in rows if r["kind"] in (PHOTO_UP, DRIVE_UP, DRIVE_DOWN)]
    rows = [r for r in rows if r["kind"] not in (PHOTO_UP, DRIVE_UP, DRIVE_DOWN)]
    by_rn = {p["resourceName"]: p for p in people or []}     # 계획 때 받은 목록(없으면 처음 필요할 때 한 번 받는다)
    n = len(rows)
    label_add = {}                                          # 새 연락처의 라벨 — 라벨마다 한 번에(261120-71)
    handled = set()

    def _fail(e):
        why = _why(e)
        reasons[why] = reasons.get(why, 0) + 1
    # 일괄 만들기 — 새 연락처를 BATCH 명씩 한 요청으로(실패한 묶음은 아래에서 한 명씩)
    news = [r for r in rows if r["kind"] == NEW_GOOGLE]
    if news and callable(getattr(api, "batch_create", None)):
        for j in range(0, len(news), BATCH):
            chunk = news[j:j + BATCH]
            cards = [P.card_by_id(store, r["card_id"]) for r in chunk]
            try:
                made = api.batch_create([card_person(c, kakao=bool(r.get("kakao"))) for c, r in zip(cards, chunk)])
            except Exception:
                continue
            if len(made) != len(chunk):
                continue
            for c, r, pp in zip(cards, chunk, made):
                _kakao_keep(store, c["id"], bool(r.get("kakao")))
                for name in r.get("labels") or []:
                    label_add.setdefault(name, []).append(pp["resourceName"])
                _link_put(store, c["id"], pp["resourceName"], pp.get("etag") or "", labels=list(r.get("labels") or []))
                by_rn[pp["resourceName"]] = pp
                handled.add(id(r))
                done += 1
            store.con.commit()
    # 일괄 고치기 — 명함 값을 구글로(실패한 묶음은 아래에서 한 명씩)
    ups = [r for r in rows if r["kind"] == TO_GOOGLE]
    if ups and callable(getattr(api, "batch_update", None)):
        for j in range(0, len(ups), BATCH):
            chunk = ups[j:j + BATCH]
            body, masks = {}, {}
            for r in chunk:
                c = P.card_by_id(store, r["card_id"])
                body[r["rn"]] = card_person(c, r.get("etag") or "", kakao=bool(r.get("kakao")))
                masks[r["rn"]] = update_mask(c)
            got = {}
            try:
                from viewer.bizcard.gsync_api import UPDATE_FIELDS
                for mk in sorted(set(masks.values())):       # 추가 칸을 받은 적 없는 명함은 기본 칸만(§5.29 '추가 칸 처음')
                    part = {rn: b for rn, b in body.items() if masks[rn] == mk}
                    got.update(api.batch_update(part) if mk == UPDATE_FIELDS or not _takes_fields(api.batch_update)
                               else api.batch_update(part, fields=mk))
            except Exception:
                continue
            for r in chunk:
                pp = got.get(r["rn"])
                if pp is None:
                    continue
                _link_put(store, r["card_id"], r["rn"], pp.get("etag") or "")
                by_rn[r["rn"]] = pp
                handled.add(id(r))
                done += 1
            store.con.commit()
    gcache = {}                                             # 라벨 이름(열쇠) → contactGroups/… — 처음 필요할 때 한 번 받는다

    def group_of(name, make=True, remember=True):
        if not gcache:
            for g in api.list_groups():
                if g.get("groupType", "USER_CONTACT_GROUP") == "USER_CONTACT_GROUP":
                    gcache[P._tagkey(g.get("name"))] = g["resourceName"]
            gcache[""] = ""
        rn = gcache.get(P._tagkey(name))
        if not rn and make:
            rn = api.create_group(name)["resourceName"]
            gcache[P._tagkey(name)] = rn
        if rn and remember:                                  # 해시태그 라벨만 기억(탭 라벨은 meta gsync_tab_groups — 261128-31)
            used = dict(store.meta_get(META_LABEL_GROUPS, {}) or {})
            if used.get(name) != rn:
                used[name] = rn
                store.meta_set(META_LABEL_GROUPS, used)
        return rn
    for i, r in enumerate(rows):
        k = r["kind"]
        if id(r) in handled:
            if progress is not None:
                progress(i + 1, n)
            continue
        try:
            if k == NEW_CARD:
                p = r.get("person") or by_rn.get(r["rn"])
                if p is None:
                    p = _fetch(api, r["rn"], by_rn)
                v = person_values(p)
                cid = P._insert_contact(store, v, ["명함", TAG])
                kakao_set(store, [cid], v.get("kakao", False), set_at=KAKAO_FROM_GOOGLE)   # 구글 이름을 따름
                P._set_srcs(store, cid, [x for x in P._SCALARS if (v.get(x) or "").strip()], SRC)
                if r.get("tags_add"):                         # 고른 라벨만 해시태그로(§5.29 '라벨')
                    cc = P.card_by_id(store, cid)
                    P.update_card(store, cid, {"tags": list(dict.fromkeys(list(cc.get("tags") or []) + list(r["tags_add"])))}, commit=False)
                _link_put(store, cid, r["rn"], p.get("etag") or "", labels=list(r.get("tags_add") or []))
            elif k == NEW_GOOGLE:
                c = P.card_by_id(store, r["card_id"])
                p = api.create(card_person(c, kakao=bool(r.get("kakao"))))
                _kakao_keep(store, c["id"], bool(r.get("kakao")))
                for name in r.get("labels") or []:               # 새 연락처도 고른 해시태그의 라벨을 — 라벨마다 한 번에(§5.29 '라벨')
                    label_add.setdefault(name, []).append(p["resourceName"])
                by_rn[p["resourceName"]] = p
                _link_put(store, c["id"], p["resourceName"], p.get("etag") or "", labels=list(r.get("labels") or []))
            elif k == "unlink":                                  # '남김' — 짝만 풀림(261120-62)
                store.con.execute("DELETE FROM google_link WHERE card_id=?", (r["card_id"],))
                if r.get("was") in (GONE_CARD, MERGED_GOOGLE, GOOGLE_EXTRA) and r.get("rn"):   # 명함엔 없고 구글에만 둠 — 다시 '가져옴' 으로 내지 않음(261122-8)
                    go = list(store.meta_get(GOOGLE_ONLY_KEY, []) or [])
                    if r["rn"] not in go:
                        store.meta_set(GOOGLE_ONLY_KEY, go + [r["rn"]])
            elif k in (TO_CARD, GONE_VALUE):
                p = _fetch(api, r["rn"], by_rn)
                v = person_values(p)
                ch = {f: v[f] for f in r["fields"] if f in v}
                if "name" in ch or "company" in ch:           # 회사·이름이 바뀌면 자동 해시태그도(§5.5, 261120-53)
                    old = P.card_by_id(store, r["card_id"])
                    ch["tags"] = P.auto_retag(old.get("tags") or [], [old], ch.get("name", old.get("name")),
                                              ch.get("company", old.get("company")))[0]
                P.update_card(store, r["card_id"], ch, commit=False)
                P._set_srcs(store, r["card_id"], [f for f in r["fields"] if f in P._SCALARS], SRC)
                _link_put(store, r["card_id"], r["rn"], p.get("etag") or "")
            elif k == TO_GOOGLE:
                c = P.card_by_id(store, r["card_id"])
                p = _api_update(api, r["rn"], card_person(c, r.get("etag") or "", kakao=bool(r.get("kakao"))), c)
                _link_put(store, c["id"], r["rn"], p.get("etag") or "")
            elif k in (KAKAO_UP, KAKAO_FIX):
                c = P.card_by_id(store, r["card_id"])
                p = _fetch(api, r["rn"], by_rn)
                p2 = _api_update(api, r["rn"], card_person(c, p.get("etag") or "", kakao=bool(r.get("kakao"))), c)
                by_rn[r["rn"]] = p2
                _kakao_keep(store, c["id"], bool(r.get("kakao")))
                _link_put(store, c["id"], r["rn"], p2.get("etag") or "")
            elif k == KAKAO_DOWN:
                kakao_set(store, [r["card_id"]], bool(r.get("kakao")), set_at=KAKAO_FROM_GOOGLE)   # 구글 이름을 따름
            elif k == "link":
                _link_put(store, r["card_id"], r["rn"], r.get("etag") or "", labels=list(r.get("labels") or []))
            elif k == LABELS:                                    # 고른 해시태그 ↔ 구글 라벨(§5.29 '라벨', 261120-61)
                for name in r.get("add_g") or []:
                    api.modify_members(group_of(name), add=[r["rn"]])
                for name in r.get("rm_g") or []:
                    g = group_of(name, make=False)
                    if g:
                        api.modify_members(g, remove=[r["rn"]])
                if r.get("add_t") or r.get("rm_t"):
                    cc = P.card_by_id(store, r["card_id"])
                    gone = {P._tagkey(t) for t in r.get("rm_t") or []}
                    tags = [t for t in cc.get("tags") or [] if P._tagkey(t) not in gone] + list(r.get("add_t") or [])
                    P.update_card(store, r["card_id"], {"tags": list(dict.fromkeys(tags))}, commit=False)
                _link_put(store, r["card_id"], r["rn"], "", labels=list(r.get("labels") or []))
            elif k == LABEL_GONE:                                # 라벨만 지움 — 연락처는 그대로
                api.delete_group(r["rn"])
                used = dict(store.meta_get(META_LABEL_GROUPS, {}) or {})
                used.pop(r["name"], None)
                store.meta_set(META_LABEL_GROUPS, used)
            elif k == LINK_MOVE:                                 # 옛 메모 링크 → 웹사이트(261128-33) — 지금 명함으로 다시 셈
                from viewer.bizcard import history as H
                mv = link_moves(P.card_by_id(store, r["card_id"]), (links(store).get(r["card_id"]) or {}).get("drive") or {})
                if mv:
                    with H.source(store, "sync"):
                        P.update_card(store, r["card_id"], mv, commit=False)
                c2 = P.card_by_id(store, r["card_id"])
                p = _fetch(api, r["rn"], by_rn)
                p2 = _api_update(api, r["rn"], card_person(c2, p.get("etag") or "", kakao=r["card_id"] in blocked_ids(store)), c2)
                by_rn[r["rn"]] = p2
                _link_put(store, r["card_id"], r["rn"], p2.get("etag") or "")
            elif k == TAB_LABEL:                                 # 탭 ↔ 구글 라벨(§5.29 '탭 라벨', 261128-31)
                grn = r.get("rn") or group_of(r["name"], remember=False)
                if r.get("rename_g"):
                    api.rename_group(grn, r["rename_g"])
                if r.get("rename_t"):
                    P.fav_rename_group(store, r["gid"], r["rename_t"])
                if r.get("add_g"):
                    api.modify_members(grn, add=list(r["add_g"]))
                if r.get("rm_g"):
                    api.modify_members(grn, remove=list(r["rm_g"]))
                if r.get("add_t"):
                    P.fav_add(store, r["gid"], list(r["add_t"]))
                if r.get("rm_t"):
                    P.fav_remove(store, r["gid"], list(r["rm_t"]))
                touched = list(r.get("add_g") or []) + list(r.get("rm_g") or [])
                if touched:                                      # 라벨을 바꾸면 구글 고친 시각이 늦어진다 — 짝 기록도(라벨 줄과 같은 까닭)
                    now = time.time()
                    store.con.executemany("UPDATE google_link SET synced=? WHERE resource_name=?", [(now, x) for x in touched])
                tm = dict(store.meta_get(META_TAB_GROUPS, {}) or {})
                tm[str(r["gid"])] = {"rn": grn, "name": r.get("rename_t") or r["name"], "members": list(r.get("members") or [])}
                store.meta_set(META_TAB_GROUPS, tm)
            elif k in (TAB_GONE, TAB_G_GONE):                    # 지운 탭의 라벨 지움 · 구글에서 지운 라벨 — 탭 연결 끊음
                if k == TAB_GONE:
                    api.delete_group(r["rn"])                    # 라벨만 — 연락처는 그대로
                else:
                    off = [str(x) for x in (store.meta_get(TAB_OFF_KEY, []) or [])]
                    if str(r["gid"]) not in off:
                        store.meta_set(TAB_OFF_KEY, off + [str(r["gid"])])
                tm = dict(store.meta_get(META_TAB_GROUPS, {}) or {})
                tm.pop(str(r["gid"]), None)
                store.meta_set(META_TAB_GROUPS, tm)
            elif k == GONE_GOOGLE:
                delete_cards.append(r["card_id"])
                store.con.execute("DELETE FROM google_link WHERE card_id=?", (r["card_id"],))
            elif k in (GONE_CARD, MERGED_GOOGLE, GOOGLE_EXTRA):
                api.delete(r["rn"])
                store.con.execute("DELETE FROM google_link WHERE card_id=?", (r["card_id"],))
            elif k == PHOTO_GONE:                                # 구글 연락처 사진도 지움(§5.29 '사진', 261120-65)
                api.delete_photo(r["rn"])
                photo_gone_add(store, r["card_id"], False)
            elif k == PHOTO_DOWN:
                c = P.card_by_id(store, r["card_id"])
                pf = P.photo_front(c, folder)
                if not pf:
                    raise ValueError("no folder")
                import os
                import tempfile
                data = api.get_bytes(r["url"])
                fd, tmp = tempfile.mkstemp(suffix=".jpg")
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                try:
                    dst = P.next_photo_path(pf)
                    P.save_person_photo(tmp, dst)
                finally:
                    os.unlink(tmp)
                _link_put(store, r["card_id"], r["rn"], "", photo_sig="d:" + _sig(str(dst)))   # 받은 사진 — 다시 올리지 않게(261128-30)
            done += 1
        except Exception as e:                                # 값·토큰은 싣지 않는다 — 개수·까닭 갈래만
            failed += 1
            _fail(e)
        store.con.commit()
        if progress is not None:
            progress(i + 1, n)
    for name, rns in label_add.items():                      # 새 연락처 라벨 — 라벨마다 한 번에(1000명씩)
        try:
            g = group_of(name)
            for j in range(0, len(rns), 1000):
                api.modify_members(g, add=rns[j:j + 1000])
            # 라벨을 넣으면 구글 연락처의 고친 시각이 짝 기록보다 늦어져, 다음 싱크가 '구글이 나중에 고침' 으로 보았다(261122-8)
            # (261122-17: 종전 120초 여유는 뺐다 — 싱크 직후 명함에서 고친 것이 싱크보다 앞선 것으로 보여 방향이 뒤집혔다. 구글 서버 시각이
            #  조금 빠른 것은 방향 판정이 변경 기록으로 가린다 — `_card_at_sync`)
            now = time.time()
            store.con.executemany("UPDATE google_link SET synced=? WHERE resource_name=?", [(now, rn) for rn in rns])
        except Exception as e:
            failed += 1
            _fail(e)
    add_label_tags(store, [n for r in rows for n in (r.get("tags_add") or []) + (r.get("add_t") or [])])   # 가져온 라벨도 목록에
    queued = enqueue_media(store, media)
    store.con.commit()
    return {"done": done, "failed": failed, "delete_cards": delete_cards, "reasons": reasons, "queued": queued}


def enqueue_media(store, rows) -> int:
    """사진·드라이브 줄을 대기열에 — 같은 줄(갈래·명함·면)은 한 번만. 반환 = 새로 넣은 수(§5.29 '단계')."""
    q = list(store.meta_get(QUEUE_KEY, []) or [])
    have = {_fail_key(x) for x in q}
    n = 0
    for r in rows:
        key = _fail_key(r)
        if key in have:
            continue
        have.add(key)
        q.append({"kind": r["kind"], "card_id": r["card_id"], "rn": r.get("rn") or "", "side": r.get("side") or "",
                  "path": r.get("path") or "", "name": r.get("name") or "", "tries": 0,
                  **({"file_id": r["file_id"], "ver": r.get("ver") or ""} if r.get("file_id") else {})})   # 드라이브 받기(261128-32)
        n += 1
    store.meta_set(QUEUE_KEY, q)
    return n


def media_left(store) -> int:
    return len(store.meta_get(QUEUE_KEY, []) or [])


def _md5(path) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except OSError:
        return ""


def _folder_listing(api, folder_id) -> dict:
    """드라이브 폴더 파일을 이름(소문자)으로 — 읽을 수 없으면(옛 가짜 api·권한) 빈 것(그러면 종전처럼 새로 올림)."""
    fn = getattr(api, "list_folder", None)
    out = {}
    if fn is None:
        return out
    try:
        for f in fn(folder_id) or []:
            out.setdefault(str(f.get("name") or "").lower(), []).append(f)
    except Exception as e:                                   # noqa: BLE001 — 못 읽어도 올리기는 한다
        _log.warning("[bizcard] drive list failed: %s", _why(e))   # 값 없이 갈래만(명함 SOT §2.1 의 7, 261201-32)
    return out


def _reuse(listing: dict, name: str, path: str, taken=()):
    """같은 이름의 드라이브 파일 — 반환 (파일 id, 내용이 같음). 내용(md5)이 같은 것을 먼저, 없으면 이름만 같은 첫 파일(내용만 바꿈),
    같은 이름이 없으면 ('', False) = 새로 올림(§5.29 '드라이브', 261122-6)."""
    cands = [f for f in listing.get(name.lower()) or [] if f.get("id") not in taken]   # 다른 면이 쓰는 파일은 빼고
    if not cands:
        return "", False
    md5 = _md5(path)
    for f in cands:
        if md5 and f.get("md5Checksum") == md5:
            return f["id"], True
    return cands[0]["id"], False


def _photo_bytes(path) -> bytes:
    """연락처 사진 — 얼굴 정사각으로 잘라(261128-30) 긴 변 PHOTO_MAX_PX 로 줄인 JPG 바이트(구글이 어차피 작게 보관, 261120-71)."""
    from PIL import Image, ImageOps
    import io
    with Image.open(path) as im:
        im = _face_square(ImageOps.exif_transpose(im).convert("RGB"))
        im.thumbnail((PHOTO_MAX_PX, PHOTO_MAX_PX))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=DRIVE_QUALITY)
    return buf.getvalue()


def run_media(store, api, folder: str = "", drive_folder: str = DRIVE_FOLDER_DEFAULT, progress=None, should_stop=None) -> dict:
    """2단계 — 대기열의 사진·드라이브를 **한 사람씩** 올린다(배경 일꾼, §5.29 '단계', 261120-71). 사람마다 연락처 사진·드라이브
    파일을 올리고 링크는 한 번에(누리집·메모). 한 사람이 끝날 때마다 대기열을 줄여 저장 — 끊겨도 다음에 이어서.
    should_stop() 이 참이면 그 사람 뒤에 멈춘다. 드라이브 저장 공간 부족이면 멈춘다(대기열 그대로). 다른 까닭으로
    MEDIA_TRIES 번 실패한 줄은 대기열에서 빼 FAILED_KEY('지난번 못 올림'). 반환 {'done', 'failed', 'reasons', 'left', 'stopped'}."""
    import os
    from viewer.bizcard import history as H
    from viewer.bizcard.gsync_api import drive_link
    init(store)
    done = failed = 0
    reasons = {}
    total = media_left(store)
    by_rn, folder_id, stopped = {}, "", ""
    listing = None                                           # 드라이브 폴더 파일 {이름 소문자: [{id, md5Checksum}]} — 처음 필요할 때 한 번
    claimed = set()                                          # 이번에 쓴 파일 id — 이름이 같은 다른 면(앞면·인물 사진)이 가져가지 않게
    fails = set(store.meta_get(FAILED_KEY, []) or [])
    count = 0
    seen_fail, details, held_new = set(), {}, set()
    while True:
        q = list(store.meta_get(QUEUE_KEY, []) or [])
        if not q:
            break
        if should_stop is not None and should_stop():
            stopped = "stop"
            break
        cid = q[0]["card_id"]
        mine = [x for x in q if x["card_id"] == cid]
        lk = links(store).get(cid) or {}
        rn = lk.get("rn") or ""
        c = P.card_by_id(store, cid)
        if not rn or c is None or any(x.get("rn") and x["rn"] != rn for x in mine):   # 새 연락처를 못 만들었거나 짝이 바뀜 — 뺀다(다음 싱크에 다시 제안)
            store.meta_set(QUEUE_KEY, [x for x in q if x["card_id"] != cid])
            count += len(mine)
            continue
        dr = dict(lk.get("drive") or {})
        ok, bad, quota, bad_why = [], [], False, []
        etag = ""
        ch = {}
        for it in mine:
            try:
                if it["kind"] == DRIVE_DOWN:                          # 다른 PC 가 올린 인물 사진 받기(261128-32)
                    _drive_down(api, c, folder, it, dr)
                    ok.append(it)
                    continue
                if not it["path"] or not os.path.exists(it["path"]):
                    ok.append(it)                                     # 그 사이 파일이 없어졌다 — 올릴 것 없음
                    continue
                if it["kind"] == PHOTO_UP:
                    res = api.update_photo(rn, _photo_bytes(it["path"])) or {}
                    etag = ((res.get("person") or {}).get("etag")) or etag
                    _link_put(store, cid, rn, "", photo_sig=_psig(it["path"]))   # 얼굴 잘라 올린 판(261128-30)
                else:
                    if not folder_id:
                        folder_id = api.ensure_folder(drive_folder or DRIVE_FOLDER_DEFAULT)
                    tmp = _shrunk(it["path"])
                    ver = _md5(tmp)[:12]                              # 내용 지문 — 인물 사진 링크 끝 ?v=(261128-32)
                    try:
                        name = os.path.splitext(os.path.basename(it["path"]))[0] + ".jpg"
                        fid = (dr.get(it["side"]) or {}).get("id", "")
                        if not fid:                                   # 올린 기록 없음 — 폴더에 같은 파일이 있으면 그것을(261122-6)
                            if listing is None:
                                listing = _folder_listing(api, folder_id)
                            taken = claimed | {(v or {}).get("id") for v in dr.values()}
                            fid, same = _reuse(listing, name, tmp, taken)
                        else:
                            same = False
                        if not same:
                            fid = api.upload(tmp, name, folder_id, fid)
                            if listing is not None:
                                listing.setdefault(name.lower(), []).insert(0, {"id": fid, "md5Checksum": _md5(tmp)})
                        claimed.add(fid)
                    finally:
                        os.unlink(tmp)
                    dr[it["side"]] = {"id": fid, "sig": _sig(it["path"]), "v": ver}
                    # 앞면·뒷면·인물 사진 모두 웹사이트 칸에 면마다 한 줄, 이름표는 면에서(261128-33 — 종전 뒷면·사진은 메모 끝 줄)
                    urls = ch.get("urls", list(c.get("urls") or []))
                    cur = ch.get("memo", c.get("memo") or "")
                    side = it["side"]
                    if side.startswith("photo"):
                        side = "photo%d" % _photo_line_no(photo_links(urls, cur), int(side[5:]), fid, dr)
                    link = side_link(fid, side, ver)
                    new_urls = [u for u in urls if (parse_drive_url(u) or ("",))[0] != fid] + [link]
                    if new_urls != list(c.get("urls") or []):
                        ch["urls"] = new_urls
                    lines = cur.splitlines()                          # 같은 파일의 옛 메모 줄은 뺀다
                    kept = [ln for ln in lines if not (_is_link_line(ln) and fid in ln)]
                    if len(kept) != len(lines):
                        ch["memo"] = "\n".join(kept).strip("\n")
                ok.append(it)
            except Exception as e:
                why = _why(e)
                if _fail_key(it) not in seen_fail:            # 한 번의 실행에서 같은 줄을 다시 해도 한 번만 센다(2명 = 2건, 261129-29)
                    seen_fail.add(_fail_key(it))
                    reasons[why] = reasons.get(why, 0) + 1
                    failed += 1
                    det = _detail(e)
                    details[det] = details.get(det, 0) + 1
                bad_why.append((it, why, _detail(e)))
                if it["kind"] == DRIVE_UP and why == "quota":
                    quota = True
                    break
                bad.append(it)
        if ch:                                                        # 링크는 사람마다 한 번(261120-71)
            try:
                with H.source(store, "sync"):
                    P.update_card(store, cid, ch, commit=False)
                c2 = P.card_by_id(store, cid)
                if not etag:
                    etag = (_fetch(api, rn, by_rn) or {}).get("etag") or ""
                p2 = _api_update(api, rn, card_person(c2, etag, kakao=cid in blocked_ids(store)), c2)
                by_rn[rn] = p2
            except Exception as e:
                why = _why(e)
                reasons[why] = reasons.get(why, 0) + 1
                failed += 1
                det = _detail(e)                              # 링크 넣기 실패도 '자세히' 에(261129-33)
                details[det] = details.get(det, 0) + 1
        _link_put(store, cid, rn, "", drive=dr)
        done += len(ok)
        drop = {_fail_key(x) for x in ok}
        lw = dict(store.meta_get(MEDIA_WHY_KEY, {}) or {})
        le = dict(store.meta_get(MEDIA_ERR_KEY, {}) or {})
        hd = dict(store.meta_get(HOLD_KEY, {}) or {})
        for x in ok:
            lw.pop(_fail_key(x), None)
            le.pop(_fail_key(x), None)
            hd.pop(_fail_key(x), None)                            # 올렸다 — 보류 풂
        for x, w, d in bad_why:
            lw[_fail_key(x)] = w
            le[_fail_key(x)] = d
        store.meta_set(MEDIA_WHY_KEY, lw)
        store.meta_set(MEDIA_ERR_KEY, le)
        nq = []
        for x in list(store.meta_get(QUEUE_KEY, []) or []):
            key = _fail_key(x)
            if key in drop:
                fails.discard(key)
                continue
            if any(_fail_key(b) == key for b in bad):
                x = dict(x, tries=int(x.get("tries") or 0) + 1)
                if x["tries"] >= MEDIA_TRIES:                         # 세 번 — 대기열에서 빼 '지난번 못 올림'
                    fails.add(key)
                    if x.get("path") and os.path.exists(x["path"]):   # 같은 그림 — 자동 보류(261129-29 사용자 결정 '자동 보류')
                        hd[key] = _sig(x["path"])
                        held_new.add(x["card_id"])
                    continue
            nq.append(x)
        if bad and not quota and all(_fail_key(x) in {_fail_key(b) for b in bad} for x in nq if x["card_id"] == cid):
            nq = [x for x in nq if x["card_id"] != cid] + [x for x in nq if x["card_id"] == cid]   # 실패한 사람은 뒤로(다음 사람부터)
        store.meta_set(QUEUE_KEY, nq)
        store.meta_set(FAILED_KEY, sorted(fails))
        store.meta_set(HOLD_KEY, hd)
        store.con.commit()
        count += len(mine)
        if progress is not None:
            progress(min(count, total), total)
        if quota:
            stopped = "quota"
            break
        if bad and all(x["card_id"] == cid for x in nq) and nq:
            break                                                     # 남은 것이 이 사람의 실패뿐 — 이번엔 여기까지
    return {"done": done, "failed": failed, "reasons": reasons, "details": details, "held": len(held_new), "left": media_left(store), "stopped": stopped}


def photo_keep(store, card_id: int, path: str) -> None:
    """미리보기 '이대로 둠(다시 묻지 않음)' — 이 인물 사진으로는 연락처 사진을 다시 올리자고 하지 않는다(사진이 바뀌면 다시, 261129-27).
    지문 `k:<내용 지문>` 을 짝 기록에, 지난 실패 기록에서 걷는다."""
    lk = links(store).get(card_id) or {}
    if not lk.get("rn"):
        return
    _link_put(store, card_id, lk["rn"], "", photo_sig=PHOTO_KEEP + _sig(path), synced=lk.get("synced") or 0.0)
    key = "%s|%s|" % (PHOTO_UP, card_id)
    store.meta_set(FAILED_KEY, [k for k in (store.meta_get(FAILED_KEY, []) or []) if k != key])
    for mk in (MEDIA_WHY_KEY, MEDIA_ERR_KEY, HOLD_KEY):
        d = dict(store.meta_get(mk, {}) or {})
        d.pop(key, None)
        store.meta_set(mk, d)
    store.con.commit()


def _photo_line_no(links: list, n: int, fid: str, dr: dict) -> int:
    """'인물 사진 n' 번호 — 그 번호가 다른 PC 가 올린 다른 파일이면 겹치지 않게 빈 번호로(261128-32). links = photo_links(...)."""
    lines = {no: f for no, f, _v in links}
    mine = {v.get("id") for k, v in dr.items() if isinstance(v, dict) and not str(k).startswith("dl:")}
    if n not in lines or lines[n] == fid or lines[n] in mine:
        return n
    for no, f in sorted(lines.items()):
        if f == fid:
            return no
    return max(lines) + 1


def _drive_down(api, c, folder, it, dr) -> str:
    """드라이브 인물 사진 하나 받기 — 이 PC 사진(줄인 꼴 md5)과 같으면 기록만, 다르면 새 인물 사진으로 더함(옛 것은 그대로).
    짝 기록 dr 에 'dl:<id>' = {id, sig}. 반환 = 이 PC 의 그 사진 경로(§5.29 '드라이브 사진 받기', 261128-32)."""
    import os
    import tempfile
    pf = P.photo_front(c, folder)
    if not pf:
        raise ValueError("no folder")
    data = api.download(it["file_id"])
    md = hashlib.md5(data).hexdigest()
    path = next((x for x in P.person_photos(pf) if _shrunk_md5(x) == md), "")
    if not path:
        fd, tmp = tempfile.mkstemp(suffix=".jpg")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            path = str(P.next_photo_path(pf))
            P.save_person_photo(tmp, path)
        finally:
            os.unlink(tmp)
    dr["dl:" + it["file_id"]] = {"id": it["file_id"], "sig": _sig(path), "v": it.get("ver") or ""}
    return path


def _fetch(api, rn: str, cache: dict) -> dict:
    if rn not in cache:
        for p in api.list_people():
            cache[p["resourceName"]] = p
    return cache[rn]
