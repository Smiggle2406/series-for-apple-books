__license__ = 'GPL v3'
__copyright__ = '2026, Smiggle2406'

from calibre.gui2 import error_dialog
from calibre.gui2.actions import InterfaceAction


class AppleSeriesAction(InterfaceAction):
    name = 'Series for Apple Books'
    action_spec = ('Apple series', None, 'Make the selected books stack as a series in Apple Books', None)
    action_type = 'current'
    dont_add_to = frozenset(['context-menu-device', 'toolbar-device', 'menubar-device'])

    def genesis(self):
        self.qaction.setIcon(get_icons('images/icon.png', self.name))  # noqa: F821 (calibre provides get_icons)
        self.qaction.triggered.connect(self.show_dialog)

    def location_selected(self, loc):
        self.qaction.setEnabled(loc == 'library')

    def show_dialog(self):
        ids = list(self.gui.library_view.get_selected_ids())
        if not ids:
            return error_dialog(self.gui, 'No books selected',
                'Select the books in one series, or just one of them, then click Apple series again.', show=True)
        from calibre_plugins.series_for_apple_books.dialog import SeriesDialog
        SeriesDialog(self.gui, self.gui.current_db.new_api, ids).exec()
