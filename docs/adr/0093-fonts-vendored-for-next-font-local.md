# 0093. Fonts vendored for next/font/local

## Status
Accepted

## Date
2026-11-28

## Context
The dashboard uses IBM Plex Sans and IBM Plex Mono. The demo must work offline. `next/font/google` downloads the fonts from Google at build time, so a build without a network fails.

## Decision
The font files are part of the repository in `dashboard/src/fonts/` (woff2, Latin subset, Sans 400 to 700, Mono 400 to 600, taken from the Fontsource packages 5.3.0). `next/font/local` loads them in the root layout and exposes the CSS variables `--font-plex-sans` and `--font-plex-mono`. The token file adds a system font stack as fallback. The license files (SIL Open Font License 1.1) are stored next to the fonts.

## Consequences
- Build and runtime need no network for fonts.
- About 140 kB of binary files are in the repository.
- Characters outside the Latin subset fall back to the system font.
- A font update is a manual copy of new files.

## Alternatives rejected
- `next/font/google`: breaks the build when the network is missing.
- A link to Google Fonts at runtime: breaks the offline demo and sends requests to a third party.
- System fonts only: loses the look of the concept page.
