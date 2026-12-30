# Stand-ins for Apple's pages, so the tests never go online. The series page comes in several layouts, because Apple
# can change how the page is built without changing how it looks.

import json
import re
from urllib.parse import parse_qs, urlsplit

# The numbers for the last three Oz books are made up
OZ = [
    (1146282021, '1', 'The Wonderful Wizard of Oz'),
    (1146290284, '2', 'The Marvelous Land of Oz'),
    (1146302733, '3', 'Ozma of Oz'),
    (1146306208, '4', 'Dorothy and the Wizard in Oz'),
    (1146307762, '5', 'The Road to Oz'),
    (1146322591, '6', 'The Emerald City of Oz'),
    (1146475004, '7', 'The Patchwork Girl of Oz'),
    (1146508243, '8', 'Tik-Tok of Oz'),
    (1146516299, '9', 'The Scarecrow of Oz'),
    (1146666765, '10', 'Rinkitink in Oz'),
    (1146675761, '11', 'The Lost Princess of Oz'),
    (900000012, '12', 'The Tin Woodman of Oz'),
    (900000013, '13', 'The Magic of Oz'),
    (900000014, '14', 'Glinda of Oz'),
]
HEROES = [
    (392356872, '1', 'The Lost Hero (Heroes of Olympus Book 1)'),
    (457551304, '2', 'The Son of Neptune (Heroes of Olympus Book 2)'),
    (545260322, '2.5', 'The Demigod Diaries (Heroes of Olympus)'),
    (551337179, '3', 'The Mark of Athena (Heroes of Olympus Book 3)'),
    (635118745, '4', 'The House of Hades (Heroes of Olympus Book 4)'),
    (811765092, '5', 'The Blood of Olympus (Heroes of Olympus Book 5)'),
]
SERIES = {
    1146282022: ('Oz', 'L. Frank Baum', 'Kids', OZ),
    719886680: ('Heroes of Olympus', 'Rick Riordan', 'Kids', HEROES),
}
LAYOUTS = ('hidden link', 'link around everything', 'two links', 'stored data', 'short links', 'script', 'script with short links')


def slug(title):
    return re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')


def path(number, title):
    return f'/au/book/{slug(title)}/id{number}'


def link(number, title):
    return 'https://books.apple.com' + path(number, title)


def series_page(number, layout):
    name, author, genre, books = SERIES[number]
    shown = books[:10]
    page = (
        f'<!DOCTYPE html><html><head><title>\u200e{name} - Book Series on Apple Books</title>'
        f'<link rel="canonical" href="https://books.apple.com/au/book-series/x/id{number}">'
        '<meta name="web-experience-app/config/environment" content="%7B%7D"></head>'
        f'<body><nav><a href="https://www.apple.com/au/">Apple</a></nav><main><h1>{name}</h1>'
        f'<a href="https://books.apple.com/au/author/x/id190184746">{author}</a>'
        f'<div>Series \u2022 {len(books)} Books \u2022 Fiction for Kids</div>'
    )
    if layout in ('hidden link', 'short links'):
        for n, place, title in shown:
            href = path(n, title) if layout == 'short links' else link(n, title)
            page += (
                f'<article aria-label="{title}. {author}."><a href="{href}" tabindex="-1" aria-hidden="true"></a>'
                f'<picture><img alt=""></picture><div><div>Book {place}</div><div><div>{title}</div><div>{author}</div></div></div></article>'
            )
    elif layout == 'link around everything':
        for n, place, title in shown:
            page += (
                f'<li><a class="l" href="{link(n, title)}">\n <img alt="{title}"/>\n <p>Book {place}</p>\n'
                f' <h3> {title} </h3><p>{author}</p></a></li>\n'
            )
    elif layout == 'two links':
        for n, place, title in shown:
            href = link(n, title)
            page += (
                f'<section><a href="{href}"><img></a><span>Book {place}</span>'
                f'<a href="{href}">{title}</a><span>{author}</span></section>'
            )
    elif layout == 'stored data':
        rows = [{
            'id': str(n), 'type': 'books',
            'attributes': {
                'name': title, 'artistName': author, 'genreNames': ['Books', genre], 'url': link(n, title),
                'seriesInfo': {'sequenceDisplayLabel': f'Book {place}'},
            },
        } for n, place, title in shown]
        data = {'d': [{
            'id': str(number), 'type': 'book-series',
            'attributes': {'name': name, 'url': f'https://books.apple.com/au/book-series/x/id{number}'},
            'relationships': {'books': {'data': rows}},
        }]}
        page += f'<div id="app"></div><script type="fastboot/shoebox" id="x">{json.dumps({"k": json.dumps(data)})}</script>'
    elif layout == 'script':
        page += '<script>window.x="' + ' '.join(link(n, title).replace('/', '\\/') for n, _, title in shown) + '"</script>'
    elif layout == 'script with short links':
        page += '<script>x=[' + ','.join('"' + path(n, title).replace('/', '\\u002F') + '"' for n, _, title in shown) + ']</script>'
    elif layout == 'unreadable':
        page += '<p>Something else entirely</p>'
    return page + '</main><footer>More from the store</footer></body></html>'


def book_page(number):
    for series_number, (name, _, _, books) in SERIES.items():
        for n, place, title in books:
            if n == number:
                others = ''.join(f'<a href="{link(a, c)}">{c}</a>' for a, _, c in books if a != n)
                return (
                    f'<html><head><title>{title} on Apple Books</title></head><body>'
                    f'<a href="https://books.apple.com/au/book-series/{slug(name)}/id{series_number}">Book {place} - {name}</a>'
                    f'<h1>{title}</h1><h2>Other Books in This Series</h2>{others}</body></html>'
                )
    return '<html><body><h1>A book on its own</h1><a href="https://books.apple.com/au/book/other/id777777">Other</a></body></html>'


class FakeApple:

    ' Call it with an address, and it returns the page as bytes, like the real thing '

    def __init__(self, layout='hidden link', lookups_work=True):
        self.layout, self.lookups_work, self.opened = layout, lookups_work, []

    def __call__(self, url):
        self.opened.append(url)
        parts = urlsplit(url)
        if parts.netloc == 'itunes.apple.com':
            return self.search(parts)
        number = int(re.search(r'id(\d+)', parts.path).group(1))
        if '/book-series/' not in parts.path:
            return book_page(number).encode()
        if number not in SERIES:
            error = OSError('HTTP Error 404: Not Found')
            error.code = 404
            raise error
        return series_page(number, self.layout).encode()

    def search(self, parts):
        if not self.lookups_work:
            raise OSError('no route')
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        books = [(n, title, author, genre) for _, author, genre, rows in SERIES.values() for n, _, title in rows]
        if parts.path == '/lookup':
            found = [b for b in books if str(b[0]) in query['id'].split(',')]
        else:
            # Thirty other editions of one book come first, as they do for old books
            words = [w for w in query['term'].lower().split() if len(w) > 3]
            found = [(555555 + i, 'The Lost Princess of Oz', 'L. Frank Baum', 'Kids') for i in range(30)]
            found += [b for b in books if any(w in f'{b[1]} {b[2]}'.lower() for w in words)]
        return json.dumps({'resultCount': len(found), 'results': [{
            'kind': 'ebook', 'trackId': n, 'trackName': title, 'artistName': author, 'genres': ['Books', genre],
            'trackViewUrl': link(n, title) + '?uo=4',
        } for n, title, author, genre in found]}).encode()
