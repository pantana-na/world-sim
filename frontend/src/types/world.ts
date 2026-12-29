export type ZoneId =
  | 'bakery'
  | 'forge'
  | 'herbal_shop'
  | 'library'
  | 'farm'
  | 'inn'
  | 'town_square'
  | 'park'
  | 'mill'
  | 'tailor'
  | 'kiln'
  | 'dock';

export type ActivityType =
  | 'SLEEPING'
  | 'WALKING'
  | 'WORKING'
  | 'EATING'
  | 'SHOPPING'
  | 'SOCIALIZING'
  | 'REFLECTING'
  | 'IDLE';

export type CognitiveStatus = 'ONLINE' | 'DEGRADED';

export type WeatherType = 'SUNNY' | 'BREEZY' | 'RAIN' | 'THUNDERSTORM' | 'FOG';

export interface TileCoord {
  x: number;
  y: number;
}

export interface ScheduleBlock {
  startMinute: number;
  endMinute: number;
  zoneId: ZoneId;
  activity: ActivityType;
  description: string;
  isAdapted?: boolean;
  reason?: string | null;
}

export interface VillagerNeeds {
  energy: number;
  hunger: number;
  social: number;
  inspiration: number;
}

export interface WeatherState {
  condition: WeatherType;
  temperatureC: number;
  description: string;
  changedAtMinute: number;
  nextChangeMinute: number;
  frontName?: string | null;
  frontDaysRemaining?: number;
}

export interface RelationshipEdge {
  sourceId: string;
  targetId: string;
  affinity: number;
  trust: number;
  label: string;
  hostilityTier?: 'NORMAL' | 'RIVAL' | 'HOSTILE';
  forwardAffinity?: number | null;
  reverseAffinity?: number | null;
  forwardTrust?: number | null;
  reverseTrust?: number | null;
  forwardLabel?: string | null;
  reverseLabel?: string | null;
  forwardGrudgeHidden?: boolean;
  reverseGrudgeHidden?: boolean;
  interactions: number;
  lastGossip?: string | null;
}

export interface WorldEvent {
  eventId: string;
  title: string;
  description: string;
  kind: 'FESTIVAL' | 'WEATHER' | 'MERCHANT' | 'RUMOR' | 'DIRECTOR';
  zoneId: ZoneId;
  day: number;
  startMinute: number;
  endMinute: number;
  createdBy: string;
  active: boolean;
}

export interface BulletinPost {
  postId: string;
  author: string;
  title: string;
  body: string;
  zoneId: ZoneId;
  day: number;
  gameMinute: number;
  readBy: string[];
  createdAt: string;
}

export interface ChronicleEdition {
  day: number;
  headline: string;
  subheadline?: string | null;
  summary: string;
  highlights: string[];
  weatherSummary: string;
  dialogueCount?: number | null;
  style?: 'STANDARD' | 'TABLOID';
  createdAt: string;
}

export interface VillageItemSpec {
  itemId: string;
  name: string;
  icon: string;
  description: string;
  producerZone: ZoneId;
  preferredBy: string[];
}

export interface VillageQuest {
  questId: string;
  title: string;
  description: string;
  giverId: string;
  targetVillagerId: string;
  requiredItemId: string;
  rewardItemId: string;
  status: 'OPEN' | 'ACTIVE' | 'COMPLETED';
  createdDay: number;
  completedDay?: number | null;
}

export interface VillagerWant {
  wantId: string;
  tier: 'CORE' | 'EMERGENT';
  title: string;
  category: 'WEALTH' | 'CRAFT' | 'SOCIAL' | 'PEACE' | 'SUPPLY';
  targetGold?: number | null;
  targetItemId?: string | null;
  priority: number;
  satisfaction: number;
  status: 'ACTIVE' | 'SATISFIED' | 'FRUSTRATED';
  createdDay: number;
}

export interface MarketPriceEntry {
  itemId: string;
  basePrice: number;
  currentPrice: number;
  minPrice: number;
  maxPrice: number;
  villageSupply: number;
  recentDemand: number;
  unmetDemand?: number;
  caravanDemandTag?: 'BOOM' | 'GLUT' | 'NORMAL';
  trend: 'RISING' | 'FALLING' | 'STABLE';
}

export interface TradeTransaction {
  txId: string;
  day: number;
  gameMinute: number;
  buyerId: string;
  sellerId: string;
  itemId: string;
  quantity: number;
  unitPrice: number;
  totalGold: number;
  kind: 'NPC_TRADE' | 'MEAL' | 'PLAYER_BUY' | 'PLAYER_SELL' | 'WHOLESALE' | 'BARTER' | 'EXPORT' | 'IMPORT' | 'CREDIT';
  note?: string | null;
}

export interface MarketState {
  prices: Record<string, MarketPriceEntry>;
  tradeLedger: TradeTransaction[];
  totalVolumeGold: number;
  inflationIndex: number;
  treasuryGold?: number;
  totalExternalExportsGold?: number;
  totalExternalImportsGold?: number;
  totalExternalSinksGold?: number;
  totalTaxCollectedGold?: number;
  totalMoneySupplyGold?: number;
  caravanBoomItems?: string[];
  caravanGlutItems?: string[];
  activeModifiers?: string[];
}

export interface VillageConflict {
  conflictId: string;
  scope: 'MAJOR' | 'EMERGENT';
  title: string;
  description: string;
  category: 'RESOURCE' | 'ZONING' | 'PRICING' | 'RUMOR';
  sideALabel: string;
  sideBLabel: string;
  sideAIds: string[];
  sideBIds: string[];
  tension: number;
  status: 'DORMANT' | 'ACTIVE' | 'ESCALATING' | 'COMPROMISED' | 'RESOLVED';
  crisisLevel?: 'NORMAL' | 'TENSE' | 'ESCALATING' | 'OPEN_CONFLICT';
  isOpenConflict?: boolean;
  playerSide?: 'side_a' | 'side_b' | 'mediator' | null;
  winningSide?: 'side_a' | 'side_b' | 'compromise' | null;
  policyEffect?: string | null;
  policyCode?:
    | 'PRICE_CAP'
    | 'PRICE_FLOOR'
    | 'STALL_TOLL_SHARE'
    | 'SHARED_RESOURCE_QUOTA'
    | 'PEACE_ACCORD_TRUCE'
    | 'RUMOR_ACCOUNTABILITY'
    | 'COMPROMISE_MODERATE'
    | null;
  policyAffectedItems?: string[];
  policyExpiresDay?: number | null;
  activeConsequences?: string[];
  voteTallies?: Record<string, number>;
  votesByVillager?: Record<string, string>;
  createdDay: number;
  resolvedDay?: number | null;
  resolutionNote?: string | null;
}

export interface PlayerAvatarState {
  position: TileCoord;
  path: TileCoord[];
  currentZone: ZoneId;
  facing: 'up' | 'down' | 'left' | 'right';
  gold?: number;
  reputation?: number;
  inventory: Record<string, number>;
  lastBellMinute: number;
}

export interface AgentFeedbackItem {
  feedbackId: string;
  kind: 'BUG_REPORT' | 'FEATURE_SUGGESTION';
  severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  title: string;
  description: string;
  reproSteps: string[];
  expectedBehavior?: string | null;
  actualBehavior?: string | null;
  author: string;
  worldDay: number;
  gameMinute: number;
  status: 'OPEN' | 'ACKNOWLEDGED';
  createdAt: string;
}

export interface VillagerBelief {
  beliefId: string;
  claim: string;
  source: string;
  confidence: number;
  verified: boolean;
  debunked: boolean;
  day: number;
}

export interface VillagerState {
  id: string;
  name: string;
  role: string;
  personality: string;
  accentColor: string;
  homeZone: ZoneId;
  workZone: ZoneId;
  position: TileCoord;
  path: TileCoord[];
  currentZone: ZoneId;
  activity: ActivityType;
  activityLabel: string;
  mood: string;
  emotionValence?: number;
  emotionDrivers?: string[];
  activeConversationId: string | null;
  speechBubble: string | null;
  schedule: ScheduleBlock[];
  lastConversationMinute: number;
  lastActiveDay?: number;
  coreMemories?: string[];
  needs?: VillagerNeeds;
  gold?: number;
  reputation?: number;
  craftXp?: number;
  seasonCraftXp?: number;
  craftMasteryTier?: 'APPRENTICE' | 'JOURNEYMAN' | 'MASTER' | 'GRANDMASTER';
  shopCondition?: number;
  clothingWear?: number;
  inventory?: Record<string, number>;
  knownGossip?: string[];
  beliefs?: VillagerBelief[];
  coreInterests?: string[];
  wants?: VillagerWant[];
  lastHungerDetourMinute?: number;
}

export interface DialogueTurn {
  turnId: string;
  conversationId: string;
  speakerId: string;
  speakerName: string;
  listenerId: string;
  groupParticipants?: string[] | null;
  text: string;
  gameDay?: number;
  gameMinute: number;
  createdAt: string;
  degraded: boolean;
}

export interface MemoryEntry {
  memoryId: string;
  villagerId: string;
  kind: 'OBSERVATION' | 'CONVERSATION' | 'REFLECTION';
  summary: string;
  importance: number;
  gameDay: number;
  gameMinute: number;
  createdAt: string;
}

export interface CooperativeProject {
  projectId: string;
  title: string;
  description: string;
  targetPoints: number;
  progressPoints: number;
  requiredItems: string[];
  leadBuilderId: string;
  contributors: string[];
  status: 'ACTIVE' | 'COMPLETED';
  completedDay?: number | null;
  rewardBuff: string;
}

export interface AlliancePact {
  allianceId: string;
  name: string;
  memberIds: string[];
  formedDay: number;
  sharedCause: string;
  discountPct: number;
}

export interface StewardTerm {
  stewardId: string;
  stewardName: string;
  electedDay: number;
  policyCode: 'FAIR_TRADE_REBATE' | 'HARVEST_FESTIVAL_SPIRIT' | 'ARTISAN_APPRENTICE_GRANT';
  policyTitle: string;
  policyEffect: string;
  voteTallies: Record<string, number>;
  endorsedCandidateId?: string | null;
}

export interface CommunityLoan {
  loanId: string;
  lenderId: string;
  borrowerId: string;
  amountGold: number;
  interestGold?: number;
  issuedDay: number;
  repaidDay?: number | null;
  status: 'ACTIVE' | 'REPAID' | 'DEFAULTED';
}

export interface HarvestFairResult {
  day: number;
  culinaryChampionId: string;
  culinaryChampionName: string;
  artisanChampionId: string;
  artisanChampionName: string;
  summary: string;
}

export interface WorldSnapshot {
  worldId: string;
  runId?: string;
  savedSeq?: number;
  day: number;
  gameMinute: number;
  speed: 0 | 1 | 2 | 4;
  cognitiveStatus: CognitiveStatus;
  cognitiveStatusDetail: string | null;
  villagers: VillagerState[];
  recentDialogue: DialogueTurn[];
  weather?: WeatherState;
  playerAvatar?: PlayerAvatarState;
  relationships?: RelationshipEdge[];
  activeEvents?: WorldEvent[];
  bulletinBoard?: BulletinPost[];
  quests?: VillageQuest[];
  chronicle?: ChronicleEdition[];
  recentFeedback?: AgentFeedbackItem[];
  market?: MarketState;
  conflicts?: VillageConflict[];
  projects?: CooperativeProject[];
  alliances?: AlliancePact[];
  steward?: StewardTerm | null;
  communityLoans?: CommunityLoan[];
  tradeCredits?: Array<{
    creditId: string;
    sellerId: string;
    buyerId: string;
    itemId: string;
    quantity: number;
    amountGold: number;
    issuedDay: number;
    dueDay: number;
    repaidDay?: number | null;
    status: 'ACTIVE' | 'REPAID' | 'DEFAULTED';
  }>;
  harvestFair?: HarvestFairResult | null;
  artisanChampionId?: string | null;
  artisanChampionName?: string | null;
  artisanChampionDay?: number | null;
}

export interface ZoneMetadata {
  id: ZoneId;
  name: string;
  description: string;
  bounds: { x: number; y: number; width: number; height: number };
  door: TileCoord;
  focalPoint: TileCoord;
  color: string;
}

export interface VillageMapPayload {
  width: number;
  height: number;
  tileSize: number;
  layers: {
    ground: number[][];
    buildings: number[][];
    roofs: number[][];
    props: number[][];
  };
  walkable: boolean[][];
  zones: ZoneMetadata[];
}
