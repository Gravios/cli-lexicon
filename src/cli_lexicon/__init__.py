"""cli-lexicon: the shared command-line vocabulary of fk, ndm, fdlc, mufasa, ns3sb and gb, and a checker for it."""
import os

from ._toml import tomllib

__version__ = "0.7.1"
HERE = os.path.dirname(os.path.abspath(__file__))


def lexicon_path():
    """The lexicon.toml shipped with the package (a checkout's top-level copy when run from one)."""
    for p in (os.path.join(HERE, "lexicon.toml"), os.path.join(HERE, "..", "..", "lexicon.toml")):
        if os.path.isfile(p):
            return os.path.normpath(p)
    raise FileNotFoundError("lexicon.toml not found beside the package")


def load(path=None):
    with open(path or lexicon_path(), "rb") as fh:
        return tomllib.load(fh)
