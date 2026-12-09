"""Decide whether a package looks like a crypto or security library."""

import re

SECURITY_TERMS = frozenset(
    {
        "crypto",
        "cryptography",
        "cipher",
        "encrypt",
        "encryption",
        "decrypt",
        "hash",
        "hmac",
        "jwt",
        "jose",
        "jws",
        "jwe",
        "tls",
        "ssl",
        "x509",
        "pki",
        "password",
        "bcrypt",
        "scrypt",
        "argon2",
        "pbkdf2",
        "csprng",
        "signature",
        "sign",
        "oauth",
        "authentication",
        "aes",
        "rsa",
        "sha256",
        "md5",
    }
)
SECURITY_CLASSIFIERS = ("Topic :: Security",)

_TERM_PATTERNS = {
    term: re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE)
    for term in sorted(SECURITY_TERMS)
}


def classify(description: str | None, keywords: list[str], classifiers: list[str]) -> list[str]:
    """Return the evidence that marks a package as security related; empty means it is not."""
    evidence: list[str] = []
    lowered = {keyword.strip().lower() for keyword in keywords}
    evidence.extend(f"keyword: {term}" for term in sorted(SECURITY_TERMS & lowered))
    evidence.extend(
        f"classifier: {classifier}"
        for classifier in classifiers
        if classifier.startswith(SECURITY_CLASSIFIERS)
    )
    if description:
        evidence.extend(
            f"description: {term}"
            for term, pattern in _TERM_PATTERNS.items()
            if pattern.search(description)
        )
    return evidence
