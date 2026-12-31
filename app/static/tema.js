// V glavi strani, da se izbrana tema uporabi pred prvim izrisom.
document.documentElement.classList.add('js');
try {
  const tema = localStorage.getItem('tema');
  if (tema === 'svetla' || tema === 'temna') document.documentElement.dataset.tema = tema;
} catch { /* brez shranjene teme velja tema naprave */ }
