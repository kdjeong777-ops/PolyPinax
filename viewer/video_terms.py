"""음성 인식 자막을 단어장 용어로 고치기 (동영상 보기 SOT §4.18, 261211-127).

Whisper(sherpa-onnx)는 인식 전에 용어를 알려 줄 길(프롬프트·hotword)이 없다 — 인식한 **뒤** 소리가 비슷하게 잘못 적힌 말을
단어장 용어로 바꾼다(사용자 결정: 자동으로 고치고 알림, 쓰는 사전 = 내 단어장 + 전문 용어집).

맞추기(한국어):
- 용어: 사용자 단어장(`kind='user'`)과 전문 용어집(`is_termbase=1`)의 한국어 표제어(대표 뜻) — 세 글자 이상, 내 단어장은 두 글자부터.
- 같은 글자 수(띄어쓰기 무시)에서 **한 글자만 다르고** 그 글자의 자모 차이가 `MAX_JAMO`(두 글자 용어는 1) 이하일 때.
  찾기는 '한 글자를 가린 열쇠' 색인 — 용어마다 글자 수만큼 열쇠라 큰 용어집도 가볍다.
- 낱말 첫머리에서만(앞에 한글·영숫자가 붙지 않음), 뒤의 조사는 그대로.
- **헛고침 막기**: 고칠 말이 그 자체로 어느 사전(켜진 모든 출처)에 있는 말이면 바꾸지 않는다(`안정성` → `안전성` 같은 것).
영어 자막: 다섯 글자 이상 영어 용어와 철자 하나 차이(대소문자는 용어대로).

고친 말 기억(사용자 결정 '내 단어장에 넣을지 물어 보기'): 편집 창·본문 바로 고침으로 낱말을 바꾸면 새 말을 내 단어장에
넣을지 묻는다 — 넣은 말은 다음 자막부터 위 맞추기에 쓰인다(기억은 단어장 한 곳).
"""
from __future__ import annotations

import re

from viewer.i18n import tr

MAX_JAMO = 2            # 다른 한 글자의 자모 차이 상한(두 글자 용어는 1)
MIN_SYL = 3             # 전문 용어집 용어의 가장 짧은 글자 수(내 단어장은 2)
EN_MIN = 5
_HANGUL = re.compile(r"[가-힣]")
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONG = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"


def jamo(s: str) -> str:
    out = []
    for ch in s:
        o = ord(ch) - 0xAC00
        if 0 <= o < 11172:
            out.append(_CHO[o // 588])
            out.append(_JUNG[(o % 588) // 28])
            j = _JONG[o % 28]
            if j != " ":
                out.append(j)
        else:
            out.append(ch)
    return "".join(out)


def lev(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


class Terms:
    """맞출 용어 묶음 — `ko`: {가린 열쇠: [(표제어, 글자들)]}, `en`: [(표제어, 소문자)], `known(말)`: 사전에 있는 말인가."""

    def __init__(self, ko_terms=(), en_terms=(), known=None):
        self.ko: dict = {}
        self.ko_set: set = set()
        for surface, user in ko_terms:
            syl = "".join(_HANGUL.findall(surface))
            if len(syl) < (2 if user else MIN_SYL) or syl in self.ko_set:
                continue
            self.ko_set.add(syl)
            for i in range(len(syl)):
                self.ko.setdefault(syl[:i] + "*" + syl[i + 1:], []).append((surface, syl, i))
        self.en = sorted({(t, t.lower()) for t in en_terms if len(t) >= EN_MIN}, key=lambda x: -len(x[0]))
        self._known = known or (lambda w: False)

    def __len__(self):
        return len(self.ko_set) + len(self.en)

    def close(self) -> None:
        st = self.__dict__.pop("_store", None)
        if st is not None:
            try:
                st.close()
            except Exception:
                pass

    def known(self, word: str) -> bool:
        try:
            return bool(self._known(word))
        except Exception:
            return False


def load_terms(store=None) -> Terms:
    """dict.db 에서 — 배경 스레드에서 자기 `DictStore()` 로 부른다."""
    own = store is None
    if own:
        try:
            from viewer.study.dict_store import DictStore
            store = DictStore()
        except Exception:
            return Terms()
    try:
        from viewer.study.glossary_build import _primary_ko
        ko, en = [], []
        for r in store.all_terms():
            user = (r.get("src_kind") or "") == "user"
            if not (user or r.get("src_is_termbase")):
                continue
            k = _primary_ko((r.get("term_ko") or "").strip())
            if k and _HANGUL.search(k):
                ko.append((k, user))
            e = (r.get("term_en") or "").strip()
            if e and e.isascii() and any(c.isalpha() for c in e):
                en.append(e)
        cache: dict = {}

        def known(w):
            if w not in cache:
                cache[w] = bool(store.lookup(w))
            return cache[w]
        t = Terms(ko, en, known)
        if own:                          # 자기 연결 — 다 쓰면 `close()`(같은 배경 스레드에서)
            t._store = store
        return t
    except Exception:
        return Terms()


def _fix_ko(text: str, terms: Terms) -> tuple:
    if not terms.ko:
        return text, []
    out, changes, i, n = [], [], 0, len(text)
    while i < n:
        ch = text[i]
        start_ok = _HANGUL.match(ch) and (i == 0 or not (_HANGUL.match(text[i - 1]) or text[i - 1].isalnum()))
        best = None
        if start_ok:
            # 띄어쓰기를 건너 글자를 모은다(용어가 '아스팔트 포장' 처럼 띄어 쓴 것일 수 있다)
            syl, pos = [], []
            j = i
            while j < n and len(syl) < 12:
                c = text[j]
                if _HANGUL.match(c):
                    syl.append(c); pos.append(j)
                elif c != " ":
                    break
                j += 1
                if len(syl) >= 2:
                    w = "".join(syl)
                    for k in range(len(w)):
                        for surface, tsyl, ti in terms.ko.get(w[:k] + "*" + w[k + 1:], ()):
                            if tsyl == w or ti != k:
                                continue
                            d = lev(jamo(w[k]), jamo(tsyl[k]))
                            if d > (1 if len(w) == 2 else MAX_JAMO):
                                continue
                            if best is None or (len(w), -d) > (len(best[1]), -best[3]):
                                best = (surface, w, pos[-1] + 1, d)
        if best is not None:
            surface, w, end, _d = best
            if w in terms.ko_set or terms.known(w):     # 그 자체로 있는 말 — 고치지 않는다
                best = None
            else:
                out.append(surface)
                changes.append((text[i:end], surface))
                i = end
                continue
        out.append(ch)
        i += 1
    return "".join(out), changes


def _fix_en(text: str, terms: Terms) -> tuple:
    if not terms.en:
        return text, []
    changes = []
    words = re.findall(r"[A-Za-z][A-Za-z\-]*", text)
    repl = {}
    for w in set(words):
        lw = w.lower()
        if len(lw) < EN_MIN:
            continue
        for t, tl in terms.en:
            if " " in tl:
                continue
            if lw == tl:
                continue                         # 같은 말 — 대소문자는 말한 대로 둔다
            if abs(len(lw) - len(tl)) <= 1 and len(lw) >= 7 and lev(lw, tl) == 1 and not terms.known(w):
                repl[w] = t
                break
    if not repl:
        return text, []
    def sub(m):
        w = m.group(0)
        if w in repl:
            changes.append((w, repl[w]))
            return repl[w]
        return w
    return re.sub(r"[A-Za-z][A-Za-z\-]*", sub, text), changes


def fix_text(text: str, terms: Terms) -> tuple:
    """(고친 글, [(옛 말, 새 말)])."""
    if not text or terms is None or not len(terms):
        return text, []
    t1, c1 = _fix_ko(text, terms)
    t2, c2 = _fix_en(t1, terms)
    return t2, c1 + c2


def fix_cues(cues, terms: Terms) -> tuple:
    """(고친 자막, 바꾼 곳 목록)."""
    out, changes = [], []
    for a, b, t in cues:
        t2, ch = fix_text(t, terms)
        out.append((a, b, t2))
        changes.extend(ch)
    return out, changes


# ── 고친 말 기억 ──
_PARTICLES = ("에서는", "에게서", "으로는", "에서", "에게", "까지", "부터", "처럼", "보다", "으로", "이나", "이다", "입니다",
              "을", "를", "이", "가", "은", "는", "에", "의", "로", "도", "와", "과", "만", "나", "요")


def _strip_common_tail(a: str, b: str) -> tuple:
    """둘 다 같은 조사로 끝나면 그 조사를 뗀다(`교령을`·`교량을` → `교령`·`교량`) — 말의 끝 글자는 그대로."""
    for p in _PARTICLES:
        if a.endswith(p) and b.endswith(p) and len(a) > len(p) and len(b) > len(p):
            return a[:-len(p)], b[:-len(p)]
    return a, b


def changed_words(old_cues, new_cues) -> list:
    """사용자가 바꾼 낱말 [(옛 말, 새 말)] — 같은 자리 줄끼리 낱말 단위로, 뒤에 같이 붙은 조사는 뗀다."""
    import difflib
    old = {(a, b): t for a, b, t in old_cues}
    out, seen = [], set()
    for a, b, t in new_cues:
        o = old.get((a, b))
        if o is None or o == t:
            continue
        ow, nw = o.split(), t.split()
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ow, b=nw, autojunk=False).get_opcodes():
            if op != "replace" or i2 - i1 != j2 - j1:
                continue
            for x, y in zip(ow[i1:i2], nw[j1:j2]):
                x, y = x.strip(".,!?\"'()[]…"), y.strip(".,!?\"'()[]…")
                x, y = _strip_common_tail(x, y)
                ok = (len(_HANGUL.findall(y)) >= 2) or (y.isascii() and len(y) >= 3 and y.isalpha())
                if ok and x != y and y not in seen:
                    seen.add(y)
                    out.append((x, y))
    return out


LEARN_MAX = 20     # 한 번에 묻는 고친 말 수


def _unknown(pairs, limit=LEARN_MAX) -> list:
    """단어장에 없는 (고치기 전, 고친 말) — 배경에서(자기 연결), `limit` 개를 찾으면 멈춘다(261211-145 C10 — 종전 모두 찾은 뒤 잘랐다)."""
    from viewer.study.dict_store import DictStore
    ds = DictStore()
    try:
        out = []
        for x, y in pairs:
            if not ds.lookup(y):
                out.append((x, y))
                if len(out) >= limit:
                    break
        return out
    finally:
        ds.close()


def _learn(words) -> int:
    """고친 말을 내 단어장에 — 배경에서(자기 연결, 한 커밋)."""
    from viewer.study.dict_store import DictStore
    ds = DictStore()
    try:
        for y in words:
            if _HANGUL.search(y):
                ds.add_entry(term_ko=y, commit=False)
            else:
                ds.add_entry(term_en=y, commit=False)
        ds.conn.commit()
        return len(words)
    finally:
        ds.close()


def offer_learn(mw, old_cues, new_cues, parent=None) -> int:
    """바꾼 낱말 중 단어장에 없는 것을 내 단어장에 넣을지 묻는다 — 넣은 수.
    단어장 찾기·넣기는 배경 일(`video_edit._job`)에서 — 메인에서 DictStore 를 열고 찾지 않는다(261211-145 C10)."""
    pairs = changed_words(old_cues, new_cues)
    if not pairs:
        return 0
    from viewer import video_edit
    title = tr("내 단어장에 넣기")
    st, new = video_edit._job(mw, lambda _progress: _unknown(pairs), title, cancellable=False)
    if st != "ok" or not new:
        return 0
    from PyQt6.QtWidgets import QMessageBox
    body = "\n".join("· %s → %s" % (x, y) for x, y in new)
    q = QMessageBox.question(parent or mw, title,
                             tr("고친 말을 내 단어장에 넣을까요? 다음 자막부터 비슷하게 잘못 들은 말을 이 말로 고칩니다.") + "\n\n" + body)
    if q != QMessageBox.StandardButton.Yes:
        return 0
    words = [y for _x, y in new]
    st, n = video_edit._job(mw, lambda _progress: _learn(words), title, cancellable=False)
    if st != "ok":
        if st == "err":
            mw.status.showMessage(tr("내 단어장에 넣지 못했습니다: {e}").format(e=n), 6000)
        return 0
    mw.status.showMessage(tr("내 단어장에 {n}개를 넣었습니다.").format(n=n), 6000)
    return n
