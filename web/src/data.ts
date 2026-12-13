import { useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

export const API = '/api/v1'
export const status = { review: '待确认', todo: '待开始', doing: '进行中', done: '已完成' }
export const states = {
  decided: '已决定',
  under_discussion: '讨论中',
  proposed: '提议',
  rejected: '已否决',
  superseded: '被替代',
}
export const kinds = ['产品评审', '周会', '客户复盘', '其他']
export type Turn = {
  id: string
  timestamp: string
  timestamp_ms: number | null
  speaker: string
  text: string
  sequence: number
  source_sheet?: string
  source_row?: number
  source_order?: number
}
export type Fact = {
  id: string
  meeting_id: string
  title: string
  version: number
  reviewed: boolean
  related_id?: string
  exclusion_reason?: string
  note: string
  evidence: string[]
}
export type Task = Fact & {
  owner: string
  raw: string
  due: string
  candidate: string
  commitment: string
  risks: string[]
  corrected_from?: string
  due_manual?: boolean
  time_kind?: string
  status: keyof typeof status
}
export type Decision = Fact & { status: keyof typeof states; action_id?: string }
export type ImportData = {
  title: string
  date: string
  kind: string
  attendees: string
  rows: Turn[]
  text: string
  project?: string
  start_time?: string
  end_time?: string
}
export type ModelCall = {
  elapsed_ms?: number
  model: string | null
  request_id: string | null
  input_tokens: number | null
  output_tokens: number | null
  total_tokens: number | null
  status: number
}
export type Meeting = Omit<ImportData, 'text'> & {
  id: string
  planned: boolean
  pinned: boolean
  pinned_at: string
  version: number
  created: string
  start_time: string
  end_time: string
  audio: string
  engine: string
  model_usage?: {
    requested_model: string
    provider?: string
    model_option?: string
    calls: ModelCall[]
  } | null
  summary: string
  topics: { title: string; summary: string; evidence: string[] }[]
  actions: Task[]
  excluded: Task[]
  decisions: Decision[]
  excluded_decisions: Decision[]
  project: string
  previous: string
  family: string
  legacy: boolean
  sample: number
  versions: { id: string; active: number; title: string; created: string; rules: string }[]
}
export type Trashed = Pick<
  Meeting,
  'id' | 'title' | 'date' | 'start_time' | 'end_time' | 'version' | 'kind'
> & { deleted_at: string }
export type Health = {
  audio: boolean
  text_only?: boolean
  sample_workbook?: boolean
  sample_audio?: boolean
  deepagents: boolean
  models?: string[]
  profiles?: Record<string, { provider: string; model: string; local: boolean }>
  rules?: string
}
export const restartNotice =
  '当前服务版本较旧。请重新运行「用GPT启动.command」，在新页面选择模型并记录用量。'
export type Stage = {
  stage: string
  workers?: Record<string, 'running' | 'done' | 'error'>
  percent?: number
  row?: Turn
  message?: string
  result?: unknown
}
export type Modal =
  | {
      type: 'plan'
      meeting?: Meeting
      previous?: Meeting
      day?: string
      preset?: { project?: string; title: string; kind: string; start_time: string; end_time: string }
    }
  | { type: 'remove'; meeting: Meeting | Trashed }
  | { type: 'manual'; mid: string; decision?: boolean }
  | { type: 'task'; item: Task }
  | { type: 'decision'; item: Decision }
  | { type: 'evidence'; mid: string; ids: string[] }
  | { type: 'search' | 'help' | 'settings' }
export type Show = (modal: Modal | null) => void
export const findTurn = (m: Meeting, id: string) => m.rows.find((r) => r.id === id)!
export const post = (data: unknown, method = 'POST'): RequestInit => ({
  method,
  body: JSON.stringify(data),
  headers: { 'Content-Type': 'application/json' },
})
export function form(file: File, speakers = 0) {
  const b = new FormData()
  b.append('file', file)
  b.append('speakers', String(speakers))
  return { method: 'POST', body: b }
}
async function response(path: string, options?: RequestInit) {
  const r = await fetch(API + path, options)
  if (!r.ok) throw Error((await r.json().catch(() => null))?.detail || '请求失败，请稍后重试')
  return r
}
export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  return (await response(path, options)).json()
}
export async function stream<T>(
  path: string,
  options: RequestInit,
  onEvent: (s: Stage) => void,
): Promise<T> {
  const r = await response(path, options)
  const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  while (true) {
    const chunk = await reader.read()
    if (chunk.done) break
    buffer += chunk.value
    const lines = buffer.split('\n')
    buffer = lines.pop()!
    for (const line of lines) {
      const s: Stage = JSON.parse(line)
      if (s.stage === 'error') throw Error(s.message)
      if (s.stage === 'complete') return s.result as T
      onEvent(s)
    }
  }
  throw Error('连接中断，请重试')
}
export function useData() {
  return useQuery({ queryKey: ['meetings'], queryFn: () => request<Meeting[]>('/meetings') })
}
export function useHealth() {
  return useQuery({ queryKey: ['health'], queryFn: () => request<Health>('/health') })
}
export function useSave() {
  const qc = useQueryClient()
  return async (path: string, values: object) => {
    try {
      await request(path, post(values, 'PATCH'))
      await Promise.all(
        ['meetings', 'history', 'prepare'].map((key) => qc.invalidateQueries({ queryKey: [key] })),
      )
      toast.success('修改已保存')
      return true
    } catch (e) {
      toast.error(message(e))
      await qc.invalidateQueries({ queryKey: ['meetings'] })
      return false
    }
  }
}
export function message(err: unknown) {
  return err instanceof Error && !/^(Failed to fetch|Load failed|NetworkError)/.test(err.message)
    ? err.message
    : '连接失败，请确认本机服务正在运行'
}
export const duration = (sec: number) =>
  Number.isFinite(sec)
    ? [Math.floor(sec / 60), Math.floor(sec % 60)].map((n) => String(n).padStart(2, '0')).join(':')
    : '00:00'
export const dateText = (d: string) => (d ? d.replaceAll('-', '.') : '未填日期')
export const taskRisk = (a: Task) => a.risks[0] || '待确认'
export const unique = (a: string[]) => Array.from(new Set(a.filter(Boolean)))
export const names = (m: { rows: Turn[] }) => unique(m.rows.map((r) => r.speaker))
export const shortTitle = (s: string) => s.split(/[：:]/).at(-1) || s
export const allTasks = (ms: Meeting[]) => ms.flatMap((m) => m.actions)
export const findMeeting = (ms: Meeting[], mid: string) => ms.find((m) => m.id === mid)!

export const serialize = (rows: Turn[]) =>
  rows
    .map(
      (r) =>
        (r.timestamp ? '[' + r.timestamp + '] ' : '') +
        (r.speaker.trim() ? r.speaker.trim() + '：' : '') +
        r.text.replaceAll('\n', ' '),
    )
    .join('\n')

export function downloadTranscript(title: string, contents: string, partial = false) {
  const url = URL.createObjectURL(new Blob(['\uFEFF', contents], { type: 'text/plain;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = (title.trim() || '会议') + (partial ? '-部分转写.txt' : '-转写.txt')
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}

export function voiceCount(people: string[]) {
  if (!people.length) return '未署名'
  return people.length + (people.some((n) => /^说话人\s*\d+$/.test(n)) ? ' 个标签' : ' 人')
}
