#!/usr/bin/env python
"""Refresh the marked CLI help section without changing surrounding text."""

import os
from pathlib import Path

from charla.cli import build_parser

start = '<!-- START: DO NOT EDIT -->'
end = '<!-- END: DO NOT EDIT -->'
readme = Path('README.md')
text = readme.read_text(encoding='utf-8')
if text.count(start) != 1 or text.count(end) != 1 or text.index(start) > text.index(end):
    message = 'Expected one ordered pair of CLI help markers in README.md.'
    raise SystemExit(message)

os.environ['COLUMNS'] = '80'
os.environ['NO_COLOR'] = '1'
help_text = build_parser().format_help()
before, _, rest = text.partition(start)
after = rest.partition(end)[2]
readme.write_text(f'{before}{start}\n```text\n{help_text}```\n{end}{after}', encoding='utf-8')
