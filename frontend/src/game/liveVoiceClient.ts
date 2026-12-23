/**
 * v2.25 Browser Client for Vertex AI Gemini Live API (via same-origin Cloud Run IAP WebSocket proxy).
 *
 * - Captures microphone audio at 16 kHz mono PCM16 LE (AudioWorklet with ScriptProcessor fallback).
 * - Sends raw binary PCM frames or JSON text/control frames (`text`, `audio_end`, `target`, `next_speaker`, `end`).
 * - Schedules incoming 24 kHz mono PCM16 LE audio chunks gaplessly via Web Audio API with instant barge-in clear.
 * - Supports both 1-on-1 (`/ws/live/{villagerId}`) and Option G1 multi-session group (`/ws/live/group?ids=...`).
 */

export type LiveConnectionStatus = 'idle' | 'connecting' | 'ready' | 'settling' | 'closed' | 'error';

export interface LiveParticipantInfo {
  id: string;
  name: string;
  voiceName: string;
  mood: string;
}

export interface LiveTranscriptEvent {
  role: 'user' | 'model';
  speakerId: string;
  speakerName: string;
  text: string;
  final: boolean;
  addressedTo?: string;
}

export interface LiveOutcomeSummary {
  villagerId: string;
  villagerName: string;
  affinityDelta: number;
  trustDelta: number;
  cappedByDailyLimit: boolean;
  affinity: number;
  trust: number;
  mood: string;
  scheduleAdapted: boolean;
  adaptationSummary?: string | null;
  summary: string;
}

export interface LiveReadyPayload {
  conversationId: string;
  mode: 'single' | 'group';
  model: string;
  location: string;
  affectiveDialog: boolean;
  inputSampleRate: number;
  outputSampleRate: number;
  activeTargetId: string;
  participants: LiveParticipantInfo[];
}

export interface LivePairUpdateSummary {
  fromId: string;
  fromName: string;
  toId: string;
  toName: string;
  affinityDelta: number;
  trustDelta: number;
  secret: boolean;
  absent: boolean;
  cappedByDailyLimit: boolean;
  reason?: string;
}

export interface LiveSessionEndedPayload {
  conversationId: string;
  turnCount: number;
  outcomes: LiveOutcomeSummary[];
  pairUpdates?: LivePairUpdateSummary[];
  snapshot?: unknown;
  error?: string;
}

export interface LiveVoiceCallbacks {
  onStatus?: (status: LiveConnectionStatus) => void;
  onReady?: (info: LiveReadyPayload) => void;
  onTranscript?: (ev: LiveTranscriptEvent) => void;
  onSpeakerChange?: (speakerId: string | null, speakerName: string | null) => void;
  onTargetUpdated?: (preferredTargetId: string | null, activeTargetId: string) => void;
  onAudioPlaybackChange?: (playing: boolean) => void;
  onError?: (code: string, detail: string) => void;
  onSessionEnded?: (payload: LiveSessionEndedPayload) => void;
}

const TARGET_INPUT_RATE = 16000;
/** Same-origin AudioWorkletProcessor script (satisfies strict CSP `script-src 'self'` without `blob:`). */
export const PCM_CAPTURE_WORKLET_URL = '/pcm-capture-processor.js';

/** Return true while a Gemini Live session is connecting, active, or settling its transcript. */
export function isLiveSessionActive(status: LiveConnectionStatus): boolean {
  return status === 'connecting' || status === 'ready' || status === 'settling';
}

/** Downsample Float32 audio from `srcRate` to `dstRate` and encode as little-endian PCM16. */
export function float32ToPcm16(input: Float32Array, srcRate: number, dstRate = TARGET_INPUT_RATE): Int16Array {
  if (input.length === 0) return new Int16Array(0);
  if (srcRate <= 0 || srcRate === dstRate) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i++) {
      const s = Math.max(-1, Math.min(1, input[i]));
      out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    return out;
  }
  const ratio = srcRate / dstRate;
  const newLen = Math.max(1, Math.round(input.length / ratio));
  const out = new Int16Array(newLen);
  for (let i = 0; i < newLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.max(start + 1, Math.floor((i + 1) * ratio)));
    let sum = 0;
    for (let j = start; j < end; j++) sum += input[j];
    const s = Math.max(-1, Math.min(1, sum / (end - start)));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out;
}

/** Decode base64 little-endian PCM16 mono audio into normalized Float32 samples. */
export function base64Pcm16ToFloat32(b64: string): Float32Array {
  const bin = atob(b64);
  const len = bin.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
  const samples = Math.floor(len / 2);
  const view = new DataView(bytes.buffer);
  const out = new Float32Array(samples);
  for (let i = 0; i < samples; i++) {
    out[i] = view.getInt16(i * 2, true) / 32768;
  }
  return out;
}

export class GeminiLiveVoiceClient {
  private ws: WebSocket | null = null;
  private status: LiveConnectionStatus = 'idle';
  private callbacks: LiveVoiceCallbacks;
  private outputSampleRate = 24000;
  private volume = 0.9;

  private playCtx: AudioContext | null = null;
  private gainNode: GainNode | null = null;
  private nextPlayTime = 0;
  private scheduledSources: Set<AudioBufferSourceNode> = new Set();

  private micCtx: AudioContext | null = null;
  private micStream: MediaStream | null = null;
  private micWorklet: AudioWorkletNode | null = null;
  private micScript: ScriptProcessorNode | null = null;
  private micSource: MediaStreamAudioSourceNode | null = null;
  private micActive = false;
  private ending = false;
  private pingTimer: number | null = null;

  constructor(callbacks: LiveVoiceCallbacks = {}) {
    this.callbacks = callbacks;
  }

  public getStatus(): LiveConnectionStatus {
    return this.status;
  }

  public isMicActive(): boolean {
    return this.micActive;
  }

  public setVolume(level: number): void {
    this.volume = Math.max(0, Math.min(1, Number.isFinite(level) ? level : 0.9));
    if (this.gainNode) {
      this.gainNode.gain.value = this.volume;
    }
  }

  private setStatus(next: LiveConnectionStatus): void {
    this.status = next;
    this.callbacks.onStatus?.(next);
  }

  public connect(villagerIds: string[]): void {
    this.disconnect();
    const unique = Array.from(new Set(villagerIds.map((x) => x.trim()).filter(Boolean)));
    if (unique.length === 0 || typeof window === 'undefined') return;
    this.ending = false;
    this.setStatus('connecting');

    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const path =
      unique.length === 1
        ? `/ws/live/${encodeURIComponent(unique[0])}`
        : `/ws/live/group?ids=${unique.map((id) => encodeURIComponent(id)).join(',')}`;
    const ws = new WebSocket(`${proto}://${window.location.host}${path}`);
    ws.binaryType = 'arraybuffer';
    this.ws = ws;

    ws.onopen = () => {
      this.pingTimer = window.setInterval(() => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(JSON.stringify({ type: 'ping' }));
        }
      }, 25000);
    };

    ws.onmessage = (event) => {
      if (typeof event.data !== 'string') return;
      try {
        const msg = JSON.parse(event.data) as Record<string, unknown>;
        this.handleServerMessage(msg);
      } catch {
        // Ignore malformed control frames
      }
    };

    ws.onerror = () => {
      if (!this.ending && this.status !== 'closed') {
        this.callbacks.onError?.('WS_ERROR', 'Live voice WebSocket connection error.');
      }
    };

    ws.onclose = () => {
      this.stopMic(false);
      this.clearPing();
      if (this.ws === ws) {
        this.ws = null;
      }
      if (this.status !== 'closed' && this.status !== 'error') {
        this.setStatus('closed');
      }
    };
  }

  private handleServerMessage(msg: Record<string, unknown>): void {
    const t = String(msg.type || '');
    if (t === 'ready') {
      const payload = msg as unknown as LiveReadyPayload;
      if (payload.outputSampleRate) this.outputSampleRate = payload.outputSampleRate;
      this.setStatus('ready');
      this.callbacks.onReady?.(payload);
    } else if (t === 'audio') {
      const data = String(msg.data || '');
      const sr = Number(msg.sampleRate || this.outputSampleRate || 24000);
      if (data) this.enqueuePcmAudio(data, sr);
    } else if (t === 'speaker_change') {
      this.callbacks.onSpeakerChange?.(
        msg.speakerId ? String(msg.speakerId) : null,
        msg.speakerName ? String(msg.speakerName) : null,
      );
    } else if (t === 'transcript') {
      this.callbacks.onTranscript?.({
        role: msg.role === 'user' ? 'user' : 'model',
        speakerId: String(msg.speakerId || ''),
        speakerName: String(msg.speakerName || ''),
        text: String(msg.text || ''),
        final: Boolean(msg.final),
        addressedTo: msg.addressedTo ? String(msg.addressedTo) : undefined,
      });
    } else if (t === 'interrupted') {
      this.clearPlaybackQueue();
      this.callbacks.onSpeakerChange?.(null, null);
    } else if (t === 'turn_complete') {
      if (msg.nextSpeakerId) {
        this.callbacks.onTargetUpdated?.(null, String(msg.nextSpeakerId));
      }
    } else if (t === 'target_updated') {
      this.callbacks.onTargetUpdated?.(
        msg.preferredTargetId ? String(msg.preferredTargetId) : null,
        String(msg.activeTargetId || ''),
      );
    } else if (t === 'settling') {
      this.ending = true;
      this.stopMic(false);
      this.clearPlaybackQueue();
      this.setStatus('settling');
    } else if (t === 'session_ended') {
      this.ending = true;
      this.stopMic(false);
      this.clearPlaybackQueue();
      this.setStatus('closed');
      this.callbacks.onSessionEnded?.(msg as unknown as LiveSessionEndedPayload);
    } else if (t === 'error') {
      this.callbacks.onError?.(String(msg.code || 'LIVE_ERROR'), String(msg.detail || 'Live voice error'));
      if (msg.code === 'UPSTREAM_UNAVAILABLE_DEGRADED' || msg.code === 'INIT_FAILED') {
        this.setStatus('error');
      }
    }
  }

  private ensurePlayContext(): AudioContext | null {
    if (typeof window === 'undefined') return null;
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return null;
    if (!this.playCtx) {
      this.playCtx = new AudioCtx({ sampleRate: this.outputSampleRate });
      this.gainNode = this.playCtx.createGain();
      this.gainNode.gain.value = this.volume;
      this.gainNode.connect(this.playCtx.destination);
      this.nextPlayTime = this.playCtx.currentTime;
    }
    if (this.playCtx.state === 'suspended') {
      void this.playCtx.resume().catch(() => {});
    }
    return this.playCtx;
  }

  private enqueuePcmAudio(b64: string, sampleRate: number): void {
    const ctx = this.ensurePlayContext();
    if (!ctx || !this.gainNode) return;
    try {
      const floatData = base64Pcm16ToFloat32(b64);
      if (floatData.length === 0) return;
      const buf = ctx.createBuffer(1, floatData.length, sampleRate);
      buf.getChannelData(0).set(floatData);
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.connect(this.gainNode);
      const now = ctx.currentTime;
      const startAt = Math.max(now + 0.01, this.nextPlayTime);
      this.nextPlayTime = startAt + buf.duration;
      const wasIdle = this.scheduledSources.size === 0;
      this.scheduledSources.add(src);
      if (wasIdle) this.callbacks.onAudioPlaybackChange?.(true);
      src.onended = () => {
        this.scheduledSources.delete(src);
        if (this.scheduledSources.size === 0) {
          this.callbacks.onAudioPlaybackChange?.(false);
          this.callbacks.onSpeakerChange?.(null, null);
        }
      };
      src.start(startAt);
    } catch {
      // Ignore malformed audio chunk
    }
  }

  public clearPlaybackQueue(): void {
    for (const src of Array.from(this.scheduledSources)) {
      try {
        src.onended = null;
        src.stop();
      } catch {
        // Already ended
      }
    }
    this.scheduledSources.clear();
    if (this.playCtx) {
      this.nextPlayTime = this.playCtx.currentTime;
    }
    this.callbacks.onAudioPlaybackChange?.(false);
  }

  public async startMic(): Promise<boolean> {
    if (this.micActive) return true;
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      this.callbacks.onError?.('MIC_UNAVAILABLE', 'Microphone API is not available in this browser.');
      return false;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      if (ctx.state === 'suspended') {
        await ctx.resume();
      }
      const source = ctx.createMediaStreamSource(stream);
      const srcRate = ctx.sampleRate;
      // Assign before async addModule so catch -> stopMic(false) always releases mic hardware on failure.
      this.micStream = stream;
      this.micCtx = ctx;
      this.micSource = source;

      const sendFloatChunk = (chunk: Float32Array) => {
        if (!this.micActive || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;
        const pcm = float32ToPcm16(chunk, srcRate, TARGET_INPUT_RATE);
        if (pcm.byteLength > 0) {
          this.ws.send(pcm.buffer);
        }
      };

      if (ctx.audioWorklet) {
        await ctx.audioWorklet.addModule(PCM_CAPTURE_WORKLET_URL);
        const node = new AudioWorkletNode(ctx, 'world-sim-pcm-capture');
        node.port.onmessage = (ev: MessageEvent<Float32Array>) => {
          if (ev.data) sendFloatChunk(ev.data);
        };
        source.connect(node);
        // Connect silently via zero-gain node so Chromium keeps AudioWorklet active without feedback
        const silent = ctx.createGain();
        silent.gain.value = 0;
        node.connect(silent);
        silent.connect(ctx.destination);
        this.micWorklet = node;
      } else {
        const proc = ctx.createScriptProcessor(4096, 1, 1);
        proc.onaudioprocess = (ev) => {
          sendFloatChunk(ev.inputBuffer.getChannelData(0));
        };
        source.connect(proc);
        proc.connect(ctx.destination);
        this.micScript = proc;
      }

      this.micActive = true;
      this.ensurePlayContext();
      return true;
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Microphone permission denied.';
      this.callbacks.onError?.('MIC_DENIED', `Microphone unavailable: ${msg}`);
      this.stopMic(false);
      return false;
    }
  }

  public stopMic(signalEnd = true): void {
    const wasActive = this.micActive;
    this.micActive = false;
    if (this.micWorklet) {
      this.micWorklet.disconnect();
      this.micWorklet = null;
    }
    if (this.micScript) {
      this.micScript.disconnect();
      this.micScript = null;
    }
    if (this.micSource) {
      this.micSource.disconnect();
      this.micSource = null;
    }
    if (this.micStream) {
      for (const track of this.micStream.getTracks()) track.stop();
      this.micStream = null;
    }
    if (this.micCtx) {
      void this.micCtx.close().catch(() => {});
      this.micCtx = null;
    }
    if (wasActive && signalEnd && this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'audio_end' }));
    }
  }

  public sendText(text: string): boolean {
    const cleaned = text.trim();
    if (!cleaned || !this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ensurePlayContext();
    this.ws.send(JSON.stringify({ type: 'text', text: cleaned }));
    return true;
  }

  public setPreferredTarget(villagerId: string | 'auto'): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify({ type: 'target', villagerId }));
  }

  public askNextSpeaker(villagerId?: string): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ensurePlayContext();
    this.ws.send(JSON.stringify({ type: 'next_speaker', villagerId: villagerId ?? '' }));
  }

  public endSession(): void {
    if (this.ending) return;
    this.ending = true;
    this.stopMic(false);
    this.clearPlaybackQueue();
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.setStatus('settling');
      this.ws.send(JSON.stringify({ type: 'end' }));
    } else {
      this.disconnect();
    }
  }

  private clearPing(): void {
    if (this.pingTimer !== null) {
      window.clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }

  public disconnect(): void {
    this.ending = true;
    this.clearPing();
    this.stopMic(false);
    this.clearPlaybackQueue();
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // Ignore
      }
      this.ws = null;
    }
    if (this.playCtx) {
      void this.playCtx.close().catch(() => {});
      this.playCtx = null;
      this.gainNode = null;
    }
    this.callbacks.onSpeakerChange?.(null, null);
    this.callbacks.onAudioPlaybackChange?.(false);
    if (this.status !== 'idle') {
      this.setStatus('closed');
    }
  }
}
