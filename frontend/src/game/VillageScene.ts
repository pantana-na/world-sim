import Phaser from 'phaser';
import type {
  PlayerAvatarState,
  VillageMapPayload,
  VillagerState,
  WeatherType,
  WorldSnapshot,
} from '../types/world';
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

interface PlayerVisual {
  container: Phaser.GameObjects.Container;
  targetX: number;
  targetY: number;
}

interface FireflyParticle {
  dot: Phaser.GameObjects.Arc;
  vx: number;
  vy: number;
  phase: number;
}

export class VillageScene extends Phaser.Scene {
  private mapData: VillageMapPayload | null = null;
  private visuals: Map<string, VillagerVisual> = new Map();
  private playerVis: PlayerVisual | null = null;
  private ambientOverlay: Phaser.GameObjects.Rectangle | null = null;
  private weatherOverlay: Phaser.GameObjects.Rectangle | null = null;
  private rainGraphics: Phaser.GameObjects.Graphics | null = null;
  private focusGraphics: Phaser.GameObjects.Graphics | null = null;
  private lanternHalos: Phaser.GameObjects.Arc[] = [];
  private fireflies: FireflyParticle[] = [];
  private weatherCondition: WeatherType = 'SUNNY';
  private rainDrops: Array<{ x: number; y: number; len: number; speed: number }> = [];
  private selectedId: string | null = null;
  private focusedParticipants: string[] = [];
  private followTargetId: string | null = null;
  private onSelectVillager: (id: string) => void = () => {};
  private onClickMapTile: (x: number, y: number) => void = () => {};
  private isReady = false;
  private pendingSnapshot: WorldSnapshot | null = null;
  private mapRendered = false;
  private pointerDownPos: { x: number; y: number } | null = null;
  private isNight = false;

  constructor() {
    super({ key: 'VillageScene' });
  }

  public bindCallbacks(
    onSelect: (id: string) => void,
    onClickTile?: (x: number, y: number) => void,
  ): void {
    this.onSelectVillager = onSelect;
    if (onClickTile) {
      this.onClickMapTile = onClickTile;
    }
  }

  public setSelectedVillager(id: string | null): void {
    this.selectedId = id;
    this.refreshVisualHighlights();
  }

  public setFocusedConversation(participantIds: string[]): void {
    this.focusedParticipants = [...participantIds];
    this.refreshVisualHighlights();
    if (this.isReady && participantIds.length > 0) {
      const points = this.getParticipantPositions(participantIds);
      if (points.length > 0) {
        const avgX = points.reduce((acc, p) => acc + p.x, 0) / points.length;
        const avgY = points.reduce((acc, p) => acc + p.y, 0) / points.length;
        this.cameras.main.pan(avgX, avgY, 320, 'Sine.easeInOut');
      }
    }
  }

  private getParticipantPositions(ids: string[]): Array<{ x: number; y: number }> {
    const pts: Array<{ x: number; y: number }> = [];
    for (const id of ids) {
      if (id === 'player' && this.playerVis) {
        pts.push({ x: this.playerVis.container.x, y: this.playerVis.container.y });
      } else {
        const vis = this.visuals.get(id);
        if (vis) pts.push({ x: vis.container.x, y: vis.container.y });
      }
    }
    return pts;
  }

  private refreshVisualHighlights(): void {
    const hasFocus = this.focusedParticipants.length > 0;
    for (const [vid, vis] of this.visuals.entries()) {
      const isFocused = this.focusedParticipants.includes(vid);
      const isSelected = vid === this.selectedId;
      vis.ring.setVisible(isSelected || isFocused);
      vis.ring.setStrokeStyle(2, isFocused ? 0xfbbf24 : 0x38bdf8);
      vis.ring.setFillStyle(isFocused ? 0xfbbf24 : 0x38bdf8, isFocused ? 0.28 : 0.2);
      vis.bubbleBg.setStrokeStyle(
        isFocused || isSelected ? 2 : 1,
        isFocused ? 0xfbbf24 : isSelected ? 0x38bdf8 : 0x64748b,
      );
      vis.bubbleContainer.setAlpha(hasFocus && !isFocused ? 0.28 : 1);
      vis.container.setAlpha(hasFocus && !isFocused ? 0.65 : 1);
    }
  }

  public setFollowTarget(targetId: string | null): void {
    this.followTargetId = targetId;
  }

  public setMap(map: VillageMapPayload): void {
    this.mapData = map;
    if (this.isReady && !this.mapRendered) {
      this.renderMapLayers(map);
    }
  }

  public resetCameraView(): void {
    if (!this.isReady) return;
    this.followTargetId = null;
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
    if (snapshot.weather) {
      this.weatherCondition = snapshot.weather.condition;
      this.updateWeatherOverlay();
    }
    for (const v of snapshot.villagers) {
      this.upsertVillager(v);
    }
    if (snapshot.playerAvatar) {
      this.upsertPlayerAvatar(snapshot.playerAvatar);
    }
    this.refreshVisualHighlights();
  }

  public create(): void {
    generateProceduralTileTextures(this);
    this.isReady = true;

    this.cameras.main.setBounds(0, 0, WORLD_WIDTH, WORLD_HEIGHT);
    this.resetCameraView();

    this.scale.on('resize', (gameSize: Phaser.Structs.Size) => {
      if (!this.followTargetId) {
        const zoom = computeFitCameraZoom(gameSize.width, gameSize.height, WORLD_WIDTH, WORLD_HEIGHT);
        this.cameras.main.setZoom(zoom);
        this.cameras.main.centerOn(WORLD_WIDTH / 2, WORLD_HEIGHT / 2);
      }
    });

    this.ambientOverlay = this.add
      .rectangle(WORLD_WIDTH / 2, WORLD_HEIGHT / 2, WORLD_WIDTH, WORLD_HEIGHT, 0x0f172a, 0)
      .setDepth(180);

    this.weatherOverlay = this.add
      .rectangle(WORLD_WIDTH / 2, WORLD_HEIGHT / 2, WORLD_WIDTH, WORLD_HEIGHT, 0x94a3b8, 0)
      .setDepth(185);

    this.rainGraphics = this.add.graphics().setDepth(190);
    this.focusGraphics = this.add.graphics().setDepth(178);
    for (let i = 0; i < 90; i++) {
      this.rainDrops.push({
        x: Math.random() * WORLD_WIDTH,
        y: Math.random() * WORLD_HEIGHT,
        len: 8 + Math.random() * 8,
        speed: 260 + Math.random() * 140,
      });
    }
    for (let i = 0; i < 18; i++) {
      const dot = this.add
        .circle(Math.random() * WORLD_WIDTH, Math.random() * WORLD_HEIGHT, 2.2, 0xfef08a, 0)
        .setDepth(188);
      this.fireflies.push({
        dot,
        vx: (Math.random() - 0.5) * 16,
        vy: (Math.random() - 0.5) * 14,
        phase: Math.random() * Math.PI * 2,
      });
    }

    this.input.on('pointerdown', (pointer: Phaser.Input.Pointer) => {
      this.pointerDownPos = { x: pointer.x, y: pointer.y };
    });

    this.input.on('pointermove', (pointer: Phaser.Input.Pointer) => {
      if (!pointer.isDown) return;
      const cam = this.cameras.main;
      const dx = pointer.x - pointer.prevPosition.x;
      const dy = pointer.y - pointer.prevPosition.y;
      if (Math.abs(dx) > 1 || Math.abs(dy) > 1) {
        this.followTargetId = null;
      }
      cam.scrollX -= dx / cam.zoom;
      cam.scrollY -= dy / cam.zoom;
    });

    this.input.on(
      'pointerup',
      (pointer: Phaser.Input.Pointer, currentlyOver: Phaser.GameObjects.GameObject[]) => {
        if (!this.pointerDownPos || !this.mapData) return;
        const dist = Phaser.Math.Distance.Between(
          this.pointerDownPos.x,
          this.pointerDownPos.y,
          pointer.x,
          pointer.y,
        );
        this.pointerDownPos = null;
        if (dist < 7 && currentlyOver.length === 0) {
          const tx = Math.floor(pointer.worldX / TILE_SIZE);
          const ty = Math.floor(pointer.worldY / TILE_SIZE);
          if (
            tx >= 0 &&
            tx < this.mapData.width &&
            ty >= 0 &&
            ty < this.mapData.height &&
            this.mapData.walkable[ty]?.[tx]
          ) {
            this.onClickMapTile(tx, ty);
          }
        }
      },
    );

    this.input.on('wheel', (_p: unknown, _objs: unknown, _dx: number, dy: number) => {
      const cam = this.cameras.main;
      const nextZoom = Phaser.Math.Clamp(cam.zoom - dy * 0.001, 0.55, 2.2);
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

      // Warm lantern halo near every building door & Town Square center for dusk/night polish
      const lx = z.door.x * TILE_SIZE + TILE_SIZE / 2;
      const ly = z.door.y * TILE_SIZE + TILE_SIZE / 2;
      const halo = this.add.circle(lx, ly, 34, 0xfbbf24, 0).setDepth(175);
      this.lanternHalos.push(halo);
    }
  }

  private updateAmbientLighting(gameMinute: number): void {
    if (!this.ambientOverlay) return;
    this.isNight = gameMinute < 330 || gameMinute >= 1140;
    if (gameMinute < 330 || gameMinute >= 1260) {
      this.ambientOverlay.setFillStyle(0x0b1530, 0.38);
    } else if (gameMinute < 450) {
      this.ambientOverlay.setFillStyle(0xf59e0b, 0.08);
    } else if (gameMinute >= 1080) {
      this.ambientOverlay.setFillStyle(0xd97706, 0.16);
    } else {
      this.ambientOverlay.setFillStyle(0x000000, 0);
    }
    const haloAlpha = this.isNight ? 0.18 : 0;
    for (const halo of this.lanternHalos) {
      halo.setFillStyle(0xfbbf24, haloAlpha);
    }
  }

  private updateWeatherOverlay(): void {
    if (!this.weatherOverlay) return;
    if (this.weatherCondition === 'FOG') {
      this.weatherOverlay.setFillStyle(0xcbd5e1, 0.16);
    } else if (this.weatherCondition === 'THUNDERSTORM') {
      this.weatherOverlay.setFillStyle(0x1e293b, 0.22);
    } else if (this.weatherCondition === 'RAIN') {
      this.weatherOverlay.setFillStyle(0x334155, 0.12);
    } else {
      this.weatherOverlay.setFillStyle(0x000000, 0);
    }
  }

  private upsertPlayerAvatar(avatar: PlayerAvatarState): void {
    const px = avatar.position.x * TILE_SIZE + TILE_SIZE / 2;
    const py = avatar.position.y * TILE_SIZE + TILE_SIZE / 2;
    if (!this.playerVis) {
      const aura = this.add.circle(0, 2, 14, 0x22d3ee, 0.25).setStrokeStyle(2, 0x22d3ee);
      const body = this.add.rectangle(0, 3, 14, 14, 0x06b6d4).setStrokeStyle(1, 0xf8fafc);
      const head = this.add.circle(0, -7, 6, 0xfde68a).setStrokeStyle(1, 0x0f172a);
      const label = this.add
        .text(0, 20, '⭐ You', {
          fontFamily: 'JetBrains Mono, monospace',
          fontSize: '10px',
          color: '#67e8f9',
          backgroundColor: 'rgba(15, 23, 42, 0.92)',
          padding: { x: 5, y: 2 },
        })
        .setOrigin(0.5, 0.5);
      const container = this.add.container(px, py, [aura, body, head, label]);
      container.setDepth(52 + avatar.position.y);
      this.playerVis = { container, targetX: px, targetY: py };
    }
    this.playerVis.targetX = px;
    this.playerVis.targetY = py;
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

  public update(time: number, delta: number): void {
    const dt = delta / 1000;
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

    if (this.playerVis) {
      const dx = this.playerVis.targetX - this.playerVis.container.x;
      const dy = this.playerVis.targetY - this.playerVis.container.y;
      if (Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5) {
        this.playerVis.container.x += dx * Math.min(1, delta / 130);
        this.playerVis.container.y += dy * Math.min(1, delta / 130);
        this.playerVis.container.setDepth(52 + Math.round(this.playerVis.container.y / TILE_SIZE));
      }
    }

    if (this.followTargetId) {
      if (this.followTargetId === 'conversation' && this.focusedParticipants.length > 0) {
        const pts = this.getParticipantPositions(this.focusedParticipants);
        if (pts.length > 0) {
          const avgX = pts.reduce((acc, p) => acc + p.x, 0) / pts.length;
          const avgY = pts.reduce((acc, p) => acc + p.y, 0) / pts.length;
          this.cameras.main.centerOn(avgX, avgY);
        }
      } else {
        const targetContainer =
          this.followTargetId === 'player'
            ? this.playerVis?.container
            : this.visuals.get(this.followTargetId)?.container;
        if (targetContainer) {
          this.cameras.main.centerOn(targetContainer.x, targetContainer.y);
        }
      }
    }

    if (this.focusGraphics) {
      this.focusGraphics.clear();
      if (this.focusedParticipants.length >= 2) {
        const pts = this.getParticipantPositions(this.focusedParticipants);
        if (pts.length >= 2) {
          const [a, b] = pts;
          this.focusGraphics.lineStyle(2.5, 0xfbbf24, 0.78);
          this.focusGraphics.lineBetween(a.x, a.y, b.x, b.y);
          this.focusGraphics.strokeCircle(a.x, a.y, 20);
          this.focusGraphics.strokeCircle(b.x, b.y, 20);
        }
      }
    }

    if (this.rainGraphics) {
      this.rainGraphics.clear();
      if (this.weatherCondition === 'RAIN' || this.weatherCondition === 'THUNDERSTORM') {
        const isStorm = this.weatherCondition === 'THUNDERSTORM';
        this.rainGraphics.lineStyle(1, isStorm ? 0xe0f2fe : 0x93c5fd, isStorm ? 0.55 : 0.42);
        for (const drop of this.rainDrops) {
          drop.x -= drop.speed * 0.25 * dt;
          drop.y += drop.speed * dt;
          if (drop.y > WORLD_HEIGHT) {
            drop.y = -10;
            drop.x = Math.random() * WORLD_WIDTH;
          }
          if (drop.x < 0) drop.x = WORLD_WIDTH;
          this.rainGraphics.lineBetween(drop.x, drop.y, drop.x - 3, drop.y + drop.len);
        }
      }
    }

    for (const f of this.fireflies) {
      if (this.isNight && this.weatherCondition !== 'RAIN' && this.weatherCondition !== 'THUNDERSTORM') {
        f.dot.x = (f.dot.x + f.vx * dt + WORLD_WIDTH) % WORLD_WIDTH;
        f.dot.y = (f.dot.y + f.vy * dt + WORLD_HEIGHT) % WORLD_HEIGHT;
        const glow = 0.25 + 0.45 * (0.5 + 0.5 * Math.sin(time * 0.003 + f.phase));
        f.dot.setFillStyle(0xfef08a, glow);
      } else {
        f.dot.setFillStyle(0xfef08a, 0);
      }
    }
  }
}
