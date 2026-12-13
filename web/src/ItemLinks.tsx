import { Link } from 'react-router-dom'
import { type Decision, type Meeting, type Task, status, states } from './data'
import './follow-links.css'

type Entry = Task | Decision

export function changedDeadline(t: Task) {
  return '原话改期 · ' + t.corrected_from + ' → ' + t.raw + (t.due_manual ? '（当前日期已人工指定）' : '')
}
export function needsAction(m: Meeting, d: Decision) {
  return d.status === 'decided' && d.action_id !== 'none' && !m.actions.some((t) => t.id === d.action_id)
}
export function followup(m: Meeting, d: Decision) {
  if (d.action_id === 'none') return '已核对 · 无需后续行动'
  const task = m.actions.find((t) => t.id === d.action_id)
  if (!task) return d.action_id ? '关联待办已移出，需重新核对' : '待确认行动安排'
  return [status[task.status], task.title, task.owner || '待认领', task.due || '期限待定'].join(' · ')
}
function similar(a: Entry, b: Entry) {
  if ('owner' in a && 'owner' in b && (!a.owner || a.owner !== b.owner)) return false
  const terms = (s: string) => new Set(Array.from(s.replace(/\s+/g, '').matchAll(/(?=(..))/g), (m) => m[1]))
  const x = terms(a.title),
    y = terms(b.title)
  return x.size >= 2 && ([...x].filter((t) => y.has(t)).length * 2) / (x.size + y.size) >= 0.7
}
function canLink(a: Meeting, b: Meeting) {
  return (
    a.family !== b.family &&
    a.sample === b.sample &&
    (a.project && b.project ? a.project === b.project : a.previous === b.family)
  )
}

export function ItemLinks({
  item,
  m,
  ms,
  related,
  setRelated,
  action,
  setAction,
  decided,
}: {
  item: Entry
  m: Meeting
  ms: Meeting[]
  related: string
  setRelated: (id: string) => void
  action: string
  setAction: (id: string) => void
  decided: boolean
}) {
  const isTask = 'owner' in item
  const list = ms.flatMap((meeting) => {
    const entries: Entry[] = isTask ? meeting.actions : meeting.decisions
    return entries.map((entry) => ({ meeting, entry }))
  })
  const index = new Map(list.map((e) => [e.entry.id, e]))
  const neighbors = new Map<string, Set<string>>()
  function connect(from: string, to: string) {
    if (!neighbors.has(from)) neighbors.set(from, new Set())
    neighbors.get(from)!.add(to)
  }
  for (const { meeting, entry } of list) {
    const prior = entry.related_id && index.get(entry.related_id)
    if (prior && canLink(meeting, prior.meeting)) {
      connect(entry.id, prior.entry.id)
      connect(prior.entry.id, entry.id)
    }
  }
  const chain = new Set([item.id])
  for (const id of chain) for (const next of neighbors.get(id) || []) chain.add(next)
  const timeline = list
    .filter(({ entry }) => chain.has(entry.id))
    .sort((a, b) =>
      (a.meeting.date || a.meeting.created).localeCompare(b.meeting.date || b.meeting.created),
    )
  const candidates = list
    .filter(({ meeting }) => canLink(m, meeting))
    .map((x) => ({ ...x, hint: similar(item, x.entry) }))
    .sort((a, b) => Number(b.hint) - Number(a.hint) || b.meeting.date.localeCompare(a.meeting.date))
  const suggested = candidates.filter((c) => c.hint).length
  return (
    <>
      {decided && (
        <label className="field">
          行动安排
          <select value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">待确认行动安排</option>
            <option value="none">已核对，无需后续行动</option>
            {action && action !== 'none' && !m.actions.some((t) => t.id === action) && (
              <option disabled value={action}>
                原待办已移出，请重新选择
              </option>
            )}
            {m.actions.map((t) => (
              <option key={t.id} value={t.id}>
                {t.title} · {t.owner || '待认领'} · {status[t.status]}
              </option>
            ))}
          </select>
          {!m.actions.length && <small>可在本场「待办清单」补录任务后再关联。</small>}
        </label>
      )}
      <details className="source-box item-chain" open={timeline.length > 1 || !!related}>
        <summary>
          跨会议跟进
          {timeline.length > 1
            ? ' · ' + timeline.length + ' 条记录'
            : suggested
              ? ' · ' + suggested + ' 条相似事项'
              : ''}
        </summary>
        {timeline.length > 1 && (
          <ol>
            {timeline.map(({ meeting, entry }) => (
              <li key={entry.id}>
                <small>
                  {meeting.date || '日期未填'} · {meeting.title}
                </small>
                <div>
                  {entry.id === item.id ? (
                    <b>本条 · {entry.title}</b>
                  ) : (
                    <Link to={'/meetings/' + meeting.id + '?tab=' + (isTask ? 'tasks' : 'decisions')}>
                      {entry.title}
                    </Link>
                  )}
                </div>
                <small>
                  {'owner' in entry
                    ? [entry.owner || '待认领', entry.due || '期限待定', status[entry.status]].join(' · ')
                    : states[entry.status]}
                </small>
              </li>
            ))}
          </ol>
        )}
        {candidates.length || related ? (
          <>
            <label className="field">
              关联{isTask ? '待办' : '决策'}
              <select value={related} onChange={(e) => setRelated(e.target.value)}>
                <option value="">不关联</option>
                {related && !candidates.some((x) => x.entry.id === related) && (
                  <option value={related} disabled>
                    原事项不在当前范围，请重新选择
                  </option>
                )}
                {candidates.map(({ entry, meeting, hint }) => (
                  <option key={entry.id} value={entry.id}>
                    {hint ? '相似 · ' : ''}
                    {meeting.date} {meeting.title} · {entry.title}
                    {'owner' in entry ? ' · ' + (entry.owner || '待认领') : ''}
                  </option>
                ))}
              </select>
            </label>
            <small>相似项仅供参考。选择并保存后建立关联，两场会议的任务进度分别保留。</small>
          </>
        ) : (
          <p className="muted">暂无可关联事项。先给两场会议填写相同项目，或关联上次会议。</p>
        )}
      </details>
    </>
  )
}
