import React, { useEffect, useMemo, useReducer, useRef, useState } from 'react';
import Phaser from 'phaser';
import {
  GeminiLiveVoiceClient,
  isLiveSessionActive,
  type LiveConnectionStatus,
  type LiveOutcomeSummary,
  type LivePairUpdateSummary,
  type LiveReadyPayload,
} from './game/liveVoiceClient';
import { type AudioDebugState, type SpeechBatchItem, VillageSoundscape } from './game/soundscape';
import { VillageScene } from './game/VillageScene';
import {
  buildConversationThreads,
  canonicalGroupThreadKey,
  canonicalThreadKey,
  type ConversationSessionGroup,
  countUnreadTurns,
  filterConversationThreads,
  getReplyTargetForThread,
  groupTurnsByConversation,
  manhattanDistance,
  parseThreadIdParticipants,
  searchConversationThreads,
} from './state/conversationThreads';
import {
  credibilityTier,
  dedupeGossip,
  filterAndSortMemories,
  formatChatMemoryTitle,
  memoryKindLabel,
  type MemoryFilterMode,
} from './state/mindFormat';
import { formatRelationshipView } from './state/relationshipFormat';
import {
  formatGameClock,
  getLatestRelevantTurnId,
  initialWorldUiState,
  MAX_CHAT_LENGTH,
  resolvePauseToggleSpeed,
  validateChatDraft,
  worldReducer,
} from './state/worldReducer';
import type {
  ChronicleEdition,
  MemoryEntry,
  VillageItemSpec,
  VillageMapPayload,
  WeatherType,
  WorldSnapshot,
  ZoneId,
} from './types/world';

type SidebarTab = 'chats' | 'inspector' | 'village' | 'chronicle' | 'agent';
type VillagerSubTab = 'plan' | 'bonds' | 'mind';
type VillageSubTab = 'market' | 'conflicts' | 'quests' | 'director';

const WEATHER_ICON: Record<WeatherType, string> = {
  SUNNY: '☀️',
  BREEZY: '🍃',
  RAIN: '🌧️',
  THUNDERSTORM: '⛈️',
  FOG: '🌫️',
};

function randomKey(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

async function safeJson(res: Response): Promise<Record<string, unknown>> {
  try {
    const parsed = await res.json();
    return typeof parsed === 'object' && parsed !== null ? (parsed as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

export function App() {
  const [state, dispatch] = useReducer(worldReducer, initialWorldUiState);
  const [memories, setMemories] = useState<MemoryEntry[]>([]);
  const [itemCatalog, setItemCatalog] = useState<VillageItemSpec[]>([]);
  const [activeTab, setActiveTab] = useState<SidebarTab>('chats');
  const [villagerSubTab, setVillagerSubTab] = useState<VillagerSubTab>('plan');
  const [villageSubTab, setVillageSubTab] = useState<VillageSubTab>('market');
  const [showAllMemories, setShowAllMemories] = useState<boolean>(false);
  const [memoryFilter, setMemoryFilter] = useState<MemoryFilterMode>('highlights');
  const [expandedChatMemIds, setExpandedChatMemIds] = useState<Record<string, boolean>>({});
  const [showAllBeliefs, setShowAllBeliefs] = useState<boolean>(false);
  const [showGossip, setShowGossip] = useState<boolean>(false);
  const [focusedThreadId, setFocusedThreadId] = useState<string | null>(null);
  const [participantFilter, setParticipantFilter] = useState<string>('all');
  const [chatSearchQuery, setChatSearchQuery] = useState<string>('');
  const [memoryPeekOpen, setMemoryPeekOpen] = useState<boolean>(false);
  const [autoWalkOnChat, setAutoWalkOnChat] = useState<boolean>(true);
  const [lastSeenTurnId, setLastSeenTurnId] = useState<string | null>(null);
  const [threadReplyTargetId, setThreadReplyTargetId] = useState<string | null>(null);

  const [chatDrafts, setChatDrafts] = useState<Record<string, string>>({});
  const [chatSending, setChatSending] = useState(false);
  const [chatFeedbackById, setChatFeedbackById] = useState<
    Record<string, { text: string; tone: 'error' | 'info' } | null>
  >({});
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);
  const [audioOn, setAudioOn] = useState(false);
  const [audioMixerOpen, setAudioMixerOpen] = useState(false);
  const [audioState, setAudioState] = useState<AudioDebugState | null>(null);
  const [followMode, setFollowMode] = useState<'none' | 'selected' | 'player' | 'conversation'>('none');
  const [actionToast, setActionToast] = useState<string | null>(null);

  // v2.0–v2.2 interactive forms
  const [selectedGiftItem, setSelectedGiftItem] = useState<string>('wild_berries');
  const [tradeVillagerId, setTradeVillagerId] = useState<string>('clara-baker');
  const [tradeItemId, setTradeItemId] = useState<string>('rosemary_sourdough');
  const [mediationNotes, setMediationNotes] = useState<Record<string, string>>({});
  const [bulletinTitle, setBulletinTitle] = useState('');
  const [bulletinBody, setBulletinBody] = useState('');
  const [eventTitle, setEventTitle] = useState('');
  const [eventDesc, setEventDesc] = useState('');
  const [eventZone, setEventZone] = useState<ZoneId>('town_square');
  const [scheduleEventForMorning, setScheduleEventForMorning] = useState(false);
  const [fbKind, setFbKind] = useState<'BUG_REPORT' | 'FEATURE_SUGGESTION'>('FEATURE_SUGGESTION');
  const [fbSeverity, setFbSeverity] = useState<'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'>('MEDIUM');
  const [fbTitle, setFbTitle] = useState('');
  const [fbDesc, setFbDesc] = useState('');

  // v2.25 Vertex AI Gemini Live voice/text conversation state (1:1 & Option G1 group)
  const [liveStatus, setLiveStatus] = useState<LiveConnectionStatus>('idle');
  const [liveInfo, setLiveInfo] = useState<LiveReadyPayload | null>(null);
  const [liveMicOn, setLiveMicOn] = useState(false);
  const [livePauseWorld, setLivePauseWorld] = useState<boolean>(() => {
    try {
      return typeof window !== 'undefined' && window.localStorage?.getItem('willowbrook_live_pause_v1') === '1';
    } catch {
      return false;
    }
  });
  const [liveSpeakingId, setLiveSpeakingId] = useState<string | null>(null);
  const [livePreferredTargetId, setLivePreferredTargetId] = useState<string | null>(null);
  const [liveActiveTargetId, setLiveActiveTargetId] = useState<string | null>(null);
  const [liveDraft, setLiveDraft] = useState('');
  const [liveLines, setLiveLines] = useState<
    Array<{ id: string; role: 'user' | 'model'; speakerId: string; speakerName: string; text: string; final: boolean }>
  >([]);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [liveOutcomes, setLiveOutcomes] = useState<LiveOutcomeSummary[]>([]);
  const [livePairUpdates, setLivePairUpdates] = useState<LivePairUpdateSummary[]>([]);
  const [groupPickerOpen, setGroupPickerOpen] = useState(false);
  const [groupSelectedIds, setGroupSelectedIds] = useState<string[]>([]);

  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<VillageScene | null>(null);
  const soundRef = useRef<VillageSoundscape | null>(null);
  const liveClientRef = useRef<GeminiLiveVoiceClient | null>(null);
  const prevResetGenRef = useRef<number>(0);
  const livePendingTextRef = useRef<string | null>(null);
  const livePrevSpeedRef = useRef<0 | 1 | 2 | 4 | null>(null);
  const livePauseRequestedSpeedRef = useRef<0 | 1 | 2 | 4 | null>(null);
  const speedChainRef = useRef<Promise<void>>(Promise.resolve());
  const speedReqSeqRef = useRef<number>(0);
  const threadBottomRef = useRef<HTMLDivElement | null>(null);
  const lastNonZeroSpeedRef = useRef<1 | 2 | 4>(1);

  if (!soundRef.current) {
    soundRef.current = new VillageSoundscape();
  }

  useEffect(() => {
    soundRef.current?.bindStateListener((st) => {
      setAudioState(st);
      setAudioOn(st.audioEnabled);
      liveClientRef.current?.setVolume(st.voiceEnabled ? st.voiceVolume : 0);
    });
    return () => {
      liveClientRef.current?.disconnect();
      liveClientRef.current = null;
    };
  }, []);

  const currentSpeed = state.snapshot?.speed ?? 1;
  useEffect(() => {
    if (currentSpeed === 1 || currentSpeed === 2 || currentSpeed === 4) {
      lastNonZeroSpeedRef.current = currentSpeed;
    }
  }, [currentSpeed]);

  async function moveAvatar(payload: {
    x?: number;
    y?: number;
    zoneId?: ZoneId;
    direction?: 'up' | 'down' | 'left' | 'right';
  }): Promise<void> {
    try {
      const res = await fetch('/api/v1/player/move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await safeJson(res);
        setActionToast(String(err.detail ?? 'Cannot walk there'));
      }
    } catch {
      // Ignore transient network hiccups during rapid key presses
    }
  }

  useEffect(() => {
    const host = canvasHostRef.current;
    if (!host) return;
    const scene = new VillageScene();
    scene.bindCallbacks(
      (vid) => {
        dispatch({ type: 'SELECT_VILLAGER', villagerId: vid });
      },
      (tx, ty) => void moveAvatar({ x: tx, y: ty }),
    );
    sceneRef.current = scene;

    const game = new Phaser.Game({
      type: Phaser.AUTO,
      parent: host,
      width: Math.max(320, host.clientWidth || 1024),
      height: Math.max(240, host.clientHeight || 768),
      backgroundColor: '#020617',
      pixelArt: false,
      antialias: true,
      roundPixels: false,
      scale: {
        mode: Phaser.Scale.RESIZE,
        autoCenter: Phaser.Scale.CENTER_BOTH,
      },
      scene: [scene],
    });

    const observer = new ResizeObserver(() => {
      if (host.clientWidth > 0 && host.clientHeight > 0) {
        game.scale.resize(host.clientWidth, host.clientHeight);
      }
    });
    observer.observe(host);

    return () => {
      observer.disconnect();
      game.destroy(true);
      sceneRef.current = null;
    };
  }, []);

  // Keyboard WASD / Arrow keys for playable visitor avatar
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;
      const keyMap: Record<string, 'up' | 'down' | 'left' | 'right'> = {
        ArrowUp: 'up',
        w: 'up',
        W: 'up',
        ArrowDown: 'down',
        s: 'down',
        S: 'down',
        ArrowLeft: 'left',
        a: 'left',
        A: 'left',
        ArrowRight: 'right',
        d: 'right',
        D: 'right',
      };
      const dir = keyMap[e.key];
      if (dir) {
        e.preventDefault();
        void moveAvatar({ direction: dir });
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let retryTimer: number | null = null;
    let retryAttempt = 0;

    async function loadMapAndState(): Promise<void> {
      try {
        const [mapRes, stateRes, itemsRes] = await Promise.all([
          fetch('/api/v1/world/map'),
          fetch('/api/v1/world/state'),
          fetch('/api/v1/world/items'),
        ]);
        if (mapRes.status === 401 || mapRes.status === 403 || stateRes.status === 401 || stateRes.status === 403) {
          if (!closed) {
            dispatch({
              type: 'AUTH_ERROR',
              message: 'Authentication required — please refresh or sign in via Google IAP.',
            });
          }
          return;
        }
        if (!mapRes.ok || !stateRes.ok) {
          throw new Error(`HTTP ${mapRes.status}/${stateRes.status}`);
        }
        const map: VillageMapPayload = await mapRes.json();
        const snap: WorldSnapshot = await stateRes.json();
        if (itemsRes.ok) {
          const itemData = await itemsRes.json();
          if (!closed && Array.isArray(itemData.items)) {
            setItemCatalog(itemData.items);
          }
        }
        if (!closed) {
          dispatch({ type: 'MAP_LOADED', map });
          dispatch({ type: 'SNAPSHOT_RECEIVED', snapshot: snap });
        }
      } catch (err) {
        if (!closed) {
          dispatch({ type: 'ERROR', message: `Failed to initialize Willowbrook: ${String(err)}` });
        }
      }
    }

    function connectWs(): void {
      if (closed) return;
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
      ws = new WebSocket(`${proto}://${window.location.host}/ws/world`);

      ws.onopen = () => {
        retryAttempt = 0;
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === 'world_snapshot' && msg.snapshot) {
            dispatch({ type: 'SNAPSHOT_RECEIVED', snapshot: msg.snapshot });
          } else if (msg.type === 'world_tick' && msg.snapshot) {
            dispatch({ type: 'TICK_RECEIVED', snapshot: msg.snapshot });
          } else if (msg.type === 'dialogue_turn') {
            soundRef.current?.playChime();
            if (msg.snapshot) {
              dispatch({ type: 'TICK_RECEIVED', snapshot: msg.snapshot });
            }
            if (Array.isArray(msg.turns)) {
              dispatch({
                type: 'DIALOGUE_APPENDED',
                turns: msg.turns,
                runId: typeof msg.snapshot?.runId === 'string' ? msg.snapshot.runId : undefined,
              });
            }
          }
        } catch {
          // Ignore malformed keepalive frames safely
        }
      };

      ws.onclose = (ev) => {
        if (closed) return;
        if (ev.code === 1008) {
          dispatch({
            type: 'AUTH_ERROR',
            message: 'WebSocket session unauthorized — please sign in via Google IAP and reload.',
          });
          return;
        }
        dispatch({ type: 'CONNECTION_LOST' });
        retryAttempt += 1;
        const delayMs = Math.min(15000, 1000 * 2 ** Math.min(retryAttempt, 4));
        retryTimer = window.setTimeout(connectWs, delayMs);
      };
    }

    void loadMapAndState();
    connectWs();

    return () => {
      closed = true;
      if (retryTimer !== null) window.clearTimeout(retryTimer);
      if (ws) ws.close();
    };
  }, []);

  const villagers = state.snapshot?.villagers ?? [];
  const villagerNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const v of villagers) map.set(v.id, v.name);
    map.set('player', 'Rowan');
    return map;
  }, [villagers]);

  const allThreads = useMemo(
    () => buildConversationThreads(state.transcript, villagers),
    [state.transcript, villagers],
  );
  const filteredThreads = useMemo(() => {
    const byPerson = filterConversationThreads(allThreads, participantFilter);
    return searchConversationThreads(byPerson, chatSearchQuery, villagerNameById);
  }, [allThreads, participantFilter, chatSearchQuery, villagerNameById]);
  const focusedThread = useMemo(
    () => (focusedThreadId ? (allThreads.find((t) => t.threadId === focusedThreadId) ?? null) : null),
    [allThreads, focusedThreadId],
  );

  // Track unread dialogue turns while user is viewing another tab
  useEffect(() => {
    if (activeTab === 'chats' && state.transcript.length > 0) {
      setLastSeenTurnId(state.transcript[state.transcript.length - 1].turnId);
    }
  }, [activeTab, state.transcript]);

  const unreadChatCount = useMemo(
    () => (activeTab === 'chats' ? 0 : countUnreadTurns(state.transcript, lastSeenTurnId)),
    [activeTab, state.transcript, lastSeenTurnId],
  );

  // Support focusing a fresh 1:1 or group conversation even before the first message is sent
  const focusedParticipants = useMemo(() => {
    if (focusedThread) return focusedThread.participantIds;
    if (focusedThreadId && (focusedThreadId.startsWith('player::') || focusedThreadId.startsWith('group::'))) {
      const parsed = parseThreadIdParticipants(focusedThreadId);
      return parsed.length >= 2 ? parsed : null;
    }
    return null;
  }, [focusedThread, focusedThreadId]);

  useEffect(() => {
    if (state.map && sceneRef.current) {
      sceneRef.current.setMap(state.map);
    }
  }, [state.map]);

  useEffect(() => {
    if (state.snapshot && sceneRef.current) {
      sceneRef.current.applySnapshot(state.snapshot);
    }
    if (state.snapshot?.weather) {
      const hasActiveFestival = (state.snapshot.activeEvents ?? []).some(
        (e) => e.active && (e.kind === 'FESTIVAL' || e.kind === 'MERCHANT'),
      );
      soundRef.current?.updateWorldAudio({
        zone: state.snapshot.playerAvatar?.currentZone ?? 'town_square',
        weather: state.snapshot.weather.condition,
        hasActiveFestival,
      });
    }
  }, [state.snapshot]);

  useEffect(() => {
    if (sceneRef.current) {
      sceneRef.current.setSelectedVillager(state.selectedVillagerId);
      sceneRef.current.setFocusedConversation(focusedParticipants ? [...focusedParticipants] : []);
      if (followMode === 'conversation' && focusedParticipants) {
        sceneRef.current.setFollowTarget('conversation');
      } else if (followMode === 'selected') {
        sceneRef.current.setFollowTarget(state.selectedVillagerId);
      } else if (followMode === 'player') {
        sceneRef.current.setFollowTarget('player');
      } else {
        sceneRef.current.setFollowTarget(null);
      }
    }
  }, [state.selectedVillagerId, focusedParticipants, followMode]);

  // Auto-scroll focused conversation to newest message
  useEffect(() => {
    if (activeTab === 'chats' && focusedThreadId && threadBottomRef.current) {
      threadBottomRef.current.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [activeTab, focusedThreadId, focusedThread?.turnCount]);

  const latestRelevantTurnId = useMemo(
    () => getLatestRelevantTurnId(state.transcript, state.selectedVillagerId),
    [state.transcript, state.selectedVillagerId],
  );

  useEffect(() => {
    const vid = state.selectedVillagerId;
    if (!vid) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      fetch(`/api/v1/villagers/${vid}/memories?limit=25`, { signal: controller.signal })
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
          if (!controller.signal.aborted && data && Array.isArray(data.memories)) {
            setMemories(data.memories);
          }
        })
        .catch(() => {});
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [state.selectedVillagerId, latestRelevantTurnId, state.snapshot?.day, state.resetGeneration]);

  // v2.26 BUG-V225-07: Clear transient conversation/live UI whenever a new run snapshot replaces the world
  // (including resets triggered from another browser tab or the agent API).
  useEffect(() => {
    const prev = prevResetGenRef.current;
    prevResetGenRef.current = state.resetGeneration;
    if (prev > 0 && state.resetGeneration > prev) {
      setFocusedThreadId(null);
      setLastSeenTurnId(null);
      setThreadReplyTargetId(null);
      setChatSearchQuery('');
      setParticipantFilter('all');
      setChatFeedbackById({});
      setLiveLines([]);
      setLiveOutcomes([]);
      setLivePairUpdates([]);
      setLiveError(null);
      setLiveDraft('');
      setGroupPickerOpen(false);
      setGroupSelectedIds([]);
      soundRef.current?.stopAllSpeech();
    }
  }, [state.resetGeneration]);

  const selectedVillager = villagers.find((v) => v.id === state.selectedVillagerId) ?? null;

  const zoneNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const z of state.map?.zones ?? []) map.set(z.id, z.name);
    return map;
  }, [state.map]);

  const villagerById = useMemo(() => {
    const map = new Map<string, (typeof villagers)[number]>();
    for (const v of villagers) map.set(v.id, v);
    return map;
  }, [villagers]);

  const itemNameById = useMemo(() => {
    const map = new Map<string, VillageItemSpec>();
    for (const item of itemCatalog) map.set(item.itemId, item);
    return map;
  }, [itemCatalog]);

  const selectedRelationships = useMemo(() => {
    if (!selectedVillager || !state.snapshot?.relationships) return [];
    const directedAff = (r: NonNullable<WorldSnapshot['relationships']>[number]) =>
      r.sourceId === selectedVillager.id ? (r.forwardAffinity ?? r.affinity) : (r.reverseAffinity ?? r.affinity);
    return state.snapshot.relationships
      .filter((r) => r.sourceId === selectedVillager.id || r.targetId === selectedVillager.id)
      .sort((a, b) => directedAff(b) - directedAff(a));
  }, [selectedVillager, state.snapshot]);

  function formatParticipantNames(ids: string[]): string {
    const names = ids.map((id) => villagerNameById.get(id) ?? id);
    if (names.length <= 2) return names.join(' ↔ ');
    return names.join(' · ');
  }

  function focusThread(threadId: string): void {
    setFocusedThreadId(threadId);
    setActiveTab('chats');
    setFollowMode('conversation');
    const thread = allThreads.find((t) => t.threadId === threadId) ?? null;
    const defaultTarget =
      threadId.startsWith('player::')
        ? threadId.slice('player::'.length)
        : getReplyTargetForThread(thread, state.selectedVillagerId);
    if (defaultTarget && defaultTarget !== 'player') {
      setThreadReplyTargetId(defaultTarget);
      dispatch({ type: 'SELECT_VILLAGER', villagerId: defaultTarget });
    }
  }

  function startDirectChatWith(villagerId: string): void {
    const [tid] = canonicalThreadKey('player', villagerId);
    dispatch({ type: 'SELECT_VILLAGER', villagerId });
    setThreadReplyTargetId(villagerId);
    setFocusedThreadId(tid);
    setActiveTab('chats');
    setFollowMode('conversation');
  }

  useEffect(() => {
    try {
      if (typeof window !== 'undefined' && window.localStorage) {
        window.localStorage.setItem('willowbrook_live_pause_v1', livePauseWorld ? '1' : '0');
      }
    } catch {
      // Ignore storage quota errors
    }
  }, [livePauseWorld]);

  const shouldPauseForLive = isLiveSessionActive(liveStatus) && livePauseWorld;
  useEffect(() => {
    if (shouldPauseForLive) {
      if (currentSpeed !== 0) {
        if (livePrevSpeedRef.current === null) {
          livePrevSpeedRef.current = currentSpeed;
        }
        if (livePauseRequestedSpeedRef.current !== 0) {
          livePauseRequestedSpeedRef.current = 0;
          void setSpeed(0).finally(() => {
            if (livePauseRequestedSpeedRef.current === 0) {
              livePauseRequestedSpeedRef.current = null;
            }
          });
        }
      }
    } else if (livePrevSpeedRef.current !== null) {
      const prev = livePrevSpeedRef.current;
      livePrevSpeedRef.current = null;
      if (prev !== 0) {
        livePauseRequestedSpeedRef.current = prev;
        void setSpeed(prev).finally(() => {
          if (livePauseRequestedSpeedRef.current === prev) {
            livePauseRequestedSpeedRef.current = null;
          }
        });
      }
    }
  }, [shouldPauseForLive, currentSpeed]);

  function startLiveConversation(rawNpcIds: string[], initialText?: string): void {
    const npcIds = Array.from(new Set(rawNpcIds.filter((id) => id && id !== 'player'))).slice(0, 3);
    if (npcIds.length === 0) return;

    // Detach any previous live session BEFORE disconnecting so its stale `onclose`/`closed` callbacks
    // cannot overwrite the new session's status or prematurely unpause the simulation clock.
    const prevClient = liveClientRef.current;
    liveClientRef.current = null;
    prevClient?.disconnect();

    soundRef.current?.stopAllSpeech();
    setGroupPickerOpen(false);
    setLiveError(null);
    setLiveOutcomes([]);
    setLivePairUpdates([]);
    setLiveLines([]);
    setLiveMicOn(false);
    setLiveSpeakingId(null);
    setLivePreferredTargetId(null);
    setLiveActiveTargetId(npcIds[0]);
    setLiveInfo(null);
    livePendingTextRef.current = initialText?.trim() || null;

    const [tid] =
      npcIds.length === 1
        ? canonicalThreadKey('player', npcIds[0])
        : canonicalGroupThreadKey(['player', ...npcIds]);
    setFocusedThreadId(tid);
    setThreadReplyTargetId(npcIds[0]);
    dispatch({ type: 'SELECT_VILLAGER', villagerId: npcIds[0] });
    setActiveTab('chats');
    setFollowMode('conversation');

    // Optionally walk Rowan over to the first participant
    const firstV = villagerById.get(npcIds[0]);
    const avatarPos = state.snapshot?.playerAvatar?.position;
    if (autoWalkOnChat && firstV && avatarPos && manhattanDistance(avatarPos, firstV.position) > 3) {
      void moveAvatar({ zoneId: firstV.currentZone });
    }

    // If a previous live call's async speed restore is still in flight while reopening with pause checked,
    // preserve that target speed and immediately supersede it with `setSpeed(0)`.
    if (livePauseWorld) {
      if (
        livePrevSpeedRef.current === null &&
        currentSpeed === 0 &&
        livePauseRequestedSpeedRef.current !== null &&
        livePauseRequestedSpeedRef.current !== 0
      ) {
        livePrevSpeedRef.current = livePauseRequestedSpeedRef.current;
        livePauseRequestedSpeedRef.current = 0;
        void setSpeed(0).finally(() => {
          if (livePauseRequestedSpeedRef.current === 0) {
            livePauseRequestedSpeedRef.current = null;
          }
        });
      }
    } else {
      livePrevSpeedRef.current = null;
    }

    const client = new GeminiLiveVoiceClient({
      onStatus: (st) => {
        if (liveClientRef.current !== client) return;
        setLiveStatus(st);
        if (st === 'closed' || st === 'error') {
          setLiveMicOn(false);
          soundRef.current?.setExternalSpeechActive(false);
        }
      },
      onReady: (info) => {
        if (liveClientRef.current !== client) return;
        setLiveInfo(info);
        setLiveActiveTargetId(info.activeTargetId);
        const queued = livePendingTextRef.current;
        livePendingTextRef.current = null;
        if (queued) {
          client.sendText(queued);
        }
      },
      onTranscript: (ev) => {
        if (liveClientRef.current !== client) return;
        setLiveLines((prev) => {
          if (ev.final) {
            const withoutInterim = prev.filter((l) => !(l.speakerId === ev.speakerId && !l.final));
            return [
              ...withoutInterim,
              {
                id: randomKey('lt'),
                role: ev.role,
                speakerId: ev.speakerId,
                speakerName: ev.speakerName,
                text: ev.text,
                final: true,
              },
            ].slice(-60);
          }
          const idx = prev.findIndex((l) => l.speakerId === ev.speakerId && !l.final);
          if (idx >= 0) {
            const updated = [...prev];
            updated[idx] = { ...updated[idx], text: `${updated[idx].text} ${ev.text}`.trim() };
            return updated;
          }
          return [
            ...prev,
            {
              id: randomKey('lt'),
              role: ev.role,
              speakerId: ev.speakerId,
              speakerName: ev.speakerName,
              text: ev.text,
              final: false,
            },
          ].slice(-60);
        });
      },
      onSpeakerChange: (sid) => {
        if (liveClientRef.current !== client) return;
        setLiveSpeakingId(sid);
      },
      onTargetUpdated: (pref, active) => {
        if (liveClientRef.current !== client) return;
        if (pref !== undefined) setLivePreferredTargetId(pref);
        if (active) setLiveActiveTargetId(active);
      },
      onAudioPlaybackChange: (playing) => {
        if (liveClientRef.current !== client) return;
        soundRef.current?.setExternalSpeechActive(playing);
      },
      onError: (_code, detail) => {
        if (liveClientRef.current !== client) return;
        setLiveError(detail);
      },
      onSessionEnded: (payload) => {
        if (liveClientRef.current !== client) return;
        setLiveOutcomes(payload.outcomes ?? []);
        setLivePairUpdates(payload.pairUpdates ?? []);
        if (payload.snapshot && typeof payload.snapshot === 'object') {
          dispatch({ type: 'TICK_RECEIVED', snapshot: payload.snapshot as WorldSnapshot });
        }
        setLiveInfo(null);
        setLiveSpeakingId(null);
        setLiveMicOn(false);
        setLiveStatus('idle');
        if ((payload.outcomes ?? []).length > 0) {
          setActionToast(`Live conversation saved (${payload.turnCount} turn${payload.turnCount === 1 ? '' : 's'}).`);
        }
      },
    });
    const st = soundRef.current?.getAudioState();
    client.setVolume(st && !st.voiceEnabled ? 0 : (st?.voiceVolume ?? 0.9));
    liveClientRef.current = client;
    client.connect(npcIds);
  }

  async function toggleLiveMic(): Promise<void> {
    const client = liveClientRef.current;
    if (!client || liveStatus !== 'ready') return;
    if (liveMicOn) {
      client.stopMic(true);
      setLiveMicOn(false);
    } else {
      const ok = await client.startMic();
      setLiveMicOn(ok);
    }
  }

  function sendLiveText(e?: React.FormEvent): void {
    e?.preventDefault();
    const client = liveClientRef.current;
    const cleaned = liveDraft.trim();
    if (!client || !cleaned || liveStatus !== 'ready') return;
    setLiveError(null);
    if (client.sendText(cleaned)) {
      setLiveDraft('');
    }
  }

  function endLiveConversation(): void {
    const client = liveClientRef.current;
    if (!client) {
      setLiveStatus('idle');
      return;
    }
    setLiveMicOn(false);
    client.endSession();
  }

  function playConversationSession(group: ConversationSessionGroup): void {
    const groupKey = `conv:${group.conversationId}`;
    if (audioState?.activeSpeechGroupKey === groupKey) {
      soundRef.current?.stopAllSpeech();
      return;
    }
    const items: SpeechBatchItem[] = group.turns.map((t) => ({
      speakerId: t.speakerId,
      text: t.text,
      mood: villagerById.get(t.speakerId)?.mood,
      itemKey: t.turnId,
    }));
    soundRef.current?.enqueueBatch(items, { groupKey, concurrency: 4, maxRetries: 2 });
  }

  function playChronicleEdition(ed: ChronicleEdition): void {
    const groupKey = `chronicle:${ed.day}`;
    if (audioState?.activeSpeechGroupKey === groupKey) {
      soundRef.current?.stopAllSpeech();
      return;
    }
    const items: SpeechBatchItem[] = [
      { speakerId: 'chronicle', text: ed.headline, itemKey: `ch-${ed.day}-h` },
    ];
    if (ed.subheadline) {
      items.push({ speakerId: 'chronicle', text: ed.subheadline, itemKey: `ch-${ed.day}-sub` });
    }
    items.push({ speakerId: 'chronicle', text: ed.summary, itemKey: `ch-${ed.day}-s` });
    ed.highlights.forEach((h, i) => {
      items.push({ speakerId: 'chronicle', text: h, itemKey: `ch-${ed.day}-b-${i}` });
    });
    soundRef.current?.enqueueBatch(items, { groupKey, concurrency: 4, maxRetries: 2 });
  }

  const activeGatherings = useMemo(() => {
    const evts = (state.snapshot?.activeEvents ?? []).filter((e) => e.active);
    return evts
      .map((evt) => {
        const present = villagers
          .filter((v) => v.currentZone === evt.zoneId && v.activity !== 'SLEEPING')
          .slice(0, 3);
        return { event: evt, present };
      })
      .filter((g) => g.present.length >= 2);
  }, [state.snapshot?.activeEvents, villagers]);

  function exitConversationFocus(): void {
    setFocusedThreadId(null);
    if (followMode === 'conversation') {
      setFollowMode('none');
    }
  }

  const effectiveReplyVillagerId =
    activeTab === 'chats' && focusedParticipants
      ? focusedParticipants[0] === 'player'
        ? focusedParticipants[1]
        : focusedParticipants[1] === 'player'
          ? focusedParticipants[0]
          : threadReplyTargetId && focusedParticipants.includes(threadReplyTargetId)
            ? threadReplyTargetId
            : focusedParticipants[0]
      : (selectedVillager?.id ?? null);

  const effectiveReplyVillager = effectiveReplyVillagerId
    ? (villagerById.get(effectiveReplyVillagerId) ?? null)
    : null;

  const activeDraft = effectiveReplyVillager ? (chatDrafts[effectiveReplyVillager.id] ?? '') : '';
  const activeFeedback = effectiveReplyVillager ? (chatFeedbackById[effectiveReplyVillager.id] ?? null) : null;

  function setVillagerFeedback(
    villagerId: string,
    msg: string | null,
    tone: 'error' | 'info' = 'error',
  ): void {
    setChatFeedbackById((prev) => ({
      ...prev,
      [villagerId]: msg ? { text: msg, tone } : null,
    }));
  }

  function setSpeed(speed: 0 | 1 | 2 | 4): Promise<void> {
    const seq = ++speedReqSeqRef.current;
    const run = async (): Promise<void> => {
      if (seq !== speedReqSeqRef.current) return;
      try {
        const res = await fetch('/api/v1/world/control', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Idempotency-Key': randomKey('speed'),
          },
          body: JSON.stringify({ speed }),
        });
        if (res.ok) {
          const snap = (await res.json()) as WorldSnapshot;
          if (seq === speedReqSeqRef.current) {
            dispatch({ type: 'TICK_RECEIVED', snapshot: snap });
          }
        }
      } catch (err) {
        setActionToast(`Network error changing speed: ${String(err)}`);
      }
    };
    speedChainRef.current = speedChainRef.current.then(run, run);
    return speedChainRef.current;
  }

  function handleManualSpeedClick(speed: 0 | 1 | 2 | 4): void {
    if (speed !== 0 && isLiveSessionActive(liveStatus) && livePauseWorld) {
      setLivePauseWorld(false);
      livePrevSpeedRef.current = null;
    }
    void setSpeed(speed);
  }

  function clearConversationUiForReset(): void {
    const prevClient = liveClientRef.current;
    liveClientRef.current = null;
    prevClient?.disconnect();
    soundRef.current?.stopAllSpeech();
    soundRef.current?.setExternalSpeechActive(false);
    livePrevSpeedRef.current = null;
    livePendingTextRef.current = null;
    setLiveStatus('idle');
    setLiveInfo(null);
    setLiveMicOn(false);
    setLiveSpeakingId(null);
    setLivePreferredTargetId(null);
    setLiveActiveTargetId(null);
    setLiveDraft('');
    setLiveLines([]);
    setLiveError(null);
    setLiveOutcomes([]);
    setLivePairUpdates([]);
    setGroupPickerOpen(false);
    setGroupSelectedIds([]);
    setMemories([]);
    setChatDrafts({});
    setChatFeedbackById({});
    setFocusedThreadId(null);
    setLastSeenTurnId(null);
    setThreadReplyTargetId(null);
    setChatSearchQuery('');
    setParticipantFilter('all');
  }

  async function confirmReset(): Promise<void> {
    setConfirmResetOpen(false);
    clearConversationUiForReset();
    try {
      const res = await fetch('/api/v1/world/reset', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Idempotency-Key': randomKey('reset'),
        },
        body: JSON.stringify({ confirm: true }),
      });
      if (res.ok) {
        const snap = (await res.json()) as WorldSnapshot;
        dispatch({ type: 'SNAPSHOT_RECEIVED', snapshot: snap });
        clearConversationUiForReset();
        setActionToast(
          snap.speed === 0
            ? 'Willowbrook reset to Day 1 (06:00) — paused. Press Play to begin.'
            : 'Willowbrook reset to Day 1 (06:00)',
        );
      }
    } catch (err) {
      setActionToast(`Reset failed: ${String(err)}`);
    }
  }

  async function sendChat(e: React.FormEvent, targetVillagerId?: string): Promise<void> {
    e.preventDefault();
    const vid = targetVillagerId ?? effectiveReplyVillager?.id;
    if (!vid || chatSending) return;
    const draft = chatDrafts[vid] ?? '';
    const validation = validateChatDraft(draft);
    if (!validation.valid) {
      setVillagerFeedback(vid, validation.error);
      return;
    }

    // v2.25: Route Rowan's player-to-NPC conversations through Vertex AI Gemini Live (unlimited, voice + text).
    if (focusedParticipants && focusedParticipants.includes('player')) {
      const targetIds = focusedParticipants.filter((id) => id !== 'player').slice(0, 3);
      setChatDrafts((prev) => ({ ...prev, [vid]: '' }));
      setVillagerFeedback(vid, null);
      startLiveConversation(targetIds.length > 0 ? targetIds : [vid], validation.cleaned);
      return;
    }

    setChatSending(true);
    setVillagerFeedback(vid, null);
    // Physical avatar presence: optionally auto-walk ⭐ You toward the villager when chatting
    const targetV = villagerById.get(vid);
    const avatarPos = state.snapshot?.playerAvatar?.position;
    if (autoWalkOnChat && targetV && avatarPos && manhattanDistance(avatarPos, targetV.position) > 3) {
      void moveAvatar({ zoneId: targetV.currentZone });
    }
    // v2.24: Start synthesizing & speaking Rowan's own line immediately on Send (in parallel with `/chat` LLM call).
    // `/api/v1/tts/speak` runs the same SAIF/DLP guard; cancel if `/chat` rejects (401/403/429/503/network error).
    const rowanSpeechId = soundRef.current?.isVoiceEnabled()
      ? soundRef.current.enqueueSpeech('player', validation.cleaned, 'warm')
      : null;
    try {
      const res = await fetch(`/api/v1/villagers/${vid}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Idempotency-Key': randomKey('chat'),
        },
        body: JSON.stringify({ message: validation.cleaned }),
      });
      const body = await safeJson(res);
      if (res.ok && body.turn && body.reply) {
        setChatDrafts((prev) => ({ ...prev, [vid]: '' }));
        soundRef.current?.playChime();
        if (body.scheduleAdapted && typeof body.adaptationSummary === 'string') {
          setVillagerFeedback(vid, `Plan adapted — ${body.adaptationSummary}`, 'info');
        }
        dispatch({
          type: 'DIALOGUE_APPENDED',
          turns: [body.turn as never, body.reply as never],
        });
        // v2.6/v2.24: Rowan's TTS already started on Send; immediately prefetch & queue the villager's reply
        // so it downloads while Rowan is still speaking (or plays right away if Rowan already finished).
        if (soundRef.current?.isVoiceEnabled()) {
          const replyText = String((body.reply as { text?: string })?.text ?? '');
          const replyMood = targetV?.mood;
          if (rowanSpeechId === null) {
            const playerText = String((body.turn as { text?: string })?.text ?? validation.cleaned);
            soundRef.current.enqueueSpeech('player', playerText, 'warm');
          }
          if (replyText) {
            soundRef.current.enqueueSpeech(vid, replyText, replyMood);
          }
        }
        // Focus the You <-> Villager thread when chatting so the user immediately sees the conversation
        const [directTid] = canonicalThreadKey('player', vid);
        if (activeTab === 'chats' && focusedThreadId !== directTid) {
          setFocusedThreadId(directTid);
        }
      } else if (res.status === 401) {
        soundRef.current?.cancelSpeech(rowanSpeechId);
        dispatch({ type: 'AUTH_ERROR', message: 'Session expired — please refresh your IAP sign-in.' });
      } else if (res.status === 403) {
        soundRef.current?.cancelSpeech(rowanSpeechId);
        setVillagerFeedback(vid, `Blocked by SAIF Model Armor: ${String(body.detail ?? 'Policy violation')}`);
      } else if (res.status === 429) {
        soundRef.current?.cancelSpeech(rowanSpeechId);
        setVillagerFeedback(vid, 'Rate limit reached (max 10 messages/min). Please wait a moment.');
      } else if (res.status === 503) {
        soundRef.current?.cancelSpeech(rowanSpeechId);
        setVillagerFeedback(
          vid,
          String(body.detail ?? 'AI cognition temporarily degraded — villager daily routines remain active.'),
        );
      } else {
        soundRef.current?.cancelSpeech(rowanSpeechId);
        setVillagerFeedback(vid, String(body.detail ?? `Error HTTP ${res.status}`));
      }
    } catch (err) {
      soundRef.current?.cancelSpeech(rowanSpeechId);
      setVillagerFeedback(vid, `Network error: ${String(err)}`);
    } finally {
      setChatSending(false);
    }
  }

  async function ringBell(): Promise<void> {
    soundRef.current?.playBell();
    const res = await fetch('/api/v1/player/ring-bell', { method: 'POST' });
    const body = await safeJson(res);
    if (res.ok) {
      setActionToast(`🔔 Town Bell rang! Summoned ${String(body.gatheredCount ?? 0)} villagers to Town Square.`);
    } else {
      setActionToast(String(body.detail ?? 'Could not ring Town Bell'));
    }
  }

  async function giveGift(): Promise<void> {
    if (!selectedVillager) return;
    const res = await fetch(`/api/v1/villagers/${selectedVillager.id}/gift`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ itemId: selectedGiftItem }),
    });
    const body = await safeJson(res);
    if (res.ok) {
      soundRef.current?.playChime(784);
      setVillagerFeedback(
        selectedVillager.id,
        `Gift accepted (${String(body.relationshipLabel)}, affinity ${String(body.affinity)}): ${String(body.reactionText)}`,
        'info',
      );
    } else {
      setVillagerFeedback(selectedVillager.id, String(body.detail ?? 'Could not give gift'));
    }
  }

  async function handleWeatherChange(condition: WeatherType): Promise<void> {
    const res = await fetch('/api/v1/world/weather', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ condition }),
    });
    if (res.ok) {
      setActionToast(`${WEATHER_ICON[condition]} Weather changed to ${condition}`);
    } else {
      const err = await safeJson(res);
      setActionToast(String(err.detail ?? 'Could not change weather'));
    }
  }

  async function submitBulletin(e: React.FormEvent): Promise<void> {
    e.preventDefault();
    if (!bulletinTitle.trim() || !bulletinBody.trim()) return;
    const res = await fetch('/api/v1/world/bulletin', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: bulletinTitle.trim(), body: bulletinBody.trim(), zoneId: 'town_square' }),
    });
    const body = await safeJson(res);
    if (res.ok) {
      setBulletinTitle('');
      setBulletinBody('');
      setActionToast(`📌 Pinned "${String(body.title)}" to Town Square Bulletin Board`);
    } else {
      setActionToast(String(body.detail ?? 'Bulletin blocked by policy'));
    }
  }

  async function submitWorldEvent(e: React.FormEvent, forceMorning = false): Promise<void> {
    e.preventDefault();
    if (!eventTitle.trim() || !eventDesc.trim()) return;
    const useMorning = forceMorning || scheduleEventForMorning;
    const curMin = state.snapshot?.gameMinute ?? 360;
    const payload: Record<string, unknown> = {
      title: eventTitle.trim(),
      description: eventDesc.trim(),
      kind: 'DIRECTOR',
      zoneId: eventZone,
      durationMinutes: 90,
    };
    if (useMorning) {
      payload.startMinute = 540;
      payload.scheduledDay = curMin >= 540 ? 'next' : 'current';
    }
    const res = await fetch('/api/v1/world/events', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await safeJson(res);
    if (res.ok) {
      setEventTitle('');
      setEventDesc('');
      setScheduleEventForMorning(false);
      setActionToast(
        useMorning
          ? `🌅 Scheduled "${String(body.title)}" for 09:00 Morning (Day ${String(body.day ?? '')})`
          : `✨ World Event launched: "${String(body.title)}"`,
      );
    } else {
      setActionToast(String(body.detail ?? 'World Event blocked by policy'));
    }
  }

  async function questAction(questId: string, verb: 'accept' | 'complete'): Promise<void> {
    const res = await fetch(`/api/v1/world/quests/${questId}/${verb}`, { method: 'POST' });
    const body = await safeJson(res);
    if (res.ok) {
      soundRef.current?.playChime(880);
      setActionToast(verb === 'accept' ? '📜 Quest accepted!' : '🏆 Quest completed! Reward added to inventory.');
    } else {
      setActionToast(String(body.detail ?? `Quest ${verb} failed`));
    }
  }

  async function endorseSteward(candidateId: string): Promise<void> {
    const res = await fetch('/api/v1/world/steward/endorse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ candidateId }),
    });
    const body = await safeJson(res);
    if (res.ok) {
      soundRef.current?.playChime(880);
      setActionToast(String(body.note ?? '👑 Endorsed candidate for Day 5 Village Steward!'));
    } else {
      setActionToast(String(body.detail ?? 'Could not endorse candidate'));
    }
  }

  async function contributeProject(
    projectId: string,
    payload: { goldAmount?: number; itemId?: string },
  ): Promise<void> {
    const res = await fetch(`/api/v1/world/projects/${projectId}/contribute`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const body = await safeJson(res);
    if (res.ok) {
      soundRef.current?.playChime(body.completedNow ? 988 : 740);
      setActionToast(String(body.note ?? '🏗️ Contributed to village guild project!'));
    } else {
      setActionToast(String(body.detail ?? 'Project contribution failed'));
    }
  }

  async function submitMarketTrade(side: 'buy' | 'sell'): Promise<void> {
    const res = await fetch(`/api/v1/world/market/${side}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        villagerId: tradeVillagerId,
        itemId: tradeItemId,
        quantity: 1,
      }),
    });
    const body = await safeJson(res);
    if (res.ok) {
      soundRef.current?.playChime(side === 'buy' ? 660 : 784);
      const tx = (body.transaction ?? {}) as Record<string, unknown>;
      setActionToast(
        side === 'buy'
          ? `💰 Bought 1× ${itemNameById.get(tradeItemId)?.name ?? tradeItemId} for ${String(tx.totalGold ?? '')}g`
          : `💰 Sold 1× ${itemNameById.get(tradeItemId)?.name ?? tradeItemId} for ${String(tx.totalGold ?? '')}g`,
      );
    } else {
      setActionToast(String(body.detail ?? `Market ${side} failed`));
    }
  }

  async function mediateConflict(
    conflictId: string,
    stance: 'compromise' | 'side_a' | 'side_b',
  ): Promise<void> {
    const rawNote = (mediationNotes[conflictId] ?? '').trim();
    const note =
      rawNote ||
      (stance === 'compromise'
        ? 'Let us balance commerce with quiet hours and fair market terms.'
        : stance === 'side_a'
          ? 'Backing side A in this village dispute.'
          : 'Backing side B in this village dispute.');
    const res = await fetch(`/api/v1/world/conflicts/${conflictId}/mediate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stance, note }),
    });
    const body = await safeJson(res);
    if (res.ok) {
      setMediationNotes((prev) => ({ ...prev, [conflictId]: '' }));
      setActionToast(
        `⚖️ Updated conflict (${String(body.status ?? '')}, tension ${String(body.tension ?? '')}/100)`,
      );
    } else {
      setActionToast(String(body.detail ?? 'Mediation blocked by policy'));
    }
  }

  async function submitFeedback(e: React.FormEvent): Promise<void> {
    e.preventDefault();
    if (!fbTitle.trim() || !fbDesc.trim()) return;
    const res = await fetch('/api/v1/agent/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        kind: fbKind,
        severity: fbSeverity,
        title: fbTitle.trim(),
        description: fbDesc.trim(),
      }),
    });
    const body = await safeJson(res);
    if (res.ok) {
      setFbTitle('');
      setFbDesc('');
      setActionToast(`✅ Logged ${fbKind}: "${String(body.title)}"`);
    } else {
      setActionToast(String(body.detail ?? 'Feedback blocked by policy'));
    }
  }

  const isPaused = currentSpeed === 0;
  const cognitiveStatus = state.snapshot?.cognitiveStatus ?? 'ONLINE';
  const currentMinute = state.snapshot?.gameMinute ?? 360;
  const weather = state.snapshot?.weather;
  const activeWorldEvent = state.snapshot?.activeEvents?.find((e) => e.active) ?? null;
  const playerInv = state.snapshot?.playerAvatar?.inventory ?? {};
  const playerGold = state.snapshot?.playerAvatar?.gold ?? 100;
  const playerReputation = state.snapshot?.playerAvatar?.reputation ?? 50;
  const projects = state.snapshot?.projects ?? [];
  const market = state.snapshot?.market;
  const conflicts = state.snapshot?.conflicts ?? [];
  const activeConflictCount = conflicts.filter(
    (c) => c.status === 'ACTIVE' || c.status === 'ESCALATING',
  ).length;
  const playerPos = state.snapshot?.playerAvatar?.position ?? null;
  const liveThreads = allThreads.filter((t) => t.isLive);
  const liveThreadCount = liveThreads.length;
  const sleepingVillagers = villagers.filter((v) => v.activity === 'SLEEPING');
  const peekVillager = effectiveReplyVillager ?? selectedVillager;
  const peekRelationship = useMemo(() => {
    if (!peekVillager || !state.snapshot?.relationships) return null;
    const otherId =
      focusedParticipants && focusedParticipants[0] !== peekVillager.id
        ? focusedParticipants[0]
        : focusedParticipants && focusedParticipants[1] !== peekVillager.id
          ? focusedParticipants[1]
          : 'player';
    return (
      state.snapshot.relationships.find(
        (r) =>
          (r.sourceId === peekVillager.id && r.targetId === otherId) ||
          (r.targetId === peekVillager.id && r.sourceId === otherId),
      ) ?? null
    );
  }, [peekVillager, focusedParticipants, state.snapshot]);

  const connectionLabel =
    state.connectionStatus === 'AuthError'
      ? 'Auth Required'
      : state.connectionStatus === 'Reconnecting'
        ? 'Reconnecting'
        : state.connectionStatus === 'Live'
          ? 'Live'
          : state.connectionStatus;

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="brand">
          <span className="dot" />
          <h1>Willowbrook</h1>
          {weather && (
            <span className="weather-pill" title={weather.description}>
              {WEATHER_ICON[weather.condition]}{' '}
              {weather.frontName ? `${weather.frontName} • ` : ''}
              {weather.condition.toLowerCase()} • {weather.temperatureC}°C
            </span>
          )}
          <span className="gold-pill" title="Your village coin wallet">
            💰 {playerGold}g
          </span>
          <span className="gold-pill" title="Rowan's village credibility & reputation (0–100)">
            ⭐ {playerReputation}
          </span>
        </div>

        <div className="clock-controls">
          <span className={isPaused ? 'clock-pill paused' : 'clock-pill'}>
            Day {state.snapshot?.day ?? 1} • {formatGameClock(currentMinute)}
            {isPaused && <span className="paused-tag">Paused</span>}
          </span>
          <button
            className={isPaused ? 'btn active' : 'btn'}
            aria-pressed={isPaused}
            onClick={() => handleManualSpeedClick(resolvePauseToggleSpeed(currentSpeed, lastNonZeroSpeedRef.current))}
          >
            {isPaused ? '▶ Resume' : '⏸ Pause'}
          </button>
          {([1, 2, 4] as const).map((spd) => (
            <button
              key={spd}
              className={currentSpeed === spd ? 'btn active' : 'btn'}
              aria-pressed={currentSpeed === spd}
              onClick={() => handleManualSpeedClick(spd)}
            >
              {spd}×
            </button>
          ))}
          <span className="toolbar-divider" />
          <button className="btn" title="Ring Town Square Bell to gather awake villagers" onClick={() => void ringBell()}>
            🔔 Bell
          </button>
          <button
            className={audioOn ? 'btn active' : 'btn'}
            title={
              audioState
                ? `Audio: ${audioState.zoneAmbienceLabel} · Music: ${audioState.currentTrackTitle}`
                : 'Toggle spatial sound effects & cozy village music'
            }
            aria-pressed={audioOn}
            onClick={() => setAudioOn(soundRef.current?.toggle() ?? false)}
          >
            {audioOn ? '🔊 Audio' : '🔇 Audio'}
          </button>
          <button
            className={audioState?.voiceEnabled !== false ? 'btn active' : 'btn'}
            title="Toggle live Gemini TTS speaking voices for Rowan & villagers"
            aria-pressed={audioState?.voiceEnabled !== false}
            onClick={() =>
              soundRef.current?.setVoiceEnabled(!(audioState?.voiceEnabled ?? true))
            }
          >
            {audioState?.ttsSpeaking
              ? '🗣️ Speaking…'
              : audioState?.voiceEnabled !== false
                ? '🗣️ Voice'
                : '🗣️ Muted'}
          </button>
          {audioOn && audioState && (
            <button
              className="btn"
              title={`Now playing: ${audioState.currentTrackTitle} (${audioState.zoneAmbienceLabel}) — click to shuffle next song`}
              onClick={() => soundRef.current?.skipTrack()}
            >
              🎵 {audioState.currentTrackTitle} ⏭
            </button>
          )}
          <div className="mixer-anchor">
            <button
              className={audioMixerOpen ? 'btn active' : 'btn'}
              title="Adjust Music, SFX, and Voice (TTS) volume levels"
              aria-expanded={audioMixerOpen}
              onClick={() => setAudioMixerOpen((prev) => !prev)}
            >
              🎚️ Mixer
            </button>
            {audioMixerOpen && (
              <div className="audio-mixer-popover" role="dialog" aria-label="Audio Volume Mixer">
                <div className="row-between">
                  <strong>🎚️ Audio Levels</strong>
                  <button
                    type="button"
                    className="btn-link"
                    onClick={() => setAudioMixerOpen(false)}
                  >
                    Close
                  </button>
                </div>
                <label className="mixer-row">
                  <span className="row-between">
                    <span>
                      <input
                        type="checkbox"
                        checked={audioState?.musicEnabled !== false}
                        onChange={(e) => soundRef.current?.setMusicEnabled(e.target.checked)}
                      />{' '}
                      🎵 Music
                    </span>
                    <strong>{Math.round((audioState?.musicVolume ?? 0.45) * 100)}%</strong>
                  </span>
                  <input
                    type="range"
                    aria-label="Music volume"
                    min={0}
                    max={100}
                    value={Math.round((audioState?.musicVolume ?? 0.45) * 100)}
                    onChange={(e) =>
                      soundRef.current?.setMusicVolume(Number(e.target.value) / 100)
                    }
                  />
                </label>
                <label className="mixer-row">
                  <span className="row-between">
                    <span>
                      <input
                        type="checkbox"
                        checked={audioState?.sfxEnabled !== false}
                        onChange={(e) => soundRef.current?.setSfxEnabled(e.target.checked)}
                      />{' '}
                      🌿 SFX
                    </span>
                    <strong>{Math.round((audioState?.sfxVolume ?? 0.65) * 100)}%</strong>
                  </span>
                  <input
                    type="range"
                    aria-label="SFX volume"
                    min={0}
                    max={100}
                    value={Math.round((audioState?.sfxVolume ?? 0.65) * 100)}
                    onChange={(e) =>
                      soundRef.current?.setSfxVolume(Number(e.target.value) / 100)
                    }
                  />
                </label>
                <label className="mixer-row">
                  <span className="row-between">
                    <span>
                      <input
                        type="checkbox"
                        checked={audioState?.voiceEnabled !== false}
                        onChange={(e) => soundRef.current?.setVoiceEnabled(e.target.checked)}
                      />{' '}
                      🗣️ Voice
                    </span>
                    <strong>{Math.round((audioState?.voiceVolume ?? 0.9) * 100)}%</strong>
                  </span>
                  <input
                    type="range"
                    aria-label="Voice volume"
                    min={0}
                    max={100}
                    value={Math.round((audioState?.voiceVolume ?? 0.9) * 100)}
                    onChange={(e) => {
                      const val = Number(e.target.value) / 100;
                      soundRef.current?.setVoiceVolume(val);
                      liveClientRef.current?.setVolume(val);
                    }}
                  />
                </label>
                {audioState && (
                  <div className="muted">
                    Track: <strong>{audioState.currentTrackTitle}</strong> ·{' '}
                    {audioState.zoneAmbienceLabel}
                  </div>
                )}
              </div>
            )}
          </div>
          <button className="btn danger" onClick={() => setConfirmResetOpen(true)}>
            Reset
          </button>
        </div>

        <div className="status-group">
          <span className={`status-pill conn-${state.connectionStatus.toLowerCase()}`}>
            WS: {connectionLabel}
          </span>
          <span className={`status-pill ai-${cognitiveStatus.toLowerCase()}`}>
            AI: {cognitiveStatus}
          </span>
        </div>
      </header>

      {activeWorldEvent && (
        <div className="event-banner">
          <span>
            ✨ <strong>{activeWorldEvent.title}</strong> ({zoneNameById.get(activeWorldEvent.zoneId) ?? activeWorldEvent.zoneId}) — {activeWorldEvent.description}
          </span>
        </div>
      )}

      {actionToast && (
        <div className="toast-banner">
          <span>{actionToast}</span>
          <button className="btn-link" onClick={() => setActionToast(null)}>
            Dismiss
          </button>
        </div>
      )}

      {(state.phase === 'Degraded' ||
        state.connectionStatus === 'AuthError' ||
        state.connectionStatus === 'Error' ||
        state.errorBanner) && (
        <div className="degraded-banner" role="alert">
          <span>
            {state.errorBanner ??
              'AI Cognition Temporarily Degraded (WAF-03) — Villagers continue their deterministic daily routines.'}
          </span>
          {state.connectionStatus === 'AuthError' && (
            <button className="btn" onClick={() => window.location.reload()}>
              Reload Session
            </button>
          )}
        </div>
      )}

      <main className="layout">
        <section className="canvas-panel">
          {/* Compact Map Spotlight Bar (no duplicate full conversation list — only focused/LIVE status) */}
          <div className="spotlight-bar">
            {focusedParticipants ? (
              <div className="spotlight-active">
                <span className="spotlight-label">
                  🎯 Focusing: <strong>{formatParticipantNames(focusedParticipants)}</strong>
                  {focusedThread?.isLive && <span className="live-badge">LIVE</span>}
                </span>
                <div className="spotlight-actions">
                  <button
                    type="button"
                    className={followMode === 'conversation' ? 'btn-xs active' : 'btn-xs'}
                    onClick={() =>
                      setFollowMode((prev) => (prev === 'conversation' ? 'none' : 'conversation'))
                    }
                  >
                    {followMode === 'conversation' ? '📍 Following' : '📍 Follow'}
                  </button>
                  <button type="button" className="btn-xs" onClick={exitConversationFocus}>
                    ✕ Clear Focus
                  </button>
                </div>
              </div>
            ) : (
              <div className="spotlight-chips">
                {liveThreads.length > 0 ? (
                  <>
                    <span className="spotlight-heading">🟢 Live Now:</span>
                    {liveThreads.slice(0, 2).map((t) => (
                      <button
                        key={t.threadId}
                        type="button"
                        className="conv-pill live"
                        onClick={() => focusThread(t.threadId)}
                      >
                        <span className="live-dot" />
                        {formatParticipantNames(t.participantIds)}
                      </button>
                    ))}
                  </>
                ) : (
                  <span className="muted">
                    Select any conversation in 💬 Chats to spotlight it on the map, or click a villager to inspect.
                  </span>
                )}
              </div>
            )}
          </div>

          <div ref={canvasHostRef} className="phaser-host" />

          <div className="map-hint">
            <span>
              Click conversation above to spotlight • Click villager to inspect • WASD or click map to walk ⭐ Rowan
              {audioState ? ` • 🎧 ${audioState.zoneAmbienceLabel}` : ''}
            </span>
            <div className="hint-actions">
              <button
                type="button"
                className={followMode === 'player' ? 'btn-xs active' : 'btn-xs'}
                onClick={() => setFollowMode((prev) => (prev === 'player' ? 'none' : 'player'))}
              >
                ⭐ Follow You
              </button>
              <button
                type="button"
                className="btn-xs"
                onClick={() => {
                  setFollowMode('none');
                  sceneRef.current?.resetCameraView();
                }}
              >
                Reset View
              </button>
            </div>
          </div>
        </section>

        <aside className="sidebar">
          <nav className="tab-strip five-tabs" aria-label="Sidebar sections">
            <button
              className={activeTab === 'chats' ? 'tab-btn active' : 'tab-btn'}
              onClick={() => setActiveTab('chats')}
            >
              💬 Chats
              {unreadChatCount > 0 ? (
                <span className="tab-badge unread" title={`${unreadChatCount} new message(s)`}>
                  +{unreadChatCount}
                </span>
              ) : liveThreadCount > 0 ? (
                <span className="tab-badge live">{liveThreadCount}</span>
              ) : allThreads.length > 0 ? (
                <span className="tab-badge">{allThreads.length}</span>
              ) : null}
            </button>
            <button
              className={activeTab === 'inspector' ? 'tab-btn active' : 'tab-btn'}
              onClick={() => setActiveTab('inspector')}
            >
              👤 Villager
            </button>
            <button
              className={activeTab === 'village' ? 'tab-btn active' : 'tab-btn'}
              onClick={() => setActiveTab('village')}
            >
              🏘️ Village
              {activeConflictCount > 0 && (
                <span className="tab-badge" title={`${activeConflictCount} active village dispute(s)`}>
                  ⚖️{activeConflictCount}
                </span>
              )}
            </button>
            <button
              className={activeTab === 'chronicle' ? 'tab-btn active' : 'tab-btn'}
              onClick={() => setActiveTab('chronicle')}
            >
              📰 News
            </button>
            <button
              className={activeTab === 'agent' ? 'tab-btn active' : 'tab-btn'}
              onClick={() => setActiveTab('agent')}
            >
              🤖 API
            </button>
          </nav>

          {/* TAB 1: FOCUSED CONVERSATIONS HUB */}
          {activeTab === 'chats' && (
            <section className="inspector-card chat-hub-card">
              {focusedParticipants ? (
                <div className="focused-thread-view">
                  <div className="thread-header">
                    <button type="button" className="btn-xs" onClick={exitConversationFocus}>
                      ← All Chats
                    </button>
                    <div className="thread-title-block">
                      <strong>{formatParticipantNames(focusedParticipants)}</strong>
                      {focusedParticipants.length > 2 && <span className="tier-tag">👥 Group</span>}
                      {focusedThread?.isLive && <span className="live-badge">LIVE</span>}
                    </div>
                    <div className="row-gap">
                      {liveStatus === 'idle' || liveStatus === 'closed' || liveStatus === 'error' ? (
                        <button
                          type="button"
                          className="btn-xs live-call-btn"
                          title="Start unlimited Vertex AI Gemini Live voice & text conversation"
                          onClick={() =>
                            startLiveConversation(
                              focusedParticipants.filter((pid) => pid !== 'player').slice(0, 3),
                            )
                          }
                        >
                          {focusedParticipants.filter((pid) => pid !== 'player').length > 1
                            ? '🎙️ Join Group Live'
                            : '🎙️ Live Talk'}
                        </button>
                      ) : null}
                      <button
                        type="button"
                        className={memoryPeekOpen ? 'btn-xs active' : 'btn-xs'}
                        aria-expanded={memoryPeekOpen}
                        onClick={() => setMemoryPeekOpen((prev) => !prev)}
                        title="Inspect memories, beliefs, and relationship behind this conversation"
                      >
                        🧠 Why?
                      </button>
                    </div>
                  </div>

                  {/* Quick participant info strip with proximity distance */}
                  <div className="thread-meta-bar">
                    {focusedParticipants
                      .filter((pid) => pid !== 'player')
                      .map((pid) => {
                        const v = villagerById.get(pid);
                        if (!v) return null;
                        const dist = playerPos ? manhattanDistance(playerPos, v.position) : null;
                        return (
                          <button
                            key={pid}
                            type="button"
                            className="meta-person-chip"
                            style={{ borderColor: v.accentColor }}
                            onClick={() => {
                              dispatch({ type: 'SELECT_VILLAGER', villagerId: pid });
                              setActiveTab('inspector');
                            }}
                            title="Open full villager profile"
                          >
                            <strong>{v.name}</strong> • {v.mood} •{' '}
                            {zoneNameById.get(v.currentZone) ?? v.currentZone}
                            {dist !== null && (
                              <span className="dist-tag">
                                {' '}
                                • 📍 {dist <= 3 ? 'Nearby' : `${dist} tiles`}
                              </span>
                            )}
                          </button>
                        );
                      })}
                  </div>

                  {/* Toggleable "Why Did They Say That?" Memory & Belief Peek Drawer */}
                  {memoryPeekOpen && peekVillager && (
                    <div className="memory-peek-drawer">
                      <div className="row-between">
                        <strong>🧠 Inside {peekVillager.name}&apos;s Mind</strong>
                        {peekRelationship && (() => {
                          const view = formatRelationshipView(peekRelationship, peekVillager.id);
                          return (
                            <span className="mood" title={view.tooltip}>
                              {view.myLabel}
                              {view.archetype && view.archetype !== view.myLabel ? ` · ${view.archetype}` : ''} (
                              {view.affText} / {view.trustText})
                              {view.hiddenBadge && (
                                <span className="hidden-grudge-badge" title={view.hiddenTitle ?? ''}>
                                  {view.hiddenBadge}
                                </span>
                              )}
                            </span>
                          );
                        })()}
                      </div>
                      {(peekVillager.beliefs?.length ?? 0) > 0 && (
                        <div className="peek-section">
                          <span className="peek-label">Beliefs &amp; Rumors:</span>
                          <ul>
                            {peekVillager.beliefs!.slice(-3).map((b) => (
                              <li key={b.beliefId}>
                                <span
                                  className={
                                    b.debunked
                                      ? 'belief-tag debunked'
                                      : b.verified
                                        ? 'belief-tag verified'
                                        : 'belief-tag rumor'
                                  }
                                >
                                  {b.debunked ? 'Debunked' : b.verified ? 'Verified' : 'Rumor'}
                                </span>{' '}
                                {b.claim}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {(peekVillager.coreMemories?.length ?? 0) > 0 && (
                        <div className="peek-section">
                          <span className="peek-label">Core Memories:</span>
                          <ul>
                            {peekVillager.coreMemories!.slice(0, 2).map((cm, idx) => (
                              <li key={idx}>{cm}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      <div className="peek-section">
                        <span className="peek-label">Recent Episodic Memories:</span>
                        {memories.length === 0 ? (
                          <p className="muted">No episodic memories recorded yet.</p>
                        ) : (
                          <ul>
                            {memories.slice(0, 3).map((m) => (
                              <li key={m.memoryId}>
                                <span className="mem-meta">D{m.gameDay}</span> {m.summary}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  )}

                  {/* v2.25 Active Vertex AI Gemini Live Voice & Text Call Panel */}
                  {(liveStatus === 'connecting' || liveStatus === 'ready' || liveStatus === 'settling') && (
                    <div className="live-call-panel" role="region" aria-label="Gemini Live conversation">
                      <div className="row-between">
                        <div className="live-call-status">
                          <span className="live-dot" />
                          <strong>
                            {liveStatus === 'connecting'
                              ? 'Connecting to Gemini Live...'
                              : liveStatus === 'settling'
                                ? 'Saving & evaluating outcomes...'
                                : liveInfo?.mode === 'group'
                                  ? 'LIVE GROUP VOICE'
                                  : 'LIVE VOICE'}
                          </strong>
                          {liveInfo && (
                            <span className="muted" style={{ fontSize: '0.68rem' }}>
                              {liveInfo.model} · {liveInfo.location}
                            </span>
                          )}
                        </div>
                        <button
                          type="button"
                          className="btn-xs danger"
                          disabled={liveStatus === 'settling'}
                          onClick={endLiveConversation}
                        >
                          ⏹ End &amp; Save
                        </button>
                      </div>

                      {liveInfo && liveInfo.participants.length === 1 && (
                        <div className="live-participants-bar">
                          {liveInfo.participants.map((p) => {
                            const speaking = liveSpeakingId === p.id;
                            return (
                              <span
                                key={p.id}
                                className={speaking ? 'chip live-speaking' : 'chip'}
                                title={`${p.name} • Voice: ${p.voiceName} • Mood: ${p.mood}`}
                              >
                                {speaking ? '🔊 ' : ''}
                                {p.name} <span className="muted">({p.voiceName})</span>
                              </span>
                            );
                          })}
                        </div>
                      )}

                      {liveInfo && liveInfo.participants.length > 1 && (() => {
                        const effectiveNextId = livePreferredTargetId ?? liveActiveTargetId ?? liveInfo.participants[0]?.id;
                        const effectiveNextName =
                          liveInfo.participants.find((p) => p.id === effectiveNextId)?.name ?? 'next neighbor';
                        return (
                          <div className="live-speaker-controls" aria-label="Select who replies next">
                            <div className="live-speaker-header">
                              <span>
                                🎯 <strong>Next reply:</strong>{' '}
                                <span className="live-next-badge">
                                  {livePreferredTargetId ? `📌 ${effectiveNextName} (pinned)` : `Auto → ${effectiveNextName}`}
                                </span>
                              </span>
                              {liveStatus === 'ready' && (
                                <button
                                  type="button"
                                  className="live-next-btn"
                                  onClick={() =>
                                    liveClientRef.current?.askNextSpeaker(livePreferredTargetId ?? undefined)
                                  }
                                  title={`Prompt ${effectiveNextName} to chime in right now`}
                                >
                                  ↪ Let {effectiveNextName} Speak Now
                                </button>
                              )}
                            </div>
                            <div className="live-target-row">
                              <button
                                type="button"
                                className={livePreferredTargetId === null ? 'live-target-btn pinned' : 'live-target-btn'}
                                aria-pressed={livePreferredTargetId === null}
                                onClick={() => {
                                  setLivePreferredTargetId(null);
                                  liveClientRef.current?.setPreferredTarget('auto');
                                }}
                                title="Automatically pick who responds next (or whoever you name)"
                              >
                                🔄 Auto
                              </button>
                              {liveInfo.participants.map((p) => {
                                const speaking = liveSpeakingId === p.id;
                                const isPinned = livePreferredTargetId === p.id;
                                const isAutoNext = livePreferredTargetId === null && effectiveNextId === p.id;
                                const vObj = villagerById.get(p.id);
                                return (
                                  <button
                                    key={p.id}
                                    type="button"
                                    className={
                                      speaking
                                        ? 'live-target-btn speaking'
                                        : isPinned
                                          ? 'live-target-btn pinned'
                                          : isAutoNext
                                            ? 'live-target-btn up-next'
                                            : 'live-target-btn'
                                    }
                                    aria-pressed={isPinned}
                                    onClick={() => {
                                      setLivePreferredTargetId(p.id);
                                      setLiveActiveTargetId(p.id);
                                      liveClientRef.current?.setPreferredTarget(p.id);
                                    }}
                                    title={`Pin ${p.name} (${p.voiceName}) to answer your next turn`}
                                  >
                                    <span
                                      className="person-dot"
                                      style={{ background: vObj?.accentColor ?? '#38bdf8' }}
                                    />
                                    <strong>{p.name}</strong>
                                    <span className="live-target-voice">{p.voiceName}</span>
                                    {speaking && <span className="live-target-tag speaking">🔊 SPEAKING</span>}
                                    {!speaking && isPinned && <span className="live-target-tag pinned">📌 NEXT</span>}
                                    {!speaking && isAutoNext && <span className="live-target-tag auto">up next</span>}
                                  </button>
                                );
                              })}
                            </div>
                          </div>
                        );
                      })()}

                      <div className="live-transcript-box">
                        {liveLines.length === 0 ? (
                          <p className="muted">
                            {liveStatus === 'ready'
                              ? 'Speak with the mic or type below — NPC responds in real-time voice + captions. No daily limit!'
                              : 'Preparing character voice, mood, and memories...'}
                          </p>
                        ) : (
                          liveLines.map((ln) => (
                            <div
                              key={ln.id}
                              className={ln.role === 'user' ? 'live-line user' : 'live-line npc'}
                            >
                              <strong>{ln.speakerName}:</strong>{' '}
                              <span className={ln.final ? '' : 'muted'}>{ln.text}</span>
                            </div>
                          ))
                        )}
                      </div>

                      <div className="live-controls-row">
                        <button
                          type="button"
                          className={liveMicOn ? 'btn-xs active mic-on' : 'btn-xs'}
                          disabled={liveStatus !== 'ready'}
                          onClick={() => void toggleLiveMic()}
                        >
                          {liveMicOn ? '🎤 Mic On (Tap to stop)' : '🔇 Mic Off'}
                        </button>
                        <label className="inline-toggle" style={{ fontSize: '0.7rem' }}>
                          <input
                            type="checkbox"
                            checked={livePauseWorld}
                            onChange={(e) => setLivePauseWorld(e.target.checked)}
                          />
                          <span>Pause village clock</span>
                        </label>
                      </div>

                      <form className="chat-form" onSubmit={sendLiveText}>
                        <input
                          type="text"
                          value={liveDraft}
                          maxLength={MAX_CHAT_LENGTH}
                          placeholder={
                            liveStatus !== 'ready'
                              ? 'Connecting...'
                              : liveInfo && liveInfo.participants.length > 1
                                ? livePreferredTargetId
                                  ? `Message ${liveInfo.participants.find((p) => p.id === livePreferredTargetId)?.name ?? 'villager'} (pinned next)...`
                                  : 'Message the group (name someone or auto-rotate)...'
                                : 'Type a line to send live...'
                          }
                          onChange={(e) => setLiveDraft(e.target.value)}
                          disabled={liveStatus !== 'ready'}
                        />
                        <button className="btn primary" type="submit" disabled={liveStatus !== 'ready'}>
                          Send
                        </button>
                      </form>
                    </div>
                  )}

                  {liveError && (
                    <p className="chat-feedback" role="status">
                      ⚠️ {liveError}
                    </p>
                  )}

                  {(liveOutcomes.length > 0 || livePairUpdates.length > 0) && (
                    <div className="live-outcome-card" role="status">
                      <div className="row-between">
                        <strong>✨ Live Conversation Outcomes</strong>
                        <button
                          type="button"
                          className="btn-link"
                          onClick={() => {
                            setLiveOutcomes([]);
                            setLivePairUpdates([]);
                          }}
                        >
                          ✕
                        </button>
                      </div>
                      <ul>
                        {liveOutcomes.map((oc) => (
                          <li key={oc.villagerId}>
                            <strong>{oc.villagerName}</strong>: Affinity{' '}
                            {oc.affinityDelta >= 0 ? `+${oc.affinityDelta}` : oc.affinityDelta}, Trust{' '}
                            {oc.trustDelta >= 0 ? `+${oc.trustDelta}` : oc.trustDelta} · mood{' '}
                            <em>{oc.mood}</em>
                            {oc.cappedByDailyLimit && ' (daily ±25 cap reached)'}
                            {oc.scheduleAdapted && oc.adaptationSummary ? ` · Plan: ${oc.adaptationSummary}` : ''}
                          </li>
                        ))}
                      </ul>
                      {livePairUpdates.length > 0 && (
                        <>
                          <div className="live-pair-heading">🔗 Between Villagers:</div>
                          <ul>
                            {livePairUpdates.map((pu) => (
                              <li key={`${pu.fromId}->${pu.toId}`}>
                                <strong>
                                  {pu.fromName} → {pu.toName}
                                </strong>
                                : Affinity {pu.affinityDelta >= 0 ? `+${pu.affinityDelta}` : pu.affinityDelta}, Trust{' '}
                                {pu.trustDelta >= 0 ? `+${pu.trustDelta}` : pu.trustDelta}
                                {pu.secret && ' 🤫'}
                                {pu.absent && ' (absent)'}
                                {pu.reason ? ` — ${pu.reason}` : ''}
                              </li>
                            ))}
                          </ul>
                        </>
                      )}
                    </div>
                  )}

                  {/* Chronological Chat-App Bubbles (grouped by conversationId for 1-click TTS playback) */}
                  <div className="chat-thread-messages">
                    {!focusedThread || focusedThread.turns.length === 0 ? (
                      <div className="empty-thread">
                        <p>
                          Start a live conversation with{' '}
                          <strong>{effectiveReplyVillager?.name ?? 'this villager'}</strong>!
                        </p>
                        <p className="muted">
                          Click <strong>🎙️ Live Talk</strong> for real-time voice + text, or type
                          below — they respond in character and remember what was said.
                        </p>
                      </div>
                    ) : (
                      groupTurnsByConversation(focusedThread.turns).map((session) => {
                        const isSessionPlaying =
                          audioState?.activeSpeechGroupKey === `conv:${session.conversationId}`;
                        return (
                          <div key={session.conversationId} className="conv-session-group">
                            {session.turns.length >= 2 && (
                              <div className="conv-session-bar">
                                <span className="muted">
                                  {formatGameClock(session.firstGameMinute)} • {session.turns.length}{' '}
                                  turns
                                </span>
                                <button
                                  type="button"
                                  className={isSessionPlaying ? 'btn-xs active' : 'btn-xs'}
                                  title="Play full multi-turn conversation aloud (parallel Gemini TTS with retry)"
                                  onClick={() => playConversationSession(session)}
                                >
                                  {isSessionPlaying ? '⏹ Stop' : '▶ Play Conversation'}
                                </button>
                              </div>
                            )}
                            {session.turns.map((turn) => {
                              const isRight =
                                turn.speakerId === 'player' ||
                                (focusedParticipants.length === 2 &&
                                  turn.speakerId === focusedParticipants[1]);
                              const speakerObj = villagerById.get(turn.speakerId);
                              const isSpeakingNow = audioState?.activeSpeechItemKey === turn.turnId;
                              return (
                                <div
                                  key={turn.turnId}
                                  className={isRight ? 'chat-bubble-row right' : 'chat-bubble-row left'}
                                >
                                  <div
                                    className={`${
                                      turn.speakerId === 'player'
                                        ? 'chat-bubble player-bubble'
                                        : 'chat-bubble npc-bubble'
                                    }${isSpeakingNow ? ' speaking-now' : ''}`}
                                    style={
                                      speakerObj
                                        ? { borderLeftColor: speakerObj.accentColor }
                                        : undefined
                                    }
                                  >
                                    <div className="bubble-meta">
                                      <span className="bubble-sender">
                                        {turn.speakerId === 'player' ? 'Rowan' : turn.speakerName}
                                      </span>
                                      <span className="time">
                                        {formatGameClock(turn.gameMinute)}
                                        <button
                                          type="button"
                                          className="btn-link"
                                          style={{ marginLeft: '6px', fontSize: '0.78rem' }}
                                          title="Speak aloud with Gemini TTS voice"
                                          onClick={() => {
                                            soundRef.current?.setVoiceEnabled(true);
                                            soundRef.current?.enqueueSpeech(
                                              turn.speakerId,
                                              turn.text,
                                              speakerObj?.mood,
                                            );
                                          }}
                                        >
                                          🔊
                                        </button>
                                      </span>
                                    </div>
                                    <p>{turn.text}</p>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        );
                      })
                    )}
                    <div ref={threadBottomRef} />
                  </div>

                  {/* Jump-in / Direct Reply Composer */}
                  {effectiveReplyVillager && (
                    <div className="thread-composer">
                      {!focusedParticipants.includes('player') && (
                        <div className="jump-in-bar">
                          <span className="muted">Join in &amp; talk to:</span>
                          {focusedParticipants.map((pid) => (
                            <button
                              key={pid}
                              type="button"
                              className={
                                effectiveReplyVillager.id === pid ? 'btn-xs active' : 'btn-xs'
                              }
                              onClick={() => setThreadReplyTargetId(pid)}
                            >
                              {villagerNameById.get(pid) ?? pid}
                            </button>
                          ))}
                        </div>
                      )}
                      <div className="row-between composer-options">
                        <label className="inline-toggle">
                          <input
                            type="checkbox"
                            checked={autoWalkOnChat}
                            onChange={(e) => setAutoWalkOnChat(e.target.checked)}
                          />
                          <span>Walk ⭐ Rowan over when chatting</span>
                        </label>
                      </div>
                      <form
                        className="chat-form"
                        onSubmit={(e) => void sendChat(e, effectiveReplyVillager.id)}
                      >
                        <input
                          id="focused-chat-input"
                          name="focusedChat"
                          type="text"
                          aria-label={`Message ${effectiveReplyVillager.name}`}
                          value={activeDraft}
                          maxLength={MAX_CHAT_LENGTH}
                          placeholder={`Message ${effectiveReplyVillager.name}...`}
                          onChange={(e) =>
                            setChatDrafts((prev) => ({
                              ...prev,
                              [effectiveReplyVillager.id]: e.target.value,
                            }))
                          }
                          disabled={chatSending}
                        />
                        <button className="btn primary" type="submit" disabled={chatSending}>
                          {chatSending ? '...' : 'Send'}
                        </button>
                      </form>
                      {activeFeedback && (
                        <p
                          className={
                            activeFeedback.tone === 'info' ? 'chat-feedback info' : 'chat-feedback'
                          }
                          role="status"
                        >
                          {activeFeedback.text}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <div className="thread-inbox-view">
                  <div className="inbox-section">
                    <div className="chat-search-row">
                      <input
                        type="search"
                        aria-label="Search conversations"
                        placeholder="Search chats by keyword or name..."
                        value={chatSearchQuery}
                        onChange={(e) => setChatSearchQuery(e.target.value)}
                      />
                      {participantFilter !== 'all' && participantFilter !== 'player' && (
                        <>
                          <button
                            type="button"
                            className="btn-xs live-call-btn"
                            onClick={() => startLiveConversation([participantFilter])}
                          >
                            🎙️ Live
                          </button>
                          <button
                            type="button"
                            className="btn-xs active"
                            onClick={() => startDirectChatWith(participantFilter)}
                          >
                            💬 Chat
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        className={groupPickerOpen ? 'btn-xs active' : 'btn-xs'}
                        title="Start a live group voice conversation (up to 3 villagers + Rowan)"
                        onClick={() => setGroupPickerOpen((prev) => !prev)}
                      >
                        👥 Group Live
                      </button>
                      {chatSearchQuery && (
                        <button
                          type="button"
                          className="btn-xs"
                          onClick={() => setChatSearchQuery('')}
                        >
                          Clear
                        </button>
                      )}
                    </div>
                    <div className="filter-pills">
                      <button
                        type="button"
                        className={participantFilter === 'all' ? 'chip selected' : 'chip'}
                        onClick={() => setParticipantFilter('all')}
                      >
                        All ({allThreads.length})
                      </button>
                      <button
                        type="button"
                        className={participantFilter === 'player' ? 'chip selected' : 'chip'}
                        onClick={() => setParticipantFilter('player')}
                      >
                        ⭐ Rowan
                      </button>
                      {villagers.map((v) => (
                        <button
                          key={v.id}
                          type="button"
                          className={participantFilter === v.id ? 'chip selected' : 'chip'}
                          style={{ borderColor: v.accentColor }}
                          onClick={() => setParticipantFilter(v.id)}
                        >
                          {v.name}
                        </button>
                      ))}
                    </div>
                  </div>

                  {groupPickerOpen && (
                    <div className="group-picker-panel">
                      <div className="row-between">
                        <strong>👥 Start Group Live (pick 2–3 villagers)</strong>
                        <button
                          type="button"
                          className="btn-xs primary"
                          disabled={groupSelectedIds.length < 2}
                          onClick={() => startLiveConversation(groupSelectedIds)}
                        >
                          🎙️ Start ({groupSelectedIds.length}/3)
                        </button>
                      </div>
                      {activeGatherings.length > 0 && (
                        <div className="filter-pills" style={{ marginTop: '0.35rem' }}>
                          {activeGatherings.map(({ event, present }) => (
                            <button
                              key={event.eventId}
                              type="button"
                              className="btn-xs live-call-btn"
                              onClick={() => startLiveConversation(present.map((v) => v.id))}
                            >
                              Join {event.title.slice(0, 26)} ({present.map((v) => v.name).join(', ')})
                            </button>
                          ))}
                        </div>
                      )}
                      <div className="filter-pills" style={{ marginTop: '0.35rem' }}>
                        {[...villagers]
                          .sort((a, b) => {
                            if (!playerPos) return a.name.localeCompare(b.name);
                            return manhattanDistance(playerPos, a.position) - manhattanDistance(playerPos, b.position);
                          })
                          .map((v) => {
                            const selected = groupSelectedIds.includes(v.id);
                            const dist = playerPos ? manhattanDistance(playerPos, v.position) : null;
                            return (
                              <button
                                key={v.id}
                                type="button"
                                className={selected ? 'chip selected' : 'chip'}
                                style={{ borderColor: v.accentColor }}
                                onClick={() =>
                                  setGroupSelectedIds((prev) =>
                                    prev.includes(v.id)
                                      ? prev.filter((x) => x !== v.id)
                                      : prev.length < 3
                                        ? [...prev, v.id]
                                        : prev,
                                  )
                                }
                              >
                                {selected ? '✓ ' : ''}
                                {v.name}
                                {dist !== null ? ` (${dist}t)` : ''}
                              </button>
                            );
                          })}
                      </div>
                    </div>
                  )}

                  <div className="inbox-list">
                    <h3>
                      {participantFilter === 'all'
                        ? 'All Village Conversations'
                        : `Conversations with ${villagerNameById.get(participantFilter) ?? participantFilter}`}
                    </h3>
                    {filteredThreads.length === 0 ? (
                      <div className="empty-thread">
                        <p className="muted">
                          No conversations match this filter yet. Click a villager button above to
                          start chatting!
                        </p>
                      </div>
                    ) : (
                      filteredThreads.map((thread) => {
                        return (
                          <button
                            key={thread.threadId}
                            type="button"
                            className={thread.isLive ? 'thread-card live' : 'thread-card'}
                            onClick={() => focusThread(thread.threadId)}
                          >
                            <div className="thread-card-top">
                              <span className="thread-card-names">
                                {thread.participantIds.map((pid, idx) => {
                                  const vObj = villagerById.get(pid);
                                  return (
                                    <React.Fragment key={pid}>
                                      {idx > 0 && (thread.isGroup ? ' · ' : ' ↔ ')}
                                      <span
                                        className="person-dot"
                                        style={{ background: vObj?.accentColor ?? '#22d3ee' }}
                                      />
                                      {villagerNameById.get(pid) ?? pid}
                                    </React.Fragment>
                                  );
                                })}
                                {thread.isGroup && <span className="tier-tag">👥</span>}
                                {thread.isLive && <span className="live-badge">LIVE</span>}
                              </span>
                              <span className="time">
                                {formatGameClock(thread.lastGameMinute)} • {thread.turnCount} msg
                                {thread.turnCount === 1 ? '' : 's'}
                              </span>
                            </div>
                            <p className="thread-preview">
                              <strong>{thread.lastTurn.speakerName}:</strong> {thread.lastTurn.text}
                            </p>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              )}
            </section>
          )}

          {/* TAB 2: DECLUTTERED VILLAGER PROFILE, 2-TIER OBJECTIVES & SUB-TABS */}
          {activeTab === 'inspector' && (
            <>
              <div className="roster-strip">
                {villagers.map((v) => (
                  <button
                    key={v.id}
                    className={v.id === state.selectedVillagerId ? 'chip selected' : 'chip'}
                    style={{ borderColor: v.accentColor }}
                    aria-pressed={v.id === state.selectedVillagerId}
                    onClick={() => {
                      dispatch({ type: 'SELECT_VILLAGER', villagerId: v.id });
                      setShowAllMemories(false);
                    }}
                  >
                    {v.name}
                  </button>
                ))}
              </div>

              {selectedVillager && (
                <section className="inspector-card scrollable-card">
                  <div className="inspector-head">
                    <h2>
                      {selectedVillager.name} <span className="role">({selectedVillager.role})</span>
                    </h2>
                    <div className="row-gap-tight">
                      <span className="gold-pill-sm">💰 {selectedVillager.gold ?? 80}g</span>
                      <span className="gold-pill-sm" title="Village Reputation (0–100)">
                        ⭐ {selectedVillager.reputation ?? 50}
                      </span>
                      {selectedVillager.craftMasteryTier && (
                        <span
                          className="gold-pill-sm"
                          title={`Craft Mastery XP: ${selectedVillager.craftXp ?? 0}`}
                        >
                          🔨 {selectedVillager.craftMasteryTier}
                        </span>
                      )}
                      {selectedVillager.shopCondition !== undefined && selectedVillager.shopCondition < 80 && (
                        <span className="gold-pill-sm" title="Workshop Condition (0–100; <50 reduces output to 1)">
                          🏪 {selectedVillager.shopCondition}%
                        </span>
                      )}
                      {selectedVillager.clothingWear !== undefined && selectedVillager.clothingWear < 60 && (
                        <span className="gold-pill-sm" title="Clothing/Gear Condition (0–100; repaired with Linen Cloak)">
                          🧣 {selectedVillager.clothingWear}%
                        </span>
                      )}
                      <span className="mood">{selectedVillager.mood}</span>
                      <button
                        type="button"
                        className="btn-xs live-call-btn"
                        title="Start unlimited Gemini Live voice & text conversation"
                        onClick={() => startLiveConversation([selectedVillager.id])}
                      >
                        🎙️ Live
                      </button>
                      <button
                        type="button"
                        className="btn-xs active"
                        onClick={() => startDirectChatWith(selectedVillager.id)}
                      >
                        💬 Chat
                      </button>
                      {!state.snapshot?.steward && (
                        <button
                          type="button"
                          className="btn-xs"
                          title="Endorse for Day 5 Village Steward Election"
                          onClick={() => void endorseSteward(selectedVillager.id)}
                        >
                          👑 Endorse
                        </button>
                      )}
                    </div>
                  </div>
                  <p className="activity-line">
                    <strong>Now:</strong> {selectedVillager.activityLabel} (
                    {zoneNameById.get(selectedVillager.currentZone) ?? selectedVillager.currentZone})
                  </p>
                  {(selectedVillager.emotionDrivers?.length ?? 0) > 0 && (
                    <p className="muted">
                      <strong>Mood Drivers ({selectedVillager.emotionValence ?? 0}):</strong>{' '}
                      {selectedVillager.emotionDrivers!.join(' • ')}
                    </p>
                  )}

                  {selectedVillager.needs && (
                    <div className="needs-grid">
                      {(
                        [
                          ['Energy', selectedVillager.needs.energy],
                          ['Hunger', selectedVillager.needs.hunger],
                          ['Social', selectedVillager.needs.social],
                          ['Inspire', selectedVillager.needs.inspiration],
                        ] as const
                      ).map(([label, val]) => (
                        <div key={label} className="need-bar">
                          <span>
                            {label} <strong>{val}</strong>
                          </span>
                          <div className="bar-track">
                            <div className="bar-fill" style={{ width: `${val}%` }} />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* 2-Tier Interests & Personal Objectives (CORE + EMERGENT) */}
                  {(selectedVillager.wants?.length ?? 0) > 0 && (
                    <div className="wants-box">
                      <h3>🎯 Objectives (Core &amp; Emergent)</h3>
                      <div className="stack-list">
                        {selectedVillager.wants!.slice(0, 4).map((w) => (
                          <div key={w.wantId} className="want-item">
                            <div className="row-between">
                              <span>
                                <span
                                  className={
                                    w.tier === 'CORE' ? 'tier-tag core' : 'tier-tag emergent'
                                  }
                                >
                                  {w.tier}
                                </span>{' '}
                                {w.title}
                              </span>
                              <span
                                className={
                                  w.status === 'FRUSTRATED'
                                    ? 'belief-tag debunked'
                                    : w.status === 'SATISFIED'
                                      ? 'belief-tag verified'
                                      : 'mood'
                                }
                              >
                                {w.satisfaction}%
                              </span>
                            </div>
                            <div className="bar-track">
                              <div className="bar-fill" style={{ width: `${w.satisfaction}%` }} />
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Clean Sub-Tab Switcher to eliminate vertical clutter */}
                  <div className="subtab-strip">
                    <button
                      type="button"
                      className={villagerSubTab === 'plan' ? 'btn-xs active' : 'btn-xs'}
                      onClick={() => setVillagerSubTab('plan')}
                    >
                      📅 Plan &amp; Stock
                    </button>
                    <button
                      type="button"
                      className={villagerSubTab === 'bonds' ? 'btn-xs active' : 'btn-xs'}
                      onClick={() => setVillagerSubTab('bonds')}
                    >
                      🤝 Bonds &amp; Gift
                    </button>
                    <button
                      type="button"
                      className={villagerSubTab === 'mind' ? 'btn-xs active' : 'btn-xs'}
                      onClick={() => setVillagerSubTab('mind')}
                    >
                      🧠 Mind
                    </button>
                  </div>

                  {villagerSubTab === 'plan' && (
                    <>
                      {selectedVillager.inventory &&
                        Object.keys(selectedVillager.inventory).length > 0 && (
                          <div className="inv-chips">
                            {Object.entries(selectedVillager.inventory).map(([iid, qty]) => {
                              const spec = itemNameById.get(iid);
                              return (
                                <span key={iid} className="sched-item">
                                  {spec?.icon ?? '📦'} {spec?.name ?? iid} ×{qty}
                                </span>
                              );
                            })}
                          </div>
                        )}
                      {selectedVillager.schedule.length > 0 && (
                        <div className="schedule-strip">
                          <h3>Daily Schedule</h3>
                          <ul>
                            {selectedVillager.schedule.map((block) => {
                              const isActive =
                                currentMinute >= block.startMinute &&
                                currentMinute < block.endMinute;
                              const itemClass = [
                                'sched-item',
                                isActive ? 'active' : '',
                                block.isAdapted ? 'adapted' : '',
                              ]
                                .filter(Boolean)
                                .join(' ');
                              return (
                                <li
                                  key={`${block.startMinute}-${block.endMinute}-${block.zoneId}`}
                                  className={itemClass}
                                  title={block.reason ?? block.description}
                                >
                                  <span className="mem-meta">
                                    {formatGameClock(block.startMinute)}–
                                    {formatGameClock(block.endMinute)}
                                  </span>{' '}
                                  <span>{zoneNameById.get(block.zoneId) ?? block.zoneId}</span>
                                  {block.isAdapted && <span className="adapted-tag">Adapted</span>}
                                </li>
                              );
                            })}
                          </ul>
                        </div>
                      )}
                    </>
                  )}

                  {villagerSubTab === 'bonds' && (
                    <>
                      <div className="gift-row">
                        <select
                          aria-label="Select gift item"
                          value={selectedGiftItem}
                          onChange={(e) => setSelectedGiftItem(e.target.value)}
                        >
                          {itemCatalog.map((item) => (
                            <option key={item.itemId} value={item.itemId}>
                              {item.icon} {item.name} ({playerInv[item.itemId] ?? 0})
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="btn"
                          disabled={(playerInv[selectedGiftItem] ?? 0) <= 0}
                          onClick={() => void giveGift()}
                        >
                          🎁 Gift
                        </button>
                      </div>
                      {chatFeedbackById[selectedVillager.id] && (
                        <p
                          className={
                            chatFeedbackById[selectedVillager.id]?.tone === 'info'
                              ? 'chat-feedback info'
                              : 'chat-feedback'
                          }
                          role="status"
                        >
                          {chatFeedbackById[selectedVillager.id]?.text}
                        </p>
                      )}
                      {selectedRelationships.length > 0 && (
                        <div className="schedule-strip">
                          <h3>Relationships ({selectedRelationships.length})</h3>
                          <ul className="rel-list">
                            {selectedRelationships.map((r) => {
                              const view = formatRelationshipView(r, selectedVillager.id);
                              const itemClass = view.severityClass
                                ? `sched-item ${view.severityClass}`
                                : 'sched-item';
                              return (
                                <li
                                  key={`${r.sourceId}-${r.targetId}`}
                                  className={itemClass}
                                  title={view.tooltip}
                                >
                                  <strong>{villagerNameById.get(view.otherId) ?? view.otherId}</strong> •{' '}
                                  {view.myLabel}
                                  {view.archetype && view.archetype !== view.myLabel ? ` · ${view.archetype}` : ''} (
                                  {view.affText} / {view.trustText})
                                  {view.hiddenBadge && (
                                    <span className="hidden-grudge-badge" title={view.hiddenTitle ?? ''}>
                                      {view.hiddenBadge}
                                    </span>
                                  )}
                                </li>
                              );
                            })}
                          </ul>
                        </div>
                      )}
                    </>
                  )}

                  {villagerSubTab === 'mind' && (() => {
                    const vid = selectedVillager.id;
                    const repScore = selectedVillager.reputation ?? 50;
                    const myAlliances = (state.snapshot?.alliances ?? []).filter((a) =>
                      a.memberIds.includes(vid),
                    );
                    const myStances = (state.snapshot?.conflicts ?? [])
                      .filter(
                        (c) =>
                          (c.status === 'ACTIVE' || c.status === 'ESCALATING') &&
                          (c.sideAIds.includes(vid) || c.sideBIds.includes(vid)),
                      )
                      .slice(0, 3);
                    const myCredits = (state.snapshot?.tradeCredits ?? []).filter(
                      (tc) => tc.status === 'ACTIVE' && (tc.buyerId === vid || tc.sellerId === vid),
                    );
                    const myLoans = (state.snapshot?.communityLoans ?? []).filter(
                      (ln) => ln.status === 'ACTIVE' && (ln.borrowerId === vid || ln.lenderId === vid),
                    );
                    const coreList = [...(selectedVillager.coreMemories ?? [])].reverse().slice(0, 4);
                    const filteredMems = filterAndSortMemories(
                      memories,
                      selectedVillager.coreMemories,
                      memoryFilter,
                    );
                    const visibleMems = showAllMemories ? filteredMems : filteredMems.slice(0, 5);
                    const sortedBeliefs = [...(selectedVillager.beliefs ?? [])].sort(
                      (a, b) => b.day - a.day || b.confidence - a.confidence,
                    );
                    const visibleBeliefs = showAllBeliefs ? sortedBeliefs : sortedBeliefs.slice(0, 4);
                    const gossipItems = dedupeGossip(selectedVillager.knownGossip, 3);

                    return (
                      <div className="mind-panel">
                        {/* 1. Compact Identity, Standing & Active Stances */}
                        <div className="mind-chips">
                          <span className="sched-item" title="Village credibility & reputation">
                            ⭐ {repScore}/100 · {credibilityTier(repScore)}
                          </span>
                          {(selectedVillager.coreInterests ?? []).map((ci, i) => (
                            <span key={`ci-${i}`} className="sched-item" title="Core interest">
                              ✦ {ci}
                            </span>
                          ))}
                          {myAlliances.map((al) => (
                            <span
                              key={al.allianceId}
                              className="sched-item"
                              title={`Coalition with ${al.memberIds.map((m) => villagerNameById.get(m) ?? m).join(', ')}`}
                            >
                              🛡️ {al.name}
                            </span>
                          ))}
                          {myStances.map((cf) => {
                            const sideLbl = cf.sideAIds.includes(vid) ? cf.sideALabel : cf.sideBLabel;
                            return (
                              <span
                                key={cf.conflictId}
                                className={cf.isOpenConflict ? 'sched-item hostile' : 'sched-item rival'}
                                title={`${cf.title} — backing: ${sideLbl} (tension ${cf.tension}/100)`}
                              >
                                ⚔️ {cf.title.slice(0, 26)}
                                {cf.title.length > 26 ? '…' : ''} ({cf.tension}%)
                              </span>
                            );
                          })}
                        </div>

                        {/* 2. Active Trade Credit Tabs & Community Loans */}
                        {(myCredits.length > 0 || myLoans.length > 0) && (
                          <div className="schedule-strip">
                            <h3>Active Tabs &amp; Loans</h3>
                            <ul className="mind-compact-list">
                              {myCredits.map((tc) => {
                                const isDebtor = tc.buyerId === vid;
                                const other = villagerNameById.get(isDebtor ? tc.sellerId : tc.buyerId) ?? (isDebtor ? tc.sellerId : tc.buyerId);
                                const itemSpec = itemNameById.get(tc.itemId);
                                return (
                                  <li key={tc.creditId} className={isDebtor ? 'sched-item rival' : 'sched-item'}>
                                    🧾 {isDebtor ? `Owes ${other}` : `${other} owes`} <strong>{tc.amountGold}g</strong>{' '}
                                    <span className="muted">
                                      ({tc.quantity}× {itemSpec?.name ?? tc.itemId} · due D{tc.dueDay})
                                    </span>
                                  </li>
                                );
                              })}
                              {myLoans.map((ln) => {
                                const isBorrower = ln.borrowerId === vid;
                                const other = villagerNameById.get(isBorrower ? ln.lenderId : ln.borrowerId) ?? (isBorrower ? ln.lenderId : ln.borrowerId);
                                return (
                                  <li key={ln.loanId} className={isBorrower ? 'sched-item rival' : 'sched-item'}>
                                    🤝 {isBorrower ? `Loan from ${other}` : `Lent to ${other}`}:{' '}
                                    <strong>{ln.amountGold + (ln.interestGold ?? 0)}g</strong>{' '}
                                    <span className="muted">(D{ln.issuedDay})</span>
                                  </li>
                                );
                              })}
                            </ul>
                          </div>
                        )}

                        {/* 3. Pinned Core Long-Term Memories */}
                        {coreList.length > 0 && (
                          <div className="schedule-strip">
                            <h3>Core Memories</h3>
                            <ul className="mind-compact-list">
                              {coreList.map((cm, idx) => (
                                <li key={`cm-${idx}`} className="sched-item">
                                  🧠 {cm}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {/* 4. Upgraded Memory Highlights (filterable, hides routine chitchat by default) */}
                        <div className="memories mind-memories">
                          <div className="row-between">
                            <h3>Memory Highlights</h3>
                            <div className="mind-filter-row" role="group" aria-label="Memory filter">
                              {(['highlights', 'all', 'chats'] as const).map((mode) => (
                                <button
                                  key={mode}
                                  type="button"
                                  className={memoryFilter === mode ? 'btn-xs active' : 'btn-xs'}
                                  onClick={() => {
                                    setMemoryFilter(mode);
                                    setShowAllMemories(false);
                                  }}
                                >
                                  {mode === 'highlights' ? 'Highlights' : mode === 'all' ? 'All' : 'Chats'}
                                </button>
                              ))}
                            </div>
                          </div>
                          {filteredMems.length === 0 ? (
                            <p className="muted">
                              {memoryFilter === 'highlights'
                                ? 'No major milestones yet (switch to All or Chats to see routine talk).'
                                : 'No memories in this view yet.'}
                            </p>
                          ) : (
                            <ul>
                              {visibleMems.map((m) => {
                                const isChat = m.kind === 'CONVERSATION';
                                const chatFmt = isChat ? formatChatMemoryTitle(m.summary, selectedVillager.name) : null;
                                const isExpanded = Boolean(expandedChatMemIds[m.memoryId]);
                                const kindCls =
                                  m.kind === 'REFLECTION'
                                    ? 'belief-tag verified'
                                    : m.kind === 'OBSERVATION'
                                      ? 'belief-tag rumor'
                                      : 'mem-kind-chat';
                                return (
                                  <li key={m.memoryId} className="mind-mem-row">
                                    <span className={kindCls}>{memoryKindLabel(m.kind)}</span>{' '}
                                    <span className="mem-meta">
                                      D{m.gameDay} {formatGameClock(m.gameMinute)}
                                    </span>{' '}
                                    <span className="mem-imp" title={`Importance ${m.importance}/10`}>
                                      ★{m.importance}
                                    </span>{' '}
                                    {isChat && chatFmt ? (
                                      <>
                                        <span>{chatFmt.headline}</span>{' '}
                                        {chatFmt.snippet !== chatFmt.headline && (
                                          <button
                                            type="button"
                                            className="btn-link"
                                            onClick={() =>
                                              setExpandedChatMemIds((prev) => ({
                                                ...prev,
                                                [m.memoryId]: !prev[m.memoryId],
                                              }))
                                            }
                                          >
                                            {isExpanded ? 'hide' : 'quote'}
                                          </button>
                                        )}
                                        {isExpanded && <div className="mind-sub">{chatFmt.snippet}</div>}
                                      </>
                                    ) : (
                                      <span>{m.summary}</span>
                                    )}
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                          {filteredMems.length > 5 && (
                            <button
                              type="button"
                              className="btn-link"
                              onClick={() => setShowAllMemories((prev) => !prev)}
                            >
                              {showAllMemories ? 'Show less' : `Show all (${filteredMems.length})`}
                            </button>
                          )}
                        </div>

                        {/* 5. Upgraded Fresh Beliefs & Rumors (source, confidence, age) */}
                        {sortedBeliefs.length > 0 && (
                          <div className="schedule-strip">
                            <div className="row-between">
                              <h3>Fresh Beliefs &amp; Rumors ({sortedBeliefs.length})</h3>
                              {sortedBeliefs.length > 4 && (
                                <button
                                  type="button"
                                  className="btn-link"
                                  onClick={() => setShowAllBeliefs((prev) => !prev)}
                                >
                                  {showAllBeliefs ? 'Show less' : `Show all`}
                                </button>
                              )}
                            </div>
                            <ul className="mind-compact-list">
                              {visibleBeliefs.map((b) => {
                                const srcName = villagerNameById.get(b.source) ?? b.source;
                                const pct = Math.round((b.confidence ?? 0.5) * 100);
                                return (
                                  <li key={b.beliefId} className="sched-item">
                                    <span
                                      className={
                                        b.debunked
                                          ? 'belief-tag debunked'
                                          : b.verified
                                            ? 'belief-tag verified'
                                            : 'belief-tag rumor'
                                      }
                                    >
                                      {b.debunked ? 'Debunked' : b.verified ? 'Verified' : 'Rumor'}
                                    </span>{' '}
                                    {b.claim}
                                    <div className="mind-sub">
                                      from {srcName} · {pct}% conf · D{b.day}
                                    </div>
                                  </li>
                                );
                              })}
                            </ul>
                          </div>
                        )}

                        {/* 6. Collapsible Recent Notes & Gossip */}
                        {gossipItems.length > 0 && (
                          <div className="schedule-strip">
                            <div className="row-between">
                              <h3>Recent Notes &amp; Gossip ({gossipItems.length})</h3>
                              <button
                                type="button"
                                className="btn-link"
                                onClick={() => setShowGossip((prev) => !prev)}
                              >
                                {showGossip ? 'Hide' : 'Show'}
                              </button>
                            </div>
                            {showGossip && (
                              <ul className="mind-compact-list">
                                {gossipItems.map((g, idx) => (
                                  <li key={`g-${idx}`} className="sched-item">
                                    {g}
                                  </li>
                                ))}
                              </ul>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </section>
              )}
            </>
          )}

          {/* TAB 3: ORGANIZED VILLAGE HUB (MARKET | CONFLICTS | QUESTS | DIRECTOR) */}
          {activeTab === 'village' && (
            <section className="inspector-card scrollable-card">
              <div className="subtab-strip four-cols">
                <button
                  type="button"
                  className={villageSubTab === 'market' ? 'btn-xs active' : 'btn-xs'}
                  onClick={() => setVillageSubTab('market')}
                >
                  💰 Market
                </button>
                <button
                  type="button"
                  className={villageSubTab === 'conflicts' ? 'btn-xs active' : 'btn-xs'}
                  onClick={() => setVillageSubTab('conflicts')}
                >
                  ⚖️ Conflicts ({activeConflictCount})
                </button>
                <button
                  type="button"
                  className={villageSubTab === 'quests' ? 'btn-xs active' : 'btn-xs'}
                  onClick={() => setVillageSubTab('quests')}
                >
                  📜 Quests
                </button>
                <button
                  type="button"
                  className={villageSubTab === 'director' ? 'btn-xs active' : 'btn-xs'}
                  onClick={() => setVillageSubTab('director')}
                >
                  🎬 Director
                </button>
              </div>

              {villageSubTab === 'market' && (
                <>
                  <div className="row-between">
                    <h3>Live Village Market</h3>
                    <span
                      className="muted"
                      title={`Exports: +${market?.totalExternalExportsGold ?? 0}g | Imports: -${market?.totalExternalImportsGold ?? 0}g | Tax: ${market?.totalTaxCollectedGold ?? 0}g${(market?.totalExternalSinksGold ?? 0) > 0 ? ` | Legacy Sinks: -${market?.totalExternalSinksGold}g` : ''}`}
                    >
                      Vol: {market?.totalVolumeGold ?? 0}g • Idx:{' '}
                      {(market?.inflationIndex ?? 1).toFixed(2)}× • Treasury:{' '}
                      {market?.treasuryGold ?? 20}g • M1: {market?.totalMoneySupplyGold ?? 1045}g
                    </span>
                  </div>
                  <div className="market-grid">
                    {itemCatalog.map((item) => {
                      const q = market?.prices?.[item.itemId];
                      const trendClass =
                        q?.trend === 'RISING'
                          ? 'trend-up'
                          : q?.trend === 'FALLING'
                            ? 'trend-down'
                            : 'muted';
                      const trendSymbol =
                        q?.trend === 'RISING' ? '▲' : q?.trend === 'FALLING' ? '▼' : '•';
                      return (
                        <div key={item.itemId} className="market-row">
                          <span>
                            {item.icon} <strong>{item.name}</strong>
                          </span>
                          <span className="row-gap-tight">
                            <strong>{q?.currentPrice ?? 10}g</strong>
                            <span className={trendClass}>{trendSymbol}</span>
                            <span className="muted">sup {q?.villageSupply ?? 0}</span>
                          </span>
                        </div>
                      );
                    })}
                  </div>

                  <h3 className="section-gap">Buy / Sell with Villagers (Wallet: {playerGold}g)</h3>
                  <div className="stack-form">
                    <div className="row-gap">
                      <select
                        aria-label="Trade villager"
                        value={tradeVillagerId}
                        onChange={(e) => setTradeVillagerId(e.target.value)}
                      >
                        {villagers.map((v) => (
                          <option key={v.id} value={v.id}>
                            {v.name} ({v.gold ?? 80}g)
                          </option>
                        ))}
                      </select>
                      <select
                        aria-label="Trade item"
                        value={tradeItemId}
                        onChange={(e) => setTradeItemId(e.target.value)}
                      >
                        {itemCatalog.map((item) => (
                          <option key={item.itemId} value={item.itemId}>
                            {item.icon} {item.name} ({market?.prices?.[item.itemId]?.currentPrice ?? 10}g)
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="row-gap">
                      <button
                        type="button"
                        className="btn primary"
                        onClick={() => void submitMarketTrade('buy')}
                      >
                        🛒 Buy 1
                      </button>
                      <button
                        type="button"
                        className="btn"
                        onClick={() => void submitMarketTrade('sell')}
                      >
                        💵 Sell 1 ({playerInv[tradeItemId] ?? 0} owned)
                      </button>
                    </div>
                  </div>

                  {(market?.activeModifiers?.length ?? 0) > 0 && (
                    <div className="stack-list">
                      {market!.activeModifiers!.slice(0, 4).map((m, idx) => (
                        <div key={idx} className="turn">
                          <span>{m}</span>
                        </div>
                      ))}
                    </div>
                  )}

                  <h3 className="section-gap">Recent Trade Ledger</h3>
                  <div className="stack-list">
                    {(market?.tradeLedger?.length ?? 0) === 0 ? (
                      <p className="muted">No coin transactions yet — trades appear here live.</p>
                    ) : (
                      [...(market?.tradeLedger ?? [])]
                        .reverse()
                        .slice(0, 8)
                        .map((tx) => (
                          <div key={tx.txId} className="turn">
                            <div className="row-between">
                              <strong>
                                {villagerNameById.get(tx.buyerId) ?? tx.buyerId} ←{' '}
                                {villagerNameById.get(tx.sellerId) ?? tx.sellerId}
                              </strong>
                              <span className="gold-pill-sm">{tx.totalGold}g</span>
                            </div>
                            <span className="muted">
                              D{tx.day} {formatGameClock(tx.gameMinute)} • {tx.quantity}×{' '}
                              {itemNameById.get(tx.itemId)?.name ?? tx.itemId} ({tx.kind})
                            </span>
                          </div>
                        ))
                    )}
                  </div>
                </>
              )}

              {villageSubTab === 'conflicts' && (
                <>
                  {state.snapshot?.steward && (
                    <div className="turn">
                      <div className="row-between">
                        <strong>👑 Village Steward: {state.snapshot.steward.stewardName}</strong>
                        <span className="belief-tag verified">Day {state.snapshot.steward.electedDay} Term</span>
                      </div>
                      <p>
                        <strong>{state.snapshot.steward.policyTitle}:</strong>{' '}
                        {state.snapshot.steward.policyEffect}
                      </p>
                    </div>
                  )}
                  {state.snapshot?.harvestFair && (
                    <div className="turn">
                      <div className="row-between">
                        <strong>🏅 Day {state.snapshot.harvestFair.day} Harvest Fair Champions</strong>
                        <span className="belief-tag verified">Blue Ribbon</span>
                      </div>
                      <p>{state.snapshot.harvestFair.summary}</p>
                    </div>
                  )}
                  {(state.snapshot?.communityLoans?.length ?? 0) > 0 && (
                    <div className="turn">
                      <strong>🤝 Cooperative Micro-Loans</strong>
                      {state.snapshot!.communityLoans!.slice(-3).map((ln) => (
                        <div key={ln.loanId} className="muted">
                          {villagerNameById.get(ln.lenderId) ?? ln.lenderId} →{' '}
                          {villagerNameById.get(ln.borrowerId) ?? ln.borrowerId} ({ln.amountGold}g • {ln.status})
                        </div>
                      ))}
                    </div>
                  )}
                  {(state.snapshot?.alliances?.length ?? 0) > 0 && (
                    <>
                      <h3>🤝 Active Village Coalitions</h3>
                      <div className="stack-list">
                        {state.snapshot!.alliances!.map((al) => (
                          <div key={al.allianceId} className="turn">
                            <div className="row-between">
                              <strong>{al.name}</strong>
                              <span className="belief-tag verified">-{al.discountPct}% Ally Trade</span>
                            </div>
                            <span className="muted">
                              Members: {al.memberIds.map((m) => villagerNameById.get(m) ?? m).join(', ')} •{' '}
                              {al.sharedCause}
                            </span>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                  <h3>Active &amp; Emergent Village Disputes</h3>
                  <div className="stack-list">
                    {conflicts.map((c) => (
                      <div key={c.conflictId} className="turn conflict-card">
                        <div className="row-between">
                          <span>
                            <span
                              className={
                                c.scope === 'MAJOR' ? 'tier-tag core' : 'tier-tag emergent'
                              }
                            >
                              {c.scope}
                            </span>{' '}
                            <strong>{c.title}</strong>
                          </span>
                          <span
                            className={
                              c.isOpenConflict || c.status === 'ESCALATING'
                                ? 'belief-tag debunked'
                                : c.status === 'COMPROMISED' || c.status === 'RESOLVED'
                                  ? 'belief-tag verified'
                                  : 'belief-tag rumor'
                            }
                          >
                            {c.isOpenConflict ? '🚨 OPEN CONFLICT' : c.status} • {c.tension}%
                          </span>
                        </div>
                        <div className="bar-track">
                          <div
                            className={c.tension >= 65 ? 'bar-fill danger' : 'bar-fill'}
                            style={{ width: `${c.tension}%` }}
                          />
                        </div>
                        <p>{c.description}</p>
                        <div className="conflict-sides">
                          <span>
                            <strong>A ({c.sideALabel}):</strong>{' '}
                            {c.sideAIds.map((id) => villagerNameById.get(id) ?? id).join(', ') || 'None'}
                          </span>
                          <span>
                            <strong>B ({c.sideBLabel}):</strong>{' '}
                            {c.sideBIds.map((id) => villagerNameById.get(id) ?? id).join(', ') || 'None'}
                          </span>
                        </div>
                        {c.policyEffect && (
                          <p className="muted">
                            <strong>🏛️ Policy ({c.winningSide?.toUpperCase() ?? 'COUNCIL'}):</strong>{' '}
                            {c.policyCode && (
                              <span
                                className={`belief-tag ${
                                  c.policyExpiresDay != null && (state.snapshot?.day ?? 1) > c.policyExpiresDay
                                    ? 'unverified'
                                    : 'verified'
                                }`}
                              >
                                {c.policyCode}
                                {c.policyExpiresDay != null
                                  ? (state.snapshot?.day ?? 1) > c.policyExpiresDay
                                    ? ' · expired'
                                    : ` · until D${c.policyExpiresDay}`
                                  : ''}
                              </span>
                            )}{' '}
                            {c.policyEffect}
                          </p>
                        )}
                        {c.voteTallies && Object.keys(c.voteTallies).length > 0 && (
                          <p className="muted">
                            <strong>Votes:</strong> A {c.voteTallies.side_a ?? 0} • B {c.voteTallies.side_b ?? 0} •
                            Compromise {c.voteTallies.compromise ?? 0}
                          </p>
                        )}
                        {(c.activeConsequences?.length ?? 0) > 0 && (
                          <p className="muted">{c.activeConsequences!.join(' | ')}</p>
                        )}
                        {c.resolutionNote && <p className="muted">Note: {c.resolutionNote}</p>}
                        {c.status !== 'RESOLVED' && (
                          <div className="stack-form">
                            <input
                              type="text"
                              placeholder="Call Town Vote or lobby reason..."
                              value={mediationNotes[c.conflictId] ?? ''}
                              onChange={(e) =>
                                setMediationNotes((prev) => ({
                                  ...prev,
                                  [c.conflictId]: e.target.value,
                                }))
                              }
                            />
                            <div className="row-gap">
                              <button
                                type="button"
                                className="btn primary"
                                onClick={() => void mediateConflict(c.conflictId, 'compromise')}
                              >
                                🏛️ Town Vote
                              </button>
                              <button
                                type="button"
                                className="btn-xs"
                                onClick={() => void mediateConflict(c.conflictId, 'side_a')}
                              >
                                📣 Lobby A
                              </button>
                              <button
                                type="button"
                                className="btn-xs"
                                onClick={() => void mediateConflict(c.conflictId, 'side_b')}
                              >
                                📣 Lobby B
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </>
              )}

              {villageSubTab === 'quests' && (
                <>
                  <h3>
                    Your Bag ({playerGold}g •{' '}
                    {zoneNameById.get(state.snapshot?.playerAvatar?.currentZone ?? 'town_square')})
                  </h3>
                  <div className="inv-chips">
                    {Object.entries(playerInv).length === 0 ? (
                      <span className="muted">Inventory empty</span>
                    ) : (
                      Object.entries(playerInv).map(([id, qty]) => {
                        const spec = itemNameById.get(id);
                        return (
                          <span key={id} className="sched-item">
                            {spec?.icon ?? '📦'} {spec?.name ?? id} ×{qty}
                          </span>
                        );
                      })
                    )}
                  </div>
                  {projects.length > 0 && (
                    <>
                      <h3 className="section-gap">🏗️ Cooperative Guild Projects</h3>
                      <div className="stack-list">
                        {projects.map((p) => {
                          const pct = Math.min(
                            100,
                            Math.round((p.progressPoints / Math.max(1, p.targetPoints)) * 100),
                          );
                          const matchingItem = p.requiredItems.find(
                            (iid) => (playerInv[iid] ?? 0) > 0,
                          );
                          return (
                            <div key={p.projectId} className="turn">
                              <div className="row-between">
                                <strong>{p.title}</strong>
                                <span
                                  className={
                                    p.status === 'COMPLETED' ? 'belief-tag verified' : 'mood'
                                  }
                                >
                                  {p.progressPoints}/{p.targetPoints} ({p.status})
                                </span>
                              </div>
                              <div className="bar-track">
                                <div className="bar-fill" style={{ width: `${pct}%` }} />
                              </div>
                              <p>{p.description}</p>
                              <span className="muted">
                                Lead: {villagerNameById.get(p.leadBuilderId) ?? p.leadBuilderId} •
                                Materials:{' '}
                                {p.requiredItems
                                  .map((iid) => itemNameById.get(iid)?.name ?? iid)
                                  .join(', ')}
                              </span>
                              {p.status !== 'COMPLETED' && (
                                <div className="row-gap">
                                  <button
                                    type="button"
                                    className="btn primary"
                                    disabled={playerGold < 15}
                                    onClick={() =>
                                      void contributeProject(p.projectId, { goldAmount: 15 })
                                    }
                                  >
                                    🪙 Fund 15g
                                  </button>
                                  {matchingItem && (
                                    <button
                                      type="button"
                                      className="btn"
                                      onClick={() =>
                                        void contributeProject(p.projectId, {
                                          itemId: matchingItem,
                                        })
                                      }
                                    >
                                      📦 Supply{' '}
                                      {itemNameById.get(matchingItem)?.name ?? matchingItem}
                                    </button>
                                  )}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </>
                  )}
                  <h3 className="section-gap">Village Quests</h3>
                  <div className="stack-list">
                    {(state.snapshot?.quests ?? []).map((q) => (
                      <div key={q.questId} className="turn">
                        <div className="row-between">
                          <strong>{q.title}</strong>
                          <span className="mood">{q.status}</span>
                        </div>
                        <p>{q.description}</p>
                        <div className="row-gap">
                          {q.status === 'OPEN' && (
                            <button
                              className="btn primary"
                              onClick={() => void questAction(q.questId, 'accept')}
                            >
                              Accept
                            </button>
                          )}
                          {q.status === 'ACTIVE' && (
                            <button
                              className="btn primary"
                              onClick={() => void questAction(q.questId, 'complete')}
                            >
                              Deliver ({itemNameById.get(q.requiredItemId)?.name ?? q.requiredItemId})
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              )}

              {villageSubTab === 'director' && (
                <>
                  <h3>Director: Weather &amp; World Events</h3>
                  {sleepingVillagers.length > 0 && (
                    <div className="sleep-warning-banner" role="note">
                      🌙 <strong>{sleepingVillagers.length}/{villagers.length}</strong> villager(s)
                      are currently sleeping — use <strong>09:00 Morning</strong> to gather everyone
                      when they wake!
                    </div>
                  )}
                  <div className="inv-chips">
                    {(['SUNNY', 'BREEZY', 'RAIN', 'THUNDERSTORM', 'FOG'] as WeatherType[]).map((w) => (
                      <button
                        key={w}
                        className={weather?.condition === w ? 'btn active' : 'btn'}
                        onClick={() => void handleWeatherChange(w)}
                      >
                        {WEATHER_ICON[w]} {w}
                      </button>
                    ))}
                  </div>
                  <form className="stack-form" onSubmit={(e) => void submitWorldEvent(e)}>
                    <input
                      type="text"
                      placeholder="Event title (e.g., Traveling Spice Merchant)"
                      value={eventTitle}
                      onChange={(e) => setEventTitle(e.target.value)}
                    />
                    <input
                      type="text"
                      placeholder="Event description..."
                      value={eventDesc}
                      onChange={(e) => setEventDesc(e.target.value)}
                    />
                    <div className="row-gap">
                      <select
                        value={eventZone}
                        onChange={(e) => setEventZone(e.target.value as ZoneId)}
                      >
                        {(state.map?.zones ?? []).map((z) => (
                          <option key={z.id} value={z.id}>
                            {z.name}
                          </option>
                        ))}
                      </select>
                      <button className="btn primary" type="submit">
                        ✨ Launch Now
                      </button>
                      <button
                        className="btn"
                        type="button"
                        onClick={(e) => void submitWorldEvent(e, true)}
                      >
                        🌅 09:00 Morning
                      </button>
                    </div>
                  </form>

                  <h3 className="section-gap">Village Bulletin Board</h3>
                  <form className="stack-form" onSubmit={(e) => void submitBulletin(e)}>
                    <input
                      type="text"
                      placeholder="Notice headline..."
                      value={bulletinTitle}
                      onChange={(e) => setBulletinTitle(e.target.value)}
                    />
                    <input
                      type="text"
                      placeholder="Message for villagers to read & discuss..."
                      value={bulletinBody}
                      onChange={(e) => setBulletinBody(e.target.value)}
                    />
                    <button className="btn primary" type="submit">
                      📌 Pin Notice
                    </button>
                  </form>
                  <div className="stack-list">
                    {[...(state.snapshot?.bulletinBoard ?? [])].reverse().map((p) => (
                      <div key={p.postId} className="turn">
                        <strong>{p.title}</strong> <span className="time">by {p.author}</span>
                        <p>{p.body}</p>
                        <span className="muted">Read by {p.readBy.length} villager(s)</span>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </section>
          )}

          {/* TAB 4: WILLOWBROOK CHRONICLE (v2.25 Tabloid Edition + 1-Click TTS) */}
          {activeTab === 'chronicle' && (
            <section className="inspector-card scrollable-card">
              <h3>🗞️ The Willowbrook Tattler &amp; Chronicle</h3>
              {(state.snapshot?.chronicle ?? []).length === 0 ? (
                <p className="muted">
                  The first morning newspaper publishes at midnight when Day 1 rolls into Day 2.
                </p>
              ) : (
                <div className="stack-list">
                  {[...(state.snapshot?.chronicle ?? [])].reverse().map((ed) => {
                    const isTabloid = ed.style === 'TABLOID';
                    const isReading = audioState?.activeSpeechGroupKey === `chronicle:${ed.day}`;
                    const curKey = audioState?.activeSpeechItemKey;
                    return (
                      <article
                        key={ed.day}
                        className={isTabloid ? 'turn tabloid-edition' : 'turn'}
                      >
                        <div className="row-between tabloid-masthead">
                          <span className="tabloid-kicker">
                            {isTabloid ? '🔥 EXCLUSIVE · DAY ' : '📰 DAY '}
                            {ed.day} · {ed.weatherSummary}
                            {ed.dialogueCount != null ? ` · ${ed.dialogueCount} chatter` : ''}
                          </span>
                          <button
                            type="button"
                            className={isReading ? 'btn-xs active' : 'btn-xs'}
                            title="Listen to this edition read aloud by our tabloid narrator (Laomedeia)"
                            onClick={() => playChronicleEdition(ed)}
                          >
                            {isReading ? '⏹ Stop' : '🔊 Read Edition'}
                          </button>
                        </div>
                        <strong
                          className={`tabloid-headline${curKey === `ch-${ed.day}-h` ? ' speaking-line' : ''}`}
                        >
                          {ed.headline}
                        </strong>
                        {ed.subheadline && (
                          <p
                            className={`tabloid-subheadline${curKey === `ch-${ed.day}-sub` ? ' speaking-line' : ''}`}
                          >
                            {ed.subheadline}
                          </p>
                        )}
                        <p className={curKey === `ch-${ed.day}-s` ? 'speaking-line' : ''}>
                          {ed.summary}
                        </p>
                        <ul className="chronicle-list">
                          {ed.highlights.map((h, i) => (
                            <li
                              key={i}
                              className={curKey === `ch-${ed.day}-b-${i}` ? 'speaking-line' : ''}
                            >
                              {h}
                            </li>
                          ))}
                        </ul>
                      </article>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          {/* TAB 5: AGENT API & QA */}
          {activeTab === 'agent' && (
            <section className="inspector-card scrollable-card">
              <h3>🤖 External AI Agent UI-as-API</h3>
              <p className="bio">
                External AI agents can observe, play, test, and file bugs/suggestions via full REST,
                SSE &amp; OpenAPI endpoints:
              </p>
              <div className="inv-chips">
                <a className="btn-link" href="/docs" target="_blank" rel="noreferrer">
                  OpenAPI Swagger (/docs)
                </a>
                <a className="btn-link" href="/api/v1/agent/observation" target="_blank" rel="noreferrer">
                  Live Observation JSON
                </a>
                <a className="btn-link" href="/api/v1/agent/history" target="_blank" rel="noreferrer">
                  Telemetry History JSON
                </a>
                <a className="btn-link" href="/api/v1/docs/agent-api" target="_blank" rel="noreferrer">
                  Agent Playbook (.md)
                </a>
              </div>

              <h3 className="section-gap">Submit Bug Report or Feature Suggestion</h3>
              <form className="stack-form" onSubmit={(e) => void submitFeedback(e)}>
                <div className="row-gap">
                  <select
                    value={fbKind}
                    onChange={(e) => setFbKind(e.target.value as 'BUG_REPORT' | 'FEATURE_SUGGESTION')}
                  >
                    <option value="FEATURE_SUGGESTION">Feature Suggestion</option>
                    <option value="BUG_REPORT">Bug Report</option>
                  </select>
                  <select
                    value={fbSeverity}
                    onChange={(e) =>
                      setFbSeverity(e.target.value as 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL')
                    }
                  >
                    <option value="LOW">LOW</option>
                    <option value="MEDIUM">MEDIUM</option>
                    <option value="HIGH">HIGH</option>
                    <option value="CRITICAL">CRITICAL</option>
                  </select>
                </div>
                <input
                  type="text"
                  placeholder="Title..."
                  value={fbTitle}
                  onChange={(e) => setFbTitle(e.target.value)}
                />
                <textarea
                  rows={3}
                  placeholder="Details, repro steps, or gameplay suggestion..."
                  value={fbDesc}
                  onChange={(e) => setFbDesc(e.target.value)}
                />
                <button className="btn primary" type="submit">
                  Submit Feedback
                </button>
              </form>

              <h3 className="section-gap">Recent AI Agent &amp; Player QA Tickets</h3>
              <div className="stack-list">
                {(state.snapshot?.recentFeedback ?? []).length === 0 ? (
                  <p className="muted">
                    No tickets filed yet. External AI agents can POST /api/v1/agent/feedback.
                  </p>
                ) : (
                  (state.snapshot?.recentFeedback ?? []).map((fb) => (
                    <div key={fb.feedbackId} className="turn">
                      <div className="row-between">
                        <span className="speaker">
                          {fb.kind === 'BUG_REPORT' ? '🐛 BUG' : '💡 FEATURE'}
                        </span>
                        <span className="mood">{fb.severity}</span>
                      </div>
                      <strong>{fb.title}</strong>
                      <p>{fb.description}</p>
                      <span className="muted">
                        by {fb.author} • Day {fb.worldDay}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </section>
          )}
        </aside>
      </main>

      {confirmResetOpen && (
        <div className="modal-backdrop">
          <div
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="reset-modal-title"
          >
            <h3 id="reset-modal-title">Reset Willowbrook to Day 1 (06:00)?</h3>
            <p>This clears villager memories, quests, events, and conversation history.</p>
            <div className="modal-actions">
              <button className="btn" onClick={() => setConfirmResetOpen(false)}>
                Cancel
              </button>
              <button className="btn danger" onClick={() => void confirmReset()}>
                Confirm Reset
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
