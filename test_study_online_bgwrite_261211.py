# -*- coding: utf-8 -*-
"""261211-37(점검 261211-33 K8·K9, 단어장 SOT §7) 인터넷 사전 저장은 배경에서.

가짜 네트워크(실제 인터넷은 막음)로 실제 동작을 돌린다:
A. 온용어 다시 분류(_action_reclassify_onterm) — 캐시 비우기·저장(add_entry)이 메인 스레드에서 한 번도 불리지 않고,
   결과는 용어집별 출처로 사전에 남음(종전은 다 된 뒤 메인이 단어 수만큼 썼다)
B. 쪽 자동 보강(_maybe_online_enrich) — 저장이 메인에서 불리지 않고 결과가 사전에 남음
C. 키 확인(verify_provider_debug) — 끝에 close_conns 로 스레드의 연결을 닫음
D. 인터넷 사전 보강 상한은 코드 상수(ONLINE_ENRICH_CAP) — 어디에도 없는 설정 키 online_cap 을 읽지 않음
"""
import os, sys, time, json, threading, urllib.parse, urllib.request, inspect
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication(sys.argv)
# 사용자 실제 설정 폴더(dict.db·settings.json)를 쓰지 않는다 — 검사 작성 SOT §14.7.2 의 3
QStandardPaths.setTestModeEnabled(True)
QCoreApplication.setApplicationName("polypdf_online_bgwrite_%d" % os.getpid())
import modal_guard                    # 모달이 떠서 검사가 멈추지 않게(검사 작성 SOT §14.7.2 의 6)
guard = modal_guard.install(label=lambda: "검사", dialogs=False)
fails = []


def chk(c, m, extra=""):
    print(("PASS" if c else "FAIL"), "-", m, extra if not c else "")
    if not c:
        fails.append(m)


QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: None)


# ---- 가짜 네트워크 ----
def fake_fetch(url, timeout):
    host = urllib.parse.urlsplit(url).netloc
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    time.sleep(0.01)
    if host == "kli.korean.go.kr":
        w = q.get("apiSearchWord", "")
        body = {"channel": {"return_object": [{"resultlist": [
            {"word": w, "definition": "새 뜻 " + w, "glossary": "토목"}]}]}}
    elif host == "api.dictionaryapi.dev":
        w = urllib.parse.unquote(url.rsplit("/", 1)[1])
        body = [{"meanings": [{"definitions": [{"definition": "def of " + w}]}]}]
    elif host == "stdict.korean.go.kr":
        body = {"channel": {"item": [{"sense": {"definition": "뜻"}}]}}
    else:
        raise OSError("모르는 곳 " + host)
    return json.dumps(body).encode("utf-8")


class _Resp:
    def __init__(self, b):
        self._b = b

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


urllib.request.urlopen = lambda req, timeout=None, **k: _Resp(
    fake_fetch(req.full_url if hasattr(req, "full_url") else str(req), timeout))
from viewer.study import online_dict as od
od._fetch_raw = fake_fetch

from viewer.study.dict_store import DictStore

# ---- 누가(어느 스레드) 사전에 쓰나 ----
main_t = threading.main_thread()
writes = {"main": 0, "bg": 0}
clears = {"main": 0, "bg": 0}
_orig_add, _orig_clear = DictStore.add_entry, DictStore.clear_onterm_cache


def _add(self, *a, **k):
    writes["main" if threading.current_thread() is main_t else "bg"] += 1
    return _orig_add(self, *a, **k)


def _clear(self, *a, **k):
    clears["main" if threading.current_thread() is main_t else "bg"] += 1
    return _orig_clear(self, *a, **k)


# 온용어 캐시 씨앗(옛 '온용어' 출처) — 패치 전에 넣는다
TERMS = [f"재분류낱말{i}" for i in range(40)]
seed = DictStore()
seed.ensure_online_provider("online_onterm", "온용어", True)
for t in TERMS:
    seed.add_entry(source_id="online_onterm", term_ko=t, def_ko="옛 뜻", reference="온용어")
seed.close()
DictStore.add_entry, DictStore.clear_onterm_cache = _add, _clear

from viewer.app import MainWindow
mw = MainWindow(); mw.show(); app.processEvents()
mw._prefs["onterm_key"] = "k-test"


def wait_worker(attr, secs=20):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        w = getattr(mw, attr, None)
        if w is not None and w.isFinished():
            break
        time.sleep(0.02)
    for _ in range(30):
        app.processEvents(); time.sleep(0.01)


# ---- A ----
mw._action_reclassify_onterm()
wait_worker("_onterm_recl_worker")
chk(clears["main"] == 0 and clears["bg"] >= 1, "A1 온용어 캐시 비우기는 배경에서", str(clears))
chk(writes["main"] == 0 and writes["bg"] >= len(TERMS), "A2 다시 분류 저장은 배경에서(메인 0번)", str(writes))
d = DictStore()
got = [t for t in TERMS if any(r["source_id"].startswith("online_onterm__") and "새 뜻" in (r.get("def_ko") or "")
                               for r in d.lookup(t))]
chk(len(got) == len(TERMS), "A3 용어집별 출처로 새로 저장됨", f"{len(got)}/{len(TERMS)}")
d.close()

# ---- B ----
writes.update(main=0, bg=0)
mw._prefs["online_dict_enabled"] = True
mw._maybe_online_enrich([{"lemma": "pagewordzz", "lang": "eng"}], 0)
wait_worker("_online_worker")
chk(writes["main"] == 0 and writes["bg"] >= 1, "B1 쪽 자동 보강 저장은 배경에서", str(writes))
d = DictStore()
chk(any("def of pagewordzz" in (r.get("def_en") or "") for r in d.lookup("pagewordzz")),
    "B2 쪽 자동 보강 결과가 사전에 남음")
chk(d.is_online_fetched("pagewordzz"), "B3 찾은 단어는 online_fetched 찍힘")
d.close()

# ---- C ----
closed = []
_orig_close = od.close_conns
od.close_conns = lambda: (closed.append(threading.current_thread().name), _orig_close())
ok, msg = od.verify_provider_debug("onterm", "k-test")
chk(ok, "C1 키 확인 결과", msg)
chk(len(closed) >= 1, "C2 키 확인 끝에 연결을 닫음(close_conns)")
od.close_conns = _orig_close

# ---- D ----
import viewer.workers as wk
src = inspect.getsource(wk)
chk("online_cap" not in src, "D1 어디에도 없는 설정 키 online_cap 을 읽지 않음")
chk(getattr(wk, "ONLINE_ENRICH_CAP", None) == 600, "D2 상한은 코드 상수 ONLINE_ENRICH_CAP = 600")

mw.close()
print("\nALL PASS" if not fails else f"\nFAIL {len(fails)}: {fails}")
sys.stdout.flush()
os._exit(1 if fails else 0)
