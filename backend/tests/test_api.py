from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


class FakeCursor:
    def __init__(self, fetchone_results=None, fetchall_results=None):
        self._fetchone = list(fetchone_results or [])
        self._fetchall = list(fetchall_results or [])
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return self._fetchone.pop(0) if self._fetchone else None

    def fetchall(self):
        return self._fetchall.pop(0) if self._fetchall else []


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return self._cursor


def test_sync_status():
    cur = FakeCursor(
        fetchone_results=[{"total": 42, "ultima_sincronizacao": "2026-12-08T17:55:00+00:00"}],
        fetchall_results=[[{"status": "em_transito"}, {"status": "entregue"}]],
    )
    with patch("app.main.get_connection", return_value=FakeConnection(cur)):
        resp = client.get("/api/status")

    assert resp.status_code == 200
    assert resp.json() == {
        "total_entregas": 42,
        "ultima_sincronizacao": "2026-12-08T17:55:00+00:00",
        "statuses": ["em_transito", "entregue"],
    }


def test_list_deliveries_with_filters_and_pagination():
    fake_item = {
        "codigo_rastreio": "RC-001",
        "status": "entregue",
        "destinatario_nome": "Maria Silva",
        "extra_data": {"canal_venda": "marketplace"},
    }
    cur = FakeCursor(
        fetchone_results=[{"total": 25}],
        fetchall_results=[[fake_item]],
    )
    with patch("app.main.get_connection", return_value=FakeConnection(cur)):
        resp = client.get("/api/entregas?pagina=2&por_pagina=10&status=entregue&busca=Maria")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 25
    assert body["total_paginas"] == 3
    assert body["pagina"] == 2
    assert len(body["itens"]) == 1
    assert body["itens"][0]["extra_data"]["canal_venda"] == "marketplace"


def test_delivery_detail_found():
    fake_delivery = {
        "codigo_rastreio": "RC-001",
        "status": "entregue",
        "extra_data": {"canal_venda": "loja_virtual"},
    }
    fake_occurrences = [
        {"tipo": "coletado", "descricao": "Coletado", "local": "SP", "ocorrido_em": "2026-12-07T10:00:00Z"},
        {"tipo": "entregue", "descricao": "Entregue", "local": "RJ", "ocorrido_em": "2026-12-08T14:00:00Z"},
    ]
    cur = FakeCursor(
        fetchone_results=[fake_delivery],
        fetchall_results=[fake_occurrences],
    )
    with patch("app.main.get_connection", return_value=FakeConnection(cur)):
        resp = client.get("/api/entregas/RC-001")

    assert resp.status_code == 200
    body = resp.json()
    assert body["codigo_rastreio"] == "RC-001"
    assert len(body["ocorrencias"]) == 2
    assert body["extra_data"]["canal_venda"] == "loja_virtual"


def test_delivery_detail_not_found():
    cur = FakeCursor(fetchone_results=[None])
    with patch("app.main.get_connection", return_value=FakeConnection(cur)):
        resp = client.get("/api/entregas/INEXISTENTE")

    assert resp.status_code == 404