"use strict";
const MESES_ABREV = ["jan","fev","mar","abr","mai","jun","jul","ago","set","out","nov","dez"];
const MESES_NOME = ["janeiro","fevereiro","março","abril","maio","junho","julho","agosto","setembro","outubro","novembro","dezembro"];
const DIAS_SEMANA = ["dom","seg","ter","qua","qui","sex","sáb"];
const SEM_FUSO = "fuso não informado";
const FUSO_BRASILIA_MIN = -180;
const Telas = {};

function fmtData(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso ?? "").trim());
  return m ? `${m[3]}/${m[2]}/${m[1]}` : String(iso ?? "");
}
function fmtMes(iso) {
  const m = /^(\d{4})-(\d{2})/.exec(String(iso ?? "").trim());
  if (!m || +m[2] < 1 || +m[2] > 12) return String(iso ?? "");
  return `${MESES_ABREV[+m[2] - 1]}/${m[1]}`;
}
function fusoMinutos(fuso) {
  const t = String(fuso ?? "").trim();
  if (!t) return null;
  if (/^(Z|UTC|GMT)$/i.test(t)) return 0;
  const m = /^(?:UTC|GMT)?\s*([+\-\u2212])\s*(\d{1,2})(?::?(\d{2}))?$/i.exec(t);
  if (!m || +m[2] > 14 || +(m[3] || 0) > 59) return null;
  const total = +m[2] * 60 + +(m[3] || 0);
  return m[1] === "+" ? total : -total;
}
function fusoRotulo(min) {
  if (min == null) return SEM_FUSO;
  const a = Math.abs(min), p = (n) => String(n).padStart(2, "0");
  return `UTC${min >= 0 ? "+" : "\u2212"}${p(Math.floor(a / 60))}:${p(a % 60)}`;
}
function fmtDataHora(data, hora, fuso) {
  if (!data) return "";
  if (!hora) return fmtData(data);
  const min = fusoMinutos(fuso);
  const h = String(hora).slice(0, 8);
  if (min == null) return `${fmtData(data)} ${h} (${SEM_FUSO})`;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(data));
  const partes = h.split(":").map(Number);
  if (!m || partes.some((n) => Number.isNaN(n))) return `${fmtData(data)} ${h} (${fusoRotulo(min)})`;
  const t = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], partes[0] || 0, partes[1] || 0, partes[2] || 0) + (FUSO_BRASILIA_MIN - min) * 60000);
  const z = (n) => String(n).padStart(2, "0");
  return `${z(t.getUTCDate())}/${z(t.getUTCMonth() + 1)}/${t.getUTCFullYear()} ${z(t.getUTCHours())}:${z(t.getUTCMinutes())}:${z(t.getUTCSeconds())} (${fusoRotulo(FUSO_BRASILIA_MIN)})`;
}
function lerDataBR(texto) {
  const t = String(texto ?? "").trim();
  let d, m, a, r;
  if ((r = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(t))) { a = +r[1]; m = +r[2]; d = +r[3]; }
  else if ((r = /^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{2}|\d{4})$/.exec(t))) { d = +r[1]; m = +r[2]; a = +r[3]; }
  else if ((r = /^(\d{2})(\d{2})(\d{4}|\d{2})$/.exec(t))) { d = +r[1]; m = +r[2]; a = +r[3]; }
  else return null;
  if (a < 100) a += a < 70 ? 2000 : 1900;
  const dt = new Date(Date.UTC(a, m - 1, d));
  if (dt.getUTCFullYear() !== a || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return null;
  return `${a}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}
function fmtDoc(doc) {
  const t = String(doc ?? "").trim();
  if (!t || /[*xX]/.test(t)) return t;
  const d = t.replace(/\D/g, "");
  if (d.length === 11) return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9)}`;
  if (d.length === 14) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
  return t;
}
function rotuloPessoa(nome, doc) {
  const n = String(nome ?? "").trim(), d = fmtDoc(doc);
  if (!n) return d || "(nome não informado)";
  return `${n} \u2014 ${d || "sem CPF/CNPJ"}`;
}
function icone(nome) {
  return `<svg class="ico" aria-hidden="true"><use href="icones.svg#i-${String(nome).replace(/[^a-z0-9-]/gi, "")}"></use></svg>`;
}
function corTema(variavel) {
  return getComputedStyle(document.documentElement).getPropertyValue(variavel).trim();
}
const BANCOS_SELO = {};
function seloBanco(codigoOuNome) {
  const t = String(codigoOuNome ?? "").trim();
  const m = /^(\d{1,3})/.exec(t);
  const cod = m ? m[1].padStart(3, "0") : "";
  const b = (cod && BANCOS_SELO[cod]) || null;
  if (!b) return "";
  if (b.logo) return `<img class="selo-banco selo-logo" src="/api/logos/${b.logo}" alt="">`;
  return `<span class="selo-banco" style="background:${b.cor};color:${b.texto}" title="${b.nome || ""}">${b.sigla}</span>`;
}
function bancoComSelo(codigoOuNome, rotulo) {
  const texto = rotulo ?? codigoOuNome;
  if (!texto) return "";
  return `<span class="banco-rotulo">${seloBanco(codigoOuNome)}${typeof esc === "function" ? esc(texto) : texto}</span>`;
}
function ligarRecolher(cartao, chave, resumo) {
  if (!cartao || cartao.dataset.recolher) return;
  cartao.dataset.recolher = chave;
  const titulo = cartao.querySelector("h3");
  if (!titulo) return;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn-recolher";
  const linha = document.createElement("p");
  linha.className = "resumo-recolhido nota";
  titulo.appendChild(btn);
  titulo.insertAdjacentElement("afterend", linha);
  const pintar = () => {
    const rec = localStorage.getItem("valores_recolhido:" + chave) === "1";
    cartao.classList.toggle("recolhido", rec);
    btn.textContent = rec ? "Mostrar \u25BC" : "Recolher \u25B2";
    btn.setAttribute("aria-expanded", rec ? "false" : "true");
    linha.textContent = rec && resumo ? resumo() : "";
  };
  btn.onclick = () => {
    const rec = localStorage.getItem("valores_recolhido:" + chave) === "1";
    localStorage.setItem("valores_recolhido:" + chave, rec ? "0" : "1");
    pintar();
  };
  cartao.atualizarRecolher = pintar;
  pintar();
}
const Periodo = { ini: "", fim: "" };
function definirPeriodo(ini, fim, quem) {
  Periodo.ini = ini || "";
  Periodo.fim = fim || "";
  document.dispatchEvent(new CustomEvent("periodo-mudou", { detail: { ini: Periodo.ini, fim: Periodo.fim, quem: quem || "" } }));
}
