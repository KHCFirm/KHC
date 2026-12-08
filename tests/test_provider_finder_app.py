"""Smoke/regression tests for the deployed entrypoint and search workflow."""

import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from provider_finder_maps import standard_map_html


ROOT = Path(__file__).resolve().parents[1]


class ProviderFinderAppTests(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()
        self.environment = patch.dict(os.environ, {
            "API_KEY": "",
            "GOOGLE_GEOCODING_API_KEY": "",
            "GOOGLE_MAPS_BROWSER_KEY": "",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def start(self, entrypoint="provider_finder.py"):
        app = AppTest.from_file(str(ROOT / entrypoint), default_timeout=10).run()
        self.assertEqual(len(app.exception), 0, [item.message for item in app.exception])
        return app

    def payload(self, app):
        return json.loads(app.get("component_instance")[0].proto.json_args)

    def submit(self, app):
        app.button[0].click().run()
        self.assertEqual(len(app.exception), 0, [item.message for item in app.exception])
        return self.payload(app)

    def emit_selection(self, app, selected_id):
        payload = self.payload(app)
        key = payload["key"]
        app.session_state[key] = {
            "selected_id": selected_id,
            "search_revision": payload["search_revision"],
        }
        app.run()
        self.assertEqual(len(app.exception), 0, [item.message for item in app.exception])

    def test_current_and_compatibility_entrypoints_start_without_secrets(self):
        for entrypoint in ("provider_finder.py", "TEST.py"):
            with self.subTest(entrypoint=entrypoint):
                app = self.start(entrypoint)
                payload = self.payload(app)
                self.assertEqual(payload["results"], [])
                self.assertFalse(payload["searched"])
                self.assertEqual(payload["maps_api_key"], "")
                self.assertEqual(len(app.error), 0)

    def test_name_specialty_search_and_no_match_state(self):
        app = self.start()
        app.text_input(key="pf_name").set_value("ortho")
        app.multiselect(key="pf_groups").set_value(["Ortho"])
        payload = self.submit(app)
        self.assertGreater(len(payload["results"]), 0)
        self.assertTrue(all("ortho" in row["Providers"].lower() for row in payload["results"]))
        self.assertTrue(all("Ortho" in row["groups"] for row in payload["results"]))
        self.assertIn("Alphabetical", payload["search_label"])
        self.assertIn("Provider locations", payload["fallback_map_html"])
        app.text_input(key="pf_name").set_value("provider-that-does-not-exist-xyz")
        payload = self.submit(app)
        self.assertTrue(payload["searched"])
        self.assertEqual(payload["results"], [])
        self.assertEqual(payload["total_count"], 0)

    def test_reset_clears_filters_results_and_selection(self):
        app = self.start()
        app.text_input(key="pf_name").set_value("ortho")
        app.multiselect(key="pf_groups").set_value(["Ortho"])
        app.number_input(key="pf_limit").set_value(3)
        payload = self.submit(app)
        self.assertEqual(len(payload["results"]), 3)
        self.emit_selection(app, payload["results"][0]["id"])
        app.button[1].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.text_input(key="pf_name").value, "")
        self.assertEqual(app.text_input(key="pf_address").value, "")
        self.assertEqual(app.multiselect(key="pf_groups").value, [])
        self.assertEqual(app.number_input(key="pf_limit").value, 20)
        self.assertIsNone(app.session_state["pf_selected"])
        self.assertFalse(self.payload(app)["searched"])
        self.assertEqual(self.payload(app)["results"], [])

    def test_address_failure_keeps_filtered_results_available(self):
        with patch("provider_finder_core.geocode_address", return_value=(None, None, "Address lookup timed out. Please try again.")) as lookup:
            app = self.start()
            app.text_input(key="pf_address").set_value("Test address for timeout")
            app.text_input(key="pf_name").set_value("Ortho")
            payload = self.submit(app)
            lookup.assert_called_once()
        self.assertIsNone(payload["origin"])
        self.assertGreater(len(payload["results"]), 0)
        self.assertIn("Alphabetical", payload["search_label"])
        self.assertTrue(any("timed out" in message.value for message in app.warning))
        self.assertTrue(all("DistanceMiles" not in row for row in payload["results"]))

    def test_address_success_uses_legacy_key_and_sorts_nearest_first(self):
        with patch.dict(os.environ, {"API_KEY": "legacy-server-test-secret"}), patch(
            "provider_finder_core.geocode_address", return_value=(40.0, -74.0, None)
        ) as lookup:
            app = self.start()
            app.text_input(key="pf_address").set_value("Test address for nearest search")
            app.number_input(key="pf_limit").set_value(7)
            payload = self.submit(app)
            lookup.assert_called_once_with("Test address for nearest search", "legacy-server-test-secret")
        self.assertEqual(payload["origin"], {"lat": 40.0, "lng": -74.0})
        self.assertEqual(len(payload["results"]), 7)
        self.assertIn("Closest first", payload["search_label"])
        distances = [row["DistanceMiles"] for row in payload["results"]]
        self.assertEqual(distances, sorted(distances))
        self.assertNotIn("legacy-server-test-secret", json.dumps(payload))

    def test_retry_same_address_recovers_after_transient_failure(self):
        with patch.dict(os.environ, {"API_KEY": "retry-test-key"}), patch(
            "provider_finder_core.geocode_address",
            side_effect=[
                (None, None, "Address lookup timed out. Please try again."),
                (40.0, -74.0, None),
            ],
        ) as lookup:
            app = self.start()
            app.text_input(key="pf_address").set_value("Same address for retry")
            first = self.submit(app)
            self.assertIsNone(first["origin"])
            self.assertIn("Alphabetical", first["search_label"])
            # Submit the identical address and key without clearing any cache.
            recovered = self.submit(app)
            self.assertEqual(lookup.call_count, 2)
            self.assertEqual(recovered["origin"], {"lat": 40.0, "lng": -74.0})
            self.assertIn("Closest first", recovered["search_label"])
            self.assertEqual(len(app.warning), 0)
            # A successful lookup is reusable on the following submission.
            self.submit(app)
            self.assertEqual(lookup.call_count, 2)

    def test_fit_all_clears_selected_map_focus(self):
        app = self.start()
        app.text_input(key="pf_name").set_value("Ortho")
        payload = self.submit(app)
        selected = payload["results"][0]["id"]
        self.emit_selection(app, selected)
        self.assertEqual(app.session_state["pf_selected"], selected)
        self.emit_selection(app, None)
        self.assertIsNone(app.session_state["pf_selected"])
        self.assertIsNone(self.payload(app)["selected_id"])

    def test_new_search_does_not_reuse_stale_component_selection(self):
        app = self.start()
        app.text_input(key="pf_name").set_value("Ortho")
        payload = self.submit(app)
        selected = payload["results"][0]["id"]
        self.emit_selection(app, selected)
        self.assertEqual(app.session_state["pf_selected"], selected)
        self.submit(app)
        self.assertIsNone(app.session_state["pf_selected"])
        # A subsequent app rerun must not consume the last search's event again.
        app.run()
        self.assertIsNone(app.session_state["pf_selected"])


class MapSafetyTests(unittest.TestCase):
    def test_provider_text_cannot_break_out_of_map_html_or_execute_markup(self):
        attack = '</script><script>window.providerInjected=true</script><img src=x onerror="alert(1)">&\u2028\u2029'
        page = standard_map_html([{
            "id": "test-provider", "Providers": attack, "Address": attack,
            "Latitude": 40, "Longitude": -74, "DistanceMiles": 1.5,
        }])
        self.assertNotIn(attack, page)
        self.assertNotIn("<script>window.providerInjected", page)
        self.assertIn("\\u003c/script\\u003e", page)
        self.assertIn("\\u0026", page)
        payload = page.split('<script type="application/json" id="provider-map-data">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload)["points"][0]["name"], attack)
        self.assertEqual(json.loads(payload)["points"][0]["address"], attack)
        self.assertIn("textContent=value", page)

    def test_raster_map_keeps_all_valid_pins_and_selected_focus(self):
        rows = [
            {"id": "a", "Providers": "Near", "Address": "First", "Latitude": 40, "Longitude": -74},
            {"id": "b", "Providers": "Far", "Address": "Second", "Latitude": 41, "Longitude": -73},
            {"id": "c", "Providers": "Missing", "Address": "Third", "Latitude": None, "Longitude": None},
        ]
        page = standard_map_html(rows, {"lat": 39, "lng": -75}, "b")
        payload = page.split('<script type="application/json" id="provider-map-data">', 1)[1].split("</script>", 1)[0]
        data = json.loads(payload)
        self.assertEqual([point["number"] for point in data["points"]], [1, 2])
        self.assertEqual([point["selected"] for point in data["points"]], [False, True])
        self.assertEqual(data["origin"], {"lat": 39.0, "lng": -75.0})
        self.assertIn("https://tile.openstreetmap.org/{z}/{x}/{y}.png", page)
        self.assertNotIn("WebGL", page)
        self.assertEqual(standard_map_html([]), "")


if __name__ == "__main__":
    unittest.main()
