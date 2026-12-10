# -*- coding: utf-8 -*-
"""261210-4(단어장 SOT §7, 2026-12-10 사용자 결정 "A 단어 하나만") 인터넷 사전 보강 빠르게.

가짜 네트워크(사이트마다 요청 하나에 0.2초, 실제 인터넷은 막음)로:
A. 영어 10·한국어 5 단어 `_online_enrich` — 사이트별 줄로 동시에(종전 차례 호출 7초의 절반 아래),
   한 사이트에는 한 번에 하나만, Tatoeba 는 부르지 않음, 모두 저장·online_fetched 찍힘
B. 표준국어대사전이 연달아 시간 초과 — 3번 뒤 그 실행 동안 건너뜀, 받은 것 없는 단어는 online_fetched 를 찍지 않음
   (종전은 실패해도 찍어 인터넷이 끊긴 채 돌리면 모두 '찾음' 으로 남았다) · 쪽 자동 보강 워커도 그 단어를 빼고 넘김
C. Tatoeba 주소에 sort=relevance(없으면 400 — 그동안 결과 0건) · 단어 하나 조회(lookup_all)는 Tatoeba 를 부름
D. 편집창 '인터넷 사전 조회' 를 실제로 눌러도 메인이 멈추지 않고(배경 스레드) 결과가 칸에 들어감
"""
import os, sys, time, json, sqlite3, threading, urllib.parse, urllib.request
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import Qt, QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv)
# 사용자 실제 설정 폴더(dict.db)를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_online_lanes_%d" % os.getpid())
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra if not c else "")
    if not c:
        fails.append(m)


# ---- 가짜 네트워크 ----
def _no_net(*a, **k):
    raise OSError("검사 — 실제 인터넷 막음")


urllib.request.urlopen = _no_net
from viewer.study import online_dict as od

DELAY = 0.2
calls = []                      # (host, url, t0, t1)
live = {}                       # host → 지금 동시에 도는 요청 수
peak = {}
lock = threading.Lock()
FAIL_HOSTS = set()


def fake_fetch(url, timeout):
    host = urllib.parse.urlsplit(url).netloc
    t0 = time.perf_counter()
    with lock:
        live[host] = live.get(host, 0) + 1
        peak[host] = max(peak.get(host, 0), live[host])
    try:
        time.sleep(DELAY)
        if host in FAIL_HOSTS:
            raise TimeoutError("가짜 시간 초과")
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        if host == "api.dictionaryapi.dev":
            w = urllib.parse.unquote(url.rsplit("/", 1)[1])
            body = [{"meanings": [{"definitions": [{"definition": "def of " + w,
                                                    "example": "ex " + w}]}]}]
        elif host == "stdict.korean.go.kr":
            body = {"channel": {"item": [{"sense": {"definition": "뜻 " + q.get("q", "")}}]}}
        elif host == "kli.korean.go.kr":
            body = {"channel": {"return_object": [{"resultlist": [
                {"word": q.get("apiSearchWord", ""), "definition": "용어 뜻", "glossary": "토목"}]}]}}
        elif host == "api.tatoeba.org":
            body = {"data": [{"text": "tatoeba " + q.get("q", "")}]}
        else:
            raise OSError("모르는 곳 " + host)
        return json.dumps(body).encode("utf-8")
    finally:
        with lock:
            live[host] -= 1
            calls.append((host, url, t0, time.perf_counter()))


class _Resp:
    def __init__(self, b):
        self._b = b

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_urlopen(req, timeout=None, **k):
    url = req.full_url if hasattr(req, "full_url") else str(req)
    return _Resp(fake_fetch(url, timeout))


urllib.request.urlopen = fake_urlopen   # 종전 길(urllib)도 같은 가짜로 — 수정 전 코드의 시간도 정직하게 잰다
od._fetch_raw = fake_fetch      # 새 길(연결 재사용)

from viewer.study.dict_store import DictStore
from viewer.workers import StudyBuildWorker, OnlineDictFetchWorker

PREFS = {"online_dict_enabled": True, "stdict_key": "k1", "onterm_key": "k2"}


def make_store(words):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE vocab(file_key TEXT, lemma TEXT, lang TEXT)")
    conn.executemany("INSERT INTO vocab VALUES('f',?,?)", words)

    class S:
        pass
    s = S(); s.conn = conn
    return s


# ---- A ----
EN = [f"walrus{i}" for i in range(10)]
KO = [f"한글낱말{i}" for i in range(5)]
store = make_store([(w, "eng") for w in EN] + [(w, "kor") for w in KO])
w = StudyBuildWorker("x.pdf", online_prefs=PREFS, online_only=True)
prog = []
w.progress.connect(lambda d, t, m: prog.append((d, t)))
t0 = time.perf_counter()
n = w._online_enrich(store, "f")
dt = time.perf_counter() - t0
seq = len(EN) * 2 * DELAY + len(KO) * 3 * DELAY          # 종전: 단어마다 사이트를 차례로(Tatoeba 포함)
print(f"  A 걸린 시간 {dt:.2f}초 (종전 차례 호출이면 약 {seq:.1f}초)")
chk(dt < seq / 2, f"A1 사이트별 줄로 동시에 — {dt:.2f}초 < {seq / 2:.1f}초")
hosts = {c[0] for c in calls}
chk("api.tatoeba.org" not in hosts, "A2 대량 보강은 Tatoeba 를 부르지 않음", str(hosts))
chk(peak and all(v == 1 for v in peak.values()), "A3 한 사이트에는 한 번에 하나만", str(peak))
dic = DictStore()
chk(all(dic.lookup(x) for x in EN + KO), "A4 모든 단어가 사전에 저장")
chk(all(dic.is_online_fetched(x) for x in EN + KO), "A5 모두 online_fetched 찍힘")
chk(n >= len(EN) + 2 * len(KO), "A6 반환 = 넣은 항목 수", str(n))
chk(prog and prog[-1][0] == prog[-1][1] == len(EN) + len(KO), "A7 진행 막대가 끝까지", str(prog[-3:]))
dic.close()

# ---- B ----
calls.clear(); peak.clear()
FAIL_HOSTS.add("stdict.korean.go.kr")
KO2 = [f"끊긴낱말{i}" for i in range(8)]
store2 = make_store([(x, "kor") for x in KO2])
w2 = StudyBuildWorker("x.pdf", online_prefs={"online_dict_enabled": True, "stdict_key": "k1"},
                      online_only=True)
w2._online_enrich(store2, "f")
n_std = sum(1 for c in calls if c[0] == "stdict.korean.go.kr")
chk(n_std == 3, "B1 연달아 3번 실패한 사이트는 그 실행 동안 건너뜀", f"호출 {n_std}번")
dic = DictStore()
chk(not any(dic.is_online_fetched(x) for x in KO2),
    "B2 받은 것 없는 단어는 online_fetched 를 찍지 않음(다음에 다시)")
dic.close()
got = []
fw = OnlineDictFetchWorker([("쪽낱말1", "kor"), ("pagewordx", "eng")],
                           {"online_dict_enabled": True, "stdict_key": "k1"})
fw.done.connect(lambda res: got.extend(res), Qt.ConnectionType.DirectConnection)
fw.run()
names = [g[0] for g in got]
chk(names == ["pagewordx"], "B3 쪽 자동 보강 워커도 실패한 단어는 빼고 넘김", str(names))
FAIL_HOSTS.clear()

# ---- C ----
calls.clear()
r = od.tatoeba("binder", "eng")
tat = [c[1] for c in calls if c[0] == "api.tatoeba.org"]
chk(tat and "sort=relevance" in tat[0], "C1 Tatoeba 주소에 sort=relevance", str(tat))
chk(r.get("examples"), "C2 Tatoeba 예문을 받음")
calls.clear()
res = od.lookup_all("", "binder", prefs={"online_dict_enabled": True})
chk(any(c[0] == "api.tatoeba.org" for c in calls) and "Tatoeba" in res.get("sources", []),
    "C3 단어 하나 조회(lookup_all)는 Tatoeba 를 부름", str(res.get("sources")))

# ---- D ----
from viewer.widgets.study_edit_dialog import StudyEditDialog


def slow_provider(ko, en):
    time.sleep(1.0)
    return {"def_ko": [], "def_en": ["느린 뜻"], "examples": [], "sources": ["가짜"]}


dlg = StudyEditDialog({"term_en": "slowword"}, online_provider=slow_provider)
dlg.show(); app.processEvents()
t0 = time.perf_counter()
QTest.mouseClick(dlg.btn_online, Qt.MouseButton.LeftButton)
block = time.perf_counter() - t0
chk(block < 0.3, f"D1 눌러도 메인이 멈추지 않음 — {block:.2f}초")
chk(not dlg.btn_online.isEnabled(), "D2 조회하는 동안 단추는 꺼짐")
end = time.time() + 5
while time.time() < end and "느린 뜻" not in dlg.ed_en_def.toPlainText():
    app.processEvents(); time.sleep(0.02)
chk("느린 뜻" in dlg.ed_en_def.toPlainText(), "D3 결과가 영어 뜻 칸에 들어감")
chk(dlg.btn_online.isEnabled(), "D4 끝나면 단추가 다시 켜짐")
for _ in range(20):
    app.processEvents(); time.sleep(0.01)
chk(QApplication.overrideCursor() is None, "D5 바쁨 커서를 되돌림")
dlg.close()

print("\nALL PASS" if not fails else f"\nFAIL {len(fails)}: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)
