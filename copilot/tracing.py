"""Keep diagnostic fields local and redact recognizable identity numbers."""
import re
from time import perf_counter

PAN = re.compile(r"(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])", re.I)
AADHAAR = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")


def elapsed(start):
    return round((perf_counter() - start) * 1000, 3)


def redact(value):
    if isinstance(value, str):
        return PAN.sub("[PAN redacted]", AADHAAR.sub("[Aadhaar redacted]", value))
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    return value
