# -*- coding: utf-8 -*-
"""명함 환경설정 '테마'·'생성·변경', PolyCardex 다크 아이콘 (명함찾기 SOT §5.24.9 '창'·'저장'·'테마 적용', 261128-28·-29) — 임시 폴더만.

A PolyCardex 시작(`main._run_bizcard`)이 창을 만들기 전에 설정 파일 테마를 적용한다 — 다크면 theme.is_dark()·다크 팔레트
  (261128-29 종전엔 적용하지 않아 톱니·≡ 를 밝은 테마 색 #444 로 그려 다크 창에서 거의 안 보였다)
B 그 뒤 만든 명함찾기 창의 톱니·≡ 아이콘이 밝은 색(다크 전경)
C 명함 환경설정 — 맨 위 '테마'(명함 폴더 묶음 위), 폴더 단추 '생성·변경'. 밝게로 [확인] → 설정 파일 preferences.theme·곧바로 밝게,
  명함찾기 아이콘도 어두운 색으로 다시 칠함
D 본 뷰어가 저장할 때(`merge_shared_picture`) 명함 창이 바꾼 테마를 옛 기억으로 덮지 않는다 · 본 뷰어가 바꾼 것은 그대로
"""
import os, sys, tempfile, time, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6.QtCore import QStandardPaths, QCoreApplication, QSize
QStandardPaths.setTestModeEnabled(True)             # 검사 작성 SOT §14.7.2
from PyQt6.QtWidgets import QApplication, QMessageBox, QGroupBox
from PyQt6.QtGui import QPalette, QColor
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv[:1])
QCoreApplication.setApplicationName("polypdf_bizcard_theme_%d" % os.getpid())
TMP = Path(tempfile.mkdtemp(prefix="bizcard_theme_"))
from viewer import settings_store, theme
settings_store._LOCAL_DIR_OVERRIDE = str(TMP / "local")
settings_store._DIR_OVERRIDE = str(TMP / "cfg")
(TMP / "cfg").mkdir()
(TMP / "local").mkdir()
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
fails = []


def chk(cond, msg, extra=""):
    print(("PASS" if cond else "FAIL"), "-", msg, extra if not cond else "", flush=True)
    if not cond:
        fails.append(msg)


def pump(t=0.4):
    e = time.monotonic() + t
    while time.monotonic() < e:
        app.processEvents()
        time.sleep(0.01)


def ink(icon) -> float:
    """아이콘 그림(불투명 점)의 평균 밝기 0~255 — 그림이 없으면 -1."""
    im = icon.pixmap(QSize(18, 18)).toImage()
    vals = []
    for y in range(im.height()):
        for x in range(im.width()):
            c = QColor(im.pixel(x, y))
            if QColor.fromRgba(im.pixel(x, y)).alpha() > 200:
                vals.append(c.lightness())
    return sum(vals) / len(vals) if vals else -1


try:
    settings_store.set_picture_prefs({"theme": "dark"})        # 명함 창이 쓰는 길로 — 본 뷰어 없이 처음
    chk(settings_store.peek_pref("theme") == "dark", "(전제) 설정 파일 preferences.theme = dark")
    theme.set_dark(False)

    print("=== A PolyCardex 시작이 테마를 먼저 ===")
    import main as M
    from viewer.bizcard import standalone
    seen = {}

    def _fake_run(_app, _name, *_a, **_k):        # 261205-12·-13: 넘길 목록 파일·갈래 인자가 붙음
        seen["dark"] = theme.is_dark()
        seen["win"] = _app.palette().color(QPalette.ColorRole.Window).lightness()
        return 0
    standalone.run = _fake_run
    M._install_excepthook = lambda: None
    M._run_bizcard(app)
    QCoreApplication.setApplicationName("polypdf_bizcard_theme_%d" % os.getpid())
    chk(seen.get("dark") is True, "A 창을 만들기 전 theme.is_dark() = 참", str(seen))
    chk(seen.get("win", 255) < 100, "A 앱 팔레트 창 바탕이 다크", str(seen))

    print("\n=== B 명함찾기 톱니·≡ 가 다크 전경 ===")
    from viewer.bizcard import face_thumb as FT
    FT._no_detector = True
    from viewer.widgets import bizcard_find_dialog as FD
    db = TMP / "local" / "bizcard.db"
    fd = FD.BizcardFindDialog(None, db=db, host=standalone.Host())
    fd.show()
    pump(0.8)
    g, m = ink(fd.btn_settings.icon()), ink(fd.btn_menu.icon())
    chk(g > 160 and m > 160, "B 톱니·≡ 가 밝은 색(다크 바탕에서 보임)", "gear=%.0f menu=%.0f" % (g, m))

    print("\n=== C 명함 환경설정 테마·생성·변경 ===")
    from viewer.widgets.bizcard_settings_dialog import BizcardSettingsDialog
    dlg = BizcardSettingsDialog(fd, host=None, store=None)
    lay = dlg.layout()
    order = []
    for i in range(lay.count()):
        it = lay.itemAt(i)
        w = it.widget()
        if isinstance(w, QGroupBox):
            order.append(w.title())
        elif it.layout() is not None:
            sub = it.layout()
            if any(sub.itemAt(j).widget() is dlg.cmb_theme for j in range(sub.count())):
                order.append("@theme")
    chk(order[:2] == ["@theme", "명함 폴더"], "C 테마가 맨 위·명함 폴더 묶음 바로 위", str(order[:3]))
    chk(dlg.btn_pick.text() == "생성·변경", "C 폴더 단추 '생성·변경'", dlg.btn_pick.text())
    chk(dlg.cmb_theme.currentData() == "dark", "C 지금 값(dark)을 보여 줌", str(dlg.cmb_theme.currentData()))
    dlg.cmb_theme.setCurrentIndex(dlg.cmb_theme.findData("light"))
    dlg.apply()
    pump(0.6)
    chk(settings_store.peek_pref("theme") == "light", "C [확인] → 설정 파일 preferences.theme = light", str(settings_store.peek_pref("theme")))
    chk(theme.is_dark() is False and app.palette().color(QPalette.ColorRole.Window).lightness() > 200,
        "C 곧바로 밝게(팔레트)")
    g2, m2 = ink(fd.btn_settings.icon()), ink(fd.btn_menu.icon())
    chk(0 <= g2 < 110 and 0 <= m2 < 110, "C 톱니·≡ 를 밝은 테마 색으로 다시 칠함", "gear=%.0f menu=%.0f" % (g2, m2))
    pic = json.loads((TMP / "cfg" / "settings.json").read_text(encoding="utf-8"))["preferences"]
    chk("theme" not in (pic.get("picture") or {}), "C 테마는 picture 묶음이 아니라 preferences 바로 아래")

    print("\n=== D 본 뷰어 저장 때 덮지 않음 ===")
    prefs = {"theme": "dark", "picture": {}}
    base = settings_store.shared_picture(prefs)                   # 본 뷰어가 기억한 기준 = dark
    settings_store.merge_shared_picture(prefs, base)              # 파일은 명함 창이 light 로
    chk(prefs["theme"] == "light", "D 본 뷰어가 바꾸지 않은 테마는 파일(명함 창) 값을 따름", prefs["theme"])
    prefs2 = {"theme": "auto", "picture": {}}
    settings_store.merge_shared_picture(prefs2, {"theme": "dark"})   # 본 뷰어가 auto 로 바꿈
    chk(prefs2["theme"] == "auto", "D 본 뷰어가 바꾼 테마는 그대로", prefs2["theme"])
    fd.close()
    dlg.deleteLater()
except Exception:
    import traceback
    traceback.print_exc()
    fails.append("예외")

print("\n" + ("ALL PASS" if not fails else "FAIL %d: %s" % (len(fails), fails)))
sys.stdout.flush(); os._exit(1 if fails else 0)
