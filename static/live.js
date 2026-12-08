const $ = id => document.getElementById(id);
const video = $('video');
const overlay = $('overlay');
let run = 0;          // changes on every start/stop so old loops end
let toastTimer;

const COLOURS = { present: '#15803d', checking: '#b45309', unknown: '#dc2626', too_far: '#64748b', spoof: '#7c3aed' };

function label(face) {
  if (face.status === 'present') return face.name;
  if (face.status === 'checking') return `${face.name}…`;
  if (face.status === 'spoof') return 'Photo or screen?';
  return face.status === 'too_far' ? 'Move closer' : 'Unknown';
}

function draw(result) {
  overlay.width = result.width;
  overlay.height = result.height;
  const g = overlay.getContext('2d');
  g.lineWidth = 3;
  g.font = '600 18px system-ui';
  for (const face of result.faces) {
    const [x, y, w, h] = face.box;
    g.strokeStyle = g.fillStyle = COLOURS[face.status];
    g.strokeRect(x, y, w, h);
    g.fillText(label(face), x, y > 24 ? y - 8 : y + h + 20);
  }
}

function toast(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 4000);
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function show(state) {
  const open = Boolean(state.started_at);
  const running = Boolean(video.srcObject);
  $('count').textContent = state.present.length;
  $('enrolled').textContent = state.enrolled;
  $('alerts').textContent = state.alerts_today;
  $('badge').textContent = state.alerts_today;
  $('badge').hidden = !state.alerts_today;
  $('since').textContent = open
    ? `Session started ${state.started_at.slice(0, 16)}`
    : 'No attendance session is running.';
  $('start').disabled = false;
  $('start').hidden = running;
  $('start').textContent = open ? 'Resume camera' : 'Start attendance';
  $('finish').hidden = !open;

  const items = state.present.map(row => {
    const item = document.createElement('li');
    const who = element('div', row.name);
    who.append(element('small', row.code));
    item.append(element('span', row.name.charAt(0).toUpperCase(), 'avatar'), who,
      element('time', row.first_seen.slice(0, 5)));
    return item;
  });
  if (!items.length) items.push(element('li', open ? 'Nobody marked yet.' : 'Start attendance to begin a new list.', 'empty'));
  $('present').replaceChildren(...items);
}

async function refresh() {
  show(await api('/api/session'));
}

function stopCamera() {
  run++;
  if (video.srcObject) video.srcObject.getTracks().forEach(track => track.stop());
  video.srcObject = null;
  overlay.getContext('2d').clearRect(0, 0, overlay.width, overlay.height);
  $('off').hidden = false;
  $('status').textContent = '';
}

async function loop(mine) {
  while (mine === run) {
    try {
      const result = await api('/api/recognize', 'POST', { image: grabFrame(video) });
      if (mine !== run) return;
      draw(result);
      $('status').textContent = result.faces.length ? `${result.faces.length} face(s) in view` : 'Looking for a face…';
      for (const face of result.faces) {
        if (face.new) toast(`${face.name} marked present`);
        if (face.alert) toast(face.status === 'spoof' ? 'Alert: photo or screen shown' : 'Alert: unknown person');
      }
      if (result.faces.some(face => face.new || face.alert)) await refresh();
    } catch (error) {
      $('status').textContent = error.message;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}

$('start').onclick = async () => {
  $('start').disabled = true;
  try {
    await startCamera(video);
    $('off').hidden = true;
    show(await api('/api/session/start', 'POST', {}));
    loop(++run);
  } catch (error) {
    stopCamera();
    $('status').textContent = `Could not start: ${error.message}`;
    $('start').disabled = false;
  }
};

$('finish').onclick = async () => {
  if (!confirm('Finish attendance? The list is cleared and saved under Records.')) return;
  stopCamera();
  try {
    show(await api('/api/session/finish', 'POST', {}));
    toast('Attendance finished and saved');
  } catch (error) {
    $('status').textContent = error.message;
  }
};

refresh();
