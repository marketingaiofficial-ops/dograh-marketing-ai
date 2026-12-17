// Chart colours for the Analytics page. Validated categorical slots (light and
// dark steps chosen per surface), a one-hue sequential ramp for the heatmap, and
// a blue/gray/red diverging trio for sentiment. Defined once as CSS variables so
// light/dark switch in one place and charts reference roles, not hex.
export const VIZ_STYLE = `
.viz-root {
  --viz-series-1: #257de0;
  --viz-series-2: #f47230;
  --viz-series-3: #00b894;
  --viz-ink-1: #191919;
  --viz-ink-2: #666666;
  --viz-grid: #e7e7e7;
  --viz-axis: #c2c2c2;
  --viz-neutral: #c9c9c9;
  --viz-pos: #257de0;
  --viz-neg: #ec4647;
  --viz-good: #006c10;
  --viz-bad: #dc3c3d;
  --viz-track: rgba(11, 11, 11, 0.06);
  --viz-seq-0: #f1f5fb;
  --viz-seq-1: #cce3fd;
  --viz-seq-2: #9dc8f7;
  --viz-seq-3: #6aabf1;
  --viz-seq-4: #338ced;
  --viz-seq-5: #2370cd;
  --viz-seq-6: #1757ac;
  --viz-seq-7: #0e3d7e;
}
.dark .viz-root {
  --viz-series-1: #338ced;
  --viz-series-2: #e76624;
  --viz-series-3: #00a888;
  --viz-ink-1: #efefef;
  --viz-ink-2: #9c9c9c;
  --viz-grid: #303030;
  --viz-axis: #474747;
  --viz-neutral: #5a5a5a;
  --viz-pos: #338ced;
  --viz-neg: #eb6263;
  --viz-good: #53c556;
  --viz-bad: #eb6263;
  --viz-track: rgba(255, 255, 255, 0.07);
  --viz-seq-0: #1e2430;
  --viz-seq-1: #0e3d7e;
  --viz-seq-2: #0f4a96;
  --viz-seq-3: #1757ac;
  --viz-seq-4: #2370cd;
  --viz-seq-5: #338ced;
  --viz-seq-6: #6aabf1;
  --viz-seq-7: #9dc8f7;
}
`;

export const SERIES = ['var(--viz-series-1)', 'var(--viz-series-2)', 'var(--viz-series-3)'];

export const AXIS_TICK = { fill: 'var(--viz-ink-2)', fontSize: 11 };
