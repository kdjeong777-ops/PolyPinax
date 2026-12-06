# -*- coding: utf-8 -*-
"""구글 싱크 결과 알림의 틈 (구글 싱크 SOT §5.29 '단계'·'못 올렸을 때', 261129-33) — 가짜 구글·가짜 명함·임시 폴더만.

A 2단계가 불러오기 대기로 일찍 끝나도 1단계 실패는 알리고 기억을 비운다(다음 2단계 결과에 섞이지 않게)
B 사진 단계가 시작하지 못하면(연결 끊김 등) 1단계 결과를 그때 알린다(실패면 경고, 아니면 아래 줄)
C 링크 넣기가 실패해도 '자세히' 에 꼴이 남는다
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
QCoreApplication.setApplicationName("polypdf_bizcard_gsyncreport_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_gsyncreport_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
from viewer.bizcard import people as P, store as S, gsync as G
from viewer.bizcard.gsync_api import ApiError
fails = []
warns = []
QMessageBox.warning = staticmethod(lambda *a, **k: (warns.append(a[2] if len(a) > 2 else ""), QMessageBox.StandardButton.Ok)[1])


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


class FakeApi:
    def __init__(self):
        self.people, self.n, self.fid = {}, itertools.count(100), itertools.count(1)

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
        return {}

    def modify_members(self, *a, **k):
        return {}

    def ensure_folder(self, name):
        return "folder1"

    def list_folder(self, *a, **k):
        return []

    def upload(self, path, name, folder_id, file_id=""):
        return file_id or "f%d" % next(self.fid)


try:
    db = TMP / "local" / "bizcard.db"
    st = S.BizcardStore(db)
    st.meta_set(P.KINDS_FIXED_KEY, 1.0)
    st.close()
    from viewer.widgets.bizcard_find_dialog import BizcardFindDialog
    fd = BizcardFindDialog(None, db=db)

    print("=== A 불러오기 대기로 일찍 끝나도 ===")
    ran = []
    fd._gs_stage1 = {"done": 0, "failed": 1, "reasons": {"other": 1}, "queued": 2}
    fd._pending_import = lambda: ran.append(1)
    fd.media_busy = True
    fd._media_done({"done": 2, "failed": 0, "reasons": {}, "left": 0, "stopped": ""})
    app.processEvents()
    chk(ran and len(warns) == 1 and "1건은 하지 못했습니다" in warns[0], "A 1단계 실패는 알림·불러오기는 이어서", str((ran, warns)))
    chk(getattr(fd, "_gs_stage1", None) is None, "A 1단계 결과 기억을 비움(다음 2단계 결과에 섞이지 않게)")

    print("\n=== B 사진 단계가 시작하지 못하면 ===")
    warns.clear()
    fd.start_media = lambda: False                              # 연결이 끊겨 시작 못 함
    fd.media_busy = False

    class _Dlg:
        result = {"done": 1, "failed": 1, "reasons": {"net": 1}, "queued": 2}
    fd._after_gsync(_Dlg())
    chk(len(warns) == 1 and "1건은 하지 못했습니다" in warns[0], "B 1단계 실패를 그때 경고", str(warns))
    warns.clear()
    _Dlg.result = {"done": 3, "failed": 0, "reasons": {}, "queued": 2}
    fd._after_gsync(_Dlg())
    chk(not warns and "글 자료 3건" in fd.lbl_media.text() and fd.lbl_media.isVisibleTo(fd), "B 실패가 없으면 아래 줄에(남은 사진은 다음에)", fd.lbl_media.text())
    chk(getattr(fd, "_gs_stage1", None) is None, "B 기억을 남기지 않음")
    fd.close()

    print("\n=== C 링크 넣기 실패도 '자세히' 에 ===")
    st = S.BizcardStore(db)
    api = FakeApi()
    FOLDER = str(TMP / "cards")
    fold = TMP / "cards" / "정리"
    fold.mkdir(parents=True)
    front = fold / "가짜일_가짜사.jpg"
    Image.new("RGB", (340, 200), "white").save(front)
    st.upsert({"front": str(front), "back": "", "name": "가짜일", "company": "가짜사", "phones": [("cell", "010-0000-0001")]})
    st.con.commit()
    rows = G.plan(st, api.list_people(), FOLDER, drive=True)
    G.apply(st, api, rows, FOLDER, people=api.list_people())
    real = G._api_update

    def bad_update(*a, **k):
        raise ApiError("http 409", 409, "FAILED_PRECONDITION")
    G._api_update = bad_update
    res = G.run_media(st, api, FOLDER)
    G._api_update = real
    chk(res.get("failed") == 1 and (res.get("details") or {}).get("HTTP 409 · FAILED_PRECONDITION") == 1,
        "C 링크 넣기 실패 — 한 건·자세히에 꼴", str(res))
    st.close()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n결과:", "ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails))
sys.stdout.flush(); os._exit(1 if fails else 0)
