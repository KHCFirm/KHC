"""Behavioral regression checks for search, data loading, and geocoding."""

import copy
import csv
import io
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from provider_finder_core import (
    available_specialty_groups,
    compute_distances,
    geocode_address,
    haversine_distance,
    load_providers,
    search_providers,
    specialty_groups_for_text,
    valid_coordinates,
)


def provider(name, lat, lng, specialty="Ortho", address="1 Main Street"):
    return {
        "id": name,
        "Providers": name,
        "Address": address,
        "Specialty": specialty,
        "Latitude": lat,
        "Longitude": lng,
    }


class ProviderSearchTests(unittest.TestCase):
    def setUp(self):
        self.providers = [
            provider("zeta Clinic", 40.01, -74.0, "Pain Mgmt"),
            provider("Alpha Ortho", 41.0, -74.0, "Ortho"),
            provider("Beta Neuro", 40.2, -74.0, "Neurosurgeon"),
            provider("Unknown Office", None, None, "Ortho"),
        ]

    def test_nearest_first_keeps_unlocated_providers_last(self):
        rows, count = search_providers(self.providers, client_location=(40, -74))
        self.assertEqual(count, 4)
        self.assertEqual([row["Providers"] for row in rows], ["zeta Clinic", "Beta Neuro", "Alpha Ortho", "Unknown Office"])
        self.assertAlmostEqual(rows[0]["DistanceMiles"], 0.69094, places=3)
        self.assertIsNone(rows[-1]["DistanceMiles"])

    def test_alphabetical_browsing_clears_old_distances(self):
        self.providers[1]["DistanceMiles"] = 10.0
        rows, count = search_providers(self.providers)
        self.assertEqual(count, 4)
        self.assertEqual([row["Providers"] for row in rows], ["Alpha Ortho", "Beta Neuro", "Unknown Office", "zeta Clinic"])
        self.assertTrue(all("DistanceMiles" not in row for row in rows))
        self.assertEqual(self.providers[1]["DistanceMiles"], 10.0)

    def test_filters_are_name_and_any_selected_specialty(self):
        rows, count = search_providers(self.providers, selected_groups=["Ortho", "Neurosurgery"])
        self.assertEqual(count, 3)
        self.assertEqual({row["Providers"] for row in rows}, {"Alpha Ortho", "Beta Neuro", "Unknown Office"})
        rows, count = search_providers(self.providers, " ALPHA ", ["Ortho", "Neurosurgery"])
        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["Providers"], "Alpha Ortho")
        rows, count = search_providers(self.providers, "ALPHA", ["Pain Management"])
        self.assertEqual((rows, count), ([], 0))

    def test_search_does_not_mutate_or_share_provider_rows(self):
        original = copy.deepcopy(self.providers)
        rows, _ = search_providers(self.providers, client_location=(40, -74))
        rows[0]["Providers"] = "Changed outside source"
        self.assertEqual(self.providers, original)
        self.assertTrue(all(row is not source for row in rows for source in self.providers))

    def test_limit_keeps_total_match_count(self):
        rows, count = search_providers(self.providers, max_results=2)
        self.assertEqual((len(rows), count), (2, 4))
        many = self.providers * 100
        rows, count = search_providers(many, max_results=999)
        self.assertEqual((len(rows), count), (200, 400))

    def test_specialty_regressions(self):
        self.assertIn("Neurosurgery", specialty_groups_for_text("Neurosurgeon, Spine, ortho"))
        self.assertIn("Pain Management", specialty_groups_for_text("Neuro, Pain Mgmt"))
        self.assertIn("Ortho", specialty_groups_for_text("Orthopedics"))
        self.assertNotIn("ENT", specialty_groups_for_text("Pain Management"))
        self.assertEqual(specialty_groups_for_text("ENT"), {"ENT"})
        self.assertNotIn("Neuro", specialty_groups_for_text("Neurosurgeon"))
        self.assertEqual(available_specialty_groups(self.providers), ["Neurosurgery", "Ortho", "Pain Management"])


class CoordinatesAndLoadingTests(unittest.TestCase):
    def test_missing_out_of_range_and_nonfinite_coordinates(self):
        invalid = [
            (None, -74), (40, None), ("", ""), (0, 0),
            (math.nan, -74), (40, math.inf), (-math.inf, -74),
            (91, -74), (-91, -74), (40, 181), (40, -181),
            (True, -74), ("not a coordinate", -74),
        ]
        for lat, lng in invalid:
            with self.subTest(lat=lat, lng=lng):
                self.assertFalse(valid_coordinates(lat, lng))
                row = compute_distances(40, -74, [provider("Unknown", lat, lng)])[0]
                self.assertIsNone(row["DistanceMiles"])
        for lat, lng in [(0, 10), (10, 0), (90, 180), (-90, -180), ("40", "-74")]:
            self.assertTrue(valid_coordinates(lat, lng))

    def test_distances_are_miles_and_antipodes_are_finite(self):
        self.assertEqual(haversine_distance(40, -74, 40, -74), 0)
        self.assertAlmostEqual(haversine_distance(40, -74, 41, -74), 69.094, places=2)
        self.assertAlmostEqual(haversine_distance(0, 0, 0, 180), math.pi * 3958.8, places=4)
        with self.assertRaises(ValueError):
            haversine_distance(math.nan, 0, 40, -74)

    def test_loader_preserves_rows_and_handles_bom_quotes_and_invalid_coords(self):
        content = io.StringIO()
        writer = csv.writer(content)
        writer.writerow(["Providers", "Address", "Specialty", "Latitude", "Longitude"])
        writer.writerow([' "Alpha" ', "1 Main St", " Ortho ", "40", "-74"])
        writer.writerow(["Missing", "2 Main St", "Pain Mgmt", "nan", "-74"])
        writer.writerow(["Missing", "2 Main St", "Pain Mgmt", "nan", "-74"])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "providers.csv"
            path.write_text(content.getvalue(), encoding="utf-8-sig")
            rows = load_providers(path)
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["Providers"], "Alpha")
            self.assertEqual(rows[0]["Specialty"], "Ortho")
            self.assertEqual((rows[0]["Latitude"], rows[0]["Longitude"]), (40.0, -74.0))
            self.assertEqual((rows[1]["Latitude"], rows[1]["Longitude"]), (None, None))
            self.assertEqual(len({row["id"] for row in rows}), 3)
            self.assertEqual(rows, load_providers(path))

    def test_actual_provider_data_has_no_lost_rows(self):
        root = Path(__file__).resolve().parents[1]
        path = root / "provider_finder.csv"
        if not path.exists():
            path = root / "Providers with Coords2.csv"
        with path.open(encoding="utf-8-sig", newline="") as handle:
            raw = list(csv.DictReader(handle, skipinitialspace=True))
        loaded = load_providers(path)
        self.assertEqual(len(loaded), len(raw))
        self.assertGreater(len(loaded), 0)
        self.assertEqual(len({row["id"] for row in loaded}), len(loaded))


class GeocodingTests(unittest.TestCase):
    def mock_response(self, payload):
        response = Mock()
        response.json.return_value = payload
        response.raise_for_status.return_value = None
        return response

    @patch("provider_finder_core.requests.get")
    def test_success_and_request_timeout(self, get):
        get.return_value = self.mock_response({"status": "OK", "results": [{"geometry": {"location": {"lat": 40.0, "lng": -74.0}}}]})
        self.assertEqual(geocode_address(" City, NJ ", "server-secret"), (40.0, -74.0, None))
        kwargs = get.call_args.kwargs
        self.assertEqual(kwargs["params"], {"address": "City, NJ", "key": "server-secret"})
        self.assertEqual(kwargs["timeout"], (5, 15))

    @patch("provider_finder_core.requests.get")
    def test_blank_input_or_missing_key_does_not_send_request(self, get):
        self.assertIsNotNone(geocode_address(" ", "key")[2])
        self.assertIsNotNone(geocode_address("City, NJ", None)[2])
        get.assert_not_called()

    @patch("provider_finder_core.requests.get")
    def test_errors_never_echo_url_key_or_server_error_message(self, get):
        leaked = "https://maps.googleapis.com/maps/api/geocode/json?key=private-secret&address=private-address"
        for error in [requests.Timeout(leaked), requests.ConnectionError(leaked), requests.HTTPError(leaked), ValueError(leaked)]:
            with self.subTest(error=type(error).__name__):
                get.side_effect = error
                lat, lng, message = geocode_address("City", "private-secret")
                self.assertIsNone(lat)
                self.assertIsNone(lng)
                self.assertNotIn("private-secret", message)
                self.assertNotIn("private-address", message)
        get.side_effect = None
        get.return_value = self.mock_response({"status": "REQUEST_DENIED", "error_message": leaked})
        self.assertNotIn("private-secret", geocode_address("City", "private-secret")[2])

    @patch("provider_finder_core.requests.get")
    def test_empty_malformed_and_invalid_geocode_responses(self, get):
        payloads = [
            None, [], {"status": []}, {"status": "ZERO_RESULTS"}, {"status": "OVER_QUERY_LIMIT"},
            {"status": "OK", "results": []},
            {"status": "OK", "results": [{"geometry": {"location": {"lat": math.nan, "lng": -74}}}]},
            {"status": "OK", "results": [{"geometry": {"location": {"lat": 40, "lng": 999}}}]},
        ]
        for payload in payloads:
            with self.subTest(payload=payload):
                get.return_value = self.mock_response(payload)
                lat, lng, message = geocode_address("City", "key")
                self.assertEqual((lat, lng), (None, None))
                self.assertTrue(message)


if __name__ == "__main__":
    unittest.main()
