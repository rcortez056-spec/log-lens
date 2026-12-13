"""log-lens: turn a log file into an error timeline."""

from .analyze import analyze
from .parse import parse_log

__all__ = ["parse_log", "analyze"]
__version__ = "0.1.0"
