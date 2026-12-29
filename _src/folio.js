// An orthographic stack of bent sheets. Integrating a changing tangent keeps
// the width of a leaf constant while the ends lift and the spine flexes.
const { sin, cos, PI, exp, max, min } = Math;
const clamp = (v, a, b) => min(b, max(a, v));
const tint = (a, b, t) =>
  a.map((k, i) => Math.round(k + (b[i] - k) * clamp(t, 0, 1)));
const rgb = (v) => "rgb(" + v.join(",") + ")";
const ink = [8, 16, 112],
  blue = [29, 67, 237],
  sky = [136, 183, 255];
const N = 48,
  count = 46;

export function folio(canvas) {
  const ctx = canvas.getContext("2d");
  const state = {
    time: 0,
    x: 0,
    y: 0,
    travel: 0,
    fan: 0,
    sweep: 0,
    reveal: 1,
    phase: 0,
    burst: 0,
  };
  function size() {
    const w = Math.min(
      1660,
      Math.round(
        canvas.clientWidth * Math.min(2.4, window.devicePixelRatio + 0.45),
      ),
    );
    if (w && canvas.width !== w) {
      canvas.width = w;
      canvas.height = Math.round(w * 0.86);
    }
    draw();
  }
  function draw() {
    const { time: t, x, y, travel, fan, sweep, reveal, phase, burst } = state;
    const scale = canvas.width / 800;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, 800, 690);
    const yaw = 0.44 + 0.13 * x + 0.055 * sin(t * 0.56) - travel * 0.38;
    const pitch = 0.57 + 0.055 * y + 0.035 * sin(t * 0.73) + 0.12 * travel;
    const sp = sin(pitch),
      cp = cos(pitch);
    const lev = 7 * sin(t * 1.04);
    ctx.save();
    ctx.translate(405 + 16 * x, 577);
    ctx.scale(1, 0.18);
    ctx.rotate(-0.04);
    const shadow = ctx.createRadialGradient(0, 0, 10, 0, 0, 315);
    shadow.addColorStop(0, "rgba(16,38,112," + (0.19 - lev * 0.002) + ")");
    shadow.addColorStop(0.5, "rgba(31,53,125,.085)");
    shadow.addColorStop(1, "rgba(77,103,173,0)");
    ctx.fillStyle = shadow;
    ctx.fillRect(-320, -320, 640, 640);
    ctx.restore();
    const squeeze =
      1 - 0.167 * burst - 0.073 * travel - 0.071 * fan - 0.155 * (1 - reveal);
    ctx.translate(400, 344);
    ctx.scale(squeeze, squeeze);
    ctx.translate(-400, -344);
    for (let j = 0; j < count; j++) {
      const v = j / (count - 1);
      const delay = (1 - reveal) * (1 - v * 0.4);
      const ripple = sin(v * 5.8 - phase * PI * 2) * burst;
      const peel = exp(-(((travel * 1.5 - 1.28 + v) / 0.235) ** 2));
      const spread = fan * 0.52 + travel * 0.42 + burst * 0.4;
      const theta =
        yaw +
        (v - 0.5) * (0.26 + 0.27 * spread) +
        0.05 * sin(t * 0.86 + v * 4) -
        delay * 0.5 +
        0.45 * ripple -
        0.36 * peel;
      const c = cos(theta),
        s = sin(theta);
      const dz = 305;
      const dx = s * dz,
        dy = c * sp * dz;
      const gap =
        (v - 0.5) * (190 + 102 * spread) +
        burst * (v < 0.23 ? -54 : v > 0.74 ? 54 : 0) +
        sin(v * PI * 2 - t * 0.93) * 6;
      const lift = 18 * exp(-((v - 0.5 - 0.48 * sweep) ** 2) * 54) * fan;
      const ox =
        404 +
        (v - 0.5) * (61 + 85 * spread) +
        10 * sin(v * 4.7 + t * 0.78) +
        x * 10;
      const oy =
        339 -
        gap -
        lift +
        lev -
        peel * 73 -
        ripple * 34 +
        y * 9 +
        14 * sin(v * 2.6 + t * 0.86) +
        delay * (v - 0.28) * 280;
      const step = 525 / N,
        pts = [],
        slopes = [];
      let u = 0,
        h = 0;
      const limit = 0.83 * Math.atan2(sp, Math.abs(s) * cp);
      const bend = -0.52 + v * 2.3 + 0.35 * sin(t * 0.83) + x * 0.4;
      const slopeBias =
        0.16 * (v - 0.5) +
        0.09 * cos(t * 0.76 + v * 4) +
        0.34 * ripple -
        0.36 * peel;
      for (let i = 0; i <= N; i++) {
        const a = (i - 0.5) / N;
        const raw = 0.83 * sin(a * PI * 1.86 + bend) + slopeBias;
        // Limit the slope at grazing angles so the surface never folds through its print.
        const slope = raw < 0 ? limit * Math.tanh(raw / limit) : raw;
        if (i) {
          u += step * cos(slope);
          h += step * sin(slope);
        }
        pts.push([u * c, -u * s * sp - h * cp]);
        slopes.push(slope);
      }
      const mx = pts[N][0] / 2,
        my = (max(...pts.map((p) => p[1])) + min(...pts.map((p) => p[1]))) / 2;
      for (const p of pts) {
        p[0] += ox - mx - dx / 2;
        p[1] += oy - my - dy / 2;
      }
      const isTop = j === count - 1,
        white = (j > 29 && j < 34) || (j > 36 && j < 39) || j === 40;
      const path = new Path2D();
      const edge = new Path2D();
      path.moveTo(...pts[0]);
      for (const p of pts) path.lineTo(...p);
      edge.moveTo(pts[N][0], pts[N][1]);
      for (let i = N; i >= 0; i--) {
        const p = pts[i];
        path.lineTo(p[0] + dx, p[1] + dy);
        edge.lineTo(p[0] + dx, p[1] + dy);
      }
      path.closePath();
      const spanX = pts[N][0] - pts[0][0],
        spanY = pts[N][1] - pts[0][1];
      const projection = (spanX * dy - spanY * dx) / (dx * dx + dy * dy);
      const grad = ctx.createLinearGradient(
        ...pts[0],
        pts[0][0] + projection * dy,
        pts[0][1] - projection * dx,
      );
      const rim = ctx.createLinearGradient(
        pts[0][0] + dx,
        0,
        pts[N][0] + dx,
        0,
      );
      for (let i = 0; i <= N; i += 3) {
        const k = clamp(
          ((pts[i][0] - pts[0][0]) * dy - (pts[i][1] - pts[0][1]) * dx) /
            (spanX * dy - spanY * dx),
          0,
          1,
        );
        const l =
          0.45 +
          0.43 * sin(slopes[i] * 2.2 + 0.27) +
          0.04 * sin(v * 9 + t * 0.6) +
          0.1 * v +
          0.13 * exp(-(((i / N - 0.28 - 0.12 * sin(t * 0.77)) / 0.1) ** 2));
        let color = white
          ? tint([117, 143, 201], [249, 252, 255], l)
          : l < 0.6
            ? tint(ink, blue, l / 0.6)
            : tint(blue, sky, (l - 0.6) * 1.65);
        if (!isTop)
          color = tint(
            color,
            white ? [69, 95, 164] : [1, 7, 66],
            0.15 + 0.29 * (1 - v),
          );
        grad.addColorStop(k, rgb(color));
        if (i % 3 === 0)
          rim.addColorStop(
            k,
            rgb(tint(color, [226, 247, 255], white ? 0.77 : 0.19 + 0.44 * l)),
          );
      }
      // Each sixth sheet leaves a brief, offset contour at the peak of a flip.
      // These are projections of its actual silhouette, not CSS translations of the bitmap.
      if (burst > 0.02 && j % 6 === 0) {
        ctx.save();
        ctx.translate(400, 344);
        const amount = burst * (0.09 + 0.11 * (1 - v));
        ctx.scale(1 + amount, 1 + amount);
        ctx.rotate(ripple * 0.15);
        ctx.translate(-400 + ripple * 25, -344 + (v - 0.5) * 90 * burst);
        ctx.lineWidth = 1.1;
        ctx.strokeStyle = "rgba(36,79,243," + 0.36 * burst + ")";
        ctx.stroke(path);
        ctx.restore();
      }
      ctx.fillStyle = grad;
      ctx.fill(path);
      ctx.lineJoin = "round";
      ctx.lineWidth = isTop ? 1.3 : 1;
      ctx.strokeStyle = rim;
      ctx.stroke(isTop ? path : edge);
      if (!isTop) {
        ctx.beginPath();
        ctx.moveTo(...pts[0]);
        ctx.lineTo(pts[0][0] + dx, pts[0][1] + dy);
        ctx.strokeStyle = white
          ? "rgba(238,249,255,.9)"
          : "rgba(181,218,255,.59)";
        ctx.stroke();
      }
      if (!isTop) continue;
      // Map the print to the same curved surface as the paper.
      function point(a, b) {
        const i = clamp(Math.floor(a * N), 0, N - 1),
          r = a * N - i;
        return [
          pts[i][0] * (1 - r) + pts[i + 1][0] * r + b * dx,
          pts[i][1] * (1 - r) + pts[i + 1][1] * r + b * dy,
        ];
      }
      function line(a, b, z, w, opacity, width) {
        ctx.beginPath();
        ctx.moveTo(...point(a, b));
        for (let i = 1; i <= N; i++)
          ctx.lineTo(...point(a + ((z - a) * i) / N, b + ((w - b) * i) / N));
        ctx.strokeStyle = "rgba(244,250,255," + opacity + ")";
        ctx.lineWidth = width;
        ctx.stroke();
      }
      for (let i = 0; i < 18; i++)
        line(
          0.49,
          0.17 + i * 0.038,
          0.87 + 0.041 * sin(i * 5),
          0.17 + i * 0.038,
          0.38,
          0.85,
        );
      for (let i = 0; i < 3; i++)
        line(
          0.1,
          0.73 + i * 0.034,
          0.33 - i * 0.044,
          0.73 + i * 0.034,
          0.75,
          1.15,
        );
      const paths = [
        [12, 16, 42, 16, 42, 34, 30, 34, 30, 94, 42, 94, 42, 112, 12, 112],
        [86, 16, 116, 16, 116, 112, 86, 112, 86, 94, 98, 94, 98, 34, 86, 34],
        [42, 48, 60, 30, 75, 30, 75, 98, 57, 98, 57, 57, 54, 60],
      ];
      for (const coords of paths) {
        ctx.beginPath();
        for (let i = 0; i < coords.length; i += 2)
          ctx.lineTo(
            ...point(
              0.09 + coords[i] * 0.00173,
              0.14 + coords[i + 1] * 0.00318,
            ),
          );
        ctx.closePath();
        ctx.fillStyle = "rgba(246,251,255,.95)";
        ctx.fill();
      }
    }
  }
  return { size, draw, state };
}
