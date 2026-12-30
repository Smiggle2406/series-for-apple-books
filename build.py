#!/usr/bin/env python3
# Makes series-for-apple-books.zip, the file you load into calibre.

import zipfile
from pathlib import Path

here = Path(__file__).resolve().parent
source, target = here / 'plugin', here / 'series-for-apple-books.zip'

with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
    for f in sorted(source.rglob('*')):
        if f.is_file() and '__pycache__' not in f.parts and not f.name.startswith('.'):
            z.write(f, f.relative_to(source).as_posix())

print(f'Made {target.name}')
