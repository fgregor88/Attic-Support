// V glavi strani, da se izbrana tema uporabi pred prvim izrisom.
document.documentElement.classList.add('js');
try {
  const tema = localStorage.getItem('tema');
  if (tema === 'svetla' || tema === 'temna') document.documentElement.dataset.tema = tema;
} catch { /* brez shranjene teme velja tema naprave */ }

// Velikost naslovnic v pikah in značke z oceno v odstotkih. Brez izbire velja slog.css.
const uporabiVelikosti = () => {
  for (const [ime, enota] of [['naslovnica', 'px'], ['znacka', '%']]) {
    let n = 0;
    try { n = Number(localStorage.getItem(ime)); } catch { /* velja privzeta velikost */ }
    if (n > 0) document.documentElement.style.setProperty('--' + ime, enota === '%' ? n / 100 : n + enota);
    else document.documentElement.style.removeProperty('--' + ime);
  }
};
uporabiVelikosti();
addEventListener('pageshow', (e) => { if (e.persisted) uporabiVelikosti(); });
