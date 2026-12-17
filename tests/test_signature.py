from app.domain.signature import (canonical_fix_key, log_fingerprint, make_signature, normalize_log_line)


def test_normalization_masks_volatile_tokens():
    a = normalize_log_line("2026-12-01T10:00:01Z ERROR pool exhausted host=10.0.0.5:5432 id=3f2a1b9c-1111-2222-3333-444455556666 n=42")
    b = normalize_log_line("2026-12-09T23:59:59Z ERROR pool exhausted host=10.9.9.9:5432 id=aaaaaaaa-1111-2222-3333-444455556666 n=7")
    assert a == b


def test_fingerprint_stable_across_ids_and_changes_with_error():
    f1 = log_fingerprint("INFO ok\nERROR pool exhausted after 30s (pool=20)")
    f2 = log_fingerprint("INFO different noise\nERROR pool exhausted after 45s (pool=50)")
    f3 = log_fingerprint("ERROR out of memory: killed process 123")
    assert f1 == f2 and f1 != f3 and log_fingerprint("all fine") == ""


def test_signature_is_service_plus_failure_mode():
    assert make_signature("Payments-API ", "DB Connection Pool!") == "payments-api:db_connection_pool"
    assert make_signature("a", "x") != make_signature("b", "x")


def test_canonical_fix_key():
    assert canonical_fix_key("Raise the pool limit!") == canonical_fix_key("raise pool limit")
