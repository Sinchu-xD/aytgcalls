(function () {
  var FILE_SNIPPETS = {
    "bot.py": {
      terminal: "[aytgcalls 0.7.0] PyAV first frame: 2.23 ms · 1-RTT ICE: 77.1 ms · yt_fast: 199 ms",
      lines: [
        '<span class="k">from</span> <span class="n">aytgcalls</span> <span class="k">import</span> AyClient, AyCreds, VideoQuality, install_fast_loop',
        '',
        'install_fast_loop()  <span class="c"># uvloop + 48 kHz Opus engine</span>',
        'app = AyClient(AyCreds.from_env(), bot=bot_client)',
        '<span class="k">await</span> app.start()',
        '',
        '<span class="c"># Local MP3, YouTube search/URL, JioSaavn, HTTPS or TG Message</span>',
        '<span class="k">await</span> app.play(-1001234567890, <span class="s">"yt:Kesariya"</span>)',
        '<span class="k">await</span> app.play_video(-1001234567890, <span class="s">"cover.jpg"</span>, quality=VideoQuality.HD_720p)',
        '<span class="k">await</span> app.seek(-1001234567890, 45.0)',
        '<span class="k">await</span> app.skip(-1001234567890)'
      ]
    },
    "dsp_effects.py": {
      terminal: "[NumPy DSP] Active preset: EIGHT_D · 0 ms latency · 0 FFmpeg restarts",
      lines: [
        '<span class="k">from</span> <span class="n">aytgcalls</span> <span class="k">import</span> AudioFilter',
        '',
        '<span class="c"># Switch live DSP effects mid-song on every 20 ms stereo frame</span>',
        '<span class="k">await</span> app.set_filter(chat_id, AudioFilter.BASS_BOOST)',
        '<span class="k">await</span> app.set_filter(chat_id, AudioFilter.EIGHT_D)',
        '<span class="k">await</span> app.set_filter(chat_id, AudioFilter.NIGHTCORE)',
        '<span class="k">await</span> app.set_filter(chat_id, AudioFilter.KARAOKE)',
        '<span class="k">await</span> app.set_volume(chat_id, 135)  <span class="c"># vectorized 0-200% gain</span>'
      ]
    },
    "channel_live.py": {
      terminal: "[Layer 234] Joined as Channel @MyRadio · Live stats & invites active",
      lines: [
        '<span class="c"># Broadcast straight into a Channel Live Stream or /chplay linked chat</span>',
        '<span class="k">await</span> app.play(channel_id, <span class="s">"saavn:Tum Hi Ho"</span>, join_as=<span class="s">"channel"</span>, auto_start=<span class="k">True</span>)',
        '<span class="k">await</span> app.send_call_message(channel_id, <span class="s">"Now playing HD stereo!"</span>)',
        '<span class="k">await</span> app.raise_hand(channel_id, raise_hand=<span class="k">True</span>)',
        'link = <span class="k">await</span> app.export_invite(channel_id, can_self_unmute=<span class="k">True</span>)',
        'stats = <span class="k">await</span> app.get_stats(channel_id)'
      ]
    },
    "migrate.py": {
      terminal: "[Migration] Zero C++ glue · Drop-in async call lifecycle",
      lines: [
        '<span class="c"># Before (py-tgcalls)               -> After (aytgcalls)</span>',
        '<span class="c"># PyTgCalls(app)                    -> AyFac(app, bot=bot)</span>',
        '<span class="c"># call_py.play(c, MediaStream(...)) -> calls.play(c, "yt:Alone")</span>',
        '<span class="c"># call_py.pause_stream(c)           -> calls.pause(c)</span>',
        '<span class="c"># call_py.change_volume_call(c, 80) -> calls.set_volume(c, 80)</span>',
        '<span class="c"># call_py.leave_call(c)             -> calls.leave(c)</span>',
        '<span class="k">from</span> <span class="n">aytgcalls</span> <span class="k">import</span> AyFac',
        'calls = AyFac(user_client, bot=bot_client)',
        '<span class="k">await</span> calls.play(chat_id, <span class="s">"song.mp3"</span>)'
      ]
    }
  };

  function runSplashIntro(force) {
    var splash = document.getElementById("ay-splash");
    if (!splash) return;
    var key = "aytgcalls_splash_seen";
    if (!force && sessionStorage.getItem(key) === "1") {
      splash.remove();
      document.body.classList.remove("ay-splashing");
      return;
    }
    sessionStorage.setItem(key, "1");
    document.body.classList.add("ay-splashing");
    splash.classList.remove("is-hidden", "is-leaving");
    splash.style.display = "flex";

    var timer = setTimeout(closeSplash, 1650);
    function closeSplash() {
      clearTimeout(timer);
      splash.classList.add("is-leaving");
      setTimeout(function () {
        splash.classList.add("is-hidden");
        splash.style.display = "none";
        document.body.classList.remove("ay-splashing");
      }, 380);
    }
    splash.addEventListener("click", closeSplash, { once: true });
  }

  function initAuroraCanvas() {
    var canvas = document.getElementById("ay-aurora-canvas");
    if (!canvas || canvas.dataset.ayBound === "1") return;
    canvas.dataset.ayBound = "1";
    var ctx = canvas.getContext("2d");
    if (!ctx) return;

    var w = 0, h = 0, rafId = 0, pointerX = 0.5, pointerY = 0.4;
    var nodes = [];
    for (var i = 0; i < 48; i++) {
      nodes.push({
        x: Math.random(),
        y: Math.random(),
        vx: (Math.random() - 0.5) * 0.00045,
        vy: (Math.random() - 0.5) * 0.00045,
        r: 1.2 + Math.random() * 2.2
      });
    }

    function resize() {
      var rect = canvas.parentElement.getBoundingClientRect();
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = rect.width;
      h = rect.height;
      canvas.width = Math.max(1, Math.floor(w * dpr));
      canvas.height = Math.max(1, Math.floor(h * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    canvas.parentElement.addEventListener("mousemove", function (e) {
      var rect = canvas.parentElement.getBoundingClientRect();
      pointerX = (e.clientX - rect.left) / Math.max(1, rect.width);
      pointerY = (e.clientY - rect.top) / Math.max(1, rect.height);
    });

    window.addEventListener("resize", resize);
    resize();

    var t = 0;
    function draw() {
      if (!document.body.contains(canvas)) {
        cancelAnimationFrame(rafId);
        return;
      }
      t += 0.015;
      ctx.clearRect(0, 0, w, h);

      // Subtle glowing audio-wave ribbon in background
      for (var wave = 0; wave < 2; wave++) {
        ctx.beginPath();
        var baseY = h * (wave === 0 ? 0.44 : 0.50);
        for (var x = 0; x <= w; x += 18) {
          var norm = x / Math.max(1, w);
          var amp = (wave === 0 ? 26 : 18) * Math.sin(norm * Math.PI);
          var y = baseY + Math.sin(norm * 8 + t * (wave === 0 ? 1.5 : -1.2)) * amp;
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = wave === 0 ? "rgba(56, 189, 248, 0.16)" : "rgba(129, 140, 248, 0.14)";
        ctx.lineWidth = 1.6;
        ctx.stroke();
      }

      // Particle constellation
      for (var i = 0; i < nodes.length; i++) {
        var a = nodes[i];
        a.x += a.vx;
        a.y += a.vy;
        if (a.x < 0 || a.x > 1) a.vx *= -1;
        if (a.y < 0 || a.y > 1) a.vy *= -1;
        var ax = a.x * w + (pointerX - 0.5) * 18;
        var ay = a.y * h + (pointerY - 0.5) * 14;

        ctx.beginPath();
        ctx.arc(ax, ay, a.r, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(125, 211, 252, 0.45)";
        ctx.fill();

        for (var j = i + 1; j < nodes.length; j++) {
          var b = nodes[j];
          var bx = b.x * w + (pointerX - 0.5) * 18;
          var by = b.y * h + (pointerY - 0.5) * 14;
          var dist = Math.hypot(ax - bx, ay - by);
          if (dist < 135) {
            ctx.beginPath();
            ctx.moveTo(ax, ay);
            ctx.lineTo(bx, by);
            ctx.strokeStyle = "rgba(99, 102, 241," + ((1 - dist / 135) * 0.18).toFixed(3) + ")";
            ctx.lineWidth = 1;
            ctx.stroke();
          }
        }
      }
      rafId = requestAnimationFrame(draw);
    }
    draw();
  }

  function initDspVisualizer() {
    var canvas = document.getElementById("ay-dsp-canvas");
    if (!canvas || canvas.dataset.ayBound === "1") return;
    canvas.dataset.ayBound = "1";
    var ctx = canvas.getContext("2d");
    if (!ctx) return;

    var mode = "BASS_BOOST";
    var buttons = document.querySelectorAll("[data-ay-dsp]");
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        buttons.forEach(function (b) { b.classList.remove("is-active"); });
        btn.classList.add("is-active");
        mode = btn.getAttribute("data-ay-dsp") || "NONE";
      });
    });

    function resize() {
      var rect = canvas.getBoundingClientRect();
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.floor(rect.width * dpr));
      canvas.height = Math.max(1, Math.floor(rect.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    window.addEventListener("resize", resize);
    resize();

    var phase = 0;
    function frame() {
      if (!document.body.contains(canvas)) return;
      var w = canvas.clientWidth || 400;
      var h = canvas.clientHeight || 150;
      var speed = mode === "NIGHTCORE" ? 0.11 : mode === "SOFT" ? 0.035 : 0.06;
      phase += speed;
      ctx.clearRect(0, 0, w, h);

      var bars = 40;
      var gap = 4;
      var barW = Math.max(3, (w - gap * (bars - 1)) / bars);
      for (var i = 0; i < bars; i++) {
        var u = i / bars;
        var val = 0.35 + 0.3 * Math.sin(phase * 1.4 + u * 7.2) + 0.2 * Math.cos(phase * 0.9 - u * 11);
        if (mode === "BASS_BOOST") val *= (u < 0.3 ? 1.55 : 0.72);
        else if (mode === "TREBLE_BOOST") val *= (u > 0.6 ? 1.5 : 0.7);
        else if (mode === "EIGHT_D") val *= 0.55 + 0.75 * Math.abs(Math.sin(phase * 0.65 + u * 2.4));
        else if (mode === "KARAOKE") val *= (u > 0.32 && u < 0.68) ? 0.42 : 1.15;
        else if (mode === "SOFT") val *= 0.68;
        else if (mode === "NIGHTCORE") val *= 1.18;

        val = Math.max(0.1, Math.min(0.95, val));
        var bh = val * (h - 24);
        var x = i * (barW + gap);
        var y = (h - bh) / 2;

        var grad = ctx.createLinearGradient(x, y, x, y + bh);
        grad.addColorStop(0, "#38BDF8");
        grad.addColorStop(0.5, "#818CF8");
        grad.addColorStop(1, "#F472B6");
        ctx.fillStyle = grad;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x, y, barW, bh, 4);
        else ctx.rect(x, y, barW, bh);
        ctx.fill();
      }
      requestAnimationFrame(frame);
    }
    frame();
  }

  function initHomeInteractive() {
    if (document.querySelector(".ay-cosmic-hero")) {
      document.body.classList.add("ay-is-home");
    } else {
      document.body.classList.remove("ay-is-home");
    }

    runSplashIntro(false);
    initAuroraCanvas();
    initDspVisualizer();

    var replayBtn = document.getElementById("ay-replay-splash");
    if (replayBtn && replayBtn.dataset.ayBound !== "1") {
      replayBtn.dataset.ayBound = "1";
      replayBtn.addEventListener("click", function () {
        var splash = document.getElementById("ay-splash");
        if (splash) {
          document.body.appendChild(splash);
          runSplashIntro(true);
        }
      });
    }

    // Hero VC pill controls
    var stage = document.querySelector(".ay-vc-stage");
    if (stage && stage.dataset.ayBound !== "1") {
      stage.dataset.ayBound = "1";
      var statusEl = stage.querySelector("[data-ay-status]");
      var videoBtn = stage.querySelector('[data-ay-action="video"]');
      var micBtn = stage.querySelector('[data-ay-action="mic"]');
      var leaveBtn = stage.querySelector('[data-ay-action="leave"]');
      var filterPill = stage.querySelector('[data-ay-action="filter"]');
      var filters = ["DSP: NONE", "DSP: BASS_BOOST", "DSP: EIGHT_D", "DSP: NIGHTCORE", "DSP: KARAOKE"];
      var idx = 0;

      if (videoBtn) {
        videoBtn.addEventListener("click", function () {
          var active = videoBtn.classList.toggle("is-active");
          stage.classList.toggle("has-video", active);
          if (leaveBtn) leaveBtn.classList.remove("is-ended");
          if (statusEl) statusEl.textContent = active ? "720p H.264 + 48 kHz Opus · Streaming" : "48 kHz Stereo Opus · Live PCM";
        });
      }
      if (micBtn) {
        micBtn.addEventListener("click", function () {
          var muted = micBtn.classList.toggle("is-muted");
          stage.classList.toggle("is-paused", muted);
          if (leaveBtn) leaveBtn.classList.remove("is-ended");
          if (statusEl) statusEl.textContent = muted ? "Paused · Silence frames active" : "48 kHz Stereo Opus · Live PCM";
        });
      }
      if (leaveBtn) {
        leaveBtn.addEventListener("click", function () {
          var ended = leaveBtn.classList.toggle("is-ended");
          stage.classList.toggle("is-paused", ended);
          if (!ended && micBtn) micBtn.classList.remove("is-muted");
          if (statusEl) statusEl.textContent = ended ? "Disconnected · phone.leaveGroupCall clean" : "Reconnected · 1-RTT ICE · 77 ms";
        });
      }
      if (filterPill) {
        filterPill.addEventListener("click", function () {
          idx = (idx + 1) % filters.length;
          filterPill.textContent = filters[idx];
          if (statusEl) statusEl.textContent = "Live NumPy " + filters[idx] + " · 0 ms restart";
        });
      }
    }

    // VS Code mockup file switcher
    var vscode = document.querySelector(".ay-vscode");
    if (vscode && vscode.dataset.ayBound !== "1") {
      vscode.dataset.ayBound = "1";
      var codeTarget = vscode.querySelector("[data-ay-vsc-code]");
      var tabTitle = vscode.querySelector("[data-ay-vsc-tab]");
      var termOut = vscode.querySelector("[data-ay-vsc-term]");
      var files = vscode.querySelectorAll("[data-ay-vsc-file]");

      function loadFile(name) {
        var item = FILE_SNIPPETS[name];
        if (!item) return;
        files.forEach(function (el) {
          el.classList.toggle("is-active", el.getAttribute("data-ay-vsc-file") === name);
        });
        if (tabTitle) tabTitle.textContent = name;
        if (termOut) termOut.textContent = item.terminal;
        if (codeTarget) {
          codeTarget.innerHTML = item.lines
            .map(function (line, i) {
              return '<div class="ay-vsc-line"><span class="ay-ln">' + (i + 1) + '</span><span>' + (line || "&nbsp;") + "</span></div>";
            })
            .join("");
        }
      }

      files.forEach(function (btn) {
        btn.addEventListener("click", function () {
          loadFile(btn.getAttribute("data-ay-vsc-file"));
        });
      });
      loadFile("bot.py");
    }

    // Copy install command
    var copyBtn = document.querySelector("[data-ay-copy]");
    if (copyBtn && copyBtn.dataset.ayBound !== "1") {
      copyBtn.dataset.ayBound = "1";
      copyBtn.addEventListener("click", function () {
        var cmd = copyBtn.getAttribute("data-ay-copy") || 'pip install -U "aytgcalls[all]"';
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(cmd).then(function () {
            var lbl = copyBtn.querySelector("[data-ay-copy-label]");
            if (lbl) {
              var prev = lbl.textContent;
              lbl.textContent = "Copied!";
              setTimeout(function () { lbl.textContent = prev; }, 1400);
            }
          });
        }
      });
    }

    // Scroll reveal + animated benchmark bars
    if ("IntersectionObserver" in window) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            io.unobserve(entry.target);
          }
        });
      }, { threshold: 0.12 });

      document.querySelectorAll(".ay-reveal, .ay-bench-card, .ay-kpi").forEach(function (el) {
        io.observe(el);
      });
    }
  }

  if (typeof document$ !== "undefined" && document$.subscribe) {
    document$.subscribe(initHomeInteractive);
  } else {
    document.addEventListener("DOMContentLoaded", initHomeInteractive);
  }
})();
