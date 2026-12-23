import type { DialogueTurn, VillagerState } from '../types/world';

export interface ConversationThread {
  threadId: string;
  participantIds: string[];
  isGroup: boolean;
  isLive: boolean;
  includesPlayer: boolean;
  turns: DialogueTurn[];
  lastTurn: DialogueTurn;
  lastGameMinute: number;
  lastTimestamp: string;
  turnCount: number;
}

export interface ConversationSessionGroup {
  conversationId: string;
  turns: DialogueTurn[];
  firstGameMinute: number;
  participantIds: string[];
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

export function canonicalGroupThreadKey(participantIds: string[]): [string, string[]] {
  const unique = Array.from(new Set(participantIds.filter(Boolean)));
  const hasPlayer = unique.includes('player');
  const others = unique.filter((id) => id !== 'player').sort();
  const ordered = hasPlayer ? ['player', ...others] : others;
  if (ordered.length === 2) {
    const [tid, p1, p2] = canonicalThreadKey(ordered[0], ordered[1]);
    return [tid, [p1, p2]];
  }
  return [`group::${ordered.join('::')}`, ordered];
}

export function parseThreadIdParticipants(threadId: string): string[] {
  if (threadId.startsWith('group::')) {
    return threadId.slice('group::'.length).split('::').filter(Boolean);
  }
  const parts = threadId.split('::').filter(Boolean);
  return parts;
}

/**
 * Group flat dialogue turns into clean pairwise AND multi-party (3-4 villager) conversation threads
 * (v2.25 BUG-V224-06), sorted with LIVE active conversations first, then most-recently-active threads.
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
      participantIds: string[];
      turns: DialogueTurn[];
      lastOrder: number;
    }
  >();

  transcript.forEach((turn, idx) => {
    let threadId: string;
    let participantIds: string[];
    if (turn.groupParticipants && turn.groupParticipants.length > 2) {
      const [gid, ordered] = canonicalGroupThreadKey(turn.groupParticipants);
      threadId = gid;
      participantIds = ordered;
    } else {
      const [tid, p1, p2] = canonicalThreadKey(turn.speakerId, turn.listenerId);
      threadId = tid;
      participantIds = [p1, p2];
    }
    const existing = buckets.get(threadId);
    if (existing) {
      existing.turns.push(turn);
      existing.lastOrder = idx;
    } else {
      buckets.set(threadId, {
        participantIds,
        turns: [turn],
        lastOrder: idx,
      });
    }
  });

  const threads: Array<ConversationThread & { _lastOrder: number }> = [];
  for (const [threadId, bucket] of buckets.entries()) {
    const npcIds = bucket.participantIds.filter((pid) => pid !== 'player');
    const activeIds = npcIds.map((pid) => activeConvByVillager.get(pid)).filter(Boolean) as string[];
    const isLive =
      npcIds.length > 0 &&
      activeIds.length === npcIds.length &&
      new Set(activeIds).size === 1;
    const lastTurn = bucket.turns[bucket.turns.length - 1];
    threads.push({
      threadId,
      participantIds: bucket.participantIds,
      isGroup: bucket.participantIds.length > 2,
      isLive,
      includesPlayer: bucket.participantIds.includes('player'),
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

/**
 * Partition a thread's flat turns into contiguous/grouped conversation sessions by `conversationId`
 * so the UI can offer a 1-click "Play Conversation" TTS button for each multi-turn exchange.
 */
export function groupTurnsByConversation(turns: DialogueTurn[]): ConversationSessionGroup[] {
  const groups: ConversationSessionGroup[] = [];
  for (const turn of turns) {
    const cid = turn.conversationId || turn.turnId;
    const prev = groups[groups.length - 1];
    if (prev && prev.conversationId === cid) {
      prev.turns.push(turn);
      if (!prev.participantIds.includes(turn.speakerId)) {
        prev.participantIds.push(turn.speakerId);
      }
    } else {
      groups.push({
        conversationId: cid,
        turns: [turn],
        firstGameMinute: turn.gameMinute,
        participantIds: [turn.speakerId],
      });
    }
  }
  return groups;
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
  const firstNpc = thread.participantIds.find((pid) => pid !== 'player');
  return firstNpc ?? fallbackVillagerId;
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
