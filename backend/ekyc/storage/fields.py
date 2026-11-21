"""Card fields at rest: AES-256-GCM per value, and keyed hashes.

OCR'd names, ID numbers and addresses are the most sensitive data the system keeps, so a
`cardfield` row stores them encrypted. The associated data names the row, the field and the
column ("<check_run_id>:<field>:ocr" or ":corrected"), so a value copied to another row or
field, or swapped with the applicant's correction (D-034), fails to decrypt. Every key is
derived from `IMAGE_STORE_KEY` with its own label, never the image key itself.

`keyed_hash` is HMAC-SHA256: a hash of a few unknown digits (an ID number) cannot be reversed
by trying every candidate without the key. `id_number_hash` lets #9 (and #10) compare ID
numbers without storing them, digits only, so "0792 0300 1234" and "079203001234" match.
"""

import hashlib
import hmac
import secrets
import uuid
from typing import Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

Column = Literal["ocr", "corrected"]


def _derive(key: str, label: str) -> bytes:
    if not key:
        raise ValueError("key is empty")
    return hashlib.sha256(f"{label}\0{key}".encode()).digest()


def keyed_hash(key: str, label: str, data: str) -> str:
    return hmac.new(_derive(key, label), data.encode(), "sha256").hexdigest()


def id_number_hash(key: str, id_number: str) -> str:
    return keyed_hash(key, "id-number", "".join(id_number.split()))


def _aad(check_run_id: uuid.UUID, field: str, column: Column) -> bytes:
    return f"{check_run_id}:{field}:{column}".encode()


class FieldCipher:
    def __init__(self, key: str) -> None:
        self._aead = AESGCM(_derive(key, "card-field"))

    def encrypt(
        self, value: str, *, check_run_id: uuid.UUID, field: str, column: Column
    ) -> bytes:
        nonce = secrets.token_bytes(12)
        aad = _aad(check_run_id, field, column)
        return nonce + self._aead.encrypt(nonce, value.encode(), aad)

    def decrypt(
        self, blob: bytes, *, check_run_id: uuid.UUID, field: str, column: Column
    ) -> str:
        try:
            aad = _aad(check_run_id, field, column)
            return self._aead.decrypt(blob[:12], blob[12:], aad).decode()
        except InvalidTag:
            raise ValueError(
                "field failed authentication (wrong key, row, field or column)"
            )
