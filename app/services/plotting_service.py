import html
import json
import math
from typing import Any

import branca.colormap as cm
import folium
import pandas as pd


def _build_popup_html(row: pd.Series) -> str:
    label = html.escape(str(row.get("label") or "Sample collection"))
    sample_id = row.get("sample_id")
    np_uri = str(row.get("np") or "")
    np_href = html.escape(np_uri, quote=True)

    eco_uri = row.get("ecosystem")
    eco_label = html.escape(str(row.get("ecosystem_label") or "unknown biome"))
    if eco_uri and not pd.isna(eco_uri):
        eco_html = (
            f'<a href="{html.escape(str(eco_uri), quote=True)}" '
            f'target="_blank" rel="noopener">{eco_label}</a>'
        )
    else:
        eco_html = eco_label

    mat_uri = row.get("material")
    mat_label = row.get("material_label")
    if mat_label and not pd.isna(mat_label):
        mat_text = html.escape(str(mat_label))
        if mat_uri and not pd.isna(mat_uri):
            mat_html = (
                f'<a href="{html.escape(str(mat_uri), quote=True)}" '
                f'target="_blank" rel="noopener">{mat_text}</a>'
            )
        else:
            mat_html = mat_text
    else:
        mat_html = "not specified"

    alt_val = row.get("altitude")
    if alt_val is None or pd.isna(alt_val):
        alt_text = "unknown"
    else:
        alt_text = f"{round(float(alt_val))} m"

    date_val = row.get("date")
    if date_val is None or pd.isna(date_val):
        date_text = html.escape(str(row.get("timepoint") or "unknown"))
    else:
        date_text = html.escape(str(date_val)[:10])

    orcid = row.get("creator_orcid")
    orcid_uri = row.get("creator_orcid_uri")
    creator_name = row.get("creator_name")
    if orcid and orcid_uri:
        creator_display = html.escape(
            f"{creator_name} ({orcid})" if creator_name else str(orcid)
        )
        creator_html = (
            f'<a href="{html.escape(str(orcid_uri), quote=True)}" '
            f'target="_blank" rel="noopener">{creator_display}</a>'
        )
    else:
        creator_html = "unknown"

    lines = [
        '<div style="font-family:Inter,system-ui,sans-serif;font-size:13px;line-height:1.45;min-width:220px;">',
        f'<div style="font-weight:700;color:#172d27;margin-bottom:4px;">{label}</div>',
    ]
    if sample_id and not pd.isna(sample_id):
        lines.append(
            f'<div style="margin-bottom:6px;"><span style="display:inline-block;'
            f"padding:1px 7px;border-radius:999px;background:#eaf3ed;color:#174b39;"
            f'font-size:11px;font-weight:700;">ID: {html.escape(str(sample_id))}</span></div>'
        )

    lines.extend(
        [
            f"<div><strong>Biome:</strong> {eco_html}</div>",
            f"<div><strong>Material:</strong> {mat_html}</div>",
            f"<div><strong>Coordinates:</strong> {float(row['lat']):.4f}, {float(row['lng']):.4f} ({alt_text})</div>",
            f"<div><strong>Date:</strong> {date_text}</div>",
            f"<div><strong>Creator:</strong> {creator_html}</div>",
        ]
    )

    related_items: list[str] = []
    intention_np = row.get("resolved_intention_np")
    if intention_np and not pd.isna(intention_np):
        related_items.append(
            f'<a href="/use-cases/entity?uri={html.escape(str(intention_np), quote=True)}" '
            f'target="_top">Sampling intention</a>'
        )

    downstream = row.get("downstream_records")
    if isinstance(downstream, list):
        for rel in downstream[:4]:
            rel_uri = str(rel.get("uri") or "")
            rel_lbl = html.escape(str(rel.get("label") or "Linked record"))
            rel_kind = html.escape(str(rel.get("kind") or "record"))
            if rel_uri:
                related_items.append(
                    f'<a href="/use-cases/entity?uri={html.escape(rel_uri, quote=True)}" '
                    f'target="_top">{rel_kind}: {rel_lbl}</a>'
                )
        if len(downstream) > 4:
            related_items.append(f"+{len(downstream) - 4} more linked records")

    if related_items:
        lines.append(
            '<div style="margin-top:6px;padding-top:6px;border-top:1px solid #e5ebe5;">'
            "<strong>Linked chain:</strong><br>" + "<br>".join(related_items) + "</div>"
        )

    lines.append(
        '<div style="margin-top:8px;padding-top:6px;border-top:1px solid #e5ebe5;'
        'display:flex;gap:10px;flex-wrap:wrap;">'
        f'<a href="{np_href}" target="_blank" rel="noopener" '
        'style="color:#246b50;font-weight:700;">Nanopub &#8599;</a>'
        f'<a href="/use-cases/entity?uri={np_href}" target="_top" '
        'style="color:#174b39;font-weight:600;">Explore record &rarr;</a>'
        "</div></div>"
    )
    return "".join(lines)


def create_sampling_map(data: pd.DataFrame) -> str:
    """Plot SPARQL-filtered sample coordinates onto a clean, de-bloated Leaflet map."""
    if data.empty:
        basemap = folium.Map(location=[20.0, 0.0], zoom_start=2, tiles=None)
        folium.TileLayer(
            tiles="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
            attr="Map data: &copy; OpenStreetMap contributors, SRTM | "
            "Map style: &copy; OpenTopoMap (CC-BY-SA)",
            name="Topographic map",
            max_zoom=17,
        ).add_to(basemap)
        folium.TileLayer("OpenStreetMap", name="Street map", show=False).add_to(basemap)
        folium.LayerControl(collapsed=True).add_to(basemap)
        empty_banner = """
<div style="position:fixed;top:16px;left:50%;transform:translateX(-50%);z-index:1000;
background:#ffffff;border:1px solid #d5e0d7;border-radius:10px;padding:10px 16px;
box-shadow:0 4px 14px rgba(23,45,39,0.12);font-family:Inter,system-ui,sans-serif;
font-size:13px;color:#172d27;font-weight:600;">
  No georeferenced NPs4NPs samples match the active SPARQL filters.
</div>
"""
        basemap.get_root().html.add_child(folium.Element(empty_banner))
        return basemap.get_root().render()

    basemap = folium.Map(
        location=[float(data["lat"].mean()), float(data["lng"].mean())],
        zoom_start=3,
        tiles=None,
    )
    folium.TileLayer(
        tiles="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        attr="Map data: &copy; OpenStreetMap contributors, SRTM | "
        "Map style: &copy; OpenTopoMap (CC-BY-SA)",
        name="Topographic map",
        max_zoom=17,
    ).add_to(basemap)
    folium.TileLayer("OpenStreetMap", name="Street map", show=False).add_to(basemap)
    folium.LayerControl(collapsed=True).add_to(basemap)

    altitudes = (
        data["altitude"].dropna()
        if "altitude" in data.columns
        else pd.Series(dtype=float)
    )
    colormap: cm.LinearColormap | None = None
    if not altitudes.empty:
        vmin = float(math.floor(altitudes.min() / 10.0) * 10)
        vmax = float(math.ceil(altitudes.max() / 10.0) * 10)
        if vmin == vmax:
            vmin -= 10.0
            vmax += 10.0
        colormap = cm.LinearColormap(
            colors=["#2c7bb6", "#66c2a5", "#fdae61", "#d7191c"],
            vmin=vmin,
            vmax=vmax,
            caption="Sampling altitude (m)",
        )
        colormap.add_to(basemap)

    markers_payload: list[dict[str, Any]] = []
    for _, row in data.iterrows():
        alt_val = row.get("altitude")
        if alt_val is None or pd.isna(alt_val) or colormap is None:
            colour = "#246b50"
            alt_text = "unknown altitude"
        else:
            colour = colormap(float(alt_val))
            alt_text = f"{round(float(alt_val))} m"

        eco_label = str(row.get("ecosystem_label") or "unknown biome")
        sample_id = row.get("sample_id")
        tooltip_prefix = (
            f"{sample_id} · " if sample_id and not pd.isna(sample_id) else ""
        )
        has_chain = bool(
            row.get("downstream_records") or row.get("resolved_intention_np")
        )
        markers_payload.append(
            {
                "lat": float(row["lat"]),
                "lng": float(row["lng"]),
                "colour": colour,
                "stroke": "#172d27" if has_chain else "#1f2933",
                "radius": 9 if has_chain else 7,
                "weight": 2 if has_chain else 1,
                "popup": _build_popup_html(row),
                "tooltip": html.escape(f"{tooltip_prefix}{eco_label}, {alt_text}"),
            }
        )

    render_js = f"""
<script>
window.addEventListener("load", function () {{
    var map = {basemap.get_name()};
    var samples = {json.dumps(markers_payload)};
    var group = L.featureGroup();

    for (var i = 0; i < samples.length; i++) {{
        var s = samples[i];
        var marker = L.circleMarker([s.lat, s.lng], {{
            radius: s.radius,
            color: s.stroke,
            weight: s.weight,
            fillColor: s.colour,
            fillOpacity: 0.9
        }});
        marker.bindPopup(s.popup, {{ maxWidth: 340 }});
        marker.bindTooltip(s.tooltip);
        marker.addTo(group);
    }}
    group.addTo(map);
    if (samples.length > 0) {{
        map.fitBounds(group.getBounds(), {{ padding: [36, 36], maxZoom: 12 }});
    }}
}});
</script>
"""
    basemap.get_root().html.add_child(folium.Element(render_js))
    return basemap.get_root().render()
