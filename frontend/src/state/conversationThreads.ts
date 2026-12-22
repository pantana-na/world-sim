import type { DialogueTurn, VillagerState } from '../types/world';

export interface ConversationThread {
  threadId: string;
  participantIds: [string, string];
  isLive: boolean;
  includesPlayer: boolean;
  turns: DialogueTurn[];
  lastTurn: DialogueTurn;
  lastGameMinute: number;
  lastTimestamp: string;
  turnCount: number;
}

export function canonicalThreadKey(a: string, b: string): [string, string, string] {
  if (a === 'player' && b !== 'player') {
    return [`player::${b}`, 'player', b];
  }
  if (b === 'player' && a !== 'player') {
    return [`player::${a}`, 'player', a];
  }
  const [first, second] = a <= b ? [a, b] : [b, a];
  return [`${first}::${second}`, first, second];
}

/**
 * Group flat dialogue turns into clean pairwise conversation threads (e.g. `You <-> Clara`, `Clara <-> Tariq`),
 * sorted with LIVE active conversations first, then most-recently-active threads.
 */
export function buildConversationThreads(
  transcript: DialogueTurn[],
  villagers: VillagerState[],
): ConversationThread[] {
  const activeConvByVillager = new Map<string, string>();
  for (const v of villagers) {
    if (v.activeConversationId) {
      activeConvByVillager.set(v.id, v.activeConversationId);
    }
  }

  const buckets = new Map<
    string,
    {
      participantIds: [string, string];
      turns: DialogueTurn[];
      lastOrder: number;
    }
  >();

  transcript.forEach((turn, idx) => {
    const [threadId, p1, p2] = canonicalThreadKey(turn.speakerId, turn.listenerId);
    const existing = buckets.get(threadId);
    if (existing) {
      existing.turns.push(turn);
      existing.lastOrder = idx;
    } else {
      buckets.set(threadId, {
        participantIds: [p1, p2],
        turns: [turn],
        lastOrder: idx,
      });
    }
  });

  const threads: Array<ConversationThread & { _lastOrder: number }> = [];
  for (const [threadId, bucket] of buckets.entries()) {
    const [p1, p2] = bucket.participantIds;
    const conv1 = activeConvByVillager.get(p1);
    const conv2 = activeConvByVillager.get(p2);
    const isLive = Boolean(conv1 && conv2 && conv1 === conv2);
    const lastTurn = bucket.turns[bucket.turns.length - 1];
    threads.push({
      threadId,
      participantIds: [p1, p2],
      isLive,
      includesPlayer: p1 === 'player' || p2 === 'player',
      turns: bucket.turns,
      lastTurn,
      lastGameMinute: lastTurn.gameMinute,
      lastTimestamp: lastTurn.createdAt,
      turnCount: bucket.turns.length,
      _lastOrder: bucket.lastOrder,
    });
  }

  threads.sort((a, b) => {
    if (a.isLive !== b.isLive) return a.isLive ? -1 : 1;
    if (b.lastTimestamp !== a.lastTimestamp) {
      return b.lastTimestamp.localeCompare(a.lastTimestamp);
    }
    return b._lastOrder - a._lastOrder;
  });

  return threads.map(({ _lastOrder: _ignored, ...thread }) => thread);
}

export function filterConversationThreads(
  threads: ConversationThread[],
  participantFilter: string | null,
): ConversationThread[] {
  if (!participantFilter || participantFilter === 'all') {
    return threads;
  }
  return threads.filter((t) => t.participantIds.includes(participantFilter));
}

export function getReplyTargetForThread(
  thread: ConversationThread | null,
  fallbackVillagerId: string | null,
): string | null {
  if (!thread) return fallbackVillagerId;
  const [p1, p2] = thread.participantIds;
  if (p1 === 'player') return p2;
  if (p2 === 'player') return p1;
  return p1;
}

export function searchConversationThreads(
  threads: ConversationThread[],
  query: string,
  nameById?: ReadonlyMap<string, string>,
): ConversationThread[] {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return threads;
  return threads.filter((thread) => {
    const namesMatch = thread.participantIds.some((pid) => {
      const display = (nameById?.get(pid) ?? pid).toLowerCase();
      return display.includes(normalized) || pid.toLowerCase().includes(normalized);
    });
    if (namesMatch) return true;
    return thread.turns.some(
      (turn) =>
        turn.text.toLowerCase().includes(normalized) ||
        turn.speakerName.toLowerCase().includes(normalized),
    );
  });
}

export function manhattanDistance(
  a: { x: number; y: number },
  b: { x: number; y: number },
): number {
  return Math.abs(a.x - b.x) + Math.abs(a.y - b.y);
}

export function countUnreadTurns(
  transcript: DialogueTurn[],
  lastSeenTurnId: string | null,
): number {
  if (transcript.length === 0) return 0;
  if (!lastSeenTurnId) return transcript.length;
  const idx = transcript.findIndex((t) => t.turnId === lastSeenTurnId);
  if (idx === -1) return transcript.length;
  return Math.max(0, transcript.length - 1 - idx);
}
