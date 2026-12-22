# Build log

What changed in the interface, newest first. Earlier work is in the git history (`git log`).

## 2026-12-22: Frontend redesign

Branch `frontend-redesign`, starting from save point `9173ff0`. The backend (`ocsf/`, `config/`) is unchanged.

### What changed

- **Look:** a new light and dark theme with one readable typeface (Atkinson Hyperlegible) replaces the neon style on every page. Status is always shown with an icon and a word, not colour alone.
- **Home:** now turns a pasted log into OCSF. The log is on the left and the OCSF picture on the right. It reads JSON, XML, CEF, key=value, web server and syslog text. Leftover pieces can be placed by hand, and the result can be saved as a record.
- **Map:** now a picture of one type and its main parts, which you zoom into. A list view has every link.
- **Dashboard:** category tiles open to show their types and newest records. A strip shows your level, explored Log types and a next goal.
- **Points:** demo data no longer counts towards the level (it was showing Level 15 with nothing done).
- **Removed:** the loading screen, the city page, the old styles and fonts, and the Tailwind, GSAP and Cytoscape.js libraries. `/city/` still works and opens the home page.

### Map speed, before and after

Measured in a desktop browser on the development laptop.

| | Old circle graph | List view | Picture view |
|---|---|---|---|
| Frames per second | 21.4 (tier 1), 13.8 (tier 3) | 60 | 59.5 while zooming |
| Slowest frame | about 800 ms | not recorded | 33 ms |

Building tier 3 of the old graph took 994 ms. Switching type in the list view takes 39 ms.

### How it got here

- **Home, three versions.** First a translation walk-through (kept at `/home-classic/`), then a timeline of four logs, which looked bland and was replaced. The log reader is the third.
- **Map, three versions.** The circle graph was slow and unreadable. The three-column list was fast but looked like a flowchart, so it became the second view behind the picture.
- **Dropped from the brief:** the validation game and the extra home page sections (b) to (d). The lead only wanted the interface itself to be interactive.

### Checks

- 63 automated tests pass, up from 48.
- The log reader gives exactly the same fields as the hand-made mapping for all four of the original sample logs.
- All 276 types were checked on the map at two laptop and two phone sizes, with no cut-off or overlapping names. The home page samples were checked at five sizes.
- Text in the four map colours, and text on the log highlights, has a contrast of at least 5.4 to 1 in both themes (the usual minimum is 4.5 to 1).

### Known limits

- Not tried on a real phone, only in a phone-sized browser window.
- On phones, long IP addresses are shortened under the circles on the home page. The table below shows them in full.
- The reader recognises five Log types by itself: Authentication, Network, HTTP, DNS and Process Activity. For others you choose the type.
- Placing by hand offers a part's own fields and only a few nested ones, so a value such as a country (inside Location) cannot be placed.
