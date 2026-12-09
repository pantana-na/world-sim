import React, { useEffect, useMemo, useReducer, useRef, useState } from 'react';
import Phaser from 'phaser';
import { VillageScene } from './game/VillageScene';
import {
  formatGameClock,
  getLatestRelevantTurnId,
  initialWorldUiState,
  MAX_CHAT_LENGTH,
  resolvePauseToggleSpeed,
  validateChatDraft,
  worldReducer,
} from './state/worldReducer';
import type { MemoryEntry, VillageMapPayload, WorldSnapshot } from './types/world';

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
  const [chatDrafts, setChatDrafts] = useState<Record<string, string>>({});
  const [chatSending, setChatSending] = useState(false);
  const [chatFeedbackById, setChatFeedbackById] = useState<
    Record<string, { text: string; tone: 'error' | 'info' } | null>
  >({});
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);

  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<VillageScene | null>(null);
  const lastNonZeroSpeedRef = useRef<1 | 2 | 4>(1);

  const currentSpeed = state.snapshot?.speed ?? 1;
  useEffect(() => {
    if (currentSpeed === 1 || currentSpeed === 2 || currentSpeed === 4) {
      lastNonZeroSpeedRef.current = currentSpeed;
    }
  }, [currentSpeed]);

  useEffect(() => {
    const host = canvasHostRef.current;
    if (!host) return;
    const scene = new VillageScene();
    scene.bindCallbacks((vid) => dispatch({ type: 'SELECT_VILLAGER', villagerId: vid }));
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

  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let retryTimer: number | null = null;
    let retryAttempt = 0;

    async function loadMapAndState(): Promise<void> {
      try {
        const [mapRes, stateRes] = await Promise.all([
          fetch('/api/v1/world/map'),
          fetch('/api/v1/world/state'),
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

  useEffect(() => {
    if (state.map && sceneRef.current) {
      sceneRef.current.setMap(state.map);
    }
  }, [state.map]);

  useEffect(() => {
    if (state.snapshot && sceneRef.current) {
      sceneRef.current.applySnapshot(state.snapshot);
    }
  }, [state.snapshot]);

  useEffect(() => {
    if (sceneRef.current) {
      sceneRef.current.setSelectedVillager(state.selectedVillagerId);
    }
  }, [state.selectedVillagerId]);

  const latestRelevantTurnId = useMemo(
    () => getLatestRelevantTurnId(state.transcript, state.selectedVillagerId),
    [state.transcript, state.selectedVillagerId],
  );

  // Scoped, debounced memory fetch: avoids double-fetching on multi-turn NPC bursts or initial WS handshakes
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
        .catch(() => {
          // Ignore aborted fetches cleanly
        });
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [state.selectedVillagerId, latestRelevantTurnId, state.resetGeneration]);

  const selectedVillager =
    state.snapshot?.villagers.find((v) => v.id === state.selectedVillagerId) ?? null;

  const zoneNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const z of state.map?.zones ?? []) {
      map.set(z.id, z.name);
    }
    return map;
  }, [state.map]);

  const villagerNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const v of state.snapshot?.villagers ?? []) {
      map.set(v.id, v.name);
    }
    map.set('player', 'You');
    return map;
  }, [state.snapshot]);

  const activeDraft = selectedVillager ? (chatDrafts[selectedVillager.id] ?? '') : '';
  const activeFeedback = selectedVillager ? (chatFeedbackById[selectedVillager.id] ?? null) : null;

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
      } else {
        const errBody = await safeJson(res);
        if (selectedVillager) {
          setVillagerFeedback(
            selectedVillager.id,
            String(errBody.detail ?? `Speed change failed (HTTP ${res.status})`),
          );
        }
      }
    } catch (err) {
      if (selectedVillager) {
        setVillagerFeedback(selectedVillager.id, `Network error changing speed: ${String(err)}`);
      }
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
      } else {
        const errBody = await safeJson(res);
        if (selectedVillager) {
          setVillagerFeedback(
            selectedVillager.id,
            String(errBody.detail ?? `Reset failed (HTTP ${res.status})`),
          );
        }
      }
    } catch (err) {
      if (selectedVillager) {
        setVillagerFeedback(selectedVillager.id, `Network error resetting world: ${String(err)}`);
      }
    }
  }

  async function sendChat(e: React.FormEvent): Promise<void> {
    e.preventDefault();
    if (!selectedVillager || chatSending) return;
    const vid = selectedVillager.id;
    const validation = validateChatDraft(activeDraft);
    if (!validation.valid) {
      setVillagerFeedback(vid, validation.error);
      return;
    }

    setChatSending(true);
    setVillagerFeedback(vid, null);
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
        if (body.scheduleAdapted && typeof body.adaptationSummary === 'string') {
          setVillagerFeedback(vid, `Plan adapted — ${body.adaptationSummary}`, 'info');
        }
        dispatch({
          type: 'DIALOGUE_APPENDED',
          turns: [body.turn as never, body.reply as never],
        });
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

  const isPaused = currentSpeed === 0;
  const cognitiveStatus = state.snapshot?.cognitiveStatus ?? 'ONLINE';
  const currentMinute = state.snapshot?.gameMinute ?? 360;
  const recentConversations = useMemo(
    () => [...state.transcript.slice(-25)].reverse(),
    [state.transcript],
  );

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
          <h1>Willowbrook Village</h1>
          <span className="tag">Phaser 3 • Gemini 4 Hydrogen</span>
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
            {isPaused ? 'Resume' : 'Pause'}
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
          <div ref={canvasHostRef} className="phaser-host" />
          <div className="map-hint">
            <span>Click any villager to inspect &amp; chat • Drag to pan • Scroll to zoom</span>
            <button
              type="button"
              className="btn-link"
              onClick={() => sceneRef.current?.resetCameraView()}
            >
              Reset View
            </button>
          </div>
        </section>

        <aside className="sidebar">
          <div className="roster-strip">
            {state.snapshot?.villagers.map((v) => (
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
            <section className="inspector-card">
              <div className="inspector-head">
                <h2>
                  {selectedVillager.name} <span className="role">({selectedVillager.role})</span>
                </h2>
                <span className="mood">{selectedVillager.mood}</span>
              </div>
              <p className="activity-line">
                <strong>Now:</strong> {selectedVillager.activityLabel} (
                {zoneNameById.get(selectedVillager.currentZone) ?? selectedVillager.currentZone})
              </p>
              <p className="bio">{selectedVillager.personality}</p>

              <form className="chat-form" onSubmit={(e) => void sendChat(e)}>
                <input
                  id="villager-chat-input"
                  name="villagerChat"
                  type="text"
                  aria-label={`Talk to ${selectedVillager.name}`}
                  value={activeDraft}
                  maxLength={MAX_CHAT_LENGTH}
                  placeholder={`Talk to ${selectedVillager.name}...`}
                  onChange={(e) =>
                    setChatDrafts((prev) => ({ ...prev, [selectedVillager.id]: e.target.value }))
                  }
                  disabled={chatSending}
                />
                <button className="btn primary" type="submit" disabled={chatSending}>
                  {chatSending ? '...' : 'Say'}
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

              {selectedVillager.coreMemories && selectedVillager.coreMemories.length > 0 && (
                <div className="memories">
                  <h3>Long-Term Core Memories</h3>
                  <ul>
                    {selectedVillager.coreMemories.map((cm, idx) => (
                      <li key={`core-${idx}`}>
                        <span className="mem-meta">★</span> {cm}
                      </li>
                    ))}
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

          <section className="transcript-card">
            <h3>Village Conversations (Newest First)</h3>
            <div className="transcript-list">
              {recentConversations.length === 0 ? (
                <p className="muted">
                  Conversations appear here as villagers meet or when you talk to them.
                </p>
              ) : (
                recentConversations.map((t) => {
                  const listenerLabel = villagerNameById.get(t.listenerId) ?? t.listenerId;
                  return (
                    <div key={t.turnId} className={t.speakerId === 'player' ? 'turn player' : 'turn'}>
                      <span className="speaker">
                        {t.speakerName} <span className="arrow">→</span> {listenerLabel}
                      </span>
                      <span className="time">{formatGameClock(t.gameMinute)}</span>
                      <p>{t.text}</p>
                    </div>
                  );
                })
              )}
            </div>
          </section>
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
            <p>This clears all villager memories and conversation history.</p>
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
