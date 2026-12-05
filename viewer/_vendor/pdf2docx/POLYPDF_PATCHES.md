# pdf2docx — PolyPDF 가 가져와 고친 판

- 원본: pdf2docx **0.5.13** (PyPI 2026-05-01, MIT — `LICENSE`), 휠 SHA-256
  `a293e9e78d89b12a4a43fcefba1346de220681c3daf20b8a7d3e1fce77f0fe97`.
- 규칙·까닭: `형식 변환 작업 계획서.md` §4.1 (PolyPDF 작업 폴더, 공개 저장소 밖).
- 다시 받을 때: 같은 판의 휠을 받아 SHA-256 을 대조하고, 아래 고침을 다시 적용한 뒤 `test_convert_*` 를 돌린다.

| # | 파일 | 고친 것 | 까닭 | 검사 |
| --- | --- | --- | --- | --- |
| 1 | `common/algorithm.py` | 맨 위 `import cv2` 를 뺀다 | opencv 없이 불러지게(그 함수를 실제로 쓰는 길은 고침 7 — 처음에는 아무도 안 부른다고 잘못 읽었다) | `test_convert_docx_261014` (opencv 없이 import) |
| 2 | `image/ImagesExtractor.py` `_rotate_image` | opencv `warpAffine` → Pillow `rotate(각도, expand=True)` | 같은 반시계·회전 상자·검정 바탕 — opencv 없이 회전한 그림 | `test_convert_docx_261014` (회전한 그림) |
| 3 | `converter.py` `parse_pages`·`make_docx` | 설정 `progress(했음, 전체, 글) -> bool`, False 면 `ConversionCancelled` | 진행창·취소 | `test_convert_docx_261014` (취소) |
| 4 | `gui/` | 지움 | tkinter 창 — 앱에 필요 없다 | — |
| 6 | `table/TableBlock.py` `make_docx`·`_CachedTable`, `table/Cell.py` 합친 뒤 | python-docx 표를 대리 개체로 감싸 칸 목록(`_cells`)을 처음 한 번 만들어 끝까지 쓴다(합친 뒤에도 — 남은 칸의 격자 자리는 그대로) | `table.cell()` 이 부를 때마다 표 전체 칸 목록을 새로 만들어 큰 표 한 쪽이 몇 분씩 걸렸다(실측 51×44 칸 표 한 쪽: 4분 넘게 → 6.0초, Word 로 찍은 화면 픽셀 같음) | `test_convert_docx_261014` G |
| 5 | `page/RawPageFitz.py` `_preprocess_text`·`_preprocess_images` | 보이는 글이 없고 보이지 않는 글만 있는 쪽은 그 글을 쓰고 그 쪽 그림은 뺀다(쪽 단위 `ocr=2`) | 원본 `ocr` 설정은 문서 전체 하나 — 디지털·스캔이 섞인 문서의 스캔 쪽 OCR 층이 버려졌다 | `test_convert_docx_261014` D |
| 8 | 새 `polypdf_fit.py`, `converter.py` `parse_pages`, `text/Lines.py` `parse_line_break`, `text/TextBlock.py` `parse_horizontal_spacing`·`make_docx`, `text/TextSpan.py` `_set_text_format`, `text/Line.py` `make_docx`, `text/Char.py`·`text/TextSpan.py` 글자 거르기, `common/docx.py` `set_char_spacing` | 앱이 거는 걸이(`polypdf_fit.HOOK`)가 있으면: 편집 가능의 줄 끝 끊기를 앱의 쪽 계획으로(이어지는 줄만 잇고 사이 빈칸도), 블록 줄 간격을 '정확히'(원본 줄 간격), 원본 줄 수 안에 들게 자간 → 줄 간격 → 글자 크기, 설치 안 된 글꼴 이름은 바탕/맑은 고딕(굵기는 이름에서도), XML 에 못 넣는 제어 문자는 지우지 않고 '�'(앱의 다른 변환과 같게), 자간 값은 정수 트윕. 걸이가 없으면 원본 그대로 | 변환이 원본 쪽을 지키게(261113-3 사용자 지시 — 별첨4 Word 71쪽 → 48쪽, 형식 변환 SOT §1.2) | `test_convert_pagefit_261113` D·F |
| 7 | `image/ImagesExtractor.py` `detect_svg_contours`, `common/algorithm.py` `inner_contours`·`_label`·`_bboxes` | 회색·이진화를 numpy 로, 윤곽 층(겉·구멍·구멍 안)을 연결 성분(전경 8방향·배경 4방향, 행 구간 union-find)과 맞닿은 관계로 — opencv `findContours(RETR_TREE)` 0~2층과 같은 상자 | 쪽에 대각선·곡선이 있으면 `shape/Paths.py` 가 부른다 — 배포본에 opencv 가 없어 실제 지침 PDF 변환이 실패했다(261014-30 표본 시험) | `test_convert_docx_261014` H (cv2 를 막고 대각선·곡선 쪽 변환, 칸 안 내용 상자) |
| 9 | `page/RawPageFitz.py` `_preprocess_text`, `polypdf_fit.py` `fix_raw` | 글자층 사전(`rawdict`)을 걸이(`HOOK.fix_raw`)로 손본다 — 앱은 수식 표지 조각을 제 줄 조각 사이(가로 차례)에 넣고, 수식 자리에서 갈린 같은 높이 줄을 하나로(`math_eq.merge_token_lines`). 걸이가 없으면 그대로 | 형식 변환 SOT §1.4(261202-2) — 수식을 지우고 넣은 표지가 내용 흐름 끝에 따로 들어가, pdf2docx 가 표지마다 문단을 끊고 글 차례가 어긋났다 | `test_convert_math_261202` (C 글과 수식이 한 문단에 차례대로) |
| 10 | `page/RawPage.py` `parse_section`·`_sections_from_regions`, `page/Pages.py`(구역 판정 전 `begin_page`), `layout/Section.py` `sep`, `layout/Sections.py`(단 수 `>=2`), `polypdf_fit.py` `regions` | 걸이의 쪽 계획에 구역(다단)이 있으면 원본 구역 판정 대신 그 구역대로 Section — 요소는 가운데 높이로 구역에, 단 경계 = 단 사이 빈 곳 가운데(단 간격 0), 단 구분선 `w:sep`, 구역 위 간격 0 이상, 줄 없이 도형만 든 구역의 요소는 가까운 줄 있는 구역으로(빈 Section 이 쪽 쓰기를 깨뜨림), 단 수 제한 없음. 구역이 없으면 원본 판정 그대로 | 형식 변환 SOT §1.5(261203-2) — 원본 판정은 2단·너비 비율·줄 길이 조건이 맞아야 해 문제지(단마다 짧은 줄·수식)를 1단으로 보고 두 단 줄을 섞었다 | `test_convert_columns_261203` A·G |
| 11 | `page/RawPage.py` `_sections_from_regions`, `layout/Section.py` `box`·`_make_box`·`store`·`restore` | 구역에 `head`(머리 상자)가 있으면 그 Section 에 `box` 를 달고 이웃 1단과 합치지 않는다. 쓸 때 테두리 숨긴 1×1 표(`w:tblBorders` 모두 `nil`, 칸 여백 0, 너비 = 단 너비, tblPr 자식은 스키마 차례) 칸 안에 블록을 쓰고 칸의 빈 첫 문단은 지우고, 표 뒤에 작은 문단 하나(다음 구역의 `doc.paragraphs[-2]` 가 본문 문단이게). `head` 가 없으면 고침 10 그대로 | 형식 변환 SOT §1.5 머리 상자(261204-21) — 2단 쪽 맨 위 제목·초록은 원본에서 테두리 숨긴 1칸 표 | `test_convert_headbox_261204` B |
| 12 | `image/ImagesExtractor.py` `extract_images`·`_original_bytes` | 홀로 놓인 그림(겹친 그림 없음)이 회전 없고 투명 마스크·CMYK 없이 jpg·png 이면 풀어 다시 쓴 PNG 대신 원본 바이트(`doc.extract_image`) | 형식 변환 SOT §1.8(261205-49, 사용자 지시 '그림은 원문의 그림을 그대로') — jpg 사진이 큰 PNG 로 다시 쓰였다 | `test_convert_picture_261205` A |
