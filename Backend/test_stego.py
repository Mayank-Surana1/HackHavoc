
from io import BytesIO

from pypdf import PdfWriter

from app.stego_key import generate_stego_key
from app.stego_engine import embed_payload, extract_payload


# Create a sample PDF
writer = PdfWriter()
writer.add_blank_page(width=612, height=792)

buffer = BytesIO()
writer.write(buffer)
original_pdf = buffer.getvalue()

# Generate Stego Key
key = generate_stego_key()

print("\nGenerated Stego Key:")
print(key)

# Hidden information
payload = {
    "paper_id": "GHOST-001",
    "exam": "Secure Examination",
    "review_status": "PENDING",
}

# Embed payload
secure_pdf = embed_payload(
    original_pdf,
    payload,
    key,
)

print("\nPDF payload embedded successfully.")

# Extract payload
recovered = extract_payload(
    secure_pdf,
    key,
)

print("\nRecovered Payload:")
print(recovered)

# Verify incorrect key rejection
try:
    extract_payload(secure_pdf, generate_stego_key())
    raise AssertionError("Incorrect key was accepted!")
except ValueError:
    print("\nIncorrect Stego Key rejected successfully.")

assert recovered == payload

print("\nALL TESTS PASSED!")
