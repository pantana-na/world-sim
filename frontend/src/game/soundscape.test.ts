import { describe, expect, it } from 'vitest';
import fc from 'fast-check';
import {
  COZY_SOUNDTRACK_TRACKS,
  getZoneSoundProfile,
  pickNextRandomTrackIndex,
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

describe('VillageSoundscape v2.6 audio-visual unit tests', () => {
  it('defines 5 distinct cozy village soundtrack tracks with valid melodies', () => {
    expect(COZY_SOUNDTRACK_TRACKS).toHaveLength(5);
    const titles = new Set(COZY_SOUNDTRACK_TRACKS.map((t) => t.title));
    expect(titles.size).toBe(5);
    for (const track of COZY_SOUNDTRACK_TRACKS) {
      expect(track.notesHz.length).toBeGreaterThanOrEqual(8);
      expect(track.bassHz.length).toBeGreaterThanOrEqual(4);
      expect(track.tempoBpm).toBeGreaterThanOrEqual(60);
    }
  });

  it('maps every one of the 12 village zones to a spatial ambience profile', () => {
    for (const z of ALL_12_ZONES) {
      const prof = getZoneSoundProfile(z);
      expect(prof.zoneId).toBe(z);
      expect(prof.label.length).toBeGreaterThan(4);
      expect(prof.bedFilterHz).toBeGreaterThan(100);
      expect(prof.bedGain).toBeGreaterThan(0);
    }
    expect(getZoneSoundProfile('inn').accentKind).toBe('hearth_murmur');
    expect(getZoneSoundProfile('forge').accentKind).toBe('forge_anvil');
    expect(getZoneSoundProfile('dock').accentKind).toBe('water_ripple');
    expect(getZoneSoundProfile('park').accentKind).toBe('park_birds');
  });

  it('updates spatial state cleanly across zone, weather, festival, voice toggle & skipTrack', () => {
    const s = new VillageSoundscape();
    const initialTrack = s.getCurrentTrack().id;
    const nextTrack = s.skipTrack();
    expect(nextTrack.id).not.toBe(initialTrack);

    s.updateWorldAudio({ zone: 'inn', weather: 'RAIN', hasActiveFestival: true });
    const st = s.getAudioState();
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
