import html
import pandas as pd
import gradio as gr

from typing import Annotated, Dict, List, Tuple, Type
from urllib.parse import urlencode
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio

from capacity_factors import get_solar_capacity_factor, get_wind_capacity_factor

pio.templates.default = "plotly_dark"

from plotly.subplots import make_subplots
from schema import (
    CapacityFactor,
    Location,
    OffshoreWindAssumptions,
    OnshoreWindAssumptions,
    RenewableProjectAssumptions,
    SolarPVAssumptions,
)
from model import calculate_cashflow_for_renewable_project, calculate_lcoe

# Technologies selectable in the UI, mapped to their DESNZ-calibrated
# assumption classes in schema.py.
_TECHNOLOGY_CLASSES: Dict[str, Type[RenewableProjectAssumptions]] = {
    "Solar PV": SolarPVAssumptions,
    "Onshore Wind": OnshoreWindAssumptions,
    "Offshore Wind (Fixed-Bottom)": OffshoreWindAssumptions,
}


def _technology_defaults(technology: str) -> Dict[str, float]:
    """UI component defaults for one technology, from its assumption class."""
    cls = _TECHNOLOGY_CLASSES[technology]
    instance = cls()
    return {
        "capacity_mw": instance.capacity_mw,
        "capacity_factor": instance.capacity_factor,
        "capital_expenditure_per_kw": instance.capital_expenditure_per_kw,
        "o_m_cost_pct_of_capital_cost": instance.o_m_cost_pct_of_capital_cost,
        "variable_om_per_mwh": instance.variable_om_per_mwh,
        "cost_of_debt": instance.cost_of_debt,
        "cost_of_equity": instance.cost_of_equity,
        "tax_rate": instance.tax_rate,
        "project_lifetime_years": instance.project_lifetime_years,
        "loan_tenor_years": instance.loan_tenor_years
        if instance.loan_tenor_years
        else instance.project_lifetime_years,
        "degradation_rate": instance.degradation_rate,
        "dscr": instance.dscr,
    }

# MapLibre basemap fed by OpenFreeMap's free hosted vector tiles (no API key,
# CORS-open) — same basemap as diverse-streets. The dark style replaces the
# previous plotly carto-darkmatter look.
_LOCATION_MAP_DOC = """<!doctype html>
<html>
<head>
<meta charset="utf-8"/>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/maplibre-gl@5/dist/maplibre-gl.css"/>
<script src="https://cdn.jsdelivr.net/npm/maplibre-gl@5/dist/maplibre-gl.js"></script>
<style>
  html, body, #map { margin: 0; padding: 0; width: 100%; height: 100%; }
  #map { background: #101014; font-family: sans-serif; }
  .maplibregl-ctrl-attrib { font-size: 10px; }
</style>
</head>
<body>
<div id="map"></div>
<script>
(function () {
  var START = { lat: 51.5074, lon: -0.1278 };
  var map = null;
  var marker = null;
  // Coordinates of the last map click. The values echo back from the parent
  // (inputs update -> change event -> postMessage); those echoes must move the
  // marker without recentering, so show() recognises them by coordinates.
  var lastPick = null;
  // Resource raster overlays. The active one follows the selected technology
  // (solar -> pvout, onshore/offshore wind -> wind); only one shows at a time.
  // The iframe is about:srcdoc, so it derives the app's origin from the parent
  // URL (document.referrer); the parent may also send a config override.
  var overlays = {
    pvout: { added: false, legendId: 'pvout-legend' },
    wind: { added: false, legendId: 'wind-legend' }
  };
  var activeDataset = 'pvout';
  var resourceVisible = true;
  var baseUrl = null;

  try {
    if (document.referrer) baseUrl = new URL(document.referrer).origin;
  } catch (e) { /* keep null */ }
  if (!baseUrl && window.location.ancestorOrigins && window.location.ancestorOrigins.length) {
    baseUrl = window.location.ancestorOrigins[0];
  }

  function show(loc) {
    if (!map) return;
    if (loc.lat == null || loc.lon == null) {
      if (marker) { marker.remove(); marker = null; }
      lastPick = null;
      return;
    }
    var lngLat = [loc.lon, loc.lat];
    if (!marker) {
      marker = new maplibregl.Marker({ color: '#f97316' }).setLngLat(lngLat).addTo(map);
    } else {
      marker.setLngLat(lngLat);
    }
    var isEcho = lastPick !== null
      && Math.abs(loc.lat - lastPick.lat) < 1e-9
      && Math.abs(loc.lon - lastPick.lon) < 1e-9;
    if (!isEcho) {
      map.jumpTo({ center: lngLat, zoom: 10 });
    }
  }

  function addOverlayLayer(key) {
    var state = overlays[key];
    if (state.added || !map || !baseUrl || !map.isStyleLoaded()) return;
    map.addSource(key + '-resource', {
      type: 'raster',
      tiles: [baseUrl + '/resource/' + key + '/{z}/{x}/{y}.png'],
      tileSize: 256,
      minzoom: 2,
      maxzoom: 12,
      attribution: key === 'pvout'
        ? 'Solar resource: <a href="https://globalsolaratlas.info">Global Solar Atlas</a> (World Bank/Solargis)'
        : 'Wind resource: <a href="https://globalwindatlas.info">Global Wind Atlas 3.0</a> (DTU/World Bank), IEC Class II at 100 m'
    });
    // Insert below the first symbol layer so basemap labels stay on top
    var beforeId = null;
    var layers = map.getStyle().layers || [];
    for (var i = 0; i < layers.length; i++) {
      if (layers[i].type === 'symbol') { beforeId = layers[i].id; break; }
    }
    map.addLayer({ id: key + '-resource-layer', type: 'raster', source: key + '-resource', paint: {} }, beforeId);
    state.added = true;
    applyOverlayVisibility(key);
  }

  function addAllOverlays() {
    addOverlayLayer('pvout');
    addOverlayLayer('wind');
  }

  function applyOverlayVisibility(key) {
    var state = overlays[key];
    if (!state.added) return;
    var isVisible = key === activeDataset && resourceVisible;
    map.setLayoutProperty(key + '-resource-layer', 'visibility', isVisible ? 'visible' : 'none');
    var legend = document.getElementById(state.legendId);
    if (legend) legend.style.display = isVisible ? 'block' : 'none';
  }

  function setResourceVisible(visible) {
    resourceVisible = visible;
    applyOverlayVisibility(activeDataset);
  }

  function setActiveTechnology(technology) {
    var key = technology === 'Solar PV' ? 'pvout' : 'wind';
    if (key !== activeDataset) {
      var previous = activeDataset;
      activeDataset = key;  // update first: visibility is computed against it
      applyOverlayVisibility(previous);
      addOverlayLayer(key);
    }
    applyOverlayVisibility(activeDataset);
  }

  // White labels with a dark halo read cleanly over both the dark basemap
  // and the coloured PVOUT overlay.
  function improveLabelContrast() {
    var layers = map.getStyle().layers || [];
    for (var i = 0; i < layers.length; i++) {
      var layer = layers[i];
      if (layer.type !== 'symbol' || !layer.layout || !layer.layout['text-field']) continue;
      map.setPaintProperty(layer.id, 'text-color', '#ffffff');
      map.setPaintProperty(layer.id, 'text-halo-color', 'rgba(16, 16, 20, 0.9)');
      map.setPaintProperty(layer.id, 'text-halo-width', 1.6);
      map.setPaintProperty(layer.id, 'text-halo-blur', 0.5);
    }
  }

  window.addEventListener('message', function (e) {
    var d = e.data || {};
    if (d.type === 'lcoe-location') show(d);
    else if (d.type === 'lcoe-map-config') {
      baseUrl = d.baseUrl;
      addAllOverlays();
    } else if (d.type === 'lcoe-overlay-toggle') {
      setResourceVisible(!!d.visible);
    } else if (d.type === 'lcoe-set-technology') {
      setActiveTechnology(d.technology);
    }
  });

  map = new maplibregl.Map({
    container: 'map',
    style: 'https://tiles.openfreemap.org/styles/dark',
    center: [START.lon, START.lat],
    zoom: 10,
    scrollZoom: false
  });
  window.map = map;  // exposed for debugging/tests
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }));
  // User-driven navigation re-enables recentring on the next typed change.
  map.on('dragstart', function () { lastPick = null; });
  map.on('zoomstart', function () { lastPick = null; });
  map.on('click', function (e) {
    lastPick = { lat: +e.lngLat.lat.toFixed(6), lon: +e.lngLat.lng.toFixed(6) };
    show(lastPick);
    window.parent.postMessage(
      { type: 'lcoe-location-pick', lat: lastPick.lat, lon: lastPick.lon }, '*');
  });
  map.on('load', function () { show(START); addAllOverlays(); improveLabelContrast(); });
  map.on('sourcedata', function () { addAllOverlays(); });
  // Exposed for debugging/tests
  window.__overlays = {
    overlays: overlays,
    get activeDataset() { return activeDataset; },
    setActiveTechnology: setActiveTechnology,
    applyOverlayVisibility: applyOverlayVisibility
  };
})();
</script>
<div id="pvout-legend" style="position:fixed;left:8px;bottom:34px;z-index:5;background:rgba(10,10,14,0.92);border-radius:6px;padding:6px 9px;font:11px sans-serif;color:#ffffff;pointer-events:none;text-shadow:0 1px 2px rgba(0,0,0,0.8);">
  <div style="margin-bottom:3px;">PVOUT (kWh/kWp/day)</div>
  <div style="width:110px;height:8px;border-radius:2px;background:linear-gradient(to right,#1482a5,#1ebe96,#a0dc3c,#f5d73c,#f08228,#dc2d2d);"></div>
  <div style="display:flex;justify-content:space-between;width:110px;margin-top:2px;"><span>2</span><span>4.5</span><span>7</span></div>
</div>
<div id="wind-legend" style="position:fixed;left:8px;bottom:34px;display:none;z-index:5;background:rgba(10,10,14,0.92);border-radius:6px;padding:6px 9px;font:11px sans-serif;color:#ffffff;pointer-events:none;text-shadow:0 1px 2px rgba(0,0,0,0.8);">
  <div style="margin-bottom:3px;">Wind CF (IEC II, 100 m)</div>
  <div style="width:110px;height:8px;border-radius:2px;background:linear-gradient(to right,#2846b4,#1e96c8,#3cc878,#ebdc3c,#f08228,#dc2d2d);"></div>
  <div style="display:flex;justify-content:space-between;width:110px;margin-top:2px;"><span>0.1</span><span>0.4</span><span>0.7</span></div>
</div>
</body>
</html>"""


def _location_map_iframe() -> str:
    """Self-contained MapLibre location map; scripts inside srcdoc always run."""
    doc = html.escape(_LOCATION_MAP_DOC, quote=True)
    return (
        '<iframe class="lcoe-location-map" srcdoc="' + doc + '" '
        'style="width:100%;height:400px;border:0;border-radius:8px;" '
        'title="Project location" loading="lazy"></iframe>'
    )


# Runs in the browser on Gradio events; forwards lat/lon into the map iframe,
# configures the tile endpoint base URL (the iframe is about:srcdoc so it
# cannot compute one itself), and listens for map clicks posted back so they
# update the number inputs.
_LOCATION_MAP_JS = """
(latitude, longitude, address) => {
  if (!window.__lcoeMapBridge) {
    window.__lcoeMapBridge = true;
    window.addEventListener('message', (e) => {
      const d = e.data || {};
      if (d.type !== 'lcoe-location-pick') return;
      const setNumber = (id, v) => {
        const el = document.querySelector('#' + id + ' input[type=number]');
        if (!el) return;
        el.value = v;
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
      };
      setNumber('latitude', d.lat);
      setNumber('longitude', d.lon);
    });
  }
  const frame = document.querySelector('iframe.lcoe-location-map');
  if (frame && frame.contentWindow) {
    frame.contentWindow.postMessage(
      { type: 'lcoe-map-config', baseUrl: window.location.origin }, '*');
    frame.contentWindow.postMessage(
      { type: 'lcoe-location', lat: latitude, lon: longitude }, '*');
  }
}
"""

_RESOURCE_TOGGLE_JS = """
(visible) => {
  const frame = document.querySelector('iframe.lcoe-location-map');
  if (frame && frame.contentWindow) {
    frame.contentWindow.postMessage(
      { type: 'lcoe-overlay-toggle', visible: !!visible }, '*');
  }
}
"""

_TECHNOLOGY_OVERLAY_JS = """
(technology) => {
  const frame = document.querySelector('iframe.lcoe-location-map');
  if (frame && frame.contentWindow) {
    frame.contentWindow.postMessage(
      { type: 'lcoe-set-technology', technology: technology }, '*');
  }
}
"""


def plot_cashflow(cashflow_model: pd.DataFrame) -> gr.Plot:
    return (
        px.bar(
            cashflow_model.assign(
                **{
                    "Debt Outstanding EoP": lambda x: x["Debt_Outstanding_EoP_mn"]
                    * 1000
                }
            ),
            x="Period",
            y="Debt Outstanding EoP",
        )
        .add_trace(
            go.Scatter(
                x=cashflow_model["Period"],
                y=cashflow_model["EBITDA_mn"] * 1000,
                name="EBITDA",
            ),
        )
        .update_layout(
            xaxis_title="Year",
            # Legend at top of chart
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                # xanchor="right",
            ),
            margin=dict(l=50, r=50, t=100, b=50),
        )
    )


def plot_revenues_costs(cashflow_model: pd.DataFrame) -> gr.Plot:
    # Convert the model to a pandas dataframe
    df = cashflow_model
    # Negate the Total_Operating_Costs_mn values
    df["Total Operating Costs"] = -df["Total_Operating_Costs_mn"] * 1000
    df["Total Revenues"] = df["Total_Revenues_mn"] * 1000
    df["Target Debt Service"] = df["Target_Debt_Service_mn"] * 1000
    # Round the values to 4 decimal places
    df["DSCR"] = df["DSCR"].round(4)

    # Create a new dataframe with the required columns
    plot_df = df[
        [
            "Period",
            "Total Revenues",
            "Total Operating Costs",
            "Target Debt Service",
        ]
    ]

    # Melt the dataframe to have a long format suitable for plotly express
    plot_df = plot_df.melt(
        id_vars="Period",
        value_vars=[
            "Total Revenues",
            "Total Operating Costs",
            "Target Debt Service",
        ],
        var_name="Type",
        value_name="Amount",
    )

    # Create a subplots figure to handle multiple axes
    subfig = make_subplots(specs=[[{"secondary_y": True}]])

    # Plot the bar chart
    fig = px.bar(
        plot_df,
        x="Period",
        y="Amount",
        color="Type",
        barmode="overlay",
        title="Total Revenues and Total Operating Costs",
    )
    subfig.add_trace(fig.data[0], secondary_y=False)
    subfig.add_trace(fig.data[1], secondary_y=False)
    subfig.add_trace(fig.data[2], secondary_y=False)
    # Add line trace for EBITDA
    subfig.add_trace(
        go.Scatter(
            x=df["Period"],
            y=df["EBITDA_mn"] * 1000,
            mode="lines+markers",
            name="EBITDA",
            line=dict(color="green"),
        )
    )
    # Add line trace for post-tax net-equity cashflow
    subfig.add_trace(
        go.Scatter(
            x=df["Period"],
            y=df["Post_Tax_Net_Equity_Cashflow_mn"] * 1000,
            mode="lines+markers",
            name="Post-Tax Net Equity Cashflow",
            line=dict(color="red"),
        )
    )

    # Add the DSCR line
    subfig.add_trace(
        go.Scatter(
            x=df["Period"],
            y=df["DSCR"],
            mode="lines+markers",
            name="DSCR",
            line=dict(color="purple"),
        ),
        secondary_y=True,
    )

    subfig.update_layout(
        # Legend at top of chart
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            # xanchor="right",
        ),
        margin=dict(l=50, r=50, t=130, b=50),
        barmode="overlay",
        title="Total Revenues, Total Operating Costs, and DSCR",
        xaxis_title="Year",
        yaxis_title="Amount",
        yaxis2_title="DSCR",
    )
    return subfig


def trigger_lcoe(
    technology,
    capacity_mw,
    capacity_factor,
    capital_expenditure_per_kw,
    o_m_cost_pct_of_capital_cost,
    variable_om_per_mwh,
    debt_pct_of_capital_cost,
    cost_of_debt,
    cost_of_equity,
    tax_rate,
    project_lifetime_years,
    loan_tenor_years,
    degradation_rate,
    dscr,
    financing_mode,
    request: gr.Request,
) -> Tuple[
    Dict, gr.Plot, gr.Plot, gr.Slider, gr.Number, gr.Slider, gr.Matrix, gr.Markdown
]:
    try:
        # Convert inputs to the selected technology's assumptions model
        assumptions = _TECHNOLOGY_CLASSES[technology](
            capacity_mw=capacity_mw,
            capacity_factor=capacity_factor,
            capital_expenditure_per_kw=capital_expenditure_per_kw,
            o_m_cost_pct_of_capital_cost=o_m_cost_pct_of_capital_cost,
            variable_om_per_mwh=variable_om_per_mwh,
            debt_pct_of_capital_cost=(
                debt_pct_of_capital_cost
                if financing_mode == "Manual Debt/Equity Split"
                else None
            ),
            cost_of_debt=cost_of_debt,
            cost_of_equity=cost_of_equity,
            tax_rate=tax_rate,
            project_lifetime_years=project_lifetime_years,
            loan_tenor_years=loan_tenor_years,
            degradation_rate=degradation_rate,
            dscr=dscr,
            targetting_dscr=(financing_mode == "Target DSCR"),
        )

        # Calculate the LCOE for the project
        lcoe = calculate_lcoe(assumptions)
        cashflow_model, post_tax_equity_irr, breakeven_tariff, adjusted_assumptions = (
            calculate_cashflow_for_renewable_project(
                assumptions, lcoe, return_model=True
            )
        )
        cashflow_model = cashflow_model.to_pandas()
        styled_model = cashflow_model.T
        styled_model.columns = styled_model.loc["Period"].astype(int).astype(str)
        styled_model = (
            styled_model.drop(["Period"]).map(lambda x: f"{x:,.5g}").reset_index()
        )
        # The FastAPI layer only exposes a solar endpoint so far.
        api_call = (
            f"{request.request.url.scheme}://{request.request.url.netloc}"
            f"/solarpv/lcoe?{urlencode(assumptions.model_dump())}"
            if technology == "Solar PV"
            else ""
        )
        return (
            {
                "lcoe": lcoe,
                "post_tax_equity_irr": post_tax_equity_irr,
                "debt_service_coverage_ratio": adjusted_assumptions.dscr,
                "debt_pct_of_capital_cost": adjusted_assumptions.debt_pct_of_capital_cost,
                "equity_pct_of_capital_cost": adjusted_assumptions.equity_pct_of_capital_cost,
                "api_call": api_call,
            },
            plot_cashflow(cashflow_model),
            plot_revenues_costs(cashflow_model),
            adjusted_assumptions.debt_pct_of_capital_cost,
            adjusted_assumptions.equity_pct_of_capital_cost,
            adjusted_assumptions.dscr,
            styled_model,
            gr.Markdown(f"## LCOE: {lcoe:,.2f}"),
        )

    except Exception as e:
        return str(e)


def update_equity_from_debt(debt_pct):
    return gr.update(value=1 - debt_pct)


def get_params(request: gr.Request) -> Dict:
    technology_name = request.query_params.get("technology_name") or "Solar PV"
    assumptions_cls = _TECHNOLOGY_CLASSES.get(technology_name, SolarPVAssumptions)
    params = assumptions_cls.model_validate(dict(request.query_params))
    location_params = dict(
        longitude=request.query_params.get("longitude"),
        latitude=request.query_params.get("latitude"),
        address=request.query_params.get("address"),
    )
    for key in location_params:
        if location_params[key] == "None":
            location_params[key] = None
        if location_params[key] is not None and key in ["latitude", "longitude"]:
            location_params[key] = float(location_params[key])

    return {
        technology: params.technology_name,
        capacity_mw: params.capacity_mw,
        capacity_factor: params.capacity_factor,
        capital_expenditure_per_kw: params.capital_expenditure_per_kw,
        o_m_cost_pct_of_capital_cost: params.o_m_cost_pct_of_capital_cost,
        variable_om_per_mwh: params.variable_om_per_mwh,
        cost_of_debt: params.cost_of_debt,
        cost_of_equity: params.cost_of_equity,
        tax_rate: params.tax_rate,
        project_lifetime_years: params.project_lifetime_years,
        loan_tenor_years: (
            params.loan_tenor_years
            if params.loan_tenor_years
            else params.project_lifetime_years
        ),
        degradation_rate: params.degradation_rate,
        debt_pct_of_capital_cost: params.debt_pct_of_capital_cost,
        dscr: params.dscr,
        financing_mode: (
            "Target DSCR" if params.targetting_dscr else "Manual Debt/Equity Split"
        ),
        latitude: (
            location_params["latitude"]
            if location_params["latitude"] is not None
            else 51.5074
        ),
        longitude: (
            location_params["longitude"]
            if location_params["longitude"] is not None
            else -0.1278
        ),
        address: location_params["address"],
    }


def get_share_url(
    technology,
    capacity_mw,
    capacity_factor,
    capital_expenditure_per_kw,
    o_m_cost_pct_of_capital_cost,
    variable_om_per_mwh,
    debt_pct_of_capital_cost,
    cost_of_debt,
    cost_of_equity,
    tax_rate,
    project_lifetime_years,
    loan_tenor_years,
    degradation_rate,
    dscr,
    financing_mode,
    latitude,
    longitude,
    address,
    request: gr.Request,
):
    params = {
        "technology_name": technology,
        "capacity_mw": capacity_mw,
        "capacity_factor": capacity_factor,
        "capital_expenditure_per_kw": capital_expenditure_per_kw,
        "o_m_cost_pct_of_capital_cost": o_m_cost_pct_of_capital_cost,
        "variable_om_per_mwh": variable_om_per_mwh,
        "debt_pct_of_capital_cost": debt_pct_of_capital_cost,
        "cost_of_debt": cost_of_debt,
        "cost_of_equity": cost_of_equity,
        "tax_rate": tax_rate,
        "project_lifetime_years": project_lifetime_years,
        "loan_tenor_years": loan_tenor_years,
        "degradation_rate": degradation_rate,
        "dscr": dscr,
        "targetting_dscr": financing_mode == "Target DSCR",
        "latitude": latitude if latitude != 51.5074 else None,
        "longitude": longitude if longitude != -0.1278 else None,
        "address": address if address else None,
    }
    base_url = "?"
    return gr.Button(link=base_url + urlencode(params))


with gr.Blocks(theme="citrus", title="Renewable LCOE API") as interface:
    results_state = gr.State()
    # False until the initial URL parameter load has been fully applied, so the
    # technology-defaults handler cannot clobber shared-URL values on load.
    app_loaded_state = gr.State(False)
    with gr.Row():
        with gr.Column(scale=8):
            gr.Markdown("# Renewable Project Cashflow Model [API](/docs)")
            lcoe_result = gr.Markdown("## LCOE: 0.00")
        with gr.Column(scale=1):
            submit_btn = gr.Button("Calculate", variant="primary")
        with gr.Column(scale=1):
            share_url = gr.Button(
                icon="share.svg",
                value="Share assumptions",
                variant="secondary",
            )
    with gr.Row():
        technology = gr.Radio(
            choices=list(_TECHNOLOGY_CLASSES.keys()),
            value="Solar PV",
            label="Technology",
        )
    with gr.Row():
        with gr.Column():
            with gr.Row():
                with gr.Column():
                    latitude = gr.Number(
                        value=51.5074,
                        label="Latitude",
                        minimum=-90,
                        maximum=90,
                        step=0.1,
                        elem_id="latitude",
                    )
                    longitude = gr.Number(
                        value=-0.1278,
                        label="Longitude",
                        minimum=-180,
                        maximum=180,
                        step=0.1,
                        elem_id="longitude",
                    )
                    address = gr.Text(
                        label="Location", placeholder="London, UK", interactive=True
                    )
                    estimate_capacity_factor = gr.Button("Estimate capacity factor")
                with gr.Column():
                    resource_layer_visible = gr.Checkbox(
                        value=True, label="Show resource layer"
                    )
                    location_map = gr.HTML(value=_location_map_iframe(), show_label=False)
            with gr.Row():
                capacity_mw = gr.Slider(
                    value=30,
                    minimum=0,
                    maximum=1000,
                    step=10,
                    label="Capacity (MW)",
                )
                capacity_factor = gr.Slider(
                    value=0.1,
                    label="Capacity factor (%)",
                    minimum=0,
                    maximum=0.9,
                    step=0.01,
                )
                degradation_rate = gr.Slider(
                    value=0.005,
                    label="Degradation Rate (%)",
                    minimum=0,
                    maximum=0.05,
                    step=0.001,
                )
            with gr.Row():
                project_lifetime_years = gr.Slider(
                    value=25,
                    label="Project Lifetime (years)",
                    minimum=5,
                    maximum=50,
                    step=1,
                )
                loan_tenor_years = gr.Slider(
                    value=25,
                    label="Loan Tenor (years)",
                    minimum=5,
                    maximum=50,
                    step=1,
                )
            with gr.Row():
                capital_expenditure_per_kw = gr.Slider(
                    value=670,
                    label="Capital expenditure ($/kW)",
                    minimum=1e2,
                    maximum=5e3,
                    step=10,
                )
                o_m_cost_pct_of_capital_cost = gr.Slider(
                    value=0.02,
                    label="O&M as % of total cost (%)",
                    minimum=0,
                    maximum=0.5,
                    step=0.001,
                )
                variable_om_per_mwh = gr.Number(
                    value=0.0,
                    label="Variable O&M ($/MWh)",
                    minimum=0,
                    precision=2,
                )
            with gr.Row():
                cost_of_debt = gr.Slider(
                    value=0.05,
                    label="Cost of Debt (%)",
                    minimum=0,
                    maximum=0.5,
                    step=0.0025,
                )
                cost_of_equity = gr.Slider(
                    value=0.10,
                    label="Cost of Equity (%)",
                    minimum=0,
                    maximum=0.5,
                    step=0.0025,
                )
                tax_rate = gr.Slider(
                    value=0.3,
                    label="Corporate Tax Rate (%)",
                    minimum=0,
                    maximum=0.5,
                    step=0.01,
                )
            with gr.Row():
                with gr.Row():
                    debt_pct_of_capital_cost = gr.Slider(
                        label="Debt Percentage (%)",
                        value=0.8,
                        minimum=0,
                        maximum=1,
                        step=0.01,
                        visible=True,
                        interactive=False,
                    )
                    equity_pct_of_capital_cost = gr.Number(
                        label="Equity Percentage (%)",
                        visible=True,
                        interactive=False,
                        precision=2,
                    )
                    dscr = gr.Slider(
                        value=1.3,
                        label="Debt Service Coverage Ratio",
                        minimum=1,
                        maximum=2,
                        step=0.05,
                    )
                with gr.Row():
                    financing_mode = gr.Radio(
                        choices=["Target DSCR", "Manual Debt/Equity Split"],
                        value="Target DSCR",
                        show_label=False,
                        visible=True,
                    )

        with gr.Column():
            json_output = gr.JSON()
            with gr.Tab("Revenues and Costs"):
                revenue_cost_chart = gr.Plot()
            with gr.Tab("Debt cashflow"):
                cashflow_bar_chart = gr.Plot()
    with gr.Row():
        model_output = gr.Matrix(headers=None, max_height=800)
    with gr.Row():
        with gr.Column(scale=1):
            gr.Button(
                link="https://github.com/dldx/renewables-lcoe-api",
                value="Source Code",
                variant="secondary",
                size="sm",
            )

    # Set up event handlers for all inputs
    input_components = [
        technology,
        capacity_mw,
        capacity_factor,
        capital_expenditure_per_kw,
        o_m_cost_pct_of_capital_cost,
        variable_om_per_mwh,
        debt_pct_of_capital_cost,
        cost_of_debt,
        cost_of_equity,
        tax_rate,
        project_lifetime_years,
        loan_tenor_years,
        degradation_rate,
        dscr,
        financing_mode,
    ]

    # Trigger calculation with submit button
    gr.on(
        triggers=[submit_btn.click, capacity_factor.change, technology.change],
        fn=trigger_lcoe,
        inputs=input_components,
        outputs=[
            json_output,
            cashflow_bar_chart,
            revenue_cost_chart,
            debt_pct_of_capital_cost,
            equity_pct_of_capital_cost,
            dscr,
            model_output,
            lcoe_result,
        ],
        trigger_mode="always_last",
    )

    # Apply defaults only when the user picks a technology. The radio's
    # programmatic update during the URL load also fires selection events, so
    # the handler is a no-op until the load has completed (app_loaded_state).
    _TECH_DEFAULT_OUTPUTS = [
        capacity_mw,
        capacity_factor,
        capital_expenditure_per_kw,
        o_m_cost_pct_of_capital_cost,
        variable_om_per_mwh,
        cost_of_debt,
        cost_of_equity,
        tax_rate,
        project_lifetime_years,
        loan_tenor_years,
        degradation_rate,
        dscr,
        estimate_capacity_factor,
    ]

    def update_technology_defaults(technology, app_loaded, latitude, longitude, address):
        if not app_loaded:
            return {c: gr.update() for c in _TECH_DEFAULT_OUTPUTS}
        defaults = _technology_defaults(technology)
        # Prefer the location's estimated capacity factor from the resource
        # rasters over the class default; fall back to the default when there
        # is no location or no resource data (e.g. the atlas's offshore gaps).
        estimated_cf = defaults["capacity_factor"]
        if latitude is not None and longitude is not None:
            try:
                if technology == "Solar PV":
                    estimated_cf = get_solar_capacity_factor(longitude, latitude)
                elif technology in ("Onshore Wind", "Offshore Wind (Fixed-Bottom)"):
                    estimated_cf = get_wind_capacity_factor(longitude, latitude)
            except ValueError:
                pass
        updates = {
            capacity_mw: gr.update(value=defaults["capacity_mw"]),
            capacity_factor: gr.update(value=estimated_cf),
            capital_expenditure_per_kw: gr.update(
                value=defaults["capital_expenditure_per_kw"]
            ),
            o_m_cost_pct_of_capital_cost: gr.update(
                value=defaults["o_m_cost_pct_of_capital_cost"]
            ),
            variable_om_per_mwh: gr.update(value=defaults["variable_om_per_mwh"]),
            cost_of_debt: gr.update(value=defaults["cost_of_debt"]),
            cost_of_equity: gr.update(value=defaults["cost_of_equity"]),
            tax_rate: gr.update(value=defaults["tax_rate"]),
            project_lifetime_years: gr.update(
                value=defaults["project_lifetime_years"]
            ),
            loan_tenor_years: gr.update(value=defaults["loan_tenor_years"]),
            degradation_rate: gr.update(value=defaults["degradation_rate"]),
            dscr: gr.update(value=defaults["dscr"]),
            # All three technologies can estimate CF from the resource rasters
            estimate_capacity_factor: gr.update(visible=True),
        }
        return updates

    technology.select(
        update_technology_defaults,
        [technology, app_loaded_state, latitude, longitude, address],
        _TECH_DEFAULT_OUTPUTS,
        trigger_mode="always_last",
    )

    def get_capacity_factor_from_location(
        latitude, longitude, address, technology, capacity_factor
    ) -> Tuple[float, float, float, str]:
        """Estimate the capacity factor at the location from the resource rasters."""
        if latitude is None and longitude is None and not address:
            # Nothing to estimate from (e.g. a plain load before a location is set)
            return (capacity_factor, latitude, longitude, address)
        pv_location = Location(latitude=latitude, longitude=longitude, address=address)
        lon, lat = pv_location.longitude, pv_location.latitude
        if technology == "Solar PV":
            cf = get_solar_capacity_factor(lon, lat)
        elif technology in ("Onshore Wind", "Offshore Wind (Fixed-Bottom)"):
            cf = get_wind_capacity_factor(lon, lat)
        else:
            return (capacity_factor, latitude, longitude, address)
        return (
            cf,
            pv_location.latitude,
            pv_location.longitude,
            pv_location.address,
        )

    gr.on(
        [estimate_capacity_factor.click],
        fn=get_capacity_factor_from_location,
        inputs=[latitude, longitude, address, technology, capacity_factor],
        outputs=[capacity_factor, latitude, longitude, address],
    )

    json_output.change(
        fn=get_share_url,
        inputs=input_components
        + [
            latitude,
            longitude,
            address,
        ],
        outputs=share_url,
        trigger_mode="always_last",
    )

    # Load URL parameters into assumptions and then trigger the process_inputs function
    interface.load(
        get_params,
        None,
        input_components
        + [
            latitude,
            longitude,
            address,
        ],
        trigger_mode="always_last",
    ).then(
        # Estimate the solar capacity factor for the loaded location (no-op for
        # wind), then recalculate with it
        get_capacity_factor_from_location,
        inputs=[latitude, longitude, address, technology, capacity_factor],
        outputs=[capacity_factor, latitude, longitude, address],
    ).then(
        trigger_lcoe,
        inputs=input_components,
        outputs=[
            json_output,
            cashflow_bar_chart,
            revenue_cost_chart,
            debt_pct_of_capital_cost,
            equity_pct_of_capital_cost,
            dscr,
            model_output,
            lcoe_result,
        ],
    ).then(
        lambda: True,
        None,
        app_loaded_state,
    )

    def toggle_financing_inputs(choice):
        if choice == "Target DSCR":
            return {
                dscr: gr.update(interactive=True),
                debt_pct_of_capital_cost: gr.update(interactive=False),
            }
        else:
            return {
                dscr: gr.update(interactive=False),
                debt_pct_of_capital_cost: gr.update(interactive=True),
            }

    financing_mode.change(
        fn=toggle_financing_inputs,
        inputs=[financing_mode],
        outputs=[dscr, debt_pct_of_capital_cost, equity_pct_of_capital_cost],
    )

    # Add debt percentage change listener
    debt_pct_of_capital_cost.change(
        fn=update_equity_from_debt,
        inputs=[debt_pct_of_capital_cost],
        outputs=[equity_pct_of_capital_cost],
        trigger_mode="always_last",
    )

    # Client-side only: forward lat/lon changes into the MapLibre iframe
    gr.on(
        [latitude.change, longitude.change, interface.load],
        fn=None,
        js=_LOCATION_MAP_JS,
        inputs=[latitude, longitude, address],
        outputs=[],
    )

    # Client-side only: toggle the active resource overlay in the map iframe
    resource_layer_visible.change(
        fn=None,
        js=_RESOURCE_TOGGLE_JS,
        inputs=[resource_layer_visible],
        outputs=[],
    )
    # Client-side only: the resource layer follows the selected technology
    # (.change also fires on the programmatic update from a shared URL, which
    # is what we want so the loaded technology shows its own layer)
    technology.change(
        fn=None,
        js=_TECHNOLOGY_OVERLAY_JS,
        inputs=[technology],
        outputs=[],
    )

    gr.on(
        [address.input],
        fn=lambda: (None, None),
        inputs=[],
        outputs=[latitude, longitude],
    )

    # If user changes the project lifetime, set the maximum loan tenor to the project lifetime
    def update_loan_tenor(project_lifetime_years, loan_tenor_years):
        if project_lifetime_years < loan_tenor_years:
            return gr.Slider(
                value=project_lifetime_years, maximum=project_lifetime_years
            )
        return gr.Slider(maximum=project_lifetime_years)

    project_lifetime_years.change(
        fn=update_loan_tenor,
        inputs=[project_lifetime_years, loan_tenor_years],
        outputs=[loan_tenor_years],
    )
