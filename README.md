# The World in One Day — Saturday 5 December 2026

[![make.fun · news-image-20261205](https://make.fun/badge/news-image-20261205.svg)](https://make.fun/bounty/news-image-20261205?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)
[![rank](https://make.fun/badge/news-image-20261205/abogobo-ai/news-image-20261205/rank.svg)](https://make.fun/bounty/news-image-20261205/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)
[![reward](https://make.fun/badge/news-image-20261205/abogobo-ai/news-image-20261205/reward.svg)](https://make.fun/bounty/news-image-20261205?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)

One image that sums up the world's news of **Saturday 5 December 2026**:
**44 dated stories from ten regions** — N. America 8, S. Asia 10, Europe 8,
Middle East 7, Africa 3, World 3, E. Asia 2, Oceania 1, S. America 1,
S.E. Asia 1 — on a single newspaper front page.

## What the image shows

- **Masthead** — "THE WORLD IN ONE DAY", the date, and the story count.
- **Subhead** — the three biggest stories: leaflets over Havana, Bitcoin
  below $50,000, hostages at Reko Diq.
- **KPI strip** — 44 stories, 10 regions, 13 drawn scenes, 15 sources.
- **Region strip** — the story count per region.
- **The day in UTC** — six slots, one big story each.
- **3 lead cards** — Havana, Bitcoin, Reko Diq, each with a drawn scene.
- **10 small cards** — each with its own drawn scene, source chip and
  status mark.
- **"AND ALSO — STORIES 14–44"** — the rest of the day, two columns.
- **"WHERE IT HAPPENED"** — a dotted world map with numbered pins 1–13.
- **DATE CHECK** — eight stories that are NOT 5 December, left out on
  purpose with their true dates.
- **Footer legend** — what each status mark means, and the source list.

## How it is built

`main.py` (Python 3.13, standard library only) draws the whole page and
writes `entry.png` (1024×1024, under 1 MiB). It resolves
`MAKEFUN_INPUT_DIR` / `MAKEFUN_OUTPUT_DIR` first; no input files are
needed — every story is data inside `main.py`. No network, no timestamps,
no randomness: the same repository always writes the same bytes.

Text is rendered by a small TrueType reader written for this entry, using
the DejaVu Sans and DejaVu Sans Bold fonts vendored under `vendor/`
(freely licensed; see `vendor/FONTS-LICENSE.txt`). The PNG encoder is
also written here (zlib + per-row filter choice).

## Run it

```sh
MAKEFUN_OUTPUT_DIR=out python3 -P -s main.py
# writes out/entry.png
```

Run it twice and compare: the two files are byte-identical.

## Method

See [METHOD.md](METHOD.md) for how the stories were chosen and verified.
