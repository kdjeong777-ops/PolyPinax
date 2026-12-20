# -*- coding: utf-8 -*-
"""파일을 옮기고 명함 DB 를 고치는 일의 기록 (명함찾기 SOT §5.24.8 '되돌리기', 261211-234) — Qt 없음.

파일 이름은 DB 처럼 한꺼번에 확정되지 않는다 — 옮기는 도중이나 DB 쓰기 앞뒤로 앱이 꺼지거나 쓰기가 실패하면 사진만 옮겨진 채 남았다.
그래서 **옮기기 전에** 한 줄씩 적고(`note`), DB 쓰기는 `people.move_db` 가 표식(token)과 함께 한 거래로 확정한다.
표식이 DB 에 있으면 끝난 일, 없으면 멈춘 일 — 멈춘 일은 파일만 제자리로 돌리면 된다(명단은 바뀌지 않았다).
기록은 이 PC 의 도구 자료 폴더에만(D4) — 파일 이름이 들어 있어 로그·신고에 싣지 않는다.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path


class MoveLog:
    """`path` = 되돌리기 기록(json), 옆의 `.part` = 옮기기 전에 한 줄씩."""

    def __init__(self, path):
        self.path = Path(path)
        self.part = self.path.with_suffix(".part")
        self.token = ""
        self._fp = None

    def begin(self) -> str:
        """새 일 — 앞 기록은 지운다(부르는 쪽이 먼저 정리)."""
        self.close()
        self.token = uuid.uuid4().hex
        self.path.parent.mkdir(parents=True, exist_ok=True)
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
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(d, fp, ensure_ascii=False)
        os.replace(tmp, self.path)

    def update(self, d) -> None:
        self._write(d)

    def read(self) -> dict:
        """기록 — `moves` 에는 한 줄씩 적은 것도 더한다(멈춘 일). 없거나 못 읽으면 {}."""
        try:
            with open(self.path, encoding="utf-8") as fp:
                d = json.load(fp)
        except (OSError, ValueError):
            return {}
        moves = [tuple(x) for x in d.get("moves") or []]
        try:
            with open(self.part, encoding="utf-8") as fp:
                for line in fp:
                    try:
                        a, b = json.loads(line)
                    except ValueError:                    # 쓰다 꺼진 마지막 줄 — 그 파일은 아직 옮기지 않았다
                        continue
                    if (a, b) not in moves:
                        moves.append((a, b))
        except OSError:
            pass
        d["moves"] = moves
        return d

    def stopped(self, done_token) -> bool:
        """멈춘 일인가 — 기록은 있는데 DB 의 표식(done_token)이 그 일의 것이 아님. 표식이 없던 옛 기록은 끝난 일로 본다."""
        d = self.read()
        return bool(d.get("token")) and d["token"] != done_token

    def clear(self) -> None:
        self.close()
        for f in (self.path, self.part):
            try:
                f.unlink()
            except OSError:
                pass


def left(moves) -> list:
    """아직 옮긴 자리에 있는 것 [(제자리, 지금 자리)]."""
    return [(a, b) for a, b in moves if os.path.exists(b) and os.path.normcase(a) != os.path.normcase(b)]


def put_back(moves, rename) -> list:
    """옮긴 파일을 거꾸로 제자리로 — rename(지금, 제자리) 는 앱 이름 바꾸기 한 길. 반환 = 돌리지 못한 것 [(제자리, 지금 자리)]."""
    for a, b in reversed(left(moves)):
        if os.path.exists(b) and not os.path.exists(a):
            try:
                Path(a).parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            rename(b, a)
    return left(moves)
