import type { RelationshipEdge } from '../types/world';

export function relationshipArchetype(affinity: number, trust: number): string | null {
  if (affinity <= -35 && trust < 40) return 'Hostile';
  if (affinity <= -10 && trust >= 50) return 'Grudging Respect';
  if (affinity <= -10 && trust < 30) return 'Untrusted Rival';
  if (affinity >= 25 && trust >= 50) return 'Trusted Friend';
  if (affinity >= 25 && trust < 50) return 'Wary Friend';
  if (trust < 25) return 'Distrusted';
  if (trust >= 60) return 'Reliable';
  return null;
}

export interface FormattedRelationship {
  otherId: string;
  myAff: number;
  theirAff: number;
  myTrust: number;
  theirTrust: number;
  myLabel: string;
  theirLabel: string;
  archetype: string | null;
  affAsymmetric: boolean;
  trustAsymmetric: boolean;
  myHidden: boolean;
  theirHidden: boolean;
  affText: string;
  trustText: string;
  severityClass: '' | 'rival' | 'hostile';
  hiddenBadge: string | null;
  hiddenTitle: string | null;
  tooltip: string;
}

function signed(n: number): string {
  return n >= 0 ? `+${n}` : `${n}`;
}

export function formatRelationshipView(
  edge: RelationshipEdge,
  selfId: string,
): FormattedRelationship {
  const isSource = edge.sourceId === selfId;
  const otherId = isSource ? edge.targetId : edge.sourceId;
  const myAff = isSource ? (edge.forwardAffinity ?? edge.affinity) : (edge.reverseAffinity ?? edge.affinity);
  const theirAff = isSource ? (edge.reverseAffinity ?? edge.affinity) : (edge.forwardAffinity ?? edge.affinity);
  const myTrust = isSource ? (edge.forwardTrust ?? edge.trust) : (edge.reverseTrust ?? edge.trust);
  const theirTrust = isSource ? (edge.reverseTrust ?? edge.trust) : (edge.forwardTrust ?? edge.trust);
  const myLabel = (isSource ? edge.forwardLabel : edge.reverseLabel) ?? edge.label;
  const theirLabel = (isSource ? edge.reverseLabel : edge.forwardLabel) ?? edge.label;
  const myHidden = Boolean(isSource ? edge.forwardGrudgeHidden : edge.reverseGrudgeHidden);
  const theirHidden = Boolean(isSource ? edge.reverseGrudgeHidden : edge.forwardGrudgeHidden);

  const archetype = relationshipArchetype(myAff, myTrust);
  const affAsymmetric = Math.abs(myAff - theirAff) >= 10;
  const trustAsymmetric = Math.abs(myTrust - theirTrust) >= 10;

  const affText = affAsymmetric
    ? `→ ${signed(myAff)} / ← ${signed(theirAff)}`
    : `aff ${signed(myAff)}`;
  const trustText = trustAsymmetric
    ? `trust → ${myTrust} / ← ${theirTrust}`
    : `trust ${myTrust}`;

  let severityClass: '' | 'rival' | 'hostile' = '';
  if (myAff <= -35 || myLabel === 'Hostile') {
    severityClass = 'hostile';
  } else if (myAff <= -10 || myLabel === 'Rival') {
    severityClass = 'rival';
  }

  let hiddenBadge: string | null = null;
  let hiddenTitle: string | null = null;
  if (myHidden && theirHidden) {
    hiddenBadge = '🤫↔';
    hiddenTitle = 'Mutual secret grudges (neither side knows yet)';
  } else if (myHidden) {
    hiddenBadge = '🤫→';
    hiddenTitle = "Secret grudge (→) — the other villager doesn't know yet";
  } else if (theirHidden) {
    hiddenBadge = '🤫←';
    hiddenTitle = "Secret grudge (←) — this villager doesn't know yet";
  }

  const tipParts: string[] = [];
  if (myLabel !== theirLabel) {
    tipParts.push(`Their view: ${theirLabel} (${signed(theirAff)}, trust ${theirTrust})`);
  }
  if (hiddenTitle) {
    tipParts.push(hiddenTitle);
  }
  if (edge.lastGossip) {
    tipParts.push(edge.lastGossip);
  }

  return {
    otherId,
    myAff,
    theirAff,
    myTrust,
    theirTrust,
    myLabel,
    theirLabel,
    archetype,
    affAsymmetric,
    trustAsymmetric,
    myHidden,
    theirHidden,
    affText,
    trustText,
    severityClass,
    hiddenBadge,
    hiddenTitle,
    tooltip: tipParts.join(' • '),
  };
}
