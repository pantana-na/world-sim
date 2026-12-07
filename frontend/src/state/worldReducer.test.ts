import { describe, expect, it } from 'vitest';
import fc from 'fast-check';
import {
  formatGameClock,
  initialWorldUiState,
  MAX_CHAT_LENGTH,
  MAX_TRANSCRIPT_ENTRIES,
  validateChatDraft,
  worldReducer,
} from './worldReducer';
import type { DialogueTurn, VillagerState, WorldSnapshot } from '../types/world';

function sampleVillager(id: string, x = 5, y = 5): VillagerState {
  return {
    id,
    name: id,
    role: 'Baker',
    personality: 'Friendly',
    accentColor: '#f59e0b',
    homeZone: 'bakery',
    workZone: 'bakery',
    position: { x, y },
    path: [],
    currentZone: 'bakery',
    activity: 'WORKING',
    activityLabel: 'Baking',
    mood: 'cheerful',
    activeConversationId: null,
    speechBubble: null,
    schedule: [],
    lastConversationMinute: -1000,
  };
}

function sampleTurn(id: string): DialogueTurn {
  return {
    turnId: id,
    conversationId: 'c1',
    speakerId: 'clara-baker',
    speakerName: 'Clara',
    listenerId: 'player',
    text: 'Hello there!',
    gameMinute: 400,
    createdAt: '2026-12-07T10:00:00Z',
    degraded: false,
  };
}

describe('worldReducer deterministic unit tests', () => {
  it('transitions cleanly across Running, Paused, Degraded, Reconnecting, AuthError, and reset', () => {
    const snap: WorldSnapshot = {
      worldId: 'willowbrook-v1',
      day: 1,
      gameMinute: 390,
      speed: 1,
      cognitiveStatus: 'ONLINE',
      cognitiveStatusDetail: null,
      villagers: [sampleVillager('clara-baker')],
      recentDialogue: [sampleTurn('t1')],
    };
    const running = worldReducer(initialWorldUiState, { type: 'SNAPSHOT_RECEIVED', snapshot: snap });
    expect(running.phase).toBe('Running');
    expect(running.transcript).toHaveLength(1);
    expect(running.resetGeneration).toBe(1);

    // Incremental tick preserves transcript
    const ticked = worldReducer(running, {
      type: 'TICK_RECEIVED',
      snapshot: { ...snap, speed: 0, recentDialogue: [] },
    });
    expect(ticked.phase).toBe('Paused');
    expect(ticked.transcript).toHaveLength(1);

    // Authoritative world reset snapshot clears transcript and bumps resetGeneration (F-08)
    const afterReset = worldReducer(ticked, {
      type: 'SNAPSHOT_RECEIVED',
      snapshot: { ...snap, day: 1, gameMinute: 360, recentDialogue: [] },
    });
    expect(afterReset.transcript).toHaveLength(0);
    expect(afterReset.resetGeneration).toBe(2);

    const degraded = worldReducer(afterReset, {
      type: 'TICK_RECEIVED',
      snapshot: { ...snap, cognitiveStatus: 'DEGRADED' },
    });
    expect(degraded.phase).toBe('Degraded');

    const authErr = worldReducer(degraded, { type: 'AUTH_ERROR', message: 'IAP required' });
    expect(authErr.phase).toBe('AuthError');
    // Connection loss does not mask AuthError
    expect(worldReducer(authErr, { type: 'CONNECTION_LOST' }).phase).toBe('AuthError');
  });

  it('validates chat drafts and formats game clock accurately', () => {
    expect(validateChatDraft('   ').valid).toBe(false);
    expect(validateChatDraft('a'.repeat(MAX_CHAT_LENGTH + 1)).valid).toBe(false);
    expect(validateChatDraft('  Hello Clara! ').cleaned).toBe('Hello Clara!');
    expect(formatGameClock(360)).toBe('06:00');
    expect(formatGameClock(1439)).toBe('23:59');
  });
});

describe('worldReducer property-based tests (fast-check)', () => {
  it('preserves villager uniqueness, bounded coordinates, transcript cap & reset invariants across multi-step streams', () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            kind: fc.constantFrom('SNAPSHOT_RECEIVED', 'TICK_RECEIVED', 'DIALOGUE_APPENDED', 'RESET'),
            villagers: fc.array(
              fc.record({
                id: fc.constantFrom('clara-baker', 'bram-blacksmith', 'mei-herbalist', 'owen-librarian'),
                x: fc.integer({ min: -5, max: 40 }),
                y: fc.integer({ min: -5, max: 35 }),
              }),
              { minLength: 1, maxLength: 6 },
            ),
            turnIds: fc.array(fc.string({ minLength: 1, maxLength: 8 }), { minLength: 0, maxLength: 25 }),
          }),
          { minLength: 1, maxLength: 15 },
        ),
        (events) => {
          let st = initialWorldUiState;
          for (let step = 0; step < events.length; step++) {
            const ev = events[step];
            const turns = ev.turnIds.map((id, idx) => sampleTurn(`${step}-${idx}-${id}`));
            const snapshot: WorldSnapshot = {
              worldId: 'willowbrook-v1',
              day: 1,
              gameMinute: 420,
              speed: 1,
              cognitiveStatus: 'ONLINE',
              cognitiveStatusDetail: null,
              villagers: ev.villagers.map((v) => sampleVillager(v.id, v.x, v.y)),
              recentDialogue: ev.kind === 'RESET' ? [] : turns,
            };

            if (ev.kind === 'RESET' || ev.kind === 'SNAPSHOT_RECEIVED') {
              st = worldReducer(st, { type: 'SNAPSHOT_RECEIVED', snapshot });
              if (ev.kind === 'RESET') {
                expect(st.transcript).toHaveLength(0);
              }
            } else if (ev.kind === 'TICK_RECEIVED') {
              st = worldReducer(st, { type: 'TICK_RECEIVED', snapshot });
            } else {
              st = worldReducer(st, { type: 'DIALOGUE_APPENDED', turns });
            }

            const ids = st.snapshot?.villagers.map((v) => v.id) ?? [];
            expect(new Set(ids).size).toBe(ids.length);
            for (const v of st.snapshot?.villagers ?? []) {
              expect(v.position.x).toBeGreaterThanOrEqual(0);
              expect(v.position.x).toBeLessThanOrEqual(31);
              expect(v.position.y).toBeGreaterThanOrEqual(0);
              expect(v.position.y).toBeLessThanOrEqual(23);
            }
            expect(st.transcript.length).toBeLessThanOrEqual(MAX_TRANSCRIPT_ENTRIES);
          }
        },
      ),
      { numRuns: 50 },
    );
  });
});
