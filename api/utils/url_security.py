import ipaddress
import socket
from urllib.parse import urlparse

from api.constants import DEPLOYMENT_MODE

_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")

# Cloud instance-metadata endpoints. AWS/GCP/Azure/Oracle serve them on the
# IPv4 link-local address 169.254.169.254; AWS also on fd00:ec2::254. They hand
# out the host's cloud credentials, so no user-configured URL may reach them —
# not even on self-hosted (OSS) installs, which otherwise allow local URLs.
_CLOUD_METADATA_IPS = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),
        ipaddress.ip_address("fd00:ec2::254"),
    }
)
_CLOUD_METADATA_HOSTNAMES = frozenset(
    {"metadata.google.internal", "metadata.goog", "instance-data.ec2.internal"}
)


def validate_user_configured_service_url(
    url: str,
    *,
    field_name: str,
) -> None:
    """Restrict user-configured service URLs in hosted deployments.

    OSS deployments commonly point model services at localhost or private LAN
    hosts. SaaS deployments must not allow users to make Dograh infrastructure
    connect to private/internal network locations.
    """
    if DEPLOYMENT_MODE == "oss":
        _reject_cloud_metadata_url(url, field_name=field_name)
        return

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https", "ws", "wss"} or not parsed.hostname:
        raise ValueError(f"{field_name} must be an http, https, ws, or wss URL")

    hostname = parsed.hostname
    if hostname.lower() == "localhost":
        raise ValueError(f"{field_name} cannot point to localhost in SaaS mode")

    for ip in _resolve_hostname_ips(hostname, parsed.port):
        if _is_blocked_saas_service_ip(ip):
            raise ValueError(
                f"{field_name} must resolve to a public IP address in SaaS mode"
            )


def _reject_cloud_metadata_url(url: str, *, field_name: str) -> None:
    """Block link-local / cloud-metadata targets on self-hosted installs.

    OSS installs legitimately point services at localhost or LAN hosts, so
    only link-local addresses and well-known metadata hostnames are refused
    here. This check deliberately does no DNS lookup: it runs on the live-call
    path (custom tools, webhooks), where a blocking resolve would stall audio.
    """
    try:
        hostname = urlparse(url).hostname
    except ValueError:
        return
    if not hostname:
        return
    if hostname.lower().rstrip(".") in _CLOUD_METADATA_HOSTNAMES:
        raise ValueError(f"{field_name} cannot point to a cloud metadata address")
    try:
        ip = _unmap_ipv4(ipaddress.ip_address(hostname))
    except ValueError:
        # Shorthand IPv4 forms ("2852039166", "169.254.43518") that the OS
        # resolver accepts. inet_aton only parses; it never touches DNS.
        try:
            ip = ipaddress.IPv4Address(socket.inet_aton(hostname))
        except OSError:
            return
    if ip in _CLOUD_METADATA_IPS or ip.is_link_local:
        raise ValueError(
            f"{field_name} cannot point to a link-local or cloud metadata address"
        )


def _resolve_hostname_ips(
    hostname: str, port: int | None
) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        return [_unmap_ipv4(ipaddress.ip_address(hostname))]
    except ValueError:
        pass

    try:
        addr_infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise ValueError("Could not resolve service URL hostname") from e

    return [
        _unmap_ipv4(ipaddress.ip_address(addr_info[4][0])) for addr_info in addr_infos
    ]


def _unmap_ipv4(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Treat ``::ffff:a.b.c.d`` as ``a.b.c.d`` so mapped forms can't slip past."""
    if ip.version == 6 and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _is_blocked_saas_service_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (ip.version == 4 and ip in _CGNAT_NETWORK)
    )
