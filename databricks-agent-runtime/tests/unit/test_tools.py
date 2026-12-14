import httpx
import pytest

from agent.tools import ip_reputation
from agent.tools.ip_reputation import check_ip_reputation

DROP_LIST = '{"cidr":"1.10.16.0/20","sblid":"SBL256894","rir":"apnic"}\n{"type":"metadata","records":1}\n'


@pytest.fixture
def fake_sources(monkeypatch):
    def respond(request: httpx.Request) -> httpx.Response:
        if "greynoise" in request.url.host:
            if request.url.path.endswith("71.6.135.131"):
                return httpx.Response(200, json={"noise": True, "classification": "benign", "message": "Success"})
            return httpx.Response(404, json={"noise": False, "message": "IP not observed scanning the internet."})
        return httpx.Response(200, text=DROP_LIST)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(ip_reputation.httpx, "get", client.get)
    monkeypatch.setitem(ip_reputation._drop_cache, "loaded_at", 0.0)


def test_listed_address(fake_sources):
    result = check_ip_reputation.invoke("1.10.16.5")
    assert result["spamhaus_drop"] == {"listed": True, "range": "1.10.16.0/20", "sbl_id": "SBL256894"}
    assert result["greynoise"]["message"] == "IP not observed scanning the internet."


def test_scanner_address(fake_sources):
    result = check_ip_reputation.invoke("71.6.135.131")
    assert result["greynoise"]["classification"] == "benign"
    assert result["spamhaus_drop"] == {"listed": False}


def test_private_address_is_not_looked_up():
    assert check_ip_reputation.invoke("10.0.0.8") == {"ip": "10.0.0.8", "private": True}


def test_invalid_address():
    assert "error" in check_ip_reputation.invoke("evil.example")


def test_unreachable_source_is_reported(monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(ip_reputation.httpx, "get", fail)
    monkeypatch.setitem(ip_reputation._drop_cache, "loaded_at", 0.0)
    result = check_ip_reputation.invoke("1.10.16.5")
    assert "error" in result["greynoise"] and "error" in result["spamhaus_drop"]
