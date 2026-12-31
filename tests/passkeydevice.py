"""A made-up phone for the passkey tests: it makes ES256 keys and signs answers as a browser would send them."""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256
from fido2 import cbor
from fido2.cose import ES256
from fido2.utils import websafe_decode, websafe_encode

PRESENT, VERIFIED, HAS_KEY = 0x01, 0x04, 0x40


class Device:
    def __init__(self, origin: str = 'https://testserver') -> None:
        self.origin = origin
        self.id = os.urandom(16)
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.handle = b''
        self.count = 0                  # 0: a synced passkey, which has no counter

    def _client(self, kind: str, challenge: str, **extra: Any) -> bytes:
        return json.dumps({'type': kind, 'challenge': challenge, 'origin': self.origin, 'crossOrigin': False,
                           **extra}).encode()

    def _auth(self, rp_id: str, flags: int) -> bytes:
        return hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + self.count.to_bytes(4, 'big')

    def _answer(self, **response: bytes) -> dict[str, Any]:
        return {'id': websafe_encode(self.id), 'rawId': websafe_encode(self.id), 'type': 'public-key',
                'response': {k: websafe_encode(v) for k, v in response.items()}, 'clientExtensionResults': {}}

    def make(self, options: dict[str, Any], *, flags: int = PRESENT | VERIFIED) -> dict[str, Any]:
        self.handle = websafe_decode(options['user']['id'])
        data = (self._auth(options['rp']['id'], flags | HAS_KEY) + bytes(16) + len(self.id).to_bytes(2, 'big') + self.id
                + cbor.encode(dict(ES256.from_cryptography_key(self.key.public_key()))))
        return self._answer(clientDataJSON=self._client('webauthn.create', options['challenge']),
                            attestationObject=cbor.encode({'fmt': 'none', 'attStmt': {}, 'authData': data}))

    def use(self, options: dict[str, Any], *, flags: int = PRESENT | VERIFIED, **extra: Any) -> dict[str, Any]:
        client = self._client('webauthn.get', options['challenge'], **extra)
        data = self._auth(options['rpId'], flags)
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(SHA256()))
        return self._answer(clientDataJSON=client, authenticatorData=data, signature=signature, userHandle=self.handle)
