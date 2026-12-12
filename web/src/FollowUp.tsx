import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarPlus, History, Link2, ClipboardList, ChevronDown, Quote } from 'lucide-react'
import { toast } from 'sonner'
import { Button } from './components/ui/button'
import {
  API,
  request,
  useSave,
  message,
  dateText,
  states,
  status,
  type Meeting,
  type Task,
  type Decision,
  type Show,
} from './data'

type Props = { m: Meeting; ms: Meeting[]; show: Show }
export function PreviousSelect({
  ms,
  project,
  initial,
  day,
  start,
  mid,
}: {
  ms: Meeting[]
  project?: string
  initial?: string
  day?: string
  start?: string
  mid?: string
}) {
  const list = ms
    .filter((x) => x.id !== mid && !x.planned)
    .sort(
      (a, b) =>
        Number(!!project && project === b.project) - Number(!!project && project === a.project) ||
        b.date.localeCompare(a.date) ||
        b.start_time.localeCompare(a.start_time),
    )
  const suggested =
    project?.trim() &&
    list.find(
      (x) =>
        x.project === project.trim() &&
        x.date &&
        (!day || x.date < day || (x.date === day && start && x.start_time && x.start_time < start)),
    )
  return (
    <label className="field">
      关联上次会议
      <select name="previous" defaultValue={initial || ''}>
        <option value="">不关联</option>
        {list.map((x) => (
          <option key={x.id} value={x.id}>
            {(suggested && suggested.id === x.id ? '同项目推荐 · ' : '') +
              [x.project, dateText(x.date), x.start_time, x.title].filter(Boolean).join(' · ')}
          </option>
        ))}
      </select>
    </label>
  )
}

type Prep = { open_decisions: Decision[]; unfinished: Task[]; owners: Task[] }
function Checklist({ m, show }: { m: Meeting; show: Show }) {
  const { data, isError, refetch } = useQuery({
    queryKey: ['prepare', m.id],
    queryFn: () => request<Prep>('/meetings/' + m.id + '/prepare'),
    staleTime: 0,
  })
  if (isError) return <button onClick={() => refetch()}>加载失败，点击重试</button>
  if (!data) return <p>正在整理上次会议记录…</p>
  const groups: [string, (Task | Decision)[]][] = [
    ['未完成待办', data.unfinished],
    ['待定决策', data.open_decisions],
    ['待确认负责人', data.owners],
  ]
  return (
    <div className="prep-grid">
      {groups.map(([title, items]) => (
        <section key={title}>
          <h3>
            {title} <span>{items.length}</span>
          </h3>
          {items.length === 0 ? (
            <p className="muted">暂无</p>
          ) : (
            items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => show({ type: 'evidence', mid: m.id, ids: item.evidence })}
              >
                <b>
                  {item.title} <Quote size={13} />
                </b>
                <small>
                  {'owner' in item
                    ? [
                        item.owner || (item.candidate ? '候选人 ' + item.candidate : '待认领'),
                        item.due || '日期待定',
                        item.risks.includes('待确认接单') ? '待确认接单' : status[item.status],
                      ].join(' · ')
                    : states[item.status]}
                </small>
              </button>
            ))
          )}
        </section>
      ))}
    </div>
  )
}
function Versions({ m }: { m: Meeting }) {
  const go = useNavigate(),
    qc = useQueryClient()
  const [busy, lock] = useState(false)
  async function activate(id: string) {
    lock(true)
    try {
      await request('/meetings/' + m.id + '/versions/' + id + '/activate?version=' + m.version, {
        method: 'POST',
      })
      await qc.invalidateQueries({ queryKey: ['meetings'] })
      go('/meetings/' + id, { replace: true })
      toast.success('已切换版本，看板仅统计当前版本')
    } catch (e) {
      toast.error(message(e))
      await qc.invalidateQueries({ queryKey: ['meetings'] })
    } finally {
      lock(false)
    }
  }
  return (
    <>
      <p className="muted">仅当前版本计入会议列表和看板。切换会恢复该版的原文、排期、待办和修改记录。</p>
      {m.versions.map((v) => (
        <div key={v.id} className="version-line">
          <div>
            <b>{v.title}</b>
            <small>
              {new Date(v.created).toLocaleString('zh-CN', { hour12: false })} · {v.rules || '早期版本'}
            </small>
          </div>
          <a className="accent" href={API + '/meetings/' + v.id + '/export.md'} download>
            下载纪要
          </a>
          {v.active ? (
            <strong>当前版本</strong>
          ) : (
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => activate(v.id)}>
              切换至此版
            </Button>
          )}
        </div>
      ))}
    </>
  )
}

export function FollowUp({ m, ms, show }: Props) {
  const last = ms.find((x) => x.family === m.previous)
  const [pane, change] = useState(m.planned && m.previous ? 'previous' : '')
  const [saving, lock] = useState(false)
  const save = useSave()
  const choices = [
    ...(m.planned ? [] : [{ id: 'next', label: '准备下次会议', Icon: ClipboardList }]),
    { id: 'previous', label: m.previous ? '上次会议跟进' : '关联上次会议', Icon: Link2 },
    ...(m.versions.length > 1
      ? [{ id: 'versions', label: '历史版本 · ' + m.versions.length, Icon: History }]
      : []),
  ]
  return (
    <section className="follow-up panel">
      <div className="follow-head">
        {choices.map(({ id, label, Icon }) => (
          <button key={id} aria-expanded={pane === id} onClick={() => change(pane === id ? '' : id)}>
            <Icon />
            {label}
            <ChevronDown />
          </button>
        ))}
        {m.legacy && <Link to={'/meetings/new?review=' + m.id}>早期分析 · 重新提取</Link>}
      </div>
      {pane && (
        <div className="follow-body">
          {pane === 'versions' ? (
            <Versions m={m} />
          ) : pane === 'next' ? (
            <>
              <div className="prep-intro">
                <p>点击条目查看原话。需要确认负责人的事项也列在未完成待办中。</p>
                <Button size="sm" onClick={() => show({ type: 'plan', previous: m })}>
                  <CalendarPlus />
                  安排下次会议
                </Button>
              </div>
              <Checklist m={m} show={show} />
            </>
          ) : (
            <>
              <form
                key={m.previous + (last?.id || '')}
                onSubmit={async (e) => {
                  e.preventDefault()
                  const previous = String(new FormData(e.currentTarget).get('previous') || '')
                  lock(true)
                  try {
                    await save('/meetings/' + m.id + '/previous', { previous, version: m.version })
                  } finally {
                    lock(false)
                  }
                }}
              >
                <PreviousSelect
                  ms={ms}
                  mid={m.id}
                  initial={last?.id}
                  project={m.project}
                  day={m.date}
                  start={m.start_time}
                />
                <Button size="sm" variant="secondary" disabled={saving}>
                  保存关联
                </Button>
              </form>
              {last ? (
                <>
                  <Link className="accent" to={'/meetings/' + last.id}>
                    查看「{last.title}」的当前纪要 →
                  </Link>
                  <Checklist m={last} show={show} />
                </>
              ) : (
                <p className="muted">
                  {m.previous
                    ? '关联的会议已移入回收站，恢复后可继续跟进。'
                    : '选取一场已有纪要的会议，查看未完成待办、待定决策和待确认负责人。'}
                </p>
              )}
            </>
          )}
        </div>
      )}
    </section>
  )
}
