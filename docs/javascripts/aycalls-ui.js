(function () {
  function initHeroVCStage() {
    const stage = document.querySelector(".ay-vc-stage");
    if (!stage || stage.dataset.ayBound === "1") return;
    stage.dataset.ayBound = "1";

    const statusEl = stage.querySelector("[data-ay-status]");
    const videoBtn = stage.querySelector('[data-ay-action="video"]');
    const micBtn = stage.querySelector('[data-ay-action="mic"]');
    const leaveBtn = stage.querySelector('[data-ay-action="leave"]');
    const filterPill = stage.querySelector('[data-ay-action="filter"]');
    const copyBtn = document.querySelector("[data-ay-copy]");

    const filters = [
      "DSP: NONE",
      "DSP: BASS_BOOST",
      "DSP: EIGHT_D",
      "DSP: NIGHTCORE",
      "DSP: KARAOKE"
    ];
    let filterIdx = 0;

    function updateStatus(text) {
      if (statusEl) statusEl.textContent = text;
    }

    if (videoBtn) {
      videoBtn.addEventListener("click", function () {
        const active = videoBtn.classList.toggle("is-active");
        stage.classList.toggle("has-video", active);
        if (leaveBtn) leaveBtn.classList.remove("is-ended");
        updateStatus(active ? "720p H.264 + 48 kHz Opus · Streaming" : "48 kHz Stereo Opus · Audio Live");
      });
    }

    if (micBtn) {
      micBtn.addEventListener("click", function () {
        const muted = micBtn.classList.toggle("is-muted");
        stage.classList.toggle("is-paused", muted);
        if (leaveBtn) leaveBtn.classList.remove("is-ended");
        updateStatus(muted ? "Paused · Silence frames active" : "48 kHz Stereo Opus · Live PCM");
      });
    }

    if (leaveBtn) {
      leaveBtn.addEventListener("click", function () {
        const ended = leaveBtn.classList.toggle("is-ended");
        if (ended) {
          stage.classList.add("is-paused");
          updateStatus("Disconnected · phone.leaveGroupCall clean");
        } else {
          stage.classList.remove("is-paused");
          if (micBtn) micBtn.classList.remove("is-muted");
          updateStatus("Reconnected · 1-RTT ICE · 77 ms");
        }
      });
    }

    if (filterPill) {
      filterPill.addEventListener("click", function () {
        filterIdx = (filterIdx + 1) % filters.length;
        filterPill.textContent = filters[filterIdx];
        updateStatus("Live NumPy " + filters[filterIdx] + " · 0 ms restart");
      });
    }

    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        const cmd = copyBtn.getAttribute("data-ay-copy") || 'pip install -U "aytgcalls[all]"';
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(cmd).then(function () {
            const label = copyBtn.querySelector("[data-ay-copy-label]");
            if (label) {
              const prev = label.textContent;
              label.textContent = "Copied!";
              setTimeout(function () {
                label.textContent = prev;
              }, 1400);
            }
          });
        }
      });
    }
  }

  if (typeof document$ !== "undefined" && document$.subscribe) {
    document$.subscribe(initHeroVCStage);
  } else {
    document.addEventListener("DOMContentLoaded", initHeroVCStage);
  }
})();
