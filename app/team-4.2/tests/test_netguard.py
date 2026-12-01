"""netguard — chỉ cho nạp URL http(s) công khai; resolve giả, không gọi mạng."""

import ipaddress

import pytest

from rag.ingest.netguard import assert_public_http_url


def _fake(table):
    def resolve(host):
        return table[host]
    return resolve


def _no_dns(host):
    raise AssertionError(f"không được phân giải DNS cho {host!r}")


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    r"C:\x\y.pdf",
    "/etc/passwd",
    "ftp://a/b",
    "http://user:pw@example.com/",
    "http:///khong-host",
])
def test_rejects_non_http_or_malformed_without_dns(url):
    with pytest.raises(ValueError):
        assert_public_http_url(url, resolve=_no_dns)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/",
    "http://169.254.169.254/latest",
    "http://[::1]/",
    "http://10.0.0.5/",
    "http://0.0.0.0/",
    "http://224.0.0.1/",
])
def test_rejects_literal_internal_ip(url):
    with pytest.raises(ValueError):
        assert_public_http_url(url, resolve=lambda h: [h.strip("[]")])


def test_rejects_hostname_resolving_to_loopback():
    with pytest.raises(ValueError):
        assert_public_http_url("http://localhost/", resolve=_fake({"localhost": ["127.0.0.1"]}))


def test_rejects_if_any_resolved_address_is_internal():
    resolve = _fake({"host-hai-dia-chi": ["8.8.8.8", "192.168.1.2"]})
    with pytest.raises(ValueError):
        assert_public_http_url("http://host-hai-dia-chi/", resolve=resolve)


def test_rejects_unresolvable_host():
    def resolve(host):
        raise OSError("không phân giải được")
    with pytest.raises(ValueError):
        assert_public_http_url("http://khong-ton-tai.invalid/", resolve=resolve)


def test_accepts_public_host():
    # 203.0.113.0/24 (TEST-NET-3) bị ipaddress coi là private nên dùng địa chỉ công khai thật.
    assert_public_http_url("https://vbpl.vn/x", resolve=_fake({"vbpl.vn": ["93.184.216.34"]}))
