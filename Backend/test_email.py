from app.services.email_service import send_security_code_email

try:
    send_security_code_email(
        recipient_email="kallepelle107@gmail.com",
        center_name="Test Examination Center -01",
        exam_name="GHOST PAPER Demo Exam",
        security_code="123456",
    )

    print("Email sent successfully!")

except Exception as e:
    print("Email sending failed:", e)
