"""Source admission into plane A. No auto-promotion. Synthetic never becomes real A.

Author: Aziel Eliab only.
"""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

from ..card import CardError, scan_identity, scan_intent

PLANES = ("A", "B", "C")
SOURCE_CLASSES = (
    "enacted_law",
    "treaty",
    "manuscript",
    "inscription",
    "first_hand",
    "instrument",
    "government_stat",
    "secondary",
    "news",
    "synthetic",
    "modeled",
)

PRIVATE_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "169.254.169.254"}


def _normalize_host(host: str) -> str:
    text = host.strip().lower().rstrip(".")
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    return text


def _parse_ipv4_loose(host: str):
    parts = host.split(".")
    if len(parts) != 4:
        return None
    nums = []
    for part in parts:
        if not part:
            return None
        try:
            if part.startswith("0x"):
                nums.append(int(part, 16))
            elif part.startswith("0") and part != "0" and part.isdigit():
                nums.append(int(part, 8))
            elif part.isdigit():
                nums.append(int(part, 10))
            else:
                return None
        except ValueError:
            return None
    if any(n < 0 or n > 255 for n in nums):
        return None
    return ipaddress.IPv4Address(bytes(nums))


def _blocked_ip(host: str) -> bool:
    candidate = host
    if candidate.startswith("::ffff:"):
        candidate = candidate.split("::ffff:", 1)[1]
    try:
        loose = _parse_ipv4_loose(candidate)
        if loose is not None:
            ip = loose
        elif candidate.isdigit():
            ip = ipaddress.ip_address(int(candidate))
        elif candidate.startswith("0x"):
            ip = ipaddress.ip_address(int(candidate, 16))
        else:
            ip = ipaddress.ip_address(candidate)
    except ValueError:
        return False
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def refuse_ssrf(uri: str | None) -> None:
    if not uri:
        return
    parsed = urlparse(uri)
    host = _normalize_host(parsed.hostname or "")
    if parsed.scheme in {"file", "ftp", "gopher"}:
        raise CardError("SSRF_REFUSE", "source URI scheme is not allowed")
    if host in PRIVATE_HOSTS or host.endswith(".internal") or host.endswith(".local") or host == "localhost":
        raise CardError("SSRF_REFUSE", "source URI resolves to a blocked host")
    if _blocked_ip(host):
        raise CardError("SSRF_REFUSE", "source URI is a private address")
    if host.startswith("10.") or host.startswith("192.168.") or host.startswith("127."):
        raise CardError("SSRF_REFUSE", "source URI is a private address")
    if host.startswith("172."):
        parts = host.split(".")
        if len(parts) > 1 and parts[1].isdigit() and 16 <= int(parts[1]) <= 31:
            raise CardError("SSRF_REFUSE", "source URI is a private address")


def admission_decision(manifest: dict[str, Any]) -> dict[str, Any]:
    scan_identity(manifest)
    scan_intent(manifest)
    refuse_ssrf(manifest.get("uri") or manifest.get("URI"))
    source_class = str(manifest.get("source_class") or "")
    rights = str(manifest.get("rights_status") or "")
    selector = manifest.get("selector")
    bytes_hash = manifest.get("bytes_hash")
    plane_requested = str(manifest.get("plane") or "A")
    reasons = []
    if source_class in {"synthetic", "modeled"} or manifest.get("surface") in {"MOCK", "SYNTHETIC"}:
        reasons.append("synthetic_or_modeled_never_A")
    if source_class in {"secondary", "news"}:
        reasons.append("secondary_not_auto_A")
    if source_class == "government_stat" and manifest.get("published_estimate"):
        reasons.append("published_estimate_is_B")
    if not bytes_hash:
        reasons.append("missing_hash")
    if not selector:
        reasons.append("missing_selector")
    if rights not in {"approved", "public", "rights-cleared"}:
        reasons.append("rights_not_approved")
    if manifest.get("directness") is False:
        reasons.append("directness_not_demonstrated")
    admit_a = plane_requested == "A" and not reasons
    if admit_a:
        # Eligible for Plane A, but not admitted until admit writes an observation.
        state = "staged"
        plane = "A"
    elif reasons and ("missing_hash" in reasons or "missing_selector" in reasons or "rights_not_approved" in reasons):
        state = "quarantine"
        plane = None
    else:
        state = "pending" if plane_requested == "A" else "derived"
        plane = "B" if source_class in {"modeled", "government_stat"} or manifest.get("published_estimate") else (
            "C" if plane_requested == "C" else ("B" if plane_requested == "B" else None)
        )
        if source_class == "synthetic":
            plane = None
            state = "quarantine"
    return {
        "admit_a": admit_a,
        "state": state,
        "plane": plane,
        "reasons": reasons,
        "auto_promotion": False,
        "source_class": source_class,
    }


def legal_lifecycle(record: dict[str, Any]) -> dict[str, Any]:
    """Bill / passed / signed / effective / amended / repealed stay separate."""
    state = str(record.get("lifecycle") or record.get("state") or "")
    enacted = state in {"enacted", "effective", "signed_and_effective"}
    return {
        "lifecycle": state,
        "enacted_law": enacted,
        "bill": state in {"bill", "introduced"},
        "passed": state == "passed",
        "separate_states": True,
    }
