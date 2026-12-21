import React, { useEffect, useMemo, useReducer, useRef, useState } from 'react';
import Phaser from 'phaser';
import { VillageSoundscape } from './game/soundscape';
import { VillageScene } from './game/VillageScene';
import {
  buildConversationThreads,
  canonicalThreadKey,
  countUnreadTurns,
  filterConversationThreads,
  getReplyTargetForThread,
  manhattanDistance,
  searchConversationThreads,
} from './state/conversationThreads';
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
  MemoryEntry,
  VillageItemSpec,
  VillageMapPayload,
  WeatherType,
  WorldSnapshot,
  ZoneId,
} from './types/world';

type SidebarTab = 'chats' | 'inspector' | 'village' | 'chronicle' | 'agent';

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
  const [followMode, setFollowMode] = useState<'none' | 'selected' | 'player' | 'conversation'>('none');
  const [actionToast, setActionToast] = useState<string | null>(null);

  // v2.0 interactive forms
  const [selectedGiftItem, setSelectedGiftItem] = useState<string>('wild_berries');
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

  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<VillageScene | null>(null);
  const soundRef = useRef<VillageSoundscape | null>(null);
  const threadBottomRef = useRef<HTMLDivElement | null>(null);
  const lastNonZeroSpeedRef = useRef<1 | 2 | 4>(1);

  if (!soundRef.current) {
    soundRef.current = new VillageSoundscape();
  }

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
      pixelArt: true,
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
            if (Array.isArray(msg.turns)) {
              dispatch({ type: 'DIALOGUE_APPENDED', turns: msg.turns });
            }
            if (msg.snapshot) {
              dispatch({ type: 'TICK_RECEIVED', snapshot: msg.snapshot });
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
    map.set('player', 'You');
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

  // Support focusing a fresh You <-> Villager conversation even before the first message is sent
  const focusedParticipants = useMemo(() => {
    if (focusedThread) return focusedThread.participantIds;
    if (focusedThreadId && focusedThreadId.startsWith('player::')) {
      return ['player', focusedThreadId.slice('player::'.length)] as [string, string];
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
      soundRef.current?.setWeather(state.snapshot.weather.condition);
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
      fetch(`/api/v1/villagers/${vid}/memories?limit=8`, { signal: controller.signal })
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
  }, [state.selectedVillagerId, latestRelevantTurnId, state.resetGeneration]);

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
    return state.snapshot.relationships
      .filter((r) => r.sourceId === selectedVillager.id || r.targetId === selectedVillager.id)
      .sort((a, b) => b.affinity - a.affinity);
  }, [selectedVillager, state.snapshot]);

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

  async function setSpeed(speed: 0 | 1 | 2 | 4): Promise<void> {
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
        dispatch({ type: 'TICK_RECEIVED', snapshot: snap });
      }
    } catch (err) {
      setActionToast(`Network error changing speed: ${String(err)}`);
    }
  }

  async function confirmReset(): Promise<void> {
    setConfirmResetOpen(false);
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
        setMemories([]);
        setChatDrafts({});
        setChatFeedbackById({});
        setFocusedThreadId(null);
        setActionToast('Willowbrook reset to Day 1 (06:00)');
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

    setChatSending(true);
    setVillagerFeedback(vid, null);
    // Physical avatar presence: optionally auto-walk ⭐ You toward the villager when chatting
    const targetV = villagerById.get(vid);
    const avatarPos = state.snapshot?.playerAvatar?.position;
    if (autoWalkOnChat && targetV && avatarPos && manhattanDistance(avatarPos, targetV.position) > 3) {
      void moveAvatar({ zoneId: targetV.currentZone });
    }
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
        // Focus the You <-> Villager thread when chatting so the user immediately sees the conversation
        const [directTid] = canonicalThreadKey('player', vid);
        if (activeTab === 'chats' && focusedThreadId !== directTid) {
          setFocusedThreadId(directTid);
        }
      } else if (res.status === 401) {
        dispatch({ type: 'AUTH_ERROR', message: 'Session expired — please refresh your IAP sign-in.' });
      } else if (res.status === 403) {
        setVillagerFeedback(vid, `Blocked by SAIF Model Armor: ${String(body.detail ?? 'Policy violation')}`);
      } else if (res.status === 429) {
        setVillagerFeedback(vid, 'Rate limit reached (max 10 messages/min). Please wait a moment.');
      } else if (res.status === 503) {
        setVillagerFeedback(
          vid,
          String(body.detail ?? 'AI cognition temporarily degraded — villager daily routines remain active.'),
        );
      } else {
        setVillagerFeedback(vid, String(body.detail ?? `Error HTTP ${res.status}`));
      }
    } catch (err) {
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
  const playerPos = state.snapshot?.playerAvatar?.position ?? null;
  const liveThreadCount = allThreads.filter((t) => t.isLive).length;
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
              {WEATHER_ICON[weather.condition]} {weather.condition.toLowerCase()} • {weather.temperatureC}°C
            </span>
          )}
        </div>

        <div className="clock-controls">
          <span className={isPaused ? 'clock-pill paused' : 'clock-pill'}>
            Day {state.snapshot?.day ?? 1} • {formatGameClock(currentMinute)}
            {isPaused && <span className="paused-tag">Paused</span>}
          </span>
          <button
            className={isPaused ? 'btn active' : 'btn'}
            aria-pressed={isPaused}
            onClick={() => void setSpeed(resolvePauseToggleSpeed(currentSpeed, lastNonZeroSpeedRef.current))}
          >
            {isPaused ? '▶ Resume' : '⏸ Pause'}
          </button>
          {([1, 2, 4] as const).map((spd) => (
            <button
              key={spd}
              className={currentSpeed === spd ? 'btn active' : 'btn'}
              aria-pressed={currentSpeed === spd}
              onClick={() => void setSpeed(spd)}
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
            title="Toggle ambient village soundscape"
            aria-pressed={audioOn}
            onClick={() => setAudioOn(soundRef.current?.toggle() ?? false)}
          >
            {audioOn ? '🔊' : '🔇'}
          </button>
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
          {/* Always-visible Conversation Spotlight Bar above the 2D map */}
          <div className="spotlight-bar">
            {focusedParticipants ? (
              <div className="spotlight-active">
                <span className="spotlight-label">
                  🎯 Focusing: <strong>{villagerNameById.get(focusedParticipants[0]) ?? focusedParticipants[0]}</strong> ↔{' '}
                  <strong>{villagerNameById.get(focusedParticipants[1]) ?? focusedParticipants[1]}</strong>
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
                <span className="spotlight-heading">💬 Conversations:</span>
                {allThreads.length === 0 ? (
                  <span className="muted">Pick a villager to start chatting, or watch them meet!</span>
                ) : (
                  allThreads.slice(0, 4).map((t) => (
                    <button
                      key={t.threadId}
                      type="button"
                      className={t.isLive ? 'conv-pill live' : 'conv-pill'}
                      onClick={() => focusThread(t.threadId)}
                      title={`Focus conversation between ${villagerNameById.get(t.participantIds[0])} and ${villagerNameById.get(t.participantIds[1])}`}
                    >
                      {t.isLive && <span className="live-dot" />}
                      {villagerNameById.get(t.participantIds[0]) ?? t.participantIds[0]} ↔{' '}
                      {villagerNameById.get(t.participantIds[1]) ?? t.participantIds[1]}
                      <span className="pill-count">{t.turnCount}</span>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>

          <div ref={canvasHostRef} className="phaser-host" />

          <div className="map-hint">
            <span>Click conversation above to spotlight • Click villager to inspect • WASD or click map to walk ⭐ You</span>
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
                      <strong>
                        {villagerNameById.get(focusedParticipants[0]) ?? focusedParticipants[0]} ↔{' '}
                        {villagerNameById.get(focusedParticipants[1]) ?? focusedParticipants[1]}
                      </strong>
                      {focusedThread?.isLive && <span className="live-badge">LIVE</span>}
                    </div>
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
                        {peekRelationship && (
                          <span className="mood">
                            {peekRelationship.label} (aff {peekRelationship.affinity} / trust{' '}
                            {peekRelationship.trust})
                          </span>
                        )}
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

                  {/* Chronological Chat-App Bubbles */}
                  <div className="chat-thread-messages">
                    {!focusedThread || focusedThread.turns.length === 0 ? (
                      <div className="empty-thread">
                        <p>
                          Start a conversation with{' '}
                          <strong>{effectiveReplyVillager?.name ?? 'this villager'}</strong>!
                        </p>
                        <p className="muted">
                          Ask about their day, invite them to Lantern Inn, or share village news —
                          they remember and adapt their plans.
                        </p>
                      </div>
                    ) : (
                      focusedThread.turns.map((turn) => {
                        const isRight =
                          turn.speakerId === 'player' ||
                          turn.speakerId === focusedParticipants[1];
                        const speakerObj = villagerById.get(turn.speakerId);
                        return (
                          <div
                            key={turn.turnId}
                            className={isRight ? 'chat-bubble-row right' : 'chat-bubble-row left'}
                          >
                            <div
                              className={
                                turn.speakerId === 'player'
                                  ? 'chat-bubble player-bubble'
                                  : 'chat-bubble npc-bubble'
                              }
                              style={
                                speakerObj
                                  ? { borderLeftColor: speakerObj.accentColor }
                                  : undefined
                              }
                            >
                              <div className="bubble-meta">
                                <span className="bubble-sender">{turn.speakerName}</span>
                                <span className="time">{formatGameClock(turn.gameMinute)}</span>
                              </div>
                              <p>{turn.text}</p>
                            </div>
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
                          <span>Walk ⭐ You over when chatting</span>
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
                    <h3>Search &amp; Filter Conversations</h3>
                    <div className="chat-search-row">
                      <input
                        type="search"
                        aria-label="Search conversations"
                        placeholder="Search chats by keyword or name (e.g. Mei, rain, rumor)..."
                        value={chatSearchQuery}
                        onChange={(e) => setChatSearchQuery(e.target.value)}
                      />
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
                        ⭐ You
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

                  <div className="inbox-section">
                    <h3>Talk Directly to Someone</h3>
                    <div className="filter-pills">
                      {villagers.map((v) => (
                        <button
                          key={`start-${v.id}`}
                          type="button"
                          className="btn-xs"
                          onClick={() => startDirectChatWith(v.id)}
                        >
                          💬 {v.name}
                        </button>
                      ))}
                    </div>
                  </div>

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
                        const [p1, p2] = thread.participantIds;
                        const name1 = villagerNameById.get(p1) ?? p1;
                        const name2 = villagerNameById.get(p2) ?? p2;
                        const v1 = villagerById.get(p1);
                        const v2 = villagerById.get(p2);
                        return (
                          <button
                            key={thread.threadId}
                            type="button"
                            className={thread.isLive ? 'thread-card live' : 'thread-card'}
                            onClick={() => focusThread(thread.threadId)}
                          >
                            <div className="thread-card-top">
                              <span className="thread-card-names">
                                <span
                                  className="person-dot"
                                  style={{ background: v1?.accentColor ?? '#22d3ee' }}
                                />
                                {name1} ↔{' '}
                                <span
                                  className="person-dot"
                                  style={{ background: v2?.accentColor ?? '#22d3ee' }}
                                />
                                {name2}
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

          {/* TAB 2: VILLAGER PROFILE & SCHEDULE INSPECTOR */}
          {activeTab === 'inspector' && (
            <>
              <div className="roster-strip">
                {villagers.map((v) => (
                  <button
                    key={v.id}
                    className={v.id === state.selectedVillagerId ? 'chip selected' : 'chip'}
                    style={{ borderColor: v.accentColor }}
                    aria-pressed={v.id === state.selectedVillagerId}
                    onClick={() => dispatch({ type: 'SELECT_VILLAGER', villagerId: v.id })}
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
                      <span className="mood">{selectedVillager.mood}</span>
                      <button
                        type="button"
                        className="btn-xs active"
                        onClick={() => startDirectChatWith(selectedVillager.id)}
                      >
                        💬 Focus Chat
                      </button>
                    </div>
                  </div>
                  <p className="activity-line">
                    <strong>Now:</strong> {selectedVillager.activityLabel} (
                    {zoneNameById.get(selectedVillager.currentZone) ?? selectedVillager.currentZone})
                  </p>
                  <p className="bio">{selectedVillager.personality}</p>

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
                      🎁 Give Gift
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
                      <h3>Relationships</h3>
                      <ul>
                        {selectedRelationships.slice(0, 6).map((r) => {
                          const otherId =
                            r.sourceId === selectedVillager.id ? r.targetId : r.sourceId;
                          return (
                            <li
                              key={`${r.sourceId}-${r.targetId}`}
                              className="sched-item"
                              title={r.lastGossip ?? ''}
                            >
                              <strong>{villagerNameById.get(otherId) ?? otherId}</strong> •{' '}
                              {r.label} ({r.affinity})
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  )}

                  {(selectedVillager.beliefs?.length ?? 0) > 0 && (
                    <div className="schedule-strip">
                      <h3>Beliefs &amp; Fact-Checked Rumors</h3>
                      <ul>
                        {selectedVillager.beliefs!.slice(-5).map((b) => (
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
                            {b.claim}{' '}
                            <span className="muted">
                              (src: {villagerNameById.get(b.source) ?? b.source})
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {selectedVillager.schedule.length > 0 && (
                    <div className="schedule-strip">
                      <h3>Daily Schedule</h3>
                      <ul>
                        {selectedVillager.schedule.map((block) => {
                          const isActive =
                            currentMinute >= block.startMinute && currentMinute < block.endMinute;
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
                                {formatGameClock(block.startMinute)}–{formatGameClock(block.endMinute)}
                              </span>{' '}
                              <span>{zoneNameById.get(block.zoneId) ?? block.zoneId}</span>
                              {block.isAdapted && <span className="adapted-tag">Adapted</span>}
                            </li>
                          );
                        })}
                      </ul>
                    </div>
                  )}

                  <div className="memories">
                    <h3>Recent Memories</h3>
                    {memories.length === 0 ? (
                      <p className="muted">No episodic memories recorded yet.</p>
                    ) : (
                      <ul>
                        {memories.map((m) => (
                          <li key={m.memoryId}>
                            <span className="mem-meta">D{m.gameDay}</span> {m.summary}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </section>
              )}
            </>
          )}

          {/* TAB 3: VILLAGE, QUESTS, WEATHER & BULLETIN */}
          {activeTab === 'village' && (
            <section className="inspector-card scrollable-card">
              <h3>
                Your Inventory ({zoneNameById.get(state.snapshot?.playerAvatar?.currentZone ?? 'town_square')})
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
                        <button className="btn primary" onClick={() => void questAction(q.questId, 'accept')}>
                          Accept
                        </button>
                      )}
                      {q.status === 'ACTIVE' && (
                        <button className="btn primary" onClick={() => void questAction(q.questId, 'complete')}>
                          Deliver ({itemNameById.get(q.requiredItemId)?.name ?? q.requiredItemId})
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              <h3 className="section-gap">Director: Weather &amp; World Events</h3>
              {sleepingVillagers.length > 0 && (
                <div className="sleep-warning-banner" role="note">
                  🌙 <strong>{sleepingVillagers.length}/{villagers.length}</strong> villager(s) are
                  currently sleeping — launching an event immediately will not wake them. Use{' '}
                  <strong>Schedule 09:00 Morning</strong> to gather everyone when they wake!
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
                  <select value={eventZone} onChange={(e) => setEventZone(e.target.value as ZoneId)}>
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
                    title="Schedule this event to start automatically at 09:00 AM"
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
            </section>
          )}

          {/* TAB 4: WILLOWBROOK CHRONICLE */}
          {activeTab === 'chronicle' && (
            <section className="inspector-card scrollable-card">
              <h3>📰 The Willowbrook Chronicle</h3>
              {(state.snapshot?.chronicle ?? []).length === 0 ? (
                <p className="muted">
                  The first morning newspaper publishes at midnight when Day 1 rolls into Day 2.
                </p>
              ) : (
                <div className="stack-list">
                  {[...(state.snapshot?.chronicle ?? [])].reverse().map((ed) => (
                    <article key={ed.day} className="turn">
                      <strong>{ed.headline}</strong>
                      <p>{ed.summary}</p>
                      <ul className="chronicle-list">
                        {ed.highlights.map((h, i) => (
                          <li key={i}>{h}</li>
                        ))}
                      </ul>
                    </article>
                  ))}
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
