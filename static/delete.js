document.querySelectorAll('.delete').forEach(button => button.onclick = async () => {
  if (!confirm(button.dataset.ask)) return;
  try {
    await api(button.dataset.url, 'DELETE', {});
    location.reload();
  } catch (error) {
    alert(error.message);
  }
});
