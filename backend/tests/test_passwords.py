from app.auth.passwords import hash_password, needs_rehash, verify_password


def test_hash_is_argon2id_and_not_the_password() -> None:
    password_hash = hash_password("correct horse battery")

    assert password_hash.startswith("$argon2id$")
    assert "correct horse battery" not in password_hash


def test_same_password_gets_a_different_salt_each_time() -> None:
    assert hash_password("same password") != hash_password("same password")


def test_verify_accepts_the_right_password_only() -> None:
    password_hash = hash_password("correct horse battery")

    assert verify_password(password_hash, "correct horse battery")
    assert not verify_password(password_hash, "Correct horse battery")
    assert not verify_password(password_hash, "")


def test_verify_returns_false_for_a_malformed_hash() -> None:
    assert not verify_password("not-a-hash", "anything")


def test_fresh_hash_does_not_need_rehash() -> None:
    assert not needs_rehash(hash_password("password123"))
