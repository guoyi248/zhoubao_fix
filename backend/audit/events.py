"""以应用实际接收的连接记录来源，仅信任指定代理重写的地址。"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
from ipaddress import ip_address, ip_network
import json
import logging
import socket
from threading import Lock
from time import monotonic

import requests
from django.conf import settings

from .models import AuditEvent

logger = logging.getLogger(__name__)
_USE_SESSION = object()
_PRIVATE_NETWORKS = tuple(ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))
_proxy_resolver: ThreadPoolExecutor | None = None
_dns_lock = Lock()
_host_lookups = {}
_DNS_TTL = 20.0
_DNS_RETRY = 5.0
_DNS_WAIT = 0.15
_geo_lock = Lock()
_geo_reader_lock = Lock()
_geo_readers: dict[str, object] = {}
_geo_cache: OrderedDict[str, tuple[float, str]] = OrderedDict()
_GEO_CACHE_MAX = 2048
_GEO_HIT_TTL = 24 * 3600.0
_GEO_MISS_TTL = 300.0


def _get_proxy_resolver() -> ThreadPoolExecutor:
    global _proxy_resolver
    if _proxy_resolver is None:
        _proxy_resolver = ThreadPoolExecutor(max_workers=2, thread_name_prefix="audit-proxy-dns")
    return _proxy_resolver


@lru_cache(maxsize=8)
def _networks(spec, labelled=False):
    result = []
    for part in filter(None, map(str.strip, spec.split(","))):
        cidr, _, label = part.partition("=")
        try:
            network = ip_network(cidr.strip(), strict=False)
        except ValueError:
            logger.warning("审计来源配置包含无效的网段")
            continue
        if not labelled or label.strip():
            result.append((network, label.strip()))
    return sorted(result, key=lambda item: -item[0].prefixlen)


def _ip(raw):
    try:
        value = ip_address(raw or "")
        return getattr(value, "ipv4_mapped", None) or value
    except ValueError:
        return None


def _resolve_host(host):
    try:
        records = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        addresses = {_ip(sockaddr[0]) for _, _, _, _, sockaddr in records}
        addresses.discard(None)
    except (OSError, UnicodeError, ValueError):
        addresses = set()
    return monotonic() + (_DNS_TTL if addresses else _DNS_RETRY), addresses


def _matches_proxy_host(peer):
    hosts = {name.strip() for name in settings.AUDIT_TRUSTED_PROXY_HOSTS.split(",") if name.strip()}
    pending = []
    with _dns_lock:
        for host in hosts:
            job = _host_lookups.get(host)
            if job is not None and job.done():
                expiry, addresses = job.result()
                if expiry > monotonic():
                    if peer in addresses:
                        return True
                    continue
                job = None
            if job is None:
                # 只解析服务端配置的主机名。一次解析由并发请求共享，慢 DNS 不占满请求线程。
                job = _host_lookups[host] = _get_proxy_resolver().submit(_resolve_host, host)
            pending.append(job)
    if not pending:
        return False
    completed, _ = wait(pending, timeout=_DNS_WAIT)
    return any(peer in job.result()[1] for job in completed)


def client_address(request):
    peer = _ip(request.META.get("REMOTE_ADDR"))
    if not peer:
        return None
    trusted_network = any(peer in net for net, _ in _networks(settings.AUDIT_TRUSTED_PROXIES))
    if trusted_network or _matches_proxy_host(peer):
        # 部署自带的 nginx 会覆盖 X-Real-IP。缺失/无效时不把代理机当作成员地点。
        return _ip(request.META.get("HTTP_X_REAL_IP"))
    return peer


def _city(address):
    db_path = settings.AUDIT_GEOIP_DATABASE
    if not db_path:
        return ""
    try:
        from geoip2.database import Reader
        from geoip2.errors import GeoIP2Error
        from maxminddb.errors import InvalidDatabaseError
    except ImportError:
        logger.warning("离线 IP 归属地查询需要 geoip 扩展依赖")
        return ""
    try:
        db_key = str(db_path)
        reader = _geo_readers.get(db_key)
        if reader is None:
            with _geo_reader_lock:
                reader = _geo_readers.get(db_key)
                if reader is None:
                    reader = Reader(db_path, locales=["zh-CN", "en"])
                    _geo_readers[db_key] = reader
        record = reader.city(str(address))
        names = (record.country.name, record.subdivisions.most_specific.name, record.city.name)
        return " · ".join(dict.fromkeys(filter(None, names)))
    except (GeoIP2Error, OSError, InvalidDatabaseError, ValueError):
        return ""


def _online_city(address) -> str:
    """公网 IP 在线归属地兜底查询（带 24h 内存缓存与短超时，不阻塞登录）。"""
    if not getattr(settings, "AUDIT_ONLINE_GEOIP_ENABLED", False):
        return ""
    ip_text = str(address)
    now = monotonic()
    with _geo_lock:
        cached = _geo_cache.get(ip_text)
        if cached and cached[0] > now:
            _geo_cache.move_to_end(ip_text)
            return cached[1]

    timeout = max(0.3, float(getattr(settings, "AUDIT_ONLINE_GEOIP_TIMEOUT", 1.5)))
    resolved = ""

    # 1. 优先国内节点（pconline 固定返回 GB18030 编码，严禁依赖 apparent_encoding 猜测以免乱码）
    pconline_fallback = ""
    try:
        resp = requests.get(
            "https://whois.pconline.com.cn/ipJson.jsp",
            params={"ip": ip_text, "json": "true"},
            timeout=timeout,
        )
        if resp.ok and resp.content:
            data = json.loads(resp.content.decode("gb18030", errors="replace"))
            pro = (data.get("pro") or "").strip()
            city = (data.get("city") or "").strip()
            addr = (data.get("addr") or "").strip()
            if pro or city:
                resolved = addr or " · ".join(dict.fromkeys(p for p in (pro, city) if p))
            elif addr:
                # 海外 IP 时 pconline 往往只给简略国家名，先记作兜底并优先用 UTF-8 海外接口获取更细城市
                pconline_fallback = addr
    except (requests.RequestException, ValueError):
        pass

    # 2. 备用 / 海外 IP 接口（原生 UTF-8 中文，含国家/省州/城市/运营商）
    if not resolved:
        try:
            resp = requests.get(
                f"http://ip-api.com/json/{ip_text}",
                params={"lang": "zh-CN", "fields": "status,country,regionName,city,isp"},
                timeout=timeout,
            )
            if resp.ok:
                data = resp.json()
                if data.get("status") == "success":
                    names = [p.strip() for p in (data.get("country"), data.get("regionName"), data.get("city")) if p and p.strip()]
                    base = " · ".join(dict.fromkeys(names))
                    isp = (data.get("isp") or "").strip()
                    resolved = f"{base}（{isp}）" if base and isp else base
        except (requests.RequestException, ValueError):
            pass

    if not resolved and pconline_fallback:
        resolved = pconline_fallback

    ttl = _GEO_HIT_TTL if resolved else _GEO_MISS_TTL
    with _geo_lock:
        _geo_cache[ip_text] = (now + ttl, resolved)
        _geo_cache.move_to_end(ip_text)
        while len(_geo_cache) > _GEO_CACHE_MAX:
            _geo_cache.popitem(last=False)
    return resolved


def location(address):
    if not address:
        return "来源未知"
    for network, label in _networks(settings.AUDIT_LOCATION_NETWORKS, labelled=True):
        if address in network:
            return label[:160]
    if address.is_loopback:
        return "本机回环"
    if address.is_link_local or any(address in network for network in _PRIVATE_NETWORKS):
        return "内网"
    if not address.is_global:
        return "归属地未知"
    return (_city(address) or _online_city(address) or "归属地未知")[:160]


def record(request, event_type, summary="", *, actor=_USE_SESSION, target=None, result="success", risk="low"):
    address = client_address(request)
    if actor is _USE_SESSION:
        actor = request.user if request.user.is_authenticated else None
    return AuditEvent.objects.create(
        event_type=event_type, actor=actor, actor_ip=str(address) if address else None,
        actor_location=location(address), actor_user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
        target_type=target._meta.model_name if target else "", target_id=str(target.pk) if target else "",
        request_id=getattr(request, "request_id", ""), summary=summary, result=result, risk_level=risk,
    )


def record_report(request, event_type, report, detail):
    record(request, event_type, f"{report.reporting_period} · {detail}", target=report)
