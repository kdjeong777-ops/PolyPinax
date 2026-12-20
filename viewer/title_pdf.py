# -*- coding: utf-8 -*-
"""발표 타이틀의 PDF 쪽 그리기 — **다른 프로세스**에서(발표 SOT §6.11, 응답성 SOT §4 ③, 261211-185).

선이 많은 도면은 쪽 하나에 1~7초(실측)가 걸리고, MuPDF 는 그동안 GIL 을 쥐어 배경 스레드로 옮겨도 메인이 선다(실측 1.2초).
- `PagePainter` — 타이틀 겹 하나에 하나. 첫 PDF 에서 자식을 띄우고 겹이 닫히면 끝낸다. 달라는 것은 **가장 새 것 하나**만 기다린다.
- 자식을 띄울 수 없으면 이 프로세스의 배경 스레드에서 그린다(물러설 길 — 무거운 쪽이면 종전처럼 선다).
- 발표 중 일부분 확대(§4.3, 261211-209)도 이 자식으로 **보이는 곳만** 그린다 — `ask_region`."""
from __future__ import annotations

import json
import os
import subprocess
import threading

SERVER_ARG = "--title-pdf-server"
KEY_ENV = "POLYPDF_TITLE_PDF_KEY"
REGION = "region"                                              # 부탁의 첫 칸 — '쪽의 한 부분'(경로 자리와 겹치지 않는 말)
BOOT_WAIT_S = 20.0                                             # 자식이 이만큼 안에 붙지 않으면 물러선다


class _Pages:
    """문서 하나를 열어 두고 쪽을 그린다 — 자식(`serve`)과 물러설 길이 함께 쓴다."""

    def __init__(self):
        self._key = self._doc = None

    def draw(self, path: str, chosen: list, at: int, w: int, h: int) -> tuple:
        """→ (보여줄 쪽 목록(0부터), 그 안의 자리, 너비, 높이, 줄 바이트, RGB). `chosen` 은 고른 쪽(1부터, 빈 것 = 모두) — 없는 쪽은 빼고
        남는 것이 없으면 모든 쪽. `at` 이 음수면 마지막. 열 수 없으면 예외."""
        import fitz
        self._load(path, path)
        n = self._doc.page_count
        pages = [i - 1 for i in chosen if i <= n] or list(range(n))
        at = len(pages) - 1 if at < 0 else min(at, len(pages) - 1)
        try:
            pg = self._doc.load_page(pages[at])
            k = min(w / pg.rect.width, h / pg.rect.height)
            pm = pg.get_pixmap(matrix=fitz.Matrix(k, k), alpha=False)
            return pages, at, pm.width, pm.height, pm.stride, bytes(pm.samples)
        except Exception:                                      # noqa: BLE001 — 이 쪽만 깨졌다(너비 0) — 다른 쪽은 넘겨 볼 수 있다
            return pages, at, 0, 0, 0, b"-"

    def _load(self, path: str, key: str) -> bool:
        """문서를 연다(같은 열쇠면 그대로) → 새로 열었나."""
        import fitz
        if self._key == key:
            return False
        self.close()
        with open(path, "rb", buffering=0) as f:               # 디스크·백신을 기다리는 동안 GIL 을 쥐지 않게 먼저 훑는다
            while f.read(4 << 20):
                pass
        self._doc, self._key = fitz.open(path), key
        return True

    def run(self, *job) -> tuple:
        return self.region(job[1]) if job[0] == REGION else self.draw(*job)

    def region(self, d: dict) -> tuple:
        """261211-209(§4.3): 쪽의 한 부분 → (x, y, 너비, 높이, 줄 바이트, RGB) — x·y 는 쪽 왼쪽 위에서 잰 화소(배율 `scale`).
        `d` 는 발표 창이 연 문서의 값(`region_spec`) — 저장 전 회전·크롭·서식 체크·꺼 둔 레이어·바탕색까지 같은 모양으로."""
        import fitz
        if self._load(d["path"], "%s|%s" % (d["path"], d["tag"])):
            if d.get("pw") and self._doc.needs_pass:
                self._doc.authenticate(d["pw"])
            if d.get("hide"):
                from viewer import pdf_mirror
                pdf_mirror.hide_for_view(self._doc)
            if d.get("fields"):
                from viewer import form_fill
                form_fill.apply_fields(self._doc, {(a, b): v for a, b, v in d["fields"]})
        pg = self._doc.load_page(d["page"])
        if d.get("crop") and self._doc.xref_get_key(pg.xref, "CropBox")[1] != d["crop"]:
            self._doc.xref_set_key(pg.xref, "CropBox", d["crop"])
            pg = self._doc.load_page(d["page"])
        if int(pg.rotation) != int(d["rot"]):
            pg.set_rotation(int(d["rot"]))
        mat = fitz.Matrix(d["scale"], d["scale"])
        pm = pg.get_pixmap(matrix=mat, clip=fitz.Rect(d["clip"]), alpha=False, colorspace=fitz.csRGB)
        from viewer import page_color
        page_color.apply(pm, pg, mat, d.get("mode"))
        return pm.x, pm.y, pm.width, pm.height, pm.stride, bytes(pm.samples)

    def close(self) -> None:
        if self._doc is not None:
            self._doc.close()
        self._key = self._doc = None


def region_spec(doc, page0: int, clip, scale: float) -> dict:
    """발표 창이 연 `PdfDocument` 의 지금 모양 그대로 — `_Pages.region` 이 받는 값. 메인 스레드에서 부른다(읽기만, 그리지 않는다)."""
    from viewer import form_fill, pdf_mirror
    d, path = doc.doc, str(doc.path)
    pg = d.load_page(int(page0))
    kind, box = d.xref_get_key(pg.xref, "CropBox") if d.is_pdf else ("null", "")
    hide = any(c.get("text") == pdf_mirror.LAYER and not c.get("on") for c in (d.layer_ui_configs() or [])) if d.is_pdf else False
    pw = None
    if d.needs_pass:
        from viewer import secure_store
        pw = secure_store.get_session(path)
    return {"path": path, "tag": doc._cache_tag, "page": int(page0), "rot": int(pg.rotation), "crop": box if kind == "array" else "",
            "clip": [float(v) for v in clip], "scale": float(scale), "mode": doc._pc_mode(), "hide": hide, "pw": pw,
            "fields": [[a, b, v] for (a, b), v in form_fill.pending(path).items()]}


class PagePainter:
    """`ask(token, …)` → 배경 스레드가 `deliver(token, 결과 | None)` 를 부른다(None = 열 수 없음)."""

    def __init__(self, deliver):
        self._deliver, self._cv = deliver, threading.Condition()
        self._want, self._stop = None, False
        self._proc = self._conn = None
        threading.Thread(target=self._run, name="title-pdf", daemon=True).start()

    def ask(self, token: int, path, chosen: list, at: int, w: int, h: int) -> None:
        with self._cv:
            self._want = (token, str(path), list(chosen), int(at), int(w), int(h))
            self._cv.notify()

    def ask_region(self, token: int, spec: dict) -> None:
        """261211-209(발표 SOT §4.3): 쪽의 한 부분 — `deliver(token, (x, y, w, h, stride, RGB) | None)`."""
        with self._cv:
            self._want = (token, REGION, spec)
            self._cv.notify()

    def close(self) -> None:
        """기다리지 않는다 — 그리는 중이어도 자식을 바로 끝낸다(우리가 띄운 것, 파일은 읽기만 한다)."""
        with self._cv:
            self._stop = True
            p = self._proc
            self._cv.notify()
        if p is not None:
            try:
                p.kill()
            except OSError:
                pass

    # ── 배경 스레드 ──
    def _run(self) -> None:
        here = None
        while True:
            with self._cv:
                while self._want is None and not self._stop:
                    self._cv.wait()
                if self._stop:
                    break
                job, self._want = self._want, None
            if here is None and self._conn is None and not self._boot():
                here = _Pages()
            if here is None:
                out = self._remote(job[1:])
                if out is False and not self._stop:            # 자식이 죽었다 — 이 프로세스에서 이어 그린다
                    here = _Pages()
            if here is not None and not self._stop:
                try:
                    out = here.run(*job[1:])
                except Exception:                              # noqa: BLE001 — 깨진 PDF: 겹이 안내 글로
                    out = None
            with self._cv:
                if self._stop:
                    break
                stale = self._want is not None and self._want[0] != job[0]
            if not stale:
                self._deliver(job[0], out)
        if here is not None:
            here.close()
        if self._conn is not None:
            self._conn.close()

    def _remote(self, job):
        """결과 · None(열 수 없음) · False(자식이 끝났다)."""
        try:
            self._conn.send_bytes(json.dumps(job).encode("utf-8"))
            head = json.loads(self._conn.recv_bytes())
            return (*head, self._conn.recv_bytes()) if head else None
        except (OSError, EOFError, ValueError):
            return False

    def _boot(self) -> bool:
        try:
            from multiprocessing.connection import Client, Listener

            from viewer.child_job import attach
            from viewer.index_proc import _command
            key = os.urandom(16)
            ls = Listener(family="AF_PIPE", authkey=key)
            addr, joined = ls.address, threading.Event()
            proc = subprocess.Popen(_command(addr, SERVER_ARG), env=dict(os.environ, **{KEY_ENV: key.hex()}),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            attach(proc)                                       # 앱이 어떻게 끝나든 자식도 끝난다
            with self._cv:
                self._proc = proc
                if self._stop:                                 # 띄우는 사이 닫혔다
                    proc.kill()
            bad = []

            def watch():                                       # accept() 에는 시간 한도가 없다 — 자식이 못 붙으면 우리가 붙어 깨운다
                try:
                    proc.wait(BOOT_WAIT_S)
                except subprocess.TimeoutExpired:
                    pass
                if not joined.is_set():
                    bad.append(1)
                    proc.kill()
                    try:
                        Client(addr, family="AF_PIPE", authkey=key).close()
                    except Exception:                          # noqa: BLE001
                        pass
            threading.Thread(target=watch, name="title-pdf-watch", daemon=True).start()
            try:
                conn = ls.accept()
            finally:
                joined.set()
                ls.close()
            if bad:
                conn.close()
                return False
            self._conn = conn
            return True
        except Exception:                                      # noqa: BLE001 — 띄울 수 없는 기기
            return False


def child_check() -> None:
    """빌드본 자가 시험(릴리스 SOT §5) — 자식을 실제로 띄워 작은 PDF 한 쪽을 그려 받는다. 안 되면 예외.
    평소에는 자식이 없어도 물러설 길로 그려져, 빌드에서 빠진 것을 아무도 모른다."""
    import shutil
    import tempfile

    import fitz
    d = tempfile.mkdtemp(prefix="titlepdf_")
    p = PagePainter(lambda *_a: None)
    try:
        f = os.path.join(d, "a.pdf")
        doc = fitz.open()
        pg = doc.new_page(width=80, height=60)
        pg.draw_rect(pg.rect, color=(1, 0, 0), fill=(1, 0, 0))
        doc.save(f)
        doc.close()
        out = p._remote((f, [], 0, 80, 60)) if p._boot() else False
        if not out or out[2:4] != (80, 60) or out[5][:3] != b"\xff\x00\x00":
            raise RuntimeError("타이틀 PDF 자식이 쪽을 그려 보내지 않음(%s)" % SERVER_ARG)
    finally:
        p.close()
        if p._proc is not None:
            try:
                p._proc.wait(5)                                # 자식이 파일을 놓아야 폴더를 지울 수 있다
            except subprocess.TimeoutExpired:
                pass
        shutil.rmtree(d, ignore_errors=True)


def serve(address: str) -> None:
    """자식 쪽 — `main.py` 가 PyQt 를 싣기 전에 부른다. 부모 쪽 연결이 닫히면 끝난다."""
    from multiprocessing.connection import Client
    conn = Client(address, family="AF_PIPE", authkey=bytes.fromhex(os.environ.get(KEY_ENV, "")))
    pages = _Pages()
    while True:
        try:
            job = json.loads(conn.recv_bytes())
        except (EOFError, OSError):
            return
        try:
            *head, px = pages.run(*job)
        except Exception:                                      # noqa: BLE001 — 깨진 PDF
            head, px = None, b""
        try:
            conn.send_bytes(json.dumps(head).encode("utf-8"))
            if head:
                conn.send_bytes(px)
        except (EOFError, OSError):
            return
