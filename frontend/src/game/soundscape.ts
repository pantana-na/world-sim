/** Pure Web Audio API procedural cozy soundscape (zero external assets, 100% CSP 'self' compliant). */

import type { WeatherType } from '../types/world';

export class VillageSoundscape {
  private ctx: AudioContext | null = null;
  private enabled = false;
  private bedGain: GainNode | null = null;
  private bedFilter: BiquadFilterNode | null = null;
  private weather: WeatherType = 'SUNNY';

  public isEnabled(): boolean {
    return this.enabled;
  }

  public toggle(): boolean {
    this.enabled = !this.enabled;
    if (this.enabled) {
      this.ensureAudio();
      this.applyWeatherGain();
      this.playChime(523.25);
    } else if (this.bedGain && this.ctx) {
      this.bedGain.gain.setTargetAtTime(0, this.ctx.currentTime, 0.15);
    }
    return this.enabled;
  }

  public setWeather(condition: WeatherType): void {
    this.weather = condition;
    if (this.enabled) {
      this.applyWeatherGain();
    }
  }

  public playChime(freq = 659.25): void {
    if (!this.enabled || !this.ctx) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(freq, now);
    osc.frequency.exponentialRampToValueAtTime(freq * 1.25, now + 0.12);
    gain.gain.setValueAtTime(0.04, now);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.32);
    osc.connect(gain);
    gain.connect(this.ctx.destination);
    osc.start(now);
    osc.stop(now + 0.34);
  }

  public playBell(): void {
    if (!this.enabled || !this.ctx) return;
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
      gain.connect(this.ctx.destination);
      osc.start(now);
      osc.stop(now + 1.45);
    }
  }

  private ensureAudio(): void {
    if (this.ctx) {
      if (this.ctx.state === 'suspended') {
        void this.ctx.resume();
      }
      return;
    }
    const AudioCtor = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtor) return;
    const ctx = new AudioCtor();
    const bufferSize = ctx.sampleRate * 2;
    const buffer = ctx.createBuffer(1, bufferSize, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < bufferSize; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    const noise = ctx.createBufferSource();
    noise.buffer = buffer;
    noise.loop = true;

    const filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.value = 420;

    const gain = ctx.createGain();
    gain.gain.value = 0;

    noise.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);
    noise.start();

    this.ctx = ctx;
    this.bedFilter = filter;
    this.bedGain = gain;
  }

  private applyWeatherGain(): void {
    if (!this.ctx || !this.bedGain || !this.bedFilter) return;
    const now = this.ctx.currentTime;
    if (this.weather === 'THUNDERSTORM') {
      this.bedFilter.frequency.setTargetAtTime(950, now, 0.3);
      this.bedGain.gain.setTargetAtTime(0.035, now, 0.3);
    } else if (this.weather === 'RAIN') {
      this.bedFilter.frequency.setTargetAtTime(750, now, 0.3);
      this.bedGain.gain.setTargetAtTime(0.024, now, 0.3);
    } else if (this.weather === 'BREEZY') {
      this.bedFilter.frequency.setTargetAtTime(380, now, 0.3);
      this.bedGain.gain.setTargetAtTime(0.012, now, 0.3);
    } else {
      this.bedFilter.frequency.setTargetAtTime(260, now, 0.3);
      this.bedGain.gain.setTargetAtTime(0.005, now, 0.3);
    }
  }
}
