
from io import BytesIO

from pypdf import PdfWriter

from app.pdf_integrity import (
    calculate_sha256,
    verify_pdf_integrity,
)


# Generate sample PDF
writer = PdfWriter()
writer.add_blank_page(width=612, height=792)

buffer = BytesIO()
writer.write(buffer)

original_pdf = buffer.getvalue()

# Generate fingerprint
fingerprint = calculate_sha256(original_pdf)

print("Original SHA-256:", fingerprint)

# Verify original PDF
assert verify_pdf_integrity(original_pdf, fingerprint)

print("Original PDF verification: PASSED")

# Modify PDF
modified_pdf = original_pdf + b"MODIFIED"

# Verify modified PDF
assert not verify_pdf_integrity(modified_pdf, fingerprint)

print("Modified PDF detection: PASSED")

print("\nALL INTEGRITY TESTS PASSED!")
