"""Virtualized application cards; serialize only the rows requested by Qt Quick."""

from collections import OrderedDict

from PySide6.QtCore import QAbstractListModel, Qt

from udeck.i18n import render


class CardListModel(QAbstractListModel):
    entry_role = int(Qt.ItemDataRole.UserRole) + 1
    cache_limit = 512

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []
        # Qt Quick can request the same role several times while laying out a
        # delegate.  Rendering a row walks every nested value and translates
        # marked messages, so retain the immutable QVariant map until the row
        # or language changes.
        self._rendered = OrderedDict()
        self.by_id = {}
        self.language = 'en'

    def roleNames(self):
        return {self.entry_role: b'entry'}

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.entries)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and 0 <= index.row() < len(self.entries) and role == self.entry_role:
            row = index.row()
            value = self._rendered.get(row)
            if value is None:
                value = render(self.entries[row], self.language)
                self._rendered[row] = value
                self._rendered.move_to_end(row)
                if len(self._rendered) > self.cache_limit:
                    self._rendered.popitem(last=False)
            else:
                self._rendered.move_to_end(row)
            return value
        return None

    def set_entries(self, entries, language):
        if entries != self.entries:
            self.beginResetModel()
            self.entries = entries
            self._rendered.clear()
            self.by_id = {}
            for index, entry in enumerate(entries):
                self.by_id.setdefault(entry['id'], index)
            self.language = language
            self.endResetModel()
        elif language != self.language:
            self.language = language
            self._rendered.clear()
            if self.entries:
                self.dataChanged.emit(self.index(0), self.index(len(self.entries) - 1), [self.entry_role])

    def item(self, identifier):
        index = self.by_id.get(identifier)
        return self.data(self.index(index), self.entry_role) if index is not None else {}

    def update_entry(self, index, entry):
        """Replace one row and invalidate only its serialized QVariant map."""
        if not 0 <= index < len(self.entries) or self.entries[index] == entry:
            return False
        self.entries[index] = entry
        self._rendered.pop(index, None)
        model_index = self.index(index)
        self.dataChanged.emit(model_index, model_index, [self.entry_role])
        return True
