import { describe, expect, it } from 'vitest';
import * as fc from 'fast-check';
import {
  buildConversationThreads,
  canonicalThreadKey,
  countUnreadTurns,
  filterConversationThreads,
  getReplyTargetForThread,
  manhattanDistance,
  searchConversationThreads,
} from './conversationThreads';
import type { DialogueTurn, VillagerState } from '../types/world';

function makeVillager(id: string, name: string, activeConversationId: string | null = null): VillagerState {
  return {
    id,
    name,
    role: 'Villager',
    personality: 'Friendly',
    accentColor: '#38bdf8',
    homeZone: 'town_square',
    workZone: 'town_square',
    position: { x: 15, y: 11 },
    path: [],
    currentZone: 'town_square',
    activity: 'IDLE',
    activityLabel: 'Idle',
    mood: 'happy',
    activeConversationId,
    speechBubble: null,
    schedule: [],
    lastConversationMinute: 0,
  };
}

function makeTurn(
  turnId: string,
  speakerId: string,
  listenerId: string,
  text: string,
  gameMinute: number,
  createdAt: string,
): DialogueTurn {
  return {
    turnId,
    conversationId: `conv-${turnId}`,
    speakerId,
    speakerName: speakerId,
    listenerId,
    text,
    gameMinute,
    createdAt,
    degraded: false,
  };
}

describe('conversationThreads unit tests', () => {
  it('groups player-to-villager and NPC-to-NPC turns into canonical pairwise threads and prioritizes LIVE threads', () => {
    const villagers = [
      makeVillager('clara-baker', 'Clara', 'live-1'),
      makeVillager('tariq-farmer', 'Tariq', 'live-1'),
      makeVillager('owen-librarian', 'Owen', null),
    ];
    const turns: DialogueTurn[] = [
      makeTurn('t1', 'player', 'owen-librarian', 'Hi Owen!', 500, '2026-12-21T08:00:00Z'),
      makeTurn('t2', 'owen-librarian', 'player', 'Hello visitor!', 501, '2026-12-21T08:01:00Z'),
      makeTurn('t3', 'clara-baker', 'tariq-farmer', 'Fresh berries today?', 480, '2026-12-21T07:50:00Z'),
      makeTurn('t4', 'tariq-farmer', 'clara-baker', 'Just picked them!', 481, '2026-12-21T07:51:00Z'),
    ];

    const threads = buildConversationThreads(turns, villagers);
    expect(threads).toHaveLength(2);
    // Live Clara <-> Tariq thread comes first despite slightly older timestamp
    expect(threads[0].isLive).toBe(true);
    expect(threads[0].participantIds).toEqual(['clara-baker', 'tariq-farmer']);
    expect(threads[0].turns.map((t) => t.turnId)).toEqual(['t3', 't4']);

    expect(threads[1].isLive).toBe(false);
    expect(threads[1].includesPlayer).toBe(true);
    expect(threads[1].participantIds).toEqual(['player', 'owen-librarian']);
    expect(getReplyTargetForThread(threads[1], null)).toBe('owen-librarian');
  });

  it('filters threads cleanly by participant id', () => {
    const turns = [
      makeTurn('t1', 'player', 'clara-baker', 'Hello Clara', 400, '2026-12-21T07:00:00Z'),
      makeTurn('t2', 'bram-blacksmith', 'owen-librarian', 'Evening Owen', 410, '2026-12-21T07:05:00Z'),
    ];
    const threads = buildConversationThreads(turns, []);
    expect(filterConversationThreads(threads, 'all')).toHaveLength(2);
    expect(filterConversationThreads(threads, 'player')).toHaveLength(1);
    expect(filterConversationThreads(threads, 'bram-blacksmith')).toHaveLength(1);
    expect(filterConversationThreads(threads, 'mei-herbalist')).toHaveLength(0);
  });

  it('searches threads by keyword or participant display name and counts unread turns', () => {
    const turns = [
      makeTurn('t1', 'player', 'clara-baker', 'Heard a rumor about rain today', 400, '2026-12-21T07:00:00Z'),
      makeTurn('t2', 'bram-blacksmith', 'owen-librarian', 'Fresh iron hinges ready!', 410, '2026-12-21T07:05:00Z'),
    ];
    const threads = buildConversationThreads(turns, []);
    const names = new Map<string, string>([
      ['player', 'You'],
      ['clara-baker', 'Clara'],
      ['bram-blacksmith', 'Bram'],
      ['owen-librarian', 'Owen'],
    ]);
    expect(searchConversationThreads(threads, 'rumor', names)).toHaveLength(1);
    expect(searchConversationThreads(threads, 'owen', names)).toHaveLength(1);
    expect(searchConversationThreads(threads, '', names)).toHaveLength(2);
    expect(searchConversationThreads(threads, 'nonexistent', names)).toHaveLength(0);

    expect(countUnreadTurns(turns, null)).toBe(2);
    expect(countUnreadTurns(turns, 't1')).toBe(1);
    expect(countUnreadTurns(turns, 't2')).toBe(0);
    expect(manhattanDistance({ x: 15, y: 12 }, { x: 12, y: 8 })).toBe(7);
  });
});

describe('conversationThreads property-based tests (fast-check)', () => {
  const actorIds = ['player', 'clara-baker', 'bram-blacksmith', 'mei-herbalist', 'owen-librarian'];

  it('canonicalThreadKey is symmetric for any pair of distinct participants', () => {
    fc.assert(
      fc.property(fc.constantFrom(...actorIds), fc.constantFrom(...actorIds), (a, b) => {
        fc.pre(a !== b);
        const [k1, p1a, p1b] = canonicalThreadKey(a, b);
        const [k2, p2a, p2b] = canonicalThreadKey(b, a);
        expect(k1).toBe(k2);
        expect([p1a, p1b]).toEqual([p2a, p2b]);
      }),
    );
  });

  it('preserves every input turn exactly once across grouped threads', () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.tuple(
            fc.constantFrom(...actorIds),
            fc.constantFrom(...actorIds),
            fc.integer({ min: 0, max: 1439 }),
          ),
          { minLength: 0, maxLength: 30 },
        ),
        (pairs) => {
          const turns = pairs
            .filter(([s, l]) => s !== l)
            .map(([s, l, min], idx) =>
              makeTurn(
                `t-${idx}`,
                s,
                l,
                `msg ${idx}`,
                min,
                `2026-12-21T08:${String(idx % 60).padStart(2, '0')}:00Z`,
              ),
            );
          const threads = buildConversationThreads(turns, []);
          const total = threads.reduce((acc, t) => acc + t.turnCount, 0);
          expect(total).toBe(turns.length);
        },
      ),
    );
  });

  it('manhattanDistance is always non-negative and symmetric', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 39 }),
        fc.integer({ min: 0, max: 29 }),
        fc.integer({ min: 0, max: 39 }),
        fc.integer({ min: 0, max: 29 }),
        (x1, y1, x2, y2) => {
          const d1 = manhattanDistance({ x: x1, y: y1 }, { x: x2, y: y2 });
          const d2 = manhattanDistance({ x: x2, y: y2 }, { x: x1, y: y1 });
          expect(d1).toBeGreaterThanOrEqual(0);
          expect(d1).toBe(d2);
        },
      ),
    );
  });
});
