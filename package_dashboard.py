"""Package the dashboard and its dependencies into one deployable ``.zip``.

Usage::

    python package_dashboard.py                     # source + data + plots
    python package_dashboard.py --with-wheels       # also vendor the wheels
    python package_dashboard.py --skip-data         # code only
    python package_dashboard.py --output build/app.zip

The archive always contains the research package, the dashboard layer,
``requirements.txt``, the Streamlit theme, and a generated ``RUN.md`` with the
commands needed to start it on a clean machine.

``--with-wheels`` runs ``pip download`` into a ``vendor/`` folder inside the
archive so the app can be installed without network access
(``pip install --no-index --find-links vendor -r requirements.txt``). That step
needs a working index at packaging time and produces wheels for the packaging
machine's platform and Python version, so build it on a host matching the
deployment target.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

#: Files copied into the archive root.
ROOT_FILES: tuple[str, ...] = (
    "dashboard_app.py",
    "package_dashboard.py",
    "requirements.txt",
)

#: Directories copied wholesale (source code).
CODE_DIRS: tuple[str, ...] = (
    "secure_cdma_blockchain_network",
    "dashboard_core",
    ".streamlit",
)

#: Directories copied only when data is included.
DATA_DIRS: tuple[str, ...] = ("data", "plots")

#: Paths never included, matched against any path component.
EXCLUDED_PARTS: frozenset[str] = frozenset(
    {"__pycache__", ".git", ".ipynb_checkpoints", ".pytest_cache", ".venv", "live_session"}
)

RUN_INSTRUCTIONS = """# Running the Secure CDMA Blockchain Network dashboard

Built {timestamp} with Python {python_version}.

## 1. Install

With network access:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
```

{offline_section}

## 2. Start the dashboard

```bash
streamlit run dashboard_app.py
```

It opens on http://localhost:8501.

## 3. Regenerate the experiment data (optional)

The archive ships the experiment output already. To rebuild it:

```bash
python -m secure_cdma_blockchain_network.main --users 5 10 20 50
```

That rewrites `data/experiment_results.json`, `data/node_*_chain.json` and the
PNGs in `plots/`. Use the sidebar's "Reload data from disk" button afterwards.

Live mining sessions started from the dashboard write to `data/live_session/`
and never modify the shipped ledgers.
"""

OFFLINE_SECTION = """Without network access (this archive was built with `--with-wheels`):

```bash
python -m venv .venv
source .venv/bin/activate
pip install --no-index --find-links vendor -r requirements.txt
```

The `vendor/` wheels were built for {platform} on Python {python_version}. On a
different platform or Python version, install from the index instead.
"""


def is_excluded(path: str) -> bool:
    """True when any component of ``path`` is on the exclusion list."""
    return any(part in EXCLUDED_PARTS for part in path.replace("\\", "/").split("/"))


def stage_tree(source: str, destination: str) -> None:
    """Copy a directory tree, skipping excluded paths."""
    for root, dirs, files in os.walk(source):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_PARTS]
        relative = os.path.relpath(root, source)
        target = os.path.join(destination, relative) if relative != "." else destination
        os.makedirs(target, exist_ok=True)
        for name in files:
            if is_excluded(name):
                continue
            shutil.copy2(os.path.join(root, name), os.path.join(target, name))


def download_wheels(staging: str) -> bool:
    """Download dependency wheels into ``staging/vendor``.

    Returns:
        True when pip succeeded, False when it failed (packaging continues
        without the vendor folder rather than aborting).
    """
    vendor = os.path.join(staging, "vendor")
    os.makedirs(vendor, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "pip",
        "download",
        "-r",
        os.path.join(staging, "requirements.txt"),
        "-d",
        vendor,
    ]
    print("Downloading wheels (this can take a few minutes)...")
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        print("pip download failed; packaging without vendored wheels.")
        print(result.stderr.strip()[-1200:])
        shutil.rmtree(vendor, ignore_errors=True)
        return False
    count = len(os.listdir(vendor))
    print(f"Vendored {count} distribution files.")
    return True


def write_run_instructions(staging: str, offline: bool) -> None:
    """Generate ``RUN.md`` inside the staging directory."""
    offline_section = (
        OFFLINE_SECTION.format(
            platform=f"{sys.platform}",
            python_version=f"{sys.version_info.major}.{sys.version_info.minor}",
        )
        if offline
        else ""
    )
    content = RUN_INSTRUCTIONS.format(
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        python_version=f"{sys.version_info.major}.{sys.version_info.minor}",
        offline_section=offline_section,
    )
    with open(os.path.join(staging, "RUN.md"), "w", encoding="utf-8") as handle:
        handle.write(content)


def build_archive(
    output: str,
    include_data: bool = True,
    with_wheels: bool = False,
    compresslevel: int = 9,
) -> str:
    """Assemble the archive.

    Args:
        output: Destination ``.zip`` path.
        include_data: Whether to ship ``data/`` and ``plots/``.
        with_wheels: Whether to vendor dependency wheels for offline install.
        compresslevel: Deflate level, 0-9.

    Returns:
        The absolute path of the archive written.
    """
    output = os.path.abspath(output)
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)

    with tempfile.TemporaryDirectory() as temp:
        staging = os.path.join(temp, "secure_cdma_dashboard")
        os.makedirs(staging, exist_ok=True)

        for name in ROOT_FILES:
            source = os.path.join(PROJECT_ROOT, name)
            if os.path.exists(source):
                shutil.copy2(source, os.path.join(staging, name))

        for name in ("README.md", "README_DASHBOARD.md", "DELIVERABLES.md"):
            source = os.path.join(PROJECT_ROOT, name)
            if os.path.exists(source):
                shutil.copy2(source, os.path.join(staging, name))

        for directory in CODE_DIRS:
            source = os.path.join(PROJECT_ROOT, directory)
            if os.path.isdir(source):
                stage_tree(source, os.path.join(staging, directory))

        if include_data:
            for directory in DATA_DIRS:
                source = os.path.join(PROJECT_ROOT, directory)
                if os.path.isdir(source):
                    stage_tree(source, os.path.join(staging, directory))

        offline = download_wheels(staging) if with_wheels else False
        write_run_instructions(staging, offline)

        with zipfile.ZipFile(
            output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=compresslevel
        ) as archive:
            for root, dirs, files in os.walk(staging):
                dirs[:] = [d for d in dirs if d not in EXCLUDED_PARTS]
                for name in files:
                    absolute = os.path.join(root, name)
                    arcname = os.path.relpath(absolute, temp)
                    archive.write(absolute, arcname)

    return output


def summarise(path: str) -> None:
    """Print a short report about the archive that was written."""
    size_mb = os.path.getsize(path) / (1024 * 1024)
    with zipfile.ZipFile(path) as archive:
        entries = archive.namelist()
    print(f"\nWrote {path}")
    print(f"  {len(entries)} entries, {size_mb:.2f} MB")
    for prefix in ("secure_cdma_blockchain_network", "dashboard_core", "data", "plots", "vendor"):
        count = sum(1 for name in entries if f"/{prefix}/" in name)
        if count:
            print(f"  {prefix}: {count} files")


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description="Package the dashboard into a deployable zip.")
    parser.add_argument(
        "--output",
        default=os.path.join("dist", "secure_cdma_dashboard.zip"),
        help="Destination zip path (default: dist/secure_cdma_dashboard.zip)",
    )
    parser.add_argument("--skip-data", action="store_true", help="Exclude data/ and plots/.")
    parser.add_argument(
        "--with-wheels",
        action="store_true",
        help="Vendor dependency wheels into the archive for offline installation.",
    )
    parser.add_argument(
        "--compresslevel", type=int, default=9, choices=range(0, 10), help="Deflate level 0-9."
    )
    args = parser.parse_args()

    path = build_archive(
        output=args.output,
        include_data=not args.skip_data,
        with_wheels=args.with_wheels,
        compresslevel=args.compresslevel,
    )
    summarise(path)


if __name__ == "__main__":
    main()
