import logging
import sys

from structlog import configure, get_logger
from structlog.processors import JSONRenderer, TimeStamper, add_log_level
from structlog.stdlib import LoggerFactory


def configure_logging() -> None:
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
    configure(
        processors=[add_log_level, TimeStamper(fmt="iso"), JSONRenderer()],
        logger_factory=LoggerFactory(),
        cache_logger_on_first_use=True,
    )


logger = get_logger()

