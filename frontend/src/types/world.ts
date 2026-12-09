export type ZoneId =
  | 'bakery'
  | 'forge'
  | 'herbal_shop'
  | 'library'
  | 'farm'
  | 'inn'
  | 'town_square'
  | 'park';

export type ActivityType =
  | 'SLEEPING'
  | 'WALKING'
  | 'WORKING'
  | 'EATING'
  | 'SOCIALIZING'
  | 'REFLECTING'
  | 'IDLE';

export type CognitiveStatus = 'ONLINE' | 'DEGRADED';

export interface TileCoord {
  x: number;
  y: number;
}

export interface ScheduleBlock {
  startMinute: number;
  endMinute: number;
  zoneId: ZoneId;
  activity: ActivityType;
  description: string;
  isAdapted?: boolean;
  reason?: string | null;
}

export interface VillagerState {
  id: string;
  name: string;
  role: string;
  personality: string;
  accentColor: string;
  homeZone: ZoneId;
  workZone: ZoneId;
  position: TileCoord;
  path: TileCoord[];
  currentZone: ZoneId;
  activity: ActivityType;
  activityLabel: string;
  mood: string;
  activeConversationId: string | null;
  speechBubble: string | null;
  schedule: ScheduleBlock[];
  lastConversationMinute: number;
  lastActiveDay?: number;
  coreMemories?: string[];
}

export interface DialogueTurn {
  turnId: string;
  conversationId: string;
  speakerId: string;
  speakerName: string;
  listenerId: string;
  text: string;
  gameMinute: number;
  createdAt: string;
  degraded: boolean;
}

export interface MemoryEntry {
  memoryId: string;
  villagerId: string;
  kind: 'OBSERVATION' | 'CONVERSATION' | 'REFLECTION';
  summary: string;
  importance: number;
  gameDay: number;
  gameMinute: number;
  createdAt: string;
}

export interface WorldSnapshot {
  worldId: string;
  day: number;
  gameMinute: number;
  speed: 0 | 1 | 2 | 4;
  cognitiveStatus: CognitiveStatus;
  cognitiveStatusDetail: string | null;
  villagers: VillagerState[];
  recentDialogue: DialogueTurn[];
}

export interface ZoneMetadata {
  id: ZoneId;
  name: string;
  description: string;
  bounds: { x: number; y: number; width: number; height: number };
  door: TileCoord;
  focalPoint: TileCoord;
  color: string;
}

export interface VillageMapPayload {
  width: number;
  height: number;
  tileSize: number;
  layers: {
    ground: number[][];
    buildings: number[][];
    roofs: number[][];
    props: number[][];
  };
  walkable: boolean[][];
  zones: ZoneMetadata[];
}
