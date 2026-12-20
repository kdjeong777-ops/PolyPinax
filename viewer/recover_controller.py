# -*- coding: utf-8 -*-
"""비정상 종료 뒤 편집 되살리기 — 창 쪽(모으기·묻기·다시 넣기) (261211-208, 책갈피창·저장 SOT §4.7.32).

- `TICK_MS` 마다 저장 안 한 편집을 모은다(메인은 모아서 pickle 까지만). 앞과 같으면 아무것도 하지 않고, 다르면 배경 줄
  `_RecoverLine` 이 디스크와 견줘 `edit_recover.Session` 에 쓴다. 저장·취소·버림으로 남은 것이 없으면 지운다.
- `main.py` 가 창을 띄운 뒤 `_recover_start()` 를 부른 창에서만 돈다(검사·부속 프로그램은 돌지 않는다).
- 되살리기는 그 창이 보던 폴더·파일을 다시 열고 편집 모드로 들어가 **메모리에만** 넣는다 — 원본은 사용자가 [저장] 할 때만.
"""
from __future__ import annotations

import os
import pickle
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox

from viewer import edit_recover as er
from viewer.i18n import tr
from viewer.modal_util import run_modal


class _RecoverLine(QObject):
    """배경 줄 하나 — 쓰기는 **마지막 것만**, 나머지 일은 차례대로."""
    scanned = pyqtSignal(object, int)
    failed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session = er.Session()
        self._cv = threading.Condition()
        self._blob = None
        self._jobs: list = []
        self._busy = self._stop = False
        self._th = threading.Thread(target=self._run, name="polypdf-recover", daemon=True)
        self._th.start()

    def write(self, blob: bytes) -> None:
        with self._cv:
            self._blob = blob
            self._cv.notify_all()

    def job(self, fn) -> None:
        with self._cv:
            self._jobs.append(fn)
            self._cv.notify_all()

    def idle(self) -> bool:
        with self._cv:
            return self._blob is None and not self._jobs and not self._busy

    def close(self, timeout: float = 3.0) -> None:
        """정상 종료 — 남긴 것을 지우고 끝낸다(상한)."""
        with self._cv:
            self._blob = None
            self._jobs.append(self.session.drop)
            self._stop = True
            self._cv.notify_all()
        self._th.join(timeout)

    def _run(self) -> None:
        while True:
            with self._cv:
                while self._blob is None and not self._jobs:
                    if self._stop:
                        return
                    self._cv.wait()
                blob, self._blob = self._blob, None
                jobs, self._jobs = self._jobs, []
                self._busy = True
            try:
                if blob is not None:
                    self.session.write(blob)
            except Exception as e:                    # 디스크 가득 등 — 편집은 그대로, 다음 바뀜에 다시
                self._tell(self.failed, str(e))
            for fn in jobs:
                try:
                    fn()
                except Exception as e:
                    self._tell(self.failed, str(e))
            with self._cv:
                self._busy = False

    @staticmethod
    def _tell(sig, *a) -> None:
        try:
            sig.emit(*a)
        except RuntimeError:                          # 창이 이미 지워졌다
            pass


def _k(path) -> str:
    from viewer.pathutil import norm_key
    return norm_key(str(path))


class RecoverMixin:
    RECOVER_TICK_MS = 3000            # 이 간격으로 바뀐 것이 있나 본다 — 강제 종료면 마지막 이만큼을 잃을 수 있다
    RECOVER_TREE_WAIT_MS = 20000      # 되살릴 때 책갈피창에 그 파일 줄이 나타나기를 기다리는 상한

    # ── 남기기 ──────────────────────────────────────────────────────
    def _recover_start(self) -> None:
        """남기기를 시작하고 지난 실행이 남긴 것을 찾는다(배경) — `main.py` 가 창을 띄운 뒤 한 번."""
        if self.__dict__.get("_rcv_line") is not None:
            return
        line = self._rcv_line = _RecoverLine(self)
        self._rcv_last = None
        line.scanned.connect(self._recover_found)
        line.failed.connect(lambda e: self._recover_log(e))
        t = self._rcv_timer = QTimer(self)
        t.setTimerType(Qt.TimerType.CoarseTimer)
        t.setInterval(self.RECOVER_TICK_MS)
        t.timeout.connect(self._recover_tick)
        t.start()
        line.job(lambda: line._tell(line.scanned, *er.scan()))

    @staticmethod
    def _recover_log(text: str) -> None:
        try:
            from viewer.settings_store import settings_dir
            import time
            with open(settings_dir() / "error.log", "a", encoding="utf-8") as f:
                f.write("%s edit_recover: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
        except Exception:
            pass

    def _recover_tick(self) -> None:
        if getattr(self, "_merge_busy", 0) or getattr(self, "_hist_applying", False):
            return                                   # 저장하는 중 — 끝난 뒤에
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return                                   # 긋거나 끄는 중
        try:
            data = self._recover_collect()
            blob = pickle.dumps(data, pickle.HIGHEST_PROTOCOL) if data["files"] else None
        except Exception as e:
            self._recover_log("collect %s: %s" % (type(e).__name__, e))
            return
        notes = self.__dict__.pop("_rcv_notes", None) or []
        if blob == self._rcv_last and not notes:
            return
        self._rcv_last = blob
        if blob is not None and notes:
            blob = pickle.dumps(dict(data, notes=notes), pickle.HIGHEST_PROTOCOL)
        self._rcv_line.write(blob if blob is not None else pickle.dumps({"files": {}}))

    def _recover_saved(self, path, sig) -> None:
        """앱이 이 파일을 저장했다(`_finalize_save`) — 다음 점검 전에 또 고치면 편집이 '비어 있던' 때가 없어 옛 지문이 남는다(261211-227)."""
        if self.__dict__.get("_rcv_line") is not None and sig:
            self.__dict__.setdefault("_rcv_notes", []).append(["saved", _k(path), sig])

    def _recover_moved(self, pairs) -> None:
        """이름 변경·이동 — 지문은 새 경로로(새로 재면 그 전에 밖에서 바뀐 것을 놓친다)."""
        if self.__dict__.get("_rcv_line") is not None and self._rcv_last is not None:
            self.__dict__.setdefault("_rcv_notes", []).extend(["moved", _k(o), _k(n)] for o, n in pairs)

    def _recover_collect(self) -> dict:
        """저장 안 한 편집 전부 — {"ctx": 보던 것, "files": {키: 기록}}. 값은 참조 그대로(부른 쪽이 곧바로 pickle)."""
        files: dict = {}
        shown = {}
        secret = set()
        for mv in getattr(self, "_mv", []) or []:
            f = mv.current_file()
            if f:
                shown[_k(f)] = str(f)
                if getattr(getattr(mv, "_doc", None), "password_protected", False):
                    secret.add(_k(f))

        def rec(path):
            k = _k(path)
            return files.setdefault(k, {"path": shown.get(k, str(path))})

        in_edit = self._in_edit()
        if in_edit and self._edit_dirty:
            for p in set(shown.values()) | set(getattr(self, "_edit_files", None) or ()):
                st = self._meta_store_for(p)
                key = st._key(p) if st is not None else None
                if key is not None and key in st._data["files"]:
                    rec(p)["meta"] = {"base": str(st.base), "key": key, "entry": st._data["files"][key]}
                hl = self._ensure_hyperlink_store()
                key = hl._rel_key(p) if hl is not None else None
                if key is not None:
                    rec(p)["links"] = {"base": str(hl.base), "key": key, "entry": hl._data["links"].get(key) or {}}
        # 저장 전 회전 — 편집 모드가 아니어도(이번 실행의 기억 `_ROT_MEM` 포함)
        from viewer import page_meta as pm, page_crop as pc, doc_meta as dm, form_fill as ff
        rots = {b: (b, r) for b, r in pm._ROT_MEM.items()}
        for st in [self._page_meta] + list((self.__dict__.get("_page_meta_other") or {}).values()):
            if st is not None and st.base:
                rots[pm._base_key(st.base)] = (str(st.base), st.pdf_rotations_all())
        for base, r in rots.values():
            for key, v in (r or {}).items():
                v = {p: int(d) % 360 for p, d in v.items() if int(d) % 360}
                if v:
                    rec(os.path.join(base, key))["rotation"] = {"base": base, "key": key, "v": v}
        for p, v in pc._PENDING.items():
            if v:
                rec(p)["crop"] = {str(a): b for a, b in v.items()}
        for p in dm.pending_paths():
            rec(p)["info"] = dm.pending(p)
        for p in ff.pending_paths():
            v = ff.recover_values(p)
            if v:
                rec(p)["form"] = v
        for bt in (self.bookmark_tree, self.bookmark_tree_right):
            for p in bt.edited_paths() if bt.is_edit_mode() else ():      # 261211-225: 그 창의 편집 모드로 · -227: 줄이 든 지금 경로로
                got = bt.bookmarks_of(p)
                if got is not None:
                    rec(p)["bookmarks"] = got
        pt = self.page_thumbs
        if getattr(pt, "_doc", None) is not None and pt.is_page_dirty():
            temps = set(pt._staged_tmp)
            plan = [list(v) if isinstance(v, (list, tuple)) else v for v in pt.plan_values()]
            rec(pt._doc.path)["pages"] = {
                "plan": plan, "count": int(pt._orig_count),
                "alias": [[s, i, pg] for (s, i), pg in pt.split_alias().items()],
                "temps": sorted({v[0] for v in plan if isinstance(v, list) and v[0] in temps})}
        for p, got in (self.__dict__.get("_pages_kept") or {}).values():      # 261211-214: 2단 옆 창 파일의 보관한 쪽 편집
            plan = [list(v) if isinstance(v, (list, tuple)) else v for v in got["values"]]
            rec(p)["pages"] = {
                "plan": plan, "count": got["count"], "alias": [[s, i, pg] for (s, i), pg in got["alias"].items()],
                "temps": sorted({v[0] for v in plan if isinstance(v, list) and v[0] in set(got["tmp"])})}
        if not files:
            return {"files": {}}
        from viewer import secure_store
        for k, r in files.items():
            try:
                if k in secret or secure_store.get_session(r["path"]):
                    r["secret"] = True
            except Exception:
                r["secret"] = True
        return {"ctx": self._recover_ctx(), "files": files}

    def _recover_ctx(self) -> dict:
        mv = self.main_view
        cur = mv.current_file() if mv is not None else None
        bt = self.bookmark_tree
        many = [str(p) for p in (getattr(bt, "_file_list", None) or [])] if bt._is_file_mode() else []
        return {"open": self._current_open_target(), "main": str(cur) if cur else "",
                "page": int(mv.current_page()) if cur else 0,
                "photo": bool(getattr(self, "_photo_mode", False)), "list": many if len(many) > 1 else []}

    def _recover_close(self) -> None:
        """정상 종료(저장·버림을 이미 고른 뒤) — 남긴 것을 지운다."""
        line = self.__dict__.get("_rcv_line")
        if line is None:
            return
        self._rcv_timer.stop()
        line.close()

    # ── 되살리기 ────────────────────────────────────────────────────
    def _recover_found(self, left, more: int) -> None:
        if left is None:
            return
        if self._main_opening() or QApplication.activeModalWidget() is not None:
            QTimer.singleShot(500, lambda: self._recover_found(left, more))      # 시작 열기·다른 창이 끝난 뒤
            return
        from viewer.widgets.recover_dialog import RecoverDialog
        dlg = RecoverDialog(left, self)
        self._recover_dialog = dlg                                                # 검사용
        run_modal(dlg)
        picked = dlg.picked()
        if dlg.choice == "discard":
            self._rcv_line.job(left.drop)
        elif dlg.choice == "restore" and picked:
            if self._edit_unsaved() or self._page_edits_dirty():                  # 묻는 사이 이 창에서 고친 것이 있다
                left.release()
                QMessageBox.information(self, tr("저장하지 않은 편집 되살리기"),
                                        tr("이 창에 저장하지 않은 편집이 있어 되살리지 않았습니다 — 저장한 뒤 새 창을 열면 다시 묻습니다."))
                return
            self._recover_apply(left, [left.data["files"][k] for k in picked])
        else:
            left.release()
        if more:
            self.status.showMessage(tr("다른 창에서 남은 편집이 더 있습니다({n}) — 새 창을 열면 묻습니다.").format(n=more), 12000)

    def _recover_apply(self, left, recs: list) -> None:
        ctx = left.data.get("ctx") or {}
        paths = {_k(r["path"]) for r in recs}
        main = ctx.get("main") or ""
        if _k(main) not in paths if main else True:
            main = next((r["path"] for r in recs if r.get("pages")), recs[0]["path"])
            ctx = dict(ctx, page=0)

        def go():
            self._recover_guard(left, recs, lambda: self._recover_put(left, recs, main, int(ctx.get("page") or 0)))
        if not main.lower().endswith(".pdf"):
            if not self._photo_open_arg(main):
                self._recover_done(left, [Path(main).name])
                return
            QTimer.singleShot(0, lambda: self._recover_when_open(main, go))
            return
        target = ctx.get("open") or {}
        tp = str(target.get("path") or "")
        if ctx.get("photo") or getattr(self, "_photo_mode", False):
            self._set_photo_mode(False, load_last=False)
        if target.get("kind") == "folder" and os.path.isdir(tp):
            self.open_folder(Path(tp))
            go()
        elif len([p for p in ctx.get("list") or [] if os.path.exists(p)]) > 1:
            self.open_pdfs([p for p in ctx["list"] if os.path.exists(p)])
            self._recover_when_open(None, go)
        else:
            self.open_pdf(Path(main), page=int(ctx.get("page") or 0), then=go)

    def _recover_guard(self, left, recs, fn) -> None:
        """넣다가 예외가 나도 옛 자료를 잃지 않는다 — 기록하고 '되살리지 못함' 으로 끝낸다."""
        try:
            fn()
        except Exception:
            import traceback
            self._recover_log(traceback.format_exc())
            self._recover_done(left, [Path(r["path"]).name for r in recs])

    def _recover_when_open(self, path, fn, left_ms: int = 20000) -> None:
        """배경에서 데우는 열기(응답성 SOT §4.9)가 끝나면 `fn` — 기다리는 동안 창은 움직인다."""
        cur = self.main_view.current_file()
        if left_ms > 0 and (self._main_opening() or (path and (not cur or _k(cur) != _k(path)))):
            QTimer.singleShot(50, lambda: self._recover_when_open(path, fn, left_ms - 50))
            return
        fn()

    def _recover_put(self, left, recs, main: str, page: int) -> None:
        """편집 모드로 들어가 메모리에 넣고 본문을 다시 연다 — 쪽 편집·책갈피는 연 뒤에."""
        bt = self.bookmark_tree
        if not bt.is_edit_mode():
            bt.btn_edit.setChecked(True)
        if not bt.is_edit_mode():
            self._recover_done(left, [Path(r["path"]).name for r in recs])
            return
        self._edit_snap = None
        self._snapshot_edit()                        # 지금 폴더(디스크)가 [취소] 의 기준
        bad = []
        from viewer import page_meta as pm, page_crop as pc, page_rotate as pr, doc_meta as dm, form_fill as ff
        for r in recs:
            p, ok = r["path"], True
            m = r.get("meta")
            if m:
                st = self._meta_store_for(p)
                key = st._key(p) if st is not None else None
                if key is None:
                    ok = False
                else:
                    old = st._data["files"].get(key) or {}
                    st._data["files"][key] = dict(m["entry"], rotation=dict(old.get("rotation") or {}))   # 회전은 따로 남긴다
                    self._edit_files.add(str(p))
                    self._persist_meta(st)
            ln = r.get("links")
            if ln:
                hl = self._ensure_hyperlink_store()
                key = hl._rel_key(p) if hl is not None else None
                if key is None:
                    ok = False
                else:
                    self._hist_links_set(p, ln["entry"])
                    self._edit_files.add(str(p))
            ro = r.get("rotation")
            if ro:
                st = self._ensure_page_meta_store()
                key = st._key(p) if st is not None else None
                if key is not None:
                    st._file(key, create=True)["rotation"] = dict(ro["v"])
                    self._edit_files.add(str(p))
                    self._persist_meta(st)
                else:                                # 지금 폴더 밖 — 그 폴더를 열 때 돌려받는다(§4.7.16 '회전')
                    pm._ROT_MEM.setdefault(pm._base_key(ro["base"]), {})[ro["key"]] = dict(ro["v"])
            if r.get("crop"):
                pc.set_pending(p, {int(a): b for a, b in r["crop"].items()})
            for f, v in (r.get("info") or {}).items():
                dm.set_pending(p, f, v)
            if r.get("form"):
                ff.set_recovered(p, r["form"])
            pr.bump(p)
            if not ok:
                bad.append(Path(p).name)
        from viewer.history import HistoryItem
        if main.lower().endswith(".pdf"):
            self._load_main(HistoryItem(main, page, "", "bookmark"),
                            then=lambda: self._recover_guard(left, recs, lambda: self._recover_put_open(left, recs, main, bad)))
        else:
            self._refresh_all_meta_ui()
            self.main_view._load_page_strokes()
            self.main_view._load_page_images()
            self._recover_put_open(left, recs, main, bad)

    def _recover_put_open(self, left, recs, main: str, bad: list) -> None:
        self.__dict__.get("_open_pending_base", {}).pop(os.path.normcase(main), None)   # 되살린 크롭·회전도 '연 뒤 생긴 것'
        pt = self.page_thumbs
        for r in recs:
            pg = r.get("pages")
            if not pg:
                continue
            if os.path.exists(r["path"]):
                self._thumbs_show(r["path"])         # 261211-214: 본문에 열지 않은 파일의 쪽 편집은 보관분으로(그 파일을 열면 나온다)
            if getattr(pt, "_doc", None) is None or _k(pt._doc.path) != _k(r["path"]) \
                    or int(pg["count"]) != int(pt._orig_count) or not self._recover_pages(left, pt, pg):
                bad.append(Path(r["path"]).name)
        if main.lower().endswith(".pdf") and os.path.exists(main):
            self._thumbs_show(main)
        self._hist_reset()
        self._refresh_all_meta_ui()
        todo = [r for r in recs if r.get("bookmarks") is not None]
        self._recover_bookmarks(left, todo, bad, self.RECOVER_TREE_WAIT_MS)

    def _recover_pages(self, left, pt, pg) -> bool:
        """끼우기·지우기·옮기기한 쪽 목록을 되살린다. 끼운 쪽의 원본이 없어졌으면 그 쪽만 빼고 False."""
        where, ok, plan, top = {}, True, [], 0
        for old, name in (pg.get("temps") or {}).items():
            dst = pt.staged_temp_path(".pdf")
            if left.unpack_temp(name, dst):
                where[old] = dst
        for v in pg["plan"]:
            if isinstance(v, list):
                src = where.get(v[0], v[0])
                if not os.path.exists(src):
                    ok = False
                    continue
                top = max(top, int(v[2]))
                v = (src, int(v[1]), int(v[2]))
            plan.append(v)
        pt._staged_seq = max(pt._staged_seq, top)
        pt._split_alias = {(where.get(s, s), int(i)): int(p) for s, i, p in pg.get("alias") or []}
        self._hist_applying = True
        try:
            pt.restore_plan(plan)
        finally:
            self._hist_applying = False
        self._hist_pages = (str(pt._doc.path), pt.plan_values())
        self._push_nav_filter()
        return ok

    def _recover_bookmarks(self, left, todo, bad, wait_ms: int) -> None:
        """책갈피창에 그 파일 줄이 있으면 넣는다 — 폴더 목록은 조금씩 채워지므로 나타날 때까지 기다린다(상한)."""
        trees, rest = (self.bookmark_tree, self.bookmark_tree_right), []
        for r in todo:
            # 261211-225: 아래 창에만 있는 파일이면 아래 창에(그 창의 편집 모드를 켜고)
            n = next((i for i, b in enumerate(trees) if (i == 0 or not b.isHidden()) and b.has_file(r["path"])), None)
            if n is not None and not trees[n].is_edit_mode():
                trees[n].btn_edit.setChecked(True)
            if not (n is not None and trees[n].is_edit_mode() and trees[n].put_bookmarks(r["path"], r["bookmarks"])):
                rest.append(r)
        if rest and wait_ms > 0:
            QTimer.singleShot(200, lambda: self._recover_bookmarks(left, rest, bad, wait_ms - 200))
            return
        for b in trees:
            b.bm_reset_history()
        self._recover_done(left, bad + [Path(r["path"]).name for r in rest])

    def _recover_done(self, left, bad: list) -> None:
        """다 넣었으면 이 창의 자료로 다시 남긴 **뒤에** 옛 자료를 지운다(그 사이 또 죽어도 잃지 않게)."""
        self._rcv_last = None
        self._recover_tick()
        if bad:
            left.release()
            QMessageBox.warning(self, tr("저장하지 않은 편집 되살리기"),
                                tr("되살리지 못한 편집이 있습니다 — 남겨 두고 다음에 켤 때 다시 묻습니다.\n\n{names}")
                                .format(names="\n".join(dict.fromkeys(bad))))
            return
        line = self._rcv_line

        def _drop():
            if line.session.has_state:               # 이 창이 이어서 남긴 것이 디스크에 있다
                left.drop()
            else:
                left.release()
        line.job(_drop)
        self.status.showMessage(tr("저장하지 않은 편집을 되살렸습니다 — [저장] 을 눌러야 원본에 들어갑니다."), 12000)
