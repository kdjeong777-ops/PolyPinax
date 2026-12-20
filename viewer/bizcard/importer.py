"""명함 들이기 — 폴더 훑기 + 배경 인식 (명함 SOT §5.10, P2).

`scan_folder(folder)` 는 파일 시스템만 본다(빠름). `ImportWorker` 는 차례로 인식하고 결과를 `bizcard.db` 의
`recog` 캐시에 남긴다 — 다시 열면 캐시에서 곧바로. ★ 명함 글은 로그·예외 메시지에 싣지 않는다(§2.1).
"""
from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

import threading

from PyQt6.QtCore import QObject, pyqtSignal

from viewer.bizcard import recognize as R

PDF_DIR = "pdf"
HEIF_EXTS = (".heic", ".heif")         # 아이폰 사진 — 읽기 전에 JPG 로(명함 SOT §5.10 'HEIC', 261129-6). 값은 photo_io.HEIF_EXTS 와 같다
IMG_IN = tuple(R.IMG_EXTS) + HEIF_EXTS  # 명함 폴더 훑기가 원천으로 받는 그림


class HeifUnavailable(Exception):
    """이 PC 에서 HEIC 를 열 수 없음(해독기 pi-heif 없음) — '사진 없음' 대신 이 까닭을 알린다(261129-6)."""


def heic_cache_dir() -> Path:
    from viewer import settings_store
    d = Path(settings_store.local_data_dir()) / "bizcard_heic"
    d.mkdir(parents=True, exist_ok=True)
    return d


def readable(path) -> str:
    """명함 그림을 읽을 수 있는 경로로 — HEIC(확장자나 파일 머리 — 아이폰은 .JPG 이름으로도 낸다)면 이 PC 로컬 캐시의 JPG
    (방향 반영·EXIF 뺌 — `people.save_person_photo`, 한 번 만들면 다시 쓰고 원본은 그대로), 아니면 그대로. 배경에서 부른다(261129-6)."""
    from viewer import photo_io
    if not path or not photo_io.is_heif(path):
        return path
    if not photo_io.heif_ready():
        raise HeifUnavailable("heif")
    out = heic_cache_dir() / (_heic_key(path) + ".jpg")
    if not out.exists():
        from viewer.bizcard.people import save_person_photo
        save_person_photo(str(path), str(out))
    return str(out)


def _heic_key(path) -> str:
    import hashlib
    st = os.stat(path)
    return hashlib.sha1(("%s|%d|%d" % (os.path.normcase(os.path.abspath(str(path))), st.st_size, st.st_mtime_ns)).encode("utf-8")).hexdigest()


def prune_heic(folder) -> int:
    """HEIC 캐시 JPG 가운데 지금 명함 폴더의 HEIC 원천이 안 쓰는 것을 지운다(개인정보 — 지운 명함의 그림이 남지 않게, 얼굴 캐시와 같은 때). 반환 = 지운 수."""
    from viewer import photo_io
    keep = set()
    for it in scan_folder(folder) if folder and os.path.isdir(str(folder)) else []:
        for p in (it.front, it.back):
            try:
                if p and photo_io.is_heif(p):
                    keep.add(_heic_key(p) + ".jpg")
            except OSError:
                pass
    n = 0
    try:
        for f in heic_cache_dir().iterdir():
            if f.name not in keep:
                try:
                    f.unlink()
                    n += 1
                except OSError:
                    pass
    except OSError:
        pass
    return n
OUT_DIR = "정리"          # 정리본 기본 폴더 이름(D10) — 훑기에서 뺀다


@dataclass
class CardItem:
    key: str                     # 원천 열쇠 = 원본 PDF, 없으면 앞면 그림
    base: str                    # 묶음 이름(파일 이름 앞부분)
    front: str = ""              # 앞면 그림(없을 수 있다 — PDF 만)
    back: str = ""
    pdf: str = ""
    scanned: str = ""            # YYYY-MM-DD (D7 — 원천 파일 날짜)
    sig: str = ""
    result: dict = field(default_factory=dict)
    edit: dict = field(default_factory=dict)


def _date_of(paths) -> str:
    ts = []
    for p in paths:
        if p:
            try:
                ts.append(os.path.getmtime(p))
            except OSError:
                pass
    return time.strftime("%Y-%m-%d", time.localtime(min(ts))) if ts else ""


def _split(stem: str):
    for suf in R.FRONT_SUFFIXES:
        if stem.endswith(suf):
            return stem[: -len(suf)], "front"
    for suf in R.BACK_SUFFIXES:
        if stem.endswith(suf):
            return stem[: -len(suf)], "back"
    return stem, "front"


def scan_folder(folder) -> list:
    """폴더(하위는 `pdf\\` 만) → [CardItem], 이름 차례. PDF 가 있는 명함의 PNG 짝은 원천으로 쓰지 않는다."""
    folder = Path(folder)
    groups = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    for n in names:
        p = folder / n
        if p.is_file() and p.suffix.lower() == ".pdf":
            groups.setdefault(p.stem, {}).setdefault("pdf", str(p))    # 261117-9: 원본 PDF 가 그림 옆에 있어도(사용자가 옮김)
            continue
        if not p.is_file() or p.suffix.lower() not in IMG_IN:            # HEIC 도(261129-6)
            continue
        base, side = _split(p.stem)
        g = groups.setdefault(base, {})
        g.setdefault(side, str(p))           # 같은 면이 여럿이면 이름 차례 첫째
    pdir = folder / PDF_DIR
    if pdir.is_dir():
        for n in sorted(os.listdir(pdir)):
            p = pdir / n
            if p.is_file() and p.suffix.lower() == ".pdf":
                groups.setdefault(p.stem, {}).setdefault("pdf", str(p))
    out = []
    for base in sorted(groups):
        g = groups[base]
        if not (g.get("front") or g.get("pdf")):
            continue                          # 뒷면만 있는 묶음은 건너뛴다
        key = g.get("pdf") or g.get("front")
        out.append(CardItem(key=key, base=base, front=g.get("front", ""), back=g.get("back", ""),
                            pdf=g.get("pdf", ""), scanned=_date_of([g.get("pdf"), g.get("front")])))
    return out


def result_dict(res: "R.CardResult") -> dict:
    d = asdict(res)
    d["phones"] = [list(x) for x in res.phones]
    return d


class ImportWorker(QObject):
    """차례로 인식 — 한 장마다 `itemDone(index, result, edit, 명함)`. 캐시에 있으면 읽지 않는다.
    `workers.run_in_thread` 로 돌린다(응답성 SOT §4.3 — QThread 를 직접 상속하지 않는다).
    ★ 명함(_items 의 원소)을 신호에 싣는다 — 받는 쪽이 `sender()` 로 워커를 찾으면, 워커가 끝나 `deleteLater` 로 먼저 지워진 뒤
    쌓여 있던 신호를 받을 때 지워진 객체를 가리켜 접근 위반으로 죽었다(261129-31)."""
    itemDone = pyqtSignal(int, dict, dict, object)
    progressed = pyqtSignal(int, int)
    finishedAll = pyqtSignal(bool)        # True = 끝까지, False = 멈춤
    finished = pyqtSignal()               # run_in_thread 가 스레드를 닫는 신호

    def __init__(self, items: list, db=None, ui_lang: str = "ko", force: bool = False, rows=None):
        """force = 캐시를 건너뛰고 다시 읽기(261117-15 [다시 읽기]), rows = 신호에 실을 표 줄 번호(없으면 차례)."""
        super().__init__()
        self._items = list(items)
        self._force = bool(force)
        self._rows = list(rows) if rows is not None else list(range(len(self._items)))
        self._db = db
        self._lang = ui_lang
        self._stop = False
        self.done_event = threading.Event()   # 창을 닫을 때 기다린다

    def request_cancel(self):
        self._stop = True

    def run(self):
        try:
            self._run()
        finally:
            self.done_event.set()
            self.finished.emit()

    PARALLEL = 2                          # OCR 동시 수(261129-7, 사용자 결정 '2장씩 동시') — tesseract 프로세스 둘, 결과·DB 쓰기는 이 스레드에서 차례대로

    def _run(self):
        import time as _t
        from concurrent.futures import ThreadPoolExecutor
        from viewer.bizcard.store import BizcardStore, source_sig
        st = BizcardStore(self._db)
        pool = None
        try:
            n = len(self._items)
            plan = []                             # [(차례, 항목, 지문, 캐시, 오류)] — 먼저 훑어 OCR 할 것을 미리 넘긴다
            for i, it in enumerate(self._items):
                heif_err = ""
                try:                              # HEIC 는 캐시 JPG 로 바꿔 끼운다 — 뒤 길(미리보기·[적용] 정리본 JPG)이 모두 JPG 를 본다(261129-6)
                    it.front, it.back = readable(it.front), readable(it.back)
                except HeifUnavailable:
                    heif_err = "HeifUnavailable"
                except Exception as e:
                    heif_err = type(e).__name__
                if heif_err:
                    plan.append((i, it, "", None, heif_err))
                    continue
                sig = source_sig([it.pdf, it.front, it.back])
                plan.append((i, it, sig, None if self._force else st.recog_get(it.key, sig), ""))
            misses = [(i, it) for i, it, _s, hit, err in plan if hit is None and not err]
            futs = {}
            if misses:
                lang = self._lang

                def _ocr(path):
                    if self._stop:
                        return {"error": "Cancelled"}
                    try:
                        return result_dict(R.recognize(path, ui_lang=lang))
                    except Exception as e:        # 명함 글은 싣지 않는다 — 종류만
                        return {"error": type(e).__name__}
                pool = ThreadPoolExecutor(max_workers=max(1, min(self.PARALLEL, len(misses))))
                futs = {i: pool.submit(_ocr, it.front or it.pdf) for i, it in misses}
            for i, it, sig, hit, err in plan:
                if self._stop:
                    self.finishedAll.emit(False)
                    return
                if err:                           # 이 PC 에서 HEIC 를 열 수 없음 — 까닭을 표에(값은 싣지 않음)
                    self.itemDone.emit(self._rows[i], {"error": err}, {}, it)
                    self.progressed.emit(i + 1, n)
                    continue
                if hit is None:
                    res = futs[i].result()
                    if res.get("error") == "Cancelled":
                        self.finishedAll.emit(False)
                        return
                    old = st.recog_get(it.key, sig) if self._force else None
                    st.recog_put(it.key, sig, res)
                    keep = (old or {}).get("edit") or {}          # 다시 읽어도 손으로 고친 칸은 지킨다(창이 거른 것)
                    if keep:
                        st.edit_put(it.key, keep)
                    hit = {"result": res, "edit": keep}
                else:
                    card = st.card_by_src(it.key)       # 적용한 뒤 명함찾기에서 고쳤으면 그 값(명함 SOT §5.17 '명함 DB 우선', 261117-62)
                    if card and (card.get("updated") or 0) > (hit.get("updated") or 0):
                        ed = db_overlay(hit["result"], hit["edit"] or {}, card)
                        if ed != (hit["edit"] or {}):
                            st.edit_put(it.key, ed)
                            hit["edit"] = ed
                self.itemDone.emit(self._rows[i], hit["result"], hit["edit"] or {}, it)
                self.progressed.emit(i + 1, n)
                _t.sleep(0.001)                   # 응답성 SOT §4 ④ — 메인에 숨 쉴 틈
            self.finishedAll.emit(True)
        finally:
            if pool is not None:
                pool.shutdown(wait=True, cancel_futures=True)
            st.close()


OVERLAY_KEYS = ("name", "company", "dept", "title", "cell", "tel", "email")


def _first_ph(phones, kind) -> str:
    for x in phones or []:
        if len(x) >= 2 and x[0] == kind:
            return str(x[1])
    return ""


def db_overlay(res: dict, edit: dict, card: dict) -> dict:
    """명함 OCR 관리 줄의 손 고침(edit)에 명함 DB 값을 얹는다 — 인식값과 다른 칸(또는 이미 고친 칸)은 DB 값으로(261117-15 '손으로 고친 칸'
    과 같은 자리 — [다시 읽기] 도 지킨다). 다른 열쇠(on·keep_back·scanned·_ok)는 그대로."""
    def rec(k):
        if k == "cell":
            return _first_ph(res.get("phones"), "cell")
        if k == "tel":
            return _first_ph(res.get("phones"), "work")
        if k == "email":
            return str((res.get("emails") or [""])[0] or "")
        if k == "company":
            return R.strip_corp(res.get("company") or "")
        return str(res.get(k) or "")

    def db(k):
        if k == "cell":
            return _first_ph(card.get("phones"), "cell")
        if k == "tel":
            return _first_ph(card.get("phones"), "work")
        if k == "email":
            return str((card.get("emails") or [""])[0] or "")
        if k == "company":
            return R.strip_corp(card.get("company") or "")
        return str(card.get(k) or "")
    out = dict(edit or {})
    for k in OVERLAY_KEYS:
        v = db(k).strip()
        if v != rec(k).strip() or k in out:
            out[k] = v                      # 인식값과 같으면 넣지 않는다(다시 매긴 값이 다를 수 있어 이미 있던 열쇠는 DB 값으로)
    return out


class MultiWorker(QObject):
    """다중 명함 세기(배경, 명함 SOT §5.26) — 사진마다 명함 수를 세어 두 장 이상이면 `found(경로, 모서리들, 미리 보기)`.
    센 사진은 meta `multi_seen` 에 지문을 적어 다음엔 세지 않는다(force 면 다시 센다). show_all 이면 한 장 미만도 알린다(손으로 나누기).
    single 이면 사진 안쪽에 떨어진 한 장(`multisplit.single_ok`)도 알린다(입력 길 한 장 자르기, 261207-19)."""
    found = pyqtSignal(str, list, object)
    progressed = pyqtSignal(int, int)
    finishedAll = pyqtSignal(bool)
    finished = pyqtSignal()
    PREVIEW = 1100                         # 미리 보기 긴 변

    def __init__(self, paths, db=None, force: bool = False, show_all: bool = False, single: bool = False):
        super().__init__()
        self._paths, self._db, self._force, self._all = list(paths), db, bool(force), bool(show_all)
        self._single = bool(single)             # 입력 길 — 안쪽에 떨어진 한 장도 알린다(§5.26 '한 장 자르기', 261207-19)
        self._stop = False
        self.done_event = threading.Event()

    def request_cancel(self):
        self._stop = True

    def run(self):
        try:
            self._run()
        finally:
            self.done_event.set()
            self.finished.emit()

    def _run(self):
        import time as _t
        from viewer.bizcard import multisplit as M
        from viewer.bizcard.store import BizcardStore, source_sig
        st = BizcardStore(self._db)
        try:
            seen = dict(st.meta_get(M.SEEN_KEY) or {})
            n = len(self._paths)
            for i, p in enumerate(self._paths):
                if self._stop:
                    self.finishedAll.emit(False)
                    return
                k = os.path.normcase(os.path.abspath(p))
                sig = source_sig([p])
                if self._force or seen.get(k) != sig:
                    try:
                        quads, full, pv = M.detect_file(p, self.PREVIEW)
                    except Exception:             # 명함 글·경로는 싣지 않는다
                        quads, full, pv = [], None, None
                    if pv is not None and (len(quads) >= 2 or self._all or (self._single and M.single_ok(quads, full))):
                        self.found.emit(p, [[list(map(float, c)) for c in q] for q in quads],
                                        {"size": full, "rgb": pv.tobytes(), "pv": pv.size})
                    else:
                        seen[k] = sig                 # 보통 명함 사진 — 다음엔 세지 않는다
                self.progressed.emit(i + 1, n)
                _t.sleep(0.001)                       # 응답성 SOT §4 ④
            st.meta_set(M.SEEN_KEY, seen)
            self.finishedAll.emit(True)
        finally:
            st.close()


class SplitWorker(QObject):
    """다중 명함 자르기·원본 옮기기(배경, §5.26) — done({원본: [잘라낸 것들]})."""
    done = pyqtSignal(dict)
    finished = pyqtSignal()

    def __init__(self, jobs):
        super().__init__()
        self._jobs = list(jobs)             # [(경로, 모서리들)]
        self.moved = []                     # [(원본, 옮긴 곳)] — 되돌리기용
        self.failed = []                    # 자르지 못한 원본 — 조각은 남기지 않는다(261211-247)
        self.done_event = threading.Event()

    def run(self):
        from viewer.bizcard import multisplit as M
        out = {}
        try:
            for job in self._jobs:                 # (경로, 모서리들[, 내보낼 폴더])
                p, quads = job[0], job[1]
                try:
                    out[p] = M.split_file(p, quads, job[2] if len(job) > 2 else None, self.moved)
                except Exception:
                    out[p] = []
                    self.failed.append(p)
        finally:
            self.done.emit(out)
            self.done_event.set()
            self.finished.emit()
