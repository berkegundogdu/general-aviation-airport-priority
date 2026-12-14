#!/usr/bin/env python3
"""Download FAA NASR APT subscription data."""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

import requests

DEFAULT_URL = (
    "https://nfdc.faa.gov/webContent/28DaySub/2025-07-10/APT.zip"
)


def download_apt(url: str, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    zip_path = output_dir / "APT.zip"
    extract_dir = output_dir / "nasr_apt"

    if (extract_dir / "APT.txt").exists():
        print(f"Using cached {extract_dir / 'APT.txt'}")
        return extract_dir / "APT.txt"

    print(f"Downloading {url} ...")
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    zip_path.write_bytes(response.content)

    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(extract_dir)

    apt_path = extract_dir / "APT.txt"
    if not apt_path.exists():
        raise FileNotFoundError(f"Expected APT.txt in {extract_dir}")

    print(f"Saved to {apt_path}")
    return apt_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL, help="NASR APT.zip URL")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data",
    )
    args = parser.parse_args()
    download_apt(args.url, args.data_dir)


if __name__ == "__main__":
    main()
