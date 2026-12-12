import { FollowUp, PreviousSelect } from './FollowUp'
import { useState, useEffect } from 'react'
import { useNavigate, useLocation, Link, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { DropdownMenu } from 'radix-ui'
import { toast } from 'sonner'
import {
  CalendarClock,
  CalendarPlus,
  ChevronLeft,
  ChevronRight,
  Check,
  Clock3,
  MoreHorizontal,
  Pin,
  PinOff,
  Trash2,
  Undo2,
  CalendarDays,
  ArrowRight,
  FileText,
  AlertTriangle,
} from 'lucide-react'
import { Button } from './components/ui/button'
import {
  request,
  message,
  post,
  dateText,
  kinds,
  type Meeting,
  type Trashed,
  type Modal,
  type Show,
} from './data'

const pad = (n: number) => String(n).padStart(2, '0')
export const localDay = (d = new Date()) =>
  [String(d.getFullYear()).padStart(4, '0'), pad(d.getMonth() + 1), pad(d.getDate())].join('-')
export const timeSlot = (m: Pick<Meeting, 'start_time' | 'end_time'>) =>
  [m.start_time, m.end_time].filter(Boolean).join('–')
export const meetingTime = (m: Pick<Meeting, 'date' | 'start_time' | 'end_time'>) =>
  [dateText(m.date), timeSlot(m)].filter(Boolean).join('  ')
export const chronological = (a: Meeting, b: Meeting) =>
  (a.date || '9999-99-99').localeCompare(b.date || '9999-99-99') ||
  (a.start_time || '24:00').localeCompare(b.start_time || '24:00') ||
  b.created.localeCompare(a.created)
type Response = { id: string; version: number; adjusted?: number }

export function useUpcoming(ms: Meeting[]) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 30000)
    return () => clearInterval(timer)
  }, [])
  const today = localDay(now)
  const clock = now.toTimeString().slice(0, 5)
  const next = ms
    .filter(
      (m) => m.planned && (m.date > today || (m.date === today && (m.end_time || m.start_time) >= clock)),
    )
    .sort(chronological)[0]
  return { today, next, ongoing: next?.date === today && next.start_time <= clock }
}

function useChange() {
  const cache = useQueryClient()
  const [busy, setBusy] = useState(false)
  async function run(path: string, opts: RequestInit) {
    if (busy) return
    setBusy(true)
    try {
      return await request<Response>(path, opts)
    } catch (e) {
      toast.error(message(e))
    } finally {
      await Promise.all(
        ['meetings', 'trash', 'history', 'prepare'].map((key) =>
          cache.invalidateQueries({ queryKey: [key] }),
        ),
      )
      setBusy(false)
    }
  }
  return { busy, run }
}

export function Controls({ m, show, compact = false }: { m: Meeting; show: Show; compact?: boolean }) {
  const { run, busy } = useChange()
  async function pin() {
    const res = await run(
      '/meetings/' + m.id + '/pin',
      post({ version: m.version, pinned: !m.pinned }, 'PATCH'),
    )
    if (res) toast.success(m.pinned ? '已取消置顶' : '已置顶会议')
  }
  const label = m.pinned ? '取消置顶' : '置顶会议'
  return (
    <div className="meeting-controls">
      {!compact && (
        <button
          disabled={busy}
          className={'tool pin-toggle' + (m.pinned ? ' pinned' : '')}
          aria-pressed={m.pinned}
          title={label}
          aria-label={label + ' ' + m.title}
          onClick={pin}
        >
          <Pin />
        </button>
      )}
      <DropdownMenu.Root>
        <DropdownMenu.Trigger asChild>
          <button
            disabled={busy}
            className="tool more-meeting"
            title="更多操作"
            aria-label={'管理会议 ' + m.title}
          >
            <MoreHorizontal />
          </button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content className="meeting-menu" align="end" sideOffset={6} collisionPadding={12}>
            <DropdownMenu.Item onSelect={pin}>
              {m.pinned ? <PinOff /> : <Pin />}
              {label}
            </DropdownMenu.Item>
            <DropdownMenu.Item onSelect={() => show({ type: 'plan', meeting: m })}>
              <CalendarClock />
              编辑会议与排期
            </DropdownMenu.Item>
            <DropdownMenu.Separator />
            <DropdownMenu.Item className="danger-ink" onSelect={() => show({ type: 'remove', meeting: m })}>
              <Trash2 />
              删除会议
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
    </div>
  )
}

function nextSlot() {
  const now = new Date()
  now.setMinutes(Math.floor(now.getMinutes() / 30) * 30 + 30, 0, 0)
  return { day: localDay(now), start: pad(now.getHours()) + ':' + pad(now.getMinutes()) }
}
export function PlanForm({
  modal,
  ms,
  show,
}: {
  modal: Extract<Modal, { type: 'plan' }>
  ms: Meeting[]
  show: Show
}) {
  const m = modal.meeting,
    draft = modal.preset
  const slot = nextSlot()
  const [title, name] = useState(m?.title ?? draft?.title ?? modal.previous?.title ?? '')
  const [project, setProject] = useState(m?.project ?? draft?.project ?? modal.previous?.project ?? '')
  const [day, changeDay] = useState(m?.date || modal.day || (m ? '' : slot.day))
  const [start, setStart] = useState(
    m?.start_time ?? (draft?.start_time || (day === slot.day ? slot.start : '09:00')),
  )
  const [end, setEnd] = useState(m?.end_time ?? draft?.end_time ?? '')
  const kind = m?.kind || draft?.kind || modal.previous?.kind || '其他'
  const { run, busy } = useChange()
  const go = useNavigate()
  const needsTime = !m || m.planned
  const error =
    end && (!start || end <= start)
      ? '结束时间须晚于同一天的开始时间。'
      : start && !day
        ? '请填写会议日期。'
        : ''
  const conflicts =
    !error &&
    start &&
    ms.filter(
      (x) =>
        x.id !== m?.id &&
        x.date === day &&
        x.start_time &&
        (x.start_time === start ||
          (x.start_time < start && x.end_time > start) ||
          (start < x.start_time && end > x.start_time)),
    )
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault()
        const fields = Object.fromEntries(new FormData(e.currentTarget))
        const payload = { ...fields, version: m?.version }
        const res = await run(m ? '/meetings/' + m.id : '/schedules', post(payload, m ? 'PATCH' : 'POST'))
        if (!res) return
        show(null)
        toast.success(
          m
            ? res.adjusted
              ? '已更新会议，重算了 ' + res.adjusted + ' 项待办日期'
              : '会议已更新'
            : '已安排会议',
        )
        if (!m || window.location.pathname === '/schedule') go('/schedule' + (day ? '?date=' + day : ''))
      }}
    >
      <label className="field">
        会议标题 <em>*</em>
        <input
          name="title"
          placeholder="例如，产品进度周会"
          maxLength={120}
          required
          value={title}
          onChange={(e) => name(e.target.value)}
        />
      </label>
      <div className="duo">
        <label className="field">
          会议日期{needsTime && <em> *</em>}
          <input
            aria-label="会议日期"
            name="date"
            type="date"
            max="9999-12-31"
            required={needsTime || !!start}
            value={day}
            onChange={(e) => changeDay(e.target.value)}
          />
        </label>
        <label className="field">
          会议类型
          <select name="kind" defaultValue={kind}>
            {Array.from(new Set([...kinds, kind])).map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="duo mt-4">
        <label className="field">
          开始时间{needsTime && <em> *</em>}
          <input
            aria-label="开始时间"
            name="start_time"
            type="time"
            required={needsTime}
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
        </label>
        <label className="field">
          结束时间 <small>选填</small>
          <input
            aria-label="结束时间"
            name="end_time"
            type="time"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
      </div>
      {error && (
        <div role="alert" className="error-line">
          {error}
        </div>
      )}
      {conflicts && conflicts.length > 0 && (
        <div className="warn-line" role="status">
          <AlertTriangle />
          与「{conflicts[0].title}」{timeSlot(conflicts[0])} 时间重叠，仍可保存。
        </div>
      )}
      <label className="field">
        参会人 <small>选填</small>
        <input
          name="attendees"
          defaultValue={m?.attendees || modal.previous?.attendees || ''}
          placeholder="用顿号或逗号分隔姓名"
          maxLength={3000}
        />
      </label>
      <label className="field">
        所属项目 <small>选填</small>
        <input
          name="project"
          maxLength={100}
          value={project}
          onChange={(e) => setProject(e.target.value)}
          placeholder="例如，夏季新品发布"
        />
      </label>
      {!m && (
        <PreviousSelect ms={ms} project={project} day={day} start={start} initial={modal.previous?.id} />
      )}
      {!m && <p className="muted">仅保存到本机日程。会后可在这场会议中补录音或文字。</p>}
      {m && !m.planned && m.date !== day && (
        <p className="warn-line">
          更换日期将按新日期重算相对期限。人工指定、进行中和已完成任务的日期会保留。
        </p>
      )}
      <div className="footer-buttons">
        <Button type="button" variant="secondary" onClick={() => show(null)}>
          取消
        </Button>
        <Button disabled={busy || !title.trim() || !!error} type="submit">
          <Check />
          {m ? '保存修改' : '保存排期'}
        </Button>
      </div>
    </form>
  )
}

const restorePath = (m: Pick<Meeting, 'id' | 'version'>) =>
  '/trash/' + m.id + '/restore?version=' + m.version
export function Removal({ m, show }: { m: Meeting | Trashed; show: Show }) {
  const permanent = 'deleted_at' in m
  const { run, busy } = useChange()
  const go = useNavigate(),
    loc = useLocation()
  async function remove() {
    const result = await run((permanent ? '/trash/' : '/meetings/') + m.id + '?version=' + m.version, {
      method: 'DELETE',
    })
    if (!result) return
    show(null)
    if (loc.pathname === '/meetings/' + m.id) go('/meetings', { replace: true })
    if (permanent) toast.success('已永久删除会议')
    else
      toast('会议已移入回收站', {
        duration: 6500,
        action: {
          label: '撤销',
          onClick: async () => {
            if (await run(restorePath(result), { method: 'POST' })) toast.success('已恢复会议')
          },
        },
      })
  }
  return (
    <>
      <h3 className="my-4">{m.title}</h3>
      <p className="muted">
        {permanent
          ? '将永久删除会议的所有版本、原文、待办和决策。没有其他会议引用的录音副本也会删除。此操作无法撤销。'
          : '这场会议的所有版本及其待办、决策和日程会一起移入回收站。你可以在「会议纪要 → 回收站」恢复。'}
      </p>
      <div className="footer-buttons">
        <Button variant="secondary" onClick={() => show(null)}>
          取消
        </Button>
        <Button className="danger-button" disabled={busy} onClick={remove}>
          <Trash2 />
          {permanent ? '确认永久删除' : '移入回收站'}
        </Button>
      </div>
    </>
  )
}
export function Trash({ show }: { show: Show }) {
  const { data, isError, refetch } = useQuery({
    queryKey: ['trash'],
    queryFn: () => request<Trashed[]>('/trash'),
    staleTime: 0,
  })
  const { run, busy } = useChange()
  if (isError)
    return (
      <div className="empty">
        暂时无法读取回收站<Button onClick={() => refetch()}>重试</Button>
      </div>
    )
  if (!data?.length)
    return (
      <div className="empty">
        <Trash2 />
        {data ? '回收站为空' : '正在读取回收站…'}
      </div>
    )
  return (
    <>
      {data.map((m) => (
        <div className="trash-entry" key={m.id}>
          <div className="min-w-0 flex-1">
            <h3>{m.title}</h3>
            <p className="muted">
              {meetingTime(m)}　·　移入时间{' '}
              {new Date(m.deleted_at).toLocaleString('zh-CN', {
                year: 'numeric',
                month: '2-digit',
                day: '2-digit',
                hour: '2-digit',
                minute: '2-digit',
              })}
            </p>
          </div>
          <div className="flex gap-1">
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={async () => {
                if (await run(restorePath(m), { method: 'POST' })) toast.success('已恢复会议')
              }}
            >
              <Undo2 />
              恢复
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="danger-ink"
              onClick={() => show({ type: 'remove', meeting: m })}
            >
              永久删除
            </Button>
          </div>
        </div>
      ))}
    </>
  )
}

const weekdays = '一二三四五六日'
function weekTitle(day: string) {
  const d = new Date(day + 'T12:00:00')
  return d.getMonth() + 1 + ' 月 ' + d.getDate() + ' 日　周' + weekdays[(d.getDay() + 6) % 7]
}
export function SchedulePage({ ms, show }: { ms: Meeting[]; show: Show }) {
  const [params, setParams] = useSearchParams()
  const { today, next, ongoing } = useUpcoming(ms)
  const selected = params.get('date') || ''
  const day = selected || params.get('month') || today
  const anchor = new Date(day + 'T12:00:00')
  if (isNaN(anchor.getTime())) anchor.setTime(Date.now())
  const y = anchor.getFullYear(),
    mo = anchor.getMonth(),
    month = localDay(anchor).slice(0, 7)
  const offset = (new Date(y, mo, 1).getDay() + 6) % 7
  const size = Math.ceil((offset + new Date(y, mo + 1, 0).getDate()) / 7) * 7
  const dated = ms.filter((m) => m.date).sort(chronological)
  const monthly = dated.filter((m) => m.date.startsWith(month))
  const unscheduled = ms.filter((m) => !m.date)
  const chosen = selected && day === localDay(anchor) ? selected : ''
  const visible = chosen ? monthly.filter((m) => m.date === chosen) : monthly
  const addDay = chosen || (today.startsWith(month) ? today : month + '-01')
  const pageMonth = (delta: number) => setParams({ month: localDay(new Date(y, mo + delta, 1)) })
  const groups = new Map<string, Meeting[]>()
  for (const m of visible) groups.set(m.date, [...(groups.get(m.date) || []), m])
  return (
    <>
      <div className="page-head">
        <div>
          <h1>会议排期</h1>
          <p>
            {y} 年 {mo + 1} 月共 {monthly.length} 场会议，{monthly.filter((m) => m.planned).length}{' '}
            场待补纪要
          </p>
        </div>
        <Button onClick={() => show({ type: 'plan', day: addDay })}>
          <CalendarPlus />
          安排会议
        </Button>
      </div>
      <div className="agenda-layout">
        <div className="agenda-aside">
          <section className="panel month-card">
            <div className="month-nav">
              <h2>
                {y} 年 {mo + 1} 月
              </h2>
              <button className="tool" aria-label="上个月" onClick={() => pageMonth(-1)}>
                <ChevronLeft />
              </button>
              <button className="today-btn" onClick={() => setParams({ date: today })}>
                今天
              </button>
              <button className="tool" aria-label="下个月" onClick={() => pageMonth(1)}>
                <ChevronRight />
              </button>
            </div>
            <div className="month-days">
              {[...weekdays].map((t) => (
                <small key={t}>{t}</small>
              ))}
              {Array.from({ length: size }, (_, i) => {
                const d = new Date(y, mo, i - offset + 1),
                  key = localDay(d)
                const entries = dated.filter((m) => m.date === key)
                return (
                  <button
                    key={key}
                    className={[
                      d.getMonth() === mo ? '' : 'outside',
                      key === today ? 'today' : '',
                      key === chosen ? 'picked' : '',
                    ].join(' ')}
                    aria-pressed={key === chosen}
                    aria-label={key + '，' + entries.length + ' 场会议'}
                    onClick={() => (key === chosen ? pageMonth(0) : setParams({ date: key }))}
                  >
                    {d.getDate()}
                    <i>
                      {entries.some((m) => m.planned) && <b />}
                      {entries.some((m) => !m.planned) && <b className="recorded" />}
                    </i>
                  </button>
                )
              })}
            </div>
            <div className="month-key">
              <span>
                <b />
                待补纪要
              </span>
              <span>
                <b className="recorded" />
                已有纪要
              </span>
            </div>
          </section>
          {next && (
            <button className="next-meeting" onClick={() => setParams({ date: next.date })}>
              <strong>
                <Clock3 />
                {ongoing ? '正在进行' : '下一场会议'}
                <ArrowRight />
              </strong>
              <h3>{next.title}</h3>
              <span>{meetingTime(next)}</span>
            </button>
          )}
          {!!unscheduled.length && (
            <details className="panel undated">
              <summary>未设置日期（{unscheduled.length}）</summary>
              {unscheduled.map((m) => (
                <button key={m.id} onClick={() => show({ type: 'plan', meeting: m })}>
                  <span className="truncate">{m.title}</span>
                  <CalendarPlus />
                </button>
              ))}
            </details>
          )}
        </div>
        <section className="panel day-list">
          <div className="agenda-title">
            <h2>
              {chosen ? '当天日程' : '本月日程'}
              <small>{visible.length}</small>
            </h2>
            {chosen ? <button onClick={() => pageMonth(0)}>查看整月</button> : <span>按开始时间排序</span>}
          </div>
          {Array.from(groups, ([key, entries]) => (
            <div key={key} className="day-group">
              <div className="day-caption">
                {weekTitle(key)} {key === today && <b>今天</b>}
                <button onClick={() => show({ type: 'plan', day: key })} aria-label={key + ' 安排会议'}>
                  <CalendarPlus />
                </button>
              </div>
              {entries.map((m) => (
                <div className="agenda-entry" key={m.id}>
                  <div className="entry-time">
                    <strong>{m.start_time || '未定时'}</strong>
                    <small>{m.end_time}</small>
                  </div>
                  <Link to={'/meetings/' + m.id} className={'entry-main ' + (m.planned ? 'planned' : '')}>
                    <h3>
                      {m.title}
                      {m.pinned && <Pin />}
                    </h3>
                    <span>
                      {m.kind} · {m.planned ? '待补纪要' : m.actions.length + ' 项待办'}
                    </span>
                  </Link>
                  <Link
                    className="agenda-go"
                    to={m.planned ? '/meetings/new?plan=' + m.id : '/meetings/' + m.id}
                  >
                    {m.planned ? '补录' : '查看'}
                    <ChevronRight />
                  </Link>
                  <Controls m={m} show={show} compact />
                </div>
              ))}
            </div>
          ))}
          {!visible.length && (
            <div className="empty">
              <CalendarDays />
              {chosen ? weekTitle(chosen) + ' 暂无会议' : '本月暂无会议'}
              <Button size="sm" variant="secondary" onClick={() => show({ type: 'plan', day: addDay })}>
                添加排期
              </Button>
            </div>
          )}
        </section>
      </div>
    </>
  )
}

export function PlannedDetail({ m, ms, show }: { m: Meeting; ms: Meeting[]; show: Show }) {
  return (
    <>
      <div className="page-head details-head">
        <div>
          <h1>{m.title}</h1>
          <p>
            {m.project && m.project + ' · '}
            {m.kind} · 待补纪要
          </p>
        </div>
        <div className="meeting-actions">
          <Button variant="secondary" onClick={() => show({ type: 'plan', meeting: m })}>
            <CalendarClock />
            编辑排期
          </Button>
          <Controls m={m} show={show} />
        </div>
      </div>
      <FollowUp m={m} ms={ms} show={show} />
      <section className="panel plan-body">
        <Link className="plan-date" to={'/schedule?date=' + m.date}>
          <CalendarDays />
          {meetingTime(m)}
          <ChevronRight />
        </Link>
        {m.attendees && <p>参会人　{m.attendees}</p>}
        <div className="plan-import">
          <FileText />
          <h2>添加会议内容</h2>
          <p className="muted">上传录音或文字，生成这场会议的纪要和待办。</p>
          <div className="flex gap-3 flex-wrap justify-center">
            <Button asChild>
              <Link to={'/meetings/new?plan=' + m.id}>导入音频</Link>
            </Button>
            <Button asChild variant="secondary">
              <Link to={'/meetings/new?input=text&plan=' + m.id}>导入文字</Link>
            </Button>
          </div>
        </div>
      </section>
    </>
  )
}
