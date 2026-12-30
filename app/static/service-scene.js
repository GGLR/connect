(() => {
  "use strict";
  const C = document.getElementById("service-scene"),
    c = C.getContext("2d");
  if (!c || !c.roundRect || !("IntersectionObserver" in window)) return;
  const toggle = document.getElementById("service-toggle");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const motto = document.getElementById("service-motto");
  let t = 0;
  const { sin, cos, PI, sqrt, hypot, atan2 } = Math,
    navy = "#071d47",
    blue = "#078ef0",
    gold = "#ffcd04",
    green = "#008670",
    mint = "#35c783",
    white = "#fff";
  function start(x = 0, y = 0, r = 0, s = 1) {
    c.save();
    c.translate(x, y);
    c.rotate(r);
    c.scale(s, s);
  }
  function end() {
    c.restore();
  }
  function oval(x, y, a, b, k, r = 0) {
    c.beginPath();
    c.ellipse(x, y, a, b, r, 0, 7);
    c.fillStyle = k;
    c.fill();
  }
  function dot(x, y, a, k) {
    oval(x, y, a, a, k);
  }
  function rect(x, y, w, h, k, r = 0) {
    c.fillStyle = k;
    c.beginPath();
    c.roundRect(x, y, w, h, r);
    c.fill();
  }
  function line(k, w, ...p) {
    c.beginPath();
    for (let [x, y] of p) c.lineTo(x, y);
    if (w) {
      c.strokeStyle = k;
      c.lineWidth = w;
      c.stroke();
    } else {
      c.fillStyle = k;
      c.fill();
    }
  }
  let clamp = (x) => Math.max(0, Math.min(1, x)),
    u = (a, b) => clamp((t - a) / (b - a)),
    ease = (x) => x * x * (3 - 2 * x),
    e = (a, b) => ease(u(a, b)),
    mix = (a, b, x) => a + (b - a) * x;
  function key(...f) {
    for (let i = 1; i < f.length; i++)
      if (t < f[i][0])
        return f[i - 1]
          .slice(1)
          .map((x, j) => mix(x, f[i][j + 1], e(f[i - 1][0], f[i][0])));
    return f.at(-1).slice(1);
  }
  function sparkle(x, y, r, k) {
    start(x, y);
    line(
      k,
      0,
      [0, -r],
      [0.22 * r, -0.22 * r],
      [0.8 * r, 0],
      [0.22 * r, 0.22 * r],
      [0, r],
      [-0.22 * r, 0.22 * r],
      [-0.8 * r, 0],
      [-0.22 * r, -0.22 * r],
    );
    end();
  }
  function scene() {
    start();
    let g = c.createLinearGradient(0, 71, 0, 410);
    g.addColorStop(0, "#e3f6ff");
    g.addColorStop(1, "#fcffff");
    rect(506, 68, 650, 332, g, [180, 180, 0, 0]);
    dot(1031, 145, 44, "#ffe180");
    for (let [x, y, s] of [
      [588, 154, 0.8],
      [937, 166, 0.65],
      [800, 116, 0.43],
    ]) {
      start(x + 18 + 18 * sin((PI * t) / 5), y, 0, s);
      dot(0, 0, 24, white);
      dot(30, 6, 18, white);
      rect(-49, 0, 114, 24, white, 12);
      end();
    }
    for (let [x, y, s] of [
      [863, 159, 1],
      [901, 130, 0.7],
      [840, 135, 0.64],
    ]) {
      start(x - 30 - 30 * sin((PI * t) / 5), y, 0, s);
      let f = 7 + 4 * sin(1.2 * PI * t + x);
      line("#78bde1", 3, [-11, -f], [0, 0], [11, -f]);
      end();
    }
    for (let [x, y, s] of [
      [583, 334, 0.81],
      [820, 319, 0.95],
      [1087, 319, 1],
    ]) {
      start(x, y, 0, s);
      rect(-51, 0, 102, 85, "#d4eefa");
      line("#bbdff3", 0, [-68, 3], [-28, -39], [31, -39], [66, 3]);
      line("#e8f7ff", 0, [-50, 4], [-23, -28], [4, 4]);
      rect(-50, 3, 54, 79, "#e8f7ff");
      rect(-35, 18, 23, 46, "#bddfee", 3);
      rect(15, 18, 25, 20, "#f9ffff", 2);
      end();
    }
    for (let i = 0; i < 25; i++) {
      let r = 14 + 8 * cos(i * 7);
      oval(525 + i * 25, 399, r + 8, 1.6 * r, "#c1eedc");
    }
    rect(500, 398, 664, 6, "#70cbb4", 3);
    rect(540, 414, 124, 4, "#daf5ee", 2);
    rect(989, 413, 133, 4, "#daf5ee", 2);
    for (let x of [552, 588, 855, 1065, 1116])
      for (let i = -1; i < 2; i++)
        oval(x + i * 7, 393 - Math.abs(i) * -2, 3, 10, "#43b994", i * 0.7);
    let visible = e(1.92, 2.62) * (1 - e(8.66, 9.55));
    if (visible === 0) {
      end();
      return;
    }
    start(963, 399, 0, visible);
    c.translate(-963, -399);
    let grow = e(5.32, 7.22);
    start(963, 399, 0, 0.158 + 0.842 * grow + 0.024 * sin(8 * t) * grow);
    line("#98622e", 14, [0, 0], [0, -159]);
    line("#98622e", 10, [-1, -60], [-46, -111]);
    line("#98622e", 9, [0, -77], [53, -133]);
    for (let d of [-1, 1]) oval(d * 38, -142, 49, 24, green, d * 0.55);
    start(0, -166, 0.04 * sin(t * 3), 0.01 + 0.99 * e(5.4, 6.95));
    for (let [x, y, r, k] of [
      [-57, 23, 51, green],
      [49, 19, 60, green],
      [0, -23, 77, "#00a774"],
      [-48, -11, 51, mint],
      [50, -9, 46, mint],
      [-9, -47, 52, "#52d885"],
      [0, 17, 51, "#19b777"],
    ])
      dot(x, y, r, k);
    for (let i = 0; i < 6; i++) {
      let x = [-62, -31, 11, 54, 75, -6][i],
        y = [5, -48, 28, -27, 18, -12][i];
      start(x, y, t * 0.2 + i, 0.001 + e(6.35 + i * 0.13, 6.76 + i * 0.13));
      for (let j = 0; j < 5; j++)
        dot(8 * cos(j * 1.257), 8 * sin(j * 1.257), 6, white);
      dot(0, 0, 6, gold);
      end();
    }
    end();
    end();
    oval(963, 395, 39, 6, "#ae7847");
    end();
    for (let i = 0; i < 6; i++) {
      let p = u(6.5 + i * 0.17, 7.45 + i * 0.17);
      sparkle(
        962 + 130 * cos(i * 0.88 + 2.2),
        211 + 122 * sin(i * 0.88 + 2.2) - p * 24,
        13 * sin(PI * p),
        gold,
      );
    }
    end();
  }
  function limb(a, b, L, sign, k, w) {
    let x = b[0] - a[0],
      y = b[1] - a[1],
      d = Math.max(1, hypot(x, y)),
      q = (sign * sqrt(Math.max(0, L * L - (d * d) / 4))) / d;
    line(k, w, a, [a[0] + x * 0.5 - y * q, a[1] + y * 0.5 + x * q], b);
  }
  function can(x, y, r) {
    start(x, y, r);
    c.beginPath();
    c.arc(-2, -18, 21, PI, 2 * PI);
    c.strokeStyle = "#006ac7";
    c.lineWidth = 8;
    c.stroke();
    line(blue, 0, [22, 24], [76, -19], [69, -25], [20, 2]);
    line("#005fae", 12, [65, -30], [80, -12]);
    rect(-34, -20, 68, 51, blue, 10);
    rect(-34, 13, 68, 18, "#0074d2", [0, 0, 10, 10]);
    rect(-37, -22, 74, 7, "#0066ba", 3);
    dot(-3, 4, 11, gold);
    line(gold, 0, [-14, 4], [-3, -12], [8, 4]);
    end();
    for (let i = 0; i < 15; i++) {
      let b = (t - 4.79 - i * 0.1) / 0.54;
      if (b < 0 || b > 1) continue;
      let X = x + 76 * cos(r) + 16 * sin(r),
        Y = y + 76 * sin(r) - 16 * cos(r);
      oval(
        X + (960 - X + 14 * sin(i * 8)) * b,
        Y + 16 * b + (376 - Y) * b * b,
        3.4,
        7,
        "#169ff4",
        -0.97 + b * 0.85,
      );
    }
  }
  function frame() {
    c.setTransform(1, 0, 0, 1, 240, 0);
    c.lineJoin = c.lineCap = "round";
    rect(-240, 0, 1440, 460, white);
    // Align both lines to the same width, leaving the full stop to the animated dot.
    for (const [text, size, y, color] of [
      ["BERKHIDMAT UNTUK", 56, 211, "#aa410c"],
      ["MASYARAKAT", 88, 300, navy],
    ]) {
      start(-204, y);
      c.font = "900 " + size + "px Arial,sans-serif";
      c.scale(628 / c.measureText(text).width, 1);
      c.fillStyle = color;
      c.fillText(text, 0, 0);
      end();
    }
    scene();
    if (t < 1.41 || t >= 8.69) can(806, 367, 0);
    if (t < 1.41 || t >= 8.69) {
      // Launch and return along parabolic arcs, anchored at the end of the motto.
      const back = t > 8,
        p = back ? u(8.69, 9.69) : u(0.48, 1.41);
      const point = (q) =>
        back
          ? [mix(690, 444.5, q), mix(224, 290, q) - 588 * q * (1 - q)]
          : [mix(444.5, 722.5, q), mix(290, 370, q) - 678 * q * (1 - q)];
      for (let j = 1; j < 4; j++) {
        const d = p - 0.055 * j;
        if (d > 0 && p < 0.98)
          dot(...point(d), (4 - j) * 2.1 * sin(PI * p), j == 2 ? gold : blue);
      }
      dot(...point(p), back ? mix(28, 10, e(8.69, 9.63)) : 10 + 18 * p, navy);
      return;
    }
    let [hx, hy, px, py, ax, ay, bx, by, wx, wy, vx, vy] = key(
      [1.41, 722.5, 370, 722, 371, 722, 371, 722, 371, 722, 371, 722, 371],
      [1.69, 753, 364, 650, 373, 566, 390, 558, 382, 795, 392, 718, 392],
      [1.88, 751, 371, 648, 381, 558, 391, 565, 391, 788, 392, 716, 392],
      [2.2, 742, 331, 647, 369, 561, 391, 583, 391, 755, 393, 706, 393],
      [2.55, 728, 286, 656, 343, 599, 391, 728, 391, 745, 392, 682, 387],
      [3.17, 691, 194, 684, 301, 646, 391, 731, 391, 748, 298, 622, 298],
      [3.44, 697, 202, 686, 305, 646, 391, 731, 391, 755, 294, 637, 301],
      [3.97, 758, 263, 672, 329, 646, 391, 731, 391, 806, 329, 758, 344],
      [4.48, 714, 204, 688, 306, 646, 391, 731, 391, 793, 236, 765, 281],
      [4.86, 725, 212, 690, 307, 646, 391, 731, 391, 806, 230, 770, 263],
      [6.43, 722, 207, 689, 306, 646, 391, 731, 391, 806, 228, 770, 261],
      [6.7, 714, 204, 688, 306, 646, 391, 731, 391, 793, 236, 765, 281],
      [7.15, 758, 263, 672, 329, 646, 391, 731, 391, 806, 329, 758, 344],
      [7.63, 693, 199, 686, 303, 646, 391, 731, 391, 749, 300, 629, 299],
      [7.91, 689, 198, 686, 303, 646, 391, 731, 391, 744, 300, 604, 182],
      [8.35, 689, 198, 686, 303, 646, 391, 731, 391, 744, 300, 604, 182],
      [8.58, 696, 246, 686, 342, 646, 391, 731, 391, 775, 295, 626, 324],
      [8.69, 690, 224, 690, 224, 690, 224, 690, 224, 690, 224, 690, 224],
    );
    let s = e(1.41, 1.7) * (1 - e(8.58, 8.69)),
      shoulder = [mix(hx, px, 0.36), mix(hy, py, 0.36)],
      hip = [px, py];
    oval(681, 401, 95 * s, 6, "#b3dfdc");
    let tilt = 0.85 * e(4.48, 4.86) * (1 - e(6.43, 6.7)),
      cx = wx - 38 * sin(tilt),
      cy = wy + 38 * cos(tilt);
    if (t < 3.97 || t >= 7.15) {
      cx = 806;
      cy = 367;
    }
    can(cx, cy, tilt);
    if (t > 7.91 && t < 8.35) vx += 20 * sin(((t - 7.91) * PI * 4) / 0.44);
    for (let [x, y, k] of [
      [ax, ay, "#174283"],
      [bx, by, navy],
    ]) {
      limb(hip, [x, y], 49 * s, -1, k, 16 * s);
      line(k, 15 * s, [x, y], [x + 12 * s, y]);
    }
    limb(shoulder, [wx, wy], 49 * s, 1, "#174283", 13 * s);
    line(navy, 19 * s, [hx, hy], hip);
    limb(shoulder, [vx, vy], 49 * s, t > 7.7 ? -1 : 1, navy, 14 * s);
    let ang = atan2(hx - px, py - hy);
    start(...shoulder, ang, s + 0.001);
    line("#ff6300", 10, [-11, -2], [12, -2]);
    line("#ff6300", 8, [-5, 0], [-27, 14 + sin(t * 9) * 3]);
    end();
    dot(hx, hy, 28, navy);
    start(hx, hy, ang, s + 0.001);
    for (let i of [4, 17]) oval(i, -2, 2.6, 3.9, white);
    end();
    for (let i = 0; i < 4; i++) {
      let p = u(1.42, 1.88);
      oval(
        748 + i * 18 * p,
        393 - 45 * sin(p * PI) * ((i % 2) + 0.45),
        4 * (1 - p),
        4 * (1 - p),
        i % 2 ? gold : blue,
      );
    }
  }

  let inView = false,
    paused = false,
    previous = null,
    job = 0;
  function animate(now) {
    if (previous === null) previous = now;
    const elapsed = now - previous;
    if (elapsed >= 32) {
      t = (t + Math.min(100, elapsed) / 1000) % 10;
      previous = now;
      frame();
    }
    job = requestAnimationFrame(animate);
  }
  function sync() {
    cancelAnimationFrame(job);
    previous = null;
    toggle.hidden = motion.matches;
    toggle.textContent = paused ? "▶︎" : "Ⅱ";
    toggle.setAttribute(
      "aria-label",
      paused ? "Sambung animasi" : "Jeda animasi",
    );
    if (motion.matches) {
      t = 0;
      frame();
      return;
    }
    if (inView && !paused && !document.hidden)
      job = requestAnimationFrame(animate);
  }
  frame();
  motto.hidden = true;
  C.style.display = "block";
  toggle.addEventListener("click", () => {
    paused = !paused;
    sync();
  });
  document.addEventListener("visibilitychange", sync);
  motion.addEventListener("change", sync);
  new IntersectionObserver(
    ([entry]) => {
      inView = entry.isIntersecting;
      sync();
    },
    { threshold: 0.1 },
  ).observe(C);
  sync();
})();
