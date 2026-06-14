"""Entry-point for ``python -m tnv``.

The top-level launcher is a thin argparse dispatcher that mirrors
the existing ``python -m tnv.<module>`` CLI surface 1:1, so muscle
memory transfers cleanly. Bare ``python -m tnv`` launches a
categorized interactive picker (Setup / Run / Deliver / Status)
modelled on the wizard bare-call picker shipped in PR #135.
"""
from tnv._top_launcher import cli


if __name__ == "__main__":
    raise SystemExit(cli())
