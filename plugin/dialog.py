__license__ = 'GPL v3'
__copyright__ = '2026, Smiggle2406'

import os
import shutil
import traceback

from calibre import browser, sanitize_file_name
from calibre.gui2 import choose_dir, error_dialog, open_local_file
from calibre.gui2.widgets2 import Dialog
from calibre.ptempfile import TemporaryDirectory
from calibre.utils.config import JSONConfig
from qt.core import (
    QAbstractItemView,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSize,
    Qt,
    QTableWidget,
    QTableWidgetItem,
    QThread,
    QVBoxLayout,
    pyqtSignal,
)

from calibre_plugins.series_for_apple_books import apple, epub

prefs = JSONConfig('plugins/series_for_apple_books')
prefs.defaults['links'] = {}

BOOK, PLACE, APPLE, NUMBER, STATUS = range(5)
CANT = {'none': 'No EPUB', 'locked': 'Locked with DRM', 'bought': 'Bought from Apple', 'broken': "EPUB won't open"}
unfinished = set()


def open_url(url):
    return browser().open_novisit(url, timeout=30).read()


class Worker(QThread):

    ' Runs one job in the background, so the window stays usable '

    said = pyqtSignal(str)
    done = pyqtSignal(object, object)

    def __init__(self, job):
        super().__init__()
        self.job, self.stop = job, False
        unfinished.add(self)
        self.finished.connect(lambda: unfinished.discard(self))

    def run(self):
        try:
            ans = self.job(self), None
        except apple.Stopped:
            return
        except Exception as e:
            ans = None, (e, getattr(e, 'details', '') or traceback.format_exc())
        self.done.emit(*ans)


class Row:

    def __init__(self, db, book_id):
        self.id = book_id
        self.title = db.field_for('title', book_id) or 'Unknown'
        self.authors = tuple(db.field_for('authors', book_id) or ('Unknown',))
        self.series = db.field_for('series', book_id) or ''
        self.place = '%g' % (db.field_for('series_index', book_id) or 1) if self.series else ''
        self.tags = tuple(db.field_for('tags', book_id) or ())
        self.book, self.sure, self.checked = None, True, False
        self.look(db)

    def look(self, db):
        self.path = db.format_abspath(self.id, 'EPUB')
        self.state, self.details = epub.read_state(self.path) if self.path else ('none', {})

    @property
    def usable(self):
        return self.state in ('plain', 'added')


class SeriesDialog(Dialog):

    def __init__(self, gui, db, ids):
        self.gui, self.db, self.worker, self.filling, self.country = gui, db, None, False, 'us'
        self.whole_series = False
        if len(ids) == 1:
            series = db.field_ids_for('series', ids[0])
            if series:
                ids = list(db.books_for_field('series', series[0])) or ids
                self.whole_series = len(ids) > 1
        self.rows = sorted((Row(db, i) for i in ids), key=lambda r: (float(r.place or 0), r.title.lower()))
        self.known = {}
        super().__init__('Series for Apple Books', 'series-for-apple-books', gui, default_buttons=QDialogButtonBox.StandardButton.Close)

    # Layout {{{
    def setup_ui(self):
        l = QVBoxLayout(self)
        l.addWidget(QLabel('<b>Link to the series on Apple Books</b>'))
        h = QHBoxLayout()
        self.link = QLineEdit(self)
        self.link.setPlaceholderText('https://books.apple.com/...')
        self.link.setClearButtonEnabled(True)
        self.link.returnPressed.connect(self.get_books)
        self.get_button = QPushButton('&Get books', self)
        self.get_button.setAutoDefault(False)
        self.get_button.clicked.connect(self.get_books)
        h.addWidget(self.link), h.addWidget(self.get_button)
        l.addLayout(h)
        tip = QLabel('In Apple Books, find the series or any book in it in the Book Store, then copy its link from the ... menu.'
                     " Use your own country's store.")
        tip.setWordWrap(True)
        l.addWidget(tip)

        t = self.table = QTableWidget(len(self.rows), 5, self)
        t.setHorizontalHeaderLabels(['Your book', 'No.', "Apple's book", 'Apple number', 'Status'])
        t.verticalHeader().hide()
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setAlternatingRowColors(True)
        head = t.horizontalHeader()
        head.setSectionResizeMode(BOOK, QHeaderView.ResizeMode.Stretch)
        head.setSectionResizeMode(APPLE, QHeaderView.ResizeMode.Stretch)
        for c in (PLACE, NUMBER, STATUS):
            head.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
        t.itemChanged.connect(self.item_changed)
        l.addWidget(t, 10)

        g = QGridLayout()
        self.series_name, self.series_number = QLineEdit(self), QLineEdit(self)
        for col, (text, w, stretch) in enumerate((('Series &name on Apple Books:', self.series_name, 3), ('Series n&umber:', self.series_number, 1))):
            lab = QLabel(text)
            lab.setBuddy(w)
            w.textChanged.connect(self.update_buttons)
            g.addWidget(lab, 0, 2 * col), g.addWidget(w, 0, 2 * col + 1)
            g.setColumnStretch(2 * col + 1, stretch)
        l.addLayout(g)

        self.msg = QLabel('')
        self.msg.setWordWrap(True)
        self.busy = QProgressBar(self)
        self.busy.setRange(0, 0), self.busy.hide()
        l.addWidget(self.msg), l.addWidget(self.busy)

        self.add_button = self.bb.addButton('&Add to EPUBs', QDialogButtonBox.ButtonRole.ActionRole)
        self.out_button = self.bb.addButton('&Take out', QDialogButtonBox.ButtonRole.ActionRole)
        self.save_button = self.bb.addButton('&Save copies...', QDialogButtonBox.ButtonRole.ActionRole)
        self.add_button.setToolTip("Put Apple's numbers in the ticked books in your calibre library")
        self.out_button.setToolTip("Take Apple's numbers back out of the ticked books")
        self.save_button.setToolTip('Save the finished books in one folder, ready to add to Apple Books')
        self.add_button.clicked.connect(self.add), self.out_button.clicked.connect(self.take_out)
        self.save_button.clicked.connect(self.save_copies)
        l.addWidget(self.bb)

        # Start from what an earlier run left in the books
        done = [r.details for r in self.rows if r.state == 'added']
        if done:
            self.series_name.setText(str(done[0].get('seriesTitle') or '')), self.series_number.setText(str(done[0]['seriesAdamId']))
            for r in self.rows:
                if r.state == 'added':
                    r.book = apple.AppleBook(r.details['itemId'], position=str(r.details.get('seriesSequenceNumber') or ''))
        series = next((r.series for r in self.rows if r.series), '')
        self.link.setText(prefs['links'].get(series, ''))
        self.fill_table()
        n = len(self.rows)
        self.msg.setText(f'Showing all {n} books in {series}.' if self.whole_series else f'{n} book{"" if n == 1 else "s"} selected.')

    def sizeHint(self):
        return QSize(900, 520)
    # }}}

    # Table {{{
    def fill_table(self):
        self.filling = True
        for i, r in enumerate(self.rows):
            old = self.table.item(i, BOOK)
            ticked = r.usable if old is None else old.checkState() == Qt.CheckState.Checked
            if not r.sure and not r.checked:
                ticked, r.checked = False, True  # leave the doubtful ones for the person to tick
            can_edit = Qt.ItemFlag.ItemIsEditable if r.usable else Qt.ItemFlag.NoItemFlags
            for c, text in ((BOOK, r.title), (PLACE, r.place), (APPLE, self.apple_title(r)), (NUMBER, str(r.book.number) if r.book else ''), (STATUS, self.status(r))):
                it = QTableWidgetItem(text)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | (can_edit if c == NUMBER else Qt.ItemFlag.NoItemFlags))
                if c == BOOK:
                    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable if r.usable else Qt.ItemFlag.NoItemFlags)
                    it.setCheckState(Qt.CheckState.Checked if ticked and r.usable else Qt.CheckState.Unchecked)
                if c in (BOOK, APPLE):
                    it.setToolTip(text)
                elif c == NUMBER and r.usable:
                    it.setToolTip("Double-click to paste this book's own Apple Books link")
                self.table.setItem(i, c, it)
        # macOS draws the headings wider than Qt thinks they are, so leave plenty of room for them
        fm = self.table.horizontalHeader().fontMetrics()
        for c in (PLACE, NUMBER, STATUS):
            heading = fm.horizontalAdvance(self.table.horizontalHeaderItem(c).text()) + 32
            self.table.setColumnWidth(c, max(heading, self.table.sizeHintForColumn(c) + 12))
        self.filling = False
        self.update_buttons()

    def apple_title(self, r):
        if not r.book:
            return ''
        b = self.known.get(r.book.number) or r.book
        return (f'{b.position}. ' if b.position else '') + (b.title or '')

    def status(self, r):
        if not r.usable:
            return CANT[r.state]
        if r.book and not r.sure:
            return 'Check the title'
        if r.state == 'added':
            return 'Added' if r.book and r.book.number == r.details.get('itemId') else 'Added, number changed'
        if r.book:
            return 'Ready'
        return "Not found, paste its link" if self.known else ''

    def item_changed(self, item):
        if self.filling:
            return
        r = self.rows[item.row()]
        if item.column() == NUMBER:
            text = item.text().strip()
            n = apple.book_number(text)
            if text and n is None:
                error_dialog(self, 'Not a book number',
                    "Paste the link to that one book on Apple Books, or just its number. The link to the whole series goes in the box at the top.", show=True)
            else:
                r.book, r.sure = (self.known.get(n) or apple.AppleBook(n)) if n else None, True
            self.fill_table()
        elif item.column() == BOOK:
            self.update_buttons()

    def ticked(self):
        return [r for i, r in enumerate(self.rows) if r.usable and self.table.item(i, BOOK).checkState() == Qt.CheckState.Checked]

    def update_buttons(self, *a):
        if self.table.item(0, BOOK) is None:
            return
        free, rows = self.worker is None, self.ticked()
        ok = free and bool(self.series_name.text().strip()) and self.series_number.text().strip().isdigit()
        self.add_button.setEnabled(ok and any(r.book for r in rows))
        self.out_button.setEnabled(free and any(r.state == 'added' for r in rows))
        self.save_button.setEnabled(free and any(r.state == 'added' for r in rows))
        for w in (self.get_button, self.link, self.table, self.series_name, self.series_number):
            w.setEnabled(free)
    # }}}

    # Background jobs {{{
    def start(self, job, when_done, msg, can_close=True):
        self.when_done, self.can_close = when_done, can_close
        self.worker = w = Worker(job)
        w.said.connect(self.msg.setText), w.done.connect(self.job_done)
        self.msg.setText(msg), self.busy.show()
        self.update_buttons()
        w.start()

    def job_done(self, ans, err):
        if self.sender() is not self.worker and self.sender() is not None:
            return
        self.worker = None
        self.busy.hide()
        self.msg.setText('')
        if err is not None:
            e, details = err
            known = isinstance(e, (apple.AppleError, epub.EpubError))
            error_dialog(self, 'That didn\'t work', str(e) if known else 'Something went wrong. The details below say what.', det_msg=details, show=True)
        else:
            self.when_done(ans)
        self.update_buttons()

    def reject(self):
        if self.worker is not None:
            if not self.can_close:
                return
            self.worker.stop = True
            self.worker.done.disconnect(), self.worker.said.disconnect()
            self.worker = None
        super().reject()
    # }}}

    def get_books(self):
        text = self.link.text().strip()
        if self.worker is not None or not text:
            return
        want = [(r.title, r.place, r.authors[0]) for r in self.rows if r.usable]

        def job(w):
            a = apple.Apple(open_url, w.said.emit, lambda: w.stop)
            s = a.series(text)
            found = apple.match([x[:2] for x in want], s.books)
            if s.total > len(s.books) or (not s.total and len(s.books) >= 10):
                # Apple's page only lists the first ten, so look for the others one at a time
                have = {b.number for b, sure in found.values() if sure}
                for i, (title, place, author) in enumerate(want):
                    if i not in found or not found[i][1]:
                        b = a.find(title, author, s)
                        if b and b.number not in have:
                            s.books.append(b), have.add(b.number)
                found = apple.match([x[:2] for x in want], s.books)
            return s, found
        self.start(job, self.got_books, 'Opening Apple Books...')

    def got_books(self, ans):
        s, found = ans
        self.known = {b.number: b for b in s.books}
        usable = [r for r in self.rows if r.usable]
        for i, r in enumerate(usable):
            r.checked = False
            if i in found:
                r.book, r.sure = found[i]
            elif r.state != 'added':
                r.book, r.sure = None, True
        self.series_name.setText(s.name), self.series_number.setText(str(s.number))
        series = next((r.series for r in self.rows if r.series), '')
        if series:
            links = dict(prefs['links'])
            links[series] = self.link.text().strip()
            prefs['links'] = links
        self.fill_table()
        n, unsure = sum(1 for r in usable if r.book), sum(1 for r in usable if r.book and not r.sure)
        msg = f'Matched {n} of your {len(usable)} books to {s.name}.'
        if unsure:
            msg += ' Where the titles are different the book is unticked, so tick it if the match is right.'
        if n < len(usable):
            msg += " For any that weren't found, paste the book's own link in the number column."
        self.msg.setText(msg)

    def change(self, rows, what, msg, done):
        ' Run what(row, new_file) for each book, and save the results in the calibre library '
        def job(w):
            failed, same = [], 0
            with TemporaryDirectory('_apple_series') as tdir:
                for i, r in enumerate(rows):
                    w.said.emit(f'{msg} {i + 1} of {len(rows)}: {r.title}')
                    dest = os.path.join(tdir, f'{i}.epub')
                    try:
                        what(r, dest)
                        if os.path.exists(dest):
                            self.db.add_format(r.id, 'EPUB', dest, replace=True, run_hooks=False)
                            r.look(self.db)
                        else:
                            same += 1
                    except epub.EpubError as e:
                        failed.append(f'{r.title}: {e}')
                    except Exception:
                        failed.append(f'{r.title}:\n{traceback.format_exc()}')
                    if os.path.exists(dest):
                        os.remove(dest)
            return failed, same

        def finished(ans):
            failed, same = ans
            self.gui.library_view.model().refresh_ids([r.id for r in rows])
            self.fill_table()
            n = len(rows) - len(failed)
            text = done(f'{n} book{"" if n == 1 else "s"}') if n else ''
            self.msg.setText(text + (f' ({same} already had the right details.)' if n and same else ''))
            if failed:
                error_dialog(self, 'Some books were left alone', f'{len(failed)} of {len(rows)} books could not be changed.', det_msg='\n\n'.join(failed), show=True)
        self.start(job, finished, msg, can_close=False)

    def add(self):
        rows = [r for r in self.ticked() if r.book]
        name, number = self.series_name.text().strip(), int(self.series_number.text().strip())

        def what(r, dest):
            b = self.known.get(r.book.number) or r.book
            epub.add(r.path, dest, {
                'number': b.number, 'series_number': number, 'series': name, 'position': b.position or r.place or '1', 'title': r.title,
                'author': ' & '.join(r.authors), 'genre': b.genre or r.details.get('genre') or (r.tags[0] if r.tags else '')})
            r.sure = True
        self.change(rows, what, 'Adding', lambda n: f'Done with {n}. Now use Save copies, and add those files to Apple Books. Remove any older copies from Books first.')

    def take_out(self):
        self.change([r for r in self.ticked() if r.state == 'added'], lambda r, dest: epub.take_out(r.path, dest), 'Taking out',
                    lambda n: f"Took Apple's numbers out of {n}.")

    def save_copies(self):
        rows = [r for r in self.ticked() if r.state == 'added']
        where = choose_dir(self, 'series-for-apple-books-copies', 'Choose where to save the copies')
        if not where:
            return
        folder = os.path.join(where, sanitize_file_name(f'{self.series_name.text().strip() or "Series"} for Apple Books'))
        try:
            os.makedirs(folder, exist_ok=True)
            for r in rows:
                place = str(r.details.get('seriesSequenceNumber') or r.place)
                shutil.copyfile(r.path, os.path.join(folder, sanitize_file_name(f'{place} {r.title}.epub')))
        except OSError as e:
            return error_dialog(self, "Couldn't save the copies", str(e), det_msg=traceback.format_exc(), show=True)
        self.msg.setText(f'Saved {len(rows)} book{"" if len(rows) == 1 else "s"} in {folder}')
        open_local_file(folder)
