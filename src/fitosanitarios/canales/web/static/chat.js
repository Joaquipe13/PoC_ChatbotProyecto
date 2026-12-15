"use strict";

const $ = selector => document.querySelector(selector);
const chat = $("#chat");
const texto = $("textarea");
const estado = $("#estado");
const archivo = $("#archivo");
let sesion = crypto.randomUUID();
let foto = null;
let ocupado = false;

function actualizar() {
  $("#enviar").disabled = ocupado || !(texto.value.trim() || foto);
  $("#foto").disabled = $("#nuevo").disabled = texto.disabled = ocupado;
  texto.style.height = "auto";
  texto.style.height = texto.scrollHeight + "px";
}

function aviso(mensaje = "", error = false) {
  estado.textContent = mensaje;
  estado.classList.toggle("error", error);
}

function adjuntar(datos, nombre = "") {
  foto = datos;
  $("#adjunto").hidden = !foto;
  $("#adjunto span").textContent = nombre;
  if (foto) $("#adjunto img").src = foto;
  else $("#adjunto img").removeAttribute("src");
  archivo.value = "";
  actualizar();
}

$("#foto").onclick = () => archivo.click();
$("#quitar").onclick = () => adjuntar(null);
archivo.onchange = () => {
  const file = archivo.files[0];
  if (!file) return;
  aviso();
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 8 * 1024 ** 2) {
    archivo.value = "";
    return aviso("Elegí una foto JPG, PNG o WebP de hasta 8 MB.", true);
  }
  const lector = new FileReader();
  ocupado = true;
  actualizar();
  lector.onload = () => adjuntar(lector.result, file.name);
  lector.onerror = () => aviso("No pude abrir esa foto. Probá con otra.", true);
  lector.onloadend = () => { ocupado = false; actualizar(); };
  lector.readAsDataURL(file);
};

function respuesta(mensaje) {
  const fila = document.createElement("article");
  fila.className = "bot";
  fila.setAttribute("aria-label", "Asistente");
  // Opciones de repregunta del formateador, en el orden de cada pregunta.
  let grupo = null;
  for (const linea of mensaje.split("\n")) {
    const lista = linea.match(/^   - (.+)$/);
    const opciones = lista ? [lista[1]] : /^(\s*\[[^\]]+\])+\s*$/.test(linea)
      ? Array.from(linea.matchAll(/\[([^\]]+)\]/g), m => m[1]) : [];
    if (opciones.length) {
      if (!grupo) {
        grupo = document.createElement("div");
        grupo.className = "opciones";
        fila.append(grupo);
      }
      for (const opcion of opciones) {
        const boton = document.createElement("button");
        boton.textContent = opcion;
        boton.onclick = () => enviar(opcion);
        grupo.append(boton);
      }
    } else {
      grupo = null;
      for (const parte of linea.split(/(\*[^*]+\*|_[^_]+_)/g)) {
        if (/^(\*.+\*|_.+_)$/.test(parte)) {
          const marca = document.createElement(parte.startsWith("*") ? "strong" : "em");
          marca.textContent = parte.slice(1, -1);
          fila.append(marca);
        } else fila.append(parte);
      }
      fila.append("\n");
    }
  }
  chat.append(fila);
}

async function enviar(consulta) {
  if (ocupado || !(consulta || foto)) return;
  ocupado = true;
  $("#inicio").hidden = $("nav").hidden = true;
  chat.hidden = false;
  const botones = chat.querySelectorAll("button:enabled");
  botones.forEach(b => b.disabled = true);
  const fila = document.createElement("article");
  fila.className = "usuario";
  fila.setAttribute("aria-label", "Vos");
  fila.textContent = consulta;
  const imagen = foto;
  const nombre = $("#adjunto span").textContent;
  if (imagen) fila.append($("#adjunto img").cloneNode());
  chat.append(fila);
  texto.value = "";
  adjuntar(null);
  aviso(imagen ? "Leyendo la receta…" : "Consultando…");
  chat.scrollTop = chat.scrollHeight;
  let problema = "No recibí una respuesta. Revisá el servidor local y volvé a intentar.";
  try {
    const resp = await fetch("/api/mensaje", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({session_id: sesion, texto: consulta, imagen_base64: imagen?.split(",")[1]})
    });
    const datos = await resp.json();
    if (!resp.ok || !datos.mensajes?.length) {
      if (typeof datos.detail === "string") problema = datos.detail;
      throw new Error(problema);
    }
    aviso();
    datos.mensajes.forEach(respuesta);
    fila.nextElementSibling.scrollIntoView({block: "start"});
  } catch {
    fila.remove();
    botones.forEach(b => b.disabled = false);
    texto.value = consulta;
    adjuntar(imagen, nombre);
    aviso(problema, true);
  } finally {
    ocupado = false;
    actualizar();
    texto.focus();
  }
}

$("#nuevo").onclick = () => {
  sesion = crypto.randomUUID();
  chat.replaceChildren();
  chat.hidden = true;
  $("#inicio").hidden = $("nav").hidden = false;
  texto.value = "";
  adjuntar(null);
  aviso();
  texto.focus();
};

document.querySelectorAll("[data-ejemplo]").forEach(boton => {
  boton.onclick = () => {
    texto.value = boton.dataset.ejemplo;
    actualizar();
    texto.focus();
  };
});
texto.oninput = actualizar;
texto.onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    enviar(texto.value.trim());
  }
};
$("form").onsubmit = e => {
  e.preventDefault();
  enviar(texto.value.trim());
};
actualizar();
