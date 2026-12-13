import { useState } from 'react'
import { Button } from './components/ui/button'
import { type Health, type Stage, post, request, message } from './data'

export function modelLabel(health: Health | undefined, id: string) {
  const model = health?.profiles?.[id]
  return model ? model.provider + ' · ' + model.model : id
}

export function confirmAnalysis(health: Health, id: string, count: number) {
  if (health.profiles?.[id]?.local) return true
  return window.confirm(
    '将向 ' +
      modelLabel(health, id) +
      ' 发送 ' +
      count +
      ' 场会议的标题、日期、时区和转写（含说话人和时间戳）。录音留在本机，调用及重试可能产生费用。确认有权发送并继续？',
  )
}

const roles: Record<string, string> = { topics: '议题摘要', decisions: '决策判别', actions: '待办提取' }
export function WorkerProgress({ stage }: { stage: Stage }) {
  const labels = { running: '运行中', done: '已完成', error: '发生错误' }
  return (
    <ul className="agent-steps" aria-label="实际子任务进度">
      {Object.entries(roles).map(([key, label]) => {
        const state = stage.workers?.[key]
        return (
          <li key={key} data-state={state}>
            {label} · {state ? labels[state] : '待调度'}
          </li>
        )
      })}
    </ul>
  )
}

export function ModelSettings({ health }: { health?: Health }) {
  const models = health?.models ?? []
  const [choice, setChoice] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, show] = useState('')
  const selected = models.includes(choice) ? choice : models[0]
  const profile = health?.profiles?.[selected]
  async function test() {
    if (busy || !selected) return
    setBusy(true)
    show('')
    try {
      const res = await request<{ message: string; elapsed_ms?: number }>(
        '/models/check',
        post({ model_id: selected }),
      )
      show(res.message + (res.elapsed_ms != null ? ' · ' + res.elapsed_ms + ' ms' : ''))
    } catch (err) {
      show(message(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="model-settings">
      <h3>模型服务</h3>
      {selected ? (
        <>
          <label className="field">
            检测服务与模型
            <select
              value={selected}
              disabled={busy}
              onChange={(e) => {
                setChoice(e.target.value)
                show('')
              }}
            >
              {models.map((model) => (
                <option key={model} value={model}>
                  {modelLabel(health, model)}
                </option>
              ))}
            </select>
          </label>
          <p>
            {profile?.local ? '本机接口' : '服务端已配置密钥'} ·
            检测只请求模型列表，不发送会议或生成内容。实际分析与问答模型在相应页面选择。
          </p>
          <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={test}>
            {busy ? '检测中…' : '检测连接'}
          </Button>
          {result && <p role="status">{result}</p>}
        </>
      ) : (
        <p>
          当前只使用本地规则。要使用
          OpenAI、DeepSeek、MiniMax、其他兼容服务或本机模型，请双击「用GPT启动.command」并选择服务。密钥在终端隐藏输入。
        </p>
      )}
    </section>
  )
}
