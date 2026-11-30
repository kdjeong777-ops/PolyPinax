# -*- coding: utf-8 -*-
"""환경설정 [확인] 정지 줄이기 (261201-7, 응답성 SOT §7.6·화면 디자인 SOT §2.14).

실측(부하 시험 0.4~1초, 첫 회 1.3~1.6초)으로 쪼갠 원인:
- [확인] 마다 테마가 그대로여도 테마 다시 칠하기·리본 모음 다시 만들기(두 번)·API 키 게이트(즐겨찾기 메뉴 다시 만들기)
- 닫은 환경설정 창이 지워지지 않아 열 때마다 위젯 약 850개가 쌓임 → 테마 적용(모든 위젯 다시 칠하기)이 열수록 느려짐
- 창을 만들 때 '사전' 쪽이 dict.db 를 열고 '읽기 음성' 쪽이 SAPI 성우를 조회(첫 회 0.6~1.3초 + 0.2~0.3초)

실제 길(검사 작성 SOT §14.7.2 — 창의 칸을 바꾸고 `accept()`, `open_settings` 그대로). 수정 전 코드로 A·B·C·D·E 실패 확인.
A. 테마 그대로 [확인](스크린샷 한도만 바꿈) — 테마·API 게이트·리본 모음·쪽 넘김 적용 0번, 값은 저장
B. 테마를 바꾼 [확인] — 테마 한 번·즐겨찾기 아이콘 한 번(수정 전 2번)·게이트 0번, 다크가 됨
C. 바꾼 것만 — 법령 키를 바꾸면 게이트 한 번, 리본 보이기를 끄면 줄이 숨고 모음은 0번, 모음을 바꾸면 한 번(수정 전 2번)
D. 닫은 창은 지워진다 — 여러 번 열어도 남은 환경설정 창 0
E. 처음 여는 창(일반 쪽)은 사전 열기·성우 조회 0번, '읽기 음성'·'사전' 쪽을 열면 채움, 그 앞에 바꾼 값은 여전히 '바뀜' 이고 [확인] 으로 저장
F. 설정 찾기는 아직 안 채운 쪽도 찾는다(성우 이름)
"""
import os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2 의 3 — 실제 설정 폴더를 쓰지 않는다
from PyQt6.QtWidgets import QApplication, QDialog
from PyQt6.QtTest import QTest

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_settings_ok_%d" % os.getpid())
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(n=8):
    for _ in range(n):
        app.processEvents()
        QTest.qWait(10)


import modal_guard
modal_guard.install(label=lambda: "환경설정 확인", echo=False)   # §14.7.2 의 6
import test_fixtures
import viewer.widgets.settings_dialog as sd
from viewer import theme
from viewer.app import MainWindow

sd.korea_only_visible = lambda: True               # '사전' 쪽이 보이게(한국 전용)

mw = MainWindow()
mw._skip_save_on_close = True
mw.resize(1100, 700)
mw.show()
pump(10)
test_fixtures.autotag_off(mw)
mw.apply_theme("light")
pump()

# ── 세는 것 — 인스턴스에 걸어 앱 안의 self.… 부름도 센다 ──
n = {}


def count(name):
    f = getattr(mw, name)

    def w(*a, **k):
        n[name] = n.get(name, 0) + 1
        return f(*a, **k)
    setattr(mw, name, w)


for _nm in ("apply_theme", "_gate_api_dependent_ui", "_apply_collection", "_set_fav_icons",
            "_apply_page_flow_prefs", "_study_get_dict"):
    count(_nm)


class FakeTts:                                       # SAPI 대신 — 조회 수를 센다(CI·다른 PC 와 같은 답)
    def all_voice_names(self):
        n["voices"] = n.get("voices", 0) + 1
        return ["Voice Alpha", "Voice Beta"]

    def voice_lang(self, _n):
        return "en"


_fake = FakeTts()
mw._study_get_tts = lambda: _fake
_orig_exec = sd.SettingsDialog.exec


def press_ok(edit):
    """환경설정을 열고 `edit(창)` 으로 칸을 바꾼 뒤 [확인](accept) — `open_settings` 실제 길."""
    def _ok(self):
        edit(self)
        self.accept()
        return QDialog.DialogCode.Accepted
    sd.SettingsDialog.exec = _ok
    n.clear()
    t0 = time.perf_counter()
    try:
        mw.action_open_settings()
    finally:
        sd.SettingsDialog.exec = _orig_exec
    dt = time.perf_counter() - t0
    pump()
    return dt


def zero(*names):
    return all(n.get(k, 0) == 0 for k in names)


# ---- A 테마 그대로 ----
v0 = int(mw._prefs.get("screenshot_max", 30))
v1 = v0 % 50 + 1
dt = press_ok(lambda d: d.spin_screenshot.setValue(v1))
print("   A [확인](테마 그대로) %.3fs" % dt)
chk(int(mw._prefs.get("screenshot_max")) == v1, "A1 바꾼 값(스크린샷 한도)은 적용·저장", str(mw._prefs.get("screenshot_max")))
chk(zero("apply_theme", "_set_fav_icons"), "A2 테마가 그대로면 테마를 다시 칠하지 않는다", str(n))
chk(zero("_gate_api_dependent_ui"), "A3 키가 그대로면 API 게이트(즐겨찾기 메뉴 다시 만들기) 없음", str(n))
chk(zero("_apply_collection", "_apply_page_flow_prefs"), "A4 모음·쪽 넘김이 그대로면 다시 만들지 않는다", str(n))

# ---- B 테마 바꿈 ----
dt = press_ok(lambda d: d.cmb_theme.setCurrentIndex(d.cmb_theme.findData("dark")))
print("   B [확인](→ 다크) %.3fs" % dt)
chk(n.get("apply_theme") == 1 and theme.is_dark(), "B1 테마를 바꾸면 한 번 적용·다크", str(n))
chk(n.get("_set_fav_icons", 0) == 1, "B2 즐겨찾기 아이콘은 한 번(수정 전 2번 — 게이트가 메뉴를 또 만듦)", str(n))
chk(zero("_gate_api_dependent_ui", "_apply_collection"), "B3 테마만 바꾸면 게이트·모음 없음", str(n))
press_ok(lambda d: d.cmb_theme.setCurrentIndex(d.cmb_theme.findData("light")))

# ---- C 바꾼 것만 ----
press_ok(lambda d: d.adv.ed_law_oc.setText((d.adv.ed_law_oc.text() or "") + "x"))
chk(n.get("_gate_api_dependent_ui") == 1 and zero("apply_theme"), "C1 법령 키를 바꾸면 게이트 한 번·테마 없음", str(n))
press_ok(lambda d: d.chk_show_panel_toolbar.setChecked(False))
chk(not mw._ribbon.rows_visible() and zero("_apply_collection"), "C2 리본 보이기를 끄면 줄이 숨고 모음은 다시 만들지 않음",
    "visible=%s %s" % (mw._ribbon.rows_visible(), n))
press_ok(lambda d: d.chk_show_panel_toolbar.setChecked(True))
chk(mw._ribbon.rows_visible(), "C3 다시 켜면 보인다")
press_ok(lambda d: d.ribbon_panel._add_sep())
chk(n.get("_apply_collection") == 1, "C4 모음을 바꾸면 한 번(수정 전 2번)", str(n))

# ---- D 닫은 창 ----
for _ in range(3):
    press_ok(lambda d: None)
pump(10)
left = len(mw.findChildren(sd.SettingsDialog))
chk(left == 0, "D 닫은 환경설정 창은 지워진다(여러 번 열어도 남은 창 0)", "남은 창 %d" % left)

# ---- E 처음 볼 때 채우기 ----
n.clear()
d = sd.SettingsDialog(mw._prefs, mw, host=mw, page="general")
chk(zero("_study_get_dict", "voices"), "E1 일반 쪽으로 열면 사전 열기·성우 조회 0번", str(n))
v2 = v1 % 50 + 1
d.spin_screenshot.setValue(v2)
d.open_page("voice")
pump(2)
rows = d.tbl_tts_sapi.rowCount()
chk(n.get("voices") == 1 and rows == 2, "E2 '읽기 음성' 을 열면 성우 표를 채운다", "조회 %s 줄 %d" % (n.get("voices"), rows))
d.open_page("dict")
pump(2)
chk(d.dict_panel is not None and d._scrolls["dict"].widget().isAncestorOf(d.dict_panel),
    "E3 '사전' 을 열면 기본 선택 판을 채운다")
chk(d.is_dirty() and d.btn_apply.isEnabled(), "E4 채우기 앞에 바꾼 값은 여전히 '바뀜'([적용] 켜짐)")
d.tbl_tts_sapi.cellWidget(1, 0).setChecked(False)
chk("Voice Beta" in (d.result_prefs()["tts_voice"].get("hidden_sapi") or []), "E5 채운 성우 표의 바꿈이 결과로")
d.accept()
pump()
chk(int(mw._prefs.get("screenshot_max")) == v2, "E6 [확인] 이 그 앞에 바꾼 값을 저장", str(mw._prefs.get("screenshot_max")))
chk("Voice Beta" in ((mw._prefs.get("tts_voice") or {}).get("hidden_sapi") or []), "E7 성우 표의 바꿈도 저장")
d.dispose()

# ---- F 찾기 ----
n.clear()
d = sd.SettingsDialog(mw._prefs, mw, host=mw, page="general")
d.ed_search.setText("Voice Alpha")
pump(2)
chk(not d._page_items["voice"].isHidden() and n.get("voices") == 1, "F 설정 찾기는 아직 안 채운 쪽(성우 이름)도 찾는다",
    "보임=%s 조회=%s" % (not d._page_items["voice"].isHidden(), n.get("voices")))
d.reject()
d.dispose()

print()
print("ALL PASS" if not fails else "%d FAIL: %s" % (len(fails), fails))
sys.stdout.flush()
os._exit(0 if not fails else 1)
