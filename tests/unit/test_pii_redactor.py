from src.security.pii_redactor import redact_pii, redact_pii_rows


class TestRedactPII:
    def test_redacts_phone_number(self) -> None:
        text = "Call me at 555-123-4567 please."
        result = redact_pii(text)
        assert "[REDACTED_PHONE]" in result.redacted_text
        assert "555-123-4567" not in result.redacted_text
        assert result.pii_found is True

    def test_redacts_email(self) -> None:
        text = "Send it to john.doe@example.com"
        result = redact_pii(text)
        assert "[REDACTED_EMAIL]" in result.redacted_text
        assert "john.doe@example.com" not in result.redacted_text

    def test_redacts_ssn(self) -> None:
        text = "My SSN is 123-45-6789."
        result = redact_pii(text)
        assert "[REDACTED_SSN]" in result.redacted_text
        assert "123-45-6789" not in result.redacted_text

    def test_redacts_credit_card(self) -> None:
        text = "Card number is 4111 1111 1111 1111"
        result = redact_pii(text)
        assert "[REDACTED_CREDIT_CARD]" in result.redacted_text
        assert "4111 1111 1111 1111" not in result.redacted_text

    def test_no_pii_returns_original(self) -> None:
        text = "Hello, how can I help you today?"
        result = redact_pii(text)
        assert result.redacted_text == text
        assert result.pii_found is False

    def test_redacts_multiple_pii_types(self) -> None:
        text = "Call 555-123-4567 or email john@test.com, SSN 123-45-6789"
        result = redact_pii(text)
        assert "[REDACTED_PHONE]" in result.redacted_text
        assert "[REDACTED_EMAIL]" in result.redacted_text
        assert "[REDACTED_SSN]" in result.redacted_text
        assert len(result.detections) == 3

    def test_cross_row_match_cannot_hide_an_independent_match(self) -> None:
        full_text, rows = redact_pii_rows(["06 00 00 00", "05 00 00 00 00"])
        assert full_text == "[REDACTED_PHONE]"
        assert rows == ["[REDACTED_PHONE]", "[REDACTED_PHONE]"]


UUID = "11111111-1111-4111-8111-111111111111"


def test_uuids_survive_next_to_real_identifiers():
    text = f"call {UUID} card 4111 1111 1111 1111 id {UUID.upper()}"
    result = redact_pii(text)
    assert result.redacted_text.count(UUID) == 2 and "4111 1111" not in result.redacted_text
    # Not an RFC 4122 version and variant: treated like any other digit run.
    assert (
        "11111111-1111-0111" not in redact_pii("11111111-1111-0111-0111-111111111111").redacted_text
    )


def test_a_standalone_cin_is_redacted_but_a_reference_is_not():
    assert redact_pii("C'est BK234567.").redacted_text == "C'est [REDACTED_NATIONAL_ID]."
    for text in ("Commande AB123456", "facture numéro AB12345", "رقم الطلب AB123456"):
        assert redact_pii(text).redacted_text == text


def test_another_name_detector_can_be_installed():
    from src.security.person_names import person_name_detector, set_person_name_detector

    class Local:
        def spans(self, text):
            start = text.find("Rachid")
            return [(start, start + 6)] if start >= 0 else []

    original = person_name_detector()
    set_person_name_detector(Local())
    try:
        assert redact_pii("demandez Rachid").redacted_text == "demandez [REDACTED_NAME]"
    finally:
        set_person_name_detector(original)


def test_live_text_hides_a_spelled_number_that_is_still_being_said():
    from src.security.pii_redactor import redact_live_transcript

    assert (
        redact_live_transcript("nmra hiya sifr setta wahed")
        == "nmra hiya [REDACTED_SPELLED_NUMBER]"
    )
    assert redact_live_transcript("bghit khamsa w setta") == "bghit khamsa w setta"


def test_spelled_out_run_stays_linear_on_long_text():
    import time

    start = time.perf_counter()
    redact_pii("setta khamsa rue de la " * 4000 + "x")
    redact_pii("Mohamed " * 8000)
    assert time.perf_counter() - start < 5
