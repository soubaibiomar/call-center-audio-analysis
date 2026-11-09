import pytest

from src.security.pii_redactor import redact_live_transcript, redact_pii


@pytest.mark.security
class TestPIIDetectionComprehensive:
    @pytest.mark.parametrize(
        "phone",
        [
            "555-123-4567",
            "(555) 123-4567",
            "555.123.4567",
            "5551234567",
            "+1-555-123-4567",
        ],
    )
    def test_catches_phone_formats(self, phone: str) -> None:
        result = redact_pii(f"Number: {phone}")
        assert phone not in result.redacted_text, f"Failed to redact phone: {phone}"

    @pytest.mark.parametrize(
        "phone",
        [
            "06 00 00 00 00",
            "05.00.00.00.00",
            "+33 (0)6 00 00 00 00",
            "0033 1 00 00 00 00",
            "+212\u202f6\u202f00\u202f00\u202f00\u202f00",
            "00212-5-00-00-00-00",
            "+٢١٢ ٦ ٠٠ ٠٠ ٠٠ ٠٠",
        ],
    )
    def test_redacts_complete_french_and_moroccan_phone_formats(self, phone: str) -> None:
        result = redact_pii(f"رقم الهاتف: {phone}.")
        assert result.redacted_text == "رقم الهاتف: [REDACTED_PHONE]."
        (detection,) = result.detections
        assert detection.original == phone
        assert detection.start == len("رقم الهاتف: ")
        assert detection.end == detection.start + len(phone)

    def test_overlapping_phone_match_does_not_expose_email_fragments(self) -> None:
        result = redact_pii("Contact user-555-123-4567@example.com.")
        assert result.redacted_text == "Contact [REDACTED_EMAIL]."

    def test_short_numbers_and_dates_are_preserved(self) -> None:
        text = "Référence 01234. Date 2026-11-09. Total 2 500,00 MAD."
        assert redact_pii(text).redacted_text == text

    def test_live_masks_numeric_edges_and_preserves_internal_quantities(self) -> None:
        text = "٠٠ ٠٠، il reste 2 dossiers. Appelez +212 6 00."
        assert redact_live_transcript(text) == (
            "[REDACTED_PHONE]، il reste 2 dossiers. Appelez [REDACTED_PHONE]."
        )
        assert redact_pii(text).redacted_text == text

    @pytest.mark.parametrize(
        "email",
        [
            "user@example.com",
            "first.last@company.co.uk",
            "user+tag@gmail.com",
        ],
    )
    def test_catches_email_formats(self, email: str) -> None:
        result = redact_pii(f"Email: {email}")
        assert email not in result.redacted_text, f"Failed to redact email: {email}"

    @pytest.mark.parametrize(
        "ssn",
        [
            "123-45-6789",
            "123 45 6789",
        ],
    )
    def test_catches_ssn_formats(self, ssn: str) -> None:
        result = redact_pii(f"SSN: {ssn}")
        assert ssn not in result.redacted_text, f"Failed to redact SSN: {ssn}"

    @pytest.mark.parametrize(
        "cc",
        [
            "4111 1111 1111 1111",
            "4111-1111-1111-1111",
            "5500000000000004",
        ],
    )
    def test_catches_credit_card_formats(self, cc: str) -> None:
        result = redact_pii(f"Card: {cc}")
        assert cc not in result.redacted_text, f"Failed to redact CC: {cc}"

    def test_embedded_pii_in_conversation(self) -> None:
        transcript = (
            "Agent: Can you verify your identity?\n"
            "Customer: Sure, my social is 234-56-7890 and "
            "you can reach me at jane@company.com or 415-555-0199.\n"
            "My card ending in 4242 4242 4242 4242."
        )
        result = redact_pii(transcript)
        assert "234-56-7890" not in result.redacted_text
        assert "jane@company.com" not in result.redacted_text
        assert "415-555-0199" not in result.redacted_text
        assert "4242 4242 4242 4242" not in result.redacted_text
