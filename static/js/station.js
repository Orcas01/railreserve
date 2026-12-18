const menu = document.querySelector(".menu");
const navigation = document.querySelector("#navigation");
function setMenu(open) {
  menu.setAttribute("aria-expanded", open);
  navigation.classList.toggle("open", open);
}
menu.addEventListener("click", event => {
  const opening = !navigation.classList.contains("open");
  setMenu(opening);
  if (opening && event.detail === 0) navigation.querySelector("a").focus();
});
document.querySelector(".station-bar").addEventListener("focusout", event => {
  if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setMenu(false);
});
document.addEventListener("click", event => {
  if (!menu.contains(event.target)) setMenu(false);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && navigation.classList.contains("open")) {
    setMenu(false);
    menu.focus();
  }
});

const timeFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit"
});
function updateTime() {
  const time = timeFormat.format(new Date());
  document.querySelector("[data-ist]").textContent = time;
  const [hours, minutes] = time.split(":").map(Number);
  document.querySelector("#hours")?.setAttribute("transform", `rotate(${hours * 30 + minutes / 2} 50 50)`);
  document.querySelector("#minutes")?.setAttribute("transform", `rotate(${minutes * 6} 50 50)`);
}
updateTime();
setInterval(updateTime, 10000);

const stops = document.querySelector(".stops");
if (stops) {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const sections = [...navigation.querySelectorAll("[data-section]")];
  let pending = false;
  function fillTrack() {
    pending = false;
    if (!stops.isConnected || stops.closest("[hidden]")) return;
    const { top, height } = stops.getBoundingClientRect();
    const distance = Math.max(height * .85, 180);
    const progress = reduced.matches ? 1 : Math.min(1, Math.max(0, (innerHeight * .88 - top) / distance));
    stops.parentElement.style.setProperty("--progress", progress);
    [...stops.children].forEach((stop, i) => stop.classList.toggle("reached", progress >= i / 3));
    let active = sections[0];
    for (const link of sections) {
      const section = document.getElementById(link.dataset.section);
      if (section.getBoundingClientRect().top <= innerHeight * .32) active = link;
    }
    if (location.hash === "#pnr" && active.dataset.section === "help" &&
        document.querySelector("#pnr").getBoundingClientRect().bottom > 150) active = sections[2];
    for (const link of sections) {
      if (link === active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    pending = false;
  }
  function scheduleFill() {
    if (!pending) requestAnimationFrame(fillTrack);
    pending = true;
  }
  window.addEventListener("scroll", scheduleFill, { passive: true });
  window.addEventListener("resize", scheduleFill);
  window.addEventListener("hashchange", scheduleFill);
  new ResizeObserver(scheduleFill).observe(document.body);
  reduced.addEventListener("change", scheduleFill);
  fillTrack();
}
