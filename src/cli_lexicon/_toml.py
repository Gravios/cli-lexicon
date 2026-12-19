"""tomllib on Python 3.11+, tomli (its backport, a dependency there) on 3.9 and 3.10."""
try:
    import tomllib  # novermin (tomli below on 3.9 and 3.10)
except ModuleNotFoundError:                     # Python < 3.11
    import tomli as tomllib

__all__ = ["tomllib"]
