const teme = document.querySelectorAll('input[name=tema]');
for (const t of teme) {
  t.checked = t.value === (document.documentElement.dataset.tema ?? '');
  t.addEventListener('change', () => {
    if (t.value) document.documentElement.dataset.tema = t.value;
    else delete document.documentElement.dataset.tema;
    try {
      if (t.value) localStorage.setItem('tema', t.value);
      else localStorage.removeItem('tema');
    } catch { /* velja do osvežitve */ }
  });
}

const filtri = document.getElementById('filtri');
if (filtri) {
  if (matchMedia('(max-width: 799px)').matches) filtri.querySelector('details').open = false;
  let zahteva, cakanje;
  const osvezi = async () => {
    clearTimeout(cakanje);
    zahteva?.abort();
    zahteva = new AbortController();
    const izbor = new URLSearchParams(new FormData(filtri));
    for (const [k, v] of [...izbor]) {
      if (!v || (k === 'razvrsti' && v === 'dodano') || (k === 'pogled' && v === 'mreza')) izbor.delete(k);
    }
    const naslov = izbor.size ? '/?' + izbor : '/';
    try {
      const odgovor = await fetch(naslov, { signal: zahteva.signal });
      if (!odgovor.ok) throw new Error(odgovor.status);
      const stran = new DOMParser().parseFromString(await odgovor.text(), 'text/html');
      document.getElementById('vsebina').replaceWith(stran.getElementById('vsebina'));
      history.replaceState(null, '', naslov);
    } catch (e) {
      if (e.name !== 'AbortError') location.assign(naslov);
    }
  };
  filtri.addEventListener('submit', (e) => { e.preventDefault(); osvezi(); });
  filtri.addEventListener('change', (e) => { if (e.target.type === 'radio') osvezi(); });
  filtri.addEventListener('input', (e) => {
    if (e.target.type !== 'search') return;
    clearTimeout(cakanje);
    cakanje = setTimeout(osvezi, 200);
  });
}
