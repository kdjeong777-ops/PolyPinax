# -*- coding: utf-8 -*-
"""261207-10(점검 261207-9 F7·U1 사용자 결정) — 푸시·태그 전 커밋 상태 검사 `release_test.py checks --at HEAD` (릴리스 SOT §4.1 '푸시·태그 전 커밋 상태 검사').

개발 폴더 검사는 커밋하지 않은 변경(다른 세션 것 포함)까지 함께 보아, hunk 하나를 빠뜨린 커밋이 통과했다(261201-10 b53995d).
`CommittedTree(rev)` 는 두 저장소를 실제 구조대로(바깥 HEAD 아래 공개 rev) 임시 worktree 로 꺼낸다.
  T  나무의 추적 파일은 **커밋한 내용**이다(개발 폴더의 커밋 안 한 변경·추적 안 한 파일은 없다), 바깥 SOT 가 한 단계 위에 있다
  G  나무 안에서 git 이 산다(git 을 쓰는 검사 — SOT 비공개 확인)
  L  추적하지 않는 큰 자원(`AT_LINKS`)은 연결되어 보인다
  O  개발 OCR 엔진(바깥 `study_spike/mamba/envs/ocr` — `AT_OUTER_LINKS`)도 보인다(261211-92, 수정 전 실패)
  C  끝나면 나무·worktree 기록이 사라지고 **실제 자원은 그대로**(연결만 끊는다)
  A  `checks --at` 인자가 있다
수정 전 코드로 실패(`CommittedTree` 없음).
"""
import os, subprocess, sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "scripts"))

fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


probe = HERE / ("_at_probe_%d.txt" % os.getpid())             # 개발 폴더에만 있는(추적 안 한) 파일
try:
    import release_test as RT                                  # noqa: E402
    chk(hasattr(RT, "CommittedTree"), "준비 — CommittedTree 가 있다")
    probe.write_text("x", encoding="utf-8")
    t0 = time.perf_counter()
    with RT.CommittedTree("HEAD") as root:
        print("  꺼내기 %.1f초" % (time.perf_counter() - t0))
        base = root.parent.parent                       # <임시>/PolyPDF/public
        rel = "scripts/release_test.py"
        want = git(HERE, "show", "HEAD:" + rel)
        got = (root / rel).read_bytes().decode("utf-8").replace("\r\n", "\n")
        chk(got == want.replace("\r\n", "\n"), "T 나무의 추적 파일 = 커밋한 내용(개발 폴더의 변경이 아니다)")
        chk(not (root / probe.name).exists(), "T 개발 폴더의 추적 안 한 파일은 나무에 없다")
        chk(any(root.parent.glob("*작업 계획서.md")), "T 바깥 SOT 가 공개 폴더 한 단계 위에 있다(실제 구조)")
        chk(git(root, "rev-parse", "HEAD").strip() == git(HERE, "rev-parse", "HEAD").strip(), "G 나무 안에서 git 이 HEAD 를 안다")
        linked = [r for r in RT.AT_LINKS if (HERE / r).exists()]
        chk(all((root / r).exists() for r in linked), "L 큰 자원이 연결되어 보인다", str(linked))
        # 261211-92: 개발 OCR 엔진(바깥 study_spike 의 micromamba 환경 — viewer/study/ocr.py `_candidate_dirs` 3)도 나무에서 보인다
        #   (종전엔 `_samples` 만 연결해 커밋 상태 나무에서만 OCR 검사 13개가 실패)
        tess = Path("study_spike") / "mamba" / "envs" / "ocr" / "Library" / "bin" / "tesseract.exe"
        if (HERE.parent / tess).exists():
            chk((root.parent / tess).exists(), "O 개발 OCR 엔진(바깥 study_spike 의 ocr 환경)이 나무에서 보인다", str(root.parent / tess))
        else:
            print("SKIP - O 이 PC 에 개발 OCR 엔진이 없다")
    chk(not base.exists(), "C 끝나면 임시 나무가 사라진다", str(base))
    chk(str(base).replace("\\", "/").lower() not in git(HERE, "worktree", "list").replace("\\", "/").lower(),
        "C worktree 기록도 지운다")
    chk(all((HERE / r).exists() and any((HERE / r).iterdir()) if (HERE / r).is_dir() else (HERE / r).exists() for r in linked),
        "C 실제 자원은 그대로(연결만 끊었다)")
    if (HERE.parent / "study_spike" / "mamba" / "envs" / "ocr").is_dir():
        chk((HERE.parent / tess).exists(), "C 바깥 실제 OCR 엔진도 그대로(연결만 끊었다)")
    h = subprocess.run([sys.executable, "-I", str(HERE / "scripts" / "release_test.py"), "checks", "--help"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    chk("--at" in h, "A checks --at 인자가 있다")
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    try:
        probe.unlink()
    except OSError:
        pass

print()
print("ALL PASS" if not fails else "FAILURES: %d" % len(fails))
sys.stdout.flush()
os._exit(1 if fails else 0)
