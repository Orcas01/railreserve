// Public timetable, station picker and booking handoff. Build dynamic text as DOM nodes.
(() => {
  const $ = selector => document.querySelector(selector);
  const planner = $("#plan"), form = $("#find"), day = $("#trip-date");
  const from = $("#trip-from"), to = $("#trip-to"), coach = $("#trip-class"), seats = $("#trip-seats");
  const boardDay = $("#board-day"), board = $("#departing"), all = $(".all-trains");
  const refresh = $("#refresh"), results = $("#matches"), output = $("#found");
  let stations = [], routes = [], departures = [], routeIndex = 0, loaded = false;
  const money = new Intl.NumberFormat("en-IN", { style:"currency", currency:"INR", maximumFractionDigits: 2, minimumFractionDigits:0 });
  const dateText = date => new Date(date + "T12:00:00").toLocaleDateString("en-GB",
    { day:"numeric", month:"short", weekday:"short" });
  const station = id => stations.find(s => s.station_id === id);
  const label = s => s.city + " · " + s.station_code;
  function create(tag, text, cls) {
    const element = document.createElement(tag);
    element.textContent = text;
    if (cls) element.className = cls;
    return element;
  }

  function code(input, value) {
    input.parentElement.querySelector(".station-code").textContent = value;
  }
  function selectStation(input, s) {
    input.value = stations.filter(stop => stop.city === s.city).length === 1 ? s.city : label(s);
    code(input, s.station_code);
  }

  function choices(text) {
    const q = text.trim().toLowerCase();
    const exact = stations.find(s => [s.city, s.station_code, s.station_name, label(s)]
      .some(part => part.toLowerCase() === q));
    return exact ? [exact] : stations.filter(s =>
      (label(s) + " " + s.station_name).toLowerCase().includes(q));
  }

  function setupPicker(input) {
    const list = document.getElementById(input.getAttribute("aria-controls"));
    let current = -1;
    function close() {
      current = -1;
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }
    function show() {
      const values = stations.some(s => label(s) === input.value || s.city === input.value) ? stations : choices(input.value);
      close();
      list.replaceChildren();
      if (!values.length) return;
      for (const s of values) {
        const option = create("li", label(s));
        option.id = list.id + "-" + s.station_id;
        option.setAttribute("role", "option");
        option.append(create("small", s.station_name));
        option.addEventListener("mousedown", e => e.preventDefault());
        option.addEventListener("click", () => {
          selectStation(input, s);
          close();
          clearResults();
        });
        list.append(option);
      }
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }
    input.addEventListener("focus", () => { input.select(); show(); });
    input.addEventListener("click", show);
    input.addEventListener("input", () => { code(input, ""); show(); });
    input.addEventListener("blur", () => {
      close();
      const options = choices(input.value);
      if (input.value && options.length === 1) selectStation(input, options[0]);
    });
    input.addEventListener("keydown", e => {
      if (e.key === "Escape") close();
      if (e.key === "Enter" && current >= 0) {
        e.preventDefault();
        list.children[current].click();
      }
      if (!["ArrowDown","ArrowUp"].includes(e.key)) return;
      e.preventDefault();
      if (list.hidden) show();
      const count = list.children.length;
      if (!count) return;
      if (current < 0) current = e.key === "ArrowDown" ? 0 : count-1;
      else current = (current + (e.key === "ArrowDown" ? 1 : -1) + count) % count;
      [...list.children].forEach((opt, i) => opt.setAttribute("aria-selected", i === current));
      const chosen = list.children[current];
      input.setAttribute("aria-activedescendant", chosen.id);
      chosen.scrollIntoView({block:"nearest"});
    });
  }

  [from, to].forEach(setupPicker);
  function clearResults() {
    results.hidden = true;
    $("#search-error").textContent = "";
  }
  form.addEventListener("input", clearResults);
  $("#close-results").onclick = () => { clearResults(); $(".search-go").focus(); };
  $(".swap").onclick = event => {
    [from.value, to.value] = [to.value, from.value];
    for (const input of [from, to]) {
      const options = choices(input.value);
      code(input, input.value && options.length === 1 ? options[0].station_code : "");
    }
    const swap = event.currentTarget;
    swap.setAttribute("aria-pressed", swap.getAttribute("aria-pressed") !== "true");
    clearResults();
  };

  function stationId(input) {
    if (!input.value.trim()) return null;
    const matches = choices(input.value);
    if (matches.length !== 1) {
      input.focus();
      throw new Error("Choose a matching city or station code from the list.");
    }
    selectStation(input, matches[0]);
    return matches[0].station_id;
  }

  function info(title, description) {
    const div = create("div", "");
    div.append(create("strong", title), create("span", description));
    return div;
  }

  function showResults() {
    let source, target;
    try {
      source = stationId(from);
      target = stationId(to);
      if (source && target === source) throw new Error("Choose different departure and arrival stations.");
    } catch (error) {
      clearResults();
      $("#search-error").textContent = error.message;
      return;
    }
    const available = departures.filter(s =>
      (!source || source === s.source_station_id) &&
      (!target || target === s.destination_station_id) &&
      (!coach.value || s.class_code === coach.value));
    const rows = available.filter(s => s.journey_date === day.value);
    output.replaceChildren();
    $("#matches-heading").textContent = "Trains · " + dateText(day.value);
    if (!rows.length) {
      const msg = create("p", departures.length ? "No trains match this search." : "No new dates are scheduled yet.");
      const alternative = available.find(s => s.status !== "Cancelled" && s.available_seats >= Number(seats.value));
      if (alternative) {
        const other = create("button", "View " + dateText(alternative.journey_date));
        other.onclick = () => { day.value = alternative.journey_date; showResults(); };
        msg.append(other);
      } else if (departures.length) {
        msg.append(" Try a different route or class.");
      }
      output.append(msg);
    }
    for (const s of rows) {
      const article = create("article", "");
      const price = money.format(s.base_fare * Number(seats.value));
      article.append(
        info(s.train_name, s.train_number + " · " + s.class_code + " · " + s.status),
        info(s.source_code + " → " + s.destination_code, s.departure_time.slice(0,5) + " – " + s.arrival_time.slice(0,5) + (s.arrival_time < s.departure_time ? " (+1 day)" : "")),
        info(price + " total", s.status === "Cancelled" ? "Unavailable" : s.available_seats + " seats left")
      );
      if (s.status !== "Cancelled" && s.available_seats >= Number(seats.value)) {
        const link = create("a", "Book now", "button");
        link.href = planner.dataset.passenger + "#schedule=" + s.schedule_id + "&seats=" + seats.value;
        link.setAttribute("aria-label", "Book now · " + s.train_name + " " + s.class_code);
        article.append(link);
      } else {
        article.append(create("strong", s.status === "Cancelled" ? "Cancelled" : "Too few seats", "no-seats"));
      }
      output.append(article);
    }
    results.hidden = false;
    $("#matches-heading").focus({preventScroll:true});
    planner.scrollIntoView();
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (await loadTimetable()) showResults();
  });

  function fillJourney(s, date) {
    selectStation(from, station(s.source_station_id));
    selectStation(to, station(s.destination_station_id));
    coach.value = "";
    day.value = date || day.min;
    showResults();
  }

  function drawBoard(expanded = false) {
    board.replaceChildren();
    const reference = !departures.length && routes.length > 0;
    $("#board-notice").hidden = !reference;
    $("#board-label").textContent = reference ? "Train times" : "Departures";
    $("#departure-title").textContent = reference ? "Route timetable" : "Upcoming departures";
    const trains = new Map();
    for (const row of departures) {
      if (row.journey_date !== boardDay.value) continue;
      if (!trains.has(row.train_id)) trains.set(row.train_id, []);
      trains.get(row.train_id).push(row);
    }
    if (reference) {
      for (const route of [...routes].sort((a,b) => a.departure_time.localeCompare(b.departure_time))) {
        trains.set(route.train_id, [{
          ...route, status:"Unavailable",
          source_city:station(route.source_station_id).city,
          destination_city:station(route.destination_station_id).city
        }]);
      }
    }
    if (!trains.size) board.append(create("p", "No upcoming departures have been scheduled."));
    all.hidden = trains.size <= 5;
    all.textContent = expanded ? "Show fewer trains" : "Show all " + trains.size + " trains";
    all.onclick = () => drawBoard(!expanded);
    const groups = [...trains.values()];
    for (const rows of expanded ? groups : groups.slice(0, 5)) {
      const s = rows[0];
      const status = rows.every(x => x.status === s.status) ? s.status : "See classes";
      const button = create("button", "", "display-row");
      button.append(
        create("time", s.departure_time.slice(0,5)),
        create("span", s.train_number, "train-no"),
        create("span", s.train_name, "train-name"),
        create("span", s.source_city, "city"), create("span", s.destination_city, "city"),
        create("span", s.source_city + " → " + s.destination_city, "cities"),
        create("span", status, "indicator " + status.toLowerCase()),
        create("span", "→", "board-arrow")
      );
      button.onclick = () => {
        if (!reference) return fillJourney(s, s.journey_date);
        chooseRoute(routes.findIndex(r => r.train_id === s.train_id));
        $("#routes").scrollIntoView();
        picker.focus({preventScroll:true});
      };
      board.append(button);
    }
  }
  boardDay.onchange = () => drawBoard();

  const photos = {
    BCT:["mumbai", "Gateway of India in Mumbai"],
    JP:["jaipur", "The pink sandstone facade of Hawa Mahal, Jaipur"],
    HWH:["kolkata", "Howrah Bridge lit up at night in Kolkata"],
    SBC:["bengaluru", "Vidhana Soudha in Bengaluru"]
  };
  // A schematic, not a geographic border map. Position additional stations in free slots.
  const stops = {
    NDLS:[204,42], JP:[60,107], HWH:[391,113], BCT:[58,194],
    PUNE:[147,229], SBC:[249,270], MAS:[397,270]
  };
  const svg = $("#network"), picker = $("#route-picker");
  function shape(tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  }

  function drawNetwork() {
    const connected = new Set(routes.flatMap(r => [r.source_station_id, r.destination_station_id]));
    const nodes = stations.filter(s => connected.has(s.station_id));
    const positions = new Map();
    const standard = nodes.every(s => stops[s.station_code]);
    const height = standard ? 310 : Math.max(310, 110 * Math.ceil(nodes.length / 3));
    nodes.forEach((s,i) => positions.set(s.station_id, standard ? stops[s.station_code] :
      [80 + 160 * (i % 3), 50 + Math.floor(i / 3) * 110]));
    svg.setAttribute("viewBox", "0 0 480 " + height);
    svg.replaceChildren();
    picker.replaceChildren();
    routes.forEach((r,i) => {
      const source = station(r.source_station_id), target = station(r.destination_station_id);
      const title = source.city + " → " + target.city;
      picker.add(new Option(title + " · " + r.train_number, i));
      const [x,y] = positions.get(source.station_id), [u,v] = positions.get(target.station_id);
      const mid = source.station_code === "NDLS" && target.station_code === "BCT"
        ? [149,146] : Math.abs(x-u) < 80 ? [x,v-35] : [u,y];
      const path = "M" + x + "," + y + " Q" + mid.join(",") + " " + u + "," + v;
      const group = shape("g", {tabindex:"0",role:"button","aria-label":title + " " + r.train_name});
      group.append(shape("path",{d:path, stroke:"transparent","stroke-width":24}),shape("path",{d:path}));
      group.onclick = () => chooseRoute(i);
      group.onkeydown = event => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          chooseRoute(i);
        }
      };
      svg.append(group);
    });
    nodes.forEach(s => {
      const [x,y] = positions.get(s.station_id);
      svg.append(shape("circle",{cx:x,cy:y,r:8,fill:"white",stroke:"#14284b","stroke-width":4,"pointer-events":"none"}));
      const text = shape("text",{x, y:y + (["NDLS","PUNE"].includes(s.station_code) ? -17 : 29), "text-anchor":"middle"});
      text.textContent = s.city;
      svg.append(text);
    });
  }

  function chooseRoute(index) {
    if (!routes.length) return;
    routeIndex = (index + routes.length) % routes.length;
    const r = routes[routeIndex];
    const a = station(r.source_station_id), b = station(r.destination_station_id);
    const [file,alt] = photos[b.station_code] || ["konkan","Monsoon hills seen from the Konkan Railway"];
    $("#city-photo").src = "/static/assets/photos/" + file + ".jpg";
    $("#city-photo").alt = alt;
    $("#route-name").textContent = r.train_number + " · " + r.train_name;
    $("#route-heading").textContent = a.city + " → " + b.city;
    $("#route-fare").textContent = "From " + money.format(r.starting_fare);
    $("#route-number").textContent = (routeIndex+1) + " / " + routes.length;
    picker.value = routeIndex;
    svg.querySelector(".trail")?.remove();
    svg.querySelectorAll("g").forEach((g, i) => {
      g.setAttribute("aria-pressed", i === routeIndex);
      if (i === routeIndex) g.append(shape("path", {class:"trail", d:g.firstChild.getAttribute("d")}));
    });
  }
  $("#previous").onclick = () => chooseRoute(routeIndex-1);
  $("#next").onclick = () => chooseRoute(routeIndex+1);
  picker.onchange = () => chooseRoute(Number(picker.value));
  $("#route-search").onclick = () => {
    const r = routes[routeIndex];
    const next = departures.find(s => s.source_station_id === r.source_station_id &&
      s.destination_station_id === r.destination_station_id && s.status !== "Cancelled");
    fillJourney(r, next?.journey_date);
  };

  async function loadTimetable() {
    if (refresh.disabled) return false;
    refresh.disabled = $(".search-go").disabled = true;
    try {
      const response = await fetch("/api/timetable");
      if (!response.ok) throw new Error("Timetable unavailable.");
      const data = await response.json();
      stations = data.stations;
      departures = data.departures;
      const old = routes[routeIndex]?.train_id;
      routes = data.routes;
      const dates = [...new Set(departures.map(s => s.journey_date))];
      const previous = boardDay.value;
      boardDay.replaceChildren(...dates.map(date => new Option(dateText(date), date)));
      if (dates.includes(previous)) boardDay.value = previous;
      boardDay.hidden = !dates.length;
      day.min = data.today;
      if (!loaded) {
        const first = departures.find(s => s.status !== "Cancelled" && s.available_seats);
        day.value = first?.journey_date || data.today;
        if (first && !from.value && !to.value) {
          selectStation(from, station(first.source_station_id));
          selectStation(to, station(first.destination_station_id));
        }
      }
      $(".network").hidden = $(".directions").hidden = !routes.length;
      $("#map-error").hidden = Boolean(routes.length);
      drawNetwork();
      chooseRoute(Math.max(0, routes.findIndex(r => r.train_id === (old || departures[0]?.train_id))));
      drawBoard();
      $("#last-update").textContent = "Updated " + timeFormat.format(new Date(data.updated)) + " IST";
      loaded = true;
      return true;
    } catch {
      board.replaceChildren(create("p", "Timetable unavailable. Select Refresh to retry."));
      $("#board-notice").hidden = true;
      $("#last-update").textContent = "";
      boardDay.hidden = all.hidden = results.hidden = true;
      $("#search-error").textContent = "We couldn’t load current departures. Please refresh the board.";
      $(".network").hidden = $(".directions").hidden = true;
      $("#map-error").hidden = false;
      loaded = false;
      return false;
    } finally {
      refresh.disabled = false;
      $(".search-go").disabled = !loaded;
    }
  }
  refresh.onclick = async () => {
    clearResults();
    await loadTimetable();
  };
  loadTimetable();
  window.addEventListener("pageshow", e => { if (e.persisted) refresh.click(); });

  const guide = {
    SL:["Sleeper", $("#coach-detail").textContent],
    "3A":["AC 3 Tier", "Air conditioning and three levels of berths in each main bay. A practical choice for a long overnight ride."],
    "2A":["AC 2 Tier", "Upper and lower berths in an air-conditioned coach. With no middle berth, you have more room to sit upright."],
    "1A":["First AC", "Enclosed, air-conditioned cabins with two or four berths. Choose this class for more privacy on a night train."],
    CC:["AC Chair Car", "Reserved seats in an air-conditioned coach. Designed for daytime travel, with upright seats instead of sleeping berths."]
  };
  const preview = $(".coach-preview");
  const classes = [...$("#class-options").children];
  for (const button of classes) button.onclick = () => {
    for (const item of classes) item.setAttribute("aria-pressed", item === button);
    preview.dataset.selected = button.dataset.code;
    [$("#coach-name").textContent, $("#coach-detail").textContent] = guide[button.dataset.code];
  };
  $("#class-search").onclick = () => {
    coach.value = preview.dataset.selected;
    clearResults();
    planner.scrollIntoView();
    coach.focus({preventScroll:true});
  };
  $("#check-pnr").onsubmit = event => {
    event.preventDefault();
    const code = $("#pnr-code").value.trim().toUpperCase();
    location.assign(planner.dataset.passenger + "#pnr=" + encodeURIComponent(code));
  };
})();
