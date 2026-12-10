
from pathlib import Path

from app.stego_key import generate_stego_key
from app.stego_engine import embed_payload, extract_payload
from app.pdf_integrity import (
    calculate_sha256,
    verify_pdf_integrity,
)

# 1. Load actual PDF
pdf_path = Path("sample_question_paper.pdf")

if not pdf_path.exists():
    raise FileNotFoundError(f"PDF not found: {pdf_path}")

original_pdf = pdf_path.read_bytes()

if not original_pdf.startswith(b"%PDF-"):
    raise ValueError("Invalid PDF file")

# 2. Generate Stego Key
stego_key = generate_stego_key()
print("\nGenerated Stego Key:", stego_key)

# 3. Create hidden payload
payload = {
    "paper_id": "GHOST-REAL-001",
    "exam": "Actual Examination Paper",
    "review_status": "PENDING",
}

# 4. Embed payload
secure_pdf = embed_payload(
    original_pdf,
    payload,
    stego_key,
)

output_path = Path("secure_question_paper.pdf")
output_path.write_bytes(secure_pdf)

print("\nSecure PDF created:", output_path)

# 5. Verify integrity of generated PDF
fingerprint = calculate_sha256(secure_pdf)

assert verify_pdf_integrity(secure_pdf, fingerprint)

print("PDF integrity: PASSED")

# 6. Extract hidden payload
recovered = extract_payload(
    output_path.read_bytes(),
    stego_key,
)

assert recovered == payload

print("Payload extraction: PASSED")
print("Recovered:", recovered)

# 7. Test tampering detection
tampered_pdf = secure_pdf + b"UNAUTHORIZED CHANGE"

assert not verify_pdf_integrity(
    tampered_pdf,
    fingerprint,
)

print("Tampering detection: PASSED")

print("\nALL REAL PDF TESTS PASSED!")
