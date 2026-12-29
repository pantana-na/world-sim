import { describe, expect, it } from 'vitest';
import { initialWorldUiState, worldReducer } from './worldReducer';
import type { DialogueTurn, VillagerState, WorldSnapshot } from '../types/world';

function makeVillager(id: string): VillagerState {
  return {
    id,
    name: id,
    role: 'Baker',
    personality: 'Friendly',
    accentColor: '#f59e0b',
    homeZone: 'bakery',
    workZone: 'bakery',
    position: { x: 4, y: 4 },
    path: [],
    currentZone: 'bakery',
    activity: 'WORKING',
    activityLabel: 'Baking',
    mood: 'content',
    activeConversationId: null,
    speechBubble: null,
    schedule: [],
    lastConversationMinute: -1000,
  };
}

function makeTurn(id: string, day = 1, minute = 400): DialogueTurn {
  return {
    turnId: id,
    conversationId: 'conv-1',
    speakerId: 'clara-baker',
    speakerName: 'Clara',
    listenerId: 'player',
    text: `Line ${id}`,
    gameDay: day,
    gameMinute: minute,
    createdAt: '2026-12-23T10:00:00Z',
    degraded: false,
  };
}

describe('v2.26 BUG-V225-07 reset transcript clearing & runId supersede guard', () => {
  it('clears transcript on reset and rejects stale ticks/turns from superseded runIds', () => {
    const run1Snap: WorldSnapshot = {
      worldId: 'willowbrook-v1',
      runId: 'run-1',
      day: 12,
      gameMinute: 600,
      speed: 1,
      cognitiveStatus: 'ONLINE',
      cognitiveStatusDetail: null,
      villagers: [makeVillager('clara-baker')],
      recentDialogue: [makeTurn('old-1', 12, 590)],
    };
    const s1 = worldReducer(initialWorldUiState, { type: 'SNAPSHOT_RECEIVED', snapshot: run1Snap });
    expect(s1.transcript.map((t) => t.turnId)).toEqual(['old-1']);

    // Reset snapshot switches to run-2
    const run2Snap: WorldSnapshot = {
      ...run1Snap,
      runId: 'run-2',
      day: 1,
      gameMinute: 360,
      recentDialogue: [],
    };
    const s2 = worldReducer(s1, { type: 'SNAPSHOT_RECEIVED', snapshot: run2Snap });
    expect(s2.transcript).toHaveLength(0);
    expect(s2.resetGeneration).toBe(s1.resetGeneration + 1);
    expect(s2.supersededRunIds).toContain('run-1');

    // Out-of-order late tick from run-1 MUST NOT re-populate old conversation history
    const afterStaleTick = worldReducer(s2, { type: 'TICK_RECEIVED', snapshot: run1Snap });
    expect(afterStaleTick.snapshot?.runId).toBe('run-2');
    expect(afterStaleTick.transcript).toHaveLength(0);

    // Out-of-order DIALOGUE_APPENDED from run-1 or future day MUST be ignored
    const afterStaleTurn = worldReducer(s2, {
      type: 'DIALOGUE_APPENDED',
      turns: [makeTurn('old-2', 12, 595)],
      runId: 'run-1',
    });
    expect(afterStaleTurn.transcript).toHaveLength(0);

    const afterFutureDayTurn = worldReducer(s2, {
      type: 'DIALOGUE_APPENDED',
      turns: [makeTurn('old-3', 12, 599)],
    });
    expect(afterFutureDayTurn.transcript).toHaveLength(0);

    // Fresh turn from run-2 IS accepted
    const afterFresh = worldReducer(s2, {
      type: 'DIALOGUE_APPENDED',
      turns: [makeTurn('new-1', 1, 365)],
      runId: 'run-2',
    });
    expect(afterFresh.transcript.map((t) => t.turnId)).toEqual(['new-1']);

    // Cross-tab reset observed via TICK_RECEIVED with run-3 clears transcript cleanly
    const run3Snap: WorldSnapshot = { ...run2Snap, runId: 'run-3', recentDialogue: [] };
    const s3 = worldReducer(afterFresh, { type: 'TICK_RECEIVED', snapshot: run3Snap });
    expect(s3.transcript).toHaveLength(0);
    expect(s3.resetGeneration).toBe(afterFresh.resetGeneration + 1);
  });
});
