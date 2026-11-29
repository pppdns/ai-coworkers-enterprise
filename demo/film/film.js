// The film's moves: windows in and out, the camera following the recorded events, the
// pointer, highlights, captions and the type. Deterministic: everything is a tween on one
// paused timeline that HyperFrames seeks frame by frame.
/* global gsap */
(function () {
  const VIEW = { w: 1376, h: 860 }; // the window's picture area
  const SRC = { w: 1440, h: 900 }; // the recording, in CSS pixels
  const BASE = VIEW.w / SRC.w; // the whole recording fits the window at this scale
  const MAX_ZOOM = 2.3;

  function anchor(shot, scene, at) {
    if (typeof at === "number") return at;
    const m = /^(.*?)([+-]\d+(?:\.\d+)?)?$/.exec(at);
    const ev = scene.events.find((e) => e.kind === m[1]);
    if (!ev) throw new Error(`${shot.id}: no event ${m[1]}`);
    return ev.t + Number(m[2] || 0);
  }

  function eventBox(shot, scene, kind, index) {
    const ev = scene.events.find((e) => e.kind === kind);
    if (!ev) throw new Error(`${shot.id}: no event ${kind}`);
    if (index != null) return ev.boxes[index];
    if (ev.box && !ev.boxes) return ev.box;
    if (ev.boxes) return union(ev.boxes.filter(Boolean));
    throw new Error(`${shot.id}: event ${kind} has no box`);
  }

  function union(boxes) {
    const x = Math.min(...boxes.map((b) => b.x)), y = Math.min(...boxes.map((b) => b.y));
    const r = Math.max(...boxes.map((b) => b.x + b.w)), b = Math.max(...boxes.map((b) => b.y + b.h));
    return { x, y, w: r - x, h: b - y };
  }

  // The camera transform that frames `box` (recording pixels) in a window whose picture area
  // is `view` (the default window, or a split-screen half).
  function frame(box, pad, top, view) {
    const V = view || VIEW;
    const base = V.w / SRC.w;
    if (box === "full") return { x: 0, y: 0, scale: Math.round(base * 1000) / 1000 };
    if (top) {
      // Fit the box's width and put its top near the top of the view.
      const s = Math.max(base, Math.min(MAX_ZOOM, V.w / (box.w + 80)));
      const x = Math.min(0, Math.max(V.w - s * SRC.w, Math.round(V.w / 2 - s * (box.x + box.w / 2))));
      const y = Math.min(0, Math.max(V.h - s * SRC.h, Math.round(16 - s * box.y)));
      return { x, y, scale: Math.round(s * 1000) / 1000 };
    }
    const p = pad == null ? 24 : pad;
    const b = { x: box.x - p, y: box.y - p, w: box.w + 2 * p, h: box.h + 2 * p };
    let s = Math.min(V.w / b.w, V.h / b.h);
    s = Math.max(base, Math.min(MAX_ZOOM, s));
    let x = V.w / 2 - s * (b.x + b.w / 2);
    let y = V.h / 2 - s * (b.y + b.h / 2);
    x = Math.min(0, Math.max(V.w - s * SRC.w, x));
    y = Math.min(0, Math.max(V.h - s * SRC.h, y));
    return { x: Math.round(x), y: Math.round(y), scale: Math.round(s * 1000) / 1000 };
  }

  function words(tl, el, at, { stagger = 0.07, dur = 0.5 } = {}) {
    const ws = el.querySelectorAll(".w");
    tl.fromTo(ws, { opacity: 0, filter: "blur(10px)", y: 10 }, { opacity: 1, filter: "blur(0px)", y: 0, duration: dur, ease: "power3.out", stagger }, at);
  }

  function out(tl, el, at, dur = 0.35) {
    tl.to(el, { opacity: 0, filter: "blur(8px)", duration: dur, ease: "power3.in" }, at);
  }

  function windowMoves(tl, shot, scene) {
    const win = document.getElementById(`win-${shot.id}`);
    const view = win.dataset.vw ? { w: Number(win.dataset.vw), h: Number(win.dataset.vh) } : VIEW;
    const cam = win.querySelector(".cam");
    const t0 = shot.start, t1 = shot.start + scene.duration;

    // In: rises and sharpens; a light sweeps across as it lands. Out: falls back and blurs.
    tl.set(win, { autoAlpha: 0 }, 0);
    tl.fromTo(win, { autoAlpha: 0, y: 40, scale: 0.97, filter: "blur(12px)" },
      { autoAlpha: 1, y: 0, scale: 1, filter: "blur(0px)", duration: 0.7, ease: "expo.out" }, t0);
    tl.fromTo(win.querySelector(".sweep"), { xPercent: -120 }, { xPercent: 120, duration: 1.1, ease: "power2.inOut" }, t0 + 0.15);
    tl.to(win, { autoAlpha: 0, y: -24, scale: 0.985, filter: "blur(10px)", duration: 0.35, ease: "power3.in" }, t1 - 0.35);

    // The camera: hold the first framing, then ease to each next one.
    const moves = shot.camera || [{ at: 0, box: "full" }];
    moves.forEach((move, i) => {
      let m = move;
      let box = m.box || (m.event ? eventBox(shot, scene, m.event) : union(m.events.map((k) => eventBox(shot, scene, k))));
      if (m.last) box = union(scene.events.find((e) => e.kind === m.event).boxes.filter(Boolean).slice(-m.last));
      if (m.width) box = { ...box, x: box.x - 12, w: m.width };
      // "row": keep the event's height but frame a fixed column (the thread, a details panel),
      // so whole lines stay in view.
      if (m.row) box = { x: m.row.x, w: m.row.w, y: box.y - (m.pad ?? 24), h: box.h + 2 * (m.pad ?? 24) };
      // A shot's left limit (the widened Mattermost thread starts here): no framing crosses it.
      if (shot.minX != null && box !== "full") {
        const pad = m.row ? 0 : m.pad == null ? 24 : m.pad;
        const left = Math.max(box.x - pad, shot.minX);
        const right = Math.max(box.x + box.w + pad, left + 200);
        box = { x: left, y: box.y - pad, w: right - left, h: box.h + 2 * pad };
        m = { ...m, pad: 0, row: null };
      }
      const f = frame(box, m.row ? 0 : m.pad, m.top, view);
      const at = t0 + anchor(shot, scene, m.at);
      if (i === 0) tl.set(cam, f, t0);
      else tl.to(cam, { ...f, duration: m.dur || 1.0, ease: "power2.inOut" }, at);
    });

    // The pointer: glides to each thing that is clicked, a ring on the click.
    const cursor = cam.querySelector(".cursor"), ring = cam.querySelector(".ring");
    const clicks = scene.events.filter((e) => /:(click|click-link|approve)$/.test(e.kind) && e.box);
    let last = null;
    clicks.forEach((e) => {
      const x = e.box.x + Math.min(e.box.w / 2, 40), y = e.box.y + e.box.h / 2;
      const at = t0 + e.t;
      const from = last && at - last.at < 3 ? last : { x: x + 160, y: y + 110 };
      tl.fromTo(cursor, { x: from.x, y: from.y, opacity: from === last ? 1 : 0 },
        { x, y, opacity: 1, duration: 0.6, ease: "power3.inOut", immediateRender: false }, at - 0.6);
      tl.fromTo(cursor, { scale: 1 }, { scale: 0.82, duration: 0.07, yoyo: true, repeat: 1, ease: "power1.inOut", immediateRender: false }, at - 0.02);
      tl.fromTo(ring, { x, y, scale: 0.4, opacity: 0.9 }, { x, y, scale: 1.5, opacity: 0, duration: 0.45, ease: "power2.out", immediateRender: false }, at);
      // After clicking into the reply box the hands are on the keyboard: the pointer goes.
      if (/:click$/.test(e.kind)) tl.to(cursor, { opacity: 0, duration: 0.25, ease: "power2.in" }, at + 0.35);
      last = { x, y, at };
    });
    if (last) tl.to(cursor, { opacity: 0, duration: 0.25 }, Math.min(t1 - 0.4, last.at + 1.2));

    // Highlights on the fields the caption is about.
    (shot.highlights || []).forEach((h, i) => {
      const el = cam.querySelector(`.hl[data-i="${i}"]`);
      let b;
      try {
        b = eventBox(shot, scene, h.event, h.index);
      } catch (err) {
        console.warn(`highlight skipped: ${err.message}`); // the take measured no box for it
        return;
      }
      if (!b) return;
      const from = t0 + anchor(shot, scene, h.at);
      const to = h.to === "end" ? t1 - 0.3 : t0 + anchor(shot, scene, h.to);
      tl.set(el, { left: b.x - 6, top: b.y - 4, width: b.w + 12, height: b.h + 8 }, 0);
      tl.fromTo(el, { opacity: 0, scale: 1.04 }, { opacity: 1, scale: 1, duration: 0.45, ease: "expo.out" }, from);
      tl.to(el, { opacity: 0, duration: 0.3, ease: "power2.in" }, to);
    });

    // "2.5x speed" while the model works.
    const chip = win.querySelector(".speed");
    scene.fast.forEach((f) => {
      tl.set(chip, { textContent: `${f.speed}× speed` }, t0 + f.from);
      tl.fromTo(chip, { opacity: 0, y: -6 }, { opacity: 1, y: 0, duration: 0.3, ease: "power3.out" }, t0 + f.from + 0.05);
      tl.to(chip, { opacity: 0, duration: 0.25, ease: "power2.in" }, t0 + f.to - 0.25);
    });

    captionMoves(tl, shot, (at) => anchor(shot, scene, at), t0, t1);
  }

  // The rail's captions for a shot or card, each until the next one.
  function captionMoves(tl, item, when, t0, t1) {
    const caps = item.captions || [];
    caps.forEach((c, i) => {
      const el = document.getElementById(`cap-${item.id}-${i}`);
      const at = t0 + when(c.at) + (i === 0 ? 0.25 : 0);
      const end = i + 1 < caps.length ? t0 + when(caps[i + 1].at) - 0.05 : t1 - 0.1;
      tl.set(el, { opacity: 1 }, 0);
      words(tl, el, at, { stagger: 0.05, dur: 0.45 });
      out(tl, el, Math.max(at + 0.6, end - 0.3), 0.3);
    });
  }

  // A text card: in like a window, rows appear (commands type), the body scrolls, rows light up.
  function termMoves(tl, item) {
    const sec = document.getElementById(`card-${item.id}`);
    const card = sec.querySelector(".card");
    const t0 = item.start, t1 = item.start + item.dur;
    tl.fromTo(card, { opacity: 0, y: 40, scale: 0.97, filter: "blur(12px)" },
      { opacity: 1, y: 0, scale: 1, filter: "blur(0px)", duration: 0.7, ease: "expo.out" }, t0);
    tl.fromTo(card.querySelector(".sweep"), { xPercent: -120 }, { xPercent: 120, duration: 1.1, ease: "power2.inOut" }, t0 + 0.15);
    tl.to(card, { opacity: 0, y: -24, scale: 0.985, filter: "blur(10px)", duration: 0.35, ease: "power3.in" }, t1 - 0.35);
    sec.querySelectorAll(".row").forEach((row) => {
      const at = t0 + Number(row.dataset.at);
      if (row.dataset.type) {
        const [from, dur] = row.dataset.type.split(",").map(Number);
        const chs = row.querySelectorAll(".ch");
        tl.set(row, { opacity: 1 }, at);
        tl.set(chs, { opacity: 0 }, 0);
        tl.to(chs, { opacity: 1, duration: 0.01, stagger: dur / Math.max(chs.length, 1) }, t0 + from);
      } else {
        tl.fromTo(row, { opacity: 0, x: -6 }, { opacity: 1, x: 0, duration: 0.25, ease: "power2.out" }, at);
      }
      if (row.dataset.mark) {
        tl.fromTo(row.querySelector(".rowbg"), { opacity: 0 }, { opacity: 1, duration: 0.4, ease: "power2.out" }, at + (item.markDelay || 0.4));
      }
    });
    const rows = sec.querySelector(".rows");
    JSON.parse(sec.dataset.scroll || "[]").forEach((s) => {
      tl.to(rows, { y: s.y, duration: s.dur, ease: s.dur > 0.5 ? "power2.inOut" : "power1.out" }, t0 + s.at);
    });
    captionMoves(tl, item, (at) => (typeof at === "number" ? at : item.cues[at]), t0, t1);
  }

  // A diagram: the board comes in like a window, the diagram builds in reading order (nodes rise,
  // edges draw, labels follow), then each beat lights its parts and dims the rest. The camera
  // never moves: the whole diagram stays in view.
  function diagramMoves(tl, item) {
    const sec = document.getElementById(`dia-${item.id}`);
    const board = sec.querySelector(".board");
    const t0 = item.start, t1 = item.start + item.dur;
    tl.fromTo(board, { autoAlpha: 0, y: 40, scale: 0.97, filter: "blur(12px)" },
      { autoAlpha: 1, y: 0, scale: 1, filter: "blur(0px)", duration: 0.7, ease: "expo.out" }, t0);
    tl.fromTo(board.querySelector(".sweep"), { xPercent: -120 }, { xPercent: 120, duration: 1.1, ease: "power2.inOut" }, t0 + 0.15);
    tl.to(board, { autoAlpha: 0, y: -24, scale: 0.985, filter: "blur(10px)", duration: 0.35, ease: "power3.in" }, t1 - 0.35);

    const parts = [...sec.querySelectorAll(".dn[data-id], .de[data-id], .dl[data-id], .seqframe[data-id], .seqtag[data-id]")];
    const rest = (el) => (el.classList.contains("planned") || el.classList.contains("t-planned") ? 0.55 : 1);
    const orders = parts.map((el) => Number(el.dataset.order)).filter((n) => n >= 0);
    const maxOrder = Math.max(1, ...orders);
    const firstBeat = item.beats.length ? item.beats[0].at : item.dur - 1;
    const build = Math.max(0.8, Math.min(2.0, firstBeat - 0.9));
    const when = (el) => t0 + 0.45 + (Math.max(0, Number(el.dataset.order)) / maxOrder) * build;

    parts.forEach((el) => {
      const at = when(el);
      if (el.classList.contains("de")) {
        const base = el.querySelector(".de-base");
        const drawn = !el.classList.contains("dotted") && !el.classList.contains("planned");
        tl.fromTo(el, { opacity: 0 }, { opacity: rest(el), duration: 0.3, ease: "power1.out" }, at);
        if (drawn) {
          const len = Math.ceil(base.getTotalLength()) + 2;
          tl.fromTo(base, { strokeDasharray: `${len} ${len}`, strokeDashoffset: len }, { strokeDashoffset: 0, duration: 0.55, ease: "power2.inOut" }, at);
        }
      } else if (el.classList.contains("dl")) {
        tl.fromTo(el, { opacity: 0 }, { opacity: rest(el), duration: 0.35, ease: "power1.out" }, at + 0.35);
      } else if (el.classList.contains("dn") && !el.classList.contains("t-group")) {
        tl.fromTo(el, { opacity: 0, y: 10, scale: 0.96 }, { opacity: rest(el), y: 0, scale: 1, duration: 0.5, ease: "expo.out" }, at);
      } else {
        tl.fromTo(el, { opacity: 0 }, { opacity: rest(el), duration: 0.5, ease: "power1.out" }, at);
      }
    });

    // Beats: in focus, full and lit; the rest dim. Lit edges carry a slow travelling dot.
    item.beats.forEach((b, i) => {
      const at = t0 + b.at;
      const until = i + 1 < item.beats.length ? t0 + item.beats[i + 1].at : t1 - 0.35;
      const on = new Set(b.focus);
      parts.forEach((el) => {
        const lit = on.has(el.dataset.id);
        tl.to(el, { opacity: lit ? 1 : 0.32, duration: 0.6, ease: "power2.inOut" }, at);
        if (el.classList.contains("dn")) tl.to(el.querySelector(".glow"), { opacity: lit ? 1 : 0, duration: 0.6, ease: "power2.inOut" }, at);
        if (el.classList.contains("dl")) {
          tl.to(el.querySelector("span"), { color: lit ? "#eef0f6" : "#b4bacb", borderColor: lit ? "rgba(142,166,255,0.7)" : "rgba(255,255,255,0.12)", duration: 0.6 }, at);
        }
        if (!el.classList.contains("de")) return;
        tl.to(el.querySelector(".de-lit"), { opacity: lit ? 1 : 0, duration: 0.6, ease: "power2.inOut" }, at);
        if (!lit) return;
        const dot = el.querySelector(".de-dot");
        const len = dot.getTotalLength();
        const lap = Math.max(1.3, len / 240);
        const laps = Math.max(1, Math.floor((until - at - 0.6) / lap));
        tl.set(dot, { strokeDasharray: `0.01 ${Math.ceil(len) + 40}`, strokeDashoffset: 0 }, at);
        tl.fromTo(dot, { opacity: 0 }, { opacity: 1, duration: 0.3 }, at + 0.4);
        tl.fromTo(dot, { strokeDashoffset: 0 }, { strokeDashoffset: -len, duration: lap, ease: "none", repeat: laps - 1, immediateRender: false }, at + 0.4);
        tl.to(dot, { opacity: 0, duration: 0.25 }, Math.min(until, at + 0.4 + lap * laps) - 0.25);
      });
    });
    captionMoves(tl, item, (at) => at, t0, t1);
  }

  function railMoves(tl, rail) {
    const t0 = Number(rail.dataset.start), t1 = t0 + Number(rail.dataset.duration);
    words(tl, rail.querySelector(".eyebrow"), t0 + 0.1, { stagger: 0.06 });
    if (rail.querySelector(".sub .w")) words(tl, rail.querySelector(".sub"), t0 + 0.3, { stagger: 0.05 });
    words(tl, rail.querySelector(".title"), t0 + 0.35, { stagger: 0.09, dur: 0.6 });
    tl.fromTo(rail.querySelector(".bar"), { scaleX: 0, transformOrigin: "0 50%" }, { scaleX: 1, duration: 0.6, ease: "expo.out" }, t0 + 0.5);
    out(tl, rail.querySelector(".head"), t1 - 0.4, 0.35);
    tl.to(rail.querySelector(".bar"), { opacity: 0, duration: 0.3 }, t1 - 0.4);
  }

  function cardMoves(tl, sec) {
    const t0 = Number(sec.dataset.start), t1 = t0 + Number(sec.dataset.duration);
    const lines = [...sec.querySelectorAll(".line")];
    lines.forEach((l, i) => {
      if (l.classList.contains("chips")) {
        tl.fromTo(l.children, { opacity: 0, y: 24, scale: 0.9 }, { opacity: 1, y: 0, scale: 1, duration: 0.6, ease: "back.out(1.6)", stagger: 0.12 }, t0 + Number(l.dataset.in));
      } else if (l.classList.contains("trows")) {
        tl.fromTo(l.children, { opacity: 0, x: -18 }, { opacity: 1, x: 0, duration: 0.5, ease: "expo.out", stagger: 0.22 }, t0 + Number(l.dataset.in));
      } else {
        words(tl, l, t0 + Number(l.dataset.in), { stagger: 0.08, dur: 0.6 });
      }
      if (!l.dataset.keep) out(tl, l, t1 - 0.45 + i * 0.03, 0.35);
    });
  }

  window.FILM = {
    run(tl, PLAN) {
      const SCENES = window.SCENES;
      // The ground drifts as one slow body for the whole film.
      const total = Number(document.getElementById("root").dataset.duration);
      tl.fromTo(".ground .l1", { x: 0, y: 0 }, { x: 260, y: 140, duration: total, ease: "sine.inOut" }, 0);
      tl.fromTo(".ground .l2", { x: 0, y: 0 }, { x: -220, y: -120, duration: total, ease: "sine.inOut" }, 0);
      for (const item of PLAN) {
        if (item.kind === "shot") windowMoves(tl, item, SCENES[item.scene]);
        if (item.kind === "split") for (const half of item.halves) windowMoves(tl, half, SCENES[half.scene]);
        if (item.kind === "card") termMoves(tl, item);
        if (item.kind === "diagram") diagramMoves(tl, item);
      }
      document.querySelectorAll("section.rail").forEach((r) => railMoves(tl, r));
      document.querySelectorAll("section.card-scene").forEach((s) => cardMoves(tl, s));
      return tl;
    },
  };
})();
