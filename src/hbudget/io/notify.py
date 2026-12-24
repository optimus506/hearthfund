"""Sending a reminder to a phone (Web Push), an e-mail address or a Discord channel (D-131).

Next to io/plaid.py this is the only module that opens outside connections, and nothing imports it while
HBUDGET_REMINDERS is off. Where it connects is fixed: the browsers' push services, discord.com, and the mail server
the admin configured. A member can therefore not point the server at an address of their own choosing.

A new channel is a class with `send(config, Note)` and an entry in the dict the web layer builds.
"""
from __future__ import annotations

import base64
import json
import os
import re
import smtplib
import ssl
import struct
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

TIMEOUT = 15
TTL = 24 * 3600                      # how long a push service keeps a message for a phone that is off
MAX_PUSH_TEXT = 2500                 # bytes; the encrypted record must stay under 4096
CONTACT = 'https://github.com/optimus506/hearthfund'      # push services want a contact; not the household's own
PUSH_HOSTS = ('fcm.googleapis.com', 'updates.push.services.mozilla.com', 'web.push.apple.com')
PUSH_SUFFIXES = ('.push.services.mozilla.com', '.push.apple.com', '.notify.windows.com')
DISCORD_HOSTS = ('discord.com', 'discordapp.com', 'ptb.discord.com', 'canary.discord.com')

Security = Literal['starttls', 'tls', 'none']
# (url, headers, body) -> HTTP status; tests pass a fake one, so the suite never opens a socket
Transport = Callable[[str, Mapping[str, str], bytes], int]


class NotifyError(Exception):
    """Sending failed; the text is safe to show. `gone`: the address no longer exists, so do not try it again."""

    def __init__(self, message: str, gone: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.gone = gone


@dataclass(frozen=True, slots=True)
class Note:
    title: str
    body: str
    path: str                        # the page to open, "/h/1/bills"
    link: str | None = None          # the same page as a full address, when the server knows its public one


class Channel(Protocol):
    def send(self, config: Mapping[str, str], note: Note) -> None: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def https(url: str, headers: Mapping[str, str], body: bytes) -> int:
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(
        context=ssl.create_default_context()))
    req = urllib.request.Request(url, data=body, method='POST',  # noqa: S310 - https to a host checked below
                                 headers={'User-Agent': 'hearthfund', **headers})
    try:
        with opener.open(req, timeout=TIMEOUT) as res:
            return int(res.status)
    except urllib.error.HTTPError as e:
        return int(e.code)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise NotifyError('Could not connect. Check the server\'s internet connection.') from None


# ---------------------------------------------------------------- Web Push (RFC 8030, 8188, 8291, 8292)

def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def push_config(endpoint: str, p256dh: str, auth: str) -> dict[str, str]:
    """A browser's subscription, checked: a known push service over https, and keys of the right shape."""
    from cryptography.hazmat.primitives.asymmetric import ec

    try:
        u = urlsplit(endpoint)
        host, port = (u.hostname or '').lower(), u.port
        ok = (u.scheme == 'https' and port in (None, 443) and u.username is None and u.password is None
              and (host in PUSH_HOSTS or host.endswith(PUSH_SUFFIXES)))
    except ValueError:
        ok = False
    if not ok or len(endpoint) > 1000 or not re.fullmatch(r'[\x21-\x7e]+', endpoint):
        raise ValueError('This browser\'s push service is not supported.')
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(p256dh))
        good = len(unb64(auth)) == 16
    except ValueError:
        good = False
    if not good:
        raise ValueError('The browser sent an unusable push key. Try again.')
    return {'endpoint': endpoint, 'p256dh': p256dh, 'auth': auth}


def new_vapid_key() -> str:
    from cryptography.hazmat.primitives.asymmetric import ec
    return b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, 'big'))


def _private(raw: str) -> Any:
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec.derive_private_key(int.from_bytes(unb64(raw), 'big'), ec.SECP256R1())


def _point(key: Any) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    raw: bytes = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return raw


def vapid_public(raw: str) -> str:
    return b64(_point(_private(raw)))


def _hkdf(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    from cryptography.hazmat.primitives.hashes import SHA256
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt(plain: bytes, p256dh: str, auth: str, *, sender: str | None = None, salt: bytes | None = None) -> bytes:
    """One aes128gcm record only that browser can read (RFC 8291). `sender` and `salt` are for the RFC's example."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    theirs = unb64(p256dh)
    key = _private(sender or new_vapid_key())
    salt = salt or os.urandom(16)
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    ours = _point(key)
    ikm = _hkdf(unb64(auth), shared, b'WebPush: info\x00' + theirs + ours, 32)
    cek = _hkdf(salt, ikm, b'Content-Encoding: aes128gcm\x00', 16)
    nonce = _hkdf(salt, ikm, b'Content-Encoding: nonce\x00', 12)
    return salt + struct.pack('!LB', 4096, len(ours)) + ours + AESGCM(cek).encrypt(nonce, plain + b'\x02', None)


def vapid_header(raw: str, endpoint: str, now: float) -> str:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.hashes import SHA256

    u = urlsplit(endpoint)
    claims = {'aud': 'https://%s' % u.netloc, 'exp': int(now) + 12 * 3600, 'sub': CONTACT}
    head = '.'.join(b64(json.dumps(x, separators=(',', ':')).encode())
                    for x in ({'typ': 'JWT', 'alg': 'ES256'}, claims))
    r, s = decode_dss_signature(_private(raw).sign(head.encode(), ec.ECDSA(SHA256())))
    return 'vapid t=%s.%s, k=%s' % (head, b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big')), vapid_public(raw))


def _cut(text: str, limit: int) -> str:
    raw = text.encode('utf-8')
    return text if len(raw) <= limit else raw[:limit - 3].decode('utf-8', 'ignore') + '…'


class Push:
    def __init__(self, vapid: str, transport: Transport = https) -> None:
        self.vapid = vapid
        self.transport = transport

    def send(self, config: Mapping[str, str], note: Note) -> None:
        # ensure_ascii off: \uXXXX escapes could make a long text outgrow the record
        data = json.dumps({'title': note.title, 'body': _cut(note.body, MAX_PUSH_TEXT), 'path': note.path},
                          ensure_ascii=False).encode('utf-8')
        status = self.transport(config['endpoint'], {
            'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', 'TTL': str(TTL),
            'Authorization': vapid_header(self.vapid, config['endpoint'], time.time()),
        }, encrypt(data, config['p256dh'], config['auth']))
        if status in (403, 404, 410):       # 403: subscribed with an earlier key of this server
            raise NotifyError('This device no longer accepts notifications. Turn them on again on the device.',
                              gone=True)
        if not 200 <= status < 300:
            raise NotifyError('The push service refused the message (%d).' % status)


# ---------------------------------------------------------------- Discord

def discord_config(url: str) -> dict[str, str]:
    """A channel's webhook address, reduced to its id and token: the host is ours, not the member's."""
    try:
        u = urlsplit(url.strip())
        host = (u.hostname or '').lower()
    except ValueError:
        u, host = urlsplit(''), ''
    m = re.fullmatch(r'/api(?:/v\d{1,2})?/webhooks/(\d{5,25})/([A-Za-z0-9_-]{20,200})/?', u.path)
    if u.scheme != 'https' or host not in DISCORD_HOSTS or not m:
        raise ValueError('That is not a Discord webhook address. It starts with https://discord.com/api/webhooks/')
    return {'id': m.group(1), 'token': m.group(2)}


def _plain(text: str) -> str:
    """No Discord formatting, links or mentions from a bill's name."""
    return re.sub(r'([\\*_~`|>#\[\]()<:@-])', r'\\\1', text)


class Discord:
    def __init__(self, transport: Transport = https) -> None:
        self.transport = transport

    def send(self, config: Mapping[str, str], note: Note) -> None:
        text = '**%s**\n%s' % (_plain(note.title), _plain(note.body))
        text = text[:1700] + ('\n<%s>' % note.link if note.link else '')
        body = json.dumps({'username': 'Hearthfund', 'content': text, 'allowed_mentions': {'parse': []}}).encode()
        status = self.transport('https://discord.com/api/webhooks/%s/%s' % (config['id'], config['token']),
                                {'Content-Type': 'application/json'}, body)
        if status in (401, 403, 404):
            raise NotifyError('Discord does not know this webhook any more. Remove it and add a new one.', gone=True)
        if not 200 <= status < 300:
            raise NotifyError('Discord refused the message (%d).' % status)


# ---------------------------------------------------------------- e-mail

def email_config(address: str) -> dict[str, str]:
    a = address.strip()
    if len(a) > 254 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", a):
        raise ValueError('That does not look like an e-mail address.')
    return {'to': a}


@dataclass(frozen=True)
class Email:
    host: str
    port: int
    security: Security
    sender: str
    user: str | None = None
    password: str | None = None

    def __repr__(self) -> str:       # never the password
        return 'Email(%s:%d)' % (self.host, self.port)

    def send(self, config: Mapping[str, str], note: Note) -> None:
        msg = EmailMessage()
        msg['From'], msg['To'], msg['Subject'] = self.sender, config['to'], note.title
        msg.set_content(note.body + ('\n\n' + note.link if note.link else '') + '\n')
        try:
            self._deliver(msg)
        except smtplib.SMTPAuthenticationError:
            raise NotifyError('The mail server refused the sign-in. Check HBUDGET_SMTP_USER and its '
                              'password.') from None
        except smtplib.SMTPRecipientsRefused:
            raise NotifyError('The mail server refused this address.') from None
        except ssl.SSLError:
            raise NotifyError('The mail server\'s encryption failed. Check HBUDGET_SMTP_SECURITY, the port and the '
                              'server\'s certificate.') from None
        except (smtplib.SMTPException, OSError):
            raise NotifyError('Could not send through the mail server. Check the HBUDGET_SMTP settings.') from None

    def _deliver(self, msg: EmailMessage) -> None:
        ctx = ssl.create_default_context()
        smtp = (smtplib.SMTP_SSL(self.host, self.port, timeout=TIMEOUT, context=ctx) if self.security == 'tls'
                else smtplib.SMTP(self.host, self.port, timeout=TIMEOUT))
        with smtp as s:
            if self.security == 'starttls':
                s.starttls(context=ctx)
            if self.user and self.password:
                s.login(self.user, self.password)
            s.send_message(msg)
