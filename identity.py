"""Validate proof references without accepting full Aadhaar numbers."""

import os
import re

from cryptography.fernet import Fernet
from db import DatabaseError

PATTERNS = {
    "Aadhaar": r"[0-9]{4}",
    "Passport": r"[A-Z0-9]{6,12}",
    "Voter ID": r"[A-Z]{3}[0-9]{7}",
    "Driving licence": r"[A-Z]{2}[0-9]{13,14}",
    "PAN card": r"[A-Z]{5}[0-9]{4}[A-Z]",
}


def protect(proof, value, index):
    number = re.sub(r"[- ]", "", value).upper()
    if proof not in PATTERNS or not re.fullmatch(PATTERNS[proof], number):
        tip = (
            "enter only the final 4 Aadhaar digits"
            if proof == "Aadhaar"
            else f"check the {proof} number"
        )
        raise ValueError(f"Passenger {index}, {tip}.")
    encrypted = None
    if proof != "Aadhaar":
        try:
            cipher = Fernet(os.environ["ID_ENCRYPTION_KEY"].encode("ascii"))
        except (KeyError, ValueError, UnicodeError):
            raise DatabaseError(
                "Document protection is not configured. Contact the administrator.", 503
            ) from None
        encrypted = cipher.encrypt(number.encode("ascii")).decode("ascii")
    return dict(suffix=number[-4:], encrypted=encrypted)
