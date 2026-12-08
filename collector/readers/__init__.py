"""Per-vendor job feed and page readers for Company Watch Denmark."""

from collector.readers import json_api, rss, sap_sitemap, sap_xml, schema_page, workday
from collector.readers.base import FormatChangeError, NormalizedPosting, ReadResult

READER_MODULES = {
    "sap_xml": sap_xml,
    "sap_sitemap": sap_sitemap,
    "workday": workday,
    "rss": rss,
    "json_api": json_api,
    "schema_page": schema_page,
}

__all__ = [
    "FormatChangeError",
    "NormalizedPosting",
    "READER_MODULES",
    "ReadResult",
    "json_api",
    "rss",
    "sap_sitemap",
    "sap_xml",
    "schema_page",
    "workday",
]
