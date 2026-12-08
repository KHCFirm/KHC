"""A raster map fallback that works without WebGL or a browser API key.

Leaflet assets are pinned to 1.9.4 with the official release integrity hashes:
https://leafletjs.com/examples-v1/quick-start/
Tiles use normal browser caching and visible attribution, with no prefetch:
https://operations.osmfoundation.org/policies/tiles/
"""

from __future__ import annotations

import json
import math

from provider_finder_core import valid_coordinates


def standard_map_html(results, origin=None, selected_id=None):
    """Render the exact result set using safe JSON and DOM-created popup text."""
    points = []
    for number, provider in enumerate(results, start=1):
        lat, lng = provider.get("Latitude"), provider.get("Longitude")
        if not valid_coordinates(lat, lng):
            continue
        distance = provider.get("DistanceMiles")
        distance_label = ""
        if isinstance(distance, (int, float)) and math.isfinite(distance):
            distance_label = f"{distance:.1f} mi straight-line"
        points.append({
            "lat": float(lat), "lng": float(lng), "number": number,
            "name": str(provider.get("Providers") or "Unnamed provider"),
            "address": str(provider.get("Address") or ""),
            "distance": distance_label,
            "selected": provider.get("id") == selected_id,
        })
    safe_origin = None
    if origin and valid_coordinates(origin.get("lat"), origin.get("lng")):
        safe_origin = {"lat": float(origin["lat"]), "lng": float(origin["lng"])}
    if not points and safe_origin is None:
        return ""
    # Escape HTML parser delimiters before embedding JSON in a script element.
    # The browser then recovers the exact original text through JSON.parse;
    # provider strings only reach textContent, never innerHTML.
    data = json.dumps({"points": points, "origin": safe_origin}, ensure_ascii=False, allow_nan=False)
    for character, escaped in (("&", "\\u0026"), ("<", "\\u003c"), (">", "\\u003e"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")):
        data = data.replace(character, escaped)
    return _MAP_TEMPLATE.replace("__PROVIDER_DATA__", data)


_MAP_TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="strict-origin-when-cross-origin">
<title>Provider locations</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css" integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="anonymous">
<style>
html,body,#map { height:100%; width:100%; margin:0; padding:0; }
body { font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; background:#e9eeeb; }
#map { background:#e9eeeb; }
.provider-marker { background:transparent; border:0; }
.provider-pin { width:28px; height:28px; border:2px solid white; border-radius:50%; color:white; background:rgb(8,127,140); display:grid; place-items:center; font-size:12px; font-weight:700; box-shadow:0 2px 6px #17382f55; box-sizing:border-box; }
.provider-pin.selected { background:rgb(234,140,49); box-shadow:0 0 0 4px #ea8c3130,0 2px 6px #17382f55; }
.origin-pin { width:18px; height:18px; border:3px solid white; border-radius:50%; background:#e1534f; box-shadow:0 1px 5px #17382f55; box-sizing:border-box; }
.leaflet-popup-content { color:#183047; font-family:inherit; font-size:13px; line-height:1.5; }
.leaflet-popup-content p { margin:5px 0; }
.leaflet-popup-content a { color:#087f8c; }
.leaflet-control-attribution { font-size:10px; }
#map-status { position:absolute; z-index:1100; top:12px; left:50%; transform:translateX(-50%); padding:9px 12px; max-width:80%; background:white; color:#536478; border:1px solid #dce4e9; border-radius:8px; font-size:12px; box-shadow:0 2px 8px #17382f18; }
#map-status[hidden] { display:none; }
</style>
</head>
<body>
<div id="map" aria-label="Map of provider locations"></div>
<div id="map-status" role="status" hidden></div>
<script type="application/json" id="provider-map-data">__PROVIDER_DATA__</script>
<script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js" integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin="anonymous"></script>
<script>
(() => {
  const status = document.getElementById("map-status");
  function showStatus(message) { status.textContent=message; status.hidden=false; }
  if (!window.L) { showStatus("The map could not load. Use the Google Maps links beside each provider."); return; }
  const data=JSON.parse(document.getElementById("provider-map-data").textContent);
  const map=L.map("map", {zoomControl:true, scrollWheelZoom:false, attributionControl:true});
  let tilesLoaded=0;
  const tiles=L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom:19,
    attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors',
    referrerPolicy:"strict-origin-when-cross-origin"
  });
  tiles.on("tileload", () => { tilesLoaded++; status.hidden=true; });
  tiles.on("tileerror", () => { if(!tilesLoaded) showStatus("Map tiles are temporarily unavailable. Provider pins and Google Maps links remain available."); });
  tiles.addTo(map);
  const bounds=[];
  let selectedMarker=null;
  function text(tag, value) { const element=document.createElement(tag); element.textContent=value; return element; }
  data.points.forEach(point => {
    const pin=text("div",String(point.number)); pin.className="provider-pin"+(point.selected?" selected":"");
    const marker=L.marker([point.lat,point.lng], {
      icon:L.divIcon({className:"provider-marker",html:pin,iconSize:[28,28],iconAnchor:[14,14]}),
      title:`${point.number}. ${point.name}`, zIndexOffset:point.selected?1000:0
    }).addTo(map);
    const popup=document.createElement("div");
    popup.append(text("strong",`${point.number}. ${point.name}`));
    popup.append(text("p",point.address||"Address not listed"));
    if(point.distance) popup.append(text("p",point.distance));
    const directions=text("a","Get directions in Google Maps ↗");
    const url=new URL("https://www.google.com/maps/dir/");
    url.searchParams.set("api","1");
    url.searchParams.set("destination",point.address||`${point.lat},${point.lng}`);
    if(data.origin) url.searchParams.set("origin",`${data.origin.lat},${data.origin.lng}`);
    directions.href=url.toString(); directions.target="_blank"; directions.rel="noopener noreferrer";
    popup.append(directions); marker.bindPopup(popup,{maxWidth:290});
    bounds.push([point.lat,point.lng]);
    if(point.selected) selectedMarker=marker;
  });
  if(data.origin) {
    const originPin=document.createElement("div"); originPin.className="origin-pin";
    L.marker([data.origin.lat,data.origin.lng],{icon:L.divIcon({className:"provider-marker",html:originPin,iconSize:[18,18],iconAnchor:[9,9]}),title:"Search location",zIndexOffset:2000})
      .addTo(map).bindPopup(text("strong","Search location"));
    bounds.push([data.origin.lat,data.origin.lng]);
  }
  function positionMap() {
    map.invalidateSize({pan:false});
    if(selectedMarker) { map.setView(selectedMarker.getLatLng(),12,{animate:false}); }
    else { map.fitBounds(bounds,{padding:[30,30],maxZoom:12,animate:false}); }
  }
  positionMap();
  if(selectedMarker) selectedMarker.openPopup();
  window.addEventListener("resize",positionMap);
  window.addEventListener("message",event => {
    if(event.source===window.parent && event.data?.type==="provider-finder:fit-all") {
      selectedMarker=null;
      map.closePopup();
      positionMap();
    }
  });
})();
</script>
</body>
</html>
'''
