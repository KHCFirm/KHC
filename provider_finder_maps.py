"""Existing map engine, retained while a Google browser key is configured."""

from __future__ import annotations

import html
import math

import pydeck as pdk

from provider_finder_core import valid_coordinates


def standard_map_html(results, origin=None, selected_id=None):
    """Render the exact result set, with safe text and numbered location pins."""
    points = []
    for number, provider in enumerate(results, start=1):
        lat, lng = provider.get("Latitude"), provider.get("Longitude")
        if not valid_coordinates(lat, lng):
            continue
        selected = provider["id"] == selected_id
        distance = provider.get("DistanceMiles")
        points.append({
            "position": [float(lng), float(lat)],
            "label": str(number),
            "name": html.escape(provider.get("Providers", ""), quote=True),
            "address": html.escape(provider.get("Address", ""), quote=True),
            "distance": f"{distance:.1f} mi straight-line" if distance is not None else "",
            "color": [234, 140, 49] if selected else [8, 127, 140],
            "radius": 17 if selected else 13,
            "selected": selected,
        })
    if not points and origin is None:
        return ""

    bounds = [point["position"] for point in points]
    if origin:
        bounds.append([origin["lng"], origin["lat"]])
    selected = next((point for point in points if point["selected"]), None)
    if selected:
        center = selected["position"]
        view = pdk.ViewState(longitude=center[0], latitude=center[1], zoom=12)
    else:
        # A conservative viewport fits the complete result set and search origin.
        lngs, lats = zip(*bounds)
        lat_c = (max(lats) + min(lats)) / 2
        span = max(max(lats) - min(lats), (max(lngs) - min(lngs)) * math.cos(math.radians(lat_c)), 0.025)
        zoom = max(1.0, min(12.0, math.log2(180 / span) - 0.5))
        view = pdk.ViewState(longitude=(max(lngs) + min(lngs)) / 2, latitude=lat_c, zoom=zoom)

    layers = [
        pdk.Layer(
            "ScatterplotLayer", points, get_position="position", get_radius="radius",
            radius_units="pixels", get_fill_color="color", pickable=True,
            stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=2,
        ),
        pdk.Layer(
            "TextLayer", points, get_position="position", get_text="label",
            get_color=[255, 255, 255], get_size=12, get_text_anchor="middle",
            get_alignment_baseline="center", pickable=False, font_weight=700,
        ),
    ]
    if origin:
        layers.append(pdk.Layer(
            "ScatterplotLayer", [{"position": [origin["lng"], origin["lat"]]}],
            get_position="position", get_radius=9, radius_units="pixels",
            get_fill_color=[225, 83, 79], stroked=True,
            get_line_color=[255, 255, 255], line_width_min_pixels=3,
        ))

    deck = pdk.Deck(
        layers=layers, initial_view_state=view, map_provider="carto", map_style="light",
        tooltip={"html": "<b>{label}. {name}</b><br/>{address}<br/>{distance}",
                 "style": {"backgroundColor": "white", "color": "#183047", "fontSize": "13px"}},
    )
    return deck.to_html(as_string=True, notebook_display=False).replace(
        "<title>pydeck</title>", "<title>Provider locations</title>"
    )

