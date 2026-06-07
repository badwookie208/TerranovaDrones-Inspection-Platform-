"""Entry-point for ``python -m tnv.wizard``."""
from tnv.wizard.cli import cli


if __name__ == "__main__":
    raise SystemExit(cli())
