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
const postavitev = document.querySelector('.postavitev');
const gumbFiltri = document.querySelector('.filter');
gumbFiltri?.addEventListener('click', () => {
  gumbFiltri.setAttribute('aria-expanded', postavitev.classList.toggle('odprto'));
});

let zahteva, cakanje;
const osvezi = async () => {
  clearTimeout(cakanje);
  zahteva?.abort();
  zahteva = new AbortController();
  const izbor = new URLSearchParams(new FormData(filtri));
  for (const [k, v] of [...izbor]) {
    if (!v || (k === 'razvrsti' && v === 'igrano') || (k === 'pogled' && v === 'mreza')) izbor.delete(k);
  }
  const naslov = izbor.size ? '/?' + izbor : '/';
  const vsebina = document.getElementById('vsebina');
  if (!vsebina) return location.assign(naslov); // Meni je tudi na strani igre in v nastavitvah.
  try {
    const odgovor = await fetch(naslov, { signal: zahteva.signal });
    if (!odgovor.ok) throw new Error(odgovor.status);
    const stran = new DOMParser().parseFromString(await odgovor.text(), 'text/html');
    vsebina.replaceWith(stran.getElementById('vsebina'));
    history.replaceState(null, '', naslov);
    scrollTo(0, 0);
  } catch (e) {
    if (e.name !== 'AbortError') location.assign(naslov);
  }
};
filtri.addEventListener('submit', (e) => { e.preventDefault(); osvezi(); });
for (const polje of filtri.elements) {
  if (polje.type === 'search') {
    polje.addEventListener('input', () => {
      clearTimeout(cakanje);
      cakanje = setTimeout(osvezi, 200);
    });
  } else if (polje.name) polje.addEventListener('change', osvezi);
}
