# Provider Finder

A Streamlit directory for finding nearby medical provider locations by address,
provider name, and specialty. The provider results and map share one screen.

## Using the app

1. Enter a starting address, city, or ZIP code, or leave it blank to browse.
2. Optionally enter a provider name and select one or more specialties.
3. Click **Find providers**.
4. Use the arrows beneath the provider list to view additional results. The map
   includes every mapped location in the selected result limit, across all pages.
5. Select a provider name to highlight its location. **Fit all** returns to all
   results. **Directions** and **Google Maps** open Google Maps in a new tab.

Address searches sort by straight-line distance in miles. They do not calculate
road distance or driving time. Searches without a usable address sort by name.
Multiple selected specialties use OR matching. Providers with missing coordinates
stay in the results with no misleading distance or map pin.

The list adapts its page size to the available screen height. Standard desktop
windows show the list and map side by side without scrolling the page; narrow
screens stack the panels. Very short windows or enlarged accessibility text may
still require page scrolling. Search controls remain in Streamlit's sidebar.

## Files

| File | Purpose |
| --- | --- |
| `provider_finder.py` | Main Streamlit application and production entrypoint |
| `provider_finder_core.py` | CSV loading, specialties, geocoding, distance and search |
| `provider_finder_maps.py` | Leaflet/OpenStreetMap fallback while Google Maps is unconfigured |
| `provider_finder_component/index.html` | Responsive result list and Google Maps component |
| `provider_finder.csv` | Provider directory, with original columns and records preserved |
| `TEST.py` | Legacy compatibility launcher for older deployments |
| `provider_finder_setup.sh` | Optional local setup and launch script |
| `.streamlit/secrets.toml.example` | Example configuration; contains no real credentials |
| `tests/` | Search, startup, state and rendering safety regression tests |

The directory was renamed from `Providers with Coords2.csv` without changing its
contents. Keep the headers `Providers,Address,Specialty,Latitude,Longitude` when
updating it. The application resolves data and component paths relative to its
source file, rather than assuming a working directory.

## Local setup

Use Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run provider_finder.py
```

On Windows, activate with `.venv\Scripts\activate` instead. The optional Bash
launcher `bash provider_finder_setup.sh` creates the environment and runs the app;
it does not initialize Git, change remotes, or push anything.

Create `.streamlit/secrets.toml` using the example if address lookup or Google
Maps is required. Name/specialty searches and the standard map work without keys.
Production dependencies are pinned to the versions tested for this update.

## Google Maps configuration

The application supports two separate Google API keys:

```toml
# Existing server-side Google Geocoding API key. Leave the current value intact.
API_KEY = "existing-server-geocoding-key"

# Separate browser key, restricted to Maps JavaScript API and the app's website.
GOOGLE_MAPS_BROWSER_KEY = "restricted-browser-key"

# Optional: a Google map ID for advanced markers.
# GOOGLE_MAPS_MAP_ID = "your-map-id"
```

`GOOGLE_GEOCODING_API_KEY` can be used instead of the legacy `API_KEY` name. The
server-side geocoding key is never sent to the map component. Environment variables
with these names are also supported and take precedence over Streamlit secrets.

For Google Maps:

1. Enable **Maps JavaScript API** in the appropriate Google Cloud project and
   confirm its billing setup.
2. Configure a separate browser API key with **Website** restrictions and restrict
   its API access to **Maps JavaScript API**.
3. Allow the exact app origin, currently `https://khcproviders.streamlit.app`.
   The script uses `auth_referrer_policy=origin`, so the referrer restriction must
   match the domain without a path. Add a new app origin if the public URL changes.
   Do not allow all `*.streamlit.app` applications.
4. Add `GOOGLE_MAPS_BROWSER_KEY` in the Streamlit app's **Settings → Secrets**.
   Keep the existing geocoding secret. Do not commit either key to GitHub.
5. Save and test the deployed app. The map header will say **Google Maps** when
   Google's map is active. Otherwise, the **Standard map** remains available.

A browser key is necessarily visible to the browser; website and API restrictions
protect its use. Do not reuse the unrestricted server-side geocoding key. A Google
map ID is optional here because the component uses `DEMO_MAP_ID` when one is not
configured. If Google cannot load or rejects a key, the app keeps the provider list
and falls back to the standard map, with a short status message.

The standard map uses Leaflet 1.9.4 and OpenStreetMap raster tiles so it also works
without WebGL or hardware graphics acceleration. It retains visible attribution
and normal browser caching, and loads only the map tiles being viewed. See the
[OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/)
before expanding this app to substantial traffic.

Google map loads can incur usage charges; geocoding has separate usage/billing.
The application does not enable billing or provision Google Cloud resources.
Google Maps external links require no API key.

Official documentation:

- [Maps JavaScript API setup](https://developers.google.com/maps/documentation/javascript/get-api-key)
- [Google API security guidance](https://developers.google.com/maps/api-security-best-practices)
- [Maps JavaScript API billing](https://developers.google.com/maps/documentation/javascript/usage-and-billing)
- [Google Maps URLs](https://developers.google.com/maps/documentation/urls/get-started)

## Production deployment

The repository has been renamed from `KHCFirm/KHC` to **Provider-Finder**, and the
Streamlit deployment uses the renamed repository and application entrypoint. The
original public URL is retained so existing bookmarks continue to work.

| Setting | Production value |
| --- | --- |
| Repository | [KHCFirm/Provider-Finder](https://github.com/KHCFirm/Provider-Finder) |
| Branch | `main` |
| Main file | `provider_finder.py` |
| Python | `3.12` |
| Public URL | [khcproviders.streamlit.app](https://khcproviders.streamlit.app/) |

`TEST.py` remains as a small legacy compatibility launcher for older deployments.
The production deployment starts `provider_finder.py` directly. The launcher can
be removed after confirming that no other deployment still uses it.

### Future repository or entrypoint changes

**Do not change a deployed app's GitHub coordinates in isolation.**
Streamlit Community Cloud identifies deployments by repository owner, repository
name, branch and entrypoint. Its documented rename procedure is to delete the
old deployment, rename the GitHub coordinates, then redeploy. An uncoordinated
rename can remove administrative access to the existing app even though GitHub
redirects repository links.

For any future rename, coordinate the following steps while signed in to both
GitHub and Streamlit:

1. Record the app's current secrets, Python version, access settings and custom
   URL. Store secrets securely outside the repository.
2. Prepare the replacement repository, branch and main file coordinates, and
   confirm that the repository and Streamlit deployment can be managed.
3. Follow Streamlit's documented delete/rename/redeploy sequence during a brief
   maintenance window. Make the GitHub coordinate changes between removing the
   old deployment and creating the new deployment.
4. Restore the original secrets and access settings in the new deployment.
   Reuse `khcproviders.streamlit.app` if retaining existing bookmarks. If changing
   the public URL, update the Google browser key's website restriction as well.
5. Verify startup, address lookup, name/specialty filters, list paging, selection,
   map bounds, and Google Maps links before considering migration complete.
6. Update any local Git remotes and deployment documentation.

[Streamlit's official rename instructions](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/rename-your-app)

## Validation

```bash
python -m unittest discover -s tests -v
python -m compileall -q provider_finder.py provider_finder_core.py provider_finder_maps.py TEST.py
```

Tests use mocked geocoding responses and never make billable Google API calls.
The regression suite covers the original deployment launcher, startup without
secrets, filter behavior, distance sorting, invalid coordinates, safe handling of
geocoding errors, and escaping provider text in the fallback map. Validate a real
restricted Google browser key in the deployed app before switching to Google Maps.
