import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Button } from './components/ui/button'
import { message, post, request, type Meeting, type Show } from './data'

type Answer = { answer: string; sources: string[] }
type Exchange = Answer & { question: string }

export function MeetingChat({ meetings, configured, show }: { meetings: Meeting[]; configured: boolean; show: Show }) {
  const [params, setParams] = useSearchParams()
  const available = meetings.filter(m => !m.planned && m.rows.length)
  const meeting = available.find(m => m.id === params.get('meeting')) || available[0]
  return <>
    <div className="page-head"><div><h1>会议问答</h1><p>选择一场会议，向 AI 询问决策、待办或发言内容。</p></div></div>
    {meeting ? <>
      <label className="field">选择会议
        <select className="filter" value={meeting.id} onChange={e => setParams({meeting:e.target.value})}>
          {available.map(m => <option key={m.id} value={m.id}>{m.title}</option>)}
        </select>
      </label>
      <Conversation key={meeting.id} meeting={meeting} configured={configured} show={show}/>
    </> : <div className="empty">还没有可提问的会议。<Link to="/meetings/new">新建会议</Link></div>}
  </>
}

function Conversation({ meeting, configured, show }: { meeting: Meeting; configured: boolean; show: Show }) {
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
    const history = exchanges.slice(-6).flatMap(turn => [
      {role:'user', text:turn.question}, {role:'assistant', text:turn.answer},
    ])
    try {
      const answer = await request<Answer>('/meetings/' + meeting.id + '/chat', post({question:text, history}))
      setExchanges(previous => [...previous, {question:text, ...answer}])
      setQuestion('')
    } catch (err) { setError(message(err)) }
    finally { setBusy(false) }
  }
  return <section className="panel meeting-chat">
    {!configured ? <p>请先配置后端模型并重启服务。<code>LLM_MODEL</code> 和 <code>OPENAI_API_KEY</code> 的配置方式见 README。</p>
      : <p className="muted">提问会把当前会议的纪要和转写发送给已配置的模型服务。</p>}
    <div aria-live="polite">
      {exchanges.map((turn,i) => <article key={i} className="chat-exchange">
        <strong>{turn.question}</strong>
        <p>{turn.answer}</p>
        {turn.sources.length > 0 && <Button variant="secondary" onClick={() => show({type:'evidence',mid:meeting.id,ids:turn.sources})}>查看原文证据</Button>}
      </article>)}
      {busy && <p role="status">正在查找会议依据…</p>}
    </div>
    <form onSubmit={ask} className="field">
      <label className="field">你的问题
        <textarea rows={3} value={question} onChange={e => setQuestion(e.target.value)} maxLength={2000} disabled={!configured || busy} placeholder="例如：会议确定了什么？哪些待办还没有负责人？"/>
      </label>
      {error && <p role="alert">{error}</p>}
      <Button disabled={!configured || busy || !question.trim()}>发送</Button>
    </form>
  </section>
}
