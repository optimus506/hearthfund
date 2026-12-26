# Writing a Hearthfund theme

These instructions are for a person or an AI assistant writing a theme for Hearthfund, a household budget app. A theme
changes only how the app looks. It is one JSON object with colours and named options: no CSS, no code, no pictures.

If you are an assistant: ask what feel or colours the person wants (one question is enough), then answer with the JSON
in one code block. They paste it into Hearthfund under Themes, "Or paste a theme", see it live, and save it if they
like it.

## Example

```json
{
  "format": 1,
  "name": "Forest",
  "light": {
    "background": "#eff4ec", "panel": "#fcfefa", "text": "#1d2b20",
    "accent": "#2f6b3f", "muted": "#55655a", "border": "#d3dfd0"
  },
  "dark": {
    "background": "#0f1712", "panel": "#18231b", "text": "#e4eee5",
    "accent": "#8fce9b", "muted": "#94a699", "border": "#2a3a2e"
  },
  "buttons": "soft",
  "corners": "round",
  "font": "system",
  "spacing": "cozy",
  "backdrop": "plain",
  "scene": "forest"
}
```

## Rules

- `format` is `1`. `name` is 1 to 40 characters. The whole file is at most 8 KB. Keys the app does not know are ignored.
- `light` and `dark` each hold a palette. Give both when you can; one that is left out is a copy of the other.
- Colours are `#rrggbb`:

| Key | Used for | Needed |
| --- | --- | --- |
| `background` | the page behind everything | yes |
| `panel` | boxes, cards and tables, close to `background` in brightness | yes |
| `text` | main text | yes |
| `accent` | links, main buttons, the current page | yes |
| `muted` | quiet text: hints, dates, column names | no, worked out |
| `border` | lines and borders | no, worked out |

- Options, the first value being the app's own look:

| Key | Values |
| --- | --- |
| `buttons` | `solid`, `outline`, `soft` |
| `corners` | `rounded`, `square`, `slight`, `round` |
| `font` | `system`, `rounded`, `wide`, `serif`, `mono` |
| `spacing` | `cozy`, `compact` |
| `backdrop` | `plain`, `gradient`, `dots`, `grid` |
| `scene` | `none`, `lagoon`, `forest`, `ledger`, `sunset`, `code` |

A scene is a drawing the app shows beside the page, by day with `light` and by night with `dark`: a fish tank, a
forest with lightning bugs, handwriting, a sunset sky, or raining code. A file cannot bring its own.

## Easy to read

- Aim for a contrast of at least 4.5 to 1 for `text`, `muted` and `accent` on both `background` and `panel`. The app
  warns below that, and refuses a theme whose `text` is below 3 to 1.
- In `light`, use a dark `accent`; in `dark`, a bright one.
- Leave some room above 4.5: shaded rows and the background style mix a little `accent` into the background.
- Green, amber and red, and the autopay and manual colours, are not part of a theme. They mean something in a budget,
  so the app sets them itself.
