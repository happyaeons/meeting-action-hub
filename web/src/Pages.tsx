import { changedDeadline, followup, needsAction } from './ItemLinks'
import { FollowUp } from './FollowUp'
import { ModelUsage } from './ModelUsage'
import { useRef, useState, type ReactNode } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowRight,
  AudioLines,
  CalendarDays,
  CalendarClock,
  CalendarPlus,
  Trash2,
  Pin,
  CircleCheck,
  CheckCheck,
  ChevronRight,
  Download,
  FileText,
  ListChecks,
  MessageSquareText,
  PencilLine,
  Plus,
  ScanText,
  Search,
  UserRound,
  UserRoundSearch,
  Upload,
  Clock3,
  Users,
  BookOpenCheck,
  Quote,
  AlertCircle,
} from 'lucide-react'
import { Button } from './components/ui/button'
import { Artwork } from './Artwork'
import {
  status,
  states,
  allTasks,
  taskRisk,
  findMeeting,
  findTurn,
  shortTitle,
  dateText,
  names,
  unique,
  useSave,
  useHealth,
  voiceCount,
  serialize,
  downloadTranscript,
  API,
  type Meeting,
  type Decision,
  type Task,
  type Show,
} from './data'
import { AudioPlayer, TurnList } from './Player'
import { Controls, Trash, PlannedDetail, chronological, meetingTime, useUpcoming } from './MeetingControls'

type Props = { ms: Meeting[]; show: Show }
export const formats = '.mp3,.wav,.m4a,.mp4,.aac,.flac,.ogg,.webm,.aiff,.caf,.amr,.mov,.wma'
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty">
      <CircleCheck />
      {children}
    </div>
  )
}
export function Kind({ m }: { m: Meeting }) {
  const key = m.audio
    ? 'audio'
    : m.kind === '产品评审'
      ? 'product'
      : m.kind === '周会'
        ? 'weekly'
        : m.kind === '客户复盘'
          ? 'client'
          : 'other'
  const Icon = {
    audio: AudioLines,
    product: FileText,
    weekly: FileText,
    client: FileText,
    other: FileText,
  }[key]
  return (
    <span className={'kind ' + key}>
      <Icon />
    </span>
  )
}
export function Avatar({ name }: { name: string }) {
  const color = name.charCodeAt(0) % 5
  return (
    <span className={'avatar c' + color} aria-hidden>
      {name.slice(0, 1)}
    </span>
  )
}
const meetingTone = (kind: string) =>
  ({ 产品评审: 'lavender', 周会: 'sky', 客户复盘: 'yellow' })[kind] || 'plain'

function riskTone(risk: string) {
  if (/负责人|认领|接单/.test(risk)) return 'rose'
  if (/期限|日期|截止/.test(risk)) return 'peach'
  return 'lavender'
}

export function Tag({ code, children }: { code: string; children: ReactNode }) {
  return <span className={'tag ' + code}>{children}</span>
}
function MeetingCard({ m, full = false, show }: { m: Meeting; full?: boolean; show: Show }) {
  return (
    <div className={'managed-card' + (full ? ' library-row' : '')}>
      <Link className={'meeting-card' + (full ? ' full' : '')} to={'/meetings/' + m.id}>
        {m.planned ? (
          <span className="kind violet">
            <CalendarClock />
          </span>
        ) : (
          <Kind m={m} />
        )}
        <div className="flex-1 min-w-0">
          <h3>
            {m.pinned && <Pin className="title-pin" />}
            {m.title}
          </h3>
          {full && (m.summary || m.attendees) && (
            <p className="summary-line">{m.summary || '参会人　' + m.attendees}</p>
          )}
          <div className="meta">
            <span>
              <CalendarDays />
              {meetingTime(m)}
            </span>
            {m.project && <span>{m.project}</span>}
            {m.sample === 1 && <span>合成示例</span>}
            {m.planned ? (
              <span className="pending-minutes">待补纪要</span>
            ) : (
              <>
                <span>
                  <Users />
                  {voiceCount(names(m))}
                </span>
                <span>
                  <ListChecks />
                  {m.actions.length} 项待办
                </span>
                {full && (
                  <span>
                    <BookOpenCheck />
                    {m.decisions.length} 项决策记录
                  </span>
                )}
              </>
            )}
          </div>
        </div>
        <Tag code={meetingTone(m.kind)}>{m.kind}</Tag>
      </Link>
      <Controls m={m} show={show} compact={!full} />
    </div>
  )
}

export function Home({ ms, show, start }: Props & { start: (file: File) => void }) {
  const textOnly = !!useHealth().data?.text_only
  const [drag, setDrag] = useState(false)
  const ref = useRef<HTMLInputElement>(null)
  const tasks = allTasks(ms),
    review = tasks.filter((t) => t.status === 'review'),
    unassigned = tasks.filter((t) => !t.owner),
    undated = tasks.filter((t) => !t.due)
  const stats = [
    { label: '会议总数', n: ms.length, to: '/meetings', Icon: MessageSquareText, tone: 'sky' },
    { label: '提取待办', n: tasks.length, to: '/tasks', Icon: ListChecks, tone: 'mint' },
    {
      label: '待认领任务',
      n: unassigned.length,
      to: '/tasks?filter=owner',
      Icon: UserRoundSearch,
      tone: 'rose',
    },
    {
      label: '缺少截止时间',
      n: undated.length,
      to: '/tasks?filter=due',
      Icon: CalendarClock,
      tone: 'peach',
    },
  ]
  const { next } = useUpcoming(ms)
  return (
    <div className="home">
      <section
        className={'hero' + (drag ? ' dragging' : '')}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false)
        }}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          if (e.dataTransfer.files[0]) start(e.dataTransfer.files[0])
        }}
      >
        <div className="hero-copy">
          <h1>
            {drag ? '松开文件，开始导入' : textOnly ? '将会议转写整理成行动清单' : '将会议录音转为行动清单'}
          </h1>
          <p>
            {textOnly
              ? '上传转写或粘贴文字，自动总结会议并提取待办。'
              : '拖入音频文件，自动转写发言、总结会议并提取待办。'}
          </p>
          <div className="flex gap-3 flex-wrap">
            {!textOnly && (
              <Button onClick={() => ref.current?.click()}>
                <Upload />
                导入音频
              </Button>
            )}
            <Button asChild variant="secondary">
              <Link to="/meetings/new?input=text">
                <FileText />
                粘贴文字
              </Link>
            </Button>
            <Button asChild variant="secondary">
              <Link to="/meetings/new?input=file">上传转写</Link>
            </Button>
          </div>
          <input
            ref={ref}
            type="file"
            hidden
            accept={formats}
            aria-label="选择会议录音"
            onChange={(e) => {
              if (e.target.files?.[0]) start(e.target.files[0])
            }}
          />
        </div>
        <Artwork />
      </section>
      {next && (
        <Link to={'/meetings/' + next.id} className="upcoming-strip">
          <CalendarClock />
          <span>会议排期</span>
          <strong>{next.title}</strong>
          <span>{meetingTime(next)}</span>
          <ChevronRight />
        </Link>
      )}
      <section className="stats" aria-label="会议与待办统计">
        {stats.map(({ Icon, label, n, to, tone }) => (
          <Link key={to} to={to} className={tone}>
            <i>
              <Icon />
            </i>
            <div>
              <span>{label}</span>
              <strong>{n}</strong>
            </div>
          </Link>
        ))}
      </section>
      <div className="home-grid">
        <section className="panel list-panel">
          <div className="panel-head">
            <h2>最近会议</h2>
            <Link to="/meetings">
              查看全部
              <ArrowRight />
            </Link>
          </div>
          {ms.length ? (
            ms.slice(0, 4).map((m) => <MeetingCard m={m} show={show} key={m.id} />)
          ) : (
            <Empty>导入会议后，纪要将显示在这里</Empty>
          )}
        </section>
        <section className="panel list-panel reviews">
          <div className="panel-head">
            <h2>
              待确认事项 <b>{review.length}</b>
            </h2>
            <Link to="/tasks?filter=risk">
              查看全部
              <ArrowRight />
            </Link>
          </div>
          {review.length ? (
            review.slice(0, 4).map((t) => (
              <button className="review-card" key={t.id} onClick={() => show({ type: 'task', item: t })}>
                <i className={riskTone(taskRisk(t))}>{!t.owner ? <UserRound /> : <Clock3 />}</i>
                <div>
                  <h3>{t.title}</h3>
                  <p>{shortTitle(findMeeting(ms, t.meeting_id).title)}</p>
                </div>
                <Tag code={riskTone(taskRisk(t))}>{taskRisk(t)}</Tag>
              </button>
            ))
          ) : (
            <Empty>暂无待确认事项</Empty>
          )}
        </section>
      </div>
    </div>
  )
}

export function Library({ ms, show }: Props) {
  const [params, set] = useSearchParams()
  const trash = params.get('view') === 'trash'
  const [q, setQ] = useState('')
  const [sort, sortBy] = useState('created')
  const list = ms.filter((m) =>
    (m.title + m.project + m.date + m.start_time + m.kind + m.attendees + names(m).join(''))
      .toLowerCase()
      .includes(q.trim().toLowerCase()),
  )
  if (sort !== 'created')
    list.sort(
      (a, b) =>
        Number(b.pinned) - Number(a.pinned) ||
        Number(!a.date) - Number(!b.date) ||
        (sort === 'earliest' ? 1 : -1) * chronological(a, b),
    )
  return (
    <>
      <div className="page-head">
        <div>
          <h1>会议纪要</h1>
          <p>
            {trash
              ? '恢复会议会一并找回原文、待办和决策。'
              : '共 ' + ms.length + ' 场会议，' + ms.filter((m) => m.pinned).length + ' 场已置顶'}
          </p>
        </div>
        <Button variant="secondary" onClick={() => show({ type: 'plan' })}>
          <CalendarPlus />
          安排会议
        </Button>
      </div>
      <div className="panel list-panel">
        <div className="library-bar">
          <div className="meeting-switch">
            <button aria-pressed={!trash} onClick={() => set({})}>
              全部会议
            </button>
            <button aria-pressed={trash} onClick={() => set({ view: 'trash' })}>
              <Trash2 />
              回收站
            </button>
          </div>
          {!trash && (
            <div className="library-filter">
              <label className="filter-search">
                <Search />
                <input
                  type="search"
                  placeholder="按会议、日期或参会人搜索"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
              </label>
              <select
                className="filter"
                aria-label="会议排序"
                value={sort}
                onChange={(e) => sortBy(e.target.value)}
              >
                <option value="created">最近新建</option>
                <option value="latest">会议时间从晚到早</option>
                <option value="earliest">会议时间从早到晚</option>
              </select>
            </div>
          )}
        </div>
        {trash ? (
          <Trash show={show} />
        ) : (
          <>
            {list.map((m) => (
              <MeetingCard m={m} full show={show} key={m.id} />
            ))}
            {!list.length && <Empty>{q ? '暂无符合条件的会议' : '暂无会议，可安排日程或导入会议'}</Empty>}
          </>
        )}
      </div>
    </>
  )
}

function Source({ m, ids, show }: { m: Meeting; ids: string[]; show: Show }) {
  const row = findTurn(m, ids[0])
  return (
    <button
      className="evidence-btn"
      title="查看原文证据"
      onClick={() => show({ type: 'evidence', mid: m.id, ids })}
    >
      <Quote />
      {row.timestamp || row.id}
      {ids.length > 1 && <small>+{ids.length - 1}</small>}
    </button>
  )
}
function TaskRow({ m, t, show }: { m: Meeting; t: Task; show: Show }) {
  const edit = () => show({ type: 'task', item: t })
  return (
    <div className="task-row tab-row">
      <button className="main-cell" onClick={edit}>
        <h3>{t.title}</h3>
        {t.corrected_from ? <p>{changedDeadline(t)}</p> : t.note && <p>{t.note}</p>}
        {t.related_id && <small>查看跨会议跟进</small>}
        {t.reviewed && (
          <small className="approved">
            <CheckCheck /> 人工已核对
          </small>
        )}
      </button>
      <button onClick={edit} className="owner-cell">
        {t.owner ? (
          <>
            <span>
              <Avatar name={t.owner} />
              {t.owner}
            </span>
            {t.commitment && <small>{t.commitment} 口头承诺</small>}
          </>
        ) : (
          <>
            <span className="accent">＋ 指定负责人</span>
            {t.candidate && (
              <small>
                {t.candidate}
                {t.commitment ? ' · 口头承诺' : ' · 候选'}
              </small>
            )}
          </>
        )}
      </button>
      <button onClick={edit} className="due-cell">
        {t.due || <span className="accent">＋ 补充日期</span>}
        {t.raw && <small>原话「{t.raw}」</small>}
      </button>
      <button onClick={edit}>
        <Tag code={t.risks[0] ? riskTone(t.risks[0]) : t.status}>{t.risks[0] || status[t.status]}</Tag>
      </button>
      <Source m={m} ids={t.evidence} show={show} />
      <button className="tool" aria-label={'编辑' + t.title} onClick={edit}>
        <PencilLine />
      </button>
    </div>
  )
}

function DecisionRow({
  m,
  d,
  show,
  global = false,
}: {
  m: Meeting
  d: Decision
  show: Show
  global?: boolean
}) {
  const r = findTurn(m, d.evidence[0])
  const edit = () => show({ type: 'decision', item: d })
  return (
    <div className={'tab-row decision-row' + (global ? ' global' : '')}>
      <button className="main-cell" onClick={edit}>
        <h3>{d.title}</h3>
        <p>{d.note || (r.speaker || '未署名') + '「' + r.text + '」'}</p>
        {d.status === 'decided' && (
          <small className={needsAction(m, d) ? 'follow-pending' : 'muted'}>{followup(m, d)}</small>
        )}
        {d.related_id && <small>查看跨会议跟进</small>}
        {d.reviewed && (
          <small className="approved">
            <CheckCheck /> 人工已核对
          </small>
        )}
      </button>
      <button onClick={edit}>
        <Tag code={d.status}>{states[d.status]}</Tag>
      </button>
      {global && (
        <Link className="decision-meeting" to={'/meetings/' + m.id}>
          {shortTitle(m.title)}
          <small>{dateText(m.date)}</small>
        </Link>
      )}
      <Source m={m} ids={d.evidence} show={show} />
      <button className="tool" aria-label={'编辑' + d.title} onClick={edit}>
        <PencilLine />
      </button>
    </div>
  )
}

export function Detail({ ms, show }: Props) {
  const save = useSave()
  const m = findMeeting(ms, useParams().id!)
  const [params, set] = useSearchParams()
  const [time, seek] = useState(0)
  const [query, search] = useState('')
  const player = useRef<HTMLAudioElement>(null)
  if (!m)
    return (
      <Empty>
        会议不存在<Link to="/">返回工作台</Link>
      </Empty>
    )
  if (m.planned) return <PlannedDetail ms={ms} m={m} show={show} />
  const pending = m.actions.filter((a) => a.status === 'review')
  const unresolved = m.decisions.filter((d) => needsAction(m, d))
  const people = names(m)
  const numbered = people.some((x) => /^说话人\s*\d+$/.test(x))
  const matches = query.trim()
    ? m.rows.filter((r) =>
        [r.timestamp, r.speaker, r.text].some((s) => s.toLowerCase().includes(query.trim().toLowerCase())),
      )
    : m.rows
  const corrections = '/meetings/new?review=' + m.id
  const tab = params.get('tab') || 'tasks'
  const tabs = [
    ['tasks', '待办清单', m.actions.length],
    ['decisions', '决策记录', m.decisions.length],
    ['topics', '议题摘要', m.topics.length],
    ['risks', '风险提示', pending.length + unresolved.length],
    ['text', '发言原文', m.rows.length],
  ]
  return (
    <>
      <div className="page-head details-head">
        <div>
          <div className="meta">
            <Tag code={meetingTone(m.kind)}>{m.kind}</Tag>
            {m.project && <span>{m.project}</span>}
            {m.sample === 1 && <span>合成示例</span>}
            <span>
              <CalendarDays />
              {meetingTime(m)}
            </span>
            <span>
              <Users />
              {voiceCount(people)}
            </span>
            <span>{m.engine === 'deepagents' ? 'DeepAgents' : '本地分析'}</span>
          </div>
          <h1>{m.title}</h1>
        </div>
        <div className="meeting-actions">
          <Button variant="secondary" asChild>
            <a href={API + '/meetings/' + m.id + '/export.md'} download>
              <Download />
              导出 Markdown
            </a>
          </Button>
          <Button variant="secondary" asChild>
            <a href={API + '/meetings/' + m.id + '/export.csv'} download>
              <Download />
              导出待办 CSV
            </a>
          </Button>
          <Button variant="secondary" asChild>
            <Link to={'/chat?meeting=' + m.id}>会议问答</Link>
          </Button>
          <Button variant="secondary" onClick={() => show({ type: 'plan', meeting: m })}>
            编辑会议
          </Button>
          <Controls m={m} show={show} />
        </div>
      </div>
      <FollowUp m={m} ms={ms} show={show} />
      <ModelUsage meeting={m} review={corrections} />
      <section className="panel overview">
        <h2>
          <ScanText />
          会议摘要
        </h2>
        <p>{m.summary}</p>
        {numbered && (
          <div className="speaker-hint">
            <span>说话人编号仅用于区分声音，同一人可能有多个标签。</span>
            <Link to={corrections}>
              核对姓名与转写 <ChevronRight size={15} />
            </Link>
          </div>
        )}
        {(!numbered || people.length <= 8) && (
          <div className="people">
            {people.map((n) => (
              <span key={n}>
                <Avatar name={n} />
                {n}
              </span>
            ))}
          </div>
        )}
      </section>
      {m.audio && <AudioPlayer id={m.audio} audioRef={player} onTime={seek} />}
      <section className="panel report">
        <div className="tabs">
          {tabs.map(([key, label, n]) => (
            <button
              key={key}
              className={tab === key ? 'selected' : ''}
              onClick={() => set({ tab: String(key) }, { replace: true })}
            >
              {label}
              <span>{n}</span>
            </button>
          ))}
        </div>
        {tab === 'tasks' && (
          <>
            {!!m.actions.length && (
              <div className="task-row tab-row column-head">
                <span>待办事项</span>
                <span>负责人</span>
                <span>截止时间</span>
                <span>状态 / 风险</span>
                <span>原文证据</span>
              </div>
            )}
            {m.actions.map((t) => (
              <TaskRow key={t.id} t={t} m={m} show={show} />
            ))}
            {!m.actions.length && <Empty>未提取到明确待办，可前往发言原文核对</Empty>}
            <div className="manual-tools">
              <Button size="sm" variant="ghost" onClick={() => show({ type: 'manual', mid: m.id })}>
                <Plus />
                补录待办
              </Button>
              {m.excluded.length > 0 && (
                <details>
                  <summary>已移出（{m.excluded.length}）</summary>
                  {m.excluded.map((t) => (
                    <p key={t.id}>
                      {t.title} {t.exclusion_reason && ' · ' + t.exclusion_reason}
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          save('/action-items/' + t.id, { version: t.version, excluded: false })
                        }
                      >
                        恢复
                      </Button>
                    </p>
                  ))}
                </details>
              )}
            </div>
          </>
        )}
        {tab === 'decisions' && (
          <>
            {Object.entries(states).map(([s, label]) => {
              const group = m.decisions.filter((d) => d.status === s)
              if (!group.length)
                return s === 'decided' ? (
                  <p className="decision-cap" key={s}>
                    暂无生效决策
                  </p>
                ) : null
              return (
                <div key={s}>
                  <h3 className="decision-cap">
                    {label} · {group.length}
                  </h3>
                  {group.map((d) => (
                    <DecisionRow key={d.id} m={m} d={d} show={show} />
                  ))}
                </div>
              )
            })}
            <div className="manual-tools">
              <Button
                size="sm"
                variant="ghost"
                onClick={() => show({ type: 'manual', mid: m.id, decision: true })}
              >
                <Plus />
                补录决策
              </Button>
              {m.excluded_decisions.length > 0 && (
                <details>
                  <summary>已移出（{m.excluded_decisions.length}）</summary>
                  {m.excluded_decisions.map((d) => (
                    <p key={d.id}>
                      {d.title} · {d.exclusion_reason}
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => save('/decisions/' + d.id, { version: d.version, excluded: false })}
                      >
                        恢复
                      </Button>
                    </p>
                  ))}
                </details>
              )}
            </div>
          </>
        )}
        {tab === 'topics' &&
          m.topics.map((topic, i) => (
            <div key={i} className="topic-row">
              <span>{String(i + 1).padStart(2, '0')}</span>
              <div>
                <h3>{topic.title}</h3>
                <p>{topic.summary}</p>
              </div>
              <Source m={m} ids={topic.evidence} show={show} />
            </div>
          ))}
        {tab === 'risks' && (
          <>
            {pending.map((t) => (
              <div key={t.id} className="topic-row">
                <AlertCircle className="risk-icon" />
                <button onClick={() => show({ type: 'task', item: t })}>
                  <h3>{t.title}</h3>
                  <p>
                    {t.risks.join(' · ') || '请核对任务信息'}{' '}
                    {t.candidate ? ' · 候选人 ' + t.candidate : ''}
                  </p>
                </button>
                <Source m={m} ids={t.evidence} show={show} />
              </div>
            ))}
            {unresolved.map((d) => (
              <div key={d.id} className="topic-row">
                <AlertCircle className="risk-icon" />
                <button onClick={() => show({ type: 'decision', item: d })}>
                  <h3>{d.title}</h3>
                  <p>{followup(m, d)} · 关联本场待办或确认无需行动</p>
                </button>
                <Source m={m} ids={d.evidence} show={show} />
              </div>
            ))}
            {!unresolved.length && !pending.length && <Empty>暂无待确认事项</Empty>}
          </>
        )}
        {tab === 'text' && (
          <>
            <div className="transcript-tools">
              <label className="filter-search">
                <Search />
                <input
                  type="search"
                  placeholder="查找原话、姓名或时间"
                  aria-label="查找发言"
                  value={query}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
              {query.trim() && <small className="muted">{matches.length} 条匹配</small>}
              <div className="flex gap-2 flex-wrap">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => downloadTranscript(m.title, serialize(m.rows))}
                >
                  <Download />
                  下载转写 TXT
                </Button>
                <Button size="sm" asChild>
                  <Link to={corrections}>
                    <PencilLine />
                    校订并重新提取
                  </Link>
                </Button>
              </div>
            </div>
            {matches.length ? (
              <TurnList rows={matches} time={time} player={m.audio ? player : undefined} />
            ) : (
              <Empty>找不到匹配的发言，请换一个关键词</Empty>
            )}
          </>
        )}
      </section>
    </>
  )
}

function MeetingFilter({ ms, mid, set }: { ms: Meeting[]; mid: string; set: (id: string) => void }) {
  return (
    <select className="filter" value={mid} aria-label="按会议筛选" onChange={(e) => set(e.target.value)}>
      <option value="">全部会议</option>
      {ms.map((m) => (
        <option value={m.id} key={m.id}>
          {[m.project, dateText(m.date), m.title].filter(Boolean).join(' · ')}
        </option>
      ))}
    </select>
  )
}
export function Tasks({ ms, show }: Props) {
  const [params, set] = useSearchParams()
  const { today } = useUpcoming(ms)
  const [defaultView] = useState(() =>
    window.matchMedia('(max-width: 760px)').matches ? 'table' : 'board',
  )
  const view = params.get('view') || defaultView
  const table = view === 'table'
  const sort = params.get('sort') === 'latest' ? 'latest' : 'earliest'
  const setOption = (name: 'filter' | 'sort' | 'view', value: string) => {
    const next = new URLSearchParams(params)
    next.set(name, value)
    set(next)
  }
  const [selected, choose] = useState(''),
    [person, pick] = useState(''),
    [risk, setRisk] = useState('')
  const mid = ms.some((m) => m.id === selected) ? selected : ''
  const byMeeting = allTasks(ms).filter((t) => !mid || t.meeting_id === mid)
  const owners = unique(byMeeting.map((t) => t.owner))
  const owner = owners.includes(person) ? person : ''
  const byOwner = byMeeting.filter((t) => !owner || owner === t.owner)
  const reasons = unique(byOwner.flatMap((t) => t.risks))
  const reason = reasons.includes(risk) ? risk : ''
  const all = byOwner.filter((t) => !reason || t.risks.includes(reason))
  const overdue = (t: Task) => !!t.due && t.due < today && t.status !== 'done'
  const groups: Record<string, [string, (a: Task) => boolean]> = {
    all: ['全部任务', () => true],
    risk: ['待确认', (a) => a.status === 'review'],
    commit: ['口头承诺', (a) => !!a.commitment],
    owner: ['待认领', (a) => !a.owner],
    due: ['缺日期', (a) => !a.due],
    overdue: ['已逾期', overdue],
  }
  const requested = params.get('filter') || 'all'
  const filter = Object.hasOwn(groups, requested) ? requested : 'all'
  const tasks = all.filter(groups[filter][1]).sort((a, b) => {
    if (!a.due || !b.due) return Number(!a.due) - Number(!b.due)
    return sort === 'latest' ? b.due.localeCompare(a.due) : a.due.localeCompare(b.due)
  })
  const listKey = JSON.stringify([filter, mid, owner, reason])
  return (
    <div className="task-view">
      <div className="page-head">
        <div className="board-heading">
          <h1>任务看板</h1>
          <div className="task-layout" role="group" aria-label="任务视图">
            <button aria-pressed={!table} onClick={() => setOption('view', 'board')}>
              看板
            </button>
            <button aria-pressed={table} onClick={() => setOption('view', 'table')}>
              表格
            </button>
          </div>
        </div>
        <div className="board-filters">
          <MeetingFilter ms={ms} mid={mid} set={choose} />
          <select
            className="filter deadline-order"
            aria-label="按截止日期排序"
            value={sort}
            onChange={(e) => setOption('sort', e.target.value)}
          >
            <option value="earliest">截止日期：从早到晚</option>
            <option value="latest">截止日期：从晚到早</option>
          </select>
          <select
            aria-label="按负责人筛选"
            className="filter"
            value={owner}
            onChange={(e) => pick(e.target.value)}
          >
            <option value="">全部负责人</option>
            {owners.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
          <select
            aria-label="按风险原因筛选"
            className="filter"
            value={reason}
            onChange={(e) => setRisk(e.target.value)}
          >
            <option value="">全部风险原因</option>
            {reasons.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="board-tools">
        <div className="pills" role="group" aria-label="任务筛选">
          {Object.entries(groups).map(([key, [label, check]]) => (
            <button
              key={key}
              className={filter === key ? 'selected' : ''}
              aria-pressed={filter === key}
              onClick={() => setOption('filter', key)}
            >
              {label} <b>{all.filter(check).length}</b>
            </button>
          ))}
        </div>
        <small>{table ? '点击事项查看原话或更新进度' : '在列内滚动查看更多，拖动卡片更新进度'}</small>
      </div>
      {table ? (
        <TaskTable key={listKey + sort} tasks={tasks} ms={ms} show={show} overdue={overdue} />
      ) : (
        <TaskLanes key={listKey} tasks={tasks} ms={ms} show={show} overdue={overdue} />
      )}
    </div>
  )
}

type TaskListProps = Props & { tasks: Task[]; overdue: (t: Task) => boolean }

function TaskRisks({ task, late }: { task: Task; late: boolean }) {
  return (
    <>
      {late && <Tag code="peach">已逾期</Tag>}
      {task.risks.map((r) => (
        <Tag key={r} code={riskTone(r)}>
          {r}
        </Tag>
      ))}
    </>
  )
}

function TaskTable({ ms, show, tasks, overdue }: TaskListProps) {
  return (
    <div className="panel task-grid-table">
      <table aria-label="任务明细">
        <thead>
          <tr>
            {['事项', '会议', '负责人', '截止日', '状态', '风险'].map((label) => (
              <th key={label} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {tasks.map((t) => (
            <tr key={t.id}>
              <td className="grid-task">
                <button onClick={() => show({ type: 'task', item: t })}>{t.title}</button>
              </td>
              <td className="grid-meeting">{findMeeting(ms, t.meeting_id).title}</td>
              <td className="grid-owner">{t.owner || '待认领'}</td>
              <td className="grid-date">{t.due || t.raw || '未定日期'}</td>
              <td className="grid-state">
                <Tag code={t.status}>{status[t.status]}</Tag>
              </td>
              <td className="grid-risks">
                {overdue(t) || t.risks.length ? (
                  <span className="card-flags">
                    <TaskRisks task={t} late={overdue(t)} />
                  </span>
                ) : (
                  <span className="no-risk">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!tasks.length && <p className="lane-empty">暂无符合条件的任务</p>}
    </div>
  )
}

const taskStates = Object.keys(status) as Task['status'][]

function TaskLanes({ ms, show, tasks, overdue }: TaskListProps) {
  const save = useSave()
  const [showDone, setShowDone] = useState(
    () => tasks.length > 0 && tasks.every((t) => t.status === 'done'),
  )
  const lanes = taskStates.map((key) => ({ key, cards: tasks.filter((t) => t.status === key) }))
  const [mobileLane, selectLane] = useState<Task['status'] | null>(null)
  const activeLane = mobileLane ?? lanes.find((lane) => lane.cards.length)?.key ?? 'review'
  const [drag, setDrag] = useState<Task | null>(null)
  const move = (t: Task, to: Task['status']) => {
    if (to === t.status) return
    if (t.risks.length && to !== 'review') return show({ type: 'task', item: t })
    void save('/tasks/' + t.id + '/status', { version: t.version, status: to })
  }
  return (
    <>
      <div className="lane-switch" role="group" aria-label="任务状态">
        {lanes.map(({ key, cards }) => (
          <button
            key={key}
            className={key}
            aria-pressed={activeLane === key}
            onClick={() => selectLane(key)}
          >
            {status[key]} <b>{cards.length}</b>
          </button>
        ))}
      </div>
      <div className={'board' + (drag ? ' dragging' : '')}>
        {lanes.map(({ key, cards }) => (
          <section
            className={
              'lane ' + key + (cards.length ? '' : ' vacant') + (activeLane === key ? ' current' : '')
            }
            aria-label={status[key]}
            key={key}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              if (drag) move(drag, key)
              setDrag(null)
            }}
          >
            <h3>
              <i />
              {status[key]}
              <span>{cards.length}</span>
              {key === 'done' && cards.length > 0 && (
                <button
                  className="lane-toggle"
                  aria-expanded={showDone}
                  onClick={() => setShowDone(!showDone)}
                >
                  {showDone ? '折叠' : '展开'}
                </button>
              )}
            </h3>
            <div className="lane-list">
              {cards.map((t) => {
                const m = findMeeting(ms, t.meeting_id)
                return (
                  <article
                    key={t.id}
                    className="panel task-card"
                    draggable
                    onDragStart={(e) => {
                      setDrag(t)
                      e.dataTransfer.setData('text/plain', t.id)
                    }}
                    onDragEnd={() => setDrag(null)}
                  >
                    <button className="card-open" onClick={() => show({ type: 'task', item: t })}>
                      <span className="card-context">
                        <small title={m.title}>{shortTitle(m.title)}</small>
                        <span className="card-flags">
                          <TaskRisks task={t} late={overdue(t)} />
                          {t.reviewed ? (
                            <Tag code="done">人工已核对</Tag>
                          ) : (
                            t.commitment && <Tag code="violet">口头承诺</Tag>
                          )}
                        </span>
                      </span>
                      <span className="card-title" title={t.title}>
                        {t.title}
                      </span>
                    </button>
                    <div className="card-end">
                      <span className="card-owner" title={t.owner || '待认领'}>
                        {t.owner ? (
                          <>
                            <Avatar name={t.owner} />
                            <span>{t.owner}</span>
                          </>
                        ) : (
                          '待认领'
                        )}
                      </span>
                      <span className="card-date" title={t.due || t.raw || '未定日期'}>
                        <CalendarDays />
                        <span>{t.due || t.raw || '未定日期'}</span>
                      </span>
                      <Source m={m} ids={t.evidence} show={show} />
                    </div>
                  </article>
                )
              })}
              {!cards.length && <p className="lane-empty">{drag ? '拖到这里' : '暂无任务'}</p>}
            </div>
          </section>
        ))}
      </div>
    </>
  )
}

export function Decisions({ ms, show }: Props) {
  const [filter, set] = useState(''),
    [selected, choose] = useState('')
  const mid = ms.some((m) => m.id === selected) ? selected : ''
  const all = ms.filter((m) => !mid || mid === m.id).flatMap((m) => m.decisions)
  const list = all.filter((d) => !filter || d.status === filter)
  return (
    <>
      <div className="page-head">
        <div>
          <h1>决策记录</h1>
          <p>查看会议结论、待议问题及变更依据。</p>
        </div>
        <MeetingFilter ms={ms} mid={mid} set={choose} />
      </div>
      <div className="pills">
        {Object.entries({ '': '全部', ...states }).map(([key, label]) => (
          <button key={key} className={filter === key ? 'selected' : ''} onClick={() => set(key)}>
            {label} <b>{all.filter((d) => !key || key === d.status).length}</b>
          </button>
        ))}
      </div>
      <section className="panel report">
        <div className="decision-row global tab-row column-head">
          <span>决策内容与依据</span>
          <span>状态</span>
          <span>来源会议</span>
          <span>原文证据</span>
        </div>
        {list.map((d) => (
          <DecisionRow global key={d.id} d={d} m={findMeeting(ms, d.meeting_id)} show={show} />
        ))}
        {!list.length && <Empty>没有对应状态的记录</Empty>}
      </section>
    </>
  )
}
