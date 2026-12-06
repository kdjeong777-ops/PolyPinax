# -*- coding: utf-8 -*-
"""구글 싱크 — '얼굴 잘라 다시' 가 늘 '그 밖' 으로 실패하던 것·알림이 두 번 뜨던 것 (구글 싱크 SOT §5.29 '사진'·'단계').
가짜 구글(메모리 안)·가짜 명함·임시 폴더만 — 실제 구글 계정에 붙지 않는다(§2.1 의 7).

A 얼굴 없는 흔한 비율 사진(5000×3000·40×900 등)도 '중요 부분' 자르기가 된다(종전 IndexError → '그 밖')
B 자르지 않고 올렸던 짝의 '얼굴 잘라 다시' 가 실제로 올라가고 다음 계획엔 없음
C 사진이 대기열에 있으면 싱크 창은 알림을 띄우지 않고, 명함찾기가 2단계 끝에 1·2단계 결과를 한 번만(실패면 경고 하나, 다 되면 창 없이 아래 줄)
"""
import os, sys, tempfile, copy, itertools
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox
from pathlib import Path
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_gsynconce_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_gsynconce_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
from viewer.bizcard import people as P, store as S, gsync as G, face_thumb as FT
fails = []
FT._no_detector = True                              # 얼굴 찾기 없이 — '중요 부분' 자르기 길


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


class FakeApi:
    def __init__(self):
        self.people, self.n, self.photos = {}, itertools.count(100), {}

    def list_people(self):
        return [copy.deepcopy(p) for p in self.people.values()]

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
        self.photos[rn] = data
        self.people[rn]["photos"] = [{"url": "https://example.com/p/%s" % rn.split("/")[-1],
                                      "metadata": {"source": {"type": "CONTACT"}}}]
        return {}

    def modify_members(self, *a, **k):
        return {}


try:
    print("=== A 흔한 비율 사진의 중요 부분 자르기 ===")
    bad, bad_t = [], []
    SIZES = [(4032, 3024), (3024, 4032), (6000, 4000), (4000, 6000), (1920, 1080), (1080, 1920), (5000, 3000), (40, 900), (900, 40)]   # 4:3·3:2·16:9·세로·5:3·아주 길쭉
    for size in SIZES:
        p = TMP / ("t_%dx%d.jpg" % size)
        Image.new("RGB", size, "gray").save(p)
        try:
            G._photo_bytes(str(p))                                 # 구글 연락처 사진 길
        except Exception as e:
            bad.append((size, type(e).__name__))
        try:
            FT.crop(str(p))                                        # 명함찾기 얼굴 썸네일 길(같은 자르기)
        except Exception as e:
            bad_t.append((size, type(e).__name__))
    chk(not bad, "A 얼굴 없는 흔한 비율 사진도 연락처 사진 자르기·JPG 가 된다", str(bad))
    chk(not bad_t, "A 명함찾기 얼굴 썸네일 자르기도", str(bad_t))
    from viewer.widgets import bizcard_gsync_dialog as GD0
    try:
        G._photo_bytes(str(TMP / "없음.jpg"))
    except Exception as e:
        chk(G._why(e) == "local" and "이 PC" in GD0.fail_text({"failed": 1, "reasons": {"local": 1}}),
            "A 구글에 보내기 전 이 PC 에서 난 실패는 '이 PC 에서 처리 못 함' 갈래", G._why(e))

    print("\n=== B '얼굴 잘라 다시' 가 올라감 ===")
    st = S.BizcardStore(TMP / "local" / "bizcard.db")
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    api = FakeApi()
    FOLDER = str(TMP / "cards")
    fold = TMP / "cards" / "정리"
    fold.mkdir(parents=True)
    front = fold / "가짜일_가짜사.jpg"
    Image.new("RGB", (340, 200), "white").save(front)
    cid = st.upsert({"front": str(front), "back": "", "name": "가짜일", "company": "가짜사", "phones": [("cell", "010-0000-0001")]})
    pf = P.photo_front(P.card_by_id(st, cid), FOLDER)
    src = TMP / "face.jpg"
    Image.new("RGB", (5000, 3000), "gray").save(src)                   # 얼굴 없는 가로 사진
    dst = P.next_photo_path(pf)
    P.save_person_photo(str(src), dst)
    st.con.commit()
    rows = G.plan(st, api.list_people(), FOLDER, photos=True)
    G.apply(st, api, rows, FOLDER, people=api.list_people())
    G.run_media(st, api, FOLDER)
    rn = G.links(st)[cid]["rn"]
    G._link_put(st, cid, rn, "", photo_sig=G._sig(str(dst)))           # 자르지 않고 올렸던 예전 짝 흉내(261128-30 전)
    st.con.commit()
    re = [r for r in G.plan(st, api.list_people(), FOLDER, photos=True) if r["kind"] == G.PHOTO_UP]
    chk(len(re) == 1 and re[0].get("recrop"), "B '얼굴 잘라 다시' 줄", str(re))
    api.photos.clear()
    G.apply(st, api, re, FOLDER, people=api.list_people())
    res = G.run_media(st, api, FOLDER)
    chk(res.get("failed") == 0 and rn in api.photos, "B 실제로 올라감(종전 IndexError → '그 밖' 실패)", str(res))
    chk(not [r for r in G.plan(st, api.list_people(), FOLDER, photos=True) if r["kind"] == G.PHOTO_UP], "B 다음 계획엔 없음")

    print("\n=== C 알림 한 번 ===")
    from viewer.widgets import bizcard_gsync_dialog as GD
    shown = []
    real_show = QMessageBox.show
    QMessageBox.show = lambda self: (shown.append(self.text()), real_show(self))[1]
    warns = []
    QMessageBox.warning = staticmethod(lambda *a, **k: (warns.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Ok)[1])
    gd = GD.GSyncDialog(None, db=TMP / "local" / "bizcard.db", folder=FOLDER, photos=True)
    gd._applied({"done": 0, "failed": 0, "queued": 2})
    chk(not shown, "C 사진이 대기열에 있으면 싱크 창은 알림을 띄우지 않음", str(shown))
    from viewer.widgets.bizcard_find_dialog import BizcardFindDialog
    fd = BizcardFindDialog(None, db=TMP / "local" / "bizcard.db")
    fd._gs_stage1 = {"done": 0, "failed": 0, "queued": 2}
    fd.media_busy = True
    fd._media_done({"done": 0, "failed": 2, "reasons": {"other": 2}, "details": {"HTTP 400 · INVALID_ARGUMENT": 2}, "left": 0, "stopped": ""})
    chk(len(warns) == 1 and "글 자료 0건" in warns[0] and "HTTP 400" in warns[0], "C 2단계 실패 — 1·2단계 결과를 경고 하나로", str(warns))
    warns.clear()
    fd._gs_stage1 = {"done": 3, "failed": 0, "queued": 2}
    fd.media_busy = True
    fd._media_done({"done": 2, "failed": 0, "reasons": {}, "left": 0, "stopped": ""})
    chk(not warns and "글 자료 3건" in fd.lbl_media.text() and fd.lbl_media.isVisibleTo(fd), "C 다 되면 알림 창 없이 아래 줄에", fd.lbl_media.text())
    fd.close()
    QMessageBox.show = real_show
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
