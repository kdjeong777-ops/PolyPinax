# -*- coding: utf-8 -*-
"""노트 넣기 — 끌어 놓기·붙여넣기·캡처·AI 요약·원본 링크 (노트 SOT §9·§6.2, 261211-57 P3).

가르는 차례(§9 끝 줄): 쪽 mime → 파일 URL → 그림 → (출처 있는) 글 → 그 밖은 편집기 기본(꼴 걷은 글).
무거운 일(쪽 그리기·그림 굽기·파일 읽기·docx)과 DB 는 모두 배경 줄 — 메인은 결과(그림·HTML)를 넣기만 한다.
넣는 자리는 놓은 때의 커서 자리를 기억해 두고, 결과가 오면 거기서부터 차례로 넣는다.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
from html import escape
from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QMessageBox, QCheckBox, QFileDialog

from viewer.i18n import tr, trn


def _copy_related(pdf, src):
    """배경 — 관련자료 폴더에 복사(노트 SOT §9.7) → ('related', 이름, 대신 자리였나) 또는 ('related_fail', 이름)."""
    from viewer.notes import related
    name = Path(src).name
    try:
        _dst, fb = related.copy_in(pdf, src)
        return ("related", name, fb)
    except Exception as e:                          # noqa: BLE001
        try:
            from viewer import settings_store
            settings_store._log_error("[notes] related copy failed: %s" % type(e).__name__)
        except Exception:
            pass
        return ("related_fail", name)
from viewer.notes import const, media

PAGES_MIME = "application/x-polypdf-pages"


def open_link(doc_id: str, page: int | None = None) -> str:
    """원본으로 가는 링크(§6.2) — 쪽은 1부터. 이동 따라감이 doc_id 를 지키므로 경로가 바뀌어도 간다."""
    q = {"doc": doc_id}
    if page is not None:
        q["page"] = str(int(page) + 1)
    return "polynote://open?" + urllib.parse.urlencode(q)


def parse_link(href: str):
    """polynote://open?doc=…&page=… → (doc_id, 0부터 쪽|None). 아니면 None."""
    u = urllib.parse.urlsplit(href or "")
    if u.scheme != "polynote":
        return None
    q = dict(urllib.parse.parse_qsl(u.query))
    if not q.get("doc"):
        return None
    try:
        pg = max(0, int(q["page"]) - 1) if q.get("page") else None
    except ValueError:
        pg = None
    return q["doc"], pg


def _a(href: str, text: str) -> str:
    return '<a href="%s">%s</a>' % (escape(href, quote=True), escape(text))


def _clean_html(html: str) -> str:
    """§6.2 — 붙여 넣는 HTML 의 꼴(style·class·font·script)을 걷는다."""
    import re
    html = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", "", html or "")
    html = re.sub(r"(?i)\s(style|class|face|size|color|bgcolor|width|height|align)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", html)
    html = re.sub(r"(?i)</?(font|span|table|tbody|thead|tr|td|th|colgroup|col)\b[^>]*>", " ", html)
    return html


class Inserter:
    """컨트롤러(NotesController)에 붙는 넣기 일꾼 — 편집기의 `drop_handler`."""

    def __init__(self, ctl):
        self.ctl = ctl

    # ── 공용 ──
    @property
    def ed(self):
        return self.ctl.pane.editor

    def _store(self):
        return self.ctl._store()

    def _submit(self, job, ops_done):
        path, gen = self.ctl._path, self.ctl._gen

        def done(r, p=path, g=gen):
            if self.ctl.pane is None or p != self.ctl._path or g != self.ctl._gen:
                return
            if isinstance(r, Exception):
                self.ctl._log("insert", r)
                self.ctl.pane.notice(tr("넣지 못했습니다(까닭은 error.log)."), keep=True)
                return
            ops_done(r)
        self.ctl.queue.submit(job, done)

    def _run_ops(self, ops, pos) -> None:
        """배경에서 만든 넣을 것 목록을 놓은 자리부터 차례로."""
        n = 0
        rel, fb, bad = [], False, []
        for op in ops or []:
            kind = op[0]
            n += 1 if kind in ("img", "html", "summary") else 0
            if kind == "related":
                rel.append(op[1]); fb = fb or op[2]
                continue
            if kind == "related_fail":
                bad.append(op[1])
                continue
            if kind == "img":
                _, sha, img, cap = op
                pos = self.ed.insert_image(sha, img, pos, cap)
            elif kind == "html":
                pos = self.ed.insert_html_at(op[1], pos)
            elif kind == "summary":
                pos = self._insert_summary(op[1], op[2], op[3], pos)
            elif kind == "bad_img" and self.ctl.pane is not None:
                self.ctl.pane.notice(tr("그림을 읽지 못해 링크로 넣었습니다: {name}").format(name=op[1]), keep=True)
                return
        if (rel or bad) and self.ctl.pane is not None:      # 261211-79(§9.7)
            self.ctl.refresh_related()
            if bad:
                self.ctl.pane.notice(tr("관련자료에 복사하지 못했습니다: {names}").format(names=", ".join(bad)), keep=True)
            elif fb:
                self.ctl.pane.notice(tr("원문 폴더에 쓸 수 없어 관련자료를 노트 자료 폴더에 넣었습니다: {names}").format(names=", ".join(rel)))
            elif not n:
                self.ctl.pane.notice(tr("관련자료에 넣었습니다: {names}").format(names=", ".join(rel)))
            if bad or fb or not n:
                return
        if n and self.ctl.pane is not None:
            self.ctl.pane.notice(tr("노트에 넣었습니다."))   # 261211-78: 한 일을 상태 줄에

    def _store_image(self, st, img, src=None, page=None):
        r = st.put_media(img)
        from PyQt6.QtGui import QImage
        shown = QImage()
        p = media.find_media(st.media_dir(), r["sha"])
        shown.load(str(p)) if p else None
        cap = ""
        if src:
            did = st.ensure_doc(src)
            cap = _a(open_link(did, page), "%s p.%d" % (Path(src).name, int(page) + 1) if page is not None else Path(src).name)
        return ("img", r["sha"], shown if not shown.isNull() else img, cap)

    def warn_big(self) -> bool:
        """본문 HTML 이 `NOTE_BIG_HTML_BYTES` 를 넘으면 넣기 전에 '노트가 큽니다' 한 줄(§13.1, 261211-67 K9 — 막지는 않는다)."""
        if len(self.ed.toHtml().encode("utf-8")) <= const.NOTE_BIG_HTML_BYTES:
            return False
        if self.ctl.pane is not None:
            self.ctl.pane.notice(tr("노트가 큽니다 — 더 넣으면 열고 저장하는 데 오래 걸릴 수 있습니다. 새 노트로 나누어 보세요."), keep=True)
        return True

    # ── 끌어 놓기·붙여넣기 한 곳 ──
    def handle(self, md, pos) -> bool:
        if self.ctl._readonly or not self.ctl._path:
            return False
        self.warn_big()
        from viewer.widgets.thumbs_list import pages_from_mime
        pg = pages_from_mime(md)
        if pg:
            return self.pages(pg[1], pos)
        if md.hasUrls():
            files = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and u.toLocalFile()]
            webs = [u.toString() for u in md.urls() if not u.isLocalFile()]
            if files:
                return self.files(files, pos)
            if webs:
                self.ed.insert_html_at(" ".join(_a(w, w) for w in webs) + " ", pos)
                return True
        if md.hasImage():
            img = md.imageData()
            if img is not None and not img.isNull():
                self.ctl.save_now()
                self._submit(lambda: [self._store_image(self._store(), img)], lambda ops, p=pos: self._run_ops(ops, p))
                return True
        if md.hasFormat(media.SRC_MIME) and md.hasText():
            return self.text_with_source(md, pos)
        return False

    def text_with_source(self, md, pos) -> bool:
        """§9.1 — 앱 안 복사 글 + 끝에 출처 `(p. N)` 링크."""
        try:
            src = json.loads(bytes(md.data(media.SRC_MIME)).decode("utf-8"))
            f, page = str(src.get("file") or ""), int(src.get("page") or 0)
        except Exception:
            return False
        if not f:
            return False
        txt = md.text()
        end = self.ed.insert_html_at(escape(txt).replace("\n", "<br>"), pos)

        def job():
            return [("html", " (" + _a(open_link(self._store().ensure_doc(f), page), "p. %d" % (page + 1)) + ")")]
        self._submit(job, lambda ops, p=end: self._run_ops(ops, p))
        return True

    def pages(self, pairs, pos) -> bool:
        """§9.3 — 썸네일 쪽 → 쪽 그림 + 캡션 '파일 p.N'(원본 링크). `NOTE_MAX_DROP_PAGES` 를 넘으면 묻는다."""
        pairs = list(pairs or [])
        if not pairs:
            return False
        if len(pairs) > const.NOTE_MAX_DROP_PAGES:
            ans = QMessageBox.question(self.ctl.win, tr("쪽 넣기"),
                                       trn("{n}쪽을 그림으로 넣을까요? 노트가 커집니다.", len(pairs)).format(n=len(pairs)))
            if ans != QMessageBox.StandardButton.Yes:
                return True
        self.ctl.save_now()

        def job():
            st = self._store()
            return [self._store_image(st, media.render_page(f, p), f, p) for f, p in pairs]
        self._submit(job, lambda ops, p=pos: self._run_ops(ops, p))
        return True

    def _img_mode(self, n_images: int) -> str:
        """그림 파일을 넣는 법 — 'embed'·'link'(§9.4). `notes.img_drop` 가 ask 면 묻고, '다음부터 묻지 않음' 이면 기억."""
        prefs = self.ctl.win._prefs.setdefault("notes", {})
        mode = prefs.get("img_drop") or "ask"
        if mode in ("embed", "link"):
            return mode
        box = QMessageBox(self.ctl.win)
        box.setWindowTitle(tr("그림 넣기"))
        box.setText(trn("그림 {n}개를 어떻게 넣을까요?", n_images).format(n=n_images))
        b_emb = box.addButton(tr("그림으로 넣기"), QMessageBox.ButtonRole.AcceptRole)
        b_lnk = box.addButton(tr("링크로 넣기"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        chk = QCheckBox(tr("다음부터 묻지 않음"))
        box.setCheckBox(chk)
        from viewer.modal_util import run_modal
        run_modal(box)                                  # 닫힌 뒤 지운다(deleteLater — 아래 읽기는 같은 순간이라 그대로 됨)
        got = box.clickedButton()
        mode = "embed" if got is b_emb else ("link" if got is b_lnk else "")
        if mode and chk.isChecked():
            prefs["img_drop"] = mode
            try:
                self.ctl.win._save_settings_now()
            except Exception:
                pass
        return mode

    def files(self, files, pos) -> bool:
        """§9.4·§9.6 — PDF 는 원본 링크, 그림은 묻고(캡처 컷은 늘 그림), AI 요약 꼴은 내용째, 그 밖은 파일 링크."""
        try:
            from viewer.screenshot import temp_screenshot_dir
            tmp_shot = os.path.normcase(str(temp_screenshot_dir()))
        except Exception:
            tmp_shot = None
        imgs = [f for f in files if media.is_image(f)]
        user_imgs = [f for f in imgs if not (tmp_shot and os.path.normcase(f).startswith(tmp_shot))]
        mode = self._img_mode(len(user_imgs)) if user_imgs else "embed"
        if not mode:
            return True
        summaries = [f for f in files if f.lower().endswith(media.SUMMARY_EXT)]
        if summaries:
            self._before_import()
        self.ctl.save_now()
        day = time.strftime("%Y-%m-%d")
        pdf = self.ctl._path

        def job():
            st = self._store()
            ops = []
            for f in files:
                name = Path(f).name
                low = f.lower()
                if low.endswith(".pdf"):
                    ops.append(("html", _a(open_link(st.ensure_doc(f)), name) + " "))
                elif f in imgs:
                    if f in user_imgs and mode == "link":
                        ops.append(("html", _a(QUrl.fromLocalFile(f).toString(), name) + " "))
                    else:
                        im = media.load_image_file(f)
                        ops.append(self._store_image(st, im) if not im.isNull()
                                   else ("html", _a(QUrl.fromLocalFile(f).toString(), name) + " "))
                        if im.isNull():
                            ops.append(("bad_img", name))     # 261211-73 K17: 못 읽은 그림은 링크로 넣고 알린다
                elif f in summaries:
                    kind, content = media.read_summary(f)
                    ops.append(("summary", kind, content, "%s (%s)" % (name, day)))
                    ops.append(_copy_related(pdf, f))         # 261211-79(§9.7): 원본은 관련자료 폴더에
                else:
                    ops.append(("html", _a(QUrl.fromLocalFile(f).toString(), name) + " "))
            return ops
        self._submit(job, lambda ops, p=pos: self._run_ops(ops, p))
        return True

    # ── AI 요약 (§9.6) ──
    def _before_import(self) -> None:
        """넣기 전 판을 이력('import')에 — 저장된 노트가 있을 때만."""
        self.ctl.save_now()
        path = self.ctl._path

        def job():
            st = self._store()
            d = st.find_doc(path)
            n = st.note_for_doc(d["doc_id"]) if d else None
            if n is not None and (n.get("body_html") or "").strip():
                st.add_revision(n["note_id"], "import", n["body_html"], n["apa_text"])
                st.conn.commit()
            return None
        self.ctl.queue.submit(job)

    def pick_summary(self) -> None:
        if self.ctl._readonly or not self.ctl._path:
            return
        fs, _ = QFileDialog.getOpenFileNames(self.ctl.win, tr("요약 파일 넣기"), "",
                                             tr("요약 파일") + " (*.txt *.md *.markdown *.html *.htm *.docx *.pdf)")
        if fs:
            self.warn_big()
            self.files(fs, self.ed.textCursor().position())

    # ── 관련자료 첨부 (§9.7, 261211-79) ──
    def pick_attach(self) -> None:
        """동영상·음성·문서 등 아무 파일을 이 PDF 의 관련자료 폴더에 복사만(노트 본문은 그대로)."""
        if not self.ctl._path:
            return
        fs, _ = QFileDialog.getOpenFileNames(self.ctl.win, tr("관련자료 첨부"), "", tr("모든 파일") + " (*)")
        if fs:
            self.attach_files(fs)

    def attach_files(self, files) -> None:
        pdf = self.ctl._path
        files = list(files)
        self._submit(lambda: [_copy_related(pdf, f) for f in files], lambda ops: self._run_ops(ops, None))

    def _insert_summary(self, kind, content, title, pos) -> int:
        c = self.ed._cursor_at(pos)
        if c.block().text().strip():
            c.movePosition(c.MoveOperation.EndOfBlock)
            c.insertBlock()
        self.ed.setTextCursor(c)
        c.insertText(tr("AI 요약 — {name}").format(name=title))
        self.ed.set_heading(2)
        c = self.ed.textCursor()
        c.movePosition(c.MoveOperation.EndOfBlock)
        c.insertBlock()
        self.ed.setTextCursor(c)
        self.ed.set_heading(0)
        c = self.ed.textCursor()
        if kind == "markdown":
            from PyQt6.QtGui import QTextDocument
            d = QTextDocument()
            d.setMarkdown(content)
            c.insertHtml(_clean_html(d.toHtml()))
        elif kind == "html":
            c.insertHtml(_clean_html(content))
        else:
            c.insertHtml("<p>" + "</p><p>".join(escape(x) for x in content.splitlines()) + "</p>")
        c.insertBlock()
        self.ed.setTextCursor(c)
        return c.position()

    # ── 캡처해 넣기 (§9.2) ──
    def capture(self) -> None:
        """스크린샷 SOT 의 영역 캡처 덮개를 그대로 써서 고른 영역을 커서 자리에 + 출처 링크(그때 활성 창의 파일·쪽)."""
        if self.ctl._readonly or not self.ctl._path:
            return
        win = self.ctl.win
        pos = self.ed.textCursor().position()
        from viewer.widgets.region_capture import RegionCaptureOverlay
        ov = RegionCaptureOverlay(mode="region", fixed_size=None, copy_mode=getattr(win, "_cap_copy", "visible"),
                                  parent=win, last_region=getattr(win, "_cap_last_region", None))
        pm = ov.grab()
        if ov.region_out:
            win._cap_last_region = ov.region_out
        self.insert_pixmap(pm, pos)

    def insert_pixmap(self, pm, pos) -> None:
        if pm is None or pm.isNull():
            return
        img = pm.toImage()
        view = getattr(self.ctl.win, "main_view", None)
        try:
            mv = self.ctl.win._mv[getattr(self.ctl.win, "_active_pane", 0)]
        except Exception:
            mv = view
        src = mv.current_file() if mv is not None else None
        page = mv.current_page() if (mv is not None and src) else None
        src = str(src) if src and str(src).lower().endswith(".pdf") else None
        self.ctl.save_now()
        self._submit(lambda: [self._store_image(self._store(), img, src, page)], lambda ops, p=pos: self._run_ops(ops, p))

    # ── 링크 누르기 (§6.2) ──
    def follow(self, href: str) -> None:
        got = parse_link(href)
        if got is None:
            from PyQt6.QtGui import QDesktopServices
            u = QUrl(href)
            if u.scheme() in ("http", "https", "file"):
                QDesktopServices.openUrl(u)
            return
        doc_id, page = got

        def job():
            return self._store().doc_path(doc_id)

        def done(p):
            if isinstance(p, Exception) or not p:
                return
            if not Path(p).exists():
                self.ctl.pane.notice(tr("원본 파일을 찾지 못했습니다: {path}").format(path=p), keep=True)
                return
            self.ctl.win.open_pdf(Path(p), page=page if page is not None else None)
        self.ctl.queue.submit(job, done)
