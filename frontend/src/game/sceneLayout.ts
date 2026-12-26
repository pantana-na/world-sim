export const TILE_SIZE = 32;
export const MAP_COLS = 40;
export const MAP_ROWS = 30;
export const WORLD_WIDTH = MAP_COLS * TILE_SIZE;
export const WORLD_HEIGHT = MAP_ROWS * TILE_SIZE;

const ROLE_WORK_ICONS: Record<string, string> = {
  baker: '🥖',
  blacksmith: '🔨',
  herbalist: '🌿',
  librarian: '📚',
  farmer: '🌾',
  innkeeper: '🍲',
  carpenter: '🪚',
  tailor: '🧵',
  fisher: '🎣',
  potter: '🏺',
};

const ACTIVITY_ICONS: Record<string, string> = {
  SLEEPING: '💤',
  WALKING: '👣',
  WORKING: '✨',
  EATING: '🍲',
  SHOPPING: '🛒',
  SOCIALIZING: '💬',
  REFLECTING: '📖',
  IDLE: '🌿',
};

export interface SpeechBubbleLayout {
  x: number;
  y: number;
  width: number;
  height: number;
  flippedBelow: boolean;
}

export function getActivityIcon(activity: string, role?: string): string {
  if (activity === 'WORKING' && role) {
    const byRole = ROLE_WORK_ICONS[role.trim().toLowerCase()];
    if (byRole) return byRole;
  }
  return ACTIVITY_ICONS[activity] ?? '🌿';
}

export function truncateBubbleText(text: string, maxLen = 76): string {
  const cleaned = text.replace(/\s+/g, ' ').trim();
  if (maxLen <= 0) return '';
  if (cleaned.length <= maxLen) return cleaned;
  if (maxLen <= 3) return cleaned.slice(0, maxLen);

  const budget = maxLen - 1;
  let prefix = cleaned.slice(0, budget);
  const lastSpace = prefix.lastIndexOf(' ');
  if (lastSpace >= Math.max(1, Math.floor(budget * 0.4))) {
    prefix = prefix.slice(0, lastSpace);
  }
  prefix = prefix.replace(/[\s,;:\-—|]+$/, '');
  if (!prefix) {
    prefix = cleaned.slice(0, budget);
  }
  return `${prefix}…`;
}

export function computeBubbleLayout(
  spriteX: number,
  spriteY: number,
  bubbleWidth: number,
  bubbleHeight: number,
  worldWidth = WORLD_WIDTH,
  worldHeight = WORLD_HEIGHT,
): SpeechBubbleLayout {
  const pad = 6;
  const w = Math.min(Math.max(40, bubbleWidth), Math.max(40, worldWidth - pad * 2));
  const h = Math.min(Math.max(22, bubbleHeight), Math.max(22, worldHeight - pad * 2));
  const halfW = w / 2;
  const halfH = h / 2;

  const clampedX = Math.max(halfW + pad, Math.min(worldWidth - halfW - pad, spriteX));
  const preferredAboveY = spriteY - (22 + halfH);
  const flippedBelow = preferredAboveY - halfH < pad;
  const rawY = flippedBelow ? spriteY + (34 + halfH) : preferredAboveY;
  const clampedY = Math.max(halfH + pad, Math.min(worldHeight - halfH - pad, rawY));

  return {
    x: clampedX,
    y: clampedY,
    width: w,
    height: h,
    flippedBelow,
  };
}

export function computeFitCameraZoom(
  viewWidth: number,
  viewHeight: number,
  worldWidth = WORLD_WIDTH,
  worldHeight = WORLD_HEIGHT,
): number {
  if (viewWidth <= 0 || viewHeight <= 0) return 1;
  const fit = Math.min(viewWidth / worldWidth, viewHeight / worldHeight);
  return Math.max(0.55, Math.min(2.0, fit));
}
