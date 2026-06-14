"""QuickBooks-style bulk import parsers and commit handlers."""

from core.import_services.registry import ENTITIES, get_handler

__all__ = ["ENTITIES", "get_handler"]
