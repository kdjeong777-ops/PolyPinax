# -*- coding: utf-8 -*-
"""구글 싱크 — 연락처 사진 올리기가 거듭 거절될 때 (구글 싱크 SOT §5.29 '못 올렸을 때', 261129-29).
가짜 구글(메모리 안)·가짜 명함·임시 폴더만 — 실제 구글 계정에 붙지 않는다(§2.1 의 7).

A 2명이 거절되면 '2건'(종전엔 한 번의 실행에서 세 번씩 다시 해 6건)·까닭 꼴(HTTP 400 · INVALID_ARGUMENT, 깨진 그림이면 예외 이름)
B 같은 그림이 세 번 거절되면 자동 보류 — 다음 미리보기에서 처음 꺼짐·'보류' 묶음, 자동 싱크의 확인할 수에서 뺌, 알림에 보류 n명
C 그림이 바뀌면 보류가 풀림, 다시 해 성공하면 보류·까닭 기록을 지움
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
QCoreApplication.setApplicationName("polypdf_bizcard_gphotohold_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_gphotohold_"))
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


class FakeApi:
    def __init__(self):
        self.people, self.n = {}, itertools.count(100)
        self.reject = set()

    def list_people(self):
        return [copy.deepcopy(p) for p in self.people.values()]

    def list_groups(self):
        return []

    def create(self, p):
        rn = "people/n%d" % next(self.n)
        q = dict(copy.deepcopy(p), resourceName=rn, etag="e1",
                 metadata={"sources": [{"type": "CONTACT", "updateTime": "2020-01-01T00:00:00.000Z"}]})
        self.people[rn] = q
        return copy.deepcopy(q)

    def update(self, rn, p):
        self.people[rn].update({k: copy.deepcopy(v) for k, v in p.items() if k != "etag"})
        return copy.deepcopy(self.people[rn])

    def update_photo(self, rn, data):
        if any(n in str(self.people[rn].get("names")) for n in self.reject):
            raise ApiError("http 400", 400, "INVALID_ARGUMENT")
        self.people[rn]["photos"] = [{"url": "https://example.com/p/%s" % rn.split("/")[-1],
                                      "metadata": {"source": {"type": "CONTACT"}}}]
        return {}

    def modify_members(self, *a, **k):
        return {}


def card_with_photo(st, name, cell, broken=False):
    fold = TMP / "cards" / "정리"
    fold.mkdir(parents=True, exist_ok=True)
    front = fold / ("%s_가짜사.jpg" % name)
    Image.new("RGB", (340, 200), "white").save(front)
    cid = st.upsert({"front": str(front), "back": "", "name": name, "company": "가짜사", "phones": [("cell", cell)]})
    pf = P.photo_front(P.card_by_id(st, cid), str(TMP / "cards"))
    src = TMP / ("%s_face.jpg" % name)
    Image.new("RGB", (120, 160), "red").save(src)
    dst = P.next_photo_path(pf)
    P.save_person_photo(str(src), dst)
    if broken:
        Path(dst).write_bytes(b"not a picture")                  # 읽을 수 없는 그림(받지 않는 그림 흉내)
    return cid


try:
    st = S.BizcardStore(TMP / "local" / "bizcard.db")
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    api = FakeApi()
    FOLDER = str(TMP / "cards")
    a = card_with_photo(st, "가짜일", "010-0000-0001")
    b = card_with_photo(st, "가짜이", "010-0000-0002")
    c = card_with_photo(st, "가짜삼", "010-0000-0003", broken=True)
    st.con.commit()
    api.reject.add("가짜이")

    print("=== A 2건으로 세고 까닭 꼴 ===")
    rows = G.plan(st, api.list_people(), FOLDER, photos=True)
    G.apply(st, api, rows, FOLDER, people=api.list_people())
    res = G.run_media(st, api, FOLDER)
    det = res.get("details") or {}
    chk(res.get("failed") == 2, "A 거절된 2명 = 2건(한 번의 실행에서 다시 해도 한 번만 셈)", str(res))
    chk(det.get("HTTP 400 · INVALID_ARGUMENT") == 1 and det.get("UnidentifiedImageError") == 1, "A 까닭 꼴 — HTTP 코드·구글 reason, 깨진 그림은 예외 이름", str(det))
    from viewer.widgets import bizcard_gsync_dialog as GD
    msg = GD.fail_text(res)
    chk("HTTP 400 · INVALID_ARGUMENT 1" in msg and "보류" in msg, "A 알림에 자세한 까닭·보류", msg)

    print("\n=== B 자동 보류 ===")
    chk(res.get("held") == 2, "B 같은 그림이 세 번 거절된 둘은 보류", str(res.get("held")))
    rows = G.plan(st, api.list_people(), FOLDER, photos=True)
    up = {r["card_id"]: r for r in rows if r["kind"] == G.PHOTO_UP}
    chk(set(up) == {b, c} and all(r.get("hold") and not G.row_default(r) for r in up.values()), "B 다음 미리보기에서 보류 줄은 처음 꺼짐",
        str({k: (v.get("hold"), G.row_default(v)) for k, v in up.items()}))
    chk(up.get(b, {}).get("last_err") == "HTTP 400 · INVALID_ARGUMENT", "B 줄에 지난 실패 꼴", str(up.get(b)))
    out = G.auto_sync(st, api, FOLDER, photos=True)
    chk(out.get("pending") == 0, "B 자동 싱크의 '확인할 싱크' 수에서 뺌", str(out))
    dlg = GD.GSyncDialog(None, db=TMP / "local" / "bizcard.db", folder=FOLDER, photos=True)
    dlg._planned(rows, api.list_people(), None)
    tops = [dlg.tree.topLevelItem(i) for i in range(dlg.tree.topLevelItemCount())]
    hold_top = next((t for t in tops if t.text(0).startswith("보류")), None)
    kids = [hold_top.child(k) for k in range(hold_top.childCount())] if hold_top else []
    chk(hold_top is not None and len(kids) == 2 and all(k.checkState(0).value == 0 for k in kids)
        and any("HTTP 400 · INVALID_ARGUMENT" in k.text(0) for k in kids), "B 미리보기 '보류' 묶음 — 체크 없음·까닭 꼴",
        str([t.text(0) for t in tops] + [k.text(0) for k in kids]))
    dlg.close()

    print("\n=== C 그림이 바뀌면 보류 풀림·성공하면 기록 지움 ===")
    pf = P.photo_front(P.card_by_id(st, b), FOLDER)
    Image.new("RGB", (120, 160), "blue").save(P.person_photos(pf)[0])
    api.reject.clear()
    rows = G.plan(st, api.list_people(), FOLDER, photos=True)
    rb = next(r for r in rows if r["kind"] == G.PHOTO_UP and r["card_id"] == b)
    chk(not rb.get("hold") and G.row_default(rb), "C 그림이 바뀌면 보류가 풀려 다시 처음 체크")
    G.apply(st, api, [rb], FOLDER, people=api.list_people())
    G.run_media(st, api, FOLDER)
    key = "%s|%s|" % (G.PHOTO_UP, b)
    chk(key not in (st.meta_get(G.HOLD_KEY, {}) or {}) and key not in (st.meta_get(G.MEDIA_ERR_KEY, {}) or {}),
        "C 올리면 보류·까닭 기록을 지움")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
