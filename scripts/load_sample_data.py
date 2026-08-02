#!/usr/bin/env python3
"""Load DataHub sample datapacks on first run.

Invokes `datahub datapack load showcase-ecommerce` via subprocess.
Designed to run inside the datahub-setup container or locally.

Requirements: 9.3, 10.4
"""
import subprocess
import sys
import time

GMS_URL = "http://localhost:8080"
MAX_RETRIES = 30
RETRY_DELAY = 10


def wait_for_datahub():
    """Wait until DataHub GMS is healthy."""
    import urllib.request
    for i in range(MAX_RETRIES):
        try:
            req = urllib.request.urlopen(f"{GMS_URL}/health", timeout=5)
            if req.status == 200:
                print(f"DataHub GMS is healthy (attempt {i + 1})")
                return True
        except Exception:
            pass
        print(f"Waiting for DataHub GMS... ({i + 1}/{MAX_RETRIES})")
        time.sleep(RETRY_DELAY)
    print("ERROR: DataHub GMS did not become healthy in time.")
    return False


def load_datapack():
    """Load the showcase-ecommerce datapack."""
    cmd = ["datahub", "datapack", "load", "showcase-ecommerce", "--server", GMS_URL]
    print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print("Successfully loaded showcase-ecommerce datapack!")
        print(result.stdout[-500:] if len(result.stdout) > 500 else result.stdout)
        return True
    else:
        print(f"Failed to load datapack (exit code {result.returncode})")
        print(result.stderr[-500:] if len(result.stderr) > 500 else result.stderr)
        return False


def main():
    if not wait_for_datahub():
        sys.exit(1)
    if not load_datapack():
        sys.exit(1)
    print("Setup complete!")


if __name__ == "__main__":
    main()
