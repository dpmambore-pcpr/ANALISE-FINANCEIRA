"use strict";
/* Aplica o tema antes de desenhar a página. Sem este arquivo, o modo escuro pisca no claro. */
(function () {
  function escuro(modo) {
    return modo === "escuro" || (modo !== "claro" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }
  function aplicar(modo) {
    if (escuro(modo)) document.documentElement.setAttribute("data-tema", "escuro");
    else document.documentElement.removeAttribute("data-tema");
  }
  var salvo = "auto";
  try { salvo = localStorage.getItem("tema") || "auto"; } catch (e) { salvo = "auto"; }
  aplicar(salvo);
  window.Tema = {
    modo: function () { try { return localStorage.getItem("tema") || "auto"; } catch (e) { return "auto"; } },
    definir: function (modo) {
      try { localStorage.setItem("tema", modo); } catch (e) { /* navegador sem armazenamento */ }
      aplicar(modo);
      document.dispatchEvent(new Event("tema-mudou"));
    },
  };
  var mq = window.matchMedia("(prefers-color-scheme: dark)");
  if (mq.addEventListener) mq.addEventListener("change", function () { if (window.Tema.modo() === "auto") aplicar("auto"); });
})();
