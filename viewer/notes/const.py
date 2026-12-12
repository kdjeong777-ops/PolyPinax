# -*- coding: utf-8 -*-
"""노트 상수 — 값은 이 한 곳(노트 SOT §15.1, 작업 절차 SOT §4.1 의 7)."""

NOTES_DB_VERSION = 1          # notes.db `PRAGMA user_version` — 칸·표를 바꿀 때마다 +1, 옮기기 함수는 store.MIGRATIONS 에(§3.5)
NOTE_BAK_KEEP = 2             # 판을 올리기 직전 백업(notes\backup\notes.v<옛 판>.bak) 남기는 벌 수(릴리스 SOT §2.4 ⑤)
NOTE_MAX_DOCS = 20000         # 노트 없는 docs 행 상한 — 넘으면 오래 안 본 것부터(노트 있는 행은 지우지 않음, §3.2)
NOTE_MAX_REVS = 200           # 노트마다 이력 판 상한(§10)
NOTE_TRASH_DAYS = 30          # 지운 노트·충돌·전체 삭제 판을 남기는 날 수(§3.4·§10)
NOTE_SAVE_MS = 1500           # 마지막 키 뒤 지연 저장(§6.3)
NOTE_EXIT_FLUSH_S = 2.0       # 끝낼 때 배경 줄을 비우는 시간 상한(§12.1 '업데이트 때')
NOTE_PAGE_DPI = 110           # 썸네일 끌기 쪽 그림(§9 의 9.3)
NOTE_MAX_DROP_PAGES = 10      # 한 번에 넣는 쪽 수(넘으면 묻기)
NOTE_IMG_MAX_PX = 1600        # 넣는 그림 긴 변 상한(§9 의 9.5)
NOTE_IMG_CACHE_MAX_BYTES = 48 * 1024 * 1024   # 편집기 줄인 그림 캐시(프로세스마다, §13.1)
NOTE_BIG_HTML_BYTES = 4 * 1024 * 1024         # 본문이 이보다 크면 넣기 전 '노트가 큽니다'(§13.1)
NOTE_LIST_PAGE = 200          # PolyNote 목록 한 쪽(§13.1)
NOTE_SEARCH_MAX = 500         # 찾기 결과 상한(§13.1)
CITE_TIMEOUT_S = 8.0          # 온라인 서지 조회(§7.3)
NOTE_SYNC_FMT = 1             # 드라이브 기록(note-·project-·manifest.json)의 판 칸 `fmt` — 더 큰 판은 받지 않고 건너뜀(§3.5·§14.3)
NOTE_SYNC_START_S = 20        # 동기화를 켠 뒤 시작에서 첫 차례까지(§14.4 의 5)
NOTE_SYNC_DEBOUNCE_S = 30     # 저장 뒤 동기화까지(이 사이 또 저장하면 다시 잼)
NOTE_SYNC_EVERY_S = 600       # 그 밖 주기
NOTE_SYNC_BATCH = 50          # 한 차례에 올리는 기록 수 상한(나머지는 다음 차례 — §13.1 '동기화 대기열')
NOTE_ZIP_FMT = 1              # [노트 zip] manifest 판 — 더 큰 판 zip 은 불러오지 않는다(§14.6, 릴리스 SOT §2.4 ⑦)
