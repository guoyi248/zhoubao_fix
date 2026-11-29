from ipaddress import ip_address
import socket
from threading import Event

from django.test import RequestFactory

from audit import events


def source(peer, **headers):
    request = RequestFactory().get("/", REMOTE_ADDR=peer, **headers)
    return events.client_address(request)


def test_hostname_only_trusts_the_resolved_peer(monkeypatch, settings):
    host = "nginx-for-audit"
    settings.AUDIT_TRUSTED_PROXIES = ""
    settings.AUDIT_TRUSTED_PROXY_HOSTS = host
    calls = []

    def resolve(name, port, type):
        calls.append(name)
        return [(socket.AF_INET, type, 0, "", ("172.20.1.3", 0)),
                (socket.AF_INET6, type, 0, "", ("fd00::3", 0, 0, 0))]

    monkeypatch.setattr(events.socket, "getaddrinfo", resolve)
    headers = {"HTTP_X_REAL_IP": "10.22.2.8", "HTTP_X_FORWARDED_FOR": "8.8.8.8",
               "HTTP_X_FORWARDED_HOST": host, "HTTP_HOST": host}
    assert source("172.20.1.7", **headers) == ip_address("172.20.1.7")
    assert source("172.20.1.3", **headers) == ip_address("10.22.2.8")
    assert source("fd00::3", **headers) == ip_address("10.22.2.8")
    assert source("::ffff:172.20.1.3", HTTP_X_FORWARDED_FOR="8.8.8.8") is None
    assert calls == [host]


def test_expired_addresses_are_distrusted_even_if_dns_fails(monkeypatch, settings):
    host = "nginx-for-dns-failure"
    settings.AUDIT_TRUSTED_PROXIES = ""
    settings.AUDIT_TRUSTED_PROXY_HOSTS = host
    answers = iter(["172.18.0.2", None, "172.18.0.5"])
    now = [100.0]

    def resolve(name, port, type):
        assert name == host
        address = next(answers)
        if address is None:
            raise socket.gaierror("DNS unavailable")
        return [(socket.AF_INET, type, 0, "", (address, 0))]

    monkeypatch.setattr(events, "monotonic", lambda: now[0])
    monkeypatch.setattr(events.socket, "getaddrinfo", resolve)
    headers = {"HTTP_X_REAL_IP": "10.22.2.8"}
    assert source("172.18.0.2", **headers) == ip_address("10.22.2.8")
    now[0] += events._DNS_TTL + 1
    assert source("172.18.0.2", **headers) == ip_address("172.18.0.2")
    assert source("172.18.0.2", **headers) == ip_address("172.18.0.2")
    now[0] += events._DNS_RETRY + 1
    assert source("172.18.0.5", **headers) == ip_address("10.22.2.8")
    assert source("172.18.0.2", **headers) == ip_address("172.18.0.2")


def test_slow_lookup_is_bounded_and_shared(monkeypatch, settings):
    host = "nginx-for-slow-dns"
    settings.AUDIT_TRUSTED_PROXIES = ""
    settings.AUDIT_TRUSTED_PROXY_HOSTS = host
    unblock = Event()
    calls = []

    def resolve(name, port, type):
        calls.append(name)
        assert unblock.wait(3)
        return [(socket.AF_INET, type, 0, "", ("172.30.0.3", 0))]

    monkeypatch.setattr(events, "_DNS_WAIT", 0.01)
    monkeypatch.setattr(events.socket, "getaddrinfo", resolve)
    headers = {"HTTP_X_REAL_IP": "10.22.2.8"}
    try:
        # Returns before the lookup completes; the unverified peer cannot supply a client IP.
        for _ in range(2):
            assert source("172.30.0.3", **headers) == ip_address("172.30.0.3")
    finally:
        unblock.set()
        events._host_lookups[host].result(timeout=3)
    assert source("172.30.0.3", **headers) == ip_address("10.22.2.8")
    assert calls == [host]


def test_online_geoip_resolves_public_ip_and_caches(monkeypatch, settings):
    import json

    settings.AUDIT_ONLINE_GEOIP_ENABLED = True
    settings.AUDIT_GEOIP_DATABASE = ""
    events._geo_cache.clear()
    calls = []

    class FakeResp:
        def __init__(self, payload, encoding="gb18030"):
            self.ok = True
            self.content = json.dumps(payload, ensure_ascii=False).encode(encoding)
            self._payload = payload

        def json(self):
            return self._payload

    def fake_get(url, **kwargs):
        calls.append(url)
        if "pconline" in url:
            if kwargs.get("params", {}).get("ip") == "212.102.44.167":
                return FakeResp({"pro": "", "city": "", "addr": "德国"})
            return FakeResp({"pro": "湖北省", "city": "武汉市", "addr": "湖北省武汉市 电信"})
        return FakeResp(
            {"status": "success", "country": "德国", "regionName": "黑森州", "city": "法兰克福", "isp": "CDN77"},
            encoding="utf-8",
        )

    monkeypatch.setattr(events.requests, "get", fake_get)
    public_ip = ip_address("119.96.10.20")
    assert events.location(public_ip) == "湖北省武汉市 电信"
    # 第二次命中内存缓存，不重复请求外网
    assert events.location(public_ip) == "湖北省武汉市 电信"
    assert len(calls) == 1
    # 海外 IP 走 UTF-8 备用接口，避免 GBK 短词猜测乱码
    assert events.location(ip_address("212.102.44.167")) == "德国 · 黑森州 · 法兰克福（CDN77）"
    # 内网地址绝不请求公网接口
    before = len(calls)
    assert events.location(ip_address("192.168.1.5")) == "内网"
    assert len(calls) == before
