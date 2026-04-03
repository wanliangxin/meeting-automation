import json
import logging
import os
import subprocess
import time
from typing import Any

logger = logging.getLogger(__name__)


def run_lark(args: list[str], retries: int = 2, timeout: int = 30,
             stdin_data: str = None) -> Any:
    """Run a lark-cli command and return parsed JSON output.

    Args:
        stdin_data: Optional string to pass via stdin (for large content like markdown).

    Raises RuntimeError on lark-cli errors after exhausting retries.
    """
    # Some shortcut commands (e.g. +messages-send) don't accept --format
    NO_FORMAT_CMDS = {"+messages-send", "+create"}
    cmd = ["lark-cli"] + args
    if "--format" not in args and not any(a in NO_FORMAT_CMDS for a in args):
        cmd += ["--format", "json"]

    # Ensure homebrew paths are available (lark-cli requires node)
    env = os.environ.copy()
    homebrew_bin = "/opt/homebrew/bin"
    if homebrew_bin not in env.get("PATH", ""):
        env["PATH"] = homebrew_bin + ":" + env.get("PATH", "")

    last_error: Exception = RuntimeError("unknown")
    for attempt in range(retries + 1):
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout, env=env,
                input=stdin_data,
            )
            raw = result.stdout.strip()
            if not raw:
                raise ValueError(
                    f"Empty stdout. stderr={result.stderr[:300]}"
                )
            data = json.loads(raw)
            if isinstance(data, dict) and data.get("ok") is False:
                raise RuntimeError(f"lark-cli error: {data.get('error')}")
            return data
        except (json.JSONDecodeError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
            last_error = e
            if attempt < retries:
                wait = 2 ** attempt
                logger.warning(
                    f"lark-cli attempt {attempt + 1}/{retries + 1} failed "
                    f"({e}), retrying in {wait}s…"
                )
                time.sleep(wait)

    logger.error(f"lark-cli failed after {retries + 1} attempts: {' '.join(cmd)}")
    raise last_error
