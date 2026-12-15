"""La misma evaluación decide qué se ofrece, qué significa el botón y si se puede agendar."""

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from fitosanitarios.dominio.modelos import ResultadoTool
from fitosanitarios.servicios.conversacion import como_resultado
from fitosanitarios.servicios.formato import SEGUIMIENTO_COMPLETO, SEGUIMIENTO_SOLO_INFO

_EVALUACIONES = ("evaluar_viabilidad_legal", "evaluar_riesgo")


def permite_agendar(resultado: ResultadoTool) -> bool:
    datos = resultado.datos or {}
    if "dictamen" in datos:
        return (datos["dictamen"] or {}).get("resultado") == "APTA"
    return (
        resultado.estado == "ok" and bool(datos.get("condiciones"))
        and not datos.get("observaciones") and not resultado.chequeos_no_realizados
    )


def seguimiento(resultado: ResultadoTool | None) -> str:
    if not resultado:
        return ""
    datos = resultado.datos or {}
    dictamen = datos.get("dictamen") or {}
    condiciones = dictamen.get("condiciones") or datos.get("condiciones")
    if not condiciones:
        return ""
    if permite_agendar(resultado):
        return SEGUIMIENTO_COMPLETO
    if dictamen:
        return SEGUIMIENTO_SOLO_INFO if dictamen.get("resultado") == "OBSERVADA" else ""
    # En una consulta suelta con un solo producto la banda ya está en el encabezado.
    varios = len(condiciones.get("productos_por_banda") or {}) > 1
    if varios and (datos.get("observaciones") or resultado.estado == "observado"):
        return SEGUIMIENTO_SOLO_INFO
    return ""


def evaluacion_previa(mensajes: list) -> ResultadoTool | None:
    """Solo el turno inmediatamente anterior a la última entrada puede dejar botones."""
    entrada_actual = False
    for previo in reversed(mensajes):
        if isinstance(previo, HumanMessage):
            if entrada_actual:
                break
            entrada_actual = True
            continue
        if not entrada_actual:
            continue
        if isinstance(previo, AIMessage):
            for llamada in previo.tool_calls:
                if (
                    llamada["name"] == "RespuestaAgente"
                    and llamada["args"].get("tipo") != "dictamen"
                ):
                    return None
        if isinstance(previo, ToolMessage) and previo.name != "RespuestaAgente":
            if previo.name not in _EVALUACIONES:
                return None
            return como_resultado(previo.artifact)
    return None


def se_ofrecieron_bandas(mensajes: list) -> bool:
    return seguimiento(evaluacion_previa(mensajes)) == SEGUIMIENTO_SOLO_INFO


def motivo_bloqueo_agenda(mensajes: list) -> str | None:
    """Pedir las bandas o contestar una fecha no modifica el dictamen de la receta."""
    for m in reversed(mensajes):
        if not isinstance(m, ToolMessage) or m.name not in _EVALUACIONES:
            continue
        resultado = como_resultado(m.artifact)
        if not resultado or not resultado.datos:
            continue
        if permite_agendar(resultado):
            return None
        estado = (resultado.datos.get("dictamen") or {}).get("resultado")
        if estado:
            return (
                f"La receta figura como {estado}. "
                "Revisala y volvé a evaluarla antes de agendar."
            )
        return "Revisá las observaciones y los datos pendientes antes de agendar la aplicación."
    return None
