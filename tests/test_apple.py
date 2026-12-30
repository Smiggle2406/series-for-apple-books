# Reading Apple's pages, and matching them to the books in calibre

import sys
import unittest
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent / 'plugin')]

import apple  # noqa: E402
from fake_apple import HEROES, LAYOUTS, SERIES, FakeApple  # noqa: E402

OZ_LINK = 'https://books.apple.com/au/book-series/oz/id1146282022'
HERO_LINK = 'https://books.apple.com/au/book/the-lost-hero-heroes-of-olympus-book-1/id392356872?uo=4'


def reader(*args, **kwargs):
    return apple.Apple(FakeApple(*args, **kwargs), pause=0)


def numbered(*titles):
    ' Books 1, 2, 3... with these titles '
    return [apple.AppleBook(i, title, '', str(i)) for i, title in enumerate(titles, 1)]


class Pages(unittest.TestCase):

    def test_every_layout(self):
        for layout in LAYOUTS:
            for number, link in ((1146282022, OZ_LINK), (719886680, HERO_LINK)):
                with self.subTest(layout=layout, series=number):
                    series = reader(layout).series(link)
                    name, _, _, books = SERIES[number]
                    self.assertEqual((series.number, series.name, series.total), (number, name, len(books)))
                    self.assertEqual([(b.number, b.title) for b in series.books], [(n, title) for n, _, title in books[:10]])
                    self.assertEqual({b.genre for b in series.books}, {'Kids'})
                    if not layout.startswith('script'):  # scripts don't give the places
                        self.assertEqual([b.position for b in series.books], [place for _, place, _ in books[:10]])

    def test_page_is_enough_when_lookups_are_down(self):
        first, second = reader(lookups_work=False).series(OZ_LINK).books[:2]
        self.assertEqual((first.title, first.author, second.title),
                         ('The Wonderful Wizard of Oz', 'L. Frank Baum', 'The Marvelous Land of Oz'))

    def test_wrong_links(self):
        for link, message in (
            ('hello', "isn't an Apple Books link"),
            ('https://books.apple.com/au/audiobook/x/id5', 'audiobook'),
            ('https://books.apple.com/au/book/x/id424242', 'part of a series'),
            ('https://books.apple.com/au/book-series/x/id99', "doesn't have that page"),
        ):
            with self.subTest(link=link), self.assertRaisesRegex(apple.AppleError, message):
                reader().series(link)

    def test_unreadable_page_is_kept_for_the_report(self):
        with self.assertRaises(apple.AppleError) as caught:
            reader('unreadable').series(OZ_LINK)
        self.assertIn('Something else entirely', caught.exception.details)

    def test_searching_for_a_book_the_page_leaves_out(self):
        a = reader()
        series = a.series(OZ_LINK)
        found = a.find('The Lost Princess of Oz', 'L. Frank Baum', series)
        self.assertEqual((found.number, found.position), (1146675761, '11'))
        self.assertIsNone(a.find('Queer Lodgings', 'Someone', series))
        self.assertIsNone(a.find('The Lost Hero', 'Rick Riordan', series), 'Apple has this book, but in another series')


class Matching(unittest.TestCase):

    def check(self, rows, books, want):
        ' want: {row: (place on Apple Books, sure)} '
        self.assertEqual({row: (book.position, sure) for row, (book, sure) in apple.match(rows, books).items()}, want)

    def test_title_beats_place(self):
        self.check([('The Son of Neptune', '2'), ('The Lost Hero', '1'), ('The Demigod Diaries', '3'), ('The Mark of Athena', '3')],
                   [apple.AppleBook(n, title, '', place) for n, place, title in HEROES],
                   {0: ('2', True), 1: ('1', True), 2: ('2.5', True), 3: ('3', True)})

    def test_short_titles_against_long_ones(self):
        self.check([("The Titan's Curse", '3'), ('The Lightning Thief', '1'), ('Sea of Monsters', '2')],
                   numbered('Percy Jackson and the Lightning Thief (Book 1)', 'Percy Jackson and the Sea of Monsters (Book 2)',
                            'Percy Jackson and the Titan\u2019s Curse (Book 3)'),
                   {0: ('3', True), 1: ('1', True), 2: ('2', True)})

    def test_titles_that_contain_each_other(self):
        dune = numbered('Dune', 'Dune Messiah', 'Children of Dune', 'God Emperor of Dune')
        self.check([('Children of Dune', '3'), ('Dune', '1'), ('God Emperor of Dune', '4'), ('Dune Messiah', '2')], dune,
                   {0: ('3', True), 1: ('1', True), 2: ('4', True), 3: ('2', True)})
        self.check([('Dune', '7')], dune[1:], {})

    def test_paired_by_place_alone_is_not_sure(self):
        found = apple.match([('Ozma of Oz', '3'), ('Something Else', '4')], [apple.AppleBook(3, 'Ozma of Oz', '', '3'), apple.AppleBook(4, 'Zzz', '', '4')])
        self.assertEqual((found[0][1], found[1][1]), (True, False))


class Numbers(unittest.TestCase):

    def test_places(self):
        for label, want in (('Book 2.5', '2.5'), ('Book 10', '10'), ('Livre 3', '3'), ('Band 4', '4'), ('\u7b2c1\u5dfb', '1'), ('Catch-22', ''), ('1984', '')):
            with self.subTest(label=label):
                self.assertEqual(apple._position(label), want)

    def test_book_numbers(self):
        for text, want in (
            ('https://books.apple.com/au/book/x/id1146282021?uo=4', 1146282021),
            ('https://itunes.apple.com/us/book/x/id395544690?mt=11', 395544690),
            ('1146282021', 1146282021),
            (OZ_LINK, None), ('abc', None), ('', None),
        ):
            with self.subTest(text=text):
                self.assertEqual(apple.book_number(text), want)


if __name__ == '__main__':
    unittest.main()
