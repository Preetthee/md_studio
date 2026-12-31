"""Application logging and processing-history storage (Milestone 7).

- `setup_logging()` routes the app logger to a rotating file under logs/.
- The history store persists finished batch jobs to logs/history.json so
  the History page can review them across sessions. Only summaries are
  stored (never file contents), capped at MAX_JOBS entries.
- `export_report()` writes a plain-text report of stored jobs.

No UI imports. All functions tolerate a missing/unwritable logs directory
by degrading gracefully rather than raising into the app.
"""

import json
import logging
import uuid
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config import DATA_DIR

LOG_DIR = DATA_DIR / "logs"
LOG_PATH = LOG_DIR / "metastudio.log"
HISTORY_PATH = LOG_DIR / "history.json"
MAX_JOBS = 100

logger = logging.getLogger("metastudio")


def info(message, *args):
    """Module-level convenience: log at INFO."""
    logger.info(message, *args)


def error(message, *args):
    """Module-level convenience: log at ERROR."""
    logger.error(message, *args)


def warning(message, *args):
    """Module-level convenience: log at WARNING."""
    logger.warning(message, *args)


def setup_logging() -> logging.Logger:
    """Configure the app logger once; safe to call repeatedly."""
    if logger.handlers:
        return logger
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)-7s  %(message)s")
        )
        logger.addHandler(handler)
    except OSError as error:  # logs unavailable; keep the app working
        logger.addHandler(logging.NullHandler())
        logger.warning("Logging disabled: %s", error)
    logger.setLevel(logging.INFO)
    return logger


setup_logging()


# --- history store ----------------------------------------------------------


def _read_history() -> list[dict]:
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    if not isinstance(data, list):
        return []
    # A hand-edited or partially written history file must never crash the
    # History/Dashboard pages: keep only well-formed job records.
    return [item for item in data if isinstance(item, dict)]


def _write_history(jobs: list[dict]) -> None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_PATH.write_text(
            json.dumps(jobs, indent=2), encoding="utf-8"
        )
    except (OSError, TypeError, ValueError) as error:
        logger.warning("Could not save history: %s", error)


def record_result(job: dict) -> dict:
    """Append one finished batch job to the history file.

    `job` is expected to carry: finished, source_tag, destinations, total,
    counts, cancelled, elapsed, files. Returns the stored record with an
    id attached. Never raises.
    """
    try:
        record = dict(job) if isinstance(job, dict) else {}
    except Exception:
        record = {}
    record.setdefault("id", uuid.uuid4().hex[:8])
    record.setdefault(
        "finished", datetime.now().isoformat(timespec="seconds")
    )
    try:
        jobs = _read_history()
        jobs.append(record)
        jobs = jobs[-MAX_JOBS:]
        _write_history(jobs)
    except Exception as error:
        logger.warning("Could not store history record: %s", error)
    logger.info(
        "Batch recorded: %s -> %s, %s file(s), counts=%s cancelled=%s",
        record.get("source_tag"), record.get("destinations"),
        record.get("total"), record.get("counts"), record.get("cancelled"),
    )
    return record


def get_processing_history() -> list[dict]:
    """Stored job records, newest first."""
    return list(reversed(_read_history()))


def clear_history() -> None:
    _write_history([])
    logger.info("History cleared")


# --- report export ----------------------------------------------------------


def export_report(path, jobs: "list[dict] | None" = None) -> Path:
    """Write a plain-text report of processing history. Defaults to all jobs.

    Returns the path written. Raises OSError only on genuine write failure.
    """
    if jobs is None:
        jobs = get_processing_history()

    lines = ["MD Studio processing history report",
               f"Generated: {datetime.now().isoformat(timespec='seconds')}",
               f"Jobs: {len(jobs)}",
               "=" * 60, ""]

    for job in reversed(jobs):  # oldest first reads like a log
        if not isinstance(job, dict):
            continue
        lines.append(f"Job {job.get('id', '?')}  finished {job.get('finished', '?')}")
        lines.append(f"  Source:      {job.get('source_tag')}")
        destinations = job.get("destinations")
        if not isinstance(destinations, (list, tuple)):
            destinations = []
        lines.append(f"  Destinations: {', '.join(map(str, destinations))}")
        counts = job.get("counts")
        if not isinstance(counts, dict):
            counts = {}
        state = "cancelled" if job.get("cancelled") else "finished"
        lines.append(
            f"  Result:      {state} — {job.get('processed', 0)}/{job.get('total', 0)} "
            f"processed, {counts.get('completed', 0)} completed, "
            f"{counts.get('failed', 0)} failed, {counts.get('skipped', 0)} skipped, "
            f"elapsed {job.get('elapsed', 0)}s"
        )
        files = job.get("files")
        if not isinstance(files, (list, tuple)):
            files = []
        for name in files:
            lines.append(f"    - {name}")
        lines.append("")

    target = Path(path)
    target.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Report exported to %s (%d jobs)", target, len(jobs))
    return target