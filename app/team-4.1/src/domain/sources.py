"""Official source policy shared by collectors, preparation and structured-data import."""

from urllib.parse import urlsplit


def is_vinfast_url(uri: str) -> bool:
    url = urlsplit(uri)
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        return False
    host = url.hostname.lower()
    return (
        host == "vinfastauto.com"
        or host.endswith(".vinfastauto.com")
        or (host == "storage.googleapis.com" and url.path.startswith("/vinfast-data-01/"))
    )
