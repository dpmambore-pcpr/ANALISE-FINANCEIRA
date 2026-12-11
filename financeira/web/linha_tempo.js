"use strict";
Telas.linha = async function () {
  const raiz = $("#linha-raiz");
  if (!raiz) return;
  if (!estado.caso) {
    raiz.innerHTML = `<div class="vazio"><h3>Selecione um caso no topo</h3><p>A linha do tempo mostra cada conta numa trilha.</p></div>`;
    return;
  }
  const r = await api("GET", `/api/casos/${estado.caso}/linha`);
  const trilhas = r.trilhas || [];
  if (!trilhas.length) {
    raiz.innerHTML = `<div class="vazio"><h3>Ainda não há movimentação</h3><p>Importe um extrato para ver a linha do tempo.</p></div>`;
    return;
  }
  const dias = [...new Set(trilhas.flatMap((t) => t.itens.map((i) => i.data).filter(Boolean)))].sort();
  const W = 1100, topo = 36, faixa = 72;
  const H = topo + trilhas.length * faixa + 24;
  const xDe = (data) => {
    if (dias.length < 2) return 80;
    const i = Math.max(0, dias.indexOf(data));
    return 70 + (i / (dias.length - 1)) * (W - 120);
  };
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Linha do tempo">`;
  dias.forEach((d) => {
    const x = xDe(d);
    svg += `<text x="${x}" y="18" text-anchor="middle" font-size="11" fill="var(--texto-2)">${esc(fmtData(d))}</text>`;
  });
  trilhas.forEach((t, i) => {
    const y = topo + i * faixa + 28;
    svg += `<text x="8" y="${y - 16}" font-size="12" fill="var(--texto)">${esc(t.pessoa || t.conta)}</text>`;
    svg += `<line x1="70" y1="${y}" x2="${W - 40}" y2="${y}" stroke="var(--borda)"/>`;
    t.itens.forEach((item) => {
      if (!item.data) return;
      const x = xDe(item.data);
      const sobe = item.natureza === "C";
      const cor = sobe ? "var(--credito)" : "var(--debito)";
      const dy = sobe ? -16 : 16;
      svg += `<circle cx="${x}" cy="${y + dy}" r="5" fill="${cor}"><title>${esc(fmtData(item.data))} ${esc(item.hora || "")} ${sobe ? "entrou" : "saiu"}</title></circle>`;
    });
  });
  svg += "</svg>";
  const hist = (r.histograma || []).map((h) => `<div class="mini">${esc(fmtData(h.data))}: entrou ${(h.cred / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })} · saiu ${(h.deb / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })}</div>`).join("");
  raiz.innerHTML = `<div class="linha-tela">${svg}</div><div class="cartao"><h3>Por dia</h3>${hist || "<p class='nota'>Sem dias.</p>"}</div>
    <p class="nota">O crédito sobe (verde) e o débito desce (laranja). O horário, quando o banco informa o fuso, já está no de Brasília.</p>`;
};
