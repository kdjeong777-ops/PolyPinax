# -*- coding: utf-8 -*-
"""아이폰 사진(HEIC) 안의 작은 그림 — 비슷한 사진 찾기 지문·목록 썸네일 (사진 보기 SOT §4.9·§4.49·§6.3, 261211-236·-237).

실제 사진은 넣지 않는다. 64×64 짜리 합성 HEVC 한 장을 '작은 그림'으로, 원본 자리에는 **풀 수 없는 바이트**를 넣은 HEIC 를 손으로 짓는다 —
그림이 나오면 원본을 풀지 않은 것이다. 방향은 같은 돌림의 한 장짜리 HEIC 를 해독기가 푼 것과 견준다.
A. 작은 그림만 풀고, 크기·촬영 시각은 원본 값 — 상자 판(pitm·iref·iloc·infe)·64비트 길이·앞에 다른 상자
B. 방향 — 돌림 넷 × 뒤집음 없음·둘, 원본과 돌림이 다르면 쓰지 않는다
C. 쓰지 않는 것 — 없음·작음·비율 다름·자르기(clap)·색 정보 다름·자리가 파일 밖
D. 깨진 파일 — 아무 바이트나 바꾸거나 잘라도 예외 없이 끝난다
E. 지문·썸네일이 이 길을 쓴다 — 필요한 크기보다 작으면 원본에서, 파일은 그대로
F. 지문 판이 올라도 정한 묶음이 따라온다 · 클라우드에만 있는 사본(옛 지문)도 '똑같은 파일'
못 검사한 것: 5712×4284 격자 원본의 실제 해독(만들 도구가 없다) — 실제 사진 110장으로 손으로 견줌(사진 아카이브 §4.9).
"""
import base64, hashlib, io, os, random, struct, sys, tempfile, shutil
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import faulthandler
faulthandler.dump_traceback_later(80, exit=True)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication
from pathlib import Path
app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_heic_small_%d" % os.getpid())
import re
import numpy as np
from PIL import Image
from viewer import photo_io as I, photo_similar as S, photo_similar_marks as M
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_photo_heic_261104.py"), encoding="utf-8").read()
SEED = base64.b64decode(re.search(r'HEIC_B64 = "([^"]+)"', src).group(1))


def box(t, *p):
    b = b"".join(p)
    return struct.pack(">I4s", 8 + len(b), t) + b


def box64(t, *p):
    b = b"".join(p)
    return struct.pack(">I4sQ", 1, t, 16 + len(b)) + b


at = SEED.index(b"hvcC") - 4
HVCC = SEED[at:at + struct.unpack(">I", SEED[at:at + 4])[0]]
md = SEED.index(b"mdat") + 4
HEVC = SEED[md:md + 0x54]
ex = Image.Exif()
ex[0x0132] = "2020:01:01 00:00:00"
ex[0x8769] = {0x9003: "2024:05:06 07:08:09"}
EXIF = b"\0\0\0\x06Exif\0\0" + ex.tobytes().removeprefix(b"Exif\0\0")
NCLX = box(b"colr", b"nclx", struct.pack(">HHHB", 1, 13, 6, 0x80))
P3 = box(b"colr", b"nclx", struct.pack(">HHHB", 12, 13, 6, 0x80))


def heic(size=(4284, 4284), turns=(), small_turns=None, small=(64, 64), link=True, cut=b"", colour=NCLX, wide=False, meta64=False,
         far=False, alone=False, front=b""):
    """원본(항목 1 — 풀 수 없는 바이트)·작은 그림(항목 2)·EXIF(3). `alone` 이면 작은 그림만 든 보통 HEIC(견줄 것)."""
    small_turns = turns if small_turns is None else small_turns
    props = [HVCC, box(b"ispe", bytes(4), struct.pack(">II", *size)), box(b"ispe", bytes(4), struct.pack(">II", *small)), NCLX, colour]
    ids = {1: [1, 2, 4], 2: [1, 3, 5]}
    for i, ts in ((1, turns), (2, small_turns)):
        for t in ts:
            props.append(t)
            ids[i].append(len(props))
    if cut:
        props.append(cut)
        ids[2].append(len(props))
    data = {1: b"\x00\x00\x00\x08broken!!" * 8, 2: HEVC, 3: EXIF}
    if alone:
        del ids[1], data[1]
    no = (lambda i: struct.pack(">I" if wide else ">H", i))
    v = (lambda n, flag=0: bytes([n, 0, 0, flag]))
    infe = (lambda i, t: box(b"infe", v(3 if wide else 2), no(i), b"\0\0", t, b"\0"))

    def meta(off):
        loc = []
        for i, d in data.items():
            o = off + (10 ** 7 if far and i == 2 else 0)
            loc.append(no(i) + (b"\0\0" if wide else b"") + struct.pack(">HIHII", 0, max(0, o - 4), 1, 4, len(d)))
            off += len(d)
        ref = ([box(b"thmb", no(2), struct.pack(">H", 1), no(1))] if link and not alone else []) + \
            [box(b"cdsc", no(3), struct.pack(">H", 1), no(min(ids)))]
        return (box64 if meta64 else box)(
            b"meta", v(0), box(b"hdlr", bytes(8), b"pict", bytes(13)), box(b"pitm", v(int(wide)), no(min(ids))),
            box(b"iloc", v(2 if wide else 0), b"\x44\x40", no(len(data)), *loc),
            box(b"iinf", v(int(wide)), struct.pack(">I" if wide else ">H", len(data)), *(infe(i, b"Exif" if i == 3 else b"hvc1") for i in data)),
            box(b"iref", v(int(wide)), *ref),
            box(b"iprp", box(b"ipco", *props),
                box(b"ipma", v(int(wide), int(wide)), struct.pack(">I", len(ids)),
                    *(no(i) + bytes([len(k)]) + b"".join(struct.pack(">H", 0x8000 | x) if wide else bytes([0x80 | x]) for x in k)
                      for i, k in ids.items()))))
    head = box(b"ftyp", b"heic", bytes(4), b"mif1heic") + front
    body = meta(len(head) + len(meta(0)) + 8)
    return head + body + box(b"mdat", *data.values())


tmp = Path(tempfile.mkdtemp(prefix="heic_small_"))
no = [0]


def put(data, name=None):
    no[0] += 1
    p = tmp / (name or "g%d.heic" % no[0])
    p.write_bytes(data)
    return p


irot = (lambda k: box(b"irot", bytes([k])))
imir = (lambda k: box(b"imir", bytes([k])))
try:
    I.heif_ready()
    small = getattr(I, "heif_small", lambda *a: None)
    print("=== A ===")
    for name, kw in (("16비트 번호", {}), ("32비트 번호", {"wide": True}), ("64비트 길이", {"meta64": True}),
                     ("앞에 다른 상자", {"front": box64(b"free", bytes(40))})):
        g = small(put(heic(turns=(irot(3),), **kw)), 32)
        chk(g is not None and g[0].size == (64, 64) and g[1:] == (4284, 4284) and I._exif_when(g[0])[0] == "2024-05-06",
            "A 작은 그림만 풀고 크기·촬영 시각은 원본 — " + name, g)
    g = small(put(heic(turns=(irot(1),), size=(4284, 4280))), 32)
    chk(g is not None and g[1:] == (4280, 4284), "A 90° 돌린 사진의 크기는 보이는 대로", g and g[1:])

    print("=== B ===")
    bad = []
    for m in ((), (imir(0),), (imir(1),)):
        for k in range(4):
            ts = (irot(k),) + m
            g = small(put(heic(turns=ts)), 32)
            with Image.open(put(heic(turns=ts, alone=True))) as o:
                want = np.asarray(o.convert("RGB"), int)
            if g is None or np.abs(np.asarray(g[0].convert("RGB"), int) - want).max() > 2:
                bad.append((k, len(m)))
    chk(not bad, "B 돌림·뒤집음 열두 가지가 해독기가 푼 원본과 같은 방향", bad)
    chk(small(put(heic(turns=(irot(3),), small_turns=(irot(0),))), 32) is None, "B 돌림이 원본과 다르면 쓰지 않는다")

    print("=== C ===")
    for name, kw, need in (("작은 그림 없음", {"link": False}, 32), ("필요한 크기보다 작음", {}, 65), ("비율 다름(검은 띠)", {"size": (5712, 4284)}, 32),
                           ("잘린 그림(clap)", {"cut": box(b"clap", struct.pack(">8I", 48, 1, 48, 1, 0, 1, 0, 1))}, 32),
                           ("색 정보 다름", {"colour": P3}, 32), ("자리가 파일 밖", {"far": True}, 32)):
        chk(small(put(heic(**kw)), need) is None, "C 쓰지 않는다 — " + name)

    print("=== D ===")
    I._heif_small_bytes, I._HeifOdd = getattr(I, "_heif_small_bytes", lambda *a: None), getattr(I, "_HeifOdd", ValueError)
    rnd, good, err = random.Random(236), heic(turns=(irot(3),)), []
    for k in range(400):
        b = bytearray(good)
        for _ in range(rnd.randint(1, 4)):
            b[rnd.randrange(len(b) - 200)] = rnd.choice((0, 1, 0x7F, 0xFF, rnd.randrange(256)))
        if k % 4 == 0:
            del b[rnd.randrange(8, len(b)):]
        try:
            I._heif_small_bytes(put(bytes(b), "x.heic"), 32)
        except Exception as e:
            if not isinstance(e, (ValueError, KeyError, IndexError, struct.error, OSError, I._HeifOdd)):
                err.append(type(e).__name__)
        small(tmp / "x.heic", 32)
    chk(not err, "D 깨진 파일 400가지 — 뜻밖의 예외 없이 끝난다", set(err))

    print("=== E ===")
    if hasattr(I, "heif_small"):
        I.heif_small.__defaults__ = (32,)                # 합성 그림은 64px — 실제는 256 이상만
    p = put(heic(turns=(irot(3),)))
    raw = p.read_bytes()
    try:
        fp = S.fingerprint(p)
    except Exception as e:
        fp = repr(e)
    chk(isinstance(fp, tuple) and fp[2:4] == (4284, 4284) and fp[4] > 0, "E 지문을 작은 그림에서 — 원본은 풀지 않는다", fp)
    img, w, h = I.read_scaled(str(p), 48, True)
    chk(not img.isNull() and max(img.width(), img.height()) == 48 and (w, h) == (4284, 4284), "E 썸네일도 작은 그림에서(크기는 원본)", (img.width(), w, h))
    chk(I.read_scaled(str(p), 100, True)[0].isNull(), "E 작은 그림보다 큰 칸은 원본에서(여기서는 풀 수 없는 원본)")
    chk(p.read_bytes() == raw, "E 파일은 그대로")

    print("=== F ===")
    d = tmp / "묶음"
    d.mkdir()
    for n, k in (("a.heic", 3), ("b.heic", 3), ("c.heic", 3)):
        (d / n).write_bytes(heic(turns=(irot(k),)))
    cloud = {str(d / "c.heic")}
    real_cloud, real_fp, real_stat = I.cloud_only, S.fingerprint, {}
    new = S.fingerprint(d / "a.heic") if isinstance(fp, tuple) else (bytes(16), bytes(768), 1, 1, 0.0)
    old = (bytes([new[0][0] ^ 1]) + new[0][1:], new[1]) + tuple(new[2:])          # 옛 규칙의 지문 — 한 칸 다르다
    c = S._Cache(d)
    for n in ("a.heic", "b.heic", "c.heic"):
        st = os.stat(d / n)
        c.buf.append((S._key(d / n), st.st_size, st.st_mtime_ns, 2, old[2], old[3], old[4], old[0], old[1], "" if n != "c.heic" else S.file_hash(d / n)))
    c.close()
    M.save(M.rows_for(M.DONE, [M.key_of(old[0], old[1])] * 3))
    real_list = S.list_photos
    S.list_photos = lambda *a, **k: (lambda o: ([f for f in o[0] if f[0] not in cloud], [f for f in o[0] if f[0] in cloud]))(real_list(*a, **k))
    r = S.find(str(d))
    S.list_photos = real_list
    chk(M.key_of(new[0], new[1]) in r.marks and all(i.key in r.marks for i in r.items) and len(r.items) == 3,
        "F 정리함으로 정한 것이 새 지문을 따라온다(클라우드 사본은 옛 지문으로)", (len(r.items), len(r.marks), r.bad))
    chk(len(r.same) == 1 and len(r.same[0]) == 3, "F 옛 지문의 클라우드 사본과도 '똑같은 파일'", r.same)
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
shutil.rmtree(tmp, ignore_errors=True)
print("FAILURES: %d" % len(fails))
for f in fails:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
