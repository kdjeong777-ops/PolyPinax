"""번역 말투 — 영→한 번역문의 문장 끝 말투를 한 곳에서 (PDF 번역·요약 SOT §7.1, 261211-93 사용자 지시).

규칙: ① 따옴표 밖은 늘 평서문 `-다` 체 ② 소설이면 따옴표 안 대사만 구어체·높임을 두되 한 대사 덩이(한 줄의 따옴표
묶음 전부) 안에서는 말투 하나로 ③ 소설이 아니면 따옴표 안팎 모두 평서문.
모든 번역 길(오프라인 `offline_mt.Engine.translate_text`, Claude `translate_api`)이 이 모듈을 쓴다. 순수 함수 — Qt 없음.
"""
from __future__ import annotations

import re

RULES_VER = 1                      # 말투 규칙 판(기억은 모델 출력 그대로라 올려도 비우지 않는다 — SOT §7.1 '번역 기억')
NOVEL_MIN_ROWS = 3                 # 대사 줄이 이만큼 이상이고
NOVEL_RATIO = 0.15                 # 글 줄의 이 비율 이상이면 소설
QUOTE_SPAN_MAX = 8                 # 따옴표가 이만큼 줄 넘게 닫히지 않으면 닫힌 것으로(짝 잃은 따옴표가 끝까지 번지지 않게)

FORMAL, POLITE, LOW = "formal", "polite", "low"

_OPEN = {"“": "”", "「": "」", "『": "』", "‘": "’", "«": "»"}
_CLOSERS = set(_OPEN.values()) | {'"'}
_SPEECH = re.compile(
    r"^\s*,?\s*(?:(?:he|she|they|i|we|you|it|[A-Z][a-z]+)\s+)?"
    r"(?:said|says|asked|asks|replied|replies|answered|cried|shouted|whispered|muttered|called|added|exclaimed|"
    r"yelled|screamed|murmured|told|began|continued)\b"
    r"|^\s*(?:라고|하고|하며)?\s*\S*\s*(?:말했|물었|대답했|외쳤|소리쳤|중얼거렸|속삭였)", re.I)
_PAIRED = re.compile(r"[“\"「『]([^”\"」』]+)[”\"」』]")


def _hangul(c: str) -> bool:
    return "가" <= c <= "힣"


def _T(c: str) -> int:
    return (ord(c) - 0xAC00) % 28 if _hangul(c) else -1


def _with_T(c: str, t: int) -> str:
    return chr(ord(c) - _T(c) + t)


def _V(c: str) -> int:
    return ((ord(c) - 0xAC00) // 28) % 21 if _hangul(c) else -1


def _with_V(c: str, v: int) -> str:
    return chr(ord(c) + (v - _V(c)) * 28)


# ── 소설 판정 ──
def _is_dialogue_row(s: str) -> bool:
    s = str(s or "").strip()
    if not s:
        return False
    if s[0] in "“「『" or (s[0] == '"' and len(s) > 1 and not s[1].isspace()):
        return True
    for m in _PAIRED.finditer(s):
        inner = m.group(1).strip()
        if len(inner.split()) < 2:
            continue
        if inner[-1] in ".?!,…—-" or _SPEECH.match(s[m.end():]):
            return True
    return False


def is_novel(rows) -> bool:
    """번역하는 범위의 원문 줄로 — 대사 줄이 `NOVEL_MIN_ROWS` 이상이고 글 줄의 `NOVEL_RATIO` 이상이면 소설(SOT §7.1)."""
    texts = [str(r or "") for r in (rows or [])]
    body = [t for t in texts if len(t.split()) >= 2]
    if not body:
        return False
    dlg = sum(1 for t in body if _is_dialogue_row(t))
    return dlg >= NOVEL_MIN_ROWS and dlg >= NOVEL_RATIO * len(body)


def _quote_after(s: str, inside: bool) -> bool:
    """줄 하나를 지난 뒤 따옴표 안인가 — `“”「」『』` 는 열고 닫고, 곧은 `"` 는 뒤집는다."""
    for c in s:
        if c in "“「『":
            inside = True
        elif c in "”」』":
            inside = False
        elif c == '"':
            inside = not inside
    return inside


def row_styles(rows) -> list:
    """원문 줄마다 (소설, 따옴표 안에서 시작) — 번역 길이 줄마다 `fix` 에 넘긴다(SOT §7.1 '줄을 넘는 대사')."""
    texts = [str(r or "") for r in (rows or [])]
    novel = is_novel(texts)
    out, inside, run = [], False, 0
    for t in texts:
        if not t.strip():
            inside, run = False, 0
        out.append((novel, inside))
        after = _quote_after(t, inside)
        run = run + 1 if after else 0
        if run > QUOTE_SPAN_MAX:
            after, run = False, 0
        inside = after
    return out


# ── 따옴표 안팎 나누기 ──
def spans(text: str, in_quote: bool = False) -> list:
    """[(글, 따옴표 안?)] — 따옴표 글자는 안쪽에 붙인다."""
    s = str(text or "")
    out, cur = [], []
    closer = "*" if in_quote else None
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if closer is None:
            opener = None
            if c in _OPEN:
                opener = _OPEN[c]
            elif c == '"':
                opener = '"'
            elif c == "'" and (i == 0 or s[i - 1] in " \t([{") and i + 1 < n and not s[i + 1].isspace():
                j = s.find("'", i + 1)
                if j > 0 and (j + 1 >= n or not (s[j + 1].isalnum())):
                    opener = "'"
            if opener is not None:
                if cur:
                    out.append(("".join(cur), False))
                cur, closer = [c], opener
            else:
                cur.append(c)
        else:
            cur.append(c)
            if c == closer or (closer == "*" and c in _CLOSERS):
                out.append(("".join(cur), True))
                cur, closer = [], None
        i += 1
    if cur:
        out.append(("".join(cur), closer is not None))
    return out


# 문장 끝 낱말 — 뒤가 문장 부호이거나 덩이 끝(쉼표·닫는 따옴표·빈칸만 남음)
_END = re.compile(r"([가-힣]+)(?=[.?!…~]|,?\s*[”\"」』’'»]?\s*$)")

# ── 형용사 줄기(평서 `-다`, 동사는 `-는다`/`-ㄴ다`) ──
_ADJ_B = ("좋", "같", "많", "적", "높", "낮", "작", "좁", "넓", "깊", "얕", "짧", "굵", "얇", "옳", "짙", "붉", "늦",
          "젊", "싫", "괜찮", "귀찮", "낫", "밝", "맑", "검", "쉽", "어렵", "가볍", "무겁", "뜨겁", "차갑", "가깝",
          "아름답", "즐겁", "반갑", "고맙", "덥", "춥", "없", "그렇", "이렇", "저렇", "어떻", "까맣", "하얗", "빨갛",
          "싶")
_ADJ_V = ("크", "빠르", "다르", "아니", "바쁘", "기쁘", "예쁘", "나쁘", "아프", "슬프", "고프", "느리", "이르",
          "비싸", "싸", "짜", "그르", "흐리")
_ADJ_L = {"머": "멀", "기": "길"}                 # ㄹ 줄기 형용사 낱말 하나(`멉니다`→`멀다`)
_VERB_I = ("보이", "줄이", "높이", "늘이", "붙이", "먹이", "속이", "죽이", "끓이", "녹이", "쌓이", "놓이", "쓰이",
           "모이", "숙이", "기울이", "들이", "덮이", "섞이")   # `-입니다` 가 동사(`보입니다`→`보인다`)
_ADJ_HA = ("필요", "중요", "가능", "적합", "충분", "유사", "동일", "다양", "정확", "적절", "용이", "유용", "안전",
           "위험", "확실", "분명", "간단", "복잡", "일정", "상당", "유리", "불리", "편리", "불편", "비슷", "부족",
           "풍부", "엄격", "명확", "타당", "유효", "무효", "적당", "우수", "양호", "미흡", "동등", "균일", "원활",
           "신중", "철저", "투명", "단단", "튼튼", "깨끗", "따뜻", "시원", "조용", "행복", "건강", "정상", "특이",
           "독특", "유일", "미세", "거대", "막대", "대단", "심각", "취약", "견고", "민감", "유연", "강력", "활발",
           "저렴", "곤란", "불량", "상이", "무관", "그러", "이러", "저러", "어떠", "미안", "당연", "중대", "유명",
           "친절", "솔직", "피곤", "궁금", "답답", "똑같", "익숙", "가득", "넉넉", "느슨", "약", "강", "급", "순수")
_NOUN_YO = {"필요", "중요", "수요", "주요", "개요", "강요", "소요", "불필요", "동요", "요요", "공요", "긴요", "장요"}


def _is_adj(stem: str) -> bool:
    if not stem:
        return False
    if stem.endswith("하"):
        return any(stem[:-1].endswith(a) for a in _ADJ_HA)
    return any(stem.endswith(a) for a in _ADJ_B + _ADJ_V)


def _plain_from_stem(stem: str, q: bool = False) -> str:
    """받침 있는 줄기 + `-습니다/-습니까` 를 평서로."""
    last = stem[-1]
    if _T(last) == 20 or stem.endswith("없") or stem.endswith("있"):   # ㅆ(았·었·했·겠·있) · 없
        return stem + ("는가" if q else "다")
    if _is_adj(stem):
        return stem + ("은가" if q else "다")
    return stem + ("는가" if q else "는다")


def _plain_from_vstem(stem: str, q: bool = False) -> str:
    """받침 없는 줄기(`-ㅂ니다` 를 뗀 것)를 평서로 — 형용사는 `-다`, 동사는 `-ㄴ다`."""
    if stem in _ADJ_L:
        return _ADJ_L[stem] + ("은가" if q else "다")
    if _is_adj(stem) or (stem.endswith("이") and not stem.endswith(_VERB_I)):
        if q:
            return stem[:-1] + _with_T(stem[-1], 4) + "가"
        return stem + "다"
    if q:
        return stem + "는가"
    return stem[:-1] + _with_T(stem[-1], 4) + "다"


def level(word: str):
    """문장 끝 낱말의 말투 — FORMAL·POLITE·LOW, 모르면 None."""
    w = str(word or "")
    if len(w) < 2:
        return None
    if w.endswith(("니다", "니까", "십시오", "시오")) or (w.endswith("시다") and _T(w[-3]) == 17 if len(w) >= 3 else False):
        return FORMAL
    if w.endswith("죠") or (w.endswith("요") and w not in _NOUN_YO and not any(w.endswith(n) for n in _NOUN_YO)):
        return POLITE
    if w[-1] in "다냐자라어아야지래게네걸군나니":
        return LOW
    if _T(w[-1]) == 0 and _V(w[-1]) in (0, 1, 4, 6, 9, 10, 14):   # 해체: 기다려·봐·해·와·줘
        return LOW
    return None


def to_plain(word: str):
    """합쇼체·해요체 끝 → 평서 `-다` 체. 바꾸지 못하면 None(평서·모르는 꼴)."""
    w = str(word or "")
    lv = level(w)
    if lv == LOW:
        return w
    if lv is None:
        return None
    if lv == FORMAL:
        if w.endswith("입니다") and not (w[:-3] + "이").endswith(_VERB_I):
            return w[:-3] + "이다"
        if w.endswith("입니까"):
            return w[:-3] + "인가"
        m = re.search(r"(으)?십시오$", w)
        if m:
            return w[:m.start()] + (m.group(1) or "") + "라"
        if w.endswith("읍시다"):
            return w[:-3] + "자"
        if w.endswith("시다") and len(w) >= 3 and _T(w[-3]) == 17:
            return w[:-3] + _with_T(w[-3], 0) + "자"
        if w.endswith(("습니다", "습니까")) and len(w) >= 4:
            return _plain_from_stem(w[:-3], q=w.endswith("까"))
        if w.endswith(("니다", "니까")) and len(w) >= 3 and _T(w[-3]) == 17:
            stem = w[:-3] + _with_T(w[-3], 0)
            return _plain_from_vstem(stem, q=w.endswith("까"))
        return None
    # 해요체
    for a, b in (("아니에요", "아니다"), ("아니예요", "아니다"), ("거예요", "것이다"), ("이에요", "이다"),
                 ("이예요", "이다"), ("있어요", "있다"), ("없어요", "없다"), ("돼요", "된다"), ("되요", "된다")):
        if w.endswith(a):
            return w[:-len(a)] + b
    if w.endswith("예요"):
        return w[:-2] + "다"
    if w.endswith("어요") and len(w) >= 3 and _T(w[-3]) == 20:
        return w[:-2] + "다"                                   # 했어요·갔어요·겠어요
    if w.endswith("해요"):
        stem = w[:-2] + "하"
        return stem + "다" if _is_adj(stem) else w[:-2] + "한다"
    m = re.search(r"(으)?세요$", w)
    if m and len(w) > len(m.group(0)):
        return w[:m.start()] + (m.group(1) or "") + "라"
    if w.endswith(("아요", "어요")) and len(w) >= 3 and _T(w[-3]) > 0:
        stem = w[:-2]
        if _is_adj(stem):
            return stem + "다"
        if _T(stem[-1]) == 8:                                  # ㄹ 줄기 동사: 알아요→안다·만들어요→만든다
            return stem[:-1] + _with_T(stem[-1], 4) + "다"
        return stem + "는다"
    if w.endswith(("까요", "나요", "인가요", "는가요")):
        return w[:-1]                                          # 할까요?→할까? · 있나요?→있나? · 무엇인가요?→무엇인가?
    if w.endswith(("래요", "대요", "데요", "네요", "지요")) and len(w) >= 3:
        return None                                            # 들은 말·느낌(그래요·좋네요) — 모르는 꼴로 둔다
    if len(w) >= 2 and _T(w[-2]) == 0:                       # 받침 없는 줄기: 가요·봐요·줘요·기다려요·보내요
        back = {0: 0, 1: 1, 9: 8, 14: 13, 6: 20}.get(_V(w[-2]))
        if back is not None:
            stem = w[:-2] + _with_V(w[-2], back)
            return stem + "다" if _is_adj(stem) else stem[:-1] + _with_T(stem[-1], 4) + "다"
    return None


def _formal_from_plain(word: str):
    w = str(word or "")
    if w.endswith("는다") and len(w) >= 3:
        return w[:-2] + "습니다"
    for a, b in (("었어", "었습니다"), ("았어", "았습니다"), ("했어", "했습니다"), ("였어", "였습니다"),
                 ("겠어", "겠습니다"), ("있어", "있습니다"), ("없어", "없습니다"), ("거야", "것입니다"),
                 ("이야", "입니다")):
        if w.endswith(a):
            return w[:-len(a)] + b
    if w.endswith("해"):
        return w[:-1] + "합니다"
    if w.endswith("다") and len(w) >= 2 and _hangul(w[-2]) and not w.endswith("니다"):
        p = w[-2]
        t = _T(p)
        if t == 4:                                             # 한다·된다·만든다
            return w[:-2] + _with_T(p, 17) + "니다"
        if t == 0:                                             # 크다·이다·아니다·필요하다
            return w[:-2] + _with_T(p, 17) + "니다"
        return w[:-1] + "습니다"                                # 있다·했다·좋다
    return None


def _polite_from_formal(word: str):
    w = str(word or "")
    if w.endswith("입니다") and len(w) >= 4:
        p = w[-4]
        return w[:-3] + ("이에요" if _T(p) > 0 else "예요")
    for a, b in (("있습니다", "있어요"), ("없습니다", "없어요"), ("합니다", "해요"), ("됩니다", "돼요"),
                 ("십니다", "세요")):
        if w.endswith(a):
            return w[:-len(a)] + b
    if w.endswith("습니다") and len(w) >= 4 and _T(w[-4]) == 20:
        return w[:-3] + "어요"
    if w == "입니다":
        return "이에요"
    if w.endswith("습니다") and len(w) >= 4:                   # 받침 줄기: 먹어요·좋아요·추워요
        stem = w[:-3]
        last = stem[-1]
        if _T(last) == 17 and stem.endswith(("덥", "춥", "어렵", "쉽", "가볍", "무겁", "뜨겁", "차갑", "가깝",
                                               "즐겁", "반갑", "고맙")):
            return stem[:-1] + _with_T(last, 0) + "워요"
        return stem + ("아요" if _V(last) in (0, 8) else "어요")
    if w.endswith("니다") and len(w) >= 3 and _T(w[-3]) == 17:  # 받침 없는 줄기: 가요·봐요·줘요·마셔요·커요
        stem = w[:-3] + _with_T(w[-3], 0)
        last = stem[-1]
        if stem.endswith("르") and len(stem) >= 2:
            return None                                          # 르 불규칙(달라요)은 모른다
        v = _V(last)
        to = {0: 0, 4: 4, 1: 1, 5: 5, 6: 6, 8: 9, 13: 14, 18: 4, 20: 6, 11: 10}.get(v)
        if to is None:
            return None
        return stem[:-1] + _with_V(last, to) + "요"
    return None


def convert(word: str, target: str):
    """낱말을 목표 말투로 — 못 하면 None."""
    lv = level(word)
    if lv == target:
        return word
    if lv is None:
        return None
    if target == LOW:
        return to_plain(word)
    if target == FORMAL:
        base = word if lv == LOW else to_plain(word)
        return _formal_from_plain(base) if base else None
    # POLITE
    f = word if lv == FORMAL else _formal_from_plain(word)
    return _polite_from_formal(f) if f else None


def _sub_ends(seg: str, fn) -> str:
    def rep(m):
        r = fn(m.group(1))
        return r if r else m.group(1)
    return _END.sub(rep, seg)


def _plain_ctx(w: str, before: str):
    """앞 낱말을 보는 평서 — `…하지 않습니다` 는 앞이 형용사면 `않다`(`적합하지 않다`), 아니면 `않는다`."""
    if level(w) not in (FORMAL, POLITE):
        return None
    if w in ("않습니다", "않아요"):
        prev = before.split()[-1] if before.split() else ""
        if prev.endswith("지") and _is_adj(prev[:-1]):
            return "않다"
    return to_plain(w)


def _plainify(seg: str) -> str:
    def rep(m):
        r = _plain_ctx(m.group(1), m.string[:m.start()])
        return r if r else m.group(1)
    return _END.sub(rep, seg)


def _unify_group(segs: list) -> list:
    """한 대사 덩이(따옴표 묶음들)의 말투를 하나로 — 가장 많은 것, 같으면 먼저 나온 것(SOT §7.1 규칙 ②)."""
    words = [m.group(1) for s in segs for m in _END.finditer(s)]
    lvs = [lv for lv in (level(w) for w in words) if lv]
    if len(set(lvs)) <= 1:
        return segs
    order = sorted(set(lvs), key=lambda v: (-lvs.count(v), lvs.index(v)))
    best, best_fail = order[0], None
    for tgt in order:
        fail = sum(1 for w in words if level(w) and level(w) != tgt and convert(w, tgt) is None)
        if fail == 0:
            best = tgt
            break
        if best_fail is None or fail < best_fail:
            best, best_fail = tgt, fail
    return [_sub_ends(s, lambda w, t=best: convert(w, t) if level(w) and level(w) != t else None) for s in segs]


def fix(text: str, novel: bool = False, in_quote: bool = False) -> str:
    """번역문 한 줄(문단)의 말투를 규칙대로(SOT §7.1). 같은 글에 두 번 불러도 같다."""
    s = str(text or "")
    if not s or not re.search(r"[가-힣]", s):
        return s
    parts = spans(s, in_quote)
    out = [_plainify(t) if (not inside or not novel) else t for t, inside in parts]
    if novel:
        idx = [k for k, (_t, inside) in enumerate(parts) if inside]
        if idx:
            got = _unify_group([out[k] for k in idx])
            for k, g in zip(idx, got):
                out[k] = g
    return "".join(out)


def fix_lines(lines, novel: bool) -> list:
    """번역문 줄 목록 — 따옴표 열림은 번역문 자체로 센다(Claude 결과처럼 원문 줄과 짝이 없을 때)."""
    texts = [str(t) if t is not None else None for t in (lines or [])]
    out, inside = [], False
    for t in texts:
        if t is None:
            out.append(None)
            continue
        if not t.strip():
            inside = False
        out.append(fix(t, novel, inside))
        inside = _quote_after(t, inside)
    return out


def fix_text(text: str, novel: bool) -> str:
    """여러 줄 글(Claude 전문 번역)."""
    return "\n".join(fix_lines(str(text or "").split("\n"), novel))


def claude_rule(novel: bool) -> str:
    """Claude 지시문에 붙이는 말투 규칙(번역 지시문 — 화면 문구 아님)."""
    if novel:
        return ("문체(소설): 따옴표 밖의 서술은 모두 평서문 '-다' 체(한다·이다·있다·했다)로 쓰고 높임말(-습니다·-ㅂ니다·-요·-세요)을 "
                "쓰지 않는다. 따옴표(\"…\"·“…”·'…'·「…」) 안의 대사만 인물의 말투대로 구어체·높임말을 쓸 수 있으며, "
                "한 대사 안(한 문단의 따옴표 묶음)에서는 말투를 하나로 통일한다 — 합니다체·해요체·반말을 섞지 않는다.")
    return ("문체: 모든 문장을 평서문 '-다' 체(한다·이다·있다·했다)로 쓴다. 따옴표 안의 문장도 마찬가지로 "
            "높임말(-습니다·-ㅂ니다·-요·-세요·-십시오)을 쓰지 않는다.")
