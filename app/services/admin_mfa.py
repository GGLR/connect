"""Second-factor credentials. The setup and recovery codes have high random entropy."""

import base64
import io
import re
import secrets
import time
from hashlib import sha256

import pyotp
import qrcode
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.core.config import settings


def cipher():
    try:
        return Fernet(settings.ADMIN_TOTP_KEY)
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "Konfigurasi 2FA belum tersedia.") from exc


def new_seed(uid):
    return cipher().encrypt(f"{uid}:{pyotp.random_base32()}".encode()).decode()


def secret(uid, encrypted):
    try:
        owner, seed = cipher().decrypt(encrypted.encode()).decode().split(":", 1)
        if owner != str(uid):
            raise InvalidToken
        return seed
    except (InvalidToken, ValueError) as exc:
        raise HTTPException(503, "Kunci 2FA tidak tersedia.") from exc


def qr_image(seed, email):
    uri = pyotp.TOTP(seed).provisioning_uri(name=email, issuer_name="MERU Connect")
    data = io.BytesIO()
    qrcode.make(uri, box_size=6).save(data, format="PNG")
    return base64.b64encode(data.getvalue()).decode()


def valid_step(uid, encrypted, value, previous):
    if not re.fullmatch("[0-9]{6}", value):
        return None
    totp = pyotp.TOTP(secret(uid, encrypted))
    current = int(time.time()) // totp.interval
    for step in (current, current - 1, current + 1):
        if (previous is None or step > previous) and secrets.compare_digest(
            totp.at(step * totp.interval), value
        ):
            return step
    return None


def code_hash(code):
    return sha256(code.strip().replace("-", "").replace(" ", "").upper().encode()).hexdigest()


def recovery_codes():
    return ["-".join(secrets.token_hex(2).upper() for _ in range(6)) for _ in range(10)]
