"""용어집 임포트 — PDF/CSV 용어집을 dict_entry 로 적재 (계획서 §4.3, P3).

- 동봉 기본 용어집(JSON): resources/dict/*.json → DictStore.seed_source_if_newer 로 시드.
- PDF 용어집: 'Ÿ' 불릿 + `한글명(English)` 형식 파서(아스팔트 지침 등).
- CSV 용어집: 컬럼 매핑으로 적재.

기본 사전은 계속 보강 가능: 동봉 JSON 의 version 을 올리거나 새 파일을 추가하면
다음 실행 때 해당 출처만 멱등 재적재(중복 없음, 사용자 항목·on/off 보존).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, Optional

_PAREN = re.compile(r"\(([^()]*)\)")
_LATIN = re.compile(r"[A-Za-z]")
_HANJA = re.compile(r"[㐀-鿿豈-﫿]")
_SECTION = re.compile(r"^[ㄱ-ㅎ]$")          # 자모 섹션 헤더
_PAGENO = re.compile(r"^\d{1,4}$")


def _split_term(head: str) -> tuple[str, str, str]:
    """표제어 라인 → (term_ko, term_en, hanja).

    예: '개질(改質) 아스팔트(Modified Asphalt)' → ('개질 아스팔트','Modified Asphalt','改質')
        '가열밀링' → ('가열밀링','','')
    """
    s = (head or "").strip()
    groups = _PAREN.findall(s)
    en = [g.strip() for g in groups if _LATIN.search(g)]
    hj = [g.strip() for g in groups if _HANJA.search(g) and not _LATIN.search(g)]
    term_en = en[-1].strip() if en else ""
    hanja = hj[0].strip() if hj else ""
    term_ko = re.sub(r"\s+", " ", _PAREN.sub("", s)).strip()
    return term_ko, term_en, hanja


def parse_glossary_pdf(path: str, *,
                       drop_titles: Iterable[str] = (),
                       bullet: str = "Ÿ") -> list[dict]:
    """'Ÿ' 불릿 용어집 PDF → [{term_ko, term_en, hanja, def_ko}]."""
    import fitz
    doc = fitz.open(path)
    drop = {t.strip() for t in drop_titles}
    lines: list[str] = []
    for i in range(doc.page_count):
        for ln in doc[i].get_text("text").splitlines():
            s = ln.strip()
            if not s:
                continue
            if s in drop or _SECTION.match(s) or _PAGENO.match(s) or s == "숫자":
                continue
            lines.append(s)
    doc.close()
    text = "\n".join(lines)
    out: list[dict] = []
    for chunk in (c.strip() for c in text.split(bullet)):
        if not chunk:
            continue
        head, _, body = chunk.partition("\n")
        term_ko, term_en, hanja = _split_term(head)
        if not term_ko and not term_en:
            continue
        def_ko = re.sub(r"\s+", " ", body).strip()
        out.append({"term_ko": term_ko, "term_en": term_en,
                    "hanja": hanja, "def_ko": def_ko})
    return out


def parse_glossary_csv(path: str, mapping: dict) -> list[dict]:
    """CSV 용어집 → 항목 리스트. mapping: {필드: 컬럼명 또는 인덱스}.
    지원 필드: term_ko, term_en, def_ko, def_en, examples, reference, level, hanja."""
    import csv
    fields = ("term_ko", "term_en", "def_ko", "def_en",
              "examples", "reference", "level", "hanja", "image")
    out: list[dict] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)
    if not rows:
        return out
    header = rows[0]
    col_idx = {h: i for i, h in enumerate(header)}

    def resolve(spec):
        if spec is None:
            return None
        if isinstance(spec, int):
            return spec
        return col_idx.get(spec)

    idx = {fld: resolve(mapping.get(fld)) for fld in fields}
    # 헤더로 매핑되면 데이터는 1행부터, 인덱스 매핑이면 전체
    data = rows[1:] if any(isinstance(v, str) for v in mapping.values()) else rows
    for r in data:
        e = {}
        for fld in fields:
            i = idx[fld]
            e[fld] = r[i].strip() if (i is not None and i < len(r)) else ""
        if e.get("term_ko") or e.get("term_en"):
            out.append(e)
    return out


# --- 동봉 기본 용어집 시드 ------------------------------------------------
def bundled_glossary_dir() -> Optional[Path]:
    from viewer.resources_path import resource_path
    p = resource_path("dict")
    return Path(p) if p else None


def load_bundled_glossaries(store) -> list[str]:
    """resources/dict/*.json 을 출처별로 시드(version 비교, 멱등). 시드된 출처명 반환.

    JSON 형식: {source_id, name, reference, version, entries:[{term_ko,...}]}.
    """
    d = bundled_glossary_dir()
    if not d or not d.exists():
        return []
    seeded: list[str] = []
    for jf in sorted(d.glob("*.json")):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
            sid = data["source_id"]
            if store.seed_source_if_newer(
                    sid, data.get("name", sid),
                    reference=data.get("reference", ""),
                    version=int(data.get("version", 1)),
                    rows=data.get("entries", []),
                    priority=int(data.get("priority", 50)),
                    is_termbase=bool(data.get("is_termbase", True)),
                    category=data.get("category", "")):
                seeded.append(data.get("name", sid))
        except Exception:
            continue
    return seeded


# 261108-16(단어장 SOT §5·응답성 SOT §4.8): dict.db 만들기·동봉 용어집 넣기는 앱 시작 때 배경에서 — 메인이 새 DB 파일을 만들고
#   13,500 용어를 넣어 첫 실행 1.16초 섰다(그 뒤 실행도 동봉 JSON 읽기·비교 84ms).
DICT_PREP_WAIT_S = 5.0
_PREP: dict = {"ev": None, "seeded": None}


def start_dict_prep() -> None:
    """`main.py` 가 부른다 — 배경 스레드 하나가 `DictStore()`(자기 연결)로 dict.db 를 만들고 동봉 용어집을 넣는다."""
    import threading
    ev = threading.Event()
    _PREP.update(ev=ev, seeded=None, synced=False)

    def _run():
        try:
            from viewer.study.dict_store import DictStore
            ds = DictStore()
            try:
                if ds.read_only:                     # 261211-49(단어장 SOT §3.2): 새 판 사전·옮기기 실패 — 아무것도 넣지 않는다
                    _PREP["seeded"], _PREP["synced"] = [], True
                    return
                _PREP["seeded"] = load_bundled_glossaries(ds)
                try:                                 # 단어장 폴더 → 출처 동기화도 여기서(바뀐 파일이 있으면 큰 일괄 쓰기)
                    from viewer import settings_store
                    from viewer.study import glossary_folder as _gf
                    _gf.sync_folder(ds, dict(settings_store.load().get("preferences") or {}))
                    _PREP["synced"] = True
                except Exception:
                    _PREP["synced"] = False
            finally:
                ds.conn.close()
        except Exception:
            _PREP["seeded"] = None
        finally:
            ev.set()

    threading.Thread(target=_run, name="dict-prep", daemon=True).start()


def dict_prep_result(wait_s: float = DICT_PREP_WAIT_S):
    """배경 준비가 넣은 용어집 이름 목록(이미 최신이면 빈 목록). 준비를 띄우지 않았거나 못 끝냈으면 None — 부르는 쪽이 종전대로 넣는다.
    한 번만 쓴다(그 뒤 다시 만드는 저장소는 종전대로)."""
    ev = _PREP.get("ev")
    if ev is None:
        return None
    ev.wait(wait_s)
    r = _PREP["seeded"] if ev.is_set() else None
    _PREP.update(ev=None, seeded=None)
    return r


def dict_prep_synced() -> bool:
    """배경 준비가 단어장 폴더 동기화까지 했나 — 했으면 메인은 다시 하지 않는다(`dict_prep_result` 다음에 묻는다)."""
    v = bool(_PREP.get("synced"))
    _PREP["synced"] = False
    return v


def import_glossary_file(store, path: str, *, source_id: str, name: str,
                         reference: str = "", kind: str = "base",
                         csv_mapping: Optional[dict] = None,
                         version: int = 1, is_termbase: bool = True,
                         category: str = "") -> int:
    """사용자 업로드 용어집(PDF/CSV) 임포트 → 새 출처로 적재(멱등). 적재 항목 수 반환."""
    ext = Path(path).suffix.lower()
    if ext == ".pdf":
        rows = parse_glossary_pdf(path)
    elif ext in (".csv", ".tsv", ".txt"):
        rows = parse_glossary_csv(path, csv_mapping or {})
        # 260615-8(P10): CSV 의 image(경로/URL) → dict_images 로 복사·다운로드해 등록
        from viewer.study.image_fetch import resolve_csv_image
        base_dir = Path(path).parent
        for r in rows:
            iv = (r.get("image") or "").strip()
            if iv:
                fn, ref = resolve_csv_image(iv, r.get("term_ko") or r.get("term_en") or "img",
                                            base_dir=base_dir)
                r["image"], r["image_ref"] = fn, ref
    else:
        raise ValueError(f"지원하지 않는 형식: {ext}")
    store.add_source(source_id, name, kind=kind, reference=reference,
                     priority=60, version=version, is_termbase=is_termbase,
                     category=category)
    return store.replace_source_entries(source_id, rows)


# --- 261205-50(단어장 SOT §5.2): 미번역 단어 엑셀 → 사용자 사전 --------------------------------
# 머리 이름(띄어쓰기·대소문자 무시) → 칸. 한국어·영어 화면의 미번역 단어 엑셀(형식 변환 SOT §2.6.1)과 옛 CSV 이름.
USER_XLSX_HEADS = {
    "영어단어": "term_en", "englishword": "term_en", "termen": "term_en",
    "한글단어": "term_ko", "koreanword": "term_ko", "termko": "term_ko",
    "한글뜻": "def_ko", "koreanmeaning": "def_ko", "defko": "def_ko",
    "영어뜻": "def_en", "englishmeaning": "def_en", "defen": "def_en",
}


class XlsxHeadError(ValueError):
    """머리 줄에 영어단어·한글단어 칸이 없다."""


def parse_user_xlsx(path: str) -> list[dict]:
    """첫 시트의 첫 줄 = 머리 줄 → [{term_en, term_ko, def_ko, def_en}] (빈 줄은 뺀다, 두 단어 검사는 넣는 쪽이)."""
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        head = next(it, None) or ()
        cols = {}
        for i, h in enumerate(head):
            k = USER_XLSX_HEADS.get(re.sub(r"[\s_]+", "", str(h or "")).lower())
            if k and k not in cols:
                cols[k] = i
        if "term_en" not in cols or "term_ko" not in cols:
            raise XlsxHeadError("머리 줄(영어단어·한글단어·한글뜻·영어뜻)을 찾지 못했습니다")
        rows = []
        for vals in it:
            r = {k: ("" if i >= len(vals) or vals[i] is None else str(vals[i]).strip()) for k, i in cols.items()}
            if any(r.values()):
                rows.append(r)
        return rows
    finally:
        wb.close()
