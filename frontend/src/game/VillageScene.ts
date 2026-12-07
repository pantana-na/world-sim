import Phaser from 'phaser';
import type { VillageMapPayload, VillagerState, WorldSnapshot } from '../types/world';
import { ensureVillagerTexture, generateProceduralTileTextures } from './proceduralAssets';

const TILE_SIZE = 32;

const ACTIVITY_EMOJI: Record<string, string> = {
  SLEEPING: '💤',
  WALKING: '👣',
  WORKING: '⚒️',
  EATING: '🍲',
  SOCIALIZING: '💬',
  REFLECTING: '📖',
  IDLE: '🌿',
};

interface VillagerVisual {
  container: Phaser.GameObjects.Container;
  sprite: Phaser.GameObjects.Image;
  ring: Phaser.GameObjects.Arc;
  nameTag: Phaser.GameObjects.Text;
  bubbleBg: Phaser.GameObjects.Rectangle;
  bubbleText: Phaser.GameObjects.Text;
  targetX: number;
  targetY: number;
}

export class VillageScene extends Phaser.Scene {
  private mapData: VillageMapPayload | null = null;
  private visuals: Map<string, VillagerVisual> = new Map();
  private ambientOverlay: Phaser.GameObjects.Rectangle | null = null;
  private selectedId: string | null = null;
  private onSelectVillager: (id: string) => void = () => {};
  private isReady = false;
  private pendingSnapshot: WorldSnapshot | null = null;
  private mapRendered = false;

  constructor() {
    super({ key: 'VillageScene' });
  }

  public bindCallbacks(onSelect: (id: string) => void): void {
    this.onSelectVillager = onSelect;
  }

  public setSelectedVillager(id: string | null): void {
    this.selectedId = id;
    for (const [vid, vis] of this.visuals.entries()) {
      vis.ring.setVisible(vid === id);
    }
  }

  public setMap(map: VillageMapPayload): void {
    this.mapData = map;
    if (this.isReady && !this.mapRendered) {
      this.renderMapLayers(map);
    }
  }

  public applySnapshot(snapshot: WorldSnapshot): void {
    if (!this.isReady) {
      this.pendingSnapshot = snapshot;
      return;
    }
    this.updateAmbientLighting(snapshot.gameMinute);
    for (const v of snapshot.villagers) {
      this.upsertVillager(v);
    }
  }

  public create(): void {
    generateProceduralTileTextures(this);
    this.isReady = true;

    const worldW = 32 * TILE_SIZE;
    const worldH = 24 * TILE_SIZE;
    this.cameras.main.setBounds(0, 0, worldW, worldH);
    this.cameras.main.centerOn(worldW / 2, worldH / 2);

    // Subtle day/night tint overlay rendered above map
    this.ambientOverlay = this.add
      .rectangle(worldW / 2, worldH / 2, worldW, worldH, 0x0f172a, 0)
      .setDepth(900);

    // Drag-to-pan + wheel zoom
    this.input.on('pointermove', (pointer: Phaser.Input.Pointer) => {
      if (!pointer.isDown) return;
      const cam = this.cameras.main;
      cam.scrollX -= (pointer.x - pointer.prevPosition.x) / cam.zoom;
      cam.scrollY -= (pointer.y - pointer.prevPosition.y) / cam.zoom;
    });
    this.input.on('wheel', (_p: unknown, _objs: unknown, _dx: number, dy: number) => {
      const cam = this.cameras.main;
      const nextZoom = Phaser.Math.Clamp(cam.zoom - dy * 0.001, 0.75, 1.8);
      cam.setZoom(nextZoom);
    });

    if (this.mapData && !this.mapRendered) {
      this.renderMapLayers(this.mapData);
    }
    if (this.pendingSnapshot) {
      this.applySnapshot(this.pendingSnapshot);
      this.pendingSnapshot = null;
    }
  }

  private renderMapLayers(map: VillageMapPayload): void {
    this.mapRendered = true;
    const drawLayer = (grid: number[][], depth: number): void => {
      for (let y = 0; y < map.height; y++) {
        for (let x = 0; x < map.width; x++) {
          const tileId = grid[y][x];
          if (tileId < 0) continue;
          const key = `tile-${tileId}`;
          if (!this.textures.exists(key)) continue;
          this.add
            .image(x * TILE_SIZE + TILE_SIZE / 2, y * TILE_SIZE + TILE_SIZE / 2, key)
            .setDepth(depth);
        }
      }
    };

    drawLayer(map.layers.ground, 0);
    drawLayer(map.layers.buildings, 10);
    drawLayer(map.layers.props, 20);
    drawLayer(map.layers.roofs, 120); // Roofs sit above villagers for cozy depth

    // Zone nameplates
    for (const z of map.zones) {
      const cx = (z.bounds.x + z.bounds.width / 2) * TILE_SIZE;
      const cy = z.bounds.y * TILE_SIZE + 8;
      this.add
        .text(cx, cy, z.name, {
          fontFamily: 'JetBrains Mono, monospace',
          fontSize: '10px',
          color: '#f8fafc',
          backgroundColor: 'rgba(15, 23, 42, 0.78)',
          padding: { x: 4, y: 2 },
        })
        .setOrigin(0.5, 0.5)
        .setDepth(150);
    }
  }

  private updateAmbientLighting(gameMinute: number): void {
    if (!this.ambientOverlay) return;
    if (gameMinute < 330 || gameMinute >= 1260) {
      this.ambientOverlay.setFillStyle(0x0b1530, 0.36); // Night
    } else if (gameMinute < 450) {
      this.ambientOverlay.setFillStyle(0xf59e0b, 0.08); // Dawn warmth
    } else if (gameMinute >= 1080) {
      this.ambientOverlay.setFillStyle(0xd97706, 0.14); // Golden dusk
    } else {
      this.ambientOverlay.setFillStyle(0x000000, 0); // Clear daylight
    }
  }

  private upsertVillager(v: VillagerState): void {
    const px = v.position.x * TILE_SIZE + TILE_SIZE / 2;
    const py = v.position.y * TILE_SIZE + TILE_SIZE / 2;
    const emoji = ACTIVITY_EMOJI[v.activity] ?? '🌿';
    let vis = this.visuals.get(v.id);

    if (!vis) {
      const texKey = ensureVillagerTexture(this, v);
      const ring = this.add.circle(0, 2, 16, 0x38bdf8, 0.2).setStrokeStyle(2, 0x38bdf8);
      ring.setVisible(v.id === this.selectedId);

      const sprite = this.add.image(0, 0, texKey).setInteractive({ useHandCursor: true });
      sprite.on('pointerdown', () => this.onSelectVillager(v.id));

      const nameTag = this.add
        .text(0, 20, `${emoji} ${v.name}`, {
          fontFamily: 'JetBrains Mono, monospace',
          fontSize: '10px',
          color: '#ffffff',
          backgroundColor: 'rgba(2, 6, 23, 0.82)',
          padding: { x: 4, y: 1 },
        })
        .setOrigin(0.5, 0.5);

      const bubbleBg = this.add
        .rectangle(0, -28, 168, 28, 0x0f172a, 0.92)
        .setStrokeStyle(1, 0x38bdf8)
        .setVisible(false);

      const bubbleText = this.add
        .text(0, -28, '', {
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '10px',
          color: '#f8fafc',
          wordWrap: { width: 158 },
          align: 'center',
        })
        .setOrigin(0.5, 0.5)
        .setVisible(false);

      const container = this.add.container(px, py, [ring, sprite, nameTag, bubbleBg, bubbleText]);
      container.setDepth(50 + v.position.y);

      vis = { container, sprite, ring, nameTag, bubbleBg, bubbleText, targetX: px, targetY: py };
      this.visuals.set(v.id, vis);
    }

    vis.targetX = px;
    vis.targetY = py;
    vis.nameTag.setText(`${emoji} ${v.name}`);
    vis.ring.setVisible(v.id === this.selectedId);

    if (v.speechBubble) {
      const snippet = v.speechBubble.length > 72 ? `${v.speechBubble.slice(0, 69)}...` : v.speechBubble;
      vis.bubbleText.setText(snippet).setVisible(true);
      const bounds = vis.bubbleText.getBounds();
      vis.bubbleBg
        .setSize(Math.min(185, Math.max(84, bounds.width + 12)), Math.max(24, bounds.height + 10))
        .setVisible(true);
    } else {
      vis.bubbleBg.setVisible(false);
      vis.bubbleText.setVisible(false);
    }
  }

  public update(_time: number, delta: number): void {
    const lerp = Math.min(1, delta / 180);
    for (const vis of this.visuals.values()) {
      const dx = vis.targetX - vis.container.x;
      const dy = vis.targetY - vis.container.y;
      if (Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5) {
        vis.container.x += dx * lerp;
        vis.container.y += dy * lerp;
        vis.container.setDepth(50 + Math.round(vis.container.y / TILE_SIZE));
      }
    }
  }
}
