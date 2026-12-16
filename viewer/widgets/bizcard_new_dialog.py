# -*- coding: utf-8 -*-
"""새 명단 입력 창 (명함찾기 SOT §5.24.1 '새 명단 입력', 261120-15 — 이름 261129-4).

명함찾기 ≡ 메뉴 [새 명단 입력]·명함 OCR 관리 위 줄 [새 명단 입력] 이 같이 쓴다.
칸(세부 칸과 같은 것) + 명함 그림 앞·뒷면 + 인물 사진 여러 장 → [저장] 이면 배경에서 `people.add_new_card`.
앞면 그림이 없으면 그림 없는 명함(`contact:`), 있으면 명함 OCR 관리 [적용]과 같은 길(정리본 `성명_회사명`).
"""
from __future__ import annotations

import os

from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit, QPlainTextEdit, QLabel,
                             QPushButton, QListWidget, QFileDialog, QMessageBox, QGroupBox)

from viewer.i18n import tr
from viewer.modal_util import run_menu
from viewer.bizcard import people as P
from viewer.bizcard import phone as PH
from viewer.bizcard import recognize as R

_KEEP = []


class NewCardWorker(QObject):
    """저장(배경) — 그림 쓰기·인물 사진 JPG 가 메인을 세우지 않게(응답성 SOT). done(새 id, 사진 실패 수, 오류 글)."""
    done = pyqtSignal(int, int, str)
    finished = pyqtSignal()

    def __init__(self, db, fields, folder, front, back, photos):
        super().__init__()
        self._a = (db, fields, folder, front, back, list(photos))

    def run(self):
        db, fields, folder, front, back, photos = self._a
        from viewer.bizcard.store import BizcardStore
        st = None
        try:
            st = BizcardStore(db)
            nid, bad = P.add_new_card(st, fields, folder, front, back, photos)
            self.done.emit(int(nid), int(bad), "")
        except Exception as e:                       # 오류 글에 명함 값을 싣지 않는다(§2.1 의 3)
            self.done.emit(0, 0, type(e).__name__)
        finally:
            if st is not None:
                st.close()
            self.finished.emit()


READ_DIR_KEY = "photo_in_dir"          # 명함 DB meta — [명함 사진으로 입력] 에서 마지막으로 고른 폴더(다음엔 거기서 열림, 261129-4)
READ_SIGS_KEY = "photo_in_sigs"        # 명함 DB meta — [명함 사진으로 입력] 으로 들인 사진·PDF 의 내용 지문(SHA-1, 261129-4)
READ_EXTS = tuple(R.IMG_EXTS) + (".heic", ".heif", ".pdf")   # 명함 사진으로 입력 — 명함 OCR 관리가 읽는 것(그림·HEIC·PDF, importer.IMG_IN, 261129-6)


def file_sig(path) -> str:
    """내용 지문(SHA-1) — 이름·자리가 달라도 같은 사진이면 같다. 읽지 못하면 ''."""
    import hashlib
    h = hashlib.sha1()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return ""
    return h.hexdigest()


def folder_lists(folder) -> tuple:
    """폴더의 명함 사진·PDF(READ_EXTS) — (바로 안의 것, 하위 폴더까지의 것), 이름 차례. **한 번** 훑는다 — 배경에서만(261201-19)."""
    top, allf = [], []
    for i, (root, dirs, files) in enumerate(os.walk(folder)):
        dirs.sort()
        got = [os.path.join(root, n) for n in sorted(files) if os.path.splitext(n)[1].lower() in READ_EXTS]
        if i == 0:
            top = list(got)
        allf += got
    return top, allf


class FolderFilesWorker(QObject):
    """[폴더째 입력] — 고른 폴더를 배경에서 한 번 훑는다(261201-19, 응답성 SOT §6 — 종전 메인에서 세 번). done(바로 안, 하위까지)."""
    done = pyqtSignal(list, list)
    finished = pyqtSignal()

    def __init__(self, folder):
        super().__init__()
        self._folder = folder

    def run(self):
        top, allf = [], []
        try:
            top, allf = folder_lists(self._folder)
        except Exception:
            pass
        finally:
            self.done.emit(top, allf)
            self.finished.emit()


def registered_keys(db) -> set:
    """명함 DB 에 등록된 원천 — `cards.src_key`·`src_pdf`(normcase 절대 경로). 새 명함 추가의 '이미 읽은 명함'(D39, 261207-36)."""
    if not db:
        return set()
    from viewer.bizcard.store import BizcardStore, _key
    st = BizcardStore(db, ui=True)
    try:
        return {_key(v) for r in st.con.execute("SELECT src_key, src_pdf FROM cards").fetchall() for v in (r[0], r[1]) if v}
    finally:
        st.close()


def read_state(folder, extra=(), registered=()) -> tuple:
    """새 명함 추가(명함 SOT §5.36 '1 입력', D39, 261207-36) — (뺄 지문, {미등록 복사본 지문: 경로}).
    뺄 것 = 명함 폴더 맨 위·`pdf` 하위 원천 가운데 등록된 명함(`registered`)의 파일 + 앞서 들인 지문(meta) − 미등록 복사본의 지문.
    미등록 복사본(등록 전에 그만두어 남은 것)은 다시 고르면 새로 복사하지 않고 그 자리를 쓴다."""
    from viewer.bizcard.importer import scan_folder
    from viewer.bizcard.store import _key
    reg = set(registered or ())
    seen, free = set(), {}
    for it in scan_folder(folder) if folder and os.path.isdir(folder) else []:
        done = _key(it.key) in reg or bool(it.pdf and _key(it.pdf) in reg)
        for p in (it.front, it.back, it.pdf):
            if p and os.path.splitext(p)[1].lower() in READ_EXTS:
                s = file_sig(p)
                if not s:
                    continue
                if done:
                    seen.add(s)
                else:
                    free.setdefault(s, p)
    seen |= set(extra or ())
    seen -= set(free)
    return seen, free


def known_sigs(folder, extra=()) -> set:
    """이미 읽은 명함의 지문 — 명함 폴더 맨 위·`pdf` 하위의 원천(명함 OCR 관리가 읽는 자리) + 앞서 들인 지문(meta).
    새 명단 입력 창의 [명함 사진으로 입력] 길. 새 명함 추가 단계 창은 등록된 것만(`read_state`, 261207-36)."""
    from viewer.bizcard.importer import PDF_DIR
    seen = set(extra or ())
    for d in (folder, os.path.join(folder, PDF_DIR)):
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p) and os.path.splitext(n)[1].lower() in READ_EXTS:
                s = file_sig(p)
                if s:
                    seen.add(s)
    return seen


def read_sigs(db) -> list:
    """meta `photo_in_sigs` — 앞서 들인 사진·PDF 의 지문([명함 사진으로 입력]·새 명함 추가 함께, 명함 SOT §5.33·§5.36)."""
    if not db:
        return []
    from viewer.bizcard.store import BizcardStore
    st = BizcardStore(db, ui=True)
    try:
        return list(st.meta_get(READ_SIGS_KEY, []) or [])
    finally:
        st.close()


def remember_read_sigs(db, sigs) -> None:
    """들인 지문을 적어 둔다 — 정리본으로 옮겨진 뒤에도 다시 들이지 않게."""
    if not sigs or not db:
        return
    from viewer.bizcard.store import BizcardStore
    st = BizcardStore(db, ui=True)
    try:
        st.meta_set(READ_SIGS_KEY, list(dict.fromkeys(list(st.meta_get(READ_SIGS_KEY, []) or []) + list(sigs))))
    finally:
        st.close()


def read_start_dir(db) -> str:
    """고르기 창이 열릴 폴더 — 지난번에 고른 폴더(명함 DB meta), 없어졌거나 없으면 ''(기본 위치, 261129-4).
    새 명단 입력·새 명함 추가 단계 창 1단계(명함 SOT §5.36)가 같이 쓴다."""
    if not db:
        return ""
    from viewer.bizcard.store import BizcardStore
    st = BizcardStore(db, ui=True)
    try:
        d = str(st.meta_get(READ_DIR_KEY, "") or "")
    finally:
        st.close()
    return d if d and os.path.isdir(d) else ""


def remember_dir(db, d: str) -> None:
    if not db or not d:
        return
    from viewer.bizcard.store import BizcardStore
    st = BizcardStore(db, ui=True)
    try:
        st.meta_set(READ_DIR_KEY, os.path.abspath(d))
    finally:
        st.close()


def copied_notes(parent, out, bad, skipped=0, heif_bad=0) -> bool:
    """`CopyWorker` 결과 알림(장 수만 — §2.1 의 3). 반환 = 읽을 사진이 있음."""
    title = tr("명함 사진으로 입력")
    if bad:
        QMessageBox.warning(parent, title, tr("사진 {n}장을 명함 폴더에 복사하지 못했습니다.").format(n=bad))
    if heif_bad:                                           # '사진 없음' 대신 까닭(261129-6)
        QMessageBox.warning(parent, title, tr("HEIC 사진 {n}장은 이 PC 에서 열 수 없어 넣지 못했습니다(HEIC 해독기 없음).").format(n=heif_bad))
    if not out:
        if skipped:
            QMessageBox.information(parent, title, tr("모두 이미 읽은 명함입니다({n}장) — 새로 넣을 것이 없습니다.").format(n=skipped))
        return False
    if skipped:
        QMessageBox.information(parent, title, tr("{m}장을 넣습니다 — 이미 읽은 명함 {n}장은 뺐습니다.").format(m=len(out), n=skipped))
    return True


class CopyWorker(QObject):
    """[명함 사진으로 입력](261120-31, 261129-4) — 고른 사진·PDF 를 명함 폴더 맨 위에 복사(배경, 원본 그대로, 같은 이름이면 ' (2)').
    이미 읽은 것(내용 지문이 명함 폴더 원천·앞서 들인 지문과 같음, 고른 것끼리 겹침)은 뺀다.
    registered(새 명함 추가 단계 창, 261207-36) = 등록된 원천 — 주면 등록까지 마친 것만 빼고(`read_state`), 남은 미등록 복사본은 그 자리를 쓴다.
    HEIC 는 복사하며 JPG 로 바꾼다(방향 반영 — `people.save_person_photo`, 261129-6) — 이 PC 에 해독기가 없으면 넣지 않고 센다.
    done(복사한 경로들, 실패 수, 뺀 수, 새로 들인 지문들, HEIC 를 열 수 없어 못 넣은 수).
    `pairs` = [(복사한 경로, 지문)] — 단계 창이 [적용] 때 등록된 원천의 지문만 적게(261207-39, D39)."""
    done = pyqtSignal(list, int, int, list, int)
    finished = pyqtSignal()

    def __init__(self, files, folder, seen=(), registered=None):
        super().__init__()
        self._files, self._folder, self._seen = list(files), folder, list(seen or ())
        self._reg = None if registered is None else set(registered)
        self.pairs = []

    def run(self):
        import shutil
        from pathlib import Path
        from viewer.bizcard.apply import unique_path
        from viewer import photo_io
        out, bad, skipped, sigs, heif_bad = [], 0, 0, [], 0
        try:
            free = {}
            if self._reg is None:
                seen = known_sigs(self._folder, self._seen)
            else:
                seen, free = read_state(self._folder, self._seen, self._reg)
            for f in self._files:
                try:
                    s = file_sig(f)
                    if s and s in seen:
                        skipped += 1
                        continue
                    if s and s in free:                        # 등록 전에 그만두어 남은 복사본 — 새로 복사하지 않고 다시 쓴다(D39)
                        out.append(free.pop(s))
                        seen.add(s)
                        sigs.append(s)
                        self.pairs.append((out[-1], s))
                        continue
                    if photo_io.is_heif(f):                    # 아이폰 HEIC(.JPG 이름이어도) — JPG 로 바꿔 넣는다
                        if not photo_io.heif_ready():
                            heif_bad += 1
                            continue
                        from viewer.bizcard.people import save_person_photo
                        dst = unique_path(Path(self._folder), os.path.splitext(os.path.basename(f))[0] + ".jpg", set())
                        save_person_photo(f, str(dst))
                    else:
                        dst = unique_path(Path(self._folder), os.path.basename(f), set())
                        shutil.copy2(f, str(dst))
                    out.append(str(dst))
                    if s:
                        seen.add(s)
                        sigs.append(s)
                        self.pairs.append((str(dst), s))
                except Exception:                    # 경로·명함 값은 싣지 않는다(§2.1 의 3)
                    bad += 1
            self.done.emit(out, bad, skipped, sigs, heif_bad)
        finally:
            self.finished.emit()


def fields_from(texts: dict, memo: str) -> dict:
    """칸 글 → 명함 값(세부 칸 [저장]과 같은 꼴 — 번호 꼴 §5.11, 한글 이름 다듬기, 회사 법인 꼴 뗌)."""
    g = {k: (texts.get(k) or "").strip() for k in ("name", "company", "dept", "title", "cell", "work", "fax",
                                                   "email", "address", "url")}
    for k in ("cell", "work", "fax"):
        g[k] = PH.normalize(g[k])
    name = g["name"]
    if R._HANGUL.search(name) and not R._LATIN.search(name):
        name = R.clean_name_ko(name)
    return {"name": name, "company": R.strip_corp(g["company"]), "dept": g["dept"], "title": g["title"],
            "address": g["address"], "phones": [(k, g[k]) for k in ("cell", "work", "fax") if g[k]],
            "emails": [g["email"]] if g["email"] else [], "urls": [g["url"]] if g["url"] else [],
            "memo": memo or ""}


class NewCardDialog(QDialog):
    """새 명단 입력. folder = 명함 폴더(없으면 그림·인물 사진 고르기 꺼짐). 저장되면 new_id·dupes(같은 사람일 수 있는 id)."""

    def __init__(self, parent=None, db=None, folder: str = "", photo_in: bool = True):
        """photo_in = [명함 사진으로 입력] 단추 — 새 명함 추가 단계 창 1단계 [직접 입력]이 열 때는 없음(그 단계가 사진 입력, 261207-30)."""
        super().__init__(parent)
        from viewer.widgets.bizcard_find_dialog import FIELDS, MEMO_LABEL, PHONE_KEYS, IMG_FILTER
        PH.reload()
        self._db, self._folder = db, folder or ""
        self._img_filter = tr("그림") + " (%s)" % IMG_FILTER
        self._read_filter = tr("명함 사진·PDF") + " (%s)" % " ".join("*" + e for e in READ_EXTS)   # 명함 OCR 관리가 읽는 것
        self.new_id, self.dupes, self.photo_bad, self.busy = 0, [], 0, False
        self.read_files = []                           # [명함 사진으로 입력] 으로 명함 폴더에 복사한 사진(부르는 쪽이 명함 OCR 관리로 넘긴다)
        self.front_img, self.back_img = "", ""
        self.setWindowTitle(tr("새 명단 입력"))
        self.resize(520, 720)
        v = QVBoxLayout(self)
        form = QFormLayout()
        self.eds = {}
        for k, label in FIELDS:
            ed = QLineEdit()
            if k in PHONE_KEYS:
                PH.attach(ed)
            if k in ("name", "cell"):                   # 세부 칸과 같게 굵게(§5.24.1 '이름 굵게')
                f = ed.font()
                f.setBold(True)
                ed.setFont(f)
            form.addRow(tr(label), ed)
            self.eds[k] = ed
        self.ed_memo = QPlainTextEdit()
        self.ed_memo.setFixedHeight(80)
        form.addRow(tr(MEMO_LABEL), self.ed_memo)
        v.addLayout(form)

        has_folder = bool(self._folder)
        gb = QGroupBox(tr("명함 그림"))
        gl = QFormLayout(gb)
        self.lbl_front, self.lbl_back = QLabel(tr("없음")), QLabel(tr("없음"))
        for side, lbl in (("front", self.lbl_front), ("back", self.lbl_back)):
            row = QHBoxLayout()
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(lbl, 1)
            b_pick = QPushButton(tr("고르기"))
            b_pick.clicked.connect(lambda _c=False, s=side: self.pick_side(s))
            b_pick.setEnabled(has_folder)
            b_clear = QPushButton(tr("빼기"))
            b_clear.clicked.connect(lambda _c=False, s=side: self.set_side(s, ""))
            row.addWidget(b_pick)
            row.addWidget(b_clear)
            setattr(self, "btn_%s" % side, b_pick)
            gl.addRow(tr("앞면") if side == "front" else tr("뒷면"), row)
        v.addWidget(gb)

        gp = QGroupBox(tr("인물 사진"))
        pl = QVBoxLayout(gp)
        self.lst_photos = QListWidget()
        self.lst_photos.setFixedHeight(80)
        pl.addWidget(self.lst_photos)
        prow = QHBoxLayout()
        self.btn_photo_add = QPushButton(tr("사진 추가"))
        self.btn_photo_add.clicked.connect(lambda _c=False: self.pick_photos())
        self.btn_photo_add.setEnabled(has_folder)
        b_del = QPushButton(tr("빼기"))
        b_del.clicked.connect(lambda _c=False: self.remove_photo())
        prow.addWidget(self.btn_photo_add)
        prow.addWidget(b_del)
        prow.addStretch(1)
        pl.addLayout(prow)
        v.addWidget(gp)
        if not has_folder:
            note = QLabel(tr("명함 폴더가 정해지지 않아 명함 그림·인물 사진은 넣을 수 없습니다(환경설정에서 정함)."))
            note.setWordWrap(True)
            v.addWidget(note)

        brow = QHBoxLayout()
        # 261120-31(§5.24.1 '명함 사진으로 입력'): 명함 사진 여러 장·다중 명함 사진·폴더째 → 명함 폴더에 복사 → 명함 OCR 관리 확인 표에서 확인
        self.btn_read = QPushButton(tr("명함 사진으로 입력"))
        self.btn_read.setToolTip(tr("명함 사진·PDF 여러 장(한 사진에 여러 장도)이나 폴더째를 명함 폴더에 복사하고, 명함 OCR 관리에서 읽어 확인합니다"
                                    "(원본은 그대로, 이미 읽은 명함은 뺌)"))
        self.btn_read.clicked.connect(lambda _c=False: self._read_menu())   # 파일 고르기·폴더째(261129-4)
        self.btn_read.setEnabled(has_folder)
        self.btn_read.setVisible(bool(photo_in))
        brow.addWidget(self.btn_read)
        brow.addStretch(1)
        self.btn_save = QPushButton(tr("저장"))
        self.btn_save.clicked.connect(lambda _c=False: self.save())
        b_cancel = QPushButton(tr("취소"))
        b_cancel.clicked.connect(self.reject)
        for b in (self.btn_read, self.btn_save, b_cancel):
            b.setAutoDefault(False)
            b.setDefault(False)
            brow.addWidget(b)
        v.addLayout(brow)

    # ── 그림 ──
    def pick_side(self, side):
        f, _ = QFileDialog.getOpenFileName(self, tr("명함 그림"), "", self._img_filter)
        if f:
            self.set_side(side, f)

    def set_side(self, side, path):
        setattr(self, "%s_img" % side, path or "")
        (self.lbl_front if side == "front" else self.lbl_back).setText(os.path.basename(path) if path else tr("없음"))

    def pick_photos(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr("인물 사진"), "", self._img_filter)
        self.add_photos(files)

    def add_photos(self, files):
        from PyQt6.QtWidgets import QListWidgetItem
        have = set(self.photos())
        for f in files or []:
            if f and f not in have:
                it = QListWidgetItem(os.path.basename(f))   # 이름만 보이고 전체 경로는 마우스를 올리면
                it.setData(Qt.ItemDataRole.UserRole, f)
                it.setToolTip(f)
                self.lst_photos.addItem(it)
                have.add(f)

    def remove_photo(self):
        for it in self.lst_photos.selectedItems() or ([self.lst_photos.item(self.lst_photos.count() - 1)]
                                                      if self.lst_photos.count() else []):
            self.lst_photos.takeItem(self.lst_photos.row(it))

    def photos(self) -> list:
        return [self.lst_photos.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lst_photos.count())]

    # ── 명함 사진으로 입력(261120-31, 이름·폴더째 261129-4) ──
    def _read_menu(self):
        """[명함 사진으로 입력] — 고르기 둘: 사진·PDF 파일 · 폴더째(이미 읽은 것은 빼고)."""
        from PyQt6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction(tr("사진·PDF 파일 고르기"), self.pick_read)
        m.addAction(tr("폴더째 입력"), self.pick_read_folder)
        run_menu(m, self.btn_read.mapToGlobal(self.btn_read.rect().bottomLeft()))

    def pick_read(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr("명함 사진으로 입력"), self.read_start_dir(), self._read_filter)
        if files:
            self._remember_dir(os.path.dirname(files[0]))
        return self.read_photos(files)

    def pick_read_folder(self, folder: str = "", sub=None):
        """폴더째 — 그 폴더의 명함 사진·PDF 를 모두. 하위 폴더에도 있으면 넣을지 그때마다 묻는다(사용자 결정 261129). sub 를 주면 묻지 않음(검사).
        폴더 훑기는 배경에서 한 번(`FolderFilesWorker`, 261201-19 — 응답성 SOT §6) — 목록이 오면 `_folder_listed` 가 묻고 복사를 시작한다."""
        if self.busy:
            return False
        folder = folder or QFileDialog.getExistingDirectory(self, tr("명함 사진으로 입력 — 폴더"), self.read_start_dir())
        if not folder:
            return False
        self._remember_dir(folder)
        from viewer.workers import run_in_thread
        self.busy = True
        for b in (self.btn_read, self.btn_save):
            b.setEnabled(False)
        self._folder_sub = sub
        w = FolderFilesWorker(folder)
        w.done.connect(self._folder_listed)
        keep = getattr(self.parent(), "_thread_keep", None) if self.parent() is not None else None
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)
        return True

    def _folder_listed(self, top, allf):
        """폴더째 — 배경이 훑은 목록(바로 안, 하위까지)이 왔다: 하위 물음 → 복사(`read_photos`) 또는 '없습니다'(261201-19)."""
        self.busy = False
        for b in (self.btn_read, self.btn_save):
            b.setEnabled(True)
        sub = self.__dict__.get("_folder_sub")
        if sub is None:
            deeper = len(allf) - len(top)
            sub = deeper > 0 and QMessageBox.question(
                self, tr("명함 사진으로 입력"), tr("하위 폴더에도 명함 사진·PDF {n}개가 있습니다 — 함께 넣을까요?").format(n=deeper)) \
                == QMessageBox.StandardButton.Yes
        files = list(allf) if sub else list(top)
        if not files:
            QMessageBox.information(self, tr("명함 사진으로 입력"), tr("그 폴더에 명함 사진·PDF 가 없습니다."))
            return False
        return self.read_photos(files, listed=True)

    def read_photos(self, files, listed=False) -> bool:
        """사진·PDF 를 명함 폴더에 복사(배경 — 이미 읽은 것은 내용 지문으로 뺌)한 뒤 창을 닫는다 — 부르는 쪽이 `read_files` 를 명함 OCR 관리로 넘긴다."""
        files = [f for f in files or [] if f and (listed or os.path.isfile(f))]   # 폴더째(listed)는 배경이 훑은 파일 — 메인에서 하나씩 다시 묻지 않는다(261201-19)
        if not files or self.busy or not self._folder:
            return False
        typed = any(ed.text().strip() for ed in self.eds.values()) or self.ed_memo.toPlainText().strip()
        if typed and QMessageBox.question(self, tr("명함 사진으로 입력"),
                                          tr("입력한 칸은 저장하지 않습니다 — 사진을 명함 OCR 관리에서 읽을까요?")) \
                != QMessageBox.StandardButton.Yes:
            return False
        from viewer.workers import run_in_thread
        self.busy = True
        for b in (self.btn_read, self.btn_save):
            b.setEnabled(False)
        w = CopyWorker(files, self._folder, self._read_sigs())
        w.done.connect(self._copied)
        keep = getattr(self.parent(), "_thread_keep", None) if self.parent() is not None else None
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)
        return True

    def read_start_dir(self) -> str:
        return read_start_dir(self._db)

    def _remember_dir(self, d: str) -> None:
        remember_dir(self._db, d)

    def _read_sigs(self) -> list:
        return read_sigs(self._db)

    def _copied(self, out, bad, skipped=0, sigs=(), heif_bad=0):
        self.busy = False
        self.read_skipped = skipped
        self.read_heif_bad = heif_bad
        for b in (self.btn_read, self.btn_save):
            b.setEnabled(True)
        remember_read_sigs(self._db, sigs)                     # 새 명함 추가(명함 SOT §5.33·§5.36)와 한 함수
        if not copied_notes(self, out, bad, skipped, heif_bad):
            return
        self.read_files = list(out)
        self.accept()

    # ── 저장 ──
    def fields(self) -> dict:
        return fields_from({k: ed.text() for k, ed in self.eds.items()}, self.ed_memo.toPlainText())

    def save(self) -> bool:
        if self.busy:
            return False
        f = self.fields()
        if not f["name"]:
            QMessageBox.information(self, tr("새 명단 입력"), tr("이름을 넣으세요."))
            return False
        if self.back_img and not self.front_img:
            QMessageBox.information(self, tr("새 명단 입력"), tr("뒷면만 넣을 수는 없습니다 — 앞면 그림을 고르세요."))
            return False
        from viewer.workers import run_in_thread
        self.busy = True
        self.btn_save.setEnabled(False)
        w = NewCardWorker(self._db, f, self._folder, self.front_img, self.back_img, self.photos())
        w.done.connect(self._saved)
        keep = getattr(self.parent(), "_thread_keep", None) if self.parent() is not None else None
        run_in_thread(w, keep if isinstance(keep, list) else _KEEP)
        return True

    def _saved(self, nid, bad, err):
        self.busy = False
        self.btn_save.setEnabled(True)
        if not nid:
            QMessageBox.warning(self, tr("새 명단 입력"), tr("명함을 넣지 못했습니다({err}).").format(err=err))
            return
        from viewer.bizcard.store import BizcardStore
        st = BizcardStore(self._db, ui=True)
        try:
            self.dupes = P.same_person_ids(st, nid)
        finally:
            st.close()
        self.new_id, self.photo_bad = nid, bad
        if bad:
            QMessageBox.warning(self, tr("새 명단 입력"), tr("인물 사진 {n}개를 넣지 못했습니다.").format(n=bad))
        self.accept()
