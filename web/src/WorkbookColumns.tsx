import { useEffect, useState } from 'react'
import { Button } from './components/ui/button'
import { form, message, request } from './data'
import './columns.css'

const labels = { body: '正文列', speaker: '说话人列', time: '时间戳列', group: '会议分组列' }
type Field = keyof typeof labels
type Selection = Partial<Record<Field, number>>
type Preview = { sheets: string[]; sheet: string; header: number; columns: string[] }
export type Mapping = Selection & { sheet: string; header: number }

export function WorkbookColumns({
  file,
  busy,
  apply,
}: {
  file: File
  busy: boolean
  apply: (mapping: Mapping) => void
}) {
  const [open, setOpen] = useState(false)
  const [sheet, setSheet] = useState('')
  const [header, setHeader] = useState('1')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [columns, setColumns] = useState<Selection>({})
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const validHeader = Number.isInteger(+header) && +header >= 1 && +header <= 500

  useEffect(() => {
    setSheet('')
    setHeader('1')
    setPreview(null)
    setColumns({})
    setError('')
  }, [file])

  useEffect(() => {
    if (!open || !validHeader) return
    const controller = new AbortController()
    setPending(true)
    setError('')
    const timer = window.setTimeout(async () => {
      const body = form(file)
      body.body.append('sheet', sheet)
      body.body.append('header', header)
      try {
        const info = await request<Preview>('/import/columns', { ...body, signal: controller.signal })
        if (!controller.signal.aborted) setPreview(info)
      } catch (err) {
        if (!controller.signal.aborted) setError(message(err))
      } finally {
        if (!controller.signal.aborted) setPending(false)
      }
    }, 180)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [open, file, sheet, header, validHeader])

  const selected = Object.values(columns).filter(Boolean)
  const duplicate = new Set(selected).size !== selected.length
  const ready =
    preview && !pending && !error && preview.header === +header && (!sheet || sheet === preview.sheet)
  return (
    <details className="excel-map" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>手动选择 Excel 列</summary>
      <p className="muted">
        只读取「{file.name}」中选择的工作表。按分组列拆成多场会议，日期请在生成前核对。
      </p>
      <fieldset disabled={busy}>
        <label className="field">
          工作表
          <select
            value={sheet || preview?.sheet || ''}
            onChange={(e) => {
              setSheet(e.target.value)
              setColumns({})
            }}
          >
            {preview?.sheets.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <label className="field">
          表头行
          <input
            type="number"
            min={1}
            max={500}
            value={header}
            onChange={(e) => {
              setHeader(e.target.value)
              setColumns({})
            }}
          />
        </label>
        {(Object.keys(labels) as Field[]).map((key) => (
          <label className="field" key={key}>
            {labels[key]}
            <select
              disabled={!ready}
              value={columns[key] ?? ''}
              onChange={(e) => setColumns({ ...columns, [key]: +e.target.value || undefined })}
            >
              <option value="">{key === 'body' ? '请选择正文列' : '不使用'}</option>
              {preview?.columns.map((column, i) => (
                <option key={i} value={i + 1}>
                  {column}
                </option>
              ))}
            </select>
          </label>
        ))}
      </fieldset>
      {!validHeader ? (
        <p role="alert">表头行应为 1 到 500 的整数。</p>
      ) : error ? (
        <p role="alert">{error}</p>
      ) : ready && preview.columns.length === 0 ? (
        <p role="alert">这一行没有表头，请更换工作表或行号。</p>
      ) : (
        duplicate && <p role="alert">请给每个字段选择不同的列。</p>
      )}
      <Button
        type="button"
        variant="secondary"
        disabled={busy || !validHeader || !ready || !columns.body || duplicate}
        onClick={() => ready && apply({ ...columns, sheet: preview.sheet, header: preview.header })}
      >
        {pending && validHeader ? '读取表头中…' : '按所选列重新读取'}
      </Button>
    </details>
  )
}
