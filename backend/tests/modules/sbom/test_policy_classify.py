from app.modules.sbom.policy.classify import classify


def test_crypto_js_is_security() -> None:
    evidence = classify(
        "JavaScript library of crypto standards.",
        ["security", "crypto", "Hash", "MD5"],
        [],
    )
    assert "keyword: crypto" in evidence
    assert "keyword: hash" in evidence
    assert "description: crypto" in evidence


def test_pycrypto_classifier() -> None:
    evidence = classify(
        "Cryptographic modules for Python.",
        [],
        ["Programming Language :: Python", "Topic :: Security :: Cryptography"],
    )
    assert evidence == ["classifier: Topic :: Security :: Cryptography"]


def test_left_pad_is_not_security() -> None:
    assert classify("String left pad", [], []) == []


def test_whole_word_only() -> None:
    assert classify("signal processing", [], []) == []
