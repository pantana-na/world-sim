import Phaser from 'phaser';
import type { VillageMapPayload, VillagerState, WorldSnapshot } from '../types/world';
import { ensureVillagerTexture, generateProceduralTileTextures } from './proceduralAssets';
import {
  computeBubbleLayout,
  computeFitCameraZoom,
  getActivityIcon,
  TILE_SIZE,
  truncateBubbleText,
  WORLD_HEIGHT,
  WORLD_WIDTH,
} from './sceneLayout';

interface VillagerVisual {
  container: Phaser.GameObjects.Container;
  bubbleContainer: Phaser.GameObjects.Container;
  sprite: Phaser.GameObjects.Image;
  ring: Phaser.GameObjects.Arc;
  nameTag: Phaser.GameObjects.Text;
  bubbleBg: Phaser.GameObjects.Rectangle;
  bubbleText: Phaser.GameObjects.Text;
  bubbleW: number;
  bubbleH: number;
  hasBubble: boolean;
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
      vis.bubbleBg.setStrokeStyle(vid === id ? 2 : 1, vid === id ? 0x38bdf8 : 0x64748b);
    }
  }

  public setMap(map: VillageMapPayload): void {
    this.mapData = map;
    if (this.isReady && !this.mapRendered) {
      this.renderMapLayers(map);
    }
  }

  public resetCameraView(): void {
    if (!this.isReady) return;
    const cam = this.cameras.main;
    const zoom = computeFitCameraZoom(this.scale.width, this.scale.height, WORLD_WIDTH, WORLD_HEIGHT);
    cam.setZoom(zoom);
    cam.centerOn(WORLD_WIDTH / 2, WORLD_HEIGHT / 2);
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

    this.cameras.main.setBounds(0, 0, WORLD_WIDTH, WORLD_HEIGHT);
    this.resetCameraView();

    this.scale.on('resize', (gameSize: Phaser.Structs.Size) => {
      const zoom = computeFitCameraZoom(gameSize.width, gameSize.height, WORLD_WIDTH, WORLD_HEIGHT);
      this.cameras.main.setZoom(zoom);
      this.cameras.main.centerOn(WORLD_WIDTH / 2, WORLD_HEIGHT / 2);
    });

    this.ambientOverlay = this.add
      .rectangle(WORLD_WIDTH / 2, WORLD_HEIGHT / 2, WORLD_WIDTH, WORLD_HEIGHT, 0x0f172a, 0)
      .setDepth(180);

    this.input.on('pointermove', (pointer: Phaser.Input.Pointer) => {
      if (!pointer.isDown) return;
      const cam = this.cameras.main;
      cam.scrollX -= (pointer.x - pointer.prevPosition.x) / cam.zoom;
      cam.scrollY -= (pointer.y - pointer.prevPosition.y) / cam.zoom;
    });
    this.input.on('wheel', (_p: unknown, _objs: unknown, _dx: number, dy: number) => {
      const cam = this.cameras.main;
      const nextZoom = Phaser.Math.Clamp(cam.zoom - dy * 0.001, 0.55, 2.0);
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
    drawLayer(map.layers.roofs, 120);

    for (const z of map.zones) {
      const cx = (z.bounds.x + z.bounds.width / 2) * TILE_SIZE;
      // Anchor zone sign cleanly above the building/zone roofline so it never collides with north doors
      const cy = Math.max(12, z.bounds.y * TILE_SIZE - 10);
      this.add
        .text(cx, cy, z.name, {
          fontFamily: 'JetBrains Mono, monospace',
          fontSize: '10px',
          color: '#f8fafc',
          backgroundColor: 'rgba(15, 23, 42, 0.86)',
          padding: { x: 5, y: 2 },
        })
        .setOrigin(0.5, 0.5)
        .setDepth(150);
    }
  }

  private updateAmbientLighting(gameMinute: number): void {
    if (!this.ambientOverlay) return;
    if (gameMinute < 330 || gameMinute >= 1260) {
      this.ambientOverlay.setFillStyle(0x0b1530, 0.36);
    } else if (gameMinute < 450) {
      this.ambientOverlay.setFillStyle(0xf59e0b, 0.08);
    } else if (gameMinute >= 1080) {
      this.ambientOverlay.setFillStyle(0xd97706, 0.14);
    } else {
      this.ambientOverlay.setFillStyle(0x000000, 0);
    }
  }

  private positionBubble(vis: VillagerVisual): void {
    if (!vis.hasBubble) return;
    const layout = computeBubbleLayout(
      vis.container.x,
      vis.container.y,
      vis.bubbleW,
      vis.bubbleH,
      WORLD_WIDTH,
      WORLD_HEIGHT,
    );
    vis.bubbleContainer.setPosition(layout.x, layout.y);
  }

  private upsertVillager(v: VillagerState): void {
    const px = v.position.x * TILE_SIZE + TILE_SIZE / 2;
    const py = v.position.y * TILE_SIZE + TILE_SIZE / 2;
    const emoji = getActivityIcon(v.activity, v.role);
    let vis = this.visuals.get(v.id);

    if (!vis) {
      const texKey = ensureVillagerTexture(this, v);
      const ring = this.add.circle(0, 2, 16, 0x38bdf8, 0.2).setStrokeStyle(2, 0x38bdf8);
      ring.setVisible(v.id === this.selectedId);

      const sprite = this.add.image(0, 0, texKey).setInteractive({ useHandCursor: true });
      sprite.on('pointerdown', () => this.onSelectVillager(v.id));

      const nameTag = this.add
        .text(0, 21, `${emoji} ${v.name}`, {
          fontFamily: 'JetBrains Mono, monospace',
          fontSize: '10px',
          color: '#f8fafc',
          backgroundColor: 'rgba(15, 23, 42, 0.90)',
          padding: { x: 5, y: 2 },
        })
        .setOrigin(0.5, 0.5);

      const container = this.add.container(px, py, [ring, sprite, nameTag]);
      container.setDepth(50 + v.position.y);

      // Speech bubbles use clamped world coordinates on dedicated overlay layer above roofs & signs
      const bubbleBg = this.add
        .rectangle(0, 0, 168, 28, 0x0f172a, 0.95)
        .setStrokeStyle(v.id === this.selectedId ? 2 : 1, v.id === this.selectedId ? 0x38bdf8 : 0x64748b)
        .setInteractive({ useHandCursor: true })
        .setVisible(false);
      bubbleBg.on('pointerdown', () => this.onSelectVillager(v.id));

      const bubbleText = this.add
        .text(0, 0, '', {
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '10px',
          color: '#f8fafc',
          wordWrap: { width: 162 },
          align: 'center',
        })
        .setOrigin(0.5, 0.5)
        .setVisible(false);

      const bubbleContainer = this.add.container(px, py - 36, [bubbleBg, bubbleText]);
      bubbleContainer.setDepth(220 + v.position.y);

      vis = {
        container,
        bubbleContainer,
        sprite,
        ring,
        nameTag,
        bubbleBg,
        bubbleText,
        bubbleW: 168,
        bubbleH: 28,
        hasBubble: false,
        targetX: px,
        targetY: py,
      };
      this.visuals.set(v.id, vis);
    }

    vis.targetX = px;
    vis.targetY = py;
    vis.nameTag.setText(`${emoji} ${v.name}`);
    vis.ring.setVisible(v.id === this.selectedId);

    if (v.speechBubble) {
      const snippet = truncateBubbleText(v.speechBubble, 76);
      vis.bubbleText.setText(snippet).setVisible(true);
      const w = Math.min(188, Math.max(88, Math.ceil(vis.bubbleText.width) + 16));
      const h = Math.max(24, Math.ceil(vis.bubbleText.height) + 12);
      vis.bubbleW = w;
      vis.bubbleH = h;
      vis.hasBubble = true;
      vis.bubbleBg.setSize(w, h).setVisible(true);
      this.positionBubble(vis);
    } else {
      vis.hasBubble = false;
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
        const tileY = Math.round(vis.container.y / TILE_SIZE);
        vis.container.setDepth(50 + tileY);
        vis.bubbleContainer.setDepth(220 + tileY);
        this.positionBubble(vis);
      }
    }
  }
}
