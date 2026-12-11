import json
import unittest
from uuid import uuid4

from app.services.pdf_service import render_question_paper_pdf


class PdfServiceTests(unittest.TestCase):
    def test_creates_pdf_with_question_options_and_safe_markup(self):
        paper_id = uuid4()
        content = json.dumps(
            {
                "title": "Practice & Review",
                "questions": [
                    {
                        "topic": "PUC1-PHY",
                        "difficulty": 3,
                        "body": "A force of 5 N x 2 m; find work.",
                        "options": ["10 J", "5 J", "2 J", "0 J"],
                    }
                ],
            }
        )

        pdf = render_question_paper_pdf(
            content,
            paper_id=paper_id,
            version=2,
            centre_name="North Examination Centre",
            watermark_code="ABCD234567",
        )

        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", pdf[-32:])
        self.assertGreater(len(pdf), 1000)

    def test_rejects_content_without_questions(self):
        with self.assertRaisesRegex(ValueError, "question list"):
            render_question_paper_pdf(
                json.dumps({"title": "Empty"}),
                paper_id=uuid4(),
                version=1,
                centre_name="Test Centre",
                watermark_code="WXYZ234567",
            )


if __name__ == "__main__":
    unittest.main()
