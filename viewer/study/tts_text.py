"""읽는 글 다듬기 — TTS(SAPI)에 넘기기 전 정규화·한영 구간 나누기·위치 맵 (영상·음성 SOT §1.8, 261108-25).

화면에 보이는 글(**표시 글**)은 바꾸지 않는다. 소리 내기 좋게 바꾼 **읽는 글**만 엔진에 넘기고,
읽는 글의 위치를 표시 글의 위치로 되돌리는 맵(`SpokenText.to_display`)을 함께 둔다 —
SAPI 의 낱말 경계(`InputWordPosition`)는 읽는 글 기준이라, 맵 없이는 칠하는 자리가 어긋난다.

규칙(전부 상수·표 — 바꿀 때는 SOT §1.8 표와 함께):
- 한국어 구간: 숫자+단위(mm·kN·℃·㎡ …)는 단위를 한글로, 셈 단위(개·명·권 …) 앞 1~99 는 고유어(세 개),
  범위 `3~5` → '3에서 5', 날짜 `2026-11-08`·`2026.11.08` → '2026년 11월 8일', 천 단위 쉼표 빼기.
- 영어 구간: SAPI 가 잘 읽는 숫자는 그대로, 단위·약어(e.g.·Fig.)·범위·날짜만.
- 둘 다: 문헌 번호 `[12]`·`[3, 5]` 는 읽지 않는다. 그림·표·식 참조는 읽는다(줄임말만 풀어서).
- 한국어 문장 속 짧은 영어(낱말 `EN_RUN_MIN_WORDS` 개 미만)는 한국어 음성으로 둔다 — 음성이 잦게 바뀌면 더 어색하다.

이 모듈은 Qt·COM 을 쓰지 않는다(정규식뿐, 문장 하나에 1ms 미만 — 메인 스레드에서 불러도 된다, 응답성 SOT §4.8).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ── 쉼 (ms) — 문장 사이·문단(줄 묶음) 사이. SAPI 가 문장 끝에 두는 쉼에 더해진다. ──
SENT_PAUSE_MS = 200
PARA_PAUSE_MS = 500

# ── 한영 섞인 글: 한국어 문장 안의 영어 구절이 이만큼 길어야 영어 음성으로 ──
EN_RUN_MIN_WORDS = 3        # 낱말 수(약어·이름 1~2 낱말은 한국어 음성이 읽는다)
EN_RUN_MIN_LETTERS = 10     # 영문자 수(짧은 낱말 셋 'a b c' 같은 것은 빼려고)

_HANGUL = re.compile(r"[가-힣]")

# 숫자 뒤에서만 바꾸는 단위 — (표시, 한국어, 영어 단수, 영어 복수). 긴 것부터 맞춘다(정규식 만들 때 정렬).
UNITS = [
    ("mm", "밀리미터", "millimeter", "millimeters"),
    ("cm", "센티미터", "centimeter", "centimeters"),
    ("km", "킬로미터", "kilometer", "kilometers"),
    ("m", "미터", "meter", "meters"),
    ("㎜", "밀리미터", "millimeter", "millimeters"),
    ("㎝", "센티미터", "centimeter", "centimeters"),
    ("㎞", "킬로미터", "kilometer", "kilometers"),
    ("㎡", "제곱미터", "square meter", "square meters"),
    ("m²", "제곱미터", "square meter", "square meters"),
    ("m2", "제곱미터", "square meter", "square meters"),
    ("㎥", "세제곱미터", "cubic meter", "cubic meters"),
    ("m³", "세제곱미터", "cubic meter", "cubic meters"),
    ("m3", "세제곱미터", "cubic meter", "cubic meters"),
    ("mg", "밀리그램", "milligram", "milligrams"),
    ("kg", "킬로그램", "kilogram", "kilograms"),
    ("g", "그램", "gram", "grams"),
    ("㎏", "킬로그램", "kilogram", "kilograms"),
    ("t", "톤", "ton", "tons"),
    ("kN", "킬로뉴턴", "kilonewton", "kilonewtons"),
    ("MN", "메가뉴턴", "meganewton", "meganewtons"),
    ("N", "뉴턴", "newton", "newtons"),
    ("MPa", "메가파스칼", "megapascal", "megapascals"),
    ("GPa", "기가파스칼", "gigapascal", "gigapascals"),
    ("kPa", "킬로파스칼", "kilopascal", "kilopascals"),
    ("Pa", "파스칼", "pascal", "pascals"),
    ("㎫", "메가파스칼", "megapascal", "megapascals"),
    ("㎪", "킬로파스칼", "kilopascal", "kilopascals"),
    ("℃", "도", "degree Celsius", "degrees Celsius"),
    ("°C", "도", "degree Celsius", "degrees Celsius"),
    ("°F", "화씨 도", "degree Fahrenheit", "degrees Fahrenheit"),
    ("°", "도", "degree", "degrees"),
    ("%", "퍼센트", "percent", "percent"),
    ("mL", "밀리리터", "milliliter", "milliliters"),
    ("ml", "밀리리터", "milliliter", "milliliters"),
    ("L", "리터", "liter", "liters"),
    ("㎖", "밀리리터", "milliliter", "milliliters"),
    ("ℓ", "리터", "liter", "liters"),
    ("kW", "킬로와트", "kilowatt", "kilowatts"),
    ("W", "와트", "watt", "watts"),
    ("Hz", "헤르츠", "hertz", "hertz"),
    ("kHz", "킬로헤르츠", "kilohertz", "kilohertz"),
    ("rpm", "알피엠", "RPM", "RPM"),
    ("km/h", "킬로미터 매 시", "kilometer per hour", "kilometers per hour"),
    ("m/s", "미터 매 초", "meter per second", "meters per second"),
]

# 한국어 셈 단위 — 앞의 1~99 를 고유어로(세 개, 스무 명). '번'(번호/횟수)·'시'·'장'(章)은 뜻이 갈려 넣지 않는다.
NATIVE_COUNTERS = ("시간", "개", "명", "권", "마리", "살", "그루", "켤레", "가지", "군데", "자루", "대", "채", "척", "벌")

# 영어 약어(구간 안 어디서나) — SAPI 가 글자로 끊어 읽거나 마침표에서 문장을 끊는 것들
EN_ABBREV = [
    ("e.g.", "for example"), ("i.e.", "that is"), ("etc.", "et cetera"), ("vs.", "versus"),
    ("approx.", "approximately"), ("Fig.", "Figure"), ("Figs.", "Figures"), ("Eq.", "Equation"),
    ("Eqs.", "Equations"), ("Tab.", "Table"), ("et al.", "and others"),
    ("cf.", "compare"), ("Ref.", "Reference"), ("Sec.", "Section"), ("Ch.", "Chapter"),
]

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")
_NATIVE_ONES = ("", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉")
_NATIVE_TENS = ("", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔")


def native_number(n: int):
    """1~99 의 고유어 셈 꼴(관형형): 1→한, 3→세, 20→스무, 25→스물다섯. 범위 밖은 None."""
    if not (1 <= n <= 99):
        return None
    t, o = divmod(n, 10)
    if t == 2 and o == 0:
        return "스무"
    return _NATIVE_TENS[t] + _NATIVE_ONES[o]


# ── 읽는 글 + 위치 맵 ────────────────────────────────────────────────

@dataclass
class _Chunk:
    text: str          # 읽는 글 조각
    d0: int            # 표시 글 시작
    d1: int            # 표시 글 끝
    fixed: bool        # 바꾼 조각(다시 바꾸지 않음, 위치는 조각 전체로 맞춘다)


@dataclass
class SpokenText:
    """읽는 글과 표시 글 위치 맵. `display` 는 이 조각의 표시 글(전체 글 속 `offset` 부터)."""
    display: str
    offset: int = 0
    chunks: list = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(c.text for c in self.chunks)

    def to_display(self, pos: int, length: int = 1):
        """읽는 글 (pos, length) → 표시 글 (pos, length) — 전체 글 기준(offset 포함).

        바꾼 조각에 걸리면 그 조각의 표시 범위 전체(예: '세 개' 의 '세' → '3개')."""
        if not self.chunks:
            return (self.offset, 0)
        end = pos + max(1, int(length))
        a = b = None
        s0 = 0
        for c in self.chunks:
            s1 = s0 + len(c.text)
            if s1 > pos and s0 < end:          # 겹친다
                if c.fixed:
                    ca, cb = c.d0, c.d1
                else:
                    ca = c.d0 + max(0, pos - s0)
                    cb = c.d0 + min(len(c.text), end - s0)
                a = ca if a is None else min(a, ca)
                b = cb if b is None else max(b, cb)
            s0 = s1
        if a is None:                           # 끝을 넘었다 — 마지막 자리
            last = self.chunks[-1]
            return (self.offset + last.d1, 0)
        return (self.offset + a, b - a)


def _apply(chunks: list, rx: re.Pattern, repl) -> list:
    """바꾸지 않은 조각에서만 rx 를 찾아 repl(m) 로 바꾼 조각(fixed)으로 나눈다."""
    out = []
    for c in chunks:
        if c.fixed:
            out.append(c)
            continue
        t, pos = c.text, 0
        for m in rx.finditer(t):
            new = repl(m)
            if new is None:
                continue
            if m.start() > pos:
                out.append(_Chunk(t[pos:m.start()], c.d0 + pos, c.d0 + m.start(), False))
            out.append(_Chunk(new, c.d0 + m.start(), c.d0 + m.end(), True))
            pos = m.end()
        if pos < len(t):
            out.append(_Chunk(t[pos:], c.d0 + pos, c.d1, False))
    return out


_NUM = r"\d+(?:[.,]\d+)*"
_UNIT_KEYS = sorted({u[0] for u in UNITS}, key=len, reverse=True)
_UNIT_BY = {u[0]: u for u in UNITS}
# 단위 뒤에 글자가 이어지면 단위가 아니다(3 meters, 5 mmHg, 2 m짜리 는 'm' 뒤가 한글이라 단위로 본다)
_UNIT_RX = re.compile(r"(?<![\w.])(" + _NUM + r")\s?(" + "|".join(re.escape(k) for k in _UNIT_KEYS)
                      + r")(?![A-Za-z0-9²³])")
_CITE_RX = re.compile(r"\s?\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]")
_RANGE_RX = re.compile(r"(?<=\d)\s*[~～∼–]\s*(?=\d)")
_DATE_RX = re.compile(r"(?<!\d)((?:19|20)\d{2})[-./](\d{1,2})[-./](\d{1,2})\.?(?!\d)")
_KO_THOUSANDS_RX = re.compile(r"(?<!\d)\d{1,3}(?:,\d{3})+(?!\d)")
# 범위 + 셈 단위('2~3시간'·'3~5개') — 양쪽을 같은 규칙(고유어)으로, 셈 단위를 되풀이해 '두 시간에서 세 시간'
_RANGE_COUNTER_RX = re.compile(r"(?<![\d.,])(\d{1,2})\s*[~～∼–]\s*(\d{1,2})\s?(" + "|".join(NATIVE_COUNTERS)
                               + r")(?!월|소|년|국)")
_COUNTER_RX = re.compile(r"(?<![\d.,])(\d{1,2})\s?(" + "|".join(NATIVE_COUNTERS) + r")(?!월|소|년|국)")   # '3개월' 은 한자어(삼 개월)
_EN_ABBR_RX = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(a) for a, _ in
                         sorted(EN_ABBREV, key=lambda x: len(x[0]), reverse=True)) + r")")
_EN_ABBR = dict(EN_ABBREV)


def _num_value(s: str):
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def normalize(text: str, lang: str, *, offset: int = 0) -> SpokenText:
    """표시 글 text → 읽는 글(+위치 맵). lang 은 'ko…'/'kor' 면 한국어, 아니면 영어 규칙."""
    ko = (lang or "").lower().startswith("ko")
    chunks = [_Chunk(text, 0, len(text), False)]
    chunks = _apply(chunks, _CITE_RX, lambda m: "")             # [12] — 읽지 않음
    if ko:
        # 261108-25 덧붙임: 범위 + 셈 단위는 범위 규칙보다 먼저 — 종전 '2~3시간' 은 '2에서 세 시간'(앞은 숫자, 뒤만 고유어)
        def _range_counter(m):
            a, b = native_number(int(m.group(1))), native_number(int(m.group(2)))
            if not (a and b):
                return None
            c = m.group(3)
            return f"{a} {c}에서 {b} {c}"
        chunks = _apply(chunks, _RANGE_COUNTER_RX, _range_counter)

    def _date(m):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            return None
        return f"{y}년 {mo}월 {d}일" if ko else f"{_MONTHS[mo - 1]} {d}, {y}"
    chunks = _apply(chunks, _DATE_RX, _date)
    # 범위는 물결·en 대시만 — 붙임표 '2-1' 은 표·식 번호일 때가 많아 건드리지 않는다
    chunks = _apply(chunks, _RANGE_RX, lambda m: "에서 " if ko else " to ")

    def _unit(m):
        num, key = m.group(1), m.group(2)
        u = _UNIT_BY[key]
        if ko:
            return f"{num.replace(',', '')} {u[1]}"
        v = _num_value(num)
        return f"{num} {u[2] if v == 1 else u[3]}"
    chunks = _apply(chunks, _UNIT_RX, _unit)
    if ko:
        def _counter(m):
            w = native_number(int(m.group(1)))
            return f"{w} {m.group(2)}" if w else None
        chunks = _apply(chunks, _COUNTER_RX, _counter)
        chunks = _apply(chunks, _KO_THOUSANDS_RX, lambda m: m.group(0).replace(",", ""))
    chunks = _apply(chunks, _EN_ABBR_RX, lambda m: _EN_ABBR.get(m.group(1)))
    if ko:
        # 261211-4(SOT §1.8 의 6): 남은 숫자는 모두 한글 수사로 — 바꾼 조각(단위·날짜) 안의 숫자까지. 조각은 그대로 두고 글만 바꾼다
        #   (바꾸지 않은 조각은 숫자 자리만 바뀐 조각으로 나눠 위치 맵을 지킨다)
        out = []
        for c in chunks:
            first = c.d0 == 0 and offset == 0           # 문장 맨 앞(앞 조각이 영어면 아니다)
            if c.fixed:
                out.append(_Chunk(ko_numbers(c.text, start=first), c.d0, c.d1, True))
            elif _DIGIT_RX.search(c.text):
                new = ko_numbers(c.text, start=first)
                out.append(_Chunk(new, c.d0, c.d1, new != c.text))
            else:
                out.append(c)
        chunks = out
    return SpokenText(display=text, offset=offset, chunks=chunks)


# ── 261211-4(SOT §1.8 의 6): 한국어 조각의 숫자 → 한글 수사 ──
_SINO_DIGITS = "영일이삼사오육칠팔구"
_CODE_DIGITS = "공일이삼사오육칠팔구"           # 규격 번호 한 자리씩(0 은 '공')
_DIGIT_RX = re.compile(r"\d")
_KO_CODE_RX = re.compile(r"(?:(?<=[A-Za-z])|(?<=[A-Za-z][ \-]))(\d{4,})(?![\d.,])")
_KO_DOTTED_RX = re.compile(r"(?<![\d.])(\d+)((?:\.\d+)+)(?!\d)")
_KO_MONTH_RX = re.compile(r"(?<!\d)(\d{1,2})(?=\s?월)")
_KO_INT_RX = re.compile(r"\d+")


def sino_number(n: int) -> str:
    """정수 → 한자어 수사: 0 영, 10 십, 15 십오, 1500 천오백, 10000 만, 2026 이천이십육, 120000 십이만."""
    n = int(n)
    if n == 0:
        return "영"
    if n < 0:
        return "마이너스 " + sino_number(-n)

    def four(g):                             # 0~9999 — 1 은 십·백·천 앞에서 빼고 일의 자리만 남긴다
        out = ""
        for unit, d in (("천", g // 1000), ("백", g // 100 % 10), ("십", g // 10 % 10)):
            if d:
                out += ("" if d == 1 else _SINO_DIGITS[d]) + unit
        if g % 10:
            out += _SINO_DIGITS[g % 10]
        return out
    parts, big = [], ("", "만", "억", "조", "경")
    k = 0
    while n and k < len(big):
        n, g = divmod(n, 10000)
        if g:
            w = four(g)
            parts.append(("" if (w == "일" and k == 1) else w) + big[k])   # 10000 → '만'(일만 아님)
        k += 1
    return "".join(reversed(parts))


def ko_numbers(text: str, start: bool = False) -> str:
    """한국어 글의 아라비아 숫자 → 한글 수사(SOT §1.8 의 6). start — 이 글이 문장(조각) 맨 앞인가(절 번호 판정)."""
    t = text or ""
    if not _DIGIT_RX.search(t):
        return t
    t = _KO_CODE_RX.sub(lambda m: "".join(_CODE_DIGITS[int(c)] for c in m.group(1)), t)

    def _dotted(m):
        parts = [m.group(1)] + m.group(2)[1:].split(".")
        # 문장 앞 절 번호는 '3.2'·'12.4' 꼴 — 정수부 0·소수부가 0 으로 시작하면('0.25'·'1.05') 소수다
        head = start and not t[:m.start()].strip() and int(parts[0]) > 0 and not parts[1].startswith("0")
        if len(parts) > 2 or head:
            return " 쩜 ".join(sino_number(int(p)) for p in parts)
        return sino_number(int(parts[0])) + " 쩜 " + "".join(_SINO_DIGITS[int(c)] for c in parts[1])
    t = _KO_DOTTED_RX.sub(_dotted, t)
    t = _KO_MONTH_RX.sub(lambda m: {"6": "유", "06": "유", "10": "시"}.get(m.group(1)) or sino_number(int(m.group(1))), t)
    return _KO_INT_RX.sub(lambda m: sino_number(int(m.group(0))), t)


# ── 261210-8(SOT §1.10 '★ 한국어 목소리 앞단'): 자연 음성 한국어 조각만 — 소리 내지 못하는 약어·기호를 말로 ──
# 실측(77쪽 글, 같은 자리를 한글로 적은 것 대비): SMA −0.42초·HMA −0.47초·ITS −0.27초·±1.5 −0.77초 — 글자가 삼켜졌다.
# SAPI 는 약어를 잘 읽으므로 이 바꿈은 자연 음성 길(`neural_tts.pieces_for`)에서만 부른다. 표시 글은 그대로다.
LETTER_KO = {"A": "에이", "B": "비", "C": "씨", "D": "디", "E": "이", "F": "에프", "G": "지", "H": "에이치", "I": "아이",
             "J": "제이", "K": "케이", "L": "엘", "M": "엠", "N": "엔", "O": "오", "P": "피", "Q": "큐", "R": "알", "S": "에스",
             "T": "티", "U": "유", "V": "브이", "W": "더블유", "X": "엑스", "Y": "와이", "Z": "제트"}
HEAD_MARKS = "•·∙◦▪▫■□◆◇○●◎※▶►▷★☆❖➢✓✔"     # 머리 기호 — 지운다(가운뎃점 · 은 한글 사이면 띄어쓰기로, 아래)
_ACRO_RX = re.compile(r"(?<![A-Za-z])([A-Z]{1,5})(?![A-Za-z])")
_CIRCLED_RX = re.compile(r"[\u2460-\u2473]")         # ①~⑳
_ROMAN_RX = re.compile(r"[\u2160-\u216B]")           # Ⅰ~Ⅻ(로마 숫자 글자 — 영문자 VI 는 약어 규칙으로)
_HANGUL_DOT_RX = re.compile(r"(?<=[가-힣])[.·](?=[가-힣])")
_HEAD_RX = re.compile("[" + re.escape(HEAD_MARKS.replace("·", "")) + "]")
# 261211-2(SOT §1.10 '★ 한국어 목소리 앞단'): 묶음표·블록 기호(▊ < > [ ] ( ) 「 」 …) — 남기면 자연 음성이 그 곁 낱말을 삼킨다
#   (음성 인식 대조 5쪽×목소리 3: 빠진 글자 steps 6 103→90, steps 8 95→78, 목록 문단 17→3). 지우고 띄운다
_BRACKET_RX = re.compile(r"[\u2580-\u259F<>〈〉《》「」『』【】\[\]{}()（）]")
# 261211-5(SOT §1.10 '★ '및'·'제N 장'·따옴표'): 측정 20회 — '및' 0/20 · '믿'(표준 발음) 16~18/20, '제육 장' 18/20 · '제육장' 20/20,
#   따옴표를 지우면 빠진 글자 38→33
_QUOTE_RX = re.compile("[\u2018\u2019\u201A\u201C\u201D\u201E'\"\uFF02\uFF07`]")
_MIT_RX = re.compile(r"(?<![가-힣])및(?![가-힣])")
_JE_UNIT_RX = re.compile(r"(제[영일이삼사오육칠팔구십백천만]+)\s+(장|절|편|조|항|관|부)")


def neural_ko_fix(text: str) -> str:
    """자연 음성 한국어 조각 → 한국어 목소리가 소리 낼 수 있는 말. 대문자 약어 → 한글 글자 이름(SMA → 에스엠에이),
    ± → 플러스마이너스, ①~⑳·Ⅰ~Ⅻ → 한글 수사, 한글 사이 마침표·가운뎃점 → 띄어쓰기, 머리 기호(•·■ …)·묶음표·블록 기호 → 지움."""
    t = text or ""
    t = _HANGUL_DOT_RX.sub(" ", t)
    t = _HEAD_RX.sub(" ", t)
    t = _BRACKET_RX.sub(" ", t)
    t = _QUOTE_RX.sub("", t)
    t = t.replace("±", " 플러스마이너스 ")
    # 261211-4(SOT §1.8 의 6): 숫자가 아니라 한글 수사로 — 이 함수는 정규화 뒤라 숫자를 남기면 엔진에 숫자가 간다
    t = _CIRCLED_RX.sub(lambda m: " %s " % sino_number(ord(m.group(0)) - 0x2460 + 1), t)
    t = _ROMAN_RX.sub(lambda m: " %s " % sino_number(ord(m.group(0)) - 0x2160 + 1), t)
    t = _ACRO_RX.sub(lambda m: "".join(LETTER_KO[c] for c in m.group(1)), t)
    t = _MIT_RX.sub("믿", t)                       # 261211-5: '및' 은 소리 나지 않는다 — 소리 나는 대로
    t = _JE_UNIT_RX.sub(r"\1\2", t)               # 261211-5: '제육 장' → '제육장'(수사는 위·정규화에서 이미 한글)
    t = re.sub(r"[ \t]+(?=[,.])", "", t)      # 261211-13: 묶음표를 지운 자리의 '도 ,' → '도,'
    return re.sub(r"[ \t]{2,}", " ", t).strip()


# ── 한영 구간 나누기 ────────────────────────────────────────────────

_EN_RUN_RX = re.compile(r"[A-Za-z][A-Za-z'’\-]*(?:(?:[ \t,:;/]|\s-\s)+[A-Za-z0-9][A-Za-z0-9'’\-]*)*")


def base_lang(text: str) -> str:
    """문장의 바탕 언어 — 한글이 있으면 'ko'(종전 읽기 규칙과 같다)."""
    return "ko" if _HANGUL.search(text or "") else "en"


def split_lang(text: str) -> list:
    """표시 글 → [(시작, 끝, 'ko'|'en')] 구간. 한글 없는 글은 통째로 영어.

    한국어 문장 안의 영어 구절은 낱말 `EN_RUN_MIN_WORDS` 개 이상·영문자 `EN_RUN_MIN_LETTERS`
    자 이상일 때만 영어 구간으로 뗀다 — 약어·이름·단위(1~2 낱말)는 한국어 음성이 그대로 읽는다.
    """
    if not text:
        return []
    if base_lang(text) == "en":
        return [(0, len(text), "en")]
    runs = []
    for m in _EN_RUN_RX.finditer(text):
        seg = m.group(0).rstrip(" ,:;/-")
        words = re.findall(r"[A-Za-z][A-Za-z'’\-]*", seg)
        letters = sum(len(w) for w in words)
        if len(words) >= EN_RUN_MIN_WORDS and letters >= EN_RUN_MIN_LETTERS:
            runs.append((m.start(), m.start() + len(seg)))
    if not runs:
        return [(0, len(text), "ko")]
    out, pos = [], 0
    for a, b in runs:
        if a > pos:
            out.append((pos, a, "ko"))
        out.append((a, b, "en"))
        pos = b
    if pos < len(text):
        out.append((pos, len(text), "ko"))
    # 글자 없는(문장부호·빈칸뿐) 한국어 조각은 앞 구간에 붙인다 — 그것만으로 음성을 바꾸지 않게
    merged = []
    for a, b, lg in out:
        if merged and not re.search(r"[0-9A-Za-z가-힣]", text[a:b]):
            pa, _, plg = merged[-1]
            merged[-1] = (pa, b, plg)
        else:
            merged.append((a, b, lg))
    if len(merged) > 1 and not re.search(r"[0-9A-Za-z가-힣]", text[merged[0][0]:merged[0][1]]):
        a0 = merged.pop(0)[0]
        _, b1, lg1 = merged[0]
        merged[0] = (a0, b1, lg1)
    return merged


def reading_pieces(text: str) -> list:
    """문장 하나 → 엔진에 차례로 넘길 [SpokenText] 와 언어 — [(SpokenText, 'ko'|'en')].

    각 SpokenText 의 `to_display` 는 **문장 전체(표시 글)** 기준 위치를 돌려준다."""
    out = []
    for a, b, lg in split_lang(text or ""):
        sp = normalize(text[a:b], lg, offset=a)
        if sp.text.strip():
            out.append((sp, lg))
    return out

# ── 엔진 앞 거르기 (261211-18, 영상·음성 SOT §1.14 '1·2단계 규칙' — 2단계 긴 조각 나누기는 뺐다) ─────────────
# 1단계: 엔진(자연 음성)은 글자표에 있는 글자만 소리로 만든다 — 모르는 글자(≥ ≒ ‰ ′ …)는 버리지 않고 한 자에 약 0.3초를
#   엉뚱한 소리·멈춤으로 썼다. 뜻이 있는 것은 말로, 긴 쉼(… — –)은 쉼표로, 나머지 모르는 글자는 빈칸으로.
ENGINE_MAP_KO = {"≥": " 이상 ", "≤": " 이하 ", "≒": " 약 ", "≈": " 약 ", "≠": " 같지 않음 ", "‰": " 퍼밀 ",
                 "′": "분 ", "″": "초 ", "@": " 골뱅이 ", "℃": "도 ", "㎜": " 밀리미터 ", "㎝": " 센티미터 ",
                 "㎞": " 킬로미터 ", "㎏": " 킬로그램 ", "㎡": " 제곱미터 ", "㎥": " 세제곱미터 "}
ENGINE_MAP_ANY = {"…": ", ", "—": ", ", "–": ", "}


def engine_safe(text: str, known=None, lang: str = "ko") -> str:
    """엔진에 넘길 글 — 바꿈표 적용 뒤 known(글자)가 거짓인 글자는 빈칸(NFKD 로 푼 낱글자 기준). known=None 이면 바꿈표만."""
    import unicodedata
    t = text or ""
    for a, b in ENGINE_MAP_ANY.items():
        t = t.replace(a, b)
    if lang == "ko":
        for a, b in ENGINE_MAP_KO.items():
            t = t.replace(a, b)
    if known is not None:
        t = "".join(c if c.isspace() or all(known(x) for x in unicodedata.normalize("NFKD", c)) else " " for c in t)
    t = re.sub(r"[ \t]+(?=[,.])", "", t)
    t = re.sub(r",(\s*,)+", ",", t)
    t = re.sub(r"[ \t]{2,}", " ", t).strip()
    return t.strip(" ,")
