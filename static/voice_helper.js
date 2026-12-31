/**
 * Hands-Free Gemini Voice Control Helper for Kitchen KDS & Admin Suite (100% Sinhala UI)
 * Supports Sinhala, Tamil, and English voice commands via /api/live/interact
 */
window.initSurfaceVoiceControl = function ({ buttonId, surfaceName, onActionDone }) {
  const btn = document.getElementById(buttonId);
  if (!btn) return;

  let stream = null;
  let audioCtx = null;
  let analyser = null;
  let recorder = null;
  let chunks = [];
  let handsFree = false;
  let recording = false;
  let busy = false;
  let lastLoud = 0;
  let startTs = 0;

  function setLabel(txt, active = false) {
    btn.textContent = txt;
    btn.classList.toggle('btn-cyan', active);
  }

  async function ensureMic() {
    if (stream) return true;
    try {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      await audioCtx.resume();
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
      });
      const src = audioCtx.createMediaStreamSource(stream);
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      startLoop();
      return true;
    } catch (err) {
      alert('කටහඬ විධාන සඳහා HTTPS ලිපිනය භාවිතා කරන්න: https://<Pi-IP>:5443/' + (surfaceName === 'kitchen' ? 'kitchen' : 'admin'));
      return false;
    }
  }

  function startRec() {
    if (!stream || recording || busy) return;
    chunks = [];
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = e => { if (e.data && e.data.size > 0) chunks.push(e.data); };
    recorder.onstop = async () => {
      recording = false;
      if (!chunks.length || Date.now() - startTs < 380) {
        setLabel(handsFree ? '🎙️ Gemini හඬ: සවන් දෙයි' : '🎤 කටහඬින් විධාන', handsFree);
        return;
      }
      busy = true;
      setLabel('🧠 Gemini සිතමින්...', true);
      const fd = new FormData();
      fd.append('audio', new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }), 'cmd.webm');
      fd.append('surface', surfaceName);
      try {
        const res = await fetch('/api/live/interact', { method: 'POST', body: fd });
        const data = await res.json();
        if (onActionDone) onActionDone(data);
        if (data && data.audio_b64) {
          setLabel('🔊 ' + (data.reply || 'කතා කරයි...').slice(0, 26), true);
          const mime = data.audio_mime || (data.audio_b64.startsWith('UklGR') ? 'audio/wav' : 'audio/mpeg');
          const audio = new Audio(`data:${mime};base64,${data.audio_b64}`);
          if (audioCtx && audioCtx.state === 'running') {
            try {
              const src = audioCtx.createMediaElementSource(audio);
              const bass = audioCtx.createBiquadFilter();
              bass.type = 'lowshelf';
              bass.frequency.value = 175;
              bass.gain.value = 5.0;
              src.connect(bass);
              bass.connect(audioCtx.destination);
            } catch (e) {}
          }
          audio.onended = () => {
            busy = false;
            setLabel(handsFree ? '🎙️ Gemini හඬ: සවන් දෙයි' : '🎤 කටහඬින් විධාන', handsFree);
          };
          audio.onerror = audio.onended;
          await audio.play().catch(audio.onended);
        } else {
          busy = false;
          setLabel(handsFree ? '🎙️ Gemini හඬ: සවන් දෙයි' : '🎤 කටහඬින් විධාන', handsFree);
        }
      } catch (e) {
        busy = false;
        setLabel(handsFree ? '🎙️ Gemini හඬ: සවන් දෙයි' : '🎤 කටහඬින් විධාන', handsFree);
      }
    };
    startTs = Date.now();
    lastLoud = Date.now();
    recording = true;
    recorder.start();
    setLabel('🔴 කතා කරන්න...', true);
  }

  function stopRec() {
    if (recorder && recording && recorder.state !== 'inactive') recorder.stop();
  }

  function startLoop() {
    const buf = new Uint8Array(128);
    setInterval(() => {
      if (!analyser || !handsFree || busy) return;
      analyser.getByteTimeDomainData(buf);
      let s = 0;
      for (let i = 0; i < buf.length; i++) { const v = (buf[i] - 128) / 128; s += v * v; }
      const rms = Math.sqrt(s / buf.length);
      const now = Date.now();
      if (rms > 0.044) {
        lastLoud = now;
        if (!recording) startRec();
      } else if (recording && (now - lastLoud > 1100 || now - startTs > 10000)) {
        stopRec();
      }
    }, 70);
  }

  btn.addEventListener('click', async () => {
    const ok = await ensureMic();
    if (!ok) return;
    handsFree = !handsFree;
    if (!handsFree && recording) stopRec();
    setLabel(handsFree ? '🎙️ Gemini හඬ: සවන් දෙයි' : '🎤 කටහඬින් විධාන', handsFree);
  });
};
