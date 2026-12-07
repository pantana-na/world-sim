import type { DialogueTurn, VillageMapPayload, VillagerState, WorldSnapshot } from '../types/world';

export const MAX_TRANSCRIPT_ENTRIES = 100;
export const MAX_CHAT_LENGTH = 400;

export type ConnectionPhase = 'Connecting' | 'Running' | 'Paused' | 'Degraded' | 'Reconnecting' | 'Error';

export interface WorldUiState {
  phase: ConnectionPhase;
  map: VillageMapPayload | null;
  snapshot: WorldSnapshot | null;
  selectedVillagerId: string | null;
  transcript: DialogueTurn[];
  errorBanner: string | null;
}

export type WorldAction =
  | { type: 'MAP_LOADED'; map: VillageMapPayload }
  | { type: 'SNAPSHOT_RECEIVED'; snapshot: WorldSnapshot }
  | { type: 'DIALOGUE_APPENDED'; turns: DialogueTurn[] }
  | { type: 'SELECT_VILLAGER'; villagerId: string | null }
  | { type: 'CONNECTION_LOST' }
  | { type: 'ERROR'; message: string };

export const initialWorldUiState: WorldUiState = {
  phase: 'Connecting',
  map: null,
  snapshot: null,
  selectedVillagerId: null,
  transcript: [],
  errorBanner: null,
};

function dedupeVillagers(villagers: VillagerState[]): VillagerState[] {
  const seen = new Set<string>();
  const unique: VillagerState[] = [];
  for (const v of villagers) {
    if (!seen.has(v.id)) {
      seen.add(v.id);
      unique.push({
        ...v,
        position: {
          x: Math.max(0, Math.min(31, v.position.x)),
          y: Math.max(0, Math.min(23, v.position.y)),
        },
      });
    }
  }
  return unique;
}

function mergeTranscript(existing: DialogueTurn[], incoming: DialogueTurn[]): DialogueTurn[] {
  const byId = new Map<string, DialogueTurn>();
  for (const t of existing) byId.set(t.turnId, t);
  for (const t of incoming) byId.set(t.turnId, t);
  const merged = Array.from(byId.values());
  return merged.slice(-MAX_TRANSCRIPT_ENTRIES);
}

export function validateChatDraft(draft: string): { valid: boolean; cleaned: string; error: string | null } {
  const cleaned = draft.trim();
  if (!cleaned) {
    return { valid: false, cleaned: '', error: 'Enter a message to speak with the villager.' };
  }
  if (cleaned.length > MAX_CHAT_LENGTH) {
    return {
      valid: false,
      cleaned: cleaned.slice(0, MAX_CHAT_LENGTH),
      error: `Message must be ${MAX_CHAT_LENGTH} characters or fewer.`,
    };
  }
  return { valid: true, cleaned, error: null };
}

export function formatGameClock(gameMinute: number): string {
  const normalized = ((gameMinute % 1440) + 1440) % 1440;
  const h = Math.floor(normalized / 60);
  const m = normalized % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

export function worldReducer(state: WorldUiState, action: WorldAction): WorldUiState {
  switch (action.type) {
    case 'MAP_LOADED':
      return { ...state, map: action.map };

    case 'SNAPSHOT_RECEIVED': {
      const cleanVillagers = dedupeVillagers(action.snapshot.villagers);
      const cleanSnapshot: WorldSnapshot = {
        ...action.snapshot,
        villagers: cleanVillagers,
      };
      const phase: ConnectionPhase =
        cleanSnapshot.cognitiveStatus === 'DEGRADED'
          ? 'Degraded'
          : cleanSnapshot.speed === 0
            ? 'Paused'
            : 'Running';
      const selectedVillagerId =
        state.selectedVillagerId && cleanVillagers.some((v) => v.id === state.selectedVillagerId)
          ? state.selectedVillagerId
          : (cleanVillagers[0]?.id ?? null);

      return {
        ...state,
        phase,
        snapshot: cleanSnapshot,
        selectedVillagerId,
        transcript: mergeTranscript(state.transcript, cleanSnapshot.recentDialogue),
        errorBanner: null,
      };
    }

    case 'DIALOGUE_APPENDED':
      return {
        ...state,
        transcript: mergeTranscript(state.transcript, action.turns),
      };

    case 'SELECT_VILLAGER':
      return { ...state, selectedVillagerId: action.villagerId };

    case 'CONNECTION_LOST':
      return { ...state, phase: 'Reconnecting' };

    case 'ERROR':
      return { ...state, phase: 'Error', errorBanner: action.message };

    default:
      return state;
  }
}
