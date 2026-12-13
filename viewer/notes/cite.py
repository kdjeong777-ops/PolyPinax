# -*- coding: utf-8 -*-
"""노트 APA 머리말 — 서지 찾기(오프라인)·Crossref(켰을 때만)·APA 7 꼴 (노트 SOT §7, 261211-57 P2).

- 오프라인: PDF 정보 사전·XMP·첫 두 쪽 글(DOI·제목 후보·연도)·파일 이름 → CSL-JSON(dict).
- 온라인: `notes.online_cite` 를 켰고 DOI 가 있을 때만 `api.crossref.org/works/<doi>` 한 번 — 보내는 것은 DOI 와
  일반 User-Agent(`PolyPinax/<판>`)뿐(이메일·본문·파일 이름 없음, §2·§7.3). 받은 칸만 덮는다.
- APA 7 문자열은 이 PC 에서 만든다(새 패키지 없음) — 꼴은 이 파일 한 곳(§7.4).
모두 배경 줄(NotesQueue)에서 부른다 — 메인에서 PDF 를 열거나 네트워크를 쓰지 않는다(응답성 SOT §4).
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

from viewer.i18n import tr
from viewer.notes.const import CITE_TIMEOUT_S

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>]+)", re.I)
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
_HANGUL = re.compile(r"[가-힣]")
_ORG = re.compile(r"(?i)\b(institute|university|association|society|ministry|agency|council|committee|corporation|"
                  r"department|organization|organisation|centre|center|inc\.?|ltd\.?)\b|협회|학회|연구원|위원회|부$|청$|공사$|재단")
CROSSREF = "https://api.crossref.org/works/"


def clean_doi(s: str) -> str:
    """끝 문장부호·괄호를 떼고 'doi:'·URL 앞부분을 뗀다."""
    s = (s or "").strip()
    s = re.sub(r"(?i)^(https?://(dx\.)?doi\.org/|doi:\s*)", "", s)
    return s.rstrip(".,;:)]}>'\"")


def find_doi(text: str) -> str:
    m = DOI_RE.search(text or "")
    return clean_doi(m.group(1)) if m else ""


# ── 이름 ──
def parse_name(raw: str) -> dict:
    """'성, 이름' · '이름 성' · 한글 이름 · 기관 → CSL 이름."""
    s = re.sub(r"\s+", " ", (raw or "").strip().strip(",;"))
    if not s:
        return {}
    if _HANGUL.search(s) or _ORG.search(s):
        return {"literal": s}                      # 한글 이름은 성 이름 그대로, 기관은 통째로(APA 7)
    if "," in s:
        fam, giv = s.split(",", 1)
        return {"family": fam.strip(), "given": giv.strip()}
    parts = s.split(" ")
    if len(parts) == 1:
        return {"literal": s}
    return {"family": parts[-1], "given": " ".join(parts[:-1])}


def split_authors(raw: str) -> list:
    """정보 사전의 Author 칸 — ';'·' and '·'&' 로 나눈다(쉼표는 '성, 이름' 일 수 있어 둘 이상일 때만)."""
    s = (raw or "").strip()
    if not s:
        return []
    parts = re.split(r"\s*;\s*|\s+and\s+|\s*&\s*", s)
    if len(parts) == 1 and s.count(",") >= 2:
        parts = [p for p in s.split(",")]
    return [n for n in (parse_name(p) for p in parts) if n]


def _initials(given: str) -> str:
    out = []
    for part in re.split(r"\s+", given.strip()):
        if not part:
            continue
        sub = [p for p in part.split("-") if p]
        out.append("-".join(p[0].upper() + "." for p in sub))
    return " ".join(out)


def name_apa(n: dict) -> str:
    if n.get("literal"):
        return n["literal"]
    fam, giv = (n.get("family") or "").strip(), (n.get("given") or "").strip()
    return "%s, %s" % (fam, _initials(giv)) if giv else fam


def authors_apa(names: list) -> str:
    """APA 7 §9.8 — 1명·2명(&)·3~20명(쉼표 + & 마지막)·21명 이상(앞 19명 … 마지막)."""
    ns = [name_apa(n) for n in names if n]
    ns = [x for x in ns if x]
    if not ns:
        return ""
    if len(ns) == 1:
        return ns[0]
    if len(ns) == 2:
        return "%s, & %s" % (ns[0], ns[1])
    if len(ns) <= 20:
        return ", ".join(ns[:-1]) + ", & " + ns[-1]
    return ", ".join(ns[:19]) + ", . . . " + ns[-1]


def _year(csl: dict) -> str:
    try:
        return str(csl["issued"]["date-parts"][0][0])
    except Exception:
        return ""


def _sentence(s: str) -> str:
    s = (s or "").strip()
    return s if not s or s[-1] in ".?!" else s + "."


def format_apa(csl: dict, html: bool = False) -> str:
    """CSL → APA 7 한 줄. html=True 면 기울임을 <i> 로(②칸 보이기), 아니면 평문(저장·복사·검색)."""
    csl = csl or {}

    def it(s):
        if not s:
            return ""
        if html:
            from html import escape
            return "<i>%s</i>" % escape(s)
        return s

    def tx(s):
        if not html:
            return s
        from html import escape
        return escape(s)

    au = authors_apa(csl.get("author") or [])
    yr = _year(csl) or "n.d."
    title = (csl.get("title") or "").strip()
    kind = csl.get("type") or ""
    doi = clean_doi(csl.get("DOI") or "")
    link = ("https://doi.org/" + doi) if doi else (csl.get("URL") or "")
    cont = (csl.get("container-title") or "").strip()
    out = []
    if au:
        out.append(tx(_sentence(au)))
        out.append(tx("(%s)." % yr))
    if kind == "article-journal" and cont:
        if not au:
            out.append(tx(_sentence(title)) + " " + tx("(%s)." % yr))
        else:
            out.append(tx(_sentence(title)))
        src = it(cont)
        vol, iss, pg = csl.get("volume") or "", csl.get("issue") or "", (csl.get("page") or "").replace("-", "–")
        if vol:
            src += ", " + it(str(vol))
            if iss:
                src += tx("(%s)" % iss)
        elif iss:
            src += tx(", (%s)" % iss)
        if pg:
            src += tx(", " + pg)
        out.append(src + ".")
    else:
        if not title:
            title = "[%s]" % tr("제목 없음")          # 오프라인 찾기가 파일 이름까지 넣으니 드묾 — 화면 언어로
        ttl = title
        tag = " [PDF]" if kind not in ("book", "report") else ""
        if not au:
            out.append(it(ttl) + tx(tag + "."))
            out.append(tx("(%s)." % yr))
        else:
            out.append(it(ttl) + tx(tag + "."))
        pub = (csl.get("publisher") or "").strip()
        if pub and kind in ("book", "report"):
            out.append(tx(_sentence(pub)))
    if link:
        out.append(tx(link))
    return " ".join(x for x in out if x)


# ── 오프라인 ──
def _xmp_fields(xml: str) -> dict:
    out = {}
    if not xml:
        return out

    def one(tag):
        m = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), xml, re.S)
        if not m:
            m = re.search(r'%s="([^"]*)"' % tag, xml)
        if not m:
            return ""
        v = re.findall(r"<rdf:li[^>]*>(.*?)</rdf:li>", m.group(1), re.S)
        return (v[0] if v else m.group(1)).strip()

    t = one("dc:title")
    if t:
        out["title"] = _unxml(t)
    m = re.search(r"<dc:creator[^>]*>(.*?)</dc:creator>", xml, re.S)
    if m:
        names = [parse_name(_unxml(x)) for x in re.findall(r"<rdf:li[^>]*>(.*?)</rdf:li>", m.group(1), re.S)]
        names = [n for n in names if n]
        if names:
            out["author"] = names
    for tag, key in (("prism:doi", "DOI"), ("prism:publicationName", "container-title"), ("prism:volume", "volume"),
                     ("prism:number", "issue"), ("prism:startingPage", "page")):
        v = one(tag)
        if v:
            out[key] = _unxml(v)
    if out.get("DOI"):
        out["DOI"] = clean_doi(out["DOI"])
    return out


def _unxml(s: str) -> str:
    from html import unescape
    return unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _title_from_page(page) -> str:
    """첫 쪽에서 가장 큰 글자 줄 — 머리말 띠(위 6%)는 빼고, 너무 짧거나 숫자뿐인 줄은 넘긴다."""
    try:
        from viewer.text_extract2 import text_dict
        d = text_dict(page, raw=False)              # 그림을 풀지 않는다(응답성 SOT §6, 261107-19)
    except Exception:
        return ""
    h = float(page.rect.height or 1)
    best, size = [], 0.0
    for b in d.get("blocks", []):
        for ln in b.get("lines", []):
            spans = [s for s in ln.get("spans", []) if (s.get("text") or "").strip()]
            if not spans:
                continue
            y0 = ln["bbox"][1]
            if y0 < h * 0.06:
                continue
            txt = "".join(s["text"] for s in spans).strip()
            if len(txt) < 4 or not re.search(r"[A-Za-z가-힣]", txt):
                continue
            sz = max(float(s.get("size") or 0) for s in spans)
            if sz > size + 0.5:
                best, size = [txt], sz
            elif abs(sz - size) <= 0.5 and best:
                best.append(txt)                     # 같은 크기로 이어진 둘째 줄
    return " ".join(best[:3]).strip()


def offline_csl(path: str) -> dict:
    """§7.2 — 네트워크 없이. 배경 줄에서만."""
    import fitz
    csl = {"type": ""}
    try:
        doc = fitz.open(path)
    except Exception:
        doc = None
    text = ""
    if doc is not None:
        try:
            meta = doc.metadata or {}
            if (meta.get("title") or "").strip():
                csl["title"] = meta["title"].strip()
            au = split_authors(meta.get("author") or "")
            if au:
                csl["author"] = au
            y = re.match(r"(?:D:)?((?:19|20)\d{2})", (meta.get("creationDate") or "").strip())   # PDF 날짜 'D:YYYYMMDD…'
            if y:
                csl["issued"] = {"date-parts": [[int(y.group(1))]]}
            try:
                x = _xmp_fields(doc.get_xml_metadata() or "")
            except Exception:
                x = {}
            for k, v in x.items():
                if v and (k in ("DOI", "container-title", "volume", "issue", "page") or not csl.get(k)):
                    csl[k] = v
            for i in range(min(2, doc.page_count)):
                try:
                    text += doc[i].get_text() + "\n"
                except Exception:
                    pass
            if not csl.get("title") and doc.page_count:
                t = _title_from_page(doc[0])
                if t:
                    csl["title"] = t
        finally:
            doc.close()
    if not csl.get("DOI"):
        d = find_doi(text)
        if d:
            csl["DOI"] = d
    if not csl.get("issued"):
        y = YEAR_RE.search(text)
        if y:
            csl["issued"] = {"date-parts": [[int(y.group(1))]]}
    if not csl.get("title"):
        csl["title"] = os.path.splitext(os.path.basename(path))[0]
    if csl.get("container-title"):
        csl["type"] = "article-journal"
    return csl


# ── 온라인(켰을 때만) ──
def _ua() -> str:
    try:
        from viewer import __version__ as v
    except Exception:
        v = "0"
    return "PolyPinax/%s" % v


def crossref_csl(doi: str, timeout: float = CITE_TIMEOUT_S, opener=None) -> dict:
    """§7.3 — DOI 하나만 보낸다. 실패면 예외(부르는 쪽이 오프라인 결과 그대로). `opener` 는 검사용(가짜 응답)."""
    doi = clean_doi(doi)
    if not doi:
        raise ValueError("no doi")
    url = CROSSREF + urllib.parse.quote(doi, safe="/")
    req = urllib.request.Request(url, headers={"User-Agent": _ua(), "Accept": "application/json"})
    op = opener or urllib.request.urlopen
    with op(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    m = data.get("message") or {}
    out = {}
    t = m.get("title") or []
    if t:
        out["title"] = re.sub(r"\s+", " ", t[0]).strip()
    au = []
    for a in m.get("author") or []:
        if a.get("family"):
            au.append({"family": a["family"], "given": a.get("given", "")})
        elif a.get("name"):
            au.append({"literal": a["name"]})
    if au:
        out["author"] = au
    for src in ("published-print", "published-online", "issued", "created"):
        try:
            out["issued"] = {"date-parts": [[int(m[src]["date-parts"][0][0])]]}
            break
        except Exception:
            continue
    ct = m.get("container-title") or []
    if ct:
        out["container-title"] = ct[0]
    for k in ("volume", "issue", "page", "publisher"):
        if m.get(k):
            out[k] = str(m[k])
    typ = m.get("type") or ""
    out["type"] = {"journal-article": "article-journal", "book": "book", "monograph": "book",
                   "report": "report"}.get(typ, "article-journal" if ct else "")
    out["DOI"] = doi
    return out


def build_csl(path: str, online: bool = False, opener=None) -> dict:
    """오프라인 → (켰고 DOI 가 있으면) Crossref 로 받은 칸만 덮는다. `_online` 칸: 'ok'·'fail'·''."""
    csl = offline_csl(path)
    csl["_online"] = ""
    if online and csl.get("DOI"):
        csl = online_merge(csl, opener=opener)
    return csl


def online_merge(csl: dict, opener=None) -> dict:
    """DOI 로 Crossref 에 묻고 받은 칸만 덮은 새 dict — `_online` 'ok'·'fail'. 네트워크(최대 `CITE_TIMEOUT_S`) —
    노트 배경 줄이 아니라 네트워크 줄에서 부른다(노트 SOT §7.3, 261211-73 K15)."""
    out = dict(csl or {})
    try:
        got = crossref_csl(out["DOI"], opener=opener)
        out.update({k: v for k, v in got.items() if v})
        out["_online"] = "ok"
    except Exception:
        out["_online"] = "fail"
    return out


def dumps(csl: dict) -> str:
    return json.dumps(csl or {}, ensure_ascii=False)


def loads(s: str) -> dict:
    try:
        v = json.loads(s or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}
