import { describe, expect, it } from 'vitest';
import fc from 'fast-check';
import {
  COZY_SOUNDTRACK_TRACKS,
  getZoneSoundProfile,
  pickNextRandomTrackIndex,
  SFX_ASSET_URLS,
  VillageSoundscape,
} from './soundscape';
import type { ZoneId } from '../types/world';

const ALL_12_ZONES: ZoneId[] = [
  'bakery',
  'forge',
  'herbal_shop',
  'library',
  'farm',
  'inn',
  'town_square',
  'park',
  'mill',
  'tailor',
  'kiln',
  'dock',
];

describe('VillageSoundscape v2.12.2 real MP3 music, preloaded spatial SFX & volume mixer tests', () => {
  it('defines the 3 real Kevin MacLeod MP3 tracks under /music/', () => {
    expect(COZY_SOUNDTRACK_TRACKS).toHaveLength(3);
    const titles = new Set(COZY_SOUNDTRACK_TRACKS.map((t) => t.title));
    expect(titles).toEqual(new Set(['Celtic Impulse', 'Folk Round', 'Hidden Past']));
    for (const track of COZY_SOUNDTRACK_TRACKS) {
      expect(track.url.startsWith('/music/')).toBe(true);
      expect(track.url.endsWith('.mp3')).toBe(true);
    }
  });

  it('maps all 12 village zones & weather/festival/ui cues to preloaded /sfx/*.mp3 assets', () => {
    expect(Object.keys(SFX_ASSET_URLS)).toHaveLength(12);
    for (const url of Object.values(SFX_ASSET_URLS)) {
      expect(url.startsWith('/sfx/')).toBe(true);
      expect(url.endsWith('.mp3')).toBe(true);
    }
    for (const z of ALL_12_ZONES) {
      const prof = getZoneSoundProfile(z);
      expect(prof.zoneId).toBe(z);
      expect(prof.label.length).toBeGreaterThan(4);
      expect(prof.sfxUrl.startsWith('/sfx/')).toBe(true);
      expect(prof.baseGain).toBeGreaterThan(0);
    }
    expect(getZoneSoundProfile('inn').accentKind).toBe('hearth_murmur');
    expect(getZoneSoundProfile('forge').accentKind).toBe('forge_anvil');
    expect(getZoneSoundProfile('dock').accentKind).toBe('water_ripple');
    expect(getZoneSoundProfile('park').accentKind).toBe('park_birds');
  });

  it('supports independent Music, SFX & Voice volume clamping, mutes, spatial updates & track skip', () => {
    const s = new VillageSoundscape();
    const initialTrack = s.getCurrentTrack().id;
    const nextTrack = s.skipTrack();
    expect(nextTrack.id).not.toBe(initialTrack);

    s.setMusicVolume(0.25);
    s.setSfxVolume(0.8);
    s.setVoiceVolume(1.5); // Clamps to 1.0
    s.updateWorldAudio({ zone: 'inn', weather: 'RAIN', hasActiveFestival: true });
    const st = s.getAudioState();
    expect(st.musicVolume).toBeCloseTo(0.25, 3);
    expect(st.sfxVolume).toBeCloseTo(0.8, 3);
    expect(st.voiceVolume).toBeCloseTo(1.0, 3);
    expect(st.currentZone).toBe('inn');
    expect(st.weather).toBe('RAIN');
    expect(st.festivalActive).toBe(true);
    expect(st.zoneAmbienceLabel).toContain('Festival');
    expect(st.zoneAmbienceLabel).toContain('Lantern Inn');

    s.setVoiceEnabled(false);
    expect(s.isVoiceEnabled()).toBe(false);
    s.setVoiceEnabled(true);
    expect(s.isVoiceEnabled()).toBe(true);
  });

  it('prefetches multiple queued TTS clips in parallel and supports cancelSpeech', async () => {
    const fetchCalls: { speakerId: string; signal?: AbortSignal | null }[] = [];
    const resolvers: (() => void)[] = [];
    const origFetch = globalThis.fetch;
    const origAudio = (globalThis as Record<string, unknown>).Audio;
    const origWindow = (globalThis as Record<string, unknown>).window;
    const origCreateUrl = URL.createObjectURL;
    const origRevokeUrl = URL.revokeObjectURL;

    class FakeAudio {
      volume = 1;
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      pause(): void {
        /* no-op */
      }
      play(): Promise<void> {
        return Promise.resolve();
      }
    }

    (globalThis as Record<string, unknown>).window = {};
    (globalThis as Record<string, unknown>).Audio = FakeAudio;
    URL.createObjectURL = () => 'blob:fake';
    URL.revokeObjectURL = () => {};
    globalThis.fetch = ((_url: unknown, init?: RequestInit) => {
      const parsed = JSON.parse(String(init?.body ?? '{}')) as { speakerId: string };
      fetchCalls.push({ speakerId: parsed.speakerId, signal: init?.signal });
      return new Promise<Response>((resolve) => {
        resolvers.push(() =>
          resolve(
            new Response(new Uint8Array(128), {
              status: 200,
              headers: { 'X-TTS-Voice': 'Orus', 'X-TTS-Model': 'gemini-3.8-flash-tts' },
            }),
          ),
        );
      });
    }) as typeof fetch;

    try {
      const s = new VillageSoundscape();
      const id1 = s.enqueueSpeech('player', 'Hello Nora!');
      const id2 = s.enqueueSpeech('nora-innkeeper', 'Welcome to the Inn, Rowan!');
      expect(id1).not.toBeNull();
      expect(id2).not.toBeNull();
      // Both fetches MUST start immediately without waiting for item 1 to finish playing!
      expect(fetchCalls.map((c) => c.speakerId)).toEqual(['player', 'nora-innkeeper']);
      // Canceling item 2 aborts its in-flight fetch immediately
      s.cancelSpeech(id2);
      expect(fetchCalls[1]?.signal?.aborted).toBe(true);
      s.setVoiceEnabled(false);
      expect(fetchCalls[0]?.signal?.aborted).toBe(true);
      for (const r of resolvers) r();
    } finally {
      globalThis.fetch = origFetch;
      (globalThis as Record<string, unknown>).Audio = origAudio;
      if (origWindow === undefined) {
        delete (globalThis as Record<string, unknown>).window;
      } else {
        (globalThis as Record<string, unknown>).window = origWindow;
      }
      URL.createObjectURL = origCreateUrl;
      URL.revokeObjectURL = origRevokeUrl;
    }
  });
});

describe('VillageSoundscape property-based tests (fast-check)', () => {
  it('pickNextRandomTrackIndex never repeats the current track and always stays in bounds', () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: COZY_SOUNDTRACK_TRACKS.length - 1 }),
        fc.double({ min: 0, max: 0.999999, noNaN: true }),
        (curIdx, r) => {
          const nextIdx = pickNextRandomTrackIndex(curIdx, COZY_SOUNDTRACK_TRACKS.length, () => r);
          expect(nextIdx).toBeGreaterThanOrEqual(0);
          expect(nextIdx).toBeLessThan(COZY_SOUNDTRACK_TRACKS.length);
          expect(nextIdx).not.toBe(curIdx);
        },
      ),
      { numRuns: 100 },
    );
  });
});
