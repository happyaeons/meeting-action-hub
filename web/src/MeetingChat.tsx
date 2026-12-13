import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { modelLabel } from './ModelSettings'
import { Button } from './components/ui/button'
import { message, post, request, useHealth, type Meeting, type Show } from './data'
import { Requests } from './ModelUsage'

type Answer = { answer: string; sources: string[]; model_usage?: Meeting['model_usage'] }
type Exchange = Answer & { question: string }

export function MeetingChat({
  meetings,
  configured,
  show,
}: {
  meetings: Meeting[]
  configured: boolean
  show: Show
}) {
  const [params, setParams] = useSearchParams()
  const available = meetings.filter((m) => !m.planned && m.rows.length)
  const meeting = available.find((m) => m.id === params.get('meeting')) || available[0]
  return (
    <>
      <div className="page-head">
        <div>
          <h1>会议问答</h1>
          <p>选择一场会议，向 AI 询问决策、待办或发言内容。</p>
        </div>
      </div>
      {meeting ? (
        <>
          <label className="field">
            选择会议
            <select
              className="filter"
              value={meeting.id}
              onChange={(e) => setParams({ meeting: e.target.value })}
            >
              {available.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.title}
                </option>
              ))}
            </select>
          </label>
          <Conversation key={meeting.id} meeting={meeting} configured={configured} show={show} />
        </>
      ) : (
        <div className="empty">
          还没有可提问的会议。<Link to="/meetings/new">新建会议</Link>
        </div>
      )}
    </>
  )
}

function Conversation({
  meeting,
  configured,
  show,
}: {
  meeting: Meeting
  configured: boolean
  show: Show
}) {
  const { data: health } = useHealth()
  const models = health?.models ?? []
  const [choice, setChoice] = useState('')
  const selected = models.includes(choice) ? choice : models[0]
  const [exchanges, setExchanges] = useState<Exchange[]>([])
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function ask(event: FormEvent) {
    event.preventDefault()
    const text = question.trim()
    if (!text || busy || !configured) return
    setBusy(true)
    setError('')
    const history = exchanges.slice(-6).flatMap((turn) => [
      { role: 'user', text: turn.question },
      { role: 'assistant', text: turn.answer },
    ])
    try {
      const answer = await request<Answer>(
        '/meetings/' + meeting.id + '/chat',
        post({ question: text, history, model_id: selected }),
      )
      setExchanges((previous) => [...previous, { question: text, ...answer }])
      setQuestion('')
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="panel meeting-chat">
      {!configured ? (
        <p>
          请先配置后端模型并重启服务。<code>LLM_MODEL</code> 和 <code>OPENAI_API_KEY</code> 的配置方式见
          README。
        </p>
      ) : (
        <p className="muted">
          提问会把本场纪要、转写和最近对话发送给模型服务，可能产生费用。问答用量单独显示，离开页面后不保留。
        </p>
      )}
      <div aria-live="polite">
        {exchanges.map((turn, i) => (
          <article key={i} className="chat-exchange">
            <strong>{turn.question}</strong>
            <p>{turn.answer}</p>
            {turn.model_usage && (
              <>
                <small className="muted">
                  {turn.model_usage.provider} · 请求模型 {turn.model_usage.requested_model}
                </small>
                <Requests calls={turn.model_usage.calls} />
              </>
            )}
            {turn.sources.length > 0 && (
              <Button
                variant="secondary"
                onClick={() => show({ type: 'evidence', mid: meeting.id, ids: turn.sources })}
              >
                查看原文证据
              </Button>
            )}
          </article>
        ))}
        {busy && <p role="status">正在查找会议依据…</p>}
      </div>
      <form onSubmit={ask} className="field">
        {configured && selected && (
          <label className="field">
            问答模型
            <select
              className="filter"
              value={selected}
              onChange={(e) => setChoice(e.target.value)}
              disabled={busy}
            >
              {models.map((model) => (
                <option key={model} value={model}>
                  {modelLabel(health, model)}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="field">
          你的问题
          <textarea
            rows={3}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={2000}
            disabled={!configured || busy}
            placeholder="例如：会议确定了什么？哪些待办还没有负责人？"
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <Button disabled={!configured || busy || !question.trim()}>发送</Button>
      </form>
    </section>
  )
}
