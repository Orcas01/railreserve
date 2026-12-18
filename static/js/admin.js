// Staff workspace. Shared dialogs and write operations live in app.js.
const staff = (id) => document.getElementById(id);
const sections = {
  schema: "Operations overview",
  book: "Book a ticket",
  pnr: "Bookings",
  manage: "Manage network",
  sqllab: "Reports",
};
const dateIST = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
const reportLabel = (value) => value.replace(/^\d+\.\s*/, "").replace(/\s*\(.*$/, "");
let workspace = "schema";

function updateWorkspace(name) {
  workspace = name;
  staff("workspace-name").textContent = sections[name];
  document.querySelector(".stats-grid").hidden = name !== "schema";
  document.title = sections[name] + " | RailReserve";
  if (name === "schema") paintBoard();
  window.scrollTo(0, 0);
}

async function refreshDesk() {
  const btn = staff("refresh-desk");
  if (btn.disabled) return;
  btn.disabled = true;
  btn.textContent = "Refreshing…";
  try {
    await Promise.all([checkDbStatus(), loadStats(), loadMasterData(), searchSchedules()]);
    if (workspace === "manage") await renderCrudTable();
    if (workspace === "pnr") await loadBookings(staff("booking-status-filter").value);
    if (workspace === "book") staff("search-trains-form").requestSubmit();
    if (workspace === "sqllab") document.querySelector(".sql-pick-btn.active")?.click();
    staff("ops-date").textContent =
      new Intl.DateTimeFormat("en-GB", {
        timeZone: "Asia/Kolkata",
        weekday: "long",
        day: "numeric",
        month: "short",
        year: "numeric",
      }).format(new Date()) + "  ·  IST";
  } catch (err) {
    showAlert(err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "↻ Refresh";
  }
}

function paintBoard() {
  const key = staff("board-filter").value;
  const needle = staff("board-search").value.trim().toLowerCase();
  const today = dateIST();
  const list = (state.allSchedules || []).filter((r) => {
    if (key === "upcoming" && (hasDeparted(r) || r.status === "Cancelled")) return false;
    if (key === "today" && r.journey_date !== today) return false;
    if (["delayed", "cancelled"].includes(key) && key !== r.status.toLowerCase()) return false;
    return [
      r.train_name,
      r.train_number,
      r.source_city,
      r.source_code,
      r.destination_code,
      r.destination_city,
      r.class_code,
    ]
      .join(" ")
      .toLowerCase()
      .includes(needle);
  });
  const rows = list.sort((a, b) => Number(hasDeparted(a)) - Number(hasDeparted(b)));
  staff("board-count").textContent = rows.length + " result" + (rows.length === 1 ? "" : "s");
  staff("ops-list").innerHTML =
    rows
      .map((r) => {
        const date = new Date(r.journey_date + "T12:00:00").toLocaleDateString("en-GB", {
          day: "numeric",
          month: "short",
        });
        const label = hasDeparted(r) && r.status !== "Cancelled" ? "Departed" : r.status;
        return `<article class="departure">
      <div class="dep-time"><strong>${escapeHtml(r.departure_time.slice(0, 5))}</strong><span>${date}</span></div>
      <div class="dep-info"><strong>${escapeHtml(r.train_name)}</strong>
        <span>${escapeHtml(r.train_number)} · ${escapeHtml(r.source_code)} → ${escapeHtml(r.destination_code)} · ${escapeHtml(r.class_code)}</span>
      </div>
      <div class="dep-cap"><b>${r.available_seats} / ${r.total_seats} free</b>
      <meter min="0" max="${r.total_seats}" value="${r.available_seats}" aria-label="Free seats"></meter></div>
      ${statusBadge(label)}<button class="btn btn-secondary btn-sm" data-amend="${r.schedule_id}" aria-label="Edit ${escapeHtml(r.train_name)} ${escapeHtml(r.class_code)} on ${date}">Edit</button>
      </article>`;
      })
      .join("") ||
    '<div class="board-empty"><strong>No matching departures</strong><p>Change the filter or add a departure above.</p></div>';
}

function filterTable(bodyId, searchId) {
  const body = staff(bodyId),
    term = staff(searchId).value.trim().toLowerCase();
  body.querySelector(".filter-empty")?.remove();
  let found = 0;
  const titles = [...body.closest("table").querySelectorAll("th")].map((c) => c.textContent);
  for (const row of body.rows) {
    if (row.querySelector(".empty-cell")) continue;
    [...row.cells].forEach((cell, i) => (cell.dataset.label = titles[i]));
    row.hidden = term !== "" && !row.textContent.toLowerCase().includes(term);
    if (!row.hidden) found++;
  }
  if (!found && !body.querySelector(".empty-cell"))
    body.insertAdjacentHTML(
      "beforeend",
      `<tr class="filter-empty"><td class="empty-cell" colspan="${titles.length}">No matching records.</td></tr>`,
    );
}

function selectEntity(entity) {
  document.querySelector('.subnav-btn[data-entity="' + entity + '"]').click();
}

staff("refresh-desk").onclick = refreshDesk;
staff("board-search").oninput = paintBoard;
staff("board-filter").onchange = paintBoard;
staff("manage-search").oninput = () => filterTable("crud-tbody", "manage-search");
staff("booking-search").oninput = () => filterTable("bookings-tbody", "booking-search");
staff("quick-pnr").onsubmit = (event) => {
  event.preventDefault();
  const code = event.target.elements.pnr.value.toUpperCase();
  switchView("pnr");
  staff("pnr-input").value = code;
  lookupPnr(code);
};
document.addEventListener("click", (event) => {
  const trigger = event.target.closest("[data-open],[data-manage],[data-create],[data-amend]");
  if (!trigger) return;
  const { open, manage, create, amend } = trigger.dataset;
  if (open) return switchView(open);
  if (manage) {
    selectEntity(manage);
    switchView("manage");
    staff("manage-search").focus();
    return;
  }
  if (!state.allSchedules) return showAlert("Wait for station records to load.");
  selectEntity(amend ? "schedules" : create === "class" ? "trains" : create);
  if (amend) openCrudModal("edit", Number(amend));
  else openCrudModal(create === "class" ? "add-class" : "create");
});
document.addEventListener("keydown", (event) => {
  if (
    event.defaultPrevented ||
    event.ctrlKey ||
    event.metaKey ||
    event.altKey ||
    document.querySelector("dialog[open]") ||
    event.target.closest("input,textarea,select,[contenteditable]")
  )
    return;
  if (event.key === "/") {
    const input = {
      schema: "board-search",
      manage: "manage-search",
      pnr: "booking-search",
      book: "search-source",
    }[workspace];
    if (input) {
      event.preventDefault();
      staff(input).focus();
    }
  }
});
const table = staff("schedules-tbody");
new MutationObserver(() => {
  for (const row of table.rows) {
    [...row.cells].forEach(
      (cell, i) =>
        (cell.dataset.label = [
          "Train",
          "Route",
          "Time",
          "Date",
          "Class",
          "Base fare",
          "Free seats",
          "Status",
          "Action",
        ][i]),
    );
  }
}).observe(table, { childList: true });

const mailDialog = staff("mail-settings");
const mailForm = staff("mail-form");
mailDialog.addEventListener("close", () => mailForm.reset());
async function mailSettings(body) {
  const connect = staff("connect"),
    remove = staff("disconnect"),
    status = staff("mail-state"),
    error = staff("mail-error");
  if (connect.disabled) return;
  connect.disabled = remove.disabled = true;
  error.hidden = true;
  status.textContent = body ? "Updating connection…" : "Checking connection…";
  try {
    const response = await fetch(
      "/api/admin/email",
      body
        ? {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-Admin-Token": document.querySelector(".rail [name=token]").value,
            },
            body: JSON.stringify(body),
          }
        : {},
    );
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "Unable to check the connection.");
    if (data.managed) {
      connect.hidden = remove.hidden = staff("mail-fields").hidden = true;
      status.textContent = "Email is managed through the server settings.";
      return;
    }
    status.textContent =
      data.message ||
      (data.address ? "Connected to " + data.address : "Connect Gmail to enable passenger signup.");
    staff("mail-fields").hidden = connect.hidden = false;
    remove.hidden = !data.address;
    connect.textContent = data.address ? "Update & send test" : "Connect & send test";
    staff("sender-address").value = data.address || "";
    staff("open-mail").firstChild.textContent = data.address ? "Email settings " : "Connect Gmail ";
  } catch (err) {
    error.hidden = false;
    error.textContent = err.message;
    status.textContent = "Settings unchanged.";
  } finally {
    staff("sender-secret").value = "";
    connect.disabled = remove.disabled = false;
  }
}
staff("open-mail").onclick = () => {
  mailDialog.showModal();
  mailSettings();
};
mailForm.onsubmit = (event) => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(mailForm));
  staff("sender-secret").value = "";
  mailSettings(body);
};
staff("disconnect").onclick = () => {
  if (window.confirm("Disconnect Gmail? New signups and recovery emails will pause."))
    mailSettings({ disconnect: true });
};
if (location.hash === "#email") staff("open-mail").click();
