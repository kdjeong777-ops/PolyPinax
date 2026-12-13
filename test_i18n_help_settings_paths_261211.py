# -*- coding: utf-8 -*-
"""261211-80 덧(K43, 종합 점검): 도움말이 가리키는 환경설정 자리가 실제 환경설정 창에 있다 (다국어 SOT §8 '사용법 도움말').

환경설정 쪽을 옮기면(261211-94 — 캡처창 쪽 → '고급 › 세부 조정' 의 묶음) 도움말의 '일반 › 캡처창' 같은 옛 자리가 남았다.
글자 비교가 아니라 실제 창을 띄워(오프스크린) 그 언어의 쪽·묶음 이름으로 확인한다 — ko·en 둘 다.
  A 도움말의 '<무리> › <쪽>' 마다 — 그 쪽이 실제로 그 무리(일반·고급) 아래에 있다
  B '<무리> › <쪽> › <항목>' 이면 — 그 쪽 안에 그 이름의 묶음 제목·체크·글이 있다
  C 도움말이 무리 이름 뒤 자리를 하나 이상 가리킨다(검사가 빈 손으로 통과하지 않게)
수정 전 도움말(ko 332 '일반 › 캡처창' · en 335 'General › Captures')로 A 가 실패한다.
"""
import os, sys, re, html as html_lib
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("POLYPDF_LANG", None)
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QGroupBox, QAbstractButton, QLabel

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_help_paths_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def norm(s):
    return re.sub(r"\s+", " ", (s or "").replace("&", "")).strip().rstrip(":：").strip()


try:
    from viewer import i18n
    from viewer.widgets import settings_dialog as sd
    for code in ("ko", "en"):
        i18n.install(None, code)
        dlg = sd.SettingsDialog({}, None)
        groups = {}                                   # 무리 이름 → {쪽 이름: pid}
        for pid, _n, g in sd.PAGES:
            groups.setdefault(sd.page_name("g:" + g), {})[sd.page_name(pid)] = pid
        texts = {}                                    # pid → 그 쪽 안의 글(묶음 제목·체크·글)
        for pid, sc in dlg._scrolls.items():
            w = sc.widget()
            t = [b.title() for b in w.findChildren(QGroupBox)]
            t += [b.text() for b in w.findChildren(QAbstractButton)] + [lb.text() for lb in w.findChildren(QLabel)]
            texts[pid] = [norm(x) for x in t if x]
        dlg.deleteLater()

        with open(os.path.join(HERE, "resources", "help", "help_%s.html" % code), encoding="utf-8") as f:
            body = html_lib.unescape(re.sub(r"<[^>]+>", "", f.read()))
        seen = 0
        for gname, pages in groups.items():
            for m in re.finditer(re.escape(gname) + r" › ", body):
                rest = body[m.end():]
                page = max((p for p in pages if rest.startswith(p)), key=len, default=None)
                where = body[max(0, m.start() - 20):m.end() + 30].replace("\n", " ")
                seen += 1
                chk(page is not None, "A [%s] '%s › …' 의 쪽이 실제로 그 무리 아래에 있다" % (code, gname), where)
                if page is None:
                    continue
                more = rest[len(page):]
                if more.startswith(" › "):
                    item = norm(re.split(r"[’'\"(（,·:\n]", more[3:], maxsplit=1)[0])
                    pid = pages[page]
                    chk(any(x == item or x.startswith(item) for x in texts[pid]),
                        "B [%s] '%s › %s › %s' 의 항목이 그 쪽 안에 있다" % (code, gname, page, item), str(texts[pid][:12]))
        chk(seen >= 10, "C [%s] 도움말이 환경설정 자리를 가리킨다(%d곳)" % (code, seen))
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")
finally:
    from viewer import i18n as _i
    _i.install(None, "ko")

print("\n=== " + ("ALL PASS" if not fails else "FAILURE (%d)" % len(fails)) + " ===")
for m in fails:
    print(" -", m)
sys.stdout.flush()
os._exit(1 if fails else 0)
