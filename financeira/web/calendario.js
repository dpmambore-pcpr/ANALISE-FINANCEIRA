"use strict";
/* Calendário que só deixa clicar nos dias que existem no extrato. */
const Calendario = {
  criar(container, opcoes) {
    const op = opcoes || {};
    const el = typeof container === "string" ? document.querySelector(container) : container;
    const estado = { dias: {}, meses: [], indice: 0, ini: op.ini || "", fim: op.fim || "", aberto: false, aviso: "" };
    el.innerHTML = `<div class="cal-campo"><button type="button" class="cal-abrir">Período</button>
      <input class="cal-digitar" placeholder="dd/mm/aaaa" size="12" aria-label="Data inicial">
      <span class="nota cal-ate">até</span>
      <input class="cal-digitar2" placeholder="dd/mm/aaaa" size="12" aria-label="Data final">
      <div class="cal oculto"></div><p class="nota cal-aviso"></p></div>`;
    const painel = el.querySelector(".cal");
    const aviso = el.querySelector(".cal-aviso");
    const botao = el.querySelector(".cal-abrir");
    function rotulo() {
      const a = estado.ini ? fmtData(estado.ini) : "início";
      const b = estado.fim ? fmtData(estado.fim) : "fim";
      botao.textContent = (estado.ini || estado.fim) ? `${a} até ${b}` : "Todo o período";
    }
    function emitir() {
      if (op.de) op.de.value = estado.ini || "";
      if (op.ate) op.ate.value = estado.fim || "";
      rotulo();
      if (op.aoMudar) op.aoMudar(estado.ini, estado.fim);
    }
    function mesDo(iso) { return String(iso || "").slice(0, 7); }
    async function carregar() {
      if (typeof estadoCaso !== "function" && typeof exigirCaso !== "function") return;
      let caso = null;
      try { caso = (window.estado && window.estado.caso) || null; } catch (e) { caso = null; }
      if (!caso) { estado.dias = {}; estado.meses = []; return; }
      const lista = await api("GET", `/api/casos/${caso}/datas?origem=${encodeURIComponent(op.origem || "tudo")}`);
      estado.dias = {};
      (lista || []).forEach((d) => { estado.dias[d.data] = d; });
      estado.meses = [...new Set(Object.keys(estado.dias).map(mesDo))].sort();
      const alvo = mesDo(estado.ini) || (estado.meses[0] || "");
      estado.indice = Math.max(0, estado.meses.indexOf(alvo));
    }
    function desenhar() {
      const mes = estado.meses[estado.indice];
      if (!mes) { painel.innerHTML = `<p class="nota">Ainda não há datas neste caso.</p>`; return; }
      const [ano, m] = mes.split("-").map(Number);
      const primeiro = new Date(Date.UTC(ano, m - 1, 1)).getUTCDay();
      const ultimo = new Date(Date.UTC(ano, m, 0)).getUTCDate();
      let html = `<div class="cal-cab"><button type="button" data-nav="-1" aria-label="Mês anterior">‹</button><b>${MESES_NOME[m - 1]} ${ano}</b><button type="button" data-nav="1" aria-label="Mês seguinte">›</button></div>`;
      html += `<div class="cal-grade">${DIAS_SEMANA.map((d) => `<span class="mini">${d}</span>`).join("")}`;
      for (let i = 0; i < primeiro; i++) html += "<span></span>";
      for (let dia = 1; dia <= ultimo; dia++) {
        const iso = `${ano}-${String(m).padStart(2, "0")}-${String(dia).padStart(2, "0")}`;
        const info = estado.dias[iso];
        const no = estado.ini && estado.fim && iso >= estado.ini && iso <= estado.fim;
        const titulo = info ? `${fmtData(iso)}: ${info.n_lanc || 0} lançamentos` : "";
        html += `<button type="button" data-dia="${iso}" ${info ? "" : "disabled"} class="${info ? "tem" : ""} ${no ? "no-intervalo" : ""}" title="${titulo}">${dia}</button>`;
      }
      html += `</div><div class="linha-filtros"><button type="button" data-atalho="tudo">Todo o período</button><button type="button" data-atalho="primeiro">Primeiro dia</button><button type="button" data-atalho="ultimo">Último dia</button><button type="button" data-atalho="mes">Mês inteiro</button></div>`;
      painel.innerHTML = html;
      painel.querySelector("[data-nav='-1']").onclick = () => { if (estado.indice > 0) { estado.indice -= 1; desenhar(); } };
      painel.querySelector("[data-nav='1']").onclick = () => { if (estado.indice < estado.meses.length - 1) { estado.indice += 1; desenhar(); } };
      painel.querySelectorAll("[data-dia]").forEach((b) => {
        b.onclick = () => {
          const iso = b.dataset.dia;
          if (!estado.ini || (estado.ini && estado.fim)) { estado.ini = iso; estado.fim = ""; }
          else if (iso < estado.ini) { estado.fim = estado.ini; estado.ini = iso; }
          else estado.fim = iso;
          aviso.textContent = "";
          desenhar();
          emitir();
        };
      });
      painel.querySelector("[data-atalho=tudo]").onclick = () => { estado.ini = ""; estado.fim = ""; aviso.textContent = ""; emitir(); desenhar(); };
      painel.querySelector("[data-atalho=primeiro]").onclick = () => { const k = Object.keys(estado.dias).sort(); estado.ini = estado.fim = k[0] || ""; emitir(); desenhar(); };
      painel.querySelector("[data-atalho=ultimo]").onclick = () => { const k = Object.keys(estado.dias).sort(); estado.ini = estado.fim = k[k.length - 1] || ""; emitir(); desenhar(); };
      painel.querySelector("[data-atalho=mes]").onclick = () => {
        const chaves = Object.keys(estado.dias).filter((d) => d.startsWith(mes)).sort();
        estado.ini = chaves[0] || ""; estado.fim = chaves[chaves.length - 1] || ""; emitir(); desenhar();
      };
    }
    function aceitarDigitado(campo, qual) {
      const iso = lerDataBR(campo.value);
      if (!iso) { if (campo.value.trim()) aviso.textContent = "Use o formato dd/mm/aaaa."; return; }
      if (!estado.dias[iso]) aviso.textContent = `${fmtData(iso)} não aparece no extrato, mas vale como limite.`;
      else aviso.textContent = "";
      estado[qual] = iso;
      emitir();
    }
    botao.onclick = async () => {
      estado.aberto = !estado.aberto;
      painel.classList.toggle("oculto", !estado.aberto);
      if (estado.aberto) { await carregar(); desenhar(); }
    };
    el.querySelector(".cal-digitar").onchange = (e) => aceitarDigitado(e.target, "ini");
    el.querySelector(".cal-digitar2").onchange = (e) => aceitarDigitado(e.target, "fim");
    rotulo();
    return {
      definir(ini, fim) { estado.ini = ini || ""; estado.fim = fim || ""; rotulo(); },
      valor() { return { ini: estado.ini, fim: estado.fim }; },
      async recarregar() { await carregar(); if (estado.aberto) desenhar(); },
    };
  },
};
