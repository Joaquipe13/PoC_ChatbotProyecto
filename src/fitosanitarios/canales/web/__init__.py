"""Chat local. Arrancar con uvicorn fitosanitarios.canales.web:app --app-dir src."""

import base64
from collections.abc import Callable
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import UUID4, BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fitosanitarios.canales.chequeo_credenciales import chequear_al_arrancar
from fitosanitarios.canales.notebook import Conversacion
from fitosanitarios.config import get_settings

MAX_BYTES = 8 * 1024 * 1024
# La PoC local es de un solo operario. Cada chat conserva su propio historial.
AGENDA_LOCAL = "web:agenda-local"


class Mensaje(BaseModel):
    session_id: UUID4
    texto: str = Field(default="", max_length=4096)
    imagen_base64: str | None = Field(default=None, max_length=4 * ((MAX_BYTES + 2) // 3))


def foto_jpeg(imagen: str) -> bytes:
    """La herramienta de lectura envía la foto a Gemini como image/jpeg."""
    try:
        datos = base64.b64decode(imagen, validate=True)
        with Image.open(BytesIO(datos), formats=["JPEG", "PNG", "WEBP"]) as foto:
            if len(datos) > MAX_BYTES or foto.width * foto.height > 25_000_000:
                raise HTTPException(413, "La foto supera los 8 MB o los 25 megapíxeles.")
            foto.load()
            if foto.format == "JPEG":
                return datos
            salida = BytesIO()
            ImageOps.exif_transpose(foto).convert("RGB").save(salida, "JPEG", quality=92)
            return salida.getvalue()
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Seleccioná una imagen JPG, PNG o WebP válida.") from exc


def iniciar_chat() -> Conversacion:
    settings = get_settings()
    chequear_al_arrancar(settings, whatsapp=False)
    return Conversacion(settings)


def crear_app(iniciar: Callable[[], Conversacion] = iniciar_chat) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        chat = iniciar()
        try:
            yield {"chat": chat}
        finally:
            chat.cerrar()

    app = FastAPI(lifespan=lifespan, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    # Un solo turno por vez para el agente local compartido.
    turno = Lock()

    @app.post("/api/mensaje")
    def recibir(mensaje: Mensaje, request: Request) -> dict:
        texto = mensaje.texto.strip()
        foto = foto_jpeg(mensaje.imagen_base64) if mensaje.imagen_base64 else None
        if not texto and not foto:
            raise HTTPException(422, "Escribí una consulta o adjuntá una receta.")
        with turno:
            respuestas = request.state.chat.enviar_en_hilo(
                f"web:{mensaje.session_id}", texto, foto, agenda_id=AGENDA_LOCAL
            )
        return {"mensajes": respuestas}

    app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True))
    return app


app = crear_app()
