# -*- coding: utf-8 -*-
"""노트 내보내기 — 전체 복사·Word·HWPX·PDF (노트 SOT §11, 261211-57 P4).

- 차례(§11.2): 제목(파일 이름) → APA → 날짜 한 줄 → 태그·프로젝트 → 본문(그림 포함) → `원본: <경로>`.
  본문 속 `polynote://` 링크는 `파일 이름 p.N` 의 파일 링크(`file:///…#page=N`)로 바꾼다.
- Word·HWPX: 형식 변환 SOT §2.6 의 쓰기 함수(`translate_doc.write_docx`·`write_hwpx`)에 `to_items` 로 바꾼 항목을 넘기고,
  형식 변환 보조 프로세스(`--convert-server`, 일감 `note_export`)에서 쓴다. 이 쓰기 함수는 하이퍼링크를 넣지 못해
  링크는 `글 (주소)` 꼴의 글자로 들어간다(사용자 결정 261212).
- PDF: `QTextDocument` + `QPdfWriter`(노트 배경 줄) — 링크가 살아 있다.
- 전체 복사: HTML + 평문(`clipboard_util.set_html`).
이 모듈은 보조 프로세스도 들여오므로 맨 위에서 Qt 를 들여오지 않는다.
"""
from __future__ import annotations

import os
import re
import urllib.parse
from html import escape, unescape
from pathlib import Path

from viewer.i18n import tr, tr_noop

PRIVACY_LINE = tr_noop("내보낸 파일에는 원본의 이 PC 경로가 링크로 들어갑니다.")      # §11.3 — [내보내기 ▾] 메뉴 아래 한 줄
JOB_KIND = "note_export"
FIG_PX_PT = 0.75                       # 그림 너비 px → pt(96dpi)
_A_RE = re.compile(r'<a\s+href="([^"]*)"([^>]*)>(.*?)</a>', re.S | re.I)


def file_url(path: str, page: int | None = None) -> str:
    u = Path(path).resolve().as_uri() if path else ""
    return u + ("#page=%d" % (int(page) + 1) if (u and page is not None) else "")


def out_path(src: str, ext: str, export_dir: str = "") -> Path:
    """§11.3 — 내보내기 폴더(있을 때) 아니면 원본 PDF 폴더, `<원본 이름>_note.<ext>`, 있으면 ` (2)`… (덮어쓰지 않음)."""
    folder = Path(export_dir) if export_dir and Path(export_dir).is_dir() else Path(src).parent
    base = Path(src).stem + "_note"
    p = folder / ("%s.%s" % (base, ext))
    k = 2
    while p.exists() or Path(str(p) + ".part").exists():
        p = folder / ("%s (%d).%s" % (base, k, ext))
        k += 1
    return p


# ── 모으기 (노트 배경 줄) ──
def bundle(st, path: str, tags=(), styles=None) -> dict:
    """내보낼 것 한 묶음 — 노트·APA·날짜·태그·프로젝트·링크가 가리키는 원본 경로·그림 파일.
    `styles` — 지금 노트 스타일(§6.1.1, 261211-77): 저장할 때의 스타일을 이것으로 맞춘 HTML(배경 줄에서)."""
    from viewer.notes import cite, media
    from viewer.notes.pane import date_line
    from viewer.notes.store import apa_effective
    d = st.find_doc(path)
    n = st.note_for_doc(d["doc_id"]) if d else None
    html = (n or {}).get("body_html") or ""
    if styles and html:
        from viewer.notes import styles as S
        html = S.restyle_html(html, styles)
    apa = apa_effective((n or {}).get("apa_text") or "", (n or {}).get("apa_csl") or "")
    if not apa:
        csl = cite.loads((n or {}).get("apa_csl") or "") or cite.offline_csl(path)
        apa = cite.format_apa(csl) if csl else ""
    projs = {p["project_id"]: p["name"] for p in st.list_projects()}
    picked = [projs[i] for i in st.note_projects((n or {}).get("note_id")) if i in projs]
    docs = {}
    for href in re.findall(r'href="(polynote://[^"]+)"', html):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(unescape(href)).query))
        if q.get("doc") and q["doc"] not in docs:
            docs[q["doc"]] = st.doc_path(q["doc"]) or ""
    imgs = {}
    for sha in media.shas_in(html):
        p = media.find_media(st.media_dir(), sha)
        if p:
            imgs[sha] = str(p)
    return {"path": str(path), "name": Path(path).name, "html": html, "apa": apa, "dates": date_line(n),
            "tags": list(tags or ()), "projects": picked, "docs": docs, "images": imgs, "styles": styles}


def _link_target(href: str, docs: dict):
    """polynote 링크 → (file URL, '파일 이름 p.N') | None."""
    from viewer.notes.insert import parse_link
    got = parse_link(unescape(href))
    if not got:
        return None
    did, page = got
    p = docs.get(did) or ""
    if not p:
        return None
    name = Path(p).name
    return file_url(p, page), ("%s p.%d" % (name, page + 1) if page is not None else name)


def _body(html: str) -> str:
    m = re.search(r"(?is)<body[^>]*>(.*)</body>", html or "")
    return m.group(1) if m else (html or "")


def compose_html(b: dict, images: str = "resource") -> str:
    """내보낼 HTML 한 벌 — `images`: 'resource'(PDF — note-media: 그대로, 문서 자원으로) | 'file'(복사 — 그림 파일 주소)."""
    from viewer.notes import media

    def fix_a(m):
        t = _link_target(m.group(1), b["docs"])
        if t is None:
            return m.group(0)
        return '<a href="%s">%s</a>' % (escape(t[0], quote=True), escape(t[1]))
    body = _A_RE.sub(fix_a, _body(b["html"]))
    if images == "file":
        for sha, p in b["images"].items():
            body = body.replace(media.media_url(sha), Path(p).resolve().as_uri())
    parts = ["<h1>%s</h1>" % escape(b["name"])]
    if b.get("apa"):
        parts.append("<p>%s</p>" % escape(b["apa"]))
    if b.get("dates"):
        parts.append('<p style="color:#666">%s</p>' % escape(b["dates"]))
    meta = []
    if b.get("tags"):
        meta.append(tr("태그") + ": " + " ".join("#" + t for t in b["tags"]))
    if b.get("projects"):
        meta.append(tr("프로젝트") + ": " + ", ".join(b["projects"]))
    if meta:
        parts.append("<p>%s</p>" % escape(" · ".join(meta)))
    parts.append("<hr/>" + body + "<hr/>")
    parts.append('<p>%s: <a href="%s">%s</a></p>' % (escape(tr("원본")), escape(file_url(b["path"]), quote=True),
                                                     escape(str(Path(b["path"]).resolve()))))
    return "<html><head><meta charset=\"utf-8\"></head><body>%s</body></html>" % "".join(parts)


def _try_remove(p) -> bool:
    """지웠거나 없으면 True."""
    try:
        os.remove(p)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def drop_left(paths) -> list:
    """261211-73 K19(형식 변환 SOT §1.10 '진행·취소', K5 규칙): 취소 뒤 만들던 파일을 `CANCEL_LEFT_WAIT_S` 동안 다시 지워 본다 —
    강제로 끝낸 보조 프로세스(Word 손자)가 아직 쥐고 있을 수 있다. 그래도 남은 경로를 돌려준다. 배경 스레드에서만."""
    import time
    from viewer.convert import CANCEL_LEFT_WAIT_S
    todo = list(paths)
    t0 = time.monotonic()
    while True:
        todo = [p for p in todo if not _try_remove(p)]
        if not todo or time.monotonic() - t0 > CANCEL_LEFT_WAIT_S:
            return todo
        time.sleep(0.2)


def plain_text(html: str) -> str:
    from viewer.notes.store import html_text
    return html_text(html)


# ── Word·HWPX 항목 (형식 변환 SOT §2.6 쓰기 함수 꼴) ──
def to_items(b: dict) -> list:
    """노트 → [("text", 줄) | ("fig", ({"file": 그림 파일 경로}, w, h, 형식), None) — 바이트는 보조 프로세스가 `_read_figs` 로 읽는다] — 제목은 1단계, 노트 제목1·2 는 2·3단계.
    링크는 `글 (주소)` 글자(쓰기 함수에 하이퍼링크가 없다), 할 일은 ☐/☑, 목록은 • 를 앞에. 노트 배경 줄에서(QTextDocument)."""
    from PyQt6.QtGui import QTextDocument, QTextBlockFormat
    items = [("text", {"text": b["name"], "_level": 1, "_bold": True, "size": 16.0})]
    if b.get("apa"):
        items.append(("text", {"text": b["apa"]}))
    if b.get("dates"):
        items.append(("text", {"text": b["dates"], "size": 9.0}))
    meta = []
    if b.get("tags"):
        meta.append(tr("태그") + ": " + " ".join("#" + t for t in b["tags"]))
    if b.get("projects"):
        meta.append(tr("프로젝트") + ": " + ", ".join(b["projects"]))
    if meta:
        items.append(("text", {"text": " · ".join(meta)}))
    doc = QTextDocument()
    doc.setHtml(b["html"] or "")
    blk = doc.begin()
    while blk.isValid():
        bf = blk.blockFormat()
        lv = bf.headingLevel()
        mk = bf.marker()
        pre = ""
        if mk == QTextBlockFormat.MarkerType.Checked:
            pre = "☑ "
        elif mk == QTextBlockFormat.MarkerType.Unchecked:
            pre = "☐ "
        elif blk.textList() is not None:
            pre = "• "
        buf = []
        it = blk.begin()
        while not it.atEnd():
            fr = it.fragment()
            cf = fr.charFormat()
            if cf.isImageFormat():
                if "".join(buf).strip():
                    items.append(("text", _row(pre + "".join(buf), lv, b.get("styles"))))
                    buf, pre = [], ""
                name = cf.toImageFormat().name()
                sha = name.split(":", 1)[1] if name.startswith("note-media:") else ""
                p = b["images"].get(sha)
                if p and os.path.exists(p):
                    from PyQt6.QtGui import QImageReader
                    sz = QImageReader(p).size()                    # 크기만 읽는다 — 바이트는 보조 프로세스가 쓸 때(K9)
                    w = float(cf.toImageFormat().width() or sz.width()) * FIG_PX_PT
                    h = float(cf.toImageFormat().height() or sz.height()) * FIG_PX_PT
                    items.append(("fig", ({"file": str(p)}, w, h, Path(p).suffix.lstrip(".").lower() or "png"), None))
            elif cf.isAnchor() and cf.anchorHref():
                href = cf.anchorHref()
                t = _link_target(href, b["docs"]) if href.startswith("polynote:") else None
                text, url = (t[1], t[0]) if t else (fr.text(), href)
                buf.append("%s (%s)" % (text, url))
            else:
                buf.append(fr.text().replace(" ", "\n"))
            it += 1
        txt = "".join(buf)
        if txt.strip() or pre:
            items.append(("text", _row(pre + txt, lv, b.get("styles"))))
        blk = blk.next()
    items.append(("text", {"text": "%s: %s" % (tr("원본"), Path(b["path"]).resolve())}))
    return items


def _row(text: str, lv: int, styles=None) -> dict:
    r = {"text": text}
    if lv:
        r["_level"] = min(3, int(lv) + 1)
        r["_bold"] = True
    if styles:                                            # §6.1.1(261211-77): 크기·굵게·색 — 쓰기 함수에 글꼴 칸은 없다
        from viewer.notes import styles as S
        st = styles.get(S.key_of(lv)) or {}
        r["size"] = float(st.get("size_pt") or 10.0)
        r["_bold"] = r["bold"] = bool(st.get("bold"))
        if st.get("color"):
            r["color"] = S.color_int(st["color"])
    return r


# ── 묶음 (PolyNote §12.5) — 맨 앞 목차, 파일마다 제목·APA·원본 링크가 붙은 장 ──
def compose_many(bs) -> tuple:
    """PDF 용 HTML 한 벌 + 그림 자원 합본."""
    toc = "<h1>%s</h1><ol>%s</ol>" % (escape(tr("차례")), "".join("<li>%s</li>" % escape(b["name"]) for b in bs))
    parts, imgs = [toc], {}
    for b in bs:
        parts.append('<div style="page-break-before:always">%s</div>' % _body(compose_html(b)))
        imgs.update(b["images"])
    return "<html><head><meta charset=\"utf-8\"></head><body>%s</body></html>" % "".join(parts), imgs


def items_many(bs) -> list:
    """Word·HWPX 항목 — 목차 줄 다음 파일마다 `to_items`(제목 1단계 = 장마다 새 쪽)."""
    items = [("text", {"text": tr("차례"), "_level": 1, "_bold": True, "size": 16.0})]
    items += [("text", {"text": "%d. %s" % (k + 1, b["name"])}) for k, b in enumerate(bs)]
    for b in bs:
        items += to_items(b)
    return items


# ── PDF (노트 배경 줄) ──
def write_pdf(html: str, images: dict, dst, title: str = "") -> None:
    """HTML → A4 PDF — 그림은 문서 자원(note-media:), 링크는 살아 있게. `.part` 에 쓰고 바꿔 단다."""
    from PyQt6.QtCore import QMarginsF, QUrl
    from PyQt6.QtGui import QTextDocument, QPdfWriter, QPageSize, QPageLayout, QImage
    from viewer.notes import media
    doc = QTextDocument()
    for sha, p in (images or {}).items():
        q = QImage(p)
        if not q.isNull():
            doc.addResource(QTextDocument.ResourceType.ImageResource.value, QUrl(media.media_url(sha)), q)
    doc.setHtml(html)
    part = str(dst) + ".part"
    w = QPdfWriter(part)
    w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    w.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
    w.setResolution(150)
    w.setTitle(title)
    w.setCreator("PolyPinax")
    try:
        doc.print(w)
        del w
        os.replace(part, str(dst))
    except BaseException:
        _try_remove(part)                                 # 261211-73 K20: 실패면 .part 를 남기지 않는다
        raise


# ── 보조 프로세스 쪽 (proc.serve 가 부른다) ──
def serve_job(conn, job: dict) -> None:
    """일감 `note_export` — {"fmt": "docx"|"hwpx", "dst", "items"}. `.part` 에 쓰고 바꿔 단다, 실패면 지운다."""
    from viewer.convert import translate_doc
    dst = job["dst"]
    conn.send(("progress", 0, 1, os.path.basename(dst)))
    part = dst + ".part"
    _read_figs(job["items"])
    try:
        if job["fmt"] == "hwpx":
            translate_doc.write_hwpx([(0, job["items"])], part, lang="ko")
        else:
            translate_doc.write_docx([(0, job["items"])], part, lang="ko")
        if conn.poll(0):                                  # 그 사이 취소
            os.remove(part)
            return
        os.replace(part, dst)
    except Exception:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    conn.send(("done",))


def _read_figs(items) -> None:
    """그림 항목의 {"file": 경로} 를 바이트로 — 보조 프로세스 안에서만(메인·배경 줄이 묶음 그림 바이트를 모아 들고 있지 않게,
    261211-67 K9). 읽지 못한 그림은 뺀다."""
    for k in range(len(items) - 1, -1, -1):
        it = items[k]
        if it and it[0] == "fig" and isinstance(it[1][0], dict):
            try:
                data = Path(it[1][0]["file"]).read_bytes()
            except OSError:
                del items[k]
                continue
            items[k] = (it[0], (data,) + tuple(it[1][1:])) + tuple(it[2:])


# ── 클립보드 ──
def clipboard_put(html: str, text: str) -> None:
    from viewer import clipboard_util
    clipboard_util.set_html(_body(html), text)


class Exporter:
    """NotesController 에 붙는 내보내기 일꾼 — [내보내기 ▾] 메뉴."""

    def __init__(self, ctl):
        self.ctl = ctl

    def _tags(self, path):
        try:
            return list(self.ctl.win.bookmark_tree._tags.get(path) or [])
        except Exception:
            return []

    def _export_dir(self) -> str:
        v = (getattr(self.ctl.win, "_prefs", {}) or {}).get("notes")
        return str(v.get("export_dir") or "") if isinstance(v, dict) else ""

    def copy_all(self) -> None:
        ctl = self.ctl
        if not ctl._path:
            return
        ctl.save_now()
        path, tags, sty = ctl._path, self._tags(ctl._path), ctl.styles()

        def job():
            h = compose_html(bundle(ctl._store(), path, tags, sty), images="file")
            return h, plain_text(h)

        def done(r):
            if isinstance(r, Exception):
                ctl._log("export", r)
                return
            clipboard_put(r[0], r[1])
            if ctl.pane is not None:
                ctl.pane.notice(tr("노트 전체를 복사했습니다."))
        ctl.queue.submit(job, done)

    def export(self, fmt: str) -> None:
        """fmt = 'docx'|'hwpx'|'pdf'. 모으기·PDF 는 노트 배경 줄, Word·HWPX 쓰기는 보조 프로세스(진행 창·취소)."""
        ctl = self.ctl
        if not ctl._path:
            return
        ctl.save_now()
        path, tags, edir, sty = ctl._path, self._tags(ctl._path), self._export_dir(), ctl.styles()

        def job():
            b = bundle(ctl._store(), path, tags, sty)
            dst = out_path(path, fmt, edir)
            if fmt == "pdf":
                write_pdf(compose_html(b), b["images"], dst, b["name"])
                return {"dst": str(dst), "done": True}
            return {"dst": str(dst), "items": to_items(b)}

        def done(r):
            if isinstance(r, Exception):
                ctl._log("export", r)
                if ctl.pane is not None:
                    ctl.pane.notice(tr("내보내지 못했습니다(까닭은 error.log)."), keep=True)
                return
            if r.get("done"):
                self._finished(r["dst"])
            else:
                self._run_child(fmt, r["dst"], r["items"])
        ctl.queue.submit(job, done)

    def _run_child(self, fmt, dst, items) -> None:
        from viewer import index_proc
        from viewer.convert import proc, Cancelled
        win = self.ctl.win
        job = {"kind": JOB_KIND, "fmt": fmt, "dst": dst, "items": items}
        state = {"cancel": False}

        def work(progress):
            def on_progress(done, total, label):
                if progress(int(done), max(1, int(total)), str(label)) is False:
                    state["cancel"] = True

            def cancelled():
                if not state["cancel"] and progress(0, 1, os.path.basename(dst)) is False:
                    state["cancel"] = True
                return state["cancel"]
            ok = index_proc.run_job(job, on_progress, cancelled, server_arg=proc.SERVER_ARG, key_env=proc.KEY_ENV,
                                    what=tr("노트"))
            if state["cancel"]:
                state["left"] = drop_left([dst, dst + ".part"])   # 261211-73 K19: 배경(이 일 스레드)에서 다시 지워 본다
                raise Cancelled()
            if ok is None or not os.path.exists(dst):
                raise RuntimeError(tr("내보낼 파일을 만들지 못했습니다"))
        res = win._run_merge_job(work, tr("노트 내보내기"), counts=False, lower=True)
        if res.get("cancelled"):
            left = state.get("left")
            if left is None:                              # 일이 Cancelled 앞에서 끝나지 않았다 — 한 번만 지워 본다(메인에서 기다리지 않음)
                left = [p for p in (dst, dst + ".part") if not _try_remove(p)]
            if self.ctl.pane is not None:
                if left:
                    self.ctl.pane.notice(tr("내보내기를 멈췄습니다 — 만들던 파일을 지우지 못했습니다: {names}")
                                         .format(names=", ".join(os.path.basename(p) for p in left)), keep=True)
                else:
                    self.ctl.pane.notice(tr("내보내기를 멈췄습니다 — 만들던 파일은 지웠습니다."))
            return
        if res.get("err") or not os.path.exists(dst):
            self.ctl._log("export", RuntimeError(str(res.get("err"))))
            if self.ctl.pane is not None:
                self.ctl.pane.notice(tr("내보내지 못했습니다(까닭은 error.log)."), keep=True)
            return
        self._finished(dst)

    def _finished(self, dst) -> None:
        self.last = dst
        if self.ctl.pane is not None:
            self.ctl.pane.notice(tr("내보냈습니다: {path}").format(path=dst))
        self.offer_open(dst)

    # ── 내보낸 뒤 열기 묻기(§11.4, 261211-77) ──
    def ask_open(self, dst: str) -> str:
        """'right'(2창) · 'ext'(다른 리더·기본 프로그램) · '' — 검사가 바꿔 끼울 수 있게 따로."""
        from PyQt6.QtWidgets import QMessageBox
        from viewer.modal_util import run_modal
        pdf = str(dst).lower().endswith(".pdf")
        parent = self.ctl.pane.window() if self.ctl.pane is not None else None
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("노트 내보내기"))
        box.setText(tr("내보냈습니다: {name}\n열까요?").format(name=os.path.basename(str(dst))))
        if pdf:
            b1 = box.addButton(tr("2창에 열기"), QMessageBox.ButtonRole.AcceptRole)
            b2 = box.addButton(tr("다른 리더로 열기"), QMessageBox.ButtonRole.AcceptRole)   # 같은 역할 — 넣은 차례대로 보이게
        else:
            b1, b2 = None, box.addButton(tr("열기"), QMessageBox.ButtonRole.AcceptRole)
        b_no = box.addButton(tr("열지 않음"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b1 or b2)
        box.setEscapeButton(b_no)
        run_modal(box)
        c = box.clickedButton()
        return "right" if (b1 is not None and c is b1) else ("ext" if c is b2 else "")

    def offer_open(self, dst: str) -> str:
        if not dst or not os.path.exists(dst):
            return ""
        how = self.ask_open(dst)
        if how == "right":
            fn = getattr(self.ctl.win, "open_in_right_pane", None)
            if fn is not None:
                fn(str(dst))
        elif how == "ext":
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(dst)))
        return how
