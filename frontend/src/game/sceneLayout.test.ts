import { describe, expect, it } from 'vitest';
import fc from 'fast-check';
import {
  computeBubbleLayout,
  computeFitCameraZoom,
  getActivityIcon,
  truncateBubbleText,
  WORLD_HEIGHT,
  WORLD_WIDTH,
} from './sceneLayout';

describe('sceneLayout deterministic unit tests', () => {
  it('assigns distinct role-specific icons when villagers are WORKING (BUG-07)', () => {
    const roles = ['Baker', 'Blacksmith', 'Herbalist', 'Librarian', 'Farmer', 'Innkeeper', 'Carpenter', 'Tailor', 'Fisher', 'Potter'];
    const icons = roles.map((r) => getActivityIcon('WORKING', r));
    expect(new Set(icons).size).toBe(roles.length);
    expect(getActivityIcon('SLEEPING', 'Baker')).toBe('💤');
    expect(getActivityIcon('SOCIALIZING', 'Farmer')).toBe('💬');
    expect(getActivityIcon('SHOPPING', 'Librarian')).toBe('🛒');
  });

  it('truncates speech bubbles cleanly on word boundaries (BUG-05)', () => {
    const msg = 'Welcome in, Nora! You look like you could use a moment to rest—how are you holding up?';
    const truncated = truncateBubbleText(msg, 64);
    expect(truncated.length).toBeLessThanOrEqual(64);
    expect(truncated.endsWith('…')).toBe(true);
    expect(truncated).not.toMatch(/ar…$/);
  });

  it('clamps bubbles at map edges and flips below sprite near top edge (BUG-05)', () => {
    const topLeft = computeBubbleLayout(12, 16, 160, 36);
    expect(topLeft.flippedBelow).toBe(true);
    expect(topLeft.x - topLeft.width / 2).toBeGreaterThanOrEqual(6);
    expect(topLeft.y - topLeft.height / 2).toBeGreaterThanOrEqual(6);

    const bottomRight = computeBubbleLayout(1010, 750, 180, 44);
    expect(bottomRight.x + bottomRight.width / 2).toBeLessThanOrEqual(WORLD_WIDTH - 6);
    expect(bottomRight.y + bottomRight.height / 2).toBeLessThanOrEqual(WORLD_HEIGHT - 6);
  });

  it('computes responsive fit zoom across desktop and tablet viewports (BUG-07)', () => {
    expect(computeFitCameraZoom(1600, 1100)).toBeGreaterThan(1.0);
    expect(computeFitCameraZoom(1440, 900)).toBeCloseTo(900 / WORLD_HEIGHT, 2);
    expect(computeFitCameraZoom(800, 700)).toBeCloseTo(800 / WORLD_WIDTH, 2);
    expect(computeFitCameraZoom(0, 0)).toBe(1);
  });
});

describe('sceneLayout property-based tests (fast-check)', () => {
  it('always keeps speech bubbles strictly inside world bounds for all sprite positions and sizes', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: WORLD_WIDTH }),
        fc.integer({ min: 0, max: WORLD_HEIGHT }),
        fc.integer({ min: 40, max: 200 }),
        fc.integer({ min: 22, max: 90 }),
        (sx, sy, bw, bh) => {
          const layout = computeBubbleLayout(sx, sy, bw, bh, WORLD_WIDTH, WORLD_HEIGHT);
          expect(layout.x - layout.width / 2).toBeGreaterThanOrEqual(0);
          expect(layout.x + layout.width / 2).toBeLessThanOrEqual(WORLD_WIDTH);
          expect(layout.y - layout.height / 2).toBeGreaterThanOrEqual(0);
          expect(layout.y + layout.height / 2).toBeLessThanOrEqual(WORLD_HEIGHT);
        },
      ),
      { numRuns: 80 },
    );
  });

  it('never exceeds maxLen on arbitrary strings in truncateBubbleText', () => {
    fc.assert(
      fc.property(
        fc.string({ minLength: 0, maxLength: 300 }),
        fc.integer({ min: 10, max: 120 }),
        (txt, maxLen) => {
          const out = truncateBubbleText(txt, maxLen);
          expect(out.length).toBeLessThanOrEqual(maxLen);
        },
      ),
      { numRuns: 80 },
    );
  });
});
