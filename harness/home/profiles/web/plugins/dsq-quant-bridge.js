// 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
'use strict'
/**
 * dsq-quant-bridge（固化版 v16 · 面板独立 · 开源部署修复版）— /quantapi/* + /niuapi/* 量化桥 API
 *
 * ★2026-08-17 开源部署修复（页面/插件路由错配）：
 *   ui_v2/pages/control.html 实际调用：
 *     GET  /quantapi/sessions /quantapi/recent?sessionId=
 *     POST /quantapi/chat2 /quantapi/delete /quantapi/delete-batch
 *          /quantapi/clear-all /quantapi/restore-all /quantapi/unlock
 *     GET  /niuapi/sessions /niuapi/recent?persona=
 *     POST /niuapi/chat
 *   原挂载静态插件注册 /quant/* 前缀（旧版）且缺 unlock —— 本版按页面实际路由修正。
 *
 * ★面板独立铁律（2026-08-16 终版）：
 *   控制页的「删除/批量删除/一键清空」只写本面板的本地隐藏名单
 *   （$DSH_HOME/quantapi_archived.json），绝不调用 workspaceRegistry.archiveSession
 *   —— GUI（:3080）与它的 workspace、会话列表、聊天历史完全不受影响。
 *   恢复：POST /quantapi/restore-all 清空隐藏名单，会话全部重现。
 *
 * 锁死保护：标题含「主系统」的会话不可删除（核心会话，永久锁，无解锁入口）；
 *           运行中（live）会话默认锁定，可 POST /quantapi/unlock 解锁后删除
 *           （解锁名单持久化于 $DSH_HOME/quantapi_unlocked.json）。
 * 固化位置：profiles/web/plugins/dsq-quant-bridge/，cordis.patch.yml insert 挂载，重启自动生效。
 */
module.exports = {
  inject: ['webServer', 'agents', 'sessionPersistence', 'agentPresets'],
  apply(ctx) {
    const sessionQuery = ctx.get('sessionQuery')
    const agents = ctx.get('agents')
    const sessionPersistence = ctx.get('sessionPersistence')
    const agentPresets = ctx.get('agentPresets')
    const sessions = ctx.get('sessions')
    const fsSvc = ctx.get('fs')
    const llm = ctx.get('llm')
    const agentDefaultModel = ctx.get('agentDefaultModel')
    const DSH_HOME = process.env.DSH_HOME || (require('os').homedir() + '/.dsh')
    const ARCH_FILE = DSH_HOME + '/quantapi_archived.json'
    const NIU_FILE = DSH_HOME + '/quantapi_niu_chat.json'
    const UNLOCK_FILE = DSH_HOME + '/quantapi_unlocked.json'
    // ★部署修复：牛散档案统一读仓库根 assets/skills/（DSH_HOME=harness/home → 上两级=仓库根）
    const SKILL_DIR = require('path').join(DSH_HOME, '..', '..', 'assets', 'skills') + '/'
    const PERSONAS = {
      linyuan: { name: '林园', dir: 'niu-san-linyuan' },
      chenxiaoqun: { name: '陈小群', dir: 'niu-san-chenxiaoqun' },
      zhangmengzhu: { name: '章盟主', dir: 'niu-san-zhangmengzhu' },
      zhaolaoge: { name: '赵老哥', dir: 'niu-san-zhaolaoge' },
      chaoguyangjia: { name: '炒股养家', dir: 'niu-san-chaoguyangjia' },
      fengliu: { name: '冯柳', dir: 'niu-san-fengliu' },
    }
    const CORS = {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, Access-Control-Request-Private-Network',
      'Access-Control-Allow-Private-Network': 'true',
    }
    let cacheSessions = null
    let cacheAt = 0
    let pendingSessions = null
    let archivedIds = {}
    let unlockedIds = {}
    let niuChats = {}
    let niuBusy = {}
    const CORE_WORD = '主系统'

    async function loadStore() {
      try {
        if (!fsSvc) return
        const t = await fsSvc.resolve(ARCH_FILE)
        const txt = await fsSvc.readText(t)
        const d = JSON.parse(txt)
        archivedIds = {}
        if (d && Array.isArray(d.ids)) d.ids.forEach(function (x) { archivedIds[String(x)] = true })
      } catch (e) {}
      try {
        if (!fsSvc) return
        const t = await fsSvc.resolve(UNLOCK_FILE)
        const txt = await fsSvc.readText(t)
        const d = JSON.parse(txt)
        unlockedIds = {}
        if (d && Array.isArray(d.ids)) d.ids.forEach(function (x) { unlockedIds[String(x)] = true })
      } catch (e) {}
      try {
        if (!fsSvc) return
        const t = await fsSvc.resolve(NIU_FILE)
        const txt = await fsSvc.readText(t)
        const d = JSON.parse(txt)
        if (d && typeof d === 'object') niuChats = d
      } catch (e) {}
    }
    async function saveStore() {
      try {
        if (!fsSvc) return
        const t = await fsSvc.resolve(ARCH_FILE)
        await fsSvc.writeText(t, JSON.stringify({ ids: Object.keys(archivedIds) }))
      } catch (e) {}
      try {
        if (!fsSvc) return
        const t = await fsSvc.resolve(UNLOCK_FILE)
        await fsSvc.writeText(t, JSON.stringify({ ids: Object.keys(unlockedIds) }))
      } catch (e) {}
    }
    async function saveNiu() {
      try {
        if (!fsSvc) return
        const t = await fsSvc.resolve(NIU_FILE)
        await fsSvc.writeText(t, JSON.stringify(niuChats))
      } catch (e) {}
    }
    function markArchived(id) {
      archivedIds[String(id)] = true
      saveStore()
    }

    // ★2026-08-16 牛散聊天：persona 档案人格 + 全量量化快照 → LLM 生成 → 历史文件
    async function niuGenerate(persona, text, snapshot) {
      if (niuBusy[persona]) return
      niuBusy[persona] = true
      try {
        const meta = PERSONAS[persona]
        if (!meta) return
        const hist = (niuChats[persona] || []).slice(-6)
        hist.push({ role: 'user', text: String(text).slice(0, 2000) })
        niuChats[persona] = hist
        await saveNiu()
        let profile = ''
        try {
          if (fsSvc) {
            const t = await fsSvc.resolve(SKILL_DIR + meta.dir + '/SKILL.md')
            profile = await fsSvc.readText(t)
          }
        } catch (e) {}
        profile = String(profile || '').slice(0, 3000)
        let provider = 'deepseek'
        let model = 'deepseek-chat'
        try {
          if (agentDefaultModel && agentDefaultModel.currentSelection) {
            const sel = await agentDefaultModel.currentSelection()
            if (sel && sel.provider) provider = sel.provider
          }
        } catch (e) {}
        const sys = [
          '你是「' + meta.name + '」——A股知名牛散/投资人物格模拟，基于以下真实公开档案回答选股问题。',
          '【人格档案】\n' + profile,
          '【当前量化全量数据快照（主系统最新）】\n' + (String(snapshot || '') || '（暂无快照）'),
          '【规则】1) 用第一人称、符合人格的语气简短作答（≤300字）；2) 选股建议必须基于快照中的股票；',
          '3) 若做出明确选股决策，在回复末尾附一行 JSON：{"niu_decisions":[{"code":"600000","action":"buy","reason":"一句话"}]}，最多 5 只；',
          '4) 无明确机会时不要编造决策；5) 输出不构成投资建议。',
        ].join('\n')
        const messages = hist.slice(0, -1).map(function (m) {
          return { id: 'niu-h' + Math.random().toString(36).slice(2, 10), role: m.role === 'user' ? 'user' : 'assistant', content: [{ type: 'text', text: m.text }], source: m.role === 'user' ? { kind: 'user' } : { kind: 'model', provider: provider, model: model } }
        })
        messages.push({ id: 'niu-u' + Math.random().toString(36).slice(2, 10), role: 'user', content: [{ type: 'text', text: String(text).slice(0, 2000) }], source: { kind: 'user' } })
        let out = ''
        if (!llm || !llm.stream) throw new Error('llm 服务不可用')
        for await (const c of llm.stream({ provider: provider, model: model, messages: messages, system: sys, temperature: 0.7, maxTokens: 1000 })) {
          if (c && c.type === 'text-delta' && c.text) out += c.text; else if (c && c.type === 'reasoning-delta' && c.text) out += c.text
        }
        out = String(out || '').trim()
        if (!out) out = '（模型未返回内容，请稍后重试）'
        const list = (niuChats[persona] || [])
        list.push({ role: 'assistant', text: out })
        niuChats[persona] = list.slice(-60)
        await saveNiu()
      } finally {
        niuBusy[persona] = false
      }
    }

    function sendJson(res, code, obj) {
      const body = JSON.stringify(obj)
      res.writeHead(code, Object.assign({ 'Content-Type': 'application/json; charset=utf-8' }, CORS))
      res.end(body)
    }
    function readBody(req) {
      return new Promise(function (resolve, reject) {
        let body = ''
        req.setEncoding('utf-8')
        req.on('data', function (c) { body += c })
        req.on('end', function () {
          try { resolve(JSON.parse(body || '{}')) } catch (e) { reject(e) }
        })
        req.on('error', reject)
      })
    }
    function msgText(m) {
      const c = m && m.content
      if (!c) return ''
      if (typeof c === 'string') return c
      if (Array.isArray(c)) {
        return c.map(function (b) { return (b && b.type === 'text' && b.text) ? b.text : '' }).join('')
      }
      return ''
    }
    function textOfContent(content) {
      if (typeof content === 'string') return content
      if (!Array.isArray(content)) return ''
      return content.map(function (p) {
        if (p == null) return ''
        if (typeof p === 'string') return p
        if (p.type === 'text') return String(p.text || '')
        return ''
      }).filter(Boolean).join('\n')
    }
    function isNoise(text) {
      const t = String(text || '').trim()
      if (!t) return true
      if (t.indexOf('Current runtime context. This snapshot supersedes') === 0) return true
      if (t.indexOf('<system-reminder') === 0) return true
      if (t.indexOf('【任务】你是「') === 0) return true
      return false
    }
    function extractMessages(eventsArr, limit) {
      const out = []
      const arr = Array.isArray(eventsArr) ? eventsArr : []
      for (let i = arr.length - 1; i >= 0 && out.length < (limit || 20); i--) {
        const ev = arr[i]
        if (!ev) continue
        let role = null, content = null, ts = null
        if (ev.type === 'user/message' || ev.type === 'assistant/message') {
          const d = ev.data || {}
          const m = d.message && d.message.role ? d.message : d
          role = ev.type === 'user/message' ? 'user' : 'assistant'
          content = m.content
          ts = ev.time != null ? ev.time : (d.ts != null ? d.ts : null)
        } else {
          const msg = ev.message || ev
          role = msg && msg.role
          content = msg && msg.content
          ts = (ev.ts != null ? ev.ts : (msg && msg.ts != null ? msg.ts : null))
        }
        if (role !== 'user' && role !== 'assistant') continue
        const text = textOfContent(content)
        if (isNoise(text)) continue
        out.unshift({ role: role, text: text.slice(0, 4000), ts: ts })
      }
      return out
    }
    function resolveSession(id) {
      if (sessions) {
        const s = sessions.get(id)
        if (s) return s
      }
      if (agents) {
        const a = agents.get(id) || (agents.roots() || []).find(function (x) { return String(x.id) === String(id) })
        if (a && a.session) return a.session
      }
      return null
    }
    function fakeSignal() {
      return { aborted: false, reason: undefined, onabort: null, addEventListener: function () {}, removeEventListener: function () {}, dispatchEvent: function () { return true }, throwIfAborted: function () {} }
    }
    function roleOf(e) {
      if (!e) return null
      const d = e.data || e
      if (d.role === 'user' || d.role === 'assistant') return d.role
      if (e.type === 'user/message') return 'user'
      if (e.type === 'assistant/message') return 'assistant'
      return null
    }
    function textOf(e) {
      if (!e) return ''
      return msgText(e.data || e)
    }
    function isInjected(text) {
      const t = String(text || '')
      if (t.indexOf('<system-reminder') === 0) return true
      if (t.indexOf('Current runtime context') === 0) return true
      if (t.indexOf('【任务】你是「') === 0) return true
      return false
    }
    function queryParam(req, key) {
      const raw = String(req.url || '')
      const q = raw.split('?')[1] || ''
      const parts = q.split('&')
      for (let i = 0; i < parts.length; i++) {
        const kv = parts[i].split('=')
        if (kv.length === 2 && decodeURIComponent(kv[0]) === key) return decodeURIComponent(kv[1])
      }
      return null
    }
    function isLive(id) {
      const liveIds = sessions ? sessions.list().map(function (s) { return s.id }) : []
      return liveIds.indexOf(id) >= 0
    }
    function isCoreLocked(title) {
      return String(title || '').indexOf(CORE_WORD) >= 0
    }
    // ★部署修复：锁定 = 核心会话（永久）或运行中会话（可解锁）
    function isLocked(id, title) {
      if (isCoreLocked(title)) return true
      if (unlockedIds[String(id)]) return false
      return isLive(id)
    }
    // ★面板独立：只写本面板隐藏名单，绝不 archiveSession（GUI/workspace 完全不受影响）
    async function hideOne(sid) {
      markArchived(String(sid))
      return true
    }
    function buildSessions() {
      if (pendingSessions) return pendingSessions
      pendingSessions = (async function () {
        const records = sessionQuery ? await sessionQuery.listSessions() : []
        const sorted = records.slice().sort(function (a, b) { return (b.header.createdAt || 0) - (a.header.createdAt || 0) })
        const top = sorted.slice(0, 60)
        const ids = top.map(function (r) { return r.header.id })
        const titles = {}
        try {
          if (sessionQuery && sessionQuery.readTitleSnapshots) {
            const obs = await sessionQuery.readTitleSnapshots(ids)
            for (let i = 0; i < obs.length; i++) {
              const o = obs[i]
              if (o && o.status === 'fulfilled' && o.value && o.value.title) {
                titles[o.sessionId] = typeof o.value.title === 'string' ? o.value.title : (o.value.title.title || '')
              }
            }
          }
        } catch (e) {}
        const liveIds = sessions ? sessions.list().map(function (s) { return s.id }) : []
        const out = []
        for (let i = 0; i < top.length; i++) {
          const id = top[i].header.id
          if (archivedIds[String(id)]) continue
          const title = String(titles[id] || '')
          out.push({
            id: id,
            title: title || ('会话 ' + String(id).slice(0, 8)),
            preview: title.slice(0, 80),
            current: liveIds.indexOf(id) >= 0,
            locked: isLocked(id, title),
            coreLocked: isCoreLocked(title),
          })
        }
        return { sessions: out }
      })().finally(function () { pendingSessions = null })
      return pendingSessions
    }

    // ---- /quantapi/* 路由（主系统会话/聊天/面板管理）----
    function quantHandler(req, res) {
      const pathname = String(req.url || '').split('?')[0]
      return (async function () {
        try {
          if (req.method === 'OPTIONS') {
            res.writeHead(204, CORS)
            return res.end()
          }
          if (req.method === 'GET' && pathname === '/quantapi/sessions') {
            if (cacheSessions && Date.now() - cacheAt < 5000) return sendJson(res, 200, cacheSessions)
            const data = await buildSessions()
            cacheSessions = data
            cacheAt = Date.now()
            return sendJson(res, 200, data)
          }
          if (req.method === 'GET' && pathname === '/quantapi/recent') {
            const sid = queryParam(req, 'sessionId')
            const limit = parseInt(queryParam(req, 'limit') || '30', 10)
            if (!sid) return sendJson(res, 400, { error: 'need sessionId' })
            // ★部署修复 2026-08-17：sessionQuery.readSurface() 对部分事件格式（data.role/content
            //   而非 data.message）抛「lacks an identified message」→ 改用 sessionPersistence 直读 +
            //   宽容 extractMessages 解析（v13 已验证可靠）。
            let msgs = []
            try {
              const session = resolveSession(sid)
              if (session && typeof session.deriveMessages === 'function') {
                msgs = extractMessages(session.deriveMessages(), limit)
              } else if (session && session.events) {
                msgs = extractMessages(session.events, limit)
              }
            } catch (e) {}
            if (!msgs.length) {
              try {
                if (sessionPersistence && typeof sessionPersistence.readFrom === 'function') {
                  const r = await sessionPersistence.readFrom(sid, 0, fakeSignal())
                  if (r && Array.isArray(r.events)) msgs = extractMessages(r.events, limit)
                }
              } catch (e) {}
            }
            if (!msgs.length) {
              try {
                const sf = sessionQuery ? await sessionQuery.readSurface(sid) : null
                const evs = (sf && Array.isArray(sf.events)) ? sf.events : []
                for (let i = 0; i < evs.length; i++) {
                  const role = roleOf(evs[i])
                  const text = textOf(evs[i])
                  if (role && text && !isInjected(text)) msgs.push({ role: role, text: text })
                }
              } catch (e) {}
            }
            return sendJson(res, 200, { messages: msgs.slice(-limit) })
          }
          if (req.method === 'POST' && pathname === '/quantapi/restore-all') {
            archivedIds = {}
            await saveStore()
            cacheSessions = null
            return sendJson(res, 200, { ok: true, restored: true })
          }
          if (req.method === 'POST' && pathname === '/quantapi/chat2') {
            const body = await readBody(req)
            const text = String(body.text || '').trim()
            const sid = String(body.sessionId || '')
            if (!text) return sendJson(res, 400, { ok: false, error: 'need text' })
            if (!sid) return sendJson(res, 400, { ok: false, error: 'need sessionId' })
            if (!agents) return sendJson(res, 503, { ok: false, error: 'agents 服务不可用' })
            // ★部署修复 2026-08-17：headless 子进程方案在当前 dsh 版本不支持 --resume，
            //   改为进程内：live → followup；持久化 → agents.resume；不存在 → agents.create 新建
            //   （web 原生格式，兼容会话校验）。回复写回同一会话，控制台 /quantapi/recent 可读。
            try {
              const doFollowup = async function (agent) {
                if (!agent || typeof agent.followup !== 'function') throw new Error('会话 agent 不可用')
                // ★2026-08-18 修复：followup 必须携带唯一 id —— 旧版不带 id（id===undefined），
                //   一旦历史残留消息卡在 pending 队列，后续 followup 全部撞 "message "undefined" is already pending"
                const fid = 'chat2-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10)
                agent.followup({ id: fid, role: 'user', content: [{ type: 'text', text: text }], source: { kind: 'user' }, ts: Date.now() })
              }
              const selection = agentDefaultModel && agentDefaultModel.currentSelection ? await agentDefaultModel.currentSelection() : null
              const agentOptions = selection ? { provider: selection.provider, model: selection.model } : {}
              let agent = null
              let created = false
              try { agent = agents.get(sid) || (agents.roots() || []).find(function (a) { return String(a.id) === sid }) || null } catch (e) { agent = null }
              if (!agent && typeof agents.resume === 'function') {
                try {
                  // ★2026-08-17 实测：agents.resume() 返回 { agent, dispose }，需解包取 .agent
                  const resumed = await agents.resume({ resumeSessionId: sid, agentOptions: agentOptions })
                  agent = (resumed && resumed.agent) || resumed || null
                } catch (e) {
                  agent = null
                }
              }
              if (!agent && typeof agents.create === 'function') {
                // 会话不存在 → 由 web HARNESS 新建（格式保证兼容）。
                // ★2026-08-17 修复：必须 mount agentPreset（否则 agent 无工具/提示词/技能目录，
                //   loop 无法正常产出）；cwd 指向仓库根（读 AGENTS.md 与代码）。
                try {
                  const REPO_ROOT = require('path').join(DSH_HOME, '..', '..')
                  const composeSetup = async function (agentCtx) {
                    try {
                      if (agentPresets && typeof agentPresets.resolve === 'function') {
                        const resolved = await agentPresets.resolve(undefined)
                        if (resolved && typeof agentPresets.mount === 'function') {
                          await agentPresets.mount(agentCtx, resolved.id)
                        }
                      }
                    } catch (e) {
                      ctx.logger && ctx.logger.warn('[quant-bridge] preset mount failed: ' + String((e && e.message) || e))
                    }
                  }
                  const createdAgent = await agents.create({
                    sessionId: sid,
                    agentOptions: agentOptions,
                    meta: { cwd: REPO_ROOT },
                    setup: composeSetup,
                  })
                  agent = (createdAgent && createdAgent.agent) || createdAgent || null
                  created = true
                } catch (e) {
                  return sendJson(res, 500, { ok: false, error: '会话创建失败: ' + String((e && e.message) || e).slice(0, 200) })
                }
              }
              if (!agent) return sendJson(res, 404, { ok: false, error: '未找到会话 agent: ' + sid.slice(0, 18) + '…' })
              // ★2026-08-18 自愈「message "undefined" is already pending」死锁：
              //   旧版 followup 不带 id，若某次消息无人应答/进程中断，该残留（id===undefined）会永远
              //   卡在 pending 队列，导致该会话后续所有消息 500。此处仅清除「无 id 残留」并中止因此
              //   卡死的当前轮次（正常轮次的消息都有 id，不会命中，无副作用）。
              try {
                if (agent.inbox) {
                  let residue = false
                  for (const _t of ['nextStep', 'nextTurn']) {
                    const _list = agent.inbox[_t]
                    if (!Array.isArray(_list)) continue
                    for (const _m of _list) {
                      if (_m && _m.id == null) {
                        try { agent.inbox.remove(_m.id) } catch (e2) {}
                        residue = true
                      }
                    }
                  }
                  if (residue && agent.status === 'running' && typeof agent.cancel === 'function') {
                    agent.cancel({ kind: 'user' })
                  }
                }
              } catch (e3) {}
              await doFollowup(agent)
              return sendJson(res, 200, { ok: true, accepted: true, created: created })
            } catch (e) {
              return sendJson(res, 500, { ok: false, error: String((e && e.message) || e).slice(0, 200) })
            }
          }
          if (req.method === 'POST' && pathname === '/quantapi/delete') {
            const body = await readBody(req)
            const sid = body.sessionId
            if (!sid) return sendJson(res, 400, { ok: false, error: 'need sessionId' })
            let title = ''
            try {
              const t = sessionQuery ? await sessionQuery.readTitle(String(sid)) : null
              if (t && typeof t === 'object' && t.title) title = String(t.title)
            } catch (e) {}
            if (isLocked(String(sid), title)) return sendJson(res, 403, { ok: false, error: '会话锁定中，不可删除（核心会话永久锁 / 运行中需先解锁）' })
            await hideOne(sid)
            cacheSessions = null
            return sendJson(res, 200, { ok: true, archived: true, panelOnly: true })
          }
          if (req.method === 'POST' && pathname === '/quantapi/delete-batch') {
            const body = await readBody(req)
            const ids = Array.isArray(body.sessionIds) ? body.sessionIds : []
            if (!ids.length) return sendJson(res, 400, { ok: false, error: 'need sessionIds' })
            let deleted = 0
            const skipped = []
            for (let i = 0; i < ids.length; i++) {
              const sid = String(ids[i])
              let title = ''
              try {
                const t = sessionQuery ? await sessionQuery.readTitle(sid) : null
                if (t && typeof t === 'object' && t.title) title = String(t.title)
              } catch (e) {}
              if (isLocked(sid, title)) { skipped.push({ id: sid, title: title, reason: 'locked' }); continue }
              await hideOne(sid)
              deleted++
            }
            cacheSessions = null
            return sendJson(res, 200, { ok: true, deleted: deleted, skipped: skipped, panelOnly: true })
          }
          if (req.method === 'POST' && pathname === '/quantapi/clear-all') {
            const data = await buildSessions()
            const list = (data && data.sessions) || []
            let deleted = 0
            let lockedCount = 0
            for (let i = 0; i < list.length; i++) {
              const s = list[i]
              if (s.locked) { lockedCount++; continue }
              await hideOne(s.id)
              deleted++
            }
            cacheSessions = null
            return sendJson(res, 200, { ok: true, deleted: deleted, locked: lockedCount, panelOnly: true })
          }
          if (req.method === 'POST' && pathname === '/quantapi/unlock') {
            const body = await readBody(req)
            const sid = String(body.sessionId || '')
            if (!sid) return sendJson(res, 400, { ok: false, error: 'need sessionId' })
            let title = ''
            try {
              const t = sessionQuery ? await sessionQuery.readTitle(sid) : null
              if (t && typeof t === 'object' && t.title) title = String(t.title)
            } catch (e) {}
            if (isCoreLocked(title)) return sendJson(res, 403, { ok: false, error: '核心会话（主系统）永久锁死，不可解锁' })
            unlockedIds[String(sid)] = true
            await saveStore()
            cacheSessions = null
            return sendJson(res, 200, { ok: true, unlocked: true })
          }
          return sendJson(res, 404, { error: 'quant route not found' })
        } catch (e) {
          return sendJson(res, 500, { error: String((e && e.message) || e) })
        }
      })()
    }

    // ---- /niuapi/* 路由（牛散 persona 会话）----
    function niuHandler(req, res) {
      const pathname = String(req.url || '').split('?')[0]
      return (async function () {
        try {
          if (req.method === 'OPTIONS') {
            res.writeHead(204, CORS)
            return res.end()
          }
          if (req.method === 'GET' && pathname === '/niuapi/sessions') {
            const list = Object.keys(PERSONAS).map(function (id) {
              const m = PERSONAS[id]
              const hist = (niuChats[id] || [])
              const last = hist[hist.length - 1]
              return {
                id: id,
                name: m.name,
                tag: '',
                preview: last ? String(last.text).slice(0, 60) : '未开聊 —— 首次发言自动建档',
              }
            })
            return sendJson(res, 200, { personas: list })
          }
          if (req.method === 'GET' && pathname === '/niuapi/recent') {
            const persona = queryParam(req, 'persona')
            if (!persona) return sendJson(res, 400, { error: 'need persona' })
            const msgs = (niuChats[persona] || []).slice(-30)
            return sendJson(res, 200, { messages: msgs, busy: !!niuBusy[persona] })
          }
          if (req.method === 'POST' && pathname === '/niuapi/chat') {
            const body = await readBody(req)
            const persona = String(body.persona || '')
            const text = String(body.text || '').trim()
            const snapshot = String(body.snapshot || '')
            if (!PERSONAS[persona]) return sendJson(res, 400, { ok: false, error: '未知 persona：' + persona })
            if (!text) return sendJson(res, 400, { ok: false, error: 'need text' })
            niuGenerate(persona, text, snapshot).catch(function () {})
            return sendJson(res, 200, { ok: true, accepted: true })
          }
          return sendJson(res, 404, { error: 'niu route not found' })
        } catch (e) {
          return sendJson(res, 500, { error: String((e && e.message) || e) })
        }
      })()
    }

    ctx.effect(function () {
      loadStore()
      const regs = []
      regs.push(ctx.webServer.register({ kind: 'prefix', path: '/quantapi', handler: quantHandler }))
      regs.push(ctx.webServer.register({ kind: 'prefix', path: '/niuapi', handler: niuHandler }))
      return function () {
        regs.forEach(function (r) { if (typeof r === 'function') r() })
      }
    })
  },
}
