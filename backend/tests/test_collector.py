import json
from datetime import datetime
from unittest.mock import MagicMock, patch
import httpx
import pytest

from app.collector import RotaCertaClient, sync_once, upsert_delivery


def make_response(status_code: int, payload: dict | None = None, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=payload if payload is not None else {},
        headers=headers or {},
        request=httpx.Request("GET", "https://rotacerta.test/api"),
    )


class FakeCursor:
    def __init__(self):
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))


class FakeConnection:
    def __init__(self):
        self.cur = FakeCursor()
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return self.cur

    def commit(self):
        self.committed = True


def test_request_renews_token_on_401():
    api = RotaCertaClient()
    api.access_token = "token-expirado"

    with (
        patch("app.collector.time.sleep"),
        patch.object(
            api.client,
            "request",
            side_effect=[
                make_response(401),
                make_response(200, {"itens": []}),
            ],
        ) as mock_req,
        patch.object(
            api.client,
            "post",
            return_value=make_response(200, {"access_token": "token-novo"}),
        ) as mock_post,
    ):
        result = api.request("GET", "/v2/entregas")

    assert result == {"itens": []}
    assert api.access_token == "token-novo"
    assert mock_req.call_count == 2
    assert mock_post.call_count == 1


def test_request_falls_back_to_login_when_renew_fails():
    api = RotaCertaClient()
    api.access_token = "token-expirado"

    with (
        patch("app.collector.time.sleep"),
        patch.object(
            api.client,
            "request",
            side_effect=[
                make_response(403),
                make_response(200, {"ok": True}),
            ],
        ),
        patch.object(api, "renew_token", return_value=False) as mock_renew,
        patch.object(api, "login") as mock_login,
    ):
        result = api.request("GET", "/v2/entregas")

    assert result == {"ok": True}
    mock_renew.assert_called_once()
    mock_login.assert_called_once()


def test_request_retries_on_429_respecting_retry_after():
    api = RotaCertaClient()
    api.access_token = "token-valido"

    with (
        patch("app.collector.time.sleep") as mock_sleep,
        patch.object(
            api.client,
            "request",
            side_effect=[
                make_response(429, headers={"Retry-After": "7"}),
                make_response(200, {"itens": ["ok"]}),
            ],
        ),
    ):
        result = api.request("GET", "/v2/entregas")

    sleep_args = [call.args[0] for call in mock_sleep.call_args_list]
    assert result == {"itens": ["ok"]}
    assert 7 in sleep_args


def test_request_retries_on_500_with_exponential_backoff():
    api = RotaCertaClient()
    api.access_token = "token-valido"

    with (
        patch("app.collector.time.sleep") as mock_sleep,
        patch.object(
            api.client,
            "request",
            side_effect=[
                make_response(500),
                make_response(503),
                make_response(200, {"status": "recuperado"}),
            ],
        ),
    ):
        result = api.request("GET", "/v2/entregas")

    sleep_args = [call.args[0] for call in mock_sleep.call_args_list]
    assert result == {"status": "recuperado"}
    assert 2 in sleep_args
    assert 4 in sleep_args


def test_request_raises_after_max_retries():
    api = RotaCertaClient()
    api.access_token = "token-valido"

    with (
        patch("app.collector.time.sleep"),
        patch.object(api.client, "request", return_value=make_response(500)),
    ):
        with pytest.raises(RuntimeError, match="Falha após 5 tentativas"):
            api.request("GET", "/v2/entregas")


def test_upsert_delivery_captures_extra_fields_and_occurrences():
    conn = FakeConnection()
    detail = {
        "codigo_rastreio": "RC-999",
        "nota_fiscal": "NF-123",
        "destinatario": {"nome": "João", "cidade": "São Paulo", "uf": "SP"},
        "origem": {"cidade": "Campinas", "uf": "SP"},
        "status": "em_transito",
        "criado_em": "2026-12-07T10:00:00+00:00",
        "atualizado_em": "2026-12-08T12:00:00+00:00",
        "canal_venda": "marketplace",
        "prioridade_futura": "alta",
        "ocorrencias": [
            {
                "tipo": "coletado",
                "descricao": "Coletado no CD",
                "local": "Campinas - SP",
                "ocorrido_em": "2026-12-07T11:00:00+00:00",
            },
            {
                "tipo": "transito",
                "descricao": "Em transferência",
                "local": "Jundiaí - SP",
                "ocorrido_em": "2026-12-08T08:00:00+00:00",
            },
        ],
    }

    upsert_delivery(conn, detail)

    assert conn.committed is True
    assert len(conn.cur.executed) == 3  # 1 delivery + 2 occurrences
    delivery_params = conn.cur.executed[0][1]
    extra_saved = json.loads(delivery_params["extra_data"])
    assert extra_saved == {"canal_venda": "marketplace", "prioridade_futura": "alta"}


def test_sync_once_stops_early_in_incremental_mode():
    api = MagicMock()
    api.request.side_effect = [
        {
            "total_paginas": 3,
            "itens": [
                {"codigo_rastreio": "RC-NEW", "atualizado_em": "2026-12-08T15:00:00+00:00"},
                {"codigo_rastreio": "RC-OLD", "atualizado_em": "2026-12-08T10:00:00+00:00"},
            ],
        },
        {
            "codigo_rastreio": "RC-NEW",
            "status": "entregue",
            "criado_em": "2026-12-07T08:00:00+00:00",
            "atualizado_em": "2026-12-08T15:00:00+00:00",
        },
    ]

    existing = {
        "RC-OLD": datetime.fromisoformat("2026-12-08T10:00:00+00:00"),
    }

    with (
        patch("app.collector.get_connection", return_value=FakeConnection()),
        patch("app.collector.get_existing_timestamps", return_value=existing),
        patch("app.collector.upsert_delivery") as mock_upsert,
    ):
        done = sync_once(api, full_sync_done=True)

    assert done is True
    assert api.request.call_count == 2  # página 1 + detalhe apenas de RC-NEW (não pediu página 2)
    mock_upsert.assert_called_once()