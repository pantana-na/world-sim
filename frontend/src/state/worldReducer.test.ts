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
  it('transitions cleanly across Running, Paused, Degraded, Reconnecting, and Error', () => {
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
    expect(running.selectedVillagerId).toBe('clara-baker');

    const paused = worldReducer(running, {
      type: 'SNAPSHOT_RECEIVED',
      snapshot: { ...snap, speed: 0 },
    });
    expect(paused.phase).toBe('Paused');

    const degraded = worldReducer(paused, {
      type: 'SNAPSHOT_RECEIVED',
      snapshot: { ...snap, cognitiveStatus: 'DEGRADED' },
    });
    expect(degraded.phase).toBe('Degraded');

    const reconnecting = worldReducer(degraded, { type: 'CONNECTION_LOST' });
    expect(reconnecting.phase).toBe('Reconnecting');

    const errored = worldReducer(reconnecting, { type: 'ERROR', message: 'Offline' });
    expect(errored.phase).toBe('Error');
    expect(errored.errorBanner).toBe('Offline');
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
  it('preserves villager uniqueness, bounded coordinates, and transcript cap across random streams', () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.constantFrom('clara-baker', 'bram-blacksmith', 'mei-herbalist', 'owen-librarian'),
            x: fc.integer({ min: -5, max: 40 }),
            y: fc.integer({ min: -5, max: 35 }),
          }),
          { minLength: 1, maxLength: 10 },
        ),
        fc.array(fc.string({ minLength: 1, maxLength: 12 }), { minLength: 0, maxLength: 140 }),
        (rawVillagers, turnIds) => {
          const snapshot: WorldSnapshot = {
            worldId: 'willowbrook-v1',
            day: 1,
            gameMinute: 420,
            speed: 1,
            cognitiveStatus: 'ONLINE',
            cognitiveStatusDetail: null,
            villagers: rawVillagers.map((v) => sampleVillager(v.id, v.x, v.y)),
            recentDialogue: turnIds.map((id, idx) => sampleTurn(`${id}-${idx}`)),
          };
          const next = worldReducer(initialWorldUiState, { type: 'SNAPSHOT_RECEIVED', snapshot });
          const ids = next.snapshot?.villagers.map((v) => v.id) ?? [];
          expect(new Set(ids).size).toBe(ids.length);
          for (const v of next.snapshot?.villagers ?? []) {
            expect(v.position.x).toBeGreaterThanOrEqual(0);
            expect(v.position.x).toBeLessThanOrEqual(31);
            expect(v.position.y).toBeGreaterThanOrEqual(0);
            expect(v.position.y).toBeLessThanOrEqual(23);
          }
          expect(next.transcript.length).toBeLessThanOrEqual(MAX_TRANSCRIPT_ENTRIES);
        },
      ),
      { numRuns: 50 },
    );
  });
});
