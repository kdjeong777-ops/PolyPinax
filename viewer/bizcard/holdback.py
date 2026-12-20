# -*- coding: utf-8 -*-
"""'병합 보관' 에 남은 명단 (명함찾기 SOT §5.24.8 '보관에 남은 명단', 261211-235) — Qt 없음.

261211-234 전에는 병합이 도중에 실패하면 사진만 `병합 보관` 으로 옮겨지고 명단은 지워지지 않았다. 살아 있는 명단의 그림이 그 폴더에
있으면(앱이 경로를 따라 고침) 또는 명단은 옛 자리를 가리키는데 같은 이름의 그림이 그 폴더에 있으면 '남은 명단' 이다.
찾고(`find`) 돌아갈 자리를 정하고 DB 를 고치기만(`apply`) 한다 — 파일은 창이 앱 이름 바꾸기 한 길로, 사람이 고른 것만.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from viewer import dbutil
from viewer.bizcard import recognize as R

COLS = ("front", "back", "src_key", "src_pdf")
_NUM = re.compile(r"( \(\d+\))+$")                     # 보관할 때 겹치면 ` (2) (2)` 까지 붙는다


def _nk(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _base(name: str) -> str:
    """보관할 때 겹쳐 붙은 ` (2)` 를 뗀 이름."""
    stem, ext = os.path.splitext(name)
    return _NUM.sub("", stem) + ext


def _names(d, memo) -> dict:
    """{소문자 이름: 실제 이름} — 폴더마다 한 번. memo["skip"] = 다른 명단의 것이라 빼는 파일들."""
    k = _nk(d)
    if k not in memo:
        try:
            skip = memo.get("skip") or ()
            memo[k] = {n.lower(): n for n in os.listdir(d) if not skip or _nk(os.path.join(str(d), n)) not in skip}
        except OSError:
            memo[k] = {}
    return memo[k]


def _hold_of(row, memo):
    """(보관 폴더, 경로가 이미 보관을 가리키나) — 남은 명단이 아니면 None."""
    from viewer.bizcard.people import HOLD_DIR, hold_dir
    from viewer.bizcard.vcard import CONTACT_PREFIX
    for c in COLS[:3]:
        v = row[c] or ""
        if v and not v.startswith(CONTACT_PREFIX) and Path(v).parent.name == HOLD_DIR:
            return Path(v).parent, True
    f = row["front"] or ""
    if not f or f.startswith(CONTACT_PREFIX):
        return None
    hd = hold_dir(f)
    if os.path.basename(f).lower() in _names(hd, memo) and not os.path.exists(f):
        return hd, False
    return None


def _rows(store) -> list:
    return store.con.execute("SELECT id, name, company, front, back, src_key, src_pdf FROM cards ORDER BY id").fetchall()


def count(store, skip=()) -> int:
    """남은 명단 수(단추를 보일지) — 경로와 보관 폴더 이름만 본다. 사진이 하나도 없는 명단은 세지 않는다. skip 은 `find` 와 같다."""
    memo, n = {"skip": {_nk(p) for p in skip}}, 0
    for r in _rows(store):
        h = _hold_of(r, memo)
        if h and any(os.path.basename(r[c] or "").lower() in _names(h[0], memo) for c in COLS[:3] if r[c]):
            n += 1
    return n


def _before(bak) -> dict:
    """병합 전 백업의 {id: 명함 경로} — 원본이 어느 폴더였는지 정확히 안다. 없거나 못 읽으면 {}."""
    if not bak or not os.path.exists(bak):
        return {}
    try:
        con = dbutil.connect(str(bak))
        try:
            return {r["id"]: dict(r) for r in con.execute("SELECT id, front, back, src_key, src_pdf FROM cards")}
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return {}


def find(store, bak=None, skip=()) -> list:
    """[{id, name, company, files: [(지금, 돌아갈 자리)], cols: {칸: 돌아갈 자리}, folder, unsure}] — 배경에서 부른다(폴더를 훑음).
    돌아갈 자리 = 병합 전 백업에 적힌 자리, 없으면 정리본은 `정리`·인물 사진은 `인물`·원본은 명함 폴더. 이미 있는 이름은 덮지 않고 ` (2)`.
    skip = 마지막 병합이 뺀 명단의 사진들 — 이름이 같아도 이 명단의 것이 아니다(261211-247, 엉뚱한 사람에게 가지 않게).
    unsure = 같은 이름의 명단이 둘 이상 남아 누구의 인물 사진인지 모름(그 사진은 두고 나머지만)."""
    from viewer.bizcard.importer import OUT_DIR, PDF_DIR, scan_folder
    from viewer.bizcard.people import HOLD_DIR, people_dir
    rows, memo = _rows(store), {"skip": {_nk(p) for p in skip}}
    claimed = {_nk(r[c]) for r in rows for c in COLS if r[c]}
    taken = set(claimed)
    strays = [(r, (Path(os.path.realpath(h[0])), h[1])) for r in rows for h in [_hold_of(r, memo)] if h]      # 명함 DB 경로는 소문자 — 실제 폴더 이름으로
    stems = {}
    for r, (hd, _in) in strays:
        k = (_nk(hd), os.path.splitext(_base(os.path.basename(r["front"] or "")))[0].lower())
        stems[k] = stems.get(k, 0) + 1
    was, scans, out = _before(bak), {}, []

    def place(d, name) -> str:
        stem, ext = os.path.splitext(name)
        p, k = Path(d) / name, 2
        while _nk(p) in taken or p.exists():
            p, k = Path(d) / ("%s (%d)%s" % (stem, k, ext)), k + 1
        taken.add(_nk(p))
        return str(p)

    for r, (hd, inside) in strays:
        root, names, b4 = hd.parent, _names(hd, memo), was.get(r["id"]) or {}
        files, cols, seen = [], {}, set()

        def add(now, to, col=None):
            files.append((now, to))
            seen.add(_nk(now))
            if col:
                cols[col] = to

        def home(col, real, default):
            """병합 전 백업의 자리(이름이 같을 때만) → 없으면 기본 폴더."""
            old = b4.get(col) or ""
            if old and Path(old).parent.name != HOLD_DIR and os.path.basename(old).lower() in (real.lower(), _base(real).lower()):
                d = Path(old).parent
                n = real if os.path.basename(old).lower() == real.lower() else _base(real)
                return place(os.path.realpath(d) if d.is_dir() else d, n)
            return place(default, _base(real))

        for col in COLS:
            v = r[col] or ""
            real = names.get(os.path.basename(v).lower()) if v else None
            if not real:
                continue
            now = str(hd / real)
            if _nk(now) in seen:                                  # 원천이 PDF 면 src_key 와 src_pdf 가 같은 파일
                cols[col] = next(t for n, t in files if _nk(n) == _nk(now))
            elif Path(v).parent.name == HOLD_DIR:
                default = root / OUT_DIR if col in COLS[:2] else root / PDF_DIR if real.lower().endswith(".pdf") and (root / PDF_DIR).is_dir() else root
                add(now, home(col, real, default), col)
            elif not inside and not os.path.exists(v):            # 명단은 옛 자리 그대로 — 사진만 돌아가면 된다
                d = Path(v).parent
                add(now, str(Path(os.path.realpath(d) if d.is_dir() else d) / real))
        if not files:
            continue
        key = next((n for n, _t in files if os.path.basename(n).lower() == os.path.basename(r["src_key"] or "").lower()), "")
        if key:                                                   # 원본의 뒷면·PDF — 명단에 칸이 없다
            if str(hd) not in scans:
                scans[str(hd)] = scan_folder(hd)
            src_to = Path(next(t for n, t in files if n == key)).parent
            for it in scans[str(hd)]:
                if _nk(it.key) == _nk(key):
                    for p in (it.front, it.back, it.pdf):
                        if p and _nk(p) not in seen and _nk(p) not in claimed:
                            add(p, place(src_to, _base(os.path.basename(p))))
        front_to = cols.get("front") or (r["front"] if not inside else "")
        stem = os.path.splitext(_base(os.path.basename(r["front"] or "")))[0]
        unsure = False
        if front_to:
            pat = re.compile(r"^%s((?: \(\d+\))*)$" % re.escape(stem), re.I)
            mine = []
            for n in names.values():
                s, ext = os.path.splitext(n)
                m = pat.match(s)
                p = str(hd / n)
                if m and ext.lower() in R.IMG_EXTS and _nk(p) not in seen and _nk(p) not in claimed:
                    mine.append(([int(x) for x in re.findall(r"\d+", m.group(1))], p))
            if mine and stems[(_nk(hd), stem.lower())] > 1:
                unsure = True
            else:
                pd = people_dir(front_to)
                for _k, p in sorted(mine):
                    own, fst = _base(os.path.basename(p)), os.path.splitext(os.path.basename(front_to))[0]
                    same = os.path.splitext(own)[0].lower() == fst.lower()      # 명함 DB 경로는 소문자 — 이름이 같으면 사진의 대소문자로
                    add(p, place(pd, own if same else fst + os.path.splitext(p)[1]))
        out.append({"id": r["id"], "name": r["name"] or "", "company": r["company"] or "", "files": files, "cols": cols,
                    "folder": str(root), "unsure": unsure})
    return out


def apply(store, picked) -> None:
    """파일을 옮긴 명단의 경로를 명함 DB 에 — picked = `find` 의 원소들(실제로 옮긴 것만). 커밋은 부르는 쪽(`people.move_db`)."""
    from viewer.bizcard.relocate import relocate_db
    with dbutil.write_tx(store.con):
        for e in picked:
            for now, to in e["files"]:
                relocate_db(store, now, to)                       # 인식 기록·학습 표본의 열쇠도


def apply_backup(bak, picked) -> None:
    """[병합 되돌리기] 백업에도 같은 자리를 — 나중에 앞 병합을 되돌려도 이 명단이 옛 보관 자리를 가리키지 않게."""
    if not os.path.exists(bak):
        return
    con = dbutil.connect(str(bak))
    try:
        with dbutil.write_tx(con):
            for e in picked:
                for col, to in e["cols"].items():
                    con.execute("UPDATE cards SET %s=? WHERE id=?" % col, (to if col == "src_pdf" else _nk(to), e["id"]))
    finally:
        con.close()
