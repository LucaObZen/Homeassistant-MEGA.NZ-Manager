"""Vendored copy of mega.py 1.0.8 (Apache-2.0), adapted for Home Assistant.

Changes: tenacity dependency replaced by a small retry loop in
Mega._api_request (the original pins tenacity<6 and pathlib==1.0.1, which
conflict with Home Assistant's dependencies).
"""
from .mega import Mega  # noqa: F401
