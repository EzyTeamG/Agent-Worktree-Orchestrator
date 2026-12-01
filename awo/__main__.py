"""Allow invocation as python -m awo."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
