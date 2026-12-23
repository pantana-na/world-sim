/**
 * v2.12.2 Willowbrook Real-Asset Audio Engine:
 * 1. 3 Real Cozy Folk MP3 Soundtrack Tracks (`/music/*.mp3` — Kevin MacLeod) with non-repeating random shuffle,
 *    auto-advance on track end, Skip button, and smooth TTS voice ducking.
 * 2. 12 Preloaded Spatial Sound Effect MP3s (`/sfx/*.mp3`) for all 12 zones, Rain/Thunderstorm weather,
 *    Active Festivals, Bronze Town Bell, and Notification Chime (with graceful Web Audio fallback).
 * 3. Live Gemini TTS Voice Speech Queue (`POST /api/v1/tts/speak` -> `audio/wav` via gemini-3.8-flash-tts).
 * 4. Independent Music, SFX & Voice volume sliders (0..1) and mute toggles persisted to localStorage.
 */

import type { WeatherType, ZoneId } from '../types/world';

export interface MusicTrackSpec {
  id: string;
  title: string;
  artist: string;
  mood: string;
  url: string;
}

export const COZY_SOUNDTRACK_TRACKS: readonly MusicTrackSpec[] = [
  {
    id: 'celtic-impulse',
    title: 'Celtic Impulse',
    artist: 'Kevin MacLeod',
    mood: 'lively celtic village folk',
    url: '/music/celtic-impulse-kevin-macleod-main-version-18633-02-38.mp3',
  },
  {
    id: 'folk-round',
    title: 'Folk Round',
    artist: 'Kevin MacLeod',
    mood: 'warm tavern medieval round',
    url: '/music/folk-round-kevin-macleod-main-version-18634-03-03.mp3',
  },
  {
    id: 'hidden-past',
    title: 'Hidden Past',
    artist: 'Kevin MacLeod',
    mood: 'gentle pastoral acoustic tale',
    url: '/music/hidden-past-kevin-macleod-main-version-18636-03-12.mp3',
  },
] as const;

export const SFX_ASSET_URLS = {
  innHearth: '/sfx/ambience_inn_hearth.mp3',
  forgeAnvil: '/sfx/ambience_forge_anvil.mp3',
  creekWater: '/sfx/ambience_creek_water.mp3',
  parkBirds: '/sfx/ambience_park_birds.mp3',
  squareBustle: '/sfx/ambience_square_bustle.mp3',
  workshop: '/sfx/ambience_workshop.mp3',
  libraryHush: '/sfx/ambience_library_hush.mp3',
  weatherRain: '/sfx/weather_rain.mp3',
  weatherThunder: '/sfx/weather_thunder.mp3',
  festival: '/sfx/ambience_festival.mp3',
  townBell: '/sfx/sfx_town_bell.mp3',
  chime: '/sfx/sfx_chime.mp3',
} as const;

export interface ZoneSoundProfile {
  zoneId: ZoneId;
  label: string;
  sfxUrl: string;
  baseGain: number;
  accentKind: 'hearth_murmur' | 'forge_anvil' | 'water_ripple' | 'park_birds' | 'workshop' | 'square_chatter' | 'quiet_study';
}

export function getZoneSoundProfile(zoneId: ZoneId): ZoneSoundProfile {
  switch (zoneId) {
    case 'inn':
      return { zoneId, label: 'Lantern Inn Hearth & Murmur', sfxUrl: SFX_ASSET_URLS.innHearth, baseGain: 0.42, accentKind: 'hearth_murmur' };
    case 'forge':
      return { zoneId, label: 'Ember Forge Furnace & Anvil', sfxUrl: SFX_ASSET_URLS.forgeAnvil, baseGain: 0.36, accentKind: 'forge_anvil' };
    case 'dock':
      return { zoneId, label: 'Willow Creek Flowing Water', sfxUrl: SFX_ASSET_URLS.creekWater, baseGain: 0.44, accentKind: 'water_ripple' };
    case 'park':
      return { zoneId, label: 'Whispering Park Breeze & Birds', sfxUrl: SFX_ASSET_URLS.parkBirds, baseGain: 0.38, accentKind: 'park_birds' };
    case 'bakery':
      return { zoneId, label: 'Sunlit Bakery Warm Oven', sfxUrl: SFX_ASSET_URLS.innHearth, baseGain: 0.30, accentKind: 'hearth_murmur' };
    case 'mill':
    case 'kiln':
    case 'tailor':
      return { zoneId, label: 'Artisan Workshop Ambience', sfxUrl: SFX_ASSET_URLS.workshop, baseGain: 0.34, accentKind: 'workshop' };
    case 'library':
    case 'herbal_shop':
      return { zoneId, label: 'Quiet Sanctuary Hush', sfxUrl: SFX_ASSET_URLS.libraryHush, baseGain: 0.24, accentKind: 'quiet_study' };
    case 'farm':
      return { zoneId, label: 'Meadow Wind & Crops', sfxUrl: SFX_ASSET_URLS.parkBirds, baseGain: 0.35, accentKind: 'park_birds' };
    case 'town_square':
    default:
      return { zoneId: 'town_square', label: 'Town Square Village Bustle', sfxUrl: SFX_ASSET_URLS.squareBustle, baseGain: 0.38, accentKind: 'square_chatter' };
  }
}

/** Pick a random next track index strictly different from `currentIndex` (non-repeating shuffle). */
export function pickNextRandomTrackIndex(
  currentIndex: number,
  trackCount = COZY_SOUNDTRACK_TRACKS.length,
  rng: () => number = Math.random,
): number {
  if (trackCount <= 1) return 0;
  const candidates: number[] = [];
  for (let i = 0; i < trackCount; i++) {
    if (i !== currentIndex) candidates.push(i);
  }
  const pick = Math.floor(Math.max(0, Math.min(0.999999, rng())) * candidates.length);
  return candidates[pick] ?? 0;
}

export interface AudioDebugState {
  audioEnabled: boolean;
  musicEnabled: boolean;
  sfxEnabled: boolean;
  voiceEnabled: boolean;
  musicVolume: number;
  sfxVolume: number;
  voiceVolume: number;
  currentTrackId: string;
  currentTrackTitle: string;
  currentTrackUrl: string;
  currentZone: ZoneId;
  zoneAmbienceLabel: string;
  zoneSfxUrl: string;
  weather: WeatherType;
  festivalActive: boolean;
  ttsSpeaking: boolean;
  lastTtsSpeaker: string | null;
  lastTtsVoice: string | null;
  lastTtsModel: string | null;
  ttsCount: number;
  activeSpeechGroupKey: string | null;
  activeSpeechItemKey: string | null;
}

export interface SpeechBatchItem {
  speakerId: string;
  text: string;
  mood?: string;
  itemKey?: string;
}

interface TtsPrefetchResult {
  blob: Blob;
  voice: string | null;
  model: string | null;
}

interface TtsQueueItem {
  id: number;
  speakerId: string;
  text: string;
  mood?: string;
  groupKey?: string | null;
  itemKey?: string | null;
  controller: AbortController | null;
  fetchPromise: Promise<TtsPrefetchResult | null>;
  cancelled: boolean;
}

const STORAGE_KEY = 'willowbrook_audio_mixer_v1';

function clampUnit(v: number): number {
  if (!Number.isFinite(v)) return 0.5;
  return Math.max(0, Math.min(1, v));
}

export class VillageSoundscape {
  private enabled = false;
  private musicEnabled = true;
  private sfxEnabled = true;
  private voiceEnabled = true;
  private musicVolume = 0.45;
  private sfxVolume = 0.65;
  private voiceVolume = 0.9;

  private musicAudio: HTMLAudioElement | null = null;
  private zoneAudio: HTMLAudioElement | null = null;
  private zoneAudioUrl = '';
  private weatherAudio: HTMLAudioElement | null = null;
  private weatherAudioUrl = '';
  private festivalAudio: HTMLAudioElement | null = null;
  private preloadedOneShots: Map<string, HTMLAudioElement> = new Map();
  private activeTtsAudio: HTMLAudioElement | null = null;

  private weather: WeatherType = 'SUNNY';
  private currentZone: ZoneId = 'town_square';
  private festivalActive = false;

  private trackIndex: number = pickNextRandomTrackIndex(-1);

  private ttsQueue: TtsQueueItem[] = [];
  private ttsPlaying = false;
  private externalSpeechActive = false;
  private nextTtsId = 1;
  private ttsDrainGen = 0;
  private activeTtsItem: TtsQueueItem | null = null;
  private activeTtsStop: (() => void) | null = null;
  private lastTtsSpeaker: string | null = null;
  private lastTtsVoice: string | null = null;
  private lastTtsModel: string | null = null;
  private ttsCount = 0;
  private onStateChange: ((s: AudioDebugState) => void) | null = null;

  constructor() {
    this.loadSavedLevels();
  }

  private loadSavedLevels(): void {
    if (typeof window === 'undefined' || !window.localStorage) return;
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw) as Partial<{
        musicVolume: number;
        sfxVolume: number;
        voiceVolume: number;
        musicEnabled: boolean;
        sfxEnabled: boolean;
        voiceEnabled: boolean;
      }>;
      if (typeof parsed.musicVolume === 'number') this.musicVolume = clampUnit(parsed.musicVolume);
      if (typeof parsed.sfxVolume === 'number') this.sfxVolume = clampUnit(parsed.sfxVolume);
      if (typeof parsed.voiceVolume === 'number') this.voiceVolume = clampUnit(parsed.voiceVolume);
      if (typeof parsed.musicEnabled === 'boolean') this.musicEnabled = parsed.musicEnabled;
      if (typeof parsed.sfxEnabled === 'boolean') this.sfxEnabled = parsed.sfxEnabled;
      if (typeof parsed.voiceEnabled === 'boolean') this.voiceEnabled = parsed.voiceEnabled;
    } catch {
      // Ignore malformed storage entries
    }
  }

  private persistLevels(): void {
    if (typeof window === 'undefined' || !window.localStorage) return;
    try {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          musicVolume: this.musicVolume,
          sfxVolume: this.sfxVolume,
          voiceVolume: this.voiceVolume,
          musicEnabled: this.musicEnabled,
          sfxEnabled: this.sfxEnabled,
          voiceEnabled: this.voiceEnabled,
        }),
      );
    } catch {
      // Ignore storage quota issues
    }
  }

  public bindStateListener(cb: (s: AudioDebugState) => void): void {
    this.onStateChange = cb;
    this.publishState();
  }

  public isEnabled(): boolean {
    return this.enabled;
  }

  public isVoiceEnabled(): boolean {
    return this.voiceEnabled;
  }

  public isMusicEnabled(): boolean {
    return this.musicEnabled;
  }

  public isSfxEnabled(): boolean {
    return this.sfxEnabled;
  }

  public getCurrentTrack(): MusicTrackSpec {
    return COZY_SOUNDTRACK_TRACKS[this.trackIndex] ?? COZY_SOUNDTRACK_TRACKS[0];
  }

  public getAudioState(): AudioDebugState {
    const track = this.getCurrentTrack();
    const zoneProf = getZoneSoundProfile(this.currentZone);
    return {
      audioEnabled: this.enabled,
      musicEnabled: this.musicEnabled,
      sfxEnabled: this.sfxEnabled,
      voiceEnabled: this.voiceEnabled,
      musicVolume: this.musicVolume,
      sfxVolume: this.sfxVolume,
      voiceVolume: this.voiceVolume,
      currentTrackId: track.id,
      currentTrackTitle: track.title,
      currentTrackUrl: track.url,
      currentZone: this.currentZone,
      zoneAmbienceLabel: this.festivalActive ? `Festival Celebration + ${zoneProf.label}` : zoneProf.label,
      zoneSfxUrl: zoneProf.sfxUrl,
      weather: this.weather,
      festivalActive: this.festivalActive,
      ttsSpeaking: this.ttsPlaying || this.externalSpeechActive,
      lastTtsSpeaker: this.lastTtsSpeaker,
      lastTtsVoice: this.lastTtsVoice,
      lastTtsModel: this.lastTtsModel,
      ttsCount: this.ttsCount,
      activeSpeechGroupKey: this.activeTtsItem?.groupKey ?? null,
      activeSpeechItemKey: this.activeTtsItem?.itemKey ?? null,
    };
  }

  private publishState(): void {
    const st = this.getAudioState();
    if (typeof window !== 'undefined') {
      (window as unknown as { __WORLD_SIM_AUDIO_STATE__?: AudioDebugState }).__WORLD_SIM_AUDIO_STATE__ = st;
    }
    if (this.onStateChange) {
      this.onStateChange(st);
    }
  }

  private canUseHtmlAudio(): boolean {
    return typeof window !== 'undefined' && typeof Audio !== 'undefined';
  }

  private preloadSfxClips(): void {
    if (!this.canUseHtmlAudio()) return;
    for (const url of [SFX_ASSET_URLS.townBell, SFX_ASSET_URLS.chime]) {
      if (!this.preloadedOneShots.has(url)) {
        const el = new Audio(url);
        el.preload = 'auto';
        this.preloadedOneShots.set(url, el);
      }
    }
  }

  public toggle(): boolean {
    this.enabled = !this.enabled;
    if (this.enabled) {
      this.preloadSfxClips();
      this.syncMusicPlayback();
      this.syncSpatialSfx();
      this.playChime();
    } else {
      this.pauseAllLoops();
    }
    this.publishState();
    return this.enabled;
  }

  public setExternalSpeechActive(active: boolean): void {
    if (this.externalSpeechActive === active) return;
    this.externalSpeechActive = active;
    this.applyMusicVolumeNow();
    this.publishState();
  }

  /** Stop & clear all queued and currently playing TTS items without disabling voice globally. */
  public stopAllSpeech(): void {
    this.ttsDrainGen += 1;
    for (const queued of this.ttsQueue) {
      queued.cancelled = true;
      queued.controller?.abort();
    }
    this.ttsQueue = [];
    if (this.activeTtsItem) {
      this.activeTtsItem.cancelled = true;
      this.activeTtsItem.controller?.abort();
      this.activeTtsItem = null;
    }
    if (this.activeTtsStop) {
      const stop = this.activeTtsStop;
      this.activeTtsStop = null;
      stop();
    } else if (this.activeTtsAudio) {
      this.activeTtsAudio.pause();
      this.activeTtsAudio = null;
    }
    this.ttsPlaying = false;
    this.applyMusicVolumeNow();
    this.publishState();
  }

  public setVoiceEnabled(on: boolean): void {
    this.voiceEnabled = on;
    if (!on) {
      this.stopAllSpeech();
    }
    this.persistLevels();
    this.publishState();
  }

  public setMusicEnabled(on: boolean): void {
    this.musicEnabled = on;
    this.syncMusicPlayback();
    this.persistLevels();
    this.publishState();
  }

  public setSfxEnabled(on: boolean): void {
    this.sfxEnabled = on;
    this.syncSpatialSfx();
    this.persistLevels();
    this.publishState();
  }

  public setMusicVolume(level: number): void {
    this.musicVolume = clampUnit(level);
    this.applyMusicVolumeNow();
    this.persistLevels();
    this.publishState();
  }

  public setSfxVolume(level: number): void {
    this.sfxVolume = clampUnit(level);
    this.applySfxVolumesNow();
    this.persistLevels();
    this.publishState();
  }

  public setVoiceVolume(level: number): void {
    this.voiceVolume = clampUnit(level);
    if (this.activeTtsAudio) {
      this.activeTtsAudio.volume = this.voiceVolume;
    }
    this.persistLevels();
    this.publishState();
  }

  public skipTrack(): MusicTrackSpec {
    this.trackIndex = pickNextRandomTrackIndex(this.trackIndex);
    if (this.enabled && this.musicEnabled) {
      this.startCurrentMusicTrack();
    }
    this.publishState();
    return this.getCurrentTrack();
  }

  public setWeather(condition: WeatherType): void {
    this.weather = condition;
    this.syncSpatialSfx();
    this.publishState();
  }

  public updateWorldAudio(opts: {
    zone: ZoneId;
    weather: WeatherType;
    hasActiveFestival: boolean;
  }): void {
    const changed =
      opts.zone !== this.currentZone ||
      opts.weather !== this.weather ||
      opts.hasActiveFestival !== this.festivalActive;
    this.currentZone = opts.zone;
    this.weather = opts.weather;
    this.festivalActive = opts.hasActiveFestival;
    if (changed) {
      this.syncSpatialSfx();
      this.publishState();
    }
  }

  /**
   * Enqueue spoken speech via live Gemini TTS (`POST /api/v1/tts/speak`) with gentle music ducking.
   * v2.24: Starts synthesizing/fetching audio immediately in parallel (prefetch) while playing queued
   * clips strictly in FIFO order, eliminating dead silence between Rowan's line and the NPC's reply.
   * Returns a queue item ID that can be passed to `cancelSpeech()` (e.g. if `/chat` returns 403/429).
   */
  public enqueueSpeech(speakerId: string, text: string, mood?: string): number | null {
    const cleaned = text.trim();
    if (!this.voiceEnabled || !cleaned) return null;
    const clipped = cleaned.slice(0, 380);
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const item: TtsQueueItem = {
      id: this.nextTtsId++,
      speakerId,
      text: clipped,
      mood,
      controller,
      fetchPromise: this.prefetchTtsAudio(speakerId, clipped, mood, controller?.signal, 1),
      cancelled: false,
    };
    this.ttsQueue.push(item);
    if (!this.ttsPlaying) {
      void this.drainTtsQueue();
    }
    return item.id;
  }

  /**
   * v2.25: 1-click parallel batch TTS playback (for multi-turn NPC conversations & tabloid Chronicle).
   * Synthesizes all items in parallel up to `concurrency` (default 4) with exponential retry,
   * while playing completed WAV clips strictly FIFO as soon as the first line is ready.
   */
  public enqueueBatch(
    items: SpeechBatchItem[],
    opts: { groupKey?: string; concurrency?: number; maxRetries?: number; replaceQueue?: boolean } = {},
  ): number[] {
    const valid = items
      .map((it) => ({ ...it, text: it.text.trim().slice(0, 380) }))
      .filter((it) => it.text.length > 0);
    if (valid.length === 0) return [];
    if (!this.voiceEnabled) {
      this.voiceEnabled = true;
      this.persistLevels();
    }
    if (opts.replaceQueue !== false) {
      this.stopAllSpeech();
    }
    const concurrency = Math.max(1, Math.min(6, opts.concurrency ?? 4));
    const maxRetries = Math.max(0, Math.min(3, opts.maxRetries ?? 2));
    const groupKey = opts.groupKey ?? null;

    let inFlight = 0;
    const waiters: Array<() => void> = [];
    const acquire = async (): Promise<void> => {
      if (inFlight < concurrency) {
        inFlight += 1;
        return;
      }
      await new Promise<void>((resolve) => waiters.push(resolve));
      inFlight += 1;
    };
    const release = (): void => {
      inFlight = Math.max(0, inFlight - 1);
      const next = waiters.shift();
      if (next) next();
    };

    const ids: number[] = [];
    for (const spec of valid) {
      const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
      const fetchPromise = (async (): Promise<TtsPrefetchResult | null> => {
        await acquire();
        try {
          if (controller?.signal.aborted) return null;
          return await this.prefetchTtsAudio(
            spec.speakerId,
            spec.text,
            spec.mood,
            controller?.signal,
            maxRetries,
          );
        } finally {
          release();
        }
      })();
      const qItem: TtsQueueItem = {
        id: this.nextTtsId++,
        speakerId: spec.speakerId,
        text: spec.text,
        mood: spec.mood,
        groupKey,
        itemKey: spec.itemKey ?? null,
        controller,
        fetchPromise,
        cancelled: false,
      };
      this.ttsQueue.push(qItem);
      ids.push(qItem.id);
    }
    if (!this.ttsPlaying) {
      void this.drainTtsQueue();
    } else {
      this.publishState();
    }
    return ids;
  }

  /** Cancel a queued or currently-playing speech item (aborts its in-flight fetch if not yet played). */
  public cancelSpeech(id: number | null): void {
    if (id === null) return;
    if (this.activeTtsItem && this.activeTtsItem.id === id) {
      this.activeTtsItem.cancelled = true;
      this.activeTtsItem.controller?.abort();
      if (this.activeTtsStop) {
        const stop = this.activeTtsStop;
        this.activeTtsStop = null;
        stop();
      }
      return;
    }
    const idx = this.ttsQueue.findIndex((q) => q.id === id);
    if (idx !== -1) {
      const [removed] = this.ttsQueue.splice(idx, 1);
      if (removed) {
        removed.cancelled = true;
        removed.controller?.abort();
      }
    }
  }

  private async prefetchTtsAudio(
    speakerId: string,
    text: string,
    mood: string | undefined,
    signal: AbortSignal | undefined,
    maxRetries = 1,
  ): Promise<TtsPrefetchResult | null> {
    if (typeof fetch === 'undefined' || !this.canUseHtmlAudio()) return null;
    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      if (signal?.aborted) return null;
      try {
        const res = await fetch('/api/v1/tts/speak', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            speakerId,
            text,
            mood: mood ?? null,
          }),
          signal,
        });
        if (!res.ok) {
          if (attempt < maxRetries && (res.status === 429 || res.status >= 500)) {
            await new Promise<void>((r) => setTimeout(r, 350 * (attempt + 1)));
            continue;
          }
          return null;
        }
        const voice = res.headers.get('X-TTS-Voice');
        const model = res.headers.get('X-TTS-Model');
        const blob = await res.blob();
        if (blob.size <= 44) return null;
        return { blob, voice, model };
      } catch {
        if (signal?.aborted) return null;
        if (attempt < maxRetries) {
          await new Promise<void>((r) => setTimeout(r, 350 * (attempt + 1)));
          continue;
        }
        return null;
      }
    }
    return null;
  }

  private async drainTtsQueue(): Promise<void> {
    if (this.ttsPlaying) return;
    const gen = ++this.ttsDrainGen;
    this.ttsPlaying = true;
    this.applyMusicVolumeNow();
    this.publishState();

    try {
      while (this.ttsQueue.length > 0 && this.voiceEnabled && this.ttsDrainGen === gen) {
        const item = this.ttsQueue.shift();
        if (!item || item.cancelled) continue;
        this.activeTtsItem = item;
        await this.playOneTtsItem(item, gen);
        if (this.activeTtsItem === item) {
          this.activeTtsItem = null;
        }
      }
    } finally {
      if (this.ttsDrainGen === gen) {
        this.ttsPlaying = false;
        this.activeTtsAudio = null;
        this.activeTtsItem = null;
        this.activeTtsStop = null;
        this.applyMusicVolumeNow();
        this.publishState();
      }
    }
  }

  private async playOneTtsItem(item: TtsQueueItem, gen: number): Promise<void> {
    try {
      const result = await item.fetchPromise;
      if (!result || item.cancelled || !this.voiceEnabled || this.ttsDrainGen !== gen) return;
      const url = URL.createObjectURL(result.blob);
      const audio = new Audio(url);
      audio.volume = this.voiceVolume;
      this.activeTtsAudio = audio;
      this.lastTtsSpeaker = item.speakerId;
      this.lastTtsVoice = result.voice;
      this.lastTtsModel = result.model;
      this.ttsCount += 1;
      this.publishState();

      await new Promise<void>((resolve) => {
        let done = false;
        const finish = () => {
          if (done) return;
          done = true;
          if (this.activeTtsStop === stop) {
            this.activeTtsStop = null;
          }
          if (this.activeTtsAudio === audio) {
            this.activeTtsAudio = null;
          }
          URL.revokeObjectURL(url);
          resolve();
        };
        const stop = () => {
          try {
            audio.pause();
          } catch {
            // Ignore pause errors during teardown
          }
          finish();
        };
        this.activeTtsStop = stop;
        audio.onended = finish;
        audio.onerror = finish;
        void audio.play().catch(() => finish());
      });
    } catch {
      // Fail gracefully without interrupting gameplay
    }
  }

  public playChime(_freq = 659.25): void {
    if (!this.enabled || !this.sfxEnabled || this.sfxVolume <= 0) return;
    this.playOneShot(SFX_ASSET_URLS.chime, 0.55 * this.sfxVolume);
  }

  public playBell(): void {
    if (!this.enabled || !this.sfxEnabled || this.sfxVolume <= 0) return;
    this.playOneShot(SFX_ASSET_URLS.townBell, 0.78 * this.sfxVolume);
  }

  private playOneShot(url: string, volume: number): void {
    if (!this.canUseHtmlAudio()) return;
    try {
      const el = new Audio(url);
      el.volume = clampUnit(volume);
      void el.play().catch(() => {});
    } catch {
      // Ignore browser autoplay restrictions safely
    }
  }

  private applyMusicVolumeNow(): void {
    if (!this.musicAudio) return;
    const base = this.enabled && this.musicEnabled ? this.musicVolume : 0;
    const ducked = this.ttsPlaying || this.externalSpeechActive;
    this.musicAudio.volume = clampUnit(ducked ? base * 0.28 : base);
  }

  private startCurrentMusicTrack(): void {
    if (!this.canUseHtmlAudio()) return;
    const track = this.getCurrentTrack();
    if (!this.musicAudio) {
      this.musicAudio = new Audio();
      this.musicAudio.preload = 'auto';
      this.musicAudio.onended = () => {
        if (this.enabled && this.musicEnabled) {
          this.skipTrack();
        }
      };
    }
    this.musicAudio.src = track.url;
    this.applyMusicVolumeNow();
    void this.musicAudio.play().catch(() => {});
  }

  private syncMusicPlayback(): void {
    if (!this.canUseHtmlAudio()) return;
    if (!this.enabled || !this.musicEnabled) {
      if (this.musicAudio) this.musicAudio.pause();
      return;
    }
    if (!this.musicAudio || !this.musicAudio.src) {
      this.startCurrentMusicTrack();
    } else {
      this.applyMusicVolumeNow();
      void this.musicAudio.play().catch(() => {});
    }
  }

  private ensureLoopChannel(
    current: HTMLAudioElement | null,
    currentUrl: string,
    targetUrl: string,
    volume: number,
  ): { el: HTMLAudioElement | null; url: string } {
    if (!this.canUseHtmlAudio() || !this.enabled || !this.sfxEnabled || !targetUrl || volume <= 0.001) {
      if (current) current.pause();
      return { el: current, url: currentUrl };
    }
    const el = current ?? new Audio();
    el.loop = true;
    el.preload = 'auto';
    if (currentUrl !== targetUrl) {
      el.src = targetUrl;
    }
    el.volume = clampUnit(volume);
    void el.play().catch(() => {});
    return { el, url: targetUrl };
  }

  private applySfxVolumesNow(): void {
    const zoneProf = getZoneSoundProfile(this.currentZone);
    if (this.zoneAudio) {
      this.zoneAudio.volume = clampUnit(
        this.enabled && this.sfxEnabled ? zoneProf.baseGain * this.sfxVolume : 0,
      );
    }
    if (this.weatherAudio) {
      const wGain = this.weather === 'THUNDERSTORM' ? 0.55 : this.weather === 'RAIN' ? 0.42 : 0;
      this.weatherAudio.volume = clampUnit(
        this.enabled && this.sfxEnabled ? wGain * this.sfxVolume : 0,
      );
    }
    if (this.festivalAudio) {
      this.festivalAudio.volume = clampUnit(
        this.enabled && this.sfxEnabled && this.festivalActive ? 0.36 * this.sfxVolume : 0,
      );
    }
  }

  private syncSpatialSfx(): void {
    const zoneProf = getZoneSoundProfile(this.currentZone);
    const zRes = this.ensureLoopChannel(
      this.zoneAudio,
      this.zoneAudioUrl,
      zoneProf.sfxUrl,
      zoneProf.baseGain * this.sfxVolume,
    );
    this.zoneAudio = zRes.el;
    this.zoneAudioUrl = zRes.url;

    const weatherUrl =
      this.weather === 'THUNDERSTORM'
        ? SFX_ASSET_URLS.weatherThunder
        : this.weather === 'RAIN'
          ? SFX_ASSET_URLS.weatherRain
          : '';
    const weatherGain = this.weather === 'THUNDERSTORM' ? 0.55 : this.weather === 'RAIN' ? 0.42 : 0;
    const wRes = this.ensureLoopChannel(
      this.weatherAudio,
      this.weatherAudioUrl,
      weatherUrl,
      weatherGain * this.sfxVolume,
    );
    this.weatherAudio = wRes.el;
    this.weatherAudioUrl = wRes.url;

    const fRes = this.ensureLoopChannel(
      this.festivalAudio,
      this.festivalAudio ? SFX_ASSET_URLS.festival : '',
      this.festivalActive ? SFX_ASSET_URLS.festival : '',
      this.festivalActive ? 0.36 * this.sfxVolume : 0,
    );
    this.festivalAudio = fRes.el;
  }

  private pauseAllLoops(): void {
    if (this.musicAudio) this.musicAudio.pause();
    if (this.zoneAudio) this.zoneAudio.pause();
    if (this.weatherAudio) this.weatherAudio.pause();
    if (this.festivalAudio) this.festivalAudio.pause();
  }
}
