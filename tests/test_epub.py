# Putting Apple's file in an EPUB and taking it out again

import plistlib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'plugin'))

import epub  # noqa: E402

CONTAINER = '''<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="%s"/></rootfiles></container>'''
OPF = '''<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="b"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="a">X</dc:identifier><dc:identifier id="b"> Y </dc:identifier>%s</metadata><manifest>%s</manifest></package>'''
INFO = {'number': 5, 'series_number': 6, 'series': 'S & T', 'position': '1', 'title': 'A & B', 'author': 'C', 'genre': None}


class Epubs(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def make(self, opf_name='OEBPS/book.opf', meta='', items='', extra=()):
        ' A tiny EPUB '
        path = self.folder / 'book.epub'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('mimetype', 'application/epub+zip')
            z.writestr('META-INF/container.xml', CONTAINER % opf_name, zipfile.ZIP_DEFLATED)
            z.writestr(opf_name, OPF % (meta, items), zipfile.ZIP_DEFLATED)
            for name, data in extra:
                z.writestr(name, data)
        return path

    def files(self, path):
        with zipfile.ZipFile(path) as z:
            return [(name, z.read(name)) for name in z.namelist() if name != epub.APPLE_FILE]

    def test_add_change_and_take_out(self):
        book, added, changed, out = self.make(), self.folder / 'added.epub', self.folder / 'changed.epub', self.folder / 'out.epub'
        details = epub.add(book, added, INFO)
        self.assertEqual(epub.read_state(added), ('added', details))
        self.assertEqual((details['itemId'], details['item-id'], details['seriesAdamId'], details['seriesTitle'], details['seriesSequenceNumber']),
                         (5, 5, 6, 'S & T', '1'))
        with zipfile.ZipFile(added) as z:
            first = z.infolist()[0]
            self.assertEqual((first.filename, first.compress_type, first.extra), ('mimetype', zipfile.ZIP_STORED, b''))

        self.assertIsNone(epub.add(added, self.folder / 'same.epub', INFO))
        self.assertFalse((self.folder / 'same.epub').exists())

        epub.add(added, changed, dict(INFO, position='9'))
        self.assertEqual(epub.read_state(changed)[1]['seriesSequenceNumber'], '9')

        epub.take_out(changed, out)
        self.assertEqual(epub.read_state(out), ('plain', {}))
        for path in (added, changed, out):
            self.assertEqual(self.files(path), self.files(book), 'the rest of the book must stay the same')

    def test_cover_and_id(self):
        book = self.make('a b/x.opf', '<meta name="cover" content="c"/>', '<item id="c" href="my%20cover.jpg" media-type="image/jpeg"/>',
                         [('a b/my cover.jpg', 'J')])
        self.assertEqual(epub.add(book, self.folder / 'out.epub', INFO)['book-info'], {
            'mime-type': 'application/epub+zip', 'publisher-unique-id': 'Y', 'cover-image-path': 'a b/my cover.jpg'})

    def test_no_cover_picture(self):
        book = self.make(items='<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>')
        self.assertNotIn('cover-image-path', epub.add(book, self.folder / 'out.epub', INFO)['book-info'])

    def test_books_that_are_left_alone(self):
        for state, extra in (
            ('locked', [('META-INF/rights.xml', 'x')]),
            ('bought', [(epub.APPLE_FILE, plistlib.dumps({'itemId': 1, 'purchaseDate': 'x'}))]),
        ):
            with self.subTest(state=state):
                book = self.make(extra=extra)
                self.assertEqual(epub.read_state(book)[0], state)
                for change in (lambda: epub.add(book, self.folder / 'out.epub', INFO), lambda: epub.take_out(book, self.folder / 'out.epub')):
                    self.assertRaises(epub.EpubError, change)
                self.assertFalse((self.folder / 'out.epub').exists())

    def test_not_an_epub(self):
        path = self.folder / 'junk.epub'
        path.write_bytes(b'not a zip')
        self.assertEqual(epub.read_state(path)[0], 'broken')


if __name__ == '__main__':
    unittest.main()
