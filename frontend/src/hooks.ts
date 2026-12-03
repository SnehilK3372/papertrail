import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { RunEvent } from './api'

/** Fetch JSON with reload(); keeps the last good value while reloading. */
export function useJson<T>(loader: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const loaderRef = useRef(loader)
  useLayoutEffect(() => { loaderRef.current = loader })
  const reload = useCallback(async () => {
    try {
      setLoading(true)
      const value = await loaderRef.current()
      setData(value)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])
  // First load (and again when deps change). State is only set after the await, and a stale reply is ignored.
  useEffect(() => {
    let live = true
    loaderRef.current().then(
      value => { if (live) { setData(value); setError(null); setLoading(false) } },
      e => { if (live) { setError(e instanceof Error ? e.message : String(e)); setLoading(false) } },
    )
    return () => { live = false }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return { data, error, loading, reload, setData }
}

/** Subscribe to a server-sent event stream. Reconnects automatically (EventSource default). */
export function useEventStream(url: string | null, onEvent: (e: RunEvent) => void, onReady?: () => void) {
  const handler = useRef(onEvent)
  const ready = useRef(onReady)
  useLayoutEffect(() => { handler.current = onEvent; ready.current = onReady })
  const [connected, setConnected] = useState(false)
  useEffect(() => {
    if (!url) return
    const es = new EventSource(url)
    es.onmessage = msg => { try { handler.current(JSON.parse(msg.data)) } catch { /* ignore malformed */ } }
    es.addEventListener('ready', () => { setConnected(true); ready.current?.() })
    es.onerror = () => setConnected(false)
    return () => es.close()
  }, [url])
  return connected
}

/** Call fn at most once per `ms` while events keep arriving (trailing edge). */
export function useDebounced(fn: () => void, ms = 250) {
  const timer = useRef<number | undefined>(undefined)
  const f = useRef(fn)
  useLayoutEffect(() => { f.current = fn })
  return useCallback(() => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => f.current(), ms)
  }, [ms])
}

/** Tiny hash router: #/runs/15 -> ['runs', '15'] */
export function useRoute(): string[] {
  const parse = () => window.location.hash.replace(/^#\/?/, '').split('/').filter(Boolean)
  const [route, setRoute] = useState(parse)
  useEffect(() => {
    const on = () => setRoute(parse())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return route
}

export const go = (path: string) => { window.location.hash = path }
