import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronDown, Copy, Cpu, ArrowRight } from 'lucide-react'
import { toast } from 'sonner'
import { modelLabel } from './ModelSettings'
import { Button } from './components/ui/button'
import { type Meeting, type ModelCall, useHealth, restartNotice } from './data'
import './usage.css'

const number = (n: number | null) => (n == null ? '未返回' : n.toLocaleString('zh-CN'))
function sum(calls: ModelCall[], key: 'input_tokens' | 'output_tokens' | 'total_tokens') {
  const values = calls.map((call) => call[key]).filter((n) => n != null)
  return values.length ? number(values.reduce((a, b) => a + b, 0)) : '未返回'
}

function RequestId({ id }: { id: string | null }) {
  if (!id) return <>未返回</>
  async function copy() {
    try {
      await navigator.clipboard.writeText(id!)
      toast.success('已复制请求 ID')
    } catch {
      toast.error('请选中请求 ID 手动复制')
    }
  }
  return (
    <div className="usage-id">
      <code>{id}</code>
      <button className="tool" aria-label="复制请求 ID" title="复制请求 ID" onClick={copy}>
        <Copy />
      </button>
    </div>
  )
}

export function Requests({ calls }: { calls: ModelCall[] }) {
  return (
    <details className="usage-requests" open={calls.length === 1}>
      <summary>
        <ChevronDown size={16} />
        {calls.length} 次请求 · 请求 ID 与用量明细
      </summary>
      <div className="usage-list">
        {calls.map((call, i) => (
          <div className="usage-row" key={i}>
            <div>
              <b>
                {i + 1}. {call.model || '模型名未返回'}
              </b>
              {(call.status < 200 || call.status >= 300) && (
                <span className="usage-warning"> HTTP {call.status}</span>
              )}
              <div className="usage-id-line">
                请求 ID <RequestId id={call.request_id} />
              </div>
            </div>
            <span>
              输入 {number(call.input_tokens)} · 输出 {number(call.output_tokens)}
            </span>
            <b>
              Token {number(call.total_tokens)}
              {call.elapsed_ms != null && (
                <small className="request-time"> · {number(call.elapsed_ms)} ms</small>
              )}
            </b>
          </div>
        ))}
      </div>
    </details>
  )
}

export function ModelUsage({ meeting, review }: { meeting: Meeting; review: string }) {
  const { data: health } = useHealth()
  const models = health?.models ?? []
  const usage = meeting.model_usage
  const requested = usage?.requested_model
  const calls = usage?.calls ?? []
  const actual = [...new Set(calls.map((c) => c.model).filter(Boolean))]
  const partial = calls.some(
    (c) => c.input_tokens == null || c.output_tokens == null || c.total_tokens == null,
  )
  const [choice, setChoice] = useState(usage?.model_option || requested || '')
  const selected = models.includes(choice) ? choice : models[0]
  const local = meeting.engine !== 'deepagents'
  if (local && !health?.deepagents) return null
  return (
    <section className="panel usage-panel" aria-label="模型调用">
      <div className="usage-overview">
        <div className="usage-model">
          <Cpu size={20} />
          <div>
            {local ? (
              <span>本版使用本地规则，未调用大模型。</span>
            ) : !usage ? (
              <span>这版纪要生成时未记录模型名、Token 和请求 ID，无法追溯。</span>
            ) : (
              <>
                <h2>
                  实际模型 <strong>{actual.join('、') || '未返回'}</strong>
                </h2>
                <small>
                  {usage.provider && usage.provider + ' · '}请求模型 {requested || '未记录'}
                </small>
              </>
            )}
          </div>
        </div>
        {!!calls.length && (
          <div className="usage-tokens">
            <h2>
              {partial ? '已知 Token' : '总 Token'} <strong>{sum(calls, 'total_tokens')}</strong>
            </h2>
            <small>
              输入 {sum(calls, 'input_tokens')} · 输出 {sum(calls, 'output_tokens')}
            </small>
          </div>
        )}
        {selected && (
          <div className="usage-change">
            <label>
              换模型
              <select value={selected} onChange={(e) => setChoice(e.target.value)}>
                {models.map((model) => (
                  <option key={model} value={model}>
                    {modelLabel(health, model)}
                  </option>
                ))}
              </select>
            </label>
            <Button asChild variant="secondary" size="sm">
              <Link to={review} state={{ analysisModel: selected }} title="核对转写后再生成新版">
                重新分析 <ArrowRight />
              </Link>
            </Button>
          </div>
        )}
      </div>
      {health?.deepagents && !health.models && <p className="usage-warning">{restartNotice}</p>}
      {usage && !calls.length && (
        <p className="usage-warning">未记录到 API 响应，无法确认实际模型和用量。</p>
      )}
      {partial && <p className="usage-warning">部分用量未返回，仅汇总已知数值。</p>}
      {!!actual.length && calls.some((c) => !c.model) && (
        <p className="usage-warning">部分请求未返回模型名。</p>
      )}
      {!!calls.length && <Requests calls={calls} />}
    </section>
  )
}
