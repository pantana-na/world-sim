import { describe, expect, it } from 'vitest';
import fc from 'fast-check';
import {
  formatGameClock,
  getLatestRelevantTurnId,
  initialWorldUiState,
  MAX_CHAT_LENGTH,
  MAX_TRANSCRIPT_ENTRIES,
  resolvePauseToggleSpeed,
  validateChatDraft,
  worldReducer,
} from './worldReducer';
import { MAP_COLS, MAP_ROWS } from '../game/sceneLayout';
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

function sampleTurn(id: string, speakerId = 'clara-baker', listenerId = 'player'): DialogueTurn {
  return {
    turnId: id,
    conversationId: 'c1',
    speakerId,
    speakerName: speakerId,
    listenerId,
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
    expect(running.connectionStatus).toBe('Live');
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

    // Degraded status surfaces cognitiveStatusDetail in errorBanner (BUG-02)
    const degraded = worldReducer(afterReset, {
      type: 'TICK_RECEIVED',
      snapshot: {
        ...snap,
        cognitiveStatus: 'DEGRADED',
        cognitiveStatusDetail: 'Vertex AI project not configured',
      },
    });
    expect(degraded.phase).toBe('Degraded');
    expect(degraded.errorBanner).toBe('Vertex AI project not configured');

    const authErr = worldReducer(degraded, { type: 'AUTH_ERROR', message: 'IAP required' });
    expect(authErr.phase).toBe('AuthError');
    expect(authErr.connectionStatus).toBe('AuthError');
    // Connection loss and incremental ticks do not mask AuthError (BUG-02)
    expect(worldReducer(authErr, { type: 'CONNECTION_LOST' }).phase).toBe('AuthError');
    expect(worldReducer(authErr, { type: 'TICK_RECEIVED', snapshot: snap }).phase).toBe('AuthError');
    expect(worldReducer(authErr, { type: 'TICK_RECEIVED', snapshot: snap }).errorBanner).toBe('IAP required');
  });

  it('scopes memory refresh key to selected villager even past 100 transcript entries (BUG-03)', () => {
    const baseTurns: DialogueTurn[] = [
      sampleTurn('t-clara-1', 'clara-baker', 'tariq-farmer'),
      sampleTurn('t-mei-1', 'mei-herbalist', 'nora-innkeeper'),
    ];
    expect(getLatestRelevantTurnId(baseTurns, 'clara-baker')).toBe('t-clara-1');
    expect(getLatestRelevantTurnId(baseTurns, 'bram-blacksmith')).toBeNull();

    // Unrelated NPC turn does NOT change Clara's refresh key
    const withUnrelated = [...baseTurns, sampleTurn('t-mei-2', 'mei-herbalist', 'owen-librarian')];
    expect(getLatestRelevantTurnId(withUnrelated, 'clara-baker')).toBe('t-clara-1');

    // Past 100 capped entries, a new turn involving Clara STILL updates her key
    const capped = Array.from({ length: MAX_TRANSCRIPT_ENTRIES }, (_, i) =>
      sampleTurn(`t-cap-${i}`, 'mei-herbalist', 'nora-innkeeper'),
    );
    const afterCap = [...capped.slice(1), sampleTurn('t-clara-latest', 'player', 'clara-baker')];
    expect(afterCap).toHaveLength(MAX_TRANSCRIPT_ENTRIES);
    expect(getLatestRelevantTurnId(afterCap, 'clara-baker')).toBe('t-clara-latest');
  });

  it('toggles Pause and Resume cleanly using last non-zero speed (BUG-01)', () => {
    expect(resolvePauseToggleSpeed(1, 1)).toBe(0);
    expect(resolvePauseToggleSpeed(4, 4)).toBe(0);
    expect(resolvePauseToggleSpeed(0, 4)).toBe(4);
    expect(resolvePauseToggleSpeed(0, 2)).toBe(2);
    expect(resolvePauseToggleSpeed(0, 1)).toBe(1);
  });

  it('preserves adapted schedule metadata across ticks and clears on reset snapshot', () => {
    const adaptedVillager: VillagerState = {
      ...sampleVillager('clara-baker'),
      mood: 'excited',
      schedule: [
        {
          startMinute: 0,
          endMinute: 1440,
          zoneId: 'inn',
          activity: 'SOCIALIZING',
          description: 'Meeting visitor at Lantern Inn',
          isAdapted: true,
          reason: 'Visitor invited Clara to Lantern Inn',
        },
      ],
    };
    const snap: WorldSnapshot = {
      worldId: 'willowbrook-v1',
      day: 1,
      gameMinute: 400,
      speed: 1,
      cognitiveStatus: 'ONLINE',
      cognitiveStatusDetail: null,
      villagers: [adaptedVillager],
      recentDialogue: [],
    };
    const state1 = worldReducer(initialWorldUiState, { type: 'TICK_RECEIVED', snapshot: snap });
    expect(state1.snapshot?.villagers[0].mood).toBe('excited');
    expect(state1.snapshot?.villagers[0].schedule[0].isAdapted).toBe(true);
    expect(state1.snapshot?.villagers[0].schedule[0].reason).toBe('Visitor invited Clara to Lantern Inn');

    const resetSnap: WorldSnapshot = {
      ...snap,
      gameMinute: 360,
      villagers: [sampleVillager('clara-baker')],
    };
    const state2 = worldReducer(state1, { type: 'SNAPSHOT_RECEIVED', snapshot: resetSnap });
    expect(state2.snapshot?.villagers[0].schedule).toHaveLength(0);
  });

  it('preserves full 40x30 tile coordinates for eastern buildings and southern dock villagers (BUG-V2122-01)', () => {
    const snap: WorldSnapshot = {
      worldId: 'willowbrook-v1',
      day: 11,
      gameMinute: 330,
      speed: 1,
      cognitiveStatus: 'ONLINE',
      cognitiveStatusDetail: null,
      villagers: [
        sampleVillager('darius-carpenter', 34, 5), // Timber Mill interior
        sampleVillager('elena-tailor', 35, 11), // Loom House interior
        sampleVillager('priya-potter', 34, 19), // Clay Kiln interior
        sampleVillager('mateo-fisher', 17, 25), // Willow Creek Dock
      ],
      recentDialogue: [],
    };
    const next = worldReducer(initialWorldUiState, { type: 'SNAPSHOT_RECEIVED', snapshot: snap });
    const byId = Object.fromEntries((next.snapshot?.villagers ?? []).map((v) => [v.id, v.position]));
    expect(byId['darius-carpenter']).toEqual({ x: 34, y: 5 });
    expect(byId['elena-tailor']).toEqual({ x: 35, y: 11 });
    expect(byId['priya-potter']).toEqual({ x: 34, y: 19 });
    expect(byId['mateo-fisher']).toEqual({ x: 17, y: 25 });

    const ticked = worldReducer(next, { type: 'TICK_RECEIVED', snapshot: snap });
    const tickedById = Object.fromEntries((ticked.snapshot?.villagers ?? []).map((v) => [v.id, v.position]));
    expect(tickedById['darius-carpenter']).toEqual({ x: 34, y: 5 });
    expect(tickedById['elena-tailor']).toEqual({ x: 35, y: 11 });
    expect(tickedById['priya-potter']).toEqual({ x: 34, y: 19 });
    expect(tickedById['mateo-fisher']).toEqual({ x: 17, y: 25 });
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
                id: fc.constantFrom(
                  'clara-baker',
                  'bram-blacksmith',
                  'darius-carpenter',
                  'elena-tailor',
                  'mateo-fisher',
                  'priya-potter',
                ),
                x: fc.integer({ min: -5, max: 50 }),
                y: fc.integer({ min: -5, max: 40 }),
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
              expect(v.position.x).toBeLessThanOrEqual(MAP_COLS - 1);
              expect(v.position.y).toBeGreaterThanOrEqual(0);
              expect(v.position.y).toBeLessThanOrEqual(MAP_ROWS - 1);
            }
            expect(st.transcript.length).toBeLessThanOrEqual(MAX_TRANSCRIPT_ENTRIES);
          }
        },
      ),
      { numRuns: 50 },
    );
  });

  it('enforces pause toggle involution and relevant turn scoping across generated streams', () => {
    fc.assert(
      fc.property(
        fc.constantFrom<0 | 1 | 2 | 4>(0, 1, 2, 4),
        fc.constantFrom<1 | 2 | 4>(1, 2, 4),
        (curSpeed, lastSpeed) => {
          const next = resolvePauseToggleSpeed(curSpeed, lastSpeed);
          if (curSpeed === 0) {
            expect(next).toBe(lastSpeed);
          } else {
            expect(next).toBe(0);
          }
        },
      ),
      { numRuns: 50 },
    );

    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            id: fc.string({ minLength: 1, maxLength: 8 }),
            speaker: fc.constantFrom('clara-baker', 'bram-blacksmith', 'mei-herbalist', 'player'),
            listener: fc.constantFrom('clara-baker', 'bram-blacksmith', 'mei-herbalist', 'player'),
          }),
          { minLength: 0, maxLength: 30 },
        ),
        fc.constantFrom('clara-baker', 'bram-blacksmith', 'mei-herbalist'),
        (rawTurns, targetId) => {
          const turns = rawTurns.map((r, i) => sampleTurn(`t-${i}-${r.id}`, r.speaker, r.listener));
          const latest = getLatestRelevantTurnId(turns, targetId);
          const expected = [...turns].reverse().find((t) => t.speakerId === targetId || t.listenerId === targetId);
          expect(latest).toBe(expected ? expected.turnId : null);
        },
      ),
      { numRuns: 50 },
    );
  });
});
