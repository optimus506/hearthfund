"""Checking passkeys (WebAuthn, D-143) with the fido2 library, which is loaded only when a passkey is added or used.

A passkey belongs to a host name (the "RP ID"): browsers offer it only there, over HTTPS (or on localhost), and not
at all for an IP address. `site` says whether this request can use them."""
from __future__ import annotations

import ipaddress
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from fastapi import Request

from hbudget.db.passkeys import Passkey

from .deps import is_https, settings_of

if TYPE_CHECKING:
    from fido2.server import Fido2Server

NAME = 'Hearthfund'
TIMEOUT_MS = 120_000


class Refused(Exception):
    """The device's answer is not right."""


def site(request: Request) -> str | None:
    """The host name passkeys belong to here, or None when the browser would refuse them."""
    host = (request.url.hostname or '').lower()
    if host == 'localhost':
        return host
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    public = urlsplit((settings_of(request).public_url or '').lower())
    # a proxy that does not pass X-Forwarded-Proto on: the configured address says it is HTTPS
    return host if host and (is_https(request) or (public.scheme == 'https' and public.hostname == host)) else None


def _server(request: Request, rp_id: str) -> Fido2Server:
    from fido2.server import Fido2Server, reject_cross_origin
    from fido2.webauthn import AttestationConveyancePreference, PublicKeyCredentialRpEntity
    origins = settings_of(request).allowed_origins()

    def origin_ok(origin: str) -> bool:
        parts = urlsplit(origin.lower())
        return (origin.lower() in origins and parts.hostname == rp_id
                and (parts.scheme == 'https' or rp_id == 'localhost'))
    return Fido2Server(PublicKeyCredentialRpEntity(id=rp_id, name=NAME), verify_origin=origin_ok, timeout=TIMEOUT_MS,
                       attestation=AttestationConveyancePreference.NONE, verify_top_origin=reject_cross_origin)


def begin_add(request: Request, rp_id: str, *, handle: bytes, username: str,
              have: list[Passkey]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(what the browser needs to make a passkey, the state to keep). It must be one that can be used without typing
    a username, and that checks the person (fingerprint, face or PIN)."""
    from fido2.webauthn import (
        AttestedCredentialData,
        PublicKeyCredentialUserEntity,
        ResidentKeyRequirement,
        UserVerificationRequirement,
    )
    options, state = _server(request, rp_id).register_begin(
        PublicKeyCredentialUserEntity(id=handle, name=username, display_name=username),
        credentials=[AttestedCredentialData(k.credential) for k in have if k.rp_id == rp_id],
        resident_key_requirement=ResidentKeyRequirement.REQUIRED,
        user_verification=UserVerificationRequirement.REQUIRED)
    return dict(options)['publicKey'], state


def finish_add(request: Request, rp_id: str, state: dict[str, Any], answer: dict[str, Any]) -> tuple[bytes, bytes, int]:
    """(credential id, credential data, counter) of the new passkey. Refused when the answer is not right."""
    server = _server(request, rp_id)
    try:
        got = server.register_complete(state, answer)
        assert got.credential_data is not None      # register_complete checks it
        return got.credential_data.credential_id, bytes(got.credential_data), got.counter
    except Exception as e:                          # whatever a made-up answer breaks, it is refused
        raise Refused(str(e)) from None


def begin_sign_in(request: Request, rp_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The question for any passkey of this site: the device lists the accounts, the server names none."""
    from fido2.webauthn import UserVerificationRequirement
    options, state = _server(request, rp_id).authenticate_begin(user_verification=UserVerificationRequirement.REQUIRED)
    return dict(options)['publicKey'], state


def credential_id(answer: dict[str, Any]) -> bytes:
    from fido2.utils import websafe_decode
    try:
        return websafe_decode(answer['rawId'])
    except Exception:
        return b''


def finish_sign_in(request: Request, rp_id: str, state: dict[str, Any], answer: dict[str, Any], key: Passkey,
                   handle: bytes) -> int:
    """The device's counter when `key` signed the answer for this user; else Refused."""
    from fido2.webauthn import AttestedCredentialData, AuthenticationResponse
    server = _server(request, rp_id)
    try:
        got = AuthenticationResponse.from_dict(answer)
        server.authenticate_complete(state, [AttestedCredentialData(key.credential)], got)
        if got.response.user_handle != handle:      # always there for a passkey used without a username
            raise ValueError('The passkey belongs to another account.')
        return got.response.authenticator_data.counter
    except Exception as e:
        raise Refused(str(e)) from None
