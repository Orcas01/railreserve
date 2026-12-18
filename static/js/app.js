/* Railway Reservation Management System - Frontend Controller */

const isAdmin = document.body.dataset.role === "admin";
const state = {
  stations: [],
  trains: [],
  schedules: [],
  passengers: [],
  bookings: [],
  activeEntity: "stations",
  activeSchedule: null,
  reportQueries: [],
};

// ---------------------------------------------------------------------------
// API & UI Helpers
// ---------------------------------------------------------------------------
async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const payload = await res.json().catch(() => ({}));
  if (res.status === 401) location.replace("/login");
  if (!res.ok) {
    throw new Error(payload.error || `Request failed (${res.status})`);
  }
  return payload;
}

function showAlert(message, type = "error") {
  const box = document.getElementById("alert-region");
  const text = document.getElementById("alert-text");
  box.className = `alert-banner ${type === "success" ? "alert-success" : "alert-error"}`;
  text.textContent = message;
  box.hidden = false;
}

function hideAlert() {
  document.getElementById("alert-region").hidden = true;
}

function escapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function statusBadge(status) {
  const map = {
    Confirmed: "badge-success",
    Scheduled: "badge-success",
    Success: "badge-success",
    Delayed: "badge-warn",
    Waitlisted: "badge-warn",
    Refunded: "badge-info",
    Cancelled: "badge-danger",
    Failed: "badge-danger",
  };
  return `<span class="badge ${map[status] || "badge-neutral"}">${escapeHtml(status)}</span>`;
}

// Safari/legacy fallback for dialog[closedby="any"] light dismiss
function setupDialogLightDismiss() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  for (const dlg of document.querySelectorAll('dialog[closedby="any"]')) {
    let outsideDown = false;
    const isOutside = (e) => {
      const r = dlg.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    dlg.addEventListener("pointerdown", (e) => { outsideDown = isOutside(e); });
    dlg.addEventListener("pointerup", (e) => { if (outsideDown && isOutside(e)) dlg.close(); });
  }
}

function confirmAction(title, message, okLabel = "Confirm") {
  const dlg = document.getElementById("confirm-dialog");
  document.getElementById("confirm-dialog-title").textContent = title;
  document.getElementById("confirm-dialog-message").textContent = message;
  document.getElementById("confirm-dialog-ok").textContent = okLabel;
  dlg.returnValue = "";
  dlg.showModal();
  return new Promise((resolve) => {
    dlg.addEventListener(
      "close",
      () => {
        const accepted = dlg.returnValue === "confirm";
        dlg.returnValue = "";
        resolve(accepted);
      },
      { once: true }
    );
  });
}

// ---------------------------------------------------------------------------
// Data Loaders
// ---------------------------------------------------------------------------
async function checkDbStatus() {
  if (!isAdmin) return;
  const pill = document.getElementById("db-status-pill");
  try {
    await apiFetch("/api/health");
    pill.textContent = "Service online";
    pill.className = "status-pill status-ok";
  } catch (err) {
    pill.textContent = "Service offline";
    pill.className = "status-pill status-err";
    showAlert(err.message);
  }
}

async function loadStats() {
  if (!isAdmin) return;
  try {
    const s = await apiFetch("/api/stats");
    document.getElementById("stat-stations").textContent = s.total_stations;
    document.getElementById("stat-trains").textContent = s.total_trains;
    document.getElementById("stat-schedules").textContent = s.upcoming_schedules;
    document.getElementById("stat-bookings").textContent = s.confirmed_bookings;
    document.getElementById("stat-revenue").textContent = `₹${Number(s.total_revenue).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2})}`;
  } catch {
    // Health check already shows connection alert
  }
}

async function loadMasterData() {
  const [stations, trains, passengers] = await Promise.all([
    apiFetch("/api/stations"),
    isAdmin ? apiFetch("/api/trains") : [],
    isAdmin ? apiFetch("/api/passengers") : [],
  ]);
  state.stations = stations;
  state.trains = trains;
  state.passengers = passengers;
  populateStationFilters();
}

function populateStationFilters() {
  const srcSelect = document.getElementById("search-source");
  const dstSelect = document.getElementById("search-dest");
  const prevSrc = srcSelect.value;
  const prevDst = dstSelect.value;

  const opts = state.stations
    .map((s) => `<option value="${s.station_id}">${escapeHtml(s.station_code)} - ${escapeHtml(s.station_name)}</option>`)
    .join("");

  srcSelect.innerHTML = `<option value="">All Source Stations</option>${opts}`;
  dstSelect.innerHTML = `<option value="">All Destination Stations</option>${opts}`;
  srcSelect.value = prevSrc;
  dstSelect.value = prevDst;
}

// ---------------------------------------------------------------------------
// View 1: Search & Book Trains
// ---------------------------------------------------------------------------
async function searchSchedules(params = {}) {
  const qs = new URLSearchParams();
  if (params.source_id) qs.set("source_id", params.source_id);
  if (params.destination_id) qs.set("destination_id", params.destination_id);
  if (params.journey_date) qs.set("journey_date", params.journey_date);
  if (params.class_code) qs.set("class_code", params.class_code);

  const rows = await apiFetch(`/api/schedules?${qs.toString()}`);
  state.schedules = rows;
  if(!qs.size && isAdmin){
    state.allSchedules=rows;
    paintBoard();
  }
  renderSchedulesTable([...rows].sort((a,b)=>Number(hasDeparted(a))-Number(hasDeparted(b))));
}

function hasDeparted(row) {
  return Date.parse(row.journey_date + "T" + row.departure_time + "+05:30") <= Date.now();
}

function renderSchedulesTable(rows) {
  const tbody = document.getElementById("schedules-tbody");
  document.getElementById("schedules-count").textContent = `${rows.length} schedule(s)`;
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-cell">No matching train schedules found. Try clearing filters.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const departed = hasDeparted(r);
      const canBook = r.available_seats > 0 && r.status !== "Cancelled" && !departed;
      return `
        <tr>
          <td><strong>${escapeHtml(r.train_number)}</strong><br><span class="muted">${escapeHtml(r.train_name)} (${escapeHtml(r.train_type)})</span></td>
          <td><strong>${escapeHtml(r.source_code)} &rarr; ${escapeHtml(r.destination_code)}</strong><br><span class="muted">${escapeHtml(r.source_city)} to ${escapeHtml(r.destination_city)}</span></td>
          <td>${escapeHtml(r.departure_time.slice(0, 5))} - ${escapeHtml(r.arrival_time.slice(0, 5))}</td>
          <td>${escapeHtml(r.journey_date)}</td>
          <td><span class="badge badge-info">${escapeHtml(r.class_code)}</span></td>
          <td><strong>Rs ${Number(r.base_fare).toFixed(2)}</strong></td>
          <td>${r.available_seats > 0 ? `<strong>${r.available_seats}</strong> / ${r.total_seats}` : `<span class="badge badge-danger">Sold Out</span>`}</td>
          <td>${statusBadge(r.status)}</td>
          <td>
            <button type="button" class="btn btn-primary btn-sm book-btn" data-schedule-id="${r.schedule_id}" ${canBook ? "" : "disabled"}>
              ${departed ? "Departed" : "Book"}
            </button>
          </td>
        </tr>
      `;
    })
    .join("");
}

function openBookingDialog(scheduleId) {
  const s = state.schedules.find((item) => item.schedule_id === Number(scheduleId));
  if (!s) return;
  state.activeSchedule = s;

  document.getElementById("book-schedule-id").value = s.schedule_id;
  document.getElementById("book-summary-box").innerHTML = `
    <strong>${escapeHtml(s.train_number)} ${escapeHtml(s.train_name)}</strong> (${escapeHtml(s.class_code)})<br>
    ${escapeHtml(s.source_code)} &rarr; ${escapeHtml(s.destination_code)} on <strong>${escapeHtml(s.journey_date)}</strong> &bull;
    Fare: <strong>Rs ${Number(s.base_fare).toFixed(2)} / seat</strong> &bull; Available: <strong>${s.available_seats}</strong>
  `;

  if (isAdmin) {
    const pSelect = document.getElementById("book-passenger-id");
    pSelect.innerHTML = state.passengers
      .map((p) => `<option value="${p.passenger_id}">${escapeHtml(p.full_name)} (${escapeHtml(p.phone)})</option>`)
      .join("");

    document.getElementById("book-passenger-mode").value = state.passengers.length ? "existing" : "new";
    togglePassengerMode();
  }

  const seatsInput = document.getElementById("book-seats");
  seatsInput.value = 1;
  seatsInput.max = Math.min(6, s.available_seats);
  updateBookingFare();

  const errBox = document.getElementById("booking-form-error");
  errBox.hidden = true;
  document.getElementById("booking-dialog").showModal();
}

function togglePassengerMode() {
  const mode = document.getElementById("book-passenger-mode")?.value;
  const existingWrap = document.getElementById("existing-passenger-wrap");
  const newWrap = document.getElementById("new-passenger-wrap");
  if (mode === "new") {
    existingWrap.hidden = true;
    newWrap.hidden = false;
    newWrap.disabled = false;
  } else {
    existingWrap.hidden = false;
    newWrap.hidden = true;
    newWrap.disabled = true;
  }
}

function updateBookingFare() {
  if (!state.activeSchedule) return;
  const seats = Math.max(1, Math.min(6, Number(document.getElementById("book-seats").value || 1)));
  const mode=document.getElementById("book-payment-mode").value;
  const total=Number(state.activeSchedule.prices[mode==="UPI"?"UPI":"regular"][seats-1]);
  document.getElementById("book-total-fare").textContent = `Rs ${total.toFixed(2)}`;
}

function showTicketModal(ticket) {
  const body = document.getElementById("ticket-dialog-body");
  body.innerHTML = `
    <div class="summary-strip">
      <strong>PNR: ${escapeHtml(ticket.pnr_number)}</strong> &bull; ${statusBadge(ticket.booking_status)}
    </div>
    <div class="ticket-grid">
      <div class="ticket-kv"><span>Passenger</span><strong>${escapeHtml(ticket.passenger_name)}</strong> (${escapeHtml(ticket.passenger_age)}/${escapeHtml(ticket.passenger_gender)})</div>
      <div class="ticket-kv"><span>Train</span><strong>${escapeHtml(ticket.train_number)} ${escapeHtml(ticket.train_name)}</strong></div>
      <div class="ticket-kv"><span>Route</span><strong>${escapeHtml(ticket.source_code)} &rarr; ${escapeHtml(ticket.destination_code)}</strong></div>
      <div class="ticket-kv"><span>Journey Date</span><strong>${escapeHtml(ticket.journey_date)} · ${Math.floor(ticket.duration/60)}h ${String(ticket.duration%60).padStart(2,"0")}m</strong></div>
      <div class="ticket-kv"><span>Class &amp; Seats</span><strong>${escapeHtml(ticket.class_code)} &bull; ${ticket.seats_booked} Seat(s)</strong></div>
      <div class="ticket-kv"><span>Total Paid</span><strong>Rs ${Number(ticket.total_fare).toFixed(2)} (${escapeHtml(ticket.payment_mode)})</strong></div>
      <div class="ticket-kv"><span>Transaction Ref</span><strong>${escapeHtml(ticket.transaction_ref)}</strong></div>
      <div class="ticket-kv"><span>Payment Status</span>${statusBadge(ticket.payment_status)}</div>
    </div>
  `;
  document.getElementById("ticket-dialog").showModal();
}

// ---------------------------------------------------------------------------
// View 2: PNR Lookup & Bookings History
// ---------------------------------------------------------------------------
async function lookupPnr(pnr) {
  const box = document.getElementById("pnr-result-box");
  try {
    const t = await apiFetch(`/api/bookings/pnr/${encodeURIComponent(pnr.trim())}`);
    box.hidden = false;
    box.innerHTML = `
      <div class="card-header">
        <div>
          <h3>PNR: ${escapeHtml(t.pnr_number)}</h3>
          <p class="muted">Booked on ${escapeHtml(t.booking_date)}</p>
        </div>
        <div>${statusBadge(t.booking_status)} ${statusBadge(t.payment_status || "Success")}</div>
      </div>
      <div class="ticket-grid">
        <div class="ticket-kv"><span>Passenger</span><strong>${escapeHtml(t.passenger_name)}</strong> (${escapeHtml(t.passenger_phone)})</div>
        <div class="ticket-kv"><span>Train</span><strong>${escapeHtml(t.train_number)} - ${escapeHtml(t.train_name)}</strong></div>
        <div class="ticket-kv"><span>Route</span><strong>${escapeHtml(t.source_code)} &rarr; ${escapeHtml(t.destination_code)}</strong></div>
        <div class="ticket-kv"><span>Journey Date</span><strong>${escapeHtml(t.journey_date)} · ${Math.floor(t.duration/60)}h ${String(t.duration%60).padStart(2,"0")}m</strong></div>
        <div class="ticket-kv"><span>Class / Seats</span><strong>${escapeHtml(t.class_code)} &bull; ${t.seats_booked} seat(s)</strong></div>
        <div class="ticket-kv"><span>Total Fare</span><strong>Rs ${Number(t.total_fare).toFixed(2)} (${escapeHtml(t.payment_mode)})</strong></div>
      </div>
      <div class="actions-cell">
        <button type="button" class="btn btn-secondary open-ticket">View e-ticket</button>
        ${
          t.booking_status !== "Cancelled"
            ? `<button type="button" class="btn btn-danger btn-sm cancel-pnr-btn" data-pnr="${escapeHtml(t.pnr_number)}">Cancel Ticket &amp; Refund</button>`
            : `<span class="muted">Ticket already cancelled and seat inventory restored.</span>`
        }
      </div>
    `;
    box.querySelector(".open-ticket").addEventListener("click", () => showTicketModal(t));
  } catch (err) {
    box.hidden = true;
    showAlert(err.message);
  }
}

async function loadBookings(status = "") {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  const rows = await apiFetch(`/api/bookings${qs}`);
  state.bookings = rows;
  const tbody = document.getElementById("bookings-tbody");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-cell">No bookings found.</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map(
      (b) => `
      <tr>
        <td data-label="PNR"><strong>${escapeHtml(b.pnr_number)}</strong></td>
        <td data-label="Passenger">${escapeHtml(b.passenger_name)}<br><span class="muted">${escapeHtml(b.passenger_phone)}</span></td>
        <td data-label="Train &amp; route">${escapeHtml(b.train_number)} ${escapeHtml(b.train_name)}<br><span class="muted">${escapeHtml(b.source_code)} &rarr; ${escapeHtml(b.destination_code)}</span></td>
        <td data-label="Journey date / class">${escapeHtml(b.journey_date)}<br><span class="badge badge-info">${escapeHtml(b.class_code)}</span></td>
        <td data-label="Seats">${b.seats_booked}</td>
        <td data-label="Fare">Rs ${Number(b.total_fare).toFixed(2)}</td>
        <td data-label="Status">${statusBadge(b.booking_status)}</td>
        <td data-label="Payment">${escapeHtml(b.payment_mode || "-")} ${statusBadge(b.payment_status || "Success")}</td>
        <td data-label="Actions" class="actions-cell">
          <button type="button" class="btn btn-secondary btn-sm view-pnr-btn" data-pnr="${escapeHtml(b.pnr_number)}">View</button>
          ${
            b.booking_status !== "Cancelled"
              ? `<button type="button" class="btn btn-danger btn-sm cancel-pnr-btn" data-pnr="${escapeHtml(b.pnr_number)}">Cancel</button>`
              : ""
          }
        </td>
      </tr>
    `
    )
    .join("");
  filterTable("bookings-tbody","booking-search");
}

async function handleCancelPnr(pnr) {
  const ok = await confirmAction(
    "Cancel Ticket?",
    `Cancel booking ${pnr}? Seats will be restored to the train schedule and payment marked Refunded.`,
    "Yes, Cancel Ticket"
  );
  if (!ok) return;

  try {
    await apiFetch(`/api/bookings/cancel/${encodeURIComponent(pnr)}`, { method: "POST" });
    showAlert(`Booking ${pnr} cancelled and seats restored.`, "success");
    await Promise.all([
      loadStats(),
      loadBookings(document.getElementById("booking-status-filter").value),
      searchSchedules(),
    ]);
    const pnrBox = document.getElementById("pnr-result-box");
    if (!pnrBox.hidden) await lookupPnr(pnr);
  } catch (err) {
    showAlert(err.message);
  }
}

// ---------------------------------------------------------------------------
// View 3: Master Data CRUD
// ---------------------------------------------------------------------------
async function renderCrudTable() {
  const entity = state.activeEntity;
  const titleEl = document.getElementById("crud-section-title");
  const addBtn = document.getElementById("crud-add-btn");
  const secBtn = document.getElementById("crud-secondary-btn");
  const thead = document.getElementById("crud-thead");
  const tbody = document.getElementById("crud-tbody");

  secBtn.hidden = entity !== "trains";

  if (entity === "stations") {
    titleEl.textContent = "Stations";
    addBtn.textContent = "+ Add Station";
    thead.innerHTML = `<tr><th>Code</th><th>Station Name</th><th>City</th><th>State</th><th>Actions</th></tr>`;
    tbody.innerHTML = state.stations
      .map(
        (s) => `
        <tr>
          <td><strong>${escapeHtml(s.station_code)}</strong></td>
          <td>${escapeHtml(s.station_name)}</td>
          <td>${escapeHtml(s.city)}</td>
          <td>${escapeHtml(s.state)}</td>
          <td class="actions-cell">
            <button type="button" class="btn btn-secondary btn-sm crud-edit" data-id="${s.station_id}">Edit</button>
            <button type="button" class="btn btn-danger btn-sm crud-del" data-id="${s.station_id}" data-label="${escapeHtml(s.station_code)}">Delete</button>
          </td>
        </tr>
      `
      )
      .join("");
  } else if (entity === "trains") {
    titleEl.textContent = "Trains & Coach Classes";
    addBtn.textContent = "+ Add Train";
    thead.innerHTML = `<tr><th>Number</th><th>Name &amp; Type</th><th>Route</th><th>Timings</th><th>Classes &amp; Fares</th><th>Actions</th></tr>`;
    tbody.innerHTML = state.trains
      .map((t) => {
        const clsText = t.classes.length
          ? t.classes.map((c) => `${escapeHtml(c.class_code)} (${c.total_seats} seats, Rs ${Number(c.base_fare).toFixed(0)})`).join(" | ")
          : `<span class="muted">No classes configured</span>`;
        return `
          <tr>
            <td><strong>${escapeHtml(t.train_number)}</strong></td>
            <td>${escapeHtml(t.train_name)}<br><span class="badge badge-info">${escapeHtml(t.train_type)}</span></td>
            <td>${escapeHtml(t.source_code)} &rarr; ${escapeHtml(t.destination_code)}</td>
            <td>${escapeHtml(t.departure_time.slice(0, 5))} - ${escapeHtml(t.arrival_time.slice(0, 5))}</td>
            <td>${clsText}</td>
            <td class="actions-cell">
              <button type="button" class="btn btn-secondary btn-sm crud-edit" data-id="${t.train_id}">Edit</button>
              <button type="button" class="btn btn-danger btn-sm crud-del" data-id="${t.train_id}" data-label="${escapeHtml(t.train_number)}">Delete</button>
            </td>
          </tr>
        `;
      })
      .join("");
  } else if (entity === "schedules") {
    titleEl.textContent = "Train Schedules";
    addBtn.textContent = "+ Add Schedule";
    const rows = state.allSchedules||[];
    thead.innerHTML = `<tr><th>Train</th><th>Class</th><th>Journey Date</th><th>Available Seats</th><th>Status</th><th>Actions</th></tr>`;
    tbody.innerHTML = rows
      .map(
        (r) => `
        <tr>
          <td><strong>${escapeHtml(r.train_number)}</strong> ${escapeHtml(r.train_name)}</td>
          <td><span class="badge badge-info">${escapeHtml(r.class_code)}</span></td>
          <td>${escapeHtml(r.journey_date)}</td>
          <td>${r.available_seats} / ${r.total_seats}</td>
          <td>${statusBadge(r.status)}</td>
          <td class="actions-cell">
            <button type="button" class="btn btn-secondary btn-sm crud-edit" data-id="${r.schedule_id}">Edit</button>
            <button type="button" class="btn btn-danger btn-sm crud-del" data-id="${r.schedule_id}" data-label="${escapeHtml(r.train_number)} (${escapeHtml(r.journey_date)})">Delete</button>
          </td>
        </tr>
      `
      )
      .join("");
  } else if (entity === "passengers") {
    titleEl.textContent = "Registered Passengers";
    addBtn.textContent = "+ Add Passenger";
    thead.innerHTML = `<tr><th>ID</th><th>Full Name</th><th>Email</th><th>Phone</th><th>Age / Gender</th><th>Actions</th></tr>`;
    tbody.innerHTML = state.passengers
      .map(
        (p) => `
        <tr>
          <td>#${p.passenger_id}</td>
          <td><strong>${escapeHtml(p.full_name)}</strong></td>
          <td>${escapeHtml(p.email)}</td>
          <td>${escapeHtml(p.phone)}</td>
          <td>${p.age} / ${escapeHtml(p.gender)}</td>
          <td class="actions-cell">
            <button type="button" class="btn btn-secondary btn-sm crud-edit" data-id="${p.passenger_id}">Edit</button>
            <button type="button" class="btn btn-danger btn-sm crud-del" data-id="${p.passenger_id}" data-label="${escapeHtml(p.full_name)}">Delete</button>
          </td>
        </tr>
      `
      )
      .join("");
  }
  filterTable("crud-tbody","manage-search");
}

let activeCrudMode = null; // { entity, mode: 'create'|'edit'|'add-class', id }

function openCrudModal(mode, id = null) {
  const entity = state.activeEntity;
  activeCrudMode = { entity, mode, id };
  const dlg = document.getElementById("crud-dialog");
  const title = document.getElementById("crud-dialog-title");
  const fields = document.getElementById("crud-fields");
  document.getElementById("crud-form-error").hidden = true;

  const stationOpts = (selectedId) =>
    state.stations
      .map((s) => `<option value="${s.station_id}" ${Number(selectedId) === s.station_id ? "selected" : ""}>${escapeHtml(s.station_code)} - ${escapeHtml(s.station_name)}</option>`)
      .join("");

  if (mode === "add-class") {
    title.textContent = "Add Coach Class to Train";
    const trainOpts = state.trains
      .map((t) => `<option value="${t.train_id}">${escapeHtml(t.train_number)} - ${escapeHtml(t.train_name)}</option>`)
      .join("");
    fields.innerHTML = `
      <div class="field"><label for="cf-train-id">Train</label><select id="cf-train-id" required>${trainOpts}</select></div>
      <div class="field"><label for="cf-class-code">Class Code</label>
        <select id="cf-class-code" required>
          <option value="SL">SL</option><option value="3A">3A</option><option value="2A">2A</option><option value="1A">1A</option><option value="CC">CC</option>
        </select>
      </div>
      <div class="two-col">
        <div class="field"><label for="cf-total-seats">Total Seats</label><input type="number" id="cf-total-seats" min="1" value="72" required></div>
        <div class="field"><label for="cf-base-fare">Base Fare (Rs)</label><input type="number" id="cf-base-fare" min="1" step="0.01" value="1200" required></div>
      </div>
    `;
  } else if (entity === "stations") {
    const item = id ? state.stations.find((s) => s.station_id === id) : {};
    title.textContent = id ? "Edit Station" : "Add Station";
    fields.innerHTML = `
      <div class="field"><label for="cf-code">Station Code (e.g. LKO)</label><input type="text" id="cf-code" maxlength="10" value="${escapeHtml(item?.station_code || "")}" required></div>
      <div class="field"><label for="cf-name">Station Name</label><input type="text" id="cf-name" value="${escapeHtml(item?.station_name || "")}" required></div>
      <div class="two-col">
        <div class="field"><label for="cf-city">City</label><input type="text" id="cf-city" value="${escapeHtml(item?.city || "")}" required></div>
        <div class="field"><label for="cf-state">State</label><input type="text" id="cf-state" value="${escapeHtml(item?.state || "")}" required></div>
      </div>
    `;
  } else if (entity === "trains") {
    const item = id ? state.trains.find((t) => t.train_id === id) : {};
    title.textContent = id ? "Edit Train" : "Add Train";
    fields.innerHTML = `
      <div class="two-col">
        <div class="field"><label for="cf-tnum">Train Number</label><input type="text" id="cf-tnum" maxlength="10" value="${escapeHtml(item?.train_number || "")}" required></div>
        <div class="field"><label for="cf-ttype">Train Type</label>
          <select id="cf-ttype" required>
            ${["Rajdhani", "Shatabdi", "Express", "Superfast", "Local"]
              .map((tp) => `<option value="${tp}" ${item?.train_type === tp ? "selected" : ""}>${tp}</option>`)
              .join("")}
          </select>
        </div>
      </div>
      <div class="field"><label for="cf-tname">Train Name</label><input type="text" id="cf-tname" value="${escapeHtml(item?.train_name || "")}" required></div>
      <div class="two-col">
        <div class="field"><label for="cf-src">Source Station</label><select id="cf-src" required>${stationOpts(item?.source_station_id)}</select></div>
        <div class="field"><label for="cf-dst">Destination Station</label><select id="cf-dst" required>${stationOpts(item?.destination_station_id || state.stations[1]?.station_id)}</select></div>
      </div>
      <div class="two-col">
        <div class="field"><label for="cf-dep">Departure Time</label><input type="time" id="cf-dep" value="${escapeHtml((item?.departure_time || "08:00:00").slice(0, 5))}" required></div>
        <div class="field"><label for="cf-arr">Arrival Time</label><input type="time" id="cf-arr" value="${escapeHtml((item?.arrival_time || "14:00:00").slice(0, 5))}" required></div>
      </div>
    `;
  } else if (entity === "schedules") {
    if (id) {
      const item = state.allSchedules.find((s) => s.schedule_id === id);
      title.textContent = `Edit Schedule (${item.train_number} - ${item.class_code})`;
      fields.innerHTML = `
        <div class="field"><label for="cf-avail">Seats before temporary holds</label><input type="number" id="cf-avail" min="0" max="${item.total_seats}" value="${item.unreserved ?? item.available_seats}" required></div>
        <div class="field"><label for="cf-status">Schedule Status</label>
          <select id="cf-status" required>
            ${["Scheduled", "Delayed", "Cancelled"]
              .map((st) => `<option value="${st}" ${item.status === st ? "selected" : ""}>${st}</option>`)
              .join("")}
          </select>
        </div>
      `;
    } else {
      title.textContent = "Add Train Schedule";
      const trainsWithClasses = state.trains.filter((t) => t.classes.length > 0);
      if (!trainsWithClasses.length) {
        showAlert("Configure at least one class for a train before adding a schedule.");
        return;
      }
      const trainOpts = trainsWithClasses
        .map((t) => `<option value="${t.train_id}">${escapeHtml(t.train_number)} - ${escapeHtml(t.train_name)}</option>`)
        .join("");
      const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
      fields.innerHTML = `
        <div class="field"><label for="cf-sch-train">Train</label><select id="cf-sch-train" required>${trainOpts}</select></div>
        <div class="field"><label for="cf-sch-class">Coach Class</label><select id="cf-sch-class" required></select></div>
        <div class="field"><label for="cf-sch-date">Journey Date</label><input type="date" id="cf-sch-date" min="${new Date().toISOString().slice(0, 10)}" value="${tomorrow}" required></div>
      `;
      const syncClasses = () => {
        const tid = Number(document.getElementById("cf-sch-train").value);
        const tr = state.trains.find((t) => t.train_id === tid);
        document.getElementById("cf-sch-class").innerHTML = (tr?.classes || [])
          .map((c) => `<option value="${c.class_id}">${escapeHtml(c.class_code)} (${c.total_seats} seats, Rs ${Number(c.base_fare).toFixed(0)})</option>`)
          .join("");
      };
      setTimeout(() => {
        syncClasses();
        document.getElementById("cf-sch-train")?.addEventListener("change", syncClasses);
      }, 0);
    }
  } else if (entity === "passengers") {
    const item = id ? state.passengers.find((p) => p.passenger_id === id) : {};
    title.textContent = id ? "Edit Passenger" : "Add Passenger";
    fields.innerHTML = `
      <div class="field"><label for="cf-pname">Full Name</label><input type="text" id="cf-pname" value="${escapeHtml(item?.full_name || "")}" required></div>
      <div class="two-col">
        <div class="field"><label for="cf-pemail">Email</label><input type="email" id="cf-pemail" value="${escapeHtml(item?.email || "")}" required></div>
        <div class="field"><label for="cf-pphone">Phone</label><input type="tel" id="cf-pphone" value="${escapeHtml(item?.phone || "")}" required></div>
      </div>
      <div class="two-col">
        <div class="field"><label for="cf-page">Age</label><input type="number" id="cf-page" min="1" max="120" value="${escapeHtml(item?.age || 25)}" required></div>
        <div class="field"><label for="cf-pgender">Gender</label>
          <select id="cf-pgender" required>
            ${["Male", "Female", "Other"]
              .map((g) => `<option value="${g}" ${item?.gender === g ? "selected" : ""}>${g}</option>`)
              .join("")}
          </select>
        </div>
      </div>
    `;
  }

  dlg.showModal();
}

async function submitCrudForm(e) {
  e.preventDefault();
  const errBox = document.getElementById("crud-form-error");
  errBox.hidden = true;
  const { entity, mode, id } = activeCrudMode;

  try {
    if (mode === "add-class") {
      await apiFetch("/api/train-classes", {
        method: "POST",
        body: JSON.stringify({
          train_id: document.getElementById("cf-train-id").value,
          class_code: document.getElementById("cf-class-code").value,
          total_seats: document.getElementById("cf-total-seats").value,
          base_fare: document.getElementById("cf-base-fare").value,
        }),
      });
    } else if (entity === "stations") {
      const payload = {
        station_code: document.getElementById("cf-code").value,
        station_name: document.getElementById("cf-name").value,
        city: document.getElementById("cf-city").value,
        state: document.getElementById("cf-state").value,
      };
      await apiFetch(id ? `/api/stations/${id}` : "/api/stations", {
        method: id ? "PUT" : "POST",
        body: JSON.stringify(payload),
      });
    } else if (entity === "trains") {
      const payload = {
        train_number: document.getElementById("cf-tnum").value,
        train_name: document.getElementById("cf-tname").value,
        train_type: document.getElementById("cf-ttype").value,
        source_station_id: document.getElementById("cf-src").value,
        destination_station_id: document.getElementById("cf-dst").value,
        departure_time: document.getElementById("cf-dep").value,
        arrival_time: document.getElementById("cf-arr").value,
      };
      await apiFetch(id ? `/api/trains/${id}` : "/api/trains", {
        method: id ? "PUT" : "POST",
        body: JSON.stringify(payload),
      });
    } else if (entity === "schedules") {
      if (id) {
        await apiFetch(`/api/schedules/${id}`, {
          method: "PUT",
          body: JSON.stringify({
            available_seats: document.getElementById("cf-avail").value,
            status: document.getElementById("cf-status").value,
          }),
        });
      } else {
        await apiFetch("/api/schedules", {
          method: "POST",
          body: JSON.stringify({
            train_id: document.getElementById("cf-sch-train").value,
            class_id: document.getElementById("cf-sch-class").value,
            journey_date: document.getElementById("cf-sch-date").value,
          }),
        });
      }
    } else if (entity === "passengers") {
      const payload = {
        full_name: document.getElementById("cf-pname").value,
        email: document.getElementById("cf-pemail").value,
        phone: document.getElementById("cf-pphone").value,
        age: document.getElementById("cf-page").value,
        gender: document.getElementById("cf-pgender").value,
      };
      await apiFetch(id ? `/api/passengers/${id}` : "/api/passengers", {
        method: id ? "PUT" : "POST",
        body: JSON.stringify(payload),
      });
    }

    document.getElementById("crud-dialog").close();
    showAlert("Record saved successfully.", "success");
    await Promise.all([loadMasterData(), loadStats(), searchSchedules()]);
    await renderCrudTable();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.hidden = false;
  }
}

async function handleCrudDelete(id, label) {
  const entity = state.activeEntity;
  const ok = await confirmAction(
    `Delete ${entity.slice(0, -1)}?`,
    `Are you sure you want to delete "${label}"? Linked records must be removed first.`,
    "Delete"
  );
  if (!ok) return;

  try {
    await apiFetch(`/api/${entity}/${id}`, { method: "DELETE" });
    showAlert(`Deleted "${label}".`, "success");
    await Promise.all([loadMasterData(), loadStats(), searchSchedules()]);
    await renderCrudTable();
  } catch (err) {
    showAlert(err.message);
  }
}

// ---------------------------------------------------------------------------
// View 5: Live SQL Reports
// ---------------------------------------------------------------------------
async function loadReportQueries() {
  const list = await apiFetch("/api/reports/queries");
  state.reportQueries = list;
  const wrap = document.getElementById("sql-query-buttons");
  wrap.innerHTML = list
    .map(
      (q) => `
      <button type="button" class="sql-pick-btn" data-query-key="${escapeHtml(q.key)}">
        ${escapeHtml(reportLabel(q.title))}
      </button>
    `
    )
    .join("");
}

async function runReportQuery(key) {
  for (const btn of document.querySelectorAll(".sql-pick-btn")) {
    btn.classList.toggle("active", btn.dataset.queryKey === key);
  }
  try {
    const res = await apiFetch(`/api/reports/queries/${encodeURIComponent(key)}`);
    document.getElementById("sql-lab-output").hidden = false;
    document.getElementById("sql-lab-title").textContent = reportLabel(res.title);
    document.getElementById("sql-report-desc").textContent = res.description;
    document.getElementById("sql-lab-code").textContent = res.sql;

    const thead = document.getElementById("sql-lab-thead");
    const tbody = document.getElementById("sql-lab-tbody");
    thead.innerHTML = `<tr>${res.columns.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr>`;
    tbody.innerHTML = res.rows.length
      ? res.rows.map((row) => `<tr>${res.columns.map((c) => `<td>${escapeHtml(row[c])}</td>`).join("")}</tr>`).join("")
      : `<tr><td colspan="${res.columns.length || 1}" class="empty-cell">No matching records.</td></tr>`;
  } catch (err) {
    showAlert(err.message);
  }
}

// ---------------------------------------------------------------------------
// Navigation & Event Wiring
// ---------------------------------------------------------------------------
function switchView(viewName) {
  updateWorkspace(viewName);
  for (const btn of document.querySelectorAll(".nav-btn")) {
    if (btn.dataset.view === viewName) {
      btn.setAttribute("aria-current", "page");
    } else {
      btn.removeAttribute("aria-current");
    }
  }
  for (const sec of document.querySelectorAll(".view-section")) {
    sec.hidden = sec.id !== `view-${viewName}`;
  }
  if (viewName === "pnr") loadBookings(document.getElementById("booking-status-filter").value);
  if (viewName === "manage") renderCrudTable();
  if (viewName === "sqllab" && !state.reportQueries.length) loadReportQueries();
}

function resumeJourney() {
  const intent = new URLSearchParams(location.hash.slice(1));
  if (!intent.has("bookings") && !intent.has("pnr") && !intent.has("schedule")) return;
  history.replaceState(null, "", location.pathname);
  if (intent.has("bookings") || intent.has("pnr")) {
    switchView("pnr");
    const pnr = intent.get("pnr");
    if (pnr && /^[A-Z0-9]{1,12}$/i.test(pnr)) {
      document.getElementById("pnr-input").value = pnr;
      lookupPnr(pnr);
    }
    return;
  }

  // Recheck inventory after login, then open the existing confirmation dialog.
  const row = state.schedules.find(s => s.schedule_id === Number(intent.get("schedule")));
  const count = Number(intent.get("seats"));
  if (!row || !Number.isInteger(count) || count < 1 || count > 6 || row.available_seats < count ||
      row.status === "Cancelled" || hasDeparted(row)) {
    showAlert("That departure is no longer available. Please choose another train.");
    return;
  }
  document.getElementById("search-source").value = row.source_station_id;
  document.getElementById("search-dest").value = row.destination_station_id;
  document.getElementById("search-date").value = row.journey_date;
  document.getElementById("search-class").value = row.class_code;
  renderSchedulesTable([row]);
  openBookingDialog(row.schedule_id);
  document.getElementById("book-seats").value = count;
  updateBookingFare();
}

document.addEventListener("DOMContentLoaded", async () => {
  setupDialogLightDismiss();

  // Close buttons on dialogs
  for (const btn of document.querySelectorAll("[data-close-dialog]")) {
    btn.addEventListener("click", () => {
      document.getElementById(btn.dataset.closeDialog).close();
    });
  }

  document.getElementById("alert-close").addEventListener("click", hideAlert);

  // Navigation buttons
  for (const btn of document.querySelectorAll(".nav-btn")) {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  }
  for (const btn of document.querySelectorAll("[data-portal-view]")) {
    btn.addEventListener("click", () => {
      const view = document.getElementById(`view-${btn.dataset.portalView}`);
      switchView(btn.dataset.portalView);
      const behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
      view.scrollIntoView({ behavior, block: "start" });
      view.focus({ preventScroll: true });
    });
  }

  // Search form
  document.getElementById("search-trains-form").addEventListener("submit", (e) => {
    e.preventDefault();
    searchSchedules({
      source_id: document.getElementById("search-source").value,
      destination_id: document.getElementById("search-dest").value,
      journey_date: document.getElementById("search-date").value,
      class_code: document.getElementById("search-class").value,
    });
  });

  document.getElementById("reset-search-btn").addEventListener("click", () => {
    document.getElementById("search-trains-form").reset();
    searchSchedules();
  });

  // Schedules table -> Book button
  document.getElementById("schedules-tbody").addEventListener("click", (e) => {
    const btn = e.target.closest(".book-btn");
    if (btn) openBookingDialog(btn.dataset.scheduleId);
  });

  // Booking dialog events
  document.getElementById("book-passenger-mode")?.addEventListener("change", togglePassengerMode);
  document.getElementById("book-seats").addEventListener("input", updateBookingFare);
  document.getElementById("book-payment-mode").addEventListener("change", updateBookingFare);
  document.getElementById("booking-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = document.getElementById("booking-form-error");
    const submitBtn = document.getElementById("confirm-booking-btn");
    errBox.hidden = true;
    submitBtn.disabled = true;

    try {
      const mode = document.getElementById("book-passenger-mode")?.value;
      const body = {
        schedule_id: document.getElementById("book-schedule-id").value,
        seats_booked: document.getElementById("book-seats").value,
        payment_mode: document.getElementById("book-payment-mode").value,
      };
      if (mode === "existing") {
        body.passenger_id = document.getElementById("book-passenger-id").value;
      } else if (mode === "new") {
        body.new_passenger = {
          full_name: document.getElementById("new-p-name").value,
          age: document.getElementById("new-p-age").value,
          email: document.getElementById("new-p-email").value,
          phone: document.getElementById("new-p-phone").value,
          gender: document.getElementById("new-p-gender").value,
        };
      }

      const ticket = await apiFetch("/api/bookings", {
        method: "POST",
        body: JSON.stringify(body),
      });
      document.getElementById("booking-dialog").close();
      showAlert(`Ticket booked! PNR: ${ticket.pnr_number}`, "success");
      showTicketModal(ticket);
      await Promise.all([loadMasterData(), loadStats(), searchSchedules()]);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.hidden = false;
    } finally {
      submitBtn.disabled = false;
    }
  });

  document.getElementById("print-ticket-btn").addEventListener("click", () => window.print());

  // PNR view events
  document.getElementById("pnr-search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    lookupPnr(document.getElementById("pnr-input").value);
  });

  document.getElementById("pnr-result-box").addEventListener("click", (e) => {
    const cancelBtn = e.target.closest(".cancel-pnr-btn");
    if (cancelBtn) handleCancelPnr(cancelBtn.dataset.pnr);
  });

  document.getElementById("bookings-tbody").addEventListener("click", (e) => {
    const viewBtn = e.target.closest(".view-pnr-btn");
    const cancelBtn = e.target.closest(".cancel-pnr-btn");
    if (viewBtn) {
      document.getElementById("pnr-input").value = viewBtn.dataset.pnr;
      lookupPnr(viewBtn.dataset.pnr);
      document.getElementById("pnr-input").scrollIntoView({block:"center"});
    } else if (cancelBtn) {
      handleCancelPnr(cancelBtn.dataset.pnr);
    }
  });

  document.getElementById("booking-status-filter").addEventListener("change", (e) => {
    loadBookings(e.target.value);
  });

  if (isAdmin) {
    // CRUD events
    for (const btn of document.querySelectorAll(".subnav-btn")) {
      btn.addEventListener("click", () => {
        state.activeEntity = btn.dataset.entity;
        document.getElementById("manage-search").value="";
        for (const b of document.querySelectorAll(".subnav-btn")) {
          b.setAttribute("aria-pressed", String(b === btn));
        }
        renderCrudTable();
      });
    }

    document.getElementById("crud-add-btn").addEventListener("click", () => openCrudModal("create"));
    document.getElementById("crud-secondary-btn").addEventListener("click", () => openCrudModal("add-class"));
    document.getElementById("crud-form").addEventListener("submit", submitCrudForm);

    document.getElementById("crud-tbody").addEventListener("click", (e) => {
      const editBtn = e.target.closest(".crud-edit");
      const delBtn = e.target.closest(".crud-del");
      if (editBtn) openCrudModal("edit", Number(editBtn.dataset.id));
      if (delBtn) handleCrudDelete(Number(delBtn.dataset.id), delBtn.dataset.label);
    });

    // SQL Lab events
    document.getElementById("sql-query-buttons").addEventListener("click", (e) => {
      const btn = e.target.closest(".sql-pick-btn");
      if (btn) runReportQuery(btn.dataset.queryKey);
    });
  }

  // Initial load
  try {
    await refreshDesk();
    resumeJourney();
  } catch (err) {
    showAlert(err.message);
  }
});

window.addEventListener("pageshow", event => {
  if (event.persisted) location.reload();
});
