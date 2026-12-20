"""python -m cli_lexicon: the cli-lexicon command (runs from a checkout, e.g. a tool's submodule:
PYTHONPATH=external/cli-lexicon/src python -m cli_lexicon pin)."""
import sys

from .cli import main

sys.exit(main())
