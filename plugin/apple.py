__license__ = 'GPL v3'
__copyright__ = '2026, Smiggle2406'

# Reads series and book numbers from Apple Books, and matches them to the books in calibre.

import gzip
import json
import re
import time
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import unquote, urlencode

from lxml import html as lxml_html

LINK = re.compile(r'(?:books|itunes)\.apple\.com/(?:([a-z]{2})/)?(book-series|audiobook-series|audiobook|book)/(?:([^/?#"\'\s<>\\]+)/)?id(\d+)', re.I)
LABEL = re.compile(r'^([^\d\-:,.\'()]{0,14})(\d{1,3}(?:[.,]\d{1,2})?)\s?[^\d\s]{0,4}$')
SKIP = {'head', 'script', 'style', 'meta', 'link', 'noscript'}
LOOKUP, SEARCH = 'https://itunes.apple.com/lookup?', 'https://itunes.apple.com/search?'


class AppleError(Exception):

    def __init__(self, msg, details=''):
        super().__init__(msg)
        self.details = details


class Stopped(Exception):
    pass


class AppleBook:

    def __init__(self, number, title='', author='', position='', genre=''):
        self.number, self.title, self.author, self.position, self.genre = int(number), title, author, position, genre

    def __repr__(self):
        return f'<{self.number} {self.position!r} {self.title!r}>'


class AppleSeries:

    def __init__(self, number, name='', books=(), total=0, country='us'):
        self.number, self.name, self.books, self.total, self.country = int(number), name, list(books), total, country


def parse_link(text):
    ' (country, kind, number) from an Apple Books link, or None '
    m = LINK.search((text or '').strip())
    if m:
        return (m.group(1) or 'us').lower(), m.group(2).lower(), int(m.group(4))


def address(text):
    ' The plain web address in a link, without anything that was tacked on to it '
    m = LINK.search(text or '')
    if m:
        return 'https://' + re.sub(r'^itunes', 'books', m.group(0), flags=re.I)


def _links_in(value):
    ' Apple Books links in one attribute of the page, including ones without the site name in front '
    value = value.strip()
    return LINK.finditer('https://books.apple.com' + value if re.match(r'/[a-z]{2}/(audio)?book', value) else value)


def _raw_links(raw):
    ' Links anywhere in the page, also inside scripts '
    raw = raw.replace('\\/', '/').replace('\\u002F', '/')
    return LINK.finditer(re.sub(r'''(["'])(/[a-z]{2}/(?:audio)?book(?:-series)?/)''', r'\1https://books.apple.com\2', raw))


def book_number(text):
    ' The number of one book, from its link or typed in. None if there isn\'t one '
    text = (text or '').strip()
    link = parse_link(text)
    if link:
        return link[2] if link[1] == 'book' else None
    return int(text) if re.fullmatch(r'\d{6,13}', text) else None


def _clean(text):
    # Apple puts invisible direction marks in its titles
    return re.sub(r'\s+', ' ', re.sub('[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]', '', text or '')).strip()


def _position(text):
    ' The number in a label like "Book 1" or "Book 2.5" '
    m = LABEL.match(_clean(text))
    return '%g' % float(m.group(2).replace(',', '.')) if m else ''


def _from_slug(slug):
    return _clean(unquote(slug or '').replace('-', ' ')).title()


def _links(el):
    ' Every book number linked from inside el (and from el itself) '
    ans = {}
    for x in [el] + list(el.iterdescendants()):
        if isinstance(x.tag, str):
            for v in x.attrib.values():
                for m in _links_in(v):
                    if m.group(2).lower() == 'book':
                        ans.setdefault(int(m.group(4)), m.group(3))
    return ans


def _books_from_links(root):
    ' Read the list of books the way it is laid out on the page '
    ans, slugs = {}, _links(root)
    for el in root.iter():
        if not isinstance(el.tag, str) or el.tag in SKIP or any(a.tag in SKIP for a in el.iterancestors()):
            continue
        own = [int(m.group(4)) for v in el.attrib.values() for m in _links_in(v) if m.group(2).lower() == 'book']
        if not own or own[0] in ans:
            continue
        # Go up to the biggest part of the page that is only about this book
        n, box = own[0], el
        while box.getparent() is not None and box.getparent().tag not in ('body', 'html') and set(_links(box.getparent())) == {n}:
            box = box.getparent()
        text = [_clean(x) for x in box.xpath('.//text()[not(ancestor::script or ancestor::style or ancestor::noscript)]')]
        ans[n] = [x for i, x in enumerate(text) if x and x not in text[:i]]
    # Labels all start with the same word, which keeps a title like Fahrenheit 451 from being taken for one
    words = [LABEL.match(x[0]).group(1).strip().lower() for x in ans.values() if len(x) > 1 and _position(x[0])]
    word = max(words, key=words.count) if words else None
    for n, text in ans.items():
        pos = ''
        if len(text) > 1 and _position(text[0]) and LABEL.match(text[0]).group(1).strip().lower() == word and (words.count(word) > 1 or word == 'book'):
            pos, text = _position(text[0]), text[1:]
        ans[n] = AppleBook(n, text[0] if text else _from_slug(slugs.get(n)), text[1] if len(text) > 1 else '', pos)
    return ans


def _walk(x, depth=0):
    if depth > 40:
        return
    if isinstance(x, str):
        if len(x) > 40 and x.lstrip()[:1] in '{[':
            try:
                yield from _walk(json.loads(x), depth + 1)
            except ValueError:
                pass
    elif isinstance(x, dict):
        yield x
        for v in x.values():
            yield from _walk(v, depth + 1)
    elif isinstance(x, list):
        for v in x:
            yield from _walk(v, depth + 1)


def _books_from_data(root, series_number):
    ' Read the list of books from the data Apple stores in the page, if it is there '
    ans, name = {}, ''
    for s in root.xpath('//script'):
        raw = (s.text or '').strip()
        if raw[:1] not in ('{', '['):
            continue
        for d in _walk(raw):
            a = d.get('attributes') if isinstance(d.get('attributes'), dict) else d
            url = a.get('url') if isinstance(a.get('url'), str) else ''
            link = parse_link(url)
            if link is None:
                continue
            title = _clean(a.get('name') if isinstance(a.get('name'), str) else '')
            if link[1] == 'book-series' and link[2] == series_number:
                name = name or title
            elif link[1] == 'book' and title:
                info = a.get('seriesInfo') if isinstance(a.get('seriesInfo'), dict) else {}
                pos = next((p for p in (_position(str(info.get(k) or '')) for k in ('sequenceDisplayLabel', 'sequenceNumber')) if p), '')
                genres = [g for g in a.get('genreNames') or () if isinstance(g, str) and g != 'Books']
                b = ans.setdefault(link[2], AppleBook(link[2]))
                b.title, b.position, b.genre = b.title or title, b.position or pos, b.genre or (genres[0] if genres else '')
                if isinstance(a.get('artistName'), str):
                    b.author = b.author or _clean(a['artistName'])
    return ans, name


def series_link(raw):
    ' On a book\'s page: (address, series number, position) of the series it belongs to, or None '
    root = lxml_html.document_fromstring(raw)
    for a in root.iter('a'):
        m = next(_links_in(a.get('href') or ''), None)
        if m and m.group(2).lower() == 'book-series':
            return address(m.group(0)), int(m.group(4)), _position(re.split(r'\s+[-\u2013\u2014]\s+', _clean(a.text_content()))[0])
    for m in _raw_links(raw):
        if m.group(2).lower() == 'book-series':
            return address(m.group(0)), int(m.group(4)), ''


def read_series(raw, number, country):
    ' Read a series page '
    root = lxml_html.document_fromstring(raw)
    seen = _books_from_links(root)
    data, name = _books_from_data(root, number)
    if not seen:
        # Last resort: any book links at all, in the order they come
        for m in _raw_links(raw):
            if m.group(2).lower() == 'book':
                seen.setdefault(int(m.group(4)), AppleBook(m.group(4), _from_slug(m.group(3))))
    for n, b in seen.items():
        d = data.get(n)
        if d:
            b.title, b.author, b.position, b.genre = d.title or b.title, d.author or b.author, b.position or d.position, d.genre
    for h in root.iter('h1'):
        t = _clean(h.text_content())
        if t:
            name = t
            break
    if not name:
        name = re.sub(r'\s+[-\u2013]\s+[^-\u2013]*$', '', _clean(''.join(root.xpath('//title//text()'))))
    m = re.search(r'\b(\d{1,3})\s+Books\b', _clean(root.text_content()))
    return AppleSeries(number, name, seen.values(), int(m.group(1)) if m else 0, country)


# Matching {{{
def simple(title):
    ' A title without the parts that differ between editions '
    t = unicodedata.normalize('NFKD', title or '').lower().replace('&', ' and ')
    t = ''.join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r'[\(\[][^\)\]]*[\)\]]', ' ', t).replace("'", '').replace('\u2019', '')
    t = re.sub(r'[^\w]+', ' ', t).strip()
    return re.sub(r'^(the|a|an) ', '', t)


def closeness(a, b):
    a, b = simple(a), simple(b)
    if not a or not b:
        return 0
    if a == b:
        return 1
    short, long_ = sorted((a, b), key=len)
    if ' ' in short and re.search(r'\b%s\b' % re.escape(short), long_):
        return 0.9
    return SequenceMatcher(None, a, b).ratio()


def match(rows, books):
    ''' rows: [(title, position)] from calibre. Returns {row: (book, sure)}. Titles decide. A book whose title doesn't
    match is paired by its place in the series instead, and marked as not sure '''
    ans, used = {}, set()
    pairs = sorted(((closeness(t, b.title), str(p) == b.position, -r, -i) for r, (t, p) in enumerate(rows) for i, b in enumerate(books)), reverse=True)
    for score, _, r, i in pairs:
        if score >= 0.84 and -r not in ans and -i not in used:
            ans[-r] = books[-i], True
            used.add(-i)
    for r, (t, p) in enumerate(rows):
        if r not in ans and p:
            left = [i for i, b in enumerate(books) if b.position == str(p) and i not in used]
            if len(left) == 1 and [q for _, q in rows].count(p) == 1:
                ans[r] = books[left[0]], False
                used.add(left[0])
    return ans
# }}}


class Apple:

    ' Everything that needs the internet. open_url(url) returns the page as bytes '

    def __init__(self, open_url, say=lambda msg: None, stopped=lambda: False, pause=3):
        self.open_url, self.say, self.stopped, self.pause = open_url, say, stopped, pause
        self.searched = 0

    def get(self, url):
        if self.stopped():
            raise Stopped()
        try:
            raw = self.open_url(url)
        except Exception as e:
            code = getattr(e, 'code', None)
            if code == 404:
                raise AppleError("Apple Books doesn't have that page in this country's store.", f'{url}\n{e}')
            raise AppleError("Couldn't reach Apple Books. Check your internet connection and try again.", f'{url}\n{type(e).__name__}: {e}')
        if raw[:2] == b'\x1f\x8b':
            raw = gzip.decompress(raw)
        return raw.decode('utf-8', 'replace')

    def series(self, text):
        ' The series for a link to it, or to any book in it '
        link = parse_link(text)
        if link is None:
            raise AppleError("That isn't an Apple Books link. It should start with https://books.apple.com/")
        country, kind, number = link
        url = address(text)
        if kind.startswith('audiobook'):
            raise AppleError("That's an audiobook link. Use the link to the ebook series instead.")
        if kind == 'book':
            self.say('Finding the series...')
            raw = self.get(url)
            found = series_link(raw)
            if found is None:
                raise AppleError("Apple Books doesn't list that book as part of a series. Try another edition of it.", _report(url, raw))
            url, number, _ = found
        self.say('Getting the books in the series...')
        raw = self.get(url)
        ans = read_series(raw, number, country)
        if not ans.books:
            raise AppleError("Couldn't find any books on that page. Apple may have changed how its pages are laid out.", _report(url, raw))
        self.fill_in(ans.books, country)
        return ans

    def fill_in(self, books, country):
        ' Get proper titles, authors and genres. Not having them is no problem '
        todo = [b for b in books if not (b.title and b.author and b.genre)]
        for i in range(0, len(todo), 50):
            some = todo[i:i + 50]
            try:
                data = json.loads(self.get(LOOKUP + urlencode({'id': ','.join(str(b.number) for b in some), 'country': country})))
                results = {int(r['trackId']): r for r in data.get('results', ()) if r.get('trackId')}
            except (AppleError, ValueError, TypeError, AttributeError):
                return
            for b in some:
                r = results.get(b.number)
                if r:
                    b.title, b.author = _clean(r.get('trackName')) or b.title, _clean(r.get('artistName')) or b.author
                    b.genre = b.genre or next((g for g in r.get('genres') or () if g != 'Books'), '')

    def one_book(self, number, country):
        b = AppleBook(number)
        self.fill_in([b], country)
        return b

    def find(self, title, author, series):
        ' Look for one book that the series page left out. Only accepts a book that Apple lists in this series '
        if self.searched and self.pause:
            time.sleep(self.pause)  # Apple allows about 20 searches a minute
        self.searched += 1
        self.say(f'Looking for {title}...')
        query = {'term': f'{simple(title)} {author}'.strip(), 'country': series.country, 'media': 'ebook', 'entity': 'ebook', 'limit': 100}
        try:
            results = json.loads(self.get(SEARCH + urlencode(query))).get('results', ())
        except (AppleError, ValueError, AttributeError):
            return
        # Old books can have dozens of editions with the same title. Books in one series tend to have numbers close to
        # each other, so try the closest ones first
        good = sorted((r for r in results if r.get('trackId') and closeness(title, r.get('trackName')) >= 0.84),
                      key=lambda r: (-closeness(title, r.get('trackName')), min(abs(r['trackId'] - b.number) for b in series.books)))
        for r in good[:8]:
            try:
                found = series_link(self.get(address(r.get('trackViewUrl')) or f'https://books.apple.com/{series.country}/book/id{r["trackId"]}'))
            except AppleError:
                continue
            if found and found[1] == series.number:
                return AppleBook(r['trackId'], _clean(r.get('trackName')), _clean(r.get('artistName')), found[2],
                                 next((g for g in r.get('genres') or () if g != 'Books'), ''))


def _report(url, raw):
    ' What someone would need to fix this if Apple changes its pages '
    links = [m.group(0) for m in _raw_links(raw)]
    at = max(raw.find('Book 1'), 0)
    return '\n'.join([url, f'{len(raw)} characters, {len(links)} Apple Books links', *links[:12], '', raw[max(at - 1500, 0):at + 1500]])
