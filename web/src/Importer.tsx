import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import {
  AudioLines,
  ClipboardPaste,
  FileUp,
  FileText,
  UploadCloud,
  ShieldCheck,
  ChevronRight,
  Check,
  LoaderCircle,
  WandSparkles,
  AlertTriangle,
  Replace,
  Users,
  Download,
  CalendarPlus,
} from 'lucide-react'
import { toast } from 'sonner'
import { modelLabel, WorkerProgress, confirmAnalysis } from './ModelSettings'
import { Button } from './components/ui/button'
import { AudioPlayer, TurnList } from './Player'
import { formats } from './Pages'
import { WorkbookColumns, type Mapping } from './WorkbookColumns'
import {
  API,
  form,
  post,
  request,
  stream,
  kinds,
  names,
  message,
  restartNotice,
  type Health,
  type Turn,
  type Stage,
  type ImportData,
  type Meeting,
  type Show,
  downloadTranscript,
  serialize,
  voiceCount,
} from './data'

const progress: Record<string, string> = {
  upload: '正在读取文件',
  queued: '正在等待上一段录音处理完成',
  decode: '正在解码录音',
  voices: '正在区分说话人',
  recognize: '正在转写语音',
  audio_save: '正在保存可回听音频',
  parse: '正在解析发言',
  agents: '正在调用 DeepAgents 分析转写',
  topics: '正在整理议题',
  decisions: '正在核对决策',
  actions: '正在提取待办',
  validate: '正在校验证据',
  save: '正在保存纪要',
}
function stampMs(value: string) {
  const ts = value.replaceAll('：', ':').replace(',', '.')
  if (!/^(?:\d{1,3}:)?\d{1,3}:[0-5]\d(?:\.\d{1,3})?$/.test(ts)) return null
  const parts = ts.split(':').map(Number)
  if (parts.length === 3 && parts[1] >= 60) return null
  return Math.round(parts.reduce((sum, v) => 60 * sum + v, 0) * 1000)
}
const example =
  '[00:05] 张三：这次决定采用第二套方案。\n[00:12] 小李：我来整理客户反馈，周五前交。\n[00:19] 张三：定价还要再讨论。'
function sourceWarnings(rows: Turn[], pasted: string) {
  const lineNumbers = pasted.split(/\r\n?|\n/).flatMap((line, i) => (line.trim() ? [i + 1] : []))
  return rows.flatMap((row, i) => {
    const issues = []
    if (!row.timestamp) issues.push('缺少时间戳')
    else if (row.timestamp_ms == null) issues.push('时间戳 ' + row.timestamp + ' 无效')
    if (!row.speaker) issues.push('缺少说话人')
    return issues.length ? ['第 ' + (lineNumbers[i] ?? row.sequence) + ' 行' + issues.join('，')] : []
  })
}

export function Importer({
  initial,
  saved,
  plan,
  show,
  clear,
  health,
}: {
  initial: File | null
  saved?: Meeting
  plan?: Meeting
  show: Show
  clear: () => void
  health: Health
}) {
  const [params] = useSearchParams()
  const [appointment] = useState(plan)
  // The target belongs to this editing session, not to a particular file or input tab.
  const [revision] = useState(saved)
  const target = appointment ?? revision
  const [fresh, rerun] = useState(false)
  const [sample, demo] = useState(false)
  const [mode, choose] = useState<'audio' | 'text' | 'file'>(
    params.get('input') === 'text'
      ? 'text'
      : health.text_only || (params.get('input') === 'file' && !initial)
        ? 'file'
        : 'audio',
  )
  const [title, name] = useState(appointment?.title || ''),
    [project, setProject] = useState(appointment?.project || saved?.project || ''),
    [date, day] = useState(appointment?.date || ''),
    [kind, type] = useState(appointment?.kind || '其他'),
    [startTime, setStartTime] = useState(appointment?.start_time || saved?.start_time || ''),
    [endTime, setEndTime] = useState(appointment?.end_time || saved?.end_time || '')
  const invalidTime =
    endTime && (!startTime || endTime <= startTime)
      ? '结束时间须晚于当天的开始时间。'
      : startTime && !date
        ? '请同时填写会议日期。'
        : appointment && !startTime
          ? '请保留会议开始时间。'
          : ''
  const [audio, setAudio] = useState(''),
    [speakers, count] = useState(0),
    [time, setTime] = useState(0)
  const [text, write] = useState(''),
    [rows, setRows] = useState<Turn[]>([]),
    [fileName, setFileName] = useState('')
  const [data, sheets] = useState<ImportData[]>([]),
    [index, setIndex] = useState(0)
  const [workbook, setWorkbook] = useState<File | null>(null)
  const [excluded, setExcluded] = useState<number[]>([])
  const [batchResults, setBatchResults] = useState<{ title: string; status: string; id?: string }[]>([])
  const [batching, setBatching] = useState(false)
  const [busy, setBusy] = useState<Stage | null>(null),
    [error, setError] = useState(''),
    [previewError, warn] = useState('')
  const [drag, hover] = useState(false)
  const models = health.models ?? []
  const preset = useLocation().state?.analysisModel
  const [engine, setEngine] = useState(revision && preset ? 'deepagents' : 'local')
  const [modelId, setModel] = useState<string>(() => {
    if (revision && preset) return preset
    const previous = revision?.model_usage?.model_option || revision?.model_usage?.requested_model
    return previous && models.includes(previous) ? previous : (models[0] ?? '')
  })
  const modelReady = engine === 'local' || models.includes(modelId)
  const analysis = { engine, model_id: engine === 'deepagents' ? modelId : undefined }
  const navigate = useNavigate(),
    qc = useQueryClient()
  const player = useRef<HTMLAudioElement>(null),
    picker = useRef<HTMLInputElement>(null),
    ran = useRef(false)
  const [renames, setRenames] = useState<Record<string, string>>({})
  const people = useMemo(() => names({ rows }), [rows])
  const issues = useMemo(() => sourceWarnings(rows, mode === 'text' ? text : ''), [rows, mode, text])
  const isAudio = mode === 'audio'
  const current = useMemo(() => (mode === 'text' ? text : serialize(rows)), [rows, mode, text])
  const [parsed, ready] = useState('')
  const snapshot = () => ({
    title,
    project,
    date,
    kind,
    startTime,
    endTime,
    fresh,
    sample,
    audio,
    text,
    rows,
    fileName,
    data,
    index,
    renames,
    speakers,
  })
  const drafts = useRef<Partial<Record<typeof mode, ReturnType<typeof snapshot>>>>({})
  const pending = useRef<AbortController | null>(null)
  useEffect(
    () => () => {
      pending.current?.abort()
    },
    [],
  )
  const overLimit = rows.length > 2500 || current.length > 160000
  const receiving = isAudio && !!busy && !audio
  useEffect(() => {
    if (
      !busy &&
      !current.trim() &&
      !Object.values(drafts.current).some((d) => d.rows.length || d.text.trim())
    )
      return
    function unload(e: BeforeUnloadEvent) {
      e.preventDefault()
      e.returnValue = true
    }
    function leaving(e: MouseEvent) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || !(e.target instanceof Element)) return
      const link = e.target.closest('a[href]')
      if (!link || link.hasAttribute('download') || link.getAttribute('target') === '_blank') return
      if (
        !window.confirm(
          receiving
            ? '录音还在转写。离开后会丢失本页的转写进度，确定离开吗？'
            : '离开后本页尚未保存的草稿会丢失，确定离开吗？',
        )
      ) {
        e.preventDefault()
        e.stopPropagation()
      }
    }
    window.addEventListener('beforeunload', unload)
    document.addEventListener('click', leaving, true)
    return () => {
      window.removeEventListener('beforeunload', unload)
      document.removeEventListener('click', leaving, true)
    }
  }, [mode, receiving, !!busy, !!current.trim()])
  useEffect(() => {
    if (mode !== 'text') return
    warn('')
    if (!text.trim()) {
      setRows([])
      ready('')
      return
    }
    const controller = new AbortController()
    const delay = setTimeout(
      () =>
        request<Turn[]>('/preview', { ...post({ text }), signal: controller.signal })
          .then((r) => {
            setRows(r)
            ready(text)
          })
          .catch((e) => {
            if (!controller.signal.aborted) {
              setRows([])
              warn(message(e))
            }
          }),
      200,
    )
    return () => {
      controller.abort()
      clearTimeout(delay)
    }
  }, [text, mode])
  useEffect(() => {
    if (!ran.current && saved && !initial) {
      ran.current = true
      name(saved.title)
      day(saved.date)
      type(saved.kind)
      rerun(true)
      setRows(saved.rows)
      if (saved.audio) {
        setAudio(saved.audio)
        setFileName(saved.title)
      } else if (saved.rows.some((r) => r.source_sheet)) {
        choose('file')
        setFileName(saved.title)
      } else {
        choose('text')
        write(serialize(saved.rows))
      }
    }
    if (!ran.current && initial) {
      ran.current = true
      clear()
      void load(initial)
    }
  }, [initial])
  function reset() {
    setAudio('')
    setTime(0)
    rerun(false)
    if (sample) {
      name('')
      day('')
      demo(false)
    }
    sheets([])
    setIndex(0)
    setError('')
    warn('')
    setRows([])
    setFileName('')
    setRenames({})
    ready('')
  }
  function swap(next: typeof mode) {
    if (mode === next) return
    if (busy) return
    drafts.current[mode] = snapshot()
    reset()
    choose(next)
    restore(drafts.current[next])
  }
  function restore(d?: ReturnType<typeof snapshot>) {
    name(d?.title ?? target?.title ?? '')
    day(d?.date ?? target?.date ?? '')
    type(d?.kind ?? target?.kind ?? '其他')
    setProject(d?.project ?? target?.project ?? '')
    setStartTime(d?.startTime ?? target?.start_time ?? '')
    setEndTime(d?.endTime ?? target?.end_time ?? '')
    write(d?.text || '')
    setRows(d?.rows || [])
    count(d?.speakers || 0)
    setAudio(d?.audio || '')
    setFileName(d?.fileName || '')
    sheets(d?.data || [])
    setIndex(d?.index || 0)
    demo(d?.sample || false)
    rerun(d?.fresh || false)
    setRenames(d?.renames || {})
  }
  function editAsText() {
    if (drafts.current.text?.text && !window.confirm('文字页已有草稿，确认用当前转写替换吗？')) return
    const content = serialize(withNames())
    drafts.current[mode] = snapshot()
    choose('text')
    write(content)
    setAudio('')
    setError('')
    setRenames({})
    setFileName('')
    sheets([])
    setIndex(0)
    ready('')
  }
  function useSheet(d: ImportData, i: number, initialLoad = false) {
    if (!initialLoad)
      sheets(
        data.map((sheet, j) => {
          if (j !== index) return sheet
          if (target) return { ...sheet, rows }
          return { ...sheet, rows, title, date, kind, start_time: startTime, end_time: endTime, project }
        }),
      )
    setIndex(i)
    if (!target) {
      setProject(d.project ?? '')
      setStartTime(d.start_time ?? '')
      setEndTime(d.end_time ?? '')
      name(d.title)
      day(d.date)
      type(d.kind)
    }
    setRows(d.rows)
  }
  const offerAudio = isAudio && health.audio && health.sample_audio
  async function loadDemo() {
    try {
      const controller = new AbortController()
      pending.current = controller
      setBusy({ stage: 'upload' })
      const r = await fetch(API + (offerAudio ? '/sample.mp3' : '/sample.xlsx'), {
        signal: controller.signal,
      })
      if (!r.ok) throw Error('示例文件暂不可用')
      const file = new File([await r.blob()], offerAudio ? '双人会议_合成示例.mp3' : 'demo.xlsx')
      setBusy(null)
      await load(file, !!offerAudio)
    } catch (e) {
      setBusy(null)
      setError(message(e))
    }
  }
  async function load(file: File, example = false, mapping?: Mapping) {
    if (busy) return
    const transcript = /\.(txt|md|xlsx)$/i.test(file.name)
    if (!transcript && !formats.split(',').some((x) => file.name.toLowerCase().endsWith(x))) {
      setError('请选择录音文件或 TXT、MD、XLSX 转写文件')
      return
    }
    if (file.size > (transcript ? 6 : 256) * 1024 * 1024) {
      setError('文件过大，请拆分后上传')
      return
    }
    if (!transcript && !health.audio) {
      setBusy(null)
      setError('本地语音模型未就绪，请检查服务配置')
      return
    }
    const next = transcript ? 'file' : 'audio'
    const backup = next === mode ? snapshot() : drafts.current[next]
    if (backup?.rows.length && !window.confirm('成功读取后将替换当前文件及其草稿，继续吗？')) {
      setBusy(null)
      return
    }
    if (transcript) setWorkbook(/\.xlsx$/i.test(file.name) ? file : null)
    if (next !== mode) drafts.current[mode] = snapshot()
    const controller = new AbortController()
    pending.current = controller
    reset()
    choose(next)
    write('')
    setFileName(file.name)
    const initTitle = file.name.replace(/\.[^.]+$/, '')
    if (!transcript) {
      if (target)
        restore({
          ...snapshot(),
          rows: [],
          text: '',
          data: [],
          index: 0,
          renames: {},
          audio: '',
          fileName: file.name,
          title: target.title,
          date: target.date,
          kind: target.kind,
          startTime: target.start_time,
          endTime: target.end_time,
          project: target.project,
        })
      else if (example) {
        demo(true)
        day('2026-12-09')
        name('产品上线计划 · 合成录音示例')
        setProject('')
        type('其他')
        setStartTime('')
        setEndTime('')
      } else if (!backup?.title || backup?.fileName) {
        name(initTitle.slice(0, 120))
        if (backup?.fileName || mode !== next) {
          day('')
          setProject('')
          type('其他')
          setStartTime('')
          setEndTime('')
        }
      } else if (mode !== next) {
        restore({ ...backup, fileName: file.name })
      }
    }
    setBusy({ stage: 'upload', percent: 1 })
    try {
      if (transcript) {
        const upload = form(file)
        if (mapping) upload.body.append('mapping', JSON.stringify(mapping))
        const list = await request<ImportData[]>('/import', { ...upload, signal: controller.signal })
        setExcluded([])
        setBatchResults([])
        sheets(list)
        useSheet(list[0], 0, true)
      } else {
        const res = await stream<{ audio: string; rows: Turn[] }>(
          '/transcribe',
          { ...form(file, speakers), signal: controller.signal },
          (s) => {
            setBusy(s)
            if (s.row) setRows((prev) => [...prev, s.row!])
          },
        )
        setRows(res.rows)
        setAudio(res.audio)
      }
    } catch (e) {
      if (controller.signal.aborted) {
        if (backup?.rows.length) restore(backup)
        setError(
          backup?.rows.length
            ? '已停止转写，已恢复原草稿。'
            : '已停止转写。已识别的部分可以下载或继续编辑。',
        )
        return
      }
      if (backup?.rows.length || transcript) restore(backup)
      setError(message(e) + (backup?.rows.length ? '，已恢复原草稿' : ''))
    } finally {
      setBusy(null)
    }
  }
  const change = useCallback((i: number, key: 'speaker' | 'text' | 'timestamp', val: string) => {
    setRows((prev) =>
      prev.map((r, j) =>
        i === j ? { ...r, [key]: val, ...(key === 'timestamp' ? { timestamp_ms: stampMs(val) } : {}) } : r,
      ),
    )
  }, [])
  function withNames() {
    return rows.map((r) => ({ ...r, speaker: renames[r.speaker]?.trim() || r.speaker }))
  }
  function downloadText() {
    const contents = mode === 'text' ? text : serialize(withNames())
    downloadTranscript(title, contents, isAudio && !audio)
  }
  function rename() {
    setRows(withNames())
    setRenames({})
  }
  async function generate() {
    if (!title.trim()) {
      setError('请填写会议标题')
      return
    }
    if (!current.trim() || !rows.length) {
      setError('请先导入会议录音或文字')
      return
    }
    if (rows.some((r) => !r.text.trim())) {
      setError('存在空白发言，请先补充文字')
      return
    }
    if (engine === 'deepagents' && !confirmAnalysis(health, modelId, 1)) return
    const finalRows = withNames().map((r) => ({ ...r, text: r.text.replace(/[\r\n]+/g, ' ') }))
    const controller = new AbortController()
    pending.current = controller
    setError('')
    setBusy({ stage: 'parse' })
    try {
      const result = await stream<{ id: string; existing: boolean }>(
        '/meetings',
        {
          ...post({
            title,
            project,
            revision_of: revision?.id,
            revision_version: revision?.version,
            rows: mode === 'text' ? undefined : finalRows,
            date,
            kind,
            start_time: startTime,
            end_time: endTime,
            schedule_id: appointment?.id,
            schedule_version: appointment?.version,
            ...analysis,
            fresh,
            text: mode === 'text' ? text : serialize(finalRows),
            attendees: appointment?.attendees || revision?.attendees || data[index]?.attendees || '',
            audio,
          }),
          signal: controller.signal,
        },
        setBusy,
      )
      await qc.invalidateQueries({ queryKey: ['meetings'] })
      if (controller.signal.aborted) return
      toast.success(result.existing ? '这场会议已导入，已打开现有纪要' : '会议纪要已生成')
      navigate('/meetings/' + result.id)
    } catch (e) {
      setError(message(e))
      setBusy(null)
    }
  }
  const canBatch = mode === 'file' && data.length > 1 && !target
  const batchSize = data.length - excluded.length
  const sheetTitle = (i: number) =>
    (i === index && !target ? title : data[i].title).trim() || `第 ${i + 1} 场会议`

  async function generateBatch() {
    if (engine === 'deepagents' && !confirmAnalysis(health, modelId, batchSize)) return
    const controller = new AbortController()
    pending.current = controller
    setError('')
    setBatchResults([])
    setBatching(true)
    setBusy({ stage: 'parse' })
    try {
      for (const [i, draft] of data.entries()) {
        if (controller.signal.aborted) break
        if (excluded.includes(i)) continue
        const meeting =
          i === index
            ? {
                ...draft,
                title,
                date,
                kind,
                project,
                start_time: startTime,
                end_time: endTime,
                rows: withNames(),
              }
            : draft
        const finalRows = meeting.rows.map((r) => ({ ...r, text: r.text.replace(/[\r\n]+/g, ' ') }))
        try {
          if (!meeting.title.trim()) throw new Error('请填写会议标题')
          if (finalRows.some((r) => !r.text.trim())) throw new Error('请补充空白发言')
          const result = await stream<{ id: string; existing: boolean }>(
            '/meetings',
            {
              ...post({
                title: meeting.title,
                date: meeting.date,
                kind: meeting.kind,
                attendees: meeting.attendees,
                project: meeting.project,
                start_time: meeting.start_time,
                end_time: meeting.end_time,
                rows: finalRows,
                text: serialize(finalRows),
                ...analysis,
              }),
              signal: controller.signal,
            },
            setBusy,
          )
          setBatchResults((previous) => [
            ...previous,
            {
              title: meeting.title,
              status: result.existing ? '已存在' : '已生成',
              id: result.id,
            },
          ])
        } catch (e) {
          if (controller.signal.aborted) break
          setBatchResults((previous) => [...previous, { title: sheetTitle(i), status: message(e) }])
        }
      }
    } finally {
      await qc.invalidateQueries({ queryKey: ['meetings'] })
      setBatching(false)
      setBusy(null)
    }
  }
  const canGenerate =
    !busy &&
    modelReady &&
    !overLimit &&
    !invalidTime &&
    !!rows.length &&
    !!title.trim() &&
    (mode !== 'text' || parsed === text) &&
    (!isAudio || !!audio)
  if ((params.get('plan') && !appointment) || (params.get('review') && !saved && !revision))
    return (
      <div className="empty">
        这场会议已生成纪要或已移除。<Link to="/meetings">返回会议纪要</Link>
      </div>
    )
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{appointment ? '补录会议内容' : revision ? '校订会议转写' : '新建会议纪要'}</h1>
          <p>
            {appointment
              ? '生成的纪要将保存到原排期，置顶状态会保留。'
              : revision
                ? '重新提取后仅新版计入看板。原文和手动修改保留在历史版本中，可随时切回。'
                : '导入会议内容，核对发言后生成摘要、决策和待办。'}
          </p>
        </div>
        <div className="steps">
          <span className={rows.length ? 'checked' : ''}>{rows.length ? <Check /> : '1'}</span>导入
          <ChevronRight />
          <span className={rows.length ? 'active' : ''}>2</span>核对原文
          <ChevronRight />
          <span>3</span>生成纪要
        </div>
      </div>
      <div className="import-grid">
        <section className="panel import-body">
          <div className="tabs">
            {!health.text_only && (
              <button disabled={!!busy} className={isAudio ? 'selected' : ''} onClick={() => swap('audio')}>
                <AudioLines />
                会议录音
              </button>
            )}
            <button
              disabled={!!busy}
              className={mode === 'text' ? 'selected' : ''}
              onClick={() => swap('text')}
            >
              <ClipboardPaste />
              粘贴文字
            </button>
            <button
              disabled={!!busy}
              className={mode === 'file' ? 'selected' : ''}
              onClick={() => swap('file')}
            >
              <FileUp />
              上传转写
            </button>
          </div>
          <div className="import-in">
            <input
              ref={picker}
              type="file"
              hidden
              aria-label="选择导入文件"
              accept={isAudio ? formats : '.txt,.md,.xlsx'}
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void load(f)
                e.target.value = ''
              }}
            />
            {mode === 'text' ? (
              <>
                <textarea
                  className="paste"
                  value={text}
                  onChange={(e) => write(e.target.value)}
                  placeholder={example}
                  aria-label="转写文本"
                  disabled={!!busy}
                />
                <div className="muted">每行一条发言，可包含时间戳和说话人。</div>
              </>
            ) : (
              <>
                {!rows.length && !busy ? (
                  <div
                    className={'dropzone' + (drag ? ' dragging' : '')}
                    tabIndex={0}
                    role="button"
                    onClick={() => picker.current?.click()}
                    onKeyDown={(e) => {
                      if (['Enter', ' '].includes(e.key)) {
                        e.preventDefault()
                        picker.current?.click()
                      }
                    }}
                    onDragOver={(e) => {
                      e.preventDefault()
                      hover(true)
                    }}
                    onDragLeave={() => hover(false)}
                    onDrop={(e) => {
                      e.preventDefault()
                      hover(false)
                      if (e.dataTransfer.files[0]) void load(e.dataTransfer.files[0])
                    }}
                  >
                    <i>{isAudio ? <AudioLines /> : <FileText />}</i>
                    <h2>{isAudio ? '将会议录音拖到这里' : '将转写文件拖到这里'}</h2>
                    <p>
                      {isAudio
                        ? '支持 MP3、M4A、WAV、MP4、FLAC 等，最大 256 MB，最长 2 小时'
                        : '支持 TXT、MD 和 XLSX 会议记录，最大 6 MB'}
                    </p>
                    <span className="btn primary regular">
                      <UploadCloud />
                      {isAudio ? '选择音频文件' : '选择转写文件'}
                    </span>
                  </div>
                ) : (
                  <div className="file-row">
                    {isAudio ? <AudioLines /> : <FileText />}
                    <strong className="truncate">{fileName}</strong>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={!!busy}
                      onClick={() => picker.current?.click()}
                    >
                      <Replace />
                      重新选择
                    </Button>
                  </div>
                )}
                {isAudio && !rows.length && !busy && (
                  <div className="speaker-count">
                    <label>
                      <Users />
                      说话人数
                      <select
                        value={speakers}
                        aria-label="说话人数"
                        onChange={(e) => count(+e.target.value)}
                      >
                        <option value="0">自动识别</option>
                        {Array.from({ length: 20 }, (_, i) => (
                          <option key={i} value={i + 1}>
                            {i + 1} 人
                          </option>
                        ))}
                      </select>
                    </label>
                    <span className="muted">已知人数时，可先指定再上传。</span>
                  </div>
                )}
                {!target && !rows.length && !busy && (offerAudio || health.sample_workbook) && (
                  <button type="button" className="demo" onClick={loadDemo}>
                    {offerAudio ? <AudioLines /> : <FileText />}
                    {offerAudio ? '试用 20 秒双人合成录音' : '试用合成示例工作簿'}
                    <ChevronRight />
                  </button>
                )}
                {mode === 'file' && workbook && (
                  <WorkbookColumns
                    file={workbook}
                    busy={!!busy}
                    apply={(mapping) => void load(workbook, false, mapping)}
                  />
                )}
                {canBatch && (
                  <fieldset className="batch-picker" disabled={!!busy}>
                    <legend className="sr-only">选择要批量导入的会议</legend>
                    <div className="batch-heading">
                      <strong>
                        已选 {batchSize} / {data.length} 场会议
                      </strong>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setExcluded(batchSize ? data.map((_, i) => i) : [])}
                      >
                        {batchSize ? '取消全选' : '全选'}
                      </Button>
                    </div>
                    <div className="batch-list">
                      {data.map((d, i) => (
                        <label className="fresh" key={i}>
                          <input
                            type="checkbox"
                            checked={!excluded.includes(i)}
                            onChange={(event) => {
                              const checked = event.target.checked
                              setExcluded((previous) =>
                                checked ? previous.filter((j) => j !== i) : [...previous, i],
                              )
                            }}
                          />
                          <span>{sheetTitle(i)}</span>
                          <small>{(i === index ? date : d.date) || '日期未填'}</small>
                        </label>
                      ))}
                    </div>
                    <div className="batch-actions">
                      <small>
                        {engine === 'local'
                          ? '本机处理，重复会议沿用已有纪要。'
                          : `所选会议的标题、日期和发言将发送给 ${modelLabel(health, modelId)}，每场单独计量。`}
                      </small>
                      <Button
                        type="button"
                        disabled={!!busy || !batchSize || !modelReady}
                        onClick={() => void generateBatch()}
                      >
                        {batching
                          ? `批量导入 · 已处理 ${batchResults.length} / ${batchSize}`
                          : `批量导入并生成（${batchSize}）`}
                      </Button>
                    </div>
                    {!!batchResults.length && (
                      <ul className="batch-results" aria-label="批量导入结果" aria-live="polite">
                        {batchResults.map((result, i) => (
                          <li key={i}>
                            {result.id ? (
                              <Link to={'/meetings/' + result.id}>{result.title}</Link>
                            ) : (
                              <span>{result.title}</span>
                            )}
                            <span className={result.id ? 'muted' : 'batch-error'}>{result.status}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </fieldset>
                )}
                {data.length > 1 && (
                  <label className="field">
                    预览单场会议
                    <select
                      value={index}
                      disabled={!!busy}
                      onChange={(e) => useSheet(data[+e.target.value], +e.target.value)}
                    >
                      {data.map((d, i) => (
                        <option key={i} value={i}>
                          {sheetTitle(i)}　{i === index && !target ? date : d.date}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </>
            )}
            {busy && (
              <div className="progress" role="status">
                <div>
                  <LoaderCircle className="animate-spin" />
                  {progress[busy.stage]}
                  {busy.percent != null && <b>{busy.percent}%</b>}
                </div>
                {busy.stage === 'agents' && <WorkerProgress stage={busy} />}
                {busy.percent != null && <progress value={busy.percent} max={100} />}
                {receiving && (
                  <>
                    <p className="muted">转写期间请保持本页打开。已识别的文字可随时下载。</p>
                    {busy.stage !== 'upload' && (
                      <button
                        className="accent underline"
                        type="button"
                        onClick={() => pending.current?.abort()}
                      >
                        停止转写
                      </button>
                    )}
                  </>
                )}
              </div>
            )}
            {audio && sample && <p className="muted">本段为合成示例，会议日期设为 2026 年 12 月 9 日。</p>}
            {audio && <AudioPlayer id={audio} audioRef={player} onTime={setTime} />}
            {overLimit && (
              <p className="error-line" role="alert">
                单场最多 2500 条、16 万字符。请下载转写并拆分后导入。
              </p>
            )}
            {(error || previewError) && (
              <div className="error-line" role="alert">
                <AlertTriangle />
                {error || previewError}
              </div>
            )}
            {!!rows.length && (
              <>
                <div className="preview-head">
                  <div>
                    <h2>{mode === 'text' || receiving ? '转写预览' : '核对转写'}</h2>
                    <span>
                      {voiceCount(people)} · {rows.length} 条发言
                    </span>
                  </div>
                  <Button size="sm" variant="secondary" onClick={downloadText}>
                    <Download />
                    {isAudio && !audio ? '下载已识别文字' : '下载转写 TXT'}
                  </Button>
                </div>
                {isAudio && !audio && !busy && (
                  <Button size="sm" variant="ghost" disabled={!!busy} onClick={editAsText}>
                    保留已识别的部分，转到文字编辑
                  </Button>
                )}
                {isAudio && audio && (
                  <details className="speaker-map" open={people.some((n) => n.startsWith('说话人 '))}>
                    <summary>批量修改说话人姓名</summary>
                    <p className="mt-2">
                      自动编号可能把同一人分成多个标签。核对后，在对应标签下填写相同姓名即可合并。
                    </p>
                    <div>
                      {people.map((n) => (
                        <label key={n}>
                          {n}
                          <input
                            aria-label={'将' + n + '改名'}
                            disabled={!!busy}
                            value={renames[n] || ''}
                            placeholder="填写姓名"
                            maxLength={25}
                            onChange={(e) => setRenames((prev) => ({ ...prev, [n]: e.target.value }))}
                          />
                        </label>
                      ))}
                      <Button size="sm" variant="secondary" disabled={!!busy} onClick={rename}>
                        应用姓名
                      </Button>
                    </div>
                  </details>
                )}
                {!!issues.length && (
                  <div className="warn-line" role="status">
                    <AlertTriangle size={16} className="shrink-0 mt-0.5" />
                    <div>
                      {issues.slice(0, 3).map((issue) => (
                        <div key={issue}>{issue}</div>
                      ))}
                      {issues.length > 3 && <div>另有 {issues.length - 3} 行需要核对</div>}
                      <div>可先补充信息，或继续生成并在待办中核对来源。</div>
                      {mode === 'file' && (
                        <button type="button" className="underline" disabled={!!busy} onClick={editAsText}>
                          转到文字编辑
                        </button>
                      )}
                    </div>
                  </div>
                )}
                <TurnList
                  rows={rows}
                  time={time}
                  player={audio ? player : undefined}
                  change={!busy && mode !== 'text' ? change : undefined}
                />
              </>
            )}
          </div>
        </section>
        <section className="panel import-settings">
          <div className="flex justify-between items-center flex-wrap gap-2">
            <h2>会议信息</h2>
            {!rows.length && !busy && !revision && !appointment && !text.trim() && (
              <button
                className="schedule-link"
                onClick={() =>
                  show({
                    type: 'plan',
                    day: date,
                    preset: { project, title, kind, start_time: startTime, end_time: endTime },
                  })
                }
              >
                <CalendarPlus />
                提前安排会议
              </button>
            )}
          </div>
          <fieldset disabled={!!busy} className="min-w-0">
            <label className="field">
              会议标题 <em>*</em>
              <input
                maxLength={120}
                placeholder="填写会议标题"
                value={title}
                onChange={(e) => name(e.target.value)}
                disabled={!!busy}
              />
            </label>
            <label className="field">
              会议日期
              <input type="date" aria-label="会议日期" value={date} onChange={(e) => day(e.target.value)} />
              <small>用于换算“明天”“下周五”等相对日期。</small>
            </label>
            <div className="duo">
              <label className="field">
                开始时间
                <input
                  type="time"
                  aria-label="开始时间"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                />
              </label>
              <label className="field">
                结束时间
                <input
                  type="time"
                  aria-label="结束时间"
                  value={endTime}
                  onChange={(e) => setEndTime(e.target.value)}
                />
              </label>
            </div>
            {invalidTime && (
              <p className="error-line" role="alert">
                {invalidTime}
              </p>
            )}
            <label className="field">
              会议类型
              <select value={kind} onChange={(e) => type(e.target.value)}>
                {Array.from(new Set([...kinds, kind])).map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
            <label className="field">
              所属项目 <small>选填</small>
              <input
                value={project}
                maxLength={100}
                onChange={(e) => setProject(e.target.value)}
                placeholder="便于关联同一项目的会议"
              />
            </label>
            {(health.deepagents || engine === 'deepagents') && (
              <label className="field">
                分析方式
                <select value={engine} onChange={(e) => setEngine(e.target.value)}>
                  <option value="local">本地规则</option>
                  <option value="deepagents" disabled={!models.length}>
                    DeepAgents 模型
                  </option>
                </select>
              </label>
            )}
            {health.deepagents && !health.models && <p className="error-line">{restartNotice}</p>}
            {engine === 'deepagents' && (
              <label className="field">
                分析模型
                <select value={modelReady ? modelId : ''} onChange={(e) => setModel(e.target.value)}>
                  {!modelReady && (
                    <option value="" disabled>
                      模型不可用，请重新选择
                    </option>
                  )}
                  {models.map((model) => (
                    <option key={model} value={model}>
                      {modelLabel(health, model)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {!revision && !appointment && (!isAudio || !!audio) && !!rows.length && (
              <label className="fresh">
                <input type="checkbox" checked={fresh} onChange={(e) => rerun(e.target.checked)} />
                {canBatch ? '单场生成时另存为独立会议' : '作为另一场独立会议导入，分别计入看板'}
              </label>
            )}
          </fieldset>
          <div className="privacy">
            <ShieldCheck />
            {engine === 'local'
              ? '音频和文字仅在本机处理。'
              : '将发送标题、日期、时区和逐行发言（含姓名、时间和来源行号）。录音保留在本机。多次请求可能产生费用。'}
          </div>
          <Button
            disabled={!canGenerate}
            variant={canBatch ? 'secondary' : 'default'}
            onClick={generate}
            className="w-full"
          >
            <WandSparkles />
            {busy && !batching
              ? progress[busy.stage]
              : revision
                ? '重新提取并保存新版'
                : canBatch
                  ? '仅生成当前会议'
                  : '生成会议纪要'}
          </Button>
          <Button asChild variant="ghost" className="w-full">
            <Link
              to={
                appointment
                  ? '/meetings/' + appointment.id
                  : revision
                    ? '/meetings/' + revision.id + '?tab=text'
                    : '/'
              }
            >
              {revision || appointment ? '返回原会议' : '返回工作台'}
            </Link>
          </Button>
        </section>
      </div>
    </>
  )
}
