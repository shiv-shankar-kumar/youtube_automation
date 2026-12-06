"""Logging setup. One format everywhere; secrets must never be passed to the logger."""
import logging


def setup_logging(level: str = "INFO") -> None:
    """Configure root logging once, writing to stderr."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )
