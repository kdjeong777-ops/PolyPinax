"""설정 저장/복원 (JSON) + 스키마 마이그레이션."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from PyQt6.QtCore import QStandardPaths


CURRENT_SCHEMA = 21

# 260611-91: 배포용 기본값 프로파일 — '설정/스타일'만 담고 개인·머신 항목은 제외.
#   설정 키(이 항목들만 기본값에 포함/초기화 대상):
CONFIG_TOP_KEYS = ["preferences", "render_dpi", "fit_mode", "study_settings",
                   "read_aloud", "capture_mode", "capture_copy", "capture_sizes",
                   "panels_visible", "search_case", "search_regex"]
#   개인(세션) 최상위 키 — 기본값에서 제외, 초기화 시 유지:
PERSONAL_TOP_KEYS = ["favorites", "law_favorites", "recent_folders", "recent_files", "recent_searches",   # 261025-5: 최근 검색어
                     "last_folder", "last_open", "last_main",
                     "screenshots", "screenshots_meta", "capture_last_region"]
#   ★ 260906-6: `last_open`(시작 시 여는 대상·형태, 260906-3 신설)도 개인 항목이다 —
#     빠져 있으면 '기본값으로 초기화' 가 마지막으로 보던 대상을 지운다.
#   머신 종속 환경설정(경로 등) — 기본값에서 제외, 초기화 시 유지:
PERSONAL_PREF_KEYS = {"presentation_title_dir", "presentation_title_pick",   # 261211-175(발표 SOT §6.11): 타이틀 폴더·고른 것
                      "recording_dir", "recording_mic", "recording_system",
                      "ffmpeg_path", "recording_keys",
                      "recording_test_ok",
                      # 261008(다국어 SOT §4): 화면 언어 — 배포 기본값에 넣지 않고(첫 실행 규칙을
                      #   따르게), 설정을 초기화해도 화면 언어는 그대로.
                      "language",
                      # 261008-29(다국어 SOT §3.4): 외부 언어팩 사용 — 이 PC 의 설정 폴더를 가리킨다
                      "external_language_packs",
                      # 261103-2(단어장 SOT §13): PDF 마다의 사전 선택 — 이 PC 의 경로가 키다
                      "dict_file_off", "dict_styles",
                      # 261104-2(사진 보기 SOT 4.7·4.15): 사진 모드 묶음 — 사진 즐겨찾기·최근(이 PC 의 경로)이 들어 있다.
                      #   배포용 기본값에 섞이면 경로가 새고, 초기화로 지워지면 안 된다
                      "picture",
                      # 261205-43(점검 261205-14 M1·261205-39): 사람 이름·이 PC 의 폴더·파일별 답 — 배포 기본값에 섞이면
                      #   받는 PC 의 하이라이트 작성자(`/T`)가 배포자 이름이 되고 경로가 샌다, 초기화로 지워져도 안 된다
                      "annot_author", "startup_path", "shot_save_dir", "patent_save_dir", "transfer_dirs",   # transfer_dirs 261211-231
                      "folder_batch", "ocr_layer_save", "read_ocr_offer",
                      # 261205-54(열람 이력 SOT §6): 이력 이름(사람 이름)·켬 — 배포 기본값에 섞이지 않고 초기화로 지워지지 않는다
                      "read_history",
                      # 261207-1(단어장 SOT §13, 마스터 §8.2.0 '새 경로 키는 함께'): 단어장 폴더 위치 — 이 PC 의 경로
                      "glossary_dir",
                      # 261211-57(노트 SOT §2·§15.1): 노트 켬·내보내기 폴더(이 PC 의 경로) — 배포 기본값에 섞이지 않고 초기화로 지워지지 않는다
                      "notes"}
# 261205-43: 묶음 설정 안의 개인 값 — 묶음의 나머지(하위 폴더·건너뛰기 등)는 배포 기본값에 남기고 이 칸만 뺀다/지킨다
PERSONAL_PREF_SUBKEYS = {"convert_folder": ("dest_dir",)}

# 261211-231(책갈피창·저장 SOT §4.7.14): 폴더·파일 경로를 쥔 설정 — 앱에서 폴더 이름을 바꾸면 `follow_paths` 가 새 자리로 고친다.
#   ★ 새 경로 설정은 여기에도 넣는다(검사 test_saved_folders_follow_261220.py)
PATH_PREF_KEYS = ("recording_dir", "shot_save_dir", "patent_save_dir", "glossary_dir", "presentation_title_dir",
                  "startup_path", "ffmpeg_path")
PATH_PREF_SUBKEYS = {"convert_folder": ("dest_dir",), "notes": ("export_dir",), "vprinter": ("default_dir",),
                     "picture": ("bizcard_folder", "warp_backup_dir", "warp_dir", "unzip_dir", "share_dir")}
PATH_PRESET_KEYS = {"merge_presets": ("cover_template", "toc_template", "divider_template")}   # 다단 스타일의 Word 양식


def follow_paths(prefs: dict, to) -> None:
    """설정(`preferences`) 안의 경로를 `to(경로)`(새 경로 — 해당 없으면 그대로)로 고친다. 빈 값·없는 키는 그대로(261211-231).
    묶음(dict)은 제자리에서 고치지 않고 바꿔 끼운다 — 열린 환경설정 창이 같은 묶음을 들고 '바뀌었나' 를 견준다."""
    def fixed(d, keys):
        got = {k: to(d[k]) for k in keys if isinstance(d.get(k), str) and d[k].strip()}
        return dict(d, **got) if any(d[k] != v for k, v in got.items()) else d
    prefs.update({k: v for k, v in fixed(prefs, PATH_PREF_KEYS).items() if k in PATH_PREF_KEYS})
    for g, keys in PATH_PREF_SUBKEYS.items():
        if isinstance(prefs.get(g), dict):
            prefs[g] = fixed(prefs[g], keys)
    for g, keys in PATH_PRESET_KEYS.items():
        if prefs.get(g):
            prefs[g] = [fixed(d, keys) if isinstance(d, dict) else d for d in prefs[g]]
    if prefs.get("transfer_dirs"):                       # 최근 옮긴 폴더 — PDF 모드·사진 모드 것
        prefs["transfer_dirs"] = [to(p) for p in prefs["transfer_dirs"]]
    pic = prefs.get("picture")
    if isinstance(pic, dict) and pic.get("transfer_dirs"):
        prefs["picture"] = dict(pic, transfer_dirs=[to(p) for p in pic["transfer_dirs"]])

# 260628(보안감사): API 키 등 **비밀 값** — 마스터 SOT §8.2.0 의 3중 규칙 대상.
#   ① 저장 시 DPAPI 암호화, ② 마이그레이션 백업에서 제거, ③ 배포용 기본값에서 제외.
#   ★ ③ 이 특히 중요: default_settings.json 은 사용자가 프로그램과 **함께 배포**하는
#     파일이라, 키가 섞이면 받는 사람 전원에게 유출된다.
SECRET_PREF_KEYS = {"anthropic_api_key", "law_oc", "kcsc_key", "kipo_signkey",
                    "stdict_key", "onterm_key"}
DEFAULT_PROFILE_NAME = "default_settings.json"


def _map_secrets(data: dict, fn) -> dict:
    """`preferences` 안의 비밀 키에 fn 을 적용한 **사본**을 반환(원본 비변경).

    ★ 원본 dict 를 제자리 변경하면 메모리의 키가 암호문으로 바뀌어 API 호출이 깨진다."""
    if not isinstance(data, dict):
        return data
    prefs = data.get("preferences")
    if not isinstance(prefs, dict):
        return data
    hit = [k for k in SECRET_PREF_KEYS if isinstance(prefs.get(k), str) and prefs.get(k)]
    if not hit:
        return data
    out = dict(data)
    new_prefs = dict(prefs)
    for k in hit:
        try:
            new_prefs[k] = fn(new_prefs[k])
        except Exception:
            pass
    out["preferences"] = new_prefs
    return out


def _encrypt_secrets(data: dict) -> dict:
    from viewer import secure_store
    return _map_secrets(data, secure_store.protect_text)


def _decrypt_secrets(data: dict) -> dict:
    from viewer import secure_store
    return _map_secrets(data, secure_store.unprotect_text)


def _strip_secrets(data: dict) -> dict:
    """비밀 값을 **제거**한 사본(백업·배포용 기본값에 사용)."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    prefs = out.get("preferences")
    if isinstance(prefs, dict):
        out["preferences"] = {k: v for k, v in prefs.items() if k not in SECRET_PREF_KEYS}
    return out


_DIR_OVERRIDE = None     # 261009-19: 색인 자식 프로세스(Qt 앱 이름이 없다)가 부모의 설정 폴더를 그대로 쓰게
_LOCAL_DIR_OVERRIDE = None   # 261114-23: 개발 실행이 옛 이름 도구 자료 폴더(%LOCALAPPDATA%\PolyPDF)를 함께 쓸 때
PORTABLE = False         # 261009-22(마스터 §14.9): 휴대용(무설치) 모드 — exe 옆 `PolyPDF.portable` 이 있으면 main.py 가 켠다
from viewer.branding import PORTABLE_MARKER, OLD_PORTABLE_MARKERS, APP_ID as _APP_ID   # 261114-8: 이사 판부터 PolyPinax.portable(옛 표식도 안다)


def has_portable_marker(base) -> bool:
    b = Path(base)
    return any((b / m).exists() for m in OLD_PORTABLE_MARKERS)


def portable_dir(base, profile: str = ""):
    """261009-22(마스터 §14.9): `base`(exe 폴더) 옆에 휴대용 표식(`PORTABLE_MARKER`, 옛 이름 표식도)이 있으면 데이터 폴더 `<base>\\Data`
    (시험 프로필이면 `Data-<프로필>`)를, 없거나 **쓸 수 없으면** None(그때는 %APPDATA% — 부르는 쪽이 알린다)."""
    try:
        b = Path(base)
        if not has_portable_marker(b):
            return None
        d = b / ("Data-" + profile if profile else "Data")
        d.mkdir(parents=True, exist_ok=True)
        probe = d / ".write_test"
        probe.write_text("1", encoding="utf-8")
        probe.unlink()
        return d
    except Exception:
        return None


def local_data_dir() -> Path:
    """이 PC 에만 두는 도구 자료(사용자 tessdata·ant 등) 폴더 — 휴대용이면 데이터 폴더 안, 아니면 %LOCALAPPDATA%\\PolyPDF."""
    if PORTABLE:
        return settings_dir()
    if _LOCAL_DIR_OVERRIDE is not None:
        return Path(_LOCAL_DIR_OVERRIDE)      # 261114-23: 개발 실행이 옛 이름 폴더를 함께 쓸 때(main.dev_profile_dirs)
    import os
    return Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / _APP_ID     # 261114-8: 이사 판부터 PolyPinax(main 이 옮긴다)


def settings_dir() -> Path:
    if _DIR_OVERRIDE is not None:
        return Path(_DIR_OVERRIDE)
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    p = Path(base)
    p.mkdir(parents=True, exist_ok=True)
    return p


def app_base_dir() -> Path:
    """실행 파일(또는 개발 시 패키지 루트) 디렉터리 — 배포용 기본값 파일 위치."""
    import sys
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def default_profile_path() -> Path:
    return app_base_dir() / DEFAULT_PROFILE_NAME


def load_default_profile() -> Optional[dict]:
    """프로그램 폴더에 동봉된 기본값 프로파일(있으면). 배포자가 만들어 함께 배포."""
    p = default_profile_path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def extract_distributable_defaults(settings: dict, name: str = "기본값") -> dict:
    """현재 설정에서 '배포 가능한 기본값'(설정·스타일)만 추출 — 개인·머신 항목 제외."""
    out = {"profile_name": name,
           "schema_version": int(settings.get("schema_version", CURRENT_SCHEMA))}
    for k in CONFIG_TOP_KEYS:
        if k in settings:
            out[k] = settings[k]
    prefs = dict(out.get("preferences") or {})
    for pk in PERSONAL_PREF_KEYS:
        prefs.pop(pk, None)
    for pk, subs in PERSONAL_PREF_SUBKEYS.items():      # 261205-43: 묶음 안의 개인 칸
        if isinstance(prefs.get(pk), dict):
            prefs[pk] = {k: v for k, v in prefs[pk].items() if k not in subs}
    # ★ 260628(보안): API 키는 **무조건 제외**. 이 파일은 프로그램과 함께 배포되므로
    #   키가 섞이면 배포본을 받는 사람 전원에게 유출된다. SOT §8.2.0 규칙 ③.
    for sk in SECRET_PREF_KEYS:
        prefs.pop(sk, None)
    out["preferences"] = prefs
    return out


def merge_reset(current: dict, profile: Optional[dict]) -> dict:
    """초기화용 병합: 개인·머신 항목은 현재값 유지, 설정·스타일은 profile(없으면 공장값)로.
    profile 에 없는 설정 키는 제거 → load() 가 하드코딩 기본값을 채운다(공장 초기화)."""
    profile = profile or {}
    out = dict(current)
    cur_prefs = dict(current.get("preferences") or {})
    new_prefs = dict(profile.get("preferences") or {})
    for k in PERSONAL_PREF_KEYS:          # 머신 경로 등은 유지
        if k in cur_prefs:
            new_prefs[k] = cur_prefs[k]
    for pk, subs in PERSONAL_PREF_SUBKEYS.items():      # 261205-43: 묶음 안의 개인 칸은 지금 값 유지
        cur = cur_prefs.get(pk)
        if isinstance(cur, dict) and any(s in cur for s in subs):
            grp = dict(new_prefs.get(pk) or {}) if isinstance(new_prefs.get(pk), dict) else {}
            for s in subs:
                if s in cur:
                    grp[s] = cur[s]
            new_prefs[pk] = grp
    for k in CONFIG_TOP_KEYS:
        if k == "preferences":
            out["preferences"] = new_prefs
        elif k in profile:
            out[k] = profile[k]
        else:
            out.pop(k, None)
    out["schema_version"] = CURRENT_SCHEMA
    return out


def settings_path(name: str = "settings.json") -> Path:
    return settings_dir() / name


def peek_pref(key: str, name: str = "settings.json"):
    """261008(다국어 SOT §3.6): `preferences.<key>` 만 **읽기 전용**으로 꺼낸다.

    시작 때 창을 만들기 전에 화면 언어를 정하려고 쓴다. `load()` 는 스키마가 오르면 백업을 쓰고
    마이그레이션하므로 여기서 부르면 그 일을 두 번 하게 된다 — 파싱만 하고, 실패하면 None.
    앱 이름(`setApplicationName`)을 정한 **뒤**에 불러야 올바른 폴더를 본다(마스터 §14.2.1)."""
    try:
        from viewer import bg_write
        d = json.loads(bg_write.read_text(settings_path(name)))      # 261108-15: 맡겨 둔 쓰기가 있으면 그 글
        prefs = d.get("preferences") if isinstance(d, dict) else None
        return prefs.get(key) if isinstance(prefs, dict) else None
    except Exception:
        return None


def _migrate_v1_to_v2(d: dict) -> dict:
    d.setdefault("render_dpi", 192)
    d["schema_version"] = 2
    return d


def _migrate_v2_to_v3(d: dict) -> dict:
    d.setdefault("recent_folders", [])
    d["schema_version"] = 3
    return d


def _migrate_v3_to_v4(d: dict) -> dict:
    """v1.5.0: panels_visible + fit_mode 추가. history 항목의 page_index 기본값 보정."""
    d.setdefault("panels_visible", {
        "search_results": True,
        "bookmark_history": True,
        "search_history": True,
        "screenshots": True,
    })
    # 261008(다국어 SOT §5): 맞춤 모드는 내부 키('page' 등). 옛 화면 문구 값('쪽 맞춤')은
    #   MainView.normalize_fit 가 읽을 때 바꾼다 — 여기서는 비었을 때의 기본값만.
    d.setdefault("fit_mode", "page")
    d["fit_mode"] = d.get("fit_mode") or "page"
    # 옛 history 항목에 page_index 가 없으면 0
    hist = d.get("history", {})
    for stack in ("bookmark", "search"):
        for item in hist.get(stack, []):
            if "page_index" not in item or item.get("page_index") is None:
                item["page_index"] = 0
    d["schema_version"] = 4
    return d


def _migrate_v4_to_v5(d: dict) -> dict:
    """v1.5.1: 사용자 설정 추가 — 시작 시 작업 복원/마지막 페이지/히스토리·스크린샷 한도."""
    prefs = d.setdefault("preferences", {})
    prefs.setdefault("restore_session", True)        # 시작 시 기존 작업 복원
    prefs.setdefault("restore_last_page", True)      # 마지막 페이지(False=첫 페이지)
    prefs.setdefault("history_max", 30)              # 책갈피·검색 히스토리 한도
    prefs.setdefault("screenshot_max", 30)           # 스크린샷 한도
    d["schema_version"] = 5
    return d


def _migrate_v5_to_v6(d: dict) -> dict:
    """v1.5.2: 히스토리·스크린샷 시작 시 복원 토글."""
    prefs = d.setdefault("preferences", {})
    prefs.setdefault("restore_history", True)        # 책갈피·검색 히스토리 복원
    prefs.setdefault("restore_screenshots", False)   # 폐지 키(260906-3 — 읽지 않음), 남는 값은 False 하나(261205-68)
    d["schema_version"] = 6
    return d


def _migrate_v6_to_v7(d: dict) -> dict:
    """v1.6.1: 즐겨찾기 (favorites) 키 추가."""
    d.setdefault("favorites", [])
    d.setdefault("law_favorites", [])     # 260616-6: 법령·고시 즐겨찾기
    d["schema_version"] = 7
    return d


def _migrate_v7_to_v8(d: dict) -> dict:
    """v1.6.2: 히스토리 기능 제거 + 검색결과/스크린샷 2단 세로 레이아웃.

    - `history` 키 제거 (선택 목록 히스토리 + 검색 히스토리 패널 삭제).
    - `panels_visible` 의 bookmark_history / search_history 키 제거.
    - `preferences.history_max`, `restore_history` 제거 (스크린샷만 남음).
    - `screenshots_meta` 신규 추가 (스크린샷 카드별 원본 PDF + 페이지 메타. 빈 리스트 기본값).
    - 이전 `screenshots` (PNG 경로 리스트) 는 호환 보존.
    """
    d.pop("history", None)
    pv = d.get("panels_visible", {})
    pv.pop("bookmark_history", None)
    pv.pop("search_history", None)
    d["panels_visible"] = pv
    prefs = d.get("preferences", {})
    prefs.pop("history_max", None)
    prefs.pop("restore_history", None)
    d["preferences"] = prefs
    d.setdefault("screenshots_meta", [])
    d["schema_version"] = 8
    return d


def _migrate_v8_to_v9(d: dict) -> dict:
    """v1.6.4: 스크린샷 PDF 저장 옵션 + 카드 검색어 메타.

    - screenshots_meta 각 항목에 src_query 키가 없으면 None.
    - preferences.pdf_save_show_query/filename/pageno 기본값 False.
    idempotent: 이미 v9 인 dict 를 다시 통과시켜도 안전.
    """
    for m in d.get("screenshots_meta", []):
        m.setdefault("src_query", None)
    prefs = d.setdefault("preferences", {})
    prefs.setdefault("pdf_save_show_query", False)
    prefs.setdefault("pdf_save_show_filename", False)
    prefs.setdefault("pdf_save_show_pageno", False)
    d["schema_version"] = 9
    return d


def _migrate_v9_to_v10(d: dict) -> dict:
    """260606-25: 패널 툴바 재설계 — 이제 [뷰어모드]/[기능] 핵심 UI 이므로
    옛 기본값(숨김)을 1회 강제로 '보이기'로 올림. idempotent."""
    prefs = d.setdefault("preferences", {})
    prefs["show_panel_toolbar"] = True
    d["schema_version"] = 10
    return d


def _migrate_v10_to_v11(d: dict) -> dict:
    """260610-1: 파일 경계 이동(cross_file_nav)을 1회 강제 켜기.

    구버전(기본 OFF 시절) 앱이 종료 시 메모리의 옛 False 를 다시 저장해,
    설정 파일에 True 를 넣어도 다음 실행에서 False 로 되살아나는 좀비 상태가
    있었음(사용자 환경 실증). v9→v10 의 show_panel_toolbar 와 같은 방식으로
    1회 강제 True — 이후 사용자가 끄면 그 선택은 유지됨. idempotent."""
    prefs = d.setdefault("preferences", {})
    prefs["cross_file_nav"] = True
    d["schema_version"] = 11
    return d


def _migrate_v11_to_v12(d: dict) -> dict:
    """261021-5(마스터 §8.2, 입력 SOT §3.2): 파일 '저장' 이 Ctrl+S 를 갖는다 — 스크린샷 PDF 저장은 Ctrl+Alt+S.

    단축키 설정 창은 [확인] 때 모든 키를 저장하므로 옛 기본값 Ctrl+S 가 남아 있으면 새 저장과 겹친다
    (Qt 는 겹친 키를 둘 다 듣지 않는다). 값이 정확히 옛 기본값일 때만 옮긴다. idempotent."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict) and str(sc.get("save_shots_pdf", "")).replace(" ", "").lower() == "ctrl+s":
        sc["save_shots_pdf"] = "Ctrl+Alt+S"
    d["schema_version"] = 12
    return d


# 261107-4(입력 SOT §3.2.3): v13 에 새로 생긴 단축키 id 와 기본 키 — 사용자가 이미 다른 id 에 준 키와 겹치면 비운다
NEW_KEYS_V13 = {"save_as": "F12", "copy_path": "Ctrl+Shift+C", "new_folder": "Ctrl+Shift+N", "reveal": "Alt+Shift+R",
                "info": "Alt+Enter", "fav_add_file": "Ctrl+D", "crop": "Ctrl+Shift+X", "new_page": "Ctrl+Enter",
                "add_bookmark": "Ctrl+B", "hyperlink": "Ctrl+K", "ocr_read": "Ctrl+Alt+O",
                "settings": "Ctrl+,",   # 261107-12: 환경설정 열기
                "mode_pdf": "Alt+1", "mode_photo": "Alt+2"}   # 261107-18: PDF·사진 모드로


def _key_norm(k) -> str:
    return str(k or "").replace(" ", "").lower()


def _migrate_v12_to_v13(d: dict) -> dict:
    """261107-4(마스터 §8.2, 입력 SOT §3.2.3): 경로 복사가 Ctrl+Shift+C 를 갖는다 — 클립보드로 복사는 Ctrl+Alt+C.

    v12 와 같은 까닭(단축키 창은 [확인] 때 모든 키를 저장)으로 값이 **정확히 옛 기본값**일 때만 옮긴다(사용자 결정
    '기본값을 쓰던 사람만'). 새 키가 사용자가 다른 id 에 둔 키와 같으면 그 새 id 를 비운다 — 사용자 키를 빼앗지 않는다. idempotent."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict):
        if _key_norm(sc.get("clipboard_save")) == "ctrl+shift+c":
            sc["clipboard_save"] = "Ctrl+Alt+C"
        used = {_key_norm(v) for k, v in sc.items() if k not in NEW_KEYS_V13 and v}
        for sid, key in NEW_KEYS_V13.items():
            if sid not in sc and _key_norm(key) in used:
                sc[sid] = ""
    d["schema_version"] = 13
    return d


# 261115-8(입력 SOT §3.2.4): v14 에 새로 생긴 단축키 — v13 과 같은 규칙(사용자가 다른 id 에 준 키와 겹치면 비운다)
NEW_KEYS_V14 = {"bm_expand_all": "Ctrl+Shift+]", "bm_collapse_all": "Ctrl+Shift+["}


def _migrate_v13_to_v14(d: dict) -> dict:
    """261115-8(마스터 §8.2, 입력 SOT §3.2.4): 책갈피 모두 펼치기·접기 키 — 사용자 키를 빼앗지 않는다. idempotent."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict):
        used = {_key_norm(v) for k, v in sc.items() if k not in NEW_KEYS_V14 and v}
        for sid, key in NEW_KEYS_V14.items():
            if sid not in sc and _key_norm(key) in used:
                sc[sid] = ""
    d["schema_version"] = 14
    return d


# 261128-14(입력 SOT §3.2.1, 사용자 지시 '보기를 더 많이 사용하므로'): 보기 탭 Ctrl+Shift+1~9 → Ctrl+1~9, 선 1~5 Ctrl+1~5 → Ctrl+Shift+1~5
SWAP_V15 = dict([(sid, ("Ctrl+Shift+%d" % i, "Ctrl+%d" % i)) for i, sid in enumerate(
    ("view_single", "toggle_split", "view_text", "view_study", "view_search", "view_shot", "view_law", "view_kipo", "view_kcsc"), 1)]
    + [("draw_pen_%d" % i, ("Ctrl+%d" % i, "Ctrl+Shift+%d" % i)) for i in range(1, 6)])


def _apply_key_moves(sc: dict, move: dict, exclude=()) -> None:
    """261211-82 K31(입력 SOT §3.2.1): 키를 옮기는 판(v15·v18·v20) 공용 — `move` = {id: 새 키}(값이 정확히 옛 기본값인 id 만).
    새 키가 남는 키(옮기지 않는 id 의 키)와 같으면 그 id 는 옛 키에 남고, **그 옛 키도 남는 키가 된다** — 바뀜이 없을 때까지
    다시 판정한다. 종전엔 옮길 id 를 모두 판정에서 빼, 뒤 id 가 막혀 남아도 앞 id 가 그 키로 옮겨 가 겹쳤다. `exclude` 는 판정에서 뺄 id(새 id)."""
    pending = dict(move)
    while True:
        kept = {_key_norm(v) for k, v in sc.items() if k not in pending and k not in exclude and v}
        blocked = [sid for sid, new in pending.items() if _key_norm(new) in kept]
        if not blocked:
            break
        for sid in blocked:
            pending.pop(sid)
    for sid, new in pending.items():
        sc[sid] = new


def _migrate_v14_to_v15(d: dict) -> dict:
    """261128-14: 보기 탭 키와 선 1~5 키를 맞바꾼다 — 단축키 창은 [확인] 때 모든 키를 저장하므로 값이 **정확히 옛 기본값**인
    id 만 새 기본값으로. 새 키가 맞바꾸지 않는 다른 id 에 사용자가 둔 키와 같으면 그 id 는 그대로 둔다(사용자 키를 빼앗지 않는다). idempotent."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict):
        move = {sid: new for sid, (old, new) in SWAP_V15.items() if _key_norm(sc.get(sid)) == _key_norm(old)}
        _apply_key_moves(sc, move)                   # 261211-82 K31
    d["schema_version"] = 15
    return d


def _migrate_v15_to_v16(d: dict) -> dict:
    """261203-5(텍스트 창 SOT §11.5, 사용자 결정 '한 번 켜고 이후 기억'): 텍스트 창 번역의 기본이 켬으로 바뀌었다 —
    종전 기본(꺼짐)으로 저장된 `text_translate` 를 **한 번** 켬으로. 판 16 뒤로는 사용자가 끈 것을 그대로 둔다. idempotent."""
    pr = d.get("preferences")
    if isinstance(pr, dict) and "text_translate" in pr:
        pr["text_translate"] = True
    d["schema_version"] = 16
    return d


# 261204-18(입력 SOT §3.2.5): v17 에 새로 생긴 단축키 — v13·v14 와 같은 규칙(사용자가 다른 id 에 준 키와 겹치면 비운다)
NEW_KEYS_V17 = {"goto_page": "Ctrl+G",
                "text_highlight": "Ctrl+Alt+H"}   # 261204-9(입력 SOT §3.2.3): 하이라이트 — 같은 판(1.1.2-beta.1)이라 v17 에 함께


def _migrate_v16_to_v17(d: dict) -> dict:
    """261204-18(마스터 §8.2, 입력 SOT §3.2.5): 쪽 번호로 가기 Ctrl+G, 261204-9(입력 SOT §3.2.3): 하이라이트 Ctrl+Alt+H
    — 사용자 키를 빼앗지 않는다. idempotent."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict):
        used = {_key_norm(v) for k, v in sc.items() if k not in NEW_KEYS_V17 and v}
        for sid, key in NEW_KEYS_V17.items():
            if sid not in sc and _key_norm(key) in used:
                sc[sid] = ""
    d["schema_version"] = 17
    return d


# 261204-26(입력 SOT §3.2.6, 사용자 결정 'Word 처럼'): 파일 열기 Ctrl+O ↔ 폴더 열기 Ctrl+Shift+O 맞바꿈, 새 키 둘
SWAP_V18 = {"open_folder": ("Ctrl+O", "Ctrl+Shift+O"), "open_file": ("Ctrl+Shift+O", "Ctrl+O")}
NEW_KEYS_V18 = {"close_file": "Ctrl+W", "help": "F1"}


def _migrate_v17_to_v18(d: dict) -> dict:
    """261204-26(마스터 §8.2, 입력 SOT §3.2.6): ① 열기 키 맞바꿈 — v15 처럼 값이 **정확히 옛 기본값**인 id 만 새 기본값으로,
    새 키가 맞바꾸지 않는 다른 id 에 사용자가 둔 키와 같으면 그 id 는 그대로. ② 새 id 는 사용자가 다른 id 에 그 키를 줬으면 비운다
    (v13·v14·v17 규칙 — 사용자 키를 빼앗지 않는다). idempotent."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict):
        move = {sid: new for sid, (old, new) in SWAP_V18.items() if _key_norm(sc.get(sid)) == _key_norm(old)}
        _apply_key_moves(sc, move, exclude=NEW_KEYS_V18)   # 261211-82 K31
        used = {_key_norm(v) for k, v in sc.items() if k not in NEW_KEYS_V18 and v}
        for sid, key in NEW_KEYS_V18.items():
            if sid not in sc and _key_norm(key) in used:
                sc[sid] = ""
    d["schema_version"] = 18
    return d


def _migrate_v18_to_v19(d: dict) -> dict:
    """261207-2(릴리스 SOT §14.5 '옛 이름 읽기', 마스터 §8.2, 점검 261205-99 F3·U2): 옛 판에서 손으로 넣어 보관된 옛 저장소
    (`branding.OLD_REPO`, 1.1.1 까지)가 남은 `update_repo` 는 비운다 — 그대로면 새 판을 못 본다. 다른 저장소는 그대로. idempotent."""
    from viewer.branding import OLD_REPO
    prefs = d.get("preferences")
    if isinstance(prefs, dict):
        v = prefs.get("update_repo")
        if isinstance(v, str) and v.strip().lower() == OLD_REPO.lower():
            prefs["update_repo"] = ""
    d["schema_version"] = 19
    return d


# 261211-70(입력 SOT §3.2.1, 사용자 지시): 보기 탭에 노트 Ctrl+3 — 텍스트·단어장·검색 하나씩 밀고 캡처창(view_shot)은 기본 키 없음
SHIFT_V20 = {"view_text": ("Ctrl+3", "Ctrl+4"), "view_study": ("Ctrl+4", "Ctrl+5"), "view_search": ("Ctrl+5", "Ctrl+6")}
NEW_KEYS_V20 = {"view_note": "Ctrl+3"}


def _migrate_v19_to_v20(d: dict) -> dict:
    """261211-70(마스터 §8.2): 값이 정확히 옛 기본값인 id 만 새 기본값으로, 새 키가 옮기지 않는 다른 id 의 사용자 키와 같으면 그대로(v15 규칙).
    `view_shot` 이 옛 기본값 Ctrl+6 이면 빈 키(단축키 없음), 사용자가 정한 다른 키면 그대로. 새 id `view_note` 의 Ctrl+3 이
    아직 다른 id 에 남아 있으면 비운다(v13 규칙). idempotent."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict):
        if _key_norm(sc.get("view_shot")) == _key_norm("Ctrl+6"):
            sc["view_shot"] = ""
        move = {sid: new for sid, (old, new) in SHIFT_V20.items() if _key_norm(sc.get(sid)) == _key_norm(old)}
        _apply_key_moves(sc, move)                   # 261211-82 K31: 뒤 id 가 막히면 앞 id 도 남는다(겹침 없음)
        used = {_key_norm(v) for k, v in sc.items() if k not in NEW_KEYS_V20 and v}
        for sid, key in NEW_KEYS_V20.items():
            if sid not in sc and _key_norm(key) in used:
                sc[sid] = ""
    d["schema_version"] = 20
    return d


NEW_KEYS_V21 = {"nav_back": "Alt+Left", "nav_forward": "Alt+Right", "command_find": "Ctrl+Shift+P"}


def _migrate_v20_to_v21(d: dict) -> dict:
    """261211-207·-213(입력 SOT §3.2.8·§3.2.9): 뒤로·앞으로·명령 찾기 — 사용자가 이미 다른 id 에 준 키면 새 id 를 비운다(v13 규칙)."""
    sc = (d.get("preferences") or {}).get("shortcuts")
    if isinstance(sc, dict):
        used = {_key_norm(v) for k, v in sc.items() if k not in NEW_KEYS_V21 and v}
        for sid, key in NEW_KEYS_V21.items():
            if sid not in sc and _key_norm(key) in used:
                sc[sid] = ""
    d["schema_version"] = 21
    return d


def _migrate(d: dict) -> dict:
    try:                                  # 261205-89(점검 261205-86 U2): 손으로 고친 파일의 "17" 같은 글자도
        v = int(d.get("schema_version", 1))
    except (TypeError, ValueError):
        v = 1
    if v < 2:
        d = _migrate_v1_to_v2(d)
    if v < 3:
        d = _migrate_v2_to_v3(d)
    if v < 4:
        d = _migrate_v3_to_v4(d)
    if v < 5:
        d = _migrate_v4_to_v5(d)
    if v < 6:
        d = _migrate_v5_to_v6(d)
    if v < 7:
        d = _migrate_v6_to_v7(d)
    if v < 8:
        d = _migrate_v7_to_v8(d)
    if v < 9:
        d = _migrate_v8_to_v9(d)
    if v < 10:
        d = _migrate_v9_to_v10(d)
    if v < 11:
        d = _migrate_v10_to_v11(d)
    if v < 12:
        d = _migrate_v11_to_v12(d)
    if v < 13:
        d = _migrate_v12_to_v13(d)
    if v < 14:
        d = _migrate_v13_to_v14(d)
    if v < 15:
        d = _migrate_v14_to_v15(d)
    if v < 16:
        d = _migrate_v15_to_v16(d)
    if v < 17:
        d = _migrate_v16_to_v17(d)
    if v < 18:
        d = _migrate_v17_to_v18(d)
    if v < 19:
        d = _migrate_v18_to_v19(d)
    if v < 20:
        d = _migrate_v19_to_v20(d)
    if v < 21:
        d = _migrate_v20_to_v21(d)
    return d


def load(name: str = "settings.json") -> dict:
    from viewer import bg_write
    p = settings_path(name)
    if not bg_write.exists(p):
        base = {
            "schema_version": CURRENT_SCHEMA,
            "recent_folders": [],
            "render_dpi": 192,
            "fit_mode": "page",
            "panels_visible": {
                "search_results": True, "screenshots": True,
            },
            "screenshots_meta": [],
        }
        # 260611-91: 첫 실행 시 동봉된 배포용 기본값이 있으면 그 설정·스타일로 시작
        prof = load_default_profile()
        if prof:
            for k in CONFIG_TOP_KEYS:
                if k in prof:
                    base[k] = prof[k]
        # 260628: 첫 실행 경로도 동일하게 복호화 통과(배포 프로파일엔 비밀 값이 없어야
        #   정상이지만, 구 프로파일이 남아 있어도 일관되게 처리 — SOT §8.2.0).
        return _decrypt_secrets(_migrate(base))
    try:
        raw = bg_write.read_text(p)              # 261108-15: 맡겨 둔 쓰기가 있으면 그 글
        d = json.loads(raw)
        if not isinstance(d, dict):
            raise ValueError("최상위가 객체가 아님")
    except Exception as e:
        # 261025-8(마스터 §8.2.0 '안전 저장'): 읽지 못한 파일을 그대로 두면 다음 save() 가 기본값으로
        #   덮어써 즐겨찾기·스타일·키를 말없이 잃는다 — 옆 이름으로 옮겨 남기고 까닭을 error.log 에.
        _keep_broken(p, e)
        return {
            "schema_version": CURRENT_SCHEMA,
            "recent_folders": [],
            "render_dpi": 192,
            "fit_mode": "page",
            "screenshots_meta": [],
        }
    _remember_newer(name, d)
    # 260611-90: 프로그램 업데이트로 스키마가 올라가면, 마이그레이션 전 원본을 1회 백업.
    #   (혹시 모를 마이그레이션 결함으로부터 즐겨찾기·스타일 등 사용자 설정 보호)
    try:
        old_v = int(d.get("schema_version", 1))
    except Exception:
        old_v = 1
    if old_v < CURRENT_SCHEMA:
        try:
            bak = p.with_name(p.stem + f".v{old_v}.bak.json")
            if not bak.exists():
                # 260628(보안): 백업에는 비밀 값을 남기지 않는다(구: raw 원문 그대로 복사 →
                #   평문 시절 키가 .bak 에 영구 잔존). SOT §8.2.0 규칙 ②.
                bak.write_text(
                    json.dumps(_strip_secrets(d), ensure_ascii=False, indent=2),
                    encoding="utf-8")
        except Exception:
            pass
    # 260628(보안): 저장된 비밀 값은 DPAPI 복호화해 메모리에서는 평문으로 사용.
    #   마커 없는 구버전 평문은 그대로 통과하며, 다음 save() 때 자동 암호화된다.
    return _decrypt_secrets(_migrate(d))


def save(data: dict, name: str = "settings.json") -> None:
    p = settings_path(name)
    data.setdefault("schema_version", CURRENT_SCHEMA)
    # 260628(보안): 비밀 값은 DPAPI 로 감싸 저장. ★ 사본에만 적용(원본을 바꾸면
    #   메모리의 키가 암호문이 되어 API 호출이 깨진다). SOT §8.2.0.
    payload = _keep_newer(name, _encrypt_secrets(data))
    try:
        text = json.dumps(payload, ensure_ascii=False, indent=2)
    except Exception:
        return
    # 261108-15(응답성 SOT §6): 쓰기는 배경 줄 — tmp·fsync·os.replace·잠김 다시·실패 기록은 `bg_write._write`
    #   (종전 `_write_atomic` 을 메인에서 60곳이 불렀다). 앱 종료 전 `bg_write.flush()`(main.py).
    from viewer import bg_write
    bg_write.submit(p, text, fsync=True)


# ── 새 판 앱이 쓴 설정 파일 (261211-53, 릴리스 SOT §2.4 ③④ · 마스터 §8.2) ──
#   베타를 깔았다 옛 판으로 되돌리면 옛 앱이 새 판 파일을 읽는다. 옛 앱의 저장 페이로드는 새로 만든 dict 이고(`_build_settings_payload`)
#   preferences 는 허용 목록(`_apply_prefs`)이라, 그대로 저장하면 새 판이 넣은 키가 사라지고 판이 `CURRENT_SCHEMA` 로 낮아졌다.
#   읽을 때 그 파일의 원문 dict 를 기억해 두고, 저장할 때 **이 앱이 넣지 않은 키**(맨 위·preferences 한 단계)를 원문 값 그대로 되살리고
#   판은 그 파일의 판으로 둔다. 이 앱이 아는 키는 이 앱 값이 이긴다. 같은 판·옛 판 파일에는 하지 않는다 — 옮기기(`_migrate`)가 지운 키를 되살리지 않게.
_NEWER: dict = {}


def _schema_of(d) -> int:
    try:
        return int(d.get("schema_version", 1))
    except (TypeError, ValueError, AttributeError):
        return 1


def _remember_newer(name: str, d: dict) -> None:
    v = _schema_of(d)
    if v > CURRENT_SCHEMA:
        if name not in _NEWER:
            _log_error("[settings] newer schema %d > %d — unknown keys kept" % (v, CURRENT_SCHEMA))
        _NEWER[name] = json.loads(json.dumps(d))     # 깊은 사본 — 읽은 쪽이 고쳐도 원문은 그대로
    else:
        _NEWER.pop(name, None)


def _keep_newer(name: str, payload: dict) -> dict:
    src = _NEWER.get(name)
    if not src:
        return payload
    out = dict(payload)
    for k, v in src.items():
        if k not in out:
            out[k] = v
    sp, op = src.get("preferences"), out.get("preferences")
    if isinstance(sp, dict) and isinstance(op, dict):
        op = dict(op)
        for k, v in sp.items():
            if k not in op:
                op[k] = v
        out["preferences"] = op
    out["schema_version"] = max(_schema_of(src), _schema_of(out))
    return out


def bizcard_enabled(pic) -> bool:
    """261211-94(명함 SOT §5.27 '사용 체크'): 환경설정 `PolyCardex :: 주소록` 사용 체크 — `picture.bizcard_on`.
    값이 없으면 명함 폴더가 정해져 있거나 명함 자료(`bizcard.db`)가 있을 때 켬(이미 명함을 쓰던 사람은 업그레이드 뒤에도 그대로 —
    옮겨 쓰는 단계 없음). 261211-94 덧(종합 점검): 폴더 없이 '명함 OCR 관리' 로만 들이던 사람은 폴더 조건만으로는 꺼져 그 줄이 사라졌다."""
    pic = pic if isinstance(pic, dict) else {}
    if "bizcard_on" in pic:
        return bool(pic.get("bizcard_on"))
    if str(pic.get("bizcard_folder") or "").strip():
        return True
    try:
        from viewer.bizcard.store import db_path
        return db_path().is_file()                  # 이 PC 의 자료 폴더(로컬 디스크) — 파일 하나 stat
    except Exception:
        return False


# ── 명함 창과 본 뷰어가 함께 바꾸는 값 (명함찾기 SOT §5.24.9, 261120-17) ──
#   명함 프로그램(따로 뜬 프로세스)이 이 값만 설정 파일에 쓰고, 본 뷰어는 저장할 때 자기가 바꾸지 않은 이 값을 파일 쪽으로 따른다.
SHARED_PICTURE_KEYS = ("bizcard_folder", "phone_country")
SHARED_TOP_KEYS = ("theme",)                   # preferences 바로 아래 값 — 명함 환경설정 '테마'(261128-28, 본 뷰어와 같은 키)


def shared_picture(prefs: dict) -> dict:
    """prefs 의 picture 묶음에서 공유 값만(기준값으로 기억해 둔다)."""
    pic = (prefs or {}).get("picture") if isinstance(prefs, dict) else None
    pic = pic if isinstance(pic, dict) else {}
    out = {k: pic.get(k) for k in SHARED_PICTURE_KEYS}
    out.update({k: (prefs or {}).get(k) if isinstance(prefs, dict) else None for k in SHARED_TOP_KEYS})
    return out


def set_picture_prefs(values: dict, name: str = "settings.json") -> None:
    """설정 파일의 picture 묶음에서 공유 값만 바꾼다(다른 값은 파일 그대로) — 명함 환경설정 창. 테마는 preferences 바로 아래(SHARED_TOP_KEYS)."""
    data = load(name)
    pr = data.get("preferences")
    if not isinstance(pr, dict):
        pr = data["preferences"] = {}
    pic = pr.get("picture")
    if not isinstance(pic, dict):
        pic = pr["picture"] = {}
    for k, v in values.items():
        if k in SHARED_PICTURE_KEYS:
            pic[k] = v
        elif k in SHARED_TOP_KEYS:
            pr[k] = v
    save(data, name)


def merge_shared_picture(prefs: dict, base: dict, name: str = "settings.json") -> dict:
    """본 뷰어가 저장하기 직전 — 공유 값마다, 메모리 값이 기준과 같고(이 프로세스는 바꾸지 않음) 파일 값이 기준과 다르면
    (명함 창이 바꿈) 파일 값을 메모리 prefs 에 넣는다. 새 기준값을 돌려준다."""
    disk = peek_pref("picture", name)
    disk = disk if isinstance(disk, dict) else {}
    pic = prefs.get("picture")
    if not isinstance(pic, dict):
        pic = prefs["picture"] = {}
    base = base or {}
    for k in SHARED_PICTURE_KEYS:
        if k in disk and disk.get(k) != base.get(k) and pic.get(k) == base.get(k):
            pic[k] = disk.get(k)
    for k in SHARED_TOP_KEYS:                        # 테마 — 같은 규칙(261128-28)
        dv = peek_pref(k, name)
        if dv is not None and dv != base.get(k) and prefs.get(k) == base.get(k):
            prefs[k] = dv
    return shared_picture(prefs)


ERROR_LOG_NAME = "error.log"       # main.ERROR_LOG_NAME 과 같은 파일(마스터 §14.7.3 안전망)
ERROR_LOG_MAX = 1_000_000           # main.ERROR_LOG_MAX 와 같은 규칙 — 넘으면 비우고 새로


def _log_error(text: str) -> None:
    import time
    try:
        log = settings_dir() / ERROR_LOG_NAME
        mode = "w" if log.exists() and log.stat().st_size > ERROR_LOG_MAX else "a"
        with open(log, mode, encoding="utf-8") as f:
            f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n\n")
    except Exception:
        pass


def _keep_broken(p: Path, err) -> None:
    """261025-8: 읽지 못한 설정 파일을 `<이름>.broken-<시각>` 으로 옮겨 남긴다(지우지 않는다)."""
    import time
    dest = p.with_name(p.name + ".broken-" + time.strftime("%y%m%d-%H%M%S"))
    try:
        size = p.stat().st_size
        p.replace(dest)
        where = str(dest)
    except Exception as e2:     # noqa: BLE001
        size, where = -1, f"옮기지 못함({type(e2).__name__})"
    _log_error(f"[설정 읽기 실패] {p.name} {type(err).__name__}: {' '.join(str(err).split())[:200]} "
               f"크기={size} → {where} (기본값으로 시작)")
