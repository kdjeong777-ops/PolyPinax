# -*- coding: utf-8 -*-
"""미번역 단어 엑셀 (형식 변환 SOT §2.6.1, 261205-50 사용자 지시·결정).

문서 번역(변환 '문서 번역'·텍스트 창 Word 번역 저장)이 번역 파일을 쓴 바로 뒤, **같은 배경 스레드에서** 번역문에 남은 원문 낱말을 모아
결과 옆 `<결과 이름>_미번역 단어.xlsx` 로 쓴다(0개면 만들지 않는다). 칸 = 영어단어·한글단어·한글뜻·영어뜻 — 사용자가 채워
단어장 '용어집 가져오기' 로 사용자 사전에 들인다(단어장 SOT §5.2). 사전(어느 층이든)에 이미 있는 낱말은 빼고, 약어·단위·숫자 섞임·
웹 주소·고유 명사로 보이는 낱말도 뺀다. 실패해도 번역 결과는 그대로(엑셀만 없다).
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

from viewer.i18n import tr, tr_noop

SUFFIX = tr_noop("_미번역 단어")
HEADS = (tr_noop("영어단어"), tr_noop("한글단어"), tr_noop("한글뜻"), tr_noop("영어뜻"))
NOTE_ONE = tr_noop("미번역 단어 {n}개 → {name}")
NOTE_MANY = tr_noop("미번역 단어 {n}개 → 엑셀 {files}개")
MIN_LATIN = 3                          # 영어 낱말 최소 글자 수
MIN_HANGUL = 2                         # 한글 낱말 최소 음절 수
SKIP_KINDS = ("table", "figure", "tr_cell")   # 번역하지 않는 줄(그림으로 넣는다)·표 칸 글(§1.8)
UNITS = frozenset((
    "mm", "cm", "km", "nm", "kg", "mg", "kn", "kpa", "mpa", "gpa", "psi", "ksi", "pcf", "pcy", "lbf", "kgf", "lbs",
    "ton", "tons", "min", "sec", "hrs", "rpm", "deg", "gal", "mph", "kmh", "kwh", "mol", "rad", "inch", "inches",
    "feet", "ft", "yd", "yds", "mil", "mils", "msec", "usec", "khz", "mhz", "ghz", "kbps", "mbps",
))
STOP = frozenset((                     # 흔한 기능어 — 줄째 번역되지 않았을 때 목록을 채우지 않게
    "the", "and", "for", "with", "from", "that", "this", "these", "those", "are", "was", "were", "been", "being",
    "have", "has", "had", "not", "but", "can", "could", "may", "might", "will", "would", "shall", "should", "must",
    "its", "their", "there", "than", "then", "into", "onto", "upon", "also", "such", "which", "who", "whom", "whose",
    "what", "when", "where", "while", "why", "how", "all", "any", "both", "each", "few", "more", "most", "other",
    "some", "only", "own", "same", "very", "per", "via", "about", "above", "below", "after", "before", "between",
    "during", "under", "over", "through", "within", "without", "our", "your", "his", "her", "they", "them", "you",
    "she", "him", "one", "two", "three", "use", "used", "using", "based", "shown", "show", "shows", "etc",
))
_LATIN_WORD = re.compile(r"(?<![0-9A-Za-z])[A-Za-z][A-Za-z'\-]*[A-Za-z](?![0-9A-Za-z])")
_HANGUL_WORD = re.compile(r"(?<![0-9A-Za-z가-힣])[가-힣]+(?![0-9A-Za-z가-힣])")
_LOWER_WORD = re.compile(r"[a-z][a-z'\-]*[a-z]")
_URLISH = ("://", "www.", "@")
_JOSA = re.compile(r"(?:에서|으로|에게|까지|부터|보다|처럼|은|는|이|가|을|를|의|에|로|와|과|도|만)$")   # 끝 조사 하나(정규식 — 화면 문구 아님)
_CHUNK = 400

_lock = threading.Lock()
_LAST: dict = {}                       # 결과 경로(str) → (엑셀 경로, 개수) — 끝 알림(`note_for`)이 한 번 읽고 지운다


# ── 낱말 ──
def base_form(w: str) -> str:
    """소문자 기본꼴 — 영어 복수만 합친다(pavements→pavement, studies→study, boxes→box, classes→class)."""
    s = w.lower().strip("'-")
    if len(s) > 4 and s.endswith("ies"):
        return s[:-3] + "y"
    if len(s) > 4 and s.endswith(("sses", "xes", "zes", "ches", "shes")):
        return s[:-2]
    if len(s) > 3 and s.endswith("s") and not s.endswith(("ss", "us", "is")):
        return s[:-1]
    return s


def _strip_josa(w: str) -> str:
    m = _JOSA.search(w)
    if m and m.start() >= MIN_HANGUL:
        return w[:m.start()]
    return w


def _latin_ok(w: str, src_lower: set) -> bool:
    if len(w) < MIN_LATIN:
        return False
    core = w.replace("'", "").replace("-", "")
    if core.isupper():                              # 약어(AASHTO·DCT)
        return False
    if w.lower() in UNITS or w.lower() in STOP:
        return False
    if core.islower():
        return True
    if core[0].isupper() and core[1:].islower():    # 첫 글자만 대문자 — 원문에 소문자로 나와야 보통 낱말
        return w.lower() in src_lower
    return False                                    # 대소문자 섞임(iPhone·McDonald)


def _tokens(text: str):
    for chunk in str(text or "").split():
        if any(u in chunk for u in _URLISH):
            continue
        yield chunk


def candidates(per_page, tr_pages, pair: str) -> dict:
    """번역문에 남은 원문 낱말 → {기본꼴: {꼴: 횟수}}. 번역하지 않는 줄(표·그림)은 보지 않는다."""
    out: dict = {}
    if pair == "en-ko":
        src_lower = set()
        for _pg, rows in per_page or ():
            for r in rows:
                if r.get("kind") not in SKIP_KINDS:
                    src_lower.update(_LOWER_WORD.findall(str(r.get("text", ""))))
        for _pg, rows in tr_pages or ():
            for r in rows:
                if r.get("kind") in SKIP_KINDS:
                    continue
                for chunk in _tokens(r.get("text", "")):
                    for w in _LATIN_WORD.findall(chunk):
                        w = w.strip("'-")
                        if _latin_ok(w, src_lower):
                            out.setdefault(base_form(w), {}).setdefault(w.lower(), 0)
                            out[base_form(w)][w.lower()] += 1
    else:
        for _pg, rows in tr_pages or ():
            for r in rows:
                if r.get("kind") in SKIP_KINDS:
                    continue
                for chunk in _tokens(r.get("text", "")):
                    for w in _HANGUL_WORD.findall(chunk):
                        w = _strip_josa(w)
                        if len(w) >= MIN_HANGUL:
                            out.setdefault(w, {}).setdefault(w, 0)
                            out[w][w] += 1
    return out


def known_keys(keys, lang: str, store=None) -> set:
    """사전(사용자·사전/용어집·자동 — 켜진 표제어)에 있는 정규화 키. 후보만 `IN (…)` 으로 묻는다(배경 스레드 전용 연결)."""
    from viewer.study.dict_store import DictStore
    col = "norm_en" if lang == "en" else "norm_ko"
    keys = sorted({k for k in keys if k})
    own = store is None
    found: set = set()
    if not keys:
        return found
    ds = DictStore() if own else store
    try:
        for i in range(0, len(keys), _CHUNK):
            part = keys[i:i + _CHUNK]
            q = f"SELECT DISTINCT {col} FROM dict_entry WHERE enabled=1 AND {col} IN ({','.join('?' * len(part))})"
            found.update(r[0] for r in ds.conn.execute(q, part))
    finally:
        if own:
            try:
                ds.close()
            except Exception:
                pass
    return found


def collect(per_page, tr_pages, pair: str, store=None) -> list:
    """미번역 단어 목록(적는 꼴) — 사전에 있는 낱말을 빼고 알파벳(한→영은 가나다) 순."""
    from viewer.study.dict_store import normalize_key
    cand = candidates(per_page, tr_pages, pair)
    if not cand:
        return []
    lang = "en" if pair == "en-ko" else "ko"
    keyset = set()
    for base, forms in cand.items():
        keyset.add(normalize_key(base))
        keyset.update(normalize_key(f) for f in forms)
    known = known_keys(keyset, lang, store)
    words = []
    for base, forms in cand.items():
        if normalize_key(base) in known or any(normalize_key(f) in known for f in forms):
            continue
        words.append(base if base in forms else max(forms.items(), key=lambda kv: (kv[1], -len(kv[0])))[0])
    return sorted(set(words), key=lambda w: (w.lower(), w))


# ── 파일 ──
def xlsx_path(result) -> Path:
    p = Path(result)
    return p.with_name(p.stem + tr(SUFFIX) + ".xlsx")


def write_xlsx(words, pair: str, dst) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = tr(SUFFIX).strip("_ ")[:31] or "words"
    fill = PatternFill("solid", fgColor="D9D9D9")
    for col, (h, w) in enumerate(zip(HEADS, (28, 24, 40, 40)), 1):
        c = ws.cell(row=1, column=col, value=tr(h))
        c.font = Font(bold=True)
        c.fill = fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = "A2"
    col = 1 if pair == "en-ko" else 2
    for i, w in enumerate(words, 2):
        ws.cell(row=i, column=col, value=w)
    tmp = str(dst) + ".part"
    wb.save(tmp)
    os.replace(tmp, str(dst))


def after_translate(per_page, tr_pages, pair: str, result, store=None):
    """번역 파일을 쓴 뒤(배경 스레드) — 엑셀을 쓰고 (경로|None, 개수). 0개면 지난 목록을 지운다. 예외를 내지 않는다.
    261205-64(§2.6.1, 결정 261205-61 J4 ④): 한국어 화면에서만 — 들이는 길(단어장 '용어집 가져오기')이 한국 전용(다국어 SOT §7)이라
    영어 화면에서는 쓸 데 없는 파일이었다. 만들지도 지우지도 않고 끝 알림 줄도 없다."""
    from viewer.i18n import korea_only_visible
    if not korea_only_visible():
        return (None, 0)
    dst = xlsx_path(result)
    try:
        words = collect(per_page, tr_pages, pair, store)
        if words:
            write_xlsx(words, pair, dst)
            out = (dst, len(words))
        else:
            try:
                if dst.exists():
                    os.remove(dst)
            except OSError:
                pass
            out = (None, 0)
    except Exception:                       # noqa: BLE001 — 번역 결과는 그대로, 엑셀만 없다
        out = (None, 0)
    with _lock:
        _LAST[str(result)] = out
    return out


def note_for(results) -> str:
    """끝 알림 한 줄 — 결과 경로들의 미번역 단어 엑셀(없으면 '')."""
    with _lock:
        # 261205-64(점검 261205-61 L13): 읽은 것은 지운다 — 결과 경로마다 쌓이고 지우지 않았다(끝 알림이 한 번 읽는다)
        got = [_LAST.pop(str(r), None) for r in results if r]
    got = [g for g in got if g and g[0]]
    if not got:
        return ""
    if len(got) == 1:
        return tr(NOTE_ONE).format(n=got[0][1], name=Path(got[0][0]).name)
    return tr(NOTE_MANY).format(n=sum(g[1] for g in got), files=len(got))


def with_note(msg: str, results) -> str:
    """알림 글의 첫 줄 바로 아래에 미번역 단어 줄을 넣는다(없으면 그대로)."""
    note = note_for(results)
    if not note:
        return msg
    head, sep, rest = msg.partition("\n")
    return head + "\n" + note + (sep + rest if sep else "")
