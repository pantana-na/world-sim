import { describe, expect, it } from 'vitest';
import type { RelationshipEdge } from '../types/world';
import { formatRelationshipView } from './relationshipFormat';

describe('formatRelationshipView', () => {
  it('renders symmetric compact view when affinity and trust are within 10', () => {
    const edge: RelationshipEdge = {
      sourceId: 'clara-baker',
      targetId: 'mei-herbalist',
      affinity: 42,
      trust: 65,
      label: 'Friend',
      interactions: 4,
    };
    const view = formatRelationshipView(edge, 'clara-baker');
    expect(view.otherId).toBe('mei-herbalist');
    expect(view.affAsymmetric).toBe(false);
    expect(view.trustAsymmetric).toBe(false);
    expect(view.affText).toBe('aff +42');
    expect(view.trustText).toBe('trust 65');
    expect(view.archetype).toBe('Trusted Friend');
    expect(view.severityClass).toBe('');
    expect(view.hiddenBadge).toBeNull();
  });

  it('renders directed affinity, directed trust, and hostile class when divergent', () => {
    const edge: RelationshipEdge = {
      sourceId: 'clara-baker',
      targetId: 'nora-innkeeper',
      affinity: -34,
      trust: 30,
      label: 'Rival',
      forwardAffinity: -25,
      reverseAffinity: -44,
      forwardTrust: 45,
      reverseTrust: 15,
      forwardLabel: 'Rival',
      reverseLabel: 'Hostile',
      interactions: 8,
      lastGossip: 'Nora posted a public embargo warning against me',
    };
    const claraView = formatRelationshipView(edge, 'clara-baker');
    expect(claraView.affText).toBe('→ -25 / ← -44');
    expect(claraView.trustText).toBe('trust → 45 / ← 15');
    expect(claraView.myLabel).toBe('Rival');
    expect(claraView.severityClass).toBe('rival');
    expect(claraView.tooltip).toContain('Their view: Hostile');

    const noraView = formatRelationshipView(edge, 'nora-innkeeper');
    expect(noraView.affText).toBe('→ -44 / ← -25');
    expect(noraView.trustText).toBe('trust → 15 / ← 45');
    expect(noraView.myLabel).toBe('Hostile');
    expect(noraView.severityClass).toBe('hostile');
  });

  it('shows directional hidden-grudge badges for secret grudges', () => {
    const base: RelationshipEdge = {
      sourceId: 'darius-carpenter',
      targetId: 'priya-potter',
      affinity: 0,
      trust: 30,
      label: 'Acquaintance',
      forwardAffinity: 15,
      reverseAffinity: -15,
      reverseGrudgeHidden: true,
      interactions: 1,
    };
    const dariusView = formatRelationshipView(base, 'darius-carpenter');
    expect(dariusView.hiddenBadge).toBe('🤫←');
    expect(dariusView.hiddenTitle).toContain("doesn't know yet");

    const priyaView = formatRelationshipView(base, 'priya-potter');
    expect(priyaView.hiddenBadge).toBe('🤫→');

    const mutualView = formatRelationshipView({ ...base, forwardGrudgeHidden: true }, 'darius-carpenter');
    expect(mutualView.hiddenBadge).toBe('🤫↔');
  });
});
