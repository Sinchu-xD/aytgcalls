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
    "bot_assistant.py": {
      terminal: "[Bot + Assistant] Auto-invite & join-request approval active",
      lines: [
        '<span class="k">from</span> <span class="n">pyrogram</span> <span class="k">import</span> Client, filters',
        '<span class="k">from</span> <span class="n">aytgcalls</span> <span class="k">import</span> AyClient, AyCreds',
        '',
        'bot = Client(<span class="s">"music_bot"</span>, api_id=..., api_hash=..., bot_token=...)',
        'calls = AyClient(AyCreds.from_env(), bot=bot)',
        '',
        '@bot.on_message(filters.command(<span class="s">"play"</span>))',
        '<span class="k">async def</span> <span class="n">play_cmd</span>(_, msg):',
        '    query = msg.text.split(maxsplit=1)[1]',
        '    <span class="k">await</span> calls.play(msg.chat.id, query)'
      ]
    }
  };

  var splashPlayedOnBoot = false;

  function runSplashIntro(force) {
    var splash = document.getElementById("ay-splash");
    if (!splash) return;
    if (!force && splashPlayedOnBoot) {
      splash.classList.add("is-hidden");
      return;
    }
    splashPlayedOnBoot = true;

    if (force) {
      var clone = splash.cloneNode(true);
      splash.parentNode.replaceChild(clone, splash);
      splash = clone;
    }

    splash.classList.remove("is-hidden", "is-leaving");
    splash.style.display = "flex";

    var timer = setTimeout(closeSplash, 1700);
    function closeSplash() {
      clearTimeout(timer);
      splash.classList.add("is-leaving");
      setTimeout(function () {
        splash.classList.add("is-hidden");
        splash.style.display = "none";
      }, 400);
    }
    splash.addEventListener("click", closeSplash, { once: true });
  }

  /* Vivid 60fps global cosmic canvas visible behind EVERY page */
  function initGlobalBgCanvas() {
    var canvas = document.getElementById("ay-global-bg");
    if (!canvas) {
      canvas = document.createElement("canvas");
      canvas.id = "ay-global-bg";
      document.body.insertBefore(canvas, document.body.firstChild);
    }
    if (canvas.dataset.ayRunning === "1") return;
    canvas.dataset.ayRunning = "1";
    var ctx = canvas.getContext("2d");
    if (!ctx) return;

    var w = 0, h = 0, px = 0.5, py = 0.5;
    var nodes = [];
    for (var i = 0; i < 65; i++) {
      nodes.push({
        x: Math.random(),
        y: Math.random(),
        vx: (Math.random() - 0.5) * 0.00065,
        vy: (Math.random() - 0.5) * 0.00065,
        r: 1.4 + Math.random() * 2.5
      });
    }

    function resize() {
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = Math.max(320, window.innerWidth);
      h = Math.max(480, window.innerHeight);
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    window.addEventListener("mousemove", function (e) {
      px = e.clientX / Math.max(1, window.innerWidth);
      py = e.clientY / Math.max(1, window.innerHeight);
    }, { passive: true });
    window.addEventListener("resize", resize);
    resize();

    var t = 0;
    function tick() {
      t += 0.022;
      ctx.clearRect(0, 0, w, h);

      // Multi-layer vivid animated Aurora ribbons visible behind ALL pages
      var waves = [
        { y: 0.25, amp: 34, freq: 5.5, speed: 1.35, color: "rgba(56, 189, 248, 0.36)", width: 2.0 },
        { y: 0.50, amp: 42, freq: 6.8, speed: -1.15, color: "rgba(129, 140, 248, 0.34)", width: 2.2 },
        { y: 0.72, amp: 30, freq: 8.2, speed: 1.65, color: "rgba(244, 114, 182, 0.24)", width: 1.6 }
      ];
      waves.forEach(function (wv) {
        ctx.beginPath();
        var baseY = h * wv.y;
        for (var x = 0; x <= w; x += 16) {
          var norm = x / w;
          var env = Math.sin(norm * Math.PI);
          var y = baseY + Math.sin(norm * wv.freq + t * wv.speed) * wv.amp * env;
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = wv.color;
        ctx.lineWidth = wv.width;
        ctx.stroke();
      });

      // Glowing neural constellation across full viewport
      for (var i = 0; i < nodes.length; i++) {
        var a = nodes[i];
        a.x += a.vx;
        a.y += a.vy;
        if (a.x < 0 || a.x > 1) a.vx *= -1;
        if (a.y < 0 || a.y > 1) a.vy *= -1;
        var ax = a.x * w + (px - 0.5) * 26;
        var ay = a.y * h + (py - 0.5) * 20;

        ctx.beginPath();
        ctx.arc(ax, ay, a.r, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(125, 211, 252, 0.76)";
        ctx.fill();

        for (var j = i + 1; j < nodes.length; j++) {
          var b = nodes[j];
          var bx = b.x * w + (px - 0.5) * 26;
          var by = b.y * h + (py - 0.5) * 20;
          var dist = Math.hypot(ax - bx, ay - by);
          if (dist < 145) {
            ctx.beginPath();
            ctx.moveTo(ax, ay);
            ctx.lineTo(bx, by);
            ctx.strokeStyle = "rgba(99, 102, 241," + ((1 - dist / 145) * 0.34).toFixed(3) + ")";
            ctx.lineWidth = 1.1;
            ctx.stroke();
          }
        }
      }
      requestAnimationFrame(tick);
    }
    tick();
  }

  /* Animate every heading, text block, code block, list, table & card across ALL pages */
  function initScrollAnimatedBlocks() {
    var root = document.querySelector(".md-content__inner");
    if (!root) return;

    var targets = root.querySelectorAll(
      ".ay-subhero, h1, h2, h3, p, ul, ol, pre, .highlight, table, .admonition, .tabbed-set, .grid.cards > ul > li, .ay-kpi, .ay-bench-card, .ay-dsp-panel"
    );

    var immediateIndex = 0;
    var revealQueue = [];

    targets.forEach(function (el) {
      if (el.closest(".ay-cosmic-hero") || el.closest("#ay-splash")) return;
      if (el.classList.contains("ay-in")) return;

      el.classList.add("ay-anim-item");
      var rect = el.getBoundingClientRect();
      if (rect.top < window.innerHeight * 0.96) {
        var delay = Math.min(480, immediateIndex * 45);
        immediateIndex += 1;
        el.style.setProperty("--ay-delay", delay + "ms");
        revealQueue.push(el);
      }
    });

    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        revealQueue.forEach(function (el) {
          el.classList.add("ay-in");
        });
      });
    });

    if ("IntersectionObserver" in window) {
      var io = new IntersectionObserver(function (entries) {
        var stagger = 0;
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.style.setProperty("--ay-delay", Math.min(280, stagger * 40) + "ms");
            entry.target.classList.add("ay-in");
            stagger += 1;
            io.unobserve(entry.target);
          }
        });
      }, { threshold: 0.05, rootMargin: "0px 0px -24px 0px" });

      targets.forEach(function (el) {
        if (el.classList.contains("ay-anim-item") && !el.classList.contains("ay-in")) {
          io.observe(el);
        }
      });
    } else {
      targets.forEach(function (el) { el.classList.add("ay-in"); });
    }

    // Safety net: ensure nothing stays hidden after 1.5s
    setTimeout(function () {
      root.querySelectorAll(".ay-anim-item:not(.ay-in)").forEach(function (el) {
        var rect = el.getBoundingClientRect();
        if (rect.top < window.innerHeight * 1.2) el.classList.add("ay-in");
      });
    }, 1100);
  }

  function initReadingBar() {
    var bar = document.getElementById("ay-read-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "ay-read-bar";
      document.body.appendChild(bar);
      window.addEventListener("scroll", function () {
        var docH = document.documentElement.scrollHeight - window.innerHeight;
        var pct = docH > 0 ? Math.min(100, Math.max(0, (window.scrollY / docH) * 100)) : 0;
        bar.style.width = pct.toFixed(1) + "%";
      }, { passive: true });
    }
    bar.style.width = "0%";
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
      canvas.width = Math.max(1, Math.floor((rect.width || 600) * dpr));
      canvas.height = Math.max(1, Math.floor((rect.height || 160) * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    window.addEventListener("resize", resize);
    resize();

    var phase = 0;
    function frame() {
      if (!document.body.contains(canvas)) return;
      var w = canvas.clientWidth || 600;
      var h = canvas.clientHeight || 160;
      var speed = mode === "NIGHTCORE" ? 0.14 : mode === "SOFT" ? 0.04 : 0.075;
      phase += speed;
      ctx.clearRect(0, 0, w, h);

      var bars = 44;
      var gap = 5;
      var barW = Math.max(3, (w - gap * (bars - 1)) / bars);
      for (var i = 0; i < bars; i++) {
        var u = i / bars;
        var val = 0.38 + 0.32 * Math.sin(phase * 1.5 + u * 7.5) + 0.22 * Math.cos(phase * 1.0 - u * 11.2);
        if (mode === "BASS_BOOST") val *= (u < 0.3 ? 1.6 : 0.72);
        else if (mode === "TREBLE_BOOST") val *= (u > 0.6 ? 1.55 : 0.7);
        else if (mode === "EIGHT_D") val *= 0.45 + 0.85 * Math.abs(Math.sin(phase * 0.7 + u * 2.6));
        else if (mode === "KARAOKE") val *= (u > 0.32 && u < 0.68) ? 0.38 : 1.18;
        else if (mode === "SOFT") val *= 0.66;
        else if (mode === "NIGHTCORE") val *= 1.22;

        val = Math.max(0.12, Math.min(0.95, val));
        var bh = val * (h - 22);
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

  function initHomeWidgets() {
    var hero = document.querySelector(".ay-cosmic-hero");
    if (hero) {
      document.body.classList.add("ay-is-home");
    } else {
      document.body.classList.remove("ay-is-home");
      return;
    }

    runSplashIntro(false);
    initDspVisualizer();

    var replayBtn = document.getElementById("ay-replay-splash");
    if (replayBtn && replayBtn.dataset.ayBound !== "1") {
      replayBtn.dataset.ayBound = "1";
      replayBtn.addEventListener("click", function () {
        runSplashIntro(true);
      });
    }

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
              return '<div class="ay-vsc-line" style="animation-delay:' + (i * 28) + 'ms"><span class="ay-ln">' + (i + 1) + '</span><span>' + (line || "&nbsp;") + "</span></div>";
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
  }

  function bindCopyButtons() {
    document.querySelectorAll("[data-ay-copy]").forEach(function (copyBtn) {
      if (copyBtn.dataset.ayBound === "1") return;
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
    });
  }

  function bootstrapAllPages() {
    initGlobalBgCanvas();
    initReadingBar();
    initHomeWidgets();
    bindCopyButtons();
    initScrollAnimatedBlocks();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrapAllPages);
  } else {
    bootstrapAllPages();
  }
  if (typeof document$ !== "undefined" && document$.subscribe) {
    document$.subscribe(bootstrapAllPages);
  }
})();
