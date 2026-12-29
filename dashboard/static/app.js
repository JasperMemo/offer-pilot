const $ = selector => document.querySelector(selector);
const pages = { today: '今日待办', jobs: '全部岗位', materials: '简历与材料', archive: '归档' };
const states = ['待决定', '沟通中', '准备简历', '已发简历', '面试中', 'Offer与谈薪', '已结束'];
const jdLabels = { missing: 'JD 缺失', partial: 'JD 不完整', ready: 'JD 就绪', conflict: 'JD 冲突' };
const icons = {
  today: 'M9 5h11M9 12h11M9 19h11M2 4l2 2 3-4M2 11l2 2 3-4M2 18l2 2 3-4',
  jobs: 'M4 7h16q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V9q0-2 2-2ZM8 7V5q0-2 2-2h4q2 0 2 2v2M2 12q10 4 20 0M12 13v3',
  materials: 'M5 2h9l5 5v15H5ZM14 2v6h5M9 12h6M9 16h6',
  archive: 'M2 4h20v5H2ZM4 9v11h16V9M10 13h4',
  sync: 'M3 6h17l-4-4M21 18H4l4 4M21 6v6M3 18v-6',
  moon: 'M21 13A9 9 0 0 1 11 3a9.3 9.3 0 1 0 10 10Z',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  refresh: 'M20 11a8 8 0 1 0-2 7M20 4v7h-7',
  settings: 'M3 6h4m4 0h10M3 18h10m4 0h4M3 12h10m4 0h4M11 6a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM17 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM17 18a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z',
  star: 'M12 2l3 6.5 7 1-5 5 1 7-6-3.5-6 3.5 1-7-5-5 7-1Z',
  calendar: 'M4 5h16v16H4ZM4 10h16M8 3v4m8-4v4M9 15l2 2 4-4',
  close: 'M6 6l12 12M6 18 18 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  arrow: 'M5 12h14m-6-6 6 6-6 6',
  upload: 'M3 15v5h18v-5M12 16V3M6 9l6-6 6 6',
  copy: 'M9 8h12v13H9ZM15 5V3H3v13h3',
  image: 'M3 4h18v16H3ZM3 17l6-6 4 4 3-3 5 5M17 8a1 1 0 1 1-2 0 1 1 0 1 1 2 0',
  check: 'M4 12l5 5L20 6',
};

let meta, board, byId, active, archived;
let page = 'today';
const selected = new Set();
const modal = $('#modal');
const drawer = $('#drawer');
const feedback = $('#feedback');
const header = {
  'X-Board-Token': $('meta[name="board-key"]').content,
  'X-Board-Instance': $('meta[name="board-instance"]').content,
};

async function api(path, body) {
  if (!path.startsWith('/api/')) throw Error('无效的接口路径');
  const response = await fetch(path, {
    mode: 'same-origin', redirect: 'error',
    method: body ? 'POST' : 'GET',
    headers: body ? { ...header, 'Content-Type': 'application/json' } : header,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 401 && response.headers.get('X-Board-Refresh') === 'reload') {
    location.reload();
    throw Error('本地服务已重启，正在重新加载…');
  }
  const result = await response.json();
  if (!response.ok) {
    const hint = response.status === 409 ? ' 请刷新后核对。' : '';
    const error = Error((result.error?.message || '请求失败') + hint);
    error.code = result.error?.code;
    throw error;
  }
  return result;
}

const command = body => api('/api/command', body);
const versioned = job => ({ job_id: job.id, version: job.version, request_id: crypto.randomUUID() });
const progress = (job, action, payload = {}) => command({ op: 'progress', ...versioned(job), action, payload });

function el(tag, className = '', ...children) {
  const node = document.createElement(tag);
  node.className = className;
  node.append(...children);
  return node;
}
const box = (name, ...children) => el('div', name, ...children);
const hint = text => el('p', 'muted', text);
const row = (...items) => box('row', ...items);
const spread = (...items) => box('row spread', ...items);
const field = (name, control) => el('label', 'field', name, control);
const pill = (text, tone = '') => el('span', 'pill ' + tone, text);
const statePill = job => pill(job.state, 'state-' + states.indexOf(job.state));
const jdPill = status => pill(jdLabels[status], status);
const options = items => Object.fromEntries(items.map(value => [value, value]));

function icon(name) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  const path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', icons[name]);
  svg.append(path);
  return svg;
}

let noticeTimer;
function notify(text, error = false) {
  clearTimeout(noticeTimer);
  (drawer.open ? drawer : modal.open ? modal : document.body).append(feedback);
  feedback.textContent = text;
  feedback.className = error ? 'error' : '';
  feedback.hidden = false;
  noticeTimer = setTimeout(() => { feedback.hidden = true; }, error ? 6500 : 2800);
}

async function run(action, control) {
  if (control?.disabled) return;
  if (control) control.disabled = true;
  try {
    await action();
  } catch (error) {
    notify(error.message, true);
  } finally {
    if (control) control.disabled = false;
  }
}

function button(text, action, cls = '', symbol = '') {
  const node = el('button', cls, text);
  node.type = 'button';
  if (symbol) node.prepend(icon(symbol));
  node.addEventListener('click', () => run(action, node));
  return node;
}
function write(text, action, cls) {
  const node = button(text, action, cls);
  node.disabled = meta.monitor_only;
  return node;
}
function tool(name, label, action) {
  const node = button('', action, 'icon', name);
  node.title = label;
  node.setAttribute('aria-label', label);
  return node;
}
function input(placeholder = '', type = 'text') {
  const node = el('input');
  node.type = type;
  node.placeholder = placeholder;
  node.autocomplete = 'off';
  return node;
}
function area(placeholder, value = '', rows = 4) {
  const node = el('textarea');
  Object.assign(node, { placeholder, value, rows });
  return node;
}
function select(labels, value, change) {
  const node = el('select');
  for (const [key, text] of Object.entries(labels)) node.add(new Option(text, key));
  if (value !== undefined) node.value = value;
  if (change) node.addEventListener('change', () => change(node.value));
  return node;
}
function form(text, action, ...children) {
  const node = el('form', 'stack', ...children);
  const submit = el('button', 'primary', text);
  submit.disabled = meta.monitor_only;
  node.append(box('end', submit));
  node.addEventListener('submit', event => {
    event.preventDefault();
    run(action, submit);
  });
  return node;
}
function dialogTitle(dialog, text) {
  const title = el('h2', '', text);
  title.id = dialog.id + '-title';
  return box('dialog-title', title, tool('close', '关闭', () => dialog.close()));
}
function showModal(title, ...content) {
  modal.className = '';
  modal.replaceChildren(dialogTitle(modal, title), box('stack inset', ...content));
  modal.showModal();
  modal.scrollTop = 0;
}
for (const dialog of [modal, drawer]) {
  dialog.addEventListener('close', () => {
    dialog.replaceChildren();
    if (dialog === drawer) current = null;
  });
}

function themeButton() {
  const dark = document.documentElement.dataset.theme === 'dark';
  const node = tool(dark ? 'sun' : 'moon', dark ? '切换浅色' : '切换深色', () => {
    const theme = dark ? 'light' : 'dark';
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('theme', theme); } catch { /* Session only. */ }
    const next = themeButton();
    node.replaceWith(next);
    next.focus();
  });
  return node;
}

function navigate(next) {
  const switched = page !== next;
  page = next;
  for (const tab of $('nav').children) {
    const chosen = tab.dataset.page === page;
    tab.setAttribute('aria-current', chosen ? 'page' : 'false');
    $('#' + tab.dataset.page).hidden = !chosen;
  }
  document.title = pages[page] + ' · 职引 OfferPilot';
  if (switched) window.scrollTo(0, 0);
}
function pageTitle(name, extra = '') {
  return box('page-title row spread', el('h1', '', pages[name]), extra);
}
function empty(symbol, title, sub, action = '') {
  return box('empty', box('stamp', icon(symbol)), el('strong', '', title), hint(sub), action);
}

let loadId = 0;
let fileScan = 0;
async function loadBoard(refreshFiles = false) {
  const id = ++loadId;
  const result = await api('/api/board');
  if (id !== loadId) return;
  board = result;
  byId = new Map(board.jobs.map(job => [job.id, job]));
  active = board.jobs.filter(job => job.state !== '已结束');
  archived = board.jobs.filter(job => job.state === '已结束');
  selected.clear();
  $('#welcome').hidden = true;
  $('nav').hidden = false;
  $('#tools').replaceChildren(
    button('同步队列 · ' + board.sync_pending_count, syncQueue, 'sync', 'sync'),
    tool('refresh', '刷新', async () => { await start(); notify('已刷新'); }),
    tool('settings', '设置', settings),
    themeButton(), write('＋ 导入岗位', importJobs, 'primary')
  );
  renderToday();
  renderJobs(false);
  renderJobs(true);
  navigate(page);
  if (refreshFiles) {
    const scan = ++fileScan;
    $('#materials').replaceChildren(pageTitle('materials'), hint('正在读取材料…'));
    // Keep navigation independent of the filesystem scan.
    api('/api/materials').then(result => {
      if (scan !== fileScan) return;
      renderMaterials(result);
    }).catch(error => {
      if (scan === fileScan) $('#materials').replaceChildren(pageTitle('materials'), hint(error.message));
    });
  }
}

async function start() {
  meta = await api('/api/meta');
  $('#readonly').hidden = !meta.monitor_only;
  if (meta.initialized) return loadBoard(true);
  onboarding();
}

function presetChooser() {
  const tracks = box('row');
  const preview = key => tracks.replaceChildren(...meta.presets[key].role_tracks.map(name => pill(name)));
  const control = select(Object.fromEntries(Object.entries(meta.presets).map(
    ([key, value]) => [key, value.label]
  )), meta.profile_preset, preview);
  preview(control.value);
  return { control, view: box('stack', field('行业预设', control), tracks) };
}

const tiers = {
  lite: '轻量极简档 · 应届/实习单简历',
  standard: '标准实用档 · 通用社招',
  pro: '全功能领航档 · 多 Agent 全开',
};
const modules = {
  evidence_ledger: '经历事实核验', resume_tailoring: '岗位简历定制', knowledge_distill: '知识沉淀',
  multi_agent_skills: '多 Agent 协作', interview_review: '面试复盘',
};

function tierChooser(customize = false) {
  const toggles = {};
  const description = hint('');
  const control = select(tiers, meta.workflow_tier || 'standard', tier => update(tier));
  control.setAttribute('aria-label', '求职复杂度');
  const view = box('stack compact', field('求职复杂度', control), description);
  if (customize) {
    const switches = box('switches');
    for (const [key, label] of Object.entries(modules)) {
      const toggle = input('', 'checkbox');
      toggle.setAttribute('role', 'switch');
      toggles[key] = toggle;
      switches.append(el('label', 'row', toggle, label));
    }
    view.append(switches, hint('切换档位会恢复该档默认开关。关闭模块会简化流程，已有资料仍会保留。'));
  }
  function update(tier, enabled = meta.workflow_tiers[tier].enabled_modules) {
    description.textContent = {
      lite: '默认用一份通用简历，收起事实底盘，跳过逐岗定制、知识沉淀与多 Agent 协作，保留面试复盘。',
      standard: '默认核验经历、按岗位定制简历，开启多 Agent 协作和面试复盘。',
      pro: '默认开启全部模块，包括将面试经验和项目复盘沉淀为知识库。',
    }[tier];
    for (const [key, toggle] of Object.entries(toggles)) toggle.checked = enabled[key];
  }
  update(control.value, meta.enabled_modules);
  return { control, view, values: () => Object.fromEntries(Object.entries(toggles).map(([k, t]) => [k, t.checked])) };
}

const modes = {
  clipboard: '剪贴板零配置（豆包 / Kimi / DeepSeek 网页版）',
  api: '标准国内 API（密钥仅写 .env）',
  mcp: '本地 Agent MCP',
};
function providerFields() {
  const providers = meta.providers.filter(item => item.type === 'openai_compatible' && item.api_key_env);
  const selectedName = Object.values(meta.ai_routing).find(name => providers.some(p => p.name === name));
  const key = input('留空则保留已有密钥', 'password');
  key.autocomplete = 'new-password';
  const provider = select(Object.fromEntries(providers.map(p => [p.name, p.name + ' · ' + p.model])),
    selectedName, () => { key.value = ''; });
  const view = box('stack', field('API 服务', provider), field('API 密钥（选填）', key));
  const value = () => providers.find(item => item.name === provider.value);
  return { view, key, value };
}

function onboarding() {
  const welcome = $('#welcome');
  welcome.hidden = false;
  $('nav').hidden = true;
  for (const name in pages) $('#' + name).hidden = true;
  $('#tools').replaceChildren(themeButton());
  const path = input(meta.workspace_configured ? '留空使用启动时指定的目录' : '粘贴本机目录的完整路径');
  const preset = presetChooser();
  const tier = tierChooser();
  const provider = providerFields();
  const mode = select(modes, 'clipboard', value => { provider.view.hidden = value !== 'api'; });
  provider.view.hidden = true;

  async function finish(action) {
    const data = { action, workspace: path.value.trim() };
    if (action === 'init') {
      Object.assign(data, { preset: preset.control.value, workflow_tier: tier.control.value, provider_mode: mode.value });
      if (mode.value === 'api') {
        const service = provider.value();
        if (!service) throw Error('请先配置 API 服务');
        Object.assign(data, { provider: service.name, api_key_env: service.api_key_env, api_key: provider.key.value.trim() });
      }
    }
    meta = await api('/api/onboarding', data);
    provider.key.value = '';
    await loadBoard(true);
    welcome.replaceChildren();
  }

  function step(index) {
    const titles = ['选择工作区', '选择方向与求职复杂度', '选择 AI 接入方式'];
    const steps = box('steps', ...['工作区', '求职偏好', 'AI 接入'].map((label, i) =>
      box(i <= index ? 'on' : '', el('span', '', i < index ? icon('check') : String(i + 1)), label)));
    const checkPath = () => {
      if (!path.value.trim() && !meta.workspace_configured) {
        path.focus();
        throw Error('请填写工作区路径');
      }
    };
    const content = [
      [hint('请使用代码仓库以外的本机目录。简历、岗位和个人资料都保存在你的工作区。'),
        field('工作区路径', path),
        write('打开已有工作区', () => { checkPath(); return finish('switch'); }, 'link')],
      [hint('行业和档位都可以在设置中调整。'), preset.view, tier.view],
      [hint('你可以先用剪贴板，把任务包手动交给网页 AI。'), field('接入方式', mode), provider.view],
    ];
    const next = write(index === 2 ? '进入看板' : '下一步 →', () => {
      checkPath();
      if (index < 2) step(index + 1);
      else return finish('init');
    }, 'primary');
    welcome.replaceChildren(steps, index === 1 ? '' : box('flight', $('.brand img').cloneNode()), el('h1', '', titles[index]),
      ...content[index], spread(index ? button('上一步', () => step(index - 1)) : hint('新建工作区'), next));
  }
  step(0);
}

function copyCard(title, text, selector = '') {
  const output = area('', text, 5);
  output.readOnly = true;
  output.hidden = true;
  output.setAttribute('aria-label', title);
  const toggle = button(title, () => { output.hidden = !output.hidden; }, 'plain', 'materials');
  const action = button('复制', () => copy(output.value, output, false), 'soft', 'copy');
  action.setAttribute('aria-label', '复制' + title);
  if (selector) selector.addEventListener('change', () => { output.value = meta.agent_bundle.cli_commands[selector.value]; });
  return box('copy-card stack compact', spread(toggle, row(selector, action)), output);
}

function agentPanel() {
  const bundle = meta.agent_bundle;
  if (!bundle) return box('notice', '暂无接入配置。请在已初始化的工作区中刷新看板。');
  const commands = bundle.cli_commands;
  const target = select(options(Object.keys(commands)));
  target.setAttribute('aria-label', '本地 Agent 客户端');
  return box('stack compact', el('h3', '', '接入本地 Agent（已自动填入当前工作区路径）'),
    hint('点击名称可查看内容。配置包含本地路径，仅交给可信客户端。'),
    copyCard('求职管家安装提示词', bundle.steward_install_prompt),
    copyCard('MCP 配置 · JSON', bundle.mcp_json_snippet),
    copyCard('Codex 配置 · TOML', bundle.codex_toml_snippet),
    copyCard('OpenCode 配置 · JSON', bundle.opencode_snippet),
    copyCard('offer-pilot setup-agent', commands[target.value], target),
    hint('命令需在本地手动执行。去掉 --apply 可先预览配置变更。'));
}

function settings() {
  const preset = presetChooser();
  const tier = tierChooser(true);
  const provider = providerFields();
  const status = box('list', ...meta.providers.map(p =>
    spread(box('', el('strong', '', p.name), hint([p.model, p.api_key_masked].filter(Boolean).join(' · '))),
      pill(p.ready ? '可用' : '未就绪', p.ready ? 'ready' : ''))));
  const save = () => saveModal(async () => {
    const data = { config: {
      profile_preset: preset.control.value, workflow_tier: tier.control.value, enabled_modules: tier.values(),
    } };
    if (provider.key.value.trim()) data.secrets = { [provider.value().api_key_env]: provider.key.value.trim() };
    meta = await api('/api/settings', data);
    provider.key.value = '';
    modal.close();
    await loadBoard(true);
    notify('设置已保存');
  });
  showModal('设置', form('保存设置', save, preset.view,
    box('stack section', el('h3', '', '求职复杂度与模块开关'), tier.view),
    el('details', 'section', el('summary', '', 'AI 服务与密钥 · ' + modes[meta.provider_mode]),
      box('stack', status, provider.value() ? provider.view : '', hint('新密钥仅写入工作区 .env，服务路由保持不变。')))),
    box('section', agentPanel()));
  modal.className = 'wide';
}

function safeUrl(value) {
  if (!/^https?:\/\/[^\s/]/i.test(value)) return false;
  try {
    const url = new URL(value);
    return Boolean(url.hostname && !url.username && !url.password);
  } catch { return false; }
}

function importJobs() {
  const tabs = box('import-tabs');
  const views = [batchImport(), addJob(), screenshotImport(), channels()];
  function activate(index) {
    views.forEach((view, i) => {
      view.hidden = i !== index;
      tabs.children[i].setAttribute('aria-pressed', String(i === index));
    });
    modal.scrollTop = 0;
  }
  ['表格批量导入', '单条链接 / 粘贴', '岗位截图转录', '合规通道与接 Agent'].forEach((name, i) => {
    tabs.append(button(name, () => activate(i), 'quiet'));
  });
  activate(0);
  showModal('导入岗位', tabs, ...views);
  modal.className = 'wide import';
}

function channels() {
  const boundaries = meta.agent_bundle?.compliance_boundaries;
  const card = (name, type, items) => box('boundary ' + type, el('h3', '', name),
    el('ul', '', ...items.map(text => el('li', '', text))));
  return box('stack', boundaries ? box('pair',
    card('可用通道', 'ready', boundaries.green), card('禁止操作', 'conflict', boundaries.red)) : '',
    agentPanel());
}

function readFile(file, maxMB = 5) {
  if (file.size > maxMB * 1024 * 1024) throw Error('请将文件缩小至 ' + maxMB + ' MB 以内');
  if (!file.size) throw Error('文件为空，请重新选择');
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener('error', () => reject(Error('无法读取文件，请重新选择')));
    reader.addEventListener('load', () => resolve(reader.result.split(',')[1]));
    reader.readAsDataURL(file);
  });
}

function filePicker(accept, choose) {
  const picker = input('', 'file');
  picker.accept = accept;
  picker.hidden = true;
  picker.addEventListener('change', () => {
    const [file] = picker.files;
    picker.value = '';
    if (file) run(() => choose(file));
  });
  return picker;
}

function dropzone(title, subtitle, accept, choose, symbol) {
  const picker = filePicker(accept, choose);
  const trigger = button(box('description', el('strong', '', title), hint(subtitle)), () => picker.click(), 'dropzone', symbol);
  trigger.addEventListener('dragover', event => {
    event.preventDefault();
    trigger.classList.add('over');
  });
  trigger.addEventListener('dragleave', () => trigger.classList.remove('over'));
  trigger.addEventListener('drop', event => {
    event.preventDefault();
    trigger.classList.remove('over');
    const files = event.dataTransfer.files;
    if (files.length === 1) run(() => choose(files[0]));
    else notify('一次请选择一个文件', true);
  });
  return box('', picker, trigger);
}

async function saveModal(action) {
  const preventClose = event => event.preventDefault();
  modal.addEventListener('cancel', preventClose);
  modal.inert = true;
  try {
    await action();
  } finally {
    modal.inert = false;
    modal.removeEventListener('cancel', preventClose);
  }
}

async function finishImport(message) {
  modal.close();
  try {
    await loadBoard();
    notify(message);
  } catch (error) {
    notify(message + '。刷新失败，请手动刷新。' + error.message, true);
  }
}

function batchImport() {
  const preview = box('stack result');
  const formats = '.xlsx,.csv,.md,.markdown,.json,.jsonl,.txt';
  let revision = 0;
  async function choose(file) {
    const id = ++revision;
    preview.replaceChildren(hint('正在解析 ' + file.name + '…'));
    try {
      if (!formats.split(',').some(ext => file.name.toLowerCase().endsWith(ext))) throw Error('请选择支持的表格或文本文件');
      const payload = { filename: file.name, content_base64: await readFile(file) };
      const result = await api('/api/import/preview', payload);
      if (id !== revision || !preview.isConnected) return;
      const { total, deduped, risk_flagged, preview_items } = result;
      const table = el('table', 'import-table',
        el('thead', '', el('tr', '', ...['岗位 / 公司', '地点 / 薪资', '渠道', 'JD', '风险提示'].map(t => el('th', '', t)))));
      const rows = el('tbody');
      for (const item of preview_items) {
        const risks = item.risk_reasons || [];
        rows.append(el('tr', '',
          el('td', '', el('strong', '', item.title), hint(item.company)),
          el('td', '', item.location || item.city_group || '—', hint(item.salary_text || '')),
          el('td', '', item.channel || '—'), el('td', '', jdPill(item.jd_status)),
          el('td', '', risks.length ? row(...risks.map(text => pill(text, 'gold'))) : '—')));
      }
      table.append(rows);
      const commit = write('确认批量入库', () => saveModal(async () => {
        const saved = await api('/api/import/commit', payload);
        await finishImport('新增 ' + saved.created + ' 条 · 更新 ' + saved.updated + ' 条 · JD 冲突 ' + saved.jd_conflicts + ' 条');
      }), 'primary');
      if (!deduped) commit.disabled = true;
      preview.replaceChildren(hint(file.name),
        spread(el('strong', '', '共 ' + total + ' 条 · 去重后 ' + deduped + ' 条 · 风险提示 ' + risk_flagged + ' 条'),
          pill('预览 ' + preview_items.length + ' 条', risk_flagged ? 'gold' : 'ready')),
        box('table-scroll', table), spread(hint('确认后导入全部去重结果，风险岗位也会保留。'), commit));
    } catch (error) {
      if (id === revision) preview.replaceChildren(box('notice', error.message));
    }
  }
  return box('stack', dropzone('拖入文件，或点击选择', 'Excel (.xlsx) / CSV / Markdown / JSON / JSONL / TXT · 最大 5 MB',
    formats, choose, 'upload'), hint('从获准使用的职位表开始。先预览去重结果和风险提示，再确认入库。'), preview);
}

function screenshotImport() {
  const prompt = area('', '', 5);
  prompt.hidden = prompt.readOnly = true;
  prompt.setAttribute('aria-label', '转录提示词');
  const raw = area('粘贴完整回复，包括 job_import_v1 结果代码块', '', 4);
  const thumbnail = box('row result');
  const preview = box('stack result');
  const recognize = button('用已配视觉 API 直接识别', () => {
    if (!image) throw Error('请先选择截图');
    return parse('/api/import/screenshot-recognize', image);
  }, 'soft', 'image');
  recognize.disabled = true;
  let image, imageId = 0, revision = 0;
  function reset() {
    revision++;
    preview.replaceChildren();
  }
  raw.addEventListener('input', reset);
  async function choose(file) {
    const id = ++imageId;
    reset();
    image = null;
    recognize.disabled = true;
    thumbnail.replaceChildren(hint('正在读取图片…'));
    try {
      if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) throw Error('请选择 PNG、JPEG 或 WebP 截图');
      const image_base64 = await readFile(file, 4);
      // Decode locally without loading a data URI through img-src.
      const bitmap = await createImageBitmap(file);
      try {
        if (id !== imageId || !thumbnail.isConnected) return;
        const canvas = el('canvas');
        const scale = Math.min(1, 800 / Math.max(bitmap.width, bitmap.height));
        canvas.width = Math.max(1, Math.round(bitmap.width * scale));
        canvas.height = Math.max(1, Math.round(bitmap.height * scale));
        canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        canvas.setAttribute('aria-label', '截图预览');
        thumbnail.replaceChildren(canvas, box('description', file.name, hint('仅本地预览 · ' + size(file.size))));
        image = { image_base64, mime_type: file.type };
        recognize.disabled = false;
      } finally {
        bitmap.close();
      }
    } catch (error) {
      if (id === imageId) thumbnail.replaceChildren(box('notice', error.message));
    }
  }
  async function parse(path, payload) {
    const id = ++revision;
    preview.replaceChildren(hint('正在生成岗位预览…'));
    try {
      const { ok, schema, data, warnings } = await api(path, payload);
      if (id !== revision || !preview.isConnected) return;
      if (!ok || schema !== 'job_import_v1') throw Error('请核对回复是否包含完整的岗位转录结果。');
      const apply = write('确认入库', () => saveModal(async () => {
        const saved = await api('/api/import/screenshot-apply', { data, confirmed: true });
        await finishImport((saved.created ? '已导入' : '已匹配已有岗位') + ' · ' + saved.job.title +
          (saved.jd?.status === 'conflict' ? ' · 请核对 JD 冲突' : ''));
      }), 'primary');
      preview.replaceChildren(box('preview stack compact',
        spread(el('h3', '', data.title), pill('待核对', 'gold')),
        el('strong', '', data.company), hint([data.location || '地点待核实', data.salary_text || '薪资待核实',
          data.channel, data.role_track].filter(Boolean).join(' · ')),
        data.source_url ? hint(data.source_url) : '',
        data.jd_body ? el('pre', '', data.jd_body) : hint('未提供 JD 正文'),
        data.notes ? hint(data.notes) : '', data.risk ? box('notice', '风险提示 · ' + data.risk) : hint('未标注风险'),
        ...warnings.map(text => box('notice', text)), spread(hint('请对照截图核实内容，确认后写入工作区。'), apply)));
      if (!view.hidden) preview.scrollIntoView({ block: 'nearest' });
    } catch (error) {
      if (id === revision) {
        preview.replaceChildren(box('notice', error.code === 'missing_api_key'
          ? '当前视觉服务未配置密钥。可在设置中检查 AI 服务与密钥，或复制转录提示词，使用网页 AI 回复。'
          : error.message));
        if (!view.hidden) preview.scrollIntoView({ block: 'nearest' });
      }
    }
  }
  const getPrompt = button('复制转录提示词去豆包 / Kimi', async () => {
    const result = await api('/api/import/screenshot-prompt', {});
    if (prompt.isConnected && !view.hidden) await copy(result.prompt, prompt);
  }, '', 'copy');
  const view = box('stack',
    dropzone('点击、拖入或按 Ctrl+V 粘贴截图', 'PNG / JPEG / WebP · 最大 4 MB',
      'image/png,image/jpeg,image/webp', choose, 'image'), thumbnail,
    row(getPrompt, recognize),
    hint('网页 AI 需手动附上截图。点击直接识别将把截图发给已配置的服务，请先遮盖个人信息。'), prompt,
    field('网页 AI 回复', raw),
    row(button('解析预览', () => parse('/api/import/screenshot-parse', { raw_text: raw.value }), 'soft')), preview);
  function paste(event) {
    if (!modal.open || !view.isConnected || view.hidden || modal.inert) return;
    const file = [...event.clipboardData.files].find(item => item.type.startsWith('image/'));
    if (!file) return;
    event.preventDefault();
    run(() => choose(file));
  }
  document.addEventListener('paste', paste);
  modal.addEventListener('close', () => document.removeEventListener('paste', paste), { once: true });
  return view;
}

function addJob() {
  const body = area('粘贴岗位职责与任职要求，已有完整 JD 时保留原文供核对', '', 4);
  body.maxLength = 50000;
  const fields = {
    company: input('公司名称'), title: input('岗位名称'), source_url: input('原站岗位链接', 'url'),
    channel: select(options(meta.source_labels)), location: input('城市或区域'),
    salary_text: input('按原文填写'), role_track: select({ '': '暂不指定', ...options(meta.role_tracks) }),
    notes: area('记录待核实的信息', '', 3),
  };
  fields.company.required = fields.title.required = true;
  const save = () => saveModal(async () => {
    const data = Object.fromEntries(Object.entries(fields).map(([key, node]) => [key, node.value.trim()]));
    if (data.source_url && !safeUrl(data.source_url)) throw Error('请输入不含账号和密码的 HTTP 或 HTTPS 链接');
    const { job, created } = await command({ op: 'upsert_job', ...data });
    let message = created ? '已录入岗位' : '已找到已有岗位';
    let unsaved = false;
    if (body.value.trim()) {
      try {
        const { jd } = await api('/api/board/' + encodeURIComponent(job.id));
        const saved = await command({ op: 'save_jd', job_id: job.id, revision: jd.revision,
          body: body.value, source: 'user', replace: false });
        if (saved.status === 'conflict') message += ' · 请核对 JD 冲突';
        else if (saved.revision === jd.revision && saved.body.trim() !== body.value.trim()) unsaved = true;
      } catch { unsaved = true; }
    }
    modal.close();
    await loadBoard();
    await openJob(job.id);
    if (unsaved && current?.id === job.id && current.editor) {
      const editor = current.editor.querySelector('textarea');
      editor.value = body.value;
      editor.dispatchEvent(new Event('input'));
      editor.focus();
      notify(message + '，JD 未写入，请核对编辑框后再保存。', true);
    } else notify(message);
  });
  return form('保存岗位', save,
    box('pair', field('公司 *', fields.company), field('岗位 *', fields.title)),
    field('来源链接', fields.source_url),
    box('pair', field('工作地点', fields.location), field('薪资', fields.salary_text),
      field('岗位方向', fields.role_track), field('来源渠道', fields.channel)),
    field('岗位描述 · JD（选填）', body), field('备注', fields.notes));
}

async function copy(text, output, reveal = true) {
  output.value = text;
  if (reveal) output.hidden = false;
  try {
    await navigator.clipboard.writeText(text);
    notify('已复制到剪贴板');
  } catch {
    output.hidden = false;
    output.select();
    notify('请选择并手动复制文本');
  }
}
async function syncQueue() {
  const batch = await api('/api/sync/pull?limit=50');
  if (!batch.count) {
    showModal('同步队列', empty('check', '队列已清空', '新的岗位变更会出现在这里。'));
    return;
  }
  const output = area('', JSON.stringify(batch, null, 2), 10);
  output.readOnly = true;
  const ack = write('确认已同步', async () => {
    await api('/api/sync/ack', { cursor: batch.next_cursor });
    modal.close();
    await loadBoard();
    notify('已确认本批同步');
  }, 'primary');
  showModal('同步队列 · ' + batch.count, hint('将本批事件交给本地 Agent。确认处理完成后再推进同步游标。'),
    field('本批变更摘要', output), spread(button('复制给本地 Agent', () => copy(output.value, output)), ack));
}

const decisions = { accept: '确认变更', keep: '保留原安排', retry: '重试', complete: '完成', ignore: '忽略' };
function todoCard(todo, detailJob) {
  const job = detailJob || byId.get(todo.id);
  const confirm = todo.target === 'confirm';
  const actions = todo.choices.map(decision => write(decisions[decision], () =>
    change(job, () => command({
      op: 'resolve', ...versioned(job), todo_id: todo.todo_id, decision,
    })), ['keep', 'ignore'].includes(decision) ? 'quiet' : confirm ? 'primary' : 'soft'));
  const title = el('strong', '', todo.title);
  const jobLink = detailJob ? '' : button(job.company + ' · ' + job.title, () => openJob(job.id), 'link');
  const description = box('description', title, jobLink, todo.due ? hint('截止 ' + todo.due) : '');
  if (!confirm) return spread(description, row(...actions));
  return box('proposal', description, box('pair',
    box('', hint('原值'), todo.before || '未填写'), box('', hint('提议'), todo.proposed || '未填写')),
    row(...actions, todo.apply_state === 'pending_apply' ? pill('已确认，等待执行', 'partial') : '',
      todo.apply_state === 'apply_failed' ? pill('执行失败', 'conflict') : ''));
}

function renderToday() {
  const date = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }).format(new Date());
  const metrics = [
    ['jobs', '活跃岗位', 'active'], ['star', '重点关注', 'focused'],
    ['calendar', '面试中', 'interviews'], ['today', '待办事项', 'todos'],
  ];
  const pulse = box('metrics', ...metrics.map(([symbol, name, key]) =>
    box('panel metric ' + key, box('', hint(name), el('strong', '', String(board.summary[key]))),
      box('stamp', icon(symbol)))));
  const urgent = board.todos.filter(todo => todo.target === 'confirm');
  const normal = board.todos.filter(todo => todo.target !== 'confirm');
  const focus = active.filter(job => job.focused);
  const panel = (name, items, content, aside = '') => box('panel',
    box('panel-head', row(el('h2', '', name), pill(String(items.length))), aside), content);
  const tasks = box(urgent.length ? 'home' : 'stack',
    urgent.length ? panel('优先确认', urgent, box('list', ...urgent.map(t => todoCard(t)))) : '',
    panel('待办事项', normal, normal.length ? box('list', ...normal.map(t => todoCard(t))) :
      empty('check', '暂无待办', '打开岗位详情，为下一步行动添加提醒。')));
  const showFocused = () => {
    Object.assign(jobsFilter, { slice: 'focused', search: '', state: '', city_group: '', role_track: '', jd_status: '', page: 1 });
    selected.clear();
    renderJobs(false);
    navigate('jobs');
  };
  const stars = el('details', 'panel fold', el('summary', '', '重点关注 ', pill(String(focus.length), 'gold')),
    focus.length ? box('focus-grid', ...focus.slice(0, 3).map(job =>
      button(box('description', el('strong', '', job.title), hint(job.company), statePill(job)),
        () => openJob(job.id), 'focus-card', 'star'))) : hint('在岗位列表中点亮星标，方便集中跟进。'),
    button('前往全部岗位查看全部 →', showFocused, 'link'));
  stars.open = Boolean($('#today .fold')?.open);
  $('#today').replaceChildren(pageTitle('today', box('row muted', icon('calendar'), date)), pulse, box('stack', tasks, stars));
}

const slices = { all: '全部活跃', discover: '待筛推荐', focused: '重点关注', late: '面试与Offer' };
const jobsFilter = { slice: 'all', search: '', state: '', city_group: '', role_track: '', jd_status: '', page: 1 };
const archiveFilter = { search: '', page: 1 };
const pageSize = 40;
function inSlice(job, slice) {
  if (slice === 'focused') return job.focused;
  const late = job.state === '面试中' || job.state === 'Offer与谈薪';
  if (slice === 'late') return late;
  return slice === 'all' || (job.discover && !job.focused && !late);
}

function renderJobs(archive) {
  const root = archive ? $('#archive') : $('#jobs');
  const source = archive ? archived : active;
  const f = archive ? archiveFilter : jobsFilter;
  const search = input('搜索公司、岗位、地点或备注', 'search');
  search.value = f.search;
  search.setAttribute('aria-label', '搜索岗位');
  const tabs = box('slices');
  const filters = box('filters', box('search', icon('search'), search));
  const list = box('panel jobs-list');
  const batch = box('batch');
  const pagination = box('pager row spread');
  root.replaceChildren(pageTitle(archive ? 'archive' : 'jobs'), archive ? '' : tabs, filters, list, pagination, batch);

  let timer, composing = false;
  function refilter() {
    if (!archive) selected.clear();
    f.page = 1;
    update();
  }
  function schedule() {
    clearTimeout(timer);
    if (composing) return;
    timer = setTimeout(() => {
      if (!search.isConnected) return;
      f.search = search.value;
      refilter();
    }, 80);
  }
  search.addEventListener('compositionstart', () => { composing = true; clearTimeout(timer); });
  search.addEventListener('compositionend', () => { composing = false; schedule(); });
  search.addEventListener('input', schedule);

  if (!archive) {
    const choices = (key, extra) => options([...new Set([...extra, ...source.map(job => job[key]).filter(Boolean)])]);
    const dropdown = (key, name, values) => {
      if (!Object.hasOwn(values, f[key])) f[key] = '';
      const control = select({ '': name, ...values }, f[key], value => { f[key] = value; refilter(); });
      control.setAttribute('aria-label', name);
      filters.append(control);
    };
    dropdown('state', '全部状态', options(states.slice(0, -1)));
    dropdown('city_group', '全部城市', choices('city_group', Object.keys(meta.city_groups)));
    dropdown('role_track', '全部方向', choices('role_track', meta.role_tracks));
    dropdown('jd_status', '全部 JD', jdLabels);
    for (const [key, name] of Object.entries(slices)) {
      const slice = button(name, () => { f.slice = key; refilter(); }, 'quiet');
      slice.dataset.slice = key;
      tabs.append(slice);
    }
  }

  function update() {
    const query = f.search.trim().toLowerCase();
    const filtered = source.filter(job =>
      (archive || (inSlice(job, f.slice) &&
        ['state', 'city_group', 'role_track', 'jd_status'].every(key => !f[key] || f[key] === job[key]))) &&
      (!query || job.search_text.toLowerCase().includes(query)));
    for (const tab of tabs.children) tab.setAttribute('aria-pressed', String(tab.dataset.slice === f.slice));
    const total = Math.max(1, Math.ceil(filtered.length / pageSize));
    f.page = Math.min(total, f.page);
    const shown = filtered.slice((f.page - 1) * pageSize, f.page * pageSize);
    const canSelect = !archive && !meta.monitor_only;
    const all = input('', 'checkbox');
    const boxes = [];
    all.setAttribute('aria-label', '全选本页');
    const toggle = (job, checked) => checked ? selected.add(job.id) : selected.delete(job.id);
    all.addEventListener('change', () => {
      for (const job of shown) toggle(job, all.checked);
      updateSelection();
    });
    function updateSelection() {
      boxes.forEach((node, i) => { node.checked = selected.has(shown[i].id); });
      all.checked = boxes.length > 0 && boxes.every(node => node.checked);
      all.indeterminate = !all.checked && boxes.some(node => node.checked);
      batch.hidden = !canSelect || !selected.size;
      if (!batch.hidden) batch.replaceChildren(
        '已选 ' + selected.size, button('重点关注', () => whileSaving(() => batchChange('focus')), 'soft'),
        button('跳过并归档', () => whileSaving(() => batchChange('skip')), 'danger'),
        tool('close', '取消选择', () => { selected.clear(); updateSelection(); }));
    }
    list.replaceChildren();
    if (!shown.length) {
      list.append(empty(archive ? 'archive' : 'jobs', source.length ? '没有符合条件的岗位' : '暂无岗位',
        source.length ? '试试其他关键词或筛选条件。' : archive ? '已结束的岗位会保留在这里。' : '点击「导入岗位」开始记录。'));
    } else {
      const grid = (...cells) => box('job-row' + (canSelect ? ' selectable' : ''), ...cells);
      const headings = grid(canSelect ? all : '', '岗位 / 公司', '工作地点 / 薪资', '进度', '岗位描述', '操作');
      headings.classList.add('headings');
      list.append(headings);
      for (const job of shown) {
        const check = input('', 'checkbox');
        check.setAttribute('aria-label', '选择 ' + job.company + job.title);
        check.addEventListener('change', () => { toggle(job, check.checked); updateSelection(); });
        boxes.push(check);
        const detail = button(box('description', el('strong', '', job.title), hint(job.company)),
          () => openJob(job.id), 'plain');
        const star = write('', () => change(job, () => progress(job, job.focused ? 'unfocus' : 'focus')),
          'icon' + (job.focused ? ' starred' : ''));
        star.append(icon('star'));
        star.title = job.focused ? '取消关注' : '重点关注';
        star.setAttribute('aria-label', star.title);
        const action = archive ? write('恢复活跃', () => change(job, () => progress(job, 'restore')), 'soft') : star;
        list.append(grid(canSelect ? check : '', detail, box('place', job.location || '—', hint(job.salary_text)),
          statePill(job), jdPill(job.jd_status), action));
      }
    }
    updateSelection();
    function go(delta) {
      f.page += delta;
      update();
      root.scrollIntoView();
    }
    const prev = button('上一页', () => go(-1));
    const next = button('下一页', () => go(1));
    prev.disabled = f.page === 1;
    next.disabled = f.page === total;
    pagination.replaceChildren(hint('共 ' + filtered.length + ' 个岗位'), row(prev, f.page + ' / ' + total, next));
  }
  update();
}

async function batchChange(action) {
  const jobs = [...selected].map(id => byId.get(id));
  if (action === 'skip' && !confirm('确认跳过并归档选中的 ' + jobs.length + ' 个岗位？')) return;
  let completed = 0;
  try {
    for (const job of jobs) {
      await progress(job, action);
      completed++;
    }
    notify('已更新 ' + completed + ' 个岗位');
  } catch (error) {
    notify('已更新 ' + completed + ' 个岗位，其余已暂停。' + error.message, true);
  } finally {
    await loadBoard();
  }
}

const size = n => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB';

function factsCard(profile) {
  const confirmed = profile.status === 'confirmed';
  const status = pill(confirmed ? '已解冻 · confirmed' : '待核验', confirmed ? 'ready' : 'gold');
  const verified = '已核验 E1/E2 事实 · ' + profile.verified_count + ' / ' + profile.fact_count + ' 条';
  const prompt = area('', '请帮我核验求职经历。仅使用我授权提供的脱敏材料，逐项核对任职时间、项目职责、结果和数字。' +
    '按 E1 官方文书、E2 一手工作产物、E3 自述、E4 口头回忆分级，列出每条事实的依据、冲突和待确认问题。' +
    '不要补造数字。仅将有 E1/E2 证据且经我确认的事实用于简历，修改资料前请向我确认。', 5);
  prompt.readOnly = prompt.hidden = true;
  prompt.setAttribute('aria-label', '经历核验提示词');
  const content = box('stack compact',
    spread(row(el('strong', '', verified), profile.candidate_alias || ''),
      button('复制经历核验提示词给管家/豆包', () => copy(prompt.value, prompt, false), 'soft', 'copy')),
    profile.summary ? hint(profile.summary) : '',
    hint('E1 官方文书与 E2 一手工作产物可支持核验。E3 自述与 E4 口头回忆需要补充证据。'),
    hint(profile.path || meta.workspace + '/profile/'), prompt);
  const title = '个人事实底盘';
  if (!meta.enabled_modules.evidence_ledger) {
    return el('details', 'panel fold', el('summary', '', title + ' ', status), content);
  }
  return box('panel stack inset facts', row(el('h2', '', title), status), content);
}

function resumeEditor(save) {
  const name = input('通用母版.md');
  const content = area('用 Markdown 记录求职方向、已核实的经历和技能。', '', 11);
  content.required = true;
  const target = select({ '': '不关联岗位' });
  for (const job of active) target.add(new Option(job.company + ' · ' + job.title, job.id));
  const destination = hint('');
  function filename() {
    const base = name.value.trim() || (target.value ? '定制草稿' : '通用母版');
    return (target.value ? target.value + '__' : '') + base + (/\.(md|txt)$/i.test(base) ? '' : '.md');
  }
  function update() {
    name.placeholder = target.value ? '定制草稿.md' : '通用母版.md';
    destination.textContent = '保存至 resumes/' + filename();
  }
  target.addEventListener('change', update);
  name.addEventListener('input', update);
  update();
  showModal('新建 Markdown 简历', form('保存简历', () => {
    if (!content.value.trim()) throw Error('请填写简历正文');
    return saveModal(() => save({ filename: filename(), content: content.value }));
  }, box('pair', field('文件名', name), field('关联岗位（选填）', target)), destination,
  hint('文件名含「通用」「母版」或 master 时归为母版。定制草稿可使用岗位编号前缀关联岗位。'),
  field('简历正文', content)));
  modal.className = 'wide';
}

function renderMaterials(materials) {
  const { profile, master_resumes, tailored_resumes, drafts, resumes_dir } = materials;
  const reader = box('panel stack inset reader');
  reader.hidden = true;
  let reading = 0;
  async function preview(file, copyNow = false) {
    const id = ++reading;
    const fullPath = resumes_dir + (resumes_dir.includes('\\') ? '\\' + file.path.replaceAll('/', '\\') : '/' + file.path);
    const close = tool('close', '关闭预览', () => { reader.hidden = true; reading++; reader.replaceChildren(); });
    const actions = row(close);
    reader.hidden = false;
    reader.replaceChildren(spread(el('h3', '', file.name), actions), hint(size(file.size) + ' · ' + fullPath));
    if (!copyNow) reader.scrollIntoView({ block: 'nearest' });
    if (!file.previewable) {
      reader.append(hint('请在本地工作区按上述路径打开此文件。'));
      return;
    }
    const loading = hint('正在读取正文…');
    reader.append(loading);
    try {
      const result = await api('/api/materials/preview?path=' + encodeURIComponent(file.path));
      if (id !== reading || !reader.isConnected) return;
      if (!result.previewable) throw Error('请在本地工作区打开此文件。');
      const text = area('', result.content, 12);
      text.readOnly = true;
      text.setAttribute('aria-label', '材料正文');
      loading.replaceWith(text);
      const copyText = () => copy(text.value, text);
      actions.prepend(button('一键复制全文', copyText, 'soft', 'copy'));
      if (copyNow) await copyText();
      else reader.scrollIntoView({ block: 'nearest' });
    } catch (error) {
      loading.replaceWith(box('notice', error.message));
      if (copyNow && id === reading) notify(error.message, true);
    }
  }

  function group(title, files, emptyText) {
    const list = box('material-list');
    for (const file of files) {
      const job = byId.get(file.job_id || file.name.split('__')[0]);
      const location = file.path === file.name ? file.name.split('.').pop().toUpperCase() : file.path;
      const description = box('description', el('strong', '', file.name), hint(size(file.size) + ' · ' + location));
      const item = spread(button(description, () => preview(file), 'plain', 'materials'));
      if (files === tailored_resumes && job) {
        item.append(button(job.company + ' · ' + job.title, () => openJob(job.id), 'link'));
      }
      if (files === drafts && file.previewable) item.append(button('复制全文', () => preview(file, true), 'soft', 'copy'));
      list.append(item);
    }
    if (!files.length) list.append(hint(emptyText));
    return box('stack compact', row(el('h3', '', title), pill(String(files.length))), list);
  }

  async function save(payload) {
    const existing = materials.all_files.some(f => f.path.toLowerCase() === payload.filename.toLowerCase());
    if (existing && !confirm('确认覆盖工作区中的 ' + payload.filename + '？')) return;
    const result = await api('/api/materials/save', payload);
    if (modal.open) modal.close();
    fileScan++;
    renderMaterials(result.materials);
    notify('已保存 ' + payload.filename);
  }
  const picker = filePicker('.md,.txt,.pdf', async file => {
    if (meta.monitor_only) return;
    if (!/\.(md|txt|pdf)$/i.test(file.name)) throw Error('请上传 Markdown、TXT 或 PDF 文件');
    await whileSaving(async () => save({ filename: file.name, content_base64: await readFile(file) }));
  });
  const actions = row(write('＋ 新建 Markdown 简历', () => resumeEditor(save), 'primary'),
    write('上传本地简历（.md / .txt / .pdf）', () => picker.click()), picker);
  const resumes = box('panel stack inset', spread(el('h2', '', '通用母版与岗位定制包'), actions),
    hint('文件名含「通用」「母版」或 master 的简历归入母版。点击文件可预览正文或查看本地路径。'),
    box('pair', group('通用母版', master_resumes, '新建或上传一份通用简历。'),
      group('岗位定制包 · 草稿 prepared / 关联岗位', tailored_resumes, '暂无定制草稿。')));
  const greetings = box('panel stack inset', el('h2', '', '打招呼草稿与话术库'),
    group('沟通模板', drafts, '上传文件名含「打招呼」或「话术」的文本文件，即可在这里预览。'),
    hint('请核对事实和沟通对象，再亲自到原站发送。'));
  $('#materials').replaceChildren(pageTitle('materials', pill(tiers[meta.workflow_tier])),
    box('stack', factsCard(profile), resumes, greetings, reader));
}

let current = null;
// Keep the displayed version and its available actions together until the readback finishes.
async function whileSaving(action) {
  const roots = [$('main'), $('#tools'), drawer];
  if (roots.some(node => node.inert)) throw Error('正在保存上一次变更，请稍候');
  for (const node of roots) node.inert = true;
  try {
    await action();
  } finally {
    for (const node of roots) node.inert = false;
  }
}

function change(job, apply, refreshJD = false) {
  return whileSaving(async () => {
    const view = current;
    const message = await apply();
    await Promise.all([loadBoard(), view?.id === job.id ? loadDetail(view, refreshJD) : null]);
    if (typeof message === 'string') notify(message);
  });
}

async function openJob(id) {
  const view = { id };
  current = view;
  drawer.replaceChildren(dialogTitle(drawer, '岗位详情'), box('inset', '正在读取岗位…'));
  drawer.showModal();
  await loadDetail(view);
}

async function loadDetail(view, refreshJD = false) {
  const { job, jd, todos, history } = await api('/api/board/' + encodeURIComponent(view.id));
  if (view !== current || !drawer.open) return;
  const scroll = drawer.scrollTop;
  const metaLine = [job.company, job.location, job.salary_text, job.role_track, job.channel].filter(Boolean);
  const badges = row(statePill(job), jdPill(jd.status), job.focused ? pill('重点关注', 'gold') : '');
  if (safeUrl(job.source_url)) {
    const link = el('a', 'link', '打开原站 ↗');
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.href = job.source_url;
    badges.append(link);
  }
  const intro = box('stack', hint(metaLine.join(' · ')), badges);
  if (job.start || job.next_step) intro.append(hint([job.start, job.mode, job.next_step].filter(Boolean).join(' · ')));
  if (job.match) intro.append(box('note', '匹配 · ' + job.match));
  if (job.risk) intro.append(box('notice', '风险 · ' + job.risk));
  view.job = job;
  view.jd = jd;
  if (!view.editor || refreshJD || (view.revision !== jd.revision && !view.dirty)) {
    view.editor = jdEditor(view, jd);
    view.revision = jd.revision;
    view.dirty = false;
  }
  if (!view.clipboard) view.clipboard = handoff(view);
  view.updateExport();
  const timeline = el('details', 'timeline', el('summary', '', '历史记录 · ' + history.length));
  const labels = {
    created: '录入岗位', backfill: '补充信息', jd_replaced: '替换 JD', jd_filled: '补充 JD', jd_conflict: 'JD 冲突',
    proposal_accepted: '确认变更', proposal_kept: '保留原安排', proposal_retried: '重试变更',
    proposal_failed: '变更失败', proposal_applied: '变更已执行',
  };
  for (const entry of history) {
    timeline.append(box('event', entry.detail.summary || labels[entry.action] || entry.action,
      hint(new Date(entry.created_at).toLocaleString('zh-CN'))));
  }
  drawer.replaceChildren(dialogTitle(drawer, job.title), box('inset stack', intro, progressControls(job),
    todoControls(job, todos), view.editor, view.clipboard, timeline));
  drawer.scrollTop = scroll;
}

function progressControls(job) {
  const buttons = row();
  const add = (text, action, payload, cls = '') => {
    buttons.append(write(text, () => {
      if (['close', 'skip'].includes(action) && !confirm('确认将此岗位归档？')) return;
      return change(job, () => progress(job, action, payload));
    }, cls));
  };
  if (job.state === '已结束') add('恢复活跃', 'restore');
  else {
    const stage = states.indexOf(job.state);
    add(job.focused ? '取消关注' : '重点关注', job.focused ? 'unfocus' : 'focus', {}, 'soft');
    if (stage < 1) add('沟通中', 'contact');
    if (stage < 2) add('准备简历', 'set_resume', { resume_status: 'preparing' });
    if (stage < 3) add('标记已发简历', 'sent');
    if (stage < 4) add('进入面试', 'interview');
    if (stage < 5) add('收到 Offer', 'offer');
    if (stage === 0) add('跳过', 'skip');
    add('结束岗位', 'close', {}, 'danger');
  }
  return box('section stack', el('h3', '', '记录进度'), buttons, hint('仅更新本地记录。投递和沟通请在原站亲自完成。'));
}

function todoControls(job, todos) {
  const kind = select({ decide: '待决定', reply: '待回复', send_resume: '待发简历', follow_up: '跟进' });
  kind.setAttribute('aria-label', '待办类型');
  const title = input('待办标题（选填）');
  title.setAttribute('aria-label', '待办标题');
  const add = write('添加待办', () => change(job, () => command({
    op: 'add_todo', ...versioned(job), kind: kind.value, title: title.value.trim(),
  })), 'soft');
  return box('section stack', el('h3', '', '岗位待办'), box('todo-form', kind, title, add),
    todos.length ? box('list', ...todos.map(todo => todoCard(todo, job))) : '');
}

function jdEditor(view, jd) {
  const body = area('粘贴完整岗位职责和任职要求', jd.body, 7);
  body.maxLength = 50000;
  const replace = input('', 'checkbox');
  const markDirty = () => {
    view.dirty = body.value !== jd.body;
    view.updateExport();
  };
  body.addEventListener('input', markDirty);
  const block = box('section stack', spread(el('h3', '', '岗位描述 · JD'), jdPill(jd.status)));
  if (jd.conflict) {
    block.append(box('notice stack', el('strong', '', '发现不同版本，请核对后再替换'),
      box('pair', box('', hint('原文'), el('pre', '', jd.body)),
        box('', hint('新候选 · ' + jd.conflict.source), el('pre', '', jd.conflict.body))),
      button('将候选填入编辑框', () => { body.value = jd.conflict.body; markDirty(); body.focus(); })));
  }
  const save = write('保存 JD', () => change(view.job, async () => {
    if (!body.value.trim()) throw Error('请填写 JD 正文');
    const saved = await command({
      op: 'save_jd', job_id: view.id, body: body.value, revision: jd.revision, source: 'user', replace: replace.checked,
    });
    if (saved.revision === jd.revision) throw Error('原文未更改。请核对内容，替换时需勾选确认。');
    return '已保存 · ' + jdLabels[saved.status];
  }, true), 'primary');
  block.append(field('编辑正文 · 修订 ' + jd.revision, body),
    spread(el('label', 'row', replace, '确认替换现有 JD'), save));
  return block;
}

const schemas = { job_match_v1: '岗位匹配评估', greeting_draft_v1: '沟通草稿', interview_prep_v1: '面试准备' };
const previewKeys = {
  job_id: '岗位编号', score: '评分', tier: '等级', match: '匹配', risk: '风险', recommendation: '建议',
  gaps: '差距', draft: '草稿', highlights: '亮点', caution: '注意事项', questions: '问题',
  focus_areas: '准备重点', risk_checks: '风险核实',
};
function handoff(view) {
  const schema = select(schemas);
  schema.setAttribute('aria-label', '任务类型');
  const summary = area('只填写已核实、已脱敏的事实（选填）', '', 2);
  const output = area('', '', 7);
  output.setAttribute('aria-label', '任务包');
  output.readOnly = output.hidden = true;
  const raw = area('粘贴完整 AI 回复，包括结果代码块');
  const preview = box('stack preview');
  const info = hint('');
  const generate = button('生成并复制任务包', async () => {
    const packet = await api('/api/clipboard/export', {
      job_id: view.id, schema: schema.value, profile_summary: summary.value.trim(),
    });
    if (view === current) await copy(packet.prompt, output);
  }, 'soft');
  view.updateExport = () => {
    generate.disabled = view.jd.status !== 'ready' || view.dirty;
    info.textContent = generate.disabled ? '保存完整 JD 后可生成任务包。' : '复制后请检查脱敏内容，再粘贴到网页 AI。';
    output.hidden = true;
  };
  schema.addEventListener('change', () => { output.hidden = true; });
  summary.addEventListener('input', () => { output.hidden = true; });
  raw.addEventListener('input', () => preview.replaceChildren());
  const parse = button('解析预览', async () => {
    preview.replaceChildren();
    const job = view.job;
    const text = raw.value;
    const result = await api('/api/clipboard/parse', { raw_text: text, expected_job_id: view.id });
    if (raw.value !== text || current !== view) return;
    const { data, warnings } = result;
    preview.append(el('strong', '', result.schema_label));
    for (const message of warnings) preview.append(box('notice', message));
    for (const [key, value] of Object.entries(data)) {
      if (key === 'schema') continue;
      const display = Array.isArray(value) ? value.join('\n') : String(value);
      preview.append(box('preview-line', hint(previewKeys[key] || key), el('span', '', display)));
    }
    if (result.schema === 'job_match_v1' && result.ok && data.job_id === view.id) {
      const apply = write('确认写入匹配结论', () => change(job, async () => {
        await api('/api/clipboard/apply', { ...versioned(job), data, confirmed: true });
        preview.replaceChildren();
        raw.value = '';
        return '已写入匹配与风险摘要';
      }), 'primary');
      preview.append(hint('确认后将更新此岗位的匹配与风险摘要。'), apply);
    } else preview.append(hint('仅供核对和手动使用。'));
  });
  return box('section stack', el('h3', '', '剪贴板协作'), hint('豆包 / Kimi / DeepSeek 网页版'),
    field('个人画像摘要', summary), row(schema, generate), info, output, field('AI 回复', raw), row(parse), preview);
}

for (const [key, name] of Object.entries(pages)) {
  const tab = button(name, () => navigate(key), 'tab', key);
  tab.dataset.page = key;
  $('nav').append(tab);
}
try {
  if (localStorage.getItem('theme') === 'dark') document.documentElement.dataset.theme = 'dark';
} catch { /* Default to light if storage is disabled. */ }
run(async () => {
  try {
    await start();
  } catch (error) {
    $('#welcome').replaceChildren(hint(error.message), button('重新加载', () => location.reload()));
  }
});
