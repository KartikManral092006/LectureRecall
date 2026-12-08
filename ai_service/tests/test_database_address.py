import dns.exception
import pytest

from ai_service.database_address import (
    DatabaseAddressError,
    pin_database_address,
    with_host_address,
)

NEON_URL = (
    "postgresql://worker:secret-password@ep-example.c-5.ap-southeast-1.aws.neon.tech/neondb"
    "?sslmode=verify-full&sslrootcert=/etc/ssl/cert.pem"
)


def look_up_always(address: str):
    looked_up = []

    def look_up(host: str, dns_server: str) -> str:
        looked_up.append((host, dns_server))
        return address

    return look_up, looked_up


def test_pin_database_address_returns_the_url_unchanged_when_no_dns_server_is_set() -> None:
    look_up, looked_up = look_up_always("54.255.3.74")

    assert pin_database_address(NEON_URL, None, look_up) == NEON_URL
    assert looked_up == []


def test_pin_database_address_adds_hostaddr_when_a_dns_server_is_set() -> None:
    look_up, looked_up = look_up_always("54.255.3.74")

    pinned = pin_database_address(NEON_URL, "1.1.1.1", look_up)

    assert looked_up == [("ep-example.c-5.ap-southeast-1.aws.neon.tech", "1.1.1.1")]
    assert pinned == NEON_URL + "&hostaddr=54.255.3.74"


def test_with_host_address_replaces_hostaddr_when_the_url_already_has_one() -> None:
    url = "postgresql://user:pw@db.example.com/app?hostaddr=10.0.0.1&sslmode=require"

    assert with_host_address(url, "10.0.0.2") == (
        "postgresql://user:pw@db.example.com/app?sslmode=require&hostaddr=10.0.0.2"
    )


def test_pin_database_address_names_the_host_but_not_the_password_when_lookup_fails() -> None:
    def failing_look_up(host: str, dns_server: str) -> str:
        raise dns.exception.Timeout()

    with pytest.raises(DatabaseAddressError) as raised:
        pin_database_address(NEON_URL, "1.1.1.1", failing_look_up)

    message = str(raised.value)
    assert "ep-example.c-5.ap-southeast-1.aws.neon.tech" in message
    assert "secret-password" not in message


def test_pin_database_address_refuses_when_the_url_has_no_host() -> None:
    look_up, _ = look_up_always("54.255.3.74")

    with pytest.raises(DatabaseAddressError, match="no host name"):
        pin_database_address("postgresql:///lecturerecall", "1.1.1.1", look_up)
