# -*- coding: utf-8 -*-
"""261211-102(화면 디자인 SOT §2.14, 사용자 지시 "일반의 원본 백업을 세부 조정의 캡처창 아래로 이동"):
환경설정 '원본 백업' 묶음 = '고급 › 세부 조정' 의 '캡처창' 바로 아래. 키 `picture.warp_backup_dir`·동작은 그대로.

  A '일반' 쪽에는 '원본 백업' 묶음이 없다
  B '세부 조정' 쪽의 묶음 차례에서 '원본 백업' 이 '캡처창' 바로 다음
  C 칸 값은 그대로 읽고(picture.warp_backup_dir), [확인] 값에도 그대로 나간다
  D 설정 찾기 '원본 백업' → 세부 조정 쪽
  E 도움말(한·영)도 새 자리
수정 전 코드로 실패한다."""
import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)
from PyQt6.QtWidgets import QApplication, QGroupBox

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_settings_backup_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, "" if cond else extra)
    if not cond:
        fails.append(msg)


def top_groups(pid):
    w = d._scrolls[pid].widget()
    gs = [g for g in w.findChildren(QGroupBox) if g.parent() is w]
    lay = w.layout()
    order = {lay.itemAt(i).widget(): i for i in range(lay.count()) if lay.itemAt(i).widget() is not None}
    return [g.title() for g in sorted(gs, key=lambda g: order.get(g, 1 << 30))]


from viewer.widgets import settings_dialog as sd
FAKE = "C:/가짜/백업폴더"
d = sd.SettingsDialog({"picture": {"warp_backup_dir": FAKE}}, None)

gen = top_groups("general")
chk("원본 백업" not in gen, "A 일반 쪽에 원본 백업 묶음이 없다", str(gen))
tun = top_groups("tuning")
ok_b = "캡처창" in tun and "원본 백업" in tun and tun.index("원본 백업") == tun.index("캡처창") + 1
chk(ok_b, "B 세부 조정 — 원본 백업이 캡처창 바로 아래", str(tun))
chk(d._scrolls["tuning"].widget().isAncestorOf(d.ed_warp_backup), "B 백업 칸이 세부 조정 쪽 안")

chk(d.ed_warp_backup.text() == FAKE, "C 칸 값은 picture.warp_backup_dir 그대로")
out = d.result_prefs()
chk((out.get("picture") or {}).get("warp_backup_dir") == FAKE, "C [확인] 값에도 그대로", str(out.get("picture")))

d.ed_search.setText("원본 백업")
app.processEvents()
cur = d.current_page()
chk(cur == "tuning", "D 설정 찾기 '원본 백업' → 세부 조정 쪽", str(cur))

here = os.path.dirname(os.path.abspath(__file__))
ko = open(os.path.join(here, "resources/help/help_ko.html"), encoding="utf-8").read()
en = open(os.path.join(here, "resources/help/help_en.html"), encoding="utf-8").read()
chk("'일반 › 일반' 의 '원본 백업'" not in ko and "'고급 › 세부 조정' 의 '원본 백업'" in ko, "E 도움말(한) 새 자리")
chk("'General › General'" not in en.split("Original backup")[1][:120] and "'Original backup' in 'Advanced › Fine-tuning'" in en,
    "E 도움말(영) 새 자리")

print("=== ALL PASS ===" if not fails else "=== FAILURE (%d) ===" % len(fails))
for f in fails:
    print(" -", f)
sys.stdout.flush()
os._exit(1 if fails else 0)
