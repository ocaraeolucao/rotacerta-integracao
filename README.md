# Integração RotaCerta Logística

Aplicação local desenvolvida para coletar, armazenar e exibir as entregas da empresa a partir do portal da **RotaCerta Logística**, mantendo os dados sincronizados de forma contínua e resiliente a falhas.

## 1. Arquitetura e Decisões Técnicas

A aplicação foi estruturada em quatro serviços independentes orquestrados via **Docker Compose** (fluxo dos dados da coleta até a exibição):

```text
[ Portal RotaCerta ] ──► [ Collector (Python) ] ──► [ PostgreSQL ] ──► [ API FastAPI ] ──► [ Frontend React/TS ]
```

* **Banco de Dados (`PostgreSQL 16`):** Escolhido pela confiabilidade em operações de `UPSERT` (`ON CONFLICT`), suporte a índices para paginação/busca e tipo `JSONB`.
  * A tabela `deliveries` usa `codigo_rastreio` como chave primária (`PRIMARY KEY`), garantindo que cada entrega exista uma única vez.
  * A tabela `occurrences` possui uma restrição `UNIQUE (codigo_rastreio, tipo, ocorrido_em, descricao)` para impedir duplicação do histórico.
  * A coluna `extra_data (JSONB)` armazena qualquer campo adicional que o portal passe a retornar no futuro (como `canal_venda`), evitando que mudanças de schema quebrem a aplicação.
* **Coletor (`Python + httpx`):** Roda em um container separado da API web. Essa separação garante que instabilidades, lentidão ou quedas do portal externo nunca afetem a disponibilidade da interface local.
* **Backend (`Python + FastAPI`):** Expõe os endpoints REST (`/api/entregas`, `/api/entregas/{codigo_rastreio}` e `/api/status`) consultando diretamente o PostgreSQL, com suporte a paginação, filtro por status e busca por código de rastreio, nota fiscal ou destinatário.
* **Frontend (`React + TypeScript + Vite`):** Interface leve e responsiva com tabela paginada, filtro de status, campo de busca, modal de detalhes com linha do tempo cronológica de ocorrências e atualização automática a cada 30 segundos.

## 2. Como o Funcionamento do Portal foi Descoberto

Como o portal não possui API pública nem documentação, o mapeamento foi feito utilizando o **DevTools do navegador (aba Network / Fetch/XHR)** durante a navegação normal (login, painel, listagem, paginação e detalhe de entregas):

1. **Autenticação e Sessão:**
   * O login ocorre via `POST /api/_/auth/sessao` com payload `{"login": "...", "senha": "..."}`.
   * A resposta retorna um JWT (`access_token`) com validade curta (~3 minutos) e define um cookie HTTP de atualização chamado `rc_rt`.
   * Ao expirar (status `401`), o portal chama `POST /api/_/auth/renovar` enviando o cookie `rc_rt` para obter um novo `access_token`.
2. **Validação de Cliente:**
   * Requisições feitas sem os cabeçalhos esperados retornavam `400 Bad Request` (`cliente_nao_suportado`). Inspecionando os *Request Headers* do login, foi identificado o cabeçalho customizado obrigatório `X-RC-Client: portal-web/3.4.1`, além de `User-Agent`, `Origin` e `Referer`.
3. **Endpoints de Dados:**
   * **Listagem:** `GET /api/_/v2/entregas?ordenar=-atualizado_em&pagina=1&por_pagina=50` retorna a lista paginada ordenada pela última atualização, porém trazendo apenas a `ultima_ocorrencia`.
   * **Detalhe e Histórico:** `GET /api/_/v2/entregas/{codigo_rastreio}` retorna os dados completos da entrega junto com o array completo de `ocorrencias`.
4. **Comportamento Real:**
   * Durante a inspeção, foram observados retornos `500` intermitentes nas requisições de entregas, confirmando a necessidade de tratamento de falhas e retentativas automáticas.

## 3. Resiliência, Sessão, Rate Limit e Sincronização

* **Gestão de Sessão:** O `httpx.Client` mantém o cookie `rc_rt` em memória. Sempre que uma requisição recebe `401` ou `403`, o coletor tenta renovar o token via `/auth/renovar`; caso a renovação falhe, refaz o login completo em `/auth/sessao` e repete a chamada.
* **Carga Inicial vs. Atualização Incremental:**
  * Na primeira execução (base vazia), o coletor percorre todas as páginas de `/v2/entregas`, incluindo entregas já finalizadas (`entregue`, `devolvida`, `cancelada`), buscando o detalhe completo de cada uma.
  * Nos ciclos seguintes (a cada 30 segundos), utiliza `ordenar=-atualizado_em`. Ao comparar o `atualizado_em` retornado pelo portal com o valor salvo no PostgreSQL, o coletor interrompe a paginação assim que encontra registros já atualizados — evitando baixar toda a base novamente.
* **Evitando Duplicidade:** Todas as gravações utilizam `INSERT ... ON CONFLICT DO UPDATE` (para entregas) e `INSERT ... ON CONFLICT DO NOTHING` (para ocorrências), tornando o processo idempotente.
* **Limite de Requisições (Rate Limit) e Falhas:**
  * Há um intervalo configurável entre chamadas (`REQUEST_DELAY_MS=350`) e processamento sequencial para não sobrecarregar o portal.
  * Em caso de `429 Too Many Requests`, o coletor respeita o cabeçalho `Retry-After` (ou aplica espera exponencial).
  * Em caso de erros `5xx` ou falhas de rede/timeout, aplica *retry* com *backoff* exponencial (`2s, 4s, 8s...`).
  * O loop principal envolve cada ciclo em tratamento de exceções para que o serviço nunca seja encerrado e retome a sincronização sozinho assim que o portal voltar ao normal.

## 4. Como Executar do Zero

### Pré-requisitos

* Docker e Docker Compose instalados.

### Passo a passo

1. Clone o repositório e entre na pasta do projeto:

   ```bash
   git clone <url-do-repositorio>
   cd rotacerta-integracao
   ```

2. Crie o arquivo `.env` a partir do exemplo e preencha suas credenciais do portal:

   ```bash
   cp .env.example .env
   ```

   Edite `PORTAL_LOGIN` e `PORTAL_PASSWORD` no `.env`.

3. Suba toda a aplicação:

   ```bash
   docker compose up --build
   ```

4. Acesse os serviços:
   * **Interface Web:** <http://localhost:5173>
   * **API / Documentação Swagger:** <http://localhost:8000/docs>

### Comandos úteis

* **Executar a suíte de testes automatizados:**
  ```bash
  docker compose exec backend python -m pytest -v
  ```

* **Reiniciar os serviços mantendo os dados do banco:**
  ```bash
  docker compose down
  docker compose up --build
  ```
  *(Se não alterou código nem `Dockerfile`, basta rodar `docker compose restart`.)*

* **Reiniciar do zero com a base vazia (apaga o volume do PostgreSQL):**
  ```bash
  docker compose down -v
  docker compose up --build
  ```

* **Acompanhar os logs do coletor em tempo real:**
  ```bash
  docker compose logs -f collector
  ```

## 5. Testes Automatizados

O projeto conta com testes automatizados em `pytest` utilizando *mocks* (sem depender da disponibilidade do portal externo nem alterar o banco local):

- **Endpoints do FastAPI (`backend/tests/test_api.py`):** Valida `/api/status`, `/api/entregas` (paginação e filtros) e `/api/entregas/{codigo_rastreio}` (`200` com ocorrências e `404`).
- **Coletor (`backend/tests/test_collector.py`):** Valida renovação automática de token em `401`, *fallback* para login em `403`, respeito ao `Retry-After` em `429`, *backoff* exponencial em `500`/`503`, exceção após esgotar tentativas, captura de campos novos em `extra_data`, persistência de ocorrências e parada antecipada no modo incremental.

## 6. O que Ficou de Fora e Melhorias Futuras

Com mais tempo, os próximos passos seriam:

* **Migrações versionadas:** Substituir o `init.sql` por **Alembic** para gerenciar evoluções do schema em produção.
* **Observabilidade:** Adicionar métricas estruturadas (ex.: tempo por ciclo, taxa de erros do portal, entregas atualizadas por minuto) e um endpoint `/health` para monitoramento dos containers.
* **Painel de indicadores:** Exibir métricas calculadas localmente a partir da base (taxa de pontualidade, volume por status e por UF).