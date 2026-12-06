# -*- coding: utf-8 -*-
"""구글 싱크 — '인물 사진을 연락처 사진으로' 가 싱크할 때마다 되풀이되던 것 (구글 싱크 SOT §5.29 '사진'·'못 올렸을 때', 261129-27).
가짜 구글(메모리 안)·가짜 명함·임시 폴더만 — 실제 구글 계정에 붙지 않는다(§2.1 의 7).

A 구글이 올린 사진을 연락처 사진으로 돌려주지 않음(프로필 사진만) — 올린 뒤 다시 계획하면 할 일 0(종전엔 늘 다시 올림)
B 올리기가 거절됨 — 다시 계획하면 줄에 지난 실패 까닭(구글이 받지 않음), 까닭 '프로필 사진만'/'사진 없음'
C '이대로 둠' — 그 사진이 바뀌기 전엔 다시 묻지 않음, 사진이 바뀌면 다시
D 미리보기 줄 글에 까닭·지난 실패, 오른쪽 메뉴 '이대로 둠' 이 그 줄을 끔
"""
import os, sys, tempfile, copy, itertools
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication
from pathlib import Path
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_gphotoloop_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_gphotoloop_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
from viewer.bizcard import people as P, store as S, gsync as G
from viewer.bizcard.gsync_api import ApiError
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


PROFILE = {"url": "https://example.com/profile", "metadata": {"source": {"type": "PROFILE"}}}


class FakeApi:
    """B 는 거절(400), A 는 올려도 연락처 사진을 돌려주지 않음(프로필 사진만)."""
    def __init__(self):
        self.people, self.n = {}, itertools.count(100)
        self.uploads, self.reject = [], set()

    def list_people(self):
        return [copy.deepcopy(p) for p in self.people.values()]

    def create(self, p):
        rn = "people/n%d" % next(self.n)
        q = dict(copy.deepcopy(p), resourceName=rn, etag="e1", photos=[copy.deepcopy(PROFILE)],
                 metadata={"sources": [{"type": "CONTACT", "updateTime": "2020-01-01T00:00:00.000Z"}]})
        self.people[rn] = q
        return copy.deepcopy(q)

    def update(self, rn, p):
        self.people[rn].update({k: copy.deepcopy(v) for k, v in p.items() if k not in ("etag", "photos")})
        return copy.deepcopy(self.people[rn])

    def update_photo(self, rn, data):
        if any(n in str(self.people[rn].get("names")) for n in self.reject):
            raise ApiError("http 400", 400, "badRequest")
        self.uploads.append(rn)
        return {}                                          # 프로필 사진만 남는 연락처 흉내 — 연락처 사진을 돌려주지 않음

    def modify_members(self, *a, **k):
        return {}


def card_with_photo(st, name, cell, color="red"):
    fold = TMP / "cards" / "정리"
    fold.mkdir(parents=True, exist_ok=True)
    front = fold / ("%s_가짜사.jpg" % name)
    Image.new("RGB", (340, 200), "white").save(front)
    cid = st.upsert({"front": str(front), "back": "", "name": name, "company": "가짜사", "phones": [("cell", cell)]})
    pf = P.photo_front(P.card_by_id(st, cid), str(TMP / "cards"))
    src = TMP / ("%s_face.jpg" % name)
    Image.new("RGB", (120, 160), color).save(src)
    P.save_person_photo(str(src), P.next_photo_path(pf))
    return cid


def photo_rows(st, api):
    return [r for r in G.plan(st, api.list_people(), FOLDER, photos=True) if r["kind"] == G.PHOTO_UP]


def sync(st, api):
    rows = G.plan(st, api.list_people(), FOLDER, photos=True)
    G.apply(st, api, rows, FOLDER, people=api.list_people())
    res = G.run_media(st, api, FOLDER)
    for _ in range(G.MEDIA_TRIES):                          # 거절된 줄은 대기열에서 세 번까지 — 다음 싱크들 흉내
        if not G.media_left(st):
            break
        G.run_media(st, api, FOLDER)
    return res


try:
    st = S.BizcardStore(TMP / "local" / "bizcard.db")
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    api = FakeApi()
    FOLDER = str(TMP / "cards")
    a = card_with_photo(st, "가짜일", "010-0000-0001")
    b = card_with_photo(st, "가짜이", "010-0000-0002")
    st.con.commit()
    api.reject.add("가짜이")
    res = sync(st, api)                                    # 첫 싱크 — 새 연락처(프로필 사진만 있는 연락처로 돌아옴)와 사진
    chk(G.links(st)[a]["rn"] in api.uploads and res.get("failed", 0) >= 1, "A·B 가짜일은 올림, 가짜이는 거절됨", str(res))

    print("=== A·B 두 번째 싱크 ===")
    again = {r["card_id"]: r for r in photo_rows(st, api)}
    chk(b in again and again[b].get("why") == "profile", "B 까닭 — 구글엔 프로필 사진만", str({k: v.get("why") for k, v in again.items()}))
    chk(a not in again, "A 이미 올린 그 사진은 구글이 돌려주지 않아도 다시 올리자고 하지 않음(되풀이 없음)", str(list(again)))
    chk(b in again and again[b].get("last_why") == "other", "B 거절된 줄은 남고 지난 실패 까닭(구글이 받지 않음)", str(again.get(b)))

    print("\n=== C '이대로 둠' ===")
    G.photo_keep(st, b, again[b]["path"])
    chk(not photo_rows(st, api), "C 이대로 둠 — 다시 묻지 않음")
    pf = P.photo_front(P.card_by_id(st, b), FOLDER)
    Image.new("RGB", (120, 160), "blue").save(P.person_photos(pf)[0])    # 그 사람의 인물 사진이 바뀜
    chk([r["card_id"] for r in photo_rows(st, api)] == [b], "C 인물 사진이 바뀌면 다시 물음")

    print("\n=== D 미리보기 줄 글·오른쪽 메뉴 ===")
    from viewer.widgets import bizcard_gsync_dialog as GD
    st.meta_set(G.MEDIA_WHY_KEY, {"%s|%s|" % (G.PHOTO_UP, b): "auth"})
    st.con.commit()
    rows = G.plan(st, api.list_people(), FOLDER, photos=True)
    dlg = GD.GSyncDialog(None, db=TMP / "local" / "bizcard.db", folder=FOLDER, photos=True)
    dlg._planned(rows, api.list_people(), None)
    item = None
    for i in range(dlg.tree.topLevelItemCount()):
        top = dlg.tree.topLevelItem(i)
        for k in range(top.childCount()):
            if dlg.rows[top.child(k).data(0, 0x0100)]["kind"] == G.PHOTO_UP:
                item = top.child(k)
    txt = item.text(0) if item else ""
    chk("프로필 사진만" in txt and "지난번 실패: 권한 없음" in txt, "D 줄 글에 까닭·지난 실패", txt)
    i = item.data(0, 0x0100)
    chk(dlg.keep_photo(i) and item.checkState(0).value == 0 and item.isDisabled(), "D 오른쪽 메뉴 '이대로 둠' — 그 줄을 끔")
    chk(not photo_rows(st, api), "D 이대로 둔 뒤 다시 계획하면 묻지 않음")
    dlg.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
