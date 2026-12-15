// Run against the React and jsdom versions from an installed Hermes Desktop checkout.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import test from 'node:test'

const require = createRequire(process.env.HERMES_DESKTOP_DIR + '/package.json')
const { JSDOM } = require('jsdom')
const { window } = new JSDOM('<main></main>')
Object.assign(globalThis, { window, document: window.document, IS_REACT_ACT_ENVIRONMENT: true })
const React = require('react')
const { act } = React
const { createRoot } = require('react-dom/client')
const source = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')
const load = source.replace("from '@hermes/plugin-sdk'", '= globalThis.sdk')
  .replace("from 'react'", '= globalThis.react').replace('createElement as el', 'createElement: el')
  .replaceAll('import {', 'const {')
const route = { connectionId: 'gateway', profile: 'default', targetProfile: 'default' }
const other = { ...route, connectionId: 'another' }
const url = 'https://example.org/mcp'
const existing = { name: 'executor', source: 'config', enabled: true, auth: 'oauth', url, oauth_tokens_present: true }
let page, root, policy, server, calls, flow
globalThis.react = React
globalThis.sdk = {
  useValue: x => x,
  host: {
    state: route,
    profileRoutes: async () => [route, other],
    requestProfile: async (r, method, args) => {
      calls.push({ r, method, args })
      if (method === 'plugin.executor.connection.policy') return { policy, mode: server?.actionMode, granted: true, read_count: 3 }
      if (method === 'plugins.manage') {
        if (server.refuse) throw new Error('denied')
        if (!server.ignore) server.actionMode = args.values.mode
        return { ok: true, written: ['mode'] }
      }
      if (method === 'mcp.servers.list') return { servers: server ? [server] : [] }
      if (method === 'mcp.servers.add') {
        assert.equal(server, null)
        assert.deepEqual(args, { name: 'executor', config: { url, auth: 'oauth', oauth: { scope: 'mcp offline_access' } } })
        server = { ...existing, oauth_tokens_present: false }
        return { ok: true }
      }
      if (method === 'mcp.servers.test')
        return { ok: true, tools: ['search', 'describe', 'call', 'skills'].map(name => ({name})) }
      throw new Error('unexpected action')
    },
    completeMcpOAuth: async options => { flow = options; server = existing }
  }
}
const plugin = (await import('data:text/javascript;base64,' + Buffer.from(load).toString('base64'))).default
plugin.register({ registerSettingsPage: p => { page = p } })
const input = () => document.querySelector('input')
const button = label => [...document.querySelectorAll('button')].find(b => b.textContent === label)
async function mount(mode, initial) {
  calls = []
  policy = mode
  server = initial
  flow = null
  root = createRoot(document.querySelector('main'))
  await act(async () => root.render(React.createElement(page.render)))
}
test.afterEach(async () => { await act(async () => root.unmount()) })

test('managed URL, profile-specific native test and reconnect', async () => {
  await mount('managed', existing)
  assert.equal(input().value, url)
  assert.ok(input().readOnly)
  assert.match(document.body.textContent, /administrator/)
  await act(async () => button('Test connection').click())
  assert.match(document.body.textContent, /Connected/)
  await act(async () => button('Reconnect').click())
  assert.deepEqual(flow.profile, { connectionId: 'gateway', profile: 'default' })
  assert.ok(calls.every(c => c.r === route && c.method !== 'mcp.servers.add'))
})

async function type(value) {
  const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
  await act(async () => {
    set.call(input(), value)
    input().dispatchEvent(new window.Event('input', { bubbles: true }))
  })
}
test('new endpoint validates input and hands sign-in to Hermes', async () => {
  await mount('user', null)
  assert.ok(!input().readOnly)
  for (const value of ['http://example.org','https://user@example.org','https://example.org/?token=x']) {
    await type(value)
    assert.ok(button('Save and connect').disabled)
  }
  await type(url)
  await act(async () => button('Save and connect').click())
  assert.equal(flow.serverName, 'executor')
  assert.ok(input().readOnly)
  assert.equal(calls.filter(c => c.method === 'mcp.servers.add').length, 1)
})
test('a new administration lock stops a stale save', async () => {
  await mount('user', null)
  await type(url)
  policy = 'managed'
  server = existing
  await act(async () => button('Save and connect').click())
  assert.ok(input().readOnly)
  assert.ok(!flow && !calls.some(c => c.method === 'mcp.servers.add'))
})
test('unknown policy blocks edits', async () => {
  await mount('unknown', null)
  assert.equal(input(), null)
  assert.equal(button('Save and connect'), undefined)
})
test('switching connections discards drafts and routes requests separately', async () => {
  await mount('user', null)
  await type(url)
  const select = document.querySelector('select')
  await act(async () => {
    select.selectedIndex = 2
    select.dispatchEvent(new window.Event('change', { bubbles: true }))
  })
  assert.equal(input().value, '')
  assert.equal(calls.at(-1).r, other)
})

for (const [actionMode, warning] of [['native', /Writes may run immediately/], ['discovery', /cannot run actions/]]) {
  test(actionMode + ' action policy', async () => {
    await mount('managed', { ...existing, actionMode })
    assert.match(document.body.textContent, warning)
    assert.ok(input().readOnly)
  })
}

const mode = () => document.querySelectorAll('select')[1]
async function choose(select, value) {
  await act(async () => {
    select.value = value
    select.dispatchEvent(new window.Event('change', { bubbles: true }))
  })
}
test('connection page saves only mode on the selected profile after explicit confirmation', async () => {
  await mount('managed', { ...existing, actionMode: 'restricted' })
  assert.match(mode().parentElement.textContent, /Action mode/)
  assert.deepEqual([...mode().options].map(o => o.value), ['restricted', 'native', 'discovery'])
  assert.equal(mode().value, 'restricted')
  assert.ok(button('Save mode').disabled)
  await choose(mode(), 'native')
  assert.match(document.body.textContent, /Writes may run immediately/)
  assert.ok(!calls.some(c => c.method === 'plugins.manage'))
  await act(async () => button('Save mode').click())
  assert.deepEqual(calls.filter(c => c.method === 'plugins.manage'), [
    { r: route, method: 'plugins.manage', args: { action: 'settings', key: 'executor', values: { mode: 'native' } } }
  ])
  assert.match(document.body.textContent, /Mode saved/)
  assert.equal(mode().value, 'native')
  assert.ok(button('Save mode').disabled && input().readOnly)
})
test('mode draft follows neither an external change nor a profile switch', async () => {
  await mount('managed', { ...existing, actionMode: 'restricted' })
  await choose(mode(), 'native')
  server.actionMode = 'discovery'
  await act(async () => button('Save mode').click())
  assert.equal(mode().value, 'discovery')
  assert.ok(!calls.some(c => c.method === 'plugins.manage'))
  await choose(mode(), 'native')
  const profiles = document.querySelector('select')
  await choose(profiles, profiles.options[2].value)
  assert.equal(mode().value, 'discovery')
  assert.ok(button('Save mode').disabled)
})
for (const flag of ['refuse', 'ignore']) {
  test('no false confirmation when server will ' + flag + ' mode change', async () => {
    await mount('user', { ...existing, actionMode: 'restricted', [flag]: true })
    await choose(mode(), 'native')
    await act(async () => button('Save mode').click())
    assert.match(document.body.textContent, /Could not confirm/)
    assert.equal(mode(), undefined)
    await act(async () => button('Refresh').click())
    assert.equal(mode().value, 'restricted')
  })
}
