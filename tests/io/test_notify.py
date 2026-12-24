"""The three ways a reminder leaves the server (D-131), against fake transports: no socket is opened."""
from __future__ import annotations

import json
import smtplib
from typing import Any, ClassVar

import pytest

from hbudget.io import notify as n

NOTE = n.Note('1 bill needs a look', 'Due today: Water', '/h/1/bills', 'https://budget.example/h/1/bills')
# the example of RFC 8291, appendix A
P256DH = 'BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4'
UA_PRIVATE = 'q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94'
AUTH = 'BTBZMqHH6r4Tts7J_aSIgg'
ENDPOINT = 'https://fcm.googleapis.com/fcm/send/abc'
HOOK = 'https://discord.com/api/webhooks/123456789012345678/' + 'a' * 68


def decrypt(body: bytes) -> bytes:
    """What the browser does with the record."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, sender, data = body[:16], body[21:86], body[86:]
    secret = n._private(UA_PRIVATE).exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),
                                                                                                    sender))
    ikm = n._hkdf(n.unb64(AUTH), secret, b'WebPush: info\x00' + n.unb64(P256DH) + sender, 32)
    plain = AESGCM(n._hkdf(salt, ikm, b'Content-Encoding: aes128gcm\x00', 16)).decrypt(
        n._hkdf(salt, ikm, b'Content-Encoding: nonce\x00', 12), data, None)
    assert plain[-1:] == b'\x02'
    return plain[:-1]


def test_push_encryption_matches_the_rfc_example():
    out = n.encrypt(b'When I grow up, I want to be a watermelon', P256DH, AUTH,
                    sender='yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw', salt=n.unb64('DGv6ra1nlYgDCS1FRnbzlw'))
    assert n.b64(out) == ('DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS'
                          '6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4'
                          'a-fN')


def test_push_sends_a_signed_record_only_the_device_can_read():
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    from cryptography.hazmat.primitives.hashes import SHA256
    key, calls = n.new_vapid_key(), []
    push = n.Push(key, lambda u, h, b: calls.append((u, h, b)) or 201)
    push.send(n.push_config(ENDPOINT, P256DH, AUTH), NOTE)
    url, headers, body = calls[0]
    assert url == ENDPOINT and b'Water' not in body
    assert json.loads(decrypt(body)) == {'title': NOTE.title, 'body': NOTE.body, 'path': '/h/1/bills'}
    token, k = headers['Authorization'].removeprefix('vapid t=').split(', k=')
    head, claims, sig = token.split('.')
    assert k == n.vapid_public(key) and json.loads(n.unb64(claims))['aud'] == 'https://fcm.googleapis.com'
    raw = n.unb64(sig)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), n.unb64(k)).verify(
        encode_dss_signature(int.from_bytes(raw[:32], 'big'), int.from_bytes(raw[32:], 'big')),
        ('%s.%s' % (head, claims)).encode(), ec.ECDSA(SHA256()))
    push.send({'endpoint': ENDPOINT, 'p256dh': P256DH, 'auth': AUTH}, n.Note('t', 'é' * 5000, '/h/1/bills'))
    assert len(calls[1][2]) <= 4096


@pytest.mark.parametrize('status,gone', [(410, True), (404, True), (403, True), (500, False), (302, False)])
def test_push_failures(status: int, gone: bool):
    with pytest.raises(n.NotifyError) as e:
        n.Push(n.new_vapid_key(), lambda *a: status).send({'endpoint': ENDPOINT, 'p256dh': P256DH, 'auth': AUTH}, NOTE)
    assert e.value.gone is gone


@pytest.mark.parametrize('endpoint', [
    'http://fcm.googleapis.com/x', 'https://192.168.1.1/x', 'https://fcm.googleapis.com.evil.example/x',
    'https://evilpush.apple.com.example/x', 'https://fcm.googleapis.com:4430/x', 'https://a' + '@fcm.googleapis.com/x',
    'https://fcm.googleapis.com/x\nHost: y', 'https://[::1', 'https://localhost/x'])
def test_push_goes_only_to_known_push_services(endpoint: str):
    with pytest.raises(ValueError, match='not supported'):
        n.push_config(endpoint, P256DH, AUTH)


def test_push_keys_are_checked():
    assert n.push_config('https://web.push.apple.com/x', P256DH, AUTH)['auth'] == AUTH
    assert n.push_config('https://wns2-by3p.notify.windows.com/w/?token=x', P256DH, AUTH)
    for p, a in ((P256DH[:-4], AUTH), (P256DH, 'abcd'), ('é', AUTH)):
        with pytest.raises(ValueError):
            n.push_config(ENDPOINT, p, a)


def test_discord_address_is_reduced_to_id_and_token():
    want = {'id': '123456789012345678', 'token': 'a' * 68}
    assert n.discord_config(' %s ' % HOOK) == want
    assert n.discord_config(HOOK.replace('discord.com/api', 'discordapp.com/api/v10')) == want
    for bad in ('https://evil.example/api/webhooks/123456789012345678/' + 'a' * 68, HOOK.replace('https', 'http'),
                HOOK + '/../../x', 'https://discord.com/channels/1/2', '', 'https://[::1'):
        with pytest.raises(ValueError, match='webhook'):
            n.discord_config(bad)


def test_discord_message_cannot_mention_or_format():
    calls: list[Any] = []
    d = n.Discord(lambda u, h, b: calls.append((u, json.loads(b))) or 204)
    d.send(n.discord_config(HOOK), n.Note('1 bill', '@everyone **[x](http://y)**', '/h/1/bills', NOTE.link))
    url, body = calls[0]
    assert url == HOOK and body['allowed_mentions'] == {'parse': []}
    assert '\\@everyone \\*\\*\\[x\\]\\(' in body['content'] and body['content'].endswith('<%s>' % NOTE.link)
    with pytest.raises(n.NotifyError) as e:
        n.Discord(lambda *a: 404).send(n.discord_config(HOOK), NOTE)
    assert e.value.gone


class FakeSMTP:
    log: ClassVar[list[Any]] = []
    fail: Exception | None = None

    def __init__(self, host: str, port: int, **kw: Any) -> None:
        self.log.append(('connect', host, port))

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def starttls(self, context: Any) -> None:
        assert context.check_hostname
        self.log.append('starttls')

    def login(self, user: str, password: str) -> None:
        self.log.append(('login', user))
        if self.fail:
            raise self.fail

    def send_message(self, msg: Any) -> None:
        self.log.append(msg)


def test_email(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(smtplib, 'SMTP', FakeSMTP)
    monkeypatch.setattr(FakeSMTP, 'log', [])
    mail = n.Email('mail.example', 587, 'starttls', 'Budget <budget@example.com>', 'me', 'pw')
    mail.send(n.email_config('someone@example.com'), NOTE)
    assert FakeSMTP.log[:3] == [('connect', 'mail.example', 587), 'starttls', ('login', 'me')]
    msg = FakeSMTP.log[3]
    assert msg['To'] == 'someone@example.com' and msg['Subject'] == NOTE.title
    assert msg.get_content() == 'Due today: Water\n\nhttps://budget.example/h/1/bills\n'
    assert 'pw' not in repr(mail)
    for err, text in ((smtplib.SMTPAuthenticationError(535, b'no'), 'sign-in'), (OSError(), 'HBUDGET_SMTP')):
        monkeypatch.setattr(FakeSMTP, 'fail', err)
        with pytest.raises(n.NotifyError, match=text):
            mail.send({'to': 'someone@example.com'}, NOTE)


@pytest.mark.parametrize('bad', ['', 'x', 'a@b', 'a@b.c, d@e.f', 'a@b.c\nBcc: d@e.f', 'A <a@b.c>'])
def test_bad_addresses(bad: str):
    with pytest.raises(ValueError):
        n.email_config(bad)
