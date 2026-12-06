// Bluewatch map bootstrap + QWebChannel bridge (Leaflet backend).
//
// Leaflet renders raster tiles as plain HTML <img> elements — no WebGL —
// which keeps QtWebEngine happy on every platform. Python connects via
// QWebChannel and streams GeoJSON strings into the overlay layers below.

(function () {
  const diag = window.__bluewatchDiag || function () {};
  let pyBridge = null;
  function log(msg) {
    diag(msg, false);
    if (pyBridge && pyBridge.log) pyBridge.log(String(msg));
  }
  function err(msg) {
    diag(msg, true);
    if (pyBridge && pyBridge.log) pyBridge.log("ERR: " + String(msg));
  }

  if (typeof L === "undefined") {
    err("Leaflet failed to load.");
    return;
  }

  const map = L.map("map", {
    zoomControl: true,
    preferCanvas: false,
  }).setView([53.959, -1.0873], 13); // York; overwritten by viewRequested

  const tileLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "© OpenStreetMap contributors",
  });

  let tileErrors = 0;
  tileLayer.on("tileerror", (ev) => {
    tileErrors += 1;
    if (tileErrors <= 3) {
      err(`Tile load failed (${tileErrors}): ${ev.tile ? ev.tile.src : "?"}`);
    }
  });
  tileLayer.on("tileload", () => {
    if (tileErrors === 0) diag(""); // keep box empty on success
  });
  tileLayer.addTo(map);
  log(`Leaflet ${L.version} ready — map at ${map.getCenter()}`);

  // Overlay layers. Routes get an L.Polyline per feature; markers are circle
  // markers so they scale nicely and stay crisp at any zoom.
  const routesLayer = L.layerGroup().addTo(map);
  const stationsLayer = L.layerGroup().addTo(map);
  const incidentsLayer = L.layerGroup().addTo(map);
  const vehiclesLayer = L.layerGroup().addTo(map);
  const hospitalsLayer = L.layerGroup().addTo(map);

  function parseGeoJson(payload, label) {
    try {
      return typeof payload === "string" ? JSON.parse(payload) : payload;
    } catch (err) {
      console.error("bluewatch:", label, "bad geojson", err);
      return null;
    }
  }

  function rebuildRoutes(payload) {
    routesLayer.clearLayers();
    const gj = parseGeoJson(payload, "routes");
    if (!gj || !gj.features) return;
    for (const feat of gj.features) {
      if (!feat.geometry || feat.geometry.type !== "LineString") continue;
      const latlngs = feat.geometry.coordinates.map(([lon, lat]) => [lat, lon]);
      L.polyline(latlngs, { color: "#2b7bff", weight: 5, opacity: 0.85 })
        .addTo(routesLayer);
    }
  }

  const SERVICE_COLOR = {
    police: "#2c6ef2",
    fire_rescue: "#d9534f",
    ambulance: "#f7c948",
  };

  function rebuildPoints(layer, payload, label, defaultColor) {
    layer.clearLayers();
    const gj = parseGeoJson(payload, label);
    if (!gj || !gj.features) return;
    for (const feat of gj.features) {
      if (!feat.geometry || feat.geometry.type !== "Point") continue;
      const [lon, lat] = feat.geometry.coordinates;
      const color = SERVICE_COLOR[feat.properties?.service] || defaultColor;
      const marker = L.circleMarker([lat, lon], {
        radius: 7,
        color: "#fff",
        weight: 1.5,
        fillColor: color,
        fillOpacity: 0.95,
      }).addTo(layer);
      const title = feat.properties?.name
        || feat.properties?.unit_id
        || feat.properties?.incident_id
        || label;
      marker.bindTooltip(title, { permanent: false, direction: "top" });
    }
  }

  // Hospitals get a square pictogram so they stand out from the round
  // station/vehicle markers.
  function rebuildHospitals(payload) {
    hospitalsLayer.clearLayers();
    const gj = parseGeoJson(payload, "hospitals");
    if (!gj || !gj.features) return;
    for (const feat of gj.features) {
      if (!feat.geometry || feat.geometry.type !== "Point") continue;
      const [lon, lat] = feat.geometry.coordinates;
      const name = feat.properties?.name || feat.properties?.hospital_id || "Hospital";
      const facilities = feat.properties?.facilities || [];
      const html = '<div class="hospital-badge"><span>H</span></div>';
      const icon = L.divIcon({
        className: "hospital-icon",
        html,
        iconSize: [22, 22],
        iconAnchor: [11, 11],
      });
      const marker = L.marker([lat, lon], { icon }).addTo(hospitalsLayer);
      const tip = `${name}<br><small>${facilities.join(" · ")}</small>`;
      marker.bindTooltip(tip, { permanent: false, direction: "top", className: "hospital-tooltip" });
    }
  }

  function connectChannel() {
    if (typeof QWebChannel === "undefined") {
      console.warn("bluewatch: QWebChannel not available (running outside Qt?)");
      return;
    }
    new QWebChannel(qt.webChannelTransport, function (channel) {
      const bridge = channel.objects.bridge;
      if (!bridge) {
        console.error("bluewatch: no bridge object exposed");
        return;
      }
      pyBridge = bridge;
      log("QWebChannel connected.");
      bridge.vehiclesUpdated.connect((t) =>
        rebuildPoints(vehiclesLayer, t, "vehicles", "#4caf50")
      );
      bridge.routesUpdated.connect((t) => rebuildRoutes(t));
      bridge.incidentsUpdated.connect((t) =>
        rebuildPoints(incidentsLayer, t, "incidents", "#e66")
      );
      bridge.stationsUpdated.connect((t) =>
        rebuildPoints(stationsLayer, t, "stations", "#2c6ef2")
      );
      bridge.hospitalsUpdated.connect((t) => rebuildHospitals(t));
      bridge.viewRequested.connect((payload) => {
        try {
          const view = typeof payload === "string" ? JSON.parse(payload) : payload;
          if (view && Number.isFinite(view.longitude) && Number.isFinite(view.latitude)) {
            map.setView([view.latitude, view.longitude], view.zoom ?? map.getZoom());
          }
        } catch (err) {
          console.error("bluewatch: bad view payload", err);
        }
      });
      map.on("click", (ev) => {
        bridge.on_feature_clicked(JSON.stringify({
          latitude: ev.latlng.lat,
          longitude: ev.latlng.lng,
        }));
      });
      bridge.on_map_ready();
    });
  }

  connectChannel();
})();
