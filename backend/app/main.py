from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from app.database import get_connection

app = FastAPI(title="RotaCerta Local API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/status")
def get_sync_status():
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS total, MAX(synced_at) AS ultima_sincronizacao FROM deliveries")
        summary = cur.fetchone()
        cur.execute("SELECT DISTINCT status FROM deliveries ORDER BY status")
        statuses = [row["status"] for row in cur.fetchall()]
    return {
        "total_entregas": summary["total"],
        "ultima_sincronizacao": summary["ultima_sincronizacao"],
        "statuses": statuses,
    }


@app.get("/api/entregas")
def list_deliveries(
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(20, ge=1, le=100),
    status: str | None = None,
    busca: str | None = None,
):
    conditions = []
    params: list = []

    if status:
        conditions.append("status = %s")
        params.append(status)

    if busca and busca.strip():
        termo = f"%{busca.strip()}%"
        conditions.append(
            "(codigo_rastreio ILIKE %s OR nota_fiscal ILIKE %s OR destinatario_nome ILIKE %s)"
        )
        params.extend([termo, termo, termo])

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    offset = (pagina - 1) * por_pagina

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS total FROM deliveries {where_clause}", params)
        total = cur.fetchone()["total"]

        cur.execute(
            f"""
            SELECT
                codigo_rastreio, nota_fiscal, pedido_cliente,
                destinatario_nome, destinatario_cidade, destinatario_uf,
                origem_cidade, origem_uf,
                peso_kg, volumes, valor_mercadoria, valor_frete,
                status, previsao_entrega, entregue_em,
                criado_em, atualizado_em, extra_data
            FROM deliveries
            {where_clause}
            ORDER BY atualizado_em DESC
            LIMIT %s OFFSET %s
            """,
            [*params, por_pagina, offset],
        )
        itens = cur.fetchall()

    total_paginas = max(1, (total + por_pagina - 1) // por_pagina)
    return {
        "itens": itens,
        "pagina": pagina,
        "por_pagina": por_pagina,
        "total": total,
        "total_paginas": total_paginas,
    }


@app.get("/api/entregas/{codigo_rastreio}")
def get_delivery_detail(codigo_rastreio: str):
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM deliveries WHERE codigo_rastreio = %s", (codigo_rastreio,))
        delivery = cur.fetchone()
        if not delivery:
            raise HTTPException(status_code=404, detail="Entrega não encontrada")

        cur.execute(
            """
            SELECT tipo, descricao, local, ocorrido_em
            FROM occurrences
            WHERE codigo_rastreio = %s
            ORDER BY ocorrido_em ASC
            """,
            (codigo_rastreio,),
        )
        delivery["ocorrencias"] = cur.fetchall()

    return delivery