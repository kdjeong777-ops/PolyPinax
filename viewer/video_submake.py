"""자막 만들기 창의 데이터 (동영상 보기 SOT §4.20, 261211-142) — Qt 없음.

사용자 지시: 음성 인식으로 먼저 **전체 문장 자막(1차)** 을 만들고, '나누기' 로 화면 변화·말 쉼에 따라 읽기 쉬운 **최종 자막** 으로 나눈다.
번역은 1차 문장을 통째로 옮긴 뒤 원문과 같은 시간으로 나눈다(끊어진 자막을 옮기면 번역이 제대로 안 되므로). 1차는 엑셀로 내보내고
밖에서 번역한 엑셀을 불러 그 언어의 1차로 쓴다.

- 1차·번역·장면·최종은 동영상 옆 숨은 파일 `<이름>.subwork.json` 하나(`load_work`·`save_work`, `~` 임시 → os.replace).
- 낱말 = [글, 앞 띄움, 시작 ms, 끝 ms, 말 구간 번호] — `video_asr.transcribe(words_out=)` 가 준다.
- 나누기 규칙은 음성 인식 자막과 같다(`video_asr.cue_groups` — 261211-140) + 장면 바뀜 자리(무른 경계).
- 번역 열은 원문 조각의 글자 비율로 가장 가까운 띄어쓰기에서 자른다(`video_subedit.cut_ratio`).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

WORK_VERSION = 1
WORK_MAX_BYTES = 16 * 1024 * 1024   # 261211-145 C6: 이보다 큰 1차 파일은 읽지 않는다(문장 수천 줄도 수 MB — 망가진 파일·다른 것)
SCENE_THR = 0.3          # ffmpeg 장면 점수 문턱(0~1) — 넘으면 장면 바뀜
_BAD_NAME = re.compile(r'[\\/:*?"<>|\s]+')


# ── subwork 파일 ──
def hide(p) -> None:
    """Windows 숨김 속성(FILE_ATTRIBUTE_HIDDEN 0x02) — 실패는 넘어간다(다른 OS·권한)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        a = k.GetFileAttributesW(str(p))
        if a != -1 and a != 0xFFFFFFFF and not a & 0x02:
            k.SetFileAttributesW(str(p), a | 0x02)
    except Exception:
        pass


def work_path(video) -> Path:
    p = Path(str(video))
    return p.with_name(p.stem + ".subwork.json")


def new_work(lang: str, sents=(), scenes=()) -> dict:
    """`sents` — 문장 낱말 묶음들(`video_asr.sentences`)."""
    return {"version": WORK_VERSION, "lang": lang or "", "sentences": [sent_of(ws) for ws in sents if ws],
            "langs": {}, "scenes": [int(s) for s in scenes or ()], "final": None}


def sent_of(ws) -> dict:
    from viewer import video_asr
    ws = [[str(w[0]), str(w[1]), int(w[2]), int(w[3]), int(w[4]) if len(w) > 4 else 0] for w in ws]
    return {"a": ws[0][2], "b": ws[-1][3], "text": video_asr.join_words(ws), "words": ws}


class WorkReadOnly(Exception):
    """이 판이 쓰면 안 되는 1차 파일(더 새 판·클라우드 전용·너무 큼) — 저장을 막는다(261211-145 C2, 릴리스 SOT §2.4 ③)."""


_NEWER_LOGGED = set()


def log_newer(ver: int) -> None:
    """더 새 판 1차 파일을 만났다 — error.log 에 한 줄(판마다 프로세스에 한 번, 이름·경로는 적지 않는다).
    릴리스 SOT §2.4 ③(261211-150 C3 — 종전 읽기만 하고 기록이 없었다)."""
    if ver in _NEWER_LOGGED:
        return
    _NEWER_LOGGED.add(ver)
    try:
        from viewer import settings_store
        settings_store._log_error("[subwork] newer version %d > %d — read only, not overwritten" % (ver, WORK_VERSION))
    except Exception:
        pass


def _peek_version(p) -> int:
    """있는 1차 파일의 판(없거나 읽을 수 없으면 0) — 배경에서만. 더 새 판이면 error.log 에 한 줄(`log_newer`)."""
    try:
        if os.path.getsize(p) > WORK_MAX_BYTES:
            return 0
        with open(p, encoding="utf-8") as f:
            w = json.load(f)
        v = int(w.get("version", 0) or 0) if isinstance(w, dict) else 0
    except (OSError, ValueError, TypeError):
        return 0
    if v > WORK_VERSION:
        log_newer(v)
    return v


def load_work(video):
    """dict 또는 None(없음·읽을 수 없음). **배경에서 부른다**(261211-145 C6 — 큰 파일·클라우드 전용이 메인을 세우지 않게).
    더 새 판(`version` > `WORK_VERSION`)·클라우드 전용·`WORK_MAX_BYTES` 넘음이면 `_readonly` 가 있는 dict — 창은 읽기만,
    저장은 막는다(261211-145 C2 — 종전에는 None 을 돌려 새 1차를 만들고 저장이 더 새 판을 판 1로 덮어썼다)."""
    p = work_path(video)
    try:
        st = os.stat(p)
    except OSError:
        return None
    from viewer import video_io
    if video_io.is_cloud(p):
        return _ro("cloud")
    if st.st_size > WORK_MAX_BYTES:
        return _ro("big")
    try:
        with open(p, encoding="utf-8") as f:
            w = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(w, dict):
        return None
    try:
        ver = int(w.get("version", 0) or 0)
    except (TypeError, ValueError):
        ver = 0
    newer = ver > WORK_VERSION
    if newer:
        log_newer(ver)
    if not isinstance(w.get("sentences"), list):
        return _ro("newer") if newer else None
    w.setdefault("lang", "")
    w.setdefault("langs", {})
    w.setdefault("scenes", [])
    w.setdefault("final", None)
    try:
        for s in w["sentences"]:
            s["words"] = [list(x) + [0] * (5 - len(x)) for x in s.get("words") or []]
    except (TypeError, AttributeError):
        return _ro("newer") if newer else None
    if newer:
        w["_readonly"] = "newer"
    return w


def _ro(why) -> dict:
    w = new_work("")
    w["_readonly"] = why
    return w


def readonly(work) -> str:
    """'' 이면 저장해도 된다 — 아니면 까닭('newer'·'cloud'·'big')."""
    return str((work or {}).get("_readonly") or "")


def save_work(video, work: dict) -> Path:
    """배경에서 — `~` 임시 → os.replace. 읽기 전용 1차·이미 있는 더 새 판 파일은 덮어쓰지 않는다(`WorkReadOnly`, 261211-145 C2).
    쓴 뒤 숨김 속성(261211-145 C13 — '동영상 옆 숨은 파일', §4.20 의 1)."""
    dst = work_path(video)
    if readonly(work):
        raise WorkReadOnly(readonly(work))
    if dst.exists() and _peek_version(dst) > WORK_VERSION:
        raise WorkReadOnly("newer")
    tmp = dst.with_name("~" + dst.name)
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(work, f, ensure_ascii=False)
        os.replace(tmp, dst)
        hide(dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return dst


def codes(work: dict) -> list:
    return list((work.get("langs") or {}).keys())


# ── 1차(문장) 표 줄 ↔ work ──
def sent_rows(work: dict) -> list:
    """[(시작, 끝, 원문, 번역…)] — 번역 열 차례는 `codes(work)`."""
    cs = codes(work)
    out = []
    for i, s in enumerate(work["sentences"]):
        out.append((int(s["a"]), int(s["b"]), s["text"]) + tuple(_at(work["langs"][c], i) for c in cs))
    return out


def _at(lst, i) -> str:
    return str(lst[i]) if i < len(lst) and lst[i] is not None else ""


def retime(ws, text: str, a: int, b: int) -> list:
    """글 `text` 의 낱말 시각 — 고치지 않은 글이면 그대로, 고쳤으면 원래 낱말들의 소리 시각을 글자 비율로 다시 나눠 놓는다
    (원래 낱말이 없으면 [a, b] 에 고르게). 모두 [a, b] 안으로."""
    from viewer import video_asr
    toks = video_asr._tokens(" ".join(str(text or "").split()))
    if not toks:
        return []
    ws = [w for w in ws if w[3] > w[2]]
    if ws and " ".join(video_asr.join_words(ws).split()) == " ".join(str(text).split()):
        return [[w[0], w[1], max(a, min(b, w[2])), max(a, min(b, w[3])), w[4]] for w in ws]
    if not ws:
        ws = [["", "", a, max(a + 1, b), -1]]
    segs, tot = [], 0
    for w in ws:
        segs.append((tot, w[2], w[3], w[4]))
        tot += w[3] - w[2]

    def at(pos):
        for t0, sa, sb, span in reversed(segs):
            if pos >= t0:
                return min(sb, sa + (pos - t0)), span
        return segs[0][1], segs[0][3]
    lens = [len(tk) + 1 for tk, _s in toks]
    total = sum(lens)
    out, c = [], 0
    for (tk, sep), k in zip(toks, lens):
        x0, span = at(tot * c / total)
        x1, _sp = at(tot * (c + k) / total - 1e-6)
        out.append([tk, sep, max(a, min(b, int(x0))), max(a, min(b, int(max(x1, x0 + 1)))), span])
        c += k
    return out


def apply_sent_rows(work: dict, rows) -> None:
    """1차 표 줄(고친 것) → work. 줄마다 원래 낱말 중 가운데 시각이 그 줄 안인 것을 가져와 글에 맞춰 다시 놓는다."""
    cs = codes(work)
    pool = sorted((w for s in work["sentences"] for w in s["words"]), key=lambda w: w[2])
    rows = sorted(rows, key=lambda r: (r[0], r[1]))
    take = [[] for _r in rows]
    for w in pool:
        m = (w[2] + w[3]) / 2.0
        k = next((i for i, r in enumerate(rows) if r[0] <= m < r[1]), None)
        if k is not None:
            take[k].append(w)
    sents, langs = [], {c: [] for c in cs}
    for r, ws in zip(rows, take):
        a, b, text = int(r[0]), int(r[1]), str(r[2])
        words = retime(ws, text, a, b)
        sents.append({"a": a, "b": b, "text": " ".join(text.split()), "words": words})
        for k, c in enumerate(cs):
            langs[c].append(str(r[3 + k]) if 3 + k < len(r) else "")
    work["sentences"] = sents
    work["langs"] = langs


def set_lang(work: dict, code: str, texts) -> None:
    """1차 번역 열(문장마다) — 있으면 바꾸고, 나눈 뒤면 최종 자막에도 그 언어 열을 나눠 넣는다(§4.20 의 4)."""
    n = len(work["sentences"])
    vals = [str(t or "") for t in list(texts)[:n]] + [""] * max(0, n - len(texts))
    had = code in work["langs"]
    work["langs"][code] = vals
    if work.get("final") is not None:
        k = 3 + codes(work).index(code)
        col = lang_into_final(work, work["final"], code)
        new = []
        for row, t in zip(work["final"], col):
            row = list(row) + [""] * max(0, k + 1 - len(row))
            row[k] = t
            new.append(row)
        work["final"] = new
    return had


# ── 나누기 ──
def cut_parts(text: str, fracs) -> list:
    """글을 누적 비율 `fracs`(마지막 1 빼고, 오름차순)로 여러 조각 — 가장 가까운 띄어쓰기에서."""
    from viewer.video_subedit import cut_ratio
    out, rest, used = [], " ".join(str(text or "").split()), 0.0
    for f in fracs:
        r = (f - used) / max(1e-9, 1.0 - used)
        left, rest = cut_ratio(rest, r)
        out.append(left)
        used = f
    out.append(rest)
    return out


def _fracs(lens) -> list:
    tot = float(sum(lens)) or 1.0
    acc, out = 0, []
    for n in lens[:-1]:
        acc += n
        out.append(acc / tot)
    return out


def _wrapped(text: str) -> str:
    from viewer import video_asr
    return "\n".join(video_asr._wrap(" ".join(str(text or "").split()), video_asr.ASR_LINE_CHARS))


def split_all(work: dict) -> list:
    """1차 문장 → 최종 줄 [[시작, 끝, 원문, 번역…]] — 문장마다 낱말 시각으로 나누고(장면 바뀜·말 쉼·두 줄),
    번역은 원문 조각의 글자 비율로 같은 줄에(원문과 같은 시간 — 사용자 지시)."""
    from viewer import video_asr
    cs = codes(work)
    scenes = work.get("scenes") or ()
    groups, owner = [], []
    for i, s in enumerate(work["sentences"]):
        ws = s["words"] or retime([], s["text"], s["a"], s["b"])
        for g in video_asr.cue_groups(ws, [x for x in scenes if s["a"] < x < s["b"]]):
            groups.append(g)
            owner.append(i)
    times = video_asr.cues_of(groups)
    if len(times) != len(groups):            # 빈 글이 끼면 차례가 어긋난다 — 묶음 시각 그대로
        times = [(g[0][2], g[-1][3], video_asr.join_words(g)) for g in groups]
    rows = [[a, b, t] for a, b, t in times]
    for i in sorted(set(owner)):
        ks = [k for k, o in enumerate(owner) if o == i]
        fr = _fracs([len(video_asr.join_words(groups[k])) for k in ks])
        for c in cs:
            parts = cut_parts(_at(work["langs"][c], i), fr)
            for k, p in zip(ks, parts):
                rows[k].append(_wrapped(p))
    for r in rows:
        r += [""] * (3 + len(cs) - len(r))
    return rows


def lang_into_final(work: dict, final, code: str) -> list:
    """나눈 뒤 더한 언어 — 최종 줄마다 그 언어 글(§4.20 의 4: 줄 가운데 시각이 든 1차 문장의 번역을 그 문장 줄들의 원문 글자 비율로)."""
    sents = work["sentences"]
    tr_ = work["langs"].get(code) or []
    own = []
    for r in final:
        m = (int(r[0]) + int(r[1])) / 2.0
        k = next((i for i, s in enumerate(sents) if s["a"] <= m <= s["b"]), None)
        if k is None and sents:
            k = min(range(len(sents)), key=lambda i: min(abs(sents[i]["a"] - m), abs(sents[i]["b"] - m)))
        own.append(k)
    out = [""] * len(final)
    for i in sorted({k for k in own if k is not None}):
        ks = [j for j, o in enumerate(own) if o == i]
        fr = _fracs([len(" ".join(str(final[j][2]).split())) for j in ks])
        for j, p in zip(ks, cut_parts(_at(tr_, i), fr)):
            out[j] = _wrapped(p)
    return out


# ── 저장(최종 → .srt) ──
def lang_target(video, code: str) -> Path:
    p = Path(str(video))
    return p.with_name("%s.%s.srt" % (p.stem, code))


def final_files(video, work: dict, orig_dst=None, rows=None) -> list:
    """[(경로, 줄)] — 원문은 `orig_dst`(없으면 `<이름>.srt`), 번역은 `<이름>.<언어>.srt`, 빈 글 줄은 빼고.
    `rows` — 쓸 줄(없으면 최종 자막). 261211-171: 전체 문장 그대로 적용은 `sent_rows(work)` 를 준다."""
    from viewer import video_asr
    rows = (work.get("final") or []) if rows is None else rows
    out = [(Path(str(orig_dst)) if orig_dst else video_asr.target(video),
            [(int(r[0]), int(r[1]), str(r[2])) for r in rows if str(r[2]).strip()])]
    for k, c in enumerate(codes(work)):
        cues = [(int(r[0]), int(r[1]), str(r[3 + k])) for r in rows if 3 + k < len(r) and str(r[3 + k]).strip()]
        if cues:
            out.append((lang_target(video, c), cues))
    return out


def align_texts(spans, cues) -> list:
    """261211-171: 다른 자막 파일의 줄을 시간 칸들(`spans` = [(시작, 끝)])에 — 줄 가운데 시각이 든 칸에 글을 띄어 잇는다(없으면 빈 글)."""
    out = [[] for _s in spans]
    for c in sorted(cues, key=lambda c: c[0]):
        m = (int(c[0]) + int(c[1])) / 2.0
        k = next((i for i, (a, b) in enumerate(spans) if a <= m < b), None)
        if k is None and spans:                       # 어느 칸에도 들지 않으면 가장 가까운 칸
            k = min(range(len(spans)), key=lambda i: min(abs(spans[i][0] - m), abs(spans[i][1] - m)))
        if k is not None and str(c[2]).strip():
            out[k].append(" ".join(str(c[2]).split()))
    return [" ".join(t) for t in out]


def work_from_files(video, files, k: int = 0) -> dict:
    """261211-171(§4.22): 1차 파일이 없는 동영상의 '자막 만들기·관리' — 옆 자막 파일 `files`([(경로, 줄)])의 `k` 번째를 원문으로,
    1차 = 그 줄을 문장으로 이어(§4.20 의 1), **최종 = 그 파일의 줄 그대로**(지금 자막을 곧바로 고치게). 언어 꼬리가 있는 다른 파일은
    번역 열로(최종은 시각 칸에, 1차는 문장 칸에 `align_texts`). 같은 언어 꼬리가 둘이면 앞 것만."""
    from viewer import video_subs
    if not files:
        return new_work("")
    k = k if 0 <= k < len(files) else 0
    f0, cues0 = files[k]
    lang = video_subs.lang_tag(f0) or ""
    w = new_work(lang if lang in ("ko", "en", "ja", "zh") else "", sentences_from_cues(cues0))
    rows0 = [(int(c[0]), int(c[1]), " ".join(str(c[2]).split())) for c in sorted(cues0, key=lambda c: c[0]) if str(c[2]).strip()]
    final = [list(r) for r in rows0]
    sspans = [(int(x["a"]), int(x["b"])) for x in w["sentences"]]
    fspans = [(r[0], r[1]) for r in rows0]
    for i, (f, cues) in enumerate(files):
        c = video_subs.lang_tag(f) or ""
        if i == k or not c or c == lang or c in w["langs"]:
            continue
        w["langs"][c] = align_texts(sspans, cues)
        for row, t in zip(final, align_texts(fspans, cues)):
            row.append(t)
    w["final"] = final if final else None
    return w


# ── 기존 자막 → 1차 문장(음성 인식을 하지 않은 동영상 — §4.20 의 7) ──
def sentences_from_cues(cues) -> list:
    """끊어진 자막 줄 → 문장 낱말 묶음 — 줄 안 낱말은 그 줄 시각에 글자 비례, 줄마다 말 구간 번호가 달라 쉼이 무른 경계가 된다."""
    from viewer import video_asr
    words = []
    for k, c in enumerate(sorted(cues, key=lambda c: c[0])):
        for w in retime([], " ".join(str(c[2]).split()), int(c[0]), int(c[1])):
            words.append(w[:4] + [k])
    return video_asr.sentences(words)


# ── 엑셀 ──
def ms_text(ms) -> str:
    ms = max(0, int(ms))
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    s, r = divmod(r, 1000)
    return "%d:%02d:%02d.%03d" % (h, m, s, r)


def parse_ms(v):
    """엑셀 칸 시각 → ms 또는 None — 글 'H:MM:SS.mmm'·'MM:SS,mmm'·초 숫자·엑셀 시각(time·timedelta·하루 비율)."""
    import datetime as _dt
    if v is None or v == "":
        return None
    if isinstance(v, _dt.timedelta):
        return int(round(v.total_seconds() * 1000))
    if isinstance(v, _dt.time):
        return int(((v.hour * 60 + v.minute) * 60 + v.second) * 1000 + v.microsecond // 1000)
    if isinstance(v, (int, float)):
        return int(round(float(v) * 1000))
    m = re.fullmatch(r"\s*(?:(\d+):)?(\d+):(\d+)(?:[.,](\d+))?\s*", str(v))
    if m:
        h, mi, s, f = m.groups()
        return ((int(h or 0) * 60 + int(mi)) * 60 + int(s)) * 1000 + int(((f or "0") + "00")[:3])
    try:
        return int(round(float(str(v).strip()) * 1000))
    except ValueError:
        return None


def code_of(header) -> str:
    """엑셀 머리글 → 언어 꼬리(파일 이름에 못 쓰는 글자·띄어쓰기는 뺌)."""
    return _BAD_NAME.sub("", str(header or "")).strip(".").lower()[:20]


def excel_out(work: dict, dst, heads) -> Path:
    """1차 문장 → 엑셀(시트 하나): 번호·시작·끝·원문·번역 언어들 — 오른쪽에 열을 더해 밖에서 번역한다. `heads` = 앞 네 머리글."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    dst = Path(str(dst))
    cs = codes(work)
    wb = Workbook()
    ws = wb.active
    ws.title = str(heads[0])[:31] or "subtitles"
    ws.append(list(heads[1:]) + [work.get("lang") or "orig"] + cs)
    for k, (a, b, t, *rest) in enumerate(sent_rows(work)):
        ws.append([k + 1, ms_text(a), ms_text(b), t] + list(rest))
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col, w in zip("ABCD", (7, 13, 13, 70)):
        ws.column_dimensions[col].width = w
    for k in range(len(cs)):
        ws.column_dimensions[chr(ord("E") + k)].width = 70 if k < 20 else 20
    for row in ws.iter_rows(min_row=2):
        for cell in row[3:]:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    tmp = dst.with_name("~" + dst.name)
    try:
        wb.save(tmp)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return dst


def excel_in(path) -> dict:
    """엑셀 → {"orig": 원문 머리글, "langs": {언어: [글…]}, "rows": [(번호, 시작, 끝, 원문)]} — 첫 시트, 첫 줄 머리글.
    다섯째 열부터가 번역(머리글 = 언어). 줄 차례는 번호(없으면 차례)."""
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = list(next(it, ()) or ())
        rows = [list(r) for r in it if r and any(x not in (None, "") for x in r)]
    finally:
        wb.close()
    return _table(head, rows)


CSV_ENC = "utf-8-sig"        # 261211-171: CSV 는 BOM 붙은 UTF-8 — 엑셀이 한글을 바로 읽는다


def csv_out(work: dict, dst, heads) -> Path:
    """261211-171(§4.22): 엑셀과 같은 열(번호·시작·끝·원문·번역 언어들)의 CSV — `~` 임시 → os.replace."""
    import csv
    dst = Path(str(dst))
    tmp = dst.with_name("~" + dst.name)
    try:
        with open(tmp, "w", encoding=CSV_ENC, newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(list(heads[1:]) + [work.get("lang") or "orig"] + codes(work))
            for k, (a, b, t, *rest) in enumerate(sent_rows(work)):
                wr.writerow([k + 1, ms_text(a), ms_text(b), t] + list(rest))
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return dst


def csv_in(path) -> dict:
    """CSV → `excel_in` 과 같은 꼴. BOM·UTF-8 을 먼저, 안 되면 CP949(한글 엑셀이 'CSV' 로 저장한 것)."""
    import csv
    raw = Path(str(path)).read_bytes()
    for enc in (CSV_ENC, "cp949"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    rows = [list(r) for r in csv.reader(text.splitlines())]
    head = rows[0] if rows else []
    body = [[None if x == "" else x for x in r] for r in rows[1:] if any(str(x).strip() for x in r)]
    return _table(head, body)


def table_in(path) -> dict:
    """261211-171: 받기 한 길 — 꼬리가 .csv 면 CSV, 아니면 엑셀."""
    return csv_in(path) if Path(str(path)).suffix.lower() == ".csv" else excel_in(path)


def table_out(work: dict, dst, heads) -> Path:
    return csv_out(work, dst, heads) if Path(str(dst)).suffix.lower() == ".csv" else excel_out(work, dst, heads)


def _table(head, rows) -> dict:
    langs, order = {}, []
    for j, h in enumerate(head[4:], start=4):
        c = code_of(h)
        if c and c not in langs:
            langs[c] = j
            order.append(c)
    out_rows = []
    for k, r in enumerate(rows):
        r = r + [None] * (max(4, len(head)) - len(r))
        try:
            no = int(r[0])
        except (TypeError, ValueError):
            no = k + 1
        out_rows.append((no, parse_ms(r[1]), parse_ms(r[2]), "" if r[3] is None else str(r[3]), r))
    out_rows.sort(key=lambda x: x[0])
    return {"orig": code_of(head[3]) if len(head) > 3 else "",
            "langs": {c: ["" if x[4][j] is None else " ".join(str(x[4][j]).split()) for x in out_rows] for c, j in langs.items()},
            "order": order,
            "rows": [x[:4] for x in out_rows],
            "nos": [x[0] for x in out_rows]}


def excel_langs_for(work: dict, got: dict) -> dict:
    """엑셀 번역 열 → 문장마다(번호 = 1차 줄 번호, 없는 번호는 빈 글)."""
    n = len(work["sentences"])
    out = {}
    for c in got["order"]:
        vals = [""] * n
        for no, t in zip(got["nos"], got["langs"][c]):
            if 1 <= no <= n:
                vals[no - 1] = t
        out[c] = vals
    return out


def update_from_table(work: dict, got: dict) -> dict:
    """261211-171(§4.22, 사용자 지시 '엑셀로 작업한 자막을 원문 자막을 포함하여 모두 업데이트하여 1차 작업을 업데이트'):
    받은 표(엑셀·CSV)로 1차를 **원문·시각까지** 갈아 낀다 — 줄 = 표의 줄(번호 차례). 시각 칸이 비면 같은 번호의 지금 1차 시각,
    그것도 없으면 그 줄은 뺀다. 원문을 고친 줄은 낱말 시각을 다시 놓는다(`apply_sent_rows`). 번역 열(원문 언어가 아닌 머리글)은
    문장마다 넣고(`set_lang` — 나눈 뒤면 최종에도). 1차가 비어 있으면 `work_from_excel` 길.
    돌려줌 {"rows": 1차 줄 수, "changed": 원문·시각이 바뀐 줄 수, "langs": [글이 있는 번역 언어]}."""
    own = work.get("lang") or ""
    if not work["sentences"]:
        w = work_from_excel(got, own)
        w["scenes"] = work.get("scenes") or []
        work.clear()
        work.update(w)
        own = work.get("lang") or ""
        changed = len(work["sentences"])
        file_langs = excel_langs_for(work, got)
    else:
        old = sent_rows(work)
        pairs = []
        for i, (no, a, b, t) in enumerate(got["rows"]):
            cur = old[no - 1] if 1 <= no <= len(old) else None
            a = a if a is not None else (cur[0] if cur else None)
            b = b if b is not None else (cur[1] if cur else None)
            t = " ".join(str(t or "").split())
            if a is None or b is None or b <= a or not t:
                continue
            row = (int(a), int(b), t) + (tuple(cur[3:]) if cur else ("",) * len(codes(work)))
            pairs.append((row, {c: got["langs"][c][i] for c in got["order"]}))
        if not pairs:
            return {"rows": 0, "changed": 0, "langs": []}
        pairs.sort(key=lambda p: (p[0][0], p[0][1]))          # apply_sent_rows 와 같은 차례(시작 순, 안정 정렬)
        rows = [p[0] for p in pairs]
        before = [(r[0], r[1], r[2]) for r in old]
        after = [(r[0], r[1], r[2]) for r in rows]
        changed = sum(1 for r in after if r not in set(before)) + max(0, len(before) - len(after))
        if after != before:
            apply_sent_rows(work, rows)
            if work.get("final") is not None:
                work["final_stale"] = True           # 원문·시각을 바꿨다 — 최종은 다시 나눠야 반영(창이 알린다)
        file_langs = {c: [p[1][c] for p in pairs] for c in got["order"]}
    langs = {c: v for c, v in file_langs.items() if c != own and any(v)}
    for c, v in langs.items():
        set_lang(work, c, v)
    return {"rows": len(work["sentences"]), "changed": changed, "langs": list(langs)}


def work_from_excel(got: dict, lang: str = "") -> dict:
    """1차가 없는 동영상 — 엑셀의 시작·끝·원문으로 1차를 만든다(낱말 시각은 글자 비례)."""
    sents = []
    for k, (_no, a, b, t) in enumerate(got["rows"]):
        if a is None or b is None or b <= a or not str(t).strip():
            continue
        ws = [w[:4] + [k] for w in retime([], t, a, b)]
        if ws:
            sents.append(ws)
    w = new_work(lang or got.get("orig") or "", sents)
    return w


# ── 번역(내장, 배경) ──
def pair_of(work: dict) -> str:
    """원문 → 내장 번역 방향('en-ko'·'ko-en') 또는 ''(내장 번역이 없는 언어)."""
    lang = work.get("lang") or ""
    if lang == "en":
        return "en-ko"
    if lang == "ko":
        return "ko-en"
    if lang:
        return ""
    from viewer.study import offline_mt
    return offline_mt.detect_pair([s["text"] for s in work["sentences"]])


def translate(texts, pair: str, progress=None):
    """문장들 → 번역 글들(배경 스레드 — 응답성 SOT) 또는 None(취소). `progress(done, total)` 이 False 면 취소."""
    from viewer.study import offline_mt as mt
    eng = mt.Engine()
    out = []
    try:
        for k, t in enumerate(texts):
            if progress is not None and progress(k, len(texts)) is False:
                return None
            out.append(mt.translate_styled(eng, t, pair) if str(t).strip() and mt.needs_translation(t, pair) else str(t))
    finally:
        try:
            eng.unload()
        except Exception:
            pass
    return out


# ── 장면 바뀜(배경) ──
def scene_cuts(src, progress=None, duration_s: float = 0.0) -> list:
    """동영상의 장면 바뀜 ms 목록 — ffmpeg `select=gt(scene,SCENE_THR)` + showinfo. 실패·멈춤이면 [](말 쉼·길이로만 나눈다).
    `progress(done_s, total_s)` 가 False 면 곧바로 멈추고 None(261211-145 C4 — `-progress` 로 1초마다 진행, 기다리는 동안에도 취소,
    `PIPE_STALL_S` 동안 아무것도 없으면 죽인다)."""
    import subprocess
    from viewer.video_io import _ffmpeg, CREATE_NO_WINDOW, pipe_items, VideoStalled
    args = [_ffmpeg(), "-hide_banner", "-nostdin", "-nostats", "-progress", "pipe:2", "-stats_period", "1", "-i", str(src), "-an", "-sn",
            "-vf", "scale=160:-2,select='gt(scene,%s)',showinfo" % SCENE_THR, "-f", "null", "-"]
    try:
        p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
    except OSError:
        return []
    out = []
    done = [0.0]
    stop = [False]

    def cancelled():
        if progress is not None and progress(done[0], max(duration_s, done[0])) is False:
            stop[0] = True
        return stop[0]
    try:
        for line in pipe_items(p, p.stderr, cancelled):
            if line is None:
                return None
            if line.startswith(b"out_time_us=") or line.startswith(b"out_time_ms="):
                try:
                    done[0] = max(done[0], int(line.split(b"=", 1)[1]) / 1e6)
                except ValueError:
                    pass
                continue
            m = re.search(rb"pts_time:\s*([0-9.]+)", line)
            if m and b"Parsed_showinfo" in line:
                out.append(int(round(float(m.group(1)) * 1000)))
    except VideoStalled:
        return []
    finally:
        if p.poll() is None:
            p.kill()
        try:
            p.stderr.close()
        except OSError:
            pass
        p.wait()
    return out
