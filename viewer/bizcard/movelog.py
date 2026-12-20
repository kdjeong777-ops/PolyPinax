# -*- coding: utf-8 -*-
"""파일을 옮기고 명함 DB 를 고치는 일의 기록 (명함찾기 SOT §5.24.8 '되돌리기', 261211-234) — Qt 없음.

파일 이름은 DB 처럼 한꺼번에 확정되지 않는다 — 옮기는 도중이나 DB 쓰기 앞뒤로 앱이 꺼지거나 쓰기가 실패하면 사진만 옮겨진 채 남았다.
그래서 **옮기기 전에** 한 줄씩 적고(`note`), DB 쓰기는 `people.move_db` 가 표식(token)과 함께 한 거래로 확정한다.
표식이 DB 에 있으면 끝난 일, 없으면 멈춘 일 — 멈춘 일은 파일만 제자리로 돌리면 된다(명단은 바뀌지 않았다).
되돌리기도 한 건씩 적는다(`.back`, 261211-247) — 인물 사진 차례처럼 이름이 서로 바뀐 일은 옮긴 모습과 되돌린 모습의 파일 이름이 같아,
디스크만 봐서는 어디까지 되돌렸는지 알 수 없다.
기록에는 판(`VERSION`)을 적는다(릴리스 SOT §2.4, 261211-247) — 이 앱이 아는 것보다 큰 판이면 읽지도 고치지도 지우지도 않는다(`newer`). 판이 없는 것은 그 전 앱의
기록이라 그대로 읽는다.
기록은 이 PC 의 도구 자료 폴더에만(D4) — 파일 이름이 들어 있어 로그·신고에 싣지 않는다.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

VERSION = 1                                               # 기록의 판 — 꼴을 바꾸면 올린다. `.part`·`.back` 은 본 파일의 판을 따른다
_NEWER_LOGGED: set = set()


class NewerLog(RuntimeError):
    """더 새 판이 만든 기록 — 덮어쓰지 않는다."""


def _log_newer(ver) -> None:
    """error.log 에 한 줄(판마다 프로세스에 한 번, 이름·경로 없이)."""
    if str(ver) in _NEWER_LOGGED:
        return
    _NEWER_LOGGED.add(str(ver))
    try:
        from viewer import settings_store
        settings_store._log_error("[bizcard] newer move log version > %d — left as is" % VERSION)
    except Exception:                                     # noqa: BLE001 — 기록은 못 해도 지키는 일은 된다
        pass


class MoveLog:
    """`path` = 되돌리기 기록(json), 옆의 `.part` = 옮기기 전에 한 줄씩, `.back` = 제자리로 돌린 것 한 줄씩."""

    def __init__(self, path):
        self.path = Path(path)
        self.part = self.path.with_suffix(".part")
        self.undone = self.path.with_suffix(".back")
        self.token = ""
        self._fp = None

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as fp:
                d = json.load(fp)
        except (OSError, ValueError):
            return {}
        return d if isinstance(d, dict) else {}

    def newer(self) -> bool:
        """이 앱이 아는 것보다 새 판의 기록인가 — 그러면 `read` 는 {} 이고 쓰기는 `NewerLog`, 지우기는 하지 않는다."""
        v = self._load().get("version", 0)
        if isinstance(v, int) and v <= VERSION:
            return False
        _log_newer(v)
        return True

    def aside(self) -> None:
        """새 판의 기록을 지우지 않고 옆에 따로 둔다(`….newer`) — 명함 DB 가 통째로 바뀌어 더는 이 DB 의 것이 아닐 때만."""
        n = 0
        while any(_aside(f, n).exists() for f in (self.path, self.part, self.undone)):
            n += 1
        for f in (self.part, self.undone, self.path):     # 본 파일을 마지막에 — 도중에 실패하면 여전히 '새 판 기록' 으로 보인다
            if f.exists():
                os.rename(f, _aside(f, n))

    def begin(self) -> str:
        """새 일 — 앞 기록은 지운다(부르는 쪽이 먼저 정리)."""
        self.close()
        if self.newer():                                  # `.part` 를 비우기 전에
            raise NewerLog()
        self.token = uuid.uuid4().hex
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.undone.unlink(missing_ok=True)
        self._fp = open(self.part, "w", encoding="utf-8")
        self._write({"token": self.token, "moves": []})
        return self.token

    def note(self, src, dst) -> None:
        """옮기기 **전에** 부른다."""
        if self._fp is not None:
            self._fp.write(json.dumps([str(src), str(dst)], ensure_ascii=False) + "\n")
            self._fp.flush()

    def finish(self, moves, **extra) -> None:
        """다 옮겼다 — 옮긴 것 모두와 곁 정보(groups·made)를. DB 쓰기 **전에** 부른다."""
        self._write(dict(extra, token=self.token, moves=[list(x) for x in moves]))
        self.close()

    def close(self) -> None:
        if self._fp is not None:
            self._fp.close()
            self._fp = None

    def _write(self, d) -> None:
        if self.newer():
            raise NewerLog()
        d = dict(d, version=VERSION)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(d, fp, ensure_ascii=False)
        os.replace(tmp, self.path)

    def update(self, d) -> None:
        """기록을 고쳐 쓴다 — d 는 `read()` 에서 온 것(되돌린 것은 이미 빠져 있다)."""
        self._write(d)
        self.part.unlink(missing_ok=True)                 # 이제 d 에 다 있다 — 남기면 다 돌린 뒤(`moves` 가 빔)에 처음 것이 되살아난다
        self.undone.unlink(missing_ok=True)

    def back(self, src, dst) -> None:
        """옮김 하나를 제자리로 돌린 **뒤에** 부른다."""
        with open(self.undone, "a", encoding="utf-8") as fp:
            fp.write(json.dumps([str(src), str(dst)], ensure_ascii=False) + "\n")

    def read(self) -> dict:
        """기록 — `moves` 는 옮긴 차례대로, 이미 제자리로 돌린 것은 뺀다. 다 옮기기 전에 멈춘 일은 한 줄씩 적은 것을 쓴다
        (두 목록을 섞지 않는다 — 섞으면 차례가 바뀌고 두 번 옮긴 짝이 빠진다, 261211-247). 없거나 못 읽거나 더 새 판이면 {}."""
        d = self._load()
        if not d or self.newer():
            return {}
        moves = [tuple(x) for x in d.get("moves") or []] or self._lines(self.part)
        for x in self._lines(self.undone):
            for k in range(len(moves) - 1, -1, -1):       # 거꾸로 돌리므로 뒤에서부터 그 짝 하나
                if moves[k] == x:
                    del moves[k]
                    break
        d["moves"] = moves
        return d

    @staticmethod
    def _lines(path) -> list:
        out = []
        try:
            with open(path, encoding="utf-8") as fp:
                for line in fp:
                    try:
                        a, b = json.loads(line)
                    except ValueError:                    # 쓰다 꺼진 마지막 줄 — 그 파일은 아직 옮기지 않았다
                        continue
                    out.append((a, b))
        except OSError:
            pass
        return out

    def stopped(self, done_token) -> bool:
        """멈춘 일인가 — 기록은 있는데 DB 의 표식(done_token)이 그 일의 것이 아님. 표식이 없던 옛 기록은 끝난 일로 본다."""
        d = self.read()
        return bool(d.get("token")) and d["token"] != done_token

    def clear(self) -> None:
        self.close()
        if self.newer():
            return
        for f in (self.path, self.part, self.undone):
            try:
                f.unlink()
            except OSError:
                pass


def _same(a, b) -> bool:
    return os.path.normcase(a) == os.path.normcase(b)


def left(moves) -> list:
    """아직 제자리로 돌아가지 않은 **파일** [(제자리, 지금 자리)] — `moves` = 돌릴 것이 남은 옮김들(`MoveLog.read`·`put_back`).
    이어 옮긴 파일(A→임시→B)은 하나로 센다."""
    at, home, used = {}, {}, set()                        # {거꾸로 밟아 가는 자리: 지금 실제 자리}
    for a, b in reversed(moves):
        if _same(a, b):
            continue
        kb = os.path.normcase(b)
        real = at.pop(kb, None)
        if real is None and kb not in used and os.path.exists(b):
            real = b
        if real is not None:
            used.add(os.path.normcase(real))
            at[os.path.normcase(a)], home[os.path.normcase(a)] = real, a
    return [(home[k], real) for k, real in at.items()]


def put_back(moves, rename, done=None) -> list:
    """옮긴 파일을 거꾸로 하나씩 제자리로 — rename(지금, 제자리) 는 앱 이름 바꾸기 한 길, done(제자리, 지금) 은 하나 돌릴 때마다(`MoveLog.back`).
    ★ 무엇이 남았는지 처음에 한 번 셈하지 않고 그때그때 본다 — A→B·B→C 로 이어 옮긴 파일은 C→B 를 해야 B 에 생긴다(261211-247).
    반환 = 돌리지 못한 옮김들(옮긴 차례 그대로 — 다시 주면 이어서 한다)."""
    stuck, wait = [], set()                               # wait = 못 돌린 파일이 거쳐야 할 자리 — 그 앞 옮김도 남긴다
    for a, b in reversed(moves):
        if _same(a, b):
            continue
        ok = False
        if os.path.normcase(b) in wait:
            pass
        elif not os.path.exists(b):                       # 옮기지 못했거나 이미 돌렸거나 없어진 파일
            ok = True
        elif not os.path.exists(a):
            try:
                Path(a).parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            ok = bool(rename(b, a))
        if not ok:
            stuck.append((a, b))
            wait.add(os.path.normcase(a))
        elif done is not None:
            done(a, b)
    return stuck[::-1]


def _aside(f, n: int) -> Path:
    return f.with_name(f.name + ".newer" + (str(n) if n else ""))


# ── 명함 DB 가 통째로 바뀌거나 폴더가 옮겨질 때 (261211-247) ──
def _logs(db_path) -> list:
    """명함 DB 옆의 기록들 — 병합 되돌리기·보관에 남은 명단."""
    p = Path(db_path)
    return [MoveLog(p.with_suffix(".dupe_undo.json")), MoveLog(p.with_suffix(".hold_back.json"))]


def backup_of(db_path) -> Path:
    """병합 직전의 명함 DB 백업."""
    p = Path(db_path)
    return p.with_name(p.name + ".dupe_bak")


def _bak_away(db_path) -> None:
    """병합 전 백업을 치운다 — 새 판의 병합 기록과 짝이면 그 기록처럼 옆에 따로."""
    bak = backup_of(db_path)
    if not bak.exists():
        return
    if not _logs(db_path)[0].newer():
        bak.unlink()
        return
    n = 0
    while _aside(bak, n).exists():
        n += 1
    os.rename(bak, _aside(bak, n))


def forget(db_path) -> None:
    """앞 기록·백업을 지운다(사진은 건드리지 않는다) — 자료를 통째로 바꿔 그 기록이 다른 DB 의 것이 됐을 때.
    더 새 판의 기록은 지우지 않고 옆에 따로 둔다(`aside`) — 그 자리에 두면 새 판에서 '멈춘 일' 로 보여 병합이 막힌다."""
    for fn in [lambda: _bak_away(db_path)] + [lg.aside if lg.newer() else lg.clear for lg in _logs(db_path)]:
        try:
            fn()
        except OSError:                                   # 누가 잠깐 쥐고 있다 — 자료는 이미 바뀌었으니 그 일까지 실패로 만들지 않는다
            pass


def relocate(db_path, src, dst) -> None:
    """명함 폴더를 옮긴 뒤 — 기록과 병합 전 백업의 경로도 새 폴더로. 아니면 [병합 되돌리기] 가 명단 전체를 옛 폴더로 돌린다.
    더 새 판의 기록은 고칠 수 없어 옆에 따로 둔다(백업도 함께)."""
    import types
    from viewer import dbutil
    from viewer.bizcard.relocate import relocate_db
    a, b = os.path.abspath(str(src)), os.path.abspath(str(dst))

    def sub(x):
        x = str(x)
        k, ka = os.path.normcase(x), os.path.normcase(a)
        return b + x[len(a):] if k == ka or k.startswith(ka + os.sep) else x

    def walk(v):
        return {k: walk(x) for k, x in v.items()} if isinstance(v, dict) else [walk(x) for x in v] if isinstance(v, (list, tuple)) else sub(v) if isinstance(v, str) else v
    if _logs(db_path)[0].newer():
        _bak_away(db_path)
    for lg in _logs(db_path):
        if lg.newer():
            lg.aside()
            continue
        d = lg.read()
        if d:
            lg.update(walk(d))                            # 멈춘 일이면 한 줄씩 적은 것도 이리로 모인다
    bak = backup_of(db_path)
    if bak.exists():
        con = dbutil.connect(str(bak), dbutil.BUSY_MS_BG)
        try:
            relocate_db(types.SimpleNamespace(con=con), a, b)
        finally:
            con.close()
