import { memo, useEffect, useRef, useState, type RefObject } from 'react'
import { Pause, Play, RotateCcw } from 'lucide-react'
import { API, duration, type Turn } from './data'

type AudioRef = RefObject<HTMLAudioElement | null>
export function jump(ref: AudioRef, t: number, play = true) {
  const el = ref.current
  if (el) {
    el.currentTime = Math.max(0, t)
    if (play) void el.play().catch(() => {})
  }
}
export function AudioPlayer({
  id,
  audioRef,
  onTime,
  initial = 0,
}: {
  id: string
  audioRef: AudioRef
  onTime: (n: number) => void
  initial?: number
}) {
  const [playing, play] = useState(false),
    [total, setTotal] = useState(0),
    [t, set] = useState(initial),
    [rate, speed] = useState(1)
  const [error, fail] = useState(false)
  const toggle = () => {
    const a = audioRef.current
    if (!a) return
    if (a.paused) void a.play().catch(() => fail(true))
    else a.pause()
  }
  return (
    <div className="player">
      <audio
        preload="metadata"
        ref={audioRef}
        src={API + '/audio/' + id}
        onError={() => fail(true)}
        onLoadedMetadata={(e) => {
          setTotal(e.currentTarget.duration)
          jump(audioRef, initial, false)
        }}
        onTimeUpdate={(e) => {
          set(e.currentTarget.currentTime)
          onTime(e.currentTarget.currentTime)
        }}
        onPlay={(e) => {
          for (const el of document.querySelectorAll('audio')) if (el !== e.currentTarget) el.pause()
          play(true)
        }}
        onPause={() => play(false)}
      />
      <button
        type="button"
        onClick={toggle}
        className="play"
        aria-label={playing ? '暂停录音' : '播放录音'}
      >
        {playing ? <Pause /> : <Play />}
      </button>
      <button
        type="button"
        onClick={() => jump(audioRef, t - 5, playing)}
        aria-label="后退 5 秒"
        className="tool"
        title="后退 5 秒"
      >
        <RotateCcw />
      </button>
      {error ? (
        <span className="error-text">无法播放本地录音</span>
      ) : (
        <>
          <span>{duration(t)}</span>
          <input
            type="range"
            aria-label="播放位置"
            max={total || 1}
            value={t}
            min="0"
            step="0.1"
            onChange={(e) => {
              const val = Number(e.target.value)
              set(val)
              jump(audioRef, val, false)
            }}
          />
          <span>{duration(total)}</span>
          <select
            aria-label="播放速度"
            value={rate}
            onChange={(e) => {
              const v = +e.target.value
              speed(v)
              if (audioRef.current) audioRef.current.playbackRate = v
            }}
          >
            {[0.75, 1, 1.25, 1.5, 2].map((v) => (
              <option key={v} value={v}>
                {v}×
              </option>
            ))}
          </select>
        </>
      )}
    </div>
  )
}
type TurnListProps = {
  rows: Turn[]
  time: number
  player?: AudioRef
  ids?: string[]
  select?: (id: string) => void
  change?: (i: number, k: 'speaker' | 'text' | 'timestamp', v: string) => void
}
export function TurnList({ rows, time, player, ids = [], select, change }: TurnListProps) {
  const list = useRef<HTMLDivElement>(null)
  const current = player
    ? rows.findLastIndex((r) => r.timestamp_ms != null && r.timestamp_ms <= time * 1000)
    : -1
  useEffect(() => {
    if (!ids.length) return
    const el = list.current?.querySelector<HTMLElement>('[data-primary=true]')
    if (el) requestAnimationFrame(() => el.scrollIntoView({ block: 'center' }))
  }, [ids[0]])
  useEffect(() => {
    if (!player?.current || player.current.paused || change || current < 0) return
    const el = list.current?.children[current] as HTMLElement
    const scroll = list.current
    if (
      scroll &&
      el &&
      (el.offsetTop < scroll.scrollTop ||
        el.offsetTop + el.offsetHeight > scroll.scrollTop + scroll.clientHeight)
    )
      scroll.scrollTo({ top: el.offsetTop - 50, behavior: 'smooth' })
  }, [current])
  return (
    <div ref={list} className={'turns' + (change ? ' editable' : '')}>
      {rows.map((r, i) => (
        <TurnRow
          key={r.id}
          r={r}
          i={i}
          player={player}
          change={change}
          select={select}
          primary={ids[0] === r.id}
          hit={ids.includes(r.id)}
          active={current === i}
        />
      ))}
    </div>
  )
}

const TurnRow = memo(function TurnRow({
  r,
  i,
  player,
  change,
  select,
  primary,
  hit,
  active,
}: Pick<TurnListProps, 'player' | 'change' | 'select'> & {
  r: Turn
  i: number
  primary: boolean
  hit: boolean
  active: boolean
}) {
  return (
    <div data-primary={primary} className={'turn' + (hit ? ' hit' : '') + (active ? ' playing' : '')}>
      <div className="turn-head">
        {player && r.timestamp_ms != null ? (
          <button
            type="button"
            className="timecode"
            onClick={() => {
              jump(player, r.timestamp_ms! / 1000)
              select?.(r.id)
            }}
          >
            <Play />
            {r.timestamp}
          </button>
        ) : change ? (
          <input
            aria-label={'时间戳 ' + (i + 1)}
            placeholder="分:秒"
            maxLength={40}
            value={r.timestamp}
            onChange={(e) => change(i, 'timestamp', e.target.value)}
          />
        ) : (
          <span>{r.timestamp || '—'}</span>
        )}
        {change ? (
          <input
            aria-label={'发言人 ' + (i + 1)}
            value={r.speaker}
            placeholder="补充姓名"
            onChange={(e) => change(i, 'speaker', e.target.value)}
          />
        ) : (
          <b>{r.speaker || '未注明发言人'}</b>
        )}
        {hit && <strong>原文依据</strong>}
        <small>
          {r.source_sheet
            ? r.source_sheet +
              ' · 第 ' +
              r.source_row +
              ' 行' +
              (r.source_order != null ? ' · 序号 ' + r.source_order : '') +
              ' · '
            : ''}
          {r.id}
        </small>
      </div>
      {change ? (
        <textarea
          aria-label={'发言内容 ' + (i + 1)}
          rows={Math.max(1, Math.ceil(r.text.length / 38))}
          value={r.text}
          onChange={(e) => change(i, 'text', e.target.value)}
        />
      ) : (
        <p>{r.text}</p>
      )}
    </div>
  )
})
