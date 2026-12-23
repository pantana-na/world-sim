import { MAP_COLS, MAP_ROWS } from '../game/sceneLayout';
import type { DialogueTurn, VillageMapPayload, VillagerState, WorldSnapshot } from '../types/world';

export const MAX_TRANSCRIPT_ENTRIES = 100;
export const MAX_CHAT_LENGTH = 400;

export type ConnectionPhase =
  | 'Connecting'
  | 'Running'
  | 'Paused'
  | 'Degraded'
  | 'Reconnecting'
  | 'AuthError'
  | 'Error';

export type ConnectionStatus = 'Connecting' | 'Live' | 'Reconnecting' | 'AuthError' | 'Error';

export interface WorldUiState {
  connectionStatus: ConnectionStatus;
  phase: ConnectionPhase;
  map: VillageMapPayload | null;
  snapshot: WorldSnapshot | null;
  selectedVillagerId: string | null;
  transcript: DialogueTurn[];
  resetGeneration: number;
  supersededRunIds: string[];
  errorBanner: string | null;
}

export type WorldAction =
  | { type: 'MAP_LOADED'; map: VillageMapPayload }
  | { type: 'SNAPSHOT_RECEIVED'; snapshot: WorldSnapshot }
  | { type: 'TICK_RECEIVED'; snapshot: WorldSnapshot }
  | { type: 'DIALOGUE_APPENDED'; turns: DialogueTurn[]; runId?: string }
  | { type: 'SELECT_VILLAGER'; villagerId: string | null }
  | { type: 'CONNECTION_LOST' }
  | { type: 'AUTH_ERROR'; message: string }
  | { type: 'ERROR'; message: string };

export const initialWorldUiState: WorldUiState = {
  connectionStatus: 'Connecting',
  phase: 'Connecting',
  map: null,
  snapshot: null,
  selectedVillagerId: null,
  transcript: [],
  resetGeneration: 0,
  supersededRunIds: [],
  errorBanner: null,
};

function dedupeVillagers(
  villagers: VillagerState[],
  maxX = MAP_COLS - 1,
  maxY = MAP_ROWS - 1,
): VillagerState[] {
  const seen = new Set<string>();
  const unique: VillagerState[] = [];
  for (const v of villagers) {
    if (!seen.has(v.id)) {
      seen.add(v.id);
      unique.push({
        ...v,
        position: {
          x: Math.max(0, Math.min(maxX, v.position.x)),
          y: Math.max(0, Math.min(maxY, v.position.y)),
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

export function getLatestRelevantTurnId(
  transcript: DialogueTurn[],
  villagerId: string | null,
): string | null {
  if (!villagerId) return null;
  for (let i = transcript.length - 1; i >= 0; i -= 1) {
    const t = transcript[i];
    if (t.speakerId === villagerId || t.listenerId === villagerId) {
      return t.turnId;
    }
  }
  return null;
}

export function resolvePauseToggleSpeed(
  currentSpeed: 0 | 1 | 2 | 4,
  lastNonZeroSpeed: 1 | 2 | 4,
): 0 | 1 | 2 | 4 {
  return currentSpeed === 0 ? lastNonZeroSpeed : 0;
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

function applySnapshotState(
  state: WorldUiState,
  incoming: WorldSnapshot,
  replaceTranscript: boolean,
): WorldUiState {
  // Sticky AuthError on incremental ticks; only an authoritative full snapshot recovers auth state
  if (!replaceTranscript && state.phase === 'AuthError') {
    return state;
  }

  // v2.26 BUG-V225-07: Track superseded runIds so an out-of-order tick from a prior run can never
  // merge old conversation history back into the UI after a world reset, and clear transcript cleanly
  // if another tab/API triggers a reset (runId switch or Day 1 06:00 rollback).
  const prevRunId = state.snapshot?.runId;
  const nextRunId = incoming.runId;
  let superseded = state.supersededRunIds;
  if (!replaceTranscript && nextRunId && superseded.includes(nextRunId)) {
    return state;
  }
  const runSwitched = Boolean(prevRunId && nextRunId && prevRunId !== nextRunId);
  const clockRolledBack = Boolean(
    !replaceTranscript &&
      !nextRunId &&
      state.snapshot &&
      incoming.day === 1 &&
      incoming.gameMinute <= 365 &&
      (state.snapshot.day > 1 || state.snapshot.gameMinute > 400),
  );
  const shouldReplace = replaceTranscript || runSwitched || clockRolledBack;
  if (runSwitched && prevRunId && !superseded.includes(prevRunId)) {
    superseded = [...superseded, prevRunId].slice(-8);
  }

  const maxX = Math.max(1, (state.map?.width ?? MAP_COLS) - 1);
  const maxY = Math.max(1, (state.map?.height ?? MAP_ROWS) - 1);
  const cleanVillagers = dedupeVillagers(incoming.villagers, maxX, maxY);
  const cleanSnapshot: WorldSnapshot = {
    ...incoming,
    villagers: cleanVillagers,
    ...(incoming.playerAvatar
      ? {
          playerAvatar: {
            ...incoming.playerAvatar,
            position: {
              x: Math.max(0, Math.min(maxX, incoming.playerAvatar.position.x)),
              y: Math.max(0, Math.min(maxY, incoming.playerAvatar.position.y)),
            },
          },
        }
      : {}),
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

  const errorBanner =
    cleanSnapshot.cognitiveStatus === 'DEGRADED'
      ? (cleanSnapshot.cognitiveStatusDetail ??
        'AI Cognition Temporarily Degraded (WAF-03) — Villagers continue their deterministic daily routines.')
      : null;

  return {
    ...state,
    connectionStatus: 'Live',
    phase,
    snapshot: cleanSnapshot,
    selectedVillagerId,
    transcript: shouldReplace
      ? mergeTranscript([], cleanSnapshot.recentDialogue)
      : mergeTranscript(state.transcript, cleanSnapshot.recentDialogue),
    resetGeneration: shouldReplace ? state.resetGeneration + 1 : state.resetGeneration,
    supersededRunIds: superseded,
    errorBanner,
  };
}

export function worldReducer(state: WorldUiState, action: WorldAction): WorldUiState {
  switch (action.type) {
    case 'MAP_LOADED':
      return { ...state, map: action.map };

    case 'SNAPSHOT_RECEIVED':
      // Authoritative full snapshot (connect or world reset): replaces transcript cleanly
      return applySnapshotState(state, action.snapshot, true);

    case 'TICK_RECEIVED':
      // Incremental tick update: preserves accumulated transcript entries & sticky AuthError
      return applySnapshotState(state, action.snapshot, false);

    case 'DIALOGUE_APPENDED': {
      // v2.26 BUG-V225-07: Ignore stale dialogue frames from a superseded/prior run after reset
      const activeRunId = state.snapshot?.runId;
      if (action.runId && (state.supersededRunIds.includes(action.runId) || (activeRunId && action.runId !== activeRunId))) {
        return state;
      }
      const curDay = state.snapshot?.day;
      const freshTurns =
        curDay !== undefined
          ? action.turns.filter((t) => t.gameDay === undefined || t.gameDay <= curDay)
          : action.turns;
      if (freshTurns.length === 0) {
        return state;
      }
      return {
        ...state,
        transcript: mergeTranscript(state.transcript, freshTurns),
      };
    }

    case 'SELECT_VILLAGER':
      return { ...state, selectedVillagerId: action.villagerId };

    case 'CONNECTION_LOST':
      return state.phase === 'AuthError'
        ? state
        : { ...state, connectionStatus: 'Reconnecting', phase: 'Reconnecting' };

    case 'AUTH_ERROR':
      return {
        ...state,
        connectionStatus: 'AuthError',
        phase: 'AuthError',
        errorBanner: action.message,
      };

    case 'ERROR':
      return {
        ...state,
        connectionStatus: 'Error',
        phase: 'Error',
        errorBanner: action.message,
      };

    default:
      return state;
  }
}
