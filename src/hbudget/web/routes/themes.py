"""Themes (D-135): the page, the chosen theme's stylesheet, and the API the page uses. Everything is the signed-in
user's own; nothing here reads or changes a household."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from hbudget.db import themes, users
from hbudget.web import theme as looks
from hbudget.web.deps import ApiError, Conn, CurrentAuth, page_context, theme_of

router = APIRouter()
GUIDE = Path(__file__).resolve().parent.parent / 'static' / 'theme-guide.md'
Doc = Annotated[Any, Body(embed=True)]


def _clean(doc: Any) -> dict[str, Any]:
    try:
        return looks.clean(doc)
    except looks.ThemeError as e:
        raise ApiError(422, 'bad_theme', str(e)) from None


def _state(conn: Conn, user_id: int) -> dict[str, Any]:
    user = users.get_user(conn, user_id)
    assert user is not None
    current = user.theme if theme_of(conn, user) else None
    builtin = [{'id': '', 'doc': looks.DEFAULT}, *({'id': k, 'doc': v} for k, v in looks.BUILTIN.items())]
    mine = [{'id': 'my:%d' % i, 'doc': doc} for i, doc in themes.listing(conn, user_id)]
    return {'current': current or '', 'builtin': builtin, 'mine': mine, 'motion': user.scene_motion}


@router.get('/account/themes', response_class=HTMLResponse)
def themes_page(request: Request, conn: Conn, auth: CurrentAuth) -> Response:
    options = [(key, looks.OPTION_LABELS[key], [(v, label) for v, (label, _) in values.items()])
               for key, values in looks.OPTIONS.items()]
    ctx = page_context(request, conn, auth, title='Themes', page_data={'csrf': auth.csrf},
                       scene_js=True, colours=looks.COLOURS, options=options, max_name=looks.MAX_NAME)
    return request.app.state.templates.TemplateResponse(request, 'themes.html', ctx)  # type: ignore[no-any-return]


@router.get('/account/theme.css')
def theme_css(conn: Conn, auth: CurrentAuth, v: str = '') -> Response:
    """The chosen theme's stylesheet. Its address carries a tag of the content, so a browser may keep it."""
    theme = theme_of(conn, auth.user)
    keep = theme is not None and v == looks.tag(theme)
    return Response(looks.stylesheet(theme) if theme else '', media_type='text/css',
                    headers={'Cache-Control': 'private, max-age=31536000, immutable' if keep else 'no-store'})


@router.get('/account/themes/guide')
def theme_guide(auth: CurrentAuth) -> Response:
    """How to write a theme file, for a person or an AI assistant."""
    return PlainTextResponse(GUIDE.read_text(encoding='utf-8'))


@router.get('/account/themes/{theme_id}/theme.json')
def export_theme(theme_id: str, conn: Conn, auth: CurrentAuth) -> Response:
    doc = looks.DEFAULT if theme_id == 'default' else looks.BUILTIN.get(theme_id)
    if doc is None and re.fullmatch(r'my:[0-9]{1,15}', theme_id):
        doc = themes.get(conn, auth.user.id, int(theme_id[3:]))
    if doc is None:
        raise ApiError(404, 'not_found', 'Not found.')
    slug = re.sub(r'[^a-z0-9]+', '-', doc['name'].lower()).strip('-') or 'my'
    return Response(json.dumps(doc, indent=2, ensure_ascii=False) + '\n', media_type='application/json',
                    headers={'Content-Disposition': 'attachment; filename="%s-theme.json"' % slug})


@router.get('/api/themes')
def list_themes(conn: Conn, auth: CurrentAuth) -> dict[str, Any]:
    return _state(conn, auth.user.id)


@router.put('/api/themes/current')
def choose_theme(conn: Conn, auth: CurrentAuth,
                 theme: Annotated[str, Body(embed=True, max_length=40)]) -> dict[str, Any]:
    mine = re.fullmatch(r'my:[0-9]{1,15}', theme) and themes.get(conn, auth.user.id, int(theme[3:]))
    if theme and theme not in looks.BUILTIN and not mine:
        raise ApiError(404, 'not_found', 'That theme is gone.')
    themes.choose(conn, auth.user.id, theme or None)
    return _state(conn, auth.user.id)


@router.put('/api/themes/motion')
def set_motion(conn: Conn, auth: CurrentAuth,
               motion: Annotated[str, Body(embed=True, max_length=10)]) -> dict[str, Any]:
    if motion not in themes.MOTIONS:
        raise ApiError(400, 'validation', 'Choose moving, still or off.')
    themes.set_motion(conn, auth.user.id, motion)
    return _state(conn, auth.user.id)


@router.post('/api/themes/preview')
def preview_theme(auth: CurrentAuth, doc: Doc) -> dict[str, Any]:
    """What a theme would look like, without saving it: also how a theme file is checked before it is imported."""
    theme = _clean(doc)
    return {'doc': theme, 'css': looks.stylesheet(theme), 'warnings': looks.warnings(theme)}


@router.post('/api/themes')
def create_theme(conn: Conn, auth: CurrentAuth, doc: Doc) -> dict[str, Any]:
    theme = _clean(doc)
    try:
        themes.save(conn, auth.user.id, theme)
    except ValueError as e:
        raise ApiError(409, 'too_many', str(e)) from None
    return _state(conn, auth.user.id)


@router.put('/api/themes/{theme_id}')
def update_theme(theme_id: int, conn: Conn, auth: CurrentAuth, doc: Doc) -> dict[str, Any]:
    theme = _clean(doc)
    if themes.save(conn, auth.user.id, theme, theme_id) is None:
        raise ApiError(404, 'not_found', 'That theme is gone.')
    return _state(conn, auth.user.id)


@router.delete('/api/themes/{theme_id}')
def delete_theme(theme_id: int, conn: Conn, auth: CurrentAuth) -> dict[str, Any]:
    if not themes.delete(conn, auth.user.id, theme_id):
        raise ApiError(404, 'not_found', 'That theme is gone.')
    return _state(conn, auth.user.id)
