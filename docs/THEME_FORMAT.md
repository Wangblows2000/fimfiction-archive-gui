# FAG theme format — `fag-theme` version 1

One portable theme format is shared by the desktop app, the Android app, the exported HTML readers
(modern and legacy) and the Dreamcast exporter. A theme package is a ZIP file with the extension
`.fagtheme`:

```
theme.json            the theme (required)
assets/<file>         images the theme refers to (optional): background, logos, preview
```

Every path inside `theme.json` is relative to the package root and must start with `assets/`. Paths from
the computer that made the theme are never stored, so a package works on any machine.

## theme.json

```json
{
  "format": "fag-theme",
  "version": 1,
  "id": "midnight-library",
  "name": "Midnight Library",
  "description": "Deep blue shelves and warm lamplight.",
  "author": "",
  "created": "2026-12-06T12:00:00",
  "base": "dark",
  "app":    { "bg": "#14182a", "text": "#e8e2d4", "accent": "#d9a441", "...": "..." },
  "reader": { "bg": "#1b2035", "fg": "#e6dfcf", "bg_image": "assets/background.jpg", "...": "..." },
  "logos":  { "app": "assets/logo-app.png", "reader": "assets/logo-reader.png" },
  "preview": "assets/preview.png"
}
```

| key | meaning |
|---|---|
| `format`, `version` | `"fag-theme"`, `1`. A reader that sees a higher version refuses the package. |
| `id` | Lower-case slug (`[a-z0-9-]`, at most 48 characters). It identifies the theme; on import, a clash with an existing theme is resolved by appending `-2`, `-3` and so on, so no theme is overwritten. |
| `name`, `description`, `author` | Free text shown in theme pickers. |
| `base` | `"light"` or `"dark"`. Every colour the theme leaves out comes from this built-in base. |
| `app` | Application colours (all optional), listed below. |
| `reader` | Reading appearance (all optional), listed below. |
| `logos` | Optional `app` and `reader` logo images. |
| `preview` | Optional preview image. |

Unknown keys are ignored, and new optional keys do not change the version.

### `app` colours (`#rrggbb`)

| key | used for |
|---|---|
| `top`, `top_text` | **Primary**: title bar / app bar and its text. |
| `side`, `side_hover`, `side_sel` | **Secondary**: sidebar / navigation background, hover and current item. |
| `accent`, `accent_text` | **Accent** (tertiary): primary buttons, progress bars, focus and the text on them. |
| `bg` | Window background. |
| `panel`, `card`, `card_head` | Panels, cards and card or table headers. |
| `text`, `muted` | Main and secondary text. |
| `border`, `border_soft` | Borders and separators. |
| `button`, `button_text` | Ordinary (non-primary) buttons. |
| `link`, `link_hover` | Links and the current item. |
| `select`, `hover` | Selection highlight and hover background. |
| `input` | Text fields. |
| `danger`, `ok`, `warn` | Status colours. |
| `progress_bg`, `top_input`, `shadow` | Progress track, search field in the title bar, shadows. |

### `reader` settings

| key | type | meaning |
|---|---|---|
| `bg`, `fg`, `head`, `link`, `muted`, `rule`, `mark` | colour | Page background, body text, headings, links, secondary text, rules and highlights. |
| `page_bg` | colour | Colour of the reading column (defaults to `bg`). |
| `page_opacity` | 0–1 | Opacity of the reading column over the background image (default 1). |
| `bg_image` | path | Background image or texture. |
| `bg_opacity` | 0–1 | Opacity of the background image (default 1). |
| `bg_size` | `cover` / `contain` / `auto` / `tile` | How the image is scaled; `tile` repeats it at its natural size. |
| `bg_position` | `center` / `top` / `bottom` / `left` / `right` | Where the image is anchored. |
| `bg_repeat` | bool | Repeat the image (implied by `tile`). |
| `overlay`, `overlay_opacity` | colour, 0–1 | Colour wash drawn over the image. |
| `font_family` | text | Font name; every platform falls back to a serif. |
| `font_size` | px | Body text size (desktop pixels; Android treats it as a relative size). |
| `line_height`, `paragraph_spacing` | number | Line height, and space after paragraphs in em. |
| `text_width`, `margin` | px | Maximum column width and side margin. |
| `indent` | bool | First-line paragraph indent. |

## Assets

* PNG or JPEG only (GIF is accepted on import and converted to PNG). At most 8 MB per file and 24 MB per
  package. Images are decoded and checked on import, and an asset that does not decode is dropped with a
  warning instead of failing the import.
* Logos are scaled to at most 512×512 on import.
* Importers reject absolute paths, `..`, drive letters, symbolic links and files outside `assets/`.

## Platform support

| feature | desktop | HTML reader | legacy HTML (no-JS / IE4+) | Android | Dreamcast |
|---|---|---|---|---|---|
| app colours | all | chrome (toolbar, lists) | page colours | mapped to app bar, cards, text and accent | library and reader palette (RGB565) |
| reader colours | all | all | `bgcolor` / `text` / `link` | all | text, background, headings, accent |
| background image | yes | yes | `<body background>` (opacity baked in) | yes | 640×480 RGB565 picture (`/FAG/T/nn.RAW`), composited at export |
| opacity / overlay | yes | yes (`rgba`, filter fallback) | baked into the image | yes | baked into the picture |
| fonts | yes | yes (CSS fallbacks) | `<font face>` | serif / sans / mono | bundled DejaVu Sans only |
| logos | yes | reader logo | reader logo | yes | no |

Theme choices are remembered by the desktop app (settings), Android (preferences), the HTML reader
(`localStorage`, falling back to a cookie), the legacy reader (cookie when JavaScript is on; otherwise it
uses the theme chosen at export) and the Dreamcast reader (VMU save).

## Built-in themes

`fimfiction-light` and `fimfiction-dark` (desktop defaults, read-only) and the reader-only `sepia`. The
example theme **Midnight Library** ships as `assets/themes/midnight-library.fagtheme` and is installed as an
editable theme on first start.
