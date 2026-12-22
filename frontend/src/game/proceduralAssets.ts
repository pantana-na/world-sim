import Phaser from 'phaser';
import type { VillagerState } from '../types/world';

/** HiDPI 2x texture scale (64x64 procedural art rendered smoothly into 32x32 world tiles). */
export const TEXTURE_SCALE = 2;
const BASE_TILE = 32;
const TEX_SIZE = BASE_TILE * TEXTURE_SCALE; // 64px

function createHiDpiTexture(
  scene: Phaser.Scene,
  key: string,
  width: number,
  height: number,
  draw: (ctx: CanvasRenderingContext2D, s: number) => void,
): void {
  if (scene.textures.exists(key)) return;
  const tex = scene.textures.createCanvas(key, width, height);
  if (!tex) return;
  const ctx = tex.getContext();
  ctx.imageSmoothingEnabled = true;
  draw(ctx, TEXTURE_SCALE);
  tex.refresh();
}

export function generateProceduralTileTextures(scene: Phaser.Scene): void {
  // 0: Lush Meadow Grass
  createHiDpiTexture(scene, 'tile-0', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    const grad = ctx.createLinearGradient(0, 0, 0, TEX_SIZE);
    grad.addColorStop(0, '#3e7f3a');
    grad.addColorStop(1, '#367133');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.fillStyle = '#4e9647';
    for (const [x, y] of [[5, 6], [19, 14], [11, 24], [25, 22]]) {
      ctx.fillRect(x * s, y * s, 2 * s, 3 * s);
      ctx.fillRect((x + 1.5) * s, (y + 1) * s, 1.5 * s, 2 * s);
    }
    ctx.fillStyle = '#2d5f2b';
    ctx.fillRect(14 * s, 10 * s, 3 * s, 1.5 * s);
    ctx.fillRect(4 * s, 26 * s, 3 * s, 1.5 * s);
  });

  // 1: Sunlit Clover Grass
  createHiDpiTexture(scene, 'tile-1', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#44893e';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.fillStyle = '#5da94e';
    for (const [cx, cy] of [[8, 9], [22, 20], [16, 12]]) {
      ctx.beginPath();
      ctx.arc(cx * s, cy * s, 2.2 * s, 0, Math.PI * 2);
      ctx.arc((cx + 2) * s, (cy + 1) * s, 2 * s, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = '#fef08a';
    ctx.fillRect(9 * s, 8 * s, 1.5 * s, 1.5 * s);
    ctx.fillRect(23 * s, 19 * s, 1.5 * s, 1.5 * s);
  });

  // 2: Warm Village Dirt Path with Pebbles
  createHiDpiTexture(scene, 'tile-2', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#be9868';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.fillStyle = '#ad8555';
    ctx.beginPath();
    ctx.ellipse(8 * s, 7 * s, 4 * s, 2 * s, 0.2, 0, Math.PI * 2);
    ctx.ellipse(22 * s, 19 * s, 5 * s, 2.2 * s, -0.1, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#d3b283';
    ctx.beginPath();
    ctx.ellipse(14 * s, 25 * s, 3.5 * s, 1.6 * s, 0, 0, Math.PI * 2);
    ctx.ellipse(24 * s, 8 * s, 2.5 * s, 1.4 * s, 0, 0, Math.PI * 2);
    ctx.fill();
  });

  // 3: Beveled Cobblestone Town Square
  createHiDpiTexture(scene, 'tile-3', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#647080';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    const stones = [
      [1.5, 1.5, 13, 13, '#98a3b3'],
      [16.5, 1.5, 14, 13, '#8e99aa'],
      [1.5, 16.5, 14, 14, '#8d97a8'],
      [17.5, 16.5, 13, 14, '#9ba6b6'],
    ] as const;
    for (const [x, y, w, h, fill] of stones) {
      ctx.fillStyle = fill;
      ctx.fillRect(x * s, y * s, w * s, h * s);
      ctx.fillStyle = 'rgba(255,255,255,0.22)';
      ctx.fillRect(x * s, y * s, w * s, 1.5 * s);
      ctx.fillStyle = 'rgba(15,23,42,0.22)';
      ctx.fillRect(x * s, (y + h - 1.5) * s, w * s, 1.5 * s);
    }
  });

  // 4: Shimmering Willow Creek / Pond Water
  createHiDpiTexture(scene, 'tile-4', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    const grad = ctx.createLinearGradient(0, 0, TEX_SIZE, TEX_SIZE);
    grad.addColorStop(0, '#1d4ed8');
    grad.addColorStop(0.5, '#2563eb');
    grad.addColorStop(1, '#0284c7');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.strokeStyle = 'rgba(186, 230, 253, 0.55)';
    ctx.lineWidth = 1.6 * s;
    ctx.lineCap = 'round';
    for (const [x, y, len] of [[4, 9, 10], [16, 20, 11], [7, 26, 8]]) {
      ctx.beginPath();
      ctx.moveTo(x * s, y * s);
      ctx.quadraticCurveTo((x + len / 2) * s, (y - 1.8) * s, (x + len) * s, y * s);
      ctx.stroke();
    }
  });

  // 5: Half-Timbered Cottage Wall with Mortar & Beam
  createHiDpiTexture(scene, 'tile-5', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#7c5338';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.fillStyle = '#a47551';
    ctx.fillRect(2 * s, 2 * s, 28 * s, 12 * s);
    ctx.fillRect(2 * s, 18 * s, 28 * s, 12 * s);
    ctx.fillStyle = 'rgba(255,248,220,0.14)';
    ctx.fillRect(2 * s, 2 * s, 28 * s, 2 * s);
    ctx.fillStyle = '#4a2e1d';
    ctx.fillRect(0, 14.5 * s, TEX_SIZE, 2.5 * s);
    ctx.fillRect(14.5 * s, 0, 2.5 * s, 15 * s);
    ctx.fillRect(0, 30 * s, TEX_SIZE, 2 * s);
  });

  // 6: Terracotta Shingle Roof with Highlights
  createHiDpiTexture(scene, 'tile-6', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#7c2d12';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    for (let row = 0; row < 4; row++) {
      const y = row * 8;
      ctx.fillStyle = row % 2 === 0 ? '#c2410c' : '#b43a0a';
      ctx.fillRect(1 * s, (y + 1) * s, 30 * s, 6 * s);
      ctx.fillStyle = 'rgba(254,215,170,0.22)';
      ctx.fillRect(1 * s, (y + 1) * s, 30 * s, 1.5 * s);
      ctx.fillStyle = 'rgba(40,12,4,0.35)';
      for (let col = 8; col < 32; col += 8) {
        const offset = (row % 2) * 4;
        ctx.fillRect((col - offset) * s, (y + 1) * s, 1 * s, 6 * s);
      }
    }
  });

  // 7: Artisan Slate Shingle Roof
  createHiDpiTexture(scene, 'tile-7', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#1e293b';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    for (let row = 0; row < 4; row++) {
      const y = row * 8;
      ctx.fillStyle = row % 2 === 0 ? '#475569' : '#3b495e';
      ctx.fillRect(1 * s, (y + 1) * s, 30 * s, 6 * s);
      ctx.fillStyle = 'rgba(226,232,240,0.18)';
      ctx.fillRect(1 * s, (y + 1) * s, 30 * s, 1.2 * s);
      ctx.fillStyle = 'rgba(15,23,42,0.35)';
      for (let col = 8; col < 32; col += 8) {
        const offset = (row % 2) * 4;
        ctx.fillRect((col - offset) * s, (y + 1) * s, 1 * s, 6 * s);
      }
    }
  });

  // 8: Polished Warm Wood Plank Floor
  createHiDpiTexture(scene, 'tile-8', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#d6a574';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.fillStyle = '#c89563';
    ctx.fillRect(0, 8 * s, TEX_SIZE, 8 * s);
    ctx.fillRect(0, 24 * s, TEX_SIZE, 8 * s);
    ctx.fillStyle = '#a37246';
    for (const y of [7.5, 15.5, 23.5, 31.5]) {
      ctx.fillRect(0, y * s, TEX_SIZE, 1 * s);
    }
    ctx.fillStyle = 'rgba(255,255,255,0.12)';
    ctx.fillRect(0, 0, TEX_SIZE, 1 * s);
    ctx.fillRect(0, 16 * s, TEX_SIZE, 1 * s);
  });

  // 9: Rich Farm Furrows & Leafy Sprouts
  createHiDpiTexture(scene, 'tile-9', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#6b4423';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.fillStyle = '#4e2f16';
    ctx.fillRect(0, 7 * s, TEX_SIZE, 4 * s);
    ctx.fillRect(0, 19 * s, TEX_SIZE, 4 * s);
    for (const [cx, cy] of [[7, 7], [21, 7], [11, 19], [25, 19]]) {
      ctx.fillStyle = '#65a30d';
      ctx.beginPath();
      ctx.ellipse(cx * s, cy * s, 3.2 * s, 2.2 * s, -0.3, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#a3e635';
      ctx.beginPath();
      ctx.ellipse((cx + 1.5) * s, (cy - 1) * s, 2.2 * s, 1.6 * s, 0.3, 0, Math.PI * 2);
      ctx.fill();
    }
  });

  // 10: Layered Oak Tree Canopy (transparent backdrop)
  createHiDpiTexture(scene, 'tile-10', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    // Ground shadow
    ctx.fillStyle = 'rgba(15, 23, 42, 0.28)';
    ctx.beginPath();
    ctx.ellipse(16 * s, 29 * s, 11 * s, 3.2 * s, 0, 0, Math.PI * 2);
    ctx.fill();
    // Bark trunk
    ctx.fillStyle = '#5c341d';
    ctx.fillRect(12.5 * s, 18 * s, 7 * s, 12 * s);
    ctx.fillStyle = '#784527';
    ctx.fillRect(13.5 * s, 18 * s, 3 * s, 12 * s);
    // Deep canopy
    ctx.fillStyle = '#14532d';
    ctx.beginPath();
    ctx.arc(16 * s, 14 * s, 12 * s, 0, Math.PI * 2);
    ctx.fill();
    // Mid foliage puffs
    ctx.fillStyle = '#16a34a';
    ctx.beginPath();
    ctx.arc(12 * s, 12 * s, 7.5 * s, 0, Math.PI * 2);
    ctx.arc(20 * s, 13 * s, 7 * s, 0, Math.PI * 2);
    ctx.arc(16 * s, 9 * s, 7 * s, 0, Math.PI * 2);
    ctx.fill();
    // Sunlit crown highlights
    ctx.fillStyle = '#4ade80';
    ctx.beginPath();
    ctx.arc(13 * s, 9 * s, 4.2 * s, 0, Math.PI * 2);
    ctx.arc(18.5 * s, 10 * s, 3.2 * s, 0, Math.PI * 2);
    ctx.fill();
  });

  // 11: Vibrant Wildflowers
  createHiDpiTexture(scene, 'tile-11', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    const blossoms = [
      [8, 16, '#facc15', '#fef08a'],
      [21, 10, '#f472b6', '#fbcfe8'],
      [14, 22, '#38bdf8', '#bae6fd'],
      [24, 23, '#c084fc', '#f3e8ff'],
    ] as const;
    for (const [fx, fy, petal, center] of blossoms) {
      ctx.fillStyle = '#16a34a';
      ctx.fillRect((fx - 0.6) * s, (fy + 1.5) * s, 1.3 * s, 5 * s);
      ctx.fillStyle = petal;
      ctx.beginPath();
      ctx.arc(fx * s, fy * s, 2.4 * s, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = center;
      ctx.beginPath();
      ctx.arc(fx * s, fy * s, 1 * s, 0, Math.PI * 2);
      ctx.fill();
    }
  });

  // 12: Warm Arched Wooden Doorway with Brass Handle
  createHiDpiTexture(scene, 'tile-12', TEX_SIZE, TEX_SIZE, (ctx, s) => {
    ctx.fillStyle = '#d4a373';
    ctx.fillRect(0, 0, TEX_SIZE, TEX_SIZE);
    ctx.fillStyle = '#5c2d0c';
    ctx.fillRect(5 * s, 2 * s, 22 * s, 29 * s);
    ctx.fillStyle = '#92400e';
    ctx.fillRect(7 * s, 4 * s, 18 * s, 26 * s);
    ctx.fillStyle = '#78350f';
    ctx.fillRect(15.5 * s, 4 * s, 1 * s, 26 * s);
    ctx.fillStyle = '#fbbf24';
    ctx.beginPath();
    ctx.arc(21 * s, 17 * s, 1.8 * s, 0, Math.PI * 2);
    ctx.fill();
  });
}

interface CharacterStyle {
  hair: string;
  skin: string;
  apron: string;
  longHair?: boolean;
  hatColor?: string;
}

const VILLAGER_STYLE_MAP: Record<string, CharacterStyle> = {
  'clara-baker': { hair: '#78350f', skin: '#fed7aa', apron: '#fff7ed', longHair: true },
  'bram-blacksmith': { hair: '#1e293b', skin: '#f5c299', apron: '#451a03' },
  'mei-herbalist': { hair: '#0f172a', skin: '#fde2c4', apron: '#dcfce7', longHair: true },
  'owen-librarian': { hair: '#64748b', skin: '#fed7aa', apron: '#e0e7ff' },
  'tariq-farmer': { hair: '#292524', skin: '#d6a17a', apron: '#fef3c7', hatColor: '#d97706' },
  'nora-innkeeper': { hair: '#9a3412', skin: '#fed7aa', apron: '#fef2f2', longHair: true },
  'darius-carpenter': { hair: '#451a03', skin: '#e8b48a', apron: '#78350f' },
  'elena-tailor': { hair: '#3b0764', skin: '#fde2c4', apron: '#fce7f3', longHair: true },
  'mateo-fisher': { hair: '#1c1917', skin: '#d9a47e', apron: '#e0f2fe', hatColor: '#0369a1' },
  'priya-potter': { hair: '#18181b', skin: '#c68b59', apron: '#ffedd5', longHair: true },
};

function drawCharacterSprite(
  ctx: CanvasRenderingContext2D,
  s: number,
  tunicColor: string,
  style: CharacterStyle,
  isPlayer = false,
): void {
  // Soft elliptical ground shadow
  ctx.fillStyle = 'rgba(15, 23, 42, 0.34)';
  ctx.beginPath();
  ctx.ellipse(16 * s, 28.5 * s, 9.5 * s, 3 * s, 0, 0, Math.PI * 2);
  ctx.fill();

  // Boots
  ctx.fillStyle = '#1e293b';
  ctx.fillRect(10 * s, 24 * s, 4.5 * s, 4.5 * s);
  ctx.fillRect(17.5 * s, 24 * s, 4.5 * s, 4.5 * s);

  // Tunic / Cloak torso with slight shoulder rounding
  ctx.fillStyle = tunicColor;
  ctx.beginPath();
  ctx.roundRect(8 * s, 13.5 * s, 16 * s, 11.5 * s, 3 * s);
  ctx.fill();
  ctx.strokeStyle = 'rgba(15,23,42,0.45)';
  ctx.lineWidth = 1 * s;
  ctx.stroke();

  // Apron or traveler sash
  ctx.fillStyle = style.apron;
  if (isPlayer) {
    ctx.beginPath();
    ctx.moveTo(10 * s, 14 * s);
    ctx.lineTo(22 * s, 23 * s);
    ctx.lineTo(19 * s, 24.5 * s);
    ctx.lineTo(9 * s, 16.5 * s);
    ctx.closePath();
    ctx.fill();
  } else {
    ctx.fillRect(11.5 * s, 16 * s, 9 * s, 7.5 * s);
  }

  // Arms
  ctx.fillStyle = tunicColor;
  ctx.fillRect(6 * s, 15 * s, 2.5 * s, 7 * s);
  ctx.fillRect(23.5 * s, 15 * s, 2.5 * s, 7 * s);
  ctx.fillStyle = style.skin;
  ctx.fillRect(6 * s, 21.5 * s, 2.5 * s, 2 * s);
  ctx.fillRect(23.5 * s, 21.5 * s, 2.5 * s, 2 * s);

  // Back hair for long hairstyles
  if (style.longHair) {
    ctx.fillStyle = style.hair;
    ctx.beginPath();
    ctx.roundRect(8.5 * s, 5 * s, 15 * s, 11 * s, 4 * s);
    ctx.fill();
  }

  // Head
  ctx.fillStyle = style.skin;
  ctx.beginPath();
  ctx.arc(16 * s, 9 * s, 6.2 * s, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = 'rgba(15,23,42,0.35)';
  ctx.lineWidth = 0.8 * s;
  ctx.stroke();

  // Top Hair / Cap
  ctx.fillStyle = style.hair;
  ctx.beginPath();
  ctx.arc(16 * s, 7.2 * s, 6.4 * s, Math.PI, Math.PI * 2);
  ctx.fill();
  ctx.fillRect(10 * s, 5.2 * s, 12 * s, 2.4 * s);

  if (style.hatColor) {
    ctx.fillStyle = style.hatColor;
    ctx.fillRect(8 * s, 4.2 * s, 16 * s, 2 * s);
    ctx.beginPath();
    ctx.roundRect(10.5 * s, 1.5 * s, 11 * s, 3.4 * s, 1.5 * s);
    ctx.fill();
  }

  // Expressive Eyes & warm blush
  ctx.fillStyle = '#0f172a';
  ctx.beginPath();
  ctx.arc(13.5 * s, 9.2 * s, 1.1 * s, 0, Math.PI * 2);
  ctx.arc(18.5 * s, 9.2 * s, 1.1 * s, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(13.1 * s, 8.5 * s, 0.7 * s, 0.7 * s);
  ctx.fillRect(18.1 * s, 8.5 * s, 0.7 * s, 0.7 * s);
  ctx.fillStyle = 'rgba(244, 114, 182, 0.35)';
  ctx.fillRect(11.2 * s, 10.6 * s, 1.8 * s, 1 * s);
  ctx.fillRect(19 * s, 10.6 * s, 1.8 * s, 1 * s);
}

export function ensureVillagerTexture(scene: Phaser.Scene, villager: VillagerState): string {
  const key = `villager-hd-${villager.id}`;
  createHiDpiTexture(scene, key, TEX_SIZE, TEX_SIZE, (ctx, s) => {
    const style = VILLAGER_STYLE_MAP[villager.id] ?? {
      hair: '#451a03',
      skin: '#fed7aa',
      apron: '#f8fafc',
    };
    drawCharacterSprite(ctx, s, villager.accentColor, style, false);
  });
  return key;
}

export function ensurePlayerRowanTexture(scene: Phaser.Scene): string {
  const key = 'player-hd-rowan';
  createHiDpiTexture(scene, key, TEX_SIZE, TEX_SIZE, (ctx, s) => {
    drawCharacterSprite(
      ctx,
      s,
      '#0891b2',
      { hair: '#3b2414', skin: '#f7cfa8', apron: '#fbbf24' },
      true,
    );
  });
  return key;
}
