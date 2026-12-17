(() => {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const skip = document.querySelector("#skip");
  const hero = document.querySelector(".hero");
  const main = document.querySelector("#main");
  let timer, target, audio, navigating = false;

  // Start in the click handler so browsers can unlock audio. The horn notes
  // bend down in pitch as they pass. A filtered noise layer follows the wheels.
  function soundDeparture() {
    if (!window.AudioContext) return;
    try {
      audio = new AudioContext();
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

  // Keep the train under the sticky header even if a previous anchor scroll
  // finishes after Login was clicked. Preserve the page position for Back.
  function alignPlatform() {
    main.style.setProperty("--scroll-offset", scrollY + "px");
  }

  function cleanUp() {
    clearTimeout(timer);
    stopAudio();
    document.body.classList.remove("leaving", "fade");
    document.querySelector(".arrival")?.remove();
    window.removeEventListener("scroll", alignPlatform);
    main.style.removeProperty("--scroll-offset");
    skip.hidden = true;
    navigating = false;
    target = null;
  }

  function finish() {
    if (!target || navigating) return;
    navigating = true;
    clearTimeout(timer);
    stopAudio();
    location.assign(target);
  }

  skip.addEventListener("click", finish);
  document.addEventListener("keydown", event => {
    if (!target) return;
    if (event.key === "Escape") finish();
    if (event.key === "Tab") {
      event.preventDefault();
      skip.focus();
    }
  });
  reduced.addEventListener("change", finish);
  window.addEventListener("pagehide", cleanUp);
  window.addEventListener("pageshow", event => { if (event.persisted) cleanUp(); });

  for (const link of document.querySelectorAll("[data-depart]")) {
    link.addEventListener("click", event => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
          link.pathname !== "/login") return;
      event.preventDefault();
      if (target) return;
      target = link.href;
      if (reduced.matches) {
        document.body.classList.add("fade");
        timer = setTimeout(finish, 140);
        return;
      }
      // Leave the same train in the foreground while the office appears behind it.
      hero.after(document.querySelector("#arrival").content.cloneNode(true));
      updateTime();
      window.scrollTo({top:scrollY, behavior:"instant"});
      alignPlatform();
      window.addEventListener("scroll", alignPlatform, {passive:true});
      document.body.classList.add("leaving");
      skip.hidden = false;
      skip.focus({preventScroll:true});
      timer = setTimeout(finish, 1660);
      soundDeparture();
    });
  }
})();
