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
  plane: 'M3 10 22 2l-8 20-3-9-8-3ZM11 13 22 2',
  check: 'M4 12l5 5L20 6',
};

let meta, board, byId, active, archived, files;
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
    throw Error((result.error?.message || '请求失败') + hint);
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
  modal.replaceChildren(dialogTitle(modal, title), box('stack inset', ...content));
  modal.showModal();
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
  document.title = pages[page] + ' · OfferPilot';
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
    themeButton(), write('＋ 录入岗位', addJob, 'primary')
  );
  renderToday();
  renderJobs(false);
  renderJobs(true);
  navigate(page);
  if (refreshFiles) {
    const scan = ++fileScan;
    files = null;
    renderMaterials();
    // Keep navigation independent of the filesystem scan.
    api('/api/resumes').then(result => {
      if (scan !== fileScan) return;
      files = result.files;
      renderMaterials();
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
  const provider = providerFields();
  const mode = select(modes, 'clipboard', value => { provider.view.hidden = value !== 'api'; });
  provider.view.hidden = true;

  async function finish(action) {
    const data = { action, workspace: path.value.trim() };
    if (action === 'init') {
      Object.assign(data, { preset: preset.control.value, provider_mode: mode.value });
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
    const titles = ['选择工作区', '选择岗位方向', '选择 AI 接入方式'];
    const steps = box('steps', ...['工作区', '行业预设', 'AI 接入'].map((label, i) =>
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
      [hint('选择最接近目标岗位的预设，稍后可在设置中调整。'), preset.view],
      [hint('你可以先用剪贴板，把任务包手动交给网页 AI。'), field('接入方式', mode), provider.view],
    ];
    const next = write(index === 2 ? '进入看板' : '下一步 →', () => {
      checkPath();
      if (index < 2) step(index + 1);
      else return finish('init');
    }, 'primary');
    welcome.replaceChildren(steps, box('flight', icon('plane')), el('h1', '', titles[index]),
      ...content[index], spread(index ? button('上一步', () => step(index - 1)) : hint('新建工作区'), next));
  }
  step(0);
}

function settings() {
  const preset = presetChooser();
  const provider = providerFields();
  const status = box('list', ...meta.providers.map(p =>
    spread(box('', el('strong', '', p.name), hint([p.model, p.api_key_masked].filter(Boolean).join(' · '))),
      pill(p.ready ? '可用' : '未就绪', p.ready ? 'ready' : ''))));
  const snippet = JSON.stringify({
    mcpServers: { 'offer-pilot': { command: 'offer-pilot', args: ['mcp', '--workspace', '<WORKSPACE>'] } }
  }, null, 2);
  const mcp = el('details', '', el('summary', '', '本地 Agent · MCP stdio 配置'),
    hint('将 <WORKSPACE> 替换为工作区路径，注意转义反斜杠。'), el('pre', '', snippet));
  const save = async () => {
    const data = { config: { profile_preset: preset.control.value } };
    if (provider.key.value.trim()) data.secrets = { [provider.value().api_key_env]: provider.key.value.trim() };
    meta = await api('/api/settings', data);
    provider.key.value = '';
    modal.close();
    await loadBoard();
    notify('设置已保存');
  };
  showModal('设置', form('保存设置', save, preset.view, mcp, el('h3', '', '服务状态'),
    hint('当前接入方式 · ' + modes[meta.provider_mode]), status,
    provider.value() ? provider.view : '', hint('新密钥仅写入工作区 .env，服务路由保持不变。')));
}

function safeUrl(value) {
  if (!/^https?:\/\/[^\s/]/i.test(value)) return false;
  try {
    const url = new URL(value);
    return Boolean(url.hostname && !url.username && !url.password);
  } catch { return false; }
}

function addJob() {
  const fields = {
    company: input('公司名称'), title: input('岗位名称'), source_url: input('原站岗位链接', 'url'),
    channel: select(options(meta.source_labels)), location: input('城市或区域'),
    salary_text: input('按原文填写'), role_track: select({ '': '暂不指定', ...options(meta.role_tracks) }),
    notes: area('记录待核实的信息', '', 3),
  };
  fields.company.required = fields.title.required = true;
  const save = async () => {
    const data = Object.fromEntries(Object.entries(fields).map(([key, node]) => [key, node.value.trim()]));
    if (data.source_url && !safeUrl(data.source_url)) throw Error('请输入不含账号和密码的 HTTP 或 HTTPS 链接');
    const { job, created } = await command({ op: 'upsert_job', ...data });
    modal.close();
    await loadBoard();
    await openJob(job.id);
    notify(created ? '已录入岗位' : '已找到已有岗位');
  };
  showModal('录入岗位', form('保存岗位', save,
    box('pair', field('公司 *', fields.company), field('岗位 *', fields.title)),
    field('来源链接', fields.source_url),
    box('pair', field('工作地点', fields.location), field('薪资', fields.salary_text),
      field('岗位方向', fields.role_track), field('来源渠道', fields.channel)), field('备注', fields.notes)));
}

async function copy(text, output) {
  output.value = text;
  output.hidden = false;
  try {
    await navigator.clipboard.writeText(text);
    notify('已复制到剪贴板');
  } catch {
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
  const tasks = box('stack',
    urgent.length ? panel('优先确认', urgent, box('list', ...urgent.map(t => todoCard(t)))) : '',
    panel('待办事项', normal, normal.length ? box('list', ...normal.map(t => todoCard(t))) :
      empty('check', '暂无待办', '打开岗位详情，为下一步行动添加提醒。')));
  const stars = panel('重点关注', focus, focus.length ?
    box('list', ...focus.map(job => spread(
      button(box('description', el('strong', '', job.title), hint(job.company)), () => openJob(job.id), 'plain'),
      statePill(job)))) :
    empty('star', '暂无重点岗位', '在岗位列表中点亮星标，方便集中跟进。'),
    button('查看全部', () => navigate('jobs'), 'link forward', 'arrow'));
  $('#today').replaceChildren(pageTitle('today', box('row muted', icon('calendar'), date)), pulse, box('home', tasks, stars));
}

const slices = { all: '全部活跃', discover: '待筛推荐', focused: '重点关注', late: '面试与Offer' };
const jobsFilter = { slice: 'all', search: '', state: '', city_group: '', role_track: '', jd_status: '', page: 1 };
const archiveFilter = { search: '', page: 1 };
const pageSize = 40;
function segment(job) {
  if (job.state === '面试中' || job.state === 'Offer与谈薪') return 'late';
  if (job.focused) return 'focused';
  return job.discover ? 'discover' : 'all';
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
      (archive || ((f.slice === 'all' || segment(job) === f.slice) &&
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
        source.length ? '试试其他关键词或筛选条件。' : archive ? '已结束的岗位会保留在这里。' : '点击「录入岗位」开始记录。'));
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

function renderMaterials() {
  const evidence = box('panel stack inset', el('h2', '', '材料核验 · E1–E4'),
    hint('E1 官方文书核对任职和时间线。E2 一手工作产物支撑项目职责和数字。'),
    hint('E3 自述材料仅用于梳理方向和措辞。E4 口头回忆待核实后再使用。'));
  const size = n => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
  const content = !files ? hint('正在读取材料…') : files.length ?
    box('panel list', ...files.map(file => spread(row(icon('materials'), file.path), hint(size(file.size))))) :
    box('panel', empty('materials', '暂无材料', '将文件放入工作区的 resumes 目录，然后刷新。'));
  $('#materials').replaceChildren(pageTitle('materials', pill('只读')), box('stack', evidence, content));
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
