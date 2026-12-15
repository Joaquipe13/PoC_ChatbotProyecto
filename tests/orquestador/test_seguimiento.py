"""Botones después de evaluar una receta o consultar el riesgo, con memoria entre turnos."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from fitosanitarios.canales.notebook import Conversacion
from fitosanitarios.dominio.modelos import ResultadoTool
from fitosanitarios.servicios import recursos
from tests.orquestador.fake_chat_model import (
    ChatModelFake,
    mensaje_llama_tool,
    mensaje_respuesta_estructurada,
)

_CONDICIONES = {
    "localidad": "Sastre", "tipo_aplicacion": "terrestre", "banda": "III",
    "banda_color": "azul", "productos_por_banda": {"Producto A": "III"},
}


def _evaluar():
    return mensaje_llama_tool("evaluar_viabilidad_legal", {
        "localidad": "Sastre", "tipo_aplicacion": "terrestre", "cultivo": "soja",
        "productos": [{"nombre": "Producto A", "dosis_valor": 150, "dosis_unidad": "g/ha"}],
    })


def _dictamen(estado):
    return ResultadoTool(
        estado="ok" if estado == "APTA" else "observado",
        datos={"dictamen": {
            "resultado": estado, "condiciones": _CONDICIONES,
            "observaciones": (
                [{"descripcion": "Dosis por encima del rango"}] if estado == "OBSERVADA" else []
            ),
        }},
    )


def _chat(monkeypatch, respuestas, evaluaciones):
    modelo = ChatModelFake(respuestas=respuestas)
    monkeypatch.setattr(recursos, "con_conexion_y_modelo", lambda f: evaluaciones.pop(0))
    monkeypatch.setattr(recursos, "con_conexion", lambda f: pytest.fail("Se abrió la agenda"))
    chat = Conversacion(modelo=modelo, checkpointer=InMemorySaver(), registrar_turnos=False)
    return chat, modelo


@pytest.mark.parametrize("texto", ["Sí", "si", "¡SÍ!", "Sí, por favor", "No"])
def test_boton_de_receta_observada_no_pasa_por_el_modelo(monkeypatch, texto):
    chat, modelo = _chat(monkeypatch, [_evaluar()], [_dictamen("OBSERVADA")])
    assert chat.enviar("Confirmar")[0].endswith("[Sí] [No]")
    respuesta = chat.enviar(texto)[0]
    assert len(modelo.llamadas) == 1
    assert "agend" not in respuesta.lower()
    if texto == "No":
        assert "Dale" in respuesta
    else:
        assert "Producto A: III (azul)" in respuesta
        assert "Sastre" in respuesta
        assert "[Sí]" not in respuesta


@pytest.mark.parametrize("estado", ["OBSERVADA", "NO_EVALUABLE"])
def test_un_pedido_de_agenda_no_puede_saltar_el_dictamen(monkeypatch, estado):
    chat, _ = _chat(monkeypatch, [
        _evaluar(), mensaje_llama_tool("agendar_aplicacion", {"fecha": "martes", "hora": "8"}),
        _evaluar(), mensaje_llama_tool("agendar_aplicacion", {}),
    ], [_dictamen(estado), _dictamen("APTA")])
    chat.enviar("Confirmar")
    if estado == "OBSERVADA":
        chat.enviar("Sí")
    bloqueo = chat.enviar("Agendala el martes a las 8")[0]
    assert estado in bloqueo and "fecha" not in bloqueo
    assert "[Agendar]" in chat.enviar("Evaluar la receta corregida")[0]
    monkeypatch.setattr(recursos, "con_conexion", lambda f: f(None))
    assert "¿Para qué fecha" in chat.enviar("Agendar")[0]


def test_riesgo_con_varios_productos_y_dosis_observada(monkeypatch):
    riesgo = ResultadoTool(estado="observado", datos={
        "condiciones": {**_CONDICIONES, "productos_por_banda": {"A": "III", "B": "IV"}},
        "observaciones": ["Dosis por encima del rango"],
    })
    chat, modelo = _chat(monkeypatch, [
        mensaje_llama_tool("evaluar_riesgo", {
            "tipo_aplicacion": "terrestre", "productos": ["A", "B"], "cultivo": "soja",
            "dosis_valor": 150, "dosis_unidad": "g/ha",
        }),
        mensaje_respuesta_estructurada({"tipo": "dictamen"}),
        mensaje_respuesta_estructurada({"tipo": "ayuda"}),
    ], [riesgo])
    assert "[Sí] [No]" in chat.enviar("Evaluar el riesgo")[0]
    bandas = chat.enviar("Sí")[0]
    assert "A: III (azul)" in bandas and "B: IV (verde)" in bandas
    assert "agend" not in bandas.lower()
    assert len(modelo.llamadas) == 2
    # La oferta del turno anterior ya se consumió.
    chat.enviar("Sí")
    assert len(modelo.llamadas) == 3
