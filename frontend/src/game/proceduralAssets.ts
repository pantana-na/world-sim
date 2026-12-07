import Phaser from 'phaser';
import type { VillagerState } from '../types/world';

const TILE_SIZE = 32;

function createCanvasTexture(
  scene: Phaser.Scene,
  key: string,
  width: number,
  height: number,
  draw: (ctx: CanvasRenderingContext2D) => void,
): void {
  if (scene.textures.exists(key)) return;
  const tex = scene.textures.createCanvas(key, width, height);
  if (!tex) return;
  const ctx = tex.getContext();
  ctx.imageSmoothingEnabled = false;
  draw(ctx);
  tex.refresh();
}

export function generateProceduralTileTextures(scene: Phaser.Scene): void {
  // 0: Grass
  createCanvasTexture(scene, 'tile-0', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#3f7d3a';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#4c8e45';
    ctx.fillRect(4, 6, 4, 2);
    ctx.fillRect(20, 18, 4, 2);
    ctx.fillStyle = '#356b31';
    ctx.fillRect(14, 24, 3, 2);
  });

  // 1: Grass Alt (clovers)
  createCanvasTexture(scene, 'tile-1', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#44853e';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#65a34e';
    ctx.fillRect(8, 10, 3, 3);
    ctx.fillRect(22, 22, 3, 3);
  });

  // 2: Dirt Path
  createCanvasTexture(scene, 'tile-2', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#b99364';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#a57f52';
    ctx.fillRect(4, 4, 5, 3);
    ctx.fillRect(20, 16, 6, 3);
    ctx.fillStyle = '#cca97b';
    ctx.fillRect(10, 22, 5, 2);
  });

  // 3: Cobblestone Plaza
  createCanvasTexture(scene, 'tile-3', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#8b93a0';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#a3acb9';
    ctx.fillRect(2, 2, 12, 12);
    ctx.fillRect(18, 2, 12, 12);
    ctx.fillRect(2, 18, 12, 12);
    ctx.fillRect(18, 18, 12, 12);
    ctx.fillStyle = '#747c8a';
    ctx.fillRect(0, 15, 32, 2);
    ctx.fillRect(15, 0, 2, 32);
  });

  // 4: Pond / Fountain Water
  createCanvasTexture(scene, 'tile-4', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#2563eb';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#38bdf8';
    ctx.fillRect(4, 8, 10, 3);
    ctx.fillRect(16, 20, 12, 3);
    ctx.fillStyle = '#bae6fd';
    ctx.fillRect(8, 14, 6, 2);
  });

  // 5: Timber & Brick Wall
  createCanvasTexture(scene, 'tile-5', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#7c5338';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#9a6b4b';
    ctx.fillRect(2, 2, 28, 12);
    ctx.fillRect(2, 18, 28, 12);
    ctx.fillStyle = '#5c3c28';
    ctx.fillRect(0, 15, 32, 2);
    ctx.fillRect(15, 0, 2, 15);
  });

  // 6: Warm Shingle Roof
  createCanvasTexture(scene, 'tile-6', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#9a3412';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#c2410c';
    for (let y = 2; y < TILE_SIZE; y += 8) {
      ctx.fillRect(2, y, 28, 5);
    }
  });

  // 7: Cool Slate Roof
  createCanvasTexture(scene, 'tile-7', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#334155';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#475569';
    for (let y = 2; y < TILE_SIZE; y += 8) {
      ctx.fillRect(2, y, 28, 5);
    }
  });

  // 8: Cozy Wood Floor
  createCanvasTexture(scene, 'tile-8', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#d4a373';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#bc8a5f';
    ctx.fillRect(0, 7, 32, 1);
    ctx.fillRect(0, 15, 32, 1);
    ctx.fillRect(0, 23, 32, 1);
  });

  // 9: Farm Soil + Crops
  createCanvasTexture(scene, 'tile-9', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#6b4423';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#543318';
    ctx.fillRect(0, 8, 32, 3);
    ctx.fillRect(0, 20, 32, 3);
    ctx.fillStyle = '#84cc16';
    ctx.fillRect(6, 5, 4, 4);
    ctx.fillRect(20, 5, 4, 4);
    ctx.fillRect(10, 17, 4, 4);
    ctx.fillRect(24, 17, 4, 4);
  });

  // 10: Oak Tree (transparent backdrop)
  createCanvasTexture(scene, 'tile-10', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#6b3f23';
    ctx.fillRect(12, 20, 8, 11);
    ctx.fillStyle = '#166534';
    ctx.fillRect(4, 4, 24, 18);
    ctx.fillStyle = '#22c55e';
    ctx.fillRect(7, 6, 18, 12);
    ctx.fillStyle = '#4ade80';
    ctx.fillRect(9, 7, 8, 6);
  });

  // 11: Wildflowers
  createCanvasTexture(scene, 'tile-11', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#22c55e';
    ctx.fillRect(8, 18, 2, 6);
    ctx.fillRect(20, 12, 2, 6);
    ctx.fillStyle = '#facc15';
    ctx.fillRect(7, 15, 4, 4);
    ctx.fillStyle = '#f472b6';
    ctx.fillRect(19, 9, 4, 4);
    ctx.fillStyle = '#38bdf8';
    ctx.fillRect(13, 21, 4, 4);
  });

  // 12: Wooden Doorway
  createCanvasTexture(scene, 'tile-12', TILE_SIZE, TILE_SIZE, (ctx) => {
    ctx.fillStyle = '#d4a373';
    ctx.fillRect(0, 0, TILE_SIZE, TILE_SIZE);
    ctx.fillStyle = '#92400e';
    ctx.fillRect(6, 2, 20, 28);
    ctx.fillStyle = '#fbbf24';
    ctx.fillRect(21, 15, 3, 3);
  });
}

export function ensureVillagerTexture(scene: Phaser.Scene, villager: VillagerState): string {
  const key = `villager-${villager.id}`;
  createCanvasTexture(scene, key, TILE_SIZE, TILE_SIZE, (ctx) => {
    // Shadow
    ctx.fillStyle = 'rgba(0, 0, 0, 0.32)';
    ctx.fillRect(7, 27, 18, 4);
    // Boots
    ctx.fillStyle = '#1e293b';
    ctx.fillRect(9, 24, 5, 4);
    ctx.fillRect(18, 24, 5, 4);
    // Tunic in villager accent color
    ctx.fillStyle = villager.accentColor;
    ctx.fillRect(8, 13, 16, 12);
    // Apron / Belt highlight
    ctx.fillStyle = '#f8fafc';
    ctx.fillRect(11, 16, 10, 6);
    // Head
    ctx.fillStyle = '#fed7aa';
    ctx.fillRect(9, 4, 14, 10);
    // Hair cap
    ctx.fillStyle = '#451a03';
    ctx.fillRect(8, 2, 16, 4);
    // Eyes
    ctx.fillStyle = '#0f172a';
    ctx.fillRect(12, 8, 2, 2);
    ctx.fillRect(18, 8, 2, 2);
  });
  return key;
}
