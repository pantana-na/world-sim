/**
 * Pure formatting and filtering helpers for the villager Inspector `Mind` tab (v2.31).
 */

import type { MemoryEntry } from '../types/world';

export type MemoryFilterMode = 'highlights' | 'all' | 'chats';

const DAY_PREFIX_RE = /^day\s+\d+(?:\s+(?:plan|reflection))?\s*:\s*/i;
const CHATTED_RE = /^Chatted at\s+([^—-]+?)\s*(?:—|-)\s*(.+)$/s;
const SPOKE_ROWAN_RE = /^Spoke with Rowan at\s+([^:]+?):\s*(.+)$/s;

export function normalizeMemoryKey(text: string): string {
  return text.trim().replace(DAY_PREFIX_RE, '').toLowerCase().replace(/\s+/g, ' ').slice(0, 90);
}

export function credibilityTier(score: number): string {
  if (score >= 75) return 'Trusted Pillar';
  if (score >= 45) return 'Steady Neighbor';
  return 'Skeptical';
}

export function memoryKindLabel(kind: MemoryEntry['kind']): 'Reflection' | 'Event' | 'Chat' {
  if (kind === 'REFLECTION') return 'Reflection';
  if (kind === 'OBSERVATION') return 'Event';
  return 'Chat';
}

export interface FormattedChatMemory {
  headline: string;
  snippet: string;
}

/** Collapse a raw `Chatted at Zone — A: "..." · B: "..."` digest into a compact headline + expandable snippet. */
export function formatChatMemoryTitle(summary: string, ownerName?: string): FormattedChatMemory {
  const rowanMatch = summary.match(SPOKE_ROWAN_RE);
  if (rowanMatch) {
    return {
      headline: `${rowanMatch[1].trim()} — with Rowan`,
      snippet: rowanMatch[2].trim(),
    };
  }
  const chatMatch = summary.match(CHATTED_RE);
  if (chatMatch) {
    const zone = chatMatch[1].trim();
    const body = chatMatch[2].trim();
    const speakerMatches = [...body.matchAll(/(?:^|·\s*)([A-Z][a-z]+):/g)].map((m) => m[1]);
    const uniqueOthers = [...new Set(speakerMatches)].filter(
      (n) => !ownerName || n.toLowerCase() !== ownerName.toLowerCase(),
    );
    const withStr = uniqueOthers.length > 0 ? ` — with ${uniqueOthers.slice(0, 3).join(', ')}` : '';
    return { headline: `${zone}${withStr}`, snippet: body };
  }
  return { headline: summary.slice(0, 88), snippet: summary };
}

/**
 * Filter & deduplicate episodic memories for the `Mind` tab.
 * - `highlights` (default): `REFLECTION`, `OBSERVATION`, and high-impact `CONVERSATION` (`importance >= 8`).
 * - `chats`: `CONVERSATION` entries only.
 * - `all`: all episodic entries.
 * Strips entries whose normalized text duplicates one of `coreMemories` (e.g. `Day N plan:` echo).
 */
export function filterAndSortMemories(
  memories: readonly MemoryEntry[],
  coreMemories: readonly string[] | undefined,
  mode: MemoryFilterMode,
): MemoryEntry[] {
  const coreKeys = new Set((coreMemories ?? []).map(normalizeMemoryKey).filter(Boolean));
  const seen = new Set<string>();
  const filtered: MemoryEntry[] = [];

  for (const m of memories) {
    if (mode === 'highlights' && m.kind === 'CONVERSATION' && m.importance < 8) {
      continue;
    }
    if (mode === 'chats' && m.kind !== 'CONVERSATION') {
      continue;
    }
    const key = normalizeMemoryKey(m.summary);
    if (coreKeys.has(key) || seen.has(key)) {
      continue;
    }
    seen.add(key);
    filtered.push(m);
  }

  return filtered.sort((a, b) => {
    if (b.gameDay !== a.gameDay) return b.gameDay - a.gameDay;
    if (mode === 'highlights' && b.importance !== a.importance) return b.importance - a.importance;
    return b.gameMinute - a.gameMinute;
  });
}

/** Deduplicate `knownGossip` strings and drop echoes of already-displayed active loans/tabs. */
export function dedupeGossip(gossip: readonly string[] | undefined, limit = 3): string[] {
  if (!gossip || gossip.length === 0) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (let i = gossip.length - 1; i >= 0; i -= 1) {
    const raw = gossip[i].trim();
    if (!raw) continue;
    const low = raw.toLowerCase();
    if (low.includes('on trade tab (due day') || low.startsWith('active ') && low.includes('community loan')) {
      continue;
    }
    const key = low.replace(/\s+/g, ' ').slice(0, 48);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(raw);
    if (out.length >= limit) break;
  }
  return out;
}
