// ST-M03 unit test of the pure swipe decision (threshold / direction / vertical / edge / timing). Exit 0 only if all pass.
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const src = readFileSync(new URL('../app/src/main/web/m03-mobile.js', import.meta.url), 'utf8');
const ctx = { window: {} }; ctx.window = ctx; vm.createContext(ctx); vm.runInContext(src, ctx);
const { classifySwipe: c, SWIPE, dragOffset: d, releaseDir: r } = ctx.__m03;
let fails = 0, n = 0;
const t = (label, got, want) => { n++; const ok = got === want; if (!ok) fails++; console.log((ok ? 'PASS ' : 'FAIL ') + label + (ok ? '' : `  got=${got} want=${want}`)); };
const W = 390, S = (x, y) => ({ x, y, t: 0 }), E = (x, y, ms = 200) => ({ x, y, t: ms });
t('left swipe 120px -> next', c(S(300, 400), E(180, 410), W), 'next');
t('right swipe 120px -> prev', c(S(100, 400), E(220, 395), W), 'prev');
t('exactly min threshold -> accepted', c(S(300, 400), E(300 - SWIPE.minDx, 400), W), 'next');
t('just below threshold -> none', c(S(300, 400), E(300 - SWIPE.minDx + 1, 400), W), null);
t('tap (no movement) -> none', c(S(200, 400), E(200, 400, 80), W), null);
t('vertical scroll -> none', c(S(200, 300), E(205, 600), W), null);
t('diagonal (dx 100, dy 70) -> none (ratio)', c(S(300, 400), E(200, 470), W), null);
t('shallow diagonal (dx 140, dy 60) -> next', c(S(300, 400), E(160, 460), W), 'next');
t('dy over maxDy even with big dx -> none', c(S(350, 300), E(0 + 30, 300 + SWIPE.maxDy + 1), W), null);
t('slow drag > maxMs -> none', c(S(300, 400), E(150, 400, SWIPE.maxMs + 1), W), null);
t('start in left edge zone -> none', c(S(10, 400), E(150, 400), W), null);
t('start in right edge zone -> none', c(S(W - 10, 400), E(W - 160, 400), W), null);
t('negative time -> none', c(S(300, 400), E(150, 400, -5), W), null);
t('missing end -> none', c(S(300, 400), null, W), null);
// finger-follow offset: 1:1 when the direction can navigate (clamped to the viewport), damped + capped at a boundary
t('drag 1:1 when navigable', d(-120, true, W), -120);
t('drag clamped to viewport width', d(-900, true, W), -W);
t('boundary drag is damped (25%)', d(80, false, W), 20);
t('boundary drag capped at 36px', d(300, false, W), 36);
t('boundary drag, left direction', d(-300, false, W), -36);
t('no drag -> 0', d(0, false, W) === 0 ? 0 : 1, 0);
// release: quick flick (classifySwipe) or a slow drag beyond 40% of the width; short slow drags snap back
t('quick flick releases next', r(S(300, 400), E(180, 410), W), 'next');
t('slow drag past 40% width releases prev', r(S(60, 400), E(60 + Math.ceil(W * 0.4), 400, 1500), W), 'prev');
t('slow drag below 40% width snaps back', r(S(60, 400), E(60 + Math.floor(W * 0.4) - 2, 400, 1500), W), null);
t('slow vertical-ish drag snaps back', r(S(60, 300), E(260, 500, 1500), W), null);
t('release with missing end -> none', r(S(300, 400), null, W), null);
console.log(`RESULT ${fails ? 'FAIL' : 'PASS'} passes=${n - fails} fails=${fails}`);
process.exit(fails ? 1 : 0);
