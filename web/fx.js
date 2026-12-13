"use strict";

// Purely visual effects: a drifting network of light behind the page, a spotlight that follows the pointer,
// and a gentle parallax. If anything here fails, the page still works. People who ask their system for less
// motion get none of it.

(() => {
  const reduce = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  if (reduce) return;

  // ----- pointer: spotlight on panels and parallax on the background -----
  document.addEventListener("pointermove", (event) => {
    const root = document.documentElement;
    root.style.setProperty("--px", String((event.clientX / window.innerWidth - 0.5).toFixed(3)));
    root.style.setProperty("--py", String((event.clientY / window.innerHeight - 0.5).toFixed(3)));
    const target = event.target && event.target.closest ? event.target.closest(".panel, .fact") : null;
    if (target) {
      const box = target.getBoundingClientRect();
      target.style.setProperty("--mx", event.clientX - box.left + "px");
      target.style.setProperty("--my", event.clientY - box.top + "px");
    }
  }, { passive: true });

  // ----- the network of light -----
  const canvas = document.getElementById("bg");
  const context = canvas && canvas.getContext ? canvas.getContext("2d") : null;
  if (!context) return;

  let width = 0, height = 0, ratio = 1, dots = [], running = true;
  const pointer = { x: -9999, y: -9999 };
  const LINK = 135;

  function resize() {
    ratio = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.floor(width * ratio);
    canvas.height = Math.floor(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const count = Math.min(75, Math.floor((width * height) / 20000));
    dots = Array.from({ length: count }, () => ({
      x: Math.random() * width, y: Math.random() * height,
      vx: (Math.random() - 0.5) * 0.35, vy: (Math.random() - 0.5) * 0.35, r: 1 + Math.random() * 1.6,
      hue: Math.random() < 0.5 ? "34, 211, 238" : Math.random() < 0.5 ? "139, 92, 246" : "244, 114, 182",
    }));
  }

  function frame() {
    if (!running) return;
    context.clearRect(0, 0, width, height);
    for (const a of dots) {
      a.x += a.vx; a.y += a.vy;
      if (a.x < 0 || a.x > width) a.vx *= -1;
      if (a.y < 0 || a.y > height) a.vy *= -1;
      context.fillStyle = `rgba(${a.hue}, 0.9)`;
      context.beginPath(); context.arc(a.x, a.y, a.r, 0, Math.PI * 2); context.fill();
    }
    for (let i = 0; i < dots.length; i++) {
      for (let j = i + 1; j < dots.length; j++) {
        const d = Math.hypot(dots[i].x - dots[j].x, dots[i].y - dots[j].y);
        if (d < LINK) {
          context.strokeStyle = `rgba(${dots[i].hue}, ${(1 - d / LINK) * 0.35})`;
          context.beginPath(); context.moveTo(dots[i].x, dots[i].y); context.lineTo(dots[j].x, dots[j].y); context.stroke();
        }
      }
      const toPointer = Math.hypot(dots[i].x - pointer.x, dots[i].y - pointer.y);
      if (toPointer < 190) {
        context.strokeStyle = `rgba(255, 255, 255, ${(1 - toPointer / 190) * 0.5})`;
        context.beginPath(); context.moveTo(dots[i].x, dots[i].y); context.lineTo(pointer.x, pointer.y); context.stroke();
      }
    }
    requestAnimationFrame(frame);
  }

  window.addEventListener("resize", resize);
  window.addEventListener("pointermove", (event) => { pointer.x = event.clientX; pointer.y = event.clientY; }, { passive: true });
  window.addEventListener("pointerleave", () => { pointer.x = pointer.y = -9999; });
  document.addEventListener("visibilitychange", () => {  // save the battery when the tab is hidden
    running = !document.hidden;
    if (running) requestAnimationFrame(frame);
  });
  resize();
  requestAnimationFrame(frame);
})();