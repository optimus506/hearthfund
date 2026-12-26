"""Themes (D-135): a theme is a small JSON document of colours and named options, never CSS. `clean` keeps only what
the app knows, `stylesheet` writes the CSS variables for it, and `warnings` says what would be hard to read.

The person picks a few main colours; the related shades are worked out here. The colours that carry a meaning (good,
warning, bad, autopay, manual) are not part of a theme: they keep their hue and are only made lighter or darker
until they can be read on the theme's background.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

MAX_BYTES = 8 * 1024
MAX_NAME = 40
MODES = ('light', 'dark')
# the main colours: (key, label); muted and border may be left out and are then worked out
COLOURS = (('background', 'Page background'), ('panel', 'Boxes and cards'), ('text', 'Text'),
           ('accent', 'Links and main buttons'), ('muted', 'Quiet text'), ('border', 'Lines and borders'))
REQUIRED = ('background', 'panel', 'text', 'accent')

# option -> {value: (label, CSS variables)}; the first value is the app's own look
OPTIONS: dict[str, dict[str, tuple[str, dict[str, str]]]] = {
    'buttons': {
        'solid': ('Solid', {}),
        'outline': ('Outline', {'--btn-bg': 'transparent', '--btn-line': 'var(--field-line)',
                                '--btn-primary-bg': 'transparent', '--btn-primary-ink': 'var(--accent)'}),
        'soft': ('Soft', {'--btn-bg': 'var(--accent-soft)', '--btn-line': 'transparent'}),
    },
    'corners': {
        'rounded': ('Rounded', {}),
        'square': ('Square', {'--radius': '0px', '--radius-m': '0px', '--radius-s': '0px', '--radius-pill': '0px'}),
        'slight': ('Slightly rounded', {'--radius': '5px', '--radius-m': '4px', '--radius-s': '4px',
                                        '--radius-pill': '6px'}),
        'round': ('Very round', {'--radius': '18px', '--radius-m': '14px', '--radius-s': '16px'}),
    },
    'font': {
        'system': ('System', {}),
        'rounded': ('Rounded', {'--font': 'ui-rounded, "SF Pro Rounded", "Arial Rounded MT Bold", Nunito, Quicksand, '
                                          'system-ui, sans-serif'}),
        'wide': ('Wide', {'--font': 'Verdana, "DejaVu Sans", Geneva, sans-serif'}),
        'serif': ('Serif', {'--font': 'ui-serif, Cambria, "Noto Serif", "Times New Roman", serif'}),
        'mono': ('Typewriter', {'--font': 'ui-monospace, SFMono-Regular, Menlo, Consolas, "Roboto Mono", monospace'}),
    },
    'spacing': {
        'cozy': ('Cozy', {}),
        'compact': ('Compact', {'--gap': '12px', '--pad': '10px', '--row': '5px', '--cell': '3px',
                                '--btn-pad': '3px 9px'}),
    },
    'backdrop': {
        'plain': ('Plain', {}),
        'gradient': ('Gradient', {'--page-image': 'linear-gradient(var(--tint), var(--bg) 480px)',
                                  '--page-repeat': 'no-repeat'}),
        'dots': ('Dots', {'--page-image': 'radial-gradient(var(--tint) 2px, transparent 2.5px)',
                          '--page-size': '20px 20px'}),
        'grid': ('Grid', {'--page-image': 'linear-gradient(var(--tint) 1px, transparent 1px), '
                                          'linear-gradient(90deg, var(--tint) 1px, transparent 1px)',
                          '--page-size': '24px 24px'}),
    },
    # a drawing beside the page (static/js/scene.js); the app draws it, a theme only names it (D-137)
    'scene': {
        'none': ('None', {}),
        'lagoon': ('Fish tank', {}),
        'forest': ('Forest', {}),
        'ledger': ('Handwriting', {}),
        'sunset': ('Sunset sky', {}),
        'code': ('Raining code', {}),
    },
}
# the app's own look, as in app.css (tests check they match): every stylesheet states all of it, so a preview over
# another theme shows nothing of that one
BASE_LOOK = {
    '--radius': '10px', '--radius-m': '8px', '--radius-s': '7px', '--radius-pill': '999px',
    '--font': 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
    '--btn-bg': 'var(--surface)', '--btn-line': 'var(--line)', '--btn-primary-bg': 'var(--accent)',
    '--btn-primary-ink': 'var(--on-accent)', '--gap': '18px', '--pad': '14px', '--row': '9px', '--cell': '6px',
    '--btn-pad': '6px 11px', '--page-image': 'none', '--page-size': 'auto', '--page-repeat': 'repeat',
}
OPTION_LABELS = {'buttons': 'Buttons', 'corners': 'Corners', 'font': 'Font', 'spacing': 'Spacing',
                 'backdrop': 'Background style', 'scene': 'Scene'}

# the app's own colours with a meaning, as in app.css (tests check they match)
_FIXED = {
    'light': {'--whatif': '#8a4fb0', '--autopay': '#b6d7a8', '--autopay-ink': '#24552a', '--manual': '#ec9ba4',
              '--manual-ink': '#7c2531', '--good': '#276b43', '--warn': '#a35a00', '--bad': '#b3261e',
              '--f-in': '#2e8b57', '--f-debt': '#c8423b', '--f-home': '#3b6fb6', '--f-food': '#c99a12',
              '--f-card': '#e07b2e', '--f-util': '#2a9d8f', '--f-ins': '#7b5ea7', '--f-family': '#d0619a',
              '--f-other': '#8a93a5', '--f-save': '#9c6b30', '--f-savings': '#9c6b30'},
    'dark': {'--whatif': '#c99ae6', '--autopay': '#4a7341', '--autopay-ink': '#e3f3dc', '--manual': '#9a4652',
             '--manual-ink': '#fde6e9', '--good': '#7fcf9b', '--warn': '#f0b45c', '--bad': '#f2867d',
             '--f-in': '#6fcf97', '--f-debt': '#ef7b72', '--f-home': '#7aa6e0', '--f-food': '#f0c75a',
             '--f-card': '#f2a05c', '--f-util': '#5cc8bb', '--f-ins': '#b39ddb', '--f-family': '#ee8fbf',
             '--f-other': '#9aa3b5', '--f-save': '#d29b5f', '--f-savings': '#d29b5f'},
}


def _palette(background: str, panel: str, text: str, accent: str, muted: str, border: str) -> dict[str, str]:
    return {'background': background, 'panel': panel, 'text': text, 'accent': accent, 'muted': muted,
            'border': border}


def _builtin(name: str, light: dict[str, str], dark: dict[str, str], **options: str) -> dict[str, Any]:
    return {'format': 1, 'name': name, 'light': light, 'dark': dark,
            **{k: options.get(k, next(iter(v))) for k, v in OPTIONS.items()}}


DEFAULT = _builtin('Hearthfund',
                   _palette('#f3f5f9', '#ffffff', '#1c2433', '#36609c', '#5d6779', '#dde2ec'),
                   _palette('#11151d', '#1a202b', '#e7ebf3', '#8db3e2', '#8f98aa', '#2b3342'))
BUILTIN: dict[str, dict[str, Any]] = {
    'forest': _builtin('Forest',
                       _palette('#eff4ec', '#fcfefa', '#1d2b20', '#2f6b3f', '#55655a', '#d3dfd0'),
                       _palette('#0f1712', '#18231b', '#e4eee5', '#8fce9b', '#94a699', '#2a3a2e'),
                       corners='round', buttons='soft', scene='forest'),
    'lagoon': _builtin('Lagoon',
                      _palette('#e9f4f7', '#ffffff', '#10303a', '#0b6a80', '#435d66', '#cbe0e6'),
                      _palette('#08171d', '#0f232b', '#dff0f4', '#62c8dc', '#8aa6ae', '#1e3a44'),
                      backdrop='gradient', corners='round', scene='lagoon'),
    'sunset': _builtin('Sunset',
                       _palette('#fdf2ec', '#fffdfb', '#3a2230', '#a83a52', '#765a66', '#f0d9d0'),
                       _palette('#1c1220', '#281a2d', '#f7e8ee', '#ff9d8a', '#b59dab', '#40293f'),
                       backdrop='gradient', font='rounded', scene='sunset'),
    'ledger': _builtin('Ledger paper',
                       _palette('#f4eddc', '#fdf9ee', '#33291b', '#7a4a1e', '#6b5d48', '#ddd0b5'),
                       _palette('#1a1610', '#251f17', '#efe5d2', '#dfb27a', '#a99a82', '#3b3225'),
                       font='serif', corners='slight', backdrop='grid', buttons='outline',
                       scene='ledger'),
    'code': _builtin('Raining code',
                     _palette('#e8f3e9', '#f8fdf8', '#0c2413', '#0a6630', '#3f5f48', '#bcd8c1'),
                     _palette('#020703', '#08110a', '#c4f5cd', '#39ff6a', '#6fbd80', '#1b3d24'),
                     font='mono', corners='square', buttons='outline', scene='code'),
    'contrast': _builtin('High contrast',
                         _palette('#ffffff', '#ffffff', '#000000', '#0033a0', '#333333', '#555555'),
                         _palette('#000000', '#000000', '#ffffff', '#ffd400', '#d0d0d0', '#8c8c8c'),
                         corners='square', buttons='outline'),
}


class ThemeError(ValueError):
    """The document is not a theme; the message is for the person."""


# ---------------------------------------------------------------- reading a document
def _colour(value: Any, where: str) -> str:
    if isinstance(value, str):
        v = value.strip().lower()
        if re.fullmatch(r'#[0-9a-f]{6}', v):
            return v
        if re.fullmatch(r'#[0-9a-f]{3}', v):
            return '#' + ''.join(c * 2 for c in v[1:])
    raise ThemeError('%s must be a colour like #36609c.' % where)


def _clean_palette(raw: Any, mode: str) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise ThemeError('"%s" must hold the colours of the %s version.' % (mode, mode))
    for key in REQUIRED:
        if raw.get(key) is None:
            raise ThemeError('"%s" has no "%s" colour.' % (mode, key))
    out = {key: _colour(raw[key], '"%s" in "%s"' % (key, mode)) for key, _ in COLOURS if raw.get(key) is not None}
    out.setdefault('muted', _push(_mix(out['text'], out['background'], .35), [out['background'], out['panel']], 4.5))
    out.setdefault('border', _mix(out['panel'], out['text'], .15))
    return {key: out[key] for key, _ in COLOURS}


def clean(doc: Any) -> dict[str, Any]:
    """The theme with only known settings and valid values. Unknown keys are dropped; a version (light or dark) that
    is left out is the same as the other one. ThemeError when it cannot be used."""
    if not isinstance(doc, dict):
        raise ThemeError('This is not a theme file: it should be one JSON object.')
    try:
        size = len(json.dumps(doc))
    except (ValueError, RecursionError):
        raise ThemeError('This is not a theme file.') from None
    if size > MAX_BYTES:
        raise ThemeError('A theme file is at most 8 KB.')
    if type(doc.get('format', 1)) is not int or doc.get('format', 1) != 1:
        raise ThemeError('This theme is for another version of the app ("format" should be 1).')
    name = doc.get('name')
    name = ' '.join(''.join(c if c.isprintable() else ' ' for c in name).split()) if isinstance(name, str) else ''
    if not 1 <= len(name) <= MAX_NAME:
        raise ThemeError('A theme needs a name of 1 to %d characters.' % MAX_NAME)
    given = {mode: doc[mode] for mode in MODES if doc.get(mode) is not None}
    if not given:
        raise ThemeError('A theme needs colours under "light", "dark" or both.')
    palettes = {mode: _clean_palette(raw, mode) for mode, raw in given.items()}
    out: dict[str, Any] = {'format': 1, 'name': name}
    for mode in MODES:
        out[mode] = dict(palettes.get(mode) or next(iter(palettes.values())))
        p = out[mode]
        if min(contrast(p['text'], p['background']), contrast(p['text'], p['panel'])) < 3:
            raise ThemeError('The text could not be read in the %s version: make the text and the background '
                             'more different.' % mode)
    for key, values in OPTIONS.items():
        value = doc.get(key)
        if value is None:
            value = next(iter(values))
        if not isinstance(value, str) or value not in values:
            raise ThemeError('"%s" must be one of: %s.' % (key, ', '.join(values)))
        out[key] = value
    return out


# ---------------------------------------------------------------- colours
def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _mix(a: str, b: str, share: float) -> str:
    """`a` with `share` (0..1) of `b` in it."""
    return '#%02x%02x%02x' % tuple(round(x + (y - x) * share) for x, y in zip(_rgb(a), _rgb(b), strict=True))


def _luminance(h: str) -> float:
    r, g, b = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in (c / 255 for c in _rgb(h)))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """The WCAG contrast ratio of two colours, 1 to 21."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _push(colour: str, on: list[str], need: float) -> str:
    """`colour`, moved towards black or white only as far as it takes to reach `need` on every colour in `on`; when
    neither way gets there, the closest it can come."""
    def worst(c: str) -> float:
        return min(contrast(c, x) for x in on)
    steps = [_mix(colour, end, i / 20) for i in range(21) for end in ('#000000', '#ffffff')]
    return next((c for c in steps if worst(c) >= need), max(steps, key=worst))


def is_dark(palette: dict[str, str]) -> bool:
    return contrast(palette['panel'], '#ffffff') > contrast(palette['panel'], '#000000')


def shades(p: dict[str, str]) -> dict[str, str]:
    """Every colour variable of app.css for one palette."""
    bg, panel, accent = p['background'], p['panel'], p['accent']
    dark = is_dark(p)
    fixed = _FIXED['dark' if dark else 'light']
    soft, tint = _mix(panel, accent, .09 if dark else .13), _mix(bg, accent, .12)
    grounds = [bg, panel, soft, tint]
    out = {'--bg': bg, '--surface': panel, '--ink': p['text'], '--ink-2': _mix(p['text'], p['muted'], .6),
           '--ink-3': p['muted'], '--line': p['border'], '--field-line': _push(p['border'], [bg, panel], 3),
           '--accent': accent, '--accent-soft': soft, '--tint': tint,
           '--on-accent': panel if contrast(panel, accent) >= 4.5 else
           max(('#000000', '#ffffff'), key=lambda c: contrast(c, accent))}
    for k, v in fixed.items():
        if k in ('--good', '--warn', '--bad'):
            fill = _mix(panel, v, .13)
            out[k], out[k + '-soft'] = _push(v, [*grounds, fill], 4.5), fill
        elif k == '--whatif':
            out[k] = _push(v, [panel], 3)
        else:
            out[k] = v
    return out


def warnings(theme: dict[str, Any]) -> list[str]:
    """What would be hard to read, in plain words (WCAG AA: 4.5 to 1 for text)."""
    out: list[str] = []
    for mode in MODES:
        s = shades(theme[mode])
        grounds = {'--bg': 'the page background', '--surface': 'boxes', '--accent-soft': 'shaded rows'}
        if theme['backdrop'] != 'plain':
            grounds['--tint'] = 'the background style'
        for var, what in (('--ink', 'Text'), ('--ink-3', 'Quiet text'), ('--accent', 'Links')):
            bad = [name for g, name in grounds.items() if contrast(s[var], s[g]) < 4.5]
            if bad:
                out.append('%s version: %s may be hard to read on %s.' % (mode.capitalize(), what.lower(),
                                                                          ' and '.join(bad)))
        if min(contrast(s[k], s[g]) for k in ('--good', '--warn', '--bad') for g in ('--bg', '--surface')) < 4.5:
            out.append('%s version: the page background and the boxes are too different from each other for the '
                       'warning colours to show well on both.' % mode.capitalize())
    return out


# ---------------------------------------------------------------- the stylesheet
def _rule(theme: dict[str, Any], mode: str) -> str:
    dark = is_dark(theme[mode])
    return ' '.join('%s: %s;' % kv for kv in shades(theme[mode]).items()) + \
        ' color-scheme: %s;' % ('dark' if dark else 'light')


def stylesheet(theme: dict[str, Any]) -> str:
    """The theme as CSS variables, loaded after app.css with the same selectors. Only for a theme from `clean`."""
    chosen = dict(BASE_LOOK)
    for key, values in OPTIONS.items():
        chosen.update(values[theme[key]][1])
    look = ' '.join('%s: %s;' % kv for kv in chosen.items())
    light, dark = _rule(theme, 'light'), _rule(theme, 'dark')
    return (':root { %s %s }\n@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { %s } }\n'
            ':root[data-theme="dark"] { %s }\n' % (look, light, dark, dark))


def tag(theme: dict[str, Any]) -> str:
    """Changes whenever the stylesheet does: part of its address, so browsers can keep it."""
    return hashlib.sha256(stylesheet(theme).encode()).hexdigest()[:12]
