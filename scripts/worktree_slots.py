#!/usr/bin/env python3
"""Manage worktree slot reservations."""

from pathlib import Path
import sys


if __name__ == "__main__":
    # Direct use from a skill checkout works without installing the CLI.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from awo.worktree_slots import main

    raise SystemExit(main())
