// The film's moves: windows in and out, posts and tool calls arriving, typing, reactions,
// button presses, captions and diagrams. Deterministic: everything is a tween on one paused
// timeline that HyperFrames seeks frame by frame.
/* global gsap */
(function () {
  const num = (v) => Number(v);

  function words(tl, el, at, { stagger = 0.07, dur = 0.5 } = {}) {
    const ws = el.querySelectorAll(".w");
    tl.fromTo(ws, { opacity: 0, filter: "blur(10px)", y: 10 }, { opacity: 1, filter: "blur(0px)", y: 0, duration: dur, ease: "power3.out", stagger }, at);
  }

  function out(tl, el, at, dur = 0.35) {
    tl.to(el, { opacity: 0, filter: "blur(8px)", duration: dur, ease: "power3.in" }, at);
  }

  // A window: rises and sharpens, a light sweeps across as it lands; falls back and blurs at the end.
  function windowInOut(tl, win, t0, t1) {
    tl.set(win, { autoAlpha: 0 }, 0);
    tl.fromTo(win, { autoAlpha: 0, y: 40, scale: 0.97, filter: "blur(12px)" },
      { autoAlpha: 1, y: 0, scale: 1, filter: "blur(0px)", duration: 0.7, ease: "expo.out" }, t0);
    const sweep = win.querySelector(".sweep");
    if (sweep) tl.fromTo(sweep, { xPercent: -120 }, { xPercent: 120, duration: 1.1, ease: "power2.inOut" }, t0 + 0.15);
    tl.to(win, { autoAlpha: 0, y: -24, scale: 0.985, filter: "blur(10px)", duration: 0.35, ease: "power3.in" }, t1 - 0.35);
  }

  // The rail's captions for an item, each until the next one.
  function captionMoves(tl, item, t0, t1) {
    const caps = item.captions || [];
    caps.forEach((c, i) => {
      const el = document.getElementById(`cap-${item.id}-${i}`);
      const at = t0 + c.at + (i === 0 ? 0.25 : 0);
      const end = i + 1 < caps.length ? t0 + caps[i + 1].at - 0.05 : t1 - 0.1;
      tl.set(el, { opacity: 1 }, 0);
      words(tl, el, at, { stagger: 0.04, dur: 0.45 });
      out(tl, el, Math.max(at + 0.6, end - 0.3), 0.3);
    });
  }

  // A stage: windows of panels. Elements with data-at arrive, data-hide leave, data-type types,
  // data-press presses, data-hl lights, data-scroll moves a list.
  function stageMoves(tl, item) {
    const sec = document.getElementById(`stage-${item.id}`);
    const t0 = item.start, t1 = item.start + item.dur;
    sec.querySelectorAll(".win").forEach((win) => windowInOut(tl, win, t0 + num(win.dataset.in || 0), t1));

    sec.querySelectorAll("[data-at]").forEach((el) => {
      const at = t0 + num(el.dataset.at);
      tl.set(el, { opacity: 0 }, 0);
      if (el.classList.contains("rx")) {
        tl.fromTo(el, { opacity: 0, scale: 0.4 }, { opacity: 1, scale: 1, duration: 0.45, ease: "back.out(2.2)" }, at);
      } else if (el.classList.contains("call")) {
        tl.fromTo(el, { opacity: 0, x: 18 }, { opacity: 1, x: 0, duration: 0.4, ease: "expo.out" }, at);
        tl.fromTo(el, { backgroundColor: "rgba(142,166,255,0.16)" }, { backgroundColor: "rgba(142,166,255,0)", duration: 1.4, ease: "power2.out" }, at);
      } else {
        tl.fromTo(el, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.4, ease: "power3.out" }, at);
      }
    });
    sec.querySelectorAll("[data-hide]").forEach((el) => {
      tl.to(el, { opacity: 0, duration: 0.15, ease: "power1.in" }, t0 + num(el.dataset.hide));
      if (el.classList.contains("rx")) tl.set(el, { display: "none" }, t0 + num(el.dataset.hide) + 0.16);
    });

    // The composer: the hint goes while someone types, and the text goes when it's sent.
    sec.querySelectorAll(".composer").forEach((comp) => {
      const hint = comp.querySelector(".hint");
      comp.querySelectorAll(".typed").forEach((typed) => {
        const [from, dur] = typed.dataset.type.split(",").map(Number);
        const chs = typed.querySelectorAll(".ch");
        tl.set(chs, { opacity: 0 }, 0);
        tl.set(hint, { opacity: 0 }, t0 + from);
        tl.to(chs, { opacity: 1, duration: 0.01, stagger: dur / Math.max(chs.length, 1) }, t0 + from);
        tl.set(typed, { display: "none" }, t0 + num(typed.dataset.hide));
        tl.set(hint, { opacity: 1 }, t0 + num(typed.dataset.hide));
      });
    });

    sec.querySelectorAll("[data-press]").forEach((btn) => {
      btn.dataset.press.split(",").filter(Boolean).map(Number).forEach((p) => {
        tl.fromTo(btn, { scale: 1 }, { scale: 0.9, duration: 0.08, yoyo: true, repeat: 1, ease: "power1.inOut", immediateRender: false }, t0 + p - 0.05);
        tl.fromTo(btn, { boxShadow: "0 0 0 0px rgba(142,166,255,0.9)" }, { boxShadow: "0 0 0 14px rgba(142,166,255,0)", duration: 0.5, ease: "power2.out", immediateRender: false }, t0 + p);
      });
    });

    sec.querySelectorAll("[data-hl]").forEach((el) => {
      const [from, to] = el.dataset.hl.split(",").map(Number);
      tl.set(el, { backgroundColor: "rgba(247,112,98,0)", boxShadow: "0 0 0 0px rgba(247,112,98,0)" }, 0);
      tl.to(el, { backgroundColor: "rgba(247,112,98,0.14)", boxShadow: "0 0 0 3px rgba(247,112,98,0.75)", duration: 0.5, ease: "power2.out" }, t0 + from);
      tl.to(el, { backgroundColor: "rgba(247,112,98,0)", boxShadow: "0 0 0 0px rgba(247,112,98,0)", duration: 0.4 }, t0 + to);
    });

    sec.querySelectorAll("[data-scroll]").forEach((el) => {
      JSON.parse(el.dataset.scroll).forEach((s) => tl.to(el, { y: s.y, duration: s.dur || 0.6, ease: "power2.inOut" }, t0 + s.at));
    });

    captionMoves(tl, item, t0, t1);
  }

  // A text card: in like a window, rows appear (commands type), the body scrolls, rows light up.
  function termMoves(tl, item) {
    const sec = document.getElementById(`card-${item.id}`);
    const card = sec.querySelector(".card");
    const t0 = item.start, t1 = item.start + item.dur;
    windowInOut(tl, card, t0, t1);
    sec.querySelectorAll(".row").forEach((row) => {
      const at = t0 + num(row.dataset.at);
      if (row.dataset.type) {
        const [from, dur] = row.dataset.type.split(",").map(Number);
        const chs = row.querySelectorAll(".ch");
        tl.set(row, { opacity: 0 }, 0);
        tl.set(row, { opacity: 1 }, at);
        tl.set(chs, { opacity: 0 }, 0);
        tl.to(chs, { opacity: 1, duration: 0.01, stagger: dur / Math.max(chs.length, 1) }, t0 + from);
      } else {
        tl.fromTo(row, { opacity: 0, x: -6 }, { opacity: 1, x: 0, duration: 0.25, ease: "power2.out" }, at);
      }
      if (row.dataset.mark) {
        tl.fromTo(row.querySelector(".rowbg"), { opacity: 0 }, { opacity: 1, duration: 0.4, ease: "power2.out" }, at + 0.4);
      }
    });
    const rows = sec.querySelector(".rows");
    JSON.parse(sec.dataset.scroll || "[]").forEach((s) => {
      tl.to(rows, { y: s.y, duration: s.dur, ease: s.dur > 0.5 ? "power2.inOut" : "power1.out" }, t0 + s.at);
    });
    captionMoves(tl, item, t0, t1);
  }

  // A diagram: the board comes in like a window, the diagram builds in reading order (nodes rise,
  // edges draw, labels follow), then each beat lights its parts and dims the rest.
  function diagramMoves(tl, item) {
    const sec = document.getElementById(`dia-${item.id}`);
    const board = sec.querySelector(".board");
    const t0 = item.start, t1 = item.start + item.dur;
    windowInOut(tl, board, t0, t1);

    const parts = [...sec.querySelectorAll(".dn[data-id], .de[data-id], .dl[data-id], .seqframe[data-id], .seqtag[data-id]")];
    const orders = parts.map((el) => num(el.dataset.order)).filter((n) => n >= 0);
    const maxOrder = Math.max(1, ...orders);
    const firstBeat = item.beats.length ? item.beats[0].at : item.dur - 1;
    const build = Math.max(0.8, Math.min(2.2, firstBeat - 0.9));
    const when = (el) => t0 + 0.45 + (Math.max(0, num(el.dataset.order)) / maxOrder) * build;

    parts.forEach((el) => {
      const at = when(el);
      if (el.classList.contains("de")) {
        const base = el.querySelector(".de-base");
        tl.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.3, ease: "power1.out" }, at);
        if (!el.classList.contains("dotted")) {
          const len = Math.ceil(base.getTotalLength()) + 2;
          tl.fromTo(base, { strokeDasharray: `${len} ${len}`, strokeDashoffset: len }, { strokeDashoffset: 0, duration: 0.55, ease: "power2.inOut" }, at);
        }
      } else if (el.classList.contains("dl")) {
        tl.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.35, ease: "power1.out" }, at + 0.35);
      } else if (el.classList.contains("dn") && !el.classList.contains("t-group")) {
        tl.fromTo(el, { opacity: 0, y: 10, scale: 0.96 }, { opacity: 1, y: 0, scale: 1, duration: 0.5, ease: "expo.out" }, at);
      } else {
        tl.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.5, ease: "power1.out" }, at);
      }
    });

    // Beats: in focus, full and lit; the rest dim. Lit edges carry a slow travelling dot.
    item.beats.forEach((b, i) => {
      const at = t0 + b.at;
      const until = i + 1 < item.beats.length ? t0 + item.beats[i + 1].at : t1 - 0.35;
      const on = new Set(b.focus);
      parts.forEach((el) => {
        const lit = on.has(el.dataset.id);
        tl.to(el, { opacity: lit ? 1 : 0.3, duration: 0.6, ease: "power2.inOut" }, at);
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
    // After the last beat, everything comes back to full.
    if (item.beats.length) {
      const last = item.beats[item.beats.length - 1];
      const back = Math.min(t1 - 1.2, t0 + last.at + 3.6);
      if (back > t0 + last.at + 1.5) parts.forEach((el) => tl.to(el, { opacity: 1, duration: 0.5 }, back));
    }
    captionMoves(tl, item, t0, t1);
  }

  function railMoves(tl, rail) {
    const t0 = num(rail.dataset.start), t1 = t0 + num(rail.dataset.duration);
    words(tl, rail.querySelector(".eyebrow"), t0 + 0.1, { stagger: 0.06 });
    words(tl, rail.querySelector(".title"), t0 + 0.3, { stagger: 0.09, dur: 0.6 });
    tl.fromTo(rail.querySelector(".bar"), { scaleX: 0, transformOrigin: "0 50%" }, { scaleX: 1, duration: 0.6, ease: "expo.out" }, t0 + 0.5);
    out(tl, rail.querySelector(".head"), t1 - 0.4, 0.35);
    tl.to(rail.querySelector(".bar"), { opacity: 0, duration: 0.3 }, t1 - 0.4);
  }

  function cardMoves(tl, sec) {
    const t0 = num(sec.dataset.start), t1 = t0 + num(sec.dataset.duration);
    const lines = [...sec.querySelectorAll(".line")];
    lines.forEach((l, i) => {
      if (l.classList.contains("trows")) {
        tl.fromTo(l.children, { opacity: 0, x: -18 }, { opacity: 1, x: 0, duration: 0.45, ease: "expo.out", stagger: 0.14 }, t0 + num(l.dataset.in));
      } else {
        words(tl, l, t0 + num(l.dataset.in), { stagger: 0.06, dur: 0.5 });
      }
      if (!l.dataset.keep) out(tl, l, t1 - 0.4 + i * 0.02, 0.3);
    });
  }

  window.FILM = {
    run(tl, PLAN) {
      const total = num(document.getElementById("root").dataset.duration);
      tl.fromTo(".ground .l1", { x: 0, y: 0 }, { x: 260, y: 140, duration: total, ease: "sine.inOut" }, 0);
      tl.fromTo(".ground .l2", { x: 0, y: 0 }, { x: -220, y: -120, duration: total, ease: "sine.inOut" }, 0);
      for (const item of PLAN) {
        if (item.kind === "stage") stageMoves(tl, item);
        if (item.kind === "card") termMoves(tl, item);
        if (item.kind === "diagram") diagramMoves(tl, item);
      }
      document.querySelectorAll("section.rail").forEach((r) => railMoves(tl, r));
      document.querySelectorAll("section.card-scene").forEach((s) => cardMoves(tl, s));
      return tl;
    },
  };
})();
