'use strict';

const main = document.getElementById('main');
const header = document.getElementById('header');
const notice = document.getElementById('notice');

const moods = ['แย่มาก', 'แย่', 'ปานกลาง', 'ดี', 'ดีมาก'];
const PRESET_MOOD_TAGS = ['งานหนัก', 'พักผ่อนเพียงพอ', 'นอนน้อย', 'มีสมาธิดี', 'กดดันเรื่องเวลา', 'ทีมช่วยเหลือดี'];
const FOLLOWUP_CATEGORY_LABELS = {
  general: 'ติดตามทั่วไป',
  workload_review: 'ทบทวนภาระงานในทีม',
  wellbeing_activity: 'จัดกิจกรรมดูแลสุขภาวะ',
  feedback_collection: 'สำรวจความต้องการสนับสนุน',
  counseling_referral: 'แนะนำช่องทางให้คำปรึกษา',
};
const FOLLOWUP_STATUS_LABELS = {
  open: 'เปิดอยู่',
  in_progress: 'กำลังดำเนินการ',
  done: 'เสร็จแล้ว',
};
const thaiMonthNames = [
  'มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
  'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม',
];
const defaultQuestions = [
  { id: 1, dimension: 'exhaustion', text: 'ฉันรู้สึกหมดพลังหรือเหนื่อยล้าทางอารมณ์จากการทำงาน' },
  { id: 2, dimension: 'exhaustion', text: 'ฉันรู้สึกหมดแรงเมื่อต้องตื่นไปเผชิญงานในวันใหม่' },
  { id: 3, dimension: 'exhaustion', text: 'การทำงานทั้งวันทำให้ฉันรู้สึกหมดพลังจนแทบทำอะไรต่อไม่ไหว' },
  { id: 4, dimension: 'exhaustion', text: 'ฉันรู้สึกเหนื่อยล้าเกินกว่าจะรับมือกับปัญหาใหม่ๆ ในที่ทำงาน' },
  { id: 5, dimension: 'cynicism', text: 'ฉันรู้สึกเหินห่างและมีความผูกพันกับงานลดลงเรื่อยๆ' },
  { id: 6, dimension: 'cynicism', text: 'ฉันเริ่มหมดใจหรือมองคุณค่าของงานที่ทำในแง่ลบ' },
  { id: 7, dimension: 'cynicism', text: 'ฉันรู้สึกเหนื่อยหน่ายและอยากทำงานให้เสร็จๆ ไปโดยไม่ใส่ใจเหมือนเดิม' },
  { id: 8, dimension: 'cynicism', text: 'ฉันสงสัยว่างานที่ทำอยู่นี้มีความหมายหรือสร้างประโยชน์จริงหรือไม่' },
  { id: 9, dimension: 'inefficacy', text: 'ฉันรู้สึกว่าความสามารถและประสิทธิภาพในการทำงานของฉันลดลง' },
  { id: 10, dimension: 'inefficacy', text: 'ฉันรู้สึกทำงานได้ไม่สำเร็จตามเป้าหมายเหมือนที่เคยทำได้' },
  { id: 11, dimension: 'inefficacy', text: 'ฉันไม่มั่นใจในความสามารถหรือการตัดสินใจของตนเองในที่ทำงาน' },
  { id: 12, dimension: 'inefficacy', text: 'ฉันรู้สึกว่าผลงานของตนเองไม่ได้สร้างความแตกต่างหรือมีคุณค่าเท่าเดิม' },
];
const defaultScale = [
  { value: 0, label: 'ไม่เคย' },
  { value: 1, label: 'นานๆ ครั้ง' },
  { value: 2, label: 'บางครั้ง' },
  { value: 3, label: 'บ่อยครั้ง' },
  { value: 4, label: 'เป็นประจำ' },
];

const S = {
  me: null,
  teams: [],
  workspaces: [],
  team: null,
  page: 'checkin',
  month: '',
  reportMonth: '',
  historyMode: 'calendar',
  historyFrom: '',
  historyTo: '',
  analyticsPeriod: 'weekly',
  followupFilter: 'all',
  auth: 'login',
  health: null,
};
let generation = 0;
let sessionGeneration = 0;

function el(tag, textContent, attrs = {}) {
  const n = document.createElement(tag);
  if (textContent !== null && textContent !== undefined) n.textContent = String(textContent);
  for (const [k, v] of Object.entries(attrs)) {
    if (v !== undefined && v !== null) n.setAttribute(k, String(v));
  }
  return n;
}

function add(parent, ...nodes) {
  parent.append(...nodes.filter(Boolean));
  return parent;
}

function button(textLabel, fn, secondary = true) {
  const b = el('button', textLabel, { type: 'button', class: secondary ? 'secondary' : '' });
  b.addEventListener('click', fn);
  return b;
}

function card(parent, title) {
  const c = el('section', null, { class: 'card' });
  if (title) c.append(el('h2', title));
  parent.append(c);
  return c;
}

function listRow(parent, title) {
  const c = el('article', null, { class: 'list-row' });
  if (title) c.append(el('h3', title));
  parent.append(c);
  return c;
}

function say(t) {
  notice.textContent = t;
}

function val(v, digits = 2) {
  return v === null || v === undefined
    ? 'ยังไม่มีข้อมูล'
    : Number(v).toLocaleString('th-TH', { maximumFractionDigits: digits });
}

function dateLabel(d) {
  if (!d) return 'ไม่ระบุ';
  return new Intl.DateTimeFormat('th-TH', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
    .format(new Date(d + 'T00:00:00Z'));
}

function dateTimeLabel(ts) {
  if (!ts) return 'ไม่ระบุเวลา';
  return new Date(ts).toLocaleString('th-TH', {
    timeZone: 'Asia/Bangkok', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

function roleLabel(r) {
  return ({
    owner: 'เจ้าขององค์กร',
    manager: 'ผู้จัดการทีม',
    member: 'สมาชิก',
    platform_admin: 'ผู้ดูแลแพลตฟอร์ม',
  })[r] || r;
}

function team() {
  return S.teams.find(t => String(t.id) === String(S.team));
}

function canManage() {
  return ['owner', 'manager'].includes(team()?.my_role);
}

function isPlatformAdmin() {
  return Boolean(S.me?.user?.is_platform_admin || S.me?.user?.org_role === 'platform_admin');
}

async function api(path, method = 'GET', body) {
  const sessionVersion = sessionGeneration;
  let r;
  try {
    r = await fetch('/api'+path, {
      method,
      credentials: 'same-origin',
      headers: body === undefined
        ? { Accept: 'application/json' }
        : { Accept: 'application/json', 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
  } catch {
    throw new Error('เชื่อมต่อไม่ได้ โปรดตรวจเครือข่ายแล้วลองอีกครั้ง');
  }
  let data = null;
  try {
    data = await r.json();
  } catch {}
  if (!r.ok) {
    const publicAuth = ['/auth/login', '/auth/register-organization', '/auth/register-member', '/auth/password-reset/request', '/auth/password-reset/confirm'];
    if (r.status === 401 && S.me && sessionVersion === sessionGeneration && !publicAuth.includes(path) && path !== '/me' && path !== '/auth/change-password') {
      sessionGeneration++;
      S.me = null;
      S.teams = [];
      S.workspaces = [];
      S.team = null;
      S.auth = 'login';
      say('เซสชันหมดอายุ กรุณาเข้าสู่ระบบอีกครั้ง');
      render();
      main.focus();
    }
    const defaults = {
      401: 'อีเมลหรือรหัสผ่านไม่ถูกต้อง หรือเซสชันหมดอายุ',
      403: 'บัญชีนี้ไม่มีสิทธิ์ทำรายการ',
      404: 'ไม่พบข้อมูลหรือรหัสไม่ถูกต้อง',
      409: 'ข้อมูลซ้ำกับที่มีอยู่ในระบบ',
      410: 'รหัสเชิญหมดอายุหรือถูกยกเลิกแล้ว',
      422: 'ข้อมูลไม่ถูกต้อง โปรดตรวจช่องกรอก',
    };
    const msg = typeof data?.message === 'string'
      ? data.message
      : typeof data?.detail === 'string'
        ? data.detail
        : defaults[r.status] || 'ทำรายการไม่สำเร็จ โปรดลองอีกครั้ง';
    const error = new Error(msg);
    error.status = r.status;
    throw error;
  }
  if (sessionVersion !== sessionGeneration) throw new Error('เซสชันหมดอายุ กรุณาเข้าสู่ระบบอีกครั้ง');
  return data;
}

function field(f, labelText, name, opts = {}) {
  const l = el('label', labelText);
  const n = el(opts.multiline ? 'textarea' : 'input', null, {
    name,
    ...(opts.multiline ? {} : { type: opts.type || 'text' }),
  });
  for (const k of ['required', 'minlength', 'maxlength', 'autocomplete', 'min', 'max', 'value', 'placeholder']) {
    if (opts[k] !== undefined) n.setAttribute(k, opts[k]);
  }
  if (opts.value !== undefined) n.value = opts.value;
  add(l, n);
  f.append(l);
  return n;
}

function selectField(f, labelText, name, options, required = true) {
  const l = el('label', labelText);
  const s = el('select', null, { name, ...(required ? { required: '' } : {}) });
  for (const [value, textLabel] of options) s.append(el('option', textLabel, { value }));
  add(l, s);
  f.append(l);
  return s;
}

function form(parent, submitText, work, opts = {}) {
  const f = el('form');
  const status = el('p', '', { class: 'form-status', 'aria-live': 'polite', role: 'status' });
  const submit = el('button', submitText, { type: 'submit', ...(opts.danger ? { class: 'danger-btn' } : {}) });
  let busy = false;
  f.addEventListener('submit', async e => {
    e.preventDefault();
    if (busy) return;
    const version = generation;
    const sessionVersion = sessionGeneration;
    busy = true;
    submit.disabled = true;
    f.setAttribute('aria-busy', 'true');
    status.className = 'form-status';
    status.textContent = 'กำลังดำเนินการ…';
    try {
      const message = await work(new FormData(f), f);
      if (sessionVersion !== sessionGeneration) return;
      if (f.isConnected) {
        status.className = 'form-status success';
        status.textContent = message || 'บันทึกเรียบร้อย';
      }
      if (version === generation || !f.isConnected) say(message || 'บันทึกเรียบร้อย');
    } catch (err) {
      if (f.isConnected && version === generation) {
        status.className = 'form-status error';
        status.textContent = err.message;
      }
    } finally {
      busy = false;
      submit.disabled = false;
      f.removeAttribute('aria-busy');
    }
  });
  f.append(submit, status);
  parent.append(f);
  return { f, submit, status };
}

function inputsFirst(f) {
  const controls = [...f.children].filter(x => !x.matches('button,.form-status'));
  for (const c of controls) f.insertBefore(c, f.querySelector('button[type=submit]'));
}

function text(fd, k) {
  return String(fd.get(k) || '').trim();
}

function openConfirmDialog({ title, message, confirmLabel = 'ยืนยัน', confirmPromptLabel, expectedValue, inputType = 'text', danger = false, onConfirm }) {
  const previousFocus = document.activeElement;
  const backdrop = el('div', null, { class: 'modal-backdrop', role: 'presentation' });
  const dialog = el('div', null, { class: 'modal-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'modal-title' });
  const h = el('h2', title, { id: 'modal-title' });
  const desc = el('p', message, { class: 'preserve' });
  const errP = el('p', '', { class: 'form-status error', role: 'alert' });
  errP.hidden = true;
  let inputEl = null;
  if (confirmPromptLabel) {
    const lbl = el('label', confirmPromptLabel);
    inputEl = el('input', null, { type: inputType, autocomplete: 'off' });
    lbl.append(inputEl);
    add(dialog, h, desc, lbl, errP);
  } else {
    add(dialog, h, desc, errP);
  }
  const actions = el('div', null, { class: 'modal-actions' });
  const cancelBtn = button('ยกเลิก', close);
  const confirmBtn = el('button', confirmLabel, { type: 'button', class: danger ? 'danger-btn' : '' });
  function close() {
    backdrop.remove();
    if (previousFocus && typeof previousFocus.focus === 'function') previousFocus.focus();
  }
  backdrop.addEventListener('keydown', e => {
    if (e.key === 'Escape') close();
  });
  confirmBtn.addEventListener('click', async () => {
    if (expectedValue !== undefined && inputEl && inputEl.value.trim() !== expectedValue) {
      errP.hidden = false;
      errP.textContent = 'ข้อความยืนยันไม่ตรงกัน กรุณาตรวจสอบอีกครั้ง';
      return;
    }
    confirmBtn.disabled = true;
    errP.hidden = true;
    try {
      await onConfirm(inputEl ? inputEl.value : undefined);
      close();
    } catch (err) {
      errP.hidden = false;
      errP.textContent = err.message || 'ไม่สามารถดำเนินการได้';
    } finally {
      confirmBtn.disabled = false;
    }
  });
  add(actions, cancelBtn, confirmBtn);
  dialog.append(actions);
  backdrop.append(dialog);
  document.body.append(backdrop);
  (inputEl || confirmBtn).focus();
}

function renderMoodBarChart(parent, series, labelText) {
  const svgNS = 'http://www.w3.org/2000/svg';
  const wrap = el('div', null, { class: 'chart-box' });
  if (!series || !series.length || !series.some(d => (d.mean_mood ?? d.mood) !== null && (d.mean_mood ?? d.mood) !== undefined)) {
    wrap.append(el('p', 'ยังไม่มีข้อมูลเพียงพอสำหรับแสดงกราฟแนวโน้ม', { class: 'section-note' }));
    parent.append(wrap);
    return;
  }
  const w = 640;
  const h = 170;
  const padL = 28;
  const padB = 26;
  const plotW = w - padL - 12;
  const plotH = h - padB - 14;
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.setAttribute('class', 'mood-svg-chart');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', labelText || 'กราฟแนวโน้มระดับอารมณ์');

  for (let level = 0; level <= 4; level++) {
    const y = 14 + plotH - (level / 4) * plotH;
    const line = document.createElementNS(svgNS, 'line');
    line.setAttribute('x1', String(padL));
    line.setAttribute('x2', String(w - 10));
    line.setAttribute('y1', String(y));
    line.setAttribute('y2', String(y));
    line.setAttribute('stroke', '#dce2db');
    line.setAttribute('stroke-dasharray', level === 0 ? '' : '3 3');
    svg.appendChild(line);

    const lbl = document.createElementNS(svgNS, 'text');
    lbl.setAttribute('x', '4');
    lbl.setAttribute('y', String(y + 4));
    lbl.setAttribute('fill', '#536258');
    lbl.setAttribute('font-size', '11');
    lbl.textContent = String(level);
    svg.appendChild(lbl);
  }

  const n = series.length;
  const step = plotW / Math.max(n, 1);
  const barW = Math.max(6, Math.min(28, step * 0.62));
  const labelEvery = n > 14 ? 4 : n > 8 ? 2 : 1;

  series.forEach((pt, idx) => {
    const rawVal = pt.mean_mood !== undefined ? pt.mean_mood : pt.mood;
    const xCenter = padL + idx * step + step / 2;
    if (rawVal !== null && rawVal !== undefined) {
      const barH = Math.max(4, (Number(rawVal) / 4) * plotH);
      const rect = document.createElementNS(svgNS, 'rect');
      rect.setAttribute('x', String(xCenter - barW / 2));
      rect.setAttribute('y', String(14 + plotH - barH));
      rect.setAttribute('width', String(barW));
      rect.setAttribute('height', String(barH));
      rect.setAttribute('rx', '4');
      const fill = Number(rawVal) >= 2.5 ? '#235743' : Number(rawVal) >= 1.5 ? '#5b8a72' : '#b45309';
      rect.setAttribute('fill', fill);
      const titleNode = document.createElementNS(svgNS, 'title');
      titleNode.textContent = `${dateLabel(pt.date)}: ${Number(rawVal).toFixed(2)} / 4`;
      rect.appendChild(titleNode);
      svg.appendChild(rect);
    }
    if (idx % labelEvery === 0 || idx === n - 1) {
      const xl = document.createElementNS(svgNS, 'text');
      xl.setAttribute('x', String(xCenter));
      xl.setAttribute('y', String(h - 6));
      xl.setAttribute('text-anchor', 'middle');
      xl.setAttribute('fill', '#536258');
      xl.setAttribute('font-size', '10');
      xl.textContent = pt.date.slice(5);
      svg.appendChild(xl);
    }
  });
  wrap.append(svg);
  parent.append(wrap);
}

async function loadTeams() {
  const [td, wd] = await Promise.all([
    api('/teams'),
    api('/workspaces').catch(() => ({ workspaces: [] })),
  ]);
  S.teams = td.teams || [];
  S.workspaces = wd.workspaces || [];
  if (!S.teams.some(t => String(t.id) === String(S.team))) S.team = S.teams[0]?.id ?? null;
}

function navigate(page) {
  S.page = page;
  say('');
  render();
  main.focus();
}

function copyCodeButton(code, label = 'คัดลอกรหัสเชิญ') {
  const b = button(label, async () => {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(code);
      } else {
        const ta = el('textarea', code, { style: 'position:fixed;opacity:0' });
        document.body.append(ta);
        ta.select();
        document.execCommand('copy');
        ta.remove();
      }
      b.textContent = '✓ คัดลอกแล้ว';
      say('คัดลอกรหัสเชิญ "' + code + '" แล้ว ส่งให้เพื่อนร่วมทีมได้เลย');
      setTimeout(() => { if (b.isConnected) b.textContent = label; }, 2200);
    } catch {
      say('รหัสเชิญของคุณคือ: ' + code);
    }
  }, false);
  b.classList.add('copy-code-btn');
  return b;
}

function renderPersonalSubNav(area, activeKey) {
  const bar = el('div', null, { class: 'subnav-tabs', role: ' navigation', 'aria-label': 'สลับหน้าบันทึกส่วนตัว' });
  for (const [key, label] of [
    ['checkin', 'เช็กอินวันนี้'],
    ['history', 'ปฏิทินและแนวโน้มของฉัน'],
  ]) {
    const b = button(label, () => navigate(key));
    b.setAttribute('aria-pressed', String(activeKey === key));
    bar.append(b);
  }
  area.append(bar);
}

function renderTeamJoinAndCreateForms(container, isCompact = false) {
  const grid = el('div', null, { class: 'grid team-Quick-grid' });
  container.append(grid);

  const join = card(grid, 'เข้าร่วมทีมด้วยรหัสเชิญ');
  join.append(el('p', 'นำรหัสเชิญที่ได้รับจากหัวหน้าทีมมากรอกเพื่อเข้าร่วมทีมได้ทันที', { class: 'section-note' }));
  const { f: jf } = form(join, 'เข้าร่วมทีมทันที', async fd => {
    const rawCode = text(fd, 'join_code').replace(/\s+/g, '');
    const t = await api('/teams/join', 'POST', { join_code: rawCode });
    S.team = t.id;
    S.me = await api('/me').catch(() => S.me);
    await loadTeams();
    S.page = ['owner', 'manager'].includes(t.my_role) ? 'dashboard' : 'teams';
    render();
    main.focus();
    return 'เข้าร่วมทีม "' + t.name + '" สำเร็จแล้ว';
  });
  field(jf, 'รหัสเชิญเข้าทีม (Team Code)', 'join_code', {
    required: '',
    maxlength: 256,
    autocomplete: 'off',
    placeholder: 'วางรหัสเชิญที่นี่ เช่น 79WEmhvk...',
  });
  inputsFirst(jf);

  if (S.me.user.org_role === 'owner') {
    const create = card(grid, isCompact ? 'สร้างทีมเพิ่ม' : 'สร้างทีมใหม่');
    create.append(el('p', 'ตั้งชื่อทีมของคุณ ระบบจะสร้างรหัสเชิญสำหรับส่งให้สมาชิกทันที', { class: 'section-note' }));
    const { f: cf } = form(create, 'สร้างทีมใหม่', async fd => {
      const body = { name: text(fd, 'name'), description: text(fd, 'description') };
      if (S.workspaces.length) body.workspace_id = Number(S.workspaces[0].id);
      const t = await api('/teams', 'POST', body);
      S.team = t.id;
      await loadTeams();
      S.page = 'teams';
      render();
      main.focus();
      return 'สร้างทีม "' + t.name + '" เรียบร้อยแล้ว';
    });
    field(cf, 'ชื่อทีม', 'name', { required: '', maxlength: 120, placeholder: 'เช่น ทีมพัฒนาผลิตภัณฑ์' });
    field(cf, 'คำอธิบายสั้นๆ (ไม่บังคับ)', 'description', { maxlength: 300, placeholder: 'เช่น ดูแลสุขภาวะสมาชิกในโปรเจกต์' });
    inputsFirst(cf);
  }
}

function renderTeamBannerAndTabs(area, activeTab) {
  const cur = team();
  if (!cur) {
    renderTeamJoinAndCreateForms(area, false);
    return false;
  }

  const banner = el('section', null, { class: 'card team-hub-banner' });
  const topRow = el('div', null, { class: 'team-hub-top' });
  const titleBox = el('div', null, { class: 'team-hub-title' });
  add(
    titleBox,
    el('div', null, { class: 'row' }),
  );
  add(
    titleBox.firstChild,
    el('h2', 'ทีม: ' + cur.name, { style: 'margin:0' }),
    el('span', roleLabel(cur.my_role), { class: 'badge' }),
  );
  if (cur.description) titleBox.append(el('p', cur.description, { class: 'section-note', style: 'margin-top:4px' }));
  topRow.append(titleBox);

  if (S.teams.length > 1) {
    const switcher = el('div', null, { class: 'team-switcher-inline' });
    const s = el('select', null, { 'aria-label': 'สลับทีม' });
    for (const t of S.teams) s.append(el('option', t.name + ' (' + roleLabel(t.my_role) + ')', { value: t.id }));
    s.value = String(cur.id);
    s.addEventListener('change', () => {
      S.team = Number(s.value);
      render();
    });
    switcher.append(s);
    topRow.append(switcher);
  }
  banner.append(topRow);

  if (cur.join_code) {
    const inviteBar = el('div', null, { class: 'invite-code-bar' });
    const leftInfo = el('div', null, { class: 'invite-code-info' });
    add(
      leftInfo,
      el('small', 'รหัสเชิญสมาชิกเข้าทีมนี้ (ส่งรหัสนี้ให้เพื่อนกรอกเข้าทีมได้เลย):'),
      el('code', cur.join_code, { class: 'invite-code-Value code' }),
    );
    inviteBar.append(leftInfo, copyCodeButton(cur.join_code, 'คัดลอกรหัสเชิญ'));
    banner.append(inviteBar);
  }

  const moreDet = el('details', null, { class: 'team-more-actions' });
  moreDet.append(el('summary', '+ เข้าร่วมทีมอื่นด้วยรหัสเชิญ หรือ สร้างทีมเพิ่ม'));
  renderTeamJoinAndCreateForms(moreDet, true);
  banner.append(moreDet);

  area.append(banner);

  if (canManage()) {
    const tabs = el('div', null, { class: 'subnav-tabs team-subnav', role: 'navigation', 'aria-label': 'เมนูจัดการทีม' });
    for (const [key, label] of [
      ['dashboard', 'ภาพรวมทีม'],
      ['members', 'สมาชิกและรหัสเชิญ'],
      ['followups', 'การติดตามดูแล'],
      ['monthly_report', 'รายงานประจำเดือน'],
    ]) {
      const b = button(label, () => navigate(key));
      b.setAttribute('aria-pressed', String(activeTab === key));
      tabs.append(b);
    }
    area.append(tabs);
  }
  return true;
}

function shell() {
  header.replaceChildren();
  document.body.classList.toggle('signed-in', Boolean(S.me));
  const top = el('div', null, { class: 'top' });
  const brand = el('div', null, { class: 'brand' });
  add(brand, el('span', null, { 'aria-hidden': 'true' }), document.createTextNode('BurningUpp'));
  if (S.health?.database_mode === 'supabase') {
    brand.append(el('small', ' · Cloud', { class: 'brand-mode' }));
  }
  top.append(brand);
  header.append(top);
  if (!S.me) return;

  const toggle = button('เมนู', () => {
    const open = toggle.getAttribute('aria-expanded') !== 'true';
    toggle.setAttribute('aria-expanded', String(open));
    toggle.textContent = open ? 'ปิดเมนู' : 'เมนู';
    nav.hidden = !open;
  });
  toggle.classList.add('menu-toggle');
  toggle.setAttribute('aria-expanded', 'false');
  toggle.setAttribute('aria-controls', 'primary-navigation');
  top.append(toggle);

  const nav = el('nav', null, { id: 'primary-navigation', class: 'navigation', 'aria-label': 'เมนูหลัก' });
  nav.hidden = true;
  const info = el('div', null, { class: 'identity' });
  add(
    info,
    el('p', S.me.user.display_name, { class: 'organization' }),
    el('p', S.me.organization.name + ' · ' + roleLabel(S.me.user.org_role)),
  );
  nav.append(info);

  const personalActive = ['checkin', 'history', 'member_dashboard'].includes(S.page);
  const teamActive = ['teams', 'dashboard', 'members', 'followups', 'monthly_report', 'monthlyReport', 'report'].includes(S.page);

  const mainNavItems = [
    ['checkin', 'เช็กอินและบันทึก', personalActive],
    ['assessment', 'แบบประเมิน Burnout', S.page === 'assessment'],
    ['teams', S.teams.length ? 'ทีมของฉัน (' + S.teams.length + ')' : 'เข้าร่วม / สร้างทีม', teamActive],
    ['account', 'บัญชีตั้งค่า', S.page === 'account'],
    ...(isPlatformAdmin() ? [['admin', 'ผู้ดูแลระบบ', S.page === 'admin']] : []),
  ];

  const group = el('div', null, { class: 'nav-group' });
  for (const [key, name, isCurrent] of mainNavItems) {
    const b = button(name, () => {
      if (key === 'teams' && S.teams.length && canManage()) {
        navigate('dashboard');
      } else {
        navigate(key);
      }
    }, false);
    if (isCurrent) b.setAttribute('aria-current', 'page');
    group.append(b);
  }
  nav.append(group);

  const footerActions = el('div', null, { class: 'nav-footer' });
  const logoutBtn = button('ออกจากระบบ', async () => {
    await api('/auth/logout', 'POST').catch(() => {});
    sessionGeneration++;
    S.me = null;
    S.teams = [];
    S.workspaces = [];
    S.team = null;
    S.auth = 'login';
    render();
    main.focus();
    say('ออกจากระบบแล้ว');
  });
  logoutBtn.classList.add('nav-logout-btn');
  footerActions.append(logoutBtn);
  nav.append(footerActions);

  header.append(nav);
}

function render() {
  const version = ++generation;
  if (S.me && ['dashboard', 'followups', 'members', 'monthly_report', 'monthlyReport', 'report'].includes(S.page) && !canManage()) {
    S.page = 'teams';
  }
  if (S.me && S.page === 'admin' && !isPlatformAdmin()) {
    S.page = 'checkin';
  }
  shell();
  main.replaceChildren();
  if (!S.me) {
    authPage();
    return;
  }

  const titles = {
    member_dashboard: 'ปฏิทินและแนวโน้มของฉัน',
    checkin: 'วันนี้ คุณรู้สึกอย่างไร',
    history: 'ปฏิทินและแนวโน้มของฉัน',
    teams: 'ทีมของฉัน',
    dashboard: 'ทีมของฉัน · ภาพรวมทีม',
    monthly_report: 'ทีมของฉัน · รายงานประจำเดือน',
    monthlyReport: 'ทีมของฉัน · รายงานประจำเดือน',
    report: 'ทีมของฉัน · รายงานประจำเดือน',
    followups: 'ทีมของฉัน · การติดตามดูแล',
    members: 'ทีมของฉัน · สมาชิกและรหัสเชิญ',
    assessment: 'แบบประเมินภาวะหมดไฟ',
    admin: 'ผู้ดูแลระบบ',
    account: 'บัญชีและการตั้งค่า',
  };
  const title = titles[S.page] || 'BurningUpp';
  const heading = el('div', null, { class: 'page-heading' });
  add(heading, el('h1', title));
  main.append(heading);

  const area = el('div');
  main.append(area);
  const loaders = {
    member_dashboard: memberDashboardPage,
    checkin: checkinPage,
    history: historyPage,
    teams: teamsPage,
    dashboard: dashboardPage,
    monthly_report: monthlyReportPage,
    monthlyReport: monthlyReportPage,
    report: monthlyReportPage,
    followups: followupsPage,
    members: membersPage,
    assessment: assessmentPage,
    admin: adminPage,
    account: accountPage,
  };
  const page = S.page;
  const loading = el('p', 'กำลังโหลดข้อมูล…', { class: 'loading', role: 'status' });
  area.append(loading);
  area.setAttribute('aria-busy', 'true');
  Promise.resolve()
    .then(() => {
      if (version === generation) return loaders[page](area, version);
    })
    .then(() => {
      loading.remove();
      area.removeAttribute('aria-busy');
    })
    .catch(err => {
      if (version !== generation) return;
      area.removeAttribute('aria-busy');
      area.replaceChildren();
      const c = card(area, 'โหลดข้อมูลไม่สำเร็จ');
      add(c, el('p', err.message, { class: 'error', role: 'alert' }), button('ลองอีกครั้ง', () => { render(); main.focus(); }));
    });
}

function authPage() {
  const wrap = el('div', null, { class: 'auth' });
  const intro = el('section', null, { class: 'auth-intro' });
  add(
    intro,
    el('h1', 'พักสักนิด แล้วค่อยไปต่อด้วยกัน'),
    el('p', 'พื้นที่เล็ก ๆ สำหรับวันที่ดีขึ้น', { class: 'welcome' }),
    el('p', 'เช็กอินความรู้สึกรายวัน สำรวจภาวะหมดไฟ และดูแลสุขภาวะของทีมอย่างเรียบง่ายและเป็นส่วนตัว'),
  );
  wrap.append(intro);
  main.append(wrap);

  const c = card(wrap);
  c.classList.add('auth-panel');
  const tabs = el('div', null, { class: 'auth-tabs', role: 'group', 'aria-label': 'เลือกวิธีเข้าใช้งาน' });
  for (const [key, label] of [
    ['login', 'เข้าสู่ระบบ'],
    ['member', 'มีรหัสเชิญเข้าทีม'],
    ['organization', 'สร้างทีมใหม่'],
  ]) {
    const b = button(label, () => { S.auth = key; render(); main.focus(); });
    b.setAttribute('aria-pressed', String(S.auth === key));
    tabs.append(b);
  }
  c.append(tabs);

  const mode = S.auth;
  if (mode === 'reset') {
    c.append(el('h2', 'กู้คืนรหัสผ่าน'));
    c.append(el('p', 'ขอรีเซ็ตรหัสผ่านด้วยอีเมลของคุณ หรือใช้โทเคนที่ได้รับเพื่อตั้งรหัสผ่านใหม่', { class: 'section-note' }));
    const { f: reqForm } = form(c, 'ส่งคำขอรีเซ็ตรหัสผ่าน', async fd => {
      const r = await api('/auth/password-reset/request', 'POST', { email: text(fd, 'email') });
      return r.message;
    });
    field(reqForm, 'อีเมลบัญชีของคุณ', 'email', { type: 'email', required: '', maxlength: 254, autocomplete: 'email' });
    inputsFirst(reqForm);

    const confirmWrap = el('div', null, { class: 'auth-subbox' });
    confirmWrap.append(el('h3', 'มีโทเคนรีเซ็ตแล้ว? ตั้งรหัสผ่านใหม่'));
    const { f: confForm } = form(confirmWrap, 'ยืนยันรหัสผ่านใหม่', async fd => {
      await api('/auth/password-reset/confirm', 'POST', {
        token: text(fd, 'token'),
        new_password: String(fd.get('new_password')),
      });
      S.auth = 'login';
      render();
      return 'ตั้งรหัสผ่านใหม่สำเร็จ กรุณาเข้าสู่ระบบ';
    });
    field(confForm, 'โทเคนรีเซ็ตรหัสผ่าน', 'token', { required: '', minlength: 12, maxlength: 256, autocomplete: 'off' });
    field(confForm, 'รหัสผ่านใหม่ (10–128 ตัวอักษร)', 'new_password', { type: 'password', required: '', minlength: 10, maxlength: 128, autocomplete: 'new-password' });
    inputsFirst(confForm);
    c.append(confirmWrap);
    c.append(button('← กลับไปหน้าเข้าสู่ระบบ', () => { S.auth = 'login'; render(); }));
    return;
  }

  c.append(el('h2', mode === 'login' ? 'เข้าสู่ระบบ' : mode === 'organization' ? 'สร้างทีมใหม่ (สำหรับหัวหน้าทีม)' : 'สมัครและเข้าทีมด้วยรหัสเชิญ'));
  if (mode === 'organization') {
    c.append(el('p', 'ระบบจะสร้างพื้นที่ทำงานและทีมแรกให้คุณทันที พร้อมรหัสเชิญสำหรับส่งให้สมาชิก', { class: 'section-note' }));
  } else if (mode === 'member') {
    c.append(el('p', 'วางรหัสเชิญที่ได้รับจากหัวหน้าทีมเพื่อสร้างบัญชีและเข้าร่วมทีมทันที', { class: 'section-note' }));
  }

  const { f } = form(c, mode === 'login' ? 'เข้าสู่ระบบ' : mode === 'organization' ? 'สร้างทีมและเริ่มใช้งาน' : 'เข้าร่วมทีมและเริ่มใช้งาน', async fd => {
    const body = { email: text(fd, 'email'), password: String(fd.get('password')) };
    if (mode !== 'login') {
      body.display_name = text(fd, 'display_name');
      if (mode === 'organization') {
        body.organization_name = text(fd, 'organization_name');
      } else {
        body.join_code = text(fd, 'join_code').replace(/\s+/g, '');
      }
    }
    const endpoint = mode === 'login' ? '/auth/login' : mode === 'organization' ? '/auth/register-organization' : '/auth/register-member';
    S.me = await api(endpoint, 'POST', body);
    let warning = '';
    try {
      await loadTeams();
      if (mode === 'organization' && !S.teams.length) {
        const wsId = S.workspaces[0]?.id;
        const createdTeam = await api('/teams', 'POST', {
          name: body.organization_name,
          description: 'ทีมหลักของ ' + body.organization_name,
          ...(wsId ? { workspace_id: Number(wsId) } : {}),
        });
        S.team = createdTeam.id;
        await loadTeams();
      }
    } catch (err) {
      if (!S.me) throw err;
      warning = 'โหลดข้อมูลทีมไม่สำเร็จ: ' + err.message;
    }
    S.page = mode === 'login' ? 'checkin' : 'teams';
    render();
    main.focus();
    return warning ? 'เข้าสู่ระบบแล้ว · ' + warning : 'เข้าสู่ระบบเรียบร้อย';
  });
  if (mode === 'organization') field(f, 'ชื่อทีม / ชื่อองค์กรของคุณ', 'organization_name', { required: '', maxlength: 120, autocomplete: 'organization', placeholder: 'เช่น ทีมพัฒนาซอฟต์แวร์' });
  if (mode === 'member') field(f, 'รหัสเชิญเข้าทีม (Team Code)', 'join_code', { required: '', maxlength: 256, autocomplete: 'off', placeholder: 'วางรหัสเชิญที่ได้รับจากหัวหน้าทีม' });
  if (mode !== 'login') field(f, 'ชื่อเล่นหรือชื่อที่แสดงในทีม', 'display_name', { required: '', maxlength: 80, autocomplete: 'name', placeholder: 'เช่น นิวตริโน่' });
  field(f, 'อีเมล', 'email', { type: 'email', required: '', maxlength: 254, autocomplete: 'email' });
  field(f, mode === 'login' ? 'รหัสผ่าน' : 'ตั้งรหัสผ่าน (อย่างน้อย 10 ตัวอักษร)', 'password', {
    type: 'password',
    required: '',
    maxlength: 128,
    ...(mode === 'login' ? {} : { minlength: 10 }),
    autocomplete: mode === 'login' ? 'current-password' : 'new-password',
  });
  inputsFirst(f);

  if (mode === 'login') {
    const forgotRow = el('div', null, { style: 'margin-top:12px;text-align:right' });
    const forgotBtn = button('ลืมรหัสผ่าน?', () => { S.auth = 'reset'; render(); });
    forgotBtn.classList.add('text-link-btn');
    forgotRow.append(forgotBtn);
    c.append(forgotRow);
  }
}

async function memberDashboardPage(area, version) {
  return historyPage(area, version);
}

async function checkinPage(area, version) {
  renderPersonalSubNav(area, 'checkin');
  const today = S.me.today;
  const d = await api('/checkins?from=' + today + '&to=' + today);
  if (version !== generation) return;
  const entry = d.entries.find(e => e.date === today);
  const selectedTags = new Set(Array.isArray(entry?.mood_tags) ? entry.mood_tags : []);
  const moodEmojis = ['😣', '😔', '😐', '🙂', '😊'];

  const c = card(area, (entry ? '✓ เช็กอินวันนี้เรียบร้อยแล้ว · ' : 'บันทึกความรู้สึกวันนี้ · ') + dateLabel(today));
  c.append(el('p', 'เลือกความรู้สึกที่ตรงกับคุณที่สุด ข้อมูลนี้เป็นความลับส่วนตัว หัวหน้าทีมจะเห็นเฉพาะค่าเฉลี่ยรวมของทีมเท่านั้น', { class: 'section-note' }));
  const { f } = form(c, entry ? 'อัปเดตเช็กอินวันนี้' : 'บันทึกเช็กอินวันนี้', async fd => {
    const tags = [...selectedTags];
    const saved = await api('/checkins/today', 'PUT', {
      mood: Number(fd.get('mood')),
      mood_tags: tags,
      activity: text(fd, 'activity'),
      private_note: text(fd, 'private_note'),
    });
    return 'บันทึกความรู้สึกวันที่ ' + dateLabel(saved.date) + ' เรียบร้อยแล้ว';
  });

  const fs = el('fieldset');
  const choices = el('div', null, { class: 'moods' });
  add(fs, el('legend', '1. วันนี้คุณรู้สึกอย่างไร? (เลือก 1 ข้อ)'), choices);
  moods.forEach((m, i) => {
    const l = el('label');
    const r = el('input', null, { type: 'radio', name: 'mood', value: i, required: '' });
    if (entry?.mood === i) r.checked = true;
    add(l, r, el('span', moodEmojis[i] + ' ' + i + ' · ' + m, { class: 'mood-label' }), el('span', 'เลือกแล้ว', { class: 'mood-mark', 'aria-hidden': 'true' }));
    choices.append(l);
  });
  f.append(fs);

  const tagsField = el('fieldset', null, { class: 'tags-fieldset' });
  tagsField.append(el('legend', '2. แท็กบริบทวันนี้ (ไม่บังคับ · เลือกได้สูงสุด 5 ข้อ)'));
  const tagChips = el('div', null, { class: 'tag-chips' });
  for (const tName of PRESET_MOOD_TAGS) {
    const chip = button(tName, () => {
      if (selectedTags.has(tName)) {
        selectedTags.delete(tName);
      } else if (selectedTags.size < 5) {
        selectedTags.add(tName);
      } else {
        say('เลือกแท็กได้สูงสุด 5 รายการ');
        return;
      }
      chip.setAttribute('aria-pressed', String(selectedTags.has(tName)));
    });
    chip.classList.add('tag-chip');
    chip.setAttribute('aria-pressed', String(selectedTags.has(tName)));
    tagChips.append(chip);
  }
  tagsField.append(tagChips);
  f.append(tagsField);

  field(f, '3. กิจกรรมหลักวันนี้ (ไม่บังคับ)', 'activity', { maxlength: 200, value: entry?.activity || '', placeholder: 'เช่น ประชุมโปรเจกต์, เคลียร์งานค้าง' });
  field(f, '4. บันทึกส่วนตัวถึงตัวเอง (ไม่บังคับ · หัวหน้าทีมอ่านไม่ได้)', 'private_note', { multiline: true, maxlength: 2000, value: entry?.private_note || '', placeholder: 'เขียนระบายหรือจดบันทึกสั้นๆ สำหรับตัวเอง...' });
  inputsFirst(f);
}

function metrics(parent, t) {
  const wrap = el('div', null, { class: 'metrics' });
  for (const [label, value, detail] of [
    ['เฉลี่ย 7 วันล่าสุด', val(t.current_mean), 'จาก ' + t.current_count + ' เช็กอิน'],
    ['เฉลี่ย 7 วันก่อนหน้า', val(t.previous_mean), 'จาก ' + t.previous_count + ' เช็กอิน'],
    ['การเปลี่ยนแปลง', t.delta === null || t.delta === undefined ? 'ยังเปรียบเทียบไม่ได้' : (t.delta > 0 ? '+' : '') + val(t.delta), 'ระดับความรู้สึก 0–4'],
  ]) {
    const m = el('div', null, { class: 'metric' });
    add(m, el('small', label), el('strong', value), el('small', detail));
    wrap.append(m);
  }
  parent.append(wrap);
}

function shiftMonth(monthStr, delta) {
  const [y, m] = monthStr.split('-').map(Number);
  const d = new Date(Date.UTC(y, m - 1 + delta, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`;
}

async function historyPage(area, version) {
  renderPersonalSubNav(area, 'history');
  const today = S.me.today;
  const current = today.slice(0, 7);
  if (!S.month || S.month > current) S.month = current;
  const month = S.month;
  const first = month + '-01';
  const lastDate = new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0)).getUTCDate();
  const last = month + '-' + String(lastDate).padStart(2, '0');
  const end = last > today ? today : last;
  const [d, mdash] = await Promise.all([
    api('/checkins?from=' + first + '&to=' + end),
    api('/me/dashboard').catch(() => null),
  ]);
  if (version !== generation) return;

  const insight = card(area, 'แนวโน้มความรู้สึกของฉัน');
  metrics(insight, d.insight);
  if (mdash?.recent_series?.length) {
    renderMoodBarChart(insight, mdash.recent_series, 'กราฟอารมณ์ส่วนตัว 14 วันล่าสุด');
  }
  if (Array.isArray(mdash?.top_tags) && mdash.top_tags.length) {
    const tagRow = el('div', null, { class: 'tags-row' });
    tagRow.append(el('span', 'แท็กที่พบบ่อยใน 30 วัน: ', { class: 'section-note' }));
    for (const item of mdash.top_tags) tagRow.append(el('span', item.tag + ' (' + item.count + ')', { class: 'badge tag-pill' }));
    insight.append(tagRow);
  }
  insight.append(el('p', 'เปรียบเทียบ 7 วันล่าสุดกับ 7 วันก่อนหน้า ค่าเฉลี่ยคำนวณจากวันที่เช็กอินจริงและเป็นข้อมูลส่วนตัวของคุณเท่านั้น', { class: 'section-note' }));

  const c = card(area);
  c.classList.add('calendar-card');
  const heading = el('div', null, { class: 'calendar-heading' });
  heading.append(el('h2', 'ปฏิทินบันทึก'));
  const navWrap = el('div', null, { class: 'month-nav', role: 'toolbar', 'aria-label': 'เลือกเดือนปฏิทิน' });
  const prevMonthStr = shiftMonth(month, -1);
  const nextMonthStr = shiftMonth(month, 1);
  const prevBtn = button('‹ เดือนก่อนหน้า', () => { S.month = prevMonthStr; render(); main.focus(); });
  prevBtn.setAttribute('aria-label', 'ไปยังเดือนก่อนหน้า (' + prevMonthStr + ')');
  const nextBtn = button('เดือนถัดไป ›', () => { if (nextMonthStr <= current) { S.month = nextMonthStr; render(); main.focus(); } });
  nextBtn.setAttribute('aria-label', 'ไปยังเดือนถัดไป (' + nextMonthStr + ')');
  if (nextMonthStr > current) {
    nextBtn.disabled = true;
    nextBtn.setAttribute('aria-disabled', 'true');
  }
  const monthSelectLabel = el('label', 'เดือนและปี', { class: 'visually-hidden' });
  const monthSelect = el('select', null, { 'aria-label': 'เลือกเดือนและปี' });
  const [currY, currM] = current.split('-').map(Number);
  for (let y = currY; y >= currY - 2; y--) {
    const maxM = y === currY ? currM : 12;
    for (let m = maxM; m >= 1; m--) {
      const mStr = `${y}-${String(m).padStart(2, '0')}`;
      monthSelect.append(el('option', `${thaiMonthNames[m - 1]} ${y + 543} (${y})`, { value: mStr }));
    }
  }
  if (![...monthSelect.options].some(o => o.value === month)) {
    const [mY, mM] = month.split('-').map(Number);
    monthSelect.append(el('option', `${thaiMonthNames[mM - 1]} ${mY + 543} (${mY})`, { value: month }));
  }
  monthSelect.value = month;
  monthSelect.addEventListener('change', () => {
    if (monthSelect.value && monthSelect.value <= current) {
      S.month = monthSelect.value;
      render();
      main.focus();
    }
  });
  add(navWrap, prevBtn, monthSelectLabel, monthSelect, nextBtn);
  add(heading, navWrap, el('p', 'มีบันทึก: ✓ และระดับความรู้สึก · ขาด: — และเส้นประ · อนาคต: ·', { class: 'legend-copy' }));
  c.append(heading);

  const cal = el('div', null, { class: 'calendar', role: 'group', 'aria-label': 'ปฏิทินเดือน ' + month });
  const detail = el('div', 'เลือกวันที่เพื่อดูรายละเอียด', { class: 'detail', role: 'status', 'aria-live': 'polite' });
  const map = new Map(d.entries.map(e => [e.date, e]));
  for (const day of ['อา.', 'จ.', 'อ.', 'พ.', 'พฤ.', 'ศ.', 'ส.']) cal.append(el('div', day, { class: 'weekday' }));
  const offset = new Date(first + 'T00:00:00Z').getUTCDay();
  for (let i = 0; i < offset; i++) cal.append(el('div', null, { 'aria-hidden': 'true' }));
  for (let i = 1; i <= lastDate; i++) {
    const date = month + '-' + String(i).padStart(2, '0');
    const entry = map.get(date);
    const future = date > today;
    const b = button('', () => {
      cal.querySelectorAll('button').forEach(n => n.setAttribute('aria-pressed', 'false'));
      b.setAttribute('aria-pressed', 'true');
      detail.replaceChildren(el('strong', dateLabel(date)));
      if (entry) {
        const tagLine = Array.isArray(entry.mood_tags) && entry.mood_tags.length ? 'แท็ก: ' + entry.mood_tags.join(', ') : '';
        add(
          detail,
          el('p', 'ความรู้สึก: ' + entry.mood + ' ' + moods[entry.mood]),
          tagLine ? el('p', tagLine) : null,
          el('p', 'กิจกรรม: ' + (entry.activity || 'ไม่ได้ระบุ')),
          el('p', 'บันทึกส่วนตัว: ' + (entry.private_note || 'ไม่ได้ระบุ')),
        );
      } else {
        detail.append(el('p', future ? 'ยังไม่ถึงวันนี้' : 'ไม่มีเช็กอินในวันนี้'));
      }
    });
    b.className='day '+(entry?'recorded':future?'future':'missing');
    b.setAttribute('aria-label', dateLabel(date) + ' ' + (entry ? 'มีบันทึก ' + entry.mood + ' ' + moods[entry.mood] : future ? 'วันอนาคต' : 'ไม่มีเช็กอิน'));
    b.setAttribute('aria-pressed', 'false');
    add(b, el('span', i), el('small', entry ? '✓ ' + entry.mood : future ? '·' : '—', { 'aria-hidden': 'true' }));
    cal.append(b);
  }
  add(c, cal, detail);

  const listEntries = (S.historyFrom && S.historyTo)
    ? (await api('/checkins?from=' + encodeURIComponent(S.historyFrom) + '&to=' + encodeURIComponent(S.historyTo))).entries
    : d.entries;
  if (version !== generation) return;

  const listHeading = (S.historyFrom && S.historyTo)
    ? 'รายละเอียดบันทึก (' + S.historyFrom + ' ถึง ' + S.historyTo + ') · ' + listEntries.length + ' วัน'
    : 'รายละเอียดบันทึก · ' + listEntries.length + ' วัน';
  const list = card(area, listHeading);

  const filterForm = el('form', null, { class: 'history-filter-form', 'aria-label': 'กรองประวัติตามช่วงวันที่' });
  const fromLbl = el('label', 'ตั้งแต่วันที่');
  const fromInp = el('input', null, { type: 'date', name: 'from', value: S.historyFrom || first, max: today });
  fromLbl.append(fromInp);
  const toLbl = el('label', 'ถึงวันที่');
  const toInp = el('input', null, { type: 'date', name: 'to', value: S.historyTo || end, max: today });
  toLbl.append(toInp);
  const applyBtn = button('กรองช่วงวันที่', null, 'secondary');
  applyBtn.type = 'submit';
  filterForm.addEventListener('submit', e => {
    e.preventDefault();
    const fVal = fromInp.value;
    const tVal = toInp.value;
    if (!fVal || !tVal) return;
    if (fVal > tVal) {
      say('วันที่เริ่มต้นต้องไม่มากกว่าวันที่สิ้นสุด', 'error');
      return;
    }
    S.historyFrom = fVal;
    S.historyTo = tVal;
    render();
  });
  filterForm.append(fromLbl, toLbl, applyBtn);
  if (S.historyFrom || S.historyTo) {
    const resetBtn = button('ล้างตัวกรอง', () => {
      S.historyFrom = '';
      S.historyTo = '';
      render();
    }, 'secondary');
    filterForm.append(resetBtn);
  }
  list.append(filterForm);

  if (!listEntries.length) list.append(el('p', (S.historyFrom && S.historyTo) ? 'ยังไม่มีบันทึกในช่วงวันที่ที่เลือก' : 'ยังไม่มีบันทึกในเดือนนี้'));
  for (const e of [...listEntries].reverse()) {
    const details = el('details');
    const tagStr = Array.isArray(e.mood_tags) && e.mood_tags.length ? ' · [' + e.mood_tags.join(', ') + ']' : '';
    add(
      details,
      el('summary', dateLabel(e.date) + ' · ' + e.mood + ' ' + moods[e.mood] + tagStr),
      el('p', 'กิจกรรม: ' + (e.activity || 'ไม่ได้ระบุ'), { class: 'preserve' }),
      el('p', 'บันทึกส่วนตัว: ' + (e.private_note || 'ไม่ได้ระบุ'), { class: 'preserve' }),
    );
    list.append(details);
  }
}

async function teamsPage(area, version) {
  await loadTeams();
  if (version !== generation) return;
  shell();

  if (!S.teams.length) {
    renderTeamJoinAndCreateForms(area, false);
    return;
  }

  if (canManage()) {
    return membersPage(area, version);
  }

  renderTeamBannerAndTabs(area, 'teams');
  const cur = team();
  const memberCard = card(area, 'คุณเป็นสมาชิกของทีม "' + cur.name + '"');
  add(
    memberCard,
    el('p', 'คุณสามารถบันทึกความรู้สึกประจำวันและทำแบบประเมินภาวะหมดไฟเพื่อดูแลใจตัวเอง โดยข้อมูลบันทึกส่วนตัวจะไม่ถูกเปิดเผยต่อหัวหน้าทีม', { class: 'section-note' }),
  );
  const actions = el('div', null, { class: 'row dashboard-cta-row' });
  add(
    actions,
    button('ไปเช็กอินความรู้สึกวันนี้', () => navigate('checkin'), false),
    button('ทำแบบประเมิน Burnout', () => navigate('assessment')),
  );
  memberCard.append(actions);
}

async function dashboardPage(area, version) {
  if (!S.teams.length) await loadTeams();
  if (version !== generation) return;
  if (!renderTeamBannerAndTabs(area, 'dashboard')) return;
  const id = team().id;
  const period = S.analyticsPeriod || 'weekly';
  const [d, analytics] = await Promise.all([
    api('/teams/' + id + '/dashboard'),
    api('/teams/' + id + '/analytics?period=' + period).catch(() => null),
  ]);
  if (version !== generation) return;

  const overview = card(area, 'แนวโน้มอารมณ์ของทีม · ' + dateLabel(d.today));
  overview.append(el('p', 'สมาชิกในทีมทั้งหมด ' + d.member_count + ' คน', { class: 'section-note' }));
  const teamActions = el('div', null, { class: 'team-dashboard-actions row' });
  const wBtn = button('ดูรายสัปดาห์ (7 วัน)', () => { S.analyticsPeriod = 'weekly'; render(); }, period !== 'weekly');
  const mBtn = button('ดูรายเดือน (30 วัน)', () => { S.analyticsPeriod = 'monthly'; render(); }, period !== 'monthly');
  add(teamActions, wBtn, mBtn);
  overview.append(teamActions);

  if (analytics && period === 'monthly') {
    const mMetrics = el('div', null, { class: 'metrics' });
    const c1 = el('div', null, { class: 'metric' });
    add(c1, el('small', 'เฉลี่ย 30 วันล่าสุด'), el('strong', val(analytics.current_period?.mean_mood)), el('small', 'จาก ' + (analytics.current_period?.count ?? 0) + ' เช็กอิน'));
    const c2 = el('div', null, { class: 'metric' });
    add(c2, el('small', 'เฉลี่ย 30 วันก่อนหน้า'), el('strong', val(analytics.previous_period?.mean_mood)), el('small', 'จาก ' + (analytics.previous_period?.count ?? 0) + ' เช็กอิน'));
    const c3 = el('div', null, { class: 'metric' });
    const dlt = analytics.delta;
    add(c3, el('small', 'ความครบถ้วนของข้อมูล'), el('strong', val(analytics.data_completeness, 1) + '%'), el('small', dlt === null ? 'ยังเปรียบเทียบไม่ได้' : 'Δ ' + (dlt > 0 ? '+' : '') + val(dlt)));
    add(mMetrics, c1, c2, c3);
    overview.append(mMetrics);
  } else {
    metrics(overview, d.trend);
  }

  if (analytics) {
    renderMoodBarChart(overview, analytics.daily_series, 'กราฟแนวโน้มอารมณ์รวมของทีม');
    overview.append(el('p', 'อ้างอิงข้อมูลจริงจากฐานข้อมูล (ความครบถ้วน ' + val(analytics.data_completeness, 1) + '%)', { class: 'section-note' }));
  }
  add(overview, el('p', d.disclaimer, { class: 'muted preserve' }));

  const bs = d.burnout_summary;
  const bCard = card(area, 'ภาพรวมความเสี่ยงภาวะหมดไฟของทีม (Team Burnout Overview)');
  bCard.classList.add('burnout-card');
  if (!bs || bs.status === 'insufficient_data') {
    const noticeBox = el('div', null, { class: 'burnout-notice callout-box' });
    const noticeMsg = bs?.message || 'ต้องมีสมาชิกทำแบบประเมินอย่างน้อย 3 คน เพื่อรักษาความเป็นส่วนตัวในการแสดงผลภาพรวม';
    const totalAssessed = bs?.total_assessed ?? 0;
    add(noticeBox, el('p', noticeMsg, { class: 'burnout-notice-text' }), el('p', 'ประเมินแล้ว ' + totalAssessed + ' / ' + d.member_count + ' คน', { class: 'burnout-participation-stat' }));
    bCard.append(noticeBox);
  } else if (bs.status === 'available') {
    const riskLabels = { low: 'ความเสี่ยงต่ำ', moderate: 'ความเสี่ยงปานกลาง', high: 'ความเสี่ยงสูง' };
    const riskClasses = { low: 'risk-low', moderate: 'risk-moderate', high: 'risk-high' };
    const badgeText = riskLabels[bs.team_risk_level] || bs.team_risk_level;
    const badgeClass = riskClasses[bs.team_risk_level] || 'badge';
    const riskHeading = el('div', null, { class: 'burnout-risk-heading' });
    add(riskHeading, el('span', 'ระดับความเสี่ยงภาพรวม: ', { class: 'burnout-label' }), el('span', badgeText, { class: 'risk-badge ' + badgeClass }));
    const participationP = el('p', 'ประเมินแล้ว ' + bs.total_assessed + '/' + d.member_count + ' คน (' + val(bs.participation_rate, 1) + '%)', { class: 'burnout-participation' });
    const topMetrics = el('div', null, { class: 'metrics burnout-metrics' });
    const m1 = el('div', null, { class: 'metric' });
    add(m1, el('small', 'คะแนนเฉลี่ยรวมภาพรวมของทีม'), el('strong', val(bs.average_score) + ' / 4.00'), el('small', 'ระดับ: ' + badgeText));
    const m2 = el('div', null, { class: 'metric' });
    add(m2, el('small', 'อัตราการมีส่วนร่วม (Participation Rate)'), el('strong', val(bs.participation_rate, 1) + '%'), el('small', 'ประเมินแล้ว ' + bs.total_assessed + ' จาก ' + d.member_count + ' คน'));
    add(topMetrics, m1, m2);
    const distWrap = el('div', null, { class: 'risk-distribution-section' });
    distWrap.append(el('h3', 'สัดส่วนผู้ที่มีความเสี่ยงแต่ละระดับ (Risk Distribution)'));
    const distGrid = el('div', null, { class: 'risk-distribution-grid' });
    for (const [label, cls] of [
      ['เสี่ยงต่ำ: ' + (bs.risk_distribution?.low ?? 0) + ' คน', 'risk-low'],
      ['เสี่ยงปานกลาง: ' + (bs.risk_distribution?.moderate ?? 0) + ' คน', 'risk-moderate'],
      ['เสี่ยงสูง: ' + (bs.risk_distribution?.high ?? 0) + ' คน', 'risk-high'],
    ]) {
      const item = el('div', null, { class: 'risk-dist-card ' + cls });
      item.append(el('p', label, { class: 'risk-dist-label' }));
      distGrid.append(item);
    }
    distWrap.append(distGrid);
    const subscaleSection = el('div', null, { class: 'subscale-section' });
    subscaleSection.append(el('h3', 'ค่าเฉลี่ยคะแนน 3 มิติ (Subscale Averages)'));
    const subscaleGrid = el('div', null, { class: 'subscale-cards metrics' });
    for (const [title, valScore, subText] of [
      ['ความเหนื่อยล้าทางอารมณ์ (Exhaustion)', val(bs.subscale_averages?.exhaustion), 'คะแนนเฉลี่ย'],
      ['ความรู้สึกเหินห่างต่องาน (Cynicism)', val(bs.subscale_averages?.cynicism), 'คะแนนเฉลี่ย'],
      ['ความรู้สึกด้อยประสิทธิภาพ (Inefficacy)', val(bs.subscale_averages?.inefficacy), 'คะแนนเฉลี่ย'],
    ]) {
      const sc = el('div', null, { class: 'subscale-card metric' });
      add(sc, el('small', title), el('strong', valScore), el('small', subText));
      subscaleGrid.append(sc);
    }
    subscaleSection.append(subscaleGrid);
    add(bCard, riskHeading, participationP, topMetrics, distWrap, subscaleSection);
  }

  const days = card(area, 'การเช็กอินรายวัน');
  const wrap = el('div', null, { class: 'table-wrap', role: 'region', 'aria-label': 'ตารางเช็กอิน 7 วันล่าสุด เลื่อนแนวนอนเพื่อดูทุกคอลัมน์', tabindex: '0' });
  const table = el('table');
  const head = el('thead');
  const tr = el('tr');
  for (const t of ['วันที่', 'สมาชิกที่นับได้', 'เช็กอิน', 'อัตรามีส่วนร่วม', 'ความรู้สึกเฉลี่ย']) tr.append(el('th', t, { scope: 'col' }));
  head.append(tr);
  add(table, el('caption', 'ช่วง 7 วันล่าสุดตามเซิร์ฟเวอร์'), head);
  const body = el('tbody');
  for (const day of d.days) {
    const row = el('tr');
    for (const t of [dateLabel(day.date), day.eligible_members, day.checkin_count, day.participation_rate===null?'ไม่มีฐานคำนวณ':val(day.participation_rate,1)+'%', val(day.mean_mood)]) {
      row.append(el('td', t));
    }
    body.append(row);
  }
  table.append(body);
  wrap.append(table);
  add(days, el('p', 'นับตั้งแต่วันเข้าทีม · อัตรามีส่วนร่วมคือเช็กอิน ÷ สมาชิกที่นับได้ × 100 · ตารางเลื่อนแนวนอนได้', { class: 'section-note' }), wrap);
  if (!d.days.length) days.append(el('p', 'ยังไม่มีข้อมูลรายวัน'));

  const candidates = card(area, 'สัญญาณที่ควรชวนคุย');
  candidates.append(el('p', 'ใช้เริ่มพูดคุยอย่างใส่ใจและติดตามโดยมนุษย์ ไม่ใช่การวินิจฉัย', { class: 'section-note' }));
  if (!d.followup_candidates.length) candidates.append(el('p', 'ไม่มีรายชื่อที่ต้องติดตามจากข้อมูลช่วงนี้'));
  for (const person of d.followup_candidates) {
    const row = el('div', null, { class: 'candidate-row' });
    add(row, el('strong', person.display_name), el('p', person.reasons.map(r => ({ low_mood: 'ความรู้สึกต่ำ', missing_3_days: 'ขาดเช็กอิน 3 วัน' })[r] || r).join(', ')));
    candidates.append(row);
  }
  const action = button('จัดการงานติดตาม', () => navigate('followups'));
  action.classList.add('candidates-action');
  candidates.append(action);
}

function formatMonthThai(mStr) {
  if (!mStr || !mStr.includes('-')) return mStr || '';
  const [y, m] = mStr.split('-').map(Number);
  return `${thaiMonthNames[m - 1] || ''} ${y}`;
}

async function monthlyReportPage(area, version) {
  if (!S.teams.length) await loadTeams();
  if (version !== generation) return;
  if (!renderTeamBannerAndTabs(area, 'monthly_report')) return;
  const currentMonth = (S.me?.today || new Date().toISOString().slice(0, 10)).slice(0, 7);
  if (!S.reportMonth || S.reportMonth > currentMonth) S.reportMonth = currentMonth;
  const reportContainer = el('div');
  area.append(reportContainer);
  await renderMonthlyReportPage(team().id, S.reportMonth, reportContainer, version);
}

async function renderMonthlyReportPage(teamId, selectedMonth, targetArea, targetVersion) {
  const currentMonth = (S.me?.today || new Date().toISOString().slice(0, 10)).slice(0, 7);
  const month = selectedMonth || S.reportMonth || currentMonth;
  S.reportMonth = month;
  const container = targetArea || document.getElementById('main');
  container.replaceChildren(el('p', 'กำลังโหลดรายงานประจำเดือน…', { class: 'loading', role: 'status' }));

  let d;
  let savedList = [];
  try {
    const [repData, archData] = await Promise.all([
      api(`/teams/${teamId}/reports/monthly?month=${encodeURIComponent(month)}`),
      api(`/teams/${teamId}/reports`).catch(() => ({ reports: [] })),
    ]);
    d = repData;
    savedList = archData.reports || [];
  } catch (err) {
    if (targetVersion !== undefined && targetVersion !== generation) return;
    container.replaceChildren();
    const errCard = card(container, 'โหลดรายงานประจำเดือนไม่สำเร็จ');
    add(errCard, el('p', err.message, { class: 'error', role: 'alert' }), button('ลองอีกครั้ง', () => renderMonthlyReportPage(teamId, month, targetArea, targetVersion)));
    return;
  }
  if (targetVersion !== undefined && targetVersion !== generation) return;
  container.replaceChildren();

  const toolbar = el('div', null, { class: 'report-toolbar', role: 'toolbar', 'aria-label': 'เครื่องมือรายงาน' });
  const monthControls = el('div', null, { class: 'report-month-controls' });
  const prevM = shiftMonth(month, -1);
  const nextM = shiftMonth(month, 1);
  const prevBtn = button('‹ เดือนก่อนหน้า', () => { S.reportMonth = prevM; renderMonthlyReportPage(teamId, prevM, targetArea, targetVersion); });
  prevBtn.setAttribute('aria-label', 'ไปยังเดือนก่อนหน้า (' + prevM + ')');
  const monthInput = el('input', null, { type: 'month', value: month, max: currentMonth, 'aria-label': 'เลือกเดือนและปี' });
  monthInput.addEventListener('change', () => {
    if (monthInput.value) {
      S.reportMonth = monthInput.value;
      renderMonthlyReportPage(teamId, monthInput.value, targetArea, targetVersion);
    }
  });
  const nextBtn = button('เดือนถัดไป ›', () => { if (nextM <= currentMonth) { S.reportMonth = nextM; renderMonthlyReportPage(teamId, nextM, targetArea, targetVersion); } });
  nextBtn.setAttribute('aria-label', 'ไปยังเดือนถัดไป (' + nextM + ')');
  if (nextM > currentMonth) {
    nextBtn.disabled = true;
    nextBtn.setAttribute('aria-disabled', 'true');
  }
  add(monthControls, prevBtn, monthInput, nextBtn, el('span', formatMonthThai(month), { class: 'current-month-display' }));
  const topActions = el('div', null, { class: 'report-actions' });
  add(
    topActions,
    button('บันทึกรายงานเข้าคลัง (Save Snapshot)', async () => {
      await api(`/teams/${teamId}/reports`, 'POST', { period_type: 'monthly', period_key: month });
      say('บันทึกรายงานเดือน ' + month + ' ลงคลังแล้ว');
      renderMonthlyReportPage(teamId, month, targetArea, targetVersion);
    }),
    button('พิมพ์ / บันทึกรายงาน (Print / Export View)', () => window.print(), false),
    button('กลับไปยังแดชบอร์ดทีม', () => navigate('dashboard')),
  );
  add(toolbar, monthControls, topActions);
  container.append(toolbar);

  const headerCard = card(container, 'รายงานประจำเดือน (Monthly Report)');
  headerCard.classList.add('report-header-card');
  const metaRow = el('div', null, { class: 'report-meta-row' });
  add(
    metaRow,
    el('p', 'ทีม: ' + d.team_name, { class: 'report-team-name' }),
    el('p', 'ประจำเดือน: ' + formatMonthThai(d.month), { class: 'report-month-name' }),
    el('p', 'จำนวนสมาชิกในทีม: ' + d.member_count + ' คน', { class: 'report-member-count' }),
  );
  headerCard.append(metaRow);
  if (d.previous_month_comparison) {
    const cmp = d.previous_month_comparison;
    const deltaStr = cmp.mood_delta === null ? 'ยังไม่มีข้อมูลเดือนก่อนหน้า' : (cmp.mood_delta > 0 ? '+' : '') + val(cmp.mood_delta);
    headerCard.append(el('p', 'เทียบกับเดือนก่อนหน้า: อารมณ์เฉลี่ย ' + val(cmp.previous_average_mood) + ' (' + cmp.previous_total_checkins + ' เช็กอิน) · เปลี่ยนแปลง ' + deltaStr, { class: 'section-note' }));
  }

  const checkinCard = card(container, 'สรุปการเช็กอินอารมณ์ (Check-in Summary)');
  const cs = d.checkin_summary;
  const csMetrics = el('div', null, { class: 'metrics report-metrics' });
  const mTotal = el('div', null, { class: 'metric' });
  add(mTotal, el('small', 'จำนวนเช็กอินทั้งหมด'), el('strong', String(cs.total_checkins)), el('small', 'ครั้งในเดือนนี้'));
  const mAvg = el('div', null, { class: 'metric' });
  add(mAvg, el('small', 'คะแนนอารมณ์เฉลี่ย'), el('strong', cs.average_mood === null ? 'ยังไม่มีข้อมูล' : val(cs.average_mood) + ' / 4.00'), el('small', 'ระดับ: ' + (cs.average_mood === null ? 'ไม่มีข้อมูล' : moods[Math.round(cs.average_mood)])));
  const mPart = el('div', null, { class: 'metric' });
  add(mPart, el('small', 'อัตราการมีส่วนร่วม'), el('strong', val(cs.participation_rate, 1) + '%'), el('small', 'เทียบกับสมาชิกทั้งหมด'));
  add(csMetrics, mTotal, mAvg, mPart);
  checkinCard.append(csMetrics);

  const distSection = el('div', null, { class: 'mood-dist-section' });
  distSection.append(el('h3', 'การกระจายระดับอารมณ์ 0 ถึง 4 (Mood Distribution)'));
  const distGrid = el('div', null, { class: 'mood-dist-grid' });
  const totalC = cs.total_checkins || 0;
  for (let i = 0; i <= 4; i++) {
    const count = cs.mood_distribution?.[String(i)] ?? cs.mood_distribution?.[i] ?? 0;
    const pct = totalC > 0 ? Math.round((count / totalC) * 100) : 0;
    const bar = el('div', null, { class: 'mood-dist-item' });
    const track = el('div', null, { class: 'mood-bar-track', 'aria-hidden': 'true' });
    track.append(el('div', null, { class: 'mood-bar-fill', style: 'width:' + pct + '%' }));
    add(bar, el('span', i + ' · ' + moods[i] + ': ' + count + ' ครั้ง (' + pct + '%)', { class: 'mood-dist-label' }), track);
    distGrid.append(bar);
  }
  distSection.append(distGrid);
  checkinCard.append(distSection);

  const burnoutCard = card(container, 'สรุปภาวะหมดไฟของทีม (Burnout Summary)');
  burnoutCard.classList.add('burnout-card');
  const bs = d.burnout_summary;
  if (!bs || bs.status === 'insufficient_data') {
    const noticeBox = el('div', null, { class: 'burnout-notice callout-box' });
    add(noticeBox, el('p', bs?.message || 'ต้องมีสมาชิกทำแบบประเมินอย่างน้อย 3 คน เพื่อรักษาความเป็นส่วนตัวในการแสดงผลภาพรวม', { class: 'burnout-notice-text' }), el('p', 'ประเมินแล้ว ' + (bs?.total_assessed ?? 0) + ' / ' + d.member_count + ' คน ในเดือนนี้', { class: 'burnout-participation-stat' }));
    burnoutCard.append(noticeBox);
  } else if (bs.status === 'available') {
    const riskLabels = { low: 'ความเสี่ยงต่ำ', moderate: 'ความเสี่ยงปานกลาง', high: 'ความเสี่ยงสูง' };
    const riskClasses = { low: 'risk-low', moderate: 'risk-moderate', high: 'risk-high' };
    const badgeText = riskLabels[bs.team_risk_level] || bs.team_risk_level;
    const riskHeading = el('div', null, { class: 'burnout-risk-heading' });
    add(riskHeading, el('span', 'ระดับความเสี่ยงของทีม: ', { class: 'burnout-label' }), el('span', badgeText, { class: 'risk-badge ' + (riskClasses[bs.team_risk_level] || 'badge') }));
    const bMetrics = el('div', null, { class: 'metrics burnout-metrics' });
    const bm1 = el('div', null, { class: 'metric' });
    add(bm1, el('small', 'คะแนนเฉลี่ยรวมภาพรวมของทีม'), el('strong', val(bs.average_score) + ' / 4.00'), el('small', 'ระดับ: ' + badgeText));
    const bm2 = el('div', null, { class: 'metric' });
    add(bm2, el('small', 'อัตราการมีส่วนร่วมแบบประเมิน'), el('strong', val(bs.participation_rate, 1) + '%'), el('small', 'ประเมินแล้ว ' + bs.total_assessed + ' จาก ' + d.member_count + ' คน'));
    add(bMetrics, bm1, bm2);
    const rGrid = el('div', null, { class: 'risk-distribution-grid' });
    for (const [label, cls] of [
      ['เสี่ยงต่ำ: ' + (bs.risk_distribution?.low ?? 0) + ' คน', 'risk-low'],
      ['เสี่ยงปานกลาง: ' + (bs.risk_distribution?.moderate ?? 0) + ' คน', 'risk-moderate'],
      ['เสี่ยงสูง: ' + (bs.risk_distribution?.high ?? 0) + ' คน', 'risk-high'],
    ]) {
      const item = el('div', null, { class: 'risk-dist-card ' + cls });
      item.append(el('p', label, { class: 'risk-dist-label' }));
      rGrid.append(item);
    }
    const subGrid = el('div', null, { class: 'subscale-cards metrics' });
    for (const [title, scoreVal] of [
      ['ความเหนื่อยล้าทางอารมณ์ (Exhaustion)', val(bs.subscale_averages?.exhaustion)],
      ['ความรู้สึกเหินห่างต่องาน (Cynicism)', val(bs.subscale_averages?.cynicism)],
      ['ความรู้สึกด้อยประสิทธิภาพ (Inefficacy)', val(bs.subscale_averages?.inefficacy)],
    ]) {
      const sc = el('div', null, { class: 'subscale-card metric' });
      add(sc, el('small', title), el('strong', scoreVal), el('small', 'คะแนนเฉลี่ย'));
      subGrid.append(sc);
    }
    add(burnoutCard, riskHeading, bMetrics, rGrid, subGrid);
  }

  const followupsCard = card(container, 'สรุปงานติดตามผล (Follow-up Summary)');
  const fuMetrics = el('div', null, { class: 'metrics' });
  const fuTotal = el('div', null, { class: 'metric' });
  add(fuTotal, el('small', 'งานติดตามทั้งหมด'), el('strong', String(d.followup_summary?.total ?? 0)), el('small', 'รายการในทีม'));
  const fuOpen = el('div', null, { class: 'metric' });
  add(fuOpen, el('small', 'เปิดอยู่ / กำลังดำเนินการ'), el('strong', String((d.followup_summary?.open ?? 0) + (d.followup_summary?.in_progress ?? 0))), el('small', 'เปิด ' + (d.followup_summary?.open ?? 0) + ' · กำลังทำ ' + (d.followup_summary?.in_progress ?? 0)));
  const fuDone = el('div', null, { class: 'metric' });
  add(fuDone, el('small', 'เสร็จสิ้น (Done)'), el('strong', String(d.followup_summary?.done ?? 0)), el('small', 'รายการที่ดูแลแล้ว'));
  add(fuMetrics, fuTotal, fuOpen, fuDone);
  followupsCard.append(fuMetrics);

  const highlightsCard = card(container, 'ไฮไลต์และคำแนะนำเชิงสนับสนุนสำหรับผู้จัดการทีม (Highlights & Recommendations)');
  const hlList = Array.isArray(d.highlights) ? d.highlights : [];
  if (!hlList.length) {
    highlightsCard.append(el('p', 'ไม่มีข้อแนะนำพิเศษในเดือนนี้ สุขภาวะของทีมอยู่ในเกณฑ์เรียบร้อยดี', { class: 'section-note' }));
  } else {
    const ul = el('ul', null, { class: 'recommendations-list' });
    for (const item of hlList) {
      const li = el('li', null, { class: 'recommendation-item' });
      li.append(el('p', item));
      ul.append(li);
    }
    highlightsCard.append(ul);
  }

  if (savedList.length) {
    const archCard = card(container, 'คลังรายงานที่บันทึกไว้');
    for (const rep of savedList) {
      const r = listRow(archCard, rep.period_key + ' (' + rep.period_type + ')');
      add(r, el('p', 'บันทึกเมื่อ ' + dateTimeLabel(rep.created_at) + ' · อารมณ์เฉลี่ย ' + val(rep.payload?.checkin_summary?.average_mood), { class: 'section-note' }));
    }
  }
}

if (typeof window !== 'undefined') {
  window.renderMonthlyReportPage = renderMonthlyReportPage;
  window.monthlyReportPage = monthlyReportPage;
}

async function membersPage(area, version) {
  if (!S.teams.length) await loadTeams();
  if (version !== generation) return;
  if (!renderTeamBannerAndTabs(area, 'members')) return;
  const cur = team();
  const id = cur.id;
  const [d, invData, schedData] = await Promise.all([
    api('/teams/' + id + '/members'),
    api('/teams/' + id + '/invitations').catch(() => ({ invitations: [] })),
    api('/teams/' + id + '/assessment-schedules').catch(() => ({ schedules: [] })),
  ]);
  if (version !== generation) return;

  const c = card(area, 'รายชื่อสมาชิกในทีม (' + d.members.length + ' คน)');
  c.append(el('p', 'ส่งรหัสเชิญด้านบนให้เพื่อนร่วมทีมกรอกเพื่อเข้าร่วมได้ทันที (ข้อมูลบันทึกส่วนตัวของสมาชิกทุกคนเป็นความลับ)', { class: 'section-note' }));
  if (!d.members.length) c.append(el('p', 'ยังไม่มีสมาชิกในทีม'));
  for (const m of d.members) {
    const item = listRow(c, m.display_name);
    item.append(el('p', roleLabel(m.role) + ' · เข้าร่วมเมื่อ ' + dateLabel(m.joined_on), { class: 'section-note' }));
    if (S.me.user.org_role === 'owner' && m.user_id !== S.me.user.id) {
      const det = el('details');
      det.append(el('summary', 'เปลี่ยนบทบาทของ ' + m.display_name));
      const { f } = form(det, 'บันทึกบทบาท', async fd => {
        const result = await api('/teams/' + id + '/members/' + m.user_id, 'PATCH', { role: text(fd, 'role') });
        await loadTeams();
        render();
        return 'เปลี่ยนบทบาทเป็น ' + roleLabel(result.role) + ' แล้ว';
      });
      const s = selectField(f, 'บทบาทในทีม', 'role', [['member', 'สมาชิก'], ['manager', 'ผู้จัดการทีม']]);
      s.value = m.role;
      inputsFirst(f);
      item.append(det);
    }
  }

  const advCard = card(area, 'ตั้งค่าทีม รอบประเมิน และรหัสเชิญชั่วคราว');
  advCard.append(el('p', 'คลิกเปิดหัวข้อด้านล่างเมื่อต้องการตั้งค่าเพิ่มเติม', { class: 'section-note' }));

  const schedDet = el('details');
  schedDet.append(el('summary', 'กำหนดรอบการทำแบบประเมินของทีม (' + (schedData.schedules?.length || 0) + ' รอบ)'));
  const { f: sf } = form(schedDet, 'สร้างรอบประเมินใหม่', async fd => {
    await api('/teams/' + id + '/assessment-schedules', 'POST', {
      title: text(fd, 'title'),
      cadence: text(fd, 'cadence'),
      due_date: text(fd, 'due_date'),
    });
    render();
    return 'กำหนดรอบประเมินใหม่เรียบร้อย';
  });
  field(sf, 'หัวข้อรอบประเมิน', 'title', { required: '', maxlength: 160, placeholder: 'เช่น แบบประเมินสุขภาวะประจำเดือน' });
  selectField(sf, 'ความถี่', 'cadence', [['weekly', 'รายสัปดาห์'], ['biweekly', 'ทุก 2 สัปดาห์'], ['monthly', 'รายเดือน'], ['quarterly', 'รายไตรมาส']]);
  field(sf, 'วันครบกำหนด', 'due_date', { type: 'date', required: '', value: S.me.today });
  inputsFirst(sf);
  for (const s of schedData.schedules || []) {
    const row = listRow(schedDet, s.title);
    add(row, el('p', `ครบกำหนด ${dateLabel(s.due_date)} · ทำแล้ว ${s.completed_count}/${s.member_count} คน (${val(s.completion_rate, 1)}%)`, { class: 'section-note' }));
  }
  advCard.append(schedDet);

  const invDet = el('details');
  invDet.append(el('summary', 'สร้างรหัสเชิญแบบกำหนดวันหมดอายุ / จำกัดอีเมล (' + (invData.invitations?.filter(i => i.status === 'active').length || 0) + ' รหัสที่ใช้งานได้)'));
  const { f: invForm } = form(invDet, 'สร้างรหัสเชิญชั่วคราว', async fd => {
    const emailRaw = text(fd, 'invited_email');
    await api('/teams/' + id + '/invitations', 'POST', {
      invited_email: emailRaw || null,
      role: text(fd, 'role'),
      expires_in_hours: Number(fd.get('expires_in_hours')),
      max_uses: Number(fd.get('max_uses')),
    });
    render();
    return 'สร้างรหัสเชิญชั่วคราวแล้ว';
  });
  field(invForm, 'จำกัดเฉพาะอีเมลผู้รับ (ไม่บังคับ)', 'invited_email', { type: 'email', maxlength: 254, placeholder: 'เว้นว่างไว้หากต้องการให้ใครก็ได้ใช้รหัสนี้' });
  selectField(invForm, 'บทบาทที่เชิญ', 'role', [['member', 'สมาชิก'], ...(S.me.user.org_role === 'owner' ? [['manager', 'ผู้จัดการทีม']] : [])]);
  field(invForm, 'อายุรหัส (ชั่วโมง 1–720)', 'expires_in_hours', { type: 'number', min: 1, max: 720, required: '', value: '168' });
  field(invForm, 'จำนวนครั้งที่ใช้ได้ (1–100)', 'max_uses', { type: 'number', min: 1, max: 100, required: '', value: '5' });
  inputsFirst(invForm);

  const invs = invData.invitations || [];
  for (const inv of invs) {
    const row = listRow(invDet, inv.code);
    const statusMap = { active: 'ใช้งานได้', revoked: 'ถูกยกเลิก', expired: 'หมดอายุ', exhausted: 'ใช้ครบจำนวนแล้ว' };
    add(
      row,
      el('p', `สถานะ: ${statusMap[inv.status] || inv.status} · บทบาท: ${roleLabel(inv.role)} · ใช้ไป ${inv.use_count}/${inv.max_uses}` + (inv.invited_email ? ` · เฉพาะอีเมล: ${inv.invited_email}` : ''), { class: 'section-note' }),
      el('p', 'หมดอายุ: ' + dateTimeLabel(inv.expires_at), { class: 'section-note' }),
    );
    if (inv.status === 'active') {
      const btnRow = el('div', null, { class: 'row' });
      btnRow.append(
        copyCodeButton(inv.code, 'คัดลอกรหัสเชิญนี้'),
        button('ยกเลิกรหัสนี้', () => {
          openConfirmDialog({
            title: 'ยืนยันยกเลิกรหัสเชิญ',
            message: 'หากยกเลิกแล้ว สมาชิกจะไม่สามารถใช้รหัส ' + inv.code + ' เข้าทีมได้อีก',
            confirmLabel: 'ยืนยันยกเลิกรหัส',
            danger: true,
            onConfirm: async () => {
              await api('/teams/' + id + '/invitations/' + inv.id + '/revoke', 'POST');
              render();
              say('ยกเลิกรหัสเชิญแล้ว');
            },
          });
        }),
      );
      row.append(btnRow);
    }
  }
  advCard.append(invDet);

  const editTeamDet = el('details');
  editTeamDet.append(el('summary', 'แก้ไขชื่อทีม หรือ ลบทีม'));
  const { f: ef } = form(editTeamDet, 'บันทึกชื่อและรายละเอียดทีม', async fd => {
    await api('/teams/' + id, 'PATCH', { name: text(fd, 'name'), description: text(fd, 'description') });
    await loadTeams();
    render();
    return 'แก้ไขข้อมูลทีมเรียบร้อย';
  });
  field(ef, 'ชื่อทีม', 'name', { required: '', maxlength: 120, value: cur.name });
  field(ef, 'คำอธิบายทีม', 'description', { maxlength: 300, value: cur.description || '' });
  inputsFirst(ef);
  if (S.me.user.org_role === 'owner') {
    const delWrap = el('div', null, { style: 'margin-top:16px;padding-top:16px;border-top:1px solid var(--line)' });
    const delBtn = button('ลบทีม "' + cur.name + '" ถาวร', () => {
      openConfirmDialog({
        title: 'ยืนยันการลบทีม "' + cur.name + '"',
        message: 'การลบทีมจะลบสมาชิกภาพ รายงาน และงานติดตามผลของทีมนี้อย่างถาวร โปรดพิมพ์ชื่อทีมเพื่อยืนยัน',
        confirmLabel: 'ลบทีมถาวร',
        confirmPromptLabel: 'พิมพ์ชื่อทีม: ' + cur.name,
        expectedValue: cur.name,
        danger: true,
        onConfirm: async valInput => {
          await api('/teams/' + id, 'DELETE', { confirm_name: valInput.trim() });
          await loadTeams();
          S.page = 'teams';
          render();
          say('ลบทีมเรียบร้อยแล้ว');
        },
      });
    });
    delBtn.classList.add('danger-btn');
    delWrap.append(delBtn);
    editTeamDet.append(delWrap);
  }
  advCard.append(editTeamDet);
}

async function followupsPage(area, version) {
  if (!S.teams.length) await loadTeams();
  if (version !== generation) return;
  if (!renderTeamBannerAndTabs(area, 'followups')) return;
  const id = team().id;
  const [roster, data] = await Promise.all([api('/teams/' + id + '/members'), api('/teams/' + id + '/followups')]);
  if (version !== generation) return;
  const names = new Map(roster.members.map(m => [m.user_id, m.display_name]));

  const create = card(area, 'สร้างงานติดตาม');
  create.append(el('p', 'รองรับทั้งงานติดตามระดับทีม (Team Follow-up) และรายบุคคล หลีกเลี่ยงการบันทึกรายละเอียดสนทนาส่วนตัวที่ไม่จำเป็น', { class: 'section-note' }));

  const presets = el('div', null, { class: 'tag-chips followup-presets' });
  const { f } = form(create, 'สร้างงานติดตาม', async fd => {
    const subjRaw = fd.get('subject_user_id');
    const tdRaw = text(fd, 'target_date');
    const body = {
      scope: subjRaw ? 'member' : 'team',
      subject_user_id: subjRaw ? Number(subjRaw) : null,
      category: text(fd, 'category'),
      action: text(fd, 'action'),
      target_date: tdRaw || null,
    };
    await api('/teams/' + id + '/followups', 'POST', body);
    render();
    main.focus();
    return 'สร้างงานติดตามแล้ว';
  });

  selectField(f, 'ขอบเขตและผู้รับการติดตาม', 'subject_user_id', [['', 'ระดับทั้งทีม (Team-level activity)'], ...roster.members.map(m => [m.user_id, 'รายบุคคล · ' + m.display_name])], false);
  const catSel = selectField(f, 'หมวดหมู่กิจกรรม', 'category', Object.entries(FOLLOWUP_CATEGORY_LABELS));
  const actionEl = field(f, 'แนวทางการดำเนินการ / กิจกรรมสนับสนุน', 'action', { multiline: true, required: '', maxlength: 1000 });
  field(f, 'วันที่เป้าหมาย (ไม่บังคับ)', 'target_date', { type: 'date' });
  for (const [catKey, labelText] of Object.entries(FOLLOWUP_CATEGORY_LABELS)) {
    if (catKey === 'general') continue;
    presets.append(button('+ ' + labelText, () => {
      catSel.value = catKey;
      if (!actionEl.value.trim()) actionEl.value = labelText + ': ';
      actionEl.focus();
    }));
  }
  f.insertBefore(presets, actionEl.parentElement);
  inputsFirst(f);

  const list = card(area, 'รายการงานติดตามทั้งหมด');
  const counts = {
    open: data.followups.filter(t => t.status === 'open').length,
    in_progress: data.followups.filter(t => t.status === 'in_progress').length,
    done: data.followups.filter(t => t.status === 'done').length,
  };
  list.append(el('p', `เปิด ${counts.open} · กำลังดำเนินการ ${counts.in_progress} · เสร็จแล้ว ${counts.done}`, { class: 'section-note' }));

  const filterRow = el('div', null, { class: 'auth-tabs followup-filter-tabs' });
  for (const [fk, fl] of [['all', 'ทั้งหมด'], ['open', 'เปิดอยู่'], ['in_progress', 'กำลังดำเนินการ'], ['done', 'เสร็จแล้ว']]) {
    const fb = button(fl, () => { S.followupFilter = fk; render(); });
    fb.setAttribute('aria-pressed', String((S.followupFilter || 'all') === fk));
    filterRow.append(fb);
  }
  list.append(filterRow);

  const visible = data.followups.filter(t => (S.followupFilter || 'all') === 'all' || t.status === S.followupFilter);
  if (!visible.length) list.append(el('p', 'ไม่มีรายการในสถานะนี้'));
  for (const task of visible) {
    const titleLabel = task.scope === 'team' || !task.subject_user_id
      ? 'กิจกรรมระดับทีม · ' + (FOLLOWUP_CATEGORY_LABELS[task.category] || task.category)
      : (names.get(task.subject_user_id) || 'สมาชิก #' + task.subject_user_id);
    const c = listRow(list, titleLabel);
    add(
      c,
      el('span', FOLLOWUP_STATUS_LABELS[task.status] || task.status, { class: 'badge status-' + task.status }),
      el('span', FOLLOWUP_CATEGORY_LABELS[task.category] || task.category, { class: 'badge tag-pill' }),
      el('p', 'สร้างเมื่อ ' + dateTimeLabel(task.created_at) + (task.target_date ? ' · เป้าหมาย ' + dateLabel(task.target_date) : ''), { class: 'section-note' }),
    );
    const { f: ef } = form(c, 'บันทึกงาน', async fd => {
      const tdRaw = text(fd, 'target_date');
      await api('/teams/' + id + '/followups/' + task.id, 'PATCH', {
        action: text(fd, 'action'),
        status: text(fd, 'status'),
        category: text(fd, 'category'),
        target_date: tdRaw || null,
      });
      render();
      main.focus();
      return 'อัปเดตงานติดตามแล้ว';
    });
    field(ef, 'สิ่งที่จะทำ', 'action', { multiline: true, required: '', maxlength: 1000, value: task.action });
    const cs = selectField(ef, 'หมวดหมู่', 'category', Object.entries(FOLLOWUP_CATEGORY_LABELS));
    cs.value = task.category || 'general';
    const s = selectField(ef, 'สถานะงาน', 'status', Object.entries(FOLLOWUP_STATUS_LABELS));
    s.value = task.status;
    field(ef, 'วันที่เป้าหมาย', 'target_date', { type: 'date', value: task.target_date || '' });
    inputsFirst(ef);
  }
}

function riskInfo(level) {
  if (level === 'low') {
    return {
      className: 'risk-low',
      shortText: 'ความเสี่ยงต่ำ',
      badgeText: 'ความเสี่ยงต่ำ — สุขภาวะดี',
      advice: 'สุขภาวะทางใจของคุณอยู่ในเกณฑ์ดี มีพลังในการทำงานและรับมือกับความท้าทายได้ดี แนะนำให้รักษาสมดุลชีวิตและการทำงานอย่างต่อเนื่อง จัดเวลาพักผ่อนและทำกิจกรรมที่ชอบเป็นประจำ',
    };
  }
  if (level === 'moderate') {
    return {
      className: 'risk-moderate',
      shortText: 'ความเสี่ยงปานกลาง',
      badgeText: 'ความเสี่ยงปานกลาง — ควรเฝ้าระวังและพักผ่อน',
      advice: 'เริ่มมีสัญญาณความเหนื่อยล้าสะสมหรือความเหินห่างต่องาน ควรเฝ้าระวังและจัดสรรเวลาพักผ่อนให้เพียงพอ ผ่อนคลายความเครียด ตั้งขอบเขตเวลางานที่เหมาะสม และพูดคุยกับเพื่อนร่วมงาน',
    };
  }
  if (level === 'high') {
    return {
      className: 'risk-high',
      shortText: 'ความเสี่ยงสูง',
      badgeText: 'ความเสี่ยงสูง — แนะนำให้หาเวลาฟื้นฟูหรือพูดคุยกับหัวหน้าทีม',
      advice: 'ระดับความเหนื่อยล้าและความเสี่ยงอยู่ในเกณฑ์สูง แนะนำให้หาเวลาหยุดพักฟื้นฟูร่างกายและจิตใจอย่างเร่งด่วน พูดคุยเปิดใจกับหัวหน้าทีมเพื่อปรับภาระงาน หรือปรึกษาผู้เชี่ยวชาญด้านสุขภาพจิต',
    };
  }
  return { className: 'badge', shortText: level || 'ไม่ระบุ', badgeText: level || 'ไม่ระบุ', advice: 'หมั่นสำรวจตนเองและดูแลสุขภาวะทางใจอย่างสม่ำเสมอ' };
}

async function assessmentPage(area, version) {
  const [d, histData] = await Promise.all([
    api('/assessment'),
    api('/assessment/history').catch(() => ({ history: [] })),
  ]);
  if (version !== generation) return;
  const questions = (Array.isArray(d.questions) && d.questions.length === 12) ? d.questions : defaultQuestions;
  const scale = (Array.isArray(d.scale) && d.scale.length === 5) ? d.scale : defaultScale;
  let historyList = histData.history || [];

  const noticeCard = card(area, 'ข้อมูลและสถานะความน่าเชื่อถือของเครื่องมือคัดกรอง');
  noticeCard.classList.add('burnout-notice');
  add(
    noticeCard,
    el('span', d.validation_status === 'validated' ? 'Validated Instrument' : 'Pending Validation · คัดกรองเบื้องต้น', { class: 'badge' }),
    el('p', d.disclaimer || 'ใช้เพื่อสำรวจตนเองเท่านั้น ไม่ใช่การวินิจฉัยทางการแพทย์', { class: 'section-note' }),
  );

  const topNav = el('div', null, { class: 'assessment-nav', role: 'toolbar', 'aria-label': 'การนำทางด่วน' });
  add(topNav, button('เช็กอินอารมณ์วันนี้', () => navigate('checkin')), button('บันทึกของฉัน (ปฏิทิน)', () => navigate('history')));
  area.append(topNav);

  const resultWrap = el('div', null, { class: 'result-wrap' });
  area.append(resultWrap);
  function displayResult(res) {
    resultWrap.replaceChildren();
    if (!res) return;
    const resCard = card(resultWrap, 'ผลการคัดกรองเบื้องต้น');
    resCard.classList.add('result-card');
    const info = riskInfo(res.risk_level);
    const headerRow = el('div', null, { class: 'result-header-row' });
    add(headerRow, el('span', info.badgeText, { class: 'risk-badge ' + info.className }), res.created_at ? el('span', 'ประเมินเมื่อ ' + dateTimeLabel(res.created_at), { class: 'section-note' }) : null);
    resCard.append(headerRow);
    const metricsWrap = el('div', null, { class: 'metrics score-metrics' });
    for (const [label, scoreVal, sub] of [
      ['คะแนนเฉลี่ยรวม', val(res.score), 'คะแนนเต็ม 4.00'],
      ['ความเหนื่อยล้าทางอารมณ์', val(res.exhaustion_score), 'ข้อ 1–4 (Exhaustion)'],
      ['ความรู้สึกเหินห่างต่องาน', val(res.cynicism_score), 'ข้อ 5–8 (Cynicism)'],
      ['ความรู้สึกด้อยประสิทธิภาพ', val(res.inefficacy_score), 'ข้อ 9–12 (Inefficacy)'],
    ]) {
      const m = el('div', null, { class: 'metric' });
      add(m, el('small', label), el('strong', scoreVal), el('small', sub));
      metricsWrap.append(m);
    }
    resCard.append(metricsWrap);
    const adviceBox = el('div', null, { class: 'advice-box' });
    add(adviceBox, el('h3', 'ข้อแนะนำการดูแลตนเอง'), el('p', info.advice, { class: 'preserve' }), el('p', 'หมายเหตุ: ผลการประเมินนี้ใช้เพื่อการสำรวจและดูแลตนเองเบื้องต้น ไม่ใช่การวินิจฉัยทางการแพทย์ และไม่เปิดเผยคะแนนรายบุคคลแก่หัวหน้าทีม', { class: 'section-note' }));
    resCard.append(adviceBox);
  }
  if (d.latest) displayResult(d.latest);

  const formCard = card(area, 'แบบประเมินภาวะหมดไฟ 12 ข้อ');
  formCard.classList.add('assessment-form-card');
  const { f } = form(formCard, 'ส่งแบบประเมิน', async fd => {
    const answers = [];
    for (let i = 0; i < 12; i++) {
      const q = questions[i];
      const qId = q?.id ?? (i + 1);
      const valStr = fd.get('q_' + qId);
      if (valStr === null || valStr === undefined || valStr === '') throw new Error('กรุณาตอบคำถามให้ครบทั้ง 12 ข้อ (ข้อ ' + (i + 1) + ' ยังไม่ได้ตอบ)');
      const num = Number(valStr);
      if (isNaN(num) || num < 0 || num > 4) throw new Error('คำตอบข้อที่ ' + (i + 1) + ' ไม่ถูกต้อง');
      answers.push(num);
    }
    const payload = { answers };
    const schedRaw = fd.get('schedule_id');
    if (schedRaw) payload.schedule_id = Number(schedRaw);
    if (S.team) payload.team_id = Number(S.team);
    const saved = await api('/assessment', 'POST', payload);
    displayResult(saved);
    resultWrap.scrollIntoView({ behavior: 'smooth' });
    try {
      const hist = await api('/assessment/history');
      historyList = hist.history || [];
      renderHistory();
    } catch {}
    say('ส่งแบบประเมินเรียบร้อย — คะแนนรวม ' + val(saved.score));
    return 'ส่งแบบประเมินและคำนวณผลเรียบร้อย';
  });
  f.classList.add('assessment-form');

  if (Array.isArray(d.schedules) && d.schedules.length) {
    selectField(f, 'เชื่อมโยงรอบประเมินของทีม (ไม่บังคับ)', 'schedule_id', [['', 'ทำแบบประเมินทั่วไป'], ...d.schedules.map(s => [s.id, s.team_name + ' · ' + s.title + ' (ครบกำหนด ' + dateLabel(s.due_date) + ')'])], false);
  }

  const dimensions = [
    { key: 'exhaustion', name: 'มิติที่ 1: ความเหนื่อยล้าทางอารมณ์ (ข้อ 1–4)', desc: 'ความรู้สึกสูญเสียพลังงาน หมดแรงกายและแรงใจจากการทำงาน' },
    { key: 'cynicism', name: 'มิติที่ 2: ความรู้สึกเหินห่างต่องาน (ข้อ 5–8)', desc: 'ความรู้สึกเฉยชา มีทัศนคติเชิงลบ หรือถอยห่างจากงานและผู้ร่วมงาน' },
    { key: 'inefficacy', name: 'มิติที่ 3: ความรู้สึกด้อยประสิทธิภาพ (ข้อ 9–12)', desc: 'ความรู้สึกไม่มั่นใจในความสามารถ ประสิทธิภาพการทำงานลดลง หรือไม่พึงพอใจในผลงาน' },
  ];
  dimensions.forEach(dim => {
    const dimGroup = el('div', null, { class: 'dimension-group' });
    add(dimGroup, el('h3', dim.name, { class: 'dimension-title' }), el('p', dim.desc, { class: 'section-note' }));
    const dimQuestions = questions.filter(q => q.dimension === dim.key);
    const items = dimQuestions.length ? dimQuestions : (dim.key === 'exhaustion' ? questions.slice(0, 4) : dim.key === 'cynicism' ? questions.slice(4, 8) : questions.slice(8, 12));
    items.forEach((q, idx) => {
      const qIndex = questions.indexOf(q);
      const qNumber = qIndex !== -1 ? qIndex + 1 : (q.id || idx + 1);
      const qId = q.id ?? qNumber;
      const fs = el('fieldset', null, { class: 'question-box' });
      fs.append(el('legend', 'ข้อ ' + qNumber + '. ' + q.text, { class: 'question-text' }));
      const options = el('div', null, { class: 'scale-options', role: 'radiogroup', 'aria-label': 'ตัวเลือกข้อ ' + qNumber });
      scale.forEach(opt => {
        const lbl = el('label', null, { class: 'scale-choice' });
        const r = el('input', null, { type: 'radio', name: 'q_' + qId, value: opt.value, required: '' });
        add(lbl, r, el('span', opt.value + ' · ' + opt.label, { class: 'choice-label' }));
        options.append(lbl);
      });
      fs.append(options);
      dimGroup.append(fs);
    });
    f.append(dimGroup);
  });
  inputsFirst(f);

  const histCard = card(area, 'ประวัติการทำแบบประเมิน');
  const histContainer = el('div');
  histCard.append(histContainer);
  function renderHistory() {
    histContainer.replaceChildren();
    if (!historyList.length) {
      histContainer.append(el('p', 'ยังไม่มีประวัติการทำแบบประเมิน', { class: 'section-note' }));
      return;
    }
    histContainer.append(el('p', 'รายการประเมินทั้งหมด ' + historyList.length + ' ครั้ง (เรียงจากล่าสุด)', { class: 'section-note' }));
    const list = el('div', null, { class: 'history-list' });
    historyList.forEach((h, idx) => {
      const row = listRow(list, 'การประเมินครั้งที่ ' + (historyList.length - idx));
      const info = riskInfo(h.risk_level);
      const meta = el('div', null, { class: 'history-meta' });
      add(meta, el('span', info.badgeText, { class: 'risk-badge ' + info.className }), el('span', 'วันที่: ' + dateTimeLabel(h.created_at), { class: 'section-note' }));
      const scoreWrap = el('div', null, { class: 'history-scores' });
      add(
        scoreWrap,
        el('span', 'คะแนนรวม: ' + val(h.score) + ' / 4.00', { class: 'score-pill' }),
        el('span', 'เหนื่อยล้า: ' + val(h.exhaustion_score), { class: 'score-pill' }),
        el('span', 'เหินห่าง: ' + val(h.cynicism_score), { class: 'score-pill' }),
        el('span', 'ด้อยประสิทธิภาพ: ' + val(h.inefficacy_score), { class: 'score-pill' }),
      );
      add(row, meta, scoreWrap);
    });
    histContainer.append(list);
  }
  renderHistory();
}

async function adminPage(area, version) {
  const data = await api('/admin/overview');
  if (version !== generation) return;
  const sysCard = card(area, 'สถานะแพลตฟอร์มและฐานข้อมูล');
  add(
    sysCard,
    el('p', `สถานะบริการ: ${data.service_status} · โหมดฐานข้อมูล: ${data.database_mode}`, { class: 'badge' }),
    el('p', data.privacy_notice, { class: 'section-note' }),
  );
  const cWrap = el('div', null, { class: 'metrics' });
  for (const [k, label] of [
    ['organizations', 'องค์กรทั้งหมด'],
    ['workspaces', 'เวิร์กสเปซทั้งหมด'],
    ['teams', 'ทีมทั้งหมด'],
    ['users', 'ผู้ใช้งานทั้งหมด'],
  ]) {
    const m = el('div', null, { class: 'metric' });
    add(m, el('small', label), el('strong', String(data.aggregate_counts?.[k] ?? 0)));
    cWrap.append(m);
  }
  sysCard.append(cWrap);

  const logCard = card(area, 'บันทึกเหตุการณ์ความปลอดภัยล่าสุด (Platform Audit Logs)');
  const logs = data.recent_audit_logs || [];
  if (!logs.length) {
    logCard.append(el('p', 'ยังไม่มีบันทึกเหตุการณ์', { class: 'section-note' }));
  } else {
    for (const lg of logs) {
      const r = listRow(logCard, lg.action);
      add(r, el('p', `องค์กร #${lg.organization_id ?? '-'} · ทรัพยากร: ${lg.resource_type} #${lg.resource_id ?? '-'} · ${dateTimeLabel(lg.created_at)}`, { class: 'section-note' }));
    }
  }
}

async function accountPage(area, version) {
  const d = await api('/me');
  if (version !== generation) return;
  S.me = d;
  shell();

  const c = card(area, 'โปรไฟล์ส่วนตัว');
  add(
    c,
    el('p', d.user.email),
    el('p', d.organization.name + ' · ' + roleLabel(d.user.org_role)),
    el('p', 'แผน ' + d.organization.plan + ' · สถานะ ' + d.organization.plan_status, { class: 'badge' }),
    el('p', 'แผนแสดงตามเซิร์ฟเวอร์ ไม่มีการชำระเงินจริงหรือหมดอายุอัตโนมัติ เป้าหมายส่วนตัวไม่เปิดให้ผู้นำอ่าน', { class: 'section-note' }),
  );
  const { f } = form(c, 'บันทึกโปรไฟล์', async fd => {
    const updated = await api('/me', 'PATCH', { display_name: text(fd, 'display_name'), personal_goal: text(fd, 'personal_goal') });
    Object.assign(S.me.user, updated);
    shell();
    return 'บันทึกโปรไฟล์แล้ว';
  });
  field(f, 'ชื่อที่แสดง', 'display_name', { required: '', maxlength: 80, value: d.user.display_name, autocomplete: 'name' });
  field(f, 'เป้าหมายส่วนตัว (ไม่บังคับ)', 'personal_goal', { multiline: true, maxlength: 500, value: d.user.personal_goal || '' });
  inputsFirst(f);

  const moreCard = card(area, 'ตั้งค่าความปลอดภัยและความเป็นส่วนตัว');

  const pwDet = el('details');
  pwDet.append(el('summary', 'เปลี่ยนรหัสผ่าน'));
  const { f: pwForm } = form(pwDet, 'เปลี่ยนรหัสผ่าน', async fd => {
    await api('/auth/change-password', 'POST', {
      current_password: String(fd.get('current_password')),
      new_password: String(fd.get('new_password')),
    });
    pwForm.reset();
    return 'เปลี่ยนรหัสผ่านสำเร็จ (เซสชันอื่นถูกยกเลิกแล้ว)';
  });
  field(pwForm, 'รหัสผ่านปัจจุบัน', 'current_password', { type: 'password', required: '', maxlength: 128, autocomplete: 'current-password' });
  field(pwForm, 'รหัสผ่านใหม่ (10–128 ตัวอักษร)', 'new_password', { type: 'password', required: '', minlength: 10, maxlength: 128, autocomplete: 'new-password' });
  inputsFirst(pwForm);
  moreCard.append(pwDet);

  const privDet = el('details');
  privDet.append(el('summary', 'ความเป็นส่วนตัวและดาวน์โหลดข้อมูลส่วนตัว (Export JSON)'));
  const consentAllowed = Boolean(d.user.consent_analytics ?? true);
  privDet.append(el('p', 'สถานะการยินยอมร่วมคำนวณสถิติรวมแบบไม่ระบุตัวตน: ' + (consentAllowed ? 'ยินยอม' : 'ไม่ยินยอม'), { class: 'badge' }));
  const privActions = el('div', null, { class: 'row', style: 'margin-top:10px' });
  add(
    privActions,
    button(consentAllowed ? 'ปิดการรวมข้อมูลเข้าสถิติรวมทีม' : 'อนุญาตให้รวมข้อมูลในสถิติรวมแบบไม่ระบุตัวตน', async () => {
      const updated = await api('/me/privacy', 'PATCH', { consent_analytics: !consentAllowed });
      S.me.user.consent_analytics = updated.consent_analytics;
      render();
      say('อัปเดตการตั้งค่าความเป็นส่วนตัวแล้ว');
    }),
    button('ดาวน์โหลดข้อมูลส่วนตัวทั้งหมด (Export JSON)', async () => {
      const exported = await api('/me/export');
      const blob = new Blob([JSON.stringify(exported, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = el('a', '', { href: url, download: 'burningupp-personal-export.json' });
      document.body.append(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      say('ดาวน์โหลดไฟล์ข้อมูลส่วนตัวแล้ว');
    }),
  );
  privDet.append(privActions);
  moreCard.append(privDet);

  if (d.user.org_role === 'owner') {
    const wsDet = el('details');
    wsDet.append(el('summary', 'ตั้งค่าเวิร์กสเปซและบันทึกความปลอดภัยองค์กร'));
    for (const ws of S.workspaces || []) {
      const thresh = ws.settings?.anonymity_threshold ?? 3;
      const { f: wsf } = form(wsDet, 'บันทึกตั้งค่าเวิร์กสเปซ', async fd => {
        await api('/workspaces/' + ws.id, 'PATCH', {
          name: text(fd, 'name'),
          description: text(fd, 'description'),
          anonymity_threshold: Number(fd.get('anonymity_threshold')),
          checkin_policy: text(fd, 'checkin_policy'),
        });
        await loadTeams();
        render();
        return 'บันทึกตั้งค่าเวิร์กสเปซแล้ว';
      });
      field(wsf, 'ชื่อเวิร์กสเปซ', 'name', { required: '', maxlength: 120, value: ws.name });
      field(wsf, 'คำอธิบาย', 'description', { maxlength: 500, value: ws.description || '' });
      field(wsf, 'จำนวนขั้นต่ำแสดงผลภาวะหมดไฟ (>= 3 คน)', 'anonymity_threshold', { type: 'number', min: 3, max: 20, required: '', value: String(thresh) });
      const polSel = selectField(wsf, 'นโยบายการเช็กอิน', 'checkin_policy', [['daily', 'ทุกวัน (Daily)'], ['workdays', 'เฉพาะวันทำงาน (Workdays)']]);
      polSel.value = ws.settings?.checkin_policy || 'daily';
      inputsFirst(wsf);
    }
    moreCard.append(wsDet);
  }

  const outDet = el('details');
  outDet.append(el('summary', 'ออกจากระบบ หรือ ลบบัญชีถาวร'));
  const outRow = el('div', null, { class: 'row', style: 'margin-top:10px' });
  outRow.append(
    button('ออกจากระบบ', async () => {
      await api('/auth/logout', 'POST');
      sessionGeneration++;
      S.me = null;
      S.teams = [];
      S.workspaces = [];
      S.team = null;
      S.auth = 'login';
      render();
      main.focus();
      say('ออกจากระบบแล้ว');
    }, false),
    button('ลบบัญชีและข้อมูลส่วนตัวถาวร', () => {
      openConfirmDialog({
        title: 'ยืนยันการลบบัญชีถาวร',
        message: 'การดำเนินการนี้จะลบข้อมูลเช็กอิน แบบประเมิน และบัญชีของคุณอย่างถาวรและไม่สามารถกู้คืนได้',
        confirmLabel: 'ยืนยันลบบัญชีถาวร',
        confirmPromptLabel: 'กรอกรหัสผ่านของคุณเพื่อยืนยัน',
        inputType: 'password',
        danger: true,
        onConfirm: async pwVal => {
          await api('/me', 'DELETE', { confirm_password: pwVal || '' });
          sessionGeneration++;
          S.me = null;
          S.teams = [];
          S.workspaces = [];
          S.team = null;
          S.auth = 'login';
          render();
          say('ลบบัญชีและข้อมูลส่วนตัวเรียบร้อย');
        },
      });
    }),
  );
  outDet.append(outRow);
  moreCard.append(outDet);
}

async function start() {
  const version = ++generation;
  shell();
  main.replaceChildren(el('p', 'กำลังตรวจสอบการเข้าสู่ระบบ…', { role: 'status', class: 'loading' }));
  try {
    S.health = await api('/health').catch(() => null);
    const d = await api('/me');
    if (version !== generation) return;
    S.me = d;
  } catch (err) {
    if (version !== generation) return;
    if (err.status === 401) {
      sessionGeneration++;
      S.me = null;
      S.teams = [];
      S.workspaces = [];
      S.team = null;
      S.auth = 'login';
      render();
      return;
    }
    main.replaceChildren(el('h1', 'ยังเชื่อมต่อบัญชีไม่ได้'));
    const c = card(main);
    add(c, el('p', err.message, { role: 'alert', class: 'error' }), button('ลองอีกครั้ง', start), button('ไปหน้าเข้าสู่ระบบ', () => { S.me = null; S.auth = 'login'; render(); main.focus(); }));
    return;
  }
  try {
    await loadTeams();
  } catch (err) {
    if (!S.me || version !== generation) return;
    say('โหลดทีมไม่สำเร็จ: ' + err.message + ' — ลองใหม่ได้ที่พื้นที่ทีม');
  }
  if (version === generation) render();
}

start();
