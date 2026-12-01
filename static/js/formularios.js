// Campos con mínimo de caracteres (atributo data-minimo): contador debajo, borde rojo mientras falta texto
// y verde con ✓ cuando alcanza. Si se intenta enviar incompleto, no se envía y salta al campo que falta.
(function () {
  "use strict";

  const ROJO = ["border-red-600", "bg-red-50"];
  const VERDE = ["border-green-600"];
  const NEUTRO = ["border-slate-300"];

  function medir(campo) {
    const minimo = Number(campo.dataset.minimo);
    const largo = campo.value.trim().length;
    // data-opcional: vacío también vale (si se escribe algo, debe llegar al mínimo).
    const vacioPermitido = campo.hasAttribute("data-opcional") && largo === 0;
    return { minimo: minimo, largo: largo, completo: vacioPermitido || largo >= minimo };
  }

  function pintar(campo, forzar) {
    const m = medir(campo);
    // El rojo aparece cuando la persona ya empezó a escribir (o intentó enviar), no apenas abre la pantalla.
    const error = !m.completo && (forzar || campo.dataset.tocado);
    campo.classList.remove.apply(campo.classList, ROJO.concat(VERDE, NEUTRO));
    campo.classList.add.apply(campo.classList, m.completo ? VERDE : error ? ROJO : NEUTRO);

    const contador = campo.contadorMinimo;
    if (!contador) return;
    if (m.completo) contador.textContent = "✓ Listo (" + m.largo + " caracteres)";
    else if (error) contador.textContent = "Faltan " + (m.minimo - m.largo) + " caracteres (mínimo " + m.minimo + ")";
    else contador.textContent = m.largo + " / " + m.minimo + " caracteres mínimo";
    contador.className = "mt-1 block text-sm font-semibold " +
      (m.completo ? "text-green-800" : error ? "text-red-600" : "text-slate-500");
  }

  function iniciar(raiz) {
    raiz.querySelectorAll("[data-minimo]").forEach(function (campo) {
      if (campo.dataset.validacion) return;
      campo.dataset.validacion = "1";
      if (!campo.hasAttribute("data-sin-contador")) {
        campo.contadorMinimo = document.createElement("span");
        campo.insertAdjacentElement("afterend", campo.contadorMinimo);
      }
      campo.addEventListener("input", function () { campo.dataset.tocado = "1"; pintar(campo); });
      campo.addEventListener("blur", function () { if (campo.value) campo.dataset.tocado = "1"; pintar(campo); });
      pintar(campo);
    });
  }

  // Fase de captura: corre antes que HTMX y que el bloqueo "Enviando…", así el botón no queda bloqueado.
  document.addEventListener("submit", function (evento) {
    const formulario = evento.target;
    if (formulario.hasAttribute("data-reporte")) return; // el reporte del operador lo valida reportes.js
    const incompletos = Array.from(formulario.querySelectorAll("[data-minimo]")).filter(function (c) {
      return !medir(c).completo;
    });
    if (!incompletos.length) return;
    evento.preventDefault();
    evento.stopImmediatePropagation();
    incompletos.forEach(function (c) { pintar(c, true); });
    incompletos[0].focus();
    incompletos[0].scrollIntoView({ block: "center", behavior: "smooth" });
  }, true);

  document.addEventListener("DOMContentLoaded", function () { iniciar(document); });
  document.addEventListener("htmx:load", function (e) { iniciar(e.target); });
})();

// Confirmación antes de enviar (atributo data-confirmar en el formulario). Usa la ventana #confirmar de base.html.
// Textos: data-confirmar (pregunta), data-confirmar-detalle y data-confirmar-si (botón). {campo} se reemplaza por el
// data-nombre de la opción marcada de ese campo; si falta elegir alguna, no se pregunta y el servidor dice qué falta.
(function () {
  "use strict";

  const ventana = document.getElementById("confirmar");
  if (!ventana) return;
  const titulo = ventana.querySelector("[data-titulo]");
  const detalle = ventana.querySelector("[data-detalle]");
  const si = ventana.querySelector("[data-si]");
  let pendiente = null;

  function rellenar(texto, formulario) {
    let completo = true;
    const resultado = (texto || "").replace(/\{(\w+)\}/g, function (_, campo) {
      const marcada = formulario.querySelector('input[name="' + campo + '"]:checked');
      if (!marcada) completo = false;
      return marcada ? (marcada.dataset.nombre || marcada.value) : "";
    });
    return completo ? resultado : null;
  }

  // Fase de captura, después de la validación de mínimos (registrada antes): corre antes que HTMX y "Enviando…".
  document.addEventListener("submit", function (evento) {
    const formulario = evento.target;
    if (!formulario.hasAttribute("data-confirmar")) return;
    if (formulario.dataset.confirmado) { delete formulario.dataset.confirmado; return; }
    const pregunta = rellenar(formulario.dataset.confirmar, formulario);
    if (pregunta === null) return;
    evento.preventDefault();
    evento.stopImmediatePropagation();
    pendiente = { formulario: formulario, boton: evento.submitter };
    titulo.textContent = pregunta;
    detalle.textContent = rellenar(formulario.dataset.confirmarDetalle, formulario) || "";
    detalle.hidden = !detalle.textContent;
    si.textContent = formulario.dataset.confirmarSi || "Sí, confirmar";
    ventana.showModal();
    si.focus();
  }, true);

  si.addEventListener("click", function () {
    const p = pendiente;
    pendiente = null;
    ventana.close();
    if (!p) return;
    p.formulario.dataset.confirmado = "1";
    p.formulario.requestSubmit(p.boton || undefined);
  });
  ventana.querySelector("[data-no]").addEventListener("click", function () { ventana.close(); });
  ventana.addEventListener("close", function () { pendiente = null; });
  // Tocar fuera de la ventana también cancela.
  ventana.addEventListener("click", function (e) { if (e.target === ventana) ventana.close(); });
})();
