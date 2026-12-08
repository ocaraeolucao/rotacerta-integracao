import json
import logging
import time
from datetime import datetime
import httpx

from app.config import settings
from app.database import get_connection

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("collector")

KNOWN_FIELDS = {
    "codigo_rastreio", "nota_fiscal", "pedido_cliente", "destinatario",
    "origem", "peso_kg", "volumes", "valor_mercadoria", "valor_frete",
    "status", "previsao_entrega", "entregue_em", "criado_em",
    "atualizado_em", "ultima_ocorrencia", "ocorrencias",
}


class RotaCertaClient:
    def __init__(self):
        self.base_url = settings.portal_base_url.rstrip("/")
        self.client = httpx.Client(
            timeout=20.0,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept": "application/json",
                "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
                "Origin": "https://rotacerta.solucoesterceirizadas.com.br",
                "Referer": "https://rotacerta.solucoesterceirizadas.com.br/",
                "X-RC-Client": "portal-web/3.4.1",
            },
        )
        self.access_token: str | None = None

    def login(self):
        logger.info("Autenticando no portal (/auth/sessao) com login='%s'...", settings.portal_login)
        resp = self.client.post(
            f"{self.base_url}/auth/sessao",
            headers={
                "Accept": "application/json",
                "Origin": "https://rotacerta.solucoesterceirizadas.com.br",
                "Referer": "https://rotacerta.solucoesterceirizadas.com.br/",
            },
            json={"login": settings.portal_login, "senha": settings.portal_password},
        )
        if resp.status_code != 200:
            logger.error("Erro no login (%s): %s", resp.status_code, resp.text)
            resp.raise_for_status()
        data = resp.json()
        self.access_token = data["access_token"]
        logger.info("Login realizado com sucesso.")

    def renew_token(self) -> bool:
        logger.info("Renovando token (/auth/renovar)...")
        headers = {"Authorization": f"Bearer {self.access_token}"} if self.access_token else {}
        resp = self.client.post(f"{self.base_url}/auth/renovar", headers=headers)
        if resp.status_code == 200:
            self.access_token = resp.json()["access_token"]
            logger.info("Token renovado com sucesso.")
            return True
        logger.warning("Falha ao renovar token (status %s). Fazendo login novamente.", resp.status_code)
        return False

    def request(self, method: str, path: str, params: dict | None = None) -> dict:
        if not self.access_token:
            self.login()

        url = f"{self.base_url}{path}"
        max_retries = 5

        for attempt in range(1, max_retries + 1):
            time.sleep(settings.request_delay_ms / 1000.0)
            headers = {
                "Authorization": f"Bearer {self.access_token}",
                "Accept": "application/json",
            }
            try:
                resp = self.client.request(method, url, headers=headers, params=params)
            except httpx.RequestError as exc:
                wait = 2 ** attempt
                logger.warning("Erro de rede (%s). Tentando novamente em %ss...", exc, wait)
                time.sleep(wait)
                continue

            if resp.status_code == 200:
                return resp.json()

            if resp.status_code in (401, 403):
                if not self.renew_token():
                    self.login()
                continue

            if resp.status_code == 429:
                retry_after = int(resp.headers.get("Retry-After", 2 ** attempt))
                logger.warning("Rate limit (429). Aguardando %ss...", retry_after)
                time.sleep(retry_after)
                continue

            if resp.status_code >= 500:
                wait = 2 ** attempt
                logger.warning("Erro %s em %s. Tentativa %s/%s em %ss...", resp.status_code, path, attempt, max_retries, wait)
                time.sleep(wait)
                continue

            resp.raise_for_status()

        raise RuntimeError(f"Falha após {max_retries} tentativas em {path}")


def get_existing_timestamps(conn) -> dict[str, datetime]:
    with conn.cursor() as cur:
        cur.execute("SELECT codigo_rastreio, atualizado_em FROM deliveries")
        return {row["codigo_rastreio"]: row["atualizado_em"] for row in cur.fetchall()}


def upsert_delivery(conn, detail: dict):
    dest = detail.get("destinatario") or {}
    orig = detail.get("origem") or {}
    extra = {k: v for k, v in detail.items() if k not in KNOWN_FIELDS}

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO deliveries (
                codigo_rastreio, nota_fiscal, pedido_cliente,
                destinatario_nome, destinatario_cidade, destinatario_uf,
                origem_cidade, origem_uf,
                peso_kg, volumes, valor_mercadoria, valor_frete,
                status, previsao_entrega, entregue_em,
                criado_em, atualizado_em, extra_data, synced_at
            ) VALUES (
                %(codigo_rastreio)s, %(nota_fiscal)s, %(pedido_cliente)s,
                %(dest_nome)s, %(dest_cidade)s, %(dest_uf)s,
                %(orig_cidade)s, %(orig_uf)s,
                %(peso_kg)s, %(volumes)s, %(valor_mercadoria)s, %(valor_frete)s,
                %(status)s, %(previsao_entrega)s, %(entregue_em)s,
                %(criado_em)s, %(atualizado_em)s, %(extra_data)s::jsonb, NOW()
            )
            ON CONFLICT (codigo_rastreio) DO UPDATE SET
                nota_fiscal = EXCLUDED.nota_fiscal,
                pedido_cliente = EXCLUDED.pedido_cliente,
                destinatario_nome = EXCLUDED.destinatario_nome,
                destinatario_cidade = EXCLUDED.destinatario_cidade,
                destinatario_uf = EXCLUDED.destinatario_uf,
                origem_cidade = EXCLUDED.origem_cidade,
                origem_uf = EXCLUDED.origem_uf,
                peso_kg = EXCLUDED.peso_kg,
                volumes = EXCLUDED.volumes,
                valor_mercadoria = EXCLUDED.valor_mercadoria,
                valor_frete = EXCLUDED.valor_frete,
                status = EXCLUDED.status,
                previsao_entrega = EXCLUDED.previsao_entrega,
                entregue_em = EXCLUDED.entregue_em,
                atualizado_em = EXCLUDED.atualizado_em,
                extra_data = EXCLUDED.extra_data,
                synced_at = NOW()
            """,
            {
                "codigo_rastreio": detail["codigo_rastreio"],
                "nota_fiscal": detail.get("nota_fiscal"),
                "pedido_cliente": detail.get("pedido_cliente"),
                "dest_nome": dest.get("nome"),
                "dest_cidade": dest.get("cidade"),
                "dest_uf": dest.get("uf"),
                "orig_cidade": orig.get("cidade"),
                "orig_uf": orig.get("uf"),
                "peso_kg": detail.get("peso_kg"),
                "volumes": detail.get("volumes"),
                "valor_mercadoria": detail.get("valor_mercadoria"),
                "valor_frete": detail.get("valor_frete"),
                "status": detail["status"],
                "previsao_entrega": detail.get("previsao_entrega"),
                "entregue_em": detail.get("entregue_em"),
                "criado_em": detail["criado_em"],
                "atualizado_em": detail["atualizado_em"],
                "extra_data": json.dumps(extra, ensure_ascii=False),
            },
        )

        for oc in detail.get("ocorrencias") or []:
            cur.execute(
                """
                INSERT INTO occurrences (codigo_rastreio, tipo, descricao, local, ocorrido_em)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (codigo_rastreio, tipo, ocorrido_em, descricao) DO NOTHING
                """,
                (
                    detail["codigo_rastreio"],
                    oc["tipo"],
                    oc["descricao"],
                    oc.get("local"),
                    oc["ocorrido_em"],
                ),
            )
    conn.commit()


def sync_once(api: RotaCertaClient, full_sync_done: bool) -> bool:
    with get_connection() as conn:
        existing = get_existing_timestamps(conn)
        page = 1
        updated_count = 0

        while True:
            data = api.request(
                "GET",
                "/v2/entregas",
                params={"ordenar": "-atualizado_em", "pagina": page, "por_pagina": 50},
            )
            itens = data.get("itens") or []
            total_paginas = data.get("total_paginas", 1)
            if not itens:
                break

            stop_incremental = False
            for item in itens:
                code = item["codigo_rastreio"]
                portal_updated = datetime.fromisoformat(item["atualizado_em"])
                db_updated = existing.get(code)

                if db_updated and db_updated >= portal_updated:
                    if full_sync_done:
                        stop_incremental = True
                        break
                    continue

                detail = api.request("GET", f"/v2/entregas/{code}")
                upsert_delivery(conn, detail)
                existing[code] = portal_updated
                updated_count += 1

            logger.info("Página %s/%s processada (%s atualizadas neste ciclo).", page, total_paginas, updated_count)

            if stop_incremental or page >= total_paginas:
                break
            page += 1

        return True


def main():
    api = RotaCertaClient()
    full_sync_done = False

    while True:
        try:
            logger.info("Iniciando ciclo de sincronização (incremental=%s)...", full_sync_done)
            full_sync_done = sync_once(api, full_sync_done)
            logger.info("Ciclo concluído. Aguardando %ss...", settings.sync_interval_seconds)
        except Exception as exc:
            logger.exception("Erro inesperado no ciclo de sincronização: %s", exc)
        time.sleep(settings.sync_interval_seconds)


if __name__ == "__main__":
    main()