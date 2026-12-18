function mountOffice(signal) {
  const counters = [...document.querySelectorAll(".counter")];
  const params = new URLSearchParams(location.search);
  const resetToken = new URLSearchParams(location.hash.slice(1)).get("reset");
  const subtitle = document.querySelector(".office-title p");
  const welcome = subtitle.textContent;
  function updatePurpose() {
    const intent = new URLSearchParams(location.hash.slice(1));
    subtitle.textContent = intent.has("schedule")
      ? "Sign in to finish booking."
      : intent.has("pnr")
        ? "Sign in to check your ticket."
        : intent.has("bookings")
          ? "Sign in to see your bookings."
          : welcome;
  }
  updatePurpose();
  window.addEventListener("hashchange", updatePurpose, { signal });
  const labels = {
    login: ["", "Log in", "Signing in…"],
    signup: ["Create your account", "Send OTP", "Sending OTP…"],
    "verify-code": ["Check your inbox", "Verify & sign in", "Creating account…"],
    forgot: ["Forgot password?", "Send reset link", "Sending…"],
    reset: ["Choose a new password", "Save password", "Saving…"],
  };

  // Keep the pending form only in this page, never in a cookie or browser storage.
  let pendingProfile, resendTimer;
  function countdown(form, seconds) {
    clearTimeout(resendTimer);
    const resend = form.querySelector(".resend");
    const deadline = Date.now() + seconds * 1000;
    function tick() {
      const left = Math.ceil((deadline - Date.now()) / 1000);
      resend.disabled = left > 0;
      resend.textContent = left > 0 ? "Resend in " + left + "s" : "Resend code";
      if (left > 0) resendTimer = setTimeout(tick, 1000);
    }
    tick();
  }
  signal?.addEventListener("abort", () => {
    clearTimeout(resendTimer);
    pendingProfile = null;
  });

  function reveal(form, show) {
    form.elements.password.type = show ? "text" : "password";
    form.querySelector(".reveal").setAttribute("aria-label", show ? "Hide password" : "Show password");
  }

  function message(form, text, success = false) {
    const result = form.querySelector(".result");
    result.textContent = text;
    result.classList.toggle("success", success);
  }

  function clearError(input) {
    input.removeAttribute("aria-invalid");
    const error = input.closest(".field")?.querySelector(".error");
    if (error) error.textContent = "";
  }

  function showMode(form, mode) {
    const editing = form.dataset.mode === "verify-code" && mode === "signup";
    const password = editing ? pendingProfile?.password : "";
    if (form.elements.otp && mode !== "verify-code") {
      clearTimeout(resendTimer);
      pendingProfile = null;
      form.querySelector(".otp-address").textContent = "";
    }
    form.dataset.mode = mode;
    if (form.elements.otp) form.elements.otp.value = "";
    form.querySelectorAll("[data-modes]").forEach((block) => {
      block.hidden = !block.dataset.modes.split(" ").includes(mode);
      block.querySelectorAll("input,select").forEach((input) => {
        input.disabled = block.hidden;
        clearError(input);
      });
    });
    const title = form.querySelector("h2");
    title.textContent = labels[mode][0];
    title.hidden = !title.textContent;
    form.querySelector(".submit").textContent = labels[mode][1];
    form.elements.password.value = password || "";
    form.elements.password.autocomplete = mode === "login" ? "current-password" : "new-password";
    form.elements.password.placeholder = mode === "login" ? "" : "At least 8 characters";
    reveal(form, false);
    message(form, "");
  }

  function selectCounter(selected, initial = false) {
    if (document.querySelector('form[aria-busy="true"]')) return;
    for (const counter of counters) {
      const active = counter === selected;
      const form = counter.querySelector("form");
      counter.classList.toggle("open", active);
      counter.querySelector(".sign").setAttribute("aria-expanded", active);
      counter.querySelector(".shutter").inert = active;
      form.inert = !active;
      if (!active) {
        if (form.dataset.mode === "verify-code") showMode(form, "signup");
        form.elements.password.value = "";
        reveal(form, false);
      }
    }
    if (!selected || initial) return;
    selected.querySelector("input:enabled:not([type=hidden])").focus({ preventScroll: true });
    if (matchMedia("(max-width:730px)").matches) selected.scrollIntoView({ block: "nearest" });
  }

  async function submit(form, resend = false) {
    const button = form.querySelector(".submit");
    if (button.disabled) return;
    const mode = form.dataset.mode;
    const endpoint =
      resend || mode === "signup" ? "send-code" : mode === "verify-code" ? "signup" : mode;
    let data = Object.fromEntries(new FormData(form));
    if (resend) data = { role: "passenger", email: pendingProfile.email };
    else if (mode === "verify-code") data = { ...pendingProfile, otp: data.otp };
    if (mode === "reset") data.token = resetToken;
    message(form, "");
    form.querySelectorAll("[aria-invalid]").forEach(clearError);
    button.disabled = true;
    form.setAttribute("aria-busy", "true");
    button.textContent = resend ? "Sending OTP…" : labels[mode][2];
    try {
      const response = await fetch("/api/auth/" + endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
        signal,
      });
      const result = await response.json();
      if (endpoint === "send-code" && (response.ok || result.code_pending)) {
        if (!resend) pendingProfile = data;
        showMode(form, "verify-code");
        form.querySelector(".otp-address").textContent = pendingProfile.email.trim();
        countdown(form, result.retry_after);
        if (resend) message(form, "Check your inbox for the latest code.", true);
        form.elements.otp.focus();
      } else if (!response.ok) {
        if (resend && result.retry_after) countdown(form, result.retry_after);
        const input = form.elements.namedItem(result.field);
        if (mode === "verify-code" && input?.disabled) showMode(form, "signup");
        if (input && !input.disabled && input.type !== "hidden") {
          input.setAttribute("aria-invalid", "true");
          input.closest(".field").querySelector(".error").textContent = result.error;
          input.focus();
        } else {
          message(form, result.error);
        }
      } else if (result.redirect) {
        pendingProfile = null;
        clearTimeout(resendTimer);
        // Only transfer a booking intent. Never accept an arbitrary redirect URL.
        const intent = /^#(bookings|pnr=[A-Za-z0-9]{1,12}|schedule=\d+&seats=[1-6])$/.test(
          location.hash,
        );
        const mailSettings = data.role === "admin" && location.hash === "#email";
        location.replace(result.redirect + (intent || mailSettings ? location.hash : ""));
        return;
      } else {
        if (mode === "reset") {
          history.replaceState(null, "", location.pathname + location.search);
          showMode(form, "login");
          form.elements.email.focus();
        }
        message(form, result.message, true);
      }
    } catch {
      message(form, "Could not reach the ticket office. Check your connection and try again.");
    }
    button.disabled = false;
    form.setAttribute("aria-busy", "false");
    button.textContent = labels[form.dataset.mode][1];
  }

  for (const counter of counters) {
    const form = counter.querySelector("form");
    const selected = counter.dataset.counter === params.get("counter");
    const signup = selected && form.elements.otp && params.get("mode") === "signup";
    showMode(form, resetToken && selected ? "reset" : signup ? "signup" : "login");
    counter.querySelector(".sign").addEventListener("click", () => {
      selectCounter(counter.classList.contains("open") ? null : counter);
    });
    counter.querySelector(".shutter").addEventListener("click", () => selectCounter(counter));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(form);
    });
    const resend = form.querySelector(".resend");
    if (resend) resend.addEventListener("click", () => submit(form, true));
    form.addEventListener("input", (event) => clearError(event.target));
    form
      .querySelector(".reveal")
      .addEventListener("click", () => reveal(form, form.elements.password.type === "password"));
    form.querySelectorAll("[data-switch]").forEach((link) =>
      link.addEventListener("click", () => {
        if (form.getAttribute("aria-busy") === "true") return;
        showMode(form, link.dataset.switch === "edit" ? "signup" : link.dataset.switch);
        form.querySelector("input:enabled:not([type=hidden])").focus();
      }),
    );
    if (selected) selectCounter(counter, true);
  }
}
if (document.body.classList.contains("office")) mountOffice();
