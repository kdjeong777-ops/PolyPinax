# -*- coding: utf-8 -*-
"""구글 싱크 미리보기 속도·진행 표시 (구글 싱크 SOT §5.29 '미리보기 속도', 261211-32).
가짜 명함(010-0000-…)·가짜 구글(메모리 안)만 — 실제 구글·실제 명함 DB 에 붙지 않는다(명함 SOT §2.1 의 7).

A 계획 한 번에 인물 폴더 목록은 한 번만 읽고(종전 명함마다 세 번 — 명함 수의 제곱), 같은 그림 지문은 한 번만(종전 명함마다 아홉 번까지)
B 목록을 한 번 읽어도 고르는 사진은 같다(` (n)` 차례·대소문자·그림 아닌 파일·이름이 ` (2)` 로 끝나는 다른 명함) · 계획이 끝나면 기억을 버려
  다음 계획은 새 사진을 본다
C plan(progress) 는 견준 명함 수를 늘어나는 차례로, 끝에 (n, n) · Api.list_people(progress) 는 쪽마다 (받은 수, 전체 수)
D 미리보기 창 — 배경 일꾼이 '받는 중 n명' → '라벨' → '견주는 중 i/n' 을 창에 보내고, 진행 막대는 받는 동안 보이고 다 되면 숨김
"""
import os, sys, tempfile, copy, time, hashlib, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication
from pathlib import Path
from PIL import Image

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_gspeed_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_gspeed_"))
from viewer import settings_store
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
from viewer.bizcard import people as P, store as S, gsync as G, face_thumb as FT
from viewer.bizcard import gsync_api as GA
FT._no_detector = True
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def wait(cond, sec=20.0):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


N = 30
FOLD = TMP / "cards"
ORG = FOLD / "정리"
ORG.mkdir(parents=True)
PEO = P.people_dir(str(ORG / "x.jpg"))
PEO.mkdir(parents=True)
DB = TMP / "local" / "bizcard.db"


def jpg(path, k):
    Image.new("RGB", (40, 30), (k * 7 % 256, k * 13 % 256, 90)).save(path, quality=90)


st = S.BizcardStore(DB)
people = []
for i in range(N):
    f = ORG / ("가짜%03d_가짜상사.jpg" % i)
    jpg(f, i)
    if i % 2 == 0:                                       # 반만 인물 사진
        jpg(PEO / ("가짜%03d_가짜상사.jpg" % i), i + 100)
    c = {"front": str(f), "name": "가짜%03d" % i, "company": "가짜상사", "phones": [("cell", "010-0000-%04d" % i)],
         "emails": [], "urls": []}
    st.upsert(c)
    people.append(dict(G.card_person(c), resourceName="people/p%d" % i, etag="e",
                       metadata={"sources": [{"type": "CONTACT", "updateTime": "2026-01-01T00:00:00Z"}]}))
st.con.commit()
NO_PHOTO = ORG / ("가짜%03d_가짜상사.jpg" % 1)          # 인물 사진 없는 명함 하나(B 에서 사진을 더한다)

# ── A 폴더 목록·지문 한 번만 ──
real_listdir, real_sha1 = os.listdir, hashlib.sha1
n_list, n_sha = [0], [0]


def listdir_count(d="."):
    if Path(d) == PEO:
        n_list[0] += 1
    return real_listdir(d)


def sha1_count(*a, **k):
    n_sha[0] += 1
    return real_sha1(*a, **k)


os.listdir, hashlib.sha1 = listdir_count, sha1_count
try:
    rows_a = G.plan(st, people, str(FOLD), photos=True, drive=True, groups=[])
finally:
    os.listdir, hashlib.sha1 = real_listdir, real_sha1
files = N + N // 2                                       # 앞면 N + 인물 사진 N/2
chk(n_list[0] == 1, "A 인물 폴더 목록은 계획 한 번에 한 번", "(읽음 %d)" % n_list[0])
chk(0 < n_sha[0] <= files, "A 그림 지문은 파일마다 한 번", "(지문 %d, 파일 %d)" % (n_sha[0], files))
chk(sum(1 for r in rows_a if r["kind"] == G.PHOTO_UP) == N // 2, "A 계획 결과 — 인물 사진 있는 명함마다 연락처 사진 줄")

# ── B 같은 사진을 고름 · 계획 뒤 기억 버림 ──
odd = ORG / "가짜x_가짜상사 (2).jpg"                      # 이름이 ' (2)' 로 끝나는 다른 명함
for n in ("가짜x_가짜상사.jpg", "가짜x_가짜상사 (2).jpg", "가짜x_가짜상사 (3).PNG", "가짜X_가짜상사 (10).jpg",
          "가짜x_가짜상사 (2) (2).jpg", "가짜x_가짜상사 (4).txt", "가짜x_가짜상사2.jpg"):
    (PEO / n).write_bytes(b"x")
fronts = [str(ORG / "가짜x_가짜상사.jpg"), str(odd), str(ORG / "가짜000_가짜상사.jpg"), str(ORG / "없음_없음.jpg"), str(TMP / "no" / "정리" / "a.jpg")]
plain = [P.person_photos(f) for f in fronts]
with P.listing_memo():
    memo = [P.person_photos(f) for f in fronts]
chk(plain == memo and len(plain[0]) == 4 and len(plain[1]) == 2 and len(plain[2]) == 1,
    "B 목록을 한 번 읽어도 고르는 사진·차례가 같음", "(%s / %s)" % ([len(x) for x in plain], [len(x) for x in memo]))
chk(getattr(P._LIST_MEMO, "dirs", None) is None and getattr(G._SIG_MEMO, "d", None) is None, "B 계획·블록이 끝나면 기억을 버림")
jpg(PEO / NO_PHOTO.name, 999)
rows_b = G.plan(st, people, str(FOLD), photos=True, groups=[])
chk(any(r["kind"] == G.PHOTO_UP and r["path"].endswith(NO_PHOTO.name) for r in rows_b), "B 다음 계획은 새로 넣은 인물 사진을 봄")

# ── C 진행 알림 ──
seen = []
G.plan(st, people, str(FOLD), photos=True, groups=[], progress=lambda i, n: seen.append((i, n)))
chk(bool(seen) and seen[-1] == (N, N) and all(a[0] <= b[0] for a, b in zip(seen, seen[1:])),
    "C plan(progress) — 늘어나는 차례, 끝에 (n, n)", str(seen[-3:]))


class PagedApi(GA.Api):
    """쪽 둘(2 + 1명) — HTTP 대신 _json 을 바꿔 끼운다."""

    def __init__(self):
        super().__init__(lambda: "t", sleep=lambda s: None)
        self.pages = [{"connections": [{"resourceName": "a"}, {"resourceName": "b"}], "nextPageToken": "x", "totalPeople": 3},
                      {"connections": [{"resourceName": "c"}], "totalPeople": 3}]

    def _json(self, method, url, body=None):
        return self.pages.pop(0)


got = []
out = PagedApi().list_people(progress=lambda i, n: got.append((i, n)))
chk(len(out) == 3 and got == [(2, 3), (3, 3)], "C list_people(progress) — 쪽마다 (받은 수, 전체 수)", str(got))
chk(len(PagedApi().list_people()) == 3, "C list_people() — progress 없이도 그대로")

# ── D 미리보기 창 ──
st.close()
from viewer.widgets import bizcard_gsync_dialog as D


class FakeApi:
    def list_people(self, progress=None):
        if progress is not None:
            progress(len(people), len(people))
        return copy.deepcopy(people)

    def list_groups(self):
        return []


D._api = lambda _st: FakeApi()
dlg = D.GSyncDialog(None, db=DB, folder=str(FOLD), photos=True, start=False)
calls = []
orig = dlg._plan_progress
dlg._plan_progress = lambda s, i, n: (calls.append((s, i, n)), orig(s, i, n))
texts = []
dlg.lbl.setText = (lambda f: (lambda t: (texts.append(t), f(t))))(dlg.lbl.setText)
dlg.load()
chk(dlg.bar.isVisibleTo(dlg) and dlg.bar.maximum() == 0, "D 받기 시작하면 진행 막대(움직이는 막대)")
chk(wait(lambda: not dlg.busy), "D 계획 끝")
stages = [c[0] for c in calls]
chk("people" in stages and "groups" in stages and "plan" in stages and stages.index("people") < stages.index("plan"),
    "D 단계가 창에 옴 — 받는 중 → 라벨 → 견주는 중", str(sorted(set(stages))))
chk(("plan", N, N) in calls, "D 견주는 중 끝 (n, n)")
chk(any(t == D.tr("구글 주소록을 받는 중… {n}명").format(n=N) for t in texts)
    and any(t == D.tr("명함과 견주는 중… {i}/{n}").format(i=N, n=N) for t in texts), "D 안내 글에 단계와 수")
chk(not dlg.bar.isVisibleTo(dlg) and dlg.rows, "D 다 되면 막대 숨기고 줄을 보임")
dlg._plan_progress("plan", 1, 2)                         # 끝난 뒤 늦게 온 알림 — 결과 글을 덮지 않음
chk(not dlg.lbl.text().startswith(D.tr("명함과 견주는 중… {i}/{n}").format(i=1, n=2)), "D 끝난 뒤 늦은 알림은 무시")
dlg.close()

print("ALL PASS" if not fails else "FAILED: %d" % len(fails), flush=True)
shutil.rmtree(TMP, ignore_errors=True)
os._exit(1 if fails else 0)
