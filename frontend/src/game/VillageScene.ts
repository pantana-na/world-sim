import Phaser from 'phaser';
import type {
  PlayerAvatarState,
  VillageMapPayload,
  VillagerState,
  WeatherType,
  WorldSnapshot,
} from '../types/world';
import {
  ensurePlayerRowanTexture,
  ensureVillagerTexture,
  generateProceduralTileTextures,
  TEXTURE_SCALE,
} from './proceduralAssets';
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
  bubbleGraphics: Phaser.GameObjects.Graphics;
  bubbleSpeaker: Phaser.GameObjects.Text;
  bubbleText: Phaser.GameObjects.Text;
  accentHex: number;
  bubbleW: number;
  bubbleH: number;
  hasBubble: boolean;
  targetX: number;
  targetY: number;
  animPhase: number;
}

interface PlayerVisual {
  container: Phaser.GameObjects.Container;
  sprite: Phaser.GameObjects.Image;
  aura: Phaser.GameObjects.Arc;
  targetX: number;
  targetY: number;
}

interface FireflyParticle {
  dot: Phaser.GameObjects.Arc;
  vx: number;
  vy: number;
  phase: number;
}

interface SmokePuff {
  dot: Phaser.GameObjects.Arc;
  originX: number;
  originY: number;
  age: number;
  maxAge: number;
}

function parseHexColor(hex: string, fallback = 0x38bdf8): number {
  const cleaned = (hex || '').replace('#', '').trim();
  const parsed = Number.parseInt(cleaned, 16);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export class VillageScene extends Phaser.Scene {
  private mapData: VillageMapPayload | null = null;
  private visuals: Map<string, VillagerVisual> = new Map();
  private playerVis: PlayerVisual | null = null;
  private ambientOverlay: Phaser.GameObjects.Rectangle | null = null;
  private weatherOverlay: Phaser.GameObjects.Rectangle | null = null;
  private rainGraphics: Phaser.GameObjects.Graphics | null = null;
  private waterGraphics: Phaser.GameObjects.Graphics | null = null;
  private focusGraphics: Phaser.GameObjects.Graphics | null = null;
  private lanternHalos: Phaser.GameObjects.Arc[] = [];
  private treeSprites: Array<{ img: Phaser.GameObjects.Image; baseX: number; phase: number }> = [];
  private waterTiles: Array<{ x: number; y: number; phase: number }> = [];
  private smokePuffs: SmokePuff[] = [];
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

  private drawBubbleCard(vis: VillagerVisual, isFocused: boolean, isSelected: boolean): void {
    const g = vis.bubbleGraphics;
    g.clear();
    if (!vis.hasBubble) return;

    const w = vis.bubbleW;
    const h = vis.bubbleH;
    const hw = w / 2;
    const hh = h / 2;
    const borderCol = isFocused ? 0xfbbf24 : isSelected ? 0x38bdf8 : vis.accentHex;

    // Soft drop shadow for clear contrast against grass, cobbles, and roofs
    g.fillStyle(0x020617, 0.55);
    g.fillRoundedRect(-hw + 2, -hh + 3, w, h, 9);

    // Deep high-contrast frosted-slate speech card
    g.fillStyle(0x0b132b, 0.96);
    g.fillRoundedRect(-hw, -hh, w, h, 9);

    // Colored left accent stripe matching speaker identity
    g.fillStyle(borderCol, 0.95);
    g.fillRoundedRect(-hw + 1, -hh + 4, 4, h - 8, 2);

    // Crisp outer border
    g.lineStyle(isFocused || isSelected ? 2 : 1.3, borderCol, 0.95);
    g.strokeRoundedRect(-hw, -hh, w, h, 9);

    // Small downward speech pointer
    g.fillStyle(0x0b132b, 0.96);
    g.fillTriangle(-5, hh - 1, 5, hh - 1, 0, hh + 6);
    g.lineStyle(1.3, borderCol, 0.9);
    g.lineBetween(-5, hh, 0, hh + 6);
    g.lineBetween(5, hh, 0, hh + 6);
  }

  private refreshVisualHighlights(): void {
    const hasFocus = this.focusedParticipants.length > 0;
    for (const [vid, vis] of this.visuals.entries()) {
      const isFocused = this.focusedParticipants.includes(vid);
      const isSelected = vid === this.selectedId;
      vis.ring.setVisible(isSelected || isFocused);
      vis.ring.setStrokeStyle(2, isFocused ? 0xfbbf24 : 0x38bdf8);
      vis.ring.setFillStyle(isFocused ? 0xfbbf24 : 0x38bdf8, isFocused ? 0.28 : 0.2);
      this.drawBubbleCard(vis, isFocused, isSelected);
      vis.bubbleContainer.setAlpha(hasFocus && !isFocused ? 0.3 : 1);
      vis.container.setAlpha(hasFocus && !isFocused ? 0.68 : 1);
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

    this.waterGraphics = this.add.graphics().setDepth(4);
    this.ambientOverlay = this.add
      .rectangle(WORLD_WIDTH / 2, WORLD_HEIGHT / 2, WORLD_WIDTH, WORLD_HEIGHT, 0x0f172a, 0)
      .setDepth(180);

    this.weatherOverlay = this.add
      .rectangle(WORLD_WIDTH / 2, WORLD_HEIGHT / 2, WORLD_WIDTH, WORLD_HEIGHT, 0x94a3b8, 0)
      .setDepth(185);

    this.rainGraphics = this.add.graphics().setDepth(190);
    this.focusGraphics = this.add.graphics().setDepth(178);
    for (let i = 0; i < 120; i++) {
      this.rainDrops.push({
        x: Math.random() * WORLD_WIDTH,
        y: Math.random() * WORLD_HEIGHT,
        len: 10 + Math.random() * 10,
        speed: 280 + Math.random() * 160,
      });
    }
    for (let i = 0; i < 24; i++) {
      const dot = this.add
        .circle(Math.random() * WORLD_WIDTH, Math.random() * WORLD_HEIGHT, 2.3, 0xfef08a, 0)
        .setDepth(188);
      this.fireflies.push({
        dot,
        vx: (Math.random() - 0.5) * 18,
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
      const nextZoom = Phaser.Math.Clamp(cam.zoom - dy * 0.001, 0.55, 2.4);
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
    const invScale = 1 / TEXTURE_SCALE;

    const drawLayer = (grid: number[][], depth: number, trackDecor = false): void => {
      for (let y = 0; y < map.height; y++) {
        for (let x = 0; x < map.width; x++) {
          const tileId = grid[y][x];
          if (tileId < 0) continue;
          const key = `tile-${tileId}`;
          if (!this.textures.exists(key)) continue;
          const wx = x * TILE_SIZE + TILE_SIZE / 2;
          const wy = y * TILE_SIZE + TILE_SIZE / 2;
          const img = this.add.image(wx, wy, key).setScale(invScale).setDepth(depth);
          if (trackDecor && tileId === 4) {
            this.waterTiles.push({ x: wx, y: wy, phase: (x * 0.7 + y * 0.5) });
          }
          if (trackDecor && tileId === 10) {
            this.treeSprites.push({ img, baseX: wx, phase: x * 0.6 + y * 0.9 });
          }
        }
      }
    };

    drawLayer(map.layers.ground, 0, true);
    drawLayer(map.layers.buildings, 10, false);
    drawLayer(map.layers.props, 20, true);
    drawLayer(map.layers.roofs, 120, false);

    const chimneyZones = new Set(['bakery', 'forge', 'inn', 'kiln']);
    for (const z of map.zones) {
      const cx = (z.bounds.x + z.bounds.width / 2) * TILE_SIZE;
      const cy = Math.max(12, z.bounds.y * TILE_SIZE - 11);
      this.add
        .text(cx, cy, z.name, {
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '11px',
          fontStyle: 'bold',
          color: '#f8fafc',
          backgroundColor: 'rgba(11, 19, 43, 0.88)',
          padding: { x: 6, y: 2 },
          resolution: 2,
        })
        .setOrigin(0.5, 0.5)
        .setDepth(150);

      // Warm lantern halo near every building door & Town Square center for dusk/night polish
      const lx = z.door.x * TILE_SIZE + TILE_SIZE / 2;
      const ly = z.door.y * TILE_SIZE + TILE_SIZE / 2;
      const halo = this.add.circle(lx, ly, 36, 0xfbbf24, 0).setDepth(175);
      this.lanternHalos.push(halo);

      // Animated cozy chimney smoke for Bakery, Ember Forge, Lantern Inn & Clay Kiln
      if (chimneyZones.has(z.id)) {
        const sx = (z.bounds.x + z.bounds.width - 1) * TILE_SIZE;
        const sy = z.bounds.y * TILE_SIZE + 8;
        for (let k = 0; k < 3; k++) {
          const dot = this.add.circle(sx, sy, 4, 0xe2e8f0, 0.25).setDepth(145);
          this.smokePuffs.push({
            dot,
            originX: sx,
            originY: sy,
            age: k * 1.1,
            maxAge: 3.3,
          });
        }
      }
    }
  }

  private updateAmbientLighting(gameMinute: number): void {
    if (!this.ambientOverlay) return;
    this.isNight = gameMinute < 330 || gameMinute >= 1140;
    if (gameMinute < 330 || gameMinute >= 1260) {
      this.ambientOverlay.setFillStyle(0x0b1530, 0.36);
    } else if (gameMinute < 450) {
      this.ambientOverlay.setFillStyle(0xf59e0b, 0.08);
    } else if (gameMinute >= 1080) {
      this.ambientOverlay.setFillStyle(0xd97706, 0.15);
    } else {
      this.ambientOverlay.setFillStyle(0x000000, 0);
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
      const texKey = ensurePlayerRowanTexture(this);
      const aura = this.add.circle(0, 3, 16, 0x22d3ee, 0.22).setStrokeStyle(2, 0x22d3ee);
      const sprite = this.add.image(0, 0, texKey).setScale(1 / TEXTURE_SCALE);
      const label = this.add
        .text(0, 21, '⭐ Rowan', {
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '11px',
          fontStyle: 'bold',
          color: '#67e8f9',
          backgroundColor: 'rgba(11, 19, 43, 0.92)',
          padding: { x: 6, y: 2 },
          resolution: 2,
        })
        .setOrigin(0.5, 0.5);
      const container = this.add.container(px, py, [aura, sprite, label]);
      container.setDepth(52 + avatar.position.y);
      this.playerVis = { container, sprite, aura, targetX: px, targetY: py };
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
      const accentHex = parseHexColor(v.accentColor, 0x38bdf8);
      const ring = this.add.circle(0, 3, 17, 0x38bdf8, 0.2).setStrokeStyle(2, 0x38bdf8);
      ring.setVisible(v.id === this.selectedId);

      const sprite = this.add
        .image(0, 0, texKey)
        .setScale(1 / TEXTURE_SCALE)
        .setInteractive({ useHandCursor: true });
      sprite.on('pointerdown', () => this.onSelectVillager(v.id));

      const nameTag = this.add
        .text(0, 22, `${emoji} ${v.name}`, {
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '11px',
          fontStyle: 'bold',
          color: '#f8fafc',
          backgroundColor: 'rgba(11, 19, 43, 0.90)',
          padding: { x: 6, y: 2 },
          resolution: 2,
        })
        .setOrigin(0.5, 0.5);

      const container = this.add.container(px, py, [ring, sprite, nameTag]);
      container.setDepth(50 + v.position.y);

      const bubbleGraphics = this.add.graphics();
      const bubbleSpeaker = this.add
        .text(0, 0, v.name, {
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '10.5px',
          fontStyle: 'bold',
          color: v.accentColor || '#7dd3fc',
          resolution: 2,
        })
        .setOrigin(0, 0)
        .setVisible(false);

      const bubbleText = this.add
        .text(0, 0, '', {
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '12px',
          color: '#f8fafc',
          lineSpacing: 3,
          wordWrap: { width: 214 },
          align: 'left',
          resolution: 2,
        })
        .setOrigin(0, 0)
        .setVisible(false);

      const bubbleContainer = this.add.container(px, py - 46, [
        bubbleGraphics,
        bubbleSpeaker,
        bubbleText,
      ]);
      bubbleContainer.setDepth(220 + v.position.y);

      vis = {
        container,
        bubbleContainer,
        sprite,
        ring,
        nameTag,
        bubbleGraphics,
        bubbleSpeaker,
        bubbleText,
        accentHex,
        bubbleW: 190,
        bubbleH: 42,
        hasBubble: false,
        targetX: px,
        targetY: py,
        animPhase: Math.random() * Math.PI * 2,
      };
      this.visuals.set(v.id, vis);
    }

    vis.targetX = px;
    vis.targetY = py;
    vis.nameTag.setText(`${emoji} ${v.name}`);
    vis.ring.setVisible(v.id === this.selectedId);

    if (v.speechBubble) {
      const snippet = truncateBubbleText(v.speechBubble, 110);
      vis.bubbleSpeaker.setText(`${v.name} · ${v.mood}`).setVisible(true);
      vis.bubbleText.setText(snippet).setVisible(true);
      const innerW = Math.max(vis.bubbleSpeaker.width, vis.bubbleText.width);
      const w = Math.min(238, Math.max(122, Math.ceil(innerW) + 24));
      const h = Math.max(40, Math.ceil(vis.bubbleSpeaker.height + vis.bubbleText.height) + 18);
      vis.bubbleW = w;
      vis.bubbleH = h;
      vis.hasBubble = true;
      const leftX = -w / 2 + 12;
      const topY = -h / 2 + 7;
      vis.bubbleSpeaker.setPosition(leftX, topY);
      vis.bubbleText.setPosition(leftX, topY + vis.bubbleSpeaker.height + 3);
      const isFocused = this.focusedParticipants.includes(v.id);
      this.drawBubbleCard(vis, isFocused, v.id === this.selectedId);
      this.positionBubble(vis);
    } else {
      vis.hasBubble = false;
      vis.bubbleGraphics.clear();
      vis.bubbleSpeaker.setVisible(false);
      vis.bubbleText.setVisible(false);
    }
  }

  public update(time: number, delta: number): void {
    const dt = delta / 1000;
    const lerp = Math.min(1, delta / 165);
    const invScale = 1 / TEXTURE_SCALE;

    for (const vis of this.visuals.values()) {
      const dx = vis.targetX - vis.container.x;
      const dy = vis.targetY - vis.container.y;
      const moving = Math.abs(dx) > 0.6 || Math.abs(dy) > 0.6;
      if (moving) {
        vis.container.x += dx * lerp;
        vis.container.y += dy * lerp;
        const tileY = Math.round(vis.container.y / TILE_SIZE);
        vis.container.setDepth(50 + tileY);
        vis.bubbleContainer.setDepth(220 + tileY);
        this.positionBubble(vis);
        // Articulated walk bob + gentle stride sway + horizontal facing
        const stride = Math.sin(time * 0.018 + vis.animPhase);
        vis.sprite.y = -Math.abs(stride) * 3.2;
        vis.sprite.setRotation(stride * 0.06);
        vis.sprite.setScale(invScale, invScale);
        if (Math.abs(dx) > 0.8) {
          vis.sprite.setFlipX(dx < 0);
        }
      } else {
        // Gentle idle breathing animation
        const breath = 1 + 0.022 * Math.sin(time * 0.004 + vis.animPhase);
        vis.sprite.y = 0;
        vis.sprite.setRotation(0);
        vis.sprite.setScale(invScale, invScale * breath);
      }
    }

    if (this.playerVis) {
      const dx = this.playerVis.targetX - this.playerVis.container.x;
      const dy = this.playerVis.targetY - this.playerVis.container.y;
      const moving = Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5;
      if (moving) {
        this.playerVis.container.x += dx * Math.min(1, delta / 120);
        this.playerVis.container.y += dy * Math.min(1, delta / 120);
        this.playerVis.container.setDepth(52 + Math.round(this.playerVis.container.y / TILE_SIZE));
        const stride = Math.sin(time * 0.02);
        this.playerVis.sprite.y = -Math.abs(stride) * 3.4;
        this.playerVis.sprite.setRotation(stride * 0.07);
        if (Math.abs(dx) > 0.8) {
          this.playerVis.sprite.setFlipX(dx < 0);
        }
      } else {
        const breath = 1 + 0.024 * Math.sin(time * 0.0045);
        this.playerVis.sprite.y = 0;
        this.playerVis.sprite.setRotation(0);
        this.playerVis.sprite.setScale(invScale, invScale * breath);
      }
      this.playerVis.aura.setScale(0.95 + 0.07 * Math.sin(time * 0.004));
    }

    // Gentle tree sway in breeze/storms
    const windAmp = this.weatherCondition === 'THUNDERSTORM' ? 1.8 : this.weatherCondition === 'BREEZY' ? 1.1 : 0.45;
    for (const t of this.treeSprites) {
      t.img.x = t.baseX + Math.sin(time * 0.0022 + t.phase) * windAmp;
    }

    // Animated Willow Creek water glints
    if (this.waterGraphics) {
      this.waterGraphics.clear();
      this.waterGraphics.lineStyle(1.4, 0xbae6fd, 0.45);
      for (const wt of this.waterTiles) {
        const shift = Math.sin(time * 0.003 + wt.phase) * 5;
        this.waterGraphics.lineBetween(wt.x - 6 + shift, wt.y, wt.x + 4 + shift, wt.y);
      }
    }

    // Rising cozy chimney smoke puffs
    for (const p of this.smokePuffs) {
      p.age += dt;
      if (p.age >= p.maxAge) p.age = 0;
      const frac = p.age / p.maxAge;
      p.dot.x = p.originX + Math.sin(time * 0.002 + frac * 5) * 6 + frac * 7;
      p.dot.y = p.originY - frac * 26;
      p.dot.setRadius(3 + frac * 4.5);
      p.dot.setAlpha((1 - frac) * 0.28);
    }

    // Flickering warm door lanterns at dusk/night
    if (this.isNight) {
      for (let i = 0; i < this.lanternHalos.length; i++) {
        const flicker = 0.16 + 0.05 * Math.sin(time * 0.007 + i * 1.7);
        this.lanternHalos[i].setFillStyle(0xfbbf24, flicker);
      }
    } else {
      for (const halo of this.lanternHalos) {
        halo.setFillStyle(0xfbbf24, 0);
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
        this.rainGraphics.lineStyle(1.2, isStorm ? 0xe0f2fe : 0x93c5fd, isStorm ? 0.6 : 0.45);
        for (const drop of this.rainDrops) {
          drop.x -= drop.speed * 0.25 * dt;
          drop.y += drop.speed * dt;
          if (drop.y > WORLD_HEIGHT) {
            drop.y = -10;
            drop.x = Math.random() * WORLD_WIDTH;
          }
          if (drop.x < 0) drop.x = WORLD_WIDTH;
          this.rainGraphics.lineBetween(drop.x, drop.y, drop.x - 3.5, drop.y + drop.len);
        }
      }
    }

    for (const f of this.fireflies) {
      if (this.isNight && this.weatherCondition !== 'RAIN' && this.weatherCondition !== 'THUNDERSTORM') {
        f.dot.x = (f.dot.x + f.vx * dt + WORLD_WIDTH) % WORLD_WIDTH;
        f.dot.y = (f.dot.y + f.vy * dt + WORLD_HEIGHT) % WORLD_HEIGHT;
        const glow = 0.28 + 0.48 * (0.5 + 0.5 * Math.sin(time * 0.003 + f.phase));
        f.dot.setFillStyle(0xfef08a, glow);
      } else {
        f.dot.setFillStyle(0xfef08a, 0);
      }
    }
  }
}
