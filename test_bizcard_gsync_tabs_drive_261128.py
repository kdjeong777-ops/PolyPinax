# -*- coding: utf-8 -*-
"""구글 싱크 — 얼굴 잘라 연락처 사진·탭 ↔ 구글 라벨·다른 PC 드라이브 인물 사진 받기
(구글 싱크 SOT §5.29 '사진'·'탭 라벨'·'드라이브 사진 받기', 261128-30·-31·-32).
가짜 구글(메모리 안 People·Drive)·가짜 명함(010-0000-…)만 — 실제 구글에 붙지 않는다(명함 SOT §2.1 의 7).

A 연락처 사진은 정사각으로 잘라 올림(얼굴이 있으면 얼굴 상자 + 여백, 없으면 중요 부분) · 자르지 않고 올렸던 짝은 '얼굴 잘라 다시' 한 번,
  올린 뒤·구글에서 받은 사진('d:')은 다시 내지 않음
B 탭 ↔ 라벨 양방향 — 처음 라벨 만들고 구성원 올림 · 구글에서 넣고 뺀 것이 탭으로 · 탭 이름 바꾸면 라벨 이름 · 구글에서 라벨 이름 바꾸면 탭 이름 ·
  할 일 탭도 · 탭 지우면 '라벨 지움'(처음 체크) · 구글에서 라벨 지우면 탭은 남고 연결만 끊음 · 탭 이름은 해시태그 라벨로 오가지 않음
C 다른 PC 가 드라이브에 올린 인물 사진 — 이 PC 미리보기에 '드라이브에서 받기'(처음 체크) → 배경에서 받아 인물 사진이 생김 → 다시 싱크하면 받기·올리기 없음 ·
  다른 PC 가 같은 파일을 바꿔 올리면(?v=) 다시 받기 · 이 PC 사본도 바뀌었으면 충돌(처음 꺼짐)
"""
import os, sys, tempfile, copy, itertools, time, io, hashlib
from datetime import datetime, timezone
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication
from pathlib import Path
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_gtabs_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_gtabs_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
from viewer.bizcard import people as P, store as S, gsync as G, face_thumb as FT
FT._no_detector = True                              # 윈도우 얼굴 찾기는 쓰지 않는다(검사는 가짜 얼굴 상자로)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


class FakeApi:
    """People(사람·라벨·사진) + Drive(폴더 하나) — 메모리 안."""

    def __init__(self):
        self.people, self.groups, self.files, self.photos = {}, {}, {}, {}
        self.n = itertools.count(100)

    def _touch(self, rn):
        self.people[rn]["metadata"] = {"sources": [{"type": "CONTACT", "updateTime": iso(time.time())}]}
        self.people[rn]["etag"] = "e%d" % next(self.n)

    def list_people(self):
        return [copy.deepcopy(p) for p in self.people.values()]

    def _make(self, p):
        rn = "people/n%d" % next(self.n)
        self.people[rn] = dict(copy.deepcopy({k: v for k, v in p.items() if k != "etag"}), resourceName=rn)
        self._touch(rn)
        return copy.deepcopy(self.people[rn])

    def create(self, p):
        return self._make(p)

    def batch_create(self, persons):
        return [self._make(p) for p in persons]

    def update(self, rn, p):
        self.people[rn].update({k: copy.deepcopy(v) for k, v in p.items() if k != "etag"})
        self._touch(rn)
        return copy.deepcopy(self.people[rn])

    def batch_update(self, persons):
        return {rn: self.update(rn, p) for rn, p in persons.items()}

    def delete(self, rn):
        self.people.pop(rn, None)

    def update_photo(self, rn, jpeg):
        self.photos[rn] = jpeg
        self.people[rn]["photos"] = [{"url": "https://example.com/%s.jpg" % rn.replace("/", "_"),
                                      "metadata": {"source": {"type": "CONTACT", "id": "x"}}}]
        self._touch(rn)
        return {"person": copy.deepcopy(self.people[rn])}

    # 라벨
    def list_groups(self):
        return [{"resourceName": g, "name": n, "groupType": "USER_CONTACT_GROUP"} for g, n in self.groups.items()] + \
               [{"resourceName": "contactGroups/myContacts", "name": "myContacts", "groupType": "SYSTEM_CONTACT_GROUP"}]

    def create_group(self, name):
        g = "contactGroups/g%d" % next(self.n)
        self.groups[g] = name
        return {"resourceName": g, "name": name}

    def rename_group(self, g, name):
        self.groups[g] = name
        return {"resourceName": g, "name": name}

    def delete_group(self, g):
        self.groups.pop(g, None)
        for p in self.people.values():
            p["memberships"] = [m for m in p.get("memberships") or []
                                if m["contactGroupMembership"]["contactGroupResourceName"] != g]

    def modify_members(self, g, add=(), remove=()):
        for rn in add:
            ms = self.people[rn].setdefault("memberships", [])
            if not any(m["contactGroupMembership"]["contactGroupResourceName"] == g for m in ms):
                ms.append({"contactGroupMembership": {"contactGroupResourceName": g}})
        for rn in remove:
            self.people[rn]["memberships"] = [m for m in self.people[rn].get("memberships") or []
                                              if m["contactGroupMembership"]["contactGroupResourceName"] != g]
        return {}

    def members(self, g):
        return {rn for rn, p in self.people.items()
                if any(m["contactGroupMembership"]["contactGroupResourceName"] == g for m in p.get("memberships") or [])}

    # 드라이브
    def ensure_folder(self, name):
        return "fold"

    def list_folder(self, fid):
        return [{"id": k, "name": v[0], "md5Checksum": hashlib.md5(v[1]).hexdigest()} for k, v in self.files.items()]

    def upload(self, path, name, folder_id, file_id=""):
        fid = file_id or "f%d" % next(self.n)
        self.files[fid] = (name, Path(path).read_bytes())
        return fid

    def download(self, fid):
        return self.files[fid][1]


def store(name):
    st = S.BizcardStore(TMP / "local" / name)
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    P.src_init(st)
    return st


def plan(st, api, folder="", **kw):
    return G.plan(st, api.list_people(), folder, groups=api.list_groups(), **kw)


def apply_rows(st, api, rows, folder="", pick=None):
    out = [r for r in rows if (pick(r) if pick else G.row_default(r))]
    out += [dict(r, kind="unlink", was=r["kind"]) for r in rows if not G.row_default(r) and r["kind"] in G.UNLINK_IF_KEPT]
    order = {k: n for n, k in enumerate(G.KINDS + ("link", "unlink"))}
    res = G.apply(st, api, sorted(out, key=lambda r: order.get(r["kind"], 99)), folder, people=api.list_people())
    G.run_media(st, api, folder)
    return res


def kinds(rows, *ks):
    return [r for r in rows if r["kind"] in ks]


def img(path, color, size=(1200, 800), mark=None):
    im = Image.new("RGB", size, color)
    if mark:
        for x in range(mark[0], mark[0] + 80):
            for y in range(mark[1], mark[1] + 80):
                im.putpixel((x, y), (0, 0, 0))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    im.save(path, "JPEG", quality=92)
    return str(path)


try:
    print("=== A 얼굴 잘라 연락처 사진 ===")
    src = img(TMP / "wide.jpg", (230, 230, 230), mark=(560, 300))
    with Image.open(io.BytesIO(G._photo_bytes(src))) as im:
        chk(im.width == im.height, "A 얼굴을 못 찾으면 중요 부분 정사각(전체 3:2 가 아님)", str(im.size))
    real_faces = FT.faces
    FT.faces = lambda im: [(560, 260, 100, 120)]
    try:
        with Image.open(io.BytesIO(G._photo_bytes(src))) as im:
            chk(im.width == im.height and 190 <= im.width <= 215, "A 얼굴 상자(긴 변 × 1.7) 정사각으로 잘라 원본 해상도", str(im.size))
    finally:
        FT.faces = real_faces
    st = store("a.db")
    a = P._insert_contact(st, {"name": "가짜갑", "phones": [("cell", "010-0000-1111")]}, ["명함"])
    st.con.commit()
    api = FakeApi()
    apply_rows(st, api, plan(st, api, card_first=True))
    rn = G.links(st)[a]["rn"]
    api.update_photo(rn, b"old")                                         # 구글엔 이 PC 사진이 자르지 않은 채
    G._link_put(st, a, rn, "", photo_sig=G._sig(src))
    st.con.commit()
    real_first = G.first_photo
    G.first_photo = lambda c, folder: src
    try:
        up = kinds(plan(st, api, photos=True), G.PHOTO_UP)
        chk(len(up) == 1 and up[0].get("recrop") and G.row_default(up[0]), "A 자르지 않고 올렸던 짝 — '얼굴 잘라 다시'(처음 체크)", str(up))
        apply_rows(st, api, up)
        chk(G.links(st)[a]["photo_sig"].startswith("c%d:" % G.PHOTO_CROP_VER), "A 올린 뒤 지문에 자르는 판", G.links(st)[a]["photo_sig"])
        chk(not kinds(plan(st, api, photos=True), G.PHOTO_UP), "A 다시 싱크하면 올림 없음")
        G._link_put(st, a, rn, "", photo_sig="d:" + G._sig(src))
        st.con.commit()
        chk(not kinds(plan(st, api, photos=True), G.PHOTO_UP), "A 구글에서 받은 사진('d:')은 다시 올리지 않음")
    finally:
        G.first_photo = real_first
    st.con.close()

    print("\n=== B 탭 ↔ 구글 라벨 ===")
    st = store("b.db")
    ids = [P._insert_contact(st, {"name": n, "phones": [("cell", "010-0000-%04d" % (2000 + i))]}, ["명함", "단골"])
           for i, n in enumerate(("가짜을", "가짜병", "가짜정"))]
    st.con.commit()
    P.fav_init(st, "즐겨찾기")
    gid = P.fav_groups(st)[0][0]
    P.fav_add(st, gid, ids[:2])
    st.meta_set(G.OPT_LABELS, ["즐겨찾기", "단골"])                      # 탭과 같은 이름 해시태그를 라벨로 고름 — 탭이 이긴다
    api = FakeApi()
    apply_rows(st, api, G.plan(st, api.list_people(), "", card_first=True))   # 사람 먼저 올림(라벨 없이)
    rns = [G.links(st)[i]["rn"] for i in ids]
    rows = plan(st, api)
    tl = kinds(rows, G.TAB_LABEL)
    chk(len(tl) == 1 and tl[0]["create"] and sorted(tl[0]["add_g"]) == sorted(rns[:2]) and G.row_default(tl[0]),
        "B 처음 — 라벨 만들고 탭 구성원을 올림(처음 체크)", str(tl))
    chk(not any("즐겨찾기" in (r.get("add_g") or []) for r in kinds(rows, G.LABELS)), "B 탭 이름은 해시태그 라벨로 오가지 않음",
        str(kinds(rows, G.LABELS)))
    apply_rows(st, api, rows)
    g = next((k for k, v in api.groups.items() if v == "즐겨찾기"), None)
    chk(g and api.members(g) == set(rns[:2]), "B 구글 라벨 '즐겨찾기' 에 둘", str(api.groups))
    chk(not kinds(plan(st, api), G.TAB_LABEL), "B 다시 싱크하면 탭 줄 없음")
    api.modify_members(g, add=[rns[2]], remove=[rns[1]])                 # 구글(폰)에서 넣고 뺌
    tl = kinds(plan(st, api), G.TAB_LABEL)
    chk(len(tl) == 1 and tl[0]["add_t"] == [ids[2]] and tl[0]["rm_t"] == [ids[1]] and not tl[0]["add_g"], "B 구글에서 넣고 뺀 것이 탭으로", str(tl))
    apply_rows(st, api, tl)
    chk({c["id"] for c in P.fav_members(st, gid)} == {ids[0], ids[2]}, "B 탭 구성원이 구글대로")
    P.fav_rename_group(st, gid, "가까운 사람")
    tl = kinds(plan(st, api), G.TAB_LABEL)
    chk(len(tl) == 1 and tl[0]["rename_g"] == "가까운 사람", "B 탭 이름 바꿈 → 구글 라벨 이름", str(tl))
    apply_rows(st, api, tl)
    chk(api.groups.get(g) == "가까운 사람", "B 구글 라벨 이름이 바뀜", str(api.groups))
    api.rename_group(g, "가까운 분")
    tl = kinds(plan(st, api), G.TAB_LABEL)
    chk(len(tl) == 1 and tl[0]["rename_t"] == "가까운 분", "B 구글에서 라벨 이름 바꿈 → 탭 이름", str(tl))
    apply_rows(st, api, tl)
    chk(dict(P.fav_groups(st)).get(gid) == "가까운 분", "B 탭 이름이 바뀜", str(P.fav_groups(st)))
    tid = P.todo_add(st, {"title": "가짜 할 일", "start": "2026-11-01", "end": "2026-12-31"}, [ids[1]], "…")
    tl = kinds(plan(st, api), G.TAB_LABEL)
    chk(any(r["gid"] == tid and r["create"] for r in tl), "B 할 일 탭도 라벨로", str(tl))
    apply_rows(st, api, tl)
    tg = next((k for k, v in api.groups.items() if v == "가짜 할 일"), None)
    chk(tg and api.members(tg) == {rns[1]}, "B 할 일 탭 라벨에 구성원")
    P.fav_delete_group(st, tid)
    gone = kinds(plan(st, api), G.TAB_GONE)
    chk(len(gone) == 1 and gone[0]["rn"] == tg and G.row_default(gone[0]), "B 탭을 지우면 '라벨 지움'(처음 체크)", str(gone))
    apply_rows(st, api, gone)
    chk(tg not in api.groups and all(rn in api.people for rn in rns), "B 구글 라벨만 지움(연락처는 그대로)")
    api.delete_group(g)                                                  # 구글에서 라벨을 지움
    gg = kinds(plan(st, api), G.TAB_G_GONE)
    chk(len(gg) == 1 and gg[0]["gid"] == gid, "B 구글에서 라벨 지워짐 — 탭 연결 끊음 줄", str(gg))
    apply_rows(st, api, gg)
    rows = plan(st, api)
    chk(gid in dict(P.fav_groups(st)) and not kinds(rows, G.TAB_LABEL, G.TAB_G_GONE), "B 탭은 남고 다시 라벨을 만들지 않음",
        str(kinds(rows, G.TAB_LABEL, G.TAB_G_GONE)))
    st.con.close()

    print("\n=== C 다른 PC 의 드라이브 인물 사진 받기 ===")
    F1, F2 = TMP / "cards1", TMP / "cards2"
    F1.mkdir()
    F2.mkdir()
    api = FakeApi()
    st1 = store("pc1.db")
    x1 = P._insert_contact(st1, {"name": "가짜무", "company": "가짜사", "phones": [("cell", "010-0000-3333")]}, ["명함"])
    st1.con.commit()
    pf1 = P.photo_front(P.card_by_id(st1, x1), str(F1))
    img(P.next_photo_path(pf1), (200, 30, 30), size=(600, 800))
    apply_rows(st1, api, G.plan(st1, api.list_people(), str(F1), drive=True, card_first=True), str(F1))
    rnx = G.links(st1)[x1]["rn"]
    gurls = api.people[rnx].get("urls") or []
    pl = G.photo_links([u["value"] for u in gurls])
    chk(len(pl) == 1 and pl[0][2], "D PC1 이 올린 인물 사진 링크(?s=photo1&v=)가 구글 웹사이트 칸에", str(gurls))
    chk([u.get("type") for u in gurls] == ["인물 사진 1"], "D 웹사이트 링크 이름표 '인물 사진 1'", str(gurls))
    chk(not G.memo_photo_links(G.person_values(api.people[rnx])["memo"]), "D 메모에는 링크 줄 없음")
    st2 = store("pc2.db")
    x2 = P._insert_contact(st2, {"name": "가짜무", "company": "가짜사", "phones": [("cell", "010-0000-3333")]}, ["명함"])
    st2.con.commit()
    pf2 = P.photo_front(P.card_by_id(st2, x2), str(F2))
    rows = G.plan(st2, api.list_people(), str(F2), drive=True)
    dd = kinds(rows, G.DRIVE_DOWN)
    chk(len(dd) == 1 and G.row_default(dd[0]) and not dd[0]["conflict"], "C PC2 미리보기에 '드라이브에서 받기'(처음 체크)", str(dd))
    apply_rows(st2, api, rows, str(F2))
    got = P.person_photos(pf2)
    chk(len(got) == 1, "C 받은 사진이 PC2 인물 사진으로", str(got))
    again = G.plan(st2, api.list_people(), str(F2), drive=True)
    chk(not kinds(again, G.DRIVE_DOWN, G.DRIVE_UP), "C 다시 싱크하면 받기·올리기 없음", str(kinds(again, G.DRIVE_DOWN, G.DRIVE_UP)))
    img(P.person_photos(pf1)[0], (30, 30, 200), size=(600, 800))         # PC1 이 사진을 바꿈 → 같은 파일 id 로 다시 올림
    apply_rows(st1, api, G.plan(st1, api.list_people(), str(F1), drive=True), str(F1))
    dd = kinds(G.plan(st2, api.list_people(), str(F2), drive=True), G.DRIVE_DOWN)
    chk(len(dd) == 1 and not dd[0]["conflict"], "C PC1 이 같은 파일을 바꿔 올리면 PC2 에 다시 받기", str(dd))
    img(got[0], (30, 200, 30), size=(600, 800))                         # PC2 사본도 바뀜 → 충돌
    dd = kinds(G.plan(st2, api.list_people(), str(F2), drive=True), G.DRIVE_DOWN)
    chk(len(dd) == 1 and dd[0]["conflict"] and not G.row_default(dd[0]), "C 두 PC 에서 바뀌면 충돌(처음 꺼짐)", str(dd))
    apply_rows(st2, api, dd, str(F2), pick=lambda r: True)
    chk(len(P.person_photos(pf2)) == 2, "C 충돌을 받으면 새 사진으로 더함(옛 것 그대로)", str(P.person_photos(pf2)))
    st1.con.close()
    st2.con.close()

    print("\n=== D2 옛 메모 링크 줄 → 웹사이트(이름표), 메모에서 뺌 ===")
    st = store("mv.db")
    old_memo = "가짜 메모 한 줄\n명함 뒷면: https://drive.google.com/file/d/FB/view\n인물 사진 1: https://drive.google.com/file/d/FP/view"
    y = P._insert_contact(st, {"name": "가짜기", "phones": [("cell", "010-0000-4444")], "memo": old_memo,
                               "urls": ["https://drive.google.com/file/d/FF/view", "https://example.com"]}, ["명함"])
    st.con.commit()
    api = FakeApi()
    apply_rows(st, api, G.plan(st, api.list_people(), "", card_first=True))
    rny = G.links(st)[y]["rn"]
    G._link_put(st, y, rny, "", drive={"front": {"id": "FF", "sig": "s0"}})
    st.con.commit()
    mv = kinds(G.plan(st, api.list_people(), "", drive=True), G.LINK_MOVE)
    chk(len(mv) == 1 and G.row_default(mv[0]) and mv[0]["fields"] == ["memo", "urls"], "D2 '메모의 사진 링크를 웹사이트로' 줄(처음 체크)", str(mv))
    apply_rows(st, api, mv)
    cy = P.card_by_id(st, y)
    chk(cy["memo"] == "가짜 메모 한 줄", "D2 명함 메모에서 링크 줄만 빠짐", repr(cy["memo"]))
    labels = {u["value"]: u.get("type") for u in api.people[rny].get("urls") or []}
    chk(sorted(t for t in labels.values() if t) == ["명함 뒷면", "명함 앞면", "인물 사진 1"] and labels.get("https://example.com") is None,
        "D2 구글 웹사이트 칸에 앞면·뒷면·인물 사진 이름표(다른 누리집은 그대로)", str(labels))
    chk(not kinds(G.plan(st, api.list_people(), "", drive=True), G.LINK_MOVE), "D2 다시 싱크하면 옮길 것 없음")
    st.con.close()

    print("\n=== E 시작 때 자동 싱크(261128-36) ===")
    st = store("auto.db")
    z = P._insert_contact(st, {"name": "가짜경", "phones": [("cell", "010-0000-5555")]}, ["명함"])
    w = P._insert_contact(st, {"name": "가짜신", "phones": [("cell", "010-0000-6666")], "company": "옛회사"}, ["명함"])
    st.con.commit()
    api = FakeApi()
    apply_rows(st, api, G.plan(st, api.list_people(), "", card_first=True))   # 둘 다 구글에
    rnw = G.links(st)[w]["rn"]
    P.update_card(st, z, {"company": "가짜새회사"})                         # 명함에서 고침 → 구글로 올릴 줄(확인할 것)
    api.update(rnw, {"organizations": [{"name": "가짜다른회사"}]})          # 구글에서 고침 → 명함 고침(바로)
    newp = api.create({"names": [{"unstructuredName": "가짜임"}], "phoneNumbers": [{"value": "+82 10-0000-7777", "type": "mobile"}]})
    st.con.commit()
    time.sleep(0.05)
    n_google = len(api.people)
    res = G.auto_sync(st, api, "")
    chk(res["done"] >= 2 and res["pending"] >= 1 and len(api.people) == n_google, "E 받는 것만 바로 적용·구글로 올리기는 확인할 것으로", str(res))
    chk(P.card_by_id(st, w)["company"] == "가짜다른회사", "E 구글에서 고친 값이 명함에")
    chk(any(c["name"] == "가짜임" for c in G.all_cards(st)), "E 구글에서 새로 생긴 사람을 가져옴")
    chk(G.person_values(api.people[G.links(st)[z]["rn"]]).get("company") != "가짜새회사", "E 명함에서 고친 값은 구글로 올리지 않음(확인 뒤)")

    class RaceApi(FakeApi):                                              # 계획과 적용 사이에 다른 PC 가 고침
        calls = -1000                                                    # 준비하는 동안은 끼어들지 않음

        def list_people(self):
            RaceApi.calls += 1
            if RaceApi.calls == 2:
                self.update(self.race_rn, {"organizations": [{"name": "가짜셋째회사"}]})
            return super().list_people()
    st2 = store("race.db")
    q = P._insert_contact(st2, {"name": "가짜유", "phones": [("cell", "010-0000-8888")], "company": "처음회사"}, ["명함"])
    st2.con.commit()
    rapi = RaceApi()
    apply_rows(st2, rapi, G.plan(st2, rapi.list_people(), "", card_first=True))
    rapi.race_rn = G.links(st2)[q]["rn"]
    time.sleep(0.05)
    rapi.update(rapi.race_rn, {"organizations": [{"name": "가짜둘째회사"}]})
    RaceApi.calls = 0
    res = G.auto_sync(st2, rapi, "")
    chk(res["skipped"] == 1 and P.card_by_id(st2, q)["company"] == "처음회사", "E 그 사이 구글이 바뀐 사람(etag)은 건너뜀", str(res))
    st2.con.close()

    print("\n=== E2 명함찾기 창 — 자동 싱크 실제 길(배경·창 없음) ===")
    from PyQt6.QtWidgets import QMessageBox
    boxes = []
    for nm in ("information", "warning", "critical", "question"):
        setattr(QMessageBox, "_orig_" + nm, getattr(QMessageBox, nm))  # G 에서 되돌린다
        setattr(QMessageBox, nm, staticmethod(lambda *a, **k: boxes.append(a) or QMessageBox.StandardButton.Ok))
    from viewer.bizcard import gsync_auth as A
    from viewer.widgets import bizcard_gsync_dialog as GD, bizcard_find_dialog as FD
    A.connected = lambda: True
    A.client = lambda s: ("fake-id", "")
    A.granted_drive = lambda: False
    FD.AUTO_SYNC_DELAY_MS = 10
    P.update_card(st, z, {"company": "가짜또회사"})
    st.con.commit()
    st.close()
    GD._api = lambda s: api
    fd = FD.BizcardFindDialog(None, db=TMP / "local" / "auto.db")
    fd.show()
    end = time.monotonic() + 15
    while time.monotonic() < end and getattr(fd, "auto_result", None) is None:
        app.processEvents()
        time.sleep(0.02)
    r = getattr(fd, "auto_result", None) or {}
    chk(r and not r.get("error") and fd.btn_sync_pending.isVisible() and "확인할 싱크" in fd.lbl_media.text() and not boxes,
        "E2 시작 뒤 배경 싱크 — 아래 줄에 '확인할 싱크' + [보기], 창 없음", "%s %s %s" % (r, fd.lbl_media.text(), boxes))
    fd.close()

    class DownApi:                                                       # 인터넷 없음
        def list_people(self):
            from viewer.bizcard.gsync_api import ApiError
            raise ApiError("offline", 0)
    GD._api = lambda s: DownApi()
    fd = FD.BizcardFindDialog(None, db=TMP / "local" / "auto.db")
    fd.show()
    end = time.monotonic() + 15
    while time.monotonic() < end and getattr(fd, "auto_result", None) is None:
        app.processEvents()
        time.sleep(0.02)
    r = getattr(fd, "auto_result", None) or {}
    chk(r.get("error") == "net" and "하지 못했습니다" in fd.lbl_media.text() and not fd.btn_sync_pending.isVisible() and not boxes,
        "E2 인터넷 없음 — 아래 줄 글만, 창 없음", "%s %s %s" % (r, fd.lbl_media.text(), boxes))
    fd.close()
    print("\n=== F 점검 고침(261128-37) ===")
    from viewer.bizcard.gsync_auth import AuthError

    class ExpiredApi:                                                    # 토큰 만료·철회 — 토큰 서버가 거절
        def list_people(self):
            raise AuthError("http 400")
    chk(G._why(AuthError("http 400")) == "auth" and G._why(AuthError("URLError")) == "net", "F3 토큰 거절은 권한, 닿지 못함은 연결 안 됨")
    GD._api = lambda s: ExpiredApi()
    fd = FD.BizcardFindDialog(None, db=TMP / "local" / "auto.db")
    fd.show()
    end = time.monotonic() + 15
    while time.monotonic() < end and getattr(fd, "auto_result", None) is None:
        app.processEvents()
        time.sleep(0.02)
    chk("구글 연결을 확인" in fd.lbl_media.text() and not boxes, "F3 토큰 만료면 '구글 연결을 확인'(연결 안 됨이 아님)", fd.lbl_media.text())
    fd.auto_busy = True
    chk(fd.open_gsync(exec_=False) is None and boxes, "F4 자동 싱크 중엔 손 싱크를 열지 않고 알림")
    boxes.clear()
    fd.auto_busy = False
    from PyQt6.QtWidgets import QDialog
    fd.gsync_dlg = QDialog(fd)
    fd.gsync_dlg.show()
    chk(fd.auto_sync() is False and not getattr(fd, "auto_busy", False), "F4 손 미리보기가 열려 있으면 자동 싱크 건너뜀")
    fd.gsync_dlg.close()
    fd.close()
    st5 = S.BizcardStore(TMP / "local" / "auto.db")
    api.update(G.links(st5)[w]["rn"], {"organizations": [{"name": "가짜넷째회사"}]})
    time.sleep(0.05)
    res = G.auto_sync(st5, api, "", skip_ids=lambda: {w})
    chk(P.card_by_id(st5, w)["company"] != "가짜넷째회사" and res["pending"] >= 1, "F5 고치는 중인 명함은 자동 적용하지 않고 확인할 것으로", str(res))
    st5.close()
    st7 = store("first.db")
    P._insert_contact(st7, {"name": "가짜첫", "phones": [("cell", "010-0000-9999")]}, ["명함"])
    st7.con.commit()
    api7 = FakeApi()
    api7.create({"names": [{"unstructuredName": "가짜구글만"}], "phoneNumbers": [{"value": "+82 10-0000-9998", "type": "mobile"}]})
    n7 = len(G.all_cards(st7))
    res = G.auto_sync(st7, api7, "")
    chk(res.get("first") and res["done"] == 0 and res["pending"] >= 2 and len(G.all_cards(st7)) == n7 and len(api7.people) == 1,
        "F7 첫 싱크 전(짝 기록 없음)이면 아무것도 적용하지 않고 확인할 것만", str(res))
    st7.close()

    print("\n=== G 1단계 뒤 알림은 비모달 — [확인] 없이 사진 단계 시작(261129-2) ===")
    st8 = store("stage.db")
    FG = TMP / "cards_g"
    FG.mkdir()
    g8 = P._insert_contact(st8, {"name": "가짜사진", "company": "가짜사", "phones": [("cell", "010-0000-1212")]}, ["명함"])
    st8.con.commit()
    img(P.next_photo_path(P.photo_front(P.card_by_id(st8, g8), str(FG))), (90, 90, 160), size=(400, 500))
    st8.meta_set(G.OPT_PHOTOS, True)
    st8.meta_set(G.OPT_AUTO, False)
    st8.close()
    settings_store.set_picture_prefs({"bizcard_folder": str(FG)})
    for nm in ("information", "warning", "critical", "question"):        # 정적 알림 함수는 진짜로 — 모달이면 아래 감시가 본다
        setattr(QMessageBox, nm, getattr(QMessageBox, "_orig_" + nm))
    from PyQt6.QtCore import QTimer
    api8 = FakeApi()
    GD._api = lambda s: api8
    seen = {"modal": 0, "started": None}
    real_start = FD.BizcardFindDialog.start_media

    def _spy(self_):
        if seen["started"] is None:
            seen["started"] = {"modal_open": app.activeModalWidget() is not None,
                               "notice": getattr(self_, "_gsync_notice", None) is not None}
        return real_start(self_)
    FD.BizcardFindDialog.start_media = _spy

    def _watch():                                                        # 모달 알림이 떠 있으면(고치기 전) 세고 닫는다
        w = app.activeModalWidget()
        if isinstance(w, QMessageBox):
            seen["modal"] += 1
            w.done(0)
    tm = QTimer()
    tm.timeout.connect(_watch)
    tm.start(150)
    fd = FD.BizcardFindDialog(None, db=TMP / "local" / "stage.db")
    fd.show()
    seen["started"] = None                                               # 창 열 때의 대기열 이어 올리기는 빼고
    dlg = fd.open_gsync(exec_=False)
    end = time.monotonic() + 15
    while time.monotonic() < end and not dlg.btn_apply.isEnabled():
        app.processEvents()
        time.sleep(0.02)
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import Qt as _Qt
    seen["started"] = None                                               # 창 열 때의 대기열 이어 올리기(타이머)는 빼고
    QTest.mouseClick(dlg.btn_apply, _Qt.MouseButton.LeftButton)          # 실제 [적용] 누름
    end = time.monotonic() + 15
    while time.monotonic() < end and (seen["started"] is None or dlg.result is None or fd.media_busy):
        app.processEvents()
        time.sleep(0.02)
    tm.stop()
    FD.BizcardFindDialog.start_media = real_start
    nb = getattr(fd, "_gsync_notice", None)
    chk(seen["started"] and not seen["started"]["modal_open"] and seen["modal"] == 0,
        "G [적용] 뒤 [확인] 을 누르지 않아도 사진 단계가 곧바로 시작(모달 알림 없음)", str(seen))
    boxes = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox) and w.isVisible()]
    # 261129-30(사용자 지시 '창이 2번 뜨는 것도 해결'): 사진 대기열이 있으면 1단계 알림 없이, 다 되면 알림 창 없이 명함찾기 아래 줄에 한 번
    chk(nb is None and not boxes and "구글 주소록 싱크 끝" in fd.lbl_media.text(), "G 다 되면 알림 창 없이 명함찾기 아래 줄에 결과 한 번",
        str((nb, [b.text() for b in boxes], fd.lbl_media.text())))
    st8 = S.BizcardStore(TMP / "local" / "stage.db")
    chk(api8.photos and not G.media_left(st8), "G 사진이 구글 연락처 사진으로 올라감(대기열 비움)", str((list(api8.photos), G.media_left(st8))))
    st8.close()
    if nb is not None:
        nb.close()
    fd.close()

    st0 = S.BizcardStore(TMP / "local" / "auto.db")
    st0.meta_set(G.OPT_AUTO, False)
    st0.close()
    GD._api = lambda s: api
    fd = FD.BizcardFindDialog(None, db=TMP / "local" / "auto.db")
    fd.show()
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    chk(getattr(fd, "auto_result", None) is None and not getattr(fd, "auto_busy", False), "E2 환경설정에서 끄면 자동 싱크 안 함")
    fd.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
