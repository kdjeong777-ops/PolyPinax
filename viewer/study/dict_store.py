"""dict.db — 계층형 전문 용어사전(Base/User). 계획서 §4.2 (P1: 데이터 계층).

적용 우선순위: 사용자(User) ▶ 기본(Base) ▶ 자동(Auto, study.db).
- dict_source: 출처(사전/용어집) — 참고문헌·enabled(켜고끔)·priority(세부 우선순위)
- dict_entry : 표제어 항목 — term_ko/term_en, def_ko/def_en, examples, reference, level

저장 위치: settings_store.settings_dir()/'dict.db' (= %APPDATA%\\LocalTools\\PolyPDF).
study.db 재생성과 무관하게 보존(사용자/기본 사전은 영구 자산).

261019-5(단어장 SOT §4, 사용자 지시 '사용자 뜻은 별도로 저장하여 가장 우선'): **사용자 단어장(출처 `user`)의 항목은
별도 파일 `user_dict.db`** 에 둔다(ATTACH `u`). 기본 사전 다시 싣기·사전 복원·dict.db 손상 재생성과 상관없이 남는다.
읽기는 TEMP VIEW `dict_entry`(= dict.db 항목 + 사용자 항목)로 겹쳐 보여 조회 코드는 그대로이고, 순위는 종전대로 사용자 ▶ 사전 ▶ 자동.
사용자 항목 번호는 `USER_ID_BASE` 부터 — 번호만 보고 어느 파일인지 안다(쓰기 경로 고르기).
"""
from __future__ import annotations

import json
import re
import sqlite3

from viewer import dbutil as _dbutil
import time
from pathlib import Path
from typing import Iterable, Optional

SCHEMA_VERSION = 7                    # dict.db 판 — `PRAGMA main.user_version`(261211-49, 릴리스 SOT §2.4 ①)
USER_SCHEMA_VERSION = 1               # user_dict.db 판 — `PRAGMA u.user_version`(261211-49 부터 표시, 0 = 옛 파일)
BAK_KEEP = 2                          # 판 올리기 직전 백업 `<이름>.v<옛 판>.bak` 을 남기는 벌 수(릴리스 SOT §2.4 ⑤)
USER_SOURCE_ID = "user"
USER_ID_BASE = 1_000_000_000          # 261019-5: user_dict.db 항목 번호의 시작(dict.db 번호와 겹치지 않게)
_ENTRY_COLS = ("entry_id,source_id,term_ko,term_en,norm_ko,norm_en,def_ko,def_en,examples,"
               "reference,level,hanja,image,image_ref,enabled,updated_at")
ONLINE_SOURCE_ID = "online"

_NORM_RE = re.compile(r"[^0-9a-z가-힣]")
_RO_LOGGED = False                    # 261211-49: '읽기만' error.log 줄은 프로세스마다 한 번(스레드마다 DictStore 를 연다)


def normalize_key(s: str) -> str:
    """매칭/검색 정규화: 소문자 + 한글/영숫자만(공백·기호·한자병기·괄호 제거)."""
    return _NORM_RE.sub("", str(s or "").lower())


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def default_db_path() -> Path:
    try:
        from viewer.settings_store import settings_dir
        return settings_dir() / "dict.db"
    except Exception:
        return Path.home() / ".polypdf_dict.db"


class DictStore:
    """계층형 사전 저장소(Base/User 공존, 출처 kind 로 구분)."""

    def __init__(self, db_path: str | Path | None = None,
                 busy_ms: int = _dbutil.BUSY_MS_BG):
        # 260906-9(응답성 SOT §4 ⑤ '어느 DB든'): 표준 연결 — WAL + 대기 상한.
        #   종전에는 `sqlite3.connect` 기본값이라 **쓰는 쪽이 읽는 쪽을 막았고**,
        #   파이썬 기본 대기 5.0초는 Windows 가 '응답 없음' 을 칠하는 시간과 같다.
        #   UI 스레드에서 바로 쓰는 곳은 `busy_ms=_dbutil.BUSY_MS_UI` 를 준다.
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.conn = _dbutil.connect(self.db_path, busy_ms)
        # 261211-49(단어장 SOT §3.2, 릴리스 SOT §2.4): 판부터 본다 — 종전에는 옛 앱이 새 판 사전의 판 칸을 자기 판으로
        #   덮어쓰고(판 낮춤) 백업 없이 옮겼다. 새 판이면 **읽기만**(아무것도 쓰지 않음), 옮기기는 백업 뒤 한 트랜잭션.
        self.newer = False                   # 이 앱보다 새 판이 만든 사전
        self.read_only = False               # 새 판이거나 옮기기에 실패 — 쓰지 않는다
        self._attach_u()
        old_v, old_u = self._stored_versions()
        if old_v > SCHEMA_VERSION or old_u > USER_SCHEMA_VERSION:
            self.newer = True
            self._go_read_only("새 판에서 만든 사전(dict.db 판 %d·user_dict.db 판 %d, 이 앱 %d·%d)"
                               % (old_v, old_u, SCHEMA_VERSION, USER_SCHEMA_VERSION))
            return
        if not self._upgrade(old_v, old_u):
            return                           # 실패 — 되돌렸고 읽기만(_go_read_only 가 남김)
        self._attach_user()                  # 261019-5: 사용자 항목은 user_dict.db
        self._ensure_default_sources()
        self._migrate_user_words()
        # 260615-17: 기존 캐시의 HTML 마크업(&#44;·<strong> 등) 1회 일괄 정리
        if self._meta_get("markup_sanitized") != "1":
            try:
                self.sanitize_markup()
            except Exception:
                pass
            self._meta_set("markup_sanitized", "1")
        # 260615-18: 단일 '인터넷 사전' 출처 → 제공처별 출처로 1회 재분류(재조회 없음)
        if self._meta_get("online_reclassified") != "1":
            try:
                self.reclassify_online_sources()
            except Exception:
                pass
            self._meta_set("online_reclassified", "1")
        # 260616-2: 온용어 출처를 '인터넷' → '온용어사전' 구분으로 1회 분리
        if self._meta_get("onterm_category_split") != "1":
            try:
                self.conn.execute(
                    "UPDATE dict_source SET category='온용어사전' "
                    "WHERE source_id LIKE 'online_onterm%'")
                self.conn.commit()
            except Exception:
                pass
            self._meta_set("onterm_category_split", "1")

    # --- 스키마 ------------------------------------------------------------
    def _init_schema(self) -> None:
        """표·열을 없을 때만 만든다 — **`_upgrade` 의 트랜잭션 안에서**(BEGIN 으로 시작, 확정은 `_upgrade`). 261211-49."""
        self.conn.executescript(
            """
            BEGIN;
            CREATE TABLE IF NOT EXISTS dict_meta(
                key TEXT PRIMARY KEY, value TEXT);
            -- 출처(사전/용어집)
            CREATE TABLE IF NOT EXISTS dict_source(
                source_id  TEXT PRIMARY KEY,
                name       TEXT,            -- 출처명
                category   TEXT DEFAULT '', -- 구분(일반/도로/IT 등 사용자 등록명)
                kind       TEXT,            -- 'base' | 'user'
                reference  TEXT,            -- 참고문헌 인용
                enabled     INTEGER DEFAULT 1,
                priority    INTEGER DEFAULT 100,
                version     INTEGER DEFAULT 0,   -- 동봉 용어집 갱신 추적(재적재 판단)
                is_termbase INTEGER DEFAULT 1,   -- 전문용어집 여부(난이도='전문용어' 승격 대상)
                created_at  TEXT);
            -- 표제어 항목(개념 단위)
            CREATE TABLE IF NOT EXISTS dict_entry(
                entry_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id  TEXT,
                term_ko    TEXT,
                term_en    TEXT,
                norm_ko    TEXT,
                norm_en    TEXT,
                def_ko     TEXT,
                def_en     TEXT,
                examples   TEXT,
                reference  TEXT,
                level      TEXT,
                hanja      TEXT,
                image      TEXT DEFAULT '',  -- 그림 파일명(dict_images/ 기준)
                image_ref  TEXT DEFAULT '',  -- 그림 출처/라이선스(예: Openverse · CC-BY · 저작자)
                enabled    INTEGER DEFAULT 1,
                updated_at TEXT);
            CREATE INDEX IF NOT EXISTS ix_entry_normko  ON dict_entry(norm_ko);
            CREATE INDEX IF NOT EXISTS ix_entry_normen  ON dict_entry(norm_en);
            CREATE INDEX IF NOT EXISTS ix_entry_source  ON dict_entry(source_id);
            -- 261107-27(단어장 SOT §12): 출처별 항목 수를 색인만으로 — 큰 사전(Wiktionary 70만)에서 list_sources 가 1.35초 섰다
            CREATE INDEX IF NOT EXISTS ix_entry_src_en  ON dict_entry(source_id, enabled);
            -- 260615-10(P12): 예시(예문) 누적 — 단어장 생성 시 축적, 이후 재사용
            CREATE TABLE IF NOT EXISTS dict_example(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                norm TEXT, lemma TEXT, example TEXT,
                category TEXT DEFAULT '', source TEXT DEFAULT '', created_at TEXT);
            CREATE INDEX IF NOT EXISTS ix_dexa_norm ON dict_example(norm);
            -- 260615-13: 인터넷 사전 조회 완료 표시(재조회 방지 캐시)
            CREATE TABLE IF NOT EXISTS online_fetched(norm TEXT PRIMARY KEY, at TEXT);
            """
        )
        # v1→v2: dict_source.version, v2→v3: is_termbase (있으면 무시)
        for ddl in ("ALTER TABLE dict_source ADD COLUMN version INTEGER DEFAULT 0",
                    "ALTER TABLE dict_source ADD COLUMN is_termbase INTEGER DEFAULT 1",
                    "ALTER TABLE dict_source ADD COLUMN category TEXT DEFAULT ''",
                    "ALTER TABLE dict_entry ADD COLUMN image TEXT DEFAULT ''",
                    "ALTER TABLE dict_entry ADD COLUMN image_ref TEXT DEFAULT ''"):
            try:
                self.conn.execute(ddl)
            except sqlite3.OperationalError:
                pass

    def _init_user_schema(self) -> None:
        """user_dict.db 표·열 — `_upgrade` 의 트랜잭션 안에서(261211-49)."""
        for ddl in (
                """CREATE TABLE IF NOT EXISTS u.dict_entry(
                entry_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id  TEXT, term_ko TEXT, term_en TEXT, norm_ko TEXT, norm_en TEXT,
                def_ko TEXT, def_en TEXT, examples TEXT, reference TEXT, level TEXT, hanja TEXT,
                image TEXT DEFAULT '', image_ref TEXT DEFAULT '', enabled INTEGER DEFAULT 1, updated_at TEXT)""",
                "CREATE INDEX IF NOT EXISTS u.ix_uentry_normko ON dict_entry(norm_ko)",
                "CREATE INDEX IF NOT EXISTS u.ix_uentry_normen ON dict_entry(norm_en)"):
            self.conn.execute(ddl)
        # 261205-50(단어장 SOT §3.1): 사용자 표에만 추가일 — 옛 파일(백업 복원 포함)은 칸을 더하고 수정일로 채운다
        try:
            self.conn.execute("ALTER TABLE u.dict_entry ADD COLUMN created_at TEXT")
        except sqlite3.OperationalError:
            pass
        if not self.conn.execute("SELECT 1 FROM u.sqlite_sequence WHERE name='dict_entry'").fetchone():
            self.conn.execute("INSERT INTO u.sqlite_sequence(name, seq) VALUES('dict_entry', ?)", (USER_ID_BASE,))

    # --- 261211-49: 판(릴리스 SOT §2.4) ----------------------------------------
    def _stored_versions(self) -> tuple[int, int]:
        """(dict.db 판, user_dict.db 판). dict.db 는 `user_version` 과 옛 `dict_meta.schema_version` 가운데 큰 것
        (옛 판 앱은 meta 칸만 자기 판으로 덮어쓰고 `user_version` 은 건드리지 않는다). 새 파일은 (0, 0)."""
        v = int(self.conn.execute("PRAGMA main.user_version").fetchone()[0] or 0)
        try:
            r = self.conn.execute("SELECT value FROM main.dict_meta WHERE key='schema_version'").fetchone()
            v = max(v, int(str(r[0]).strip())) if r else v
        except (sqlite3.OperationalError, ValueError, TypeError):
            pass                                         # 표 없음(새 파일)·글자가 숫자가 아님
        u = int(self.conn.execute("PRAGMA u.user_version").fetchone()[0] or 0)
        return v, u

    def _backup_before(self, schema: str, path: Path, old: int) -> None:
        """판 올리기 직전 한 벌 — `<이름>.v<옛 판>.bak`(SQLite 백업 API, 같은 폴더), 최근 `BAK_KEEP` 벌만 남긴다."""
        bak = path.with_name(f"{path.name}.v{old}.bak")
        dst = _dbutil.connect(bak, _dbutil.BUSY_MS_BG)   # 표준 연결(응답성 SOT §4 ⑤) — dict_backup._copy_db 와 같게
        try:
            self.conn.backup(dst, name=schema)
        finally:
            dst.close()
        try:
            olds = sorted(path.parent.glob(f"{path.name}.v*.bak"), key=lambda p: p.stat().st_mtime, reverse=True)
            for p in olds[BAK_KEEP:]:
                p.unlink()
        except OSError:
            pass

    def _upgrade(self, old_v: int, old_u: int) -> bool:
        """표·열을 맞추고 판을 올린다 — 올릴 때만 판을 쓰고(낮추지 않음), 그 직전 백업, **한 트랜잭션**.
        실패하면 되돌리고 읽기만(앱은 계속). 반환 = 성공."""
        try:
            if 0 < old_v < SCHEMA_VERSION:
                self._backup_before("main", self.db_path, old_v)
            u_has = bool(self.conn.execute(
                "SELECT 1 FROM u.sqlite_master WHERE type='table' AND name='dict_entry'").fetchone())
            if u_has and old_u < USER_SCHEMA_VERSION:
                self._backup_before("u", self.user_db_path, old_u)
        except Exception as e:                           # noqa: BLE001 — 백업을 못 하면 옮기지 않는다
            self._go_read_only(f"판 올리기 전 백업 실패 {type(e).__name__}: {e}")
            return False
        try:
            self._init_schema()                          # BEGIN
            self._init_user_schema()
            self._set_versions(old_v, old_u)
            self.conn.commit()
            return True
        except Exception as e:                           # noqa: BLE001
            try:
                self.conn.rollback()
            except Exception:
                pass
            self._go_read_only(f"판 올리기 실패(되돌림) {type(e).__name__}: {e}")
            return False

    def _set_versions(self, old_v: int, old_u: int) -> None:
        """판 칸 — 올릴 때만 쓴다(릴리스 SOT §2.4 ④). 옛 meta 칸도 같은 값으로(읽는 곳은 `_stored_versions`)."""
        if old_v < SCHEMA_VERSION or not int(self.conn.execute("PRAGMA main.user_version").fetchone()[0] or 0):
            self.conn.execute(f"PRAGMA main.user_version = {int(SCHEMA_VERSION)}")
            self._meta_set_silent("schema_version", str(SCHEMA_VERSION))
        if old_u < USER_SCHEMA_VERSION:
            self.conn.execute(f"PRAGMA u.user_version = {int(USER_SCHEMA_VERSION)}")

    def _go_read_only(self, why: str) -> None:
        """쓰지 않는 사전 — 있는 표를 겹쳐 보이는 TEMP VIEW 만 만들고 `query_only`. error.log 에 한 줄(프로세스마다 한 번)."""
        self.read_only = True
        try:
            self.conn.rollback()
        except Exception:
            pass
        has = {(s, n) for s in ("main", "u") for (n,) in self.conn.execute(
            f"SELECT name FROM {s}.sqlite_master WHERE type='table' AND name='dict_entry'")}
        parts = [f"SELECT {_ENTRY_COLS} FROM {s}.dict_entry" for s in ("main", "u") if (s, "dict_entry") in has]
        try:
            if parts:
                self.conn.execute("CREATE TEMP VIEW IF NOT EXISTS dict_entry AS " + " UNION ALL ".join(parts))
        except sqlite3.OperationalError:
            pass                                         # 새 판이 칸을 바꿨으면 보기 없이(읽는 곳이 빈 결과·예외를 받는다)
        self.conn.execute("PRAGMA query_only = ON")
        global _RO_LOGGED
        if not _RO_LOGGED:
            _RO_LOGGED = True
            try:
                from viewer.settings_store import _log_error
                _log_error(f"[단어장] {why} — 읽기만 합니다")
            except Exception:
                pass

    # --- 261019-5: 사용자 항목 = user_dict.db ----------------------------------
    @property
    def user_db_path(self) -> Path:
        return self.db_path.parent / "user_dict.db"

    def _attach_u(self) -> None:
        self.conn.execute("ATTACH DATABASE ? AS u", (str(self.user_db_path),))
        try:
            self.conn.execute("PRAGMA u.journal_mode = WAL")
        except Exception:
            pass
        _dbutil.register_wal(self.user_db_path)        # 261122-3: 끝낼 때 WAL 비움(dbutil.checkpoint_all)

    def _attach_user(self) -> None:
        """표는 `_upgrade` 가 맞췄다 — 여기서는 옛 dict.db 사용자 항목 옮기기·추가일 채우기·겹쳐 보기."""
        # 한 번만: dict.db 에 있던 사용자 항목을 옮긴다(번호는 새로 — 항목 번호를 밖에 적어 두는 곳은 없다)
        if self.conn.execute("SELECT 1 FROM main.dict_entry WHERE source_id=? LIMIT 1", (USER_SOURCE_ID,)).fetchone():
            cols = _ENTRY_COLS.replace("entry_id,", "")
            self.conn.execute(
                f"INSERT INTO u.dict_entry({cols}) SELECT {cols} FROM main.dict_entry m WHERE m.source_id=?"
                " AND NOT EXISTS (SELECT 1 FROM u.dict_entry x WHERE IFNULL(x.norm_ko,'')=IFNULL(m.norm_ko,'')"
                " AND IFNULL(x.norm_en,'')=IFNULL(m.norm_en,'') AND IFNULL(x.def_ko,'')=IFNULL(m.def_ko,'')"
                " AND IFNULL(x.def_en,'')=IFNULL(m.def_en,''))",       # 옛 백업 복원 때 겹치지 않게
                (USER_SOURCE_ID,))
            # 두 파일이 WAL 이면 한 트랜잭션도 파일끼리 원자적이지 않다 — 옮긴 것을 **먼저 확정**하고 지운다
            #   (사이에 끊기면 다음에 다시 옮기되 위 겹침 검사가 막는다 — 사용자 뜻을 잃지 않는다)
            self.conn.commit()
            self.conn.execute("DELETE FROM main.dict_entry WHERE source_id=?", (USER_SOURCE_ID,))
        self._fill_created()
        self.conn.executescript(f"""
            CREATE TEMP VIEW IF NOT EXISTS dict_entry AS
              SELECT {_ENTRY_COLS} FROM main.dict_entry UNION ALL SELECT {_ENTRY_COLS} FROM u.dict_entry;
            """)
        self.conn.commit()

    @staticmethod
    def _t_src(source_id) -> str:
        """쓰기 대상 표 — 사용자 출처면 u, 아니면 main."""
        return "u.dict_entry" if source_id == USER_SOURCE_ID else "main.dict_entry"

    @staticmethod
    def _t_id(entry_id) -> str:
        return "u.dict_entry" if int(entry_id) >= USER_ID_BASE else "main.dict_entry"

    def _fill_created(self) -> None:
        """빈 추가일 = 그 행의 수정일(261205-50) — 새로 넣은 행·옛 파일. 확정은 부른 쪽이."""
        self.conn.execute("UPDATE u.dict_entry SET created_at=updated_at WHERE created_at IS NULL OR created_at=''")

    def user_entries(self, query: str = "") -> list[dict]:
        """사용자 뜻만 — 편집 창 '사용자 뜻' 목록(261019-5). query 가 있으면 표제어 부분일치. 추가일 `created_at` 도(261205-50)."""
        sql = f"SELECT {_ENTRY_COLS},created_at FROM u.dict_entry WHERE enabled=1"
        sql += " ORDER BY COALESCE(NULLIF(term_ko,''), term_en)"
        rows = [dict(r) for r in self.conn.execute(sql)]
        # 261117-30(검색창 SOT §4.2): 연산자 — 단위는 항목 하나, 낱말마다 표제어(한·영) `normalize_key` 부분일치
        from viewer.query import parse
        pq = parse(query or "")
        if pq.empty:
            return rows
        if not pq.ok:
            return []                                    # '-' 낱말뿐
        keys = {}

        def has(w, r):
            k = keys.get(w)
            if k is None:
                k = keys[w] = normalize_key(w)
            return bool(k) and (k in (r.get("norm_ko") or "") or k in (r.get("norm_en") or ""))
        return [r for r in rows if pq.test(lambda w, r=r: has(w, r))]

    def _meta_set_silent(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO dict_meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def _meta_get(self, key: str) -> Optional[str]:
        r = self.conn.execute("SELECT value FROM dict_meta WHERE key=?", (key,)).fetchone()
        return r["value"] if r else None

    def _meta_set(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO dict_meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
        self.conn.commit()

    def _ensure_default_sources(self) -> None:
        """사용자 단어장 출처는 항상 존재(최우선 priority)."""
        self.conn.execute(
            "INSERT OR IGNORE INTO dict_source"
            "(source_id,name,kind,reference,enabled,priority,created_at)"
            " VALUES(?,?,?,?,1,0,?)",
            (USER_SOURCE_ID, "사용자 단어장", "user", "", _now()))
        self.conn.commit()

    # --- 출처 CRUD ---------------------------------------------------------
    def add_source(self, source_id: str, name: str, kind: str = "base",
                   reference: str = "", priority: int = 100,
                   enabled: bool = True, version: int = 0,
                   is_termbase: bool = True, category: str = "") -> None:
        self.conn.execute(
            "INSERT INTO dict_source"
            "(source_id,name,category,kind,reference,enabled,priority,version,"
            " is_termbase,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(source_id) DO UPDATE SET name=excluded.name,"
            " category=excluded.category, kind=excluded.kind,"
            " reference=excluded.reference, priority=excluded.priority,"
            " version=excluded.version, is_termbase=excluded.is_termbase",
            (source_id, name, category, kind, reference, 1 if enabled else 0, priority,
             int(version), 1 if is_termbase else 0, _now()))
        self.conn.commit()

    def source_version(self, source_id: str) -> int:
        r = self.conn.execute("SELECT version FROM dict_source WHERE source_id=?",
                              (source_id,)).fetchone()
        return int(r["version"]) if r and r["version"] is not None else -1

    def replace_source_entries(self, source_id: str, rows: Iterable[dict]) -> int:
        """동봉/임포트 용어집 재적재 — 해당 출처의 기존 항목을 비우고 새로 채움(멱등).

        기본 사전을 계속 보강할 때 같은 출처를 다시 적재해도 **중복이 생기지 않음**.
        사용자(user) 출처·다른 base 출처는 영향 없음."""
        self.conn.execute(f"DELETE FROM {self._t_src(source_id)} WHERE source_id=?", (source_id,))
        self.conn.commit()
        return self.add_entries(source_id, rows)

    def seed_source_if_newer(self, source_id: str, name: str, *, reference: str,
                             version: int, rows: Iterable[dict], kind: str = "base",
                             priority: int = 50, is_termbase: bool = True,
                             category: str = "") -> bool:
        """동봉 용어집 시드/갱신(P3 용). 저장된 version 보다 새 version 일 때만 재적재.

        앱 업데이트로 기본 사전이 보강되면 그 출처만 최신으로 교체(사용자 항목 보존).
        반환: 재적재했으면 True."""
        if self.is_deleted(source_id):
            return False        # 261103-2(단어장 SOT §11.1): 사용자가 지운 동봉 용어집은 다시 싣지 않는다
        if self.source_version(source_id) >= int(version):
            # 이미 최신 — 사용자가 끈 상태(enabled) 등은 보존하고 메타만 갱신 생략
            return False
        rows = list(rows)
        old = self.get_source(source_id)
        if old is not None and old.get("priority") is not None:
            # 261211-33(단어장 SOT §11.1): 판을 올려 다시 실을 때 사용자가 정한 사전 순서는 그대로 — 종전에는 JSON 값(50)으로
            #   되돌아가 다른 사전과 순서가 뒤집혔다(번역창 한→영 첫 순위 출처 261211-20 이 다시 틀림). 처음 넣을 때만 JSON 값.
            priority = int(old["priority"])
        self.add_source(source_id, name, kind=kind, reference=reference,
                        priority=priority, version=int(version),
                        is_termbase=is_termbase, category=category)
        self.replace_source_entries(source_id, rows)
        return True

    def list_sources(self) -> list[dict]:
        """출처 목록. `enabled` = 기본 선택, `active` = 이 연결이 지금 쓰는지(단어장 SOT §11.1)."""
        # 261107-27(단어장 SOT §12): 항목 수는 두 표에서 바로(색인 ix_entry_src_en) — 보기(dict_entry)를 거치면 큰 사전에서 1초 넘게 섰다
        #   쪽을 넘길 때마다 불리므로 바뀌지 않았으면 다시 세지 않는다 — 이 연결의 쓰기(total_changes)·다른 연결의 쓰기(data_version)
        stamp = (self.conn.total_changes,
                 self.conn.execute("PRAGMA main.data_version").fetchone()[0],
                 self.conn.execute("PRAGMA u.data_version").fetchone()[0])
        cached = self.__dict__.get("_count_cache")
        if cached and cached[0] == stamp:
            counts = cached[1]
        else:
            counts = {}
            for tbl in ("main.dict_entry", "u.dict_entry"):
                for sid, n in self.conn.execute(
                        f"SELECT source_id, COUNT(*) FROM {tbl} WHERE enabled=1 GROUP BY source_id"):
                    counts[sid] = counts.get(sid, 0) + int(n)
            self._count_cache = (stamp, counts)
        rows = [dict(r) for r in self.conn.execute(
            "SELECT s.* FROM dict_source s ORDER BY"
            " CASE s.kind WHEN 'user' THEN 0 WHEN 'base' THEN 1 ELSE 2 END, s.priority")]
        for r in rows:
            r["n_entries"] = counts.get(r["source_id"], 0)
            r["active"] = (bool(r.get("enabled")) if self._file_off is None
                           else r["source_id"] not in self._file_off)
        return rows

    def get_source(self, source_id: str) -> Optional[dict]:
        r = self.conn.execute("SELECT * FROM dict_source WHERE source_id=?",
                              (source_id,)).fetchone()
        return dict(r) if r else None

    def set_source_enabled(self, source_id: str, enabled: bool) -> None:
        self.conn.execute("UPDATE dict_source SET enabled=? WHERE source_id=?",
                          (1 if enabled else 0, source_id))
        self.conn.commit()

    def set_source_priority(self, source_id: str, priority: int) -> None:
        self.conn.execute("UPDATE dict_source SET priority=? WHERE source_id=?",
                          (int(priority), source_id))
        self.conn.commit()

    def delete_source(self, source_id: str, *, remember: bool = False) -> None:
        """출처와 그 항목 모두 삭제(사용자 출처는 보호).
        remember=True — 261103-2(단어장 SOT §11.1): 사용자가 지운 것. 동봉·폴더 다시 싣기가 건너뛰도록 기억한다."""
        if source_id == USER_SOURCE_ID:
            return
        if remember:
            src = self.get_source(source_id) or {}
            gone = self.deleted_sources()
            gone[source_id] = src.get("name") or source_id
            self._meta_set_silent("deleted_sources", json.dumps(gone, ensure_ascii=False))
        self.conn.execute(f"DELETE FROM {self._t_src(source_id)} WHERE source_id=?", (source_id,))
        self.conn.execute("DELETE FROM dict_source WHERE source_id=?", (source_id,))
        self.conn.commit()

    # --- 261103-2(단어장 SOT §11.1): 지운 사전 기억(dict_meta, 모든 연결이 본다) ---
    def _meta_json(self, key: str, default):
        try:
            v = json.loads(self._meta_get(key) or "null")
        except Exception:
            v = None
        return v if isinstance(v, type(default)) else default

    def deleted_sources(self) -> dict:
        """사용자가 지운 출처 {source_id: 이름}."""
        return dict(self._meta_json("deleted_sources", {}))

    def is_deleted(self, source_id: str) -> bool:
        return source_id in self.deleted_sources()

    def forget_deleted(self, source_ids) -> None:
        """되살리기 — 기억에서 뺀다(다시 싣는 것은 부르는 쪽이 동봉·폴더를 다시 싣는다)."""
        gone = self.deleted_sources()
        for sid in source_ids:
            gone.pop(sid, None)
        self._meta_set("deleted_sources", json.dumps(gone, ensure_ascii=False))

    # --- 항목 CRUD ---------------------------------------------------------
    def add_entry(self, *, source_id: str = USER_SOURCE_ID,
                  term_ko: str = "", term_en: str = "",
                  def_ko: str = "", def_en: str = "", examples: str = "",
                  reference: str = "", level: str = "", hanja: str = "",
                  image: str = "", image_ref: str = "", commit: bool = True) -> int:
        # 261210-4(단어장 SOT §7): commit=False — 인터넷 사전 보강이 묶어서 커밋(종전 줄마다)
        cur = self.conn.execute(
            f"INSERT INTO {self._t_src(source_id)}"
            "(source_id,term_ko,term_en,norm_ko,norm_en,def_ko,def_en,examples,"
            " reference,level,hanja,image,image_ref,enabled,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)",
            (source_id, term_ko, term_en, normalize_key(term_ko),
             normalize_key(term_en), def_ko, def_en, examples, reference,
             level, hanja, image, image_ref, _now()))
        if source_id == USER_SOURCE_ID:
            self._fill_created()                       # 261205-50: 추가일 = 지금
        if commit:
            self.conn.commit()
        return int(cur.lastrowid)

    def upsert_user_term(self, term_en: str, term_ko: str, *, def_ko: str = "") -> int:
        """사용자 사전(User)에 (영문 표제어 → 한글 대역) 교정 1건 저장(중복 시 갱신).

        번역 용어집의 오역을 고칠 때 사용 — User 가 최우선이라 이후 모든 번역에 반영된다.
        같은 영문 표제어의 기존 User 항목이 있으면 **그것을 고친다**(추가일을 잃지 않게 — 261205-50, 단어장 SOT §3.1),
        같은 표제어의 나머지 겹친 항목은 지운다."""
        en = (term_en or "").strip()
        ko = (term_ko or "").strip()
        if not en or not ko:
            return 0
        nen = normalize_key(en)
        ids = [int(r[0]) for r in self.conn.execute(
            "SELECT entry_id FROM u.dict_entry WHERE source_id=? AND norm_en=? ORDER BY enabled DESC, entry_id",
            (USER_SOURCE_ID, nen))]
        if not ids:
            return self.add_entry(source_id=USER_SOURCE_ID, term_en=en, term_ko=ko, def_ko=def_ko)
        if len(ids) > 1:
            self.conn.execute(f"DELETE FROM u.dict_entry WHERE entry_id IN ({','.join('?' * (len(ids) - 1))})", ids[1:])
        fields = {"term_en": en, "term_ko": ko, "enabled": 1}
        if def_ko:
            fields["def_ko"] = def_ko
        self.update_entry(ids[0], **fields)
        return ids[0]

    def import_user_rows(self, rows: Iterable[dict]) -> dict:
        """엑셀 → 사용자 사전(261205-50, 단어장 SOT §5.2) — 한 트랜잭션. rows: term_en/term_ko/def_ko/def_en.
        두 표제어가 다 있는 행만. 같은 단어(켜진 사용자 항목의 norm_en, 없으면 norm_ko)는 엑셀 값으로 — 빈 뜻 칸은 있던 값.
        반환 {"added", "replaced", "skipped"}."""
        out = {"added": 0, "replaced": 0, "skipped": 0}
        now = _now()
        try:
            for r in rows:
                en = str(r.get("term_en") or "").strip()
                ko = str(r.get("term_ko") or "").strip()
                dk = str(r.get("def_ko") or "").strip()
                de = str(r.get("def_en") or "").strip()
                nen, nko = normalize_key(en), normalize_key(ko)
                if not nen or not nko:
                    out["skipped"] += 1
                    continue
                old = None
                for col, key in (("norm_en", nen), ("norm_ko", nko)):
                    old = self.conn.execute(
                        f"SELECT entry_id,term_en,term_ko,def_ko,def_en FROM u.dict_entry"
                        f" WHERE source_id=? AND enabled=1 AND {col}=? ORDER BY entry_id LIMIT 1",
                        (USER_SOURCE_ID, key)).fetchone()
                    if old is not None:
                        break
                if old is None:
                    self.conn.execute(
                        "INSERT INTO u.dict_entry(source_id,term_ko,term_en,norm_ko,norm_en,def_ko,def_en,examples,"
                        " reference,level,hanja,image,image_ref,enabled,updated_at,created_at)"
                        " VALUES(?,?,?,?,?,?,?,'','','','','','',1,?,?)",
                        (USER_SOURCE_ID, ko, en, nko, nen, dk, de, now, now))
                    out["added"] += 1
                    continue
                new = (en, ko, dk or (old["def_ko"] or ""), de or (old["def_en"] or ""))
                if new == (old["term_en"] or "", old["term_ko"] or "", old["def_ko"] or "", old["def_en"] or ""):
                    out["skipped"] += 1
                    continue
                self.conn.execute(
                    "UPDATE u.dict_entry SET term_en=?,term_ko=?,norm_en=?,norm_ko=?,def_ko=?,def_en=?,updated_at=?"
                    " WHERE entry_id=?", (new[0], new[1], nen, nko, new[2], new[3], now, int(old["entry_id"])))
                out["replaced"] += 1
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return out

    def add_entries(self, source_id: str, rows: Iterable[dict]) -> int:
        """대량 적재(임포트용). rows: term_ko/term_en/def_ko/def_en/examples/reference/level/hanja/image."""
        data = [(source_id, r.get("term_ko", ""), r.get("term_en", ""),
                 normalize_key(r.get("term_ko", "")), normalize_key(r.get("term_en", "")),
                 r.get("def_ko", ""), r.get("def_en", ""), r.get("examples", ""),
                 r.get("reference", ""), r.get("level", ""), r.get("hanja", ""),
                 r.get("image", ""), r.get("image_ref", ""), _now())
                for r in rows]
        self.conn.executemany(
            f"INSERT INTO {self._t_src(source_id)}"
            "(source_id,term_ko,term_en,norm_ko,norm_en,def_ko,def_en,examples,"
            " reference,level,hanja,image,image_ref,enabled,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)", data)
        if source_id == USER_SOURCE_ID:
            self._fill_created()                       # 261205-50: 추가일 = 지금
        self.conn.commit()
        return len(data)

    def update_entry(self, entry_id: int, **fields) -> None:
        allowed = {"term_ko", "term_en", "def_ko", "def_en", "examples",
                   "reference", "level", "hanja", "image", "image_ref",
                   "enabled", "source_id"}
        sets, args = [], []
        for k, v in fields.items():
            if k not in allowed:
                continue
            sets.append(f"{k}=?"); args.append(v)
            if k == "term_ko":
                sets.append("norm_ko=?"); args.append(normalize_key(v))
            elif k == "term_en":
                sets.append("norm_en=?"); args.append(normalize_key(v))
        if not sets:
            return
        sets.append("updated_at=?"); args.append(_now())
        args.append(entry_id)
        self.conn.execute(f"UPDATE {self._t_id(entry_id)} SET {','.join(sets)} WHERE entry_id=?", args)
        self.conn.commit()

    def get_entry(self, entry_id: int) -> Optional[dict]:
        r = self.conn.execute("SELECT * FROM dict_entry WHERE entry_id=?",
                              (entry_id,)).fetchone()
        return dict(r) if r else None

    def delete_entry(self, entry_id: int, *, hard: bool = False) -> None:
        t = self._t_id(entry_id)
        if hard:
            self.conn.execute(f"DELETE FROM {t} WHERE entry_id=?", (entry_id,))
        else:
            self.conn.execute(f"UPDATE {t} SET enabled=0, updated_at=? "
                              "WHERE entry_id=?", (_now(), entry_id))
        self.conn.commit()

    # --- 조회(레이어 우선순위) --------------------------------------------
    _LAYER_ORDER = ("ORDER BY CASE s.kind WHEN 'user' THEN 0 WHEN 'base' THEN 1 "
                    "ELSE 2 END, s.priority, e.entry_id")

    # 261103-2(단어장 SOT §11.1): 이 PDF 의 사전 선택 — 꺼진 출처 집합. None 이면 기본 선택(s.enabled)
    _file_off: Optional[frozenset] = None

    def set_file_off(self, ids) -> None:
        """이 연결의 조회가 쓸 출처를 정한다 — ids=None 이면 기본 선택, 아니면 ids 를 뺀 모든 출처."""
        self._file_off = None if ids is None else frozenset(str(i) for i in ids)

    def _src_filter(self) -> tuple[str, list]:
        """기본 선택 또는 이 PDF 의 선택."""
        sql, args = ("s.enabled=1", []) if self._file_off is None else ("1=1", [])
        off = set(self._file_off or ())
        if off:
            sql += f" AND s.source_id NOT IN ({','.join('?' * len(off))})"
            args = sorted(off)
        return sql, args

    def _join_rows(self, where: str, args: list) -> list[dict]:
        sf, sargs = self._src_filter()
        sql = (
            "SELECT e.*, s.name AS src_name, s.category AS src_category,"
            " s.kind AS src_kind,"
            " s.reference AS src_reference, s.priority AS src_priority,"
            " s.is_termbase AS src_is_termbase"
            " FROM dict_entry e JOIN dict_source s ON s.source_id=e.source_id"
            f" WHERE e.enabled=1 AND {sf} AND {where} " + self._LAYER_ORDER)
        return [dict(r) for r in self.conn.execute(sql, sargs + list(args))]

    def lookup(self, term: str) -> list[dict]:
        """표제어(한글/영문 표면형) 정확 매칭 — enabled 출처만, 우선순위 정렬."""
        nk = normalize_key(term)
        if not nk:
            return []
        return self._join_rows("(e.norm_ko=? OR e.norm_en=?)", [nk, nk])

    def best(self, term: str) -> Optional[dict]:
        """우선순위 1위 항목(사용자 ▶ 기본). 없으면 None."""
        rows = self.lookup(term)
        return rows[0] if rows else None

    def search(self, query: str, limit: int = 50) -> list[dict]:
        """부분일치 검색(관련 단어 리스트·편집기 보조)."""
        nk = normalize_key(query)
        if not nk:
            return []
        like = f"%{nk}%"
        rows = self._join_rows("(e.norm_ko LIKE ? OR e.norm_en LIKE ?)", [like, like])
        return rows[:limit]

    def all_terms(self, *, kind: Optional[str] = None, multiword: bool = False) -> list[dict]:
        """term spotting(P4)용 — 활성 출처의 항목 전체(우선순위 정렬).
        multiword=True — 띄어쓰기 있는 표제어만(스포팅 `term_list` 가 쓰는 것만, 261107-27 단어장 SOT §5.1: 한 낱말 큰 사전을 끌어오지 않게)."""
        where, args = ("s.kind=?", [kind]) if kind else ("1=1", [])
        if multiword:
            where += " AND (instr(e.term_ko,' ')>0 OR instr(e.term_en,' ')>0)"
        return self._join_rows(where, args)

    def export_rows(self, source_id: Optional[str] = None) -> list[dict]:
        """260611-106(P7): 내보내기용 항목 — 출처 enabled 무관, 항목 enabled 만(삭제 제외).
        source_id 지정 시 그 출처만, None 이면 전체."""
        sql = ("SELECT e.*, s.name AS src_name, s.reference AS src_reference,"
               " s.kind AS src_kind FROM dict_entry e"
               " JOIN dict_source s ON s.source_id=e.source_id WHERE e.enabled=1")
        args: list = []
        if source_id:
            sql += " AND e.source_id=?"; args.append(source_id)
        sql += " ORDER BY e.source_id, e.entry_id"
        return [dict(r) for r in self.conn.execute(sql, args)]

    def count(self, source_id: Optional[str] = None) -> int:
        if source_id:
            return self.conn.execute(
                "SELECT COUNT(*) c FROM dict_entry WHERE source_id=? AND enabled=1",
                (source_id,)).fetchone()["c"]
        return self.conn.execute(
            "SELECT COUNT(*) c FROM dict_entry WHERE enabled=1").fetchone()["c"]

    # --- 인터넷 사전 캐시(P11b) -------------------------------------------
    def ensure_online_source(self) -> None:
        """260615-13: 인터넷 사전 결과 캐시용 출처(구분='인터넷')."""
        if not self.get_source(ONLINE_SOURCE_ID):
            self.add_source(ONLINE_SOURCE_ID, "인터넷 사전", kind="base",
                            reference="", priority=70, is_termbase=False,
                            category="인터넷")

    def ensure_online_provider(self, source_id: str, name: str,
                               is_termbase: bool) -> None:
        """260615-18: 제공처별 인터넷 사전 출처(출처명=API명).
        260616-2: 온용어(online_onterm*)는 구분='온용어사전', 그 외는 '인터넷'."""
        if not self.get_source(source_id):
            cat = "온용어사전" if str(source_id).startswith("online_onterm") else "인터넷"
            self.add_source(source_id, name, kind="base", reference="",
                            priority=70, is_termbase=is_termbase, category=cat)

    def reclassify_online_sources(self) -> int:
        """260615-18: 기존 단일 'online'(인터넷 사전) 항목을 제공처별 출처로 재분류.
        **재조회 없이** 보관된 reference(제공처명)로 이동. 반환: 이동 항목 수."""
        try:
            from viewer.study.online_dict import ONLINE_PROVIDERS, ONLINE_NAME2ID
        except Exception:
            return 0
        rows = self.conn.execute(
            "SELECT entry_id, reference FROM dict_entry WHERE source_id=?",
            (ONLINE_SOURCE_ID,)).fetchall()
        moved = 0
        for r in rows:
            ref = (r["reference"] or "").strip()
            sid = None
            for part in [p.strip() for p in ref.split(",") if p.strip()]:
                if part in ONLINE_NAME2ID:
                    sid = ONLINE_NAME2ID[part]
                    break
            if not sid:                    # 제공처 불명 → 일반 인터넷 출처
                sid = "online_etc"
                self.ensure_online_provider(sid, "인터넷", False)
            else:
                nm, tb = ONLINE_PROVIDERS[sid]
                self.ensure_online_provider(sid, nm, tb)
            self.conn.execute("UPDATE main.dict_entry SET source_id=? WHERE entry_id=?",
                              (sid, r["entry_id"]))
            moved += 1
        self.conn.commit()
        # 비워진 옛 'online' 출처 정리
        if not self.conn.execute(
                "SELECT 1 FROM dict_entry WHERE source_id=? LIMIT 1",
                (ONLINE_SOURCE_ID,)).fetchone():
            self.conn.execute("DELETE FROM dict_source WHERE source_id=?",
                              (ONLINE_SOURCE_ID,))
            self.conn.commit()
        return moved

    def onterm_cached_terms(self) -> list[tuple]:
        """260615-20: 온용어 출처(online_onterm*)에 캐시된 (표제어, lang) 목록(중복 제거)."""
        rows = self.conn.execute(
            "SELECT DISTINCT e.term_ko, e.term_en FROM dict_entry e"
            " JOIN dict_source s ON s.source_id=e.source_id"
            " WHERE s.source_id LIKE 'online_onterm%'").fetchall()
        out = []
        for r in rows:
            if (r["term_ko"] or "").strip():
                out.append((r["term_ko"], "kor"))
            elif (r["term_en"] or "").strip():
                out.append((r["term_en"], "eng"))
        return out

    def clear_onterm_cache(self, terms) -> int:
        """260615-20: 주어진 표제어들의 **모든 인터넷(online_*) 캐시 + 재조회표시**를 삭제.
        (재조회 시 모든 제공처를 새로 받아 온용어를 용어집별로 다시 분류 — 중복 방지)
        terms: [(term, lang)]. 반환: 비운 표제어 수."""
        norms = {normalize_key(t) for t, _ in terms if normalize_key(t)}
        n = 0
        for nk in norms:
            self.conn.execute(
                "DELETE FROM main.dict_entry WHERE (norm_ko=? OR norm_en=?)"
                " AND source_id LIKE 'online_%'", (nk, nk))
            self.conn.execute("DELETE FROM online_fetched WHERE norm=?", (nk,))
            n += 1
        # 비워진 온용어 출처 정리
        for r in self.conn.execute(
                "SELECT source_id FROM dict_source WHERE source_id LIKE 'online_onterm%'").fetchall():
            if not self.conn.execute("SELECT 1 FROM dict_entry WHERE source_id=? LIMIT 1",
                                     (r["source_id"],)).fetchone():
                self.conn.execute("DELETE FROM dict_source WHERE source_id=?",
                                  (r["source_id"],))
        self.conn.commit()
        return n

    def is_online_fetched(self, lemma: str) -> bool:
        nk = normalize_key(lemma)
        if not nk:
            return True
        return bool(self.conn.execute(
            "SELECT 1 FROM online_fetched WHERE norm=?", (nk,)).fetchone())

    def mark_online_fetched(self, lemma: str, commit: bool = True) -> None:
        nk = normalize_key(lemma)
        if not nk:
            return
        self.conn.execute(
            "INSERT OR IGNORE INTO online_fetched(norm,at) VALUES(?,?)", (nk, _now()))
        if commit:
            self.conn.commit()

    # --- 예시 누적(P12) ----------------------------------------------------
    def add_examples(self, rows: Iterable[dict]) -> int:
        """예문 누적 — rows:[{lemma,example,category,source}]. (norm,example) 중복 제외."""
        n = 0
        for r in rows:
            nk = normalize_key(r.get("lemma", ""))
            ex = (r.get("example") or "").strip()
            if not nk or not ex:
                continue
            if self.conn.execute("SELECT 1 FROM dict_example WHERE norm=? AND example=?",
                                 (nk, ex)).fetchone():
                continue
            self.conn.execute(
                "INSERT INTO dict_example(norm,lemma,example,category,source,created_at)"
                " VALUES(?,?,?,?,?,?)",
                (nk, r.get("lemma", ""), ex, r.get("category", ""),
                 r.get("source", ""), _now()))
            n += 1
        if n:
            self.conn.commit()
        return n

    def examples_for(self, lemma: str, limit: int = 10) -> list[dict]:
        nk = normalize_key(lemma)
        if not nk:
            return []
        return [dict(r) for r in self.conn.execute(
            "SELECT example,category,source FROM dict_example WHERE norm=?"
            " ORDER BY id LIMIT ?", (nk, int(limit)))]

    # --- HTML 마크업 일괄 정리(P11+) --------------------------------------
    @staticmethod
    def _clean_markup(s: str) -> str:
        """HTML 엔티티/태그 제거(줄바꿈 보존). 빈 줄 제거."""
        import html as _html
        out = []
        for line in str(s or "").split("\n"):
            t = _html.unescape(line)
            t = re.sub(r"<[^>]+>", "", t)
            t = re.sub(r"[ \t ]+", " ", t).strip()
            if t:
                out.append(t)
        return "\n".join(out)

    def sanitize_markup(self) -> int:
        """260615-17: dict_entry(def_ko/def_en/examples)·dict_example(example) 의
        HTML 마크업을 일괄 제거. 변경된 행 수 반환."""
        cl = self._clean_markup
        n = 0
        for r in self.conn.execute(
                "SELECT entry_id,def_ko,def_en,examples FROM dict_entry").fetchall():
            nk, ne, nex = cl(r["def_ko"]), cl(r["def_en"]), cl(r["examples"])
            if (nk, ne, nex) != ((r["def_ko"] or ""), (r["def_en"] or ""),
                                 (r["examples"] or "")):
                self.conn.execute(
                    f"UPDATE {self._t_id(r['entry_id'])} SET def_ko=?,def_en=?,examples=? WHERE entry_id=?",
                    (nk, ne, nex, r["entry_id"]))
                n += 1
        for r in self.conn.execute("SELECT id,example FROM dict_example").fetchall():
            ne = cl(r["example"])
            if ne != (r["example"] or ""):
                self.conn.execute("UPDATE dict_example SET example=? WHERE id=?",
                                  (ne, r["id"]))
                n += 1
        self.conn.commit()
        return n

    # --- 마이그레이션 ------------------------------------------------------
    def _migrate_user_words(self) -> None:
        """기존 user_study.db 의 user_word → dict_entry(user) 1회 이관."""
        if self._meta_get("migrated_user_words") == "1":
            return
        try:
            from viewer.study.study_store import UserStore
            us = UserStore()
            words = us.all_words()       # {(lemma,lang): {definition, example}}
            us.close()
        except Exception:
            words = {}
        rows = []
        for (lemma, lang), v in (words or {}).items():
            defi = (v.get("definition") or "").strip()
            ex = (v.get("example") or "").strip()
            if not (defi or ex):
                continue
            if str(lang).startswith("ko"):
                # 한국어 표제어 → 정의는 영어뜻 칸
                rows.append({"term_ko": lemma, "def_en": defi, "examples": ex})
            else:
                # 영어 표제어 → 정의는 한글뜻 칸
                rows.append({"term_en": lemma, "def_ko": defi, "examples": ex})
        if rows:
            self.add_entries(USER_SOURCE_ID, rows)
        self._meta_set("migrated_user_words", "1")

    def close(self) -> None:
        self.conn.close()
