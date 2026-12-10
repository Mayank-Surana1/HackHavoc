import logging
import time

from app.db import SessionLocal
from app.services.scheduler_service import process_due_access_codes

POLL_INTERVAL_SECONDS = 15

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)


def run_scheduler():
    logger.info("GHOST PAPER scheduler started")

    while True:
        db = SessionLocal()

        try:
            sent_count = process_due_access_codes(db)

            if sent_count:
                logger.info(
                    "Successfully sent %s security-code email(s)",
                    sent_count,
                )

        except Exception:
            logger.exception("Scheduler cycle failed")

        finally:
            db.close()

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        run_scheduler()
    except KeyboardInterrupt:
        logger.info("GHOST PAPER scheduler stopped")
