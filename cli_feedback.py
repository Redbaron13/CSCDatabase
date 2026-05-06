import json
import os
import time
from contextlib import contextmanager
from datetime import datetime


_VERBOSE = False


def configure_cli_feedback(verbose=False):
    global _VERBOSE
    env_verbose = os.getenv("CSC_VERBOSE", "").strip().lower() in {"1", "true", "yes", "on"}
    _VERBOSE = bool(verbose or env_verbose)
    if _VERBOSE:
        os.environ["CSC_VERBOSE"] = "1"
    return _VERBOSE


def is_verbose():
    return _VERBOSE


def _timestamp():
    return datetime.now().strftime("%H:%M:%S")


def cli_log(message, always=True):
    if always or _VERBOSE:
        print(f"[CLI {_timestamp()}] {message}")


def cli_banner(title, args=None):
    cli_log("=" * 72)
    cli_log(title)
    if args is not None:
        try:
            payload = vars(args)
        except TypeError:
            payload = args
        cli_log("Arguments:")
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    cli_log("=" * 72)


@contextmanager
def cli_step(label):
    started = time.time()
    cli_log(f"START {label}")
    try:
        yield
    finally:
        elapsed = time.time() - started
        cli_log(f"DONE  {label} ({elapsed:.2f}s)")
