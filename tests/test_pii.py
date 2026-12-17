from app.pii import contains_pii, mask_pii


def test_masks_all_fabricated_pii_types():
    text = ("User locked out. Contact Kasun Perera at kasun.perera12@example-corp.test or +94 77 123 4567. "
            "NIC 199012345678, old NIC 901234567V, employee EMP-48213, password: Hunter2!, "
            "card 4111 1111 1111 1111, key AKIAABCDEFGHIJKLMNOP")
    r = mask_pii(text)
    for raw in ["Kasun", "Perera", "kasun.perera12", "123 4567", "199012345678", "901234567V",
                "EMP-48213", "Hunter2", "4111", "AKIAABCD"]:
        assert raw not in r.text, raw
    for entity in ["NAME", "EMAIL", "PHONE", "LK_NIC", "EMPLOYEE_ID", "PASSWORD", "CARD", "AWS_KEY"]:
        assert r.counts.get(entity, 0) >= 1, entity


def test_technical_details_are_kept():
    text = "Replication lag on PostgreSQL orders replica is over 300 seconds on srv-442 port 5432, release 2.10.3"
    r = mask_pii(text)
    assert r.text == text and not r.found


def test_lowercase_words_after_keyword_are_not_names():
    assert "[NAME]" not in mask_pii("user locked out after MFA change").text


def test_non_luhn_number_not_treated_as_card():
    assert "CARD" not in mask_pii("ticket 1234567890123").counts


def test_contains_pii():
    assert contains_pii("email me at a.b@example.test")
    assert not contains_pii("VPN drops every few minutes in Kandy")
