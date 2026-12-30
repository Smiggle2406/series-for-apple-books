__license__ = 'GPL v3'
__copyright__ = '2026, Smiggle2406'

# Everything that touches the EPUB file itself. Nothing in here needs calibre's window or the internet.

import plistlib
import posixpath
import shutil
import time
import zipfile
from urllib.parse import unquote

from lxml import etree

APPLE_FILE = 'iTunesMetadata.plist'
# Files that only exist in books locked with DRM
LOCK_FILES = {'META-INF/rights.xml', 'META-INF/sinf.xml', 'META-INF/license.lcpl'}
# Details that Apple puts in the books it sells, so those are never touched
RECEIPT_KEYS = {'purchaseDate', 'appleId', 'userName', 'accountInfo', 'com.apple.iTunesStore.downloadInfo'}


class EpubError(Exception):
    pass


def _xml(raw):
    return etree.fromstring(raw, parser=etree.XMLParser(recover=True, resolve_entities=False, no_network=True))


def _attr(el, name):
    return (el.get(name) or '').strip()


def read_state(path):
    ' What the book has now: (state, details). State is one of: plain, added, bought, locked, broken '
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if LOCK_FILES & names:
                return 'locked', {}
            if 'META-INF/container.xml' not in names:
                return 'broken', {}
            if APPLE_FILE not in names:
                return 'plain', {}
            try:
                d = plistlib.loads(z.read(APPLE_FILE))
            except Exception:
                return 'plain', {}
    except (zipfile.BadZipFile, OSError, EOFError):
        return 'broken', {}
    if not isinstance(d, dict):
        return 'plain', {}
    if RECEIPT_KEYS & set(d):
        return 'bought', d
    return ('added' if d.get('itemId') and d.get('seriesAdamId') else 'plain'), d


def book_details(z):
    ' Where the cover picture is inside the EPUB, and the ID the book gives itself '
    names = set(z.namelist())
    opf = ''.join(_xml(z.read('META-INF/container.xml')).xpath('//*[local-name()="rootfile"]/@full-path')[:1])
    if not opf or opf not in names:
        raise EpubError('This EPUB has no contents file.')
    root = _xml(z.read(opf))
    items = root.xpath('//*[local-name()="manifest"]/*[local-name()="item"]')

    def inside(href):
        for h in (unquote(href), href):
            p = posixpath.normpath(posixpath.join(posixpath.dirname(opf), h))
            if p in names:
                return p

    def is_picture(item):
        return _attr(item, 'media-type').startswith('image/')

    found = [i for i in items if 'cover-image' in _attr(i, 'properties').split()]
    if not found:
        for c in root.xpath('//*[local-name()="meta"][@name="cover"]/@content'):
            found += [i for i in items if c.strip() in (_attr(i, 'id'), _attr(i, 'href'))]
    if not found:
        found = [i for i in items if 'cover' in (_attr(i, 'id') + _attr(i, 'href')).lower()]
    cover = next((p for p in (inside(_attr(i, 'href')) for i in found if is_picture(i)) if p), None)

    ids = root.xpath('//*[local-name()="metadata"]//*[local-name()="identifier"]')
    main = [i for i in ids if _attr(i, 'id') and _attr(i, 'id') == _attr(root, 'unique-identifier')]
    ident = next((t for t in ((i.text or '').strip() for i in main + ids) if t), None)
    return cover, ident


def apple_details(z, info):
    ' The contents of the file Apple Books reads. info: number, series_number, series, position, title, author, genre '
    cover, ident = book_details(z)
    n = int(info['number'])
    book = {'mime-type': 'application/epub+zip', 'publisher-unique-id': ident or str(n)}
    if cover:
        book['cover-image-path'] = cover
    return {
        'itemId': n, 'item-id': n,
        'itemName': info['title'], 'playlistName': info['title'], 'artistName': info['author'],
        'genre': info.get('genre') or 'Books',
        'seriesAdamId': int(info['series_number']), 'seriesTitle': info['series'],
        'seriesSequenceNumber': str(info['position']),
        'book-info': book,
    }


def _copy_without(src, dest):
    ' Copy the EPUB, leaving Apple\'s file out. Everything else keeps its order, contents and dates '
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dest, 'w') as b:
        for i in a.infolist():
            if i.filename == APPLE_FILE:
                continue
            n = zipfile.ZipInfo(i.filename, i.date_time)
            n.compress_type, n.external_attr, n.create_system = i.compress_type, i.external_attr, i.create_system
            b.writestr(n, a.read(i))


def _check(src, dest, details):
    ' Make sure that Apple\'s file is the only difference between the two copies '
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dest) as b:
        old = [i for i in a.infolist() if i.filename != APPLE_FILE]
        new = [i for i in b.infolist() if i.filename != APPLE_FILE]
        if [i.filename for i in old] != [i.filename for i in new] or any(a.read(x) != b.read(y) for x, y in zip(old, new)):
            raise EpubError('The new copy did not match the original, so the book was left alone.')
        if details is None:
            ok = APPLE_FILE not in b.namelist()
        else:
            ok = b.namelist().count(APPLE_FILE) == 1 and plistlib.loads(b.read(APPLE_FILE)) == details
        if not ok:
            raise EpubError("Apple's file could not be saved properly, so the book was left alone.")


def _refuse(src):
    state, _ = read_state(src)
    if state == 'locked':
        raise EpubError('This book is locked with DRM.')
    if state == 'bought':
        raise EpubError('This book was bought from Apple, so it already has its own details.')
    if state == 'broken':
        raise EpubError("This isn't a working EPUB.")


def add(src, dest, info):
    ' Write a copy of src to dest with Apple\'s file in it. Returns None if src already has just the same details '
    _refuse(src)
    with zipfile.ZipFile(src) as z:
        details = apple_details(z, info)
        has_file = APPLE_FILE in z.namelist()
    if has_file and read_state(src)[1] == details:
        return
    if has_file:
        _copy_without(src, dest)
    else:
        shutil.copyfile(src, dest)
    entry = zipfile.ZipInfo(APPLE_FILE, time.localtime()[:6])
    entry.compress_type, entry.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
    with zipfile.ZipFile(dest, 'a') as z:
        z.writestr(entry, plistlib.dumps(details))
    _check(src, dest, details)
    return details


def take_out(src, dest):
    ' Write a copy of src to dest without Apple\'s file '
    _refuse(src)
    _copy_without(src, dest)
    _check(src, dest, None)
