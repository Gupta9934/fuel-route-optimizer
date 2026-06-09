/* =========================================================================
   app.js — frontend controller
   - POST /api/route/ {start, finish}
   - render Leaflet dark map: route polyline + start/finish + fuel-stop markers
   - animate cost/stat counters, render stops list + timings + assumptions
   - wire swap button, example chips, Enter-to-submit, health badge
   ========================================================================= */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const startEl = $("start"),
    finishEl = $("finish");
  const goBtn = $("go"),
    errEl = $("err");
  const loader = $("loader"),
    loaderMsg = $("loader-msg");
  const results = $("results");

  let map = null,
    layer = null,
    tileLayer = null;

  const TILES = {
    dark: "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
    light: "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
  };
  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "light"
      ? "light"
      : "dark";
  }

  // ---- helpers -------------------------------------------------------------
  function showErr(msg) {
    errEl.textContent = msg;
    errEl.classList.add("show");
  }
  function clearErr() {
    errEl.classList.remove("show");
    errEl.textContent = "";
  }

  function setLoading(on, msg) {
    if (on) {
      loaderMsg.textContent = msg || "working…";
      loader.classList.add("show");
      goBtn.disabled = true;
    } else {
      loader.classList.remove("show");
      goBtn.disabled = false;
    }
  }

  function getCookie(name) {
    const m = document.cookie.match("(^|;)\\s*" + name + "\\s*=\\s*([^;]+)");
    return m ? m.pop() : "";
  }

  // smooth count-up for a numeric element
  function animateValue(el, to, opts) {
    opts = opts || {};
    const dur = opts.dur || 900,
      dec = opts.dec || 0,
      prefix = opts.prefix || "",
      suffix = opts.suffix || "";
    const start = performance.now();
    function frame(now) {
      const t = Math.min((now - start) / dur, 1);
      const eased = 1 - Math.pow(1 - t, 3); // easeOutCubic
      const val = to * eased;
      el.textContent =
        prefix +
        val.toLocaleString("en-US", {
          minimumFractionDigits: dec,
          maximumFractionDigits: dec,
        }) +
        suffix;
      if (t < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  // price → color ramp (green cheap → amber → red expensive)
  function priceColor(price, min, max) {
    if (max - min < 1e-6) return "#34e0d0";
    const t = Math.max(0, Math.min(1, (price - min) / (max - min)));
    const stops = [
      [74, 222, 128],
      [255, 182, 72],
      [255, 107, 107],
    ];
    const seg = t < 0.5 ? 0 : 1,
      lt = t < 0.5 ? t / 0.5 : (t - 0.5) / 0.5;
    const a = stops[seg],
      b = stops[seg + 1];
    const c = a.map((v, i) => Math.round(v + (b[i] - v) * lt));
    return `rgb(${c[0]},${c[1]},${c[2]})`;
  }

  // ---- map -----------------------------------------------------------------
  function ensureMap() {
    if (map) return map;
    map = L.map("map", { zoomControl: true, attributionControl: true });
    tileLayer = L.tileLayer(TILES[currentTheme()], {
      attribution: "&copy; OpenStreetMap &copy; CARTO",
      subdomains: "abcd",
      maxZoom: 19,
    }).addTo(map);
    return map;
  }

  function swapMapTiles() {
    if (!map || !tileLayer) return;
    map.removeLayer(tileLayer);
    tileLayer = L.tileLayer(TILES[currentTheme()], {
      attribution: "&copy; OpenStreetMap &copy; CARTO",
      subdomains: "abcd",
      maxZoom: 19,
    }).addTo(map);
  }

  function markerIcon(label, bg) {
    return L.divIcon({
      className: "",
      html: `<div style="width:28px;height:28px;border-radius:9px;background:${bg};
             display:grid;place-items:center;font-family:'JetBrains Mono',monospace;
             font-weight:700;font-size:12px;color:#03110f;
             box-shadow:0 4px 14px rgba(0,0,0,.5);border:2px solid rgba(255,255,255,.25)">${label}</div>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });
  }

  function renderMap(data) {
    ensureMap();
    if (layer) {
      map.removeLayer(layer);
    }
    layer = L.layerGroup().addTo(map);

    // route polyline (geometry is [lon,lat] → Leaflet wants [lat,lon])
    const line = data.route.geometry.coordinates.map((c) => [c[1], c[0]]);
    L.polyline(line, { color: "#34e0d0", weight: 4, opacity: 0.9 }).addTo(
      layer,
    );
    L.polyline(line, { color: "#34e0d0", weight: 12, opacity: 0.08 }).addTo(
      layer,
    ); // glow

    // start / finish
    const s = data.endpoints.start,
      f = data.endpoints.finish;
    L.marker([s.lat, s.lon], { icon: markerIcon("A", "#34e0d0") })
      .bindPopup(`<span class="pt">START</span><br><b>${s.label}</b>`)
      .addTo(layer);
    L.marker([f.lat, f.lon], { icon: markerIcon("B", "#ff5d8f") })
      .bindPopup(`<span class="pt">FINISH</span><br><b>${f.label}</b>`)
      .addTo(layer);

    // fuel stops (skip the synthetic initial fill on the map)
    const stops = data.summary.stops.filter((x) => !x.is_initial_fill);
    const prices = stops.map((x) => x.price_per_gallon);
    const min = Math.min(...prices, Infinity),
      max = Math.max(...prices, -Infinity);
    stops.forEach((stop, i) => {
      const col = priceColor(stop.price_per_gallon, min, max);
      L.marker([stop.latitude, stop.longitude], {
        icon: markerIcon(String(i + 1), col),
      })
        .bindPopup(
          `<span class="pt">STOP ${i + 1} · ${stop.distance_along_miles} mi in</span><br>` +
            `<b>${stop.name || "Fuel station"}</b><br>${stop.city}, ${stop.state}<br>` +
            `$${stop.price_per_gallon.toFixed(3)}/gal · ${stop.gallons_purchased.toFixed(1)} gal · ` +
            `<b>$${stop.cost_usd.toFixed(2)}</b>`,
        )
        .addTo(layer);
    });

    // fit to route bbox [minLon,minLat,maxLon,maxLat]
    const b = data.route.bbox;
    map.fitBounds(
      [
        [b[1], b[0]],
        [b[3], b[2]],
      ],
      { padding: [40, 40] },
    );
    setTimeout(() => map.invalidateSize(), 200);
  }

  // ---- sidebar -------------------------------------------------------------
  function renderSidebar(data) {
    const sum = data.summary;
    $("route-label").textContent =
      `${data.request.start}  →  ${data.request.finish}`;

    animateValue($("big-cost"), sum.total_cost_usd, {
      dec: 2,
      prefix: "$",
      dur: 1100,
    });
    animateValue($("stat-dist"), sum.total_distance_miles, { dec: 0 });
    animateValue($("stat-gal"), sum.total_gallons, { dec: 1 });
    animateValue($("stat-stops"), sum.num_fuel_stops, { dec: 0 });

    // stops list
    const stops = sum.stops.filter((x) => !x.is_initial_fill);
    const prices = stops.map((x) => x.price_per_gallon);
    const min = Math.min(...prices, Infinity),
      max = Math.max(...prices, -Infinity);
    const host = $("stops");
    host.innerHTML = "";
    if (!stops.length) {
      host.innerHTML = `<div class="stop" style="cursor:default"><div></div>
        <div><div class="name">No en-route refuel needed</div>
        <div class="sub">trip fits within tank range</div></div><div></div></div>`;
    }
    stops.forEach((stop, i) => {
      const col = priceColor(stop.price_per_gallon, min, max);
      const row = document.createElement("div");
      row.className = "stop";
      row.innerHTML = `<div class="pin" style="background:${col}">${i + 1}</div>
         <div><div class="name">${stop.name || "Fuel station"}</div>
         <div class="sub">${stop.city}, ${stop.state} · ${stop.distance_along_miles} mi in · ${stop.gallons_purchased.toFixed(1)} gal</div></div>
         <div class="price"><b>$${stop.cost_usd.toFixed(2)}</b><span>$${stop.price_per_gallon.toFixed(3)}/gal</span></div>`;
      row.addEventListener("click", () => {
        if (map) {
          map.setView([stop.latitude, stop.longitude], 9, { animate: true });
        }
        document
          .getElementById("map")
          .scrollIntoView({ behavior: "smooth", block: "center" });
      });
      host.appendChild(row);
    });

    // timings
    const t = data.timings_ms;
    $("timings").innerHTML = Object.entries(t)
      .map(([k, v]) => `<span>${k.replace(/_ms$/, "")}: <b>${v}ms</b></span>`)
      .join("");

    // assumptions
    $("assumptions").innerHTML = data.assumptions
      .map((a) => `<li>${a}</li>`)
      .join("");
  }

  // ---- main action ---------------------------------------------------------
  async function optimize() {
    const start = startEl.value.trim(),
      finish = finishEl.value.trim();
    clearErr();
    if (!start || !finish) {
      showErr("Start aur finish dono locations daalo.");
      return;
    }

    setLoading(true, "plotting route…");
    try {
      const res = await fetch("/api/route/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
        },
        body: JSON.stringify({ start, finish }),
      });
      const data = await res.json();

      if (!res.ok) {
        let msg = data.error || "Kuch galat ho gaya.";
        if (data.largest_gap_miles)
          msg += ` (largest gap ~${data.largest_gap_miles} mi > range)`;
        showErr(typeof msg === "string" ? msg : JSON.stringify(msg));
        setLoading(false);
        return;
      }

      renderMap(data);
      renderSidebar(data);
      results.classList.add("show");

      if (window.FuelGlobe) {
        window.FuelGlobe.drawArc(
          [data.endpoints.start.lat, data.endpoints.start.lon],
          [data.endpoints.finish.lat, data.endpoints.finish.lon],
        );
      }
      setLoading(false);
      results.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      showErr(
        "Server tak nahi pahunch paaye. Kya Django chal raha hai? (" +
          e.message +
          ")",
      );
      setLoading(false);
    }
  }

  // ---- wiring --------------------------------------------------------------
  goBtn.addEventListener("click", optimize);
  [startEl, finishEl].forEach((el) =>
    el.addEventListener("keydown", (e) => {
      // Don't submit on Enter while a suggestion dropdown is open (Enter selects instead).
      if (e.key === "Enter" && !document.querySelector(".ac-list.show"))
        optimize();
    }),
  );

  $("swap").addEventListener("click", () => {
    const tmp = startEl.value;
    startEl.value = finishEl.value;
    finishEl.value = tmp;
  });

  document.querySelectorAll("#examples .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      startEl.value = chip.dataset.s;
      finishEl.value = chip.dataset.f;
      optimize();
    });
  });

  // ---- theme toggle (persisted) -------------------------------------------
  const themeBtn = $("theme-toggle");
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    themeBtn.textContent = theme === "light" ? "🌙" : "☀️";
    try {
      localStorage.setItem("fuelroute-theme", theme);
    } catch (e) {}
    swapMapTiles();
    if (window.FuelGlobe && window.FuelGlobe.setTheme)
      window.FuelGlobe.setTheme(theme);
  }
  themeBtn.addEventListener("click", () => {
    applyTheme(currentTheme() === "light" ? "dark" : "light");
  });
  // restore saved theme on load (default dark)
  let saved = "dark";
  try {
    saved = localStorage.getItem("fuelroute-theme") || "dark";
  } catch (e) {}
  applyTheme(saved);

  // ---- city autocomplete ---------------------------------------------------
  function attachAutocomplete(inputEl, listEl, getExclude) {
    let timer = null,
      items = [],
      active = -1;

    function close() {
      listEl.classList.remove("show");
      listEl.innerHTML = "";
      active = -1;
    }

    function render() {
      if (!items.length) {
        close();
        return;
      }
      listEl.innerHTML = items
        .map(
          (c, i) =>
            `<li class="ac-item${i === active ? " active" : ""}" data-i="${i}">
             <span class="ac-ic">▸</span>${c}</li>`,
        )
        .join("");
      listEl.classList.add("show");
      listEl.querySelectorAll(".ac-item").forEach((li) => {
        li.addEventListener("mousedown", (e) => {
          // mousedown beats input blur
          e.preventDefault();
          inputEl.value = items[+li.dataset.i];
          close();
        });
      });
    }

    async function fetchCities() {
      const q = inputEl.value.trim();
      if (q.length < 2) {
        close();
        return;
      }
      const params = new URLSearchParams({ q });
      const ex = getExclude();
      if (ex) params.set("exclude", ex);
      try {
        const res = await fetch(`/api/cities/?${params.toString()}`);
        const data = await res.json();
        items = data.cities || [];
        active = -1;
        render();
      } catch (e) {
        close();
      }
    }

    inputEl.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(fetchCities, 160); // debounce
    });

    inputEl.addEventListener("keydown", (e) => {
      if (!listEl.classList.contains("show")) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        active = Math.min(active + 1, items.length - 1);
        render();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        active = Math.max(active - 1, 0);
        render();
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (active >= 0) inputEl.value = items[active];
        close();
      } else if (e.key === "Escape") {
        close();
      }
    });

    inputEl.addEventListener("blur", () => setTimeout(close, 120));
    inputEl.addEventListener("focus", () => {
      if (inputEl.value.trim().length >= 2) fetchCities();
    });
  }

  // start excludes finish's value, and vice-versa, so the same city can't appear in both
  attachAutocomplete(startEl, $("start-list"), () => finishEl.value.trim());
  attachAutocomplete(finishEl, $("finish-list"), () => startEl.value.trim());

  // health badge (also warms the station index server-side)
  fetch("/api/health/")
    .then((r) => r.json())
    .then((d) => {
      $("health-meta").textContent =
        `${d.stations_loaded.toLocaleString()} stations · ${d.vehicle.range_miles}mi range · ${d.vehicle.mpg}mpg`;
    })
    .catch(() => {
      $("health-meta").textContent = "telemetry offline";
    });
})();
