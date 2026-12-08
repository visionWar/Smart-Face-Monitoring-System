const $ = id => document.getElementById(id);
const video = $('video');
const overlay = $('overlay');
const form = $('form');
const button = form.querySelector('button');
const photoCount = Number(button.dataset.photos);
const COLOURS = { present: '#15803d', checking: '#b45309', unknown: '#dc2626', too_far: '#64748b', spoof: '#7c3aed' };
const EVENTS = { present: 'Marked present', unknown: 'Alert: unknown person', spoof: 'Alert: photo or screen' };
const logged = new Set();
let running = false;

const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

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
    // Each kind of event is listed once.
    if (EVENTS[face.status] && !logged.has(face.status)) {
      logged.add(face.status);
      const item = document.createElement('li');
      item.textContent = `${EVENTS[face.status]} at ${new Date().toLocaleTimeString()}`;
      $('events').append(item);
    }
  }
}

function stopCamera() {
  running = false;
  if (video.srcObject) video.srcObject.getTracks().forEach(track => track.stop());
  video.srcObject = null;
  overlay.getContext('2d').clearRect(0, 0, overlay.width, overlay.height);
  $('off').hidden = false;
  $('prompt').hidden = true;
}

// Large text over the picture, where the visitor is looking.
function say(message, bad = false) {
  $('prompt').textContent = message;
  $('prompt').hidden = !message;
  $('prompt').classList.toggle('bad', bad);
}

function problem(message) {
  $('status').textContent = message;
  $('status').className = 'error';
}

async function openCamera() {
  if (video.srcObject) return;
  await startCamera(video);
  $('off').hidden = true;
  // The browser or another program can take the camera away at any moment.
  video.srcObject.getVideoTracks()[0].onended = () => {
    stopCamera();
    problem('The camera stopped. Close other apps or tabs using it, then try again.');
    form.hidden = false;
    $('steps').hidden = true;
    button.disabled = false;
  };
}

async function loop() {
  running = true;
  while (running) {
    try {
      const result = await api('/demo/api/recognize', 'POST', { image: grabFrame(video) });
      if (!running) return;
      draw(result);
      $('status').textContent = result.faces.length ? '' : 'Looking for a face…';
    } catch (error) {
      if (!running) return;
      $('status').textContent = error.message;
      if (error.message.startsWith('The demo has ended')) return stopCamera();
    }
    await wait(900);
  }
}

form.onsubmit = async event => {
  event.preventDefault();
  button.disabled = true;
  $('status').textContent = '';
  $('status').className = '';
  try {
    await openCamera();
  } catch (error) {
    problem(`Could not open the camera: ${error.message}. Allow it in the address bar.`);
    button.disabled = false;
    return;
  }
  try {
    say('Look at the camera…');
    await wait(2000);          // let the camera adjust to the light
    const images = [];
    for (let i = 1; i <= photoCount; i++) {
      say(`Hold still: photo ${i} of ${photoCount}`);
      await wait(800);
      images.push(grabFrame(video));
    }
    say('Checking your photos…');
    await api('/demo/api/enrol', 'POST', {
      images,
      name: form.elements.name.value,
      consent: form.elements.consent.checked,
    });
    say('');
    form.hidden = true;
    $('steps').hidden = false;
    loop();
  } catch (error) {
    // The camera stays on so the visitor can adjust and try again.
    let reason = error.message.replace(/^Photo \d+: /, '');
    reason = reason.charAt(0).toUpperCase() + reason.slice(1);
    say(reason, true);
    problem(reason);
    button.textContent = 'Try again';
    button.disabled = false;
  }
};

$('end').onclick = async () => {
  stopCamera();
  await api('/demo/api/end', 'POST', {}).catch(() => {});
  location.href = '/login';
};
