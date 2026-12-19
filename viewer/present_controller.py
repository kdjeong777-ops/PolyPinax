"""260628(감사 F-5): 녹화·발표 컨트롤러 — MainWindow 에서 분리한 믹스인.

app.py 분할 후속(§11.11). 담당:
  - **화면+음성 녹화**: 출력 경로(`_present_record_path`),
    레코더 생성·시작/일시정지/정지(`_make_recorder`/`_on_record_*`), 버튼 상태
    (`_update_rec_buttons`), 설정·사전 점검(`_open_recording_settings`/`_start_rec_test`/
    `_ask_rec_test_gate`). ffmpeg 를 기다리는 일(시작·멈춤·테스트·장치 목록)은 모두 배경 — `run_rec_call`·`stop_rec_bg`(261201-16)
  - **발표 모드 보조**: 파일 경계 이동(`_presentation_sibling`), 상단 풀다운용 책갈피·
    하이퍼링크(`_presentation_bookmarks`/`_presentation_hyperlinks`), 종료 처리
    (`_on_presentation_closed`), 펜·포인터 설정(`_on_pen_settings`/`_on_pointer_settings`)

방식은 §11.11 표준: **본문 그대로 옮긴 믹스인**(`class MainWindow(PresentMixin, ...)`).
`self.*` 참조가 모두 그대로 동작하므로 **호출부(툴바·발표창 시그널)는 변경 없음**.
SOT: `영상 및 음성 작업 계획서.md`.
"""
from __future__ import annotations

from pathlib import Path
from viewer.modal_util import run_modal

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QMessageBox

from viewer.workers import run_in_thread
from viewer.i18n import tr
from viewer.widgets.pres_side_panel import SIDE_FONT_DEFAULT, SIDE_KINDS   # 261205-32·-42(점검 L4·L5): 값은 한 곳

__all__ = ["PresentMixin"]


class _RecCallWorker(QObject):
    """260628(발표 SOT B7) `_RecStopWorker` → 261201-16(응답성 SOT §4.4 녹화 일꾼 줄·§6, 영상·음성 SOT §2.1 ★):
    녹화기의 ffmpeg 를 기다리는 일 — 시작(장치 목록 0.8~3.4초)·멈춤(최대 8+3초)·녹화 테스트(3초, 상한 30초)·
    장치 목록(상한 15초) — 을 **배경에서** 하고 결과(예외면 그 예외)를 신호로 메인에 돌려준다."""
    finished = pyqtSignal(object)

    def __init__(self, fn, args):
        super().__init__()
        self._fn, self._args = fn, args

    def run(self):
        try:
            res = self._fn(*self._args)
        except Exception as e:
            res = e
        self.finished.emit(res)


_KEEP: list = []        # 일꾼 참조 — 설정 쪽이 먼저 닫혀도 스레드가 살아 있게(끝나면 run_in_thread 가 뺀다)


def run_rec_call(fn, *args, done=None):
    """fn(*args) 를 배경에서 — 끝나면 done(결과) 를 메인에서. done 이 위젯의 메서드면 그 위젯이 지워질 때 연결도 끊긴다."""
    w = _RecCallWorker(fn, args)
    if done is not None:
        w.finished.connect(done)
    run_in_thread(w, _KEEP)
    return w


class _StopWorker(_RecCallWorker):
    """261211-34(영상·음성 SOT §2.1 ⑨-1): 멈춤 일꾼 — 마감 셈을 내린 그때 `closed(결과)` 를 낸다(새 녹화는 이것을 기다린다),
    `finished(결과)` 는 종전처럼 섞기까지 끝난 뒤(저장 알림·폴더 묻기)."""
    closed = pyqtSignal(object)

    def run(self):
        try:
            res = self._fn(*self._args, on_closed=self.closed.emit)
        except Exception as e:
            res = e
        self.finished.emit(res)


def _stop_job(rec, on_closed=None):
    """261211-8(영상·음성 SOT §2.1 ⑨): 마감 → (섞기 셈 올림) → 마감 셈 내림(새 녹화가 시작할 수 있다) → 읽기 소리 섞기 → 섞기 셈 내림.
    종전에는 stop() 이 섞기(상한 600초)까지 끝낸 뒤 마감 셈을 내려 새 녹화가 그만큼 늦고, 앱 종료는 섞는 도중 끝났다.
    261211-34(⑨-1): 마감 셈을 내린 뒤 `on_closed(결과)` — 파일 전환의 새 녹화는 여기서 띄운다(섞기 끝을 기다리지 않는다)."""
    from viewer import recorder
    mixing, res, err = False, None, None
    try:
        res = rec.stop(mix=False)          # 261210-5: (저장됨, 글) — 녹화를 안 띄웠으면 None
        recorder.begin_mix()
        mixing = True
    except Exception as e:
        err = e
        raise
    finally:
        recorder.end_stop()
        if on_closed is not None:
            try:
                on_closed(err if err is not None else res)
            except Exception:
                pass
    try:
        mv = getattr(rec, "mix_voice_now", None)
        if res and mv is not None:
            mv(bool(res[0]))
    finally:
        if mixing:
            recorder.end_mix()
    return res


def _reveal_file_bg(path) -> None:
    """261211-25(발표 SOT §9): 탐색기에서 그 파일을 짚어 연다 — 배경 스레드(메인을 막지 않는다, 응답성 SOT). Qt 는 부르지 않는다."""
    import os
    import subprocess
    import threading

    def _job(p=os.path.normpath(str(path))):
        try:
            if os.path.exists(p):
                subprocess.Popen(["explorer", "/select,", p])
            else:
                os.startfile(os.path.dirname(p))        # noqa: S606 — 앱이 저장한 녹화 폴더
        except Exception:
            pass
    threading.Thread(target=_job, name="polypdf-reveal-rec", daemon=True).start()


def stop_rec_bg(rec, done=None, closed=None):
    """녹화 멈춤 한 길 — [멈춤]·파일 바뀜·발표 창 닫기·앱 종료(발표 SOT §9.1). 메인은 기다리지 않는다.
    세는 것은 띄우기 전에(`begin_stop`) — 앱이 끝날 때 `main.py` 의 `wait_stops` 가 마감까지 기다린다.
    261211-34(영상·음성 SOT §2.1 ⑨-1): `closed(결과)` 는 마감이 끝난 그때(섞기 전), `done(결과)` 는 섞기까지 끝난 뒤 — 둘 다 메인에서."""
    from viewer import recorder
    recorder.begin_stop()
    try:
        w = _StopWorker(_stop_job, (rec,))
        if closed is not None:
            w.closed.connect(closed)
        if done is not None:
            w.finished.connect(done)
        run_in_thread(w, _KEEP)
        return w
    except Exception:
        recorder.end_stop()
        raise


def _start_job(rec):
    """앞 녹화의 마감이 끝난 뒤 시작한다 — 두 ffmpeg 가 같은 오디오 장치를 잡지 않게(발표 SOT §9.3 순서)."""
    from viewer import recorder
    recorder.wait_stops()
    return rec.start()


class PresentMixin:
    """MainWindow 에 믹스인되는 녹화·발표 메서드 모음."""

    def _rec_save_dirs(self, path=None) -> list:
        """261210-5(영상·음성 SOT §2.1 ⑥, 사용자 지시): 녹화 저장 폴더 차례 한 길 — 설정 `recording_dir` → 녹화하는 파일이 있는 폴더 →
        책갈피 폴더 → Windows '동영상'(없으면 홈). 메인은 경로만 — 쓸 수 있는지는 녹화기 시작(배경)이 보고 다음 폴더로 옮긴다.
        종전에는 설정이 비면 책갈피 맨 위 폴더(`_folder`)라 하위 폴더 파일 옆에 영상이 없었고 `_folder` 가 없으면 홈이었다."""
        import os
        from PyQt6.QtCore import QStandardPaths
        out = []
        rd = str(self._prefs.get("recording_dir") or "").strip()
        if rd:
            out.append(rd)
        if path:
            out.append(str(Path(path).parent))
        if getattr(self, "_folder", None):
            out.append(str(self._folder))
        out.append(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation) or str(Path.home()))
        seen, uniq = set(), []
        for d in out:
            k = os.path.normcase(os.path.abspath(d))
            if k not in seen:
                seen.add(k); uniq.append(d)
        return uniq

    def _present_record_path(self, path=None):
        """260611-23: 녹화 파일명 = <PDF 파일명>_YYYYMMDD_HHMM_SS.mp4 (발표 파일 기준). 261210-5: 폴더는 `_rec_save_dirs` 첫째."""
        import time as _t
        if path is None and getattr(self, "_present", None) is not None:
            try:
                path = str(self._present._path)
            except Exception:
                path = None
        d = self._rec_save_dirs(path)[0]
        stem = Path(path).stem if path else "polypdf_rec"
        name = f"{stem}_{_t.strftime('%Y%m%d_%H%M_%S')}.mp4"
        # 260628: 같은 초에 다시 시작하면 기존 녹화를 덮어쓰던 문제 → 표준 유일경로 사용.
        from viewer.pathutil import unique_path
        return str(unique_path(Path(d) / name))

    def _on_present_file_changed(self, path):
        """260611-23: 발표 중 다른 파일 시작 → 현재 녹화 종료 후 새 파일로 녹화 재시작.

        260628(B7): 종전에는 `stop()`(최대 8초 대기)을 UI 스레드에서 수행해 **발표 도중
        파일이 바뀌는 순간 화면이 멈출 수 있었다**. 이제 종료는 백그라운드에서 하고
        **완료 시그널을 받은 뒤 새 녹화를 시작**한다(순서는 그대로 보장)."""
        if getattr(getattr(self, "_present", None), "_photo", False):
            self._photo_slide_next_file(path)  # 261104-7(사진 보기 SOT 4.12): 사진 슬라이드쇼는 녹화 하나 — 사진마다 끊지 않는다
            return
        r = getattr(self, "_rec", None)
        if r is None or not r.is_recording():
            return
        self._rec = None
        self._stop_rec_watch()             # 의도된 전환 → 중단 경고 대상 아님
        self._update_rec_buttons()
        self.status.showMessage(tr("녹화 전환 중… (이전 파일 마무리)"), 8000)
        # 261211-34(영상·음성 SOT §2.1 ⑨-1): 새 녹화는 마감 끝(`closed`)에서 — 종전 `done` 은 섞기(상한 600초)까지 기다렸다
        self._stop_rec_bg_counted(r, closed=lambda _res=None, p=path: self._start_rec_after_switch(p))

    def _stop_rec_bg_counted(self, r, closed=None):
        """261211-34(K7): 녹화 멈춤 + 마감 셈(`_rec_stop_pending`, 261211-25) 한 곳 — `stop_rec_bg` 가 예외를 내면 셈을 되돌린다
        (종전 [멈춤]·파일 전환 길은 되돌리지 않아 '폴더를 열까요?' 가 영영 나오지 않았다). 끝나면 `_rec_stopped`."""
        self._rec_stop_pending = getattr(self, "_rec_stop_pending", 0) + 1
        try:
            stop_rec_bg(r, done=self._rec_stopped, closed=closed)
        except Exception:
            self._rec_stop_pending = max(0, self._rec_stop_pending - 1)
            return False
        return True

    def _pres_rec_reset(self):
        """261211-34(K7): 발표를 열 때 — 지난 발표의 저장 목록·묻기 표시를 비운다(지난 마감이 늦게 끝나도 새 발표 위에 묻지 않게)."""
        self._pres_recs = []
        self._pres_ask_folder = False

    def _start_rec_after_switch(self, path):
        """260628(B7): 이전 녹화 마감이 끝난 뒤 새 파일로 녹화 시작 — 261201-16: 시작도 배경(`_rec_start_bg`)."""
        if getattr(self, "_present", None) is None:
            return                          # 그새 발표가 끝났으면 새로 시작하지 않는다
        if getattr(self, "_rec", None) is not None:
            return                          # 그새 사용자가 [녹화] 로 새로 시작했다
        out = self._present_record_path(path)
        rec, ff = self._make_recorder(out)        # 261210-5: 발표 파일은 _present._path 에서(종전 호출 모양 그대로)
        if not ff:
            self._rec = None
            self._update_rec_buttons()
            return
        self._rec_start_bg(rec, out, switch=True)

    def _rec_start_bg(self, rec, out, switch=False):
        """261201-16(영상·음성 SOT §2.1 ① ④): 녹화 시작을 배경에서 — `self._rec` 은 곧바로 이 녹화기(멈춤·닫기가 찾게),
        끝나면 `_after_rec_start`. 그새 멈췄으면 녹화기 잠금이 띄우지 않거나 멈춤 쪽이 끈다."""
        self._rec = rec
        self._rec_starting = rec
        if not switch:
            self.status.showMessage(tr("녹화 준비 중…"))
        run_rec_call(_start_job, rec,
                     done=lambda res, rec=rec, out=out, sw=switch: self._after_rec_start(rec, out, res, sw))

    def _after_rec_start(self, rec, out, res, switch=False):
        if getattr(self, "_rec_starting", None) is rec:
            self._rec_starting = None
        if isinstance(res, Exception):
            res = (False, tr('녹화 시작 실패: {e}').format(e=res))
        ok, msg = res
        if getattr(self, "_rec", None) is not rec:
            return                          # 그새 멈춤·발표 창 닫기·앱 종료 — 그쪽이 stop_rec_bg 를 불렀다
        if not ok:
            self._rec = None
            self.status.clearMessage()
            self._update_rec_buttons()
            if not switch:
                QMessageBox.warning(self, tr("녹화 실패"), msg)
            return
        self._start_rec_watch()            # 260628(B6)
        ra = getattr(self, "read_aloud", None)      # 261210-10: 이미 SAPI 로 읽는 중이면 '녹화에 안 들어감' 알림
        if ra is not None and ra.is_active():
            ra.check_rec_engine()
        out = getattr(rec, "out_path", out)    # 261210-5: 첫 폴더에 못 써 옮겼을 수 있다
        note = getattr(rec, "note", "")
        self.status.showMessage(note + " · " + Path(out).name if note else
                                (tr('녹화 전환: {name}') if switch else tr('녹화 시작: {name}')).format(name=Path(out).name),
                                8000 if note else 3000)
        self._update_rec_buttons()

    def _make_recorder(self, out_path, path=None):
        from viewer.recorder import find_ffmpeg, ScreenRecorder
        ff = find_ffmpeg(self._prefs.get("ffmpeg_path", ""))
        if path is None and getattr(self, "_present", None) is not None:
            path = getattr(self._present, "_path", None)
        return ScreenRecorder(
            ff, out_path,
            audio_mode=self._prefs.get("recording_audio_mode", "mic"),
            mic=self._prefs.get("recording_mic", ""),
            system=self._prefs.get("recording_system", ""),
            fps=30, crf=23, abitrate="192k",
            fallback_dirs=self._rec_save_dirs(str(path) if path else None)[1:]), ff   # 261210-5

    def _rec_stopped(self, res):
        """261210-5(영상·음성 SOT §2.1 ⑦): 멈춤이 끝났을 때 한 곳 — 저장됐으면 상태 줄, 파일이 없으면 알림(조용히 삼키지 않는다)."""
        self._rec_stop_pending = max(0, getattr(self, "_rec_stop_pending", 0) - 1)   # 261211-25
        try:
            if isinstance(res, Exception):
                res = (False, tr('녹화 마무리 실패: {e}').format(e=res))
            if not res:
                return                          # 녹화를 띄우지 않았다(시작 중 멈춤)
            ok, msg = res
            if ok:
                self.status.showMessage(tr('녹화 저장: {name}').format(name=Path(msg).name), 4000)
                self._pres_recs = getattr(self, "_pres_recs", []) + [str(msg)]     # 261211-25: 이번 발표에서 저장한 것
                return
            self.status.clearMessage()
            par = getattr(self, "_present", None) or self
            QMessageBox.warning(par, tr("녹화 저장 실패"), msg)
        finally:
            self._maybe_ask_rec_folder()        # 261211-25: 발표가 닫혔고 마감이 다 끝났으면 묻는다(실패 알림 뒤)

    def _maybe_ask_rec_folder(self):
        """261211-25(발표 SOT §9): 전체화면이 닫혔고(`_pres_ask_folder`) 남은 녹화 마감이 없으면 한 번 — 저장한 녹화가 있을 때만
        '폴더를 열까요?'. 녹화를 안 했거나 모두 실패했으면 묻지 않는다."""
        if not getattr(self, "_pres_ask_folder", False) or getattr(self, "_rec_stop_pending", 0) > 0:
            return
        self._pres_ask_folder = False
        files, self._pres_recs = list(getattr(self, "_pres_recs", [])), []
        if not files:
            return
        last = Path(files[-1])
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("녹화 저장"))
        box.setText((tr("녹화 파일을 저장했습니다: {name}").format(name=last.name) if len(files) == 1 else
                     tr("녹화 파일 {n}개를 저장했습니다. 마지막: {name}").format(n=len(files), name=last.name))
                    + "\n" + tr("저장한 폴더를 열까요?"))
        b_open = box.addButton(tr("폴더 열기"), QMessageBox.ButtonRole.AcceptRole)
        b_no = box.addButton(tr("닫기"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_open)
        box.setEscapeButton(b_no)
        run_modal(box)
        if box.clickedButton() is b_open:
            _reveal_file_bg(last)

    def _update_rec_buttons(self, dead: bool = False):
        """260628: `dead=True` 면 발표 표시등을 **경고색**으로 — 전체화면 발표 중에는
        메인창 상태바가 보이지 않아 B6 경고가 발표자에게 닿지 않기 때문이다(§9.0.1)."""
        if getattr(self, "_present", None) is not None:
            r = getattr(self, "_rec", None)
            self._present.set_recording_state(
                bool(r and r.is_recording()), bool(r and r.is_paused()), dead)

    def _on_record_toggle(self):
        r = getattr(self, "_rec", None)
        if r is not None and r is getattr(self, "_rec_starting", None):
            return                           # 261201-16: 시작하는 중 — 다시 누름은 무시
        if r is not None and r.is_recording():
            if r.is_paused():
                r.resume()
            self._update_rec_buttons()
            return
        # 260611-25: '녹화 테스트' 합격 결과가 없으면 확인(녹화없이 진행/설정진행/취소)
        if not self._prefs.get("recording_test_ok"):
            choice = self._ask_rec_test_gate()
            if choice == "settings":
                self._open_recording_settings()
                return
            if choice != "proceed":          # cancel · 녹화없이 진행 → 녹화 안 함
                return
        # 260611-23: 파일명 기반(<파일>_날짜_시각). 261211-8: 녹화는 발표 창 ● 에서만 시작한다 — 경로는 이 한 길(옛 `_recording_out_path` 지움)
        out = self._present_record_path()
        rec, ff = self._make_recorder(out)
        if not ff:
            QMessageBox.warning(self, tr("녹화 불가"),
                                tr("ffmpeg 를 찾을 수 없습니다. 설정에서 ffmpeg 경로를 지정하세요."))
            self._rec = None
            return
        self._rec_start_bg(rec, out)        # 261201-16: 장치 이름 풀기(ffmpeg 장치 목록)·띄우기는 배경

    def _ask_rec_test_gate(self):
        """260611-25: 녹화 테스트 합격 결과 없을 때 — 녹화없이 진행/설정진행/취소."""
        par = getattr(self, "_present", None) or self
        box = QMessageBox(par)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("녹화 확인"))
        box.setText(tr("'녹화 테스트' 합격 결과가 없습니다.\n어떻게 할까요?"))
        b_no = box.addButton(tr("녹화 없이 진행"), QMessageBox.ButtonRole.AcceptRole)
        b_set = box.addButton(tr("녹화 설정"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(tr("취소"), QMessageBox.ButtonRole.RejectRole)
        run_modal(box)
        c = box.clickedButton()
        if c is b_set:
            return "settings"
        if c is b_no:
            return "noproceed"      # 녹화 없이 시계만 사용
        return "cancel"

    def _open_recording_settings(self):
        """260611-25 → 261025-6(디자인 SOT §2.14): '발표화면 녹화 설정' 창(녹화 테스트 포함)을 바로 띄운다 —
        종전에는 환경설정 전체를 띄우고 녹화 묶음으로 내렸다. [확인] 이면 곧바로 저장."""
        from viewer.widgets.settings_dialog import RecordingSettingsDialog, open_sub_settings
        par = getattr(self, "_present", None) or self
        open_sub_settings(RecordingSettingsDialog, self, par, tr("녹화 설정 저장됨"))

    def _on_record_pause(self):
        r = getattr(self, "_rec", None)
        if r is not None and r.is_recording() and not r.is_paused():
            r.pause()
            self._update_rec_buttons()

    # ===== 260628(발표 SOT B6): 녹화 중단 감시 =============================
    def _start_rec_watch(self):
        """녹화 중 주기적으로 살아 있는지 확인. ffmpeg 가 예기치 않게 죽으면(디스크 가득·
        오디오 장치 분리 등) 종전에는 **아무 표시가 없어 끊긴 줄 모르고 계속 발표**하게 됐다.
        알림은 사용자 선택에 따라 **상태바만** 사용한다(발표 흐름을 끊지 않음)."""
        t = getattr(self, "_rec_watch", None)
        if t is None:
            t = self._rec_watch = QTimer(self)
            t.setInterval(4000)
            t.timeout.connect(self._check_rec_alive)
        if not t.isActive():
            t.start()

    def _stop_rec_watch(self):
        t = getattr(self, "_rec_watch", None)
        if t is not None and t.isActive():
            t.stop()

    def _check_rec_alive(self):
        r = getattr(self, "_rec", None)
        if r is None:                      # 정상 종료됨 — 감시 해제
            self._stop_rec_watch()
            return
        if r.is_recording():               # 일시정지(프로세스 suspend)도 살아 있음으로 본다
            return
        # 여기 도달 = 사용자가 멈추지 않았는데 ffmpeg 가 사라짐
        out = ""
        try:
            out = Path(r.out_path).name
        except Exception:
            pass
        self._rec = None
        tap = getattr(r, "_tap", None)     # 261211-33(영상·음성 SOT §2.1 ⑧): 읽기 소리 받기도 끝낸다 — 놓지 않으면
        if tap is not None:                #   녹화가 아닌데 읽는 소리가 다음 녹화까지 한도 없이 쌓였다(stop 을 부르지 않는 길)
            r._tap = None
            tap.end(None)
        self._stop_rec_watch()
        self._update_rec_buttons(dead=True)     # 260628: 발표 표시등을 경고색으로
        self.status.showMessage(
            tr('⚠ 녹화가 중단되었습니다{v} (디스크 공간·오디오 장치를 확인하세요)').format(v=' — ' + out if out else ''), 15000)

    def _on_record_stop(self):
        r = getattr(self, "_rec", None)
        if r is not None:
            out = r.out_path
            self._stop_rec_watch()         # 260628(B6): 의도된 정지 → 경고 대상 아님
            self._rec = None
            if getattr(self, "_rec_starting", None) is r:
                self._rec_starting = None
            # 261201-16(발표 SOT §9.1): 마감(최대 8+3초)은 배경 — 끝나면 '녹화 저장'
            self.status.showMessage(tr("녹화를 마무리하는 중…"))
            nxt = getattr(self, "_pres_replacing", None)   # 261211-196: 다른 종류의 발표로 바뀌는 중 — 마감 뒤 새 창에서 이어 녹화
            self._stop_rec_bg_counted(r, closed=(lambda _res=None, p=nxt: self._start_rec_after_switch(p)) if nxt else None)   # 261210-5: 파일 확인 뒤 저장·실패 알림 · 261211-34: 셈 한 곳
        self._update_rec_buttons()

    def _start_rec_test(self, done=None):
        """260609-17(F4)/260618-14 녹화 테스트 → 261201-16(영상·음성 SOT §2.1 ⑤): 3초 녹화(`recorder.record_test`)를 배경에서.
        끝나면 합격 결과(`recording_test_ok`)를 기록·저장하고 done(합격, 글) — done 의 위젯이 그새 지워졌으면 부르지 않는다."""
        from viewer import recorder
        p = self._prefs
        run_rec_call(recorder.record_test, p.get("ffmpeg_path", ""), p.get("recording_audio_mode", "mic"),
                     p.get("recording_mic", ""), p.get("recording_system", ""),
                     done=lambda res, d=done: self._rec_test_finished(res, d))

    def _rec_test_finished(self, res, done):
        if isinstance(res, Exception):
            res = (False, str(res))
        ok, msg = res
        self._prefs["recording_test_ok"] = bool(ok)     # 260611-25: 녹화 시작 전 게이트가 본다
        try:
            self._save_settings_now()
        except Exception:
            pass
        if done is None:
            return
        try:
            from PyQt6 import sip
            owner = getattr(done, "__self__", None)
            if isinstance(owner, QObject) and sip.isdeleted(owner):
                return                       # 설정 창이 그새 닫혔다 — 알림은 버린다
            done(ok, msg)
        except RuntimeError:
            pass

    def _on_pen_settings(self):
        # 260611-2: 발표 펜 설정도 본문과 공유되는 동일 다이얼로그 사용 → 양쪽 동시 반영
        self._open_main_pen_settings()

    def _presentation_sibling(self, cur_path: str, direction: int):
        """260609-7: 발표 파일경계용 — 책갈피창 순서의 다음/이전 파일 경로."""
        try:
            files = self.bookmark_tree.all_file_paths() or []
            if not files:
                return None
            norm = [str(Path(f)) for f in files]
            cs = str(Path(cur_path))
            if cs not in norm:
                return None
            j = norm.index(cs) + (1 if direction > 0 else -1)
            if 0 <= j < len(files):
                return files[j]
        except Exception:
            pass
        return None

    def _presentation_bookmarks(self, path: str):
        """260609-12(D3): 발표 상단 페이지 풀다운용 — (page0, 책갈피명) 목록."""
        try:
            import fitz
            d = fitz.open(str(path))
            toc = d.get_toc(simple=True)
            d.close()
            return [(int(p) - 1, str(t)) for (lvl, t, p) in toc if int(p) >= 1]
        except Exception:
            return []

    def _presentation_hyperlinks(self, path: str, page0: int):
        """260609-8: 발표 상단 띠용 — 해당 파일·페이지의 하이퍼링크 목록."""
        try:
            st = self._ensure_hyperlink_store()
            if st and str(path).lower().endswith(".pdf"):
                return st.links_for(path, page0)
        except Exception:
            pass
        return []

    def _presentation_vocab(self, path: str, page0: int):
        """261107-37(발표 SOT §6.2): 발표 쪽의 단어장 밑줄 상자·뜻 풍선 글 — 그 쪽이 보일 때 한 번 부른다(DB 허용).
        무엇을·어떤 글로는 단어장 쪽(단어장 SOT §11.2·§11.3)이 정한다 — 여기는 넘겨만 준다."""
        fn = getattr(self, "vocab_overlay_for", None)
        if fn is None:
            return None
        try:
            return fn(str(path), int(page0))
        except Exception:
            return None

    # ===== 261205-9(발표 SOT §6.5): 우측 패널 공급자 — 무엇을 보이는지는 텍스트 창 SOT §3·§11, 단어장 SOT §11 =====
    def _pres_side_doc(self, path: str):
        """패널 줄을 뽑을 fitz 문서 — 발표 창이 연 그 문서(메인 스레드에서만 쓴다)."""
        w = getattr(self, "_present", None)
        try:
            if w is not None and str(w._path) == str(path):
                return w._doc.doc, bool(getattr(w._doc, "password_protected", False))
        except Exception:
            pass
        mv = getattr(self, "main_view", None)
        try:
            if mv is not None and mv._doc is not None and str(mv.current_file()) == str(path):
                return mv._doc.doc, bool(getattr(mv._doc, "password_protected", False))
        except Exception:
            pass
        return None, True

    def _presentation_side_text(self, path: str, page0: int, done):
        """261205-9(발표 SOT §6.5): 패널 줄 — 텍스트 창과 같은 `TextPageWorker` 인자로 **배경에서** 뽑고 고침을 얹어
        `done(rows, remember)`(rows = `{'text','rect'}`, rect 는 회전 전 쪽 pt, remember = 번역 기억에 남겨도 되나 — 텍스트 창 SOT §11.8).

        261205-18(응답성 SOT §4.4): 도는 일꾼은 **하나** + 기다리는 **마지막 쪽 하나** — 쪽을 빨리 넘기면 기다리던 요청은
        `done(None, False)`(뽑지 않음)로 밀려난다. 도는 것은 끝까지 두어 결과를 쪽 보관에 남긴다(일꾼은 쪽 중간에 멈추지 못한다).
        창을 닫으면 `_pres_side_cancel` 이 세대를 올려 늦게 오는 결과를 버린다."""
        req = (str(path), int(page0), done)
        if getattr(self, "_pres_side_worker", None) is not None:
            old, self._pres_side_pending = getattr(self, "_pres_side_pending", None), req
            if old is not None:
                try:
                    old[2](None, False)
                except Exception:
                    pass
            return
        self._pres_side_start(req)

    def _pres_side_start(self, req):
        """261205-18: 패널 줄 일꾼 하나를 띄운다 — 끝나면 기다리던 마지막 쪽(`_pres_side_next`)."""
        path, page, done = req
        gen = getattr(self, "_pres_side_gen", 0)
        doc, locked = self._pres_side_doc(path)
        if doc is None:
            done([], False)
            return
        from viewer import workers as _wk
        # 261205-32(점검 M6): 인자는 텍스트 창과 같은 도우미 하나 — 규칙을 두 곳에 베끼지 않는다
        kw, _has_layer = self._text_page_worker_args(doc, path, page)
        if kw.get("cached_only"):
            # 261205-32(점검 M7): 색인 중이라 표 인식을 미룬 쪽 — 색인이 끝나면 다시 받는다(_pres_side_after_index)
            if not hasattr(self, "_pres_side_deferred"):
                self._pres_side_deferred = set()
            self._pres_side_deferred.add((str(path), int(page)))
        w = _wk.TextPageWorker(path, page, token=0, **kw)

        def _ok(_pg, rows, _t):
            if gen != getattr(self, "_pres_side_gen", 0):
                return                        # 닫힌 발표 창의 것
            try:
                rows = self._text_store().apply_to_rows(path, page, list(rows or []))
            except Exception:
                rows = list(rows or [])
            done(rows, not locked)

        w.done.connect(_ok)
        w.error.connect(lambda _msg, _t: done([], False) if gen == getattr(self, "_pres_side_gen", 0) else None)
        w.finished.connect(self._pres_side_next)
        self._pres_side_worker = w
        _wk.run_in_thread(w, self._thread_keep)

    def _pres_side_next(self):
        """261205-18: 일꾼이 끝났다 — 기다리던 마지막 쪽이 있으면 띄운다."""
        self._pres_side_worker = None
        req, self._pres_side_pending = getattr(self, "_pres_side_pending", None), None
        if req is not None:
            self._pres_side_start(req)

    def _pres_side_after_index(self):
        """261205-32(점검 M7, 응답성 SOT §4.4): 색인이 끝났다 — 색인 중(cached_only) 받은 패널 쪽을 발표 창이 다시 받게 한다
        (텍스트 창 `_text_tables_deferred` 와 같은 규칙). 발표 창이 없으면 잊는다(다음에 열 때 새로 받는다)."""
        keys = getattr(self, "_pres_side_deferred", None)
        self._pres_side_deferred = set()
        w = getattr(self, "_present", None)
        if not keys or w is None or not hasattr(w, "side_refetch"):
            return
        try:
            w.side_refetch(keys)
        except Exception:
            pass

    def _pres_side_cancel(self):
        """261205-18: 발표 창을 닫았다 — 세대를 올려 늦게 오는 결과를 버리고, 기다리던 것은 지우고, 도는 것은 멈춰 달라고 한다."""
        self._pres_side_gen = getattr(self, "_pres_side_gen", 0) + 1
        self._pres_side_pending = None
        w = getattr(self, "_pres_side_worker", None)
        if w is not None:
            try:
                w.request_cancel()
            except Exception:
                pass

    def _presentation_side_vocab(self, path: str, page0: int):
        """261205-9(발표 SOT §6.5): 패널 '단어장' — 단어장 창과 같은 행·거름·뜻 글(단어장 SOT §11), 단어마다 첫 자리(표시 쪽 pt).
        지금 단어장을 보는 PDF 가 아니거나 단어장이 없으면 None. 쪽이 바뀔 때 한 번(DB 를 읽는다)."""
        try:
            from viewer.pathutil import norm_key
            from viewer.study.study_store import file_key_for
            from viewer.widgets.pres_side_panel import vocab_line
            spdf = getattr(self, "_study_pdf", None)
            if not spdf or norm_key(str(path)) != norm_key(str(spdf)):
                return None
            store = self._study_get_store()
            fkey = file_key_for(spdf)
            if store.vocab_count(fkey) == 0:
                return None
            rows, term_rects = self._study_page_rows(store, fkey, int(page0))
            panel = self.study_panel
            shown = panel.filter_rows(rows)
            first = {}
            for (x0, y0, x1, y1, lm) in self._study_page_rects(int(page0), rows, term_rects):
                first.setdefault(lm, (x0, y0, x1, y1))
            out = []
            for r in shown:
                lm = r.get("lemma")
                try:
                    html = panel.tip_html(r) or ""
                except Exception:
                    html = ""
                out.append({"lemma": lm, "text": vocab_line(lm, html), "rect": first.get(lm)})
            return out
        except Exception:
            return None

    def _on_present_side(self, on: bool):
        """261205-9(발표 SOT §6.5): 띠 '우측 패널' — 다음 발표에도."""
        self._prefs["presentation_side_panel"] = bool(on)
        self._save_settings_now()

    def _on_present_side_opts(self, d):
        """261205-9(§6.5): 패널 내용·글 크기·핀 — 다음 발표에도."""
        try:
            self._prefs["presentation_side_kind"] = str(d.get("kind") or SIDE_KINDS[0])
            self._prefs["presentation_side_font"] = int(d.get("font") or SIDE_FONT_DEFAULT)
            self._prefs["presentation_side_pin"] = bool(d.get("pin"))
        except Exception:
            return
        self._save_settings_now()

    # ===== 261205-31(발표 SOT §6.6): 파일별 보기 기억 — 메모리만(앱이 켜져 있는 동안) =====
    def _pres_view_args(self, path: str) -> dict:
        """발표 창 생성 인자 — 전역 기본값(설정) 위에 그 파일 기억을 얹는다(기억을 써도 설정은 바꾸지 않는다)."""
        p = self._prefs
        d = {"dual_mode": bool(p.get("presentation_dual", False)),
             "facing": bool(p.get("presentation_facing", False)),
             "overlap_pct": int(p.get("presentation_overlap_pct", 10)),
             "vocab": bool(p.get("presentation_vocab", False)),
             "side_panel": bool(p.get("presentation_side_panel", False)),
             "side_kind": str(p.get("presentation_side_kind") or SIDE_KINDS[0]),
             "side_font": p.get("presentation_side_font", SIDE_FONT_DEFAULT),
             "side_pin": bool(p.get("presentation_side_pin", False)),
             "split_mode": None}
        mem = getattr(self, "_pres_view_mem", None)
        m = mem.get(str(path)) if mem else None
        if m:
            mem.move_to_end(str(path))
            for src, dst in (("split", "split_mode"), ("dual", "dual_mode"), ("facing", "facing"),
                             ("overlap", "overlap_pct"), ("vocab", "vocab"), ("side_panel", "side_panel"),
                             ("side_kind", "side_kind"), ("side_font", "side_font"), ("side_pin", "side_pin")):
                if src in m:
                    d[dst] = m[src]
        return d

    def _pres_view_put(self, path: str, st) -> None:
        """발표 창이 그 파일을 떠났다(`viewStateLeft`) — 최근 `PRES_VIEW_MEM_MAX` 파일만."""
        from collections import OrderedDict
        from viewer.widgets.presentation import PRES_VIEW_MEM_MAX
        mem = getattr(self, "_pres_view_mem", None)
        if mem is None:
            mem = self._pres_view_mem = OrderedDict()
        mem.pop(str(path), None)
        mem[str(path)] = dict(st or {})
        while len(mem) > PRES_VIEW_MEM_MAX:
            mem.popitem(last=False)

    def _pres_view_rehome(self, pairs) -> None:
        """이름 변경·이동(`filesRelocated` 한 길, 책갈피창·저장 SOT §4.7.14) — 기억 키를 새 경로로. 복사(옛 \"\")는 그대로."""
        mem = getattr(self, "_pres_view_mem", None)
        if not mem:
            return
        for old, new in pairs or ():
            if old and str(old) in mem:
                mem[str(new)] = mem.pop(str(old))

    def _on_present_vocab(self, on: bool):
        """261107-37(발표 SOT §6.2): 띠 '단어장' — 다음 발표에도."""
        self._prefs["presentation_vocab"] = bool(on)
        self._save_settings_now()

    def _on_present_page_color(self, mode: str):
        """261205-33·-44(발표 SOT §6.7): 띠 '바탕색' — 발표 것만 따로 기억(본화면 바탕색은 그대로, 자동도 그대로 남긴다)."""
        from viewer import page_color as _pcm
        self._prefs["presentation_page_color"] = _pcm.norm_choice(mode)
        self._save_settings_now()

    def _present_again(self, pres, cur, photo) -> bool:
        """261211-196(발표 SOT §6.12, 사용자 지시 '기존 전체화면을 대체'): 발표 창이 떠 있는데 다시 전체 화면 — 같은 종류면 그 창이 새 문서·쪽으로
        넘어간다(시계·녹화·모니터·모드 유지). 종류가 다르면(PDF ↔ 사진) False — 부른 쪽이 닫고 새로 연다."""
        if bool(pres._photo) != bool(photo):
            return False
        from viewer.pathutil import norm_key
        from viewer.widgets.media_overlay import MediaOverlay
        page = self.main_view.current_page()
        for ov in pres.findChildren(MediaOverlay):
            if ov.isVisible():
                ov.close()
        if pres._covers.cover is not None:
            pres._covers.cover.close_cover()          # '발표보기' 는 문서를 보이라는 말이다
        if photo:
            from viewer import video_player
            video_player.release_all(self)
        if norm_key(pres._path) != norm_key(cur):
            pres._switch_file(cur, False)
            pres._go(page)
        else:
            if page not in (pres._shown_pages() or [pres._page]):
                pres._go(page)
            pb = pres.__dict__.get("_polyvid_present")
            if pb is not None and self.__dict__.get("_polyvid_start"):   # 본문 전체 화면 단추 — 그 재생 자리부터 다시
                pb.release()
                pb.sync()
        if pres.isMinimized():
            pres.showFullScreen()
        pres.raise_()
        pres.activateWindow()
        pres.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def _present_replace(self, pres, cur) -> bool:
        """종류가 다른 발표 창을 정식 닫기 길로 닫는다 — 본 창의 문서는 그대로, 녹화 중이었으면 새 창에서 새 파일로 잇는다.
        사용자가 닫지 않기를 고르면 False."""
        if pres._timer_ctl.state != pres._timer_ctl.OFF:      # 닫을지 묻는 창이 그 창 위에 뜬다 — 다른 프로그램 뒤에 숨지 않게
            pres.raise_()
            pres.activateWindow()
        self._pres_replacing = str(cur)
        try:
            return bool(pres.close())
        finally:
            self._pres_replacing = None

    def _on_presentation_closed(self, win=None):
        """발표 창을 닫으면 마지막 파일·페이지를 메인 뷰에 동기화."""
        if win is not None and getattr(self, "_present", None) is not win:
            win.deleteLater()                       # 261211-196: 지금 발표 창이 아니다 — 지금 창의 녹화·상태를 건드리지 않는다
            return
        replacing = getattr(self, "_pres_replacing", None)
        # 260609-17(F4): 녹화 중이면 안전 종료(파일 마감)
        r = getattr(self, "_rec", None)
        if r is not None:                   # 261201-16: 시작하는 중이어도(아직 is_recording 아님) 멈춘다
            self._stop_rec_watch()          # 260628(B6): 의도된 종료
            self._rec = None
            self._rec_starting = None
            self._stop_rec_bg_counted(r)       # 261201-16(발표 SOT §9.1): 마감은 배경 · 261210-5 저장 확인 · 261211-34 셈 한 곳
        # 261211-25(발표 SOT §9): 녹화 폴더 묻기 — 마감이 남았으면 `_rec_stopped` 끝에서, 아니면 닫기가 끝난 뒤
        if not replacing:
            self._pres_ask_folder = True
            QTimer.singleShot(0, self._maybe_ask_rec_folder)
        w = getattr(self, "_present", None)
        self._pres_side_cancel()                # 261205-18(발표 SOT §6.5): 패널 줄 일꾼 — 늦게 오는 결과 버림
        if w is None:
            return
        # 261205-18(응답성 SOT §9.2 '되풀이해 느는 것'): 닫힌 창은 지운다 — 종전에는 F5 마다 숨은 창(쪽 그림 캐시·
        #   우측 패널)이 MainWindow 아래 쌓였다. deleteLater 라 이 closeEvent 가 끝난 뒤 지워진다.
        self._present = None
        try:
            w.deleteLater()
        except Exception:
            pass
        if not self.main_view or replacing or bool(getattr(w, "_photo", False)) != bool(getattr(self, "_photo_mode", False)):   # 261211-202: 그사이 모드가 바뀌었다
            return
        try:
            path = str(w._path)
            page = int(w._page)
            cur = self.main_view.current_file()
            if not cur or str(Path(cur)) != str(Path(path)):
                self._on_bookmark_activated(path, page)   # 파일이 바뀌었으면 로드
            else:
                self.main_view.go_to_page(page)
        except Exception:
            pass

    def _on_pointer_settings(self):
        from viewer.widgets.pointer_settings_dialog import PointerSettingsDialog
        from viewer.widgets.presentation import DEFAULT_POINTERS
        cur = self._prefs.get("presentation_pointers") or DEFAULT_POINTERS
        dlg = PointerSettingsDialog(cur, self._present or self)
        if run_modal(dlg):
            pts = dlg.result_pointers()
            self._prefs["presentation_pointers"] = pts
            self._save_settings_now()
            if self._present is not None:
                self._present.set_pointers(pts)
