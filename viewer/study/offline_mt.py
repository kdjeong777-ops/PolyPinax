"""오프라인 번역(API 없음) — OPUS-MT tc-big(Marian) + CTranslate2 int8 (텍스트 창 SOT §11, 261202-1).

- 모델 둘(영→한·한→영)은 **설치 폴더\\mt\\** 에 있다 — 설치본·휴대용·업그레이드에 함께 든다(릴리스 SOT §14.5, 사용자 결정 261202
  '별도 판을 만들지 말고 지금 설치본·업그레이드에'). 개발 실행은 `public\\mt\\`(git 무시).
- 엔진(ctranslate2·sentencepiece)은 앱 묶음에 든다. 없거나 모델이 없으면 번역창이 '번역 모델이 없습니다' 를 보인다.
- ★ 모델 싣기·번역은 **배경 스레드에서만**(응답성 SOT §4.8 과 같은 규칙). `Engine` 은 메인 스레드에서 부르면 예외를 던진다.
- 단어장(dict.db) 용어는 **자리표시**로 끼운다 — 원문의 용어를 `[n]` 으로 바꿔 번역한 뒤 되돌린다. 자리표시가 하나라도 사라지면
  그 문장은 용어집 없이 다시 번역한다(OPUS 원문 어휘에 한글이 없어 한국어를 바로 넣으면 ⁇ 가 나온다 — 실측 `_review\\기획\\번역창 오프라인 번역.md`).
"""
from __future__ import annotations

import re
import threading
from collections import OrderedDict
from pathlib import Path

# ── 모델(고정) — 바꾸면 SOT §11 표·릴리스 SOT §14.5·Licenses.txt 도 함께 ──
MODELS = {
    "en-ko": "opus-mt-tc-big-en-ko",
    "ko-en": "opus-mt-tc-big-ko-en",
}
MODEL_FILES = ("model.bin", "config.json", "source.spm", "target.spm")
ENGINE_NAME = "OPUS-MT tc-big (CC-BY 4.0) · CTranslate2 int8"
PAIRS = ("en-ko", "ko-en")
# 모델 묶음 — 우리 `components` 릴리스 사본(자연 음성과 같은 길, 릴리스 SOT §14.5 U16). 두 모델 폴더 + 출처 표시 NOTICE.
#   만드는 법: scripts/make_mt_bundle.py(공식 Marian zip → int8). 묶음을 다시 만들면 이 해시·크기도 같은 커밋에서 고친다.
MT_ARCHIVE = "polypdf-mt-opus-tc-big-int8-20220728.zip"
MT_SHA256 = "92cd8dbcc4d2abd1fd266592b87c67dd7566215d631b0ef644ac4f1b594c1241"   # make_mt_bundle.py 가 알려 준 값(2026-12-02)
MT_BYTES = 443766939
NOTICE = "NOTICE-OPUS-MT.txt"   # 출처 표시(CC-BY 4.0) — 묶음 맨 위, 다 풀었다는 표시도 겸한다

# ── 번역 설정 — 실측(이 PC 8코어): 스레드 2·4·8 차이 작음, 문단당 0.3~0.4초(스레드 4) ──
THREADS = 4
BEAM = 4
MAX_DECODE = 400                # 토큰 — 문장 하나의 상한(긴 문장은 아래에서 쪼갠다)
MAX_SRC_TOKENS = 250            # 이보다 긴 문장은 ; , 에서 쪼개 번역한다
MAX_TERMS = 9                   # 한 문장에서 맞춰 볼 단어장 용어 상한
TERM_NBEST = 4                  # 용어만 따로 번역한 후보 수 — 문장 속 꼴이 1등 후보와 다를 때가 많다
CACHE_MAX = 4000                # (방향, 문장, 용어) → 번역 기억 수
IDLE_UNLOAD_S = 300             # 이만큼 안 쓰면 모델을 놓는다(상주 약 +400MB)

_HANGUL = re.compile(r"[가-힣]")
_LATIN = re.compile(r"[A-Za-z]")
_LETTER = re.compile(r"[A-Za-z가-힣]")


def mt_dir() -> Path:
    from viewer.updater import install_dir
    return install_dir() / "mt"


def model_dir(pair: str) -> Path:
    return mt_dir() / MODELS[pair]


def model_ready(pair: str, d: Path | None = None) -> bool:
    d = Path(d) if d is not None else model_dir(pair)
    try:
        return all((d / n).is_file() for n in MODEL_FILES)
    except OSError:
        return False


def engine_importable() -> bool:
    """ctranslate2·sentencepiece 가 있는가 — 싣지 않고 찾기만(빠르다)."""
    import importlib.util
    try:
        return (importlib.util.find_spec("ctranslate2") is not None
                and importlib.util.find_spec("sentencepiece") is not None)
    except Exception:
        return False


def detect_pair(texts) -> str:
    """글 묶음의 언어로 방향을 고른다 — 한글이 라틴 글자보다 많으면 한→영, 라틴이 있으면 영→한, 둘 다 없으면 ''."""
    h = l = 0
    for t in texts or ():
        s = str(t or "")
        h += len(_HANGUL.findall(s))
        l += len(_LATIN.findall(s))
    if h == 0 and l == 0:
        return ""
    return "ko-en" if h >= l else "en-ko"


def needs_translation(text: str, pair: str) -> bool:
    """옮길 글자가 있는가 — 숫자·기호뿐이거나 이미 목표 언어뿐인 줄은 그대로 둔다."""
    s = str(text or "")
    if not _LETTER.search(s):
        return False
    if pair == "en-ko":
        return bool(_LATIN.search(s))
    return bool(_HANGUL.search(s))


# ── 문장 나누기 ──
_ABBR = ("e.g.", "i.e.", "etc.", "et al.", "Fig.", "Figs.", "Eq.", "Eqs.", "No.", "Nos.", "Vol.", "pp.", "p.",
         "Dr.", "Mr.", "Ms.", "Prof.", "approx.", "vs.", "cf.", "Ref.", "Refs.", "Tab.", "Sec.", "Ch.", "U.S.", "St.")
_SPLIT = re.compile(r"(?<=[.!?。])[\"'”’)\]]*\s+(?=[\"'“‘(\[]?[A-Z0-9가-힣])")


def split_sentences(text: str) -> list[str]:
    s = " ".join(str(text or "").split())
    if not s:
        return []
    parts = _SPLIT.split(s)
    out: list[str] = []
    for p in parts:
        if out and any(out[-1].endswith(a) for a in _ABBR):
            out[-1] = out[-1] + " " + p          # 약어 뒤에서 자른 것은 되붙인다
        else:
            out.append(p)
    return [p for p in out if p.strip()]


# ── 단어장 용어 맞추기 ──
def glossary_terms(store) -> list[tuple[str, str]]:
    """dict.db 에서 번역에 끼울 (영, 한) 쌍 — 사용자 사전은 모두, 그 밖은 여러 낱말 용어만(한 낱말 큰 사전이
    문장을 조각내지 않게). 긴 것부터. 배경 스레드에서 자기 `DictStore()` 로 부른다."""
    if store is None:
        return []
    try:
        rows = store.all_terms()
    except Exception:
        return []
    from viewer.study.glossary_build import _primary_ko
    seen: set = set()
    out: list[tuple[str, str]] = []
    # 261211-20(SOT §11.1 '단어장 용어'): 한국어 말마다 출처 순위가 가장 앞선 출처 — (출처, 그 출처의 영어들). 한→영은 그 출처에
    #   영어가 하나뿐이고 그 항목일 때만 쓴다(건설 사전 `채움재 = car stopper` 가 전문사전 `채움재 = Filler` 를 앞질렀다)
    first: dict = {}
    for r in rows:                   # rows 는 출처 순위대로(`DictStore._LAYER_ORDER`)
        en = (r.get("term_en") or "").strip()
        ko = _primary_ko((r.get("term_ko") or "").strip())
        if not en or not ko or not _HANGUL.search(ko):
            continue
        sid = r.get("source_id")
        got = first.setdefault(ko, (sid, set()))
        if got[0] == sid:
            got[1].add(en.lower())
    for r in rows:
        en = (r.get("term_en") or "").strip()
        ko = _primary_ko((r.get("term_ko") or "").strip())
        if not en or not ko or len(en) < 3:
            continue
        if not _HANGUL.search(ko):
            continue                 # 261211-14(SOT §11.1 '단어장 용어'): 한국어 쪽에 한글이 없는 말(`1`)은 한→영 용어가 못 된다
        kind = (r.get("src_kind") or "")
        if kind != "user" and " " not in en:
            continue
        k = en.lower()
        if k in seen:
            continue
        seen.add(k)
        t = Term((en, ko))
        claim = first.get(ko)
        t.ko_en = bool(claim) and claim[0] == r.get("source_id") and claim[1] == {k}
        out.append(t)
    out.sort(key=lambda t: -len(t[0]))
    return out


class Term(tuple):
    """`glossary_terms` 의 (영, 한) — `ko_en` 이 거짓이면 한→영에는 쓰지 않는다(261211-20, SOT §11.1 '단어장 용어')."""
    ko_en = True


_HANGUL = re.compile(r"[가-힣]")


def _term_re(term: str, pair: str):
    if pair == "en-ko":
        return re.compile(r"(?<![A-Za-z])" + re.escape(term) + r"(?:s|es)?(?![A-Za-z])", re.I)
    # 261211-14(SOT §11.1 '단어장 용어', 사용자 결정 '낱말 첫머리만'): 한국어 용어는 낱말 첫머리에서만 — 앞에 한글·숫자·라틴
    #   글자가 붙으면 걸지 않는다(`우선적` 속 `선적`). 뒤의 조사는 그대로 둔다. 끝이 숫자·라틴 글자면 같은 갈래가 뒤에 붙어도 걸지 않는다
    tail = term[-1:]
    after = r"(?![0-9])" if tail.isdigit() else (r"(?![A-Za-z])" if tail.isascii() and tail.isalpha() else "")
    return re.compile(r"(?<![가-힣0-9A-Za-z])" + re.escape(term) + after)


def terms_in(text: str, terms, pair: str) -> list[tuple[str, str]]:
    """원문에 나오는 용어 → [(원문 쪽 용어, 목표 언어 용어)], 긴 것부터, `MAX_TERMS` 까지.
    긴 용어에 덮인 짧은 용어(`asphalt` ⊂ `reclaimed asphalt pavement`)는 뺀다."""
    out: list[tuple[str, str]] = []
    if not terms:
        return out
    s = str(text or "")
    low = s.lower()
    taken: list[tuple[int, int]] = []
    for t in terms:
        if len(out) >= MAX_TERMS:
            break
        en, ko = t[0], t[1]
        if pair == "ko-en" and not getattr(t, "ko_en", True):
            continue                 # 261211-20: 이 한국어 말은 앞 순위 출처가 정한다
        src, dst = (en, ko) if pair == "en-ko" else (ko, en)
        if (src.lower() if pair == "en-ko" else src) not in (low if pair == "en-ko" else s):
            continue
        m = _term_re(src, pair).search(s)
        if not m or any(a <= m.start() < b for a, b in taken):
            continue
        taken.append((m.start(), m.end()))
        out.append((src, dst))
    return out


TAG = "ZQX"                      # 자리표시 = 약어 꼴(ZQXA·ZQXB…) — 모델이 고유명처럼 그대로 옮긴다(실측 6/6). `[n]` 은 문장 첫머리에서 엉뚱한 글을 낳았다


def protect(text: str, found, pair: str) -> tuple[str, dict]:
    """`terms_in` 이 찾은 용어를 자리표시로 → (바꾼 글, {자리표시: 목표 언어 용어})."""
    slots: dict = {}
    s = str(text or "")
    for src, dst in found:
        tag = TAG + chr(65 + len(slots))
        s2 = _term_re(src, pair).sub(tag, s)
        if s2 != s:
            s = s2
            slots[tag] = dst
    return s, slots


def restore(out: str, slots: dict, pair: str) -> str | None:
    """번역의 자리표시를 용어로(한국어면 조사도 맞춘다). 하나라도 사라졌거나 낯선 자리표시가 남으면 None."""
    if not slots:
        return out
    s = out
    for tag in slots:
        if tag not in s:
            return None
    for tag in sorted(slots, reverse=True):
        dst = slots[tag]
        parts = s.split(tag)
        buf = parts[0]
        for p in parts[1:]:
            buf += dst + (_fix_josa(dst, p) if pair == "en-ko" else p)
        s = buf
    if TAG.lower() in s.lower():
        return None
    return s


# ── 261203-10(텍스트 창 SOT §11.1 '모르는 글자·수식'·'그림·표 번호') ──
SYM_TAG = "ZQY"                  # 모르는 글자 낱말의 자리표시 — 용어(ZQX…)와 다른 이름
SUPSUB = frozenset("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎" + "".join(map(chr, range(0x2460, 0x2474))))   # 위·아래 첨자·원 숫자 ①~⑳(261211-14, SOT §11.1 '모르는 글자')
UNK_OUT = "⁇"               # sentencepiece 가 <unk> 를 옮기는 글자 ⁇
_WORD3 = re.compile(r"[A-Za-z]{3,}")
# 내장 용어(단어장보다 낮은 순위) — 번호가 붙은 그림·표·식. (원문 정규식, 영→한 바꿀 말, 한→영 바꿀 말)
# 261204-47(SOT §11.1 '번호 꼴', 사용자 결정 '번호 꼴만 넓힘'): 6·6a·3-2·2.3·A.1·S1·로마 숫자 IV — 대소문자를 가린다(라벨만 무관)
NUM = r"(?:[A-Z][.\-]?)?\d+(?:[.\-–]\d+)*[a-z]?(?![A-Za-z])|[IVX]{1,6}(?![A-Za-z])"
BUILTIN_EN_KO = ((re.compile(r"\b(?i:Figure|Fig\.)\s*(" + NUM + ")"), "그림 {0}"),
                 (re.compile(r"\b(?i:Table)\s*(" + NUM + ")"), "표 {0}"),
                 (re.compile(r"\b(?i:Equation|Eq\.)\s*\(?(" + NUM + r")\)?"), "식 {0}"))
BUILTIN_KO_EN = ((re.compile(r"그림\s*(" + NUM + ")"), "Figure {0}"),
                 (re.compile(r"(?<![가-힣])표\s*(" + NUM + ")"), "Table {0}"),
                 (re.compile(r"(?<![가-힣])식\s*\(?(" + NUM + r")\)?"), "Eq. {0}"))

# 261211-14(SOT §11.1 '각주 머리', 사용자 결정 `[Note 1]`): 각주 머리는 늘 같은 꼴 — 줄 첫머리는 떼고(`note_head`), 줄 가운데는 내장 용어
NOTE_KO = r"[【\[〔]\s*주\s*(\d+)\s*[】\]〕]"
NOTE_EN = r"[【\[〔]\s*(?i:note)\s*(\d+)\s*[】\]〕]"
NOTE_FMT = {"ko-en": "[Note {0}]", "en-ko": "【주{0}】"}
_NOTE_HEAD = {"ko-en": re.compile(r"^\s*" + NOTE_KO + r"\s*(.*)$", re.S),
              "en-ko": re.compile(r"^\s*" + NOTE_EN + r"\s*(.*)$", re.S)}
BUILTIN_EN_KO = BUILTIN_EN_KO + ((re.compile(NOTE_EN), NOTE_FMT["en-ko"]),)
BUILTIN_KO_EN = BUILTIN_KO_EN + ((re.compile(NOTE_KO), NOTE_FMT["ko-en"]),)


def note_head(text: str, pair: str):
    """줄 첫머리 각주 머리 → (목표 언어 머리, 나머지 글) / 아니면 None."""
    m = _NOTE_HEAD[pair].match(str(text or ""))
    if not m:
        return None
    return NOTE_FMT[pair].format(m.group(1)), m.group(2).strip()


_SPACED_KO = re.compile(r"\s*[가-힣](?:\s+[가-힣])+\s*")


def unspace_head(text: str) -> str:
    """글자 사이를 띄운 한글 머리(`해    설`·`목  차`) → `해설` / 아니면 그대로.
    줄이 한 글자 한글 낱말 둘 이상뿐일 때만(261211-19, 텍스트 창 SOT §11.1 '글자 사이를 띄운 머리')."""
    s = str(text or "")
    return "".join(s.split()) if _SPACED_KO.fullmatch(s) else s


def line_head(text: str, pair: str):
    """번역 전에 뗄 줄 첫머리 → (붙일 머리, 나머지 글) / 없으면 None.
    각주 머리는 목표 언어 꼴로(261211-14), 글머리표·번호는 그대로(261211-15, 텍스트 창 SOT §11.1 — `text_regions.list_head`)."""
    got = note_head(text, pair)
    if got is not None:
        return got
    from viewer.text_regions import list_head
    return list_head(text)

# 261204-47(SOT §11.1 '캡션 머리', 사용자 지시 '그림 6. ㅇㅇㅇ, 표9. ㅇㅇㅇ'): 줄 첫머리 라벨 + 번호는 번역 전에 뗀다
_CAP_SEP = r"(\s*[.:：—–\-]\s*|\s+|\s*$)"
# 261205-56(텍스트 창 SOT §3.3.2 '라벨 목록은 낱말 목록 하나에서', 점검 261205-47 M2): 라벨은 텍스트 창 낱말 목록에서 —
#   여기는 번역 길만 받는 복수형(`Figures`·`Figs.`·`Tables`)만 덧붙인다. 종전 사본은 `부표` 가 빠져 있었다.
from viewer.text_regions import (CAP_LABELS_TABLE as _LT, CAP_LABELS_FIG as _LF, CAP_LABELS_KO as _LKO,   # noqa: E402
                                 CAP_LABEL_KIND as _LKIND, label_alt as _label_alt)
_EN_TAB = {w.lower() for w in _LT if w.isascii()} | {"tables"}
_EN_ALL = _EN_TAB | {w.lower() for w in _LF if w.isascii()} | {"figures", "figs."}
_CAP_EN = re.compile(r"^\s*((?i:" + _label_alt(_EN_ALL)[3:-1] + r"))\s*(" + NUM + ")" + _CAP_SEP + r"(.*)$", re.S)
_CAP_KO = re.compile(r"^\s*(" + _label_alt(_LKO)[3:-1] + r")\s*(" + NUM + ")" + _CAP_SEP + r"(.*)$", re.S)


def _cap_ko_label(lab: str) -> str:
    """영문 라벨 → 한글 머리 라벨(표·사진·도표·그림)."""
    k = lab.lower()
    return "표" if k in _EN_TAB else _LKIND.get(k, "그림")


def _cap_en_label(lab: str) -> str:
    """한글 라벨 → 영문 머리 라벨(Table·Photo·Chart·Figure)."""
    if lab in _LT:
        return "Table"
    kind = _LKIND.get(lab)
    return next((k.capitalize() for k, v in _LKIND.items() if v == kind and k.isascii()), "Figure") if kind else "Figure"
# 261205-41(텍스트 창 SOT §3.3.2 '라벨·조사도 한 곳'): 번호 뒤 조사 목록은 텍스트 창 상수 하나
from viewer.text_regions import CAP_PARTICLE as _CAP_PARTICLE   # noqa: E402
_KO_PARTICLE = re.compile(r"^" + _CAP_PARTICLE + r"(?![가-힣])")


def caption_head(text: str, pair: str):
    """줄 첫머리 캡션 라벨·번호 → (목표 언어 라벨, 번호, 나머지 제목) / 캡션이 아니면 None.
    캡션: 번호 뒤 구분 기호(. : — – -)·제목 없음·라벨 대문자(TABLE)·제목 첫 글자 대문자. 'Figure 6 shows …' 는 문장(None)."""
    s = str(text or "")
    if pair == "en-ko":
        m = _CAP_EN.match(s)
        if not m:
            return None
        lab, num, sep, rest = m.group(1), m.group(2), m.group(3), m.group(4).strip()
        if not (sep.strip() or not rest or (lab.isupper() and len(lab) > 1) or rest[:1].isupper()):
            return None
        return _cap_ko_label(lab), num, rest
    m = _CAP_KO.match(s)
    if not m:
        return None
    lab, num, sep, rest = m.group(1), m.group(2), m.group(3), m.group(4).strip()
    if not sep.strip() and rest and _KO_PARTICLE.match(rest):
        return None                                  # '표 3 에서 보듯' — 문장
    return _cap_en_label(lab), num, rest


def is_formula(text: str, pair: str) -> bool:
    """글 낱말이 없는 수식 줄인가 — 영→한에서 3글자 이상 라틴 낱말(`_WORD3`)이 없으면(`Δh(t) = h1 − h0`). 번역하지 않고 그대로."""
    if pair != "en-ko":
        return False
    return not _WORD3.search(str(text or ""))


def protect_builtin(text: str, pair: str, start: int) -> tuple[str, dict]:
    """그림·표·식 번호를 자리표시로(용어 자리표시 뒤 번호부터). → (글, {자리표시: 바꿀 말})."""
    slots: dict = {}
    s = str(text or "")
    rules = BUILTIN_EN_KO if pair == "en-ko" else BUILTIN_KO_EN
    for rx, fmt in rules:
        def _sub(m, fmt=fmt):
            tag = TAG + chr(65 + start + len(slots))
            slots[tag] = fmt.format(m.group(1))
            return tag
        if start + len(slots) >= 26:
            break
        s = rx.sub(_sub, s)
    return s, slots


def protect_symbols(text: str, unknown) -> tuple[str, dict]:
    """모델이 모르는 글자(`unknown(ch)` 가 참)가 든 띄어쓰기 낱말을 통째로 `ZQYA…` 로 → (글, {자리표시: 원래 낱말})."""
    slots: dict = {}
    out = []
    for tok in re.split(r"(\s+)", str(text or "")):
        if tok and not tok.isspace() and any(unknown(c) for c in tok) and len(slots) < 26:
            # 앞뒤 문장부호는 밖에 둔다 — `Δh(t).` 의 마침표까지 감추면 문장 끝을 잃어 번역이 무너졌다(실측)
            #   261211-14: 끝에 붙은 한글(`>10⁷인` 의 `인`)도 밖에 — 모델이 옮기게(영어 번역에 한글이 남지 않게)
            m = re.match(r"^([\"'“‘(\[]*)(.*?)([가-힣]*[.,;:!?\"'”’]*)$", tok)
            lead, core, trail = (m.group(1), m.group(2), m.group(3)) if m else ("", tok, "")
            if not core or not any(unknown(c) for c in core):
                out.append(tok)
                continue
            tag = SYM_TAG + chr(65 + len(slots))
            slots[tag] = core
            out.append(lead + tag + trail)
        else:
            out.append(tok)
    return "".join(out), slots


def restore_symbols(out: str, slots: dict) -> str | None:
    """`ZQY…` 를 원래 낱말로. 하나라도 사라졌으면 None."""
    if not slots:
        return out
    for tag in slots:
        if tag not in out:
            return None
    s = out
    for tag in sorted(slots, reverse=True):
        s = s.replace(tag, slots[tag])
    if SYM_TAG.lower() in s.lower():
        return None
    return s


def fix_unknown(out: str, src_words: list) -> str:
    """남은 `⁇` — 원문의 모르는 글자 낱말과 개수가 같으면 차례대로 그 낱말로, 아니면 지운다(자리표시가 사라졌을 때의 물러설 길)."""
    if UNK_OUT not in out:
        return out
    parts = out.split(UNK_OUT)
    if len(parts) - 1 == len(src_words):
        buf = parts[0]
        for w, p in zip(src_words, parts[1:]):
            buf += w + p
        return re.sub(r"\s{2,}", " ", buf).strip()
    return re.sub(r"\s{2,}", " ", out.replace(UNK_OUT, "")).strip()


def apply_terms(out: str, found, rendered: dict, pair: str) -> str:
    """번역 `out` 에서 모델이 그 용어를 옮긴 꼴(`rendered[원문 용어]` — 용어만 따로 번역한 것)을 찾아 사전의 말로 바꾼다.
    찾지 못하면 그대로 둔다 — 문장을 깨뜨리지 않는다(261202-1 실측: `[n]` 자리표시는 문장 첫머리에서 엉뚱한 글을 낳았다)."""
    s = out
    for src, dst in found:
        if dst in s or (pair == "ko-en" and dst.lower() in s.lower()):
            continue
        cands = rendered.get(src) or ()
        if isinstance(cands, str):
            cands = (cands,)
        hit, r = -1, ""
        for c in sorted({str(c).strip().rstrip(".。") for c in cands}, key=len, reverse=True):
            if len(c) < 2:
                continue
            hit = s.find(c) if pair == "en-ko" else s.lower().find(c.lower())
            if hit >= 0:
                r = c
                break
        if hit < 0:
            continue
        tail = s[hit + len(r):]
        if pair == "en-ko":
            tail = _fix_josa(dst, tail)
        s = s[:hit] + dst + tail
    return s


# 한국어 조사 맞추기 — 자리에 넣은 용어의 끝소리(받침)에 따라
_JOSA = (("을", "를"), ("은", "는"), ("이", "가"), ("과", "와"), ("으로", "로"))
_JOSA_ALONE = ("이", "가")      # 이것은 뒤가 한글이 아닐 때만 조사로 본다('이다'·'가지' 를 건드리지 않게)


def _has_batchim(word: str) -> bool | None:
    w = str(word or "").rstrip()
    if not w:
        return None
    c = w[-1]
    if "가" <= c <= "힣":
        return (ord(c) - 0xAC00) % 28 != 0
    if c.isdigit():
        return c in "013678"
    return None


def _fix_josa(term: str, tail: str) -> str:
    """`term` 바로 뒤 `tail` 의 첫 조사를 받침에 맞게."""
    b = _has_batchim(term)
    if b is None:
        return tail
    cands = sorted(((c, pair) for pair in _JOSA for c in pair), key=lambda x: -len(x[0]))
    for cand, (with_b, without_b) in cands:
        if not tail.startswith(cand):
            continue
        nxt = tail[len(cand):len(cand) + 1]
        if cand in _JOSA_ALONE and nxt and "가" <= nxt <= "힣":
            continue
        want = with_b if b else without_b
        last = term.rstrip()[-1:]
        if with_b == "으로" and b and "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 == 8:
            want = "로"            # ㄹ 받침 + 로
        return want + tail[len(cand):]
    return tail


def _on_main_thread() -> bool:
    try:
        from PyQt6.QtCore import QCoreApplication, QThread
        app = QCoreApplication.instance()
        return app is not None and QThread.currentThread() is app.thread()
    except Exception:
        return False


_SHARED: dict = {}                  # 방향 → [(Translator, sp_src, sp_tgt, eos), 참조 수] — 261204-1(텍스트 창 SOT §11.2 '모델 하나')
_SHARED_LOCK = threading.Lock()


def _acquire(pair: str, build):
    """방향 모델을 앱에 하나만 — 번역창 일꾼·Word 저장이 같은 Translator 를 함께 쓴다(CTranslate2 Translator 는 여러
    스레드가 불러도 된다 — inter_threads=1 이라 차례로). 싣기는 잠금 안에서(같은 방향을 둘이 함께 싣지 않게)."""
    with _SHARED_LOCK:
        ent = _SHARED.get(pair)
        if ent is None:
            ent = [build(), 0]
            _SHARED[pair] = ent
        ent[1] += 1
        return ent[0]


def _release(pair: str) -> None:
    with _SHARED_LOCK:
        ent = _SHARED.get(pair)
        if ent is not None:
            ent[1] -= 1
            if ent[1] <= 0:
                del _SHARED[pair]            # 마지막으로 쓰던 쪽이 놓았다 — 모델 메모리를 돌려준다


def shared_pairs() -> dict:
    """지금 실어 둔 방향과 참조 수(검사·진단용)."""
    with _SHARED_LOCK:
        return {p: e[1] for p, e in _SHARED.items()}


def translate_styled(eng, text: str, pair: str, terms=(), style=None) -> str:
    """261211-93(PDF 번역·요약 SOT §7.1): 번역 길 한 곳 — `eng.translate_text` 뒤 영→한이면 말투를 고친다.
    `style` = (소설, 따옴표 안 시작)(`ko_style.row_styles` 가 원문 줄로 셈한 것), 없으면 소설 아님.
    번역 기억은 모델 출력 그대로라 옛 기억도 새 말투로 나온다."""
    out = eng.translate_text(text, pair, terms)
    if pair == "en-ko" and isinstance(out, str):
        from viewer.study import ko_style
        novel, in_quote = (tuple(style) + (False, False))[:2] if style else (False, False)
        out = ko_style.fix(out, bool(novel), bool(in_quote))
    return out


class Engine:
    """모델 싣기·번역 — **배경 스레드 전용**. 한 객체는 한 스레드에서만 쓴다. 모델(Translator)은 방향마다 앱에 하나(`_acquire`)."""

    def __init__(self, threads: int = THREADS, memory="default"):
        self._threads = int(threads)
        self._tr: dict = {}          # 방향 → (Translator, sp_src, sp_tgt)
        self._cache: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        # 261203-15(SOT §11.8): 메모리 기억 아래 둘째 층 — 앱을 다시 켜도 남는 번역 기억 DB. None 이면 쓰지 않는다
        if memory == "default":
            try:
                from viewer.study import mt_memory
                memory = mt_memory.default()
            except Exception:
                memory = None
        self.memory = memory
        self.remember = True         # False 면 새 번역을 DB 에 남기지 않는다(열기 암호 PDF — SOT §11.8)

    def _guard(self):
        if _on_main_thread():
            raise RuntimeError("offline_mt.Engine 은 메인 스레드에서 부르지 않는다(응답성 SOT)")

    def loaded(self) -> list[str]:
        return list(self._tr)

    def unload(self):
        with self._lock:
            pairs = list(self._tr)
            self._tr.clear()
        for p in pairs:
            _release(p)

    def __del__(self):
        try:
            self.unload()                    # 놓지 않고 버려진 Engine 이 공용 모델을 붙들지 않게
        except Exception:
            pass

    def _load(self, pair: str):
        self._guard()
        got = self._tr.get(pair)
        if got is not None:
            return got
        got = _acquire(pair, lambda: self._build(pair))
        self._tr[pair] = got
        return got

    def _build(self, pair: str):
        d = model_dir(pair)
        if not model_ready(pair, d):
            raise FileNotFoundError(str(d))
        import ctranslate2
        import sentencepiece as spm
        tr_ = ctranslate2.Translator(str(d), device="cpu", compute_type="int8",
                                     inter_threads=1, intra_threads=self._threads)
        sp_s = spm.SentencePieceProcessor(model_file=str(d / "source.spm"))
        sp_t = spm.SentencePieceProcessor(model_file=str(d / "target.spm"))
        # Marian 변환본은 엔진이 원문 끝에 </s> 를 스스로 붙인다(config add_source_eos) — 또 붙이면 번역이 무너진다(261202-1 실측)
        try:
            import json
            auto_eos = bool(json.loads((d / "config.json").read_text(encoding="utf-8")).get("add_source_eos"))
        except (OSError, ValueError):
            auto_eos = False
        return (tr_, sp_s, sp_t, [] if auto_eos else ["</s>"])

    def _raw(self, pair: str, sents: list[str], nbest: int = 1) -> list:
        """문장 묶음을 그대로 번역(용어·기억 없이). nbest>1 이면 글마다 후보 튜플."""
        if not sents:
            return []
        tr_, sp_s, sp_t, eos = self._load(pair)
        toks = []
        for s in sents:
            t = sp_s.encode(s, out_type=str)
            toks.append(t[:MAX_SRC_TOKENS * 2] + eos)
        res = tr_.translate_batch(toks, beam_size=max(BEAM, nbest), max_decoding_length=MAX_DECODE,
                                  num_hypotheses=nbest)
        if nbest > 1:
            return [tuple(sp_t.decode(h).strip() for h in r.hypotheses) for r in res]
        return [sp_t.decode(r.hypotheses[0]).strip() for r in res]

    def _pieces(self, pair: str, sent: str) -> list[str]:
        """너무 긴 문장은 ; , 에서 쪼갠다."""
        sp_s = self._load(pair)[1]
        if len(sp_s.encode(sent)) <= MAX_SRC_TOKENS:
            return [sent]
        out, cur = [], ""
        for chunk in re.split(r"(?<=[;,])\s+", sent):
            if cur and len(sp_s.encode(cur + " " + chunk)) > MAX_SRC_TOKENS:
                out.append(cur)
                cur = chunk
            else:
                cur = (cur + " " + chunk).strip()
        if cur:
            out.append(cur)
        return out

    def translate_text(self, text: str, pair: str, terms=()) -> str:
        """한 줄(문단·표 칸)을 번역한다. 표 줄(`" | "`)은 칸마다. 말투는 고치지 않는다 — 번역 길은 `translate_styled` 로."""
        self._guard()
        if " | " in text:
            return " | ".join(self.translate_text(c, pair, terms) if needs_translation(c, pair) else c
                              for c in text.split(" | "))
        if not needs_translation(text, pair):
            return text
        if pair == "ko-en":
            text = unspace_head(text)                # 261211-19: `해    설` → `해설`(종전 `Do it.`)
        note = line_head(text, pair)                 # 261211-14·-15: 각주 머리·글머리표·번호는 모델에 보내지 않는다
        if note is not None:
            head, rest = note
            if not rest:
                return head
            body = self.translate_text(rest, pair, terms) if needs_translation(rest, pair) else rest
            return f"{head} {body.strip()}".strip()
        cap = caption_head(text, pair)
        if cap is not None:
            # 261204-47(SOT §11.1 '캡션 머리'): 라벨·번호는 모델에 보내지 않는다 — 'Figure 6.' 을 한 문장으로 떼어
            #   '그림 6입니다.' 가 나왔고, 'TABLE 9 …' 는 번호가 문장 가운데로 옮겨졌다(사용자 캡처)
            lab, num, rest = cap
            head = f"{lab} {num}."
            if not rest:
                return head
            body = self.translate_text(rest, pair, terms) if needs_translation(rest, pair) else rest
            body = body.strip()
            if body.endswith(".") and not body.endswith(".."):
                body = body[:-1].rstrip()                # 제목 끝 마침표 하나는 뺀다('그림 6. 재료 특성 시험')
            return f"{head} {body}" if body else head
        if is_formula(text, pair):
            return text                                  # 261203-10: 수식 줄은 그대로(SOT §11.1)
        sents = []
        for s in split_sentences(text):
            sents.extend(self._pieces(pair, s))
        unknown = self._unknown_fn(pair)
        outs: list = [None] * len(sents)
        idx, srcs, slot_list, sym_words = [], [], [], []
        for i, s in enumerate(sents):
            if is_formula(s, pair):
                outs[i] = s
                continue
            found = terms_in(s, terms, pair)
            p, sl = protect(s, found, pair)                         # 단어장 용어(ZQXA…)
            p, sl_b = protect_builtin(p, pair, len(sl))             # 내장 그림·표·식 번호(ZQX 다음 글자)
            p, sl_s = protect_symbols(p, unknown)                   # 모르는 글자 낱말(ZQYA…)
            idx.append(i); srcs.append(p); slot_list.append((found, {**sl, **sl_b}, sl_s))
            sym_words.append(list(sl_s.values()) or [w for w in s.split() if any(unknown(c) for c in w)])
        got = self._cached(pair, srcs)                              # 기억에 있으면 바로
        bad = []
        for k, (i, o) in enumerate(zip(idx, got)):
            found, sl, sl_s = slot_list[k]
            r = restore_symbols(o, sl_s)
            r = restore(r, sl, pair) if r is not None else None
            if r is None:
                bad.append(k)
            else:
                outs[i] = fix_unknown(r, sym_words[k])
        if bad:
            # 자리표시가 사라진 문장 — 용어 없이 옮기고, 모델이 그 용어를 옮긴 꼴(후보 몇 개)을 찾아 바꾼다.
            #   모르는 글자는 남은 ⁇ 를 원문 낱말로 되돌린다(261203-10)
            plain = self._cached(pair, [sents[idx[k]] for k in bad])
            words = sorted({src for k in bad for src, _d in slot_list[k][0]})
            rendered = dict(zip(words, self._cached(pair, words, TERM_NBEST))) if words else {}
            for k, o in zip(bad, plain):
                outs[idx[k]] = fix_unknown(apply_terms(o, slot_list[k][0], rendered, pair), sym_words[k])
        return " ".join(o for o in outs if o)

    def _unknown_fn(self, pair: str):
        """261203-10: 이 방향 모델이 모르는 글자인가 — ASCII·한글이 아니고 원문·번역 sentencepiece 어느 쪽이든 낱 조각이 없는 것."""
        _tr, sp_s, sp_t, _eos = self._load(pair)
        memo: dict = {}

        def unknown(c: str) -> bool:
            if c in memo:
                return memo[c]
            if c in SUPSUB:
                memo[c] = True       # 261211-14: 어휘가 보통 숫자로 바꾼다(`10⁷` → `107`) — 모르는 글자처럼 지킨다
                return True
            o = ord(c)
            if o < 128 or 0xAC00 <= o <= 0xD7A3 or c.isspace():
                memo[c] = False
                return False
            r = False
            for sp in (sp_s, sp_t):
                if sp.unk_id() in sp.encode("a" + c + "a"):     # 그 글자를 나눌 조각이 없다 → <unk>
                    r = True
                    break
            memo[c] = r
            return r
        return unknown

    def _cached(self, pair: str, texts: list[str], nbest: int = 1) -> list:
        """기억(방향·글·후보 수 → 번역)을 거쳐 번역 — 없는 것만 한 묶음으로 모델에."""
        outs: list = [None] * len(texts)
        todo: list[int] = []
        with self._lock:
            for i, s in enumerate(texts):
                key = (pair, s, nbest)
                hit = self._cache.get(key)
                if hit is None:
                    todo.append(i)
                else:
                    self._cache.move_to_end(key)
                    outs[i] = hit
        mem = self.memory
        if todo and mem is not None:                 # 261203-15(SOT §11.8): 번역 기억 DB
            got = mem.get_many(pair, nbest, [texts[i] for i in todo])
            if got:
                left = []
                with self._lock:
                    for i in todo:
                        o = got.get(texts[i])
                        if o is None:
                            left.append(i)
                        else:
                            outs[i] = o
                            self._cache[(pair, texts[i], nbest)] = o
                todo = left
        if todo:
            new = self._raw(pair, [texts[i] for i in todo], nbest)
            for i, o in zip(todo, new):
                outs[i] = o
            if mem is not None and self.remember:
                mem.put_many(pair, nbest, [(texts[i], outs[i]) for i in todo])
            with self._lock:
                for i in todo:
                    self._cache[(pair, texts[i], nbest)] = outs[i]
        with self._lock:
            while len(self._cache) > CACHE_MAX:
                self._cache.popitem(last=False)
        return outs
