import React, { useEffect, useReducer, useRef, useState } from 'react';
import Phaser from 'phaser';
import { VillageScene } from './game/VillageScene';
import {
  formatGameClock,
  initialWorldUiState,
  MAX_CHAT_LENGTH,
  validateChatDraft,
  worldReducer,
} from './state/worldReducer';
import type { MemoryEntry, VillageMapPayload, WorldSnapshot } from './types/world';

function randomKey(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function App() {
  const [state, dispatch] = useReducer(worldReducer, initialWorldUiState);
  const [memories, setMemories] = useState<MemoryEntry[]>([]);
  const [chatDraft, setChatDraft] = useState('');
  const [chatSending, setChatSending] = useState(false);
  const [chatFeedback, setChatFeedback] = useState<string | null>(null);
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);

  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<VillageScene | null>(null);

  // Boot Phaser 3 canvas once
  useEffect(() => {
    if (!canvasHostRef.current) return;
    const scene = new VillageScene();
    scene.bindCallbacks((vid) => dispatch({ type: 'SELECT_VILLAGER', villagerId: vid }));
    sceneRef.current = scene;

    const game = new Phaser.Game({
      type: Phaser.AUTO,
      parent: canvasHostRef.current,
      width: 1024,
      height: 768,
      backgroundColor: '#020617',
      pixelArt: true,
      scale: {
        mode: Phaser.Scale.FIT,
        autoCenter: Phaser.Scale.CENTER_BOTH,
      },
      scene: [scene],
    });

    return () => {
      game.destroy(true);
      sceneRef.current = null;
    };
  }, []);

  // Load 32x24 Tiled map + connect WebSocket with auto-reconnect
  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let retryTimer: number | null = null;

    async function loadMapAndState(): Promise<void> {
      try {
        const [mapRes, stateRes] = await Promise.all([
          fetch('/api/v1/world/map'),
          fetch('/api/v1/world/state'),
        ]);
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
          dispatch({ type: 'ERROR', message: `Failed to load Willowbrook: ${String(err)}` });
        }
      }
    }

    function connectWs(): void {
      if (closed) return;
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      ws = new WebSocket(`${proto}//${window.location.host}/ws/world`);
      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.snapshot) {
            dispatch({ type: 'SNAPSHOT_RECEIVED', snapshot: msg.snapshot });
          }
          if (msg.type === 'dialogue_turn' && Array.isArray(msg.turns)) {
            dispatch({ type: 'DIALOGUE_APPENDED', turns: msg.turns });
          }
        } catch {
          // Ignore malformed non-JSON frames
        }
      };
      ws.onclose = () => {
        if (!closed) {
          dispatch({ type: 'CONNECTION_LOST' });
          retryTimer = window.setTimeout(connectWs, 2000);
        }
      };
    }

    void loadMapAndState();
    connectWs();

    return () => {
      closed = true;
      if (retryTimer !== null) window.clearTimeout(retryTimer);
      ws?.close();
    };
  }, []);

  // Push map & snapshot updates into Phaser scene
  useEffect(() => {
    if (state.map && sceneRef.current) sceneRef.current.setMap(state.map);
  }, [state.map]);

  useEffect(() => {
    if (state.snapshot && sceneRef.current) sceneRef.current.applySnapshot(state.snapshot);
  }, [state.snapshot]);

  useEffect(() => {
    sceneRef.current?.setSelectedVillager(state.selectedVillagerId);
  }, [state.selectedVillagerId]);

  // Fetch selected villager episodic memories
  useEffect(() => {
    if (!state.selectedVillagerId) return;
    let active = true;
    fetch(`/api/v1/villagers/${state.selectedVillagerId}/memories?limit=8`)
      .then((r) => (r.ok ? r.json() : { memories: [] }))
      .then((data) => {
        if (active && Array.isArray(data.memories)) setMemories(data.memories);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [state.selectedVillagerId, state.transcript.length]);

  const selectedVillager =
    state.snapshot?.villagers.find((v) => v.id === state.selectedVillagerId) ?? null;

  async function setSpeed(speed: 0 | 1 | 2 | 4): Promise<void> {
    await fetch('/api/v1/world/control', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Idempotency-Key': randomKey('speed'),
      },
      body: JSON.stringify({ speed }),
    });
  }

  async function confirmReset(): Promise<void> {
    setConfirmResetOpen(false);
    await fetch('/api/v1/world/reset', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Idempotency-Key': randomKey('reset'),
      },
      body: JSON.stringify({ confirm: true }),
    });
  }

  async function sendChat(e: React.FormEvent): Promise<void> {
    e.preventDefault();
    if (!selectedVillager || chatSending) return;
    const validation = validateChatDraft(chatDraft);
    if (!validation.valid) {
      setChatFeedback(validation.error);
      return;
    }

    setChatSending(true);
    setChatFeedback(null);
    try {
      const res = await fetch(`/api/v1/villagers/${selectedVillager.id}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Idempotency-Key': randomKey('chat'),
        },
        body: JSON.stringify({ message: validation.cleaned }),
      });
      const body = await res.json();
      if (res.ok) {
        setChatDraft('');
        dispatch({ type: 'DIALOGUE_APPENDED', turns: [body.turn, body.reply] });
      } else if (res.status === 403) {
        setChatFeedback(`Blocked by SAIF Model Armor: ${body.detail ?? 'Policy violation'}`);
      } else if (res.status === 429) {
        setChatFeedback('Rate limit reached (max 10 messages/min). Please wait a moment.');
      } else if (res.status === 503) {
        setChatFeedback('AI cognition temporarily degraded — villager daily routines remain active.');
      } else {
        setChatFeedback(body.detail ?? `Error HTTP ${res.status}`);
      }
    } catch (err) {
      setChatFeedback(`Network error: ${String(err)}`);
    } finally {
      setChatSending(false);
    }
  }

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="brand">
          <span className="dot" />
          <h1>Willowbrook Village</h1>
          <span className="tag">Phaser 3 • Gemini 4 Hydrogen</span>
        </div>

        <div className="clock-controls">
          <span className="clock-pill">
            Day {state.snapshot?.day ?? 1} • {formatGameClock(state.snapshot?.gameMinute ?? 360)}
          </span>
          {([0, 1, 2, 4] as const).map((spd) => (
            <button
              key={spd}
              className={state.snapshot?.speed === spd ? 'btn active' : 'btn'}
              onClick={() => void setSpeed(spd)}
            >
              {spd === 0 ? 'Pause' : `${spd}×`}
            </button>
          ))}
          <button className="btn danger" onClick={() => setConfirmResetOpen(true)}>
            Reset
          </button>
        </div>

        <div className={`status-pill ${state.phase.toLowerCase()}`}>
          AI: {state.snapshot?.cognitiveStatus ?? state.phase}
        </div>
      </header>

      {(state.phase === 'Degraded' || state.errorBanner) && (
        <div className="degraded-banner" role="alert">
          {state.errorBanner ??
            'AI Cognition Temporarily Degraded (WAF-03) — Villagers continue their deterministic daily routines.'}
        </div>
      )}

      <main className="layout">
        <section className="canvas-panel">
          <div ref={canvasHostRef} className="phaser-host" />
          <div className="map-hint">Click any villager to inspect &amp; chat • Drag to pan • Scroll to zoom</div>
        </section>

        <aside className="sidebar">
          <div className="roster-strip">
            {state.snapshot?.villagers.map((v) => (
              <button
                key={v.id}
                className={v.id === state.selectedVillagerId ? 'chip selected' : 'chip'}
                style={{ borderColor: v.accentColor }}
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
                <strong>Now:</strong> {selectedVillager.activityLabel} ({selectedVillager.currentZone})
              </p>
              <p className="bio">{selectedVillager.personality}</p>

              <form className="chat-form" onSubmit={(e) => void sendChat(e)}>
                <input
                  type="text"
                  value={chatDraft}
                  maxLength={MAX_CHAT_LENGTH}
                  placeholder={`Talk to ${selectedVillager.name}...`}
                  onChange={(e) => setChatDraft(e.target.value)}
                  disabled={chatSending}
                />
                <button className="btn primary" type="submit" disabled={chatSending}>
                  {chatSending ? '...' : 'Say'}
                </button>
              </form>
              {chatFeedback && <p className="chat-feedback">{chatFeedback}</p>}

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
            <h3>Village Conversations</h3>
            <div className="transcript-list">
              {state.transcript.length === 0 ? (
                <p className="muted">
                  Conversations appear here as villagers meet or when you talk to them.
                </p>
              ) : (
                state.transcript.slice(-25).map((t) => (
                  <div key={t.turnId} className={t.speakerId === 'player' ? 'turn player' : 'turn'}>
                    <span className="speaker">{t.speakerName}</span>
                    <span className="time">{formatGameClock(t.gameMinute)}</span>
                    <p>{t.text}</p>
                  </div>
                ))
              )}
            </div>
          </section>
        </aside>
      </main>

      {confirmResetOpen && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3>Reset Willowbrook to Day 1 (06:00)?</h3>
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
