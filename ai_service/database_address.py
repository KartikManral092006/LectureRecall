from collections.abc import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import dns.exception
import dns.resolver

LOOKUP_TIMEOUT_SECONDS = 10.0


class DatabaseAddressError(Exception):
    pass


def look_up_with_dns_server(host: str, dns_server: str) -> str:
    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = [dns_server]
    answer = resolver.resolve(host, "A", lifetime=LOOKUP_TIMEOUT_SECONDS)
    return answer[0].to_text()


def with_host_address(database_url: str, host_address: str) -> str:
    parts = urlsplit(database_url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "hostaddr"]
    query.append(("hostaddr", host_address))
    return urlunsplit(parts._replace(query=urlencode(query, safe="/")))


def pin_database_address(
    database_url: str,
    dns_server: str | None,
    look_up: Callable[[str, str], str] = look_up_with_dns_server,
) -> str:
    if dns_server is None:
        return database_url
    host = urlsplit(database_url).hostname
    if not host:
        raise DatabaseAddressError("DATABASE_URL has no host name to look up.")
    try:
        host_address = look_up(host, dns_server)
    except dns.exception.DNSException as error:
        raise DatabaseAddressError(
            f"Could not look up {host} with the DNS server {dns_server}: {error}"
        ) from error
    return with_host_address(database_url, host_address)
