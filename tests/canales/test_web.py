"""Canal web local sin conexiones a Meta, Gemini ni Postgres."""

import base64
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from PIL import Image

from fitosanitarios.canales.notebook import TEXTO_DE_UNA_FOTO_SOLA, Conversacion
from fitosanitarios.canales.web import AGENDA_LOCAL, crear_app
from tests.orquestador.fake_chat_model import ChatModelFake, mensaje_respuesta_estructurada


@pytest.fixture
def cliente():
    chat = Mock(spec=Conversacion)
    chat.enviar_en_hilo.return_value = ["uno", "dos"]
    with TestClient(crear_app(lambda: chat), base_url="http://localhost") as client:
        yield client, chat
    chat.cerrar.assert_called_once()


def test_interfaz_local(cliente):
    client, _ = cliente
    assert "Adjuntar receta" in client.get("/").text
    assert client.get("/chat.js").status_code == 200
    assert client.get("/.env").status_code == 404
    assert client.get("/", headers={"Host": "externo.example"}).status_code == 400


def test_envia_en_hilo_web_y_devuelve_todos_los_mensajes(cliente):
    client, chat = cliente
    sesion = str(uuid4())
    resp = client.post("/api/mensaje", json={"session_id": sesion, "texto": " hola "})
    assert resp.json() == {"mensajes": ["uno", "dos"]}
    chat.enviar_en_hilo.assert_called_once_with(
        f"web:{sesion}", "hola", None, agenda_id=AGENDA_LOCAL
    )


@pytest.mark.parametrize(
    "datos",
    [
        {"texto": "  "},
        {"imagen_base64": "no es una imagen"},
        {"imagen_base64": "Zm9v"},
        {"texto": "hola", "session_id": "notebook-1234"},
    ],
)
def test_mensaje_invalido_no_llega_al_agente(cliente, datos):
    client, chat = cliente
    resp = client.post("/api/mensaje", json={"session_id": str(uuid4()), **datos})
    assert resp.status_code == 422
    chat.enviar_en_hilo.assert_not_called()


def test_convierte_png_a_jpeg_y_preserva_texto(cliente):
    client, chat = cliente
    archivo = BytesIO()
    Image.new("RGB", (20, 30)).save(archivo, "PNG")
    datos = base64.b64encode(archivo.getvalue()).decode()
    resp = client.post(
        "/api/mensaje",
        json={
            "session_id": str(uuid4()),
            "texto": "mi receta",
            "imagen_base64": datos,
        },
    )
    assert resp.status_code == 200
    _, texto, foto = chat.enviar_en_hilo.call_args.args
    assert texto == "mi receta"
    assert Image.open(BytesIO(foto)).format == "JPEG"


def test_foto_sola_llega_al_agente_con_texto():
    chat = Conversacion(
        modelo=ChatModelFake(), checkpointer=InMemorySaver(), registrar_turnos=False
    )
    ruta = Path(__file__).parents[2] / "data/recetas_ejemplo/02_apta_aerea_banda_ii.jpg"
    foto = base64.b64encode(ruta.read_bytes()).decode()
    with (
        TestClient(crear_app(lambda: chat), base_url="http://localhost") as client,
        patch("fitosanitarios.canales.notebook.crear_agente") as agente,
        patch(
            "fitosanitarios.canales.notebook.ejecutar_turno", return_value=(None, ["ok"])
        ) as turno,
    ):
        datos = {"session_id": str(uuid4()), "imagen_base64": foto}
        assert client.post("/api/mensaje", json=datos).status_code == 200
        assert agente.call_args.kwargs["imagen_base64"] == foto
        assert turno.call_args.args[2] == TEXTO_DE_UNA_FOTO_SOLA


def test_memoria_separada_por_sesion():
    modelo = ChatModelFake(
        respuestas=[mensaje_respuesta_estructurada({"tipo": "ayuda"}) for _ in range(3)]
    )
    chat = Conversacion(modelo=modelo, checkpointer=InMemorySaver(), registrar_turnos=False)
    sesion = str(uuid4())
    with TestClient(crear_app(lambda: chat), base_url="http://localhost") as client:
        for mensaje in [
            {"session_id": sesion, "texto": "primera consulta"},
            {"session_id": sesion, "texto": "¿y ahora?"},
            {"session_id": str(uuid4()), "texto": "hola"},
        ]:
            resp = client.post("/api/mensaje", json=mensaje)
            assert resp.json()["mensajes"][0].startswith("Hola")
    assert any(m.content == "primera consulta" for m in modelo.llamadas[1])
    assert all(m.content != "primera consulta" for m in modelo.llamadas[2])


def test_nuevo_chat_conserva_agenda_sin_conservar_historial(monkeypatch):
    from fitosanitarios.servicios import recursos
    from fitosanitarios.tools.agendar_aplicacion import tool as escritura
    from fitosanitarios.tools.consultar_agenda import tool as lectura
    from tests.orquestador.fake_chat_model import mensaje_llama_tool

    tareas = {}

    def guardar(conn, agenda_id, fecha, hora, datos):
        tareas[agenda_id, fecha] = [
            {**datos, "hora": hora.strftime("%H:%M"), "estado_tarea": "pendiente"}
        ]
        return 1, []

    def consultar(conn, agenda_id, fecha):
        return tareas.get((agenda_id, fecha), [])

    monkeypatch.setattr(recursos, "con_conexion", lambda f: f(None))
    monkeypatch.setattr(escritura, "agendar", guardar)
    monkeypatch.setattr(lectura, "consultar_agenda_logica", consultar)
    modelo = ChatModelFake(
        respuestas=[
            mensaje_llama_tool(
                "agendar_aplicacion",
                {
                    "fecha": "mañana",
                    "hora": "15:00",
                    "cultivo": "Soja",
                    "lote": "3",
                },
            ),
            mensaje_llama_tool("consultar_agenda", {"fecha": "mañana"}),
        ]
    )
    chat = Conversacion(modelo=modelo, checkpointer=InMemorySaver(), registrar_turnos=False)
    with TestClient(crear_app(lambda: chat), base_url="http://localhost") as client:
        for texto in ["agendá el lote 3 para mañana a las 15", "agenda de mañana"]:
            resp = client.post("/api/mensaje", json={"session_id": str(uuid4()), "texto": texto})
            assert resp.status_code == 200
    assert {clave[0] for clave in tareas} == {AGENDA_LOCAL}
    mensaje = resp.json()["mensajes"][0]
    assert "15:00" in mensaje and "lote 3" in mensaje
    assert not any("agendá el lote" in str(m.content) for m in modelo.llamadas[1])


@pytest.mark.parametrize("hilo", ["notebook-abc", "5490000000"])
def test_otros_canales_conservan_su_propia_agenda(hilo):
    from fitosanitarios.servicios.conversacion import agenda_id_de_config

    assert agenda_id_de_config({"configurable": {"thread_id": hilo}}) == hilo
