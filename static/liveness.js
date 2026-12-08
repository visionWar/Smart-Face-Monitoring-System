const video = document.getElementById('video');
const statusText = document.getElementById('status');
const record = document.getElementById('record');
const labelSelect = document.getElementById('label');
const TARGET = 40;
const URL_DATA = '/api/liveness/data';

async function refresh() {
  const data = await api(URL_DATA);
  const rows = [['Type', 'Sessions', 'Images'],
    ...Object.entries(data).map(([name, c]) => [name, c.sessions, c.images])];
  document.getElementById('summary').replaceChildren(...rows.map((cells, i) => {
    const row = document.createElement('tr');
    row.append(...cells.map(value => {
      const cell = document.createElement(i ? 'td' : 'th');
      cell.textContent = value;
      return cell;
    }));
    return row;
  }));
}

document.getElementById('start').onclick = async event => {
  try {
    await startCamera(video);
    event.target.disabled = true;
    record.disabled = false;
  } catch (error) {
    statusText.textContent = `Could not open the camera: ${error.message}`;
  }
};

record.onclick = async () => {
  record.disabled = labelSelect.disabled = true;
  const label = labelSelect.value;
  const session = String(Date.now());
  let saved = 0;
  try {
    // Stop after 120 tries so a hidden face cannot loop for ever.
    for (let tries = 0; tries < 120 && saved < TARGET; tries++) {
      const result = await api(URL_DATA, 'POST', { label, session, image: grabFrame(video) });
      if (result.saved) saved++;
      statusText.textContent = result.saved ? `Saved ${saved} of ${TARGET}`
        : result.faces > 1 ? 'Only one face may be visible.' : 'No face found, or too far away.';
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    statusText.textContent = `Session finished: ${saved} images saved.`;
    await refresh();
  } catch (error) {
    statusText.textContent = error.message;
  }
  record.disabled = labelSelect.disabled = false;
};

document.getElementById('delete').onclick = async () => {
  if (!confirm('Permanently delete every collected liveness image?')) return;
  await api(URL_DATA, 'DELETE', {});
  await refresh();
};

refresh();
