import { describe, expect, it, vi } from 'vitest';
import {
  base64Pcm16ToFloat32,
  float32ToPcm16,
  isLiveSessionActive,
  PCM_CAPTURE_WORKLET_URL,
} from '../game/liveVoiceClient';
import { VillageSoundscape } from '../game/soundscape';
import type { DialogueTurn } from '../types/world';
import { buildConversationThreads, groupTurnsByConversation } from './conversationThreads';

function makeTurn(overrides: Partial<DialogueTurn> & { turnId: string; speakerId: string; listenerId: string }): DialogueTurn {
  return {
    conversationId: 'conv-1',
    speakerName: overrides.speakerId,
    text: 'Hello',
    gameMinute: 600,
    createdAt: '2026-12-23T00:00:00Z',
    degraded: false,
    ...overrides,
  };
}

describe('v2.25 group threads, PCM helpers & parallel batch TTS', () => {
  it('groups 3-party roundtable turns into one thread instead of splintering', () => {
    const participants = ['clara-baker', 'bram-blacksmith', 'mei-herbalist'];
    const turns: DialogueTurn[] = [
      makeTurn({ turnId: 't1', speakerId: 'clara-baker', listenerId: 'bram-blacksmith', groupParticipants: participants }),
      makeTurn({ turnId: 't2', speakerId: 'bram-blacksmith', listenerId: 'mei-herbalist', groupParticipants: participants }),
      makeTurn({ turnId: 't3', speakerId: 'mei-herbalist', listenerId: 'clara-baker', groupParticipants: participants }),
    ];
    const threads = buildConversationThreads(turns, []);
    expect(threads).toHaveLength(1);
    expect(threads[0].isGroup).toBe(true);
    expect(threads[0].participantIds).toHaveLength(3);
    expect(threads[0].turnCount).toBe(3);

    const sessions = groupTurnsByConversation([
      ...turns,
      makeTurn({ turnId: 't4', conversationId: 'conv-2', speakerId: 'clara-baker', listenerId: 'mei-herbalist', groupParticipants: participants }),
    ]);
    expect(sessions).toHaveLength(2);
    expect(sessions[0].turns).toHaveLength(3);
    expect(sessions[1].turns).toHaveLength(1);
  });

  it('downsamples float32 audio to PCM16 and round-trips base64 safely', () => {
    expect(PCM_CAPTURE_WORKLET_URL).toBe('/pcm-capture-processor.js');
    expect(PCM_CAPTURE_WORKLET_URL.startsWith('blob:')).toBe(false);
    expect(isLiveSessionActive('connecting')).toBe(true);
    expect(isLiveSessionActive('ready')).toBe(true);
    expect(isLiveSessionActive('settling')).toBe(true);
    expect(isLiveSessionActive('idle')).toBe(false);
    expect(isLiveSessionActive('closed')).toBe(false);
    expect(isLiveSessionActive('error')).toBe(false);
    const src = new Float32Array(480); // 10ms at 48 kHz
    for (let i = 0; i < src.length; i++) src[i] = Math.sin((i / src.length) * Math.PI * 2) * 0.5;
    const pcm = float32ToPcm16(src, 48000, 16000);
    expect(pcm.length).toBe(160);
    const bytes = new Uint8Array(pcm.buffer);
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    const decoded = base64Pcm16ToFloat32(btoa(bin));
    expect(decoded.length).toBe(160);
    expect(Math.max(...Array.from(decoded))).toBeLessThanOrEqual(0.55);
  });

  it('enqueueBatch prefetches in parallel with bounded concurrency and retries 503', async () => {
    const prevWindow = (globalThis as { window?: unknown }).window;
    const prevAudio = (globalThis as { Audio?: unknown }).Audio;
    const prevFetch = globalThis.fetch;
    const prevCreateUrl = URL.createObjectURL;
    const prevRevokeUrl = URL.revokeObjectURL;

    let active = 0;
    let peak = 0;
    let firstFailed = false;
    const played: string[] = [];

    class FakeAudio {
      volume = 1;
      onended: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(public src: string) {}
      play() {
        played.push(this.src);
        setTimeout(() => this.onended?.(), 5);
        return Promise.resolve();
      }
      pause() {}
    }

    (globalThis as { window?: unknown }).window = {};
    (globalThis as { Audio?: unknown }).Audio = FakeAudio;
    URL.createObjectURL = vi.fn(() => `blob:mock-${played.length + Math.random()}`);
    URL.revokeObjectURL = vi.fn();
    globalThis.fetch = vi.fn(async (_url, init) => {
      const body = JSON.parse(String(init?.body ?? '{}')) as { text: string };
      active += 1;
      peak = Math.max(peak, active);
      await new Promise((r) => setTimeout(r, 15));
      active -= 1;
      if (body.text === 'line-2' && !firstFailed) {
        firstFailed = true;
        return new Response('busy', { status: 503 });
      }
      const wav = new Uint8Array(100);
      wav.set([0x52, 0x49, 0x46, 0x46], 0);
      return new Response(wav, { status: 200, headers: { 'X-TTS-Voice': 'Aoede', 'X-TTS-Model': 'gemini-3.8-flash-tts' } });
    }) as unknown as typeof fetch;

    try {
      const ss = new VillageSoundscape();
      const ids = ss.enqueueBatch(
        [
          { speakerId: 'clara-baker', text: 'line-1' },
          { speakerId: 'bram-blacksmith', text: 'line-2' },
          { speakerId: 'mei-herbalist', text: 'line-3' },
        ],
        { groupKey: 'conv:test', concurrency: 2, maxRetries: 1 },
      );
      expect(ids).toHaveLength(3);
      await new Promise((r) => setTimeout(r, 600));
      expect(peak).toBe(2);
      expect(firstFailed).toBe(true);
      expect(played).toHaveLength(3);
    } finally {
      (globalThis as { window?: unknown }).window = prevWindow;
      (globalThis as { Audio?: unknown }).Audio = prevAudio;
      globalThis.fetch = prevFetch;
      URL.createObjectURL = prevCreateUrl;
      URL.revokeObjectURL = prevRevokeUrl;
    }
  });
});
