(() => {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const skip = document.querySelector("#skip");
  const hero = document.querySelector(".hero");
  const main = document.querySelector("#main");
  let target, audio, office, controller, origin, animation;

  // Start in the click handler so browsers can unlock audio. The horn notes
  // bend down in pitch as they pass. A filtered noise layer follows the wheels.
  function soundDeparture() {
    if (!window.AudioContext) return;
    try {
      audio ??= new AudioContext();
      audio.resume().catch(() => {});
      const start = audio.currentTime;
      const master = audio.createGain();
      master.gain.value = .42;
      master.connect(audio.destination);
      const pan = audio.createStereoPanner();
      pan.pan.setValueAtTime(.35, start);
      pan.pan.linearRampToValueAtTime(-.75, start + 1.42);
      pan.connect(master);

      for (const pitch of [311, 392, 466]) {
        const horn = audio.createOscillator();
        const gain = audio.createGain();
        horn.type = "triangle";
        horn.frequency.setValueAtTime(pitch, start);
        horn.frequency.setValueAtTime(pitch, start + .5);
        horn.frequency.linearRampToValueAtTime(pitch * .91, start + 1.02);
        gain.gain.setValueAtTime(0, start);
        gain.gain.linearRampToValueAtTime(.11, start + .09);
        gain.gain.setValueAtTime(.09, start + .36);
        gain.gain.exponentialRampToValueAtTime(.0001, start + 1.04);
        horn.connect(gain).connect(pan);
        horn.start(start);
        horn.stop(start + 1.06);
      }
      const wind = audio.createBufferSource();
      wind.buffer = audio.createBuffer(1, Math.ceil(audio.sampleRate * 1.66), audio.sampleRate);
      const noise = wind.buffer.getChannelData(0);
      for (let i = 0; i < noise.length; i++) noise[i] = 2 * Math.random() - 1;
      const filter = audio.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.setValueAtTime(190, start);
      filter.frequency.exponentialRampToValueAtTime(1700, start + 1);
      filter.frequency.exponentialRampToValueAtTime(230, start + 1.58);
      const level = audio.createGain();
      level.gain.setValueAtTime(0, start);
      level.gain.linearRampToValueAtTime(.7, start + .98);
      level.gain.linearRampToValueAtTime(0, start + 1.6);
      wind.connect(filter).connect(level).connect(pan);
      const wheels = audio.createGain();
      wheels.gain.value = 0;
      for (const hit of [.35, .46, .72, .81, .99, 1.06, 1.19, 1.24, 1.33, 1.37, 1.45, 1.48]) {
        wheels.gain.setValueAtTime(.095, start + hit);
        wheels.gain.exponentialRampToValueAtTime(.0001, start + hit + .028);
      }
      wind.connect(wheels).connect(pan);
      wind.start(start);
    } catch { /* Unavailable audio must never interrupt navigation. */ }
  }

  function stopAudio() {
    audio?.close().catch(() => {});
    audio = null;
  }

  // The office uses exactly the same server-rendered form as a direct /login.
  const title = document.title;
  const footer = document.querySelector("footer");
  const login = document.querySelector("a.login");
  const links = [...navigation.querySelectorAll("[data-section]")];
  const back = document.createElement("a");
  back.href = "/";
  back.className = "back";
  back.textContent = "← Home";
  const gantry = new Image();
  gantry.src = "/static/assets/gantry.svg";
  const ready = Promise.allSettled([gantry.decode(), ...[400,700,800].map(weight =>
    document.fonts.load(weight + ' 18px "' + (weight === 800 ? 'Barlow Condensed' : 'Atkinson Hyperlegible') + '"')),
    document.fonts.load('700 24px "Barlow Condensed"')]);

  function renderRoute() {
    const entering = location.pathname === "/login";
    if (entering === Boolean(office)) return;
    setMenu(false);
    main.hidden = footer.hidden = entering;
    main.id = entering ? "landing-main" : "main";
    document.body.classList.toggle("office", entering);
    document.title = entering ? "Ticket office | RailReserve" : title;
    for (const link of links) {
      link.removeAttribute("aria-current");
      const first = link.dataset.section === "main";
      link.href = entering ? "/#" + (first ? "plan" : link.dataset.section) : "#" + link.dataset.section;
      if (first) link.textContent = entering ? "Find trains" : "Home";
    }
    if (entering) {
      login.replaceWith(back);
      controller = new AbortController();
      office = document.querySelector("#arrival").content.firstElementChild.cloneNode(true);
      main.after(office);
      mountOffice(controller.signal);
      updateTime();
      window.scrollTo({top:0, behavior:"instant"});
    } else {
      controller.abort();
      office.remove();
      office = null;
      back.replaceWith(login);
      window.scrollTo({top:origin?.y || 0, behavior:"instant"});
      origin?.link.focus({preventScroll:true});
    }
  }

  function commit() {
    if (!target || office) return;
    history.pushState({office:true}, "", target);
    renderRoute();
  }

  const platformSpace = document.createElement("div");
  platformSpace.setAttribute("aria-hidden","true");

  function cleanup() {
    stopAudio();
    animation?.cancel();
    animation = null;
    hero.querySelector(".coaches").getAnimations().forEach(a => a.cancel());
    hero.classList.remove("in-transit");
    if (platformSpace.isConnected) platformSpace.replaceWith(hero);
    document.body.classList.remove("leaving");
    hero.inert = false;
    skip.hidden = true;
    target = null;
    office?.focus({preventScroll:true});
  }

  function finish() {
    if (!target) return;
    commit();
    cleanup();
  }

  async function depart(link) {
    if (target) return;
    origin = {link, y:scrollY};
    target = link.href;
    setMenu(false);
    if (reduced.matches) {
      animation = document.body.animate([{opacity:1},{opacity:0}], {duration:120, fill:"both"});
      animation.onfinish = finish;
      return;
    }
    // Unlock Web Audio during the user gesture.
    try { audio = new AudioContext(); } catch { /* optional audio */ }
    skip.hidden = false;
    skip.focus({preventScroll:true});
    const start = origin;
    await ready;
    if (!target || start !== origin) return;
    soundDeparture();
    document.body.classList.add("leaving");
    // Keep the planner below the original hero while the train is fixed in front.
    platformSpace.style.height = hero.offsetHeight + "px";
    hero.replaceWith(platformSpace);
    document.body.append(hero);
    window.scrollTo({top:0,behavior:"instant"});
    hero.classList.add("in-transit");
    hero.inert = true;
    const train = hero.querySelector(".train");
    const coaches = train.querySelector(".coaches");
    const box = train.getBoundingClientRect();
    // Align the first solid coach (x=620..2200, y=0..334) with the viewport.
    // Coordinates are in the original 1440 x 660 station drawing.
    const unit = box.width / 1440;
    const scale = Math.max(innerWidth / 1150, innerHeight / 288);
    const x = innerWidth / 2 - (box.left + 970 * unit);
    const y = innerHeight / 2 - (box.top + 360 * unit) + 51 * scale;
    const at = pos => "translate(" + (x - pos * scale) + "px," + y + "px) scale(" + scale / unit + ")";
    const timing = {duration:1520, delay:130, fill:"both"};
    coaches.animate([
      {transform:getComputedStyle(coaches).transform, offset:0},
      {transform:getComputedStyle(coaches).transform, offset:.4},
      {transform:"none", offset:.72}
    ], timing);
    animation = train.animate([
      {transform:"translate(0px,0px) scale(1)", easing:"cubic-bezier(.56,0,.84,.56)"},
      {transform:"translate(" + (-box.width*.33) + "px,0px) scale(1.42)", offset:.42, easing:"cubic-bezier(.43,.15,.67,.53)"},
      {transform:at(1400), offset:.72},
      {transform:at(3900 + innerWidth/scale), offset:1}
    ], timing);
    const flight = animation;
    function checkCoverage() {
      if (animation !== flight) return;
      if (flight.effect.getComputedTiming().progress >= .72) commit();
      else requestAnimationFrame(checkCoverage);
    }
    requestAnimationFrame(checkCoverage);
    flight.onfinish = finish;
  }

  skip.addEventListener("click", finish);
  document.addEventListener("keydown", event => {
    if (!target) return;
    if (event.key === "Escape") finish();
    if (event.key === "Tab") { event.preventDefault(); skip.focus(); }
  });
  reduced.addEventListener("change", finish);
  window.addEventListener("popstate", () => {
    if (target) cleanup();
    renderRoute();
  });
  window.addEventListener("pagehide", () => { if (target) cleanup(); });
  document.addEventListener("click", event => {
    const link = event.target.closest('a');
    if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey ||
        event.shiftKey || event.altKey || link.origin !== location.origin) return;
    if (target) {
      event.preventDefault();
      return;
    }
    if (link === back && history.state?.office) {
      event.preventDefault();
      history.back();
    } else if (!office && link.pathname === "/login") {
      event.preventDefault();
      depart(link);
    }
  });
})();
