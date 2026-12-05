# -*- coding: utf-8 -*-
"""261205-46: 쪽 낱말 읽기 `StudyStore.get_page_words` 는 SQL 한 번에 한 덩이로 (단어학습 SOT §4, 응답성 SOT §6).

발표 우측 패널·텍스트 창은 메인에서 지금 쪽 + 옆 쪽 넷의 OCR 낱말을 읽는다(`_text_page_worker_args` → `_peer_words`).
줄마다 받으면 sqlite3 가 줄마다 GIL 을 놓았다 다시 받아, 배경 파이썬 스레드가 바쁘면 줄마다 차례를 기다렸다
(스캔본 쪽 낱말 600줄 — 한가할 때 38ms, 바쁠 때 한 쪽 4.2초·다섯 쪽 24초).

A. 결과가 줄 읽기와 **값·형·차례까지 같다**(실수 비트, 정수, NULL, 따옴표·역빗금 든 한글 낱말)
B. 보류 저장소(TEMP VIEW, 단어학습 SOT §14.21)에서도 같다 — 보류 쪽이 저장본을 가린다
C. 배경 파이썬 스레드가 바쁜 동안 메인에서 600낱말 쪽 다섯 읽기 < 1초(수정 전 코드는 수 초)
D. 집계 안 ORDER BY 를 못 쓰는 SQLite 로 돌아가는 길(줄 읽기)도 같은 결과
"""
import os, sys, random, tempfile, threading, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from viewer.study import study_store as ss

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def row_read(st, key, page):
    """종전 줄 읽기 그대로(비교 기준)."""
    return [dict(r) for r in st.conn.execute(
        "SELECT surface,lemma,lang,x0,y0,x1,y1,conf FROM ocr_word"
        " WHERE file_key=? AND page=? ORDER BY y0,x0", (key, page))]


def same(a, b):
    return len(a) == len(b) and all(
        x.keys() == y.keys() and all(type(x[k]) is type(y[k]) and x[k] == y[k] for k in x) for x, y in zip(a, b))


def words(n, seed):
    r = random.Random(seed)
    out = []
    for i in range(n):
        x0, y0 = r.uniform(0, 2400), r.uniform(0, 3300)
        out.append(dict(surface=r.choice(["낱말", "it's", 'a"b', "c\\d", "가나다", "x"]) + str(i), lemma="l%d" % i,
                        x0=x0, y0=y0, x1=x0 + r.uniform(5, 90), y1=y0 + r.uniform(8, 30),
                        conf=r.choice([r.random(), 96, 0.0])))
    return out


tmp = tempfile.mkdtemp(prefix="polypdf_t46_")
st = ss.StudyStore(os.path.join(tmp, "study.db"))
KEY = "k261205"
for p in range(6):
    st.save_page(KEY, p, "t", dpi=300, engine="tess", source="ocr", conf=0.9, words=words(600, p), lang="eng")
# 정수 좌표·NULL 신뢰도·같은 y0 차례도
st.conn.execute("INSERT INTO ocr_word(file_key,page,lemma,surface,lang,x0,y0,x1,y1,conf) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (KEY, 0, "", "정수", "kor", 5, 7, 9, 11, None))
st.conn.execute("INSERT INTO ocr_word(file_key,page,lemma,surface,lang,x0,y0,x1,y1,conf) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (KEY, 0, "", "작은", "kor", 1e-7, 7, 0.1 + 0.2, 1 / 3, 1e20))
st.conn.commit()

# ── A ──
ok = all(same(st.get_page_words(KEY, p), row_read(st, KEY, p)) for p in range(6))
chk(ok, "A 한 덩이 읽기 = 줄 읽기(값·형·차례, 실수 비트·정수·NULL·따옴표)")
chk(st.get_page_words(KEY, 99) == [], "A 없는 쪽은 빈 목록")
a0 = st.get_page_words(KEY, 0)
chk(any(w["surface"] == "정수" and w["x0"] == 5 and w["conf"] is None for w in a0), "A NULL 신뢰도는 None(정수 좌표는 REAL 열이라 줄 읽기와 같이 5.0)")

# ── B 보류 저장소 ──
st.close()
ss.enable_pending(True, path=os.path.join(tmp, "pending", "p.db"))
try:
    pst = ss.StudyStore(os.path.join(tmp, "study.db"))
    pst.save_page(KEY, 1, "t2", dpi=300, engine="tess", source="ocr", conf=0.9, words=words(50, 77), lang="eng")
    b1, b2 = pst.get_page_words(KEY, 1), pst.get_page_words(KEY, 2)
    chk(len(b1) == 50 and same(b1, row_read(pst, KEY, 1)), "B 보류 쪽은 보류 낱말(저장본을 가림)", "%d" % len(b1))
    chk(len(b2) == 600 and same(b2, row_read(pst, KEY, 2)), "B 보류 없는 쪽은 저장본 낱말", "%d" % len(b2))
    pst.close()
finally:
    ss.enable_pending(False)

# ── C 배경 파이썬 스레드가 바쁠 때 ──
st = ss.StudyStore(os.path.join(tmp, "study.db"))
stop = threading.Event()


def busy():
    n = 0
    while not stop.is_set():
        n += 1


th = threading.Thread(target=busy, daemon=True)
th.start()
time.sleep(0.1)
t0 = time.perf_counter()
try:
    got = [len(st.get_page_words(KEY, p)) for p in range(1, 6)]
finally:
    took = time.perf_counter() - t0
    stop.set()
    th.join()
chk(got == [600] * 5, "C 다섯 쪽 다 읽음", str(got))
chk(took < 1.0, "C 배경 스레드가 바쁜 동안 600낱말 쪽 다섯 읽기 < 1초", "%.2f초" % took)
print("   (C %.3f초)" % took)

# ── D 돌아가는 길 ──
_old = ss._GROUP_ORDER_OK
ss._GROUP_ORDER_OK = False
try:
    chk(all(same(st.get_page_words(KEY, p), row_read(st, KEY, p)) for p in (0, 3)), "D 줄 읽기로 돌아가는 길도 같은 결과")
finally:
    ss._GROUP_ORDER_OK = _old
st.close()

print("ALL PASS" if not fails else "FAIL %d" % len(fails))
sys.exit(1 if fails else 0)
