const video = document.getElementById('video');
const shots = document.getElementById('shots');
const statusText = document.getElementById('status');
const capture = document.getElementById('capture');
const form = document.getElementById('form');
const max = Number(shots.dataset.max);
const min = Number(shots.dataset.min);
let images = [];

function showShots() {
  shots.replaceChildren(...images.map(src => {
    const img = document.createElement('img');
    img.src = src;
    img.alt = 'Captured photo';
    return img;
  }));
  capture.disabled = !video.srcObject || images.length >= max;
}

document.getElementById('start').onclick = async event => {
  try {
    await startCamera(video);
    event.target.disabled = true;
    showShots();
  } catch (error) {
    statusText.textContent = `Could not open the camera: ${error.message}`;
  }
};

capture.onclick = () => { images.push(grabFrame(video)); showShots(); };
document.getElementById('clear').onclick = () => { images = []; showShots(); };

form.onsubmit = async event => {
  event.preventDefault();
  if (images.length < min) {
    statusText.textContent = `Take at least ${min} photos first.`;
    return;
  }
  const save = form.querySelector('button');
  save.disabled = true;
  statusText.textContent = 'Saving…';
  try {
    const result = await api('/api/enrol', 'POST', {
      name: form.elements.name.value,
      code: form.elements.code.value,
      consent: form.elements.consent.checked,
      images,
    });
    statusText.textContent = `${result.name} is enrolled.`;
    form.reset();
    images = [];
    showShots();
  } catch (error) {
    statusText.textContent = error.message;
  }
  save.disabled = false;
};
