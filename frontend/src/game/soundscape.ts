/**
 * v2.6 Cozy Village Audio Engine:
 * 1. Zone- & Event-Aware Spatial Sound Effects (Inn hearth/chatter, Forge fire/anvil, Dock creek, Park birds,
 *    Bakery oven, Mill/Kiln workshops, Rain/Thunder weather, Active Festival chimes/chatter).
 * 2. 5-Track Cozy Village Random-Shuffle Soundtrack (zero external assets, 100% CSP 'self' compliant).
 * 3. Live Gemini TTS Voice Speech Queue (`POST /api/v1/tts/speak` -> `audio/wav` via gemini-3.8-flash-tts).
 */

import type { WeatherType, ZoneId } from '../types/world';

export interface MusicTrackSpec {
  id: string;
  title: string;
  mood: string;
  tempoBpm: number;
  notesHz: readonly number[];
  bassHz: readonly number[];
  waveform: OscillatorType;
}

export const COZY_SOUNDTRACK_TRACKS: readonly MusicTrackSpec[] = [
  {
    id: 'morning-waltz',
    title: 'Sunlit Morning Waltz',
    mood: 'bright pastoral harp',
    tempoBpm: 96,
    notesHz: [523.25, 659.25, 783.99, 659.25, 587.33, 783.99, 880.0, 783.99, 659.25, 587.33, 523.25, 392.0],
    bassHz: [130.81, 196.0, 146.83, 196.0],
    waveform: 'triangle',
  },
  {
    id: 'hearth-lantern-ballad',
    title: 'Hearth & Lantern Ballad',
    mood: 'warm inn folk lute',
    tempoBpm: 82,
    notesHz: [392.0, 493.88, 587.33, 659.25, 587.33, 493.88, 440.0, 493.88, 392.0, 329.63, 392.0, 493.88],
    bassHz: [196.0, 146.83, 164.81, 146.83],
    waveform: 'sine',
  },
  {
    id: 'market-square-jig',
    title: 'Market Square Folk Jig',
    mood: 'lively artisan dance',
    tempoBpm: 118,
    notesHz: [587.33, 659.25, 739.99, 880.0, 739.99, 659.25, 587.33, 493.88, 587.33, 739.99, 880.0, 987.77],
    bassHz: [146.83, 220.0, 196.0, 220.0],
    waveform: 'triangle',
  },
  {
    id: 'rain-starlight-library',
    title: 'Rain on Starlight Library',
    mood: 'gentle celesta nocturne',
    tempoBpm: 72,
    notesHz: [440.0, 523.25, 659.25, 783.99, 659.25, 523.25, 493.88, 587.33, 659.25, 523.25, 440.0, 392.0],
    bassHz: [110.0, 130.81, 146.83, 164.81],
    waveform: 'sine',
  },
  {
    id: 'willow-creek-twilight',
    title: 'Willow Creek Twilight',
    mood: 'serene riverside shimmer',
    tempoBpm: 78,
    notesHz: [349.23, 440.0, 523.25, 659.25, 587.33, 523.25, 440.0, 392.0, 349.23, 440.0, 493.88, 523.25],
    bassHz: [174.61, 130.81, 146.83, 130.81],
    waveform: 'sine',
  },
] as const;

export interface ZoneSoundProfile {
  zoneId: ZoneId;
  label: string;
  bedFilterHz: number;
  bedGain: number;
  accentKind: 'hearth_murmur' | 'forge_anvil' | 'water_ripple' | 'park_birds' | 'workshop' | 'square_chatter' | 'quiet_study';
}

export function getZoneSoundProfile(zoneId: ZoneId): ZoneSoundProfile {
  switch (zoneId) {
    case 'inn':
      return { zoneId, label: 'Lantern Inn Hearth & Murmur', bedFilterHz: 540, bedGain: 0.022, accentKind: 'hearth_murmur' };
    case 'forge':
      return { zoneId, label: 'Ember Forge Furnace & Anvil', bedFilterHz: 320, bedGain: 0.024, accentKind: 'forge_anvil' };
    case 'dock':
      return { zoneId, label: 'Willow Creek Flowing Water', bedFilterHz: 880, bedGain: 0.026, accentKind: 'water_ripple' };
    case 'park':
      return { zoneId, label: 'Whispering Park Breeze & Birds', bedFilterHz: 620, bedGain: 0.015, accentKind: 'park_birds' };
    case 'bakery':
      return { zoneId, label: 'Sunlit Bakery Warm Oven', bedFilterHz: 460, bedGain: 0.016, accentKind: 'hearth_murmur' };
    case 'mill':
    case 'kiln':
    case 'tailor':
      return { zoneId, label: 'Artisan Workshop Ambience', bedFilterHz: 410, bedGain: 0.017, accentKind: 'workshop' };
    case 'library':
    case 'herbal_shop':
      return { zoneId, label: 'Quiet Sanctuary Hush', bedFilterHz: 260, bedGain: 0.008, accentKind: 'quiet_study' };
    case 'farm':
      return { zoneId, label: 'Meadow Wind & Crops', bedFilterHz: 560, bedGain: 0.016, accentKind: 'park_birds' };
    case 'town_square':
    default:
      return { zoneId: 'town_square', label: 'Town Square Village Bustle', bedFilterHz: 640, bedGain: 0.019, accentKind: 'square_chatter' };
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
  currentTrackId: string;
  currentTrackTitle: string;
  currentZone: ZoneId;
  zoneAmbienceLabel: string;
  weather: WeatherType;
  festivalActive: boolean;
  ttsSpeaking: boolean;
  lastTtsSpeaker: string | null;
  lastTtsVoice: string | null;
  lastTtsModel: string | null;
  ttsCount: number;
}

interface TtsQueueItem {
  speakerId: string;
  text: string;
  mood?: string;
}

export class VillageSoundscape {
  private ctx: AudioContext | null = null;
  private enabled = false;
  private musicEnabled = true;
  private sfxEnabled = true;
  private voiceEnabled = true;
  private musicVolume = 0.24;
  private sfxVolume = 0.85;

  private musicGain: GainNode | null = null;
  private sfxGain: GainNode | null = null;
  private bedGain: GainNode | null = null;
  private bedFilter: BiquadFilterNode | null = null;

  private weather: WeatherType = 'SUNNY';
  private currentZone: ZoneId = 'town_square';
  private festivalActive = false;

  private trackIndex: number = pickNextRandomTrackIndex(-1);
  private stepIndex = 0;
  private trackLoopsRemaining = 4;
  private musicTimer: number | null = null;
  private sfxTimer: number | null = null;

  private ttsQueue: TtsQueueItem[] = [];
  private ttsPlaying = false;
  private lastTtsSpeaker: string | null = null;
  private lastTtsVoice: string | null = null;
  private lastTtsModel: string | null = null;
  private ttsCount = 0;
  private onStateChange: ((s: AudioDebugState) => void) | null = null;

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
      currentTrackId: track.id,
      currentTrackTitle: track.title,
      currentZone: this.currentZone,
      zoneAmbienceLabel: this.festivalActive ? `Festival Celebration + ${zoneProf.label}` : zoneProf.label,
      weather: this.weather,
      festivalActive: this.festivalActive,
      ttsSpeaking: this.ttsPlaying,
      lastTtsSpeaker: this.lastTtsSpeaker,
      lastTtsVoice: this.lastTtsVoice,
      lastTtsModel: this.lastTtsModel,
      ttsCount: this.ttsCount,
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

  public toggle(): boolean {
    this.enabled = !this.enabled;
    if (this.enabled) {
      this.ensureAudio();
      this.applySpatialMix();
      this.startSchedulers();
      this.playChime(523.25);
    } else {
      this.stopSchedulers();
      if (this.bedGain && this.ctx) {
        this.bedGain.gain.setTargetAtTime(0, this.ctx.currentTime, 0.15);
      }
      if (this.musicGain && this.ctx) {
        this.musicGain.gain.setTargetAtTime(0, this.ctx.currentTime, 0.15);
      }
    }
    this.publishState();
    return this.enabled;
  }

  public setVoiceEnabled(on: boolean): void {
    this.voiceEnabled = on;
    if (!on) {
      this.ttsQueue = [];
    }
    this.publishState();
  }

  public setMusicEnabled(on: boolean): void {
    this.musicEnabled = on;
    if (this.musicGain && this.ctx) {
      this.musicGain.gain.setTargetAtTime(this.enabled && on ? 0.24 : 0, this.ctx.currentTime, 0.2);
    }
    this.publishState();
  }

  public setSfxEnabled(on: boolean): void {
    this.sfxEnabled = on;
    this.applySpatialMix();
    this.publishState();
  }

  public setMusicVolume(level: number): void {
    this.musicVolume = Math.max(0, Math.min(1, level)) * 0.4;
    if (this.musicGain && this.ctx && this.enabled && this.musicEnabled) {
      this.musicGain.gain.setTargetAtTime(this.ttsPlaying ? this.musicVolume * 0.35 : this.musicVolume, this.ctx.currentTime, 0.15);
    }
  }

  public setSfxVolume(level: number): void {
    this.sfxVolume = Math.max(0, Math.min(1, level));
    if (this.sfxGain && this.ctx) {
      this.sfxGain.gain.setTargetAtTime(this.sfxVolume, this.ctx.currentTime, 0.15);
    }
  }

  public skipTrack(): MusicTrackSpec {
    this.trackIndex = pickNextRandomTrackIndex(this.trackIndex);
    this.stepIndex = 0;
    this.trackLoopsRemaining = 4;
    if (this.enabled && this.musicEnabled) {
      this.restartMusicLoop();
    }
    this.publishState();
    return this.getCurrentTrack();
  }

  public setWeather(condition: WeatherType): void {
    this.weather = condition;
    if (this.enabled) {
      this.applySpatialMix();
    }
    this.publishState();
  }

  public updateWorldAudio(opts: {
    zone: ZoneId;
    weather: WeatherType;
    hasActiveFestival: boolean;
  }): void {
    const changed =
      this.currentZone !== opts.zone ||
      this.weather !== opts.weather ||
      this.festivalActive !== opts.hasActiveFestival;
    this.currentZone = opts.zone;
    this.weather = opts.weather;
    this.festivalActive = opts.hasActiveFestival;
    if (this.enabled && changed) {
      this.applySpatialMix();
    }
    if (changed) {
      this.publishState();
    }
  }

  public enqueueSpeech(speakerId: string, text: string, mood?: string): void {
    if (!this.voiceEnabled) return;
    const cleaned = text.trim();
    if (!cleaned) return;
    // Ensure Web Audio is unlocked when user explicitly chats/clicks speak
    this.ensureAudio();
    this.ttsQueue.push({ speakerId, text: cleaned.slice(0, 380), mood });
    if (!this.ttsPlaying) {
      void this.drainTtsQueue();
    }
  }

  private async drainTtsQueue(): Promise<void> {
    if (this.ttsPlaying) return;
    this.ttsPlaying = true;
    this.setMusicDucking(true);
    this.publishState();

    try {
      while (this.ttsQueue.length > 0 && this.voiceEnabled) {
        const item = this.ttsQueue.shift();
        if (!item) break;
        await this.playSingleTts(item);
      }
    } finally {
      this.ttsPlaying = false;
      this.setMusicDucking(false);
      this.publishState();
    }
  }

  private async playSingleTts(item: TtsQueueItem): Promise<void> {
    try {
      const res = await fetch('/api/v1/tts/speak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          speakerId: item.speakerId,
          text: item.text,
          mood: item.mood ?? null,
        }),
      });
      if (!res.ok) return;
      this.lastTtsSpeaker = res.headers.get('X-TTS-Speaker') ?? item.speakerId;
      this.lastTtsVoice = res.headers.get('X-TTS-Voice');
      this.lastTtsModel = res.headers.get('X-TTS-Model');
      this.ttsCount += 1;
      this.publishState();

      const arrBuf = await res.arrayBuffer();
      if (arrBuf.byteLength <= 44) return;

      this.ensureAudio();
      if (this.ctx) {
        if (this.ctx.state === 'suspended') {
          await this.ctx.resume().catch(() => {});
        }
        try {
          const decoded = await this.ctx.decodeAudioData(arrBuf.slice(0));
          await new Promise<void>((resolve) => {
            if (!this.ctx) {
              resolve();
              return;
            }
            const src = this.ctx.createBufferSource();
            const gain = this.ctx.createGain();
            gain.gain.value = 0.92;
            src.buffer = decoded;
            src.connect(gain);
            gain.connect(this.ctx.destination);
            src.onended = () => resolve();
            src.start();
          });
          return;
        } catch {
          // Fallback to HTMLAudioElement with blob URL (allowed by CSP media-src 'self' blob:)
        }
      }

      const blob = new Blob([arrBuf], { type: 'audio/wav' });
      const url = URL.createObjectURL(blob);
      await new Promise<void>((resolve) => {
        const audio = new Audio(url);
        audio.onended = () => {
          URL.revokeObjectURL(url);
          resolve();
        };
        audio.onerror = () => {
          URL.revokeObjectURL(url);
          resolve();
        };
        void audio.play().catch(() => {
          URL.revokeObjectURL(url);
          resolve();
        });
      });
    } catch {
      // Fail gracefully without interrupting gameplay
    }
  }

  private setMusicDucking(duck: boolean): void {
    if (!this.ctx || !this.musicGain) return;
    if (!this.enabled || !this.musicEnabled) return;
    this.musicGain.gain.setTargetAtTime(duck ? 0.08 : 0.24, this.ctx.currentTime, 0.22);
  }

  public playChime(freq = 659.25): void {
    if (!this.enabled || !this.sfxEnabled || !this.ctx) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(freq, now);
    osc.frequency.exponentialRampToValueAtTime(freq * 1.25, now + 0.12);
    gain.gain.setValueAtTime(0.045, now);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.34);
    osc.connect(gain);
    gain.connect(this.sfxGain ?? this.ctx.destination);
    osc.start(now);
    osc.stop(now + 0.36);
  }

  public playBell(): void {
    if (!this.enabled || !this.sfxEnabled || !this.ctx) return;
    const now = this.ctx.currentTime;
    for (const [freq, amp] of [
      [440, 0.08],
      [880, 0.04],
      [1318.5, 0.02],
    ]) {
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(freq, now);
      gain.gain.setValueAtTime(amp, now);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 1.4);
      osc.connect(gain);
      gain.connect(this.sfxGain ?? this.ctx.destination);
      osc.start(now);
      osc.stop(now + 1.45);
    }
  }

  private ensureAudio(): void {
    if (this.ctx) {
      if (this.ctx.state === 'suspended') {
        void this.ctx.resume().catch(() => {});
      }
      return;
    }
    if (typeof window === 'undefined') return;
    const AudioCtor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtor) return;
    const ctx = new AudioCtor();

    const master = ctx.createGain();
    master.gain.value = 0.85;
    master.connect(ctx.destination);

    const musicGain = ctx.createGain();
    musicGain.gain.value = this.enabled && this.musicEnabled ? 0.24 : 0;
    musicGain.connect(master);

    const sfxGain = ctx.createGain();
    sfxGain.gain.value = 0.85;
    sfxGain.connect(master);

    // Filtered pink-ish ambient noise bed modulated by currentZone + weather
    const bufferSize = ctx.sampleRate * 2;
    const buffer = ctx.createBuffer(1, bufferSize, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    let b0 = 0;
    for (let i = 0; i < bufferSize; i++) {
      const white = Math.random() * 2 - 1;
      b0 = 0.96 * b0 + white * 0.04;
      data[i] = b0 * 3.5 + white * 0.15;
    }
    const noise = ctx.createBufferSource();
    noise.buffer = buffer;
    noise.loop = true;

    const filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.value = 460;

    const bedGain = ctx.createGain();
    bedGain.gain.value = 0;

    noise.connect(filter);
    filter.connect(bedGain);
    bedGain.connect(sfxGain);
    noise.start();

    this.ctx = ctx;
    this.musicGain = musicGain;
    this.sfxGain = sfxGain;
    this.bedFilter = filter;
    this.bedGain = bedGain;
  }

  private applySpatialMix(): void {
    if (!this.ctx || !this.bedGain || !this.bedFilter) return;
    const now = this.ctx.currentTime;
    if (!this.enabled || !this.sfxEnabled) {
      this.bedGain.gain.setTargetAtTime(0, now, 0.2);
      return;
    }
    const zoneProf = getZoneSoundProfile(this.currentZone);
    let freq = zoneProf.bedFilterHz;
    let gain = zoneProf.bedGain;

    if (this.weather === 'THUNDERSTORM') {
      freq = Math.max(freq, 980);
      gain = Math.max(gain, 0.042);
    } else if (this.weather === 'RAIN') {
      freq = Math.max(freq, 780);
      gain = Math.max(gain, 0.028);
    } else if (this.weather === 'BREEZY') {
      freq = Math.max(freq, 460);
      gain = Math.max(gain, 0.017);
    }
    if (this.festivalActive) {
      gain += 0.008;
    }
    this.bedFilter.frequency.setTargetAtTime(freq, now, 0.35);
    this.bedGain.gain.setTargetAtTime(gain, now, 0.35);
    if (this.musicGain) {
      const mTarget = this.musicEnabled ? (this.ttsPlaying ? 0.08 : 0.24) : 0;
      this.musicGain.gain.setTargetAtTime(mTarget, now, 0.25);
    }
  }

  private startSchedulers(): void {
    this.restartMusicLoop();
    if (this.sfxTimer === null && typeof window !== 'undefined') {
      this.sfxTimer = window.setInterval(() => this.triggerSpatialAccent(), 2400);
    }
  }

  private stopSchedulers(): void {
    if (this.musicTimer !== null && typeof window !== 'undefined') {
      window.clearInterval(this.musicTimer);
      this.musicTimer = null;
    }
    if (this.sfxTimer !== null && typeof window !== 'undefined') {
      window.clearInterval(this.sfxTimer);
      this.sfxTimer = null;
    }
  }

  private restartMusicLoop(): void {
    if (typeof window === 'undefined') return;
    if (this.musicTimer !== null) {
      window.clearInterval(this.musicTimer);
      this.musicTimer = null;
    }
    const track = this.getCurrentTrack();
    const stepMs = Math.max(240, Math.round((60_000 / track.tempoBpm) * 0.5));
    this.musicTimer = window.setInterval(() => this.playNextMusicNote(), stepMs);
  }

  private playNextMusicNote(): void {
    if (!this.enabled || !this.musicEnabled || !this.ctx || !this.musicGain) return;
    const track = this.getCurrentTrack();
    const now = this.ctx.currentTime;

    const noteHz = track.notesHz[this.stepIndex % track.notesHz.length];
    const osc = this.ctx.createOscillator();
    const env = this.ctx.createGain();
    osc.type = track.waveform;
    osc.frequency.setValueAtTime(noteHz, now);
    env.gain.setValueAtTime(0.0001, now);
    env.gain.linearRampToValueAtTime(0.065, now + 0.035);
    env.gain.exponentialRampToValueAtTime(0.0001, now + 0.52);
    osc.connect(env);
    env.connect(this.musicGain);
    osc.start(now);
    osc.stop(now + 0.56);

    // Warm accompanying bass chord on every 3rd beat
    if (this.stepIndex % 3 === 0) {
      const bassHz = track.bassHz[Math.floor(this.stepIndex / 3) % track.bassHz.length];
      const bass = this.ctx.createOscillator();
      const bassEnv = this.ctx.createGain();
      bass.type = 'sine';
      bass.frequency.setValueAtTime(bassHz, now);
      bassEnv.gain.setValueAtTime(0.0001, now);
      bassEnv.gain.linearRampToValueAtTime(0.05, now + 0.06);
      bassEnv.gain.exponentialRampToValueAtTime(0.0001, now + 0.9);
      bass.connect(bassEnv);
      bassEnv.connect(this.musicGain);
      bass.start(now);
      bass.stop(now + 0.94);
    }

    this.stepIndex += 1;
    if (this.stepIndex >= track.notesHz.length) {
      this.stepIndex = 0;
      this.trackLoopsRemaining -= 1;
      if (this.trackLoopsRemaining <= 0) {
        // Shuffle to a different random track automatically!
        this.trackIndex = pickNextRandomTrackIndex(this.trackIndex);
        this.trackLoopsRemaining = 4;
        this.restartMusicLoop();
        this.publishState();
      }
    }
  }

  private triggerSpatialAccent(): void {
    if (!this.enabled || !this.sfxEnabled || !this.ctx || !this.sfxGain) return;
    const now = this.ctx.currentTime;
    const zoneProf = getZoneSoundProfile(this.currentZone);

    // Occasional distant thunder rumble in Thunderstorm
    if (this.weather === 'THUNDERSTORM' && Math.random() < 0.35) {
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(62, now);
      osc.frequency.exponentialRampToValueAtTime(34, now + 1.1);
      g.gain.setValueAtTime(0.03, now);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 1.2);
      osc.connect(g);
      g.connect(this.sfxGain);
      osc.start(now);
      osc.stop(now + 1.25);
      return;
    }

    // Active Festival cheerful chime sparkle
    if (this.festivalActive && Math.random() < 0.45) {
      const f = [659.25, 783.99, 987.77][Math.floor(Math.random() * 3)];
      this.playChime(f);
      return;
    }

    // Spatial zone-specific acoustic signatures
    if (zoneProf.accentKind === 'forge_anvil' && Math.random() < 0.55) {
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'square';
      osc.frequency.setValueAtTime(1180 + Math.random() * 140, now);
      g.gain.setValueAtTime(0.022, now);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.24);
      osc.connect(g);
      g.connect(this.sfxGain);
      osc.start(now);
      osc.stop(now + 0.26);
    } else if (zoneProf.accentKind === 'park_birds' && this.weather === 'SUNNY' && Math.random() < 0.5) {
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'sine';
      const base = 1800 + Math.random() * 600;
      osc.frequency.setValueAtTime(base, now);
      osc.frequency.exponentialRampToValueAtTime(base * 1.35, now + 0.08);
      osc.frequency.exponentialRampToValueAtTime(base * 0.95, now + 0.16);
      g.gain.setValueAtTime(0.015, now);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.18);
      osc.connect(g);
      g.connect(this.sfxGain);
      osc.start(now);
      osc.stop(now + 0.2);
    } else if (zoneProf.accentKind === 'hearth_murmur' || zoneProf.accentKind === 'square_chatter') {
      // Soft warm acoustic room murmur / wooden clink (Lantern Inn discussion feel)
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'sine';
      const f = 190 + Math.random() * 120;
      osc.frequency.setValueAtTime(f, now);
      osc.frequency.linearRampToValueAtTime(f * 1.12, now + 0.25);
      g.gain.setValueAtTime(0.014, now);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.35);
      osc.connect(g);
      g.connect(this.sfxGain);
      osc.start(now);
      osc.stop(now + 0.38);
    } else if (zoneProf.accentKind === 'water_ripple') {
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(620 + Math.random() * 240, now);
      osc.frequency.exponentialRampToValueAtTime(340, now + 0.18);
      g.gain.setValueAtTime(0.012, now);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.2);
      osc.connect(g);
      g.connect(this.sfxGain);
      osc.start(now);
      osc.stop(now + 0.22);
    }
  }
}
