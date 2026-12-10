"""인터넷 사전 조회(선택) — 계획서 §9.3 P11.

옵션 '인터넷 사전 포함'이 켜졌을 때만 호출. 표준 라이브러리(urllib)만 사용.
- Free Dictionary API(dictionaryapi.dev): 영어 뜻·예문·발음. 키 불필요. (Wiktionary CC BY-SA)
- 표준국어대사전 OpenAPI: 한국어 뜻. 사용자 무료 키 필요.
- Tatoeba: 한·영 예문. 키 불필요.
각 함수는 실패 시 빈 결과를 돌려준다(예외 전파 안 함). 반환:
  {"def_ko": [..], "def_en": [..], "examples": [{"text","ref"}], "source": "표시명"}
"""
from __future__ import annotations

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

_UA = "PolyPDF/1.0 (educational dictionary)"

# 261210-4(단어장 SOT §7): 스레드마다 사이트별 연결을 재사용(keep-alive) — 종전은 요청마다
#   새 TLS 연결(Free Dictionary 0.35초 → 재사용 0.07초). 사이트 실패(시간 초과·접속 실패·
#   5xx·429)는 `_tls.site_err` 에 남겨 `lookup_many` 의 줄이 '연달아 실패' 를 센다.
_tls = threading.local()


class _HttpStatus(Exception):
    def __init__(self, code: int):
        super().__init__(f"HTTP {code}")
        self.code = int(code)


def _conns() -> dict:
    d = getattr(_tls, "conns", None)
    if d is None:
        d = _tls.conns = {}
    return d


def close_conns() -> None:
    """이 스레드가 연 연결을 모두 닫는다(줄이 끝날 때)."""
    for c in list(_conns().values()):
        try:
            c.close()
        except Exception:
            pass
    _conns().clear()


def _use_urllib() -> bool:
    """시스템 프록시가 잡혀 있으면 종전 urllib 길(프록시를 따른다)."""
    try:
        px = urllib.request.getproxies()
        return bool(px.get("https") or px.get("all"))
    except Exception:
        return False


def _fetch_raw(url: str, timeout: float) -> bytes:
    if _use_urllib():
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise _HttpStatus(e.code)
    u = urllib.parse.urlsplit(url)
    path = u.path + ("?" + u.query if u.query else "")
    for attempt in (0, 1):
        conn = _conns().get(u.netloc)
        if conn is None:
            conn = http.client.HTTPSConnection(u.netloc, timeout=timeout)
            _conns()[u.netloc] = conn
        try:
            conn.timeout = timeout
            conn.request("GET", path, headers={"User-Agent": _UA,
                                               "Connection": "keep-alive"})
            r = conn.getresponse()
            body = r.read()
        except (http.client.RemoteDisconnected, http.client.CannotSendRequest,
                http.client.BadStatusLine, BrokenPipeError,
                ConnectionResetError, ConnectionAbortedError):
            conn.close()
            _conns().pop(u.netloc, None)
            if attempt:
                raise
            continue                     # 서버가 닫은 옛 연결 — 한 번 새로
        except Exception:
            conn.close()
            _conns().pop(u.netloc, None)
            raise
        if r.getheader("Connection", "").lower() == "close":
            conn.close()
            _conns().pop(u.netloc, None)
        if r.status >= 400:
            raise _HttpStatus(r.status)
        return body
    raise OSError("unreachable")


def _get_json(url: str, timeout: float = 8.0):
    try:
        body = _fetch_raw(url, timeout)
    except _HttpStatus as e:
        if e.code == 429 or e.code >= 500:
            _tls.site_err = True
        raise
    except Exception:
        _tls.site_err = True             # 시간 초과·접속 실패
        raise
    return json.loads(body.decode("utf-8", "replace"))


def _strip_tags(s: str) -> str:
    """260615-16: HTML 엔티티(&#44; &lt; 등) 복원 → 태그 제거 → 공백 정리.
    (온용어/표준국어대사전 정의에 섞인 꾸밈 마크업 제거)"""
    import html as _html
    t = _html.unescape(str(s or ""))      # &#44;→',', &lt;strong&gt;→<strong>
    t = re.sub(r"<[^>]+>", "", t)          # 태그 제거
    return re.sub(r"\s+", " ", t).strip()


def free_dictionary(word: str, timeout: float = 8.0) -> dict:
    """영어 단어 → 뜻(영어)·예문. dictionaryapi.dev (키 불필요)."""
    out = {"def_ko": [], "def_en": [], "examples": [], "source": "Free Dictionary"}
    try:
        url = ("https://api.dictionaryapi.dev/api/v2/entries/en/"
               + urllib.parse.quote(word))
        data = _get_json(url, timeout)
        for entry in (data or [])[:2]:
            for m in entry.get("meanings", []):
                for d in m.get("definitions", [])[:3]:
                    de = (d.get("definition") or "").strip()
                    if de and de not in out["def_en"]:
                        out["def_en"].append(de)
                    ex = (d.get("example") or "").strip()
                    if ex:
                        out["examples"].append({"text": ex, "ref": "Free Dictionary"})
    except Exception:
        pass
    return out


def stdict(word: str, key: str, timeout: float = 8.0) -> dict:
    """한국어 단어 → 뜻. 표준국어대사전 OpenAPI(사용자 키)."""
    out = {"def_ko": [], "def_en": [], "examples": [], "source": "표준국어대사전"}
    if not key:
        return out
    try:
        url = ("https://stdict.korean.go.kr/api/search.do?"
               + urllib.parse.urlencode({"key": key, "q": word,
                                         "req_type": "json", "num": 5}))
        data = _get_json(url, timeout)
        items = (data.get("channel", {}) or {}).get("item", []) or []
        if isinstance(items, dict):
            items = [items]
        for it in items[:5]:
            sense = it.get("sense", {})
            if isinstance(sense, list):
                sense = sense[0] if sense else {}
            de = _strip_tags(sense.get("definition", ""))
            if de and de not in out["def_ko"]:
                out["def_ko"].append(de)
    except Exception:
        pass
    return out


def onterm(word: str, key: str, timeout: float = 8.0) -> dict:
    """한국어 전문용어 → 뜻·분야. 국립국어원 '온용어' OpenAPI(사용자 키).
    엔드포인트: kli.korean.go.kr/term/api/search.do (key/apiSearchWord/num/sort)."""
    # by_glossary: {용어집이름: {"def_ko":[...],"def_en":[...],"examples":[...],"hanja":""}} — 260615-19
    out = {"def_ko": [], "def_en": [], "examples": [], "hanja": "",
           "source": "온용어", "by_glossary": {}}
    if not key:
        return out
    url = ("https://kli.korean.go.kr/term/api/search.do?"
           + urllib.parse.urlencode({"key": key, "apiSearchWord": word,
                                     "start": 1, "num": 30, "sort": "wt"}))
    try:
        data = _get_json(url, timeout)
    except Exception:
        return out
    # 구조: channel.return_object[].resultlist[].{word,definition,use_ex,glossary,...}
    ch = data.get("channel", data) if isinstance(data, dict) else {}
    ro = ch.get("return_object", [])
    if isinstance(ro, dict):
        ro = [ro]
    items = []
    for blk in (ro or []):
        rl = (blk or {}).get("resultlist", [])
        if isinstance(rl, dict):
            rl = [rl]
        items.extend(rl or [])
    if not items:      # 폴백: 다른 형태(item/resultlist 직접)
        rl = ch.get("resultlist") or ch.get("item") or []
        items = rl if isinstance(rl, list) else [rl] if rl else []
    for it in items[:30]:
        if not isinstance(it, dict):
            continue
        de = _strip_tags(it.get("definition", "") or "")
        ex = _strip_tags(it.get("use_ex", "") or "")        # 사용예시 → 예시
        origin = _strip_tags(it.get("origin", "") or "")     # 원어
        # 260615-21/22: origin 이 영어(라틴)면 영어뜻, 한자(CJK)면 '한자' 필드로
        origin_en = origin if re.search(r"[A-Za-z]", origin) else ""
        origin_hanja = (origin if (re.search(r"[㐀-鿿豈-﫿]", origin)
                                   and not origin_en) else "")
        gloss = _strip_tags(it.get("glossary", "") or "") or "기타"
        g = out["by_glossary"].setdefault(
            gloss, {"def_ko": [], "def_en": [], "examples": [], "hanja": ""})
        if de and de not in g["def_ko"]:
            g["def_ko"].append(de)
        if origin_en and origin_en not in g["def_en"]:
            g["def_en"].append(origin_en)
        if origin_hanja and not g["hanja"]:
            g["hanja"] = origin_hanja
        if ex:
            g["examples"].append({"text": ex, "ref": f"온용어-{gloss}"})
        if de and de not in out["def_ko"]:      # 병합본(back-compat)
            out["def_ko"].append(de)
        if origin_en and origin_en not in out["def_en"]:
            out["def_en"].append(origin_en)
        if origin_hanja and not out["hanja"]:
            out["hanja"] = origin_hanja
        if ex:
            out["examples"].append({"text": ex, "ref": "온용어"})
    return out


def tatoeba(word: str, lang: str = "eng", timeout: float = 8.0) -> dict:
    """예문 — Tatoeba(키 불필요). lang: 'eng'|'kor'."""
    out = {"def_ko": [], "def_en": [], "examples": [], "source": "Tatoeba"}
    try:
        url = ("https://api.tatoeba.org/unstable/sentences?"
               + urllib.parse.urlencode({"lang": lang, "q": word,
                                         "sort": "relevance", "limit": 3}))
        # 261210-4: API 가 sort 를 꼭 받게 바뀜(없으면 400 — 그동안 결과 늘 0건)
        data = _get_json(url, timeout)
        for s in (data.get("data", []) or [])[:3]:
            t = (s.get("text") or "").strip()
            if t:
                out["examples"].append({"text": t, "ref": "Tatoeba (CC BY)"})
    except Exception:
        pass
    return out


# 260615-18: 인터넷 사전 출처(제공처)별 분류 — source_id: (출처명, 전문용어집 여부)
ONLINE_PROVIDERS = {
    "online_onterm":      ("온용어", True),
    "online_stdict":      ("표준국어대사전", False),
    "online_freedict":    ("Free Dictionary", False),
    "online_tatoeba":     ("Tatoeba", False),
}
# 기존 캐시(reference) 의 표시명 → source_id (재분류용)
ONLINE_NAME2ID = {name: sid for sid, (name, _tb) in ONLINE_PROVIDERS.items()}


def _gloss_sid(gloss: str) -> str:
    """260615-19: 온용어 용어집 이름 → 안정적 source_id."""
    import hashlib
    return "online_onterm__" + hashlib.md5(str(gloss).encode("utf-8")).hexdigest()[:8]


def _add(found: dict, sid, name, tb, def_ko=None, def_en=None, examples=None,
         hanja="") -> None:
    d = found.setdefault(
        sid, {"name": name, "is_termbase": tb,
              "def_ko": [], "def_en": [], "examples": [], "hanja": ""})
    for v in (def_ko or []):
        if v not in d["def_ko"]:
            d["def_ko"].append(v)
    for v in (def_en or []):
        if v not in d["def_en"]:
            d["def_en"].append(v)
    for ex in (examples or []):
        if ex not in d["examples"]:
            d["examples"].append(ex)
    if hanja and not d["hanja"]:
        d["hanja"] = hanja


# 261210-4(단어장 SOT §7): 여러 단어 조회의 '사이트별 줄' — Tatoeba 는 넣지 않는다
#   (서버가 3초에 한 번만 받는다, 2026-12-10 사용자 결정 "A 단어 하나만"). 단어 하나 조회는 lookup_all.
def _lane_freedict(ko, en, prefs, found):
    r = free_dictionary(en)
    _add(found, "online_freedict", "Free Dictionary", False,
         r["def_ko"], r["def_en"], r["examples"])


def _lane_stdict(ko, en, prefs, found):
    r = stdict(ko, prefs.get("stdict_key", ""))
    _add(found, "online_stdict", "표준국어대사전", False, r["def_ko"],
         examples=r["examples"])


def _lane_onterm(ko, en, prefs, found):
    ot = onterm(ko, prefs.get("onterm_key", ""))
    bg = ot.get("by_glossary") or {}
    if bg:                       # 용어집별로 세분(260615-19)
        for gloss, gd in bg.items():
            _add(found, _gloss_sid(gloss), f"온용어-{gloss}", True,
                 gd.get("def_ko"), gd.get("def_en"), gd.get("examples"),
                 hanja=gd.get("hanja", ""))
    elif ot.get("def_ko") or ot.get("def_en") or ot.get("examples"):
        _add(found, "online_onterm", "온용어", True, ot["def_ko"], ot.get("def_en"),
             ot["examples"], hanja=ot.get("hanja", ""))


# (이름, 이 단어에 쓰나?, 부르기) — 출력 순서도 이 순서
LANES = (
    ("freedict", lambda ko, en, p: bool(en), _lane_freedict),
    ("stdict", lambda ko, en, p: bool(ko and p.get("stdict_key")), _lane_stdict),
    ("onterm", lambda ko, en, p: bool(ko and p.get("onterm_key")), _lane_onterm),
)
LANE_GAP_S = 0.03        # 한 사이트 안 요청 사이(예의)
LANE_FAIL_LIMIT = 3      # 한 사이트가 연달아 이만큼 실패하면 그 실행 동안 건너뜀


def _split(lemma: str, lang: str):
    lm = (lemma or "").strip()
    return (lm, "") if str(lang).startswith("ko") else ("", lm)


def _provs(found: dict) -> list:
    return [{"source_id": sid, **d} for sid, d in found.items()
            if d["def_ko"] or d["def_en"] or d["examples"]]


def lookup_sources(term_ko: str, term_en: str, *, prefs: dict) -> list:
    """260615-18/19: 제공처별 결과 — [{source_id,name,is_termbase,def_ko,def_en,examples}].
    온용어는 'glossary'(용어집 이름)별로 '온용어-<용어집>' 출처로 세분(개별 선택 가능).
    261210-4: Tatoeba 는 부르지 않는다(단어 하나 조회 lookup_all 에서만). 여러 단어는 lookup_many."""
    if not prefs.get("online_dict_enabled"):
        return []
    ko, en = (term_ko or "").strip(), (term_en or "").strip()
    found: dict = {}
    for _name, use, run in LANES:
        if use(ko, en, prefs):
            run(ko, en, prefs, found)
    return _provs(found)


def lookup_many(items, prefs: dict, *, cancel=None, on_result=None,
                gap: float = LANE_GAP_S, fail_limit: int = LANE_FAIL_LIMIT) -> list:
    """261210-4(단어장 SOT §7): 여러 단어를 사이트별 줄로 동시에 조회.

    items: [(lemma, lang)]. 사이트마다 스레드 하나가 단어를 차례로(한 번에 하나, 요청 사이 gap) —
    줄끼리는 동시라 한 단어 시간 = 가장 느린 사이트. 한 사이트가 연달아 fail_limit 번 실패
    (시간 초과·접속 실패·5xx·429)하면 그 실행 동안 그 줄을 멈춘다.
    한 단어의 모든 줄이 끝나면 on_result(lemma, lang, provs, mark) — mark=False 면 online_fetched 를
    찍지 말 것(사이트 실패로 받은 것이 하나도 없음 → 다음에 다시). cancel() 로 멈춘 뒤 끝나지 않은
    단어는 넘기지 않는다(다음 실행 때 이어서). 반환: 넘긴 [(lemma, lang, provs, mark)].
    """
    import queue as _queue
    cancel = cancel or (lambda: False)
    out: list = []
    if not prefs.get("online_dict_enabled"):
        return out
    words = [(lm, lang) + _split(lm, lang) for lm, lang in items]
    need = {i: {n for n, use, _r in LANES if use(ko, en, prefs)}
            for i, (_lm, _lg, ko, en) in enumerate(words)}
    parts = {i: {} for i in need}
    site_err = {i: False for i in need}
    done_words = set()

    def finalize(i):
        if i in done_words:
            return
        done_words.add(i)
        found: dict = {}
        for n, _use, _run in LANES:          # 출력 순서 = LANES 순서
            for sid, d in (parts[i].get(n) or {}).items():
                _add(found, sid, d["name"], d["is_termbase"], d["def_ko"],
                     d["def_en"], d["examples"], d.get("hanja", ""))
        provs = _provs(found)
        mark = bool(provs) or not site_err[i]
        lm, lang = words[i][0], words[i][1]
        out.append((lm, lang, provs, mark))
        if on_result is not None:
            on_result(lm, lang, provs, mark)

    for i in list(need):
        if not need[i]:
            finalize(i)                      # 쓸 사이트 없음(키 없는 한국어 등) — 종전처럼 찍음

    q: "_queue.Queue" = _queue.Queue()

    def lane(name, run, idxs):
        fails = 0
        try:
            for i in idxs:
                if cancel() or fails >= fail_limit:
                    break
                _lm, _lg, ko, en = words[i]
                _tls.site_err = False
                part: dict = {}
                try:
                    run(ko, en, prefs, part)
                except Exception:
                    _tls.site_err = True
                err = bool(getattr(_tls, "site_err", False))
                fails = fails + 1 if err else 0
                q.put((i, name, part, err))
                if gap:
                    time.sleep(gap)
        finally:
            close_conns()
            q.put((None, name, None, None))

    threads = []
    for name, _use, run in LANES:
        idxs = [i for i in sorted(need) if name in need[i]]
        if idxs:
            t = threading.Thread(target=lane, args=(name, run, idxs),
                                 name=f"online-{name}", daemon=True)
            threads.append(t)
            t.start()
    alive = len(threads)
    while alive:
        try:
            i, name, part, err = q.get(timeout=0.2)
        except _queue.Empty:
            continue
        if i is None:                        # 줄 끝 — 그 줄이 못 맡은 단어
            alive -= 1
            for j in sorted(need):
                if name in need[j] and j not in done_words:
                    need[j].discard(name)
                    if cancel():
                        done_words.add(j)    # 중단 — 넘기지 않음(이어서)
                        continue
                    site_err[j] = True       # 건너뛴 사이트
                    if not need[j]:
                        finalize(j)
            continue
        if i in done_words:
            continue
        parts[i][name] = part
        site_err[i] = site_err[i] or err
        need[i].discard(name)
        if not need[i]:
            finalize(i)
    return out


def save_result(dic, lemma: str, lang: str, provs: list, mark: bool = True) -> int:
    """제공처별 결과를 dict.db 에 넣는다 — **커밋하지 않는다**(부르는 쪽이 묶어서, 261210-4).
    빌드 `_online_enrich`·패널 `_write_online_results` 공용. 반환: 넣은 항목 수."""
    if mark:
        try:
            dic.mark_online_fetched(lemma, commit=False)
        except Exception:
            pass
    n = 0
    for p in (provs or []):
        try:
            dic.ensure_online_provider(p["source_id"], p["name"], p["is_termbase"])
            kw = {"source_id": p["source_id"], "reference": p["name"],
                  "def_ko": "\n".join(p.get("def_ko", [])),
                  "def_en": "\n".join(p.get("def_en", [])),
                  "examples": "\n".join(e.get("text", "") for e in p.get("examples", [])),
                  "hanja": p.get("hanja", "")}
            if str(lang).startswith("ko"):
                kw["term_ko"] = lemma
            else:
                kw["term_en"] = lemma
            dic.add_entry(commit=False, **kw)
            n += 1
        except Exception:
            pass
    return n


def lookup_all(term_ko: str, term_en: str, *, prefs: dict) -> dict:
    """옵션/키에 따라 사용 가능한 인터넷 사전을 모아 조회·병합(단어 하나 — 편집창).
    prefs: {online_dict_enabled, stdict_key, onterm_key}.
    261210-4: Tatoeba(예문)는 여기서만 부른다. 사이트들은 동시에(가장 느린 것 = Tatoeba 3초),
    부르는 쪽(편집창)은 배경 스레드에서 부른다."""
    from concurrent.futures import ThreadPoolExecutor
    merged = {"def_ko": [], "def_en": [], "examples": [], "sources": []}
    if not prefs.get("online_dict_enabled"):
        return merged
    calls = []
    en, ko = (term_en or "").strip(), (term_ko or "").strip()
    if en:
        calls += [(free_dictionary, (en,)), (tatoeba, (en, "eng"))]
    if ko:
        calls += [(stdict, (ko, prefs.get("stdict_key", ""))),
                  (onterm, (ko, prefs.get("onterm_key", ""))),
                  (tatoeba, (ko, "kor"))]

    def one(c):
        try:
            return c[0](*c[1])
        finally:
            close_conns()
    if not calls:
        return merged
    with ThreadPoolExecutor(max_workers=len(calls)) as ex:
        parts = list(ex.map(one, calls))     # 순서 = calls 순서
    for p in parts:
        for k in ("def_ko", "def_en"):
            for v in p.get(k, []):
                if v not in merged[k]:
                    merged[k].append(v)
        for ex_ in p.get("examples", []):
            if ex_ not in merged["examples"]:
                merged["examples"].append(ex_)
        if (p.get("def_ko") or p.get("def_en") or p.get("examples")) \
                and p.get("source") and p["source"] not in merged["sources"]:
            merged["sources"].append(p["source"])
    return merged


def verify_provider_debug(provider: str, key: str, timeout: float = 8.0):
    """(성공여부, 메시지). 한국어 사전 키 확인 — 공통어 조회."""
    key = (key or "").strip()
    if not key:
        return False, "키 없음"
    word = "도로" if provider == "onterm" else "물"
    try:
        if provider == "stdict":
            r = stdict(word, key, timeout)
        elif provider == "onterm":
            r = onterm(word, key, timeout)
        else:
            return False, "알 수 없는 제공자"
    except Exception as e:
        return False, f"오류: {str(e)[:80]}"
    if r.get("def_ko"):
        return True, "정상"
    return False, "결과 없음 — 키 확인 필요"
