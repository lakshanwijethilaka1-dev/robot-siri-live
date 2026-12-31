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

  let boostedStream = null;

  async function ensureMic() {
    if (boostedStream) return true;
    try {
      audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      await audioCtx.resume();
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: true, channelCount: 1 }
      });
      const src = audioCtx.createMediaStreamSource(stream);
      const hp = audioCtx.createBiquadFilter();
      hp.type = 'highpass';
      hp.frequency.value = 85;
      const pre = audioCtx.createGain();
      pre.gain.value = 3.2;
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      const dest = audioCtx.createMediaStreamDestination();
      src.connect(hp);
      hp.connect(pre);
      pre.connect(analyser);
      pre.connect(dest);
      boostedStream = dest.stream;
      startLoop();
      return true;
    } catch (err) {
      alert('කටහඬ විධාන සඳහා HTTPS ලිපිනය භාවිතා කරන්න: https://<Pi-IP>:5443/' + (surfaceName === 'kitchen' ? 'kitchen' : 'admin'));
      return false;
    }
  }

  function startRec() {
    if (!boostedStream || recording || busy) return;
    chunks = [];
    recorder = new MediaRecorder(boostedStream);
    recorder.ondataavailable = e => { if (e.data && e.data.size > 0) chunks.push(e.data); };
    recorder.onstop = async () => {
      recording = false;
      if (!chunks.length || Date.now() - startTs < 300) {
        setLabel(handsFree ? '🎙️ Gemini හඬ: සවන් දෙයි' : '🎤 කටහඬින් විධාන', handsFree);
        return;
      }
      busy = true;
      setLabel('🧠 Gemini සිතමින්...', true);
      const fd = new FormData();
      fd.append('audio', new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }), 'cmd.webm');
      fd.append('surface', surfaceName);
      const donePlay = () => {
        setTimeout(() => {
          busy = false;
          setLabel(handsFree ? '🎙️ Gemini හඬ: සවන් දෙයි' : '🎤 කටහඬින් විධාන', handsFree);
        }, 350);
      };
      try {
        const res = await fetch('/api/live/interact', { method: 'POST', body: fd });
        const data = await res.json();
        if (onActionDone) onActionDone(data);
        if (data && data.audio_b64 && audioCtx) {
          setLabel('🔊 ' + (data.reply || 'කතා කරයි...').slice(0, 26), true);
          const bin = atob(data.audio_b64);
          const bytes = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
          const decoded = await audioCtx.decodeAudioData(bytes.buffer.slice(0));
          const src = audioCtx.createBufferSource();
          src.buffer = decoded;
          const clar = audioCtx.createBiquadFilter();
          clar.type = 'peaking'; clar.frequency.value = 3100; clar.Q.value = 0.85; clar.gain.value = 4.0;
          const gain = audioCtx.createGain();
          gain.gain.value = 1.35;
          src.connect(clar); clar.connect(gain); gain.connect(audioCtx.destination);
          src.onended = donePlay;
          src.start(0);
        } else {
          donePlay();
        }
      } catch (e) {
        donePlay();
      }
    };
    startTs = Date.now();
    lastLoud = Date.now();
    recording = true;
    recorder.start(100);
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
