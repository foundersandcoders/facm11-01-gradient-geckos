const $ = id => document.getElementById(id);
const post = (url, body) => fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})}).catch(() => {});
let SCRIPT = null, state = null, replaying = true, micOn = false, rec = null;
const spokenByPithos = new Set();
const playing = new Set();
const SOUND_CAP_S = {SX8: 10};
let speaking = false, lastInterim = 0, interimLine = null;

const synth = window.speechSynthesis;
const clean = t => t.replace(/\([^)]*\)/g, ' ').replace(/\[[^\]]*\]/g, ' ').replace(/[*_]/g, '').replace(/\s+/g, ' ').replace(/ ([.,!?;:])/g, '$1').trim();
function pickVoice() {
  const vs = synth ? synth.getVoices().filter(v => /^en/i.test(v.lang)) : [];
  return vs.find(v => /UK English Female|Google UK|Daniel|Serena|Samantha/i.test(v.name)) || vs[0] || null;
}
function speak(text, done) {
  const spoken = clean(text);
  if (!synth) { done && done(spoken); return; }
  const u = new SpeechSynthesisUtterance(spoken);
  const v = pickVoice(); if (v) u.voice = v;
  u.rate = 1.0; u.pitch = 0.9;
  speaking = true;
  let finished = false;
  const fin = () => { if (finished) return; finished = true; speaking = false; done && done(spoken); };
  u.onend = fin; u.onerror = fin;
  setTimeout(fin, 4000 + spoken.length * 90);
  synth.speak(u);
}
function speakRow(idx, text) {
  post('/api/pithos', {speaking: true, row: idx, text: clean(text)})
    .then(() => speak(text, spoken => post('/api/pithos', {speaking: false, row: idx, text: spoken})));
}
function stopAudio() {
  synth && synth.cancel();
  for (const a of playing) a.pause();
  playing.clear();
}

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
if (!SR) { $('micBtn').disabled = true; $('micStatus').textContent = 'No speech recognition in this browser. Use Chrome or Edge, or type below.'; }
const voiceOn = () => !!(state && state.voice);
$('micBtn').onclick = () => {
  if (voiceOn()) { post('/api/listen', {on: !state.voice.listening}); return; }
  if (micOn) { micOn = false; rec && rec.stop(); $('micBtn').textContent = '🎙 Start microphone'; $('micBtn').classList.remove('on'); $('micStatus').textContent = ''; return; }
  rec = new SR(); rec.continuous = true; rec.interimResults = true; rec.lang = 'en-GB';
  rec.onresult = e => {
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i], text = r[0].transcript.trim();
      if (!text) continue;
      if (!r.isFinal && Date.now() - lastInterim < 150) continue;
      if (!r.isFinal) lastInterim = Date.now();
      post('/api/say', {text, final: r.isFinal, source: 'mic'});
    }
  };
  rec.onend = () => { if (micOn) { try { rec.start(); } catch (e) {} } };
  rec.onerror = e => { $('micStatus').textContent = 'mic: ' + e.error; };
  micOn = true; rec.start();
  $('micBtn').textContent = '■ Stop microphone'; $('micBtn').classList.add('on');
  $('micStatus').textContent = 'listening… (Chrome sends this audio to Google for transcription)';
};
const sendTyped = () => { const t = $('typed').value.trim(); if (t) { post('/api/say', {text: t, final: true, source: 'typed'}); $('typed').value = ''; } };
$('sendBtn').onclick = sendTyped;
$('typed').addEventListener('keydown', e => { if (e.key === 'Enter') sendTyped(); });

$('playBtn').onclick = () => { resetUi(); post('/api/play', {noise: $('noise').value, speed: +$('speed').value, scene: $('scene').value, seed: Math.floor(Math.random() * 1000), tts: $('ttsPlay').checked}); };
$('stopBtn').onclick = () => { stopAudio(); post('/api/stop', {scene: $('scene').value, speed: 1}); };
const director = (action, extra) => post('/api/director', Object.assign({action}, extra || {}));
$('goBtn').onclick = () => director('go');
$('skipBtn').onclick = () => director('skip');
$('muteBtn').onclick = () => director('mute');
$('pauseBtn').onclick = () => director(state && state.paused ? 'resume' : 'pause');
$('endBtn').onclick = () => { if (confirm('End the show? Nothing fires after this.')) director('stop'); };
const sendMarker = () => { const m = $('marker').value.trim(); if (m) { director('marker', {marker: m}); $('marker').value = ''; } };
$('markBtn').onclick = sendMarker;
$('marker').addEventListener('keydown', e => { if (e.key === 'Enter') sendMarker(); });
$('scene').onchange = () => post('/api/reset', {scene: $('scene').value, speed: 1});
$('showDirs').onchange = () => document.body.classList.toggle('dirs', $('showDirs').checked);
$('ttsLive').onchange = () => { if (voiceOn()) post('/api/voice', {auto: $('ttsLive').checked}); else if (state) renderState(state); };

function resetUi() {
  $('heard').innerHTML = ''; $('log').innerHTML = ''; interimLine = null;
  spokenByPithos.clear();
  $('screen').innerHTML = '<span>no slide yet</span><div id="screenLabel" hidden></div>'; $('sound').textContent = 'no sound yet';
}
function buildScript() {
  const box = $('script'); box.innerHTML = ''; let scene = null;
  for (const r of SCRIPT.rows) {
    if (r.scene_id !== scene) { scene = r.scene_id; const h = document.createElement('div'); h.className = 'scene'; h.textContent = scene; h.dataset.scene = scene; box.appendChild(h); }
    const d = document.createElement('div');
    d.className = 'row' + (r.spoken ? '' : ' dir') + (r.speaker === 'Pithos' ? ' pithos' : '');
    d.id = 'r' + r.idx;
    d.innerHTML = '<div class="n">' + r.idx + '</div><div><div class="who"></div><div class="txt"></div><div class="badges"></div></div>';
    d.querySelector('.who').textContent = r.speaker || '';
    d.querySelector('.txt').textContent = r.text;
    const bs = d.querySelector('.badges');
    for (const c of r.cues) {
      const b = document.createElement('button'); b.className = 'badge' + (SCRIPT.cues[c].operator === 'human' ? ' human' : '');
      b.id = 'b' + c; b.textContent = c; b.title = SCRIPT.cues[c].trigger + (SCRIPT.cues[c].operator === 'human' ? ' (live, director)' : '');
      b.onclick = () => director('fire', {cue: c});
      bs.appendChild(b);
    }
    box.appendChild(d);
  }
  const sel = $('scene'); sel.innerHTML = '';
  for (const s of SCRIPT.scenes) { const o = document.createElement('option'); o.value = o.textContent = s; sel.appendChild(o); }
}
function renderState(s) {
  state = s;
  $('cClock').textContent = s.clock; $('cCursor').textContent = s.cursor;
  $('cDrift').textContent = s.drift == null ? 'n/a' : (s.drift >= 0 ? '+' : '') + Math.round(s.drift) + 's';
  $('cFired').textContent = s.fired.length;
  $('cMode').textContent = s.stopped ? 'ended' : s.paused ? s.mode + ', paused' : s.mode;
  $('nextCue').textContent = s.next_cue ? 'Go fires ' + s.next_cue : 'no pending cue';
  $('pauseBtn').textContent = s.paused ? 'Resume' : 'Pause';
  $('pauseBtn').classList.toggle('on', s.paused);
  for (const id of ['goBtn', 'skipBtn', 'muteBtn', 'pauseBtn', 'endBtn', 'markBtn']) $(id).disabled = s.stopped;
  document.querySelectorAll('.row').forEach(el => {
    const i = +el.id.slice(1);
    el.classList.toggle('done', i < s.cursor); el.classList.toggle('cur', i === s.cursor);
  });
  document.querySelectorAll('.badge').forEach(b => {
    b.classList.toggle('fired', s.fired.includes(b.id.slice(1)));
    b.classList.toggle('dropped', s.dropped.includes(b.id.slice(1)));
  });
  let cur = $('r' + s.cursor); const box = $('script');
  while (cur && !cur.offsetParent) cur = cur.nextElementSibling;
  if (cur) box.scrollTo({top: cur.offsetTop - box.clientHeight / 3, behavior: replaying ? 'auto' : 'smooth'});
  if (s.scene && $('scene').value !== s.scene && document.activeElement !== $('scene')) $('scene').value = s.scene;
  const nx = $('next'); nx.innerHTML = '';
  const machineSpeaks = s.voice ? s.voice.auto : $('ttsLive').checked;
  for (const u of s.upcoming) {
    const pithos = u.speaker === 'Pithos';
    const d = document.createElement('div'); d.className = 'l' + (pithos ? ' machine' + (machineSpeaks ? '' : ' off') : '');
    const t = clean(u.text); d.innerHTML = '<small></small><div></div>';
    const who = pithos ? (machineSpeaks ? '🔊 Pithos speaks this. Do not read it.' : '⚠ Pithos voice is off. Tick "Pithos speaks its own lines", or read this for Pithos.') : (u.speaker || '');
    d.querySelector('small').textContent = who + (u.cues.length ? '  →  fires ' + u.cues.join(', ') : '');
    d.lastChild.textContent = t.length > 220 ? t.slice(0, 220) + '…' : t;
    nx.appendChild(d);
  }
  if (!nx.children.length) nx.innerHTML = '<span class="hint">end of script</span>';
  renderVoice(s.voice);
  const up = s.upcoming[0];
  if (!s.voice && !replaying && s.mode === 'idle' && $('ttsLive').checked && up && up.speaker === 'Pithos' && !spokenByPithos.has(up.idx) && !speaking) {
    spokenByPithos.add(up.idx);
    speakRow(up.idx, up.text);
  }
}
const STT_DOT = {live: 'ok', connecting: 'warn', reconnecting: 'warn', error: 'bad'};
const TTS_DOT = {speaking: 'speaking', rendering: 'warn', error: 'bad'};
function renderVoice(v) {
  $('sttChip').hidden = $('ttsChip').hidden = !v;
  if (!v) return;
  $('cStt').textContent = v.stt.state;
  $('sttDot').className = 'dot ' + (STT_DOT[v.stt.state] || '');
  $('cLag').textContent = v.stt.state === 'live' && v.stt.lag_ms != null ? v.stt.lag_ms + ' ms' : '';
  $('sttChip').title = ['input: ' + v.input, v.stt.detail].filter(Boolean).join('\n');
  $('cTts').textContent = v.tts.state;
  $('ttsDot').className = 'dot ' + (TTS_DOT[v.tts.state] || '');
  $('cTtsMs').textContent = v.tts.state === 'speaking' && v.tts.tts_ms != null ? v.tts.tts_ms + ' ms ' + (v.tts.cache_hit ? 'cached' : 'live') : '';
  $('ttsChip').title = ['output: ' + v.output, 'voice: ' + v.tts_voice, v.tts.detail].filter(Boolean).join('\n');
  $('micBtn').disabled = false;
  $('micBtn').textContent = v.listening ? '■ Stop Deepgram' : '🎙 Start Deepgram';
  $('micBtn').classList.toggle('on', v.listening);
  $('micStatus').textContent = (v.listening ? 'listening on ' : 'input: ') + v.input + (v.stt.detail ? ' (' + v.stt.detail + ')' : '');
  $('ttsLive').checked = v.auto;
  $('ttsLiveText').textContent = 'Pithos speaks its own lines with Aura-2 (' + v.tts_voice + ') on ' + v.output;
}
function addHeard(m) {
  const box = $('heard');
  if (!m.final && (m.source === 'mic' || m.source === 'deepgram')) {
    if (!interimLine) { interimLine = document.createElement('div'); interimLine.className = 'h interim'; box.appendChild(interimLine); }
    interimLine.textContent = '… ' + m.text; box.scrollTop = box.scrollHeight; return;
  }
  if (interimLine) { interimLine.remove(); interimLine = null; }
  const d = document.createElement('div'); d.className = 'h' + (m.source === 'pithos' ? ' pithos' : '') + (m.gated ? ' gated' : '');
  d.innerHTML = '<span class="src"></span><span></span>';
  d.firstChild.textContent = m.clock + ' ' + m.source + (m.lag_ms != null ? ' ' + m.lag_ms + ' ms' : '') + (m.interrupted ? ' (interrupted)' : '') + (m.gated ? ' (ignored: Pithos speaking)' : ''); d.lastChild.textContent = m.text;
  box.appendChild(d); box.scrollTop = box.scrollHeight;
}
function addNote(t) { const d = document.createElement('div'); d.className = 'h note'; d.textContent = '~ ' + t; $('heard').appendChild(d); $('heard').scrollTop = $('heard').scrollHeight; }
function addLog(m) {
  const d = document.createElement('div'); d.className = 'e ' + m.kind; d.textContent = m.text;
  const box = $('log'); box.prepend(d); while (box.children.length > 250) box.lastChild.remove();
  if ((m.kind === 'MUTE' || m.kind === 'STOP') && !replaying) stopAudio();
  const i = m.info;
  if ((m.kind === 'FIRE' || m.kind === 'NOTIFY') && i) {
    if (i.kind === 'slide' && i.media) showSlide(i, m);
    if (i.kind === 'sound') {
      $('sound').textContent = (m.kind === 'NOTIFY' ? '🔔 live (director): ' : '🔊 ') + m.cue + '  ' + (i.file || '');
      if (!replaying && m.kind === 'FIRE' && i.media && $('sounds').checked) {
        const a = new Audio(i.media);
        playing.add(a); a.onended = () => playing.delete(a);
        a.play().catch(() => {});
        if (SOUND_CAP_S[m.cue]) setTimeout(() => a.pause(), SOUND_CAP_S[m.cue] * 1000);
      }
    }
  }
}
function showSlide(i, m) {
  const sc = $('screen');
  const label = '<div id="screenLabel">' + m.cue + '</div>';
  if (i.media_kind === 'mp4') sc.innerHTML = label + '<video src="' + i.media + '" autoplay loop muted playsinline></video>';
  else sc.innerHTML = label + '<embed src="' + i.media + '#toolbar=0&navpanes=0&view=Fit" type="application/pdf">';
}

fetch('/api/script').then(r => r.json()).then(s => {
  SCRIPT = s; buildScript();
  const es = new EventSource('/api/stream');
  es.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === 'state') renderState(m);
    else if (m.type === 'ready') { replaying = false; if (state) renderState(state); }
    else if (m.type === 'log') addLog(m);
    else if (m.type === 'heard') addHeard(m);
    else if (m.type === 'note') addNote(m.text);
    else if (m.type === 'reset') { resetUi(); }
    else if (m.type === 'pithos_speak') speakRow(m.idx, m.text);
  };
});
