#!/usr/bin/env python3
"""Descarga las fuentes ambientales de suelo y agua para contrastar el conglomerado territorial."""
from downloads.download_chile_sources import main


if __name__ == "__main__":
    raise SystemExit(main(default_profile="environment"))
