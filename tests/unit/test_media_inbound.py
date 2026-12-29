from app.services.media_service import detect_inbound_file


def test_detects_pdf_receipts_and_images():
    assert detect_inbound_file(b"%PDF-1.4 receipt") == (".pdf", "application/pdf")
    assert detect_inbound_file(b"\xff\xd8\xffrest") == (".jpg", "image/jpeg")
    assert detect_inbound_file(b"not-a-file") is None
