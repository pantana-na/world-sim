/* Same-origin AudioWorkletProcessor for Vertex AI Gemini Live mic capture (satisfies strict CSP `script-src 'self'`). */
class PcmCaptureProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0];
    if (input && input[0] && input[0].length > 0) {
      this.port.postMessage(new Float32Array(input[0]));
    }
    return true;
  }
}

registerProcessor('world-sim-pcm-capture', PcmCaptureProcessor);
