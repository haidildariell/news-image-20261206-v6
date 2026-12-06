# The World in One Day — Sunday 6 December 2026

[![make.fun bounty](https://make.fun/badge/news-image-20261206.svg)](https://make.fun/bounty/news-image-20261206)
[![rank](https://make.fun/badge/news-image-20261206/haidildariell/news-image-20261206-v6/rank.svg)](https://make.fun/bounty/news-image-20261206)
[![reward](https://make.fun/badge/news-image-20261206/haidildariell/news-image-20261206-v6/reward.svg)](https://make.fun/bounty/news-image-20261206)

Entry for the make.fun bounty [news-image-20261206](https://make.fun/bounty/news-image-20261206): sum up 6 December's world news in one image.

A one-page broadsheet of Sunday 6 December 2026: a masthead naming the day, the Hormuz tanker story as hero with an illustrated tanker, a world map with 13 numbered pins, 12 illustrated story cards, 27 further briefs (40 stories in total, 8 regions), a UTC timeline, a day-in-numbers strip, and a clearly marked DATE CHECK box that keeps other days' stories out of the main grid. Unverified claims are labelled REPORTED on the page itself.

## Run

    python3 main.py

Writes `/output/entry.png` (1024x1024). Python 3.13 standard library only — the renderer, TrueType parser and PNG encoder are all in `main.py`; the subsetted DejaVu fonts are embedded in `font_data.py`. Output is deterministic: byte-identical across runs.
