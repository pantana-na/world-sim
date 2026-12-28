import { describe, expect, it } from 'vitest';
import type { MemoryEntry } from '../types/world';
import {
  credibilityTier,
  dedupeGossip,
  filterAndSortMemories,
  formatChatMemoryTitle,
} from './mindFormat';

const mk = (overrides: Partial<MemoryEntry>): MemoryEntry => ({
  memoryId: 'm1',
  villagerId: 'clara-baker',
  kind: 'CONVERSATION',
  summary: 'Chatted at Town Square — Clara: "Hi" · Darius: "Hey"',
  importance: 6,
  gameDay: 2,
  gameMinute: 600,
  createdAt: '2026-12-28T00:00:00Z',
  ...overrides,
});

describe('mindFormat (v2.31 Mind tab helpers)', () => {
  it('highlights filter excludes routine chitchat (imp < 8) and deduplicates Day N plan against coreMemories', () => {
    const core = ["Day 1: Yesterday's steady bread sales helped, though berry prices stayed high."];
    const mems = [
      mk({ memoryId: 'm-chat-low', kind: 'CONVERSATION', importance: 6, gameDay: 2, gameMinute: 700 }),
      mk({
        memoryId: 'm-chat-high',
        kind: 'CONVERSATION',
        importance: 8,
        summary: 'Spoke with Rowan at Sunlit Bakery: Rowan mediated the feud.',
        gameDay: 2,
        gameMinute: 650,
      }),
      mk({
        memoryId: 'm-dup',
        kind: 'REFLECTION',
        importance: 8,
        summary: "Day 2 plan: Yesterday's steady bread sales helped, though berry prices stayed high.",
        gameDay: 2,
        gameMinute: 0,
      }),
      mk({
        memoryId: 'm-obs',
        kind: 'OBSERVATION',
        importance: 7,
        summary: 'Defaulted on a 20g trade tab with Bram.',
        gameDay: 2,
        gameMinute: 500,
      }),
    ];

    const hl = filterAndSortMemories(mems, core, 'highlights');
    expect(hl.map((m) => m.memoryId)).toEqual(['m-chat-high', 'm-obs']);

    const chats = filterAndSortMemories(mems, core, 'chats');
    expect(chats.map((m) => m.memoryId)).toEqual(['m-chat-low', 'm-chat-high']);

    const all = filterAndSortMemories(mems, core, 'all');
    expect(all.map((m) => m.memoryId)).toEqual(['m-chat-low', 'm-chat-high', 'm-obs']);
  });

  it('formats chat memory digests into compact zone + counterpart headlines', () => {
    const res = formatChatMemoryTitle(
      'Chatted at Town Square — Clara: "Morning!" · Darius: "Hello!" · Mateo: "Hi!"',
      'Clara',
    );
    expect(res.headline).toBe('Town Square — with Darius, Mateo');
    expect(res.snippet).toContain('Darius');

    const rowan = formatChatMemoryTitle('Spoke with Rowan at Lantern Inn: Rowan said "Hi" and Nora replied "Hey".', 'Nora');
    expect(rowan.headline).toBe('Lantern Inn — with Rowan');
  });

  it('maps credibility tiers and deduplicates gossip without active tab/loan echoes', () => {
    expect(credibilityTier(80)).toBe('Trusted Pillar');
    expect(credibilityTier(50)).toBe('Steady Neighbor');
    expect(credibilityTier(20)).toBe('Skeptical');

    const g = dedupeGossip([
      'Owe Bram 20g on trade tab (due Day 5)',
      'Rumor: Berry prices jumped',
      'Rumor: Berry prices jumped',
      'Received 8g grant.',
    ]);
    expect(g).toEqual(['Received 8g grant.', 'Rumor: Berry prices jumped']);
  });
});
