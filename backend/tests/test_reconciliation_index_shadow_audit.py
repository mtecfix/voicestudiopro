import reconciliation_index_shadow_audit as audit


def test_shadow_audit_reports_exact_parity():
    expected = [
        {"pk": "USER#u1", "sk": "ASSET#a1", "GSI1PK": "RECONCILE#ASSET", "GSI1SK": "t#a1"},
        {"pk": "USER#u1", "sk": "REVOCATION#c1", "GSI1PK": "RECONCILE#REVOCATION", "GSI1SK": "t#u1#c1"},
    ]
    result = audit.compare_candidates(expected, list(expected))
    assert result["expected_count"] == 2
    assert result["actual_count"] == 2
    assert result["missing_count"] == 0
    assert result["unexpected_count"] == 0
    assert result["key_mismatch_count"] == 0


def test_shadow_audit_distinguishes_missing_unexpected_and_wrong_keys():
    expected = [
        {"pk": "USER#u1", "sk": "ASSET#a1", "GSI1PK": "RECONCILE#ASSET", "GSI1SK": "t#a1"},
        {"pk": "USER#u1", "sk": "ASSET#a2", "GSI1PK": "RECONCILE#ASSET", "GSI1SK": "t#a2"},
    ]
    actual = [
        {"pk": "USER#u1", "sk": "ASSET#a1", "GSI1PK": "RECONCILE#REVOCATION", "GSI1SK": "wrong"},
        {"pk": "USER#u2", "sk": "ASSET#a3", "GSI1PK": "RECONCILE#ASSET", "GSI1SK": "t#a3"},
    ]
    result = audit.compare_candidates(expected, actual)
    assert result["missing_count"] == 1
    assert result["unexpected_count"] == 1
    assert result["key_mismatch_count"] == 1


def test_shadow_audit_consumed_capacity_defaults_to_zero():
    assert audit._capacity_units({}) == 0.0
    assert audit._capacity_units({"ConsumedCapacity": {"CapacityUnits": 2.5}}) == 2.5
