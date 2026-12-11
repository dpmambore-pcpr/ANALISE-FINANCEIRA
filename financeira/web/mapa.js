"use strict";
/* Mapa do Brasil desenhado neste computador, com os pontos que o extrato trouxe. */
function _xy(lon, lat) {
  const x = (lon - (-74)) / ((-28) - (-74)) * 1000;
  const y = (6 - lat) / (6 - (-34)) * 1000;
  return [x, y];
}
Telas.mapa = async function () {
  const raiz = $("#sub-mapa-mapa");
  if (!raiz) return;
  if (!estado.caso) {
    raiz.innerHTML = `<div class="vazio"><h3>Selecione um caso no topo</h3><p>O mapa aparece quando o extrato traz geolocalização.</p></div>`;
    return;
  }
  raiz.innerHTML = `<p class="nota">Montando o mapa…</p>`;
  const [base, dados] = await Promise.all([
    fetch("mapa/br_uf.json").then((r) => r.json()),
    api("GET", `/api/casos/${estado.caso}/mapa`),
  ]);
  let aneis = "";
  (base.ufs || []).forEach((uf) => {
    const d = (uf.anel || []).map((p) => _xy(p[0], p[1]).map((n) => n.toFixed(1)).join(",")).join(" ");
    aneis += `<polygon points="${d}" fill="var(--superficie-2)" stroke="var(--borda)" stroke-width="1"><title>${esc(uf.uf)}</title></polygon>`;
  });
  let pontos = "";
  (dados.gps || []).forEach((p) => {
    const [x, y] = _xy(p.lon, p.lat);
    pontos += `<circle cx="${x}" cy="${y}" r="5" fill="var(--gps)"><title>${esc(fmtData(p.data))} ${esc(p.hora || "")} ${esc(p.cidade || "")}</title></circle>`;
  });
  (dados.ips || []).forEach((p) => {
    const [x, y] = _xy(p.lon, p.lat);
    pontos += `<circle cx="${x}" cy="${y}" r="7" fill="none" stroke="var(--ip)" stroke-dasharray="3 2"><title>${esc(p.ip)} — ${esc(p.aviso)}</title></circle>`;
  });
  raiz.innerHTML = `<div class="mapa-tela"><svg viewBox="0 0 1000 1000" role="img" aria-label="Mapa do Brasil">${aneis}${pontos}</svg></div>
    <p class="nota">${esc(dados.atribuicao || base.atribuicao || "")}. ${dados.gps.length} ponto(s) de GPS, ${dados.sem_gps} registro(s) sem GPS. O círculo tracejado, quando houver, é o local aproximado do provedor, não do aparelho.</p>`;
};
Telas.ips = async function () {
  const raiz = $("#sub-mapa-ips");
  if (!raiz || !estado.caso) return;
  const r = await api("GET", `/api/casos/${estado.caso}/ips`);
  raiz.innerHTML = `<p class="nota">${esc(r.aviso)}. A cidade do IP, quando existir, é inferência.</p>
    <table><tr><th>IP</th><th>Tipo</th><th>Provedor</th><th>Cidade</th><th>Aviso</th></tr>
    ${(r.ips || []).map((i) => `<tr><td>${esc(i.ip)}</td><td>${esc(i.classe)}</td><td>${esc(i.provedor || i.as_nome || "")}</td><td>${esc(i.cidade || "")} ${esc(i.uf || "")}</td><td class="mini">${esc((i.alertas || []).join("; "))}</td></tr>`).join("")}
    </table>`;
};
Telas.oficios = function () {
  const raiz = $("#sub-mapa-oficios");
  if (!raiz) return;
  raiz.innerHTML = `<div class="cartao"><h3>Planilha para ofícios</h3>
    <p class="nota">Gera um CSV só com os IPs públicos deste caso, para o gerador de ofícios da unidade. Nome, CPF e valores do extrato não saem nesta planilha além do titular ligado ao acesso. Nada é enviado pela internet.</p>
    <p class="nota">Dados cadastrais do usuário de um IP: art. 10, § 3º, da Lei 12.965/2014 (Marco Civil da Internet) e art. 2º, § 2º, da Lei 12.830/2013. O provedor de conexão guarda os registros por 1 ano: confira a data antes de requisitar.</p>
    <button type="button" class="primario" id="btn-oficios">Baixar planilha de IPs</button></div>`;
  $("#btn-oficios").onclick = () => {
    if (!estado.caso) return alert("Selecione um caso.");
    baixar("GET", `/api/casos/${estado.caso}/oficios`, undefined, "IPs_para_oficios.csv").catch((e) => alert(e.message));
  };
};
