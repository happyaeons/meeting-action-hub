import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Dialog } from 'radix-ui'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import {
  Search,
  X,
  Check,
  ChevronRight,
  FileText,
  BookOpenCheck,
  ListChecks,
  History,
  AlertCircle,
  CheckCircle2,
  ArrowUpRight,
} from 'lucide-react'
import { Button } from './components/ui/button'
import { AudioPlayer, TurnList } from './Player'
import { ModelSettings } from './ModelSettings'
import { ItemLinks, changedDeadline } from './ItemLinks'
import { PlanForm, Removal } from './MeetingControls'
import {
  findMeeting,
  findTurn,
  message,
  post,
  request,
  status,
  states,
  names,
  unique,
  useSave,
  useHealth,
  restartNotice,
  type Show,
  type Modal,
  type Meeting,
  type Task,
  type Decision,
} from './data'

function Evidence({ m, ids }: { m: Meeting; ids: string[] }) {
  const player = useRef<HTMLAudioElement>(null)
  const start = (findTurn(m, ids[0]).timestamp_ms || 0) / 1000
  const [time, set] = useState(start)
  return (
    <>
      <Link className="evidence-title" to={'/meetings/' + m.id}>
        {m.title}
        <ArrowUpRight />
      </Link>
      <p className="muted">
        突出显示 {ids.length} 条关联发言{m.audio ? '，点击时间戳即可回听。' : '，可上下滚动查看语境。'}
      </p>
      {m.audio && <AudioPlayer id={m.audio} audioRef={player} initial={start} onTime={set} />}
      <TurnList rows={m.rows} time={time} ids={ids} player={m.audio ? player : undefined} />
    </>
  )
}
function Changes({ id }: { id: string }) {
  const labels: Record<string, string> = {
    title: '事项',
    owner: '负责人',
    due: '期限',
    status: '状态',
    reviewed: '人工核对',
    excluded: '移出清单',
    exclusion_reason: '移出原因',
    commitment: '承诺人',
    candidate: '候选人',
    evidence: '发言依据',
    risks: '待核对',
    due_manual: '手动指定日期',
    raw: '原文日期',
    time_kind: '时间性质',
    note: '说明',
    cancelled: '已撤销',
    action_id: '行动安排',
    related_id: '跨会议关联',
    corrected_from: '更正前的期限',
  }
  const { data } = useQuery({
    queryKey: ['history', id],
    staleTime: 0,
    queryFn: () =>
      request<{ id: number; created: string; changes: Record<string, unknown[]> }[]>(
        '/items/' + id + '/history',
      ),
  })
  const display = (v: unknown) =>
    typeof v === 'boolean'
      ? v
        ? '是'
        : '否'
      : ({ ...status, ...states } as Record<string, string>)[String(v)] || String(v || '空')
  if (!data?.length) return null
  return (
    <details className="changes">
      <summary>
        <History />
        修改记录（{data.length}）
      </summary>
      {data.map((d) => (
        <div key={d.id}>
          <small>{new Date(d.created).toLocaleString('zh-CN')}</small>
          {Object.entries(d.changes)
            .filter(([k]) => k in labels)
            .map(([k, [a, b]]) => (
              <p key={k}>
                {labels[k]}　{display(a)} → {display(b)}
              </p>
            ))}
        </div>
      ))}
    </details>
  )
}
function Edit({ item, ms, show }: { item: Task | Decision; ms: Meeting[]; show: Show }) {
  const task = 'owner' in item ? item : null
  const m = findMeeting(ms, item.meeting_id)
  const [title, setTitle] = useState(item.title),
    [owner, setOwner] = useState(task?.owner || ''),
    [due, setDue] = useState(task?.due || ''),
    [state, setState] = useState<string>(item.status)
  const [ids, select] = useState(item.evidence)
  const [related, setRelated] = useState(item.related_id || '')
  const [action, setAction] = useState('action_id' in item ? item.action_id || '' : '')
  const [clear, setClear] = useState(false)
  const [reason, explain] = useState('')
  const [removing, remove] = useState(false)
  const [manual, setManual] = useState(!!task?.due_manual)
  const latest = [...m.actions, ...m.decisions].find((x) => x.id === item.id)
  const stale = latest?.version !== item.version
  const [busy, wait] = useState(false),
    save = useSave()
  const original = ids.map((id) => findTurn(m, id))
  const bad = original.some((r) => r.timestamp_ms == null || !r.speaker)
  const disabled = !!task && (!owner.trim() || !due || bad)
  const [time, setTime] = useState((original[0]?.timestamp_ms || 0) / 1000)
  const player = useRef<HTMLAudioElement>(null)
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault()
        wait(true)
        const version = item.version
        const confirm = (e.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'confirm'
        const patch = task
          ? {
              version,
              title,
              owner,
              due,
              confirm,
              ...(manual ? { due_manual: true } : {}),
              clear_commitment: clear,
              evidence: ids,
              status: disabled ? 'review' : confirm && state === 'review' ? 'todo' : state,
            }
          : { version, title, status: state, evidence: ids }
        const ok = await save((task ? '/action-items/' : '/decisions/') + item.id, {
          ...patch,
          ...(related !== (item.related_id || '') ? { related_id: related } : {}),
          ...(!task && state === 'decided' && action !== (('action_id' in item && item.action_id) || '')
            ? { action_id: action }
            : {}),
        })
        wait(false)
        if (ok) show(null)
      }}
    >
      <p className="muted">
        {m.title} · {m.date || '未填会议日期'}
      </p>
      {stale && (
        <div className="warn-line" role="alert">
          {latest ? (
            <div>
              已有新版本「{latest.title}」 ·{' '}
              {'owner' in latest
                ? [latest.owner, latest.due, status[latest.status]].join(' · ')
                : states[latest.status]}
              <button
                type="button"
                className="underline"
                onClick={() =>
                  show(
                    'owner' in latest ? { type: 'task', item: latest } : { type: 'decision', item: latest },
                  )
                }
              >
                载入最新内容
              </button>
            </div>
          ) : (
            '该条目已移出，请关闭后重新查看。'
          )}
        </div>
      )}
      <label className="field">
        {task ? '待办事项' : '决策内容'}
        <textarea
          required
          rows={2}
          maxLength={260}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      {task && (
        <div className="duo">
          <label className="field">
            负责人
            <input
              maxLength={50}
              placeholder="输入姓名"
              list="people"
              value={owner}
              onChange={(e) => setOwner(e.target.value)}
            />
            <datalist id="people">
              {unique([...names(m), task.candidate]).map((n) => (
                <option key={n} value={n} />
              ))}
            </datalist>
            {task.candidate && !task.owner && <small>候选人 · {task.candidate}</small>}
          </label>
          <label className="field">
            截止日期
            <input
              type="date"
              value={due}
              onChange={(e) => {
                setDue(e.target.value)
                setManual(true)
              }}
            />
            <small>
              {task.raw && '原话「' + task.raw + '」 · '}
              {manual ? '人工指定' : task.time_kind || '按原文推算'}
            </small>
          </label>
        </div>
      )}
      {task && task.raw && due && !task.due_manual && (
        <label className="fresh">
          <input
            type="checkbox"
            checked={manual}
            disabled={due !== task.due}
            onChange={(e) => setManual(e.target.checked)}
          />
          固定此日期，会议改期时保留
        </label>
      )}
      {task?.commitment && (
        <label className="fresh">
          <input type="checkbox" checked={clear} onChange={(e) => setClear(e.target.checked)} />
          撤去「{task.commitment}」的口头承诺标记
        </label>
      )}
      <label className="field">
        {task ? '任务状态' : '决策状态'}
        <select
          value={disabled ? 'review' : state}
          onChange={(e) => setState(e.target.value)}
          disabled={disabled}
        >
          {Object.entries(task ? status : states).map(([key, value]) => (
            <option key={key} value={key}>
              {value}
            </option>
          ))}
        </select>
      </label>
      {disabled && (
        <div className="warn-line">
          <AlertCircle />
          {bad
            ? '所选依据缺少姓名或有效时间戳。请重选依据，或从发言原文校订后重新提取。'
            : '补全负责人和截止日期后，任务可以转入待开始。'}
        </div>
      )}
      {task && task.risks.length > 0 && <p className="muted">当前待核对项 · {task.risks.join('、')}</p>}
      {task?.corrected_from && <p className="muted">{changedDeadline(task)}</p>}
      {item.note && <div className="muted">{item.note}</div>}
      <ItemLinks
        {...{ item, m, ms, related, setRelated, action, setAction }}
        decided={!task && state === 'decided'}
      />
      <details className="source-box">
        <summary>重选原文依据（已选 {ids.length} 条）</summary>
        <Picker m={m} ids={ids} select={select} />
      </details>
      <details className="source-box" open>
        <summary>发言依据 · {original.length} 条</summary>
        {m.audio && <AudioPlayer id={m.audio} audioRef={player} initial={time} onTime={setTime} />}
        <TurnList
          rows={[...original].sort((a, b) => a.sequence - b.sequence)}
          time={time}
          player={m.audio ? player : undefined}
        />
      </details>
      <Changes id={item.id} />
      <div className="footer-buttons">
        {removing && (
          <label className="field w-full">
            移出原因 <small>选填</small>
            <input maxLength={200} value={reason} onChange={(e) => explain(e.target.value)} />
          </label>
        )}
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="exclude"
          disabled={busy || stale}
          onClick={async () => {
            if (!removing) {
              remove(true)
              return
            }
            wait(true)
            if (
              await save((task ? '/action-items/' : '/decisions/') + item.id, {
                version: item.version,
                excluded: true,
                exclusion_reason: reason,
              })
            ) {
              show(null)
              toast('已移出，可在相应清单下方恢复')
            }
            wait(false)
          }}
        >
          {removing ? '确认移出' : task ? '移出待办' : '移出决策'}
        </Button>
        <Button variant="secondary" type="button" onClick={() => (removing ? remove(false) : show(null))}>
          取消
        </Button>
        {!removing && (
          <Button
            type="submit"
            value="save"
            variant={task && !disabled ? 'secondary' : 'default'}
            disabled={busy || stale || !title.trim() || !ids.length}
          >
            保存修改
          </Button>
        )}
        {task && !disabled && !removing && (
          <Button type="submit" value="confirm" disabled={busy || stale || !title.trim() || !ids.length}>
            <Check />
            确认并保存
          </Button>
        )}
      </div>
    </form>
  )
}
function Finder({ ms, show }: { ms: Meeting[]; show: Show }) {
  const [q, set] = useState('')
  const navigate = useNavigate()
  const has = (s: string) => s.toLowerCase().includes(q.trim().toLowerCase())
  const list = ms.flatMap((m) => [
    ...(has(m.title + m.project + m.summary + m.kind + m.date + m.start_time + m.attendees)
      ? [
          {
            title: m.title,
            kind: '会议',
            id: m.id,
            go: () => {
              show(null)
              navigate('/meetings/' + m.id)
            },
            Icon: FileText,
          },
        ]
      : []),
    ...(!q.trim()
      ? []
      : m.topics.flatMap((t, i) =>
          has(t.title + t.summary)
            ? [
                {
                  title: m.title + ' · ' + t.title,
                  kind: '议题',
                  id: m.id + 'T' + i,
                  go: () => show({ type: 'evidence', mid: m.id, ids: t.evidence }),
                  Icon: BookOpenCheck,
                },
              ]
            : [],
        )),
    ...(!q.trim()
      ? []
      : m.actions
          .filter((a) =>
            has(
              a.title + a.owner + a.candidate + a.commitment + a.raw + a.due + a.note + a.risks.join(' '),
            ),
          )
          .map((a) => ({
            title: a.title,
            kind: '待办',
            id: a.id,
            go: () => show({ type: 'task', item: a }),
            Icon: ListChecks,
          }))),
    ...(!q.trim()
      ? []
      : m.decisions
          .filter((d) => has(d.title + d.note))
          .map((d) => ({
            title: d.title,
            kind: '决策',
            id: d.id,
            go: () => show({ type: 'decision', item: d }),
            Icon: BookOpenCheck,
          }))),
    ...(!q.trim()
      ? []
      : m.rows
          .filter((r) => has([r.id, r.speaker, r.timestamp, r.text].join(' ')))
          .map((r) => ({
            title: [m.title, r.timestamp, r.speaker, r.text].filter(Boolean).join(' · '),
            kind: '发言',
            id: m.id + r.id,
            go: () => show({ type: 'evidence', mid: m.id, ids: [r.id] }),
            Icon: FileText,
          }))),
  ])
  return (
    <>
      <label className="filter-search">
        <Search />
        <input
          autoFocus
          placeholder="搜索会议、发言、待办或决策"
          value={q}
          onChange={(e) => set(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') list[0]?.go()
          }}
        />
      </label>
      <div className="results">
        {list.map((x) => (
          <button key={x.id} onClick={x.go}>
            <x.Icon />
            <span>{x.title}</span>
            <small>{x.kind}</small>
            <ChevronRight />
          </button>
        ))}
        {!list.length && <p className="empty">没有匹配结果</p>}
      </div>
    </>
  )
}
function Info({ help }: { help: boolean }) {
  const { data } = useHealth()
  return help ? (
    <div className="tips">
      <h3>01　导入会议</h3>
      <p>拖入录音进行本地转写，或粘贴带说话人和时间戳的文字。上传多场会议的工作簿后可单选或批量导入。</p>
      <h3>02　校对原话</h3>
      <p>点击时间戳回听，核对姓名、数字和日期。自行填写会议发生日期，系统据此换算相对时间。</p>
      <h3>03　落实行动</h3>
      <p>点待办修改负责人和截止日期。用看板跟进进度，在会议详情页导出 Markdown 纪要或待办 CSV。</p>
      <h3>04　管理会议</h3>
      <p>
        从会议排期提前安排会议，结束后补录音或文字。用图钉置顶。更多操作中可以改期或删除，删除后可从会议纪要页的回收站恢复。
      </p>
      <h3>05　准备下次会议</h3>
      <p>
        在会议详情点击「准备下次会议」，核对未完成待办和待定决策。安排下一次会议时，确认关联的会议即可继续跟进。
      </p>
    </div>
  ) : (
    <div className="tips">
      <h3>
        <CheckCircle2 /> 数据保存在本机
      </h3>
      <p>
        会议使用本地 SQLite 数据库。生成纪要后会保留回听副本。未保存的临时录音在 24
        小时后的下次启动或转写时清理。
      </p>
      <h3>录音转写 · {data?.audio ? '已就绪' : '模型未就绪'}</h3>
      <p>SenseVoice 和说话人分离模型在本机运行。重叠发言、专有名词和人名需要人工核对。</p>
      <ModelSettings health={data} />
      <h3>纪要提取 · 本地规则 {data?.rules}</h3>
      <p>
        本地分析按关键词和上下文识别中文会议，可能漏提或误判。
        {data?.deepagents
          ? data.models?.length
            ? `DeepAgents 默认请求 ${data.models[0]}。可在新建和校订时换模型，生成后在会议详情查看实际模型和用量。`
            : restartNotice
          : '如需 DeepAgents，请在后端配置 LLM_MODEL 与 OPENAI_API_KEY 后重启。'}
      </p>
    </div>
  )
}
export function Dialogs({ modal, ms, show }: { modal: Modal; ms: Meeting[]; show: Show }) {
  const mid = 'item' in modal ? modal.item.meeting_id : 'mid' in modal ? modal.mid : ''
  if (mid && !ms.some((m) => m.id === mid)) return null
  const title = {
    plan: modal.type === 'plan' && modal.meeting ? '编辑会议与排期' : '安排会议',
    remove: modal.type === 'remove' && 'deleted_at' in modal.meeting ? '永久删除会议？' : '删除会议？',
    manual: modal.type === 'manual' && modal.decision ? '补录决策' : '补录待办',
    task: '核对待办',
    decision: '核对决策',
    search: '搜索工作区',
    evidence: '原文证据',
    help: '使用帮助',
    settings: '本地工作区',
  }[modal.type]
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) show(null)
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content className={'dialog ' + modal.type} aria-describedby={undefined}>
          <div className="dialog-head">
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close className="tool" aria-label="关闭">
              <X />
            </Dialog.Close>
          </div>
          {modal.type === 'plan' ? (
            <PlanForm modal={modal} ms={ms} show={show} />
          ) : modal.type === 'remove' ? (
            <Removal m={modal.meeting} show={show} />
          ) : modal.type === 'manual' ? (
            <Manual decision={modal.decision} m={findMeeting(ms, modal.mid)} show={show} />
          ) : 'item' in modal ? (
            <Edit item={modal.item} ms={ms} show={show} />
          ) : modal.type === 'search' ? (
            <Finder ms={ms} show={show} />
          ) : modal.type === 'evidence' ? (
            <Evidence m={findMeeting(ms, modal.mid)} ids={modal.ids} />
          ) : (
            <Info help={modal.type === 'help'} />
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function Manual({ m, show, decision }: { m: Meeting; show: Show; decision?: boolean }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [ids, select] = useState<string[]>([])
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault()
        const values = Object.fromEntries(new FormData(e.currentTarget))
        setBusy(true)
        try {
          await request(
            '/meetings/' + m.id + (decision ? '/decisions' : '/action-items'),
            post({ ...values, evidence: ids }),
          )
          await Promise.all(['meetings', 'prepare'].map((key) => qc.invalidateQueries({ queryKey: [key] })))
          toast.success(decision ? '已添加决策' : '已添加待办')
          show(null)
        } catch (e) {
          toast.error(message(e))
          setBusy(false)
        }
      }}
    >
      <p className="muted">{m.title}</p>
      <label className="field">
        {decision ? '决策内容' : '待办事项'}
        <input
          name="title"
          required
          maxLength={260}
          placeholder={decision ? '填写结论或待议内容' : '写下需要完成的工作'}
        />
      </label>
      {decision ? (
        <label className="field">
          决策状态
          <select name="status" defaultValue="under_discussion">
            {Object.entries(states).map(([key, value]) => (
              <option key={key} value={key}>
                {value}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <div className="duo">
          <label className="field">
            负责人
            <input name="owner" list="people" placeholder="可留空" maxLength={50} />
            <datalist id="people">
              {names(m).map((n) => (
                <option key={n} value={n} />
              ))}
            </datalist>
          </label>
          <label className="field">
            截止日期
            <input name="due" type="date" />
          </label>
        </div>
      )}
      <p className="field">选择原文依据（已选 {ids.length} 条）</p>
      <Picker m={m} ids={ids} select={select} />
      <div className="footer-buttons">
        <Button variant="secondary" type="button" onClick={() => show(null)}>
          取消
        </Button>
        <Button disabled={busy || !ids.length} type="submit">
          {decision ? '保存决策' : '保存待办'}
        </Button>
      </div>
    </form>
  )
}
function Picker({ m, ids, select }: { m: Meeting; ids: string[]; select: (items: string[]) => void }) {
  const [q, set] = useState('')
  return (
    <>
      <label className="field">
        <input
          type="search"
          aria-label="筛选发言依据"
          placeholder="搜索编号、说话人或原话"
          value={q}
          onChange={(e) => set(e.target.value)}
        />
      </label>
      <div className="choices">
        {m.rows
          .filter((r) =>
            [r.id, r.timestamp, r.speaker, r.text].join(' ').toLowerCase().includes(q.trim().toLowerCase()),
          )
          .map((r) => (
            <label key={r.id}>
              <input
                type="checkbox"
                checked={ids.includes(r.id)}
                disabled={ids.length >= 100 && !ids.includes(r.id)}
                onChange={(e) =>
                  select(e.target.checked ? [...ids, r.id] : ids.filter((id) => id !== r.id))
                }
              />
              <div>
                <small>
                  {r.id}　{r.timestamp}　{r.speaker}
                </small>
                <p>{r.text}</p>
              </div>
            </label>
          ))}
      </div>
    </>
  )
}
