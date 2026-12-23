from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.db import models


@lru_cache(maxsize=4)
def _cipher(keys: tuple[str, ...]) -> MultiFernet:
    return MultiFernet([Fernet(key) for key in keys])


def cipher() -> MultiFernet:
    return _cipher(tuple(settings.FIELD_ENCRYPTION_KEYS))


class DecryptionError(Exception):
    pass


class EncryptedTextField(models.TextField):
    """Encrypts at rest with Fernet (AES-128-CBC + HMAC-SHA256). Not searchable by design."""

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return value if not value else cipher().encrypt(value.encode()).decode()

    def from_db_value(self, value, expression, connection):
        if not value:
            return value
        try:
            return cipher().decrypt(value.encode()).decode()
        except InvalidToken as exc:
            raise DecryptionError(
                "Stored secret cannot be decrypted. Is the right key in FIELD_ENCRYPTION_KEYS?"
            ) from exc
