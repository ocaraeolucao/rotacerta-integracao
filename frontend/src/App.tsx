import { useEffect, useState, useCallback } from 'react'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

interface Occurrence {
  tipo: string
  descricao: string
  local: string | null
  ocorrido_em: string
}

interface Delivery {
  codigo_rastreio: string
  nota_fiscal: string | null
  pedido_cliente: string | null
  destinatario_nome: string | null
  destinatario_cidade: string | null
  destinatario_uf: string | null
  origem_cidade: string | null
  origem_uf: string | null
  peso_kg: number | null
  volumes: number | null
  valor_mercadoria: number | null
  valor_frete: number | null
  status: string
  previsao_entrega: string | null
  entregue_em: string | null
  criado_em: string
  atualizado_em: string
  extra_data?: Record<string, unknown> | null
  ocorrencias?: Occurrence[]
}

const STATUS_LABELS: Record<string, string> = {
  aguardando_coleta: 'Aguardando coleta',
  coletado: 'Coletado',
  em_transito: 'Em trânsito',
  em_transferencia: 'Em transferência',
  em_rota_entrega: 'Em rota de entrega',
  entregue: 'Entregue',
  devolvida: 'Devolvida',
  cancelada: 'Cancelada',
}

function formatStatus(status: string) {
  return STATUS_LABELS[status] || status.replace(/_/g, ' ')
}

function formatDateTime(iso: string | null) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('pt-BR')
}

function formatDate(iso: string | null) {
  if (!iso) return '—'
  const [y, m, d] = iso.split('T')[0].split('-')
  return `${d}/${m}/${y}`
}

function formatMoney(val: number | null) {
  if (val === null || val === undefined) return '—'
  return Number(val).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
}

function formatExtraKey(key: string) {
  const formatted = key.replace(/_/g, ' ')
  return formatted.charAt(0).toUpperCase() + formatted.slice(1)
}

function formatExtraValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

export default function App() {
  const [deliveries, setDeliveries] = useState<Delivery[]>([])
  const [statuses, setStatuses] = useState<string[]>([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [lastSync, setLastSync] = useState<string | null>(null)

  const [page, setPage] = useState(1)
  const [statusFilter, setStatusFilter] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  const [loading, setLoading] = useState(false)
  const [selected, setSelected] = useState<Delivery | null>(null)
  const [loadingDetail, setLoadingDetail] = useState(false)

  const fetchStatus = useCallback(async () => {
    const res = await fetch(`${API_URL}/api/status`)
    if (res.ok) {
      const data = await res.json()
      setStatuses(data.statuses || [])
      setLastSync(data.ultima_sincronizacao)
    }
  }, [])

  const fetchDeliveries = useCallback(async () => {
    setLoading(true)
    try {
      const params = new URLSearchParams({
        pagina: String(page),
        por_pagina: '20',
      })
      if (statusFilter) params.set('status', statusFilter)
      if (searchQuery) params.set('busca', searchQuery)

      const res = await fetch(`${API_URL}/api/entregas?${params}`)
      if (res.ok) {
        const data = await res.json()
        setDeliveries(data.itens)
        setTotal(data.total)
        setTotalPages(data.total_paginas)
      }
    } finally {
      setLoading(false)
    }
  }, [page, statusFilter, searchQuery])

  useEffect(() => {
    fetchStatus()
    fetchDeliveries()
  }, [fetchStatus, fetchDeliveries])

  useEffect(() => {
    const timer = setInterval(() => {
      fetchStatus()
      fetchDeliveries()
    }, 30000)
    return () => clearInterval(timer)
  }, [fetchStatus, fetchDeliveries])

  async function openDetail(code: string) {
    setLoadingDetail(true)
    try {
      const res = await fetch(`${API_URL}/api/entregas/${code}`)
      if (res.ok) {
        setSelected(await res.json())
      }
    } finally {
      setLoadingDetail(false)
    }
  }

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault()
    setPage(1)
    setSearchQuery(searchInput)
  }

  return (
    <div className="container">
      <header className="header">
        <div>
          <h1>RotaCerta — Entregas</h1>
          <p className="subtitle">
            {total} entregas encontradas · Última sincronização: {formatDateTime(lastSync)}
          </p>
        </div>
        <button className="btn" onClick={() => { fetchStatus(); fetchDeliveries() }}>
          Atualizar
        </button>
      </header>

      <section className="filters">
        <form onSubmit={handleSearchSubmit} className="search-form">
          <input
            type="text"
            placeholder="Buscar por código, nota fiscal ou destinatário..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
          <button type="submit" className="btn">Buscar</button>
          {searchQuery && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => { setSearchInput(''); setSearchQuery(''); setPage(1) }}
            >
              Limpar
            </button>
          )}
        </form>

        <select
          value={statusFilter}
          onChange={(e) => { setStatusFilter(e.target.value); setPage(1) }}
        >
          <option value="">Todos os status</option>
          {statuses.map((s) => (
            <option key={s} value={s}>{formatStatus(s)}</option>
          ))}
        </select>
      </section>

      <div className="table-wrapper">
        <table>
          <thead>
            <tr>
              <th>Código</th>
              <th>NF / Pedido</th>
              <th>Destinatário</th>
              <th>Destino</th>
              <th>Status</th>
              <th>Previsão</th>
              <th>Atualizado em</th>
            </tr>
          </thead>
          <tbody>
            {loading && deliveries.length === 0 ? (
              <tr><td colSpan={7} className="center">Carregando...</td></tr>
            ) : deliveries.length === 0 ? (
              <tr><td colSpan={7} className="center">Nenhuma entrega encontrada.</td></tr>
            ) : (
              deliveries.map((d) => (
                <tr key={d.codigo_rastreio} onClick={() => openDetail(d.codigo_rastreio)} className="clickable">
                  <td className="mono">{d.codigo_rastreio}</td>
                  <td>{d.nota_fiscal || '—'} / {d.pedido_cliente || '—'}</td>
                  <td>{d.destinatario_nome || '—'}</td>
                  <td>{d.destinatario_cidade}/{d.destinatario_uf}</td>
                  <td><span className={`badge badge-${d.status}`}>{formatStatus(d.status)}</span></td>
                  <td>{formatDate(d.previsao_entrega)}</td>
                  <td>{formatDateTime(d.atualizado_em)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <footer className="pagination">
        <button className="btn btn-secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
          Anterior
        </button>
        <span>Página {page} de {totalPages}</span>
        <button className="btn btn-secondary" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
          Próxima
        </button>
      </footer>

      {(selected || loadingDetail) && (
        <div className="modal-backdrop" onClick={() => setSelected(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            {loadingDetail && !selected ? (
              <p>Carregando detalhes...</p>
            ) : selected && (
              <>
                <div className="modal-header">
                  <h2>Entrega <span className="mono">{selected.codigo_rastreio}</span></h2>
                  <button className="btn btn-secondary" onClick={() => setSelected(null)}>Fechar</button>
                </div>

                <div className="detail-grid">
                  <div><strong>Status:</strong> <span className={`badge badge-${selected.status}`}>{formatStatus(selected.status)}</span></div>
                  <div><strong>Nota Fiscal:</strong> {selected.nota_fiscal || '—'}</div>
                  <div><strong>Pedido:</strong> {selected.pedido_cliente || '—'}</div>
                  <div><strong>Destinatário:</strong> {selected.destinatario_nome} ({selected.destinatario_cidade}/{selected.destinatario_uf})</div>
                  <div><strong>Origem:</strong> {selected.origem_cidade}/{selected.origem_uf}</div>
                  <div><strong>Carga:</strong> {selected.peso_kg ?? '—'} kg · {selected.volumes ?? '—'} vol.</div>
                  <div><strong>Valor Mercadoria:</strong> {formatMoney(selected.valor_mercadoria)}</div>
                  <div><strong>Valor Frete:</strong> {formatMoney(selected.valor_frete)}</div>
                  <div><strong>Previsão de Entrega:</strong> {formatDate(selected.previsao_entrega)}</div>
                  <div><strong>Entregue em:</strong> {formatDateTime(selected.entregue_em)}</div>
                  <div><strong>Criado em:</strong> {formatDateTime(selected.criado_em)}</div>
                  <div><strong>Atualizado em:</strong> {formatDateTime(selected.atualizado_em)}</div>
                </div>
                {selected.extra_data && Object.keys(selected.extra_data).length > 0 && (
                <>
                    <h3>Informações Adicionais</h3>
                    <div className="detail-grid">
                    {Object.entries(selected.extra_data).map(([key, value]) => (
                        <div key={key}>
                        <strong>{formatExtraKey(key)}:</strong> {formatExtraValue(value)}
                        </div>
                    ))}
                    </div>
                </>
                )}
                <h3>Histórico de Ocorrências</h3>
                <ul className="timeline">
                  {(selected.ocorrencias || []).map((oc, idx) => (
                    <li key={idx}>
                      <div className="timeline-date">{formatDateTime(oc.ocorrido_em)}</div>
                      <div><strong>{oc.descricao}</strong> ({oc.tipo})</div>
                      {oc.local && <div className="timeline-local">{oc.local}</div>}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
