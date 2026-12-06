const $ = (id) => document.getElementById(id);
let config, recorder, stream, chunks, timer, started, audioURL, lastBlob, busy = false, refVersion = 0;

function status(text, error = false) { $('status').textContent = text; $('status').classList.toggle('error', error); }
function controls() {
  const recording = recorder?.state === 'recording';
  $('record').disabled = busy || !config;
  $('record').hidden = recording;
  $('stop').hidden = !recording;
  $('timer').hidden = !recording;
  $('recompare').disabled = busy || recording;
  $('recompare').hidden = !lastBlob;
  for (const id of ['phrase', 'text', 'upload']) $(id).disabled = busy || recording || !config;
  document.querySelector('.file-button').classList.toggle('disabled', busy || recording || !config);
}
async function api(path, payload) {
  const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'No se pudo procesar la solicitud.');
  return data;
}
async function updateReference() {
  const version = ++refVersion;
  const text = $('text').value.trim();
  $('results').hidden = true;
  $('expected').textContent = 'Preparando la referencia…';
  try {
    const ref = await api('/api/reference', {text});
    if (version !== refVersion) return;
    $('expected').textContent = ref.ipa;
    $('reference-note').textContent = ref.unsupported_tokens.length
      ? `La referencia contiene sonidos aún no mapeados (${ref.unsupported_tokens.join(', ')}). Verás la IPA libre, sin comparación por sonido.`
      : 'Referencia automática estadounidense. Las variantes y el acento deben revisarse antes de señalar un error.';
  } catch (error) { if (version === refVersion) $('expected').textContent = error.message; }
}
function showResults(result, text) {
  $('results').hidden = false;
  $('result-text').textContent = text;
  $('selected-model').textContent = result.label;
  $('observed').textContent = result.observed_ipa || 'Sin señal suficiente para reconocer fonemas.';
  $('notice').hidden = !result.notice;
  $('notice').textContent = result.notice || '';
  const flagged = result.units.filter(u => u.status === 'review').length;
  const calibrated = result.units.filter(u => u.status !== 'uncalibrated').length;
  $('summary').textContent = `${result.duration_seconds.toFixed(1)} s de audio · análisis en ${result.elapsed_seconds.toFixed(2)} s. ` + (result.calibration_version ? `${flagged} sonidos por revisar; ${calibrated} de ${result.units.length} unidades con umbral experimental.` : 'Sin umbrales de detección calibrados para este modelo.');
  $('details').hidden = !result.units.length;
  $('units').replaceChildren();
  const labels = {review: 'Por revisar', no_flag: 'Sin señalamiento', uncalibrated: 'Sin umbral'};
  for (const unit of result.units) {
    const row = document.createElement('tr');
    for (const value of [unit.expected_ipa, unit.observed_ipa, `${(unit.start_ms / 1000).toFixed(2)}–${(unit.end_ms / 1000).toFixed(2)} s`]) {
      const td = document.createElement('td'); td.textContent = value; row.append(td);
    }
    const td = document.createElement('td'), badge = document.createElement('span');
    badge.className = `tag ${unit.status}`; badge.textContent = labels[unit.status]; td.append(badge); row.append(td);
    $('units').append(row);
  }
  $('raw').textContent = JSON.stringify(result, null, 2);
}
function showComparison(bundle, text) {
  $('model-comparison').replaceChildren();
  const good = bundle.results.filter(r => !r.error);
  if (!good.length) throw new Error('Los modelos no pudieron procesar este audio. Intenta otra vez.');
  for (const result of bundle.results) {
    const card = document.createElement('article'); card.className = 'model-card';
    const title = document.createElement('h2'); title.textContent = result.label; card.append(title);
    const ipa = document.createElement('p'); ipa.className = 'ipa'; ipa.textContent = result.observed_ipa || result.error || result.notice || 'Sin hipótesis'; card.append(ipa);
    if (result.reference_comparison) {
      const metric = result.reference_comparison, p = document.createElement('p'); p.className = 'note';
      p.textContent = `Distancia a referencia: ${metric.distance} ediciones / ${metric.reference_units} unidades normalizadas (${(100 * metric.distance_rate).toFixed(1)} %). Menor es mejor bajo el supuesto de lectura correcta.`;
      card.append(p);
    }
    if (!result.error) {
      const button = document.createElement('button'); button.textContent = 'Ver detalle de este modelo';
      button.onclick = () => showResults(result, text); card.append(button);
    }
    $('model-comparison').append(card);
  }
  showResults(good[0], text);
  $('raw').textContent = JSON.stringify(bundle, null, 2);
}
async function analyze(blob, text) {
  if (!blob.size || blob.size > 4 * 1024 * 1024) { status('Usa un audio de hasta 4 MB y 20 segundos.', true); return; }
  lastBlob = blob; busy = true; controls(); $('results').hidden = true;
  if (audioURL) URL.revokeObjectURL(audioURL);
  audioURL = URL.createObjectURL(blob); $('playback').src = audioURL; $('playback').hidden = false;
  $('download').href = audioURL; $('download').download = `habla-prueba.${blob.type.includes('wav') ? 'wav' : blob.type.includes('ogg') ? 'ogg' : blob.type.includes('mp4') ? 'mp4' : 'webm'}`; $('download').hidden = false;
  status('Comparando la misma grabación con los modelos…');
  try {
    const audio_base64 = await new Promise((resolve, reject) => {
      const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(',')[1]); reader.onerror = reject; reader.readAsDataURL(blob);
    });
    const result = await api('/api/compare', {text, audio_base64});
    showComparison(result, text); status('Comparación lista. Todos los modelos recibieron exactamente el mismo audio.');
  } catch (error) { status(error.message || 'No se pudo leer el audio.', true); }
  finally { busy = false; controls(); }
}
function stopRecording() { if (recorder?.state === 'recording') recorder.stop(); }
$('record').addEventListener('click', async () => {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) { status('Este navegador no permite grabar aquí. Abre localhost en Chrome/Firefox o carga un audio.', true); return; }
  busy = true; controls(); status('Esperando permiso del micrófono…');
  try {
    const text = $('text').value.trim();
    await api('/api/reference', {text});
    stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: false}});
    chunks = [];
    const mimeType = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].find(t => MediaRecorder.isTypeSupported(t));
    recorder = new MediaRecorder(stream, mimeType ? {mimeType} : undefined);
    recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
    recorder.onstop = () => {
      clearInterval(timer); stream.getTracks().forEach(t => t.stop());
      const blob = new Blob(chunks, {type: recorder.mimeType}); chunks = [];
      analyze(blob, text);
    };
    recorder.onerror = () => { clearInterval(timer); stream.getTracks().forEach(t => t.stop()); busy = false; controls(); status('Falló la grabación. Vuelve a intentarlo.', true); };
    recorder.start(); started = Date.now(); $('timer').textContent = '00:00'; busy = false; controls(); $('results').hidden = true;
    status('Grabando… Lee la frase y pulsa «Detener y comparar».');
    timer = setInterval(() => {
      const seconds = Math.floor((Date.now() - started) / 1000);
      $('timer').textContent = `00:${String(seconds).padStart(2, '0')}`;
      if (seconds >= config.max_seconds - 1) stopRecording();
    }, 200);
  } catch (error) {
    stream?.getTracks().forEach(t => t.stop()); busy = false; controls();
    status(error.name === 'NotAllowedError' ? 'Permite el micrófono en el navegador, o carga un archivo de audio.' : error.message, true);
  }
});
$('stop').addEventListener('click', stopRecording);
$('recompare').addEventListener('click', () => { if (lastBlob) analyze(lastBlob, $('text').value.trim()); });
$('upload').addEventListener('change', () => { const file = $('upload').files[0]; if (file) analyze(file, $('text').value.trim()); $('upload').value = ''; });
$('phrase').addEventListener('change', () => { $('text').value = config.phrases[$('phrase').selectedIndex].text; updateReference(); });
let debounce;
$('text').addEventListener('input', () => { ++refVersion; clearTimeout(debounce); $('expected').textContent = 'Actualizando…'; $('results').hidden = true; debounce = setTimeout(updateReference, 350); });
window.addEventListener('pagehide', () => { clearInterval(timer); stream?.getTracks().forEach(t => t.stop()); if (audioURL) URL.revokeObjectURL(audioURL); });
(async () => {
  try {
    const response = await fetch('/api/config'); if (!response.ok) throw new Error('No se pudo conectar con el servidor local.'); config = await response.json();
    $('phrase').replaceChildren(...config.phrases.map((p, i) => new Option(`${i + 1}. ${p.text}`, p.id)));
    $('text').value = config.phrases[0].text;
    $('model').textContent = `${config.models.map(m => m.label).join(' · ')} · ${config.device}`;
    controls(); await updateReference(); status('Modelo listo. Permite el micrófono al pulsar «Grabar mi voz».');
  } catch (error) { status(error.message, true); }
})();
