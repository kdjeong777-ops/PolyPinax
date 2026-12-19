"""261020-2(긴급, 릴리스 SOT §5): 빌드본 자가 시험과 PyMuPDF 고정 판(261101-4 pymupdf-lite).

beta.293 은 CI 가 PyMuPDF 2.0 을 받아(요구 사항이 `>=` 였다) 설치본이 시작하자마자 꺼졌다 — 레이아웃 모델 파일이 빌드 묶음에 없었다.
A. `main.py --selftest <파일>` 이 시작 때 싣는 모듈을 싣고 'ok …' 를 적고 0 으로 끝난다(CI 가 빌드본에 같은 것을 돌린다).
   결과 줄에 HEIC 해독기(heif)·Qt 그림 플러그인(qimg — 261104-14)도 적는다.
B. requirements.txt 의 PyMuPDF 는 `pymupdf-lite` `==` 고정 판이고, 본판 `PyMuPDF` 줄은 없다(261101-4 — 본판 2.x 는 레이아웃 의존).
C. release.yml 에 빌드본 자가 시험 단계가 있다.
D. build_ci.bat 이 `pymupdf`(실체)와 `fitz`(옛 이름)를 함께 수집한다(마스터 §14.2 'PyMuPDF 패키지').
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "")
    if not cond:
        fails.append(msg)


out = Path(tempfile.mkdtemp(prefix="polypdf_selftest_")) / "selftest.txt"
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
r = subprocess.run([sys.executable, str(ROOT / "main.py"), "--selftest", str(out)], cwd=str(ROOT), env=env,
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
first = out.read_text(encoding="utf-8").splitlines()[0] if out.exists() else ""
chk(r.returncode == 0 and first.startswith("ok ") and first.endswith(" text"),
    "A --selftest 가 모듈을 싣고 PDF 를 만들어 'ok' 로 끝난다", f"rc={r.returncode} {first!r} {r.stderr[-300:]!r}")
chk(" heif " in first, "A2 HEIC 해독기(pi-heif)도 싣는다 - 빌드 묶음에 DLL 이 빠지면 여기서 잡힌다(261104-2, 사진 보기 SOT 4.9)", first)
chk(" qimg jpeg,tiff,webp,gif " in first,
    "A3 Qt 그림 플러그인(qjpeg·qtiff·qwebp·qgif)으로 실제 그림을 푼다 - 빌드 묶음에 imageformats 가 빠지면 잡힌다(261104-14)", first)
chk(re.search(r" mt \S+ ", first) is not None,
    "A4 번역 엔진(ctranslate2·sentencepiece)을 싣는다 - DLL 이 빠지면 잡힌다(261203-20)", first)
_mathdir = ROOT / "mathocr"
chk((" math ready " in first) if (_mathdir / "NOTICE-PIX2TEXT.txt").exists() else (" math nomodel " in first or " math ready " in first),
    "A5 수식 OCR 모델이 있으면 자식(--math-server)이 ready 한다, 없으면 nomodel(261203-20)", first)
chk(" titlepdf ready " in first, "A6 타이틀 PDF 자식(--title-pdf-server)이 한 쪽을 그려 보낸다(261211-187)", first)
_wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
chk("* math ready *" in _wf and "* mt *" in _wf and _wf.find("* math ready *") > _wf.find("check-math"),
    "C2 CI 는 모델 확인 뒤 자가 시험 결과에 mt·math ready 를 요구한다(261203-20)")
chk("* titlepdf ready *" in _wf, "C3 CI 는 자가 시험 결과에 titlepdf ready 를 요구한다(261211-187)")

req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
m = re.search(r"^pymupdf-lite\s*([=<>!~]=?)\s*([\w.]+)", req, re.M | re.I)
chk(m is not None and m.group(1) == "==", "B pymupdf-lite 는 고정 판(==)", m.group(0) if m else "없음")
full = re.search(r"^PyMuPDF\b(?!-)", req, re.M | re.I)
chk(full is None, "B 본판 PyMuPDF 줄이 없다(함께 깔면 같은 pymupdf 폴더를 덮는다)", full.group(0) if full else "")

bat = (ROOT / "build_ci.bat").read_text(encoding="utf-8", errors="replace")
chk("--collect-all pymupdf" in bat and "--collect-all fitz" in bat,
    "D build_ci.bat 이 pymupdf·fitz 를 함께 수집한다")

wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
chk("--selftest" in wf and wf.find("--selftest") > wf.find("build_ci.bat"),
    "C release.yml 이 빌드 뒤 빌드본 자가 시험을 돌린다")

print()
print("ALL PASS" if not fails else f"{len(fails)} FAIL: {fails}")
sys.stdout.flush()
os._exit(0 if not fails else 1)
