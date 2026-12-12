'''A wrapper of pdf page engine (e.g. PyMuPDF, pdfminer) to do the following work:

* extract source contents
* clean up blocks/shapes, e.g. elements out of page
* calculate page margin
* parse page structure roughly, i.e. section and column
'''

from abc import (ABC, abstractmethod)
from .BasePage import BasePage
from ..layout.Section import Section
from ..layout.Column import Column
from ..shape.Shape import Hyperlink
from ..shape.Shapes import Shapes
from ..layout.Blocks import Blocks
from ..font.Fonts import Fonts
from ..text.TextSpan import TextSpan
from ..common.share import debug_plot
from ..common import constants
from ..common.Collection import Collection


class RawPage(BasePage, ABC):
    '''A wrapper of page engine.'''

    def __init__(self, page_engine=None):
        ''' Initialize page layout.

        Args:
            page_engine (Object): Source pdf page.
        '''
        BasePage.__init__(self)
        self.page_engine = page_engine
        self.blocks = Blocks(parent=self)
        self.shapes = Shapes(parent=self)


    @abstractmethod
    def extract_raw_dict(self, **settings):
        '''Extract source data with page engine. Return a dict with the following structure:
        ```
            {
                "width" : w,
                "height": h,
                "blocks": [{...}, {...}, ...],
                "shapes" : [{...}, {...}, ...]
            }
        ```
        '''


    @property
    def text(self):
        '''All extracted text in this page, with images considered as ``<image>``.
        Should be run after ``restore()`` data.'''
        return '\n'.join([block.text for block in self.blocks])

    @property
    def raw_text(self):
        '''Extracted raw text in current page. Should be run after ``restore()`` data.'''
        return '\n'.join([block.raw_text for block in self.blocks])


    @debug_plot('Source Text Blocks')
    def restore(self, **settings):
        '''Initialize layout extracted with ``PyMuPDF``.'''
        raw_dict = self.extract_raw_dict(**settings)
        self.blocks.restore(raw_dict.get('blocks', []))
        self.shapes.restore(raw_dict.get('shapes', []))
        return self.blocks


    @debug_plot('Cleaned Shapes')
    def clean_up(self, **settings):
        '''Clean up raw blocks and shapes, e.g.

        * remove negative or duplicated instances,
        * detect semantic type of shapes
        '''
        # clean up blocks first
        self.blocks.clean_up(
            settings['float_image_ignorable_gap'],
            settings['line_overlap_threshold'])
        # clean up shapes
        self.shapes.clean_up(
            settings['max_border_width'],
            settings['shape_min_dimension'])
        return self.shapes


    def process_font(self, fonts:Fonts):
        '''Update font properties, e.g. font name, font line height ratio, of ``TextSpan``.

        Args:
            fonts (Fonts): Fonts parsed by ``fonttools``.
        '''
        # get all text span
        spans = []
        for line in self.blocks:
            spans.extend([span for span in line.spans if isinstance(span, TextSpan)])

        # check and update font name, line height
        for span in spans:
            font = fonts.get(span.font)
            if not font: continue

            # update font properties with font parsed by fonttools
            span.font = font.name
            if font.line_height:
                span.line_height = font.line_height * span.size


    def calculate_margin(self, **settings):
        """Calculate page margin.

        .. note::
            Ensure this method is run right after cleaning up the layout, so the page margin is
            calculated based on valid layout, and stay constant.
        """
        # Exclude hyperlink from shapes because hyperlink might exist out of page unreasonably,
        # while it should always within page since attached to text.
        shapes = Shapes([shape for shape in self.shapes if not isinstance(shape, Hyperlink)])

        # return default margin if no blocks exist
        if not self.blocks and not shapes: return (constants.ITP, ) * 4

        x0, y0, x1, y1 = self.bbox
        u0, v0, u1, v1 = self.blocks.bbox | shapes.bbox

        # margin
        left = max(u0-x0, 0.0)
        right = max(x1-u1-constants.MINOR_DIST, 0.0)
        top = max(v0-y0, 0.0)
        bottom = max(y1-v1, 0.0)

        # reduce calculated top/bottom margin to leave some free space
        top *= settings['page_margin_factor_top']
        bottom *= settings['page_margin_factor_bottom']

        # use normal margin if calculated margin is large enough
        out = (
            min(constants.ITP, round(left, 1)),
            min(constants.ITP, round(right, 1)),
            min(constants.ITP, round(top, 1)),
            min(constants.ITP, round(bottom, 1)))
        from .. import polypdf_fit          # POLYPDF 고침 14: 앱의 여백(본문 글 기준, 1인치 상한 없음)
        return polypdf_fit.margin(self, out)


    def parse_section(self, **settings):
        '''Detect and create page sections.

        .. note::
            - Only two-columns Sections are considered for now.
            - Page margin must be parsed before this step.
        '''
        # bbox
        X0, Y0, X1, _ = self.working_bbox

        # collect all blocks (line level) and shapes
        elements = Collection()
        elements.extend(self.blocks)
        elements.extend(self.shapes)
        if not elements: return

        # POLYPDF 고침 10: 앱이 준 쪽 구역(다단 — 형식 변환 SOT §1.5)이 있으면 그대로
        from .. import polypdf_fit
        regions = polypdf_fit.regions()
        if regions:
            return self._sections_from_regions(regions, elements, (X0, X1), Y0)

        # to create section with collected lines
        lines = Collection()
        sections = []
        def close_section(num_col, elements, y_ref):
            # append to last section if both single column
            if sections and sections[-1].num_cols==num_col==1:
                column = sections[-1][0] # type: Column
                column.union_bbox(elements)
                column.add_elements(elements)
            # otherwise, create new section
            else:
                section = self._create_section(num_col, elements, (X0, X1), y_ref)
                if section:
                    sections.append(section)


        # check section row by row
        pre_num_col = 1
        y_ref = Y0 # to calculate v-distance between sections
        for row in elements.group_by_rows():
            # check column col by col
            cols = row.group_by_columns()
            current_num_col = len(cols)

            # column check:
            # consider 2-cols only
            if current_num_col>2:
                current_num_col = 1

            # the width of two columns shouldn't have significant difference
            elif current_num_col==2:
                u0, v0, u1, v1 = cols[0].bbox
                m0, n0, m1, n1 = cols[1].bbox
                x0 = (u1+m0)/2.0
                c1, c2 = x0-X0, X1-x0 # column width
                w1, w2 = u1-u0, m1-m0 # line width
                f = 2.0
                if not 1/f<=c1/c2<=f or w1/c1<0.33 or w2/c2<0.33:
                    current_num_col = 1

            # process exceptions
            if pre_num_col==2 and current_num_col==1:
                # though current row has one single column, it might have another virtual
                # and empty column. If so, it should be counted as 2-cols
                cols = lines.group_by_columns()
                pos = cols[0].bbox[2]
                if row.bbox[2]<=pos or row.bbox[0]>pos:
                    current_num_col = 2

                # pre_num_col!=current_num_col => to close section with collected lines,
                # before that, further check the height of collected lines
                else:
                    x0, y0, x1, y1 = lines.bbox
                    if y1-y0<settings['min_section_height']:
                        pre_num_col = 1


            elif pre_num_col==2 and current_num_col==2:
                # though both 2-cols, they don't align with each other
                combine = Collection(lines)
                combine.extend(row)
                if len(combine.group_by_columns(sorted=False))==1: current_num_col = 1


            # finalize pre-section if different from the column count of previous section
            if current_num_col!=pre_num_col:
                # process pre-section
                close_section(pre_num_col, lines, y_ref)
                if sections:
                    y_ref = sections[-1][-1].bbox[3]

                # start potential new section
                lines = Collection(row)
                pre_num_col = current_num_col

            # otherwise, collect current lines for further processing
            else:
                lines.extend(row)

        # don't forget the final section
        close_section(current_num_col, lines, y_ref)

        return sections


    @staticmethod
    def _sections_from_regions(regions, elements, h_range:tuple, y_ref:float):
        '''POLYPDF 고침 10 — 앱의 쪽 구역(위→아래, 쪽 전체를 덮음)대로 Section 을 만든다(형식 변환 SOT §1.5).
        요소는 가운데 높이로 구역에(벗어나면 가까운 구역), 다단 구역의 단 경계 = 이웃 단 사이 빈 곳의 가운데(원본 판정과 같이
        단 사이 간격 0 — 단 안 들여쓰기가 그 경계에서 잰 값이라 Word 자리가 맞는다). 단 수 제한 없음. 단 구분선은 `sep`.'''
        X0, X1 = h_range
        groups = [Collection() for _ in regions]
        for e in elements:
            cy = (e.bbox[1] + e.bbox[3]) / 2.0
            k = next((i for i, g in enumerate(regions) if g['y0'] <= cy < g['y1']), None)
            if k is None:
                k = min(range(len(regions)), key=lambda i: min(abs(cy - regions[i]['y0']), abs(cy - regions[i]['y1'])))
            groups[k].append(e)
        # 줄 없이 도형만 든 구역(스캔 그림 조각 등)은 빈 Section 이 되어 다음 구역 쓰기의 doc.paragraphs[-2] 가
        # 없어 그 쪽 전체가 빠졌다(261203-2 스캔 표본) — 그 요소를 가장 가까운 줄 있는 구역으로 옮긴다
        from ..text.Line import Line
        has_line = [any(isinstance(e, Line) for e in els) for els in groups]
        if any(has_line):
            for i, els in enumerate(groups):
                if els and not has_line[i]:
                    j = min((t for t in range(len(groups)) if has_line[t]), key=lambda t: abs(t - i))
                    for e in els:
                        groups[j].append(e)
                    groups[i] = Collection()
        sections = []
        for g, els in zip(regions, groups):
            if not els:
                continue
            cols = g.get('cols') or []
            x0, y0, x1, y1 = els.bbox
            if len(cols) < 2:
                head = bool(g.get('head'))      # POLYPDF 고침 11: 머리 상자 — 테두리 숨긴 1칸 표, 이웃 1단과 합치지 않는다
                if not head and sections and sections[-1].num_cols == 1 and not sections[-1].box:   # 이웃한 1단은 하나로(원본 판정과 같이)
                    column = sections[-1][0]
                    column.union_bbox(els)
                    column.add_elements(els)
                    continue
                column = Column().update_bbox((X0, y0, X1, y1))
                column.add_elements(els)
                section = Section(space=0, columns=[column])
                section.box = head
            else:
                cuts = [X0] + [(a[1] + b[0]) / 2.0 for a, b in zip(cols, cols[1:])] + [X1]
                columns = []
                for a, b in zip(cuts, cuts[1:]):
                    column = Column().update_bbox((a, y0, b, y1))
                    column.add_elements(els)
                    columns.append(column)
                section = Section(space=0, columns=columns)
                section.sep = bool(g.get('sep'))
            # 앞 구역의 요소가 경계를 조금 넘으면 음수 — Word 문단 간격은 0 이상이라 쓰기가 실패했다
            section.before_space = max(0.0, round(y0 - (max(c.bbox[3] for c in sections[-1]) if sections else y_ref), 1))
            sections.append(section)
        return sections


    @staticmethod
    def _create_section(num_col:int, elements:Collection, h_range:tuple, y_ref:float):
        '''Create section based on column count, candidate elements and horizontal boundary.'''
        if not elements: return
        X0, X1 = h_range

        if num_col==1:
            x0, y0, x1, y1 = elements.bbox
            # Note: do not use Column((X0, y0, X1, y1)) directly here. We have to set final bbox
            # per update_bbox to avoid double rotation in case page rotation exists.
            column = Column().update_bbox((X0, y0, X1, y1)) # this is final bbox, must use update_bbox
            column.add_elements(elements)
            section = Section(space=0, columns=[column])
            before_space = y0 - y_ref
        else:
            cols = elements.group_by_columns()
            u0, v0, u1, v1 = cols[0].bbox
            m0, n0, m1, n1 = cols[1].bbox
            u = (u1+m0)/2.0

            column_1 = Column().update_bbox((X0, v0, u, v1))
            column_1.add_elements(elements)

            column_2 = Column().update_bbox((u, n0, X1, n1))
            column_2.add_elements(elements)

            section = Section(space=0, columns=[column_1, column_2])
            before_space = v0 - y_ref

        section.before_space = round(before_space, 1)
        return section
