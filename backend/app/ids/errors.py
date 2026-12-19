import unicodedata


class InvalidIdError(ValueError):
    """Raised when text cannot possibly be an ID. Unknown codes are NOT errors; see the parsers."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def clean(raw: object) -> str:
    """Trim and convert any Unicode decimal digits (Odia, Devanagari, full-width) to ASCII.

    Students on Odia keyboards may type ୨୩୦୧... and that must work. Only characters in the
    Unicode "Nd" category are converted, so letters and symbols are never rewritten.
    """
    if not isinstance(raw, str):
        raise InvalidIdError("not_text", "ID must be text")
    out = []
    for ch in raw.strip():
        out.append(str(unicodedata.decimal(ch)) if unicodedata.category(ch) == "Nd" else ch)
    return "".join(out)
