import { host, useValue } from '@hermes/plugin-sdk'
import { createElement as el, useEffect, useState } from 'react'

const serverName = 'executor'
const request = (route, method, params = {}) =>
  host.requestProfile(route, method, params, 60000, { spawnPriority: 'foreground' })

// Never display credential-bearing URLs. Hermes owns all credentials.
function endpoint(value) {
  const text = String(value || '').trim()
  if (!/^https:\/\//i.test(text) || /[?#@\\\s\x00-\x1f]/.test(text)) return ''
  try {
    const url = new URL(text)
    return url.username || url.password || !url.hostname ? '' : text
  } catch {
    return ''
  }
}

async function inspect(route) {
  const policy = await request(route, 'plugin.executor.connection.policy')
  if (!['managed', 'user'].includes(policy.policy)) throw new Error('Policy unavailable')
  const { servers } = await request(route, 'mcp.servers.list')
  if (!Array.isArray(servers)) throw new Error('Server list unavailable')
  const server = servers.find(s => s.name === serverName)
  const url = endpoint(server?.url)
  return {
    managed: policy.policy === 'managed',
    granted: policy.granted,
    count: policy.read_count,
    mode: policy.mode,
    exists: Boolean(server),
    ready: Boolean(url && server?.source === 'config' && server.enabled && server.auth === 'oauth'),
    signedIn: server?.oauth_tokens_present === true,
    url
  }
}

function connector(route) {
  const params = new URLSearchParams({
    tab: 'connectors', server: serverName, profile: route.profile,
    agentProfile: route.profile, connection: route.connectionId
  })
  host.navigate('/capabilities?' + params)
}

const line = '1px solid var(--ui-border, #8885)'
const box = { border: line, borderRadius: 10, padding: 16, display: 'grid', gap: 12 }
const field = { border: line, borderRadius: 7, color: 'inherit', background: 'transparent', padding: '8px 10px', width: '100%' }
const note = { fontSize: 13, opacity: .8, lineHeight: 1.5 }
function button(title, onClick, disabled = false) {
  return el('button', { type: 'button', onClick, disabled, style: {
    ...field, width: 'auto', fontWeight: 500, opacity: disabled ? .5 : 1,
    cursor: disabled ? 'default' : 'pointer'
  } }, title)
}

const modes = { restricted: 'Restricted', native: 'Native', discovery: 'Discovery only' }

function Connection({ route }) {
  const [draft, setDraft] = useState('')
  const [info, setInfo] = useState(null)
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')
  const [lease] = useState(() => ({ active: true, sequence: 0 }))

  async function run(action) {
    const seq = ++lease.sequence
    const cancelled = () => !lease.active || seq !== lease.sequence
    setBusy(action)
    setMessage('')
    try {
      let data = await inspect(route)
      if (cancelled()) return
      setInfo(data)
      setDraft('')
      if (action !== 'Refresh' && (data.url !== info.url || data.managed !== info.managed ||
          data.mode !== info.mode || data.exists !== info.exists || data.signedIn !== info.signedIn)) {
        setMessage('Settings changed. Review the current settings and try again.')
        return
      }
      if (action === 'Save mode') {
        if (!Object.hasOwn(modes, data.mode) || !Object.hasOwn(modes, draft) || draft === data.mode) return
        const saved = await request(route, 'plugins.manage', {
          action: 'settings', key: serverName, values: { mode: draft }
        })
        if (cancelled()) return
        if (!saved?.ok || !saved.written?.includes('mode')) throw new Error('Save failed')
        data = await inspect(route)
        if (cancelled()) return
        setInfo(data)
        if (data.mode !== draft) throw new Error('Mode not confirmed')
        setMessage('Mode saved. Reload the agent plugin and start a new chat to apply it.')
        return
      }
      if (action === 'Save and connect') {
        const address = endpoint(url)
        if (data.managed || data.exists || !address) return
        const result = await request(route, 'mcp.servers.add', {
          name: serverName, config: { url: address, auth: 'oauth', oauth: { scope: 'mcp offline_access' } }
        })
        if (cancelled()) return
        if (!result.ok) throw new Error('Save failed')
        data = await inspect(route)
        if (cancelled()) return
        setInfo(data)
        if (data.managed || data.url !== address) throw new Error('Configuration changed')
      }
      if (action === 'Refresh') return
      if (!data.ready) throw new Error('Review native connection')
      if (action === 'Test connection') {
        const test = await request(route, 'mcp.servers.test', { name: serverName, refresh: true })
        if (cancelled()) return
        const names = new Set((test.tools || []).map(t => t.name))
        const valid = test.ok && ['search', 'describe', 'skills', 'call'].every(name => names.has(name))
        setMessage(valid ? 'Connected. Executor discovery and call tools are available.' :
          'Test failed. Check sign-in and the Executor endpoint.')
      } else {
        await host.completeMcpOAuth({ serverName, profile: { profile: route.profile, connectionId: route.connectionId }, cancelled })
        if (cancelled()) return
        data = await inspect(route)
        if (cancelled()) return
        setInfo(data)
        setMessage(data.signedIn ? 'OAuth sign-in completed.' : 'Sign-in was not confirmed. Refresh to check.')
      }
    } catch {
      if (cancelled()) return
      if (action === 'Save mode') {
        setInfo(null)
        setMessage('Could not confirm the mode. Refresh to check its value and your settings permissions.')
        return
      }
      if (action === 'Refresh') setInfo(null)
      setMessage(action === 'Refresh' ? 'Could not load policy. Check that Executor v0.8 is enabled on this profile.' :
        'Could not complete the request. Refresh to check the current connection before retrying.')
    } finally {
      if (!cancelled()) setBusy('')
    }
  }
  useEffect(() => {
    lease.active = true
    run('Refresh')
    return () => { lease.active = false; lease.sequence++ }
  }, [])

  const locked = info?.managed || info?.exists
  const action = info?.exists ? (info.signedIn ? 'Reconnect' : 'Connect') : 'Save and connect'
  return el('section', { style: box },
    el('strong', null, 'Executor connection'),
    info && el('label', { style: { display: 'grid', gap: 6 } }, 'Server URL',
      el('input', { type: 'url', style: field, readOnly: locked, autoComplete: 'off',
        placeholder: locked ? 'Check the native connector' : 'https://example.com/mcp',
        value: locked ? info.url : url, onChange: event => setUrl(event.target.value), disabled: !!busy })),
    info && el('p', { style: note }, info.managed ? 'Managed by your administrator' :
      info.exists ? 'Edit an existing server in Hermes Connectors to protect the current sign-in.' :
      'Use a trusted HTTPS endpoint without credentials, query parameters or fragments.'),
    info && el('div', null, info.ready ? (info.signedIn ? 'OAuth credentials saved' : 'Sign-in required') :
      locked ? 'Review the server in Connectors' : 'No server configured'),
    el('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap' } },
      info && (!locked || info.ready) && button(action, () => run(action), !!busy || (!locked && !endpoint(url))),
      info?.ready && button('Test connection', () => run('Test connection'), !!busy),
      button('Refresh', () => run('Refresh'), !!busy),
      info?.exists && button('Open Connectors', () => connector(route), !!busy)),
    el('div', { role: 'status', style: note }, busy ? busy + '…' : message),
    info && !info.granted && el('p', { style: note },
      'Plugin access is off. The profile owner must grant executor in the plugin MCP allowlist.'),
    info && (Object.hasOwn(modes, info.mode) ?
      el('div', { style: { display: 'grid', gap: 8, borderTop: line, paddingTop: 12 } },
        el('label', { style: { display: 'grid', gap: 6 } }, 'Action mode',
          el('select', { style: field, disabled: !!busy, value: draft || info.mode,
            onChange: event => { setDraft(event.target.value); setMessage('') } },
          Object.entries(modes).map(([value, label]) => el('option', { key: value, value }, label)))),
        el('div', { style: note }, (draft || info.mode) === 'native' ?
          'Executor controls access. Writes may run immediately. No read list is required.' :
          (draft || info.mode) === 'discovery' ? 'The plugin cannot run actions.' :
          info.count + ' approved read paths. Only these paths can run through the helper.'),
        el('div', null, button('Save mode', () => run('Save mode'), !!busy || !draft || draft === info.mode))) :
      el('p', { style: note }, 'Action mode unavailable. Check the agent plugin version and refresh.')))
}

function Settings() {
  const profile = useValue(host.state.profile)
  const connection = useValue(host.state.connectionId)
  const [routes, setRoutes] = useState([])
  const [choice, setChoice] = useState('')
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let done = false
    host.profileRoutes().then(all => {
      if (!done) setRoutes(all.filter(r => r.connectionId && r.profile && r.targetProfile))
    }).catch(() => { if (!done) setFailed(true) })
    return () => { done = true }
  }, [])
  const key = r => JSON.stringify([r.connectionId, r.profile, r.targetProfile])
  const active = routes.find(r => choice ? key(r) === choice : r.profile === profile && r.connectionId === connection)
  return el('div', { style: { display: 'grid', gap: 16, maxWidth: 680, padding: 12 } },
    el('label', { style: { display: 'grid', gap: 6 } }, 'Connection and profile',
      el('select', { style: field, value: active ? key(active) : '', onChange: e => setChoice(e.target.value) },
        el('option', { value: '', disabled: true }, failed ? 'Profiles unavailable' : 'Select a profile'),
        routes.map(r => el('option', { key: key(r), value: key(r) }, r.profile + ' · ' + r.connectionId)))),
    active && el(Connection, { key: key(active), route: active }))
}

export default {
  id: 'executor', name: 'Executor',
  register(ctx) {
    ctx.registerSettingsPage({ id: 'settings', title: 'Executor', render: Settings })
  }
}
