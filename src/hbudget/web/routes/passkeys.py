"""Passkeys (D-143): the page under Account where a person adds and removes theirs, and signing in with one."""
from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import Field

from hbudget.db import passkeys, repo, users
from hbudget.web import passkeys as webauthn
from hbudget.web.deps import (
    ApiError,
    Conn,
    CurrentAuth,
    client_ip,
    page_context,
    second_factor,
    secure_cookies,
)
from hbudget.web.routes.api_household import Body
from hbudget.web.routes.auth import _render, _sign_in, _throttled
from hbudget.web.security import PASSKEY_COOKIE

router = APIRouter()

NOT_HERE = ('Passkeys need HTTPS and a name such as budget.example.com in the address bar; they do not work with an '
            'IP address.')
FAILED = 'That passkey was not accepted. Try again, or use your password.'


def _site(request: Request) -> str:
    rp = webauthn.site(request)
    if rp is None:
        raise ApiError(400, 'passkeys_unavailable', NOT_HERE)
    return rp


# ---------------------------------------------------------------- Account > Passkeys

@router.get('/account/passkeys', response_class=HTMLResponse)
def passkeys_page(request: Request, conn: Conn, auth: CurrentAuth) -> Response:
    ctx = page_context(request, conn, auth, title='Passkeys', page_data={'csrf': auth.csrf})
    ctx.update(site=webauthn.site(request), not_here=NOT_HERE, passkeys=passkeys.mine(conn, auth.user.id),
               two_factor=auth.user.two_factor, must_change=auth.user.must_change)
    return _render(request, 'passkeys.html', ctx)


class StartBody(Body):
    password: Annotated[str, Field(max_length=256)]


@router.post('/account/passkeys/start')
async def add_start(body: StartBody, request: Request, conn: Conn, auth: CurrentAuth) -> dict[str, Any]:
    """Begin adding a passkey. It is a new way in that outlives this session, so the password is asked again, and a
    code from a user with two-factor sign-in (D-095)."""
    rp = _site(request)
    if auth.user.must_change:
        # whoever handed out the temporary password could add their own passkey and keep it (D-117)
        raise ApiError(403, 'password_change', 'Choose your own password first (Account).')
    name = auth.user.username
    ok, why = await _throttled(request, conn, name,
                               lambda: users.verify_login(conn, name, body.password) == auth.user.id,
                               clears=not auth.user.two_factor)
    if not ok:
        raise ApiError(429 if why.startswith('Too many') else 503 if why else 400, 'invalid',
                       why or 'The password is not right.')
    second_factor(request, conn, auth.user)
    have = passkeys.mine(conn, auth.user.id)
    if len(have) >= passkeys.MAX_PASSKEYS:
        raise ApiError(400, 'invalid', 'You have %d passkeys already. Remove one first.' % len(have))
    options, state = webauthn.begin_add(request, rp, handle=passkeys.handle(conn, auth.user.id), username=name,
                                        have=have)
    passkeys.ask(conn, state, user_id=auth.user.id, session=auth.token)
    return {'publicKey': options}


class AddBody(Body):
    credential: dict[str, Any]
    name: Annotated[str, Field(max_length=passkeys.MAX_NAME)] = ''


@router.post('/account/passkeys/finish')
def add_finish(body: AddBody, request: Request, conn: Conn, auth: CurrentAuth) -> dict[str, Any]:
    rp = _site(request)
    state = passkeys.take(conn, auth.token, user_id=auth.user.id)
    if state is None:
        raise ApiError(400, 'invalid', 'That took too long. Start again.')
    try:
        cred_id, data, count = webauthn.finish_add(request, rp, state, body.credential)
        pid = passkeys.add(conn, auth.user.id, credential_id=cred_id, credential=data, rp_id=rp, name=body.name,
                           sign_count=count)
    except webauthn.Refused:
        raise ApiError(400, 'invalid', 'The passkey could not be checked. Try again.') from None
    except ValueError as e:
        raise ApiError(400, 'invalid', str(e)) from None
    repo.audit(conn, household_id=None, user_id=auth.user.id, action='passkey.add', row_id=str(pid))
    return {'id': pid}


@router.delete('/account/passkeys/{passkey_id}')
def remove(passkey_id: int, conn: Conn, auth: CurrentAuth) -> dict[str, Any]:
    """Only takes access away, so it asks for nothing: a lost phone must be quick to shut out."""
    if not passkeys.remove(conn, auth.user.id, passkey_id):
        raise ApiError(404, 'not_found', 'Not found.')
    repo.audit(conn, household_id=None, user_id=auth.user.id, action='passkey.remove', row_id=str(passkey_id))
    return {'ok': True}


# ---------------------------------------------------------------- signing in

def _held(conn: sqlite3.Connection, ip: str) -> None:
    wait = users.too_many_attempts(conn, '', ip)
    if wait:
        raise ApiError(429, 'too_many', 'Too many attempts. Try again in %d seconds.' % wait,
                       headers={'Retry-After': str(wait)})


@router.post('/login/passkey/start')
def sign_in_start(request: Request, response: Response, conn: Conn) -> dict[str, Any]:
    rp = _site(request)
    _held(conn, client_ip(request))
    options, state = webauthn.begin_sign_in(request, rp)
    response.set_cookie(PASSKEY_COOKIE, passkeys.ask(conn, state), httponly=True, samesite='strict',
                        secure=secure_cookies(request), path='/login', max_age=passkeys.CHALLENGE_MINUTES * 60)
    return {'publicKey': options}


class SignInBody(Body):
    credential: dict[str, Any]


@router.post('/login/passkey/finish')
def sign_in_finish(body: SignInBody, request: Request, response: Response, conn: Conn) -> dict[str, Any]:
    """The device and the person's fingerprint, face or PIN are two factors in one: no code is asked. Every refusal
    says the same, and counts towards the address's back-off."""
    rp = _site(request)
    ip = client_ip(request)
    _held(conn, ip)
    state = passkeys.take(conn, request.cookies.get(PASSKEY_COOKIE))
    if state is None:
        raise ApiError(400, 'expired', 'That took too long. Try again.')
    key = passkeys.find(conn, webauthn.credential_id(body.credential), rp)
    user = users.get_user(conn, key.user_id) if key else None
    try:
        if key is None or user is None or user.disabled:
            raise webauthn.Refused('unknown')
        count = webauthn.finish_sign_in(request, rp, state, body.credential, key, passkeys.handle(conn, user.id))
        if not passkeys.used(conn, key.id, count):
            raise webauthn.Refused('counter')
    except webauthn.Refused:
        users.record_attempt(conn, '', ip, False)
        repo.audit(conn, household_id=None, user_id=user.id if user else None, action='login.passkey.failed',
                   row_id=str(key.id) if key else None)
        raise ApiError(400, 'refused', FAILED) from None
    users.record_attempt(conn, user.username, ip, True)
    repo.audit(conn, household_id=None, user_id=user.id, action='login.ok', detail={'passkey': key.id})
    _sign_in(request, conn, user.id, response)
    response.delete_cookie(PASSKEY_COOKIE, path='/login')
    return {'to': '/'}
