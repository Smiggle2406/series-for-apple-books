__license__ = 'GPL v3'
__copyright__ = '2026, Smiggle2406'

from calibre.customize import InterfaceActionBase


class SeriesForAppleBooks(InterfaceActionBase):
    name = 'Series for Apple Books'
    description = "Makes your own EPUBs stack as a series in Apple Books, by adding Apple's store numbers to them"
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'Smiggle2406'
    version = (1, 0, 0)
    minimum_calibre_version = (7, 0, 0)
    actual_plugin = 'calibre_plugins.series_for_apple_books.ui:AppleSeriesAction'

    def is_customizable(self):
        return False
