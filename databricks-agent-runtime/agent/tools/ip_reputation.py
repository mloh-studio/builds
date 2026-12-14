import ipaddress
import json
import time

import httpx
from langchain_core.tools import tool

GREYNOISE_URL = "https://api.greynoise.io/v3/community/{ip}"
DROP_URLS = (
    "https://www.spamhaus.org/drop/drop_v4.json",
    "https://www.spamhaus.org/drop/drop_v6.json",
)
DROP_MAX_AGE_SECONDS = 24 * 60 * 60
TIMEOUT_SECONDS = 10

_drop_cache: dict = {"loaded_at": 0.0, "ranges": []}


def greynoise(ip: str) -> dict:
    if ipaddress.ip_address(ip).version == 6:
        return {"error": "GreyNoise Community checks IPv4 addresses only."}
    response = httpx.get(GREYNOISE_URL.format(ip=ip), timeout=TIMEOUT_SECONDS)
    if response.status_code == 429:
        return {"error": "GreyNoise rate limit reached; try again later."}
    if response.status_code not in (200, 404):
        return {"error": f"GreyNoise returned HTTP {response.status_code}."}
    body = response.json()
    keys = ("noise", "riot", "classification", "name", "last_seen", "message")
    return {key: body[key] for key in keys if key in body}


def drop_ranges() -> list[tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, str]]:
    if time.time() - _drop_cache["loaded_at"] > DROP_MAX_AGE_SECONDS:
        ranges = []
        for url in DROP_URLS:
            response = httpx.get(url, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            for line in response.text.splitlines():
                record = json.loads(line) if line.strip() else {}
                if "cidr" in record:
                    ranges.append((ipaddress.ip_network(record["cidr"]), record["sblid"]))
        _drop_cache.update(loaded_at=time.time(), ranges=ranges)
    return _drop_cache["ranges"]


def spamhaus_drop(ip: str) -> dict:
    address = ipaddress.ip_address(ip)
    for network, sblid in drop_ranges():
        if address.version == network.version and address in network:
            return {"listed": True, "range": str(network), "sbl_id": sblid}
    return {"listed": False}


@tool
def check_ip_reputation(ip: str) -> dict:
    """Check the reputation of one IP address (IPv4 or IPv6).

    Returns a dict with:
    - private: true for private, loopback or reserved addresses. These are not looked up.
    - greynoise: what GreyNoise saw (IPv4 only). `noise` is true if the address scans the internet,
      `riot` is true if it belongs to a known business service, and `classification`
      is malicious, benign or unknown. A `message` of "IP not observed scanning the
      internet." means GreyNoise has no data on it.
    - spamhaus_drop: `listed` is true if the address is in a range on the Spamhaus DROP
      list, which holds networks run by criminals. `sbl_id` names the listing.
    An `error` key in either source means that source could not be checked.

    This tool cannot check domains, URLs, file hashes or threat actors.
    """
    try:
        address = ipaddress.ip_address(ip.strip())
    except ValueError:
        return {"ip": ip, "error": "Not a valid IP address."}
    if not address.is_global:
        return {"ip": str(address), "private": True}

    result = {"ip": str(address), "private": False}
    for name, lookup in (("greynoise", greynoise), ("spamhaus_drop", spamhaus_drop)):
        try:
            result[name] = lookup(str(address))
        except httpx.HTTPError as error:
            result[name] = {"error": f"{name} could not be reached: {error}"}
    return result
