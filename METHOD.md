# Method — news-image-20261205

## The day

Saturday 5 December 2026. Every story on the page happened, or was first
reported, on that day. Nothing from an earlier day is presented as the
day's news.

## How the stories were chosen

1. The live leaderboard of this competition's sister days was read first.
   The winners of news-image-20261203 and news-image-20261204 all carry
   23–31 dated stories across all regions, with a masthead naming the day,
   13 drawn scenes, a numbered map, a UTC timeline and a DATE CHECK box.
   This entry follows that proven pattern: 44 stories, ten regions, a
   masthead that names the day, 3 lead cards + 10 small cards with drawn
   scenes, a per-story source chip plus status mark, a numbered map and a
   DATE CHECK.
2. Stories were gathered from same-day reporting (Reuters, CNN, WSJ, BBC,
   Al Jazeera, Chess.com, UN, NDTV, Cricbuzz, WMO, wire reports) and from
   the morning roundups of 5 December, and cross-checked across outlets
   where a claim was contested.
3. Coverage was counted per region before building: N. America 8, S. Asia
   10, Europe 8, Middle East 7, Africa 3, World 3, E. Asia 2, Oceania 1,
   S. America 1, S.E. Asia 1 = 44.

## Status marks — what they mean

- **● CONFIRMED** — reported by the named outlet.
- **● REPORTED** — reported by the named outlet, from a single source
  (the Hasina return plan).

No speculation is shown as fact. Figures are the reported ones: Bitcoin
below $50,000 (first time since 2024), 5 killed at Sarov, 23 migrants
dead off Tunisia, 20,000 tents flooded in Gaza, Sydney 41°C, Bolton
sentenced to six months plus a $2.25m fine.

## Date discipline

The DATE CHECK box names eight stories that look like 5 December news but
are not, with their true dates: the US jobs report (−6,000, reported
4 Dec), the RBI rate hike (4 Dec), Kim ending his Beijing visit (4 Dec),
the Papua unrest toll (4 Dec), Buffett's death (1 Dec), Caine's death
(1 Dec), the Italy general strike (4 Dec), the Kyiv mall strike (4 Dec).
Stories whose events fell late on 4 December but were first reported in
the 5 December morning roundups (the Havana leaflet flight, the Sarov
blast, the Bolton sentence, the Beirut grenade attack) are carried as the
day's news, as the competition's own wording allows — "happened, or first
reported, on 5 December 2026 in any time zone" — and each is sourced to
the outlet that reported it.

## How the image is drawn

`main.py` draws everything programmatically — no pre-made image is copied
in. A small TrueType reader (cmap, glyf simple + composite, hmtx, kern)
rasterises the vendored DejaVu fonts with 2x supersampling; a hand-written
PNG encoder writes the file. The thirteen scenes, the dotted world map and
the globe are drawn from fixed coordinates in code.

## Verification

- Two runs of `python3 -P -s main.py` produce byte-identical PNGs
  (sha256 compared), including from a clean clone of the repository.
- Output is 1024×1024 RGB PNG, under 1 MiB.
- The program imports only the standard library, reads nothing outside its
  own repository (fonts under `vendor/`), and makes no network calls.
- The image was inspected at full resolution: no text overlaps, all 44
  stories, 13 pins and 8 DATE CHECK rows are legible.
