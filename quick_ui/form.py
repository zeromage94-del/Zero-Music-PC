"""Generic Qt Quick view of a classic form page (Downloads, Histórico, Configurações).

The classic page's layout tree is walked once and described as nested nodes (rows, columns,
grids, flows, cards and leaf controls). Every leaf control is registered in a WidgetsBridge, so
QML renders the same controls in the same order and acts through the real widgets: nothing is
copied, every option and handler stays exactly where it was, and a setting added later to the
classic page shows up in the QML page without extra work.
"""

from __future__ import annotations

from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QBoxLayout, QCheckBox, QComboBox,
                               QRadioButton,
                               QFrame, QGridLayout, QLabel, QLayout, QLineEdit, QListWidget, QPlainTextEdit,
                               QProgressBar, QScrollArea, QSizePolicy, QTableWidget, QTextEdit, QWidget)

_CARD_NAMES = {'card', 'hero', 'detailsPanel'}


class FormTree:
    """Walks a page and collects ``widgets`` (id -> widget) plus the node tree for QML."""

    def __init__(self, skip: set[int] | None = None):
        self.widgets: dict[str, QWidget] = {}
        self._skip = skip or set()
        self._n = 0

    def _leaf(self, w: QWidget, kind: str, **extra) -> dict:
        self._n += 1
        wid = f'n{self._n}'
        self.widgets[wid] = w
        node = {'t': kind, 'id': wid, 'role': w.objectName() or ''}
        big = 10000   # QWIDGETSIZE_MAX means "no limit"
        if w.maximumWidth() < big:
            node['maxW'] = w.maximumWidth()
        if w.maximumHeight() < big:
            node['maxH'] = w.maximumHeight()
        if w.minimumWidth() == w.maximumWidth() and w.maximumWidth() < big:
            node['fixW'] = w.maximumWidth()
        node.update(extra)
        return node

    def widget(self, w: QWidget) -> dict | None:
        if w is None or id(w) in self._skip:
            return None
        if isinstance(w, QScrollArea):
            return self.widget(w.widget())
        if isinstance(w, QTableWidget):
            return self._leaf(w, 'table')
        if isinstance(w, QListWidget):
            return self._leaf(w, 'list')
        if isinstance(w, (QPlainTextEdit, QTextEdit)):
            return self._leaf(w, 'text', readOnly=bool(w.isReadOnly()))
        if isinstance(w, QLineEdit):
            return self._leaf(w, 'line', password=w.echoMode() == QLineEdit.Password)
        if isinstance(w, QComboBox):
            return self._leaf(w, 'combo')
        if isinstance(w, (QCheckBox, QRadioButton)):
            return self._leaf(w, 'check')
        if isinstance(w, QAbstractButton):
            return self._leaf(w, 'button')
        if isinstance(w, QAbstractSlider):
            return self._leaf(w, 'slider')
        if isinstance(w, QAbstractSpinBox):
            return self._leaf(w, 'spin')
        if isinstance(w, QProgressBar):
            return self._leaf(w, 'progress')
        if isinstance(w, QLabel):
            return self._leaf(w, 'label', wrap=bool(w.wordWrap()))
        lay = w.layout()
        if lay is not None:
            inner = self.layout(lay)
            if inner is None:
                return None
            if isinstance(w, QFrame) and w.objectName() in _CARD_NAMES:
                box = self._leaf(w, 'card')
                box['child'] = inner
                return box
            box = self._leaf(w, 'box')   # plain container: visibility follows the widget
            box['child'] = inner
            return box
        return None   # custom painted widgets (dots, waveforms...) have a QML-side equivalent elsewhere

    def layout(self, lay: QLayout) -> dict | None:
        if isinstance(lay, QGridLayout):
            cells = []
            for i in range(lay.count()):
                item = lay.itemAt(i)
                node = self._item(item)
                if node is None:
                    continue
                r, c, rs, cs = lay.getItemPosition(i)
                cells.append({'row': r, 'col': c, 'rowSpan': rs, 'colSpan': cs, 'node': node})
            return {'t': 'grid', 'cells': cells} if cells else None
        box = isinstance(lay, QBoxLayout)
        kids = []
        for i in range(lay.count()):
            node = self._item(lay.itemAt(i))
            if node is not None:
                # same stretch factor as the classic layout: fills the spare space the same way
                node['stretch'] = lay.stretch(i) if box else 0
                kids.append(node)
        if not kids:
            return None
        if box:
            horiz = lay.direction() in (QBoxLayout.LeftToRight, QBoxLayout.RightToLeft)
            return {'t': 'h' if horiz else 'v', 'kids': kids}
        return {'t': 'flow', 'kids': kids}   # FlowLayout and other custom layouts

    def _item(self, item) -> dict | None:
        if item is None:
            return None
        if item.widget() is not None:
            return self.widget(item.widget())
        if item.layout() is not None:
            return self.layout(item.layout())
        sp = item.spacerItem()
        if sp is not None:
            pol = sp.sizePolicy()
            grow = (QSizePolicy.Expanding, QSizePolicy.MinimumExpanding, QSizePolicy.Ignored)
            expands = pol.horizontalPolicy() in grow or pol.verticalPolicy() in grow
            return {'t': 'stretch' if expands else 'space', 'size': max(sp.sizeHint().width(), sp.sizeHint().height())}
        return None


def build_form(page: QWidget, skip=()) -> FormTree | None:
    tree = FormTree({id(w) for w in skip})
    root = tree.widget(page)
    if root is None:
        return None
    # the page itself is hidden (the QML view replaces it): start below it
    while root.get('t') == 'box' and root.get('child'):
        root = root['child']
    tree.root = root
    return tree
