"""Provider data and search logic, independent of the Streamlit interface.

The CSV remains the source of truth. Missing or unusable coordinates never
remove a provider from a name/specialty search and are never plotted at (0, 0).
"""

from __future__ import annotations

import csv
import hashlib
import math
import re
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import requests


GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
DEFAULT_MAX_RESULTS = 20
MAX_RESULTS = 200
EARTH_RADIUS_MILES = 3958.8
_IDENTITY_FIELDS = ("Providers", "Address", "Specialty")

# Keep word boundaries: "ENT" must not match the end of "management".
# These categories retain the existing application's specialty grouping.
SPECIALTY_GROUPS = {
    "Chiro": [r"\bchiro\b", r"\bchiropractic\b", r"\bchiropractors?\b"],
    "PT": [r"\bphysical therapy\b", r"\bphysio\b", r"\bpt\b", r"\(pt\)"],
    "Ortho": [r"\bortho\b", r"\borthop\b", r"\borthopedics?\b", r"\borthopaedics?\b"],
    "Neuro": [r"\bneuro\b", r"\bneurology\b", r"\bneurologists?\b"],
    "Spine": [r"\bspine\b", r"\bspinal\b"],
    "Foot/Ankle": [r"\bfoot\b", r"\bankle\b", r"\bpodiat\b", r"\bpodiatry\b", r"\bpodiatrists?\b"],
    "Hand Surgeon": [r"\bhand surgeons?\b", r"\bhand & wrist\b", r"\bhand/wrist\b", r"\bupper extremity\b", r"\bhand\b"],
    "Post-Concussion": [r"\bpost-concussion\b", r"\bconcuss\b", r"\btbi\b"],
    "Heart": [r"\bcardio\b", r"\bcardiology\b", r"\bheart\b"],
    "Pain Management": [r"\bpain management\b", r"\bpain mgmt\b", r"\bpain med\b", r"\binterventional pain\b", r"\bpm&r\b", r"\bphysiat\b", r"\bphysiatry\b", r"\bphysiatrists?\b"],
    "MRI/Imaging": [r"\bmri\b", r"\bradiology\b", r"\bimaging\b", r"\bx-ray\b", r"\bct\b"],
    "Ophthalmology": [r"\bophthalm\b", r"\bophthalmology\b", r"\beye\b"],
    "Dental/Oral": [r"\bdental\b", r"\boral\b", r"\bmaxillofacial\b"],
    "Primary Care": [r"\bprimary care\b", r"\binternal medicine\b", r"\bfamily medicine\b"],
    "Urgent Care": [r"\burgent care\b"],
    "Neurosurgery": [r"\bneurosurg\b", r"\bneurosurgery\b", r"\bneurosurgeons?\b"],
    "Plastic/Reconstructive": [r"\bplastic\b", r"\breconstructive\b"],
    "Psych/Behavioral": [r"\bpsychiat\b", r"\bpsychiatry\b", r"\bpsychology\b", r"\bbehavioral\b"],
    "Extremities": [r"\bhand\b", r"\bwrist\b", r"\bextremity\b", r"\bextremities\b", r"\bextrem\b", r"\bfoot\b", r"\bankle\b"],
    "ENT": [r"\bent\b", r"\bear nose throat\b", r"\bear, nose, throat\b", r"\bear nose and throat\b", r"\bear, nose and throat\b", r"\botolaryng\b", r"\botolaryngology\b", r"\botolaryngologists?\b"],
}
_SPECIALTY_PATTERNS = {
    label: tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)
    for label, patterns in SPECIALTY_GROUPS.items()
}


def clean_csv_value(value: object) -> str:
    """Strip whitespace and accidental wrapping quotes in CSV text."""
    if value is None:
        return ""
    text = str(value).strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].strip()
    return text


def _coordinate_number(value: object, minimum: float, maximum: float) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(clean_csv_value(value))
    except (ValueError, TypeError, OverflowError):
        return None
    if not math.isfinite(number) or not minimum <= number <= maximum:
        return None
    return number


def valid_coordinates(latitude: object, longitude: object) -> bool:
    """Accept finite, in-range coordinates; (0, 0) is the legacy missing sentinel.

    A valid point on the equator or prime meridian is still accepted. Only the
    pair (0, 0), previously used for missing provider coordinates, is excluded.
    """
    lat = _coordinate_number(latitude, -90, 90)
    lng = _coordinate_number(longitude, -180, 180)
    return lat is not None and lng is not None and (lat != 0 or lng != 0)


def load_providers(csv_path: str | Path) -> list[dict]:
    """Load all CSV rows, retaining entries even when coordinates are missing.

    Row IDs are derived from provider identity, with an occurrence suffix for
    duplicate rows, so selection does not silently move when filters reorder.
    """
    providers = []
    occurrences: dict[str, int] = {}
    with Path(csv_path).open(mode="r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, skipinitialspace=True)
        required = {"Providers", "Address", "Specialty", "Latitude", "Longitude"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Provider data is missing one or more required columns.")
        for row in reader:
            provider = {
                key: clean_csv_value(row.get(key))
                for key in _IDENTITY_FIELDS
            }
            lat = _coordinate_number(row.get("Latitude"), -90, 90)
            lng = _coordinate_number(row.get("Longitude"), -180, 180)
            if not valid_coordinates(lat, lng):
                lat = lng = None
            provider.update(Latitude=lat, Longitude=lng)
            # Coordinates may be corrected without changing a provider's ID.
            identity = "\x1f".join(str(provider.get(key, "")) for key in _IDENTITY_FIELDS)
            digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
            occurrences[digest] = occurrences.get(digest, 0) + 1
            provider["id"] = f"{digest}-{occurrences[digest]}"
            providers.append(provider)
    return providers
def specialty_groups_for_text(text: object) -> set[str]:
    value = clean_csv_value(text)
    return {
        label for label, patterns in _SPECIALTY_PATTERNS.items()
        if any(pattern.search(value) for pattern in patterns)
    }


def available_specialty_groups(providers: Iterable[Mapping]) -> list[str]:
    found: set[str] = set()
    for provider in providers:
        found.update(specialty_groups_for_text(provider.get("Specialty", "")))
    return sorted(found)


def filter_by_name(providers: Iterable[Mapping], name_query: str = "") -> list[dict]:
    query = clean_csv_value(name_query).casefold()
    return [
        dict(provider) for provider in providers
        if not query or query in clean_csv_value(provider.get("Providers")).casefold()
    ]


def filter_by_groups(providers: Iterable[Mapping], selected_groups: Iterable[str] = ()) -> list[dict]:
    selected = set(selected_groups or ())
    return [
        dict(provider) for provider in providers
        if not selected or selected.intersection(specialty_groups_for_text(provider.get("Specialty", "")))
    ]


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return straight-line miles; this is not driving distance or travel time."""
    coords = (
        _coordinate_number(lat1, -90, 90), _coordinate_number(lon1, -180, 180),
        _coordinate_number(lat2, -90, 90), _coordinate_number(lon2, -180, 180),
    )
    if any(value is None for value in coords):
        raise ValueError("Distance requires finite, in-range coordinates.")
    lat1, lon1, lat2, lon2 = coords
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    # Floating-point rounding near antipodes must not make sqrt(1-a) negative.
    a = min(1.0, max(0.0, a))
    return EARTH_RADIUS_MILES * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_distances(client_lat: float, client_lng: float, providers: Iterable[Mapping]) -> list[dict]:
    """Return independent rows, using None for an unavailable distance."""
    if not valid_coordinates(client_lat, client_lng):
        raise ValueError("The search location does not have valid coordinates.")
    results = []
    for provider in providers:
        row = dict(provider)
        lat, lng = row.get("Latitude"), row.get("Longitude")
        row["DistanceMiles"] = (
            haversine_distance(client_lat, client_lng, lat, lng)
            if valid_coordinates(lat, lng) else None
        )
        results.append(row)
    return results


def search_providers(
    providers: Iterable[Mapping],
    name_query: str = "",
    selected_groups: Iterable[str] = (),
    max_results: int = DEFAULT_MAX_RESULTS,
    client_location: Sequence[float] | None = None,
) -> tuple[list[dict], int]:
    """Return (limited sorted results, total filtered matches).

    Name and specialty filters are combined with AND; multiple selected
    specialty groups are ORed. Providers without coordinates sort last when
    searching by distance and remain accessible in alphabetical browsing.
    """
    limit = max(1, min(MAX_RESULTS, int(max_results)))
    filtered = filter_by_groups(filter_by_name(providers, name_query), selected_groups)
    alphabetic_key = lambda row: (
        clean_csv_value(row.get("Providers")).casefold(),
        clean_csv_value(row.get("Address")).casefold(),
    )
    if client_location is not None:
        if len(client_location) != 2:
            raise ValueError("A search location requires latitude and longitude.")
        filtered = compute_distances(client_location[0], client_location[1], filtered)
        filtered.sort(key=lambda row: (
            row["DistanceMiles"] is None,
            row["DistanceMiles"] if row["DistanceMiles"] is not None else math.inf,
            alphabetic_key(row),
        ))
    else:
        # An earlier address search must not leave stale distances in browsing.
        for row in filtered:
            row.pop("DistanceMiles", None)
        filtered.sort(key=alphabetic_key)
    return filtered[:limit], len(filtered)


def geocode_address(address: str, api_key: str | None) -> tuple[float | None, float | None, str | None]:
    """Geocode a search address without exposing keys or request URLs in errors.

    Cache successful lookups in the UI layer as appropriate. This function
    itself does not persist client addresses or configuration.
    """
    query = (address or "").strip()
    if not query:
        return None, None, "Enter an address, city, or ZIP code to search by distance."
    if not api_key:
        return None, None, "Address search is not configured yet. You can still search by provider name or specialty."
    try:
        response = requests.get(
            GEOCODE_URL,
            params={"address": query, "key": api_key},
            timeout=(5, 15),
        )
        response.raise_for_status()
        data = response.json()
    except requests.Timeout:
        return None, None, "Address lookup timed out. Please try again."
    except requests.RequestException:
        return None, None, "Address lookup is temporarily unavailable. Please try again."
    except (ValueError, TypeError):
        return None, None, "Address lookup returned an unreadable response. Please try again."

    if not isinstance(data, dict):
        return None, None, "Address lookup returned an unreadable response. Please try again."
    status = data.get("status")
    if not isinstance(status, str):
        return None, None, "Address lookup returned an unreadable response. Please try again."
    if status == "OK":
        try:
            location = data["results"][0]["geometry"]["location"]
            lat, lng = location["lat"], location["lng"]
        except (KeyError, IndexError, TypeError):
            return None, None, "Address lookup did not return a usable location. Please try a more specific address."
        if valid_coordinates(lat, lng):
            return float(lat), float(lng), None
        return None, None, "Address lookup did not return a usable location. Please try a more specific address."
    messages = {
        "ZERO_RESULTS": "No location matched that address. Please check the city, state, or ZIP code.",
        "INVALID_REQUEST": "That address could not be searched. Please enter a more complete address.",
        "REQUEST_DENIED": "Address search needs a configuration update. You can still search by name or specialty.",
        "OVER_QUERY_LIMIT": "Address search has reached its usage limit. Please try again later.",
        "OVER_DAILY_LIMIT": "Address search has reached its usage limit. Please try again later.",
        "UNKNOWN_ERROR": "Address lookup is temporarily unavailable. Please try again.",
    }
    return None, None, messages.get(status, "Address lookup is temporarily unavailable. Please try again.")
