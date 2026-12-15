"""Datos de la conversación en curso que las tools sacan del `config` o del estado del
turno (no de los argumentos que arma el LLM)."""

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig

from fitosanitarios.dominio.modelos import ResultadoTool
from fitosanitarios.servicios.reglas import texto_plano


def como_resultado(artifact) -> ResultadoTool | None:
    """El artifact de una tool: un `ResultadoTool` en el turno en que corrió, un dict
    cuando vuelve del checkpoint de Postgres."""
    if isinstance(artifact, ResultadoTool):
        return artifact
    if isinstance(artifact, dict):
        try:
            return ResultadoTool.model_validate(artifact)
        except ValueError:
            return None
    return None


def agenda_id_de_config(config: RunnableConfig | None) -> str:
    """Dueño de la agenda y de sus eventos. WhatsApp y notebook usan su propio hilo."""
    datos = (config or {}).get("configurable", {})
    if not datos.get("thread_id"):
        raise ValueError("la tool necesita un thread_id en el config del turno")
    return datos.get("agenda_id") or datos["thread_id"]


def _texto_de(contenido) -> str:
    if isinstance(contenido, str):
        return contenido
    if isinstance(contenido, list):  # un mensaje con foto: partes de texto e imagen
        return " ".join(
            p.get("text", "") if isinstance(p, dict) else str(p) for p in contenido
        )
    return ""


def lo_dicho_en_la_conversacion(mensajes: list) -> str:
    """Lo que dijo el operario y lo que devolvieron las tools (una receta leída trae el
    cultivo), en texto plano. Para verificar que un dato que pasó el LLM salió de algún
    lado: los argumentos que el propio LLM escribió no cuentan."""
    return texto_plano(" ".join(
        _texto_de(m.content) for m in mensajes if isinstance(m, HumanMessage | ToolMessage)
    ))


def se_menciona(valor: str, dicho: str) -> bool:
    """`valor` (o su raíz: "trigos", "soja/sojas") aparece en lo dicho."""
    plano = texto_plano(valor)
    return bool(plano) and (plano in dicho or (len(plano) > 5 and plano[:-1] in dicho))
