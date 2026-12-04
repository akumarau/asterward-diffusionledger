"""Compatibility script and import surface for Asterward Diffusion Ledger.

New callers can import diffusionledger_core directly. Internal patches belong
to their owning modules; see docs/MODULES.md.
"""

from diffusionledger_core.api import *
from diffusionledger_core.api import __all__, legacy_attribute


def __getattr__(name: str):
    return legacy_attribute(name)


if __name__ == "__main__":
    raise SystemExit(main())
