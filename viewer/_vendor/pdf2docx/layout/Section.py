# -*- coding: utf-8 -*-

'''Section of Page.

In most cases, one section per page. But in case multi-columns page, sections are used 
to distinguish these different layouts.

.. note::
    Currently, support at most two columns.

::

    {
        'bbox': (x0,y0,x1,y1)
        'num_cols': 1,
        'space': 0,
        'columns': [{
            ... # column properties
        }, ...]
    }
'''

from docx.enum.section import WD_SECTION
from ..common.docx import set_columns
from ..common.Collection import BaseCollection
from .Column import Column


class Section(BaseCollection):
    
    def __init__(self, space:int=0, columns:list=None, parent=None):
        """Initialize Section instance.

        Args:
            space (int, optional): Space between adjacent columns. Defaults to 0.
            columns (list, optional): A list of Column instances. Defaults to None.
            parent (Sections, optional): Parent element. Defaults to None.
        """
        self.space = space
        self.before_space = 0.0
        self.sep = False        # POLYPDF 고침 10: 단 구분선(w:sep — 형식 변환 SOT §1.5)
        self.box = False        # POLYPDF 고침 11: 머리 상자 — 테두리 숨긴 1칸 표로 쓴다(형식 변환 SOT §1.5)
        super().__init__(columns, parent)
    

    @property
    def num_cols(self): return len(self)


    def store(self):
        '''Store parsed section layout in dict format.'''
        return {
            'bbox'   : tuple([x for x in self.bbox]),
            'num_cols'   : self.num_cols,
            'space'  : self.space,
            'before_space'  : self.before_space,
            'box'    : self.box,
            'columns': super().store()
        }
    

    def restore(self, raw:dict):
        '''Restore section from source dict.'''
        # bbox is maintained automatically based on columns
        self.space = raw.get('space', 0)   # space between adjacent columns
        self.before_space = raw.get('before_space', 0)   # space between adjacent columns
        self.box = bool(raw.get('box', False))

        # get each column
        for raw_col in raw.get('columns', []):
            column = Column().restore(raw_col)
            self.append(column)

        return self


    def parse(self, **settings):
        '''Parse section layout.'''
        for column in self: column.parse(**settings)        
        return self
    

    def make_docx(self, doc):
        '''Create section in docx. 

        Args:
            doc (Document): ``python-docx`` document object
        '''
        # set section column
        section = doc.sections[-1]
        width_list = [c.bbox[2]-c.bbox[0] for c in self]
        set_columns(section, width_list, self.space)
        if self.sep and len(width_list) > 1:          # POLYPDF 고침 10
            from docx.oxml.ns import qn
            section._sectPr.xpath('./w:cols')[0].set(qn('w:sep'), '1')

        if self.box and len(self) == 1:                # POLYPDF 고침 11
            self._make_box(doc, width_list[0])
            return

        # add create each column
        for column in self:
            # column break to start new column
            if column != self[0]: 
                doc.add_section(WD_SECTION.NEW_COLUMN)

            # make doc
            column.make_docx(doc)


    def _make_box(self, doc, width):
        '''POLYPDF 고침 11 — 머리 상자(형식 변환 SOT §1.5): 테두리 숨긴 1×1 표(테두리 모두 nil, 칸 여백 0, 너비 = 단 너비)
        칸 안에 그 단의 블록을 쓰고, 표 뒤에 작은 문단 하나(다음 구역 위 간격을 다는 doc.paragraphs[-2] 가 본문 문단이게).'''
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt
        from ..common.docx import reset_paragraph_format, delete_paragraph
        from ..common import constants
        table = doc.add_table(rows=1, cols=1)
        table.autofit = False
        tblPr = table._tbl.tblPr
        def put(parent, tag, **attrs):
            for old in parent.findall(qn(tag)):
                parent.remove(old)
            el = OxmlElement(tag)
            for k, v in attrs.items():
                el.set(qn(k), str(v))
            parent.append(el)
            return el
        tw = int(round(width * 20))
        put(tblPr, 'w:tblW', **{'w:w': tw, 'w:type': 'dxa'})
        put(tblPr, 'w:tblInd', **{'w:w': 0, 'w:type': 'dxa'})
        borders = put(tblPr, 'w:tblBorders')
        for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
            b = OxmlElement('w:' + side)
            b.set(qn('w:val'), 'nil')
            borders.append(b)
        put(tblPr, 'w:tblLayout', **{'w:type': 'fixed'})
        mar = put(tblPr, 'w:tblCellMar')
        for side in ('top', 'left', 'bottom', 'right'):
            m = OxmlElement('w:' + side)
            m.set(qn('w:w'), '0')
            m.set(qn('w:type'), 'dxa')
            mar.append(m)
        # tblPr 자식 차례는 스키마대로(어긋나면 Word 가 '읽을 수 없는 내용'으로 본다)
        order = ['tblStyle', 'tblpPr', 'tblOverlap', 'bidiVisual', 'tblStyleRowBandSize', 'tblStyleColBandSize', 'tblW', 'jc',
                 'tblCellSpacing', 'tblInd', 'tblBorders', 'shd', 'tblLayout', 'tblCellMar', 'tblLook', 'tblCaption', 'tblDescription']
        kids = list(tblPr)
        for k in kids:
            tblPr.remove(k)
        kids.sort(key=lambda e: order.index(e.tag.split('}')[1]) if e.tag.split('}')[1] in order else len(order))
        for k in kids:
            tblPr.append(k)
        cell = table.cell(0, 0)
        cell.width = Pt(width)
        first = cell.paragraphs[0]
        self[0].make_docx(cell)
        if len(cell.paragraphs) > 1:
            delete_paragraph(first)
        p = doc.add_paragraph()
        reset_paragraph_format(p, Pt(constants.MIN_LINE_SPACING))