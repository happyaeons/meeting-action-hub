import { useState, useEffect, useRef, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Link, NavLink, Routes, Route, useLocation, useNavigate } from 'react-router-dom'
import { Toaster } from 'sonner'
import {
  PanelLeft,
  MessageCircle,
  Search,
  Plus,
  LayoutDashboard,
  Columns3,
  BookOpenCheck,
  Settings2,
  FileText,
  Files,
  CircleHelp,
  X,
  AudioLines,
  Menu,
  LoaderCircle,
  LaptopMinimal,
  CalendarDays,
  Pin,
} from 'lucide-react'
import { useData, useHealth, allTasks, shortTitle, type Modal, type Meeting } from './data'
import { Button } from './components/ui/button'
import { Home, Library, Tasks, Decisions, Detail } from './Pages'
import { MeetingChat } from './MeetingChat'
import { Importer } from './Importer'
import { Dialogs } from './Dialogs'
import { SchedulePage } from './MeetingControls'
import '@fontsource-variable/manrope'
import '@fontsource-variable/noto-sans-sc'
import './style.css'
import './meetings.css'

const paths = [
  ['/', '工作台', LayoutDashboard],
  ['/meetings', '会议纪要', Files],
  ['/schedule', '会议排期', CalendarDays],
  ['/chat', '会议问答', MessageCircle],
  ['/tasks', '任务看板', Columns3],
  ['/decisions', '决策记录', BookOpenCheck],
] as const

function Shell() {
  const { data: ms, isError, refetch } = useData()
  const { data: health, isError: healthError, isFetched: healthFetched, refetch: checkHealth } = useHealth()
  const [modal, show] = useState<Modal | null>(null)
  const [mobile, drawer] = useState(false)
  const [mini, collapse] = useState(false)
  const file = useRef<File | null>(null)
  const loc = useLocation(),
    navigate = useNavigate()
  const importing = loc.pathname === '/meetings/new'
  const mainTitle = importing ? '新建会议' : paths.find((p) => p[0] === loc.pathname)?.[1] || '会议详情'
  useEffect(() => {
    drawer(false)
    show(null)
    window.scrollTo(0, 0)
    document.title = mainTitle + ' · 会后行动台'
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') drawer(false)
      if (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        show({ type: 'search' })
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [loc.pathname])
  const start = (f: File) => {
    file.current = f
    navigate('/meetings/new?input=file')
  }
  const pending = ms ? allTasks(ms).filter((a) => a.status === 'review').length : 0
  const recent = (m: Meeting) => (
    <NavLink key={m.id} to={'/meetings/' + m.id} className="recent-link" title={m.title}>
      {m.pinned ? (
        <Pin className="pinned" />
      ) : m.planned ? (
        <CalendarDays />
      ) : m.audio ? (
        <AudioLines />
      ) : (
        <FileText />
      )}
      <span className="truncate">{shortTitle(m.title)}</span>
    </NavLink>
  )
  let body: ReactNode
  if (isError && !ms)
    body = (
      <div className="empty">
        无法连接本地服务<Button onClick={() => refetch()}>重试</Button>
      </div>
    )
  else if (!ms || !healthFetched)
    body = (
      <div className="empty">
        <LoaderCircle className="animate-spin" />
        正在读取会议
      </div>
    )
  else
    body = (
      <Routes>
        <Route path="/" element={<Home ms={ms} show={show} start={start} />} />
        <Route path="/meetings" element={<Library ms={ms} show={show} />} />
        <Route path="/schedule" element={<SchedulePage ms={ms} show={show} />} />
        <Route
          path="/meetings/new"
          element={
            <Importer
              key={loc.search}
              saved={ms.find((m) => m.id === new URLSearchParams(loc.search).get('review'))}
              plan={ms.find((m) => m.id === new URLSearchParams(loc.search).get('plan') && m.planned)}
              show={show}
              initial={health || healthError ? file.current : null}
              clear={() => {
                file.current = null
              }}
              health={health || { audio: false, deepagents: false }}
            />
          }
        />
        <Route path="/meetings/:id" element={<Detail ms={ms} show={show} key={loc.pathname} />} />
        <Route path="/chat" element={<MeetingChat meetings={ms} configured={!!health?.deepagents} show={show} />} />
        <Route path="/tasks" element={<Tasks ms={ms} show={show} />} />
        <Route path="/decisions" element={<Decisions ms={ms} show={show} />} />
        <Route
          path="*"
          element={
            <div className="empty">
              <Link to="/">返回工作台</Link>
            </div>
          }
        />
      </Routes>
    )
  return (
    <div className={'app' + (mobile ? ' menu-open' : '') + (mini ? ' mini' : '')}>
      {mobile && <button aria-label="收起导航" className="mobile-overlay" onClick={() => drawer(false)} />}
      <aside className="sidebar">
        <Link className="brand" to="/">
          <img src="/mark.svg?v=0a1530" alt="" />
          <div>
            <b>会后行动台</b>
            <span>Meeting Action Hub</span>
          </div>
        </Link>
        <button className="mobile-close" aria-label="关闭菜单" onClick={() => drawer(false)}>
          <X />
        </button>
        <nav>
          {paths.map(([url, label, Icon]) => (
            <NavLink
              key={url}
              to={url}
              end={url === '/'}
              className={importing && url === '/meetings' ? 'sub' : ''}
              title={label}
            >
              <Icon />
              <span>{label}</span>
              {url === '/tasks' && pending > 0 && <b title="待确认任务">{pending}</b>}
            </NavLink>
          ))}
        </nav>
        {ms?.length ? (
          <div className="recents">
            <div className="side-label">最近会议</div>
            {ms.slice(0, 5).map(recent)}
          </div>
        ) : null}
        <div className="side-foot">
          <button onClick={() => show({ type: 'help' })} title="使用帮助">
            <CircleHelp />
            <span>使用帮助</span>
          </button>
          <button className="workspace" onClick={() => show({ type: 'settings' })} title="工作区设置">
            <i>
              <LaptopMinimal />
            </i>
            <span>
              <strong>本地工作区</strong>
              <small>
                <em className={health ? 'on' : ''} />
                {isError || healthError ? '连接异常' : health ? '本机服务已连接' : '正在连接'}
              </small>
            </span>
            <Settings2 />
          </button>
        </div>
      </aside>
      <div className="canvas">
        <header className="topbar">
          <button className="tool menu-toggle" aria-label="展开导航" onClick={() => drawer(true)}>
            <Menu />
          </button>
          <button className="tool rail-toggle" aria-label="折叠或展开侧栏" onClick={() => collapse(!mini)}>
            <PanelLeft />
          </button>
          <i className="divider" />
          {mainTitle === '会议详情' || importing ? (
            <Link to="/meetings" className="crumb">
              会议纪要　/　
            </Link>
          ) : null}
          <b>{mainTitle}</b>
          <button className="searchbar" onClick={() => show({ type: 'search' })} aria-label="全局搜索">
            <Search />
            <span>搜索会议、待办或决策</span>
            <kbd>⌘ K</kbd>
          </button>
          {!importing && (
            <Button asChild className="new-button">
              <Link to="/meetings/new">
                <Plus />
                新建会议
              </Link>
            </Button>
          )}
        </header>
        <main>
          {ms && (isError || healthError) && (
            <p className="warn-line" role="alert">
              {isError
                ? '同步会议失败，暂时显示上次读取的内容。'
                : '暂时无法确认语音和模型服务，仍可编辑文字。'}
              <button
                type="button"
                className="underline"
                onClick={() => {
                  void refetch()
                  void checkHealth()
                }}
              >
                重试
              </button>
            </p>
          )}
          {body}
        </main>
      </div>
      {modal && ms && (
        <Dialogs
          modal={modal}
          ms={ms}
          show={show}
          key={modal.type + ('item' in modal ? modal.item.id + modal.item.version : '')}
        />
      )}
      <Toaster position="top-center" richColors />
    </div>
  )
}
const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 20_000 } } })
createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={qc}>
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  </QueryClientProvider>,
)
