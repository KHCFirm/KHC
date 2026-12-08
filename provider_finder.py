"""Provider Finder: compact provider search with a synchronized map."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from provider_finder_core import (
    available_specialty_groups,
    geocode_address,
    load_providers,
    search_providers,
    specialty_groups_for_text,
)
from provider_finder_maps import standard_map_html


APP_DIR = Path(__file__).resolve().parent
DATA_PATH = APP_DIR / "provider_finder.csv"

st.set_page_config(page_title="Provider Finder", page_icon="📍", layout="wide", initial_sidebar_state="expanded")

results_component = components.declare_component(
    "provider_finder_results", path=str(APP_DIR / "provider_finder_component")
)


def setting(name, default=""):
    """Read environment/secrets without failing an unconfigured local install."""
    value = os.environ.get(name)
    if value is None:
        try:
            value = st.secrets.get(name, default)
        except (FileNotFoundError, KeyError):
            value = default
    return str(value).strip() if value is not None else default


@st.cache_data(show_spinner=False)
def read_directory(path, modified_ns):
    # The timestamp invalidates the cache when the CSV is updated in place.
    return load_providers(path)


class AddressLookupError(Exception):
    """A safe, retryable geocoding error, never containing a request URL."""


@st.cache_data(show_spinner=False, ttl=86400, max_entries=256)
def lookup_address(address, api_key):
    lat, lng, error = geocode_address(address, api_key)
    if error:
        # Streamlit does not cache exceptions. A timeout must not poison retries.
        raise AddressLookupError(error)
    return lat, lng


def reset_search():
    st.session_state.pf_address = ""
    st.session_state.pf_name = ""
    st.session_state.pf_groups = []
    st.session_state.pf_limit = 20
    st.session_state.pf_applied = None
    st.session_state.pf_selected = None
    st.session_state.pf_revision = st.session_state.get("pf_revision", 0) + 1


st.markdown("""
<style>
  .stApp { background: #f5f7fb; }
  .block-container { max-width: 100%; padding: 3.5rem 1.4rem 0 !important; }
  [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap: 0.75rem; }
  [data-testid="stHeader"] { background: rgba(245,247,251,.96); }
  [data-testid="stSidebar"] { background: #fff; border-right: 1px solid #e3e9ef; min-width: 285px; max-width: 300px; }
  [data-testid="stSidebarUserContent"] { padding: 0.9rem 1.1rem 1rem; }
  [data-testid="stSidebar"] h2 { font-size: 1.2rem; padding-top: 0; }
  [data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.8rem; }
  [data-testid="stForm"] { padding: 0; border: none; }
  .pf-heading { display:flex; align-items:center; gap:12px; padding:0 0 5px; }
  .pf-mark { width:42px; height:42px; border-radius:13px; background:#087f8c; display:grid; place-items:center; flex-shrink:0; }
  .pf-heading h1 { color:#183047; font-size:26px; line-height:1.2; margin:0; padding:0; letter-spacing:-.7px; }
  .pf-subtitle { color:#657688; font-size:13px; line-height:1.45; margin:5px 0 0; }
  .pf-directory { margin-left:auto; padding:7px 11px; background:#e7f3f2; color:#186d71; border-radius:8px; font-size:12px; font-weight:600; white-space:nowrap; }
  .pf-sidebar-note { color:#718092; font-size:12px; line-height:1.5; margin-top:0.25rem; }
  @media (max-width: 800px) {
    .block-container { padding:3.4rem .7rem 0 !important; }
    .pf-heading h1 { font-size:23px; }
    .pf-directory { display:none; }
  }
</style>
""", unsafe_allow_html=True)

try:
    providers = read_directory(str(DATA_PATH), DATA_PATH.stat().st_mtime_ns)
except (OSError, ValueError):
    st.error("The provider directory could not be loaded. Check provider_finder.csv and its required columns.")
    st.stop()

st.markdown(f"""
<div class="pf-heading">
  <div class="pf-mark" aria-hidden="true"><svg width="25" height="25" viewBox="0 0 24 24" fill="none"><path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z" stroke="white" stroke-width="1.8"/><circle cx="12" cy="10" r="2.8" stroke="white" stroke-width="1.8"/></svg></div>
  <div><h1>Provider Finder</h1><p class="pf-subtitle">Find providers by location, name, and specialty.</p></div>
  <span class="pf-directory">{len(providers):,} provider locations</span>
</div>
""", unsafe_allow_html=True)

st.session_state.setdefault("pf_applied", None)
st.session_state.setdefault("pf_selected", None)
st.session_state.setdefault("pf_revision", 0)

with st.sidebar:
    st.subheader("Find a provider")
    with st.form("provider_search", border=False):
        address = st.text_input("Starting address", placeholder="Address, city, or ZIP code", key="pf_address", help="Optional. Sort providers by straight-line distance from this location.")
        name = st.text_input("Provider name", placeholder="Search a name or practice", key="pf_name")
        groups = st.multiselect("Specialty", options=available_specialty_groups(providers), placeholder="All specialties", key="pf_groups", help="Select one or more specialties. A provider may match any selected specialty.")
        limit = st.number_input("Maximum results", min_value=1, max_value=200, value=20, step=1, key="pf_limit")
        submitted = st.form_submit_button("Find providers", type="primary", use_container_width=True)
    st.button("Reset filters", on_click=reset_search, use_container_width=True)
    st.markdown('<div class="pf-sidebar-note">Leave the address blank to browse by name or specialty. Distances are straight-line estimates; use Directions for the driving route.</div>', unsafe_allow_html=True)

if submitted:
    st.session_state.pf_revision += 1
    origin, error = None, None
    if address.strip():
        key = setting("GOOGLE_GEOCODING_API_KEY") or setting("API_KEY")
        with st.spinner("Finding your starting location…"):
            try:
                lat, lng = lookup_address(address.strip(), key)
                if lat is not None and lng is not None:
                    origin = {"lat": lat, "lng": lng}
            except AddressLookupError as exc:
                error = str(exc)
    st.session_state.pf_applied = {
        "name": name, "groups": groups, "limit": int(limit),
        "origin": origin, "error": error,
    }
    st.session_state.pf_selected = None

applied = st.session_state.pf_applied
origin = applied["origin"] if applied else None
if applied:
    results, total = search_providers(
        providers, name_query=applied["name"], selected_groups=applied["groups"],
        max_results=applied["limit"],
        client_location=(origin["lat"], origin["lng"]) if origin else None,
    )
    if applied["error"]:
        st.sidebar.warning(applied["error"] + " Results are sorted by name.")
else:
    results, total = [], 0

for provider in results:
    provider["groups"] = sorted(specialty_groups_for_text(provider.get("Specialty", "")))

result_ids = {provider["id"] for provider in results}
if st.session_state.pf_selected not in result_ids:
    st.session_state.pf_selected = None

sort_label = "Closest first" if origin else "Alphabetical"
search_label = f"{len(results):,} of {total:,} matches · {sort_label}" if applied else "Search the provider directory"
browser_key = setting("GOOGLE_MAPS_BROWSER_KEY")
fallback_html = standard_map_html(results, origin, st.session_state.pf_selected)
selection = results_component(
    results=results, origin=origin, total_count=total, searched=bool(applied),
    search_label=search_label, selected_id=st.session_state.pf_selected,
    maps_api_key=browser_key, maps_map_id=setting("GOOGLE_MAPS_MAP_ID", "DEMO_MAP_ID"),
    fallback_map_html=fallback_html, key="provider_results", default=None,
    search_revision=st.session_state.pf_revision,
)

if isinstance(selection, dict) and selection.get("search_revision") == st.session_state.pf_revision and not submitted:
    selected_id = selection.get("selected_id")
    if (selected_id is None or selected_id in result_ids) and selected_id != st.session_state.pf_selected:
        st.session_state.pf_selected = selected_id
        st.rerun()

