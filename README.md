# Series for Apple Books

A calibre plugin that makes your own EPUBs stack as a series in Apple Books on a Mac or iPad, the way books from Apple's store do.

![The plugin window with three Oz books matched to Apple's numbers](docs/screenshot.png)

It looks up each book's number on Apple Books and puts it inside your EPUB. It doesn't touch Apple Books' own files.

## Install

1. Download [series-for-apple-books.zip](https://github.com/Smiggle2406/series-for-apple-books/raw/main/series-for-apple-books.zip). Don't unzip it.
2. In calibre, go to **Preferences > Plugins > Load plugin from file** and pick the zip.
3. Choose **The main toolbar** when it asks where to put the button, then restart calibre.

It needs calibre 7 or later. To update it, load the new zip the same way.

If you use Safari and get a folder instead of a zip, Safari unzipped it for you. Turn off **Open "safe" files after downloading** in Safari's General settings and download it again.

## Use it

1. Click any book in the series in calibre, then click **Apple series**.
2. In Apple Books, find the series, or any book in it, in the Book Store. Copy its link from the ... menu, paste it into the plugin and press **Get books**. Use your own country's store.
3. Check the matches, then press **Add to EPUBs**. If Apple's title is different from yours, the book is left unticked so you can check it first.
4. Press **Save copies** and add those files to Apple Books. Remove any older copies from Books first.

If a book isn't found, double-click its **Apple number** box and paste the link to that one book.

## Worth knowing

- Apple has to list the books as a series in your country's store.
- It only works on EPUBs. Books with DRM, and books bought from Apple, are left alone.
- Run it last. Converting or polishing a book in calibre takes the numbers out again.
- **Take out** removes the numbers if you change your mind.
- The series page in Books uses Apple's titles, and on my Mac it uses Apple's covers too. It also lists the volumes you don't have, with prices.
- These copies didn't sync through iCloud for me, so I add them to each device myself.
- The plugin only contacts Apple. If it has to search for a book, it sends that book's title and author. It doesn't use your Apple Account.

## How it works

Books from Apple's store have a small file inside called `iTunesMetadata.plist`, which says which series they belong to. The plugin adds one to the top level of your EPUB:

| Key | What it is | Example |
| --- | --- | --- |
| `itemId` and `item-id` | Apple's number for the book | `1146282021` |
| `seriesAdamId` | Apple's number for the series | `1146282022` |
| `seriesTitle` | The series name on Apple Books | `Oz` |
| `seriesSequenceNumber` | The book's place in the series | `1` |

The file also holds the title, author, genre, cover location and the book's own ID. There are no purchase or account details in it. Nothing else in the EPUB changes, and the plugin checks that every time it saves one.

The numbers come from the series page on books.apple.com. That page only lists the first ten books, so the plugin looks for any others with Apple's public search and checks that Apple lists them in the same series.

To do it by hand instead, see [my guide on MobileRead](https://www.mobileread.com/forums/showthread.php?t=377073).

## If something goes wrong

I've used it on calibre 9.14 on a Mac, and it's been tested on calibre 7.6 on Linux. I haven't tried Windows. It could stop working if Apple changes its pages or Apple Books.

Please open an issue and paste in the details from the error box. Don't attach the book.

## Build it yourself

`python3 build.py` makes the zip from the `plugin` folder. To run the tests, install lxml and run `python3 -m unittest discover tests`.

## Credits and licence

I made this with Claude, Anthropic's AI, which wrote the code. It isn't connected with Apple.

GPL v3. See [LICENSE](LICENSE).
